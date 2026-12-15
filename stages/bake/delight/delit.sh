#!/bin/sh
# Takes the painted-in light out of a dense painted GLB with Marigold (lighting checkpoint), two looks.  ./delit.sh in.glb out.glb workdir
# Settings: STRENGTH (0 = same bytes, 1 = all) HUE (0..1) LEVEL (linear white) ENS (model samples averaged) BG (background, sRGB 0-1) NET (lighting or appearance)
#   OTHER, TAME, LIFT: see finish.py. The two looks are kept in workdir and reused while the input and the settings they depend on are the same.
#   FINISH_ONLY (1: never run the model; exit 3 when the workdir holds no light estimate for this paint and these settings. make-asset sets it
#   when it has put an earlier version's estimate there, and then does not wait for the model lock)
#   SAME (hue step off the warm-cool line that marks another material; wider for a reddish or pink subject) BURNT (0..1, fix the hue of burnt-out paint)
# Tools: PY (Python with numpy, scipy, Pillow), MARIGOLD_PY (Python with torch + diffusers, see requirements-marigold.txt),
#   MARIGOLD_MODELS (folder holding lighting/ and appearance/, fetched by get_weights.py). The Marigold weights are
#   CreativeML OpenRAIL++-M (see NOTICE): opt-in only, so this step runs only when the asset's settings turn it on.
set -eu; H=$(cd "$(dirname "$0")" && pwd); IN=$1 OUT=$2 W=$3; PY=${PY:-python3}; STRENGTH=${STRENGTH:-1} HUE=${HUE:-1} LEVEL=${LEVEL:-.68} ENS=${ENS:-4} BG=${BG:-.5} NET=${NET:-lighting} SAME=${SAME:-0.3,0.7} BURNT=${BURNT:-.5} OTHER=${OTHER:-.35} TAME=${TAME:-.85} LIFT=${LIFT:-1.1}
[ "$STRENGTH" = 0 ] && { cp "$IN" "$OUT"; echo "strength 0: copied"; exit 0; }
: "${MARIGOLD_PY:?set MARIGOLD_PY to the Python that has torch and diffusers}" "${MARIGOLD_MODELS:?set MARIGOLD_MODELS to the folder with the Marigold weights (get_weights.py)}"
mkdir -p "$W"; mkdir "$W/lock" 2>/dev/null || { echo "another build is using $W (if none is, delete its empty lock folder)" >&2; exit 1; }
trap 'rmdir "$W/lock"' EXIT; trap 'exit 1' INT TERM
KEY="$(cat "$IN" "$H/render.py" "$H/infer.py" "$H/fuse.py" "$H/lane.py" | shasum | cut -c1-40) $HUE $LEVEL $ENS $BG $NET $SAME $BURNT"
if [ -f "$W/lit_off.glb" ] && [ "$(cat "$W/key" 2>/dev/null)" = "$KEY" ]; then echo "light already estimated for this paint: reused"; else [ "${FINISH_ONLY:-0}" = 1 ] && { echo "no light estimate here for this paint and these settings" >&2; exit 3; }
rm -rf "$W/key" "$W/v1" "$W/v2" "$W/m1" "$W/m2" "$W/first.glb" "$W/lit_off.glb"   # so a failed run can never use an older one
"$PY" -B "$H/render.py" "$IN" "$W/v1" --bg "$BG" | tail -1
"$MARIGOLD_PY" -B "$H/infer.py" "$NET" --models "$MARIGOLD_MODELS" "$W/v1" "$W/m1" --ens "$ENS" 2>&1 | grep '^{\|rror\|BAD\|waiting' || true
"$PY" -B "$H/look_ok.py" "$W/v1" "$W/m1"
# the first look's picture is only shown to the model again
"$PY" -B "$H/fuse.py" --in "$IN" --views "$W/v1" --runs "$W/m1" --out "$W/first.glb" --gain "$W/g1.npz" --same "$SAME" --burnt "$BURNT" --report "$W/fuse1.json" >/dev/null
"$PY" -B "$H/render.py" "$W/first.glb" "$W/v2" --bg "$BG" | tail -1
"$MARIGOLD_PY" -B "$H/infer.py" "$NET" --models "$MARIGOLD_MODELS" "$W/v2" "$W/m2" --ens "$ENS" 2>&1 | grep '^{\|rror\|BAD\|waiting' || true
"$PY" -B "$H/look_ok.py" "$W/v2" "$W/m2"
"$PY" -B "$H/fuse.py" --in "$IN" --seen "$W/first.glb" --start "$W/g1.npz" --views "$W/v2" --runs "$W/m2" --out "$W/lit_off.glb" --gain "$W/g2.npz" --same "$SAME" --burnt "$BURNT" --hue "$HUE" --level "$LEVEL" --report "$W/fuse2.json" --debug "$W/debug"
echo "$KEY" >"$W/key"; fi
# how much of it to use, and where
"$PY" -B "$H/finish.py" --in "$IN" --lit "$W/lit_off.glb" --out "$OUT" --strength "$STRENGTH" --other "$OTHER" --tame "$TAME" --level "$LIFT" --report "$W/finish.json"
