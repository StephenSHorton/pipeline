import { useState } from "react";
import { LightRows } from "../../kit/light-rows/LightRows";
import { Bar } from "../../kit/readouts/Readouts";
import type { Light } from "../../kit/viewport-toolbar/tools";
import { Page, State } from "../State";

const ROWS = [
  { value: "noon" as Light, name: "Noon sun", note: "Warm key from high up" },
  { value: "lantern" as Light, name: "Lantern", note: "Warm lamp low at the side" },
  { value: "overcast" as Light, name: "Overcast", note: "Soft sky light" },
];

export function LightRowsLab() {
  const [l, setL] = useState<Light>("noon");
  return (
    <Page title="Judge light rows" intro="One light picked at a time (UI SDK RadioGroup). With no measured score a row says so; a score, once the flow measures one, is a Meter.">
      <State name="Live" note={`Picked: ${l}. Arrow keys move the pick.`}>
        <div style={{ width: 300 }}>
          <LightRows rows={ROWS} value={l} onValueChange={setL} />
        </div>
      </State>
      <State name="Hover and focus" note="Hover on Lantern, focus on Overcast.">
        <div style={{ width: 300 }}>
          <LightRows rows={ROWS} value="noon" force={{ lantern: "hover", overcast: "focus" }} />
        </div>
      </State>
      <State name="With a score (placeholder)" note="How a measured score would sit; nothing measures one yet.">
        <div style={{ width: 300 }}>
          <LightRows rows={ROWS.map((r, i) => ({ ...r, score: i === 0 ? <span style={{ display: "inline-block", width: 60 }}><Bar label="" value={70} text="placeholder" /></span> : undefined }))} value="noon" />
        </div>
      </State>
    </Page>
  );
}
