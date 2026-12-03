#!/usr/bin/env python3
"""Revise a Build script by words (scripts/forma_revise.py): POST /forma/<stem>/revise asks a text model for the
edited script and builds it as a new Build version noted with the words. The model is a stand-in here (the real one
is Claude through `claude -p`); forma is the real bin/forma. Skipped, with the reason, when neither it nor cargo is
here."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import flow  # noqa: E402
import forma_build  # noqa: E402
import forma_revise  # noqa: E402
from test_forma_build import CAN_BUILD, FORMA, RADIO, textured_box  # noqa: E402

TALLER = RADIO.replace("cyl(0.03, 0.8", "cyl(0.03, 1.6") + (
    'knob_a = sphere(0.06) | move(-0.2, -0.55, 0.1) | mat("black", color=(0.05, 0.05, 0.05))\n'
    'knob_b = sphere(0.06) | move(0.2, -0.55, 0.1) | mat("black", color=(0.05, 0.05, 0.05))\n'
)
BROKEN = RADIO + "knob = nope(1)\n"


class Model:
    """A stand-in for Claude: answers in turn, and keeps what it was asked."""

    def __init__(self, *answers: str):
        self.answers = list(answers)
        self.asked: list[tuple[str, str]] = []

    def __call__(self, system: str, prompt: str) -> str:
        self.asked.append((system, prompt))
        return self.answers.pop(0)


def fenced(script: str) -> str:
    return f"Here is the script.\n```forma\n{script}```\n"


class ScriptOfTest(unittest.TestCase):
    def test_the_last_fenced_block_is_the_script(self) -> None:
        self.assertEqual(forma_revise.script_of("x\n```forma\na = box(1,1,1)\n```\nb\n```\nb = sphere(1)\n```"), "b = sphere(1)\n")

    def test_no_fence_is_the_whole_answer(self) -> None:
        self.assertEqual(forma_revise.script_of("a = box(1,1,1)"), "a = box(1,1,1)\n")
        self.assertEqual(forma_revise.script_of("```\n```"), "")


@unittest.skipUnless(CAN_BUILD, "no bin/forma and no cargo (https://rustup.rs) to build it")
class ReviseTest(unittest.TestCase):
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
        textured_box(self.asset / "mesh.glb", 1.0, (200, 30, 30))
        flow.snapshot(self.root, "radio", "mesh")
        forma_build.build(self.root, "radio", RADIO)  # Build version 1, by hand

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def build_stage(self) -> dict:
        return next(s for s in flow.state(self.root, "radio")["stages"] if s["stage"] == "build")

    def post(self, model: Model, payload: dict) -> tuple[int, dict]:
        with mock.patch.object(forma_revise, "ask_claude", model):
            status, body, _ = forma_build.handle(self.root, "POST", "/forma/radio/revise", json.dumps(payload).encode())
        return status, json.loads(body)

    def test_words_make_an_edited_script_and_a_new_version_noted_with_them(self) -> None:
        model = Model(fenced(TALLER))
        status, out = self.post(model, {"words": "taller antenna,  two knobs on the front"})
        self.assertEqual(status, 200, out)
        self.assertTrue(out["created"])
        self.assertEqual(out["take"]["id"], "t2")
        self.assertEqual(out["take"]["note"], "taller antenna, two knobs on the front")
        self.assertEqual(out["words"], "taller antenna, two knobs on the front")
        self.assertEqual((self.asset / "forma" / "model.forma").read_text(), TALLER)
        self.assertEqual(sorted(out["report"]["parts"]), ["antenna", "body", "knob_a", "knob_b"])
        stage = self.build_stage()
        self.assertEqual(([t["id"] for t in stage["takes"]], stage["pick"]), (["t1", "t2"], "t2"))
        # The model saw Forma's card, the script, the last build's parts (sizes and places) and the words.
        system, prompt = model.asked[0]
        self.assertIn("```forma", system)
        self.assertIn("Forma-Pipe", prompt)
        self.assertIn(RADIO.strip(), prompt)
        self.assertIn("- antenna:", prompt)
        self.assertIn("bbox=", prompt)
        self.assertTrue(prompt.rstrip().endswith("taller antenna, two knobs on the front"))

    def test_the_script_in_the_box_is_what_changes(self) -> None:
        typed = RADIO.replace("0.6, 0.6, 0.65", "0.9, 0.1, 0.1")
        model = Model(fenced(typed + "dial = cyl(0.1, 0.02, axis=y) | move(0, -0.51, 0.2)\n"))
        status, out = self.post(model, {"words": "a dial on the front", "script": typed})
        self.assertEqual(status, 200, out)
        self.assertIn(typed.strip(), model.asked[0][1])
        self.assertIn("0.9, 0.1, 0.1", (self.asset / "forma" / "model.forma").read_text())

    def test_forma_refusing_the_first_answer_goes_back_to_the_model_once(self) -> None:
        model = Model(fenced(BROKEN), fenced(TALLER))
        status, out = self.post(model, {"words": "two knobs"})
        self.assertEqual(status, 200, out)
        self.assertEqual(len(model.asked), 2)
        self.assertIn("FORMA REFUSED IT", model.asked[1][1])
        self.assertIn("nope", model.asked[1][1])
        self.assertEqual(out["take"]["id"], "t2")

    def test_a_failed_edit_leaves_the_picked_version_as_it_was_and_says_why(self) -> None:
        here = self.asset / "forma"
        before = {p.name: p.read_bytes() for p in here.iterdir()}
        model = Model(fenced(BROKEN), fenced(BROKEN))
        status, out = self.post(model, {"words": "two knobs"})
        self.assertEqual(status, 422, out)
        self.assertFalse(out["ok"])
        self.assertIn("nothing changed", out["error"])
        self.assertIn("nope", out["error"])  # forma's own words
        self.assertEqual({p.name: p.read_bytes() for p in here.iterdir()}, before)
        stage = self.build_stage()
        self.assertEqual(([t["id"] for t in stage["takes"]], stage["pick"]), (["t1"], "t1"))

    def test_an_unchanged_answer_or_a_model_that_fails_writes_nothing(self) -> None:
        status, out = self.post(Model(fenced(RADIO)), {"words": "make it nicer"})
        self.assertEqual(status, 422)
        self.assertIn("left the script as it was", out["error"])

        def down(system: str, prompt: str) -> str:
            raise forma_revise.ReviseError("Claude did not answer: limit reached", 502)

        status, out = self.post(down, {"words": "two knobs"})
        self.assertEqual((status, out["error"]), (502, "Claude did not answer: limit reached"))
        self.assertEqual(len(self.build_stage()["takes"]), 1)

    def test_words_are_needed_and_kept_short(self) -> None:
        self.assertEqual(self.post(Model(), {"words": "  "})[0], 400)
        self.assertEqual(self.post(Model(), {"words": "x" * 201})[0], 400)

    def test_get_says_whether_changing_by_words_can_run(self) -> None:
        with mock.patch.object(forma_revise, "claude_bin", lambda: ""):
            self.assertFalse(forma_build.read(self.root, "radio")["reviser"])
        with mock.patch.object(forma_revise, "claude_bin", lambda: "/bin/claude"):
            self.assertTrue(forma_build.read(self.root, "radio")["reviser"])


class AskClaudeTest(unittest.TestCase):
    def test_claude_is_asked_with_no_tools_and_no_session(self) -> None:
        done = subprocess.CompletedProcess([], 0, json.dumps({"is_error": False, "result": "```forma\na = box(1,1,1)\n```"}), "")
        with mock.patch.object(forma_revise, "claude_bin", lambda: "/x/claude"), mock.patch("subprocess.run", return_value=done) as run:
            self.assertIn("box", forma_revise.ask_claude("sys", "the prompt"))
        cmd = run.call_args.args[0]
        self.assertEqual(cmd[:2], ["/x/claude", "-p"])
        self.assertEqual(cmd[cmd.index("--tools") + 1], "")
        self.assertIn("--no-session-persistence", cmd)
        self.assertIn("--strict-mcp-config", cmd)  # none of the person's MCP servers
        self.assertEqual(cmd[cmd.index("--setting-sources") + 1], "project")  # nor their hooks and plugins
        self.assertEqual(cmd[cmd.index("--model") + 1], forma_revise.MODEL)
        self.assertEqual(run.call_args.kwargs["input"], "the prompt")

    def test_claude_saying_no_is_its_own_words(self) -> None:
        said = subprocess.CompletedProcess([], 1, json.dumps({"is_error": True, "result": "You've hit your limit"}), "")
        with mock.patch.object(forma_revise, "claude_bin", lambda: "/x/claude"), mock.patch("subprocess.run", return_value=said):
            with self.assertRaises(forma_revise.ReviseError) as e:
                forma_revise.ask_claude("sys", "p")
        self.assertIn("You've hit your limit", str(e.exception))


if __name__ == "__main__":
    unittest.main()
