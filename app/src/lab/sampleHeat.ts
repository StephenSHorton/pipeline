// SAMPLE measurements for the lab's presentation (docs/decisions.md D79): made up to look like stages/edit/explain.py's, on the lab's
// own models, so every heat map, curve and worst place has something to show with no core and no Python. None of it is measured.
import type { ChangedPlace, HeatKind, Measured, MeasuredClip, MeasuredKind, MeasuredSide, Side } from "../api/contract";
import { CHANGE, KIND, KINDS, startOf } from "../kit/presentation/explain/rules";

const MOMENTS = 48;
/** The walker's boxes in the order of its triangles, twelve each: hips, chest, neck, head and four legs. */
const BOXES = 8;

type Values = Partial<Record<HeatKind, (triangle: number, at: number) => number>>;
/** A heat file's bytes; the last row of each plane is made here. `before`: the same skin's before, for the planes of better and worse. */
export function heatFile(triangles: number, moments: number, kinds: Values, before?: Values): ArrayBuffer {
  const own = KINDS.filter((k) => kinds[k]);
  const both = own.filter((k) => k !== "moved" && before?.[k]);
  const list = [...own, ...both];
  const size = triangles * (moments + 1);
  const out = new Uint8Array(32 + size * list.length);
  const v = new DataView(out.buffer);
  v.setUint32(0, 0x50484541, false);
  [1, triangles, moments, list.length].forEach((n, i) => v.setUint32(4 + i * 4, n, true));
  /** How far a value is along its scale, 0 to 1, from where it starts to show. */
  const along = (kind: HeatKind, x: number) => {
    const { signed, full } = KIND[kind];
    const [far, from] = [signed ? Math.abs(Math.log(x)) / Math.log(full) : x / full, startOf(kind)];
    return Math.max(0, far - from) / (1 - from);
  };
  both.forEach((kind, i) => {
    const p = own.length + i;
    out[20 + p] = CHANGE.code + KIND[kind].code;
    for (let t = 0; t < triangles; t++) {
      let [b, n] = [0, 0];
      const put = (m: number, x: number) => (out[32 + size * p + m * triangles + t] = 128 + Math.round(127 * Math.max(-1, Math.min(1, x))));
      for (let m = 0; m < moments; m++) {
        const [was, is] = [along(kind, before![kind]!(t, m / moments)), along(kind, kinds[kind]!(t, m / moments))];
        put(m, is - was);
        [b, n] = [Math.max(b, was), Math.max(n, is)];
      }
      put(moments, n - b);
    }
  });
  own.forEach((kind, p) => {
    const { code, signed, full } = KIND[kind];
    out[20 + p] = code;
    const plane = out.subarray(32 + size * p, 32 + size * (p + 1));
    const far = (b: number) => Math.abs(b - (signed ? 128 : 0));
    for (let t = 0; t < triangles; t++) {
      let worst = signed ? 128 : 0;
      for (let m = 0; m < moments; m++) {
        const x = kinds[kind]!(t, m / moments);
        const b = signed ? 128 + Math.round(127 * Math.max(-1, Math.min(1, Math.log(x) / Math.log(full)))) : Math.round(255 * Math.min(1, x / full));
        plane[m * triangles + t] = b;
        if (far(b) > far(worst)) worst = b;
      }
      plane[moments * triangles + t] = worst;
    }
  });
  return out.buffer;
}

const bump = (at: number, middle: number, wide = 0.12) => Math.exp(-(((((at - middle + 1.5) % 1) - 0.5) / wide) ** 2));
const steps = (at: number) => bump(at, 0.25) + bump(at, 0.75);
/** How much of a box's skin a triangle has to do with: some of each box, so the heat is not one flat colour. */
const share = (t: number) => [1, 0.8, 0.35, 0.5, 0.9, 0.6, 0.2, 0.3, 0.7, 0.45, 0.15, 0.1][t % 12]!;

/** The old walker's back is pulled long and pushed short with each step; the new one's only a little, at its legs. */
const pulled = (side: Side) => (t: number, at: number) => {
  const box = Math.floor(t / 12);
  const s = share(t) * steps(at);
  if (box === 1) return side === "before" ? (t % 2 ? 1 + 0.85 * s : 1 - 0.45 * s) : 1 + 0.08 * s;
  return box > 3 ? 1 + (side === "before" ? 0.7 : 0.35) * share(t) * bump(at, box % 2 ? 0.25 : 0.75, 0.16) : 1;
};
const moved = (t: number, at: number) => ([0.1, 3.2, 1.8, 2.4][Math.floor(t / 12)] ?? 0.5) * (0.3 + 0.7 * share(t)) * steps(at);
const twitch = (side: Side) => (t: number, at: number) => (Math.floor(t / 12) === 4 ? (side === "before" ? 5.5 : 1.7) * share(t) * bump(at, 0.5, 0.02) : 0.3);
const folded = (side: Side) => (t: number, at: number) => (Math.floor(t / 12) > 5 ? (side === "before" ? 2.6 : 0.9) * share(t) * bump(at, 0.7, 0.1) : 0);

const WALK = {
  before: { stretch: pulled("before"), moved, twitch: twitch("before"), folded: folded("before") },
  now: { stretch: pulled("now"), moved, twitch: twitch("now"), folded: folded("now") },
};
/** A place on each of the walker's boxes. */
const ON: [number, number, number][] = [[0, 0.96, -0.3], [0, 0.98, 0.1], [0, 1.1, 0.46], [0, 1.32, 0.6], [-0.13, 0.5, 0.28], [0.13, 0.5, 0.28], [-0.13, 0.5, -0.34], [0.13, 0.5, -0.34]];
const BONES = ["hips", "chest", "neck", "neck", "leg1", "leg2", "leg3", "leg4"];

function measuredKind(kind: HeatKind, f: (t: number, at: number) => number): MeasuredKind {
  const all = Array.from({ length: BOXES * 12 }, (_, t) => t);
  const curve = Array.from({ length: MOMENTS }, (_, m) => {
    const v = all.map((t) => f(t, m / MOMENTS));
    const past = (x: number) => (KIND[kind].signed ? Math.abs(Math.log(x)) >= startOf(kind) * Math.log(KIND[kind].full) : x >= KIND[kind].start);
    return kind === "moved" ? v.reduce((a, b) => a + b, 0) / v.length : (100 * v.filter(past).length) / v.length;
  });
  const far = (x: number) => (KIND[kind].signed ? Math.abs(Math.log(x)) : x);
  const boxes = Array.from({ length: BOXES }, (_, b) => {
    let [value, at] = [f(b * 12, 0), 0];
    for (let m = 0; m < MOMENTS; m++) for (let t = b * 12; t < b * 12 + 12; t++) if (far(f(t, m / MOMENTS)) > far(value)) [value, at] = [f(t, m / MOMENTS), m / MOMENTS];
    return { value, at, spot: { at: ON[b]!, r: 0.12 }, bones: [BONES[b]!], place: BONES[b]! };
  }).sort((a, b) => far(b.value) - far(a.value));
  const peak = Math.max(...curve);
  return { curve, mean: curve.reduce((a, b) => a + b, 0) / MOMENTS, peak, peak_at: curve.indexOf(peak) / MOMENTS, most: boxes[0]!.value, worst: boxes.filter((w) => far(w.value) > far(KIND[kind].start)).slice(0, 5) };
}

const walkSide = (side: Side): MeasuredSide => ({
  heat: `sample.${side}.heat`,
  why: null,
  triangles: BOXES * 12,
  seconds: 1,
  kinds: Object.fromEntries(KINDS.map((k) => [k, measuredKind(k, WALK[side][k])])),
  missing: {},
});

const [old, fresh] = [walkSide("before"), walkSide("now")];
/** Each box's largest value before and now, the largest change first. */
const changedIn = (kind: HeatKind): ChangedPlace[] =>
  old.kinds[kind]!.worst.map((w): ChangedPlace => {
    const box = BONES.indexOf(w.bones[0]!);
    const now = Math.max(...Array.from({ length: MOMENTS * 12 }, (_, i) => WALK.now[kind](box * 12 + (i % 12), Math.floor(i / 12) / MOMENTS)));
    return { better: now < w.value, before: w.value, now, at: w.at, spot: w.spot, bones: w.bones, place: w.place };
  });
const walk: MeasuredClip = { clip: "Walk", moments: MOMENTS, before: old, now: fresh, changed: Object.fromEntries((["stretch", "twitch", "folded"] as const).map((k) => [k, changedIn(k)])) };

/** The sample presentation's three items: a walk measured, one still being measured, one that could not be. */
export const SAMPLE_MEASURED: Measured[] = [
  { item: 1, state: "ready", why: null, size: 1.32, per: "height", moved_by: "point", clips: [walk] },
  { item: 2, state: "measuring", why: null, size: 1.32, per: "height", moved_by: "point", clips: [] },
  { item: 3, state: "failed", why: "It has 72,000 triangles; up to 60,000 are measured", size: 0, per: "height", moved_by: null, clips: [] },
];

/** The heat files those name, for the lab's `load`. */
export const SAMPLE_HEAT: Record<string, ArrayBuffer> = {
  "sample.before.heat": heatFile(BOXES * 12, MOMENTS, WALK.before),
  "sample.now.heat": heatFile(BOXES * 12, MOMENTS, WALK.now, WALK.before),
};
