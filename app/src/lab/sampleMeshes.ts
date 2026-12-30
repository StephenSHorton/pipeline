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

/** Joints of a rigid skin, and clips that turn them (degrees, about X). `of` is each corner's joint; places are of the model. */
type Rig = {
  of: number[];
  joints: { name: string; at: V3; parent: number | null }[];
  clips: { name: string; times: number[]; turn: Record<number, number[]> }[];
};

/** A body, four legs and a head as boxes on seven bones. The old build's back sinks with every step; both walk in step. */
function walker(build: "new" | "old"): { s: Solid; rig: Rig } {
  const s = solid();
  const of: number[] = [];
  const part = (joint: number, ...b: [V3, V3, Swatch, number?]) => {
    box(s, ...b);
    while (of.length < s.pos.length / 3) of.push(joint);
  };
  part(0, [0, 0.62, -0.3], [0.36, 0.34, 0.4], 2);
  part(1, [0, 0.6, 0.1], [0.38, 0.38, 0.44], 2);
  part(6, [0, 0.86, 0.36], [0.2, 0.36, 0.2], 2);
  part(6, [0, 1.1, 0.5], [0.24, 0.22, 0.42], 3);
  const legs: V3[] = [[-0.13, 0.66, 0.22], [0.13, 0.66, 0.22], [-0.13, 0.66, -0.4], [0.13, 0.66, -0.4]];
  legs.forEach(([x, , z], i) => part(2 + i, [x, 0, z], [0.12, 0.66, 0.12], 0));
  const times = [0, 0.25, 0.5, 0.75, 1];
  const sinks: Record<number, number[]> = build === "old" ? { 1: [0, 14, 0, 14, 0], 6: [0, -14, 0, -14, 0] } : {};
  const swing = (k: number) => [0, 1, 0, -1, 0].map((v) => v * k * 26);
  return {
    s,
    rig: {
      of,
      joints: [
        { name: "hips", at: [0, 0.78, -0.3], parent: null },
        { name: "chest", at: [0, 0.78, 0.1], parent: 0 },
        ...legs.map((at, i) => ({ name: `leg${i + 1}`, at, parent: i < 2 ? 1 : 0 })),
        { name: "neck", at: [0, 0.92, 0.36], parent: 1 },
      ],
      clips: [
        { name: "Walk", times, turn: { 2: swing(1), 3: swing(-1), 4: swing(-1), 5: swing(1), ...sinks } },
        { name: "Nod", times: times.map((t) => t * 1.6), turn: { 6: [0, 24, 6, 24, 0] } },
      ],
    },
  };
}

/** A further mesh on the same bones, by the name its file gives it. */
type Under = { name: string; s: Solid; of: number[] };

/** What is under the walker's skin, as an edit's save keeps it (D61, D64): parts by region and material, and a cut face. */
function underWalker(): Under[] {
  const made = (name: string, ...parts: [number, V3, V3, Swatch][]): Under => {
    const u: Under = { name, s: solid(), of: [] };
    for (const [joint, at, size, sw] of parts) {
      box(u.s, at, size, sw);
      while (u.of.length < u.s.pos.length / 3) u.of.push(joint);
    }
    return u;
  };
  const legs: V3[] = [[-0.13, 0, 0.22], [0.13, 0, 0.22], [-0.13, 0, -0.4], [0.13, 0, -0.4]];
  return [
    made("inside_body_bone", [0, [0, 0.84, -0.3], [0.06, 0.06, 0.36], 3], [1, [0, 0.84, 0.1], [0.06, 0.06, 0.4], 3], [1, [0, 0.66, 0.1], [0.24, 0.04, 0.3], 3]),
    made("inside_body_flesh", [0, [-0.1, 0.66, -0.3], [0.1, 0.24, 0.32], 1], [0, [0.1, 0.66, -0.3], [0.1, 0.24, 0.32], 1], [1, [-0.12, 0.7, 0.1], [0.08, 0.2, 0.34], 1], [1, [0.12, 0.7, 0.1], [0.08, 0.2, 0.34], 1]),
    made("inside_legs_bone", ...legs.map(([x, y, z], i): [number, V3, V3, Swatch] => [2 + i, [x, y + 0.03, z], [0.05, 0.6, 0.05], 3])),
    made("inside_head_bone", [6, [0, 0.9, 0.36], [0.08, 0.3, 0.08], 3], [6, [0, 1.13, 0.5], [0.16, 0.14, 0.34], 3]),
    made("cap_neck_body", [6, [0, 1, 0.36], [0.2, 0.01, 0.2], 1]),
  ];
}

/** A .glb of one mesh, and of what is `under` it. `bare`: positions only, no normals and no material, like the reduce cut the flow writes. */
function glb(s: Solid, bare = false, rig?: Rig, under: Under[] = []): ArrayBuffer {
  const f32 = (a: number[]) => new Uint8Array(new Float32Array(a).buffer);
  const pad = (b: Uint8Array, fill: number) => join([b, new Uint8Array((4 - (b.length % 4)) % 4).fill(fill)]);
  const count = s.pos.length / 3;
  const axis = (f: (...n: number[]) => number) => [0, 1, 2].map((k) => Math.fround(s.pos.reduce((m, v, i) => (i % 3 === k ? f(m, v) : m), s.pos[k]!)));
  const image = texture();
  const parts = bare ? [f32(s.pos)] : [f32(s.pos), f32(s.nrm), f32(s.uv), image];
  // the rig's own data follows: joints, weights, inverse binds, then each clip's times and turns
  const extra: { type: string; componentType: number; count: number; min?: number[]; max?: number[] }[] = [];
  const add = (b: Uint8Array, a: (typeof extra)[number]) => {
    parts.push(b as Uint8Array<ArrayBuffer>);
    return 3 + extra.push(a) - 1;
  };
  const float = (a: number[], type: string, wide: number, range = false) =>
    add(f32(a), { type, componentType: 5126, count: a.length / wide, ...(range ? { min: [a[0]!], max: [a.at(-1)!] } : {}) });
  const bones = rig && {
    joints: add(new Uint8Array(rig.of.flatMap((j) => [j, 0, 0, 0])), { type: "VEC4", componentType: 5121, count }),
    weights: float(rig.of.flatMap(() => [1, 0, 0, 0]), "VEC4", 4),
    binds: float(rig.joints.flatMap(({ at: [x, y, z] }) => [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, -x, -y, -z, 1]), "MAT4", 16),
    clips: rig.clips.map((c) => {
      const input = float(c.times, "SCALAR", 1, true);
      const turns = Object.entries(c.turn).map(([j, degrees]) => ({
        node: 1 + Number(j),
        output: float(degrees.flatMap((d) => [Math.sin((d * Math.PI) / 360), 0, 0, Math.cos((d * Math.PI) / 360)]), "VEC4", 4),
      }));
      return {
        name: c.name,
        samplers: turns.map((t) => ({ input, output: t.output, interpolation: "LINEAR" })),
        channels: turns.map((t, sampler) => ({ sampler, target: { node: t.node, path: "rotation" } })),
      };
    }),
  };
  const rows = (a: number[]) => [0, 1, 2].map((k) => a.filter((_, i) => i % 3 === k).map(Math.fround));
  const more = under.map(({ name, s: u, of }) => {
    const n = u.pos.length / 3;
    const [min, max] = [Math.min, Math.max].map((f) => rows(u.pos).map((r) => f(...r)));
    return {
      name,
      extras: { region: name.split("_").slice(1, -1).join("_") },
      primitives: [
        {
          attributes: {
            POSITION: add(f32(u.pos), { type: "VEC3", componentType: 5126, count: n, min, max }),
            NORMAL: float(u.nrm, "VEC3", 3),
            TEXCOORD_0: float(u.uv, "VEC2", 2),
            JOINTS_0: add(new Uint8Array(of.flatMap((j) => [j, 0, 0, 0])), { type: "VEC4", componentType: 5121, count: n }),
            WEIGHTS_0: float(of.flatMap(() => [1, 0, 0, 0]), "VEC4", 4),
          },
          material: 0,
        },
      ],
    };
  });
  const lastBone = rig?.joints.length ?? 0;
  const place = (i: number): V3 => {
    const { at: p, parent } = rig!.joints[i]!;
    const q = parent == null ? [0, 0, 0] : rig!.joints[parent]!.at;
    return [p[0] - q[0]!, p[1] - q[1]!, p[2] - q[2]!];
  };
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
    scenes: [{ nodes: [...(rig ? [0, 1] : [0]), ...under.map((_, i) => lastBone + 1 + i)] }],
    nodes: [
      { mesh: 0, ...(rig ? { skin: 0 } : {}) },
      ...(rig?.joints ?? []).map((j, i, all) => {
        const children = all.flatMap((c, k) => (c.parent === i ? [k + 1] : []));
        return { name: j.name, translation: place(i), ...(children.length ? { children } : {}) };
      }),
      ...under.map(({ name }, i) => ({ name, mesh: 1 + i, skin: 0 })),
    ],
    ...(bones ? { skins: [{ joints: rig.joints.map((_, i) => i + 1), inverseBindMatrices: bones.binds }], animations: bones.clips } : {}),
    meshes: [{ primitives: [bare ? { attributes: { POSITION: 0 } } : { attributes: { POSITION: 0, NORMAL: 1, TEXCOORD_0: 2, ...(bones ? { JOINTS_0: bones.joints, WEIGHTS_0: bones.weights } : {}) }, material: 0 }] }, ...more],
    accessors: [
      { bufferView: 0, componentType: 5126, count, type: "VEC3", min: axis(Math.min), max: axis(Math.max) },
      ...(bare ? [] : [{ bufferView: 1, componentType: 5126, count, type: "VEC3" }, { bufferView: 2, componentType: 5126, count, type: "VEC2" }]),
      // the picture is part 3, so the rig's parts start at 4
      ...extra.map((a, i) => ({ bufferView: 4 + i, ...a })),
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

const walks = (b: "new" | "old") => {
  const { s, rig } = walker(b);
  return glb(s, false, rig);
};
const opened = () => {
  const { s, rig } = walker("new");
  return glb(s, false, rig, underWalker());
};

/** Built once: the 3D parts read a model again whenever its buffer is another one. */
export const SAMPLE_GLB = {
  lamp: glb(lamp("new")),
  lampOld: glb(lamp("old")),
  /** The new lamp as bare geometry: shown as grey clay, like a version whose maps are not baked yet. */
  lampCut: glb(lamp("new"), true),
  crate: glb(crate()),
  barrel: glb(barrel()),
  /** Skinned, with the clips Walk and Nod. */
  walker: walks("new"),
  /** The same whose back sinks as it walks. */
  walkerOld: walks("old"),
  /** The walker saved with its inside parts. */
  walkerInside: opened(),
};

/** A sample without its picture, for tests: GLTFLoader reads a texture through the page. */
export function untextured(glb: ArrayBuffer): ArrayBuffer {
  const n = new DataView(glb).getUint32(12, true);
  const j = JSON.parse(new TextDecoder().decode(new Uint8Array(glb, 20, n)));
  delete j.materials[0].pbrMetallicRoughness.baseColorTexture;
  delete j.textures;
  delete j.images;
  const out = glb.slice(0);
  new Uint8Array(out).set(new TextEncoder().encode(JSON.stringify(j).padEnd(n, " ")), 20);
  return out;
}
