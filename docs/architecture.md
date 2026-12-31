# Pipeline architecture

This document describes Pipeline from start to finish: what each stage does, what goes in and comes out, which tool
or model runs it, how it runs on the Mac, and what is carried over from the old code versus what is new work.

Related docs:

- `docs/decisions.md`: what is decided, plus the verified corrections. It wins where this doc disagrees.
- `docs/carry-over.md`: what to port from pipeline-legacy, and how.
- `docs/roadmap.md`: the work in order, as milestones.
- `docs/design-ui.md`: the app's look ("Dither") and the component rules.
- `docs/kit.md`: the UI parts list.
- `docs/research/sculta.md` and `docs/research/marso-and-sensei.md`: the research behind the sculta and
  context sections (raw; `docs/decisions.md` overrides them).

## Names used here

| Name | What it is |
|---|---|
| **Pipeline** | This product: a local tool that turns a picture or a prompt into a game-ready 3D asset. This repo (github.com/StephenSHorton/pipeline, GPL-3.0-or-later) rebuilds it from scratch. |
| **pipeline-legacy** | The old Pipeline repo (github.com/StephenSHorton/pipeline-legacy, formerly `ai-asset-pipeline`; archived, read-only). Paths written `pipeline-legacy:<path>` point into its `main` branch. Its own code was MIT. |
| **The hen** | The first proof asset: pipeline-legacy `out/a-ps1-style-graphics-of-a-chicken-2/`. `out/` is gitignored, so the files exist only on Stephen's Mac. |
| **sculta** | A headless polygon-modelling engine written in Rust (github.com/wrong-nebula/sculta). It is **Forma** renamed. pipeline-legacy's `forma/` folder is an MIT fork of Forma v0.4.1 (commit 53bfeb4). Upstream was GPL-3.0-or-later from v0.4.2 to v0.5.1 and is MIT again since v0.6.0; our copy is from the GPL time. |
| **Hullyeah, Jolteon, BoneDry** | Tools by sculta's author: a mesh baker and UV tool, a renderer, and a skinned-glTF exporter. All are **untested** here. |
| **Marso / Sensei** | Marso Studio is a hosted asset-generation service. Sensei (`UnrealSensei/sensei-environment-workflow`, MIT) is an agent workflow built on Marso. We copy some of their working methods, not their code. |
| **PSX look** | The visual target: PlayStation 1 style low-poly meshes with small pixel textures, lit by modern lighting. |
| **Master GLB** | The one engine-neutral output file per asset. Every engine exporter starts from it. |

## The bet

Pipeline makes **PSX-looking assets (low-poly, pixel textures) that read as high fidelity under modern lighting.**
It does not chase generator fidelity. Instead it works in four steps:

1. Generate a **dense source mesh**. It is only ever used as the source for baking and is never shipped.
2. **Reduce** it to a PSX triangle budget, spending the triangles on the silhouette.
3. **Bake** a lean set of PBR maps from the dense mesh onto the low-poly cut.
4. **Judge** the result in the PSX look under moving light.

Faceting, dither and colour depth are **look settings to tune** on the hen. They are not fixed PS1 rules.

**Lean PBR** means a small set of maps:

- albedo with the lighting removed
- roughness
- a small normal map
- AO (ambient occlusion)
- metallic, only on metal parts

There is no IOR or specular map.

**Mac-first.** Every stage runs on Stephen's MacBook (M5 Max, 128 GB unified memory). Nothing may depend on CUDA-only
code. The Windows PC (Nvidia) may become an optional worker later, but it is not required.

**Untested:** no source we found has run any of these models on an M5 Max with 128 GB. The memory headroom claims
below are extrapolated from smaller Macs.

## Repo layout (2026-12-13)

One folder per kind of code. The 3D core is Rust; the stages around it are Python scripts run as separate processes;
one entry command runs them in order for an asset folder.

| Path | What it holds |
|---|---|
| `sculta/` | The sculta fork (Rust workspace), brought in with its upstream history at upstream main `95595b2`, plus the fork's `reduce`, `unwrap` and `bake` commands. Rebase on upstream on purpose (`git subtree pull --prefix=sculta`). Built by `bin/build-sculta` into `target/release/sculta`. |
| `stages/flow.json` | Every flow setting with its default and a note. Nothing asset-specific. |
| `stages/bake/` | Paint preparation before the sculta bake: `unspill.py` (key-colour spill), `delight/` (3D delighting with Marigold, opt-in), `match.py` (hues, and what delighting lifted too far, back to the drawing's), `parts.py` (per-part roughness map). |
| `stages/judge/` | `inspect.py` (checks a finished GLB from the file alone), `check_uv.py` (an independent UV check sharing no code with `sculta unwrap`), `compare.py` (a version's model beside each view of its drawing, D63), `hens.py` (judge picture sheets through the patched Jolteon; camera and shots come from the asset's `judge.json`). |
| `stages/edit/` | The edit worker (D33, D36, D37): `worker.py` holds one edit session's model and answers the app core over JSON lines (docs/edit-worker.md). `model.py` (the session's model and summary), `raster.py` (look and frames pictures), `where.py` (selections), `carve.py` (cut), `paint.py` (paint under triangles), `rigging.py`, `clips.py` (keys, eases, posing), `moves.py` (gallop, jump, attacks, flinch and death, carried over from the curves in `moves_data/`, D84), `pack.py` (the compact master writer and asset.json). The animate work's library came with it (`body.py`, `skeleton.py`, `skin.py`, `motion.py`, `cut.py`, `openings.py`, `check.py`, `write.py`, `run.py`, with its tests): not a flow step. |
| `stages/export/` | `master/` (master GLB + `asset.json`, `check_master.py`, M9 contract), `sbox/`, `unreal/`, `roblox/` (one exporter each, its `settings.json`, its checker, its tests), `verify/` (an independent checker sharing no code with the exporters). |
| `tools/trellis-cpp/` | Our patches to trellis.cpp (applied by `bin/build-trellis`), its MIT licence, and the check that a patched step gives the same numbers. |
| `bin/` | `make-asset` (the entry command), `build-sculta`, `test`, `build-trellis` (builds trellis.cpp into `target/trellis-cpp`) and `setup-concept` (the drawing Python). |
| `stages/models.json` | Every model Pipeline can use, each file pinned by repository, revision, size and sha256, with its licence text and that text's sha256 (generator.md section 3). |
| `stages/concept/`, `stages/generate/` | The drawing of the four-view sheet; the BiRefNet cut, edge clean, `trellis-cli` build and the `source` check, which also turns a generated mesh to its drawn front (generator.md sections 7 and 8). |
| `licences/` | The model licence texts the app shows before a download, byte for byte from their sources (sha256 and sources in NOTICE). |
| `app/` | The desktop app (D15): `src/` the React front end (the screens in `src/screens/`, the UI kit in `src/kit/`, its lab in `src/lab/`), `core/` the Rust crate with every app command (asset state, make-asset runs, files, settings) and the dev bridge, `src-tauri/` the Tauri 2 shell over it. See `app/README.md`. |
| `tools/` | Build helpers for optional tools: `mikktspace/` (the MikkTSpace C library for the tangent comparison, and `golden.py`, which makes the bake tests' tangent goldens), `jolteon/` (the judge renderer: pinned upstream plus `nearest.patch`). |
| `examples/<asset>/` | Per-asset settings only (`settings.json`, `parts.json`, `judge.json`); never images, meshes or outputs. |
| `tests/` | Tests of the entry command (stand-in tools, no assets). Each exporter's own tests sit in its folder. |
| `target/` | Build output and test scratch (git-ignored). |

**An asset folder** holds the inputs (`shape.glb` dense unpainted, `paint.glb` dense painted, `photo.png`), the
asset's `settings.json` (overrides of `stages/flow.json`) and any per-asset files it names. `bin/make-asset ASSET_DIR`
runs, in this order: unspill, delight (opt-in), match (generated assets: the hues back to the drawing's), parts, `sculta reduce` (an animal twice, unless `joint_rings` is 0: the second cut keeps rings of edges where its legs bend, D68), `sculta unwrap`, `sculta bake` (three reliefs),
inspect, master (+ check), the s&box, Unreal and Roblox exporters, and optionally the independent checker. Output goes
to `ASSET_DIR/out/`, the export to `ASSET_DIR/out/export/<stem>/`. Tool paths are machine settings from the
environment (`PY`, `SCULTA`, `MARIGOLD_PY`, `MARIGOLD_MODELS`, `PIPELINE_MIKK`, `PIPELINE_JOLTEON`), never asset
settings (with a generator, also `TRELLIS_CLI`, `TRELLIS_MODELS`, `CONCEPT_PY`, `QWEN_IMAGE`, `QWEN_EDIT` and their
LoRA paths; generator.md section 7.2). Assets and the hen's inputs are never in git (Hunyuan output is licence-restricted); tests that need the
hen read it from `PIPELINE_ASSETS` (default: a `pipeline-assets` folder beside the repo) and skip without it.

## The flow

```
Concept ──> Generate ──> Reduce ──> Bake ──> Judge ──> Export
 4-view       dense       PSX        maps     PSX look   master GLB
 sheet        source      budget     from     3 lights   ├─ s&box
                │                    dense      │        ├─ Unreal
                └── dense mesh ──────> ^        │        └─ Roblox
                    (bake source only)          │
                                  fail: re-bake, or switch generator
```

The detail lives in the dense mesh, but only the low-poly cut ships. The bake carries the detail across.

---

## Stage 1: Concept

**What and why.** The concept stage draws a **four-view sheet** (front, right, back, left) of one subject, from
words, a picture, or both, in the set's style. A user's photo is only a **reference**: every make from a picture or
words draws this sheet first and builds 3D from the sheet; the photo is never one of the views. A good drawing is
the cheapest place to fix shape and style, and the generator bakes the picture's light and background into its
texture, so a clean, evenly lit sheet means less delighting later. The make does not wait for the drawing to be
approved (D17); it shows as soon as it exists, with Stop and "Redraw with this note" beside it.

The build spec is [generator.md](generator.md), section 8. Summary:

| | |
|---|---|
| Input | Words (`prompt`), a picture (`reference`, copied into the asset folder), or both; plus the set's plain-text style brief (`set.json` "brief", D18) |
| Output | `concept/`: `sheet.png` (a 2 x 2 grid, 1152 px), `views/<id>.png` (each panel as RGB on the grey ground, not cut out), `prompt.txt`, `concept.json` (seed, views, flaws, notes, what was not checked) |
| Tool | Words only: Qwen-Image-2512. A picture: Qwen-Image-Edit-2511, the picture as the reference. Each with lightx2v's 8-step Lightning LoRA, CFG 1, through mflux 0.23.0 in its own Python (`bin/setup-concept`). One drawer per process; it exits before Generate loads (one big model at a time). |
| Licence | Apache-2.0, including the Lightning LoRAs; accepted on the app's first screen like every model (generator.md section 3.2). Qwen-Image 2.1 Turbo is research-only and is never used. |
| Mac status | Built, and run on this Mac: a sheet from the hen picture took 147 s in one try and 262 s in two; 52 GB peak memory footprint (measured once). The Qwen weights are already in this Mac's Hugging Face cache and are adopted by hash, not downloaded again. |
| Background | Light neutral grey `#C8C8C8`; mid grey `#8C8C8C` for light subjects; never a colour, never dark (Sensei's rule). The old magenta key left casts on grey metal and the magenta bleed on the hen's tail. |

**Checks, no model:** the sheet is split at the empty bands nearest the grid lines. Hard flaws (a view empty, in
pieces, under 50% of the cell height, off in colour, cut off by an edge, run into the next view, or the right view not mirroring the left) are redrawn once
with a new seed; a side view that still fails is left out of Generate with a warning (one that is only cut off, run into the next or drawn at an angle is used, with a warning); a failing front fails the
step. When both side views are drawn facing the same way, the front and back views say which one is right, and it is
mirrored into the other, with a warning: right for a subject that is the same on both sides, wrong for one that is not. Where they
do not say, the warning calls it a guess (generator.md section 8). **Not checked, and said so in the log:** facing, likeness to the photo and captions. Legacy checked these
with a local vision model (`pipeline-legacy:scripts/facing.py`, `pipeline-legacy:scripts/flat2d/photo.py`);
Pipeline has no vision model in its registry yet.

**Ported from pipeline-legacy** (read and re-written, cited in the code):

- `pipeline-legacy:scripts/flat2d/pose.py` (`sheet_prompt`, `sheet_views`, `pose_for`), with every "magenta
  #FF00FF" replaced by the grey ground.
- `pipeline-legacy:scripts/flat2d/views.py` (`split_sheet`, `check_panels` without its vision-model parts).
- `pipeline-legacy:scripts/flat2d/optional.py` (the two Qwen drawers, the CFG-1 samplers, `PHOTO_LEAD`, the redraw
  loop). `pipeline-legacy:scripts/flat2d/sheet.py` holds only model ids and licences.
- `styled_prompt()` at `pipeline-legacy:scripts/projects.py:449` (defined but never called there), text only: the
  brief goes in front of every drawing as `Style: <brief>.`, with no palette (D18).

**Not ported:** `pipeline-legacy:scripts/lift-subject.swift` (Apple Vision cut-out). The cut moves to Generate,
where BiRefNet is the only background remover (D22).

**Still to build after the spec:** the **fill-ratio gate** aims for 70% (the spec fails under 50%); a
**side-by-side set review** of all a set's sheets (the Set screen's Sheets tab, design-ui.md). Under D17 the review
does not hold a make.

## Stage 2: Generate source

**What and why.** This stage makes a **dense source mesh** with a rough texture. It only has to carry shape and
surface detail for the bake, because it is never shipped. Generator fidelity is therefore not the goal.

**Route by shape difficulty, not by object category.** This is Sensei's rule (sensei `WORKFLOW.md` lines 104-119):

| Shape | Route |
|---|---|
| Simple, spun, jointed, precise or repeated shapes | Model them in sculta (the Build lane) |
| Moulded, soft or organic shapes, and clutter piles | Generate them |
| Fine airy foliage (ferns, grasses) and readable text | Never generate them |

**Default generator (D22): TRELLIS.2-4B** (Microsoft, github.com/microsoft/TRELLIS.2) through
**[trellis.cpp](https://github.com/pwilkin/trellis.cpp)** (MIT, C++/GGML on Metal, no Python), built by
`bin/build-trellis` at a pinned commit. The build spec is [generator.md](generator.md), sections 6 and 7.

| | |
|---|---|
| Input | The drawn views from Concept (`front`, `right`, `back`, `left`), each passed to `trellis-cli` with its camera angle. Escape hatch, not the default: the asset setting `"concept": 0` feeds one picture straight in as a single front view. |
| Output | `generate/source.glb`: a dense mesh with UVs, base colour, metallic and roughness, capped at 190,000 faces (sculta imports at most 200,000). There is **no normal map**; normals come from our bake. |
| Inside | 1. **Cut**: BiRefNet (MIT) cuts each view off its ground, in one `trellis-cli --bg-only` call. Never RMBG-2.0 (CC BY-NC), never Apple Vision. 2. **Clean**: hard alpha, edge colour pulled from inside, key-colour lean removed (a port of `pipeline-legacy:scripts/key_spill.py`). 3. **Build**: `trellis-cli` with a fixed seed, `--res 1024`, `--faces 190000`, `--webp off`. |
| Then | Step **`source`** checks every source, generated or dropped: the face limit, a flat card, a sheet through the middle, and for a generated one a missing end, a big hole into its hollow body and a part both opposite drawn views have that the model lacks (a wheel, a leg); the asset's kind (animal, character, vehicle, building, plant or prop, guessed from the words when not set) sets the triangle budget and lets a building be open underneath (stages/common/kinds.py, D34); it turns a generated mesh to the drawn front (its outline against the drawn views, no model) and can stand it on the ground. A failed generated source stops the make before anything is baked. |
| Licences | trellis.cpp and the TRELLIS.2 weights MIT; BiRefNet MIT; the **DINOv3 image encoder under Meta's DINOv3 License**. The weights download only after the user accepts the licences on the app's first screen (D29; generator.md sections 3 to 5; texts in `licences/`; summary in NOTICE). Agents never accept. |
| Weights | Full-precision GGUF files from `ilintar/trellis2-gguf` (an ungated third-party conversion, pinned by revision and sha256; Meta's terms still apply to its `dinov3.gguf`), about 15 GB. |

**Measured on the M5 Max (2026-12-13, busy machine, 1024 cascade):** one single-view hen, about 8.5 minutes and
4.98 GB peak memory, the make with delight about 21 minutes more. Two hens from four drawn views: BiRefNet cut 12.8
and 16.2 minutes (5.7 and 5.9 GB), build 18.1 and 14.4 minutes (5.7 and 4.3 GB). Others measured 3 to 9.5 minutes at 512
on smaller Macs, several times slower under long hot batches. That is acceptable because the source never ships.

**Found in the trials, now in the code:**

- The drawn front does not always end up at +Z: one four-view hen did, the other came out a quarter turn off and too
  long for its height. The `source` step turns it back; when the outlines cannot tell, it warns and leaves the mesh as
  built. Why the generator does this is not known.
- `--seed` defaults to random (although `--help` says 42): every make passes its own seed.
- The raw hen cut-out (soft alpha, magenta key fringe) came out as a flat card or a sheet through the middle. Hard
  alpha fixed the shape but left a magenta speck on the comb, hence the clean step.
- TRELLIS.2 paints metallic about 0.51 everywhere: generated assets start with metallic 0 in their own settings.
- The model stood below the ground (lowest point y = -0.41): generated assets start with `ground` on.
- `inspect.py` said "nothing is metal" where `check_master.py` said "100% metal": one shared metal rule replaces
  both (generator.md section 10).

**Untested here, said plainly:** four views against one on the same hen (trellis.cpp's own test found four views cut
colour error but slimmed the outline), a quiet machine, a sheet drawn from words taken through to 3D, and anything
other than the hen. On
hard-surface props every image-to-3D model tried (Hunyuan, TRELLIS.2, GLB-Coder) lost to a code-built route in
pipeline-legacy (#351; pipeline-legacy:docs/where-we-are.md).

**Ruled out (D22):** trellis-mac (PyTorch MPS: 22 GB peak on this Mac, painted the hen yellow, RMBG-2.0 by default,
stale since April), and any path that downloads RMBG-2.0 or nvdiffrast.

**Not taken further:** trellis2mlx (MLX; 63.8 GiB peak at 768, measured by others) and Microsoft's own TRELLIS.2
(needs Nvidia; Pipeline is Mac-only).

**Alternatives:**

| Model | Licence | Mac status | Use |
|---|---|---|---|
| Hunyuan3D-2mv (multi-view shape) | Tencent Hunyuan Community License | Runs on MPS in pipeline-legacy through the official repo (pipeline-legacy:scripts/shape_mv.sh, `vendor/hunyuan3d-2`) | **A later opt-in; not built now** |
| Hunyuan3D 2.0/2.1 via Hunyuan3D-MLX (github.com/ZimengXiong/Hunyuan3D-MLX, port is MIT) | Tencent Hunyuan Community License | Works. Shape about 22 s / 7.3 GB; 2.1 PBR paint 344 s / about 39 GB (measured by others) | **A later opt-in; not built now** |
| Pixal3D (TencentARC, github.com/TencentARC/Pixal3D) | MIT; bundled DINOv3 under Meta's licence | Runs through `trellis.cpp --model pixal3d`. Single view only; needs `--fov` because MoGe-2 is not ported. | When the result must match one picture closely; untested here |
| Hi3D V1.0 MLX (huggingface.co/devin-lai/Hi3Dv1.0-mlx) | Hi3D Open License plus the Hunyuan 2mini licence | Works on the M5 family (measured by others) | Optional geometry refiner; no textures |
| BLIP-3D, PartPacker | Non-commercial | BLIP-3D is CUDA-only | **Excluded** |

**The Tencent licence**, which covers Hunyuan 2.x, Omni, Part and Delight, has three conditions:

- It excludes the EU, the UK and South Korea.
- Above 1M monthly active users, a separate licence from Tencent is needed. This is not a hard cap.
- Outputs must not be used to improve other AI models, other than Hunyuan derivatives.

Source: https://raw.githubusercontent.com/Tencent-Hunyuan/Hunyuan3D-2.1/main/LICENSE. This is why Hunyuan is not
the default.

**Carried over from pipeline-legacy:**

- **Four-view input to shape generation.** Marso charges extra for this. pipeline-legacy:scripts/shape_mv.sh fed
  the views to Hunyuan3D-2mv; Generate feeds them to trellis.cpp (up to 12 views).
- The hen's existing Hunyuan dense mesh is reused as-is for Proof A.

**Later:** a retry ladder (after a failed review, retry the same views on a second generator before redrawing;
Marso's advice: "re-run the same image through a different generator before changing the image"). It needs a
second generator, so it waits for the Hunyuan opt-in or another one.

## Stage 3: Reduce

**What and why.** This stage cuts the dense mesh to a **PSX triangle budget**, spending the triangles on the
outline, because the silhouette is what carries the PSX read. It then UV-unwraps the low-poly cut at a **fixed texel
density per set**, so that assets in the same set share one pixel size. `sculta unwrap --lines` also reads the paint that the
bake will use and turns each chart so that painted lines, such as the gaps between planks, run along the pixels
([generator.md](generator.md) section 13).

| | |
|---|---|
| Input | Dense mesh GLB, a triangle budget, the texture size picked for the asset (decisions.md D28), and the painted dense mesh (for the direction of its lines only) |
| Output | Low-poly GLB with new UVs, plus a texel-density report (JSON) |
| Tool | sculta fork: QEM `decimate`, plus LSCM unwrap and the MaxRects packer (`crates/sculta-core/src/uv.rs` upstream) |
| Alternatives | xatlas (MIT, C++, no GPU; already used by trellis.cpp and by legacy reduce); QuadriFlow (MIT); Instant Meshes (reported BSD-3, LICENSE not read); trellis.cpp's all-quad path |
| Mac status | sculta builds with cargo on macOS. Release binaries are Linux-only, and upstream CI runs only on Ubuntu, so the Mac build is **untested** by upstream. |
| Licence | our sculta copy GPL-3.0-or-later (upstream MIT since v0.6.0); xatlas MIT |

**Carry over from pipeline-legacy:**

- The idea of rebaking from the finished model in pipeline-legacy:scripts/psx_lowpoly.py, which today decimates to
  `--faces` (default 1,200), re-unwraps with xatlas and rebakes by nearest point.
- The xatlas re-unwrap in pipeline-legacy:scripts/reduce_mesh.py.

**Leave behind:**

- Strict PS1 emulation as the only output of `psx_lowpoly.py`, with fixed 15-bit colour and fixed flat faces. These
  become tunable settings.
- Hard-coded metallic 0 / roughness 1. It appears in:
  - pipeline-legacy:scripts/reduce_mesh.py:179
  - pipeline-legacy:scripts/psx_lowpoly.py:767
  - pipeline-legacy:scripts/stylize_pixel.py:344
  - pipeline-legacy:scripts/workbench/mesher.py:300
  - pipeline-legacy:scripts/forma_build.py:280

**New work:**

- **Silhouette-weighted decimation**: spend error budget on outline edges seen from the judge views.
- **Fix decimation on many-piece meshes.** In the 12-02 trial, Forma stopped at 5,179 faces when 1,200 were asked.
- **A texel-density report**: island count, stretch, texel density and wasted space.

## Stage 4: Bake

**What and why.** This is the heart of the bet and the stage with the most new work. It **ray-casts from the
low-poly cut onto the dense mesh** and writes the lean PBR maps:

- normal map (tangent space)
- AO
- albedo with the lighting removed
- roughness
- metallic, where the part is metal

Maps are 128 to 1024 px, as picked (decisions.md D28), and use **nearest filtering**. The normal map lets feather clumps catch moving light without
adding triangles. Delit albedo stops highlights from staying put when the light moves.

| | |
|---|---|
| Input | Low-poly GLB (UVs), dense mesh GLB (with its texture and any generator PBR), a cage distance, a map size |
| Output | Low-poly GLB with `baseColorTexture`, `metallicRoughnessTexture`, `normalTexture` (with MikkTSpace tangents) and `occlusionTexture`; the same maps as PNG |
| Tool | **In the repo today:** `sculta bake` in our sculta fork (`sculta/crates/sculta-cli/src/bake.rs`, `sculta-core/src/bake/`), our own bake with parts taken from Hullyeah (listed in `sculta/NOTICE`): normal (MikkTSpace frame), occlusion and colour, plus metallic-roughness passed through from the dense paint. It follows the M2 trial's pick ("port it into our sculta fork", pipeline-assets `trials/hullyeah/REPORT.md`). `docs/decisions.md` still lists "our own bake or Hullyeah" as open: that entry needs Stephen's ruling, and wins until then. |
| Alternatives | Hullyeah as-is (github.com/wrong-nebula/hullyeah, MIT/Apache); Blender Cycles "Selected to Active" bake (works on Apple GPUs through Metal, but means keeping Blender in the core, which the plan avoids) |
| Mac status | Our bake: runs on the M5 Max (the hen, 2026-12-12/13; see roadmap M4/M5 status). Hullyeah as-is: bakes on the CPU (`bake_pbr_maps(low, high, ...)`); Metal is opt-in (`--features gpu`) and only speeds up raytraced AO. Only its READMEs and that file were read, so it is **untested**. |
| Licence | Our fork: GPL-3.0-or-later. Hullyeah: MIT/Apache. MikkTSpace: zlib. |

**Where roughness and metallic come from** (pick by measurement on the hen):

| Source | Licence | Notes |
|---|---|---|
| Generator PBR | TRELLIS.2: MIT. Hunyuan 2.1 paint: Tencent licence. | Transfer it through the bake |
| Marigold-IID-Appearance v1.1 (huggingface.co/prs-eth/marigold-iid-appearance-v1-1) | Weights CreativeML OpenRAIL++-M; code Apache-2.0 [snippet only] | Gives albedo, roughness and metallic per view. Runs through diffusers `MarigoldIntrinsicsPipeline`; the model card says "use mps for Apple", but **MPS is untested**. |
| Material class from a local vision model | n/a | Clamps metallic to 0 or 1 per part |
| RGB↔X | Adobe Research License, non-commercial | **Excluded** |

**Delighting in 3D (new).** Legacy delighting is 2D only (pipeline-legacy:scripts/delight.py: edge-aware
log-luminance). It cannot tell shade from a dark material; it failed on the cow and the melon. The new route:

1. Render the baked low-poly from N views.
2. Run per-view intrinsic decomposition to split light from colour, for example Marigold-IID-Lighting (albedo,
   shading, residual) or Marigold-IID-Appearance.
3. Fuse the views back into the UVs with pipeline-legacy:scripts/seam_bake.py's view selection (per-triangle
   labels with a Potts smoothness term) and gain solve.
4. Use the known normals plus a spherical-harmonics light fit to separate shading from colour.

**Carry over from pipeline-legacy:**

- pipeline-legacy:scripts/seam_bake.py: view selection, gain solve and seam levelling, following Waechter et al.
  2014, "Let there be color!". Port it; tests are in pipeline-legacy:tests/test_seam_bake.py.
- pipeline-legacy:scripts/keep_colours.py `set_surface()` (line 292): real metal and roughness values for Forma
  Builds.
- pipeline-legacy:forma/src/export.rs: already writes per-material metallic/roughness factors and MR, normal and
  emissive textures.
- pipeline-legacy:scripts/inspect_glb.py: map-presence checks. Extend them to normal, occlusion and tangents.

**New work:**

- The bake itself: ray cast with a cage onto the shipped cut's own normals (faceted or smooth), MikkTSpace
  tangents, and normal + AO + colour + roughness/metallic channels. This replaces the legacy KD-tree nearest-point
  rebake in pipeline-legacy:scripts/reduce_mesh.py; it is new code, not a parameter change.
- Delighting in 3D (above).

## Stage 5: Judge

**What and why.** This stage renders the asset **in the PSX look under three lights and a slow turntable**, and
compares it with the reference and with the rest of its set. A PSX asset only proves the bet if it holds up under
moving light. When the judge fails, the loop goes back to re-bake or to switch generator.

| | |
|---|---|
| Input | Low-poly GLB with maps, the reference views, the set's approved neighbours, a light rig |
| Output | Render sheets (PNG), a turntable (video or frame strip), a review report (JSON) |
| Tool | **Jolteon trial** (MIT; CPU, Metal and Vulkan backends; path tracing; turntables; no releases). If it fails the trial, extend legacy's viewer. |
| Mac status | Jolteon: **untested**. The legacy SceneKit preview works today. |
| Licence | Jolteon MIT |

**QA views to include**, copied from Marso:

- rotating light or HDRI
- normals only
- no albedo
- wireframe
- normal map on/off

**Carry over from pipeline-legacy:**

- pipeline-legacy:scripts/workbench/review.py and its checks (tests in pipeline-legacy:tests/test_workbench_review.py).
- pipeline-legacy:scripts/mv_orient.py (an IoU check of the mesh against the views).

**New work:**

- **Light-sweep render**: three lights plus a turntable, old asset beside new.
- **Sensei's generator-failure checklist** (sensei `generated-intake.md` step 13) as review checks:
  - transparent parts baked opaque
  - emissive parts painted into the texture
  - fine foliage returned as lumps
  - empty containers
  - invented depth on boxy panels
  - brand text
  - speckling on flat panels
  - duplicated or missing features
  - fused moving parts
  - wrong scale
- **Judge in place**: see "Context and consistency".

## Stage 6: Export

**What and why.** This stage writes **one engine-neutral master GLB**, then runs a small exporter per engine.
Keeping one master means a fix happens once.

| | |
|---|---|
| Input | The judged low-poly GLB with its maps, and the rig if any |
| Output | `export/` folder per asset: master GLB, `asset.json`, and one subfolder per engine |
| Tool | Our own exporters. A rigged model for s&box is an FBX we write ourselves (D67). |

**Carry over from pipeline-legacy:**

- One folder per asset, with an `asset.json` saying what each file is: pipeline-legacy:scripts/export_asset.py.
- The PSX `.obj` axis rules for s&box: `--up y` keeps glTF axes, and s&box's importer converts them itself
  (pipeline-legacy:scripts/psx_lowpoly.py docstring).

**New work:** three exporters (see "Export targets").

---

## sculta at the core

sculta is the headless 3D core. We fork it and add what it lacks, the bake first. Blender's source is a usable
reference (GPL-2.0-or-later), so code ideas can be taken from it.

**What sculta does well:**

- Booleans/CSG are its strongest feature. Results are checked to stay watertight and manifold, and an approximate
  result stops the run (exit code 3).
- Bevel, shell and Catmull-Clark subdivision.
- Named parts and multi-part GLB, for the Build lane: hand-modelled hard-surface parts placed beside AI meshes.
- Fast `inspect`/`lint` checks. Startup is about 15 ms per run on the authors' own figures.
- Deterministic output: it claims byte-identical GLBs.
- Ways to run it: a native CLI, an MCP server (`eval`, `inspect`, `tx`, `export`), a WASM npm package
  (`sculta-3d`) and an HTTP server.
- QEM decimate, and LSCM unwrap with a MaxRects packer.

**What it lacks (the reasons for our fork):**

| Gap | Detail |
|---|---|
| **Bake** | No map baking at all; upstream hands it to other tools. |
| **Textured preview** | The preview renderer draws material and vertex colours, never image textures. |
| **Image textures on materials** | Materials take constant values only (`mat()`). A script can't assign an image to a material (upstream issue #471, https://github.com/wrong-nebula/sculta/issues/471). |
| **Occlusion through import** | pipeline-legacy's `forma/` keeps base colour, metallic-roughness, normal and emissive maps through glTF import; only occlusion is dropped. Upstream drops more. Upstream main gained base-colour and emissive textures plus UVs on import in a merge on 12-11; #471 is still open. |
| **Multi-piece decimation** | Decimation stalls on meshes with many pieces (5,179 faces when 1,200 were asked, in the 12-02 trial). |
| **Silhouette-aware reduction** | QEM keeps volume, not the outline. |
| Others, not on the core path | No FBX (#474), no USD, voxel remesh only (edge-flow quad retopology is deferred upstream), glTF import capped at 32 MB and 200k faces. Skins, morph targets and animation are dropped on import. |

**The fork's to-do list** (from the rebuild design page, which listed "decide what to take from upstream" first;
ordered here bake first, per decision D6, to match `CLAUDE.md` section 4 and the roadmap):

1. **Add `bake`**: ray cast with a cage onto the shipped cut's own normals (faceted or smooth), MikkTSpace tangents
   (zlib), and normal + AO + colour channels. Whether this is our own code or Hullyeah ported in is open (decided
   by the measured trial, roadmap M2).
2. **Decide what to take from upstream**, now that GPL allows it. Compare pipeline-legacy:forma/src with upstream's
   crates (UV, decimate, remesh, import) and take only what upstream does better.
3. **Keep every map on glTF import.** Our `forma/` already carries base colour, MR, normal and emissive; upstream
   drops several, and both drop occlusion. Keep all of them through the rebase, and add occlusion.
4. **Let scripts assign image textures to materials** (upstream #471).
5. **Fix decimation on many-piece meshes.**
6. **Silhouette-weighted reduction** for the PSX budget.
7. **A textured preview render**, or hand renders to Jolteon.

**Upstream maturity notes.** These come from the sculta report, dated 12-12:

- Created 2026-12-02; 457 commits and 38 contributors.
- The newest release (v0.4.6) is far behind main, and issues #372 and #456 report that main and npm differ under one
  version number.
- Releases are Linux musl only. CI runs only on Ubuntu.
- README benchmarks are the authors' own.

Pin the fork to a known upstream commit and rebase on purpose.

**GPL note.** This repo is GPL-3.0-or-later from its first commit, so upstream sculta (GPL-3.0-or-later from v0.4.2 to v0.5.1,
MIT since v0.6.0) can be merged and compiled in.

- pipeline-legacy's MIT `forma/` (v0.4.1) keeps its MIT notice wherever its code is reused.
- Old MIT releases of pipeline-legacy stay MIT.
- **Assets the pipeline outputs are not GPL.**
- Model weights keep their own licences and are never committed.
- Upstream issue #362 (https://github.com/wrong-nebula/sculta/issues/362), asking contributors to agree to the licence
  change, was still open on 2026-12-29. It does not change anything for us.

**Same-author candidates, all untested.** Each has about 18 to 27 commits. Trial each before relying on it:

| Tool | Licence | What it claims | Our use |
|---|---|---|---|
| **Hullyeah** (github.com/wrong-nebula/hullyeah) | MIT/Apache | UV atlas, quad retopology, high-to-low normal/ORM/albedo bake. The code confirms `bake_pbr_maps(low, high, ...)` on the CPU; Metal is opt-in, for AO only. | Reference for the bake, and possibly the bake itself |
| **Jolteon** | MIT | CPU/Metal/Vulkan renderer, path tracing, turntables; no releases | Judge-stage renders |
| **BoneDry** | MIT | Skinned glTF export (`crates/bonedry-export/src/glb_export.rs` writes `JOINTS_0`/`WEIGHTS_0`); no FBX | Not enough for s&box rigs |

## Context and consistency

Assets in a set must look like they belong together. **No open model conditions generation on neighbouring assets**:
the local-models research found nothing open that conditions a new object on the style or geometry of the assets
next to it. MIDI (Apache-2.0, CUDA) makes several objects from one scene image, but it is not a neighbour-aware
generator.

Scene context therefore comes from the **workflow**, as in Sensei. Neither Marso nor Sensei renders the 3D scene
around a slot and feeds it to the generator: the generator always gets an isolated, clean, single-object picture.
The mechanisms map into Pipeline like this:

| Sensei mechanism (source) | In Pipeline |
|---|---|
| **Shared appearance brief** (`appearance-brief.md`: palette, era, wear, material roles) | One plain-text brief per set (`set.json` "brief", D18: text only, no palette), put in front of every concept prompt (a port of `styled_prompt()`, pipeline-legacy:scripts/projects.py:449, never called there). One approved asset can be passed as a style reference into Qwen-Image-Edit-2511. |
| **Reference crop → clean product shot** (Marso `scene_reference(label, crop_path, prompt)`; sensei `PIPELINE.md` line 178; `lessons.md` line 1162) | When a scene picture exists: detect objects (Grounding DINO, Florence-2 or a local Qwen VL), mask with SAM 2, crop, then Qwen-Image-Edit "clean product shot, keep material, era and wear of @crop", then generate. The crop carries real material, era, wear and proportions. A scene picture never feeds 3D directly. |
| **Proportions come from the crop, not the prompt** (`lessons.md` about line 125) | Check proportions before 3D. A crop that hides part of the object gives only the visible part's proportions. After 3D, fix with a one-axis scale rather than regenerating. |
| **Side-by-side set review** (`PIPELINE.md` line 178) | All of a set's concept sheets are reviewed together for consistent era, wear and lighting (the Set screen's Sheets tab). Under D17 a make does not wait for this review. |
| **Judge in place under the scene light** (provisional key light, `PIPELINE.md` line 128; material families, `lessons.md` line 571) | The judge renders the asset beside approved neighbours under the set's fixed key light. A material-family tone check keeps members within about 5%. If lit and shaded samples can't both match, treat it as a lighting problem. |
| **Isolated studio render of an existing object** (`PIPELINE.md` line 111) | To replace an asset that already exists, start from a studio render of it, never from text alone. |

Sensei sources: github.com/UnrealSensei/sensei-environment-workflow (MIT) and
github.com/mxr-software/marso-skills.

## Rigging and FBX

**Rigging does not need Blender.** pipeline-legacy:scripts/rig.py skins with **skin-tokens.cpp** on Metal
(`vendor/skin-tokens.cpp`, CLI `skintokens-cli`, `SkinTokens-GGUF` weights; setup in
pipeline-legacy:docs/spikes-rigging.md). It also uses rig plans per body type in pipeline-legacy:scripts/rig_plans/
(biped, ground bird, flying bird, horse, spider). The skin-tokens licence is not stated in pipeline-legacy:NOTICE,
which says only "see their repos". **Check it before carrying it over.**

In pipeline-legacy **Blender is used only for these steps**, and only a Blender the user installed, run as a separate process:

- the **s&box FBX export**: pipeline-legacy:scripts/rig_fbx.py → `scripts/blender/fbx_check.py`. It exports, then
  re-imports and checks: at most 4 weights per vertex, 30 fps, and matching clip and bone names.
- the optional heat bind (pipeline-legacy:scripts/rig_heat.py)
- facing-cue renders

**Here no Blender is needed for the FBX** (D67): `stages/export/fbx.py` writes it, and `check_sbox.py` reads it back with
its own reader and compares every frame of every clip with the master.

## Export targets

**Master GLB** (engine-neutral) contains:

- the low-poly mesh with MikkTSpace tangents
- `baseColorTexture` (delit albedo)
- `metallicRoughnessTexture`, with metallic only where the part is metal
- `normalTexture`, OpenGL convention (green up)
- `occlusionTexture`
- nearest samplers
- metres, with glTF axes (Y up, +Z front)
- the skin and clips, if rigged

Per engine:

| Engine | What the exporter writes | Notes |
|---|---|---|
| **s&box** | Material and textures, `.obj`/GLB for static props, FBX for rigs | s&box's `.obj` importer reads Y-up/+Z-front and converts it itself. Rigs: one FBX with the bones and every clip, written by `stages/export/fbx.py` (D67). |
| **Unreal** | Normal map with the **green channel flipped** (DirectX convention); **ORM packed** (R = occlusion, G = roughness, B = metallic) | The MLGFarmingUE project is a natural test target |
| **Roblox** | `SurfaceAppearance` maps (ColorMap, NormalMap, RoughnessMap, MetalnessMap) | Check nearest filtering first (below) |

**Nearest-filter caveat.** Pixel textures need point sampling. Nearest filtering may not carry through every engine;
check Roblox `SurfaceAppearance` especially. Where an engine can't point-sample, the exporter writes a
**nearest-upscaled** texture instead, so bilinear filtering can't blur the pixels.

**What each exporter does today** (`stages/export/<engine>/`, settings in each `settings.json`):

| Engine | Nearest | Facing and units | Engine-checked? |
|---|---|---|---|
| s&box | `complex.shader` cannot ask for point sampling, so every map is nearest-upscaled 8x | OBJ in inches, turned to +z; a rig's FBX in centimetres, and the `.vmdl` scales it to inches (D67) | **Not engine-checked** (Stephen skipped it for now). Normal green and roughness-vs-gloss are unconfirmed. |
| Unreal | `import_unreal.py` sets Filter = Nearest, no mips; maps written 1x | GLB in metres, turned so the front lands on +X; glTF-to-Unreal axes assumed from a third-party guide | **Not engine-checked** (Stephen skipped it for now). |
| Roblox | `ResampleMode = Pixelated` in the Luau snippet; maps 1x | GLB in studs (1 stud = 0.28 m), written facing +z | **Checked in Studio on 2026-12-13** (below). |

**Roblox, checked in Studio on 2026-12-13** (Build to Survive place, the 3D Importer's default settings, World Forward
= Front; recorded in `stages/export/roblox/settings.json`, `target_front` note):

- The importer turns glTF +Z to Roblox's front (LookVector -Z). A file written facing -z came in facing backwards, so
  the exporter writes +z.
- The file is read in studs: the hen came in 2.12 x 4.36 x 4.40 studs.
- The importer builds its own `SurfaceAppearance` from the maps embedded in the GLB (colour, normal, roughness from
  green, metalness from blue), texel for texel equal to the exported PNGs, but with `ResampleMode` Default
  (bilinear). Set `ResampleMode = Pixelated` after import. Whether Pixelated then holds on screen at every distance
  was not recorded.

## The app

pipeline-legacy's desktop app used:

- **Go** with **Wails v3** (alpha; `github.com/wailsapp/wails/v3 v3.0.0-alpha.98` in pipeline-legacy:desktop/go.mod)
- a **React 19** frontend (Vite, Three.js)
- the **shadcn + Base UI** UI kits (pipeline-legacy:desktop/frontend/package.json)
- a bundled `uv` to set up the Python side

**The rebuild's shell is Tauri 2** (decided 2026-12-13, [decisions.md](decisions.md) D15):

- the front end is the React kit from M12 (UI SDK + bencho, Dither look), served by Vite in development;
- the Rust side starts and watches the pipeline's processes on the Mac (the Python model steps as child
  processes) and can call the sculta fork as a crate;
- macOS packaging and signing follow Stephen's other Tauri apps (Hearth's app shell, Irori);
- a Windows PC worker stays optional (D5): nothing in the shell may need it.

pipeline-legacy's Go + Wails v3 desktop code does not carry over.

Built (2026-12-13, branch app-workbench): `app/src-tauri` is the shell; it wraps `app/core`, a plain Rust crate that
reads an asset folder's state, runs `bin/make-asset` ranges as a child process group with streamed lines and
progress, and cancels the group. (The M13 Workbench that ran one stage at a time was replaced by the light table, D16;
its stage runs stay in the core.) Tool locations are an app
settings file. The same crate serves the commands over HTTP for development (the dev bridge). Details in
`app/README.md`.

Versions (2026-12-13, decisions.md D16 to D20): every make writes a new version folder `<asset>/takes/<n>/` with its
version.json (why it exists, its note and pins, the agent's settings changes, state, checks, accepted), its own copy of
settings.json, its run log and its outputs (`bin/make-asset --out takes/<n> --settings takes/<n>/settings.json`, every
step). Nothing overwrites an earlier version; an old single `out/` reads as Version 1 and moves to `takes/1/` on the
next make. The core lets one make run at a time. A note goes to the note agent (a configurable shell command, by
default the local Claude Code CLI in print mode), whose JSON settings changes are checked against stages/flow.json
before they reach that version's settings copy. A set is an asset's parent folder, with a plain-text style brief in
`set.json`. `pipeline show <asset> [--before N] [--now M]` reaches the running app through the Tauri single-instance
plugin and either brings it forward or waits in the top bar while a note is being typed.

The model licences (decisions.md D22 and D29; [generator.md](generator.md), sections 5 and 9): until every one is accepted
the app shows one screen that lists them, each a link to its exact text, with one "Accept all". The Make
field takes a picture or words as well as a dense model. Before a make that needs a model, the core checks that the
user has accepted that model's licence (the exact text in `licences/`, matched by sha256) and that its files are
installed and verified; otherwise it refuses before any folder is made, naming what is missing, and the app's Settings
screen has one button per model: "Download", or "Check the files on this Mac" when every file is already here. Accept records live in `licences-accepted.json`
beside the app settings, never inside them, and only the user's own click writes one. Files already on the Mac
(the Hugging Face cache, a folder named in the settings) are adopted by hash instead of downloaded again.

**The UI follows `docs/design-ui.md`** (the "Dither" look). Its two hard rules:

1. Bencho first for every component: run `search_blocks` and then `get_block` before building anything.
2. Everything is converted to the UI SDK (`@ui-sdk/react`): behaviour from the UI SDK, look from the bencho source in
   Dither tokens.

No shadcn, Base UI or Astryx, so the legacy kits do not come across. Display-only pieces may skip the UI SDK; each
one is named in `docs/kit.md`. Pipeline's look is deliberately not shared with Hearth's redesign; only the foundation
(UI SDK, bencho, interaction patterns) is shared.
