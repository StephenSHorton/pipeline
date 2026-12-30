"""The rules explain.py shares with the viewer (docs/decisions.md D79), held to explain_rules.json as explain.test.ts is."""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import explain as E  # noqa: E402

RULES = json.loads((HERE / "explain_rules.json").read_text())


def test_the_skins_triangles_are_numbered_as_the_viewer_numbers_them():
    assert [n for _, _, n in E.skin_primitives(RULES["gltf"])] == RULES["skin"]
    # where every mesh says a region, all of them are what is looked at
    J = json.loads(json.dumps(RULES["gltf"]))
    for m in J["meshes"]:
        m["extras"] = {"region": "x"}
    assert [n for _, _, n in E.skin_primitives(J)] == [2, 1, 3, 1, 4, 4]


def test_a_heat_file_is_the_one_the_viewer_reads():
    h = RULES["heat"]
    data = E.heat_bytes({k: np.array(v, float) for k, v in h["values"].items()})
    assert data.hex() == h["hex"]
    triangles, moments, planes = E.read_heat(data)
    assert (triangles, moments, list(planes)) == (2, 2, ["stretch", "moved"])
    assert planes["stretch"][2].tolist() == [1, 214]        # the worst: squashed, and pulled long


def test_strengths_and_rows():
    for kind, byte, want in RULES["strengths"]:
        assert abs(float(E.strength(kind, byte)) - want) < 0.02, (kind, byte)
    for at, moments, want in RULES["rows"]:
        assert E.row_of(at, moments) == want
    assert E.row_of(0.2, 60, worst=True) == 60


def test_a_job_that_is_none_is_refused():
    for args, given in ([], "{}"), (["measure"], "[]"), (["measure"], "x"), (["paint"], "{}"):
        r = subprocess.run([sys.executable, "-B", str(HERE.parent / "explain.py"), *args], input=given, capture_output=True, text=True)
        assert (r.returncode, r.stdout) == (2, ""), args
