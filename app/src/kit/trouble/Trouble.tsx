// What went wrong with a version and what to do about it (D30, change 5): one plain sentence, a hint, Try again when it can
// help, and the tools' own words behind Details. In the middle of a tile that has no model; one row under a model that is
// there (`under`), never over it. The words and what Try again does come from the core (app/core/src/trouble.rs).
// Look: bencho has no error state for a panel (searched "error state with try again button and details": form-error,
// permission-ask, loading-state). Written here. Behaviour: the kit Button, and the what-changed line's quiet word with its
// list (UI SDK Popover) for Details.
import type { Trouble as What } from "../../api/contract";
import { Button } from "../button/Button";
import { More } from "../change-line/More";
import "./trouble.css";

export const CLAUDE_CODE = "https://claude.com/claude-code";

type Props = {
  trouble: What;
  /** It was stopped or cut off, not failed: the button says Start again. */
  stopped?: boolean;
  onAgain: () => unknown;
  /** Its Try again waits in line already. */
  inLine?: boolean;
  /** Opens Claude Code's page in the app window; null in a browser, where a link works. */
  onGetClaude?: (() => Promise<unknown>) | null;
  /** One row under the model instead of the middle of an empty tile. */
  under?: boolean;
  /** Lab only. */
  detailsOpen?: boolean;
};

export function Trouble({ trouble: t, stopped, onAgain, inLine, onGetClaude, under, detailsOpen }: Props) {
  return (
    <div className="trb" data-under={under || undefined} role="group" aria-label={t.say}>
      <p className="trb-say">{t.say}</p>
      {t.hint && <p className="trb-hint">{t.hint}</p>}
      <div className="trb-do">
        {t.get_claude && <Button onClick={() => (onGetClaude ? onGetClaude() : void window.open(CLAUDE_CODE, "_blank", "noreferrer"))}>Get Claude Code</Button>}
        {t.again && (inLine ? <span className="trb-line">Waiting in line</span> : <Button onClick={onAgain}>{stopped ? "Start again" : "Try again"}</Button>)}
        {t.details && (
          <More word="Details" side={under ? "top" : "bottom"} title="What the tools said" open={detailsOpen}>
            <pre className="trb-details mono">{t.details}</pre>
          </More>
        )}
      </div>
    </div>
  );
}
