// Models list (docs/generator.md 9.2, the Settings screen's left column): a nav labelled "Models", one row per
// registry model: its name, what it is for, and its state in mono ("Needs your OK", "Downloading 1.2 GB of 2.6 GB",
// "Ready · found on this Mac"). Arrow keys move, Enter (or a click) shows that model's licence on the right.
// Look: bencho has no list of items with a status (searched "settings list of items with status, select one to see
// details": roster is a multi-select of people, status-picker a badge ring; "sidebar navigation list rows keyboard
// select": line-sidebar, collapsing-sidebar, magnet-select are motion pieces). Rows use the kit's "current row"
// recipe, as the versions column does. Behaviour: UI SDK Listbox with activation="manual".
import { Listbox, ListboxGroup, ListboxGroupLabel, ListboxItem } from "@ui-sdk/react/listbox";
import { useEffect, useId, useRef } from "react";
import type { ModelView } from "../../api/contract";
import { isReady, modelName, modelWhat, rowFiles, stateText, stateTone, waitsBehind } from "../models/models";
import { SoftScroll } from "../soft-scroll/SoftScroll";
import "./model-list.css";

type Props = {
  models: ModelView[];
  selected: string | null;
  onSelect: (id: string) => void;
  /** Models a refused make waits on: first in the list, under "For your make · 1 of 4 ready". */
  need?: string[];
  /** The app's models folder, to tell files found on this Mac from downloaded ones. */
  modelsDir?: string | null;
  /** Lab only: force a row's look ("hover", "focus"). */
  force?: Record<string, string>;
};

export function ModelList({ models, selected, onSelect, need = [], modelsDir, force }: Props) {
  const id = useId();
  const nav = useRef<HTMLElement>(null);
  // the shown model's row stays in sight when it changes, when the list arrives and when the window gets lower
  // (Next moves down a list that may scroll); only this list scrolls, never the page
  useEffect(() => {
    const view = nav.current?.querySelector<HTMLElement>(".sfs-viewport");
    if (!view) return;
    const keep = () => {
      const row = view.querySelector<HTMLElement>("[data-selected]");
      if (!row) return;
      const r = row.getBoundingClientRect();
      const v = view.getBoundingClientRect();
      if (r.top < v.top + 24) view.scrollTop += r.top - v.top - 24;
      else if (r.bottom > v.bottom - 24) view.scrollTop += r.bottom - v.bottom + 24;
    };
    const ro = new ResizeObserver(keep); // also calls once at the start
    ro.observe(view);
    return () => ro.disconnect();
  }, [selected, models.length]);
  const row = (m: ModelView) => {
    const files = rowFiles(m);
    const behind = waitsBehind(m, models);
    return (
      <ListboxItem key={m.id} value={m.id} className="mdl-row" data-tone={stateTone(m)} data-need={need.includes(m.id) || undefined} data-force={force?.[m.id]}>
        <span className="mdl-name">{modelName(m)}</span>
        <span className="mdl-for">{modelWhat(m)}</span>
        <span className="mdl-state mono">{behind ? `In line after ${modelName(behind)}` : stateText(m, modelsDir)}</span>
        {files && <span className="mdl-files mono">{files}</span>}
      </ListboxItem>
    );
  };
  // what a refused make waits on comes first, under its own heading with how far along it is
  const needed = models.filter((m) => need.includes(m.id));
  const rest = models.filter((m) => !need.includes(m.id));
  return (
    <nav className="mdl" aria-label="Models" ref={nav}>
      {!needed.length && (
        <p className="section-label mdl-head" id={`${id}-head`}>
          Models · {models.length}
        </p>
      )}
      <SoftScroll className="mdl-scroll">
        <Listbox
          className="mdl-list"
          {...(needed.length ? { "aria-label": "Models" } : { "aria-labelledby": `${id}-head` })}
          activation="manual"
          value={selected}
          onValueChange={(v) => v != null && onSelect(String(v))}
        >
          {needed.length ? (
            <>
              <ListboxGroup className="mdl-group">
                <ListboxGroupLabel className="section-label mdl-head">
                  For your make · {needed.filter(isReady).length} of {needed.length} ready
                </ListboxGroupLabel>
                {needed.map(row)}
              </ListboxGroup>
              {rest.length > 0 && (
                <ListboxGroup className="mdl-group">
                  <ListboxGroupLabel className="section-label mdl-head">Not needed now · {rest.length}</ListboxGroupLabel>
                  {rest.map(row)}
                </ListboxGroup>
              )}
            </>
          ) : (
            models.map(row)
          )}
        </Listbox>
      </SoftScroll>
    </nav>
  );
}
