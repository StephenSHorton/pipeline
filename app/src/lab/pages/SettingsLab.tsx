import { useMemo, useState } from "react";
import { SAMPLE_HARDWARE, SAMPLE_PICTURE_NEEDS } from "../../api/samples";
import type { HardwareReport } from "../../api/contract";
import { SettingsScreen } from "../../screens/SettingsScreen";
import "../../screens/screens.css";
import { fakeModelsApi } from "../fakeModels";
import { Page, State } from "../State";

function Live({ fail, hardware }: { fail?: string[]; hardware?: HardwareReport }) {
  const fake = useMemo(() => fakeModelsApi({ fail, hardware }), [fail, hardware]);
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
      intro="The models as the app shows them, against a fake core that lives in this page only (nothing is written). Reached from a refused make's Open Settings: it opens on the first model a picture make waits on. Download: the fake download ticks, Cancel stops it, Resume goes on."
    >
      <State name="Live: a picture make waits on four models" wide>
        <Live />
      </State>
      <State name="Live: a 24 GB Mac on macOS 13 with 40 GB free" note="This Mac under the list; pick Qwen-Image-2512 to see the lines over its Download." wide>
        <Live hardware={SAMPLE_HARDWARE.MANY} />
      </State>
      <State name="Live: BiRefNet's check fails" note="Press the button on BiRefNet: the check ends in the failure line and Try again." wide>
        <Live fail={FAIL} />
      </State>
    </Page>
  );
}
