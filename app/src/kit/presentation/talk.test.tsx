import { describe, expect, test } from "bun:test";
import { renderToStaticMarkup } from "react-dom/server";
import type { Mark, Measured } from "../../api/contract";
import { SAMPLE_EXPLAINED, SAMPLE_KEPT, SAMPLE_PRESENTATION } from "../../api/samples";
import { SAMPLE_MEASURED } from "../../lab/sampleHeat";
import { Column } from "./Column";
import { anyWords, type Drafts, field, keptOf, leftOver } from "./drafts";
import { keptLine } from "./PastList";
import { clockAt, moment, stackedIn, stepsIn, stepTo } from "./play";
import { answered, beside, clipMeasured, compared, curveAt, curvePath, curvesOf, curveTop, fromTo, heardWord, heatKinds, heatNote, markNumbers, mostChanged, newer, paintsOf, saysAnything, timeSaid, valueWords, walkTo } from "./talk";

const { marks } = SAMPLE_EXPLAINED;

test("the clock at a share of a clip, and back", () => {
  for (const [b, n] of [[1.2, 0.8], [1.2, null], [null, 0.8]] as const) for (const s of [0, 0.25, 0.999]) expect(moment(clockAt(s, b, n), b, n)).toBeCloseTo(s, 5);
  // the end is the end, not the start again
  expect(moment(clockAt(1, 1, 1), 1, 1)).toBeGreaterThan(0.99);
  expect(clockAt(0.5, null, null)).toBe(0);
});

test("a step is a measured moment, else a sixtieth of a second, and goes round the ends", () => {
  expect([stepsIn(48, 1), stepsIn(null, 1.5), stepsIn(null, null)]).toEqual([48, 90, 1]);
  expect(stepTo(0.5, 48, 1)).toBeCloseTo(25 / 48);
  expect(stepTo(0.5, 48, -1)).toBeCloseTo(23 / 48);
  // from between two steps, to the nearer one that way
  expect([stepTo(0.51, 10, 1), stepTo(0.51, 10, -1)]).toEqual([0.6, 0.5]);
  expect([stepTo(47 / 48, 48, 1), stepTo(0, 48, -1)]).toEqual([0, 47 / 48]);
  // every step is reached from the one before it
  let at = 0;
  for (let k = 1; k < 61; k++) expect(Math.round((at = stepTo(moment(clockAt(at, 1.1, 0.7), 1.1, 0.7), 61, 1)) * 61)).toBe(k);
});

describe("what is said", () => {
  test("times are 12-hour, with the day when it is not today", () => {
    const now = new Date(2026, 11, 30, 18, 0);
    expect(timeSaid(new Date(2026, 11, 30, 16, 5).toISOString(), now).replace(/\s/g, " ")).toBe("4:05 PM");
    expect(timeSaid(new Date(2026, 11, 29, 9, 0).toISOString(), now).replace(/\s/g, " ")).toBe("Dec 29, 9:00 AM");
    expect(timeSaid("soon", now)).toBe("");
  });
  test("whether the agent listens, or has read it all", () => {
    expect(heardWord({ listening: true, said: 0, heard: 0 })).toBe("Listening");
    expect(heardWord({ listening: false, said: 4, heard: 4 })).toBe("Read");
    expect(heardWord({ listening: false, said: 4, heard: 3 })).toBeNull();
    expect(heardWord({ listening: false, said: 0, heard: 9 })).toBeNull();
    expect([saysAnything(SAMPLE_PRESENTATION), saysAnything(SAMPLE_EXPLAINED)]).toEqual([false, true]);
  });
  test("of two reads the newer stands", () => {
    const p = { ...SAMPLE_PRESENTATION, rev: 4 };
    expect(newer(p, { ...p, rev: 3 })).toBe(p);
    expect(newer(p, { ...p, listening: true }).listening).toBe(true);
    expect(newer(p, { ...p, id: "p-9", rev: 0 }).id).toBe("p-9");
  });
  test("the walk goes through the marks not done, round and round", () => {
    const walked = (open: string | null, by: 1 | -1) => walkTo(marks, open, by)?.n;
    expect([walked(null, 1), walked("m-1", 1), walked("m-2", 1), walked("m-5", 1), walked(null, -1), walked("m-1", -1)]).toEqual([1, 2, 4, 1, 5, 5]);
    // a done one that is open is a place to go on from
    expect(walked("m-3", 1)).toBe(4);
    const done = marks.map((m) => ({ ...m, done: true }));
    expect([walkTo(done, null, 1)?.n, walkTo(done, "m-1", 1)?.n, walkTo([], null, 1)]).toEqual([1, 2, null]);
  });
  test("only paint for the clip that plays is drawn, and none that is done or not placed", () => {
    expect(paintsOf(marks, 0, "Walk").map((p) => p.n)).toEqual([1, 2]);
    expect(paintsOf(marks, 0, "Nod")).toEqual([]);
    expect(paintsOf(marks, 1, "Walk")).toEqual([]);
    expect(paintsOf([{ ...marks[0]!, clip: null }], 0, "Nod")).toHaveLength(1);
  });
  test("a press answers, the same press takes it back, the words stay", () => {
    const ask = SAMPLE_EXPLAINED.items[0]!.ask!;
    expect(answered(ask, "Before")).toEqual({ pick: "Before", text: "But look at mark 1" });
    expect(answered(ask, "Now")).toEqual({ pick: null, text: "But look at mark 1" });
    expect(answered({ ...ask, answer: null }, "Now")).toEqual({ pick: "Now", text: null });
  });
  test("words in any field on the screen hold others back, and no others", () => {
    const p = SAMPLE_EXPLAINED;
    expect(anyWords({}, p)).toBe(false);
    expect(anyWords({ [field.talk]: "  " }, p)).toBe(false);
    expect(anyWords({ [field.talk]: "so" }, p)).toBe(true);
    expect(anyWords({ [field.ask(1, "Pony: Which is better?")]: "the left one" }, p)).toBe(true);
    expect(anyWords({ [field.ask(null, "Keep this walk?")]: "yes" }, p)).toBe(true);
    expect(anyWords({ [field.reply("m-1")]: "yes" }, p)).toBe(true);
    expect(anyWords({ [field.reply("m-9")]: "yes" }, p)).toBe(false);
    // a new mark's words are there while its paint is
    expect([anyWords({ [field.mark]: "here" }, p), anyWords({ [field.mark]: "here" }, p, true)]).toEqual([false, true]);
    expect(keptOf("p-1")).toBe(keptOf("p-1"));
  });
  test("words to another question than the one asked now are never its answer; they go to the general field", () => {
    const words = { [field.ask(1, "Pony: Is the knee better?")]: "the left one", [field.ask(1, "Pony: Which is better?")]: "now", [field.reply("m-9")]: "yes", [field.talk]: "so", [field.mark]: "here" };
    expect(anyWords({ [field.ask(1, "Pony: Is the knee better?")]: "the left one" }, SAMPLE_EXPLAINED)).toBe(false);
    expect(leftOver(words, SAMPLE_EXPLAINED)).toEqual({ keys: [field.ask(1, "Pony: Is the knee better?"), field.reply("m-9")], text: 'On "Pony: Is the knee better?": the left one\nyes' });
    expect(leftOver({ [field.talk]: "so" }, SAMPLE_EXPLAINED)).toEqual({ keys: [], text: "" });
  });
  test("a kept presentation in a line", () => {
    expect(SAMPLE_KEPT.map(keptLine)).toEqual(["3 models · round 2 · 4 open marks", "3 models"]);
  });
});

describe("what was measured", () => {
  const walk = clipMeasured(SAMPLE_MEASURED[0], "Walk")!;
  test("a row's and a mark's numbers are the largest there are, and say when it is squashed", () => {
    expect([fromTo("stretch", 1.9, 1.38), fromTo("stretch", 0.35, 0.36), fromTo("stretch", 1.9, 0.62), fromTo("stretch", 0.5, 1.2)]).toEqual(["Stretch 1.90× → 1.38×", "Squashed to 0.35× → 0.36×", "Stretch 1.90× → squashed 0.62×", "Squashed 0.50× → stretched 1.20×"]);
    expect([fromTo("stretch", null, 0.4), fromTo("twitch", 5.8, 1.7), fromTo("twitch", 3, 3), fromTo("twitch", null, null)]).toEqual(["Squashed to 0.40×", "Twitch 5.8% → 1.7%", "Twitch 3%", "Twitch –"]);
  });
  test("what can be compared, and the row that changed the most", () => {
    expect(compared([null, walk])).toEqual(["stretch", "twitch", "folded"]);
    expect(compared([{ ...walk, changed: {} }])).toEqual([]);
    const same = { ...walk, now: { ...walk.now, kinds: walk.before!.kinds } };
    expect(mostChanged([null, same, walk], "stretch", () => true)).toBe(2);
    expect(mostChanged([walk, same, walk], "stretch", (r) => r === 1)).toBe(1);
    expect(mostChanged([null, null], null, (r) => r === 1)).toBe(1);
    expect(mostChanged([null], null, () => false)).toBe(0);
    expect(heatNote({ ...SAMPLE_MEASURED[0]!, clips: [{ ...walk, changed: {} }] }, "Walk", "stretch", true)).toBe("Another mesh: not compared");
  });
  test("one row alone: before over now when that draws the model larger", () => {
    expect([stackedIn(860, 560, 1.3), stackedIn(500, 900, 1.3), stackedIn(860, 560, 3)]).toEqual([false, true, true]);
  });
  test("a mark's numbers: the heat map that is on, else the first measured", () => {
    const plain = (m: Mark, k: Parameters<typeof markNumbers>[1]) => markNumbers({ ...m, who: "agent" }, k)?.replaceAll("\u00a0", " ");
    expect(plain(marks[0]!, null)).toBe("Stretch 1.72× → 1.38×");
    // none in the person's own
    expect(markNumbers(marks[0]!, "stretch")).toBeNull();
    expect(plain(marks[1]!, "moved")).toBe("Moved 2.9%");
    expect(plain(marks[1]!, "twitch")).toBe("Stretch 1.81× → 1.04×");
    expect(plain(marks[2]!, "stretch")).toBeUndefined();
    // a mark about one heat map says that one's, whichever is on
    expect(plain({ ...marks[1]!, heat: "stretch" }, "moved")).toBe("Stretch 1.81× → 1.04×");
    expect([valueWords("twitch", 5.84), valueWords("twitch", 0.113), valueWords("twitch", 9.96), valueWords("twitch", 0)]).toEqual(["5.8%", "0.11%", "10%", "0%"]);
    expect([valueWords("twitch", 12.4), valueWords("twitch", 3), valueWords("stretch", null)]).toEqual(["12%", "3%", "–"]);
  });
  test("the kinds there are, and a row's line", () => {
    expect(heatKinds(SAMPLE_MEASURED)).toEqual({ kinds: ["stretch", "moved", "twitch", "folded"], coming: true });
    expect(heatKinds(null)).toEqual({ kinds: [], coming: false });
    expect(heatNote(SAMPLE_MEASURED[0], "Walk", "stretch")).toMatch(/^Squashed [\d.]+× → stretched [\d.]+×$/);
    expect(heatNote(SAMPLE_MEASURED[0], "Walk", "moved")).toMatch(/^Moved [\d.]+%$/);
    expect(heatNote(SAMPLE_MEASURED[1], "Walk", "stretch")).toBe("Measuring");
    expect(heatNote(SAMPLE_MEASURED[2], "Walk", "stretch")).toContain("60,000");
    const none: Measured = { ...SAMPLE_MEASURED[0]!, clips: [{ ...walk, before: null, now: { ...walk.now, kinds: {}, missing: { folded: "Too many triangles" } } }] };
    expect([heatNote(none, "Walk", "folded"), heatNote(none, "Walk", "twitch"), heatNote(undefined, "Walk", "twitch")]).toEqual(["Too many triangles", null, null]);
  });
  test("the timeline's curves: two, one for moved, none with no heat", () => {
    expect(curvesOf(walk, "stretch").map((c) => c.side)).toEqual(["before", "now"]);
    expect(curvesOf(walk, "moved").map((c) => c.side)).toEqual(["now"]);
    expect([curvesOf(walk, null), curvesOf(null, "stretch")]).toEqual([[], []]);
    const small = [{ side: "now" as const, values: [0, 0.5, 0, 0], peak: 0.5, peakAt: 0.25 }];
    // next to nothing stays low
    expect(curveTop(small, "stretch")).toBe(5);
    expect(curvePath(small[0]!.values, 1)).toBe("M0.00 100.00L25.00 50.00L50.00 100.00L75.00 100.00L100.00 100.00");
    expect([curveAt(small[0]!, 0.3), curveAt(small[0]!, 0.9999)]).toEqual([0.5, 0]);
  });
  test("marks at one moment stand beside each other", () => {
    expect(beside([{ at: 0.25 }, { at: 0.25 }, { at: 0.5 }, { at: 0.26 }])).toEqual([0, 1, 0, 2]);
  });
});

test("what is said is text, never a page's", () => {
  const drafts: Drafts = { words: {}, get: () => "", set: () => undefined };
  const evil = '<img src=x onerror=alert(1)> [here](https://example.com)';
  const shown = { ...SAMPLE_EXPLAINED, marks: [{ ...marks[0]!, text: evil }], talk: [{ ...SAMPLE_EXPLAINED.talk[0]!, text: evil }] };
  const html = renderToStaticMarkup(<Column shown={shown} talk={null} heat={null} open="m-1" onOpen={() => undefined} onWalk={() => undefined} drafts={drafts} brush={null} trouble={null} onTrouble={() => undefined} onLeave={() => undefined} />);
  expect(html).not.toContain("<img");
  expect(html).not.toContain("<a ");
  expect(html.split("&lt;img").length - 1).toBe(2);
  // only to read: no field
  expect(html).not.toContain("<textarea");
});
