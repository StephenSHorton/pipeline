// The texture size picker's rules (docs/decisions.md D28), kept free of React so bun tests cover them. The list is
// app/texture-size.json, which the core checks a pick against (core/src/texture.rs).
import sizes from "../../../texture-size.json";

export const SIZES: number[] = sizes.choices;
/** What a new asset starts at. */
export const NEW_ASSET_SIZE: number = sizes.new_asset;
/** stages/flow.json's own default: what a version ran with when its settings name no size. */
const FLOW_SIZE = 256;

/** The list's sizes: the ones to pick, and the shown version's own when it is another (2048). */
export function sizeChoices(own?: number | null): number[] {
  return own == null || SIZES.includes(own) ? SIZES : [...SIZES, own].sort((a, b) => a - b);
}

/** The size a version was made with; null until its settings are read. */
export function madeSize(settings: Record<string, unknown> | null | undefined): number | null {
  if (!settings) return null;
  return typeof settings.size === "number" ? settings.size : FLOW_SIZE;
}

/** The picked size, when it is a change: picking the version's own size again is none. */
export function pickedSize(pick: { n: number; size: number } | null, n: number | null, own: number | null): number | null {
  return pick && pick.n === n && own != null && pick.size !== own ? pick.size : null;
}
