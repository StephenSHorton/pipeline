# Pipeline app

Pipeline's desktop app: the Workbench screen (docs/design-ui.md, "Workbench") in the "Dither" look, inside a Tauri 2
shell (docs/decisions.md D15), plus the UI kit's lab pages. macOS first; nothing here needs the Windows PC.

## Layout

| Path | What it holds |
|---|---|
| `src/app/` | The Workbench: `Workbench.tsx` (state and layout), `ViewportPane.tsx`, `Inspector.tsx`, `stages.ts` (six stages onto the flow, the URL route), `facts.ts` (every inspector number, read from the asset's reports), `backend.ts` (Tauri or dev bridge), `types.ts`. |
| `src/kit/` | The parts. Each folder has the component, its CSS and a plain `.ts` file with the logic the tests cover. `tokens.css` holds the Dither tokens. |
| `src/lab/` | The lab: one page per part, at `#/<part>`. |
| `core/` | Rust crate `pipeline-app-core`: every command the app serves, with no Tauri types (settings, flow mapping and make-asset arguments, asset state, files, the runner). `src/bin/bridge.rs` is the dev bridge. |
| `src-tauri/` | The Tauri 2 shell: one `#[tauri::command]` per core command, the `run-event` event, the folder picker. |
| `scripts/` | `shot.ts` (one headless shot once the page is ready), `shots.sh` (every lab page), `a11y.ts` (keyboard pass). |

## How it runs a stage

The Workbench maps its six stages onto `bin/make-asset`'s twelve steps:

| Stage | make-asset run(s) |
|---|---|
| Concept, Generate | none: not in the flow yet (Run is disabled and the inspector says so) |
| Reduce | `--start-at reduce --stop-after unwrap` (with `--set faces=N` when the budget slider moved) |
| Bake | `--start-at unspill --stop-after parts`, then `--start-at bake --stop-after bake` (reduce and unwrap are not re-run). With delight on this loads the Marigold model. |
| Judge | `--start-at inspect --stop-after inspect` (inspect prints its checks; the judge pictures from `stages/judge/hens.py` are shown if `render/` has them, not made) |
| Export | `--start-at master --stop-after verify` |

make-asset runs as a child process group: every output line streams to the run log, the `+ command` lines it prints
give the progress, and Cancel sends SIGTERM to the whole group (then SIGKILL), so sculta and Python children stop too.
One run at a time. When a run ends the asset folder is read again.

## Settings

Tool locations live in the app settings file, never in code: `~/Library/Application Support/dev.pipeline.app/settings.json`
for the app, or the file given to the dev bridge. Every field is optional:

```json
{
  "pipeline": "/path/to/pipeline checkout (bin/make-asset, stages/flow.json); empty = the checkout the app was built from",
  "py": "/path/to/python with requirements.txt (PY)",
  "sculta": "/path/to/sculta (SCULTA)",
  "marigold_py": "/path/to/python with requirements-marigold.txt (MARIGOLD_PY)",
  "marigold_models": "/path/to/marigold weights (MARIGOLD_MODELS)",
  "pipeline_mikk": "/path/to/libmikktspace (PIPELINE_MIKK)",
  "last_asset": "the asset folder opened last"
}
```

There is no Settings screen yet (design-ui.md: not designed); edit the file.

## Build the app (no window)

```sh
cd app
bun install
CARGO_TARGET_DIR=$PWD/../target bunx tauri build --debug --no-bundle   # builds dist/ then target/debug/pipeline
```

`bunx tauri dev` and launching the built app open a window; do that only on a machine where that is wanted.

## Run in a browser (development, headless shots)

The dev bridge serves the same Rust commands over HTTP on loopback; Vite proxies `/api` to it.

```sh
CARGO_TARGET_DIR=$PWD/../target cargo build -p pipeline-app-core --bin pipeline-bridge
../target/debug/pipeline-bridge --port 5288 --settings /tmp/pipeline-settings.json --asset /path/to/asset-folder &
PIPELINE_BRIDGE=5288 bun run dev -- --port 5287 &          # pick free ports; then http://localhost:5287/
bun scripts/shot.ts "http://localhost:5287/#/workbench?stage=bake&map=normal" shots/bake.png --wait ".wb-viewport[data-shot-ready]"
```

Workbench URL: `#/workbench?stage=<concept|generate|reduce|bake|judge|export>&tool=<orbit|frame|wire|light|compare>&light=<noon|lantern|overcast>&map=<albedo|roughness|normal|ao|metallic>&asset=<folder>`.
Lab pages: `#/dither`, `#/stage-picker`, `#/budget-slider`, `#/image-compare`, `#/map-chips`, `#/pixel-loader`,
`#/viewport-toolbar`, `#/buttons`, `#/readouts`, `#/set-rail`, `#/run-log`, `#/light-rows`, `#/psx-viewport`.

## Checks

```sh
bun run typecheck                                     # TypeScript
bun test src                                          # UI logic: stages, facts, run log, viewport, kit parts
CARGO_TARGET_DIR=$PWD/../target cargo test --workspace   # Rust: state, arguments, runner with a fake make-asset
CARGO_TARGET_DIR=$PWD/../target cargo clippy --workspace --all-targets
bun run a11y http://localhost:5287                    # keyboard pass over the lab (dev server up)
bun run shots http://localhost:5287                   # lab screenshots into app/shots/ (git-ignored)
bun scripts/run-stage.ts "http://localhost:5287/#/workbench?stage=export" shots/run-export
                                                      # presses Run Export headless; before/after/log shots
```
