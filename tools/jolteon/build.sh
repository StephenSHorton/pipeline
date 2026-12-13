#!/bin/sh
# Builds the judge renderer: Jolteon (github.com/wrong-nebula/jolteon, MIT) at a pinned commit, with nearest.patch
# (Pipeline's, GPL-3.0-or-later like the rest of this repo): a glTF sampler whose magFilter is NEAREST (9728) is drawn
# point-sampled on the CPU and Metal paths, and mat(..., filter="nearest") forces it per material. Metal backend (--features gpu).
#   tools/jolteon/build.sh    -> target/jolteon/target-gpu/release/jolteon; then PIPELINE_JOLTEON=that path
# Downloads Jolteon's source from GitHub (and its crates); nothing is committed here but the patch.
set -eu
PIN=211fdc43be42782a6597f5432a77b14f6e5b5b29
HERE=$(cd "$(dirname "$0")" && pwd); ROOT=$(cd "$HERE/../.." && pwd); SRC=$ROOT/target/jolteon
if [ ! -d "$SRC/.git" ]; then git clone https://github.com/wrong-nebula/jolteon "$SRC"; fi
cd "$SRC"; git checkout -q "$PIN"; git checkout -q -- .; git apply "$HERE/nearest.patch"
cargo build --release --features gpu -p jolteon-cli --target-dir target-gpu
echo "$SRC/target-gpu/release/jolteon"
