import { useState } from "react";
import type { InsideView } from "../../kit/inside-view/inside";
import type { Look } from "../../kit/twin-view/stage";
import { ViewControls } from "../../kit/view-controls/ViewControls";
import { pinLabel } from "../../kit/words";
import { Page, State } from "../State";

const noop = () => undefined;

function Live({ inside }: { inside?: boolean }) {
  const [light, setLight] = useState(72);
  const [turn, setTurn] = useState(105);
  const [look, setLook] = useState<Look>("colour");
  const [wire, setWire] = useState(false);
  const [normals, setNormals] = useState(false);
  const [view, setView] = useState<InsideView>("skin");
  return (
    <div className="lab-wide">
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
        inside={inside ? { value: view, onChange: setView } : undefined}
      />
      <p className="lab-readout" data-testid={inside ? undefined : "vcl-readout"}>
        {pinLabel(light, turn)} · {look} · wire {wire ? "on" : "off"} · normals {normals ? "on" : "off"}
        {inside && ` · ${view}`}
      </p>
    </div>
  );
}

const fixed = { onLightChange: noop, onTurnChange: noop, onLookChange: noop, onWireChange: noop, onNormalsChange: noop };

export function ViewControlsLab() {
  return (
    <Page
      title="View controls"
      intro="Docked under the two views. Light sweeps the key light round the model, Turn turns both models; arrows ±1°, Shift+arrow or PageUp/PageDown ±15°, Home/End. Colour / Grey and the Shaded menu (Wire, Normals). The selected look is in ink: the yellow is kept for Accept."
    >
      <State name="Live" note="Every key works; the readout shows the pin label the decision bar would add." wide>
        <Live />
      </State>
      <State name="Focus and hover" note="Light slider focused, Turn hovered, Shaded focused." wide>
        <div className="lab-wide">
          <ViewControls {...fixed} light={0} turn={270} look="grey" wire normals={false} force={{ light: "focus", turn: "hover", shaded: "focus" }} />
        </div>
      </State>
      <State name="A model with inside parts" note="Skin, Half, Inside: only while a version on view has them." wide>
        <Live inside />
      </State>
      <State name="Half, focused" wide>
        <div className="lab-wide">
          <ViewControls {...fixed} light={72} turn={0} look="colour" wire={false} normals={false} inside={{ value: "half", onChange: noop }} force={{ inside: "focus" }} />
        </div>
      </State>
      <State name="Shaded menu open" note="Wire on, Normals off." wide>
        <div className="lab-wide lab-menu-room">
          <ViewControls {...fixed} light={200} turn={30} look="colour" wire normals={false} menuOpen />
        </div>
      </State>
      <State name="Disabled" note="No model loaded yet." wide>
        <div className="lab-wide">
          <ViewControls {...fixed} light={72} turn={0} look="colour" wire={false} normals={false} disabled />
        </div>
      </State>
    </Page>
  );
}
