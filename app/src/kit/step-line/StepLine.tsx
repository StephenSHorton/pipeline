// Step line (docs/design-ui.md, "While a make runs"): one plain line of the steps that really run, ticked as they finish,
// with Stop at its end, and under it the one bar for the whole make (D30). The bar only moves forward: the core works it
// out (app/core/src/progress.rs). Not boxes, not clickable.
// Look: bencho `thinking` and `progress-tracker` were read earlier (Bencho Pro; lists and checkboxes, which design-ui.md
// rules out). Searched again for the bar ("single progress bar with step labels"): by their descriptions `step-player` and
// `progress` are a player and a scrubber. Written here, with the kit's 75 % dither bar. Behaviour: Stop is the kit Button, the bar a UI SDK Progress; the line itself is
// display-only (an ordered list with aria-current on the running step).
import { Progress, ProgressIndicator, ProgressTrack } from "@ui-sdk/react/progress";
import { Check } from "lucide-react";
import { Button } from "../button/Button";
import { stepStates } from "./steps";
import "./step-line.css";

type Props = {
  /** The steps of this make, in order ("Drawing", "Building in 3D", ...). */
  steps: string[];
  /** How many have finished. */
  done: number;
  /** How far the whole make is, 0 to 1. */
  value: number;
  /** It draws or builds in 3D, which can take over an hour: say so. */
  long?: boolean;
  state: "running" | "stopping";
  onStop: () => void;
  /** Others wait in line: Stop stops this one only. */
  waiting?: boolean;
  /** The version being made, for the label: "Making Version 5". */
  n: number;
};

export function StepLine({ steps, done, value, long, state, onStop, waiting, n }: Props) {
  const st = stepStates(steps.length, done);
  const pct = Math.round(value * 1000) / 10;
  return (
    <div className="stl" data-state={state}>
      <div className="stl-row">
        <ol className="stl-steps" aria-label={`Making Version ${n}`}>
          {steps.map((s, i) => (
            <li key={s} data-step={st[i]} aria-current={st[i] === "now" ? "step" : undefined}>
              {st[i] === "done" && <Check size={13} strokeWidth={2.5} aria-label="done:" />}
              {s}
            </li>
          ))}
        </ol>
        <span className="stl-say">
          {long && "Can take over an hour. "}
          <span className={long ? "stl-more" : undefined}>You can leave it running.</span>
        </span>
        <Button className="stl-stop" disabled={state === "stopping"} onClick={onStop} title={waiting ? "Stops this one. The next in line then starts." : undefined}>
          {state === "stopping" ? "Stopping" : "Stop"}
        </Button>
      </div>
      <Progress value={pct} aria-label={`Version ${n}, the whole make`} format={(v: number) => `${Math.round(v)}%`}>
        <ProgressTrack className="stl-track">
          <ProgressIndicator className="stl-bar" />
        </ProgressTrack>
      </Progress>
    </div>
  );
}
