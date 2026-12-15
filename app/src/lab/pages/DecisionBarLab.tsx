import { useState } from "react";
import type { Pin } from "../../api/contract";
import { SAMPLE_VERSIONS } from "../../api/samples";
import { DecisionBar } from "../../kit/decision-bar/DecisionBar";
import { makePin } from "../../kit/words";
import { Page, State } from "../State";

const noop = () => undefined;
const engineAt = SAMPLE_VERSIONS[3]!.engine_files_at;
const ROBLOX = "Roblox: set ResampleMode to Pixelated after import";

function Live() {
  const [note, setNote] = useState("");
  const [pins, setPins] = useState<Pin[]>([]);
  const [typing, setTyping] = useState(false);
  const [log, setLog] = useState("—");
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
        onMake={(n, p) => setLog(`make: "${n}" with ${p.length} pin(s)`)}
        onAccept={() => {
          setAccepted(true);
          setLog("accepted Version 4");
        }}
        onUndoAccept={() => {
          setAccepted(false);
          setLog("undid the accept");
        }}
        engineFilesAt={engineAt}
        onShowInFinder={() => setLog("show in Finder")}
        engineNotes={[ROBLOX]}
        onTypingChange={setTyping}
      />
      <p className="lab-readout" data-testid="dcb-readout" data-typing={typing || undefined}>
        typing: {typing ? "yes (a show request would wait)" : "no"} · last: {log}
      </p>
    </div>
  );
}

const base = {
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
  engineFilesAt: engineAt,
  onShowInFinder: noop,
};

export function DecisionBarLab() {
  return (
    <Page
      title="Decision bar"
      intro="Full width at the bottom of the light table. The note, a pin that adds the current view, the plain Make button (off until the note has words) and the only yellow button, Accept. Times and notes are samples; the pin here always adds Light 72° · turn 105°."
    >
      <State name="Live" note="Type to enable Make; Enter or the button makes. Pin adds a chip; its × removes it." wide>
        <Live />
      </State>
      <State name="Note with a pin, field focused" note="Make on; Accept is still the only yellow." wide>
        <DecisionBar {...base} note="tail tip missing" pins={[makePin(72, 105)]} force={{ note: "focus" }} engineNotes={[ROBLOX]} />
      </State>
      <State name="Hover and pressed" note="Make hovered, Accept pressed." wide>
        <DecisionBar {...base} note="comb too flat" pins={[]} force={{ make: "hover", accept: "pressed" }} />
      </State>
      <State name="A make is running" note="Make waits (one make at a time); Accept is off because the shown version is still being made." wide>
        <DecisionBar {...base} nowState="running" note="eye too dark" pins={[]} makeRunning engineFilesAt={null} />
      </State>
      <State name="Already accepted" note="Accept is spent, with a plain Undo beside it; the line keeps the engine files." wide>
        <DecisionBar {...base} nowAccepted note="" pins={[]} />
      </State>
    </Page>
  );
}
