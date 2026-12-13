// Six-stage picker. Look and motion: bencho `jelly-tabs`, rebuilt from docs/design-ui.md (the bencho source
// is Bencho Pro and is not copied here). Behaviour: UI SDK Tabs (tablist, arrow keys, selection, ARIA).
import { Tabs, TabsList, TabsPanel, TabsTab } from "@ui-sdk/react/tabs";
import { type CSSProperties, useLayoutEffect, useRef, useState } from "react";
import { pushOffsets, rippleDelay, type Stage, STAGES } from "./logic";
import "./stage-picker.css";

type Props = {
  stages?: Stage[];
  value?: string;
  defaultValue?: string;
  onValueChange?: (value: string) => void;
  /** Render the blurb of the selected stage as the tab panel. */
  showBlurb?: boolean;
  disabled?: boolean;
  label?: string;
  /** Lab only: force a visual state on one tab, by value. */
  force?: Record<string, string>;
};

export function StagePicker({
  stages = STAGES,
  value,
  defaultValue,
  onValueChange,
  showBlurb = true,
  disabled = false,
  label = "Stages",
  force,
}: Props) {
  const [inner, setInner] = useState(defaultValue ?? stages[0]?.value ?? "");
  const current = value ?? inner;
  const tabs = useRef<(HTMLElement | null)[]>([]);
  const [widths, setWidths] = useState<number[]>([]);
  // The jelly and the push play on a pick, not when the picker first appears.
  const [moved, setMoved] = useState(false);

  // Unscaled widths: offsetWidth ignores transforms, so the swell does not feed back into the push.
  useLayoutEffect(() => {
    setWidths(tabs.current.map((el) => el?.offsetWidth ?? 0));
  }, [stages]);

  const sel = Math.max(0, stages.findIndex((s) => s.value === current));
  const offsets = pushOffsets(widths.length ? widths : stages.map(() => 0), sel);

  return (
    <Tabs
      className="stp"
      value={current}
      onValueChange={(v) => {
        if (v == null) return;
        setMoved(true);
        setInner(v);
        onValueChange?.(v);
      }}
      data-disabled={disabled || undefined}
      data-moved={moved || undefined}
    >
      <TabsList className="stp-list" aria-label={label}>
        {stages.map((s, i) => (
          <TabsTab
            key={s.value}
            value={s.value}
            disabled={disabled || s.disabled}
            className="stp-tab"
            data-force={force?.[s.value]}
            ref={(el: HTMLElement | null) => {
              tabs.current[i] = el;
            }}
            style={
              {
                "--x": `${offsets[i] ?? 0}px`,
                "--delay": `${rippleDelay(i, sel)}ms`,
              } as CSSProperties
            }
          >
            <span className="stp-face">{s.label}</span>
          </TabsTab>
        ))}
      </TabsList>
      {showBlurb &&
        stages.map((s) => (
          <TabsPanel key={s.value} value={s.value} className="stp-blurb">
            {s.blurb}
          </TabsPanel>
        ))}
    </Tabs>
  );
}
