// Viewport toolbar logic (docs/design-ui.md, "Viewport toolbar" and the stage picker's side effects).

export type Tool = "orbit" | "frame" | "wire" | "light" | "compare";
export type Light = "noon" | "lantern" | "overcast";

export const LIGHTS: { value: Light; label: string }[] = [
  { value: "noon", label: "Noon sun" },
  { value: "lantern", label: "Lantern" },
  { value: "overcast", label: "Overcast" },
];

export type ViewState = { tool: Tool; light: Light; flyoutOpen: boolean };

/** Picking a light closes the flyout. Outside Judge it makes Light the active tool; in Judge Compare stays. */
export function pickLight(s: ViewState, light: Light, inJudge: boolean): ViewState {
  return { tool: inJudge && s.tool === "compare" ? "compare" : "light", light, flyoutOpen: false };
}

/**
 * Picking a stage: the light flyout closes; entering Judge switches the tool to Compare; leaving Judge while
 * Compare is on switches it to Orbit.
 */
export function afterStageChange(s: ViewState, from: string, to: string, judge = "judge"): ViewState {
  let tool = s.tool;
  if (to === judge) tool = "compare";
  else if (from === judge && tool === "compare") tool = "orbit";
  return { ...s, tool, flyoutOpen: false };
}

/** The viewport status tag for the current tool and stage. */
export function viewportMode(s: ViewState, mapShown?: string | null): string {
  if (s.tool === "wire") return "WIRE";
  if (mapShown) return mapShown.toUpperCase();
  return LIGHTS.find((l) => l.value === s.light)!.label.toUpperCase();
}
