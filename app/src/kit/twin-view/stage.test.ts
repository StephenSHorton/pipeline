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

test("the row: real heights on one floor, and the end of it is as big as the middle", () => {
  const { s } = stage();
  const el = { clientWidth: 1400, clientHeight: 600, getBoundingClientRect: () => ({ left: 0, top: 0, width: 1400, height: 600 }) };
  Object.assign(s, { floorKind: "plane", startView: { az: 0, el: 8 }, camera: new THREE.OrthographicCamera(), host: el, row: [] });
  const raw = s as unknown as { slots: { el: unknown; pivot: THREE.Group; items: { holder: THREE.Group }[] }[] };
  raw.slots[0]!.el = el;
  // a metre-high box whose feet are at -0.5, as `model` makes it
  const box = () => ({ ...model(), minY: -0.5, height: 1 });
  const px = (i: number) => {
    const x = s.pieceXs()[i]!;
    const h = new THREE.Box3().setFromObject(raw.slots[0]!.items[i]!.holder);
    return { foot: s.project(0, [x, 0, 0])!.y, tall: s.project(0, [x, 0, 0])!.y - s.project(0, [x, h.max.y, 0])!.y, at: h.min.y, high: h.max.y };
  };
  s.setRow([box(), box(), box(), box()], [1.9, 0.45, null, 1.9], -50);
  raw.slots[0]!.pivot.updateMatrixWorld(true);
  const l = [0, 1, 2, 3].map(px);
  expect(l.every((p) => Math.abs(p.at) < 1e-9)).toBe(true); // feet on the floor
  expect(l.map((p) => Number(p.high.toFixed(3)))).toEqual([1.9, 0.45, 1, 1.9]);
  expect(new Set(l.map((p) => p.foot.toFixed(3))).size).toBe(1);
  expect(l[0]!.tall).toBeCloseTo(l[3]!.tall, 6);
  expect(l[0]!.tall / l[1]!.tall).toBeCloseTo(1.9 / 0.45, 6);
  // closer, and seen from the side: still one scale
  s.gesture({ kind: "zoom", deltaY: -300 }, 600);
  s.gesture({ kind: "orbit", dx: 120, dy: 0 }, 600);
  expect(px(0).tall).toBeCloseTo(px(3).tall, 6);
  // where the person looked stays when only the view's size changes, and a new height shows the whole row again
  const at = s.camState;
  s.frameRow();
  expect(s.camState).toBe(at);
  s.sizeRow([3, 0.45, null, 1.9]);
  expect(s.camState.az).toBe(0);
});
