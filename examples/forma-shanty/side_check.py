"""How blue the views the front camera cannot see read, take by take (horton#1159).
python side_check.py renders/ textured retextured carried [...]   (views: render_views.py's az:el names)

Each take is rendered from the same cameras (render_views.py <take>.glb renders/<take> 512 90:15,-90:15,180:15,0:70),
so the shape's pixels are the same in every take: the mask is the first take's non-white pixels. Per view and take it
prints the mean CIELAB b* of every shape pixel (lower is bluer), and of the tin alone: the pixels that are light and
near-neutral in the first take (L* over 25, |a*| under 6, b* under 4: no rust, barrel or door), the sheet metal whose
blue cast this is about. Then the same over all four views. The front view (az0_el0) is added when rendered, as the
target: the colours the bake gave the front.
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image



def lab(rgb):  # sRGB 0..255 -> CIELAB (D65), as colour_check.py
    c = rgb / 255.0
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    m = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
    xyz = c @ m.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


VIEWS = {"right side": "az90_el15", "left side": "az-90_el15", "back": "az180_el15", "roof (above)": "az0_el70"}
folder, takes = Path(sys.argv[1]), sys.argv[2:]
rows = {t: ([], []) for t in takes}
print(f"{'view':<14}" + "".join(f"{t + ' all b*, tin b*':>32}" for t in takes))


def show(name, alls, tins):
    print(f"{name:<14}" + "".join(f"{a.mean():>23.2f}, {b.mean():6.2f}" for a, b in zip(alls, tins)))


views = dict(VIEWS)
if (folder / f"{takes[0]}_az0_el0.png").exists():
    views["front (target)"] = "az0_el0"
for name, suffix in views.items():
    imgs = [lab(np.asarray(Image.open(folder / f"{t}_{suffix}.png").convert("RGB")).astype(float)) for t in takes]
    first = imgs[0]
    mask = np.asarray(Image.open(folder / f"{takes[0]}_{suffix}.png").convert("RGB")).min(2) < 245
    tin = mask & (first[..., 0] > 25) & (np.abs(first[..., 1]) < 6) & (first[..., 2] < 4)
    alls, tins = [im[mask][:, 2] for im in imgs], [im[tin][:, 2] for im in imgs]
    if suffix != "az0_el0":
        for t, a, b in zip(takes, alls, tins):
            rows[t][0].append(a)
            rows[t][1].append(b)
    show(name, alls, tins)
show("all four", [np.concatenate(rows[t][0]) for t in takes], [np.concatenate(rows[t][1]) for t in takes])
