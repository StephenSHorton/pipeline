import { describe, expect, test } from "bun:test";
import type { RunDetail, SetPiece } from "../api/contract";
import { SAMPLE_FILES, SAMPLE_LINE, SAMPLE_PICKS, SAMPLE_PRESENTATION, SAMPLE_TROUBLE } from "../api/samples";
import { READING } from "../kit/words";
import { asksForFiles, assetHash, attempt, backHash, backWords, baseName, besideRetry, canRedraw, checkItems, doingWords, goBackTo, heard, leadsToSettings, makingStep, modelsRefusal, needsList, nextNumber, offTrail, oneAtATime, onTrail, parentDir, parseRoute, pickPair, presentHash, PRESENTATIONS, putOn, robloxNote, samePath, saying, sboxNote, setHash, settingsHash, stepLine, stepsDone, tileState, toOpen, type Trail, unpainted } from "./logic";

describe("routes", () => {
  test("asset and set routes round-trip; other hashes are the lab", () => {
    const h = assetHash("/a/farm/hen", 1, 2);
    expect(parseRoute(h)).toEqual({ kind: "asset", asset: "/a/farm/hen", before: 1, now: 2 });
    expect(parseRoute(assetHash("/a b/hen"))).toEqual({ kind: "asset", asset: "/a b/hen", before: null, now: null });
    expect(parseRoute(setHash("/a/farm"))).toEqual({ kind: "set", set: "/a/farm" });
    expect(parseRoute("")).toEqual({ kind: "home" });
    expect(parseRoute("#/")).toEqual({ kind: "home" });
    expect(parseRoute("#/asset")).toEqual({ kind: "home" });
    expect(parseRoute("#/twin-view")).toBeNull();
    expect(parseRoute("#/asset?asset=x&before=one")).toEqual({ kind: "asset", asset: "x", before: null, now: null });
  });
  test("a presentation, and the way back from it", () => {
    expect(parseRoute(presentHash("p-1a2b"))).toEqual({ kind: "present", id: "p-1a2b" });
    expect(parseRoute("#/present")).toEqual({ kind: "home" });
    const go = (...hashes: string[]) => hashes.reduce<Trail>((t, h) => onTrail(t, parseRoute(h)!.kind, h), []);
    const hen = assetHash("/a/farm/my-hen", 1, 2);
    expect(backHash(go(setHash("/a/farm"), hen, presentHash("p-1")))).toBe(hen);
    expect(backWords(go(hen, presentHash("p-1")))).toBe("Back to My hen");
    expect(backWords(go(setHash("/a/farm"), presentHash("p-1")))).toBe("Back to farm");
    // one that comes forward over another leaves it a step back; opened again, it is where it was
    const two = go(hen, presentHash("p-1"), presentHash("p-2"));
    expect([backHash(two), backWords(two)]).toEqual([presentHash("p-1"), "Back to the last presentation"]);
    expect(backHash(onTrail(two, "present", presentHash("p-1")))).toBe(hen);
    // one that takes the first one's place is the same step, also from under another
    expect(backHash(onTrail(offTrail(go(hen, presentHash("p-1")), "p-1"), "present", presentHash("p-2")))).toBe(hen);
    expect(offTrail(two, "p-1").map((t) => t.hash)).toEqual([hen, presentHash("p-2")]);
    expect(offTrail(two, null)).toBe(two);
    // over Settings: back to Settings, and from there to the hen
    const over = go(hen, settingsHash(), presentHash("p-1"));
    expect([backHash(over), backWords(over)]).toEqual([settingsHash(), "Back to Settings"]);
    expect(backHash(onTrail(over, "settings", settingsHash()))).toBe(hen);
    // the app started with it
    expect([backHash(go(presentHash("p-1"))), backWords(go(presentHash("p-1")))]).toEqual(["#/", "Back"]);
  });
  test("the list of past ones is a step to go back to, and once only", () => {
    expect(parseRoute(PRESENTATIONS)).toEqual({ kind: "presentations" });
    const go = (...hashes: string[]) => hashes.reduce<Trail>((t, h) => onTrail(t, parseRoute(h)!.kind, h), []);
    const hen = assetHash("/a/farm/my-hen");
    const opened = go(hen, PRESENTATIONS, presentHash("p-1"));
    expect([backHash(opened), backWords(opened)]).toEqual([PRESENTATIONS, "Back to Presentations"]);
    expect(backHash(go(hen, PRESENTATIONS, presentHash("p-1"), PRESENTATIONS))).toBe(hen);
    // another round takes the place of the one on screen
    expect(backHash(onTrail(offTrail(opened, "p-1"), "present", presentHash("p-2")))).toBe(PRESENTATIONS);
  });
  test("many events make one read at a time, and one more at the end", async () => {
    const ends: (() => void)[] = [];
    const read = oneAtATime(() => new Promise<void>((done) => ends.push(done)));
    for (let i = 0; i < 5; i++) read();
    expect(ends).toHaveLength(1);
    ends[0]!();
    await Bun.sleep(1);
    expect(ends).toHaveLength(2);
    ends[1]!();
    await Bun.sleep(1);
    expect(ends).toHaveLength(2);
    read();
    expect(ends).toHaveLength(3);
  });
  test("the newest presentation that is not held opens at once", () => {
    const p = (id: string, held: boolean) => ({ ...SAMPLE_PRESENTATION, id, held });
    expect(toOpen([p("p-1", false), p("p-2", false), p("p-3", true)])?.id).toBe("p-2");
    expect(toOpen([p("p-3", true)])).toBeUndefined();
  });
  test("a presentation that waits is in Needs you", () => {
    expect(needsList([], [], [], [SAMPLE_PRESENTATION])).toEqual([
      { id: "present:p-1", text: "Claude Code wants to show you “The back no longer sinks in the walk”", sub: "3 models", asset: "", before: null, now: null },
    ]);
  });
  test("paths", () => {
    expect(parentDir("/a/farm/hen/")).toBe("/a/farm");
    expect(baseName("/a/farm/hen")).toBe("hen");
    expect(samePath("/a/hen/", "/a/hen")).toBe(true);
    expect(samePath(null, "/a/hen")).toBe(false);
  });
});

describe("the refusal of a make whose models are missing", () => {
  test("the core's words, which name the models, until one is ready; then how many are left", () => {
    expect(modelsRefusal("4 models to download first: A, B", 4, 4)).toBe("4 models to download first: A, B");
    expect(modelsRefusal("4 models to download first: A, B", 3, 4)).toBe("3 of 4 models still to get ready");
  });
  test("a new version's refusal leads to Settings, worded as the core words it", async () => {
    const core = await Bun.file(new URL("../../core/src/gate.rs", import.meta.url)).text();
    const line = /"(Download the models [^{]*)\{get\}"/.exec(core)![1]!;
    expect(leadsToSettings(`${line}DINOv3`)).toBe(true);
    expect(leadsToSettings("One make at a time: hen Version 5 is running")).toBe(false);
  });
});

describe("which two versions", () => {
  const vs = [{ n: 1 }, { n: 2 }, { n: 3 }];
  test("newest is now, the one before it is before", () => {
    expect(pickPair(vs, null, null)).toEqual({ before: 2, now: 3 });
    expect(pickPair(vs, 1, null)).toEqual({ before: 1, now: 3 });
    expect(pickPair(vs, null, 2)).toEqual({ before: 1, now: 2 });
    expect(pickPair(vs, 3, 3)).toEqual({ before: 2, now: 3 });
    expect(pickPair(vs, 9, 9)).toEqual({ before: 2, now: 3 });
    expect(pickPair([{ n: 1 }], null, null)).toEqual({ before: null, now: 1 });
    expect(pickPair([], null, null)).toEqual({ before: null, now: null });
  });
});

describe("the Before / Now switch", () => {
  const vs = [{ n: 1 }, { n: 2 }, { n: 3 }];
  test("any version goes on either side; the other side stays", () => {
    expect(putOn("before", 1, { before: 2, now: 3 })).toEqual({ before: 1, now: 3 });
    expect(putOn("now", 1, { before: 2, now: 3 })).toEqual({ before: 2, now: 1 });
  });
  test("the one already on the other side changes places", () => {
    expect(putOn("before", 3, { before: 2, now: 3 })).toEqual({ before: 3, now: 2 });
    expect(putOn("now", 2, { before: 2, now: 3 })).toEqual({ before: 3, now: 2 });
  });
  test("with nothing on the left, the right one moved there makes room for the newest", () => {
    const p = putOn("before", 1, { before: null, now: 1 });
    expect(pickPair(vs, p.before, p.now)).toEqual({ before: 1, now: 3 });
  });
});

describe("go back", () => {
  test("only to a finished version that is not the one on the right", () => {
    const now = { n: 8 };
    expect(goBackTo({ n: 7, state: "done" }, now)).toBe(7);
    expect(goBackTo({ n: 9, state: "done" }, now)).toBe(9);
    expect(goBackTo({ n: 8, state: "done" }, now)).toBeNull();
    for (const state of ["running", "failed", "stopped", "waiting_for_agent"] as const) expect(goBackTo({ n: 7, state }, now)).toBeNull();
    expect(goBackTo(undefined, now)).toBeNull();
    expect(goBackTo({ n: 7, state: "done" }, undefined)).toBeNull();
  });
});

describe("step line", () => {
  const steps = ["unspill", "delight", "match", "parts", "reduce", "unwrap", "bake", "inspect", "master", "sbox", "unreal", "roblox", "verify"];
  test("only the steps that run, engines merged, the agent first when there is a note", () => {
    const { labels, groupOf } = stepLine(steps, true);
    expect(labels[0]).toBe(READING);
    expect(labels).toContain("Saving game files");
    expect(labels.filter((l) => l === "Saving game files")).toHaveLength(1);
    expect(groupOf.get("sbox")).toBe(groupOf.get("roblox"));
    expect(stepsDone(groupOf, { phase: "agent", step: null })).toBe(0);
    expect(labels).toEqual([READING, "Tidying", "Simplifying", "Painting", "Saving game files"]);
    expect(stepsDone(groupOf, { phase: "run", step: "delight" })).toBe(1);
    expect(stepsDone(groupOf, { phase: "run", step: "match" })).toBe(1);
    expect(stepsDone(groupOf, { phase: "run", step: "bake" })).toBe(labels.indexOf("Painting"));
    expect(stepLine(["reduce", "unwrap"], false).labels).toEqual(["Simplifying"]);
    expect(makingStep({ phase: "run", step: "delight" })).toBe("Tidying");
    expect(makingStep({ phase: "agent", step: null })).toBe(READING);
  });
});

describe("Needs you", () => {
  const p = (o: Partial<SetPiece>): SetPiece => ({ asset: "/s/x", name: "x", stem: "x", accepted: null, accepted_model: null, latest: 1, state: "done", making: false, making_step: null, waiting: [], to_judge: null, ...o });
  test("finished and unaccepted, waiting for an agent, an agent's show; not while making", () => {
    const l = needsList(
      [p({ asset: "/s/hen", name: "hen", latest: 2, accepted: 1, to_judge: 2 }), p({ name: "lamp", state: "waiting_for_agent", waiting: [1] }), p({ accepted: 1 }), p({ making: true, to_judge: 1 })],
      [{ id: "7", asset: "/s/hen", name: "hen", before: 1, now: 2, by: "Pipeline Lead" }],
    );
    expect(l.map((x) => x.text)).toEqual(["Pipeline Lead wants to show you Hen", "Hen Version 2 is finished", "Lamp Version 1 has not started"]);
    expect(l[1]).toMatchObject({ asset: "/s/hen", before: 1, now: 2 });
  });
  test("older versions still wait: an unaccepted Version 3 under a failed one, and every version left for an agent", () => {
    const l = needsList([p({ name: "hen", latest: 11, state: "failed", accepted: 1, to_judge: 3, waiting: [9, 10] })], []);
    expect(l.map((x) => x.text)).toEqual(["Hen Version 3 is finished", "Hen Version 9 has not started", "Hen Version 10 has not started"]);
    expect(l[0]).toMatchObject({ before: 1, now: 3 });
  });
  test("drawings to pick from wait for the person, until the pick waits in line (D74)", () => {
    const cart = p({ asset: "/s/cart", name: "cart", state: "waiting_for_pick", to_pick: { n: 1, drawings: 4 } });
    expect(needsList([cart], [])).toMatchObject([{ id: "pick:/s/cart:1", text: "Cart has 4 drawings to pick from", now: 1 }]);
    expect(needsList([{ ...cart, to_pick: { n: 1, drawings: 1 } }], [])[0]!.text).toBe("Cart has 1 drawing to pick from");
    expect(needsList([cart], [], [{ ...SAMPLE_PICKS[1]!, asset: "/s/cart" }])).toEqual([]);
    expect(needsList([cart], [], [{ ...SAMPLE_PICKS[1]!, asset: "/s/other" }])).toHaveLength(1);
    expect(tileState({ state: "waiting_for_pick" })).toEqual({ state: "pick a drawing", bad: false });
  });
  test("a failed newest version counts until something is done about it", () => {
    const hen = p({ asset: "/s/hen", name: "hen", latest: 7, state: "failed", failed: { n: 7, say: "The 3D shape came out flat, like a card.", closed: false } });
    expect(needsList([hen], [])).toMatchObject([{ text: "Hen Version 7 failed", sub: "The 3D shape came out flat, like a card.", now: 7 }]);
    expect(needsList([{ ...hen, failed: { ...hen.failed!, closed: true } }], [])[0]!.text).toBe("Hen Version 7 was cut off");
    // its Try again waits in line
    expect(needsList([hen], [], [{ ...SAMPLE_LINE[0]!, asset: "/s/hen" }])).toEqual([]);
  });
  test("makes held in the line wait for the person too", () => {
    expect(needsList([], [], SAMPLE_LINE)).toEqual([]);
    expect(needsList([], [], SAMPLE_LINE.map((w) => ({ ...w, held: true })))[0]!.text).toBe("3 makes wait for you to start them");
  });
  test("the next version's number counts this asset's makes in line", () => {
    expect(nextNumber([], 0)).toBe(1);
    expect(nextNumber([{ n: 5 }] as Parameters<typeof nextNumber>[0], 2)).toBe(8);
  });
  test("while a make runs, its own version is not listed but older waits are", () => {
    const l = needsList([p({ name: "hen", latest: 4, state: "waiting_for_agent", making: true, waiting: [2, 4], to_judge: 3 })], []);
    expect(l.map((x) => x.text)).toEqual(["Hen Version 3 is finished", "Hen Version 2 has not started"]);
  });
});

describe("checks and engine notes", () => {
  test("warn and FAIL lines of a run log", () => {
    const log = "+ python verify.py\n  ok    [glb] fine\n  warn  [front] turned 180\nFAIL  [delit] base colour is declared NOT delit\nFAILED 1 check(s)\n";
    expect(checkItems(log)).toEqual([
      { level: "warn", text: "[front] turned 180" },
      { level: "fail", text: "[delit] base colour is declared NOT delit" },
    ]);
  });
  test("Roblox resample mode", () => {
    expect(robloxNote({ settings: { resample_mode: "Pixelated" } })).toBe("After import, set ResampleMode to Pixelated.");
    expect(robloxNote(null)).toBeUndefined();
  });
  test("a rigged model's s&box files say they were not tried there; a static one's say nothing (D67)", () => {
    expect(sboxNote({ tried_in_sbox: false })).toBe("Its bones and clips have not been tried in s&box yet.");
    expect([sboxNote({}), sboxNote(null)]).toEqual([undefined, undefined]);
  });
  test("a version is asked for the game files it can have and has not, once (D52, D67)", () => {
    expect([asksForFiles(null, false), asksForFiles(undefined, true), asksForFiles(SAMPLE_FILES.right, true)]).toEqual([true, false, false]);
    expect(asksForFiles(SAMPLE_FILES.rigged, true)).toBe(true);
    expect([asksForFiles({ ...SAMPLE_FILES.rigged, state: "failed" }, true), asksForFiles({ ...SAMPLE_FILES.rigged, state: "writing" }, true)]).toEqual([false, false]);
  });
});

describe("the generator in the screens (docs/generator.md 9)", () => {
  test("the Settings route carries what a refused make needs", () => {
    const h = settingsHash(["trellis2", "dinov3"]);
    expect(h).toBe("#/settings?need=trellis2,dinov3");
    expect(parseRoute(h)).toEqual({ kind: "settings", need: ["trellis2", "dinov3"], model: null });
    expect(parseRoute(settingsHash(["dinov3"], "dinov3"))).toEqual({ kind: "settings", need: ["dinov3"], model: "dinov3" });
    expect(parseRoute("#/settings")).toEqual({ kind: "settings", need: [], model: null });
    expect(parseRoute("#settings?need=birefnet")).toEqual({ kind: "settings", need: ["birefnet"], model: null });
  });
  test("every step has plain words; the tile says what is happening", () => {
    const l = stepLine(["concept", "generate", "source", "unspill", "reduce", "bake", "master"], false);
    expect(l.labels).toEqual(["Drawing", "Building in 3D", "Tidying", "Simplifying", "Painting", "Saving game files"]);
    expect(doingWords({ phase: "run", step: "concept" })).toBe("Drawing four views");
    expect(doingWords({ phase: "run", step: null })).toBe("Starting");
    expect(doingWords({ phase: "agent", step: null })).toBe("Reading your note");
    expect([canRedraw("concept"), canRedraw("generate"), canRedraw("source"), canRedraw(null)]).toEqual([true, true, false, false]);
  });
  test("the tile says what the running step said last, and nothing of another step or version", () => {
    const d: RunDetail = { kind: "detail", run: 1, n: 1, step: "generate", done: 0.02, what: "Cutting out drawing 2 of 4", image: null, part: "cut", started: 1000, usual: [739, 1092], note: "The bar stands still until this drawing is done." };
    const m = { phase: "run" as const, step: "generate", n: 1 };
    expect(saying(m, d)).toEqual({ doing: "Cutting out drawing 2 of 4", started: 1000, usual: [739, 1092], why: "The bar stands still until this drawing is done." });
    const fixed = { doing: "Building it in 3D", started: null, usual: null, why: null };
    expect(saying(m, null)).toEqual(fixed);
    expect(saying({ ...m, n: 2 }, d)).toEqual(fixed);
    expect(saying({ ...m, step: "source" }, d).doing).toBe("Tidying the 3D shape");
    expect(saying({ ...m, phase: "agent", step: null }, d).doing).toBe("Reading your note");
    // a step that prints only the old fields
    expect(saying(m, { kind: "detail", run: 1, n: 1, step: "generate", done: 0, what: "Cleaning", image: null })).toEqual({ ...fixed, doing: "Cleaning" });
    // a line that only moves the bar keeps the words; another step's does not
    const moved = { ...d, what: null, note: null, started: null, overall: 0.5 };
    expect(saying(m, heard(d, moved)).doing).toBe("Cutting out drawing 2 of 4");
    expect(heard(d, moved).overall).toBe(0.5);
    expect(heard(d, { ...moved, step: "delight" }).what).toBeNull();
  });
  test("the heading says failed, stopped, not started or not painted yet", () => {
    const model = (rel: string) => ({ rel, bytes: 1, modified: 1, outline: [] });
    expect(unpainted(model("takes/1/cut.glb"))).toBe(true);
    expect(unpainted(model("takes/1/uncut.glb"))).toBe(false);
    expect(tileState({ state: "running", model: model("takes/1/cut.glb") })).toEqual({ state: "not painted yet", bad: false });
    expect(tileState({ state: "failed", model: model("takes/1/cut.glb") })).toEqual({ state: "failed", bad: true });
    expect(tileState({ state: "waiting_for_agent", trouble: SAMPLE_TROUBLE.claude }).state).toBe("not started");
    expect(tileState({ state: "waiting_for_agent", trouble: null }).state).toBeNull();
    expect(tileState({ state: "done", model: model("takes/1/hen.glb") }).state).toBeNull();
  });
  test("a press clears the last refusal before it works, and says its own", async () => {
    const said: (string | null)[] = [];
    const say = (m: { text: string } | null) => void said.push(m && m.text);
    await attempt(say, async () => {
      throw new Error("the cart has no Version 27");
    });
    expect(said).toEqual([null, "the cart has no Version 27"]);
    await attempt(say, async () => void said.push("worked"));
    expect(said.slice(2)).toEqual([null, "worked"]);
    // Tauri refuses with a plain string
    await attempt(say, () => Promise.reject("Version 8 is not accepted"));
    expect(said.slice(4)).toEqual([null, "Version 8 is not accepted"]);
  });
});

test("after Try again a finished version stands on the left, not the failed one", () => {
  const vs = [{ n: 1, state: "done" }, { n: 2, state: "done" }, { n: 3, state: "failed" }] as const;
  expect(besideRetry([...vs], 1, 3)).toBe(1);
  expect(besideRetry([...vs], 3, 3)).toBe(2);
  expect(besideRetry([{ n: 1, state: "failed" }], null, 1)).toBe(1);
});
