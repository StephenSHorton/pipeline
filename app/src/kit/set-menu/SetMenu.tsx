// The set's name in the top bar, a menu (docs/design-ui.md, "Top bar"; D30, change 7): the sets this app knows with the open
// one ticked, then New set and Open a folder. Picking a set, also the open one, goes to its screen.
// Look: the app's small menus (kit/menu.css). bencho has no such switcher (searched "workspace switcher menu in a header":
// liq-create is the nearest, a pill that melts into a create menu). Behaviour: UI SDK Menu with a radio group for the sets.
import { Button as SdkButton } from "@ui-sdk/react/button";
import { Menu, MenuContent, MenuItem, MenuItemIndicator, MenuRadioGroup, MenuRadioItem, MenuSeparator, MenuTrigger } from "@ui-sdk/react/menu";
import { Check, ChevronDown } from "lucide-react";
import type { KnownSet } from "../../api/contract";
import { setChoices } from "./sets";
import "../menu.css";
import "./set-menu.css";

export type SetMenuProps = {
  /** The open set. */
  name: string;
  path: string;
  /** The sets the app knows, the one opened last first. */
  sets: KnownSet[];
  onGo: (path: string) => void;
  onNew: () => void;
  onFolder: () => void;
  /** What agents have shown, still kept (D79). Left out while there is nothing. */
  onPresentations?: () => void;
  /** The menu is opening: time to read the sets again. */
  onOpening?: () => void;
  /** Lab only. */
  open?: boolean;
};

export function SetMenu({ name, path, sets, onGo, onNew, onFolder, onPresentations, onOpening, open }: SetMenuProps) {
  return (
    <Menu open={open} modal={false} onOpenChange={(o) => o && onOpening?.()}>
      <MenuTrigger render={<SdkButton />} className="stn mono" aria-label={`Set: ${name}`} title={path}>
        <span className="stn-name">{name}</span>
        <ChevronDown size={14} strokeWidth={2} aria-hidden="true" />
      </MenuTrigger>
      <MenuContent className="kmenu stn-menu" side="bottom" align="start" sideOffset={6}>
        <MenuRadioGroup value={path} className="stn-sets" aria-label="Your sets">
          {setChoices({ name, path }, sets).map((s) => (
            <MenuRadioItem key={s.path} value={s.path} className="kmenu-item" label={s.name} closeOnSelect onClick={() => onGo(s.path)} title={s.path}>
              <span className="stn-tick" aria-hidden="true">
                <MenuItemIndicator>
                  <Check size={14} strokeWidth={2} />
                </MenuItemIndicator>
              </span>
              <span className="stn-item">
                {s.name}
                {s.where && <span className="kmenu-sub">{s.where}</span>}
              </span>
            </MenuRadioItem>
          ))}
        </MenuRadioGroup>
        <MenuSeparator className="stn-line" />
        <MenuItem className="kmenu-item stn-plain" onClick={onNew}>
          New set
        </MenuItem>
        <MenuItem className="kmenu-item stn-plain" onClick={onFolder}>
          Open a folder
        </MenuItem>
        {onPresentations && (
          <>
            <MenuSeparator className="stn-line" />
            <MenuItem className="kmenu-item stn-plain" onClick={onPresentations}>
              Presentations
            </MenuItem>
          </>
        )}
      </MenuContent>
    </Menu>
  );
}
