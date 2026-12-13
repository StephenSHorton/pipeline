#!/usr/bin/env python3
"""M9: write the engine-neutral master GLB and its asset.json.

    master.py FINISHED.glb STEM [--out EXPORT_ROOT] [--parts parts.json] [--delit-report light.json | --delit yes|no]
              [--front +z] [--source TEXT] [--licence TEXT] [--author TEXT] [--settings settings.json]

Writes EXPORT_ROOT/STEM/master.glb and EXPORT_ROOT/STEM/asset.json, then runs check_master.py on them. Only those
two files are replaced; engine subfolders that the M10 exporters write next to them are left alone.

The master is the finished GLB, byte for byte, with one possible change:

  metallicFactor -> 0 on a material whose metallicRoughness map has blue (metal) = 0 in every texel. glTF
  multiplies the two, so the look is identical, and an engine that ignores the map no longer shows metal.

The change is made in the JSON chunk's text, so nothing else moves: the BIN chunk (mesh, tangents, every PNG) is
the same bytes, and the JSON is the same text except for the number. When the new number is not the same length
the JSON is padded again and both length fields follow. asset.json lists every change with its byte offset.

The layout follows pipeline-legacy:scripts/export_asset.py (one folder per asset, asset.json, format
"pipeline-asset"), at version 2: a master GLB at the top, the old 3d/ roles gone, and new fields for real-world
size, triangle count, texture size, parts, provenance and a collider suggestion.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from glb import GLB, NEAREST, material_maps, mesh_positions  # noqa: E402
from maps import green_convention, metal_and_roughness, triangle_ids  # noqa: E402

FORMAT = "pipeline-asset"
VERSION = 2
CONTRACT = "pipeline master GLB, roadmap M9 (v1)"
MASTER = "master.glb"
MANIFEST = "asset.json"
SAFE_STEM = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")


def load_settings(path: Path | None) -> dict:
    doc = json.loads((path or HERE / "settings.json").read_text())
    return {k: v for k, v in doc.items() if not k.startswith("_")}


def made_time() -> int:
    """Seconds since 1970 for asset.json's "made". SOURCE_DATE_EPOCH (the reproducible-builds convention) fixes it,
    so a re-run can be compared byte for byte; otherwise it is the time now, as before."""
    v = os.environ.get("SOURCE_DATE_EPOCH", "").strip()
    return int(v) if v else int(time.time())


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


# the one edit -----------------------------------------------------------------------------------------------------
FACTOR = re.compile(rb'("metallicFactor"\s*:\s*)(-?[0-9][0-9.eE+-]*)')
PBR_OPEN = re.compile(rb'"pbrMetallicRoughness"\s*:\s*\{')


def metal_fixes(g: GLB) -> list[int]:
    """Materials whose map has no metal anywhere but whose factor is not 0."""
    out = []
    for i, m in enumerate(g.J.get("materials", [])):
        pbr = m.get("pbrMetallicRoughness", {})
        if pbr.get("metallicRoughnessTexture") is None or pbr.get("metallicFactor", 1.0) == 0:
            continue
        if metal_and_roughness(g, i)["blue_zero_everywhere"]:
            out.append(i)
    return out


def patch_json(text: bytes, J: dict, fix: list[int]) -> tuple[bytes, list[dict], bool]:
    """Set metallicFactor to 0 on the listed materials by editing the JSON text. Returns (text, changes,
    re_serialised). Each patch is proven by parsing the result and comparing it with the intended document; if the
    text cannot be matched up safely the JSON is written fresh instead (and the result says so)."""
    want = copy.deepcopy(J)
    changes = []
    for i in fix:
        pbr = want["materials"][i]["pbrMetallicRoughness"]
        changes.append({"path": f"materials[{i}].pbrMetallicRoughness.metallicFactor", "from": pbr.get("metallicFactor", "absent (means 1)"), "to": 0,
                        "why": "the metallicRoughness map's blue (metal) channel is 0 in every texel; glTF multiplies the two, so the look is the same, and an engine that ignores the map no longer shows metal"})
        pbr["metallicFactor"] = 0
    if not fix:
        return text, [], False
    # Which material does each explicit factor / pbr block belong to? In order of the materials array.
    explicit = [i for i, m in enumerate(J["materials"]) if "metallicFactor" in m.get("pbrMetallicRoughness", {})]
    hits, opens = list(FACTOR.finditer(text)), list(PBR_OPEN.finditer(text))
    new, shift = bytearray(text), 0
    edits = []
    if len(hits) == len(explicit) and len(opens) == len(J["materials"]):
        for i in fix:
            if i in explicit:
                h = hits[explicit.index(i)]
                old = h.group(2)
                rep = b"0.0" if b"." in old else b"0"
                a, b = h.start(2) + shift, h.end(2) + shift
                edits.append((a - shift, old, rep))
            else:
                o = opens[i]
                a = b = o.end() + shift
                rep = b'"metallicFactor":0,' if not re.match(rb"\s*\}", text[o.end():]) else b'"metallicFactor":0'
                edits.append((a - shift, b"", rep))
            new[a:b] = rep
            shift += len(rep) - (b - a)
        out = bytes(new)
        if len(out) != len(text):
            out = out.rstrip(b" ") + b" " * (-len(out.rstrip(b" ")) % 4)
        try:
            ok = json.loads(out) == want
        except ValueError:
            ok = False
        if ok:
            for c, (at, old, rep) in zip(changes, edits):
                c["json_chunk_offset"] = at
                c["file_offset"] = 20 + at
                c["text"] = {"from": old.decode(), "to": rep.decode()}
            return out, changes, False
    fresh = json.dumps(want, separators=(",", ":")).encode()
    return fresh + b" " * (-len(fresh) % 4), changes, True


def build_master(src_bytes: bytes) -> tuple[bytes, list[dict], dict]:
    g = GLB.read(src_bytes)
    text, changes, fresh = patch_json(g.json_text, g.J, metal_fixes(g))
    out = GLB(text, g.bin).to_bytes() if changes else src_bytes
    # Prove it: the BIN chunk is the same bytes and the JSON differs only where we said.
    m = GLB.read(out)
    assert m.bin == g.bin, "BIN chunk changed"
    expect = copy.deepcopy(g.J)
    for c in changes:
        i = int(re.search(r"\[(\d+)\]", c["path"]).group(1))
        expect["materials"][i]["pbrMetallicRoughness"]["metallicFactor"] = 0
    assert m.J == expect, "JSON changed beyond the listed fields"
    diff = [i for i, (a, b) in enumerate(zip(src_bytes, out)) if a != b] if len(out) == len(src_bytes) else None
    proof = {
        "bin_chunk_identical": True,
        "json_identical_except_changes": True,
        "json_re_serialised": fresh,
        "same_length": len(out) == len(src_bytes),
        "bytes_differing": len(diff) if diff is not None else "length changed",
        "differing_offsets": diff[:16] if diff is not None else None,
    }
    return out, changes, proof


# describing it ----------------------------------------------------------------------------------------------------
def r(x, n=4):
    return [round(float(v), n) for v in x] if np.ndim(x) else round(float(x), n)


def collider(P: np.ndarray, max_points: int) -> dict:
    lo, hi = P.min(0), P.max(0)
    out: dict = {"box": {"center_m": r((lo + hi) / 2), "size_m": r(hi - lo), "volume_m3": r(np.prod(hi - lo), 5)}}
    try:
        from scipy.spatial import ConvexHull

        full = ConvexHull(P)
        pts = P[full.vertices]
        how = "exact convex hull"
        if len(pts) > max_points:
            k = np.arange(max_points) + 0.5  # Fibonacci directions; keep the farthest point each way
            phi, th = np.arccos(1 - 2 * k / max_points), np.pi * (1 + 5 ** 0.5) * k
            D = np.c_[np.cos(th) * np.sin(phi), np.sin(th) * np.sin(phi), np.cos(phi)]
            pts = pts[np.unique((pts @ D.T).argmax(0))]
            how = f"convex hull of the farthest vertex in each of {max_points} directions (sits inside the exact hull)"
        hull = ConvexHull(pts)
        out["hull"] = {
            "how": how, "points_m": [r(p) for p in pts[hull.vertices]], "point_count": int(len(hull.vertices)),
            "faces": int(len(hull.simplices)), "volume_m3": r(hull.volume, 5),
            "share_of_exact_hull_volume": r(hull.volume / full.volume, 3), "exact_hull_points": int(len(full.vertices)),
        }
    except Exception as e:  # a flat or tiny mesh has no hull; the box still stands
        out["hull"] = {"skipped": str(e).splitlines()[0]}
    out["suggest"] = "hull" if "points_m" in out.get("hull", {}) else "box"
    return out


def parts_summary(path: Path, g: GLB) -> dict:
    """Per-part material from a parts report (stages/bake/parts.py's parts.json), plus how much of the low-poly's
    roughness map, inside the UVs, carries each part's roughness value."""
    doc = json.loads(path.read_text())
    parts = doc.get("parts") or {}
    mr = metal_and_roughness(g)
    prim = g.J["meshes"][0]["primitives"][0]
    covered = None
    if mr.get("has_map"):
        G = mr["green"].astype(float) / 255 * mr["roughnessFactor"]
        T = triangle_ids(g, prim, G.shape[1], G.shape[0])
        covered = G[T > 0]
    rows, claimed = {}, np.zeros(0 if covered is None else len(covered), bool)
    values = [p.get("roughness") for p in parts.values()]
    for name, p in parts.items():
        row = {"roughness": p.get("roughness"), "metal": bool(p.get("metal", False)),
               "surface_share": p.get("surface_share"), "median_colour": p.get("median_colour")}
        if "metal" not in p:
            row["metal_note"] = "the parts report has no metal field; taken as not metal"
        if covered is not None and p.get("roughness") is not None:
            hit = np.abs(covered - p["roughness"]) <= 0.6 / 255
            claimed |= hit
            row["map_share"] = r(hit.mean())
            if values.count(p["roughness"]) > 1:
                row["map_share_note"] = "another part has the same roughness; the share counts both"
        rows[name] = row
    out = {"from": path.name, "parts": rows}
    if covered is not None:
        out["map_share_no_part"] = r(1 - claimed.mean())
        out["map_share_note"] = "share of texels inside the UVs whose roughness equals the part's value; texels between parts (filtered edges) count as no part"
    if doc.get("missing"):
        out["missing"] = doc["missing"]
    return out


def describe(data: bytes, settings: dict, parts: Path | None, delit: dict, front: str) -> dict:
    g = GLB.read(data)
    J = g.J
    P = mesh_positions(g)
    lo, hi = P.min(0), P.max(0)
    prims = [p for m in J["meshes"] for p in m["primitives"]]
    tris = sum((J["accessors"][p["indices"]]["count"] if "indices" in p else J["accessors"][p["attributes"]["POSITION"]]["count"]) // 3 for p in prims)
    m0 = J["materials"][0] if J.get("materials") else {}
    maps = {}
    for name, slot in material_maps(m0).items():
        px = g.texture_pixels(slot["index"])
        s = g.sampler_of(slot["index"])
        img = J["images"][J["textures"][slot["index"]]["source"]]
        maps[name] = {"size": [int(px.shape[1]), int(px.shape[0])], "mime": img.get("mimeType"), "texcoord": slot.get("texCoord", 0),
                      "sampler": {"mag": s.get("magFilter"), "min": s.get("minFilter"), "wrapS": s.get("wrapS", 10497), "wrapT": s.get("wrapT", 10497)},
                      "nearest": s.get("magFilter") == NEAREST and s.get("minFilter") == NEAREST}
        if name == "normal":
            maps[name]["scale"] = slot.get("scale", 1.0)
        if name == "occlusion":
            maps[name]["strength"] = slot.get("strength", 1.0)
    sizes = {tuple(v["size"]) for v in maps.values()}
    mr = metal_and_roughness(g)
    pbr = m0.get("pbrMetallicRoughness", {})
    gc = green_convention(g, settings["normal_green_ratio"], settings["normal_green_min_signal"])
    attrs = sorted(prims[0]["attributes"]) if prims else []
    skins = J.get("skins", [])
    doc = {
        "size_m": dict(zip("xyz", r(hi - lo))),
        "bounds_m": {"min": r(lo), "max": r(hi)},
        "units": "metres (glTF), as the file says; check_master.py only checks the size is plausible",
        "axes": {"up": "+y", "front": front, "front_note": "declared, not measured" + ("" if front == "+z" else "; NOT the contract's +z: engines will show it facing backwards")},
        "mesh": {"meshes": len(J["meshes"]), "primitives": len(prims), "triangles": int(tris),
                 "vertices": int(sum(J["accessors"][p["attributes"]["POSITION"]]["count"] for p in prims)), "attributes": attrs,
                 "tangents": "TANGENT present (MikkTSpace per the bake)" if "TANGENT" in attrs else "missing"},
        "textures": {"size": list(next(iter(sizes))) if len(sizes) == 1 else sorted(map(list, sizes)), "sampling": "nearest, no mips" if all(v["nearest"] for v in maps.values()) else "NOT all nearest", "maps": maps},
        "material": {
            "name": m0.get("name"), "metallicFactor": pbr.get("metallicFactor", 1.0), "roughnessFactor": pbr.get("roughnessFactor", 1.0),
            "metal_share": r(mr["metal_share"]), "baseColor": "delit" if delit.get("delit") else ("NOT delit" if delit.get("delit") is False else "delit not stated"),
            "delit": delit, "normal_convention": gc,
            "occlusion_channel": "R (glTF)", "roughness_channel": "G", "metal_channel": "B",
        },
        "rig": {"skins": len(skins), "joints": sum(len(s.get("joints", [])) for s in skins), "clips": [a.get("name") for a in J.get("animations", [])]} if skins else None,
        "static": not skins,
        "collider": collider(P, int(settings["collider_hull_points"])),
    }
    if parts:
        doc["parts"] = parts_summary(parts, g)
    if J.get("asset", {}).get("extras"):
        doc["bake"] = {"generator": J["asset"].get("generator"), **J["asset"]["extras"]}
    return doc


def write_atomic(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("glb", type=Path, help="the finished low-poly GLB")
    ap.add_argument("stem", help="asset name: lower-case letters, digits, . _ -")
    ap.add_argument("--out", type=Path, required=True, help="export root; the asset goes in OUT/STEM/")
    ap.add_argument("--settings", type=Path, default=None)
    ap.add_argument("--parts", type=Path, default=None, help="parts report (parts.json) for a per-part material summary")
    ap.add_argument("--delit-report", type=Path, default=None, help="the delight step's report (light.json): base colour is delit")
    ap.add_argument("--delit", choices=("yes", "no"), default=None, help="say whether base colour is delit, when there is no report")
    ap.add_argument("--front", choices=("+z", "-z", "+x", "-x"), default=None, help="which way the asset faces (declared)")
    for k in ("source", "licence", "author"):
        ap.add_argument(f"--{k}", default=None)
    ap.add_argument("--no-check", action="store_true", help="do not run check_master.py afterwards")
    a = ap.parse_args(argv)
    S = load_settings(a.settings)
    if not SAFE_STEM.match(a.stem):
        ap.error(f"stem {a.stem!r}: use lower-case letters, digits, . _ - (at most 64)")
    src = a.glb.read_bytes()
    out_bytes, changes, proof = build_master(src)

    if a.delit_report:
        rep = json.loads(a.delit_report.read_text())
        delit = {"delit": True, "report": a.delit_report.name, "settings": rep.get("settings")}
    elif a.delit:
        delit = {"delit": a.delit == "yes", "report": None, "said_by": "--delit"}
    else:
        delit = {"delit": None, "note": "not stated: give --delit-report or --delit"}
    front = a.front or S["front"]
    folder = a.out / a.stem
    folder.mkdir(parents=True, exist_ok=True)
    doc = {
        "format": FORMAT, "version": VERSION, "stem": a.stem, "made": made_time(),
        "source": a.source if a.source is not None else S.get("source"),
        "licence": a.licence if a.licence is not None else S.get("licence"),
        "author": a.author if a.author is not None else S.get("author"),
        "files": {MASTER: "the engine-neutral master GLB (" + CONTRACT + ")", MANIFEST: "this file"},
        "master": {
            "file": MASTER, "contract": CONTRACT, "bytes": len(out_bytes), "sha256": sha256(out_bytes),
            "from": {"path": a.glb.name, "bytes": len(src), "sha256": sha256(src)},
            "changes": changes, "proof": proof,
            "unchanged": "everything else: mesh, UVs, normals, tangents, every texture's PNG bytes, samplers, node, bake extras",
        },
        **describe(out_bytes, S, a.parts, delit, front),
        "engines": {},
    }
    write_atomic(folder / MASTER, out_bytes)
    write_atomic(folder / MANIFEST, (json.dumps(doc, indent=2) + "\n").encode())
    print(json.dumps({"folder": str(folder), "master_sha256": doc["master"]["sha256"], "changes": [c["path"] + f": {c['from']} -> {c['to']}" for c in changes],
                      "bytes_differing": proof["bytes_differing"]}, indent=2))
    if a.no_check:
        return 0
    cmd = [sys.executable, "-B", str(HERE / "check_master.py"), str(folder / MASTER)]
    if a.settings:
        cmd += ["--settings", str(a.settings)]
    return subprocess.call(cmd)


if __name__ == "__main__":
    raise SystemExit(main())
