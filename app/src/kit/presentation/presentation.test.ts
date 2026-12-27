import { expect, test } from "bun:test";
import * as THREE from "three";
import { SAMPLE_PRESENTATION } from "../../api/samples";
import type { PresentedItem } from "../../api/contract";
import { SAMPLE_GLB } from "../../lab/sampleMeshes";
import { FOV, rings, SHARED_START, sharedOn, type CameraState, type Vec3 } from "../twin-view/camera";
import { allClips, clipNotes, clipOf, clipSaid, lengths, moment, RATE, ROW_GAP, rowHeight, run, tick } from "./play";
import { type Posed, posable, poseRow, standRow } from "./pose";

test("one clock: slow is a third, and a hidden window does not jump ahead", () => {
  expect(tick(2, 60, "normal")).toBeCloseTo(2.06);
  expect(tick(2, 60, "slow")).toBeCloseTo(2 + 0.06 * RATE.slow);
  expect(tick(2, 60_000, "normal")).toBeCloseTo(2.1);
  expect(tick(2, -5, "normal")).toBe(2);
});

test("the clock draws at every frame, and stops", () => {
  const asked: ((t: number) => void)[] = [];
  const cancelled: number[] = [];
  const clock = { current: 0 };
  let drawn = 0;
  const stop = run(clock, "slow", () => drawn++, { now: () => 1000, ask: (f) => asked.push(f), cancel: (id) => cancelled.push(id) });
  for (let k = 1; k <= 3; k++) asked[k - 1]!(1000 + k * 60);
  expect([drawn, asked.length]).toEqual([3, 4]);
  expect(clock.current).toBeCloseTo(0.06);
  stop();
  expect(cancelled).toEqual([4]);
});

test("before and now are at one moment of the clip, also when their lengths differ", () => {
  // the row runs at the now's speed: one number for both sides
  expect(moment(0.6, 1.2, 0.8)).toBeCloseTo(0.75);
  expect(moment(2.2, 1.2, 0.8)).toBeCloseTo(0.75); // it loops
  expect(moment(0.6, 1.2, null)).toBeCloseTo(0.5); // only the before moves
  expect(moment(5, null, null)).toBe(0);
  expect(lengths(1, 1.02)).toBeNull();
  expect(lengths(1, null)).toBeNull();
  expect(lengths(1.2, 0.8)).toEqual(["1.20 s", "0.80 s"]);
});

test("a picked clip plays where a model has it; the others keep theirs", () => {
  const { items } = SAMPLE_PRESENTATION;
  const m = (clips: string[], clip: string | null): PresentedItem => ({ name: "x", before: null, now: { file: "x", what: "x", clips }, clip });
  expect(allClips(items)).toEqual(["Walk", "Nod"]);
  expect(items.map((it) => clipOf(it, "Nod"))).toEqual(["Nod", "Nod", null]);
  expect(clipSaid(items, null)).toBe("Walk");
  const mixed = [m(["Walk", "Bark"], "Walk"), m(["Trot"], "Trot")];
  expect(mixed.map((it) => clipOf(it, "Bark"))).toEqual(["Bark", "Trot"]);
  expect(clipSaid(mixed, null)).toBeNull();
  // the picker says the pick; the row without it says what it plays
  expect(clipSaid(mixed, "Bark")).toBe("Bark");
  expect(mixed.map((it) => clipNotes(it, "Bark", "Bark"))).toEqual([[], ["Plays Trot"]]);
  // and a side that stands still beside a moving one says why
  const added = { ...m(["Walk", "Trot"], "Walk"), before: { file: "y", what: "y", clips: ["Walk"] } };
  expect(clipNotes(added, "Trot", "Trot")).toEqual(["Before has no Trot"]);
  expect(clipNotes({ ...added, now: added.before, before: added.now }, "Trot", "Trot")).toEqual(["Now has no Trot"]);
  expect(clipNotes(added, null, "Walk")).toEqual([]);
  expect(clipNotes(m([], null), "Trot", "Trot")).toEqual([]);
});

test("up to three rows fill the height; more scroll at that height", () => {
  expect(rowHeight(700, 1)).toBe(700);
  expect(rowHeight(700, 3) * 3 + 2 * ROW_GAP).toBeLessThanOrEqual(700);
  expect(rowHeight(700, 12)).toBe(rowHeight(700, 3));
  expect(rowHeight(0, 3)).toBeGreaterThan(100);
});

/** Is every point inside the tile, and how much of its height do they fill? */
function framed(points: Vec3[], cam: CameraState, aspect: number) {
  const c = new THREE.PerspectiveCamera(FOV, aspect, 0.001, 1000);
  const [az, el] = [(cam.az * Math.PI) / 180, (cam.el * Math.PI) / 180];
  c.position.set(Math.sin(az) * Math.cos(el), Math.sin(el), Math.cos(az) * Math.cos(el)).multiplyScalar(cam.dist).add(new THREE.Vector3(...cam.target));
  c.lookAt(new THREE.Vector3(...cam.target));
  c.updateMatrixWorld(true);
  const p = points.map((q) => new THREE.Vector3(...q).project(c));
  return Math.max(...p.map((v) => Math.max(Math.abs(v.x), Math.abs(v.y))));
}

test("one camera for models of any size: none is cropped from any side, and all are as close", () => {
  const long = (k: number): Vec3[] => [-1, 1].flatMap((x) => [0, 1].flatMap((y) => [-1, 1].map((z): Vec3 => [x * 0.2 * k, y * 1.2 * k, z * k])));
  for (const aspect of [0.6, 1, 2.8])
    for (const az of [0, 45, 68, 90, 200])
      for (const el of [-20, 10, 60]) {
        const shared = { ...SHARED_START, az, el };
        const [small, big] = [1, 40].map((k) => framed(long(k), sharedOn(shared, rings(long(k)), aspect), aspect));
        expect(small).toBeLessThan(1);
        expect(big).toBeCloseTo(small!, 4);
      }
  // zoom and pan are shares of each tile's own framing
  const fit = rings(long(1));
  const near = sharedOn({ ...SHARED_START, dist: 0.5, target: [0, 0.1, 0] }, fit, 1);
  const at = sharedOn(SHARED_START, fit, 1);
  expect(near.dist).toBeCloseTo(at.dist / 2);
  expect(near.target[1] - at.target[1]).toBeCloseTo(0.1 * at.dist);
});

/** GLTFLoader reads a texture through the page: here the model without its picture. */
async function load(glb: ArrayBuffer): Promise<Posed> {
  const { GLTFLoader } = await import("three/examples/jsm/loaders/GLTFLoader.js");
  const dv = new DataView(glb);
  const n = dv.getUint32(12, true);
  const j = JSON.parse(new TextDecoder().decode(new Uint8Array(glb, 20, n)));
  delete j.materials[0].pbrMetallicRoughness.baseColorTexture;
  delete j.textures;
  delete j.images;
  const text = new TextEncoder().encode(JSON.stringify(j).padEnd(n, " "));
  const b = glb.slice(0);
  new Uint8Array(b).set(text, 20);
  return posable(await new GLTFLoader().parseAsync(b, ""));
}

/** Where a corner of the skinned mesh is now. */
function corner(m: Posed, i: number): THREE.Vector3 {
  let mesh!: THREE.Mesh;
  m.prepared.model.traverse((o) => {
    if ((o as THREE.Mesh).isMesh) mesh = o as THREE.Mesh;
  });
  m.prepared.model.updateMatrixWorld(true);
  return mesh.getVertexPosition(i, new THREE.Vector3()).applyMatrix4(mesh.matrixWorld);
}

test("a skinned clip plays from the file's own keys, loops, and lets go when another is picked", async () => {
  const m = await load(SAMPLE_GLB.walker);
  expect([m.seconds("Walk"), m.seconds("Nod"), m.seconds("Trot"), m.seconds(null)]).toEqual([1, expect.closeTo(1.6, 5), null, null]);
  const foot = 4 * 36; // the first leg's first corner: its foot
  const rest = corner(m, foot);
  m.pose("Walk", 0.25);
  const swung = corner(m, foot);
  expect(swung.distanceTo(rest)).toBeGreaterThan(0.2);
  // LINEAR keys: half way in time is half way in angle
  const hip = new THREE.Vector3(rest.x, 0.66, 0.22);
  const turn = (v: THREE.Vector3) => Math.atan2(v.z - hip.z, hip.y - v.y);
  m.pose("Walk", 0.125);
  expect(turn(corner(m, foot)) - turn(rest)).toBeCloseTo((turn(swung) - turn(rest)) / 2, 2);
  m.pose("Walk", 0.75);
  expect(turn(corner(m, foot)) - turn(rest)).toBeCloseTo(-(turn(swung) - turn(rest)), 4);
  m.pose("Nod", 0.25);
  expect(corner(m, foot).distanceTo(rest)).toBeLessThan(1e-5);
  m.pose("Walk", 0.25);
  m.pose(null, 0.25);
  expect(corner(m, foot).distanceTo(rest)).toBeLessThan(1e-5);
});

test("a row's before and now take one pose, whatever their lengths", async () => {
  const [before, now, alone] = [await load(SAMPLE_GLB.walkerOld), await load(SAMPLE_GLB.walker), await load(SAMPLE_GLB.walker)];
  const at: number[][] = [];
  const spy = (m: Posed, seconds: number): Posed => ({ ...m, seconds: () => seconds, pose: (c, x) => (at.push([x]), m.pose(c, x)) });
  poseRow(spy(before, 1.2), spy(now, 0.8), "Walk", 0.6);
  expect(at.map(([x]) => x)).toEqual([expect.closeTo(0.75), expect.closeTo(0.75)]);
  poseRow(null, alone, "Walk", 0.75);
  expect(corner(now, 4 * 36).distanceTo(corner(alone, 4 * 36))).toBeLessThan(1e-5);
  // a clip moves a skinned mesh out of its own bounds: it is never culled by them
  now.prepared.model.traverse((o) => (o as THREE.SkinnedMesh).isSkinnedMesh && expect(o.frustumCulled).toBe(false));
});

test("a row stands before and now by one offset, and frames every moment of the clip", async () => {
  const [before, now] = [await load(SAMPLE_GLB.walkerOld), await load(SAMPLE_GLB.walker)];
  const { fit, floor } = standRow([{ m: before, clip: "Walk" }, { m: now, clip: "Walk" }]);
  expect(before.prepared.model.position.toArray()).toEqual(now.prepared.model.position.toArray());
  expect(floor).toBeGreaterThan(1);
  const cam = sharedOn({ ...SHARED_START, az: 90 }, fit, 2.4);
  for (const m of [before, now])
    for (let k = 0; k < 16; k++) {
      m.pose("Walk", k / 16);
      const all = Array.from({ length: 8 * 36 }, (_, i) => corner(m, i).toArray() as Vec3);
      expect(framed(all, cam, 2.4)).toBeLessThan(1);
      expect(Math.min(...all.map((p) => p[1]))).toBeGreaterThan(-0.01);
    }
  // standing it again changes nothing
  const again = standRow([{ m: before, clip: "Walk" }, { m: now, clip: "Walk" }]);
  expect(again.floor).toBeCloseTo(floor, 6);
});
