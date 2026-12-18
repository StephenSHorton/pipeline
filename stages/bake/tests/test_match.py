"""match.py on a two-colour block whose drawn views hold the true hues and whose paint leans green."""
import io, json, struct, subprocess, sys
from pathlib import Path
import numpy as np
from PIL import Image
HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE), str(HERE / "delight")]
from lane import Mesh  # noqa: E402
from match import CLOSE, FIT, NEAR, apply, fit, fits, lab, linear, render  # noqa: E402
from lane import srgb  # noqa: E402


def block(path, img):
    """a block 1 x 1 x .6, every side showing the whole picture"""
    v, uv, f = [], [], []
    for ax in range(3):
        for s in (-1, 1):
            a, b = [(2, 1), (0, 2), (0, 1)][ax]
            for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                p = [0, 0, 0]; p[ax], p[a], p[b] = s, x, y
                v.append([p[0] * .5, p[1] * .5, p[2] * .3]); uv.append([(x + 1) / 2, (1 - y) / 2])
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
        c, h = render(m, az, 300)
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


def test_strength(tmp_path):
    run(tmp_path); match(tmp_path, "--strength", "0.5")
    o = lab(Mesh(tmp_path / "out.glb").img / 255.)
    assert abs(np.median(o[:, :70, 1]) - -2) < 1.2                             # half way from -5 to 1


def test_only_the_light_end_is_raised():
    """a gain lifts white paint and leaves dark and mid grey paint where it is"""
    grey = np.rint(srgb(linear(np.array([[[20., 0, 0], [50, 0, 0], [70, 0, 0], [85, 0, 0]]]))) * 255).astype(np.uint8)
    still = lambda L: np.zeros((len(L), 2))
    before, after = lab(grey / 255.)[0, :, 0], lab(apply(grey, still, 1.3, 1.) / 255.)[0, :, 0]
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
