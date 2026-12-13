import { useState } from "react";
import { SAMPLE_SHOW } from "../../api/samples";
import { type MakeMessage, type Need, TopBar } from "../../kit/top-bar/TopBar";
import { statusLine } from "../../kit/top-bar/top";
import { dropKind, NO_GENERATOR, oneAtATime } from "../../kit/words";
import { Page, State } from "../State";

const noop = () => undefined;
const NEEDS: Need[] = [
  { id: "judge", text: "hen Version 4 is finished", sub: "judge it" },
  { id: "agent", text: "crate Version 2: your note waits for an agent", sub: "no agent is set up" },
  { id: "show", text: "Pipeline Lead wants to show you lamp", sub: "Version 1 against 2" },
];
const RUNNING = statusLine("hen", 5, "Bake maps", 134);

function Live() {
  const [msg, setMsg] = useState<MakeMessage | null>(null);
  const [last, setLast] = useState("—");
  return (
    <div className="lab-wide">
      <TopBar
        setName="farm"
        assetName="hen"
        onOpenSet={() => setLast("open set")}
        onMakeWords={() => setMsg({ kind: "info", text: NO_GENERATOR })}
        onMakeFile={(f) => {
          const k = dropKind(f.name);
          setMsg(k === "model" ? { kind: "refused", text: oneAtATime("hen", 5) } : { kind: "info", text: NO_GENERATOR });
        }}
        makeMessage={msg}
        status={{ line: RUNNING, onOpen: () => setLast("open running asset") }}
        needs={NEEDS}
        onNeed={(id) => setLast(`need: ${id}`)}
        onSettings={() => setLast("settings")}
      />
      <p className="lab-readout">last: {last}</p>
    </div>
  );
}

export function TopBarLab() {
  return (
    <Page
      title="Top bar"
      intro="44px on every screen: logo, set / asset, the Make field (drop a picture or model file, or type words; no kind picker), the running make's status line, Needs you (a menu), Settings, and an agent's queued show. Every asset, version and step here is a sample; in the lab a model file is answered with the one-at-a-time refusal because a sample make is running."
    >
      <State name="Live, a make running" note="Type words and press Make or Enter: no generator yet. Drop or pick a file: it waits in the field until Make. The status line opens the running asset." wide>
        <Live />
      </State>
      <State name="Refused: one make at a time" wide>
        <TopBar setName="farm" assetName="crate" onMakeWords={noop} onMakeFile={noop} makeMessage={{ kind: "refused", text: oneAtATime("hen", 5) }} status={{ line: RUNNING, onOpen: noop }} needs={NEEDS} onNeed={noop} onSettings={noop} />
      </State>
      <State name="A show waits while you type" note="An agent asked to show a model while the note had focus; nothing moved. The running line gives way first." wide>
        <TopBar setName="farm" assetName="hen" onMakeWords={noop} onMakeFile={noop} status={{ line: RUNNING, onOpen: noop }} show={SAMPLE_SHOW} onShowMe={noop} onDismissShow={noop} needs={NEEDS.slice(0, 1)} onNeed={noop} onSettings={noop} />
      </State>
      <State name="A file over the Make field, field focused" wide>
        <TopBar setName="farm" assetName="hen" onMakeWords={noop} onMakeFile={noop} needs={[]} onNeed={noop} onSettings={noop} force={{ drop: "dragging" }} />
      </State>
      <State name="Needs you open" note="A menu, never a page." wide>
        <div className="lab-wide lab-menu-room-down">
          <TopBar setName="farm" assetName="hen" onMakeWords={noop} onMakeFile={noop} needs={NEEDS} onNeed={noop} onSettings={noop} needsOpen force={{ field: "focus" }} />
        </div>
      </State>
    </Page>
  );
}
