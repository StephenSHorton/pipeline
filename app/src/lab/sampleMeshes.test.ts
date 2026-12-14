import { describe, expect, test } from "bun:test";
import { SAMPLE_GLB } from "./sampleMeshes";

type Gltf = {
  accessors: { count: number; min?: number[]; max?: number[] }[];
  bufferViews: { byteOffset: number; byteLength: number }[];
  buffers: { byteLength: number }[];
  materials?: unknown[];
  images?: { bufferView: number }[];
};

function open(b: ArrayBuffer): { json: Gltf; bin: Uint8Array } {
  const dv = new DataView(b);
  expect(dv.getUint32(0, true)).toBe(0x46546c67);
  expect(dv.getUint32(8, true)).toBe(b.byteLength);
  const n = dv.getUint32(12, true);
  const json = JSON.parse(new TextDecoder().decode(new Uint8Array(b, 20, n))) as Gltf;
  const bin = new Uint8Array(b, 28 + n);
  expect(bin.length).toBe(json.buffers[0]!.byteLength);
  return { json, bin };
}

describe("the lab's sample models", () => {
  test("each is a whole .glb with its data inside the buffer", () => {
    for (const g of Object.values(SAMPLE_GLB)) {
      const { json, bin } = open(g);
      expect(json.accessors[0]!.count % 3).toBe(0);
      for (const v of json.bufferViews) expect(v.byteOffset + v.byteLength).toBeLessThanOrEqual(bin.length);
    }
  });
  test("the three twin-view versions fill one box, so picking another keeps the camera", () => {
    const box = (g: ArrayBuffer) => {
      const a = open(g).json.accessors[0]!;
      return [...a.min!, ...a.max!].map((x) => Math.round(x * 1e4) / 1e4);
    };
    expect(box(SAMPLE_GLB.lampOld)).toEqual(box(SAMPLE_GLB.lamp));
    expect(box(SAMPLE_GLB.lampCut)).toEqual(box(SAMPLE_GLB.lamp));
  });
  test("the cut is bare; the finished one carries a PNG", () => {
    expect(open(SAMPLE_GLB.lampCut).json.materials).toBeUndefined();
    const { json, bin } = open(SAMPLE_GLB.lamp);
    const v = json.bufferViews[json.images![0]!.bufferView]!;
    expect([...bin.slice(v.byteOffset, v.byteOffset + 4)]).toEqual([137, 80, 78, 71]);
  });
});
