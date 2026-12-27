// The one camera the twin view and the lineup share, kept free of three.js so bun tests cover it. Every tile draws
// from the same CameraState, so a drag, pan or zoom in either tile moves both (docs/design-ui.md, "Asset screen").
import { dirVector, frameDistance } from "../psx-viewport/view";

export type Vec3 = [number, number, number];

/** Orbit round `target`: azimuth and elevation in degrees, distance in model units. */
export type CameraState = { az: number; el: number; dist: number; target: Vec3 };

/** How close and how far the camera may go. Same rule as the PSX viewport: never inside the model, not past 4 framings. */
export type ZoomLimits = { min: number; max: number };

export const FOV = 35;
export const START_VIEW = { az: 30, el: 15 };
/** Where the light table's key light starts, in degrees on the light slider. */
export const START_LIGHT = 72;

/** Frame a sphere of `radius` at `center`, as the PSX viewport does (a little inside the loose bounding sphere). */
export function framed(center: Vec3, radius: number, aspect: number, view = START_VIEW): { cam: CameraState; limits: ZoomLimits } {
  const r = Math.max(0.001, radius);
  const d = frameDistance(r, FOV, aspect, 0.86);
  return { cam: { az: view.az, el: view.el, dist: d, target: [...center] }, limits: { min: r, max: d * 4 } };
}

/** The closest camera at `view` that keeps every point in a tile, with `margin` (1.0 = touching the edge). */
export function fitPoints(points: Vec3[], view: { az: number; el: number }, aspect: number, margin = 1.06): CameraState {
  const dir = dirVector(view);
  const a = (view.az * Math.PI) / 180;
  const right: Vec3 = [Math.cos(a), 0, -Math.sin(a)];
  const up: Vec3 = [dir[1] * right[2] - dir[2] * right[1], dir[2] * right[0] - dir[0] * right[2], dir[0] * right[1] - dir[1] * right[0]];
  const dot = (p: Vec3, q: Vec3) => p[0] * q[0] + p[1] * q[1] + p[2] * q[2];
  const v = Math.tan((FOV * Math.PI) / 360) / margin;
  // along one axis of the picture a point at s, z in front of the target, fits when |s - mid| <= (dist - z) * t
  const span = (axis: Vec3, t: number) => {
    const hi = Math.max(...points.map((p) => dot(p, dir) * t + dot(p, axis)));
    const lo = Math.max(...points.map((p) => dot(p, dir) * t - dot(p, axis)));
    return { mid: (hi - lo) / 2, dist: (hi + lo) / 2 / t };
  };
  const x = span(right, v * aspect);
  const y = span(up, v);
  return { ...view, dist: Math.max(x.dist, y.dist), target: [0, 1, 2].map((k) => right[k]! * x.mid + up[k]! * y.mid) as Vec3 };
}

/**
 * The rings a model fills when it turns once round `axis`: for each band of its height, a circle as wide as it gets there.
 * Framed by these, a model keeps its size while it is orbited and no side of it is ever cut off.
 */
export function rings(points: Vec3[], axis: [number, number] = [0, 0], bands = 16, sides = 16): Vec3[] {
  if (!points.length) return [];
  const lo = points.reduce((m, p) => Math.min(m, p[1]), Infinity);
  const hi = points.reduce((m, p) => Math.max(m, p[1]), -Infinity);
  const step = (hi - lo) / bands || 1;
  const band = Array.from({ length: bands }, () => ({ r: 0, lo: Infinity, hi: -Infinity }));
  for (const [x, y, z] of points) {
    const b = band[Math.min(bands - 1, Math.floor((y - lo) / step))]!;
    b.r = Math.max(b.r, Math.hypot(x - axis[0], z - axis[1]));
    b.lo = Math.min(b.lo, y);
    b.hi = Math.max(b.hi, y);
  }
  // a flat ring of `sides` corners would cut the circle between them
  const out = 1 / Math.cos(Math.PI / sides);
  return band.flatMap((b) =>
    b.hi < b.lo
      ? []
      : [b.lo, b.hi].flatMap((y) =>
          Array.from({ length: sides }, (_, i): Vec3 => {
            const a = (i / sides) * Math.PI * 2;
            return [axis[0] + Math.sin(a) * b.r * out, y, axis[1] + Math.cos(a) * b.r * out];
          }),
        ),
  );
}

/** The one camera of many tiles before anyone moves it: distances and pans in it are shares of each tile's own framing. */
export const SHARED_START: CameraState = { az: 68, el: 10, dist: 1, target: [0, 0, 0] };
export const SHARED_LIMITS: ZoomLimits = { min: 0.2, max: 3 };

/** The shared camera on one tile's model: turned as every other tile, as close as frames this model, zoom and pan in proportion. */
export function sharedOn(shared: CameraState, fit: Vec3[], aspect: number): CameraState {
  const f = fitPoints(fit, shared, aspect, 1.08);
  return { ...f, dist: f.dist * shared.dist, target: [0, 1, 2].map((k) => f.target[k]! + shared.target[k]! * f.dist) as Vec3 };
}

/** How much of the world's height a tile shows at the target, from `dist` away; and the other way round. */
export const seenHeight = (dist: number): number => 2 * dist * Math.tan((FOV * Math.PI) / 360);
export const distFor = (height: number): number => height / seenHeight(1);

/** The camera's position for a state. */
export function cameraPosition(c: CameraState): Vec3 {
  const [x, y, z] = dirVector({ az: c.az, el: c.el });
  return [c.target[0] + x * c.dist, c.target[1] + y * c.dist, c.target[2] + z * c.dist];
}

/** A drag of dx, dy pixels in a tile `h` pixels tall: half a turn per tile height, elevation kept off the poles. */
export function orbitBy(c: CameraState, dx: number, dy: number, h: number): CameraState {
  const k = 180 / Math.max(1, h);
  let az = c.az - dx * k;
  az = ((((az + 180) % 360) + 360) % 360) - 180;
  const el = Math.min(85, Math.max(-60, c.el + dy * k));
  return { ...c, az, el };
}

/** Move the target with the pointer: the model follows the hand at the target's depth. */
export function panBy(c: CameraState, dx: number, dy: number, h: number): CameraState {
  const a = (c.az * Math.PI) / 180;
  const e = (c.el * Math.PI) / 180;
  const perPx = seenHeight(c.dist) / Math.max(1, h);
  const right: Vec3 = [Math.cos(a), 0, -Math.sin(a)];
  // up = right x forward, forward = -dirVector
  const up: Vec3 = [-Math.sin(e) * Math.sin(a), Math.cos(e), -Math.sin(e) * Math.cos(a)];
  const t = c.target;
  return {
    ...c,
    target: [
      t[0] - right[0] * dx * perPx + up[0] * dy * perPx,
      t[1] - right[1] * dx * perPx + up[1] * dy * perPx,
      t[2] - right[2] * dx * perPx + up[2] * dy * perPx,
    ],
  };
}

/** A wheel step (deltaY in pixels): closer for negative, kept inside the limits. */
export function zoomBy(c: CameraState, deltaY: number, limits: ZoomLimits): CameraState {
  const dist = Math.min(limits.max, Math.max(limits.min, c.dist * Math.exp(deltaY * 0.0015)));
  return { ...c, dist };
}

/** The key light's direction from the light slider: it sweeps round the model at a fixed height. */
export const KEY_ELEVATION = 40;
export function keyDirection(lightDeg: number): Vec3 {
  return dirVector({ az: lightDeg, el: KEY_ELEVATION });
}

export type Rect = { x: number; y: number; w: number; h: number };

/**
 * Where a tile draws on the shared canvas: three.js counts viewport y from the bottom, the page from the top.
 * `tile` and `canvas` are page rects (getBoundingClientRect).
 */
export function scissorFor(tile: { left: number; top: number; width: number; height: number }, canvas: { left: number; top: number; height: number }): Rect {
  return {
    x: Math.round(tile.left - canvas.left),
    y: Math.round(canvas.top + canvas.height - (tile.top + tile.height)),
    w: Math.round(tile.width),
    h: Math.round(tile.height),
  };
}

/** One gesture from either tile, applied to the one camera. */
export type Gesture = { kind: "orbit" | "pan"; dx: number; dy: number } | { kind: "zoom"; deltaY: number };
export function applyGesture(c: CameraState, g: Gesture, tileHeight: number, limits: ZoomLimits): CameraState {
  if (g.kind === "zoom") return zoomBy(c, g.deltaY, limits);
  if (g.kind === "pan") return panBy(c, g.dx, g.dy, tileHeight);
  return orbitBy(c, g.dx, g.dy, tileHeight);
}
