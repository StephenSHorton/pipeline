import { useState } from "react";
import { SAMPLE_LINE } from "../../api/samples";
import { MakeLine } from "../../kit/make-line/MakeLine";
import { Page, State } from "../State";

const noop = () => undefined;
const HELD = SAMPLE_LINE.map((w, i) => ({ ...w, held: true, problem: i === 1 ? "Download the models in Settings first: TRELLIS.2" : null }));

function Live() {
  const [l, setL] = useState(SAMPLE_LINE);
  const [last, setLast] = useState("—");
  return (
    <div className="lab-wide">
      <MakeLine waiting={l} onRemove={(id) => setL(l.filter((w) => w.id !== id))} onStart={noop} onGo={(w) => setLast(`open ${w.name}`)} />
      <p className="lab-readout">
        waiting: {l.length} · last: {last}
      </p>
    </div>
  );
}

export function MakeLineLab() {
  return (
    <Page title="Makes in line" intro="Makes run one at a time; the others wait here, in the order they will start, each with Remove. With nothing waiting there is no button. Every make here is a sample.">
      <State name="Live" note="Open it and take one out.">
        <Live />
      </State>
      <State name="Open" wide>
        <div className="lab-wide lab-line-room">
          <MakeLine waiting={SAMPLE_LINE} open onRemove={noop} onStart={noop} onGo={noop} />
        </div>
      </State>
      <State name="After the app was closed" note="Nothing starts by itself. One could not start, and says why." wide>
        <div className="lab-wide lab-line-room">
          <MakeLine waiting={HELD} open onRemove={noop} onStart={noop} onGo={noop} />
        </div>
      </State>
    </Page>
  );
}
