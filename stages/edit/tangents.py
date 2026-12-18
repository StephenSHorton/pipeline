"""Tangents for corners an edit made (a cut's split faces and caps), and for a whole mesh with the MikkTSpace library
when it is there (PIPELINE_MIKK, as check_master.py uses it), so a saved master's tangents are those the check
compares against. No model, CPU only.

Sign convention: glTF's v runs down the image, so "up the image" is minus the change in position per unit of v; w is
chosen so that cross(normal, tangent) * w points up the image, which is what stages/judge/inspect.py checks."""
from __future__ import annotations

import ctypes
import os
from pathlib import Path

import numpy as np


def per_triangle(P, F, UV):
    """(tangent (m, 3), up the image (m, 3)) for each triangle from its positions and texture points."""
    Q = P[F]
    U = UV[F]
    e1, e2 = Q[:, 1] - Q[:, 0], Q[:, 2] - Q[:, 0]
    u, v = U[:, 1] - U[:, 0], U[:, 2] - U[:, 0]
    det = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
    d = np.where(np.abs(det) < 1e-20, 1e-20, det)[:, None]
    t = (e1 * v[:, 1:2] - e2 * u[:, 1:2]) / d          # d position / d u
    b = (e2 * u[:, 0:1] - e1 * v[:, 0:1]) / d          # d position / d v
    return t, -b


def tangents(P, F, N, UV, corners=None) -> np.ndarray:
    """(n, 4) tangents for every corner, or only `corners` (others zero): each corner takes its triangle's tangent made
    square to its own normal, w by the convention above."""
    P, N, UV = np.asarray(P, float), np.asarray(N, float), np.asarray(UV, float)
    out = np.zeros((len(P), 4))
    t, up = per_triangle(P, F, UV)
    want = np.zeros(len(P), bool)
    want[np.unique(F) if corners is None else corners] = True
    for k in range(3):
        c = F[:, k]
        sel = want[c]
        if not sel.any():
            continue
        cc, n, tt, uu = c[sel], N[c[sel]], t[sel], up[sel]
        tt = tt - n * np.sum(tt * n, 1, keepdims=True)
        bad = np.linalg.norm(tt, axis=1) < 1e-12
        if bad.any():   # no texture stretch to follow: any direction square to the normal
            alt = np.cross(n[bad], [0.0, 1.0, 0.0])
            alt[np.linalg.norm(alt, axis=1) < 1e-6] = np.cross(n[bad][np.linalg.norm(alt, axis=1) < 1e-6], [1.0, 0.0, 0.0])
            tt[bad] = alt
        tt /= np.linalg.norm(tt, axis=1, keepdims=True)
        w = np.where(np.sum(np.cross(n, tt) * uu, 1) >= 0, 1.0, -1.0)
        out[cc, :3] = tt
        out[cc, 3] = w
    return out


def mikk_lib() -> str | None:
    p = os.environ.get("PIPELINE_MIKK", "")
    return p if p and Path(p).is_file() else None


def mikk(P, F, N, UV) -> np.ndarray | None:
    """Tangents from the MikkTSpace library for a mesh with one corner per triangle corner (F = arange), or None
    when the library is not there or cannot do it. Fed 1 - v, as check_master.py feeds it."""
    lib_path = mikk_lib()
    if not lib_path:
        return None
    uv = np.asarray(UV, np.float64).copy()
    uv[:, 1] = 1 - uv[:, 1]
    f = lambda a: np.ascontiguousarray(np.asarray(a)[F.ravel()].reshape(-1, 3, a.shape[1]), np.float32)
    Pc, Nc, Uc = f(np.asarray(P, float)), f(np.asarray(N, float)), f(uv)
    O = np.zeros((len(Pc), 3, 4), np.float32)
    ptr = lambda x: x.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
    lib = ctypes.CDLL(lib_path)
    if not lib.run(len(Pc), ptr(Pc), ptr(Nc), ptr(Uc), ptr(O)):
        return None
    out = np.zeros((len(P), 4))
    out[F.ravel()] = O.reshape(-1, 4)
    return out
