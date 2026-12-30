// A model's skeleton as lines and its feet's ways as trails (docs/decisions.md D79), for any body: what is a foot is told
// by where a last bone's tip comes in the clip, never by a name.
import * as THREE from "three";
import { tokens } from "../../dither";
import type { Side } from "../../../api/contract";
import { Lines } from "./lines";
import type { Skin } from "./skin";

export type Joint = {
  node: THREE.Object3D;
  /** The joint it hangs from, by its place in the list. */
  parent: number | null;
  /** The far end of a last bone in its own space: the skin it holds that is farthest on. */
  tip: THREE.Vector3 | null;
};

/** The skin's joints; of a file with no skin the nodes its clips move. Call before the first pose. */
export function jointsOf(scene: THREE.Object3D, skin: Skin, clips: THREE.AnimationClip[]): Joint[] {
  const bones = [...new Set(skin.meshes.flatMap((m) => (m as THREE.SkinnedMesh).skeleton?.bones ?? []))] as THREE.Object3D[];
  const nodes = new Set(bones);
  if (!bones.length)
    for (const c of clips)
      for (const t of c.tracks) {
        const o = THREE.PropertyBinding.findNode(scene, THREE.PropertyBinding.parseTrackName(t.name).nodeName) as THREE.Object3D | null;
        if (o && o !== scene) nodes.add(o);
      }
  const held = bones.length ? heldTips(skin) : new Map<THREE.Object3D, THREE.Vector3>();
  // a joint over all others that holds no skin is where the file puts its model down, not a bone
  for (const o of bones) if (!nodes.has(o.parent!) && !held.has(o) && bones.some((b) => b.parent === o)) nodes.delete(o);
  const list = [...nodes];
  const joints = list.map((node): Joint => {
    let p = node.parent;
    while (p && !nodes.has(p)) p = p.parent;
    return { node, parent: p ? list.indexOf(p) : null, tip: null };
  });
  const lasts = joints.filter((j) => !joints.some((k) => k.parent != null && joints[k.parent] === j));
  for (const j of lasts) j.tip = held.get(j.node) ?? new THREE.Vector3();
  return joints;
}

/** For each bone the corner of the skin it holds (more than any other bone does) that is farthest on in its own direction, from the joint before it. */
function heldTips(skin: Skin): Map<THREE.Object3D, THREE.Vector3> {
  const best = new Map<THREE.Object3D, { far: number; at: THREE.Vector3 }>();
  const [head, on] = [new THREE.Vector3(), new THREE.Vector3()];
  let first = 0;
  for (const m of skin.meshes) {
    const { skeleton } = m as THREE.SkinnedMesh;
    const [J, W] = [m.geometry.attributes.skinIndex, m.geometry.attributes.skinWeight];
    const n = m.geometry.attributes.position!.count;
    if (skeleton && J && W)
      for (let i = 0; i < n; i++) {
        let k = 0;
        for (let c = 1; c < 4; c++) if (W.getComponent(i, c) > W.getComponent(i, k)) k = c;
        const bone = skeleton.bones[J.getComponent(i, k)];
        if (!bone) continue;
        const at = new THREE.Vector3().fromArray(skin.rest, (first + i) * 3);
        head.setFromMatrixPosition(bone.matrixWorld);
        const from = bone.parent && skeleton.bones.includes(bone.parent as THREE.Bone) ? on.setFromMatrixPosition(bone.parent.matrixWorld).sub(head).negate() : on.set(0, 0, 0);
        const way = from.length();
        const far = way > 1e-9 ? at.clone().sub(head).dot(from) / way : at.distanceTo(head);
        if (far > (best.get(bone)?.far ?? -Infinity)) best.set(bone, { far, at });
      }
    first += n;
  }
  return new Map([...best].map(([bone, { at }]) => [bone, at.applyMatrix4(bone.matrixWorld.clone().invert())]));
}

/** The before is a step back, as everywhere on the screen. */
const INK: Record<Side, string> = { before: tokens.ink2, now: tokens.ink };

export class Bones {
  readonly lines: Lines;
  private from: THREE.Vector3[];
  constructor(private joints: Joint[], side: Side) {
    this.from = joints.map(() => new THREE.Vector3());
    // one from each joint's parent, one to each last bone's tip
    this.lines = new Lines(joints.length + joints.filter((j) => j.tip).length, joints.length, { colour: INK[side], dot: tokens.ink, wide: 1.5, dotWide: 4 });
  }
  /** Where the joints are now, in the world. */
  follow() {
    const tip = new THREE.Vector3();
    let next = this.joints.length;
    this.joints.forEach(({ node }, i) => this.from[i]!.setFromMatrixPosition(node.matrixWorld));
    this.joints.forEach(({ node, parent, tip: end }, i) => {
      const at = this.from[i]!;
      this.lines.dot(i, at);
      this.lines.line(i, parent == null ? at : this.from[parent]!, at);
      if (end) this.lines.line(next++, at, tip.copy(end).applyMatrix4(node.matrixWorld));
    });
  }
}

/** Moments a trail is made of, for a clip this long. */
export const trailMoments = (seconds: number): number => Math.min(120, Math.max(24, Math.round(seconds * 60)));
/** A tip this near the floor, in the model's sizes, is a foot. */
export const NEAR = 0.12;
const MOST = 4;

/**
 * Which ways are drawn: of the tips that come near the floor all; when none does the four that travel most.
 * `ways[i]` is tip i's place at each moment. What stands still leaves no trail.
 */
export function trailsOf(ways: THREE.Vector3[][], floor: number, size: number): number[] {
  const long = ways.map((w) => w.reduce((s, p, i) => (i ? s + p.distanceTo(w[i - 1]!) : 0), 0));
  const moves = ways.map((_, i) => i).filter((i) => long[i]! > size * 0.02);
  const feet = moves.filter((i) => Math.min(...ways[i]!.map((p) => p.y)) - floor < size * NEAR);
  return feet.length ? feet : moves.sort((a, b) => long[b]! - long[a]!).slice(0, MOST);
}

export class Trails {
  readonly lines: Lines | null;
  private feet: Joint[];

  /** `poseAt` puts the model at a share of its clip. The ways are kept where the model's own scene has them: `offset` is where it stands. */
  constructor(joints: Joint[], side: Side, seconds: number, skin: Skin, offset: THREE.Vector3, poseAt: (at: number) => void) {
    const lasts = joints.filter((j) => j.tip);
    const n = trailMoments(seconds);
    const ways: THREE.Vector3[][] = lasts.map(() => []);
    for (let k = 0; k <= n; k++) {
      // the clip's very end is its start again
      poseAt(Math.min(k / n, 1 - 1e-6));
      lasts.forEach((j, i) => ways[i]!.push(j.tip!.clone().applyMatrix4(j.node.matrixWorld).sub(offset)));
    }
    // the floor is where the lowest of them comes: a clip may lift or sink the whole model
    const floor = Math.min(skin.floor, ...ways.flat().map((p) => p.y));
    const on = trailsOf(ways, floor, skin.size);
    this.feet = on.map((i) => lasts[i]!);
    this.lines = on.length ? new Lines(on.length * n, on.length, { colour: INK[side], dot: tokens.accent, wide: 1.5, dotWide: 6 }) : null;
    on.forEach((i, f) => {
      for (let k = 0; k < n; k++) this.lines!.line(f * n + k, ways[i]![k]!, ways[i]![k + 1]!);
    });
  }
  /** The feet are here now; `offset` as above. */
  follow(offset: THREE.Vector3) {
    if (!this.lines) return;
    this.lines.group.position.copy(offset);
    const p = new THREE.Vector3();
    this.feet.forEach((j, i) => this.lines!.dot(i, p.copy(j.tip!).applyMatrix4(j.node.matrixWorld).sub(offset)));
  }
}
