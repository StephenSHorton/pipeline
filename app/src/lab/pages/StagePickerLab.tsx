import { useState } from "react";
import { StagePicker } from "../../kit/stage-picker/StagePicker";
import { STAGES } from "../../kit/stage-picker/logic";
import { Page, State } from "../State";

export function StagePickerLab() {
  const [v, setV] = useState("reduce");
  return (
    <Page
      title="Six-stage picker"
      intro="bencho jelly-tabs on UI SDK Tabs. Click or use the arrow keys: the picked pill swells like jelly and the others slide away, rippling outward."
    >
      <State name="Live" note={`Selected: ${v}. Tab in, then Left / Right / Home / End.`} wide>
        <StagePicker value={v} onValueChange={setV} />
      </State>
      <State name="Rest" note="Concept selected." wide>
        <StagePicker defaultValue="concept" showBlurb={false} />
      </State>
      <State name="Hover" note="Pointer over Bake: its text goes to ink." wide>
        <StagePicker defaultValue="reduce" showBlurb={false} force={{ bake: "hover" }} />
      </State>
      <State name="Focus" note="Keyboard focus on the selected tab." wide>
        <StagePicker defaultValue="judge" showBlurb={false} force={{ judge: "focus" }} />
      </State>
      <State name="Pressed" note="Generate held down." wide>
        <StagePicker defaultValue="concept" showBlurb={false} force={{ generate: "pressed" }} />
      </State>
      <State name="One stage disabled" note="Export not reachable yet; arrow keys still reach it." wide>
        <StagePicker defaultValue="bake" showBlurb={false} stages={STAGES.map((s) => (s.value === "export" ? { ...s, disabled: true } : s))} />
      </State>
      <State name="Disabled" note="Whole picker disabled (for example while a stage runs)." wide>
        <StagePicker defaultValue="generate" showBlurb={false} disabled />
      </State>
    </Page>
  );
}
