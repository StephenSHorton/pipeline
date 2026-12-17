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
  });

  test("its link counts what else Settings shows", () => {
    expect(moreLabel(H.M1_16)).toBe("See this Mac in Settings");
    expect(moreLabel(H.MANY)).toBe(`${H.MANY.warnings.length - 1} more in Settings`);
    expect(warnCount(H.MAC_128)).toBe(0);
    expect(warnCount(H.MANY)).toBeGreaterThan(2);
  });

  test("the download panel gets each model's own lines, and none for a model with nothing to say", () => {
    expect(modelFit(H.INTEL, "qwen-image-2512")).toEqual(["This model needs Apple Silicon, so it will not run on this Mac."]);
    expect(modelFit(H.MAC_128, "qwen-image-2512")).toEqual([]);
    expect(modelFit(null, "trellis2")).toEqual([]);
  });

  test("no sentence names a time", () => {
    for (const r of Object.values(H)) {
      const all = [...r.warnings.map((w) => w.say), ...r.rows.map((x) => x.say), ...r.models.flatMap((m) => m.say)];
      for (const s of all) expect(s).not.toMatch(/\b(seconds?|minutes?|hours?|days?|weeks?)\b/i);
    }
  });
});
