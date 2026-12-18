"""Join an added part to the model (`add` with `join`): a boolean union by the sculta fork (D44), the paint, the
weights and the selections carried by the worker.

sculta is handed geometry only: a GLB with the positions and triangles of the pieces of the model the part reaches,
and one with the part's. It answers
the union's triangles; the worker reads back their positions and nothing else, so the material and all four maps stay
the session's own (byte for byte) and the skin never passes through sculta (which drops skins, D44). Each triangle of
the union is then one of three things:
  - an old triangle untouched (its three corners where an old triangle's are): the old triangle itself, its normals,
    texture points, tangents, weights and selections as they were;
  - a piece of the old surface the part's edge split (it lies on it): texture points and weights where its corners
    lie on the old triangles (barycentric), so it shows the paint it showed, and the selections of the old triangle
    under its middle;
  - the part's own outside: the one texel `add` picked, the weights of the nearest point of the old surface, and the
    part's selection.
The fork can keep texture points through a union itself (D44); this reads them from the old triangles instead, so
the file sculta reads needs no material or texture, and none of D44's paint fixes is used here. No model, CPU only.
"""
from __future__ import annotations

import json
import os
import struct
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from glb import GLB, GLBError
from model import Model, Refused

ROOT = Path(__file__).resolve().parents[2]
ON = 2e-6        # metres: a union corner this close to an old triangle's plane, inside it, lies on that triangle
SAME = 1e-6      # metres: corners this close are the old triangle's own


def sculta_bin() -> Path:
    """The sculta binary as make-asset finds it: SCULTA (the Settings field), else target/release/sculta here."""
    s = os.environ.get("SCULTA", "").strip()
    p = Path(s) if s else ROOT / "target" / "release" / "sculta"
    if not p.is_file():
        raise Refused(f"joining a part needs the sculta fork and there is none at {p}: run bin/build-sculta, or set "
                      "the sculta binary in Settings; or add the part without join (a piece of its own)")
    return p


def write_glb(path: Path, P: np.ndarray, F: np.ndarray) -> None:
    """A GLB with positions and triangles only (no normals, texture points or material)."""
    P = np.ascontiguousarray(P, np.float32)
    idx = np.ascontiguousarray(F, np.uint32).ravel()
    pb, ib = P.tobytes(), idx.tobytes()
    blob = pb + ib
    J = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
         "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "mode": 4}]}],
         "buffers": [{"byteLength": len(blob)}],
         "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(pb), "target": 34962},
                         {"buffer": 0, "byteOffset": len(pb), "byteLength": len(ib), "target": 34963}],
         "accessors": [{"bufferView": 0, "componentType": 5126, "count": len(P), "type": "VEC3",
                        "min": P.min(0).tolist(), "max": P.max(0).tolist()},
                       {"bufferView": 1, "componentType": 5125, "count": len(idx), "type": "SCALAR"}]}
    js = json.dumps(J).encode()
    js += b" " * (-len(js) % 4)
    blob += b"\0" * (-len(blob) % 4)
    out = struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(blob))
    out += struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(blob), 0x004E4942) + blob
    Path(path).write_bytes(out)


def union(P: np.ndarray, F: np.ndarray, X: np.ndarray, G: np.ndarray) -> np.ndarray:
    """The union of the model (P, F) and the part (X, G) by sculta: its triangles as corner positions (k, 3, 3).
    Refused in sculta's own words when it cannot make a clean one (an open model, a boolean it would have to nudge)."""
    exe = sculta_bin()
    with tempfile.TemporaryDirectory(prefix="pipeline-join-") as d:
        d = Path(d)
        write_glb(d / "model.glb", P, F)
        write_glb(d / "part.glb", X, G)
        (d / "join.sculta").write_text('part = load("part.glb")\nmodel = load("model.glb") | add(part)\n')
        try:
            r = subprocess.run([str(exe), "eval", "--json", "--strict", "--allow-import-dir", str(d),
                                "--out", str(d / "out.glb"), str(d / "join.sculta")],
                               capture_output=True, text=True, timeout=50, cwd=d)
        except subprocess.TimeoutExpired as e:      # under the core's 60 s for add, so this is a refusal in words
            raise Refused("sculta did not finish the union in 50 s: join a part with fewer segments, or to a model "
                          "with fewer triangles near it (reduce), or add it without join") from e
        except OSError as e:
            raise Refused(f"sculta could not join the part: {e}") from e
        try:
            rep = json.loads(r.stdout)
        except json.JSONDecodeError:
            rep = {}
        if r.returncode != 0 or not rep.get("ok") or not (d / "out.glb").is_file():
            why = rep.get("error") or rep.get("text") or (r.stderr or r.stdout).strip()[-600:] or f"exit {r.returncode}"
            if isinstance(why, dict):
                why = why.get("message") or json.dumps(why)
            why = str(why).strip()
            hint = ""
            if "non-manifold" in why or "more than two faces" in why:
                hint = ("; the model has an edge shared by more than two triangles (where a cut "
                        "ends inside the surface, D37), which a union cannot work on: join parts before the cut")
            elif "overlap" in why:
                hint = "; pieces of the model the part reaches overlap each other (a cut part lying in place): join before the cut"
            raise Refused(f"sculta could not join the part: {why}{hint}. Nothing was added; or add it without join "
                          "to keep it a piece of its own")
        try:
            g = GLB.load(d / "out.glb")
        except (OSError, GLBError) as e:
            raise Refused(f"sculta's union could not be read: {e}") from e
        prim = g.J["meshes"][0]["primitives"][0]
        Q = g.accessor(prim["attributes"]["POSITION"]).astype(float)
        T = (g.accessor(prim["indices"]).reshape(-1, 3).astype(np.int64) if "indices" in prim
             else np.arange(len(Q)).reshape(-1, 3))
    return Q[T]


def _key(Q: np.ndarray) -> list[tuple]:
    """A triangle's corners as a key that does not care which corner comes first (keeps the winding)."""
    q = np.round(np.asarray(Q) / SAME).astype(np.int64)
    out = []
    for t in q:
        rots = [tuple(map(tuple, np.roll(t, -i, 0))) for i in range(3)]
        out.append(min(rots))
    return out


def classify(m: Model, U: np.ndarray):
    """For each union triangle U (k, 3, 3), what it is. Returns (same (k,): the old triangle it is, else -1; on: {k:
    (old triangle under its middle, the old triangle under each corner (3,), each corner's barycentric place there
    (3, 3), its texture points (3, 2), whether it lies across a texture seam)}); every other triangle is the part's
    outside.

    sculta may make one triangle across two flat old ones that met at an edge, so each corner reads the old triangle
    it lies on. Where those disagree about the paint (a texture seam between them), the triangle takes the paint of
    the old triangle under its middle, carried on past its edge (the same island of paint)."""
    import shape as SH
    Qold = m.P[m.F]
    UVold = m.A["TEXCOORD_0"][m.F]
    texel = 1.0 / max(m.tex["baseColor"].shape[:2]) if "baseColor" in m.tex else 1e-3
    where = {k: i for i, k in enumerate(_key(Qold))}
    same = np.array([where.get(k, -1) for k in _key(U)], int)
    on: dict[int, tuple] = {}
    n_old = SH.face_normals(Qold)
    n_new = SH.face_normals(U)
    lo, hi = Qold.min(1) - ON, Qold.max(1) + ON
    for k in np.where(same < 0)[0]:
        T = U[k]
        flat = np.where((n_old @ n_new[k] > 0.999)
                        & (np.abs(((T[:, None, :] - Qold[None, :, 0, :]) * n_old[None]).sum(2)).max(0) < ON)
                        & (lo <= T.max(0)).all(1) & (hi >= T.min(0)).all(1))[0]
        if not len(flat):
            continue

        def inside(p):
            best, bb = -1, None
            for i in flat:
                b = SH.bary_in(Qold[i], p)
                if b.min() >= -1e-4 and (best < 0 or b.min() > bb.min()):
                    best, bb = int(i), b
            return best, bb

        main, _ = inside(T.mean(0))
        if main < 0:
            continue
        tri = np.zeros(3, int)
        bary = np.zeros((3, 3))
        uv = np.zeros((3, 2))
        seam = False
        for c in range(3):
            ext = SH.bary_in(Qold[main], T[c])
            uv_main = ext @ UVold[main]
            if ext.min() >= -1e-4:          # on the middle's own triangle (an edge it shares counts as its own)
                j, b = main, ext
            else:
                j, b = inside(T[c])
            if j < 0:                       # off every flat old triangle: not on the old surface after all
                break
            b = np.clip(b, 0, None)
            b /= b.sum()
            uv_own = b @ UVold[j]
            if j != main and np.abs(uv_own - uv_main).max() > 0.01 * texel:
                seam = True
                uv[c] = uv_main
            else:
                uv[c] = uv_own
            tri[c], bary[c] = j, b
        else:
            on[int(k)] = (main, tri, bary, uv, seam)
    return same, on
