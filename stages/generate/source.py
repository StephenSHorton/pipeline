#!/usr/bin/env python3
"""Check a dense source before anything is painted, reduced or baked from it (docs/generator.md section 7.6).

    source.py --shape SHAPE --paint PAINT --out OUT/source --report OUT/maps/source.json
              [--max-faces 200000] [--flat-ratio 0.02] [--sheet-share 0.03] [--hole-share 0.1]
              [--generated] [--ground] [--views OUT/generate/generate.json] [--front +z] [--kind prop]
              [--missing-share 0.005]

Every source runs this: a generated one (--generated) and a dropped one. Check lines:

  faces      sculta imports at most --max-faces triangles. Always FAIL when over.
  not flat   thinnest side over longest side on the principal axes of the vertices, against --flat-ratio.
             A generated source is also held to its drawing: with a drawn front and side, a mesh whose thinnest level
             width is under a quarter of the drawn one is a card when its ratio is under 0.05 too (a real one measured
             0.022), and a warn when it is thicker: a gate is thin, and its side is often drawn at an angle.
  no sheet   a thin upright sheet through the middle, sticking out of the body (sheet.py). An upright interior slab with
             --sheet-share of the surface or more is a place to look, not a fault: a chair, a table or a house has one.
             FAIL only when it runs through the body, sticks out past it, and the drawn views have nothing there; or
             when it sticks out by more than the whole body and the drawn views plainly show the body without it. With
             no drawn views to ask it warns.
  length     generated sources only (holes.py): the generator builds in the middle of a 1 m box, so a mesh under 0.95 m long that
             stops further from the box's wall at one end than at the other is missing an end.
  holes      generated sources only (holes.py): a ball rolled over the model from outside gets into its hollow body and
             reaches more than --hole-share of the skin from inside. FAIL for a ball 0.10 m wide, warn for 0.056 m.
             Parts open by design and thin boards are not judged: a hole in one is not seen.
             Both are measured on the mesh as built, before any turn. A dropped model has no known size: nothing is said.
             By --kind (stages/common/kinds.py): a building's open bottom is no hole (the ball stays above the lowest
             0.05 m); a plant's big hole is a warn (a canopy is all gaps).
  missing    generated sources with drawn views (missing.py): a part both opposite drawn views have and the model lacks,
             a wheel or a leg, as a share of the drawn outline. Underneath, with at least half of the part's length gone,
             FAIL over --missing-share, with where it is; on top, at the ends, or a part only shorter than drawn: a warn.
             No pair of opposite views fitting the model's outline at all is a warn; a pair not compared is a note.
  facing     generated sources with --views: the mesh's outline and colours against the drawn views at the four
             quarter turns (facing.py). An answer that is not --front already turns the mesh (below). `warn facing unclear`
             when the front and back views and the side views disagree, when only the side views can tell (the mesh is
             turned by the better evidence, and the line says which), or when nothing can (left as built). A dropped
             model faces as its file says: a note with the longest axis.
  proportions  with --views: the mesh's width and length over its height against the drawn ones; warn over 20% off.

The flat and sheet checks FAIL only for a generated source; for a dropped model they warn (the user chose that model).
A FAIL exits 1: nothing is reduced or baked from a broken source. Thresholds come from a few hen outputs and block shapes
(docs/generator.md section 2); --flat-ratio, --sheet-share and --hole-share (length and holes) are settings, null turns each off
(--hole-share 1: only the holes), and --missing-share null turns the missing parts off.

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
from glb import COMPONENTS, TYPES, GLB, GLBError, world_matrices  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import facing  # noqa: E402
import holes  # noqa: E402
import missing  # noqa: E402
import sheet  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
import kinds  # noqa: E402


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


def painted(g: GLB) -> np.ndarray | None:
    """(F, 3) sRGB 0-255: each triangle's base colour at its middle, in the order of triangles(). None when the file
    has no colours this can read (no material, an image that is not inside the file)."""
    out = []
    for n in g.J.get("nodes", []):
        if "mesh" not in n:
            continue
        for p in g.J["meshes"][n["mesh"]]["primitives"]:
            if p.get("mode", 4) != 4:
                continue
            count = (g.J["accessors"][p["indices"] if "indices" in p else p["attributes"]["POSITION"]]["count"]) // 3
            try:
                pbr = g.J["materials"][p["material"]].get("pbrMetallicRoughness", {})
                c = np.ones((count, 3))
                if "baseColorTexture" in pbr:
                    info = pbr["baseColorTexture"]
                    uv = g.accessor(p["attributes"][f"TEXCOORD_{info.get('texCoord', 0)}"])
                    I = g.accessor(p["indices"]).ravel().astype(np.int64) if "indices" in p else np.arange(len(uv))
                    uv = uv[I[: count * 3]].reshape(-1, 3, 2).mean(1)
                    px = g.texture_pixels(info["index"])
                    h, w = px.shape[:2]
                    c = px[(uv[:, 1] * h).astype(np.int64) % h, (uv[:, 0] * w).astype(np.int64) % w, :3] / 255.0
                factor = np.asarray(pbr.get("baseColorFactor", [1, 1, 1, 1])[:3], float)  # linear; the texture is sRGB
                out.append(c * factor ** (1 / 2.2) * 255)
            except (KeyError, IndexError, GLBError, OSError):
                return None
    return np.concatenate(out).clip(0, 255) if out else None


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


CARD = 0.25  # of the drawn thinnest width over height; real hens kept 0.9 to 1.3 of it, the card 0.05
CARD_RATIO = 0.05  # thinnest over longest: over this a mesh thinner than its drawing is a warn. Real cards: 0.004 and
#                    0.022. A good five-bar gate: 0.094, its sides drawn three-quarter on, 0.88 of the height wide


def thin_side(T: np.ndarray, views: dict[int, Path]) -> tuple[float, float] | None:
    """(the mesh's, the drawing's) thinnest width over height, level, at any angle on the mesh. None without a drawn
    front and a drawn side: one view alone does not say how deep the subject is."""
    d = {az: m.shape[1] / m.shape[0] for az, p in views.items() if (m := facing.drawn_outline(p)) is not None}
    if not any(az in d for az in (0, 180)) or not any(az in d for az in (90, 270)):
        return None
    V = T.reshape(-1, 3)
    tall = float(np.ptp(V[:, 1]))
    if tall <= 0:
        return None
    a = np.radians(np.arange(0, 180, 5))
    return min(float(np.ptp(V[:, 0] * c + V[:, 2] * s)) for c, s in zip(np.cos(a), np.sin(a))) / tall, min(d.values())


def slab_share(T: np.ndarray) -> dict:
    """The largest share of the surface in one interior slab, over the 3 principal and 3 world axes (for the report)."""
    nrm, size = sheet.normals(T)
    best = {"share": 0.0, "axis": None}
    for kind, axes in (("principal", principal_axes(T)), ("world", np.eye(3))):
        for a in axes:
            share = sheet.inner(sheet.slabs(T, nrm, size, a)[2])
            i = int(share.argmax())
            if share[i] > best["share"]:
                best = {"share": float(share[i]), "axis": [round(float(v), 4) for v in a], "kind": kind, "slab": i}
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


ASKEW = 15  # degrees: a side view drawn further than this from square-on (split.ANGLE_MAX) does not show the length


def askew_views(record: Path) -> dict[str, int]:
    """{view: degrees} of the side views that concept measured as three-quarter ones (decisions.md D63)."""
    return {v["id"]: abs(v["angle"]) for v in json.loads(record.read_text()).get("views", []) if abs(v.get("angle") or 0) > ASKEW}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--shape", type=Path, required=True)
    ap.add_argument("--paint", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--report", type=Path, required=True)
    ap.add_argument("--max-faces", type=int, default=200000)
    ap.add_argument("--flat-ratio", type=lambda v: None if v == "null" else float(v), default=0.02)
    ap.add_argument("--sheet-share", type=lambda v: None if v == "null" else float(v), default=0.03)
    ap.add_argument("--hole-share", type=lambda v: None if v == "null" else float(v), default=0.1)
    ap.add_argument("--generated", action="store_true")
    ap.add_argument("--ground", action="store_true")
    ap.add_argument("--views", type=Path, help="generate.json: turn the mesh to face --front, by the drawn views")
    ap.add_argument("--front", choices=tuple(facing.FRONT_AZ), default="+z")
    ap.add_argument("--kind", choices=kinds.KINDS, default="prop", help="what kind of thing it is (stages/common/kinds.py)")
    ap.add_argument("--missing-share", type=lambda v: None if v == "null" else float(v), default=missing.LIMIT)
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
    views, drawn = drawn_views(a.views) if a.views else ({}, False)
    T = triangles(shape)
    thin = thin_side(T, views) if drawn and a.flat_ratio is not None else None
    if a.flat_ratio is None:
        line("note", f"flat not checked (setting flat_ratio is null): thinnest side {m['box_ratio']:.3f} of the longest")
    else:
        ok = m["box_ratio"] >= a.flat_ratio
        thinner = ok and thin and thin[0] < CARD * thin[1]
        drawing = f", and {thin[0]:.2f} of the height where the drawing has {thin[1]:.2f}" if thinner else ""
        if thinner and m["box_ratio"] >= CARD_RATIO:
            line("warn", f"thinner than drawn: thinnest side {m['box_ratio']:.3f} of the longest{drawing}. Right for a thin thing whose "
                 "side was drawn at an angle; if it should be deep, draw it again with a new seed")
        else:
            ok = ok and not thinner
            line("ok" if ok else hard, f"{'not flat' if ok else 'flat card'}: thinnest side {m['box_ratio']:.3f} of the longest{drawing} "
                 f"(limit {a.flat_ratio}; setting flat_ratio, null turns it off)")
    found = None
    if a.sheet_share is None:
        line("note", "sheet through the middle not checked (setting sheet_share is null)")
    else:
        found = sheet.look(T, principal_axes(T), a.sheet_share, views if drawn else None)
        is_, words = sheet.verdict(found)
        line(hard if is_ == "FAIL" else is_, ("no sheet through the middle: " if is_ == "ok" else "a sheet through the middle: ") + words
             + ("" if is_ == "ok" else " (setting sheet_share, null turns this check off)"))
    hollow = {"longest": None, "stops_short": None, "open_share": None, "open_share_big": None}
    if a.generated and a.hole_share is None:
        line("note", "missing ends and holes not checked (setting hole_share is null)")
    elif a.generated:
        rule = kinds.RULES[a.kind]
        hollow, said = holes.look(T, a.hole_share, rule["ground"], "warn" if rule["holes"] == "warn" else "FAIL")
        for s, words in said:
            line(s, words)
    lack = None
    if a.generated and drawn and a.missing_share is None:
        line("note", "missing parts not checked (setting missing_share is null)")
    elif a.generated and drawn:
        lack = missing.look(T, views)
        off = "setting missing_share, null turns it off"
        for words in lack["unchecked"]:
            line("note", f"missing parts: {words}")
        if lack["share"] is None and lack["poor"]:
            line("warn", f"missing parts not checked: {lack['why']}. Look all round it before you use it ({off})")
        elif lack["share"] is None:
            line("note", f"missing parts not checked: {lack['why']}")
        else:
            def views_of(az):
                return "side" if az in (90, 270) else "front and back"
            if lack["share"] > a.missing_share:
                line("FAIL", f"a part is missing: {lack['where']}. Both drawn {views_of(lack['view'])} views have it ({lack['share']:.1%} "
                     f"of their outline, limit {a.missing_share:.1%}) and the model lacks at least half of it, with nothing near. Make "
                     f"it again: a new random start often comes out whole ({off})")
            else:
                line("ok", f"nothing missing underneath that the drawn views have: at most {lack['share']:.1%} of their outline (limit "
                     f"{a.missing_share:.1%}; {off}). A part hidden behind another one, or thin, is not seen")
            if lack["other"] > a.missing_share:
                line("warn", f"a part may be missing: {lack['other_where']}. Both drawn {views_of(lack['other_view'])} views have it "
                     f"({lack['other']:.1%} of their outline) and the model has less of it or nothing there. It may only be built "
                     f"otherwise (a tail lower than drawn, a leg a little short): look all round it before you use it ({off})")
    turn, seen = 0, None
    if a.views is None:
        line("note", f"facing not checked: longest axis {m['longest_axis']}")
    elif any(r["status"] == "FAIL" for r in rows):
        line("note", "facing not checked: the source is broken")
    else:
        if drawn:
            C = painted(paint)
            seen = facing.match(T, views, None if C is None else (T if paint is shape else triangles(paint), C))
        else:
            seen = {"turn": None, "why": "it was built from one picture, not from drawn views", "proportions": None}
        if seen["turn"] is None:
            line("warn", f"facing unclear: {seen['why']}; left as built, longest axis {m['longest_axis']}. Check that it faces {a.front}")
        else:
            turn = (seen["turn"] + facing.FRONT_AZ[a.front]) % 360
            if seen["why"]:
                line("warn", f"facing unclear: {seen['why']}; " + (f"turned {turn} degrees" if turn else "left as built")
                     + f". Check that it faces {a.front}")
            else:
                line("ok", f"faces {a.front}" + (f": turned {turn} degrees to match the drawn views" if turn else ", as the drawn views do"))
        askew = askew_views(a.views) if drawn else {}
        if askew and (seen["proportions"] or {}).pop("length", None):
            line("note", "length not compared with the drawing: " + " and ".join(f"the {k} view was drawn {d} degrees from square-on" for k, d in askew.items()))
        if seen["proportions"]:
            wrong = facing.off(seen["proportions"])
            line("warn" if wrong else "ok", ("proportions differ from the drawing: " if wrong else "proportions as drawn: ")
                 + ", ".join(f"{k} {v['mesh']:.2f} of the height (drawn {v['drawn']:.2f})" for k, v in seen["proportions"].items())
                 + (f"; more than {facing.PROPORTION:.0%} off" if wrong else ""))
        elif drawn:
            line("note", "proportions not checked: which side is which is unclear")

    report = {"version": 1, "shape": str(a.shape), "paint": str(a.paint), "generated": a.generated, **m,
              "paint_faces": paint_faces, "max_faces": a.max_faces, "flat_ratio": a.flat_ratio, "sheet_share": a.sheet_share, "sheet": found,
              "hole_share": a.hole_share, **hollow, "kind": a.kind, "missing_share": a.missing_share, "missing": lack, "thin_side": thin and [round(v, 4) for v in thin],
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
