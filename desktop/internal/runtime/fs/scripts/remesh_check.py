#!/usr/bin/env python3
"""Say whether AutoRemesher (scripts/quad_remesh.sh) can remesh a model without shredding it.

AutoRemesher rebuilds one closed surface as quads. A model that is many separate pieces (a Build: the AI shape's
parts plus every crafted part) or that already has fewer triangles than the quads asked comes back as a mesh of
thin strips, which paint then paints. So before a remesh, generate.sh asks this script; a model it refuses keeps
its triangles and the job says why.

  remesh_check.py <model.glb> <target-quads>

Prints one line. Exit 0: remesh it. Exit 3: skip it, the line is the plain reason. Exit 1: the model can't be read.

Pieces are counted on the geometry alone (UV and normal seams welded), and only the pieces that together make
COVER of the surface, largest first: the AI shape leaves crumbs that change nothing.
"""
from __future__ import annotations

import argparse
import sys

import numpy as np
import trimesh

COVER = 0.95  # the pieces that make 95% of the surface are the model's parts; the rest are crumbs
MAX_PIECES = 8  # more real pieces than this and AutoRemesher shreds them
SKIP = 3


def measure(mesh: trimesh.Trimesh) -> dict:
    """Faces, every piece, and the main pieces: the fewest, largest first, that make COVER of the surface."""
    geo = trimesh.Trimesh(vertices=np.asarray(mesh.vertices), faces=np.asarray(mesh.faces), process=True)
    faces = len(geo.faces)
    if faces == 0:
        return {"faces": 0, "pieces": 0, "big_pieces": 0, "largest_share": 0.0}
    comps = trimesh.graph.connected_components(geo.face_adjacency, nodes=np.arange(faces), min_len=1)
    area = geo.area_faces
    total = float(area.sum()) or 1.0
    shares = sorted((float(area[c].sum()) / total for c in comps), reverse=True)
    return {
        "faces": faces,
        "pieces": len(comps),
        "big_pieces": int(np.searchsorted(np.cumsum(shares), COVER - 1e-9) + 1),
        "largest_share": shares[0] if shares else 0.0,
    }


def verdict(stats: dict, quads: int) -> tuple[bool, str]:
    """(remesh it, the plain line saying why)."""
    faces, big = stats["faces"], stats["big_pieces"]
    if faces == 0:
        return False, "the model has no faces"
    if big > MAX_PIECES:
        return False, (f"the model is {stats['pieces']} separate pieces ({big} of them real parts), which "
                       f"AutoRemesher shreds into thin strips")
    if faces < quads:
        return False, (f"the model already has only {faces:,} triangles, fewer than the {quads:,} quads asked; "
                       f"remeshing would add strips, not shape")
    return True, f"{faces:,} triangles in {big} piece{'s' if big != 1 else ''}: remesh to {quads:,} quads"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("model")
    ap.add_argument("quads", type=int)
    a = ap.parse_args(argv)
    try:
        mesh = trimesh.load(a.model, force="mesh")
    except Exception as e:  # noqa: BLE001 - any load failure means: can't tell, let the remesh try
        print(f"remesh_check: cannot read {a.model}: {e}", file=sys.stderr)
        return 1
    if not isinstance(mesh, trimesh.Trimesh):
        print(f"remesh_check: {a.model} is not a triangle mesh", file=sys.stderr)
        return 1
    ok, line = verdict(measure(mesh), a.quads)
    print(line)
    return 0 if ok else SKIP


if __name__ == "__main__":
    sys.exit(main())
