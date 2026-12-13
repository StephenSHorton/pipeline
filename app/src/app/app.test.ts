import { describe, expect, test } from "bun:test";
import { dirVector, dragLight, frameDistance, LIGHT_START, statusLine, triLabel } from "../kit/psx-viewport/view";
import { checkKind, reduceRun, type RunEventLike, type RunView, runPercent, totalChecks } from "../kit/run-log/steps";
import { bakeFacts, budgetRange, bytes, checksFact, exportFacts, modelFacts, photoFit, reduceNumbers, stepFacts } from "./facts";
import { footButtons, inFlow, isWorkbench, parseRoute, routeHash, runLabel, STAGE_IDS, STAGE_STEPS, viewportFile } from "./stages";
import type { AssetState, StepState } from "./types";

// A made-up asset state in the shape app/core/src/state.rs returns. Numbers are test values, not measurements.
function asset(over: Partial<AssetState> = {}): AssetState {
  const st = (step: string, stage: string, on = true, done = true, outputs = [`out/${step}`]): StepState => ({
    step, stage, on, outputs, missing: done ? [] : outputs, done, modified: done ? 1_800_000_000 : null,
  });
  return {
    path: "/a/set/thing",
    name: "thing",
    stem: "thing",
    set: { name: "set", path: "/a/set", assets: [{ name: "thing", path: "/a/set/thing", stage: "export", open: true }] },
    settings: { faces: 1000, size: 256, paint: "paint.glb", delight: 0 },
    has_settings_file: true,
    has_flow_defaults: true,
    inputs: [{ rel: "photo.png", key: "photo", exists: true, bytes: 10, modified: null, size: [512, 512] }],
    steps: [
      st("unspill", "bake"), st("delight", "bake", false, false), st("parts", "bake", false, false), st("reduce", "reduce"),
      st("unwrap", "reduce"), st("bake", "bake", true, false, ["out/a", "out/b"]), st("inspect", "judge", true, false, []),
      st("master", "export"), st("sbox", "export"), st("unreal", "export"), st("roblox", "export", false, false), st("verify", "export", false, false, []),
    ],
    stage: "reduce",
    reports: {
      reduce: { elapsed_ms: 2000, result: { input_triangles: 50000, triangles: 990, pieces: 1, open_edges: 0, holes_filled: 2, tunnels_closed: 3, error_after_refine: 0.0002 } },
      unwrap: { layout: { charts: 12, used_share: 0.5, flipped_triangles: [], overlapping_triangle_pairs: 0 }, stretch_mean: 1.1, stretch_max: 1.4, texel_density: { median: 100.4 } },
      bake: { centre: { texels: 1000, hit: 990, fell_back_no_hit: 7, fell_back_facing_away: 3 }, low_triangles: 990, dense_triangles: 50000, mean_ao: 0.9, color_bits: 6, relief: 0.5, warnings: [] },
      unspill: { changed_share: 0.05 },
      parts: { photo_fit: { overlap: 0.8, az: 200, el: 12 }, parts: { body: { roughness: 0.9, surface_share: 0.7 } } },
    },
    model: { rel: "out/thing.glb", error: null, summary: { bytes: 1, triangles: 990, vertices: 2970, meshes: 1, materials: 1, textures: [{ map: "baseColor", width: 256, height: 256, nearest: true }] } },
    asset_json: { master: { bytes: 2048, sha256: "abcdef0123456789" }, mesh: { triangles: 990, vertices: 2970 }, axes: { front: "+z" }, made: 1_800_000_000 },
    maps: [{ rel: "out/maps/half/ao.png", key: null, exists: true, bytes: 2048, modified: null, size: [256, 256] }],
    judge_pictures: [],
    export: [
      { engine: "sbox", on: true, rel: "x", files: 3, bytes: 3072 },
      { engine: "unreal", on: true, rel: "x", files: 0, bytes: 0 },
      { engine: "roblox", on: false, rel: "x", files: 0, bytes: 0 },
    ],
    ...over,
  };
}

describe("stages onto the flow", () => {
  test("Concept and Generate are not in the flow; the rest match flow.rs", () => {
    expect(inFlow("concept")).toBe(false);
    expect(inFlow("generate")).toBe(false);
    expect(STAGE_STEPS.reduce).toEqual(["reduce", "unwrap"]);
    expect(STAGE_STEPS.bake).toEqual(["unspill", "delight", "parts", "bake"]);
    expect(STAGE_STEPS.judge).toEqual(["inspect"]);
    expect(STAGE_STEPS.export).toEqual(["master", "sbox", "unreal", "roblox", "verify"]);
    expect(STAGE_IDS.flatMap((s) => STAGE_STEPS[s]).length).toBe(12);
  });
  test("buttons as design-ui.md names them", () => {
    expect(runLabel("bake")).toBe("Run Bake");
    expect(footButtons("concept")).toMatchObject({ back: "Open sheet", backTo: null, next: "Next: Generate" });
    expect(footButtons("reduce")).toMatchObject({ back: "Back to Generate", next: "Next: Bake", nextTo: "bake" });
    expect(footButtons("judge")).toMatchObject({ next: "Accept, export", nextTo: "export" });
    expect(footButtons("export")).toMatchObject({ next: "Export master GLB", nextRuns: true });
  });
  test("viewport file per stage", () => {
    expect(viewportFile("concept", "hen", {})).toBeNull();
    expect(viewportFile("generate", "hen", { paint: "paint.glb" })).toBe("paint.glb");
    expect(viewportFile("reduce", "hen", {})).toBe("out/cut.glb");
    expect(viewportFile("bake", "hen", {})).toBe("out/hen.glb");
    expect(viewportFile("export", "hen", {})).toBe("out/export/hen/master.glb");
  });
  test("routes round-trip and ignore junk", () => {
    const r = parseRoute("#/workbench?stage=bake&map=normal&tool=wire&light=lantern&asset=%2Fa%2Fb");
    expect(r).toEqual({ stage: "bake", map: "normal", tool: "wire", light: "lantern", asset: "/a/b" });
    expect(parseRoute(routeHash(r))).toEqual(r);
    expect(parseRoute("#/workbench?stage=nope&map=x")).toEqual({ stage: "reduce", map: null, tool: null, light: null, asset: null });
    expect(isWorkbench("")).toBe(true);
    expect(isWorkbench("#/workbench?stage=judge")).toBe(true);
    expect(isWorkbench("#/dither")).toBe(false);
  });
});

describe("inspector numbers come from the reports", () => {
  test("reduce", () => {
    const r = reduceNumbers(asset());
    expect([r.source, r.cut, r.limit]).toEqual([50000, 990, 1000]);
    const f = Object.fromEntries(r.facts.map((x) => [x.label, x]));
    expect(f["Cut triangles"]).toMatchObject({ value: "990 of 1,000", tone: "ok" });
    expect(f.Kept!.value).toBe("1 in 51");
    expect(f["Silhouette match"]).toMatchObject({ value: "not measured", tone: "off" });
    expect(r.unwrap.find((x) => x.label === "Texture used")!.value).toBe("50.0 %");
    const over = reduceNumbers(asset({ settings: { faces: 900 } }));
    expect(over.facts.find((x) => x.label === "Cut triangles")!.tone).toBe("bad");
  });
  test("budget range around the limit", () => {
    expect(budgetRange(1107)).toEqual({ min: 300, max: 2750 });
  });
  test("bake, paint and parts", () => {
    const b = bakeFacts(asset());
    expect(b.bake.find((x) => x.label === "Texels the ray hit")).toMatchObject({ value: "99.0 %", tone: "ok" });
    expect(b.delit).toBe(false);
    expect(b.paint.find((x) => x.label.startsWith("Delight"))!.value).toBe("off");
    expect(b.parts[0]).toEqual({ label: "body", value: "rough 0.9 · 70.0 %" });
  });
  test("steps: made, off, prints only, missing", () => {
    const f = stepFacts(asset(), ["unspill", "delight", "inspect", "bake"]);
    expect(f.map((x) => x.tone)).toEqual(["ok", "off", "off", "warn"]);
    expect(f[3]!.value).toBe("2 of 2 files missing");
  });
  test("model, export, photo fit, checks", () => {
    expect(modelFacts(asset()).find((x) => x.label === "Sampling")).toMatchObject({ value: "nearest, no mips", tone: "ok" });
    expect(modelFacts(asset({ model: null }))[0]!.tone).toBe("warn");
    const e = exportFacts(asset());
    expect(e.engines.map((x) => x.tone)).toEqual(["ok", "warn", "off", "off"]);
    expect(e.master.find((x) => x.label === "sha256")!.value).toBe("abcdef012345…");
    expect(photoFit(asset())).toEqual({ overlap: 0.8, az: 200, el: 12 });
    expect(checksFact("x", null).value).toBe("no run yet");
    expect(checksFact("x", { ok: 3, note: 1, warn: 0, fail: 1 }).tone).toBe("bad");
    expect(bytes(2048)).toBe("2 KB");
  });
});

describe("run log", () => {
  const ev = (e: RunEventLike) => e;
  const play = (events: RunEventLike[]) => events.reduce<RunView | null>((v, e) => reduceRun(v, e, "Run · Export"), null)!;
  test("lines go to the running step, checks are counted, finish settles states", () => {
    const v = play([
      ev({ kind: "started", run: 3, commands: ["c"], steps: ["master", "sbox", "verify"] }),
      ev({ kind: "log", run: 3, stream: "stdout", line: "before any step" }),
      ev({ kind: "progress", run: 3, step: "master", index: 0, total: 3 }),
      ev({ kind: "log", run: 3, stream: "stdout", line: "  ok    [glb] fine" }),
      ev({ kind: "log", run: 3, stream: "stdout", line: "  warn  [front] turned" }),
      ev({ kind: "log", run: 9, stream: "stdout", line: "another run's line" }),
      ev({ kind: "progress", run: 3, step: "verify", index: 2, total: 3 }),
      ev({ kind: "log", run: 3, stream: "stdout", line: "FAIL  [x] broken" }),
    ]);
    expect(v.preamble).toEqual(["before any step"]);
    expect(v.steps.map((s) => s.state)).toEqual(["done", "done", "running"]);
    expect(v.steps[0]!.checks).toEqual({ ok: 1, note: 0, warn: 1, fail: 0 });
    expect(v.steps[2]!.checks.fail).toBe(1);
    expect(runPercent(v)).toBe(83);
    const f = reduceRun(v, { kind: "finished", run: 3, ok: false, code: 1, cancelled: false, error: "stopped" })!;
    expect(f.status).toBe("failed");
    expect(f.steps[2]!.state).toBe("failed");
    expect(totalChecks(f)).toEqual({ ok: 1, note: 0, warn: 1, fail: 1 });
    const c = reduceRun(v, { kind: "finished", run: 3, ok: false, code: null, cancelled: true, error: null })!;
    expect(c.steps[2]!.state).toBe("cancelled");
  });
  test("checker line kinds", () => {
    expect(checkKind("  ok    1106 triangles, limit 1107")).toBe("ok");
    expect(checkKind("note [roblox.landmarks] x")).toBe("note");
    expect(checkKind("  FAIL  thing")).toBe("fail");
    expect(checkKind("46 ok, 0 FAIL, 5 notes")).toBeNull();
    expect(checkKind("okay then")).toBeNull();
  });
});

describe("PSX viewport logic", () => {
  test("status line and triangle label", () => {
    expect(statusLine(256, "lit", "noon", false)).toBe("PSX PREVIEW · 256 PX · NEAREST · NOON SUN");
    expect(statusLine(256, "ao", "noon", false)).toBe("PSX PREVIEW · 256 PX · NEAREST · AO");
    expect(statusLine(null, "lit", "lantern", true)).toBe("PSX PREVIEW · NO TEXTURE · NEAREST · WIRE");
    expect(triLabel(1106)).toBe("1,106 TRIS");
  });
  test("light directions and drags", () => {
    const [x, y, z] = dirVector({ az: 0, el: 90 });
    expect([Math.abs(x) < 1e-9, y, Math.abs(z) < 1e-9]).toEqual([true, 1, true]);
    expect(dragLight({ az: 170, el: 40 }, 100, 0, 1000)).toEqual({ az: -154, el: 40 });
    expect(dragLight({ az: 0, el: 80 }, 0, -1000, 1000).el).toBe(89);
    expect(Object.keys(LIGHT_START)).toEqual(["noon", "lantern", "overcast"]);
  });
  test("frame distance grows with a narrow view", () => {
    expect(frameDistance(1, 35, 1)).toBeGreaterThan(3);
    expect(frameDistance(1, 35, 0.5)).toBeGreaterThan(frameDistance(1, 35, 1));
  });
});
