// What is said in a presentation and shown of its measurements (docs/decisions.md D79), free of React and three.js so bun
// tests cover it: the marks' order, the times, the numbers in words, a row's measured clip and the timeline's curves.
import type { Ask, HeatKind, Mark, Measured, MeasuredClip, MeasuredSide, Presentation, Side } from "../../api/contract";
import { KIND, KINDS } from "./explain/rules";
import type { Paint } from "./explain/types";

export const HEAT_WORD: Record<HeatKind, string> = { stretch: "Stretch", moved: "Moved", twitch: "Twitch", folded: "Folded in" };

/** What the person can do; each is refused in words. */
export type Talk = {
  mark(m: import("../../api/contract").NewMark): Promise<Mark>;
  say(text: string, mark: number | null): Promise<unknown>;
  change(mark: number, change: { text?: string; done?: boolean; remove?: true }): Promise<unknown>;
  answer(item: number | null, answer: { pick: string | null; text: string | null }): Promise<unknown>;
};

// ---- who says what, when ----

/** 4:05 PM today, else Dec 29, 4:05 PM. */
export function timeSaid(iso: string, now: Date = new Date()): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const t = d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
  return d.toDateString() === now.toDateString() ? t : `${d.toLocaleDateString("en-US", { month: "short", day: "numeric" })}, ${t}`;
}

/** Beside the agent's name: does it wait for the person's word, or has it read all of it? */
export const heardWord = (p: Pick<Presentation, "listening" | "said" | "heard">): "Listening" | "Read" | null => (p.listening ? "Listening" : p.said > 0 && p.heard >= p.said ? "Read" : null);

/** There is something to read or to answer at the side. */
export const saysAnything = (p: Pick<Presentation, "ask" | "marks" | "talk">): boolean => !!p.ask || p.marks.length > 0 || p.talk.length > 0;

/** Of two answers the newer; the same count may still differ in `listening`, so the later one wins. */
export const newer = (had: Presentation | null, got: Presentation): Presentation => (had && had.id === got.id && had.rev > got.rev ? had : got);

/** The mark the walk goes to next: those not done, or every one when all are. Round the end it starts again. */
export function walkTo(marks: Mark[], open: string | null, by: 1 | -1): Mark | null {
  const left = marks.filter((m) => !m.done || m.id === open);
  const list = left.some((m) => !m.done) ? left : marks;
  if (!list.length) return null;
  const at = list.findIndex((m) => m.id === open);
  return list[at < 0 ? (by > 0 ? 0 : list.length - 1) : (at + by + list.length) % list.length]!;
}

/** What is drawn of a row's marks: those with paint, not done, for the clip that plays. */
export const paintsOf = (marks: Mark[], row: number, clip: string | null): Paint[] =>
  marks.filter((m) => m.item === row + 1 && !m.done && m.spots.length > 0 && (m.clip == null || m.clip === clip)).map(({ id, n, who, side, spots }) => ({ key: id, n, who, side, spots }));

/** Pressing the picked option again takes the pick back; words stay as they are. */
export const answered = (ask: Ask, option: string): { pick: string | null; text: string | null } => ({ pick: ask.answer?.pick === option ? null : option, text: ask.answer?.text ?? null });

// ---- what was measured ----

/** Two figures: 12, 5.8, 0.11. */
const round = (v: number) => (Math.abs(v) >= 9.95 ? String(Math.round(v)) : v.toFixed(Math.abs(v) >= 0.995 ? 1 : 2).replace(/\.?0+$/, ""));
/** 1.72×, or 2.9%. */
export const valueWords = (kind: HeatKind, v: number | null): string => (v == null ? "–" : KIND[kind].unit === "x" ? `${v.toFixed(2)}×` : `${round(v)}%`);

/** The kind a mark's line is about: its own, else the heat map that is on, else the first that was measured there. */
export function markNumbers(m: Mark, heat: HeatKind | null): string | null {
  const kind = [m.heat, heat, ...KINDS].find((k) => k && m.numbers[k]);
  if (!kind) return null;
  const { before, now } = m.numbers[kind]!;
  if (before == null && now == null) return null;
  // how far a place moved is one number, not a before and a now
  if (kind === "moved" || before == null || before === now) return `${HEAT_WORD[kind]} ${valueWords(kind, now ?? before)}`;
  // one word to the line breaks: a number never stands alone on the next line
  return `${HEAT_WORD[kind]} ${valueWords(kind, before)} → ${valueWords(kind, now)}`.replaceAll(" ", "\u00a0");
}

export const clipMeasured = (m: Measured | undefined, clip: string | null): MeasuredClip | null => m?.clips.find((c) => c.clip === clip) ?? null;
const sidesOf = (c: MeasuredClip): MeasuredSide[] => [c.before, c.now].filter((s): s is MeasuredSide => !!s);
const coming = (m: Measured) => m.state === "waiting" || m.state === "measuring";

/** The kinds any row has, in one order; and whether more may come. */
export function heatKinds(measured: Measured[] | null): { kinds: HeatKind[]; coming: boolean } {
  const all = (measured ?? []).flatMap((m) => m.clips.flatMap(sidesOf));
  return { kinds: KINDS.filter((k) => all.some((s) => s.kinds[k])), coming: (measured ?? []).some(coming) };
}

/** One quiet line under a row's name while a heat map is on: what was measured, that it still is, or why not. */
export function heatNote(m: Measured | undefined, clip: string | null, kind: HeatKind): string | null {
  if (!m) return null;
  const c = clipMeasured(m, clip);
  if (!c) return coming(m) ? "Measuring" : (m.why ?? null);
  const [b, n] = [c.before?.kinds[kind], c.now.kinds[kind]];
  if (!b && !n) return c.now.missing[kind] ?? c.before?.missing[kind] ?? c.now.why ?? c.before?.why ?? null;
  const word = HEAT_WORD[kind];
  if (kind === "moved") return `${word} ${round((n ?? b)!.mean)}%`;
  // a share of the skin: a mark's numbers are how bad the one place is
  if (!b || !n) return `${word} ${round((b ?? n)!.mean)}% of skin`;
  return `${word} ${round(b.mean)} → ${round(n.mean)}% of skin`;
}

export type Curve = { side: Side; values: number[]; peak: number; peakAt: number };
/** The two lines of the timeline. How far something moved is one line: both sides have the same. */
export function curvesOf(c: MeasuredClip | null, kind: HeatKind | null): Curve[] {
  if (!c || !kind) return [];
  const out: Curve[] = [];
  for (const side of ["before", "now"] as const) {
    const k = c[side]?.kinds[kind];
    if (k && k.curve.length > 1 && !(kind === "moved" && side === "before" && c.now.kinds.moved)) out.push({ side, values: k.curve, peak: k.peak, peakAt: k.peak_at });
  }
  return out;
}
/** What the curves' full height is: at least 5% of the skin (1% moved), so next to nothing looks like next to nothing. */
export const curveTop = (curves: Curve[], kind: HeatKind | null): number => Math.max(kind === "moved" ? 1 : 5, ...curves.map((c) => c.peak), ...curves.flatMap((c) => c.values));

/** A curve as an SVG path in a box 100 wide and 100 high, closed round the end of the clip. */
export function curvePath(values: number[], top: number): string {
  const n = values.length;
  return [...values, values[0]!].map((v, k) => `${k ? "L" : "M"}${((k / n) * 100).toFixed(2)} ${(100 - (Math.min(v, top) / top) * 100).toFixed(2)}`).join("");
}
/** Marks at nearly one moment stand beside each other: how many places each is moved. */
export function beside(marks: { at: number | null }[]): number[] {
  const out: number[] = [];
  marks.forEach((m, i) => {
    let n = 0;
    while (marks.some((x, j) => j < i && Math.abs(x.at! - m.at!) < 0.02 && out[j] === n)) n++;
    out.push(n);
  });
  return out;
}
/** The curve's value at a share of the clip. */
export const curveAt = (c: Curve, share: number): number => c.values[Math.min(c.values.length - 1, Math.floor(share * c.values.length + 1e-6))]!;
