import { describe, expect, test } from "bun:test";
import { barHeight, barKind, pillAt, statusText, tone } from "./budget-slider/budget";
import { dither, selected } from "./dither";
import { flickTarget, keyValue, tagsShown } from "./image-compare/compare";
import { MAPS, previewAfter } from "./map-chips/chips";
import { cellDelay, cells } from "./pixel-loader/loader";
import { pushOffsets, rippleDelay } from "./stage-picker/logic";
import { afterStageChange, pickLight, type ViewState, viewportMode } from "./viewport-toolbar/tools";

describe("dither", () => {
  test("recipes match design-ui.md", () => {
    expect(dither("C", "BG", 50)).toBe("repeating-conic-gradient(C 0 25%,BG 0 50%) 0 0/2px 2px");
    expect(dither("C", "BG", 75)).toBe("conic-gradient(from 90deg at 1px 1px,C 75%,BG 0) 0 0/2px 2px");
    expect(dither("C", "BG", 25)).toBe("conic-gradient(from 90deg at 1px 1px,BG 75%,C 0) 0 0/2px 2px");
    expect(dither("C", "BG", 50, 4)).toBe("repeating-conic-gradient(C 0 25%,BG 0 50%) 0 0/4px 4px");
    expect(selected("C")).toContain("padding-box");
  });
});

describe("budget slider", () => {
  test("three tones around target 1500, slack 300", () => {
    expect(tone(1500, 1500)).toBe("within");
    expect(tone(1501, 1500)).toBe("over");
    expect(tone(1800, 1500)).toBe("over");
    expect(tone(1801, 1500)).toBe("well-over");
  });
  test("status line", () => {
    expect(statusText(1450, 1500)).toBe("Within budget · 50 under");
    expect(statusText(1650, 1500)).toBe("A little over · +150");
    expect(statusText(2400, 1500)).toBe("Well over · +900");
  });
  test("bar swell: 12 + 26 s at the value, falling off", () => {
    expect(barHeight(15, 31, 0.5, true)).toBeCloseTo(38);
    expect(barHeight(15, 31, 0.5, false)).toBeCloseTo(12 + 26 * 0.55);
    expect(barHeight(0, 31, 0.5, true)).toBeCloseTo(12, 3);
  });
  test("pill stays within 14 % to 86 %", () => {
    expect(pillAt(0)).toBe(0.14);
    expect(pillAt(1)).toBe(0.86);
    expect(pillAt(0.5)).toBe(0.5);
  });
  test("bar kinds", () => {
    expect(barKind(15, 31, 0.5)).toBe("at");
    expect(barKind(3, 31, 0.5)).toBe("on");
    expect(barKind(20, 31, 0.5)).toBe("off");
  });
});

describe("image compare", () => {
  test("flick only when fast and recent", () => {
    expect(flickTarget(0.004, 20)).toBe(100);
    expect(flickTarget(-0.004, 20)).toBe(0);
    expect(flickTarget(0.002, 20)).toBeNull();
    expect(flickTarget(0.004, 120)).toBeNull();
  });
  test("arrow keys move 5 %, Home/End pass through", () => {
    expect(keyValue(50, 50.1, 0.1)).toBe(55);
    expect(keyValue(50, 49.9, 0.1)).toBe(45);
    expect(keyValue(98, 98.1, 0.1)).toBe(100);
    expect(keyValue(50, 0, 0.1)).toBe(0);
    expect(keyValue(50, 100, 0.1)).toBe(100);
  });
  test("tags fade at 30 / 70", () => {
    expect(tagsShown(20)).toEqual({ left: false, right: true });
    expect(tagsShown(85)).toEqual({ left: true, right: false });
    expect(tagsShown(50)).toEqual({ left: true, right: true });
  });
});

describe("map chips preview", () => {
  test("turning a map on shows it", () => {
    expect(previewAfter(MAPS, ["albedo"], ["albedo", "normal"], "albedo")).toBe("normal");
  });
  test("turning off the shown map falls back to the first still on", () => {
    expect(previewAfter(MAPS, ["albedo", "normal", "ao"], ["albedo", "ao"], "normal")).toBe("albedo");
    expect(previewAfter(MAPS, ["normal"], [], "normal")).toBeNull();
  });
  test("turning off another map keeps the shown one", () => {
    expect(previewAfter(MAPS, ["albedo", "normal"], ["normal"], "normal")).toBe("normal");
  });
});

describe("pixel loader", () => {
  test("diagonal delays", () => {
    expect(cellDelay(0, 0)).toBe(0);
    expect(cellDelay(5, 5)).toBeCloseTo(10 * 0.65 * 0.085);
    expect(cells(6)).toHaveLength(36);
  });
});

describe("stage picker", () => {
  test("neighbours move away by half the growth plus 6", () => {
    const o = pushOffsets([100, 100, 100], 1);
    expect(o[1]).toBe(0);
    expect(o[0]).toBeCloseTo(-(100 * 0.16) / 2 - 6);
    expect(o[2]).toBeCloseTo((100 * 0.16) / 2 + 6);
    expect(rippleDelay(4, 1)).toBe(66);
  });
});

describe("viewport toolbar", () => {
  const s: ViewState = { tool: "orbit", light: "noon", flyoutOpen: true };
  test("picking a light closes the flyout and makes Light active outside Judge", () => {
    expect(pickLight(s, "lantern", false)).toEqual({ tool: "light", light: "lantern", flyoutOpen: false });
  });
  test("in Judge, Compare stays on", () => {
    expect(pickLight({ ...s, tool: "compare" }, "overcast", true).tool).toBe("compare");
  });
  test("stage side effects", () => {
    expect(afterStageChange(s, "bake", "judge").tool).toBe("compare");
    expect(afterStageChange({ ...s, tool: "compare" }, "judge", "export").tool).toBe("orbit");
    expect(afterStageChange({ ...s, tool: "wire" }, "judge", "export").tool).toBe("wire");
    expect(afterStageChange(s, "bake", "reduce").flyoutOpen).toBe(false);
  });
  test("status tag", () => {
    expect(viewportMode({ ...s, tool: "wire" })).toBe("WIRE");
    expect(viewportMode(s)).toBe("NOON SUN");
  });
});
