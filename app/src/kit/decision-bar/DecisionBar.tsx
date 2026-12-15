// Decision bar (docs/design-ui.md, "Asset screen"): full width at the bottom. The note field "What's still wrong?",
// a pin button that adds what Stephen is looking at to the note ("Light 72° · turn 105°"), the plain button
// "Make Version N+1 from this note" (off while the note is empty), and the only yellow button, "Accept Version N".
// Once accepted it says "Version N accepted", with a plain "Undo" beside it.
// Under it, in mono: "Engine files written 4:18 PM · Show in Finder" and any engine notes. It reports when Stephen
// is typing, so an agent's show request waits (D19).
// Look: bencho `ai-chat-input` and `feedback-bar` were read (searched "bottom bar text input note with primary
// action button"); both are chat or feedback widgets with their own motion and Bencho Pro, so the bar is written
// here from design-ui.md. `confirm` (searched "undo button after confirm action") has an undo beside a spent button, on
// a timer and Bencho Pro: not used, this Undo stays. Behaviour: UI SDK Input, Button (the kit Button).
import { Input } from "@ui-sdk/react/input";
import { MapPin, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { Pin } from "../../api/contract";
import { Button } from "../button/Button";
import { canAccept, canMake, engineLine, isTyping } from "./decision";
import "./decision-bar.css";

type Props = {
  /** The version shown as "now": what Accept accepts. */
  now: number;
  nowState: string | null;
  nowAccepted: boolean;
  /** The number the next make will get. */
  next: number;
  note: string;
  onNoteChange: (s: string) => void;
  pins: Pin[];
  onPinsChange: (p: Pin[]) => void;
  /** What a pin would hold right now: the view controls' light and turn. */
  pinNow: () => Pin;
  onMake: (note: string, pins: Pin[]) => void;
  /** May return a promise: the button then waits for it and ignores presses meanwhile. */
  onAccept: () => unknown;
  onUndoAccept: () => unknown;
  /** A make is running somewhere: Make waits (one make at a time). */
  makeRunning?: boolean;
  engineFilesAt: string | null;
  onShowInFinder?: () => void;
  engineNotes?: string[];
  onTypingChange?: (typing: boolean) => void;
  /** Lab only. */
  force?: Partial<Record<"note" | "make" | "accept" | "pin", string>>;
};

export function DecisionBar(p: Props) {
  const [focused, setFocused] = useState(false);
  const typing = isTyping(focused, p.note);
  const report = useRef(p.onTypingChange);
  report.current = p.onTypingChange;
  useEffect(() => report.current?.(typing), [typing]);
  // leaving the screen mid-note must not hold shows back for good
  useEffect(() => () => report.current?.(false), []);
  const make = canMake(p.note, !!p.makeRunning);
  const accept = canAccept(p.nowState, p.nowAccepted);
  // Accept is spent once pressed and Undo is gone once pressed: focus goes to the other one, not to the page
  const acceptBtn = useRef<HTMLButtonElement>(null);
  const undoBtn = useRef<HTMLButtonElement>(null);
  const pressed = useRef(false);
  useEffect(() => {
    if (!pressed.current) return;
    pressed.current = false;
    const at = document.activeElement;
    if (!at || at === document.body || at === acceptBtn.current) (p.nowAccepted ? undoBtn : acceptBtn).current?.focus();
  }, [p.nowAccepted]);
  const send = () => make && p.onMake(p.note.trim(), p.pins);

  return (
    <section
      className="dcb"
      aria-label="Decision"
      data-typing={typing || undefined}
      onFocus={() => setFocused(true)}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setFocused(false);
      }}
    >
      <div className="dcb-row">
        <div className="dcb-field" data-force={p.force?.note}>
          {p.pins.map((pin, i) => (
            <span className="dcb-pin mono" key={`${pin.label}-${i}`}>
              {pin.label}
              <Button
                variant="quiet"
                className="dcb-pin-x"
                aria-label={`Remove pin ${pin.label}`}
                onClick={() => p.onPinsChange(p.pins.filter((_, k) => k !== i))}
              >
                <X size={12} strokeWidth={2} aria-hidden="true" />
              </Button>
            </span>
          ))}
          <Input
            className="dcb-note"
            aria-label="What's still wrong?"
            placeholder="What's still wrong?"
            value={p.note}
            onValueChange={(v) => p.onNoteChange(v)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                send();
              }
            }}
          />
          <Button
            variant="quiet"
            className="dcb-pin-btn"
            aria-label="Pin this view to the note"
            data-force={p.force?.pin}
            onClick={() => p.onPinsChange([...p.pins, p.pinNow()])}
          >
            <MapPin size={15} strokeWidth={2} aria-hidden="true" />
            <span className="mono">Pin</span>
          </Button>
        </div>
        <Button className="dcb-make" disabled={!make} force={p.force?.make} onClick={send} title={p.makeRunning ? "One make at a time" : undefined}>
          Make Version {p.next} from this note
        </Button>
        <Button className="dcb-accept" variant="primary" disabled={!accept} force={p.force?.accept} ref={acceptBtn} onClick={() => {
          pressed.current = true;
          return p.onAccept();
        }}>
          {p.nowAccepted ? `Version ${p.now} accepted` : `Accept Version ${p.now}`}
        </Button>
        {p.nowAccepted && (
          <Button
            className="dcb-undo"
            ref={undoBtn}
            aria-label={`Undo accepting Version ${p.now}`}
            // a held Enter, or the second half of a double click on Accept, must not undo it at once
            onKeyDown={(e) => e.repeat && e.preventDefault()}
            onClick={(e) => {
              if (e.detail > 1) return;
              pressed.current = true;
              return p.onUndoAccept();
            }}
          >
            Undo
          </Button>
        )}
      </div>
      <p className="dcb-engine mono">
        <span>{engineLine(p.engineFilesAt)}</span>
        {p.engineFilesAt && p.onShowInFinder && (
          <>
            <span aria-hidden="true"> · </span>
            <Button variant="quiet" className="dcb-finder" onClick={p.onShowInFinder}>
              Show in Finder
            </Button>
          </>
        )}
        {(p.engineNotes ?? []).map((n) => (
          <span key={n} className="dcb-engine-note">
            <span aria-hidden="true"> · </span>
            {n}
          </span>
        ))}
      </p>
    </section>
  );
}
