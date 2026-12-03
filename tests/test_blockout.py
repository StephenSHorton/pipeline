#!/usr/bin/env python3
"""A Forma blockout that guides the concept drawing (scripts/blockout.py): the script, forma's render and the guide
picture cut from it, saved as a concept take; and POST /2d/draw {"guide": "blockout"} drawing from it. Runs the real
bin/forma (built from forma/ when it is missing); skipped, with the reason, when neither it nor cargo is here."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import blockout  # noqa: E402
import flow  # noqa: E402

from test_forma_build import CAN_BUILD, FORMA  # noqa: E402

PIG = """# a pig, blocked out
body = sphere(0.5) | scale(1.25, 0.72, 0.66) | move(0, 0, 0.62)
head = sphere(0.3) | move(0.66, 0, 0.66)
for i in range(2) {
  front_{i} = cyl(0.09, 0.4, at=(0.4, -0.2 + i * 0.4, 0), z0=0, segs=16)
  back_{i} = cyl(0.1, 0.4, at=(-0.42, -0.2 + i * 0.4, 0), z0=0, segs=16)
}
"""


class GuideCropTest(unittest.TestCase):
    def test_the_guide_is_the_three_quarter_pane_without_its_label(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            grid = Image.new("RGB", (800, 800), (235, 238, 245))
            d = ImageDraw.Draw(grid)
            for ox, oy in ((0, 0), (400, 0), (0, 400), (400, 400)):
                d.rectangle((ox + 5, oy + 5, ox + 25, oy + 20), fill=(20, 20, 20))  # the pane's label
            d.rectangle((40, 100, 200, 300), fill=(90, 90, 90))  # the front pane's blockout: not the guide
            d.rectangle((550, 600, 650, 700), fill=(120, 120, 120))  # the three-quarter pane's blockout
            grid.save(Path(tmp) / "render.png")
            crop = blockout.guide_from_render(Path(tmp) / "render.png", Path(tmp) / "guide.png", size=256)
            self.assertEqual(crop["box"], [150, 200, 251, 301])
            guide = Image.open(Path(tmp) / "guide.png").convert("RGB")
            self.assertEqual(guide.size, (256, 256))
            self.assertEqual(guide.getpixel((128, 128)), (120, 120, 120))
            self.assertEqual(guide.getpixel((4, 4)), (235, 238, 245), "no label, no other pane")

    def test_an_empty_render_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            Image.new("RGB", (400, 400), (235, 238, 245)).save(Path(tmp) / "render.png")
            with self.assertRaises(blockout.BlockoutError):
                blockout.guide_from_render(Path(tmp) / "render.png", Path(tmp) / "guide.png")

    def test_the_blockout_is_part_of_the_concept(self) -> None:
        self.assertIn("blockout/*", flow.FILES["concept"])


@unittest.skipUnless(CAN_BUILD, "no bin/forma and no cargo (https://rustup.rs) to build it")
class BlockoutTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not FORMA.is_file():
            subprocess.run([str(ROOT / "scripts" / "build_forma.sh")], check=True)

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "bin").mkdir()
        os.symlink(FORMA, self.root / "bin" / "forma")
        (self.root / "out").mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_a_blockout_is_built_rendered_and_saved_as_a_concept_take(self) -> None:
        result = blockout.make(self.root, "pig", PIG, note="a long, low pig")
        folder = self.root / "out" / "pig" / "blockout"
        for name in ("blockout.forma", "blockout.glb", "render.png", "guide.png", "blockout.json"):
            self.assertTrue((folder / name).is_file(), name)
        self.assertEqual((folder / "blockout.forma").read_text(), PIG)
        self.assertEqual(Image.open(folder / "render.png").size, (1600, 1600))
        self.assertEqual(Image.open(folder / "guide.png").size, (1024, 1024))
        self.assertEqual((result["take"], result["guide"]), ("t1", "out/pig/blockout/guide.png"))
        concept = next(s for s in flow.state(self.root, "pig")["stages"] if s["stage"] == "concept")
        self.assertEqual(concept["pick"], "t1")
        self.assertEqual(concept["takes"][0]["note"], "a long, low pig")
        self.assertIn("blockout/blockout.forma", concept["takes"][0]["files"])
        self.assertIn("blockout/guide.png", concept["takes"][0]["files"])
        self.assertFalse(concept["unsaved"])

    def test_a_script_that_fails_writes_nothing(self) -> None:
        with self.assertRaises(blockout.BlockoutError) as e:
            blockout.make(self.root, "pig", "body = nonsense(1)\n")
        self.assertIn("forma could not build the blockout", str(e.exception))
        self.assertFalse((self.root / "out" / "pig").exists())


@unittest.skipUnless(CAN_BUILD, "no bin/forma and no cargo (https://rustup.rs) to build it")
class BlockoutRouteTest(unittest.TestCase):
    """GET/POST /blockout/<stem>, the Concept stage's Blockout panel: the script, its pictures, and the dressed
    picture and views drawn from it, as the picked Concept take has them."""

    @classmethod
    def setUpClass(cls) -> None:
        if not FORMA.is_file():
            subprocess.run([str(ROOT / "scripts" / "build_forma.sh")], check=True)

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "bin").mkdir()
        os.symlink(FORMA, self.root / "bin" / "forma")
        self.folder = self.root / "out" / "pig"
        self.folder.mkdir(parents=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def call(self, method: str, body: dict | None = None, path: str = "/blockout/pig") -> tuple[int, dict]:
        import json

        status, raw, kind = blockout.handle(self.root, method, path, json.dumps(body).encode() if body else b"")
        self.assertTrue(kind.startswith("application/json"))
        return status, json.loads(raw)

    def draw(self, name: str) -> None:
        """What the guided draw leaves (flat2d.optional): the dressed picture, the views, views.json's sheet.blockout,
        the words; then the job's concept autosave."""
        import json

        from flat2d.views import sha256_file

        flat = self.folder / "flat"
        (flat / "views").mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (32, 32), (200, 120, 120)).save(self.folder / "blockout" / "dressed.png")
        Image.new("RGB", (32, 32), (200, 120, 120)).save(flat / "source.png")
        for v in ("front", "side"):
            Image.new("RGB", (32, 32), (len(name), 1, 2)).save(flat / "views" / f"{v}.png")
        guide = self.folder / "blockout" / "guide.png"
        (flat / "views.json").write_text(json.dumps({
            "views": [{"id": v, "file": f"flat/views/{v}.png"} for v in ("front", "side")],
            "sheet": {"blockout": {"file": "out/pig/blockout/guide.png", "sha256": sha256_file(guide),
                                   "dressed": "out/pig/blockout/dressed.png"}},
        }))
        (flat / "prompt.txt").write_text(name + "\n")
        flow.autosave(self.root, "pig", ("concept",))

    def test_an_asset_with_no_blockout_reads_a_starter_that_builds(self) -> None:
        status, read = self.call("GET")
        self.assertEqual(status, 200)
        self.assertFalse(read["saved"])
        self.assertTrue(read["forma"])
        self.assertEqual((read["render"], read["guide"], read["dressed"], read["views"]), ("", "", "", []))
        self.assertIsNone(read["intent"])
        (self.folder / "intent.json").write_text('{"output": "model", "poly": "medium"}')
        self.assertEqual(self.call("GET")[1]["intent"], {"output": "model", "poly": "medium"})
        status, built = self.call("POST", {"script": read["script"]})
        self.assertEqual(status, 200, built)
        self.assertTrue(built["created"])

    def test_build_saves_a_concept_take_and_the_same_script_makes_none(self) -> None:
        status, built = self.call("POST", {"script": PIG})
        self.assertEqual(status, 200, built)
        self.assertEqual(built["take"]["id"], "t1")
        b = built["blockout"]
        self.assertEqual((b["saved"], b["script"]), (True, PIG))
        self.assertEqual((b["render"], b["guide"], b["dressed"]), ("blockout/render.png", "blockout/guide.png", ""))
        concept = next(s for s in built["stages"] if s["stage"] == "concept")
        self.assertEqual(concept["pick"], "t1")
        self.draw("a farm pig")
        status, again = self.call("POST", {"script": PIG})
        self.assertFalse(again["created"])
        self.assertEqual(again["blockout"]["dressed"], "blockout/dressed.png", "the same script keeps its dressed picture")

    def test_a_failing_script_answers_with_formas_words_and_changes_nothing(self) -> None:
        self.call("POST", {"script": PIG})
        status, err = self.call("POST", {"script": "body = nonsense(1)\n"})
        self.assertEqual(status, 422)
        self.assertIn("nonsense", err["error"])
        self.assertNotIn('"ok"', err["error"], "forma's words, not its JSON")
        self.assertEqual((self.folder / "blockout" / "blockout.forma").read_text(), PIG)
        self.assertEqual(self.call("POST", {})[0], 422)
        self.assertEqual(self.call("GET", path="/blockout/nobody")[0], 404)
        self.assertEqual(self.call("GET", path="/blockout/..")[0], 400)
        self.assertIsNone(blockout.handle(self.root, "GET", "/forma/pig", b""))

    def test_a_job_on_the_asset_refuses_a_build(self) -> None:
        status, raw, _ = blockout.handle(self.root, "POST", "/blockout/pig", b'{"script": "x"}', busy=lambda s: True)
        self.assertEqual(status, 409)

    def test_the_dressed_picture_and_views_follow_the_picked_concept_take(self) -> None:
        # A concept drawn before any blockout: its own take, with no blockout in it.
        (self.folder / "flat").mkdir()
        Image.new("RGB", (32, 32), (90, 90, 90)).save(self.folder / "flat" / "source.png")
        plain = flow.snapshot(self.root, "pig", "concept", note="first drawing")["take"]["id"]
        built = self.call("POST", {"script": PIG})[1]["take"]["id"]
        self.draw("a farm pig")
        _, read = self.call("GET")
        self.assertEqual(read["dressed"], "blockout/dressed.png")
        self.assertEqual(read["views"], ["flat/views/front.png", "flat/views/side.png"])
        self.assertEqual(read["prompt"], "a farm pig")
        drawn = next(s for s in flow.state(self.root, "pig")["stages"] if s["stage"] == "concept")["pick"]

        # A new blockout: its own take; the old dressed picture and views are not this blockout's.
        self.call("POST", {"script": PIG.replace("0.66", "0.9")})
        _, read = self.call("GET")
        self.assertEqual((read["dressed"], read["views"], read["prompt"]), ("", [], ""))
        self.assertEqual(read["words"], "a farm pig", "the concept's words still start the field")
        self.assertIn("0.9", read["script"])

        # Picking the drawn take back brings its blockout, dressed picture and views with it.
        flow.pick(self.root, "pig", "concept", drawn)
        _, read = self.call("GET")
        self.assertEqual(read["script"], PIG)
        self.assertEqual(read["dressed"], "blockout/dressed.png")
        self.assertEqual(read["views"], ["flat/views/front.png", "flat/views/side.png"])

        # And back: the blockout's take from before the draw has no dressed picture or views; the first drawing has
        # no blockout at all.
        flow.pick(self.root, "pig", "concept", built)
        _, read = self.call("GET")
        self.assertEqual((read["script"], read["guide"]), (PIG, "blockout/guide.png"))
        self.assertEqual((read["dressed"], read["views"]), ("", []))
        flow.pick(self.root, "pig", "concept", plain)
        _, read = self.call("GET")
        self.assertFalse(read["saved"])
        self.assertEqual((read["render"], read["guide"], read["dressed"], read["views"]), ("", "", "", []))

    def test_the_factory_routes_blockout(self) -> None:
        import factory_http

        factory = factory_http.Factory(self.root)
        status, raw, _ = factory_http._dispatch(factory, "GET", "/blockout/pig", ["blockout", "pig"], {}, b"")
        self.assertEqual(status, 200, raw)


class FactoryGuideTest(unittest.TestCase):
    """POST /2d/draw {"guide": "blockout"}: the asset's own guide picture is the reference, words are needed."""

    def setUp(self) -> None:
        import factory_http

        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "out").mkdir()
        self.env = mock.patch.dict("os.environ", {"FLAT2D_STILL": "stub"})
        self.env.start()
        self.factory = factory_http.Factory(self.root)

    def tearDown(self) -> None:
        self.env.stop()
        self._tmp.cleanup()

    def test_guide_blockout_reaches_the_draw_payload(self) -> None:
        from flat2d import drawjob

        guide = self.root / "out" / "pig" / "blockout" / "guide.png"
        body = {"kind": "flat2d", "stem": "pig", "prompt": "a farm pig", "guide": "blockout",
                "intent": {"output": "model"}}
        with self.assertRaises(FileNotFoundError):
            self.factory.start_flat(body)
        guide.parent.mkdir(parents=True)
        Image.new("RGB", (64, 64), (200, 200, 200)).save(guide)
        seen: list[tuple[dict, dict]] = []
        with mock.patch.object(drawjob, "run", lambda factory, spec, payload, **k: seen.append((spec, payload))):
            for bad in (dict(prompt=""), dict(guide="sketch"), dict(kind="ideas")):
                with self.assertRaises(ValueError, msg=bad):
                    self.factory.start_flat({**body, **bad})
            self.factory.start_flat(body)
        spec, payload = seen[0]
        self.assertEqual(payload["guide"], "blockout")
        self.assertEqual(payload["reference"], str(guide.resolve()))
        self.assertEqual((spec["guide"], spec["reference"]), ("blockout", "out/pig/blockout/guide.png"))


if __name__ == "__main__":
    unittest.main()
