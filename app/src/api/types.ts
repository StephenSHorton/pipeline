// The shapes the app's Rust commands return (app/core/src). Kept by hand; the Rust tests and the shots check them.

export type Settings = {
  pipeline?: string | null;
  py?: string | null;
  sculta?: string | null;
  marigold_py?: string | null;
  marigold_models?: string | null;
  pipeline_mikk?: string | null;
  models_dir?: string | null;
  model_search?: string[] | null;
  trellis_cli?: string | null;
  concept_py?: string | null;
  model_lock?: string | null;
  last_asset?: string | null;
};

export type FileInfo = {
  rel: string;
  key: string | null;
  exists: boolean;
  bytes: number;
  modified: number | null;
  size: [number, number] | null;
};

export type StepState = {
  step: string;
  stage: string;
  on: boolean;
  outputs: string[];
  missing: string[];
  done: boolean;
  modified: number | null;
};

export type GlbSummary = {
  bytes: number;
  triangles: number;
  vertices: number;
  meshes: number;
  materials: number;
  textures: { map: string; width: number; height: number; nearest: boolean }[];
};

export type SetAsset = { name: string; path: string; stage: string | null; open: boolean };

// biome-ignore lint: report bodies are whatever the stage scripts write
export type Json = any;

export type AssetState = {
  path: string;
  name: string;
  stem: string;
  set: { name: string; path: string; assets: SetAsset[] };
  settings: Record<string, Json>;
  has_settings_file: boolean;
  has_flow_defaults: boolean;
  inputs: FileInfo[];
  steps: StepState[];
  stage: string | null;
  reports: Record<string, Json>;
  model: { rel: string; summary: GlbSummary | null; error: string | null } | null;
  asset_json: Json | null;
  maps: FileInfo[];
  judge_pictures: FileInfo[];
  export: { engine: string; on: boolean; rel: string; files: number; bytes: number }[];
};

export type Entry = { rel: string; dir: boolean; bytes: number };

export type RunRequest = { stage?: string; start?: string; stop?: string; sets?: string[] };
export type RunStarted = { run: number; commands: string[] };

export type RunEvent =
  | { kind: "started"; run: number; commands: string[]; steps: string[] }
  | { kind: "log"; run: number; stream: "stdout" | "stderr"; line: string }
  | { kind: "progress"; run: number; step: string; index: number; total: number }
  | { kind: "detail"; run: number; step: string; done: number | null; what: string | null; image: string | null; part?: string | null; started?: number | null; usual?: [number, number] | null; note?: string | null }
  | { kind: "finished"; run: number; ok: boolean; code: number | null; cancelled: boolean; error: string | null };
