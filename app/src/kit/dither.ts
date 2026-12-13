// Ordered-dither fills for the "Dither" look (docs/design-ui.md, "Dither, not gradients").
// 2x2 Bayer steps at 25 / 50 / 75 %, written as CSS `background` values.

export type DitherStep = 25 | 50 | 75;

/** A dither fill of colour `c` over ground `bg` at one of the three steps. `px` is the tile size. */
export function dither(c: string, bg: string, step: DitherStep, px = 2): string {
  const size = `0 0/${px}px ${px}px`;
  const at = px / 2;
  if (step === 50) return `repeating-conic-gradient(${c} 0 25%,${bg} 0 50%) ${size}`;
  if (step === 75) return `conic-gradient(from 90deg at ${at}px ${at}px,${c} 75%,${bg} 0) ${size}`;
  return `conic-gradient(from 90deg at ${at}px ${at}px,${bg} 75%,${c} 0) ${size}`;
}

/** Selected = solid fill with a dithered 2px rim. Use with `border: 2px solid transparent`. */
export function selected(c: string): string {
  return `linear-gradient(${c}, ${c}) padding-box, repeating-conic-gradient(${c} 0 25%, transparent 0 50%) 0 0/2px 2px border-box`;
}

/** The Dither tokens, mirrored from tokens.css for code that needs the values (tests, canvas). */
export const tokens = {
  body: "#1b1c1e",
  panel: "#232427",
  raised: "#2c2d31",
  deep: "#161719",
  hairline: "#ffffff12",
  hairlineEm: "#ffffff1c",
  hairlineStrong: "#ffffff24",
  ink: "#e9e7e1",
  ink2: "#a5a39c",
  accent: "#e4f04a",
  onAccent: "#17180f",
  warn: "#f2a541",
  bad: "#ff6b5a",
} as const;
