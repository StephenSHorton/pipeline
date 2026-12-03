#!/usr/bin/env python3
"""bin/forma, Pipeline's Forma fork (forma/): built from the repo's own crate, its Rust tests, and the
CLI end to end with trimesh reading what it writes. Skipped, with the reason, when cargo is missing."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "forma"
sys.path.insert(0, str(ROOT / "scripts"))

import sprite_stack  # noqa: E402

CARGO = shutil.which("cargo")

KIT = """# warehouse kit: three props, each its own object
object pallet {
  for i in range(5) {
    slat_{i} = box(1.2, 0.14, 0.03) | move(0, -0.4 + i * 0.2, 0.12) | mat("wood", color=(0.55, 0.38, 0.2))
  }
  for i in range(3) { block_{i} = box(1.2, 0.1, 0.1) | move(0, -0.4 + i * 0.4, 0.05) }
}
object crate { crate_box = box(0.6, 0.6, 0.5) | move(2, 0, 0.25) | mat("card", color=(0.7, 0.55, 0.35)) }
object barrel {
  barrel_body = cyl(0.3, 0.9, segs=24) | move(-2, 0, 0.45) | mat("steel", color=(0.2, 0.35, 0.6))
  hoop = torus(0.31, 0.02) | move(-2, 0, 0.6)
}
"""


@unittest.skipUnless(CARGO, "cargo is not installed (https://rustup.rs): bin/forma cannot be built here")
class FormaTests(unittest.TestCase):
    forma: Path

    @classmethod
    def setUpClass(cls) -> None:
        subprocess.run(
            [CARGO, "build", "--release", "--locked", "--manifest-path", str(CRATE / "Cargo.toml"), "--bin", "forma"],
            check=True,
        )
        cls.forma = CRATE / "target" / "release" / "forma"

    def run_forma(self, script: str, *args: str, cwd: Path) -> subprocess.CompletedProcess:
        path = cwd / "model.forma"
        path.write_text(script)
        return subprocess.run([str(self.forma), "eval", str(path), *args], capture_output=True, text=True, cwd=cwd)

    def test_crate_tests_pass(self) -> None:
        r = subprocess.run(
            [CARGO, "test", "--release", "--locked", "--manifest-path", str(CRATE / "Cargo.toml")],
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 0, r.stdout[-4000:] + r.stderr[-4000:])

    def test_build_script_puts_forma_in_bin(self) -> None:
        r = subprocess.run([str(ROOT / "scripts" / "build_forma.sh")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = subprocess.run([str(ROOT / "bin" / "forma"), "version"], capture_output=True, text=True)
        self.assertIn("pipeline", out.stdout)

    def test_notice_carries_formas_mit_notice(self) -> None:
        notice = (ROOT / "NOTICE").read_text()
        self.assertIn("https://github.com/wrong-nebula/forma", notice)
        self.assertIn("Copyright (c) 2026 wrong-nebula", notice)
        self.assertIn("53bfeb4", notice)
        self.assertIn("MIT License", (CRATE / "LICENSE").read_text())

    def test_kit_objects_each_export_alone(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            r = self.run_forma(KIT, "--objects", str(d / "objects"), cwd=d)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            files = sorted(p.name for p in (d / "objects").glob("*.glb"))
            self.assertEqual(files, ["barrel.glb", "crate.glb", "pallet.glb"])
            want = {
                "pallet": {f"slat_{i}" for i in range(5)} | {f"block_{i}" for i in range(3)},
                "crate": {"crate_box"},
                "barrel": {"barrel_body", "hoop"},
            }
            for name, parts in want.items():
                scene = trimesh.load(d / "objects" / f"{name}.glb", force="scene")
                nodes = {n for n in scene.graph.nodes_geometry}
                self.assertEqual(nodes, parts, name)
            # Each file holds only its own prop: the crate sits at x = 2 +- 0.3, the barrel at x = -2.
            crate = trimesh.load(d / "objects" / "crate.glb", force="mesh")
            self.assertTrue(np.allclose(crate.bounds[:, 0], [1.7, 2.3], atol=1e-4), crate.bounds)

    def test_scene_colours_survive_trimesh_concatenate(self) -> None:
        # The sprite stack's loader (trimesh concatenate) went all white when one part had no mat().
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            script = 'body = box(1, 1, 1) | mat("red", color=(1, 0, 0))\nknob = cyl(0.2, 0.3, at=(0, 0, 1))\n'
            r = self.run_forma(script, "--scene", "--out", str(d / "s.glb"), cwd=d)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            mesh = sprite_stack._as_mesh(trimesh.load(d / "s.glb", force="mesh"))
            tex, _, _ = sprite_stack._albedo(mesh)
            px = np.asarray(tex)[..., :3].reshape(-1, 3).astype(int)
            red = (px[:, 0] > 180) & (px[:, 1] < 80) & (px[:, 2] < 80)
            # The default material is a light blue-grey: not white, not red.
            grey = (px.min(axis=1) > 120) & (px.max(axis=1) < 250) & (np.ptp(px, axis=1) < 40)
            self.assertTrue(red.any(), "the red part keeps its colour")
            self.assertTrue(grey.any(), "the part with no mat() is the default grey, not white")

    def test_loop_makes_repeated_parts_from_the_cli(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            script = "for i in range(6) {\n  post_{i} = box(0.1, 0.1, 1) | move(i * 2, 0, 0.5)\n}\n"
            r = self.run_forma(script, "--scene", "--out", str(d / "fence.glb"), cwd=d)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            scene = trimesh.load(d / "fence.glb", force="scene")
            self.assertEqual(sorted(scene.graph.nodes_geometry), [f"post_{i}" for i in range(6)])
            xs = sorted(round(float(g.bounds[:, 0].mean()), 4) for g in scene.dump())
            self.assertEqual(xs, [0.0, 2.0, 4.0, 6.0, 8.0, 10.0])

    def test_budget_caps_output_and_refuses_when_it_cannot(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            script = 'ball = sphere(1, segs=64) | mat("red", color=(1, 0, 0))\nbase = cyl(1, 0.2, segs=64, at=(0, 0, -1.2))\n'
            r = self.run_forma(script, "--scene", "--out", str(d / "b.glb"), "--budget", "1500", cwd=d)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            tris = sum(len(g.faces) for g in trimesh.load(d / "b.glb", force="scene").dump())
            self.assertLessEqual(tris, 1500)
            self.assertGreater(tris, 500)
            # Too small to reach: exit 4 and nothing written.
            r = self.run_forma(script, "--scene", "--out", str(d / "none.glb"), "--budget", "10", cwd=d)
            self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
            self.assertIn("over the triangle budget", r.stderr)
            self.assertFalse((d / "none.glb").exists())

    def test_render_writes_every_part(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            r = self.run_forma(KIT, "--render", str(d / "kit.png"), cwd=d)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertGreater((d / "kit.png").stat().st_size, 2000)


if __name__ == "__main__":
    unittest.main()
