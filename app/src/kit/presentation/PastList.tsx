// The presentations still kept (docs/decisions.md D79), the newest first: a press opens one again. A thread of rounds is one line.
// Bencho: searched "list of past sessions or recent documents rows with title and time" (nothing close); the look is the set
// menu's rows on a panel. Behaviour: UI SDK Button per row, soft scroll.
import { Button as SdkButton } from "@ui-sdk/react/button";
import type { KeptPresentation } from "../../api/contract";
import { SoftScroll } from "../soft-scroll/SoftScroll";
import { timeSaid } from "./talk";
import "./past-list.css";

const count = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;
/** "3 models · round 2 · 4 open marks" */
export const keptLine = (p: KeptPresentation): string =>
  [count(p.items, "model"), p.rounds > 1 || p.round > 1 ? `round ${p.round}` : null, p.open_marks ? count(p.open_marks, "open mark") : null].filter(Boolean).join(" · ");

export function PastList({ list, onOpen }: { list: KeptPresentation[]; onOpen: (id: string) => void }) {
  return (
    <SoftScroll className="ppl">
      <ul>
        {list.map((p) => (
          <li key={p.id}>
            <SdkButton className="ppl-row" onClick={() => onOpen(p.id)}>
              <span className="ppl-title" data-new={p.waiting || undefined}>
                {p.title}
                <span className="ppl-sub mono">{keptLine(p)}</span>
              </span>
              <span className="ppl-by">
                {p.by}
                <time className="ppl-sub mono" dateTime={p.at}>
                  {timeSaid(p.at)}
                </time>
              </span>
            </SdkButton>
          </li>
        ))}
      </ul>
    </SoftScroll>
  );
}
