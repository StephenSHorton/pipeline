// The versions contract between the Rust core (app/core, app/src-tauri) and the UI (docs/decisions.md D16 to D20).
// Kept by hand to mirror the core; field names are the JSON on disk and on the wire, so they stay snake_case.
// On disk a version lives in <asset>/takes/<n>/; the app always says "Version N".

export type VersionState = "waiting_for_agent" | "running" | "done" | "failed" | "stopped";

/** Why a version exists: the first make, Stephen's note, or a redo. `by` is "you" or an agent's name. */
export type VersionWhy = { kind: "first" | "note" | "redo"; text: string; by: "you" | (string & {}) };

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
};

/**
 * A version as list_versions returns it: version.json flattened, plus where its outputs are relative to the asset
 * (`takes/<n>`, or `out` for an asset made before versions, read in place as Version 1 with `legacy`).
 */
export type VersionEntry = Version & { dir: string; legacy: boolean; model?: VersionModel | null };

/**
 * The model a version shows, from list_versions (read_version leaves it out): its finished model, else the reduced cut
 * once there is one. `outline` is its outermost points, to frame it by (empty when the file does not say).
 */
export type VersionModel = { rel: string; bytes: number; modified: number | null; outline: [number, number, number][] };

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
};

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
};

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

/**
 * The Make field's answer: a new asset and its first version, or a plain message. `needs` lists the models (registry
 * ids) whose licence is not accepted or whose files are not ready; the core refuses before it creates anything
 * (docs/generator.md 5.2, 9.1).
 */
export type MakeFromFile = { ok: boolean; message: string | null; asset: string | null; n: number | null; needs: string[] };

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

/** make_version's extra fields (docs/generator.md 9.4). `size`: the texture size the person picked (D28). */
export type MakeOptions = { from?: number | null; by?: string | null; changes?: ChangeRequest[] | null; size?: number | null };

/** Commands, the same names over Tauri and the dev bridge. */
export interface VersionsApi {
  list_versions(asset: string): Promise<VersionEntry[]>;
  read_version(asset: string, n: number): Promise<VersionView>;
  /**
   * Refuses with a plain message when a make is running anywhere (one make at a time), or when a model the make
   * needs is not accepted and ready. `by` names who asked (default "you"); `changes` skips the note agent; `size` is one
   * of app/texture-size.json's, refused otherwise, and wins over what an agent answers.
   */
  make_version(asset: string, note: string | null, pins: Pin[], opts?: MakeOptions | number | null): Promise<number>;
  /** The one running make, or null. */
  making(): Promise<Making | null>;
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
  list_set(set: string): Promise<SetPiece[]>;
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
  /**
   * The Make field: a dense model file, a picture (png, jpg, jpeg, webp) or typed words start a new asset in `set`
   * (default: the open asset's set; with nothing open the core makes a first set). A picture or words first need the generator's models accepted and ready:
   * otherwise {ok:false, message, needs}, and nothing is created. `size`: the new asset's texture size (default 512).
   */
  start_make_from_file(path: string, set?: string | null, size?: number | null): Promise<MakeFromFile>;
  /** The decision bar's typing state (D19): while true, `pipeline show` requests wait in the top bar. */
  set_typing(typing: boolean): Promise<void>;
  /** A file inside the open asset folder, or inside `asset`. */
  read_file(rel: string, asset?: string | null): Promise<ArrayBuffer>;
  /** The settings the app runs with (last_asset opens on start). */
  get_settings(): Promise<{ last_asset?: string | null }>;
  /** Reveal a file in Finder. Only in the app window: null in a browser (the bridge never opens windows). */
  reveal: ((path: string) => Promise<void>) | null;
  /** Every model in the registry with its licence, accept record and install state. */
  list_models(): Promise<ModelView[]>;
  /** The bundled licence text; an error when its hash is wrong. */
  read_licence(id: string): Promise<LicenceText>;
  /** Every licence still to accept. While there is one the app shows only the agreements screen (D29). */
  licences_due(): Promise<LicencesDue>;
  /**
   * Record the user's own click on "Accept all": exactly the licences the screen listed, with the hashes it got. All or
   * nothing. Starts no download; files already on this Mac are checked. Never called by an agent.
   */
  accept_licences(licences: { id: string; sha256: string }[]): Promise<AcceptRecord[]>;
  /** Open a licence's source page in the user's browser. Only in the app window: null in a browser, where a link works. */
  open_licence_page: ((id: string) => Promise<void>) | null;
  /** Adopt files already on this Mac, else download; progress comes as model-event. Refused without an accept. */
  install_models(ids: string[]): Promise<void>;
  cancel_install(id: string): Promise<void>;
  /** Every event (run-event, version-event, show, model-event) on both transports. Returns a function that stops listening. */
  listen(cb: (e: AppEvent) => void): () => void;
}

export type AppEvent =
  | { channel: "run-event"; event: VersionRunEvent }
  | { channel: "version-event"; event: VersionEvent }
  | { channel: "show"; event: PendingShow }
  | { channel: "model-event"; event: ModelEvent };

/** The run event as today, plus the version it belongs to. */
export type VersionRunEvent = { n?: number } & (
  | { kind: "started"; run: number; commands: string[]; steps: string[] }
  | { kind: "log"; run: number; stream: "stdout" | "stderr"; line: string }
  | { kind: "progress"; run: number; step: string; index: number; total: number }
  | RunDetail
  | { kind: "finished"; run: number; ok: boolean; code: number | null; cancelled: boolean; error: string | null }
);

/**
 * A step's own progress (`@progress` lines, docs/generator.md 7.8): `done` 0 to 1, what it is doing, and optionally a
 * picture relative to the version folder (`concept/sheet.png`), shown as soon as it exists (D17).
 */
export type RunDetail = { kind: "detail"; run: number; n?: number; step: string; done: number | null; what: string | null; image: string | null };
