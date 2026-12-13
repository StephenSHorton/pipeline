import { inflateSync } from "node:zlib";

// Sculta writes 8-bit RGB scanlines with the PNG Sub filter.
export function pixels(bytes: Uint8Array) {
  const png = Buffer.from(bytes);
  const stride = 1 + 3 * png.readUInt32BE(16);
  const chunks: Buffer[] = [];
  for (let i = 8; i + 12 <= png.length;) {
    const end = i + 8 + png.readUInt32BE(i);
    if (png.toString("ascii", i + 4, i + 8) === "IDAT") chunks.push(png.subarray(i + 8, end));
    i = end + 4;
  }
  const rgb = inflateSync(Buffer.concat(chunks));
  for (let i = 0; i < rgb.length; i += stride) {
    if (rgb[i] !== 1) throw new Error("Expected a Sub-filtered PNG row");
    for (let j = i + 4; j < i + stride; j++) rgb[j] += rgb[j - 3];
  }
  return (x: number, y: number) => rgb.readUIntBE(1 + y * stride + 3 * x, 3);
}
