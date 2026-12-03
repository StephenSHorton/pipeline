"""Revise a Build script by words: the Build panel's "Change by words" box (scripts/forma_build.py is the Build step).

The words ("taller antenna, two knobs on the front") go to a text model with Forma's own language card
(`bin/forma spec`), the script and forma's last report of its parts (sizes and places, so "the front" and "on top"
mean something). The model answers with the whole edited script; forma_build.build() runs it as a new Build version,
with the words as the version's note. When forma refuses the model's script, forma's words go back to the model for
one more try. When that fails too, nothing is written: the picked version stays as it was, and the answer says why.

The model is Claude, through Claude Code's headless mode (`claude -p`, the person's own Claude sign-in), with no
tools, no MCP servers, no user settings and no session kept: Pipeline's other model calls are local Ollama vision models, and no local text model here
writes Forma well enough. FORMA_REVISE_MODEL names another Claude model (default sonnet); FORMA_REVISE_CLAUDE the
claude program.

    POST /forma/<stem>/revise   {words, script?}: script is the text to change (the panel's box), else the script
                                on disk. Answers like POST /forma/<stem>, plus {words, script}.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable

import forma_build
from forma_build import BuildError

MODEL = os.environ.get("FORMA_REVISE_MODEL", "sonnet")
TIMEOUT_S = 240
TRIES = 2
MAX_WORDS = 200  # a version's note keeps 200 characters (flow.snapshot)
# Where Claude Code puts claude, for a factory started without the login shell's PATH (the desktop app).
CLAUDE_PLACES = ("~/.local/bin/claude", "/opt/homebrew/bin/claude", "/usr/local/bin/claude", "~/.claude/local/claude")

SYSTEM = """You edit Forma scripts. Forma is a small language for 3D parts; its card is below.
The person describes a change in plain words. Answer with the whole edited script, in one ```forma fenced block,
and nothing after it. Keep everything the words do not ask to change: the load() line, the other parts, the
comments. Put new parts where the words say, using the parts' sizes and places in the report (Z is up, metres;
"front" is -Y unless the report's tags or the script say otherwise). Give each new part a mat() with a colour."""

Ask = Callable[[str, str], str]


class ReviseError(BuildError):
    pass


def claude_bin() -> str:
    own = os.environ.get("FORMA_REVISE_CLAUDE", "")
    if own:
        return own
    found = shutil.which("claude")
    if found:
        return found
    for p in CLAUDE_PLACES:
        q = Path(p).expanduser()
        if q.is_file() and os.access(q, os.X_OK):
            return str(q)
    return ""


def has_reviser() -> bool:
    return bool(claude_bin())


def ask_claude(system: str, prompt: str) -> str:
    """One answer from Claude through `claude -p`: no tools, no session kept. Raises ReviseError with its words."""
    exe = claude_bin()
    if not exe:
        raise ReviseError("Changing by words needs Claude Code (the claude program); it was not found.", 503)
    # Nothing of the person's own Claude set-up comes along: no MCP servers, no user settings (hooks, plugins), no
    # instruction files (the system prompt replaces them, and it runs in an empty folder). A one-word reply measured
    # 578 prompt tokens this way, against 54,403 with the defaults.
    cmd = [exe, "-p", "--model", MODEL, "--tools", "", "--strict-mcp-config", "--setting-sources", "project",
           "--no-session-persistence", "--output-format", "json", "--system-prompt", system]
    with tempfile.TemporaryDirectory(prefix="forma-revise-") as cwd:
        try:
            r = subprocess.run(cmd, input=prompt, cwd=cwd, capture_output=True, text=True, timeout=TIMEOUT_S)
        except subprocess.TimeoutExpired as e:
            raise ReviseError(f"Claude took longer than {TIMEOUT_S} s", 504) from e
        except OSError as e:
            raise ReviseError(f"Claude could not start: {e}", 503) from e
    try:
        out = json.loads(r.stdout)
    except ValueError:
        out = {}
    if r.returncode != 0 or out.get("is_error") or not isinstance(out.get("result"), str):
        words = str(out.get("result") or r.stderr or r.stdout or f"claude exited {r.returncode}").strip()
        raise ReviseError(f"Claude did not answer: {words[:600]}", 502)
    return out["result"]


def script_of(reply: str) -> str:
    """The script in the model's answer: its last fenced block, else the whole answer."""
    blocks = re.findall(r"```[\w-]*[ \t]*\n(.*?)```", reply, flags=re.S)
    text = (blocks[-1] if blocks else reply).strip("\n")
    return text + "\n" if text.strip() else ""


def _spec(root: Path) -> str:
    try:
        r = subprocess.run([str(forma_build.forma_bin(root)), "spec"], capture_output=True, text=True, timeout=20)
        return r.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _parts(root: Path, stem: str) -> str:
    """Forma's own lines about the last build's parts (sizes, places, tags), if there was one."""
    report = forma_build.read(root, stem).get("report") or {}
    return str(report.get("text") or "").strip()


def prompt_for(spec: str, script: str, parts: str, words: str) -> str:
    return "\n\n".join(
        x
        for x in (
            f"FORMA LANGUAGE CARD\n{spec}" if spec else "",
            f"THE LAST BUILD'S PARTS (forma's report)\n{parts}" if parts else "",
            f"THE SCRIPT\n```forma\n{script.rstrip()}\n```",
            f"THE CHANGE\n{words}",
        )
        if x
    )


def revise(root: Path, stem: str, words: str, script: str | None = None, ask: Ask | None = None) -> dict[str, Any]:
    """Change the script by words and build it as a new Build version noted with the words. Nothing is written
    unless forma builds the model's script."""
    root = Path(root)
    words = " ".join(str(words or "").split())
    if not words:
        raise ReviseError("Say what to change first.")
    if len(words) > MAX_WORDS:
        raise ReviseError(f"Keep the change under {MAX_WORDS} characters.")
    if not forma_build.has_forma(root):
        raise ReviseError("bin/forma is missing: run scripts/build_forma.sh (needs Rust's cargo)", 503)
    if not isinstance(script, str) or not script.strip():
        script = forma_build.read(root, stem)["script"]
    ask = ask or ask_claude
    prompt = prompt_for(_spec(root), script, _parts(root, stem), words)
    last = ""
    for _ in range(TRIES):
        edited = script_of(ask(SYSTEM, prompt))
        if not edited:
            last = "The model answered with no script."
            prompt += "\n\nYour answer held no script. Answer with the whole edited script in one ```forma block."
            continue
        if edited.strip() == script.strip():
            raise ReviseError("The model left the script as it was. Say the change another way.", 422)
        try:
            answer = forma_build.build(root, stem, edited, note=words)
        except BuildError as e:
            if e.status != 422:
                raise
            last = str(e)
            prompt += (
                f"\n\nYOUR LAST SCRIPT\n```forma\n{edited.rstrip()}\n```\n\nFORMA REFUSED IT\n{last}\n\n"
                "Fix it and answer with the whole script again."
            )
            continue
        return {**answer, "words": words, "script": edited}
    raise ReviseError(f"The edit did not build, so nothing changed. Forma said:\n{last}", 422)
