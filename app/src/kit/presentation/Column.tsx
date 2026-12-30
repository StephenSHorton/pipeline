// The conversation at the side of a presentation (docs/decisions.md D79): what the agent asks, the painted marks in order with
// their words and replies, what else was said, and the one field. While the brush is on, the field is the new mark's.
// Look: bencho `thread` (whose words stand where; a field with its send button) read as a reference, Bencho Pro, no code
// copied: a tool's list in the Dither look, no bubbles. Searched "comment thread with replies and reply field" and "annotation
// pins on an image with comments, step through them" (nothing close). Behaviour: UI SDK Button, Slider, Textarea, ScrollArea.
import { Button as SdkButton } from "@ui-sdk/react/button";
import { Slider, SliderControl, SliderThumb, SliderTrack } from "@ui-sdk/react/slider";
import { Check, ChevronLeft, ChevronRight, Undo2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { HeatKind, Mark, MarkSide, Presentation, Said } from "../../api/contract";
import { Button } from "../button/Button";
import { keepInSight } from "../soft-scroll/keep";
import { SoftScroll } from "../soft-scroll/SoftScroll";
import { AskBox } from "./AskBox";
import { type Drafts, field } from "./drafts";
import { markNumbers, type Talk, timeSaid } from "./talk";
import { Words } from "./Words";
import "./column.css";

const SIDE: Record<MarkSide, string | null> = { before: "Before", now: "Now", both: null };

export type BrushState = {
  size: number;
  onSize: (size: number) => void;
  /** The row and side painted; null: nothing yet. */
  painted: { row: number; side: MarkSide } | null;
  onUndo: () => void;
  onDiscard: () => void;
  onSend: (text: string) => Promise<unknown>;
  onKey: (e: React.KeyboardEvent) => boolean;
  /** Strokes made: each gives the words the keyboard. */
  strokes?: number;
};

type Props = {
  shown: Pick<Presentation, "items" | "marks" | "talk" | "ask">;
  /** Null: it can only be read. */
  talk: Talk | null;
  heat: HeatKind | null;
  open: string | null;
  onOpen: (m: Mark | null) => void;
  onWalk: (by: 1 | -1) => void;
  drafts: Drafts;
  brush: BrushState | null;
  trouble: string | null;
  onTrouble: (words: string | null) => void;
  /** Give the keyboard back to the models. */
  onLeave: () => void;
};

export function Column({ shown, talk, heat, open, onOpen, onWalk, drafts, brush, trouble, onTrouble, onLeave }: Props) {
  const { items, marks } = shown;
  const list = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (open) keepInSight(list.current?.querySelector("[data-open]") ?? null);
  }, [open]);
  // something new was said: show it, unless the person is in the middle of something here
  const lines = useRef(shown.talk.length);
  useEffect(() => {
    const more = shown.talk.length > lines.current;
    lines.current = shown.talk.length;
    const view = list.current?.querySelector(".sfs-viewport");
    if (more && view && !open && !view.contains(document.activeElement)) view.scrollTop = view.scrollHeight;
  }, [shown.talk.length, open]);
  // the mark just sent comes into sight
  const count = useRef(marks.length);
  useEffect(() => {
    const more = marks.length > count.current;
    count.current = marks.length;
    if (more && marks.at(-1)!.who === "person") keepInSight(list.current?.querySelector(".prc-mark:last-child") ?? null);
  }, [marks]);
  const where = (row: number, side: MarkSide) => [items.length > 1 ? items[row]?.name : null, items[row]?.before ? SIDE[side] : null].filter(Boolean).join(" · ");

  return (
    <section className="prc" aria-label="Conversation">
      {marks.length > 0 && (
        <header className="prc-head">
          <h2 className="section-label">Marks</h2>
          <Button variant="quiet" className="prc-icon" aria-label="Previous mark" title="P" onClick={() => onWalk(-1)}>
            <ChevronLeft size={16} strokeWidth={2} aria-hidden="true" />
          </Button>
          <Button variant="quiet" className="prc-icon" aria-label="Next mark" title="N" onClick={() => onWalk(1)}>
            <ChevronRight size={16} strokeWidth={2} aria-hidden="true" />
          </Button>
        </header>
      )}
      <div className="prc-list" ref={list}>
        <SoftScroll>
          {marks.length > 0 && (
            <ol className="prc-marks">
              {marks.map((m) => (
                <MarkRow key={m.id} m={m} where={where(m.item - 1, m.side)} heat={heat} open={m.id === open} onOpen={onOpen} talk={talk} drafts={drafts} onTrouble={onTrouble} onLeave={onLeave} />
              ))}
            </ol>
          )}
          {shown.talk.length > 0 && (
            <ul className="prc-talk" aria-live="polite">
              {shown.talk.map((s, i) => (
                <SaidLine key={i} s={s} />
              ))}
            </ul>
          )}
        </SoftScroll>
      </div>
      <div className="prc-foot">
        {trouble && (
          <p className="prc-bad" role="alert">
            {trouble}
          </p>
        )}
        {talk && brush && (
          <div className="prc-new" role="group" aria-label="New mark">
            <div className="prc-brush">
              <Slider className="prc-size" min={0.02} max={0.25} step={0.01} value={brush.size} format={(n: number) => `${Math.round(n * 100)}% of the model`} onValueChange={(n) => brush.onSize(Array.isArray(n) ? n[0]! : n)}>
                <SliderControl className="prc-size-control">
                  <SliderTrack className="prc-size-track">
                    <SliderThumb className="prc-size-thumb" aria-label="Brush size" />
                  </SliderTrack>
                </SliderControl>
              </Slider>
              <Button variant="quiet" className="prc-icon" aria-label="Undo the last stroke" title="Undo" disabled={!brush.painted} onClick={brush.onUndo}>
                <Undo2 size={15} strokeWidth={2} aria-hidden="true" />
              </Button>
              <Button variant="quiet" className="prc-icon" aria-label="Throw this paint away" title="Throw away" disabled={!brush.painted} onClick={brush.onDiscard}>
                <X size={15} strokeWidth={2} aria-hidden="true" />
              </Button>
            </div>
            {brush.painted && (
              <>
                {where(brush.painted.row, brush.painted.side) && <p className="prc-meta mono">{where(brush.painted.row, brush.painted.side)}</p>}
                <Words label="What is it?" at={field.mark} drafts={drafts} bare focus={brush.strokes ?? 1} onSend={brush.onSend} onTrouble={onTrouble} onEscape={onLeave} onBareKey={brush.onKey} />
              </>
            )}
          </div>
        )}
        {!brush?.painted && (
          <>
            {shown.ask && <AskBox ask={shown.ask} item={null} about="The agent asks" talk={talk} drafts={drafts} onTrouble={onTrouble} />}
            {talk && <Words label="Say something" at={field.talk} drafts={drafts} onSend={(t) => talk.say(t, null)} onTrouble={onTrouble} onEscape={onLeave} />}
          </>
        )}
      </div>
    </section>
  );
}

function SaidLine({ s }: { s: Said }) {
  return (
    <li className="prc-said" data-who={s.who}>
      <p className="prc-by">
        {s.by} <time dateTime={s.made}>{timeSaid(s.made)}</time>
      </p>
      <p className="prc-text">{s.text}</p>
    </li>
  );
}

type RowProps = Pick<Props, "heat" | "onOpen" | "talk" | "drafts" | "onTrouble" | "onLeave"> & { m: Mark; where: string; open: boolean };

function MarkRow({ m, where, heat, open, onOpen, talk, drafts, onTrouble, onLeave }: RowProps) {
  const [editing, setEditing] = useState(() => !!talk && !!drafts.get(field.edit(m.id)));
  const mine = m.who === "person";
  const meta = [where, m.place, markNumbers(m, heat)].filter(Boolean).join(" · ");
  const act = (change: Parameters<Talk["change"]>[1]) => {
    onTrouble(null);
    void talk?.change(m.n, change).catch((e) => onTrouble(String((e as Error)?.message ?? e)));
  };
  return (
    <li className="prc-mark" data-who={m.who} data-open={open || undefined} data-done={m.done || undefined}>
      <SdkButton className="prc-row" aria-expanded={open} onClick={() => onOpen(open ? null : m)}>
        <span className="prs-n mono" data-who={m.who}>
          {m.n}
        </span>
        <span className="prc-words">
          <span className="prc-text">{m.text || m.place || "Paint alone"}</span>
          {meta && <span className="prc-meta mono">{meta}</span>}
          {m.spots.length === 0 && <span className="prc-meta mono">{m.problem ? `Not on the model: ${m.problem}` : "Being placed"}</span>}
        </span>
        {m.done ? <Check className="prc-side" size={14} strokeWidth={2} aria-label="Done" /> : !open && m.replies.length > 0 && <span className="prc-side mono" aria-label={m.replies.length === 1 ? "1 reply" : `${m.replies.length} replies`}>{m.replies.length}</span>}
      </SdkButton>
      {open && (
        <div className="prc-in">
          <p className="prc-by">
            {m.by} <time dateTime={m.made}>{timeSaid(m.made)}</time>
          </p>
          {m.replies.length > 0 && (
            <ul className="prc-replies" aria-live="polite">
              {m.replies.map((s, i) => (
                <SaidLine key={i} s={s} />
              ))}
            </ul>
          )}
          {talk && (
            <>
              {editing ? (
                <Words key="edit" label="Your words" at={field.edit(m.id)} drafts={drafts} from={m.text} focus onSend={(text) => talk.change(m.n, { text }).then(() => setEditing(false))} onTrouble={onTrouble} onEscape={() => { drafts.set(field.edit(m.id), null); setEditing(false); }} />
              ) : (
                <Words key="reply" label="Reply" at={field.reply(m.id)} drafts={drafts} onSend={(t) => talk.say(t, m.n)} onTrouble={onTrouble} onEscape={onLeave} />
              )}
              <div className="prc-acts">
                <Button variant="quiet" onClick={() => act({ done: !m.done })}>
                  {m.done ? "Open again" : "Done"}
                </Button>
                {mine && !editing && (
                  <Button variant="quiet" onClick={() => setEditing(true)}>
                    Edit
                  </Button>
                )}
                {mine && (
                  <Button variant="quiet" onClick={() => act({ remove: true })}>
                    Remove
                  </Button>
                )}
              </div>
            </>
          )}
        </div>
      )}
    </li>
  );
}
