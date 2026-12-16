export type StepState = "done" | "now" | "todo";

/** Each step's state: finished ones done, the next one running. */
export function stepStates(count: number, done: number): StepState[] {
  return Array.from({ length: count }, (_, i) => (i < done ? "done" : i === done ? "now" : "todo"));
}
