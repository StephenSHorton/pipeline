"""match.py on a two-colour block whose drawn views hold the true hues and whose paint leans green."""
import io, json, struct, subprocess, sys
from pathlib import Path
import numpy as np
from PIL import Image
HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE), str(HERE / "delight")]
from lane import Mesh  # noqa: E402
from match import AREA, CLOSE, FIT, NEAR, apply, evened, fit, fits, given_back, lab, linear, no_scraps, render, shifts, spots, texel_spots  # noqa: E402
from lane import srgb  # noqa: E402


def block(path, img, deep=.3):
    """a block 1 x 1 x twice deep, every side showing the whole picture"""
    v, uv, f = [], [], []
    for ax in range(3):
        for s in (-1, 1):
            a, b = [(2, 1), (0, 2), (0, 1)][ax]
            for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                p = [0, 0, 0]; p[ax], p[a], p[b] = s, x, y
                v.append([p[0] * .5, p[1] * .5, p[2] * deep]); uv.append([(x + 1) / 2, (1 - y) / 2])
            n = len(v) - 4; t = np.array([[0, 1, 2], [0, 2, 3]]) + n
            p = np.array(v); g = np.cross(p[t[0, 1]] - p[t[0, 0]], p[t[0, 2]] - p[t[0, 0]])
            f += (t if g[ax] * s > 0 else t[:, ::-1]).tolist()
    b = io.BytesIO(); Image.fromarray(img).save(b, "PNG")
    parts = [np.array(v, "<f4").tobytes(), np.array(uv, "<f4").tobytes(), np.array(f, "<u4").tobytes(), b.getvalue()]
    bv, data = [], b""
    for p in parts:
        bv.append(dict(buffer=0, byteOffset=len(data), byteLength=len(p))); data += p + b"\0" * (-len(p) % 4)
    J = dict(asset=dict(version="2.0"), buffers=[dict(byteLength=len(data))], bufferViews=bv, images=[dict(bufferView=3, mimeType="image/png")], textures=[dict(source=0)],
             materials=[dict(pbrMetallicRoughness=dict(baseColorTexture=dict(index=0)))],
             accessors=[dict(bufferView=0, componentType=5126, type="VEC3", count=len(v)), dict(bufferView=1, componentType=5126, type="VEC2", count=len(v)), dict(bufferView=2, componentType=5125, type="SCALAR", count=3 * len(f))],
             meshes=[dict(primitives=[dict(attributes=dict(POSITION=0, TEXCOORD_0=1), indices=2, material=0)])])
    t = json.dumps(J).encode(); t += b" " * (-len(t) % 4)
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 28 + len(t) + len(data)) + struct.pack("<I4s", len(t), b"JSON") + t + struct.pack("<I4s", len(data), b"BIN\0") + data)


def picture(a, b):
    L = np.empty((128, 128, 3)); L[:] = a; L[:, 80:] = b
    return np.rint(srgb(linear(L).clip(0, 1)) * 255).astype(np.uint8)


def run(tmp, shade=1., black=False):
    true, paint = picture([88, 1, 12], [45, 50, 30]), picture([84, -5, 12], [44, 38, 25])
    block(tmp / "true.glb", true); block(tmp / "paint.glb", paint); m = Mesh(tmp / "true.glb"); V = []
    for i, az in (("front", 0), ("left", 90), ("back", 180), ("right", 270)):
        c, h, _ = render(m, az, 300)
        c = c * np.linspace(1, shade, 300)[:, None, None]
        if black:
            c[:60] = 0
        Image.fromarray((np.dstack([c, h * 1.]) * 255).astype(np.uint8)).save(tmp / f"{i}.png"); V.append(dict(id=i, azimuth=az, file=f"{i}.png"))
    (tmp / "g.json").write_text(json.dumps(dict(views=V)))
    subprocess.run([sys.executable, "-B", str(HERE / "match.py"), "--in", str(tmp / "paint.glb"), "--views", str(tmp / "g.json"), "--out", str(tmp / "out.glb"), "--report", str(tmp / "r.json")], check=True)
    o = lab(Mesh(tmp / "out.glb").img / 255.)
    return o


def test_hues_come_back(tmp_path):
    o = run(tmp_path)
    assert np.abs(np.median(o[:, :70], (0, 1)) - [88, 1, 12]).max() < 1.5      # hue as drawn, and the light end as light
    assert np.abs(np.median(o[:, 90:], (0, 1))[1:] - [50, 30]).max() < 4


def test_the_drawings_shade_is_not_copied(tmp_path):
    o = run(tmp_path, shade=.5, black=True)
    assert np.ptp(o[:, :70, 0]) < 1.5 and np.ptp(o[:, :70, 1]) < 1.5           # one colour stays one colour, whatever falls on it
    assert np.median(o[:, :70, 1]) > -1.5


def match(tmp, *args):
    p = subprocess.run([sys.executable, "-B", str(HERE / "match.py"), "--in", str(tmp / "paint.glb"), "--views", str(tmp / "g.json"), "--out", str(tmp / "out.glb"),
                        "--report", str(tmp / "r.json"), *args], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    return p.stdout, json.loads((tmp / "r.json").read_text())


def test_no_view_fits(tmp_path):
    """a drawing of something else: the paint comes through byte for byte, with a warning"""
    run(tmp_path)
    for v in ("front", "left", "back", "right"):
        a = np.zeros((300, 300, 4), np.uint8); a[140:160, 10:290] = 255
        Image.fromarray(a).save(tmp_path / f"{v}.png")
    out, rep = match(tmp_path)
    assert "warn  [match] no drawn view fits" in out and not rep["matched"]
    assert (tmp_path / "out.glb").read_bytes() == (tmp_path / "paint.glb").read_bytes()


def test_views_turn_with_the_front(tmp_path):
    """an asset declared to face +x: the same drawings, taken a quarter turn round the mesh"""
    run(tmp_path)
    J = json.loads((tmp_path / "g.json").read_text())
    for v in J["views"]:
        v["azimuth"] = (v["azimuth"] - 90) % 360
    (tmp_path / "g.json").write_text(json.dumps(J))
    _, rep = match(tmp_path, "--front=+x")
    assert min(v["fit"] for v in rep["views"].values()) > .95
    assert "warn" not in match(tmp_path, "--front=-x")[0]


def two_areas(tmp, drawn, paint):
    """the same block painted and drawn from the four sides: one Lab picture each (128 x 128 x 3)"""
    byte = lambda L: np.rint(srgb(linear(L).clip(0, 1)) * 255).astype(np.uint8)
    block(tmp / "true.glb", byte(drawn)); block(tmp / "paint.glb", byte(paint)); m = Mesh(tmp / "true.glb"); V = []
    for i, az in (("front", 0), ("left", 90), ("back", 180), ("right", 270)):
        c, h, _ = render(m, az, 300)
        Image.fromarray((np.dstack([c, h * 1.]) * 255).astype(np.uint8)).save(tmp / f"{i}.png"); V.append(dict(id=i, azimuth=az, file=f"{i}.png"))
    (tmp / "g.json").write_text(json.dumps(dict(views=V)))
    _, rep = match(tmp)
    return lab(Mesh(tmp / "out.glb").img / 255.), rep


def test_two_areas_painted_alike_each_get_their_own_colour(tmp_path):
    """a horse's cream mane and its pink body, painted one cream (D69): the body's pink outvoted the mane's cream"""
    drawn = np.empty((128, 128, 3)); drawn[:] = [76, 9, 6]; drawn[:36] = [76, 1, 11]
    o, rep = two_areas(tmp_path, drawn, np.full((128, 128, 3), [78., 3, 14]))
    mane, body = np.median(o[4:22], (0, 1)), np.median(o[60:120], (0, 1))
    assert np.abs(mane[1:] - [1, 11]).max() < 1.5 and np.abs(body[1:] - [9, 6]).max() < 1.5
    assert rep["areas"]["further"] == 0 and rep["areas"]["off_after"] < .4 * rep["areas"]["off_before"]


def test_a_part_built_beside_where_it_was_drawn_keeps_its_colour(tmp_path):
    """a pink ear painted 6% of the model off its drawn place is not given the white drawn behind it"""
    drawn = np.empty((128, 128, 3)); drawn[:] = [75, 1, 8]; drawn[36:66, 36:66] = [66, 28, 12]
    paint = np.empty((128, 128, 3)); paint[:] = [73, 4, 12]; paint[44:74, 44:74] = [66, 32, 10]
    o, _ = two_areas(tmp_path, drawn, paint)
    ear = o[46:72, 46:72, 1:]
    assert np.abs(ear - [28, 12]).max(2).mean() < 2 and np.percentile(ear[..., 0], 5) > 23   # on its drawn place alone: 3.4 and 18.5


def test_right_colours_are_left_alone(tmp_path):
    """paint that already is as drawn does not move, though another area of about its colour is far off"""
    drawn = np.empty((128, 128, 3)); drawn[:] = [70, 10, 4]; drawn[:36] = [70, 0, 14]
    paint = np.empty((128, 128, 3)); paint[:] = [70, 0, 14]
    o, _ = two_areas(tmp_path, drawn, paint)
    assert np.abs(np.median(o[4:20], (0, 1))[1:] - [0, 14]).max() < 1


def test_a_hole_drawn_black_gives_no_hue(tmp_path):
    """planks painted where the drawing has an open barrel's dark take the planks' hue, not the dark's blue-grey"""
    drawn = np.empty((128, 128, 3)); drawn[:] = [72, 4, 14]; drawn[:50] = [6, -1, -4]
    o, _ = two_areas(tmp_path, drawn, np.full((128, 128, 3), [74., 0, 20]))
    assert np.abs(o[4:40, :, 1:] - [4, 14]).max(2).mean() < 1.5 and np.abs(np.median(o[70:120], (0, 1))[1:] - [4, 14]).max() < 1.5


def test_a_scrap_of_the_next_panel_is_not_part_of_the_outline():
    m = np.zeros((200, 200), bool); m[20:180, 40:100] = True
    both = m.copy(); both[120:130, 180:190] = True
    assert (no_scraps(both) == m).all()
    pair = m.copy(); pair[20:180, 120:140] = True                              # a second part of the thing stays
    assert (no_scraps(pair) == pair).all() and not no_scraps(np.zeros((9, 9), bool)).any()
    many = np.zeros((200, 200), bool); many[5::20, 5::20] = True              # a hundred loose pieces, none of them a scrap
    assert (no_scraps(many) == many).all()


def test_a_view_with_a_scrap_beside_it_keeps_its_say(tmp_path):
    run(tmp_path)
    a = np.asarray(Image.open(tmp_path / "front.png")).copy()
    a = np.pad(a, [(0, 0), (0, 300), (0, 0)]); a[140:150, 560:570] = 255       # on its own this makes the front twice as wide
    Image.fromarray(a).save(tmp_path / "front.png")
    _, rep = match(tmp_path)
    assert rep["views"]["front"]["used"] and rep["views"]["front"]["fit"] > .95


def said(n, paint, shift, x, spread=.01):
    """n pairs at about one place: a paint colour (Lab) and how far the drawing is from it"""
    g = np.random.default_rng(1)
    P = np.array(paint) + g.normal(0, .3, (n, 3))
    return P, P + [0, *shift], np.array(x) + g.normal(0, spread, (n, 3))


def test_a_few_right_pixels_are_not_moved_by_the_rest_of_the_model():
    """too few pairs to outvote the whole model's shift, yet already as drawn: the shift is cut back to nothing"""
    P, Q, X = (np.concatenate(v) for v in zip(said(4000, [75, 2, 14], [9, -6], [0, 0, 0]), said(5, [75, 2, 14], [0, 0], [.4, 0, 0])))
    d = shifts(P, Q, X)(np.array([[75., 2, 14]] * 2), np.array([[0., 0, 0], [.4, 0, 0]]))
    assert np.abs(d[0] - [9, -6]).max() < 1 and np.abs(d[1]).max() < .5        # without the cut-back: about 5


def test_the_two_sides_of_a_thin_thing_are_two_places(tmp_path):
    """an ear pink inside and cream outside, painted one colour"""
    block(tmp_path / "ear.glb", picture([75, 2, 14], [75, 2, 14]), deep=.005); m = Mesh(tmp_path / "ear.glb")
    side = [spots(m)[np.abs(m.FN[[(m.F == i).any(1).argmax() for i in range(len(m.V))]] @ [0, 0, z] - 1) < .1].mean(0) for z in (1, -1)]
    assert np.linalg.norm(side[0] - side[1]) > AREA
    P, Q, X = (np.concatenate(v) for v in zip(said(600, [75, 2, 14], [12, -4], side[0]), said(600, [75, 2, 14], [0, 0], side[1])))
    d = shifts(P, Q, X)(np.array([[75., 2, 14]] * 2), np.array(side))
    assert d[0, 0] > 8 and d[1, 0] < 4


def test_strength(tmp_path):
    run(tmp_path); match(tmp_path, "--strength", "0.5")
    o = lab(Mesh(tmp_path / "out.glb").img / 255.)
    assert abs(np.median(o[:, :70, 1]) - -2) < 1.2                             # half way from -5 to 1


def lifted(tmp, drawn, raw, unlit, *args):
    """two_areas with the paint before its light was taken out as well -> Lab of what comes out, report"""
    block(tmp / "raw.glb", np.rint(srgb(linear(raw).clip(0, 1)) * 255).astype(np.uint8))
    two_areas(tmp, drawn, unlit)
    _, rep = match(tmp, "--raw", str(tmp / "raw.glb"), *args)
    return lab(Mesh(tmp / "out.glb").img / 255.), rep


def three(top, rest):
    L = np.empty((128, 128, 3)); L[:] = rest; L[:50] = top
    return L


def test_a_dark_coat_taken_for_shade_is_dark_again(tmp_path):
    """the light removal lifted a red-brown coat and the white beside it (D76): the coat goes back, the white stays as light as it was made"""
    o, rep = lifted(tmp_path, three([80, 0, 7], [42, 24, 28]), three([70, 0, 4], [43, 18, 34]), three([78, 2, 10], [57, 14, 30]))
    assert abs(np.median(o[80:, :, 0]) - 43) < 2 and np.abs(np.median(o[80:], (0, 1))[1:] - [24, 28]).max() < 2
    assert np.median(o[4:40, :, 0]) > 77 and .3 < rep["light"]["given_back"] < .8


def test_never_darker_than_the_paint_was(tmp_path):
    """drawn near-black, painted grey, lifted: back to the painted grey and no further (D47)"""
    o, _ = lifted(tmp_path, three([75, 2, 10], [12, 0, 0]), three([72, 2, 10], [35, -2, -2]), three([75, 2, 10], [48, -2, -2]))
    assert abs(np.median(o[80:, :, 0]) - 35) < 1.5


def test_a_lift_the_drawing_agrees_with_is_kept(tmp_path):
    o, rep = lifted(tmp_path, three([75, 2, 10], [60, 10, 20]), three([70, 2, 10], [48, 10, 20]), three([75, 2, 10], [58, 10, 20]))
    assert abs(np.median(o[80:, :, 0]) - 58) < 1.5 and rep["light"]["given_back"] < .05


def test_a_colour_the_raw_paint_is_further_off_in_is_left(tmp_path):
    """the light removal darkened it: drawn darker still, it does not go back to the lighter raw paint; drawn lighter, it does"""
    X = np.random.default_rng(1).normal(0, .02, (1000, 3)); of = lambda l: np.tile([l, 4., 14], (1000, 1))
    share = lambda unlit, raw, drawn: round(float(np.median(given_back(of(unlit), of(drawn), X, of(raw), np.zeros(1000))(of(unlit)[:5], of(raw)[:5], X[:5]))), 6)
    assert share(50., 60., 45.) == 0 and share(50., 60., 55.) == .5 and share(50., 60., 70.) == 1
    assert share(50., 40., 55.) == 0 and share(50., 40., 45.) == .5 and share(50., 40., 30.) == 1      # lifted: the other way round
    o, _ = lifted(tmp_path, three([75, 2, 10], [45, 10, 20]), three([75, 2, 10], [60, 10, 20]), three([75, 2, 10], [50, 10, 20]))
    assert abs(np.median(o[80:, :, 0]) - 50) < 1.5


def test_the_shade_of_an_underside_stays_out():
    """one coat, lit on its sides and dark below in the drawing and in the raw paint, even once its light is out: nothing is given back below"""
    g = np.random.default_rng(1); n = 3000
    side, under = ((g.normal(0, .02, (n, 3)) + [0, y, 0]) for y in (0, -.35))
    L = np.tile([70., 4, 14], (2 * n, 1)); B = np.r_[np.tile([68., 4, 14], (n, 1)), np.tile([45., 3, 10], (n, 1))]
    Q = np.r_[np.tile([72., 4, 14], (n, 1)), np.tile([42., 3, 10], (n, 1))]; X = np.r_[side, under]
    back = given_back(L, Q, X, B, np.r_[np.zeros(n), -np.ones(n)])
    assert back(L[-5:], B[-5:], X[-5:]).max() < .1
    assert given_back(L, Q, X, B, np.zeros(2 * n))(L[-5:], B[-5:], X[-5:]).min() > .3      # were it read as a colour of its own


def test_the_share_does_not_flicker_from_hair_to_hair():
    """light and dark hairs 2 texels wide get one share between them; the next piece of the picture, elsewhere on the model, has no part in it"""
    t = np.zeros((128, 128), np.float32); t[:64] = np.arange(128) // 2 % 2
    y, x = np.mgrid[:128, :128] / 128.
    at = np.stack([x, y + (y >= .5) * 5, 0 * x], -1).astype(np.float32)
    e = evened(t, at)
    assert np.ptp(e[20:40, 20:100]) < .15 and abs(e[20:40, 20:100].mean() - .5) < .03
    assert e[64:].max() == 0 and abs(e[60:64, 20:100].mean() - .5) < .03


def test_the_paint_before_must_be_the_same_mesh(tmp_path):
    run(tmp_path); block(tmp_path / "raw.glb", np.zeros((64, 64, 3), np.uint8))
    p = subprocess.run([sys.executable, "-B", str(HERE / "match.py"), "--in", str(tmp_path / "paint.glb"), "--raw", str(tmp_path / "raw.glb"),
                        "--views", str(tmp_path / "g.json"), "--out", str(tmp_path / "x.glb")], capture_output=True, text=True)
    assert p.returncode != 0 and "not the same mesh" in p.stderr and not (tmp_path / "x.glb").exists()


def test_only_the_light_end_is_raised():
    """a gain lifts white paint and leaves dark and mid grey paint where it is"""
    grey = np.rint(srgb(linear(np.array([[[20., 0, 0], [50, 0, 0], [70, 0, 0], [85, 0, 0]]]))) * 255).astype(np.uint8)
    still = lambda L, at: np.zeros((len(L), 2))
    before, after = lab(grey / 255.)[0, :, 0], lab(apply(grey, still, 1.3, 1., np.zeros((1, 4, 3))) / 255.)[0, :, 0]
    assert np.abs(after[:2] - before[:2]).max() < .6 and after[3] > before[3] + 6 and np.all(np.diff(after) > 0)


def slats(shift):
    """a slatted thing at 160 px: five slats 6 px deep with 10 px gaps on two legs, moved down by shift pixels"""
    m = np.zeros((160, 160), bool)
    for y in range(10, 90, 16):
        m[y + shift:y + 6 + shift, 8:152] = True
    m[10 + shift:150, 20:26] = m[10 + shift:150, 134:140] = True
    return m


def test_thin_slats_fit_when_they_line_up():
    """2 px off, the slats share well under FIT of their area, yet lie on the drawn ones; a slat's width off they do not"""
    iou, gap, close = fit(slats(0), slats(2))
    assert iou < FIT and gap <= NEAR and close >= CLOSE and fits(iou, gap, close, (1, 1))
    iou, gap, close = fit(slats(0), slats(8))                                  # every slat on a drawn gap
    assert iou < FIT and not fits(iou, gap, close, (1, 1))


def test_a_quarter_turn_does_not_fit():
    """the same slatted thing a quarter turn round, and a solid block on its side: neither has a say"""
    assert not fits(*fit(slats(0), np.rot90(slats(0))), (1, 1))
    block = np.zeros((160, 160), bool); block[30:130, 10:150] = True
    tall = np.zeros((160, 160), bool); tall[10:150, 50:110] = True
    assert not fits(*fit(block, tall), (1, 1))


def test_which_views_have_a_say():
    """shared area alone fits; a small gap fits only with most of both close; a box of another shape never fits"""
    assert fits(FIT, 9., 0., (1, 1))                                           # shared area, however far the gap
    assert fits(.5, NEAR, CLOSE, (1, 1))                                       # thin: a small gap, most of it close
    assert not fits(.5, NEAR, CLOSE - .01, (1, 1))                             # a small gap, too little close
    assert not fits(.5, NEAR + .01, 1., (1, 1))                                # close, but the gap too wide
    assert not fits(.99, 0., 1., (1.7, 1))                                     # drawn much wider than the mesh
    assert not fits(.99, 0., 1., (1, 1.7))                                     # or much narrower
    assert fits(.99, 0., 1., (1.6, 1))


def test_texels_beside_a_seam_lie_where_the_seam_does(tmp_path):
    """a texel no triangle covers has the place of its nearest neighbour, not the model's middle"""
    block(tmp_path / "b.glb", picture([75, 2, 14], [45, 50, 30])); m = Mesh(tmp_path / "b.glb"); m.UV = m.UV * .5
    at = texel_spots(m)
    assert (np.linalg.norm(at, axis=-1) > .15).all()
