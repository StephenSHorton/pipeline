import { SetRail } from "../../kit/set-rail/SetRail";
import { Page, State } from "../State";

const ASSETS = [
  { key: "a", name: "first-asset", stage: "export", open: true },
  { key: "b", name: "second-asset", stage: "bake", open: false },
  { key: "c", name: "third-asset", stage: null, open: false },
];

export function SetRailLab() {
  return (
    <Page
      title="Set rail"
      intro="The set's assets, the open one as the current row, the style brief and the worker status. Rows are UI SDK Buttons with aria-current. Names here are placeholders."
    >
      <State name="Idle" note="The open asset is the current row (raised plus a dithered stripe).">
        <div style={{ width: 220, height: 360 }}>
          <SetRail setName="placeholder-set" assets={ASSETS} brief="No style brief yet: Concept is not in the flow." worker={{ label: "make-asset · this Mac", percent: null, busy: false }} />
        </div>
      </State>
      <State name="Working, hover and focus" note="Worker busy at 40 %; hover on row two, focus on row three.">
        <div style={{ width: 220, height: 360 }}>
          <SetRail
            setName="placeholder-set"
            assets={ASSETS}
            force={{ b: "hover", c: "focus" }}
            worker={{ label: "make-asset · this Mac", percent: 40, busy: true }}
          />
        </div>
      </State>
      <State name="One asset" note="A folder alone in its parent.">
        <div style={{ width: 220, height: 200 }}>
          <SetRail setName="solo" assets={[ASSETS[0]!]} worker={{ label: "make-asset · this Mac", percent: null, busy: false }} />
        </div>
      </State>
    </Page>
  );
}
