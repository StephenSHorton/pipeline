import { useState } from "react";
import { Button } from "../../kit/button/Button";
import { SAMPLE_TROUBLE } from "../../api/samples";
import { MakingTile } from "../../kit/sheet-tile/SheetTile";
import { Trouble } from "../../kit/trouble/Trouble";
import { TwinView } from "../../kit/twin-view/TwinView";
import type { Look } from "../../kit/twin-view/stage";
import { ViewControls } from "../../kit/view-controls/ViewControls";
import { Page, State } from "../State";
import { SAMPLE_GLB } from "../sampleMeshes";

// A street lamp built in code (sampleMeshes.ts): its bare cut (grey clay) as the "before", the textured one as the
// "now", an older build as another "before". The version numbers are samples; nothing is read from an asset.
const before = SAMPLE_GLB.lampCut;
const now = SAMPLE_GLB.lamp;
const other = SAMPLE_GLB.lampOld;

function Live() {
  const [swapped, setSwapped] = useState(false);
  const [light, setLight] = useState(72);
  const [turn, setTurn] = useState(0);
  const [look, setLook] = useState<Look>("colour");
  const [wire, setWire] = useState(false);
  const [normals, setNormals] = useState(false);
  const [ms, setMs] = useState<number | null>(null);
  return (
    <div className="lab-twin">
      <div className="lab-twin-views">
        <TwinView
          before={{ role: "before", label: swapped ? "Version 3" : "Version 4", glb: swapped ? other : before }}
          now={{ role: "now", label: "Version 5", glb: now }}
          light={light}
          turn={turn}
          shade={{ look, wire, normals }}
          onFrame={setMs}
        />
      </div>
      <ViewControls
        light={light}
        turn={turn}
        onLightChange={setLight}
        onTurnChange={setTurn}
        look={look}
        onLookChange={setLook}
        wire={wire}
        normals={normals}
        onWireChange={setWire}
        onNormalsChange={setNormals}
      />
      <p className="lab-readout" data-frame-ms={ms ?? undefined}>
        last frame (both tiles, one renderer): {ms == null ? "—" : `${ms.toFixed(1)} ms`} · drawn only on change ·{" "}
        <Button variant="quiet" className="lab-swap" onClick={() => setSwapped((x) => !x)}>
          {swapped ? "Back to Version 4 as before" : "Pick Version 3 as before"}
        </Button>
      </p>
    </div>
  );
}

export function TwinViewLab() {
  return (
    <Page
      title="Twin view"
      intro='Two versions under one camera, one key light and one turn. Drag in either tile to orbit both, Shift-drag to pan, wheel to zoom. The models are a street lamp built in code: its bare cut as "Version 4" (no materials, so grey clay), an older build as "Version 3" and the textured one as "Version 5". Version numbers are samples. Picking another before keeps the camera where it was.'
    >
      <State name="Live, with the view controls docked under it" note="Light 72°, turn 0°, Colour. Triangles and texture size come from the models; what differs is in bold." wide>
        <Live />
      </State>
      <State name="Grey, wire" note="Both tiles in grey clay with the wireframe on." wide>
        <div className="lab-twin-views lab-twin-short">
          <TwinView
            before={{ role: "before", label: "Version 4", glb: before }}
            now={{ role: "now", label: "Version 5", glb: now }}
            light={200}
            turn={105}
            shade={{ look: "grey", wire: true, normals: false }}
          />
        </div>
      </State>
      <State name="Half open" note="The right model has inside parts; the left one has none and keeps its skin. With the wireframe." wide>
        <div className="lab-twin-views lab-twin-short">
          <TwinView
            before={{ role: "before", label: "Version 4", glb: SAMPLE_GLB.walkerOld }}
            now={{ role: "now", label: "Version 5", glb: SAMPLE_GLB.walker, inside: { glb: SAMPLE_GLB.walkerInside, front: null } }}
            light={72}
            turn={0}
            shade={{ look: "colour", wire: true, normals: false }}
            view="half"
          />
        </div>
      </State>
      <State name="With an action in the heading" note="The left heading holds Go back; both views stay the same size. On the second pair a make runs, so it is off." wide>
        {[false, true].map((off) => (
          <div key={String(off)} className="lab-twin-views lab-twin-short">
            <TwinView
              before={{ role: "before", label: "Version 4", glb: before, action: <Button disabled={off} focusableWhenDisabled title={off ? "Version 6 is being made: go back once it is finished" : undefined}>Go back to Version 4</Button> }}
              now={{ role: "now", label: "Version 5", glb: now }}
              light={72}
              turn={0}
              shade={{ look: "colour", wire: false, normals: false }}
            />
          </div>
        ))}
      </State>
      <State name="Now is being made" note="The before tile stays; the now tile says what is running until its first output exists." wide>
        <div className="lab-twin-views lab-twin-short">
          <TwinView
            before={{ role: "before", label: "Version 4", glb: now }}
            now={{ role: "now", label: "Version 5", glb: null, content: <MakingTile doing="Simplifying it to few triangles" paused /> }}
            light={72}
            turn={0}
            shade={{ look: "colour", wire: false, normals: true }}
          />
        </div>
      </State>
      <State name="Failed with a model, and failed without one" note="The word is in the heading; the sentence is never over a model." wide>
        <div className="lab-twin-views lab-twin-short">
          <TwinView
            before={{ role: "before", label: "Version 4", state: "failed", bad: true, glb: before, under: <Trouble trouble={SAMPLE_TROUBLE.none} onAgain={() => undefined} under /> }}
            now={{ role: "now", label: "Version 5", state: "failed", bad: true, glb: null, content: <Trouble trouble={SAMPLE_TROUBLE.flat} onAgain={() => undefined} /> }}
            light={72}
            turn={0}
            shade={{ look: "colour", wire: false, normals: false }}
          />
        </div>
      </State>
    </Page>
  );
}
