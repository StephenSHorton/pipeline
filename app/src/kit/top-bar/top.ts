import type { PendingShow, Presentation } from "../../api/contract";
import { assetWords } from "../words";

/** "Pipeline Lead wants to show you Hen, Version 4 against 5". */
export function showLine(s: PendingShow): string {
  const name = assetWords(s.name);
  if (s.before != null && s.now != null) return `${s.by} wants to show you ${name}, Version ${s.before} against ${s.now}`;
  if (s.now != null) return `${s.by} wants to show you ${name}, Version ${s.now}`;
  return `${s.by} wants to show you ${name}`;
}

/** "Claude Code wants to show you “The back no longer squeezes”": its title in full, whatever its length. */
export const presentLine = (p: Pick<Presentation, "by" | "title">): string => `${p.by} wants to show you “${p.title}”`;

/** The running make in full: "Hen · Version 5 · bake maps · 2:14". */
export function statusLine(asset: string, n: number, step: string | null, seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = String(Math.floor(seconds % 60)).padStart(2, "0");
  return [assetWords(asset), `Version ${n}`, step?.toLowerCase(), `${m}:${s}`].filter(Boolean).join(" · ");
}
