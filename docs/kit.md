# Component kit register

This is the list of every UI part in Pipeline's app: which bencho block its look comes from, which UI SDK
component gives it its behaviour, where its lab page is, and how far along it is. Update a row whenever a
part changes state. The look itself is specified in [design-ui.md](design-ui.md).

## Names used here

- **bencho:** a library of interactive React UI blocks, reached through the bencho MCP server
  (`search_blocks` to find a block, `get_block` for its full source, CSS, packages and settings).
- **UI SDK:** `@ui-sdk/react` (with `@ui-sdk/core`), an unstyled, accessible React component library
  (Apache-2.0, https://ui-sdk.dev, source https://github.com/vercel-labs/ui). It is the same package Hearth's
  redesign uses.
- **Dither tokens:** the colours, corners, type and dither fills in [design-ui.md](design-ui.md).
- **Lab page:** one screen in the app's lab that shows a single part in every state (rest, hover, focus,
  pressed or held, disabled, plus its own states, such as within / a little over / well over for the budget
  slider).

## The conversion rule

Every part is built the same way:

1. **Find it in bencho first.** Run `search_blocks`, then `get_block` on the best match, and read its real
   source.
2. **Behaviour from the UI SDK.** Focus, keyboard, pointer, open/close, selection and ARIA come from a UI SDK
   component. Strip the block's own hand-made event handling and ARIA, and wire its visuals onto the UI SDK
   parts.
3. **Look from the bencho source, in Dither tokens.** Keep the block's motion and structure. Replace its
   colours, corners and fonts with the Dither tokens, and its gradient fills with the dither recipes.
4. **Convert on the way in.** No block is committed in its original form "to convert later". Nothing imports
   shadcn, Base UI, Astryx or any other UI kit.
5. **Lab page before use.** The part gets its lab page, showing every state, before any app screen places
   it.

A part with no behaviour at all may skip step 2 (see "Display-only exceptions"). A part bencho has nothing
close to may be hand-rolled (see "Hand-rolled parts").

## Register

About the UI SDK column:

- Component names were checked against the published `@ui-sdk/react` 0.1.0-beta.17 package and its docs.
  They are its real module names and parts (for example `@ui-sdk/react/slider` exports `Slider`,
  `SliderControl`, `SliderTrack`, `SliderIndicator`, `SliderThumb`, `SliderValue`).
- "likely" means the component exists, but nobody has yet checked that it fits this block's behaviour.
- "to choose" means no fit has been picked.

Re-checked on 2026-12-13 against the installed 0.1.0-beta.25 (its bundled docs in
`app/node_modules/@ui-sdk/react/docs`). The six built parts below use the bases named in their rows.

| Part | Bencho block | UI SDK base | Status | Lab page |
|---|---|---|---|---|
| Six-stage picker | `jelly-tabs` (Pro: rebuilt from design-ui.md, no source copied) | `Tabs` (`TabsList`, `TabsTab`, `TabsPanel`) from `@ui-sdk/react/tabs`; the panel holds the stage blurb | built: `app/src/kit/stage-picker/` | `#/stage-picker` |
| Triangle budget slider | `budget-slider` (Pro: rebuilt, no source copied) | `Slider` (`SliderControl`, `SliderTrack`, `SliderThumb`); `step` 50, `largeStep` 500, `format` gives the aria-valuetext | built: `app/src/kit/budget-slider/` | `#/budget-slider` |
| Judge: reference vs render | `image-compare` (MIT, adapted, notice in NOTICE) | `Slider` (0 to 100, fine `step` 0.1 for dragging, `largeStep` 5). Two small additions on top, both named under Hand-rolled parts: arrow keys widened to 5 %, and the flick glide | built: `app/src/kit/image-compare/` | `#/image-compare` |
| Bake map toggles | `filter-chips` (Pro: rebuilt, no source copied) | `ToggleGroup multiple` with `Toggle`, from `@ui-sdk/react/toggle` | built: `app/src/kit/map-chips/` | `#/map-chips` |
| Generating state | `pixel-loader` (Pro: rebuilt, no source copied) | the pixel grid is display-only (listed below); the percentage and bar are `Progress` (`ProgressValue`, `ProgressTrack`, `ProgressIndicator`) | built: `app/src/kit/pixel-loader/` | `#/pixel-loader` |
| Generating state, alternative | `image-gen` | to choose (it has open-a-picture and upscale actions, so it is not display-only) | planned | not built |
| Floating viewport tools | `toolbar` (canvas toolbar; Pro: rebuilt, no source copied) | `Toolbar` with a `Toggle` per tool and `ToolbarSeparator`; the lights flyout is `Menu` (`ToolbarButton render={<MenuTrigger />}`, `MenuContent side="top"`, `MenuRadioGroup` / `MenuRadioItem closeOnSelect`) | built: `app/src/kit/viewport-toolbar/` | `#/viewport-toolbar` |
| Cage distance | `drip-slider` | `Slider` | planned | not built |
| Light sweep | `scrubber` (Pro: reference only) | `Slider` | built as the light slider in the view controls | `#/view-controls` |
| Set rail | `collapsing-sidebar` (Pro: rebuilt, no source copied; its fold-to-icons not built) | a UI SDK `Button` per asset row with `aria-current`; the rail is a `nav` | built: `app/src/kit/set-rail/` | `#/set-rail` |
| Task progress | `progress-tracker` | to choose; `Checkbox` with `Progress` likely | planned | not built |
| Run log (a make-asset run, a row per flow step) | `agent-run`, with the count and bar idea of `progress-tracker` (both Pro: rebuilt, no source copied) | `Collapsible` (`CollapsibleTrigger`, `CollapsiblePanel`) per step; the bar is `Progress` | built: `app/src/kit/run-log/` | `#/run-log` |
| PSX viewport (three.js) | none: searched "3D model viewer viewport canvas" (flow-canvas, pillars, toolbar, image-gen; none draws a mesh) | none for the canvas (pointer = orbit or light drag, `role="img"`); its controls are the viewport toolbar | built: `app/src/kit/psx-viewport/` | `#/psx-viewport` |
| Twin view (Light Table, two versions under one camera) | none: searched "two 3D views side by side synced camera compare" (image-compare, resizable-panels, pillars, orbit-cards; none draws 3D) | none for the canvas (one three.js renderer drawing both tiles with scissor, `role="img"` per tile); keyboard control is the view controls; a heading's action (Go back) is the kit `Button` (searched "version history restore / revert button with undo": nothing close) | built: `app/src/kit/twin-view/` | `#/twin-view` |
| View controls (light, turn, Colour / Grey, Skin / Half / Inside, Shaded) | `scrubber` (tick ruler) and `drip-slider` (value readout), both Bencho Pro: read as reference, written from design-ui.md. Searched "slider with degrees value scrub" | `Slider` per degree slider (`step` 1, `largeStep` 15, `format` "N degrees"); `SegmentedControl` for Colour / Grey; `Menu` + `MenuCheckboxItem` for Shaded | built: `app/src/kit/view-controls/` | `#/view-controls` |
| Skin / Half / Inside (in the view controls and under a presentation, D77) | none new: searched "segmented control with sliding indicator", "three-way segmented switch to change what a view shows" (`jelly-tabs`, Bencho Pro, a swelling pill) and "x-ray or cutaway toggle, reveal layers under a surface" (nothing close); it is Colour / Grey's own look | `SegmentedControl`, named "Under the skin"; only there while a model on view has inside parts | built: `app/src/kit/inside-view/` (`inside.ts` what of a file shows, `cut.ts` the half) | `#/view-controls`, `#/twin-view`, `#/presentation` |
| Versions column (with a picture per version) | none close: searched "version history list timeline rows" (reply-versions is a pager, timeline is a Gantt, liq-arrange and roster are other lists) and "version history list with thumbnail previews per row" (the same ones, and image-gen) | `Listbox activation="manual"` (Up and Down move, Enter / Space or Left makes a row the Before, Right the Now). The Before / Now switch on each row is the pointer's way to the same two (searched "two-way switch in each list row, pick left or right side to compare": nothing close) | built: `app/src/kit/versions-column/` | `#/versions-column` |
| What changed (the line under the two views, D30) | none close: searched "one line summary of what changed between two versions with a button that opens the full list" (reply-versions, pay-button, access-request) | `Popover` with the kit soft scroll (`More.tsx`) | built: `app/src/kit/change-line/` (`change.ts` writes the words) | `#/change-line` |
| Checks (under the now tile, D30) | (the what-changed line's quiet word and list) | `Popover` | built: `app/src/kit/checks/` | `#/change-line` |
| Message line (under the top bar, D30) | none close: searched "full width notice bar under a header with an action link and a close button" (format-bar, tab-bar) | UI SDK `Button` for the link, kit `Button` for Show me and the close button | built: `app/src/kit/message-line/` | `#/message-line` |
| Presentation (models an agent shows, before and now, D58) | none: searched "before and after grid of 3D models compared side by side, rows and two columns" (nothing draws 3D), "play pause button media control" (`simple-player`, Bencho Pro: read as a reference, not copied), "playback speed normal or slow segmented switch", "back button to previous screen" (nothing close) | UI SDK `SegmentedControl` (speed; Skin / Half / Inside), `Select` (clip), `ScrollArea` through Soft scroll; kit `Button` | built: `app/src/kit/presentation/` | `#/presentation` |
| Presentation: timeline (D79) | `scrubber` (a card names the moment under the pointer, hold and drag) and `simple-player`, both Bencho Pro: read as a reference, no source copied. Searched "timeline scrubber with chart curve and marker ticks" (`dither-chart`, `market-chart`: charts to read, not to scrub) | `Slider` (a step is a measured moment, `largeStep` a tenth, `format` says seconds); `Button` for peaks and marks, off the tab order: the list has the same | built: `app/src/kit/presentation/Timeline.tsx` | `#/presentation` |
| Presentation: heat, marks, layers, flip, brush (D79) | none close: searched "filter chips or toggle chips multi select" (`filter-chips`, the map chips' source: too much for a menu's worth) and "split toggle button with dropdown menu for the kind" (`fold-dropdown`, `theme-switch`) | `Toggle`; `Menu` with a `MenuRadioGroup` for the kinds and `MenuCheckboxItem` for the layers, better or worse and the worst in the clip; the colours' key is display-only | built: `app/src/kit/presentation/LookControls.tsx` | `#/presentation` |
| Presentation: conversation (D79) | `thread`, Bencho Pro: read as a reference for the field with its send button, no source copied. Searched "comment thread with replies and reply field", "annotation pins on an image with comments, step through them" and "brush size slider, stepper pagination previous next" (nothing close) | `Textarea` with `autoResize`, `Button` (`aria-expanded` on a mark), `Slider` for the brush's size, soft scroll | built: `app/src/kit/presentation/Column.tsx`, `Words.tsx` | `#/presentation` |
| Presentation: what the agent asks (D79) | none close: searched "poll with one click answer options" (`market-chart`, `cited-answer`) | `Toggle` per answer, `Popover` for the words | built: `app/src/kit/presentation/AskBox.tsx` | `#/presentation` |
| Past presentations (D79) | none close: searched "list of past sessions or recent documents rows with title and time" (`timeline`, `scrubber`) | `Button` per row, soft scroll | built: `app/src/kit/presentation/PastList.tsx` | `#/presentation` |
| Decision bar | `ai-chat-input`, `feedback-bar` read (searched "bottom bar text input note with primary action button"); chat and feedback widgets, Bencho Pro: not used | `Input` for the note; kit `Button` (UI SDK `Button`) for Pin, Make, Accept, Undo (searched "undo button after confirm action": `confirm`, Bencho Pro, an undo on a timer: not used) | built: `app/src/kit/decision-bar/` | `#/decision-bar` |
| Game files (the line under the decision bar, D30) | none close: searched "row of open folder buttons with a small note after press" (`notify-widget`, `status-picker`, `goo-record`) | kit `Button` per engine and for All files; `Popover` with no trigger for the note, opened once Finder did; it ignores the window losing focus, because Finder has just taken it | built: `app/src/kit/game-files/` | `#/decision-bar` |
| Start screen (the Make field in the middle while nothing is open, D30) | `ai-chat-input`, `upload-dropzone` read (searched "large prompt box in the middle of an empty screen with attach file and send button", "empty state first run screen, one big input and a primary button, drop a file anywhere"); Bencho Pro, gestures of their own: not used | `Textarea`, the texture size picker, kit `Button` for Choose and Make (the screen's one yellow button), UI SDK `Button` for the links | built: `app/src/kit/start-make/` (`field.ts` is the Make field's state, shared with the top bar) | `#/start-make` |
| File chip (a file waiting in the Make field) | (a piece of the top bar and the start screen) | UI SDK `Button` for its x | built: `app/src/kit/file-chip/` | `#/top-bar`, `#/start-make` |
| Details (the tool's full words under a plain sentence) | none close: searched "error message with a details toggle that opens the full technical text" (text animations, `form-error`) | `Collapsible` | built: `app/src/kit/details/` (the agreements screen; a version's details open as a list, under What went wrong) | `#/agreements` |
| Top bar | `upload-dropzone`, `file-wheel` (drop a file) and `ai-chat-input` read (searched "drop file or type prompt field", "top bar app header breadcrumb notifications count menu"); all Bencho Pro gestures of their own: not used | `Input`; `Menu` for Needs you; `Button`, also for the paperclip. Not `FileInput`: a browser File has no path, and the app window takes every drop before the page (`app/src/api/files.ts`) | built: `app/src/kit/top-bar/` | `#/top-bar` |
| Texture size picker (top bar, decision bar; D28) | none close: searched "small dropdown to pick one option from a short list, shows current value" (avatar-picker, option-wheel, picker-wheel, picker: a drum, a swelling picker and an assignee pill) | `Select` (opens on the size it holds; arrows, typing a number, Escape), in the view controls' dropdown look | built: `app/src/kit/size-picker/` | `#/size-picker` |
| Step line, with the one bar for the whole make (D30) | `thinking`, `progress-tracker` read; lists or checkboxes, which design-ui.md rules out, and Bencho Pro. Searched again for the bar "single progress bar with step labels" (`step-player`, `progress`: by their descriptions a player and a scrubber) | the line is display-only (listed below); the bar is `Progress`; Stop is the kit `Button` | built: `app/src/kit/step-line/` | `#/step-line` |
| AI editing row (the versions column's session row, D36) | none close: searched "live activity row: an agent working now with its last action, a picture and a stop button" (`agent-run` is a log of tool calls; `stopwatch`, `goo-record`, `permission-ask` are other gestures) | a `group` before the column's `Listbox` (an option may not hold a button), kit `Button` for Stop; the picture is display-only | built: `app/src/kit/versions-column/` (`EditRow`) | `#/versions-column` |
| What went wrong (a version that did not finish, D30) | none close: searched "error state with try again button and details" (`form-error`, `permission-ask`, `loading-state`) | kit `Button`; Details is the what-changed line's `More` (`Popover`) | built: `app/src/kit/trouble/` | `#/trouble` |
| Makes in line ("2 waiting", D30) | none close: searched "queue list popover with running item and waiting items to remove" (`toast-stack`, `todo-tower`, `day-agenda`) | `Popover` (not `Menu`: its rows hold buttons), kit `Button` | built: `app/src/kit/make-line/` | `#/make-line` |
| Set menu (top bar, D30) | none close: searched "workspace switcher menu in a header" (`liq-create`, `paste-menu`, `radial`) | `Menu` with a `MenuRadioGroup` for the sets | built: `app/src/kit/set-menu/` | `#/top-bar` |
| Pieces (set screen, D30) | none close: searched "grid of thumbnail cards with a name and status, click to open" (`load-cards`, `image-gen`, `file-wheel`) | a UI SDK `Button` per card in a list, the kit soft scroll; the pictures are the versions list's (`version-thumbs`) | built: `app/src/kit/pieces/` | `#/lineup` |
| Real height (asset screen, D31) | none close: searched "edit a value in place: click text, type a number with units, save on enter" (`ease-editor`, `ai-chat-input`, `slot-text`) | `Button` that becomes an `Input` in the same place; the kit `Button` and the what-changed line's `Popover` for Try again and Details | built: `app/src/kit/height/` | `#/height` |
| Lineup (set screen) | none: searched "gallery lineup of items on a floor with labels" (card-fan, photo-flow, orbit-cards, nearby; none stands models on a floor) | the twin view's stage for the 3D; `Tabs` (Pieces / Lineup / Sheets), `Textarea` for the style line, a `Button` per piece | built: `app/src/kit/lineup/` | `#/lineup` |
| All Light Table parts together | (composition only) | as above | lab only | `#/light-table` |
| Generating state with the drawing (the now tile while a make draws or builds its source, D17) | `image-gen` read (searched "image generating preview with progress"; Bencho Pro, its grid, grain and upscale are another product's gestures: not used, only its "the picture is the whole reply" idea) | the kit pixel grid (display-only, no percentage: the step line has the one bar, D30), what the step says with a clock that counts up (text only, not focusable), and the kit `Button` for "Redraw with this note"; the sheet alone for the left tile of a first make; the twin view's tile takes it as `content` instead of a model (then not `role="img"`, no orbit) | built: `app/src/kit/sheet-tile/` | `#/sheet-tile` |
| Draw 4, I'll pick (start screen, top bar; D74) | none close: searched "small checkbox or toggle with a label beside a submit button" | `Checkbox` (a click on its words, Space), named in full also where the words are short | built: `app/src/kit/draw-four/` | `#/draw-four` |
| Drawings to pick from (where the model will be, D74) | none close: searched "choose one of four generated images side by side" (card-fan and avatar-picker are gestures of their own, image-gen a loading effect) | one `Button` per drawing in a list, soft scroll, the kit pixel grid and `Button`, the trouble line | built: `app/src/kit/pick-drawing/` | `#/pick-drawing` |
| Models list (Settings, Models) | none close: searched "settings list of items with status, select one to see details" (roster is a multi-select of people, status-picker a badge ring) and "sidebar navigation list rows keyboard select" (line-sidebar, collapsing-sidebar, magnet-select are motion pieces) | `Listbox activation="manual"` (arrows move, Enter shows the licence), the versions column's row recipe | built: `app/src/kit/model-list/` | `#/model-list` |
| Soft scroll (the edges of the licence text, models list and versions list) | none close: searched "long text scroll area fade at edges" and "scroll area with soft faded edges only where there is more content" (text-fade and text-blur animate text in) | `ScrollArea` (its edge overflow variables size the bands) | built: `app/src/kit/soft-scroll/` | `#/soft-scroll` |
| Licence panel (Settings, Models) | none close: searched "terms of service agreement scroll to read then accept" (slide-confirm, hold-delete are gestures), "download progress bar with cancel button" (progress-tracker is a task list, progress a scrubber), "long text scroll area fade at edges" (text-fade, text-blur animate text in) | the kit soft scroll, `Progress` for the 8px bar, kit `Button` for Download (the screen's one yellow button), Cancel and Try again | built: `app/src/kit/licence-panel/` | `#/licence-panel` |
| Agreements screen (before the app opens, D29) | none close: searched "accept terms agreements screen list of licences one button", "full screen first run welcome gate, list with links, continue button" and "document reader with back button, long text" (permission-ask, pay-button, roster, faq-accordion, text-fade are other jobs) | UI SDK `Button` for the licence links, kit `Button` for Accept all and Back, the kit soft scroll for a text | built: `app/src/kit/agreements/` | `#/agreements` |
| This Mac: the hardware banner, Settings' This Mac, the lines over Download and over Accept all on the agreements screen (D32) | none close: searched "dismissible warning banner with close button" (pay-button, sweep-button, permission-ask are presses) and "system specs list key value facts with status" (check-key, status-picker, roster are other jobs) | UI SDK `Button` for the banner's Settings link, kit `Button` for close; the facts and the lines over Download are display-only (below) | built: `app/src/kit/this-mac/` | `#/this-mac` |
| Settings screen, Models section | (composition only: the two parts above on `#/settings`, and This Mac under the models list, wired to `list_models`, `read_licence`, `install_models`, `cancel_install`, `read_hardware` and `model-event`) | as above | built: `app/src/screens/SettingsScreen.tsx` | the app's `#/settings?need=...`; lab `#/settings-models` against a fake core in page memory (`app/src/lab/fakeModels.ts`) |
| App screens: top bar, Asset (light table), Set (lineup) | (composition only: no new part) | the parts above, wired to the core in `app/src/screens/` | built | the app's own routes (app/README.md) |
| Working state with steps | `thinking-loader` | to choose; `Collapsible` likely (pressing it shows the steps, so it has behaviour) | planned | not built |
| Small loader | `dot-loader` | none (display-only candidate, not listed yet) | planned | not built |
| Drop a picture to start an asset | `file-wheel` | to choose; `FileInput` (`FileInputDropzone`) likely for the drop, plus a menu base for the wheel's slices | planned | not built |

### Parts on the reference screen with no bencho block yet

These appear in the reference screen (see [design-ui.md](design-ui.md)) but no bencho block was matched
for them. Search bencho for each before building, then move it into the table above or into "Hand-rolled
parts".

Searched on 2026-12-13 and built (all hand-rolled, see below):

- Texture size pills of the old Bake screen (128 px / 256 px): `ChoicePills` on `RadioGroup` + `Radio`, `app/src/kit/choice/`, lab
  `#/buttons`.
- Judge light rows: `LightRows` on `RadioGroup` + `Radio`, `app/src/kit/light-rows/`, lab `#/light-rows`. The flow
  measures no light score yet, so a row says "no score" instead of drawing a bar.
- Asset rows in the set rail: UI SDK `Button` with `aria-current` (in the set rail).
- Header buttons, Back / Next and Run: `Button` on UI SDK `Button`, `app/src/kit/button/`, lab `#/buttons`.
- Score and silhouette bars: `Bar` on UI SDK `Meter`; fact rows `Facts` (display-only), `app/src/kit/readouts/`,
  lab `#/readouts`.

## Display-only exceptions

**Rule:** a piece with no behaviour may skip the UI SDK. "No behaviour" means it takes no focus, no keyboard
or pointer input, has no open/close or selection state, and needs no ARIA beyond a static `role` or label
(for example `role="status"` on a loader). A loader or a dither swatch qualifies. Each one is listed here
with why. A piece that is not listed here must have a UI SDK base.

| Part | Why it may skip the UI SDK |
|---|---|
| Pixel grid of the generating state (`PixelGrid` in `app/src/kit/pixel-loader/`) | It only loops an animation: no focus, no input, no state. It carries a static `role="status"` and label. The percentage beside it is a UI SDK `Progress`. |
| Dither swatches on the dither lab page (`app/src/lab/pages/DitherLab.tsx`) | Colour and pattern samples, nothing to press. |
| Fact rows (`Facts` and `Section` in `app/src/kit/readouts/`) | A `dl` of labels and values: no focus, no input, no state. The bars beside them are a UI SDK `Meter`. |
| Step line's steps (`StepLine` in `app/src/kit/step-line/`) | An ordered list with `aria-current="step"` on the running step: not focusable, not clickable (design-ui.md). Its Stop is a UI SDK `Button`. |
| This Mac's facts and the lines over Download (`MacFacts`, `ModelFitLines` in `app/src/kit/this-mac/`) | A `dl` of facts and plain warning lines: no focus, no input, no state. The banner they go with has UI SDK buttons. |
| Soft edges (`Edge` in `app/src/kit/soft-scroll/`) | Four 6px dither bands (solid, 75, 50, 25 %), `aria-hidden`, no input. Their height comes from the UI SDK `ScrollArea`'s edge variables, so an edge shows only where there is more to read. Dither bands instead of a blur or gradient fade, to stay in the Dither look. |

## Hand-rolled parts

**Rule:** a part is hand-rolled only when bencho has nothing close. Each one is listed here with the reason
and the `search_blocks` queries that came up empty, and the commit that adds it says so. A hand-rolled part
still takes its behaviour from the UI SDK and still gets a lab page.

| Part | Reason (and bencho searches tried) | UI SDK base |
|---|---|---|
| Six-stage picker (`app/src/kit/stage-picker/`) | Not because bencho lacks it: `jelly-tabs` fits, but it is Bencho Pro and its source may not be published in this GPL repo (see "Licences of the bencho blocks"). Written from design-ui.md. | `Tabs` |
| Triangle budget slider (`app/src/kit/budget-slider/`) | Same: `budget-slider` is Bencho Pro. Written from design-ui.md. | `Slider` |
| Bake map chips (`app/src/kit/map-chips/`) | Same: `filter-chips` is Bencho Pro. Written from design-ui.md; the plus-to-tick strokes are our own geometry. | `ToggleGroup` + `Toggle` |
| Generating state (`app/src/kit/pixel-loader/`) | Same: `pixel-loader` is Bencho Pro. Written from design-ui.md. | `Progress` (grid display-only) |
| Viewport tools (`app/src/kit/viewport-toolbar/`) | Same: `toolbar` is Bencho Pro. Written from design-ui.md. | `Toolbar` + `Toggle` + `Menu` |
| Set rail (`app/src/kit/set-rail/`) | `collapsing-sidebar` is the match but Bencho Pro: written from design-ui.md, its row rhythm read as a reference. | `Button` (`aria-current`) |
| Run log (`app/src/kit/run-log/`) | `agent-run` and `progress-tracker` are the matches but Bencho Pro: written here, ideas only. | `Collapsible`, `Progress` |
| Buttons (`app/src/kit/button/`) | Bencho has no plain action button ("button press primary action": glyph-button, sweep-button, pay-button, escape are effects). | `Button` |
| Texture size picker (`app/src/kit/size-picker/`) | Nothing close (search above). Not `ChoicePills`: its checked pill is yellow, and the only yellow button on a screen is Accept; four pills are also too wide for either bar. | `Select` |
| Texture size pills (`app/src/kit/choice/`) | Bencho's pick-one blocks are a tab bar, a swelling picker, a dropdown and a drum ("segmented radio choice toggle", "pick one option from a short list of rows radio"). | `RadioGroup`, `Radio` |
| Judge light rows (`app/src/kit/light-rows/`) | Same searches; nothing is a row list with a value. | `RadioGroup`, `Radio` |
| Readouts (`app/src/kit/readouts/`) | "key value stats readout rows meter score bar": context-meter, gauge, race-bars, stacked-bars are charts. | `Meter` (facts display-only) |
| PSX viewport (`app/src/kit/psx-viewport/`) | Nothing in bencho draws a 3D mesh. three.js (MIT, NOTICE). | none (canvas; toolbar drives it) |
| Twin view (`app/src/kit/twin-view/`) | Nothing in bencho draws 3D. One three.js renderer, one camera (`camera.ts`), scissor per tile (`stage.ts`); model prep shared with the PSX viewport (`psx-viewport/prepare.ts`). | none (canvas); the view controls drive it |
| View controls (`app/src/kit/view-controls/`) | `scrubber` and `drip-slider` fit but are Bencho Pro: the tick ruler is our own geometry. | `Slider`, `SegmentedControl`, `Menu` |
| Versions column (`app/src/kit/versions-column/`) | Nothing close (searches above). The `Listbox` scrolls only itself, so `soft-scroll/keep.ts` keeps the focused row in sight. | `Listbox`, `Collapsible` |
| AI editing row (`app/src/kit/versions-column/`, `EditRow`) | Nothing close (search above). It reuses the version row's grid and the current row's dithered stripe. | `Button` |
| Version pictures (`app/src/kit/version-thumbs/`) | Nothing in bencho draws 3D. One offscreen three.js renderer, shared by every screen. | none (pictures) |
| What changed (`app/src/kit/change-line/`), checks (`app/src/kit/checks/`) | Nothing close (searches above). | `Popover`, soft scroll |
| Message line (`app/src/kit/message-line/`) | Nothing close (search above). | `Button` |
| Presentation (`app/src/kit/presentation/`) | Nothing in bencho draws 3D. The twin view's `PsxStage` with one camera shared by proportion (`sharedOn` in `camera.ts`); the clock, clips and row height are `play.ts`, the skinned clips three.js's `AnimationMixer` in `pose.ts`. | `Button`, `SegmentedControl`, `Select`, `ScrollArea` |
| Presentation's timeline, controls, conversation, asks and list (`app/src/kit/presentation/`) | The matches are Bencho Pro and of another kind (searches above). The hand and the numbers on the models are moved by hand after each frame, not through React. A whole window of it, one variant at a time: `#/presentation-window/<variant>`. | `Slider`, `Toggle`, `Menu`, `Popover`, `Textarea`, `Button` |
| Decision bar (`app/src/kit/decision-bar/`) | Nothing close; the input blocks are chat widgets. | `Input`, `Button` |
| Top bar (`app/src/kit/top-bar/`) | The drop blocks are Bencho Pro and big gestures; design-ui.md asks for a plain field. | `Input`, `Menu`, `Button` |
| Step line (`app/src/kit/step-line/`) | design-ui.md asks for a plain line, not the list or checkboxes of the bencho matches. | `Progress`, `Button` (line display-only) |
| What went wrong (`app/src/kit/trouble/`) | Nothing close (search above). | `Button`, `Popover` |
| Makes in line (`app/src/kit/make-line/`) | Nothing close (search above). | `Popover`, `Button` |
| Game files (`app/src/kit/game-files/`), set menu (`app/src/kit/set-menu/`), pieces (`app/src/kit/pieces/`) | Nothing close (searches above). | `Button`, `Popover`, `Menu` |
| Real height (`app/src/kit/height/`) | Nothing close (search above). | `Button`, `Input`, `Popover` |
| Lineup (`app/src/kit/lineup/`) | Nothing in bencho stands models on a floor. | `Tabs`, `Textarea`, `Button` |
| Generating with the drawing (`app/src/kit/sheet-tile/`) | `image-gen` is the match but Bencho Pro and a different gesture; the tile is the kit pixel grid plus the sheet. | `Button` |
| Draw 4, I'll pick (`app/src/kit/draw-four/`) | Nothing close (search above). A 14px box filled with ink, never yellow: the only yellow button is Make or Accept. | `Checkbox` |
| Drawings to pick from (`app/src/kit/pick-drawing/`) | Nothing close (search above). The twin view's deep tile with the Pieces card's edge. | `Button`, soft scroll |
| Models list (`app/src/kit/model-list/`) | Nothing close (searches above). It scrolls its own list so the shown model's row stays in sight (a `ResizeObserver`; `scrollIntoView` would move the page too). | `Listbox` |
| Soft scroll (`app/src/kit/soft-scroll/`) | Nothing close (searches above). | `ScrollArea` |
| Licence panel (`app/src/kit/licence-panel/`) | Nothing close (searches above). | soft scroll, `Progress`, `Button` |
| This Mac (`app/src/kit/this-mac/`) | Nothing close (searches above). The banner is the message line's look with a dithered warn mark. | `Button` (facts display-only) |
| Agreements (`app/src/kit/agreements/`) | Nothing close (searches above). | `Button`, soft scroll, `Collapsible` (Details) |
| Start screen (`app/src/kit/start-make/`), file chip (`app/src/kit/file-chip/`) | The matches are Bencho Pro chat and upload gestures; the mock-up asks for a plain box. | `Textarea`, `Button` |
| Details (`app/src/kit/details/`) | Nothing close (search above). | `Collapsible` |

These five follow design-ui.md, whose motion numbers (the jelly keyframes, the swell formula, the curves and
timings) were themselves taken from the bencho blocks on the reference screen. No bencho Pro file or code is
copied: the components, CSS and path data are written here. Values not in design-ui.md (sizes, a few short
durations) are our own picks.

Small pieces of behaviour that the UI SDK does not provide, added on top of a UI SDK base:

- **Image compare, arrow keys 5 %.** The `Slider` steps by its drag `step` (0.1 so dragging is smooth). In
  `onValueChange`, a `step-key` change of one fine step is widened to ±5 % (`keyValue` in `compare.ts`). Home,
  End, PageUp and PageDown pass through unchanged.
- **Image compare, flick glide.** The bencho block's own: the part watches the pointer's speed over the `Slider`'s control and, on
  pointer up, sets the value to 0 or 100 when the last speed was over 0.0025 of the width per ms and the last move
  under 90 ms ago (`flickTarget`). The glide itself is a CSS transition, off while `data-dragging`.
- **Viewport toolbar, one tool always on.** Each tool is a `Toggle`; pressing the active one again is refused with
  `details.cancel()`.

### Light Table parts: notes (2026-12-13)

- **Shared 3D.** The twin view, the lineup and the presentation draw with one `PsxStage` (`app/src/kit/twin-view/stage.ts`): one
  WebGLRenderer, one camera, one key light, drawn only when something changes (no frame loop, but for a presentation that plays). The PSX viewport, twin
  view and lineup share the model prep (`psx-viewport/prepare.ts`: nearest, no mipmaps, bare geometry as grey clay, metal reflecting the studio of
  `psx-viewport/studio.ts`, D65).
- **Frame rate.** Measured only in headless Chrome (SwiftShader): one draw of both hen-size tiles took about 0.3 to
  0.4 ms of script time. A real GPU frame rate on the Mac is **untested**.
- **The Before / Now switch is not two buttons.** An option of a listbox may not hold buttons, and two more tab stops per row
  would make a long list slow. So the row itself takes Left and Right, its name ends in "Before" or "Now", and the switch
  drawn on it is for the pointer (`aria-hidden`).
- **One yellow button.** Colour / Grey, the Accepted tag and the Wire / Normals ticks use the ink selected style; only
  Accept is accent. `bun test` and `bun run a11y` (`#/light-table`) check it.
- **Lineup floor.** The pieces stand on one solid disc (a 3D grid seen low and wide aliased into stripes). The twin
  view keeps a faint 3D grid under the models. The lineup's camera is orthographic (D31), the twin view's is not; zoom and
  pan count the same for both (`seenHeight` in `twin-view/camera.ts`). Where the pieces stand is `twin-view/row.ts`.
- **Under the skin (D77).** `prepareModel` finds a file's inside parts by what the core says of each mesh it adds (`region`), hides them and leaves out the pieces of a cut limb;
  triangles and texture size are the skin's. `Prepared.inside.show` changes what is visible; the first Half cuts the skin.
- **A model let go of (D77).** The twin view frees a replaced model (`freeModel`) once its tile draws another: three.js keeps every buffer it was not told to drop.
- **Camera kept.** The twin view frames once both models are in, and again only when asked (`frameKey`). Picking
  another before, or a make step swapping the now model, keeps the angle and zoom; only the zoom limits follow.
- **Typing (D19).** The decision bar reports typing while focus is anywhere in the bar and the note holds words, and
  reports not typing when it goes away. The core takes it through `set_typing`.
- **Make field.** A dropped or picked file waits in the field as a chip until Make is pressed. In the browser a
  `File` has no path; the screen that places the top bar has to turn it into one (in the Tauri window, from the
  webview's drag-drop event or the dialog plugin) before calling `start_make_from_file`.

## Licences of the bencho blocks

Checked on 2026-12-13 at https://bencho.dev/licence. Free blocks are MIT. Pro blocks may be used in anything you
make, an open source project included "as long as the block is part of the thing it builds", but not published
"on their own, or as part of a UI kit, component library, template". This repo is public, GPL-3.0-or-later, and
this folder is literally a UI kit, so Pro source is not committed here.

| Block | Licence | What this repo does |
|---|---|---|
| `image-compare` | MIT | adapted, notice kept in NOTICE |
| `jelly-tabs`, `budget-slider`, `filter-chips`, `pixel-loader`, `toolbar`, `scrubber`, `drip-slider`, `upload-dropzone`, `thinking` | Bencho Pro | read as a reference; the part is written from design-ui.md, no code copied (listed under Hand-rolled parts) |

The harder point is CLAUDE.md section 3: a licence that forbids redistribution is not GPL-compatible, whatever
"UI kit" means in Bencho's terms. So D9 ("look from the bencho source") and D2 (GPL-3.0-or-later) conflict for
every Pro block. It is listed under "Open" in [decisions.md](decisions.md) for Stephen.

## Lab

The lab lives in the app's web front end in `app/` (the Tauri 2 shell, D15, hosts the same front end). The app opens
on its screens (`#/asset?...`, `#/set?...`); lab pages are at `#/<part>`. See [app/README.md](../app/README.md) to run it. Each page shows its part at rest and forced into hover, focus and
pressed (the `data-force` attribute, so still screenshots can show them), disabled, and its own states.

**Large-plane texture (open point in design-ui.md).** The dither lab page shows both candidates at their real
sizes. Lean: **B, `#ffffff0c` at 50 % on a 4px tile**: the 2px version all but disappears on a 1x screen. The
line in design-ui.md is left unchanged until Stephen picks.

**Disabled look.** The reference does not show one. The kit uses ink-2 at reduced strength, a raised fill with a
strong hairline for a selected-but-disabled item, and `cursor: not-allowed`. Open for a design pass.

### Agreements, Settings and generating state: notes (2026-12-13, reworked 2026-12-16 for D29; docs/generator.md 9)

- **Where.** Settings is a screen at `#/settings` (the top bar's Settings button), one section, Models: the models list
  left (240px, like the versions column), the licence panel right. `#/settings?need=a,b` comes from a refused
  make's "Open Settings"; the first model still waiting is
  pinned as `&model=` so the panel does not jump when it becomes ready.
- **The accept is the user's click**, one for every licence the agreements screen lists, sent back with the hashes it was
  listed with. `LicenceGate` (`app/src/screens/`) keeps the app unmounted until nothing is due; later it only covers the
  app (hidden and `inert`), so typed words survive.
- **Outside links** go through `OutsideLink`: the app window opens no second window (Tauri denies it by default), so there
  the core opens the registry's page in the person's browser.
- **A refusal** stands on the message line under the top bar and wraps, so every missing model is named at 1200 px too.
- **Sizes** are decimal, as Finder counts: DINOv3's 606,773,440 bytes read "607 MB" (generator.md writes "579 MB",
  a binary count).
- **"Found on this Mac".** `ModelView` has no adopted flag, so the list says "Ready · found on this Mac" when
  `found_at` lies outside `models_dir` (or, with the setting empty, is not shaped `.../models/<folder>`). Before a
  model is ready the core fills `found_at` when every one of its files is already on this Mac at the right size (sizes
  only, nothing read before the accept); the button then says "Check the files on this Mac", else "Download (58.6 GB)".
- **One yellow button.** Settings has one (Download, Check or Resume); none while installing; failed
  shows a plain Try again. `bun test` and `bun run a11y` (`#/settings-models`) check it.
- **Generating.** While the now version's step is `concept` or `generate`, the now tile shows the pixel loader
  (words and percentage from `RunEvent` `detail`), then the sheet (`<version>/concept/sheet.png`, read when a detail
  names it, at most every two seconds, and once when the screen opens mid-make) with the loader under it. The sheet
  stays until the cut exists. "Redraw with this note" is plain and off until the decision bar's note has words; it
  stops the make, waits until none runs, then makes the next version from that note (no core command does both).
  Stop stays on the step line only.
- **Sheets tab** reads each piece's newest `takes/<n>/concept/sheet.png` and `concept.json` and says its flaws in
  words.

### Settings and the new screens read as a first user: notes (2026-12-13)

- **Plain names.** `kit/models/models.ts` gives every model in the registry a plain name, a purpose and a short summary
  of its licence. The registry's own `for` text is written for builders and is not shown. The summary sits above the
  full text in Settings; `limits` marks a licence the agreements screen names as limiting use. A model added to `stages/models.json` needs a line there
  (a test fails without it).
- **Before, during, after.** The list says per model whether it would download or is already on this Mac; the bar says
  what the button does; models are fetched one at a time, so
  one that waits says which it is in line after.
- **The licence text is never changed.** Hard-wrapped texts (MIT, Apache) keep their line breaks in mono; long lines wrap
  in the body font; the Markdown marks in Meta's text become bold and headings. A test compares the words with the file.
- **Top bar under pressure.** A long asset name and "Making ..." shrink; the New asset field keeps room for its whole hint, but for a narrow window while something is made. On Settings the gear becomes Close
  Settings and goes back to where it was opened from.
- **Version pictures.** `useThumbs` makes them one at a time when the page is idle and no drag, wheel or key came for
  150 ms, rows on screen first. `draw.ts` keeps one renderer for the whole app and frees each model after its picture.
  Pictures stay in memory only (the newest 300, by model file and camera, plus all those of the open list, so a longer
  list still makes each once): a picture takes tens of milliseconds, so a cache on disk is not worth its upkeep. A
  changed model file gets a new picture. The core names each version's model and its outermost points
  (`glb::outline`), so one framing for all is known before any model is loaded.
- **Lab models are code.** The twin view, lineup, versions column and light table pages draw meshes built in
  `app/src/lab/sampleMeshes.ts`; `a11y.ts` fails if a lab page it opens asks the dev bridge for anything, or if the
  samples do not draw.
