"""Our patch to trellis.cpp (tools/trellis-cpp/): how bin/build-trellis applies it, and that the patched step gives
the numbers the pinned commit's own code gives. No model, no download: the source comes from a folder
bin/build-trellis has built (TRELLIS_SRC, default target/trellis-cpp); without one these tests skip."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "bin/build-trellis"
SRC = Path(os.environ.get("TRELLIS_SRC", ROOT / "target/trellis-cpp"))
PIN = re.search(r"^COMMIT=(\w+)$", BUILD.read_text(), re.M).group(1)
FILE = "src/deform_conv_cpu.cpp"

pytestmark = pytest.mark.skipif(not (SRC / ".git").exists(), reason="no trellis.cpp source: run bin/build-trellis first")


def git(folder, *args) -> str:
    return subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True, text=True).stdout


@pytest.fixture
def source(tmp_path):
    """The pinned commit, unpatched, in a scratch folder (sharing SRC's history, which is only read)."""
    git(tmp_path, "clone", "-q", "--shared", "--no-checkout", str(SRC), "src")
    git(tmp_path / "src", "checkout", "-q", PIN)
    return tmp_path / "src"


@pytest.fixture
def build(tmp_path, source):
    """bin/build-trellis on that folder with a stand-in cmake and ninja, and a git that fetches no submodules."""
    tools = tmp_path / "tools"
    tools.mkdir()
    for name, body in {"git": f'[ "$1" = submodule ] && exit 0\nexec "{shutil.which("git")}" "$@"',
                       "ninja": "exit 0",
                       "cmake": 'echo "$* at $SOURCE_DATE_EPOCH" >> cmake.log; mkdir -p build; printf "#!/bin/sh\\n" > build/trellis-cli; chmod +x build/trellis-cli'}.items():
        (tools / name).write_text(f"#!/bin/sh\n{body}\n")
        (tools / name).chmod(0o755)
    env = {**os.environ, "PATH": f"{tools}:{os.environ['PATH']}"}
    return lambda: subprocess.run([str(BUILD), str(source)], env=env, capture_output=True, text=True)


def test_applied_once_and_left_alone_after_that(source, build):
    first = build()
    assert first.returncode == 0 and first.stdout.strip() == f"{source}/build/trellis-cli", first.stderr
    assert "applied fast-deform-conv.patch" in first.stderr
    patched = git(source, "diff")
    assert "cblas_sgemm" in patched
    again = build()
    assert again.returncode == 0 and "already in" in again.stderr and "applied" not in again.stderr
    assert git(source, "diff") == patched
    # the build time the program is told is the commit's, so building again gives the same program
    when = git(source, "show", "-s", "--format=%ct", PIN).strip()
    said = [l for l in (source / "cmake.log").read_text().splitlines() if l.startswith("-S")]
    assert len(said) == 2 and all(l.endswith(f" at {when}") for l in said)


@pytest.fixture
def older(source):
    """The folder at another commit than the pinned one, where the patched file is different too, with our patch in."""
    f = source / FILE
    f.write_text(f.read_text() + "// the older commit\n")
    git(source, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qam", "older")
    git(source, "apply", str(ROOT / "tools/trellis-cpp/patches/fast-deform-conv.patch"))
    return f


def test_goes_to_another_pinned_commit_over_our_own_patch(source, build, older):
    p = build()
    assert p.returncode == 0 and "applied fast-deform-conv.patch" in p.stderr, p.stderr
    assert git(source, "rev-parse", "HEAD").strip() == PIN
    assert "cblas_sgemm" in older.read_text() and "the older commit" not in older.read_text()


def test_stops_with_a_message_when_someone_elses_change_is_in_the_way(source, build, older):
    older.write_text(older.read_text() + "// mine\n")
    before = git(source, "diff")
    p = build()
    assert p.returncode == 1 and p.stdout == "" and "could not go to the pinned commit" in p.stderr and "nothing was built" in p.stderr
    assert git(source, "diff") == before and "cblas_sgemm" in before and not (source / "cmake.log").exists()


def test_stops_with_a_message_when_it_does_not_fit(source, build):
    f = source / FILE
    f.write_text(f.read_text().replace("#include <chrono>", "#include <chrono> // changed here"))
    before = git(source, "diff")
    p = build()
    assert p.returncode == 1 and p.stdout == "" and "does not fit" in p.stderr and "nothing was built" in p.stderr
    assert git(source, "diff") == before and not (source / "cmake.log").exists()


@pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("c++"), reason="Apple's Accelerate only")
def test_same_numbers_as_the_pinned_code(tmp_path, source):
    old = tmp_path / "old.cpp"
    old.write_text((source / FILE).read_text())
    git(source, "apply", str(ROOT / "tools/trellis-cpp/patches/fast-deform-conv.patch"))
    cc = ["c++", "-O3", "-DNDEBUG", "-std=c++17", f"-I{source}/include"]
    new = ["-Wall", "-Wextra", "-Werror", "-DTRELLIS_DEFORM_BLAS", "-DACCELERATE_NEW_LAPACK"]
    subprocess.run([*cc, "-Dtrellis=trellis_old", "-c", str(old), "-o", str(tmp_path / "old.o")], check=True)
    subprocess.run([*cc, *new, "-c", str(source / FILE), "-o", str(tmp_path / "new.o")], check=True)
    subprocess.run([*cc, str(ROOT / "tools/trellis-cpp/tests/deform_conv_check.cpp"), str(tmp_path / "old.o"),
                    str(tmp_path / "new.o"), "-framework", "Accelerate", "-o", str(tmp_path / "check")], check=True)
    # DEFORM_CHECK=real runs BiRefNet's own sizes: minutes, because of the old code
    p = subprocess.run([str(tmp_path / "check"), os.environ.get("DEFORM_CHECK", "small")], capture_output=True, text=True)
    print(p.stdout)
    assert p.returncode == 0 and p.stdout.count("ok Cin=") >= 5 and "DIFFERS" not in p.stdout, p.stdout + p.stderr
