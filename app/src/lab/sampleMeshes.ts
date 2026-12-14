// Sample models for the lab's 3D pages, built here in code: plain boxes and posts with a 32px pixel texture, no real
// asset and nothing read through the dev bridge. So the pages (and scripts/a11y.ts) show the same thing with or without
// a bridge, whichever asset it has open. Each one is a real .glb in memory, parsed the way the app parses the core's.
type V3 = [number, number, number];
type Solid = { pos: number[]; nrm: number[]; uv: number[] };
type Swatch = 0 | 1 | 2 | 3;

const solid = (): Solid => ({ pos: [], nrm: [], uv: [] });

/** One flat quad, corners anticlockwise from outside, over one swatch of the texture. */
function quad(s: Solid, a: V3, b: V3, c: V3, d: V3, sw: Swatch) {
  const u: V3 = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
  const v: V3 = [d[0] - a[0], d[1] - a[1], d[2] - a[2]];
  const n: V3 = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]];
  const l = Math.hypot(...n) || 1;
  const u0 = (sw % 2) / 2;
  const v0 = Math.floor(sw / 2) / 2;
  const corner: [V3, number, number][] = [[a, 0, 1], [b, 1, 1], [c, 1, 0], [a, 0, 1], [c, 1, 0], [d, 0, 0]];
  for (const [p, x, y] of corner) {
    s.pos.push(...p);
    s.nrm.push(n[0] / l, n[1] / l, n[2] / l);
    s.uv.push(u0 + x / 2, v0 + y / 2);
  }
}

/** A box standing on y0, `top` scales its upper face (1: straight sides, 0.2: a roof). */
function box(s: Solid, [cx, y0, cz]: V3, [w, h, d]: V3, sw: Swatch, top = 1) {
  const p = (sx: number, up: boolean, sz: number): V3 => {
    const k = up ? top : 1;
    return [cx + (sx * w * k) / 2, up ? y0 + h : y0, cz + (sz * d * k) / 2];
  };
  quad(s, p(-1, false, 1), p(1, false, 1), p(1, true, 1), p(-1, true, 1), sw);
  quad(s, p(1, false, -1), p(-1, false, -1), p(-1, true, -1), p(1, true, -1), sw);
  quad(s, p(1, false, 1), p(1, false, -1), p(1, true, -1), p(1, true, 1), sw);
  quad(s, p(-1, false, -1), p(-1, false, 1), p(-1, true, 1), p(-1, true, -1), sw);
  quad(s, p(-1, true, 1), p(1, true, 1), p(1, true, -1), p(-1, true, -1), sw);
  quad(s, p(-1, false, -1), p(1, false, -1), p(1, false, 1), p(-1, false, 1), sw);
}

/** A ring of sides between two heights: a barrel's staves. */
function ring(s: Solid, y0: number, r0: number, y1: number, r1: number, n: number, sw: Swatch) {
  const at = (i: number, y: number, r: number): V3 => [Math.sin((i / n) * Math.PI * 2) * r, y, Math.cos((i / n) * Math.PI * 2) * r];
  for (let i = 0; i < n; i++) quad(s, at(i, y0, r0), at(i + 1, y0, r0), at(i + 1, y1, r1), at(i, y1, r1), sw);
}

// swatches: 0 iron, 1 glass, 2 wood, 3 stone
/**
 * A street lamp with one arm, so every side looks different. Both builds fill the same box: in the twin view the camera
 * must not move when another version is picked.
 */
function lamp(build: "new" | "old"): Solid {
  const s = solid();
  box(s, [0, 0, 0], [0.6, 0.16, 0.6], 3);
  box(s, [0, 0.16, 0], build === "new" ? [0.14, 1.5, 0.14] : [0.26, 1.5, 0.26], build === "new" ? 0 : 2);
  box(s, [0, 1.66, 0], [0.24, 0.14, 0.24], 0, 0.2);
  box(s, [0.42, 1.44, 0], [0.84, 0.08, 0.08], 0);
  const g = build === "new" ? 0.3 : 0.2;
  box(s, [0.65, 0.94, 0], [g, 0.36, g], 1);
  box(s, [0.65, 1.3, 0], [g + 0.08, 0.14, g + 0.08], 0, 0.3);
  box(s, [0.65, 0.88, 0], [g + 0.06, 0.06, g + 0.06], 0);
  if (build === "new") for (const y of [0.4, 0.8, 1.2]) box(s, [0, y, 0], [0.2, 0.05, 0.2], 0);
  return s;
}

function crate(): Solid {
  const s = solid();
  box(s, [0, 0.04, 0], [0.72, 0.64, 0.72], 2);
  for (const x of [-0.36, 0.36]) for (const z of [-0.36, 0.36]) box(s, [x, 0, z], [0.1, 0.74, 0.1], 0);
  box(s, [0.1, 0.68, 0], [0.5, 0.06, 0.8], 3);
  return s;
}

function barrel(): Solid {
  const s = solid();
  ring(s, 0, 0.3, 0.3, 0.38, 10, 2);
  ring(s, 0.3, 0.385, 0.38, 0.385, 10, 0);
  ring(s, 0.38, 0.38, 0.7, 0.38, 10, 2);
  ring(s, 0.7, 0.385, 0.78, 0.385, 10, 0);
  ring(s, 0.78, 0.38, 1.05, 0.3, 10, 2);
  ring(s, 1.05, 0.3, 1.05, 0.001, 10, 3);
  return s;
}

// ---- a 32px PNG and a .glb, written by hand ----

function crc32(b: Uint8Array): number {
  let c = ~0;
  for (const x of b) {
    c ^= x;
    for (let k = 0; k < 8; k++) c = (c >>> 1) ^ (c & 1 ? 0xedb88320 : 0);
  }
  return ~c >>> 0;
}

function join(parts: Uint8Array[]): Uint8Array<ArrayBuffer> {
  const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
  let at = 0;
  for (const p of parts) {
    out.set(p, at);
    at += p.length;
  }
  return out;
}

const be32 = (n: number) => new Uint8Array([n >>> 24, n >>> 16, n >>> 8, n]);

/** An RGB PNG with its pixels stored uncompressed (under 64 KB). */
function png(size: number, rgb: (x: number, y: number) => V3): Uint8Array<ArrayBuffer> {
  const raw = new Uint8Array(size * (1 + size * 3));
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) raw.set(rgb(x, y), y * (1 + size * 3) + 1 + x * 3);
  let a = 1;
  let b = 0;
  for (const v of raw) {
    a = (a + v) % 65521;
    b = (b + a) % 65521;
  }
  const n = raw.length;
  const zlib = join([new Uint8Array([0x78, 0x01, 1, n & 255, n >> 8, ~n & 255, (~n >> 8) & 255]), raw, be32(((b << 16) | a) >>> 0)]);
  const chunk = (type: string, data: Uint8Array) => {
    const body = join([new TextEncoder().encode(type), data]);
    return join([be32(data.length), body, be32(crc32(body))]);
  };
  return join([
    new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10]),
    chunk("IHDR", join([be32(size), be32(size), new Uint8Array([8, 2, 0, 0, 0])])),
    chunk("IDAT", zlib),
    chunk("IEND", new Uint8Array()),
  ]);
}

const SWATCHES: V3[] = [[74, 84, 80], [226, 190, 98], [132, 94, 62], [150, 148, 140]];

/** Four 16px swatches with a fixed speckle, so nearest filtering shows its pixels. */
const texture = () =>
  png(32, (x, y) => {
    const c = SWATCHES[(x >> 4) + 2 * (y >> 4)]!;
    const k = 0.82 + 0.06 * ((x * 7 + y * 13 + ((x * y) % 5) * 3) % 5);
    return c.map((v) => Math.min(255, Math.round(v * k))) as V3;
  });

/** A .glb of one mesh. `bare`: positions only, no normals and no material, like the reduce cut the flow writes. */
function glb(s: Solid, bare = false): ArrayBuffer {
  const f32 = (a: number[]) => new Uint8Array(new Float32Array(a).buffer);
  const pad = (b: Uint8Array, fill: number) => join([b, new Uint8Array((4 - (b.length % 4)) % 4).fill(fill)]);
  const count = s.pos.length / 3;
  const axis = (f: (...n: number[]) => number) => [0, 1, 2].map((k) => Math.fround(s.pos.reduce((m, v, i) => (i % 3 === k ? f(m, v) : m), s.pos[k]!)));
  const image = texture();
  const parts = bare ? [f32(s.pos)] : [f32(s.pos), f32(s.nrm), f32(s.uv), image];
  let at = 0;
  const views = parts.map((p) => {
    const v = { buffer: 0, byteOffset: at, byteLength: p.length };
    at += pad(p, 0).length;
    return v;
  });
  const bin = join(parts.map((p) => pad(p, 0)));
  const json = {
    asset: { version: "2.0", generator: "Pipeline lab sample" },
    scene: 0,
    scenes: [{ nodes: [0] }],
    nodes: [{ mesh: 0 }],
    meshes: [{ primitives: [bare ? { attributes: { POSITION: 0 } } : { attributes: { POSITION: 0, NORMAL: 1, TEXCOORD_0: 2 }, material: 0 }] }],
    accessors: [
      { bufferView: 0, componentType: 5126, count, type: "VEC3", min: axis(Math.min), max: axis(Math.max) },
      ...(bare ? [] : [{ bufferView: 1, componentType: 5126, count, type: "VEC3" }, { bufferView: 2, componentType: 5126, count, type: "VEC2" }]),
    ],
    ...(bare
      ? {}
      : {
          materials: [{ pbrMetallicRoughness: { baseColorTexture: { index: 0 }, metallicFactor: 0, roughnessFactor: 0.9 } }],
          textures: [{ source: 0, sampler: 0 }],
          samplers: [{ magFilter: 9728, minFilter: 9728 }],
          images: [{ bufferView: 3, mimeType: "image/png" }],
        }),
    bufferViews: views,
    buffers: [{ byteLength: bin.length }],
  };
  const head = pad(new TextEncoder().encode(JSON.stringify(json)), 0x20);
  const out = new Uint8Array(12 + 8 + head.length + 8 + bin.length);
  const dv = new DataView(out.buffer);
  dv.setUint32(0, 0x46546c67, true);
  dv.setUint32(4, 2, true);
  dv.setUint32(8, out.length, true);
  dv.setUint32(12, head.length, true);
  dv.setUint32(16, 0x4e4f534a, true);
  out.set(head, 20);
  dv.setUint32(20 + head.length, bin.length, true);
  dv.setUint32(24 + head.length, 0x004e4942, true);
  out.set(bin, 28 + head.length);
  return out.buffer;
}

/** Built once: the 3D parts read a model again whenever its buffer is another one. */
export const SAMPLE_GLB = {
  lamp: glb(lamp("new")),
  lampOld: glb(lamp("old")),
  /** The new lamp as bare geometry: shown as grey clay, like a version whose maps are not baked yet. */
  lampCut: glb(lamp("new"), true),
  crate: glb(crate()),
  barrel: glb(barrel()),
};
