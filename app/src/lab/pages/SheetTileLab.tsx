import { useState } from "react";
import { sampleSheet } from "../../api/samples";
import { SheetTile } from "../../kit/sheet-tile/SheetTile";
import { TwinView } from "../../kit/twin-view/TwinView";
import { Page, State } from "../State";

const SHEET = sampleSheet();
const noop = () => undefined;

function Tile(props: Parameters<typeof SheetTile>[0]) {
  return (
    <div className="lab-sheet-tile">
      <SheetTile {...props} />
    </div>
  );
}

function InTwin() {
  const [redrawing, setRedrawing] = useState(false);
  return (
    <div className="lab-twin-short">
      <TwinView
        before={{ role: "before", label: "Version 1", glb: null, empty: "Only one version so far" }}
        now={{
          role: "now",
          label: "Version 2",
          glb: null,
          content: <SheetTile value={64} doing="Drawing four views" sheet={SHEET} noteReady onRedraw={() => setRedrawing(true)} redrawing={redrawing} paused />,
        }}
        light={72}
        turn={0}
        shade={{ look: "colour", wire: false, normals: false }}
      />
    </div>
  );
}

export function SheetTileLab() {
  return (
    <Page
      title="Generating, with the drawing"
      intro="The now tile while a make draws its four views or builds the source mesh (D17: it does not wait for anyone). The pixel loader first; once the sheet exists, the sheet with the loader under it and Redraw with this note. The sheet is plain synthetic shapes."
    >
      <State name="Drawing, no sheet yet">
        <Tile value={12} doing="Drawing four views" onRedraw={noop} paused />
      </State>
      <State name="Drawing, sheet written, note typed">
        <Tile value={88} doing="Drawing four views" sheet={SHEET} onRedraw={noop} noteReady paused />
      </State>
      <State name="Building the source mesh, no note yet" note="Redraw waits for words in the decision bar's note.">
        <Tile value={42} doing="Building the source mesh" sheet={SHEET} onRedraw={noop} paused />
      </State>
      <State name="Stopping to redraw">
        <Tile value={42} doing="Building the source mesh" sheet={SHEET} onRedraw={noop} noteReady redrawing paused />
      </State>
      <State name="Checking the source: the sheet stays, no redraw">
        <Tile value={null} doing="Check the source" sheet={SHEET} paused />
      </State>
      <State name="In the twin view's now tile" wide>
        <InTwin />
      </State>
    </Page>
  );
}
