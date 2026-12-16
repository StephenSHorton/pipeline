// What Accept did and where the game files are (docs/decisions.md D30, change 6), the line under the decision bar's field:
// "In the farm set · Game files for [s&box] [Unreal] [Roblox] All files". Each button opens that engine's folder in Finder.
// What has to be set by hand after an import (Roblox's ResampleMode) shows only once that engine is pressed.
// Look: bencho has nothing close (searched "row of open folder buttons with a small note after press":
// notify-widget is the nearest, a pill of notifications). Behaviour: kit
// Button (UI SDK Button) and UI SDK Popover for the note, which stays while the person is in Finder.
import { Popover, PopoverContent, PopoverDescription, PopoverTitle } from "@ui-sdk/react/popover";
import { Check, Folder } from "lucide-react";
import { useRef, useState } from "react";
import type { Engine, OpenedFiles } from "../../api/contract";
import { Button } from "../button/Button";
import { time12 } from "../words";
import "../menu.css";
import "./game-files.css";

export const ENGINE_NAME: Record<Engine, string> = { sbox: "s&box", unreal: "Unreal", roblox: "Roblox" };

export type FilesProps = {
  /** The version the files are of. */
  n: number;
  /** The engines this version has files for. */
  engines: Engine[];
  /** ISO time they were written. */
  at: string | null;
  /** What to do by hand after importing into an engine, if anything. */
  after?: Partial<Record<Engine, string>>;
  /** Null: it could not be opened, and that was said elsewhere. */
  onOpen: (engine: Engine | null) => Promise<OpenedFiles | null>;
  /** Lab only. */
  told?: { engine: Engine; folder: string; opened: boolean };
};

export function GameFiles({ set, there, files }: { set: string | null; there: boolean; files: FilesProps }) {
  const { n, engines, at, after = {}, onOpen } = files;
  const [told, setTold] = useState<({ engine: Engine | null } & OpenedFiles) | null>(files.told ?? null);
  const btns = useRef<Partial<Record<Engine | "all", HTMLButtonElement | null>>>({});
  const open = async (engine: Engine | null) => {
    setTold(null);
    const r = await onOpen(engine);
    // Finder is in front now and says the rest by itself, unless something is left to do by hand
    if (r && (!r.opened || (engine && after[engine]))) setTold({ engine, ...r });
  };
  const name = told?.engine ? ENGINE_NAME[told.engine] : "All";
  return (
    <div className="gmf">
      {set && (
        <>
          <span className="gmf-set" data-there={there || undefined} role="status">
            {there && <Check size={14} strokeWidth={2} aria-hidden="true" />}
            {set}
          </span>
          <span aria-hidden="true">·</span>
        </>
      )}
      <span role="group" aria-label={`Game files of Version ${n}`} className="gmf-group">
        {engines.length > 0 && <span>Game files for</span>}
        {engines.map((e) => (
          <Button key={e} className="gmf-btn" ref={(b: HTMLButtonElement | null) => void (btns.current[e] = b)} onClick={() => open(e)}>
            <Folder size={14} strokeWidth={2} aria-hidden="true" />
            {ENGINE_NAME[e]}
          </Button>
        ))}
        <Button
          variant="quiet"
          className="gmf-all"
          ref={(b: HTMLButtonElement | null) => void (btns.current.all = b)}
          title={at ? `Every game file of Version ${n}, written ${time12(at)}` : undefined}
          onClick={() => open(null)}
        >
          All files
        </Button>
      </span>
      <Popover open={!!told} onOpenChange={(o, d) => {
          // Finder comes in front as it opens: the note is for when the person is back
          if (!o && d.reason !== "window-blur" && d.reason !== "focus-out") setTold(null);
        }} modal={false}>
        <PopoverContent className="kmenu gmf-told" anchor={btns.current[told?.engine ?? "all"] ?? null} side="top" align="start" sideOffset={8} initialFocus="none" finalFocus="none">
          <PopoverTitle className="gmf-told-title">{told?.opened ? `${name} files opened in Finder` : `${name} files are here`}</PopoverTitle>
          <PopoverDescription className="gmf-told-say">
            {told && !told.opened && <span className="mono gmf-path">{told.folder}</span>}
            {told?.engine && after[told.engine]}
          </PopoverDescription>
        </PopoverContent>
      </Popover>
    </div>
  );
}
