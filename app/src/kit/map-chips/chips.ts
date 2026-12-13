// Bake map chips logic (docs/design-ui.md, "Bake map chips").

export const MAPS = ["albedo", "roughness", "normal", "ao", "metallic"] as const;
export type BakeMap = (typeof MAPS)[number];
export const MAP_LABEL: Record<BakeMap, string> = {
  albedo: "Albedo",
  roughness: "Roughness",
  normal: "Normal",
  ao: "AO",
  metallic: "Metallic",
};
/** Metallic starts off: lean PBR has metallic only on metal. */
export const DEFAULT_ON: BakeMap[] = ["albedo", "roughness", "normal", "ao"];

/**
 * Which map the viewport shows after the chips change. Turning a map on shows it. Turning off the shown map
 * falls back to the first map still on (in chip order), or null when none is on.
 */
export function previewAfter<T extends string>(order: readonly T[], before: readonly T[], after: readonly T[], shown: T | null): T | null {
  const added = after.find((m) => !before.includes(m));
  if (added) return added;
  if (shown && after.includes(shown)) return shown;
  return order.find((m) => after.includes(m)) ?? null;
}
