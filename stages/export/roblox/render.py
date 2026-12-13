"""Headless picture of a Roblox export beside its master, drawn by the patched Jolteon (set PIPELINE_JOLTEON; see stages/judge/hens.py).

    python -B render.py EXPORT_DIR [OUT_DIR]   -> OUT_DIR/compare.png (default EXPORT_DIR/previews/roblox; outside roblox/, not in the manifest)

Jolteon has no Roblox shading; this only shows the exported mesh, maps and axes survived (same pose, same size once
the stud scale is undone, same pixels). Camera and lights follow hens.py's judge settings: one sample, no
denoise/FXAA/sharpen/bloom, nearest samplers. Three lights from the camera's side, colour and grey.
"""
import json
import math
import os
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

JOLTEON = Path(os.environ["PIPELINE_JOLTEON"]) if os.environ.get("PIPELINE_JOLTEON") else None  # the patched Jolteon (tools/jolteon/build.sh)
ENV = 'env("solid", color=(0.06,0.06,0.07))'
GREY = "base=rgb(0.6,0.6,0.6)"
FONT = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 17)


def sun(az, el, p=3.0, c=(1, .97, .92)):
    return f'sun_light("s{round(az * 10)}", az={az:.3f}, el={el}, power={p}, color=({c[0]},{c[1]},{c[2]}), angle=1.0)'


def zup(v):
    return "(%.6f,%.6f,%.6f)" % (v[0], -v[2], v[1])


def cam(at, dist, th, phi=1.2, fov=35):
    e = (at[0] + dist * math.sin(phi) * math.sin(th), at[1] + dist * math.cos(phi), at[2] + dist * math.sin(phi) * math.cos(th))
    return f"camera(fov={fov}, pos={zup(e)}, target={zup(at)})"


def scene(f, mat, camera, lights, shader=None, res=360):
    m = f' | mat("look", from="{mat}", shader="{shader}")' if shader else ""
    return (f'hen = import("{f}", as="asset"){m}\nclear_lights()\n{lights}\n{camera}\n'
            f'render(engine="realtime", res=({res},{res}), taa=1, fxaa=false, sharpen=0, bloom=0, denoise="off", '
            f'tone="standard", strict=false)\n')


class Worker:
    def __init__(self, cwd):
        self.cwd = cwd
        self.p = subprocess.Popen([str(JOLTEON), "eval-worker", "--backend", "gpu", "--no-strict"],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, cwd=cwd)
        assert self.read() == "READY"

    def read(self):
        b = b""
        while (c := self.p.stdout.read(1)) != b"\0":
            if not c:
                raise RuntimeError("worker died: " + b.decode())
            b += c
        return b.decode()

    def draw(self, code, out):
        f = self.cwd / "scene.jolt"
        f.write_text(code)
        self.p.stdin.write(f"{f}\0{out}\0".encode())
        self.p.stdin.flush()
        r = self.read()
        if r.startswith("ERR"):
            raise RuntimeError(r)
        return Image.open(out).convert("RGB")


def main():
    ex = Path(sys.argv[1]).resolve()
    asset = json.loads((ex / "asset.json").read_text())
    man = json.loads((ex / "roblox/manifest.json").read_text())
    k = man["mesh"]["scale"]
    out = (Path(sys.argv[2]) if len(sys.argv) > 2 else ex / "previews" / "roblox")
    work = out / "work"
    work.mkdir(parents=True, exist_ok=True)
    b = asset["bounds_m"]
    at = [(lo + hi) / 2 for lo, hi in zip(b["min"], b["max"])]
    dist = max(asset["size_m"].values()) * 2.05
    R = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
    deg = man["mesh"]["turned_about_y_deg"]
    c, s = round(math.cos(math.radians(deg))), round(math.sin(math.radians(deg)))
    at_x = [(c * at[0] + s * at[2]) * k, at[1] * k, (-s * at[0] + c * at[2]) * k]
    mat = json.loads(Path(ex / "master.glb").read_bytes()[20:20 + int.from_bytes((ex / "master.glb").read_bytes()[12:16], "little")])["materials"][0].get("name", "")
    files = [("master", ex / "master.glb", at, dist, 0.0),
             ("roblox export", ex / "roblox" / f"{asset['stem']}.glb", at_x, dist * k, math.radians(deg))]
    lights = {"front left, high": (-45, 45), "low right, raking": (40, 14), "behind left": (-112, 40)}
    views = {"three-quarter": 2.2, "other side": 5.35}
    w = Worker(work)
    tmp = work / "tmp.png"
    rows, labels = [], []
    for vn, th in views.items():
        for ln, (a, e) in lights.items():
            row = []
            for shader in (None, GREY):
                for _, f, target, d, turn in files:
                    t = th + turn  # the same side of the asset, whichever way the export turned it
                    row.append(w.draw(scene(f, mat, cam(target, d, t), ENV + "\n" + sun(math.degrees(t) + a, e), shader), tmp))
            rows.append(row)
            labels.append(f"{vn}\n{ln}")
    cols = ["master, colour", "roblox, colour", "master, grey", "roblox, grey"]
    tw, th_ = rows[0][0].size
    left, top = 150, 30
    im = Image.new("RGB", (left + len(cols) * (tw + 4), top + len(rows) * (th_ + 4)), (24, 24, 26))
    d = ImageDraw.Draw(im)
    for j, t in enumerate(cols):
        d.text((left + j * (tw + 4) + 6, 6), t, (235, 235, 200), FONT)
    for i, row in enumerate(rows):
        d.multiline_text((8, top + i * (th_ + 4) + th_ // 2 - 20), labels[i], (235, 235, 200), FONT)
        for j, x in enumerate(row):
            im.paste(x, (left + j * (tw + 4), top + i * (th_ + 4)))
    im.save(out / "compare.png")
    w.p.stdin.close()
    print(out / "compare.png", im.size)


if __name__ == "__main__":
    main()
