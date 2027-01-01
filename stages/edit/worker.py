#!/usr/bin/env python3
"""The edit worker (docs/edit-worker.md): holds one edit session's model and answers the app core's requests, one JSON
line in, one JSON line out.

    <py> -u stages/edit/worker.py --session <asset>/edits/<id>

stdout carries protocol lines only (the hello, then one answer per request); everything else goes to stderr. A
command that changes the model works on a copy and keeps it only when it succeeds, then writes the model to the
session's model/ folder before answering, so a refusal changes nothing and a new worker carries on with `load`.
Pictures go in the session's pictures/ folder. No model is loaded and nothing is downloaded: numpy on the CPU.
"""
from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path

PROTO = sys.stdout            # protocol lines only
sys.stdout = sys.stderr       # anything else printed goes to the log

import numpy as np  # noqa: E402

import paths  # noqa: E402,F401
import carve  # noqa: E402
import clips as CL  # noqa: E402
import inside as IN  # noqa: E402
import wounds as WO  # noqa: E402
import lasso as LS  # noqa: E402
import pack  # noqa: E402
import paint as PT  # noqa: E402
import raster as RA  # noqa: E402
import rigging as RG  # noqa: E402
import shape as SH  # noqa: E402
import stiff as ST  # noqa: E402
import sweep as SW  # noqa: E402
import weather as WT  # noqa: E402
import where as WH  # noqa: E402
from model import Model, Refused, good_name  # noqa: E402
from PIL import Image  # noqa: E402

PROTOCOL = 1
VIEWS = tuple(RA.VIEWS)


def r4(v):
    return [round(float(x), 4) for x in v] if np.ndim(v) else round(float(v), 4)


class Worker:
    def __init__(self, session: Path, muscle: bool = True):
        self.muscle = muscle
        self.dir = Path(session)
        self.asset = self.dir.parent.parent
        self.m: Model | None = None
        self.id = 0
        self.changing = {"select", "cut", "rig_auto", "bone_add", "bone_set", "skin_auto", "weights", "clip", "keys", "walk", "trot", "make_move",
                         # Slice 3: shape edits that keep the paint (shape.py)
                         "transform", "smooth", "thicken", "extrude", "inset", "delete", "add", "subdivide", "weld",
                         "symmetrize", "fill", "reduce",
                         # Slice 4: new colours (paint.py, D49)
                         "paint", "recolour",
                         # which parts are metal (paint.py, D65)
                         "metal",
                         # wear painted from the surface's own edges and hollows (weather.py, D66)
                         "weather",
                         # the inside parts (inside.py, D61)
                         "inside_make", "inside_remove",
                         # solid parts that turn on joints (stiff.py, D70)
                         "stiff"}
        self.reading = {"look", "measure", "slice", "paint_at", "selections", "frames", "check_motion", "summary", "pick", "joint_sweep"}

    @property
    def commands(self) -> list[str]:
        return ["open", "load", "save", "summary", "quit", *sorted(self.changing), *sorted(self.reading - {"summary"})]

    # ---- the session ------------------------------------------------------------------------------------------------
    def model(self) -> Model:
        if self.m is None:
            if (self.dir / "model" / "state.json").is_file():
                self.m = Model.load(self.dir / "model")
            else:
                raise Refused("the session has no model yet: it was never opened")
        return self.m

    def keep(self, m: Model) -> None:
        m.write(self.dir / "model")
        self.m = m

    def pic(self, what: str, im: Image.Image) -> dict:
        d = self.dir / "pictures"
        d.mkdir(parents=True, exist_ok=True)
        base = f"{self.id:04d}-{what}"
        p, k = d / f"{base}.png", 1
        while p.exists():          # a worker started again counts ids from 1: never draw over an earlier picture
            k += 1
            p = d / f"{base}-{k}.png"
        im.save(p)
        # path: the file itself, for an AI that can read files (one call, no fetch); rel: for GET /api/file
        return {"name": what, "rel": p.relative_to(self.asset).as_posix(), "path": str(p.resolve())}

    # ---- the core's own requests ------------------------------------------------------------------------------------
    def r_open(self, a):
        aj = a.get("asset_json")
        kind, kind_from, budget = self._kind(a)
        m = Model.from_master(Path(a["master"]), Path(aj) if aj else None, a.get("stem") or "model", kind,
                              a.get("height_m"), budget)
        m.meta["kind_from"] = kind_from
        m.write(self.dir / "model", source=Path(a["master"]))
        self.m = m
        return m.summary(), False

    def _kind(self, a):
        """(kind, where it came from, budget), resolved as make-asset does (stages/common/kinds.py): the setting, the
        guess kept with the height, the setting animal, then the asset's own words (a dog is an animal), else prop.
        The budget is the setting faces when it is a number, else the kind's."""
        import kinds as KN
        settings = dict(a.get("settings") or {})
        if a.get("kind") in KN.KINDS and settings.get("kind") is None:
            settings["kind"] = a["kind"]
            kind, how = a["kind"], "set" if a.get("settings") is None else "guessed with the height"
        else:
            try:
                kind, how = KN.resolve(settings, self.asset if self.asset.is_dir() else None)
            except SystemExit as e:
                raise Refused(str(e)) from e
        faces = a.get("faces", settings.get("faces"))
        budget = faces if isinstance(faces, int) and faces >= 4 else KN.RULES[kind]["faces"]
        return kind, how, budget

    def r_load(self, a):
        self.m = Model.load(self.dir / "model")
        return self.m.summary(), False

    def r_summary(self, a):
        return self.model().summary(), False

    def r_save(self, a):
        m = self.model()
        out = pack.save(m, Path(a["dir"]), bool(a.get("inside")))
        out["summary"] = m.summary()
        return out, False

    # ---- look -------------------------------------------------------------------------------------------------------
    def _frame(self, m: Model, X=None):
        return LS.frame(m, X)

    def _colour_by(self, m: Model, cb: str) -> str:
        if cb in ("bone",) or cb.startswith("weight:"):
            if m.W is None or not m.bones:
                raise Refused(f"colour_by {cb} needs weights: skin_auto first", ["paint", "part"])
            if cb.startswith("weight:") and cb.split(":", 1)[1] not in m.bone_names():
                raise Refused(f"no bone named {cb.split(':', 1)[1]!r}", [f"weight:{n}" for n in m.bone_names()])
        elif cb not in ("paint", "part"):
            raise Refused(f"colour_by {cb!r} is not one of paint, part, bone, weight:<bone>", ["paint", "part", "bone", "weight:<bone>"])
        return cb

    def _bones_at(self, m: Model, clip=None, time=0.0):
        if not m.bones:
            return None
        heads = np.array([b["head"] for b in m.bones], float)
        tails = np.array([b["tail"] for b in m.bones], float)
        if clip is not None:
            c = CL.clip_of(m, clip)
            _, rot, trans = CL.sample(m, c, [time])
            Pw, Qw = CL.world(m, rot, trans)
            tails = Pw[0] + CL.Q.rot(Qw[0], tails - heads)
            heads = Pw[0]
        return heads, tails, m.bone_names()

    def _camera(self, v, lo, hi):
        return LS.camera(self.model(), v, lo, hi)

    def _layers(self, m: Model, X, clip, time, show: str) -> list[dict]:
        """What `show` inside, half or cut draws: the inside parts posed by the skin's own bones, half the skin, or the pieces
        and caps of the cut limbs."""
        out = []
        cut = WO.apart(m, WO.places(m)) if show == "cut" else None
        for x in [y for y in cut["meshes"] if y["kind"] != WO.INSIDE] if cut else IN.meshes(m.inside):
            V = x["V"]
            if clip is not None:
                _, rot, trans = CL.sample(m, CL.clip_of(m, clip), [time])
                V = CL.skin(m, *CL.world(m, rot, trans), V, x["W"])[0]
            skin = "TANGENT" in x  # a piece of the skin (D64) keeps the skin's own maps
            out.append({"X": V, "F": np.arange(len(V)).reshape(-1, 3), "UV": x["UV"],
                        "tex": m.tex if skin else {"baseColor": (cut or m.inside)["picture"]},
                        "factors": m.factors() if skin else IN.MATERIALS.get(x["material"], IN.OTHER)})
        if show == "half":
            h = IN.Half(m)
            out.append({"X": h.mix(X), "F": h.F, "UV": h.mix(m.A["TEXCOORD_0"]), "tex": m.tex, "factors": m.factors(), "shell": True})
        return out

    def r_look(self, a):
        m = self.model()
        views = a.get("views") or ["three_quarter"]
        size = int(a.get("size") or 512)
        cb = self._colour_by(m, a.get("colour_by") or "paint")
        hl = None
        if a.get("highlight"):
            hl = m.selection(a["highlight"])
        show = a.get("show") or "skin"
        if show not in IN.SHOWS:
            raise Refused(f"show {show!r} is not one of {', '.join(IN.SHOWS)}", IN.SHOWS)
        if show != "skin":
            IN.ready(m, f"show {show}")
            if cb != "paint" or hl is not None:
                raise Refused(f"colour_by and highlight are about the skin: leave them out with show {show}", ["skin"])
        clip, time = a.get("clip"), float(a.get("time") or 0.0)
        if clip is not None:
            c = CL.clip_of(m, clip)
            end = CL.frame_times(c)[-1]
            if time > end + 1e-9:
                raise Refused(f"time {time} s is past the end of {clip} ({end:.3f} s)")
        elif a.get("time"):
            raise Refused("time poses the model in a clip: give clip too", m.clip_names())
        X = CL.posed(m, clip, [time])[0]
        layers = self._layers(m, X, clip, time, show) if show != "skin" else None
        lo, hi = self._frame(m, X)
        if show == "cut":           # what is drawn off a limb is in the picture too
            all_ = np.concatenate([y["X"] for y in layers])
            lo, hi = all_.min(0), all_.max(0)
        cams = [self._camera(v, lo, hi) for v in views]
        bones = self._bones_at(m, clip, time) if cb == "bone" or cb.startswith("weight:") else None
        ims = []
        for k, (name, cam) in enumerate(cams):
            label = name + (f"  {clip} t={time:.2f}s" if clip else "") + (f"  {cb}" if cb != "paint" else "")
            if layers:
                im = RA.layered(layers, cam, size, bool(a.get("ticks")), f"{label}  {show}", bool(a.get("wire")))
                ims.append((f"look-{name}" + (f"{k}" if name == "camera" else ""), im))
                continue
            im = RA.picture(m, X, cam, size, cb, hl, bool(a.get("ticks")), label,
                            parts={n: s["tris"] for n, s in m.sel.items()} if cb == "part" else None, bones_at=bones,
                            wire=bool(a.get("wire")))
            ims.append((f"look-{name}" + (f"{k}" if name == "camera" else ""), im))
        if a.get("sheet") and len(ims) > 1:
            sheet = Image.new("RGB", (size * len(ims), size))
            for k, (_, im) in enumerate(ims):
                sheet.paste(im, (size * k, 0))
            ims = [("look-sheet", sheet)]
        return {"pictures": [self.pic(n, im) for n, im in ims]}, False

    # ---- inspect ----------------------------------------------------------------------------------------------------
    def r_measure(self, a):
        m = self.model()
        what = a["what"]
        lo, hi = m.bounds()
        if what == "bounds":
            return {"min": r4(lo), "max": r4(hi), "size": r4(hi - lo), "centre": r4((lo + hi) / 2), "unit": "m"}, False
        if what == "height":
            return {"height_m": r4(hi[1] - lo[1]), "ground_y": r4(lo[1]), "real_height_m": m.meta.get("height_m"),
                    "note": "height_m is the model's own; real_height_m is the asset's real height (D31), when set"}, False
        if what == "distance":
            if a.get("a") is None or a.get("b") is None:
                raise Refused("distance needs two points, a and b", ["a", "b"])
            pa, pb = np.asarray(a["a"], float), np.asarray(a["b"], float)
            return {"distance_m": r4(np.linalg.norm(pb - pa)), "delta": r4(pb - pa)}, False
        raise Refused(f"what {what!r} is not one of bounds, height, distance", ["bounds", "height", "distance"])

    def r_slice(self, a):
        m = self.model()
        ax = "xyz".index(a["axis"])
        bins = int(a.get("bins") or 40)
        C = m.centroids()
        Q = m.P[m.F]
        mask = np.ones(len(m.F), bool)
        lo, hi = m.bounds()
        if a.get("within"):
            blo, bhi = np.asarray(a["within"]["min"], float), np.asarray(a["within"]["max"], float)
            mask = ((C >= blo) & (C <= bhi)).all(1)
            lo, hi = np.maximum(lo, blo), np.minimum(hi, bhi)
            if not mask.any():
                raise Refused("no triangle has its middle inside `within`")
        edges = np.linspace(lo[ax], hi[ax], bins + 1)
        tmin, tmax = Q[:, :, ax].min(1), Q[:, :, ax].max(1)
        T = PT.under(m, mask) if "baseColor" in m.tex else None
        bands = []
        for i in range(bins):
            f, t = edges[i], edges[i + 1]
            inb = mask & (C[:, ax] >= f) & ((C[:, ax] < t) | ((i == bins - 1) & (C[:, ax] <= t)))
            span = mask & (tmax >= f) & (tmin <= t)
            band = {"from": r4(f), "to": r4(t), "triangles": int(inb.sum()), "spanning": int(span.sum()),
                    "gap": bool(not span.any())}
            if T is not None:
                k = (T["point"][:, ax] >= f) & (T["point"][:, ax] < t)
                if k.any():
                    band["brightness"] = round(float(T["lum"][k].mean()), 3)
                    band["darkest"] = round(float(T["lum"][k].min()), 3)
            bands.append(band)
        return {"axis": a["axis"], "bands": bands,
                "note": "triangles: middles in the band; spanning: triangles reaching into it; gap: none reaches it; "
                        "brightness and darkest: the paint there, 0 black to 1 white"}, False

    def r_paint_at(self, a):
        m = self.model()
        given = [k for k in ("point", "box", "select") if a.get(k) is not None]
        if len(given) != 1:
            raise Refused("paint_at takes one of point, box or select", ["point", "box", "select"])
        T = PT.texels(m)
        if given[0] == "point":
            from scipy.spatial import cKDTree
            p = np.asarray(a["point"], float)
            dist, i = cKDTree(T["point"]).query(p)
            k = np.array([i])
            near = {"distance_m": r4(dist)}
        elif given[0] == "box":
            blo, bhi = np.asarray(a["box"]["min"], float), np.asarray(a["box"]["max"], float)
            k = np.where(((T["point"] >= blo) & (T["point"] <= bhi)).all(1))[0]
            near = {}
            if not len(k):
                raise Refused("no painted surface inside that box")
        else:
            mask = m.selection(a["select"])
            k = np.where(mask[T["tri"]])[0]
            near = {}
        rgb = T["rgb"][k]
        lum = T["lum"][k]
        d = k[int(np.argmin(lum))]
        l_ = k[int(np.argmax(lum))]
        return {"colour": [int(round(x)) for x in rgb.mean(0)], "brightness": round(float(lum.mean()), 3),
                "texels": int(len(k)),
                "darkest": {"point": r4(T["point"][d]), "colour": T["rgb"][d].tolist(), "brightness": round(float(T["lum"][d]), 3)},
                "lightest": {"point": r4(T["point"][l_]), "colour": T["rgb"][l_].tolist(), "brightness": round(float(T["lum"][l_]), 3)},
                **near}, False

    # ---- select -----------------------------------------------------------------------------------------------------
    def _sel_tiles(self, m: Model, mask: np.ndarray, name: str, hl: bool = True, around=None) -> list:
        C = m.P[m.F[mask if around is None else around]].reshape(-1, 3)
        lo, hi = C.min(0), C.max(0)
        mlo, mhi = m.bounds()
        ctr = (lo + hi) / 2
        half = max(float((hi - lo).max()) * 1.1, 0.06 * float((mhi - mlo).max()), 0.02)
        tiles = []
        for v in ("right", "front", "three_quarter"):
            cam = RA.named(v, mlo, mhi, m.front())
            cam.c, cam.half = ctr, half
            tiles.append(RA.picture(m, m.P, cam, 320, "paint", mask if hl else None, False, f"{name}: {v}"))
        return tiles

    def _sel_picture(self, m: Model, mask: np.ndarray, name: str) -> dict:
        tiles = self._sel_tiles(m, mask, name)
        sheet = Image.new("RGB", (320 * len(tiles), 320))
        for k, t in enumerate(tiles):
            sheet.paste(t, (320 * k, 0))
        return self.pic(f"select-{name}", sheet)

    def _before_after(self, before: Model, after: Model, mask_before, mask_after, name: str, what: str) -> dict:
        """The selection's three zoomed tiles from before (top row) and after (bottom row), no highlight: the paint itself."""
        rows = [self._sel_tiles(before, mask_before, f"{name} before", hl=False),
                self._sel_tiles(after, mask_after, f"{name} after", hl=False, around=mask_after)]
        sheet = Image.new("RGB", (320 * 3, 640))
        for r, tiles in enumerate(rows):
            for k, t in enumerate(tiles):
                sheet.paste(t, (320 * k, 320 * r))
        return self.pic(f"{what}-{name}", sheet)

    def _lasso_picture(self, m: Model, mask: np.ndarray, key: str, v: dict, name: str) -> dict:
        """The view the lasso or pick was drawn on, as look draws it, with the polygon or point and the selection."""
        from PIL import ImageDraw
        size = int(v.get("size") or 512)
        view, cam = LS.rest_camera(m, v.get("view"))
        im = RA.picture(m, m.P, cam, size, "paint", mask, False, f"{name}: {key} on {view}")
        dr = ImageDraw.Draw(im)
        if key == "lasso":
            pts = [tuple(map(float, p)) for p in v["points"]]
            dr.line(pts + [pts[0]], fill=(255, 90, 60), width=2)
        else:
            x, y = map(float, v["at"])
            dr.ellipse([x - 4, y - 4, x + 4, y + 4], outline=(255, 90, 60), width=2)
        return self.pic(f"{key}-{name}", im)

    def c_select(self, m: Model, a):
        name = a["name"]
        if not good_name(name):
            raise Refused(f"{name!r} is not a name: use letters, digits, _ and -")
        if name == "rest":
            raise Refused("\"rest\" means everything outside a selection; pick another name")
        mask = WH.evaluate(m, a["where"])
        if not mask.any():
            raise Refused(f"no triangle has its middle in that where; nothing was named {name}")
        again = name in m.sel
        m.sel[name] = {"tris": mask, "where": a["where"]}
        b = m.P[m.F[mask]].reshape(-1, 3)
        res = {"name": name, "triangles": int(mask.sum()), "bounds": {"min": r4(b.min(0)), "max": r4(b.max(0))},
               "pictures": [self._sel_picture(m, mask, name)]}
        drawn = WH.drawn_on(a["where"])
        if drawn:
            res["pictures"].append(self._lasso_picture(m, mask, drawn[0], drawn[1], name))
        return res, f"selected {name}: {int(mask.sum())} triangles" + (" (named again)" if again else "")

    # ---- paint new colours (Slice 4, paint.py, D49) --------------------------------------------------------------------
    def _paint_cmd(self, m: Model, a, fn):
        name = a["select"]
        mask = m.selection(name).copy()
        before = self.model()
        if "baseColor" not in m.tex:
            raise Refused("the model has no base colour map to paint")
        res = fn(m, mask)
        res["pictures"] = [self._before_after(before, m, mask, m.selection(name), name, a.get("_what", "paint"))]
        return res

    def c_paint(self, m: Model, a):
        col = a["colour"]
        res = self._paint_cmd(m, a, lambda mm, k: PT.paint(mm, k, col, a.get("clip")))
        mv = res["moved"]["triangles"]
        return res, (f"painted {a['select']} {res['colour']} on {res['triangles']} triangles"
                     + (f" ({res['texels_painted']} texels inside clip)" if "clip" in res else "")
                     + (f" ({mv} on the border given their own texels" + (f", {res['moved']['turned']} turned" if res['moved']['turned'] else "") + ")" if mv else "")
                     + f"; {res['free_after']:.0%} of the texture free")

    def c_recolour(self, m: Model, a):
        s = float(a.get("strength", 1))
        if s == 0:
            raise Refused("strength 0 changes nothing: nothing to do")
        a = dict(a, _what="recolour")
        res = self._paint_cmd(m, a, lambda mm, k: PT.recolour(mm, k, a["colour"], s, a.get("clip")))
        corr = res["detail_kept"]["lightness_corr"]
        return res, (f"recoloured {a['select']} toward {list(a['colour'])}: mean {res['mean_before']} → {res['mean_after']}"
                     + (f", shading kept (lightness corr {corr:.3f})" if corr is not None else "")
                     + (f"; {res['clipped']:.0%} of its texels were past what a screen shows and were brought back"
                        if res["clipped"] else ""))

    def c_metal(self, m: Model, a):
        on = a.get("on", True)
        res = self._paint_cmd(m, dict(a, _what="metal"), lambda mm, k: PT.metal(mm, a["select"], on, a.get("roughness"), a.get("clip"), a.get("bare"),
                                                                                      a.get("colour")))
        return res, (f"{a['select']} is {'metal' if on else 'not metal'}: {res['texels']} texels, roughness {res['roughness']:.2f}; "
                     + (f"metal on {res['metal_share']:.1%} of the model's texture" if res["metal_parts"] else "no metal on the model"))

    def c_weather(self, m: Model, a):
        a = dict(a, _what="weather")
        res = self._paint_cmd(m, a, lambda mm, k: WT.weather(mm, k, a["kind"], a["amount"], a.get("seed") or 0,
                                                             a.get("clip"), a.get("on")))
        return res, (f"{res['kind']} on {a['select']}: {res['worn']:.0%} of its texels worn"
                     + (f" ({res['moved']['triangles']} triangles on the border given their own texels)" if res["moved"]["triangles"] else ""))

    def r_pick(self, a):
        return LS.pick_at(self.model(), a), False

    def r_selections(self, a):
        m = self.model()
        return [{"name": k, "triangles": int(v["tris"].sum()), "where": v["where"]} for k, v in m.sel.items()], False

    # ---- mesh, rig, animate -----------------------------------------------------------------------------------------
    def c_cut(self, m: Model, a):
        res = carve.run(m, a)
        who = a["between"][0] if a.get("between") else "the model along the plane"
        return res, f"cut {who} free; {res['open_edges']} open edges, {res['triangles_added']} triangles added"

    # ---- shape edits (Slice 3) --------------------------------------------------------------------------------------
    def _counted(self, m: Model, n0: int, res: dict, line: str):
        """Every shape edit's line ends with the triangle count: now, and what the session opened with (information,
        never a limit)."""
        n = len(m.F)
        frm = m.meta.get("triangles_from")
        res = dict(res)
        res["triangles"] = n
        tail = f"{n:,} triangles" + (f" ({n - n0:+,})" if n != n0 else "") + (f", {frm:,} when opened" if frm else "")
        return res, f"{line}; {tail}"

    @staticmethod
    def _flat(m: Model) -> int:
        return int((SH.area(m.P[m.F]) < 1e-10).sum())

    def _no_flat_faces(self, m: Model, cmd: str, before: int) -> None:
        """A face with no area has no direction for its tangent, and the saved master's check refuses it: a shape edit
        that would make one more is refused, and changes nothing."""
        flat = self._flat(m) - before
        if flat > 0:
            raise Refused(f"{cmd} would leave {flat} triangles with no area (side faces along an edge that runs the way "
                          "the part moves, or spots folded onto each other): move it another way or weld first")

    def _shape(self, fn, m: Model, a, picture: str | None = None):
        n0, flat0 = len(m.F), self._flat(m)
        res, line = fn(m, a)
        self._no_flat_faces(m, fn.__name__.replace("_cmd", ""), flat0)
        if picture and picture in m.sel:
            res["pictures"] = [self._sel_picture(m, m.sel[picture]["tris"], picture)]
        return self._counted(m, n0, res, line)

    def c_transform(self, m, a):
        return self._shape(SH.transform, m, a)

    def c_smooth(self, m, a):
        return self._shape(SH.smooth, m, a, a["select"])

    def c_thicken(self, m, a):
        return self._shape(SH.thicken, m, a, a["select"])

    def c_extrude(self, m, a):
        return self._shape(SH.extrude, m, a, a["select"])

    def c_inset(self, m, a):
        return self._shape(SH.inset, m, a)

    def c_delete(self, m, a):
        return self._shape(SH.delete, m, a)

    def c_add(self, m, a):
        n0, flat0 = len(m.F), self._flat(m)
        res, line = SH.add(m, a)
        self._no_flat_faces(m, "add", flat0)
        res["pictures"] = [self._sel_picture(m, m.sel[res["name"]]["tris"], res["name"])]
        return self._counted(m, n0, res, line)

    def c_subdivide(self, m, a):
        return self._shape(SH.subdivide, m, a)

    def c_weld(self, m, a):
        return self._shape(SH.weld_cmd, m, a)

    def c_symmetrize(self, m, a):
        return self._shape(SH.symmetrize, m, a)

    def c_fill(self, m, a):
        return self._shape(SH.fill, m, a)

    def c_reduce(self, m, a):
        return self._shape(SH.reduce, m, a)

    def c_rig_auto(self, m, a):
        res = RG.rig_auto(m, a)
        return res, f"fitted a skeleton of {len(m.bones)} bones ({res['plan']})"

    def c_bone_add(self, m, a):
        res = RG.bone_add(m, a)
        return res, f"added bone {a['name']}"

    def c_bone_set(self, m, a):
        res = RG.bone_set(m, a)
        return res, f"moved bone {a['name']}"

    def c_skin_auto(self, m, a):
        res = RG.skin_auto(m, a, self.muscle)
        over = {"muscle": ", the leg tops over muscle", "tied": ", the leg tops tied to their bones"}.get(res["leg_tops"]["used"], "")
        return res, f"weighted {res['corners_weighted']} of {res['corners']} corners to {len(res['bones_used'])} bones{over}"

    def c_weights(self, m, a):
        res = RG.weights(m, a)
        n, c = res["spots_set"], res["corners_changed"]
        return res, (f"{a['bone']} weight {a['value']:g} on {a['select']}: {n} spots set, {c} corners changed" +
                     (" (they already had that weight)" if n and not c else ""))

    def c_stiff(self, m, a):
        flat = self._flat(m)
        res, line = ST.make(m, a)
        self._no_flat_faces(m, "stiff", flat)
        lo, hi = m.bounds()
        parts = {n: s["tris"] for n, s in m.sel.items() if n in m.bone_names()}
        sheet = Image.new("RGB", (512 * 2, 512))
        for k, (view, by) in enumerate((("three_quarter", "part"), ("three_quarter", "paint"))):
            sheet.paste(RA.picture(m, m.P, RA.named(view, lo, hi, m.front()), 512, by, None, False, f"stiff: {by}", parts=parts if by == "part" else None), (512 * k, 0))
        res["pictures"] = [self.pic("stiff", sheet)]
        return res, line

    def r_joint_sweep(self, a):
        return SW.sweep(self.model(), a), False

    def c_inside_make(self, m, a):
        r = IN.make(m, a)
        return r, f"put in {r['parts']} inside parts ({', '.join(r['materials'])}), {r['triangles']} triangles"

    def c_inside_remove(self, m, a):
        r = IN.remove(m, a.get("region"))
        return r, f"took out {r['removed']} inside parts" + (f" of {a['region']}" if a.get("region") else "")

    def c_clip(self, m: Model, a):
        name = a["name"]
        if not m.bones:
            raise Refused("no skeleton to animate: rig_auto or bone_add first")
        if not good_name(name):
            raise Refused(f"{name!r} is not a clip name: use letters, digits, _ and -")
        if name in m.clip_names():
            raise Refused(f"a clip named {name} is already there; key it with keys", m.clip_names())
        sec = float(a["seconds"])
        fps = int(a.get("fps") or 30)
        if not 0 < sec <= 600 or not 1 <= fps <= 120:
            raise Refused("seconds is above 0 and at most 600; fps from 1 to 120")
        c = {"name": name, "seconds": sec, "fps": fps, "loop": bool(a.get("loop", False)), "channels": {}}
        m.clips.append(c)
        n = len(CL.frame_times(c)) - 1
        return ({"clip": {k: c[k] for k in ("name", "seconds", "fps", "loop")}, "frames": n, "clips": m.clip_names()},
                f"added clip {name} ({sec:g} s, {fps} fps{', looping' if c['loop'] else ''})")

    def c_walk(self, m: Model, a):
        import walk as WK
        name = a.get("name") or "Walk"
        if m.W is None or not m.bones:
            raise Refused("walk moves a skinned model: rig_auto and skin_auto first")
        import two_legs as TL
        if not m.rig.get("legs") and TL.fits(m):
            return self._walk_on_two(m, a, name)
        self._four_legs(m, name, "walk", "walk is for four-legged animals rigged by rig_auto, and for two-legged figures whose legs are the bones thigh_l, "
                        "shin_l and foot_l (and _r), each hung from the one before and both thighs from one body bone")
        bend = a.get("back_bend")
        if bend is not None and not 0 <= float(bend) <= WK.MOST_BEND:
            raise Refused(f"back_bend is from 0 to {WK.MOST_BEND:g} degrees")
        c, info = WK.on_model(m, name, bend)
        did, told = self._gait_kept(m, c, info)
        return (told, f"{did} {name}: {info['stride_m'] * 100:.0f} cm a stride, {c['speed_m_per_s']:.2f} m/s, "
                f"back bends {info['back_bend_degrees']:g} degrees" + "".join("; " + n for n in info["notes"]))

    def _four_legs(self, m: Model, name: str, gait: str, whose: str) -> None:
        """Refuses a gait on what is not a whole four-legged rig, in the gait's own name."""
        import walk as WK
        if set(m.rig.get("legs") or {}) != {"front_l", "front_r", "back_l", "back_r"}:
            raise Refused(whose)
        lost = sorted(set(WK.NEEDS) - set(m.bone_names()))
        if lost:
            raise Refused(f"{gait} needs the bones rig_auto makes; missing: {', '.join(lost)}")
        if WK.unfit(m):
            raise Refused(WK.unfit(m).replace("walk needs", f"{gait} needs"))
        if not good_name(name):
            raise Refused(f"{name!r} is not a clip name: use letters, digits, _ and -")

    def _gait_kept(self, m: Model, c: dict, info: dict) -> tuple[str, dict]:
        """Puts a gait's clip in the model, in the place of one of its name: (made or remade, the command's answer)."""
        did = "remade" if c["name"] in m.clip_names() else "made"
        m.clips = [x for x in m.clips if x["name"] != c["name"]] + [c]
        real, high = m.meta.get("height_m"), float(np.ptp(m.P[np.unique(m.F), 1]))
        grown = lambda v: round(v * real / high, 4) if real else None
        return did, {"clip": {k: c[k] for k in ("name", "seconds", "fps", "loop", "locomotion", "speed_m_per_s", *CL.SAYS) if k in c},
                     "speed_at_real_height_m_per_s": grown(c["speed_m_per_s"]),
                     **{f"{k}_at_real_height_m_per_s": grown(c[f"{k}_m_per_s"]) for k in ("change_up", "change_down") if f"{k}_m_per_s" in c},
                     **info, "clips": m.clip_names()}

    def c_trot(self, m: Model, a):
        import trot as TR
        import two_legs as TL
        name = a.get("name") or "Trot"
        if not m.rig.get("legs") and TL.fits(m):
            raise Refused("a trot is a gait of four legs, a front foot and the hind foot across from it coming down together: a figure on two legs has none. "
                          "Use walk, or make a run of your own with clip and keys")
        if m.W is None or not m.bones:
            raise Refused("trot moves a skinned model: rig_auto and skin_auto first")
        self._four_legs(m, name, "trot", "trot is for four-legged animals rigged by rig_auto")
        c, info = TR.on_model(m, name)
        did, told = self._gait_kept(m, c, info)
        life = told["speed_at_real_height_m_per_s"]
        return (told, f"{did} {name}: {info['stride_m'] * 100:.0f} cm a stride, {c['speed_m_per_s']:.2f} m/s in the file's metres"
                + (f", {life:.2f} m/s at its real height of {info['real_height_m']:g} m" if life else "") + "".join("; " + n for n in info["notes"]))

    def c_make_move(self, m: Model, a):
        import moves as MV
        import two_legs as TL
        import walk as WK
        move = str(a["move"]).lower()
        every = [n.lower() for n in dict.fromkeys(sum(MV.MOVES.values(), ()) + MV.OWN)]
        if move not in every:
            raise Refused(f"no move {a['move']!r}", every)
        name = a.get("name") or move.capitalize()
        if not m.rig.get("legs") and TL.fits(m):
            raise Refused(f"the ready-made moves are for four legs: make a {move} for a figure on two with clip and keys")
        if m.W is None or not m.bones:
            raise Refused("make_move moves a skinned model: rig_auto and skin_auto first")
        self._four_legs(m, name, "make_move", "make_move is for four-legged animals rigged by rig_auto")
        mine = [n.lower() for n in MV.offered(WK._measured(m)[3])]
        if move not in mine:
            raise Refused(f"no {move} for an animal with {'paws' if 'lunge' in mine else 'hooves'}: it has {' and '.join(n for n in mine if n in ('lunge', 'headbutt', 'kick'))}", mine)
        c, info = MV.on_model(m, move.capitalize(), name)
        info["moves"] = mine
        did, told = self._gait_kept(m, c, info)
        life = told["speed_at_real_height_m_per_s"]
        return (told, f"{did} {name}: {c['seconds']:.2f} s, {'loops' if c['loop'] else 'plays once'}"
                + (f", {c['speed_m_per_s']:.2f} m/s in the file's metres" + (f", {life:.2f} m/s at its real height of {info['real_height_m']:g} m" if life else "")
                   if c.get("locomotion") == "in_place" else ", standing") + "".join("; " + n for n in info["notes"]))

    def _meets(self, m: Model, c: dict) -> tuple | None:
        """How far a one-shot starts from the clip it plays out of (a jump from the gallop, the others from the idle): (which move that is, its clip
        or None, metres or None)."""
        if c.get("move") not in ("jump", "lunge", "headbutt", "kick", "flinch", "death"):
            return None
        want = "gallop" if c["move"] == "jump" else "idle"
        other = next((x for x in m.clips if x.get("move") == want and any(x["channels"].values())), None)
        if other is None:
            return want, None, None
        a, b = (CL.posed(m, x["name"], [0.0])[0] for x in (c, other))
        used = np.unique(m.F)
        return want, other["name"], float(np.linalg.norm(a[used] - b[used], axis=1).max())

    def _walk_on_two(self, m: Model, a, name: str):
        import two_legs as TL
        if not good_name(name):
            raise Refused(f"{name!r} is not a clip name: use letters, digits, _ and -")
        if a.get("back_bend") is not None:
            raise Refused("back_bend is for four-legged animals: leave it out")
        c, info = TL.walk(m, name)
        did, told = self._gait_kept(m, c, info)
        return (told, f"{did} {name} on two legs: {info['stride_m'] * 100:.0f} cm a stride, {c['speed_m_per_s']:.2f} m/s" + "".join("; " + x for x in info["notes"]))

    def c_keys(self, m: Model, a):
        c = CL.clip_of(m, a["clip"])
        bone, ch = a["bone"], a["channel"]
        if bone not in m.bone_names():
            raise Refused(f"no bone named {bone!r}", m.bone_names())
        if ch not in CL.CHANNELS:
            raise Refused(f"no channel {ch!r}", CL.CHANNELS)
        keys = []
        for k in a["keys"]:
            if not isinstance(k, list) or not 2 <= len(k) <= 3:
                raise Refused("each key is [time, value] or [time, value, ease]")
            t, v = float(k[0]), float(k[1])
            e = k[2] if len(k) > 2 else "linear"
            if e not in CL.EASES:
                raise Refused(f"no ease {e!r}", CL.EASES)
            if not -1e-9 <= t <= c["seconds"] + 1e-9:
                raise Refused(f"key time {t} s is outside the clip (0 to {c['seconds']:g} s)")
            if not np.isfinite(v):
                raise Refused("a key's value must be a number")
            keys.append([round(t, 6), v, e])
        times = [k[0] for k in keys]
        if len(set(times)) != len(times):
            raise Refused("two keys at the same time; give each time once")
        keys.sort(key=lambda k: k[0])
        c["channels"].setdefault(bone, {})[ch] = keys
        vals = CL.curve(keys, CL.frame_times(c))
        unit = "degrees" if ch.startswith("r") else "metres"
        return ({"clip": c["name"], "bone": bone, "channel": ch, "keys": keys, "unit": unit,
                 "range": [r4(vals.min()), r4(vals.max())]},
                f"keyed {bone} {ch} in {c['name']}: {len(keys)} keys")

    def r_frames(self, a):
        m = self.model()
        if m.W is None or not m.bones:
            raise Refused("frames poses a skinned model: skin_auto first")
        c = CL.clip_of(m, a["clip"])
        count = int(a.get("count") or 8)
        view = a.get("view") or "right"
        if view not in RA.VIEWS:
            raise Refused(f"no view named {view!r}", VIEWS)
        end = CL.frame_times(c)[-1]
        times = np.linspace(0, end, count, endpoint=not c["loop"] or count == 1)
        Xs = CL.posed(m, c["name"], times)
        used = np.unique(m.F)
        lo = np.minimum(np.array(m.meta["frame"]["min"]), Xs[:, used].min((0, 1)))
        hi = np.maximum(np.array(m.meta["frame"]["max"]), Xs[:, used].max((0, 1)))
        cam = RA.named(view, lo, hi, m.front())
        # zoomed on what moves (a bark moves the head, not the whole dog), unless most of the model moves, or it goes
        # somewhere: a walk or a trot is judged whole
        all_t = CL.posed(m, c["name"], CL.frame_times(c))[:, used]
        disp = np.linalg.norm(all_t - m.P[used][None], axis=2).max(0)
        moved = disp > max(0.005 * float((hi - lo).max()), 0.3 * float(disp.max()))
        zoom = moved.any() and moved.mean() < 0.6 and c.get("locomotion") != "in_place"
        if zoom:
            mv = all_t[:, moved].reshape(-1, 3)
            mlo, mhi = mv.min(0), mv.max(0)
            ctr, ext = (mlo + mhi) / 2, float((mhi - mlo).max())
            zcam = RA.named(view, mlo, mhi, m.front())
            cam.c = ctr
            cam.half = min(cam.half, max(zcam.half * 1.5, 0.12 * float((hi - lo).max())))
        tile = 320
        cols = min(count, 4)
        rows = (count + cols - 1) // cols
        sheet = Image.new("RGB", (cols * tile, rows * tile), (40, 40, 43))
        for k, (t, X) in enumerate(zip(times, Xs)):
            im = RA.picture(m, X, cam, tile, "paint", None, False, f"{c['name']} t={t:.2f}s" + ("  (zoomed on what moves)" if zoom and k == 0 else ""))
            sheet.paste(im, ((k % cols) * tile, (k // cols) * tile))
        return {"pictures": [self.pic(f"frames-{c['name']}", sheet)], "times": [r4(t) for t in times], "view": view,
                "zoomed": bool(zoom)}, False

    def r_check_motion(self, a):
        import check as CK
        m = self.model()
        if m.W is None or not m.bones:
            raise Refused("check_motion plays a skinned model: skin_auto first")
        c = CL.clip_of(m, a["clip"])
        if not any(c["channels"].values()):
            raise Refused(f"the clip {c['name']} has no keys yet", m.clip_names())
        tmp = self.dir / "tmp"
        tmp.mkdir(exist_ok=True)
        path = tmp / "check_motion.glb"
        path.write_bytes(pack.glb_bytes(m, [c["name"]]))
        rep = CK.check(path)
        cc = rep["clips"][c["name"]]
        H = rep["height_m"]
        rows = []

        def row(check, value, status, text):
            rows.append({"check": check, "value": value, "status": status, "text": text})

        bind = rep["rows"][0]
        row("bind", None, "ok" if bind["status"] == "ok" else "fail", bind["text"])
        if c["loop"]:
            row("loop", cc["seam_mm"], "ok" if cc["seam_mm"] < 0.1 else "fail",
                f"the loop's ends meet within {cc['seam_mm']:.3f} mm" if cc["seam_mm"] < 0.1 else
                f"the loop's last frame is {cc['seam_mm']:.1f} mm from its first: key the end as the start, or loop false")
            if "join" in cc:  # only a warning: a stop at the join can be meant (a hoof set down)
                row("loop_speed", len(cc["join"]), "warn" if cc["join"] else "ok", CK.join_words(cc["join"]))
        low = cc["lowest_cm"] / 100
        row("ground", round(low, 4), "ok" if low > -CK.UNDER * H else "fail",
            f"lowest point {low * 100:.2f} cm (ground at 0; {CK.UNDER * H * 100:.2f} cm under it is allowed)")
        import two_legs as TL
        if c.get("move") not in CK.DOWN_THERE and (m.rig.get("legs") or TL.fits(m)):
            body = cc["body_lowest_cm"] / 100
            row("body_off_ground", round(body, 4), "ok" if body > 0 else "fail", f"the body's lowest point (all but legs and tail) {body * 100:.2f} cm")
        for leg, f in cc["feet"].items():
            mm = (f["slide_cm_s_max"] or 0) * 10 / c["fps"]
            # a gait: paws lift, and those that are down keep still on the ground; a ready-made move: as that move does (check.MOVES)
            row(f"foot_{leg}", round(mm, 3), "ok" if CK.feet_kept(f, c.get("move"), c.get("locomotion") == "in_place") else "warn",
                f"{leg} down {f['contact_share']:.0%} of the clip, slides up to {mm:.2f} mm a frame" + (" before the body is down" if c.get("move") == "death" else ""))
        for tag, value, ok, text in CK.trot_rows(cc["trot"]) if "trot" in cc else []:
            row(tag, value, "ok" if ok else "warn", text)
        for tag, value, ok, text in CK.move_rows(cc["move"], cc["seam_mm"]) if "move" in cc else []:
            row(tag, value, "ok" if ok else "warn", text)
        met = self._meets(m, c)
        if met:
            want, other, gap = met
            row("starts_from", None if gap is None else round(gap / H, 4), "warn" if gap is not None and gap > 0.02 * H else "ok",
                f"the session has no {want} to hold its first moment against" if gap is None else
                f"starts {gap / H:.1%} of the animal's height from the first moment of {other}" + (f": make it again, so that {other} runs into it" if gap > 0.02 * H else ""))
        row("stretch", cc["stretch_max"], "ok" if cc["stretch_max"] < CK.STRETCH else "warn",
            f"edges stretch up to {cc['stretch_max']:.2f}x their rest length (at {cc['stretch_at']}), shrink to {cc['squash_min']:.2f}x")
        row("triangles", cc["ruined"], "warn" if cc["ruined"] else "ok", CK.ruined_words(cc))
        row("turned_over", cc["turned_over_max"], "ok" if cc["turned_over_max"] == 0 else "warn",
            f"{cc['turned_over_max']} triangles turned inside out at worst")
        # tearing: corners that are one spot at rest, apart in the clip
        t = m.topo()
        times = CL.frame_times(c)
        Xs = CL.posed(m, c["name"], times)
        co = t["corner_of"]
        first = np.zeros(len(t["V"]), int)
        first[co[::-1]] = np.arange(len(co))[::-1]
        tear = float(np.linalg.norm(Xs - Xs[:, first[co]], axis=2).max()) if len(co) else 0.0
        row("tear", round(tear / H, 5), "ok" if tear < 1e-4 else "fail",
            f"corners joined at rest stay together (largest gap {tear * 1000:.3f} mm, {tear / H:.2%} of height)" if tear < 1e-4 else
            f"the surface tears: corners joined at rest come {tear * 1000:.1f} mm apart ({tear / H:.2%} of height): weight a spot's corners alike")
        try:
            hits = SW.in_clip(m, c) if m.rig.get("stiff") else None
        except Refused:             # weights blended them again
            hits = None
            row("parts", None, "warn", "some corners hang on more than one bone, so a part that was stiff bends: undo the weights that did it")
        if hits is not None:
            bad = [h for h in hits if h["share"] is None or h["share"] > SW.SINK]
            say = lambda h: f"{h['parts'][0]} and {h['parts'][1]} {h['depth'] * 100:.1f} cm" + (f" ({h['share']:.0%} of the joint's width)" if h["share"] else "") + f" at {h['time']:.2f} s"
            row("parts", round(hits[0]["depth"], 4) if hits else 0.0, "warn" if bad else "ok",
                "no part goes into another" if not hits else ("parts go into each other: " if bad else "only the ends at a joint sink into each other, within its use: ")
                + "; ".join(say(h) for h in (bad or hits)[:4]) + (f"; and {len(bad or hits) - 4} more" if len(bad or hits) > 4 else ""))
        _, rot, _ = CL.sample(m, c)
        for j, b in enumerate(m.bones):
            if not any(k in c["channels"].get(b["name"], {}) for k in ("rx", "ry", "rz")):
                continue
            ang = float(np.degrees(CL.Q.angle(rot[:, j])).max())
            fore = b["name"].startswith("front_foot_")
            most = CK.TROT_WRIST if c.get("gait") == "trot" and fore else CK.MOVES.get(c.get("move"), {"folds": (100, 100)})["folds"][0 if fore else 1]
            row(f"range_{b['name']}", round(ang, 1), "ok" if ang <= most else ("warn" if ang <= 170 else "fail"),
                f"{b['name']} turns up to {ang:.1f} degrees from rest")
        fails = sum(r["status"] == "fail" for r in rows)
        warns = sum(r["status"] == "warn" for r in rows)
        return {"clip": c["name"], "rows": rows, "fails": fails, "warns": warns, "frames": len(times),
                "height_m": H}, False

    # ---- the loop ---------------------------------------------------------------------------------------------------
    def handle(self, req: dict) -> dict:
        self.id = int(req.get("id", 0))
        cmd = req.get("cmd")
        args = req.get("args") or {}
        try:
            if cmd == "quit":
                return {"id": self.id, "ok": True, "result": None}
            if cmd in ("open", "load", "save", "summary") or cmd in self.reading:
                fn = getattr(self, "r_" + cmd, None)
                result, _ = fn(args)
                return {"id": self.id, "ok": True, "changed": False, "result": result}
            if cmd in self.changing:
                m = self.model().clone()
                result, line = getattr(self, "c_" + cmd)(m, args)
                m.touched()
                self.keep(m)
                result = dict(result)
                result["summary"] = m.summary(line)
                return {"id": self.id, "ok": True, "changed": True, "result": result}
            raise Refused(f"no command {cmd!r} in the edit worker", self.commands)
        except Refused as e:
            return {"id": self.id, "ok": False, "error": e.error, "valid": e.valid}
        except Exception as e:  # noqa: BLE001
            traceback.print_exc(file=sys.stderr)
            msg = str(e).splitlines()[0] if str(e) else type(e).__name__
            return {"id": self.id, "ok": False, "error": f"{cmd} failed: {type(e).__name__}: {msg}", "valid": []}


def say(obj) -> None:
    PROTO.write(json.dumps(obj, separators=(",", ":"), default=_plain) + "\n")
    PROTO.flush()


def _plain(o):
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.floating):
        return float(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, Path):
        return str(o)
    raise TypeError(type(o).__name__)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--session", type=Path, required=True)
    ap.add_argument("--no-muscle", action="store_true", help="skin_auto leaves the muscle out: quick, for tests of other things")
    a = ap.parse_args(argv)
    w = Worker(a.session, muscle=not a.no_muscle)
    say({"hello": "pipeline-edit-worker", "protocol": PROTOCOL, "commands": w.commands})
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except ValueError:
            say({"id": 0, "ok": False, "error": "the request is not one JSON object on one line", "valid": []})
            continue
        ans = w.handle(req)
        say(ans)
        if req.get("cmd") == "quit":
            return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
