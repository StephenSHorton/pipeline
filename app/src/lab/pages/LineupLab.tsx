import { useState } from "react";
import { SAMPLE_PIECES, sampleSheet } from "../../api/samples";
import { Lineup, type LineupPiece, type LineupSheet } from "../../kit/lineup/Lineup";
import { pieceWords, sheetLines } from "../../kit/words";
import { Page, State } from "../State";
import { SAMPLE_GLB } from "../sampleMeshes";

// The pieces' models are built in code (sampleMeshes.ts); nothing is read from an asset.
const MODELS = [SAMPLE_GLB.barrel, SAMPLE_GLB.crate, SAMPLE_GLB.lamp];
const PIECES: LineupPiece[] = SAMPLE_PIECES.map((p, i) => ({ key: p.asset, name: p.name, glb: MODELS[i]!, words: pieceWords(p) }));
// Sample drawings (synthetic shapes) with sample checks, for the Sheets tab.
const SHEETS: LineupSheet[] = [
  { key: "sample/lamp", name: "lamp", version: 1, src: sampleSheet(288), lines: sheetLines({ flaws: [], left_out: [], not_checked: ["facing", "likeness"], consistent: true }) },
  { key: "sample/crate", name: "crate", version: 2, src: sampleSheet(288), lines: sheetLines({ flaws: ["empty:back", "colour", "side"], left_out: [{ id: "back", flaws: ["empty:back"] }], mirrored: "left", not_checked: ["facing", "likeness"] }) },
];

export function LineupLab() {
  const [light, setLight] = useState(40);
  const [brief, setBrief] = useState("1930s harbour town, chipped green-black paint");
  const [last, setLast] = useState("—");
  return (
    <Page
      title="Lineup"
      intro="The set screen: every piece once, on one floor under one key light, with one light slider; its state in words under it opens its light table. The brief is text (D18). The barrel, crate and lamp are sample models built in code."
    >
      <State name="Lineup" note={`last: ${last}`} wide>
        <div className="lab-lineup">
          <Lineup setName="farm" pieces={PIECES} light={light} onLightChange={setLight} onOpen={(k) => setLast(`open ${k}`)} brief={brief} onBriefCommit={(t) => { setBrief(t); setLast("brief saved"); }} />
        </div>
      </State>
      <State name="Lineup, nothing accepted yet" note="Pieces with no accepted version wait under the floor, with what they wait for." wide>
        <div className="lab-lineup-short">
          <Lineup setName="farm" pieces={PIECES.slice(2).map((p) => ({ ...p, glb: null }))} light={light} onLightChange={setLight} onOpen={(k) => setLast(`open ${k}`)} brief="" onBriefCommit={() => undefined} />
        </div>
      </State>
      <State name="Sheets tab, two pieces drawn" note="Each piece's newest drawing with its checks in words; the name opens its light table." wide>
        <div className="lab-lineup-sheets">
          <Lineup setName="farm" pieces={[]} light={light} onLightChange={setLight} onOpen={(k) => setLast(`open ${k}`)} brief="" onBriefCommit={() => undefined} tab="sheets" sheets={SHEETS} />
        </div>
      </State>
      <State name="Sheets tab, nothing drawn yet" wide>
        <div className="lab-lineup-short">
          <Lineup setName="farm" pieces={[]} light={light} onLightChange={setLight} onOpen={() => undefined} brief="" onBriefCommit={() => undefined} tab="sheets" />
        </div>
      </State>
    </Page>
  );
}
