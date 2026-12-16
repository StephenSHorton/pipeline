/** Labels under the lineup move with the camera; only re-render them when one moved half a pixel or more. */
export function labelsChanged(prev: number[], next: number[]): boolean {
  if (prev.length !== next.length) return true;
  return next.some((x, i) => Math.abs(x - prev[i]!) >= 0.5);
}

/** The room under each piece, in px: from one piece to the next. One piece alone has all of it. */
export function labelSlot(xs: number[]): number {
  const gaps = xs.slice(1).map((x, i) => Math.abs(x - xs[i]!));
  return gaps.length ? Math.min(...gaps) : Number.POSITIVE_INFINITY;
}
