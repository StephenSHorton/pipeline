#!/usr/bin/env python3
"""Remesh, paint and rig run on the 3D stage's Build output (horton#1123): shape -> Build -> remesh -> paint -> rig.

A repaint (POST /generate {repaint: true}) takes flow.uses()'s model: the Build's forma/model.glb when a Build version
is picked and made from the AI shape on disk, else the AI shape. It runs generate.sh --mesh <that> --keep-shape, so
mesh.glb (what the Build loads) is never rewritten and the Build stays fresh; the painted result is a new 3D version
made from the Build. generate.sh itself is stood in for (it needs the paint model): the stand-in checks the argv the
factory built and writes what generate.sh writes, the supplied model as the painted one. Runs the real bin/forma
(built from forma/ when it is missing); skipped, with the reason, when neither it nor cargo is here."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import trimesh

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import factory_env  # noqa: E402
import factory_http  # noqa: E402
import flow  # noqa: E402
import forma_build  # noqa: E402
from test_forma_build import FORMA, CAN_BUILD, RADIO, textured_box  # noqa: E402
from test_factory_http import write_picture  # noqa: E402


def faces(path: Path) -> int:
    return len(trimesh.load(path, force="scene").to_geometry().faces)


@unittest.skipUnless(CAN_BUILD, "no bin/forma and no cargo (https://rustup.rs) to build it")
class PaintTheBuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not FORMA.is_file():
            subprocess.run([str(ROOT / "scripts" / "build_forma.sh")], check=True)

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        (self.root / "bin").mkdir()
        os.symlink(FORMA, self.root / "bin" / "forma")
        self.asset = self.root / "out" / "radio"
        self.ai = textured_box(self.asset / "mesh.glb", 1.0, (200, 30, 30))
        write_picture(self.asset / "input.png")
        flow.snapshot(self.root, "radio", "mesh")  # mesh t1: the AI shape, picked
        self.runs: list[list[str]] = []
        self.factory = factory_http.Factory(self.root, generate_runner=self.generate_sh)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def generate_sh(self, spec: dict) -> int:
        """generate.sh's stand-in: the argv the factory would run, then the files a --keep-shape run writes."""
        argv = factory_env.generate_argv(
            self.root, image=Path(spec["image"]), quality=spec["quality"], stem=spec["stem"], poly=spec["poly"],
            mesh=Path(spec["mesh"]) if spec.get("mesh") else None, keep_shape=bool(spec.get("keep_shape")),
            remesh=spec.get("remesh"),
        )
        self.runs.append(argv)
        out = self.root / "out" / spec["stem"]
        supplied = Path(argv[argv.index("--mesh") + 1])
        self.assertIn("--keep-shape", argv)
        # The reduced model beside the shape, and the painted model: the supplied one, every part of it.
        shutil.copy(supplied, out / "mesh_finish.glb")
        shutil.copy(supplied, out / "textured.glb")
        return 0

    def stage(self, name: str) -> dict:
        return next(s for s in flow.state(self.root, "radio")["stages"] if s["stage"] == name)

    def build(self, script: str = RADIO) -> dict:
        status, body, _ = forma_build.handle(self.root, "POST", "/forma/radio", json.dumps({"script": script}).encode())
        out = json.loads(body)
        self.assertEqual(status, 200, out)
        return out

    def repaint(self, **extra) -> dict:
        started = self.factory.start_generate(image="", stem="radio", repaint=True, **extra)
        deadline = time.time() + 10
        job = self.factory._snapshot() or {}
        while time.time() < deadline and job.get("state") == "running":
            time.sleep(0.02)
            job = self.factory._snapshot() or {}
        self.assertEqual(job.get("state"), "ok", job)
        self.assertEqual(job.get("job_id"), started["job_id"])
        return job

    # done-when 1 and 3
    def test_painting_an_asset_with_a_build_paints_the_build_and_keeps_it_fresh(self) -> None:
        built = self.build()
        antenna = built["report"]["parts"]["antenna"]["tris"]
        shape_before = (self.asset / "mesh.glb").read_bytes()
        use = flow.uses(self.root, "radio")
        self.assertEqual((use["source"], use["paint"], use["build"], use["painted"]), ("build", "forma/model.glb", "t1", False))

        self.repaint()
        argv = self.runs[-1]
        # The Build's model, crafted parts included, is what is painted; the AI shape is kept as it is.
        self.assertEqual(argv[argv.index("--mesh") + 1], str(self.asset / "forma" / "model.glb"))
        self.assertEqual(argv[argv.index("--quality") + 1], "textured")
        self.assertEqual(faces(self.asset / "textured.glb"), len(self.ai.faces) + antenna)
        self.assertEqual((self.asset / "mesh.glb").read_bytes(), shape_before)

        # The painted result is a new 3D version, made from the Build, and picked.
        mesh = self.stage("mesh")
        self.assertEqual([t["id"] for t in mesh["takes"]], ["t1", "t2"])
        self.assertEqual(mesh["pick"], "t2")
        self.assertEqual(mesh["takes"][1]["from"], {"concept": "t1", "build": "t1"})
        self.assertIn("textured.glb", mesh["takes"][1]["files"])
        self.assertIn("build", mesh["upstream"])
        self.assertEqual(mesh["stale"], [])
        # The Build it came from does not read as stale: the 3D version moved, the AI shape did not.
        self.assertEqual(self.stage("build")["stale"], [])
        self.assertEqual(self.stage("build")["pick"], "t1")
        use = flow.uses(self.root, "radio")
        self.assertEqual((use["source"], use["painted"]), ("build", True))

        # Picking the unpainted 3D version back keeps the Build fresh too (same shape).
        flow.pick(self.root, "radio", "mesh", "t1")
        self.assertEqual(self.stage("build")["stale"], [])
        self.assertFalse(flow.uses(self.root, "radio")["painted"])
        flow.pick(self.root, "radio", "mesh", "t2")

        # A new Build version: now the painted 3D version is the one out of date, not the Build.
        self.build(RADIO + 'knob = sphere(0.08) | move(0.5, -0.4, 0.2) | mat("black", color=(0.05, 0.05, 0.05))\n')
        self.assertEqual(self.stage("build")["stale"], [])
        self.assertEqual(self.stage("mesh")["stale"], ["build"])
        self.assertFalse(flow.uses(self.root, "radio")["painted"])

    # done-when 2: remesh
    def test_remesh_takes_the_build_when_one_is_picked(self) -> None:
        self.build()
        self.repaint(remesh=4000)
        argv = self.runs[-1]
        self.assertEqual(argv[argv.index("--remesh") + 1], "4000")
        self.assertEqual(argv[argv.index("--mesh") + 1], str(self.asset / "forma" / "model.glb"))

    # done-when 2: the bare AI mesh when there is no Build
    def test_with_no_build_paint_and_remesh_take_the_ai_shape(self) -> None:
        use = flow.uses(self.root, "radio")
        self.assertEqual((use["source"], use["paint"], use["build"], use["why"]), ("mesh", "mesh.glb", None, ""))
        self.repaint(remesh=4000)
        argv = self.runs[-1]
        self.assertEqual(argv[argv.index("--mesh") + 1], str(self.asset / "mesh.glb"))
        self.assertEqual(argv[argv.index("--remesh") + 1], "4000")
        mesh = self.stage("mesh")
        self.assertEqual(mesh["takes"][-1]["from"], {"concept": "t1"})
        self.assertEqual(mesh["upstream"], ["concept"])
        self.assertEqual(flow.rig_from(self.root, "radio"), ("mesh",))

    # done-when 2: a Build made from another AI shape is not used
    def test_a_stale_build_is_not_painted(self) -> None:
        self.build()
        textured_box(self.asset / "mesh.glb", 2.0, (30, 30, 200))  # a new AI shape
        flow.snapshot(self.root, "radio", "mesh")
        self.assertEqual(self.stage("build")["stale"], ["mesh"])
        use = flow.uses(self.root, "radio")
        self.assertEqual((use["source"], use["paint"], use["why"], use["build"]), ("mesh", "mesh.glb", "stale", "t1"))
        self.repaint()
        self.assertEqual(self.runs[-1][self.runs[-1].index("--mesh") + 1], str(self.asset / "mesh.glb"))

    # done-when 2: rig
    def test_the_rig_takes_the_painted_build(self) -> None:
        started: list[tuple] = []
        self.factory._start_rig_job = lambda stem, kind, argv, log, **extra: started.append((argv, extra)) or {"ok": True}
        # No Build: the rig is made from the 3D version alone, as before.
        self.factory.start_rig("radio", {})
        self.assertEqual(started[-1][1]["made_from"], ["mesh"])
        self.build()
        self.repaint()
        self.factory.start_rig("radio", {})
        argv, extra = started[-1]
        self.assertNotIn("--source", argv)  # rig.py's own pick: psx, textured_photo, then textured
        rigged = next(self.asset / n for n in ("psx.glb", "textured_photo.glb", "textured.glb") if (self.asset / n).is_file())
        self.assertEqual(rigged.name, "textured.glb")
        self.assertEqual(faces(rigged), faces(self.asset / "forma" / "model.glb"))  # the Build, crafted parts and all
        self.assertEqual(extra["made_from"], ["mesh", "build"])
        # A rig version saved now records the Build, and reads as stale when a new Build is made.
        shutil.copy(rigged, self.asset / "rigged.glb")
        flow.autosave(self.root, "radio", ("rig",), made_from=tuple(extra["made_from"]))
        self.assertEqual(self.stage("rig")["takes"][-1]["from"], {"mesh": "t2", "build": "t1"})
        self.build(RADIO.replace("0.8", "1.2"))
        self.assertIn("build", self.stage("rig")["stale"])

    def test_the_rig_takes_an_unpainted_build_as_built(self) -> None:
        started: list[tuple] = []
        self.factory._start_rig_job = lambda stem, kind, argv, log, **extra: started.append((argv, extra)) or {"ok": True}
        built = self.build()
        use = flow.uses(self.root, "radio")
        self.assertEqual((use["source"], use["painted"], use["rig"]), ("build", False, "build"))
        self.factory.start_rig("radio", {})
        argv, extra = started[-1]
        self.assertEqual(argv[argv.index("--source") + 1], forma_build.RIG_MODEL)
        self.assertEqual(extra["made_from"], ["mesh", "build"])
        joined = self.asset / forma_build.RIG_MODEL
        # One mesh, one primitive (all rig.py reads), holding every part of the Build.
        doc = json.loads(joined.read_bytes()[20 : 20 + int.from_bytes(joined.read_bytes()[12:16], "little")])
        self.assertEqual([len(m["primitives"]) for m in doc["meshes"]], [1])
        self.assertEqual(faces(joined), len(self.ai.faces) + built["report"]["parts"]["antenna"]["tris"])
        # Each part keeps its look: the AI box its picture's red (times its material's 0.4 grey, as glTF shows it),
        # the antenna its steel grey.
        one = trimesh.load(joined, force="mesh")
        img = one.visual.material.baseColorTexture.convert("RGB")
        texel = lambda uv: img.getpixel((min(img.width - 1, int(uv[0] * img.width)), min(img.height - 1, int((1 - uv[1]) * img.height))))
        lowest = one.vertices[:, 1].argmin()  # on the box
        highest = one.vertices[:, 1].argmax()  # the antenna's top
        self.assertEqual(texel(one.visual.uv[lowest]), (80, 12, 12))
        r, g, b = texel(one.visual.uv[highest])
        self.assertTrue(abs(r - g) < 12 and abs(g - b) < 20 and r > 120, (r, g, b))
        # It is not part of any version, and is made again only when the Build's model changes.
        self.assertNotIn(forma_build.RIG_MODEL, sum((s["files"] for s in flow.state(self.root, "radio")["stages"]), []))
        before = joined.stat().st_mtime_ns
        self.factory.start_rig("radio", {})
        self.assertEqual(joined.stat().st_mtime_ns, before)
        # Once the Build is painted, the rig takes the painted model again.
        self.repaint()
        self.assertEqual(flow.uses(self.root, "radio")["rig"], "painted")
        self.factory.start_rig("radio", {})
        self.assertNotIn("--source", started[-1][0])

    def test_the_rig_takes_the_picked_build_version_after_switching(self) -> None:
        started: list[tuple] = []
        self.factory._start_rig_job = lambda stem, kind, argv, log, **extra: started.append((argv, extra)) or {"ok": True}
        joined = self.asset / forma_build.RIG_MODEL
        one = self.build()  # Build version 1: box and antenna
        self.factory.start_rig("radio", {})
        v1 = faces(joined)
        self.assertEqual(v1, len(self.ai.faces) + one["report"]["parts"]["antenna"]["tris"])
        two = self.build(RADIO + 'knob = sphere(0.08) | move(0.5, -0.4, 0.2) | mat("black", color=(0.05, 0.05, 0.05))\n')
        self.factory.start_rig("radio", {})
        v2 = faces(joined)
        self.assertEqual(v2, v1 + two["report"]["parts"]["knob"]["tris"])
        # Version 1 picked back: its model returns with its own, older file time; the rig must take it, not version 2.
        flow.pick(self.root, "radio", "build", "t1")
        self.factory.start_rig("radio", {})
        self.assertEqual(faces(joined), v1)
        self.assertEqual(started[-1][0][started[-1][0].index("--source") + 1], forma_build.RIG_MODEL)
        flow.pick(self.root, "radio", "build", "t2")
        self.factory.start_rig("radio", {})
        self.assertEqual(faces(joined), v2)

    def test_repaint_is_refused_without_a_model_or_with_its_own_mesh(self) -> None:
        with self.assertRaises(ValueError):
            self.factory.start_generate(image="", stem="radio", repaint=True, mesh="out/radio/mesh.glb")
        with self.assertRaises(ValueError):
            self.factory.start_generate(image="", repaint=True)
        with self.assertRaises(ValueError):
            self.factory.start_generate(image="", stem="radio", repaint=True, remesh=5)
        (self.root / "out" / "empty").mkdir()
        write_picture(self.root / "out" / "empty" / "input.png")
        with self.assertRaises(ValueError):
            self.factory.start_generate(image="", stem="empty", repaint=True)

    def test_the_route_passes_repaint_and_remesh(self) -> None:
        self.build()
        status, body, _ = factory_http.dispatch(
            self.factory, "POST", "/generate", {}, b'{"stem": "radio", "repaint": true, "remesh": 3000}')
        self.assertEqual(status, 202, body)
        deadline = time.time() + 10
        while time.time() < deadline and (self.factory._snapshot() or {}).get("state") == "running":
            time.sleep(0.02)
        argv = self.runs[-1]
        self.assertEqual(argv[argv.index("--remesh") + 1], "3000")
        self.assertEqual(argv[argv.index("--mesh") + 1], str(self.asset / "forma" / "model.glb"))
        status, body, _ = factory_http.dispatch(self.factory, "POST", "/generate", {}, b'{"stem": "radio", "repaint": "maybe"}')
        self.assertEqual(status, 400, body)


class KeepShapeArgvTest(unittest.TestCase):
    def test_generate_argv_says_keep_shape_and_remesh(self) -> None:
        argv = factory_env.generate_argv(Path("/r"), image=Path("/r/a.png"), quality="textured", stem="a", poly="medium",
                                         mesh=Path("/r/out/a/forma/model.glb"), keep_shape=True, remesh=4000)
        self.assertEqual(argv[argv.index("--mesh") + 1], "/r/out/a/forma/model.glb")
        self.assertIn("--keep-shape", argv)
        self.assertEqual(argv[argv.index("--remesh") + 1], "4000")
        plain = factory_env.generate_argv(Path("/r"), image=Path("/r/a.png"), quality="stack", stem="a", poly="medium")
        self.assertNotIn("--keep-shape", plain)
        self.assertNotIn("--remesh", plain)

    def test_generate_sh_refuses_keep_shape_without_a_mesh(self) -> None:
        r = subprocess.run(["bash", str(ROOT / "scripts" / "generate.sh"), "--image", "x.png", "--keep-shape"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn("--keep-shape needs --mesh", r.stderr)


if __name__ == "__main__":
    unittest.main()
