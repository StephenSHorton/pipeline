// Top bar (docs/design-ui.md, "Top bar (every screen)"): 44px, panel. The logo and the set / asset breadcrumb, then
// the Make field (drop a picture or a model file, or type words, then Make: no kind picker, no options), the mono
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
import { useState } from "react";
import type { PendingShow } from "../../api/contract";
import { Button } from "../button/Button";
import { showLine } from "./top";
import "../menu.css";
import "./top-bar.css";

export type Need = { id: string; text: string; sub?: string };
export type MakeMessage = { kind: "refused" | "info"; text: string };

type Props = {
  setName: string | null;
  assetName: string | null;
  onOpenSet?: () => void;
  /** Words typed in the Make field. */
  onMakeWords: (text: string) => void;
  /** A file dropped on the Make field or chosen with the picker. */
  onMakeFile: (file: File) => void;
  /** The answer to the last make: a refusal ("One make at a time: ...") or "No generator is set up yet". */
  makeMessage?: MakeMessage | null;
  /** The one running make: "hen · Version 5 · bake maps · 2:14". */
  status?: { line: string; onOpen: () => void } | null;
  needs: Need[];
  onNeed: (id: string) => void;
  onSettings: () => void;
  /** An agent's show request queued while Stephen typed. */
  show?: PendingShow | null;
  onShowMe?: (s: PendingShow) => void;
  onDismissShow?: (s: PendingShow) => void;
  /** Lab only. */
  needsOpen?: boolean;
  force?: Partial<Record<"field" | "drop", string>>;
};

export function TopBar(p: Props) {
  const [words, setWords] = useState("");
  // a dropped or picked file waits in the field as a chip until Make is pressed
  const [file, setFile] = useState<File | null>(null);
  const ready = !!file || !!words.trim();
  const send = () => {
    if (file) {
      p.onMakeFile(file);
      setFile(null);
      return;
    }
    const t = words.trim();
    if (t) p.onMakeWords(t);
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
          <span className="tpb-crumb" aria-current="page">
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
                {file.name}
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
                  send();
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
        <Button className="tpb-go" disabled={!ready} onClick={send}>
          Make
        </Button>
      </FileInput>
      {p.makeMessage && (
        <p className="tpb-msg" role="status" data-kind={p.makeMessage.kind}>
          {p.makeMessage.text}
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
      <Button variant="quiet" className="tpb-settings" aria-label="Settings" onClick={p.onSettings}>
        <Settings size={16} strokeWidth={2} aria-hidden="true" />
      </Button>
    </header>
  );
}
