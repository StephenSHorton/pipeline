"""The 3D stage's Build step: crafted Forma parts on or beside the AI mesh (bin/forma, built from forma/).

The script is out/<stem>/forma/model.forma. It can load("../mesh.glb"), the picked 3D version (picking a version
copies its files into place, so the path always holds the pick). Running it writes, beside the script:

    model.glb    every part in one file (forma eval --scene): the AI mesh with its UVs and textures, and the crafted
                 parts, each with its own material
    preview.png  forma's render of every part
    build.json   forma's report (parts, triangles, warnings) and which 3D version the script was run on

and saves them as a version of the build stage (scripts/flow.py), made from the picked mesh version: when that pick
moves, the Build version reads as stale until it is built again. The order in 3D is shape -> Build -> remesh ->
paint -> rig -> stack; Forma's own remesh and decimate are not used (Pipeline's passes won the trial).

    GET  /forma/<stem>   {script, saved, glb, report, forma}: the script on disk, or a starter that loads the mesh
    POST /forma/<stem>   {script, note?}: write the script, run it, save a Build version; answers with the flow state
    POST /forma/<stem>/revise   {words, script?}: a text model edits the script by the words, then as POST above
                                (scripts/forma_revise.py)

A script that fails is reported with forma's own words and leaves the last good version as it was: it is tried as
dot-files in forma/ (flow.py skips dot-files), and only moved into place when forma wrote a model.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import unquote

import flow
from factory_env import check_stem, stem_dir

FOLDER = "forma"
SCRIPT = "model.forma"
GLB = "model.glb"
PREVIEW = "preview.png"
REPORT = "build.json"
# Tried first as these, beside the real files, so load("../mesh.glb") resolves the same way.
DRAFT = {SCRIPT: ".draft.forma", GLB: ".draft.glb", PREVIEW: ".draft.png"}
TIMEOUT_S = 300
MAX_SCRIPT = 512 * 1024
# The AI mesh a starter script loads: the shape (generate.sh's mesh.glb), else the painted model.
MESH_FILES = ("mesh.glb", "textured.glb")


class BuildError(ValueError):
    def __init__(self, message: str, status: int = 400, report: dict | None = None):
        super().__init__(message)
        self.status = status
        self.report = report


def forma_bin(root: Path) -> Path:
    """The forma the installed app ships (Pipeline.app/Contents/MacOS/forma, which the host names in PIPELINE_FORMA),
    else <root>/bin/forma (scripts/build_forma.sh in a checkout)."""
    shipped = os.environ.get("PIPELINE_FORMA", "")
    if shipped and Path(shipped).is_file() and os.access(shipped, os.X_OK):
        return Path(shipped)
    return Path(root) / "bin" / "forma"


def has_forma(root: Path) -> bool:
    p = forma_bin(root)
    return p.is_file() and os.access(p, os.X_OK)


def starter(folder: Path) -> str:
    """A first script: the picked 3D version loaded, and where crafted parts go."""
    mesh = next((m for m in MESH_FILES if (folder / m).is_file()), "")
    lines = [
        "# Build: crafted parts on or beside the AI mesh. Forma is Z-up, in metres; comments start with #.",
        "# Edit this script and press Build: each build is a new version. `bin/forma spec` lists the language.",
    ]
    if mesh:
        lines += ["# The picked 3D version, with its UVs and textures:", f'body = load("../{mesh}")']
    else:
        lines += ["# No 3D version yet: once there is one, load it with", '# body = load("../mesh.glb")']
    lines += [
        "# A crafted part, for example:",
        '# antenna = cyl(0.02, 0.6) | move(0, 0, 0.8) | mat("steel", color=(0.6, 0.6, 0.65))',
        "",
    ]
    return "\n".join(lines)


def read(root: Path, stem: str) -> dict[str, Any]:
    folder = stem_dir(root, stem)
    if not folder.is_dir():
        raise FileNotFoundError(f"no asset {stem!r}")
    here = folder / FOLDER
    script = here / SCRIPT
    report = None
    if (here / REPORT).is_file():
        try:
            report = json.loads((here / REPORT).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            report = None
    return {
        "ok": True,
        "stem": stem,
        "script": script.read_text(encoding="utf-8") if script.is_file() else starter(folder),
        "saved": script.is_file(),
        "glb": f"{FOLDER}/{GLB}" if (here / GLB).is_file() else "",
        "report": report,
        "forma": has_forma(root),
        "reviser": _has_reviser(),
    }


def _has_reviser() -> bool:
    from forma_revise import has_reviser  # forma_revise builds through this module

    return has_reviser()


def _picked(root: Path, stem: str, stage: str) -> str | None:
    return flow.read_manifest(stem_dir(root, stem))["stages"][stage]["pick"]


def _clear_drafts(here: Path) -> None:
    for name in DRAFT.values():
        (here / name).unlink(missing_ok=True)


def run_forma(root: Path, here: Path) -> dict[str, Any]:
    """Run the draft script; on success the drafts hold the model and its picture. Raises BuildError with forma's words."""
    cmd = [str(forma_bin(root)), "eval", "--json", "--scene", "--out", DRAFT[GLB], "--render", DRAFT[PREVIEW], DRAFT[SCRIPT]]
    try:
        r = subprocess.run(cmd, cwd=here, capture_output=True, text=True, timeout=TIMEOUT_S)
    except subprocess.TimeoutExpired as e:
        raise BuildError(f"forma took longer than {TIMEOUT_S} s", 504) from e
    try:
        obs = json.loads(r.stdout.strip().splitlines()[-1]) if r.stdout.strip() else {}
    except (ValueError, IndexError):
        obs = {}
    if r.returncode != 0 or not (here / DRAFT[GLB]).is_file():
        words = (obs.get("text") or obs.get("error") or r.stderr or r.stdout or "").strip()
        if r.returncode == 4:
            words = "Over the triangle budget, nothing was written.\n" + words
        raise BuildError(words or f"forma failed (exit {r.returncode})", 422, obs or None)
    return obs


def build(root: Path, stem: str, script: str, note: str = "") -> dict[str, Any]:
    """Write the script, run it, and save the result as a Build version made from the picked 3D version."""
    root = Path(root)
    folder = stem_dir(root, stem)
    if not folder.is_dir():
        raise FileNotFoundError(f"no asset {stem!r}")
    if not isinstance(script, str) or not script.strip():
        raise BuildError("the script is empty")
    if len(script.encode("utf-8")) > MAX_SCRIPT:
        raise BuildError("the script is over 512 KB")
    if not has_forma(root):
        raise BuildError("bin/forma is missing: run scripts/build_forma.sh (needs Rust's cargo)", 503)
    if not script.endswith("\n"):
        script += "\n"
    # The mesh on disk becomes a version first, so the Build version can say which one it was made from.
    flow.autosave(root, stem, ("mesh",))
    here = folder / FOLDER
    here.mkdir(parents=True, exist_ok=True)
    data = flow.read_manifest(folder)
    entry = data["stages"]["build"]
    picked = next((t for t in entry["takes"] if t.get("id") == entry["pick"]), None)
    current = here / SCRIPT
    # The same script on the same 3D version: nothing to build, keep the version that is picked.
    st = flow.state(root, stem)
    now = next(s for s in st["stages"] if s["stage"] == "build")
    if (
        picked
        and current.is_file()
        and current.read_text(encoding="utf-8") == script
        and (here / GLB).is_file()
        and not now["stale"]
        and not now["unsaved"]
    ):
        return {**st, "take": picked, "created": False}
    _clear_drafts(here)
    (here / DRAFT[SCRIPT]).write_text(script, encoding="utf-8")
    try:
        obs = run_forma(root, here)
    except BuildError:
        _clear_drafts(here)
        raise
    report = {
        "made": int(time.time()),
        "mesh_take": _picked(root, stem, "mesh"),
        "loads": sorted({m for m in MESH_FILES if f"../{m}" in script}),
        "ok": bool(obs.get("ok", True)),
        "text": obs.get("text", ""),
        "warnings": obs.get("warnings", []),
        "parts": {k: {"tris": v.get("tris"), "watertight": v.get("watertight")} for k, v in (obs.get("parts") or {}).items()},
    }
    for name in (SCRIPT, GLB, PREVIEW):
        draft = here / DRAFT[name]
        if draft.is_file():
            draft.replace(here / name)
        else:
            (here / name).unlink(missing_ok=True)
    (here / REPORT).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    _clear_drafts(here)
    saved = flow.snapshot(root, stem, "build", note=note or "Built")
    return {**flow.state(root, stem), "take": saved["take"], "created": saved["created"], "report": report}


def _json(payload: dict, status: int = 200) -> tuple[int, bytes, str]:
    return status, json.dumps(payload, indent=2).encode("utf-8") + b"\n", "application/json; charset=utf-8"


def handle(
    root: Path, method: str, path: str, body: bytes, busy: Callable[[str], bool] = lambda stem: False
) -> tuple[int, bytes, str] | None:
    """GET /forma/<stem>, POST /forma/<stem> and POST /forma/<stem>/revise. None when the path is not ours."""
    parts = [p for p in unquote(path).split("/") if p]
    if not parts or parts[0] != FOLDER:
        return None
    revise = len(parts) == 3 and parts[2] == "revise" and method == "POST"
    if not (revise or (len(parts) == 2 and method in ("GET", "POST"))):
        return _json({"ok": False, "error": f"not found: {method} {path}"}, 404)
    try:
        stem = check_stem(parts[1])
    except ValueError as e:
        return _json({"ok": False, "error": str(e)}, 400)
    try:
        if method == "GET":
            return _json(read(root, stem))
        if busy(stem):
            return _json({"ok": False, "error": "a job is writing this asset", "busy": True}, 409)
        payload = json.loads(body.decode("utf-8") or "{}") if body else {}
        if not isinstance(payload, dict):
            raise BuildError("the body must be a JSON object")
        if revise:
            import forma_revise

            return _json(forma_revise.revise(root, stem, payload.get("words"), payload.get("script")))
        return _json(build(root, stem, payload.get("script"), str(payload.get("note") or "")))
    except json.JSONDecodeError as e:
        return _json({"ok": False, "error": f"invalid JSON: {e}"}, 400)
    except FileNotFoundError as e:
        return _json({"ok": False, "error": str(e)}, 404)
    except BuildError as e:
        return _json({"ok": False, "error": str(e), "report": e.report}, e.status)
    except flow.FlowError as e:
        return _json({"ok": False, "error": str(e)}, 400)
