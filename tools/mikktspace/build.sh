#!/bin/sh
# Builds the MikkTSpace C library that check_master.py compares tangents with (optional).
#   tools/mikktspace/build.sh [OUT]    default OUT: target/mikk.dylib in the repo
# mikktspace.c / mikktspace.h: Morten S. Mikkelsen, zlib licence (github.com/mmikk/MikkTSpace), unchanged.
# mk.c: Pipeline's own wrapper (GPL-3.0-or-later), one function run(n, positions, normals, uvs, tangents_out).
# Then: PIPELINE_MIKK=OUT, or the master settings' mikktspace_lib.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd); ROOT=$(cd "$HERE/../.." && pwd)
OUT=${1:-$ROOT/target/mikk.dylib}; mkdir -p "$(dirname "$OUT")"
cc -O2 -ffp-contract=off -DNDEBUG -dynamiclib -o "$OUT" "$HERE/mikktspace.c" "$HERE/mk.c" -I"$HERE"
echo "$OUT"
