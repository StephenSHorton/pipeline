import { useState } from "react";
import { SAMPLE_HEIGHTS, SAMPLE_PIECES, sampleSheet } from "../../api/samples";
import { Lineup, type LineupPiece, type LineupSheet, type SetTab } from "../../kit/lineup/Lineup";
import type { PieceCard } from "../../kit/pieces/Pieces";
import { PIECE_THUMB } from "../../kit/version-thumbs/thumbs";
import { useThumbs } from "../../kit/version-thumbs/useThumbs";
import { assetWords, pieceOrder, pieceStand, sheetLines } from "../../kit/words";
import { Page, State } from "../State";
import { SAMPLE_GLB } from "../sampleMeshes";

// The pieces' models are built in code (sampleMeshes.ts); nothing is read from an asset.
const MODELS = [SAMPLE_GLB.barrel, SAMPLE_GLB.crate, SAMPLE_GLB.lamp];
const REAL = [0.9, 0.6, 3.2];
const PIECES: LineupPiece[] = SAMPLE_PIECES.map((p, i) => ({ key: p.asset, name: assetWords(p.name), glb: MODELS[i]!, words: `Version ${p.accepted ?? p.latest}`, height: { ...p.height!, metres: REAL[i]!, by: i ? "you" : "guess" } }));
const FAILED = { ...SAMPLE_PIECES[0]!, asset: "sample/gate", name: "gate", accepted: null, latest: 1, failed: { n: 1, say: "x", closed: false } };
// Sample drawings (synthetic shapes) with sample checks, for the Sheets tab.
const SHEETS: LineupSheet[] = [
  { key: "sample/lamp", name: "Lamp", version: 1, src: sampleSheet(288), lines: sheetLines({ flaws: [], left_out: [], not_checked: ["facing", "likeness"], consistent: true }) },
  { key: "sample/crate", name: "Crate", version: 2, src: sampleSheet(288), lines: sheetLines({ flaws: ["empty:back", "colour", "side"], left_out: [{ id: "back", flaws: ["empty:back"] }], mirrored: "left", not_checked: ["facing", "likeness"] }) },
];
const THREE = [1, 2, 3].map((n) => ({ n, state: "done" as const, model: { rel: String(n), bytes: 1, modified: 1, outline: [] } }));
const NONE = { current: new Set<number>() };
const noop = () => undefined;

export function LineupLab() {
  const [light, setLight] = useState(40);
  const [brief, setBrief] = useState("1930s harbour town, chipped green-black paint");
  const [last, setLast] = useState("—");
  const [tab, setTab] = useState<SetTab>("lineup");
  const thumbs = useThumbs(`lab-${PIECE_THUMB}`, THREE, async (rel) => MODELS[Number(rel) - 1]!, NONE);
  const cards: PieceCard[] = pieceOrder([...SAMPLE_PIECES, FAILED].map((p, i) => ({ key: p.asset, name: assetWords(p.name), title: p.name, making: p.making, stand: pieceStand(p), thumb: p === FAILED ? null : thumbs[i + 1] })));
  const off = { cards, pieces: [] as LineupPiece[], light, onLightChange: setLight, onOpen: (k: string) => setLast(`open ${k}`), brief: "", onBriefCommit: noop, onTabChange: noop, setName: "farm" };
  return (
    <Page
      title="Lineup"
      intro="The set screen. Pieces: every piece as a picture, what waits on the person first. Lineup: the accepted ones on one floor under one key light. Sheets: the drawings. The style line is text (D18). The barrel, crate and lamp are sample models built in code."
    >
      <State name="Lineup" note={`last: ${last}`} wide>
        <div className="lab-lineup">
          <Lineup {...off} pieces={PIECES} tab={tab} onTabChange={setTab} brief={brief} onBriefCommit={(t) => { setBrief(t); setLast("brief saved"); }} />
        </div>
      </State>
      <State name="Lineup, one with no height yet" note="It stands at the size it was made, and the line under the floor says so." wide>
        <div className="lab-lineup-short">
          <Lineup {...off} pieces={PIECES.map((p, i) => (i ? p : { ...p, height: SAMPLE_HEIGHTS.unknown }))} tab="lineup" />
        </div>
      </State>
      <State name="Pieces" note="Ready to judge and failed first, then what is being made, then by name." wide>
        <div className="lab-lineup-short">
          <Lineup {...off} tab="pieces" />
        </div>
      </State>
      <State name="Pieces, an empty set" wide>
        <div className="lab-lineup-short">
          <Lineup {...off} cards={[]} tab="pieces" />
        </div>
      </State>
      <State name="Lineup, nothing accepted yet" wide>
        <div className="lab-lineup-short">
          <Lineup {...off} pieces={PIECES.slice(2).map((p) => ({ ...p, glb: null }))} tab="lineup" />
        </div>
      </State>
      <State name="Sheets tab, two pieces drawn" note="Each piece's newest drawing with its checks in words; the name opens its light table." wide>
        <div className="lab-lineup-sheets">
          <Lineup {...off} tab="sheets" sheets={SHEETS} />
        </div>
      </State>
      <State name="Sheets tab, nothing drawn yet" wide>
        <div className="lab-lineup-short">
          <Lineup {...off} tab="sheets" />
        </div>
      </State>
    </Page>
  );
}
