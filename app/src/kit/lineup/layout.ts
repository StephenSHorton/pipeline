/** Labels under the lineup move with the camera; only re-render them when one moved half a pixel or more. */
export function labelsChanged(prev: number[], next: number[]): boolean {
  if (prev.length !== next.length) return true;
  return next.some((x, i) => Math.abs(x - prev[i]!) >= 0.5);
}
