// A slot's heat file as the picture the skin's material reads (docs/decisions.md D79): one byte a triangle and moment.
import * as THREE from "three";
import type { HeatKind } from "../../../api/contract";
import { CHANGE, type HeatFile, KIND, parseHeat, rowOf, startOf } from "./rules";

/** Numbers in a picture as wide as this: `texelFetch(i % width, i / width)`. */
const WIDE = 2048;

/** A picture of `data`, `channels` numbers a texel. An empty one has one texel of nothing. */
export function table<T extends Uint8Array | Float32Array>(data: T, channels: 1 | 2 | 4): THREE.DataTexture {
  const n = Math.max(1, Math.ceil(data.length / channels));
  const w = Math.min(WIDE, n);
  const h = Math.ceil(n / w);
  const all = new (data.constructor as { new (n: number): T })(w * h * channels);
  all.set(data);
  const format = { 1: THREE.RedFormat, 2: THREE.RGFormat, 4: THREE.RGBAFormat }[channels];
  const t = new THREE.DataTexture(all as unknown as BufferSource & T, w, h, format, all instanceof Uint8Array ? THREE.UnsignedByteType : THREE.FloatType);
  t.unpackAlignment = 1;
  t.needsUpdate = true;
  return t;
}

/** The two rows of a plane a moment lies between, and how far along. */
export function between(at: number, moments: number, worst: boolean, kind: HeatKind): { a: number; b: number; mix: number } {
  const a = rowOf(at, moments, worst);
  // a twitch's row is the most there is up to the next row: between two there is nothing to blend. After the last row comes the clip's end
  if (worst || kind === "twitch" || a >= moments - 1) return { a, b: a, mix: 0 };
  return { a, b: a + 1, mix: Math.min(1, Math.max(0, at * moments - a)) };
}

/** How a picture's bytes are read: from a middle both ways or from nothing up, and where its scale starts to show. */
export const scaleOf = (kind: HeatKind, change: boolean): { signed: boolean; start: number } => (change ? { signed: true, start: CHANGE.start } : { signed: KIND[kind].signed, start: startOf(kind) });

export class Heat {
  private file: HeatFile | null = null;
  private bytes: ArrayBuffer | null = null;
  private made = new Map<string, THREE.DataTexture>();

  constructor(readonly triangles: number) {}

  /** A file that is of another skin, or cannot be read, is none. */
  set(bytes: ArrayBuffer | null) {
    if (bytes === this.bytes) return;
    this.dispose();
    this.bytes = bytes;
    try {
      const f = bytes && parseHeat(bytes);
      this.file = f && f.triangles === this.triangles ? f : null;
    } catch {
      this.file = null;
    }
  }

  get moments() {
    return this.file?.moments ?? 0;
  }

  /** `change`: where it got better or worse, instead of how it is. */
  picture(kind: HeatKind, change = false): THREE.DataTexture | null {
    const plane = this.file?.[change ? "changes" : "planes"][kind];
    if (!plane) return null;
    const key = `${kind} ${change}`;
    let t = this.made.get(key);
    if (!t) this.made.set(key, (t = table(plane, 1)));
    return t;
  }

  dispose() {
    for (const t of this.made.values()) t.dispose();
    this.made.clear();
    this.file = this.bytes = null;
  }
}
