// What heat, paint and pictures have in common (docs/decisions.md D79), free of React and three.js. The numbers are
// app/explain.json's; stages/edit/explain.py follows the same rules for the pictures an agent gets (`strength`, `row_of`,
// `read_heat` there). A change here is a change there.
import table from "../../../../explain.json";
import type { HeatKind } from "../../../api/contract";

export const KINDS = ["stretch", "moved", "twitch", "folded"] as const satisfies readonly HeatKind[];
export const KIND: Record<HeatKind, { code: number; signed: boolean; start: number; full: number; unit: string }> = table.kinds;
export const COLOURS = table.colours as { grey: string; warm: [string, string]; cold: [string, string]; agent: string; person: string };
export const LIMITS = table.limits;
export const CHANGE = table.change;

/**
 * A heat file: 32 bytes, then for each kind a plane of (moments + 1) rows of one byte a triangle. Row k is the moment
 * k / moments of the clip; the last row is every triangle's worst over the clip.
 * The now's file of two models of one mesh has a plane more for each kind both were measured for: how much better or worse
 * it got, its code CHANGE.code more, its last row the change between the two worsts.
 *   0 "PHEA"   4 u32 1 (the format)   8 u32 triangles   12 u32 moments   16 u32 planes   20 u8[12] each plane's kind code
 */
export type HeatFile = { triangles: number; moments: number; planes: Partial<Record<HeatKind, Uint8Array>>; changes: Partial<Record<HeatKind, Uint8Array>> };

const HEAD = 32;

export function parseHeat(b: ArrayBuffer): HeatFile {
  const v = new DataView(b);
  if (b.byteLength < HEAD || v.getUint32(0, false) !== 0x50484541 || v.getUint32(4, true) !== 1) throw new Error("This is not a heat file");
  const [triangles, moments, count] = [8, 12, 16].map((o) => v.getUint32(o, true)) as [number, number, number];
  const size = triangles * (moments + 1);
  if (b.byteLength !== HEAD + size * count) throw new Error("The heat file is cut short");
  const [planes, changes]: HeatFile["planes"][] = [{}, {}];
  for (let i = 0; i < count; i++) {
    const code = v.getUint8(20 + i);
    for (const [to, from] of [[planes!, 0], [changes!, CHANGE.code]] as const) {
      const kind = KINDS.find((k) => KIND[k].code + from === code);
      if (kind) to[kind] = new Uint8Array(b, HEAD + size * i, size);
    }
  }
  return { triangles, moments, planes: planes!, changes: changes! };
}

/** The row of a plane for the moment `at` (0 up to 1), or for the worst over the clip. */
export const rowOf = (at: number, moments: number, worst = false): number => (worst ? moments : Math.min(moments - 1, Math.max(0, Math.floor(at * moments + 1e-6))));

/** The share of a kind's full scale at which it starts to show. */
export const startOf = (kind: HeatKind): number => {
  const { signed, start, full } = KIND[kind];
  return signed ? Math.log(start) / Math.log(full) : start / full;
};

/**
 * How strongly a byte is drawn: 0 not at all, 1 full; under 0 is squashed (the cold colours). A signed kind's 128 is 1x,
 * 255 is `full` times and 1 is 1 / `full`, even steps of its logarithm; any other's 0 to 255 is 0 to `full`.
 */
export function strength(byte: number, kind: HeatKind): number {
  const x = KIND[kind].signed ? (byte - 128) / 127 : byte / 255;
  const from = startOf(kind);
  const s = Math.min(1, (Math.abs(x) - from) / (1 - from));
  // what is at the start shows: the first step of the dither
  return Math.abs(x) < from ? 0 : Math.sign(x) * Math.max(s, 1 / 16);
}

/** As `strength`, for how a place changed: over 0 it got worse, under 0 better. */
export function changeStrength(byte: number): number {
  const x = (byte - 128) / 127;
  const s = Math.min(1, (Math.abs(x) - CHANGE.start) / (1 - CHANGE.start));
  return Math.abs(x) < CHANGE.start ? 0 : Math.sign(x) * Math.max(s, 1 / 16);
}

/** The value a byte stands for, in the kind's unit; its last step is "this or more". */
export const valueOf = (byte: number, kind: HeatKind): number => (KIND[kind].signed ? KIND[kind].full ** (Math.max(-127, byte - 128) / 127) : (byte / 255) * KIND[kind].full);

/** The share of pixels a heat of this strength covers: the grey skin shows between them. */
export const cover = (s: number): number => (s === 0 ? 0 : Math.min(1, 0.25 + 0.75 * Math.abs(s)));

/** The 4 by 4 ordered dither: a pixel of the canvas (not of the screen) is painted where this is under its cover. */
export const BAYER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5].map((b) => (b + 0.5) / 16);

/** How much of a mark's paint reaches a place `d` radii from the nearest spot's middle: whole to 0.6, then fading. */
export const paintAt = (d: number): number => Math.min(1, Math.max(0, (1 - d) / 0.4));

/** A mark with paint on `side`. */
export const paints = (mark: { side: "before" | "now" | "both" }, side: "before" | "now"): boolean => mark.side === "both" || mark.side === side;
