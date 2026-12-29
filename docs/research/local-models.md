# Research: open models that run on Apple Silicon

For each Pipeline stage: which open models run on a Mac, how (works / needs a port / CUDA-only), memory, speed, licence traps, the gap that remains against closed services, and the picks for Pipeline.

This note is a curated copy of a raw research report. Where the decisions in [../decisions.md](../decisions.md) or the verified corrections overturn it, it says **corrected**.

## Read this first

- **Labels.** **[P]** = the primary page was read. **[S]** = search snippet only, not verified. Treat [S] as untested.
- **Nothing here was run on Pipeline's machine** (M5 Max, 128 GB). Every speed and memory figure is someone else's run on an M4 Pro, M4 Max or base M5. Measure on the Mac before relying on any of them.
- **Every top model ships CUDA-only from its authors.** On the Mac each runs through a third-party MPS (PyTorch Metal), MLX (Apple's array framework) or GGML/Metal port.
- **Corrected speed range:** measured by others, about **3 to 9.5 minutes per textured asset at 512** on a cool machine, and **several times slower under long hot batches** (one Mac went from 3.5 to 36 minutes over a sustained run [P]). Upstream reports about 3 s on an H100 for TRELLIS.2 at 512³ [P]. This is acceptable for Pipeline because the dense source is a bake source and never ships.
- The largest Mac data point found is a 63.8 GiB peak at 768 resolution (trellis2mlx). That 128 GB leaves room for 1024³ or 1536³ is an extrapolation, **untested**.

## Mac status key

| Status | Meaning |
|---|---|
| **Works** | Runs on Apple Silicon as published, or through a port someone has verified on a Mac. |
| **Ports (untested)** | PyTorch or similar, so an MPS/MLX port is plausible, but none was found or none was verified. |
| **CUDA-only** | Needs CUDA kernels as published; no Mac port found. Pipeline can't use it (no CUDA-only dependencies). |

---

## 1. Image to 3D (Stage 2, Generate)

| Model | Licence | Mac status | Memory / speed on Mac (others' machines) | Notes |
|---|---|---|---|---|
| **TRELLIS.2-4B** (Microsoft, Dec 2025) [P](https://github.com/microsoft/TRELLIS.2) | Code and TRELLIS.2 weights MIT; nvdiffrast/nvdiffrec have their own licences. **Corrected:** its DINOv3 image encoder weights are gated under Meta's own licence; check before commercial use. | **Works via ports.** Upstream needs flash-attn, nvdiffrast, cumesh, o-voxel, flexgemm and 24 GB+. (a) **trellis-mac** (PyTorch MPS, MIT) [P](https://github.com/shivampkumar/trellis-mac): SDPA for flash-attn, Metal `mtlgemm` and `mtldiffrast`, pure-Python o_voxel; cumesh skipped so **hole filling is off**. (b) **trellis2mlx** (native MLX, MIT) [P](https://github.com/lyonsno/trellis2mlx). (c) **trellis.cpp** (GGML, Metal on by default on macOS; up to 12 views; xatlas UV; optional all-quad retopology; MIT) [P](https://github.com/pwilkin/trellis.cpp/wiki). | trellis-mac: about 18 GB peak; 3m20s generate + bake on M4 Pro 24 GB at 512; cuts about 800K faces to 200K before baking [P]. trellis2mlx: 3m07s at 512 on M4 Max, 8m36s for a cascade; 63.8 GiB peak at 768 [P]. trellis.cpp: 9m21s at 512 on base M5 24 GB, 5.6 GB RSS [P]. | Outputs base colour, metallic, roughness, opacity; **no normal map** [P]. Upstream can texture an existing mesh (`example_texturing.py`); trellis-mac doesn't expose it [P]. **Corrected:** in pipeline-legacy the image-to-3D models, TRELLIS.2 among them, lost on hard-surface props (#351; pipeline-legacy:docs/where-we-are.md 91-96, pipeline-legacy:PLAN.md 64-66). Trial it on organic subjects first. |
| **Pixal3D** (TencentARC, SIGGRAPH 2026) [P](https://github.com/TencentARC/Pixal3D) | MIT; bundled DINOv3 gated under Meta's licence [P] | **Works via trellis.cpp** `--model pixal3d`: single view only; pass `--fov` because MoGe-2 is not ported [P]. GGUF weights exist [S](https://huggingface.co/mousebar01/Pixal3D.cpp-GGUF). | 8.4 GB weights [S] | Built on TRELLIS.2. Pixel-aligned back-projection matches the input image more closely. Multi-view upstream via `inference_mv.py` [P]. |
| **Hunyuan3D 2.1** (shape 3.0B, paint 1.3B) [P](https://github.com/Tencent-Hunyuan/Hunyuan3D-2) | Tencent Community Licence (see Licence traps). One port README says 100M MAU; the LICENSE says 1M, and the LICENSE wins. | **Works via ports.** (a) MPS port: shape and PBR paint verified on M4 Pro 24 GB; paint only at the "Safe" preset (6 views at 256 px) since other presets need flash-attn [P](https://raw.githubusercontent.com/VladimirTalyzin/hunyuan3d-2.1-mac/main/README.md). (b) **Hunyuan3D-MLX** (Swift + MLX, MIT): 2.0/mini/turbo shape plus 2.1 PBR paint at a 4096 atlas [P](https://github.com/ZimengXiong/Hunyuan3D-MLX). (c) MLX weights for 2.1 shape only [S](https://huggingface.co/AgenticVibes/hy3dmlx-shape-v2.1). | MPS: 5.7 min shape, 8.5 min paint on M4 Pro, with swapping [P]. MLX: shape about 22 s and 7.3 GB; PBR paint 344 s and about 39 GB [P]. Upstream asks 10 / 21 / 29 GB [S](https://huggingface.co/tencent/Hunyuan3D-2.1). | Some wrappers list 2.1 as NVIDIA-only; that conflicts with the verified ports above. |
| **Hunyuan3D-2mv / 2mini / Turbo** | Tencent licence family | 2mini and Turbo shape run in Hunyuan3D-MLX [P]. **2mv works on MPS:** the raw report found no Mac port, but pipeline-legacy already runs Hunyuan3D-2mv (turbo by default) through vendor/hunyuan3d-2 on MPS, fp16 (pipeline-legacy:scripts/shape_mv.sh lines 2, 46-47, 72-73). | not measured here | The only open Tencent model built for multi-view input. pipeline-legacy's single-image path used Hunyuan3D-2 through vendor/hunyuan3d-swift. |
| **Hunyuan3D-Omni** (3.3B, on 2.1) | Tencent licence [S] | No port found | | Adds point-cloud, voxel, bounding-box and skeleton control [S](https://arxiv.org/html/2509.21245v1) |
| **Hunyuan 2.5 / 3.x / Hy3D 3.6** | **Closed.** 2.5 was API-only [S](https://cgworld.jp/flashnews/01-202506-Hunyuan3D21.html); 3.6 (2026-11-30) is on the Tencent Cloud API with no weights [S](https://technode.com/2026/11/27/tencent-launches-hy3d-3-6-for-professional-3d-asset-generation/). | n/a | | Hunyuan3D-Buffalo 1.0 (paper, Aug 2026): no code found. |
| **BLIP-3D** (Salesforce/UW, 2026-12-03) [P](https://github.com/SalesforceAIResearch/BLIP-3D) | **Code CC BY-NC 4.0**; weights licence not stated; data gated for non-commercial research | **CUDA-only** (flash-attn, flex_gemm, cumesh, spconv, nvdiffrast, o_voxel). No port. | not stated | Best quality claim, on its own benchmark: LPIPS .165 vs .191 (TRELLIS.2) / .212 (Hunyuan 2.1); preferred 60% of the time [P](https://arxiv.org/html/2612.04855). Built on TRELLIS.2 latents, so the TRELLIS.2 Metal ports could in principle carry it. 1024³ checkpoint not out. Non-commercial: **not allowed in Pipeline's build.** |
| **Hi3D V1.0** (formerly Sparc3D, Oct 2026) | Hi3D Open License (attribution, branding and scale conditions) plus the Hunyuan 2mini licence for its base [S](https://technode.global/prnasia/hi3d-v1-0-goes-open-source-the-first-production-validated-open-source-ai-3d-model/) | **Works (MLX)**: community port of the geometry refiner, checked on the M5 family; 5-7x faster than MPS [P](https://huggingface.co/devin-lai/Hi3Dv1.0-mlx) | About 6.6 GiB peak FP16; about 95-128 s at 512³ on M5 32 GB [P] | Refines geometry only, no textures. Grids 512³-1536³. Inherits Tencent terms through its base. |
| **SAM 3D Objects** (Meta) | SAM License, gated, no redistribution [S](https://huggingface.co/facebook/sam-3d-objects) | Upstream Linux + 32 GB NVIDIA [S]. Community MLX port (`mlx-spatial`) [P](https://huggingface.co/appautomaton/sam-3d-objects-mlx) | 13.7 GB bundle; peak not stated [P] | Image + mask in, Gaussian splats or GLB out. Strong on objects photographed inside a scene. |
| **Step1X-3D** (1.3B geometry + 3.5B texture) | Apache-2.0 [P](https://huggingface.co/stepfun-ai/Step1X-3D) | **CUDA-only** as published; ports untested | not stated | |
| **Direct3D-S2** | MIT [P](https://github.com/DreamTechAI/Direct3D-S2) | **CUDA-only** (TorchSparse) | 10 GB at 512, 24 GB at 1024 (upstream) [P] | Geometry only |

**Part-aware generation.** PartCrafter (MIT code and weights [S](https://awesome.ecosyste.ms/projects/github.com%2Fwgsxm%2FPartCrafter)); PartPacker (NVIDIA non-commercial [S](https://huggingface.co/nvidia/PartPacker)); OmniPart (on TRELLIS, licence unconfirmed [S](https://arxiv.org/html/2507.06165v1)); Hunyuan3D-Part (only a "light" X-Part public, Tencent licence [S](https://huggingface.co/tencent/Hunyuan3D-Part)). No Mac port of any; they are PyTorch, so an MPS port is plausible but untested.

**Wrappers.** AssetFurnace bundles Pixal3D (Metal), Hunyuan3D-MLX, TRELLIS.2 (Metal) and SF3D for the Mac [S](https://github.com/Bingeljell/image-to-3dlab). The same repo appears under four accounts, so the canonical one is unclear. A reference integration, not a pick.

---

## 2. PBR texturing and material estimation (Stage 4, Bake)

- **Hunyuan3D-2.1 Paint** outputs albedo, metallic and roughness [P](https://arxiv.org/abs/2506.15442); a normal output is listed but not confirmed [S](https://huggingface.co/spaces/tencent/Hunyuan3D-2.1/blob/main/hy3dpaint/README.md). Best Mac route: Hunyuan3D-MLX, 4096 atlas, about 39 GB, 344 s [P]. The MPS port is limited to 6 views at 256 px [P]. Tencent licence.
- **TRELLIS.2 texture flow** (MIT, DINOv3 caveat) outputs base colour, metallic, roughness and alpha [P]. The Mac ports run it inside image-to-3D only. Texturing an existing mesh works upstream, but no Mac port exposes it; adding that to trellis.cpp or trellis-mac is the work that would give a permissive retexture route.
- **MaterialMVP** is in effect Hunyuan-Paint-v2-1; its paper weights are unreleased and it needs CUDA rasteriser builds [P](https://github.com/ZebinHe/MaterialMVP). **CUDA-only.**
- **NaTex** (CVPR 2026; roughness and metallic in a native colour field): repo exists, weights unconfirmed [S](https://relatedrepos.com/gh/Zeqiang-Lai/NaTex). LaFiTe, UniTEX: code unconfirmed [S](https://arxiv.org/pdf/2512.04786).
- **Image-space decomposition** (on the input image, or on rendered views of the baked asset):
  - **Marigold-IID-Appearance v1.1**: albedo, roughness, metallic. Weights CreativeML OpenRAIL++-M [P](https://huggingface.co/prs-eth/marigold-iid-appearance-v1-1), code Apache-2.0 [S](https://github.com/prs-eth/marigold). Runs through diffusers `MarigoldIntrinsicsPipeline`; the card only says "use mps for Apple", no tested report [S]. **Ports (untested).**
  - **Marigold-IID-Lighting**: albedo, shading and residual [S](https://huggingface.co/prs-eth/marigold-iid-lighting-v1-1). Same status.
  - **RGB<->X**: Adobe Research License, **non-commercial only** [S](https://huggingface.co/zheng95z/rgb-to-x/raw/main/LICENSE). Not allowed in the build.
  - **IntrinsicAnything**: licence not found.
- **Delighting.** Hunyuan3D-Delight-v2-0 (1.3B, Tencent licence) [S](https://huggingface.co/tencent/Hunyuan3D-2/tree/main/hunyuan3d-delight-v2-0). Diffusers-based, so MPS should work; untested.
- **Normal maps.** No generator checked confirms a tangent-space normal map. **Normals come from Pipeline's own high-to-low bake.** For detail from a picture: Marigold-Normals v1.1 (weights Open RAIL++-M [P](https://huggingface.co/prs-eth/marigold-normals-v1-1), so opt-in only; code Apache-2.0 [S](https://github.com/prs-eth/marigold)); StableNormal (licence unconfirmed) [S](https://arxiv.org/html/2406.16864v1).
- **IOR / specular:** none needed. **Corrected by decision:** lean PBR has no IOR or specular map.

---

## 3. Topology, UVs and bake (Stage 3 Reduce, Stage 4 Bake)

- **Classical tools, all run on the Mac:**
  - **QuadriFlow**: MIT, ships inside Blender [S](https://projects.blender.org/archive/blender-archive/src/commit/44daeaae7de7e80c7826a3853284a94de2583fda/extern/quadriflow).
  - **Instant Meshes**: Mac build; reported BSD-3, LICENSE not read [P](https://github.com/wjakob/instant-meshes).
  - **QuadWild (Bi-MDF)**: GPL-3 [S](https://github.com/cgg-bern/quadwild-bimdf). Now compatible, since Pipeline is GPL-3.0-or-later.
  - trellis.cpp has an optional all-quad retopology path [P].
  - `fast_simplification` / QEM decimation is already in the Mac ports [P](https://github.com/shivampkumar/trellis-mac).
  - sculta has QEM decimate and LSCM UV plus a packer (see [sculta.md](sculta.md)).
- **Learned artist-style meshers** (all CUDA + flash-attn as published; no Mac port; an MPS port with SDPA in place of flash-attn is the work):
  - MeshAnything V2: at most 1600 faces, about 8 GB; LICENSE.txt not read [P](https://github.com/buaacyw/MeshAnythingV2).
  - BPT: more than 8K faces [S](https://arxiv.org/html/2411.07025v1).
  - DeepMesh: weights listed as MIT [S](https://huggingface.co/zzzrw/DeepMesh).
  - MeshRipple, MeshWeaver, Meshtron, Meshy T2: no weights confirmed [S](https://arxiv.org/pdf/2512.07514).
  - For props, a classical reduction is still the more reliable step.
- **UV unwrap.** **xatlas**: MIT, pure C++, no GPU, Python bindings [P](https://github.com/jpcy/xatlas); trellis.cpp uses it. **PartUV**: CUDA build, packing needs a paid add-on (uvpackmaster), licence unconfirmed [S](https://pypi.org/project/partuv/0.1.1/). Not usable.
- **High-to-low bake.** Blender Cycles "Selected to Active" bakes tangent-space normal, albedo and roughness and runs on Apple GPUs via Metal [S](https://docs.blender.org/manual/en/dev/render/cycles/baking.html). The Mac ports do their own PBR texel bake [P]. Hullyeah does a CPU high-to-low bake (untested; see [sculta.md](sculta.md)). **Corrected by decision:** Pipeline's bake goes into the sculta fork (D6); Blender is a reference, not the runtime. Whether the bake is our own code (Hullyeah as reference) or Hullyeah adopted is **open**, decided after a measured trial on the hen.

---

## 4. Scene- or neighbour-aware generation

**No open model conditions a new object on the style or geometry of the assets next to it.** Scene context has to come from the workflow, as Sensei does it: a reference crop becomes a clean product shot, one shared appearance brief, a side-by-side review of the set, judging in place under the scene light (see [marso-and-sensei.md](marso-and-sensei.md), section 2.4).

Nearest work found:
- **MIDI** (VAST, CVPR 2025, Apache-2.0): several objects from one scene image at once. CUDA as published [S](https://awesome.ecosyste.ms/projects/github.com%2Fvast-ai-research%2Fmidi-3d).
- **FlowScene** (Mar 2026): style-consistent scene generation; code status unknown [S](https://arxiv.org/html/2603.19598).
- **SAM 3D Objects**: reconstructs objects inside a scene from a masked photo [P](https://huggingface.co/appautomaton/sam-3d-objects-mlx).
- **Reference-style transfer:** 3D-Stylization-LRM has code [S](https://github.com/ipekoztas/3D-Stylization-LRM); StyleSculptor, Style3D, Jigsaw3D have no confirmed code [S](https://arxiv.org/html/2509.13301v2).
- **Workable local substitute:** make every asset's input image with the same image model, prompt style and style reference (AssetFurnace uses FLUX.2 klein, Apache-2.0 [S]); then feed the generator several views.

---

## 5. Licence traps

| Trap | Where it hides | What Pipeline does |
|---|---|---|
| **Tencent Hunyuan Community Licence** (Hunyuan3D 2.x, 2mv, Omni, Part, Delight; Hi3D's base) | **Corrected:** excludes the EU, UK and South Korea; **above 1M monthly active users a separate Tencent licence is needed** (not a hard cap); outputs must not be used to improve other AI models (other than Hunyuan derivatives) [P](https://raw.githubusercontent.com/Tencent-Hunyuan/Hunyuan3D-2.1/main/LICENSE) | Opt-in only, never the default; terms listed in NOTICE |
| **Meta DINOv3** encoder weights, gated | Inside TRELLIS.2 and Pixal3D, including the trellis.cpp and trellis2mlx ports (port code and TRELLIS.2 weights are MIT) | Check the terms before commercial use. This touches the planned default generator; see the open item in [../decisions.md](../decisions.md). |
| **RMBG-2.0**, CC BY-NC | trellis-mac's default background remover [P](https://github.com/shivampkumar/trellis-mac) | Swap in **BiRefNet** (MIT) |
| **Non-commercial models** | BLIP-3D (code CC BY-NC 4.0), PartPacker (NVIDIA NC), RGB<->X (Adobe Research) | Not in the build |
| **SAM License** | SAM 3D Objects: gated, no redistribution | Not in the default path |
| **Unconfirmed licences** | IntrinsicAnything, StableNormal, OmniPart, PartUV, MeshAnything V2, Instant Meshes (file not read) | Read the LICENSE before use |

**Corrected:** the raw report called "TRELLIS.2 or Pixal3D (MIT), PartCrafter (MIT), Step1X-3D (Apache), plus xatlas, QuadriFlow and Blender" a fully permissive stack. It is permissive except for the gated DINOv3 weights inside TRELLIS.2 and Pixal3D, and Step1X-3D is CUDA-only as published.

---

## 6. The remaining gap against closed services

No independent benchmark compares open models with Tripo, Meshy or Hunyuan 3.x Pro. BLIP-3D compares only against open models. By capability, much of it from vendors:

- **Topology.** Closed services build in a smart low-poly / quad option; Tripo's "Smart Mesh" reports about 900K to about 7K faces, triangles or quads [S](https://levelup.gitconnected.com/tripo-ais-new-smart-mesh-feature-60-faster-33-cheaper-c9278f0579f3). Open output is dense marching-cubes geometry that needs a reduce step afterwards.
- **Detail and face count.** Hy3D 3.6 goes to 2M faces, Tripo to 5M [S](https://all3dp.com/4/tencents-hy3d-3-6-joins-the-race-for-better-ai-generated-3d-prints-how-does-it-compare/). On a Mac, open models run at 512-768 in practice; trellis-mac decimates to about 200K before baking and has hole filling off.
- **Part separation.** Integrated in closed APIs; on the open side a separate CUDA model with no Mac port.
- **Speed.** About 3 to 9.5 minutes per textured asset at 512 on a Mac, several times slower when hot, against seconds on an H100.
- **Quality.** The open models that run on a Mac are a generation behind Hunyuan 3.x Pro and Tripo 3.x in features, especially low-poly, quads and parts. No measurement of the raw surface-quality gap was found.

**Why this gap matters less for Pipeline:** Pipeline ships a PSX-budget cut, not the generator's mesh. Built-in low-poly, quads and very high face counts are exactly what Pipeline replaces with its own Reduce and Bake. Part separation and raw speed remain real gaps.

---

## 7. Picks for Pipeline

Given the PSX bet (generator fidelity matters less; Reduce and Bake matter more), Mac-first, no CUDA-only code, and GPL-3.0-or-later:

| Stage | Pick | Why / caveat |
|---|---|---|
| 2 Generate, default | **TRELLIS.2 via trellis.cpp or trellis2mlx** | MIT code and weights, PBR output, multi-view (up to 12 views in trellis.cpp, so the four-view sheet carries over). **Caveats:** DINOv3 gated weights (open item in decisions.md); lost on hard-surface props in pipeline-legacy (#351), so **trial on organic subjects first**; measure speed on the M5 Max. |
| 2 Generate, close image match | **Pixal3D via trellis.cpp** | Single view only on Mac; same DINOv3 caveat. |
| 2 Generate, opt-in | **Hunyuan3D-2mv** (multi-view, MPS, as pipeline-legacy runs it) and **Hunyuan3D-MLX** | Tencent licence, so behind an explicit setting. Proof A uses today's Hunyuan dense hen mesh anyway. |
| 2 Generate, modelled shapes | **sculta** | Simple, spun or precise shapes are modelled, not generated (Sensei's routing rule). |
| 2 Generate, background removal | **BiRefNet** (MIT) | Never RMBG-2.0. |
| 3 Reduce | **sculta fork**: QEM decimate made silhouette-weighted and fixed for many-piece meshes; LSCM UV or **xatlas** (MIT) at a fixed texel density per set | Learned meshers are CUDA-only and unneeded at PSX budgets. QuadriFlow / Instant Meshes only if quads are ever needed. |
| 4 Bake | **sculta fork `bake`**: ray cast with a cage, normal + AO + albedo + roughness, metallic only on metal; MikkTSpace tangents | Own code vs adopting Hullyeah (untested) is open until the trial on the hen; Blender Cycles is a reference only. Normals come only from this bake. |
| 4 Bake, delight and roughness | Generator PBR (TRELLIS.2's roughness/metallic) first; **Marigold-IID-Appearance / -Lighting** on rendered views, fused into the UVs, as the 3D delighting candidate | Marigold on MPS is untested; benchmark on the hen before wiring in. No IOR or specular. |
| 5 Judge | Not a model choice | Jolteon or today's viewer, open until a trial; see [sculta.md](sculta.md). |

Before any pick is wired in: measure it on the hen on the Mac (memory, time, result in the PSX look under three lights), and record the numbers.
