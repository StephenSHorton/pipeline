# Decisions

The decision log for Pipeline. Newest entries go at the bottom of each dated section. To change a decision,
add a new dated entry that names the one it replaces; don't edit old entries.

Where any other doc, report or code comment disagrees with this file, this file wins.

Terms used below:

- **Pipeline**: this product and repo, [github.com/StephenSHorton/pipeline](https://github.com/StephenSHorton/pipeline).
- **pipeline-legacy**: the previous implementation, [github.com/StephenSHorton/pipeline-legacy](https://github.com/StephenSHorton/pipeline-legacy)
  (archived, read-only). Its files are cited as `pipeline-legacy:<path>`.
- **sculta**: a headless polygon-mesh modelling engine in Rust, [github.com/wrong-nebula/sculta](https://github.com/wrong-nebula/sculta).
  It is Forma renamed.
- **The hen**: pipeline-legacy's best result so far, output folder `out/a-ps1-style-graphics-of-a-chicken-2`.
- **bencho**: a library of React UI blocks reached through the bencho MCP. **UI SDK**: the `@ui-sdk/react`
  component package that supplies UI behaviour.

## 2026-12-12 (Stephen)

### D1. Fresh repo; the product keeps the name Pipeline

- **Decision:** Pipeline is rebuilt from scratch in a new public repo, github.com/StephenSHorton/pipeline.
  The old repo is renamed github.com/StephenSHorton/pipeline-legacy and archived read-only.
- **Reason:** Stephen chose a fresh repo over reworking the old one.
- **Rules out:** continuing in the old repo; carrying its architecture over wholesale. Parts are ported by
  reading and re-writing only what [carry-over.md](carry-over.md) lists.

### D2. Licence: GPL-3.0-or-later from the first commit

- **Decision:** the repo's code is GPL-3.0-or-later. Assets that Pipeline outputs are not GPL. Model weights
  keep their own licences.
- **Reason:** so upstream sculta, which was GPL-3.0-or-later when this was decided (MIT again since v0.6.0, see the
  supporting fact under Corrections), can be used and merged freely.
- **Rules out:** a permissive (MIT/Apache) licence for this repo; any code under a GPL-incompatible licence;
  any non-commercial (for example CC BY-NC) code in the build.

### D3. The core bet: PSX assets that read as high fidelity

- **Decision:** make PSX-looking assets (low-poly, pixel textures) under modern lighting that read as high
  fidelity. Generate a dense source, reduce it to a PSX budget that keeps the silhouette, bake lean PBR maps,
  and judge in the PSX look. Faceting, dither and colour depth are look settings to tune, not fixed PS1 rules.
- **Reason:** the detail lives in the dense mesh and the bake carries it onto the low-poly cut; the hen shows
  that silhouette plus pixel albedo already carry an asset (rebuild design page).
- **Rules out:** chasing generator fidelity; shipping the dense mesh; strict PS1 emulation as the only output
  (as `pipeline-legacy:scripts/psx_lowpoly.py` does today; its rebake-from-finished-model idea is kept).

### D4. Lean PBR

- **Decision:** the map set is albedo with lighting removed, roughness, a small normal map and AO. Metallic only
  on metal. No IOR or specular.
- **Reason:** not recorded beyond the bet itself. The hen's defects that this targets: highlights baked into
  the albedo, one sheen everywhere, no relief.
- **Rules out:** IOR and specular maps; the hard-coded metallic 0 / roughness 1 in
  `pipeline-legacy:scripts/reduce_mesh.py`, `scripts/psx_lowpoly.py`, `scripts/stylize_pixel.py`,
  `scripts/workbench/mesher.py` and `scripts/forma_build.py` (each sets `metallicFactor` 0.0 and
  `roughnessFactor` 1.0; checked against pipeline-legacy main).

### D5. Mac-first

- **Decision:** every stage runs on the M5 Max (128 GB unified memory). The Windows PC (Nvidia) may become an
  optional worker later.
- **Reason:** not recorded in the decisions; the build moves to the Mac (see D11).
- **Rules out:** any dependency on CUDA-only code; any stage that needs the PC.

### D6. sculta is the 3D core, forked

- **Decision:** sculta is the headless 3D core. Fork it and add what it lacks, the bake first. Blender's source
  (GPL-2.0-or-later) is a usable reference.
- **Reason:** pipeline-legacy already ships an MIT fork of it (`pipeline-legacy:forma/`, Forma v0.4.1 at commit
  53bfeb4, version `0.4.1-pipeline.1` in `pipeline-legacy:forma/Cargo.toml`); D2 now allows taking upstream
  again.
- **Rules out:** building the core on headless Blender. (A user-installed Blender may still be called for single
  steps, see correction C1 and the open FBX question.)

### D7. Export: one master GLB, then one exporter per engine

- **Decision:** one engine-neutral master GLB, then an exporter each for s&box, Unreal and Roblox.
- **Reason:** not recorded beyond "any engine" (rebuild design page).
- **Rules out:** an engine-specific master format; a single engine target.

### D8. UI look: "Dither", not shared with Hearth

- **Decision:** the UI look is "Dither" (see [design-ui.md](design-ui.md)): graphite, one acid-yellow accent,
  ordered-dither fills instead of gradients, mono numbers. It is deliberately not shared with Hearth's redesign
  (ember on obsidian). Only the foundation is shared: UI SDK, bencho and interaction patterns.
- **Reason:** Stephen chose it; Pipeline has its own look on purpose.
- **Rules out:** reusing Hearth's tokens or look.

### D9. UI hard rules: bencho first, UI SDK always

- **Decision:** every component starts from the bencho MCP (`search_blocks`, then `get_block`, before
  building). Everything is converted to the UI SDK (`@ui-sdk/react`): behaviour from the UI SDK, look from the
  bencho source restyled to the Dither tokens. Display-only pieces may skip the UI SDK, each named in
  [kit.md](kit.md).
- **Reason:** not recorded beyond the design doc, which says the two rules are hard, for every agent and every
  screen.
- **Rules out:** shadcn, Base UI and Astryx (pipeline-legacy's app used shadcn + Base UI); hand-rolled parts
  where bencho has a block; bencho blocks landing with their own hand-made behaviour.

### D10. First proof asset: the hen, in two separate proofs

- **Decision:** the first proof is the hen (pipeline-legacy `out/a-ps1-style-graphics-of-a-chicken-2`, on the
  Mac; not in git, and not verified when these docs were written on 2026-12-12 from the PC).
  - **Proof A:** today's Hunyuan dense mesh through only the new reduce and bake.
  - **Proof B** (separate step): a TRELLIS.2 source.
- **Reason:** it is today's best result and has four named defects (highlights baked into the albedo, one sheen
  everywhere, no relief, magenta key-colour bleed at the tail). Splitting A and B lets each change be judged on
  its own.
- **Rules out:** changing the generator and the reduce/bake in the same step; judging on a new asset first.

### D11. The build moves to the Mac through Hearth cards

- **Decision:** once the repo is set up, work moves to the Mac (Macbook Lead) through Hearth cards in the
  Horton Software org.
- **Reason:** not recorded. It follows the Mac-first decision (D5).
- **Rules out:** nothing stated. (The PC may still become an optional worker later, per D5.)

### From the rebuild design page (same date)

These follow from the decisions above and the corrections below.

- **D12. Hunyuan is opt-in, not the default generator.** Reason: its licence terms (C5). Rules out Hunyuan as
  the default; it may stay as an explicit opt-in documented in [NOTICE](../NOTICE).
- **D13. No non-commercial code in the build.** Example: trellis-mac's RMBG-2.0 (CC BY-NC) is swapped for
  BiRefNet (MIT). Reason: D2 and C6.
- **D14. Delighting moves to 3D.** `pipeline-legacy:scripts/delight.py` is 2D-only and can't tell shade from
  dark material (the cow, the melon). The replacement renders views, splits light from colour and fuses them
  with the view selection from `pipeline-legacy:scripts/seam_bake.py`. Rules out 2D-only delighting.

## 2026-12-13 (Stephen)

### D15. The desktop app is built on Tauri 2

- **Decision:** the app shell is Tauri 2 (Rust), with the React UI from the M12 kit as its web front end
  (roadmap M13).
- **Reason:** Stephen already ships Hearth's app shell and Irori on Tauri, so signing and updates are known
  ground; and the shell shares Rust with the sculta fork, so the app can call the 3D core directly. The Python
  model steps run as child processes the shell starts and watches.
- **Rules out:** Go + Wails v3 (pipeline-legacy's shell, still alpha) and Electrobun. pipeline-legacy's Go
  desktop code does not carry over.

### D16. The app is a light table of versions, not a walk through stages

- **Decision:** the Workbench is rebuilt as the "Light Table" layout from the 2026-12-13 UX round (concept C
  with parts of A and B; spec in [design-ui.md](design-ui.md), "Workbench"). The main screen shows one asset as
  two versions side by side, live, under one shared camera, light and turn. Versions run down the left, each
  saying why it exists. One decision bar runs across the bottom: a note, "Make Version N+1 from this note", and
  "Accept Version N". A make runs every step by itself; stages are never tabs.
- **Reason:** Stephen, 2026-12-13: the old app "had a weird layout for controls and user experience", and the
  rebuild should be designed from how the work goes, not from the old app. The planned Workbench (stage tabs,
  inspector, floating toolbar, Run and Next in two places) repeated the old app's one-stage-at-a-time model.
  The round's notes and mock-ups are outside the repo (they show the hen).
- **Rules out:** the six-stage picker, the stage inspector and the floating viewport toolbar on the main path;
  a separate "desk" home; more than one make at a time.

### D17. A make does not wait for the drawing to be approved

- **Decision:** once a make starts it carries on into 3D. The drawing shows as soon as it exists, with Stop and
  "Redraw with this note" beside it.
- **Reason:** one visit per asset instead of two. **Rules out:** a hold after the drawing by default.

### D18. Each set has a written style brief, in plain text

- **Decision:** a set may carry a short written brief (for example "1930s harbour town, chipped green-black
  paint") that every drawing in the set is made from. Text only: no palette swatches, no colour pickers.
- **Reason:** so a set's pieces match. This **reverses** Stephen's earlier ruling in the old app that projects
  only group assets; he agreed to the reversal on 2026-12-13.

### D19. The app opens by itself when an agent shows Stephen a model

- **Decision:** an agent can ask the app to show an asset with two named versions side by side, and the app
  comes forward with them. If Stephen is typing a note at that moment, the request waits as one line in the top
  bar with a "Show me" button.
- **Reason:** Stephen expects to be shown models in Pipeline, not sent image paths. This is what the app does
  for him; it does not let build agents launch the app on his Mac while they test.

### D20. Versions are kept on disk; a note becomes the next version through an agent

- **Decision:** every make writes a new version inside the asset's own folder (`takes/<n>/` on disk; the app
  always says "Version N", never "take"). A version holds the note or reason it was made for, the settings it
  ran with, and its own outputs, so any two can be loaded side by side. Nothing overwrites an earlier version.
  "Make Version N+1 from this note" saves the note on the new version and hands it to an agent (by default the
  local Claude Code), which reads the note and the asset's settings and writes the settings change with a
  one-line reason. The app shows that change on the version before the run starts. With no agent set up, the
  version waits as "Waiting for an agent to read your note".
- **Reason:** today `make-asset` overwrites `out/`, so there is nothing to compare. A note in plain words can't
  be mapped to settings by fixed rules without guessing; an agent reading it can say what it changed and why.
- **Limit, since lifted:** when this was written the app could not draw or generate, so a note could change only
  the cut, the bake and the exports. D22 added both steps; the Make field now also takes a picture or words.

### D21. Models dropped into the Make field are delighted

- **Decision:** a dense model dropped into the Make field gets `"delight": 1` in its first settings, when the
  Marigold weights are set up (MARIGOLD_PY and MARIGOLD_MODELS in the app settings). The app setting
  `delight_dropped: false` turns this off. Assets made by hand keep flow.json's default (off).
- **Reason:** Stephen, 2026-12-13, agreeing with my pick: without it every dropped model fails check_master's
  `[delit]` check. Fetching the weights yourself stays the opt-in (NOTICE). Watch for colour shifts like the
  pink pig's red throat; the note path can turn it down per asset.

### D22. TRELLIS.2 through trellis.cpp is the default generator, behind a DINOv3 accept step

- **Decision:** the default picture-to-3D generator is TRELLIS.2 run by
  [trellis.cpp](https://github.com/pwilkin/trellis.cpp) (MIT, C++/GGML on Metal, no Python). Before the first
  generation the app shows each model licence it needs (DINOv3 under Meta's DINOv3 License; TRELLIS.2 and
  BiRefNet under MIT) and downloads the weights only after the user accepts. Agents never accept for anyone.
  Background removal is BiRefNet (MIT), never RMBG-2.0. Tencent Hunyuan stays an opt-in for users who turn it on
  (C5).
- **Reason:** Stephen, 2026-12-13, agreeing with my pick after the hen trial on the M5 Max: trellis.cpp made a
  cleaner, whiter hen than the accepted Hunyuan hen at about 5 GB peak memory (trellis-mac, the PyTorch port,
  peaked at 22 GB and painted it yellow). Pipeline is Mac-only; Microsoft's own TRELLIS.2 needs Nvidia.
  Changing Pipeline's licence would not change DINOv3's terms, so the answer is to let each user accept them.
- **Measured on the M5 Max, busy machine:** about 8.5 minutes to generate (1024 cascade, 4.98 GB peak), plus
  about 21 minutes for the make with delight. Not measured on a quiet machine.
- **Needed in the make, found in the trial:** clean a soft alpha edge before generating (the raw hen cutout gave
  a flat card or a sheet through the middle on both ports); cap the generator at 190,000 faces (sculta imports at
  most 200,000); metallic 0 for generated assets (TRELLIS.2 paints about half metal everywhere); stand the model
  on the ground; fail a flat output instead of baking it.
- **Rules out:** trellis-mac (stale since April, 22 GB, RMBG-2.0 by default), and any path that downloads
  RMBG-2.0 or nvdiffrast.
- **As built** (the accept itself replaced by D29): every model in `stages/models.json` needs its own accept, the MIT and Apache ones included. That
  covers Marigold too, so D21's delight runs only once Marigold's licence is accepted. Generated assets start at
  `"delight": 0.5` (the lead's pick, not yet Stephen's ruling), because full strength washed out the hen's grey
  tail.

## 2026-12-15 (Stephen)

### D23. The cart made from words is the direction to keep going

- **Decision:** keep building on this flow: words, four drawn views, TRELLIS.2, then our own cut and bake. The
  wooden barrel cart is the proof, and its 2,000-triangle version is the better one.
- **Reason:** Stephen, 2026-12-15, comparing the 1,106- and 2,000-triangle versions in the app: "It's so good
  [...] it just ended up so much better [...] let's keep going this direction".
- **Not decided by this:** a default triangle count for every prop. flow.json's default stays; the cart's 2,000
  is that version's own setting. The texture size is D24.

### D24. The cart at 512 px and the five-bar gate are good

- **Decision:** the cart's 512 px version (2,000 triangles) is the one to keep over the same model at 256 px, and
  the five-bar gate (1,106 triangles, 512 px) is good as made.
- **Reason:** Stephen, 2026-12-15, on the cart: "it just keeps getting more and more fidelity it looks great in
  v7". On the gate: "Looks great!"
- **Not decided by this:** a default texture size or triangle count per asset class. Both are still in Open.

### D25. Going back to a version adds a version; an accept can be undone

- **Decision:** "Go back to Version N" makes a new version, the newest, that is a copy of Version N and is marked "Went
  back to Version N". No version is changed or removed. An accepted version can be un-accepted ("Undo" beside "Version N
  accepted"); the set's lineup then shows the version accepted before it, or none.
- **Reason:** Stephen, 2026-12-15: "'going back' to a version should actually show up in the version list instead of
  getting rid of the version you went away from. It should have a mark on it showing you reverted to whatever version
  but going back to a version shouldn't erase all versions after it." He also said yes to undo for Accept.
- **Rules out:** a history that rewinds (dropping later versions), and a question before going back.

### D26. The versions list shows a picture of each version, not text about it

- **Decision:** each row in the versions list is a picture of that version's model, its name, its time and short marks
  (Now, Before, Accepted, "Went back to Version N", Failed, Stopped). All the pictures of one asset share one angle,
  framing and light. The notes, settings changes and error text stay in version.json, and a failed version's reason
  shows in its tile. This replaces D16's "each saying why it exists".
- **Reason:** Stephen, 2026-12-15: "Selecting a version by the way isn't very intuitive because they can't see like a
  thumbnail of it?" And on the text: "neither will the text on them. So I'd rather see thumbnails on those instead".

### D27. New assets have their paint's colours brought back to the drawing

- **Decision:** the `match` step (docs/generator.md 7.10) is on for new assets made in the app and off for any asset
  that does not ask for it, so finished versions and their remakes keep their look.
- **Reason:** TRELLIS.2 shifts the drawing's hues (the hen came out green-white). Stephen, 2026-12-15, said yes to it on
  those terms and said the hen made with it "looks good, in terms of how it translated to 3D".
- **Not decided by this:** the default texture size. The hen's eye needed 512 px; the app still starts at 256.

## 2026-12-16 (Stephen)

### D28. The person picks the texture size; a new asset starts at 512 px

- **Decision:** a texture size picker (128, 256, 512 or 1024 px) stands beside Make at the top, at 512 px for every new
  asset, and in the decision bar, at the size of the version shown. Another size there makes the next version with no
  note needed, from the same drawing and mesh. If an agent also reads a note, the person's size wins. The size is
  written into the asset's own settings; `flow.json` keeps 256, so assets that name no size, and their remakes, do not
  change.
- **Reason:** Stephen, 2026-12-16, asked whether new assets should start at 512 px instead of 256: "yes, but can people
  just pick this? and we can set a default?"
- **Replaces** the open question of a texture size per asset class, and D27's "the app still starts at 256".
- **Not decided by this:** changing the default in Settings. It is one line in `app/texture-size.json`.

### D29. Every model licence is accepted once, before the app opens

- **Decision:** while any model in `stages/models.json` lacks a valid accept, the app shows one screen and nothing else,
  wherever it was heading: what each model does, its licence as a link that opens the exact bundled text in the app, and
  one button, "Accept all". Then the app goes on to where it was heading. A changed licence text or a new model brings
  the screen back with only that one.
- **Reason:** Stephen, 2026-12-16: "Those agreements probably should have been put in front of me from the beginning. I'm
  just thinking about the user experience, they shouldn't get started with the app until they accept the agreements, and
  there should just be links to the agreements but they hit one accept all."
- **Replaces**, in D22's "As built", "every model needs its own accept" given one at a time in Settings: there is still
  one record per model, all written by the one press, or none. So Marigold's licence is accepted with the rest, and D21's
  delight waits only for its files. It also replaces the rules built on that step in design-ui.md and generator.md:
  "One model, one agreement", never the word "Accept" for a licence, licences in Settings, and their item in "Needs you".
- **Unchanged:** no weights download before the accept; agents never accept for anyone; the core still refuses a make or
  an install without it. Accept all starts no download (the models are over 100 GB together): it only checks files
  already on this Mac. Downloads stay in Settings, each with its size, and a refused make names what is missing.

### D30. The design pass: the app explains itself, and a first Make just works

- **Decision:** eight changes to the screens, agreed together after before and after mock-ups:
  1. The first Make works: with nothing open, the Make field is in the middle of the window, and pressing Make creates a
     set and starts.
  2. Versions say what changed: one line under the two pictures, and any version can go on either side. The versions list
     stays pictures (D26).
  3. "New asset" is clearly separate from a note on the asset being looked at.
  4. The long wait makes sense: the drawing or the dropped model on the left while there is one version, one progress bar
     that only moves forward, plain step words, "not painted yet" on the grey model.
  5. Failures say what to do in plain words, with Try again and the full tool text under Details. Failed makes count in
     Needs you, a sent note stays visible, and waiting for a missing agent is told apart from a note being read.
  6. After Accept the game files are right there: a button each for s&box, Unreal and Roblox, plus All files. The Roblox
     tip shows only when Roblox is pressed.
  7. The set shows every piece as a picture, waiting ones first. Lineup and Sheets stay as tabs. The set's name is a menu:
     your sets, New set, Open a folder.
  8. Several makes may wait in line. They still run strictly one at a time.
- **Reason:** Stephen, 2026-12-16, shown the review and its mock-ups: "yes to all".
- **Added to change 4, 2026-12-16.** A pig's cut stood at 0% for over 17 minutes and looked stuck. Stephen: "need some more
  screen feedback". So the making tile says what the running step itself says, how long that part has run, what it took in
  earlier makes, and why the bar stands still (design-ui.md). The fixed step words stay for the step line and the top bar.
  Our picks, not Stephen's words: showing what a part usually took (beside "never a time left"), the message 15 seconds
  after a Stop that did nothing, and a pressed button that goes darker instead of smaller.
- **As built, change 1.** The first set is `Pipeline sets/My set` in the person's home folder, made only once the make can
  start: a refused make leaves no folder, and a folder already there is never written into (the next is "My set 2").
  Not in Documents: macOS asks before an app may write there, and iCloud may copy Documents off the Mac, where one set can
  be many gigabytes. Where it goes is our pick, not Stephen's words. A file comes from the Mac's own picker or a drop anywhere on the
  window, both with a real path. An unsent note stays with its asset while the app is open.
- **As built, changes 2 and 3.** The line says only what `version.json` records: a note quoted under its writer's name, an
  agent's reason under the agent's, "Made again with the same settings" when no value changed, and which version the right
  one was made from when that is not the left one. So the mock-up's "so they should look alike" is not said. Triangles and
  texture size are read from the two models drawn. The Before / Now switch swaps the two when a version is put where the
  other one stands. The versions list holds no checks line any more: "Checks passed" stands under the right picture, and
  its warnings are in the list it opens. Names are the folder's words and no shorter ("An old wooden cart", where the
  mock-up dropped the "An"). Answers stand on their own line under the top bar, which an agent's queued show shares. Our own
  pick, not Stephen's words: that line has a close button.
- **As built, changes 4, 5 and 8.** The bar weighs each step by the time it took in the fifteen makes kept so far, and a
  reused or skipped step does not count; "can take over an hour" shows only once a make really draws or builds. Try again
  after a flat or broken shape takes a new seed and says it makes a new drawing, because the same settings give the same
  shape. Where nothing could change (a dropped model, or a cut of a drawing an earlier version finished with) there is no
  button, and the hint says what to change. A note nobody could read is read into its own version, which never started.
  Our own picks for the line, not Stephen's words: Stop or a failure ends only that make and the next one starts; numbers
  are given at the start; "Redraw with this note" goes before what waits; after the app was closed the line is still there,
  but **nothing in it starts until the person says so**, and what was being made reads "The app closed before this version
  was finished" with Start again. Quitting stops the running make, because it would otherwise go on unseen and a second one
  could start beside it. A failure counts in Needs you until something newer is made of that asset.
- **Added to change 5, 2026-12-17.** One exception to "no button": a missing end or a big hole (generator.md section 7.6) gets
  Try again with a new seed even when the mesh was reused from a version that finished. That version was made before these
  were looked for, the mesh itself is the fault, and going on from it keeps it. For a big hole the hint also says what to do
  when the thing is meant to be open. Our own pick, not the owner's words.
- **Changed in change 5, 2026-12-17: Try again after a missing end or a big hole keeps the drawing.** It used to take a new
  `seed`, and that one seed drives both the drawing and the 3D build, so a drawing the person liked was thrown away. Now the new
  version keeps `seed` (the drawing is reused) and gets a new `shape_seed`, a new setting that only the 3D build reads (null: the
  build takes `seed`, so every older version, key and reuse is unchanged). Evidence that the build is the fault: from one dog's
  same four drawings, 7 of 8 new random starts for the build had no big break. It works the same for a mesh reused from a
  version that finished before the checks existed. The hint says "Try again keeps the drawing and builds the 3D shape again"
  and the version's why says "Made again: same drawing, new 3D shape". **Reason:** the owner said yes to it. Our own picks:
  a flat card and a sheet through the middle still draw again, because the same build failed on one sheet and not on another
  (generator.md section 2) and new random starts from one drawing were never measured for them; a note that changes `seed`
  still draws again, and a `shape_seed` left from an earlier Try again then stays (the build is new anyway, as its key holds
  the drawing's); with `concept` 0 there is no drawing, so Try again still takes a new seed and `shape_seed` is not read
  (a leftover one would make every new seed build the same mesh); the note reader is told what the two seeds do (app/core/src/agent.rs), in place of the old line that
  drawing and 3D generation were not in the flow, and still never to change either: a note never starts a new drawing or
  3D build by itself, as before. Try again is the one place that picks new ones.
- **As built, changes 6 and 7.** The game files stand under the bar as soon as a version finishes, accepted or not; what
  changes with Accept is "Accept puts it in the farm set" to "In the farm set". An older version says which one the set holds. Each button
  opens the engine's own folder. In the set, "Ready to judge" also names its version, and failed and unread ones wait first too, by
  the same rules as Needs you, which now says "ready to judge" as well. Names are the folder's words, so a long one takes two
  lines where the mock-up had short ones. The pictures are the versions list's, so thirty pieces open no 3D view. The menu
  has the mock-up's three things; New set asks for no name. Our own picks, not Stephen's words: the Lineup prints no
  names when they would run into each other, and Enter saves the style line.
- **As built, after two checks of the whole.** A file that is gone when Make is pressed is refused also with spaces in its path;
  before, its path was drawn as words. When a full disk keeps a version's ending from being written, the app keeps it in
  memory, says what happened and writes it once there is room (lost only if the app closes first). Sentences say what is
  known: a make whose process was ended says "ended from outside", not that Pipeline was shut down, and a failed unwrap says
  the simplified shape could not be made ready for painting. Words recorded in older versions stay as they were. The same
  note sent twice for the same version is one make, also while the first runs. Our own picks, not Stephen's words: Try again
  puts the newest finished version on the left unless one stands there, a folder's name cut to six words does not end on a small
  one ("a-tin-milk-churn", not "a-tin-milk-churn-with-a"; folders that exist keep theirs), with makes in line a narrow window
  shows the running make's name without "Making", a version tried again quotes the note of the one
  before, and the Lineup names only the version on the floor.
- **Replaces** the refusal of a second make that came with D16's "one at a time". That stands: two never run at once.

### D31. Every asset has a real height

- **Decision:** the app guesses how tall the real thing stands from what was typed ("horse, about 1.9 m"). The person can
  change it any time. The group scene and the game files both use that height. No model is made again for it.
- **Reason:** Stephen, 2026-12-16, on the Lineup: "The models are disproportionate in the scene where they're all together."
  Every generated model is about a metre on its longest side, so a hen stood as big as a horse. He said yes to this plan.
- **As built, the core and the exporters.** The rest of this entry is our picks, not Stephen's words.
  - **What the height is:** metres from the model's lowest point to its highest, so a horse's ears count. The whole model is
    scaled by that over its own height.
  - **Where it is kept:** `height.json` in the asset's folder, with who set it. Not a setting, because each version keeps a copy
    of its settings and a note's agent may change any; not in version.json, because an older app's Accept drops what it does
    not know there. Older apps ignore the file, and no version carries the height, so going back cannot change it.
  - **The guess** comes from the note agent, in the background. A make never waits for it and never fails by it. It is asked
    once for all the pieces that lack one, and checked: a plain number from 1 cm to 150 m. With no agent, or no usable answer, 27
    common things with a steady height are built in, used only when the words are exactly that thing ("a toy horse" is not a
    horse). Else the height is unknown, the app says so, and the model keeps the size it was made at. A guess is written only
    where there is none, so it can never replace the person's value. The person may give 1 cm to 1,000 m.
  - **Scaled at export only.** The master GLB, the maps and all the bake reads keep their size: the bake looks out a set
    distance in metres, so another size there could change the paint. Each exporter takes the height and writes its own unit:
    inches for s&box, metres for Unreal (whose importer makes them centimetres), studs of 28 cm for Roblox. With no height the
    files are the same bytes as before.
  - **Game files already written** keep the size they have until something asks for them. Opening a set guesses heights and writes
    nothing else. Setting a height writes the files of the version that stands in the set and of the newest finished one;
    accepting a version or going back to one writes that one's; so does a guess, for an asset begun since the app was opened. Any
    other version's are written when the person presses for them. Each engine's manifest.json says the height its files have
    (none: the master's own), and the app reads it there, so it says what the files are and not what they should be.
  - **Written all or not at all:** into a copy, measured in each engine's unit, then swapped with the old folder in one step. A
    failure, a full disk or a closed app leaves the old files. Every engine folder that is there is written. The version being made gets its height when it is finished;
    another version's files are written also during a make, because a make writes only in its own folder and no model runs.
- **As built, the screens.** What is past "the height shows, can be changed, and the group scene uses it" is our picks.
  - **On the asset screen** the height stands over the versions: "About 1.9 m tall" with "The app's guess", or "1.9 m tall" with
    "You set this", or "Say how tall it is". A press makes it a field in the same place. It takes "190 cm", "1.9 m", "6 ft 2"; a
    number alone only when it can mean one thing, else the unit is asked for, already while it is typed. Under a metre is said
    in centimetres. Left with something that is no height, the field stays open and says "Not saved yet".
  - **The game files:** a line under the height says how tall the shown version's files are now, not how tall they should be.
    Pressing a game file button writes files of another size first, then opens them; a height typed just before
    the press is saved first, and if it cannot be, nothing opens. If that fails it says so, and offers the
    old ones at the size they have.
  - **The Lineup** has no perspective any more: a metre is as many pixels everywhere on the floor. Before, pieces at the ends
    looked smaller and turned away. The camera stands lower, and each piece is turned a little further, as in the mock-up. A
    small piece gets more floor than it needs, so its name fits. Names may take two lines, with the height under them.
    Zoomed in, only a name past the view's edge goes; when the pieces are too close together on screen there are no names.
  - **A piece with no known height** stands at the size it was made, and a line under the floor says which and that it is not
    the real size.
  - **Smaller things.** A new height shows the whole row again, also when the person had turned or zoomed the view. The names say
    "Version 1", no longer "Version 1 · accepted": only accepted ones stand there. An agent's show waits while the
    keyboard is in the height's field, as for a note.
  - **No changing a height in the Lineup.** The name there opens the piece, where the height is; a second control under each
    name would crowd a full floor.
- **Known and left:** a small thing beside a very tall one is only a dot, as it would be. A horse set to 1,000 m is 3,571 studs
  tall in Roblox and nothing warns. On a disk that cannot swap two folders in one step (not APFS), an app killed between the two
  renames leaves the files in `export/.<stem>.old`, and the app says they are gone.
- **Not proven:** the sizes are read from the written files. None of the three was imported into its engine at a real height.

## 2026-12-17 (the owner)

### D32. The app tells a person when their Mac may be slow or cannot do a step

- **Decision:** the app reads this Mac's chip (Apple Silicon or Intel, and its name), total memory, macOS version and the
  free space where models and sets live, on the Mac only, nothing sent anywhere. If the Mac should be fine, nothing is
  shown. Otherwise one banner the person can close, which stays closed unless the facts change. The same facts are in
  Settings, and the same warning stands over a model's Download before many gigabytes come. It warns and never blocks.
- **Reason:** the owner, 2026-12-17: "detect the hardware on someone's mac trying to run this. And let them know if there
  would be slowness or limitations entirely based on their hardware. Maybe it's like a banner that they can dismiss." The owner
  said yes to the plan, including: only one Mac was measured (M5 Max, 128 GB), so times on other Macs are never stated;
  memory needs are measured and said as "may be slow" or "likely".
- **What it stands on** (measured on the M5 Max, 128 GB, read from the farm's `time -l` logs): drawing the four views peaked
  at about 52 GB (median of 16 runs) and 54.9 GB at most; its 8-bit weights alone are 36.1 GB (words) and 37.5 GB (picture).
  Building in 3D peaked at 10.9 GB at most seen, taking the light out at about 13 GB; model steps run one at a time, so the
  drawing is what a make needs. mlx 0.32 and torch 2.15 are published only for Apple Silicon on macOS 14 or later (wheel
  tags), so on Intel or an older macOS the drawing and light steps cannot even be set up: there it says "will not work",
  a fact. Downloads are stages/models.json's sizes, plus the 8-bit copy the first drawing saves.
- **As built.** The rest of this entry is our picks, not the owner's words.
  - **Memory lines:** under 36 GB (the weights alone do not fit) "will likely fail or be very slow"; 36 to under 64 GB "may
    be very slow or fail"; 64 GB and up no banner, and Settings says only 128 GB was tested. The 64 GB line is a guess with
    about 9 GB to spare over the largest peak.
  - **Disk:** where models go, the models a first make from a picture or words still needs (the build's three, the cheaper
    drawer with its 8-bit copy, Marigold when delight is on; installed or found on this Mac counts as nothing): about
    111 GB with nothing installed. Where the sets are, under 5 GB free (about 1 GB a version, measured; the line is a guess).
    One disk too full for the models is warned once. The disk sentence says it is room, not download (about a third
    is the copy saved on the first drawing), and names the make it counts ("a first make from words", the cheaper drawer
    still to get). A models folder on a drive that is not plugged in reads "could not read this", never the startup
    disk's free space.
  - **Order:** Intel, then an old macOS, then memory, then disk. The banner shows the worst and says how many more rows
    Settings marks. On Intel the chip alone is said: memory, macOS and room for the drawing models do not decide a step
    that cannot run there, so they neither warn nor say "enough". Every banner says what still works or what helps
    (dropping in a finished 3D model; freeing space). Building in 3D on Intel is "never tried", not "will fail". A macOS
    newer than 27 is "newer than the only version tested", never "tested".
  - **Red is a fact.** What is known not to work at all (Intel, macOS below 14, a drawer on either) is red wherever it is
    said: the banner, its row in Settings, its line over Download and the agreements screen's line. "May be slow or fail" and disk are the warn colour.
  - **Closed** is kept in `hardware-dismissed.json` beside the settings file, as the facts in tiers (chip kind, memory,
    macOS major version, each disk over or under its line, the step's need and the models a make loads). Free space moving
    within its line or a model being installed keeps it closed.
  - **Where:** the banner under the top bar on every screen, the start screen too; This Mac under the models list in Settings;
    the lines over Download in the licence panel; and on the agreements screen (D29), one line over Accept all with the
    banner's first warning word for word, in its colour, so someone on an Intel or 16 GB Mac learns it before accepting.
    No line when there is nothing to warn about; it never blocks Accept all, and the screen still fits 1200x760 without
    scrolling. A banner closed in the app does not hide that line: the screen comes before anything is set up.
  - **Testing:** the dev bridge's `--pretend-hardware` (refused on the real settings) lays made-up Macs over what was read;
    the app window has no such switch.
- **Not known, so not said:** any time on any other Mac; what happens between 36 and 64 GB; each Mac's Metal working-set
  limit; the build's memory at its token cap; trellis.cpp below macOS 27 or on Intel.

### D33. Any AI working with the person gets first-class tools to edit, rig and animate a model

- **Decision:** Pipeline gives any AI the person works with, such as Claude Code or GPT, first-class tools to edit
  a model: read assets and versions, look at them, change the mesh, add parts and moving parts, rig and animate, and
  save the result as a new version. The app itself serves these tools over a local HTTP server while it is open, so
  any AI can steer Pipeline at any point with plain `curl` calls: nothing to install, no MCP server or plugin to set
  up. The server describes its own commands, answers only this Mac and refuses websites (as the development bridge
  does today). An MCP wrapper may come later as an option, never a requirement. Generative
  models make the first shape; a generalist agent using these tools makes the specific changes a generator can't
  (Stephen's example: make the dog's mouth open so it can bark, where today it only stretches). sculta, a headless
  engine built for AI agents, is the base for these tools; that is why it is in Pipeline.
- **Reason:** Stephen, 2026-12-17: "The reason why I have Sculta even in this project is because I wanted to give
  tools and MCP access to pipeline to any AI working with me to build 3D models, because it really does fill in the
  gaps", "having that capability of using a mix of generative models and smart generalist models", and "That's why I
  want first-class editing tools built into this, and Sculta just felt like a great choice." Then: "I don't even want people to have
  to install the MCP to work with pipeline. I want it to just be able to be steered in any point", "you just put the
  application on your computer, it runs, it has the HTTP server, and AI can interact with it any way it wants to through
  curl commands." He had said it before but it was not written down. The same day, a test found that an agent writing motion through tools animated a gate and a
  cart from one sentence, where no open generative model could.
- **Unchanged:** an edit is a new version beside the old one (D16, D20); nothing downloads before its licence is
  accepted (D29); everything runs on the Mac, in-house.
- **Rules out:** a flow where only generative models change a model; editing that only a person in the app can do; and
  making an MCP install the way in.

### D34. Each asset has a kind, and the budget and the checks go by it

- **Decision:** a setting `kind` (animal, character, vehicle, building, plant or prop; null: guessed) says what kind of
  thing an asset is. The note agent guesses it in the same question as the height (kept in `height.json`); with no answer
  make-asset goes by the words, else prop; the person can set it. By kind: the triangle budget when `faces` is null
  (vehicle and building 2,000, plant 3,000, the others 1,107 as before); a building's open bottom is no hole; a plant's big
  hole is a warn and its small loose chips (each under 2% of the surface, up to 10% together) are leaves. From the words,
  only the thing's own name counts ("an oak table" is a prop). Details and measurements: docs/generator.md 7.11.
- **Reason:** the owner, 2026-12-17, said yes to "handle each kind of thing properly: triangle budget by kind, building
  and tree rules for the checks" after six town things: one budget (1,106) shredded an oak's canopy and made a truck's
  wheels prisms, the hole check failed a house with no floor, and the loose-pieces check failed the oak.
- **Unchanged:** props and animals keep 1,107 (the farm set was judged there); a number in `faces` still wins. This
  settles the open question "triangle count per asset class" for these six kinds. An asset made before this with `faces`
  null gets its kind's budget on its next version: the accepted milk-churn cart is a vehicle, so 2,000 (D23 liked the cart
  at 2,000); its drawing and 3D shape are reused.
- **Known not to be enough:** the truck's wheels at 2,000 are still lumpy, not round: the reducer spreads its triangles
  evenly, so a rounder wheel needs the reducer to keep it, not only a bigger budget.
- **Not decided by this:** the bench painted olive where it was drawn brown, and the street lamp built 0.91 m long: neither
  is a kind matter (generator.md 7.11).

### D35. A part the drawings have and the model lacks fails the source

- **Decision:** the source step compares the model's outline from the four quarter turns with the four drawn cut-outs and
  FAILs when both opposite views have a part underneath (a wheel, a leg, a foot) of which the model lacks at least half,
  with nothing of the model near where it was drawn, over `missing_share` (0.005) of the drawn outline. In the views of the
  model's longest side the drawing is also laid by its width, so legs or wheels lost evenly are seen, not shrunk away.
  The line says where ("underneath, at the back"). Try again keeps the drawing and builds only the 3D shape again, as for
  a missing end. A part lacking on top or at the ends, a part only shorter than drawn, and a model no pair of drawn views
  fits are warns; a pair of views not compared is a note.
- **Reason:** the owner, 2026-12-17, said yes to "a missing-parts check comparing the model with the four drawings, so
  lost wheels or legs are caught", after the truck lost both rear wheels and every check passed it. Measured on labelled
  sources, underneath: the truck 0.0137, every good one 0.0002 or less; legs and wheels cut from good sources 0.0091 and
  up, the truck with all four wheels cut 0.0215 (generator.md 7.6). A whole bench whose legs at one end stand 0.05 m short
  read 0.0089 under the first version and is now a warn: it lacks about a third of those legs, under the half rule. On top and at the ends no limit separates: a hen whose tail plume stood lower than drawn read 0.0373, the
  dog with no back end 0.0228.
- **Unchanged:** the length check still catches a lost end (the dog with no back end, the tail-less pig, whose small tail
  this check does not see).
- **Not seen by it:** one wheel of a pair (the other fills the outline), small or thin parts, holes, anything extra,
  wheels lost by less than about half their height on every wheel at once.

## 2026-12-18 (the owner)

### D36. One command table, served by the app window over HTTP; AI edits are sessions saved as a version

- **Decision:** every command the app serves is one row of one table in the app core (name, group, summary, arguments
  as JSON Schema, what it returns, an example, whether it changes a model, its handler). The dev bridge and the app
  window dispatch from it, `GET /api` and `GET /api/<name>` are made from it, and a test holds app/README.md's commands
  list to it. The app window serves it on 127.0.0.1 while it is open and writes where in `server.json` beside its
  settings; `pipeline api` prints that address. An AI edits a model in a session on a finished version (`edit_open`,
  then any number of commands with `undo`, `checkpoint` and `rollback`), and `edit_save` makes the asset's next version
  beside the old one; a session closed without saving leaves nothing. The model in a session is held by a Python edit
  worker that speaks JSON lines with the core (docs/edit-worker.md).
- **Reason:** built as Slice 1 of the editing plan for D33. The owner's words given with that work: "this app is meant
  to be driven by ai, like people use blender. No one is even going to care about this app if they can't do at least as
  much as blender can to a model". And, as D33 records from 2026-12-17: "I don't even want people to have to install the
  MCP to work with pipeline", "AI can interact with it any way it wants to through curl commands."
- **Our picks, not the owner's words:**
  - Port 7417, else the next free one of the 50 above it. Loopback only, no CORS, 403 for a Host or Origin that is not
    loopback, as the bridge did.
  - Every argument is checked against the schema before anything runs; a wrong type, a value outside its list, a missing
    or unknown argument is refused as 400 `{error, valid}`. A null for an optional argument counts as left out (the app's
    own front end sends nulls). A body that is not JSON is refused (the bridge used to read it as `{}`).
  - The window does not serve `accept_licences` or `save_settings` over HTTP: accepting a licence is the person's own
    click (D29), and the settings hold the note agent, a shell command the app runs. The dev bridge still serves both for
    development (`accept_licences` only with `--allow-accept`). Commands that open a page or Finder are the window's
    buttons only. The old stage runs (`run`, `plan_run`) are served: they only run make-asset steps.
  - An asset may be edited only in a set the app knows (`open_set` first), and not while it is being made; saving is
    refused then too. The version's number is taken at the save, so a make that finished meanwhile comes first.
  - Sessions live in `<asset>/edits/<id>/`, with a copy of the model after each change; undo and a worker crash restore a
    copy. A session left open when the app closed is listed and goes on at the next call.
  - The saved version holds the worker's master (`export/<stem>/master.glb`, `asset.json`), the same file as `<stem>.glb`
    (the model the app shows), the opened version's `settings.json` and `concept/` (so it shows its drawing; a make from
    it is handed this folder to reuse from, and whether that make reuses the drawing was not checked), `edit.json`
    (every call and answer) and the last look and frames pictures. `version.json` says `why: {kind: "edit", text, by, from}`. An app older than this drops a version of a kind it does
    not know from its list.
  - `check_master.py` runs on the new master and any FAIL refuses the save, quoting its rows. Its triangle limit is the
    larger of the kind's budget (D34) and the model's own count, and going over the budget is a warn row, not a failure:
    opening a mouth adds triangles, and no command reduces them until Slice 3. Whether an edit may stay over the budget
    is the owner's call.
  - A rigged version's game files read "Game files: not made for rigged models yet" (a state of its own, not failed),
    and `write_files` refuses it in those words. An edited version that is not rigged has no game files yet either:
    nothing writes them for an edit in Slice 1. **Replaced by D52 and D53** (2026-12-18).
- **Unchanged:** nothing overwrites a version (D16, D20); Go back is the undo after saving (D25).

### D37. The edit worker edits the shipped mesh in place and keeps its paint, rig and clips

- **Decision:** the model in an edit session (D36) is held by a Python worker in `stages/edit/`, built from the animate
  work's library (its body reader, skeleton, heat skin, cut, motion checks and writer, brought over with their tests,
  not as a flow step; that work's `animal` drawing setting was not taken). It edits the shipped low-poly mesh and its
  texture, never the dense source: a cut splits faces in place with their texture points, closes each opening with a
  cap painted from a texel the model already has, keeps all four maps byte for byte, and the saved master is written
  new and compact so `check_master` passes it, skin and clips included. It serves `look`, `measure`, `slice`,
  `paint_at`, `select`, `selections`, `cut`, `rig_auto`, `bone_add`, `bone_set`, `skin_auto`, `weights`, `clip`,
  `keys`, `frames` and `check_motion`. A name it does not know is refused with the names it would take.
- **Reason:** Slice 1 of the editing plan for D33. The owner: "this app is meant to be driven by ai, like people use
  blender. No one is even going to care about this app if they can't do at least as much as blender can to a model",
  and "I don't even want people to have to install the MCP", "AI can interact with it any way it wants to through
  curl commands." The proof of 2026-12-18 showed sculta loses UVs, three of four maps, skins and clips on any such
  edit, and the animate code already kept them.
- **Picks of the worker's builder, not the owner's words:**
  - A selection made with a plane is cut along that plane exactly (the triangles it crosses are split); its other
    borders follow its triangles. A cut copies the border corners 5e-5 m into the selection. `between: [selection,
    "rest"]` frees it all round (a jaw becomes its own piece: a `pieces` warn, outside the master contract, and the
    open mouth shows the background through its sides); `between: [selection, selection]` cuts only where the two
    touch, and the two sides' caps share one middle point, so the model stays one closed piece. The bark replay cuts
    between the lower jaw and the upper lip for that reason.
  - Caps take a small texture triangle inside one existing texel: "darkest" (the darkest under the cut's two sides),
    or the texel nearest a given colour; none within 90 (sum of R, G, B differences) is refused until the paint
    commands come. With `inside`, a cap's middle sinks into its own side (a hollow tongue and palate). The caps are
    named selections, `<name>_cap` (also in the selection) and `<name>_cap_rest`.
  - Selections follow their triangles through a cut. `weights` gives `value` to every spot of the selection and fades
    over `blend` metres of surface, never across a cut. A spot's corners always share one set of weights. When a cap on
    the other side of a cut still follows the bone (skin_auto weighs by nearness, and a palate lies a hair from its
    jaw), the answer says so and names the cap to set (`across_cut`).
  - Keys: `rx`, `ry`, `rz` are degrees about the model's own axes at rest (every rest turn is zero), turned x, then y,
    then z; `x`, `y`, `z` are metres added to the bone's rest place. Each key's ease says how the value comes into it;
    `hold` keeps the last value until the key, `step` jumps just after the last key, `back` overshoots about 10% of the
    change and settles, `spring` rings and settles.
  - Views: `right` and `left` are the model's own sides (its right is -X as it faces +Z), so `right` shows it facing
    right as the drawn right view does. A camera `{from, at}` is orthographic and shows a square of side |from - at|.
    The ruler is labelled only on views square to an axis (its sign on negative axes fixed by D40). `frames` zooms on what moves most, and a looping clip's
    sheet leaves out its last frame (it is the first).
  - `check_motion` fails a looping clip whose ends are over 0.1 mm apart, a tear (corners joined at rest more than
    0.1 mm apart), anything under the ground or a body on it; it warns at joint turns over 100 degrees, edges stretched
    1.8 times, a turned-over triangle or a planted foot that slides. Its foot, ground and stretch limits are the animate
    work's.
  - The saved master has one corner per triangle corner; its tangents come from the MikkTSpace library when
    `PIPELINE_MIKK` names one (so the check's comparison holds after a cut), else from each triangle. Bones are nodes
    with a translation only, every bone a joint of one skin; each clip is sampled on its frames with LINEAR keys.
    `stages/judge/inspect.py` now counts a skin's and its clips' accessors as used, so `no_dense` passes a rigged
    master (a dense mesh still fails it).
  - `rig_auto` fits four-legged animals only and refuses other kinds by name. A rigged version cannot yet be opened
    for editing again (refused in words).
- **Measured (2026-12-18, a scratch copy of the farm dog's Version 2, through the dev bridge, fixed numbers):** the
  replay of the bark (the plan's parity section 1, 26 HTTP calls, without `show`) saved Version 3: 1,166 triangles
  (60 added, over the 1,107 budget: the D36 warn row), 0 open edges, one piece, `check_master` 0 fail with the
  MikkTSpace comparison (worst 0.000 degrees), all four maps byte for byte. `check_motion` on Bark: 13 rows ok, one
  warn (an edge at the mouth's corner stretches 2.45 times as the jaw opens); the jaw turns 29.5 degrees and the lips
  part 4.0 cm at the front at the first bark, 0 at rest. The saved file, played by a glTF player that reads only the
  file, puts every corner within 0.1 mm of where the session posed it (at 0.4 s, the frame the test compares). `write_files` refuses Version 3 with "Game
  files: not made for rigged models yet".
- **Known not to be enough:** the dog's lower jaw is a thin sliver (about 1 to 2 cm, as the plan expected). The cut
  leaves one edge shared by four cap triangles (a `closed` warn, outside the contract), and hairline gaps along the
  lip line show as specks in close pictures. The throat behind the jaw takes some jaw weight from `skin_auto`. Without
  the second `weights` call (the head on the palate cap) the mouth still opens, half as wide (2.0 cm, measured with
  the jaw cut free all round), with the palate stretched after the jaw; `weights` now says so in its answer. No sound is made.

### D38. The app shows an AI's edit as one row in the versions list, and its saved version like any other

- **Decision:** while an AI edits an asset (D36), its light table shows one more row on top of the versions list, where
  a version being made stands: who is editing from which version, its last change and its newest look, with one action,
  Stop, which closes the session without saving. The row comes from `edit-event` and, when the screen opens, from
  `edit_list`. The version a session saves is a version like the others, marked "Edited from Version N by <who>", with
  the AI's one-line why on the what-changed line. A rigged version's line under the decision bar says "Game files: not
  made for rigged models yet", not a failure. No new screen, control or pop-up (D16 to D20).
- **Reason:** the plan for D33 proposed this (its section 5), kept inside the Light Table. The owner's words for the
  work: "this app is meant to be driven by ai, like people use blender", and "AI can interact with it any way it wants
  to through curl commands": the person sees what an AI does without driving it.
- **Picks of this piece's builder, not the owner's words:**
  - The row is not an option of the list (it holds Stop, and there is no version to pick yet), and may grow taller than
    a version's row so its last change is not cut mid-line (three lines at most, whole in its tooltip).
  - The newest picture is the first view of the newest `look` or `frames` call; `edit_list` now gives it (`picture`,
    and `stem`).
  - The words are the worker's own ("cut lower_jaw free; 0 open edges, 60 triangles added"): the app does not rephrase
    them.
  - The plan's proposal to show the `frames` sheet with the saved version is not built: a 116 px row picture is too
    small for an eight-frame sheet, and playing the clip comes in Slice 2. The owner's call where it goes.
- **Measured (2026-12-18, a scratch copy of the farm set, dev bridge and Vite, headless Chrome):** every edit command
  through HTTP (`stages/edit/tests/bridge_check.py`: 89 rows ok, refusals included, and a closed session saved nothing),
  then the bark replay saved Version 3 (check_master 0 fail, check_motion 0 fail, all four maps byte for byte); the
  row appeared by `edit-event` while the page was open, came back from `edit_list` after a reload, Stop closed the
  session with no version saved, and a save made with the page open took the row away and put the new version, marked,
  in its place with no reload (`app/scripts/prove-edit.ts`). The app window's own listener was not started.

### D39. A session belongs to the asset whose folder holds it; the window answers programs, not web pages

- **Decision:** an edit session's asset, id and name are where its folder is (`<asset>/edits/<id>/`), never what its
  `session.json` says, and a stem or picture path in that file that is not a plain name inside the session is not
  taken. A set copied while a session was left open holds the session twice: once this app has let go of it (the app
  was closed), every command refuses it naming both assets, and `edit_close` with `asset` closes it in one; a session
  this app still holds goes on in its own folder. A session whose version is already in place (the app stopped
  mid-save) is removed when it is next read, never saved twice. Stop (`edit_close`) ends the worker at once, also in
  the middle of a long look, and `edit_list` never waits for one: a session busy with a call is read from its folder
  and marked `busy`. Undo and rollback put the model back before dropping the later snapshots. The app window's
  listener refuses any request a web page sent (an `Origin`, or a `Sec-Fetch-Site` other than a typed address), also
  from a loopback page; the dev bridge keeps the loopback-page rule, as it serves the Vite page.
- **Reason:** the review of Slice 1 (2026-12-18) found the save trusted `session.json` for where to write: a set copied
  with `cp -Rc` while a session was open would have saved the copy's edit into the original asset, and a crafted file
  could point the save's temporary folder anywhere. The owner asked for an app "driven by ai" through "curl commands";
  curl sends no Origin, so refusing pages takes nothing from an AI.
- **Picks of this fix's builder, not the owner's words:** refusing the twice-held session (rather than picking one);
  the window refusing every web page, which another project's dev server on this Mac could otherwise drive while the
  app is open. The window's own screens talk to the core inside the app, not over HTTP.

### D40. The command surface says what a cold AI tripped on

- **Decision:** from a cold AI's run (below): `look` answers each picture's absolute `path` (an AI that can read files
  reads it with no second call), puts every view in one picture with `sheet`, and shows where the triangles run with
  `wire`; the ruler labels the model's own coordinates on every view (a camera from +x, the left and top views
  labelled them with the sign turned); `GET /api/<name>` has its own help for `look`, `select`, `cut`, `rig_auto`,
  `skin_auto`, `weights` and `edit_close`; `cut` with both `between` and `plane` is refused with how to cut along a plane
  in one part only (a plane inside the selection's `and`), and the help says a bare plane cuts the whole model; the
  summary's kind is resolved as make-asset does (the asset's own words: a dog is an animal) with `kind_from`; `weights`
  answers `spots_set` and `corners_changed` and its line says when the spots already had that weight; the recipes add
  the wire look, the checkpoint before a cut, the jaw bone's place and the three weight fixes a mouth needs, and drop
  the 1 cm blend.
- **Reason:** the owner: "No one is even going to care about this app if they can't do at least as much as blender can
  to a model", "AI can interact with it any way it wants to through curl commands." A fresh agent given only the
  address and "open the dog's mouth and make it bark" made Version 3 of a scratch copy of the farm dog in 87 curl calls
  at fd3b563, about 25 of them only fetching pictures; it cut the whole dog in two once, was misled by the ruler, and
  fixed two weight problems the recipe did not mention.
- **Picks of this fix's builder:** the wire darkens pixels where one visible triangle meets another (no hidden edges);
  `stages/judge/inspect.py` now also checks that a rigged master's skin and clip accessors have a skin's and a clip's
  shape (one MAT4 per joint; rising SCALAR times; one value per time; at most 72,001 keys in one channel, 600 s at
  120 a second, the worker's longest clip), so no mesh hides in one. The HTTP checks
  (`bridge_check.py`, the bark replay) now run in `bin/test` when a dev bridge is built (`tests/test_http.py`).
- **Not built (Slice 3, the plan's P1):** a thicker jaw. Selection takes whole triangles and a cut can only split them
  along a plane; there is no extrude, thicken, transform, add or subdivide, so on a ~1,100-triangle dog the jaw is a
  thin plate and the open mouth shows the background through its sides.

### D41. An edit has no triangle budget; the count is information

- **Decision:** an edit session has no triangle budget and no threshold in its place. The summary of every command
  gives `triangles` (now) and `triangles_from` (when the session opened) and no longer gives the kind's budget;
  `edit_save` answers both counts and adds no row about them (the `budget` warn row of D36 is gone; `check_master`'s own
  limit is never below the model's count, so the count can never fail a save). `reduce` is a tool an AI may choose
  when fewer triangles look as good; nothing calls it for it, and it takes an explicit count only (no default to the
  kind's budget).
- **Reason:** the owner, 2026-12-18, answering D36's open question ("Whether an edit may stay over the budget is the
  owner's call"): "there should be no budget limits, obviously if it's 3x-ing the triangles of the model then
  somethings wrong. But it shouldn't be a limit. The AI should feel free to be able to make it look the best for the
  amount of triangles there are."
- **Replaces:** D36's pick "going over the budget is a warn row". The kinds' budgets (D34) still set what a make
  aims for.
- **Pick of this work's builder, not the owner's words:** no warn at 3x either: his "somethings wrong" is for the AI to
  judge from the two counts, and he said it "shouldn't be a limit".

### D42. Shape edits keep the paint: done in the edit worker, in numpy

- **Decision:** Slice 3 of the editing plan (D33) adds `transform` (with a surface falloff), `thicken`, `extrude`,
  `inset`, `delete`, `add` (box, cyl, cone, sphere, tube), `subdivide`, `weld`, `symmetrize`, `fill` and `reduce` to the
  command table, served by the edit worker (`stages/edit/shape.py`) on the session's low-poly mesh in place. Each keeps
  the material and all four maps byte for byte and gives every new corner a texture point; on a skinned model each
  carries the weights across. `GET /api` has the recipes "give a part depth" and "add a part (hat, horn, collar)".
- **Reason:** the owner said yes to Slice 3 ("sure") after seeing the dog's jaw come out as a thin plate (D40). His
  words for the editing work: "this app is meant to be driven by ai, like people use blender. No one is even going to
  care about this app if they can't do at least as much as blender can to a model".
- **Picks of this work's builder, not the owner's words:**
  - The shape commands are numpy in the worker, not calls into sculta: the plan allowed either while the fork learns to
    keep paint, and the worker already holds UVs, the four maps, the skin and the clips. sculta is not called; the
    fork's own fixes go on beside this. Moving a command onto sculta later changes nothing in the table.
  - New faces never write a texel (painting new texels is Slice 4). A face made inside or along an old triangle takes
    the texture point there. Side faces (extrude, thicken), rings (inset) and fills take, by default, the strip of paint
    beside the edge they grow from (`neighbours`); or one texel: the darkest under the part, or the texel nearest
    [r, g, b], refused past 90 as `cut` is. An added shape takes one texel: the surface paint nearest it by default.
  - Faces stay flat: changed and new faces get their own normal and new tangents; the others keep theirs byte for byte.
  - Weights: a corner that copies a spot keeps that spot's weights; a corner made elsewhere (an added part) takes the
    weights of the nearest point of the old surface; after every command each spot's corners share one set of weights.
    A mirror takes the mirror bone's weights by name (_l and _r, left and right).
  - `thicken` tells the two cases apart by itself: a part of a closed surface moves out along its normals (or along
    `direction`) with side faces where it meets the rest (no `in`: that would dent it); an open sheet becomes solid,
    with a turned copy behind and a closed rim.
  - `transform`'s falloff is measured along the surface, so moving an upper lip never drags the lower one; a face moved
    whole cannot fold, so `turned_over` counts only the stretched faces between moved and still spots.
  - `add` makes a piece of its own pushed into the model, not joined to it (the summary's pieces rises; check_master's
    pieces row is a warn, outside the contract, as D37's jaw was).
  - `reduce` folds spots by the quadric error, never across a texture seam (a face that keeps the folded spot takes its
    new texture point from a face with the same paint there), never turning a face over, never moving an open edge; it
    stops early and says so when no fold keeps those.
  - `weld`'s help and answer say that a tol of a cut's gap (5e-5 m) or more can close a cut mouth again.
  - Refused in words, changing nothing: a `transform` that would turn faces inside out (a fold: the saved master's
    tangent check refuses it), any shape edit that would make a face with no area, and a `reduce` that can fold
    nothing (a model whose every face has its own piece of texture, as the tests' voxel animal).
  - `symmetrize` joins a point it made where the plane crosses an edge to another corner of the same triangle on the
    plane when they are under 3e-5 m apart, and drops the sliver between them (MikkTSpace gives it no tangent); it never
    joins two spots that were there before, so a cut's two sides (5e-5 m apart) stay apart. A face painted inside one
    texel whose texture triangle a split left too small gets the full small triangle in that texel again (same paint).
  - The normal map's green check (`stages/export/master/maps.py`, check_master) leaves out texels that a triangle and
    its mirror share (a symmetrized model shares one texture between its halves, tangent w +1 on one and -1 on the
    other), and says "cannot tell" with fewer than 1,000 texel cells left to read. Before this, a symmetrized dog read
    as DirectX and its save was refused. Its verdict on unmirrored masters is unchanged (the master tests pass).
  - `fill` takes `hole`, `near` (the hole nearest a point) or `all`; `near` stands in for naming a hole by its edges.
  - The core gives `reduce` 600 s and `subdivide` 180 s: folding the dog subdivided 8 times (89,586 triangles) down to
    2,000 took 149 s on this Mac.
  - The summary lists `holes` when there are open edges, numbered for `fill`.

### D43. Measured: the dog's jaw given depth, and a hat on the hen

- **Measured (2026-12-18, scratch copies through the worker as the core drives it, with the MikkTSpace comparison):**
  - The dog (Version 2 of the farm dog): the Slice 1 bark calls, with `select jaw_skin` (the lower jaw without its
    tongue cap) and `thicken {depth: 0.02, direction: [0, -1, 0]}` after the cut: 25 triangles moved 2 cm down, 34 side
    faces, 0 open edges, one piece. The jaw reads from the side with the mouth open (it was a thin plate). Saved: 1,200
    triangles (1,106 when opened), check_master 0 fail (warns: `closed`, the cut's four-triangle edge of D37, and the flat roughness Version 2 already had),
    check_motion 0 fail, one warn: an edge at the head stretches 2.83 times (D37's bark: 2.45). All four maps byte for
    byte.
  - The hen (Version 10): a brim and a crown (`add cyl`, 48 triangles each) in the texel nearest [20, 20, 20], which is
    [76, 20, 24] (the hen's texture has no black: a dark red hat until Slice 4 paints), a band (`add tube`, 96) in
    [180, 20, 48], and the comb 1.35 times bigger (`transform` with a 3 cm falloff, 16 spots moved). Saved: 1,298
    triangles (1,106 when opened), check_master 0 fail, one warn: 4 pieces.
  - On the rigged dog (the bark replay, then thicken, subdivide, extrude, inset, symmetrize and reduce to 1,200 in one
    session) and on the rigged voxel animal (transform, subdivide, extrude, inset, symmetrize, delete, fill): after each,
    one set of weights per spot, 0 open edges, check_motion 0 fail, and the save passes check_master with the
    MikkTSpace comparison (`stages/edit/tests/test_shape.py`).
  - Every shape command through HTTP on a dev bridge (`bridge_check.py`, refusals included) and the bark replay saved
    after it; `reduce` on the dog to 900 triangles moved the surface at most 1.1 cm. The dog and hen pictures above
    were made through the worker as the core drives it, not over HTTP.
- **Not done:** an added part is not joined to the model (no boolean union in the worker); `fill` closes a hole with a
  fan to its middle, which folds on a hole that is not roughly flat; `reduce` cannot fold a model whose every face is
  its own texture island (it stops at once and says so); new colours need Slice 4's paint.

### D44. The sculta fork keeps paint, all four maps and the bake note through an edit, and says what it drops

- **Decision:** the sculta fork (D6) now:
  1. refuses a face selector it cannot read, and a tag no face has, naming the forms it takes and the tags there are;
     selectors join with `&` (`and`), `|` (`or`), `!` (`not`) and parentheses, and a comparison may have spaces
     (`z < 0.51 & y < -0.37`). This holds for `mat`, `color`, `vcolor`, `extrude`, `inset` and `bevel`.
  2. keeps texture points (UVs) through booleans (`cut`, `add`, `intersect`, the box path and the localized path) and
     `bisect`: a split face reads each corner's UV where it lies on its source face (barycentric), and a face the cut
     never touched keeps its UVs as they were. `cap_color=(r, g, b)`, `cap_texel=(x, y)` or `cap_uv=(u, v)` on a cut
     or bisect gives its caps one texel of the part's own base colour texture (a small UV triangle inside it, in the
     textured material). Without one, caps take the cutter's material; a cutter with no material of its own leaves
     them in the part's material with no texture points, and the op warns so (they would show whatever paint a
     projection lands on; upstream did the same to every face).
  3. reads and writes all four maps (base colour, normal with its scale, occlusion with its strength,
     metallic-roughness) and the file's `asset.extras` other than the keys sculta's writer stamps itself (so the bake's
     `sculta_bake` note), and writes MikkTSpace tangents
     for a normal-mapped material. A GLB whose normals are all flat comes back flat.
  4. does not carry skins or clips: `load()` warns `dropped skins=N clips=N weighted_primitives=N morph_targets=N`,
     and a file written from that part has none.
- **Reason:** the owner said yes to Slice 3 ("sure") after seeing the dog's jaw come out as a thin plate; the plan for
  D33 puts these fork fixes in it, from the proof of 2026-12-18 (sculta dropped UVs on every cut, three of four maps,
  the skins and clips, and took `faces="z<0.51&y<-0.37"` as OK while changing nothing). His words for the editing
  work: "this app is meant to be driven by ai, like people use blender".
- **Picks of this fork work's builder, not the owner's words:**
  - Skins and clips are reported, not carried. Import welds and repacks the corners, so carrying them would hold only
    when nothing was edited, which is never why sculta is called; the edit worker already carries weights across each
    edit (D42). The warn is one line with counts, so a program can read it.
  - A bare word is still a tag name (old scripts keep working), but only when it could be one; `tag:<name>` takes any
    name. `<=` and `>=` select as `<` and `>` (a face's centre is never exactly on the value).
  - The caps a `cap_*` paints are the faces the op added that have no texture point. `cap_color` takes the nearest
    texel among those the model's own faces cover and reports its distance (sum of R, G, B differences); it refuses
    nothing by distance (the worker's `cut` keeps its own 90 limit).
  - The bake note rides on the material that holds the maps, so it goes wherever they go.
  - Flat is decided by every normal lying within about 1 degree of its triangle's own; a softly shaded file is
    written with sculta's own smoothing, as before (its normal map would then read slightly off).
  - No textured preview in `sculta render`: the edit worker draws textured pictures already (plan section 3 allowed
    dropping it). Nothing in the worker calls sculta yet (D42).
- **Measured (2026-12-18, a `cp -c` copy of the hen's Version 10 master, the fork's CLI before and after):** a load and
  export round trip used to keep the base colour only and fail check_master's normal, occlusion, metallicRoughness,
  tangents and mikktspace rows; now all four maps are byte for byte, the bake note is kept, and check_master passes
  everything but `delit` (no asset.json beside a scratch file; the master itself fails it the same way), MikkTSpace worst
  0.000 degrees; matched triangle by triangle, the written normals are within 0.024 degrees of the master's and the
  tangents within 0.040 (also after a second round trip in millimetres). A box cut through the hen's back with `cap_color=(0.55, 0.2, 0.15)` kept the paint on every split face
  (before: no texture at all) and painted 154 cap faces texel (283, 336) #8c3430, 11 from the colour asked; a bisect at
  x = 0.12 likewise (106 cap faces, #f4f0e4). check_master on both: 0 fail but `delit`, MikkTSpace 0.000 degrees; a
  `pieces` warn (5 and 2 pieces: the cuts leave small bits apart, such as the tail's tip above the box and a toe past the plane). Every
  textured corner off the caps of both results has, within 5e-8, the UV of the master triangle it lies on (a texel is
  2e-3). The same cut without `cap_color` warns that 154 caps have no texture points. `mat(..., faces="z>0.8 & y<-0.15")` now
  darkens the hen's head (before: nothing changed, OK); `faces="head"` is refused naming the hen's one tag. The farm
  dog's rigged Version 3 loads with `dropped skins=1 clips=1 weighted_primitives=1 morph_targets=0`.
- **Not fixed:** the fork's `reduce` test `slits_cost_something_unless_turned_off` fails at the branch's head before
  these changes too (1.93 against 1.07).

### D45. The worker joins an added part through the sculta fork; the other shape commands stay in numpy

- **Decision:** `add` takes `join` (default false). With it, the sculta fork's union (D44) makes the part and the model
  one surface: the part's faces inside the model and the model's inside the part go, the model's triangles along the
  seam are split, and pieces does not go up. It is the one place the edit worker calls sculta (`stages/edit/join.py`);
  the other shape commands stay as D42 built them. The help, `GET /api`'s "add a part (hat, horn, collar)" recipe,
  `app/README.md` and `docs/edit-worker.md` say so.
- **Reason:** the owner said yes to Slice 3 ("sure"); D43 left "an added part is not joined to the model (no boolean
  union in the worker)" open, and a union is the fork's strength (the plan for D33: "sculta's strengths are watertight
  booleans, primitives and a transactional language"), now that D44 keeps paint through it. His words for the editing
  work: "this app is meant to be driven by ai, like people use blender".
- **Picks of this work's builder, not the owner's words:**
  - Only booleans moved to sculta, and only the union: nothing else in the fork does what the worker cannot (the
    worker's `cut` already keeps paint and caps a mouth; D42's commands carry the skin, which sculta drops).
  - sculta gets positions and triangles only, of the pieces of the model the part reaches; it answers positions only.
    The material and all four maps never pass through it (they stay byte for byte), nor does the skin. An untouched
    triangle is kept whole; a split one takes texture points and weights where its corners lie on the old surface
    (on the old triangle under its middle when they are on it; where sculta made one triangle across two flat old
    ones with different paint, the middle's paint carried on, counted as `across_seams`); the part's outside takes
    the texel `add` picks and the weights of the nearest old surface. The fork's own UV carrying, `cap_*` and maps
    (D44) are not used here: reading the old triangles needs no texture in the file sculta reads. Whether the fork's
    UVs would match these is not measured.
  - sculta gets 50 s (under the core's 60 s for `add`, so a slow union is a refusal in words, not a stopped worker).
  - The union runs `--strict` and sculta's refusals come back in its words, with a hint: a model edge shared by more
    than two triangles (the hinge a `cut` leaves, D37) or a cut part lying in place cannot be joined, so the help and
    the recipe say join before a cut. A part wholly inside the model, or touching none of it, is refused. No sculta
    built is a refusal naming `bin/build-sculta` (the binary is the `SCULTA` setting, else `target/release/sculta`,
    as make-asset finds it). `add` without `join` is unchanged.
  - The "add a part" recipe now uses `join` and places a joined part by undo and add again (moving a joined part
    would drag the seam). `bridge_check.py` joins a hat over HTTP and checks the refusal after the cut; on a bridge
    with no sculta built it notes the join as skipped. The join tests skip with no sculta built.
  - No threshold on the triangles a union adds (D41): the answer gives `triangles_added`, `split` and
    `triangles_removed`, and the summary both counts.
- **Measured (2026-12-18, scratch copies, the worker driven as the core drives it, the fork's release build):**
  - The hen (Version 10), the comb 1.35 times bigger as in D43, then a brim, a crown and a band joined: 1,386
    triangles (1,106 when opened), 1 piece (D43's separate parts: 4), 0 open edges, check_master 0 fail and no warn,
    with the MikkTSpace comparison. All four maps byte for byte. All 1,163 triangles off the hat lie on the surface
    the model had just before the hat (after the comb) and show the texel it showed under their middle, 0 differ;
    all 223 hat triangles lie on their own shapes (within 4e-8 m).
  - The farm dog (Version 2): a brim and a crown joined to the head, then the Slice 1 bark and D43's thickened jaw on
    the joined model: 1,328 triangles, 1 piece, 0 open edges, check_master 0 fail (warns: `closed`, the cut's edge
    of D37, and the flat roughness Version 2 already had), check_motion 0 fail (one warn: a head edge stretches 2.83
    times, as D43). The hat moves with the head through the bark. Joined after the cut, the same hat is refused in
    sculta's words (the cut's edge shared by four triangles), nothing added.
- **Not done:** joining after a cut (it needs the hinge edge made manifold first); a subtract (carving a part out
  with a shape); moving a joined part as a whole.

### D46. Slice 3's review and its two cold agents: a jaw with depth and no ledge, and what the agents tripped on

- **Decision:**
  - The "give a part depth" recipe moves a cut jaw's skin less its rim along the cut (`transform`, 1 cm down), not
    `thicken`: thicken's side faces along the lip show as a ledge and a pale strip whenever the mouth is closed. The
    "open a mouth" recipe starts the jaw's box in front of the throat (a box reaching the throat leaves the tongue
    cap showing under the chin).
  - `where` takes `next_to` (a selection's triangles and every triangle with a corner on one of their spots; a cut's
    two sides do not touch, so next_to a cut part's cap is its rim) and `paint {colour, within}` (a triangle's paint,
    the mean of 28 points over its texture, within `within`, default 90, of the colour).
  - The named views turn with the model's declared front (asset.json `axes.front`), which the summary gives as
    `front`: on the hen (-z) `front` shows her face. Points, cameras and the ruler stay in the model's own axes.
  - A fold refused by `transform` names the smallest falloff radius it measured to fold nothing.
  - `undo` and `rollback` answer `{changed, summary}` (rollback also `tag`), like the other editing commands.
  - `edit_save` keeps every picture the session drew in the version's `edit/` and says where; check_master's
    triangles row reads "N triangles; M when the session opened (information: an edit has no triangle budget)",
    never "limit".
  - `GET /api` carries each command's long help; the rig recipe and `rig_auto`'s help read the jaw's place from the
    answer's joints and look by bone after `skin_auto` (that look is refused before it); `rig_auto` says the mouth was
    cut open when the session cut it; `weights` names a cap only when it follows the wrong side's bone.
  - `bin/test` points `SCULTA` at a built fork (`target/release/sculta`, or `CARGO_TARGET_DIR`'s) and says loudly when
    there is none; the no-sculta refusal is tested in every run, and a join after a cut is refused in a test.
- **Reason:** the owner said yes to Slice 3 ("sure") after seeing the dog's jaw come out as a thin plate. The review
  of Slice 3 found the closed mouth's ledge (the cold dog agent's Version 3, its "minor" lip line) and join tests that
  skipped in the normal run. The cold agents' pains: the dog agent (127 calls) lost its pictures on save and replayed
  32 calls to draw them again, was sent to a refused look by the recipe, and was warned about a tongue cap that was
  right; the hen agent (36 calls) found `front` showed her tail, needed three tries to select her comb, found the fold
  radius by trial, and read "1360 triangles, limit 1360" after the owner had said "there should be no budget limits"
  (D41).
- **Picks of this fix's builder, not the owner's words:** moving the jaw rather than growing walls (thicken stays for
  parts that are not a cut lip); the rim is whatever touches the cap, so a coarse jaw moves few spots (4 on the dog);
  paint is the mean of 28 points over each triangle's texture (the hen's comb is speckled red: a share of single
  texels took only 16 of its triangles at 60); `within` defaults to 90, the distance `add` and `cut` accept for a colour; the fold
  hint tries radii from 1 cm to twice the part's size and names none for a mirror; every picture goes with the version,
  however many; the help is in `GET /api` whole (about 70 kB with it).
- **Measured (2026-12-18, a `cp -c` copy of the farm set, this fix's dev bridge over HTTP, 40 calls; the cold dog
  agent's calls with the two recipe changes, not a cold run):** the dog's Version 3 from Version 2: check_master 0 fail,
  28 ok, 2 warn (7 pieces: the jaw, tongue and four fangs; the flat roughness Version 2 already had); the triangles row
  "1254 triangles; 1106 when the session opened"; check_motion on Bark 0 fail, 0 warn; 18 pictures kept in
  `takes/3/edit/`. Closed, from the side, three-quarter and front: no ledge, no pale strip, no cap under the chin; open,
  the jaw reads solid from the side. The jaw is 3.64 cm deep at the chin at rest (2.64 cm with the same cut and no
  move; the move added 1 cm, as the cold agent's thicken did). The hen's Version 4 (the cold hen agent's): `front`
  shows her face. On a copy of the hen's Version 2, `paint` with the comb's mean colour from `paint_at`
  ([216, 54, 62]) and a box round the head took 49 triangles, 35 of the 39 the cold agent's two boxes took (the rest
  red triangles at the comb's base); at `within` 60, 30 triangles (25 of the 39).
- **Not done:** opening a rigged version to edit it again (`model.py` refuses a master with a skin: it needs the
  skin's joints and inverse binds read back into bones with heads and tails, JOINTS_0 and WEIGHTS_0 into the weights,
  and each clip's samplers back into keys, whose eases are lost; the session's selections are not in the file); painting a new texel (the tongue is the rust the dog's
  texture has, Slice 4); joining after a cut (D45); the hen's hat placement (the cold agent's, left as it saved it).

### D47. Thin, open and slatted things get their colours matched too

- **Decision:** the colour match (generator.md 7.10) also takes a drawn view whose outline lies close to the mesh's (a gap
  of at most 4 px of 160 between them, and 0.85 of both within 2 px of the other), not only one sharing 0.75 of its area.
  Views that fit before still fit. The gap is the area between the outlines over their length: about half how far a
  solid outline is moved, so it is not a distance.
- **Reason:** the owner, 2026-12-18, said yes ("both") to fixing the second park bench's iron legs, painted teal where they
  were drawn near-black: the match quit with "no drawn view fits the mesh" though its front lined up with the drawing. A
  slat or leg a couple of pixels off loses half its shared area, so both benches shared 0.63 to 0.73. Our own picks, not
  the owner's words: measuring the gap between the outlines, and the 4 px and 0.85, set on 13 town and farm sources
  (true views of both benches a gap of 2.6 to 3.7 px; drawings against another kind of thing's mesh 4.2 px at the nearest).
- **What it lets through** (measured 2026-12-18 by turning the paint meshes against their own drawn views). Each outline
  is stretched to its box before it is scored, so a shift or a change of size is not seen; only a turn is. The second
  bench's front and back still fit turned 15 degrees, the first bench's front turned 30, an oak's front turned 30; from 45
  degrees they do not, and at 90 no view of any source does. The old rule already took the truck turned 30 to 45 degrees.
  A bench's front and back outlines mirror each other, so a bench built facing backwards fits either way: the second
  bench's source step had warned its facing was unclear, and its colours rest on that facing (harmless there, both sides
  being the same materials). One bench's drawing also fits the other bench's mesh: a drawing of another thing of the same
  kind is not told apart.
- **Not done by this: the legs are not black.** The match moves hue only, so the second bench's iron is a plain grey at
  the lightness the generator painted (Lab 31 to 36 in the paint; drawn 14 to 25), not near-black; the first bench's
  paint gave iron and wood one olive, so its legs turned brown with the wood (one shift a colour, until D69). A rule taking a colour the drawing has
  near-black down to the drawing's lightness was tried and not kept. From the fitting views (front and back, where the
  legs are a few pixels wide) it took the iron only to a median lightness of 28 (24 when learnt at 1 px of blur instead
  of 3), and it also lowered the paint it touched elsewhere, by a median of 8 on 49% of the cart's texels, 7 on 78% of the
  street lamp's, 3 on 68% of the truck's and 2 on 13% of the oak's (its shade). How much darker the drawing is than the
  paint does not part them: the cart's difference is larger than the bench's. The second bench's side view, where most of the iron is, is drawn at an angle and does not fit. Black
  legs need their own decision: a darkening rule that also moves other accepted things, or another way to read the iron.

### D48. Round parts stay round when the model is cut down

- **Decision:** the cut keeps round parts round: a wheel comes out as an even polygon with flat faces, not a lumpy crystal,
  at the budget its kind gets.
- **Reason:** the owner, 2026-12-18, said yes ("both") to making the reducer keep round parts round, after the truck's
  wheels were 5 to 7 sided crystals at 1,106 and at 2,000 triangles (D34's "known not to be enough").
- **Our picks, not the owner's words** (generator.md section 13, "Round parts"): `sculta reduce` finds round parts (a band
  of surface whose normals meet one axis parallel to the box's, three quarters of the way round, with a flat end or at
  least its radius long), gives them 8 to 16 even sides by size and budget before the collapse, flattens their flat ends and
  weighs them 4 times; parts at a slant, thin rings such as spoked wheels' rims, and tapered legs are left as they were. An
  end something goes on from (an axle, a body) is not flattened. Flattening the truck's inner wheel faces pressed what
  stands past them onto them and drew part of the hubs' pits towards them; the cut at 2,000 had 12 crossing triangles and a
  slit across a wheel. Leaving those ends as they are removed both.
  Measured: the truck's wheels 10 to 12 sides at 2,000 and 8 to 9 at 1,107, outer faces 87% to 100% flat at 2,000 and 70% to 96% at 1,107, the
  shared outline 0.993 to 0.990 and 0.989 to 0.985; crossing triangles 0 at 2,000 (vehicles' budget), 4 on the body at
  1,107 (4 before too). The hen, dog, cart, gate, oak, lamp, trash can and bench have none found and cut to the same bytes
  as before.
- **Not done, and worse at 1,107 than the first try:** there one wheel's outer face has a crease from the hub to the rim,
  where the hub's pit closes, 4 crossing triangles came back (on the body, as before rounding) and the outer faces are 70%
  to 96% flat (94% to 97% in the first try). At 2,000 the front hubs keep a small pit. Only the truck has round parts
  found, so it is the only evidence.

### D49. Paint new colours: `paint` and `recolour` change one part and nothing else

- **Decision:** two edit commands give a selection a colour the texture does not have. `paint` lays one flat colour.
  `recolour` moves the part's paint toward a colour and keeps each texel's difference from the part's mean, so drawn
  shading, grain and speckle stay. Neither changes anything outside the selection:
  - **Footprint.** A triangle's footprint is every texel square its texture triangle overlaps by more than 1e-6 of a
    texel: what nearest sampling can show on it.
  - **Owned or moved.** A selected triangle whose footprint shares no texel with an unselected one is painted where
    it is. One that does (on the part's border inside its texture island, a mirrored half, a cap or added part that
    took one texel of the body) gets its own copy of every texel it reads, in all four maps, in free space. Its
    texture points move with it; its corners shared with other triangles get copies. Faces of one texel that share
    the same texel move together.
  - **Placement.** Each mover's own shape (not its box), grown by the padding, goes to the first place in row order
    where it lands only on texels no triangle touches (one FFT correlation per mover, largest first). Only when no
    straight place fits is it tried turned 90, 180 and 270 degrees. A turn turns the normal map's tangent-space x and
    y with it (exact in 8 bits: a swap and one 255 - v). The moved triangles' tangents are worked out again.
  - **The other maps.** Normal, occlusion and metal-roughness are never changed in place, only copied with a moved
    triangle, so a painted part is still shaded by the bake. Paint never makes anything metal (the `metal` command does, D65).
    Nothing is baked again.
  - **The colour grid.** Painted and recoloured values snap to the bake's colour depth (`bake.sculta_bake.color_bits`,
    6 on the three copies measured: multiples of 4, at most 252); with none, to whole numbers.
  - **Recolour's maths.** In OKLab (Björn Ottosson's): L' = L + s (t_L - r_L) and (a', b') = (a, b) + s (t_ab - r_ab),
    r the part's mean, t the target, s the strength. A colour out of gamut keeps L' and loses chroma (bisection
    toward grey). The answer gives the lightness correlation and spread ratio before and after, and the share at a
    channel's end: information, never a limit. (Changed by D51: the colour step is made again until the mean lands,
    and `clipped` counts texels out of gamut or past black or white.)
  - **The session holds the maps.** A changed map is kept in `model/tex/<map>.png` and listed in `state.json`
    `maps_changed`, so undo, rollback, a new worker and save carry the paint with no change in the core. Save writes
    the changed images from the session's pixels as PNG in the image's own mode and keeps every other image's bytes.
    asset.json gains `master.maps_changed`; `material.delit` stays as declared (an AI's paint carries no light).
  - **A full texture refuses.** No place for a mover refuses the whole command, changing nothing, and says how many
    triangles did not fit and the texels they need.
  - Edited versions still get no game files when saved (unchanged, D36). A painted master is a plain master (same size,
    four maps, nearest), so whatever makes them later needs nothing for paint.
- **Reason:** the editing plan (D33 to D36) and the rows after it name new colours as the next slice: "painting new texels
  is Slice 4" (D42), "new colours need Slice 4's paint" (D43), and D47 ends "Black legs need their own decision". The
  owner's own words for this work are not on record. The yes relayed with this build ("next editing step: yea")
  answered a note that named rigged game files as the next editing step, so it is not a yes to painting; whether
  painting is the step meant is open with the owner before this lands.
- **Our picks, not the owner's words** (measured 2026-12-18 on copies of a park bench, the farm dog and the hen, with
  scratch scripts while the slice was specified; the built commands were then run on the bench copy: the grey iron below
  0.3 m, 515 triangles, painted [24, 24, 28] with 87 border triangles moved, none turned, no texel an unselected
  triangle reads changed in any map, and check_master passed the saved master with MikkTSpace):
  - **Only border triangles move, each by its own shape.** Every texel conflict was with an unselected triangle in the
    same island (74 on the bench's iron, 19 on a band round the dog's neck); none with another island. Moving whole
    islands as boxes, the first try, failed on all three (bench iron 4 of 14 groups, the hen's red parts 2 of 6, the
    dog's neck bands 2 of 2: their padded boxes reach 70 x 125 texels where the largest free square is about 47).
    Moving each border triangle's shape fitted the scratch script's test selections: bench iron (74 movers of 650),
    the bench's legs (71 of 491), the hen's red (23 of 26), and dog bands (8 of 10 straight, all 10 with quarter
    turns). Moving the border's corners inward instead cleared only 29 of the bench's 74 conflicts and 3 of the dog's
    19. **The built commands fit less on the dog:** bands across its body at 0.62 to 0.82 of its length, 3 cm deep,
    all 5 fit (25 to 74 movers, 3 of them with 2 to 5 turned); 6 cm deep, only 1 of 5 (the others refused, 3 to 27
    border triangles with no room). A saved master holding turned triangles passes check_master with MikkTSpace,
    normal_green OpenGL.
  - **Padding 1 texel.** Nearest sampling needs none; one keeps a part's own colours beside it if an engine makes
    mipmaps anyway (C10, untested on Roblox); 2 failed one dog band even with turns.
  - **The bake's own grid**, so a painted part does not read as finer than the rest.
  - **Additive OKLab lightness.** In the scratch script, bench iron toward [20, 20, 22]: lightness correlation 0.989
    and spread ratio 1.03 (multiplicative L: 0.947 and 0.45, the shading flattened); the hen's comb toward
    [150, 20, 30]: 0.996 and 0.95 (multiplicative 0.993 and 0.77). With the built `recolour`: the bench's grey legs
    (515 triangles) toward [20, 20, 22], mean [81, 79, 72] to [20, 19, 21], correlation 0.996, spread 1.03, 0.2% at a
    channel's end, saved over HTTP as the next version with 0 FAIL; the hen's red (26 triangles, `paint` within 90 of
    [216, 54, 62]) toward [150, 20, 30], mean [176, 66, 73] to [138, 29, 41], correlation 1.00, spread 1.01, but 75% of
    its texels at a channel's end: that red is out of gamut darker, so its chroma is cut and it lands short of the target
    (fixed in D51: the same comb toward [135, 12, 24] now lands at [133, 11, 26]).
  - **180 s for paint and recolour** in the core: the footprints loop over triangles in Python.
- **What it costs:** a moved triangle makes a texture seam along its edges (exact copies, so nothing shows under
  nearest sampling), and `reduce` never folds across a seam (D42), so a painted part reduces less freely. Repeated
  paints use free space; texels a mover left behind come back only when no triangle reads them. Free space measured
  at least 2 texels from anything in use: bench 26%, hen 19%, dog 17%. On the dog the room runs out first: one large
  triangle of its flank (about 670 texels with padding) finds no place on its own (the largest free square is about
  51), and 4 of 5 bands 6 cm deep are refused. A red collar band on the dog fits only narrow (3 cm), until the
  texture can grow.
- **Open for the owner:** growing the texture when it is full (it changes the asset's texture size, a choice per asset,
  D28, and needs every map, `settings.size`, the save's `--size` and asset.json's `textures` changed together). Whether
  painted iron should be metal was open here too: settled by D65.

### D50. Select by a picture: `lasso`, `pick` and `linked`, and the `pick` command

- **Decision:** three `where` keys select what a picture shows, so any command takes the result by its selection name,
  and one read-only command, `pick`, says what lies under a pixel.
  - **One camera.** `look`, `lasso` and `pick` share one camera function (`lasso.py`): the frame when opened joined
    with the bounds, the named view turned to the model's front, or `{from, at}`. At rest only.
  - **`lasso {view, points, size, through}`.** A triangle is inside when its middle projects inside the polygon
    (even-odd rule, picture pixels, (0, 0) the top-left, y down), as every `where` takes a triangle by its middle.
    With `through: false` (the default) only the triangles seen there: those owning a pixel whose centre is inside the
    polygon, or, for one smaller than a pixel, with its middle within 0.5% of the view's depth span of the nearest
    surface there.
  - **`pick {view, at, size}`.** The one triangle seen under that pixel.
  - **`linked {from, within}`.** Grows from a where across shared edges (welded spots, so never across a cut or onto
    another piece) to each neighbour whose paint is within `within` of the start triangles' mean paint.
  - **The `pick` command** answers the triangle, the point and face normal, the colour shown, its piece, the selections
    holding it and `depth_m` (metres behind the model's nearest point in that view), or `{triangle: null}`.
  - **Pictures.** A `select` with a lasso or pick also answers that view with the polygon or point drawn and the
    selection marked, so an AI sees what its pixels meant. On a `look` sheet the k-th view starts at x = k * size;
    `select`'s zoomed pictures are no view's camera, and the help says not to lasso on them.
- **Reason:** the same plan as D49: "paint the bench legs black" needs the legs selected, and a part drawn in a picture
  is how someone who does not code, and an AI reading a picture, names one.
- **Our picks, not the owner's words:** the 0.5% depth rule for triangles smaller than a pixel; `linked`'s default
  within 90, the same as `paint`'s; 120 s in the core for `pick` and `select` (a select may now draw a view).

### D51. Review of Slice 4: paint by place texel by texel, recolour lands its colour

- **Decision:** three changes after an adversarial review of D49 and D50 and three cold agents' runs (a bench, the dog
  and the hen, each on copies):
  - **`clip` on `paint` and `recolour`.** An optional where made only of places in space (`box`, `sphere`, `plane` and
    their `and`, `or`, `not`) is tested per (triangle, texel) pair at that triangle's own point for the texel centre
    (barycentrics clamped to it for an edge texel; a texel whose centre lies inside some triangle reading it is judged
    only by those). A triangle is touched when one of its texels is inside; a texel is coloured when a touched triangle
    reads it inside. A touched triangle moves only when a texel that will change is also read by a triangle that is
    not touched (a mirrored half outside the clip, the rest of the selection, the rest of the model), so a clip moves
    far less than a selection of the same band. A padding texel follows its nearest footprint texel. Keys that take whole
    triangles (`selection`, `piece`, `paint`, `lasso`...) are refused in a clip with the advice to put them in the
    selection; a clip holding no texel of the selection is refused.
  - **`recolour` lands its colour.** Lightness still moves by the plain step (shading kept, D49). The colour (a, b)
    step is made again, up to 12 times, until the part's mean (a, b) is within 0.001 of the goal, keeping the best, so
    texels that lose chroma out of gamut no longer leave the part short of the colour asked. `clipped` now counts the
    texels whose new colour was out of gamut or past black or white, not those at a channel's end (a strong red has
    green at 0 and is not clipped).
  - **Maps of another size refuse a move.** A moved triangle copies the same texel of every map; when a map is not the
    base colour's size the command is refused, changing nothing (all copies measured are 512 x 512 in all four maps).
- **Reason:** the dog's cold agent was asked for a collar a few texels wide. Paint colours whole triangles, so it
  subdivided the neck (1,106 to 1,614 triangles) and the band still had jagged edges along triangle edges (its picture).
  With a clip the band's edges follow the planes at the texture's own grain and the triangle count is unchanged. The
  hen's agent asked for [135, 12, 24] and got [127, 16, 31] with "80% clipped" that it could not read; on a test atlas
  the same target now lands within 0.009 in OKLab (it was 0.05 short). Run again over HTTP on fresh copies: the dog's
  neck (70 triangles, no subdivide) painted [220, 20, 30] with a 3 cm clip between two tilted planes, 6,907 texels, 49
  border triangles moved (1 turned), a straight band all round, 1,106 triangles, saved with check_master 0 FAIL, and
  reopened with its paint (a second recolour moved nothing). Judged per pair (above), the same collar on a fresh copy
  painted 5,515 texels with 20 border triangles moved (4,934 texels, none turned) and saved with 0 FAIL; the hen's comb (17 triangles) toward [135, 12, 24] landed
  at [133, 11, 26] with lightness correlation 1.00, saved with 0 FAIL and 0 WARN.
- **Our picks, not the owner's words:** 12 passes and 0.001 for the colour step; the clamped nearest point for a texel
  whose centre lies outside every triangle that shows it; padding taking its nearest footprint texel's side of the clip.
- **Not fixed:** 6 cm bands across the dog's body with a clip are still refused (2 to 11 large flank triangles find
  no room): a mover copies its whole footprint. Growing the texture stays open for the owner (D49).
- **A clash it does not separate:** a texel two touched triangles read, one inside the clip and one outside (a band
  that crosses a mirror seam at an angle), is coloured for both.
- **What it costs:** near pure black or white the lightness cannot move by the whole step, so shading is squeezed
  (toward [0, 0, 0] on a test atlas: lightness correlation 0.80, spread 0.57); `detail_kept` shows it, and the help
  says so. A clip is tested at each texel centre, so its edge is as fine as the texture
  (on the dog's 512 px atlas a few millimetres), stepped at that grain, as PSX textures are.

### D52. Rigged models export as one animated .glb; every finished version gets its game files

- **Decision:** a rigged version's Unreal and Roblox files hold one animated `.glb` (glTF binary with the skin, the
  joints and every clip), made the same way the app makes a made version's files. Every finished version, rigged or
  not, edited or not, gets its game files for each engine: `edit_save` writes them in the background after the save, and
  `write_files` writes them for a version that has none (an edit saved before this). The state "not made for rigged
  models yet" is gone; s&box alone was left open (D53) and gets an FBX since D67.
- **Reason:** the owner, 2026-12-18, asked "Before I build that, which file should rigged models export as?" with the
  pick "one animated .glb (glTF) for all three engines" and the other option "animated FBX, the older standard every
  engine takes. It is harder to make without Blender, and we keep Blender out of the flow", answered "Go with your pick".
  The brief added: only an engine that truly cannot import an animated, skinned glTF gets something else, named as its
  own decision.
- **What the engines document** (each quote re-read at its source 2026-12-18):
  - Unreal: Epic's glTF translator "support import of texture, material, static mesh, skeletal mesh" and implements
    `GetAnimationPayloadData` (https://dev.epicgames.com/documentation/unreal-engine/API/Plugins/InterchangeImport/UInterchangeGLTFTranslator).
    Whether each glTF clip becomes its own AnimSequence is not stated; `import_unreal.py` checks every clip came in.
  - Roblox: the specifications page: "A vertex can not be influenced by more than 4 bones or joints", bones "must be
    frozen", "The root bone or joint should always be set to 0, 0, 0", "Do not apply influences to the Root bone or
    joint" (https://create.roblox.com/docs/art/modeling/specifications). The Animation Clip Editor: "you can now import
    both FBX and glTF files", "We also now support importing multiple animation clips in the same file at once", saved
    to `ServerStorage/RBX_ANIMSAVES`, and "a separate step is still required to upload them to Roblox"
    (https://devforum.roblox.com/t/studio-beta-animation-clip-editor-improved-importing-and-gltf-support/4260501).
    "Custom is useful for when you want to create non-humanoid characters with custom rigs"
    (https://devforum.roblox.com/t/animation-import-improvements/4775593). The same specifications page still says "Only
    a single animation track can be exported with a mesh or model"; the Clip Editor posts are newer.
- **How:** `stages/export/master/rig.py` bakes the exporter's quarter turn about up and its scale (the real height, and
  studs for Roblox) into the vertices, each joint's rest pose, the inverse bind matrices (S B S^-1: the bind is kept
  exactly) and every key of every clip, CUBICSPLINE tangents included, with no turned or scaled parent node. Its tests
  skin the written file at rest and at every key of every clip and compare it with the master turned and scaled (the dog
  and its Bark: 50 poses; a made-up two-joint, two-clip box with a moving joint, CUBICSPLINE and STEP keys). Textures are
  the props' maps texel for texel, nearest. `check_unreal.py` adds the rig and pose rows; its round trip now checks the
  maps with the model's own triangle count (an edit has no budget, D41). `rewrite.py` writes a version with no engine
  folders for the first time (the exporters `exporters` names, at the height when there is one). Static props come out byte for byte as before.
- **Our picks, not the owner's words:**
  - File names: Unreal `SK_<stem>.glb` (props keep `SM_<stem>.glb`), Roblox `<stem>.glb` as props. Unreal imports with
    Import Skeletal Meshes, Import Animations, Import Bone Tracks and Create Physics Asset (setting
    `create_physics_asset`, on), and skips the static build, Nanite and box collision.
  - Roblox's root at the origin: a root that moves no vertex (the dog's) is put at 0, 0, 0 and its children take its
    offset; a root that moves vertices, or that a clip turns or scales (an edit may key the root bone), gets a new joint
    `root` (or `Root` when that name is taken) with no weight at the origin above it. No joint moves in the world either way. Studio drops joints with no weight unless "Keep Zero
    Influence Bones" is on; the manifest's steps say to turn it on, and whether the root survives is unconfirmed.
  - A failed export after an edit does not undo the save: the version stays, its files read failed with the tool's words,
    and `write_files` tries again. A version shown in the app with no files and nothing writing them asks once.
- **Not tested in an engine:** nothing here was imported into Unreal or Studio. Each manifest lists what only the
  engine can confirm (several clips from one file, the root kept, the facing, KeyframeSequence or CurveAnimation).

### D53. s&box gets no rigged files until its own format is chosen (replaced by D67)

- **Replaced by D67** (2026-12-28): the owner said yes to FBX, and we write it ourselves. What follows is how it stood.

- **Decision:** a rigged version has no s&box folder. `export_sbox.py` answers "not made" (exit 3) with plain words
  pointing here; the app shows its files for Unreal and Roblox and a note, never a failure.
- **Reason:** the D52 brief: "Only if an engine truly cannot import an animated, skinned glTF does that engine alone get
  something else (FBX), and that would be named as its own decision." s&box's ModelDoc page lists "DMX (should be
  version 22?), and SMD (technically deprecated, but usable)" and "FBX, OBJ, VOX", "Multiple animations per FBX file",
  and no glTF (https://sbox.game/dev/doc/editor/model-editor). In Facepunch's public source the skeleton and clip
  importers take FBX, DMX or SMD only; the model file picker lists glb since a 2026-12-13 rewrite, but whether the
  compiler reads a glb's skin and clips cannot be seen. s&box runs on Windows only, so nothing was tried here.
- **Open for the owner:** FBX (our pick: the only format s&box documents with several clips per file; needs our own
  writer or the Autodesk FBX SDK, whose licence must be checked), DMX (Valve's text format, version unclear), or SMD
  (simplest, but only the clip importers take it). A cheap check on the Windows PC first: point a ModelDoc model at the
  dog's `.glb` and see whether its bones and Bark come through.
- **The owner on the PC check, 2026-12-18:** "don't have time for this". So s&box keeps no rigged files until a format is
  picked without that check.

### D54. `smooth` evens out a selection

- **Decision:** the edit tools (D41) gain `smooth`: the spots inside a selection move to the smoothest surface that meets
  its surroundings (the bi-Laplacian over the edges is zero at each), all the way or a share of it (`amount`). The
  selection's border and open edges stay, and no triangle, texture point or skin weight changes.
- **Reason:** the farm dog's chest. The generator built a ledge across it, in the dense mesh too, that the four drawn
  views do not have, and it flapped when the dog walked. No tool could take it off: `transform` moves a part whole, and
  `delete` with `fill` loses the paint there.

### D55. `walk` makes a walk for any four-legged rig

- **What:** one edit command makes a looping walk from the animal's own legs and real height (`stages/edit/walk.py`). It
  replaces the walk in the animate step too, where the tail also swings on that step's springs. (The trot was still the old
  one then; it has a maker of its own since D81.)
- **Even:** both sides do the same thing half a cycle apart. A generated model stands its feet unevenly, and a walk built
  on that limps, so a pair of legs shares one place to stand and one resting foot angle.
- **Paws:** one smooth arc over the ground, the heel up before the paw leaves. The walks before this let a paw hang and
  then dropped it about 4 cm in one frame.
- **Back:** it bends once a step, 7 degrees with paws and 3 with hooves (a hooved animal's back is stiffer). `back_bend`
  changes it. A pick by eye, not a measurement of real animals.
- **Speed:** the clip is saved with its forward speed. Clips made in a session were all marked as standing still before.
- **Read on:** a dog, a horse and a pig, all generated. No clip, video or model is read; the angles are picks, set by eye
  against a CC0 fox walk (Mesh2Motion) and a generated video of the dog.
- **When it does not fit:** a paw that stands high on a short leg is set down only as far as a real stride allows, and
  `notes` in the answer names it. A bone put between a leg's bones, or between root and hips, is refused by name.
- **Known limits:** skin at the top of a leg still stretches about 3 times at worst (the weights, not the walk). Two-legged
  animals were refused; a figure on two legs has a walk of its own since D70.

### D56. The trunk's skin follows the spine, not the legs

- **Problem:** Stephen on the horse's and pig's walk: the back still squeezes and convulses. It was the skin, not the
  motion: with the walk's own back bend at 0 the back moved as much. `skin_auto` gave each spot to its nearest bone, and
  a shoulder blade lies just under the skin while the spine runs through the middle of the body. The trunk's bones
  held 24% to 35% of the top of the back on a dog, a horse and a pig; the blades and thighs held most of the rest.
- **Decision:** the trunk is weighed a second time without the leg bones, and the leg bones' weights fade into that
  with distance over the skin from the top of each leg, to nothing at half the leg's length (`LET_GO` in
  `stages/edit/skin.py`). What a leg lets go of goes to the body, never to a tail hanging beside it. The walk also
  turns the hips off again over three back bones, not at one.
- **Measured** (how far the top of the back moves out of its own shape in the walk, median, master size): dog 25 to 10 mm,
  horse 27 to 6 mm, pig 34 to 4 mm. The belly keeps its shape too. Values of `LET_GO` from 0.35 to 0.75 give the same back.
- **Known limits:** a model skinned before this keeps its old weights until `skin_auto` runs again. Skin at the leg
  tops still stretches (2.4x to 3.2x at worst) and a few more triangles fold over there (4 to 7, from 1 to 5). The base of the horse's tail
  still stretches 3.6x.

### D57. The haunch swings from the hip and the belly stays with the body

- **Problem:** Stephen, after D56: the pig's and horse's thighs do not look as if they move, only what is below them, and
  the under belly and crotch still squeeze. The upper half of the haunch followed its thigh by 3% (pig), and the skin
  between the legs was held up to 80% by legs that pull it opposite ways.
- **Decision:** what each leg moves on the trunk is a region in the animal's own proportions, not a distance over the skin
  (this replaces D56's `LET_GO`): the outer side round the thigh or upper fore leg, from the knee to just above the
  leg's own joint, evened out over the skin, and nothing at the middle line (`leg_hold` in `stages/edit/skin.py`). The leg's own bones share
  that skin alone. `rig_auto` puts the hip joint 65% of the way from the stifle to the top of the rump (it was 45%, a
  thigh so short that it had to swing 89 degrees on the horse; now 70).
- **Measured** in the walk, D56 against now, median mm at master size (thigh skin half way up; crotch): pig 48 to 74, 50 to 5;
  horse 73 to 99, 49 to 24; dog 44 to 57, 14 to 8. The belly moves 3 to 4 (horse 24 before). The back is as it was in D56.
- **Known limits:** the skin gives over a shorter way, so the most stretched edge is worse on the pig (3.2x to 4.7x) and
  dog (2.4x to 3.8x), inside the leg tops, and the pig's flank shows a small crease at full forward swing. The shares are picks,
  read on a dog, a horse and a pig. Animals rigged before this need `rig_auto` again for the hip joint, `skin_auto` for the skin.

### D58. An agent presents models, before and now, in the app: `present`

- **Problem:** Stephen: "I also wish that this before and after could be shown in the pipeline app, as this kind of work
  will always be part of the pipeline process. Feels like there should be drive toolls for that for claude's to be able
  to present stuff to me, even if it's multiple different models". `show` (D19) puts two saved versions of one asset
  side by side, standing still. A changed walk on three animals, not saved yet, could only be shown as pictures outside the app.
- **Decision:** one command, `present {title, by, items}`: 1 to 12 items, each a name, a `now` and maybe a `before`. A
  model is a saved version, an open edit session (as it is now, or as it was: as opened, at a checkpoint, some changes
  ago) or a .glb file. Nothing has to be saved to be shown. The app copies every model as it is asked, so a
  presentation outlives its session or file. It keeps the newest 20.
- **It comes forward as `show` does:** at once, or as one line under the top bar while a note is typed. A window that
  opens later finds it. An agent that corrected something sends `replace` with the first one's id; only its own.
  Another agent's comes forward over the one that is open, which stays one step back.
- **The screen:** one row per model, Before and Now under one camera and on one clock. Both sides of a row are always at the
  same share of the clip, also when one is longer; then both lengths stand under its name. Each row is framed to its own size,
  before and now at one scale, for the whole clip and from every side. The light goes round with the camera. Play or
  pause, normal or slow (a third), and a clip picker when there is more than one clip. Each tile says which model it is
  ("Version 3", "edited from Version 3", a file's name); a row says so when it opens on another clip than the others,
  or one side has not got it. A row without the picked clip stands still and says "No Attack_2" (corrected 2026-12-31: it went back to
  the clip it opened with, and a gallop was taken for a lunge). One row is drawn as coarse as the light table; two or more at one screen pixel each, because
  their tiles are a half or a third as tall.
- **Left out:** accepting, notes and a list of past presentations. It is for looking; judging stays on the light table.
- **Known limit:** an agent gives its own name (`by`), so `replace` stops a mix-up, not a liar.

### D59. The barrel stays stiff, and a hooved animal walks on straighter legs

After D57 the horse's belly still crumpled in front of the haunch each time a hind leg came forward. Two causes, both
general:

- **Skin** (`skin_auto`): a leg's hold faded out over 2.6 half-widths along the body, so the flank was dragged along by the
  thigh. It now holds fully to 0.8 and is gone by 1.6, with less evening out afterwards (0.08, was 0.14). The thigh
  slides past the barrel instead of folding it.
- **Carriage** (`walk`): every animal walked in a dog's crouch, which keeps the knees forward and in the belly. `CARRY`
  now holds the carriage per body plan. Hooved: body 2% of hip height lower than standing (paws 4.6%), hind hooves
  lifted 8% (12.5%) and set down 11% further back.

Median and worst movement of the barrel's skin against the spine, mm: horse 56 and 100 (90th percentile and worst) to
16 and 43; pig 56 and 171 to 14 and 144; dog 45 and 195 to 31 and 165. The horse's thigh now swings from 24 degrees
back to 43 forward (was 7 back to 63 forward).

The cost: the change from leg to barrel is sharper, so on the dog the skin right at that edge folds more (10.4 degrees
on average, was 8.3; horse 5.5, was 5.1; pig 7.2, was 7.5), and the pig's stride is 6% shorter than asked.

### D60. Upper leg joints in the flesh, a hind leg led by its thigh, and skin made over muscle

- **Problem:** the front leg was stacked like a post with its elbow at the skin, the pig's knee sat almost on its hock
  (thigh 2.4 times the shin; a real pig 1.14), the shoulder blade turned 34 to 39 degrees (a dog's about 17 to 21), and the
  thigh got whatever was left once the paw's path was drawn: the dog's was most forward half way through the swing, the
  horse's swung 70 degrees (published 25 to 30). Stephen on a prototype with moved joints and a led hind swing:
  "insanely better".
- **Joints** (`upper_joints` in `stages/edit/body.py`): shoulder, elbow, hip and stifle at a plan's proportions and standing
  angles, each side by itself, at least half the leg's half width under the skin where there is room.
- **Motion** (`motion.py`, used by the walk and the trot; for the trot D81 has replaced the footfalls, the paws' paths, the fore legs and some limits): the blade turns about half as far in the walk, two thirds in
  the trot. The thigh follows a curve per gait and plan (`THIGH`): paws, a Whippet by X-ray; hooves, keys inside a horse's published
  range and turning points, because no full curve is open. The paw keeps its path; the foot's own turn makes the thigh's lean
  fit (`lead_thighs`), and where the leg cannot reach the thigh gives way. Footfalls and stance shares are as before. A dog's hind
  paw swings lower than first tried (9% of hip height, was 11), so its shin comes less near level. A hooved leg lands and stands on an
  open hock (`HOCK_DOWN`): the first version set the horse's hoof down far ahead of a folded hock, its cannon slanting 29 and 39
  degrees forward. Now 27 on both sides, for 8 to 11 degrees more thigh swing.
- **Measured** in the walk, left / right, degrees: thigh swing dog 50 / 45 to 43 / 43 (published 42), horse 67 / 70 to 45 / 49, pig 48 / 48
  to 36 / 36 (published 20). Tightest stifle 82 / 79 to 100 / 93, 88 / 87 to 101 / 103, 82 / 86 to 99 / 101. Blade 34 to 39 down
  to 18 to 20 (21 to 24 in the walk on hooves since D78). Hind paws clear the ground by at least 4.6% of hip height
  (dog), 4.0% (horse) and 4.8% (pig) through the middle of the swing.
- **Skin** (`skin_auto`, `muscle.py` and `muscle_*.py`): moving the bones was not enough; with the old weights the dog's
  front legs clipped more than before. Now a soft body of tetrahedra fills the animal, held by a rod round each leg bone, thick
  muscle round the thigh and upper fore leg, a sheet on the shoulder blade and a stiff trunk. It is solved in 28 moments
  of the animal's own walk and trot and 9 fixed poses (sitting, folded, grazing and so on), and the weights on the same bones, at most
  four a spot, are fitted to its skin. Nothing is added to the file. Head, throat, tail and the lower part of each leg (below 0.62 of the elbow's or
  stifle's height) keep their weights (only the foot does since D78). D62 changed how the skin of the upper fore leg is fitted. When the soft body fails or gives a worse skin than the old one in the walk and trot (the fixed
  poses are fitted to but not judged, so a skin a little worse in `eat` or `sit` can still be kept), a plain rule is used (the outside of the
  upper leg goes with its bone, the rest relaxes), and when that is worse too, the old weights; the answer's `leg_tops` says
  which and why. Other rigs, bones placed by hand and `weights` work as before.
- **A correction to the joints while joining the two:** the dog's shoulder stood at 132 degrees, so upright that the walk pushed the elbow
  112 mm back into the flank. No skin could hide that: the plain rule and the muscle buried as much. It now
  stands at 116 (a walking dog's goes from 112 to 144), with every elbow 0.12 of the upper leg behind where the leg leaves the
  body (was 0.06), and the elbow goes back 97 mm.
- **Measured** on every frame, before (D59) to now. Stretched is the share of skin round the leg tops over 1.5 times or under 0.67
  of its size; buried is skin inside the body, cm2, mean:

  | | stretched, fore | stretched, hind | buried | most triangles turned over |
  |---|---|---|---|---|
  | dog, walk | 22% to 8% | 24% to 3% | 59 to 4 | 15 to 1 |
  | dog, trot | 24% to 12% | 21% to 7% | 66 to 7 | 11 to 3 |
  | horse, walk | 26% to 6% | 13% to 1% | 176 to 57 | 8 to 0 |
  | horse, trot | 24% to 14% | 14% to 2% | 91 to 49 | 11 to 0 |
  | pig, walk | 30% to 11% | 13% to 1% | 51 to 0 | 5 to 0 |
  | pig, trot | 33% to 19% | 14% to 2% | 57 to 4 | 10 to 1 |

  What is left on the horse is mostly its tail passing through the hind legs. The prototype dog that was liked had 8% and 6%
  stretched and 11 cm2 buried in the walk.

- **Costs** (D62 has today's)**:** 39 to 57 processor seconds for each of the three animals, all of 1,106 triangles (48 to 89 seconds by the clock on a busy
  Mac), where the old skin took a few. It grows faster than the triangles do. At 4,000 the longest way through, both ways made and
  neither kept, took 439 processor seconds and 420 by the clock on a very busy Mac; at 7,900 it took 1,145 by the clock, past the ten minutes the
  app waits for `skin_auto`. So above 4,000 triangles the muscle is left out and the answer says so.
- **Known limits:**
  - Horse and pig thighs still swing more than published (their legs run out of reach at push-off; the horse values are skin
    markers, a direction and not a law), and their hocks fold about twice as far as published. The hind shin comes within 22 to 32
    degrees of level in mid swing (a Whippet's within 32). The dog's elbow still closes to about 80 degrees (published 111 to 116).
  - `eat` is not solved: the dog buries 349 cm2 at the throat and chest (was 325), the pig 4 (was 0), the horse 8 (was 16).
    The dog's worst trot frame still buries 57 cm2.
  - 36 to 43 cells of the soft body turn inside out over the 37 poses (7 on the dog, 30 on the horse and 95 on the pig since D62); the fit smooths over them. The top of the fore leg loses
    more of its volume when it folds than the haunch does. The pig's shoulder is the weakest: 19% stretched in the trot, down to 0.69 of its volume
    (0.78 before), and a pale wedge showed at the throat in front of it when the leg reaches (gone since D62, and 16%).
  - The muscle only drives the skin; no muscle shows as a shape.
  - Measured on three animals, all from one maker. `stages/edit/run.py` still makes the old skin.
  - The seat of `sit` is a little shallower than before the joints moved. Animals rigged before this need `rig_auto`, `skin_auto`
    and `walk` again.

### D61. What is under the skin: inside parts beside it, kept or left out at the save

- **Problem:** a prototype put muscles and bones in one dog, as one mesh made for that dog. Stephen: "leave the muscles in for games
  that want to use them for gore and dismemberment, and remove them for games that don't need that", and "we can do non-flesh
  stuff too the same way". The edit worker, the check and the exporters all took a model to be one mesh.
- **The skin stays that one mesh.** Inside parts are a second store beside it (`stages/edit/inside.py`: `inside.npz`, `inside.png`,
  `inside.json` in the session's `model/`), so undo, checkpoints and a new worker carry them, and paint, shape and weights still
  work on the skin alone. With none, no file has a byte more than before.
- **A part** is a name, a region (half a leg, the head, the body), a material (a word: flesh, tendon, bone, horn, metal), a mesh and
  its weights on the skeleton that is there. All parts share one small picture. It adds no bones, clips or morph targets. A
  maker is one function that gives parts; `inside_make` runs it.
- **The anatomy maker** (`stages/edit/inside_anatomy.py`): one table of parts a body plan (paws, hooves), one code path, no number
  for any one animal. A part is written as places round a line of the body and a share of the way from there to the skin,
  so a fat pig gets fat muscles. A corner near the skin goes where the skin over it goes, a deep one with its bone. Then every part is
  pushed in until it stays under the skin in the session's clips and the skeleton's own walk and trot. A part with no room is tried
  again slimmer and round the bones, then left out, and the answer says why. The skull is slid along the head until its sockets lie at
  the painted eyes, if both are found. Bones that meet at a joint share their ends, and a sleeve and cords of tendon run across each joint. The prototype's soft-body solve, helper bones and hand-tuned meshes are gone.
- **What is not flesh** goes the same way: a row names its material, and a table of metal and wood makes parts through the same code.
  That is a test, not something the app offers: the one golem made so far (D70) has solid parts and no insides, and the lines are a four-legged body's. The
  metal rod along every bone that first proved the store is a test helper now (`tests/rods.py`).
- **Out of date:** the parts remember the joints, skin weights and skin shape they were made for. When one changes the summary says
  so, and look, present and a save that keeps them refuse until they are made again. They do not follow by themselves. A new clip
  does not count: make them again after adding one.
- **Kept or left out:** `edit_save` takes `inside`, default false. The session closes with the save, so parts left out are gone;
  the answer says so. Kept, `with_inside.glb` stands beside the master: the same skin, bones and clips, and one named mesh a region
  and material (`inside_front_l_lower_bone`), so a game can hide or drop one limb's (split at the cut places since D64). `check_master` compares the two files' skins byte
  for byte. The master and every model, texture and script file for an engine are the same bytes either way; `asset.json` and the engines'
  `manifest.json` gain an `inside` entry.
- **Engines:** Unreal gets one skeletal mesh a region on the skin's skeleton (`SK_<stem>_inside_<region>.glb`), because its importer
  may join meshes of one file; Roblox gets `<stem>_with_inside.glb`, every mesh on the same bones. s&box gets the skin without them (D67).
- **To look:** `show` in look, and on a session in present: the skin (default), inside, or half (the skin of the model's right side
  only). Half cuts a copy for the picture. The session's skin is never cut, and closed cut faces came with D64.
- **Measured** through the worker, on the animals of D60 before D62 (since then the pig has 144 parts, the others as many as here;
  made again on a busier Mac they took 281, 427 and 323 s, and one of 715,000 places was outside the skin):

  | | parts | triangles | left out | made in, by the clock | version's file, without and with |
  |---|---|---|---|---|---|
  | dog | 159 | 5,984 | 1 | 158 s | 2.16 and 3.25 MB |
  | horse | 143 | 5,476 | 4 | 137 s | 2.00 and 3.01 MB |
  | pig | 143 | 5,476 | 4 | 89 s | 1.94 and 2.95 MB |

  The skin's corners are at exactly the same places in every frame of the walk with and without the parts, and the master is the
  same bytes. Of 5,000 random places on the parts in each frame of the walk, two of 185,000 were outside the skin on the dog, none on the
  horse and two of 205,000 on the pig (at most 0.1% of its length out). The Mac was very busy; there a skin of 3,980 triangles took 430 s. With
  six more clips (sit, graze, look and others) the dog keeps 156 parts, ribcage and skull among them, and with a cut mouth and a bark
  its jaw. A clip that turns every bone 80 degrees stops at the cap, after 540 s, with many parts left out. In the walk no two bones that meet are
  more than 0.93% of the body's length apart (3.7% before).
- **Known limits of the anatomy:**
  - The upper forelegs are the weakest place. A stiff bone does not quite fit under the skin near the elbow, so the bone parts bend: up to 0.6% of
    the body's length on the dog, 0.3% on the pig, 3.5% on the horse (1.6, 3.0 and 5.1% before D62 made the skin there go with the leg). The deep
    flesh now meets round the elbow as it does at the knee; a small gap between the forearm's muscles can still open there.
  - The ribcage is stiff and the flank over it is not, so it is made small enough to keep four fifths of its depth at rest under the skin in every
    pose (`FLESH`). Without that the dog's ribs came through the muscle behind the elbow for a third of the walk (since D62). The price is a slimmer
    ribcage: on the dog about a quarter less volume. A loose strip of the muscle on the ribs still stands off the dog's side.
  - Left and right are fitted each by itself and can differ. 11 of 74 pairs on the dog, 23 of 67 on the horse and 20 of 68 on the pig differ
    more than 1.5 times in volume, about half of them in the forelegs. The skins and their weights are not the same left and right either. The dog lacks its right knee sleeve, the horse
    its right hock's. Tendon ends stand loose at some joints, and the dog's rump steps where its tail begins. A horse's tail of hair and a pig's curled tail get no parts.
  - In poses it was not fitted to, parts come through: in D60's nine fixed poses at most 1.3% of places on the dog, 1.2% on the
    horse and 2.9% on the pig (all grazing), up to 5% of the body's length out (1.1, 1.1 and 2.7%, up to 5%, before D62).
  - Muscles do not bulge. They follow the skin; their widths and depths are picks guided by old dissection books.
  - Parts overlap inside. Where a limb comes off the cut is closed since D64.
  - It was not used to shape a model's skin. That idea is open.
- **Known limits of the store:** a saved rigged version still cannot be opened again, so its inside parts cannot be changed later. Not
  tried in Unreal, Roblox Studio or any other engine; `import_unreal.py` does not import the Unreal ones, its manifest says how by
  hand. (Present drew metal parts as plain paint. Since D65 they are metal there too.)

### D62. The skin of the upper fore leg goes with the leg

- **Problem:** from the shoulder to just below the elbow the skin stayed behind while the leg turned inside it. The elbow's bone travels
  about 14 to 18% of the body's length under skin a few triangles wide, and nothing in D60's fit said that a leg's skin belongs to its leg: letting it
  lag was the cheapest way to little stretch. The fit itself moved weight at the top of the pig's forearms from the leg to the trunk (3 to 30% and 5 to
  27%). Shoulder and breast skin with some neck weight was not fitted at all.
- **The flesh** (`muscle_tissue.py`): a firm cuff round the elbow and the top of the forearm, held by both bones where they meet (`CUFF`), and
  a stiff trunk that begins deeper round the upper fore leg, so the leg slides on the ribs (`SLACK`, `SLING`).
- **The fit** (`muscle.py`, `muscle_fit.py`): the outer skin of a fore leg, from the middle of the upper arm down, is held to that flesh
  along the surface too, not only in and out (`LEG`). A wider ring of flank and chest gives way for it (`WIDE`, `LAX`), and so does the breast,
  which no longer nods with the head (`BREAST`). No skin of a leg may follow the neck. The more the neck led the breast before, the more it keeps its first weights
  (`CALM`): without that a step showed at the edge of the horse's breast.
- **Unchanged:** joints and clips are exactly those of D60. Same bones, at most four a spot, no morph targets, nothing scaled. One set of
  numbers for every animal. The hind legs get none of it directly; their figures move by at most 0.3 points. The plain rule and the old
  weights are still there when the muscle fails, and the plain rule uses the wider ring too.
- **Measured** on every frame, D60 to now. Slip is how far the skin goes from where its own bone would carry it, mean of left and
  right in the walk, in % of the body's length. Bend is how far the worst bone part under the skin of a front leg has to bend (D61), same unit.

  | | stretched, fore, walk | stretched, fore, trot | slip at the elbow | bend | buried, walk, cm2 |
  |---|---|---|---|---|---|
  | dog | 7.7% to 7.9% | 12.2% to 12.0% | 2.37 to 1.88 | 1.6 to 0.6 | 3.5 to 0.9 |
  | horse | 6.0% to 6.8% | 13.6% to 12.1% | 2.65 to 1.99 | 5.1 to 3.5 | 57 to 57 |
  | pig | 11.4% to 9.8% | 18.8% to 16.3% | 2.46 to 1.87 | 3.0 to 0.3 | 0.0 to 0.4 |

  By eye the pig gains most: the pale wedge at its throat is gone and the top of its forearm is fuller. The horse loses the crumpled skin at the
  front of its left shoulder in the trot. The dog gains a little. From a normal distance the walk looks the same.
- **Tried and left out:** other joint places (an elbow at the leg's outline stretched less, but kinked the dog's leg and changed the horse's
  timing), a still shoulder blade (it takes away the shoulder that shows), a second way of fitting (it opened a lip in the horse's breast),
  and, against the corner named below, a firmer, smaller or looser breast: only the firmest helped, by half, and the horse's walk then stretched 8.1%.
- **Costs** (D78 has today's)**:** 41 to 69 processor seconds for the three animals, 47 to 122 by the clock on a very busy Mac. The made-up animal of 3,980 triangles
  took 186 to 276 processor seconds (147 before). Its longest way through, both ways made and neither kept, took about 290 to 730 processor seconds and
  170 to 980 by the clock, the most on a very busy Mac. That is more than the app's old ten minutes, so it now waits twenty for `skin_auto`; the
  limit stays at 4,000 triangles.
- **Known limits:**
  - It is a trade (D78 eased it). The horse's walk stretches a little more than before, its worst frame 23% (was 20%), and `check_motion` now warns of its longest edge
    (1.98 times, was 1.77). Skin at the right elbow stretches more on the dog (11 to 21% in the walk) and the horse (9 to 21%), less on their left.
  - The skin still lags at the very top of the forearm, only less: of its weight, the trunk and head hold 26 to 28% on the dog (was 30 to 33), 37 and 55% on the
    horse (52 and 66), 46 and 50% on the pig (53 and 56), left and right.
  - Skin between the front legs takes more of the movement: on the horse's left 24 to 63% of it is stretched in the walk. It is mostly hidden from the side.
  - The dog's belly behind the elbow stretches more in the trot (2.2 to 5.9%), and a small fold shows close up.
  - Eating stretches the fore leg tops more on the dog (13 to 18%) and the pig (18 to 20%), and the pig's grazing pose 45 to 51%. The pig's
    shoulder and chest may still follow the neck (up to 0.4 of a spot's weight), and that is the main cause. Forbidding it brings grazing to 38%, but costs
    the pig about one point of stretch in the walk and the trot and the horse a little, so it stays.
  - A corner stands out on the horse's breast, inside the point of its right shoulder, as that leg reaches: one spot rises 2.3% and goes forward 1.8% of
    the body's length. It is there in the walk and the trot, small at normal size, plain close up.
  - The hard fold as the leg starts its swing stays; there are 6 to 17 triangles a side in each part of the leg.
  - The horse is still the weakest under the skin (its right front bones bend 3.5% and 2.5%).
  - Settled on three animals from one maker; no fourth was tried. Animals skinned before this need `skin_auto` again, and their inside parts made again.

### D63. From words, an animal's sides are drawn square-on, and the angle of a side view is measured

- **Decision:** from words, a creature's four views are asked for as square-on elevations. The angle a four-legged animal's side views were really
  drawn from is measured on every sheet; more than 15 degrees is a flaw, drawn again once like any other and named in the log and the app.
  "Four views agree" is only printed for a creature when both angles were measured and are small.
- **Why:** the farm horse's sides were drawn 45 degrees off with the front toward the viewer, the dog's and pig's 40 to 51 degrees,
  and each log said "four views agree". Generate was told they were true sides.
- **The words:** "the creature turned to face RIGHT" became "straight side elevation of its right side in strict profile, the whole creature
  turned to face RIGHT, its head at the right edge and its tail at the left", with a sentence on what a side view hides. Side views within 15 degrees, counted by
  eye and measured, the same seeds for both:

  | from words | old | new |
  |---|---|---|
  | horse, 6 seeds | 2 of 12 | 12 of 12 |
  | dog, 2 seeds | 1 of 4 | 4 of 4 |
  | pig, 1 seed | 0 of 2 | 2 of 2 |

  One more dog and one more pig, new words only: 4 of 4. Three hens and a penguin (by eye, new words only) had true sides facing opposite ways. In
  every four-legged sheet the head is in profile and the sides face opposite ways. The far front leg is mostly hidden behind the near one; the front view shows them apart.
- **From a picture the old words stay.** Another model draws there. Five hens on the same seeds: with the new words two backs were seen
  from above and all five had both sides facing one way (none and three with the old). So a four-legged animal from a picture can still be drawn
  three-quarter; the check says so.
- **The check** (`split.side_angle`, generator.md section 8): the drawer puts its animals on a floor seen slightly from above, so the pair of feet
  nearer the viewer stands lower. It does not depend on how long the animal is, which the outline does. Square-on sides measured 9 degrees or less,
  the angled ones 17 and up, and one old horse side 12. The scale (0.125) was set by eye and by the outlines of three farm models, and belongs to a camera
  tilted about 7 degrees. The farm horse, dog and pig models seen from known angles with that tilt read within 8 degrees of the truth up to 45; a tilt of 4 reads
  about half to four fifths of it and 11 a fifth to two fifths too much. No drawing says its tilt, so take an angle as rough.
- **An angle that cannot be read is a warning** for a four-legged animal: past 45 to 50 degrees the two pairs of feet run together, so the worst
  drawings read as nothing. It is not a flaw (a true side of a crocodile cannot be read either), so by itself it does not draw again.
- **Also:** two true sides are no longer called different for a strip of horizon in one cut-out; the source step does not call a model too long against a
  three-quarter drawing (today's horse got that warning, wrongly); `stages/judge/compare.py` puts any version's model beside each
  view of its drawing, from the angle it was drawn from too.
- **What it did for the horse** (one seed, all settings as before; today's mesh cut again with the present code came out the same, so the code between is not the cause; 1,106 triangles and 512 px each). Outline shared with the drawing, seen from where each was drawn:

  | | front | left | right | back | length, built and drawn |
  |---|---|---|---|---|---|
  | farm horse | 75% | 77% | 76% | 89% | 1.38, not shown by its drawing |
  | same drawing, real angles given to Generate | 76% | 79% | 78% | 89% | 1.36, not shown by its drawing |
  | new drawing | 81% | 79% | 79% | 88% | 1.24 and 1.16 |

  By eye the new one is **not better as a whole**. Better: a shorter body on longer, cleaner legs, no brown pit on the back, and all four views
  colour the paint (both sides had no say before). Worse: a smaller, smeared eye, dark false lines at the mouth, a mane that hardly differs from
  the coat and no forelock to be seen, and a black lump under the belly, which is the sheath the drawing shows. The tail is a stepped slab in all three.
  Most of the face is lost after Generate: the dense new model has a clean eye, a forelock and a cream mane. The colour match turns the mane from cream to the
  coat's pink, though the drawing's mane is cream, and the cut to 1,106 triangles smears the eye and flattens the forelock. That is not changed here.
- **Giving Generate the real angles changed almost nothing.** The 3D model had already built a believable length from the wrong angles, so
  `angle` is recorded and not passed on. That is the horse only. The farm dog's sides were turned opposite ways (47 degrees front first, 40 hind first), its tail up in
  one and down in the other, and it was built short (length 1.07; new dog drawings show 1.23 to 1.32), without a tail and with a deep hollow in its rump. The
  horse had the most forgiving of the three drawings, so a dog is the better next trial of the new words.
- **Known limits:** two-legged creatures are not measured (upright figures are since D73, birds are not), and the log says so. A crocodile did badly both ways: three-quarter and curled with the old words; with the new
  ones a true side cut off at the picture's edge, facing right in both. That was caught as sides that do not match; a cut-off
  subject is a flaw of its own since D71. No dog or pig was built then.

### D64. A limb can come off: cut places, a closed cut face on both sides

- **Problem:** the insides of D61 were for "gore and dismemberment", but a limb cut off left two hollow shells, and the game had to split
  the skin itself.
- **Decision:** a save that keeps the inside parts also puts the cuts in `with_inside.glb` (`stages/edit/wounds.py`). No new switch.
  The whole skin stays the file's first mesh, byte for byte; everything below stands beside it, unused until a game cuts.
  - **Places:** across the middle of each leg's two long bones clear of the body (`front_l_upper` is the forearm, `front_l_lower` the bone below
    it; behind, the shin and the bone below the hock), and the root of the neck and tail (`neck`, `tail`). The plane stands square to the
    bone and slides along it, the middle first, until it crosses the skin in one closed outline that parts it in two, away from the skin's corners.
    It goes further along when the face would bend, or when bone fills less than 3% of it: a forearm's bone runs out to a needle at the elbow.
    Of the places it could stand, up to nine, it takes the best of flat, bone in sight and near the middle.
  - **Left out, with why:** a place where the cut would take another limb's joints too, where bone would fill more than 30% of the face, where
    nothing but flesh would show, or where the face would bend more than 12% of its size out of flat in the clips. The shoulder blade, upper arm
    and thigh are never tried: they lie in the trunk, where a flat cut went through the ribs and the other leg on all three animals, a slab of bone.
  - **Pieces:** `skin_body`, `skin_front_l_middle`, `skin_front_l_end` ... with the skin's own material. The inside parts are split on the same
    planes and closed (`inside_front_l_middle_bone` ...).
  - **Caps:** `cap_front_l_upper_body` and `cap_front_l_upper_limb`, the outline filled using only its own corners, so a cap moves as the
    skin's edge does. A new corner lies on an edge of the skin; its weights, at most four, are fitted to follow that edge in the clips.
- **The cut face is a picture, not layers.** The plan was a flat piece per material, bone a hair in front of tendon in front of flesh. A cap bends with
  the skin in the walk, so layers a hair apart would cut through each other and flicker at a distance. So each texel asks which parts' cross-sections go
  round it, bone before tendon before flesh, and takes that colour, at twice the skin's own texel density, with fat and hide round the
  edge and marrow in the bone. The tiles sit under the parts' own picture. The parts fill only a fifth to a half of a cut through muscle, so there the
  room between is painted as the nearest muscle.
- **sculta is not used for the cut.** Its caps would have to be matched back to the skin's edges for their weights, its strict check refuses
  parts that pass through themselves, and one first try in 93 came out wrong. The cut, the outline and the fill are numpy, as D42's shape edits
  are. So the fork's loss of very thin triangles at the GLB write is not on this path, and it is still there.
- **To look:** `show: cut` in look and present draws the limbs off along their cuts. `edit_save` answers `cuts` (places, left out). `check_master`
  checks that every corner of every cap is a corner of the skin beside it, with the same weights.
- **How a game uses it** (also in `asset.json`, `inside.cuts.how`, and each engine's manifest, with `loose` and `caps` for every place):
  1. Uncut: show the skin, hide every `skin_`, `cap_` and `inside_` mesh.
  2. Cut at a place: hide the skin. On the animal show the `skin_` mesh of every piece not in the place's `loose`, and the place's body cap.
  3. The piece that falls: a second copy in the same pose, showing only the `skin_` meshes in `loose` and the limb cap, its animation stopped, carried by a simple shape.
     After a second cut further up the same limb, the old body cap goes from the animal to the lower end of the second piece.
  4. `inside_` meshes stay hidden unless the skin comes off as well: the cap closes the skin.
  - **Unreal:** a skeletal mesh for each piece and cap (`SK_<stem>_skin_...`, `SK_<stem>_cap_...`) on the skin's skeleton, each a component following the skin's
    pose (Leader Pose). The falling piece copies the pose into a Poseable Mesh and hangs on that. `import_unreal.py` does not import them.
  - **Roblox:** all are MeshParts in `<stem>_with_inside.glb`; hide with Transparency, `Clone` the model for the falling piece.
- **Measured** on D61's three animals:

  | | places | left out | made in | file, D61 and now | piece off the uncut skin | cap out of flat |
  |---|---|---|---|---|---|---|
  | horse | 8 legs, neck | tail (hair, no bone) | 9 s | 3.01 and 3.76 MB | 2.3 | 3.6 |
  | dog | 8 legs, neck, tail | none | 9 s | 3.25 and 4.11 MB | 2.9 | 5.3 |
  | pig | 8 legs, neck | tail (curled, no bone) | 11 s | 2.95 and 3.82 MB | 13.1 | 17.6 |

  The times are on a Mac busy with other work. The last two are the worst corner in any frame of the walk, in thousandths of the body's length. In every frame the skin's edges and both caps
  meet exactly. A save without the inside parts, and its Unreal and Roblox files, are the same bytes as D61's.
- **Known limits:**
  - At the moment of the cut the skin shifts by the "piece off the uncut skin" above, along the cut only.
  - Where the skin's weights change fast the cap creases: the pig's neck and forelegs are the worst. A clip made after the save was not looked at.
  - Left and right differ where the parts do (D61): the dog's left forearm shows a bone of under 1% of the face, a dot, because it is that thin
    wherever the face stays flat; the right one shows 4%.
  - The bone in a neck is small and square, because the spine is one rod there. A shank shows more tendon than a real one.
  - glTF has no word for a hidden mesh, so `with_inside.glb` opened as it is shows the skin and its pieces on top of each other: a game that takes
    it must do step 1 first. The master and the engines' plain files have none of it.
  - One plane a place, chosen at the save. A game cannot cut anywhere it likes.
  - Not tried in Unreal, Roblox Studio or any other engine; s&box gets the skin only (D67). No blood, and the paint of the skin beside the cut is untouched.

### D65. Metal looks like metal: a part is said to be metal, and only metal reflects a small studio

- **Problem:** every generated model has metallic 0 (D22: TRELLIS.2 paints about half metal everywhere, so its own metal is
  no use), nothing could be declared metal by hand, and neither the app's viewers nor an agent's pictures had anything for metal to
  reflect: a metal model was black outside one highlight in the app, and plain paint in the pictures.
- **What counts as metal:** what it looks like. Bare or worn metal is metal. A coat of paint over metal is not, and neither is
  thick rust.
- **`metal {select, on, roughness, colour, clip, bare}`** in the edit worker says so. Each texel is metal (255) or not (0). One mask
  decides metal, roughness and colour together: the selection, cut down to places in space (`clip`, D51) and to texels painted near
  one colour (`bare`: the chips in a coat of paint). Border triangles get their own texels as in D49, so nothing outside
  changes. The map's factors are worked into the map, so metallicFactor is 1 with metal and 0 without. Metal's mean roughness
  becomes 0.4 unless given, and rougher and smoother texels stay so.
- **Dark paint makes dark metal.** Metal shows only what it reflects times its paint colour, and drawn iron is nearly black. `colour`
  moves the metal texels alone toward a worn iron or tin, their grain kept.
- **The check keeps its rule:** metal only where a part is declared metal. What was missing was a way to declare one after the bake.
  The save now writes each part's name with `metal: true` in asset.json, and a reopened version keeps it. Undeclared metal still fails.
  Unreal's check rebuilds a model without its asset.json and so refused all metal. It now asks the master's asset.json.
- **The studio** (`app/src/kit/psx-viewport/studio.ts`): a floor and a ceiling with a dark line between, a wide panel round the key
  light, and two tall strips for upright faces. The floor and ceiling are never dimmer than a twentieth of the key light, because a
  lamp lights its room: without that, metal under the lantern was blacker than the paint it replaced. It is worked out in the shader from the scene's own lights, so it dims, warms and
  turns with them. No picture, no three.js environment map (that one would light every surface). It goes only into materials with metalness above 0,
  in `prepareModel`, so the viewport, twin view, lineup, thumbnails and present all have it with no new control.
- **Agents' pictures** draw the same room (`stages/edit/studio.py`, a test holds its numbers to the app's), with the corners'
  normals and the normal map. Inside parts made of metal (D61) are now drawn as metal in both.
- **Measured** in a headless browser: the dog and the hen, five pictures each under noon, lantern and overcast, and their
  thumbnails: 0 pixels different from before. A tin churn shape made for the test goes from mostly black to readable from every
  side, and holds while the light goes round.
- **On the milk churn cart** (Version 8): it has no metal churn. It is one wooden barrel, and its wheel rims are painted as wood. So the barrel's
  hoops were made metal and the wheels left alone. As drawn, near-black, the gain is small: a little sheen. With the hoops moved to
  worn iron [152, 148, 140] they read as metal at a glance at noon and overcast. Under the lantern
  they shine from some sides and are a dull warm grey-brown from others. A slab or `bare` alone also caught wood near a
  hoop (brackets, the bung): give it a `clip` that holds only the part, and a `within` wide enough for its darkest texels.
- **Our picks, not the owner's words:** the room's sizes and strengths, roughness 0.4, `bare`'s default within 90.
- **Known limits:** the studio is not the game's: an engine shows metal by its own surroundings, and one with none shows it black.
  The model does not mirror itself. No dither on reflections: the viewer dithers nothing else. `add` and `cut` caps take a texel by
  colour, so one that picks a metal texel is metal. `paint` over metal leaves it metal until `metal` with `on` false. Generation still makes nothing metal by itself.

### D66. `weather` ages a part: rust, chips, grime and dust that follow the shape

- **Asked:** wear and rust on request, proved on one model first, because at 512 px it could have looked like noise.
- **Decision:** one edit command (`stages/edit/weather.py`): `kind`, `amount` (0 to 1), where (`select`, with `clip` and `on`) and `seed`.
  Only on request, never in a make.
- **Where wear goes** is read from the finished model, so no dense mesh has to be kept. Each texel looks at the texels round it on
  the surface, not in the flat texture, and compares the normals the normal map draws there. Turning apart is an edge, turning
  together a hollow. The normal map holds the dense mesh's relief and undoes the low-poly facets, so a hoop's rim
  shows and a barrel's facets mostly do not. The dark gaps the paint draws add to the hollows, and so do the
  darkest places of the occlusion map.
- **How it looks:** noise read at the texel's place in space, so a patch runs on over a texture seam. The highest scores wear
  first. The worn texels fall into two or three flat bands, tidied so there are no lone specks, laid over the drawn
  paint and snapped to its colour steps. One mask writes colour and roughness.
- **Dust and grime move the lightness only so far** (0.10 and 0.18 in OKLab). Dust that went most of the way to its own colour made
  the dark hoops as pale as the planks, so they looked broken; now a dusty hoop is still a dark hoop.
- **Rust goes where the caller says.** `on` {metal: true} takes only what is metal (D65), texel by texel: the surest way. Without a metal part, `on` {colour, within}
  takes only the texels painted near a colour, so the cart's dark hoops rust and the planks between them do not, though they share triangles. By colour alone,
  the cart with its hoops lightened to worn iron rusted on its planks, which are as pale; {metal: true} was added for that when the two pieces were joined.
- **Metal joins in one place:** `_surface()` writes what worn texels are made of. It writes roughness, and rust, grime and dust take the metal
  of D65 away where they lie; a chip leaves what is there.
- **From elsewhere:** the methods (edges against hollows, noise in space, one mask for every map) are common practice, met
  in Material Maker (MIT). No code of it is here. Its own curvature node compares neighbours in the flat texture, which breaks at seams.
- **Judged** on the milk churn cart, version 8, at 512 px: light, medium and heavy (0.25, 0.5, 0.85) beside the plain one, at game
  distance and close, and under three lights. Six rounds. Medium looks better than plain: rust on the hoops and wheel tyres, dirt under the hoops
  and in the bottom of the churn, dust along the top. It is a modest change, not a new model. Light is hard to see at game distance. Early rounds failed as feared:
  grime spread by noise alone looked like camouflage. It now starts only from hollows and drawn gaps.
- **Known limits:**
  - `chips` is weak. On the cart's hoops it wore 3 to 9% of the texels, and most of what shows is on the wheel tyres. Baked edges are soft, and
    an edge is a texel or two wide.
  - `on` goes by paint alone: some dark wood near the hoops' colour rusts too, and the pale hoop at the back was left out.
  - Heavy grime makes some dark dashes along the planks. On the pig, dust and grime look like patches of mud. Heavy grime and dust
    also read well on the dog, the horse, the hen and the gate.
  - Dust hardly shows on wood as pale as itself.
  - Half of a joined model is often refused: its border triangles need texels of their own, and there may be no room (as in `paint`).
  - A model without a normal map shows its facets as edges. Texels that mirrored halves share wear the same on both.
  - It took 6 to 27 seconds a call at 512 px on a very busy Mac, and 23 to 26 at 1024 px (the cart's maps doubled in size).
  - Not tried in a game engine.

### D67. A rigged model's s&box files are one FBX we write ourselves

- **Decision:** a rigged version's s&box folder holds `<stem>.fbx` (binary FBX 7.4: the skinned mesh, the skeleton in its bind
  pose, every clip as an animation stack of its own) and a `.vmdl` that names it, with the material and textures a prop gets.
  `stages/export/fbx.py` writes it, in Python, with no SDK and no Blender. The app offers it as it does the other engines'
  files. This closes D53.
- **Reason:** D53 named FBX as our pick, and the owner's yes covers it (2026-12-28, to all of the recommendations:
  "Love your analysis, let's do it. all your recs."). It is the only format s&box documents with several clips a file
  (https://sbox.game/dev/doc/editor/model-editor).
- **Not tried in s&box.** s&box runs on Windows only. The manifest says `tried_in_sbox: false` and lists what to look at
  first; the app says so when the files are opened; `edit_save` tells the AI to say so.
- **Size:** the file is in true centimetres (Y up, +Z front, UnitScaleFactor 1), so other tools read it at its real height
  too, and the `.vmdl` has a `ModelModifier_ScaleAndMirror` of 0.3937. ModelDoc takes the file's numbers as its units. That
  is from rigged models that were opened in s&box, not from a page: mlg-farming's pig is 86.46 in its FBX and came in 2.54
  times too big until that modifier, and Facepunch's own hatch is 48 in its FBX beside a physics box of 48
  (https://github.com/Facepunch/sbox-mazing-scene/blob/main/Assets/models/hatch.vmdl). Never `import_scale`: it leaves the
  clips at full size and stretches every bone (mlg-farming). Facepunch scales an animated centimetre FBX the same way
  (https://github.com/Facepunch/sbox-public/blob/master/game/addons/sandbox/Assets/hydraulics/tool_engine_spring_1m.vmdl),
  and "Model modifiers rescale the whole rig after import"
  (https://github.com/Facepunch/sbox-public/blob/master/engine/Sandbox.Tools/ModelDoc/Editing/ModelDocAnimationExport.cs).
- **Clips:** an `AnimFile` node a clip, told apart by `take`, a number from 0. The stacks stand in the order of their names,
  so the number is right whether a reader takes them as they come or sorts them. Two names that differ only in capitals are
  refused. Loops loop as the master says. One frame rate a file: the lowest usual one on which every key of every clip lies
  (a 30 a second Bark beside a 60 a second Walk: 60), else 60. A clip whose length is no whole number of frames is played at
  most half a frame longer or shorter, and the manifest gives both lengths.
- **Bones:** no node is turned or scaled above them (`rig.py` bakes the turn and the scale in, as for D52), and each bone's own
  pose, bind pose entry and cluster matrix are one place, also when the master stands otherwise than it was bound. At most 4
  weights a corner. The names stay. A clip that shows a bone at another size than it was bound at, moving or held, has its sizes
  written and `enable_scale` on; none of our animals' clips does.
- **Inside parts (D61) are left out**: s&box gets the skin only, and the manifest says so. Unreal and Roblox get them.
- **A rigged version from before this** has none for s&box: `files.note` says so, and `write_files` writes them. The app asks for
  that once, when such a version is shown, unless its settings leave s&box out. All its engine folders are written again then.
- **Checked:** `check_sbox.py` reads the FBX with a reader that shares nothing with the writer, plays the master by glTF's
  rules, and compares every corner in every frame of every clip, with the bones, weights, bind pose and `take` numbers. ufbx,
  a third reader, posed the same files. On copies of the dog (Bark and Walk), the horse and the pig the skin is within 0.0003 mm of the
  master's at every key, at 0.7, 2.1 and 0.9 m. Halfway between two frames it is up to 0.6 mm off, because an FBX turns by
  three angles and glTF the straight way. The same frames drawn from both files differ in at most 2 of 90,000 pixels.
- **What only s&box can say:** that ModelDoc opens it with every clip, the facing, and whether it drops bones that move no corner
  (its bone culling). The hull is one for the standing model and does not follow the bones, as our pick.
- **A loop's join is checked for speed too.** `check_motion` (row `loop_speed`) and `check.py` warn, and never fail, when a bone's
  speed changes suddenly where a looping clip starts again though its pose meets. A paw is set down with such a jerk, and
  our gaits start at one, so a jerk that the same bone or its twin on the other side also makes elsewhere in the clip is
  not the join's. The method is EL4CTEO's (MIT; NOTICE), that last rule is ours. Today's Walk, Trot, Idle, Sit and Bark on the
  dog, horse and pig do not trip it. The made-up dog of the tests does, in its trot: its tail hangs to the floor and the tip
  ticks 2.6 degrees at the join. Looking at why the trot first did showed a real slip: the head's nod held still for
  one key and made up for it at the join. That is fixed (`motion.py`).

### D68. An animal's cut keeps rings of edges where its legs bend (`joint_rings`, on by default)

- **Problem:** `sculta reduce` cut to 1,106 triangles before any skeleton exists, so a bend got whatever edges fell there: 10 to 44
  triangles near a joint, in no order.
- **On by default for animals, and optional** (2026-12-29): the setting `joint_rings`. A walk barely shows it, but games also run, jump and sit.
  With the legs bent deep, the dog and the horse were clearly better with rings by eye (the dog's hind ankle stays round instead of a flat
  blade) and the pig about even. No engine tried. 0 turns it off, for an animal that is not animated or only seen small: the cut is then
  the one there was before.
- **Decision:** make-asset cuts an animal twice. The first cut is the old one. `stages/edit/bends.py` reads the joints off it with the
  body reader `rig_auto` uses, and the second cut must keep a loop of edges in each of 18 planes: three round each wrist and
  hock, one on each fore leg under the elbow, two at the top of each hind leg. Same total, nothing for any one animal.
- **How:** the reducer cuts each loop into the cleaned dense mesh and keeps it. Its points move only within the plane, its edges are
  never flipped, and it keeps at least six sides (`reduce.rs`, `rings`). The head weighs twice as much (`holds`), so it does not pay.
- **When unsure, the first cut stays**, byte for byte, and a `[rings]` line says why: no four matching legs, a model that does not
  face +z, a quarter of the rings lost, or more open, crowded or crossing edges than before. Every other kind is cut once.
- **The joints** are read with the leg's own cross-section (D72), by `rig_auto` and `bends.py` alike.
- **Measured** on the dog, horse and pig, 1,106 triangles, the same texture size and paint, then the same rig (with that fix), skin and Walk, against the old cut:

  | | triangles near a wrist or hock | wrist's cut area kept in the bend (left, right) | outline off the source | head's outline | most stretch |
  |---|---|---|---|---|---|
  | dog | 28 to 44, now 35 to 59 | 0.78, 0.76, now 0.97, 0.95 | 1.18%, now 1.32% | 0.82%, now 0.86% | 1.93x, now 1.87x |
  | horse | 27 to 33, now 45 to 47 | 0.81, 0.80, now 0.88, 0.85 | 1.57%, now 1.80% | 1.11%, now 1.11% | 1.87x, now 1.83x |
  | pig | 26 to 39, now 30 to 54 | 0.66, 0.72, now 0.85, 0.85 | 0.96%, now 1.12% | 0.67%, now 0.66% | 2.17x, now 2.12x |

- **What it buys, close up:** wrists stay fuller on all three, the dog's and horse's hocks bend in a curve instead of a corner, the dog's stifles no longer
  crease. At the size of the whole animal the walk looks the same as before.
- **What it costs:** the outline is 12% to 17% further from the source, mostly between the leg tops and the body. That is not chance: the old cut
  at 1,100 and 1,104 triangles moved it by 3% at most. Twice the outline's weight won back about a third of it and took triangles from the
  head, so it was left out. The pig's left hock gets a small pleat in front as it folds. The horse's face has a faint line across the muzzle. In the horse's
  Walk one triangle turns over. The reduce step takes about twice as long.
- **Elbows are not solved.** They bend inside the body, where the leg's skin meets the trunk's, and still crease, on some legs less than before and
  on others more. A ring in the armpit itself, square or tilted, was tried and left out: it once made a shelf, and short edges across that seam stretched
  up to 3.1x. Without the ring under the elbow the outline is a little better on the horse and pig, and the wrists keep less of their area.
- **Tried and left out:** reading the joints on the dense mesh (still running after two minutes when it was stopped); rings closer
  together (they pinch the hock); two rings a joint instead of three; no second ring under the stifle (the crease came back).
- **Other budgets:** the horse at 700 and the dog at 2,000 triangles kept all 18 rings at the same total. At 700 the rings take 60 more triangles to the legs and
  15 from the head, so the case for them is weaker there. Neither was rigged or walked.
- **Untested:** any animal but these three, other clips than Walk, and a make through the running app.

### D69. Colour matching goes place by place: each area gets the drawing's colour for that same area

- **Decision:** the colour match (generator.md 7.10) gives a paint colour one shift per place on the model (0.05 of its diagonal
  wide), not one for the whole model. Each patch of the paint is first laid on the patch of the drawing at most 8 px of 160
  away that is most like it; a pixel drawn far darker or lighter than the paint hardly counts; and a shift is cut back where it
  would take that colour there further from the drawing than the paint was. A colour no drawn view shows at a place still takes its
  shift over the whole model. The setting, `match`, is the same. A version's paint changes only when it is made again.
- **Reason:** the owner's horse from true side drawings was drawn with a cream mane, was painted with one, and came out of the
  match with a pink one. The generator had painted the mane and the body nearly the same cream (Lab 78 / 2.5 / 13.7 and 80 / 2.4 /
  14.6), though the drawing has them apart. One shift a colour can only send both the same way, and the body, being larger,
  won. It was the rule itself, not a slip in it.
- **Measured:** hue distance (Lab a, b) between an area and the same part of its drawing. The horse's mane: 4.8 as painted, 2.8 after
  the old match, 0.5 now; its barrel 8.5, 2.7, 0.2; its haunch 12.9, 7.0, 2.6. Old and new were run on 18 saved models (12 of the
  farm, 6 of the town): the average area is nearer its drawing on all 18 (pig 4.6 to 2.4, cart 3.1 to 2.1, hen 3.5 to 2.0, accepted
  dog 3.9 to 2.4). Areas left more than 1 further off than the paint fell on 14, stayed level on 2 and rose on 2 (a truck 22 to 27 of
  726, a hen 0 to 4 of 499). The pairing that says which part is the same is the new rule's own.
- **Tried on the way:** places alone, without laying patches on each other: a pig's ear, built beside where it was drawn, turned
  grey from the white body drawn there. And without passing over what is drawn far darker: a cart's planks, drawn as an open
  barrel's dark, turned blue. And a second cut-back judging all of a place's colours together: a bench's
  iron stayed blue, because the wood beside it had less to move.
- **What it does not do:** lightness still stays as painted (D47; since D76 it goes back towards the raw paint where delight lifted it too far), so the horse's tail, drawn dark brown and painted pale, has the
  drawn hue at a pale lightness and reads pinkish beige, and its drawn red cheek stays paler than drawn. A side drawn at an angle still has no say.
  Never further is the aim, not a promise: the cut-back is worked out for each place before places are blended, and where two parts meet the paint is
  sometimes paired with the wrong one (worst area 9 further, on the truck). And a hue the drawing's own light throws on one side now
  comes through faintly: a grey can drawn with one side in blue shade is a little bluer there, and of a cart's two brown wheels the one
  drawn in blue shade turns blue-grey. The pig's flanks and back, drawn cream with pink low down, turn paler and creamier than the one pink of before.
- **What the cut-back is worth:** little on most models, since a place's own shift is seldom wrong: without it 3 areas instead of 2 end
  further off on the horse, 37 instead of 35 on a new dog. It is kept for a small part that already is as drawn, beside a large one that is not.

### D70. What does not bend is cut into solid parts that turn on joints; and a walk on two legs

- **Decision:** a new edit command, `stiff`, for a robot, a golem or a machine with its bones placed. It cuts the model in two at each joint, closes both
  sides, and hangs every part on one bone at full weight, so nothing bends. `joint_sweep` turns every joint through its travel and says where
  parts hit, how wide a gap opens and how far is usable. `walk` also takes a figure on two legs. Animals go the way they went: a dog, a
  horse and a pig, from the opened model to the three game exports, came out byte for byte the same.
- **The joint:** each end runs as a blunt cone towards the joint, and a ball on the turning part fills the middle. A ball looks the same however far it
  turns. Where one side belongs to something wider (a shoulder in a chest, a head on a neck), that side stays nearly flat.
- **Little clearance on purpose:** the ends touch after 5 degrees, and past that they sink into each other, inside the stone where nobody
  sees it. Tried on a golem at 4, 5, 8, 15 and 40 degrees: 40 ate up its short limbs until the fists hung on spindles, and at 15 the seam at a wide
  shoulder was 3 cm of a 94 cm figure, with the sky through it and a spike on either side. At 5 it keeps its outline.
- **The paint of an end is its own part's,** copied from the skin next to the cut in all four maps and darker towards the joint, with texels of its own. It is not the flesh of D64,
  whose cutting it shares.
- **Where it cuts:** where the limb is thinnest within an eighth of the bone from the bone's head, and where both ends come out whole. Where a square cut is
  wrong, cuts that lean up to 60 degrees from the bone are tried, the smallest first (an arm that hangs from a shoulder). The bone's head moves to the middle of the cut.
- **What makes a cut wrong:** more than a quarter of the skin it takes lies nearer to bones that do not hang from the joint (right cuts had 13% at most, wrong ones 50% and
  more: square to the arm's bone a golem was cut across the chest, and the arm got both legs); it runs across another joint's; it takes the skin another joint's end sits on, which left
  a part open; or its end would have a triangle too thin for a tangent, which failed the master's check. Such a joint is refused, or left out with the reason when nobody named it.
- **Usable** is our pick by eye: the two ends sink in by at most a quarter of the joint's width and no other part is touched. A gap that opens is told, not held
  against it. `check_motion` has a `parts` row for the same thing in a clip. Moving a stiff joint's bone is refused: it would no longer turn about its ball.
- **Two legs:** the bones thigh, shin and foot, left and right. The feet stay flat and still while down, the body leans over the one that is
  down, the arms swing against the legs. The step is worked out from the leg's length and the real height; the rest of the numbers are picks by eye on one golem. No clip was read.
- **Measured on one golem** (made from words, 1,106 triangles, 13 joints): 14 closed parts and 13 balls, no open edge, 4,144 triangles, no part bends. In the walk the
  deepest two ends sink into each other is 20% of the joint's width, at a knee. Saved, it passes the master's check and the Unreal and s&box checks.
- **Known limits:** the triangles go up nearly four times, most of them balls and ends. The joints are placed by hand: there is no `rig_auto` for a figure. With bones
  alone all 13 of the golem's joints are cut, but the ankles slant, and a heel then dips 1.6 cm into the ground in the walk: a foot, whose bone does not run as the shin does, still
  wants its cut's direction said. The new ends have half the skin's texels a metre when the texture is nearly full.
  A thin lip can be left where a cut runs along a crease. The sweep turns one joint at a time and took about a minute on a busy Mac. A pig cut up as a trial came out closed, with 12 of its joints left out. At walking angles the same golem with bending
  skin does not look broken: what is gained is blocks that stay blocks, seams between them, and soles that stay flat.

### D71. Each drawn view gets its whole subject; one that is cut off or run into the next is a flaw

- **Decision:** after the sheet is split at its empty bands, every connected piece of subject goes to the view it belongs to, and a line
  that ran through a subject moves into the gap beside it (`split.whole_views`, generator.md section 8). Where no straight line
  parts two subjects, both pictures grow and the neighbour's piece is painted out with ground. A subject chopped by the picture's edge, or
  by the edge of the panel the drawer painted (`cut:<view>`), and two views run together (`touch:<view>`), are flaws: redrawn
  once by the same rule as any other, then used, with a plain warning. A sheet on which nothing reaches over a line gives the
  same four pictures as before, to the pixel.
- **Reason:** a new dog's white tail tip was too like its smooth grey ground for the mask, so the split saw an empty band inside the
  tail and cut there. The right view lost the tip, and the front view got it as a scrap floating beside the dog. The checks
  passed the sheet: "four views agree".
- **Measured:** old and new split on the 91 different sheets saved on this Mac. 87 gave the same pictures and the same flaws. The four that
  changed were all looked at, and each change is right: the dog (its line moved from x 506 to about 420, the tail whole, the scrap gone); a
  crocodile whose snout and tail tip had been left in its neighbours' pictures; a second crocodile (`cut` and `touch`, before only
  "sides do not match") and a cart with its shafts chopped off (`cut` twice, before no flaw), whose pictures stay as they were.
- **Near-black is never ground.** On an uneven ground the mask is grown in from the picture's border, and took a black iron leg chopped there for
  floor, so the chop was missed. Anything darker than 0.4 of the ground is now subject. The 91 sheets keep their pictures and flaws; at 0.5 a whole
  house was called cut off.
- **Tried on known answers:** the subjects of 11 saved sheets, set on two plain grounds and moved over the lines and off the edges (132 sheets, so
  each pixel's owner is known). Wherever two did not touch, every view kept all of its own subject and none of another's, and no whole one was called cut off.
- **Loose parts stay.** A piece changes view only when it is within 2% of a panel of the neighbour's subject and twice nearer to it than to its own.
- **What it does not do:** a chop in the middle of a sheet with one even ground is not seen (there is no panel edge to find), nor is one of a
  smooth part the colour of the ground or of its shadow (grey, and brighter than 0.4 of the ground), which looks like floor. Painted-out ground can keep a faint shadow. No new sheet was
  drawn for this: the redraw is proven with the tests' stand-in for the drawing model only.
- **The dog, built again** from the repaired views with the same settings and seed (1,106 triangles both times), judged from many sides, close up,
  under four lights and turning: better than the one from the damaged views. The tail ends in a tapered white tip, not a squared-off stub, the eyes are
  open and clear, the ragged pixels by the ears are gone, and the white neck is as drawn. Its outline fits the drawn sides only a little better (84% and 84%
  before, 85% and 86% now) and the front and back a point worse (89% and 89%, now 87% and 88%), both dogs against the repaired views. New and not good: ginger
  blotches on the white crown, seen from above and behind. It is one build of each: the tail follows from the repair, the better face may be luck.
  Against the accepted dog (another, older drawing) it is a trade: a clearer face, a tail with a marked tip and no pale scratches on the rump, but a duller
  coat than the accepted dog's and than its own drawing, and a near-black band on the tail that only the back view has.

### D72. A leg's elbow and stifle are read from the leg's own cross-section, not from the few vertices near its top

- **Decision:** `rig_auto` follows a leg upwards with level cuts, from the free leg to where it joins the body, and takes the
  leg's middle and width there from the last cut that is still the leg's own. The elbow or stifle stays near that middle.
- **Reason:** the leg's line was the mean of the vertices near each height. A low-poly leg has few, and near its top some belong to
  the chest. On a trial cut of the farm dog one elbow landed on the body's midline, and the farm horse and pig had one elbow well inside
  the other.
- **Measured:** elbow's distance from the body's middle, left and right, as a share of height, on the same cut. Horse 0.036 and
  0.089 before, 0.074 and 0.082 now; pig 0.070 and 0.121, now 0.104 and 0.129; dog 0.145 and 0.134, now 0.130 and 0.125. The
  walk looks much the same: by eye no bend got worse on any of the three, and none got clearly better.
- **What it changes:** a rig already saved stays as it is. Running `rig_auto` again puts elbows and stifles a little elsewhere.
- **Costs:** on that horse, `check` now warns that the hips change speed slightly at the Walk's join, which it did not before.
- **Not tried:** clips other than Walk, and animals other than these three and the made-up one in the tests.

### D73. An upright figure is drawn and checked as one; and a whole model may be built small

- **Decision, drawing:** an asset of the kind character whose own name is no animal is an upright figure (a person, a robot, a golem). From words it is asked
  for with words of its own. Its side views are read from the head and the feet: do both face one way, which way, and from what angle was each drawn. The same
  redraw, mirror and "a guess" rules follow as for animals. When it cannot tell, it warns, and the log does not say "four views agree".
- **Decision, length:** a generated source under 0.95 m is only refused as "an end is missing" when it also stands off the middle of the generator's box.
- **Why:** a stone golem from words had both sides facing left on every seed, turned up to about 45 degrees, and the check found nothing wrong with two of the first three. One had to be mirrored by hand. Then
  the whole golem was refused for being 0.94 m long.
- **The words** say profile, nose and toes at one edge, back at the other, what a side view hides, and a straight standing pose. Same seeds for both, by eye:

  | from words | seeds | sides facing opposite ways, old | new |
  |---|---|---|---|
  | stone golem | 6 | 0 | 3 |
  | robot | 2 | 2 | 2 |
  | farmer | 2 | 0 | 2 |
  | knight | 2 | 2 | 2 |
  | zombie | 2 | 1 | 2 |

  Together 5 of 14 and 11 of 14. Both true opposite and both close to square-on, whole, in one pose: 0 of 14 and 9 of 14 (the old opposite ones sat without legs, held out an arm
  in one view or both, or were cut off at the knee or waist). **The golem is the hard one:** on three of six seeds both sides still face one way, now right instead of left, but square-on (14 degrees
  or less), so the mirrored one is a fair side view. Four other wordings were tried on two or three of those seeds; one of them turned one sheet the right way, the rest none. The knight and zombie were drawn after the words were settled.
- **The check, against the eye** on 36 sheets (these 28 and 8 from other wordings): one way or opposite right on 34, not known on 2 (a robot and a knight whose arms differ between the views,
  the knight's also with the flaw `side`), wrong on none. The limits were set on 20 of the 36. Of the 28, the old check passed 3 of the 11 with both sides one way, and called the sides of 5 of the 9 good sheets different,
  mostly for a floor shadow.
  A knight in steel all over had a true side taken for his back again; for a figure a repeat now has to have the back's outline too.
- **A second look, on figures the words and limits had never seen** (wizard, astronaut, skeleton, goblin at two seeds each; a woman in a long dress, a ninja, a white android, a miner
  at one): by eye 10 of the 12 sheets have true opposite sides, all close to square-on, one wizard and one goblin face one way. So the words carry over. The check did not, and four faults in it were fixed:
  - white clothes were taken for floor (an astronaut lost half his suit, and two matching sides were called different): the floor is now no lighter than where it lies open at the same height;
  - a robe has no toes: a wizard whose robe trailed behind him faced left in both views and was said to face right, "by the feet", and another, square-on, was called 25 degrees off for the corner of his
    hem. The feet are only read when two shins can be seen from the front or from behind;
  - feet alone no longer decide between one way and opposite: the white android's foot, half lost in the floor, pointed backwards;
  - side views in each other's place were missed when one foot was short, and the log said "four views agree". Now both feet count together, and when they do not say, a `warn` says so (`sides_placed`).
    A lone good side in the other's place is told by its feet, not by the colours of its ends.

  After that: 11 of the 12 right, 1 not known (the android), none wrong; the 36 sheets above unchanged. These four fixes were made on those 12 sheets, so they are no longer an untouched test. Not told: which way a figure in a long robe, or a skeleton with thin
  feet, faces. If both of its sides face one way, the mirrored one is "a guess".
- **The angle reads low:** sides that look 25 to 30 degrees off read 20 to 25, and one with its chest turned 10 to 15 over square feet read 4. It sees feet, not a twisted body.
- **Animals and objects:** the check was run before and after on all 79 readable saved sheets: the same result and the same pictures, all of them. Their words are the same.
- **Finding the kind:** from the words, the app's guess or the setting, as everywhere. "Stone golem, a sturdy figure carved from ..." was no kind at all, because the name was looked for in the whole sentence. When that finds
  nothing, the part before the first comma is asked, and golem, ogre, android, warrior and a few more are characters now. That can also give a kind, and its triangle count, to other assets described that way; of the 24 different prompts saved so far only the golem's changed.
- **Drawings already made keep their key,** also when the guess of the kind came later. A character's older drawing gets a `warn` in place of "four views agree".
- **Why a whole model can be short:** nothing in trellis.cpp scales a model to its 1 m box; filling it is a habit of the model. Of 63 sources 58 did (0.993 to 1.004). Two whole ones did not:
  the golem (0.936) and a street lamp (0.911); the golem built below (0.94) is a third. A length limit cannot part them from the pig without a tail (0.913). Their place can: what is left of a broken model stays where it was, against the wall at
  one end. Over all 63 only those two change, from refused to passed; the dog and the pig are still refused. Of 122 cuts across 61 sources it catches 92 with 6% gone where length alone caught 96, and 95 from 15%.
  Another side than the longest is only asked when it comes as near a wall: along one that does not, whole models stand off the middle too (two dogs, 0.075 and 0.078), and a small whole figure that leans forward (a made-up one, in the tests) was refused.
  The nearest call is the golem built below: one end 0.015 m from the wall, the other 0.044 (limits 0.005, and 0.065 between the two).
- **What it gives up:** a model that lost both ends evenly, or was built small and then lost an end without reaching a wall, now passes, with a `warn` under 0.90 m.
- **What it did for the golem:** the same words and seed 22 through the whole flow, no hand work, no check switched off or changed. Its new drawing passed first time (sides opposite, 0 and 4 degrees); the whole model came out
  0.94 m again and passed. Outline shared with the drawing, against the hand-helped golem (another drawing, one side mirrored by hand, the missing-end check off); 1,106 triangles both:

  | | front | left | right | back | length, built and drawn |
  |---|---|---|---|---|---|
  | hand-helped | 91% | 64% | 78% | 90% | 0.33 and 0.55 |
  | normal flow | 93% | 89% | 89% | 93% | 0.40 and 0.41 |

  The first one's low side numbers are mostly its three-quarter drawings. By eye the new one is **as good, not clearly better**. Better: a deeper body and head, straighter blocks, and no warning about proportions or a missing part. Worse:
  a sharp false fold across the cheek and smaller eyes at the cut to 1,106 triangles, and fewer cracks in the stone.
- **Not fixed here, in both golems (fixed by D75):** the drawing's green moss came out purple-brown. `clean.py`'s key lean takes the ground's hue out of the views, and the ground here, #B5B6B3, is a grey with a
  trace of green in it, so all real green goes. It hits any green subject on such a ground.
- **Not tried:** a figure from a picture (another model draws; it keeps a thing's words, and only the check is new), a figure with one arm different, a figure
  that crouches or strides. Mirroring is only right for a figure that is the same on both sides.

### D74. "Draw 4, I'll pick": an option that waits for a pick, beside the make that does not

- **Decision:** where a new asset is started, a small checkbox, "Draw 4, I'll pick", off for every new asset. With it, Version 1 draws
  four drawings from four seeds, waits, and builds only the one the person presses. It is for words and for a picture. A model
  file has no drawing, so the option is not there.
- **D17 stands.** This adds an option to it and does not change its default: the plain Make is one press, draws one and builds it
  without waiting for anyone. D17 rules out a hold "by default", and this hold is asked for each time.
- **Reason:** a drawing takes one to four minutes and a 3D build 11 to 67 minutes, so a bad drawing wastes the long part. The checks
  do not find everything an eye does: of the first four carts drawn this way, one was flagged (a shaft cut off), and another had
  a left view drawn at an angle that no check saw.
- **Four drawings are four, never up to eight.** A flawed drawing is not drawn again by itself here: the other three are its
  second try, and he sees the flaw in words. Each goes through every other check there is.
- **The model is loaded once** for all four. Each shows as it is finished and can be pressed at once; then the rest stop.
- **Nothing is drawn again after the pick.** The build gets the picked drawing's folder as it is (`--as-drawn`), also when the
  set's style or a drawing rule changed since. The version records its seed. A later version made from it keeps the drawing by the same
  rule as any other: until the words, the picture or the set's style change.
- **All of it is one version.** The drawings lie in `takes/<n>/drawings/<k>/concept/`, the picked one is copied to
  `takes/<n>/concept/`, and version.json has `drawings: {asked: [{k, seed}], picked}`. Those not picked stay there.
- **A wrong press can be taken back.** When the build of the picked drawing is stopped, fails or is cut off, the drawings show again, the
  one that was tried marked "Tried", and any of them can be pressed, or four more drawn. Only a finished version is closed: it has a
  model to protect. Start again and Try again build the same drawing, in the same version, never a new one nobody saw; after
  a 3D shape that came out unusable they only give the shape a new random start.
- **What such a build made is kept beside its drawing** (`drawings/<k>/`), so building that drawing again does not repeat a
  finished 3D shape.
- **Waiting holds nothing.** The version's state is `waiting_for_pick`, the line goes on, and Needs you says "Hen has 4
  drawings to pick from". A pick goes to the end of the line like any other make; until its turn another pick replaces it.
  Draw 4 more is not offered then, as it would drop the pick.
- **If none will do:** "Draw 4 more" (beside the first four, in the same version) or "Stop". Nothing beyond that. After Stop, a failure or a
  crash the finished ones can still be picked, and Start again draws only what is missing.
- **Older copies of the app** do not know the new state and leave such a version out of their list until it is built.
- **Not measured:** whether four drawings make better models than one. That is for the eye that picks.

### D75. A grey ground with a trace of a tint takes no colour out of the subject

- **Decision:** `clean.py`'s key lean, which takes the ground's hue out of a cut-out view, runs only when the ground has a hue of its own: a chroma
  of at least 12, the same measure by which a pixel counts as coloured. Before, any ground that was not exactly neutral counted as a key.
- **Why:** it was made for photos on magenta. A drawn sheet's grey is seldom exactly neutral: a stone golem on #B5B6B3 (chroma 2.2) lost all its
  green moss, 30 to 35% of its pixels were changed, and the moss was built purple-brown. A saved oak tree on #C2C4C2 (1.6) had 25 to 28% changed.
- **Measured on the builds saved on this Mac:** every drawn grey ground has a chroma of 8.3 or less, the one magenta ground 159. The golem's views again: 0 pixels
  changed, the moss green, and no more ground-coloured edge pixels than before.
- **Not covered:** a photo on a pale but clearly tinted wall (a chroma of 12 and up) still has that hue taken out of the subject.

### D76. The light removal gives back what it took from dark materials

- **Decision (2026-12-29):** the `match` step (generator.md 7.10) also reads the paint from before delight (`--raw`, passed whenever delight ran). Each
  colour in each part of the model gives back the share of delight's lift that took it past the drawing's lit lightness for that
  colour, with the raw paint's hue. Lit lightness is the 0.7 quantile of what is drawn there on surfaces that do not face down; a part is
  0.2 of the diagonal wide. Where delight darkened a colour below what is drawn, that is undone by the same rule. No new setting; `delight` and `match` mean what they did. This replaces D69's and D47's "lightness stays as painted" for
  delighted paint. A version's paint changes only when it is made again.
- **Reason:** finished models were paler than their drawings. Measured stage by stage (Lab lightness, paint against the drawing's
  pixels for the same part), the generator is not the cause: a dog's paint had a median of 53 where 52 was drawn, a horse's 57 and 55, a pig's 51
  and 54, a cart's 41 and 40. Delight took them to 65, 67, 63 and 54. It cannot tell a dark material from shade, and lifted a
  red-brown coat in patches and a lamp's dark iron to grey.
- **Measured** on 15 saved models (dogs, horse, pig, hen, cart, gate, two benches, truck, oak, house, lamp, bin, golem). How far places 0.1 wide are from the drawing in
  lightness, before and after: dog 12.6 to 8.6, horse 11.0 to 9.1, pig 10.0 to 8.0, cart 11.8 to 8.3, bench 9.1 to 6.2, truck 9.2 to 7.4, lamp 8.7
  to 1.7, bin 13.6 to 8.5, golem 7.6 to 5.2, house 8.9 to 5.9; another dog, the hen, the gate, the second bench and the oak stay as they were (within 0.1). None got worse.
  Part of what is left is the drawing's own shade, which is not wanted. The dog's most coloured fur is at 45 (55 before; drawn 40, its lit
  part 47).
- **Why not a darkening rule** (D47 tried one for near-black): it moved lightness by itself and had no floor, so it darkened paint that was
  as the generator made it. This only undoes what delight did; for a colour delight lifted, the floor is the generator's own paint.
- **Both ways, and never away from the drawing:** delight also darkens some paint (up to 15% of a model's texels are darker by over 2). The first
  version read such a colour as a lift and sent it back to the lighter raw paint even where the drawing is darker still: on the truck 4% of what the
  drawing shows, from 16.4 off to 20.1. Now a colour goes back only when that is towards the drawing. Undoing lifts alone was as good on
  most models, but left a pickup's window glass dull and a gate's lit planks darker than drawn. Stopping every texel that would get lighter gave the same
  distances and left a bin's pale handles half dark. So a texel follows its colour and its neighbours, and a few get lighter than delight made them.
- **Tried, on the same models:**
  - Delight keeping the paint's overall level: the median is right, but white fur turns grey and the lamp's glass dark (82 to 50), and the coat's blotches stay.
  - One tone curve for the model towards the drawing's lit lightness: pale and dark paint of one lightness move together; it flattened the lamp and
    the golem and made the oak lighter than drawn; the blotches stay.
  - A lightness shift for each colour, at most 25 down: the numbers of the rule kept, but the blotches stay, because it moves the lifted paint instead of undoing the lift.
  - The rule kept, then such a shift of at most 10 for what is still too light: a bin 8.6 to 7.1 and a truck 7.5 to 6.1, but under 1 on the others, and more of the
    underside's shade came back (pig, horse). Left out.
  - Places 0.1 wide and undersides counted: nearer the drawing (pig 5.8), by copying its shade (the pig's top-to-underside
    difference went from 26 to 37 of the raw paint's 40).
- **Limits:**
  - Some shade comes back where delight was partly right: the difference in lightness between surfaces facing up and facing down goes from 25.8 to 30.8 on the pig (raw
    40.2), 10.5 to 11.6 on the horse (17.1), 12.3 to 14.9 on the golem (20.9), 16.3 to 21.5 on the cart (20.1).
  - What the generator itself painted too light stays so: a bin (58, drawn 48), the horse's drawn red cheek and neck, the second bench's iron.
  - The result is less pale, not as dark as the drawing: most models stay lighter than drawn, partly because its shade is left out. The top of
    the dog's head and neck stays paler and pinker than the drawn red-brown.
  - A house's white porch and window trim, drawn mostly in shade, turn from white to pale grey, and not evenly: one post stays cream beside a grey porch.
  - It needs a drawing with a view that fits and `match` on; delight alone still lifts dark materials.

### D77. Skin, Half, Inside: looking under the skin in the app

Decided 2026-12-29.

- **Problem:** inside parts (D61, D64) could be kept in a version, but only an agent's picture or presentation of an open session showed them. The owner:
  "how do I view the flesh versions of the models?" and "how do I show them in split mode where only half shows that".
- **Decision:** one control, **Skin / Half / Inside**, in the row under the two views and under a presentation. It is there only while a
  model on view has inside parts; Skin is the default. It is one choice for all tiles: a model without parts keeps its skin.
- **Half** is the half picture of D61: the skin of the model's right side, cut at its middle on the resting shape, so the cut goes with
  the clip; its back faces dark; loose bits the cut leaves dropped. The viewer cuts the loaded skin (`app/src/kit/inside-view/cut.ts`, the same steps as
  `Half` in `stages/edit/inside.py`: change both). Nothing is written.
- **Where the parts come from:** `list_versions` gives a version `inside` (`{rel, bytes, modified, front}`) when `with_inside.glb` stands beside its master.
  The light table reads that file the first time Half or Inside is picked. `present` copies it in place of the master for a version that has
  one, and says the model's `front`. A `.glb` given as a file counts when its parts lie under a whole skin. The added meshes are known by the `region` that
  `inside_meshes` in `stages/edit/pack.py` writes in their extras, so the skin may have any name.
- **A file that cannot be read, or has nothing under its skin,** is said in the line under the top bar; the skin stays. Skin, another version or another screen takes the line away.
- **Not shown:** the skin's pieces and cut faces of D64, which lie on the skin until a game cuts. What a session presents as half, inside or cut has no whole skin,
  so it stays the picture the agent asked for, without the control.
- **The readouts stay the skin's:** triangles and texture size, also for a file with everything in it.
- **Measured** on the dog, horse and pig of D61: the viewer's half has as many triangles as the core's (657, 692 and 571 of 1,106), every corner in the same
  place, weights within 0.0000001. Going to Half and Inside and back gives the same Skin picture to the pixel.
- **Known limits:**
  - Parts left out at the save are gone, so a version saved without them has nothing to look at: it takes a new save with `inside` true.
  - The light table plays no clips, so there the parts stand still; they move in a presentation.
  - An open edit session has the control in neither place: present it with `show`.
  - Seen in headless Chrome only, not in the app's own window.

### D78. The skin's stretch is shared out, and a spot keeps the bones that matter

Decided 2026-12-30.

- **Problem:** in the walk one edge between a front leg and the chest took the whole difference between them: 2.12 times its length on
  the pig, 1.93 on the dog, 1.83 on the horse, and others shrank to 0.28. Two causes, both in the fit (`muscle_fit.py`). Nothing held a single
  edge: one torn edge cost less than many slightly stretched ones. And each spot kept its heaviest bones, so neighbours kept different ones
  and the edge between them tore.
- **An edge has a limit** (`LIMIT`, `WITHIN`): past 0.75 to 1.3 of its rest length it is pulled back, a short edge as hard as a long one.
- **A spot keeps the four bones whose loss changes the skin least** (`choose`), each tried with the others making up for it, not the four heaviest.
- **The lower leg's weights are fitted too** (`SHANK`, `SOLE`), from its own leg's bones only and held to the shape it had. It has no muscle
  under it. The foot, head and tail keep the weights they came with.
- **A spoiled lower leg is refused** (`SPOILT`). The check that keeps or refuses a skin (D60) looks round the leg tops only. Now that the lower legs
  get new weights each is judged as well, by itself: beside what the leg tops gain, a ruined one would pass. A skin that leaves 5% more of any one lower leg badly
  stretched than the first weights did is refused. On the three animals and the made-up one every lower leg gains but one hind leg of the pig,
  0.3% worse; a leg ruined on purpose comes to 42 to 85%, and is refused on all four.
- **The front paws swing 2% of hip height lower** (`CARRY`: 12% for paws, 10% for hooves), so the elbow is thrown back less.
- **A fore leg lands and bears on a straight wrist, led by its upper arm** (`motion.lead_arms`, the walk only), as the thigh leads the hind leg. It landed on a wrist
  folded 17 to 41 degrees, which read as a buckled knee on the horse. The wrist now keeps its standing bend from landing until 0.6 of the stance, folds
  through the swing and is straight again to land (`FOLD`); the upper arm follows its own curve (`ARM`). Where the leg cannot do both, both give a little. The paw's path does not
  change. Both curves are picks, not published ones. A hooved animal's shoulder blade turns further in the walk (`BLADE`, 21 to 24 degrees, was 18 to 20): without that
  the horse's and the pig's fore legs lost travel. This is mostly style: the stretch it takes off is small but on the horse.
  - It makes the horse's walk a little flatter. A straighter leg holds the front end higher: the chest rides 0.5% of the height higher on average and rises and falls a quarter less (1.6% of the height,
    was 2.15%), the head 15% less (4.6%, was 5.4%). The hips do not change, nor does the dog's body; the pig's moves by 0.2% at most. It looks right in
    stills and has not been watched playing. If the bob is missed, put it back in the walk's own body motion (`walk.py`), not by bending the knee again.
- **Unchanged:** joints, triangles, stride and period. At most four bones a spot, one set of numbers for every animal. The plain rule uses
  the same fit and gains as much.
- **Measured** on every frame, D77 to now. Bad skin is the share of the whole skin over 1.5 times or under 0.67 of its size, mean.
  Travel is how far the outer skin of the upper fore leg moves against the trunk, in % of height.

  | | edges ever over 1.8 times | most stretched edge | bad skin | fore leg travel |
  |---|---|---|---|---|
  | dog, walk | 1 to 0 | 1.93 to 1.64 | 1.93% to 1.22% | 3.9 to 4.1 |
  | horse, walk | 1 to 0 | 1.83 to 1.43 | 1.52% to 0.78% | 3.0 to 3.1 |
  | pig, walk | 6 to 0 | 2.12 to 1.78 | 1.74% to 1.45% | 4.6 to 5.0 |
  | dog, trot | 13 to 3 | 2.44 to 2.44 | 4.95% to 4.25% | 6.1 to 6.4 |
  | horse, trot | 3 to 0 | 2.10 to 1.75 | 3.19% to 2.74% | 4.3 to 4.7 |
  | pig, trot | 9 to 8 | 2.75 to 2.06 | 4.25% to 3.53% | 6.2 to 6.8 |

  By eye the gain in the skin is modest and shows from below. From a normal distance what shows is the straight fore leg.
- **Inside parts (D61)** were made again on the new skin: dog 154 parts (was 155), horse 143 (was 144), pig 144. Of 5,000 random places on them
  in each frame of the walk, none was outside the skin on the dog (was four of 185,000), one of 305,000 on the horse (was none) and none on the pig. The first try cost the horse five parts,
  four of them in its right foreleg. The fault was the maker's and older: where a bone has to give (`_ease`), a place well outside the skin and to one
  side of it passed for a deep one, and the bone was led there. It now looks further. The bone parts at the horse's right elbow bend 4.0% and 3.8% of the body's
  length (2.8 and 3.0 before), the dog's right forearm 1.9% (1.5), the pig's left 0.6% (none).
- **Costs:** choosing the bones is a tenth of the time. The made-up animal of 3,980 triangles takes 201 processor seconds (185 before), its longest way
  through 311 (273), 113 and 160 by the clock, and just under 1 GB as before. The three animals take 35 to 57. The app's twenty minutes and the limit of 4,000 triangles stay.
- **Tried and left out:**
  - More triangles in the armpit: more edges over 1.8 times on all three animals, not fewer.
  - A lower elbow: better in the walk and the trot, but the fold at the pig's neck when it grazes got about twice as large.
  - Less curl in the hind toes: little gain, and the horse's hooves go further into its tail.
- **Known limits:**
  - Armpits still stretch: the leg moves against the trunk over a narrow band of skin. The pig gains least and keeps 5 edges over 1.5 times. The
    trot stretches two to four times as much as the walk, and the dog's worst edge there, at a front foot, is as it was (a new trot and D82 ended that one: 1.66 times now).
  - The horse's tail passes through its hind legs as before, 11% more by the number. At its right elbow one
    triangle is squashed to 0.07 of its width in the walk (0.26 before), a crease that shows from the side. The pig has the same behind its left front leg. This was first
    written down as a small fold that does not show; D80 says why it was missed, and mends it.
  - Eating buries more skin in the folds of the throat: about twice as much on the dog, over half more on the horse, and a little on the pig, which had none. Close up a
    small lip shows at the horse's shoulder and a small spike at the pig's neck. `eat` was not solved before either (D60). Sitting is cleaner on the dog and the pig.
  - Skin of a lower leg that goes into the body or another leg is not looked for, in the fit or in the check: only its stretch is.
  - Settled on three animals and the made-up one, from stills and numbers. Animals skinned before this need `skin_auto`, `walk` and their inside
    parts made again; `rig_auto` is not needed.

### D79. A presentation shows where it changed, and can be argued with

Decided 2026-12-30. Adds to D58, and replaces what it left out: notes, and a list of past presentations. Accepting is still left to the light table.

- **Problem:** two models side by side do not say what is different. The agent said it in the terminal, away from the models, and the person had to find the place. The
  owner: "if you could do a heat map mode and paint on it yourself to show where you think the problem was and how it's different across them. And I should be able to
  toggle that off. This claude presentation view is perfect for arguing back and forth to create a better model", and "make it really easy for claude to help the user understand
  the changes that are occuring between model versions".
- **Heat, measured:** `stages/edit/explain.py` plays both models and measures every triangle at every moment. Off, or one of four:
  - **Stretch:** the skin against its rest shape, pulled or squashed, whichever is more. Drawn from 1.25 times, full at 2.
  - **Moved:** how far the now's skin is from the before's at the same moment, in % of the height. From 0.5%, full at 4%. By corner on the same mesh, else to the nearest skin.
  - **Twitch:** a sudden change of the skin's speed, in % of the height. From 1.5%, full at 5%. It finds the jolt of one frame that no still picture shows.
  - **Folded in:** skin deeper inside the body than at rest. From 0.5%, full at 3%.

  The scales are fixed, the same for every model and both sides: a map that fits itself to what it finds makes a good model look as bad as a poor one. Red means the same everywhere.
- **Marks, painted:** an agent never needs a coordinate. It names a bone, or the nth worst place of a map, and gets back where that is in words, which bones hold it and the numbers
  there, before and now. A mark is paint on the skin (dots in yellow for an agent, stripes in violet for the person) and moves with it.
- **The person paints back,** replies, answers what is asked with one press, or says something in general. The agent waits with `wait_presentation`, which answers at once.
- **Rounds:** `present` with `replace` puts the next try in the same place. The person's open marks come along, measured again. Earlier rounds stay readable and take nothing new. Words or
  paint begun before the next round came are finished where they were begun and go to the newest one: a reply or a change to the same mark, an answer to the same question; where that is gone, into its talk with the mark's number and words, or the question, in front.
  A round's own marks are numbered from 1; the person's keep their numbers, and the new ones pass over those.
- **The other tools:** the before's outline over the now (Ghost), Bones, the feet's paths (Trails), Wireframe, Flip (the before in the now's place while F is held), one row alone, a timeline with
  the curve of each side and its highest moment, a line per model on what changed, and `look_presentation`: the agent sees the picture the person sees.
- **Better or worse:** when before and now are one mesh, Stretch, Twitch and Folded in can also be drawn as what changed: blue where it is less now, red where it is more, the same on both sides. The
  places that changed the most are in the measurements and can be painted (`{changed: "stretch", nth: 1}`), so the good news has marks too. Two walks need not be at the same step at one moment, so it compares the worst in the clip.
- **Said after measuring:** `change_presentation` sets the line, the questions and the opening map while the person looks. An agent shows first, measures, then says what the numbers say. A map the person picked is never changed.
- **All of it can be off.** Heat opens off unless the agent asked for a map. A plain `present` measures too, and looks as it did but for the controls.

**Rules settled on the way**

- **One table of numbers,** `app/explain.json`: scales, colours and limits, for the core, the screens and Python. The rules that turn values into dots are written twice (`rules.ts`,
  `explain_rules.py`) and held together by one fixture.
- **A mark knows which map it is about** (`heat`; the worst place's by itself). Its numbers are of that map and opening it changes to that map. Without this a mark about stretch showed the twitch.
- **A mark's numbers are the true ones.** The drawn heat ends at the scale's end, so a jolt read "5% to 5%" where it was 5.84% to 5.48%. What is past the end is kept in a small file beside the heat (2 to 5 KB here).
- **Over heat a mark is a rim,** not a fill: filled, it hid what it pointed at. Its number stands beside its place with a short line to it.
- **With heat on the skin is a dark grey** (`#6a6863`): on a pale one the low steps of blue and orange mixed to grey. Heat keeps some of its own light, so a belly in shadow still reads.
- **One measure under a name and beside a mark:** the largest value over the whole clip, before and now. Under 1 a stretch is said to be squashed. The person's own marks show no number.
- **Paint stays on the skin that hangs together** with its middle: a spot never reaches through to the other leg. `reachOf` in `paint.ts` and `Play.reach` in `explain_play.py` are one rule with one fixture.
- **Twitch opens as the worst in the clip,** as better or worse does: a jolt is there for one frame, and the map looked empty.
- **"Read"** stands beside the agent's name once it has waited again with the number of what it got. A wait whose caller hung up is over within a second and has heard nothing.
- **`GET /api` is short** (this changes D33, where it held all the help): names, groups, one line each. All of it at once was over 200,000 characters. `GET /api/<name>` has the rest, `GET /api/recipes` the orders of calls.
- **"Of the skin"** (the timeline's curves) is the share of the skin past a map's start, over the whole clip. For Moved it is the mean way in % of the height.
- **Slivers are not named.** Worst places and a mark's numbers leave out triangles too thin to see. The maps and curves keep them.
- **Nothing blocks:** one presentation is measured at a time, at low priority (nice 10); it opens at once and says "Measuring". A failed one says why.
- **Nobody speaks as the person:** the person's commands are refused over the app window's HTTP, and "You" is refused as an agent's name, also with look-alike letters, marks, spaces or unseen characters in it.

**Measured** on the walk of a horse, a pig and a dog, D78's start against its end and that against a later try, every step taken by commands and page events in headless Chrome:

- Three pairs were measured in 22 to 26 seconds on a busy Mac. A pair of 58,000 triangles took 67 at a much higher load.
- The heat found what D78 had not looked for: the pig's front leg jolts at 0.85 of the walk, before and after. The later try takes it from 5.5% to 2.9%.
- A frame of six tiles costs 1.3 ms of the processor and 4.3 with the graphics chip when all is off, 4.7 with heat, 8.4 with every layer and 20 marks a row, 14.5 with 60 large marks a row. Placing those 60 takes
  0.2 seconds, once.
- With everything off the drawn models are the same pixels as before. A present.json written before this reads, is measured and can be marked.

**Known limits**

- Folds are looked for up to 7,071 triangles, and above about 3,200 not at every moment. A model over 60,000 triangles is not measured. Each says so.
- Folded skin is inside, so its colour is mostly out of sight; Half or a mark's number helps.
- Models that change shape by shape keys are shown but not measured.
- Two still models of different kinds are red all over on Moved: the scale is for two tries at one model.
- A place on a model without bones is in words that take it to face +z.
- The agent's picture has no perspective, so sizes near its edge differ a little from the screen.
- "Read" means the agent has the words, not that it understood them. An agent's name is what it says it is, as in D58.
- Better or worse needs one mesh on both sides. On another mesh the row says so and keeps its own skin.
- The largest value of a row may be one small triangle's: a row can say "0.22 → 0.07" where most of its skin got better. The curves say how much of the skin.
- A row's line of numbers that goes from squashed to stretched can take two lines, and then moves what is under it.
- Words left at a question or a mark that is gone move to the general field when the newest round is on the screen, not before.
- Not looked at in the app's own window (WebKit), only in Chrome. The four scales were picked on three animals.

### D80. A thin triangle keeps its shape too, and one ruined triangle anywhere is seen

Decided 2026-12-30.

- **Problem:** D78 made the skin better as a whole and one place on the horse plainly worse. On the outside of its right elbow a triangle went from 0.26 of
  its rest width at worst to 0.07 in the walk: a crease where the leg meets the chest. The pig had the same behind its left front leg (0.76 to 1.43 times
  before, 0.43 to 2.66 after), at its left front toes and under its hips.
- **What was wrong with D78's own measuring:** it looked at edges, at the share of bad skin over the whole animal, and at folds. All three got better. Its known
  limits did name the elbow, as a small fold that does not show from the side. It was a flattened triangle, and it shows. `check_motion` measured edges
  only, and the check that keeps or refuses a skin looked round the leg tops only. D79's heat, which looks at every triangle, found it.
- **Cause:** the limit on edges (D78) moved the stretch into what nothing held. In a long thin triangle the height can go to nothing, or double, while all three
  edges keep their lengths.
- **Thin triangles are turned or split before the fit** (`slivers.py`, in `skin_auto`). Where two triangles share a long edge, it is laid across them the other way if the shape and the
  paint hardly move. Where they would, and only for the thinnest, the edge gets a corner where the height stands on it, so that the height is an edge, which the fit
  does hold. No corner is moved. The head is left alone.
- **What the fit still leaves is mended, a few spots at a time** (`muscle_mend.py`). From the worst triangle on, weight is moved between bones at its corners and the spots
  next to them, for as long as the triangles there gain together. No mend may take a neighbour past 2 times its width or under half of it, or one that is already past that more than a tenth
  further (`WALL`, `SLACK`), pull an edge past 1.8 times its length (`EDGE`), or put skin into the body in the walk or the trot (D82: but for a place or two). Each is kept or taken back by itself.
- **And no mend may dent the skin** (`BENT`): in no pose may it turn the skin along an edge more than 12 degrees further from how it lies at rest than it was turned there before. The first version had no such
  limit. It hollowed the horse's chest for a fifth of every step and put a kink in the dog's right hind foot, both smooth before, and every number called that a gain: a triangle can keep its width in a dent. It
  was found by looking. The limit costs little: bad skin in the walk 0.82, 0.61 and 1.05% without it, 0.98, 0.64 and 1.01% now. Counted from rest instead of from before the mend, it stopped nearly all mending at
  12 degrees and let dents of 25 through at 30.
- **The skin of an upper fore leg stays with the leg** (D62) through the mends (`TIED`): it slipped 2 to 3 hundredths more after them on the made-up animal, now half a hundredth.
- **The splits stop at the most triangles the muscle is made for** (`MOST` in `muscle.py`, 4,000). Without that a horse of 3,998 went to 4,054 and lost its muscle altogether. Turning adds none and goes on. What is thin is looked for
  again on the new mesh until nothing is found, so that a second `skin_auto` does not change the mesh under the inside parts.
- **A ruined triangle is counted, all over the body** (`muscle_geom.ruined`): ever under 0.35 of its rest width or over 2 times it, whatever its edges do. `skin_auto` gives
  how many there are with the first weights and now, and refuses a skin with more than the first weights had. `check_motion` has a row, `triangles`: one is enough
  for a warning, with the bone, the size and the time. Triangles lower at rest than 1% of the model's height are left out of this count, as too small to see. The measurements below leave out none.
- **Measured** on every frame, before D78, with D78 and now.

  | the named places, smallest to largest stretch | before D78 | D78 | now |
  |---|---|---|---|
  | horse, right elbow, outer side, walk | 0.26 to 1.13 | 0.07 to 1.59 | 0.64 to 1.24 |
  | the same, trot | 0.09 to 1.59 | 0.08 to 1.89 | 0.54 to 1.41 |
  | pig, belly behind the left front leg, walk | 0.76 to 1.43 | 0.43 to 2.66 | 0.63 to 1.63 |
  | the same, trot | 0.60 to 1.51 | 0.25 to 3.43 | 0.48 to 1.83 |
  | pig, left front toes, walk | 0.48 to 1.69 | 0.29 to 1.79 | 0.84 to 1.16 |
  | pig, under the hips, walk | 0.53 to 1.40 | 0.35 to 1.56 | 0.75 to 1.19 |

  | the whole body: dog, horse, pig | before D78 | D78 | now |
  |---|---|---|---|
  | triangles ever under 0.35, walk | 3, 9, 10 | 1, 2, 3 | 0, 0, 0 |
  | triangles ever over 2 times, walk | 1, 3, 7 | 0, 1, 3 | 1, 0, 1 |
  | bad skin, mean %, walk | 1.89, 1.36, 1.67 | 1.24, 0.94, 1.41 | 0.98, 0.64, 1.01 |
  | edges ever over 1.8 times, walk | 1, 1, 6 | 0, 0, 0 | 0, 0, 0 |
  | edges ever over 1.5 times, walk | 8, 4, 16 | 3, 0, 8 | 2, 1, 10 |
  | fore leg travel, % of height, walk | 3.9, 3.0, 4.6 | 4.0, 3.1, 4.9 | 4.0, 3.0, 5.0 |
  | triangles ever under 0.35, trot | 21, 12, 17 | 10, 9, 11 | 4, 3, 5 |
  | triangles ever over 2 times, trot | 19, 13, 13 | 5, 10, 7 | 5, 7, 8 |
  | bad skin, mean %, trot | 4.51, 2.75, 4.04 | 3.80, 2.31, 3.27 | 3.35, 2.14, 2.92 |
  | edges ever over 1.8 times, trot | 13, 3, 9 | 3, 0, 8 | 3, 0, 9 |

  Bad skin was measured again here for all three, and comes out a little different from D78's own table.
  Those are with the walk as it was before the straight fore leg, so that only the skin differs. With the straight fore leg (D78), the walk, D78 and now:

  | dog, horse, pig | D78 | now |
  |---|---|---|
  | horse's right elbow; pig's belly, stretch | 0.07 to 1.80; 0.43 to 2.57 | 0.66 to 1.17; 0.61 to 1.63 |
  | triangles ever under 0.35 | 1, 2, 2 | 0, 0, 0 |
  | bad skin, mean % | 1.19, 0.77, 1.39 | 0.93, 0.45, 0.99 |
  | edges ever over 1.5 times (none over 1.8) | 3, 0, 5 | 2, 0, 7 |
  | fore leg travel, % of height | 4.1, 3.1, 5.0 | 4.1, 3.1, 5.1 |

  By eye the creases at the elbow and the belly are gone in close pictures. From a normal distance the animals look as they did with D78.
- **Costs:** the triangle count rises by twice the edges split: 14 on the dog, 30 on the horse, 12 on the pig. The three animals take 72 to 100 processor seconds (46 to 65 with D78). The made-up animal of 3,980
  triangles has none to turn or split and more bad ones (430) than are mended (150, `MOST` in `muscle_mend.py`), and costs 220 to 290, the more the busier the Mac (208 with D78). A real horse brought to 3,998 triangles costs about 500, 377 by the clock,
  and 1.3 GB; with D78's code it was 345 and as much memory, so the 1 GB written there was low for it. The app waits 1,200 seconds.
- **Inside parts (D61)** were made again on the new skin: dog 154 parts (154 with D78), horse 144 (143), pig 143 (144: a small muscle at the front of its left upper arm finds no room and is left out). Of 5,000 random
  places on them in each frame of the walk one is outside the skin on the dog, by 0.03% of the body's length, and none on the horse and the pig. In the fixed poses 0.5%, 0.2% and 0.3% are, by up to
  2.9%; that was not counted for D78.
- **Tried and left out:**
  - Holding the height of a thin triangle inside the fit, as an edge is held. Alone it left the horse's elbow at 0.36 and the pig's belly as it was (0.37 to 2.56): the fit moves whole neighbourhoods, and these
    are single triangles. With the turned triangles it is the simpler pair, but gains less than mending.
  - Mending alone: the pig's belly stayed at 2.36 times, and long edges came back (5 over 1.8 times on the dog's trot, 3 with D78).
  - Turning and splitting alone: every named place is mended by it, but the inner side of the horse's elbow stays at 0.10 in the trot, and a fold at the grazing pig's neck stays flat.
  - A mend without the limit on edges: 6 edges over 1.8 times on the dog's trot and 2 on the horse's. With the limit at 1.5 the inner side of the horse's elbow is not mended.
- **Known limits:**
  - The inner side of the horse's right elbow is better than with D78 but not as good as before it: 0.69 before, 0.39 with D78, 0.47 now in the walk; 0.61, 0.10 and 0.17 in the trot. It shows only from between the legs.
  - Edges over 1.5 times come back a little, most on the pig and in the trot. Single small triangles elsewhere are worse than before while more of them are better.
  - `check_motion` still warns of one triangle on the dog and one on the pig in the walk. The trot and the fixed poses keep a few flat triangles (the trot none since D82).
  - Sitting, eating and the other fixed poses are mended too, but skin may go into the body there a little more than before (`ROOM`). The deepest fold of the grazing pig is
    8.4% of its height, 8.9% with D78 and 8.8% before it. It does not show in pictures from the side or the front.
  - Some bends stay: up to 12 degrees new in a mend, a trace of the kink in the dog's right hind foot among them, and what the fit itself bends is neither held nor counted. No check sees a dent: `check_motion` and the count of ruined
    triangles look at widths only. The grazing pig has one fold under its neck that goes flat, 0.01 of its width: 0.12 with D78, 0.05 before it.
    Mends without the limit opened it to 0.17.
  - A skin is refused for ruined triangles only against its own first weights, which ruin many more. One as bad as D78's is told, not refused.
  - The dog's worst edge in the trot, at a front foot, is as it was (gone with D81's trot). The back of its right front toes is squashed to 0.47 in the walk, by the straight fore leg and not by the skin.
  - The head's triangles are not turned or split. Settled on three animals and the made-up one, from stills and numbers, not watched playing. Animals skinned before this need `skin_auto`, `walk` and
    their inside parts made again.

### D81. The trot has a maker of its own

Decided 2026-12-31. The skin made for it is D82, the command D83. The numbers here are of all three together, from models made by the edit commands `rig_auto`, `skin_auto`, `walk`, `trot` and `inside_make`.

- **Problem:** the walk was made anew in D55, D60 and D78, the trot was still the first maker. Its stride was cut to 0.70, 0.52 and 0.56 of what it asked for (dog,
  horse, pig), because a swinging paw was held out over its landing spot before the body had got there; it landed on a wrist folded 24 to 42 degrees; and the
  body was highest just after a landing, not in the air. It looked like a quick shuffle. Every skin is fitted to the walk and the trot, so the trot shapes the walk's skin too.
- **What:** `stages/edit/trot.py`, built as `walk.py` is, one set of numbers by plan (paws or hooves) and size. `walk.poses` (the skin, the inside parts), the command and the animate step use it. The old
  maker is gone from `motion.py`.
- **What a trot is now:**
  - **Two beats.** A hind foot and the fore foot across from it land on the same key, for 0.38 of the cycle, and the other pair half a cycle later. Between them no foot is down.
  - **The bounce is worked out, not picked** (`bounce`): from gravity, the cycle's time and the share of it a foot is down, with a half sine of push while a pair is down and a free fall
    while none is. Lowest in mid stance, highest in the air.
  - **A paw is over its spot just as it lands.** With that the whole stride fits all three: 1.8 times the hip height for paws, 1.65 for hooves.
  - **Fore legs led by the upper arm on a straight wrist**, as in the walk (`ARM`, `FOLD`), hind legs by the thigh. The tables both gaits share have a row for each.
  - **The paw's height has a flat top** (`LIFT`), so all four are clear of the ground in the air without a higher peak, which would fold elbow and stifle further.
  - The trunk stays level, the head is quiet, the tail rides a little behind the bounce.
- **The walk is the same:** every key of it to the last bit, and no bone of it moved in the saved files. Its skin is better in the mean on all three (D82).
- **Sources:** dogs' stance share, hind joint angles and the thigh's curve, Fischer and others 2018 (doi 10.1038/s41598-018-34310-0); dogs' fore leg joints at the walk and trot (doi 10.17221/178/2019-VETMED);
  horses' cycle time, moment in the air and withers' rise (doi 10.3390/ani12213053); horses' stance share, collected (doi 10.3390/ani9100763). When a hooved thigh is most forward and most back is a walking horse's
  (Hodson and others 2001, a walk only, doi 10.2746/042516401776767485); how far it swings in a trot, 33 degrees in `THIGH`, is a pick with no source. No open curve of a pig's trot was found: its angles are the hooved ones. The stride, the lift, the upper arm's curve and the time of a paws' cycle are picks by eye.
- **Longer in the air than a real horse** (about 10% of the cycle, twice; published 2 to 9), so that it is seen.
- **Measured** on the saved files, before to now:

  | trot | dog | horse | pig |
  |---|---|---|---|
  | stride, hip heights | 1.47 to 1.80 | 1.09 to 1.65 | 1.17 to 1.65 |
  | one cycle, seconds | 0.42 to 0.47 | 0.63 to 0.77 | 0.43 to 0.50 |
  | speed at real height, m/s | 1.45 to 1.58 | 2.24 to 2.79 | 1.54 to 1.88 |
  | no foot down, % of the cycle | 12 to 22 | 6 to 20 | 11 to 21 |
  | hips' rise, % of hip height | 3.5 to 7.6 | 3.5 to 6.1 | 3.1 to 6.8 |
  | wrist at landing, worse side, degrees | 32 to 1 | 42 to 0 | 33 to 1 |
  | thigh's swing, degrees | 50 to 52 | 41 to 51 | 39 to 41 |
  | largest turn from one key to the next, degrees | 23 to 19 | 15 to 13 | 18 to 17 |
  | tightest elbow, degrees | 82 to 72 | 86 to 93 | 80 to 73 |
  | tightest stifle; hock, degrees | 96 to 86; 88 to 85 | 99 to 91; 93 to 79 | 100 to 93; 96 to 85 |
  | bad skin, mean % (worst key) | 3.41 to 2.47 (6.56 to 4.20) | 2.11 to 1.18 (3.32 to 2.11) | 2.97 to 2.13 (5.65 to 3.52) |
  | triangles ever under 0.35 or over 2 times | 8 to 0 | 10 to 0 | 13 to 0 |
  | bad skin in the walk, mean % | 0.93 to 0.49 | 0.45 to 0.43 | 0.99 to 0.91 |

  Feet slide 0.1% of hip height or less while down and go 0.3% or less into the ground, as before.
- **Inside parts** made again: as many as before (154, 144, 144), fitted to both clips. On the dog a core of the right upper arm is back and the small muscle at the right elbow is out. Of 5,000 random
  places on them in each frame of the walk and the trot, one or none in a whole clip is outside the skin, by 0.17% of the body's length at most. The parts at the elbow are thinner: the dog's and the horse's
  left one has under half the volume it had.
- **From walk to trot in a game:** both clips start as the left hind foot lands, so they are played at the same share of their cycle, never started afresh, and faded one into the other while the speed
  goes from one clip's to the other's. The hips stand 0.4 to 1.1% of hip height apart at the first key and 1.6 to 3.4% lower in the trot in the mean, which a fade hides. The fore feet cannot match: a fore
  foot lands a quarter of a cycle after the hind foot on its side in a walk, half a cycle after it in a trot. At the first key they are 23 to 30% of hip height apart. The poses are nearest at about a third
  and five sixths of the cycle, so a fade is best centred there. It was worked out from the clips, not tried in an engine.
- **Costs:** making the clip takes a third of a second. `skin_auto` takes 75 to 95 processor seconds on the three (D82). The inside parts take 100 to 210.
- **Tried and left out:** a longer time for the body to give before the stride is cut (no gain: the reach late in the swing was the limit); 1.75 hip heights for hooves (the horse's thigh swings too far);
  a higher peak of the swing (tighter elbows and stifles); a hind toe that keeps its own curve under the led foot (it pinches the skin, D82).
- **Known limits:**
  - The dog's and the pig's elbows, and every stifle and hock, fold further than before. The skin inside those elbows is squashed to 0.36 to 0.41.
  - **The dog's elbow folds much tighter than a real one's:** 72 degrees in the swing; eleven real dogs have a median of 110 and 117 (left, right), the tightest of them 78 (table 2 of doi 10.17221/178/2019-VETMED). Its walk
    closes to 86 to 88. A wrist that folds less does not help, it folds the elbow further (`FOLD` at 77 degrees: dog 71, horse 87, pig 70); one that folds 100 gains 1 to 6 degrees and turns the foot faster. A paw swung
    lower (0.08) gains 4 to 6, but the fore paws already swing low.
  - **The fore legs give under the load.** They land straight, then the elbow closes while the foot is down: dog 153 and 157 to 115 and 111 degrees, horse 154 to 124, pig 152 and 156 to 117 and 110. The leg gets 15 to 17%, 9% and 12 to 15% shorter (the old trot 11 to 12, 6 and 8 to 10); real dogs'
    elbows stay near 150 (the same table). The wrist does not fold. It reads as a deep, soft step. It comes from the long reach on these legs: a body carried higher, a longer time down and a quicker
    cycle each gained 5 degrees or less, and some of them cost stride.
  - The dog's fore legs, and the pig's right one, work mostly ahead of the body: the dog's lean 24 to 26 degrees ahead at landing and only 3 to 6 behind at lift-off. Its walk does the same. Feet set down further back (`before` 0.10) gain 2 degrees and land the leg 4 to 5 less straight.
  - The fore paws swing lower than in the walk (8 to 9% of hip height at the highest, 11 to 13 in the walk), the hind paws higher.
  - The horse's thigh swings 47 to 51 degrees where `THIGH` asks for 33, because the stride is long.
  - The head does not turn at all, it only rides up and down with the body. Next to the nodding walk it may look stiff.
  - Bad skin is two to three times that of the walk on the horse and the pig and five times on the dog, whose walk gained more than its trot.
  - The dog's and the pig's hind legs differ 11 and 12 degrees left to right, as in the walk. Rigged feet that stand unevenly are the likely reason; it was not traced.
  - A horse's tail is held out a little so that it stays off the ground, and hangs straight in the walk: 15 degrees between the two. Hind legs still pass through it (D78).
  - Under about 0.3 m the cycle is held at 18 keys (`LEAST`): the animal trots slower for its size (at 0.2 m a Froude number of about 0.4, against 0.6), and its feet turn up to 33 degrees from one key to the next.
  - Bones in the wrong place make a broken gait. An answer's `notes` now name a leg asked to reach past 101% of its length, in the walk too; other faults only show in `check_motion`.
  - Settled on three animals and the made-up one, from stills and numbers, not watched playing. Animals skinned before this need `skin_auto`, `walk`, `trot` and their inside parts made again.

### D82. The skin fits the new trot: a tail's root is fitted too, and one buried place no longer stops a mend

Decided 2026-12-31. Builds on D78, D80 and D81.

- **Problem:** with the trot of D81 and the skin's rules unchanged, some triangles still went to a third of their width or less in the trot, and no more of them were mended when more were tried.
- **Causes, each found by letting one limit go at a time:**
  - **The motion:** a hind toe did not follow its led foot, and folded 47 to 71 degrees under it. It now gives way past about 40 (`trot.CURL`). The paw's path, the stride and every
    other angle are the same.
  - **The skin of a tail's root was kept** while the skin beside it was fitted to the legs, so one ring of triangles took the whole difference (under the dog's hips, at the root of the horse's
    tail). It is fitted two spots deep (`ROOT`, `OWN`), and skin beside it may go on following the tail.
  - **Mends were taken back for one buried place** of those looked at: a hock that brushes the tail, a folded paw against the leg. All mends together may now bury two hundred-thousandths of
    the height squared in a clip (`ROOM`); the fixed poses keep the five they had.
  - **The skin of a fore leg was tied ten times too hard** in the mends (`TIED` 1000 to 100).
  - Edges at their worst count more (`SHARP` 2 to 3) and the lower leg keeps its shape more (`SHANK` 0.3 to 1).
  - `MOST`, the bound on mends, was not a cause: two animals have half as many bad triangles as it allows, and the third two more.
- **Measured** on the saved files, main before D81 to now, worst over every key:

  | | dog | horse | pig |
  |---|---|---|---|
  | trot, bad skin, mean % | 3.41 to 2.47 | 2.11 to 1.18 | 2.97 to 2.13 |
  | trot, most squashed | 0.26 to 0.36 | 0.17 to 0.43 | 0.31 to 0.38 |
  | trot, most stretched | 2.63 to 1.86 | 2.85 to 1.89 | 2.76 to 1.89 |
  | trot, longest edge | 2.46 to 1.66 | 1.77 to 1.43 | 2.01 to 1.62 |
  | walk, bad skin, mean % | 0.93 to 0.49 | 0.45 to 0.43 | 0.99 to 0.91 |
  | walk, most squashed | 0.40 to 0.36 | 0.47 to 0.53 | 0.42 to 0.41 |
  | walk, most stretched | 2.02 to 1.73 | 1.86 to 1.85 | 2.14 to 2.12 |
  | `skin_auto`, processor seconds, before and after this entry on the same trot | 87 to 88 | 69 to 75 | 88 to 98 |

- **Known limits:**
  - The crease inside a folded elbow stays at about 0.36 to 0.41 of its width in the trot (dog, pig): the elbow folds to 72 degrees, and more room there needs a dent, which D80 forbids.
  - A little worse in the walk: one small triangle over the dog's right hind toe (0.40 to 0.36) and one on the pig's (0.47 to 0.41).
  - Skin along a tail's root and the back of a hock turns 20 to 27 degrees further along single edges than before in the walk, up to 35 in the trot. In the fixed poses a few go much further
    (the pig's hock and jaw, 60 to 120), while about as many turn less.
  - The pig's fixed poses are a little worse (7.9 to 8.3% bad skin) and its grazing pose buries more skin at the throat. The dog's and the horse's are better.
  - Tail poses no clip has yet (25 degrees to the side, 30 up) stretch the root of a horse's or pig's tail to about 1.8 times.
- **Tried and left out:** the fit's edge limit set harder and tighter (better in the mean, single triangles far worse), `SHARP` 4 and 6 (the pig's hind toes in the walk), a third ring of the tail
  (the horse's), a second pass of mends and a lower lift of the fore paw (little gain each).

### D83. `trot` is a command beside `walk`

Decided 2026-12-31.

- **Problem:** only the command-line step made a trot, so a model edited in the app could have a walk and nothing faster.
- **What:** the edit command `trot` (D81's maker) for a four-legged rig from `rig_auto`, made and remade as `walk` is, with a `name` and no other argument. A figure on two legs is
  refused, with why. Its answer, and now the walk's too, gives the speed twice: in the file's metres, and for a model shown at its real height, as the engine exports are.
- **A clip says its gait** (`gait`: `walk` or `trot`, in the session and in the saved clip's extras). The inside parts read it: a clip that is a walk or a trot stands for the skeleton's own, each on
  its own. Before, any clip that moved in place stood for the walk. A clip without the word is taken for a walk.
- **`check_motion` knows a trot.** Three rows more, warnings only: `in_air`, `pairs` and `landing` (the limits are in `check.py`; docs/edit-worker.md lists them). A fore foot may fold to 107 degrees from
  rest, as far as the maker lets it. Everything else is judged as in a walk. The three trots made before D81 fail two of the new rows each (`landing`: 22 to 35 degrees; `in_air`: the body rises 2.6 to
  3.0% of hip height); the new ones pass all three. The rows see the beat, not the beauty.
- **Exports:** nothing assumed one clip or the name Walk. The master with its inside parts and the files for Unreal, Roblox and s&box carry both clips; a test takes two through all of them, with each
  exporter's own checks. None was opened in an engine.
- **`frames`** draws the whole animal for a clip that goes somewhere. It zoomed in on the legs of a walk and cut a horse's nose off.
- **Known limit:** the engine files are grown to real height, but the speed in a clip's extras stays in the master's metres, for the walk as well. Use `speed_at_real_height_m_per_s` from the answer. (Mended in D84: the speeds now grow with the model.)

### D84. Gallop, jump, attacks, flinch and death are carried over from ready-made motion

Decided 2026-12-31. The owner saw a first try on the horse ("they look wonderful") and the trot of D81 ("the trot is good", but the dog "would transition to a run sooner").

- **Problem:** the edit session could make an animal walk and trot, and nothing else. A first try with ready-made motion looked right but put hooves in the ground, let them slide, bent the tail's root far too
  much, pulled a kicking hind leg out of its hip, and had a seam in the gallop.
- **What:** `stages/edit/moves.py`, for any four-legged skeleton `rig_auto` makes. Paws get Gallop, Jump, Attack, Flinch and Death; hooves the same and Kick; both the Idle and Eat that
  `motion.py` already had. No Kick for paws: the source dog has none, and a dog does not kick.
  **Attack** is a lunge with paws and a headbutt with hooves. They had those names at first. Since D86 every move has such a name: here Gallop is now Run, Kick Attack_2, Flinch Hurt, and Trot Jog.
- **Source:** Quaternius's Horse and Shiba Inu, CC0 (NOTICE), kept as curves (89 kB, `tools/moves_extract.py`), no mesh and no skeleton. The bull was measured too and is not used: nothing in the skeleton tells which hooved
  animal is more like a bull.
- **How:** turns are carried over, never foot places. In the air a leg takes the source's lean and how far it is drawn up, so it cannot leave its hip. On the ground its foot is locked, over no more ground than the leg can
  sweep, and the body comes down as far as the legs need. Where the source's legs stretch, the foot lets go sooner. Then everything is lifted by its own lowest skin. The gallop is worked out as a ring, the jump grows
  out of it and back into it over 8 and 5 keys, at the gallop's own speed, standing moves start and end exactly as Idle starts, and a fallen body is laid on its side by its skin. The tail follows on springs, its four bones at most
  25, 22, 18 and 15 degrees from how they stand; where it has to be lifted off the ground, 45, 32, 20 and 16. The lift is spread over all four, most at the root: at the third bone alone it bent a horse's tail by 90 degrees, into a hook.
- **Where the source is changed,** each after looking at the first result on the three animals:
  - *The dog's jump.* The source gathers in mid-air and lands to push off, its fore legs flat along its belly. Now the hind feet are down before the hips are at their lowest, the crouch is half as deep, and the fore legs are tucked
    under the chest, not in it.
  - *The dog's gallop* has its hind feet land as the fore feet leave, so that there is a moment when it is gathered.
  - *The jump of an animal that carries its head low.* A pig's nose hangs 0.62 hip heights up, a horse's 0.88; with the same dive the pig's fore feet came down inside its jaw. Such an animal keeps half of the nose-down pitch and lifts its head.
  - *The kick.* The source's rump sinks before its legs are stretched. It stays up now, tipped over fore feet that stand, and the hooves reach 54% of the horse's full height, where they came to 30.
  - *The lunge* was called Bite. Most models' mouths are one closed skin, and the jaw opened 25 degrees tore it, and read as a curious look. The jaw opens 9 degrees, the head rolls less, the body snaps forward. A real bite needs a mouth cut
    into the mesh.
  - Feet and toes in the air fold softly up to a limit (a fore foot 122 degrees, a hind one 96), and a foot that reaches far out lands on a straight leg, not folded over an upright foot.
- **Speeds and sizes are picks:** a gallop goes 2.2 hip heights a cycle; its time goes with the hip height to the power .36 (0.60 s horse, 0.45 s dog and pig). A dog's jump takes 1.2 times the source's time, which is
  what its height asks of gravity.
- **When to change gait** is in the clips' extras, `change_up_m_per_s` and `change_down_m_per_s`, in the file's metres. Walk to trot is at Froude 0.35 (speed squared over 9.81 times real hip height), published for horses
  (Griffin and others 2004, doi 10.1242/jeb.01277) and taken for all. Trot to gallop is a pick: 1.1 for hooves, **0.55 for paws**, so that the dog runs just before its trot's own speed, as the owner asked. Real animals
  change later, near 2 to 3; the trot would play twice as fast by then. Going down each is 10% lower, so that an animal at the border does not flicker.

  | real speed, m/s | dog | horse | pig |
  |---|---|---|---|
  | walk to trot | 1.2 | 2.1 | 1.4 |
  | the trot's own speed | 1.6 | 2.8 | 1.9 |
  | trot to gallop | 1.5 | 3.75 | 2.5 |
  | the gallop's own speed | 2.0 | 4.8 | 2.8 |

- **Eat** shares the bend over the chest and two neck joints. The neck's root alone turned about 100 degrees on the horse and the dog, which folded the throat; now 64 to 70. The body tips up
  to 14 degrees (12 before), so that the nose comes to 1 to 4% of h above the ground.
- **The keys of Walk and Trot are the same to the last byte.** Only words are added.
- **Measured** on saved files of the dog, the horse and the pig, h being the hip height:

  | | now | target |
  |---|---|---|
  | a foot that is down moves over the ground, Gallop and Jump | nothing while it is locked; up to 0.4% by its skin, but 1.3% at one hind foot of the dog and 4.5% (horse) and 2.9% (pig) at the left fore, in the last part of the key in which it lands | 1.0% |
  | the same, standing moves | up to 0.5%; Kick 1.4 to 2.5% as one hind foot lands | 0.5% |
  | feet, tail and body under the ground | up to 0.4%, 0.7% in the dog's jump | 0.5% |
  | a leg leaves its hip | 0 | 0.1% |
  | the most a bone turns in 1/60 s | gallop 26 (horse), 29 (dog), 32 (pig) degrees; jump the same; kick 30 | 30, dog 40; jump 40 |
  | the gallop's last key against its first | 0 | the same |
- **One command, `make_move`, told which move,** beside `walk` and `trot`, which keep their own. A name beats nine commands: an agent reads one help text, and the answer lists what this animal has.
- **`check_motion` holds each move to what it is** (docs/edit-worker.md has the table): a jump may leave the ground, a death may lie down, and a move played once need not loop but must end as it starts. The limits are picks, just past what
  the dog, the horse and the pig reach. To tell a jerk at a loop's join from one the motion makes itself, the rest of the clip is now looked at nearer to the join (from 4 keys off, not 6), and a gallop's legs are held against
  any of its legs: a horse's fore foot happens to leave the ground at the join.
- **What does not suit an animal is told** in the answer's `notes`: a body that has to come down far, a jerk, and now a joint folded past what `check_motion` allows.
- **The exports now say the speeds.** They grew the model to its real height and left the speeds in the clips' extras as they were, so a 2.1 m horse's file said 1.6 m/s for a gallop of 4.8. The speeds grow with the model now, and
  every engine's `manifest.json` has them, as an FBX cannot hold them.
- **Tried** on the dog, the horse and the pig over the app's own HTTP commands: rig, skin, every move, undo, `check_motion`, save and the three exports. The only failed check was the horse's Jump: skin at the tip of its tail, held by the tail's first
  bone, went 0.34 cm into the ground (0.29 is allowed). With the skin of D85 no check fails on the three.
- **Tried on animals bent out of shape** (the same dog and horse with legs half or twice as long, the body half or twice as long, a knee or a hock out of line): nothing breaks and every standing move ends as it starts. What does not suit them
  is told: a paw on legs half as long, or with a body twice as long, folds a fore leg by 110 to 113 degrees in the gallop and turns a foot by 123 to 129 in one key.
- **Still bad:**
  - The skin, in the big moves (D85).
  - A paw on short legs or with a long body, above: it gets a note, not a gallop of its own.
  - Feet slip as an animal falls dead (2 to 15% of h).
  - The left fore slips as it lands in the gallop (above).
  - The horse's chest sinks from 58 to 43% of h as it lands from the jump, over legs that reach far out.
  - The lunge is no bite, and its mouth stays nearly shut.
  - The horse's hind legs go through its tail, as in the walk.
  - The horse's fore knees give as it eats, which looks a little like a bow.
- **Not checked:** other animals than these three, a cat, a figure on two legs, any game engine, and how any of it looks as it plays: it was judged from still pictures and numbers.

### D85. The skin is fitted, lightly, to the bigger moves as well

Decided 2026-12-31. Continues D80 and D82, and takes up the first "still bad" of D84.

- **Problem:** the skin was made for the walk and the trot alone. In the gallop, jump, attacks, flinch, death and eating it tore and folded.
- **Causes, looked for before anything was tuned:**
  - *The fit.* The neck, ears and tail kept the weights they first got, which nothing had tried in these poses: one triangle of the horse's tail tip came out 20 times too wide, and the tail fanned open.
  - *The tail.* A tail is loose strands, and what each got depended on the strand: of two corners side by side one went with the root and one with the third bone, so the horse's tail split into a hook and a stump.
  - *The motion.* Wrists folded 86 to 151 degrees in the gallop, jump and kick (97 in the trot), hocks up to 107 (D84 now holds them to 122 and 96 in the air). With four bones to a corner and plain blending, skin inside such a fold is crushed however it is fitted: a fit made almost only
    for these moves still ruined 130, 84 and 196 triangles (dog, horse, pig), about as many as are left now. (Wrong: it was the fit. D87.)
  - *Too few triangles* is not the main cause: the ruined ones are no thinner and no smaller than the others.
- **What:** `skin_auto` makes the moves of D84 and Eat, and picks the 12 moments least like the walk, the trot and each other. All 12 together weigh 7% in the fit.
  - Skin the fit used to leave alone is let go only where some pose tears it. It may not take up a leg's bone, and the face is never let go: fitted, the pig's jaw was squeezed as its head went down, which no measure of single triangles showed.
  - Along the tail a corner's share is now split between the tail's bones by its place along the tail (`skin.along_tail`), so strands side by side move together.
  - Bad triangles are mended in two rounds: for the walk and the trot exactly as before, then for the moves. A mend of the second round may not push a triangle past the limits in the walk or the trot.
  - Whether the muscle skin is used at all is still judged on the walk and the trot.
  - Above 2,500 triangles, or when the moves cannot be made for a skeleton, only the walk and the trot are used, and `leg_tops.without_moves` says so. An animal of 3,980 triangles took 13 minutes with the moves on a busy Mac.
- **Walk and trot against before** ("bad" is the share of skin stretched past 1.5 or under .67 of its width, over all keys; "ruined" is a triangle ever under .35 or over 2 times its width). Their keys have not changed.

  | | dog | horse | pig |
  |---|---|---|---|
  | walk, bad % | 0.49, now 0.48 | 0.43, now 0.43 | 0.91, now 0.91 |
  | walk, narrowest to widest | .36 to 1.73, now .44 to 1.71 | .53 to 1.85, now .49 to 1.80 | .41 to 2.12, now .47 to 2.17 |
  | trot, bad % | 2.47, now 2.45 | 1.18, now 1.19 | 2.13, now 2.1 |
  | trot, narrowest to widest | .36 to 1.86, now .40 to 1.94 | .43 to 1.89, now .45 to 1.96 | .38 to 1.89, now .39 to 1.93 |
  | ruined, walk and trot | 0, now 0 | 0, now 0 | 1, now 1 |

- **The bigger moves**, bad % and ruined triangles. The first is this fit on the moves as they first were, the second with the moves and the tail as they are now:

  | | dog | horse | pig |
  |---|---|---|---|
  | Gallop | 7.2, 23; now 7.1, 27 | 3.8, 6; now 2.7, 7 | 9.5, 25; now 9.9, 28 |
  | Jump | 12.1, 82; now 10.8, 60 | 9.3, 57; now 5.6, 23 | 15.2, 114; now 9.1, 27 |
  | Attack | 5.9, 24; now 4.4, 13 | 0.6, 3; now 0.4, 2 | 3.6, 9; now 3.6, 7 |
  | Kick | none | 2.1, 5; now 2.3, 6 | 5.7, 49; now 6.4, 71 |
  | Flinch | 1.7, 6; now 1.6, 7 | 1.2, 3; now 0.8, 1 | 1.8, 1; now 1.8, 1 |
  | Death | 7.4, 44; now 7.1, 35 | 6.2, 23; now 4.8, 19 | 11.1, 31; now 11.2, 33 |
  | Eat | 6.2, 8; now 5.7, 12 | 5.5, 2; now 5.2, 5 | 4.0, 4; now 4.7, 4 |

- **Cost:** about twice the time: `skin_auto` took 85, 74 and 105 s of processor time before (dog, horse, pig) and 168, 165 and 181 s now, run side by side.
- **Tails swing a little differently** in the bigger moves, because a tail is lifted off the ground by its own skin. The horse's was held too high by its torn tip.
- **The inside** (D61) stays under the skin: at most 0.4% of the body's length of a part comes through in any clip. **It pays for the moves.** Made with every clip there, Idle too, it has 137, 131 and 134 parts (dog, horse, pig; 134, 118 and
  121 with the moves as they first were), where the models of D81, with the walk and the trot alone, have 154, 144 and 144; and 67, 88 and 86% of their volume. What is lost is mostly in the legs and often on one side only (the dog's left
  kneecap and calf, the horse's two shin bones); the pig's jaw bone goes too. Crushed skin in a fold leaves no room. It took 5 to 7 minutes on a busy Mac.
- **Still bad:**
  - The dog's and the pig's gallop and jump: 7 to 11% bad. The insides of folded wrists and hocks are crushed. That needs another way of blending, not more fitting. (It did not: D87.)
  - The pig's kick is worse than it was (71 ruined, from 49): the legs stretch further, and the skin of the hocks and the hind toes pays.
  - A small corner at the dog's withers as it eats, and a strand of the horse's mane that sticks out under its throat, as before.
  - The pig's throat folds sharply in Eat, Attack and Death.
  - The inside loses parts to the bigger moves (above).
- **Not checked:** other animals than these three, a cat, a real animal of 1,200 to 2,500 triangles (its time is not known), and any game engine.

### D86. A clip's name is what a game asks for, the same for every animal

Decided 2026-12-31 by the owner, who picked Lunge in a presentation and saw two of three animals do something else: "all of the animation names need to take on generic categories like 'attack'".

- **Names:** Idle, Walk, Jog, Run, Jump, Attack, Attack_2, Hurt, Death, Eat. Jog was Trot, Run was Gallop, Attack was Lunge or Headbutt, Attack_2 was Kick, Hurt was Flinch. `move` in a clip's extras and in
  `make_move` is the same word in small letters.
- **What stays:** how the animal does it. The command that makes a jog is still `trot`, and a clip's `gait` still says `walk`, `trot` or `gallop`: those are kinds of step, which the checks and a game's change of pace go by.
- **An animal without one** (a dog has no Attack_2) does not have that clip, rather than another under its name.
- The motion did not change. Versions made before keep the names they were made with.

### D87. All weights move together at the end, and the folds of the big moves are no longer crushed

Decided 2027-01-01. Corrects D85, which said that with four bones to a corner and plain blending the skin inside a deep fold is crushed however it is fitted, and that it needed another way of blending.

- **D85 was wrong about the weights.** The fit follows a surface and holds edges, the mends take one triangle at a time. Neither asks what is measured in the end. Asked that, over every clip at once, the same bones, four to a corner, leave 6, 14 and 1 ruined triangles in the
  big moves (pig, dog, horse) where there were 171, 154 and 63. Twelve extra half-turn bones were tried too, in an earlier fit: 10, 18 and 15 ruined with them, 24, 21 and 2 without. They help one animal and harm another, so none are added.
- **What:** the last step of `skin_auto`, `muscle_ease.py`. From the weights the mends leave, all weights but the sole's and the face's go downhill together on each triangle's own two stretches, over every second key of the walk and the trot, every third of each move, and the fixed poses.
  - *How it goes down mattered more than any limit.* Going by the worst moment alone, in steps of a fixed kind, it jumped about near the bottom, and each change of a number gave another answer. The cost is smooth now, and the last 300 steps are fine ones (L-BFGS).
  - *Low counts can be won by skin that does not follow its bone*: an early version left the pig's hoof straight where it should fold, which only a picture showed. So skin is free for a little way only (2.5% of the height on a lower leg, 5% elsewhere, 0.5% in the walk and the trot), and each further step
    costs. Skin of a fore leg is held 20 times harder (D62). What moves, moves with its neighbours, or it costs a dent. Skin of a leg may not come in on its bone (`THICK`).
  - In the walk, the trot and the fixed poses it costs much for a triangle to go past what it was, or past what does not show.
  - One leg's skin never takes up another leg's bones, nor a tail or an ear a leg's.
  - It is kept only when the moves have fewer ruined triangles and the walk, the trot and the fixed poses lose nothing. Otherwise it is tried once more in smaller steps, and then the skin before it is used. `leg_tops.eased` says which, and why.
- **Buried skin, looked into.** A first version was refused on the horse because more skin lay inside the body. All of that is strands of the tail swinging against the hocks. It was so before (12.5 in ten-thousandths of the height squared, 12.8 now), and in pictures of the worst moments the two cannot be told apart.
  The body's own buried skin in the walk and the trot is none, before and after. So the two are judged apart: the body's own may grow by 0.1 (0.5 was allowed when they were one number), a tail's by a quarter.
- **Measured** on the saved files of full makes, "bad" and "ruined" as in D85. The numbers were chosen on the pig and used unchanged on the other two.

  | | pig | dog | horse |
  |---|---|---|---|
  | walk, bad % | 0.87, now 0.66 | 0.48, now 0.27 | 0.43, now 0.27 |
  | walk, narrowest to widest | .47 to 2.17, now .56 to 1.75 | .44 to 1.71, now .55 to 1.59 | .49 to 1.80, now .58 to 1.58 |
  | jog, bad % | 2.07, now 2.04 | 2.45, now 2.13 | 1.19, now 0.94 |
  | jog, narrowest to widest | .39 to 1.93, now .50 to 1.64 | .40 to 1.94, now .49 to 1.69 | .45 to 1.96, now .51 to 1.72 |
  | Run, bad % and ruined | 9.9, 28; now 7.4, 1 | 7.1, 27; now 6.0, 0 | 2.7, 7; now 2.1, 0 |
  | Jump | 9.1, 27; now 7.3, 0 | 10.8, 60; now 9.5, 4 | 5.6, 23; now 4.5, 0 |
  | Attack | 3.6, 7; now 3.4, 1 | 4.4, 13; now 3.6, 1 | 0.4, 2; now 0.3, 0 |
  | Attack_2 | 6.4, 71; now 5.1, 3 | none | 2.4, 6; now 1.6, 0 |
  | Hurt | 1.8, 1; now 1.5, 0 | 1.6, 7; now 1.1, 2 | 0.8, 1; now 0.4, 0 |
  | Death | 11.2, 33; now 8.4, 1 | 7.1, 35; now 6.5, 7 | 4.8, 19; now 3.6, 0 |
  | Eat | 4.7, 4; now 4.5, 0 | 5.7, 12; now 5.1, 0 | 5.2, 5; now 3.5, 1 |

  Feet slide and sink as before: the soles do not move. The whole body's volume stays within .005 of what it was at its least. Lower legs lie at most 5.4% of the height from where they were.
- **The inside** (D61), made again, has 132, 138 and 132 parts (pig, dog, horse; 134, 137 and 131 before). Which ones are left out changes a good deal with small changes of the skin.
  - *The pig's jawbone showed through its chin in Eat*, and the maker's own check had not seen it: it looked at moments at even steps, and the pig chews so evenly that its jaw was shut at each of them. Now one in eight of the moments is, one after another, the one furthest
    from all those taken, by the joint that is turned most (`_far`). In Eat 1.04% of the animal's pixels were bone, now .01. With a quarter of them chosen so the pig kept 127 parts, with all of them 124, and neither showed less: the parts that go are the thin ones deep in the lower legs.
- **Cost:** 33 to 55 s of processor time at 1,100 triangles. Past 2,500 triangles the big moves are not fitted to (D85), and this step is not made either.
- **Still bad:**
  - The share of skin stretched a little too far falls less than the ruined triangles do: the pig's Run and Jump are still at 7%.
  - The dog's Death has 7 ruined triangles, and one foot is thinner there at one moment (47% of its volume, 52 before).
  - One thin triangle under the pig's jaw closes up in Attack: it lies next to the face, which is not touched.
  - In the pig's Death, as it falls, an inside part shows for a moment (.5% of the animal, seen from below at one side; .02 before).
  - New bends of over 25 degrees, which the skin before did not have, are about 45 edges a clip on the pig and the dog in the mean, 8 on the horse. At the places looked at they are not seen.
  - Denser skins gain less surely. `skin_auto` alone on denser cuts of the same animals, ruined triangles in the moves: pig at 1,700 triangles 319, now 22, horse at 1,600 142, now 17, both only at the second try; the dog at 1,886 was refused twice, for more skin
    buried in its own body, and keeps its 562.
- **Not checked:** other animals than these three, and any game engine.

### D88. The tail gives way to the hind legs, and the last skin step starts again from its best

Decided 2027-01-01. Takes back "hind legs go through the tail" from the known faults of D78, D81 and D84, for all moves but the kick and the fall.

- **Problem:** a horse's tail hangs close behind its hind legs and is as wide as the gap between its hocks. Nothing knew that both take room, so each leg that swung back went through it: in 90% of the walk. The dog's tail did the same in its Death, which no note had.
- **What:** `stages/edit/tail_clear.py`, after every clip's body, legs and springs are made (walk, trot, all of `moves.py`, and the looping clips of `run.py`), and in the clips the skin is fitted to. The tail's four bones are turned the least that keeps its skin clear of the hind legs', back or to
  the side, whichever is less, evened over the keys, most of it at the root, and not into the ground. Only the tail is turned. A move starts, and but for a death ends, as it did.
  - *How it sees a leg.* Legs and tail are filled with balls, the largest that fit under each place of the skin, which go with the bones. The tail's skin alone was not enough: the dog's thick tail closed round its hock, and then no place on the tail was in the leg.
  - *The balls only suggest.* They are near the truth, not on it, and a tail turned for nothing changes what the skin is fitted to. So nothing is turned unless the skin itself crosses, by its winding number.
  - *A tail's root is left out*: skin shared with the rump, and places that roll into the rump when the tail is lifted behind legs that stand. Counted as a leg, they held the tail down.
  - *From where it hangs a tail can be caught between two legs that go back together*, as in a gallop. So it is also tried from behind the legs, and the cheaper is taken.
- **Measured** on full makes, against the versions before. Skin of tail and hind legs that lies in the other, mean over the clip and worst moment, in 1/10,000 of the height squared:

  | | before | now |
  |---|---|---|
  | horse, Walk | 50, 119 | 0, 0 |
  | horse, Jog | 17, 68 | 0, 0 |
  | horse, Run | 59, 217 | 0.1, 1 |
  | horse, Jump | 29, 233 | 0.2, 5 |
  | horse, Attack_2 | 47, 266 | 41, 244 |
  | horse, Death | 331, 740 | 23, 73 |
  | dog, Death | 97, 211 | 33, 60 |
  | dog, Jump | 0.2, 6 | 2.2, 19 |

  The pig's tail touches nothing, before or after. An independent test, triangle against triangle, agreed: the walk went from 58 of 61 frames crossed to none.
- **Beside the run a jump's tail takes 18 keys to leave and to rejoin its pose** (`TAILS` in `moves.py`), the rest of the body 8 and 5: lifted behind the legs it has further to go, and in 5 keys it flicked. Its tip's largest step went from 7.0% of the height to 2.8%.
- **The last skin step (D87) settled by luck.** The tail's small changes to the moves took the ruined triangles in them from 1, 14 and 6 (horse, dog, pig) to 9, 33 and 16. It goes down into the nearest of many valleys, and running it longer changes nothing. Which one depends mostly on the bones it lets go of
  first. Now it takes smaller steps, and up to three rounds, each from the best so far with all its bones to choose from again, as long as a round gains 3%. By its own count, from the same start: horse 7, now 2; dog 18, now 7; pig 16, still 16.
- **Cost:** `skin_auto` takes about twice as long as before, 5 to 8 minutes for these three at low priority on three threads. The tail itself took 11 to 27 s a move on a busy Mac.
- **Still bad:**
  - *The kick.* At its top both thighs are level with the tail's root, and the tail is wedged between them however it is turned.
  - In Death the tail still touches the legs a little, and it ends held out behind them in the air, not on the ground.
  - The pig and the dog, made anew, have more ruined triangles than the versions made under D87 (16 against 6, 28 against 14), so those versions stand. The rounds make a bad end rarer, not impossible.
- **Not checked:** other animals than these three, and any game engine.

## Open (not decided)

- **Triangle count per asset class.** Settled for six kinds by D34; a finer split (a small prop against a large one) is open.
- **One texture size across a set.** The size per asset class that was open here is replaced by a pick per asset with a
  512 px default (D28). Nothing holds the pieces of one set to the same size.
- **Bake: write our own, or adopt Hullyeah.** Decide after a measured trial on the hen.
- **Judge renderer:** Jolteon, or extend pipeline-legacy's viewer.
- **Nearest filtering per engine** (C10).
- **Bencho Pro blocks vs the GPL (found 2026-12-13, M12).** Five of the six proven blocks (`jelly-tabs`,
  `budget-slider`, `filter-chips`, `pixel-loader`, `toolbar`) are under the Bencho Pro licence
  (https://bencho.dev/licence), which forbids passing the blocks on "on their own, or as part of a UI kit,
  component library". That is not GPL-compatible (CLAUDE.md section 3), so D9's "look from the bencho source"
  cannot mean copying Pro source into this repo. Only `image-compare` is MIT. For now the five are written from
  design-ui.md with no Pro code copied (docs/kit.md). Decide: keep that rule, or get a different arrangement for
  Pro blocks.
- **skin-tokens.cpp licence.** `pipeline-legacy:NOTICE` says only "see their repos" for SkinTokens. Check it
  before rigging is ported.

## Corrections

Verified corrections to the raw research reports. Later docs rely on these; where a report says otherwise,
these win.

- **C1. Blender is not the rigger in pipeline-legacy.** `pipeline-legacy:scripts/rig.py` skins with
  skin-tokens.cpp on Metal. A user-installed Blender is used only for the s&box FBX export, the optional heat
  bind and facing-cue renders. (This repo writes its own FBX and needs no Blender: D67.)
- **C2. Map loss on glTF import is upstream sculta's problem.** `pipeline-legacy:forma/` already keeps base
  colour, metallic-roughness, normal and emissive maps through glTF import; only occlusion is dropped.
  Upstream sculta drops several maps.
- **C3. sculta/Forma's preview renderer draws material and vertex colours, never image textures.** It is not
  "grey only".
- **C4. Hullyeah does a CPU high-to-low bake.** Hullyeah (wrong-nebula/hullyeah, MIT/Apache) has
  `bake_pbr_maps(low, high, ...)` running on the CPU; Metal is opt-in (`--features gpu`) and only speeds up
  raytraced AO. Only its READMEs and that file were read: **trial before relying on it.** Jolteon (renderer)
  and BoneDry (skinned glTF, no FBX), from the same author, are likewise **untested**.
- **C5. Tencent Hunyuan licence terms.** It excludes the EU, UK and South Korea; above 1M monthly active users
  a separate Tencent licence is needed (not a hard cap); outputs must not be used to improve other AI models
  (other than Hunyuan derivatives). Source:
  https://raw.githubusercontent.com/Tencent-Hunyuan/Hunyuan3D-2.1/main/LICENSE
- **C6. TRELLIS.2 ports and their licences.** The ports ([trellis.cpp](https://github.com/pwilkin/trellis.cpp),
  [trellis2mlx](https://github.com/lyonsno/trellis2mlx)) and the TRELLIS.2 weights are MIT, but the DINOv3
  encoder weights are gated under Meta's own licence: check before commercial use.
  [trellis-mac](https://github.com/shivampkumar/trellis-mac)'s default background remover RMBG-2.0 is
  CC BY-NC: swap in BiRefNet (MIT).
- **C7. On hard-surface props, every image-to-3D model tried (Hunyuan, TRELLIS.2, GLB-Coder) lost to a code-built route** in pipeline-legacy (issue #351); Stephen later removed that code-built route as not useful (pipeline-legacy:docs/where-we-are.md). Trial TRELLIS.2 on
  organic subjects first.
- **C8. Mac speeds are other people's measurements.** On M4 Pro/Max and a base M5: about 3 to 9.5 minutes per
  textured asset at 512 on a cool machine; several times slower under long hot batches. **Not measured on our
  M5 Max.**
- **C9. No open model conditions generation on neighbouring assets.** Scene context comes from the workflow
  (Sensei's method): reference crop to clean product shot, a shared appearance brief, side-by-side set review,
  and judging in place under the scene light.
- **C10. Nearest filtering may not carry through every engine.** Check Roblox SurfaceAppearance especially; an
  exporter may need to write a nearest-upscaled texture. **Untested.**

Supporting fact (from the sculta research, not a correction): upstream sculta is MIT up to v0.4.1,
GPL-3.0-or-later from v0.4.2 to v0.5.1, and MIT again from v0.6.0 (commit 45f7851, 2026-12-28; checked 2026-12-29).
Issue [#362](https://github.com/wrong-nebula/sculta/issues/362), asking contributors to agree, was still open
then. Our copy (95595b2) is from the GPL time and stays GPL. D2 stands: a GPL repo can take either. Scripts can't yet assign image textures to materials
([#471](https://github.com/wrong-nebula/sculta/issues/471), open).
