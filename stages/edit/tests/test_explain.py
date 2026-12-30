"""The rules explain.py shares with the viewer (docs/decisions.md D79), held to explain_rules.json as explain.test.ts is."""
import io
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import explain as E  # noqa: E402
import explain_measure as M  # noqa: E402
import explain_play as X  # noqa: E402
import muscle_geom as G  # noqa: E402
from glb import GLB  # noqa: E402

RULES = json.loads((HERE / "explain_rules.json").read_text())


def test_the_skins_triangles_are_numbered_as_the_viewer_numbers_them():
    assert [n for _, _, n in E.skin_primitives(RULES["gltf"])] == RULES["skin"]
    # where every mesh says a region, all of them are what is looked at
    J = json.loads(json.dumps(RULES["gltf"]))
    for m in J["meshes"]:
        m["extras"] = {"region": "x"}
    assert [n for _, _, n in E.skin_primitives(J)] == [2, 1, 3, 1, 4, 4]


def test_a_heat_file_is_the_one_the_viewer_reads():
    h = RULES["heat"]
    data = E.heat_bytes({k: np.array(v, float) for k, v in h["values"].items()})
    assert data.hex() == h["hex"]
    triangles, moments, planes = E.read_heat(data)
    assert (triangles, moments, list(planes)) == (2, 2, ["stretch", "moved"])
    assert planes["stretch"][2].tolist() == [1, 214]        # the worst: squashed, and pulled long


def test_what_changed_goes_with_the_now():
    c = RULES["change"]
    before, now = ({k: np.array(v, float) for k, v in c[s].items()} for s in ("before", "after"))
    data = E.heat_bytes(now, before)
    assert data.hex() == c["hex"]
    assert list(E.read_heat(data)[2]) == ["stretch", "moved"]
    planes = E.read_heat(data, True)[2]
    # under where the map starts to show nothing changed; past its end it still does; the last row is of the worsts
    assert list(planes) == ["stretch"] and planes["stretch"].tolist() == [[128, 255], [1, 61], [1, 255]]


def test_a_spot_paints_the_skin_that_hangs_together():
    r = RULES["reach"]
    p = object.__new__(X.Play)
    P = np.array(r["corners"], float).reshape(-1, 3)
    p.V, p.F = P, np.arange(len(P)).reshape(-1, 3)
    for s in r["spots"]:
        assert p.reach(s["at"], s["r"]).tolist() == s["tris"], s["at"]


def test_strengths_and_rows():
    for kind, byte, want in RULES["strengths"]:
        assert abs(float(E.strength(kind, byte)) - want) < 0.02, (kind, byte)
    for byte, want in RULES["change"]["strengths"]:
        assert abs(float(E.change_strength(byte)) - want) < 0.02, byte
    for at, moments, want in RULES["rows"]:
        assert E.row_of(at, moments) == want
    assert E.row_of(0.2, 60, worst=True) == 60


def test_a_job_that_is_none_is_refused():
    for args, given in ([], "{}"), (["measure"], "[]"), (["measure"], "x"), (["paint"], "{}"):
        r = subprocess.run([sys.executable, "-B", str(HERE.parent / "explain.py"), *args], input=given, capture_output=True, text=True)
        assert (r.returncode, r.stdout) == (2, ""), args


# ---- made-up models: a closed tube on two bones, and what else a file may hold ----

class File:
    """A GLB put together by hand."""

    def __init__(self):
        self.blob = b""
        self.J = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": []}], "nodes": [], "meshes": [], "accessors": [], "bufferViews": [],
                  "buffers": [{"byteLength": 0}], "skins": [], "animations": []}

    def numbers(self, x, kind=None, **more) -> int:
        x = np.asarray(x)
        x = x.astype(kind or ("<f4" if x.dtype.kind == "f" else "<u4"))
        flat = x if x.ndim > 1 else x[:, None]
        code = {"<f4": 5126, "<u4": 5125, "<u2": 5123, "|u1": 5121}[x.dtype.str]
        self.J["bufferViews"].append({"buffer": 0, "byteOffset": len(self.blob), "byteLength": x.nbytes})
        self.J["accessors"].append({"bufferView": len(self.J["bufferViews"]) - 1, "componentType": code, "count": len(flat),
                                    "type": {1: "SCALAR", 2: "VEC2", 3: "VEC3", 4: "VEC4", 16: "MAT4"}[flat.shape[1]], **more})
        self.blob += x.tobytes() + b"\0" * (-x.nbytes % 4)
        return len(self.J["accessors"]) - 1

    def mesh(self, P, F=None, uv=None, held=None, extras=None) -> int:
        a = {"POSITION": self.numbers(np.asarray(P, float))}
        if uv is not None:
            a["TEXCOORD_0"] = self.numbers(np.asarray(uv, float))
        if held is not None:
            a["JOINTS_0"], a["WEIGHTS_0"] = self.numbers(held[0], "<u2"), self.numbers(held[1])
        p = {"attributes": a, **({} if F is None else {"indices": self.numbers(np.asarray(F).ravel())})}
        self.J["meshes"].append({"primitives": [p], **({"extras": extras} if extras else {})})
        return len(self.J["meshes"]) - 1

    def node(self, parent=None, **n) -> int:
        self.J["nodes"].append(n)
        i = len(self.J["nodes"]) - 1
        (self.J["scenes"][0]["nodes"] if parent is None else self.J["nodes"][parent].setdefault("children", [])).append(i)
        return i

    def clip(self, name, tracks, extras=None) -> None:
        """tracks: (node, path, times, values[, how])."""
        s = [{"input": self.numbers(np.asarray(t, float)), "output": self.numbers(np.asarray(v, float)), "interpolation": (*how, "LINEAR")[0]} for _, _, t, v, *how in tracks]
        self.J["animations"].append({"name": name, "samplers": s, **({"extras": extras} if extras else {}),
                                     "channels": [{"sampler": i, "target": {"node": t[0], "path": t[1]}} for i, t in enumerate(tracks)]})

    def save(self, path: Path) -> str:
        J = {k: v for k, v in self.J.items() if v != []}
        path.write_bytes(GLB.from_json(J, self.blob).to_bytes())
        return str(path)


def tube(rings=13, sides=10, r=0.12, high=1.0):
    """(places, triangles) of a closed tube standing on the ground."""
    a = np.arange(sides) * 2 * np.pi / sides
    P = [[r * np.sin(x), high * y / (rings - 1), r * np.cos(x)] for y in range(rings) for x in a] + [[0, 0, 0], [0, high, 0]]
    F = []
    for y in range(rings - 1):
        for i in range(sides):
            b, c = y * sides + i, y * sides + (i + 1) % sides
            F += [[b, c, c + sides], [b, c + sides, b + sides]]
    n = rings * sides
    F += [[n, (i + 1) % sides, i] for i in range(sides)] + [[n + 1, n - sides + i, n - sides + (i + 1) % sides] for i in range(sides)]
    return np.array(P), np.array(F)


def turn(degrees, axis=0):
    q = np.zeros((len(np.atleast_1d(degrees)), 4))
    a = np.radians(np.atleast_1d(degrees)) / 2
    q[:, axis], q[:, 3] = np.sin(a), np.cos(a)
    return q


def arm(path, tracks, soft=0.15, shared=True, names=("front_upper_l", "front_lower_l"), wide=0.12, more=None, **tubes) -> str:
    """The tube held by two bones, the upper one from the ground and the other from half way. tracks(lower, upper) -> clip tracks."""
    f = File()
    P, F = tube(r=wide, **tubes)
    w = np.clip((P[:, 1] - 0.5) / soft + 0.5, 0, 1)
    held = np.tile([0, 1, 0, 0], (len(P), 1)), np.c_[1 - w, w, w * 0, w * 0]
    uv = P[:, [0, 1]]
    if not shared:
        k = F.ravel()
        P, uv, held, F = P[k], uv[k], (held[0][k], held[1][k]), None
    root = f.node(name="root")
    a = f.node(root, name=names[0])
    b = f.node(a, name=names[1], translation=[0, 0.5, 0])
    ibm = np.tile(np.eye(4), (2, 1, 1))
    ibm[1, 3, 1] = -0.5             # columns first, as the file has it
    f.J["skins"].append({"joints": [a, b], "inverseBindMatrices": f.numbers(ibm.reshape(2, 16))})
    f.node(name="skin", mesh=f.mesh(P, F, uv, held), skin=0)
    for name, t in (tracks(a, b) if tracks else {}).items():
        f.clip(name, t)
    if more:
        more(f)
    return f.save(path)


def bend(most, n=61, seconds=1.0):
    t = np.linspace(0, seconds, n)
    return lambda a, b: {"Walk": [(b, "rotation", t, turn(most * np.sin(np.pi * t / seconds) ** 2))]}


def ask(use, job) -> list[dict]:
    """What explain.py says to a job, without starting it anew each time."""
    said, given, out = io.StringIO(), sys.stdin, sys.stdout
    try:
        sys.stdin, sys.stdout = io.StringIO(json.dumps(job)), said
        assert E.main([use]) == 0
    finally:
        sys.stdin, sys.stdout = given, out
    return [json.loads(x, parse_constant=lambda c: pytest.fail(f"{c} in an answer")) for x in said.getvalue().splitlines()]


def measured(out: Path, now, before=None, clips=("Walk",)) -> dict:
    said = ask("measure", {"out": str(out), "items": [{"item": 1, "before": before, "now": now, "clips": list(clips)}]})
    doc = json.loads((out / "1-measure.json").read_text(), parse_constant=lambda c: pytest.fail(c))
    assert said[-1]["state"] == doc["state"] != "measuring"
    for c in doc["clips"]:
        for s in filter(None, (c["before"], c["now"])):
            if s["heat"]:
                t, m, planes = E.read_heat((out / s["heat"]).read_bytes())
                assert (t, m, set(planes)) == (s["triangles"], c["moments"], set(s["kinds"]))
            assert all(len(k["curve"]) == c["moments"] for k in s["kinds"].values())
    return doc


@pytest.fixture(scope="module")
def pair(tmp_path_factory):
    """(folder, before, now, what was measured): an arm that bends a lot, and one that bends less."""
    d = tmp_path_factory.mktemp("pair")
    before, now = arm(d / "before.glb", bend(100)), arm(d / "now.glb", bend(40))
    return d, before, now, measured(d, now, before)


# ---- measuring ----

def test_a_file_plays_as_the_checker_plays_it(tmp_path):
    import check
    p = X.Play(arm(tmp_path / "a.glb", bend(70)))
    old = check.Player(tmp_path / "a.glb")
    t, over = old.frames(old.g.J["animations"][0])
    assert np.abs(p.places("Walk", t)[:, p.spot_of] - np.stack([old.skin(old.world(o)) for o in over])).max() < 1e-6
    assert np.abs(p.V[p.spot_of] - old.P).max() < 1e-6


def test_stretch_is_the_skins_own_and_is_worst_at_the_bend(pair):
    d, before, now, doc = pair
    c = doc["clips"][0]
    assert (doc["state"], doc["moved_by"], doc["per"], c["moments"], c["now"]["seconds"]) == ("ready", "point", "height", 60, 1.0)
    old, new = c["before"]["kinds"]["stretch"], c["now"]["kinds"]["stretch"]
    assert old["mean"] > new["mean"] > 0 and abs(old["peak_at"] - 0.5) < 0.2
    p = X.Play(before)
    s = G.stretches(p.V, p.F, p.places("Walk", np.arange(60) / 60))
    far = np.maximum(np.abs(np.log(s[..., 0])), np.abs(np.log(s[..., 1])))
    assert abs(np.exp(far.max()) - max(old["most"], 1 / old["most"])) < 0.02
    assert np.allclose(old["curve"], 100 * ((far >= np.log(1.25)) @ p.area) / p.area.sum(), atol=0.02)
    w = old["worst"][0]
    assert abs(w["spot"]["at"][1] - 0.5) < 0.12 and abs(w["at"] - 0.5) < 0.05 and "left" in w["place"]
    assert doc["clips"][0]["before"]["kinds"]["moved"]["most"] > 20


def test_worst_places_are_apart_and_large_enough_to_see(pair):
    size = pair[3]["size"]
    for side in ("before", "now"):
        for kind, k in pair[3]["clips"][0][side]["kinds"].items():
            w = k["worst"]
            assert len(w) <= 5
            f = [float(E.far(kind, x["value"])) for x in w]
            assert f == sorted(f, reverse=True) and all(x >= E.far(kind, E.KIND[kind]["start"]) - 1e-3 for x in f)
            for i, a in enumerate(w):
                assert 0.0299 <= a["spot"]["r"] / size <= 0.2001
                for b in w[:i]:
                    apart = np.linalg.norm(np.subtract(a["spot"]["at"], b["spot"]["at"]))
                    assert apart >= max(a["spot"]["r"], b["spot"]["r"]) - 1e-3, (kind, a, b)


def test_a_sliver_is_never_the_place_pointed_at(tmp_path):
    def sliver(f):
        P = np.array([[0.2, 0.8, 0], [0.2, 0.8004, 0], [0.2, 0.8, 0.1]])
        held = np.array([[0, 1, 0, 0]] * 3), np.array([[1.0, 0, 0, 0], [0, 1.0, 0, 0], [1.0, 0, 0, 0]])
        f.node(mesh=f.mesh(P, None, P[:, :2], held), skin=0)
    doc = measured(tmp_path, arm(tmp_path / "a.glb", bend(40), more=sliver))
    k = doc["clips"][0]["now"]["kinds"]["stretch"]
    assert k["most"] < 5 and all(w["spot"]["at"][0] < 0.15 for w in k["worst"])


def test_a_jolt_of_one_key_is_found_at_its_moment(tmp_path):
    t = np.arange(61) / 60
    y = np.zeros((61, 3)) + [0, 0.5, 0]
    y[34:, 2] = 0.06            # there in one key; back slowly
    y[34:, 2] *= np.linspace(1, 0, 27)
    for name, times in ("a", t), ("late", np.r_[t[:-1], 1.0]):
        doc = measured(tmp_path, arm(tmp_path / f"{name}.glb", lambda a, b: {"Walk": [(b, "translation", times, y)]}))
        k = doc["clips"][0]["now"]["kinds"]["twitch"]
        assert abs(k["most"] - 6) < 0.3 and k["worst"][0]["at"] in (round(33 / 60, 4), round(34 / 60, 4))
        assert k["worst"][0]["bones"] == ["front_lower_l"] and k["curve"][10] == 0


def test_a_moment_that_is_said_is_the_row_it_was_measured_at(tmp_path):
    for moments in range(1, 241):
        assert [E.row_of(E.tidy(M.moment(k, moments)), moments) for k in range(moments)] == list(range(moments))


def test_a_loop_wraps_and_a_clip_that_ends_does_not(tmp_path):
    t = np.arange(31) / 30
    y = np.zeros((31, 3)) + [0, 0.5, 0]
    y[:, 2] = np.linspace(0, 0.3, 31)       # goes steadily, and back at once where it starts again
    for loop in True, False:
        def more(f):
            f.J["animations"][0]["extras"] = {"loop": loop}
        doc = measured(tmp_path, arm(tmp_path / "a.glb", lambda a, b: {"Walk": [(b, "translation", t, y)]}, more=more))
        assert (doc["clips"][0]["now"]["kinds"]["twitch"]["most"] > 20) == loop


def test_a_fold_is_skin_buried_beyond_rest(tmp_path):
    doc = measured(tmp_path, arm(tmp_path / "now.glb", bend(150), wide=0.14), arm(tmp_path / "before.glb", bend(20), wide=0.14))
    c = doc["clips"][0]
    assert c["before"]["kinds"]["folded"]["most"] == 0
    k = c["now"]["kinds"]["folded"]
    assert k["most"] > 1 and abs(k["peak_at"] - 0.5) < 0.2 and abs(k["worst"][0]["spot"]["at"][1] - 0.5) < 0.3


# ---- odd files: each is measured as far as it can be, or says why not ----

def test_a_still_model_shows_how_its_shape_changed(tmp_path):
    def still(name, r):
        f = File()
        P, F = tube(r=r)
        f.node(name="thing", mesh=f.mesh(P, F, tube()[0][:, :2]))
        return f.save(tmp_path / name)
    doc = measured(tmp_path, still("now.glb", 0.15), still("before.glb", 0.12), clips=())
    c, = doc["clips"]
    assert (c["clip"], c["moments"], c["now"]["seconds"], c["now"]["missing"], doc["moved_by"]) == (None, 1, None, {}, "point")
    assert list(c["now"]["kinds"]) == ["moved"] and 2.8 < c["now"]["kinds"]["moved"]["most"] < 3.1
    w = c["now"]["kinds"]["moved"]["worst"][0]
    assert w["bones"] == [] and w["place"].split(",")[0] in ("top", "middle", "bottom")
    # with no before there is nothing to say of it, and that is no fault
    c, = measured(tmp_path, still("now.glb", 0.15), clips=())["clips"]
    assert (c["before"], c["now"]["heat"], c["now"]["why"], c["now"]["kinds"]) == (None, None, None, {})


def test_nodes_that_move_without_a_skin(tmp_path):
    f = File()
    P, F = tube()
    post = f.node(name="post", mesh=f.mesh(P, F))
    lid = f.node(post, name="lid", translation=[0, 1, 0], mesh=f.mesh(P * 0.5, F))
    t = np.arange(61) / 60
    f.clip("Open", [(lid, "rotation", t, turn(np.where(t < 0.5, 0, 90)))])
    doc = measured(tmp_path, f.save(tmp_path / "a.glb"), clips=("Open",))
    s = doc["clips"][0]["now"]
    assert list(s["kinds"]) == ["twitch"] and s["kinds"]["twitch"]["most"] > 10 and s["missing"] == {}
    assert s["triangles"] == 2 * len(F) and s["kinds"]["twitch"]["worst"][0]["bones"] == ["lid"]


def test_inside_parts_are_left_out_and_several_meshes_are_one_skin(tmp_path):
    P, F = tube()

    def more(f):
        f.node(name="flesh", mesh=f.mesh(P * 0.5, F, extras={"region": "body"}))
        f.node(name="horn", mesh=f.mesh(P * 0.1 + [0, 1, 0], F))
    doc = measured(tmp_path, arm(tmp_path / "a.glb", bend(50), more=more), arm(tmp_path / "b.glb", bend(50)))
    c = doc["clips"][0]
    assert (c["now"]["triangles"], c["before"]["triangles"], doc["moved_by"]) == (2 * len(F), len(F), "nearest")


def test_shared_corners_measure_as_corners_of_their_own(tmp_path):
    a = measured(tmp_path, arm(tmp_path / "a.glb", bend(80)))["clips"][0]["now"]["kinds"]
    b = measured(tmp_path, arm(tmp_path / "b.glb", bend(80), shared=False))["clips"][0]["now"]["kinds"]
    for k in a:
        assert np.allclose(a[k]["curve"], b[k]["curve"], atol=0.02) and np.isclose(a[k]["most"], b[k]["most"], rtol=1e-3), k


def test_another_mesh_is_measured_to_the_nearest_surface(tmp_path):
    fine = arm(tmp_path / "now.glb", bend(60), rings=25, sides=20)
    doc = measured(tmp_path, fine, arm(tmp_path / "before.glb", bend(60)))
    c = doc["clips"][0]
    assert doc["moved_by"] == "nearest" and c["now"]["triangles"] != c["before"]["triangles"]
    assert 0 < c["now"]["kinds"]["moved"]["most"] < 3           # the same shape, cut finer
    wider = measured(tmp_path, arm(tmp_path / "wide.glb", bend(60), rings=25, sides=20, wide=0.18), str(tmp_path / "before.glb"))
    assert wider["clips"][0]["now"]["kinds"]["moved"]["mean"] > 4


def test_keys_of_every_kind_at_any_times(tmp_path):
    t = np.array([0, 0.1, 0.55, 1.0])
    v = turn([0, 30, 80, 0])
    slope = np.zeros((4, 3, 4))
    slope[:, 1] = v
    cubic = slope.reshape(12, 4)
    ways = {"STEP": v, "LINEAR": v, "CUBICSPLINE": cubic}
    for how, values in ways.items():
        path = arm(tmp_path / f"{how}.glb", lambda a, b: {"Walk": [(b, "rotation", t, values, how), (a, "translation", [0.2, 0.4], [[0, 0, 0], [0, 0, 0]])]})
        p = X.Play(path)
        at = p.places("Walk", [0, 0.1, 0.3, 0.55, 2.0])
        want = {"STEP": 30, "LINEAR": 30 + 50 * 0.2 / 0.45, "CUBICSPLINE": None}[how]
        ways[how] = at
        tip = lambda x: np.degrees(np.arctan2(x[-1, 2], x[-1, 1] - 0.5))
        top = [tip(x[np.argsort(p.V[:, 1] + 1e-3 * (np.abs(p.V[:, [0, 2]]).sum(1) < 1e-6))]) for x in at]
        assert np.allclose(np.array(top)[[0, 1, 3, 4]], [0, 30, 80, 0], atol=0.01), how
        assert want is None or abs(top[2] - want) < 0.01
        assert measured(tmp_path, path)["state"] == "ready"


def test_clips_of_different_lengths_meet_at_the_same_share(tmp_path):
    doc = measured(tmp_path, arm(tmp_path / "now.glb", bend(60, seconds=0.5)), arm(tmp_path / "before.glb", bend(60, seconds=2.0)))
    c = doc["clips"][0]
    assert (c["moments"], c["before"]["seconds"], c["now"]["seconds"]) == (120, 2.0, 0.5)
    assert c["now"]["kinds"]["moved"]["most"] < 0.2
    assert c["now"]["kinds"]["twitch"]["most"] > 4 * c["before"]["kinds"]["twitch"]["most"]


def test_a_side_without_the_clip_stands(tmp_path):
    doc = measured(tmp_path, arm(tmp_path / "now.glb", bend(60)), arm(tmp_path / "before.glb", None), clips=("Walk",))
    c = doc["clips"][0]
    assert c["before"]["seconds"] is None and list(c["before"]["kinds"]) == ["moved"] and c["before"]["missing"] == {}
    assert c["now"]["kinds"]["moved"]["curve"][0] < 0.01 < c["now"]["kinds"]["moved"]["curve"][30]


def test_clips_are_measured_in_the_order_asked_the_first_of_every_item_first(tmp_path):
    two = lambda a, b: {**bend(30)(a, b), "Trot": [(b, "rotation", [0, 0.3], turn([0, 9]))], "Pose": [(b, "rotation", [0], turn([20]))]}
    now = arm(tmp_path / "now.glb", two)
    said = ask("measure", {"out": str(tmp_path), "items": [{"item": i, "before": None, "now": now, "clips": ["Trot", "Walk", "Pose"][:i]} for i in (3, 1)]})
    assert [(x["item"], x["clip"], x["state"]) for x in said] == [(3, "Trot", "measuring"), (1, "Trot", "ready"), (3, "Walk", "measuring"), (3, "Pose", "ready")]
    clips = json.loads((tmp_path / "3-measure.json").read_text())["clips"]
    assert [c["now"]["heat"] for c in clips] == [f"3-now.{i}.heat" for i in range(3)] and [c["moments"] for c in clips] == [18, 60, 8]
    assert clips[2]["now"]["missing"] == {"twitch": "The clip is too short"} and not list(tmp_path.glob("*.new"))


def test_what_cannot_be_read_says_why_and_the_other_side_goes_on(tmp_path):
    good = arm(tmp_path / "good.glb", bend(40))
    (tmp_path / "bad.glb").write_bytes(b"not a model at all, only words")
    cut = Path(good).read_bytes()
    (tmp_path / "cut.glb").write_bytes(cut[:len(cut) // 2])

    def lost(f):
        f.J["accessors"][0]["bufferView"] = 99

    def packed(f):
        f.J["extensionsRequired"] = ["KHR_draco_mesh_compression"]

    def thin(f):
        f.J["accessors"][1]["sparse"] = {"count": 1}

    def shapes(f):
        f.J["meshes"][0]["primitives"][0]["targets"] = [{"POSITION": f.J["meshes"][0]["primitives"][0]["attributes"]["POSITION"]}]
        f.J["meshes"][0]["weights"] = [0.5]
    bad = [str(tmp_path / "bad.glb"), str(tmp_path / "cut.glb"), str(tmp_path / "gone.glb")]
    bad += [arm(tmp_path / f"{m.__name__}.glb", bend(40), more=m) for m in (lost, packed, thin, shapes)]
    empty = File()
    empty.node(name="nothing")
    bad.append(empty.save(tmp_path / "empty.glb"))
    for path in bad:
        doc = measured(tmp_path, path)
        assert (doc["state"], doc["clips"]) == ("failed", []) and doc["why"][0].isupper() and str(tmp_path) not in doc["why"], path
        c = measured(tmp_path, good, path)["clips"][0]
        assert c["before"]["heat"] is None and c["before"]["why"] and "stretch" in c["now"]["kinds"] and c["now"]["missing"]["moved"], path
        assert measured(tmp_path, path, good)["clips"][0]["now"]["why"], path


def test_blended_shapes_that_a_clip_moves_are_said_to_be_missing(tmp_path):
    def more(f):
        f.J["meshes"][0]["primitives"][0]["targets"] = [{"POSITION": f.J["meshes"][0]["primitives"][0]["attributes"]["POSITION"]}]
        f.clip("Smile", [(3, "weights", [0, 1], [0.0, 1.0])])
    doc = measured(tmp_path, arm(tmp_path / "a.glb", bend(40), more=more), clips=("Walk", "Smile"))
    assert doc["state"] == "ready" and doc["clips"][0]["now"]["heat"] and "blended" in doc["clips"][1]["now"]["why"]


def test_too_many_triangles_are_refused_in_words(tmp_path):
    P, F = tube(rings=302, sides=100)
    f = File()
    f.node(mesh=f.mesh(P, F))
    doc = measured(tmp_path, f.save(tmp_path / "big.glb"), clips=())
    assert doc["state"] == "failed" and doc["why"] == f"It has {len(F):,} triangles; up to 60,000 are measured"


def test_folds_on_a_large_mesh_are_said_to_be_missing_and_the_rest_is_there(tmp_path):
    s = measured(tmp_path, arm(tmp_path / "a.glb", bend(60), rings=81, sides=50))["clips"][0]["now"]
    assert "8,100 triangles" in s["missing"]["folded"] and set(s["kinds"]) == {"stretch", "twitch"}
    assert M.moments_of([10.0], 60000) == 65 and M.moments_of([10.0], 1000) == 240 and M.moments_of([0.01, None], 10) == 8


def test_a_flat_model_is_measured_by_its_length(tmp_path):
    f = File()
    f.node(mesh=f.mesh([[0, 0, 0], [0, 0, 2], [1, 0, 0]]))
    doc = measured(tmp_path, f.save(tmp_path / "a.glb"), clips=())
    assert (doc["per"], doc["size"]) == ("length", 2)


# ---- words ----

def test_places_in_words():
    assert M.name_of("front_upper_l") == ("left front leg top", "l") and M.name_of("back_toe_r")[0] == "right back toes"
    assert M.name_of("thigh_l")[0] == "left leg top" and M.name_of("chest") == ("chest", "")
    assert M.name_of("mixamorig:LeftArm") is None and M.name_of("wheel_l") is None


def test_a_bone_of_another_rig_keeps_its_name(tmp_path):
    doc = measured(tmp_path, arm(tmp_path / "a.glb", bend(80), names=("Bone.001", "Bone.002")))
    assert {w["place"] for w in doc["clips"][0]["now"]["kinds"]["stretch"]["worst"]} <= {"Bone.001", "Bone.002"}


# ---- marks ----

def placed(pair, *places, **more) -> list[dict]:
    d, before, now, _ = pair
    marks = [{"key": f"k{i}", "item": 1, "side": "both", "place": p, "clip": None, "at": None, "view": None, **more} for i, p in enumerate(places)]
    said, = ask("marks", {"items": [{"item": 1, "before": before, "now": now, "clip": "Walk", "measured": str(d / "1-measure.json")}], "marks": marks})
    assert [m["key"] for m in said["marks"]] == [m["key"] for m in marks]
    return said["marks"]


def test_marks_are_placed_in_every_way(pair):
    kinds = pair[3]["clips"][0]["now"]["kinds"]
    point, spots, bone, last, worst, old = placed(pair, {"at": [0, 0.5, 0.12], "r": 0.1}, {"spots": [{"at": [0.12, 0.8, 0], "r": 0.05}]}, {"bone": "front_upper_l"},
                                                  {"bone": "front_lower_l", "r": 0.07}, {"worst": "stretch"}, {"worst": "stretch", "side": "before"})
    assert all(m["ok"] for m in (point, spots, bone, last, worst, old))
    assert (point["at"], point["clip"], point["spots"][0]["r"]) == (None, "Walk", 0.1) and np.allclose(point["spots"][0]["at"], [0, 0.5, 0.12], atol=1e-5)
    assert abs(bone["spots"][0]["at"][1] - 0.25) < 0.05 and bone["bones"][0] == "front_upper_l" and last["spots"][0]["r"] == 0.07
    w = kinds["stretch"]["worst"][0]
    assert (worst["spots"], worst["at"], worst["place"]) == ([w["spot"]], w["at"], w["place"])
    # its own number, also past the end of the drawn scale; `most` of the whole skin is never less
    assert -0.01 < E.far("stretch", worst["numbers"]["stretch"]["now"]) - E.far("stretch", w["value"])
    assert E.far("stretch", worst["numbers"]["stretch"]["now"]) < E.far("stretch", kinds["stretch"]["most"]) + 0.01
    d = pair[0]
    moved, = placed(pair, {"worst": "moved"})
    assert kinds["moved"]["worst"][0]["value"] > E.KIND["moved"]["full"] and abs(moved["numbers"]["moved"]["now"] - kinds["moved"]["worst"][0]["value"]) < 0.01
    for f in d.glob("*.npz"):           # measured before these were kept: the end of the scale
        f.unlink()
    assert placed(pair, {"worst": "moved"})[0]["numbers"]["moved"]["now"] == E.KIND["moved"]["full"]
    assert old["at"] == pair[3]["clips"][0]["before"]["kinds"]["stretch"]["worst"][0]["at"]
    # over the clip, whatever moment it is about: the two sides need not be at the same step then
    assert E.far("stretch", point["numbers"]["stretch"]["before"]) > 0.3
    (still,), (point,) = (placed(pair, {"at": [0, 0.5, 0.12], "r": 0.1}, at=at) for at in (0.0, None))
    assert still["numbers"] == point["numbers"] and still["at"] == 0.0


def test_where_it_changed_is_measured_and_can_be_marked(pair):
    d, before, now, doc = pair
    c = doc["clips"][0]
    assert set(c["changed"]) == {"stretch", "twitch", "folded"}
    first = c["changed"]["stretch"][0]
    assert first["better"] and E.far("stretch", first["before"]) > E.far("stretch", first["now"]) and abs(first["spot"]["at"][1] - 0.5) < 0.15
    m, more, moved = placed(pair, {"changed": "stretch"}, {"changed": "stretch", "nth": 6}, {"changed": "moved"})
    assert (m["spots"], m["at"], m["place"]) == ([first["spot"]], first["at"], first["place"])
    assert m["numbers"]["stretch"] == {"before": first["before"], "now": first["now"]}
    assert not more["ok"] and moved["valid"] == ["stretch", "twitch", "folded"]
    # the now's file has it as planes; the before's does not
    data = (d / "1-now.0.heat").read_bytes()
    t, moments, planes = E.read_heat(data, True)
    assert set(planes) == {"stretch", "twitch", "folded"} and planes["stretch"].shape == (moments + 1, t)
    assert (E.change_strength(planes["stretch"][-1]) < 0).any() and not E.read_heat((d / "1-before.0.heat").read_bytes(), True)[2]
    # the other way round it is worse
    back = measured(d.parent / d.name, before, now)["clips"][0]["changed"]["stretch"][0]
    measured(d, now, before)
    assert not back["better"] and back["spot"] == first["spot"]


def test_models_of_another_mesh_have_no_places_that_changed(tmp_path):
    now, before = arm(tmp_path / "now.glb", bend(40), rings=25), arm(tmp_path / "before.glb", bend(90))
    doc = measured(tmp_path, now, before)
    assert doc["clips"][0]["changed"] == {}
    m, = placed((tmp_path, before, now, doc), {"changed": "stretch"})
    assert "one mesh" in m["error"] and m["valid"] == ["worst"]


def test_a_mark_is_seen_from_outside_the_skin(pair):
    x, up, given = placed(pair, {"at": [0.12, 0.9, 0], "r": 0.05}, {"at": [0, 0.9, 0.12], "r": 0.05}, {"at": [0, 0.1, -0.12], "r": 0.05}, at=0.0)
    assert abs(x["view"]["az"] - 90) <= 20 and abs(up["view"]["az"]) <= 20 and abs(abs(given["view"]["az"]) - 180) <= 20
    assert all(-20 <= m["view"]["el"] <= 60 and 1.2 <= m["view"]["zoom"] <= 4 for m in (x, up, given))
    kept, = placed(pair, {"bone": "front_upper_l"}, view={"az": 5, "el": 6, "zoom": 7})
    assert kept["view"] == {"az": 5, "el": 6, "zoom": 7}


def test_marks_that_stand_nowhere_say_why(pair):
    far, none, two, bad, nope, nth, kind, spots, form = placed(
        pair, {"at": [3, 0, 0]}, {}, {"bone": "root", "at": [0, 0, 0]}, {"at": [0, 1]}, {"bone": "wing"}, {"worst": "stretch", "nth": 6}, {"worst": "heat"},
        {"spots": [{"at": [3, 0, 0], "r": 0.1}]}, {"spots": []})
    assert not any(m["ok"] for m in (far, none, two, bad, nope, nth, kind, spots, form))
    assert "2.89 m" in far["error"] and nope["valid"] == ["front_lower_l", "front_upper_l"] and kind["valid"] == list(E.KIND)
    assert nth["valid"] == list(range(1, len(nth["valid"]) + 1)) and none["valid"] == two["valid"] == ["at", "spots", "bone", "worst", "changed"]
    gone, = placed(pair, {"bone": "front_upper_l"}, clip="Gallop")
    assert gone["valid"] == ["Walk"]


def test_marks_before_anything_is_measured(pair):
    item = {"item": 1, "before": None, "now": pair[2], "clip": "Walk", "measured": None}
    mark = {"item": 1, "side": "both", "clip": None, "at": None, "view": None}
    said, = ask("marks", {"items": [item], "marks": [{**mark, "key": "a", "place": {"bone": "front_upper_l"}}, {**mark, "key": "b", "place": {"worst": "stretch"}},
                                                     {**mark, "key": "c", "item": 2, "place": {"bone": "front_upper_l"}}]})
    a, b, c = said["marks"]
    assert a["ok"] and a["numbers"] == {} and a["place"].startswith("left front leg top")
    assert b["error"] == "Nothing is measured of it yet" and c["valid"] == [1]


# ---- pictures ----

def drawn(pair, **more) -> tuple[dict, np.ndarray]:
    d, before, now, _ = pair
    job = {"out": str(d / "look.png"), "size": 256, "item": {"before": before, "now": now, "front": None}, "clip": "Walk", "at": 0.5, "sides": ["before", "now"],
           "heat": None, "marks": [], "view": None, **more}
    said, = ask("picture", job)
    return said, np.asarray(Image.open(d / "look.png").convert("RGB")).astype(int) if said["ok"] else None


def near(img, colour) -> int:
    """How many pixels are of a colour, lit or in the shade."""
    c = np.array([int(colour[i:i + 2], 16) for i in (1, 3, 5)], float)
    c /= np.linalg.norm(c)
    long = np.linalg.norm(img, axis=2)
    return int(((img @ c > 0.995 * long) & (long > 90)).sum())


def test_a_picture_shows_heat_and_paint(pair):
    d = pair[0]
    warm = E.COLOURS["warm"][0], E.COLOURS["warm"][1]
    said, plain = drawn(pair)
    assert said == {"ok": True, "width": plain.shape[1], "height": plain.shape[0], "clip": "Walk", "at": 0.5, "view": {"az": 30, "el": 15, "zoom": 1}}
    assert plain.shape[1] == 2 * 256 + 2 and near(plain, warm[1]) == 0
    heat = {"kind": "moved", "worst": False, "before": str(d / "1-before.0.heat"), "now": str(d / "1-now.0.heat")}
    _, hot = drawn(pair, heat=heat)
    assert near(hot, warm[1]) > 300
    said, diff = drawn(pair, heat={**heat, "kind": "stretch", "compare": True, "worst": True}, view={"az": 0, "el": 0, "zoom": 1, "target": [0, 0, 0]})
    cold = E.COLOURS["cold"]
    assert near(diff, cold[0]) + near(diff, cold[1]) > 100 and said["view"]["target"] == [0, 0, 0]
    mark = {"id": "m", "n": 7, "item": 1, "side": "now", "who": "agent", "spots": [{"at": [0, 0.3, 0.12], "r": 0.2}], "clip": "Walk", "done": False}
    _, agent = drawn(pair, marks=[mark])
    half = agent.shape[1] // 2
    assert near(agent[:, half:], E.COLOURS["agent"]) > 200 and near(agent[:, :half], E.COLOURS["agent"]) == 0
    _, person = drawn(pair, marks=[{**mark, "who": "person", "side": "both"}])
    assert near(person[:, half:], E.COLOURS["person"]) > 200 and near(person[:, :half], E.COLOURS["person"]) > 200
    for hidden in {"done": True}, {"clip": "Trot"}, {"spots": []}:
        assert (drawn(pair, marks=[{**mark, **hidden}])[1] == plain).all(), hidden


def test_a_picture_from_a_view_a_mark_or_one_side(pair):
    said, one = drawn(pair, sides=["now"], view="top")
    assert one.shape[1] == 256 and said["view"]["el"] == 90
    assert drawn(pair, view="left")[0]["view"] == {"az": 90, "el": 0, "zoom": 1}
    mark = {"n": 1, "side": "both", "who": "agent", "spots": [{"at": [0, 0.1, 0.12], "r": 0.08}], "clip": None, "done": False}
    said, img = drawn(pair, marks=[mark], view={"az": 0, "el": 0, "zoom": 3}, sides=["now"])
    y, x = np.nonzero((np.abs(img[30:] - [228, 240, 74]).max(2) < 6))
    assert said["view"]["zoom"] == 3 and abs(x.min() - 128) < 4 and abs(y.max() - (128 + 20 - 30)) < 4     # its foot is on the place


def test_a_picture_that_cannot_be_made_says_why(pair):
    assert drawn(pair, view="behind")[0]["error"].startswith("There is no view behind")
    assert drawn(pair, clip="Trot")[0]["error"] == "There is no clip Trot"
    assert drawn(pair, item={"before": None, "now": str(pair[0] / "gone.glb")})[0] == {"ok": False, "error": "The file is not there"}
    said, _ = drawn(pair, item={"before": str(pair[0] / "gone.glb"), "now": pair[2]}, heat={"kind": "twitch", "worst": True, "before": None, "now": None})
    assert said["ok"]           # the side that is there is drawn, grey: nothing is measured of it
