// What the line under the two pictures says (docs/design-ui.md, "What changed"; D30, change 2). Only what version.json
// records: why, note, settings_change, from, went_back_to. It never says two versions look alike, and never says what a
// picture shows in the app's own voice: a note is quoted, and an agent's reason carries the agent's name.
import type { SettingsChange, Version } from "../../api/contract";

const SAME = "Made again with the same settings";

/** Settings a person meets elsewhere in the app, in those words; any other setting shows its own name. */
const SETTING: Record<string, string> = { faces: "Triangles", size: "Texture size", prompt: "Words", seed: "Seed", shape_seed: "Seed of the 3D shape" };

export const settingName = (path: string): string => SETTING[path] ?? path;

export function settingValue(path: string, v: unknown): string {
  if (v == null) return "not set";
  if (path === "size" && typeof v === "number") return `${v} px`;
  if (path === "faces" && typeof v === "number") return v.toLocaleString("en-US");
  return typeof v === "object" ? JSON.stringify(v) : String(v);
}

/** The settings whose value really changed: an agent may name a setting only to give its reason (from 1,107 to 1,107). */
export function realChanges(v: Pick<Version, "settings_change">): SettingsChange[] {
  return v.settings_change.filter((c) => JSON.stringify(c.from ?? null) !== JSON.stringify(c.to ?? null));
}

const sentence = (t: string) => (/[.!?…”]$/.test(t.trim()) ? t.trim() : `${t.trim()}.`);

/**
 * Why one version was made, without naming it. `apart`: the version it was made from is not the one beside it, so "the same
 * settings" says whose.
 */
function madeBecause(v: Version, apart: number | null): string {
  const again = apart == null ? `${SAME}.` : `Made again with Version ${apart}'s settings.`;
  const by = v.why.by;
  const said = (t: string) => (by === "you" ? sentence(t) : `${by}: ${sentence(t)}`);
  const same = v.state === "done" && !realChanges(v).length;
  if (v.why.kind === "first") return sentence(v.why.text);
  // an AI's edit changes the model, not the settings: its one-line why, with its name (D36)
  if (v.why.kind === "edit") return v.why.text.trim() ? said(v.why.text) : `Edited by ${by === "you" ? "you" : by}.`;
  if (v.note) return `${by === "you" ? "You" : by} asked: “${v.note}”${same ? " No setting was changed." : ""}`;
  const text = v.why.text.trim();
  if (realChanges(v).length) return said(text);
  if (!text || text === SAME) return again;
  return same || v.why.kind === "redo" ? `${again} ${said(text)}` : said(text);
}

/** `n`: the version it speaks of, the one whose settings changes it lists. */
export type Change = { key: string; text: string; n: number; from: number | null; changes: SettingsChange[] };

/**
 * The line for the two versions shown. It speaks of the right one, and of the left one only when that was made from the
 * right one (an older version put on the right). When the two are not one step apart it says what each was made from.
 */
export function changeBetween(before: Version | undefined, now: Version): Change {
  // the arrow points at the newer one, also with the older one on the right
  const key = before ? `${before.n} ${before.n < now.n ? "→" : "←"} ${now.n}` : `Version ${now.n}`;
  const of = before && before.from === now.n ? before : now;
  const from = of.from ?? null;
  const base = { key, n: of.n, from, changes: realChanges(of) };
  if (of.went_back_to != null) return { ...base, text: `Version ${of.n} is a copy of Version ${of.went_back_to}: you went back to it.` };
  const oneStep = !before || from == null || (of === now && from === before.n);
  const why = madeBecause(of, oneStep ? null : from);
  const made = of.why.kind === "edit" ? "edited" : "made";
  return { ...base, text: oneStep ? why : `Version ${of.n} was ${made} from Version ${from}. ${why}` };
}
