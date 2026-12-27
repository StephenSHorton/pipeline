"""The edit commands over HTTP, as a cold AI calls them with curl: bridge_check.py (every command, with its refusals)
and the bark replay (replay.py) against a dev bridge on scratch settings and a scratch copy of the farm set. The bridge
binary is read from PIPELINE_BRIDGE, else the newest target*/debug/pipeline-bridge in the checkout; without one, or
without the farm dog (PIPELINE_ASSETS), this skips. The bridge runs on a free loopback port and is stopped by its own
handle; nothing outside the test's folder is written. No model, no window, no sound."""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
import bridge_check  # noqa: E402

ASSETS = Path(os.environ.get("PIPELINE_ASSETS") or ROOT.parent / "pipeline-assets")
FARM = ASSETS / "app" / "farm-gen"


def bridge() -> Path | None:
    if os.environ.get("PIPELINE_BRIDGE"):
        return Path(os.environ["PIPELINE_BRIDGE"])
    found = sorted(ROOT.glob("target*/debug/pipeline-bridge"), key=lambda p: p.stat().st_mtime)
    return found[-1] if found else None


BIN = bridge()
if BIN is None or not BIN.is_file():
    pytest.skip("no pipeline-bridge built (set PIPELINE_BRIDGE)", allow_module_level=True)
if not (FARM / "dog" / "takes" / "2").is_dir():
    pytest.skip(f"the farm set is not under {ASSETS} (set PIPELINE_ASSETS)", allow_module_level=True)


def free_port() -> int:
    """A free port from 5600 to 5699 (the dev bridges' own range)."""
    for port in range(5600, 5700):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    pytest.skip("no free port from 5600 to 5699")


@pytest.fixture()
def served(tmp_path):
    farm = tmp_path / "farm-gen"
    # only the dog, as a copy (cp -c where the disk can clone): the real set is never written
    (farm).mkdir()
    for f in FARM.iterdir():
        if f.is_file():
            shutil.copy2(f, farm / f.name)
    subprocess.run(["cp", "-Rc", str(FARM / "dog"), str(farm / "dog")], check=True)
    shutil.rmtree(farm / "dog" / "edits", ignore_errors=True)
    for take in (farm / "dog" / "takes").iterdir():      # the replay edits Version 2 and saves the next one, 3
        if take.name.isdigit() and int(take.name) > 2:
            shutil.rmtree(take)
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    py = os.environ.get("PY") or sys.executable
    (cfg / "settings.json").write_text(json.dumps({"pipeline": str(ROOT), "py": py, "note_agent": "off"}))
    port = free_port()
    p = subprocess.Popen([str(BIN), "--settings", str(cfg / "settings.json"), "--port", str(port)],
                         stdout=open(tmp_path / "bridge.log", "w"), stderr=subprocess.STDOUT)
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(f"{url}/api", timeout=1).read()
                break
            except OSError:
                time.sleep(0.1)
        req = urllib.request.Request(f"{url}/api/open_set", data=json.dumps({"path": str(farm)}).encode(), method="POST")
        urllib.request.urlopen(req, timeout=30).read()
        yield url, farm / "dog"
    finally:
        p.terminate()
        p.wait(10)


def test_every_command_over_http_then_the_bark(served, tmp_path):
    url, dog = served
    real = lambda: {str(p.relative_to(FARM)): p.stat().st_mtime_ns for p in (FARM / "dog" / "takes").rglob("*")}
    before = real()
    out = tmp_path / "out"
    code = bridge_check.main(["--url", url, "--asset", str(dog), "--from", "2", "--replay", "--out", str(out)])
    assert code == 0, (out / "bridge_check.json").read_text()[-4000:] if (out / "bridge_check.json").is_file() else code
    v3 = dog / "takes" / "3"
    assert (v3 / "version.json").is_file() and (v3 / "export" / "dog" / "master.glb").is_file()
    assert real() == before, "the real farm set is not written"
