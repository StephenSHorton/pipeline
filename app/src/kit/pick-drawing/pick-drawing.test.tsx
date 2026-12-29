import { describe, expect, test } from "bun:test";
import { renderToStaticMarkup } from "react-dom/server";
import { SAMPLE_PICKS } from "../../api/samples";
import type { SetPiece, Version } from "../../api/contract";
import { DrawFour } from "../draw-four/DrawFour";
import { canDraw, type MakeField } from "../start-make/field";
import { StartMake } from "../start-make/StartMake";
import { TopBar } from "../top-bar/TopBar";
import { Trouble } from "../trouble/Trouble";
import { unfinished } from "../version-thumbs/thumbs";
import { VersionsColumn } from "../versions-column/VersionsColumn";
import { flawLines, pickLines, pieceStand, sheetLines, stateWord, waitingWords } from "../words";
import { newestFour, type Shot, shotState } from "./pick";
import { PickDrawing } from "./PickDrawing";

const noop = () => undefined;
const shot = (k: number, o: Partial<Shot> = {}): Shot => ({ k, src: `blob:${k}`, done: true, usable: true, flaws: [], ...o });
const not = { src: null, done: false, usable: false };
const count = (h: string, s: string) => h.split(s).length - 1;

describe("Draw 4, I'll pick: the option (D74)", () => {
  const field: MakeField = { words: "", onWordsChange: noop, file: null, onRemoveFile: noop, onPick: noop, size: 512, onSizeChange: noop, four: false, onFourChange: noop, onMake: noop };
  const both = (f: Partial<MakeField>) => [
    renderToStaticMarkup(<StartMake field={{ ...field, ...f }} onOpenSet={noop} />),
    renderToStaticMarkup(<TopBar make={{ ...field, ...f }} set={null} assetName={null} needs={[]} onNeed={noop} onSettings={noop} />),
  ];
  test("beside Make in both places, off, and not there for a model file", () => {
    for (const h of both({})) {
      expect(h).toContain(`aria-label="Draw 4, I&#x27;ll pick"`);
      expect(h).toContain(`aria-checked="false"`);
    }
    for (const h of both({ four: true })) expect(h).toContain(`aria-checked="true"`);
    for (const h of both({ file: { name: "hen.png" } })) expect(h).toContain("Draw 4");
    for (const h of both({ file: { name: "hen.glb" }, four: true })) expect(h).not.toContain("Draw 4");
    expect([null, { name: "a.JPG" }, { name: "a.glb" }, { name: "a.txt" }].map((file) => canDraw({ file }))).toEqual([true, true, false, false]);
  });
  test("it is one checkbox with the whole name, also where the words are short", () => {
    const h = renderToStaticMarkup(<DrawFour checked={false} onCheckedChange={noop} />);
    expect(count(h, `role="checkbox"`)).toBe(1);
  });
});

describe("the drawings to pick from (D74)", () => {
  test("the newest four come first", () => {
    const ks = (n: number) => newestFour(Array.from({ length: n }, (_, i) => ({ k: i + 1 }))).map((x) => x.k);
    expect(ks(4)).toEqual([1, 2, 3, 4]);
    expect(ks(8)).toEqual([5, 6, 7, 8, 1, 2, 3, 4]);
  });
  test("one is drawn after the other; a finished one can be picked at once", () => {
    const l = [shot(1), shot(2, not), shot(3, not), shot(4, not)];
    expect(l.map((s) => shotState(s, l, { drawing: true }).state)).toEqual(["ready", "drawing", "next", "next"]);
    expect(l.map((s) => shotState(s, l, {}).state)).toEqual(["ready", "missing", "missing", "missing"]);
    expect(shotState(shot(1, { usable: false }), l, {}).state).toBe("useless");
    expect(shotState(shot(1), l, { picked: 1 })).toEqual({ state: "picked", mark: "Waits in line", say: null });
    // after a build that was stopped or failed
    expect(shotState(shot(1, { tried: true }), l, {})).toEqual({ state: "ready", mark: "Tried", say: "Build it again" });
  });
  test("each says its flaws, only the good ones can be pressed, and none is yellow", () => {
    const h = renderToStaticMarkup(
      <PickDrawing shots={[shot(1), shot(2, { flaws: ["the left and right views do not match"] }), shot(3, { usable: false }), shot(4)]} onPick={noop} onMore={noop} onStop={noop} />,
    );
    expect(h).toContain(`aria-label="Drawing 2. the left and right views do not match. Build this one"`);
    expect(count(h, `data-state="ready"`)).toBe(3);
    expect(count(h, " disabled=")).toBe(1);
    expect(h).toContain("Draw 4 more");
    expect(h).not.toContain(`data-variant="primary"`);
  });
  test("while they are drawn, the step line's Stop is the only one; a stopped one says what Start again does", () => {
    const drawing = renderToStaticMarkup(<PickDrawing shots={[shot(1, not)]} drawing onPick={noop} />);
    expect(drawing).not.toContain("Stop");
    const t = { say: "You stopped it.", hint: null, again: "same" as const, get_claude: false, details: null };
    const stopped = renderToStaticMarkup(<PickDrawing shots={[shot(1)]} onPick={noop} onMore={noop} trouble={<Trouble under stopped trouble={t} onAgain={noop} />} />);
    expect(stopped).toContain("Start again");
    expect(stopped).toContain("Draw 4 more");
    // the row stands where the step line stood, so no drawing moves when the last is done
    expect(stopped.indexOf("pkd-head")).toBeLessThan(stopped.indexOf("pkd-list"));
    expect(drawing).not.toContain("pkd-head");
  });
  test("the one that waits in line says so beside its name and keeps the keyboard's place", () => {
    const h = renderToStaticMarkup(<PickDrawing shots={[shot(1), shot(2, { flaws: ["the views' colours disagree"] })]} picked={2} onPick={noop} onStop={noop} />);
    expect(h).toContain(`aria-label="Drawing 2. Waits in line. the views&#x27; colours disagree"`);
    expect(h).toContain(`aria-disabled="true"`);
    expect(count(h, " disabled=")).toBe(0);
    expect(h).not.toContain("Draw 4 more");
  });
  test("the words elsewhere: the versions list, the set, the line", () => {
    expect(stateWord({ state: "waiting_for_pick" })).toBe("Pick a drawing");
    expect(unfinished({ state: "waiting_for_pick" })).toBe(true);
    const p = { state: "waiting_for_pick", latest: 1, accepted: null, to_judge: null, making: false, to_pick: { n: 1, drawings: 4 } } as unknown as SetPiece;
    expect(pieceStand(p)).toMatchObject({ words: "Pick a drawing · Version 1", needs: true, now: 1 });
    expect(pieceStand(p, true).words).toBe("Waiting in line");
    expect(SAMPLE_PICKS.map(waitingWords)).toEqual(["New asset, 4 drawings to pick from", "Version 1 from drawing 3", "4 more drawings for Version 1"]);
  });
  test("the versions list stops asking once the pick waits in line", () => {
    const v = { n: 1, state: "waiting_for_pick", made: null, started: null, why: { kind: "first", text: "", by: "you" }, pins: [] } as unknown as Version;
    const list = (picked?: Record<number, number>) => renderToStaticMarkup(<VersionsColumn versions={[v]} thumbs={{}} before={null} now={1} onPut={noop} picked={picked} />);
    expect(list()).toContain("Pick a drawing");
    expect(list({ 1: 2 })).toContain("Drawing 2 waits in line");
    expect(list({ 1: 2 })).not.toContain("Pick a drawing");
    const stopped = renderToStaticMarkup(<VersionsColumn versions={[{ ...v, state: "stopped" }]} thumbs={{ 1: null }} before={null} now={1} onPut={noop} picked={{ 1: 2 }} />);
    expect(stopped).toContain("Drawing 2 waits in line");
    expect(stopped).not.toContain("No model");
  });
  test("a drawing with nothing wrong has no flaw lines, and the Sheets tab still says so", () => {
    expect(flawLines({ consistent: true, notes: ["shadow"] })).toEqual([]);
    expect(sheetLines({ consistent: true })).toEqual(["four views agree"]);
    expect(pickLines({ flaws: ["side"], left_out: [{ id: "left", flaws: ["side"] }] })).toEqual(["left view is not used: the left and right views do not match"]);
    expect(pickLines({ flaws: ["angle:right", "colour"], left_out: [{ id: "right", flaws: ["angle:right", "touch:right"] }] })).toEqual([
      "right view is not used: drawn at an angle, not straight from the side, runs into the view beside it",
      "the views' colours disagree",
    ]);
    expect(flawLines({ flaws: ["side"], mirrored: "left", sides_face: "right" })).toEqual(["the left and right views do not match", "left view is the right one mirrored"]);
  });
});
