// A field for a few words with its Send inside, as everywhere a presentation takes words: general words, a reply, a mark's
// words, words to an answer. Enter sends, Shift and Enter makes a line, Escape gives the keyboard back.
// Look: bencho `thread` (its field with a round send button at the end; Bencho Pro, read as a reference: written here in the
// decision bar's field). Behaviour: UI SDK Textarea and Button.
import { Textarea } from "@ui-sdk/react/textarea";
import { ArrowUp } from "lucide-react";
import { useRef, useState } from "react";
import { Button } from "../button/Button";
import type { Drafts } from "./drafts";
import { LIMITS } from "./explain/rules";

type Props = {
  /** Its name, and its placeholder. */
  label: string;
  at: string;
  drafts: Drafts;
  /** What stands in it before anything is typed: words to change. */
  from?: string;
  /** Rejects in words a person can read; the draft then stays. */
  onSend: (text: string) => Promise<unknown>;
  onTrouble: (words: string | null) => void;
  onEscape?: () => void;
  /** Send with no words too: paint alone says something. */
  bare?: boolean;
  focus?: boolean;
  /** The brush's keys, while nothing is typed yet. True: it was one. */
  onBareKey?: (e: React.KeyboardEvent) => boolean;
};

export function Words({ label, at, drafts, from = "", onSend, onTrouble, onEscape, bare, focus, onBareKey }: Props) {
  const typed = drafts.get(at);
  const [own, setOwn] = useState(from);
  const text = from ? typed || own : typed;
  const sending = useRef(false);
  const ready = bare || (text.trim() !== "" && text !== from);
  const send = async () => {
    if (!ready || sending.current) return;
    sending.current = true;
    onTrouble(null);
    try {
      await onSend(text.trim());
      drafts.set(at, null);
    } catch (e) {
      onTrouble(String((e as Error)?.message ?? e));
    } finally {
      sending.current = false;
    }
  };
  return (
    <div className="prw">
      <Textarea
        className="prw-text"
        aria-label={label}
        placeholder={label}
        rows={1}
        autoResize
        autoFocus={focus}
        maxLength={LIMITS.text}
        value={text}
        onValueChange={(v) => {
          setOwn(v);
          drafts.set(at, v === from ? null : v);
        }}
        onKeyDown={(e) => {
          if (e.nativeEvent.isComposing) return;
          if (!text && onBareKey?.(e)) return e.preventDefault();
          if (e.key === "Escape" && onEscape) {
            e.preventDefault();
            e.stopPropagation();
            onEscape();
          } else if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            if (!e.repeat) void send();
          }
        }}
      />
      <Button variant="quiet" className="prw-send" aria-label="Send" disabled={!ready} onClick={send}>
        <ArrowUp size={15} strokeWidth={2} aria-hidden="true" />
      </Button>
    </div>
  );
}
