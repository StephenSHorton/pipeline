// The run log: one row per flow step of the run, each waiting, running, done or failed, with its checker counts;
// press a row to open its output lines. Look and idea: bencho `agent-run` (a row per tool call that spins while
// out and closes into a check, press to open its output) and `progress-tracker` (count and bar), both Bencho Pro:
// rebuilt here in the Dither look, no code copied. Behaviour: each row is a UI SDK Collapsible (trigger with
// aria-expanded, panel); the bar is a UI SDK Progress.
import { Collapsible, CollapsiblePanel, CollapsibleTrigger } from "@ui-sdk/react/collapsible";
import { Progress, ProgressIndicator, ProgressTrack } from "@ui-sdk/react/progress";
import type { ReactNode } from "react";
import { type RunView, runPercent } from "./steps";
import "./run-log.css";

const STATUS: Record<RunView["status"], string> = { running: "Running", ok: "Done", failed: "Failed", cancelled: "Cancelled" };

type Props = {
  view: RunView;
  /** Which steps start open; default the running one and any that failed. */
  open?: string[];
  actions?: ReactNode;
};

export function RunLog({ view, open, actions }: Props) {
  const pct = runPercent(view);
  return (
    <div className="rlg" data-status={view.status}>
      <div className="rlg-head">
        <span className="rlg-title">{view.title}</span>
        <span className="rlg-status mono">
          {STATUS[view.status]} · {pct}%
        </span>
        {actions}
      </div>
      <Progress className="rlg-progress" value={pct} aria-label={`${view.title}: ${STATUS[view.status]}`}>
        <ProgressTrack className="rlg-track">
          <ProgressIndicator className="rlg-bar" />
        </ProgressTrack>
      </Progress>
      {view.preamble.length > 0 && <pre className="rlg-pre mono">{view.preamble.slice(-6).join("\n")}</pre>}
      <ul className="rlg-steps">
        {view.steps.map((s) => {
          const c = s.checks;
          const startOpen = open ? open.includes(s.step) : s.state === "running" || s.state === "failed";
          return (
            <li key={s.step}>
              <Collapsible className="rlg-step" defaultOpen={startOpen} data-state={s.state}>
                <CollapsibleTrigger className="rlg-row" disabled={!s.lines.length}>
                  <i className="rlg-glyph" aria-hidden="true" />
                  <span className="rlg-name mono">{s.step}</span>
                  <span className="rlg-counts mono">
                    {c.ok + c.note + c.warn + c.fail > 0 && (
                      <>
                        {c.ok} ok{c.warn ? ` · ${c.warn} warn` : ""}
                        {c.fail ? <b> · {c.fail} FAIL</b> : ""}
                      </>
                    )}
                    {s.state === "waiting" ? "waiting" : s.state === "cancelled" ? "cancelled" : ""}
                  </span>
                </CollapsibleTrigger>
                <CollapsiblePanel className="rlg-panel">
                  <pre className="rlg-lines mono">{s.lines.join("\n")}</pre>
                </CollapsiblePanel>
              </Collapsible>
            </li>
          );
        })}
      </ul>
      {view.error && <p className="rlg-error mono">{view.error}</p>}
    </div>
  );
}
