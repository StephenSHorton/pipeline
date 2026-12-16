import { SAMPLE_STEPS } from "../../api/samples";
import { StepLine } from "../../kit/step-line/StepLine";
import { Page, State } from "../State";

const noop = () => undefined;

export function StepLineLab() {
  return (
    <Page
      title="Step line"
      intro="One plain line of the steps that really run, ticked as they finish, with Stop at its end, and one bar for the whole make that only moves forward. Not boxes, not clickable. The steps and how far they are belong to a sample make."
    >
      <State name="A first make: three done, simplifying now" note="It drew and built in 3D, so it says it can take over an hour." wide>
        <StepLine n={1} steps={SAMPLE_STEPS} done={3} value={0.94} long state="running" onStop={noop} />
      </State>
      <State name="Just started" wide>
        <StepLine n={1} steps={SAMPLE_STEPS} done={0} value={0} long state="running" onStop={noop} />
      </State>
      <State name="A note being read first; the drawing is reused" note="Nothing long runs: it only says it can be left." wide>
        <StepLine n={5} steps={["Reading your note", ...SAMPLE_STEPS.slice(2)]} done={0} value={0} state="running" onStop={noop} />
      </State>
      <State name="Stopping" wide>
        <StepLine n={5} steps={SAMPLE_STEPS} done={1} value={0.35} long state="stopping" onStop={noop} waiting />
      </State>
    </Page>
  );
}
