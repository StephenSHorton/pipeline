from __future__ import annotations

import json
import stat
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))


def make_fake(folder: Path) -> Path:
    """A trellis-cli stand-in (fake_trellis.py) as an executable."""
    f = folder / "trellis-cli"
    f.write_text(f'#!/bin/sh\nexec "{sys.executable}" -B "{HERE / "fake_trellis.py"}" "$@"\n')
    f.chmod(f.stat().st_mode | stat.S_IEXEC)
    return f


def write_concept(folder: Path, views=("front", "right", "back", "left"), background="#C8C8C8", key="k") -> Path:
    """What stages/concept/run.py leaves (docs/generator.md section 8), with a blue square on the grey ground."""
    (folder / "views").mkdir(parents=True, exist_ok=True)
    bg = tuple(int(background[i:i + 2], 16) for i in (1, 3, 5))
    vs = []
    for i, v in enumerate(views):
        px = np.zeros((96, 96, 3), np.uint8) + np.uint8(bg)
        px[24:72, 30 + i:66 + i] = (30, 60, 200)
        Image.fromarray(px).save(folder / "views" / f"{v}.png")
        vs.append({"id": v, "file": f"views/{v}.png", "azimuth": {"front": 0, "right": 270, "back": 180, "left": 90}[v]})
    Image.fromarray(np.zeros((192, 192, 3), np.uint8) + np.uint8(bg)).save(folder / "sheet.png")
    (folder / "concept.json").write_text(json.dumps({"version": 1, "key": key, "background": background, "views": vs,
                                                     "left_out": [], "flaws": [], "notes": [], "not_checked": ["facing", "likeness"]}))
    return folder / "concept.json"


@pytest.fixture
def fake_cli(tmp_path, monkeypatch):
    tools = tmp_path / "tools"
    tools.mkdir()
    models = tmp_path / "models"
    models.mkdir()
    (models / "dinov3.gguf").write_bytes(b"x" * 10)
    log = tmp_path / "trellis.calls"
    monkeypatch.setenv("TRELLIS_CLI", str(make_fake(tools)))
    monkeypatch.setenv("TRELLIS_MODELS", str(models))
    monkeypatch.setenv("TRELLIS_LOG", str(log))
    monkeypatch.delenv("PIPELINE_MODEL_LOCK", raising=False)

    def calls() -> list[list[str]]:
        return [json.loads(l) for l in log.read_text().splitlines()] if log.exists() else []
    return calls
