"""stages/generate/clean.py: hard alpha, edge colours, key lean, the fringe check."""
from __future__ import annotations

import numpy as np

import clean
import meshes

MAGENTA = (255, 0, 255)
GREY = (200, 200, 200)


def near_key(img: np.ndarray, key, lab=12.0) -> int:
    on = img[..., 3] == 255
    d = np.linalg.norm(clean.to_lab(img[..., :3]) - clean.to_lab(np.array(key, float)[None])[0], axis=-1)
    return int((on & (d < lab)).sum())


def leans_to_key(img: np.ndarray) -> int:
    on = img[..., 3] >= 128
    r, g, b = (img[..., k].astype(int) for k in range(3))
    return int((on & (r > g + 40) & (r > 90)).sum())  # blue square: red only comes from the magenta fringe


def test_soft_magenta_fringe_is_gone():
    src = meshes.fringed_square()
    assert leans_to_key(src) > 100, "the test picture has a fringe to remove"
    out, info = clean.clean(src, MAGENTA)
    assert set(np.unique(out[..., 3])) == {0, 255}, "hard alpha"
    assert (out[out[..., 3] == 0, :3] == 0).all(), "colour zeroed where transparent"
    assert leans_to_key(out) == 0 and near_key(out, MAGENTA) == 0
    assert info["fringe_left"] == 0 and info["warn"] is None and info["edge_fixed"] > 0


def test_premultiplied_cut_is_divided_first():
    out, _ = clean.clean(meshes.fringed_square(premultiplied=True), MAGENTA, premultiplied=True)
    inside = out[40:56, 40:56, :3].reshape(-1, 3)
    assert (abs(inside.astype(int) - (30, 60, 200)) <= 2).all()


def test_grey_ground_has_no_lean():
    src = meshes.fringed_square(key=GREY)
    out, info = clean.clean(src, GREY)
    assert info["lean"]["skipped"] == "no key hue" and info["lean"]["pixels"] == 0


def test_lean_keeps_a_key_coloured_subject():
    """A pink subject on magenta: past half of the subject leaning to the key, it is the subject's own colour."""
    src = meshes.fringed_square(colour=(230, 40, 200))
    out, info = clean.clean(src, MAGENTA)
    assert info["lean"]["skipped"] == "subject is key-coloured"
    assert info["fringe_left"] == 0, "the colour covers the inside, so it is not called a fringe"


def test_lean_takes_the_key_out_inside():
    """The comb speck: key colour showing through inside the subject, far from any edge."""
    src = meshes.fringed_square()
    src[44:50, 44:50, :3] = (200, 40, 200)
    out, info = clean.clean(src, MAGENTA)
    assert info["lean"]["pixels"] >= 36 and leans_to_key(out) == 0


def test_fringe_left_is_warned():
    """A bar too thin to have an inside (nothing 4 px in to take colours from), in the ground colour."""
    img = np.zeros((96, 96, 4), np.uint8)
    img[40:46, 10:80] = (*GREY, 255)
    _, info = clean.clean(img, GREY)
    assert info["fringe_left"] > 0 and info["warn"].startswith("fringe colour left")


def test_ground_of_a_picture():
    opaque = np.zeros((40, 40, 4), np.uint8) + np.uint8([210, 2, 181, 255])
    assert clean.ground_of(opaque) == ((210, 2, 181), "border median")
    cut = meshes.fringed_square()
    g, why = clean.ground_of(cut)
    assert why.startswith("faint edge") and g[0] > 150 and g[2] > 150 and g[1] < 80
    assert clean.ground_of(np.zeros((40, 40, 4), np.uint8))[0] is None


def test_parse_colour():
    assert clean.parse_colour("#C8C8C8") == (200, 200, 200) == clean.parse_colour("200,200,200")
    assert clean.hex_colour((200, 0, 255)) == "#C800FF"


def test_a_grey_ground_with_a_trace_of_green_takes_no_green():
    """A drawn studio grey is seldom exactly neutral: #B5B6B3 took all the moss off a stone golem (D75)."""
    img = np.zeros((40, 40, 4), np.uint8)
    img[5:35, 5:35] = (130, 128, 126, 255)
    img[12:20, 12:28] = (86, 116, 40, 255)  # moss
    for ground in ((181, 182, 179), (194, 196, 194), (183, 184, 178), (190, 199, 201)):
        out, info = clean.clean(img, ground)
        assert info["lean"]["pixels"] == 0 and (out[12:20, 12:28, :3] == (86, 116, 40)).all(), ground
    _, info = clean.clean(img, (95, 150, 20))  # a real green key still leans on it
    assert info["lean"]["pixels"] > 0
