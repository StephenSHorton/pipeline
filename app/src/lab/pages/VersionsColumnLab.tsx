import { useState } from "react";
import { SAMPLE_AGENT_VERSION, SAMPLE_CHECK_ITEMS, SAMPLE_VERSIONS, SAMPLE_VERSIONS_RUNNING, SAMPLE_WENT_BACK, sampleSheet } from "../../api/samples";
import { VersionsColumn } from "../../kit/versions-column/VersionsColumn";
import { Page, State } from "../State";

const noop = () => undefined;
const PICTURE = sampleSheet(288);

function Live() {
  const [before, setBefore] = useState(4);
  return (
    <div className="lab-column">
      <VersionsColumn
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
      intro="A nav labelled Versions: checks for the shown version in one line, then one row per version, newest first, saying why it exists. Arrow keys move, Enter makes a row the before; the now carries a Now tag. All versions, times and notes here are samples."
    >
      <State name="Live: Version 5 waiting for an agent" note="The reference picture is a synthetic drawing. Checks warn, so the line opens a list. Try the arrow keys and Enter.">
        <Live />
      </State>
      <State name="Running, checks failed (open)" note="Version 5 running after its agent wrote the change; the shown version's checks failed and are open.">
        <div className="lab-column">
          <VersionsColumn versions={SAMPLE_VERSIONS_RUNNING} before={2} now={5} onBeforeChange={noop} checks={SAMPLE_VERSIONS[0]!.checks} checkItems={SAMPLE_CHECK_ITEMS} checksOpen />
        </div>
      </State>
      <State name="An agent's note" note="Version 6 was asked for by Pipeline Lead, Version 2 by you: the line under the change says who." >
        <div className="lab-column">
          <VersionsColumn versions={[SAMPLE_VERSIONS[1]!, SAMPLE_AGENT_VERSION]} before={2} now={6} onBeforeChange={noop} checks={SAMPLE_AGENT_VERSION.checks} />
        </div>
      </State>
      <State name="Went back to an earlier version" note="Version 6 is a copy of Version 2, marked; Versions 3 to 5 are still there.">
        <div className="lab-column">
          <VersionsColumn versions={[...SAMPLE_VERSIONS, SAMPLE_WENT_BACK]} before={5} now={6} onBeforeChange={noop} checks={SAMPLE_WENT_BACK.checks} />
        </div>
      </State>
      <State name="All checks ok, focus and hover" note="46 ok · 0 failed: a plain line, nothing to open. Version 2 focused, Version 1 hovered.">
        <div className="lab-column">
          <VersionsColumn versions={SAMPLE_VERSIONS.slice(0, 2)} before={1} now={2} onBeforeChange={noop} checks={SAMPLE_VERSIONS[1]!.checks} force={{ 2: "focus", 1: "hover" }} />
        </div>
      </State>
    </Page>
  );
}
