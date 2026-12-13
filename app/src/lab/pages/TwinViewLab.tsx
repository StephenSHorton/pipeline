import { useState } from "react";
import { Button } from "../../kit/button/Button";
import { TwinView } from "../../kit/twin-view/TwinView";
import type { Look } from "../../kit/twin-view/stage";
import { ViewControls } from "../../kit/view-controls/ViewControls";
import { Page, State } from "../State";
import { useSampleModels } from "../useSampleModels";

// Sample stand-ins: the open asset's reduce cut (no materials: grey clay) as the "before", its finished model as
// the "now". The version numbers are samples.
const BEFORE = "out/cut.glb";
const NOW = "out/hen.glb";
const OTHER = "out/hen_flat.glb";

function Live({ before, other, now }: { before: ArrayBuffer | null; other: ArrayBuffer | null; now: ArrayBuffer | null }) {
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
  const m = useSampleModels([BEFORE, NOW, OTHER]);
  const before = m.files[BEFORE] ?? null;
  const now = m.files[NOW] ?? null;
  return (
    <Page
      title="Twin view"
      intro={`Two versions under one camera, one key light and one turn. Drag in either tile to orbit both, Shift-drag to pan, wheel to zoom. Sample stand-ins from the open asset${m.asset ? ` (${m.asset})` : ""}: ${BEFORE} as "Version 4" (no materials, so grey clay), ${OTHER} as "Version 3" and ${NOW} as "Version 5". Version numbers are samples. Picking another before keeps the camera where it was.`}
    >
      {m.error && (
        <State name="No asset" note={m.error} wide>
          <span />
        </State>
      )}
      <State name="Live, with the view controls docked under it" note="Light 72°, turn 0°, Colour." wide>
        <Live before={before} other={m.files[OTHER] ?? null} now={now} />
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
      <State name="Now is being made" note="The before tile stays; the now tile says what is running until its first output exists." wide>
        <div className="lab-twin-views lab-twin-short">
          <TwinView
            before={{ role: "before", label: "Version 4", glb: now }}
            now={{ role: "now", label: "Version 5", glb: null, empty: "Making · cut to budget" }}
            light={72}
            turn={0}
            shade={{ look: "colour", wire: false, normals: true }}
          />
        </div>
      </State>
    </Page>
  );
}
