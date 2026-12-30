import { expect, test } from "bun:test";
import held from "../../../../../stages/edit/tests/explain_rules.json";
import type { HeatKind } from "../../../api/contract";
import { SAMPLE_EXPLAINED } from "../../../api/samples";
import { SAMPLE_HEAT, SAMPLE_MEASURED } from "../../../lab/sampleHeat";
import { SAMPLE_GLB, untextured } from "../../../lab/sampleMeshes";
import { parseGlb } from "../../psx-viewport/prepare";
import { numbered, skinOf, trianglesOf } from "./order";
import { changeStrength, KIND, parseHeat, rowOf, strength, valueOf } from "./rules";

/** A .glb of a document whose bytes are all zero. */
function zeros(gltf: object, bytes: number): ArrayBuffer {
  const text = JSON.stringify(gltf);
  const head = new TextEncoder().encode(text.padEnd(Math.ceil(text.length / 4) * 4, " "));
  const out = new Uint8Array(28 + head.length + bytes);
  const v = new DataView(out.buffer);
  [0x46546c67, 2, out.length, head.length, 0x4e4f534a].forEach((n, i) => v.setUint32(i * 4, n, true));
  out.set(head, 20);
  v.setUint32(20 + head.length, bytes, true);
  v.setUint32(24 + head.length, 0x004e4942, true);
  return out.buffer;
}

test("the skin's triangles are numbered as explain.py numbers them", async () => {
  const skin = skinOf((await parseGlb(zeros(held.gltf, held.bytes))).scene);
  expect(skin.map(trianglesOf)).toEqual(held.skin);
  expect(numbered(skin)).toEqual({ starts: [0, 2, 5, 6, 10], count: 14 });
  // what is under the skin is not of it
  const inside = skinOf((await parseGlb(untextured(SAMPLE_GLB.walkerInside))).scene);
  expect(inside.map(trianglesOf)).toEqual([96]);
});

test("a heat file is the one explain.py writes", () => {
  const f = parseHeat(new Uint8Array(held.heat.hex.match(/../g)!.map((h) => parseInt(h, 16))).buffer);
  expect([f.triangles, f.moments, Object.keys(f.planes)]).toEqual([2, 2, ["stretch", "moved"]]);
  const at = (kind: HeatKind, row: number, t: number) => valueOf(f.planes[kind]![row * 2 + t]!, kind);
  for (const [kind, rows] of Object.entries(held.heat.values) as [HeatKind, number[][]][])
    rows.forEach((row, k) => row.forEach((v, t) => expect(at(kind, k, t)).toBeCloseTo(Math.min(v, KIND[kind].full), 1)));
  expect(at("stretch", rowOf(0, 2, true), 0)).toBeCloseTo(0.5);
  expect(() => parseHeat(new ArrayBuffer(8))).toThrow();
});

test("the now's file says where it got better or worse", () => {
  const f = parseHeat(new Uint8Array(held.change.hex.match(/../g)!.map((h) => parseInt(h, 16))).buffer);
  expect([Object.keys(f.planes), Object.keys(f.changes)]).toEqual([["stretch", "moved"], ["stretch"]]);
  // the first plane of three rows of two: no change, then worse and much better; the worst of each last
  expect([...f.changes.stretch!].map((b) => Math.sign(changeStrength(b)))).toEqual([0, 1, -1, -1, -1, 1]);
  for (const [byte, want] of held.change.strengths as [number, number][]) expect(Math.abs(changeStrength(byte) - want)).toBeLessThan(0.02);
});

test("strengths and rows are explain.py's", () => {
  for (const [kind, byte, want] of held.strengths as [HeatKind, number, number][]) expect(Math.abs(strength(byte, kind) - want)).toBeLessThan(0.02);
  for (const [at, moments, want] of held.rows as [number, number, number][]) expect(rowOf(at, moments)).toBe(want);
});

test("the lab's sample measurements fit its models and its presentation", async () => {
  expect(SAMPLE_MEASURED.map((m) => m.item)).toEqual(SAMPLE_EXPLAINED.items.map((_, i) => i + 1));
  const [clip] = SAMPLE_MEASURED[0]!.clips;
  for (const side of ["before", "now"] as const) {
    const m = clip![side]!;
    const f = parseHeat(SAMPLE_HEAT[m.heat!]!);
    const file = SAMPLE_EXPLAINED.items[0]![side]!.file as keyof typeof SAMPLE_GLB;
    expect(numbered(skinOf((await parseGlb(untextured(SAMPLE_GLB[file]))).scene)).count).toBe(f.triangles);
    expect([m.triangles, clip!.moments]).toEqual([f.triangles, f.moments]);
    expect(Object.values(m.kinds).every((k) => k!.curve.length === f.moments)).toBe(true);
    expect(Object.keys(m.kinds)).toEqual(Object.keys(f.planes));
    expect(Object.keys(f.changes)).toEqual(side === "now" ? Object.keys(clip!.changed) : []);
  }
});
