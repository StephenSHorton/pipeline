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
  if (v.why.kind === "note") return `${saidBy(v.why.by)} said: ${v.why.text}`;
  return `${v.why.by === "you" ? "You" : v.why.by}: ${v.why.text}`;
}

/** Who wrote a note: "You" for Stephen's own, else the agent's name ("Pipeline Lead"). */
export function saidBy(by: string | null | undefined): string {
  return !by || by === "you" ? "You" : by;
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
  if (v.state === "waiting_for_agent" || v.settings_change.length) return v.note ? `${saidBy(v.why.by)} said: ${v.note}` : null;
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

const MODEL_EXT = ["glb", "gltf", "obj", "ply", "stl", "fbx", "usdz"];
/** Pictures the generator reads (docs/generator.md 9.1). */
const PICTURE_EXT = ["png", "jpg", "jpeg", "webp"];
/** Pictures it does not: the core answers "Save it as PNG or JPEG first". */
const OTHER_PICTURE_EXT = ["heic", "heif", "gif", "tif", "tiff", "bmp", "avif"];

/**
 * What was dropped on the Make field: a dense model or a picture starts a make (the core decides what each needs);
 * a picture type the generator cannot read is refused in words before anything is sent.
 */
export function dropKind(name: string): "model" | "picture" | "other-picture" | "other" {
  const ext = name.split(".").pop()?.toLowerCase() ?? "";
  if (MODEL_EXT.includes(ext)) return "model";
  if (PICTURE_EXT.includes(ext)) return "picture";
  if (OTHER_PICTURE_EXT.includes(ext)) return "other-picture";
  return "other";
}

export const SAVE_AS_PNG = "Save it as PNG or JPEG first";

/** What a drawn sheet's concept.json says, as the Sheets tab shows it (docs/generator.md 8). */
export type ConceptJson = {
  views?: { id: string }[];
  left_out?: (string | { id?: string; view?: string; flaw?: string })[];
  flaws?: string[];
  notes?: string[];
  not_checked?: string[];
  consistent?: boolean;
  seed?: number;
};

const VIEW_FLAW: Record<string, string> = {
  empty: "is empty",
  pieces: "is in pieces",
  small: "is too small in its panel",
};

/** One flaw code in words: "small:right" is "right view is too small in its panel", "side" the sides disagree. */
export function flawWords(code: string): string {
  const [kind, view] = code.split(":", 2) as [string, string?];
  if (view && VIEW_FLAW[kind]) return `${view} view ${VIEW_FLAW[kind]}`;
  if (kind === "colour") return "the views' colours disagree";
  if (kind === "side") return "the left and right views do not match";
  if (kind === "height") return "the views stand at different heights";
  if (kind === "quarters") return "split in plain quarters (no clear gaps)";
  if (kind === "cloudy") return "the ground is cloudy";
  if (kind === "shadow") return "a shadow under the subject";
  return code.replace(/[_:]/g, " ");
}

/** The Sheets tab's lines for one drawing: its flaws and what was left out, or that the four views agree. */
export function sheetLines(c: ConceptJson | null): string[] {
  if (!c) return [];
  const out: string[] = [];
  for (const l of c.left_out ?? []) {
    if (typeof l === "string") out.push(`left out ${l}`);
    else out.push(`left out ${l.id ?? l.view ?? "a view"}${l.flaw ? `: ${flawWords(l.flaw)}` : ""}`);
  }
  for (const f of c.flaws ?? []) out.push(flawWords(f));
  for (const n of c.notes ?? []) out.push(`note: ${flawWords(n)}`);
  if (!out.length) out.push(c.consistent === false ? "the views do not agree" : "four views agree");
  if (c.not_checked?.length) out.push(`not checked: ${c.not_checked.join(", ")}`);
  return out;
}
