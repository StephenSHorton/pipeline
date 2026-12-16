import { describe, expect, test } from "bun:test";
import type { SetPiece } from "../api/contract";
import { AGENT_STEP, assetHash, attempt, drawingStep, generatingWords, goBackTo, leadsToSettings, makingStep, modelsRefusal, settingsHash, waitUntilIdle, baseName, checkItems, engineNotes, needsList, parentDir, parseRoute, pickPair, putOn, samePath, setHash, stepLine, stepsDone } from "./logic";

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
    expect(labels[0]).toBe(AGENT_STEP);
    expect(labels).toContain("Write engine files");
    expect(labels.filter((l) => l === "Write engine files")).toHaveLength(1);
    expect(groupOf.get("sbox")).toBe(groupOf.get("roblox"));
    expect(stepsDone(groupOf, { phase: "agent", step: null })).toBe(0);
    expect(labels).toEqual([AGENT_STEP, "Clean source", "Cut to budget", "Bake maps", "Write engine files"]);
    expect(stepsDone(groupOf, { phase: "run", step: "delight" })).toBe(1);
    expect(stepsDone(groupOf, { phase: "run", step: "match" })).toBe(1);
    expect(stepsDone(groupOf, { phase: "run", step: "bake" })).toBe(labels.indexOf("Bake maps"));
    expect(stepLine(["reduce", "unwrap"], false).labels).toEqual(["Cut to budget"]);
    expect(makingStep({ asset: "a", name: "hen", n: 2, phase: "run", run: 1, step: "delight", started: "" })).toBe("Take painted light out");
    expect(makingStep({ asset: "a", name: "hen", n: 2, phase: "agent", run: null, step: null, started: "" })).toBe(AGENT_STEP);
  });
});

describe("Needs you", () => {
  const p = (o: Partial<SetPiece>): SetPiece => ({ asset: "/s/x", name: "x", stem: "x", accepted: null, accepted_model: null, latest: 1, state: "done", making: false, making_step: null, waiting: [], to_judge: null, ...o });
  test("finished and unaccepted, waiting for an agent, an agent's show; not while making", () => {
    const l = needsList(
      [p({ asset: "/s/hen", name: "hen", latest: 2, accepted: 1, to_judge: 2 }), p({ name: "lamp", state: "waiting_for_agent", waiting: [1] }), p({ accepted: 1 }), p({ making: true, to_judge: 1 })],
      [{ id: "7", asset: "/s/hen", name: "hen", before: 1, now: 2, by: "Pipeline Lead" }],
    );
    expect(l.map((x) => x.text)).toEqual(["Pipeline Lead wants to show you Hen", "Hen Version 2 is finished", "Lamp Version 1 waits for an agent"]);
    expect(l[1]).toMatchObject({ asset: "/s/hen", before: 1, now: 2 });
  });
  test("older versions still wait: an unaccepted Version 3 under a failed one, and every version left for an agent", () => {
    const l = needsList([p({ name: "hen", latest: 11, state: "failed", accepted: 1, to_judge: 3, waiting: [9, 10] })], []);
    expect(l.map((x) => x.text)).toEqual(["Hen Version 3 is finished", "Hen Version 9 waits for an agent", "Hen Version 10 waits for an agent"]);
    expect(l[0]).toMatchObject({ before: 1, now: 3 });
  });
  test("while a make runs, its own version is not listed but older waits are", () => {
    const l = needsList([p({ name: "hen", latest: 4, state: "waiting_for_agent", making: true, waiting: [2, 4], to_judge: 3 })], []);
    expect(l.map((x) => x.text)).toEqual(["Hen Version 3 is finished", "Hen Version 2 waits for an agent"]);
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
    expect(engineNotes({ settings: { resample_mode: "Pixelated" } })).toEqual(["Roblox: set ResampleMode to Pixelated after import"]);
    expect(engineNotes(null)).toEqual([]);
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
  test("the three new steps have their groups and status words", () => {
    const l = stepLine(["concept", "generate", "source", "unspill", "reduce", "bake", "master"], false);
    expect(l.labels).toEqual(["Draw views", "Build source", "Check source", "Clean source", "Cut to budget", "Bake maps", "Write engine files"]);
    expect(makingStep({ asset: "a", name: "a", n: 1, phase: "run", run: 1, step: "concept", started: "" })).toBe("Draw four views");
    expect(makingStep({ asset: "a", name: "a", n: 1, phase: "run", run: 1, step: "generate", started: "" })).toBe("Build the source mesh");
    expect(makingStep({ asset: "a", name: "a", n: 1, phase: "run", run: 1, step: "source", started: "" })).toBe("Check the source");
  });
  test("the generating tile's words and percentage", () => {
    expect(generatingWords("concept", null)).toEqual({ doing: "Drawing four views", value: null });
    expect(generatingWords("generate", { step: "generate", done: 0.42, what: "Building the source mesh" })).toEqual({ doing: "Building the source mesh", value: 42 });
    expect(generatingWords("generate", { step: "concept", done: 0.9, what: "Drawing" })).toEqual({ doing: "Building the source mesh", value: null });
    expect(drawingStep("concept", false)).toBe(true);
    expect(drawingStep("source", false)).toBe(false);
    expect(drawingStep("source", true)).toBe(true);
    expect(drawingStep("bake", true)).toBe(false);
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
  test("Redraw waits until the stopped make is gone", async () => {
    let calls = 0;
    await waitUntilIdle(async () => (++calls < 3 ? { n: 1 } : null), 2000, 1);
    expect(calls).toBe(3);
    await expect(waitUntilIdle(async () => ({ n: 1 }), 20, 5)).rejects.toThrow("still stopping");
  });
});
