// A short pick-one row: the Bake inspector's "Texture size" (128 px / 256 px). Behaviour: UI SDK RadioGroup and
// Radio (one tab stop, arrow keys, aria-checked). Look: the checked pill in the accent selected style
// (docs/design-ui.md, "Bake map chips"). Hand-rolled: bencho's pick-one blocks (jelly-tabs, magnet-select,
// fold-dropdown, option-wheel) are a tab bar, a swelling picker, a dropdown and a drum, not a radio row; jelly-tabs
// is the stage picker's look already.
import { Radio, RadioGroup } from "@ui-sdk/react/radio";
import "./choice.css";

type Props<T extends string> = {
  label: string;
  options: { value: T; label: string; disabled?: boolean }[];
  value: T | null;
  onValueChange?: (v: T) => void;
  disabled?: boolean;
  readOnly?: boolean;
  force?: Partial<Record<T, string>>;
};

export function ChoicePills<T extends string>({ label, options, value, onValueChange, disabled, readOnly, force }: Props<T>) {
  return (
    <RadioGroup
      className="chp"
      aria-label={label}
      value={value}
      disabled={disabled}
      readOnly={readOnly}
      onValueChange={(v) => v != null && onValueChange?.(v as T)}
    >
      {options.map((o) => (
        <Radio key={o.value} value={o.value} disabled={o.disabled} className="chp-pill" data-force={force?.[o.value]}>
          {o.label}
        </Radio>
      ))}
    </RadioGroup>
  );
}
