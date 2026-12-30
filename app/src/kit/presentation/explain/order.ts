// Which of a file's meshes are its skin, and the number of each of their triangles: what a heat file's rows are in.
// `skin_primitives` in stages/edit/explain.py is the same rule on the file itself; explain.test.ts and
// stages/edit/tests/test_explain.py hold both to one answer.
import * as THREE from "three";

/**
 * The meshes heat, paint and picking are about, in order: every mesh whose file entry says no `region` (inside parts, a skin's
 * pieces and cut faces say one, D61, D64); of a file where all of them say one, every mesh. The order is the
 * scene's, parents before children, a mesh's primitives in the file's order. Take it from the scene as it was parsed: `prepareModel` takes
 * meshes out and adds others.
 */
export function skinOf(scene: THREE.Object3D): THREE.Mesh[] {
  const all: THREE.Mesh[] = [];
  scene.traverse((o) => void ((o as THREE.Mesh).isMesh && all.push(o as THREE.Mesh)));
  const skin = all.filter((m) => !("region" in m.userData));
  return skin.length ? skin : all;
}

export const trianglesOf = (m: THREE.Mesh): number => (m.geometry.index?.count ?? m.geometry.attributes.position!.count) / 3;

/** The number of each mesh's first triangle, and how many there are in all. Triangle t of mesh i is `starts[i] + t`. */
export function numbered(skin: THREE.Mesh[]): { starts: number[]; count: number } {
  let count = 0;
  const starts = skin.map((m) => {
    const at = count;
    count += trianglesOf(m);
    return at;
  });
  return { starts, count };
}
