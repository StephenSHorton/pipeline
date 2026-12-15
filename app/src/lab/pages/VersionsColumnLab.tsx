import { useState } from "react";
import { SAMPLE_CHECK_ITEMS, SAMPLE_VERSIONS, SAMPLE_VERSIONS_RUNNING, SAMPLE_WENT_BACK, sampleSheet } from "../../api/samples";
import { SampleColumn } from "../SampleColumn";
import { Page, State } from "../State";

const WENT_BACK = [...SAMPLE_VERSIONS, SAMPLE_WENT_BACK, { ...SAMPLE_WENT_BACK, n: 10, went_back_to: 6, accepted: true }];
const FIRST_TWO = SAMPLE_VERSIONS.slice(0, 2);
const noop = () => undefined;
const PICTURE = sampleSheet(288);

function Live() {
  const [before, setBefore] = useState(4);
  return (
    <div className="lab-column">
      <SampleColumn
        versions={SAMPLE_VERSIONS}
        before={before}
        now={5}
        onBeforeChange={setBefore}
        reference={{ src: PICTURE, alt: "Reference picture" }}
        checks={SAMPLE_VERSIONS[3]!.checks}
        checkItems={[SAMPLE_CHECK_ITEMS[1]!]}
      />
      <p className="lab-readout" data-testid="vcol-before">
        before: Version {before}
      </p>
    </div>
  );
}

export function VersionsColumnLab() {
  return (
    <Page
      title="Versions column"
      intro="A nav labelled Versions: checks for the shown version in one line, then one row per version, newest first, with a picture of its model, its time and short marks. All the pictures share one camera and light. Arrow keys move, Enter makes a row the before; the now carries a Now tag. All versions and times here are samples; the models are built in code."
    >
      <State name="Live: Version 5 waiting for an agent" note="The reference picture is a synthetic drawing. Checks warn, so the line opens a list. Try the arrow keys and Enter.">
        <Live />
      </State>
      <State name="Running, checks failed (open)" note="Version 5 is being made: the loader stands where its picture will; the shown version's checks failed and are open.">
        <div className="lab-column">
          <SampleColumn versions={SAMPLE_VERSIONS_RUNNING} before={2} now={5} onBeforeChange={noop} checks={SAMPLE_VERSIONS[0]!.checks} checkItems={SAMPLE_CHECK_ITEMS} checksOpen />
        </div>
      </State>
      <State name="Went back to an earlier version" note="Version 6 is a copy of Version 2, marked; Versions 3 to 5 are still there. Version 10 carries every mark a row can hold.">
        <div className="lab-column">
          <SampleColumn versions={WENT_BACK} before={5} now={10} onBeforeChange={noop} checks={SAMPLE_WENT_BACK.checks} />
        </div>
      </State>
      <State name="All checks ok, focus and hover" note="46 ok · 0 failed: a plain line, nothing to open. Version 2 focused, Version 1 hovered.">
        <div className="lab-column">
          <SampleColumn versions={FIRST_TWO} before={1} now={2} onBeforeChange={noop} checks={SAMPLE_VERSIONS[1]!.checks} force={{ 2: "focus", 1: "hover" }} />
        </div>
      </State>
    </Page>
  );
}
