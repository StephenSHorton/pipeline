// Triangle budget slider. Look: bencho `budget-slider`, rebuilt from docs/design-ui.md (the bencho source is
// Bencho Pro and is not copied here). Behaviour: UI SDK Slider (pointer press/drag with capture, arrow,
// Shift+arrow, PageUp/PageDown, Home/End, ARIA, aria-valuetext through `format`).
import { Slider, SliderControl, SliderThumb, SliderTrack } from "@ui-sdk/react/slider";
import { type CSSProperties, useState } from "react";
import { barHeight, barKind, count, pillAt, statusText, tone } from "./budget";
import "./budget-slider.css";

type Props = {
  min?: number;
  max?: number;
  target?: number;
  /** How far over the target still reads as "a little over". */
  slack?: number;
  step?: number;
  largeStep?: number;
  value?: number;
  defaultValue?: number;
  onValueChange?: (v: number) => void;
  disabled?: boolean;
  label?: string;
  bars?: number;
  /** Lab only: show a state a still screenshot cannot reach ("hover", "focus", "held"). */
  force?: string;
};

export function BudgetSlider({
  min = 400,
  max = 3000,
  target = 1500,
  slack = 300,
  step = 50,
  largeStep = 500,
  value,
  defaultValue = 1200,
  onValueChange,
  disabled,
  label = "Triangle budget",
  bars = 31,
  force,
}: Props) {
  const [inner, setInner] = useState(defaultValue);
  const v = value ?? inner;
  const p = (v - min) / (max - min);
  const t = tone(v, target, slack);
  const markAt = (target - min) / (max - min);
  const held = force?.includes("held");

  return (
    <div className="bgs" data-tone={t} data-force={force} data-disabled={disabled || undefined}>
      <Slider
        className="bgs-slider"
        min={min}
        max={max}
        step={step}
        largeStep={largeStep}
        value={v}
        disabled={disabled}
        format={(n: number) => `${count(n)} triangles · ${statusText(n, target, slack)}`}
        onValueChange={(n) => {
          const next = Array.isArray(n) ? n[0]! : n;
          setInner(next);
          onValueChange?.(next);
        }}
        data-held={held || undefined}
      >
        <SliderControl className="bgs-control">
          <span className="bgs-pill mono" style={{ left: `${pillAt(p) * 100}%` }} aria-hidden="true">
            {count(v)}
          </span>
          <SliderTrack className="bgs-track">
            <span className="bgs-bars" aria-hidden="true">
              {Array.from({ length: bars }, (_, i) => (
                <span
                  key={i}
                  data-kind={barKind(i, bars, p)}
                  style={
                    {
                      "--h-rest": `${barHeight(i, bars, p, false).toFixed(2)}px`,
                      "--h-held": `${barHeight(i, bars, p, true).toFixed(2)}px`,
                    } as CSSProperties
                  }
                />
              ))}
            </span>
            <SliderThumb className="bgs-thumb" aria-label={label} />
          </SliderTrack>
          <i className="bgs-mark" style={{ left: `${markAt * 100}%` }} aria-hidden="true" />
        </SliderControl>
      </Slider>
      <p className="bgs-status mono" aria-hidden="true">
        {statusText(v, target, slack)}
      </p>
    </div>
  );
}
