// The versions contract between the Rust core (app/core, app/src-tauri) and the UI (docs/decisions.md D16 to D20).
// Kept by hand to mirror the core; field names are the JSON on disk and on the wire, so they stay snake_case.
// On disk a version lives in <asset>/takes/<n>/; the app always says "Version N".

/** `waiting_for_pick`: its drawings wait for the person to pick the one to build (D74). */
export type VersionState = "waiting_for_agent" | "waiting_for_pick" | "running" | "done" | "failed" | "stopped";

/** Why a version exists: the first make, Stephen's note, or a redo. `by` is "you" or an agent's name. */
/** `edit`: an AI edited Version `from` through the edit commands and saved it (D33, D36). */
export type VersionWhy = { kind: "first" | "note" | "redo" | "edit"; text: string; by: "you" | (string & {}); from?: number };

/** A view Stephen pinned to his note: where the key light and the turn stood ("Light 72° · turn 105°"). */
export type Pin = { light_deg: number; turn_deg: number; label: string };

/** One settings change an agent wrote for a version, with its reason. */
export type SettingsChange = { path: string; from: unknown; to: unknown; reason: string };

export type CheckCounts = { ok: number; warn: number; fail: number };

/** <asset>/takes/<n>/version.json */
export type Version = {
  n: number;
  /** ISO time the version finished (null while waiting or running). */
  made: string | null;
  state: VersionState;
  why: VersionWhy;
  note: string | null;
  pins: Pin[];
  settings_change: SettingsChange[];
  accepted: boolean;
  checks: CheckCounts | null;
  /** ISO time the engine files were written, or null. */
  engine_files_at: string | null;
  // Extra fields the core writes (app/core/src/versions.rs, in progress on this branch); optional here.
  /** A plain message, such as why the version waits ("No agent is set up"). */
  message?: string | null;
  /** The agent that read the note. */
  agent?: string | null;
  /** The version this one was made from. */
  from?: number | null;
  started?: string | null;
  /** This version is a copy of that one: Stephen went back to it. Absent on every other version. */
  went_back_to?: number | null;
  /** Made with "Draw 4, I'll pick" (D74): the drawings asked for, and the one last built from. Absent on every other version. */
  drawings?: { asked: { k: number; seed: number }[]; picked: number | null } | null;
};

/** One of the drawings to pick from (app/core/src/draws.rs). */
export type PickSheet = {
  k: number;
  seed: number;
  /** Its picture with the four views, relative to the asset folder, once there is one. */
  sheet: string | null;
  /** Drawn and checked. */
  done: boolean;
  /** It can be built: its front view is good enough. */
  usable: boolean;
  /** The checks' flaw codes, and what they warned of in the tools' words (for agents; the app reads its concept.json). */
  flaws: string[];
  says: string[];
  /** It was built from, and that build did not finish. */
  tried: boolean;
};

/**
 * A version as list_versions returns it: version.json flattened, plus where its outputs are relative to the asset
 * (`takes/<n>`, or `out` for an asset made before versions, read in place as Version 1 with `legacy`).
 */
export type VersionEntry = Version & {
  dir: string;
  legacy: boolean;
  // from list_versions only
  model?: VersionModel | null;
  /** The file with what is under its skin (D61, D77): the skin again and the inside parts. Null when it was saved without. */
  inside?: InsideFile | null;
  /** Its drawn sheet, relative to the asset folder, once there is one. */
  drawing?: string | null;
  /** The drawings to pick from, in order; empty for a version made the ordinary way. */
  sheets?: PickSheet[];
  /** What it was made from when nothing was drawn: the dense model, relative to the asset folder. */
  source?: string | null;
  /** Why it did not finish, and what can be done. Null for a finished one and the one being made. */
  trouble?: Trouble | null;
  /** How tall its game files stand, against the asset's real height (D31). Null: it has none, or is not finished. */
  files?: FilesSize | null;
};

/**
 * An asset's real height, shared by all its versions (D31, app/core/src/height.rs): metres from its lowest point to its
 * highest, so a horse's ears count. To draw a model at it, scale it by `metres` over its own height (max y - min y).
 */
export type Height = {
  /** Null: not known. The model is then shown and written at the size it was made at. */
  metres: number | null;
  /** Who set it. "guess" with `metres` null: the agent said it cannot tell. Null: nobody has. */
  by: "you" | "guess" | null;
  /** Who guessed: the agent's name, or "Pipeline" for the built-in list. */
  said_by: string | null;
  /** A guess is on its way. */
  asking: boolean;
};

/** The range set_height takes, in metres. */
export const HEIGHT_RANGE = { min: 0.01, max: 1000 } as const;

/**
 * The size of one version's game files. "right": they have the asset's height, or none is known. "old": they have another
 * size. "writing": they are being written at it now (or for the first time, as after an AI's edit: `height` is then null).
 * "failed": that went wrong (`problem`), and they kept their old size (or, never written, there are none) (D52).
 */
export type FilesSize = {
  /** How tall the model in them stands, in metres; null when the engines' files do not agree or do not say. */
  height: number | null;
  state: "right" | "old" | "writing" | "failed";
  problem: string | null;
  /** The tool's own words then, for Details. */
  details: string | null;
  /** Files this version can have and has not yet, in the core's words (a rigged one saved before s&box took rigs, D67); `write_files` writes them. */
  note: string | null;
};

/** Sent on `height-event` when an asset's height, or the size of its game files, may have changed: read the versions again. */
export type HeightEvent = { asset: string; name: string; height: Height };

/** app/core/src/trouble.rs: one plain sentence, a hint, what Try again does (null: it could not help), the tools' words. */
export type Trouble = {
  say: string;
  hint: string | null;
  /**
   * "drawing": a new seed (a new drawing and 3D shape); "shape": a new shape_seed (the same drawing, a new 3D shape); "same":
   * the same settings; "note": the note is read again; "read": into this same version.
   */
  again: "drawing" | "shape" | "same" | "note" | "read" | null;
  /** Claude Code reads notes and is not on this Mac. */
  get_claude: boolean;
  details: string | null;
};

/**
 * The model a version shows, from list_versions (read_version leaves it out): its finished model, else the reduced cut
 * once there is one. `outline` is its outermost points, to frame it by (empty when the file does not say).
 */
export type VersionModel = { rel: string; bytes: number; modified: number | null; outline: [number, number, number][] };

/** The way a model faces (asset.json `axes.front`); not said: "+z". */
export type Front = "+z" | "-z" | "+x" | "-x";
/** app/core/src/state.rs `InsideFile`, relative to the asset folder. */
export type InsideFile = { rel: string; bytes: number; modified: number | null; front: Front | null };

/** read_version: the entry plus its outputs read like an asset's state. */
export type VersionView = VersionEntry & { outputs: import("./types").AssetState };

/** <set>/set.json. The set is an asset's parent folder; its style brief is plain text (D18). */
export type SetInfo = { name: string; brief: string };

/** A piece of a set as list_set returns it (app/core/src/sets.rs `Piece`): its accepted version and where it stands. */
export type SetPiece = {
  /** The piece's asset folder. */
  asset: string;
  name: string;
  stem: string;
  accepted: number | null;
  /** The accepted version's model, relative to the piece's folder (`takes/3/hen.glb`), when the file is there. */
  accepted_model: string | null;
  /** The newest version's number and state, if any. */
  latest: number | null;
  state: VersionState | null;
  /** True while this piece is being made; `making_step` is the step running. */
  making: boolean;
  making_step: string | null;
  /** Every version waiting for an agent to read its note, oldest first (not only the newest). */
  waiting: number[];
  /** The newest finished version newer than the accepted one and not accepted (even under newer failed ones). */
  to_judge: number | null;
  /** The newest version, when it failed or the app closed during it (not one the person stopped). */
  failed?: { n: number; say: string; closed: boolean } | null;
  /** The newest version whose drawings wait for a pick, and how many of them can be built. */
  to_pick?: { n: number; drawings: number } | null;
  /** Its real height, shared by all its versions (D31). */
  height?: Height;
  /** The version its picture is of, with that model: what there is to judge, else what stands in the set. */
  picture?: (VersionModel & { n: number }) | null;
};

/** An engine game files are written for: its folder's name. */
export type Engine = "sbox" | "unreal" | "roblox";

/** open_files: where they are, and whether Finder opened it (the dev bridge opens nothing). */
export type OpenedFiles = { folder: string; opened: boolean };

/** read_set: the set folder's set.json name (default: the folder's name), its path and brief. */
export type SetView = { name: string; path: string; brief: string };

/** list_sets: a set this app knows and that is still there. */
export type KnownSet = { name: string; path: string };

/** open_set: the set, and the piece picked when the folder given was an asset's. */
export type OpenedSet = SetView & { asset: string | null };

/** last_place: the last asset, else the last set; both null when nothing is open. */
export type LastPlace = { asset: string | null; set: string | null };

/** making(): the one make going on now, for the top bar's status line (app/core/src/make.rs `MakingInfo`). */
export type Making = {
  asset: string;
  name: string;
  n: number;
  phase: "agent" | "run";
  run: number | null;
  step: string | null;
  started: string;
  /** The steps these settings run, in order. */
  steps: string[];
  /** An agent reads a note first. */
  note: boolean;
  /** How far the whole make is, 0 to 1; never less than it was (app/core/src/progress.rs). */
  done: number;
  /** It draws or builds in 3D, which can take over an hour. */
  long: boolean;
  /** The last thing the running step said, for a screen opened after that: it can say nothing new for many minutes. */
  detail: RunDetail | null;
  /** It only draws, for the person to pick from. */
  draws?: boolean;
  /** Stop was pressed, and it has not ended yet. */
  stopping: boolean;
};

/**
 * A make waiting its turn (app/core/src/line.rs). Nothing exists on disk for it yet, so it has no version number.
 * `held`: it waits for the person instead: it was in line when the app closed, or it could not start (`problem`).
 */
export type Waiting = {
  id: string;
  /** The asset folder; null for a new asset. */
  asset: string | null;
  /** The asset folder's name, or a new asset's words or file name. */
  name: string;
  note: string | null;
  from: number | null;
  /** The version it tries again. */
  again: number | null;
  /** `again` has its note read into itself: no new version comes of it. */
  reads?: boolean;
  /** It draws four to pick from. */
  draws?: boolean;
  /** It builds version `again` from this drawing. */
  pick?: number | null;
  size: number | null;
  by: string;
  since: string;
  held: boolean;
  problem: string | null;
};

/** What a press on Make or Try again came to: the version's number, or its place in the line (`waits`, an id). */
export type Asked = { n: number | null; asset: string | null; waits: string | null };

/** Sent on `version-event` whenever a version.json changes. */
export type VersionEvent = { asset: string; name: string; n: number; state: VersionState; message: string | null };

/** What an agent asked to show (`pipeline show <asset> [--before N] [--now M]`), queued while Stephen types (D19). */
export type PendingShow = {
  id: string;
  asset: string;
  name: string;
  before: number | null;
  now: number | null;
  by: string;
  /** When it came (ISO). */
  at?: string;
  /** True: it waits in the top bar for Show me. False: the app came forward with it; open it, then dismiss it. */
  held?: boolean;
};

/** One model of a presentation: the app's own copy (`file`), what it is in words, its clips. */
export type PresentedModel = { file: string; what: string; clips: string[]; front?: Front };
/** `say`: one plain line, what changed; `ask`: what the agent wants to know of it (D79). */
export type PresentedItem = { name: string; before: PresentedModel | null; now: PresentedModel; clip: string | null; say?: string | null; ask?: Ask | null };

/** Models an agent put in front of the person (`present`, app/core/src/present.rs, D58). `held` as in PendingShow; `replaces`: the earlier one it took the place of. */
export type Presentation = { id: string; title: string; by: string; at: string; held: boolean; replaces: string | null; items: PresentedItem[] } & Explained;

// ---- presentations that explain themselves (app/core/src/explain.rs, D79) ----

/** What a presentation holds beside its models. */
export type Explained = {
  /** Counts every change: of two answers the one with the higher number is the newer. */
  rev: number;
  /** The heat map it opens with; null: off. */
  heat: HeatKind | null;
  /** With `heat`: open it as better or worse. */
  compare: boolean;
  ask: Ask | null;
  /** In the order of their numbers. */
  marks: Mark[];
  /** Said with no mark, oldest first. */
  talk: Said[];
  round: number;
  /** Every round still kept, oldest first, this one too. */
  rounds: Round[];
  /** The next round, when there is one: this one can then only be read. */
  replaced_by: string | null;
  /** An agent waits for the person's word now. */
  listening: boolean;
  /** The last thing the person did, and the last an agent said it has: `heard >= said` once it has read all of it. */
  said: number;
  heard: number;
};

export type HeatKind = "stretch" | "moved" | "twitch" | "folded";
export type Side = "before" | "now";
export type MarkSide = Side | "both";
export type Who = "agent" | "person";
export type Place = [number, number, number];

/** A round patch of paint: a place in the model's rest space (metres, the model as its file stands with no clip), and how far it reaches there. */
export type Spot = { at: Place; r: number };
/**
 * Degrees round the model (0 from +z, 90 from +x) and up; `zoom` 1 is the whole model, 2 twice as close. `target`: what is looked
 * at, from the middle of the whole view, in shares of how far off that is seen from; left out: the paint.
 */
export type MarkView = { az: number; el: number; zoom: number; target?: Place };
export type Said = { who: Who; by: string; text: string; made: string };

export type Mark = {
  /** Kept in the next round. */
  id: string;
  n: number;
  /** Which item, from 1: row `item - 1`. */
  item: number;
  side: MarkSide;
  who: Who;
  by: string;
  made: string;
  /** Empty while it is being placed, or when it could not be (`problem`): it is in the list and not on the model. */
  spots: Spot[];
  clip: string | null;
  /** The moment it is about, a share of the clip from 0 up to 1; null: any. */
  at: number | null;
  view: MarkView | null;
  /** The heat map it is about; opening it shows that one, when one is on. */
  heat: HeatKind | null;
  /** Where it is, in words. */
  place: string | null;
  bones: string[];
  /** What was measured there. */
  numbers: Partial<Record<HeatKind, { before: number | null; now: number | null }>>;
  text: string;
  replies: Said[];
  done: boolean;
  problem: string | null;
  /** The round it was made in. */
  round: number;
};

export type Ask = { text: string; options: string[]; answer: { pick: string | null; text: string | null; made: string } | null };
export type Round = { id: string; round: number; title: string; at: string };

/** A line of list_presentations: a thread of rounds is one line, by its newest. `items`: how many models. */
export type KeptPresentation = {
  id: string;
  title: string;
  by: string;
  at: string;
  items: number;
  round: number;
  rounds: number;
  /** Not opened yet. */
  waiting: boolean;
  marks: number;
  open_marks: number;
  /** What the person did that no agent surely got. */
  unheard: number;
};

/** A new mark of the person's own. */
export type NewMark = { item: number; side: MarkSide; spots: Spot[]; clip: string | null; at: number | null; view: MarkView | null; heat: HeatKind | null; text: string };

export type Worst = { value: number; at: number; spot: Spot; bones: string[]; place: string };
/** `curve[k]` is at the moment k / moments: % of the skin's area past the kind's start; for `moved` the mean distance, % of the size. */
export type MeasuredKind = { curve: number[]; mean: number; peak: number; peak_at: number; most: number; worst: Worst[] };
export type MeasuredSide = {
  /** Its heat file, for read_presented; null: nothing to show, or `why`. */
  heat: string | null;
  why: string | null;
  triangles: number;
  /** null: it has no such clip and stands. */
  seconds: number | null;
  kinds: Partial<Record<HeatKind, MeasuredKind>>;
  missing: Partial<Record<HeatKind, string>>;
};
/** Where a kind got better or worse the most, with the largest value there over the clip before and now. */
export type ChangedPlace = { better: boolean; before: number; now: number; at: number; spot: Spot; bones: string[]; place: string };
export type MeasuredClip = { clip: string | null; moments: number; before: MeasuredSide | null; now: MeasuredSide;
  /** Filled when the two are one mesh. */
  changed: Partial<Record<HeatKind, ChangedPlace[]>>;
};
/** What stages/edit/explain.py measured of one item. `clips` fill up while it is `measuring`; a still model has one, with no clip. */
export type Measured = {
  item: number;
  state: "waiting" | "measuring" | "ready" | "failed";
  why: string | null;
  /** Metres: 100% of every percentage. */
  size: number;
  per: "height" | "length";
  /** How the before's places are found on the now: `nearest` is another mesh. */
  moved_by: "point" | "nearest" | null;
  clips: MeasuredClip[];
};

/** Something in a presentation changed: read it again (`measured`: read_measured). */
export type PresentationEvent = { id: string; rev: number; what: "talk" | "listening" | "measured" };

/**
 * The Make field's answer: a new asset and its first version, or its place in the line (`waits`), or a plain message. `needs` lists the models (registry
 * ids) whose licence is not accepted or whose files are not ready; the core refuses before it creates anything
 * (docs/generator.md 5.2, 9.1).
 */
export type MakeFromFile = { ok: boolean; message: string | null; asset: string | null; n: number | null; waits?: string | null; needs: string[] };

// ---- models and their licences (docs/generator.md section 5.5) ----

export type ModelState = "missing" | "checking" | "downloading" | "ready" | "failed" | "cancelled";

/** One line of licences-accepted.json: the user accepted this model's licence text (by its sha256). */
export type AcceptRecord = { model: string; licence_sha256: string; accepted_at: string };

/** A model in stages/models.json, as list_models returns it. */
export type ModelView = {
  id: string;
  name: string;
  /** What the model is for, in words ("Reads each drawn view for TRELLIS.2"). */
  for: string;
  steps: string[];
  licence: { name: string; url: string; text: string; sha256: string };
  size_bytes: number;
  /** The record, even if stale. */
  accepted: AcceptRecord | null;
  /** The record matches the current licence text. */
  accept_valid: boolean;
  state: ModelState;
  /** During checking or downloading. */
  done_bytes: number;
  /** A failure in one line. */
  message: string | null;
  /**
   * Root folder of the adopted or installed files. Before the model is ready: where files of the right sizes already
   * are, when every one is there (sizes only, nothing read), so they are checked instead of downloaded.
   */
  found_at: string | null;
};

/** One licence the agreements screen lists (licences_due), and the hash it sends back with Accept all. */
export type DueLicence = { id: string; name: string; for: string; licence: { name: string; url: string; sha256: string } };

/** licences_due: what still needs accepting (none: the app opens). `again`: something was accepted before. */
export type LicencesDue = { models: DueLicence[]; again: boolean };

/** One line over a model's Download about this Mac (D32). `fails`: known not to work at all (red), not only slow. */
export type FitLine = { say: string; fails: boolean };

/** This Mac's hardware against what the steps need (read_hardware, core/src/hardware.rs, D32). It only warns. */
export type HardwareReport = {
  facts: {
    chip: "apple_silicon" | "intel" | "unknown";
    chip_name: string;
    /** Bytes; 0 when unknown. */
    memory: number;
    macos: string;
    models_disk: { path: string; free: number | null };
    sets_disk: { path: string; free: number | null };
  };
  /** Worst first; empty when this Mac should be fine. `fails`: known not to work at all (a fact), not only slow. */
  warnings: { kind: "chip" | "macos" | "memory" | "models_disk" | "sets_disk"; say: string; fails: boolean }[];
  /** Settings, This Mac. `fails`: the warning is known not to work at all, drawn red like the banner. */
  rows: { label: string; value: string; say: string; warn: boolean; fails: boolean }[];
  /** Per model still to get: what its download panel says about this Mac, each line red when it `fails`. */
  models: { id: string; lines: FitLine[] }[];
  models_need: number;
  /** The facts the warnings stand on; dismiss_hardware keeps the banner closed while this stays the same. */
  key: string;
  dismissed: boolean;
  /** Where everything was measured, in one line. */
  measured: string;
};

/** read_licence: the bundled text, word for word, and its hash. */
export type LicenceText = { id: string; name: string; url: string; text: string; sha256: string };

/** Sent on `model-event` at most every 250 ms per model, and on every state change. */
export type ModelEvent = {
  model: string;
  state: ModelState;
  file: string | null;
  done_bytes: number;
  total_bytes: number;
  message: string | null;
};

/** A settings change an agent asks for directly (make_version `changes`): the core records `from` itself. */
export type ChangeRequest = { path: string; to: unknown; reason: string };

/**
 * make_version's extra fields (docs/generator.md 9.4). `size`: the texture size the person picked (D28). `instead`: in
 * place of the version of this asset being made now, which is stopped ("Redraw with this note").
 */
export type MakeOptions = { from?: number | null; by?: string | null; changes?: ChangeRequest[] | null; size?: number | null; instead?: boolean };

/** Commands, the same names over Tauri and the dev bridge. */
export interface VersionsApi {
  list_versions(asset: string): Promise<VersionEntry[]>;
  read_version(asset: string, n: number): Promise<VersionView>;
  /**
   * One make runs at a time: while one does, this one waits in line (`waits`). Refuses with a plain message when a model
   * the make needs is not accepted and ready. `by` names who asked (default "you"); `changes` skips the note agent; `size` is one
   * of app/texture-size.json's, refused otherwise, and wins over what an agent answers.
   */
  make_version(asset: string, note: string | null, pins: Pin[], opts?: MakeOptions | number | null): Promise<Asked>;
  /** Make a version that did not finish again, the way its `trouble.again` says. */
  try_again(asset: string, n: number): Promise<Asked>;
  /** The makes that wait, in the order they will start. */
  waiting_makes(): Promise<Waiting[]>;
  remove_waiting(id: string): Promise<void>;
  /** Give held makes their turn: one, or all of them. */
  start_waiting(id?: string | null): Promise<void>;
  /** The one running make, or null. */
  making(): Promise<Making | null>;
  /** Stop the one running make. The next in line starts. */
  stop_make(): Promise<void>;
  accept_version(asset: string, n: number): Promise<VersionEntry>;
  /** Undo an accept: the lineup falls back to the version accepted before it, or none. */
  unaccept_version(asset: string, n: number): Promise<VersionEntry>;
  /**
   * Go back to a finished version: a new version, the newest, that is a copy of it (`went_back_to`). Every other version
   * stays. Refused while this asset is being made.
   */
  go_back_to_version(asset: string, n: number): Promise<VersionEntry>;
  set_brief(set: string, text: string): Promise<SetInfo>;
  read_set(set: string): Promise<SetView>;
  /** Also starts a guess, in the background, for every piece with no height; each comes as a height-event. */
  list_set(set: string): Promise<SetPiece[]>;
  read_height(asset: string): Promise<Height>;
  /**
   * The person's own height, in metres (HEIGHT_RANGE; refused in words outside it). Saved at once, also during a make, and never
   * replaced by a guess. Then, in the background, the game files of the accepted version and of the newest finished one are
   * written at it (a few seconds); one being made gets it when it is finished. Follow `files` in list_versions.
   */
  set_height(asset: string, metres: number): Promise<Height>;
  /**
   * Have a finished version's game files at the asset's height, and wait for it: nothing when they have it, else a few
   * seconds. Press before open_files when `files.state` is not "right". An error says why; the old files are then still there.
   */
  write_files(asset: string, n: number): Promise<FilesSize>;
  /** Make a new, empty set in the sets folder ("My set" with no name); never writes into a folder already there. */
  create_set(name?: string | null): Promise<SetView>;
  /** The sets this app knows that are still there, the one opened last first. */
  list_sets(): Promise<KnownSet[]>;
  /** Open a picked folder: a set's, or an asset's in one. Refuses, in words, a folder with no assets. */
  open_set(path: string): Promise<OpenedSet>;
  /** Where the app opens. */
  last_place(): Promise<LastPlace>;
  pending_show(): Promise<PendingShow[]>;
  dismiss_show(id: string): Promise<void>;
  /** What agents present and the person has not opened yet, oldest first. */
  pending_presentations(): Promise<Presentation[]>;
  read_presentation(id: string): Promise<Presentation>;
  /** It is open, or not wanted now: it waits no more. */
  dismiss_presentation(id: string): Promise<void>;
  /** Every presentation still kept, the newest first. */
  list_presentations(): Promise<KeptPresentation[]>;
  /** One for each item, in order. Starts the measuring when it was never done. */
  read_measured(id: string): Promise<Measured[]>;
  // the person's own; no agent can call these. Each is refused in words on a round that has a next one.
  person_mark(id: string, mark: NewMark): Promise<Mark>;
  /** Under mark `mark`, or in general. */
  person_say(id: string, text: string, mark?: number | null): Promise<Said>;
  /** Tick any mark off, or change the words of or remove one of their own (answers null). */
  person_change(id: string, mark: number, change: { text?: string; done?: boolean; remove?: true }): Promise<Mark | null>;
  /** To item `item`'s ask, or with null to the presentation's own. The last answer counts. */
  person_answer(id: string, item: number | null, answer: { pick?: string | null; text?: string | null }): Promise<Ask>;
  /** One of a presentation's models, or a heat file `read_measured` names. */
  read_presented(id: string, file: string): Promise<ArrayBuffer>;
  /**
   * The Make field: a dense model file, a picture (png, jpg, jpeg, webp) or typed words start a new asset in `set`
   * (default: the open asset's set; with nothing open the core makes a first set). A picture or words first need the generator's models accepted and ready:
   * otherwise {ok:false, message, needs}, and nothing is created. `size`: the new asset's texture size (default 512).
   * `pick`: draw four and wait for pick_drawing (D74); refused for a model file.
   */
  start_make_from_file(path: string, set?: string | null, size?: number | null, pick?: boolean): Promise<MakeFromFile>;
  /** Build version `n` from its drawing `k`, exactly as it was drawn. Drawings still being made are stopped. */
  pick_drawing(asset: string, n: number, k: number): Promise<Asked>;
  /** Four more drawings, beside the ones version `n` has. */
  draw_more(asset: string, n: number): Promise<Asked>;
  /** Version `n` stops waiting for a pick; its drawings stay. */
  stop_picking(asset: string, n: number): Promise<void>;
  /** The decision bar's typing state (D19): while true, `pipeline show` requests wait in the top bar. */
  set_typing(typing: boolean): Promise<void>;
  /** A file inside the open asset folder, or inside `asset`. */
  read_file(rel: string, asset?: string | null): Promise<ArrayBuffer>;
  /** The settings the app runs with (last_asset opens on start). */
  get_settings(): Promise<{ last_asset?: string | null }>;
  /** Open a version's game files in Finder: one engine's folder, or the one all of them are in. */
  open_files(asset: string, n: number, engine?: Engine | null): Promise<OpenedFiles>;
  /** Every model in the registry with its licence, accept record and install state. */
  list_models(): Promise<ModelView[]>;
  /** The bundled licence text; an error when its hash is wrong. */
  read_licence(id: string): Promise<LicenceText>;
  /** This Mac's chip, memory, macOS and free space against what a make needs (D32). */
  read_hardware(): Promise<HardwareReport>;
  /** Close the banner while the facts behind `key` stay the same. */
  dismiss_hardware(key: string): Promise<HardwareReport>;
  /** Every licence still to accept. While there is one the app shows only the agreements screen (D29). */
  licences_due(): Promise<LicencesDue>;
  /**
   * Record the user's own click on "Accept all": exactly the licences the screen listed, with the hashes it got. All or
   * nothing. Starts no download; files already on this Mac are checked. Never called by an agent.
   */
  accept_licences(licences: { id: string; sha256: string }[]): Promise<AcceptRecord[]>;
  /** Open a licence's source page in the user's browser. Only in the app window: null in a browser, where a link works. */
  open_licence_page: ((id: string) => Promise<void>) | null;
  /** Open the page Claude Code is got from in the user's browser. Null in a browser, where a link works. */
  open_claude_page: (() => Promise<void>) | null;
  /** Adopt files already on this Mac, else download; progress comes as model-event. Refused without an accept. */
  install_models(ids: string[]): Promise<void>;
  cancel_install(id: string): Promise<void>;
  /** The AI edit sessions open now, also those left open when the app closed (D36). */
  edit_list(): Promise<EditSession[]>;
  /** Stop on a session's row: it closes without saving, and its folder goes. */
  edit_close(session: string): Promise<void>;
  /** Every event (run-event, version-event, show, present, presentation-event, model-event, line-event, height-event, edit-event) on both transports. Returns a function that stops listening. */
  listen(cb: (e: AppEvent) => void): () => void;
}

/**
 * An AI's edit session (app/core/src/edit.rs, D33, D36): it edits Version `from` until it saves (the next version) or closes.
 * `last`: its last change in plain words ("cut lower_jaw free; 0 open edges"); `picture`: its newest look, relative to the asset.
 */
export type EditSession = {
  session: string;
  asset: string;
  name: string;
  from: number;
  by: string;
  last: string | null;
  picture: string | null;
  /** edit_list only. */
  opened?: string;
  calls?: number;
  changes?: number;
};

/** Sent on `edit-event` as a session opens, changes, looks, saves (`n`: the version it became) or closes. */
export type EditEvent = EditSession & { state: "open" | "changed" | "looked" | "saved" | "closed"; n: number | null };

export type AppEvent =
  | { channel: "run-event"; event: VersionRunEvent }
  | { channel: "version-event"; event: VersionEvent }
  | { channel: "show"; event: PendingShow }
  | { channel: "present"; event: Presentation }
  | { channel: "presentation-event"; event: PresentationEvent }
  | { channel: "model-event"; event: ModelEvent }
  /** What waits in line now. */
  | { channel: "line-event"; event: Waiting[] }
  | { channel: "height-event"; event: HeightEvent }
  | { channel: "edit-event"; event: EditEvent };

/** The run event as today, plus the version it belongs to. */
export type VersionRunEvent = { n?: number } & (
  | { kind: "started"; run: number; commands: string[]; steps: string[] }
  | { kind: "log"; run: number; stream: "stdout" | "stderr"; line: string }
  | { kind: "progress"; run: number; step: string; index: number; total: number; overall?: number | null }
  | RunDetail
  | { kind: "finished"; run: number; ok: boolean; code: number | null; cancelled: boolean; error: string | null }
);

/**
 * A step's own progress (`@progress` lines, docs/generator.md 7.8): `done` 0 to 1, what it is doing, and optionally a
 * picture relative to the version folder (`concept/sheet.png`), shown as soon as it exists (D17).
 */
export type RunDetail = {
  kind: "detail";
  run: number;
  n?: number;
  step: string;
  done: number | null;
  what: string | null;
  image: string | null;
  overall?: number | null;
  /** The stretch of work the words belong to ("cut"). */
  part?: string | null;
  /** When that stretch began, in seconds since 1970. */
  started?: number | null;
  /** The shortest and the longest whole seconds it took in earlier makes; null when there is nothing to compare with. */
  usual?: [number, number] | null;
  /** A sentence that explains a number standing still. */
  note?: string | null;
};
