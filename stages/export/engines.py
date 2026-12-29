"""The engine exporters as bin/make-asset and rewrite.py run them, and an asset's real height (docs/decisions.md D31).

The height is metres from the model's lowest point to its highest (a horse's ears count). It belongs to the asset, in
ASSET_DIR/height.json, and is applied only here, to the copies each exporter writes: the master GLB, the maps and everything
the bake read keep the size the model was made at. An exporter told no height writes the very bytes it always did."""
from __future__ import annotations

import json
import math
import re
import struct
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXPORTERS = {"sbox": "export_sbox.py", "unreal": "export_unreal.py", "roblox": "export_roblox.py"}
MIN_M, MAX_M = 0.01, 1000.0  # the same range as app/core/src/height.rs
INCH = 0.0254


def good_height(h) -> bool:
    return isinstance(h, (int, float)) and not isinstance(h, bool) and math.isfinite(h) and MIN_M <= h <= MAX_M


def height_arg(text: str) -> float:
    """--height's value, for argparse."""
    h = float(text)
    if not good_height(h):
        raise ValueError(f"a height is {MIN_M} to {MAX_M:g} metres")
    return h


def asset_height(asset: Path) -> float | None:
    """The asset's real height in metres. None: not known (no file, or nobody could tell), and then the game files keep the
    size the model was made at."""
    f = asset / "height.json"
    try:
        said = json.loads(f.read_text())
        h = said.get("metres")
    except FileNotFoundError:
        return None
    except (OSError, ValueError, AttributeError):
        print(f"  note  [height] {f.name} cannot be read: the game files keep the model's own size", flush=True)
        return None
    if said.get("by") not in ("you", "guess"):  # the app does not take it either
        print(f"  note  [height] {f.name} does not say who set it: the game files keep the model's own size", flush=True)
        return None
    if h is not None and not good_height(h):
        print(f"  note  [height] {h!r} is not a height: the game files keep the model's own size", flush=True)
        return None
    return h


def factor(height: float | None, positions) -> float:
    """What to multiply the model's metres by so it stands `height` tall. `positions`: its vertices, y up."""
    if height is None:
        return 1.0
    tall = float(positions[:, 1].max()) - float(positions[:, 1].min())
    if not tall > 0:
        raise SystemExit("the model has no height to scale")
    return height / tall


def command(py: str, eng: str, folder: Path, settings: dict, height: float | None) -> list:
    """One exporter's command line for an asset's merged settings."""
    own = settings["export_settings"].get(eng, {})
    text = lambda v: v if isinstance(v, str) and eng != "unreal" else json.dumps(v)
    sets = [x for k, v in own.items() for x in ("--set", f"{k}={text(v)}")]
    return [py, "-B", HERE / eng / EXPORTERS[eng], folder, *sets, *([] if height is None else ["--height", json.dumps(height)])]


def _glb_extent(path: Path) -> float:
    """The y extent of a one-mesh GLB, from the vertices themselves."""
    b = path.read_bytes()
    n = struct.unpack_from("<I", b, 12)[0]
    doc = json.loads(b[20:20 + n])
    acc = doc["accessors"][doc["meshes"][0]["primitives"][0]["attributes"]["POSITION"]]
    view = doc["bufferViews"][acc["bufferView"]]
    at = 28 + n + view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    step = view.get("byteStride", 12)
    ys = [struct.unpack_from("<f", b, at + i * step + 4)[0] for i in range(acc["count"])]
    return max(ys) - min(ys)


def measured(eng: str, out: Path) -> float:
    """How tall the mesh in an engine's written folder stands, in metres, read back from the file in that engine's own unit:
    inches for s&box (a rigged model's FBX: centimetres and the .vmdl's scale, D67), metres for Unreal (its importer makes them centimetres), studs for Roblox."""
    man = json.loads((out / "manifest.json").read_text())
    s = man["settings"] if eng != "unreal" else {}
    if eng == "sbox" and man["mesh"]["file"].endswith(".fbx"):
        import fbx_read
        ys = fbx_read.read(out / man["mesh"]["file"]).points[:, 1]
        scale = float(re.findall(r"^\s*scale = ([\d.]+)", next(out.glob("models/**/*.vmdl")).read_text(), re.M)[0])
        return float(ys.max() - ys.min()) * scale / s["units_per_metre"]
    if eng == "sbox":
        ys = [float(line.split()[2]) for line in (out / man["mesh"]["file"]).read_text().splitlines() if line.startswith("v ")]
        return (max(ys) - min(ys)) / s.get("units_per_metre", 1 / INCH)
    if eng == "unreal":
        return _glb_extent(out / man["mesh"]["file"])
    tall = _glb_extent(next(out / f for f in man["files"] if f.endswith(".glb")))
    return tall * s["metres_per_stud"] if s["mesh_units"] == "studs" else tall


def stands(eng: str, out: Path, height: float) -> bool:
    try:
        return abs(measured(eng, out) - height) <= 1e-4 * height + 1e-5
    except (OSError, KeyError, ValueError, StopIteration, struct.error):
        return False
