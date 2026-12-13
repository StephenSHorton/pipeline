import { RunLog } from "../../kit/run-log/RunLog";
import { reduceRun, type RunEventLike, type RunView } from "../../kit/run-log/steps";
import { Button } from "../../kit/button/Button";
import { Page, State } from "../State";

function play(events: RunEventLike[]): RunView {
  return events.reduce<RunView | null>((v, e) => reduceRun(v, e, "Run · Export"), null)!;
}
const start: RunEventLike = { kind: "started", run: 1, commands: ["make-asset ASSET --start-at master --stop-after verify"], steps: ["master", "sbox", "unreal", "roblox", "verify"] };
const log = (line: string): RunEventLike => ({ kind: "log", run: 1, stream: "stdout", line });
const prog = (step: string, index: number): RunEventLike => ({ kind: "progress", run: 1, step, index, total: 5 });

export function RunLogLab() {
  const running = play([start, prog("master", 0), log("+ py master.py ..."), log("  ok    [glb] placeholder line"), prog("sbox", 1), log("+ py export_sbox.py ...")]);
  const done = play([
    start, prog("master", 0), log("  ok    [a] placeholder"), log("  warn  [b] placeholder"), prog("sbox", 1), prog("unreal", 2), prog("roblox", 3), prog("verify", 4),
    log("ok   [x] placeholder"), { kind: "finished", run: 1, ok: true, code: 0, cancelled: false, error: null },
  ]);
  const failed = play([start, prog("master", 0), log("  FAIL  [c] placeholder"), { kind: "finished", run: 1, ok: false, code: 1, cancelled: false, error: "python stopped with exit status: 1" }]);
  const cancelled = play([start, prog("master", 0), { kind: "finished", run: 1, ok: false, code: null, cancelled: true, error: null }]);
  return (
    <Page
      title="Run log"
      intro="One row per flow step of a run, from the app's run events; each row is a UI SDK Collapsible holding its output, the bar a UI SDK Progress. The lines here are placeholders."
    >
      <State name="Running" note="master done, sbox running and open.">
        <div style={{ width: 300 }}>
          <RunLog view={running} actions={<Button variant="quiet">Cancel</Button>} />
        </div>
      </State>
      <State name="Done" note="Check counts per step; rows closed.">
        <div style={{ width: 300 }}>
          <RunLog view={done} />
        </div>
      </State>
      <State name="Failed" note="The failing step opens; the error under the list.">
        <div style={{ width: 300 }}>
          <RunLog view={failed} />
        </div>
      </State>
      <State name="Cancelled">
        <div style={{ width: 300 }}>
          <RunLog view={cancelled} />
        </div>
      </State>
    </Page>
  );
}
