// Judge's light rows (docs/design-ui.md, "Image compare in Judge"): one row per light, picked one at a time; picking
// a row re-renders the viewport under that light. Each row shows the light's name, a short note and, when one has
// been measured, a score bar. No light score is measured by the flow yet, so rows say so instead of drawing a bar.
// Behaviour: UI SDK RadioGroup / Radio (one tab stop, arrows, aria-checked). Look: the "current row" style.
// Hand-rolled: bencho has no row picker with a value (searched "pick one option from a short list of rows radio").
import { Radio, RadioGroup } from "@ui-sdk/react/radio";
import type { ReactNode } from "react";
import "./light-rows.css";

export type LightRow<T extends string> = { value: T; name: string; note: string; score?: ReactNode };

type Props<T extends string> = {
  rows: LightRow<T>[];
  value: T;
  onValueChange?: (v: T) => void;
  label?: string;
  force?: Partial<Record<T, string>>;
};

export function LightRows<T extends string>({ rows, value, onValueChange, label = "Judge lights", force }: Props<T>) {
  return (
    <RadioGroup className="lrw" aria-label={label} value={value} onValueChange={(v) => v != null && onValueChange?.(v as T)}>
      {rows.map((r) => (
        <Radio key={r.value} value={r.value} className="lrw-row" data-force={force?.[r.value]}>
          <span className="lrw-name">{r.name}</span>
          <span className="lrw-note">{r.note}</span>
          <span className="lrw-score mono">{r.score ?? "no score"}</span>
        </Radio>
      ))}
    </RadioGroup>
  );
}
