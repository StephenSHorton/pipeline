# Pipeline app: UI kit and lab

The parts library for Pipeline's app in the "Dither" look (see [../docs/design-ui.md](../docs/design-ui.md) and
[../docs/kit.md](../docs/kit.md)), with one lab page per part. It is a plain bun + Vite + React app, so any desktop
shell can host it once the shell is chosen (roadmap M13, not decided).

## Run the lab

```sh
cd app
bun install
bun run dev -- --port 5287      # pick a free port; then open http://localhost:5287/#/dither
```

Pages: `#/dither`, `#/stage-picker`, `#/budget-slider`, `#/image-compare`, `#/map-chips`, `#/pixel-loader`,
`#/viewport-toolbar`.

## Checks

```sh
bun run typecheck                          # TypeScript
bun test src                               # logic: tones, swell, flick, chip preview, toolbar side effects
bun run a11y http://localhost:5287         # keyboard pass in headless Chrome (dev server must be up)
bun run shots http://localhost:5287        # still screenshots of every page into app/shots/ (git-ignored)
```

## Layout

- `src/kit/`: the parts. Each folder has the component, its CSS, and a plain `.ts` file with the logic the tests
  cover. `tokens.css` holds the Dither tokens; `dither.ts` the dither recipes.
- `src/lab/`: the lab shell and one page per part.
- `scripts/`: the keyboard pass and the screenshot script.
