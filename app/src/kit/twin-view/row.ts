// Where the pieces of the lineup stand, all at one scale (docs/design-ui.md, "Set screen"; D31). No three.js here, so bun
// tests cover it. The camera is square to the row and has no perspective, so a metre is as many pixels everywhere.
import type { Vec3 } from "./camera";

/** How far a turned piece reaches from its spot as the camera sees it, in its own units: to the sides, above and below. */
export type Outline = { left: number; right: number; up: number; down: number };

/** Seen from `el` degrees above, what stands nearer is lower in the picture. */
export function turnedOutline(points: Vec3[], el: number): Outline {
  const [c, s] = [Math.cos((el * Math.PI) / 180), Math.sin((el * Math.PI) / 180)];
  const o: Outline = { left: 0, right: 0, up: 0, down: 0 };
  points.forEach(([x, y, z], i) => {
    const v = y * c - z * s;
    o.left = i ? Math.min(o.left, x) : x;
    o.right = i ? Math.max(o.right, x) : x;
    o.up = Math.max(o.up, v);
    o.down = Math.max(o.down, -v);
  });
  return o;
}

/** Clear floor between two pieces, in px. */
const GAP = 36;
/** The least room a piece gets, in px, however small it is: its name stands in it. */
export const ROOM = 124;

/**
 * One scale for all that shows every piece, as big as fits a view of `w` by `h` px, and the middle of each piece's room in
 * metres from the middle of the row. A hen gets more floor than it needs, so its name does not run into the horse's.
 */
export function layRow(sizes: { width: number; up: number; down: number }[], w: number, h: number): { perMetre: number; xs: number[]; middle: number } {
  const [up, down] = [Math.max(...sizes.map((s) => s.up)), Math.max(...sizes.map((s) => s.down))];
  const full = w * 0.97;
  const least = Math.min(ROOM, full / sizes.length / 1.05);
  const gap = Math.min(GAP, least / 3);
  const rooms = (k: number) => sizes.map((s) => Math.max(least, s.width * k + gap));
  const sum = (l: number[]) => l.reduce((a, b) => a + b, 0);
  let k = (h * 0.8) / Math.max(1e-6, up + down);
  if (sum(rooms(k)) > full) {
    let lo = 0;
    for (let i = 0; i < 60; i++) {
      const mid = (lo + k) / 2;
      if (sum(rooms(mid)) > full) k = mid;
      else lo = mid;
    }
    k = lo;
  }
  const px = rooms(k);
  let x = -sum(px) / 2;
  const xs = px.map((r) => {
    x += r;
    return (x - r / 2) / k;
  });
  return { perMetre: k, xs, middle: (up - down) / 2 };
}
