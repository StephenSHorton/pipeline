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

Re-check the names against the version actually installed when the app is set up (npm already listed
0.1.0-beta.25 on 2026-12-12).

| Part | Bencho block | UI SDK base | Status | Lab page |
|---|---|---|---|---|
| Six-stage picker | `jelly-tabs` | `Tabs` (`TabsList`, `TabsTab`, `TabsPanel`), from `@ui-sdk/react/tabs`; the reference uses `tablist` / `tab` with `aria-selected` | planned | not built |
| Triangle budget slider | `budget-slider` | `Slider` (`SliderControl`, `SliderTrack`, `SliderIndicator`, `SliderThumb`, `SliderValue`) | planned | not built |
| Judge: reference vs render | `image-compare` | to choose; `Slider` likely (the reference gives the compare `role="slider"` with 0 to 100 and arrow / Home / End keys). The flick-to-edge glide is the block's own and still needs a home. | planned | not built |
| Bake map toggles | `filter-chips` | `ToggleGroup` with `Toggle` (several pressed at once), from `@ui-sdk/react/toggle` | planned | not built |
| Generating state | `pixel-loader` | none if it shows no value (display-only candidate, not listed yet); `Progress` likely if it carries the percentage | planned | not built |
| Generating state, alternative | `image-gen` | to choose (it has open-a-picture and upscale actions, so it is not display-only) | planned | not built |
| Floating viewport tools | `toolbar` (canvas toolbar) | `Toolbar` (`ToolbarButton`, `ToolbarGroup`, `ToolbarSeparator`) with `Toggle` / `ToggleGroup` for the tools; the lights flyout is `Popover` or `Menu`, likely | planned | not built |
| Cage distance | `drip-slider` | `Slider` | planned | not built |
| Light sweep | `scrubber` | to choose; `Slider` likely | planned | not built |
| Set rail | `collapsing-sidebar` | to choose; `Collapsible` likely for the fold; the asset rows still need a list or selection base | planned | not built |
| Task progress | `progress-tracker` | to choose; `Checkbox` with `Progress` likely | planned | not built |
| Working state with steps | `thinking-loader` | to choose; `Collapsible` likely (pressing it shows the steps, so it has behaviour) | planned | not built |
| Small loader | `dot-loader` | none (display-only candidate, not listed yet) | planned | not built |
| Drop a picture to start an asset | `file-wheel` | to choose; `FileInput` (`FileInputDropzone`) likely for the drop, plus a menu base for the wheel's slices | planned | not built |

### Parts on the reference screen with no bencho block yet

These appear in the reference screen (see [design-ui.md](design-ui.md)) but no bencho block was matched
for them. Search bencho for each before building, then move it into the table above or into "Hand-rolled
parts".

- Texture size picker (128 px / 256 px): a `radiogroup` in the reference. Possible bases are `RadioGroup`
  or `SegmentedControl`, to choose.
- Judge light rows (one picked at a time, each with a score bar). Base to choose.
- Asset rows in the set rail (one current at a time, `aria-current`). Base to choose.
- Header buttons and the stage inspector's Back / Next buttons: `Button`, likely.
- Score and silhouette bars (show a value, no input): `Meter`, likely, or display-only.

## Display-only exceptions

**Rule:** a piece with no behaviour may skip the UI SDK. "No behaviour" means it takes no focus, no keyboard
or pointer input, has no open/close or selection state, and needs no ARIA beyond a static `role` or label
(for example `role="status"` on a loader). A loader or a dither swatch qualifies. Each one is listed here
with why. A piece that is not listed here must have a UI SDK base.

| Part | Why it may skip the UI SDK |
|---|---|
| (none yet) | |

## Hand-rolled parts

**Rule:** a part is hand-rolled only when bencho has nothing close. Each one is listed here with the reason
and the `search_blocks` queries that came up empty, and the commit that adds it says so. A hand-rolled part
still takes its behaviour from the UI SDK and still gets a lab page.

| Part | Reason (and bencho searches tried) | UI SDK base |
|---|---|---|
| (none yet) | | |
