#!/usr/bin/env python3
"""The 3D stage's Build step (scripts/forma_build.py): a Forma script that load()s the picked AI mesh version, built
into one model, kept as Build versions that go stale when the mesh version moves. Runs the real bin/forma (built
from forma/ when it is missing); skipped, with the reason, when neither it nor cargo is here."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import factory_http  # noqa: E402
import flow  # noqa: E402
import forma_build  # noqa: E402

FORMA = ROOT / "bin" / "forma"
CAN_BUILD = FORMA.is_file() or bool(shutil.which("cargo"))

RADIO = """# the AI radio and a crafted antenna
body = load("../mesh.glb")
antenna = cyl(0.03, 0.8, segs=12) | move(0.3, 0, 0.9) | mat("steel", color=(0.6, 0.6, 0.65))
"""


def textured_box(path: Path, size: float, colour: tuple[int, int, int]) -> trimesh.Trimesh:
    """An AI-mesh stand-in: a box with UVs and a picture, as Hunyuan's textured meshes are."""
    m = trimesh.creation.box((size, size, size))
    rng = np.random.default_rng(1)
    m.visual = trimesh.visual.TextureVisuals(uv=rng.random((len(m.vertices), 2)), image=Image.new("RGB", (8, 8), colour))
    path.parent.mkdir(parents=True, exist_ok=True)
    m.export(path)
    return m


def glb_json(path: Path) -> dict:
    b = path.read_bytes()
    n = int.from_bytes(b[12:16], "little")
    return json.loads(b[20 : 20 + n])


class OrderTest(unittest.TestCase):
    def test_build_sits_between_the_mesh_and_the_rig(self) -> None:
        stages = flow.STAGES
        self.assertLess(stages.index("mesh"), stages.index("build"))
        self.assertLess(stages.index("build"), stages.index("rig"))
        self.assertLess(stages.index("build"), stages.index("stack"))
        self.assertEqual(flow.UPSTREAM["build"], ("mesh",))
        self.assertEqual(flow.FILES["build"], ("forma/*",))

    def test_the_factory_serves_the_route(self) -> None:
        self.assertIs(factory_http.handle_forma, forma_build.handle)
        self.assertIn("forma", factory_http.factory_features(ROOT))


class ShippedFormaTest(unittest.TestCase):
    """The installed app has no <root>/bin/forma: the host names the forma inside Pipeline.app in PIPELINE_FORMA."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "data"
        self.root.mkdir()
        self.shipped = Path(self._tmp.name) / "Pipeline.app" / "Contents" / "MacOS" / "forma"
        self.shipped.parent.mkdir(parents=True)
        self.shipped.write_text("#!/bin/sh\n")
        self.shipped.chmod(0o755)
        self._env = os.environ.pop("PIPELINE_FORMA", None)

    def tearDown(self) -> None:
        os.environ.pop("PIPELINE_FORMA", None)
        if self._env is not None:
            os.environ["PIPELINE_FORMA"] = self._env
        self._tmp.cleanup()

    def test_without_it_only_bin_forma_counts(self) -> None:
        self.assertFalse(forma_build.has_forma(self.root))
        self.assertEqual(forma_build.forma_bin(self.root), self.root / "bin" / "forma")

    def test_the_shipped_forma_is_used(self) -> None:
        os.environ["PIPELINE_FORMA"] = str(self.shipped)
        self.assertTrue(forma_build.has_forma(self.root))
        self.assertEqual(forma_build.forma_bin(self.root), self.shipped)
        self.assertTrue(factory_http.factory_features(self.root)["forma"])

    def test_a_missing_or_plain_file_is_ignored(self) -> None:
        os.environ["PIPELINE_FORMA"] = str(self.shipped.with_name("gone"))
        self.assertFalse(forma_build.has_forma(self.root))
        self.shipped.chmod(0o644)
        os.environ["PIPELINE_FORMA"] = str(self.shipped)
        self.assertFalse(forma_build.has_forma(self.root))


@unittest.skipUnless(CAN_BUILD, "no bin/forma and no cargo (https://rustup.rs) to build it")
class BuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not FORMA.is_file():
            subprocess.run([str(ROOT / "scripts" / "build_forma.sh")], check=True)

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "bin").mkdir()
        os.symlink(FORMA, self.root / "bin" / "forma")
        self.asset = self.root / "out" / "radio"
        self.ai = textured_box(self.asset / "mesh.glb", 1.0, (200, 30, 30))
        flow.snapshot(self.root, "radio", "mesh")  # mesh t1, picked

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def stage(self, name: str) -> dict:
        return next(s for s in flow.state(self.root, "radio")["stages"] if s["stage"] == name)

    def post(self, script: str, busy: bool = False) -> tuple[int, dict]:
        status, body, _ = forma_build.handle(
            self.root, "POST", "/forma/radio", json.dumps({"script": script}).encode(), busy=lambda stem: busy
        )
        return status, json.loads(body)

    def test_get_offers_a_starter_that_loads_the_picked_mesh(self) -> None:
        status, body, _ = forma_build.handle(self.root, "GET", "/forma/radio", b"")
        got = json.loads(body)
        self.assertEqual(status, 200)
        self.assertFalse(got["saved"])
        self.assertIn('load("../mesh.glb")', got["script"])
        self.assertTrue(got["forma"])
        # The starter builds as it is.
        status, out = self.post(got["script"])
        self.assertEqual(status, 200, out)

    def test_a_build_that_loads_the_ai_mesh_renders_as_one_mesh(self) -> None:
        status, out = self.post(RADIO)
        self.assertEqual(status, 200, out)
        self.assertTrue(out["created"])
        self.assertEqual(out["take"]["id"], "t1")
        self.assertEqual(out["take"]["from"], {"mesh": "t1"})
        here = self.asset / "forma"
        self.assertEqual((here / "model.forma").read_text(), RADIO)
        model = trimesh.load(here / "model.glb", force="scene")
        one = model.to_geometry()  # the whole build as one mesh
        self.assertIsInstance(one, trimesh.Trimesh)
        antenna_tris = out["report"]["parts"]["antenna"]["tris"]
        self.assertEqual(len(one.faces), len(self.ai.faces) + antenna_tris)
        # The AI box (1 m, centred) and the antenna above it (Forma's z up is glTF's y up).
        lo, hi = one.bounds
        self.assertAlmostEqual(float(lo[1]), -0.5, places=3)
        self.assertAlmostEqual(float(hi[1]), 1.3, places=3)
        # The AI mesh keeps its picture; the crafted part has its own material.
        doc = glb_json(here / "model.glb")
        self.assertEqual(len(doc.get("images", [])), 1)
        self.assertIn("steel", [m.get("name") for m in doc["materials"]])
        self.assertTrue((here / "preview.png").is_file())
        self.assertEqual(out["report"]["mesh_take"], "t1")
        self.assertEqual(out["report"]["loads"], ["mesh.glb"])
        self.assertEqual(sorted(out["take"]["files"]), ["forma/build.json", "forma/model.forma", "forma/model.glb", "forma/preview.png"])

    def test_moving_the_picked_mesh_marks_the_build_stale(self) -> None:
        self.assertEqual(self.post(RADIO)[0], 200)
        self.assertEqual(self.stage("build")["stale"], [])
        # A new AI mesh (a remake of the same stem): mesh t2 is picked, the Build was made from t1.
        textured_box(self.asset / "mesh.glb", 2.0, (30, 30, 200))
        flow.snapshot(self.root, "radio", "mesh")
        self.assertEqual(self.stage("mesh")["pick"], "t2")
        self.assertEqual(self.stage("build")["stale"], ["mesh"])
        # Back to t1: fresh again.
        flow.pick(self.root, "radio", "mesh", "t1")
        self.assertEqual(self.stage("build")["stale"], [])
        # On t2, the same script built again is a new version made from t2, and fresh.
        flow.pick(self.root, "radio", "mesh", "t2")
        self.assertEqual(self.stage("build")["stale"], ["mesh"])
        status, out = self.post(RADIO)
        self.assertEqual(status, 200, out)
        self.assertEqual((out["take"]["id"], out["take"]["from"]), ("t2", {"mesh": "t2"}))
        self.assertEqual(self.stage("build")["stale"], [])
        one = trimesh.load(self.asset / "forma" / "model.glb", force="scene").to_geometry()
        self.assertAlmostEqual(float(one.bounds[0][1]), -1.0, places=3)  # the 2 m box it loaded

    def test_the_revise_box_edits_the_script_and_makes_a_new_version(self) -> None:
        self.assertEqual(self.post(RADIO)[0], 200)
        revised = RADIO.replace("cyl(0.03, 0.8", "cyl(0.03, 1.6") + 'knob = sphere(0.08) | move(0.5, -0.4, 0.2) | mat("black", color=(0.05, 0.05, 0.05))\n'
        status, out = self.post(revised)
        self.assertEqual(status, 200, out)
        self.assertEqual((out["take"]["id"], out["created"]), ("t2", True))
        build = self.stage("build")
        self.assertEqual([t["id"] for t in build["takes"]], ["t1", "t2"])
        self.assertEqual(build["pick"], "t2")
        self.assertEqual((self.asset / "forma" / "model.forma").read_text(), revised)
        self.assertIn("knob", out["report"]["parts"])
        # The same script again is no new version.
        status, out = self.post(revised)
        self.assertEqual((status, out["created"], out["take"]["id"]), (200, False, "t2"))
        self.assertEqual(len(self.stage("build")["takes"]), 2)
        # Version 1 can be picked back: its script and model come back.
        flow.pick(self.root, "radio", "build", "t1")
        self.assertEqual((self.asset / "forma" / "model.forma").read_text(), RADIO)

    def test_a_script_that_fails_changes_nothing(self) -> None:
        self.assertEqual(self.post(RADIO)[0], 200)
        before = (self.asset / "forma" / "model.glb").read_bytes()
        status, out = self.post("body = load(\"../mesh.glb\")\nbad = nope(1)\n")
        self.assertEqual(status, 422, out)
        self.assertFalse(out["ok"])
        self.assertTrue(out["error"])
        self.assertEqual((self.asset / "forma" / "model.forma").read_text(), RADIO)
        self.assertEqual((self.asset / "forma" / "model.glb").read_bytes(), before)
        self.assertEqual(sorted(p.name for p in (self.asset / "forma").iterdir()), ["build.json", "model.forma", "model.glb", "preview.png"])
        self.assertEqual(len(self.stage("build")["takes"]), 1)

    def test_a_busy_asset_is_refused(self) -> None:
        status, out = self.post(RADIO, busy=True)
        self.assertEqual(status, 409)
        self.assertTrue(out["busy"])
        self.assertFalse((self.asset / "forma").exists())


if __name__ == "__main__":
    unittest.main()
