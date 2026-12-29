# Rules for agents working in Pipeline

Pipeline is a local, Mac-first tool that makes PSX-looking game assets (low-poly, pixel textures, lean PBR)
that read as high fidelity under modern light. This file is binding for every agent in this repo.
Non-Claude agents: [AGENTS.md](AGENTS.md) points here.

## 1. Read first, in this order

1. [README.md](README.md): what Pipeline is, the stages, the hen proof.
2. [docs/decisions.md](docs/decisions.md): what is decided and why, plus the verified corrections. Where any
   other doc or report disagrees with it, decisions.md wins.
3. [docs/architecture.md](docs/architecture.md): how the pieces fit.
4. [docs/roadmap.md](docs/roadmap.md): what to build next.
5. [docs/design-ui.md](docs/design-ui.md) and [docs/kit.md](docs/kit.md): **before any UI work.**
6. [docs/carry-over.md](docs/carry-over.md): before porting anything from pipeline-legacy.

If a decision needs changing, add a new dated entry to docs/decisions.md; don't quietly work around it.

## 2. Mac-first, local-first

- Everything runs on the Mac: an M5 Max with 128 GB unified memory. Every stage must run there.
- **No CUDA-only dependency.** If a model ships CUDA-only from its authors, use a Metal, MLX, MPS or GGML port,
  or don't use it.
- No cloud generation services in the default path. The Windows PC (Nvidia) is at most an optional worker
  later; nothing may require it.
- No source has tested our exact machine. Speeds quoted in the docs are other people's M4 Pro/Max and base M5
  numbers; measure on the Mac before relying on them.

## 3. Licence rules

- The repo is **GPL-3.0-or-later**. Only bring in code under a GPL-3.0-compatible licence (MIT, BSD, Apache-2.0,
  zlib, LGPL, GPL-2.0-or-later, GPL-3.0). Keep the upstream notice of anything you vendor or port, and list it in
  [NOTICE](NOTICE).
- **No non-commercial code in the build.** Example: trellis-mac's default background remover RMBG-2.0 is
  CC BY-NC; use BiRefNet (MIT) instead. Same for any CC BY-NC or "research only" code or weights.
- **Model weights with restrictive terms are opt-in only**, behind an explicit setting the user turns on, and
  documented in NOTICE with their terms. Today that means:
  - Tencent Hunyuan (Hunyuan3D): excludes the EU, UK and South Korea; above 1M monthly active users a separate
    Tencent licence is needed; outputs must not be used to improve other AI models (other than Hunyuan
    derivatives). Source:
    https://raw.githubusercontent.com/Tencent-Hunyuan/Hunyuan3D-2.1/main/LICENSE
  - Meta DINOv3 encoder weights (Meta's DINOv3 License), which TRELLIS.2 uses. **The one exception to
    "opt-in only" (decisions.md D22):** TRELLIS.2 through trellis.cpp is the default generator, but its weights
    (DINOv3, TRELLIS.2, BiRefNet) download only after the user reads and accepts each licence in the app's
    first-run step (docs/generator.md sections 3 to 5; texts in licences/, summary in NOTICE). Agents never
    accept a licence or request gated access for anyone, and never write a real accept record.
- Never commit model weights or checkpoints.
- Generated assets are the user's and are not GPL.

## 4. sculta is the 3D core

sculta ([github.com/wrong-nebula/sculta](https://github.com/wrong-nebula/sculta)) is a headless polygon-mesh
modelling engine in Rust. It is Forma renamed; pipeline-legacy's `forma/` is an MIT fork of Forma v0.4.1
(`pipeline-legacy:forma/Cargo.toml`, version `0.4.1-pipeline.1`). Upstream was GPL-3.0-or-later from v0.4.2
to v0.5.1 and is MIT again from v0.6.0 (commit 45f7851). Our copy is pinned at 95595b2, which is GPL. This repo
can take either.

Fork rules:

- Fork sculta and add what it lacks. How much of upstream to take versus pipeline-legacy's `forma/` changes is
  settled by to-do item 2 below; either way, legacy `forma/` changes are re-applied with their MIT notice kept.
- The fork's to-do list, bake first (from the rebuild design):
  1. **`bake`**: ray cast with a cage from the shipped low-poly cut (faceted or smooth normals) onto the dense
     mesh; MikkTSpace tangents (zlib licence); normal, AO and colour channels. Hullyeah
     (wrong-nebula/hullyeah) is the reference and may be the bake; it is untested, so trial it on the hen first.
  2. Decide what to take from upstream: compare `pipeline-legacy:forma/src` with upstream's crates (UV,
     decimate, remesh, import) and take only what upstream does better.
  3. Keep every map on glTF import: base colour, metallic-roughness, normal, emissive **and occlusion**
     (legacy `forma/` drops only occlusion; upstream drops several).
  4. Let scripts assign image textures to materials (upstream issue
     [#471](https://github.com/wrong-nebula/sculta/issues/471)).
  5. Fix decimation on many-piece meshes (a 12-02 trial stopped at 5,179 faces when 1,200 were asked).
  6. Silhouette-weighted reduction for the PSX budget.
  7. A textured preview render, or hand renders to a renderer (Jolteon is a candidate, untested). Today's
     preview draws material and vertex colours only, never image textures.
- Blender's source (GPL-2.0-or-later) is fine to read as a reference for algorithms (bake, decimate, UV).
- Upstream issue [#362](https://github.com/wrong-nebula/sculta/issues/362), which asks contributors to agree to the
  licence change, was still open on 2026-12-29. Treat code taken from v0.6.0 or later as MIT with its notice kept;
  our repo is GPL either way, so nothing here depends on it.

## 5. UI: two hard rules

Read [docs/design-ui.md](docs/design-ui.md) for the "Dither" look (graphite, one acid-yellow accent, ordered
dither instead of gradients, mono numbers). Then:

1. **Bencho MCP first, for every part.** Before building any control, panel, loader, slider, picker, list or
   effect, call `search_blocks`, then read the block's real source with `get_block`. If bencho has a block for
   the job, use it. Hand-roll a part only when bencho has nothing close, and say so in the commit.
2. **Everything is converted to the UI SDK (`@ui-sdk/react`).** Behaviour (focus, keyboard, pointer,
   open/close, selection, ARIA) comes from UI SDK components; the look comes from the bencho source, restyled
   to the Dither tokens. Convert on the way in. **No shadcn, no Base UI, no Astryx**, and no other UI kit.

- Display-only pieces with no behaviour (a loader, a dither swatch) may skip the UI SDK. Each one is named in
  [docs/kit.md](docs/kit.md) with the reason.
- Every part gets a **lab page** (one screen showing all its states) before it is placed in an app screen.
- Pipeline's look is its own; don't reuse Hearth's tokens. Only the foundation (UI SDK, bencho, interaction
  patterns) is shared.

## 6. The PSX look rules

- **Judge in the PSX look, under several lights** (at least three, plus a light sweep or slow turntable), never
  by the raw mesh or a single studio render.
- Pixel textures use **nearest filtering** everywhere: in our renders and in every exporter. Nearest filtering
  may not carry through every engine (check Roblox SurfaceAppearance especially); where it doesn't, the exporter
  writes a nearest-upscaled texture.
- Faceting, dither and colour depth are **tunable look settings**, not fixed PS1 rules. Don't hard-code them.
- Lean PBR only: albedo with lighting removed, roughness, small normal map, AO; metallic only on metal; no IOR
  or specular. Never hard-code metallic 0 / roughness 1.
- The dense mesh is the bake source and never ships.

## 7. Porting from pipeline-legacy

pipeline-legacy ([github.com/StephenSHorton/pipeline-legacy](https://github.com/StephenSHorton/pipeline-legacy),
archived, read-only) is a reference, not a base.

- Port **by reading and re-writing** only the parts listed in [docs/carry-over.md](docs/carry-over.md). Don't
  copy its architecture, its app shell or its UI kit.
- Cite what you port as `pipeline-legacy:<path>` in the commit and in NOTICE where the code was third-party.
- Never edit, commit to or open pull requests against pipeline-legacy.

## 8. Proving work

- Each piece of work proves itself on **one asset**, the hen first, with **before/after renders** in the PSX
  look under the same lights, attached to the card or commit.
- Mark anything not measured on the Mac as untested. Don't invent numbers.
- There are no automated checks yet; the proof renders are the check.

## 9. Writing and planning

- **No calendar-time estimates** (days, weeks, months), and never "that would take too long" as a reason. Name
  the work instead: what to build, port, swap or verify.
- Plain, direct English. Say what a name is before using it. Keep source URLs and file paths that back a claim.
