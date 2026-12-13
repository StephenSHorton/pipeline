// Generating state. Look and timing: bencho `pixel-loader` (square mode), rebuilt from docs/design-ui.md
// (the bencho source is Bencho Pro and is not copied here; its pixel idea credits loading.dev, MIT).
// The pixel grid is display-only (see docs/kit.md). The percentage and bar are a UI SDK Progress.
import { Progress, ProgressIndicator, ProgressTrack, ProgressValue } from "@ui-sdk/react/progress";
import type { CSSProperties } from "react";
import { cells } from "./loader";
import "./pixel-loader.css";

const GRID = cells(6);

/** The animated 6 x 6 grid alone: display-only, no behaviour. */
export function PixelGrid({ label = "Generating source mesh", paused }: { label?: string; paused?: boolean }) {
  return (
    <div className="pxl" role="status" aria-label={label} data-paused={paused || undefined}>
      {GRID.map(({ col, row, delay }) => (
        <span key={`${col}.${row}`} className="pxl-cell" style={{ "--d": `${delay}s`, "--k": delay } as CSSProperties}>
          <i />
          <i />
          <i />
          <i />
        </span>
      ))}
    </div>
  );
}

type Props = {
  /** 0..100, or null while the percentage is not known yet. */
  value: number | null;
  doing?: string;
  label?: string;
  paused?: boolean;
};

/** The full generating state: pixel grid, percentage, what is happening, and a dithered bar. */
export function PixelLoader({ value, doing = "Building the source mesh", label = "Generating source mesh", paused }: Props) {
  return (
    <div className="pxl-state">
      <PixelGrid label={label} paused={paused} />
      <Progress className="pxl-progress" value={value} aria-label={label} format={(n: number) => `${Math.round(n)}%`}>
        <div className="pxl-read">
          {value == null ? <span className="pxl-pct mono">…</span> : <ProgressValue className="pxl-pct mono" />}
          <span className="pxl-doing">{doing}</span>
        </div>
        <ProgressTrack className="pxl-track">
          <ProgressIndicator className="pxl-bar" />
        </ProgressTrack>
      </Progress>
    </div>
  );
}
