// A parsed glTF that can be put at any moment of any of its clips (three.js AnimationMixer: the file's own LINEAR keys,
// skinned meshes and moving nodes alike).
import * as THREE from "three";
import type { GLTF } from "three/examples/jsm/loaders/GLTFLoader.js";
import type { Front } from "../../api/contract";
import { type Prepared, prepareModel } from "../psx-viewport/prepare";
import { rings, type Vec3 } from "../twin-view/camera";
import { moment } from "./play";

export type Posed = {
  prepared: Prepared;
  /** The clip's length in seconds; null when it has no such clip. */
  seconds(clip: string | null): number | null;
  /** Put it `at` (0 to 1) through the clip; with no such clip it stands as its file has it. */
  pose(clip: string | null, at: number): void;
};

export function posable(gltf: GLTF, front?: Front): Posed {
  const prepared = prepareModel(gltf, { wires: false, front });
  const mixer = new THREE.AnimationMixer(gltf.scene);
  let on: THREE.AnimationAction | null = null;
  const find = (name: string | null) => (name == null ? undefined : gltf.animations.find((c) => c.name === name));
  return {
    prepared,
    seconds: (name) => find(name)?.duration ?? null,
    pose(name, at) {
      const clip = find(name);
      if (on?.getClip() !== clip) {
        // stopping puts every node back where the file has it
        mixer.stopAllAction();
        on = clip ? mixer.clipAction(clip).play() : null;
      }
      if (on && clip) mixer.setTime(at * clip.duration);
    },
  };
}

/** Put a row's before and now at the clock's one moment of the clip, and answer it. A side that is not there is null. */
export function poseRow(before: Posed | null, now: Posed | null, clip: string | null, t: number): number {
  const at = moment(t, before?.seconds(clip) ?? null, now?.seconds(clip) ?? null);
  before?.pose(clip, at);
  now?.pose(clip, at);
  return at;
}

/** How many moments of a clip are looked at to frame it. */
const LOOKS = 8;
/** At most about this many spots of a mesh are followed. */
const SPOTS = 3000;

/** Every place the models of one row reach while they play, and at rest. */
function reach(models: { m: Posed; clip: string | null }[]): Vec3[] {
  const out: Vec3[] = [];
  const v = new THREE.Vector3();
  for (const { m, clip } of models) {
    const root = m.prepared.model;
    const meshes: { mesh: THREE.Mesh; spots: number[] }[] = [];
    root.traverse((o) => {
      const mesh = o as THREE.Mesh;
      const p = mesh.isMesh && mesh.geometry.attributes.position;
      if (!p) return;
      // a file has one corner per triangle corner: follow each spot once
      const seen = new Map<string, number>();
      for (let i = 0; i < p.count; i++) seen.set(`${p.getX(i)},${p.getY(i)},${p.getZ(i)}`, i);
      const all = [...seen.values()];
      const step = Math.ceil(all.length / SPOTS);
      meshes.push({ mesh, spots: all.filter((_, i) => i % step === 0) });
    });
    const moves = m.seconds(clip) != null;
    for (let k = 0; k < (moves ? LOOKS : 1); k++) {
      m.pose(clip, k / LOOKS);
      root.updateMatrixWorld(true);
      for (const { mesh, spots } of meshes)
        for (const i of spots) out.push(mesh.getVertexPosition(i, v).applyMatrix4(mesh.matrixWorld).toArray() as Vec3);
    }
  }
  return out;
}

/**
 * Stand a row's models on the floor, in the middle of their tiles, by one shared offset: what moved between before and now
 * shows as moved. Answers what to frame, for any side the row is seen from, and how wide its floor is.
 */
export function standRow(models: { m: Posed; clip: string | null }[]): { fit: Vec3[]; floor: number } {
  for (const { m } of models) {
    m.prepared.model.position.set(0, 0, 0);
    m.prepared.model.parent?.updateMatrixWorld(true);
  }
  const points = reach(models);
  const box = new THREE.Box3().setFromPoints(points.map((p) => new THREE.Vector3(...p)));
  if (box.isEmpty()) return { fit: [], floor: 1 };
  const c = box.getCenter(new THREE.Vector3());
  for (const { m } of models) m.prepared.model.position.set(-c.x, -box.min.y, -c.z);
  const size = box.getSize(new THREE.Vector3());
  return { fit: rings(points.map(([x, y, z]) => [x - c.x, y - box.min.y, z - c.z])), floor: Math.max(size.x, size.y, size.z) * 3 };
}
