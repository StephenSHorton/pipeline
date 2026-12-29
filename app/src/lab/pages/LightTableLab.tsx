import { useState } from "react";
import type { Pin } from "../../api/contract";
import { SAMPLE_CHECK_ITEMS, SAMPLE_SHOW, SAMPLE_STEPS, SAMPLE_VERSIONS_RUNNING } from "../../api/samples";
import { ChangeLine } from "../../kit/change-line/ChangeLine";
import { changeBetween } from "../../kit/change-line/change";
import { Checks } from "../../kit/checks/Checks";
import { DecisionBar } from "../../kit/decision-bar/DecisionBar";
import { ShowLine } from "../../kit/message-line/MessageLine";
import { StepLine } from "../../kit/step-line/StepLine";
import { TopBar } from "../../kit/top-bar/TopBar";
import { showLine, statusLine } from "../../kit/top-bar/top";
import { TwinView } from "../../kit/twin-view/TwinView";
import type { Look } from "../../kit/twin-view/stage";
import { ViewControls } from "../../kit/view-controls/ViewControls";
import { makePin } from "../../kit/words";
import { putOn } from "../../screens/logic";
import { SampleColumn } from "../SampleColumn";
import { Page, State } from "../State";
import { SAMPLE_GLB } from "../sampleMeshes";

// All the Light Table parts together, as a check of how they sit side by side (one yellow button, nothing floating
// over the views). Not the app screen: versions, steps and times are samples; the models are built in
// code (sampleMeshes.ts), standing in for Version 2 and Version 4.
const noop = () => undefined;

export function LightTableLab() {
  const [pair, setPair] = useState<{ before: number | null; now: number | null }>({ before: 2, now: 4 });
  const by = (n: number | null) => SAMPLE_VERSIONS_RUNNING.find((v) => v.n === n);
  const now = by(pair.now)!;
  const side = (n: number | null) => ({ label: `Version ${n}`, glb: n === 1 ? SAMPLE_GLB.lampOld : n === 2 ? SAMPLE_GLB.lampCut : n === 4 ? SAMPLE_GLB.lamp : null });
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
      <State name="Version 4 against Version 2, Version 5 running" note={`typing: ${typing ? "yes" : "no"}. Press Before or Now on a row to put it on that side.`} wide>
        <div className="lab-lt">
          <div className="app-top">
          <TopBar
            make={{ words: "", onWordsChange: noop, file: null, onRemoveFile: noop, onPick: noop, size: 512, onSizeChange: noop, four: false, onFourChange: noop, onMake: noop }}
            set={{ name: "farm", path: "/sets/app/farm", sets: [], onGo: noop, onNew: noop, onFolder: noop }}
            assetName="Hen"
            status={{ name: "Hen", line: statusLine("hen", 5, "Painting", 134), onOpen: noop }}
            needs={[{ id: "1", text: "Hen Version 4 is finished", sub: "ready to judge" }]}
            onNeed={noop}
            onSettings={noop}
          />
          {typing && <ShowLine text={showLine(SAMPLE_SHOW)} onShowMe={noop} onDismiss={noop} />}
          </div>
          <div className="lab-lt-body">
            <SampleColumn versions={SAMPLE_VERSIONS_RUNNING} before={pair.before} now={pair.now} onPut={(s, n) => setPair(putOn(s, n, pair))} />
            <div className="lab-lt-main">
              <StepLine n={5} steps={SAMPLE_STEPS} done={4} value={0.95} long state="running" onStop={noop} />
              <TwinView
                before={{ role: "before", ...side(pair.before) }}
                now={{ role: "now", ...side(pair.now), foot: <Checks checks={now.checks} state={now.state} items={[SAMPLE_CHECK_ITEMS[1]!]} /> }}
                light={light}
                turn={turn}
                shade={{ look, wire, normals }}
              />
              <ChangeLine change={changeBetween(by(pair.before), now)} />
              <ViewControls light={light} turn={turn} onLightChange={setLight} onTurnChange={setTurn} look={look} onLookChange={setLook} wire={wire} normals={normals} onWireChange={setWire} onNormalsChange={setNormals} />
            </div>
          </div>
          <DecisionBar
            size={512}
            picked={null}
            onPick={noop}
            now={now.n}
            nowState={now.state}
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
            running="Version 5"
            set={{ name: "farm", standing: 3 }}
            files={{ n: now.n, engines: ["sbox", "unreal", "roblox"], at: SAMPLE_VERSIONS_RUNNING[3]!.engine_files_at, onOpen: async () => null }}
            onTypingChange={setTyping}
          />
        </div>
      </State>
    </Page>
  );
}
