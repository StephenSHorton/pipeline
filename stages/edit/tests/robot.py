"""A made-up blocky robot for the tests of stiff parts (D70): one closed surface of voxels standing square, its arms held out level,
each square face with texels of its own, painted in a grain so that copied paint can be told. No asset from anyone."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import quadruped as QD  # noqa: E402
import textured as TX  # noqa: E402

SIZE, FACE = 512, 6            # texels: the texture, and one square face
C = QD.CELL
BONES = [("root", None, (0, 0, 0), (0, 3, 0)), ("torso", "root", (0, 20, 0), (0, 36, 0)), ("head", "torso", (0, 37, 0), (0, 44, 0))]
for s, x in (("l", 1), ("r", -1)):
    BONES += [(f"upper_arm_{s}", "torso", (x * 7, 33, 0), (x * 14, 33, 0)), (f"forearm_{s}", f"upper_arm_{s}", (x * 14, 33, 0), (x * 22, 33, 0)),
              (f"thigh_{s}", "torso", (x * 3, 19, 0), (x * 3, 10, 0)), (f"shin_{s}", f"thigh_{s}", (x * 3, 10, 0), (x * 3, 3, 0)),
              (f"foot_{s}", f"shin_{s}", (x * 3, 3, 0), (x * 3, 0, 0))]
JOINTS = [b[0] for b in BONES[2:]]


def blocks() -> np.ndarray:
    g = np.zeros((44, 45, 12), bool)
    g[16:28, 20:36, 2:10] = True                  # torso
    g[20:24, 36:38, 4:8] = True                   # neck
    g[19:25, 38:45, 3:9] = True                   # head
    for a, z in ((0, 16), (28, 44)):              # arms, held out level
        g[a:z, 31:35, 4:8] = True
    for a in (17, 23):                            # legs, and feet that stand out in front
        g[a:a + 4, 0:20, 4:8] = True
        g[a:a + 4, 0:2, 4:12] = True
    return g


def build(path: Path) -> Path:
    P, F = QD.surface(blocks())
    P = P.astype(np.float64)
    n, row = len(P) // 4, SIZE // FACE
    i = np.arange(n)
    at = np.c_[i % row, i // row] * FACE
    uv = ((at[:, None] + np.array([[0, FACE], [FACE, FACE], [FACE, 0], [0, 0]])) / SIZE).reshape(-1, 2)
    grain = np.random.default_rng(1).integers(0, 5, (SIZE, SIZE, 1)) * 8
    base = np.clip(np.array([112, 116, 120]) + grain, 0, 255).astype(np.uint8)
    return TX.finish(path, P, F, uv, base, "robot")


def master(folder: Path) -> Path:
    return TX.master(folder, build, "robot")


def rig(w, only=None) -> None:
    for name, parent, head, tail in BONES:
        w.ok("bone_add", name=name, **({"parent": parent} if parent else {}), head=[v * C for v in head], tail=[v * C for v in tail])
