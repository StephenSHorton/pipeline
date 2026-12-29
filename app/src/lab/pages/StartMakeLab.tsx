import { useState } from "react";
import type { MakeField } from "../../kit/start-make/field";
import { StartMake } from "../../kit/start-make/StartMake";
import { Page, State } from "../State";

const noop = () => undefined;
const FIELD: MakeField = { words: "", onWordsChange: noop, file: null, onRemoveFile: noop, onPick: noop, size: 512, onSizeChange: noop, four: false, onFourChange: noop, onMake: noop };

function Live() {
  const [words, setWords] = useState("");
  const [file, setFile] = useState<{ name: string } | null>(null);
  const [size, setSize] = useState(512);
  const [four, setFour] = useState(false);
  const [last, setLast] = useState("nothing made");
  return (
    <>
      <div className="lab-start" data-live>
        <StartMake
          field={{
            words,
            onWordsChange: setWords,
            file,
            onRemoveFile: () => setFile(null),
            onPick: () => setFile({ name: "hen-photo.png" }),
            size,
            onSizeChange: setSize,
            four,
            onFourChange: setFour,
            onMake: () => setLast(`make ${file ? file.name : words.trim()} at ${size} px`),
          }}
          onOpenSet={() => setLast("open a set")}
        />
      </div>
      <p className="lab-readout">{last}</p>
    </>
  );
}

export function StartMakeLab() {
  return (
    <Page
      title="Start screen"
      intro="What the window holds while nothing is open: the Make field, and a small link to a set you already have. In the app the button opens the Mac's file picker and a file can be dropped anywhere on the window; here the button puts a sample file in the field."
    >
      <State name="Live" note="Enter makes, Shift and Enter starts a new line." wide>
        <Live />
      </State>
      <State name="A file in the field" wide>
        <div className="lab-start">
          <StartMake field={{ ...FIELD, file: { name: "a-ps1-style-graphics-of-a-lantern-2.png" } }} onOpenSet={noop} />
        </div>
      </State>
      <State name="A file over the window" wide>
        <div className="lab-start">
          <StartMake field={{ ...FIELD, dragging: true }} onOpenSet={noop} />
        </div>
      </State>
      <State name="Refused: models to download first" note="The words stay, so Make works again later." wide>
        <div className="lab-start">
          <StartMake
            field={{ ...FIELD, words: "an old wooden barrel cart" }}
            message={{ kind: "refused", text: "4 models to download first: TRELLIS.2, DINOv3, BiRefNet, Qwen-Image-2512", action: { label: "Open Settings", onClick: noop } }}
            onOpenSet={noop}
          />
        </div>
      </State>
    </Page>
  );
}
