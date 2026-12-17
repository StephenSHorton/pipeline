import { useState } from "react";
import { SAMPLE_HARDWARE } from "../../api/samples";
import type { HardwareReport } from "../../api/contract";
import { HardwareLine } from "../../kit/this-mac/HardwareLine";
import { bannerShown, modelFit } from "../../kit/this-mac/mac";
import { MacFacts, ModelFitLines } from "../../kit/this-mac/MacFacts";
import { Page, State } from "../State";

const noop = () => undefined;
const H = SAMPLE_HARDWARE as Record<keyof typeof SAMPLE_HARDWARE, HardwareReport>;

/** The banner as the app places it: nothing when the Mac is fine or the banner was closed for these facts. */
function Banner({ r, settings }: { r: HardwareReport; settings?: boolean }) {
  const [shown, setShown] = useState(r);
  if (!bannerShown(shown)) return <p className="lab-note">No banner.</p>;
  return <HardwareLine report={shown} onMore={settings ? null : noop} onClose={() => setShown({ ...shown, dismissed: true })} />;
}

export function ThisMacLab() {
  return (
    <Page
      title="This Mac"
      intro="The hardware banner under the top bar, the This Mac facts in Settings and the lines over a model's Download (D32). It only warns and never blocks. The sentences are what the core said for the dev bridge's made-up Macs; only the folders are samples. Close a banner to see it go."
    >
      <State name="16 GB M1" note="The drawing weights alone are bigger than all of memory." wide>
        <Banner r={H.M1_16} />
      </State>
      <State name="36 GB M3 Pro" wide>
        <Banner r={H.M3_PRO_36} />
      </State>
      <State name="Intel" note="Known not to work at all: the red mark. It comes before the memory line." wide>
        <Banner r={H.INTEL} />
      </State>
      <State name="macOS 13" wide>
        <Banner r={H.OLD_MACOS} />
      </State>
      <State name="40 GB free, nothing installed" wide>
        <Banner r={H.LOW_DISK} />
      </State>
      <State name="Several at once" note="The worst one, and how many more Settings shows." wide>
        <Banner r={H.MANY} />
      </State>
      <State name="On Settings" note="No link: the facts stand on the same screen." wide>
        <Banner r={H.M1_16} settings />
      </State>
      <State name="64 GB and 128 GB" note="Nothing to warn about: no banner." wide>
        <Banner r={H.MAC_64} />
        <Banner r={H.MAC_128} />
      </State>
      <State name="Closed for these facts" note="It comes back only when one of them changes." wide>
        <Banner r={{ ...H.M1_16, dismissed: true }} />
      </State>
      <State name="Settings: 128 GB" note="The Mac everything was measured on.">
        <div className="lab-mac">
          <MacFacts report={H.MAC_128} />
        </div>
      </State>
      <State name="Settings: 64 GB">
        <div className="lab-mac">
          <MacFacts report={H.MAC_64} />
        </div>
      </State>
      <State name="Settings: 16 GB M1">
        <div className="lab-mac">
          <MacFacts report={H.M1_16} />
        </div>
      </State>
      <State name="Settings: Intel">
        <div className="lab-mac">
          <MacFacts report={H.INTEL} />
        </div>
      </State>
      <State name="Settings: several at once" note="Red: will not work at all (macOS 13). The warn colour: may be slow or not fit. The banner's count is these marked rows.">
        <div className="lab-mac">
          <MacFacts report={H.MANY} />
        </div>
      </State>
      <State name="Over Download: a drawer on a 24 GB Mac with 40 GB free and macOS 13" note="Red for what will not run, the warn colour for what may be slow or not fit." wide>
        <ModelFitLines lines={modelFit(H.MANY, "qwen-image-2512")} />
      </State>
      <State name="Over Download: Intel" wide>
        <ModelFitLines lines={modelFit(H.INTEL, "qwen-image-edit-2511")} />
        <ModelFitLines lines={modelFit(H.INTEL, "trellis2")} />
      </State>
    </Page>
  );
}
