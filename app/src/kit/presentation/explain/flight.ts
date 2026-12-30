// The camera's way to a mark and back (docs/decisions.md D79), free of three.js. The shared camera's distances and pans are
// shares of each tile's own framing, so one flight brings every tile to the same place of its model.
import type { MarkView, Place } from "../../../api/contract";
import { type CameraState, fitPoints, FOV, sharedOn, type Vec3 } from "../../twin-view/camera";

/** As close and as far as a mark is looked at when nobody said how. */
const CLOSEST = 4;
const FARTHEST = 1.2;

/** From outside a surface that faces `n`: never from under the floor, never from right above. */
export function facing(n: Place): { az: number; el: number } {
  const l = Math.hypot(...n) || 1;
  return { az: (Math.atan2(n[0], n[2]) * 180) / Math.PI, el: Math.min(60, Math.max(-20, (Math.asin(n[1] / l) * 180) / Math.PI)) };
}

/** The views to try, nearest to the first: the surface may face another leg. */
export function around({ az, el }: { az: number; el: number }): { az: number; el: number }[] {
  return [0, 25, -25, 50, -50, 75, -75, 100, -100, 130, -130, 160, -160].flatMap((d) => [{ az: az + d, el }, { az: az + d, el: el < 15 ? el + 25 : el - 25 }]);
}

/** The zoom at which `across` metres are a third of a tile framed on `fit`. */
export function zoomFor(across: number, view: { az: number; el: number }, fit: Vec3[], aspect: number): number {
  const whole = 2 * fitPoints(fit, view, aspect, 1.08).dist * Math.tan((FOV * Math.PI) / 360);
  return Math.min(CLOSEST, Math.max(FARTHEST, whole / (3 * Math.max(across, 1e-6))));
}

/** The shared camera with `p` in the middle of a tile framed on `fit`. */
export function lookingAt(p: Vec3, view: MarkView, fit: Vec3[], aspect: number): CameraState {
  const f = fitPoints(fit, view, aspect, 1.08);
  return { az: view.az, el: view.el, dist: 1 / view.zoom, target: [0, 1, 2].map((k) => (p[k]! - f.target[k]!) / f.dist) as Vec3 };
}

/** The camera's own place for a shared state on that tile. */
export const seenFrom = (c: CameraState, fit: Vec3[], aspect: number): CameraState => sharedOn(c, fit, aspect);

export const FLIGHT_MS = 650;
const ease = (t: number) => (t < 0.5 ? 4 * t ** 3 : 1 - (2 - 2 * t) ** 3 / 2);

/** The camera a share `t` of the way: the short way round, nearer by even steps. */
export function onTheWay(from: CameraState, to: CameraState, t: number): CameraState {
  const k = ease(Math.min(1, Math.max(0, t)));
  const turn = ((((to.az - from.az + 180) % 360) + 360) % 360) - 180;
  return {
    az: ((((from.az + turn * k + 180) % 360) + 360) % 360) - 180,
    el: from.el + (to.el - from.el) * k,
    dist: from.dist * (to.dist / from.dist) ** k,
    target: from.target.map((v, i) => v + (to.target[i]! - v) * k) as Vec3,
  };
}
