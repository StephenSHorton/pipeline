import { useState } from "react";
import { SAMPLE_DUE, SAMPLE_LICENCE_TEXT } from "../../api/samples";
import type { LicencesDue } from "../../api/contract";
import { Agreements, AgreementsProblem } from "../../kit/agreements/Agreements";
import { acceptRefusal } from "../../kit/models/models";
import { Page, State } from "../State";

const read = async (id: string) => {
  const m = SAMPLE_DUE.models.find((x) => x.id === id)!;
  return { id, name: m.licence.name, url: m.licence.url, text: SAMPLE_LICENCE_TEXT, sha256: m.licence.sha256 };
};
const one: LicencesDue = { models: SAMPLE_DUE.models.slice(1, 2), again: true };
const no = async () => null;

function Live() {
  const [said, setSaid] = useState("nothing accepted");
  return (
    <>
      <div className="lab-agreements" data-live>
        <Agreements due={SAMPLE_DUE} readLicence={read} onAccept={async () => (setSaid(`accepted ${SAMPLE_DUE.models.length}`), null)} />
      </div>
      <p className="lab-readout">{said}</p>
    </>
  );
}

export function AgreementsLab() {
  return (
    <Page
      title="Agreements"
      intro="The first screen while any model licence is not accepted, and the only one until Accept all. In the app it fills the window. The texts here are placeholders, and nothing is recorded."
    >
      <State name="First start" wide>
        <Live />
      </State>
      <State name="One licence open" note="In place of the list; Back or Escape returns to its link." wide>
        <div className="lab-agreements">
          <Agreements due={SAMPLE_DUE} readLicence={read} onAccept={no} reading="dinov3" />
        </div>
      </State>
      <State name="One licence changed later" note="Only what is new is listed." wide>
        <div className="lab-agreements">
          <Agreements due={one} readLicence={read} onAccept={no} />
        </div>
      </State>
      <State name="The list changed while it was open" wide>
        <div className="lab-agreements">
          <Agreements due={one} readLicence={read} onAccept={no} error={acceptRefusal(SAMPLE_DUE, one, "")} />
        </div>
      </State>
      <State name="The answer could not be saved" note="Plain words first; the tool's own under Details." wide>
        <div className="lab-agreements">
          <Agreements due={one} readLicence={read} onAccept={no} error={acceptRefusal(one, one, "licences-accepted.json: Permission denied (os error 13)")} />
        </div>
      </State>
      <State name="The registry cannot be read" wide>
        <div className="lab-agreements">
          <AgreementsProblem why="stages/models.json: expected value at line 1 column 1" onRetry={no} />
        </div>
      </State>
    </Page>
  );
}
