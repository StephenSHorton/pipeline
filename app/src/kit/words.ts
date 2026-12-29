// The words the Light Table parts show for the versions contract (docs/design-ui.md, "Screens"). Plain functions so
// bun tests cover them. The app says "Version N", never "take".
import type { CheckCounts, Pin, SetPiece, Version, VersionEntry, VersionState, Waiting } from "../api/contract";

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
 * What a make is doing, in plain words (D30): make-asset's sixteen steps as the six a person waits for. The step line, the
 * top bar and the set's pieces all use these.
 */
const STEP_WORD: Record<string, string> = {
  concept: "Drawing",
  generate: "Building in 3D",
  source: "Tidying",
  unspill: "Tidying",
  delight: "Tidying",
  match: "Tidying",
  parts: "Tidying",
  reduce: "Simplifying",
  unwrap: "Simplifying",
  bake: "Painting",
  inspect: "Painting",
  master: "Saving game files",
  sbox: "Saving game files",
  unreal: "Saving game files",
  roblox: "Saving game files",
  verify: "Saving game files",
};

export const READING = "Reading your note";

export const stepWord = (step: string): string => STEP_WORD[step] ?? step;

/** "45 s", "4 min 12 s", "1 h 5 min". */
export function span(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  if (s < 60) return `${s} s`;
  if (s < 3600) return `${Math.floor(s / 60)} min ${s % 60} s`;
  return `${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} min`;
}

/**
 * How long a stretch of a make has run, and what it took before: "4 min 12 s so far, usually 12 to 18 min". What it took,
 * never a time left (docs/design-ui.md).
 */
export function soFar(started: number, usual: [number, number] | null, now = Date.now()): string {
  const said = `${span(now / 1000 - started)} so far`;
  if (!usual) return said;
  const [unit, by] = usual[1] < 120 ? ["s", 1] : ["min", 60];
  const [low, high] = usual.map((v) => Math.max(1, Math.round(v / by)));
  return `${said}, usually ${low === high ? `about ${low}` : `${low} to ${high}`} ${unit}`;
}

/** "a", "a and b", "a, b and 2 more". */
function listed(l: string[]): string {
  if (l.length > 3) return `${l.slice(0, 2).join(", ")} and ${l.length - 2} more`;
  return l.length < 2 ? (l[0] ?? "") : `${l.slice(0, -1).join(", ")} and ${l[l.length - 1]}`;
}

/** The name of a waiting make: an asset's name as words, a new asset's own words, or its file's name. */
export const waitingName = (w: Pick<Waiting, "asset" | "name">): string => (w.asset ? assetWords(w.name) : w.name);

/** What a waiting make is, under its name. */
export function waitingWords(w: Waiting): string {
  if (!w.asset) return w.draws ? "New asset, 4 drawings to pick from" : "New asset";
  if (w.pick != null) return `Version ${w.again} from drawing ${w.pick}`;
  if (w.draws) return `4 more drawings for Version ${w.again}`;
  if (w.note) return `“${w.note}”`;
  if (w.again != null) return `Version ${w.again} again`;
  return w.size != null ? `New version at ${w.size} px` : "New version";
}

/** A name in a sentence about something else: a long description is cut after a whole word. */
export function shortName(name: string, max = 40): string {
  if (name.length <= max) return name;
  const cut = name.slice(0, max);
  const at = cut.lastIndexOf(" ");
  return `${cut.slice(0, at > max / 2 ? at : max).replace(/[\s,;:.]+$/, "")}…`;
}

/** When a make put in line now would start: "It starts when Hen is done." */
export function startsWhen(running: string | null, ahead: string[]): string {
  const l = [...new Set([...(running ? [running] : []), ...ahead])].map((n) => shortName(n));
  return l.length ? `It starts when ${listed(l)} ${l.length > 1 ? "are" : "is"} done.` : "It starts in a moment.";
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

/**
 * What a version that is not finished is doing, or how it ended; a finished one needs no word. A note being read is told
 * apart from one nobody can read (D30): only the second has something to say (`trouble`).
 */
/** The session row of an AI editing this asset (D36): "Claude Code is editing from Version 2". */
export const editingWords = (s: { by: string; from: number }): string => `${s.by} is editing from Version ${s.from}`;

/** The mark on a version an AI edited and saved: "Edited from Version 2 by Claude Code"; null for any other. */
export function editedWords(v: Pick<VersionEntry, "why" | "from">): string | null {
  if (v.why.kind !== "edit") return null;
  const from = v.why.from ?? v.from;
  return `Edited${from != null ? ` from Version ${from}` : ""} by ${v.why.by === "you" ? "you" : v.why.by}`;
}

export function stateWord(v: Pick<VersionEntry, "state" | "trouble">): string | null {
  if (v.state === "waiting_for_agent") return !v.trouble ? READING : v.trouble.get_claude ? "Needs Claude Code" : "Not started";
  return { waiting_for_pick: "Pick a drawing", running: "Making", failed: "Failed", stopped: "Stopped", done: null }[v.state];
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
export function newestFirst<V extends { n: number }>(vs: V[]): V[] {
  return [...vs].sort((a, b) => b.n - a.n);
}

const lowerFirst = (s: string) => s.charAt(0).toLowerCase() + s.slice(1);

/** How a piece of a set stands: its words, whether it waits on the person, and the versions to open it on. */
export type PieceStand = { words: string; needs: boolean; bad?: boolean; before: number | null; now: number | null };

/**
 * What stands under a piece, in the Pieces and the Lineup tab, by the rules of Needs you: "Ready to judge · Version 3",
 * "Version 4 failed", "Making · painting", "Version 3 · accepted". `inLine`: a make of it waits in line, so its failure or
 * unread note has its answer already.
 */
export function pieceStand(p: SetPiece, inLine = false): PieceStand {
  const plain = { needs: false, before: null, now: null };
  if (p.making || p.state === "running") return { ...plain, words: p.making_step ? `Making · ${lowerFirst(stepWord(p.making_step))}` : "Making" };
  // a note nobody could read; the newest one when there are more
  if (p.state === "waiting_for_agent" && !inLine) return { words: `Version ${p.latest} not started`, needs: true, before: null, now: p.latest };
  if (p.to_pick && !inLine) return { words: `Pick a drawing · Version ${p.to_pick.n}`, needs: true, before: null, now: p.to_pick.n };
  // a finished version to judge, even under a newer failed one
  if (p.to_judge != null) return { words: `Ready to judge · Version ${p.to_judge}`, needs: true, before: p.accepted, now: p.to_judge };
  if (inLine) return { ...plain, words: "Waiting in line" };
  if (p.failed) return { words: `Version ${p.failed.n} ${p.failed.closed ? "was cut off" : "failed"}`, needs: true, bad: !p.failed.closed, before: null, now: p.failed.n };
  if (p.accepted != null) return { ...plain, words: `Version ${p.accepted} · accepted` };
  if (p.latest == null) return { ...plain, words: "No versions yet" };
  // one he went back to: nothing waits, and nothing is accepted
  return { ...plain, words: p.state === "stopped" ? `Version ${p.latest} stopped` : `Version ${p.latest} · not accepted` };
}

const byName = new Intl.Collator("en", { numeric: true, sensitivity: "base" });

/** The set's pieces as its Pieces tab lists them: what waits on the person first, then what is being made, then by name. */
export function pieceOrder<P extends { name: string; stand: PieceStand; making: boolean }>(ps: P[]): P[] {
  const rank = (p: P) => (p.stand.needs ? 0 : p.making ? 1 : 2);
  return [...ps].sort((a, b) => rank(a) - rank(b) || byName.compare(a.name, b.name));
}

/** A set in a sentence: "the farm set", but "My set", whose name says it is one. */
export function setWords(name: string): string {
  return /\bset( \d+)?$/i.test(name.trim()) ? name.trim() : `the ${name.trim()} set`;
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
  /** The creature pose the words gave; null for a thing. */
  kind?: string | null;
  /** How far each side view was drawn from square-on, in degrees. Sheets from before it was measured lack it. */
  angles?: Record<string, number | null>;
  consistent?: boolean;
  seed?: number;
};

const VIEW_FLAW: Record<string, string> = {
  empty: "is empty",
  pieces: "is in pieces",
  small: "is too small in its panel",
  repeat: "shows the back or front again, not the side",
  angle: "is drawn at an angle, not straight from the side",
  cut: "is cut off at the edge of its picture",
  touch: "runs into the view beside it",
};

const NOT_CHECKED: Record<string, string> = { facing: "which way it faces", likeness: "likeness to the picture", angle: "whether the sides are seen straight on", opposite: "whether the two sides face opposite ways", placed: "whether each side faces its own way" };

/** One flaw code in words: "small:right" is "right view is too small in its panel", "side" the sides disagree. */
export function flawWords(code: string): string {
  const [kind, view] = code.split(":", 2) as [string, string?];
  if (view && VIEW_FLAW[kind]) return `${view} view ${VIEW_FLAW[kind]}`;
  if (kind === "colour") return "the views' colours disagree";
  if (kind === "side") return "the left and right views do not match";
  if (kind === "swapped") return "the left and right views were drawn in each other's place, and are swapped back";
  if (kind === "height") return "the views stand at different heights";
  if (kind === "quarters") return "split in plain quarters (no clear gaps)";
  if (kind === "crossed") return "a view reached over the line to the next one: each was cut out whole";
  if (kind === "cloudy") return "the ground is cloudy";
  if (kind === "repeat") return "a side looks the same as the back or front (fine for a box)";
  if (kind === "shadow") return "a shadow under the subject";
  return code.replace(/[_:]/g, " ");
}

/** What is wrong with one drawing, a line each: its flaws, what was left out, what was mirrored. None when nothing is. */
export function flawLines(c: ConceptJson | null): string[] {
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
  return out;
}

/** The same beside a drawing to pick from (D74), short: a view that is not built from says its name once. */
export function pickLines(c: ConceptJson | null): string[] {
  const out = (c?.left_out ?? []).map(({ id, flaws = [] }) => {
    const why = flaws.map((f) => flawWords(f).replace(new RegExp(`^${id} view (is )?`), ""));
    return `${id} view is not used${why.length ? `: ${why.join(", ")}` : ""}`;
  });
  return [...out, ...flawLines(c).filter((l) => !l.startsWith("left out "))];
}

/** The Sheets tab's lines for one drawing: what is wrong with it, or that the four views agree. */
export function sheetLines(c: ConceptJson | null): string[] {
  if (!c) return [];
  const out = flawLines(c);
  for (const n of c.notes ?? []) out.push(`note: ${flawWords(n)}`);
  const angles = Object.values(c.angles ?? {});
  const unmeasured = !!c.kind && (!angles.length || angles.includes(null)); // a creature's sides may be three-quarter views
  if (!out.length) out.push(c.consistent === false ? "the views do not agree" : (c.not_checked ?? []).includes("opposite") ? "the four drawings look like one subject" : unmeasured || (c.not_checked ?? []).includes("placed") ? "four views match each other" : "four views agree");
  const open = [...(c.not_checked ?? [])];
  if (unmeasured && !open.includes("angle")) open.push("angle");
  if (open.length) out.push(`not checked: ${open.map((n) => NOT_CHECKED[n] ?? n).join(", ")}`);
  return out;
}
