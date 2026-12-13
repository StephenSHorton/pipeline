import { useMemo, useState } from "react";
import { SAMPLE_PICTURE_NEEDS } from "../../api/samples";
import { SettingsScreen } from "../../screens/SettingsScreen";
import "../../screens/screens.css";
import { fakeModelsApi } from "../fakeModels";
import { Page, State } from "../State";

function Live({ fail }: { fail?: string[] }) {
  const fake = useMemo(() => fakeModelsApi({ fail }), [fail]);
  const [model, setModel] = useState<string | null>(null);
  return (
    <div className="lab-settings">
      <SettingsScreen api={fake.api} listen={fake.listen} need={SAMPLE_PICTURE_NEEDS} model={model} onSelect={setModel} />
    </div>
  );
}

const FAIL = ["birefnet"];

export function SettingsLab() {
  return (
    <Page
      title="Settings, Models"
      intro="The licence step as the app shows it, against a fake core that lives in this page only (nothing is written, no accept is recorded). Reached from the Make field's Review: it opens on the first model a picture make waits on. Agree and download: the fake download ticks, Cancel stops it, Resume goes on."
    >
      <State name="Live: a picture make waits on four models" wide>
        <Live />
      </State>
      <State name="Live: BiRefNet's check fails" note="Agree on BiRefNet: the check ends in the failure line and Try again." wide>
        <Live fail={FAIL} />
      </State>
    </Page>
  );
}
