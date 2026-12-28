#!/usr/bin/env python3
"""Check an Unreal export folder against its master, with code of its own (it does not call the exporter's functions).

    check_unreal.py UNREAL_DIR [--master master.glb] [--roundtrip OUT.glb] [--json]

Checks (one line each, exit 1 on any FAIL):
  [files]      manifest.json lists every file with the right size and sha256; nothing else is in the folder
  [colour]     T_*_BaseColor.png decodes to the master's base colour, texel for texel (after the factor rule)
  [normal]     T_*_Normal.png: R and B equal the master's, G = 255 - master G (OpenGL -> DirectX)
  [orm]        T_*_ORM.png: R = occlusion R, G = roughness G, B = metal B (after the factor rules)
  [upscale]    every k x k block of an upscaled PNG is one colour and equals the master texel
  [mesh_bare]  the mesh GLB has one mesh, no images, textures or samplers, no node transforms (a rigged one's joints
               carry their rest pose; its mesh node carries none)
  [joints] [weights] [inverse_binds] [clips]   a rigged one (SK_): rig.py's structural rows on the written file
  [pose]       a rigged one: skinned at rest and at every key of every clip, it is the master turned and grown
  [mesh_data]  positions, normals and tangent xyz equal the master's times the turn matrix, exactly; tangent w, UVs and
               indices equal the master's; POSITION min/max match the data
  [factors]    the manifest's baked factors equal the master material's (read here, glTF defaults)
  [turn]       the front is read from asset.json beside the master; the turn is a proper quarter turn about +Y, and it takes the declared front to the manifest's front
  [ue_bounds]  expected_ue_bounds_cm = turned positions mapped with gltf_to_ue x metres_to_ue
  [directx]    the normal map on the exported (turned) mesh reads as DirectX with the master's own curl test
  [roundtrip]  a glTF rebuilt from the export (green flipped back, ORM split back) passes check_master.py's contract
               (written to --roundtrip if given, for pictures)
"""
from __future__ import annotations

import argparse
import dataclasses
import hashlib
import io
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
MASTER_DIR = HERE.parent / "master"
sys.path.insert(0, str(MASTER_DIR))
from glb import GLB, material_maps  # noqa: E402
import rig  # noqa: E402
from maps import green_convention  # noqa: E402

PY = sys.executable


def png(path: Path) -> np.ndarray:
    im = Image.open(path)
    im.load()
    return np.asarray(im)


def s2l(c):
    c = np.asarray(c, float)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def l2s(c):
    c = np.clip(np.asarray(c, float), 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def u8(x):
    return np.clip(np.rint(x), 0, 255).astype(np.uint8)


def shrink(px: np.ndarray, k: int) -> tuple[np.ndarray, bool]:
    """Undo a nearest upscale: the top-left texel of each k x k block, and whether every block was uniform."""
    if k == 1:
        return px, True
    small = px[::k, ::k]
    return small, bool((np.repeat(np.repeat(small, k, 0), k, 1) == px).all())


class Rows:
    def __init__(self):
        self.rows = []

    def add(self, check: str, ok: bool, msg: str):
        self.rows.append({"check": check, "status": "ok" if ok else "FAIL", "msg": msg})

    @property
    def failed(self):
        return [r for r in self.rows if r["status"] == "FAIL"]


def build_roundtrip(mesh: GLB, colour, normal_gl, occ, mr, metal_any: bool, untrn=None, grow=1.0) -> bytes:
    """A glTF master rebuilt from the export: same mesh (optionally turned back by `untrn` and at the master's size again,
    1 / `grow`), four PNGs, nearest."""
    pr = mesh.J["meshes"][0]["primitives"][0]
    a = pr["attributes"]
    P, N, T = (mesh.accessor(a[k]).astype("<f4") for k in ("POSITION", "NORMAL", "TANGENT"))
    P = (P.astype(float) / grow).astype("<f4")
    UV = mesh.accessor(a["TEXCOORD_0"]).astype("<f4")
    I = mesh.accessor(pr["indices"]).ravel().astype("<u4")
    if untrn is not None:
        U = np.asarray(untrn, "<f4")
        P, N = P @ U.T, N @ U.T
        T = T.copy()
        T[:, :3] = T[:, :3] @ U.T
    imgs = []
    for px in (colour, normal_gl, occ, mr):
        b = io.BytesIO()
        Image.fromarray(np.ascontiguousarray(px)).save(b, "PNG")
        imgs.append(b.getvalue())
    chunks = [P.tobytes(), N.tobytes(), T.tobytes(), UV.tobytes(), I.tobytes()] + imgs
    views, blob = [], b""
    for c in chunks:
        blob += b"\0" * (-len(blob) % 4)
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(c)})
        blob += c
    J = {
        "asset": {"version": "2.0", "generator": "check_unreal.py roundtrip"},
        "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0, "name": "roundtrip"}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1, "TANGENT": 2, "TEXCOORD_0": 3},
                                    "indices": 4, "material": 0}]}],
        "materials": [{"name": "baked", "normalTexture": {"index": 1}, "occlusionTexture": {"index": 2},
                       "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "metallicRoughnessTexture": {"index": 3},
                                                "metallicFactor": 1.0 if metal_any else 0.0, "roughnessFactor": 1.0}}],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": len(P), "type": "VEC3",
             "min": P.min(0).tolist(), "max": P.max(0).tolist()},
            {"bufferView": 1, "componentType": 5126, "count": len(N), "type": "VEC3"},
            {"bufferView": 2, "componentType": 5126, "count": len(T), "type": "VEC4"},
            {"bufferView": 3, "componentType": 5126, "count": len(UV), "type": "VEC2"},
            {"bufferView": 4, "componentType": 5125, "count": len(I), "type": "SCALAR"}],
        "bufferViews": views, "buffers": [{"byteLength": len(blob)}],
        "images": [{"bufferView": 5 + i, "mimeType": "image/png"} for i in range(4)],
        "samplers": [{"magFilter": 9728, "minFilter": 9728, "wrapS": 33071, "wrapT": 33071}],
        "textures": [{"sampler": 0, "source": i} for i in range(4)],
    }
    return GLB(json.dumps(J).encode(), blob, J).to_bytes()


def check(folder: Path, master: Path, roundtrip_out: Path | None = None) -> Rows:
    r = Rows()
    man = json.loads((folder / "manifest.json").read_text())
    # files
    listed = set(man["files"]) | {"manifest.json"}
    present = {p.name for p in folder.iterdir() if p.is_file()}
    bad = [n for n, f in man["files"].items()
           if not (folder / n).exists() or hashlib.sha256((folder / n).read_bytes()).hexdigest() != f["sha256"]
           or (folder / n).stat().st_size != f["bytes"]]
    r.add("files", not bad and present == listed,
          f"{len(man['files'])} files match their sha256" if not bad and present == listed
          else f"mismatch {bad}, extra {sorted(present - listed)}, missing {sorted(listed - present)}")
    raw = master.read_bytes()
    r.add("files", hashlib.sha256(raw).hexdigest() == man["from"]["master_sha256"], "master sha256 matches the manifest")

    g = GLB.read(raw)
    mat = g.J["materials"][0]
    pbr = mat.get("pbrMetallicRoughness", {})
    mm = material_maps(mat)
    src = {k: g.texture_pixels(v["index"]) for k, v in mm.items()}
    tex = man["textures"]
    # the factors come from the master itself (glTF defaults when absent), not from the exporter's manifest
    f = {"baseColorFactor": pbr.get("baseColorFactor", [1, 1, 1, 1]),
         "roughnessFactor": float(pbr.get("roughnessFactor", 1.0)),
         "metallicFactor": float(pbr.get("metallicFactor", 1.0)),
         "occlusion_strength": float(mm.get("occlusion", {}).get("strength", 1.0)),
         "normal_scale": float(mm["normal"].get("scale", 1.0))}
    claimed = man["material"]["factors_baked_into_maps"]
    r.add("factors", all(np.allclose(claimed[k], v) for k, v in f.items()),
          f"manifest's baked factors match the master's material: {f}")

    out = {}
    for key in ("colour", "normal", "orm"):
        px = png(folder / tex[key]["file"])
        k = tex[key]["upscale"]
        small, uniform = shrink(px, k)
        r.add("upscale", uniform and list(px.shape[1::-1]) == tex[key]["size"],
              f"{tex[key]['file']}: {px.shape[1]}x{px.shape[0]}, x{k} nearest, blocks uniform: {uniform}")
        out[key] = small

    # colour
    want = src["baseColor"][..., :3]
    bf = np.asarray(f["baseColorFactor"], float)
    if not np.allclose(bf[:3], 1):
        want = u8(l2s(s2l(want / 255) * bf[:3]) * 255)
    d = np.abs(out["colour"][..., :3].astype(int) - want.astype(int))
    r.add("colour", out["colour"].shape[-1] == 3 and d.max() == 0,
          f"{(d.max(-1) > 0).sum()} of {d.shape[0] * d.shape[1]} texels differ (max {d.max()})")

    # normal
    n = src["normal"][..., :3].astype(int)
    if f["normal_scale"] != 1:
        v = n / 255 * 2 - 1
        v[..., :2] *= f["normal_scale"]
        v /= np.linalg.norm(v, axis=-1, keepdims=True)
        n = u8((v + 1) / 2 * 255).astype(int)
    o = out["normal"].astype(int)
    okR, okB = (o[..., 0] == n[..., 0]).all(), (o[..., 2] == n[..., 2]).all()
    okG = (o[..., 1] == 255 - n[..., 1]).all()
    r.add("normal", okR and okB and okG, f"R equal: {okR}, B equal: {okB}, G = 255 - master G: {okG}")

    # orm
    occ = src["occlusion"][..., 0].astype(float) if "occlusion" in src else np.full(o.shape[:2], 255.0)
    if f["occlusion_strength"] != 1:
        occ = 255 * (1 + f["occlusion_strength"] * (occ / 255 - 1))
    mr = src["metallicRoughness"].astype(float)
    rough = mr[..., 1] * (f["roughnessFactor"] if f["roughnessFactor"] != 1 else 1)
    metal = mr[..., 2] * (f["metallicFactor"] if f["metallicFactor"] != 1 else 1)
    wo = np.stack([u8(occ), u8(rough), u8(metal)], -1)
    d = np.abs(out["orm"].astype(int) - wo.astype(int))
    r.add("orm", d.max() == 0, "R occlusion, G roughness, B metal: "
          + ", ".join(f"{c} {int((d[..., i] > 0).sum())} texels differ" for i, c in enumerate("RGB")))

    # mesh
    mesh_bytes = (folder / man["mesh"]["file"]).read_bytes()
    sm = GLB.read(mesh_bytes)
    skeletal = man["mesh"].get("kind") == "skeletal"
    bare = (len(sm.J.get("meshes", [])) == 1 and not any(k in sm.J for k in ("images", "textures", "samplers"))
            and not any(k in nd for nd in sm.J["nodes"] for k in ("matrix", "rotation", "scale", "translation")
                        if not skeletal or "mesh" in nd)
            and "extensionsRequired" not in sm.J)
    r.add("mesh_bare", bare, "one mesh, no images/textures/samplers, no required extensions, "
          + ("no transform on the mesh node" if skeletal else "no node transforms"))
    r.add("mesh_bare", skeletal == bool(sm.J.get("skins")) == bool(g.J.get("skins")),
          f"{'skinned' if sm.J.get('skins') else 'not skinned'}, as the master is and the manifest says ({man['mesh'].get('kind', 'static')})")
    R = np.asarray(man["mesh"]["turn"]["matrix"], float)
    pa, pb = g.J["meshes"][0]["primitives"][0], sm.J["meshes"][0]["primitives"][0]
    A = {k: g.accessor(pa["attributes"][k]) for k in ("POSITION", "NORMAL", "TANGENT", "TEXCOORD_0")}
    B = {k: sm.accessor(pb["attributes"][k]) for k in ("POSITION", "NORMAL", "TANGENT", "TEXCOORD_0")}
    ys = A["POSITION"][:, 1].astype(float)
    grow = man["height_m"] / (ys.max() - ys.min()) if "height_m" in man else 1.0  # worked out here, not read
    same = {
        "positions": np.array_equal(B["POSITION"], (A["POSITION"].astype(float) @ R.T * grow).astype("<f4")),
        "normals": np.array_equal(B["NORMAL"], (A["NORMAL"].astype(float) @ R.T).astype("<f4")),
        "tangent xyz": np.array_equal(B["TANGENT"][:, :3], (A["TANGENT"][:, :3].astype(float) @ R.T).astype("<f4")),
        "tangent w": np.array_equal(B["TANGENT"][:, 3], A["TANGENT"][:, 3]),
        "uvs": np.array_equal(B["TEXCOORD_0"], A["TEXCOORD_0"]),
        "indices": np.array_equal(sm.accessor(pb["indices"]).ravel().astype(np.int64),
                                  g.accessor(pa["indices"]).ravel().astype(np.int64)),
    }
    acc = sm.J["accessors"][pb["attributes"]["POSITION"]]
    same["position min/max"] = (np.allclose(acc["min"], B["POSITION"].min(0)) and
                                np.allclose(acc["max"], B["POSITION"].max(0)))
    r.add("mesh_data", all(same.values()), ", ".join(f"{k} {'equal' if v else 'DIFFER'}" for k, v in same.items()))
    tris = len(sm.accessor(pb["indices"])) // 3
    r.add("mesh_data", tris == man["mesh"]["triangles"], f"{tris} triangles")

    if skeletal and sm.J.get("skins"):
        for row in rig.check(sm):
            r.rows.append(row)
        names = [c["name"] for c in man["mesh"].get("clips", [])]
        r.add("clips", names == [a.get("name") for a in g.J.get("animations", [])],
              f"the manifest lists the master's clips in order: {names}")
        ok, worst, n = rig.pose_match(g, sm, R, grow)
        r.add("pose", ok, f"{n} poses (rest and every key of every clip) skin to the master's, turned and grown "
                          f"(largest miss {worst:.2e} m)")

    if "inside" in man:      # the inside parts (D61), a skeletal mesh a region, against the version's own file
        import with_inside
        wi, ps = with_inside.read(master.parent, json.loads((master.parent / "asset.json").read_text()))
        a = rig.read(g)
        wrong, worst = [], 0.0
        for e in man["inside"]["regions"]:
            f = GLB.read((folder / e["file"]).read_bytes())
            for p, prim in zip([p for p in ps if p.region == e["region"]], f.J["meshes"][0]["primitives"]):
                one = json.loads(json.dumps(f.J))
                one["meshes"][0]["primitives"] = [prim]
                b = rig.read(GLB(f.json_text, f.bin, one))
                mine = dataclasses.replace(a, joints0=p.joints0, weights0=p.weights0)
                b.clips = rig.bake(a, R, grow)[0].clips          # the file has none: the skin's file plays them
                for name, t in rig.poses(a)[::7]:
                    clip = lambda r: None if name == "rest" else next(c for c in r.clips if c.name == name)
                    want = grow * (rig.skinned(mine, p.P, clip(a), t) @ R.T)
                    got_ = rig.skinned(b, f.accessor(prim["attributes"]["POSITION"]).astype(float), clip(b), t)
                    worst = max(worst, float(np.abs(got_ - want).max()))
            if (f.J.get("animations") or "images" in f.J or len(f.J["meshes"]) != 1
                    or [rows for rows in f.J["skins"][0]["joints"]] != sm.J["skins"][0]["joints"]
                    or [f.J["nodes"][j]["name"] for j in f.J["skins"][0]["joints"]] != man["mesh"]["skeleton"]["joints"]):
                wrong.append(e["file"])
        tall = float(np.ptp(B["POSITION"][:, 1]))
        r.add("inside", not wrong and worst <= 1e-5 * max(tall, 1.0),
              f"{len(man['inside']['regions'])} region file(s) on the skin's own skeleton, posed as the version's file "
              f"(largest miss {worst:.2e} m)" + (f"; wrong: {wrong}" if wrong else ""))
        r.add("inside", np.array_equal(png(folder / man["inside"]["texture"])[..., :3], with_inside.picture(wi)),
              "their picture is the version's, texel for texel")
    if "height_m" in man:
        got = float(B["POSITION"][:, 1].max()) - float(B["POSITION"][:, 1].min())
        r.add("height", abs(got - man["height_m"]) < 1e-5 * max(1, got), f"stands {got:.5f} m; real height {man['height_m']} m")

    # turn
    Ri = R.astype(int)
    proper = (np.abs(np.linalg.det(R) - 1) < 1e-9 and np.array_equal(Ri @ Ri.T, np.eye(3, dtype=int))
              and np.array_equal(Ri[1], [0, 1, 0]) and np.array_equal(Ri[:, 1], [0, 1, 0]))
    asset_json = master.parent / "asset.json"
    ax = (json.loads(asset_json.read_text()).get("axes") or {}).get("front", "+z") if asset_json.exists() else "+z"
    r.add("turn", ax == man["mesh"]["turn"]["declared_front"],
          f"front {ax} read from {asset_json.name}; manifest says {man['mesh']['turn']['declared_front']}")
    fv = np.zeros(3, int)
    fv["xyz".index(ax[1])] = 1 if ax[0] == "+" else -1
    tv = Ri @ fv
    i = int(np.argmax(np.abs(tv)))
    got = ("+" if tv[i] > 0 else "-") + "xyz"[i]
    M = np.asarray(man["mesh"]["gltf_to_ue_assumed"], int)
    uv_ = M @ tv
    j = int(np.argmax(np.abs(uv_)))
    got_ue = ("+" if uv_[j] > 0 else "-") + "xyz"[j]
    r.add("turn", proper and got == man["mesh"]["turn"]["front_in_file"] and got_ue == man["mesh"]["turn"]["front_in_ue_expected"],
          f"proper quarter turn about +Y: {proper}; declared front {ax} -> {got} in the file -> {got_ue} in Unreal (assumed mapping)")

    # expected UE bounds
    ue = B["POSITION"].astype(float) @ M.T.astype(float) * man["mesh"]["metres_to_ue"]
    e = man["mesh"]["expected_ue_bounds_cm"]
    okb = np.allclose(e["min"], ue.min(0), atol=0.006) and np.allclose(e["max"], ue.max(0), atol=0.006)
    r.add("ue_bounds", okb, f"expected UE size {np.round(ue.max(0) - ue.min(0), 2).tolist()} cm; "
          f"size_m x 100 = {[round(v * 100, 2) for v in (man['size_m'] or {}).values()]}")

    # DirectX check: the exported normal map on the exported mesh, read with the master's own curl test
    k_n = tex["normal"]["upscale"]
    dx = build_roundtrip(sm, out["colour"], out["normal"], np.repeat(out["orm"][..., :1], 3, -1),
                         np.stack([np.zeros_like(out["orm"][..., 0]), out["orm"][..., 1], out["orm"][..., 2]], -1),
                         bool(out["orm"][..., 2].any()), grow=grow)
    verdict = green_convention(GLB.read(dx))
    r.add("directx", verdict.get("verdict") == "DirectX",
          f"exported normal map reads as {verdict.get('verdict')} (curl as OpenGL {verdict.get('curl_as_opengl')}, "
          f"as DirectX {verdict.get('curl_as_directx')}); normal upscale x{k_n} undone first")

    # roundtrip through the master contract
    gl = out["normal"].copy()
    gl[..., 1] = 255 - gl[..., 1]
    rt = build_roundtrip(sm, out["colour"], gl, np.repeat(out["orm"][..., :1], 3, -1),
                         np.stack([np.zeros_like(out["orm"][..., 0]), out["orm"][..., 1], out["orm"][..., 2]], -1),
                         bool(out["orm"][..., 2].any()), untrn=R.T, grow=grow)
    tmp = roundtrip_out or (HERE / "tests" / ".tmp_roundtrip.glb")
    tmp.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_bytes(rt)
    try:
        p = subprocess.run([PY, "-B", str(MASTER_DIR / "check_master.py"), str(tmp), "--no-asset", "--json",
                            "--size", str(out["colour"].shape[0]),
                            # the model's own count: an edit has no triangle budget (D41), and this row is about the maps
                            "--max-tris", str(max(tris, 1))], capture_output=True, text=True)
        rows = json.loads(p.stdout) if p.stdout.strip().startswith(("[", "{")) else []
        rows = rows.get("rows", rows) if isinstance(rows, dict) else rows
        # 'delit' is a declaration that lives only in asset.json, which a rebuilt file does not have. So is which part is
        # metal (D65): that row counts unless the master's asset.json declares one ([orm] holds the metal to the master's)
        doc = json.loads(asset_json.read_text()) if asset_json.exists() else {}
        declared = any(v.get("metal") for v in ((doc.get("parts") or {}).get("parts") or {}).values())
        skip = {"delit", "metal"} if declared else {"delit"}
        fails = [x for x in rows if str(x.get("status", "")).upper() == "FAIL" and x.get("id") not in skip]
        r.add("roundtrip", bool(rows) and not fails,
              f"rebuilt glTF passes check_master.py's {len(rows)} rows (delit not checkable without asset.json)"
              + (f"; fails: {[x.get('id') for x in fails]}" if fails else ""))
    finally:
        if roundtrip_out is None:
            tmp.unlink(missing_ok=True)
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--master", type=Path)
    ap.add_argument("--roundtrip", type=Path)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    master = a.master or a.folder.resolve().parent / json.loads((a.folder / "manifest.json").read_text())["from"]["master"]
    r = check(a.folder, master, a.roundtrip)
    if a.json:
        print(json.dumps(r.rows, indent=2))
    else:
        for x in r.rows:
            print(f"{x['status']:4} [{x['check']}] {x['msg']}")
    return 1 if r.failed else 0


if __name__ == "__main__":
    sys.exit(main())
