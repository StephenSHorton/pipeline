// The half of a skin that the Half view keeps (docs/decisions.md D61, D77): the model's right side, cut at its middle on
// the resting shape, so the cut goes with the animation. The same cut as `Half` in stages/edit/inside.py, for the viewer.
import * as THREE from "three";
import type { Front } from "../../api/contract";

/** Toward the model's own left, for the way it faces (`turn_to` in stages/edit/raster.py). */
const LEFT: Record<Front, [number, number, number]> = { "+z": [1, 0, 0], "-z": [-1, 0, 0], "+x": [0, 0, -1], "-x": [0, 0, 1] };

/** Each corner of the cut skin lies on the edge a-b of the whole one, `u` of the way along. */
type Corners = { a: number[]; b: number[]; u: number[]; of: number[] };

/** The skin of one side, or null when nothing of it is there. Its triangles share no corners. */
export function halfSkin(g: THREE.BufferGeometry, front: Front = "+z"): THREE.BufferGeometry | null {
  const pos = g.attributes.position!;
  const tris = g.index ? Array.from(g.index.array) : Array.from({ length: pos.count }, (_, i) => i);
  const [lx, , lz] = LEFT[front];
  const across = Array.from({ length: pos.count }, (_, i) => pos.getX(i) * lx + pos.getZ(i) * lz);
  let [lo, hi] = [Infinity, -Infinity];
  for (const i of tris) [lo, hi] = [Math.min(lo, across[i]!), Math.max(hi, across[i]!)];
  const d = across.map((s) => s - (lo + hi) / 2);
  const cut: Corners = { a: [], b: [], u: [], of: [] };
  for (let t = 0; t < tris.length; t += 3) {
    const poly: [number, number, number][] = [];
    for (let i = 0; i < 3; i++) {
      const [p, q] = [tris[t + i]!, tris[t + ((i + 1) % 3)]!];
      const [dp, dq] = [d[p]!, d[q]!];
      if (dp <= 0) poly.push([p, p, 0]);
      if ((dp < 0 && dq > 0) || (dq < 0 && dp > 0)) poly.push([p, q, dp / (dp - dq)]);
    }
    for (let i = 1; i < poly.length - 1; i++) {
      for (const [a, b, u] of [poly[0]!, poly[i]!, poly[i + 1]!]) {
        cut.a.push(a);
        cut.b.push(b);
        cut.u.push(u);
      }
      cut.of.push(t / 3);
    }
  }
  const kept = whole(cut, tris, pos);
  if (!kept.of.length) return null;
  const out = new THREE.BufferGeometry();
  for (const [name, at] of Object.entries(g.attributes)) if (name !== "skinIndex" && name !== "skinWeight") out.setAttribute(name, mixed(kept, at as THREE.BufferAttribute, name));
  if (g.attributes.skinIndex && g.attributes.skinWeight) mixWeights(kept, g, out);
  return out;
}

function mixed({ a, b, u }: Corners, at: THREE.BufferAttribute, name: string): THREE.BufferAttribute {
  const n = at.itemSize;
  const v = new Float32Array(a.length * n);
  for (let i = 0; i < a.length; i++) {
    for (let k = 0; k < n; k++) v[i * n + k] = at.getComponent(a[i]!, k) * (1 - u[i]!) + at.getComponent(b[i]!, k) * u[i]!;
    // which way a tangent's third axis goes is one or the other, never between
    if (name === "tangent") v[i * n + 3] = at.getComponent(a[i]!, 3);
    if (name === "normal" || name === "tangent") {
      const l = Math.hypot(v[i * n]!, v[i * n + 1]!, v[i * n + 2]!) || 1;
      for (let k = 0; k < 3; k++) v[i * n + k]! /= l;
    }
  }
  return new THREE.BufferAttribute(v, n);
}

/** A corner on a cut edge follows the bones of both its ends: the four strongest, as a file can hold. */
function mixWeights({ a, b, u }: Corners, g: THREE.BufferGeometry, out: THREE.BufferGeometry) {
  const [joints, weights] = [g.attributes.skinIndex!, g.attributes.skinWeight!];
  const J = new Uint16Array(a.length * 4);
  const W = new Float32Array(a.length * 4);
  for (let i = 0; i < a.length; i++) {
    const by = new Map<number, number>();
    for (const [c, share] of [[a[i]!, 1 - u[i]!], [b[i]!, u[i]!]] as const)
      for (let k = 0; k < 4; k++) {
        const w = weights.getComponent(c, k) * share;
        if (w > 0) by.set(joints.getComponent(c, k), (by.get(joints.getComponent(c, k)) ?? 0) + w);
      }
    const most = [...by].sort((x, y) => y[1] - x[1]).slice(0, 4);
    const sum = most.reduce((s, [, w]) => s + w, 0) || 1;
    most.forEach(([j, w], k) => {
      J[i * 4 + k] = j;
      W[i * 4 + k] = w / sum;
    });
  }
  out.setAttribute("skinIndex", new THREE.BufferAttribute(J, 4));
  out.setAttribute("skinWeight", new THREE.BufferAttribute(W, 4));
}

/**
 * Which of the cut triangles stay. What the cut takes off its own piece of skin (a bit of a curled tail that crosses the middle
 * and comes back) would hang in the air, so of each piece of skin only the largest part is kept.
 */
function whole(cut: Corners, tris: number[], pos: THREE.BufferAttribute | THREE.InterleavedBufferAttribute): Corners {
  const at = (i: number) => [pos.getX(i), pos.getY(i), pos.getZ(i)];
  const P = cut.a.map((a, i) => {
    const [p, q, u] = [at(a), at(cut.b[i]!), cut.u[i]!];
    return p.map((v, k) => v * (1 - u) + q[k]! * u);
  });
  const all = tris.map(at);
  let [lo, hi] = [Infinity, -Infinity];
  for (const p of all) for (const v of p) [lo, hi] = [Math.min(lo, v), Math.max(hi, v)];
  const span = Math.max(hi - lo, 1e-12);
  const [now, before] = [pieces(P, span), pieces(all, span)];
  const size = new Map<number, number>();
  const [e, f] = [new THREE.Vector3(), new THREE.Vector3()];
  now.forEach((piece, t) => {
    const [p, q, r] = [P[t * 3]!, P[t * 3 + 1]!, P[t * 3 + 2]!];
    const area = e.set(q[0]! - p[0]!, q[1]! - p[1]!, q[2]! - p[2]!).cross(f.set(r[0]! - p[0]!, r[1]! - p[1]!, r[2]! - p[2]!)).length();
    size.set(piece, (size.get(piece) ?? 0) + area);
  });
  const most = new Map<number, number>();
  now.forEach((piece, t) => {
    const was = before[cut.of[t]!]!;
    most.set(was, Math.max(most.get(was) ?? 0, size.get(piece)!));
  });
  const keep = now.map((piece, t) => size.get(piece)! >= most.get(before[cut.of[t]!]!)!);
  const corners = (l: number[]) => l.filter((_, i) => keep[Math.floor(i / 3)]);
  return { a: corners(cut.a), b: corners(cut.b), u: corners(cut.u), of: cut.of.filter((_, t) => keep[t]) };
}

/** The connected piece each triangle belongs to; corners in one place are one. */
function pieces(P: number[][], span: number): number[] {
  const places = new Map<string, number>();
  const parent: number[] = [];
  const root = (i: number) => {
    while (parent[i] !== i) i = parent[i] = parent[parent[i]!]!;
    return i;
  };
  const of = P.map((p) => {
    const key = p.map((v) => Math.round((v / span) * 1e6)).join();
    let i = places.get(key);
    if (i == null) places.set(key, (i = parent.push(parent.length) - 1));
    return i;
  });
  for (let t = 0; t < of.length; t += 3) for (const k of [1, 2]) parent[root(of[t + k]!)] = root(of[t]!);
  return Array.from({ length: of.length / 3 }, (_, t) => root(of[t * 3]!));
}
