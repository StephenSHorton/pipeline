import { useState } from "react";
import { SAMPLE_EDITED, SAMPLE_EDITING, SAMPLE_VERSIONS, SAMPLE_VERSIONS_RUNNING, SAMPLE_WENT_BACK, sampleSheet } from "../../api/samples";
import { putOn } from "../../screens/logic";
import { SampleColumn } from "../SampleColumn";
import { Page, State } from "../State";

const WENT_BACK = [...SAMPLE_VERSIONS, SAMPLE_WENT_BACK, { ...SAMPLE_WENT_BACK, n: 10, went_back_to: 6, accepted: true }];
const FIRST_TWO = SAMPLE_VERSIONS.slice(0, 2);
const ONE = SAMPLE_VERSIONS.slice(0, 1);
const noop = () => undefined;
const PICTURE = sampleSheet(288);

function Live() {
  const [pair, setPair] = useState<{ before: number | null; now: number | null }>({ before: 4, now: 5 });
  return (
    <div className="lab-column">
      <SampleColumn
        versions={SAMPLE_VERSIONS}
        before={pair.before}
        now={pair.now}
        onPut={(side, n) => setPair(putOn(side, n, pair))}
        reference={{ src: PICTURE, alt: "Reference picture" }}
      />
      <p className="lab-readout" data-testid="vcol-pair">
        before: Version {pair.before} · now: Version {pair.now}
      </p>
    </div>
  );
}

function EditingSample() {
  const [stopping, setStopping] = useState(false);
  return <SampleColumn versions={SAMPLE_VERSIONS} before={4} now={5} onPut={noop} editing={[{ session: SAMPLE_EDITING, picture: PICTURE, stopping, onStop: () => setStopping(true) }]} />;
}

export function VersionsColumnLab() {
  return (
    <Page
      title="Versions column"
      intro="A nav labelled Versions: one row per version, newest first, with a picture of its model, its day and time, short marks, and the Before / Now switch. All the pictures share one camera and light. Up and Down move; Left (or Enter, or a click on the row) makes a row the Before, Right the Now. Putting one where it already is on the other side swaps the two. All versions and times here are samples; the models are built in code."
    >
      <State name="Live: nobody here can read Version 5's note" note="The reference picture is a synthetic drawing. Try the switches and the arrow keys.">
        <Live />
      </State>
      <State name="Running" note="Version 5 is being made: the loader stands where its picture will.">
        <div className="lab-column">
          <SampleColumn versions={SAMPLE_VERSIONS_RUNNING} before={2} now={5} onPut={noop} />
        </div>
      </State>
      <State name="An AI is editing it (D36)" note="One row on top: who edits from which version, its last change and its newest look (here the sample drawing stands in). Stop closes the session without saving. Pressed: Stopping.">
        <div className="lab-column">
          <EditingSample />
        </div>
      </State>
      <State name="An AI is editing it, before its first look" note="No picture yet: the loader stands there; no change yet: Looking at it.">
        <div className="lab-column">
          <SampleColumn versions={SAMPLE_VERSIONS} before={4} now={5} onPut={noop} editing={[{ session: { ...SAMPLE_EDITING, last: null }, picture: null, onStop: noop }]} />
        </div>
      </State>
      <State name="Saved by an AI" note="Version 6, edited from Version 5 by Claude Code; its why is on the what-changed line.">
        <div className="lab-column">
          <SampleColumn versions={[...SAMPLE_VERSIONS, SAMPLE_EDITED]} before={5} now={6} onPut={noop} />
        </div>
      </State>
      <State name="Went back to an earlier version" note="Version 6 is a copy of Version 2, marked; Versions 3 to 5 are still there. Version 10 carries every mark a row can hold.">
        <div className="lab-column">
          <SampleColumn versions={WENT_BACK} before={5} now={10} onPut={noop} />
        </div>
      </State>
      <State name="Focus and hover" note="Version 2 focused, Version 1 hovered.">
        <div className="lab-column">
          <SampleColumn versions={FIRST_TWO} before={1} now={2} onPut={noop} force={{ 2: "focus", 1: "hover" }} />
        </div>
      </State>
      <State name="One version" note="Nothing to put on the other side: no switch.">
        <div className="lab-column">
          <SampleColumn versions={ONE} before={null} now={1} onPut={noop} />
        </div>
      </State>
    </Page>
  );
}
