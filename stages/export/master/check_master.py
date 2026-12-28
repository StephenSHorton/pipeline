#!/usr/bin/env python3
"""Check a master GLB against the M9 contract (pipeline docs/roadmap.md, M9; docs/architecture.md, "Export targets").

    check_master.py master.glb [--asset asset.json | --no-asset] [--max-tris N] [--size PX] [--settings settings.json]
                    [--json]

One line per check: `ok`, `FAIL` or `note`/`warn` (information only), each with a check id in brackets. Exit 1 if any
check fails. The contract:

  one low-poly mesh ........ [one_mesh] [triangles] [no_dense] [no_extra_bytes] [material]
  MikkTSpace tangents ...... [attributes] [tangents] [mikktspace] (sane: unit, square to the normal, w = +-1,
                             handedness matches the UVs; mikktspace compares with the C library when it is there)
  delit baseColor .......... [baseColor] present; [delit] declared in asset.json (cannot be seen in pixels)
  metallicRoughness ........ [metallicRoughness] present; [metallic_factor] factor 0 when the map has no metal,
                             not 0 when it has; [metal] metal only where a part is declared metal
  OpenGL normal ............ [normal] present; [normal_green] the pixels read as OpenGL, not DirectX
  occlusion ................ [occlusion] present
  nearest samplers ......... [nearest] every texture, mag and min = NEAREST (9728), no mipmaps
  metres, glTF axes ........ [units] largest side in the plausible range; [transforms] no node rotation or scale;
                             [position_bounds] accessor min/max match the data; [front] declared front (warn only)
  skin and clips if rigged . [rig]
  sizes as settings ........ [texture_size] every map PX x PX; [triangles] at most N
  manifest ................. [manifest] asset.json agrees with the file (sha256, triangles, size)

Mesh checks come from stages/judge/inspect.py, run as it is (it cannot be imported: it shares its name
with Python's own inspect module) and read line by line. Its lines outside the contract (one piece, closed
surface, roughness spread, UV range) are shown as notes. Its metal line is left out: [metal] says it here, with the
same rule and sentence (stages/common/metal.py).
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from glb import GLB, GLBError, NEAREST, material_maps, mesh_positions, world_matrices  # noqa: E402
from maps import green_convention, metal_and_roughness  # noqa: E402
from metal import metal_line  # noqa: E402  (maps.py put stages/common on the path)

INSPECT = HERE.parents[1] / "judge" / "inspect.py"
MAPS = ("baseColor", "metallicRoughness", "normal", "occlusion")

# inspect.py's lines -> (check id, part of the contract?). First match wins.
INSPECT_LINES = [
    (r"^GLB 2\.0", "glb", True),
    (r"^one mesh", "one_mesh", True),
    (r"triangles, limit", "triangles", True),
    (r"^no dense mesh inside", "no_dense", True),
    (r"^no unexplained bytes", "no_extra_bytes", True),
    (r"piece\(s\)", "pieces", False),
    (r"^closed surface", "closed", False),
    (r"^has ", "attributes", True),
    (r"^tangents are unit|^tangent w|^tangents lie square|^green points up the image", "tangents", True),
    (r"^UVs inside", "uv_range", False),
    (r"material$", "material", True),
    (r"^(\w+) texture is missing", "{0}", True),
    (r"^(\w+) texture \d+x\d+", "texture_size", True),
    (r"^(\w+) sampler is nearest", "nearest", False),  # check_master's own sampler check covers every texture
    (r"^(no metal|metal on )", None, False),  # the same sentence as [metal] below: shown once, there
    (r"^roughness runs", "roughness_spread", False),
    (r"^same sampler and UVs", "mr_same_uvs", False),
]


# What is wrong and what to do, added to a failing inspect.py line (its lines are written as the passing claim).
HINTS = {
    "glb": "not a valid GLB 2.0 file",
    "one_mesh": "the master must be ONE mesh with one primitive on one node",
    "triangles": "too many triangles for the setting max_triangles (or none at all)",
    "no_dense": "the file carries mesh data that no primitive uses: a dense mesh must never ship",
    "no_extra_bytes": "the buffer holds bytes nothing uses",
    "attributes": "a required attribute is missing: the master needs POSITION, NORMAL, TEXCOORD_0 and TANGENT (MikkTSpace)",
    "tangents": "the tangents are not sane MikkTSpace tangents: bake them again",
    "material": "the master must have exactly one material",
    "baseColor": "no baseColor texture (delit albedo)",
    "normal": "no normal texture (OpenGL, green up)",
    "occlusion": "no occlusion texture",
    "metallicRoughness": "no metallicRoughness texture",
    "texture_size": "a map is not the size in the setting texture_size",
}


def load_settings(path: Path | None) -> dict:
    doc = json.loads((path or HERE / "settings.json").read_text())
    return {k: v for k, v in doc.items() if not k.startswith("_")}


class Report:
    def __init__(self) -> None:
        self.rows: list[dict] = []

    def add(self, status: str, cid: str, text: str) -> None:
        self.rows.append({"status": status, "id": cid, "text": text})

    def check(self, ok: bool, cid: str, text: str) -> None:
        self.add("ok" if ok else "FAIL", cid, text)

    @property
    def failed(self) -> list[dict]:
        return [r for r in self.rows if r["status"] == "FAIL"]


def run_inspect(path: Path, S: dict, R: Report) -> None:
    if not INSPECT.is_file():
        R.add("FAIL", "inspect", f"inspect.py not found at {INSPECT}")
        return
    cmd = [sys.executable, "-B", str(INSPECT), str(path), "--max-tris", str(S["max_triangles"]), "--size", str(S["texture_size"]), "--roughness-map"]
    p = subprocess.run(cmd, capture_output=True, text=True)
    for line in p.stdout.splitlines()[1:]:
        m = re.match(r"^  (ok|FAIL|warn|note)\s+(.*)$", line)
        if not m:
            continue
        status, text = m.groups()
        if status == "note":
            R.add("note", "inspect", text)
            continue
        for pat, cid, contract in INSPECT_LINES:
            mm = re.search(pat, text)
            if mm and cid is None:
                break
            if mm:
                cid = cid.format(*mm.groups()) if "{" in cid else cid
                if contract:
                    R.add(status, cid, (f"{HINTS[cid]} (inspect.py: {text})" if status == "FAIL" and cid in HINTS else text))
                else:
                    R.add("note" if status == "ok" else "warn", cid, text + "  (outside the M9 contract, or checked below)")
                break
        else:
            R.add(status, "inspect", text)
    if p.returncode not in (0, 1) or "Traceback" in p.stderr:
        last = (p.stderr.strip().splitlines() or ["no output"])[-1]
        R.add("FAIL", "inspect", f"inspect.py stopped part way and could not finish its checks: {last}")


def mikk_compare(g: GLB, lib_path: str, max_deg: float, R: Report) -> None:
    if not lib_path or not Path(lib_path).is_file():
        R.add("note", "mikktspace", f"not compared with the MikkTSpace C library (none at {lib_path!r}); tangents only checked for sanity")
        return
    p = g.J["meshes"][0]["primitives"][0]
    A = p["attributes"]
    if not {"TANGENT", "NORMAL", "TEXCOORD_0"} <= set(A):
        return
    I = g.accessor(p["indices"]).ravel().astype(int)
    f = lambda a: np.ascontiguousarray(a[I].reshape(-1, 3, a.shape[1]), np.float32)
    # The library is fed 1 - v. Measured on the hen: without the flip all 3,318 corners get the other tangent sign,
    # with it none do (glTF's v runs down the image; MikkTSpace is written for v up).
    uv = g.accessor(A["TEXCOORD_0"]).astype(np.float64)
    uv[:, 1] = 1 - uv[:, 1]
    Pc, Nc, Uc = f(g.accessor(A["POSITION"])), f(g.accessor(A["NORMAL"])), f(uv)
    O = np.zeros((len(Pc), 3, 4), np.float32)
    ptr = lambda x: x.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
    lib = ctypes.CDLL(lib_path)
    if not lib.run(len(Pc), ptr(Pc), ptr(Nc), ptr(Uc), ptr(O)):
        R.add("FAIL", "mikktspace", "the MikkTSpace library could not build tangents for this mesh")
        return
    T = g.accessor(A["TANGENT"])[I].reshape(-1, 3, 4).astype(float)
    a, b = T[..., :3], O[..., :3].astype(float)
    cos = (a * b).sum(-1) / np.maximum(np.linalg.norm(a, axis=-1) * np.linalg.norm(b, axis=-1), 1e-12)
    deg = np.degrees(np.arccos(np.clip(cos, -1, 1)))
    sign = (np.sign(T[..., 3]) != np.sign(O[..., 3])).sum()
    R.check(deg.max() <= max_deg and sign == 0, "mikktspace",
            f"tangents match the MikkTSpace C library: worst {deg.max():.3f} deg (limit {max_deg}), {sign} corners with the other sign, {deg.size} corners")


def check(path: Path, S: dict, asset: dict | None, asset_path: Path | None) -> Report:
    R = Report()
    data = path.read_bytes()
    try:
        g = GLB.read(data)
    except GLBError as e:
        R.add("FAIL", "glb", f"cannot read the file: {e}")
        return R
    J = g.J
    run_inspect(path, S, R)

    if J.get("extensionsRequired"):
        R.add("FAIL", "extensions", f"extensionsRequired {J['extensionsRequired']}: an engine without them cannot load the master")
    elif J.get("extensionsUsed"):
        R.add("note", "extensions", f"extensionsUsed {J['extensionsUsed']} (optional)")

    # samplers on every texture
    bad_samplers = 0
    for i, t in enumerate(J.get("textures", [])):
        s = g.sampler_of(i)
        bad_samplers += not (s.get("magFilter") == NEAREST and s.get("minFilter") == NEAREST)
        if not (s.get("magFilter") == NEAREST and s.get("minFilter") == NEAREST):
            R.add("FAIL", "nearest", f"texture {i} ({J['images'][t['source']].get('name', '')}) samples {s.get('magFilter', 'unset')}/{s.get('minFilter', 'unset')}; "
                  f"the master needs NEAREST (9728) for mag and min, no mipmaps; an unset filter lets the engine pick (usually linear)")

    if J.get("textures") and not bad_samplers:
        R.add("ok", "nearest", f"all {len(J['textures'])} textures sample NEAREST for mag and min, no mipmaps")

    # metres and axes
    W = world_matrices(J)
    for i, n in enumerate(J.get("nodes", [])):
        if "mesh" not in n:
            continue
        M = W[i]
        if not np.allclose(M[:3, :3], np.eye(3), atol=1e-6):
            R.add("FAIL", "transforms", f"node {i} ({n.get('name', '')}) is rotated or scaled {np.round(M[:3, :3], 4).tolist()}: put the transform into the vertices so every engine sees glTF axes and metres")
        elif np.abs(M[:3, 3]).max() > 1e-6:
            R.add("note", "transforms", f"node {i} is moved by {np.round(M[:3, 3], 4).tolist()} m")
    if not any(r["id"] == "transforms" and r["status"] == "FAIL" for r in R.rows):
        R.add("ok", "transforms", "mesh node has no rotation or scale: glTF axes (Y up) and file units as they are")
    prims = [(n, p) for n in J.get("meshes", []) for p in n["primitives"]]
    for _, p in prims:
        x = J["accessors"][p["attributes"]["POSITION"]]
        P = g.accessor(p["attributes"]["POSITION"])
        ok = "min" in x and "max" in x and np.allclose(x["min"], P.min(0), atol=1e-5) and np.allclose(x["max"], P.max(0), atol=1e-5)
        if not ok:
            R.add("FAIL", "position_bounds", f"POSITION min/max {x.get('min')}..{x.get('max')} do not match the data {np.round(P.min(0), 4).tolist()}..{np.round(P.max(0), 4).tolist()} (glTF requires them; engines use them for bounds)")
    P = mesh_positions(g)
    if len(P):
        lo, hi = P.min(0), P.max(0)
        side = float((hi - lo).max())
        a, b = S["extent_m"]
        R.check(a <= side <= b, "units", f"largest side {side:.3f} m (size {np.round(hi - lo, 3).tolist()} m), plausible range {a} to {b} m"
                + ("" if a <= side <= b else f": {'centimetres or millimetres?' if side > b else 'too small: metres expected'}; the file cannot prove its units, this is a size check"))
        R.add("note", "grounded", f"lowest point y = {lo[1]:.4f} m")
    front = (asset or {}).get("axes", {}).get("front", None)
    if front is None:
        R.add("note", "front", "front not declared (no asset.json); the contract says +z")
    elif front != "+z":
        R.add("warn", "front", f"asset.json says the asset faces {front}, the contract says +z: exporters will show it turned")
    else:
        R.add("ok", "front", "declared front +z (declared, not measured)")

    # material
    mats = J.get("materials", [])
    if mats and prims:
        m = mats[0]
        slots = material_maps(m)
        if "normal" in slots:
            gc = green_convention(g, S["normal_green_ratio"], S["normal_green_min_signal"])
            if gc["verdict"] == "DirectX":
                R.add("FAIL", "normal_green", f"normal map looks DirectX (green down): {gc['why']} (curl {gc['curl_as_opengl']} as OpenGL, {gc['curl_as_directx']} as DirectX). Flip green for the master; only the Unreal exporter flips it")
            elif gc["verdict"] == "OpenGL":
                R.add("ok", "normal_green", f"normal map reads as OpenGL (green up): {gc['why']}")
            else:
                R.add("note", "normal_green", f"normal map convention: {gc['verdict']}: {gc.get('why', '')}")
        if "metallicRoughness" in slots:
            mr = metal_and_roughness(g)
            mf = mr["metallicFactor"]
            said = metal_line(mr["metal"])
            if mr["blue_zero_everywhere"] and mf != 0:
                R.add("FAIL", "metallic_factor", f"metallicFactor is {mf} but the map's blue (metal) channel is 0 everywhere: set the factor to 0 (master.py does); an engine that ignores the map shows metal")
            elif not mr["blue_zero_everywhere"] and mf == 0:
                R.add("FAIL", "metallic_factor", f"the map has metal (blue up to {mr['blue_max']}) but metallicFactor 0 switches it off")
            else:
                R.add("ok", "metallic_factor", f"metallicFactor {mf} agrees with the map: {said}")
            mode = S["metal"]
            if mode != "any" and mr["metal_share"] > 0:
                metal_parts = [k for k, v in ((asset or {}).get("parts") or {}).get("parts", {}).items() if v.get("metal")]
                if mode == "none" or not metal_parts:
                    R.add("FAIL", "metal", f"{said} but no part is declared metal"
                          + ("" if asset else " (no asset.json)") + ": metal only on metal parts")
                else:
                    R.add("ok", "metal", f"{said}; parts declared metal: {metal_parts}")
            else:
                R.add("ok", "metal", said if mr["metal_share"] == 0 else f"{said}: not checked (setting metal = any)")
        tex = J.get("textures", [])
        sizes = {}
        for name in MAPS:
            if name in slots:
                px = g.texture_pixels(slots[name]["index"])
                sizes[name] = px.shape[1::-1]
        if len(set(sizes.values())) > 1:
            R.add("FAIL", "texture_size", f"maps differ in size: {sizes}")
        mikk_compare(g, S.get("mikktspace_lib", "") or os.environ.get("PIPELINE_MIKK", ""), S.get("mikktspace_max_deg", 0.5), R)

    # delit is a statement, not something pixels show
    if asset is None:
        R.add("FAIL", "delit", "base colour delit? not declared: no asset.json beside the master (master.py writes it)")
    else:
        d = (asset.get("material") or {}).get("delit") or {}
        R.check(d.get("delit") is True, "delit", "base colour declared delit" + (f" ({d.get('report')})" if d.get("report") else "") if d.get("delit") is True
                else f"base colour is {'declared NOT delit' if d.get('delit') is False else 'not declared delit'} in asset.json: the master needs light taken out of the albedo")

    # rig
    skins = J.get("skins", [])
    if skins:
        has = all({"JOINTS_0", "WEIGHTS_0"} <= set(p["attributes"]) for _, p in prims)
        R.check(has and bool(J.get("animations")), "rig", f"rigged: {len(skins)} skin(s), JOINTS_0/WEIGHTS_0 {'present' if has else 'MISSING'}, {len(J.get('animations', []))} clip(s)")
    else:
        R.add("note", "rig", "no skin: a static prop")

    # manifest agreement
    if asset is not None:
        sha = hashlib.sha256(data).hexdigest()
        man = asset.get("master", {})
        R.check(man.get("sha256") == sha, "manifest", f"asset.json's sha256 {'matches' if man.get('sha256') == sha else 'does NOT match'} the file ({sha[:16]}...)")
        if len(P):
            size = [round(float(v), 4) for v in hi - lo]
            said = [asset.get("size_m", {}).get(k) for k in "xyz"]
            R.check(said == size, "manifest", f"asset.json size {said} m {'matches' if said == size else 'does not match'} the bounds {size}")
        if asset.get("format") != "pipeline-asset":
            R.add("FAIL", "manifest", f"asset.json format {asset.get('format')!r}, expected 'pipeline-asset'")
        if asset.get("inside"):      # saved with its inside parts kept (D61): the second file, beside this one
            import with_inside
            for r in with_inside.check(g, asset_path.parent, asset):
                R.add(r["status"], r["id"], r["text"])
    return R


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", type=Path)
    ap.add_argument("--asset", type=Path, default=None, help="asset.json (default: the one beside the file, if any)")
    ap.add_argument("--no-asset", action="store_true", help="check the GLB alone")
    ap.add_argument("--settings", type=Path, default=None)
    ap.add_argument("--max-tris", type=int, default=None)
    ap.add_argument("--size", type=int, default=None, help="texture size in pixels")
    ap.add_argument("--json", action="store_true", help="print the rows as JSON")
    a = ap.parse_args(argv)
    S = load_settings(a.settings)
    if a.max_tris is not None:
        S["max_triangles"] = a.max_tris
    if a.size is not None:
        S["texture_size"] = a.size
    asset_path = None if a.no_asset else (a.asset or (a.file.parent / "asset.json"))
    asset = json.loads(asset_path.read_text()) if asset_path and asset_path.is_file() else None
    R = check(a.file, S, asset, asset_path if asset else None)
    if a.json:
        print(json.dumps({"file": str(a.file), "passed": not R.failed, "rows": R.rows}, indent=2))
    else:
        print(f"{a.file}" + (f"  (with {asset_path})" if asset else "  (no asset.json)"))
        for r in R.rows:
            print(f"  {r['status']:<5} [{r['id']}] {r['text']}")
        print(f"  {'FAILED ' + str(len(R.failed)) + ' check(s): ' + ', '.join(sorted({r['id'] for r in R.failed})) if R.failed else 'PASS'}")
    return 1 if R.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
