// PSX viewport logic, kept free of three.js so bun tests can cover it (docs/design-ui.md, "Viewport").
import type { BakeMap } from "../map-chips/chips";
import { LIGHTS, type Light } from "../viewport-toolbar/tools";

/** What the viewport draws: the lit model, or one bake map shown flat on it. */
export type ViewMode = "lit" | BakeMap;

/** A light's direction: azimuth round the model and elevation above the ground, both in degrees. */
export type LightDir = { az: number; el: number };

/** Each light's starting direction. The user moves the light with the Light tool; these are where each starts. */
export const LIGHT_START: Record<Light, LightDir> = {
  noon: { az: 35, el: 62 },
  lantern: { az: -50, el: 18 },
  overcast: { az: 10, el: 80 },
};

/** The rig per light: key colour and strength, fill (sky and ground) and whether the key is a point lamp. */
export type Rig = {
  key: { color: [number, number, number]; intensity: number; point: boolean };
  sky: [number, number, number];
  ground: [number, number, number];
  fill: number;
};

export const RIGS: Record<Light, Rig> = {
  noon: { key: { color: [1, 0.96, 0.88], intensity: 3.2, point: false }, sky: [0.75, 0.82, 1], ground: [0.32, 0.28, 0.24], fill: 0.55 },
  lantern: { key: { color: [1, 0.68, 0.36], intensity: 7, point: true }, sky: [0.16, 0.18, 0.26], ground: [0.06, 0.05, 0.04], fill: 0.35 },
  overcast: { key: { color: [0.92, 0.95, 1], intensity: 0.9, point: false }, sky: [0.86, 0.9, 1], ground: [0.42, 0.42, 0.4], fill: 1.9 },
};

/** Unit vector for a light direction, y up (glTF). Azimuth 0 looks from +z. */
export function dirVector({ az, el }: LightDir): [number, number, number] {
  const a = (az * Math.PI) / 180;
  const e = (el * Math.PI) / 180;
  return [Math.cos(e) * Math.sin(a), Math.sin(e), Math.cos(e) * Math.cos(a)];
}

/** A drag with the Light tool: dx, dy in pixels over a viewport `w` wide. Full width turns the light once round. */
export function dragLight(d: LightDir, dx: number, dy: number, w: number): LightDir {
  let az = d.az + (dx / Math.max(1, w)) * 360;
  az = ((((az + 180) % 360) + 360) % 360) - 180;
  const el = Math.min(89, Math.max(-10, d.el - (dy / Math.max(1, w)) * 180));
  return { az: Math.round(az), el: Math.round(el) };
}

/** The mono status line, top left: "PSX PREVIEW · 256 PX · NEAREST · NOON SUN" (or the map, or WIRE). */
export function statusLine(tex: number | null, mode: ViewMode, light: Light, wire: boolean): string {
  const what = wire ? "WIRE" : mode === "lit" ? LIGHTS.find((l) => l.value === light)!.label.toUpperCase() : mapName(mode);
  return ["PSX PREVIEW", tex ? `${tex} PX` : "NO TEXTURE", "NEAREST", what].join(" · ");
}

export function mapName(m: BakeMap): string {
  return m === "ao" ? "AO" : m.toUpperCase();
}

/** "1,106 TRIS" for the top right. */
export function triLabel(n: number | null): string {
  return n == null ? "— TRIS" : `${n.toLocaleString("en-US")} TRIS`;
}

/** Which channel of which glTF texture a bake map lives in. */
export const MAP_SOURCE: Record<BakeMap, { texture: "map" | "roughnessMap" | "normalMap" | "aoMap" | "metalnessMap"; channel: "rgb" | "r" | "g" | "b" }> = {
  albedo: { texture: "map", channel: "rgb" },
  roughness: { texture: "roughnessMap", channel: "g" },
  normal: { texture: "normalMap", channel: "rgb" },
  ao: { texture: "aoMap", channel: "r" },
  metallic: { texture: "metalnessMap", channel: "b" },
};

/**
 * Camera distance that fits a sphere of `radius` in a vertical field of view `fovDeg` at aspect `aspect`, with
 * `margin` (1.0 = touching).
 */
export function frameDistance(radius: number, fovDeg: number, aspect: number, margin = 1.25): number {
  const v = (fovDeg * Math.PI) / 360;
  const h = Math.atan(Math.tan(v) * Math.max(0.1, aspect));
  return (radius * margin) / Math.sin(Math.min(v, h));
}
