import { SAMPLE_STEPS } from "../../api/samples";
import { StepLine } from "../../kit/step-line/StepLine";
import { Page, State } from "../State";

const noop = () => undefined;

export function StepLineLab() {
  return (
    <Page
      title="Step line"
      intro="One plain mono line of the steps that really run, ticked as they finish, with Stop at its end. Not boxes, not clickable. The step names are a sample make."
    >
      <State name="Running: two done, bake maps now" wide>
        <StepLine n={5} steps={SAMPLE_STEPS} done={2} state="running" onStop={noop} />
      </State>
      <State name="Just started" wide>
        <StepLine n={5} steps={SAMPLE_STEPS} done={0} state="running" onStop={noop} />
      </State>
      <State name="Stopping" wide>
        <StepLine n={5} steps={SAMPLE_STEPS} done={2} state="stopping" onStop={noop} />
      </State>
      <State name="Failed at bake maps" wide>
        <StepLine n={5} steps={SAMPLE_STEPS} done={2} state="failed" />
      </State>
      <State name="Stopped" wide>
        <StepLine n={5} steps={SAMPLE_STEPS} done={1} state="stopped" />
      </State>
      <State name="Done" wide>
        <StepLine n={5} steps={SAMPLE_STEPS} done={4} state="done" />
      </State>
    </Page>
  );
}
