// The words the Light Table parts show for the versions contract (docs/design-ui.md, "Screens"). Plain functions so
// bun tests cover them. The app says "Version N", never "take".
import type { CheckCounts, Pin, SetPiece, Version, VersionState } from "../api/contract";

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

/** "Dec 13, 4:18 PM". */
export function dayTime(at: string): string {
  return `${new Date(at).toLocaleDateString("en-US", { month: "short", day: "numeric" })}, ${time12(at)}`;
}

/**
 * The core's plain message on a version ("No agent is set up", a failure), shown in its tile: only why it waits, failed
 * or stopped. A running or finished version's message (an agent's free text, "ok") is not shown.
 */
export function messageLine(v: Version): string | null {
  if (v.state === "running" || v.state === "done") return null;
  // the tile already says "failed" or "stopped"
  const m = (v.message ?? "").trim().replace(/^FAIL\s+/, "");
  return m && m.toLowerCase() !== v.state ? m : null;
}

/**
 * A row's day and time: when the version finished, or when it started if it has not. Today's say the time alone, another
 * year's say the year.
 */
export function rowTime(v: Pick<Version, "made" | "started">, today = new Date()): { day: string | null; time: string } {
  const at = v.made ?? v.started;
  if (!at) return { day: null, time: "" };
  const d = new Date(at);
  if (d.toDateString() === today.toDateString()) return { day: null, time: time12(d) };
  const year = d.getFullYear() === today.getFullYear() ? {} : { year: "numeric" as const };
  return { day: d.toLocaleDateString("en-US", { month: "short", day: "numeric", ...year }), time: time12(d) };
}

/**
 * An asset's folder name as words: "an-old-wooden-cart" is "An old wooden cart". For showing only: the folder, the files
 * and the game files keep their names.
 */
export function assetWords(name: string): string {
  const w = name.replace(/[-_]+/g, " ").replace(/\s+/g, " ").trim();
  return w ? w[0]!.toUpperCase() + w.slice(1) : name;
}

/** What a version that is not finished is doing, or how it ended; a finished one needs no word. */
export function stateWord(v: Pick<Version, "state">): string | null {
  return { running: "Making", waiting_for_agent: "Waiting for an agent", failed: "Failed", stopped: "Stopped", done: null }[v.state];
}

/**
 * The quiet word under the right picture: "Checks passed" for a finished version with no failed check (its warnings are in
 * the list it opens), else how many failed. A version that never finished did not pass: "Checks so far".
 */
export function checksWord(c: CheckCounts | null, state: VersionState | null): string | null {
  if (!c || c.ok + c.warn + c.fail === 0) return null;
  if (c.fail) return `${c.fail} ${c.fail === 1 ? "check" : "checks"} failed`;
  return state === "done" ? "Checks passed" : "Checks so far";
}

/** "97 ok · 3 warnings · 0 failed". */
export function checksCount(c: CheckCounts): string {
  return [`${c.ok} ok`, c.warn ? `${c.warn} ${c.warn === 1 ? "warning" : "warnings"}` : null, `${c.fail} failed`].filter(Boolean).join(" · ");
}

/** Something warned or failed: the run log has the lines to read. */
export function checksToRead(c: CheckCounts | null): boolean {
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
  if (p.to_judge != null) return "waiting for you";
  if (p.accepted != null) return `Version ${p.accepted} · accepted`;
  if (p.state === "failed") return "failed";
  if (p.state === "stopped") return "stopped";
  // one he went back to: nothing waits, and nothing is accepted
  if (p.latest != null) return `Version ${p.latest} · not accepted`;
  return "no versions yet";
}

/** The answer to Make new while a make runs: what is kept, and when to press again. */
export function oneAtATime(asset: string, kept: "words" | "file"): string {
  return `One make runs at a time. Your ${kept === "file" ? "file is" : "words are"} kept: press Make new when ${assetWords(asset)} is done.`;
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

/** What a drawn sheet's concept.json says, as the Sheets tab shows it (docs/generator.md 8; stages/concept/run.py). */
export type ConceptJson = {
  views?: { id: string; mirrored_from?: string }[];
  left_out?: { id: string; flaws?: string[] }[];
  /** The view drawn facing the wrong way and replaced by the opposite side's picture, mirrored. */
  mirrored?: string | null;
  /** The one good side view was drawn in the other one's place: it is used there, and mirrored for its own side. */
  turned?: string | null;
  /** Both side views face one way and the front and back views say which: the kept one. null: they do not say. */
  sides_face?: string | null;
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
  repeat: "shows the back or front again, not the side",
};

const NOT_CHECKED: Record<string, string> = { facing: "which way it faces", likeness: "likeness to the picture" };

/** One flaw code in words: "small:right" is "right view is too small in its panel", "side" the sides disagree. */
export function flawWords(code: string): string {
  const [kind, view] = code.split(":", 2) as [string, string?];
  if (view && VIEW_FLAW[kind]) return `${view} view ${VIEW_FLAW[kind]}`;
  if (kind === "colour") return "the views' colours disagree";
  if (kind === "side") return "the left and right views do not match";
  if (kind === "height") return "the views stand at different heights";
  if (kind === "quarters") return "split in plain quarters (no clear gaps)";
  if (kind === "cloudy") return "the ground is cloudy";
  if (kind === "repeat") return "a side looks the same as the back or front (fine for a box)";
  if (kind === "shadow") return "a shadow under the subject";
  return code.replace(/[_:]/g, " ");
}

/** The Sheets tab's lines for one drawing: its flaws and what was left out, or that the four views agree. */
export function sheetLines(c: ConceptJson | null): string[] {
  if (!c) return [];
  const out: string[] = [];
  const said = new Set<string>();
  for (const l of c.left_out ?? []) {
    const why = l.flaws ?? [];
    for (const f of why) said.add(f);
    out.push(`left out ${l.id}${why.length ? `: ${why.map(flawWords).join(", ")}` : ""}`);
  }
  for (const f of c.flaws ?? []) if (!said.has(f)) out.push(flawWords(f));
  if (c.turned)
    out.push(
      `${c.turned} view was drawn facing the wrong way: used as the ${c.turned === "left" ? "right" : "left"} view, and mirrored`,
    );
  else if (c.mirrored)
    out.push(
      // sides_face is null when nothing in the sheet says which side is right; sheets from before it was read lack it
      `${c.mirrored} view is the ${c.mirrored === "left" ? "right" : "left"} one mirrored${c.sides_face === null ? ", a guess: look which way the sides face" : ""}`,
    );
  for (const n of c.notes ?? []) out.push(`note: ${flawWords(n)}`);
  if (!out.length) out.push(c.consistent === false ? "the views do not agree" : "four views agree");
  if (c.not_checked?.length) out.push(`not checked: ${c.not_checked.map((n) => NOT_CHECKED[n] ?? n).join(", ")}`);
  return out;
}
