"""The small texture the inside parts share: one tile per look, nearest texels, few shades. A look is a row in LOOKS, so a
new material is one more row, and a new pattern one more function."""
from __future__ import annotations

import zlib

import numpy as np

# look: (width, height, pattern, colour, second colour). How a material takes light is MATERIALS in inside.py
LOOKS = {
    "flesh_a": (32, 64, "fibre", (158, 40, 36), (222, 200, 172)),
    "flesh_b": (32, 64, "fibre", (132, 30, 32), (214, 188, 160)),
    "flesh_c": (32, 64, "fibre", (178, 62, 48), (226, 204, 176)),
    "flesh_deep": (32, 32, "fibre", (112, 28, 32), (150, 96, 84)),
    "gut": (32, 32, "plain", (150, 74, 72), (112, 44, 50)),
    "tendon": (16, 32, "cord", (222, 208, 180), (176, 150, 122)),
    "bone": (16, 32, "bone", (226, 214, 180), (186, 168, 130)),
    "spine": (16, 64, "spine", (222, 208, 174), (120, 58, 50)),
    "ribs": (64, 64, "ribs", (224, 210, 176), (116, 34, 36)),
    "skull_front": (64, 64, "skull", (228, 216, 184), (40, 24, 24)),
    "skull_side": (64, 64, "skull_side", (228, 216, 184), (40, 24, 24)),
    "jaw": (32, 32, "jaw", (226, 214, 180), (84, 50, 46)),
    "horn": (16, 16, "cord", (62, 52, 48), (40, 32, 30)),
    "metal": (16, 32, "plate", (150, 156, 164), (74, 80, 90)),
    "wood": (16, 32, "cord", (142, 98, 58), (96, 62, 36)),
}


def _tile(name):
    w, h, kind, a, b = LOOKS[name]
    r = np.random.default_rng(zlib.crc32(name.encode()))
    a, b = np.array(a, float), np.array(b, float)
    U, V = np.meshgrid((np.arange(w) + .5) / w, (np.arange(h) + .5) / h)
    grain = np.round(r.uniform(-1.4, 1.4, (h, w)))
    t = np.ones((h, w, 3)) * a
    if kind == "fibre":
        # fibres lean toward the middle line; the back of the part (past 0.8) is dark; pale where it turns to tendon
        x = np.clip(((U + np.where(U < .4, 1, -1) * .16 * (V - .5)) * w).astype(int), 0, w - 1)
        f = np.round(r.uniform(-1, 1, w) * 1.5)[x] / 1.5
        lon = np.round(r.uniform(-1, 1, (h // 6 + 1, w)))[(np.arange(h) // 6)][:, np.arange(w)]
        s = 1.16 - .55 * np.abs(U - .4) + .15 * f + .05 * lon
        s *= np.where(np.minimum(U, np.abs(U - .8)) < 1.3 / w, .62, 1) * np.where(U > .82, .62, 1)
        t = a * s[..., None]
        j = r.uniform(-.04, .04, w)[None]
        end = np.minimum(V, 1 - V) + j
        c = b * (1 + .08 * f)[..., None] * np.where(np.minimum(U, np.abs(U - .8)) < 1.3 / w, .72, 1)[..., None]
        t = np.where((end < .055)[..., None], c, np.where((end < .10)[..., None], .5 * c + .5 * t, t))
    elif kind == "plain":
        t = a * (1 + .08 * grain)[..., None]
        t[r.uniform(size=(h, w)) < .16] = b
    elif kind == "cord":
        f = np.round(r.uniform(-1, 1, w))[(U * w).astype(int)]
        t = np.where((f < 0)[..., None], .5 * a + .5 * b, a) * (1 + .03 * grain)[..., None]
        t[U > .82] = b
    elif kind == "bone":
        t = a * (1 + .035 * grain)[..., None]
        t[(V < .09) | (V > .91)] *= (1.05, 1.05, 1.08)
        t[(np.abs(V - .13) < .03) | (np.abs(V - .87) < .03)] = b
        t[U > .8] *= .85
    elif kind == "spine":
        t = a * (1 + .035 * grain)[..., None]
        t[(V * 14) % 1 < .3] = b
    elif kind == "ribs":
        k = (V * 9 - .9 * np.abs(np.sin(U * np.pi))) % 1
        t = a * (1 + .035 * grain)[..., None]
        t[k > .5] = (b * (1 + .1 * grain)[..., None])[k > .5]
        t[(k > .4) & (k <= .5)] *= .74
        t[np.abs(U - .5) < .04] = a * .92
    elif kind in ("skull", "skull_side"):
        # u goes round from one lower edge over the top to the other, v from the back of the head to the nose
        t = a * (1 + .03 * grain)[..., None]
        for c in ((.30, .70) if kind == "skull" else (.24, .76)):
            d = np.hypot((U - c) * w, (V - .50) * h * .85)
            t[d < 5.8] = .7 * a + .1 * b
            t[d < 4.5] = b
        side = np.minimum(U, 1 - U)
        t[(V > .93) & (side > .3)] = b
        tooth = (side < .09) & (V > .58)
        t[tooth] = (244, 240, 222)
        t[tooth & (np.arange(h) % 4 == 0)[:, None]] = (96, 60, 54)
        t[(np.abs(U - .5) < .02) & (V < .42)] *= .82
    elif kind == "jaw":
        t = a * (1 + .03 * grain)[..., None]
        e = np.minimum(U, np.abs(U - .8))
        t[(e < .07) & (V > .35)] = (244, 240, 222)
        t[(e < .07) & (V > .35) & (np.arange(h) % 4 == 0)[:, None]] = b
    elif kind == "plate":
        t = a * (1 + .03 * grain)[..., None]
        t[(V % .25 < .04) | (U % .4 < .06)] = b
    return np.clip(np.round(t / 8) * 8, 0, 255).astype(np.uint8)


def atlas(looks):
    """one picture with the tiles that are used: (pixels, {look: (x, y, width, height)})"""
    order = sorted(looks, key=lambda n: (-LOOKS[n][1], -LOOKS[n][0], n))
    for W, H in ((64, 64), (128, 64), (128, 128), (256, 128), (256, 256), (512, 256)):
        x = y = row = 0
        at = {}
        for n in order:
            w, h = LOOKS[n][:2]
            if x + w > W:
                x, y, row = 0, y + row, 0
            if y + h > H or w > W:
                break
            at[n] = (x, y, w, h)
            x, row = x + w, max(row, h)
        else:
            break
    pic = np.zeros((H, W, 3), np.uint8)
    for n, (x, y, w, h) in at.items():
        pic[y:y + h, x:x + w] = _tile(n)
    return pic, at
