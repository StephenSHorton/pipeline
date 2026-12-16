import { useState } from "react";
import { SAMPLE_SHOW } from "../../api/samples";
import { type MakeMessage, type Need, TopBar } from "../../kit/top-bar/TopBar";
import { statusLine } from "../../kit/top-bar/top";
import type { MakeField } from "../../kit/start-make/field";
import { oneAtATime } from "../../kit/words";
import { Page, State } from "../State";

const noop = () => undefined;
const NEEDS: Need[] = [
  { id: "judge", text: "hen Version 4 is finished", sub: "judge it" },
  { id: "agent", text: "crate Version 2: your note waits for an agent", sub: "no agent is set up" },
  { id: "show", text: "Pipeline Lead wants to show you lamp", sub: "Version 1 against 2" },
];
const RUNNING = statusLine("hen", 5, "Bake maps", 134);
const MISSING = "4 models to download first: TRELLIS.2, DINOv3, BiRefNet, Qwen-Image-Edit-2511";

const FIELD: MakeField = { words: "", onWordsChange: noop, file: null, onRemoveFile: noop, onPick: noop, size: 512, onSizeChange: noop, onMake: noop };

function Live() {
  const [msg, setMsg] = useState<MakeMessage | null>(null);
  const [last, setLast] = useState("—");
  const [size, setSize] = useState(512);
  const [words, setWords] = useState("");
  const [file, setFile] = useState<{ name: string } | null>(null);
  const missing: MakeMessage = { kind: "refused", text: MISSING, action: { label: "Open Settings", onClick: () => setLast("settings: #/settings?need=...") } };
  return (
    <div className="lab-wide">
      <TopBar
        make={{
          words,
          onWordsChange: setWords,
          file,
          onRemoveFile: () => setFile(null),
          onPick: () => setFile({ name: "crate.glb" }),
          size,
          onSizeChange: setSize,
          onMake: () => setMsg(file ? { kind: "refused", text: oneAtATime("hen", 5) } : missing),
        }}
        setName="farm"
        assetName="hen"
        onOpenSet={() => setLast("open set")}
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
      intro="44px on every screen: logo, set / asset, the Make field (drop a picture or model file, or type words; no kind picker) with the new asset's texture size, the running make's status line, Needs you (a menu), Settings, and an agent's queued show. Every asset, version and step here is a sample; in the lab words are answered with the models still to download, and a model file with the one-at-a-time refusal because a sample make is running."
    >
      <State name="Live, a make running" note="Type words and press Make or Enter: refused until the models are downloaded, and the words stay. The paperclip puts a sample file in the field (the app opens the Mac's picker): it waits there until Make. The status line opens the running asset." wide>
        <Live />
      </State>
      <State name="Refused: models to download first" note="A picture or words before the models are here: one line naming them, with Open Settings, which opens on the first one missing. The field keeps the words, so Make works again later." wide>
        <TopBar make={FIELD} setName="farm" assetName="hen" makeMessage={{ kind: "refused", text: MISSING, action: { label: "Open Settings", onClick: noop } }} needs={[]} onNeed={noop} onSettings={noop} />
      </State>
      <State name="Refused, with a long asset name" note="The name gives way first (its full text is in the tooltip), so the field and the answer stay readable." wide>
        <TopBar make={FIELD} setName="farm" assetName="a-ps1-style-graphics-of-a-lantern-2" onOpenSet={noop} makeMessage={{ kind: "refused", text: MISSING, action: { label: "Open Settings", onClick: noop } }} needs={[]} onNeed={noop} onSettings={noop} />
      </State>
      <State name="On Settings" note="The breadcrumb says Settings and leads back to the set; the gear is now Close Settings. No Open Settings here: this is where it leads." wide>
        <TopBar make={FIELD} setName="farm" assetName="Settings" settingsOpen onOpenSet={noop} makeMessage={{ kind: "refused", text: "2 of 4 models still to get ready" }} needs={[]} onNeed={noop} onSettings={noop} />
      </State>
      <State name="Models ready" note="Every model the refused make needed is ready." wide>
        <TopBar make={FIELD} setName="farm" assetName="hen" makeMessage={{ kind: "info", text: "Models ready", action: { label: "Make again", onClick: noop } }} needs={[]} onNeed={noop} onSettings={noop} />
      </State>
      <State name="Refused: one make at a time" wide>
        <TopBar make={FIELD} setName="farm" assetName="crate" makeMessage={{ kind: "refused", text: oneAtATime("hen", 5) }} status={{ line: RUNNING, onOpen: noop }} needs={NEEDS} onNeed={noop} onSettings={noop} />
      </State>
      <State name="A show waits while you type" note="An agent asked to show a model while the note had focus; nothing moved. The running line gives way first." wide>
        <TopBar make={FIELD} setName="farm" assetName="hen" status={{ line: RUNNING, onOpen: noop }} show={SAMPLE_SHOW} onShowMe={noop} onDismissShow={noop} needs={NEEDS.slice(0, 1)} onNeed={noop} onSettings={noop} />
      </State>
      <State name="A file in the field" note="In place of the words, which come back when it is taken out." wide>
        <TopBar make={{ ...FIELD, words: "a lantern", file: { name: "a-ps1-style-graphics-of-a-lantern-2.png" } }} setName="farm" assetName="hen" needs={[]} onNeed={noop} onSettings={noop} />
      </State>
      <State name="Nothing is open" note="The Make field stands in the middle of the window instead (Start screen)." wide>
        <TopBar make={null} setName={null} assetName={null} needs={[]} onNeed={noop} onSettings={noop} />
      </State>
      <State name="A file over the window" note="Dropping it anywhere puts it in the field." wide>
        <TopBar make={{ ...FIELD, dragging: true }} setName="farm" assetName="hen" needs={[]} onNeed={noop} onSettings={noop} />
      </State>
      <State name="Texture size open" note="The new asset's texture size, beside Make." wide>
        <div className="lab-wide lab-menu-room-down">
          <TopBar make={FIELD} setName="farm" assetName="hen" needs={[]} onNeed={noop} onSettings={noop} sizeOpen />
        </div>
      </State>
      <State name="Needs you open" note="A menu, never a page." wide>
        <div className="lab-wide lab-menu-room-down">
          <TopBar make={FIELD} setName="farm" assetName="hen" needs={NEEDS} onNeed={noop} onSettings={noop} needsOpen force={{ field: "focus" }} />
        </div>
      </State>
    </Page>
  );
}
