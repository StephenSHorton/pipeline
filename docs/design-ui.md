# Pipeline UI design: "Dither"

Pipeline is a desktop tool that turns a picture or a prompt into a game-ready, PSX-looking 3D asset (see the
repo README for the product). This file is the spec for how its app looks and behaves.

- **Chosen:** 2026-12-12 by Stephen.
- **Name of the look:** "Dither". The PSX technique is the brand: a clean graphite tool where fills are
  ordered dither instead of gradients.
- **Own look on purpose.** Pipeline does not share tokens with Hearth's redesign (ember on obsidian). It
  shares only the foundation: the UI SDK, bencho and the interaction patterns described below.
- Companion file: [kit.md](kit.md), the register of every UI part, its bencho block and its UI SDK base.

## Reference screen

- **Where it lives:** the concepts canvas, https://claude.ai/artifact/74jNaCyk2ScZxfgysKU2en, artboard
  **"Dither · PSX technique (chosen)"**. Its source is a design-canvas file named `Dither.dc.html` (title
  "Pipeline · Workbench · Dither", previewed at 1440 x 900). It is not checked into this repo.
- **What it shows:** the Workbench screen with the hen as the open asset, all six stages clickable.
- **Numbers in it are samples.** The mock's header says so ("all figures are samples, not measured"). Treat
  every count, score and percentage in it (source triangle count, light scores, the generating percentage)
  as placeholder copy. Behaviour, thresholds and styling in this file are what to build.

## Two hard rules for components

These hold for every agent and every screen.

1. **Bencho is the parts library: use the bencho MCP heavily.** Bencho is a library of interactive React
   UI blocks, reached through the bencho MCP server. Before building any control, panel, loader, slider,
   picker, list or effect:
   - search bencho with `search_blocks`;
   - read the block's real source with `get_block`;
   - if bencho has a block for the job, use it.

   Hand-roll a part only when bencho has nothing close, say so in the commit, and list it under
   "Hand-rolled parts" in [kit.md](kit.md).
2. **Everything is converted to the UI SDK** (`@ui-sdk/react`, the same package Hearth's redesign uses).
   - A part's **behaviour** (focus, keyboard, pointer, open/close, selection, ARIA) comes from UI SDK
     components.
   - Its **look** comes from the bencho source, restyled to the Dither tokens below.
   - Convert on the way in: no bencho block lands with its own hand-made behaviour.
   - Nothing imports another UI kit: no shadcn, no Base UI, no Astryx. (pipeline-legacy's app uses shadcn
     + Base UI; they do not come over.)
   - **Display-only exception:** a piece with no behaviour (a loader, a dither swatch) may skip the UI SDK.
     Name each one in [kit.md](kit.md) with why.
   - **Lab page first:** each part gets a lab page (one screen showing all its states) before it is placed
     in an app screen.

### Blocks already proven on the reference screen

| Job | Bencho block |
|---|---|
| Six-stage picker | `jelly-tabs` |
| Triangle budget against the target | `budget-slider` |
| Judge: reference vs render | `image-compare` |
| Bake map toggles | `filter-chips` |
| Generating state | `pixel-loader` (or `image-gen`) |
| Floating viewport tools | `toolbar` (canvas toolbar) |

Good next candidates: `drip-slider` (cage distance), `scrubber` (light sweep), `collapsing-sidebar` (rail),
`progress-tracker`, `thinking-loader`, `dot-loader`, `file-wheel` (drop a picture to start an asset).

## Look

### Tokens

| Token | Value | Use |
|---|---|---|
| body | `#1b1c1e` | page ground |
| panel | `#232427` | rail, inspector |
| raised | `#2c2d31` | cards, controls |
| deep | `#161719` | viewport floor |
| hairline | `#ffffff12` | 1px borders; `#ffffff1c` emphasised, `#ffffff24` strong |
| ink | `#e9e7e1` | text |
| ink-2 | `#a5a39c` | secondary text (the darkest text allowed on these grounds) |
| accent | `#e4f04a` | acid yellow, sparingly: current stage, primary action, crop marks |
| on-accent | `#17180f` | text on the accent |
| warn | `#f2a541` | a little over budget |
| bad | `#ff6b5a` | well over budget, failed check |

Extra values the reference uses (not tokens yet; promote them if they recur):

- `#8a8983`: the unfilled bars of the budget slider (as a 25 % dither on transparent).
- `#ffffff07`: the 16px viewport grid lines.
- `#ffffff30` dashed: the "samples" badge border.
- `#e4f04a55`: the border of the Judge verdict box.
- Hard drop shadows, never blurred: `4px 4px 0 #0000004d` (toolbar), `3px 3px 0 #00000066` (compare grip).

### Dither, not gradients

Fills (budget bars, progress, score bars, selection rims, the viewport floor) use 2x2 Bayer steps at
25 / 50 / 75 %. `C` is the fill colour, `BG` the ground under it (often `transparent` or body).

| Step | CSS `background` value |
|---|---|
| 50 % | `repeating-conic-gradient(C 0 25%, BG 0 50%) 0 0/2px 2px` |
| 75 % | `conic-gradient(from 90deg at 1px 1px, C 75%, BG 0) 0 0/2px 2px` |
| 25 % (the inverse of 75 %) | `conic-gradient(from 90deg at 1px 1px, BG 75%, C 0) 0 0/2px 2px` |
| Large-plane texture | the same patterns at `#ffffff0c` on 4px |

The reference builds these with one helper, which is the recipe to port:

```js
const D = (c, bg, d) =>
  d === 50 ? 'repeating-conic-gradient(' + c + ' 0 25%,' + bg + ' 0 50%) 0 0/2px 2px'
  : d === 75 ? 'conic-gradient(from 90deg at 1px 1px,' + c + ' 75%,' + bg + ' 0) 0 0/2px 2px'
  : 'conic-gradient(from 90deg at 1px 1px,' + bg + ' 75%,' + c + ' 0) 0 0/2px 2px';
```

**Open point, large-plane texture.** DESIGN.md says "`#ffffff0c` on 4px". The reference uses
`repeating-conic-gradient(#ffffff0c 0 25%, transparent 0 50%) 0 0/2px 2px` (2px) for the 72px band at the
foot of the viewport, and `#ffffff0d` at `4px 4px` for the placeholder tile of an asset with no render.
Pick one on the dither lab page and update this line.

### Selected state

**Selected = solid fill with a dithered 2px rim.** Recipe from the reference (`SEL` helper):

```css
border: 2px solid transparent;
background:
  linear-gradient(C, C) padding-box,
  repeating-conic-gradient(C 0 25%, transparent 0 50%) 0 0/2px 2px border-box;
```

`C` is the accent for the current stage, the active tool and the chosen radio; ink (`#e9e7e1`) for a
pressed filter chip. Text on it is on-accent (`#17180f`).

A "current row" (the open asset in the rail, the picked light in Judge) is quieter: raised background plus a
4px dithered stripe on its left edge (`D(accent, transparent, 50)`, inset 6px top and bottom).

### Shape, type, viewport, contrast

- **Corners:** 2px for most parts, 4px for panels. Borders are 1px.
- **Type:** Inter (400/500/600) for body text; JetBrains Mono (400/500/700) for labels and every number.
  Section labels are mono 11px/500, uppercase, letter-spacing .04em, ink-2.
- **Viewport:** a 16px pixel grid on the deep floor (`linear-gradient(#ffffff07 1px, transparent 1px)` both
  ways, `background-size: 16px 16px`); yellow crop marks around the render (four 12px L-corners, 2px accent
  strokes, set 6px outside the tile); `image-rendering: pixelated` for anything that should read as pixels.
- **Contrast:** text 4.5:1 or better.
- **Icons:** stroke SVGs (stroke 2, `currentColor`), no emoji.
- **Focus:** `outline: 2px solid #e4f04a; outline-offset: 2px` on `:focus-visible`.

## Screens

### Workbench (main screen, from the reference)

One asset, one stage at a time. Layout at 1440 x 900: 10px page padding and 10px gaps.

- **Header bar** (44px, panel, 4px corners):
  - a 16px logo square in a 75 % accent dither;
  - "Pipeline";
  - a mono breadcrumb: set / asset / stage;
  - a "Style brief v2" button (raised);
  - the primary "Run <stage>" button (accent fill, on-accent text, 600).
- **Set rail** (left, 220px, panel), a `nav` labelled "Set assets":
  - label "<SET NAME> · <count>";
  - one 38px row per asset: thumbnail 26px (the render, pixelated, or a letter on a 25 % dither), name, its
    current stage in mono; the open asset is the current row (see Selected state above);
  - the set's style brief as a small card;
  - pinned at the bottom, the worker status: a dithered dot and "<generator> · this Mac · idle" or
    "· <n>%".
- **Stage bar** (above the viewport): the six-stage picker plus a one-line blurb for the stage.
- **Viewport** (deep floor with the 16px grid, min 600px tall):
  - top left, mono status: "PSX PREVIEW · <tex> PX · NEAREST · <light, map or WIRE>";
  - top right, the triangle count;
  - a 72px dithered band at the foot;
  - the render tile in the middle with crop marks; it becomes the image compare in Judge;
  - the floating toolbar at the bottom centre.
- **Stage inspector** (right, 320 to 350px, panel), an `aside` labelled "Stage inspector":
  - "STAGE 0N / 06" in accent mono, then the stage name as the heading;
  - the stage's controls (below);
  - at the foot, a Back button ("Back to <previous>", or "Open sheet" on Concept) and a primary Next
    button ("Next: <stage>"; "Accept, export" on Judge; "Export master GLB" on Export).

The six stages and their blurbs in the reference:

| # | Stage | Blurb | Inspector in the reference |
|---|---|---|---|
| 1 | Concept | Four-view drawing sheet from the set's shared style brief. | Facts: sheet, brief, status |
| 2 | Generate | Dense source mesh from the sheet, TRELLIS.2 on this Mac. | Pixel loader + percentage + dithered bar |
| 3 | Reduce | Cut to the PSX triangle budget, keep the silhouette. | Budget slider, readouts, silhouette bar |
| 4 | Bake | Albedo with light removed, roughness, normal, AO at 128 to 256 px. | Map chips, texture size, file list |
| 5 | Judge | PSX look under three lights, against the reference. | Light rows with scores, verdict box |
| 6 | Export | Master GLB, then s&box, Unreal and Roblox. | Facts: master file, one row per engine |

**Copy to fix:** the mock's Concept facts say the sheet is "front, side, back, 3/4". The real four-view sheet
(pipeline-legacy:scripts/flat2d/views.py) is front | right | back | left. Use the real views.

### Set view (not designed yet)

There is no artboard for it. The design page names only what it has to do:

- review the set's concept sheets side by side before any 3D is made;
- let Judge compare an asset with the rest of the set, not only with its reference;
- show the set's shared style brief.

Design it in the Dither look, on a lab page first, before building it.

### Settings (not designed yet)

There is no artboard for it. Put here only choices the design page already makes into settings:

- the generator (TRELLIS.2 planned as the default, pending the DINOv3 licence item open in
  [decisions.md](decisions.md); Hunyuan only as an opt-in);
- the PSX texture size per asset class (an open decision);
- the engines to export to (s&box, Unreal, Roblox).

Add nothing beyond these without a design pass.

## Interaction details (from the reference)

Each of these is behaviour to build with the UI SDK base named in [kit.md](kit.md). Timings and curves are
the reference's.

### Stage picker (`jelly-tabs`)

- A `tablist` labelled "Stages" in a panel pill; each stage is a `tab` with `aria-selected`.
- **Selected pill:** accent selected style (solid plus dithered rim), on-accent text, mono 12px/500, 28px
  tall. It plays a jelly swell once on selection: 640ms linear keyframes `0% scale .95 .95 → 28% 1.27 1.06 →
  52% 1.1 1.24 → 72% 1.19 1.13 → 88% 1.15 1.17 → 100% 1.16 1.16`.
- **Unselected pills:** raised fill, ink-2 text, `scale: .95`; on hover the text goes to ink.
- **Neighbours make room:** every other pill slides away from the selected one along x by half the selected
  pill's growth plus 6px, with `translate 420ms cubic-bezier(.3,1.5,.5,1)`, delayed 22ms per step of
  distance, so the push ripples outward.
- **Side effects of picking a stage:**
  - the light flyout closes;
  - entering Judge switches the viewport tool to Compare;
  - leaving Judge while Compare is on switches the tool to Orbit.

### Triangle budget slider (`budget-slider`)

- A `slider` labelled "Triangle budget", 96px tall. Range and target in the mock: 400 to 3,000, target
  1,500.
- **Bars:** 31 bars, 4px wide. Bars up to the value are filled; the bar at the value is solid tone, the
  others a 75 % dither of the tone on body. Bars past the value are a 25 % dither of `#8a8983`.
- **Swell:** bar height is `12 + 26 * s * exp(-d²)`, where `d` is the distance from the value in bars
  divided by 1.9, and `s` is 1 while held and .55 at rest. Height eases with
  `160ms cubic-bezier(.3,1.4,.5,1)`.
- **Value pill:** sits above the bars, shows the count, is filled with the tone, on-accent mono 12px/700. It
  stays between 14 % and 86 % of the width and scales to 1.08 while held.
- **Target mark:** a 7px diamond in ink under the bars at the target.
- **Three states** (tone and the line under the slider, which is also the slider's `aria-valuetext`):

  | State | Condition | Tone | Text |
  |---|---|---|---|
  | Within | value ≤ target | accent `#e4f04a` (not green as in bencho's original) | "Within budget · N under" |
  | A little over | value ≤ target + 300 | warn `#f2a541` | "A little over · +N" |
  | Well over | above that | bad `#ff6b5a` | "Well over · +N" |

- **Pointer:** press anywhere to jump there and capture the pointer; drag to set; release to let go.
  Cursor: pointer, grabbing while held.
- **Keys:**
  - arrows ±50 (±500 with Shift);
  - PageUp/PageDown ±500;
  - Home/End go to min/max.
- **Readouts under it:** source mesh triangles, "Kept 1 in N", and silhouette match with a 75 % accent
  dither bar.

### Image compare in Judge (`image-compare`)

- The render tile is an `img` normally. With the Compare tool on it becomes a `slider` ("Reference against
  render", 0 to 100, focusable).
- **Two layers:** the PSX render underneath, the reference clipped on top with
  `clip-path: inset(0 <100 - p>% 0 0)`.
- **Divider:** a 2px ink line with a 30px ink grip square holding a left-right chevron, hard shadow
  `3px 3px 0 #00000066`. Cursor `ew-resize` (`grab` when Compare is off).
- **Tags:** "Reference · front" at the top left, fading out when the line is under 30 %; "PSX render ·
  <light>" at the top right, fading out when it is over 70 % (120ms).
- **Drag:** pointer down jumps the line there and captures the pointer; while dragging the line follows with
  no transition.
- **Flick:** on release, if the last speed was over 0.0025 of the width per ms and the last move was under
  90ms ago, the line glides to the nearest edge in the direction of travel (0 or 100 %). Otherwise it stays
  where it was let go. Glides use `420ms cubic-bezier(.2,.9,.3,1)` on both the clip and the line.
- **Keys:** arrows ±5 %, Home 0, End 100, each with the glide.
- **Inspector next to it:** one row per light (name, a short note, a score with a 75 % accent dither bar).
  Picking a row re-renders under that light. Below the rows, a verdict box with an `#e4f04a55` border.

### Bake map chips (`filter-chips`)

- A `group` labelled "Maps" of toggle buttons (`aria-pressed`): Albedo, Roughness, Normal, AO, Metallic.
  Metallic starts off: lean PBR has metallic only on metal.
- **On:** the selected style in ink, on-accent text. **Off:** 2px `#ffffff1c` border on body, ink text.
  Mono 12px/500, 30px tall.
- **Plus to tick:** each chip leads with a 14px plus made of two strokes. Turning it on rotates and shortens
  them into a tick, `transform 420ms cubic-bezier(.24,1.34,.38,1)`; turning it off reverses it. Nothing else
  moves.
- **Press:** `scale: .96` while pressed.
- **Preview link:** turning a map on makes it the map shown in the viewport. Turning off the shown map falls
  back to the first map still on.
- **With it:**
  - a "Texture size" `radiogroup` (128 px / 256 px; checked one in the accent selected style);
  - the list of files to write (`<asset>_<map>_<size>.png` with RGB or R8);
  - the note "Albedo has the light removed. Nearest filtering, no mips, so pixels stay pixels."

### Generating state (`pixel-loader`)

- A `role="status"` grid, labelled "Generating source mesh": 6 x 6 cells, 4px gap. Each cell is a 2 x 2
  block of 3px accent squares.
- **Animation:** cells rest at opacity .15 and flash to 1 at 22 % of a 1.8s loop,
  `cubic-bezier(.45,0,.55,1)`, infinite. Each cell is delayed `(column + row) * 0.65 * 0.085` s, so the
  wave runs diagonally from the top left.
- **Beside it:** the percentage in accent mono 22px/700 and a line of what is happening ("Building the source
  mesh"). Under it, an 8px bar in a 75 % accent dither.
- The rail's worker status shows the same percentage while it runs.
- This is display-only behaviour; see [kit.md](kit.md) for whether it skips the UI SDK.

### Viewport toolbar (`toolbar`, canvas toolbar)

- A `toolbar` labelled "Viewport tools", floating at the bottom centre: panel fill, 1px `#ffffff1c`, 4px
  corners, shadow `4px 4px 0 #0000004d`.
- **Buttons:** 34px icon buttons with `aria-pressed` and an `aria-label`: Orbit, Frame asset, Wireframe,
  Light, a 1px separator, then Compare with reference. One tool is active at a time.
- **Active tool:** a pad behind the icon in the accent selected style grows in (opacity 160ms,
  `scale .72 → 1` over `220ms cubic-bezier(.24,1.34,.38,1)`), and the icon turns on-accent. Hover on an
  inactive button: raised background.
- **Light button remembers its choice** (this is the bencho block's "shape tool remembers your last
  choice"):
  - its icon shows the current light (sun, lantern, cloud);
  - a 13px corner notch on it (`aria-label="More lights"`, `aria-expanded`) opens a flyout above the bar:
    Noon sun, Lantern, Overcast;
  - the flyout rises in (`260ms cubic-bezier(.22,1.14,.36,1)`, from 8px lower and scale .96);
  - the notch scales to 1.3 while open;
  - the picked light is shown in accent on raised.
- **Picking a light** closes the flyout. Outside Judge it also makes Light the active tool; in Judge the
  Compare tool stays on.
- **Wireframe** shows the mesh lines, and the viewport status reads "WIRE". In Bake, the viewport shows the
  map picked in the chips.
