// Kit logic kept from the M13 Workbench tests when that screen was removed: the run log and the PSX viewport parts stay.
import { describe, expect, test } from "bun:test";
import { dirVector, dragLight, frameDistance, LIGHT_START, statusLine, triLabel } from "./psx-viewport/view";
import { checkKind, reduceRun, type RunEventLike, type RunView, runPercent, totalChecks } from "./run-log/steps";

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
