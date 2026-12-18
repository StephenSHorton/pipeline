"""What the drawn side views say about the legs (the concept step's views/right.png and views/left.png, docs/generator.md
7.4). A PSX mesh of 1,100 triangles can lose the bend of a hind leg; the drawing, at its full size, keeps it. Read
here: the height of each hind leg's hock, as a share of the subject's height, where the leg's back edge reaches
furthest back. body.read uses it only when the mesh itself shows no clear hock.

The right view faces RIGHT (its tail at the left), the left view faces LEFT; both are read the same way after the left
one is mirrored. A view whose subject cannot be told from its ground, or whose hind leg cannot be found, says nothing.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image


def subject(img: np.ndarray, ground) -> np.ndarray:
    d = np.abs(img[..., :3].astype(int) - np.asarray(ground, int)[None, None]).max(-1)
    return d > 28


def hock_share(mask: np.ndarray) -> float | None:
    """mask: the subject, facing right. The hind hock's height over the subject's height, or None."""
    ys, xs = np.nonzero(mask)
    if len(ys) < 200:
        return None
    y0, y1 = ys.min(), ys.max()
    h = y1 - y0
    foot_rows = mask[y1 - max(2, int(0.03 * h)):y1 + 1].any(0)
    cols = np.nonzero(foot_rows)[0]
    if not len(cols):
        return None
    runs = np.split(cols, np.nonzero(np.diff(cols) > 3)[0] + 1)
    hind = runs[0]                      # the rearmost foot on the ground
    x0, x1 = hind.min(), hind.max()
    w = x1 - x0 + 1
    rear = []
    rows = range(int(y1 - 0.5 * h), int(y1 - 0.06 * h))
    for y in rows:
        r = np.nonzero(mask[y, max(0, x0 - 2 * w):x1 + w])[0]
        rear.append(r.min() + max(0, x0 - 2 * w) if len(r) else np.nan)
    rear = np.array(rear, float)
    if np.isnan(rear).mean() > 0.3:
        return None
    i = int(np.nanargmin(rear))
    ends = np.nanmax([rear[0], rear[-1]])
    if not 0 < i < len(rear) - 1 or ends - rear[i] < 0.02 * h:
        return None
    return float((y1 - list(rows)[i]) / h)


def read(concept_dir: Path | None) -> dict:
    """{'back_l_ankle': share, 'back_r_ankle': share} from the drawn side views, or {} when they say nothing."""
    if not concept_dir:
        return {}
    rec = Path(concept_dir) / "concept.json"
    if not rec.is_file():
        return {}
    doc = json.loads(rec.read_text())
    bg = doc.get("background", "#C8C8C8").lstrip("#")
    ground = [int(bg[i:i + 2], 16) for i in (0, 2, 4)]
    shares = []
    for v in doc.get("views", []):
        if v.get("id") not in ("right", "left"):
            continue
        f = Path(concept_dir) / v["file"]
        if not f.is_file():
            continue
        img = np.asarray(Image.open(f).convert("RGB"))
        if v["id"] == "left":
            img = img[:, ::-1]
        s = hock_share(subject(img, ground))
        if s is not None:
            shares.append(s)
    if not shares:
        return {}
    s = float(np.median(shares))
    return {"back_l_ankle": s, "back_r_ankle": s, "views_read": len(shares)}
