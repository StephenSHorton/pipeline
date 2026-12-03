"""Cut a reference out of its white background (horton#1158): near-white pixels joined to the border become alpha 0.
python key_white.py in.png|jpg out.png [threshold=235]

Paint and the bake (scripts/retexture.py) both read the reference's alpha. White inside the subject (a glint, a pale
patch) is kept, because only near-white that reaches the picture's edge is keyed.
"""
import sys

import numpy as np
from PIL import Image
from scipy import ndimage

src, out = sys.argv[1], sys.argv[2]
thr = int(sys.argv[3]) if len(sys.argv) > 3 else 235
rgb = np.asarray(Image.open(src).convert("RGB"))
white = rgb.min(2) >= thr
lab, _ = ndimage.label(white)
edge = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
bg = np.isin(lab, edge[edge > 0])
alpha = np.where(bg, 0, 255).astype(np.uint8)
Image.fromarray(np.dstack([rgb, alpha])).save(out)
print(f"{out}: {rgb.shape[1]}x{rgb.shape[0]}, subject {100 * (alpha > 0).mean():.1f}% of the picture")
