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
- **What it shows:** the Workbench screen with the hen as the open asset, all six stages clickable. Its look
  (tokens, dither, type) is the spec; its layout is replaced by the 2026-12-13 rules under Screens (D16).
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

### Layout rules for every screen (D16)

Decided 2026-12-13 after a UX round (decisions.md D16 to D20). The look above stays; the reference screen's
*layout* does not. The app shows **versions, not stages**.

**Do not build** (the old app's patterns, and four details the round's judge rejected from its own mock-ups):

- stage tabs, a stage picker or a stage inspector on any main screen; boxed step cards that look like tabs;
- a versions strip along the bottom of the window (versions go in a column on the left);
- panels, cards or chips floating over the 3D view (Figma removed floating panels for the same reason);
- palette swatches or colour pickers anywhere (D18: the style brief is text);
- Run and Next buttons in two places; more than one yellow button visible at once;
- a kind picker or hidden "Options" on Make; a second home screen (a "desk") between Stephen and the asset;
- two makes at once (more may wait in line, D30), or "make all".

The six M12 kit parts stay in the kit with their lab pages; only `image-compare`'s handle and the dither
pieces are expected on the main path. The budget slider and map chips may return inside Settings or a
"Shaded" menu, never as a stage panel.

### Start: nothing is open (D30)

With no asset and no set to open, the window holds the Make field in its middle and nothing else to decide:

- the heading "What do you want to make?" and one box (720px): words (Enter makes, Shift and Enter starts a new line),
  "Choose a picture or model" (the Mac's file picker), "Draw 4, I'll pick" (below), the texture size, and **Make**, the only yellow button, off until
  there are words or a file. The keyboard starts in the words;
- under it "Or drop a picture or model anywhere in this window." A refused make says why in that place, with its link
  ("Open Settings", "Make again"), and what was typed stays;
- a small link, "Open a set you already have": the folder picker. An asset's own folder opens that asset; a folder with
  no assets is refused in words.

Make creates the set itself ("My set") and opens the new asset. The top bar has no Make field here. This is not a home
screen: an app that has opened something opens the last asset, or its set when that asset is gone.

### Top bar (every screen)

44px, panel: the logo, the set's menu, the asset's name in words, then the parts below and nothing else.

- **The set's name is a menu** (D30): the sets the app knows with the open one ticked, then **New set** and **Open a
  folder**. Picking a set goes to its screen, and so does picking the open one: that is the way from an asset to its set.
  Two sets with one name show their folders under it. New set makes "My set", "My set 2" and so on, and opens it.

- **Make field:** labelled **"New asset"**, with the button **"Make new"**, so it is never taken for the note about the
  asset below (D30). Drop a picture or a model file, or type words, then "Make new". No kind picker. Between the field and
  Make new stands the one choice, the new asset's **texture size** ("Texture 512 px", a list of 128, 256, 512 and 1024 px,
  D28). It is back at 512 px once a make starts; a refused make keeps it, like the words in the field.
  **"Draw 4, I'll pick"** (D74) is a small checkbox before the texture size, here and on the start screen: off, and off again once a make starts. It is
  gone while a model file is in the field. In a narrow bar, and with makes in line, its words are "Draw 4". While something is made
  in a bar under 1600px it is there only once the field is in use or has something in it, so the field and the running make keep their room.
  A click on it gives the words the keyboard back; Enter on it makes.
  The paperclip opens the Mac's file picker, and a file dropped anywhere on the window lands in the field ("Drop to make"
  shows there while it is held over the window). A file waits in the field, in place of the words, until Make; taking it
  out brings the words back. A file that was moved or deleted before Make is refused ("No such file: ..."), never read as
  words; so is a folder.
  While a make runs, Make new puts the next one in line and says so; that line goes by itself when its make starts.
  A picture or words start a make that draws the four-view sheet and builds from it (decisions.md D22,
  [generator.md](generator.md) section 9.1); a dense model file works as before. If a model the make needs is
  not installed, nothing is made: the make message names what is missing, with a link, "4 models to download first:
  TRELLIS.2, DINOv3, BiRefNet, Qwen-Image-Edit-2511 · Open Settings", which opens Settings on the first one.
  The Make field keeps the dropped file or typed words, so pressing Make again later just works.
- **What is being made**, in one small button: "Making Old cart". Clicking it opens that asset; its tooltip and its name for
  assistive tech hold the version, the step and the time so far. Beside it stands "2 waiting", the makes in line (below). In a narrow window it and the breadcrumb shorten,
  and with makes in line the small button is the name alone beside its yellow mark. The
  field's hint shortens last: only while something is made, in a window under about 1200 px, or 1320 px with other makes in
  line. There is no room for both there, and what is being made must never lie over Make new.
- **"Needs you"** with a count, a menu of what waits on Stephen (a finished version to judge, an asset's newest
  version that failed or was cut off by the app closing, a note nobody could read, drawings to pick from (D74), makes held in line, an agent asking to
  show him something, D19, D58). A failure counts until something newer is made of that asset. It is a menu, never a page; a long one
  stays in the window and scrolls.
- **Settings.**

**The message line.** An answer to a press (a refusal, the models still to download, "Models ready") stands on its own full
line right under the bar, wrapped rather than cut, with its one link and a close button (D30). An agent's queued show
(D19) uses the same place. With nothing to say the line is not there.

**Names.** An asset is shown by its folder name as words: "an-old-wooden-cart" reads "An old wooden cart". Only on screen:
the folder, the files and the game files keep their names, and the breadcrumb's tooltip has the folder name.

### Asset screen: the light table (main screen)

One asset. Layout at 1440 x 900, 10px padding and gaps.

- **Real height** (D31), a small panel over the versions column, because it is the asset's and not one version's:
  - "About 1.9 m tall" with "The app's guess" under it, or "1.9 m tall" with "You set this". Under a metre in centimetres. Not
    known: "Say how tall it is". A pencil at its right says it can be changed.
  - Pressing it makes it a field in the same place, all of it selected: Enter or leaving it saves, Escape puts it back. It
    takes "190 cm", "1.9 m", "6 ft 2", and says what it reads when that is not what was typed ("That is 1.88 m"). An agent's
    show waits while the keyboard is in it, as for a note. A number alone that could be two things is asked about as it is
    typed: "190 cm or 190 m? Add the unit". Left with something that is no height, the field stays open with "Not saved yet."
    and the reason; emptied and left, the old height is back.
  - One line says what that means for the shown version's game files, as they are now: "Writing Version 5's game files at
    1.9 m", "Version 5's game files are this tall", "... are still 1 m tall until you open them", "... get this
    height when it is finished". If they could not be written: why, Try again and Details.
- **Versions column** (left, about 240px, panel), a `nav` labelled "Versions":
  - at the top, the reference picture (if any) small;
  - then one row per version, newest first: a 116px picture of that version's model, "Version 5", the day and time (today's
    say the time alone), the **Before / Now switch**, and short marks only (D26): "Accepted", "Went back to Version 4" with a small back arrow (D25), or "Failed",
    "Stopped", "Making", "Reading your note", "Needs Claude Code". Notes, settings changes and error text are not on the rows; they stay
    in version.json;
  - all the pictures of one asset share one camera, framing, light and look: the angle and light the two views open
    with, in colour, with the app's hard pixels and no floor. The framing fits every version, so a bigger version looks
    bigger. Orbiting, the light and the turn never change them;
  - a version with no model shows its state in words in the picture's place ("Failed", "No model"); while one is being
    made, the pixel loader stands there. Rows keep one height from the first paint, with "loading" inside;
  - **any version goes on either side** (D30): press Before or Now on its row. Putting the version of one side on the other
    swaps the two. Both shown rows have the current-row look. A click on a row still makes it the before; the newest is the
    now unless he picks otherwise. Keyboard: Up and Down move, Left makes the row the Before (as Enter does), Right the
    Now. With one version there is no switch.
- **Two views** (the rest of the width), side by side, labelled "Before · Version 4" and "Now · Version 5" in mono, the
  switch's own two words, at the top edge of its tile (inside the tile border, not floating over the model):
  - the left tile's heading has a plain button, "Go back to Version 4", when that version is finished (D25). It adds a
    new version, a copy of that one, which becomes the now; the version he left becomes the before. No question first:
    nothing is lost. While this asset is being made the button is off and says why;
  - one camera, locked across both: orbit, pan or zoom in either moves both;
  - nearest-sampled textures, PSX look, the 16px grid floor;
  - under each tile what its model is made of, read from the drawn model: "2,000 triangles · 512 px", in bold where the two
    differ. At the right under the now tile, the checks: a quiet **"Checks passed"**, red only for a failure ("1 check
    failed"), "Checks so far" for a version that never finished. It opens on the count and every warning and failure in the
    checker's words;
  - why a version failed or stopped is said in its tile when it is picked (below);
  - **what changed**, one line right under the two views (D30): "7 → 8" (the arrow points at the
    newer one), then what is recorded, and no more:
    - a note is quoted as a note: You asked: “The wheels should be rounder” (an agent's note carries the agent's name);
    - a reason an agent wrote carries its name: "Claude: The spokes are uneven";
    - nothing changed: "Made again with the same settings." and the recorded reason, if there is one. A setting named with
      the value it already had is not a change. It never says two versions look alike, or what a picture shows;
    - the left one is not what the right one was made from: "Version 8 was made from Version 7. ..." comes first, and "the same
      settings" are "Version 7's settings". When the
      left one was made from the right one, the line speaks of the left one;
    - gone back: "Version 9 is a copy of Version 7: you went back to it.";
    - "7 settings" at its end opens each change: the setting, from and to, and its reason. Words longer than two lines are
      whole in there;
    - the two lists ("7 settings", "Checks passed") open over the view like the Shaded menu does and close on Escape or a
      press outside. They are not panels: nothing stays over the model;
  - under that, docked (not floating): a **light slider** (sweeps the key light round the model),
    a **turn slider** (turns both models), "Colour / Grey", and a small "Shaded" menu with Wire and Normals. When a version on view was saved with its
    inside parts, **"Skin / Half / Inside"** stands between the two (D77): Half is the skin of the model's right side and the parts
    under the rest, Inside the parts alone. A version without any keeps its skin. The facts under the tiles stay the skin's. With none on view there is no such control.
- **Decision bar** (bottom, full width, panel): a text field that names its version, "What's still
  wrong with Version 5?" (D30), the plain button
  "Make Version 6 from this note", and the only yellow button, "Accept Version 5". A pin button adds what he is
  looking at to the note ("Light 72° · turn 105°"). An unsent note and its pins stay with their asset while the app is
  open (D30). Beside Make is the same **texture size** picker (D28): it says the
  size the shown version was made with, also one that is not in the list (2048 px), and marks it with that version's
  name. Once another size is picked its border turns ink, and Make works with no note: "Make Version 6 at 1024 px". With
  a note too, Make reads as before and the picked size wins over the agent's. Making the version, or showing
  another one, drops the pick. While a make runs, Make puts this one in line, and once there is something to make the bar says
  so: "Makes run one at a time. It starts when Old cart is done." (on two lines beside the game files in a small window). The
  game files exist when a version finishes, so Accept is the last click. Once accepted, the button reads
  "Version 5 accepted" with a plain "Undo" beside it (D25).
- **The line under the bar** (D30): what Accept does, then the game files.
  - "Accept puts it in the farm set", and once accepted "✓ In the farm set". The set holds one version of each piece, the
    newest accepted one, so an older version says "Version 8 is in the farm set". A set named "My set" reads "In My set".
  - "Game files for" **s&box**, **Unreal**, **Roblox**: a plain button for each engine that has files, which opens that
    engine's folder in Finder. Files that do not have the asset's height are written at it first, a few seconds, and then
    opened (D31), also when a height was typed and the button was the next press. "All files" opens the folder they are all in; its tooltip has the time they were written.
  - A rigged model's s&box files were never opened in s&box, and pressing s&box says so (D67). Otherwise only Roblox has
    something left to do by hand, so only pressing Roblox says it, in a small note over the button:
    "Roblox files opened in Finder. After import, set ResampleMode to Pixelated." It stays while he is in Finder.
  - A version with no game files says why instead: "Game files are written when the version finishes", "No game files: this
    version did not finish".

**While a make runs**, the same frame: the "now" tile shows the version being made as its steps finish
(the reduced cut, then the baked model), the before tile stays. Above the tiles, one plain line of
steps with ticks, only the steps that really run, in plain words (D30): "✓ Drawing · ✓ Building in 3D · ✓ Tidying ·
Simplifying · Painting · Saving game files", with "Reading your note" first when there is one. Not boxes, not clickable.
At its end "You can leave it running." ("Can take over an hour." before it only once it really draws or builds in 3D) and
Stop. Never a time left. Stop reads "Stopping" at once, also on a screen opened after the press; a press just above or below it counts,
and when the make is still there 15 seconds later the message line says so and Stop can be pressed again.

- **One bar for the whole make**, the 8px dither bar under that line. It only moves forward, and starts again for no step.
  Each step counts for the share of the time it took in the makes kept so far; a step that is off, or whose result is
  reused, does not count. No other percentage is shown.
- **The first make** has nothing to stand beside, so while there is one version the left tile holds what it is made from:
  "The drawing it is made from" (under it "Front · right · back · left"), or "The model it is made from" for a dropped
  one. From Version 2 on the left is the earlier version.
- **Before there is a model** the now tile holds the pixel grid with what is happening, in the running step's own words
  ("Drawing four views", "Cutting out drawing 2 of 4", "Painting it: step 5 of 12"). Under that, how long this part has run,
  counted each second, and what it took before ("4 min 12 s so far, usually 12 to 18 min"): what it took, still never a time
  left. Where the bar cannot move, a sentence says so ("The bar stands still until this drawing is done."). From Version
  2 on the drawn sheet shows there as soon as it exists (D17).
- **"Redraw with this note"** stands beside the drawing while the drawing is the newest thing (it draws or builds), off
  until the note has words. It stops this make and makes the next version in its place, before anything that waits in line.
- **The grey cut** is headed "Version 1 · not painted yet".

**Drawings to pick from** (D74). A version made with "Draw 4, I'll pick" shows its drawings where the model will be, and the
views, the what-changed line, the view controls and the decision bar are away until one is picked: there is no model to look at or judge yet.

- **Two by two**, each sheet as large as the room gives (about 380px at 1440 x 900, 300px at 1200 x 760), with its words
  beside it, not under it: "Drawing 2", what the checks found ("Left view is cut off at the edge of its picture"), and "Build
  this one". The whole tile is the button. One whose front view is not usable says "Cannot be built".
- **While they are drawn** the step line stands on top with its Stop. The one being drawn has the pixel grid; a finished one can be pressed at once.
- **Waiting:** "Draw 4 more" and "Stop" in one row on top, as high as the step line whose place it takes, so no drawing moves when the
  last one is finished. Nothing is yellow. Four more come first in the list; it scrolls.
- **Picked while something else is made:** that tile has a double ink edge and "Waits in line" under its name, and the version's row says
  "Drawing 2 waits in line". Another press changes the pick; "Draw 4 more" is away.
- **Stopped, failed or cut off:** the row on top says it, with Start again. What was drawn can still be picked.
- **A build that was stopped or failed** brings the drawings back: the one that was built says "Tried" and "Build it again",
  the row on top has Try again or Start again and "Draw 4 more", and the decision bar stays for a note.
- **Many flaws in a small window:** the ones that do not fit are left out whole (the tooltip has all); the name and "Build
  this one" always show.
- Once the build starts it looks like any first make, the drawing on the left.

**Makes wait in line** (D30). Make, Make new and Try again always work: while something is being made, what they ask for
waits. Makes still run strictly one at a time.

- **"2 waiting"** beside "Making Hen" in the top bar opens the list in the order they will start: each one's name, what it
  is (the note in full, "New asset", "Version 7 again") and Remove. Nothing waiting: no button. No reordering.
- **What was asked stays visible:** a new asset answers on the message line ("“a tin milk churn” waits in line. It starts
  when Hen is done."; long descriptions are cut there, whole in the list), a note under the decision bar ("Waiting in line: “Shorter legs”"). The screen stays where it is.
- **Version numbers** are given when a make starts, so "Make Version 7" counts this asset's makes that wait.
- **A failed or stopped make** ends only itself; the next in line starts.
- **One that cannot start** when its turn comes (a model is gone) stays in the list with the reason and a Start button, and
  the next one goes.
- **After the app was closed** the list is still there and nothing in it starts by itself: "2 were waiting when the app
  closed. They start when you say so." Needs you counts them.

**While an AI edits it** (D33, D36). An AI editing a version through the app's commands (`edit_open` to `edit_save`)
changes nothing on screen but one row, kept inside the light table:

- **One row on top of the versions list**, where a version being made stands, edged with the current row's dithered
  stripe: "Claude Code is editing from Version 2" (the name the AI gave, never assumed), its last change in the worker's
  own words ("cut lower_jaw free; 0 open edges, 60 triangles added", up to three lines, whole in its tooltip; "Looking at
  it" before the first change), its newest `look` picture in the picture's place (the pixel loader before the first),
  and **one action, Stop**, which closes the session without saving ("Stopping" while it does). The row is not an option
  of the list: there is no version to pick yet. It may be taller than a version's row.
- It comes from `edit-event` as the session opens, changes and looks, and from `edit_list` when the screen opens (a
  session can be older than the screen, or than the app). A save or a close takes it away; a save reads the versions
  again, so the saved version stands where the row was.
- **The saved version** is a version like any other (Accept, Go back, Before / Now). Its row's short mark is "Edited
  from Version 2 by Claude Code"; the what-changed line gives the AI's one-line why with its name ("Claude Code: Opened
  the mouth ..."), and never "Made again with the same settings".
- **Its game files** are written after the save (D52); until then the line under the bar says "Writing the game files",
  and if that fails, the core's words. Then it shows the engine buttons like any version. A rigged version has a
  button for all three (D67). One saved before s&box took rigs gets those files when it is shown; until then the height line
  says "Its s&box files are not written yet" after the files' size. It is not a failure.
- Nothing pops up and nothing takes focus. Not built yet: the `frames` sheet shown with the saved version, and playing
  its clip (the plan's Slice 2).

**When a version did not finish** (D30), its tile's heading says so: "Version 7 · failed" in red, "· stopped", "· not
started". In the middle of an empty tile, or in one row under a model that is there (never over it): one plain sentence, a
hint, a button, and **Details** with the tools' own words.

- **Try again** does what can work, and the hint says what that is: after a flat or broken shape a new drawing (the same
  settings would give the same shape), after a full disk or a missing tool the same make. Where nothing would change by
  itself there is no button, and the hint says what to do ("Say below what to change"). A stopped one says "Start again".
- It adds a version; nothing is replaced. A finished version stands beside the new one, if there is one, not the failed one's
  words. A note the failed one was made from is named on the new one's what-changed line ("Your note for Version 2: ...").
- The words come from the core (`app/core/src/trouble.rs`), never from the tool.

**A note** (D20) is never out of sight. While it is read the now tile says "Reading your note" with its words. When nobody
can read it the version is "not started": "Notes need Claude Code, which is not on this Mac. Install it, then try again."
with "Get Claude Code" and "Try again", which reads the note into that same version. Once made, it stands on the
what-changed line.

### Set screen

- **The style line** on top (D18): "Style for everything new in this set", then the words, editable in place. It is as
  tall as its words. Enter or leaving it saves.
- **Pieces**, the first tab (D30): every piece as a card with a picture, its name in words and how it stands. A click opens
  its light table, on the version that waits if one does.
  - What waits on him comes first, edged in ink: "Ready to judge · Version 6", "Version 3 failed", "Version 4 not started", "Pick a drawing · Version 1".
    Then the one being made ("Making · painting"), then the rest by name ("Version 8 · accepted"). These are the rules of
    Needs you. A version made by going back never waits for him: he chose it himself.
  - The picture is of the version there is to judge, else the accepted one, else the newest with a model. It is drawn like
    the versions list's pictures, by the same small renderer, one at a time, the cards on screen first. Each piece is framed
    on its own; how big they are beside each other is for the Lineup. No model yet: the pixel grid while it is made, else
    "No model yet".
  - Nothing of the other two tabs is read until they are opened.
- **Lineup**: the accepted versions stand together on one floor, each at its real height (D31), under the set's one key
  light, with one light slider for all of them. The camera has no perspective, so a metre is the same everywhere in the row.
  Under each piece: its name, its height ("1.9 m", "About 45 cm" for a guess, "No height yet") and the version that stands
  there (what waits is said in Pieces and Needs you). A press on the name opens the piece, where its height can be changed.
  - Pieces with no known height stand at the size they were made, and a line under the floor names them and says so.
  - A small piece gets at least 124px of floor for its name. A name takes two lines at most and is cut to the room under its
    piece. Zoomed in, a name near the edge moves in and one past it goes; the others stay. With under 96px from piece to
    piece there are none, and a line says they are too close together in this view and that the Pieces tab has the names. Another line counts
    the pieces not accepted yet.
- **Sheets**: each piece's newest drawing (`concept/sheet.png`) side by side with its flaws in
  words. Under D17 the make does not wait for this review.

### Agents showing Stephen a model (D19)

An agent runs `pipeline show <asset folder> [--before N] [--now M]`. If the app is open it comes forward on that
asset with those two versions; if not, it opens. If Stephen is typing in the decision bar, nothing moves: the
request waits as one line under the top bar ("Pipeline Lead wants to show you hen, Version 4 against 5 · Show
me"). Build agents testing the app never run this against Stephen's own app.

### Presentation: an agent shows models, before and now (D58)

`#/present?id=<id>`. An agent's `present` comes forward here, or waits as one line under the top bar while a note is typed
("Claude Code wants to show you “The back no longer sinks” · Show me"); it is in "Needs you" until opened.

- **Head:** the way back to where the person was, by name ("Back to Hen"), the title, who shows it.
  Over another presentation it is "Back to the last presentation": the first is not lost.
- **Rows:** one per model: its name, Before, Now. Inside each tile's top edge, which model it is ("Version 3"). With no before anywhere there is no Before column and no heading. Up to
  three rows fill the window; more scroll.
- **One camera:** drag any tile and all turn; Shift or the right button pans; the wheel zooms (a pinch, where the rows
  scroll). The arrow keys turn the models. Every model is framed to its own size, before and now of a row at one scale.
- **One clock:** Play or Pause, Normal or Slow (a third), and a clip picker when there is more than one clip. A model
  without the picked clip stands still and says so under its name ("No Attack_2"; one side without it: "Before has no Trot"); one with no clip at all stands. Before a pick, rows that open on different clips say which ("Plays Walk"). When before and now have different lengths, both stand
  under the name. With reduced motion it starts paused.
- **Skin / Half / Inside** beside them when a model shown has inside parts, for all of them at once (D77); the clip plays on.
- Nothing here accepts or makes a version, and no button is yellow.

#### It explains itself, and can be argued with (D79)

- **What changed** stands under a row's name in the agent's one line, with what it asks and the answers to press ("Before", "Now"). The last press counts, the picked
  one again takes it back, a small button adds words. The agent's question about the whole stands over the general field.
- **Controls, one row under the models:** Play, speed, the timeline, the clip; then Marks, Layers, Flip, Brush, Skin / Half / Inside, and Heat with its key last, so that turning it on moves nothing. When they do not fit they are two rows: the time over what is drawn.
  A control with nothing to show is not there. On is ink with the dithered rim.
- **Heat:** the switch turns the last map on and off; beside it the menu: Off, Stretch, Moved, Twitch, Folded in, and while one is on "Better or worse" (blue and red, for two of one mesh) and "Worst in the clip" (on by itself for Twitch and for better or worse). It opens off, unless
  the agent asked for one. Beside the menu the key: two numbers, or "Better" and "Worse", and the ramp in the very steps drawn on the skin. Under each name one line: the
  largest value before and now ("Stretch 1.90× → 1.38×", "Squashed to 0.35× → 0.60×"), or "Measuring", or why it could not be measured. Its room is kept while heat is off.
- **Timeline:** 40px high with and without curves, so a heat map moves nothing. Drag it; the hand is an ink line with a cap. With heat on: the before a broken line, the now a whole one, a small
  square at the highest point of each (press it to go there), and a sign where a mark of any row is: the agent's square, the person's round. Pointing at it says the moment and both values. It is about the open mark's
  row, else the one last pressed or rested on, else the one that changed the most, and says its name when more than one moves.
- **Marks:** the agent's paint is dots in the accent's yellow, the person's stripes in violet; their numbers square and round, on the model, in the list and on the timeline. Over heat the paint is a rim, so what it points at stays in sight; the number
  stands beside its place with a short line to it. A press on any of the three opens the mark, and changes to its heat map when one is on:
  its clip plays, the clock stops at its moment, the camera flies there. Previous and Next walk through those not done. The person's own mark opens on exactly what they saw when they painted it. The open number is over all others. Closing it goes back to the whole model, unless the person has turned it since, and to the map that was on.
- **Conversation:** a 300px panel at the right (360 from 1500 wide), there when there is something to say or "Talk" is pressed. Marks in order, each with place and numbers in mono; the open one holds replies, a reply field, Done, and for the person's
  own Edit and Remove. Then what was said in general, then the field. No bubbles: a coloured edge says whose words, whole for the agent, broken for the person. Text is text: no HTML and no links.
- **Brush:** a drag on a model paints and the clip stops; a drag off the model, or with Space held, turns it. The column's foot becomes the new mark: size, undo, throw away, and after each stroke the keyboard is in its words: with paint on the model no letter is a shortcut. Paint may be sent without words; thrown away, its words go too.
- **One row alone:** press its name or double click a tile; again, or Escape, for all. Its name, line and question go over it, and its two tiles beside or over each other, as the model comes out larger; its pixels stay as large as they were.
- **Rounds:** a picker in the head when there is more than one. An earlier round can only be read: no fields, no brush, its picker edged in the warn colour.
- **Live:** what an agent says comes in without a reload; no camera moves and nothing typed is lost. Drafts outlive the screen and the next round; what was begun on the round before is finished there and goes to the newest: under the same mark or question, else into the talk with what it is about in front. Words to a question that is gone stand in the general field. "Listening" stands beside the agent's name while it waits for the person's word, "Read" once it has read all of it.
  Words or paint not sent hold other presentations back, as the note field does.
- **Keys**, when no field has the keyboard: Space play, `,` and `.` one step, H heat, M marks, N and P next and previous mark, B brush, `[` and `]` its size, Cmd+Z its last stroke, F held to see the before in the now's place,
  Escape out of the brush, the lone row, the open mark. The arrow keys turn the models.
- **Reduced motion:** it starts paused and the camera is there at once.
- **Past ones:** `#/presentations`, from the set's menu and from the start screen, while any are kept: title, how many models, the round, open marks, who and when. One not opened yet is bold.

### Agreements: before anything else

While any model licence is not accepted, the window holds one centred panel and nothing of the app (decisions.md D29):
a short heading, one sentence, a compact list (what each model does, its licence's name as a link), one line naming the
licences that limit use, and the only yellow button, **"Accept all"**. No checkboxes, no forced scrolling, no Decline. A
link opens that licence word for word in the same place, with Back. Focus starts on the heading, goes to Back in a
licence, and returns to the link that opened it. It fits the smallest window without scrolling.

- **When this Mac has something to warn about** (D32), one line over Accept all: the banner's first warning word for word,
  with its dithered mark, red when it will not work at all (an Intel chip, macOS below 14) and the warn colour when it may
  be slow or fail (memory, disk), so someone on an Intel or 16 GB Mac learns it before accepting. It may wrap to two rows
  and the screen still fits 1200x760. No line when there is nothing to warn about, or when this Mac cannot be read.
  It only says it: no link, no close, Accept all as it is. A banner closed in the app does not hide it here.
- **While the licences are being read** the window is the bare ground: no panel, no hairline.
- **After Accept all** the keyboard goes back to where it was in the app, or on a first start to the start screen's field.
- **When the accept could not be saved:** plain words first ("Pipeline could not save your answer, so nothing was
  accepted. Press Accept all to try again."), the tool's text under Details. When the list changed meanwhile, the new list
  shows and says to press Accept all again.
- **When a licence cannot be read,** at the start or while the app is open, "Pipeline could not read its model licences"
  stands in front with the reason and Try again, the keyboard on its heading. The app behind keeps what was typed.

### This Mac: the hardware banner (D32)

The app reads this Mac's chip, memory, macOS version and the free space where models and sets live (on the Mac, nothing
sent anywhere; `read_hardware`) and judges them against what was measured. It warns and never blocks.

- **Nothing to say, nothing shown.** A Mac with 64 GB or more, Apple Silicon, macOS 14 or later and room for the models
  gets no banner.
- **Otherwise one line under the top bar**, the message line's look with a dithered warn mark: the worst warning, then one
  link, "See this Mac in Settings" or "2 more in Settings" (the other rows Settings marks), and a close button. Red mark
  and edge when it is known not to work at all (an Intel chip, macOS below 14); the warn colour when it may be slow or
  fail (memory, disk). The same fact is red in its Settings row, in its line over Download and on the agreements screen too. It stands on the
  start screen too, where a new person lands, and on Settings without its link. Never over the 3D view, no yellow button.
- **Closed stays closed** until one of the facts it stood on changes: the chip, the memory, the macOS major version, either
  disk crossing its line, or the models a make needs. Free space moving within its line, or a model being installed, keeps
  it closed. The key is kept beside the settings file (`hardware-dismissed.json`).
- **Words.** The sentences come from the core (`core/src/hardware.rs`), so the banner, Settings and the download panel say
  the same thing. Times on other Macs are never given: only one Mac was measured, so the words say "may be very slow or
  fail", "will likely fail or be very slow", and what is known (the drawing needs about 52 GB).

### Settings: the models and This Mac

A screen at `#settings`, opened by the top bar's Settings button. Two sections, **Models** and, under the models list,
**This Mac** (D32: the chip, memory, macOS and the room for models and for sets, each with what it means, then one line
on where everything was measured). Nothing else goes in it without a design pass. (The other choice the design page makes into a setting, the engines to export to, waits
for that pass. The texture size is picked per make instead, D28. The generator is not a choice yet: TRELLIS.2 is the default
and Hunyuan a later opt-in, D22.) Full spec: [generator.md](generator.md) section 9.2.

- **Reached from** the "Open Settings" link of a make refused for want of models, too. It is never a second home screen.
- **Layout** (the same 10px frame as the light table): a left column (about 240px, `nav` labelled "Models"), one row
  per model: name, what it is for, and its state in mono ("Not downloaded", "Not checked yet", "Checking 41%",
  "Downloading 1.2 GB of 2.6 GB", "Ready · found on this Mac", "Ready", "Failed: ..."). Arrow keys move, Enter
  selects.
- **Right panel:** the model's name, licence name and link, size, where its files are, one plain line on the licence, then
  the **full licence text** in a scroll area with soft edges only where there is more.
- **Bottom bar of the panel**, docked like the decision bar: the only yellow button on the screen, **"Download
  (607 MB)"** (or "Check the files on this Mac" when they are found there). While installing: the 8px dither bar, mono
  "1.2 GB of 2.6 GB", a plain "Cancel". Failed: the one-line message and a plain "Try again".
- **Over Download, before many gigabytes come** (D32): what this Mac means for that model in plain warn-coloured lines,
  for example "With the copy Pipeline saves on its first drawing, this needs about 95 GB, and the disk models go on has
  40 GB free." Download stays there: it warns, never blocks.
- No modal, no overlay on any 3D view, no checkbox wall. Licences are accepted on the agreements screen, never here.
- When every needed model is ready, the line under the top bar reads "Models ready · Make again".

## Interaction details (from the reference)

These parts stay in the kit. Under D16 the stage picker, budget slider, map chips and toolbar are off the main
path; keep their behaviour notes for where they return (Settings, the "Shaded" menu).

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
  - a "Texture size" `radiogroup` (128 px / 256 px; checked one in the accent selected style). The app's own screens
    use the texture size picker in the two bars instead (D28);
  - the list of files to write (`<asset>_<map>_<size>.png` with RGB or R8);
  - the note "Albedo has the light removed. Nearest filtering, no mips, so pixels stay pixels."

### Generating state (`pixel-loader`)

- A `role="status"` grid, labelled "Generating source mesh": 6 x 6 cells, 4px gap. Each cell is a 2 x 2
  block of 3px accent squares.
- **Animation:** cells rest at opacity .15 and flash to 1 at 22 % of a 1.8s loop,
  `cubic-bezier(.45,0,.55,1)`, infinite. Each cell is delayed `(column + row) * 0.65 * 0.085` s, so the
  wave runs diagonally from the top left.
- **On the app's screens** only the grid is used, with what is happening beside it: how far the make is, is the step line's
  one bar (D30). The rest of this part is for a single step or model on its own.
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
