#!/usr/bin/env python3
"""remesh_check.py: the pre-check generate.sh runs before AutoRemesher (scripts/quad_remesh.sh)."""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import remesh_check  # noqa: E402


def build_like(pieces: int = 110) -> trimesh.Trimesh:
    """A Build: many separate low-poly parts (the wheelbarrow was 110 pieces, about 2,200 faces)."""
    parts = []
    for i in range(pieces):
        box = trimesh.creation.box(extents=(0.1, 0.1, 0.4 + 0.01 * (i % 7)))
        box.apply_translation([(i % 11) * 0.3, (i // 11) * 0.3, 0])
        parts.append(box)
    return trimesh.util.concatenate(parts)


def dense_shape() -> trimesh.Trimesh:
    """A dense single-piece AI shape, plus a few crumbs the shape model leaves."""
    body = trimesh.creation.icosphere(subdivisions=6)  # 81,920 faces
    crumbs = [trimesh.creation.icosphere(subdivisions=1, radius=0.01).apply_translation([2 + i, 0, 0])
              for i in range(5)]
    return trimesh.util.concatenate([body, *crumbs])


class VerdictTests(unittest.TestCase):
    def test_build_of_many_pieces_is_skipped(self) -> None:
        stats = remesh_check.measure(build_like())
        self.assertEqual(stats["pieces"], 110)
        ok, why = remesh_check.verdict(stats, 4000)
        self.assertFalse(ok)
        self.assertIn("110 separate pieces", why)

    def test_low_poly_single_piece_is_skipped(self) -> None:
        stats = remesh_check.measure(trimesh.creation.icosphere(subdivisions=3))  # 1,280 faces
        ok, why = remesh_check.verdict(stats, 4000)
        self.assertFalse(ok)
        self.assertIn("1,280 triangles", why)
        self.assertIn("4,000 quads", why)

    def test_dense_single_piece_still_remeshes(self) -> None:
        stats = remesh_check.measure(dense_shape())
        self.assertEqual(stats["big_pieces"], 1)  # the crumbs are under 5% of the surface
        ok, _ = remesh_check.verdict(stats, 4000)
        self.assertTrue(ok)
        ok, _ = remesh_check.verdict(stats, 12000)  # quad_remesh.sh's default
        self.assertTrue(ok)

    def test_uv_seams_do_not_count_as_pieces(self) -> None:
        # A textured mesh splits its vertices along UV seams; the pieces are counted on the welded geometry.
        sphere = trimesh.creation.icosphere(subdivisions=5)
        split = trimesh.Trimesh(vertices=sphere.vertices[sphere.faces].reshape(-1, 3),
                                faces=np.arange(len(sphere.faces) * 3).reshape(-1, 3), process=False)
        self.assertEqual(remesh_check.measure(split)["big_pieces"], 1)

    def test_a_few_parts_still_remesh(self) -> None:
        stats = remesh_check.measure(trimesh.util.concatenate([
            trimesh.creation.icosphere(subdivisions=5).apply_translation([3 * i, 0, 0]) for i in range(4)]))
        self.assertTrue(remesh_check.verdict(stats, 4000)[0])


class CliTests(unittest.TestCase):
    def run_check(self, mesh: trimesh.Trimesh, quads: int) -> subprocess.CompletedProcess:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model.glb"
            mesh.export(path)
            return subprocess.run([sys.executable, str(ROOT / "scripts/remesh_check.py"), str(path), str(quads)],
                                  capture_output=True, text=True)

    def test_skip_exits_3_with_the_reason(self) -> None:
        r = self.run_check(build_like(), 4000)
        self.assertEqual(r.returncode, remesh_check.SKIP)
        self.assertIn("separate pieces", r.stdout)

    def test_ok_exits_0(self) -> None:
        r = self.run_check(dense_shape(), 4000)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_unreadable_exits_1(self) -> None:
        r = subprocess.run([sys.executable, str(ROOT / "scripts/remesh_check.py"), "/nonexistent.glb", "4000"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)


class GenerateWiringTests(unittest.TestCase):
    def test_generate_asks_the_check_before_autoremesher(self) -> None:
        text = (ROOT / "scripts/generate.sh").read_text()
        check = text.index("remesh_check.py")
        remesh = text.index('quad_remesh.sh" "$LOD"')
        self.assertLess(check, remesh)
        self.assertRegex(text, re.escape('degrade remesh skipped "quad remesh skipped: $REMESH_WHY'))


if __name__ == "__main__":
    unittest.main()
