# Pipeline roadmap

This roadmap lists the work in order, as milestones. Each milestone is sized to become one Hearth card in the Horton
Software org. Each one has a goal, what to build or verify, a "done when" that someone can observe (on the hen where
possible), and its dependencies.

There are no time estimates here. Each milestone names the work instead. See `docs/architecture.md` for what each
stage is, and `docs/decisions.md` for what is decided.

**Terms used below:**

- **The hen** is the first proof asset: pipeline-legacy `out/a-ps1-style-graphics-of-a-chicken-2/`. It exists only on
  Stephen's Mac.
- **"Today's hen"** is the version made by pipeline-legacy.
- **The three-light check** means the asset is rendered in the PSX look under three different lights plus a slow
  turntable, old and new side by side, with nearest filtering.

## Map of the work

```
M0 bootstrap (done)
 │
 ├─ M1 hen baseline ───┬─ M2 Hullyeah trial ─┐
 │                     ├─ M3 Jolteon trial   ├─ M4 Proof A1: reduce + normal/AO bake ─┐
 │                     │                     │      │                                  │
 │                     │                     └─ M5 sculta fork bake (if M2 picks it)   │
 │                     │                            │                                  │
 │                     └─ M6 3D delighting + roughness ── M7 Proof A2: delit albedo ───┤
 │                                                                                     │
 ├─ M8 Proof B: TRELLIS.2 via trellis.cpp, default (D22; parallel with M1-M7) ─────────┤
 │                                                                                     │
 │                         M9 master GLB map set fixed ── M10 exporters ── M11 Proof A3: three engines
 │
 ├─ M12 UI kit (parallel, independent of the 3D core)
 ├─ M13 app shell decision (done: Tauri 2)
 └─ M14 set consistency (parallel, concept side)
```

## Running work in parallel

These lanes can run at the same time:

| Lane | Milestones | Waits on |
|---|---|---|
| 3D core | M1 → M2 + M3 (side by side) → M4 → M5 → M6 → M7 | each other, in order shown |
| Generator | M8 | M0 only; runs alongside Proof A |
| Export | M9 → M10 (three exporters in parallel) → M11 | M9 waits on M4 and M7 fixing the map set |
| UI | M12 | M0 only |
| App shell | M13 (done: Tauri 2) | — |
| Set consistency | M14 | M0 only |

## Status on 2026-12-13: the flow is in the repo

The reduce, bake, delight, parts, master and exporter work done for the hen in private folders (pipeline-assets
`a1`, `a2`, `a3` and the sculta fork) is now in this repo (layout: `docs/architecture.md`, "Repo layout"), run by one
command, `bin/make-asset`. Ticked below only what was measured on the Mac:

- [x] The sculta fork is in `sculta/`, pinned to upstream main `95595b2` with its history; `reduce`, `unwrap` and
  `bake` build and run on the M5 Max. Its cargo tests (sculta-core, sculta-cli) pass in the release profile: 332 of
  332. In a debug build one fails, `slits_cost_something_unless_turned_off` (sculta-core/tests/reduce.rs:168, "1.93
  without the cost, 1.07 with it"); it fails the same way in the private fork it came from, so it predates the port.
  The MikkTSpace goldens in `bake/tests.rs` are reproduced exactly by `tools/mikktspace/golden.py` with the library
  `tools/mikktspace/build.sh` makes.
- [x] `bin/make-asset` on the hen's inputs (the same files `a1/make.sh` used) reproduced every file of the private
  run byte for byte: the cleaned, delit and parts paints, the cut, the UV cut, `hen.glb`, `hen_full.glb`,
  `hen_flat.glb`, every map PNG and bake report, and the whole export folder (`master.glb`, `asset.json`, and every
  s&box, Unreal and Roblox file). The only differing files are three reports that hold run times or the output
  path (`light.json` seconds, `reduce.json` elapsed time and output path, `unwrap.json` input and output paths).
  `asset.json` matched with its `made` time fixed through `SOURCE_DATE_EPOCH`. The run was two calls into one output folder: `--stop-after unspill`, then `--start-at delight`. Delight to the end:
  645 s on the M5 Max (the Marigold step included, weights already on disk). Since 2026-12-15 the UV cut and what is baked
  on it differ: unwrap follows the paint's lines (generator.md section 13).
- [x] M9's inspect step: the hen's master passes `check_master.py` (tangents equal the MikkTSpace C library's, worst
  0.000 degrees over 3,318 corners), and its 20 deliberately broken GLBs fail it (`stages/export/master/tests`).
- [x] M10 exporters write their folders and pass their own checkers and the independent `verify.py` (46 ok, 0 FAIL on
  the hen).
- [x] Roblox, checked in Studio on 2026-12-13: facing (+z in the file), studs, and the importer's own
  SurfaceAppearance from the embedded maps, which needs `ResampleMode = Pixelated` set after import (details in
  `docs/architecture.md`, "Export targets"). Because of that one manual step, M10's "no manual fix-up" is not met for
  Roblox yet.
- [ ] s&box and Unreal: **not engine-checked** (Stephen skipped those checks for now). M10 and M11 stay open.
- [x] The judge sheets: `stages/judge/hens.py` (settings in `examples/hen/judge.json`) drew all 210 pictures identical,
  byte for byte, to the private `a1/scripts/hens.py` on the same inputs with the same patched Jolteon binary. The
  s&box, Roblox and Unreal preview tools gave identical pictures to their private originals on the same export.
  `tools/jolteon/build.sh` (clone at the pin, apply `nearest.patch`, build with `--features gpu`) ran clean from a fresh
  clone of this branch on 2026-12-13; `nearest.patch` equals the private patched tree's diff at the same pin. The
  pictures above were drawn with the private binary, not one built by this script.
- [x] Independent re-run (2026-12-13): a fresh clone of this branch, `bin/build-sculta`, then ONE `bin/make-asset` call
  on the same hen inputs (984 s wall, delight included) gave the same result: every flow file in `a1/out` and all 24
  files of `a3/export/hen` byte-identical, the same three reports differing only in seconds and paths. The private
  `a3/check/verify.py` on that export: 46 ok, 0 FAIL. Python suites 128 passed; cargo release 332 passed.
- [ ] M4-M7 "done when" items that are judged by eye (feather clumps catch light, no highlight stays put, sheen
  differs per part) are Stephen's to judge on those sheets; they are not ticked here.

## Status on 2026-12-13 (later): the default generator is decided

Stephen decided D22: TRELLIS.2 through trellis.cpp is the default generator, behind a step in the app where the user
accepts each model licence (since D29 all at once, before the app opens; DINOv3 under Meta's DINOv3 License; TRELLIS.2 and BiRefNet MIT); weights download only
after the accept; Hunyuan stays a later opt-in. The build spec is `docs/generator.md`. What this changes in older
lines, without rewriting them:

- **D20's "Limit"** (drawing and generation are not in `make-asset` yet; a picture or words get "no generator is set
  up yet") is over: the generator spec is built. `make-asset` runs `concept`, `generate` and
  `source` before the existing steps, the Make field takes a picture or words, and a note can change what is drawn
  and generated (`seed`, `prompt`, `views`, the brief) as well as the later steps. Concept and Generate are reused
  when only later settings change, and so is Delight's light estimate (generator.md section 7.7).
- **C8** ("not measured on our M5 Max") now has measurements, all on a busy machine, trellis.cpp at commit `7c600c6`,
  1024 cascade: one single-view hen, about 8.5 minutes and 4.98 GB peak; two hens from four drawn views, BiRefNet cut
  12.8 and 16.2 minutes, build 18.1 and 14.4 minutes, under 6 GB peak. A quiet machine is not measured.
- [x] trellis.cpp built and run on the M5 Max (single view, the hen): a cleaner, whiter hen than the accepted Hunyuan
  hen at about 5 GB peak. trellis-mac on the same hen peaked at 22 GB and painted it yellow.
- [x] Concept, Generate, the `source` check, the licence step and the model installer, as specified in
  `docs/generator.md`.
- [ ] Its proof run (section 12): done except four views against one on the same hen.

## The Proof A pass criteria, and which milestone unlocks each

Proof A is the hen's existing Hunyuan dense mesh, run through only the new reduce and bake. It is split into three
checkpoints (A1, A2, A3), because the six pass criteria from the design page need different work:

| Pass criterion (design page) | Unlocked by |
|---|---|
| Triangle count is no higher than today's hen | M4 (reduce) |
| Feather clumps catch moving light without adding triangles | M4 (normal + AO bake) |
| No highlight stays put when the light moves | M6 + M7 (3D delighting) |
| The tail and belly lose the magenta key-colour bleed | M6 + M7 (delighting, plus the spill fix) |
| Comb, feathers, beak and legs visibly differ in sheen | M6 + M7 (roughness source) |
| It reads the same in all three engines | M10 + M11 (exporters) |

---

## M0: Repo bootstrap — DONE

**Goal.** A new public repo that agents on the Mac can build from without needing chat history.

**Built** (by the setup pass on the PC):

- [x] `LICENSE`: GPL-3.0-or-later text
- [x] `NOTICE`: third-party notices, including pipeline-legacy's MIT `forma/` origin
- [x] `README.md`
- [x] `CLAUDE.md` and `AGENTS.md`: agent rules
- [x] `docs/decisions.md`
- [x] `docs/architecture.md`
- [x] `docs/roadmap.md` (this file)
- [x] `docs/design-ui.md`
- [x] `docs/kit.md`
- [x] `docs/carry-over.md`
- [x] `docs/research/sculta.md`, `docs/research/local-models.md`, `docs/research/marso-and-sensei.md`

**Done when.** Every file above is in `main` at github.com/StephenSHorton/pipeline, and the repo is public. After pulling on the Mac,
confirm each ticked file is present.

**Dependencies.** None.

## M1: Hen baseline on the Mac

**Goal.** Fix the "before" that every later milestone is measured against.

**Verify:**

1. Pull pipeline-legacy's `main` on the Mac. Confirm the hen's folder `out/a-ps1-style-graphics-of-a-chicken-2/` is
   still there.
2. List its files. Identify:
   - the **Hunyuan dense mesh**: likely `mesh_hero.glb` or `mesh_lookdev.glb`, according to
     pipeline-legacy:scripts/generate.sh. Confirm which one the paint and bake used.
   - the shipped PSX model (`psx.glb` and `psx/`)
   - `psx.json`
3. Read **today's hen triangle count and atlas size** from its `psx.json`. Don't assume the 1,200-face default of
   pipeline-legacy:scripts/psx_lowpoly.py.
4. Copy the dense mesh, the shipped PSX model and the reference sheet into this repo's test-asset location, or into
   a documented path outside git if they are too big.
5. Render today's hen under the three-light check using the legacy viewer. These renders are the baseline.

**Done when.** The card carries:

- the dense-mesh file name and its face count
- today's hen triangle count and atlas size, quoted from `psx.json`
- the baseline three-light renders

**Dependencies.** M0.

## M2: Measured trial of Hullyeah (bake) on the hen

**Goal.** Decide whether the bake is Hullyeah as-is, Hullyeah ported into our sculta fork, or our own bake with
Hullyeah as the reference.

**Verify:**

- Build Hullyeah (github.com/wrong-nebula/hullyeah, MIT/Apache) on the Mac, both without and with `--features gpu`.
  The GPU feature uses Metal, and only for raytraced AO.
- Run `bake_pbr_maps(low, high, ...)` with:
  - the high mesh: the hen's dense mesh
  - the low mesh: a reduced cut at today's triangle count (from M1), decimated with whatever works today
- Bake normal, AO and albedo at 128 and 256 px.
- Record:
  - run time and peak memory, measured on the M5 Max
  - whether the maps are correct: no inverted normals, no cage misses, sensible seams
  - whether it handles faceted (flat-shaded) low-poly normals
  - whether its tangents are MikkTSpace
- Check its licence files and its dependency licences for GPL-3.0 compatibility.

**Done when.** The card shows:

- the baked maps
- the hen under the three-light check with those maps applied
- the numbers above
- a written pick: adopt, port, or reference only

This is the **first Proof A bake candidate**.

**Dependencies.** M1. Runs in parallel with M3.

## M3: Measured trial of Jolteon (judge renders) on the hen

**Goal.** Decide the judge renderer: Jolteon, or an extended legacy viewer.

**Verify:**

- Build Jolteon (MIT; CPU, Metal and Vulkan; no releases) on the Mac.
- Render the hen with these settings:
  - its image textures
  - nearest filtering
  - three lights
  - a slow turntable
- Also render the QA views:
  - normals only
  - no albedo
  - wireframe
  - normal map on/off
- Check that it can be driven headless from a script.
- Record render time per frame on the Metal backend.

**Done when.** The card shows the hen's three-light renders and turntable from Jolteon, beside the same views from
the legacy viewer, plus a written pick.

**Dependencies.** M1. Runs in parallel with M2.

## M4: Proof A1 — new reduce plus normal/AO bake

**Goal.** Show that silhouette-kept reduction plus a normal map makes the hen read richer at the same triangle count.

**Build:**

- Fork sculta (github.com/wrong-nebula/sculta) into this repo's chosen layout, pinned to a known upstream commit.
- Reduce:
  - **silhouette-weighted decimation**
  - the **many-piece decimation fix** (today it stalls at 5,179 faces when 1,200 are asked)
  - UV unwrap at a fixed texel density, with a texel-density report
- Bake: use the M2 pick to bake **normal + AO** onto the cut. Keep today's albedo transfer for now.
- Judge: use the M3 pick.

**Done when.** On the hen, under the three-light check, beside today's hen:

- The triangle count is no higher than today's hen (number from M1).
- Feather clumps visibly catch moving light, without adding triangles.
- The GLB has `normalTexture`, `occlusionTexture` and tangents, checked by an inspect step. The model for that step
  is pipeline-legacy:scripts/inspect_glb.py's map checks.

**Dependencies.** M2, M3.

## M5: sculta fork bake

**Goal.** Make the bake a first-class `bake` command in our sculta fork. The route depends on the M2 pick: port
Hullyeah's bake in, or write our own with Hullyeah as the reference.

**Build** (the fork's to-do list, from `docs/architecture.md`):

1. `bake`:
   - ray cast with a cage onto the shipped cut's own normals (faceted or smooth)
   - MikkTSpace tangents (zlib licence)
   - normal, AO and colour channels, plus roughness and metallic transfer from the dense mesh's maps
2. Decide what to take from upstream: compare pipeline-legacy:forma/src with upstream's crates (UV, decimate,
   remesh, import).
3. Keep every map on glTF import: base colour, metallic-roughness, normal, emissive **and occlusion**.
4. Let scripts assign image textures to materials (upstream #471).
5. A textured preview render, or a hand-off to the M3 renderer.

**Done when.**

- `bake` reproduces the M4 hen maps with no visible difference under the three-light check.
- A glTF round trip keeps all five map types. This is covered by a test.
- A script can assign an image texture to a material. This is covered by a test.

If M2 picked "adopt Hullyeah as-is", this milestone shrinks to items 2-5. Record that on the card.

**Dependencies.** M2 (route), M4 (reference maps).

## M6: 3D delighting and a roughness source

**Goal.** Albedo with the lighting removed, and real per-part roughness and metallic, made from the geometry rather
than from 2D guesses.

**Build:**

- Render the baked low-poly hen from N views.
- Run per-view intrinsic decomposition:
  - Marigold-IID-Lighting (albedo, shading, residual) or Marigold-IID-Appearance v1.1 (albedo, roughness, metallic).
    Weights are CreativeML OpenRAIL++-M and the code is Apache-2.0. **Running it on MPS is untested.**
  - Benchmark at least one other licence-clean estimator, or the generator's own PBR, on the same hen.
  - RGB↔X is non-commercial and excluded.
- Fuse the views back into the UVs by porting pipeline-legacy:scripts/seam_bake.py's view selection, gain solve and
  seam levelling, with its tests (pipeline-legacy:tests/test_seam_bake.py).
- Use the known normals plus a spherical-harmonics light fit to separate shading from colour.
- Metallic only where the part is metal: clamp by material class. Never hard-code metallic 0 / roughness 1.
- Spill fix: port pipeline-legacy:scripts/key_spill.py for the magenta key bleed.

**Done when.**

- The delit hen albedo shows no baked highlight.
- A comparison against pipeline-legacy:scripts/delight.py on the same hen shows the difference.
- Estimator run time and peak memory on the Mac are recorded.

**Dependencies.** M4 (a baked low-poly to render), M3 (renderer).

## M7: Proof A2 — delit albedo and roughness on the hen

**Goal.** The lighting half of Proof A passes.

**Build.** Bake the M6 albedo, roughness and metallic onto the M4 or M5 cut, together with the normal and AO.

**Done when.** On the hen, under the three-light check, beside today's hen:

- No highlight stays put when the light moves.
- Comb, feathers, beak and legs visibly differ in sheen.
- The tail and belly lose the magenta key-colour bleed.
- The M4 criteria still hold: same triangle count, and feather clumps catch light.

**Dependencies.** M5 (or M4 if M2 adopted Hullyeah as-is), M6.

## M8: Proof B — TRELLIS.2 source on the Mac

**Goal.** A licence-clean default generator running locally, judged separately from Proof A so that each change is
judged on its own.

**Decided (D22, 2026-12-13):** TRELLIS.2-4B through **trellis.cpp** (github.com/pwilkin/trellis.cpp: MIT, GGML on
Metal, up to 12 views) is the default. trellis2mlx was not taken further; trellis-mac is ruled out (22 GB peak on
this Mac, RMBG-2.0 by default). The build spec is `docs/generator.md`.

**Built** (to `docs/generator.md`):

- `bin/build-trellis` builds `trellis-cli` at the pinned commit. Steps `concept`, `generate` and `source` in
  `bin/make-asset`.
- Feed it the four-view sheet drawn by Concept (the photo is only a reference, never a view). Keep the multi-view
  input that pipeline-legacy:scripts/shape_mv.sh gave Hunyuan3D-2mv. `"concept": 0` is an explicit escape hatch
  that feeds one picture straight in.
- Use **BiRefNet** (MIT) for background removal. Never use RMBG-2.0 (CC BY-NC), never nvdiffrast.
- Licence: the port code and TRELLIS.2 weights are MIT. The **DINOv3 encoder weights are under Meta's DINOv3
  License** (read in full, summarised in NOTICE: commercial use allowed; no military, weapons, nuclear or espionage
  use; a copy of the licence kept with the weights). Settled by D22: the app shows each licence and downloads the
  weights only after the user accepts. Agents never accept for anyone.
- Order of subjects: **organic first**, then the hen. On hard-surface props, every image-to-3D model tried (Hunyuan, TRELLIS.2, GLB-Coder) lost to a code-built route
  (#351, pipeline-legacy:docs/where-we-are.md).
- Later, once a second generator exists: a retry ladder (on a failed review, retry the same views on a second
  generator before redrawing).

**Done when.**

- [x] A TRELLIS.2 dense hen was generated on the M5 Max (2026-12-13, single view, 1024 cascade): about 8.5 minutes,
  4.98 GB peak, busy machine. It came out cleaner and whiter than the accepted Hunyuan hen (D22).
- [x] The same from the drawn four-view sheet, through the whole flow, no check failed, standing on the ground, with
  time and peak memory of the Qwen step and the trellis step recorded (`docs/generator.md`, section 2).
- [x] A generated hen that came out a quarter turn off is turned to its drawn front by the `source` step
  (`docs/generator.md`, section 7.6).
- [ ] The four-view hen compared with the one-view escape hatch on the judge sheets under the three lights.
- [ ] How strongly to delight a generated asset. At `delight` 1 the hen's grey tail feathers turn cream; the sheet is
  asked for in flat, even light. Stephen's pick, from renders at 0, 0.5 and 1.
- [ ] The hen is then put through the M4/M7 reduce and bake and compared with Proof A's hen under the three-light
  check.

**Dependencies.** M0 for the runner. The comparison step needs M7. The runner work runs in parallel with M1-M7.

## M9: Fix the master GLB map set

**Goal.** One engine-neutral master GLB format that the exporters can depend on.

**Build.** Write down and enforce the master GLB contents in an inspect step with tests:

- low-poly mesh with MikkTSpace tangents
- delit `baseColorTexture`
- `metallicRoughnessTexture`
- OpenGL `normalTexture`
- `occlusionTexture`
- nearest samplers
- metres, glTF axes
- skin and clips when rigged

The texture size is not a rule per asset class: the person picks it, and new assets start at 512 px (decisions.md
D28).

**Done when.** The hen's M7 GLB passes the inspect step, and a deliberately broken GLB fails it.

**Dependencies.** M4, M7.

## M10: Exporters (s&box, Unreal, Roblox)

**Goal.** One small exporter per engine, all reading the master GLB. The three can run in parallel as three cards.

**Build:**

| Engine | Exporter |
|---|---|
| **s&box** | Material and textures; `.obj`/GLB for static props, keeping the Y-up/+Z-front rule from pipeline-legacy:scripts/psx_lowpoly.py. Rigs: FBX, today through a Blender the user installed (pipeline-legacy:scripts/rig_fbx.py → `scripts/blender/fbx_check.py`), until the FBX open question is decided. |
| **Unreal** | Normal map with the green channel flipped; ORM packed (R occlusion, G roughness, B metallic). |
| **Roblox** | `SurfaceAppearance` maps. |

For each engine, check whether nearest filtering survives. Where it doesn't (check Roblox `SurfaceAppearance`
first), write a nearest-upscaled texture instead. Keep the one-folder-per-asset layout with `asset.json`
(pipeline-legacy:scripts/export_asset.py).

**Done when.** Each exporter turns the hen's master GLB into a folder that its engine imports with no manual fix-up,
and the nearest-filter result for that engine is recorded on the card.

**Dependencies.** M9.

## M11: Proof A3 — the hen in three engines

**Goal.** The last Proof A criterion.

**Verify.** Open the hen's exports in s&box, Unreal and Roblox under comparable lighting, and capture each one.

**Done when.**

- It reads the same in all three engines: pixels stay crisp, sheen differences hold, and the normal detail shows.
- Screenshots from each engine are on the card.

**Dependencies.** M10.

## M12: UI kit

**Goal.** The parts library for the app, in the Dither look, following the two hard rules in `docs/design-ui.md`.

**Build:**

1. For each part, search bencho first (`search_blocks`, then `get_block`).
2. Convert the block to the UI SDK (`@ui-sdk/react`): behaviour comes from the UI SDK, the look from the bencho
   source restyled to the Dither tokens.
3. Do not use shadcn, Base UI or Astryx.
4. Give each part a **lab page** showing all its states.
5. Name any display-only piece that skips the UI SDK in `docs/kit.md`, with the reason.

**The six proven blocks come first:**

| Job | Bencho block |
|---|---|
| Six-stage picker | `jelly-tabs` |
| Triangle budget against the target | `budget-slider` |
| Reference vs render | `image-compare` |
| Bake map toggles | `filter-chips` |
| Generating state | `pixel-loader` (or `image-gen`) |
| Floating viewport tools | `toolbar` |

Next candidates: `drip-slider`, `scrubber`, `collapsing-sidebar`, `progress-tracker`, `thinking-loader`,
`dot-loader`, `file-wheel`.

**Done when.** The six blocks each have a lab page that shows every state in Dither tokens, with keyboard and focus
behaviour coming from the UI SDK. `docs/kit.md` lists them.

**Dependencies.** M0. It does not depend on the shell choice (M13) if the lab pages run in a plain web dev server.
Runs in parallel with everything else.

## M13: App shell decision — DONE (Tauri 2, 2026-12-13, decisions.md D15)

**Goal.** Decide what the desktop app is built on. This is **open**: pipeline-legacy used Go + Wails v3 (alpha) +
React 19, and that choice does not carry over by default.

**Do:**

1. Write the options and what each needs:
   - how it runs and monitors the pipeline's processes on the Mac
   - macOS packaging and signing
   - UI SDK fit
   - whether a Windows PC worker matters
2. Put the options to Stephen on the card.
3. Record his pick as a dated entry in `docs/decisions.md`.

**Done when.** `docs/decisions.md` has the dated decision, and `docs/architecture.md` "The app" is updated to match.

**Dependencies.** M0, and Stephen. Runs in parallel. App screens beyond lab pages wait on it.

## M14: Set consistency

**Goal.** Assets in a set look like they belong together, even though no open model conditions on neighbours.

**Build:**

- A shared **appearance brief** per set (palette, era, wear, material roles), injected into every concept prompt.
  Port and wire up `styled_prompt()` from pipeline-legacy:scripts/projects.py:449, which is defined but never called.
- Port the four-view sheet and its checks (pipeline-legacy:scripts/flat2d/sheet.py, `views.py`, `photo.py`).
- Add a **fill-ratio gate**: at least 50% of the frame, aiming for 70%.
- Add the light neutral-grey background rule.
- Add a **side-by-side set review** of all concept sheets before anything goes to 3D.
- Add **judge in place**: render the asset beside approved neighbours under the set's fixed key light, with a
  material-family tone check (within about 5%).
- Later, an optional route: reference crop → clean product shot (detect, then SAM 2 mask, then crop, then
  Qwen-Image-Edit), following Sensei and Marso's `scene_reference`.

**Done when.**

- A set of three related props, the hen plus two farm props, goes through concept with the brief applied.
- They are reviewed side by side, and the card shows the set sheet.
- The judge-in-place render of all three under one key light is on the card.

**Dependencies.** M0 for the concept side. The judge-in-place part needs M3 and M7. The concept side runs in parallel
with the 3D core.

---

## Open questions tracked by these milestones

| Question | Settled in |
|---|---|
| Bake: our own, or adopt Hullyeah? | M2 |
| Judge renderer: Jolteon, or the extended legacy viewer? | M3 |
| PSX texture size per asset class | Decided 2026-12-16 (D28): no rule; the person picks, new assets start at 512 px |
| Nearest filtering per engine | M10 |
| FBX for rigs: keep Blender for that one step, or build FBX export into the fork? The skin-tokens.cpp licence also needs checking before rigging is ported. | Its own card, after M10 |
| DINOv3 licence for the default generator | Decided 2026-12-13 (D22): the user accepts it in the app before any download |
| App shell | M13: decided, Tauri 2 (D15) |
| skin-tokens.cpp licence (rigging port) | The FBX-for-rigs card, before rigging is ported |
