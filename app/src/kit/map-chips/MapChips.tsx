// Bake map toggles. Look and motion: bencho `filter-chips`, rebuilt from docs/design-ui.md (the bencho
// source is Bencho Pro and is not copied here). Behaviour: UI SDK ToggleGroup (multiple) with Toggle
// (aria-pressed, arrow keys between chips, one tab stop).
import { Toggle, ToggleGroup } from "@ui-sdk/react/toggle";
import { useState } from "react";
import { type BakeMap, DEFAULT_ON, MAP_LABEL, MAPS, previewAfter } from "./chips";
import "./map-chips.css";

type Props = {
  maps?: readonly BakeMap[];
  defaultValue?: BakeMap[];
  value?: BakeMap[];
  /** The map the viewport shows, when the caller keeps it (otherwise the chips keep it). */
  shown?: BakeMap | null;
  onValueChange?: (on: BakeMap[], shown: BakeMap | null) => void;
  disabled?: boolean;
  /** Lab only: force a visual state per chip. */
  force?: Partial<Record<BakeMap, string>>;
  label?: string;
};

export function MapChips({
  maps = MAPS,
  defaultValue = DEFAULT_ON,
  value,
  shown: shownProp,
  onValueChange,
  disabled,
  force,
  label = "Maps",
}: Props) {
  const [inner, setInner] = useState<BakeMap[]>(defaultValue);
  const on = value ?? inner;
  const [shownInner, setShown] = useState<BakeMap | null>(on[0] ?? null);
  const shown = shownProp !== undefined ? shownProp : shownInner;

  return (
    <div className="mch-wrap">
      <ToggleGroup
        multiple
        className="mch"
        aria-label={label}
        value={on}
        disabled={disabled}
        onValueChange={(next) => {
          const n = next as BakeMap[];
          const s = previewAfter(maps, on, n, shown);
          setInner(n);
          setShown(s);
          onValueChange?.(n, s);
        }}
      >
        {maps.map((m) => (
          <Toggle key={m} value={m} className="mch-chip" data-force={force?.[m]}>
            <svg className="mch-mark" viewBox="0 0 14 14" width="14" height="14" aria-hidden="true">
              <path className="mch-a" d="M7 3v8" />
              <path className="mch-b" d="M3 7h8" />
            </svg>
            {MAP_LABEL[m]}
          </Toggle>
        ))}
      </ToggleGroup>
      <p className="mch-shown mono" aria-live="polite">
        Viewport shows: {shown ? MAP_LABEL[shown] : "no map"}
      </p>
    </div>
  );
}
