# Pipeline

Pipeline is a local, Mac-first tool that makes game assets in a PSX look (low-poly meshes with small pixel
textures) that still read as high fidelity, because they carry a lean set of PBR maps and are lit by modern
real-time light.

> **Status (2026-12-13): the 3D flow runs.** `bin/make-asset` takes an asset folder (dense mesh, its paint, the
> picture) through reduce, bake, delighting, per-part roughness, the master GLB and the s&box, Unreal and Roblox
> exporters. It reproduces the hen (see [First proof](#first-proof-the-hen)). The desktop app (Tauri 2) shows the
> versions of an asset side by side. Concept and Generate are built ([docs/generator.md](docs/generator.md)) and have
> run on two drawn hens: the default generator is TRELLIS.2 through trellis.cpp, behind one screen where the user accepts
> the model licences before the app opens (decisions.md D22, D29). How it is laid out:
> [docs/architecture.md](docs/architecture.md), "Repo layout".

This is a fresh rebuild. The previous implementation lives on, archived and read-only, at
[github.com/StephenSHorton/pipeline-legacy](https://github.com/StephenSHorton/pipeline-legacy). These docs
cite its files as `pipeline-legacy:<path>`.

## The bet

Don't chase generator fidelity. Instead:

1. generate a **dense** source mesh locally,
2. cut it down to a **PSX triangle budget** while keeping the silhouette,
3. **bake** a lean set of PBR maps from the dense mesh onto the low-poly cut,
4. **judge** the result in the PSX look under several lights, not as a raw mesh.

The detail lives in the dense mesh, but only the low-poly cut ships. The bake carries the detail across.

"Lean PBR" means: albedo with the lighting removed, roughness, a small normal map and ambient occlusion (AO).
Metallic only on metal. No IOR or specular maps.

"PSX look" settings such as faceting, dither and colour depth are **tunable look settings**, not fixed PS1
emulation rules.

## Any AI can work on the model

Generative models make the first version. They can't take an instruction like "make its mouth open so it can bark":
today that stretches the face instead of opening a mouth. Pipeline is built so that any AI working with the person,
a generalist such as Claude Code or GPT, can make that change itself, with first-class editing tools.

- **Nothing to install.** The app runs a small HTTP server on the Mac while it is open. Any AI can steer Pipeline at any
  point with plain `curl` calls: read an asset and its versions, look at it, edit the mesh, add parts and moving parts,
  rig and animate it, and make a new version from the result. No MCP server or plugin to set up and no lasting
  commitment: put the app on the computer, open it, and an AI can work with it. The server describes its own commands,
  so an AI can find out what it can do by asking it. It answers only this Mac, and websites cannot reach it. An MCP
  wrapper can come later as an option, never a requirement. A tool that only the app's screens can reach is a gap.
- **Generative and generalist together.** Generators are good at a whole first shape; a generalist working through
  exact tools is good at a specific change. A make uses both, and the person can ask for either.
- **sculta is here for this.** sculta is a headless 3D engine built for AI agents (CLI and MCP server). Pipeline uses it
  for the 3D core today (reduce, unwrap, bake). Editing through it is why it was chosen; its operations become
  commands on the app's server.
- **Every edit is a version.** An agent's edit lands as a new version beside the old one, with what it changed and
  why, like any other make (D16, D20).

Today only the flow's own steps use sculta. The app's commands are already served over HTTP by a development bridge
(`pipeline-bridge`, app/README.md); making that server part of the app itself, with the editing commands, is the
direction (D33).

## The stages

Five stages and an export step. A make runs them all by itself; the app shows versions side by side, never the
stages as tabs (D16).

```
1 Concept    four-view drawing sheet from one shared style brief
     |
2 Generate   dense source mesh, made locally on the Mac
     |                     \
3 Reduce     PSX budget,     \  (the dense mesh is the bake source; it never ships)
     |       silhouette kept  \
4 Bake       albedo (light removed) . roughness . normal . AO  <--+
     |                                                            | fail: re-bake,
5 Judge      PSX look, three lights, compared with the reference -+ or switch generator
     |
Export       one engine-neutral master GLB, then one exporter each for
             s&box, Unreal and Roblox
```

What runs where (Concept, Generate, Reduce, Bake and Export run today through `bin/make-asset`; Concept and Generate
are described in [docs/generator.md](docs/generator.md)). A user's photo is only a **reference**: every make from a
picture or words first draws the four-view sheet, then builds 3D from the sheet; the photo is never a view.

| Stage | Tool | Notes |
|---|---|---|
| 1 Concept | Qwen-Image-2512 (from words) or Qwen-Image-Edit-2511 (from a picture), each with lightx2v's 8-step Lightning LoRA, through mflux; ported from pipeline-legacy's drawing sheet (`pipeline-legacy:scripts/flat2d/`) | Four views on a light neutral grey, the set's style brief in every drawing (D18); the make does not wait for the drawing to be approved (D17). |
| 2 Generate | TRELLIS.2 through [trellis.cpp](https://github.com/pwilkin/trellis.cpp) (MIT, GGML on Metal), the drawn views as input; BiRefNet (MIT) cuts each view, never RMBG-2.0 | **Default (D22).** Weights download only after the user accepts each licence: DINOv3 under Meta's DINOv3 License, TRELLIS.2 and BiRefNet MIT (texts in [licences/](licences/), summary in [NOTICE](NOTICE)). Measured here on a busy machine: from four drawn views, the BiRefNet cut took 13 and 16 minutes and the build 18 and 14 (two hens, under 6 GB peak); from one view with its own alpha, about 8.5 minutes. Hunyuan3D stays a later opt-in. |
| 3 Reduce | [sculta](https://github.com/wrong-nebula/sculta) decimate + UV (LSCM unwrap, packer), or xatlas | Silhouette-weighted decimation is new work. |
| 4 Bake | `bake` in our sculta fork: our own code with Hullyeah ([wrong-nebula/hullyeah](https://github.com/wrong-nebula/hullyeah)) as reference, or Hullyeah adopted; **open**, decided by a measured trial on the hen. Hullyeah is untested. | The bake is the first thing the fork adds. |
| 5 Judge | Jolteon (untested) or an extended pipeline-legacy viewer; **open**, decided by a trial on the hen | Light-sweep renders in the PSX look. |
| Export | Per-asset folder, master GLB, three exporters | Nearest filtering may not carry through every engine (check Roblox SurfaceAppearance especially). |

Mac speed for image-to-3D, measured once on our M5 Max (2026-12-13, busy machine): trellis.cpp made one single-view
hen at the 1024 cascade in about 8.5 minutes with 4.98 GB peak memory. Others measured about 3 to 9.5 minutes at 512
on M4 Pro/Max and a base M5, several times slower under long hot batches. That is acceptable because the dense
source never ships.

## First proof: the hen

The first asset rebuilt is the hen (pipeline-legacy output folder `out/a-ps1-style-graphics-of-a-chicken-2`).
That folder is **not in git**: it is on the Mac and was not verified when these docs were written (2026-12-12,
from the PC). It is today's best result:
the silhouette and pixel albedo already carry it, but it has highlights baked into the albedo, one sheen
everywhere, no relief, and magenta key-colour bleed at the tail.

- **Proof A:** today's Hunyuan dense mesh through only the new reduce and bake.
- **Proof B** (a separate step, judged on its own): a TRELLIS.2 source from the drawing sheet. A single-view
  trellis.cpp hen on 2026-12-13 came out cleaner and whiter than the accepted Hunyuan hen (D22); the four-view
  make is the proof run in [docs/generator.md](docs/generator.md), section 12.

It passes when no highlight stays put as the light moves, comb/feathers/beak/legs differ in sheen, feather
clumps catch moving light without extra triangles, the magenta bleed is gone, the triangle count is no higher
than today's hen, and it reads the same in s&box, Unreal and Roblox. Details: [docs/roadmap.md](docs/roadmap.md).

## How the repo is organised

| File | What it holds |
|---|---|
| [README.md](README.md) | This overview. |
| [CLAUDE.md](CLAUDE.md) | Rules every agent working here follows. Read it before changing anything. |
| [AGENTS.md](AGENTS.md) | Pointer to CLAUDE.md for non-Claude agents. |
| [docs/decisions.md](docs/decisions.md) | Dated decision log with reasons, plus the verified corrections later docs rely on. |
| [docs/architecture.md](docs/architecture.md) | How the stages, the sculta fork, the models and the app fit together. |
| [docs/roadmap.md](docs/roadmap.md) | What to build, in order, starting with the hen proof. |
| [docs/design-ui.md](docs/design-ui.md) | The "Dither" UI look and the two hard component rules. Read before any UI work. |
| [docs/kit.md](docs/kit.md) | The UI parts list, including every display-only piece that skips the UI SDK and why. |
| [docs/generator.md](docs/generator.md) | The build spec for Concept, Generate and the model licence step (D22). |
| [docs/carry-over.md](docs/carry-over.md) | What to re-write from pipeline-legacy and what to leave behind. |
| [docs/research/](docs/research/) | Checked research the decisions draw on (for example Marso's and Sensei's workflow next to pipeline-legacy). |
| [sculta/](sculta/) | The sculta fork: the Rust 3D core (reduce, unwrap, bake). |
| [stages/](stages/) | The flow's stages (bake preparation, judge, export) and [stages/flow.json](stages/flow.json), every setting with its default. |
| [bin/](bin/) | `make-asset` (runs the flow for an asset folder), `build-sculta`, `test`. |
| [examples/](examples/) | Per-asset settings (the hen); no images or meshes. |
| [tools/](tools/) | Build helpers for optional tools (MikkTSpace check library, the Jolteon judge renderer). |
| [NOTICE](NOTICE) | Third-party code and model-weight licences, including opt-in weights. |
| [licences/](licences/) | The exact model licence texts the app shows (sha256 in NOTICE). |
| [LICENSE](LICENSE) | GPL-3.0 licence text. |

## Running it

```sh
bin/build-sculta                                  # Rust: builds target/release/sculta
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
PY=.venv/bin/python .venv/bin/python bin/make-asset path/to/asset    # see examples/hen/ and stages/flow.json
PY=.venv/bin/python bin/test --rust               # all test suites
```

Delighting (Marigold, opt-in weights) needs a second Python from `requirements-marigold.txt` (`MARIGOLD_PY`) and the
weights: in the app, Settings, Models; by hand, `stages/bake/delight/get_weights.py` and
`MARIGOLD_MODELS`. See [NOTICE](NOTICE).

Making from a picture or words (Concept and Generate) needs trellis.cpp built by `bin/build-trellis`
and the drawing Python made by `bin/setup-concept`. The app opens once you accept the model licences and
downloads weights only when you press Download in Settings; run by hand, `bin/make-asset` uses only the paths in its environment (`TRELLIS_CLI`,
`TRELLIS_MODELS`, `CONCEPT_PY`, `QWEN_IMAGE`, `QWEN_EDIT`, ...; [docs/generator.md](docs/generator.md), section
7.2) and never downloads.

## Licence

Pipeline's code is **GPL-3.0-or-later** (see [LICENSE](LICENSE)). The assets Pipeline generates are yours and
are not covered by the GPL. Model weights keep their own licences and are never committed. The default make's
weights download only after you accept the licences in the app (DINOv3 under Meta's DINOv3 License; TRELLIS.2 and
BiRefNet MIT; Qwen Apache-2.0); weights with terms that limit where they may be used, such as Tencent Hunyuan, are
opt-in. All are listed in [NOTICE](NOTICE).
