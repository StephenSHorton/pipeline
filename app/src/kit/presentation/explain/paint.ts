// Which marks' spots reach which triangle (docs/decisions.md D79), found once on the resting skin: a pixel tries the few
// of its own triangle, not all 60 marks of 64. The rule of what a pixel is given is `paintAt` in rules.ts.
import type { Spot } from "../../../api/contract";
import type { Paint } from "./types";
import { closest } from "./surface";

/** For one mark: the spots of each triangle it reaches, by their number in the mark. */
export type Reach = { tris: number[]; spots: number[][] };

/** The share of its radius within which a spot is whole paint. */
const WHOLE = 0.6;

export function reachOf(spots: Spot[], rest: Float32Array): Reach {
  const out: Reach = { tris: [], spots: [] };
  for (let t = 0; t < rest.length; t += 9) {
    let hit: number[] | null = null;
    for (let i = 0; i < spots.length; i++) {
      const { at, r } = spots[i]!;
      let off = 0;
      // how far its corners are, squared: the nearest and the farthest
      let near = Infinity;
      let far = 0;
      for (let k = 0; k < 3; k++) {
        const p = at[k]!;
        const x = rest[t + k]! - p, y = rest[t + 3 + k]! - p, z = rest[t + 6 + k]! - p;
        const e = Math.max(Math.min(x, y, z), -Math.max(x, y, z), 0);
        off += e * e;
      }
      if (off >= r * r) continue;
      for (let c = t; c < t + 9; c += 3) {
        const d = (rest[c]! - at[0]) ** 2 + (rest[c + 1]! - at[1]) ** 2 + (rest[c + 2]! - at[2]) ** 2;
        near = Math.min(near, d);
        far = Math.max(far, d);
      }
      // a ball that holds its corners holds the triangle: no other spot of the mark can add to it
      if (far <= (r * WHOLE) ** 2) {
        hit = [i];
        break;
      }
      if (near < r * r || closest(rest, t, t + 3, t + 6, at).d < r) (hit ??= []).push(i);
    }
    if (hit) {
      out.tris.push(t / 9);
      out.spots.push(hit);
    }
  }
  return out;
}

export type Lists = {
  /** Two numbers a triangle: where its spots start in `list`, how many. */
  head: Float32Array;
  /** Numbers of spots. */
  list: Float32Array;
  /** Eight numbers a spot: its place and radius, 1 for the person's, how strong it is drawn. */
  spots: Float32Array;
};

/** The strength of a mark: the open one stands out. */
export const drawn = (key: string, open: string | null): number => (open == null || key === open ? 1 : 0.5);

export function listsOf(marks: { paint: Paint; reach: Reach }[], triangles: number, open: string | null): Lists {
  const head = new Float32Array(triangles * 2);
  let total = 0;
  for (const { reach } of marks)
    reach.tris.forEach((t, i) => {
      head[t * 2 + 1]! += reach.spots[i]!.length;
      total += reach.spots[i]!.length;
    });
  for (let t = 0, at = 0; t < triangles; t++) {
    head[t * 2] = at;
    at += head[t * 2 + 1]!;
  }
  const list = new Float32Array(total);
  const put = new Uint32Array(triangles);
  const spots = new Float32Array(marks.reduce((n, m) => n + m.paint.spots.length, 0) * 8);
  let first = 0;
  for (const { paint, reach } of marks) {
    paint.spots.forEach(({ at, r }, i) => spots.set([...at, r, paint.who === "person" ? 1 : 0, drawn(paint.key, open), 0, 0], (first + i) * 8));
    reach.tris.forEach((t, i) => {
      for (const s of reach.spots[i]!) list[head[t * 2]! + put[t]!++] = first + s;
    });
    first += paint.spots.length;
  }
  return { head, list, spots };
}
