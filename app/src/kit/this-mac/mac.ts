// What the hardware banner and Settings, This Mac show (docs/decisions.md D32). The sentences themselves come from the
// core (core/src/hardware.rs), so the banner, Settings and the download panel never disagree; this file only picks.
import type { FitLine, HardwareReport } from "../../api/contract";

/** The banner stands when this Mac has something to warn about and the person has not closed it for these facts. */
export function bannerShown(r: HardwareReport | null): boolean {
  return !!r && r.warnings.length > 0 && !r.dismissed;
}

/** The banner's one link: to Settings, where every fact stands. It counts the rows Settings marks besides the one the
 * banner says (one disk too full for both models and sets is one warning but two marked rows). */
export function moreLabel(r: HardwareReport): string {
  const more = warnCount(r) - 1;
  return more > 0 ? `${more} more in Settings` : "See this Mac in Settings";
}

/** What the download panel says about this Mac for one model, before Download (empty: nothing to say). */
export function modelFit(r: HardwareReport | null, id: string): FitLine[] {
  return r?.models.find((m) => m.id === id)?.lines ?? [];
}

/** Rows that warn, for the Settings heading's count. */
export function warnCount(r: HardwareReport): number {
  return r.rows.filter((x) => x.warn).length;
}

/** The one line the agreements screen says about this Mac before Accept all: the banner's first warning, word for word
 * and red when it `fails`. Nothing when there is nothing to warn about. A closed banner does not hide it: the screen
 * comes before anything is set up, and only says it. */
export function agreementsLine(r: HardwareReport | null): FitLine | null {
  const w = r?.warnings[0];
  return w ? { say: w.say, fails: w.fails } : null;
}
