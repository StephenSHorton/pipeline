// Versions column (docs/design-ui.md, "Asset screen: the light table"): a nav labelled "Versions". At the top the
// reference picture, small. Then one row per version, newest first: a picture of its model, "Version N", its day and time
// (12-hour), short marks only ("Went back to Version 7", Accepted, or its state in a word) and the Before / Now switch
// that puts it on the left or the right (D30). All the pictures share one camera and light, so what differs between two
// versions shows. Up and Down move, Left makes a row the Before (as Enter and a click on the row do), Right the Now.
// Look: bencho has no version list (searched "version history list timeline rows" and "version history list with
// thumbnail previews per row": reply-versions, timeline, liq-arrange, roster, image-gen; none is a list of pictures to
// pick from). Rows use the kit's "current row" recipe.
// Behaviour: UI SDK Listbox with activation="manual" (Up and Down browse, Enter or Space chooses, typeahead). An option may
// not hold buttons, so the switch is the pointer's way to what Left and Right do on the row, and is hidden from assistive
// tech; the row's own name says which side it is on.
// An AI editing this asset (D36) has one row on top, where a make being made stands: "Claude Code is editing from Version 2",
// its last change and its newest look, and one action, Stop (closes the session without saving). It is not an option of the
// list (it holds a button, and there is no version to pick yet): a group before it, with the kit Button. Hand-rolled: bencho
// has nothing close (searched "live activity row: an agent working now with its last action, a picture and a stop button":
// agent-run is a log of tool calls, the rest are other things).
import { Listbox, ListboxItem } from "@ui-sdk/react/listbox";
import { Undo2 } from "lucide-react";
import { useEffect, useId, useRef } from "react";
import type { EditSession, Version, VersionEntry } from "../../api/contract";
import { ignoreHeld } from "../held";
import { PixelGrid } from "../pixel-loader/PixelLoader";
import { keepInSight } from "../soft-scroll/keep";
import { SoftScroll } from "../soft-scroll/SoftScroll";
import { type Thumb, unfinished } from "../version-thumbs/thumbs";
import { Button } from "../button/Button";
import { editedWords, editingWords, newestFirst, rowTime, stateWord } from "../words";
import "./versions-column.css";

export type Side = "before" | "now";
/** `trouble` tells a note being read from one nobody can read. */
type Row = Version & Pick<VersionEntry, "trouble">;

type Props = {
  versions: Row[];
  /** Each version's picture (useThumbs): a URL, null when it has no model, undefined while it is being made. */
  thumbs: Record<number, Thumb>;
  /** Filled with the versions whose rows are on screen, so their pictures are made first. */
  seen?: { current: Set<number> };
  /** The version shown on the left tile. */
  before: number | null;
  /** The version shown on the right tile (the newest unless picked otherwise). */
  now: number | null;
  /** Put version `n` on that side. Never called for the version already there. */
  onPut: (side: Side, n: number) => void;
  /** The asset's reference picture (if any): a URL the page can show. */
  reference?: { src: string; alt: string } | null;
  /** Lab only: force a row's look ("hover", "focus"). */
  force?: Record<number, string>;
  /** Versions whose drawing was picked and whose build waits in line (D74), and which drawing it is. */
  picked?: Record<number, number>;
  /** AI edit sessions on this asset (D36): one row each on top. */
  editing?: Editing[];
};

/** A session's row: its newest look as a URL the page can show (null: none yet), and Stop. */
export type Editing = { session: EditSession; picture: string | null; stopping?: boolean; onStop: () => unknown };

/** "Claude Code is editing from Version 2", what it did last, its newest look, and Stop. */
function EditRow({ e }: { e: Editing }) {
  const id = useId();
  const s = e.session;
  return (
    <div className="vcol-row vcol-edit" role="group" aria-labelledby={`${id}-who`} data-state="editing">
      <span className="vcol-words">
        <span className="vcol-name" id={`${id}-who`}>
          {editingWords(s)}
        </span>
        <span className="vcol-last" title={s.last ?? undefined}>
          {s.last ?? "Looking at it"}
        </span>
        <Button className="vcol-stop" disabled={e.stopping} focusableWhenDisabled onClick={() => e.onStop()}>
          {e.stopping ? "Stopping" : "Stop"}
        </Button>
      </span>
      <span className="vcol-pic" data-empty={e.picture ? undefined : true}>
        {e.picture ? <img src={e.picture} alt={`${s.by}'s newest look at it`} draggable={false} /> : <PixelGrid />}
      </span>
    </div>
  );
}

/** What a row shows where its picture goes. A version with no picture says its state here, in words. */
function Picture({ v, thumb, word, waits }: { v: Row; thumb: Thumb; word: string | null; waits: boolean }) {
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
          {word && (
            <span className="vcol-state" data-state={v.state}>
              {word}
            </span>
          )}
          {!unfinished(v) && !waits && <span>No model</span>}
        </>
      )}
    </span>
  );
}

export function VersionsColumn({ versions, thumbs, seen, before, now, onPut, reference, force, picked = {}, editing = [] }: Props) {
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
  const put = (side: Side, n: number) => n !== (side === "before" ? before : now) && onPut(side, n);
  // one version alone has nothing to change sides with
  const pair = rows.length > 1;
  const ready = rows.every((v) => unfinished(v) || thumbs[v.n] !== undefined);
  return (
    <nav className="vcol" aria-label="Versions" data-ready={ready || undefined}>
      {reference && (
        <div className="vcol-ref">
          <img src={reference.src} alt={reference.alt} />
        </div>
      )}
      <p className="section-label vcol-head" id={`${id}-head`}>
        Versions · {versions.length}
      </p>
      <SoftScroll className="vcol-scroll">
      {editing.map((e) => (
        <EditRow key={e.session.session} e={e} />
      ))}
      <Listbox
        ref={list}
        onKeyDownCapture={(e) => {
          ignoreHeld(e);
          const side = e.key === "ArrowLeft" ? "before" : e.key === "ArrowRight" ? "now" : null;
          const n = Number((e.target as HTMLElement).closest<HTMLElement>(".vcol-row")?.dataset.n);
          if (!side || !n || !pair || e.metaKey || e.ctrlKey || e.altKey || e.shiftKey) return;
          e.preventDefault();
          if (!e.repeat) put(side, n);
        }}
        // the Listbox scrolls only itself; here the soft scroll around it moves
        onFocus={(e) => keepInSight((e.target as HTMLElement).closest(".vcol-row"))}
        className="vcol-list"
        aria-labelledby={`${id}-head`}
        aria-describedby={pair ? `${id}-hint` : undefined}
        activation="manual"
        value={before == null ? null : String(before)}
        onValueChange={(v) => {
          // a press on the right one's row leaves it there: its switch says Before in so many words
          if (v != null && Number(v) !== now) put("before", Number(v));
        }}
      >
        {rows.map((v) => {
          // said once: in the picture's place when there is none, else here
          const state = picked[v.n] != null ? `Drawing ${picked[v.n]} waits in line` : stateWord(v);
          const word = v.state === "running" || typeof thumbs[v.n] === "string" ? state : null;
          const when = rowTime(v);
          return (
            <ListboxItem
              key={v.n}
              value={String(v.n)}
              className="vcol-row"
              data-n={v.n}
              data-state={v.state}
              data-shown={v.n === now ? "now" : v.n === before ? "before" : undefined}
              data-force={force?.[v.n]}
            >
              {/* the name comes first, so typing "version 7" finds its row; the picture is drawn on the left */}
              <span className="vcol-words">
                <span className="vcol-name mono">Version {v.n}</span>
                <span className="vcol-time mono">
                  {when.day && <span>{when.day} </span>}
                  <span>{when.time}</span>
                </span>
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
                {editedWords(v) && <span className="vcol-edited">{editedWords(v)}</span>}
                {v.accepted && <span className="vcol-tag mono">Accepted</span>}
                {pair ? (
                  <>
                    {(v.n === now || v.n === before) && <span className="vcol-side">{v.n === now ? "Now" : "Before"}</span>}
                    <span className="vcol-put mono" aria-hidden="true">
                      {(["before", "now"] as const).map((side) => (
                        <span
                          key={side}
                          data-side={side}
                          data-on={(side === "before" ? before : now) === v.n || undefined}
                          onClick={(e) => {
                            e.stopPropagation();
                            put(side, v.n);
                          }}
                        >
                          {side === "before" ? "Before" : "Now"}
                        </span>
                      ))}
                    </span>
                  </>
                ) : null}
              </span>
              <Picture v={v} thumb={thumbs[v.n]} word={state} waits={picked[v.n] != null} />
            </ListboxItem>
          );
        })}
      </Listbox>
      </SoftScroll>
      {pair && (
        <p className="vcol-hint" id={`${id}-hint`}>
          Up and Down move. Left makes it Before, Right makes it Now.
        </p>
      )}
    </nav>
  );
}
