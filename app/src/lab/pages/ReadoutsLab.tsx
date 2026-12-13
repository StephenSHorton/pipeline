import { Bar, Facts, Section } from "../../kit/readouts/Readouts";
import { Page, State } from "../State";

export function ReadoutsLab() {
  return (
    <Page
      title="Readouts"
      intro="Fact rows (display-only) and measured bars (UI SDK Meter, 75 % accent dither). Values on this page are placeholders to show the states; the Workbench fills them from the asset's reports."
    >
      <State name="Facts" note="Label, mono value; a tone dot when the value is a verdict.">
        <div style={{ width: 300 }}>
          <Section title="Placeholder facts">
            <Facts
              facts={[
                { label: "Plain value", value: "1,234" },
                { label: "Passed", value: "ok", tone: "ok" },
                { label: "Warning", value: "1 warn", tone: "warn" },
                { label: "Failed", value: "2 FAIL", tone: "bad" },
                { label: "Off by settings", value: "off", tone: "off", hint: "A hint line runs under the row when a value needs a reason." },
              ]}
            />
          </Section>
        </div>
      </State>
      <State name="Bars" note="Accent, warn and bad tones; text is what a screen reader hears too.">
        <div style={{ width: 300, display: "grid", gap: 14 }}>
          <Bar label="Accent, 62 %" value={62} />
          <Bar label="Warn" value={80} tone="warn" text="80 of 100" />
          <Bar label="Bad" value={100} tone="bad" text="over" />
          <Bar label="Empty" value={0} />
        </div>
      </State>
    </Page>
  );
}
