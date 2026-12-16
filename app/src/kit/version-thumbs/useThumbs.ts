// The line of pictures to make for one versions list, or for a set's pieces: one at a time, only while nothing else is
// going on, what is on screen first. Finished pictures are kept in memory by model file and camera, and by the list for as long as it is open.
import { useEffect, useMemo, useRef, useState } from "react";
import type { CameraState } from "../twin-view/camera";
import { newestFirst } from "../words";
import { cameraKey, type Job, ListPictures, modelKey, nextUp, pictured, Pictures, sharedCamera, THUMB, type Thumb, type ThumbVersion } from "./thumbs";

const pictures = new Pictures(300);
/** One picture at a time in the whole app, also while one screen's last picture is still being made. */
let line: Promise<unknown> = Promise.resolve();

let lastInput = 0;
const QUIET_MS = 150;
if (typeof window !== "undefined") {
  const note = () => {
    lastInput = performance.now();
  };
  for (const e of ["pointerdown", "wheel", "keydown"]) window.addEventListener(e, note, { capture: true, passive: true });
  window.addEventListener("pointermove", (e) => e.buttons && note(), { capture: true, passive: true });
}

/** Resolves once the page is idle and no drag, wheel or key came for a moment. WebKit has no requestIdleCallback. */
async function idle(): Promise<void> {
  do {
    await new Promise<void>((r) => ("requestIdleCallback" in window ? window.requestIdleCallback(() => r(), { timeout: 500 }) : setTimeout(r, 30)));
  } while (performance.now() - lastInput < QUIET_MS);
}

/** A picture to make: for which row or card, of which model, seen how. */
export type Shot<K> = Job & { id: K; camera: CameraState | null; size: number; read: () => Promise<ArrayBuffer> };

/**
 * The pictures of a list, made one at a time in the list's order. `seen` holds the ids on screen, which go first. A picture
 * whose camera changed (a new version is bigger) stays until its new one is made.
 */
export function usePictures<K>(shots: Shot<K>[], seen: { readonly current: ReadonlySet<K> }): Map<K, Thumb> {
  const [, setMade] = useState(0);
  const failed = useRef(new Set<string>());
  const [list] = useState(() => new ListPictures(pictures));

  useEffect(() => {
    let gone = false;
    list.keep(shots);
    void (async () => {
      while (!gone) {
        const left = shots.filter((j) => !list.get(j) && !failed.current.has(j.key));
        const id = nextUp(left.map((j) => j.id), seen.current);
        const job = left.find((j) => j.id === id);
        if (!job) return;
        const mine = line.then(async () => {
          await idle();
          if (gone || list.get(job)) return;
          try {
            const [{ drawThumb }, glb] = await Promise.all([import("./draw"), job.read()]);
            await idle();
            if (!gone) list.set(job, await drawThumb(glb, job.camera, job.size));
          } catch {
            failed.current.add(job.key);
          }
        });
        line = mine;
        await mine;
        if (!gone) setMade((k) => k + 1);
      }
    })();
    return () => {
      gone = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [shots.map((j) => j.key).join("|")]);

  return new Map(shots.map((j) => [j.id, list.get(j) ?? (failed.current.has(j.key) ? null : list.last(j))]));
}

/**
 * Each version's picture, newest first. `read` gives a model file's bytes; `seen` holds the versions whose rows are on
 * screen; `scope` is the asset.
 */
export function useThumbs(scope: string, versions: ThumbVersion[], read: (rel: string) => Promise<ArrayBuffer>, seen: { readonly current: ReadonlySet<number> }): Record<number, Thumb> {
  const camera = useMemo(() => sharedCamera(versions), [versions]);
  const at = cameraKey(camera);
  const shots = newestFirst(pictured(versions)).map((v) => {
    const model = `${scope}\n${modelKey(v.model!)}`;
    return { id: v.n, model, key: `${model}\n${at}`, camera, size: THUMB, read: () => read(v.model!.rel) };
  });
  const made = usePictures(shots, seen);
  const out: Record<number, Thumb> = {};
  for (const v of versions) out[v.n] = made.has(v.n) ? made.get(v.n) : null;
  return out;
}
