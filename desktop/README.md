# Pipeline (desktop)

Wails v3 host for the AI asset factory on Apple Silicon (MLX): `.app` against the checkout factory first, then a Developer ID + notarized DMG later.

The host ships the viewer and `factory_http.py` and owns port 8766. It also listens on `127.0.0.1:8777` (`PIPELINE_CONTROL_ADDR` to move it). That port is the same handler as the window. `GET /diagnostics` is the snapshot (version, paths, sidecar, factory health, 2D status, log tails, tool list). `GET /control/workflow?stem=` and `GET /control/sheet?stem=&part=` are what the window uses to choose 3D or 2D and to read the audio subject. `POST /control` runs `sheet`, `split`, `drop`, `sound`, or `speak`. The sidecar uses `generate.sh`, `~/Library/Application Support/Pipeline`, and checkout `bin/hy3d` + `.venv` — not Homebrew.

## Develop

```sh
cd desktop
npm --prefix frontend ci            # once, or after package.json changes
npm --prefix frontend run build     # React app -> frontend/dist (index.html, static/, public files)
node frontend/scripts/copy-factory.mjs
go build -o bin/pipeline
./bin/pipeline
```

The window and `:8777` serve the React app at `/`; it is the only UI (the old single-file page, `/legacy.html`, is retired). UI work without rebuilding the Go host: keep `./bin/pipeline` running and use `npm --prefix frontend run dev` (Vite on `127.0.0.1:9245`, proxying the host and factory routes to `:8777`). `npm --prefix frontend test` runs the vitest suite.

From a factory checkout the host uses `.venv` / `python3`. The installed app extracts scripts into `~/Library/Application Support/Pipeline` and runs its own Python there: on first run the `uv` shipped in the app (`Contents/MacOS/uv`) downloads CPython into `uv-python/` and makes `.venv` from `requirements.txt` (log: `out/factory_setup.log`); `/health` answers `setting_up: true` meanwhile. It needs the internet once; later launches reuse `.venv` until `requirements.txt` changes. Do not point the installed app at the git checkout.

```sh
wails3 task darwin:package PACKAGE_MANAGER=npm VERSION=0.1.0
```

## Release

Push a `v*.*.*` tag (`git tag v0.0.14 && git push origin v0.0.14`). `.github/workflows/pipeline-release.yml` runs the Go tests on an Apple Silicon runner, then `build/darwin/package.sh <version>`, and publishes `pipeline-<version>-darwin-arm64.dmg` plus `SHA256SUMS` as a GitHub Release. Run the same script locally from `desktop/` to get the DMG in `bin/`. It needs Rust's `cargo`: it builds `forma` (the 3D stage's Build step, from `../forma`) into `Pipeline.app/Contents/MacOS/forma`, and the host hands that path to the factory as `PIPELINE_FORMA`, so an installed app needs no `bin/forma`. The app is ad-hoc signed (no Developer ID), so macOS asks before the first open.

The in-app updater finds that DMG on the latest release. Installing it from the app is not implemented yet: open the DMG and drag Pipeline into Applications.

## Deps

See `deps.json`. Do not commit `weights/` or `vendor/hunyuan3d-2` binaries.
