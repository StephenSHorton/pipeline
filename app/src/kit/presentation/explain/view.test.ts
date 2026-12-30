// The 3D's rules without a picture (docs/decisions.md D79): where the skin is, what a mark reaches, what the brush keeps,
// how the camera flies. What it looks like is looked at in a browser.
import { expect, test } from "bun:test";
import held from "../../../../../stages/edit/tests/explain_rules.json";
import * as THREE from "three";
import type { Place, Spot } from "../../../api/contract";
import { SAMPLE_GLB, untextured } from "../../../lab/sampleMeshes";
import { halfSkin } from "../../inside-view/cut";
import { parseGlb } from "../../psx-viewport/prepare";
import { rings, SHARED_START, type Vec3 } from "../../twin-view/camera";
import { posable } from "../pose";
import { Brush, thinned } from "./brush";
import { around, facing, lookingAt, onTheWay, seenFrom, zoomFor } from "./flight";
import { between, Heat, table } from "./heat";
import { Joined, listsOf, reachOf } from "./paint";
import { HOLDS, paintUniforms, takePaint } from "./patch";
import { LIMITS, paintAt } from "./rules";
import { jointsOf, trailsOf } from "./skeleton";
import { readySkin, REST, sizeOf, TRIANGLE } from "./skin";
import { type On, Surface } from "./surface";
import type { Paint, Painted } from "./types";

const walker = async (name: "walker" | "walkerInside" = "walkerInside") => {
  const g = await parseGlb(untextured(SAMPLE_GLB[name]));
  const skin = readySkin(g.scene);
  return { g, skin };
};
const near = (a: readonly number[], b: readonly number[], by = 1e-4) => a.forEach((v, i) => expect(Math.abs(v - b[i]!)).toBeLessThan(by));
/** A square of two triangles facing +z, and what `readySkin` makes of it. */
const square = (z = 0, side = 1) => {
  const g = new THREE.PlaneGeometry(side, side);
  g.translate(0, 0, z);
  const scene = new THREE.Group().add(new THREE.Mesh(g, new THREE.MeshStandardMaterial()));
  return { scene, skin: readySkin(scene) };
};

test("each corner knows its triangle and its place at rest, also in the half that is cut", async () => {
  const { skin } = await walker();
  const g = skin.meshes[0]!.geometry;
  expect(g.index).toBeNull();
  expect(skin.triangles).toBe(96);
  expect(Array.from(g.attributes[TRIANGLE]!.array)).toEqual(Array.from({ length: 96 * 3 }, (_, i) => Math.floor(i / 3)));
  near(Array.from(g.attributes[REST]!.array), Array.from(skin.rest));
  const half = halfSkin(g)!;
  const [no, at] = [half.attributes[TRIANGLE]!, half.attributes[REST]!];
  for (let i = 0; i < no.count; i += 3) {
    const t = no.getX(i);
    expect(Number.isInteger(t) && no.getX(i + 1) === t && no.getX(i + 2) === t).toBe(true);
    // the cut corner lies on the triangle it says
    const tri = new THREE.Triangle(...([0, 3, 6].map((k) => new THREE.Vector3().fromArray(skin.rest, t * 9 + k)) as [THREE.Vector3, THREE.Vector3, THREE.Vector3]));
    const p = new THREE.Vector3().fromBufferAttribute(at, i);
    expect(tri.closestPointToPoint(p, new THREE.Vector3()).distanceTo(p)).toBeLessThan(1e-4);
  }
});

test("two nodes on one geometry have numbers of their own", () => {
  const g = new THREE.PlaneGeometry(1, 1);
  const m = new THREE.MeshStandardMaterial();
  const b = new THREE.Mesh(g, m);
  b.position.x = 5;
  const skin = readySkin(new THREE.Group().add(new THREE.Mesh(g, m), b));
  expect(skin.triangles).toBe(4);
  expect([...new Set(skin.meshes.flatMap((x) => Array.from(x.geometry.attributes[TRIANGLE]!.array)))]).toEqual([0, 1, 2, 3]);
  expect(skin.rest[2 * 9]! - skin.rest[0]!).toBe(5);
  expect(skin.meshes[0]!.material).toBe(skin.meshes[1]!.material);
  expect(skin.meshes[0]!.material).not.toBe(m);
});

test("what lies flat is measured by its longest side", () => {
  const box = (x: number, y: number, z: number) => new THREE.Box3(new THREE.Vector3(), new THREE.Vector3(x, y, z));
  expect([sizeOf(box(1, 2, 3)), sizeOf(box(4, 0.1, 1)), sizeOf(box(1, 0.1, 1)), sizeOf(box(0, 0, 0)), sizeOf(new THREE.Box3())]).toEqual([2, 4, 0.1, 1, 1]);
});

test("the followed skin is where three.js draws it, and a press on it is a place at rest", async () => {
  const { g, skin } = await walker();
  const m = posable(g);
  g.scene.position.set(0.3, 0.1, -0.2); // as a row stands it
  const mesh = skin.meshes[0]!;
  const s = new Surface(mesh);
  const v = new THREE.Vector3();
  let moved = 0;
  for (const [stamp, at] of [0, 0.3, 0.8].entries()) {
    m.pose("Walk", at);
    g.scene.updateMatrixWorld(true);
    s.follow(stamp);
    for (let t = 0; t < 96; t += 5) {
      mesh.getVertexPosition(t * 3, v).applyMatrix4(mesh.matrixWorld);
      near(s.posedAt({ tri: t, share: [1, 0, 0] }), v.toArray());
      moved = Math.max(moved, v.distanceTo(new THREE.Vector3(...s.restAt({ tri: t, share: [1, 0, 0] })).add(g.scene.position)));
    }
  }
  expect(moved).toBeGreaterThan(0.02);
  // through the middle of a triangle, from straight before it
  const on: On = { tri: 13, share: [0.2, 0.3, 0.5] };
  const [p, n] = [s.posedAt(on), new THREE.Vector3(...s.normal(13)).normalize()];
  const eye = new THREE.Vector3(...p).addScaledVector(n, 0.01).toArray() as Place;
  const hit = s.meet(eye, n.clone().negate().toArray() as Place)!;
  expect(hit.tri).toBe(13);
  near(s.restAt(hit), s.restAt(on));
  expect(hit.far).toBeCloseTo(0.01, 4);
  expect(s.meet(eye, n.toArray() as Place, 0.001)).toBeNull();
  const back = s.nearest(s.restAt(on))!;
  expect(back.far).toBeLessThan(1e-5);
  near(s.restAt(back), s.restAt(on));
});

test("a triangle is given just the spots that reach it, and one is enough where it is whole paint", () => {
  const { skin } = square();
  const joined = new Joined(skin.rest);
  const spot = (x: number, y: number, r: number): Spot => ({ at: [x, y, 0], r });
  // across the middle of the edge from the outside; over all; beside it
  expect(reachOf([spot(-0.7, 0, 0.25), spot(0, 0, 9), spot(3, 0, 1)], joined).spots).toEqual([[1], [1]]);
  expect(reachOf([spot(-0.7, 0, 0.25)], joined).tris).toHaveLength(1);
  expect(reachOf([spot(0, 0, 0.8), spot(0.1, 0, 0.8)], joined).spots).toEqual([[0, 1], [0, 1]]);
  // every pixel's paint from its own list is the paint from all spots
  const spots = Array.from({ length: 12 }, (_, i) => spot(Math.sin(i) * 0.5, Math.cos(i * 2) * 0.5, 0.1 + (i % 4) * 0.12));
  const { tris, spots: lists } = reachOf(spots, joined);
  const s = new Surface(skin.meshes[0]!);
  for (let k = 0; k < 200; k++) {
    const [a, b] = [((k * 37) % 100) / 100, ((k * 61) % 100) / 100];
    const share: On["share"] = a + b > 1 ? [a + b - 1, 1 - a, 1 - b] : [1 - a - b, a, b];
    const p = s.restAt({ tri: k % 2, share });
    const e = (l: Spot[]) => Math.max(0, ...l.map((q) => paintAt(Math.hypot(p[0] - q.at[0], p[1] - q.at[1], p[2] - q.at[2]) / q.r)));
    expect(e((lists[tris.indexOf(k % 2)] ?? []).map((i) => spots[i]!))).toBeCloseTo(e(spots), 6);
  }
});

test("a spot paints the skin that hangs together with it, never the other leg", async () => {
  const joined = new Joined(new Float32Array(held.reach.corners));
  for (const { tris, ...s } of held.reach.spots) expect(reachOf([s as unknown as Spot], joined).tris).toEqual(tris);
  // a box is one piece; the walker's leg beside another is not painted from it, however large the brush
  const { skin } = await walker();
  const legs = new Joined(skin.rest);
  const boxes = new Set(reachOf([{ at: [0.13, 0.4, 0.28], r: 0.2 }], legs).tris.map((t) => Math.floor(t / 12)));
  expect([boxes.has(4), boxes.has(5)]).toEqual([false, true]);
  expect(legs.paints({ at: [0.13, 0.4, 0.28], r: 0.2 }, 4 * 12)).toBe(false);
});

test("the marks' lists say whose paint it is, and the open one stands out", () => {
  const { skin } = square();
  const joined = new Joined(skin.rest);
  const mark = (key: string, who: Paint["who"]): Paint => ({ key, n: 1, who, side: "both", spots: [{ at: [0, 0, 0], r: 2 }] });
  const marks = [mark("a", "agent"), mark("b", "person")].map((paint) => ({ paint, reach: reachOf(paint.spots, joined) }));
  const l = listsOf(marks, skin.triangles, "b");
  expect(Array.from(l.head)).toEqual([0, 2, 2, 2]);
  expect(Array.from(l.list)).toEqual([0, 1, 0, 1]);
  expect(Array.from(l.spots)).toEqual([0, 0, 0, 2, 0, 0.5, 0, 0, 0, 0, 0, 2, 1, 1, 0, 0]);
  expect(listsOf(marks, 2, null).spots[5]).toBe(1);
  expect(listsOf([], 2, null).list).toHaveLength(0);
});

test("heat between two moments, and none of a file that is not this skin's", () => {
  expect(between(0.25, 8, false, "stretch")).toEqual({ a: 2, b: 3, mix: 0 });
  expect(between(0.3125, 8, false, "stretch")).toEqual({ a: 2, b: 3, mix: 0.5 });
  expect(between(0.95, 8, false, "moved")).toEqual({ a: 7, b: 7, mix: 0 });
  expect(between(0.3, 8, true, "moved")).toEqual({ a: 8, b: 8, mix: 0 });
  expect(between(0.3125, 8, false, "twitch")).toEqual({ a: 2, b: 2, mix: 0 });
  expect(between(0, 1, false, "moved")).toEqual({ a: 0, b: 0, mix: 0 });
  const file = new ArrayBuffer(32 + 4);
  const v = new DataView(file);
  v.setUint32(0, 0x50484541);
  [1, 2, 1, 1].forEach((n, i) => v.setUint32(4 + i * 4, n, true));
  v.setUint8(20, 2);
  const of = (triangles: number, b: ArrayBuffer) => {
    const h = new Heat(triangles);
    h.set(b);
    return [!!h.picture("moved"), !!h.picture("stretch")];
  };
  expect([of(2, file), of(3, file), of(2, new ArrayBuffer(3))]).toEqual([[true, false], [false, false], [false, false]]);
  const t = table(new Uint8Array(5000).fill(7), 1).image as { width: number; height: number; data: Uint8Array };
  expect([t.width, t.height, t.data[4999], t.data[5000]]).toEqual([2048, 3, 7, 0]);
});

test("the material takes paint only while it is on, on what the prepared material was already", () => {
  for (const [kind, held] of Object.entries(HOLDS)) for (const h of held) expect(THREE.ShaderLib.standard![`${kind}Shader` as "vertexShader"]).toContain(h);
  const m = new THREE.MeshStandardMaterial();
  m.onBeforeCompile = (s) => void (s.fragmentShader = `// studio\n${s.fragmentShader}`);
  m.customProgramCacheKey = () => "studio";
  const u = paintUniforms();
  // nothing is on before anybody asks: a Vector4 begins with a radius of 1
  expect([u.xpRing.value.w, u.xpHot.value, u.xpMarked.value, u.xpWire.value]).toEqual([0, false, false, false]);
  const on = takePaint([m], u);
  const compile = () => {
    const s = { uniforms: {} as Record<string, unknown>, vertexShader: THREE.ShaderLib.standard!.vertexShader, fragmentShader: THREE.ShaderLib.standard!.fragmentShader };
    m.onBeforeCompile(s as never, null as never);
    return s;
  };
  const off = compile();
  expect([m.customProgramCacheKey(), off.vertexShader, off.fragmentShader]).toEqual(["studio", THREE.ShaderLib.standard!.vertexShader, `// studio\n${THREE.ShaderLib.standard!.fragmentShader}`]);
  // three.js goes back to a program with the uniforms it was last given
  expect(off.uniforms.xpHot).toBe(u.xpHot);
  const version = m.version;
  on(true);
  on(true);
  expect(m.version).toBe(version + 1);
  expect(m.customProgramCacheKey()).toBe("studio painted");
  expect(compile().fragmentShader).toContain("xpAt( xpHeat");
});

test("the brush: a spot each half radius, only on the skin, one row at a time, undone by strokes", () => {
  // a skin ten wide in tiles 100 pixels wide; nothing under y 50
  const kept: { wet: Painted | null } = { wet: null };
  let told = 0;
  const b = new Brush({ placeAt: (_, x, y) => (x < 0 || x > 100 || y > 50 ? null : [x / 10, y / 10, 0]), size: () => 10, wet: (p) => (kept.wet = p), ring: () => {} });
  b.onChange = () => told++;
  b.size = 0.1;
  expect(b.start(3, 10, 80)).toBe(false);
  expect(b.painted()).toBeNull();
  expect(b.start(3, 10, 10)).toBe(true);
  b.move(3, 60, 10); // one quick move
  b.move(3, 150, 10); // off the skin
  b.move(3, 20, 10); // and back over it
  expect(told).toBe(0);
  b.end();
  const [one] = [b.painted()!];
  expect([one.row, one.side, told]).toEqual([1, "now", 1]);
  const xs = one.spots.map((s) => s.at[0]).sort((p, q) => p - q);
  expect(xs[0]).toBe(1);
  xs.slice(1).forEach((x, i) => {
    expect(x - xs[i]!).toBeGreaterThanOrEqual(0.5 - 1e-9);
    expect(x - xs[i]!).toBeLessThan(1);
  });
  expect(one.spots.every((s) => s.r === 1)).toBe(true);
  expect(b.start(0, 10, 10)).toBe(false); // another row
  expect(b.start(2, 10, 40)).toBe(true); // the row's other side
  b.end();
  expect(b.painted()!.side).toBe("both");
  b.undo();
  expect(b.painted()).toEqual(one);
  expect(kept.wet).toEqual(one);
  b.clear();
  expect([b.painted(), kept.wet, told]).toEqual([null, null, 4]);
  // what is sent goes; a stroke begun meanwhile stays
  b.start(3, 10, 10);
  b.end();
  const sent = b.held();
  b.start(3, 80, 10);
  b.clear(sent);
  b.end();
  expect(b.painted()!.spots.map((s) => s.at[0])).toEqual([8]);
  b.clear();
  b.size = 9;
  expect(b.size).toBe(0.25);
});

test("too much paint is thinned from its oldest strokes on, evenly", () => {
  const stroke = (n: number, y: number) => ({ spots: Array.from({ length: n }, (_, i): Spot => ({ at: [i, y, 0], r: 1 })) });
  const few = [stroke(5, 0), stroke(5, 1)];
  expect(thinned(few, 64)).toEqual(few.flatMap((s) => s.spots));
  const out = thinned([stroke(40, 0), stroke(40, 1)], 64);
  expect(out).toHaveLength(64);
  expect(out.filter((s) => s.at[1] === 1)).toHaveLength(40);
  const old = out.filter((s) => s.at[1] === 0).map((s) => s.at[0]);
  expect([old[0], old.at(-1)]).toEqual([0, 39]);
  expect(Math.max(...old.slice(1).map((x, i) => x - old[i]!))).toBeLessThanOrEqual(2);
  for (const l of [[stroke(500, 0)], [stroke(200, 0), stroke(3, 1), stroke(90, 2)], Array.from({ length: 100 }, (_, i) => stroke(1 + (i % 3), i))]) expect(thinned(l, LIMITS.spots)).toHaveLength(LIMITS.spots);
});

test("a flight ends with the place in the middle of the tile, whatever its shape", () => {
  const fit = rings([[-1, 0, -2], [1, 2, 2]] as Vec3[]);
  const p: Vec3 = [0.4, 1.2, 1.1];
  for (const aspect of [0.7, 1, 2.4]) {
    const view = { az: 120, el: 20, zoom: 3 };
    const shared = lookingAt(p, view, fit, aspect);
    expect([shared.az, shared.el, shared.dist]).toEqual([120, 20, 1 / 3]);
    near(seenFrom(shared, fit, aspect).target, p, 1e-9);
    expect(zoomFor(0.4, view, fit, aspect)).toBeGreaterThan(zoomFor(0.8, view, fit, aspect));
    expect([zoomFor(1e-9, view, fit, aspect), zoomFor(1e9, view, fit, aspect)]).toEqual([4, 1.2]);
  }
  expect(onTheWay(SHARED_START, { ...SHARED_START, az: -170, dist: 0.25 }, 0)).toEqual(SHARED_START);
  // the short way, over the back, and halfway near is the even step between
  const half = onTheWay({ ...SHARED_START, az: 170 }, { ...SHARED_START, az: -170, dist: 0.25 }, 0.5);
  expect(Math.abs(half.az)).toBeCloseTo(180);
  expect(half.dist).toBeCloseTo(0.5);
  expect(facing([1, 0, 0])).toEqual({ az: 90, el: 0 });
  expect([facing([0, -5, 0]).el, facing([0, 5, 0]).el]).toEqual([-20, 60]);
  expect(around({ az: 10, el: 5 })[0]).toEqual({ az: 10, el: 5 });
  expect(around({ az: 0, el: 60 }).every((v) => v.el >= -20 && v.el <= 60)).toBe(true);
});

test("feet are the last bones that come near the floor; a body with none shows what travels most", async () => {
  const { g, skin } = await walker();
  const joints = jointsOf(g.scene, skin, g.animations);
  expect(joints.length).toBeGreaterThan(4);
  expect(joints.filter((j) => j.tip).length).toBeGreaterThan(3);
  expect(joints.every((j) => j.parent == null || !joints[j.parent]!.tip)).toBe(true);
  const way = (y: number, far: number) => [0, 1, 2].map((k) => new THREE.Vector3(k * far, y, 0));
  expect(trailsOf([way(0.05, 1), way(0.9, 3), way(0.1, 0), way(0, 0.4)], 0, 1)).toEqual([0, 3]);
  expect(trailsOf([1, 5, 2, 4, 3].map((f) => way(1, f)), 0, 1)).toEqual([1, 3, 4, 2]);
});
