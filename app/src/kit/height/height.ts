// Real heights in words (docs/decisions.md D31): how one is said, and how what a person types is read. Plain functions so bun
// tests cover them.
import { type FilesSize, HEIGHT_RANGE } from "../../api/contract";

const places = (n: number, d: number) => String(Number(n.toFixed(d)));
const inCm = (metres: number) => metres < 0.995;

/** "45 cm", "1.9 m": centimetres under a metre. */
export function heightWords(metres: number): string {
  if (inCm(metres)) return `${places(metres * 100, metres < 0.1 ? 1 : 0)} cm`;
  return `${Number(metres.toFixed(2)).toLocaleString("en-US")} m`;
}

const UNIT: Record<string, number> = { mm: 0.001, cm: 0.01, m: 1, in: 0.0254, ft: 0.3048 };
const unitOf = (w: string): string | null => {
  if (/^(mm|millimet(er|re)s?)$/.test(w)) return "mm";
  if (/^(cms?|centimet(er|re)s?)$/.test(w)) return "cm";
  if (/^(m|ms|met(er|re)s?)$/.test(w)) return "m";
  if (/^(in|ins|inch|inches|"|''|”|″)$/.test(w)) return "in";
  if (/^(ft|foot|feet|'|’|′)$/.test(w)) return "ft";
  return null;
};
const NUM = "(\\d+(?:[.,]\\d+)?|[.,]\\d+)";
const WORD = "([a-z]+|''|[\"'”″’′])";
const num = (s: string) => Number(s.replace(",", "."));

/** `ask`: it is a number that only lacks its unit. */
export type Typed = { metres: number } | { problem: string; ask?: true };
const SAY = "Type a height like 190 cm, 1.9 m or 6 ft 2";

/**
 * What a person typed as a height, in metres: "190 cm", "1.9 m", "1 m 90", "6 ft 2", "6'2\"", "74 in", with a point or a comma.
 * `shown`: the height that stood there. A number with no unit is taken only when it can mean one thing: metres under 10, or
 * centimetres from 10 up where centimetres stood. Else the unit is asked for, so a horse is never 190 m tall by mistake.
 */
export function readHeight(text: string, shown: number | null): Typed {
  const t = text
    .toLowerCase()
    .trim()
    .replace(/^(about|around|ca\.?|~|≈)\s*/, "")
    .replace(/\s*(tall|high)?\.?$/, "");
  // "1,900 mm": a comma before three digits is for thousands there; with other units it could be either
  const thousands = t.match(/^(\d{1,3}),(\d{3})(?=\s*(mm|cm)$)/);
  const said = thousands ? t.replace(",", "") : t;
  let metres: number | null = null;
  let m = said.match(new RegExp(`^${NUM}$`));
  if (m) {
    const n = num(m[1]!);
    const cm = shown != null && inCm(shown);
    if (cm && n >= 10) metres = n / 100;
    else if (!cm && n < 10) metres = n;
    else return { problem: `${m[1]} cm or ${m[1]} m? Add the unit`, ask: true };
  }
  m = said.match(new RegExp(`^${NUM}\\s*${WORD}$`));
  if (m) {
    const u = unitOf(m[2]!);
    if (u && !(u === "m" && /^\d{1,3},\d{3}$/.test(m[1]!))) metres = num(m[1]!) * UNIT[u]!;
  }
  // two parts: "6 ft 2", "6'2\"", "1 m 90"
  m = said.match(new RegExp(`^(\\d+)\\s*${WORD}\\s*(?:and\\s*)?${NUM}\\s*${WORD}?$`));
  if (m) {
    const [a, b] = [unitOf(m[2]!), m[4] ? unitOf(m[4]) : undefined];
    const rest = num(m[3]!);
    if (a === "ft" && (b === undefined || b === "in") && rest < 12) metres = Number(m[1]) * UNIT.ft! + rest * UNIT.in!;
    // "1 m 9" may be 9 cm or 90
    else if (a === "m" && ((b === undefined && /^\d\d$/.test(m[3]!)) || (b === "cm" && rest < 100))) metres = Number(m[1]) + rest / 100;
  }
  if (metres == null || !Number.isFinite(metres)) return { problem: SAY };
  // no more than a tenth of a millimetre: "6 ft 2" is 1.8796 m
  metres = Number(metres.toFixed(4));
  if (metres < HEIGHT_RANGE.min || metres > HEIGHT_RANGE.max) return { problem: "A height can be from 1 cm to 1,000 m" };
  return { metres };
}

export type FilesSaid = { text: string; bad?: boolean };

/**
 * What the height means for the shown version's game files, as they are and not as they should be. `made`: it is still being
 * made, so it has none yet.
 */
export function filesSay(n: number, files: FilesSize | null, metres: number | null, made: boolean): FilesSaid | null {
  if (made) return metres == null ? null : { text: `Version ${n}'s game files get this height when it is finished` };
  if (!files) return null;
  const now = files.height == null ? null : heightWords(files.height);
  if (files.state === "failed") return { text: files.problem ?? "The game files could not be written at this height", bad: true };
  if (files.state === "writing") {
    if (metres != null) return { text: `Writing Version ${n}'s game files at ${heightWords(metres)}` };
    return { text: files.height == null ? `Writing Version ${n}'s game files` : `Writing Version ${n}'s game files again` };
  }
  // files it can have and has not yet (a rigged model's for s&box, D67) are said after them, never as a failure
  const and = (t: string) => ({ text: files.note ? `${t}. ${files.note}` : t });
  if (metres == null) return now ? and(`Version ${n}'s game files are ${now} tall, the size it was made at`) : files.note ? { text: files.note } : null;
  if (files.state === "right") return and(`Version ${n}'s game files are this tall`);
  return and(`Version ${n}'s game files are ${now ? `still ${now} tall` : "still another size"} until you open them`);
}
