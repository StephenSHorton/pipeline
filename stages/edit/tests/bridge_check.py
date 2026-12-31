#!/usr/bin/env python3
"""Every edit command through the app's HTTP commands, on a scratch copy of the farm set (the plan's Slice 1, piece 9).

    bridge_check.py --url http://127.0.0.1:PORT --asset "<scratch set>/dog" [--from 2] [--replay] [--out FOLDER]

The bridge runs on scratch settings that know the scratch set (open_set it first, or list it in sets.json). Each command
is called as curl would call it (POST /api/<name> with a JSON body), once in a way that must work and, where it can go
wrong, once in a way that must be refused with the reasons; a refused change must leave the model as it was. The session
is closed at the end, so this part saves nothing. With --replay the bark replay (replay.py) runs after it and saves the
asset's next version. `show` is never called (it brings the app forward). No model, no window, no sound.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay  # noqa: E402

WORKER = ["look", "measure", "slice", "paint_at", "select", "selections", "cut", "rig_auto", "bone_add", "bone_set",
          "skin_auto", "weights", "clip", "keys", "walk", "trot", "make_move", "frames", "check_motion",
          # Slice 3: shape edits that keep the paint
          "transform", "smooth", "thicken", "extrude", "inset", "delete", "add", "subdivide", "weld", "symmetrize", "fill", "reduce",
          # Slice 4: new colours
          "paint", "recolour", "metal", "pick",
          # wear (D66)
          "weather",
          # stiff parts (D70)
          "stiff", "joint_sweep"]
SESSION = ["edit_open", "edit_list", "undo", "checkpoint", "rollback", "edit_close", "edit_save"]


class Check:
    def __init__(self, url: str):
        self.url, self.rows, self.failed = url, [], 0

    def get(self, path: str):
        with urllib.request.urlopen(f"{self.url}{path}", timeout=60) as r:
            return json.loads(r.read())

    def post(self, name: str, args: dict):
        req = urllib.request.Request(f"{self.url}/api/{name}", data=json.dumps(args).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"null")

    def must(self, ok: bool, what: str, said=None):
        print(f"{'ok  ' if ok else 'FAIL'} {what}" + ("" if ok or said is None else f": {json.dumps(said)[:400]}"),
              flush=True)
        self.rows.append({"ok": bool(ok), "what": what})
        self.failed += not ok

    def works(self, name: str, args: dict, what: str = ""):
        st, ans = self.post(name, args)
        self.must(st == 200, f"{name} {what}".strip(), ans)
        return ans if st == 200 else None

    def refused(self, name: str, args: dict, what: str, words: str | None = None):
        st, ans = self.post(name, args)
        err = (ans or {}).get("error", "") if isinstance(ans, dict) else ""
        self.must(st >= 400 and bool(err) and (words is None or words in err), f"{name} refused: {what} ({st}: {err[:120]})",
                  ans)
        return ans


def run(c: Check, asset: str, frm: int) -> None:
    index = c.get("/api")
    names = {x["name"] for x in index["commands"]}
    c.must(set(WORKER + SESSION) <= names, f"GET /api lists all {len(WORKER + SESSION)} edit commands",
           sorted(set(WORKER + SESSION) - names))
    for n in WORKER + SESSION:
        one = c.get(f"/api/{n}")
        c.must(one.get("name") == n and "args" in one and "example" in one, f"GET /api/{n} gives its arguments and an example")

    # opening: refused on a version that is not there and outside the sets the app knows
    c.refused("edit_open", {"asset": asset, "from": 99}, "no such version")
    c.refused("edit_open", {"asset": "/nowhere/dog", "from": frm}, "an asset in no known set")
    c.refused("edit_open", {"asset": asset, "from": frm, "colour": "red"}, "an unknown argument")
    op = c.works("edit_open", {"asset": asset, "from": frm, "by": "bridge check"}, f"from Version {frm}")
    if not op:
        return
    s = op["session"]
    tris0 = op["summary"]["triangles"]
    c.must(op["summary"]["open_edges"] == 0 and len(op["summary"]["maps"]) == 4,
           f"the summary: {tris0} triangles, 0 open edges, the four maps", op["summary"])
    listed = c.works("edit_list", {})
    c.must(any(x["session"] == s and x["by"] == "bridge check" for x in listed or []), "edit_list has the session")

    def tris():
        return next(x for x in c.works("edit_list", {}) if x["session"] == s)["summary"]["triangles"]

    # eyes
    look = c.works("look", {"session": s, "views": ["front", "right"], "ticks": True}, "front and right with ticks")
    c.must(bool(look) and len(look["pictures"]) == 2 and all(p["rel"].startswith(f"edits/{s}/") for p in look["pictures"]),
           "look answers two pictures inside the session", look)
    if look:
        st = urllib.request.urlopen(f"{c.url}{look['pictures'][0]['url']}", timeout=30)
        c.must(st.status == 200 and st.headers.get_content_type() == "image/png", "its picture is served by GET /api/file")
    c.refused("look", {"session": s, "views": ["under"]}, "an unknown view")
    after = next(x for x in c.works("edit_list", {}) if x["session"] == s)
    c.must(after.get("picture") == look["pictures"][0]["rel"] if look else False,
           "edit_list's picture is the newest look's first view", after.get("picture"))
    m = c.works("measure", {"session": s, "what": "height"}, "height")
    c.must(bool(m), "measure answers", m)
    c.works("measure", {"session": s, "what": "distance", "a": [0, 0, 0], "b": [0, 1, 0]}, "distance")
    c.refused("measure", {"session": s, "what": "weight"}, "a value outside its list", "weight")
    c.works("slice", {"session": s, "axis": "y", "bins": 12, "within": replay.MUZZLE})
    c.works("paint_at", {"session": s, "box": {"min": [-0.07, 0.47, 0.40], "max": [0.07, 0.52, 0.47]}})

    # new colours (D49) and selecting by a picture (D50); both paints then taken back
    hit = None
    for x, y in ((256, 256), (256, 200), (220, 256), (300, 256), (256, 300)):
        pk = c.works("pick", {"session": s, "view": "right", "at": [x, y]}, f"pick [{x}, {y}] on right")
        if pk and pk.get("triangle") is not None:
            hit = (x, y, pk)
            break
    c.must(hit is not None and {"point", "normal", "colour", "selections"} <= set(hit[2]),
           "pick answers the triangle, point, normal and colour under a pixel", hit and hit[2])
    c.must((c.works("pick", {"session": s, "view": "right", "at": [1, 1]}) or {}).get("triangle", 0) is None,
           "pick over the background answers no triangle")
    c.refused("pick", {"session": s, "view": "under", "at": [1, 1]}, "an unknown view")
    c.refused("pick", {"session": s, "view": "right", "at": [900, 1]}, "a pixel outside the picture", "outside")
    if hit:
        x, y, _ = hit
        lk = c.works("select", {"session": s, "name": "patch", "where": {"linked": {"from": {"pick": {"view": "right", "at": [x, y]}}, "within": 40}}},
                     "patch: linked from a pick")
        c.must(bool(lk) and lk["triangles"] >= 1 and len(lk["pictures"]) == 2, "linked from a pick, with the view it was picked on", lk)
        la = c.works("select", {"session": s, "name": "boxed", "where": {"lasso": {"view": "right", "points": [[x - 20, y - 20], [x + 20, y - 20], [x + 20, y + 20], [x - 20, y + 20]]}}},
                     "boxed: a lasso on right")
        c.must(bool(la) and la["triangles"] >= 1, "a lasso round the picked pixel holds triangles", la)
        c.refused("select", {"session": s, "name": "x", "where": {"lasso": {"view": "right", "points": [[0, 0], [3, 0], [3, 3]]}}},
                  "a lasso holding nothing seen", "through")
        c.refused("select", {"session": s, "name": "x", "where": {"lasso": {"view": "right", "points": [[0, 0], [3, 0]]}}},
                  "a lasso of two points (the schema)")
        # a large triangle on the border of its island may find no room in the texture (refused, nothing changed):
        # try picked triangles across the head until one is painted
        pa, full = None, 0
        for k, (x2, y2) in enumerate(((x, y), (256, 150), (256, 120), (240, 140), (270, 140), (256, 180), (230, 170))):
            c.post("select", {"session": s, "name": f"dab{k}", "where": {"pick": {"view": "front", "at": [x2, y2]}}})
            st, ans = c.post("paint", {"session": s, "select": f"dab{k}" if k else "patch", "colour": [180, 20, 40]})
            if st == 200:
                pa = ans
                break
            full += "no room in the texture" in json.dumps(ans)
            c.must("no room in the texture" in json.dumps(ans) or "no selection named" in json.dumps(ans),
                   "a paint that does not fit is refused in words", ans)
        c.must(bool(pa) and pa["colour"] == [180, 20, 40] and pa["summary"]["changed"].startswith("painted "),
               f"paint answers the colour painted and a line (after {full} refused for room)", pa)
        rc = c.works("recolour", {"session": s, "select": "boxed", "colour": [40, 40, 120], "strength": 0.5}, "boxed halfway to blue")
        c.must(bool(rc) and "lightness_corr" in rc["detail_kept"], "recolour says how much detail it kept", rc)
        mt = c.works("metal", {"session": s, "select": "boxed", "roughness": 0.3}, "boxed as metal")
        c.must(bool(mt) and mt["metal_parts"] == ["boxed"], "metal names the parts declared metal", mt)
        c.works("undo", {"session": s})
        c.refused("recolour", {"session": s, "select": "boxed", "colour": [1, 2, 3], "strength": 0}, "strength 0", "nothing to do")
        c.refused("paint", {"session": s, "select": "nope", "colour": [1, 2, 3]}, "an unknown selection")
        c.refused("paint", {"session": s, "select": "patch", "colour": [1, 2, 300]}, "a colour over 255 (the schema)")
        painted = pa["summary"]["changed"].split()[1] if pa else "patch"
        c.works("undo", {"session": s})
        c.works("undo", {"session": s})
        back = c.works("paint_at", {"session": s, "select": painted})
        c.must(bool(back) and back["colour"] != [180, 20, 40], "undo takes both paints back", back)

    # a part joined to the model by the sculta fork (add with join, D45), before any cut; then taken back
    hat = {"session": s, "shape": "cyl", "name": "hat", "at": [-0.008, 0.663, 0.351], "size": [0.12, 0.012, 0.11],
           "paint": [20, 20, 20], "segments": 12, "join": True}
    st, jo = c.post("add", hat)
    sculta = not (st >= 400 and "bin/build-sculta" in json.dumps(jo))
    if not sculta:      # no sculta fork built for this bridge: the refusal says how, and nothing changed
        print("skip add with join: no sculta fork built (bin/build-sculta, or the sculta binary in Settings)", flush=True)
        c.rows.append({"ok": True, "what": "add with join skipped: no sculta fork built", "skipped": True})
        c.must(tris() == tris0, "the refused join changed nothing")
    else:
        c.must(st == 200 and jo.get("joined") and jo["summary"]["pieces"] == 1 and jo["summary"]["open_edges"] == 0,
               "add a hat joined to the head: one surface with the dog", jo)
        c.works("undo", {"session": s})
        c.must(tris() == tris0, "undo takes the joined hat back")

    # select, cut, undo, checkpoint and rollback
    c.works("select", {"session": s, "name": "lower_jaw", "where": replay.JAW}, "lower_jaw")
    c.works("select", {"session": s, "name": "upper_lip", "where": replay.UPPER}, "upper_lip")
    c.refused("select", {"session": s, "name": "x", "where": {"sphere": 1}}, "a where form it does not know")
    sel = c.works("selections", {"session": s})
    c.must(bool(sel) and {"lower_jaw", "upper_lip"} <= set(json.dumps(sel).replace('"', " ").split()),
           "selections names both", sel)
    c.refused("cut", {"session": s, "between": ["lower_jaw", "nose"], "cap": {"paint": "darkest"}}, "an unknown selection")
    c.must(tris() == tris0, "the refused cut left the model as it was")
    c.works("checkpoint", {"session": s, "tag": "before-cut"})
    cut = c.works("cut", {"session": s, "between": ["lower_jaw", "upper_lip"], "cap": {"paint": "darkest", "inside": True}})
    c.must(bool(cut) and cut["open_edges"] == 0 and cut["pieces"] == 1, "the cut leaves 0 open edges, one piece", cut)
    t1 = tris()
    c.must(t1 > tris0, f"the cut added triangles ({tris0} to {t1})")
    c.works("undo", {"session": s})
    c.must(tris() == tris0, "undo takes the cut back")
    c.works("cut", {"session": s, "between": ["lower_jaw", "upper_lip"], "cap": {"paint": "darkest", "inside": True}},
            "again")
    c.refused("rollback", {"session": s, "tag": "nowhere"}, "an unknown checkpoint", None)
    c.works("rollback", {"session": s, "tag": "before-cut"})
    c.must(tris() == tris0, "rollback goes back to before the cut")
    c.works("cut", {"session": s, "between": ["lower_jaw", "upper_lip"], "cap": {"paint": "darkest", "inside": True}},
            "for the rig")

    # shape edits (Slice 3): give the cut jaw depth, add a part, and the refusals
    jaw_skin = {"and": [{"selection": "lower_jaw"}, {"not": {"selection": "lower_jaw_cap"}}]}
    c.works("select", {"session": s, "name": "jaw_skin", "where": jaw_skin}, "jaw_skin (the jaw without its tongue cap)")
    t2 = tris()
    c.refused("thicken", {"session": s, "select": "jaw_skin", "depth": 0}, "a depth of 0 (the schema)", "more than 0")
    c.refused("thicken", {"session": s, "select": "jaw_skin", "depth": 0.02, "side": "in"}, "in on a closed part", "dent")
    th = c.works("thicken", {"session": s, "select": "jaw_skin", "depth": 0.02, "direction": [0, -1, 0]}, "2 cm down")
    c.must(bool(th) and th["summary"]["open_edges"] == 0 and th["walls"] > 0 and th["summary"]["triangles_from"] == tris0,
           "thicken closes its rim; the summary keeps the count it opened with", th and th["summary"])
    c.refused("add", {"session": s, "shape": "cyl", "at": [0, 0.6, 0.3], "size": 0.1, "paint": [0, 255, 0]},
              "a colour the texture does not have", "no texel near")
    c.refused("add", {"session": s, "shape": "pyramid", "at": [0, 0.6, 0.3], "size": 0.1}, "an unknown shape")
    if sculta:
        c.refused("add", hat, "a join after the cut (its hinge edge has four triangles)", "before the cut")
    ad = c.works("add", {"session": s, "shape": "cyl", "name": "collar", "at": [0, 0.42, 0.3], "size": [0.16, 0.03, 0.16]},
                 "a collar")
    c.must(bool(ad) and ad["name"] == "collar" and ad["summary"]["pieces"] == 2, "the part is its own piece", ad)
    c.works("undo", {"session": s})
    c.refused("reduce", {"session": s, "to": 100000}, "a count above the model's", "smaller count")
    c.refused("fill", {"session": s, "hole": 0}, "no holes", "no holes")
    c.must(tris() == t2 + (th["triangles_added"] if th else 0), "undo took the collar back; the refusals changed nothing")

    # rig, skin and weights
    c.refused("bone_set", {"session": s, "name": "jaw", "head": replay.HINGE, "tail": replay.CHIN}, "no rig yet")
    rig = c.works("rig_auto", {"session": s})
    c.must(bool(rig), "rig_auto fits the dog", rig)
    c.refused("bone_add", {"session": s, "name": "jaw", "parent": "head", "head": replay.HINGE, "tail": replay.CHIN},
              "a bone already there (rig_auto made jaw)")
    c.works("bone_add", {"session": s, "name": "tongue", "parent": "jaw", "head": [0, 0.5, 0.42], "tail": [0, 0.5, 0.46]},
            "a new bone")
    c.works("bone_set", {"session": s, "name": "jaw", "head": replay.HINGE, "tail": replay.CHIN})
    c.works("skin_auto", {"session": s})
    c.refused("weights", {"session": s, "bone": "tail_99", "select": "lower_jaw", "value": 1}, "an unknown bone")
    c.works("weights", {"session": s, "bone": "jaw", "select": "lower_jaw", "value": 1, "blend": 0.01})

    # a clip, keys, frames and the motion check
    c.works("clip", {"session": s, "name": "Bark", "seconds": 1.6, "fps": 30, "loop": True})
    jaw, _, _ = replay.bark_keys()
    c.refused("keys", {"session": s, "clip": "Bark", "bone": "jaw", "channel": "rx", "keys": [[0, 0], [0.4, 20, "wobble"]]},
              "an unknown ease")
    c.works("keys", {"session": s, "clip": "Bark", "bone": "jaw", "channel": "rx", "keys": jaw})
    fr = c.works("frames", {"session": s, "clip": "Bark", "count": 4, "view": "right"})
    c.must(bool(fr) and len(fr.get("pictures", [])) >= 1, "frames gives a sheet", fr)
    wk = c.works("walk", {"session": s})
    c.must(bool(wk) and wk["clip"]["speed_m_per_s"] > 0 and wk["clip"]["loop"] and wk["notes"] == [], "walk makes a looping clip with its speed", wk)
    c.refused("walk", {"session": s, "back_bend": 40}, "a back bend past 15 degrees")
    tr = c.works("trot", {"session": s})
    c.must(bool(tr) and tr["clip"]["name"] == "Trot" and tr["clip"]["speed_m_per_s"] > 1.5 * wk["clip"]["speed_m_per_s"] and tr["notes"] == []
           and tr["clips"] == ["Bark", "Walk", "Trot"], "trot makes a second, faster clip beside the walk", tr)
    c.refused("trot", {"session": s, "back_bend": 5}, "an argument only the walk has")
    rows = {r["check"]: r for r in (c.works("check_motion", {"session": s, "clip": "Trot"}) or {"rows": []})["rows"]}
    c.must(all(rows.get(k, {}).get("status") == "ok" for k in ("in_air", "pairs", "landing", "loop", "loop_speed", "ground", "foot_front_l", "foot_back_r")),
           "check_motion finds a trot in it", rows)
    c.refused("make_move", {"session": s, "move": "moonwalk"}, "a move it does not know (the schema)", "no such value")
    c.refused("make_move", {"session": s, "move": "kick"}, "a kick for an animal with paws", "paws")
    gl = c.works("make_move", {"session": s, "move": "gallop"})
    c.must(bool(gl) and gl["clips"] == ["Bark", "Walk", "Trot", "Gallop"] and gl["clip"]["speed_m_per_s"] > tr["clip"]["speed_m_per_s"] > tr["clip"]["change_up_m_per_s"]
           > gl["clip"]["change_down_m_per_s"] > wk["clip"]["change_up_m_per_s"], "the gallop is the fastest, and a dog changes to it before its trot's own speed", gl)
    c.works("make_move", {"session": s, "move": "jump"})
    rows = {r["check"]: r for r in (c.works("check_motion", {"session": s, "clip": "Jump"}) or {"rows": []})["rows"]}
    c.must("loop" not in rows and all(rows.get(k, {}).get("status") == "ok" for k in ("in_air", "ends", "starts_from", "ground")), "check_motion lets a jump leave the ground", rows)
    c.works("undo", {"session": s})
    c.must((c.works("make_move", {"session": s, "move": "idle"}) or {}).get("clips") == ["Bark", "Walk", "Trot", "Gallop", "Idle"], "undo took the jump back")
    cm = c.works("check_motion", {"session": s, "clip": "Bark"})
    c.must(bool(cm) and "rows" in json.dumps(cm), "check_motion gives its rows", cm)

    # Stop: the session closes without saving and leaves nothing
    before = c.works("list_versions", {"asset": asset})
    c.works("edit_close", {"session": s})
    c.must(not (Path(asset) / "edits" / s).exists(), "edit_close removed the session's folder")
    c.must(all(x["session"] != s for x in c.works("edit_list", {})), "edit_list no longer has it")
    c.must(len(c.works("list_versions", {"asset": asset})) == len(before), "closing saved no version")
    c.refused("look", {"session": s, "views": ["front"]}, "a closed session")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--url", required=True)
    ap.add_argument("--asset", required=True)
    ap.add_argument("--from", dest="frm", type=int, default=2)
    ap.add_argument("--replay", action="store_true", help="then run the bark replay, which saves the next version")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    c = Check(a.url)
    run(c, a.asset, a.frm)
    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "bridge_check.json").write_text(json.dumps(c.rows, indent=1) + "\n")
    print(f"{len(c.rows) - c.failed} ok, {c.failed} failed", flush=True)
    if c.failed:
        return 1
    if a.replay:
        return replay.main(["--url", a.url, "--asset", a.asset, "--from", str(a.frm)]
                           + (["--out", str(a.out)] if a.out else []))
    return 0


if __name__ == "__main__":
    sys.exit(main())
