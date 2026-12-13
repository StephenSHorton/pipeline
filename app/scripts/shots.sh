#!/bin/sh
# Still screenshots of every lab page with headless Chrome, into app/shots/ (git-ignored).
# Usage: scripts/shots.sh [base-url]   (the dev server must already be running)
set -eu
BASE="${1:-http://localhost:5287}"
CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
OUT="$(cd "$(dirname "$0")/.." && pwd)/shots"
mkdir -p "$OUT"
PROFILE="$(mktemp -d)"
for page in dither stage-picker budget-slider image-compare map-chips pixel-loader viewport-toolbar buttons readouts set-rail run-log light-rows psx-viewport; do
  "$CHROME" --headless=new --disable-gpu --hide-scrollbars --user-data-dir="$PROFILE" \
    --force-prefers-reduced-motion --virtual-time-budget=4000 \
    --window-size=1440,1400 --screenshot="$OUT/$page.png" "$BASE/#/$page" >/dev/null 2>&1
  echo "$OUT/$page.png"
done
rm -rf "$PROFILE"
