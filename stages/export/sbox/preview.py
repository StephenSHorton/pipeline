#!/usr/bin/env python3
"""Headless picture of an s&box export, drawn by the patched Jolteon (the judge renderer; set PIPELINE_JOLTEON), no window.

    python -B preview.py EXPORT_DIR [--out-dir render]

Rebuilds a GLB from the s&box folder's own files (OBJ in inches -> metres, vt flipped back, the PNGs as they are) and
draws it with a LINEAR sampler, which is roughly what complex.shader does in s&box (it cannot point-sample). Beside it:
the master with its nearest sampler (the target) and the master with a linear sampler (what s&box would show without
the upscale). Tangents for the rebuilt GLB are computed here per corner from the OBJ (the OBJ has none, as s&box
also has to make its own); they are compared with the master's MikkTSpace tangents and the result printed.
Jolteon's camera/light/scene lines follow stages/judge/hens.py. Scene files and pictures go in --out-dir only.
"""
from __future__ import annotations

import argparse
import io
import json
import math
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "master"))
sys.path.insert(0, str(HERE))
from glb import GLB  # noqa: E402
from check_sbox import parse_obj, parse_vmat  # noqa: E402

JOLTEON = Path(os.environ["PIPELINE_JOLTEON"]) if os.environ.get("PIPELINE_JOLTEON") else None  # the patched Jolteon (tools/jolteon/build.sh)
LINEAR, NEAREST = 9729, 9728


def glb_bytes(P, N, T, UV, F, pngs: dict, filt: int) -> bytes:
    """One mesh, one material: baseColor, metallicRoughness, normal, occlusion, all with one sampler."""
    blobs = [P.astype("<f4").tobytes(), N.astype("<f4").tobytes(), T.astype("<f4").tobytes(), UV.astype("<f4").tobytes(),
             F.astype("<u4").ravel().tobytes()] + [pngs[k] for k in ("base", "mr", "normal", "occ")]
    views, bin_, = [], b""
    for b in blobs:
        bin_ += b"\0" * (-len(bin_) % 4)
        views.append({"buffer": 0, "byteOffset": len(bin_), "byteLength": len(b)})
        bin_ += b
    n = len(P)
    J = {"asset": {"version": "2.0", "generator": "a3 sbox preview"}, "scene": 0, "scenes": [{"nodes": [0]}],
         "nodes": [{"mesh": 0}], "buffers": [{"byteLength": len(bin_)}], "bufferViews": views,
         "accessors": [{"bufferView": 0, "componentType": 5126, "count": n, "type": "VEC3", "min": P.min(0).tolist(), "max": P.max(0).tolist()},
                       {"bufferView": 1, "componentType": 5126, "count": n, "type": "VEC3"},
                       {"bufferView": 2, "componentType": 5126, "count": n, "type": "VEC4"},
                       {"bufferView": 3, "componentType": 5126, "count": n, "type": "VEC2"},
                       {"bufferView": 4, "componentType": 5125, "count": F.size, "type": "SCALAR"}],
         "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1, "TANGENT": 2, "TEXCOORD_0": 3}, "indices": 4, "material": 0}]}],
         "materials": [{"name": "baked", "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "metallicRoughnessTexture": {"index": 1},
                                                                  "metallicFactor": 1.0, "roughnessFactor": 1.0},
                        "normalTexture": {"index": 2}, "occlusionTexture": {"index": 3}}],
         "images": [{"bufferView": 5 + i, "mimeType": "image/png"} for i in range(4)],
         "samplers": [{"magFilter": filt, "minFilter": filt}],
         "textures": [{"sampler": 0, "source": i} for i in range(4)]}
    s = json.dumps(J).encode()
    s += b" " * (-len(s) % 4)
    bin_ += b"\0" * (-len(bin_) % 4)
    return (b"glTF" + (2).to_bytes(4, "little") + (28 + len(s) + len(bin_)).to_bytes(4, "little")
            + len(s).to_bytes(4, "little") + b"JSON" + s + len(bin_).to_bytes(4, "little") + b"BIN\0" + bin_)


def corner_tangents(P, N, UV, F):
    """Per-corner tangent from the triangle's UV gradient (glTF uv), made orthogonal to the corner normal; w = handedness."""
    T = np.zeros((len(P), 4))
    p0, p1, p2 = P[F[:, 0]], P[F[:, 1]], P[F[:, 2]]
    t0, t1, t2 = UV[F[:, 0]], UV[F[:, 1]], UV[F[:, 2]]
    # MikkTSpace is fed 1 - v (measured in the master step); do the same here
    t0, t1, t2 = (t * [1, -1] + [0, 1] for t in (t0, t1, t2))
    e1, e2, d1, d2 = p1 - p0, p2 - p0, t1 - t0, t2 - t0
    r = 1.0 / (d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1])
    sdir = (e1 * d2[:, 1:2] - e2 * d1[:, 1:2]) * r[:, None]
    tdir = (e2 * d1[:, 0:1] - e1 * d2[:, 0:1]) * r[:, None]
    for c in range(3):
        i = F[:, c]
        n = N[i]
        t = sdir - n * np.einsum("ij,ij->i", n, sdir)[:, None]
        t /= np.linalg.norm(t, axis=1, keepdims=True)
        w = np.where(np.einsum("ij,ij->i", np.cross(n, t), tdir) < 0, -1.0, 1.0)
        T[i, :3], T[i, 3] = t, w
    return T


def png_bytes(a: np.ndarray) -> bytes:
    f = io.BytesIO()
    Image.fromarray(a).save(f, "PNG", compress_level=1)
    return f.getvalue()


def from_sbox(out: Path) -> tuple[bytes, dict]:
    man = json.loads((out / "manifest.json").read_text())
    if not man["mesh"]["file"].endswith(".obj"):
        raise SystemExit("preview.py draws props; a rigged model's FBX is read back by check_sbox.py")
    V, VT, VN, FC = parse_obj((out / man["mesh"]["file"]).read_text())
    # un-index to corners as written (the OBJ has v/vt/vn per corner with equal indices)
    idx = FC[..., 0]
    P = V / man["settings"]["units_per_metre"]
    UV = VT * [1, -1] + [0, 1]
    N = VN
    F = idx
    T = corner_tangents(P, N, UV, F)
    tex = {k: np.asarray(Image.open(out / v["file"])) for k, v in man["textures"].items()}
    vm = parse_vmat((out / man["material"]["file"]).read_text())
    h, w = tex["rough"].shape
    metal = tex["metal"] if "metal" in tex else np.full((h, w), round(float(vm["g_flMetalness"]) * 255), np.uint8)
    mr = np.stack([np.zeros((h, w), np.uint8), tex["rough"], metal], -1)
    occ = np.stack([tex["ao"]] * 3, -1)
    pngs = {"base": png_bytes(tex["color"]), "mr": png_bytes(mr), "normal": png_bytes(tex["normal"]), "occ": png_bytes(occ)}
    return glb_bytes(P, N, T, UV, F, pngs, LINEAR), {"P": P, "T": T, "F": F}


def master_with(export_dir: Path, filt: int) -> tuple[bytes, GLB]:
    asset = json.loads((export_dir / "asset.json").read_text())
    g = GLB.load(export_dir / asset["master"]["file"])
    J = json.loads(json.dumps(g.J))
    for s in J["samplers"]:
        s["magFilter"] = s["minFilter"] = filt
    return GLB.from_json(J, g.bin).to_bytes(), g


# Jolteon, as stages/judge/hens.py drives it --------------------------------------------------------------------------
class Worker:
    def __init__(self, cwd: Path):
        self.cwd = cwd
        self.p = subprocess.Popen([str(JOLTEON), "eval-worker", "--backend", "gpu", "--no-strict"], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, cwd=cwd)
        assert self.read() == "READY"

    def read(self) -> str:
        b = b""
        while (c := self.p.stdout.read(1)) != b"\0":
            if not c:
                raise RuntimeError("jolteon worker died: " + b.decode())
            b += c
        return b.decode()

    def draw(self, code: str, out: Path) -> Image.Image:
        f = self.cwd / "scene.jolt"
        f.write_text(code)
        self.p.stdin.write(f"{f}\0{out}\0".encode())
        self.p.stdin.flush()
        r = self.read()
        if r.startswith("ERR"):
            raise RuntimeError(r)
        return Image.open(out).convert("RGB")


def eye(th, phi, mul, at, long):
    r = long * mul
    return (at[0] + r * math.sin(phi) * math.sin(th), at[1] + r * math.cos(phi), at[2] + r * math.sin(phi) * math.cos(th))


def zup(v):
    return "(%.6f,%.6f,%.6f)" % (v[0], -v[2], v[1])


def scene(f: Path, th, phi, mul, at, long, lights, res):
    cam = f"camera(fov=35, pos={zup(eye(th, phi, mul, at, long))}, target={zup(at)})"
    return (f'hen = import("{f}", as="hen")\nclear_lights()\n{lights}\n{cam}\n'
            f'render(engine="realtime", res=({res},{res}), taa=1, fxaa=false, sharpen=0, bloom=0, denoise="off", tone="standard", strict=false)\n')


def sun(az, el, p=3.0, c=(1, .97, .92)):
    return f'sun_light("s{round(az * 10)}", az={az:.3f}, el={el}, power={p}, color=({c[0]},{c[1]},{c[2]}), angle=1.0)'


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("export_dir", type=Path)
    ap.add_argument("--out-dir", type=Path, default=HERE / "render")
    a = ap.parse_args(argv)
    d = a.out_dir.resolve()
    (d / "work").mkdir(parents=True, exist_ok=True)

    sb, mesh = from_sbox(a.export_dir / "sbox")
    mn, g = master_with(a.export_dir, NEAREST)
    ml, _ = master_with(a.export_dir, LINEAR)
    files = {"master, nearest\n(the target)": d / "work/master_nearest.glb", "master, linear\n(s&box without upscale)": d / "work/master_linear.glb",
             "s&box export, linear\n(8x nearest-upscaled maps)": d / "work/sbox_linear.glb"}
    for (k, f), b in zip(files.items(), (mn, ml, sb)):
        f.write_bytes(b)

    # tangents: the rebuilt per-corner ones against the master's MikkTSpace ones
    prim = g.J["meshes"][0]["primitives"][0]
    Tm = g.accessor(prim["attributes"]["TANGENT"]).astype(np.float64)
    T = mesh["T"]
    ang = np.degrees(np.arccos(np.clip(np.einsum("ij,ij->i", T[:, :3], Tm[:, :3]), -1, 1)))
    flips = int((T[:, 3] != Tm[:, 3]).sum())
    print(f"tangents rebuilt from the OBJ vs the master's: worst {ang.max():.3f} deg, mean {ang.mean():.4f} deg, sign flips {flips} of {len(T)}")

    P = mesh["P"]
    lo, hi = P.min(0), P.max(0)
    C = tuple((lo + hi) / 2)
    long = float(max(hi - lo))
    env = 'env("solid", color=(0.06,0.06,0.07))'
    views = {"front three-quarter, light front left": (2.2, 1.2, 2.05, C, [env, sun(126 - 45, 45, 2.6, (1., .93, .8)), sun(126 + 60, 20, .9, (.7, .8, 1.))], 420),
             "raking light from the right": (2.2, 1.2, 2.05, C, [env, sun(126 + 40, 14, 3.0)], 420),
             "head close-up": (2.2, 1.3, .68 * 1.2330 / long, (0., 1.04, -.46), [env, sun(126 - 50, 40, 2.8), sun(126 + 70, 15, .9, (.75, .85, 1.))], 420)}
    w = Worker(d / "work")
    tiles = []
    for name, (th, phi, mul, at, lights, res) in views.items():
        row = []
        for i, f in enumerate(files.values()):
            row.append(w.draw(scene(f, th, phi, mul, at, long, "\n".join(lights), res), d / "work" / f"tile_{len(tiles)}_{i}.png"))
        tiles.append(row)
    w.p.stdin.close()
    w.p.wait()

    font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 17)
    tw, th_ = tiles[0][0].size
    left, top = 220, 52
    sheet = Image.new("RGB", (left + len(files) * (tw + 4), top + len(views) * (th_ + 4)), (24, 24, 26))
    dr = ImageDraw.Draw(sheet)
    for j, t in enumerate(files):
        dr.multiline_text((left + j * (tw + 4) + 6, 4), t, (235, 235, 200), font)
    for i, t in enumerate(views):
        dr.multiline_text((8, top + i * (th_ + 4) + th_ // 2 - 20), t.replace(", ", ",\n"), (235, 235, 200), font)
        for j, im in enumerate(tiles[i]):
            sheet.paste(im, (left + j * (tw + 4), top + i * (th_ + 4)))
    out = d / "preview_sheet.png"
    sheet.save(out)
    print(out, sheet.size)
    return 0


if __name__ == "__main__":
    sys.exit(main())
