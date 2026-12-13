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
export type VersionView = VersionEntry & { outputs: import("../app/types").AssetState };

/** <set>/set.json. The set is an asset's parent folder; its style brief is plain text (D18). */
export type SetInfo = { name: string; brief: string };

/** A piece of a set as list_set returns it (app/core/src/sets.rs): its accepted version and where it stands now. */
export type SetPiece = {
  name: string;
  /** The asset folder. */
  path: string;
  stem: string;
  accepted: number | null;
  /** Asset-relative path of the accepted version's model, for the lineup. */
  accepted_model: string | null;
  /** The newest version's number and state, if any. */
  latest: number | null;
  latest_state: VersionState | null;
  /** True while this piece is being made; `making_step` is the step running. */
  making: boolean;
  making_step: string | null;
};

/** list_set: the set (its folder, set.json name and brief) and its pieces. */
export type SetLineup = { name: string; path: string; brief: string; pieces: SetPiece[] };

/** What an agent asked to show (`pipeline show <asset> [--before N] [--now M]`), queued while Stephen types (D19). */
export type PendingShow = {
  id: string;
  asset: string;
  name: string;
  before: number | null;
  now: number | null;
  by: string;
  /** Extras from the core (app/core/src/show.rs), optional here. */
  at?: string;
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
  making(): Promise<unknown | null>;
  stop_make(): Promise<void>;
  accept_version(asset: string, n: number): Promise<void>;
  set_brief(set: string, text: string): Promise<SetInfo>;
  list_set(set: string): Promise<SetLineup>;
  pending_show(): Promise<PendingShow[]>;
  dismiss_show(id: string): Promise<void>;
  /**
   * The Make field: a dense model file's path starts a new asset in `set` (default: the open asset's set); a picture
   * or typed words answer {ok:false, message:"No generator is set up yet"}.
   */
  start_make_from_file(path: string, set?: string | null): Promise<MakeFromFile>;
  /** The decision bar's typing state (D19): while true, `pipeline show` requests wait in the top bar. */
  set_typing(typing: boolean): Promise<void>;
}

/** The run event as today, plus the version it belongs to. */
export type VersionRunEvent = { n?: number } & (
  | { kind: "started"; run: number; commands: string[]; steps: string[] }
  | { kind: "log"; run: number; stream: "stdout" | "stderr"; line: string }
  | { kind: "progress"; run: number; step: string; index: number; total: number }
  | { kind: "finished"; run: number; ok: boolean; code: number | null; cancelled: boolean; error: string | null }
);
