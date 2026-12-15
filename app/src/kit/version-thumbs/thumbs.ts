// Which picture each version gets, and in what order they are made (docs/design-ui.md, "Asset screen: the light
// table"). No three.js here, so bun tests cover it; draw.ts makes one picture, useThumbs.ts runs the line.
import type { Version, VersionModel } from "../../api/contract";
import { type CameraState, fitPoints, START_VIEW } from "../twin-view/camera";

/** The picture's size on the page, and so in pixels: one drawn pixel per CSS pixel. */
export const THUMB = 116;

/** A version's picture: a URL, null when it has no model to show, undefined while it is being made. */
export type Thumb = string | null | undefined;

export type ThumbVersion = Pick<Version, "n" | "state"> & { model?: VersionModel | null };

/** A version still being made or waiting shows its state, not a picture. */
export const unfinished = (v: Pick<Version, "state">) => v.state === "running" || v.state === "waiting_for_agent";

/** The versions that get a picture. */
export const pictured = (vs: ThumbVersion[]) => vs.filter((v) => v.model && !unfinished(v));

/** A model file's name that changes when the file does. */
export const modelKey = (m: VersionModel) => `${m.rel}@${m.modified ?? 0}.${m.bytes}`;

/**
 * The one camera all of an asset's pictures share: the twin view's opening angle, as close as fits every version's
 * model where its file puts it. So a bigger or a turned model looks bigger or turned. Null when no file says its size.
 */
export function sharedCamera(vs: ThumbVersion[]): CameraState | null {
  const points = pictured(vs).flatMap((v) => v.model!.outline);
  return points.length ? fitPoints(points, START_VIEW, 1) : null;
}

/** The camera as part of a picture's key: a thousandth of a unit is far less than a pixel. */
export const cameraKey = (c: CameraState | null) => (c ? [c.dist, ...c.target].map((x) => x.toFixed(3)).join() : "own");

/** The next version to draw: rows on screen first, each group newest first. Null when none is left. */
export function nextUp(waiting: number[], seen: ReadonlySet<number>): number | null {
  const on = waiting.filter((n) => seen.has(n));
  const from = on.length ? on : waiting;
  return from.length ? Math.max(...from) : null;
}

/** Pictures kept in memory (never on disk), the least recently used dropped first. */
export class Pictures {
  private map = new Map<string, string>();
  constructor(private max: number) {}
  get(key: string): string | undefined {
    const v = this.map.get(key);
    if (v !== undefined) {
      this.map.delete(key);
      this.map.set(key, v);
    }
    return v;
  }
  set(key: string, url: string) {
    this.map.delete(key);
    this.map.set(key, url);
    if (this.map.size > this.max) this.map.delete(this.map.keys().next().value!);
  }
  get size() {
    return this.map.size;
  }
}
