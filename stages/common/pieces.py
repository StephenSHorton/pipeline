"""Is a loose piece of a cut a real part of its own, or did something come apart?

A gate hung between two posts is two things: the far post touches nothing. Its cut rightly has two pieces. A wheel that the
reducer cut off its axle also makes a second piece, and that is damage. The dense source tells them apart: a real part
was already separate there. Each piece of the cut is matched to the source by the nearest source points; pieces that come
from different connected parts of the source are real, pieces from the same one were cut loose.

A piece under SMALL of the cut's surface is never a part, wherever it came from: that is a chip in the air. A tree is the
exception (stages/common/kinds.py): its canopy cut down leaves small chips among the leaves (an oak at 1,106 triangles:
19 of them, 1.4% of the surface together), where they read as leaves. `chips` is the share of the surface the chips may
have together; more than that, and every chip counts again."""
import numpy as np

SMALL = 0.02  # of the cut's surface. The gate's free post is 0.20; the chips this keeps failing were four triangles each
MOST = 0.8    # of a piece's points must come from one connected part of the source


def labels(P, F):
    """(a connected-part number per vertex, joined where positions are the same; the welded triangles)"""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    _, w = np.unique(P, axis=0, return_inverse=True)
    w = w.ravel()
    t = w[F]
    e = np.concatenate([t[:, :2], t[:, 1:]])
    n = int(w.max()) + 1
    _, l = connected_components(coo_matrix((np.ones(len(e), np.int8), (e[:, 0], e[:, 1])), (n, n)), directed=False)
    return l[w]


def area(P, F):
    return np.linalg.norm(np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]]), axis=1) / 2


def cut_loose(cut_P, cut_F, piece, src_P, src_F, chips: float = 0.0) -> int:
    """How many pieces of the cut (`piece`: its number per triangle) are not separate parts of the source. 0: all real.
    chips: the share of the cut's surface that chips (pieces under SMALL) may have together and not count."""
    from scipy.spatial import cKDTree
    of = labels(src_P, src_F)
    tree = cKDTree(src_P)
    a = area(cut_P, cut_F)
    seen, bad, small = set(), 0, []
    for p in sorted(set(piece.tolist()), key=lambda q: -a[piece == q].sum()):
        f = cut_F[piece == p]
        if a[piece == p].sum() < SMALL * a.sum():
            small.append(a[piece == p].sum() / a.sum())
            continue
        at = np.concatenate([cut_P[f].reshape(-1, 3), cut_P[f].mean(1)])
        n, c = np.unique(of[tree.query(at)[1]], return_counts=True)
        home = int(n[c.argmax()])
        if c.max() < MOST * c.sum() or home in seen:
            bad += 1
        seen.add(home)
    return bad + (0 if sum(small) <= chips else len(small))
