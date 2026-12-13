"""Model file hashes for reuse keys and generate.json, read from the registry (stages/models.json, docs/generator.md
section 3). Never hashes the weights themselves: they are pinned by sha256 in the registry and the app checks them
when it installs them. Without a registry entry a file is named by its size only ("size:<bytes>"), and said so."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

REGISTRY = Path(__file__).resolve().parents[1] / "models.json"
TRELLIS_IDS = ("trellis2", "dinov3", "birefnet")


def registry_files(ids, registry: Path = REGISTRY) -> dict | None:
    """{dest: sha256} for every file of the given model ids, or None when the registry (or an id) is missing."""
    if not registry.is_file():
        return None
    doc = json.loads(registry.read_text())
    by = {m["id"]: m for m in doc.get("models", [])}
    if any(i not in by for i in ids):
        return None
    return {f["dest"]: f["sha256"] for i in ids for f in by[i].get("files", [])}


def trellis_files(models_dir: str | None, registry: Path = REGISTRY) -> dict:
    """{dest: sha256} for the trellis.cpp GGUF set; falls back to sizes of the files in TRELLIS_MODELS."""
    got = registry_files(TRELLIS_IDS, registry)
    if got is not None:
        return got
    d = Path(models_dir) if models_dir else None
    if not d or not d.is_dir():
        return {}
    return {p.name: f"size:{p.stat().st_size}" for p in sorted(d.glob("*.gguf"))}


def sha256_file(path) -> str | None:
    p = Path(path)
    if not p.is_file():
        return None
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def key_of(doc: dict) -> str:
    """sha256 of the canonical JSON (sorted keys, no spaces)."""
    return hashlib.sha256(json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
