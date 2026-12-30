// Which marks' spots reach which triangle (docs/decisions.md D79), found once on the resting skin: a pixel tries the few
// of its own triangle, not all 60 marks of 64. The rule of what a pixel is given is `paintAt` in rules.ts. A spot paints
// the skin that hangs together with its middle, never the other leg: `Play.reach` in explain_play.py is the same rule.
import type { Place, Spot } from "../../../api/contract";
import type { Paint } from "./types";
import { closest } from "./surface";

/** For one mark: the spots of each triangle it reaches, by their number in the mark. */
export type Reach = { tris: number[]; spots: number[][] };

/** The share of its radius within which a spot is whole paint. */
const WHOLE = 0.6;
/** Corners nearer than this share of the skin's longest side are one place: a seam of the texture is no gap. */
const ONE = 1e-5;
/** Spots remembered: a brush adds to its own a few at a time. */
const KEPT = 4096;

/** What one spot reaches: its triangles in order, and which of them it covers as whole paint. */
type Ball = { tris: number[]; whole: boolean[] };

/** A resting skin, nine numbers a triangle, and which triangles touch which. */
export class Joined {
  /** Each triangle corner's place, and each place's triangles: `list` from `head[p]` up to `head[p + 1]`. */
  private corner: Uint32Array;
  private head: Uint32Array;
  private list: Uint32Array;
  /** Which separate piece of skin each triangle is of. */
  private piece: Uint32Array;
  private balls = new Map<string, Ball>();

  constructor(readonly rest: Float32Array) {
    const n = rest.length / 3;
    let [lo, hi] = [Infinity, -Infinity];
    for (const v of rest) [lo, hi] = [Math.min(lo, v), Math.max(hi, v)];
    const step = (hi - lo || 1) * ONE;
    this.corner = new Uint32Array(n);
    const seen = new Map<string, number>();
    for (let i = 0; i < n; i++) {
      const key = `${Math.round(rest[i * 3]! / step)},${Math.round(rest[i * 3 + 1]! / step)},${Math.round(rest[i * 3 + 2]! / step)}`;
      let at = seen.get(key);
      if (at == null) seen.set(key, (at = seen.size));
      this.corner[i] = at;
    }
    this.head = new Uint32Array(seen.size + 1);
    for (const c of this.corner) this.head[c + 1]!++;
    for (let i = 0; i < seen.size; i++) this.head[i + 1]! += this.head[i]!;
    this.list = new Uint32Array(n);
    const put = this.head.slice();
    this.corner.forEach((c, i) => (this.list[put[c]!++] = Math.floor(i / 3)));
    this.piece = new Uint32Array(n / 3);
    let pieces = 0;
    for (let t = 0; t < n / 3; t++) if (!this.piece[t]) this.flood(t, (x) => !this.piece[x], (x) => (this.piece[x] = pieces + 1)), pieces++;
  }

  /** From `seed` on over touching triangles that `may` be taken; each is taken once. */
  private flood(seed: number, may: (t: number) => boolean, take: (t: number) => void) {
    take(seed);
    const todo = [seed];
    while (todo.length) {
      const t = todo.pop()!;
      for (let i = t * 3; i < t * 3 + 3; i++)
        for (let k = this.head[this.corner[i]!]!; k < this.head[this.corner[i]! + 1]!; k++) {
          const x = this.list[k]!;
          if (!may(x)) continue;
          take(x);
          todo.push(x);
        }
    }
  }

  /**
   * The triangles within `r` that hang together with the nearest one without leaving the ball; of other pieces (a plate, a lock
   * of hair) those within half of r.
   */
  ball({ at, r }: Spot): Ball {
    const key = `${at} ${r}`;
    const had = this.balls.get(key);
    if (had) return had;
    const { rest } = this;
    const near = new Map<number, number>();
    let [seed, least] = [-1, Infinity];
    for (let t = 0; t < rest.length; t += 9) {
      let off = 0;
      for (let k = 0; k < 3; k++) {
        const p = at[k]!;
        const x = rest[t + k]! - p, y = rest[t + 3 + k]! - p, z = rest[t + 6 + k]! - p;
        const e = Math.max(Math.min(x, y, z), -Math.max(x, y, z), 0);
        off += e * e;
      }
      if (off >= r * r) continue;
      const { d } = closest(rest, t, t + 3, t + 6, at);
      if (d >= r) continue;
      near.set(t / 9, d);
      if (d < least) [seed, least] = [t / 9, d];
    }
    const on = new Set<number>();
    if (seed >= 0) this.flood(seed, (t) => near.has(t) && !on.has(t), (t) => on.add(t));
    for (const [t, d] of near) if (d < r / 2 && this.piece[t] !== this.piece[seed]) on.add(t);
    const tris = [...on].sort((a, b) => a - b);
    const out = { tris, whole: tris.map((t) => [0, 3, 6].every((c) => apart(rest, t * 9 + c, at) <= r * WHOLE)) };
    if (this.balls.size >= KEPT) this.balls.clear();
    this.balls.set(key, out);
    return out;
  }

  /** The spot paints that triangle. */
  paints(spot: Spot, triangle: number): boolean {
    return this.ball(spot).tris.includes(triangle);
  }
}

const apart = (P: Float32Array, i: number, p: Place) => Math.hypot(P[i]! - p[0], P[i + 1]! - p[1], P[i + 2]! - p[2]);

export function reachOf(spots: Spot[], skin: Joined): Reach {
  const hit = new Map<number, number[]>();
  const full = new Set<number>();
  spots.forEach((s, i) => {
    const { tris, whole } = skin.ball(s);
    tris.forEach((t, k) => {
      if (full.has(t)) return;
      // a ball that holds its corners holds the triangle: no other spot of the mark can add to it
      if (whole[k]) full.add(t), hit.set(t, [i]);
      else if (hit.has(t)) hit.get(t)!.push(i);
      else hit.set(t, [i]);
    });
  });
  const tris = [...hit.keys()].sort((a, b) => a - b);
  return { tris, spots: tris.map((t) => hit.get(t)!) };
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
