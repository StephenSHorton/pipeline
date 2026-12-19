import { useState } from "react";
import type { FilesSize, Height } from "../../api/contract";
import { SAMPLE_FILES, SAMPLE_HEIGHTS } from "../../api/samples";
import { HeightLine } from "../../kit/height/HeightLine";
import { Page, State } from "../State";

const base = { n: 4, files: SAMPLE_FILES.right as FilesSize | null, making: false, onSet: async () => true, onWrite: () => undefined };

function Live() {
  const [height, setHeight] = useState<Height>(SAMPLE_HEIGHTS.guessed);
  const [files, setFiles] = useState<FilesSize>(SAMPLE_FILES.right);
  const [typing, setTyping] = useState(false);
  return (
    <div className="lab-height">
      <HeightLine
        {...base}
        height={height}
        files={files}
        onSet={async (metres) => {
          setHeight({ metres, by: "you", said_by: null, asking: false });
          setFiles({ ...files, state: "writing" });
          setTimeout(() => setFiles({ height: metres, state: "right", problem: null, details: null, note: null }), 1500);
          return true;
        }}
        onTypingChange={setTyping}
      />
      <p className="lab-readout" data-testid="hgt-readout">
        {height.metres} m, {height.by} · typing: {typing ? "yes" : "no"}
      </p>
    </div>
  );
}

export function HeightLab() {
  const states: [string, Partial<Parameters<typeof HeightLine>[0]>][] = [
    ["Set by the person", { height: SAMPLE_HEIGHTS.yours }],
    ["Not known", { height: SAMPLE_HEIGHTS.unknown, files: { ...SAMPLE_FILES.right, height: 1.003 } }],
    ["Being guessed", { height: SAMPLE_HEIGHTS.asking, files: { ...SAMPLE_FILES.right, height: 1.003 } }],
    ["Typing feet", { editing: "6 ft 2" }],
    ["Typing a number alone", { editing: "190" }],
    ["Files of another size", { files: SAMPLE_FILES.old }],
    ["Files being written", { files: SAMPLE_FILES.writing }],
    ["They could not be written", { files: SAMPLE_FILES.failed }],
    ["The version is still being made", { making: true, files: null }],
    ["Not read yet", { height: null }],
  ];
  return (
    <Page title="Real height" intro="How tall the real thing is, at the top of the light table's left column. A press makes it a field in the same place: Enter or leaving it saves, Escape puts it back. Under it, what that means for the shown version's game files.">
      <State name="Live, a guess" note="Takes 190 cm, 1.9 m or 6 ft 2. A number alone is asked about when it could mean two things.">
        <Live />
      </State>
      {states.map(([name, p]) => (
        <State key={name} name={name}>
          <div className="lab-height">
            <HeightLine {...base} height={SAMPLE_HEIGHTS.guessed} {...p} />
          </div>
        </State>
      ))}
    </Page>
  );
}
