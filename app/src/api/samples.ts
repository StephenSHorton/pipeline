// SAMPLE DATA for the lab pages only. Every number, time and note here is made up to show the parts' states; none
// of it is measured or read from an asset.
import type { FilesSize, Height, KnownSet, LicencesDue, ModelView, PendingShow, SetPiece, Trouble, Version, VersionEntry, Waiting } from "./contract";

const at = (h: number, m: number) => new Date(2026, 11, 13, h, m).toISOString();

/** Failures, in the core's words (app/core/src/trouble.rs); the tools' lines are made up. */
export const SAMPLE_TROUBLE = {
  flat: {
    say: "The 3D shape came out flat, like a card.",
    hint: "Try again makes a new drawing. Or say below what to change.",
    again: "drawing",
    get_claude: false,
    details: "[source] flat card: thinnest side 0.004 of the longest (limit 0.02)\n\nThe end of its log:\n  ok    [source] faces: 120,000\n  FAIL  [source] flat card: thinnest side 0.004 of the longest (limit 0.02)",
  },
  hole: {
    say: "The 3D shape came out with a big hole in it.",
    hint: "Try again keeps the drawing and builds the 3D shape again. If it is meant to be open, say so below.",
    again: "shape",
    get_claude: false,
    details: "[source] a big hole into the hollow body: a ball 0.10 m wide gets in and reaches 54% of the skin from inside (limit 10%)\n\nThe end of its log:\n  ok    [source] faces: 120,000\n  FAIL  [source] a big hole into the hollow body: a ball 0.10 m wide gets in and reaches 54% of the skin from inside (limit 10%)",
  },
  none: {
    say: "The finished model did not pass Pipeline's checks.",
    hint: "The same model with the same settings would fail the same way. Say below what to change.",
    again: null,
    get_claude: false,
    details: "[metal] 100% of the map is metal but no part is declared metal",
  },
  claude: { say: "Notes need Claude Code, which is not on this Mac.", hint: "Install it, then try again. Your note is kept.", again: "read", get_claude: true, details: null },
  stopped: { say: "This version was stopped.", hint: "Start again keeps the drawing it already made.", again: "same", get_claude: false, details: null },
} satisfies Record<string, Trouble>;

export const SAMPLE_VERSIONS: (Version & Pick<VersionEntry, "trouble">)[] = [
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
    trouble: SAMPLE_TROUBLE.claude,
    accepted: false,
    checks: null,
    engine_files_at: null,
  },
];

/** The same five with Version 5 running after its agent wrote the change. */
export const SAMPLE_VERSIONS_RUNNING: typeof SAMPLE_VERSIONS = SAMPLE_VERSIONS.map((v) =>
  v.n === 5
    ? { ...v, state: "running", trouble: null, settings_change: [{ path: "bake.ao_strength", from: 1, to: 0.7, reason: "so the eye is not lost in shadow" }] }
    : v,
);

export const SAMPLE_CHECK_ITEMS = [
  { level: "fail" as const, text: "Engine export: Roblox file over 10,000 triangles" },
  { level: "warn" as const, text: "Texture seam on the left wing" },
];

/** Real heights in each state (D31). */
export const SAMPLE_HEIGHTS = {
  guessed: { metres: 0.9, by: "guess", said_by: "Claude Code", asking: false },
  yours: { metres: 1.1, by: "you", said_by: null, asking: false },
  asking: { metres: null, by: null, said_by: null, asking: true },
  unknown: { metres: null, by: null, said_by: null, asking: false },
} satisfies Record<string, Height>;

/** How a version's game files stand against the height. */
export const SAMPLE_FILES = {
  right: { height: 0.9, state: "right", problem: null, details: null },
  old: { height: 1.003, state: "old", problem: null, details: null },
  writing: { height: 1.003, state: "writing", problem: null, details: null },
  failed: { height: 1.003, state: "failed", problem: "The game files could not be written at 90 cm, so they keep the size they had. This Mac is out of disk space. Free some up, then try again.", details: "OSError: [Errno 28] No space left on device" },
} satisfies Record<string, FilesSize>;

export const SAMPLE_PIECES: SetPiece[] = [
  { asset: "sample/barrel", name: "barrel", stem: "barrel", accepted: 3, accepted_model: "takes/3/barrel.glb", latest: 3, state: "done", making: false, making_step: null, waiting: [], to_judge: null, height: SAMPLE_HEIGHTS.guessed },
  { asset: "sample/crate", name: "crate", stem: "crate", accepted: 1, accepted_model: "takes/1/crate.glb", latest: 2, state: "running", making: true, making_step: "bake", waiting: [], to_judge: null, height: SAMPLE_HEIGHTS.yours },
  { asset: "sample/lamp", name: "lamp", stem: "lamp", accepted: null, accepted_model: null, latest: 1, state: "done", making: false, making_step: null, waiting: [], to_judge: 1, height: SAMPLE_HEIGHTS.unknown },
];

/** The sets a sample app knows; two share a name. */
export const SAMPLE_SETS: KnownSet[] = [
  { name: "farm", path: "/sets/app/farm" },
  { name: "My set", path: "/sets/My set" },
  { name: "farm", path: "/sets/old/farm" },
];

export const SAMPLE_SHOW: PendingShow = { id: "show-1", asset: "sample/hen", name: "hen", before: 4, now: 5, by: "Pipeline Lead" };

export const SAMPLE_STEPS = ["Drawing", "Building in 3D", "Tidying", "Simplifying", "Painting", "Saving game files"];

const waiting = (w: Partial<Waiting> & Pick<Waiting, "id" | "name">): Waiting => ({ asset: null, note: null, from: null, again: null, size: null, by: "you", since: at(16, 30), held: false, problem: null, ...w });

/** A line of waiting makes: a note, a new asset from words, one at another size. */
export const SAMPLE_LINE: Waiting[] = [
  waiting({ id: "1", asset: "sample/hen", name: "hen", note: "comb looks flat under the lantern", from: 4 }),
  waiting({ id: "2", name: "a tin milk churn with a dented lid" }),
  waiting({ id: "3", asset: "sample/crate", name: "crate", size: 1024, from: 2 }),
];

/** Version 6 after going back to Version 2: a copy of it, marked. */
export const SAMPLE_WENT_BACK: Version = {
  n: 6,
  made: at(17, 20),
  state: "done",
  why: { kind: "redo", text: "Went back to Version 2", by: "you" },
  note: null,
  pins: [],
  settings_change: [],
  accepted: false,
  checks: { ok: 46, warn: 0, fail: 0 },
  engine_files_at: at(13, 41),
  from: 2,
  went_back_to: 2,
};

// ---- models (docs/generator.md 3 and 5.5). Names, sizes and ids follow the registry; every state, byte count,
// path and the licence text itself are SAMPLES for the lab. ----

const para = (n: number) =>
  `${n}. SAMPLE PARAGRAPH. This is placeholder text for the lab page, not any real licence. It is long on purpose so the panel has to scroll and its soft edges show only where there is more to read. A real licence comes from the core's read_licence, byte for byte from the licences folder, and the hash shown is the hash the user agrees to.`;

export const SAMPLE_LICENCE_TEXT = ["SAMPLE LICENCE (lab only)", ...Array.from({ length: 14 }, (_, i) => para(i + 1))].join("\n\n");
export const SAMPLE_SHORT_LICENCE_TEXT = "SAMPLE MIT-STYLE TEXT (lab only)\n\nA short licence that fits without scrolling, so no soft edge shows.";

const SHA = "0000000000000000000000000000000000000000000000000000000000000000";
const model = (m: Partial<ModelView> & Pick<ModelView, "id" | "name" | "for" | "size_bytes">): ModelView => ({
  steps: ["generate"],
  licence: { name: "MIT", url: "https://opensource.org/license/mit", text: "licences/sample.txt", sha256: SHA },
  accepted: null,
  accept_valid: false,
  state: "missing",
  done_bytes: 0,
  message: null,
  found_at: null,
  ...m,
});
const acc = (id: string) => ({ model: id, licence_sha256: SHA, accepted_at: at(16, 2) });

export const SAMPLE_MODELS_DIR = "/sample/settings/models";

/** The six registry models, each in a different state. */
export const SAMPLE_MODELS: ModelView[] = [
  model({
    id: "dinov3",
    name: "DINOv3 ViT-L/16 image encoder",
    for: "Reads each drawn view for TRELLIS.2 (Generate)",
    licence: { name: "DINOv3 License", url: "https://ai.meta.com/resources/models-and-libraries/dinov3-license/", text: "licences/dinov3.txt", sha256: SHA },
    size_bytes: 606_773_440,
    accepted: acc("dinov3"),
    accept_valid: true,
  }),
  model({
    id: "trellis2",
    name: "TRELLIS.2-4B",
    for: "Flows and decoders that build the source mesh (Generate)",
    size_bytes: 14_977_067_840,
    accepted: acc("trellis2"),
    accept_valid: true,
    state: "downloading",
    done_bytes: 5_210_000_000,
  }),
  model({
    id: "birefnet",
    name: "BiRefNet",
    for: "Cuts each drawn view off its background (Generate)",
    size_bytes: 882_749_024,
    accepted: acc("birefnet"),
    accept_valid: true,
    found_at: "/sample/trellis-cpp/models",
  }),
  model({
    id: "qwen-image-edit-2511",
    name: "Qwen-Image-Edit-2511",
    for: "Draws the sheet from a picture (Concept)",
    steps: ["concept"],
    licence: { name: "Apache-2.0", url: "https://www.apache.org/licenses/LICENSE-2.0", text: "licences/apache-2.0.txt", sha256: SHA },
    size_bytes: 57_700_000_000,
    accepted: acc("qwen-image-edit-2511"),
    accept_valid: true,
    state: "ready",
    found_at: "/sample/huggingface/hub",
  }),
  model({
    id: "qwen-image-2512",
    name: "Qwen-Image-2512",
    for: "Draws the sheet from words (Concept)",
    steps: ["concept"],
    licence: { name: "Apache-2.0", url: "https://www.apache.org/licenses/LICENSE-2.0", text: "licences/apache-2.0.txt", sha256: SHA },
    size_bytes: 57_900_000_000,
    accepted: acc("qwen-image-2512"),
    accept_valid: true,
    state: "failed",
    message: "Qwen-Image-2512: the downloaded file did not match (sha256); try again",
  }),
  model({
    id: "marigold-iid",
    name: "Marigold IID",
    for: "Takes painted light out (Delight, optional)",
    steps: ["delight"],
    licence: { name: "CreativeML Open RAIL++-M", url: "https://web.archive.org/", text: "licences/openrail-plus-plus-m.txt", sha256: SHA },
    size_bytes: 3_460_000_000,
    accepted: acc("marigold-iid"),
    accept_valid: true,
    state: "cancelled",
    done_bytes: 1_100_000_000,
  }),
];

/** What the agreements screen lists at the first start: every model; a made-up hash stands for each licence text. */
export const SAMPLE_DUE: LicencesDue = {
  models: SAMPLE_MODELS.map(({ id, name, for: what, licence: l }) => ({ id, name, for: what, licence: { name: l.name, url: l.url, sha256: l.name === "MIT" ? `${l.name} ${id}` : l.name } })),
  again: false,
};

/** The models a picture make needs (docs/generator.md 5.2). */
export const SAMPLE_PICTURE_NEEDS = ["trellis2", "dinov3", "birefnet", "qwen-image-edit-2511"];

/**
 * A synthetic four-view sheet (front, right, back, left on light grey) as an SVG data URL: a plain lantern of boxes,
 * no picture of anything real.
 */
export function sampleSheet(size = 576): string {
  const h = size / 2;
  const lantern = (w: number, glass: string) => {
    const x = h / 2 - w / 2;
    return `<rect x="${x}" y="${h * 0.28}" width="${w}" height="${h * 0.5}" fill="#3f4a3a"/><rect x="${x + 8}" y="${h * 0.34}" width="${w - 16}" height="${h * 0.38}" fill="${glass}"/><rect x="${x - 6}" y="${h * 0.24}" width="${w + 12}" height="10" fill="#2e352b"/><rect x="${x - 6}" y="${h * 0.78}" width="${w + 12}" height="12" fill="#2e352b"/><rect x="${h / 2 - 3}" y="${h * 0.12}" width="6" height="${h * 0.12}" fill="#2e352b"/>`;
  };
  const cell = (x: number, y: number, body: string) => `<g transform="translate(${x} ${y})">${body}</g>`;
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}"><rect width="${size}" height="${size}" fill="#C8C8C8"/>${cell(0, 0, lantern(h * 0.36, "#e8c76a"))}${cell(h, 0, lantern(h * 0.26, "#d9b65c"))}${cell(0, h, lantern(h * 0.36, "#b89a50"))}${cell(h, h, lantern(h * 0.26, "#d9b65c"))}</svg>`;
  return `data:image/svg+xml;utf8,${encodeURIComponent(svg)}`;
}
