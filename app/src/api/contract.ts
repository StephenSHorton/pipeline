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
};

/**
 * A version as list_versions returns it: version.json flattened, plus where its outputs are relative to the asset
 * (`takes/<n>`, or `out` for an asset made before versions, read in place as Version 1 with `legacy`).
 */
export type VersionEntry = Version & { dir: string; legacy: boolean };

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

/** The Make field's answer: a new asset and its first version, or a plain message ("No generator is set up yet"). */
export type MakeFromFile = { ok: boolean; message: string | null; asset: string | null; n: number | null };

/** Commands, the same names over Tauri and the dev bridge. */
export interface VersionsApi {
  list_versions(asset: string): Promise<VersionEntry[]>;
  read_version(asset: string, n: number): Promise<VersionView>;
  /** Refuses with a plain message when a make is running anywhere: one make at a time. */
  make_version(asset: string, note: string | null, pins: Pin[], from?: number | null): Promise<number>;
  /** The one running make, or null. */
  making(): Promise<Making | null>;
  stop_make(): Promise<void>;
  accept_version(asset: string, n: number): Promise<VersionEntry>;
  set_brief(set: string, text: string): Promise<SetInfo>;
  read_set(set: string): Promise<SetView>;
  list_set(set: string): Promise<SetPiece[]>;
  pending_show(): Promise<PendingShow[]>;
  dismiss_show(id: string): Promise<void>;
  /**
   * The Make field: a dense model file's path starts a new asset in `set` (default: the open asset's set); a picture
   * or typed words answer {ok:false, message:"No generator is set up yet"}.
   */
  start_make_from_file(path: string, set?: string | null): Promise<MakeFromFile>;
  /** The decision bar's typing state (D19): while true, `pipeline show` requests wait in the top bar. */
  set_typing(typing: boolean): Promise<void>;
  /** A file inside the open asset folder, or inside `asset`. */
  read_file(rel: string, asset?: string | null): Promise<ArrayBuffer>;
  /** The settings the app runs with (last_asset opens on start). */
  get_settings(): Promise<{ last_asset?: string | null }>;
  /** Reveal a file in Finder. Only in the app window: null in a browser (the bridge never opens windows). */
  reveal: ((path: string) => Promise<void>) | null;
  /** Every event (run-event, version-event, show) on both transports. Returns a function that stops listening. */
  listen(cb: (e: AppEvent) => void): () => void;
}

export type AppEvent =
  | { channel: "run-event"; event: VersionRunEvent }
  | { channel: "version-event"; event: VersionEvent }
  | { channel: "show"; event: PendingShow };

/** The run event as today, plus the version it belongs to. */
export type VersionRunEvent = { n?: number } & (
  | { kind: "started"; run: number; commands: string[]; steps: string[] }
  | { kind: "log"; run: number; stream: "stdout" | "stderr"; line: string }
  | { kind: "progress"; run: number; step: string; index: number; total: number }
  | { kind: "finished"; run: number; ok: boolean; code: number | null; cancelled: boolean; error: string | null }
);
