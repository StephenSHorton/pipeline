// Versions column (docs/design-ui.md, "Asset screen: the light table"): a nav labelled "Versions". At the top the
// reference picture, small, and the shown version's checks in one line (it opens a list only when something warned
// or failed). Then one row per version, newest first: "Version N", its time (12-hour) or what it is doing, why it
// exists, an "Accepted" tag, and a "Went back" mark on one made by going back to an earlier version. Arrow keys move, Enter (or a click) makes a row the "before"; "now" is marked.
// Look: bencho has no version list (searched "version history list timeline rows": reply-versions, timeline,
// liq-arrange, roster; reply-versions is a pager, not a list). Rows use the kit's "current row" recipe.
// Behaviour: UI SDK Listbox with activation="manual" (arrows browse, Enter or Space chooses, typeahead), and
// Collapsible for the checks list.
import { Collapsible, CollapsiblePanel, CollapsibleTrigger } from "@ui-sdk/react/collapsible";
import { Listbox, ListboxItem } from "@ui-sdk/react/listbox";
import { ChevronDown, Undo2 } from "lucide-react";
import { useId } from "react";
import type { CheckCounts, Version } from "../../api/contract";
import { checksLine, checksOpenable, messageLine, moreChanges, newestFirst, noteLine, numberRuns, rowTime, whyText } from "../words";
import { SoftScroll } from "../soft-scroll/SoftScroll";
import "./versions-column.css";

export type CheckItem = { level: "warn" | "fail"; text: string };

type Props = {
  versions: Version[];
  /** The version shown on the left tile. */
  before: number | null;
  /** The version shown on the right tile (the newest unless picked otherwise). */
  now: number | null;
  onBeforeChange: (n: number) => void;
  /** The asset's reference picture (if any): a URL the page can show. */
  reference?: { src: string; alt: string } | null;
  /** Checks of the shown ("now") version, and the items behind any warn or fail. */
  checks: CheckCounts | null;
  checkItems?: CheckItem[];
  /** Lab only: keep the checks list open, force a row's look ("hover", "focus"). */
  checksOpen?: boolean;
  force?: Record<number, string>;
};

/** Row text with every number in mono (design-ui.md: every number is mono). */
function Words({ text }: { text: string }) {
  return (
    <>
      {numberRuns(text).map((r, i) =>
        r.mono ? (
          <span key={i} className="mono vcol-num">
            {r.text}
          </span>
        ) : (
          r.text
        ),
      )}
    </>
  );
}

export function VersionsColumn({ versions, before, now, onBeforeChange, reference, checks, checkItems = [], checksOpen, force }: Props) {
  const rows = newestFirst(versions);
  const id = useId();
  return (
    <nav className="vcol" aria-label="Versions">
      {reference && (
        <div className="vcol-ref">
          <img src={reference.src} alt={reference.alt} />
        </div>
      )}
      {checksOpenable(checks) ? (
        <Collapsible className="vcol-checks" open={checksOpen} data-level={checks!.fail ? "fail" : "warn"}>
          <CollapsibleTrigger className="vcol-checks-line mono">
            <span>{checksLine(checks)}</span>
            <ChevronDown size={14} strokeWidth={2} aria-hidden="true" />
          </CollapsibleTrigger>
          <CollapsiblePanel className="vcol-checks-list">
            <ul>
              {checkItems.map((c) => (
                <li key={c.text} data-level={c.level}>
                  <span className="mono">{c.level === "fail" ? "failed" : "look"}</span> {c.text}
                </li>
              ))}
            </ul>
          </CollapsiblePanel>
        </Collapsible>
      ) : (
        <p className="vcol-checks-line vcol-checks-plain mono">{checksLine(checks)}</p>
      )}
      <p className="section-label vcol-head" id={`${id}-head`}>
        Versions · {versions.length}
      </p>
      <SoftScroll className="vcol-scroll">
      <Listbox
        className="vcol-list"
        aria-labelledby={`${id}-head`}
        aria-describedby={`${id}-hint`}
        activation="manual"
        value={before == null ? null : String(before)}
        onValueChange={(v) => v != null && onBeforeChange(Number(v))}
      >
        {rows.map((v) => {
          const note = noteLine(v);
          const more = moreChanges(v);
          const msg = messageLine(v);
          const t = rowTime(v);
          return (
            <ListboxItem
              key={v.n}
              value={String(v.n)}
              className="vcol-row"
              data-n={v.n}
              data-state={v.state}
              data-now={v.n === now || undefined}
              data-force={force?.[v.n]}
            >
              <span className="vcol-row-top">
                <span className="vcol-name mono">Version {v.n}</span>
                <span className="vcol-time mono">{t}</span>
              </span>
              <span className="vcol-why" title={whyText(v)}>
                <Words text={whyText(v)} />
              </span>
              {more.map((m) => (
                <span key={m} className="vcol-why vcol-more">
                  <Words text={m} />
                </span>
              ))}
              {msg && (
                <span className="vcol-msg">
                  <Words text={msg} />
                </span>
              )}
              {note && (
                <span className="vcol-note">
                  <Words text={note} />
                </span>
              )}
              <span className="vcol-tags">
                {v.went_back_to != null && (
                  <span className="vcol-tag mono" data-tag="back">
                    <Undo2 size={11} strokeWidth={2} aria-hidden="true" />
                    Went back
                  </span>
                )}
                {v.n === now && <span className="vcol-tag mono" data-tag="now">Now</span>}
                {v.n === before && <span className="vcol-tag mono" data-tag="before">Before</span>}
                {v.accepted && <span className="vcol-tag mono" data-tag="accepted">Accepted</span>}
              </span>
            </ListboxItem>
          );
        })}
      </Listbox>
      </SoftScroll>
      <p className="vcol-hint" id={`${id}-hint`}>
        Arrow keys move, Enter makes it the before.
      </p>
    </nav>
  );
}
