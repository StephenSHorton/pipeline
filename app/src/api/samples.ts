// SAMPLE DATA for the lab pages only. Every number, time and note here is made up to show the parts' states; none
// of it is measured or read from an asset.
import type { PendingShow, SetPiece, Version } from "./contract";

const at = (h: number, m: number) => new Date(2026, 11, 13, h, m).toISOString();

export const SAMPLE_VERSIONS: Version[] = [
  {
    n: 1,
    made: at(13, 2),
    state: "done",
    why: { kind: "first", text: "First make, from hen_source.glb", by: "you" },
    note: null,
    pins: [],
    settings_change: [],
    accepted: false,
    checks: { ok: 44, warn: 1, fail: 1 },
    engine_files_at: at(13, 2),
  },
  {
    n: 2,
    made: at(13, 40),
    state: "done",
    why: { kind: "note", text: "tail tip missing", by: "you" },
    note: "tail tip missing",
    pins: [{ light_deg: 72, turn_deg: 105, label: "Light 72° · turn 105°" }],
    settings_change: [
      { path: "reduce.budget", from: 900, to: 1200, reason: "for the tail" },
      { path: "bake.cage", from: 0.02, to: 0.03, reason: "so the tail tip is inside the cage" },
    ],
    accepted: true,
    checks: { ok: 46, warn: 0, fail: 0 },
    engine_files_at: at(13, 41),
  },
  {
    n: 3,
    made: at(15, 12),
    state: "failed",
    why: { kind: "redo", text: "Bake ran out of rays on the comb", by: "Pipeline Lead" },
    note: null,
    pins: [],
    settings_change: [],
    accepted: false,
    checks: null,
    engine_files_at: null,
  },
  {
    n: 4,
    made: at(16, 18),
    state: "done",
    why: { kind: "note", text: "comb looks flat under the lantern", by: "you" },
    note: "comb looks flat under the lantern",
    pins: [],
    settings_change: [],
    accepted: false,
    checks: { ok: 45, warn: 1, fail: 0 },
    engine_files_at: at(16, 18),
  },
  {
    n: 5,
    made: null,
    state: "waiting_for_agent",
    why: { kind: "note", text: "eye reads too dark at noon", by: "you" },
    note: "eye reads too dark at noon",
    pins: [{ light_deg: 30, turn_deg: 340, label: "Light 30° · turn 340°" }],
    settings_change: [],
    message: "No agent is set up: set note_agent in Settings",
    accepted: false,
    checks: null,
    engine_files_at: null,
  },
];

/** The same five with Version 5 running after its agent wrote the change. */
export const SAMPLE_VERSIONS_RUNNING: Version[] = SAMPLE_VERSIONS.map((v) =>
  v.n === 5
    ? { ...v, state: "running", message: null, settings_change: [{ path: "bake.ao_strength", from: 1, to: 0.7, reason: "so the eye is not lost in shadow" }] }
    : v,
);

export const SAMPLE_CHECK_ITEMS = [
  { level: "fail" as const, text: "Engine export: Roblox file over 10,000 triangles" },
  { level: "warn" as const, text: "Texture seam on the left wing" },
];

export const SAMPLE_PIECES: SetPiece[] = [
  { asset: "sample/hen", name: "hen", stem: "hen", accepted: 3, accepted_model: "takes/3/hen.glb", latest: 3, state: "done", making: false, making_step: null, waiting: [], to_judge: null },
  { asset: "sample/crate", name: "crate", stem: "crate", accepted: 1, accepted_model: "takes/1/crate.glb", latest: 2, state: "running", making: true, making_step: "Bake maps", waiting: [], to_judge: null },
  { asset: "sample/lamp", name: "lamp", stem: "lamp", accepted: null, accepted_model: null, latest: 1, state: "done", making: false, making_step: null, waiting: [], to_judge: 1 },
];

export const SAMPLE_SHOW: PendingShow = { id: "show-1", asset: "sample/hen", name: "hen", before: 4, now: 5, by: "Pipeline Lead" };

export const SAMPLE_STEPS = ["Clean source", "Cut to budget", "Bake maps", "Write engine files"];
