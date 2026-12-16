// Top bar (docs/design-ui.md, "Top bar (every screen)"): 44px, panel. The logo and the set / asset breadcrumb, then
// the Make field (drop a picture or a model file, or type words, then Make: no kind picker; the one choice is the texture size, D28), the mono
// status line of the one running make (click opens that asset), "Needs you" with a count (a menu, never a page),
// Settings, and, while Stephen types, an agent's queued show as one line with "Show me" (D19).
// Look: bencho `upload-dropzone` and `file-wheel` (drop a file), `ai-chat-input` (type and send) were read; all are
// Bencho Pro and big gestures of their own, so the bar is written here from design-ui.md. Behaviour: UI SDK
// FileInput (drop and the system picker), Input, Button, and Menu for "Needs you".
import { Button as SdkButton } from "@ui-sdk/react/button";
import { FileInput, FileInputDropzone, FileInputTrigger } from "@ui-sdk/react/file-input";
import { Input } from "@ui-sdk/react/input";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@ui-sdk/react/menu";
import { ChevronDown, Paperclip, Settings, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { PendingShow } from "../../api/contract";
import { Button } from "../button/Button";
import { SizePicker } from "../size-picker/SizePicker";
import { showLine } from "./top";
import "../menu.css";
import "./top-bar.css";

export type Need = { id: string; text: string; sub?: string };
/** A plain line in the top bar; `action` adds one plain link after it ("· Open Settings", "· Make again"). */
export type MakeMessage = { kind: "refused" | "info"; text: string; action?: { label: string; onClick: () => void } };

/** A make's answer to the field: true when the make started, so the field empties; anything else keeps what is in it. */
type Sent = boolean | void | Promise<boolean | void>;

type Props = {
  setName: string | null;
  assetName: string | null;
  onOpenSet?: () => void;
  /** Words typed in the Make field. Return true once the make started; a refusal keeps the words for Make again. */
  onMakeWords: (text: string) => Sent;
  /** A file dropped on the Make field or chosen with the picker. Return true once the make started. */
  onMakeFile: (file: File) => Sent;
  /** The texture size the new asset is made with. */
  size: number;
  onSizeChange: (px: number) => void;
  /** The answer to the last make: a refusal ("One make at a time: ..."), or the models still to download, with "Open Settings". */
  makeMessage?: MakeMessage | null;
  /** The one running make: "hen · Version 5 · bake maps · 2:14". */
  status?: { line: string; onOpen: () => void } | null;
  needs: Need[];
  onNeed: (id: string) => void;
  onSettings: () => void;
  /** The Settings screen is open: the breadcrumb says so and its button becomes the way back. */
  settingsOpen?: boolean;
  /** Change it to empty the field (a make started from outside it, "Make again"). */
  clearField?: number;
  /** An agent's show request queued while Stephen typed. */
  show?: PendingShow | null;
  onShowMe?: (s: PendingShow) => void;
  onDismissShow?: (s: PendingShow) => void;
  /** Lab only. */
  needsOpen?: boolean;
  sizeOpen?: boolean;
  force?: Partial<Record<"field" | "drop", string>>;
};

export function TopBar(p: Props) {
  const [words, setWords] = useState("");
  // a dropped or picked file waits in the field as a chip until Make is pressed
  const [file, setFile] = useState<File | null>(null);
  const ready = !!file || !!words.trim();
  const cleared = useRef(p.clearField);
  useEffect(() => {
    if (p.clearField === cleared.current) return;
    cleared.current = p.clearField;
    setWords("");
    setFile(null);
  }, [p.clearField]);
  // the field keeps what it holds until the make starts, so a refused make can be sent again as it is
  const send = async () => {
    if (file) {
      const f = file;
      if ((await p.onMakeFile(f)) === true) setFile((cur) => (cur === f ? null : cur));
      return;
    }
    const t = words.trim();
    if (t && (await p.onMakeWords(t)) === true) setWords((cur) => (cur.trim() === t ? "" : cur));
  };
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
      <FileInput
        className="tpb-make"
        value={[]}
        onValueChange={(v, d) => {
          d.cancel();
          if (v[0]) setFile(v[0]);
        }}
      >
        <FileInputDropzone className="tpb-drop" data-force={p.force?.drop}>
          <div className="tpb-field" data-force={p.force?.field}>
            {file && (
              <span className="tpb-file mono">
                <span className="tpb-file-name" title={file.name}>
                  {file.name}
                </span>
                <SdkButton className="tpb-file-x" aria-label={`Remove ${file.name}`} onClick={() => setFile(null)}>
                  <X size={12} strokeWidth={2} aria-hidden="true" />
                </SdkButton>
              </span>
            )}
            <Input
              className="tpb-words"
              aria-label="Make: type words, or drop a picture or a model file"
              placeholder={file ? "" : "Drop a picture or model, or type words"}
              value={words}
              onValueChange={setWords}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  void send();
                }
              }}
            />
            <FileInputTrigger className="tpb-pick" aria-label="Choose a file">
              <Paperclip size={14} strokeWidth={2} aria-hidden="true" />
            </FileInputTrigger>
          </div>
          <span className="tpb-drop-say mono" aria-hidden="true">
            Drop to make
          </span>
        </FileInputDropzone>
        <SizePicker value={p.size} onValueChange={p.onSizeChange} target="the new asset" open={p.sizeOpen} />
        <Button className="tpb-go" disabled={!ready} onClick={() => void send()}>
          Make
        </Button>
      </FileInput>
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
