import type { PendingShow } from "../../api/contract";

/** "Pipeline Lead wants to show you hen, Version 4 against 5". */
export function showLine(s: PendingShow): string {
  if (s.before != null && s.now != null) return `${s.by} wants to show you ${s.name}, Version ${s.before} against ${s.now}`;
  if (s.now != null) return `${s.by} wants to show you ${s.name}, Version ${s.now}`;
  return `${s.by} wants to show you ${s.name}`;
}

/** The running line: "hen · Version 5 · bake maps · 2:14". */
export function statusLine(asset: string, n: number, step: string | null, seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = String(Math.floor(seconds % 60)).padStart(2, "0");
  return [asset, `Version ${n}`, step?.toLowerCase(), `${m}:${s}`].filter(Boolean).join(" · ");
}
