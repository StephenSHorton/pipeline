// What the hardware banner and Settings, This Mac show (docs/decisions.md D32). The sentences themselves come from the
// core (core/src/hardware.rs), so the banner, Settings and the download panel never disagree; this file only picks.
import type { HardwareReport } from "../../api/contract";

/** The banner stands when this Mac has something to warn about and the person has not closed it for these facts. */
export function bannerShown(r: HardwareReport | null): boolean {
  return !!r && r.warnings.length > 0 && !r.dismissed;
}

/** The banner's one link: to Settings, where every fact stands. */
export function moreLabel(r: HardwareReport): string {
  const more = r.warnings.length - 1;
  return more > 0 ? `${more} more in Settings` : "See this Mac in Settings";
}

/** What the download panel says about this Mac for one model, before Download (empty: nothing to say). */
export function modelFit(r: HardwareReport | null, id: string): string[] {
  return r?.models.find((m) => m.id === id)?.say ?? [];
}

/** Rows that warn, for the Settings heading's count. */
export function warnCount(r: HardwareReport): number {
  return r.rows.filter((x) => x.warn).length;
}
