# Pipeline

Pipeline is a local, Mac-first tool that makes game assets in a PSX look (low-poly meshes with small pixel
textures) that still read as high fidelity, because they carry a lean set of PBR maps and are lit by modern
real-time light.

> **Status (2026-12-13): the 3D flow runs.** `bin/make-asset` takes an asset folder (dense mesh, its paint, the
> picture) through reduce, bake, delighting, per-part roughness, the master GLB and the s&box, Unreal and Roblox
> exporters. It reproduces the hen (see [First proof](#first-proof-the-hen)). Concept, Generate and the app are not
> built yet. How it is laid out: [docs/architecture.md](docs/architecture.md), "Repo layout".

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

## The stages

Five stages and an export step. (The UI's six-stage picker in [docs/design-ui.md](docs/design-ui.md) is the same
list: the five stages plus Export.)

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

What runs where (Reduce, Bake and Export run today through `bin/make-asset`; Concept and Generate are planned):

| Stage | Planned tool | Notes |
|---|---|---|
| 1 Concept | Qwen-Image-2512 + Qwen-Image-Edit-2511, as in pipeline-legacy's drawing sheet (`pipeline-legacy:scripts/flat2d/`) | Clean light-grey background; subject fills at least half the frame. |
| 2 Generate | TRELLIS.2 through a Mac port ([trellis.cpp](https://github.com/pwilkin/trellis.cpp), [trellis2mlx](https://github.com/lyonsno/trellis2mlx)); Hunyuan3D as an explicit opt-in | **Untested here.** On hard-surface props, every image-to-3D model tried (Hunyuan, TRELLIS.2, GLB-Coder) lost to a code-built route in pipeline-legacy (issue #351), so trial it on organic subjects first. Its DINOv3 encoder weights are under Meta's own licence (see [docs/decisions.md](docs/decisions.md)). |
| 3 Reduce | [sculta](https://github.com/wrong-nebula/sculta) decimate + UV (LSCM unwrap, packer), or xatlas | Silhouette-weighted decimation is new work. |
| 4 Bake | `bake` in our sculta fork: our own code with Hullyeah ([wrong-nebula/hullyeah](https://github.com/wrong-nebula/hullyeah)) as reference, or Hullyeah adopted; **open**, decided by a measured trial on the hen. Hullyeah is untested. | The bake is the first thing the fork adds. |
| 5 Judge | Jolteon (untested) or an extended pipeline-legacy viewer; **open**, decided by a trial on the hen | Light-sweep renders in the PSX look. |
| Export | Per-asset folder, master GLB, three exporters | Nearest filtering may not carry through every engine (check Roblox SurfaceAppearance especially). |

Mac speeds for image-to-3D were measured by others on M4 Pro/Max and a base M5, not on our M5 Max: about 3 to
9.5 minutes per textured asset at 512 on a cool machine, several times slower under long hot batches. That is
acceptable because the dense source never ships.

## First proof: the hen

The first asset rebuilt is the hen (pipeline-legacy output folder `out/a-ps1-style-graphics-of-a-chicken-2`).
That folder is **not in git**: it is on the Mac and was not verified when these docs were written (2026-12-12,
from the PC). It is today's best result:
the silhouette and pixel albedo already carry it, but it has highlights baked into the albedo, one sheen
everywhere, no relief, and magenta key-colour bleed at the tail.

- **Proof A:** today's Hunyuan dense mesh through only the new reduce and bake.
- **Proof B** (a separate step, judged on its own): a TRELLIS.2 source from the same drawing sheet.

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
| [docs/carry-over.md](docs/carry-over.md) | What to re-write from pipeline-legacy and what to leave behind. |
| [docs/research/](docs/research/) | Checked research the decisions draw on (for example Marso's and Sensei's workflow next to pipeline-legacy). |
| [sculta/](sculta/) | The sculta fork: the Rust 3D core (reduce, unwrap, bake). |
| [stages/](stages/) | The flow's stages (bake preparation, judge, export) and [stages/flow.json](stages/flow.json), every setting with its default. |
| [bin/](bin/) | `make-asset` (runs the flow for an asset folder), `build-sculta`, `test`. |
| [examples/](examples/) | Per-asset settings (the hen); no images or meshes. |
| [tools/](tools/) | Build helpers for optional tools (MikkTSpace check library, the Jolteon judge renderer). |
| [NOTICE](NOTICE) | Third-party code and model-weight licences, including opt-in weights. |
| [LICENSE](LICENSE) | GPL-3.0 licence text. |

## Running it

```sh
bin/build-sculta                                  # Rust: builds target/release/sculta
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
PY=.venv/bin/python .venv/bin/python bin/make-asset path/to/asset    # see examples/hen/ and stages/flow.json
PY=.venv/bin/python bin/test --rust               # all test suites
```

Delighting (Marigold, opt-in weights) needs a second Python from `requirements-marigold.txt` (`MARIGOLD_PY`) and the
weights fetched by you (`stages/bake/delight/get_weights.py`, `MARIGOLD_MODELS`); see [NOTICE](NOTICE).

## Licence

Pipeline's code is **GPL-3.0-or-later** (see [LICENSE](LICENSE)). The assets Pipeline generates are yours and
are not covered by the GPL. Model weights keep their own licences; any with restrictive terms are opt-in and
listed in [NOTICE](NOTICE).
