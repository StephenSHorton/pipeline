// The start screen (docs/design-ui.md, "Start: nothing is open"; decisions.md D30): the Make field in the middle of the
// window while nothing is open. Type words, choose or drop a picture or a model, press Make: the app makes the set
// itself. "Open a set you already have" is a small link.
// Look: bencho `ai-chat-input` (a prompt pill that stretches into a box, with a model menu and a mic) and
// `upload-dropzone` were read (searched "large prompt box in the middle of an empty screen with attach file and send
// button", "empty state first run screen, one big input and a primary button, drop a file anywhere"); both are Bencho
// Pro with gestures of their own: not used, written here from the mock-up. Behaviour: UI SDK Textarea and Button.
import { Button as SdkButton } from "@ui-sdk/react/button";
import { Textarea } from "@ui-sdk/react/textarea";
import { Paperclip } from "lucide-react";
import { useRef } from "react";
import { Button } from "../button/Button";
import { FileChip } from "../file-chip/FileChip";
import { DrawFour } from "../draw-four/DrawFour";
import { SizePicker } from "../size-picker/SizePicker";
import type { MakeMessage } from "../message-line/MessageLine";
import { canDraw, canStart, type MakeField } from "./field";
import "./start-make.css";

type Props = {
  field: MakeField;
  /** The answer to the last Make, under the field. */
  message?: MakeMessage | null;
  onOpenSet: () => unknown;
  /** What agents have shown, still kept (D79). Left out while there is nothing. */
  onPresentations?: () => void;
  /** Lab only. */
  force?: Partial<Record<"field" | "make", string>>;
};

export function StartMake({ field: f, message, onOpenSet, onPresentations, force }: Props) {
  const ready = canStart(f);
  const words = useRef<HTMLTextAreaElement>(null);
  return (
    <main className="stm" aria-labelledby="stm-h">
      <h1 id="stm-h">What do you want to make?</h1>
      <div className="stm-box" data-dragging={f.dragging || undefined} data-force={force?.field}>
        {f.file ? (
          <div className="stm-file">
            <FileChip
              name={f.file.name}
              onRemove={() => {
                f.onRemoveFile();
                // the x goes with the file: the keyboard goes to the words, once they are back
                requestAnimationFrame(() => words.current?.focus());
              }}
            />
          </div>
        ) : (
          <Textarea
            ref={words}
            className="stm-words"
            aria-labelledby="stm-h"
            placeholder="Type words, like an old wooden barrel cart"
            rows={2}
            value={f.words}
            onValueChange={f.onWordsChange}
            onKeyDown={(e) => {
              if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing) return;
              e.preventDefault();
              if (ready && !e.repeat) void f.onMake();
            }}
          />
        )}
        <div className="stm-foot">
          <Button onClick={f.onPick}>
            <Paperclip size={14} strokeWidth={2} aria-hidden="true" />
            Choose a picture or model
          </Button>
          <span className="stm-gap" />
          {canDraw(f) && <DrawFour checked={f.four} onCheckedChange={f.onFourChange} onEnter={() => ready && f.onMake()} onClicked={() => words.current?.focus()} />}
          <SizePicker value={f.size} onValueChange={f.onSizeChange} target="the new asset" />
          <Button variant="primary" disabled={!ready} force={force?.make} onClick={f.onMake}>
            Make
          </Button>
        </div>
        <span className="stm-drop mono" aria-hidden="true">
          Drop to make
        </span>
      </div>
      <p className="stm-say" role="status" data-kind={message?.kind}>
        {message ? (
          <>
            {message.text}
            {message.action && (
              <>
                <span aria-hidden="true"> · </span>
                <SdkButton className="stm-link" onClick={message.action.onClick}>
                  {message.action.label}
                </SdkButton>
              </>
            )}
          </>
        ) : (
          "Or drop a picture or model anywhere in this window."
        )}
      </p>
      <SdkButton className="stm-link stm-open" onClick={onOpenSet}>
        Open a set you already have
      </SdkButton>
      {onPresentations && (
        <SdkButton className="stm-link stm-past" onClick={onPresentations}>
          Presentations
        </SdkButton>
      )}
    </main>
  );
}
