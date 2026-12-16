import { describe, expect, test } from "bun:test";
import type { VersionModel } from "../../api/contract";
import { cameraPosition, fitPoints, FOV, START_VIEW, type Vec3 } from "../twin-view/camera";
import { cameraKey, type Job, ListPictures, modelKey, nextUp, pictured, Pictures, sharedCamera, type ThumbVersion } from "./thumbs";

const model = (rel: string, outline: VersionModel["outline"] = [[-1, 0, -0.2], [1, 1, 0.2]]): VersionModel => ({ rel, bytes: 9, modified: 5, outline });
const v = (n: number, m: VersionModel | null, state: ThumbVersion["state"] = "done"): ThumbVersion => ({ n, state, model: m });

/** Where a point lands in the picture, -1..1 both ways. */
function project(c: ReturnType<typeof fitPoints>, p: Vec3): [number, number] {
  const at = cameraPosition(c);
  const f = c.target.map((t, k) => t - at[k]!);
  const l = Math.hypot(...f);
  const [fx, fy, fz] = f.map((x) => x / l) as Vec3;
  const r = Math.hypot(fx, fz);
  const right = [-fz / r, 0, fx / r];
  const up = [right[1]! * fz - right[2]! * fy, right[2]! * fx - right[0]! * fz, right[0]! * fy - right[1]! * fx];
  const d = p.map((x, k) => x - at[k]!);
  const on = (a: number[]) => a.reduce((s, x, k) => s + x * d[k]!, 0);
  const z = on([fx, fy, fz]) * Math.tan((FOV * Math.PI) / 360);
  return [on(right) / z, on(up) / z];
}

describe("one camera for all of an asset's pictures", () => {
  test("it fits every point, touching the edge on the side that decides", () => {
    const pts: Vec3[] = [[-1, 0, -0.2], [1, 0, 0.2], [1, 1, -0.2], [-1, 1, 0.2], [0, 0.5, 2]];
    const c = fitPoints(pts, START_VIEW, 1, 1);
    const on = pts.map((p) => project(c, p));
    const most = (k: 0 | 1) => [Math.min(...on.map((p) => p[k])), Math.max(...on.map((p) => p[k]))];
    for (const x of [...most(0), ...most(1)]) expect(Math.abs(x)).toBeLessThan(1.0001);
    const wide = most(0)[1]! - most(0)[0]!;
    const high = most(1)[1]! - most(1)[0]!;
    expect(Math.max(wide, high)).toBeCloseTo(2, 3);
    expect([c.az, c.el]).toEqual([START_VIEW.az, START_VIEW.el]);
  });
  test("it covers every version with a model, and only a new extent changes it", () => {
    const a = sharedCamera([v(1, model("a")), v(2, model("b"))]);
    expect(cameraKey(sharedCamera([v(1, model("a")), v(2, model("b")), v(3, null, "failed")]))).toBe(cameraKey(a));
    // a version still being made has a half-made model: it does not move the others
    const tall = model("c", [[-1, 0, -0.2], [1, 3, 0.2]]);
    expect(cameraKey(sharedCamera([v(1, model("a")), v(2, tall, "running")]))).toBe(cameraKey(a));
    expect(cameraKey(sharedCamera([v(1, model("a")), v(2, tall)]))).not.toBe(cameraKey(a));
    expect(sharedCamera([v(1, model("a", []))])).toBeNull();
    expect(cameraKey(null)).toBe("own");
  });
});

describe("which pictures, in what order", () => {
  test("finished, failed and stopped versions with a model get one", () => {
    expect(pictured([v(1, model("a")), v(2, null), v(3, model("c"), "failed"), v(4, model("d"), "running"), v(5, model("e"), "stopped"), v(6, model("f"), "waiting_for_agent")]).map((x) => x.n)).toEqual([1, 3, 5]);
  });
  test("what is on screen first, in the list's own order", () => {
    expect(nextUp([9, 3, 2, 1], new Set([2, 3]))).toBe(3);
    expect(nextUp([9, 2, 1], new Set([3]))).toBe(9);
    expect(nextUp([], new Set([3]))).toBeUndefined();
  });
  test("a model file that changed is another picture", () => {
    const m = model("takes/2/hen.glb");
    expect(modelKey({ ...m, modified: 6 })).not.toBe(modelKey(m));
    expect(modelKey({ ...m, bytes: 10 })).not.toBe(modelKey(m));
  });
  test("the memory they take is bounded: the one used longest ago goes first", () => {
    const p = new Pictures(2);
    p.set("a", "1");
    p.set("b", "2");
    p.get("a");
    p.set("c", "3");
    expect([p.get("a"), p.get("b"), p.get("c"), p.size]).toEqual(["1", undefined, "3", 2]);
  });
  test("a list longer than the shared memory still makes each picture once", () => {
    const list = new ListPictures(new Pictures(3));
    const jobs: Job[] = Array.from({ length: 10 }, (_, k) => ({ model: `m${k}`, key: `m${k} near` }));
    const makeAll = (js: Job[]) => {
      let made = 0;
      for (let j = js.find((x) => !list.get(x)); j && made < 50; j = js.find((x) => !list.get(x))) list.set(j, `${j.key} ${++made}`);
      return made;
    };
    expect(makeAll(jobs)).toBe(10);
    // another camera: the old picture stays up until its new one is made, once
    const far = jobs.map((j) => ({ ...j, key: `${j.model} far` }));
    expect([list.get(far[0]!), list.last(far[0]!)]).toEqual([undefined, "m0 near 1"]);
    expect(makeAll(far)).toBe(10);
    // a version no longer listed is let go
    list.keep(far.slice(1));
    expect([list.last(far[0]!), list.last(far[1]!)]).toEqual([undefined, "m1 far 2"]);
  });
});
