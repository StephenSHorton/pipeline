import { useState } from "react";
import { type MakeMessage, MessageLine } from "../../kit/message-line/MessageLine";
import { MakeLine } from "../../kit/make-line/MakeLine";
import { SAMPLE_LINE, SAMPLE_SETS } from "../../api/samples";
import { type Need, TopBar } from "../../kit/top-bar/TopBar";
import type { SetMenuProps } from "../../kit/set-menu/SetMenu";
import { statusLine } from "../../kit/top-bar/top";
import type { MakeField } from "../../kit/start-make/field";
import { Page, State } from "../State";

const noop = () => undefined;
const NEEDS: Need[] = [
  { id: "judge", text: "Hen Version 4 is finished", sub: "ready to judge" },
  { id: "agent", text: "Crate Version 2 failed", sub: "The 3D shape came out flat, like a card." },
  { id: "show", text: "Pipeline Lead wants to show you Lamp", sub: "Version 1 against 2" },
];
const RUNNING = statusLine("hen", 5, "Painting", 134);
const MISSING = "4 models to download first: TRELLIS.2, DINOv3, BiRefNet, Qwen-Image-Edit-2511";

const SET: SetMenuProps = { name: "farm", path: SAMPLE_SETS[0]!.path, sets: SAMPLE_SETS, onGo: noop, onNew: noop, onFolder: noop };
const LINE = <MakeLine waiting={SAMPLE_LINE} onRemove={noop} onStart={noop} onGo={noop} />;

const FIELD: MakeField = { words: "", onWordsChange: noop, file: null, onRemoveFile: noop, onPick: noop, size: 512, onSizeChange: noop, four: false, onFourChange: noop, onMake: noop };

function Live() {
  const [msg, setMsg] = useState<MakeMessage | null>(null);
  const [last, setLast] = useState("—");
  const [size, setSize] = useState(512);
  const [four, setFour] = useState(false);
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
          four,
          onFourChange: setFour,
          onMake: () => setMsg(file ? { kind: "info", text: "“crate.glb” waits in line. It starts when Hen is done." } : missing),
        }}
        set={{ name: "farm", path: SAMPLE_SETS[0]!.path, sets: SAMPLE_SETS, onGo: (p) => setLast(`set: ${p}`), onNew: () => setLast("new set"), onFolder: () => setLast("open a folder") }}
        assetName="Hen"
        status={{ name: "Hen", line: RUNNING, onOpen: () => setLast("open running asset") }}
        line={LINE}
        needs={NEEDS}
        onNeed={(id) => setLast(`need: ${id}`)}
        onSettings={() => setLast("settings")}
      />
      {msg && <MessageLine message={msg} onClose={() => setMsg(null)} />}
      <p className="lab-readout">last: {last}</p>
    </div>
  );
}

export function TopBarLab() {
  return (
    <Page
      title="Top bar"
      intro="44px on every screen: logo, the set's menu and the asset, the New asset field (drop a picture or model file, or type words; no kind picker) with its texture size and Make new, what is being made, Needs you (a menu) and Settings. Answers stand on the line under it (Message line). Every asset, version and step here is a sample; in the lab words are answered with the models still to download, and a model file goes in line because a sample make is running."
    >
      <State name="Live, a make running" note="Type words and press Make new or Enter: refused until the models are downloaded, and the words stay. The paperclip puts a sample file in the field (the app opens the Mac's picker): it waits there until Make new. Making Hen opens the running asset." wide>
        <Live />
      </State>
      <State name="A make runs, a long asset name" note="The name in words (its folder name is in the tooltip) and what is being made give way, and Needs you stays whole. With makes waiting in line in a bar this narrow the field's hint gives way too." wide>
        <TopBar make={FIELD} set={SET} assetName="An old wooden milk churn cart with two wheels" assetTitle="an-old-wooden-milk-churn-cart-with-two-wheels" line={LINE} status={{ name: "An old five bar wooden farm gate", line: RUNNING, onOpen: noop }} needs={[]} onNeed={noop} onSettings={noop} />
      </State>
      <State name="On Settings" note="The set menu still leads to the set; the gear is now Close Settings." wide>
        <TopBar make={FIELD} set={SET} assetName="Settings" settingsOpen needs={[]} onNeed={noop} onSettings={noop} />
      </State>
      <State name="A file in the field" note="In place of the words, which come back when it is taken out." wide>
        <TopBar make={{ ...FIELD, words: "a lantern", file: { name: "a-ps1-style-graphics-of-a-lantern-2.png" } }} set={SET} assetName="Hen" needs={[]} onNeed={noop} onSettings={noop} />
      </State>
      <State name="Nothing is open" note="The Make field stands in the middle of the window instead (Start screen)." wide>
        <TopBar make={null} set={null} assetName={null} needs={[]} onNeed={noop} onSettings={noop} />
      </State>
      <State name="A file over the window" note="Dropping it anywhere puts it in the field." wide>
        <TopBar make={{ ...FIELD, dragging: true }} set={SET} assetName="Hen" needs={[]} onNeed={noop} onSettings={noop} />
      </State>
      <State name="Texture size open" note="The new asset's texture size, beside Make new." wide>
        <div className="lab-wide lab-menu-room-down">
          <TopBar make={FIELD} set={SET} assetName="Hen" needs={[]} onNeed={noop} onSettings={noop} sizeOpen />
        </div>
      </State>
      <State name="The set menu open" note="Your sets with the open one ticked, New set, Open a folder. Two sets with one name show their folders." wide>
        <div className="lab-wide lab-menu-room-down">
          <TopBar make={FIELD} set={{ ...SET, open: true }} assetName="Hen" needs={[]} onNeed={noop} onSettings={noop} />
        </div>
      </State>
      <State name="Needs you open" note="A menu, never a page." wide>
        <div className="lab-wide lab-menu-room-down">
          <TopBar make={FIELD} set={SET} assetName="Hen" needs={NEEDS} onNeed={noop} onSettings={noop} needsOpen force={{ field: "focus" }} />
        </div>
      </State>
    </Page>
  );
}
