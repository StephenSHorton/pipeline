"""The studio that metal reflects in the edit worker's pictures (D65): the same made-up room as the app's viewers
(app/src/kit/psx-viewport/studio.ts, change both), under this rasteriser's own key light. No model, CPU only.

A metal texel shows no paint colour under a lamp, only what it mirrors: a floor and a ceiling with a dark line between
them, a wide panel round the key light, and a tall strip on either side. What is not metal is drawn as before."""
from __future__ import annotations

import numpy as np

STUDIO = {"room": 2.2, "bounce": 0.05, "line": 0.3, "panel": 0.95, "panelEdge": 0.72, "strip": 0.55, "across": 0.4, "stripEdge": 0.86}
KEY, SKY, GROUND = 3.2, 0.46, 0.16     # the noon light's strengths (view.ts), without its colours: these pictures' light is white


def _step(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def _unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def room(d: np.ndarray, rough: np.ndarray, to_key: np.ndarray) -> np.ndarray:
    """The room's light (k,) from the directions d (k, 3), as blurred as roughness (k,) makes it."""
    S, up = STUDIO, np.array([0.0, 1.0, 0.0])
    h, r2 = d @ up, rough * rough
    soft = 0.06 + 0.9 * r2
    light = np.maximum(GROUND + (SKY - GROUND) * _step(-soft, soft, h), KEY * S["bounce"]) * S["room"]
    line = S["line"] + (1 - S["line"]) * r2
    light = light * (line + (1 - line) * _step(0.0, 0.45, np.abs(h)))
    soft = 0.03 + 0.5 * r2
    panel = lambda c, edge: _step(edge - soft, edge + soft, c)
    light = light + KEY * S["panel"] * panel(d @ to_key, S["panelEdge"])
    side, flat = to_key - up * (to_key @ up), d - h[:, None] * up
    c = flat @ side / np.maximum(np.linalg.norm(flat, axis=1) * np.linalg.norm(side), 1e-3)
    strips = S["strip"] * panel(c, S["stripEdge"]) + S["across"] * panel(-c, S["stripEdge"])
    light = light + (KEY / 3 + SKY) * strips * _step(-0.9, -0.1, h) * _step(0.0, 0.2, np.linalg.norm(side))
    return light / np.pi


def shine(rgb: np.ndarray, rough: np.ndarray, N: np.ndarray, toward: np.ndarray, to_key: np.ndarray, ao=1.0) -> np.ndarray:
    """What metal of the colours rgb (k, 3; 0..1, sRGB) looks like, sRGB 0..1: the lamp's own highlight and the room. N: unit
    normals (k, 3) turned to the camera; toward: the direction to the camera."""
    lin = lambda c: np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    F0 = lin(rgb)
    v = np.clip(N @ toward, 0, 1)
    F = F0 + (np.maximum((1 - rough)[:, None], F0) - F0) * ((1 - v) ** 5)[:, None]
    out = room(2 * (N @ toward)[:, None] * N - toward, rough, to_key)[:, None] * F * np.reshape(ao, (-1, 1))
    half = _unit(to_key + toward)      # the highlight: GGX with Smith's shadowing, as three.js has it
    a2 = np.maximum(rough, 0.045) ** 4
    nl, nh = np.clip(N @ to_key, 0, 1), np.clip(N @ half, 0, 1)
    D = a2 / (np.pi * (nh * nh * (a2 - 1) + 1) ** 2)
    G = 0.5 / np.maximum(nl * np.sqrt(a2 + (1 - a2) * v * v) + v * np.sqrt(a2 + (1 - a2) * nl * nl), 1e-6)
    out = out + (KEY * nl * D * G)[:, None] * (F0 + (1 - F0) * (1 - np.clip(half @ toward, 0, 1)) ** 5)
    out = np.clip(out, 0, 1)
    return np.where(out <= 0.0031308, 12.92 * out, 1.055 * out ** (1 / 2.4) - 0.055)


def normals(m, X: np.ndarray, t: np.ndarray, b: np.ndarray, uv: np.ndarray, toward: np.ndarray) -> np.ndarray:
    """The normals (k, 3) a viewer lights the picture's points with: the corners' own, bent by the normal map, and turned
    with their triangle when a clip has moved it from rest. t: each point's triangle, b: where in it, uv: its texture point."""
    F = m.F[t]
    N = _unit(np.einsum("pk,pkj->pj", b, m.A["NORMAL"][F]))
    if "normal" in m.tex and "TANGENT" in m.A:
        px = m.tex["normal"]
        h, w = px.shape[:2]
        s = px[np.clip((uv[:, 1] * h).astype(int), 0, h - 1), np.clip((uv[:, 0] * w).astype(int), 0, w - 1), :3] / 255 * 2 - 1
        T4 = np.einsum("pk,pkj->pj", b, m.A["TANGENT"][F])
        T = _unit(T4[:, :3])
        B = np.cross(N, T) * np.sign(T4[:, 3:])
        N = _unit(s[:, :1] * T + s[:, 1:2] * B + s[:, 2:] * N)
    if X is not m.P:
        def frame(Q):
            x = _unit(Q[:, 1] - Q[:, 0])
            z = _unit(np.cross(x, Q[:, 2] - Q[:, 0]))
            return np.stack([x, np.cross(z, x), z], 1)
        N = np.einsum("pkj,pk->pj", frame(X[F]), np.einsum("pkj,pj->pk", frame(m.P[F]), N))
    return N * np.where(N @ toward < 0, -1.0, 1.0)[:, None]
