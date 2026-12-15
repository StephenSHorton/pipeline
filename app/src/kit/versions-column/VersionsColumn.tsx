// Versions column (docs/design-ui.md, "Asset screen: the light table"): a nav labelled "Versions". At the top the
// reference picture, small, and the shown version's checks in one line (it opens a list only when something warned
// or failed). Then one row per version, newest first: a picture of its model, "Version N", its time (12-hour) and short
// marks only ("Went back to Version 7", Now, Before, Accepted, or its state in a word). All the pictures share one
// camera and light, so what differs between two versions shows. Arrow keys move, Enter (or a click) makes a row the
// "before".
// Look: bencho has no version list (searched "version history list timeline rows" and "version history list with
// thumbnail previews per row": reply-versions, timeline, liq-arrange, roster, image-gen; none is a list of pictures to
// pick from). Rows use the kit's "current row" recipe.
// Behaviour: UI SDK Listbox with activation="manual" (arrows browse, Enter or Space chooses, typeahead), and
// Collapsible for the checks list.
import { Collapsible, CollapsiblePanel, CollapsibleTrigger } from "@ui-sdk/react/collapsible";
import { Listbox, ListboxItem } from "@ui-sdk/react/listbox";
import { ChevronDown, Undo2 } from "lucide-react";
import { useEffect, useId, useRef } from "react";
import type { CheckCounts, Version } from "../../api/contract";
import { ignoreHeld } from "../held";
import { PixelGrid } from "../pixel-loader/PixelLoader";
import { keepInSight } from "../soft-scroll/keep";
import { SoftScroll } from "../soft-scroll/SoftScroll";
import { type Thumb, unfinished } from "../version-thumbs/thumbs";
import { checksLine, checksOpenable, newestFirst, rowTime, stateWord } from "../words";
import "./versions-column.css";

export type CheckItem = { level: "warn" | "fail"; text: string };

type Props = {
  versions: Version[];
  /** Each version's picture (useThumbs): a URL, null when it has no model, undefined while it is being made. */
  thumbs: Record<number, Thumb>;
  /** Filled with the versions whose rows are on screen, so their pictures are made first. */
  seen?: { current: Set<number> };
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

/** What a row shows where its picture goes. A version with no picture says its state here, in words. */
function Picture({ v, thumb }: { v: Version; thumb: Thumb }) {
  if (v.state === "running")
    return (
      <span className="vcol-pic" aria-hidden="true">
        <PixelGrid />
      </span>
    );
  if (typeof thumb === "string")
    return (
      <span className="vcol-pic">
        <img src={thumb} alt="" draggable={false} />
      </span>
    );
  return (
    <span className="vcol-pic" data-empty={true}>
      {thumb === undefined && !unfinished(v) ? (
        <span className="mono" aria-hidden="true">
          loading
        </span>
      ) : (
        <>
          {stateWord(v) && (
            <span className="vcol-state" data-state={v.state}>
              {stateWord(v)}
            </span>
          )}
          {!unfinished(v) && <span>No model</span>}
        </>
      )}
    </span>
  );
}

export function VersionsColumn({ versions, thumbs, seen, before, now, onBeforeChange, reference, checks, checkItems = [], checksOpen, force }: Props) {
  const rows = newestFirst(versions);
  const id = useId();
  const list = useRef<HTMLDivElement>(null);
  const ns = rows.map((v) => v.n).join();
  useEffect(() => {
    if (!seen) return;
    const io = new IntersectionObserver((es) => {
      for (const e of es) {
        const n = Number((e.target as HTMLElement).dataset.n);
        if (e.isIntersecting) seen.current.add(n);
        else seen.current.delete(n);
      }
    });
    for (const r of list.current!.querySelectorAll(".vcol-row")) io.observe(r);
    return () => io.disconnect();
  }, [seen, ns]);
  const ready = rows.every((v) => unfinished(v) || thumbs[v.n] !== undefined);
  return (
    <nav className="vcol" aria-label="Versions" data-ready={ready || undefined}>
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
        ref={list}
        onKeyDownCapture={ignoreHeld}
        // the Listbox scrolls only itself; here the soft scroll around it moves
        onFocus={(e) => keepInSight((e.target as HTMLElement).closest(".vcol-row"))}
        className="vcol-list"
        aria-labelledby={`${id}-head`}
        aria-describedby={`${id}-hint`}
        activation="manual"
        value={before == null ? null : String(before)}
        onValueChange={(v) => v != null && onBeforeChange(Number(v))}
      >
        {rows.map((v) => {
          // said once: in the picture's place when there is none, else here
          const word = v.state === "running" || typeof thumbs[v.n] === "string" ? stateWord(v) : null;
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
              {/* the name comes first, so typing "version 7" finds its row; the picture is drawn on the left */}
              <span className="vcol-words">
                <span className="vcol-name mono">Version {v.n}</span>
                <span className="vcol-time mono">{rowTime(v)}</span>
                {word && (
                  <span className="vcol-state" data-state={v.state}>
                    {word}
                  </span>
                )}
                {v.went_back_to != null && (
                  <span className="vcol-back">
                    <Undo2 size={12} strokeWidth={2} aria-hidden="true" />
                    <span>
                      Went back to <span className="vcol-whole">Version {v.went_back_to}</span>
                    </span>
                  </span>
                )}
                <span className="vcol-tags">
                  {v.n === now && <span className="vcol-tag mono" data-tag="now">Now</span>}
                  {v.n === before && <span className="vcol-tag mono" data-tag="before">Before</span>}
                  {v.accepted && <span className="vcol-tag mono" data-tag="accepted">Accepted</span>}
                </span>
              </span>
              <Picture v={v} thumb={thumbs[v.n]} />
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
