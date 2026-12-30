// SAMPLE DATA for the lab pages only. Every number, time and note here is made up to show the parts' states; none
// of it is measured or read from an asset.
import type { EditSession, FilesSize, HardwareReport, Height, KeptPresentation, KnownSet, LicencesDue, Mark, ModelView, PendingShow, Presentation, SetPiece, Trouble, Version, VersionEntry, Waiting } from "./contract";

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

/** An AI's edit session on the hen (D36): its row on top of the versions list. */
export const SAMPLE_EDITING: EditSession = {
  session: "hen-1a2b3c",
  asset: "/samples/hen",
  name: "hen",
  from: 5,
  by: "Claude Code",
  last: "cut lower_jaw free; 0 open edges, 60 triangles added",
  picture: null,
};

/** Version 6, which that session saved: an edit of Version 5. */
export const SAMPLE_EDITED: (typeof SAMPLE_VERSIONS)[number] = {
  ...SAMPLE_VERSIONS[SAMPLE_VERSIONS.length - 1]!,
  n: 6,
  from: 5,
  state: "done",
  made: "2026-12-18T18:23:19Z",
  accepted: false,
  note: null,
  settings_change: [],
  trouble: null,
  why: { kind: "edit", text: "Opened the beak and keyed a Peck clip", by: "Claude Code", from: 5 },
};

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
  right: { height: 0.9, state: "right", problem: null, details: null, note: null },
  old: { height: 1.003, state: "old", problem: null, details: null, note: null },
  writing: { height: 1.003, state: "writing", problem: null, details: null, note: null },
  failed: { height: 1.003, state: "failed", problem: "The game files could not be written at 90 cm, so they keep the size they had. This Mac is out of disk space. Free some up, then try again.", details: "OSError: [Errno 28] No space left on device", note: null },
  rigged: { height: 0.733, state: "right", problem: null, details: null, note: "Its s&box files are not written yet" },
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

const moves = ["Walk", "Nod"];
/** A presentation in which nobody has said anything. */
export const QUIET = { rev: 0, heat: null, compare: false, ask: null, marks: [], talk: [], round: 1, rounds: [], replaced_by: null, listening: false, said: 0, heard: 0 } satisfies Partial<Presentation>;

/** Its files are names of the lab's own models (lab/sampleMeshes.ts). */
export const SAMPLE_PRESENTATION: Presentation = {
  id: "p-1",
  title: "The back no longer sinks in the walk",
  by: "Claude Code",
  at: at(16, 5),
  held: true,
  replaces: null,
  ...QUIET,
  items: [
    { name: "Pony", before: { file: "walkerOld", what: "Version 2", clips: moves }, now: { file: "walker", what: "edited from Version 2", clips: moves }, clip: "Walk" },
    { name: "Calf", before: { file: "walkerOld", what: "Version 1", clips: moves }, now: { file: "walker", what: "Version 2", clips: moves }, clip: "Walk" },
    { name: "Street lamp", before: { file: "lampOld", what: "Version 1", clips: [] }, now: { file: "lamp", what: "Version 2", clips: [] }, clip: null },
  ],
};

const mark = (m: Partial<Mark> & Pick<Mark, "n" | "spots" | "text">): Mark => ({
  id: `m-${m.n}`, item: 1, side: "both", who: "agent", by: "Claude Code", made: at(16, 5), clip: "Walk", at: null, view: null, heat: null, place: null, bones: [], numbers: {},
  replies: [], done: false, problem: null, round: 1, ...m,
});

/**
 * One that explains itself (D79): round 2, opened with a heat map, marks by both, a reply, what it asks and an answer, a mark
 * still being placed and one that could not be. Its measurements are lab/sampleHeat.ts's.
 */
export const SAMPLE_EXPLAINED: Presentation = {
  ...SAMPLE_PRESENTATION,
  id: "p-2",
  replaces: "p-1",
  held: false,
  rev: 7,
  heat: "stretch",
  round: 2,
  rounds: [
    { id: "p-1", round: 1, title: "The back no longer sinks in the walk", at: at(16, 5) },
    { id: "p-2", round: 2, title: "The back no longer sinks in the walk", at: at(16, 40) },
  ],
  listening: true,
  said: 4,
  heard: 3,
  ask: { text: "Keep this walk?", options: ["Keep it", "One more round"], answer: null },
  talk: [
    { who: "person", by: "You", text: "The tail end of the step still looks heavy.", made: at(16, 31) },
    { who: "agent", by: "Claude Code", text: "The hind legs now leave the ground a little earlier.", made: at(16, 41) },
  ],
  marks: [
    mark({ n: 1, who: "person", by: "You", side: "now", spots: [{ at: [0.13, 0.62, 0.28], r: 0.09 }, { at: [0.13, 0.55, 0.28], r: 0.09 }], at: 0.25, view: { az: 62, el: 4, zoom: 2.4 }, place: "leg2, front side", bones: ["leg2", "chest"], numbers: { stretch: { before: 1.72, now: 1.38 } }, text: "This leg looks as if it comes loose here.", replies: [{ who: "agent", by: "Claude Code", text: "It turned about a point too low. Raised it by 3 cm.", made: at(16, 41) }] }),
    mark({ n: 2, side: "before", spots: [{ at: [0, 0.98, 0.1], r: 0.2 }], at: 0.25, view: { az: 68, el: 28, zoom: 2 }, place: "chest, top", bones: ["chest"], numbers: { stretch: { before: 1.81, now: 1.04 }, moved: { before: 2.9, now: 2.9 } }, text: "The back sank here with every step.", round: 2 }),
    mark({ n: 3, spots: [{ at: [0, 1.32, 0.62], r: 0.12 }], place: "neck, top", bones: ["neck"], text: "The head no longer nods against the back.", done: true, round: 2 }),
    mark({ n: 4, item: 2, spots: [], text: "Look at the hind legs while they land.", round: 2 }),
    mark({ n: 5, item: 3, spots: [], clip: null, problem: "nothing moved here: Moved has no second worst place", text: "The arm is thinner.", round: 2 }),
  ],
  items: SAMPLE_PRESENTATION.items.map((it, i) =>
    i === 0 ? { ...it, say: "The back holds still while the legs swing", ask: { text: "Which is better?", options: ["Before", "Now"], answer: { pick: "Now", text: "But look at mark 1", made: at(16, 44) } } } : i === 2 ? { ...it, say: "A thinner post with three rings", ask: { text: "Which is better?", options: ["Before", "Now"], answer: null } } : it,
  ),
};

export const SAMPLE_KEPT: KeptPresentation[] = [
  { id: "p-2", title: SAMPLE_EXPLAINED.title, by: "Claude Code", at: at(16, 40), items: 3, round: 2, rounds: 2, waiting: false, marks: 5, open_marks: 4, unheard: 1 },
  { id: "p-0", title: "Three lamps for the square", by: "An agent", at: at(11, 20), items: 3, round: 1, rounds: 1, waiting: true, marks: 0, open_marks: 0, unheard: 0 },
];

export const SAMPLE_STEPS = ["Drawing", "Building in 3D", "Tidying", "Simplifying", "Painting", "Saving game files"];

const waiting = (w: Partial<Waiting> & Pick<Waiting, "id" | "name">): Waiting => ({ asset: null, note: null, from: null, again: null, size: null, by: "you", since: at(16, 30), held: false, problem: null, ...w });

/** A line of waiting makes: a note, a new asset from words, one at another size. */
export const SAMPLE_LINE: Waiting[] = [
  waiting({ id: "1", asset: "sample/hen", name: "hen", note: "comb looks flat under the lantern", from: 4 }),
  waiting({ id: "2", name: "a tin milk churn with a dented lid" }),
  waiting({ id: "3", asset: "sample/crate", name: "crate", size: 1024, from: 2 }),
];

/** The same with a new asset that draws four to pick from, and a picked one (D74). */
export const SAMPLE_PICKS: Waiting[] = [
  waiting({ id: "1", name: "a tin milk churn with a dented lid", draws: true }),
  waiting({ id: "2", asset: "sample/cart", name: "cart", again: 1, pick: 3 }),
  waiting({ id: "3", asset: "sample/lamp", name: "lamp", again: 1, draws: true }),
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

/**
 * Reports read_hardware gave for the bridge's made-up Macs (`--pretend-hardware`, core/src/hardware.rs) on scratch
 * settings with nothing installed, for the lab only. The sentences are the core's own; the folders are samples.
 */
export const SAMPLE_HARDWARE = {
  M1_16: {"dismissed":false,"facts":{"chip":"apple_silicon","chip_name":"Apple M1","macos":"14.6","memory":17179869184,"models_disk":{"free":512498737152,"path":"~/Library/Application Support/dev.pipeline.app/models"},"sets_disk":{"free":512498737152,"path":"~/Pipeline sets"}},"key":"chip=AppleSilicon;memory=16;macos=14;models_disk=ok;sets_disk=ok;draw=52;models=birefnet+dinov3+qwen-image-2512+qwen-image-edit-2511+trellis2","measured":"Measured on one Mac only: an M5 Max with 128 GB and macOS 27. How long a make takes on other Macs is not known.","models":[{"id":"qwen-image-2512","lines":[{"fails":false,"say":"This Mac has 16 GB of memory. Drawing the four views needs about 52 GB, so it will likely fail or be very slow."}]},{"id":"qwen-image-edit-2511","lines":[{"fails":false,"say":"This Mac has 16 GB of memory. Drawing the four views needs about 52 GB, so it will likely fail or be very slow."}]}],"models_need":111121773510,"rows":[{"fails":false,"label":"Chip","say":"Apple Silicon, which Pipeline needs.","value":"Apple M1","warn":false},{"fails":false,"label":"Memory","say":"Drawing the four views needs about 52 GB, so it will likely fail or be very slow.","value":"16 GB","warn":true},{"fails":false,"label":"macOS","say":"The drawing and light steps install on macOS 14 or later. Pipeline was tested only on macOS 27.","value":"14.6","warn":false},{"fails":false,"label":"Room for models","say":"Room for the models still to get, about 111 GB.","value":"512 GB free","warn":false},{"fails":false,"label":"Room for your sets","say":"Each version of an asset takes about 1 GB.","value":"512 GB free","warn":false}],"warnings":[{"fails":false,"kind":"memory","say":"This Mac has 16 GB of memory. Drawing the four views needs about 52 GB, so it will likely fail or be very slow. Dropping in a finished 3D model needs far less."}]},
  M3_PRO_36: {"dismissed":false,"facts":{"chip":"apple_silicon","chip_name":"Apple M3 Pro","macos":"15.3","memory":38654705664,"models_disk":{"free":512498724864,"path":"~/Library/Application Support/dev.pipeline.app/models"},"sets_disk":{"free":512498724864,"path":"~/Pipeline sets"}},"key":"chip=AppleSilicon;memory=36;macos=15;models_disk=ok;sets_disk=ok;draw=52;models=birefnet+dinov3+qwen-image-2512+qwen-image-edit-2511+trellis2","measured":"Measured on one Mac only: an M5 Max with 128 GB and macOS 27. How long a make takes on other Macs is not known.","models":[{"id":"qwen-image-2512","lines":[{"fails":false,"say":"This Mac has 36 GB of memory. Drawing the four views needs about 52 GB, so it may be very slow or fail."}]},{"id":"qwen-image-edit-2511","lines":[{"fails":false,"say":"This Mac has 36 GB of memory. Drawing the four views needs about 52 GB, so it may be very slow or fail."}]}],"models_need":111121773510,"rows":[{"fails":false,"label":"Chip","say":"Apple Silicon, which Pipeline needs.","value":"Apple M3 Pro","warn":false},{"fails":false,"label":"Memory","say":"Drawing the four views needs about 52 GB, so it may be very slow or fail.","value":"36 GB","warn":true},{"fails":false,"label":"macOS","say":"The drawing and light steps install on macOS 14 or later. Pipeline was tested only on macOS 27.","value":"15.3","warn":false},{"fails":false,"label":"Room for models","say":"Room for the models still to get, about 111 GB.","value":"512 GB free","warn":false},{"fails":false,"label":"Room for your sets","say":"Each version of an asset takes about 1 GB.","value":"512 GB free","warn":false}],"warnings":[{"fails":false,"kind":"memory","say":"This Mac has 36 GB of memory. Drawing the four views needs about 52 GB, so it may be very slow or fail. Dropping in a finished 3D model needs far less."}]},
  MAC_64: {"dismissed":false,"facts":{"chip":"apple_silicon","chip_name":"Apple M4 Max","macos":"26.1","memory":68719476736,"models_disk":{"free":512498675712,"path":"~/Library/Application Support/dev.pipeline.app/models"},"sets_disk":{"free":512498675712,"path":"~/Pipeline sets"}},"key":"chip=AppleSilicon;memory=64;macos=26;models_disk=ok;sets_disk=ok;draw=52;models=birefnet+dinov3+qwen-image-2512+qwen-image-edit-2511+trellis2","measured":"Measured on one Mac only: an M5 Max with 128 GB and macOS 27. How long a make takes on other Macs is not known.","models":[],"models_need":111121773510,"rows":[{"fails":false,"label":"Chip","say":"Apple Silicon, which Pipeline needs.","value":"Apple M4 Max","warn":false},{"fails":false,"label":"Memory","say":"Should be enough: drawing needs about 52 GB. Pipeline was tested only on a 128 GB Mac.","value":"64 GB","warn":false},{"fails":false,"label":"macOS","say":"The drawing and light steps install on macOS 14 or later. Pipeline was tested only on macOS 27.","value":"26.1","warn":false},{"fails":false,"label":"Room for models","say":"Room for the models still to get, about 111 GB.","value":"512 GB free","warn":false},{"fails":false,"label":"Room for your sets","say":"Each version of an asset takes about 1 GB.","value":"512 GB free","warn":false}],"warnings":[]},
  MAC_128: {"dismissed":false,"facts":{"chip":"apple_silicon","chip_name":"Apple M5 Max","macos":"27.2","memory":137438953472,"models_disk":{"free":512498307072,"path":"~/Library/Application Support/dev.pipeline.app/models"},"sets_disk":{"free":512498307072,"path":"~/Pipeline sets"}},"key":"chip=AppleSilicon;memory=128;macos=27;models_disk=ok;sets_disk=ok;draw=52;models=birefnet+dinov3+qwen-image-2512+qwen-image-edit-2511+trellis2","measured":"Measured on one Mac only: an M5 Max with 128 GB and macOS 27. How long a make takes on other Macs is not known.","models":[],"models_need":111121773510,"rows":[{"fails":false,"label":"Chip","say":"Apple Silicon, which Pipeline needs.","value":"Apple M5 Max","warn":false},{"fails":false,"label":"Memory","say":"Enough: drawing needs about 52 GB, measured on a 128 GB Mac.","value":"128 GB","warn":false},{"fails":false,"label":"macOS","say":"The version Pipeline was tested on.","value":"27.2","warn":false},{"fails":false,"label":"Room for models","say":"Room for the models still to get, about 111 GB.","value":"512 GB free","warn":false},{"fails":false,"label":"Room for your sets","say":"Each version of an asset takes about 1 GB.","value":"512 GB free","warn":false}],"warnings":[]},
  INTEL: {"dismissed":false,"facts":{"chip":"intel","chip_name":"Intel Core i9","macos":"14.7","memory":68719476736,"models_disk":{"free":512498298880,"path":"~/Library/Application Support/dev.pipeline.app/models"},"sets_disk":{"free":512498298880,"path":"~/Pipeline sets"}},"key":"chip=Intel;memory=64;macos=14;models_disk=ok;sets_disk=ok;draw=52;models=birefnet+dinov3+qwen-image-2512+qwen-image-edit-2511+trellis2","measured":"Measured on one Mac only: an M5 Max with 128 GB and macOS 27. How long a make takes on other Macs is not known.","models":[{"id":"trellis2","lines":[{"fails":false,"say":"Building in 3D has never been tried on an Intel Mac."}]},{"id":"dinov3","lines":[{"fails":false,"say":"Building in 3D has never been tried on an Intel Mac."}]},{"id":"birefnet","lines":[{"fails":false,"say":"Building in 3D has never been tried on an Intel Mac."}]},{"id":"qwen-image-2512","lines":[{"fails":true,"say":"This model needs Apple Silicon, so it will not run on this Mac."}]},{"id":"qwen-image-edit-2511","lines":[{"fails":true,"say":"This model needs Apple Silicon, so it will not run on this Mac."}]}],"models_need":111121773510,"rows":[{"fails":true,"label":"Chip","say":"Drawing the four views and taking the light out need Apple Silicon, so making from a picture or words will not work here.","value":"Intel Core i9","warn":true},{"fails":false,"label":"Memory","say":"Drawing does not run on an Intel chip, so memory does not decide it.","value":"64 GB","warn":false},{"fails":false,"label":"macOS","say":"Drawing does not run on an Intel chip, so macOS does not decide it.","value":"14.7","warn":false},{"fails":false,"label":"Room for models","say":"Making from a picture or words will not work here, so these models are not needed.","value":"512 GB free","warn":false},{"fails":false,"label":"Room for your sets","say":"Each version of an asset takes about 1 GB.","value":"512 GB free","warn":false}],"warnings":[{"fails":true,"kind":"chip","say":"This Mac has an Intel chip. Drawing the four views needs Apple Silicon, so making from a picture or words will not work here. Dropping in a finished 3D model still works."}]},
  LOW_DISK: {"dismissed":false,"facts":{"chip":"apple_silicon","chip_name":"Apple M5 Max","macos":"27.2","memory":137438953472,"models_disk":{"free":40000000000,"path":"~/Library/Application Support/dev.pipeline.app/models"},"sets_disk":{"free":40000000000,"path":"~/Pipeline sets"}},"key":"chip=AppleSilicon;memory=128;macos=27;models_disk=low;sets_disk=ok;draw=52;models=birefnet+dinov3+qwen-image-2512+qwen-image-edit-2511+trellis2","measured":"Measured on one Mac only: an M5 Max with 128 GB and macOS 27. How long a make takes on other Macs is not known.","models":[{"id":"qwen-image-2512","lines":[{"fails":false,"say":"This download is 58.6 GB, and Pipeline saves a smaller 36.1 GB copy of it on its first drawing, so it needs about 95 GB of space. The disk models go on has 40 GB free."}]},{"id":"qwen-image-edit-2511","lines":[{"fails":false,"say":"This download is 58.6 GB, and Pipeline saves a smaller 37.5 GB copy of it on its first drawing, so it needs about 96 GB of space. The disk models go on has 40 GB free."}]}],"models_need":111121773510,"rows":[{"fails":false,"label":"Chip","say":"Apple Silicon, which Pipeline needs.","value":"Apple M5 Max","warn":false},{"fails":false,"label":"Memory","say":"Enough: drawing needs about 52 GB, measured on a 128 GB Mac.","value":"128 GB","warn":false},{"fails":false,"label":"macOS","say":"The version Pipeline was tested on.","value":"27.2","warn":false},{"fails":false,"label":"Room for models","say":"A first make from words needs about 111 GB for its models and the copy saved on its first drawing.","value":"40 GB free","warn":true},{"fails":false,"label":"Room for your sets","say":"Each version of an asset takes about 1 GB.","value":"40 GB free","warn":false}],"warnings":[{"fails":false,"kind":"models_disk","say":"A first make from words needs about 111 GB of space for its models and the copy Pipeline saves on its first drawing, and the disk they go on has 40 GB free. Freeing space there makes room."}]},
  OLD_MACOS: {"dismissed":false,"facts":{"chip":"apple_silicon","chip_name":"Apple M1","macos":"13.6","memory":137438953472,"models_disk":{"free":512498237440,"path":"~/Library/Application Support/dev.pipeline.app/models"},"sets_disk":{"free":512498237440,"path":"~/Pipeline sets"}},"key":"chip=AppleSilicon;memory=128;macos=13;models_disk=ok;sets_disk=ok;draw=52;models=birefnet+dinov3+qwen-image-2512+qwen-image-edit-2511+trellis2","measured":"Measured on one Mac only: an M5 Max with 128 GB and macOS 27. How long a make takes on other Macs is not known.","models":[{"id":"qwen-image-2512","lines":[{"fails":true,"say":"This model needs macOS 14 or later, so it will not run on this Mac yet."}]},{"id":"qwen-image-edit-2511","lines":[{"fails":true,"say":"This model needs macOS 14 or later, so it will not run on this Mac yet."}]}],"models_need":111121773510,"rows":[{"fails":false,"label":"Chip","say":"Apple Silicon, which Pipeline needs.","value":"Apple M1","warn":false},{"fails":false,"label":"Memory","say":"Enough: drawing needs about 52 GB, measured on a 128 GB Mac.","value":"128 GB","warn":false},{"fails":true,"label":"macOS","say":"Drawing the four views and taking the light out need macOS 14 or later.","value":"13.6","warn":true},{"fails":false,"label":"Room for models","say":"Room for the models still to get, about 111 GB.","value":"512 GB free","warn":false},{"fails":false,"label":"Room for your sets","say":"Each version of an asset takes about 1 GB.","value":"512 GB free","warn":false}],"warnings":[{"fails":true,"kind":"macos","say":"This Mac has macOS 13. Drawing the four views needs macOS 14 or later, so making from a picture or words will not work until macOS is updated. Dropping in a finished 3D model still works."}]},
  MANY: {"dismissed":false,"facts":{"chip":"apple_silicon","chip_name":"Apple M2","macos":"13.6","memory":25769803776,"models_disk":{"free":40000000000,"path":"~/Library/Application Support/dev.pipeline.app/models"},"sets_disk":{"free":3000000000,"path":"~/Pipeline sets"}},"key":"chip=AppleSilicon;memory=24;macos=13;models_disk=low;sets_disk=low;draw=52;models=birefnet+dinov3+qwen-image-2512+qwen-image-edit-2511+trellis2","measured":"Measured on one Mac only: an M5 Max with 128 GB and macOS 27. How long a make takes on other Macs is not known.","models":[{"id":"qwen-image-2512","lines":[{"fails":true,"say":"This model needs macOS 14 or later, so it will not run on this Mac yet."},{"fails":false,"say":"This Mac has 24 GB of memory. Drawing the four views needs about 52 GB, so it will likely fail or be very slow."},{"fails":false,"say":"This download is 58.6 GB, and Pipeline saves a smaller 36.1 GB copy of it on its first drawing, so it needs about 95 GB of space. The disk models go on has 40 GB free."}]},{"id":"qwen-image-edit-2511","lines":[{"fails":true,"say":"This model needs macOS 14 or later, so it will not run on this Mac yet."},{"fails":false,"say":"This Mac has 24 GB of memory. Drawing the four views needs about 52 GB, so it will likely fail or be very slow."},{"fails":false,"say":"This download is 58.6 GB, and Pipeline saves a smaller 37.5 GB copy of it on its first drawing, so it needs about 96 GB of space. The disk models go on has 40 GB free."}]}],"models_need":111121773510,"rows":[{"fails":false,"label":"Chip","say":"Apple Silicon, which Pipeline needs.","value":"Apple M2","warn":false},{"fails":false,"label":"Memory","say":"Drawing the four views needs about 52 GB, so it will likely fail or be very slow.","value":"24 GB","warn":true},{"fails":true,"label":"macOS","say":"Drawing the four views and taking the light out need macOS 14 or later.","value":"13.6","warn":true},{"fails":false,"label":"Room for models","say":"A first make from words needs about 111 GB for its models and the copy saved on its first drawing.","value":"40 GB free","warn":true},{"fails":false,"label":"Room for your sets","say":"Each version of an asset takes about 1 GB, so there is room for only a few.","value":"3.0 GB free","warn":true}],"warnings":[{"fails":true,"kind":"macos","say":"This Mac has macOS 13. Drawing the four views needs macOS 14 or later, so making from a picture or words will not work until macOS is updated. Dropping in a finished 3D model still works."},{"fails":false,"kind":"memory","say":"This Mac has 24 GB of memory. Drawing the four views needs about 52 GB, so it will likely fail or be very slow. Dropping in a finished 3D model needs far less."},{"fails":false,"kind":"models_disk","say":"A first make from words needs about 111 GB of space for its models and the copy Pipeline saves on its first drawing, and the disk they go on has 40 GB free. Freeing space there makes room."}]},
} satisfies Record<string, HardwareReport>;
