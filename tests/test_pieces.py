"""stages/common/pieces.py: a separate part of the source is fine in the cut, a part that came apart is not."""
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path += [str(ROOT / "stages/common"), str(ROOT / "stages/generate/tests")]
import meshes  # noqa: E402
from pieces import cut_loose, labels  # noqa: E402

LEFT, RIGHT = meshes.box((0.2, 1, 0.2), (-0.5, 0.5, 0)), meshes.box((0.2, 1, 0.2), (0.5, 0.5, 0))


def loose(cut, src):
    P, F = cut
    return cut_loose(P, F, labels(P, F)[F[:, 0]], *src)


def test_two_posts_that_never_touched_are_real_parts():
    assert loose(meshes.join(LEFT, RIGHT), meshes.join(LEFT, RIGHT)) == 0


def test_a_part_cut_off_the_body_is_not():
    # one skin: a wide box whose middle the cut lost
    P, F = meshes.box((1.2, 1, 0.2), (0, 0.5, 0), n=24)
    mid = P[F].mean(1)
    assert loose((P, F[np.abs(mid[:, 0]) > 0.3]), (P, F)) == 1


def test_a_chip_is_not_a_part_even_when_the_source_has_it():
    both = meshes.join(LEFT, meshes.box((0.03, 0.03, 0.03), (0.5, 0.5, 0)))
    assert loose(both, both) == 1
