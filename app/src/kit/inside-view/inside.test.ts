import { expect, test } from "bun:test";
import * as THREE from "three";
import type { GLTF } from "three/examples/jsm/loaders/GLTFLoader.js";
import { SAMPLE_GLB, untextured } from "../../lab/sampleMeshes";
import { posable } from "../presentation/pose";
import { parseGlb, type Prepared, prepareModel } from "../psx-viewport/prepare";
import { halfSkin } from "./cut";

const read = (k: "walker" | "walkerInside") => parseGlb(untextured(SAMPLE_GLB[k]));
const seen = (p: Prepared) => p.held.filter((h) => h.mesh.visible).map((h) => h.mesh);
const names = (p: Prepared) => seen(p).map((m) => m.name.split("_")[0] || "skin");
/** How far a mesh reaches across the model, on x. */
const reach = (m: THREE.Mesh) => {
  m.geometry.computeBoundingBox();
  return [m.geometry.boundingBox!.min.x, m.geometry.boundingBox!.max.x];
};

test("a file with inside parts shows its skin, and counts that alone, until asked", async () => {
  const [plain, both] = [prepareModel(await read("walker")), prepareModel(await read("walkerInside"))];
  expect(plain.inside).toBeNull();
  expect(both.triangles).toBe(plain.triangles);
  expect(both.height).toBeCloseTo(plain.height, 6);
  expect(seen(both).length).toBe(1);
  // the cut faces of D64 are for a game that takes a limb off
  expect(both.held.some((h) => /^(cap|skin)_/.test(h.mesh.name))).toBe(false);
  both.inside!.show("inside");
  expect(names(both)).toEqual(["inside", "inside", "inside", "inside"]);
  both.inside!.show("skin");
  expect(seen(both).length).toBe(1);
});

test("Half keeps the skin of the model's right side, its back faces dark, and every part under it", async () => {
  const p = prepareModel(await read("walkerInside"));
  const whole = seen(p)[0]!;
  p.inside!.show("half");
  const shown = seen(p);
  expect(shown.length).toBe(4 + 2);
  const [skin, back] = shown.filter((m) => !m.name.startsWith("inside_")) as [THREE.Mesh, THREE.Mesh];
  // it faces +z, so its right is -x
  const [lo, hi] = reach(whole);
  expect(reach(skin)[0]).toBeCloseTo(lo!, 6);
  expect(reach(skin)[1]).toBeCloseTo((lo! + hi!) / 2, 6);
  expect(skin.material).toBe(whole.material);
  expect((back.material as THREE.MeshStandardMaterial).color.r).toBeCloseTo(0.12);
  const [a, b] = [skin, back].map((m) => {
    const at = (i: number) => new THREE.Vector3().fromBufferAttribute(m.geometry.attributes.position as THREE.BufferAttribute, m.geometry.index ? m.geometry.index.getX(i) : i);
    return new THREE.Triangle(at(0), at(1), at(2)).getNormal(new THREE.Vector3());
  });
  expect(a!.dot(b!)).toBeCloseTo(-1);
  // asked again, it is not cut again
  const n = p.held.length;
  p.inside!.show("skin");
  p.inside!.show("half");
  expect(p.held.length).toBe(n);
  // nothing shown twice as a model's own triangles
  expect(p.triangles).toBe(whole.geometry.attributes.position!.count / 3);
});

test("a half first cut while the stage draws grey or normals keeps the skin's own material and picture", async () => {
  const p = prepareModel(await read("walkerInside"));
  const own = seen(p)[0]!.material as THREE.MeshStandardMaterial;
  own.map = new THREE.Texture();
  const n = p.held.length;
  for (const h of p.held) h.mesh.material = new THREE.MeshNormalMaterial();
  p.inside!.show("half");
  const [skin, back] = p.held.slice(n).map((h) => h.lit as THREE.MeshStandardMaterial);
  expect(skin).toBe(own);
  expect(back!.map).toBe(own.map);
});

test("the right side goes with the way the model faces", async () => {
  const { scene } = await read("walker");
  const g = (scene.getObjectByProperty("isMesh", true) as THREE.Mesh).geometry;
  const box = (front?: "+z" | "-z" | "+x" | "-x") => new THREE.Box3().setFromBufferAttribute(halfSkin(g, front)!.attributes.position as THREE.BufferAttribute);
  expect(box()).toEqual(box("+z"));
  expect(box("+z").max.x).toBeCloseTo(0, 6);
  expect(box("-z").min.x).toBeCloseTo(0, 6);
  // facing +x its left is -z
  const [all, mid] = [new THREE.Box3().setFromBufferAttribute(g.attributes.position as THREE.BufferAttribute), new THREE.Vector3()];
  all.getCenter(mid);
  expect([box("+x").min.z, box("+x").max.z]).toEqual([expect.closeTo(mid.z, 6), expect.closeTo(all.max.z, 6)]);
  expect([box("-x").min.z, box("-x").max.z]).toEqual([expect.closeTo(all.min.z, 6), expect.closeTo(mid.z, 6)]);
});

test("the cut goes with the clip: its corners stay on the skin", async () => {
  const g = await read("walkerInside");
  const m = posable(g);
  const whole = seen(m.prepared)[0]!;
  m.prepared.inside!.show("half");
  const skin = seen(m.prepared).find((x) => !x.name.startsWith("inside_"))!;
  m.pose("Walk", 0.25);
  g.scene.updateMatrixWorld(true);
  const all = (x: THREE.Mesh) => Array.from({ length: x.geometry.attributes.position!.count }, (_, i) => x.getVertexPosition(i, new THREE.Vector3()));
  const [on, off] = [all(whole), all(skin)];
  const tris = Array.from({ length: on.length / 3 }, (_, t) => new THREE.Triangle(on[t * 3], on[t * 3 + 1], on[t * 3 + 2]));
  const far = (p: THREE.Vector3) => Math.min(...tris.map((t) => t.closestPointToPoint(p, new THREE.Vector3()).distanceTo(p)));
  expect(Math.max(...off.map(far))).toBeLessThan(1e-6);
  // and it did move
  const rest = skin.geometry.attributes.position!;
  expect(Math.max(...off.map((p, i) => p.distanceTo(new THREE.Vector3(rest.getX(i), rest.getY(i), rest.getZ(i)))))).toBeGreaterThan(0.1);
});

test("a corner on the cut follows the bones of both ends, four at most; what the cut leaves hanging is not kept", () => {
  const g = new THREE.BufferGeometry();
  // one long piece across the middle that comes back over it with its tip
  const at = [[-1, 0, 0], [1, 0, 0], [-1, 1, 0], [1, 0, 0], [1, 2, 0], [0.5, 2, 0], [1, 2, 0], [-0.1, 2.2, 0], [0.5, 2, 0]];
  g.setAttribute("position", new THREE.Float32BufferAttribute(at.flat(), 3));
  g.setAttribute("skinIndex", new THREE.Uint16BufferAttribute(at.flatMap((_, i) => (i === 1 ? [4, 5, 6, 7] : [0, 1, 2, 3])), 4));
  g.setAttribute("skinWeight", new THREE.Float32BufferAttribute(at.flatMap((_, i) => (i === 1 ? [0.7, 0.1, 0.1, 0.1] : [0.6, 0.2, 0.1, 0.1])), 4));
  const h = halfSkin(g)!;
  const p = h.attributes.position!;
  expect(p.count).toBe(6);
  expect(Math.max(...Array.from({ length: 6 }, (_, i) => p.getY(i)))).toBeLessThan(1.01);
  const i = Array.from({ length: 6 }, (_, k) => k).find((k) => p.getX(k) === 0 && p.getY(k) === 0)!;
  const of = (n: string) => [0, 1, 2, 3].map((k) => h.attributes[n]!.getComponent(i, k));
  expect(of("skinIndex").slice(0, 3)).toEqual([4, 0, 1]);
  expect(of("skinWeight").reduce((a, b) => a + b)).toBeCloseTo(1, 6);
});

test("a picture an edit session presents (half open, apart, the parts alone) is shown as it is", () => {
  const box = (name: string, from: number, to: number) => {
    const m = new THREE.Mesh(new THREE.BoxGeometry(to - from, 1, 1).translate((from + to) / 2, 0, 0), new THREE.MeshStandardMaterial());
    return Object.assign(m, { name, userData: /^(inside|skin|cap)_/.test(name) ? { region: "body" } : {} });
  };
  const ready = (...meshes: THREE.Mesh[]) => prepareModel({ scene: new THREE.Group().add(...meshes), parser: { json: { materials: [{}] } } } as unknown as GLTF);
  const parts = () => box("inside_body_bone", -0.9, 0.9);
  const files = [ready(box("dog", -1, 0), parts(), box("back_side", -1, 0)), ready(box("skin_body", -1, 1), box("cap_neck_body", 0, 0.1), parts()), ready(parts(), box("inside_head_bone", 0, 1))];
  expect(files.map((p) => p.inside)).toEqual([null, null, null]);
  expect(files.map((p) => seen(p).length)).toEqual([3, 3, 2]);
  // the skin keeps the name the opened file gave it
  for (const name of ["dog", "skin_dog", "cap_red", "inside_out"]) {
    const p = ready(Object.assign(box(name, -1, 1), { userData: {} }), parts(), box("skin_body", -1, 1));
    expect([name, p.inside != null, seen(p).map((m) => m.name)]).toEqual([name, true, [name]]);
  }
});
