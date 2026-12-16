import { useState } from "react";
import type { Pin } from "../../api/contract";
import { SAMPLE_CHECK_ITEMS, SAMPLE_SHOW, SAMPLE_STEPS, SAMPLE_VERSIONS_RUNNING } from "../../api/samples";
import { DecisionBar } from "../../kit/decision-bar/DecisionBar";
import { StepLine } from "../../kit/step-line/StepLine";
import { TopBar } from "../../kit/top-bar/TopBar";
import { statusLine } from "../../kit/top-bar/top";
import { TwinView } from "../../kit/twin-view/TwinView";
import type { Look } from "../../kit/twin-view/stage";
import { ViewControls } from "../../kit/view-controls/ViewControls";
import { makePin } from "../../kit/words";
import { SampleColumn } from "../SampleColumn";
import { Page, State } from "../State";
import { SAMPLE_GLB } from "../sampleMeshes";

// All the Light Table parts together, as a check of how they sit side by side (one yellow button, nothing floating
// over the views). Not the app screen: versions, steps and times are samples; the models are built in
// code (sampleMeshes.ts), standing in for Version 2 and Version 4.
const noop = () => undefined;

export function LightTableLab() {
  const [before, setBefore] = useState(2);
  const [light, setLight] = useState(72);
  const [turn, setTurn] = useState(0);
  const [look, setLook] = useState<Look>("colour");
  const [wire, setWire] = useState(false);
  const [normals, setNormals] = useState(false);
  const [note, setNote] = useState("");
  const [pins, setPins] = useState<Pin[]>([]);
  const [typing, setTyping] = useState(false);
  return (
    <Page title="Light table (parts together)" intro="Every new part in place at once, with sample data, to check the frame reads right: one yellow button, controls docked, nothing over the model. The app screen itself is built separately.">
      <State name="Version 4 against Version 2, Version 5 running" note={`typing: ${typing ? "yes" : "no"}`} wide>
        <div className="lab-lt">
          <TopBar
            make={{ words: "", onWordsChange: noop, file: null, onRemoveFile: noop, onPick: noop, size: 512, onSizeChange: noop, onMake: noop }}
            setName="farm"
            assetName="hen"
            status={{ line: statusLine("hen", 5, "Bake maps", 134), onOpen: noop }}
            show={typing ? SAMPLE_SHOW : null}
            needs={[{ id: "1", text: "hen Version 4 is finished", sub: "judge it" }]}
            onNeed={noop}
            onSettings={noop}
          />
          <div className="lab-lt-body">
            <SampleColumn versions={SAMPLE_VERSIONS_RUNNING} before={before} now={4} onBeforeChange={setBefore} checks={SAMPLE_VERSIONS_RUNNING[3]!.checks} checkItems={[SAMPLE_CHECK_ITEMS[1]!]} />
            <div className="lab-lt-main">
              <StepLine n={5} steps={SAMPLE_STEPS} done={2} state="running" onStop={noop} />
              <TwinView
                before={{ role: "before", label: `Version ${before}`, glb: SAMPLE_GLB.lampCut }}
                now={{ role: "now", label: "Version 4", glb: SAMPLE_GLB.lamp }}
                light={light}
                turn={turn}
                shade={{ look, wire, normals }}
              />
              <ViewControls light={light} turn={turn} onLightChange={setLight} onTurnChange={setTurn} look={look} onLookChange={setLook} wire={wire} normals={normals} onWireChange={setWire} onNormalsChange={setNormals} />
            </div>
          </div>
          <DecisionBar
            size={512}
            picked={null}
            onPick={noop}
            now={4}
            nowState="done"
            nowAccepted={false}
            next={6}
            note={note}
            onNoteChange={setNote}
            pins={pins}
            onPinsChange={setPins}
            pinNow={() => makePin(light, turn)}
            onMake={noop}
            onAccept={noop}
            onUndoAccept={noop}
            makeRunning
            engineFilesAt={SAMPLE_VERSIONS_RUNNING[3]!.engine_files_at}
            onShowInFinder={noop}
            engineNotes={["Roblox: set ResampleMode to Pixelated after import"]}
            onTypingChange={setTyping}
          />
        </div>
      </State>
    </Page>
  );
}
