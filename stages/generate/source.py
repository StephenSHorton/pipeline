#!/usr/bin/env python3
"""Check a dense source before anything is painted, reduced or baked from it (docs/generator.md section 7.6).

    source.py --shape SHAPE --paint PAINT --out OUT/source --report OUT/maps/source.json
              [--max-faces 200000] [--flat-ratio 0.02] [--sheet-share 0.03] [--generated] [--ground]
              [--views OUT/generate/generate.json] [--front +z]

Every source runs this: a generated one (--generated) and a dropped one. Check lines:

  faces      sculta imports at most --max-faces triangles. Always FAIL when over.
  not flat   thinnest side over longest side on the principal axes of the vertices, against --flat-ratio.
  no sheet   the largest share of the surface lying in one thin interior slab, against --sheet-share: for each of the
             three principal axes and the three world axes, faces whose normal is within 18 degrees of the axis are
             binned by centroid into 200 slabs across the model's extent; the outer 5% at both ends is ignored, so a
             crate's own outer faces are not a sheet.
  facing     generated sources with --views: the mesh's outline against the drawn views at the four quarter turns
             (facing.py). A clear match that is not --front already turns the mesh (below); an unclear one prints
             `warn` and leaves it. A dropped model faces as its file says: a note with the longest axis.

The flat and sheet checks FAIL only for a generated source; for a dropped model they warn (a shelf or a floored
building may trip them, and the user chose that model). A FAIL exits 1: nothing is reduced or baked from a broken
source. Thresholds come from three hen outputs only (docs/generator.md section 2): settings, null turns each off.

With --ground both meshes are moved by the same -min y (the shape's lowest point, in world space). A turn and that move
are written into the vertex data (POSITION, and NORMAL and TANGENT for a turn), never as a node transform, into
OUT/source/shape.glb and paint.glb. --ground or --views writes both files whatever the answers were, so later steps
always have them to read; without either nothing is written but the report.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "export" / "master"))
from glb import COMPONENTS, TYPES, GLB, world_matrices  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import facing  # noqa: E402

SLABS = 200
EDGE = 0.05
NORMAL_DEG = 18.0


def triangles(g: GLB) -> np.ndarray:
    """(F, 3, 3) world-space corners of every triangle of every mesh node (mode 4 only)."""
    W = world_matrices(g.J)
    out = []
    for i, n in enumerate(g.J.get("nodes", [])):
        if "mesh" not in n:
            continue
        for p in g.J["meshes"][n["mesh"]]["primitives"]:
            if p.get("mode", 4) != 4:
                continue
            P = g.accessor(p["attributes"]["POSITION"]).astype(np.float64)
            P = P @ W[i][:3, :3].T + W[i][:3, 3]
            I = g.accessor(p["indices"]).ravel().astype(np.int64) if "indices" in p else np.arange(len(P))
            out.append(P[I[: len(I) // 3 * 3]].reshape(-1, 3, 3))
    return np.concatenate(out) if out else np.zeros((0, 3, 3))


def face_count(g: GLB) -> int:
    n = 0
    for m in g.J.get("meshes", []):
        for p in m["primitives"]:
            if p.get("mode", 4) == 4:
                n += (g.J["accessors"][p["indices"]]["count"] if "indices" in p else g.J["accessors"][p["attributes"]["POSITION"]]["count"]) // 3
    return n


def principal_axes(T: np.ndarray) -> np.ndarray:
    """(3, 3) rows = unit principal axes of the vertices (corners, each vertex once)."""
    V = np.unique(T.reshape(-1, 3), axis=0)
    c = V - V.mean(0)
    _, _, vt = np.linalg.svd(c, full_matrices=False)
    return vt


def box_ratio(T: np.ndarray) -> tuple[float, np.ndarray]:
    """thinnest over longest side on the principal axes; also the extents along those axes."""
    V = np.unique(T.reshape(-1, 3), axis=0)
    ax = principal_axes(T)
    x = (V - V.mean(0)) @ ax.T
    ext = x.max(0) - x.min(0)
    return (float(ext.min() / ext.max()) if ext.max() > 0 else 0.0), ext


def slab_share(T: np.ndarray) -> dict:
    """The largest share of the surface in one interior slab, over the 3 principal and 3 world axes."""
    e1, e2 = T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]
    cr = np.cross(e1, e2)
    two_a = np.linalg.norm(cr, axis=1)
    total = two_a.sum()
    if total <= 0:
        return {"share": 0.0, "axis": None}
    nrm = cr / np.maximum(two_a, 1e-30)[:, None]
    cen = T.mean(1)
    cos_lim = np.cos(np.radians(NORMAL_DEG))
    best = {"share": 0.0, "axis": None}
    axes = [("principal", a) for a in principal_axes(T)] + [("world", a) for a in np.eye(3)]
    lo_bin, hi_bin = int(round(EDGE * SLABS)), SLABS - int(round(EDGE * SLABS))
    for kind, a in axes:
        along = np.abs(nrm @ a) >= cos_lim
        if not along.any():
            continue
        d_all = T.reshape(-1, 3) @ a
        lo, hi = d_all.min(), d_all.max()
        if hi - lo <= 0:
            continue
        b = np.clip(((cen[along] @ a - lo) / (hi - lo) * SLABS).astype(np.int64), 0, SLABS - 1)
        area = np.bincount(b, weights=two_a[along], minlength=SLABS)[lo_bin:hi_bin]
        if not len(area):
            continue
        k = int(area.argmax())
        s = float(area[k] / total)
        if s > best["share"]:
            best = {"share": s, "axis": [round(float(v), 4) for v in a], "kind": kind, "slab": k + lo_bin}
    return best


def longest_axis(T: np.ndarray) -> str:
    ext = T.reshape(-1, 3).max(0) - T.reshape(-1, 3).min(0)
    return "XYZ"[int(ext.argmax())]


def measure(g: GLB) -> dict:
    T = triangles(g)
    ratio, ext = box_ratio(T)
    return {"faces": face_count(g), "box_ratio": ratio, "principal_extent": [round(float(v), 4) for v in ext],
            "slab": slab_share(T), "longest_axis": longest_axis(T),
            "min": [round(float(v), 4) for v in T.reshape(-1, 3).min(0)], "max": [round(float(v), 4) for v in T.reshape(-1, 3).max(0)]}


def floats(J: dict, B: bytearray, ai: int) -> np.ndarray:
    """A writable view of a plain float accessor's data inside B."""
    x = J["accessors"][ai]
    if x["componentType"] != 5126 or x.get("normalized") or "sparse" in x:
        raise SystemExit("vertex data is not plain float: cannot move the source by rewriting it")
    v = J["bufferViews"][x["bufferView"]]
    k, dt = TYPES[x["type"]], np.dtype(COMPONENTS[x["componentType"]])
    return np.ndarray((x["count"], k), dt, B, v.get("byteOffset", 0) + x.get("byteOffset", 0), (v.get("byteStride", dt.itemsize * k), dt.itemsize))


def moved(g: GLB, dy: float, turn: int = 0) -> bytes:
    """The GLB turned about the world's +Y by `turn` degrees (quarter turns) and then moved up by dy, in world space,
    by rewriting the vertex data (no node transform added)."""
    J = json.loads(json.dumps(g.J))
    B = bytearray(g.bin)
    W = world_matrices(J)
    R = facing.yaw(turn)
    done: dict[int, tuple] = {}
    for i, n in enumerate(J.get("nodes", [])):
        if "mesh" not in n:
            continue
        L, t = W[i][:3, :3], W[i][:3, 3]
        # world p' = R p + dy, with p = L x + t: x' = A x + b
        A = np.linalg.solve(L, R @ L) if turn % 360 else np.eye(3)
        b = np.linalg.solve(L, R @ t - t + np.array([0.0, dy, 0.0]))
        for p in J["meshes"][n["mesh"]]["primitives"]:
            at = p["attributes"]
            if turn % 360 and p.get("targets"):
                raise SystemExit("the source has morph targets: cannot turn it by rewriting it")
            for name in ("POSITION", "NORMAL", "TANGENT") if turn % 360 else ("POSITION",):
                if name not in at:
                    continue
                ai = at[name]
                key = (name, *np.round(A.ravel(), 9), *np.round(b, 9))
                if ai in done:
                    if done[ai] != key:
                        raise SystemExit("one vertex accessor is placed by two different node transforms: cannot move it by rewriting it")
                    continue
                done[ai] = key
                dst = floats(J, B, ai)
                old = g.accessor(ai).astype(np.float64)
                if name == "POSITION":
                    dst[:] = (old @ A.T + b).astype(np.float32)
                    x, P32 = J["accessors"][ai], dst.astype(np.float64)
                    x["min"], x["max"] = P32.min(0).tolist(), P32.max(0).tolist()
                    continue
                # a normal goes by the inverse transpose, a tangent like a direction; both keep length 1
                v = old[:, :3] @ (np.linalg.inv(A) if name == "NORMAL" else A.T)
                size = np.linalg.norm(v, axis=1, keepdims=True)
                dst[:, :3] = np.where(size > 0, v / np.maximum(size, 1e-30), old[:, :3]).astype(np.float32)
    return GLB.from_json(J, bytes(B)).to_bytes()


def drawn_views(record: Path) -> tuple[dict[int, Path], bool]:
    """{azimuth: cleaned view} from generate.json, and whether they are drawn views (not one picture, concept off)."""
    doc = json.loads(record.read_text())
    views = {int(v["azimuth"]): record.parent / v["file"] for v in doc.get("views", []) if (record.parent / v["file"]).is_file()}
    return views, len(doc.get("views", [])) > 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--shape", type=Path, required=True)
    ap.add_argument("--paint", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--report", type=Path, required=True)
    ap.add_argument("--max-faces", type=int, default=200000)
    ap.add_argument("--flat-ratio", type=lambda v: None if v == "null" else float(v), default=0.02)
    ap.add_argument("--sheet-share", type=lambda v: None if v == "null" else float(v), default=0.03)
    ap.add_argument("--generated", action="store_true")
    ap.add_argument("--ground", action="store_true")
    ap.add_argument("--views", type=Path, help="generate.json: turn the mesh to face --front, by the drawn views' outlines")
    ap.add_argument("--front", choices=tuple(facing.FRONT_AZ), default="+z")
    a = ap.parse_args(argv)

    shape = GLB.load(a.shape)
    paint = shape if a.paint.resolve() == a.shape.resolve() else GLB.load(a.paint)
    m = measure(shape)
    paint_faces = m["faces"] if paint is shape else face_count(paint)
    rows: list[dict] = []

    def line(status: str, text: str) -> None:
        rows.append({"status": status, "text": text})
        print(f"  {status:<5} [source] {text}", flush=True)

    hard = "FAIL" if a.generated else "warn"
    faces = max(m["faces"], paint_faces)
    which = "" if paint is shape or paint_faces == m["faces"] else f" (shape {m['faces']:,}, paint {paint_faces:,})"
    if faces > a.max_faces:
        line("FAIL", f"faces: {faces:,}{which}: sculta imports at most {a.max_faces:,}"
             + ("" if a.generated else f"; reduce it to {a.max_faces:,} faces first"))
    else:
        line("ok", f"faces: {faces:,}{which} (sculta imports at most {a.max_faces:,})")
    if a.flat_ratio is None:
        line("note", f"flat not checked (setting flat_ratio is null): thinnest side {m['box_ratio']:.3f} of the longest")
    else:
        ok = m["box_ratio"] >= a.flat_ratio
        line("ok" if ok else hard, f"{'not flat' if ok else 'flat card'}: thinnest side {m['box_ratio']:.3f} of the longest "
             f"(limit {a.flat_ratio}; setting flat_ratio, null turns it off)")
    s = m["slab"]["share"]
    if a.sheet_share is None:
        line("note", f"sheet not checked (setting sheet_share is null): {s:.1%} of the surface in one slab")
    else:
        ok = s < a.sheet_share
        line("ok" if ok else hard, f"{'no sheet inside' if ok else 'a sheet inside'}: {s:.1%} of the surface in one slab "
             f"(limit {a.sheet_share:.0%}; setting sheet_share, null turns it off)")
    turn, seen = 0, None
    if a.views is None:
        line("note", f"facing not checked: longest axis {m['longest_axis']}")
    elif any(r["status"] == "FAIL" for r in rows):
        line("note", "facing not checked: the source is broken")
    else:
        views, drawn = drawn_views(a.views)
        seen = facing.match(triangles(shape), views) if drawn else {"turn": None, "why": "it was built from one picture, not from drawn views"}
        if seen["turn"] is None:
            line("warn", f"facing unclear: {seen['why']}; left as built, longest axis {m['longest_axis']}. Check that it faces {a.front}")
        else:
            turn = (seen["turn"] + facing.FRONT_AZ[a.front]) % 360
            line("ok", f"faces {a.front}" + (f": turned {turn} degrees to match the drawn views" if turn else ", as the drawn views do"))

    report = {"version": 1, "shape": str(a.shape), "paint": str(a.paint), "generated": a.generated, **m,
              "paint_faces": paint_faces, "max_faces": a.max_faces, "flat_ratio": a.flat_ratio, "sheet_share": a.sheet_share,
              "facing": seen and {**seen, "front": a.front, "turned": turn}, "grounded": None, "rows": rows}
    failed = any(r["status"] == "FAIL" for r in rows)
    if (a.ground or a.views) and not failed:
        dy = -m["min"][1] if a.ground else 0.0
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "shape.glb").write_bytes(moved(shape, dy, turn))
        (a.out / "paint.glb").write_bytes(moved(paint, dy, turn))
        if a.ground:
            report["grounded"] = {"moved_up": round(dy, 6), "shape": str(a.out / "shape.glb"), "paint": str(a.out / "paint.glb")}
            line("ok", f"stood on the ground (moved {'up' if dy >= 0 else 'down'} {abs(dy):.3f})")
    a.report.parent.mkdir(parents=True, exist_ok=True)
    a.report.write_text(json.dumps(report, indent=2) + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
