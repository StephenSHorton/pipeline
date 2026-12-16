import { useState } from "react";
import { SAMPLE_SHOW } from "../../api/samples";
import { type MakeMessage, type Need, TopBar } from "../../kit/top-bar/TopBar";
import { statusLine } from "../../kit/top-bar/top";
import { dropKind, oneAtATime, SAVE_AS_PNG } from "../../kit/words";
import { Page, State } from "../State";

const noop = () => undefined;
const NEEDS: Need[] = [
  { id: "judge", text: "hen Version 4 is finished", sub: "judge it" },
  { id: "agent", text: "crate Version 2: your note waits for an agent", sub: "no agent is set up" },
  { id: "show", text: "Pipeline Lead wants to show you lamp", sub: "Version 1 against 2" },
];
const RUNNING = statusLine("hen", 5, "Bake maps", 134);
const LICENCES = "Pipeline needs your OK on 4 model licences before it can make from a picture";

function Live() {
  const [msg, setMsg] = useState<MakeMessage | null>(null);
  const [last, setLast] = useState("—");
  const [size, setSize] = useState(512);
  return (
    <div className="lab-wide">
      <TopBar
        size={size}
        onSizeChange={setSize}
        setName="farm"
        assetName="hen"
        onOpenSet={() => setLast("open set")}
        onMakeWords={() => {
          setMsg({ kind: "refused", text: LICENCES, action: { label: "Review", onClick: () => setLast("review: #/settings?need=...") } });
          return false;
        }}
        onMakeFile={(f) => {
          const k = dropKind(f.name);
          if (k === "model") setMsg({ kind: "refused", text: oneAtATime("hen", 5) });
          else if (k === "other-picture") setMsg({ kind: "refused", text: `${f.name}: ${SAVE_AS_PNG}` });
          else setMsg({ kind: "refused", text: LICENCES, action: { label: "Review", onClick: () => setLast("review: #/settings?need=...") } });
          return false;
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
      intro="44px on every screen: logo, set / asset, the Make field (drop a picture or model file, or type words; no kind picker) with the new asset's texture size, the running make's status line, Needs you (a menu), Settings, and an agent's queued show. Every asset, version and step here is a sample; in the lab words and pictures are answered with the licence step, and a model file with the one-at-a-time refusal because a sample make is running."
    >
      <State name="Live, a make running" note="Type words and press Make or Enter: refused until the model licences are agreed to, and the words stay. Drop or pick a file: it waits in the field until Make. The status line opens the running asset." wide>
        <Live />
      </State>
      <State name="Refused: model licences first" note="A picture or words before the models are agreed to: one line with Review, which opens Settings on the first model waiting. The field keeps the words, so Make works again later." wide>
        <TopBar size={512} onSizeChange={noop} setName="farm" assetName="hen" onMakeWords={noop} onMakeFile={noop} makeMessage={{ kind: "refused", text: LICENCES, action: { label: "Review", onClick: noop } }} needs={[{ id: "licences", text: "Model licences to review · 3 waiting" }]} onNeed={noop} onSettings={noop} />
      </State>
      <State name="Refused, with a long asset name" note="The name gives way first (its full text is in the tooltip), so the field and the answer stay readable." wide>
        <TopBar size={512} onSizeChange={noop} setName="farm" assetName="a-ps1-style-graphics-of-a-lantern-2" onOpenSet={noop} onMakeWords={noop} onMakeFile={noop} makeMessage={{ kind: "refused", text: LICENCES, action: { label: "Review", onClick: noop } }} needs={[]} onNeed={noop} onSettings={noop} />
      </State>
      <State name="On Settings" note="The breadcrumb says Settings and leads back to the set; the gear is now Close Settings. No Review here: this is where it leads." wide>
        <TopBar size={512} onSizeChange={noop} setName="farm" assetName="Settings" settingsOpen onOpenSet={noop} onMakeWords={noop} onMakeFile={noop} makeMessage={{ kind: "refused", text: "2 of 4 models still to get ready" }} needs={[]} onNeed={noop} onSettings={noop} />
      </State>
      <State name="Models ready" note="Every model the refused make needed is ready." wide>
        <TopBar size={512} onSizeChange={noop} setName="farm" assetName="hen" onMakeWords={noop} onMakeFile={noop} makeMessage={{ kind: "info", text: "Models ready", action: { label: "Make again", onClick: noop } }} needs={[]} onNeed={noop} onSettings={noop} />
      </State>
      <State name="Refused: one make at a time" wide>
        <TopBar size={512} onSizeChange={noop} setName="farm" assetName="crate" onMakeWords={noop} onMakeFile={noop} makeMessage={{ kind: "refused", text: oneAtATime("hen", 5) }} status={{ line: RUNNING, onOpen: noop }} needs={NEEDS} onNeed={noop} onSettings={noop} />
      </State>
      <State name="A show waits while you type" note="An agent asked to show a model while the note had focus; nothing moved. The running line gives way first." wide>
        <TopBar size={512} onSizeChange={noop} setName="farm" assetName="hen" onMakeWords={noop} onMakeFile={noop} status={{ line: RUNNING, onOpen: noop }} show={SAMPLE_SHOW} onShowMe={noop} onDismissShow={noop} needs={NEEDS.slice(0, 1)} onNeed={noop} onSettings={noop} />
      </State>
      <State name="A file over the Make field, field focused" wide>
        <TopBar size={512} onSizeChange={noop} setName="farm" assetName="hen" onMakeWords={noop} onMakeFile={noop} needs={[]} onNeed={noop} onSettings={noop} force={{ drop: "dragging" }} />
      </State>
      <State name="Texture size open" note="The new asset's texture size, beside Make." wide>
        <div className="lab-wide lab-menu-room-down">
          <TopBar size={512} onSizeChange={noop} setName="farm" assetName="hen" onMakeWords={noop} onMakeFile={noop} needs={[]} onNeed={noop} onSettings={noop} sizeOpen />
        </div>
      </State>
      <State name="Needs you open" note="A menu, never a page." wide>
        <div className="lab-wide lab-menu-room-down">
          <TopBar size={512} onSizeChange={noop} setName="farm" assetName="hen" onMakeWords={noop} onMakeFile={noop} needs={NEEDS} onNeed={noop} onSettings={noop} needsOpen force={{ field: "focus" }} />
        </div>
      </State>
    </Page>
  );
}
