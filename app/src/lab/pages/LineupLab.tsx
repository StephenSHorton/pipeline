import { useState } from "react";
import { SAMPLE_PIECES } from "../../api/samples";
import { Lineup, type LineupPiece } from "../../kit/lineup/Lineup";
import { pieceWords } from "../../kit/words";
import { Page, State } from "../State";
import { useSampleModels } from "../useSampleModels";

// Sample stand-ins: three of the open asset's outputs stand in for three pieces of a set.
const FILES = ["out/hen.glb", "out/cut.glb", "out/hen_flat.glb"];

export function LineupLab() {
  const m = useSampleModels(FILES);
  const [light, setLight] = useState(40);
  const [brief, setBrief] = useState("1930s harbour town, chipped green-black paint");
  const [last, setLast] = useState("—");
  const pieces: LineupPiece[] = SAMPLE_PIECES.map((p, i) => ({ key: p.asset, name: p.name, glb: m.files[FILES[i]!] ?? null, words: pieceWords(p, i === 1 ? "Bake maps" : null) }));
  return (
    <Page
      title="Lineup"
      intro={`The set screen: every piece once, on one floor under one key light, with one light slider; its state in words under it opens its light table. The brief is text (D18). Sample: ${FILES.join(", ")} of the open asset${m.asset ? ` (${m.asset})` : ""} stand in for hen, crate and lamp.`}
    >
      {m.error && (
        <State name="No asset" note={m.error} wide>
          <span />
        </State>
      )}
      <State name="Lineup" note={`last: ${last}`} wide>
        <div className="lab-lineup">
          <Lineup setName="farm" pieces={pieces} light={light} onLightChange={setLight} onOpen={(k) => setLast(`open ${k}`)} brief={brief} onBriefCommit={(t) => { setBrief(t); setLast("brief saved"); }} />
        </div>
      </State>
      <State name="Sheets tab" wide>
        <div className="lab-lineup-short">
          <Lineup setName="farm" pieces={[]} light={light} onLightChange={setLight} onOpen={() => undefined} brief="" onBriefCommit={() => undefined} tab="sheets" />
        </div>
      </State>
    </Page>
  );
}
