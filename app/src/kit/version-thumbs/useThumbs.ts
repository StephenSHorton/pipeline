// The line of pictures to make for one versions list: one at a time, only while nothing else is going on, rows on
// screen first. Finished pictures are kept in memory by model file and camera.
import { useEffect, useMemo, useRef, useState } from "react";
import { cameraKey, modelKey, nextUp, pictured, Pictures, sharedCamera, type Thumb, type ThumbVersion } from "./thumbs";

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

/**
 * Each version's picture. `read` gives a model file's bytes; `seen` holds the versions whose rows are on screen;
 * `scope` is the asset. A picture whose camera changed (a new version is bigger) stays until its new one is made.
 */
export function useThumbs(scope: string, versions: ThumbVersion[], read: (rel: string) => Promise<ArrayBuffer>, seen: { readonly current: ReadonlySet<number> }): Record<number, Thumb> {
  const [, setMade] = useState(0);
  const failed = useRef(new Set<string>());
  const shown = useRef(new Map<string, string>());
  const readRef = useRef(read);
  readRef.current = read;

  const camera = useMemo(() => sharedCamera(versions), [versions]);
  const at = cameraKey(camera);
  const jobs = pictured(versions).map((v) => ({ n: v.n, rel: v.model!.rel, model: `${scope}\n${modelKey(v.model!)}`, key: `${scope}\n${modelKey(v.model!)}\n${at}` }));

  useEffect(() => {
    let gone = false;
    void (async () => {
      while (!gone) {
        const left = jobs.filter((j) => !pictures.get(j.key) && !failed.current.has(j.key));
        const n = nextUp(left.map((j) => j.n), seen.current);
        const job = left.find((j) => j.n === n);
        if (!job) return;
        const mine = line.then(async () => {
          await idle();
          if (gone || pictures.get(job.key)) return;
          try {
            const [{ drawThumb }, glb] = await Promise.all([import("./draw"), readRef.current(job.rel)]);
            await idle();
            if (!gone) pictures.set(job.key, await drawThumb(glb, camera));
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
  }, [jobs.map((j) => j.key).join("|")]);

  const out: Record<number, Thumb> = {};
  for (const v of versions) out[v.n] = null;
  for (const j of jobs) {
    const url = pictures.get(j.key);
    if (url) shown.current.set(j.model, url);
    out[j.n] = url ?? (failed.current.has(j.key) ? null : shown.current.get(j.model));
  }
  return out;
}
