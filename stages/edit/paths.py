"""Puts the folders the edit worker reads from on the import path: this folder (the library brought over from the
animate work), stages/export/master (glb.py, check_master.py, master.py) and stages/common (kinds.py)."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGES = HERE.parent
for p in (HERE, STAGES / "export" / "master"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
if str(STAGES / "common") not in sys.path:      # last: nothing there may stand in for a module of this folder
    sys.path.append(str(STAGES / "common"))
