// Top bar (docs/design-ui.md, "Top bar (every screen)"): 44px, panel. The logo, the set's menu (kit/set-menu) and the asset, then the
// Make field, labelled "New asset" with the button "Make new" so it is never taken for the note about the asset below
// (D30; drop a picture or a model file, or type words: no kind picker, the one choice is the texture size, D28), the one
// running make ("Making Hen": click opens it) and the makes that wait, "Needs you" with a count (a menu, never a page) and Settings. Answers and an
// agent's queued show stand on their own line under the bar (kit/message-line).
// Look: bencho `upload-dropzone` and `file-wheel` (drop a file), `ai-chat-input` (type and send) were read; all are
// Bencho Pro and big gestures of their own, so the bar is written here from design-ui.md. Behaviour: UI SDK
// Input, Button, and Menu for "Needs you". Not FileInput: a browser File has no path, and in the app window the page never
// gets a drop, so the app asks the Mac's own picker and takes drops for the whole window (src/api/files.ts).
import { Button as SdkButton } from "@ui-sdk/react/button";
import { Input } from "@ui-sdk/react/input";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@ui-sdk/react/menu";
import { ChevronDown, Paperclip, Settings, X } from "lucide-react";
import { type ReactNode, useRef } from "react";
import { Button } from "../button/Button";
import { DrawFour } from "../draw-four/DrawFour";
import { FileChip } from "../file-chip/FileChip";
import { SetMenu, type SetMenuProps } from "../set-menu/SetMenu";
import { SizePicker } from "../size-picker/SizePicker";
import { canDraw, canStart, type MakeField } from "../start-make/field";
import "../menu.css";
import "./top-bar.css";

export type Need = { id: string; text: string; sub?: string };

type Props = {
  /** The open set and the way to the others. Null while nothing is open. */
  set: SetMenuProps | null;
  assetName: string | null;
  /** The asset's folder name, in the tooltip of its name in words. */
  assetTitle?: string;
  /** The Make field. Null while nothing is open: then it stands in the middle of the window (kit/start-make). */
  make: MakeField | null;
  /** The one running make: what it makes ("Hen"), and all of it for the tooltip ("Hen · Version 5 · bake maps · 2:14"). */
  status?: { name: string; line: string; onOpen: () => void } | null;
  /** The makes waiting in line (kit/make-line), beside the running one. */
  line?: ReactNode;
  needs: Need[];
  onNeed: (id: string) => void;
  onSettings: () => void;
  /** The Settings screen is open: the breadcrumb says so and its button becomes the way back. */
  settingsOpen?: boolean;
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
        {p.set && <SetMenu {...p.set} />}
        {p.set && p.assetName && <span aria-hidden="true">/</span>}
        {p.assetName && (
          <span className="tpb-crumb" aria-current="page" title={p.assetTitle ?? p.assetName}>
            {p.assetName}
          </span>
        )}
      </nav>
      {p.make && <Field make={p.make} sizeOpen={p.sizeOpen} force={p.force?.field} />}
      <div className="tpb-mid">
        {p.status && (
          <SdkButton className="tpb-status" onClick={p.status.onOpen} title={p.status.line} aria-label={`Running: ${p.status.line}. Open it`}>
            <i className="tpb-dot" aria-hidden="true" />
            <span>
              <span className="tpb-making">Making </span>
              {p.status.name}
            </span>
          </SdkButton>
        )}
        {p.line}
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
    <div className="tpb-make" data-filled={!!f.words || !!f.file || f.four || undefined}>
      <div className="tpb-drop" data-dragging={f.dragging || undefined}>
        <div className="tpb-field" data-force={force}>
          <span className="tpb-new" aria-hidden="true">
            New asset
          </span>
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
              aria-label="New asset: type words, or drop a picture or a model file"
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
      {canDraw(f) && <DrawFour checked={f.four} onCheckedChange={f.onFourChange} onEnter={() => ready && f.onMake()} onClicked={() => words.current?.focus()} />}
      <SizePicker value={f.size} onValueChange={f.onSizeChange} target="the new asset" open={sizeOpen} />
      <Button className="tpb-go" disabled={!ready} onClick={f.onMake}>
        Make new
      </Button>
    </div>
  );
}
