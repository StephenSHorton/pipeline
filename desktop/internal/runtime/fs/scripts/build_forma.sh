#!/usr/bin/env bash
# Build bin/forma from the repo's own Forma fork (forma/, a Rust crate) and copy it next to bin/hy3d.
# Needs cargo (https://rustup.rs). Incremental: a second run with nothing changed takes about a second.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
command -v cargo >/dev/null 2>&1 || { echo "build_forma: cargo not found; install Rust from https://rustup.rs" >&2; exit 1; }
mkdir -p "$ROOT/bin"
cargo build --release --locked --manifest-path "$ROOT/forma/Cargo.toml" --bin forma
cp "$ROOT/forma/target/release/forma" "$ROOT/bin/forma"
echo "build_forma: forma -> $ROOT/bin/forma ($("$ROOT/bin/forma" version))"
