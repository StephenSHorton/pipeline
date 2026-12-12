# Research: Marso Studio and the Sensei environment workflow

What two outside workflows do, step by step, and what Pipeline takes from them.

- **Marso Studio** (marso.app, by M-XR) is a hosted, paid node graph that turns images into PBR-textured 3D assets.
- **Sensei** (`UnrealSensei/sensei-environment-workflow`, MIT) is a pack of rules and scripts. It lets a coding agent build a whole environment in Blender, over MCP, from one reference image. It calls Marso through the upstream skills in `mxr-software/marso-skills`.
- **pipeline-legacy** is the old Pipeline repo (github.com/StephenSHorton/pipeline-legacy, previously ai-asset-pipeline). Paths written `pipeline-legacy:<path>` point into it.

This note is a curated copy of a checked gap report and a reading of the Sensei repo. Where a later decision changed a conclusion, it says **corrected**. Credit prices, plan caps and dates are as the Marso docs gave them on 2026-12-12; they change.

## Labels

| Label | Meaning |
|---|---|
| **[docs]** | The Marso docs say it. |
| **[Sensei]** | The Sensei repo or the upstream `marso-skills` say it. |
| **[inferred]** | Reasoning from those sources. Not stated anywhere. |

---

## 1. Marso Studio, step by step

### 1.0 What it is

- A hosted node graph. Every entry point draws on the same credit balance at the same prices: the web editor, add-ons for Blender, Unreal and Isaac, an MCP server at `mcp.marso.app/mcp`, and a REST API at `api.marso.app/api/public/v1/`. **[docs]**
- The entry points do **not** all offer the same nodes. **[docs]**
  - Retexture can be run by an agent through Blender's own MCP server, but not through Marso MCP.
  - The Blender "Studio" tools run locally and cost nothing.
  - **[Sensei]** Every upstream skill dropped the hosted Marso MCP.
- Geometry comes from third-party generators: Tripo, Hunyuan and Meshy. **[docs]**
- **I2M** ("image to material") is the only model the docs present as M-XR's own. Assets are tagged like `M-XR I2M v1.2`. In the docs' words: *"The generator decides your geometry and base colour; I2M decides your materials."* **[docs]**
- The docs never name the image generator, the edit model, Detect Objects, the model behind Make tileable, the retexture painter or the metadata LLM, and never say whether they are third-party.

### 1.1 Input prep

- **[docs]** A single image must show one solid object that fills most of the frame.
  - The most common failure: *"the object is too small in the image. Crop tight."*
  - A fruit bowl or a loaded shelf counts as several objects and fails.
  - Thin, wiry or transparent shapes fail at reconstruction.
- **[docs]** Images: PNG, JPG or WebP, up to 20 MB. API uploads are capped at 4096x4096 px (`IMAGE_RESOLUTION_EXCEEDED`).
- **[docs]** Your own meshes: GLB (recommended), USDZ or FBX, up to 100 MB. Retexture takes up to 550 MB; PBR on a library USDZ takes up to 1 GB.
  - They need a base-colour image texture. Vertex colours are rejected.
  - They need unique, non-overlapping UVs inside 0-1. Tiling UVs outside 0-1 pass the validator but are "effectively unsupported".
  - Tiling or procedural textures must be baked to one UV map first. *"PBR can't fix broken UVs or geometry."*
- **[docs]** Meshes must not already carry PBR maps; those work against the prediction. The base colour should carry shading and lighting cues, which *"outperforms flat shading"*.
- **[Sensei]** Background rule for product images, because *"the generator bakes the photo's light into the texture"*:
  - White or very light neutral-grey seamless background, soft even light, three-quarter view.
  - Mid grey for white or light objects. Never black, dark or coloured.
  - Check before 3D. If the background is dark or has spill, regenerate the image, the cheap step (`generated-intake.md` "Background rule"; `PIPELINE.md` 4b).
- **[Sensei]** Library first: search Sensei's own library and the Marso library before generating anything.

### 1.2 Concept / reference image

- **[docs]** Generate Image (10 credits) has three tabs:
  - **Object:** the route for one asset going to 3D.
  - **Scene:** 16:9; it can only feed Detect Objects or Edit Image.
  - **Blank:** the prompt is sent as typed.
- **[docs]** Object and Blank accept reference images, named in the prompt with `@`. Edit Image (10) takes a main image, a prompt and `@` references.
- **[docs]** Generate Multiview (12 credits; 12 more to redo one view) makes six turntable views: top, bottom, front, back, left, right.
- **[inferred]** The image model is never named. Six fixed views with per-view regenerate point to an image-edit model run once per view, or an MV-Adapter / Zero123++-style multi-view diffusion model.
- **[Sensei]** Check every prop image against the reference's proportions before 3D. Regenerating the image is the cheap fix.

### 1.3 Mesh generation: which generator when

| Generator | Credits (single image) | Use |
|---|---|---|
| Tripo H3.1 | 30 (Detailed texture +10) | Cheapest. Sensei's default, at the lowest poly option. |
| Hunyuan 3D 3.1 Pro (default) | 40 (custom face count 55, multi-view 60) | The only generator that takes multi-view input. Sensei's fallback. |
| Meshy 6 / 7 / 7.1 / 7.5 | 45 (8K texture +10) | Meshy 7 retires 30 Dec 2026 23:59 UTC, then runs as 7.5. Sensei always uses 7.1. |
| Tripo P2 | 120 | The low-poly option, 500-50k faces. The others start at 30k or more. |
| Hunyuan 3D 3.6 | 140 | Single image only, no texture setting. |

- **[docs]** *"No single model wins on every subject."* Hard-surface, organic and busy images each favour different models. If a mesh comes back wrong, **re-run the same image through a different generator before changing the image.**
- **[docs]** A custom face count costs extra only on Hunyuan 3.1 Pro, and needs a paid plan or the trial.

### 1.4 Cleanup, retopology and face budget

- **[docs]** Generated meshes are *"compressed automatically"* before texturing, at no charge.
- **[docs]** Remesh 3D Model (30 credits) is in the API docs but missing from the Studio nodes page.
  - Triangles: 500-20,000; empty means adaptive.
  - Quads: 500-10,000 (default 10,000), delivered as FBX.
  - `bake: true` is the default. Needs the `custom_polycount` plan feature.
- **[docs]** The Game-ready quickstart has an Advanced > Polygons setting. There is no LOD node.
- **[Sensei]** Remesh/Retopology bakes *"base colour plus a baked normal map only, so run pbr_generate afterwards."* New topology, new clean UVs, a high-to-low normal bake from the dense mesh, then PBR runs again. **This is Marso's precedent for Pipeline's Reduce + Bake.**
- **[Sensei]** The node *"is the same shape as Tripo's own Smart Retopology."*
- **[inferred]** Remesh is probably hosted Tripo retopology; a QuadriFlow / Instant Meshes-class remesher is only a guess. "Compression" is probably a decimate plus a texture rebake.
- **[Sensei]** Polygon budget by prop size:
  - Small (up to 0.5 m) and medium (up to 1.5 m): the generator's lowest option (40K at the time), then retopology to 10K (5K for very simple shapes) or 20K.
  - Large: adaptive. 100K+ only for heroes, with a recorded reason.
  - Over-budget props are regenerated, never reduced.
  - Quads (FBX, at most 10K) only for assets that will be edited, subdivided or rigged.

### 1.5 UVs

- **[docs]** Generated meshes keep the generator's own UVs unless something replaces them:
  - Remesh/Retopology makes new topology with new UVs and bakes onto it.
  - In Blender, Retexture lays out UVs itself.
  - Prepare UV (free, optional): puts all parts in one shared 2K or 4K atlas, gives hidden faces no texture space, and bakes each part's current colours as the reference for Retexture.
- **[Sensei]** Intake adds a UV-island gate.

### 1.6 PBR estimation (I2M)

- **[docs]** Generate PBR Textures on a mesh (30 credits) predicts albedo with lighting removed, metallic, roughness, IOR and normal, on the mesh's own UVs.
  - Normals are OpenGL (green up); flip green for Unreal/DirectX.
  - PBR results made before 12 Oct 2026, and image materials before 9 Nov 2026, may have no normal map.
- **[docs]** Options: `detail_transfer` (on by default); `orm` packing (accepted, does nothing yet); an optional free **Conditioning image** (`conditioning_image_asset_id`) that *"guides the look of the materials"*.
- **[docs]** With no conditioning image, Studio picks one; on the API an upload uses its associated image and a library run uses none. A changed conditioning image costs 30 again. A pipeline step stops as `CONDITIONING_IMAGE_STALE` when the mesh has changed.
- **[Sensei]** In batches, the add-on's New Texture batch holds the painted mesh for review; on approval a **render of the retextured mesh itself** is passed as `condition_image_asset_id` into PBR (`lessons.md` ~1161; `marso-notes.md` 1.22.0).
- **[docs]** Limits: 1,000 parts, 64 materials, 16 colour textures, textures up to 8192 px.
- **[docs]** Image to material (tileables): 35 credits up to 1 MP, 40 above; at most 2048 px per side (larger is refused, not shrunk). Make tileable and 16-bit displacement add 10 each. Good sources are straight-on, evenly lit, surface only.
- **[docs]** IOR is head-on reflectance on a 0-1 scale. Every map except albedo is non-colour data.
- **[Sensei]** In practice the `ior` map is a specular level; Blender's USD import maps it wrongly to IOR = 0.79*v + 1.
- **[docs]** A Retexture output with no PBR maps *"already has its light in its base colour"*. Marso paints a lit base colour on purpose and relies on I2M to remove the lighting: lit base colour in, five maps out.
- **[inferred]** How I2M removes lighting is never explained. The input is a lit base colour plus UVs, probably the geometry too. M-XR's Marso Measure capture product (RAW photos, ring flash, grey cards) suggests training on measured materials. "Detail transfer" probably carries fine detail from the generator's texture into the predicted maps.

### 1.7 Retexture

- **[docs]** 3D Retexture: 30 credits, or 120 in the experimental one-view-at-a-time mode. It paints four views together and changes base colour only; mesh, UVs and size stay the same.
  - Mode: "Edit texture" (default) or "New texture" (`edit` / `blank` in the API).
  - Prompt of 3-3,000 characters, plus optionally one reference image. Seed defaults to 5678.
  - Up to 6 side entries (front = +Z, back, left, right = +X, top = +Y, bottom, any) for logos and text, each with its own prompt and optional reference image.
- **[docs]** On the quickstart and Blender routes PBR runs again afterwards (Retexture + PBR = 60 credits). On the node graph, retexturing a library PBR result keeps its input's PBR maps.
- **[inferred]** A multi-view diffusion paint conditioned on rendered views and back-projected into the UVs, the same family as Hunyuan Paint and MV-Adapter texturing.

### 1.8 Preview and export

- **[docs]** QA before export: switch and rotate HDRIs; compare on/off against the source; render modes for normals only, no albedo, and wireframe; normal map on/off; a tiled 3x3 preview for tileables. The web viewer is only a preview, so check the downloaded maps.
- **[docs]** Exports: PNG maps, or one USDZ with embedded textures plus a 256x256 thumbnail. Pre-PBR meshes download as GLB.
- **[docs]** Every PBR-on-mesh result also gets a sim-ready USDZ from an "Enriching" pass: real-world size in metres (Z up), rigid body and collider, density, friction, restitution, and LLM metadata (name, category, materials, style period, condition, placements, tags).
- **[inferred]** Scale and physics come from a VLM/LLM classifying the object plus material lookup tables.

### 1.9 Scene assembly

- **[docs]** The scene chain:
  1. Generate Image on the Scene tab (10).
  2. Detect Objects (20 per run). Categories Environment, Set Dressing, Props, Furniture (API also `decals`). Each object gets a bbox and a tier: hero, set or filler. Caps per run: 10 objects on Artist and the trial, 20 on Artist Pro, unlimited on Studio and Enterprise.
  3. Review the selection. Deselect structure (walls, floors, ground), small or distant objects, backdrop, duplicates and fragments. Draw a box around a missed object for free; drawn boxes can carry type, tier and height in metres.
  4. Generate Reference Images (Group), 10 per object: one clean, isolated image per object, made from the scene, editable before 3D.
  5. Optional: one Edit Image prompt across the group.
  6. Generate 3D Models (Group).
  7. Generate PBR Textures (Group), 30 per object.
  8. Export one USDZ per object.
- **[docs]** Scene image guidance: describe a place, not an object ("clutter is good"); keep objects separated and reasonably large; avoid fog, extreme light and motion blur; if two detection runs don't help, fix the scene image.
- **[docs]** Cost is 30 + per-object cost x objects: 730 for 10 objects on Tripo H3.1, 830 on Hunyuan 3.1 Pro.
- **[docs]** Graph rule `scene-image-not-a-3d-source`: a scene image can never feed 3D directly.
- **[docs]** 3 free retries per object. After two failures, go back a stage: *"a bad mesh is usually a bad reference image, and a bad reference image is usually an object that was too small in the scene."*
- **[docs]** Layout and placement are left to your DCC (Blender, Unreal).

---

## 2. The Sensei environment workflow

Source: `UnrealSensei/sensei-environment-workflow` (MIT). Its `CLAUDE.md` only imports `sensei/WORKFLOW.md` (the short rules). The full text is in `sensei/pipeline/rules.md` and `sensei/pipeline/PIPELINE.md`, plus a large `lessons.md` of evidence from real runs. Everything in this section is **[Sensei]** unless marked.

### 2.1 Phases and gates

| Phase | What happens | Source |
|---|---|---|
| 0 Reference | `refs/reference.png` is the single target. Every check renders from a locked `cam_reference` and compares side by side and as a 50% overlay (`compare_to_reference`). | `WORKFLOW.md` 9, 125-134 |
| 1 Grey clay layout | Real scale, a camera fitted from vanishing points and known sizes, and a **provisional key light read from the reference's shadows**, so every later in-place check happens under roughly the final light. | `PIPELINE.md` 128 |
| 2 Decompose | List every visible object, merge repeats into asset types, check the libraries, give each type a route. | `WORKFLOW.md` 85-102 |
| 2b Proxy blockout | A grey box per instance, placed by projecting contact pixels through the camera, then `validate_placement`. User review. Box sizes become each asset's target dimensions. | `PIPELINE.md` 2b |
| 3 Pilot | One modelled and one generated asset taken all the way to lit, in place. | `WORKFLOW.md` |
| 4 Build assets | Modelled: quad-only, one UV atlas, a shape gate against a crop of the reference. Generated: see 2.2. User review. `replace_proxies` swaps in the finished asset and flags size mismatches. | `PIPELINE.md` 4 |
| 5 Materials | Retexture for modelled props; Marso tileables on real-scale UVs for structure; procedural only for uniform materials. Texture size by viewing distance (hero 4K, mid 2K, background 1K). Displacement only when relief is about 5 mm or more and changes the outline. Small glass props under about 0.6 m made opaque (temporary rule). | `PIPELINE.md` |
| 6 Compose | Kits only. A separate "Track K" is a kit-first route. | `WORKFLOW.md` |
| 7 Dress | Large to small, then clutter, then wear and decals; `validate_placement` until 0 issues; reconcile the manifest. | `PIPELINE.md` |
| 8 Light to the reference | A written lighting read, measured lit/shadow numbers, one change at a time, per-object check. User review. | `PIPELINE.md` |
| 9 Unreal export | | `WORKFLOW.md` |

- **Review stops and approval locks:** the user reviews the grey layout, the asset pass and the lit scene. Approved items are locked; later phases can't silently change them.
- **Critic loops** are tracked in `review_ledger.py`. Findings are advice to be measured before acting. The loop stops on plateau (5%/3) and runs A/B tests on flip-flops (`PIPELINE.md` 76-77; `settings.md`).

### 2.2 Generated assets and intake

- **Default route:** one studio prop image per asset type (white or light-grey background, never black, three-quarter view, subject at least 50% of the frame, ideally about 70%). The set of images is reviewed side by side, then run as one batch: Tripo H3.1 at the lowest poly option, then Marso Retopology (10K small / 20K medium / adaptive large, `bake: true`), then Marso `pbr_generate`. Hunyuan 3.1 Pro is the fallback; Meshy is always 7.1. Retopology is the only allowed way to make a generated mesh lighter (`WORKFLOW.md` 61, 65; `generated-intake.md` step 7).
- **Intake rules** (`generated-intake.md` "After import" steps 1-14):
  - keep the raw import untouched
  - delete fragments only; never weld or decimate in Blender
  - **never recalculate normals** (the generator's shading normals carry the look); flip only single faces found in back-face-culled previews
  - fix scale, orientation and origin (bottom-centre, front -Y)
  - gate UV islands
  - repair materials with masks, then re-run PBR; never hand-edit PBR maps
  - make a raw-vs-final sheet; review as PBR plus wireframe
  - repair rather than regenerate; at most two regenerations
- **Known generator failures, checked on every asset** (`generated-intake.md` step 13): transparent parts baked opaque; emissive parts painted into the texture; fine foliage returned as lumps; empty containers; invented depth on boxy panels; real or garbled brand text (paint it out of the texture **and** the normal map); speckling on flat panels; duplicated or missing features; fused moving parts; wrong scale.

### 2.3 Routing rule: model or generate

Judge how hard the shape is, not the object's category (`WORKFLOW.md` 104-119; `lessons.md` "Simple shapes: model them").

| Route | Shapes |
|---|---|
| Model | Simple, spun, jointed, precise or repeated shapes. |
| Generate | Detail-dense moulded, soft or organic shapes and clutter piles: broad-leaved plants, trees, rocks, upholstery, figures. |
| Never generate | Fine, airy foliage (ferns, grasses: they come back as lumps); readable text or flat artwork. |

*"Generating a simple shape only buys its texture, which Retexture gives too."*

### 2.4 How scene context reaches each asset

**Neither Marso nor Sensei renders the 3D scene around an asset's slot and feeds it to the mesh generator.** The generator always gets one isolated, clean, single-object image. No open model conditions generation on neighbouring assets either (see [local-models.md](local-models.md), section 4). Context comes from the workflow, in these ways:

1. **A crop of the reference conditions a clean product shot.** An automated route, not a manual one.
   - `scene_reference(label, crop_path, prompt)` uploads the crop and links it as `@crop` into an object-mode Generate Image node. Then one `batch_submit` of `scene_asset` items runs crop -> clean product image -> Hunyuan -> PBR, up to 4 jobs at once, with a review hold (`start_at 'mesh'`, `review ['mesh']`).
   - Sources: `marso-skills skills/core/marso-generate/references/several-meshes.md`; `.../marso-blender-scene-assets/references/studio-chain.md`; Sensei `lessons.md` ~1162. `PIPELINE.md` 4b (~178) uses it *"where the reference shows the object well"*.
   - The subject fills at least 50% of the frame. The crop carries the scene's real material, era, wear and proportions.
2. **Proportions come from the crop.** The image model takes proportions from the crop, not from numbers in the prompt (`lessons.md` ~123-125). A crop that hides part of the object gives the visible part's proportions: a barrel half hidden behind a table came back as wide as it is tall. Check before 3D and regenerate the image (cheap); after 3D, scale one axis of the mesh rather than regenerating.
3. **One brief and a side-by-side set review.** A shared `appearance-brief.md` sets palette, era, wear and material roles. The whole set of prop images is reviewed side by side for consistent era, wear and lighting before anything goes to 3D (`PIPELINE.md` 178).
4. **Adopted scenes use a studio render.** A replacement for an object already in the scene starts from an isolated studio render of that object, never text alone (`PIPELINE.md` 104-111).
5. **Unseen areas start from the scene's own clay render** (`PIPELINE.md` 267-281, section 7b; `lessons.md` 924). `edit_scene_image` runs on a clay render of the new area, prompt starting *"render this exact clay image... keep its camera"*. Style references: a crop of the reference (materials only) and an already approved neighbouring view. **Never the full reference**: the model then copies its composition.
6. **Tileable swatches use a square crop** (`lessons.md` ~438-446; `marso-notes.md` 1.22.8). Use `generate_scene_image` in object mode with a square 2048 px crop as the appearance reference; the swatch comes back at the crop's size and aspect. 8 of 8 worked first try. State patch size in metres and unit size in cm. Swatches come out de-lit, so judge colour in the lit comparison. At most about 5 at once (rate limit).
7. **Retexture gets no image.** The prop image and reference crop are described in words (`reference_path ''`). New looks use the staged route: Retexture, inspect the unlit paint, make a condition image, then PBR (`marso-precedence.md`).
8. **Everything is judged in place.** Per-object ID-mask crops compare render with reference under the provisional key light (`PIPELINE.md` "Per-object check"; `scripts/blender/object_compare.py`). Material families are checked (`lessons.md` ~571-576): grade members against each other within about 5% in tone; sample a material on every object that uses it; if lit and shaded samples can't both match, treat it as a lighting problem. Example: one member given its own darker albedo made dark stubs among the weathered oak.
9. **Segmentation prototype.** Grounding DINO + SAM 2.1 with tiling cuts objects out of the reference. Cut-outs are partial, so they serve only as a visual reference for an image edit that makes a clean product shot, never as direct 3D input (`scripts/segment/README.md`; `lessons.md` 90-108).
10. **On Marso's side,** the PBR conditioning image, and a Blank image wired into PBR as a "Scene reference", let scene context steer the materials.

Other details: flat artwork is reproduced front-on by `generate_scene_image` with the crop as "subject", after upscaling the crop to 1536-2048 px (`lessons.md` 248, 605). Multi-view generation from extra reference angles is only a future idea in Sensei (`future-workflows.md` A and C).

**Open:** the exact `generate_scene_image` reference roles ("subject", "appearance", "style") belong to the Marso add-on and are only partly documented; the upstream `addon-images.md` was not read.

---

## 3. What pipeline-legacy already had, in brief

From the gap report (all paths in pipeline-legacy, on origin/main):

- **Ahead of Marso:** a four-view drawing sheet with consistency, mirror, facing and likeness checks (`scripts/flat2d/views.py`, `scripts/flat2d/photo.py`), and multi-view shape input through Hunyuan3D-2mv on MPS (`scripts/shape_mv.sh`), which Marso charges 60 credits for.
- **Missing:** any normal, AO or specular map; a high-to-low bake (today's rebake is KD-tree nearest-point, `scripts/reduce_mesh.py` 117-173); a fill-ratio gate; a working style brief (`styled_prompt()` in `scripts/projects.py:449` is never called); a second shape generator; a failure checklist; in-context review.
- **Wrong defaults:** metallic 0 / roughness 1 hard-coded in `forma_build.py:280`, `reduce_mesh.py:179`, `psx_lowpoly.py:767`, `stylize_pixel.py:344`, `scripts/workbench/mesher.py:300`. Delighting is 2D only (`scripts/delight.py`) and fails on dark materials (the cow, the melon).
- **Spill:** the magenta key leaves colour casts (`scripts/workbench/playbook.md` 88-91). The hen's tail shows it today.

---

## 4. What Pipeline takes from them

Tied to Pipeline's stages (1 Concept, 2 Generate, 3 Reduce, 4 Bake, 5 Judge, then Export) and the sculta fork's to-do (see [sculta.md](sculta.md)).

**Corrected against the gap report's own recommendations:**
- The gap report proposed writing IOR/specular (`KHR_materials_specular`). **Corrected:** Pipeline's lean PBR has no IOR or specular map. It keeps albedo with lighting removed, roughness, a small normal map and AO, plus metallic only on metal.
- The gap report proposed the radio as proof asset. **Corrected:** the first proof is the hen (pipeline-legacy `out/a-ps1-style-graphics-of-a-chicken-2`, on the Mac).
- Sensei's "never weld or decimate" applies to the **raw generated source**, which Pipeline keeps untouched. Pipeline reduces on purpose, but from that kept source, in its own Reduce stage (Marso's Remesh is the same idea).

| Take | From | Pipeline stage |
|---|---|---|
| Light neutral-grey background (mid grey for light objects, never coloured); subject fills at least 50% (aim 70%); a fill-ratio gate before 3D | Sensei background rule; Marso input rules | 1 Concept |
| One shared appearance brief per set; side-by-side review of the set before any 3D | Sensei `appearance-brief.md`, `PIPELINE.md` 178 | 1 Concept |
| Check proportions before 3D; after 3D fix one axis by scaling, don't regenerate | Sensei `lessons.md` ~123-125 | 1 Concept, 5 Judge |
| Route by shape difficulty: simple, spun, precise -> modelled in sculta; moulded or organic -> generated; fine foliage and readable text -> never generated | Sensei `WORKFLOW.md` 104-119 | 2 Generate |
| On a bad mesh, retry the same views on a second generator before redrawing | Marso docs 1.3 | 2 Generate |
| Keep the raw generated source untouched; never recalculate its normals; it is the bake source and never ships | Sensei intake | 2 Generate, 4 Bake |
| New topology, then a high-to-low normal bake from the dense mesh, then materials | Marso Remesh (`bake: true`) | 3 Reduce, 4 Bake |
| Lit colour in, delit maps out; condition the material step on a reference image or a render of the approved asset; mark materials stale when the mesh changes | Marso I2M, conditioning image, `CONDITIONING_IMAGE_STALE` | 4 Bake |
| Sensei's known-failure list as checks (opaque transparents, baked emissive, lumpy foliage, empty containers, invented panel depth, brand text in texture and normal map, speckling, duplicated or missing features, fused parts, wrong scale) | Sensei `generated-intake.md` step 13 | 5 Judge |
| Judge in place: next to approved neighbours, under a fixed key light, with a material-family tone check (about 5%) | Sensei per-object check, `lessons.md` ~571-576 | 5 Judge |
| QA views: rotating light, normals only, no albedo, wireframe, normal map on/off | Marso preview | 5 Judge |
| Critic findings are measured before acting; stop on plateau; A/B on flip-flops | Sensei `review_ledger.py` | 5 Judge |
| Normals stored OpenGL (green up); flip green for Unreal | Marso docs 1.6 | Export |
| Real-world size and simple metadata per asset | Marso "Enriching" | Export (`asset.json`), not on the stage list yet |

**Not on the stage list (later, if wanted):** a scene -> objects route (detect, mask, crop, clean product shot, batch generate with a review hold); retexture by words with per-side prompts; tileable swatches from a square crop; Sensei-style layout, proxies and lighting to a reference. Pipeline stays asset-first for now.
