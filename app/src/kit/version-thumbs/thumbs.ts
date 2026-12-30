// Which picture each version gets, and in what order they are made (docs/design-ui.md, "Asset screen: the light
// table"). No three.js here, so bun tests cover it; draw.ts makes one picture, useThumbs.ts runs the line.
import type { Version, VersionModel } from "../../api/contract";
import { type CameraState, fitPoints, START_VIEW } from "../twin-view/camera";

/** The picture's size on the page, and so in pixels: one drawn pixel per CSS pixel. */
export const THUMB = 116;
/** The same for a piece of a set (kit/pieces). */
export const PIECE_THUMB = 136;

/** A version's picture: a URL, null when it has no model to show, undefined while it is being made. */
export type Thumb = string | null | undefined;

export type ThumbVersion = Pick<Version, "n" | "state"> & { model?: VersionModel | null };

/** A version still being made or waiting shows its state, not a picture. */
export const unfinished = (v: Pick<Version, "state">) => v.state === "running" || v.state === "waiting_for_agent" || v.state === "waiting_for_pick";

/** The versions that get a picture. */
export const pictured = (vs: ThumbVersion[]) => vs.filter((v) => v.model && !unfinished(v));

/** A model file's name that changes when the file does. */
export const modelKey = (m: Pick<VersionModel, "rel" | "bytes" | "modified">) => `${m.rel}@${m.modified ?? 0}.${m.bytes}`;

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

/** The next picture to draw from those left, in the list's own order: the ones on screen first. */
export function nextUp<K>(left: K[], seen: ReadonlySet<K>): K | undefined {
  return left.find((k) => seen.has(k)) ?? left[0];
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

/** A picture to make: whose model it is, and the key it is cached under (that model and the camera). */
export type Job = { model: string; key: string };

/**
 * One list's own pictures, the newest of each model it lists. The cache they share with other lists may drop one to
 * stay small; this list still has it, so it is never made twice.
 */
export class ListPictures {
  private own = new Map<string, { key: string; url: string }>();
  constructor(private cache: Pictures) {}
  /** The job's picture, if it is made. */
  get(j: Job): string | undefined {
    const url = this.cache.get(j.key);
    if (url !== undefined) this.own.set(j.model, { key: j.key, url });
    const own = this.own.get(j.model);
    return own?.key === j.key ? own.url : undefined;
  }
  set(j: Job, url: string) {
    this.cache.set(j.key, url);
    this.own.set(j.model, { key: j.key, url });
  }
  /** The model's last picture, also one made with another camera. */
  last(j: Job): string | undefined {
    return this.own.get(j.model)?.url;
  }
  /** Lets go of the pictures of models no longer listed. */
  keep(jobs: Job[]) {
    const listed = new Set(jobs.map((j) => j.model));
    for (const m of this.own.keys()) if (!listed.has(m)) this.own.delete(m);
  }
}
