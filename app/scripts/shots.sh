#!/bin/sh
# Still screenshots of every lab page with headless Chrome, into app/shots/ (git-ignored).
# Usage: scripts/shots.sh [base-url]   (the dev server must already be running)
set -eu
BASE="${1:-http://localhost:5287}"
CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
OUT="$(cd "$(dirname "$0")/.." && pwd)/shots"
mkdir -p "$OUT"
PROFILE="$(mktemp -d)"
for page in dither stage-picker budget-slider image-compare map-chips pixel-loader viewport-toolbar buttons readouts set-rail run-log light-rows psx-viewport view-controls versions-column decision-bar start-make top-bar message-line change-line size-picker step-line make-line trouble sheet-tile draw-four pick-drawing model-list soft-scroll licence-panel agreements settings-models; do
  "$CHROME" --headless=new --disable-gpu --hide-scrollbars --user-data-dir="$PROFILE" \
    --force-prefers-reduced-motion --virtual-time-budget=4000 \
    --window-size=1440,1400 --screenshot="$OUT/$page.png" "$BASE/#/$page" >/dev/null 2>&1
  echo "$OUT/$page.png"
done
rm -rf "$PROFILE"
# 3D pages draw after their models load: shoot them once they say they are ready
cd "$(dirname "$0")/.."
bun scripts/shot.ts "$BASE/#/twin-view" "$OUT/twin-view.png" --wait ".twv[data-ready]" --count 3 --size 1440x1400
bun scripts/shot.ts "$BASE/#/lineup" "$OUT/lineup.png" --wait ".lnp-floor[data-ready]" --size 1440x1100
bun scripts/shot.ts "$BASE/#/presentation" "$OUT/presentation.png" --wait ".prs[data-ready]" --count 4 --size 1440x3300
bun scripts/shot.ts "$BASE/#/light-table" "$OUT/light-table.png" --wait ".twv[data-ready]" --size 1440x1100
