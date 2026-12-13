export type StepState = "done" | "now" | "todo" | "failed";

/** Each step's state: finished ones done, the next one running (or failed / left when the make ended early). */
export function stepStates(count: number, done: number, state: "running" | "stopping" | "done" | "failed" | "stopped"): StepState[] {
  return Array.from({ length: count }, (_, i) => {
    if (i < done || state === "done") return "done";
    if (i === done) return state === "failed" ? "failed" : state === "stopped" ? "todo" : "now";
    return "todo";
  });
}
