// Decision bar (docs/design-ui.md, "Asset screen"): full width at the bottom. The note field "What's still wrong
// with Version N?" (it names the version shown as Now, so it is never taken for the New asset field, D30), a pin button that adds what Stephen is looking at to the note ("Light 72° · turn 105°"), the plain button
// "Make Version N+1 from this note" (off while the note is empty), the texture size beside it (D28: another size than
// the shown version's makes the next version with no note, "Make Version N+1 at 1024 px"), and the only yellow button, "Accept Version N".
// Once accepted it says "Version N accepted", with a plain "Undo" beside it.
// Under it: what Accept did or will do, and the game files with a button per engine (kit/game-files, D30). It reports when
// Stephen is typing, so an agent's show request waits (D19).
// Look: bencho `ai-chat-input` and `feedback-bar` were read (searched "bottom bar text input note with primary
// action button"); both are chat or feedback widgets with their own motion and Bencho Pro, so the bar is written
// here from design-ui.md. `confirm` (searched "undo button after confirm action") has an undo beside a spent button, on
// a timer and Bencho Pro: not used, this Undo stays. Behaviour: UI SDK Input, Button (the kit Button).
import { Input } from "@ui-sdk/react/input";
import { MapPin, X } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import type { Pin } from "../../api/contract";
import { Button } from "../button/Button";
import { type FilesProps, GameFiles } from "../game-files/GameFiles";
import { SizePicker } from "../size-picker/SizePicker";
import { canAccept, canMake, inTheSet, isTyping, lineSays, makeLabel, noFiles } from "./decision";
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
  /** The texture size the shown version was made with; null until it is read. */
  size: number | null;
  /** Another size picked for the next version, or null. */
  picked: number | null;
  onPick: (px: number) => void;
  /** What a pin would hold right now: the view controls' light and turn. */
  pinNow: () => Pin;
  /** `size`: the picked size, or null to keep the shown version's. */
  onMake: (note: string, pins: Pin[], size: number | null) => unknown;
  /** May return a promise: the button then waits for it and ignores presses meanwhile. */
  onAccept: () => unknown;
  onUndoAccept: () => unknown;
  /** What is being made ("Hen", "Version 5"): a make pressed now waits for it, and the bar says so. */
  running?: string | null;
  /** What waits in line already, in order: a make pressed now comes after them. */
  ahead?: string[];
  /** This asset's own makes in that line, in words. */
  sent?: string[];
  /** The set this asset is in, and the version of it that stands there now (the newest accepted one). */
  set?: { name: string; standing: number | null } | null;
  /** The shown version's game files; null when it has none. */
  files: FilesProps | null;
  /** Why a finished version has none yet: they are being written (an AI's edit, D52), or the core's words for why that failed. */
  noFilesWhy?: string | null;
  onTypingChange?: (typing: boolean) => void;
  /** Lab only. */
  sizeOpen?: boolean;
  force?: Partial<Record<"note" | "make" | "accept" | "pin", string>>;
};

export function DecisionBar(p: Props) {
  const [focused, setFocused] = useState(false);
  const lineId = useId();
  const typing = isTyping(focused, p.note);
  const report = useRef(p.onTypingChange);
  report.current = p.onTypingChange;
  useEffect(() => report.current?.(typing), [typing]);
  // leaving the screen mid-note must not hold shows back for good
  useEffect(() => () => report.current?.(false), []);
  const make = canMake(p.note, p.picked);
  const line = lineSays(p.note, p.picked, p.running ?? null, p.ahead ?? [], p.sent ?? []);
  const stands = p.set ? inTheSet(p.set.name, p.now, p.set.standing) : null;
  const says = p.nowState === "done" && stands ? `${stands.words} · ${noFiles(p.nowState, p.noFilesWhy)}` : noFiles(p.nowState, p.noFilesWhy);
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
  // one press, one version: Enter again before the first was answered does nothing
  const sending = useRef(false);
  const send = async () => {
    if (!make || sending.current) return;
    sending.current = true;
    try {
      await p.onMake(p.note.trim(), p.pins, p.picked);
    } finally {
      sending.current = false;
    }
  };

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
            aria-label={`What's still wrong with Version ${p.now}?`}
            placeholder={`What's still wrong with Version ${p.now}?`}
            value={p.note}
            onValueChange={(v) => p.onNoteChange(v)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                if (!e.repeat) void send();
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
        <SizePicker
          className="dcb-size"
          side="top"
          value={p.picked ?? p.size}
          onValueChange={p.onPick}
          target={`Version ${p.next}`}
          own={p.size != null ? { size: p.size, name: `Version ${p.now}` } : null}
          open={p.sizeOpen}
        />
        <Button className="dcb-make" disabled={!make} force={p.force?.make} onClick={send} aria-describedby={make && line ? lineId : undefined}>
          {makeLabel(p.next, p.note, p.picked)}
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
      <div className="dcb-under">
      {p.nowState === "done" && p.files ? <GameFiles key={p.now} set={stands?.words ?? null} there={!!stands?.there} files={p.files} /> : <p className="dcb-files">{says}</p>}
      {line && (
        <p className="dcb-line" id={lineId} title={line}>
          {line}
        </p>
      )}
      </div>
    </section>
  );
}
