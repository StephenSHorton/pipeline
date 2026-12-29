# Research: sculta, the 3D core

What sculta is, what it can and can't do headless compared with Blender, the companion tools from the same author, and what the GPL means for Pipeline.

This note is a curated copy of a raw comparison report. Where the decisions in [../decisions.md](../decisions.md) or the verified corrections overturn the raw report, it says **corrected**. Star counts, commit counts and release numbers are as of 2026-12-12 and move fast.

## 1. What sculta is

- **sculta** ([github.com/wrong-nebula/sculta](https://github.com/wrong-nebula/sculta)) is a polygon-mesh modelling engine for AI agents, in pure Rust. Scripts in its own language, Sculta-Pipe, read like `box | bevel | shell | cut`. It is not B-rep CAD, despite the repo description: it only writes analytic surfaces when exporting STEP.
- **sculta is Forma renamed.** Forma is the tool Stephen trialled on 2026-12-02. The upstream repo's first commit, `2ea700b`, is "Initial open-source release: Forma v0.4".
- **pipeline-legacy already ships a fork of it.** pipeline-legacy:forma/ is Forma's `forma-core`, `forma-lang` and CLI as one crate, taken at **v0.4.1, commit 53bfeb4**, the last MIT release (pipeline-legacy:forma/README.md; pipeline-legacy:forma/Cargo.toml says version `0.4.1-pipeline.1`, `license = "MIT"`). It left out forma-mcp, forma-server, forma-wasm, the npm wrappers and the docs.
- **Ways to run upstream sculta** (README, `docs/reference/apis.md`, `crates/sculta-mcp`):
  - a native command-line tool, `sculta`
  - an MCP server with 4 tools: `eval`, `inspect`, `tx`, `export`
  - a WASM npm package, `sculta-3d`
  - an optional HTTP server
  - a GBNF grammar for constrained decoding

### Licence history

| Version | Licence |
|---|---|
| v0.4.1 and earlier | MIT (pipeline-legacy:forma/ is this) |
| v0.4.2 to v0.5.1 | GPL-3.0-or-later. The change is at upstream commit `2d6fa78`. Pipeline's copy (`95595b2`) is from here. |
| v0.6.0 onward | MIT. The change is at upstream commit `45f7851` (2026-12-28). |
| Consent | Issue [#362](https://github.com/wrong-nebula/sculta/issues/362) asks contributors to agree to a change to MIT OR Apache-2.0. Still open on 2026-12-29. |

### Maturity (as of 2026-12-12)

- Repo created 2026-12-02. 457 commits, 38 contributors, about 18.9k stars. Stars that fast are a hype signal, not a maturity signal.
- The newest release, v0.4.6, is 287 commits behind main. Issues #372 and #456 report that main and npm differ under the same version number.
- Release downloads are **Linux musl only** and still named `forma-*`. On the Mac you build it with cargo (or use the npm WASM).
- Tests: about 55 Rust test files under `crates/*/tests`, plus fuzzing and an OpenCASCADE check on STEP output. CI (`.github/workflows/ci.yml`) runs **only on Ubuntu**, so macOS builds are not covered upstream.
- Every README benchmark is the authors' own measurement.

## 2. Each job, headless: sculta vs Blender

"sculta" below means upstream main unless a row says pipeline-legacy:forma/.

| Job | sculta | Headless Blender |
|---|---|---|
| glTF/GLB import | **Corrected (split):** *Upstream* drops normal, metallic-roughness and occlusion maps, vertex colours, normals, skins, morph targets, animations, cameras and lights. Base-colour and emissive textures plus UVs carry through only on main (merged 2026-12-11; [#471](https://github.com/wrong-nebula/sculta/issues/471) still open). Imports are capped at 32 MB and 200k faces. *pipeline-legacy:forma/* already keeps base colour, metallic-roughness, normal and emissive maps; **only occlusion is dropped** (pipeline-legacy:forma/src/import.rs, around lines 840-843). | Full |
| glTF/GLB export | Yes; pipeline-legacy:forma/src/export.rs writes per-material metallic and roughness factors and can write MR, normal and emissive textures | Full |
| FBX | No (formats doc; issue #474) | Yes |
| OBJ | Geometry only | Yes |
| USD | No; only proposed (#271, `contribute/sculta-ue.md`) | Yes |
| Cleanup | Welds vertices on import; strict watertight checks; `inspect` / `lint`. Non-manifold repair only via voxel `remesh` or `solidify`. Normals recomputed on export. | Merge by distance, recalculate normals, select non-manifold, 3D Print toolbox |
| Decimate | QEM `decimate` (pipeline-legacy:forma/src/ops.rs `decimate_mesh`). In the 12-02 trial it matched trimesh on closed meshes but **stopped far above target on many-piece meshes: 5,179 faces when 1,200 were asked.** | Decimate modifier (collapse, planar, un-subdivide) |
| Remesh / retopology | Voxel (Surface Nets) remesh only (pipeline-legacy:forma/src/remesh.rs); the 12-02 trial found it worse than AutoRemesher. Edge-flow quad retopology is deferred (`contribute/retopo.md`). | Voxel remesh and QuadriFlow |
| UVs | LSCM unwrap plus a MaxRects packer (upstream `crates/sculta-core/src/uv.rs`; pipeline-legacy:forma/src/uv.rs) | Smart UV Project, unwrap, island packing |
| Map baking | **None.** Upstream hands it off to other tools. | Cycles bakes high-to-low with a cage: normal, AO and more |
| PBR materials | Constant values only (`mat()`). An image can't be assigned to a material from a script (#471). | Full node materials with textures |
| Preview renders | **Corrected:** a CPU rasteriser with hemisphere + key + rim shading that draws **material and vertex colours, never image textures** (the raw report said "grey only"; see pipeline-legacy:forma/src/render.rs). No lights to place, no turntable. In the 12-02 trial `--render` drew only the last part. | EEVEE, and Cycles with Metal on Apple Silicon; scriptable turntables |
| Rigging / animation | None; handed off | Armatures, heat-weight skinning, FBX export. **Corrected:** pipeline-legacy does *not* rig in Blender. pipeline-legacy:scripts/rig.py skins with skin-tokens.cpp on Metal; a user-installed Blender is used only for the s&box FBX export, the optional heat bind and facing-cue renders. |
| Scene assembly | Named parts, `on` / `align`, groups, multi-part GLB | Full |
| Booleans / CSG | **Its strongest feature.** Booleans are checked to keep meshes watertight and manifold; an approximate result stops the run (exit code 3). Also bevel, shell, Catmull-Clark subdivision. | Exact and Manifold solvers, but results need checking and fixing |
| Startup | About 15 ms per run (authors' figure) | About 1.3-2 s per run (same authors' figure) |
| Determinism | Claims byte-identical GLB output. Trig can differ in the last bit between native and WASM (formats doc). | Not byte-stable across versions or GPUs |
| Packaging | About 1.7 MB executable or a 0.8 MB WASM file | About 1 GB app. PyPI `bpy` 5.3.1 is pinned to Python 3.13, with macOS arm64 and Windows wheels ([pypi.org/project/bpy](https://pypi.org/project/bpy/)) |
| MCP | Built in and truly headless | `ahujasid/blender-mcp` (GPL) needs a running Blender with its socket add-on, so it isn't headless. `blender -b --python` is the headless route. |

### What the raw report recommended, and what was decided instead

- The raw report said "use both": keep Blender for baking, skinning, previews, FBX, USD and QuadriFlow, and keep the fork only for the Build lane (hand-modelled hard-surface parts), booleans, lint and grey previews. It also said not to swap out pipeline-legacy's reduce, solidify and AutoRemesher steps.
- **Corrected by decision:** sculta is Pipeline's headless 3D core. Pipeline forks it and adds what it lacks, **the bake first**. Blender's source (GPL-2.0-or-later) is a reference for algorithms, not a runtime dependency. The 12-02 measurements still stand, but they now become fork to-do items (fix many-piece decimation, silhouette-weighted reduction) rather than reasons to keep the old steps.
- Still open: FBX for rigged s&box assets. Neither sculta nor BoneDry writes FBX. Either keep a user-installed Blender for that one export step, or build FBX export into the fork (see [../decisions.md](../decisions.md)).

### The fork's to-do list

The authoritative list is in the repo's [CLAUDE.md](../../CLAUDE.md), section 4, and the roadmap. In short, bake first:

1. `bake`: ray cast with a cage from the shipped low-poly cut onto the dense mesh; MikkTSpace tangents (zlib licence); normal, AO and colour channels.
2. Decide what to take from upstream (UV, decimate, remesh, import) versus pipeline-legacy:forma/src.
3. Keep every map on glTF import, including occlusion.
4. Let scripts assign image textures to materials (#471).
5. Fix decimation on many-piece meshes.
6. Silhouette-weighted reduction for the PSX budget.
7. A textured preview render, or hand renders to a renderer.

## 3. Companion tools from the same author

All three are new (about 18 to 27 commits each as of 2026-12-12). **All are untested by us.** Trial each on the hen before relying on it.

| Tool | Licence | What it is | What was checked |
|---|---|---|---|
| **Hullyeah** ([github.com/wrong-nebula/hullyeah](https://github.com/wrong-nebula/hullyeah)) | MIT / Apache-2.0 | Claims mesh conditioning, a UV atlas, quad retopology, and high-to-low normal, ORM and albedo baking. | **Corrected:** the bake is real in code: `bake_pbr_maps(low, high, ...)`. It runs on the **CPU**; Metal is opt-in (`--features gpu`) and only speeds up raytraced AO. Only the READMEs and that file were read. It is the reference for Pipeline's bake and may become the bake. |
| **Jolteon** | MIT, no releases | A renderer with CPU, Metal and Vulkan backends, path tracing and turntables. | README only. A candidate for the Judge stage's renders. |
| **BoneDry** | MIT | Skinned glTF export: `crates/bonedry-export/src/glb_export.rs` writes `JOINTS_0` / `WEIGHTS_0`. | README and that file only. **No FBX export**, so it does not cover rigged s&box assets. |

All three licences are GPL-3.0-compatible, so code from them can be taken into Pipeline with its notice kept.

## 4. GPL implications

- **Pipeline is GPL-3.0-or-later from its first commit.** That makes upstream sculta (GPL-3.0-or-later from v0.4.2 to v0.5.1, MIT since v0.6.0) usable directly: Pipeline can fork current upstream, merge its fixes and compile it into its own code.
- **Corrected:** the raw report's advice to avoid upstream merges, or to keep sculta at arm's length as a separate program, came from pipeline-legacy being MIT. It no longer applies.
- **pipeline-legacy:forma/ is MIT.** Changes from it can be re-applied in the GPL fork; keep its MIT notice (pipeline-legacy:forma/LICENSE) and list it in [NOTICE](../../NOTICE).
- **Blender's source** is GPL-2.0-or-later, which is compatible with GPL-3.0-or-later. Reading it as a reference is fine; porting code from it is also allowed, with its notice kept.
- **Assets Pipeline outputs are not GPL.** Model weights keep their own licences (see [local-models.md](local-models.md)).
- If Pipeline is distributed as an app, the GPL requires shipping or offering the source of the whole program. That is normal for a public GPL repo.
- This is not legal advice.

## 5. Sources

- https://github.com/wrong-nebula/sculta
- https://github.com/wrong-nebula/sculta/blob/main/docs/reference/language-and-formats.md
- https://github.com/wrong-nebula/sculta/blob/main/ROADMAP.md
- https://github.com/wrong-nebula/sculta/issues/362
- https://github.com/wrong-nebula/sculta/issues/471
- https://github.com/wrong-nebula/hullyeah
- https://pypi.org/project/bpy/
- pipeline-legacy:forma/README.md, pipeline-legacy:forma/Cargo.toml, pipeline-legacy:forma/src/import.rs, pipeline-legacy:forma/src/render.rs, pipeline-legacy:forma/src/export.rs
- pipeline-legacy:scripts/rig.py (rigging on Metal through skin-tokens.cpp)
