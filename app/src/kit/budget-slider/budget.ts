// Triangle budget slider logic (docs/design-ui.md, "Triangle budget slider").

export type Tone = "within" | "over" | "well-over";

/** Tone for a value against its target. `slack` is how far over still counts as "a little over". */
export function tone(value: number, target: number, slack = 300): Tone {
  if (value <= target) return "within";
  if (value <= target + slack) return "over";
  return "well-over";
}

const fmt = new Intl.NumberFormat("en-US");
export const count = (n: number) => fmt.format(n);

/** The line under the slider, which is also its aria-valuetext. */
export function statusText(value: number, target: number, slack = 300): string {
  const t = tone(value, target, slack);
  if (t === "within") return `Within budget · ${count(target - value)} under`;
  if (t === "over") return `A little over · +${count(value - target)}`;
  return `Well over · +${count(value - target)}`;
}

/**
 * Bar height in px for bar `i` of `bars`, when the value sits at fraction `p` (0..1) of the range.
 * `12 + 26 * s * exp(-d^2)`, d = distance from the value in bars / 1.9; s = 1 held, .55 at rest.
 */
export function barHeight(i: number, bars: number, p: number, held: boolean): number {
  const at = p * (bars - 1);
  const d = (i - at) / 1.9;
  const s = held ? 1 : 0.55;
  return 12 + 26 * s * Math.exp(-d * d);
}

/** Where the value pill sits, as a fraction of the width: follows the value, kept within 14 % to 86 %. */
export function pillAt(p: number): number {
  return Math.min(0.86, Math.max(0.14, p));
}

/** How a bar is drawn: the bar at the value is solid, bars below it dithered tone, bars above it off. */
export function barKind(i: number, bars: number, p: number): "at" | "on" | "off" {
  const at = Math.round(p * (bars - 1));
  if (i === at) return "at";
  return i < at ? "on" : "off";
}
