// "Draw 4, I'll pick" (docs/decisions.md D74): the one small choice beside Make on the start screen and in the top bar. Off
// for every new asset; the plain Make does not change. In a narrow top bar the words are "Draw 4", the name stays whole.
// Look: hand-rolled. bencho has no plain checkbox (searched "small checkbox or toggle with a label beside a submit
// button"); the box is filled with ink when checked, never yellow. Behaviour: UI SDK Checkbox (Space, focus, checked).
import { Checkbox, CheckboxIndicator } from "@ui-sdk/react/checkbox";
import { Check } from "lucide-react";
import "./draw-four.css";

type Props = {
  checked: boolean;
  onCheckedChange: (on: boolean) => void;
  /** Enter on the box: make it, as in the words field. */
  onEnter?: () => unknown;
  /** After a click, not Space: the words get the keyboard back. */
  onClicked?: () => void;
  /** Lab only. */
  force?: string;
};

export function DrawFour({ checked, onCheckedChange, onEnter, onClicked, force }: Props) {
  return (
    <label className="drf" data-force={force} onClick={(e) => e.detail > 0 && requestAnimationFrame(() => onClicked?.())}>
      <Checkbox
        className="drf-box"
        aria-label="Draw 4, I'll pick"
        checked={checked}
        onCheckedChange={(on) => onCheckedChange(on === true)}
        onKeyDown={(e) => {
          if (e.key !== "Enter") return;
          e.preventDefault();
          if (!e.repeat) void onEnter?.();
        }}
      >
        <CheckboxIndicator className="drf-check">
          <Check size={11} strokeWidth={3.5} aria-hidden="true" />
        </CheckboxIndicator>
      </Checkbox>
      <span aria-hidden="true">
        Draw 4<span className="drf-pick">, I'll pick</span>
      </span>
    </label>
  );
}
