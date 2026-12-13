// Models list (docs/generator.md 9.2, the Settings screen's left column): a nav labelled "Models", one row per
// registry model: its name, what it is for, and its state in mono ("Needs your OK", "Downloading 1.2 GB of 2.6 GB",
// "Ready · found on this Mac"). Arrow keys move, Enter (or a click) shows that model's licence on the right.
// Look: bencho has no list of items with a status (searched "settings list of items with status, select one to see
// details": roster is a multi-select of people, status-picker a badge ring; "sidebar navigation list rows keyboard
// select": line-sidebar, collapsing-sidebar, magnet-select are motion pieces). Rows use the kit's "current row"
// recipe, as the versions column does. Behaviour: UI SDK Listbox with activation="manual".
import { Listbox, ListboxItem } from "@ui-sdk/react/listbox";
import { useId } from "react";
import type { ModelView } from "../../api/contract";
import { stateText, stateTone } from "../models/models";
import "./model-list.css";

type Props = {
  models: ModelView[];
  selected: string | null;
  onSelect: (id: string) => void;
  /** Models a refused make waits on: marked "needed for your make". */
  need?: string[];
  /** The app's models folder, to tell files found on this Mac from downloaded ones. */
  modelsDir?: string | null;
  /** Lab only: force a row's look ("hover", "focus"). */
  force?: Record<string, string>;
};

export function ModelList({ models, selected, onSelect, need = [], modelsDir, force }: Props) {
  const id = useId();
  return (
    <nav className="mdl" aria-label="Models">
      <p className="section-label mdl-head" id={`${id}-head`}>
        Models · {models.length}
      </p>
      <Listbox
        className="mdl-list"
        aria-labelledby={`${id}-head`}
        activation="manual"
        value={selected}
        onValueChange={(v) => v != null && onSelect(String(v))}
      >
        {models.map((m) => (
          <ListboxItem key={m.id} value={m.id} className="mdl-row" data-tone={stateTone(m)} data-need={need.includes(m.id) || undefined} data-force={force?.[m.id]}>
            <span className="mdl-name">{m.name}</span>
            <span className="mdl-for">{m.for}</span>
            <span className="mdl-state mono">{stateText(m, modelsDir)}</span>
            {need.includes(m.id) && <span className="mdl-need mono">needed for your make</span>}
          </ListboxItem>
        ))}
      </Listbox>
    </nav>
  );
}
