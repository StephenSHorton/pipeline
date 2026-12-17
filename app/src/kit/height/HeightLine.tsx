// How tall the real thing is (docs/decisions.md D31), at the top of the light table's left column: "About 1.9 m tall", whose
// word it is, and what that means for the shown version's game files. A press turns it into a field in the same place: Enter
// or leaving it saves, Escape puts it back. Left with something that is no height, it stays open and says so. Not known: it asks.
// Look: bencho has nothing close (searched "edit a value in place: click text, type a number with units, save on enter":
// ease-editor, ai-chat-input, slot-text). Behaviour: UI SDK Button and Input.
import { Button as SdkButton } from "@ui-sdk/react/button";
import { Input } from "@ui-sdk/react/input";
import { Pencil } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import type { FilesSize, Height } from "../../api/contract";
import { Button } from "../button/Button";
import { More } from "../change-line/More";
import { filesSay, heightWords, readHeight } from "./height";
import "./height.css";

type Props = {
  /** Null: not read yet. */
  height: Height | null;
  /** The shown version, whose game files are spoken of. */
  n: number | null;
  files: FilesSize | null;
  /** The shown version is still being made. */
  making: boolean;
  /** Saves it; false: it was not saved, and that was said elsewhere. */
  onSet: (metres: number) => Promise<boolean>;
  /** Write the shown version's game files again, after that went wrong. */
  onWrite: () => unknown;
  /** The keyboard is in the field, or not any more. */
  onTypingChange?: (typing: boolean) => void;
  /** Lab only. */
  editing?: string;
};

export function HeightLine({ height: h, n, files, making, onSet, onWrite, onTypingChange, editing }: Props) {
  const [text, setText] = useState<string | null>(editing ?? null);
  const [problem, setProblem] = useState<string | null>(null);
  const [inField, setInField] = useState(false);
  const id = useId();
  const shown = h?.metres ?? null;
  const open = text != null;
  const typing = open && inField;
  const first = useRef("");
  const btn = useRef<HTMLButtonElement>(null);
  const field = useRef<HTMLInputElement>(null);
  // after Enter or Escape the keyboard is back on the button; after a press elsewhere it is where it was put
  const back = useRef(false);
  const saving = useRef(false);

  const report = useRef(onTypingChange);
  report.current = onTypingChange;
  const was = useRef(false);
  useEffect(() => {
    if (was.current !== typing) report.current?.(typing);
    was.current = typing;
  }, [typing]);
  useEffect(() => {
    if (open && editing == null) field.current?.select();
    if (!open && back.current) btn.current?.focus();
    back.current = false;
  }, [open, editing]);
  useEffect(() => () => void (was.current && report.current?.(false)), []);

  const start = () => {
    first.current = shown == null ? "" : heightWords(shown);
    setProblem(null);
    setText(first.current);
  };
  const close = (toButton: boolean) => {
    back.current = toButton;
    setProblem(null);
    setInField(false);
    setText(null);
  };
  const save = async (toButton: boolean) => {
    if (text == null || saving.current) return;
    // nothing was changed, or it was emptied and left: a guess stays a guess
    if (text.trim() === first.current || (!toButton && !text.trim())) return close(toButton);
    const r = readHeight(text, shown);
    // left with something that is no height: it stays, and says that it was not saved
    if ("problem" in r) return setProblem(toButton ? r.problem : `Not saved yet. ${r.problem}`);
    saving.current = true;
    const ok = await onSet(r.metres).finally(() => (saving.current = false));
    if (ok) close(toButton);
  };

  const typed = text != null && text.trim() !== first.current ? readHeight(text, shown) : null;
  // what it is read as, when that is not what stands in the field already; a lone number is asked about at once
  const reads = !typed ? null : "problem" in typed ? (typed.ask ? typed.problem : null) : heightWords(typed.metres) !== text!.trim() ? `That is ${heightWords(typed.metres)}` : null;
  const says = n != null && h ? filesSay(n, files, shown, making) : null;
  const who = h?.by === "you" ? "You set this" : "The app's guess";
  return (
    <section className="hgt" aria-label="Real height" data-open={open || undefined}>
      {open ? (
        <>
          <label className="section-label" htmlFor={id}>
            How tall is the real thing?
          </label>
          <Input
            id={id}
            ref={field}
            className="hgt-field mono"
            autoFocus={editing == null}
            autoComplete="off"
            placeholder="1.9 m"
            value={text}
            aria-invalid={!!problem}
            aria-describedby={`${id}-hint`}
            onValueChange={(v) => {
              setText(v);
              setProblem(null);
            }}
            onKeyDown={(e) => {
              if (e.nativeEvent.isComposing) return;
              if (e.key === "Escape") {
                e.preventDefault();
                e.stopPropagation();
                close(true);
              } else if (e.key === "Enter") {
                e.preventDefault();
                if (!e.repeat) void save(true);
              }
            }}
            onFocus={() => setInField(true)}
            onBlur={() => {
              // the window lost the keyboard, not the field
              if (editing != null || !document.hasFocus()) return;
              setInField(false);
              void save(false);
            }}
          />
          <p className="hgt-say" id={`${id}-hint`} role="status" data-bad={problem ? true : undefined}>
            {problem ?? reads ?? "To its highest point, ears and all. Enter or a click elsewhere saves it"}
          </p>
        </>
      ) : (
        <>
          <SdkButton ref={btn} className="hgt-btn" onClick={start} aria-describedby={h && shown != null ? `${id}-who` : undefined} disabled={!h}>
            <span className="hgt-val">{!h ? "" : shown != null ? `${h.by === "you" ? "" : "About "}${heightWords(shown)} tall` : "Say how tall it is"}</span>
            <Pencil size={13} strokeWidth={2} aria-hidden="true" />
            {shown != null && <span className="hgt-hidden">, change the height</span>}
          </SdkButton>
          {h && (
            <p className="hgt-who" id={`${id}-who`}>
              {shown != null ? who : h.asking ? "The app is guessing its real height" : "Its real height is not known"}
            </p>
          )}
        </>
      )}
      {/* always here, so what happens to the files is also read out */}
      <p className="hgt-say hgt-files" role="status" data-bad={says?.bad || undefined} hidden={open}>
        {says?.text}
      </p>
      {!open && says?.bad && (
        <div className="hgt-do">
          <Button onClick={onWrite}>Try again</Button>
          {files?.details && (
            <More word="Details" side="bottom" title="What the tools said">
              <pre className="trb-details mono">{files.details}</pre>
            </More>
          )}
        </div>
      )}
    </section>
  );
}
