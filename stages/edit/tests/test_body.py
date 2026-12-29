"""Reading a four-legged animal's joints from its mesh (body.py) where the few vertices of a cut mislead."""
from __future__ import annotations

import sys
from pathlib import Path

EDIT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(EDIT), str(EDIT / "tests")]
import body as B  # noqa: E402
import mesh as M  # noqa: E402
import quadruped as QD  # noqa: E402


def test_a_leg_with_a_bit_of_chest_at_its_top_keeps_its_elbow_in_the_leg():
    """The few vertices near a leg's top may be the chest's: the elbow stays over its own leg, as the other one does (D72)."""
    g = QD.blocks()
    g[5:8, 7:10, 29:32] = True             # a flap of chest hangs against the inside of the left leg (8 to 10)
    b = B.read(M.from_arrays(*QD.surface(g)), "a dog")
    l, r = b.legs["front_l"], b.legs["front_r"]
    mid = 0.5 * (l.joints["toe"][0] + r.joints["toe"][0])
    out = [abs(L.joints["knee"][0] - mid) for L in (l, r)]
    assert abs(out[0] - out[1]) < 0.6 * QD.CELL, out
    assert abs(l.joints["knee"][1] - r.joints["knee"][1]) < QD.CELL
