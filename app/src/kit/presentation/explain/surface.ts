// A skin where it is drawn now, on the processor (docs/decisions.md D79): what the pointer hits, where a mark's number
// stands and what stands before it. Corners in one place are worked out once: a clip can play while this follows it.
import * as THREE from "three";
import type { Place } from "../../../api/contract";
import { REST, TRIANGLE } from "./skin";

/** A place on a surface: a triangle and the shares of its corners. */
export type On = { tri: number; share: [number, number, number] };
export type Hit = On & { far: number };

export class Surface {
  readonly triangles: number;
  /** Each triangle corner's place. */
  private of: Uint32Array;
  private count: number;
  private rest: Float32Array;
  private raw: Float32Array;
  private joints: Uint16Array | null = null;
  private weights: Float32Array | null = null;
  private corner: Uint32Array;
  readonly posed: Float32Array;
  /** Which pose `posed` is. */
  private at = NaN;
  private m = new THREE.Matrix4();
  private v = new THREE.Vector3();

  constructor(readonly mesh: THREE.Mesh) {
    const g = mesh.geometry;
    const pos = g.attributes.position!;
    const rest = g.attributes[REST]!;
    const [J, W] = [g.attributes.skinIndex, g.attributes.skinWeight];
    const n = g.index?.count ?? pos.count;
    this.triangles = n / 3;
    this.of = new Uint32Array(n);
    const seen = new Map<string, number>();
    const first: number[] = [];
    for (let i = 0; i < n; i++) {
      const c = g.index ? g.index.getX(i) : i;
      let key = `${pos.getX(c)},${pos.getY(c)},${pos.getZ(c)}`;
      if (J && W) for (let k = 0; k < 4; k++) if (W.getComponent(c, k)) key += `,${J.getComponent(c, k)}:${W.getComponent(c, k)}`;
      let at = seen.get(key);
      if (at == null) {
        seen.set(key, (at = first.length));
        first.push(c);
      }
      this.of[i] = at;
    }
    this.count = first.length;
    this.corner = Uint32Array.from(first);
    this.rest = new Float32Array(first.length * 3);
    this.raw = new Float32Array(first.length * 3);
    this.posed = new Float32Array(first.length * 3);
    first.forEach((c, i) => {
      for (let k = 0; k < 3; k++) {
        this.rest[i * 3 + k] = rest.getComponent(c, k);
        this.raw[i * 3 + k] = pos.getComponent(c, k);
      }
    });
    // shapes that blend are left to three.js
    if (J && W && (mesh as THREE.SkinnedMesh).isSkinnedMesh && !g.morphAttributes.position) {
      this.joints = new Uint16Array(first.length * 4);
      this.weights = new Float32Array(first.length * 4);
      first.forEach((c, i) => {
        for (let k = 0; k < 4; k++) {
          this.joints![i * 4 + k] = J.getComponent(c, k);
          this.weights![i * 4 + k] = W.getComponent(c, k);
        }
      });
    }
  }

  /** Follow the mesh to the pose it has; `stamp` names the pose, so that it costs nothing twice. */
  follow(stamp: number) {
    if (this.at === stamp) return;
    this.at = stamp;
    const { posed: out, raw, count, joints, weights } = this;
    const mesh = this.mesh as THREE.SkinnedMesh;
    if (!joints || !weights) {
      const plain = !mesh.isSkinnedMesh && !mesh.geometry.morphAttributes.position;
      for (let i = 0; i < count; i++) {
        if (plain) this.v.fromArray(raw, i * 3);
        else mesh.getVertexPosition(this.corner[i]!, this.v);
        this.v.applyMatrix4(mesh.matrixWorld).toArray(out, i * 3);
      }
      return;
    }
    mesh.skeleton.update();
    const B = mesh.skeleton.boneMatrices!;
    const b = mesh.bindMatrix.elements;
    const e = this.m.multiplyMatrices(mesh.matrixWorld, mesh.bindMatrixInverse).elements;
    for (let i = 0; i < count; i++) {
      const X = raw[i * 3]!, Y = raw[i * 3 + 1]!, Z = raw[i * 3 + 2]!;
      const x = b[0]! * X + b[4]! * Y + b[8]! * Z + b[12]!;
      const y = b[1]! * X + b[5]! * Y + b[9]! * Z + b[13]!;
      const z = b[2]! * X + b[6]! * Y + b[10]! * Z + b[14]!;
      let p = 0, q = 0, r = 0;
      for (let k = i * 4; k < i * 4 + 4; k++) {
        const w = weights[k]!;
        if (!w) continue;
        const o = joints[k]! * 16;
        p += w * (B[o]! * x + B[o + 4]! * y + B[o + 8]! * z + B[o + 12]!);
        q += w * (B[o + 1]! * x + B[o + 5]! * y + B[o + 9]! * z + B[o + 13]!);
        r += w * (B[o + 2]! * x + B[o + 6]! * y + B[o + 10]! * z + B[o + 14]!);
      }
      out[i * 3] = e[0]! * p + e[4]! * q + e[8]! * r + e[12]!;
      out[i * 3 + 1] = e[1]! * p + e[5]! * q + e[9]! * r + e[13]!;
      out[i * 3 + 2] = e[2]! * p + e[6]! * q + e[10]! * r + e[14]!;
    }
  }

  /** The skin's own number of one of this surface's triangles: a half has fewer. */
  number(tri: number): number {
    const g = this.mesh.geometry;
    return Math.round(g.attributes[TRIANGLE]!.getX(g.index ? g.index.getX(tri * 3) : tri * 3));
  }

  private mixed(a: Float32Array, { tri, share }: On): Place {
    const out: Place = [0, 0, 0];
    for (let c = 0; c < 3; c++) for (let k = 0; k < 3; k++) out[k]! += a[this.of[tri * 3 + c]! * 3 + k]! * share[c]!;
    return out;
  }
  restAt = (on: On): Place => this.mixed(this.rest, on);
  /** Of the pose last followed. */
  posedAt = (on: On): Place => this.mixed(this.posed, on);

  /** The posed triangle's own normal, as long as twice its area. */
  normal(tri: number): Place {
    const [a, b, c] = [0, 1, 2].map((k) => this.of[tri * 3 + k]! * 3) as Place;
    const P = this.posed;
    const [ux, uy, uz, vx, vy, vz] = [P[b]! - P[a]!, P[b + 1]! - P[a + 1]!, P[b + 2]! - P[a + 2]!, P[c]! - P[a]!, P[c + 1]! - P[a + 1]!, P[c + 2]! - P[a + 2]!];
    return [uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx];
  }

  /** The nearest thing a ray meets, no farther than `until`; `d` need not be one long, and `far` is in its lengths. `any`: the first found will do. */
  meet(o: Place, d: Place, until = Infinity, any = false): Hit | null {
    const { of, posed: P } = this;
    let best: Hit | null = null;
    // run for every number on every tile while a clip plays: plain numbers, nothing made
    const ox = o[0], oy = o[1], oz = o[2];
    const dx = d[0], dy = d[1], dz = d[2];
    for (let t = 0, n = this.triangles * 3; t < n; t += 3) {
      const a = of[t]! * 3, b = of[t + 1]! * 3, c = of[t + 2]! * 3;
      const ax = P[a]!, ay = P[a + 1]!, az = P[a + 2]!;
      const ex = P[b]! - ax, ey = P[b + 1]! - ay, ez = P[b + 2]! - az;
      const fx = P[c]! - ax, fy = P[c + 1]! - ay, fz = P[c + 2]! - az;
      const px = dy * fz - dz * fy, py = dz * fx - dx * fz, pz = dx * fy - dy * fx;
      const det = ex * px + ey * py + ez * pz;
      if (det === 0) continue;
      const sx = ox - ax, sy = oy - ay, sz = oz - az;
      const u = (sx * px + sy * py + sz * pz) / det;
      if (u < 0 || u > 1) continue;
      const qx = sy * ez - sz * ey, qy = sz * ex - sx * ez, qz = sx * ey - sy * ex;
      const v = (dx * qx + dy * qy + dz * qz) / det;
      if (v < 0 || u + v > 1) continue;
      const far = (fx * qx + fy * qy + fz * qz) / det;
      if (far > 1e-9 && far < until) {
        until = far;
        best = { tri: t / 3, share: [1 - u - v, u, v], far };
        if (any) break;
      }
    }
    return best;
  }

  /** The place of the resting surface nearest `p`, and how far off it is. */
  nearest(p: Place): Hit | null {
    let best: Hit | null = null;
    let far = Infinity;
    const R = this.rest;
    for (let t = 0; t < this.triangles; t++) {
      const [a, b, c] = [this.of[t * 3]! * 3, this.of[t * 3 + 1]! * 3, this.of[t * 3 + 2]! * 3];
      // no triangle is nearer than its box
      let off = 0;
      for (let k = 0; k < 3; k++) {
        const [x, y, z] = [R[a + k]!, R[b + k]!, R[c + k]!];
        const e = Math.max(Math.min(x, y, z) - p[k]!, p[k]! - Math.max(x, y, z), 0);
        off += e * e;
      }
      if (off >= far * far) continue;
      const { share, d } = closest(R, a, b, c, p);
      if (d < far) best = { tri: t, share, far: (far = d) };
    }
    return best;
  }
}

const [A, B, C, Q] = [0, 1, 2, 3].map(() => new THREE.Vector3()) as [THREE.Vector3, THREE.Vector3, THREE.Vector3, THREE.Vector3];
const T = new THREE.Triangle(A, B, C);
/** The place of the triangle at `a`, `b`, `c` of `P` nearest to `p`. */
export function closest(P: ArrayLike<number>, a: number, b: number, c: number, p: Place): { share: [number, number, number]; d: number } {
  A.fromArray(P, a);
  B.fromArray(P, b);
  C.fromArray(P, c);
  T.closestPointToPoint(Q.set(...p), Q);
  const d = Math.hypot(Q.x - p[0], Q.y - p[1], Q.z - p[2]);
  const s = T.getBarycoord(Q, new THREE.Vector3());
  // a triangle that is only a line has no shares
  return { share: s ? [s.x, s.y, s.z] : [1, 0, 0], d };
}
