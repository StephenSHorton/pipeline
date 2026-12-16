import { useState } from "react";
import type { Pin } from "../../api/contract";
import { SAMPLE_VERSIONS } from "../../api/samples";
import { DecisionBar } from "../../kit/decision-bar/DecisionBar";
import type { FilesProps } from "../../kit/game-files/GameFiles";
import { makePin } from "../../kit/words";
import { Page, State } from "../State";

const noop = () => undefined;
const engineAt = SAMPLE_VERSIONS[3]!.engine_files_at;
const FOLDER = "farm/hen/takes/4/export/hen";
const FILES: FilesProps = { n: 4, engines: ["sbox", "unreal", "roblox"], at: engineAt, after: { roblox: "After import, set ResampleMode to Pixelated." }, onOpen: async () => null };

function Live() {
  const [note, setNote] = useState("");
  const [pins, setPins] = useState<Pin[]>([]);
  const [typing, setTyping] = useState(false);
  const [log, setLog] = useState("—");
  const [picked, setPicked] = useState<number | null>(null);
  const [accepted, setAccepted] = useState(false);
  return (
    <div className="lab-wide">
      <DecisionBar
        now={4}
        nowState="done"
        nowAccepted={accepted}
        next={6}
        note={note}
        onNoteChange={setNote}
        pins={pins}
        onPinsChange={setPins}
        pinNow={() => makePin(72, 105)}
        size={512}
        picked={picked}
        onPick={(px) => setPicked(px === 512 ? null : px)}
        onMake={(n, p, px) => setLog(`make: "${n}" with ${p.length} pin(s)${px ? ` at ${px} px` : ""}`)}
        onAccept={() => {
          setAccepted(true);
          setLog("accepted Version 4");
        }}
        onUndoAccept={() => {
          setAccepted(false);
          setLog("undid the accept");
        }}
        set={{ name: "farm", standing: accepted ? 4 : 2 }}
        // the lab opens nothing; it answers as the app's window does
        files={{ ...FILES, onOpen: async (e) => {
          setLog(`open ${e ?? "all"} files`);
          return { folder: e ? `${FOLDER}/${e}` : FOLDER, opened: true };
        } }}
        onTypingChange={setTyping}
      />
      <p className="lab-readout" data-testid="dcb-readout" data-typing={typing || undefined}>
        typing: {typing ? "yes (a show request would wait)" : "no"} · last: {log}
      </p>
    </div>
  );
}

const base = {
  size: 512 as number | null,
  picked: null as number | null,
  onPick: noop,
  now: 4,
  nowState: "done",
  nowAccepted: false,
  next: 6,
  onNoteChange: noop,
  onPinsChange: noop,
  pinNow: () => makePin(72, 105),
  onMake: noop,
  onAccept: noop,
  onUndoAccept: noop,
  set: { name: "farm", standing: 2 as number | null },
  files: FILES as FilesProps | null,
};

export function DecisionBarLab() {
  return (
    <Page
      title="Decision bar"
      intro="Full width at the bottom of the light table. The note, a pin that adds the current view, the plain Make button (off until the note has words or another texture size is picked) and the only yellow button, Accept. Times and notes are samples; the pin here always adds Light 72° · turn 105°."
    >
      <State name="Live" note="Type to enable Make; Enter or the button makes. Pin adds a chip; its × removes it." wide>
        <Live />
      </State>
      <State name="Note with a pin, field focused" note="Make on; Accept is still the only yellow." wide>
        <DecisionBar {...base} note="tail tip missing" pins={[makePin(72, 105)]} force={{ note: "focus" }} />
      </State>
      <State name="Hover and pressed" note="Make hovered, Accept pressed." wide>
        <DecisionBar {...base} note="comb too flat" pins={[]} force={{ make: "hover", accept: "pressed" }} />
      </State>
      <State name="Another texture size picked" note="Make works with no note and says the size." wide>
        <DecisionBar {...base} picked={1024} note="" pins={[]} />
      </State>
      <State name="A size and a note" wide>
        <DecisionBar {...base} picked={1024} note="comb too flat" pins={[]} />
      </State>
      <State name="Version 4 was made at 2,048 px, menu open" note="Not a size to pick, but its own, so it is said and marked." wide>
        <div className="lab-wide lab-menu-room-up">
          <DecisionBar {...base} size={2048} note="" pins={[]} sizeOpen />
        </div>
      </State>
      <State name="A make is running" note="Make puts it in line, and says what it waits for; Accept is off because the shown version is still being made." wide>
        <DecisionBar {...base} nowState="running" note="eye too dark" pins={[]} running="Old wooden cart" files={null} />
      </State>
      <State name="A note sent, waiting in line" note="It can still be read." wide>
        <DecisionBar {...base} next={7} note="" pins={[]} running="Old wooden cart" ahead={["Hen"]} sent={["“comb looks flat under the lantern”"]} />
      </State>
      <State name="A version that failed" wide>
        <DecisionBar {...base} nowState="failed" note="" pins={[]} files={null} />
      </State>
      <State name="Already accepted" note="Accept is spent, with a plain Undo beside it; the line says it is in the set." wide>
        <DecisionBar {...base} nowAccepted set={{ name: "farm", standing: 4 }} note="" pins={[]} />
      </State>
      <State name="Accepted, and Roblox pressed" note="Only Roblox has something left to do by hand." wide>
        <div className="lab-wide lab-menu-room-up">
          <DecisionBar {...base} nowAccepted set={{ name: "My set", standing: 4 }} files={{ ...FILES, told: { engine: "roblox", folder: `${FOLDER}/roblox`, opened: true } }} note="" pins={[]} />
        </div>
      </State>
      <State name="An older version, with a newer one in the set" wide>
        <DecisionBar {...base} nowAccepted set={{ name: "farm", standing: 7 }} note="" pins={[]} />
      </State>
    </Page>
  );
}
