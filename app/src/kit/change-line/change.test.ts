import { describe, expect, test } from "bun:test";
import type { Version } from "../../api/contract";
import { changeBetween, realChanges, settingName, settingValue } from "./change";

const v = (n: number, o: Partial<Version> = {}): Version => ({
  n,
  made: "2026-12-15T13:12:51Z",
  state: "done",
  why: { kind: "redo", text: "Made again with the same settings", by: "you" },
  note: null,
  pins: [],
  settings_change: [],
  accepted: false,
  checks: null,
  engine_files_at: null,
  from: n - 1 || null,
  ...o,
});
const agent = (text: string) => ({ kind: "note" as const, text, by: "Claude" });
const text = (a: Version | undefined, b: Version) => changeBetween(a, b).text;

describe("what changed between two versions: only what is recorded", () => {
  test("made again with nothing changed says that, and no more", () => {
    const c = changeBetween(v(7), v(8));
    expect(c).toEqual({ key: "7 → 8", text: "Made again with the same settings.", n: 8, from: 7, changes: [] });
    expect(c.text).not.toMatch(/alike|look|better/);
  });
  test("a setting named with the value it had is no change: the reason is the agent's, after the plain words", () => {
    const six = v(6, { why: agent("Cut by the repaired reducer"), settings_change: [{ path: "faces", from: 1107, to: 1107, reason: "Cut by the repaired reducer" }] });
    expect(text(v(5), six)).toBe("Made again with the same settings. Claude: Cut by the repaired reducer.");
    expect(realChanges(six)).toEqual([]);
  });
  test("a note is quoted as a note, under the name of who wrote it", () => {
    const change = [{ path: "relief", from: 0.5, to: 0.8, reason: "Deeper" }];
    const mine = v(2, { note: "The feathers read flat", why: { kind: "note", text: "The feathers read flat", by: "you" }, settings_change: change });
    expect(text(v(1), mine)).toBe("You asked: “The feathers read flat”");
    expect(text(v(1), { ...mine, why: { ...mine.why, by: "Pipeline Lead" } })).toBe("Pipeline Lead asked: “The feathers read flat”");
    expect(text(v(1), { ...mine, settings_change: [] })).toBe("You asked: “The feathers read flat” No setting was changed.");
    // not answered yet, or stopped before it was: nothing is said about settings
    for (const state of ["waiting_for_agent", "running", "stopped", "failed"] as const) expect(text(v(1), { ...mine, state, settings_change: [] })).toBe("You asked: “The feathers read flat”");
  });
  test("an agent's reason carries its name; a picked size is the person's own", () => {
    expect(text(v(5), v(6, { why: agent("The spokes are uneven"), settings_change: [{ path: "faces", from: 1107, to: 2000, reason: "The spokes are uneven" }] }))).toBe("Claude: The spokes are uneven.");
    const size = [{ path: "size", from: 512, to: 1024, reason: "Texture size picked: 1024 px" }];
    expect(text(v(5), v(6, { why: { kind: "redo", text: "Texture size picked: 1024 px", by: "you" }, settings_change: size }))).toBe("Texture size picked: 1024 px.");
  });
  test("when the left one is not what the right one was made from, it says what was", () => {
    const c = changeBetween(v(5), v(8));
    expect([c.key, c.text, c.from]).toEqual(["5 → 8", "Version 8 was made from Version 7. Made again with Version 7's settings.", 7]);
  });
  test("the pair the other way round speaks of the one that was made from the other", () => {
    const c = changeBetween(v(8), v(7));
    expect([c.key, c.text, c.n]).toEqual(["8 ← 7", "Version 8 was made from Version 7. Made again with Version 7's settings.", 8]);
    // two steps apart: of the right one
    expect(text(v(8), v(6))).toBe("Version 6 was made from Version 5. Made again with Version 5's settings.");
  });
  test("gone back: a copy, whatever stands on the left", () => {
    const back = v(9, { from: 7, went_back_to: 7, why: { kind: "redo", text: "Went back to Version 7", by: "you" } });
    for (const left of [v(8), v(7)]) expect(text(left, back)).toBe("Version 9 is a copy of Version 7: you went back to it.");
  });
  test("a first version, alone, and one from before versions recorded where they came from", () => {
    const first = v(1, { why: { kind: "first", text: "First make, from words: an old cart", by: "you" } });
    expect(changeBetween(undefined, first)).toMatchObject({ key: "Version 1", text: "First make, from words: an old cart." });
    expect(text(v(5), first)).toBe("First make, from words: an old cart.");
    const old = v(3, { from: undefined, why: { kind: "redo", text: "Bake ran out of rays", by: "Pipeline Lead" } });
    expect(text(v(2), old)).toBe("Made again with the same settings. Pipeline Lead: Bake ran out of rays.");
  });
  test("tried again with the same drawing: the core's words, and the setting in plain words", () => {
    const why = { kind: "redo" as const, text: "Made again: same drawing, new 3D shape. Version 1: The 3D shape came out with an end missing.", by: "you" };
    const two = v(2, { why, settings_change: [{ path: "shape_seed", from: null, to: 1807687189, reason: "A new random start for the 3D shape; the same drawing is kept" }] });
    const c = changeBetween(v(1), two);
    expect(c.text).toBe(why.text);
    expect(c.changes.map((x) => [settingName(x.path), settingValue(x.path, x.from), settingValue(x.path, x.to)])).toEqual([["Seed of the 3D shape", "not set", "1807687189"]]);
  });
  test("values in plain words", () => {
    expect([settingValue("size", 512), settingValue("faces", 2000), settingValue("seed", 4242), settingValue("match", null), settingValue("roughness", { hoof: 1 })]).toEqual(["512 px", "2,000", "4242", "not set", '{"hoof":1}']);
  });
  test("an AI's edit: its why with its name, never \"the same settings\" (D36)", () => {
    const edit = { kind: "edit" as const, text: "Opened the mouth along the lip line and keyed a Bark clip", by: "Claude Code", from: 2 };
    expect(text(v(2), v(3, { why: edit, from: 2 }))).toBe("Claude Code: Opened the mouth along the lip line and keyed a Bark clip.");
    expect(text(v(1), v(3, { why: edit, from: 2 }))).toBe("Version 3 was edited from Version 2. Claude Code: Opened the mouth along the lip line and keyed a Bark clip.");
    expect(text(v(2), v(3, { why: { ...edit, text: "" }, from: 2 }))).toBe("Edited by Claude Code.");
  });
});
