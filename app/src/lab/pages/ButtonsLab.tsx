import { useState } from "react";
import { Button } from "../../kit/button/Button";
import { ChoicePills } from "../../kit/choice/ChoicePills";
import { Page, State } from "../State";

const SIZES = [
  { value: "128", label: "128 px" },
  { value: "256", label: "256 px" },
];

export function ButtonsLab() {
  const [size, setSize] = useState("256");
  return (
    <Page
      title="Buttons and choices"
      intro="UI SDK Button in three looks (primary accent, raised, quiet), and a pick-one pill row on UI SDK RadioGroup (the Bake inspector's texture size). Hand-rolled from design-ui.md: bencho has no plain button or radio row."
    >
      <State name="Primary, rest" note="Run and Next: accent fill, on-accent text, 600.">
        <Button variant="primary">Run Export</Button>
      </State>
      <State name="Primary, hover / focus / pressed">
        <div style={{ display: "flex", gap: 10 }}>
          <Button variant="primary" force="hover">Hover</Button>
          <Button variant="primary" force="focus">Focus</Button>
          <Button variant="primary" force="pressed">Pressed</Button>
        </div>
      </State>
      <State name="Primary, disabled" note="A stage not in the flow yet.">
        <Button variant="primary" disabled>Run Concept</Button>
      </State>
      <State name="Raised" note="Header buttons and Back.">
        <div style={{ display: "flex", gap: 10 }}>
          <Button>Open asset</Button>
          <Button force="hover">Hover</Button>
          <Button force="focus">Focus</Button>
          <Button disabled>Disabled</Button>
        </div>
      </State>
      <State name="Quiet" note="Cancel beside a running log.">
        <div style={{ display: "flex", gap: 10 }}>
          <Button variant="quiet">Cancel</Button>
          <Button variant="quiet" force="hover">Hover</Button>
        </div>
      </State>
      <State name="Pending" note="Press: the button stays pending until the run is accepted (2 s here).">
        <Button variant="primary" onClick={() => new Promise((r) => setTimeout(r, 2000))}>
          Run Reduce
        </Button>
      </State>
      <State name="Texture size, live" note={`Checked: ${size} px. Arrow keys move the choice.`}>
        <ChoicePills label="Texture size" options={SIZES} value={size} onValueChange={setSize} />
      </State>
      <State name="Texture size, hover / focus">
        <ChoicePills label="Texture size" options={SIZES} value="256" force={{ "128": "hover focus" }} />
      </State>
      <State name="Texture size, read-only" note="The Workbench shows the asset's setting; change it in settings.json.">
        <ChoicePills label="Texture size" options={SIZES} value="256" readOnly />
      </State>
      <State name="Texture size, disabled">
        <ChoicePills label="Texture size" options={SIZES} value="128" disabled />
      </State>
    </Page>
  );
}
