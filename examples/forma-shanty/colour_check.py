"""How close each front render's colours are to the paint reference (horton#1130).
python colour_check.py ref.png front_render.png [front_render.png ...]

The reference is a cut-out (alpha); each render is the az 0, el 0 view of render_views.py, scaled to the reference.
Per render it prints, over the pixels both show:
  all  mean CIELAB colour difference (dE76) and mean b* (below 0 reads blue)
  tin  the pale sheet metal only (the reference's light, near-neutral pixels: no rust, door or barrel): its mean
       L*, a*, b* and the mean a*b* (colour, not brightness) difference, so the render's own lighting counts less.
"""
import sys

import numpy as np
from PIL import Image


def lab(rgb):
    c = rgb / 255.0
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    m = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
    xyz = c @ m.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


ref = np.asarray(Image.open(sys.argv[1]).convert("RGBA")).astype(float)
ref_lab = lab(ref[..., :3])
cut = ref[..., 3] > 0
tin = cut & (ref_lab[..., 0] > 55) & (ref_lab[..., 2] < 4) & (np.abs(ref_lab[..., 1]) < 6)
print(f"reference      all b* {ref_lab[cut][:, 2].mean():6.2f}   tin Lab {np.round(ref_lab[tin].mean(0), 2)}")
for path in sys.argv[2:]:
    img = Image.open(path).convert("RGB").resize(ref.shape[1::-1], Image.LANCZOS)
    rgb = np.asarray(img).astype(float)
    seen = cut & (rgb.min(2) < 228)
    la = lab(rgb)
    de = np.linalg.norm(la[seen] - ref_lab[seen], axis=1).mean()
    chroma = np.linalg.norm(la[tin][:, 1:] - ref_lab[tin][:, 1:], axis=1).mean()
    print(f"{path.split('/')[-1]:<14} all dE {de:5.2f}  b* {la[seen][:, 2].mean():6.2f}   "
          f"tin Lab {np.round(la[tin].mean(0), 2)}  tin a*b* error {chroma:4.2f}")
