// The Workbench's six stages mapped onto make-asset's flow (app/core/src/flow.rs says the same in Rust), the
// route that makes every screen state reachable by URL, and the stage's buttons.
import { MAPS, type BakeMap } from "../kit/map-chips/chips";
import { STAGES } from "../kit/stage-picker/logic";
import { LIGHTS, type Light, type Tool } from "../kit/viewport-toolbar/tools";

export type StageId = "concept" | "generate" | "reduce" | "bake" | "judge" | "export";
export const STAGE_IDS: StageId[] = ["concept", "generate", "reduce", "bake", "judge", "export"];

/** The flow steps each stage runs, in make-asset's order. Empty: not in the flow yet. */
export const STAGE_STEPS: Record<StageId, string[]> = {
  concept: [],
  generate: [],
  reduce: ["reduce", "unwrap"],
  bake: ["unspill", "delight", "parts", "bake"],
  judge: ["inspect"],
  export: ["master", "sbox", "unreal", "roblox", "verify"],
};

export const inFlow = (s: StageId) => STAGE_STEPS[s].length > 0;
export const stageLabel = (s: StageId) => STAGES.find((x) => x.value === s)!.label;
export const stageBlurb = (s: StageId) => STAGES.find((x) => x.value === s)!.blurb ?? "";
export const stageNumber = (s: StageId) => STAGE_IDS.indexOf(s) + 1;

/** The header's primary button. */
export const runLabel = (s: StageId) => `Run ${stageLabel(s)}`;

/** The inspector's foot: Back and Next, as design-ui.md names them. */
export function footButtons(s: StageId): { back: string; backTo: StageId | null; next: string; nextTo: StageId | null; nextRuns: boolean } {
  const i = STAGE_IDS.indexOf(s);
  const prev = STAGE_IDS[i - 1] ?? null;
  const next = STAGE_IDS[i + 1] ?? null;
  if (s === "concept") return { back: "Open sheet", backTo: null, next: `Next: ${stageLabel("generate")}`, nextTo: "generate", nextRuns: false };
  if (s === "judge") return { back: `Back to ${stageLabel(prev!)}`, backTo: prev, next: "Accept, export", nextTo: "export", nextRuns: false };
  if (s === "export") return { back: `Back to ${stageLabel(prev!)}`, backTo: prev, next: "Export master GLB", nextTo: null, nextRuns: true };
  return { back: `Back to ${stageLabel(prev!)}`, backTo: prev, next: `Next: ${stageLabel(next!)}`, nextTo: next, nextRuns: false };
}

/** Which file the viewport draws in each stage (relative to the asset folder). */
export function viewportFile(s: StageId, stem: string, settings: Record<string, unknown>): string | null {
  if (s === "concept") return null; // the reference picture instead
  if (s === "generate") return typeof settings.paint === "string" ? settings.paint : null;
  if (s === "reduce") return "out/cut.glb";
  if (s === "export") return `out/export/${stem}/master.glb`;
  return `out/${stem}.glb`;
}

export type Route = { stage: StageId; map: BakeMap | null; tool: Tool | null; light: Light | null; asset: string | null };

/** `#/workbench?stage=bake&map=normal&tool=wire&light=lantern&asset=/path`. Unknown values are ignored. */
export function parseRoute(hash: string): Route {
  const q = new URLSearchParams(hash.split("?")[1] ?? "");
  const pick = <T extends string>(k: string, ok: readonly T[]): T | null => {
    const v = q.get(k);
    return v && (ok as readonly string[]).includes(v) ? (v as T) : null;
  };
  return {
    stage: pick("stage", STAGE_IDS) ?? "reduce",
    map: pick("map", MAPS),
    tool: pick("tool", ["orbit", "frame", "wire", "light", "compare"] as const),
    light: pick("light", LIGHTS.map((l) => l.value)),
    asset: q.get("asset"),
  };
}

export function routeHash(r: Partial<Route>): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(r)) if (v) q.set(k, String(v));
  const s = q.toString();
  return `#/workbench${s ? `?${s}` : ""}`;
}

/** Is this hash the Workbench (the app's own screen) rather than a lab page? */
export const isWorkbench = (hash: string) => hash === "" || hash === "#" || hash === "#/" || hash.startsWith("#/workbench");
