import { describe, expect, test } from "bun:test";
import { SAMPLE_HARDWARE } from "../../api/samples";
import type { HardwareReport } from "../../api/contract";
import { bannerShown, modelFit, moreLabel, warnCount } from "./mac";

const H = SAMPLE_HARDWARE as Record<keyof typeof SAMPLE_HARDWARE, HardwareReport>;

describe("the hardware banner (D32)", () => {
  test("stands on a Mac with something to warn about, and not on one that should be fine", () => {
    expect(bannerShown(H.M1_16)).toBe(true);
    expect(bannerShown(H.M3_PRO_36)).toBe(true);
    expect(bannerShown(H.INTEL)).toBe(true);
    expect(bannerShown(H.LOW_DISK)).toBe(true);
    expect(bannerShown(H.OLD_MACOS)).toBe(true);
    expect(bannerShown(H.MAC_64)).toBe(false);
    expect(bannerShown(H.MAC_128)).toBe(false);
    expect(bannerShown(null)).toBe(false);
  });

  test("closed for these facts, it does not stand", () => {
    expect(bannerShown({ ...H.M1_16, dismissed: true })).toBe(false);
  });

  test("says the worst first: Intel before memory", () => {
    expect(H.INTEL.warnings[0]!.kind).toBe("chip");
    expect(H.INTEL.warnings[0]!.fails).toBe(true);
    expect(H.M1_16.warnings[0]!.say).toContain("will likely fail or be very slow");
    expect(H.M3_PRO_36.warnings[0]!.say).toContain("may be very slow or fail");
    expect(H.LOW_DISK.warnings[0]!.say).toContain("about 111 GB");
    expect(H.INTEL.warnings.map((w) => w.kind)).toEqual(["chip"]);
  });

  test("its link counts the other rows Settings marks", () => {
    expect(moreLabel(H.M1_16)).toBe("See this Mac in Settings");
    // one disk too full for models and sets: one warning, two marked rows
    expect(moreLabel(H.MANY)).toBe(`${warnCount(H.MANY) - 1} more in Settings`);
    expect(moreLabel(H.MANY)).toBe("3 more in Settings");
    expect(warnCount(H.MAC_128)).toBe(0);
    expect(warnCount(H.MANY)).toBeGreaterThan(2);
  });

  test("the download panel gets each model's own lines, and none for a model with nothing to say", () => {
    expect(modelFit(H.INTEL, "qwen-image-2512")).toEqual([{ say: "This model needs Apple Silicon, so it will not run on this Mac.", fails: true }]);
    expect(modelFit(H.INTEL, "trellis2")).toEqual([{ say: "Building in 3D has never been tried on an Intel Mac.", fails: false }]);
    expect(modelFit(H.MAC_128, "qwen-image-2512")).toEqual([]);
    expect(modelFit(null, "trellis2")).toEqual([]);
  });

  test("what will not work at all is red everywhere it is said, not only in the banner", () => {
    for (const r of [H.INTEL, H.OLD_MACOS, H.MANY]) {
      const fails = r.warnings.find((w) => w.fails)!;
      expect(r.rows.some((x) => x.warn && x.fails)).toBe(true);
      expect(fails).toBeTruthy();
    }
    expect(modelFit(H.OLD_MACOS, "qwen-image-2512").every((l) => l.fails)).toBe(true);
    expect(H.M1_16.rows.some((x) => x.fails)).toBe(false);
  });

  test("on Intel, memory is not called enough for a step that cannot run there", () => {
    const memory = H.INTEL.rows.find((x) => x.label === "Memory")!;
    expect(memory.say).not.toContain("enough");
  });

  test("no sentence names a time", () => {
    for (const r of Object.values(H)) {
      const all = [...r.warnings.map((w) => w.say), ...r.rows.map((x) => x.say), ...r.models.flatMap((m) => m.lines.map((l) => l.say))];
      for (const s of all) expect(s).not.toMatch(/\b(seconds?|minutes?|hours?|days?|weeks?)\b/i);
    }
  });
});
