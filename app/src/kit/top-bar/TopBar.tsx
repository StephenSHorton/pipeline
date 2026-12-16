// Top bar (docs/design-ui.md, "Top bar (every screen)"): 44px, panel. The logo and the set / asset breadcrumb, then
// the Make field (drop a picture or a model file, or type words, then Make: no kind picker; the one choice is the texture size, D28), the mono
// status line of the one running make (click opens that asset), "Needs you" with a count (a menu, never a page),
// Settings, and, while Stephen types, an agent's queued show as one line with "Show me" (D19).
// Look: bencho `upload-dropzone` and `file-wheel` (drop a file), `ai-chat-input` (type and send) were read; all are
// Bencho Pro and big gestures of their own, so the bar is written here from design-ui.md. Behaviour: UI SDK
// Input, Button, and Menu for "Needs you". Not FileInput: a browser File has no path, and in the app window the page never
// gets a drop, so the app asks the Mac's own picker and takes drops for the whole window (src/api/files.ts).
import { Button as SdkButton } from "@ui-sdk/react/button";
import { Input } from "@ui-sdk/react/input";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@ui-sdk/react/menu";
import { ChevronDown, Paperclip, Settings, X } from "lucide-react";
import { useRef } from "react";
import type { PendingShow } from "../../api/contract";
import { Button } from "../button/Button";
import { FileChip } from "../file-chip/FileChip";
import { SizePicker } from "../size-picker/SizePicker";
import { canStart, type MakeField } from "../start-make/field";
import { showLine } from "./top";
import "../menu.css";
import "./top-bar.css";

export type Need = { id: string; text: string; sub?: string };
/** A plain line in the top bar; `action` adds one plain link after it ("· Open Settings", "· Make again"). */
export type MakeMessage = { kind: "refused" | "info"; text: string; action?: { label: string; onClick: () => void } };

type Props = {
  setName: string | null;
  assetName: string | null;
  onOpenSet?: () => void;
  /** The Make field. Null while nothing is open: then it stands in the middle of the window (kit/start-make). */
  make: MakeField | null;
  /** The answer to the last make: a refusal ("One make at a time: ..."), or the models still to download, with "Open Settings". */
  makeMessage?: MakeMessage | null;
  /** The one running make: "hen · Version 5 · bake maps · 2:14". */
  status?: { line: string; onOpen: () => void } | null;
  needs: Need[];
  onNeed: (id: string) => void;
  onSettings: () => void;
  /** The Settings screen is open: the breadcrumb says so and its button becomes the way back. */
  settingsOpen?: boolean;
  /** An agent's show request queued while Stephen typed. */
  show?: PendingShow | null;
  onShowMe?: (s: PendingShow) => void;
  onDismissShow?: (s: PendingShow) => void;
  /** Lab only. */
  needsOpen?: boolean;
  sizeOpen?: boolean;
  force?: Partial<Record<"field", string>>;
};

export function TopBar(p: Props) {
  return (
    <header className="tpb">
      <span className="tpb-logo" aria-hidden="true" />
      <nav className="tpb-crumbs mono" aria-label="Where you are">
        {p.setName && (
          <SdkButton className="tpb-crumb" onClick={p.onOpenSet} disabled={!p.onOpenSet}>
            {p.setName}
          </SdkButton>
        )}
        {p.setName && p.assetName && <span aria-hidden="true">/</span>}
        {p.assetName && (
          <span className="tpb-crumb" aria-current="page" title={p.assetName}>
            {p.assetName}
          </span>
        )}
      </nav>
      {p.make && <Field make={p.make} sizeOpen={p.sizeOpen} force={p.force?.field} />}
      {p.makeMessage && (
        <p className="tpb-msg" role="status" data-kind={p.makeMessage.kind} title={p.makeMessage.text}>
          <span className="tpb-msg-text">{p.makeMessage.text}</span>
          {p.makeMessage.action && (
            <>
              <span aria-hidden="true"> · </span>
              <SdkButton className="tpb-msg-go" onClick={p.makeMessage.action.onClick}>
                {p.makeMessage.action.label}
              </SdkButton>
            </>
          )}
        </p>
      )}
      <div className="tpb-mid">
        {p.show && (
          <p className="tpb-show" role="status">
            <span className="tpb-show-text">{showLine(p.show)}</span>
            <Button className="tpb-show-go" onClick={() => p.onShowMe?.(p.show!)}>
              Show me
            </Button>
            <Button variant="quiet" className="tpb-x" aria-label="Not now" onClick={() => p.onDismissShow?.(p.show!)}>
              <X size={14} strokeWidth={2} aria-hidden="true" />
            </Button>
          </p>
        )}
        {p.status && (
          <SdkButton className="tpb-status mono" onClick={p.status.onOpen} aria-label={`Running: ${p.status.line}. Open it`}>
            <i className="tpb-dot" aria-hidden="true" />
            {p.status.line}
          </SdkButton>
        )}
      </div>
      <Menu open={p.needsOpen} modal={false}>
        <MenuTrigger render={<SdkButton />} className="tpb-needs" data-some={p.needs.length > 0 || undefined}>
          Needs you <span className="tpb-count mono">{p.needs.length}</span>
          <ChevronDown size={14} strokeWidth={2} aria-hidden="true" />
        </MenuTrigger>
        <MenuContent className="kmenu tpb-needs-menu" side="bottom" align="end" sideOffset={6}>
          {p.needs.length ? (
            p.needs.map((n) => (
              <MenuItem key={n.id} className="kmenu-item tpb-need" onClick={() => p.onNeed(n.id)}>
                <span>
                  {n.text}
                  {n.sub && <span className="kmenu-sub">{n.sub}</span>}
                </span>
              </MenuItem>
            ))
          ) : (
            <MenuItem className="kmenu-item" disabled>
              Nothing waits on you
            </MenuItem>
          )}
        </MenuContent>
      </Menu>
      <Button variant="quiet" className="tpb-settings" aria-label={p.settingsOpen ? "Close Settings" : "Settings"} title={p.settingsOpen ? "Close Settings" : "Settings"} onClick={p.onSettings}>
        {p.settingsOpen ? <X size={16} strokeWidth={2} aria-hidden="true" /> : <Settings size={16} strokeWidth={2} aria-hidden="true" />}
      </Button>
    </header>
  );
}

function Field({ make: f, sizeOpen, force }: { make: MakeField; sizeOpen?: boolean; force?: string }) {
  const words = useRef<HTMLInputElement>(null);
  const ready = canStart(f);
  return (
    <div className="tpb-make">
      <div className="tpb-drop" data-dragging={f.dragging || undefined}>
        <div className="tpb-field" data-force={force}>
          {f.file ? (
            <FileChip
              name={f.file.name}
              onRemove={() => {
                f.onRemoveFile();
                // the x goes with the file: the keyboard goes to the words, once they are back
                requestAnimationFrame(() => words.current?.focus());
              }}
            />
          ) : (
            <Input
              ref={words}
              className="tpb-words"
              aria-label="Make: type words, or drop a picture or a model file"
              placeholder="Drop a picture or model, or type words"
              value={f.words}
              onValueChange={f.onWordsChange}
              onKeyDown={(e) => {
                if (e.key !== "Enter" || e.nativeEvent.isComposing) return;
                e.preventDefault();
                if (ready && !e.repeat) void f.onMake();
              }}
            />
          )}
          <SdkButton className="tpb-pick" aria-label="Choose a picture or model" onClick={f.onPick}>
            <Paperclip size={14} strokeWidth={2} aria-hidden="true" />
          </SdkButton>
        </div>
        <span className="tpb-drop-say mono" aria-hidden="true">
          Drop to make
        </span>
      </div>
      <SizePicker value={f.size} onValueChange={f.onSizeChange} target="the new asset" open={sizeOpen} />
      <Button className="tpb-go" disabled={!ready} onClick={f.onMake}>
        Make
      </Button>
    </div>
  );
}
