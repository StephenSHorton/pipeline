// The person's brush (docs/decisions.md D79): strokes of spots on a resting skin, painted without React. Where the pointer
// is on the skin comes from Explain; the paint is drawn as any mark's is.
import type { MarkSide, Place, Side, Spot } from "../../../api/contract";
import { LIMITS } from "./rules";
import { type BrushView, type Painted, rowSide } from "./types";

export type Stroke = { side: Side; spots: Spot[] };

/**
 * The strokes' spots, at most `most`: the oldest strokes lose every other spot first, once round before any loses more. Of more
 * strokes than fit, the oldest go.
 */
export function thinned(strokes: { spots: Spot[] }[], most: number): Spot[] {
  const all = strokes.slice(-most).map((s) => s.spots);
  let over = all.reduce((n, s) => n + s.length, 0) - most;
  while (over > 0)
    for (let i = 0; i < all.length && over > 0; i++) {
      const s = all[i]!;
      if (s.length < 2) continue;
      // both ends stay; no more goes than has to
      let [drop, seen] = [Math.min(over, Math.floor((s.length - 1) / 2) || 1), 0];
      const step = (s.length - 1) / (drop + 1);
      const out = new Set(Array.from({ length: drop }, (_, k) => Math.min(s.length - 1, Math.max(1, Math.round((k + 1) * step)))));
      all[i] = s.filter((_, k) => !(out.has(k) && ++seen));
      over -= seen;
    }
  return all.flat();
}

const apart = (a: Place, b: Place) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
/** Pixels between two looks at the skin along a quick move. */
const STEP = 4;

export type Canvas = {
  placeAt(slot: number, x: number, y: number): Place | null;
  /** 100% of a row's sizes, metres. */
  size(row: number): number;
  /** The paint not sent yet. */
  wet(painted: Painted | null): void;
  ring(at: { slot: number; at: Place; r: number } | null): void;
};

export class Brush implements BrushView {
  onChange: (() => void) | null = null;
  private strokes: Stroke[] = [];
  private row = -1;
  private going: { slot: number; x: number; y: number } | null = null;
  private over: { slot: number; x: number; y: number } | null = null;
  private wide = 0.06;

  constructor(private on: Canvas) {}

  get size() {
    return this.wide;
  }
  set size(v: number) {
    this.wide = Math.min(0.25, Math.max(0.02, v));
    this.showRing();
  }

  private radius = (slot: number) => this.wide * this.on.size(rowSide(slot).row);

  hover(slot: number, x: number, y: number) {
    this.over = { slot, x, y };
    this.showRing();
  }
  leave() {
    this.over = null;
    this.on.ring(null);
  }
  private showRing() {
    const o = this.over;
    const at = o && this.on.placeAt(o.slot, o.x, o.y);
    this.on.ring(o && at ? { slot: o.slot, at, r: this.radius(o.slot) } : null);
  }

  start(slot: number, x: number, y: number) {
    const { row, side } = rowSide(slot);
    if (this.strokes.length && row !== this.row) return false;
    const at = this.on.placeAt(slot, x, y);
    if (!at) return false;
    this.row = row;
    this.strokes.push({ side, spots: [{ at, r: this.radius(slot) }] });
    this.going = { slot, x, y };
    this.on.wet(this.painted());
    return true;
  }

  move(slot: number, x: number, y: number) {
    const g = this.going;
    if (g && g.slot === slot) {
      const spots = this.strokes.at(-1)!.spots;
      const n = Math.max(1, Math.ceil(Math.hypot(x - g.x, y - g.y) / STEP));
      const before = spots.length;
      for (let i = 1; i <= n; i++) {
        const at = this.on.placeAt(slot, g.x + ((x - g.x) * i) / n, g.y + ((y - g.y) * i) / n);
        const r = this.radius(slot);
        // going back over a place adds nothing there
        if (at && !spots.some((s) => apart(s.at, at) < Math.min(r, s.r) / 2)) spots.push({ at, r });
      }
      [g.x, g.y] = [x, y];
      if (spots.length !== before) this.on.wet(this.painted());
    }
    this.hover(slot, x, y);
  }

  end() {
    if (!this.going) return;
    this.going = null;
    this.onChange?.();
  }

  undo() {
    if (!this.strokes.length) return;
    this.going = null;
    this.strokes.pop();
    this.on.wet(this.painted());
    this.onChange?.();
  }

  held(): readonly object[] {
    return [...this.strokes];
  }

  clear(only?: readonly object[]) {
    if (!this.strokes.length) return;
    // a stroke that was begun while others were on their way stays, and goes on
    this.strokes = only ? this.strokes.filter((s) => !only.includes(s)) : [];
    if (!this.strokes.length) this.going = null;
    this.on.wet(this.painted());
    this.onChange?.();
  }

  painted(): Painted | null {
    if (!this.strokes.length) return null;
    const sides = new Set(this.strokes.map((s) => s.side));
    const side: MarkSide = sides.size > 1 ? "both" : [...sides][0]!;
    return { row: this.row, side, spots: thinned(this.strokes, LIMITS.spots) };
  }
}
