// A model's skin made ready to be painted (docs/decisions.md D79): every triangle knows its number and every corner its
// place at rest, so heat, marks and picks speak of one skin in any pose, also of the half the Half view cuts from it.
import * as THREE from "three";
import { numbered, skinOf } from "./order";

/** The attributes the painted material reads (patch.ts), and what `halfSkin` carries over to its cut. */
export const REST = "xpRest";
export const TRIANGLE = "xpTriangle";

export type Skin = {
  meshes: THREE.Mesh[];
  triangles: number;
  /** Rest space, nine numbers a triangle, in the heat file's order. */
  rest: Float32Array;
  /** 100% of every percentage: its height at rest, or its longest side when it lies flat. */
  size: number;
  /** The lowest place at rest. */
  floor: number;
};

/** Call on a scene as it was parsed: before `prepareModel`, before its first pose, before anything moves it. */
export function readySkin(scene: THREE.Object3D): Skin {
  scene.updateMatrixWorld(true);
  const meshes = skinOf(scene);
  const { starts, count } = numbered(meshes);
  const rest = new Float32Array(count * 9);
  const box = new THREE.Box3();
  const v = new THREE.Vector3();
  const skeletons = new Set<THREE.Skeleton>();
  const lit = new Map<THREE.Material, THREE.Material>();
  const own = (m: THREE.Material) => lit.get(m) ?? lit.set(m, m.clone()).get(m)!;
  meshes.forEach((m, i) => {
    const s = (m as THREE.SkinnedMesh).skeleton;
    if (s && !skeletons.has(s)) {
      s.update();
      skeletons.add(s);
    }
    // a mesh of its own: two nodes may stand on one geometry, and a corner two triangles share can carry no number
    const from = m.geometry;
    const g = from.index ? from.toNonIndexed() : from.clone();
    m.geometry = g;
    const n = g.attributes.position!.count;
    const [at, no] = [new Float32Array(n * 3), new Float32Array(n)];
    for (let k = 0; k < n; k++) {
      m.getVertexPosition(k, v).applyMatrix4(m.matrixWorld);
      box.expandByPoint(v);
      v.toArray(at, k * 3);
      no[k] = starts[i]! + Math.floor(k / 3);
    }
    rest.set(at, starts[i]! * 9);
    g.setAttribute(REST, new THREE.BufferAttribute(at, 3));
    g.setAttribute(TRIANGLE, new THREE.BufferAttribute(no, 1));
    // the parts inside may be made of the same material: paint is the skin's alone
    m.material = Array.isArray(m.material) ? m.material.map(own) : own(m.material);
  });
  return { meshes, triangles: count, rest, size: sizeOf(box), floor: box.isEmpty() ? 0 : box.min.y };
}

/** The height; of what lies flat (lower than a tenth of its longest side) that side. `size_of` in explain.py. */
export function sizeOf(box: THREE.Box3): number {
  if (box.isEmpty()) return 1;
  const s = box.getSize(new THREE.Vector3());
  const long = Math.max(s.x, s.y, s.z);
  return (s.y < long / 10 ? long : s.y) || 1;
}
