#!/usr/bin/env bash
# Build Pipeline.app and a DMG the in-app updater recognises.
#   build/darwin/package.sh 0.0.14          -> bin/pipeline-0.0.14-darwin-arm64.dmg + bin/SHA256SUMS
# Run from desktop/. Ad-hoc signed: no Developer ID, so Gatekeeper asks on first open.
set -euo pipefail

VERSION="${1:?usage: package.sh <version, e.g. 0.0.14>}"
VERSION="${VERSION#v}"
ARCH="$(go env GOARCH)"
APP="bin/Pipeline.app"
DMG="bin/pipeline-${VERSION}-darwin-${ARCH}.dmg"

# The React app (vite build -> frontend/dist/index.html + static/ + the public files).
[[ -d frontend/node_modules ]] || npm --prefix frontend ci
npm --prefix frontend run build
node frontend/scripts/copy-factory.mjs

# The 3D stage's Build step runs forma (the repo's forma/ crate). It ships inside the app, beside the host, so an
# installed app needs neither the checkout nor cargo; the host names it to the factory (PIPELINE_FORMA).
command -v cargo >/dev/null 2>&1 || { echo "package: cargo not found; install Rust from https://rustup.rs (forma ships in the app)" >&2; exit 1; }
cargo build --release --locked --manifest-path ../forma/Cargo.toml --bin forma

# uv makes the factory's Python in the data folder on first run (internal/runtime/venv.go): it ships beside the host
# too, so a clean Mac needs neither Homebrew nor a python3 with the factory's packages. Only a real uv binary will do
# (on an agent's computer the first uv on PATH can be a shell wrapper).
UV_BIN="${UV_BIN:-}"
if [[ -z "$UV_BIN" ]]; then
  while IFS= read -r c; do
    if file -b "$c" | grep -q "Mach-O"; then UV_BIN="$c"; break; fi
  done < <(which -a uv 2>/dev/null; ls "$HOME/.local/bin/uv" /opt/homebrew/bin/uv /usr/local/bin/uv 2>/dev/null)
fi
[[ -n "$UV_BIN" ]] || { echo "package: no uv binary found; install it (brew install uv) or set UV_BIN (uv ships in the app)" >&2; exit 1; }
if otool -L "$UV_BIN" | tail -n +2 | grep -v -E "^\s*(/usr/lib/|/System/)" | grep -q .; then
  echo "package: $UV_BIN links libraries outside the system; use a standalone uv (UV_BIN=...)" >&2
  exit 1
fi

mkdir -p bin
CGO_ENABLED=1 MACOSX_DEPLOYMENT_TARGET=14.0 CGO_CFLAGS="-mmacosx-version-min=14.0" CGO_LDFLAGS="-mmacosx-version-min=14.0" \
  go build -tags production -trimpath -buildvcs=false -ldflags "-w -s -X main.version=${VERSION}" -o bin/pipeline

rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp bin/pipeline "$APP/Contents/MacOS/pipeline"
cp ../forma/target/release/forma "$APP/Contents/MacOS/forma"
cp "$(realpath "$UV_BIN")" "$APP/Contents/MacOS/uv"
cp build/darwin/icons.icns "$APP/Contents/Resources/"
[[ -f build/darwin/Assets.car ]] && cp build/darwin/Assets.car "$APP/Contents/Resources/"
cp build/darwin/Info.plist "$APP/Contents/Info.plist"
plutil -replace CFBundleVersion -string "$VERSION" "$APP/Contents/Info.plist"
plutil -replace CFBundleShortVersionString -string "$VERSION" "$APP/Contents/Info.plist"
codesign --force --deep --sign - "$APP"

STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Applications"
rm -f "$DMG"
hdiutil create -volname "Pipeline ${VERSION}" -srcfolder "$STAGE" -fs HFS+ -format UDZO -ov "$DMG" >/dev/null

(cd bin && shasum -a 256 "$(basename "$DMG")" > SHA256SUMS)
echo "package: $DMG"
cat bin/SHA256SUMS
