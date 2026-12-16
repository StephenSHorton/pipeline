"""A stand-in trellis-cli for tests: records its arguments (one JSON line per call in $TRELLIS_LOG), then
  --bg-only: writes <out>_cutout.png, <out>_cutout_v<i>.png (premultiplied RGBA, a blue square with a magenta fringe)
  else:      writes a box GLB at -o (size from FAKE_BOX "x,y,z", lowered by FAKE_DROP metres), prints stage lines and a
             /usr/bin/time -l style peak line. FAKE_FAIL=1 exits 3.
Run through a small shell wrapper (make_fake in conftest.py)."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import meshes  # noqa: E402


def main(argv: list[str]) -> int:
    with open(os.environ["TRELLIS_LOG"], "a") as f:
        f.write(json.dumps(argv) + "\n")
    if os.environ.get("TRELLIS_TTY"):
        Path(os.environ["TRELLIS_TTY"]).write_text(str(os.isatty(1)))
    if os.environ.get("FAKE_FAIL"):
        print("[1/6] preprocess\nboom", flush=True)
        return 3
    out = Path(argv[argv.index("-o") + 1])
    views = [argv[i + 1] for i, a in enumerate(argv) if a == "--view"]
    if "--bg-only" in argv:
        stem = str(out)[: str(out).rfind(".")]
        for i, _ in enumerate(views):
            Path(stem + ("_cutout.png" if i == 0 else f"_cutout_v{i}.png")).write_bytes(
                meshes.png(meshes.fringed_square(premultiplied=True)))
        for i, v in enumerate(views):
            tag = f"view {i + 1}/{len(views)} " if len(views) > 1 else ""
            print(f"[1/6] preprocess {tag}{v} (BiRefNet bg removal, 1024 cascade)", flush=True)
        print("[bg-only] done (0.1s)", flush=True)
        return 0
    for k in range(1, 8):
        print(f"[{k}/{6 if k < 4 else 7}] stage {k}", flush=True)
    size = tuple(float(v) for v in os.environ.get("FAKE_BOX", "0.4,0.5,0.6").split(","))
    V, F = meshes.box(size)
    V[:, 1] -= float(os.environ.get("FAKE_DROP", "0.4"))
    out.write_bytes(meshes.glb(V, F))
    print("          4983460184  peak memory footprint", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
