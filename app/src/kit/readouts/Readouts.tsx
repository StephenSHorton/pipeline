// Readouts for the stage inspector: fact rows (label, mono value, an optional state) and measured bars.
// Facts are display-only (no focus, input or state; listed in docs/kit.md). A bar is a UI SDK Meter (a value in
// a known range, announced the same as it is drawn), filled with the 75 % accent dither. Hand-rolled: bencho's
// readout blocks (context-meter, gauge, race-bars, stacked-bars) are charts, not a fact list or a flat meter.
import { Meter, MeterIndicator, MeterLabel, MeterTrack, MeterValue } from "@ui-sdk/react/meter";
import type { ReactNode } from "react";
import "./readouts.css";

export type FactTone = "ok" | "warn" | "bad" | "off";
export type Fact = { label: string; value: ReactNode; tone?: FactTone; hint?: string };

export function Facts({ facts, label }: { facts: Fact[]; label?: string }) {
  return (
    <dl className="rdo-facts" aria-label={label}>
      {facts.map((f) => (
        <div key={f.label} className="rdo-fact" data-tone={f.tone}>
          <dt>{f.label}</dt>
          <dd className="mono">
            {f.tone && <i className="rdo-dot" aria-hidden="true" />}
            {f.value}
          </dd>
          {f.hint && <p className="rdo-hint">{f.hint}</p>}
        </div>
      ))}
    </dl>
  );
}

type BarProps = {
  label: string;
  value: number;
  min?: number;
  max?: number;
  /** The text shown and announced; default the percentage. */
  text?: string;
  tone?: "accent" | "warn" | "bad";
};

export function Bar({ label, value, min = 0, max = 100, text, tone = "accent" }: BarProps) {
  return (
    <Meter className="rdo-bar" value={value} min={min} max={max} data-tone={tone} format={text ? () => text : { style: "percent", maximumFractionDigits: 1 }}>
      <MeterLabel className="rdo-bar-label">{label}</MeterLabel>
      <MeterValue className="rdo-bar-value mono" />
      <MeterTrack className="rdo-bar-track">
        <MeterIndicator className="rdo-bar-fill" />
      </MeterTrack>
    </Meter>
  );
}

/** A section heading inside the inspector. */
export function Section({ title, children, aside }: { title: string; children: ReactNode; aside?: ReactNode }) {
  return (
    <section className="rdo-section">
      <header>
        <h3 className="section-label">{title}</h3>
        {aside}
      </header>
      {children}
    </section>
  );
}
