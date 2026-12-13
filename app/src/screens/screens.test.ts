import { describe, expect, test } from "bun:test";
import type { SetPiece } from "../api/contract";
import { AGENT_STEP, assetHash, makingStep, baseName, checkItems, engineNotes, needsList, parentDir, parseRoute, pickPair, samePath, setHash, stepLine, stepsDone, tileModel } from "./logic";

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

describe("step line", () => {
  const steps = ["unspill", "delight", "parts", "reduce", "unwrap", "bake", "inspect", "master", "sbox", "unreal", "roblox", "verify"];
  test("only the steps that run, engines merged, the agent first when there is a note", () => {
    const { labels, groupOf } = stepLine(steps, true);
    expect(labels[0]).toBe(AGENT_STEP);
    expect(labels).toContain("Write engine files");
    expect(labels.filter((l) => l === "Write engine files")).toHaveLength(1);
    expect(groupOf.get("sbox")).toBe(groupOf.get("roblox"));
    expect(stepsDone(groupOf, { phase: "agent", step: null })).toBe(0);
    expect(labels).toEqual([AGENT_STEP, "Clean source", "Cut to budget", "Bake maps", "Write engine files"]);
    expect(stepsDone(groupOf, { phase: "run", step: "delight" })).toBe(1);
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
    expect(l.map((x) => x.text)).toEqual(["Pipeline Lead wants to show you hen", "hen Version 2 is finished", "lamp Version 1 waits for an agent"]);
    expect(l[1]).toMatchObject({ asset: "/s/hen", before: 1, now: 2 });
  });
  test("older versions still wait: an unaccepted Version 3 under a failed one, and every version left for an agent", () => {
    const l = needsList([p({ name: "hen", latest: 11, state: "failed", accepted: 1, to_judge: 3, waiting: [9, 10] })], []);
    expect(l.map((x) => x.text)).toEqual(["hen Version 3 is finished", "hen Version 9 waits for an agent", "hen Version 10 waits for an agent"]);
    expect(l[0]).toMatchObject({ before: 1, now: 3 });
  });
  test("while a make runs, its own version is not listed but older waits are", () => {
    const l = needsList([p({ name: "hen", latest: 4, state: "waiting_for_agent", making: true, waiting: [2, 4], to_judge: 3 })], []);
    expect(l.map((x) => x.text)).toEqual(["hen Version 3 is finished", "hen Version 2 waits for an agent"]);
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
  test("a tile shows the finished model, else the cut once reduced", () => {
    const v = { dir: "takes/2" } as Parameters<typeof tileModel>[0];
    expect(tileModel(v, { model: { rel: "takes/2/hen.glb", error: null }, steps: [] })).toBe("takes/2/hen.glb");
    expect(tileModel(v, { model: null, steps: [{ step: "reduce", done: true }] })).toBe("takes/2/cut.glb");
    expect(tileModel(v, { model: { rel: "takes/2/hen.glb", error: "half written" }, steps: [{ step: "reduce", done: false }] })).toBeNull();
  });
});
