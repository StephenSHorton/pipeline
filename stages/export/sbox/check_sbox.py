#!/usr/bin/env python3
"""Check an s&box export against its master, with code independent of export_sbox.py.

    python -B check_sbox.py EXPORT_DIR [--out DIR] [--rerun] [--json]

Reads EXPORT_DIR/master.glb + asset.json and the s&box folder (default EXPORT_DIR/sbox). Exit 1 on any failure.

- files: every file manifest.json lists exists with its bytes and sha256, and nothing else is in the folder
- obj: parsed here; triangle count, positions (inches back to metres, the turn undone), normals, UVs (v flipped back)
  and winding all match the master; feet on the floor, Y is up
- fbx (a rigged master, D67): the same from the FBX, and its bones, weights, bind pose, and the skin in every frame of
  every clip against the master (check_rig.py)
- textures: decoded here; size = master x upscale, every upscale x upscale block is one colour, and that colour
  equals the master's texel after the documented conversion (glTF channel rules applied here, not imported)
- vmat / vmdl: parsed here; shader, every texture/model/material path resolves inside the folder, metalness agrees
  with the master's metal channel, import_scale 1
- text: no absolute paths or home folder, no timestamps
- --rerun: runs the exporter into a temporary folder and compares every byte
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "master"))
sys.path.insert(0, str(HERE))
from check_rig import check_fbx  # noqa: E402
from glb import GLB  # noqa: E402  (the master's reader only; nothing from export_sbox)

M_TO_IN = 1 / 0.0254


class Report:
    def __init__(self):
        self.rows: list[tuple[str, bool, str]] = []

    def add(self, name: str, ok: bool, msg: str) -> None:
        self.rows.append((name, bool(ok), msg))

    @property
    def ok(self) -> bool:
        return all(r[1] for r in self.rows)


def master_data(export_dir: Path):
    asset = json.loads((export_dir / "asset.json").read_text())
    g = GLB.load(export_dir / asset["master"]["file"])
    J = g.J
    prim = J["meshes"][0]["primitives"][0]
    a = prim["attributes"]
    P, N, UV = (g.accessor(a[k]).astype(np.float64) for k in ("POSITION", "NORMAL", "TEXCOORD_0"))
    F = g.accessor(prim["indices"]).reshape(-1, 3)
    mat = J["materials"][0]
    pbr = mat["pbrMetallicRoughness"]
    tex = lambda info: g.texture_pixels(info["index"])  # noqa: E731
    maps = {"base": tex(pbr["baseColorTexture"]), "mr": tex(pbr["metallicRoughnessTexture"]),
            "normal": tex(mat["normalTexture"]), "occ": tex(mat["occlusionTexture"])}
    return asset, g, P, N, UV, F, mat, maps


def expected_maps(mat: dict, maps: dict, green: str, gloss: bool = False) -> dict:
    """glTF 2.0 channel rules, written out here: colour RGB, normal RGB, roughness = G x factor, AO = 1 + s(R - 1),
    metal = B x factor."""
    pbr = mat["pbrMetallicRoughness"]
    out = {"color": maps["base"][..., :3], "normal": maps["normal"][..., :3].copy()}
    if mat["normalTexture"].get("scale", 1.0) != 1.0:
        v = maps["normal"][..., :3] / 255 * 2 - 1
        v[..., :2] *= mat["normalTexture"]["scale"]
        v /= np.linalg.norm(v, axis=-1, keepdims=True)
        out["normal"] = np.round((v + 1) / 2 * 255).clip(0, 255).astype(np.uint8)
    if green == "directx":
        out["normal"][..., 1] = 255 - out["normal"][..., 1]
    rf, mf = pbr.get("roughnessFactor", 1.0), pbr.get("metallicFactor", 1.0)
    st = mat["occlusionTexture"].get("strength", 1.0)
    out["rough"] = np.round(maps["mr"][..., 1] * rf).clip(0, 255).astype(np.uint8)
    if gloss:
        out["rough"] = 255 - out["rough"]
    out["ao"] = np.round(255 - st * (255 - maps["occ"][..., 0].astype(np.float64))).clip(0, 255).astype(np.uint8)
    out["metal"] = np.round(maps["mr"][..., 2] * mf).clip(0, 255).astype(np.uint8)
    return out


def parse_obj(text: str):
    v, vt, vn, f = [], [], [], []
    for line in text.splitlines():
        p = line.split()
        if not p or p[0].startswith("#"):
            continue
        if p[0] == "v":
            v.append([float(x) for x in p[1:4]])
        elif p[0] == "vt":
            vt.append([float(x) for x in p[1:3]])
        elif p[0] == "vn":
            vn.append([float(x) for x in p[1:4]])
        elif p[0] == "f":
            if len(p) != 4:
                raise ValueError("a face is not a triangle")
            f.append([[int(i) - 1 for i in c.split("/")] for c in p[1:]])
    return np.array(v), np.array(vt), np.array(vn), np.array(f)  # f: (T, 3 corners, 3 = v/vt/vn)


def parse_vmat(text: str) -> dict:
    return {m.group(1): m.group(2) for m in re.finditer(r'^\s*(\w+)\s+"([^"]*)"', text, re.M)}


def check_obj(r: Report, path: Path, man: dict, P, N, UV, F, Rm, scale: float, grow: float, tall: float) -> None:
    # corner by corner: the OBJ's corner -> master corner, through the faces
    V, VT, VN, FC = parse_obj(path.read_text())
    r.add("obj_triangles", len(FC) == len(F), f"{len(FC)} triangles (master {len(F)})")
    if "height_m" in man:
        got = (V[:, 1].max() - V[:, 1].min()) / M_TO_IN
        r.add("height", abs(got - man["height_m"]) < 1e-6, f"stands {got:.5f} m ({got * M_TO_IN:.3f} in); real height {man['height_m']} m")
    pos = V[FC[..., 0]] @ Rm / scale   # undo: p_obj = R p * s  ->  p = R^T p_obj / s  (row vectors: p_obj @ R)
    nrm = VN[FC[..., 2]] @ Rm
    uv = VT[FC[..., 1]].copy()
    uv[..., 1] = 1 - uv[..., 1]
    mp, mn, mu = P[F], N[F], UV[F]
    dp, dn, du = np.abs(pos - mp).max(), np.abs(nrm - mn).max(), np.abs(uv - mu).max()
    r.add("obj_positions", dp * min(grow, 1) < 1e-6, f"max error {dp * 1000:.5f} mm after inches -> metres and the turn undone")
    r.add("obj_normals", dn < 2e-6, f"max error {dn:.2e}")
    r.add("obj_uvs", du < 2e-7, f"max error {du:.2e} (vt = u, 1 - v)")
    fo = np.cross(V[FC[:, 1, 0]] - V[FC[:, 0, 0]], V[FC[:, 2, 0]] - V[FC[:, 0, 0]])
    fm = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]]) @ Rm.T
    wind = (np.einsum("ij,ij->i", fo, fm) > 0).mean()
    r.add("obj_winding", wind == 1.0, f"{wind:.3%} of triangles wind as in the master (counter-clockwise)")
    agree = (np.einsum("ij,ij->i", fo / np.linalg.norm(fo, axis=1, keepdims=True), VN[FC[:, 0, 2]]) > 0).mean()
    r.add("obj_normals_outward", agree > 0.99, f"{agree:.2%} of corner normals on the front side of their face")
    ext = V.max(0) - V.min(0)
    r.add("obj_up_y", abs(ext[1] - tall * scale) < 1e-3 and abs(V[:, 1].min()) < 0.5 * max(grow, 1),
          f"Y extent {ext[1]:.2f} in = master height; lowest point y = {V[:, 1].min():.3f} in (feet on the floor)")


def check(export_dir: Path, out: Path, rerun: bool = False) -> Report:
    r = Report()
    asset, g, P, N, UV, F, mat, maps = master_data(export_dir)
    man = json.loads((out / "manifest.json").read_text())
    s = man["settings"]

    # files -----------------------------------------------------------------------------------------------------
    listed = set(man["files"]) | {"manifest.json"}
    on_disk = {str(p.relative_to(out)) for p in out.rglob("*") if p.is_file()}
    bad = [p for p, d in man["files"].items() if not (out / p).is_file()
           or hashlib.sha256((out / p).read_bytes()).hexdigest() != d["sha256"] or (out / p).stat().st_size != d["bytes"]]
    r.add("files", not bad and on_disk == listed,
          f"{len(listed)} files, hashes match" if not bad and on_disk == listed else
          f"hash/size mismatch {bad}; unlisted {sorted(on_disk - listed)}; missing {sorted(listed - on_disk)}")
    r.add("reads_master", man["read"]["master.glb"] == hashlib.sha256((export_dir / asset["master"]["file"]).read_bytes()).hexdigest(),
          "manifest names this master's sha256")

    # mesh ------------------------------------------------------------------------------------------------------
    objp = man["mesh"]["file"]
    rigged = bool(g.J.get("skins"))
    r.add("mesh_file", objp.endswith(".fbx" if rigged else ".obj"), f"{'rigged' if rigged else 'no rig'}: {objp}")
    front = (asset.get("axes") or {}).get("front", "+z")
    deg = {"+z": 0, "-z": 180, "+x": 270, "-x": 90}.get(front, 0) if s["turn"] == "to_front" else 0
    r.add("turn", man["mesh"]["turned_degrees_about_y"] == deg,
          f"front {front}, turn {s['turn']}: {deg} degrees about Y (manifest {man['mesh']['turned_degrees_about_y']})")
    th = np.radians(deg)
    Rm = np.array([[np.cos(th), 0, np.sin(th)], [0, 1, 0], [-np.sin(th), 0, np.cos(th)]]).round(12)
    scale = s["units_per_metre"]
    r.add("units", abs(scale - M_TO_IN) < 1e-9, f"{scale} units per metre (inches: {M_TO_IN})")
    tall = P[:, 1].max() - P[:, 1].min()
    grow = man["height_m"] / tall if "height_m" in man else 1.0  # the real height over the master's own, worked out here
    scale *= grow
    if rigged and objp.endswith(".fbx"):
        check_fbx(r, out, man, asset, g, N, UV, F, Rm, grow)
    elif not rigged and objp.endswith(".obj"):
        check_obj(r, out / objp, man, P, N, UV, F, Rm, scale, grow, tall)

    # textures --------------------------------------------------------------------------------------------------
    exp = expected_maps(mat, maps, s["normal_green"], s.get("roughness_input") == "gloss")
    k = None
    for name, info in man["textures"].items():
        im = Image.open(out / info["file"])
        a = np.asarray(im)
        e = exp[name]
        k = a.shape[0] // e.shape[0]
        mode_ok = im.mode == ("L" if e.ndim == 2 else "RGB")
        size_ok = a.shape[:2] == (e.shape[0] * k, e.shape[1] * k) and k == info["upscale"]
        blocks = a.reshape(e.shape[0], k, e.shape[1], k, *a.shape[2:])
        uniform = bool((blocks == blocks[:, :1, :, :1]).all())
        equal = int((blocks[:, 0, :, 0] != e).any(axis=-1).sum() if e.ndim == 3 else (blocks[:, 0, :, 0] != e).sum())
        r.add(f"tex_{name}", mode_ok and size_ok and uniform and equal == 0,
              f"{im.mode} {a.shape[1]}x{a.shape[0]} ({k}x), blocks uniform: {uniform}, texels differing from master: {equal}")
    if k and k > 1:
        r.add("tex_bc_blocks", k % 4 == 0, f"upscale {k} is a multiple of 4: texels fill whole BC blocks")

    # material --------------------------------------------------------------------------------------------------
    vm = parse_vmat((out / man["material"]["file"]).read_text())
    r.add("vmat_shader", vm.get("shader") == "shaders/complex.shader", f"shader {vm.get('shader')}")
    slots = {"TextureColor": "color", "TextureNormal": "normal", "TextureRoughness": "rough", "TextureAmbientOcclusion": "ao"}
    metal_varies = len(np.unique(exp["metal"])) > 1
    if metal_varies:
        slots["TextureMetalness"] = "metal"
    miss = [k2 for k2, m in slots.items() if vm.get(k2) != man["textures"].get(m, {}).get("file") or not (out / vm.get(k2, "-")).is_file()]
    r.add("vmat_textures", not miss, "every texture slot names a file in the folder" if not miss else f"bad slots {miss}")
    if metal_varies:
        r.add("vmat_metal", vm.get("F_METALNESS_TEXTURE") == "1" and "g_flMetalness" not in vm, "metal varies: F_METALNESS_TEXTURE + TextureMetalness")
    else:
        val = float(vm.get("g_flMetalness", "nan"))
        r.add("vmat_metal", "TextureMetalness" not in vm and abs(val - exp["metal"].flat[0] / 255) < 5e-4,
              f"metal uniform {exp['metal'].flat[0]}/255 -> g_flMetalness {val}")
    tint = [float(x) for x in vm.get("g_vColorTint", "[1 1 1 0]").strip("[]").split()[:3]]
    bf = mat["pbrMetallicRoughness"].get("baseColorFactor", [1, 1, 1, 1])
    want = [(12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055) for c in bf[:3]]
    r.add("vmat_tint", np.allclose(tint, want, atol=1e-5), f"g_vColorTint {tint} = sRGB(baseColorFactor)")
    r.add("vmat_roughness_scale", vm.get("g_flRoughnessScaleFactor", "1.000") == "1.000", "roughness exponent 1 (factor baked into texels)")

    vmdl = (out / Path(objp).with_suffix(".vmdl")).read_text()
    fn = re.findall(r'\bfilename = "([^"]+)"', vmdl)
    gm = re.findall(r'global_default_material = "([^"]+)"', vmdl)
    sc = re.findall(r"import_scale = ([\d.]+)", vmdl)
    r.add("vmdl", fn == [objp] and gm == [man["material"]["file"]] and sc == ["1.0"]
          and vmdl.startswith("<!-- kv3 encoding:text") and vmdl.count("{") == vmdl.count("}") and vmdl.count("[") == vmdl.count("]"),
          f"mesh {fn}, material {gm}, import_scale {sc}, braces balanced")
    hull = "PhysicsHullFromRender" in vmdl
    r.add("vmdl_collision", hull == (s["collision"] == "hull_from_render"), f"collision {s['collision']}: hull node {'present' if hull else 'absent'}")

    # text hygiene ----------------------------------------------------------------------------------------------
    leaks = [p for p in on_disk if p.endswith((".json", ".obj", ".mtl", ".vmat", ".vmdl"))
             and re.search(r"/Users/|/home/|C:\\\\|\b20\d\d-\d\d-\d\d", (out / p).read_text())]
    r.add("no_paths_or_dates", not leaks, "no absolute paths or dates in text files" if not leaks else f"found in {leaks}")

    if rerun:
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            sets = [f"--set={kk}={json.dumps(v)}" for kk, v in s.items()]
            cmd = [sys.executable, "-B", str(HERE / "export_sbox.py"), str(export_dir), "--out", tmp, *sets,
                   *(["--height", repr(man["height_m"])] if "height_m" in man else [])]
            p = subprocess.run(cmd, capture_output=True, text=True)
            diff = [f for f in listed if not (Path(tmp) / f).is_file() or (Path(tmp) / f).read_bytes() != (out / f).read_bytes()]
            r.add("rerun_identical", p.returncode == 0 and not diff,
                  "a fresh run gives the same bytes for every file" if not diff else f"differs: {diff} {p.stderr[-300:]}")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("export_dir", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--rerun", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    r = check(a.export_dir, a.out or a.export_dir / "sbox", a.rerun)
    if a.json:
        print(json.dumps([{"check": n, "ok": o, "detail": m} for n, o, m in r.rows], indent=1))
    else:
        for n, o, m in r.rows:
            print(f"{'ok  ' if o else 'FAIL'} [{n}] {m}")
        print("PASS" if r.ok else "FAIL")
    return 0 if r.ok else 1


if __name__ == "__main__":
    sys.exit(main())
