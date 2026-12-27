"""Drives stages/edit/worker.py the way the app core does (docs/edit-worker.md): starts it on a session folder, reads
the hello, sends one request a line and reads one answer a line. Also runs check_master on a saved master the way the
core's edit_save does. For the tests; no model, no window."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

EDIT = Path(__file__).resolve().parents[1]
ROOT = EDIT.parents[1]


class Worker:
    def __init__(self, session: Path, env: dict | None = None, muscle: bool = False):
        """muscle: skin as the app does. It takes minutes on the made-up animal's 4,000 triangles, so only the tests of the
        skin itself and of the real dog ask for it."""
        self.session = Path(session)
        self.session.mkdir(parents=True, exist_ok=True)
        self.p = subprocess.Popen([sys.executable, "-B", "-u", str(EDIT / "worker.py"), "--session", str(self.session),
                                   *([] if muscle else ["--no-muscle"])],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=open(self.session / "worker.log", "a"),
                                  text=True, cwd=ROOT, env={**os.environ, "PYTHONUNBUFFERED": "1", **(env or {})})
        self.hello = json.loads(self.p.stdout.readline())
        self.n = 0

    def ask(self, cmd: str, **args) -> dict:
        self.n += 1
        self.p.stdin.write(json.dumps({"id": self.n, "cmd": cmd, "args": args}) + "\n")
        self.p.stdin.flush()
        line = self.p.stdout.readline()
        if not line:
            raise RuntimeError("the worker stopped: " + (self.session / "worker.log").read_text()[-2000:])
        ans = json.loads(line)
        assert ans["id"] == self.n, ans
        return ans

    def ok(self, cmd: str, **args):
        ans = self.ask(cmd, **args)
        assert ans["ok"], (cmd, ans)
        return ans["result"]

    def close(self) -> int:
        self.ask("quit")
        return self.p.wait(10)


def check_master(master: Path, size: int, limit: int, env: dict | None = None) -> dict:
    """As the core runs it: check_master.py <master> --max-tris <limit> --json --size <size>."""
    p = subprocess.run([sys.executable, "-B", str(ROOT / "stages/export/master/check_master.py"), str(master),
                        "--max-tris", str(limit), "--json", "--size", str(size)],
                       capture_output=True, text=True, cwd=ROOT, env={**os.environ, **(env or {})})
    return json.loads(p.stdout)
