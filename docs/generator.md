# Generator build spec: pictures and words to a dense source, behind the model licences

Status: **built**, 2026-12-13. Written as the build spec, kept up with the code since. It turns decisions.md **D22** (TRELLIS.2 through trellis.cpp is the default
generator, behind a step where the user accepts each model licence) into work five builders can do at once.
Where this file and decisions.md disagree, decisions.md wins; where this file and older docs disagree on the
generator, this file wins until the docs builder brings them in line.

Names used here:

- **trellis.cpp**: [github.com/pwilkin/trellis.cpp](https://github.com/pwilkin/trellis.cpp), MIT, a C++/GGML
  port of Microsoft's TRELLIS.2 that runs on Metal. Its command-line program is `trellis-cli`.
- **GGUF**: the weight-file format trellis.cpp reads.
- **Concept**: the step that draws a four-view sheet (front, right, back, left) from words and/or a picture.
- **Generate**: the step that turns the drawn views into a dense textured mesh with trellis.cpp.
- **Registry**: `stages/models.json`, the checked-in list of every model Pipeline can use.
- **Accept record**: the line in `licences-accepted.json` that says the user accepted one model's licence text.
- **Builders**: the five agents that build this spec: **core**, **generate-stage**, **concept-stage**, **ui**,
  **docs** (section 11).

## 1. The make, start to finish

A user's photo is only a **reference**. Every make from a picture or words first **draws** a four-view sheet,
then builds 3D from the sheet. The photo is never one of the views (architecture.md "Stage 1: Concept";
roadmap M8 "Feed it the four-view sheet"). D17: the make does not wait for anyone to approve the drawing.
D18: the set's style brief (`set.json` "brief") goes into every drawing.

```
Make field: picture or words
  -> core: are the needed models accepted and installed?  no -> nothing is made; Settings downloads them
  -> new asset folder in the current set, first settings, Version 1
  -> bin/make-asset:
       concept   Qwen draws the sheet (front, right, back, left) on light grey          stages/concept/run.py
       generate  BiRefNet cuts each view, clean the edge, trellis-cli builds the mesh  stages/generate/run.py
       source    fail fast: faces, flat card, sheet, missing end, big hole; face it, stand it on 0  stages/generate/source.py
       unspill, delight, match, parts, reduce, unwrap, bake, inspect, master, sbox, unreal, roblox, verify (as today)
```

**Escape hatch, not the default:** the asset setting `"concept": 0` feeds one picture straight to Generate as a
single front view. Words with `"concept": 0` fail ("concept is off and there is no picture").

A dense `.glb` dropped on the Make field works as today (D21), plus the new `source` check.

## 2. Measured facts this spec rests on

All on the M5 Max (128 GB), 2026-12-13, on a busy machine. Anything else here is untested.

- trellis.cpp at commit `7c600c64b547fddb989c66df0b1cb045add788ed`, built with Ninja, `CMAKE_BUILD_TYPE=Release`,
  `TRELLIS_WEBP=OFF`, `TRELLIS_RETOPO_MATCHING=OFF`, `TRELLIS_RETOPO_COLLISION=OFF`, Metal on (`GGML_METAL=ON`,
  embedded library). One single-view hen at the 1024 cascade: about 8.5 minutes, 4.98 GB peak memory footprint.
- `--seed` defaults to **random** (the code treats 0 as "pick one"), although `--help` says 42. Always pass a
  seed from 1 to 2147483647.
- `--faces 190000` keeps the output under sculta's 200,000-face import limit.
- The raw hen cut-out (soft alpha edge, magenta key fringe) gave a flat card or a sheet through the middle. Hard
  alpha (alpha >= 128 becomes 255, else 0, colour zeroed under 0) fixed the shape but left a magenta speck on the
  comb. Output carries metallic about 0.51 everywhere (factor 1.0, blue up to 160). Output stood below the ground
  (lowest point y = -0.41).
- Flatness of the trial outputs, measured for this spec with the exact tests of section 7.6 (box ratio: thinnest
  over longest side on the principal axes; slab share: the largest share of surface in one interior slab):

  | Trial output | Triangles | Box ratio | Slab share | Longest axis | What it is |
  |---|---|---|---|---|---|
  | raw cut-out, seed 42 | 291,292 | 0.004 | 0.0001 | X | flat card |
  | raw cut-out, random seed | 277,664 | 0.37 | 0.061 | X | the sheet through the middle (its preview render shows it: black, along the middle plane, over the back and under the belly) |
  | hard alpha, seed 42, 190k | 183,510 | 0.49 | 0.004 | Z | good hen |

  Three samples, all hens: the thresholds below are starting values, not proven limits.
- The slab share alone does not tell that sheet from an ordinary prop: block-built ones measure 0.19 (chair), 0.32
  (table), 0.14 (cart), 0.24 (house), 0.10 (lantern). Two more measurements on the slab do (section 7.6): **through**,
  the share of it with body on both sides, and **out**, how far it sticks out past the rest of the model. The sheet hen:
  0.47 and 0.73. The eleven block props in the tests: never both over their limits (0.2 and 0.1). The good hens: no
  upright slab large enough to look at.
- Facing is not fixed: the good hen's long axis is Z, the raw ones' is X. trellis.cpp's own notes say it follows
  the model's pose prior. The `source` step now checks it and turns the mesh (section 7.6).

**Four-view runs** (the proof, 2026-12-13: one hen picture, two seeds, so two sheets and two meshes; busy machine;
peaks are `/usr/bin/time -l` memory footprints). Version 2 reused Version 1's drawing and mesh, Version 4 Version 3's.

| | Version 1 | Version 3 |
|---|---|---|
| Sheet (Qwen-Image-Edit-2511, 8 steps) | 262 s, two tries, peak not measured | 147 s, one try, 51.9 GB |
| Cut (BiRefNet, four views) | 768 s (12.8 minutes), 5.7 GB | 973 s (16.2 minutes), 5.9 GB |
| Build (four views, res 1024, 190,000 faces asked) | 1,086 s (18.1 minutes), 5.7 GB | 861 s (14.4 minutes), 4.3 GB |
| Triangles, box ratio, slab share | 178,644, 0.42, 0.004 | 183,058, 0.36, 0.004 |
| Longest axis as built | Z, head at +Z: right | X, head at +X: a quarter turn off |

- BiRefNet inside trellis.cpp does run on this Mac, although the GGUF repo's README calls it "CUDA only".
- The 90/270 mapping of section 7.5 held on Version 1. Version 3 used the same mapping and came out a quarter turn off
  and too long for its height (length over height 0.97 in the drawn side views, 1.31 in the mesh). Cause not found.
- Version 1's two tries both drew the side views facing the same way; the mirrored-view rule (section 8) stood in.
- **How many views** (2026-12-13: the cleaned views of those two sheets, same seed and settings, only the views fed to
  the build changed; every result measured against all four drawn views). *Match* is the mean shared outline over the
  four quarter views (1 is perfect), *colour* the mean Lab distance (lower is better), *length* over height.

  | Fed to the build | Sheet of Version 1 (length drawn 0.98) | Sheet of Version 3 (length drawn 0.97) |
  |---|---|---|
  | four views | match 0.83, colour 16, length 1.02 | match 0.74, colour 23, length 1.31, a quarter turn off |
  | front + right | match 0.77, colour 15, length 1.15; the fullest body, one clean comb, dark tail | **flat card** (box ratio 0.004), nonsense paint |
  | front only | match 0.74, colour 22, length 1.16, an invented brown tail | **flat card** (0.022) |
  | right only | match 0.86, colour 19, length 1.03, one clean comb, grey tail | a hen with **a sheet through the middle** |

  So `views` stays at four: it is the only choice that gave a whole hen from both sheets. A drawn view is flat, level and
  evenly lit, and from one or two of those the model sometimes builds a picture on a card; that is its first stage (the
  coarse shape): four views with `--mv-stages tex`, which shapes from the front view alone, gave the same card. But when
  one or two views worked, by eye the hen was **better** than the blend of four (front + right best of all): a fuller
  body, one comb instead of two crossed ones, a tail with feathers. The source check catches the broken ones, so "build
  from front and right, fall back to four when it FAILs" is the next thing to try; not built, and two sheets are too few
  to know how often it would fall back. A sharper blend (`--blend-temp 4`, Version 1's sheet) gave one comb instead of
  two and nothing else better (match 0.82, colour 18), so the default 2 stays.
- **Why a four-view hen can be too long.** Not noise: the same build run twice measures the same. Not the facing: with
  Version 3's views turned to where its mesh really faced (`--yaw-offset 90`) the length stayed 1.31 (the colours got
  closer, 18 against 23, the tail got worse). trellis.cpp says as much (`docs/spec/30-multiview.md`): the views cannot
  override the model's own idea of the pose. Another seed is the way out, and the proportions check says when.
- `delight` 1 on Version 3 took real colour out with the light: the slate-grey tail of the paint came out cream. At 0.5
  much of the grey stays. So a picture or words now starts at 0.5 (section 9.1).

## 3. Model registry: `stages/models.json` (owner: core)

One checked-in file. The core reads it; `bin/make-asset` reads it only for file names and hashes (to build
reuse keys); the UI gets it through `list_models`.

### 3.1 Shape

```json
{
  "_about": "Every model Pipeline can use. docs/generator.md section 3. Hashes are sha256 of the exact bytes.",
  "version": 1,
  "base_url": "https://huggingface.co",
  "models": [
    {
      "id": "dinov3",
      "name": "DINOv3 ViT-L/16 image encoder",
      "for": "Reads each drawn view for TRELLIS.2 (Generate)",
      "steps": ["generate"],
      "licence": {
        "name": "DINOv3 License",
        "url": "https://ai.meta.com/resources/models-and-libraries/dinov3-license/",
        "text": "licences/dinov3.txt",
        "sha256": "25d122eb8f5b880fd23c736fb6ea8018ee45c12237e00b8a86d14c653904999e"
      },
      "accept": true,
      "source_note": "GGUF conversion by ilintar of facebook/dinov3-vitl16-pretrain-lvd1689m; still under Meta's DINOv3 License",
      "files": [
        {"folder": "trellis-gguf", "dest": "dinov3.gguf", "repo": "ilintar/trellis2-gguf",
         "revision": "a57397bd3d351599d9729fc144b3f87c3f87d65b", "path": "dinov3.gguf",
         "size": 606773440, "sha256": "b2e84087aebeb06440da4f5970413153f7f27f71ede7bab993e82accd839d936"}
      ]
    }
  ]
}
```

Field rules: `id` is lower-case letters, digits and `-`. `steps` names the make-asset steps that load it.
`folder` is a sub-folder of the models folder; every file of one `folder` must end up under one root (section
5.3). `dest` is the path inside that folder. The download URL is `{base_url}/{repo}/resolve/{revision}/{path}`.

### 3.2 The entries

| id | What it is for | Licence | Licence text file (sha256) | Accept |
|---|---|---|---|---|
| `trellis2` | TRELLIS.2-4B flows and decoders (Generate) | MIT (Microsoft) | `licences/mit-trellis2.txt` (`d9a1b1e30d633d5732ea18e3cba9538d293ebc53e1a9e4e96ab739e0c5c4f1cb`) | yes |
| `dinov3` | image encoder inside TRELLIS.2 (Generate) | DINOv3 License (Meta) | `licences/dinov3.txt` (`25d122eb8f5b880fd23c736fb6ea8018ee45c12237e00b8a86d14c653904999e`) | yes |
| `birefnet` | cuts each drawn view off its background (Generate) | MIT (ZhengPeng) | `licences/mit-birefnet.txt` (`92a7089e0915fc32bc40067560b398f1e6a7a5958abd7d04eda393629a5acefb`) | yes |
| `qwen-image-2512` | draws the sheet from words (Concept), with lightx2v's 8-step Lightning LoRA | Apache-2.0 (Qwen, lightx2v: both model cards say `license: apache-2.0`) | `licences/apache-2.0.txt` (`cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30`) | yes |
| `qwen-image-edit-2511` | draws the sheet from a picture (Concept), with lightx2v's 8-step Lightning LoRA | Apache-2.0 (Qwen, lightx2v) | `licences/apache-2.0.txt` (same) | yes |
| `marigold-iid` | delight: lighting and appearance (opt-in step, D21) | CreativeML Open RAIL++-M, dated November 24, 2022 | `licences/openrail-plus-plus-m.txt` (`e514164be7f2ca2c0fb39e7283b01ab4a06d802837eaf171aa4645cfd7ee1157`) | yes |

**Every model needs an accept.** Reason: D22 says the app shows each licence the make needs and downloads only
after the user accepts; one rule for all is simpler to build, test and explain than a per-licence exception.

- DINOv3: its terms bind anyone who uses the weights and require a copy of the licence (section 4).
- MIT and Apache-2.0: no restriction on use; the accept costs one click and records which text was shown.
- Marigold: paragraph 5 of Open RAIL++-M says "You shall require all of Your users who use the Model ... to comply
  with" the use restrictions in Attachment A (no unlawful use, no harm to minors, no harmful false information,
  no harassment, no fully automated decisions against a person's legal rights, no discrimination, no medical
  advice, no use in justice, policing or immigration decisions). An accept is how Pipeline passes those on.
  **This changes D21's condition**: a dropped model gets `"delight": 1` only when `marigold-iid` is accepted and
  installed. Without that, the first settings say `"delight": 0` and the make goes ahead.

Qwen-Image 2.1 Turbo is research-only and is never in the registry.

### 3.3 Files

**trellis.cpp GGUF set**, all from `ilintar/trellis2-gguf` at revision
`a57397bd3d351599d9729fc144b3f87c3f87d65b` (an ungated third-party conversion; its own README says "license:
other, see the source model"), all into folder `trellis-gguf`, `dest` = `path`. Sizes and sha256 are the
repo's LFS hashes at that revision; the 15 GB already on the Mac were hashed for this spec and every one matches.

| Model | path | size (bytes) | sha256 |
|---|---|---|---|
| `dinov3` | `dinov3.gguf` | 606,773,440 | `b2e84087aebeb06440da4f5970413153f7f27f71ede7bab993e82accd839d936` |
| `birefnet` | `birefnet.gguf` | 882,749,024 | `10c5dd4dcac904cf81c9a16180eb66f167dd52ab55867f54a44567b0b2babbc1` |
| `trellis2` | `ss_flow.gguf` | 2,586,488,480 | `1dfbef1b80ddea422a6189ff9ac29a244c4482cfbaa01870a0c0ea76d3fb9ae6` |
| `trellis2` | `ss_dec.gguf` | 147,379,392 | `2790b5eecb261cc877d9bf175ce2bd6dd48cd65be8c042c5f5bc023dfca01cf7` |
| `trellis2` | `shape_flow_512.gguf` | 2,586,636,032 | `fef397f3600e2fab327a98b3edd3cc8377e9741eef870f3ea3f40235875828fb` |
| `trellis2` | `shape_flow_1024.gguf` | 2,586,636,032 | `7d0e9903bf132a5d78f289eaa2fa4050bcd52c689716406cbf66b76cdfa4656c` |
| `trellis2` | `shape_dec.gguf` | 948,745,344 | `d3230b649031b55728da2d8818f092eab9ad6f1e72fd01f6cbff6bfada5d7d47` |
| `trellis2` | `tex_flow_512.gguf` | 2,586,734,336 | `0e81b8213191369dc023eb270650f0ccded29f39bf0bbb7a1fe5d4bcefc15b79` |
| `trellis2` | `tex_flow_1024.gguf` | 2,586,734,336 | `c0a51917c1e5a9dad4d8a49cdf47553e21fd47716d46e53c5f44fcc7bf7f3af1` |
| `trellis2` | `tex_dec.gguf` | 948,713,888 | `858d1e0079254e1d1f0596d7fa3a747d21bfe80f83d810e735a1e0b9db550322` |

The repo also has a `q4/` set; it is not used (full precision is what was measured).

**Qwen and Marigold**: their file lists are long, so the core builder generates them with
`tools/models/pin.py` (section 3.4) and checks the output in. Pins:

| Model | Repo | Revision | Files | folder / dest |
|---|---|---|---|---|
| `qwen-image-2512` | `Qwen/Qwen-Image-2512` | `25468b98e3276ca6700de15c6628e51b7de54a26` | every file except `*.md`, `.gitattributes`, images | `qwen-image-2512` / same path |
| `qwen-image-2512` | `lightx2v/Qwen-Image-2512-Lightning` | `4609161e308ce82018a42c2a0c9b107e865bb751` | `Qwen-Image-2512-Lightning-8steps-V1.0-bf16.safetensors` | `qwen-image-2512-lora` / same |
| `qwen-image-edit-2511` | `Qwen/Qwen-Image-Edit-2511` | `6f3ccc0b56e431dc6a0c2b2039706d7d26f22cb9` | as above | `qwen-image-edit-2511` / same |
| `qwen-image-edit-2511` | `lightx2v/Qwen-Image-Edit-2511-Lightning` | `107d238d68b8387e32843d0b4a2e24ceb0d3ad86` | `Qwen-Image-Edit-2511-Lightning-8steps-V1.0-bf16.safetensors` | `qwen-image-edit-2511-lora` / same |
| `marigold-iid` | `prs-eth/marigold-iid-lighting-v1-1` | `08c3930bb641abf786ba44ce92547507ebefbc16` | as `stages/bake/delight/get_weights.py` fetches (no `*.bin`, no `*.fp16.*`) | `marigold-iid` / `lighting/<path>` |
| `marigold-iid` | `prs-eth/marigold-iid-appearance-v1-1` | `e7280a0a0fc5a0df0b36050882b3d8b77da22fd9` | same | `marigold-iid` / `appearance/<path>` |

The Qwen base repos are about 107 GB each on disk in the Hugging Face cache. The app downloads them like any other
model (no cost limits); on this Mac they are already in the cache and are adopted (section 5.3).

### 3.4 `tools/models/pin.py` (owner: core)

`python3 tools/models/pin.py REPO REVISION --folder F [--dest-prefix P] [--include GLOB ...] [--exclude GLOB ...]`
prints the `files` list for one entry from the Hugging Face tree API at that revision
(`/api/models/{repo}/tree/{revision}?recursive=1`): `size` and `lfs.oid` (the sha256) for LFS files; for small
non-LFS files it downloads the file and hashes it. Standard library only, no token ever sent. The core builder
runs it once for the four Qwen and two Marigold pins and pastes the output into `stages/models.json`.

### 3.5 Licence texts: `licences/` (owner: docs)

Bundled byte for byte; the core refuses to show or accept a text whose sha256 differs from the registry.

| File | Source | sha256 |
|---|---|---|
| `licences/dinov3.txt` | `LICENSE.md` of `facebook/dinov3-vitl16-pretrain-lvd1689m` at revision `ea8dc2863c51be0a264bab82070e3e8836b02d51` (gated on Hugging Face; copy it from the local pipeline-legacy checkout, `weights/trellis2/hub/models--facebook--dinov3-vitl16-pretrain-lvd1689m/snapshots/ea8dc28.../LICENSE.md`; never request gated access) | `25d122eb8f5b880fd23c736fb6ea8018ee45c12237e00b8a86d14c653904999e` |
| `licences/mit-trellis2.txt` | `https://raw.githubusercontent.com/microsoft/TRELLIS.2/75fbf0183001ed9876c8dbb35de6b68552ee08bd/LICENSE` | `d9a1b1e30d633d5732ea18e3cba9538d293ebc53e1a9e4e96ab739e0c5c4f1cb` |
| `licences/mit-birefnet.txt` | `https://raw.githubusercontent.com/ZhengPeng7/BiRefNet/7982911c8eaf343995f73bf7d73f48a9a0e4fef6/LICENSE` | `92a7089e0915fc32bc40067560b398f1e6a7a5958abd7d04eda393629a5acefb` |
| `licences/apache-2.0.txt` | `https://www.apache.org/licenses/LICENSE-2.0.txt` | `cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30` |
| `licences/openrail-plus-plus-m.txt` | The Marigold model cards link `stabilityai/stable-diffusion-2`'s `LICENSE-MODEL`, which Hugging Face no longer serves without sign-in. Archived copy: `https://web.archive.org/web/20230621205444id_/https://huggingface.co/stabilityai/stable-diffusion-2/raw/main/LICENSE-MODEL` | `e514164be7f2ca2c0fb39e7283b01ab4a06d802837eaf171aa4645cfd7ee1157` |

Not the SDXL text (dated July 26, 2023; a different file): Marigold's cards point at the 2022 one.

## 4. The DINOv3 License, summarised

Read in full from the bundled text (last updated August 19, 2025). Plain summary for NOTICE and for the licence
step's one-line lead; the full text is what the user accepts.

- **Grant:** non-exclusive, worldwide, non-transferable, royalty-free right to use, copy, distribute, modify and
  make derivative works of the "DINO Materials" (weights, code, docs). **No ban on commercial use, no user cap,
  no claim on outputs.**
- **Acceptance:** clicking "I Accept" **or using or distributing** any part binds you. Pipeline's accept step is
  that click.
- **Passing it on (1.b.i):** anyone who distributes the materials or derivatives "may only do so under the terms
  of this Agreement and shall provide a copy of this Agreement". The GGUF is a derivative. So the text ships in
  `licences/dinov3.txt` and the core writes a copy as `LICENSE-dinov3.txt` beside the installed `dinov3.gguf`.
- **Research papers (1.b.ii):** published research using it must acknowledge DINO Materials.
- **Laws and trade controls (1.b.iii, v):** you must not be a target of sanctions; no use under ITAR or for
  military or warfare purposes, nuclear industries or applications, espionage, or guns or illegal weapons.
- **No reverse engineering (1.b.iv):** use must not involve or encourage reverse engineering, decompiling or
  discovering the underlying components.
- **No warranty, no liability** (3, 4), including for outputs.
- **Ownership (5.a):** you own derivatives and modifications you make. **(5.b):** suing Meta claiming the
  materials or outputs infringe your rights ends your licence; you indemnify Meta against third-party claims
  from your use or distribution.
- **Termination (6):** Meta may end it on breach; you must then delete the materials.
- **Law (7):** California law and courts.
- **Changes (8):** Meta may change the terms; continued use means agreeing. Pipeline pins the text by sha256, so a
  new text means a registry update and a fresh accept.
- **Risk to note in NOTICE:** the GGUF comes from a third-party conversion (ilintar), pinned by sha256; Pipeline
  trusts that conversion. Converting Meta's own gated weights instead would need gated access, which agents
  never request.

## 5. Accept records, installs, downloads (owner: core)

### 5.1 Files beside the app settings

All derived from `Service::settings_path()`'s folder, so a test or proof that starts the service with a scratch
settings file gets scratch records. Nothing here lives inside `settings.json`, so `save_settings` can never write
or wipe an accept.

| File | Written by | Shape |
|---|---|---|
| `licences-accepted.json` | only `accept_licences` | `{"accepted": [{"model": "dinov3", "licence_sha256": "25d1...", "accepted_at": "2026-12-13T22:04:11Z"}]}` |
| `models-installed.json` | only the installer | `{"<model id>": {"files": {"<folder>/<dest>": {"path": "<absolute file>", "size": 606773440, "mtime": 1797192166, "sha256": "b2e8...", "verified_at": "<iso>"}}}}` |
| `models/` | the installer | default models folder: `models/<folder>/<dest>` |

- A record is **valid** when its `licence_sha256` equals the registry's `licence.sha256` **and** the bundled text
  file hashes to that value. A changed registry hash brings the
  agreements screen back with that model only (9.2).
- An install is **ready** when every file has an entry whose `size` and `mtime` still match the file on disk.
  A mismatch re-hashes that file (state `checking`) before anything uses it; a wrong hash drops the entry.
- `accept_licences` takes the exact ids and hashes the screen listed, all or nothing: nothing is written when the list is
  empty or names a model twice, an id is not in the registry, a hash is not the registry's current one, or a bundled text
  does not hash to it.
- New app settings fields (`settings.rs`): `models_dir` (default: `<settings folder>/models`), `model_search`
  (list of folders to look in for existing files; empty by default), `trellis_cli` (the binary), `concept_py`
  (Python with `requirements-concept.txt`), `model_lock` (optional lock file path, see 7.6). The old
  `marigold_models` field stays readable and is treated as one more `model_search` folder; it is never passed to
  `make-asset`.
- Defaults so a fresh checkout works: `trellis_cli` = `<checkout>/target/trellis-cpp/build/trellis-cli`,
  `concept_py` = `<checkout>/target/concept-venv/bin/python` (the outputs of `bin/build-trellis` and
  `bin/setup-concept`), as `sculta` defaults to `target/release/sculta`.

### 5.2 The gate: the core refuses, not the UI

`Service` computes **needed models** from the merged settings of the version about to run:

| Merged settings | Needed |
|---|---|
| `generator` is `"trellis2"` | `trellis2`, `dinov3`, `birefnet` |
| ... and `concept` is 1 and `reference` is set | + `qwen-image-edit-2511` |
| ... and `concept` is 1 and `reference` is null | + `qwen-image-2512` |
| `delight` is anything but null or the number 0 | + `marigold-iid` |

`delight` must be null or a JSON number from 0 to 1. The core and `make-asset` both refuse anything else (`"1"`, `true`),
so neither can read as on what the other reads as off. A model's folder is put in `make-asset`'s environment only when
that model is accepted and ready.

Each needed model must have a valid accept record **and** a ready install. Otherwise:

- `start_make_from_file` answers `{ok: false, message, needs: [...]}` **before** it creates any asset folder.
- `make_version` returns `Err("Accept the model licences first: DINOv3, BiRefNet")` before it creates
  the version folder (a refused make leaves nothing behind, as today).
- `run` and `plan` (stage runs) refuse the same way when their step range includes `concept`, `generate` or
  (with delight on) `delight`.
- `install_models` refuses any id without a valid accept record: no download, no hashing, no adopting.
- `accept_licences` is a Tauri command. The dev bridge serves it **only** when started with `--allow-accept`, and
  refuses to start with `--allow-accept` when `--settings` resolves to the real app settings file
  (`~/Library/Application Support/dev.pipeline.app/settings.json`, the home folder taken from the account, not from
  `HOME`) or any path with a `dev.pipeline.app` folder in it. Tests and proofs use a scratch settings
  folder and may accept there; nothing ever writes the real `licences-accepted.json` except Stephen's own click.
- **`bin/make-asset` by hand** has no gate and discovers nothing: it uses only the paths in its environment
  (section 7.2) and fails plainly when one is missing. It never downloads.

### 5.3 Install: adopt what is on disk, else download

Accepting starts no download. `accept_licences` queues a **check only** (steps 1 and 2 below) of the accepted models whose
files are all on this Mac already by size; a file that does not match ends in state `failed` ("... did not match (sha256).
Try again downloads them (607 MB)"), and the download waits for the person's own press in Settings.

`install_models(ids)` queues each accepted model; **one install runs at a time**. For each file:

1. Look for it, in order: `models_dir/<folder>/<dest>`; for each `model_search` folder S: `S/<dest>` and
   `S/<folder>/<dest>`; the Hugging Face cache (`$HF_HOME/hub` or `~/.cache/huggingface/hub`):
   `models--<org>--<name>/snapshots/<revision>/<path>`.
2. A candidate with the right size is hashed (progress events, state `checking`). A match is adopted where it is:
   no copy. A mismatch is ignored.
3. Not found: download (5.4) into `models_dir/<folder>/<dest>`.
4. After all files: every file of one `folder` must share one root (`path` minus `dest`). If they do not (some
   adopted, some downloaded, or from two places), the core hard-links the strays into `models_dir/<folder>/`
   (copy when hard-linking fails across volumes) and records the new paths.
5. For `dinov3`, write `LICENSE-dinov3.txt` beside `dinov3.gguf`'s root (a copy of the bundled text).

On this Mac the 15 GB GGUF set is adopted from the trellis.cpp checkout's `models/` folder, Qwen from the Hugging
Face cache (found by default), Marigold from the existing Marigold folder (the old `marigold_models` setting,
found by default). **`model_search` starts empty**, so the GGUF set is found only after its folder is added to
`model_search` in the app settings; without that line the app downloads the 15 GB again.

### 5.4 Download

- Rust crates: `ureq` 3 (MIT OR Apache-2.0, rustls TLS) for HTTPS, `sha2` (MIT OR Apache-2.0) for hashing. Both
  GPL-compatible; the core builder adds them to `app/Cargo.toml` and lists them in NOTICE through the docs builder.
- Writes `<dest>.part`. Resume: send `Range: bytes=<part length>-`; a `206` appends, a `200` starts over. The hash
  runs over the whole file as it is written (re-reading the existing part first on resume).
- At the end the hash must equal the registry's. Mismatch: delete the part, state `failed`, message "BiRefNet:
  the downloaded file did not match (sha256); try again". Match: rename the part into place, record it.
- Redirects followed (Hugging Face sends file bytes from its CDN). **No `Authorization` header, ever.** No token
  is read from the environment or the HF cache.
- Cancel (`cancel_install(id)`) stops between chunks, keeps the `.part` for a later resume, state `cancelled`.
- `PIPELINE_HF_BASE` (environment) overrides `base_url` for tests only (a local server). Hashes still apply.

### 5.5 Events and commands

New sink channel **`model-event`** (Rust `Sink::model(&self, ev: ModelEvent)`, default no-op; Tauri emits it,
the bridge queues it like the others):

```json
{"model": "birefnet", "state": "downloading", "file": "birefnet.gguf",
 "done_bytes": 104857600, "total_bytes": 882749024, "message": null}
```

`state` is one of `missing`, `checking`, `downloading`, `ready`, `failed`, `cancelled`. Sent at most every
250 ms per model plus on every state change.

Commands (same names over Tauri and the dev bridge `POST /api/<name>`):

| Command | Arguments | Answer |
|---|---|---|
| `list_models` | none | `ModelView[]` |
| `read_licence` | `{id}` | `{id, name, url, text, sha256}`; error if the bundled file's hash is wrong |
| `licences_due` | none | `{models: [{id, name, for, licence: {name, url, sha256}}], again}`: what is not validly accepted (none: the app opens); `again` when something was accepted before. An error when the registry, the records or one of those texts does not read |
| `accept_licences` | `{licences: [{id, sha256}]}` | `AcceptRecord[]` (Tauri; bridge only with `--allow-accept`) |
| `open_licence_page` | `{id}` | `null`; opens that licence's source page in the person's browser (Tauri only: the window opens no second window, so a plain outside link does nothing in it) |
| `install_models` | `{ids: string[]}` | `null`; progress comes as `model-event` |
| `cancel_install` | `{id}` | `null` |
| `start_make_from_file` | `{path, set, size, pick}` (unchanged name; `path` is a file path or typed words) | `MakeFromFile` with new `needs` |
| `make_version` | as today plus `by`, `changes`, `size` (section 9.4) and `instead` (D30) | `{n, asset, waits}`: the version number, or its place in the line |

```ts
type ModelState = "missing" | "checking" | "downloading" | "ready" | "failed" | "cancelled";
type AcceptRecord = { model: string; licence_sha256: string; accepted_at: string };
type ModelView = {
  id: string; name: string; for: string; steps: string[];
  licence: { name: string; url: string; text: string; sha256: string };
  size_bytes: number;
  accepted: AcceptRecord | null;   // the record, even if stale
  accept_valid: boolean;           // record matches the current text
  state: ModelState;
  done_bytes: number;              // during checking or downloading
  message: string | null;          // a failure in one line
  found_at: string | null;         // root folder of the adopted or installed files; before it is ready, where every
                                   // file already is at the right size (sizes only, nothing read before the accept)
};
type MakeFromFile = { ok: boolean; message: string | null; asset: string | null; n: number | null; needs: string[] };
```

## 6. trellis.cpp install: `bin/build-trellis` (owner: generate-stage)

Like `bin/build-sculta`: `bin/build-trellis [DIR]` clones `https://github.com/pwilkin/trellis.cpp` into
`DIR` (default `target/trellis-cpp`), checks out `7c600c64b547fddb989c66df0b1cb045add788ed` with submodules,
configures with Ninja, `-DCMAKE_BUILD_TYPE=Release -DTRELLIS_WEBP=OFF -DTRELLIS_RETOPO_MATCHING=OFF
-DTRELLIS_RETOPO_COLLISION=OFF`, builds `trellis-cli`, and prints its path. It never downloads weights. The app
setting `trellis_cli` holds the path; the core passes it as `TRELLIS_CLI`. trellis.cpp is MIT; it is built, not
vendored, and named in NOTICE (with ggml, MIT).

Before building it applies our patches to that commit, `tools/trellis-cpp/patches/*.patch`. A patch that is already in
is left alone, so the script can be run again on a folder built before; one that does not fit stops the build with a
message. When the pinned commit changes, our own patches are taken out first; a change of someone else's in the way also
stops it with a message. Never run it on a folder a make is using.

The Generate step knows the tool by its sha256. trellis.cpp writes the time of the build into the program, so every build
used to be a new tool, and the next make of an asset cut its views again. The script gives it the pinned commit's time
instead: built again from the same source in the same folder it is the same file, to the byte (tried 2026-12-16, also
from an emptied build folder). A new patch, commit or compiler is still a new tool: the views are cut once more, and what a
cut usually takes is counted from the start.

- `fast-deform-conv.patch`: the BiRefNet cut. trellis.cpp has no Metal version of one BiRefNet step (the deformable
  convolution), so on the Mac it runs on the processor, in a loop that takes the same picture sample again for each of
  256 output channels. The patch takes each sample once and adds up many pixels at a time, every sum in the same order as
  before, so the cut is the same to the last bit. An earlier form of it, a matrix product in Apple's Accelerate, differed by
  float rounding: at most one level out of 255, one pixel of the pig's cleaned views between solid and clear. From the
  same seed that pig came out without its tail, while a second build from the old cut gave the first pig's mesh again,
  byte for byte. So a faster step before the 3D build must give the same bits, not nearly the same.
  Measured 2026-12-16 on the M5 Max with other work running: the cut of the pig's four drawn views took 1,392 s with the
  old program and 32 s with the patched one, peak memory 5.8 GB, the four files identical.
  `tests/test_trellis_patch.py` checks small sizes against the pinned commit's own code; `DEFORM_CHECK=real` runs
  BiRefNet's own sizes instead (minutes, because of the old code).

## 7. The steps in `bin/make-asset` (owner: generate-stage)

### 7.1 Step list

`STEPS = concept, generate, source, unspill, delight, match, parts, reduce, unwrap, bake, inspect, master, sbox, unreal,
roblox, verify` (16). The core's `flow.rs` `STEPS` mirrors this list (owner: core). `concept` and `generate`
run only when `generator` is set; `source` always runs.

`make-asset` stops checking that `shape` and `paint` exist up front when `generator` is set: Generate makes them.
With `generator` set, the `shape` and `paint` settings are ignored and both become `OUT/generate/source.glb`.

### 7.2 Environment (machine settings, from the core)

| Variable | Meaning | Source in the core |
|---|---|---|
| `TRELLIS_CLI` | the `trellis-cli` binary | setting `trellis_cli` |
| `TRELLIS_MODELS` | root folder of `trellis-gguf` | install record |
| `CONCEPT_PY` | Python with `requirements-concept.txt` | setting `concept_py` |
| `QWEN_IMAGE`, `QWEN_IMAGE_LORA` | root of `qwen-image-2512`, path of its LoRA file | install record |
| `QWEN_EDIT`, `QWEN_EDIT_LORA` | root of `qwen-image-edit-2511`, path of its LoRA file | install record |
| `PIPELINE_Q8` | folder for 8-bit copies Concept saves (`models_dir/derived`) | setting `models_dir` |
| `MARIGOLD_MODELS` | root of `marigold-iid` (now from the install record; replaces the setting) | install record |
| `PIPELINE_MODEL_LOCK` | optional: wrap every model process (the Concept drawer, the BiRefNet cut, the trellis build, delight) in `/usr/bin/lockf -k $PIPELINE_MODEL_LOCK` | setting `model_lock` |

### 7.3 New settings in `stages/flow.json`

Defaults keep every existing asset's behaviour (the hen still reproduced byte for byte, until unwrap began to follow the paint's lines, section 13). `flow.json`'s `source`
default stays `null`; `metallic` stays `"source"`.

| Key | Default | Note (goes in `_<key>_note`) |
|---|---|---|
| `generator` | `null` | `"trellis2"`: make the dense source from `prompt`/`reference`; null: use `shape` and `paint` |
| `concept` | `1` | 1: draw the four-view sheet first (the photo is only a reference). 0: escape hatch, one picture straight to Generate |
| `prompt` | `null` | the words the drawing is made from |
| `reference` | `null` | the picture, relative to the asset folder; a reference, never a view |
| `seed` | `null` | 1 to 2147483647; required when `generator` is set (the core writes one at creation). A new seed makes a new drawing, and so a new 3D shape from it |
| `shape_seed` | `null` | the 3D build's own random start, 1 to 2147483647 when set. null: the build takes `seed` (every asset made before this setting). Set alone, the drawing is kept and only the 3D shape is built again; Try again does that after a missing end or a big hole (7.6). Changing `seed` still draws again, whatever this is. With `concept` 0 it is not read: there is no drawing to keep, and `seed` alone starts the build |
| `views` | `["front", "right", "back", "left"]` | which panels of the sheet feed Generate |
| `sheet_background` | `"#C8C8C8"` | light neutral grey; `"#8C8C8C"` (mid grey) for light subjects; never a colour, never dark |
| `sheet_size` | `1152` | sheet width and height in pixels, a 2 x 2 grid |
| `concept_redraws` | `1` | new sheets to try after a hard flaw |
| `gen_faces` | `190000` | trellis.cpp's face target; sculta imports at most 200,000 |
| `gen_res` | `1024` | trellis.cpp `--res`; 1024 is the measured cascade |
| `ground` | `false` | true: move the source so its lowest point is at y = 0 |
| `flat_ratio` | `0.02` | flag a source whose thinnest side is under this share of its longest (null: off). The card measured 0.004, good hens 0.37 to 0.49; 0.02 leaves room for a sword or a door |
| `sheet_share` | `0.03` | how much of the surface one thin upright slab must hold before it is looked at as a sheet through the middle (null: off). Not a fault by itself; section 7.6 has the rest of the test |
| `hole_share` | `0.1` | generated sources only: how much of its skin a ball from outside may reach from inside the hollow body before that is a big hole (1: holes not checked; null: off, and the check for a missing end with it). Bad ones measured 0.19 and 0.54, the highest good one 0.01 |
| `kind` | `null` | what kind of thing the asset is: `animal`, `character`, `vehicle`, `building`, `plant` or `prop` (7.11, D34). null: guessed, by the note agent with the height (`height.json` `kind`), else the setting `animal` 1, else from the words, else `prop` |
| `faces` | `null` | the triangle budget. null: the kind's own (7.11): 1,107 for a prop, an animal or a character (the old default), 2,000 for a vehicle or a building, 3,000 for a plant. A number wins over the kind |
| `missing_share` | `0.005` | generated sources with drawn views: how much of the drawn outline a part both opposite drawn views have, and the model lacks with nothing of it near, may be before the source FAILs, underneath and with at least half of the part gone (null: off); elsewhere, or a part only shorter than drawn, a warn. The truck without its rear wheels 0.0137, one hen leg cut 0.0091, good ones underneath at most 0.0002 (7.6) |

### 7.4 Step `concept`

```
$CONCEPT_PY stages/concept/run.py --out OUT/concept --key KEY --seed N --size 1152 --background '#C8C8C8'
    --redraws 1 [--prompt TEXT] [--reference PATH] [--brief-file SET/set.json]
```

`--prompt` is left out when `prompt` is null. With a picture and no prompt the words are "the subject of the
picture" (legacy's fallback). With neither, the step fails ("nothing to draw from").

Run only when `generator` is set and `concept` is 1. Writes `OUT/concept/` (section 8). Flaws do not stop the
make (D17): they print as `warn` check lines. It exits non-zero only on an error (no model, a crash) or when
the front view is unusable.

### 7.5 Step `generate`

```
$PY stages/generate/run.py --out OUT/generate --key KEY --seed N --faces 190000 --res 1024
    (--concept OUT/concept/concept.json --views front,right,back,left | --picture PATH)
```

`--seed` is `shape_seed` when that is set and `concept` is 1, else `seed`. The concept step always takes `seed`.

Inside, in order:

1. **Cut**: one `trellis-cli` call, BiRefNet only:
   `$TRELLIS_CLI --models $TRELLIS_MODELS --bg-only --bg-removal birefnet --view <v1> --view <v2> ... -o OUT/generate/cut/cut.glb`
   (trellis.cpp writes `cut_cutout.png`, `cut_cutout_v1.png`, ... beside `-o`). BiRefNet is the only background
   remover (D22): not RMBG-2.0, not Apple Vision. A picture that already has real alpha (more than 1% of pixels
   below 255) skips the cut. If BiRefNet cannot run on this Mac at all, the generate-stage builder stops and
   reports it; there is no silent fallback.
2. **Clean** (`stages/generate/clean.py`), each cut view:
   - hard alpha: alpha >= 128 becomes 255, else 0; RGB set to 0 where alpha is 0;
   - edge decontamination: every opaque pixel within 3 px of a transparent one takes the colour of the nearest
     opaque pixel at least 4 px inside (distance transform with indices);
   - key lean: port `pipeline-legacy:scripts/key_spill.py` and apply it against the ground colour (the sheet's
     background, or the picture's border median for the escape hatch). It does nothing on a grey ground, also one with a trace of a tint (D75)
     and removes magenta lean on a keyed photo (the comb speck);
   - check: no opaque pixel within 3 px of the edge is within Lab distance 12 of the ground colour unless the
     same colour covers at least 5% of the inside; otherwise `warn [clean] fringe colour left on <view>`.
   Writes `OUT/generate/in/<view>.png` (RGBA).
3. **Build**: under `PIPELINE_MODEL_LOCK` when set, measured with `/usr/bin/time -l`:
   ```
   $TRELLIS_CLI --models $TRELLIS_MODELS --seed N --res 1024 --faces 190000 --webp off --bg-removal threshold
       --view in/front.png:0 --view in/left.png:90 --view in/back.png:180 --view in/right.png:270
       -o OUT/generate/source.glb
   ```
   `--bg-removal threshold` keeps each view's own alpha (trellis.cpp uses a pre-matted image as it is), so BiRefNet
   never loads in this call. **View to azimuth** (it held on the proof's Version 1; section 2 has Version 3), from
   trellis.cpp's formula `d = (cos el sin az, sin el,
   cos el cos az)` with glTF axes (X right, Y up, Z toward the front camera): az 90 puts the camera at +X, which is
   the object's **left** side. So the sheet's `right` panel (camera on the subject's own right, its front toward
   the **right** edge of the picture) is **az 270**, and `left` is **az 90**. The escape hatch passes one
   `--view in/front.png:0`.
4. Writes `OUT/generate/generate.json`:
   `{"version": 1, "key", "generator": "trellis2", "seed", "faces", "res", "views": [{"id", "file", "azimuth"}],
   "command": [...], "seconds", "waited_seconds", "peak_bytes", "triangles", "trellis_cli_sha256", "models": {"<dest>": "<sha256>"}}`
   and `OUT/generate/trellis.log`. `seconds` is trellis-cli's own run (`/usr/bin/time`, which starts once the model lock
   is held) and `waited_seconds` the wait for that lock; the cut's record has both too, and `total_seconds` is everything.
   In records from before 2026-12-15 `seconds` holds both: the cart's says 4,049 s for a build of 2,980 s.
   `part_seconds` is `{part: seconds}`, how long each part of the step took (the parts of 7.8).

Progress: `stages/generate/trellis_progress.py` reads the tool's own lines and says which drawing is being cut, which
step of which pass the build is on, and which piece of the finishing runs (7.8).

### 7.6 Step `source` (every source, generated or dropped, before any paint step)

```
$PY stages/generate/source.py --shape SHAPE --paint PAINT --out OUT/source --report OUT/maps/source.json
    --max-faces 200000 --flat-ratio 0.02 --sheet-share 0.03 --hole-share 0.1 --kind prop --missing-share 0.005
    [--generated] [--ground] [--views OUT/generate/generate.json --front=+z]
```

Check lines (the run counts them, the app shows them):

- `ok/FAIL [source] faces: 183,510 (sculta imports at most 200,000)`; a dropped model over the limit fails with
  "reduce it to 200,000 faces first".
- `ok/FAIL [source] not flat: thinnest side 0.49 of the longest (limit 0.02; setting flat_ratio, null turns it
  off)` (principal axes of the vertices). A generated source with a drawn front and a drawn side is also held to the
  drawing: a mesh whose thinnest level width over its height is under a quarter of the drawn one is a `flat card` too.
  The hen built from its front view alone came out as a card 0.022 thick, over the 0.02 limit; the drawing has 0.43.
  That holds only under 0.05 of the longest side. Thicker and it is a `warn` (`thinner than drawn`): a good five-bar gate,
  0.094 thick, was failed because both its side views were drawn three-quarter on (0.88 of the height wide).
- `ok/warn/FAIL [source] no sheet through the middle` / `a sheet through the middle: 23.1% of the surface lies in one
  upright slab; it runs through the body and sticks out past the rest of the model by 73% of its outline, where none of
  the drawn views has anything` (setting sheet_share, null turns it off). `stages/generate/sheet.py`:
  1. A place to look: faces whose normal is within 18 degrees of an upright slab's normal (world X and Z, and any
     principal axis that lies near level) are binned by centroid into 200 slabs across the extent, **ignoring the outer
     5% at both ends**. Slabs holding `sheet_share` of the surface or more, joined when within 10 of each other. None:
     `ok`. Having one is no fault; a chair, a table and a house all do.
  2. Looking along that normal: **through** at least 0.2 and **out** at least 0.1 (section 2). Both, or it is `ok`: a
     chair's back has body on one side only, a box's face has the rest of the box behind it, a flag has nothing on either side.
  3. The drawn views settle it, because a real part can measure the same (a saw blade in its table). What sticks out is
     laid over every drawn outline, both ways round, holes filled; the most forgiving fit counts. Still at least 0.1
     outside them all: `FAIL`. Inside one: `ok`. No drawn views (concept off, a dropped model): `warn`.
     A flat part that only sticks out where nothing is drawn, without running through the body, is a `warn`, unless step 4 fails it.
  4. A sheet much larger than the body has little of itself inside it, so **through** misses it (0.08 and 0.00 for one put
     through a dense chair and a tree, sticking out by 422% and 1306%). So it is a `FAIL` too when it sticks out by the body's whole outline or more,
     at least 0.1 of that is outside every drawn outline, and the drawn views that look at its face match the body without it by 0.6 or more and by 0.2 more than with it
     (chair 0.97 against 0.39, tree 0.93 against 0.15). It takes drawn views from two neighbouring sides, as a sail drawn only edge-on looks left out.
     A real board or sail drawn at half its size still only warns; drawn at 40% or less it can FAIL.
  - **Not judged:** a level sheet (a lantern's plates and a lid measure the same, and no drawn view looks down on them;
    the fault has not been seen lying level) and a sheet wholly inside the body (never seen, and any thin box part
    measures the same). The limits come from one bad output and block shapes.
- The flat and sheet checks are `FAIL` only for a generated source (`--generated`, set when `generator` is set);
  for a dropped model they print `warn` (the user chose that model). The face limit is always `FAIL`. A FAIL stops the make here: nothing is reduced or baked from a broken
  source.
- **A missing end, generated sources** (`stages/generate/holes.py`): `ok [source] no end missing: 1.00 m long, a whole model
  fills 1 m` or `FAIL [source] an end is missing: 0.82 m long where most models fill 1 m, and it stops 0.18 m short of its place at one end and 0.00 m at the other. Make it again: ...` (setting
  hole_share, null turns it off). trellis.cpp builds in a centred 1 m box and nearly always fills it: the longest side of 58 of 63 sources, along the
  world's axes and before any turn, was 0.993 to 1.004. The others: a dog with no back end (0.817), a pig with no tail (0.913), a whole hen
  with loose specks around it (0.975), and two that are whole but were built small, a stone golem (0.936) and a street lamp (0.911). Nothing in
  trellis.cpp scales a model to the box, so short alone is not enough (decisions.md D73). Under 0.95 m, along the longest side (or another side that comes as near a wall and whose two ends differ more), an end is
  missing when one end is at the box's wall (within 0.005 m) or the two stop more than 0.065 m apart from it: what is left of a broken model
  still stands in its place (dog 0.184 m short at one end, pig 0.089, both at the wall at the other), and a small whole one stands in the middle (golem 0.033 and
  0.031, lamp 0.067 and 0.022). A small whole one reads `ok [source] no end cut off that can be seen: ...`, under 0.90 m a `warn`. Boxes of 61
  sources cut at either end: of 122, the check catches 92 with 6% gone (96 by length alone), 94 with 8%, 95 with 15% (96); the rest are models with another side of 1 m. Over 1.05 is not a mesh as built: a `note`, and neither check runs.
- **A big hole, generated sources** (`holes.py`, the same setting). The dense mesh is a thin double-walled shell, closed as a
  mesh, so counting open edges finds nothing. A ball is rolled over the model from outside; where it touches a piece of skin on
  both faces, it got into the hollow. Skin counts only when its opposite face is under 0.0065 m behind it (trellis.cpp's skin is
  0.0039) and one side is shut in (75% of 64 directions from there meet the mesh): without those two a sword, a sign and a
  table top read as holes. The measure is the share of the surface reached so, against `hole_share`.

  | Source | Longest side | Ball 0.056 m wide | Ball 0.10 m wide | Answer |
  |---|---|---|---|---|
  | dog, no back end | 0.817 | 0.250 | 0.188 | FAIL, both checks |
  | dog, a big hole in the back | 1.003 | 0.664 | 0.535 | FAIL |
  | pig, a torn cheek | 1.003 | 0.765 | 0.000 | warn |
  | pig, no tail | 0.913 | 0.000 | 0.000 | FAIL, length |
  | cart of open barrels, good | 1.002 | 0.013 | 0.011 | ok, its open parts not judged |
  | gate, good | 1.004 | 0.000 | 0.000 | ok, its boards not judged |
  | good hen, horse, pig, two dogs | 1.002 to 1.003 | at most 0.005 | 0.000 | ok |

  - Over the limit with the large ball: `FAIL [source] a big hole into the hollow body`. Only with the small one: `warn [source] a
    hole into the hollow body ... Look all round it before you use it`. It is only a warn because it is close to the good
    ones: a good hen's pocket under the tail lets in a ball 0.048 m wide, and the torn cheek stops one 0.062 m wide.
  - Under a quarter of the surface is that thin skin: `note [source] holes not checked`. Solid-walled meshes, and the ones built at a
    coarser `--res`, are like that (at most 0.087; the sources at 1024 measured 0.51 and up).
  - Nothing found: `ok [source] no way into a closed hollow body: ...`. It says no more than that.
  - **Not judged: parts open by design, and parts with no hollow as wide as the ball** (the wall of a cart's barrel, the boards of
    a gate). Holes 0.08 to 0.30 m wide cut through the good cart and the good gate, 40 in each: none stopped, none warned.
  - **Not caught in a closed body:**
    - a hole narrower than about 0.056 m, however long: of 20 tears 0.05 m wide and up to 0.5 m long in the good animals, none
      stopped and 4 warned;
    - some wider ones: from 0.16 m on, only at the front or back end of an animal. Cut into five good animals at 8 places each, by the width of the ball
      cut away (the opening is often smaller): 0.30 m, 40 of 40 stopped (2 by length only); 0.20 m, 37; 0.16 m, 35; 0.12 m, 25;
      0.08 m, none stopped, 34 of 40 warned;
    - both ends lost evenly, or an end lost from a model that was built small and stood clear of the wall: at most a `warn`;
    - an end lost without shortening the longest side. That includes every leg of a four-legged animal: with the lowest 15% of
      the height gone, two dogs, a horse and a pig all read ok; with 30% gone two of the four warned and none stopped;
    - an end lost but hidden by loose specks, which set the box; anything extra, such as a second snout.
  - **The share is of the whole model**, so other parts beside a broken body bring it down: the dog with no back end next to a whole
    dog, scaled to 1 m, read 0.087 to 0.096 and only warned.
  - **Wrongly failed:** a real thin open thing: bucket, mug, vase, lampshade, boot, pipe, skirt, open crate, a house or car with
    openings. A made-up half bowl with one solid wall of 0.0039 m reads 0.91, at 0.006 m 0.89, at 0.008 m 0; a shelf with 4 mm boards
    0.18. With the generator's skin on both faces of the wall (our guess at how it would build one) they fail up to a thicker
    wall, about 0.016 m in all: a bucket fails at 0.014 and passes at 0.016, a car fails at 0.016 and passes at 0.017.
    Nothing in the mesh tells them from the fault, so the line says a thing meant to be open may be right:
    `hole_share` 1 lets it through, and still looks for a missing end. A note in the app can set 1; it cannot set a number to null. No generated bucket or bowl was there to test.
  - Only three sources with holes were known, and every limit was set after seeing them. The skin's thickness was measured only
    at `gen_res` 1024: measure it again if that changes. With both checks the whole step took 3.7 to 7.6 s a model
    on 13 sources, three at once (8.1 to 29.8 s on a second run, the Mac busy); the hole check alone needs 0.5 to 1.3 GB.
- **By kind** (7.11): a `building` stands on the ground, open underneath, so the ball is kept above the lowest 0.05 m
  (`ok/warn/FAIL [source] ... a big hole into the hollow body above the lowest 0.05 m (open underneath is right for a
  building)`); a hole in its walls or roof above that still counts. The town house, which failed with 0.357 for the large
  ball, measured 0.001 so; its 0.056 m ball still reaches 0.42 of the skin through openings above the ground (its porch,
  not found exactly), a warn. A `plant`'s big hole is a `warn`, never a FAIL: a canopy is all gaps (the town oak read 0.009,
  so nothing was measured to fail).
- A dropped model gets neither check nor a line about them: it has no known size, and how thick its walls are is its maker's choice.
- **A part missing, generated sources with drawn views** (`stages/generate/missing.py`, setting `missing_share`). The
  fault: a pickup truck lost both rear wheels in the 3D step and every other check passed it. The model's outline from each
  quarter turn is laid under the drawn cut-out of that view, placed by the outlines' bulk so thin legs drawn in another
  stride do not pull it. First by height: as tall as the model (scaled and stretched a little), its lowest point on the
  model's. In the views of the model's longest side also by width: as long as the model, its lowest point free to hang
  below the model's. The width lay is taken when its bulk overlaps clearly better (by 0.12): that is a model shorter
  than drawn, whose legs or wheels were lost evenly, which a lay by height would hide by shrinking the drawing onto the
  stumps (the generator nearly always makes the longest side 1 m, whatever is lost underneath). Then from each side of the picture
  (bottom, top, left, right), line by line, how far the drawing reaches and how far the model reaches on any line within
  0.3 of the height: a leg moved along the body still reaches the ground near where the drawn one does, a lost wheel
  leaves nothing near. Every stretch where the drawing reaches further by more than 0.025 of the height, as area over the
  drawn outline, is compared with the stretches of the opposite view seen mirrored (front with back, left with right) at
  about the same place along the bottom or top (either height at the ends), and the smaller of a matched two is the
  measure. Underneath, a stretch counts as a part missing only when the model lacks at least half of the drawn part's
  length (from the drawn bulk down) in both views; less is a part shorter than drawn.
  - **FAIL:** underneath (wheels, legs, feet), at least half gone, over `missing_share` (0.005).
  - **warn:** on top, at the ends and sides, and a part underneath only shorter than drawn, over `missing_share`: a part
    built otherwise there (a hen's tail plume lower than drawn, a bench's legs at one end 0.05 m short) reads like a lost
    one. Also a warn: no pair of opposite views fits the model's outline at 0.6 or more (shared over joined): a model
    that lost a big part (a horse with every leg gone, a bench with no backrest) or one built quite otherwise.
  - **note:** a pair of views not compared, and why: one of them not drawn (the bench's left view), or it fits the model
    under 0.6 (the gate's sides, drawn at an angle).
  `FAIL [source] a part is missing: underneath, at the back. Both drawn side views have it (1.4% of their outline, limit
  0.5%) and the model lacks at least half of it, with nothing near. Make it again: ...`, else `ok [source] nothing missing
  underneath that the drawn views have: at most 0.0% of their outline ...`; `warn [source] a part may be missing:
  underneath, on its right, shorter than drawn. ... look all round it before you use it`; `warn [source] missing parts not
  checked: no two opposite drawn views fit the model's outline well enough ...`; `note [source] missing parts: the side
  views were not compared: no left view drawn`. It runs after the hole check and takes 2 to 30 s a model.
  - **Measured 2026-12-18** (the labelled sources, PIPELINE_ASSETS), underneath / elsewhere. Must catch: the truck 0.0137 /
    0 (underneath, at the back: FAIL). Dog Version 1: 0 / 0.0228 (at the back: a warn; the length check fails it, 0.82 m).
    The tail-less pig: 0 / 0.0002, not seen (its tail is a small curl); the length check fails it (0.91 m). Must pass: hen
    Version 10 0 / 0.0036, gate take 3 0 / 0, cart take 4 0 / 0, horse Version 1 0 / 0.0007, pig Version 1 0 / 0, dog
    Version 2 0 / 0, the town trash can 0 / 0, bench 0 / 0.0005, oak 0 / 0, house 0.0002 / 0.0018, street lamp Version 2
    0 / 0, truck Version 2 0 / 0; the second town make's oak 0 / 0.0009 and bench 0 / 0.013 (its legs at one end stand
    0.05 m short: "underneath, on its right, shorter than drawn", a warn); the eleven "fresh" sources at most 0 / 0.0005;
    the two other dog seeds 0 / 0.0004 and 0 / 0.0042. Hen Versions 1 and 2 (one mesh, never labelled) 0 / 0.0373, their
    tail plume lower than drawn: a warn.
  - **Parts cut from good sources** (triangles removed, to stand for parts lost evenly, which no real make has shown yet),
    all FAIL underneath: the horse's legs below their knees 0.0698, the hen's legs 0.0935, the cart's lower wheel halves
    0.1421, the dog's legs 0.0496, the pig's lower legs 0.0099, one hen leg 0.0091, the horse's rear legs 0.0586, the
    pig's rear legs 0.0206, the dog's rear legs 0.0557, the bench's legs at one end 0.0526. Before the width lay the
    first five read 0. The horse with every leg gone at the body, and the bench with no backrest: no pair fits, a warn.
  - **Margins underneath:** the limit 0.005 is 25 times the highest good source (the house, 0.0002) and under the lowest
    catches by 1.8 times (one hen leg 0.0091), 2.0 (the pig's lower legs 0.0099) and 2.7 (the truck). The second bench
    was found after the first version of this check (it read 0.0089 against 0.009, a part only shorter); the half rule and
    the width lay were made with it in view, so it is not a held-out test, nor are the fresh sources. The half rule:
    the bench lacks about 0.32 of its drawn legs' length; with the rule at 0.35 no verdict above changes, at 0.65 four of
    the cut catches (the cart's wheels, the hen's legs, one hen leg, the pig's lower legs) fall to a warn.
  - **The truck with all four wheels cut away** (from its good Version 2): 0.0215, underneath, at the front: FAIL.
  - **Not seen:** a part lost behind another in every view (one rear wheel of two: the other still fills the outline); a
    part much thinner than 0.025 of the height (a pig's curly tail, a lamp's pole broken in the middle); a part moved by
    more than 0.3 of the height; a hole inside the outline (the second town house, torn open at a back corner, read 0;
    the hole check fails it); anything extra. Wheels lost by less than about half their height on every wheel at once
    (the truck's lower wheel halves cut: 0), because the width lay wins only by 0.12. A model turned well off a quarter
    turn: the town house turned 45 degrees reads 0.0103 and would FAIL (turned 15: 0.0038); trellis builds line up with
    the drawing, so this has not been seen in a make. A leg drawn further out than the model's, past its ends, reads as
    missing (a block animal's legs drawn 0.06 m further out: 0.011).
- **Try again after either FAIL keeps the drawing** (app/core/src/trouble.rs, `Again::Shape`): the new version keeps `seed`, so
  its drawing is reused, and gets a new `shape_seed`, so only the 3D shape is built again (7.7). Measured on the dog with no back
  end: from its same four drawings, 7 of 8 new random starts for the build came out with no big break. This holds also when the
  broken mesh was reused from a version that finished before these checks existed: its drawing is reused, its build is not.
  With concept 0 there is no drawing to keep: a new seed is only a new 3D shape from the same picture, so Try again keeps
  taking a new seed there, and `shape_seed` is not read (a leftover one could otherwise make every new seed build the same
  mesh again). A flat card and a sheet through the middle still get a new seed,
  so a new drawing: section 2 has the same build failing from one sheet and working from another, and nobody has measured new
  random starts from one drawing for those two faults.
- **Facing, generated sources** (`--views`, which `make-asset` passes with the asset's `front`): `stages/generate/facing.py`
  compares the mesh with the drawn views at the four quarter turns, with no model.
  1. Which line the front lies on, Z or X: outlines at one height, so proportions count, over every drawn view. It must
     win by 0.05 in shared-over-joined area and the match be at least 0.6. The proof hens: won by 0.45 and 0.43.
  2. Which end is the front, from **two witnesses**. *Front and back*: the colours of those two drawings (their outlines
     are mirror twins). *Side*: the side views' outlines, boxes stretched onto each other, must win by 0.05 (the hens:
     0.17 and 0.10), and their colours. The side views are one witness however many ways they are read: the drawer often
     turns one the wrong way, and where the sheet did not say which (section 8) both can be reversed and agree with each other.
     Colours are compared as differences, drawn front minus drawn back against the mesh's one end minus its other, as a
     correlation in Lab; under 0.2, or two ends that look alike, says nothing. The hens: 0.37 to 0.53 at the right end.
  - Both agree, or front and back are clear and the sides have nothing to say (a fridge): `ok [source] faces +z: turned
    270 degrees to match the drawn views`.
  - They disagree: turned by the **front and back**, and `warn [source] facing unclear: the drawn side views say the
    opposite end is the front; went by the front and back views; turned 180 degrees. Check that it faces +z`.
  - Only the side views speak (a subject alike front and back, or a paint with no colours to read): turned by them, and
    `warn [source] facing unclear: ...` says so.
  - Nothing clear (a barrel, no side view, concept off): the same `warn`, left as built. That includes a subject as wide
    as it is long, such as a square crate with a door: the line is asked of outlines only.
  - No turn fits all the views, but one line fits the front and back alone (the gate: 0.82 against 0.05): the side views were drawn at an
    angle and have no say. Turned by the front and back, colours first, then a lopsided outline (the gate's brace: 0.86 against 0.78), always with the `warn`.
  A turn rewrites positions, normals and tangents. Tested on the two proof hens, the same with their side views swapped,
  and block shapes.
- **Proportions, generated sources:** the mesh's width and length over its height against the drawn ones, once the line
  is known. `ok [source] proportions as drawn: width 0.44 of the height (drawn 0.49), length 1.02 of the height (drawn
  0.98)`, or `warn [source] proportions differ from the drawing: ...` when either is over 20% off (length is left out, with a `note`, when concept
  measured a side view more than 15 degrees from square-on; Version 3: length 1.31
  against 0.97). Nothing is rescaled.
- **Facing, dropped models**: `note [source] facing not checked: longest axis Z`. Nothing turns them; `front` is as
  declared.
- With `--ground` (setting `ground` true): translate both meshes by the same `-min y` (taken from the shape) by
  rewriting POSITION data (not a node transform), write `OUT/source/shape.glb` and `OUT/source/paint.glb`, print
  `ok [source] stood on the ground (moved up 0.408)`. Later steps read these. A generated source always has both files
  written, turned or not. A dropped one without `--ground` has nothing written and later steps read the original
  files (so the hen's outputs stay byte-identical).

### 7.7 Reuse when only later settings change

`make-asset` gains `--reuse-from DIR`; the core always passes the base version's folder (`takes/<from>`) when it
has one. `make-asset` computes each key itself:

- **concept key** = sha256 of the canonical JSON (sorted keys, no spaces) of
  `{"step": "concept", "v": 1, "prompt", "reference_sha256", "brief", "seed", "sheet_size",
  "sheet_background", "concept_redraws", "model": "<registry id>", "files": {"<dest>": "<sha256>"}}`.
- **generate key** = the same over `{"step": "generate", "v": 1, "input": <concept key, or the picture's sha256
  with concept off>, "views", "generator", "seed", "gen_faces", "gen_res", "files": {...},
  "trellis_cli_sha256"}`. Its `"seed"` is the build's own: `shape_seed` when set (and `concept` is 1), else `seed`. So with `shape_seed` null
  every key is what it was before that setting existed, and a version made before it is still reused.

If `DIR/concept/concept.json` has the same key and every file it lists exists, `make-asset` hard-links (copy if
that fails) the folder into `OUT/concept/` and prints `concept: reused from Version 3`; the same for generate. The
check lines the step printed when it ran are kept in its record (`rows`), and the `ok` and `warn` ones are printed
again with "(reused from Version 3)", so a version's counts include what is wrong with the drawing it was made from.
Never a symlink: deleting an old version must not break a newer one. So a note about relief, budget or export
re-runs only the later steps; a note that changes `seed`, `prompt`, `views` or the brief draws or builds again.
A new `shape_seed` alone keeps the drawing (`concept: reused from Version 1`) and builds the 3D shape again: that is what Try
again does after a missing end or a big hole (7.6). A `shape_seed` left from such a Try again stays when a later note changes
`seed`; that version still draws again and builds again, because the build's key holds the new drawing's key.
- **light key** (the delight step's light estimate: two Marigold passes, the slow part of it) = the same over `{"step": "delight",
  "v": 1, "paint_sha256": <the paint it reads, after source and unspill>, "settings": <delight_settings and any of delit.sh's
  variables set in the environment, without STRENGTH, OTHER, TAME and LIFT>, "code": <sha256 of delit.sh, render.py, infer.py,
  fuse.py, lane.py, look_ok.py>, "files": <the pinned weights>, "on_disk": <size and time of each weights file>, "tools": <versions
  of both Pythons and all their packages>}`. If any of it cannot be read there is no key and nothing is reused.
  - It is written to `work/light/delight.json`, with the sha256 of the estimate, only after the model ran. The next version
    checks that sum, hard-links `lit_off.glb`, copies the small files and prints `delight: light estimate reused from Version 6`.
  - How much light comes out (`delight` itself and the four settings left out of the key) is `finish.py`'s work. It runs every time,
    needs no model and does not wait for the model lock. So a new triangle count, texture size or delight strength runs no model.
  - A version made before this has no record, so the first new version from it runs the model once more.

The `v` numbers rise whenever a step's code changes its output. Concept went from 3 to 4 when the side views were told apart (section 8). That
changes nothing for a drawing without the `side` flaw. It went to 5 when a lone side view in the wrong place was put right. Every older drawing (3 or 4) keeps its key and is reused, and so is the mesh built
from it: a new delight, triangle count or texture size must not change the model itself. One with the flaw also prints a `warn` saying
its side views were settled by the older rule and that a new seed draws it again.

### 7.8 Progress lines

Any step may print `@progress {"step": "generate", "done": 0.42, "what": "Building the source mesh",
"image": "concept/sheet.png"}` (`done` 0 to 1; `image` optional, relative to the version folder, shown as soon as
it exists). The core runner turns each into a `RunEvent::Detail` (7.9) and keeps the line in `run.log`.

The generate step adds four optional fields, for a screen that must show the make is alive where the number cannot move.
A reader that does not know them ignores them.

| Field | What it is |
|---|---|
| `part` | the stretch of work this line belongs to: `wait`, `cut`, `clean`, `ready`, `study`, `rough`, `shape`, `fine`, `mesh`, `paint`, `finish`. The words change within a part ("Cutting out drawing 2 of 4"); the clock does not |
| `started` | when that part began, in seconds since 1970. Now minus `started` is how long it has run |
| `usual` | `[low, high]` whole seconds that part took in earlier makes; missing when there is nothing to compare with |
| `note` | a sentence for the stretches where the tool reports nothing, so a still number is explained |

```
@progress {"step": "generate", "done": 0.02, "what": "Cutting out drawing 2 of 4", "part": "cut", "started": 1797457264.3,
           "usual": [739, 1092], "note": "The bar stands still until this drawing is done."}
```

The number moves only when the tool prints something that means work is finished, and never goes back. Where each part
gets its signal:

| Part | Signal | Between signals |
|---|---|---|
| `wait` | another process holds the model lock when the call starts (only with `PIPELINE_MODEL_LOCK`; the app sets none unless `model_lock` is filled in, so most people never see it). A run that takes the lock in the instant after that look is not noticed: the words then stay "Getting ready" until the lock is free | nothing; `started` is when the wait began |
| `cut` | a line as each drawing starts | one drawing |
| `rough`, `shape`, `fine`, `paint` | the pass counts its own steps (12 each) | one step: 110 s at most on the cart, the longest make so far |
| `study`, `mesh` | none | the whole part |
| `finish` | a line per piece of work (holes, surface, loose bits, triangles, colours, saving) | one piece |

How much of the bar each part takes is fixed (`WEIGHTS`) and comes from two builds timed on the M5 Max on 2026-12-16, with
other work running on the Mac:

| Build | `ready` to `rough` | `shape` + `fine` | `mesh` | `paint` | `finish` | Whole build |
|---|---|---|---|---|---|---|
| a pig | not split | 327 s | 23 s | 280 s | 157 s | 919 s |
| a farm gate | 130 s | 333 s | 8 s | 250 s | 112 s (81 of them reducing the triangles) | 832 s |

The cut keeps the first 8% whatever it takes, so each of four drawings moves this step by 2%, and the whole make by less. In
the gate's run the cut was 711 s, 46% of the two together, and the bar was all but still for it: what shows life there is the
words, the clock and the note (9.3).

trellis-cli redraws a pass's counter in place and ends the line only with the next redraw, so `run.py` reads the
unfinished line too; otherwise every step would be told one step late.

`usual` is read from `generate.json` (`part_seconds`, the cut's `seconds`) and, for makes older than those, from what the
tool timed itself in `trellis.log`, in the other versions of the same set. Only like for like counts: a cut by the same
trellis-cli, the same way, for as many drawings; a build for as many drawings at the same settings. It takes three
different runs, looks at the newest eight, and from five on leaves the fastest and the slowest out. A new cutting tool
therefore starts with no range instead of the old one's.

### 7.9 Core side of the run (owner: core)

- `flow.rs`: the 16 steps; `step_from_line` maps `+ ... stages/concept/run.py` to `concept`,
  `stages/generate/run.py` to `generate`, `stages/generate/source.py` to `source`; `stage_ranges("concept")` is
  `concept..concept`, `stage_ranges("generate")` is `generate..source`.
- `make_version_command` adds `--reuse-from <dir>` when the base version folder exists.
- `RunEvent::Detail {run, n, step, done, what, image, overall, part, started, usual, note}` with `"kind": "detail"` on the
  wire; the last four (7.8) are null when the line has none. `making` gives the running step's last one as `detail`, so a
  screen opened in a silent stretch says the same as one that was open all along.
- Before a run: when `generator` is set, refuse a `seed` that is not a whole number from 1 to 2147483647 ("seed must
  be a whole number from 1 to 2147483647").

### 7.10 Step `match`: the paint's hues back to the drawing's, and its lightness where delight went too far

```
$PY stages/bake/match.py --in <the paint after delight> --views OUT/generate/generate.json --front=+z --strength 1
    --out OUT/paint_matched.glb --report OUT/maps/match.json [--raw <the paint before delight>, when delight ran]
```

**Why.** TRELLIS.2 does not keep the hues of the views it is shown, and paints duller. On the hen's Version 9 (side view,
median Lab) the body went from 95 / -0.8 / 10 in the drawing to 84 / -4.1 / 9 in the raw paint: cream became greenish white.
The cart and the gate lean the same way; another hen, from another drawing, came out pinkish instead. Delight, the bake, its size and its colour bits each move it by 0.5 at most. Why the
generator does it is not known; the port's texture constants match Microsoft's published ones.

**What it does.** The paint is drawn from the four quarter views and laid on the drawn views by outline; each patch of it is
then laid on the patch of the drawing, at most 8 px of 160 away, that is most like it, because an ear or a mane is seldom
built just where it was drawn. For each place on the model (0.05 of its diagonal wide) and each paint colour there, the hue
the drawing most often has gives one shift; every texel moves by the shift of its own colour at its own place. A pixel drawn
far darker or lighter than the paint (Lab 15) hardly counts: a dark's hue is not a pale paint's. The shift is
cut back where it would take that colour there further from the drawing than the paint was. A colour no drawn view shows at a place
takes the shift of that colour over the whole model. The light end is raised to the drawing's, never lowered.

**Lightness (D76).** The generator paints about as light as the drawing. Delight then lifts what it takes for shade, and it takes
dark materials for shade too: a dog's red-brown coat came out pale and blotchy tan, a street lamp's dark iron grey. So before the
hues, with `--raw`, each colour in each part of the model gives back the share of its lift that took it past the drawing's lit
lightness for that colour, and gets the raw paint's hue back with it:

- Lit lightness is the 0.7 quantile of what is drawn there, over surfaces that do not face down, so the drawing's shade and
  lines are not read as the colour. "There" is 0.2 of the model's diagonal wide: a horse's dark tail apart from its pale body, a
  belly not apart from its flank.
- It goes both ways: a colour delight darkened below what is drawn goes back up by the same rule. A colour is never sent back to a
  raw paint that lies further from the drawing.
- It is a share between the two paints, so what delight lifted never ends darker than the generator painted it, and where the drawing agrees with
  delight nothing changes. The share is one colour's in one part, evened out over 8 texels, or a coat comes out flecked: single texels follow their
  neighbours, also where delight moved them the other way (dark specks in a lifted coat, a shaded edge).
- Without delight there is no `--raw`, and lightness stays as painted.
- `maps/match.json` has `light`: the median lightness raw, unlit, now and drawn (the drawing's with its shade), and the mean share given back.

A hue the drawing's light throws on one whole side can now come through faintly, which one shift a colour did not let it: a
cart's wheel drawn in blue shade is blue-grey on that side only.

Until 2026-12-28 a colour had one shift for the whole model. The generator paints areas alike that were drawn differently: a
horse's cream mane and pink body came out one cream, and the body, being larger, turned the mane pink (D69).

- Setting `match`, 0 to 1, **0 in `flow.json`**: every asset made before it keeps its colours. The app writes 1 into a new asset
  made from a picture or words.
- It runs only for a generated asset with its drawing. With `concept` 0 the view is the person's own picture, which never
  colours the paint, so the step does not run.
- `maps/match.json` has `areas`: how far the paint's hue was from the drawing's before and after, averaged over places, how many
  ended more than 1 further off (`further`) and by how much the worst did.
- No model, no licence, no lock: one to two minutes on a busy Mac. Unwrap's lines, the parts and the bake read its paint.
- Loose scraps of a cut-out (under 0.02 of its largest piece, so a thing drawn as many small pieces keeps them) are left out of its outline: the tip of the next panel's tail made a dog's front
  view look twice as wide, so it fitted nothing and had no say.
- A drawn view fits when it shares 0.75 of its outline's area with the mesh, or when the gap between the two outlines is at
  most 4 px (in 160) and 0.85 of both lies within 2 px of the other. The gap is the area between the outlines over their
  length: a solid shape moved d pixels gives about d/2 (a square) to 0.8 d (a tall bar), so it reads less than how far
  apart they are. The second way is for thin, open or slatted things: a slat or leg 2 px off loses half its shared area,
  so two drawn park benches that lined up shared only 0.63 to 0.73, with a gap of 2.6 to 3.7 px; a drawing against
  another kind of thing's mesh has a gap of 4.2 px at the nearest, 9.4 typically, but one bench's drawing fits the other
  bench's mesh. Each outline is stretched to its box first, so only a turn shows: a bench turned 15 to 30 degrees still
  fits, a quarter turn does not, and a thing built facing backwards fits when its front and back outlines mirror each
  other (D47). A view that fits neither way has no say; one drawn the wrong way round is mirrored first. None fits: the
  paint is copied as it is, with `warn [match] no drawn view fits the mesh`. Otherwise `ok [match] hues matched to the
  drawing: off by 6.0 before, 3.8 after (fit: front 0.90 (gap 1.6 px), left 0.77 (gap 3.1 px), ...)`; the report's
  `gap` holds the same number.
- **Never darker than it was painted: the second bench's legs are grey, not black.** Its iron, drawn
  near-black (Lab lightness 14 to 25), was painted teal at 31 to 36; matched, it turns a plain grey at the same lightness.
  The first bench's paint gave its iron and its wood one olive, and before D69 both turned the drawing's greige brown together,
  legs included. A rule taking near-black-drawn colours down was tried and not
  kept (D47): it reached the bench's iron only to 24 to 28 and darkened the cart, the street lamp, the truck and the oak's
  shade with it.
- **What it cannot bring back:** detail the generator never painted (an eye's rim, feather stripes, a patch of red).
  - An eye is kept or lost in the drawing. A pupil about 6 px wide in a 356 px tall view (one patch of the generator's image
    encoder) came back as a smudge, from two builds. Drawn larger and sharper (9 x 12 px in a 527 px view, a wide orange rim round it; the words asked for
    "very large round cartoon eyes", `sheet_size` 1536), it came back on both sides with its rim. One build only; the words decide
    how large, and "oversized" at 1536 drew goggles, so look at the sheet before the build.
  - It also takes texels: at 256 px such a small eye is two or three blocks, at 512 it reads.
- Tried instead: one white balance for the whole model. As good on the hen, but it turned the cart's cream planks lilac.

### 7.11 Kinds: what each kind of thing changes (`stages/common/kinds.py`, D34)

The flow was tuned on farm props and animals. Six town things (2026-12-17) showed what does not carry over, so each asset
has a kind, the setting `kind`:

| Kind | Triangles (`faces` null) | Holes | Loose pieces |
|---|---|---|---|
| `animal`, `character`, `prop` | 1,107 | as before | as before |
| `vehicle` | 2,000 | as before | as before |
| `building` | 2,000 | the ball stays above the lowest 0.05 m: open underneath is right | as before |
| `plant` | 3,000 | a big hole is a `warn` | small chips (each under 2% of the surface) together up to 10% of it are leaves |

- **Where the kind comes from**, when `kind` is null, read once a run just before the source step (after the drawing and
  the build, so the app's guess, made in the background after a make starts, is there for a first make): `height.json`'s `kind`, guessed by the note agent in the same question
  as the height (app/core/src/height.rs; a height the person sets keeps it); else the setting `animal` 1; else the words
  (the prompt, or the reference picture's or the folder's name): the thing's own name, the last word before "with", "on",
  "in" and the like, so "a horse cart" is a vehicle and "a dog house" a building, and a few words name a prop whatever
  they hold ("a flower pot", "a tree stump", "a fish tank"). A name the lists do not know says nothing, whatever the
  words before it: "an oak table", "an office chair", "a dog collar" and "a car tire" are props, not a plant, a building,
  an animal or a vehicle (a wrong plant would make a real hole only a warn); else `prop`. make-asset prints
  `note [kind] vehicle (from the words "a red pickup truck"; setting kind): 2,000 triangles, the vehicle's own`.
- **The budgets, measured 2026-12-17** on the town sources, cut and baked with the asset's own settings and looked at in
  the PSX look (flat facets, nearest texels, three lights): the oak at 1,106 has a canopy of paper shards in grey, at 2,000
  smaller ones, at 3,000 a leafy mass, and 4,500 adds little over 3,000. The truck's front wheel is a seven-sided prism at
  1,106 and round enough at 2,000 (3,000 rounder still); the cart was liked at 2,000 (D23). The house never passed the source
  step: its shape alone cut at 1,107 crumples the porch posts and dormers, at 2,000 keeps them; nothing textured was looked
  at. Props, animals and characters keep 1,107: the hen, gate, pig, horse and dog were judged there.
- **Seen finished, 2026-12-18:** the truck's Version 2 (its own drawing and 3D shape) made again from the source step
  at 2,000: its wheels' outlines are a little rounder than at 1,106 but still lumpy crystals of uneven faces, not
  cylinders, as at 1,106. The reducer spreads triangles evenly and does not keep a wheel round, so the budget alone does
  not make round wheels. Since 2026-12-18 the reducer finds round parts and gives them even sides first (section 13,
  "Round parts"): the same truck cuts to flat-faced wheels of 10 to 12 sides at 2,000 and 8 to 9 at 1,107. The town house's Version 1 made the same way at 2,000 finished (one piece; the hole warn through
  its porch): porch posts, dormers and chimneys stand, windows are in the texture, flat walls show shallow dents in grey.
  The second town house's 3D shape was torn open at a back corner and the hole check rightly failed it.
- **Assets made before kinds** keep `faces` null in their settings, so their next version is cut at their kind's
  budget: the accepted milk-churn cart reads as a vehicle ("cart") and goes from 1,107 to 2,000 (liked at 2,000 in D23).
  Its drawing and 3D shape are reused (the reuse keys do not hold the kind). Set `faces` to 1107 to keep the old cut.
- **The oak's loose pieces** were not leaf clumps: its source is one piece, and the cut at 1,106 had 19 chips of 2 to 6
  triangles, 1.4% of the surface together (1.6% at 2,000 and 3,000). The second town oak (2026-12-18), a full leafy tree
  to the eye, had 121 chips, 5.85% together (the largest 0.5%), and failed the first allowance, 3%; so 10%. A tree keeps
  them; any piece over 2% of the surface cut loose still fails.
- **Not done by kind:** the bench painted olive where it was drawn brown, and the second bench's iron legs blue-grey where
  drawn black (not a kind matter; the colour match found no drawn view that fits the mesh; since D47 it does and takes the
  teal out, but the legs stay grey, see 7.10);
  the street lamp's "end missing" (0.91 m): its mesh stops 0.067 m above the box's floor and 0.022 m under its top and is 5%
  to 18% wider for its height than drawn, so it is a shorter lamp, not one with an end cut off; the missing-part check finds
  nothing missing (0). Since D73 it passes.

## 8. Step `concept`: the drawing (owner: concept-stage)

Port **by reading and re-writing** (CLAUDE.md section 7), citing each source as `pipeline-legacy:<path>`:
`scripts/flat2d/pose.py` (`sheet_prompt`, `sheet_views`, `pose_for`, word lists), `scripts/flat2d/views.py`
(`split_sheet`, `check_panels` minus the vision-model parts, `side_iou`, `to_lab`, `blobs`), `scripts/flat2d/optional.py`
(`build_qwen2512`, `build_qwen_edit`, the CFG-1 samplers, `PHOTO_LEAD`, redraw loop), `scripts/projects.py`
`styled_prompt()` (text only: no palette, D18).

- **Drawers:** words only: Qwen-Image-2512 + Lightning LoRA, 8 steps, CFG 1. A picture (with or without words):
  Qwen-Image-Edit-2511 + Lightning LoRA, 8 steps, CFG 1, the picture as the reference, `PHOTO_LEAD` in front.
  Both through mflux, pinned `mflux==0.23.0` (MIT, Copyright 2026 Filip Strand, read from its installed
  package) in `requirements-concept.txt`; `bin/setup-concept DIR` makes a
  venv there. Models load from `QWEN_IMAGE`/`QWEN_EDIT` (local folders, never a repo id) and the LoRA paths; the
  8-bit copy is saved once into `PIPELINE_Q8/<folder>-q8/` and loaded from there afterwards. One drawer per
  process; the process exits before Generate starts (one big model at a time).
- **Prompt:** for a creature, `Style: <brief>.` (when the set has one) + the words + the ported sheet prompt, with every
  "magenta #FF00FF" replaced by the `sheet_background` colour named in words ("plain flat light grey #C8C8C8"). The
  views are asked for as elevations: "View 2 (top right): straight side elevation of its right side in strict profile, the whole creature turned to face
  RIGHT, its head at the right edge and its tail at the left"; "View 4 (bottom right): ... LEFT", with a sentence that every view is square-on (`SHEET_SQUARE`).
  The older words ("the creature turned to face RIGHT") drew three-quarter views of four-legged animals (decisions.md D63);
  from a picture, where another model draws, they are kept, because there the new ones drew worse. For a **thing** (measured on a milk cart from words, two seeds each):
  - the words come first, then the brief, then the sheet wording;
  - clauses of the brief that name living things are left out, with a `note` (`brief_left_out` in `concept.json`): the set
    brief "Farmyard animals, chalky whites and barn reds, ..." put a cow in the cart both times, and without that clause
    it did not;
  - the panels are asked for as square-on elevations ("straight side elevation of its right side, its front pointing at
    the RIGHT edge of the picture"). Legacy's "turned so its front points to the RIGHT edge" drew three-quarter views.
  For an **upright figure** (the asset's kind is character and its own name is no animal, `sheet_prompt.is_figure`; make-asset passes `--kind character`), from
  words: the words, the brief as for a thing, then elevations "in strict profile, the whole figure turned to face RIGHT, its nose and its toes at the right edge and its
  back at the left", what a side view hides (`FIGURE_SQUARE`), a standing pose and the head's (decisions.md D73). From a picture the words of a thing are kept.
  The words also pick the creature pose through
  `pose_for` (the core fills them from the picture's file name when none are typed, 9.1).
- **Split and checks** (no model): ground key from the sheet's border median; split at the empty bands nearest
  the grid lines (else in quarters, a note); per panel mask = pixels farther than the ground tolerance from the
  key. Qwen-Image-2512 likes a studio floor with a horizon and a shadow under a thing, whatever the words say: when the
  border is too uneven for one key (`cloudy`), the ground is instead everything reached from the sheet's border over
  smooth grey. A thin row that is 80% subject is dropped as a drawn floor line only when one side of it is clear, or it
  runs right across (a cart's shafts fill such a row too). A good cart drawing was thrown away before both fixes. Hard flaws, redrawn up to `--redraws` times: `empty:<view>` (under 2% of the cell), `pieces:<view>`,
  `small:<view>` (subject box under **50%** of the cell height; aim 70%, architecture.md fill gate), `colour`
  (Lab distance over 18 from the median), `side` (right against mirrored left IoU under 0.6, or both facing one way), `repeat:<view>`
  (a creature's side view that is its back or front again), `angle:right` and `angle:left` (a four-legged animal's or a figure's side view drawn more than 15 degrees
  from square-on), `swapped` (a figure's side views each in the other one's place: they are exchanged), `cut:<view>` and `touch:<view>` (next point). Notes only: `height`, `quarters`, `crossed`, `cloudy`, `shadow`, `repeat` (the same, for a thing).
- **Each view gets its whole subject** (`split.whole_views`, decisions.md D71). The empty bands give a first line between the views. Then every
  connected piece of subject goes to the panel most of it lies in, and a loose piece within 2% of a panel of a neighbour's subject, and twice nearer to it
  than to its own, goes to the neighbour. Pale fur that the mask lost to smooth ground is looked for beside the subject first (brighter than the
  ground of its own rows, with an edge of its own). When a subject reaches over the line (`crossed` in `concept.json`, a note) the line
  moves into the gap; where no straight line parts the two, both pictures grow and the other's piece is painted out with ground. Otherwise nothing changes.
  - `cut:<view>`: the subject stands flat against the picture's edge, or in one straight line against the edge of the panel the drawer painted (found by the step in
    the ground), for 2% of a panel or more. A shadow that runs off does not count (anything darker than 0.4 of the ground is no shadow, and no ground), nor does a nose that only comes near the edge.
  - `touch:<view>`: one connected piece is the subject of two panels. They are parted along the line.
  - Both are redrawn like any other flaw. If the last sheet still has one, the view is used, with a `warn`.
- **From which angle a side view was drawn** (`split.side_angle`, decisions.md D63): a four-legged animal's two nearer feet stand lower in the
  picture than its two farther ones by the camera's small tilt, so when the front pair stands lower than the hind pair the front end is turned
  toward the viewer. Rise over the distance between the pairs, over 0.125, is the tangent. `concept.json` keeps `angles` (`{"right": 45, "left": 46}`, `null` when it
  could not be read, `{}` when it does not apply) and `angle` on the view; plus is the front end toward the viewer, minus the back end. The view is
  redrawn like any other flaw; if the last sheet still has one it is used, with a `warn`, because a three-quarter view is still a picture of that side.
  Generate copies `angle` into `generate.json`, and the source step (7.6) then does not compare the model's length with such a view. Not
  measurable: birds, a crocodile whose belly hides its feet, a side turned past 45 to 50 degrees. For a four-legged animal that is a `warn`, for
  a two-legged one the `ok` line says it.
- **An upright figure's side views** (`stages/concept/figure.py`, decisions.md D73). Its outline is nearly the same both ways round and so are its colours,
  so the measures below say nothing of it. On cut-outs without shadow or the ground between the legs (never lighter than the open floor at that height, so white clothes stay):
  - one way or opposite ways: head, body and feet of the two side views, each stretched to its own box, overlaid as drawn and with one mirrored. The overlap as drawn less
    the mirrored one, summed: over 0.30 they face one way, under -0.05 opposite ways, between them, or when the feet contradict it, it is not known. The feet alone never decide;
  - which way: the foot reaches further past the shin in front than behind (0.02 of the height or more, 0.04 for the two views together). Feet are only read when two shins are seen from the front or from behind: a robe's hem is no toes;
  - the angle: square-on, the far foot is hidden behind the near one. How far it sticks out, over the distance between the feet in the front view, is the sine. It reads low (a side that looks 25 to
    30 degrees off read 20). Not read past 60 degrees, for a robe to the ground, a stride, or legs that touch in the front and back views.
  The same flaws, redraws and mirroring follow. Sides that are opposite but whose feet do not say which is which get a `warn`, and `sides_placed` is `null`. `sides_opposite` in `concept.json` is `true`, `false` or `null` (not known, also a `warn`; `null` too for anything that is no figure).
- **What the floor leaves in a cut-out:** two true sides that matched were called different (IoU 0.47 and 0.49) for a strip of horizon and the ground under
  the belly. A pair under 0.6 is now compared again without them (`split.body_only`): 0.93 for both.
- **Both side views facing one way** (10 of 14 real hen sheets): the one drawn the right way round is kept and its mirror image
  replaces the other. The front and back views say which one that is (`split.which_way`), with no head or tail in it: what the
  front view shows at each height should be at the front end of a side view, and what the back view shows at the back end. The
  two differences (front less back; the side view's right end less its left) are correlated in Lab, for both side views together.
  - Measured on those 10 hen sheets: 0.56 to 0.82 for the pair, the right answer every time. The step used to keep the right panel always; in
    five of nine seeds (11, 58, 404, 2025, 31337) that was the one facing the wrong way, and the sides then contradicted the front and back.
  - It answers only from 0.45 up, when both panels agree, and when the front and back differ enough (mean Lab distance 8).
    A real cart with a plank wall at each end measured 7, and one of its side views leaned the wrong way. Real cart sheets
    with one side view copied over the other: one answered, rightly, the rest not answered.
  - **No answer:** the sheet is drawn again like any other flaw. If the last sheet has none either, the right panel is kept, as asked for in the
    words, and the `warn` line calls it a guess. A sheet with an answer is preferred to one without.
  - `concept.json`: `mirrored` (`"left"` or `"right"`, the view replaced), `mirrored_from` on that view, `sides_face` (which way they
    were drawn, `null` when not known) and `checks.side_ends`. Right for a subject that is the same on both sides; a one-sided mark (a
    satchel, a scar) then shows on both.
- **The side views do not match, and the one kept faces the wrong way** (a hen with stronger colours, seed 2025: the right panel pointed left, -0.80
  by the measure above, and was still fed in as the right side; she was built with two tails). Past 0.45 against its own panel, it is used as the
  other side's view and its mirror image as its own (`turned` in `concept.json`), with a `warn`.
- The words: "feathers" beside a bird is her coat; only "a feather" makes the subject a thing.
- **A side view that is the back or front again** (seed 1207 drew a front and three backs, and was only told that "the two side views
  face the same way"): for a creature that is the hard flaw `repeat:<view>`, and after the redraws the view is left out, never
  mirrored. With both sides gone a `warn` says the mesh may come out flat. For a thing it is a note, as a box is rightly drawn that
  way. Measured by `side_distance`: 16 and 18 for that sheet, 46 and up for every real side view.
- **Not checked, said so** (in the drawing; the mesh's facing is section 7.6)**:** facing, likeness to the photo and captioning. Legacy did these with a local vision
  model through Ollama (`pipeline-legacy:scripts/facing.py`); no vision model is in the registry, so
  `concept.json` lists them under `not_checked` and the log prints `note [concept] facing and likeness not
  checked: no vision model`.
- **Seeds:** attempt *i* uses `(seed + i * 1000003) mod 2147483647`, or 1 if that is 0; the kept sheet's seed is
  recorded. Same settings, same sheet.
- **A view that still fails** after the redraws is left out of `views` for Generate with
  `warn [concept] left out <view>: <flaw>`; if `front` fails, the step fails.
- **Outputs** in `OUT/concept/`: `sheet.png`, `views/<id>.png` (RGB crop on the ground, the cell), `prompt.txt`,
  and `concept.json`:

```json
{"version": 1, "key": "...", "route": "picture", "words": "...", "prompt": "<full prompt>",
 "reference": {"file": "reference.png", "sha256": "..."}, "brief": "...",
 "model": {"id": "qwen-image-edit-2511", "lora": "Qwen-Image-Edit-2511-Lightning-8steps-V1.0-bf16.safetensors", "steps": 8},
 "seed": 123, "seeds_tried": [123], "size": [1152, 1152], "layout": "grid", "background": "#C8C8C8",
 "views": [{"id": "front", "file": "views/front.png", "azimuth": 0, "cell": [0, 0, 576, 576], "bbox": [...], "fill": 0.71, "area": 0.31}],
 "left_out": [], "mirrored": null, "sides_face": null, "sides_opposite": null, "sides_placed": null, "repeats": {}, "angles": {}, "rows": [{"status": "ok", "text": "four views agree"}], "flaws": [], "notes": [], "not_checked": ["facing", "likeness"], "consistent": true, "seconds": 74.2}
```

- Check lines: `ok [concept] four views agree` for a thing; for a creature or a figure `ok [concept] four views agree, both sides square-on (right 3 and left 7 degrees off)`, or
  `ok [concept] the four views match each other; from which angle the sides were drawn could not be checked` (a bird), or `warn [concept] from which angle the
  right view was drawn could not be read from the feet: ...` (four legs, a figure); for a figure whose sides could not be told apart `ok [concept] the four drawings look like one subject` and
  `warn [concept] whether the two side views face opposite ways could not be told from the head and the feet: ...`; or `warn [concept] <flaw>`. A drawing from
  before the angle was measured gets a `warn` in place of its old "four views agree" when it is used again; progress per sampler step as
  `@progress` with `"image": "concept/sheet.png"` once the sheet is written.

## 9. The app

### 9.1 Make field: picture or words (core and ui)

`start_make_from_file(path, set, size, pick)`. `pick` draws four and waits for the person's pick (decisions.md D74). `size` is the texture size picked beside Make (decisions.md D28): one of
`app/texture-size.json`'s `choices`, its `new_asset` (512) when left out, and anything else is refused ("Texture size must be
128, 256, 512 or 1024 px, not 300") with nothing created. It goes into the first settings of all three routes.

| Input | Answer |
|---|---|
| a `.glb` | as today (D21), with `needs: []` or `["marigold-iid"]` never blocking (delight just stays off) |
| a `.png`, `.jpg`, `.jpeg`, `.webp` | picture route |
| another picture type (`.heic`, `.gif`, ...) | "Save it as PNG or JPEG first" |
| text that names no file | words route; text that looks like a path (starts with `/` or `~` and has an extension) but is no file: "No such file: ..." |

Picture or words: compute needs (5.2) for the first settings below. Any need missing: `{ok: false, message:
"4 models to download first: TRELLIS.2, DINOv3, BiRefNet, Qwen-Image-Edit-2511", needs: [...]}`, nothing created (and
"Accept 4 model licences first, ..." should a licence not be accepted, which the agreements screen of 9.2 settles first).
Then the machine tools must exist: `trellis_cli` (default `<checkout>/target/trellis-cpp/build/trellis-cli`, what
`bin/build-trellis` makes) and, with concept on, `concept_py` (default `<checkout>/target/concept-venv/bin/python`,
what `bin/setup-concept` makes); with delight, `marigold_py`. Missing: `{ok: false, message: "Set up trellis.cpp
first: run bin/build-trellis"}` (or the Concept equivalent), nothing created. `make_version` refuses the same
way. Else a new asset folder in `set` (name from the file stem, or the first six words, through `asset_name`),
the picture copied in as `reference.<ext>` byte for byte, and first settings:

```json
{"_about": "Made by the Pipeline app from hen.png",
 "generator": "trellis2", "concept": 1, "prompt": "<the words, or null>", "reference": "reference.png",
 "seed": 1418210377, "metallic": 0, "ground": true, "photo": null, "unspill": 0, "match": 1, "size": 512, "delight": 0.5}
```

`prompt`: the typed words; with none, the picture's original file stem with `-` and `_` turned into spaces when it
has letters (`a-ps1-style-graphics-of-a-chicken-2` becomes "a ps1 style graphics of a chicken 2"), else null.
`seed`: random, 1 to 2147483647. `metallic` 0 is written into **this asset's own** settings, the way D21 writes
delight (TRELLIS.2 paints metal everywhere; `flow.json` keeps `"source"`). `match` 1: section 7.10. `unspill` 0 because `unspill.py` stops
on a grey border; fringe is cleaned in 2D (7.5). `delight` is on by D21's rule, now needing the `marigold-iid`
files, but at **0.5**, not 1: the sheet is drawn in flat light already, so there is little light to take out, and at 1
the hen's grey tail came out cream. A dropped model keeps 1 (D21). The 0.5 is the Pipeline Lead's pick from renders of
one hen under three lights, waiting for Stephen's word. Version 1's why: "First make, from hen.png" or "First make, from words: a rusty lantern".

### 9.2 The agreements screen, and Settings, Models (ui)

**The agreements screen** (decisions.md D29; `LicenceGate` in `main.tsx`, around the app). While `licences_due` lists any
model, it is the whole window, whatever the route. The app is not mounted behind it on the first pass, so no top bar,
drop target, picture or other command runs; the route stays in the address and an agent's show stays pending in the core,
so after Accept all the app goes on to it.

- A heading, one sentence, a list (what each model does in plain words, its name, its licence's name as a link; models
  under the same text share a row), one line naming the licences that limit use, and the only yellow button, **"Accept
  all"**. No checkboxes, no forced scrolling, no Decline.
- A link opens that licence in the same window: the bundled text word for word, its source page as an outside link, and
  Back (or Escape), which returns to the link.
- When a licence text changes or a model is added, the screen lists only that. If that happens while the app is open, a
  refused make or Settings finds it, and the screen comes in front of the app, which keeps its typed words.
- If the registry, the records or a text cannot be read: the reason and a plain "Try again".

**Settings** is a screen at `#settings`, opened by the top bar's Settings button, with one section now, **Models**, about
files only. Nothing else goes in it without a design pass.

- **Reached from the Make field:** a make whose models are missing is refused on the line under the top bar, naming them:
  "4 models to download first: TRELLIS.2, DINOv3, BiRefNet, Qwen-Image-Edit-2511 · Open Settings". It opens
  `#settings?need=trellis2,dinov3,birefnet,qwen-image-edit-2511` with the first one selected. The Make field
  keeps the dropped file or typed words, so pressing Make again later just works.
- **Layout** (same 10px frame as the light table): left column (about 240px, `nav` labelled "Models"), one row
  per registry model: name, what it is for, and its state in mono ("Not downloaded", "Not checked yet",
  "Checking 41%", "Downloading 1.2 GB of 2.6 GB", "Ready · found on this Mac", "Ready", "Failed: ..."). Arrow keys
  move, Enter selects.
- **Right panel:** the selected model's name, licence name and link, size, where the files are (`found_at`), one plain
  line on the licence, then the **full licence text** in a scroll area with soft edges (only where there is more).
- **Bottom bar of the panel** (docked, like the decision bar): the only yellow button on the screen, **"Download
  (607 MB)"** (or "Check the files on this Mac" when they are found there). While installing: an 8px dither progress bar
  (the pixel-loader's bar), mono "1.2 GB of 2.6 GB", and a plain "Cancel". Failed: the one-line message and a plain
  "Try again".
- No modal, no overlay on any 3D view, no checkbox wall.
- After all the needed models are ready, the line under the top bar reads "Models ready · Make again" (plain).

### 9.3 Generating state (ui)

Until a version has a model its tile shows the pixel grid with what is happening: the running step's own words
(`RunEvent::Detail.what`, so every `what` must read well to someone who does not code), and before it has said any, fixed
ones ("Drawing four views", "Building it in 3D"; `logic.ts`, `saying` and `doingWords`). Under them, when the step gives
them: how long this part has run, counted each second, with what it took in earlier makes ("4 min 12 s so far, usually 12
to 18 min"), and why the bar stands still. Words of another version or of the step before are dropped. A screen reader
hears only the fixed words, since the others can change every few seconds. When a `Detail` carries `image`, the
sheet shows (D17): on the left while there is one version, else in that tile. A step's `done` moves the one bar for the
whole make (`app/core/src/progress.rs`; decisions.md D30), sent as `overall` on `Progress` and `Detail` events and as
`done` in `making`. The step line's words are in `words.ts` (`stepWord`). When Concept was reused, the step line shows it
ticked at once. The Set
screen's **Sheets** tab shows each piece's newest `concept/sheet.png` with its flaws in words (it already
exists in design-ui.md; until now it said drawing is not in the flow).

### 9.4 Label fixes (core and ui)

1. **why.by**: `MakeRequest` gains `by: Option<String>` (default "you"), written to `why.by`. In `words.ts`,
   `noteLine` says `You said: ...` only when `why.by` is "you", else `<by> said: ...`; `whyText` already uses
   `by`. Test: an agent's note shows "Pipeline Lead said: Turn metal off ...". (Since decisions.md D26 the rows show
   no notes, so both functions are gone; `why.by` is still saved.)
2. **settings_change "from"**: the bad `"from": null` on the trial's Version 2 came from a hand-written
   version.json, not from the core. So agents get a core path: `MakeRequest` gains
   `changes: [{path, to, reason}]`. With `changes`, the core skips the note agent, runs them through
   `agent::parse_answer` against the merged settings (`flow.json` defaults plus the base version's own copy) and
   records `from` from that merge. Test: `metallic` with no override records `"from": "source"`. If `flow.json`
   cannot be read, the change is refused ("flow.json is missing"), never recorded as null.
   A `seed` or `shape_seed` in them (or in the note agent's answer) is then held to 1 to 2147483647 by the gate, before
   any folder exists. The note agent is told what the two do: a new `seed` is a new drawing and a new 3D shape, a new
   `shape_seed` alone keeps the drawing and builds only the 3D shape again. It is told never to change either (Try again
   picks new ones), as before it was told to change nothing a new drawing or 3D shape would fix: a note such as "the tail
   is missing" must not start a 3D build on its own. A change sent by the app or an agent may still set them.

3. **The picked texture size** (decisions.md D28): `MakeRequest` gains `size`, checked against `app/texture-size.json`
   before any folder exists. When it differs from the base version's it is recorded in `settings_change` with the reason
   "Texture size picked: 1024 px", and the version is made with or without a note. The note agent is told the size and
   that the person picked it; a `size` in its answer, or in `changes`, is left out. A size is in no reuse key (7.7), so
   the drawing, the mesh and the light estimate are reused and no model runs, as long as what they were made from has not
   changed since (the set's brief and the model files are in those keys, as for any remake).

Bridge: `make_version` already deserialises `MakeRequest`, so `by` and `changes` come through as JSON fields.

### 9.5 Contract and state ripples

No new version state: a make that needs models is refused before any folder exists. Files to touch:
`versions.rs` (`Why.by` source, unchanged shape), `make.rs` (`MakeRequest`, first settings, needs), `service.rs`
(commands, gate), `runner.rs` (`Detail`), `flow.rs`, `settings.rs`, `bin/bridge.rs` (commands, `model-event`,
`--allow-accept`), `src-tauri/src/lib.rs` (commands, events), `contract.ts`/`client.ts`/`types.ts` (types above,
`detail` run event, `model-event` channel), `words.ts`, `logic.ts` (step maps, `needsList`), `sets.rs` unchanged.

## 10. The two metal checkers: one rule

What happened on the trial's Version 1: `inspect.py` printed its passing-claim wording "nothing is metal (factor
1.0 times blue, at most 0.627)", but the claim had failed; `check_master.py` shows inspect's lines as
`inspect_metal` and demotes it to `warn`. Its own `[metal]` check said "100.0% of the map is metal" and failed.
Both test "metallic above 0", so there is no threshold dispute; the problem is two pieces of code, one of them
running only with `--roughness-map` and printing a misleading sentence.

**The rule (D4, lean PBR):** a texel is metal when `metallicFactor x blue / 255 > 0`. Zero is the only
non-metal value: any non-zero metallic visibly darkens a dielectric in every engine. With no metallic-roughness
texture, `metallicFactor` (absent means 1.0, per glTF) applies to the whole surface.

- New `stages/common/metal.py` (owner: generate-stage) with `metal_share(glb) -> {"share", "largest",
  "factor", "has_map"}` and `metal_line(r) -> str` ("metal on 100.0% of the map (largest 0.627, factor 1.0)" or
  "no metal").
- `inspect.py` always runs it (not only with `--roughness-map`) and prints `ok` for no metal, `warn` otherwise
  (inspect cannot see which parts are declared metal).
- `check_master.py` and `maps.py` use the same function for `[metal]` and `[metallic_factor]`, and drop the
  `inspect_metal` mapping. One sentence, one number, one place.

## 11. Who builds what

Each path has exactly one owner. Builders commit only their own paths, by name.

| Builder | Owns |
|---|---|
| **core** | `app/core/**` (incl. `src/bin/bridge.rs`, new `models.rs`, `licences.rs`, `install.rs`), `app/Cargo.toml`, `app/Cargo.lock`, `app/src-tauri/**`, `app/README.md`, `stages/models.json`, `tools/models/**` |
| **generate-stage** | `bin/make-asset`, `bin/build-trellis`, `bin/test`, `stages/flow.json`, `stages/generate/**`, `stages/common/**`, `stages/judge/inspect.py`, `stages/export/master/check_master.py`, `stages/export/master/maps.py`, `stages/export/master/tests/**`, `tests/**` |
| **concept-stage** | `stages/concept/**`, `requirements-concept.txt`, `bin/setup-concept` |
| **ui** | `app/src/**` (incl. `api/contract.ts`, `client.ts`, `types.ts`, `samples.ts`, kit, lab, screens), `app/package.json`, `app/bun.lock`, `docs/kit.md` |
| **docs** | `licences/**`, `NOTICE`, `README.md`, `CLAUDE.md` (section 3's DINOv3 bullet only), `docs/architecture.md`, `docs/roadmap.md`, `docs/design-ui.md`, `docs/carry-over.md` |

Not touched by anyone: `docs/decisions.md` (this spec makes build choices under D22; the Marigold accept
changes D21's condition, which the lead raises with Stephen), `docs/generator.md` (this file), `sculta/**`,
`examples/**`.

### 11.1 Frozen interfaces (build against fakes)

| Between | Interface | Fake to build against |
|---|---|---|
| generate-stage and concept-stage | `stages/concept/run.py` CLI (7.4), `OUT/concept/` layout and `concept.json` (8), check and `@progress` lines | generate-stage: its tests set `CONCEPT_PY` to a tiny script that takes the 7.4 flags and writes a synthetic sheet, views and `concept.json`. concept-stage: runs its own `run.py` directly |
| generate-stage and core | `make-asset` flags (`--reuse-from`), the 15 step names, `@progress` format, the environment (7.2), the check-line format `  ok|warn|FAIL  [tag] text` | core: the fake `make-asset` shell script in `make.rs` tests, extended to print `@progress` and record `--reuse-from` |
| core and ui | commands, `ModelView`, `MakeFromFile.needs`, `model-event`, `RunEvent::Detail`, `MakeRequest.by/changes` (5.5, 7.9, 9.4) | ui: `samples.ts` fixtures and the lab |
| core and docs | `licences/<file>` bytes with the sha256 in 3.5 | core: test fixtures with their own hashes; one test (skipped when `licences/` is absent) checks the real files against `stages/models.json` |
| generate-stage and the GGUF files | `trellis-cli` flags (7.5), output names (`<out>_cutout.png`, `<out>_cutout_v<i>.png`) | a fake `trellis-cli` shell script that records its arguments and writes a small GLB and cut-outs |

Step names: `concept`, `generate`, `source`. Event names: `run-event` (with `kind: "detail"`), `version-event`,
`show`, `model-event`. Env names: as in 7.2. Settings file names: `licences-accepted.json`,
`models-installed.json`.

## 12. Tests, and what the proof run must show

Hard rules for every builder: never write the real app settings or a real accept record; never launch the app
window (dev bridge and headless Chrome only); model runs only where listed below, each after
`memory_pressure | tail -1` shows at least 40% free (re-check every 60 s while it does not) and under
`/usr/bin/lockf -k <pipeline-assets>/gen/model.lock`, measured with `/usr/bin/time -l`; kill by pid only.

**core** (cargo tests, scratch folders, no network beyond one small real file):
registry parse and rule checks (ids, folders, every licence file hash when `licences/` exists); accept all refuses a
wrong, stale or unknown line with nothing written, and starts no download; a changed registry hash invalidates a record; `save_settings` never touches the record file;
bridge refuses `accept_licences` without `--allow-accept` and refuses `--allow-accept` on the real settings path;
download from a local `tiny_http` server: full, resumed after a cut (`206`), restarted on `200`, hash mismatch
deletes the part, cancel keeps the part, one install at a time; adoption from `model_search` and a fake HF cache
layout, a wrong-hash candidate ignored, strays hard-linked into one root; size/mtime change triggers a re-hash;
gate: `start_make_from_file` with needs creates no folder, `make_version`, `run` and `plan` refuse, `install_models`
refuses without accept; first settings for a picture and for words (nonzero seed, `metallic` 0, `ground` true,
`unspill` 0, `match` 1, `delight` by the Marigold rule, `reference` copied byte for byte); `--reuse-from` passed;
`@progress` becomes `Detail`; `step_from_line` for the three new steps; `MakeRequest.changes` records
`from: "source"` for `metallic`; `by` lands in `why.by`. One real fetch of `ilintar/trellis2-gguf`
`README.md` at the pinned revision (675 bytes, sha256 `82ec95a68b49648749fecacba7cf425b055373771b74970c318fa704c9a29511`).

**generate-stage** (pytest, `bin/test`): fake `trellis-cli` records the exact command (views and azimuths
`front:0 left:90 back:180 right:270`, `--seed`, `--faces 190000`, `--res 1024`, `--webp off`,
`--bg-removal threshold`; the cut call with `--bg-only --bg-removal birefnet`); clean on a synthetic blue square
with a soft magenta fringe leaves no fringe colour and hard alpha; source check on synthetic meshes (a card fails
flat; a block animal with the real fault's sheet FAILs against its drawn views and warns without them; a sheet far larger
than a chair FAILs, a sign, flag or sail drawn at half size does not; eleven block props
pass alone, dropped and drawn; a sheet wholly inside a box, a closed box and a sphere pass; facing with the side views
swapped, both drawn facing one way through the real concept step, a subject alike front and back, a stretched mesh);
hen-gated (skips without `PIPELINE_ASSETS`): the flat-card output fails `flat`, the good 190k output passes both,
and grounding moves the good one up 0.408; the random-seed output (the real sheet) warns alone and FAILs against the proof's drawn
views of the same hen; a dropped model with a
FAIL-level ratio prints `warn`, not `FAIL`; reuse: same key links the folder,
a changed `seed` or brief does not, a changed `relief` does; the shared metal rule on the existing master test
GLBs plus a TRELLIS-like 51%-metal GLB (inspect `warn`, check_master FAIL, same sentence); the existing suites
(`tests/test_flow.py`, master, exporters) still pass, and the hen still reproduces byte for byte (true then; since 2026-12-15 its UVs differ, section 13).
**Model runs allowed:** one `trellis-cli --bg-only --bg-removal birefnet` on one picture, to learn whether
BiRefNet runs on Metal, on the CPU, or not at all (report time and peak memory).

**concept-stage** (pytest with a stub drawer selected by `CONCEPT_DRAWER=stub`, which paints a known synthetic
sheet): prompt has the brief, the side-panel wording, the grey colour and never "magenta"; split on a grey ground
in grid and quarters; each flaw fires on a crafted sheet; seeds repeat; a failing side view is left out; a
failing front fails; `concept.json` matches section 8. **Model runs allowed:** one sheet from words (Qwen-Image-2512)
and one from the hen picture (Qwen-Image-Edit-2511), each the first time (8-bit copy saved) and once warm; report
time and peak memory.

**ui** (bun vitest, lab pages, headless Chrome against a bridge with scratch settings): `noteLine` with `by` (gone since D26);
step groups and status words; `needsList` item for waiting licences; Settings models list in every state
(lab page per new part, bencho `search_blocks`/`get_block` first for each, UI SDK behaviour); the licence panel
with a long text and soft edges; one yellow button per screen; the pixel-loader in the now tile with a sheet
image; screenshots of each in the PR.

**generate-stage also:** `bin/test` gains the `stages/generate` and `stages/concept` test folders.

**docs**: every `licences/` file hashes to section 3.5; NOTICE names trellis.cpp, ggml, the GGUF conversion,
DINOv3's terms (section 4), BiRefNet, Qwen and the Lightning LoRAs, mflux, `ureq`, `sha2`, and the Open RAIL++-M
restrictions; `CLAUDE.md` section 3, architecture.md Stages 1 and 2, roadmap M8 and the open-questions table,
design-ui.md Settings and Make field match this spec. No hen pictures, no absolute user paths.

### The proof run (after all five land; the lead or a proof agent runs it)

In a scratch settings folder and a scratch set folder inside `pipeline-assets` (never the repo), with the dev
bridge started with `--allow-accept` on the scratch settings, `model_search` listing the trellis.cpp checkout's
`models/` folder and the existing Marigold folder:

1. Words in the Make field are refused with `needs`; no folder appears.
2. `list_models` shows all six; accepting the needed ones in scratch and `install_models` **adopt** the 15 GB GGUF
   set and the Qwen cache by hash, with `model-event` progress, downloading nothing large.
3. The hen picture makes Version 1: concept (picture route), generate (four views), source, the whole flow, every
   check `ok` (no `metal` FAIL), the model standing on y = 0. Recorded: which way the beak points (the
   source step now turns it, section 7.6), for this route and the next, time and peak memory of
   the Qwen step and the trellis step, the seed, the face count.
4. The same picture with `"concept": 0` (escape hatch) as Version 2, for a four-view against one-view comparison
   on the PSX judge sheets under the same three lights (CLAUDE.md section 8).
5. A relief note as Version 3 reuses Concept and Generate (log says reused, no model ran, files are hard links).
6. A `make_version` with `by: "Pipeline Lead"` and `changes: [{path: "metallic", to: 0, ...}]` shows "Pipeline
   Lead said: ..." and "metallic source to 0" in the versions column (headless Chrome screenshot). Since D26 the rows show pictures, not this text.
7. Screenshots: the agreements screen and Settings for DINOv3, a download in progress (the README fetch is enough), the
   Generating state with the sheet.

**The agreements screen** is proved by `app/scripts/prove-agreements.ts` on scratch settings, a scratch checkout copy and
a download server that must hear nothing (decisions.md D29, 2026-12-16).

**Ran on 2026-12-13.** Numbers in section 2. Step 3 made a hen with one failed check (five loose pieces, since fixed in
`sculta reduce`); Version 2 is the same source with no check failed. Step 4 (four views against one) was run later on the cleaned views (section 2).

Still untested: a quiet machine, Qwen download times, and why some meshes come out turned. The flat, sheet and
proportion limits have met one real generated hard-surface prop, the cart of section 13, which passes all three (block-built ones
pass too); a false alarm can be turned off (`sheet_share` null turns it off).

## 13. Cutting a generated mesh down (`sculta reduce`)

**What went wrong, 2026-12-14.** A milk cart made from words (170,564 triangles: an open barrel on two spoked wheels) came out of
`sculta reduce` as shards, after 84 minutes. The mesh was good. A generated mesh holds layers no one sees (here 1.76 times the area of its
outer skin), joined through pinholes, and our reducer handled those badly:

- filling narrow dents shrank cavities and tunnels to points, whose triangles stayed and ate the budget;
- a refused edge came back twice for each change near it, so the work doubled over and over;
- looser guards were allowed only once nothing else was left, so wheels were crushed while crevices kept their triangles;
- closing small tunnels also cut spokes, which are handles just as tunnels are, and the cut ends then ran through each other.

**What it does now.** Surface that sees under 3% of the sky is taken out first (`--hidden`, 0 turns it off). Cavities and tunnels narrower than
a dent are cut out and closed, unless that would part something larger than a dent from the body (a tail feather hung on by a pocket). An edge is
in the queue once. A collapse that needs looser guards goes ahead where it is 30 times cheaper than one that does not. A small ring with the body
inside it is a spoke and is never cut. `--steps DIR` saves the mesh after each pass.

Shared outline with the dense mesh (both outlines over either, 26 directions; 1 is the same), measured 2026-12-15:

| Mesh | Triangles | Before: mean (worst) | Now: mean (worst) |
|---|---|---|---|
| cart | 1,107 asked | 0.738 (0.644), 927 made | 0.982 (0.971) |
| cart | 2,000 | not run | 0.989 (0.985) |
| cart | 3,000 | not run | 0.992 (0.988) |
| first hen | 1,107 asked | 0.987 (0.981) | 0.987 (0.984) |
| TRELLIS.2 hens (four) | 1,107 asked | 0.981 to 0.984 | 0.984 to 0.991 |

Every one of these cuts is one closed piece, unwraps, bakes and passes `judge/inspect.py`. The cart takes about a minute on the M5 Max, the hens 17 s
to a minute, with light other load.

**Loose specks.** The chair and the fence of the Limits below came out in four and three pieces: specks already loose in the
input, 1.0% to 2.3% of the diagonal long, just over the 1% crumb size, each ending as four triangles in the air. A loose piece
of the input now goes too when it is under 2.5% long, shares no vertex with anything, has no point further than 1.25% from
the body, and all such pieces together hold under 1% of the surface. Both now cut to one piece, and the run prints how many went and how long the largest was. Nothing is dropped after the
collapse, so a part that the reducer itself cuts loose still shows and fails the check. Tested to stay: a bead hanging clear, a 3% ring and boss on the body, a lantern, a loose
wheel, a bucket's handle, and 120 studs on one ball. The cart, a hen, the tree, the lantern, the ladder, the bucket and a fence of separate parts cut to the same bytes as before.
A single real part under 2.5% that lies flat on the body, such as one rivet modelled on its own, goes; its colour is still in the paint.

**Separate parts.** A five-bar gate made from words has a latch post that touches nothing, so its cut has two pieces and the one-piece check
stopped the make. `inspect.py --source` (which `make-asset` passes) now asks the dense source: a piece that was already separate there is a part
(`stages/common/pieces.py`). One that was joined there was cut loose and still fails, as does any piece under 2% of the surface.

**How many triangles.** At 1,107 the cart has all its parts, but the barrel's mouth has corners and the spokes are uneven. At 2,000 the spokes are even and the mouth nearly round. 3,000 adds the hoops as
shape, which the paint shows anyway. The default is unchanged: how many triangles each kind of asset gets is still open.

**Round parts** (2026-12-18). The truck's wheels came out as lumpy crystals at 1,106 and at 2,000 triangles: the collapse
spends triangles by error, so a wheel's rim kept uneven corners and its face, a hub sunk into a bulged tyre, became a lopsided
pyramid. `sculta reduce` now finds round parts before the weights are taken and gives each of them even sides:

- **Found** where the normals of a band of surface meet one axis parallel to one of the box's three axes (each vertex votes
  along its normal for a centre and radius; votes from one side only, as on a flat side, count for nothing). A part is
  kept when that band goes at least three quarters of the way round, stays within 3% of its radius of the circle and
  within 8% of the same radius along the part, is mostly square to the axis over at least 0.3 of its radius, has a radius
  of 2% to 30% of the diagonal, and has a flat end (a wheel's face: surface facing along the axis over a third of the disc)
  or is at least its radius long (a post). A ball, a leg that tapers and a part at a slant are not found.
- **Made even:** every vertex near the part moves in or out from the axis onto the N-sided shape through its own distance
  from it, so the profile along the axis stays and only the circle becomes a polygon, one side flat at the bottom (on an
  upright part, one facing the front). A flat end is drawn out to one plane, a sunk hub or a proud cap too; nothing passes
  anything else along the axis, so nothing folds. The edge of the region is feathered. Everything inside that region
  moves with the part, not only the part: within 1.2 radii of the axis and 0.15 radii past its ends, vertices go onto the
  polygon (a few percent of the radius at most), and within 1.05 radii, anything standing up to a quarter of a radius
  proud of a flat end is pressed onto it. A fender lip or a bracket there would be squashed and nothing reports it; on
  the truck the arches look unchanged.
- **An end something goes on from is left as it is:** where surface inside the radius carries on past the end (from 0.4 to
  1.2 radii beyond it, over a tenth of the disc's area: an axle, the body, a frame), that end is not flattened. The
  truck's inner wheel faces meet the axle and the body: flattening them pressed what stands past them onto them and drew
  part of the hubs' pits towards them, and the cut at 2,000 had 12 crossing triangles and a slit across a wheel face;
  leaving those ends as they are removed both. The report counts such ends (`held_ends`) and
  the run line says "one end left as it was".
- **Kept:** the part's surface weighs 4 times as much in the collapse, so its corners are the last to go.
- **How many sides:** as many (8 to 16) as keep each side's middle within `--round` (0.0034 of the diagonal, at 1,000
  triangles; wider at fewer, by the square root) of the circle: the truck's wheels (radius 7% of the diagonal) get 12 at
  2,000 and 10 at 1,107. Round parts may take at most a quarter of the budget, the biggest first. `--round 0` turns it off.
  The report lists each part (`round_parts`) and the run prints a line for it.
- **The bake** still reads the round paint, so the tyre's tread and the hub's detail are in the maps. The refinement after
  the collapse fits the cut to the flattened, many-sided surface, not to the round one the bake reads.

Measured on the truck's Version 2 source (the reducer alone, then make-asset from the reduce step on a copy):

| Truck | Sides per wheel (of the outer face's rim) | Largest gap between corners | Face flat (share of the disc) | Shared outline, mean (worst) |
|---|---|---|---|---|
| 2,000 before | 11, 12, 9, 13, uneven | 50 to 86 degrees | 27% to 52% | 0.993 (0.991) |
| 2,000 with inner faces flattened (first try) | 11, 10, 11, 11 of 12 asked | 47 to 54 degrees | 93% to 97% | 0.990 (0.984) |
| 2,000 now | 12, 10, 10, 11 of 12 asked | 44 to 57 degrees | 87% to 100% | 0.990 (0.986) |
| 1,107 before | 8, 9, 9, 8, uneven | 53 to 94 degrees | 26% to 56% | 0.989 (0.982) |
| 1,107 with inner faces flattened (first try) | 8, 8, 9, 8 of 10 asked | 55 to 70 degrees | 94% to 97% | 0.986 (0.981) |
| 1,107 now | 9, 8, 9, 9 of 10 asked | 47 to 70 degrees | 70% to 96% | 0.985 (0.980) |

Fewer corners than asked: the collapse still merges one or two neighbours on some wheels. The outline loses a little: the wheels' triangles come from the
body, and a polygon is not the circle. The outer faces are only the outer ones now (flat share of the outer disc); the
inner ones meet the axle and are left. Through make-asset all runs end with 88 checks ok, the same one warn (roughness
spread) and none failed. The hen, the first four-view dog, the cart (2,000), the gate, the oak (3,000), the trash can, the
bench and the street lamp have no round part found and cut to the same bytes as before. Not found, and so not changed: the
cart's spoked wheels (their rims are thin rings) and the trash can. Self-crossing triangles in the truck's cut (the run
line's "crossing triangles"): 0 before, 12 with the inner faces flattened, 0 now at 2,000; at 1,107 4 before (3 at a wheel),
0, and 4 now (all on the body behind the back wheel, none at a wheel). Nothing downstream checks them. In the dense mesh the
rounding adds some where the outer face's rim is drawn flat (152 in the wheels before, 188 after; the collapse leaves none
of them at 2,000). **Not done:** at 1,107 the front left wheel's outer face has a crease from the hub to the rim, where
the hub's sunk pit closes, and the faces are less flat than in the first try; at 2,000 the front hubs keep a small pit. Only the truck has round parts found, so it is the only
evidence for all of this.

**Rings of edges where an animal bends** (2026-12-28, decisions.md D68; setting `joint_rings`, on by default, 0 for off). For kind `animal`, make-asset cuts as before, reads the joints off that cut
(`stages/edit/bends.py`, `maps/rings.json`) and runs `sculta reduce` again with `--rings`: each ring is a plane in which a loop of edges is cut into the
cleaned dense mesh and then kept, with at least six sides, while everything else is reduced to the same total. The report's `rings` says how many sides each
kept, or why it was not made. No certain joints, a model that does not face +z, a second cut that lost a quarter of its rings or came out with more open,
crowded or crossing edges: the first cut stays, byte for byte, and a `[rings]` line in the log says which. Every other kind is cut once, as before. An older `sculta` has no
`--rings`: it refuses, and the first cut stays. The reduce step of an animal takes about twice as long. `SCULTA_THREADS` limits the threads sculta uses.

**An older `sculta` still does the old thing.** The app's `sculta` setting (`SCULTA` for make-asset) wins over the checkout's `target/release/sculta`. If it points at a build from before
this change, a make runs the old reducer and nothing says so: `sculta reduce --help` lists `--hidden` in a new build. Clear the setting to use the checkout's.

**Through the app.** Two more versions of the cart, from the drawing and mesh it already had (both reused, nothing drawn or built again), ran to engine files:
1,106 and 2,000 triangles, each 97 checks ok, 3 warnings, none failed. The warnings are about the source: grey left on the cut edges of two views, and "facing
unclear", which was a false alarm (the open end and the shaft face +z, as drawn). Delight ran again each time, to the same bytes; it is reused since (7.7).

**What limits the cart now is the texture.** At 256 px the thin dark seams between planks bake as a woven zig-zag where a chart lies at an angle to them. At 512 px, on the
same 2,000 triangles, most of them read as planks again. The size is a pick now, and new assets start at 512 px (decisions.md D28).

**Painted lines follow the pixels** (2026-12-15). `sculta unwrap` turned each chart to its tightest box plus 16 free turns, so a plank's dark seam met the pixel grid at any
angle and baked as a saw. make-asset now hands unwrap the paint the bake reads (`--lines PAINT --ray RAY`). Unwrap looks the paint up as the bake does, at half a texel,
measures which way its lines run on each flattened chart, and turns the chart so they lie along the pixels; after that only quarter turns are tried. A chart counts as
having lines when at least 24% of its change of colour runs within 5 degrees of one direction or across it (even noise: 12%).
The layout without the paint is made first and is the floor: the lined-up one may not leave more triangles without a texel and may cost at most 3% of the texel density,
and the faintest charts go back to free turns until that holds. Without `--lines` the output is byte for byte what it was. With it, `cut_uv.glb` and all
that is baked on it differ from what older makes of the same asset wrote; the paint and `cut.glb` do not.

| At its own size | Charts lined up (surface) | Painted edges within 5 degrees of the grid | Texels per metre | Triangles without a texel |
|---|---|---|---|---|
| Cart, 512 px | 48 of 65 (93%) | 13% to 44% | 223.6 to 222.0 | 0 and 0 |
| Gate, 512 px | 20 of 22 (99%) | 14% to 61% | 319.3 to 328.2 | 0 and 0 |
| Hen, 256 px | 7 of 38 (21%) | 10% to 13% | 142.0 to 142.7 | 0 and 0 |

`maps/unwrap.json` holds this under `lines`, with every chart's strength and what became of it. It takes about 1.2 to 1.6 times as long (on a busy M5 Max: cart 48 to 57 s, gate 25 to 40 s,
hen 5 to 6.5 s). What it can't mend: lines that bend within one chart, such as a barrel's rim or a wheel's tyre, still step.
Nor lines that run at a slant to a long straight-sided chart: tilted, it packs badly, so where that would cost over 3% it is let go (a test box with stripes at 31 degrees keeps none).
The app's Reduce stage, run alone before the paint is cleaned, reads the paint as it came. An older `sculta` refuses `--lines` and the make stops there.

**Tried and left out:** rebuilding one outer skin on a grid first, then reducing that. It also gives a good cart and fewer crossings, but at every count its outline
was a little worse and its spokes rougher, also when its skin was fed to the reducer above.

**Limits.** The 3% and the 30 times were set on one cart and a few hens. A fence, a ladder, a chair, a lantern, a bucket and a bare tree built in
code (112,000 to 165,000 triangles) cut at 500 to 1,107 triangles to one closed piece each, but for the bucket: its handle touches nothing, stays as a second piece and
failed the one-piece check of `judge/inspect.py` until 2026-12-15. Generated
ones, thin sheets and leaves are untested. The printed sliver count is high on straight rails and legs (258 of the chair's 600 triangles): they need long thin triangles, so there it is not damage. A gap narrower than a dent (3% of the diagonal),
such as where spokes meet the hub, closes on purpose.
