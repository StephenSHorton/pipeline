// Skin / Half / Inside (docs/decisions.md D77): what of a model with inside parts is shown. Only there while one on view has them.
// Look: the view controls' own segmented control. Bencho: searched "three-way segmented switch to change what a view shows"
// (jelly-tabs, Bencho Pro) and "x-ray or cutaway toggle" (nothing close). Behaviour: UI SDK SegmentedControl.
import { SegmentedControl, SegmentedControlIndicator, SegmentedControlItem } from "@ui-sdk/react/segmented-control";
import type { InsideView } from "./inside";
import "../view-controls/view-controls.css";

const WORDS: [InsideView, string][] = [["skin", "Skin"], ["half", "Half"], ["inside", "Inside"]];

type Props = {
  value: InsideView;
  onChange: (v: InsideView) => void;
  disabled?: boolean;
  /** Lab only: a forced visual state ("focus"). */
  force?: string;
};

export function InsideSwitch({ value, onChange, disabled, force }: Props) {
  return (
    <SegmentedControl className="vcl-look" aria-label="Under the skin" value={value} disabled={disabled} onValueChange={(v) => v && onChange(v as InsideView)} data-force={force}>
      <SegmentedControlIndicator className="vcl-look-ind" />
      {WORDS.map(([v, word]) => (
        <SegmentedControlItem key={v} className="vcl-look-item mono" value={v}>
          {word}
        </SegmentedControlItem>
      ))}
    </SegmentedControl>
  );
}
