// Six-stage picker motion numbers (docs/design-ui.md, "Stage picker").

/** Scale of the selected pill once the jelly settles, and of every other pill. */
export const SELECTED_SCALE = 1.16;
export const REST_SCALE = 0.95;
/** Extra room, in px, every neighbour moves beyond half the selected pill's growth. */
export const BARGE = 6;
/** Delay per step of distance from the selected pill, so the push ripples outward. */
export const STAGGER_MS = 22;

/**
 * How far each pill slides along x to make room for the selected one: away from it by half the selected
 * pill's growth plus BARGE. The selected pill itself stays put.
 */
export function pushOffsets(widths: number[], selected: number): number[] {
  const w = widths[selected] ?? 0;
  const push = (w * (SELECTED_SCALE - 1)) / 2 + BARGE;
  return widths.map((_, i) => (i === selected ? 0 : Math.sign(i - selected) * push));
}

/** Delay in ms before pill `i` starts moving when `selected` is picked. */
export function rippleDelay(i: number, selected: number): number {
  return Math.abs(i - selected) * STAGGER_MS;
}

export type Stage = { value: string; label: string; blurb?: string; disabled?: boolean };

/** The six stages and blurbs from the reference screen. */
export const STAGES: Stage[] = [
  { value: "concept", label: "Concept", blurb: "Four-view drawing sheet from the set's shared style brief." },
  { value: "generate", label: "Generate", blurb: "Dense source mesh from the sheet, TRELLIS.2 on this Mac." },
  { value: "reduce", label: "Reduce", blurb: "Cut to the PSX triangle budget, keep the silhouette." },
  { value: "bake", label: "Bake", blurb: "Albedo with light removed, roughness, normal, AO at 128 to 256 px." },
  { value: "judge", label: "Judge", blurb: "PSX look under three lights, against the reference." },
  { value: "export", label: "Export", blurb: "Master GLB, then s&box, Unreal and Roblox." },
];
