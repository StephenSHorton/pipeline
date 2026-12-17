import { expect, test } from "bun:test";
import * as THREE from "three";
import type { Prepared } from "../psx-viewport/prepare";
import { PsxStage } from "./stage";

const model = () => {
  const m = new THREE.Group();
  m.add(new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1)));
  return { model: m, held: [], wires: [], minY: 0, sphere: new THREE.Sphere(new THREE.Vector3(), 1) } as unknown as Prepared;
};

/** The stage without its renderer: everything but drawing. */
function stage() {
  const s = Object.create(PsxStage.prototype);
  let asked = 0;
  Object.assign(s, { floorKind: "grid", startView: { az: 30, el: 15 }, shade: { look: "colour", wire: false, normals: false }, light: 35, camera: new THREE.PerspectiveCamera(), requestRender: () => asked++ });
  s.slots = [s.makeSlot(), s.makeSlot()];
  return { s: s as PsxStage, floors: () => s.slots.map((x: { floor: THREE.Object3D }) => x.floor.visible) as boolean[], asked: () => asked };
}

test("a tile that loses its model loses its floor, also when both do", () => {
  const { s, floors, asked } = stage();
  s.setModels(0, [model()]);
  s.setModels(1, [model()]);
  s.frameAll();
  expect(floors()).toEqual([true, true]);
  s.setModels(1, []);
  s.frameAll({ keep: true });
  expect(floors()).toEqual([true, false]);
  s.setModels(0, []);
  const n = asked();
  s.frameAll({ keep: true });
  expect(floors()).toEqual([false, false]);
  expect(asked()).toBeGreaterThan(n);
});
