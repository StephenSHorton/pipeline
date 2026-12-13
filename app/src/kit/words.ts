// The words the Light Table parts show for the versions contract (docs/design-ui.md, "Screens"). Plain functions so
// bun tests cover them. The app says "Version N", never "take".
import type { CheckCounts, Pin, SetPiece, Version } from "../api/contract";

/** Whole degrees in 0..359, for the light and turn sliders. */
export function wrapDeg(d: number): number {
  return ((Math.round(d) % 360) + 360) % 360;
}

/** "72°", in mono next to the light and turn sliders. */
export function deg(d: number): string {
  return `${wrapDeg(d)}°`;
}

/** The pin chip and the view-controls readout share this: "Light 72° · turn 105°". */
export function pinLabel(light: number, turn: number): string {
  return `Light ${deg(light)} · turn ${deg(turn)}`;
}

export function makePin(light: number, turn: number): Pin {
  return { light_deg: wrapDeg(light), turn_deg: wrapDeg(turn), label: pinLabel(light, turn) };
}

/** 12-hour clock time in the machine's zone: "4:18 PM". */
export function time12(at: Date | string): string {
  const d = typeof at === "string" ? new Date(at) : at;
  const h = d.getHours();
  const m = String(d.getMinutes()).padStart(2, "0");
  return `${h % 12 === 0 ? 12 : h % 12}:${m} ${h < 12 ? "AM" : "PM"}`;
}

function value(v: unknown): string {
  return typeof v === "number" ? v.toLocaleString("en-US") : typeof v === "string" ? v : JSON.stringify(v);
}

function changeText(c: Version["settings_change"][number]): string {
  return `${c.path} ${value(c.from)} to ${value(c.to)}, ${c.reason}`;
}

/** Why a version exists, in Stephen's words or the agent's. */
export function whyText(v: Version): string {
  if (v.state === "waiting_for_agent") return "Waiting for an agent to read your note";
  const c = v.settings_change[0];
  if (c) return `Settings: ${changeText(c)}`;
  if (v.why.kind === "first") return v.why.text;
  if (v.why.by === "you") return `You said: ${v.why.text}`;
  return `${v.why.by}: ${v.why.text}`;
}

/** The second and later settings changes of a version, one line each. */
export function moreChanges(v: Version): string[] {
  return v.state === "waiting_for_agent" ? [] : v.settings_change.slice(1).map(changeText);
}

/**
 * The core's plain message on a version ("No agent is set up", a failure), shown under the row: only why it waits,
 * failed or stopped. A running or finished version's message (an agent's free text, "ok") is not shown.
 */
export function messageLine(v: Version): string | null {
  if (v.state === "running" || v.state === "done") return null;
  return v.message?.trim() ? v.message.trim() : null;
}

/**
 * A row's text split into runs, with every number in its own mono run (design-ui.md: every number is mono):
 * "relief 0.5 to 0.8" gives "relief ", "0.5" (mono), " to ", "0.8" (mono). Digits inside a word (colour_bits6,
 * hen_v2) stay with the word.
 */
export function numberRuns(text: string): { text: string; mono: boolean }[] {
  const out: { text: string; mono: boolean }[] = [];
  const re = /(?<![\w.])-?\d+(?:,\d{3})*(?:\.\d+)?°?(?![\w])/g;
  let at = 0;
  for (const m of text.matchAll(re)) {
    if (m.index! > at) out.push({ text: text.slice(at, m.index), mono: false });
    out.push({ text: m[0], mono: true });
    at = m.index! + m[0].length;
  }
  if (at < text.length) out.push({ text: text.slice(at), mono: false });
  return out;
}

/** The note a "waiting" or "settings" row was made from, shown under the row's main line when it says something else. */
export function noteLine(v: Version): string | null {
  if (v.state === "waiting_for_agent" || v.settings_change.length) return v.note ? `You said: ${v.note}` : null;
  return null;
}

/** The time column of a version row: its 12-hour time, or what it is doing. */
export function rowTime(v: Version): string {
  if (v.state === "running") return "making";
  if (v.state === "waiting_for_agent") return "waiting";
  if (v.state === "failed") return "failed";
  if (v.state === "stopped") return "stopped";
  return v.made ? time12(v.made) : "";
}

/** "46 ok · 0 failed", plus warnings when there are any. */
export function checksLine(c: CheckCounts | null): string {
  if (!c) return "No checks yet";
  return [`${c.ok} ok`, c.warn ? `${c.warn} warned` : null, `${c.fail} failed`].filter(Boolean).join(" · ");
}

/** The checks open a list only when something warned or failed. */
export function checksOpenable(c: CheckCounts | null): boolean {
  return !!c && c.warn + c.fail > 0;
}

/** Newest first. */
export function newestFirst(vs: Version[]): Version[] {
  return [...vs].sort((a, b) => b.n - a.n);
}

/** Under each piece of the lineup: "Version 3 · accepted", "making · bake maps", "waiting for you". */
export function pieceWords(p: SetPiece): string {
  if (p.making || p.state === "running") return p.making_step ? `making · ${p.making_step.toLowerCase()}` : "making";
  if (p.state === "waiting_for_agent") return "waiting for an agent";
  // a finished version to judge, even under a newer failed one (the same rule as Needs you)
  if (p.to_judge != null || (p.state === "done" && p.latest != null && p.latest !== p.accepted)) return "waiting for you";
  if (p.accepted != null) return `Version ${p.accepted} · accepted`;
  if (p.state === "failed") return "failed";
  if (p.state === "stopped") return "stopped";
  return "no versions yet";
}

/** "One make at a time: hen Version 5 is running". */
export function oneAtATime(asset: string, n: number): string {
  return `One make at a time: ${asset} Version ${n} is running`;
}

export const NO_GENERATOR = "No generator is set up yet";

const MODEL_EXT = ["glb", "gltf", "obj", "ply", "stl", "fbx", "usdz"];
const PICTURE_EXT = ["png", "jpg", "jpeg", "webp", "heic", "gif", "tif", "tiff"];

/** What was dropped on the Make field: a dense model starts a make; a picture waits for a generator. */
export function dropKind(name: string): "model" | "picture" | "other" {
  const ext = name.split(".").pop()?.toLowerCase() ?? "";
  if (MODEL_EXT.includes(ext)) return "model";
  if (PICTURE_EXT.includes(ext)) return "picture";
  return "other";
}
