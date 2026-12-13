// Step line (docs/design-ui.md, "While a make runs"): one plain mono line of the steps that really run, ticked as
// they finish, with Stop at its end. Not boxes, not clickable.
// Look: bencho `thinking` and `progress-tracker` were read (searched "step progress line ticks running steps");
// both are Bencho Pro and draw steps as a list or checkboxes, which design-ui.md rules out. Written here. The line
// itself is display-only (an ordered list with aria-current on the running step); Stop is a UI SDK Button.
import { Check } from "lucide-react";
import { Button } from "../button/Button";
import { stepStates } from "./steps";
import "./step-line.css";

type Props = {
  /** The steps of this make, in order ("Clean source", "Cut to budget", ...). */
  steps: string[];
  /** How many have finished. */
  done: number;
  /** "running", or how it ended. */
  state: "running" | "stopping" | "done" | "failed" | "stopped";
  onStop?: () => void;
  /** The version being made, for the label: "Making Version 5". */
  n: number;
};

export function StepLine({ steps, done, state, onStop, n }: Props) {
  const st = stepStates(steps.length, done, state);
  return (
    <div className="stl" data-state={state}>
      <ol className="stl-steps mono" aria-label={`Making Version ${n}`}>
        {steps.map((s, i) => (
          <li key={s} data-step={st[i]} aria-current={st[i] === "now" ? "step" : undefined}>
            {st[i] === "done" && <Check size={12} strokeWidth={3} aria-label="done:" />}
            {st[i] === "failed" && <span className="stl-x">failed:</span>}
            {s}
          </li>
        ))}
      </ol>
      {(state === "running" || state === "stopping") && onStop && (
        <Button variant="quiet" className="stl-stop" disabled={state === "stopping"} onClick={onStop}>
          {state === "stopping" ? "Stopping" : "Stop"}
        </Button>
      )}
      {state === "stopped" && <span className="stl-end mono">stopped</span>}
    </div>
  );
}
