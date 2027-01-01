// The Light Table parts: camera sync, words, the decision bar's rules, and the one-yellow-button rule.
import { afterAll, beforeAll, describe, expect, setSystemTime, test } from "bun:test";
import { renderToStaticMarkup } from "react-dom/server";
import type { SetPiece } from "../api/contract";
import { SAMPLE_CHECK_ITEMS, SAMPLE_LINE, SAMPLE_PIECES, SAMPLE_SHOW, SAMPLE_STEPS, SAMPLE_TROUBLE, SAMPLE_EDITED, SAMPLE_EDITING, SAMPLE_VERSIONS, SAMPLE_VERSIONS_RUNNING, SAMPLE_WENT_BACK } from "../api/samples";
import { MakeLine } from "./make-line/MakeLine";
import { Trouble } from "./trouble/Trouble";
import type { Version } from "../api/contract";
import { Checks } from "./checks/Checks";
import { canAccept, canMake, inTheSet, isTyping, lineSays, makeLabel, noFiles } from "./decision-bar/decision";
import { DecisionBar } from "./decision-bar/DecisionBar";
import { labelsChanged } from "./lineup/layout";
import { madeSize, NEW_ASSET_SIZE, pickedSize, SIZES, sizeChoices } from "./size-picker/sizes";
import { stepStates } from "./step-line/steps";
import { MakingTile } from "./sheet-tile/SheetTile";
import { StepLine } from "./step-line/StepLine";
import { MessageLine, ShowLine } from "./message-line/MessageLine";
import { statusLine, showLine } from "./top-bar/top";
import { TopBar } from "./top-bar/TopBar";
import { applyGesture, cameraPosition, type CameraState, framed, keyDirection, orbitBy, panBy, scissorFor, zoomBy } from "./twin-view/camera";
import { Facts, TwinView, type TwinSide } from "./twin-view/TwinView";
import { VersionsColumn } from "./versions-column/VersionsColumn";
import { shadedLabel, tickKind } from "./view-controls/ticks";
import { ViewControls } from "./view-controls/ViewControls";
import { assetWords, checksCount, checksToRead, checksWord, deg, dropKind, makePin, newestFirst, pieceOrder, pieceStand, pinLabel, rowTime, startsWhen, stateWord, time12, waitingName, waitingWords, soFar, span } from "./words";

const noop = () => undefined;
const cam: CameraState = { az: 30, el: 15, dist: 3, target: [0, 0.5, 0] };
const limits = { min: 1, max: 10 };

describe("shared camera", () => {
  test("a gesture moves the one camera the same whichever tile it came from", () => {
    // both tiles are the same size; the stage hands each tile's gesture to one state
    const fromLeft = applyGesture(cam, { kind: "orbit", dx: 40, dy: -10 }, 400, limits);
    const fromRight = applyGesture(cam, { kind: "orbit", dx: 40, dy: -10 }, 400, limits);
    expect(fromLeft).toEqual(fromRight);
    expect(fromLeft.az).not.toBe(cam.az);
    // then a pan from the other tile continues from the shared state
    const panned = applyGesture(fromLeft, { kind: "pan", dx: 10, dy: 0 }, 400, limits);
    expect(panned.az).toBe(fromLeft.az);
    expect(panned.target).not.toEqual(fromLeft.target);
  });
  test("orbit: half a turn per tile height, elevation kept off the poles", () => {
    expect(orbitBy(cam, 400, 0, 400).az).toBeCloseTo(-150);
    expect(orbitBy(cam, 0, 10000, 400).el).toBe(85);
    expect(orbitBy(cam, 0, -10000, 400).el).toBe(-60);
  });
  test("zoom stays inside the PSX viewport's limits", () => {
    expect(zoomBy(cam, -100000, limits).dist).toBe(1);
    expect(zoomBy(cam, 100000, limits).dist).toBe(10);
    expect(zoomBy(cam, -100, limits).dist).toBeLessThan(3);
  });
  test("framing: never inside the bounding sphere, out to four framings", () => {
    const f = framed([0, 1, 0], 2, 1.2);
    expect(f.limits.min).toBe(2);
    expect(f.limits.max).toBeCloseTo(f.cam.dist * 4);
    expect(f.cam.dist).toBeGreaterThan(2);
  });
  test("pan moves the target sideways in screen space, camera keeps its distance", () => {
    const front: CameraState = { az: 0, el: 0, dist: 5, target: [0, 0, 0] };
    const p = panBy(front, 100, 0, 400);
    expect(p.target[0]).toBeLessThan(0);
    expect(p.target[1]).toBeCloseTo(0);
    expect(p.target[2]).toBeCloseTo(0);
    const pos = cameraPosition(front);
    expect(pos[2]).toBeCloseTo(5);
  });
  test("key light sweeps round at a fixed height", () => {
    const a = keyDirection(0);
    const b = keyDirection(90);
    expect(a[1]).toBeCloseTo(b[1]);
    expect(a[2]).toBeGreaterThan(0.5);
    expect(b[0]).toBeGreaterThan(0.5);
  });
  test("scissor counts from the canvas's bottom edge", () => {
    const canvas = { left: 100, top: 50, height: 500 };
    expect(scissorFor({ left: 110, top: 80, width: 300, height: 400 }, canvas)).toEqual({ x: 10, y: 70, w: 300, h: 400 });
  });
  test("the twin view draws two labelled tiles with the count under each", () => {
    const h = renderToStaticMarkup(
      <TwinView before={{ role: "before", label: "Version 4", glb: null }} now={{ role: "now", label: "Version 5", glb: null, empty: "Making · cut to budget" }} light={72} turn={0} shade={{ look: "colour", wire: false, normals: false }} />,
    );
    expect(h.match(/class="twv-label"/g)?.length).toBe(2);
    expect(h).toContain("Before · </span><span class=\"twv-label\">Version 4<");
    expect(h).toContain("Making · cut to budget");
    expect(h.match(/class="twv-tris mono"/g)?.length).toBe(2);
  });
  test("a tile's action sits in its heading, beside the label", () => {
    const h = renderToStaticMarkup(
      <TwinView before={{ role: "before", label: "Version 4", glb: null, action: <button type="button">Go back to Version 4</button> }} now={{ role: "now", label: "Version 5", glb: null }} light={72} turn={0} shade={{ look: "colour", wire: false, normals: false }} />,
    );
    expect(h).toContain('<figcaption class="twv-head"><span class="twv-title mono"><span class="twv-side">Before · </span><span class="twv-label">Version 4</span></span><button type="button">Go back to Version 4</button></figcaption>');
  });
});

describe("words", () => {
  test("12-hour time from a local date", () => {
    expect(time12(new Date(2026, 11, 13, 16, 18))).toBe("4:18 PM");
    expect(time12(new Date(2026, 11, 13, 0, 5))).toBe("12:05 AM");
    expect(time12(new Date(2026, 11, 13, 12, 0))).toBe("12:00 PM");
    expect(time12(new Date(2026, 11, 13, 9, 7).toISOString())).toBe("9:07 AM");
  });
  test("pins and the sliders share one label", () => {
    expect(pinLabel(72, 105)).toBe("Light 72° · turn 105°");
    expect(pinLabel(-10, 360)).toBe("Light 350° · turn 0°");
    expect(makePin(72.4, 105)).toEqual({ light_deg: 72, turn_deg: 105, label: "Light 72° · turn 105°" });
    expect(deg(400)).toBe("40°");
  });
  test("a row's time and state", () => {
    const [v1, , v3, , v5] = SAMPLE_VERSIONS as [Version, Version, Version, Version, Version];
    const today = new Date(2026, 11, 13, 20, 0);
    expect(rowTime(v1, today)).toEqual({ day: null, time: "1:02 PM" });
    // the day too, once it is not today's; the year, once it is not this one
    expect(rowTime(v1, new Date(2026, 11, 14, 0, 1))).toEqual({ day: "Dec 13", time: "1:02 PM" });
    expect(rowTime(v1, new Date(2027, 0, 2))).toEqual({ day: "Dec 13, 2026", time: "1:02 PM" });
    expect([stateWord(v1), stateWord(v3), stateWord(v5), stateWord(SAMPLE_VERSIONS_RUNNING[4]!)]).toEqual([null, "Failed", "Needs Claude Code", "Making"]);
    // one that never finished says when it started
    expect(rowTime({ ...v3, made: null, started: new Date(2026, 11, 13, 9, 7).toISOString() }, today).time).toBe("9:07 AM");
    expect(rowTime({ ...v3, made: null })).toEqual({ day: null, time: "" });
    // a note being read is not a note nobody can read
    expect(stateWord({ ...v5, trouble: null })).toBe("Reading your note");
    expect(stateWord({ state: "waiting_for_agent", trouble: { ...SAMPLE_TROUBLE.claude, get_claude: false } })).toBe("Not started");
  });
  test("checks: passed unless one failed, and a version that never finished did not pass", () => {
    expect(checksWord({ ok: 46, warn: 0, fail: 0 }, "done")).toBe("Checks passed");
    expect(checksWord({ ok: 97, warn: 3, fail: 0 }, "done")).toBe("Checks passed");
    expect(checksWord({ ok: 44, warn: 1, fail: 1 }, "done")).toBe("1 check failed");
    expect(checksWord({ ok: 44, warn: 1, fail: 2 }, "failed")).toBe("2 checks failed");
    for (const s of ["stopped", "running", "failed"] as const) expect(checksWord({ ok: 1, warn: 2, fail: 0 }, s)).toBe("Checks so far");
    expect(checksWord(null, "done")).toBeNull();
    expect(checksWord({ ok: 0, warn: 0, fail: 0 }, "running")).toBeNull();
    expect(checksCount({ ok: 97, warn: 3, fail: 0 })).toBe("97 ok · 3 warnings · 0 failed");
    expect([checksToRead({ ok: 46, warn: 0, fail: 0 }), checksToRead({ ok: 45, warn: 1, fail: 0 }), checksToRead(null)]).toEqual([false, true, false]);
  });
  test("an asset's folder name as words", () => {
    expect(assetWords("an-old-wooden-milk-churn-cart")).toBe("An old wooden milk churn cart");
    expect(assetWords("hen")).toBe("Hen");
    expect(assetWords("hen_source-2")).toBe("Hen source 2");
    expect(assetWords("--")).toBe("--");
  });
  test("newest first, the app never says take", () => {
    expect(newestFirst(SAMPLE_VERSIONS).map((v) => v.n)).toEqual([5, 4, 3, 2, 1]);
    const h = renderToStaticMarkup(<VersionsColumn thumbs={{}} versions={SAMPLE_VERSIONS} before={4} now={5} onPut={noop} />);
    expect(h.toLowerCase()).not.toMatch(/\btakes?\b/);
  });
  test("what was dropped on Make", () => {
    expect(dropKind("hen_source.GLB")).toBe("model");
    expect(dropKind("photo.jpeg")).toBe("picture");
    expect(dropKind("notes.txt")).toBe("other");
  });
  test("lineup words", () => {
    const [barrel, crate, lamp] = SAMPLE_PIECES as [SetPiece, SetPiece, SetPiece];
    const words = (p: SetPiece, inLine = false) => pieceStand(p, inLine).words;
    expect(words(barrel)).toBe("Version 3 · accepted");
    expect(words(crate)).toBe("Making · painting");
    expect(pieceStand(lamp)).toEqual({ words: "Ready to judge · Version 1", needs: true, before: null, now: 1 });
    // a finished version to judge, even under a newer failed one: it opens on that one, against the accepted
    const failed = { n: 6, say: "x", closed: false };
    expect(pieceStand({ ...barrel, latest: 6, state: "failed", accepted: 1, to_judge: 3, failed })).toMatchObject({ words: "Ready to judge · Version 3", before: 1, now: 3 });
    // a failure under an accepted version still waits, unless the answer to it waits in line
    const f = { ...barrel, latest: 6, state: "failed" as const, failed };
    expect(pieceStand(f)).toMatchObject({ words: "Version 6 failed", needs: true, bad: true, now: 6 });
    expect(words({ ...f, failed: { ...failed, closed: true } })).toBe("Version 6 was cut off");
    expect(pieceStand(f, true)).toMatchObject({ words: "Waiting in line", needs: false });
    expect(words({ ...barrel, latest: 4, state: "waiting_for_agent", waiting: [4] })).toBe("Version 4 not started");
    // he went back to one: nothing waits
    expect(words({ ...lamp, latest: 3, to_judge: null })).toBe("Version 3 · not accepted");
    expect(words({ ...lamp, latest: 3, to_judge: null, state: "stopped" })).toBe("Version 3 stopped");
  });
  test("a set lists what waits on the person first, then what is being made, then by name", () => {
    const p = (name: string, needs = false, making = false) => ({ name, making, stand: { words: "", needs, before: null, now: null } });
    const l = [p("Hen 10"), p("Hen 2"), p("Gate", false, true), p("Wagon", true), p("An old cart")];
    expect(pieceOrder(l).map((x) => x.name)).toEqual(["Wagon", "Gate", "An old cart", "Hen 2", "Hen 10"]);
    expect(labelsChanged([10, 20], [10.2, 20])).toBe(false);
    expect(labelsChanged([10, 20], [11, 20])).toBe(true);
  });
  test("top bar lines", () => {
    expect(showLine(SAMPLE_SHOW)).toBe("Pipeline Lead wants to show you Hen, Version 4 against 5");
    expect(statusLine("hen", 5, "Bake maps", 134)).toBe("Hen · Version 5 · bake maps · 2:14");
  });
  test("how long a part has run, and what it took before: never a time left", () => {
    expect([span(45.9), span(252), span(3900), span(-3)]).toEqual(["45 s", "4 min 12 s", "1 h 5 min", "0 s"]);
    const at = 1_797_457_264.3;
    expect(soFar(at, null, (at + 252) * 1000)).toBe("4 min 12 s so far");
    expect(soFar(at, [739, 1092], (at + 252) * 1000)).toBe("4 min 12 s so far, usually 12 to 18 min");
    expect(soFar(at, [28, 33], (at + 5) * 1000)).toBe("5 s so far, usually 28 to 33 s");
    expect(soFar(at, [290, 310], (at + 5) * 1000)).toBe("5 s so far, usually about 5 min");
    const h = renderToStaticMarkup(<MakingTile doing="Cutting out drawing 2 of 4" label="Building it in 3D" started={Date.now() / 1000 - 90} why="The bar stands still until this drawing is done." />);
    expect(h).toContain('aria-label="Building it in 3D"');
    expect(h.replace(/<[^>]+>/g, "|")).toMatch(/Cutting out drawing 2 of 4\|+1 min 30 s so far\|+The bar stands still until this drawing is done\./);
  });
  test("step line and ticks", () => {
    expect(stepStates(4, 2)).toEqual(["done", "done", "now", "todo"]);
    const h = renderToStaticMarkup(<StepLine n={1} steps={SAMPLE_STEPS} done={2} value={0.4567} long state="running" onStop={noop} />);
    expect(h).toContain('aria-valuenow="45.7"');
    expect(h.replace(/<[^>]+>/g, "")).toContain("Can take over an hour. You can leave it running.");
    expect(renderToStaticMarkup(<StepLine n={1} steps={SAMPLE_STEPS} done={2} value={0.4} state="running" onStop={noop} />)).not.toContain("hour");
    expect(tickKind(0, 0)).toBe("major on");
    expect(tickKind(1, 0)).toBe("minor off");
    expect(shadedLabel(true, true)).toBe("Shaded · Wire, Normals");
  });
});

describe("twin view tiles", () => {
  const tiles = (before: Partial<TwinSide>) =>
    renderToStaticMarkup(<TwinView before={{ role: "before", label: "Version 3", glb: null, ...before }} now={{ role: "now", label: "Version 4", glb: null }} light={72} turn={0} shade={{ look: "colour", wire: false, normals: false }} />);
  test("a failed version with no model says what happened and what to press, in its tile", () => {
    const h = tiles({ state: "failed", bad: true, content: <Trouble trouble={SAMPLE_TROUBLE.flat} onAgain={noop} /> });
    expect(h).toContain('data-bad="true"> · failed</span>');
    expect(h).toContain("The 3D shape came out flat, like a card.");
    expect(h).toMatch(/<button[^>]*>Try again</);
    // the tools' words only once Details is opened
    expect(h).not.toContain("[source]");
    expect(h).toContain("Details");
  });
  test("a failed version with a model says why under it", () => {
    const h = tiles({ glb: new ArrayBuffer(0), state: "failed", bad: true, under: <Trouble trouble={SAMPLE_TROUBLE.none} onAgain={noop} under /> });
    expect(h).toMatch(/class="twv-foot">.*?did not pass Pipeline&#x27;s checks/);
    // making it again as it is could not help: no button, and the words say so
    expect(h).not.toMatch(/Try again</);
    expect(h).toContain('aria-label="Version 3, before: PSX preview"');
  });
});

describe("trouble", () => {
  const t = (p: Partial<Parameters<typeof Trouble>[0]>) => renderToStaticMarkup(<Trouble trouble={SAMPLE_TROUBLE.flat} onAgain={noop} {...p} />);
  test("no Claude Code: the way to get it, and Try again", () => {
    const h = t({ trouble: SAMPLE_TROUBLE.claude });
    expect(h.match(/<button[^>]*>([^<]*)</g)?.map((b) => b.replace(/.*>(.*)</, "$1"))).toEqual(["Get Claude Code", "Try again"]);
  });
  test("a broken 3D shape: Try again, and the hint says the drawing is kept", () => {
    const h = t({ trouble: SAMPLE_TROUBLE.hole });
    expect(h).toContain(">Try again<");
    expect(h).toContain("Try again keeps the drawing and builds the 3D shape again.");
  });
  test("a stopped one starts again; one whose Try again waits in line has no second button", () => {
    expect(t({ trouble: SAMPLE_TROUBLE.stopped, stopped: true })).toContain(">Start again<");
    const h = t({ inLine: true });
    expect(h).toContain("Waiting in line");
    expect(h).not.toContain("Try again<");
  });
});

describe("makes in line", () => {
  test("what each one is, in words", () => {
    expect(SAMPLE_LINE.map(waitingName)).toEqual(["Hen", "a tin milk churn with a dented lid", "Crate"]);
    expect(SAMPLE_LINE.map(waitingWords)).toEqual(["“comb looks flat under the lantern”", "New asset", "New version at 1024 px"]);
    expect(waitingWords({ ...SAMPLE_LINE[2]!, size: null, again: 7 })).toBe("Version 7 again");
    expect(startsWhen("Hen", [])).toBe("It starts when Hen is done.");
    expect(startsWhen("Hen", ["Crate", "Lamp"])).toBe("It starts when Hen, Crate and Lamp are done.");
    expect(startsWhen("Hen", ["a tin milk churn with a very long description that keeps on going"])).toBe("It starts when Hen and a tin milk churn with a very long… are done.");
    expect(startsWhen("Hen", ["a", "b", "c"])).toBe("It starts when Hen, a and 2 more are done.");
  });
  test("a count beside the running make; nothing while nothing waits", () => {
    const h = (l: typeof SAMPLE_LINE) => renderToStaticMarkup(<MakeLine waiting={l} onRemove={noop} onStart={noop} onGo={noop} />);
    expect(h(SAMPLE_LINE)).toContain("3 waiting");
    expect(h([])).toBe("");
  });
});

describe("triangles and texture size under the pictures", () => {
  const facts = (mine: [number, number | null], other: [number | null, number | null]) =>
    renderToStaticMarkup(<Facts mine={{ tris: mine[0], px: mine[1], loading: false }} other={{ tris: other[0], px: other[1], loading: false }} />).replace(/<\/?(p|span)[^>]*>/g, "");
  test("what differs is in bold, on its own", () => {
    expect(facts([2000, 512], [2000, 512])).toBe("2,000 triangles · 512 px");
    expect(facts([1106, 256], [1106, 512])).toBe("1,106 triangles · <b>256 px</b>");
    expect(facts([1107, 512], [2000, 512])).toBe("<b>1,107 triangles</b> · 512 px");
  });
  test("a grey cut has no texture; next to nothing, nothing is bold", () => {
    expect(facts([1106, null], [2000, 512])).toBe("<b>1,106 triangles</b>");
    expect(facts([1106, 512], [null, null])).toBe("1,106 triangles · 512 px");
  });
});

describe("versions column", () => {
  // the samples are of 2026: in another year each row says its year too
  beforeAll(() => void setSystemTime(new Date("2026-12-20T12:00:00Z")));
  afterAll(() => void setSystemTime());
  test("a listbox inside a nav called Versions; the before is the selected, focusable option", () => {
    const h = renderToStaticMarkup(<VersionsColumn thumbs={{}} versions={SAMPLE_VERSIONS} before={2} now={5} onPut={noop} />);
    expect(h).toContain('<nav class="vcol" aria-label="Versions"');
    expect(h).toContain('role="listbox"');
    const selected = h.match(/<div[^>]*role="option"[^>]*aria-selected="true"[^>]*>/g) ?? [];
    expect(selected.length).toBe(1);
    expect(selected[0]).toContain('tabindex="0"');
    expect(selected[0]).toContain("option-2");
    // both shown rows are marked, and say their side; the switch itself is the pointer's only
    expect(h.match(/data-shown="(before|now)"/g)).toEqual(['data-shown="now"', 'data-shown="before"']);
    expect(h.match(/class="vcol-side">(Before|Now)</g)).toEqual(['class="vcol-side">Now<', 'class="vcol-side">Before<']);
    expect(h.match(/class="vcol-put mono" aria-hidden="true"/g)?.length).toBe(5);
    // one version alone has no side to change
    expect(renderToStaticMarkup(<VersionsColumn thumbs={{}} versions={SAMPLE_VERSIONS.slice(0, 1)} before={null} now={1} onPut={noop} />)).not.toContain("vcol-put");
  });
  test("a version made by going back says so, with a mark; the others stay", () => {
    const h = renderToStaticMarkup(<VersionsColumn thumbs={{}} versions={[...SAMPLE_VERSIONS, SAMPLE_WENT_BACK]} before={5} now={6} onPut={noop} />);
    expect(h.match(/role="option"/g)?.length).toBe(6);
    expect(h.match(/class="vcol-back"/g)?.length).toBe(1);
    expect(h).toMatch(/class="vcol-back"><svg[^>]*aria-hidden="true".*?<\/svg><span>Went back to <span[^>]*>Version 2</);
    // no buttons inside the rows
    expect(h.slice(h.indexOf('role="listbox"'))).not.toContain("<button");
  });
  test("an AI editing it: one row on top, outside the list, with its last change and Stop (D36)", () => {
    const h = renderToStaticMarkup(
      <VersionsColumn thumbs={{}} versions={SAMPLE_VERSIONS} before={4} now={5} onPut={noop} editing={[{ session: SAMPLE_EDITING, picture: "data:look", onStop: noop }]} />,
    );
    const top = h.slice(0, h.indexOf('role="listbox"'));
    expect(top).toContain("Claude Code is editing from Version 5");
    expect(top).toContain("cut lower_jaw free; 0 open edges, 60 triangles added");
    expect(top).toMatch(/<img src="data:look" alt="Claude Code&#x27;s newest look at it"/);
    expect(top.match(/<button[^>]*>Stop<\/button>/g)?.length).toBe(1);
    // still five versions to pick from, and no button inside them
    expect(h.match(/role="option"/g)?.length).toBe(5);
    expect(h.slice(h.indexOf('role="listbox"'))).not.toContain("<button");
    const stopping = renderToStaticMarkup(<VersionsColumn thumbs={{}} versions={SAMPLE_VERSIONS} before={4} now={5} onPut={noop} editing={[{ session: { ...SAMPLE_EDITING, last: null }, picture: null, stopping: true, onStop: noop }]} />);
    expect(stopping).toContain("Stopping");
    expect(stopping).toContain("Looking at it");
  });
  test("a version an AI saved says who edited it from which version", () => {
    const h = renderToStaticMarkup(<VersionsColumn thumbs={{}} versions={[...SAMPLE_VERSIONS, SAMPLE_EDITED]} before={5} now={6} onPut={noop} />);
    expect(h.match(/class="vcol-edited">[^<]*</g)).toEqual(['class="vcol-edited">Edited from Version 5 by Claude Code<']);
  });
  test("a row holds its picture and short marks; notes, settings and messages stay off it", () => {
    const h = renderToStaticMarkup(<VersionsColumn versions={SAMPLE_VERSIONS_RUNNING} thumbs={{ 1: "data:a", 2: "data:b", 3: null }} before={2} now={4} onPut={noop} />);
    const rows = h.split('<div class="vcol-row"').slice(1).map((r) => r.slice(r.indexOf(">") + 1).split("</span></div>")[0]!);
    const words = rows.map((r) => r.replace(/<svg.*?<\/svg>/g, "").replace(/<span class="vcol-put.*?<\/span><\/span>/g, "").replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim());
    // newest first; the name is first in each row, so typing finds it
    expect(words).toEqual(["Version 5 Making", "Version 4 Dec 13 4:18 PM Now loading", "Version 3 Dec 13 3:12 PM Failed No model", "Version 2 Dec 13 1:40 PM Accepted Before", "Version 1 Dec 13 1:02 PM"]);
    // the pictures say nothing the row does not say already
    expect(h.match(/<img[^>]*>/g)).toEqual(['<img src="data:b" alt="" draggable="false"/>', '<img src="data:a" alt="" draggable="false"/>']);
    // a failed version that has a model says so beside it, once
    const f = renderToStaticMarkup(<VersionsColumn versions={[SAMPLE_VERSIONS[2]!]} thumbs={{ 3: "data:c" }} before={null} now={3} onPut={noop} />);
    expect(f.match(/Failed/g)?.length).toBe(1);
    expect(f).not.toContain("No model");
  });
});

const bar = (note: string, extra: Partial<Parameters<typeof DecisionBar>[0]> = {}) =>
  renderToStaticMarkup(
    <DecisionBar size={512} picked={null} onPick={noop} now={4} nowState="done" nowAccepted={false} next={6} note={note} onNoteChange={noop} pins={[]} onPinsChange={noop} pinNow={() => makePin(72, 105)} onMake={noop} onAccept={noop} onUndoAccept={noop} files={null} {...extra} />,
  );
const makeButton = (h: string) => h.match(/<button[^>]*class="btn dcb-make"[^>]*>/)?.[0] ?? "";
/** What the texture size button says. */
const said = (h: string) => (h.match(/<button[^>]*dcb-size[^>]*>(.*?)<svg/)?.[1] ?? "").replace(/<[^>]*>/g, "");

describe("decision bar", () => {
  test("Make is off while the note is empty, on once it has words", () => {
    expect(makeButton(bar(""))).toContain("disabled");
    expect(makeButton(bar("   "))).toContain("disabled");
    expect(makeButton(bar("tail tip missing"))).not.toContain("disabled");
    expect(bar("x")).toContain("Make Version 6 from this note");
  });
  test("the note names the version it is about", () => {
    expect(bar("")).toContain('placeholder="What&#x27;s still wrong with Version 4?"');
  });
  test("while a make runs, Make puts the next one in line and says what it waits for", () => {
    const h = bar("tail", { running: "Old cart" });
    expect(makeButton(h)).not.toContain("disabled");
    expect(h).toContain("Makes run one at a time. It starts when Old cart is done.");
    expect(makeButton(h)).toContain("aria-describedby");
    expect(lineSays("", 1024, "Old cart", ["Hen"], [])).toBe("Makes run one at a time. It starts when Old cart and Hen are done.");
    expect(lineSays("", null, "Old cart", [], [])).toBeNull();
    expect(lineSays("tail", null, null, [], [])).toBeNull();
    expect(canMake("tail")).toBe(true);
    // a note that was sent can still be read while it waits
    expect(bar("", { running: "Old cart", sent: ["“rounder wheels”"] })).toContain("Waiting in line: “rounder wheels”");
  });
  test("another texture size makes the next version with no note", () => {
    const h = bar("", { picked: 1024 });
    expect(makeButton(h)).not.toContain("disabled");
    expect(h).toContain("Make Version 6 at 1024 px");
    expect(said(h)).toBe("Texture 1024 px");
    expect(makeLabel(6, "comb flat", 1024)).toBe("Make Version 6 from this note");
    expect(said(bar(""))).toBe("Texture 512 px");
    expect(bar("")).toContain('aria-label="Texture size for Version 6"');
  });
  test("Accept is for a finished version not yet accepted", () => {
    expect(canAccept("done", false)).toBe(true);
    expect(canAccept("running", false)).toBe(false);
    expect(canAccept("done", true)).toBe(false);
    expect(bar("")).toContain("Accept Version 4");
  });
  test("once accepted: a plain Undo beside the spent Accept, and only then", () => {
    expect(bar("")).not.toContain("Undo");
    const h = bar("", { nowAccepted: true });
    expect(h).toContain("Version 4 accepted");
    const undo = h.match(/<button[^>]*dcb-undo[^>]*>/)?.[0] ?? "";
    expect(undo).toContain('aria-label="Undo accepting Version 4"');
    expect(undo).toContain('data-variant="raised"');
    expect(undo).not.toContain("disabled");
  });
  test("typing: the focused field holds words", () => {
    expect(isTyping(true, "tail")).toBe(true);
    expect(isTyping(true, " ")).toBe(false);
    expect(isTyping(false, "tail")).toBe(false);
  });
  test("the line says what Accept did, and where the files stand", () => {
    expect(inTheSet("farm", 8, null)).toEqual({ words: "Accept puts it in the farm set", there: false });
    expect(inTheSet("farm", 8, 6).words).toBe("Accept puts it in the farm set");
    expect(inTheSet("farm", 8, 8)).toEqual({ words: "In the farm set", there: true });
    // the set holds the newest accepted one: accepting an older one does not put it there
    expect(inTheSet("farm", 6, 8)).toEqual({ words: "Version 8 is in the farm set", there: false });
    expect(inTheSet("My set 2", 1, 1).words).toBe("In My set 2");
    expect(noFiles("running")).toBe("Game files are written when the version finishes");
    expect(noFiles("failed")).toBe("No game files: this version did not finish");
    expect(noFiles("done")).toBe("This version has no game files");
    // an edited version's files are written after it is saved (D52): the line says so, then the core's words if that failed
    expect(noFiles("done", "Writing the game files")).toBe("Writing the game files");
    expect(noFiles("running", "Writing the game files")).toBe("Game files are written when the version finishes");
  });
  test("a button for each engine that has files, and no Roblox note until it is pressed", () => {
    const files = { n: 4, at: null, after: { roblox: "After import, set ResampleMode to Pixelated." }, onOpen: async () => null };
    const h = bar("", { nowAccepted: true, set: { name: "farm", standing: 4 }, files: { ...files, engines: ["sbox", "unreal", "roblox"] } });
    const said = h.slice(h.indexOf("dcb-under")).replace(/<[^>]*>/g, " ").replace(/\s+/g, " ");
    expect(said).toContain("In the farm set · Game files for s&amp;box Unreal Roblox All files");
    expect(h).not.toContain("ResampleMode");
    expect(bar("", { files: { ...files, engines: ["roblox"] } })).not.toContain("Unreal");
  });
});

describe("texture size (D28)", () => {
  test("four sizes, 512 for a new asset; a version at another size still shows its own", () => {
    expect(SIZES).toEqual([128, 256, 512, 1024]);
    expect(NEW_ASSET_SIZE).toBe(512);
    expect(sizeChoices(512)).toEqual(SIZES);
    expect(sizeChoices(2048)).toEqual([128, 256, 512, 1024, 2048]);
    expect(said(bar("", { size: 2048 }))).toBe("Texture 2048 px");
  });
  test("a version made before sizes were named ran at 256; unread settings say nothing yet", () => {
    expect(madeSize({ size: 1024 })).toBe(1024);
    expect(madeSize({ faces: 900 })).toBe(256);
    expect(madeSize(undefined)).toBe(null);
  });
  test("a pick is for the version it was made on, and its own size again is no pick", () => {
    expect(pickedSize({ n: 6, size: 1024 }, 6, 512)).toBe(1024);
    expect(pickedSize({ n: 6, size: 512 }, 6, 512)).toBe(null);
    expect(pickedSize({ n: 6, size: 1024 }, 7, 512)).toBe(null);
    expect(pickedSize({ n: 6, size: 1024 }, 6, null)).toBe(null);
    expect(pickedSize(null, 6, 512)).toBe(null);
  });
});

describe("one yellow button", () => {
  test("the whole light table shows exactly one accent button, and it is Accept", () => {
    const h = renderToStaticMarkup(
      <div>
        <TopBar make={{ words: "", onWordsChange: noop, file: null, onRemoveFile: noop, onPick: noop, size: 512, onSizeChange: noop, four: false, onFourChange: noop, onMake: noop }} set={{ name: "farm", path: "/sets/app/farm", sets: [], onGo: noop, onNew: noop, onFolder: noop }} assetName="hen" status={{ name: "Hen", line: "Hen · Version 5", onOpen: noop }} needs={[{ id: "a", text: "x" }]} onNeed={noop} onSettings={noop} />
        <ShowLine text={showLine(SAMPLE_SHOW)} onShowMe={noop} onDismiss={noop} />
        <MessageLine message={{ kind: "refused", text: "x", action: { label: "Open Settings", onClick: noop } }} onClose={noop} />
        <VersionsColumn thumbs={{}} versions={SAMPLE_VERSIONS_RUNNING} before={2} now={4} onPut={noop} />
        <StepLine n={5} steps={SAMPLE_STEPS} done={2} value={0.3} state="running" onStop={noop} />
        <Trouble trouble={SAMPLE_TROUBLE.claude} onAgain={noop} />
        <MakeLine waiting={SAMPLE_LINE} onRemove={noop} onStart={noop} onGo={noop} />
        <TwinView before={{ role: "before", label: "Version 2", glb: null }} now={{ role: "now", label: "Version 4", glb: null }} light={72} turn={0} shade={{ look: "colour", wire: false, normals: false }} />
        <Checks checks={SAMPLE_VERSIONS[0]!.checks} state="done" items={SAMPLE_CHECK_ITEMS} />
        <ViewControls light={72} turn={0} onLightChange={noop} onTurnChange={noop} look="colour" onLookChange={noop} wire={false} normals={false} onWireChange={noop} onNormalsChange={noop} />
      </div>,
    );
    const full = h + bar("tail tip missing");
    const primaries = full.match(/<button[^>]*data-variant="primary"[^>]*>[^<]*/g) ?? [];
    expect(primaries.length).toBe(1);
    expect(primaries[0]).toContain("Accept Version 4");
  });
});

describe("under the skin (D77)", () => {
  const row = (inside?: "skin" | "half" | "inside") =>
    renderToStaticMarkup(
      <ViewControls light={72} turn={0} onLightChange={noop} onTurnChange={noop} look="colour" onLookChange={noop} wire={false} normals={false} onWireChange={noop} onNormalsChange={noop} inside={inside && { value: inside, onChange: noop }} />,
    );
  test("the control is there only for a model with inside parts, named for a screen reader", () => {
    expect(row()).not.toContain("Under the skin");
    expect(row("half")).toContain('aria-label="Under the skin"');
    expect(row("half")).toMatch(/aria-checked="true"[^>]*>Half</);
  });
});
