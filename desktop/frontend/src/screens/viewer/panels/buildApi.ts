// The Build panel's factory calls (scripts/forma_build.py): GET /forma/<stem> reads the script (or a starter that
// loads the picked 3D version), POST /forma/<stem> runs it and saves a Build version, POST /forma/<stem>/revise has a
// text model change the script by words first (scripts/forma_revise.py). Each is one blocking request.
import { create } from "zustand";
import { ApiError, enc, factoryJson } from "@/lib/api";
import type { FlowState, FlowTake } from "@/lib/flow";

export interface BuildReport {
  mesh_take?: string | null;
  loads?: string[];
  ok?: boolean;
  text?: string;
  warnings?: string[];
  parts?: Record<string, { tris?: number; watertight?: boolean }>;
}

export interface BuildRead {
  ok: boolean;
  stem: string;
  script: string;
  /** False: the script is a starter, nothing written yet. */
  saved: boolean;
  /** "forma/model.glb" once built, else "". */
  glb: string;
  report: BuildReport | null;
  /** bin/forma is installed. */
  forma: boolean;
  /** Changing by words can run (Claude Code is installed). Missing from an older factory: taken as true. */
  reviser?: boolean;
}

export type BuildAnswer = FlowState & { take: FlowTake; created: boolean; report?: BuildReport };
/** A change by words: the Build answer, plus the words as kept and the script the model wrote. */
export type ReviseAnswer = BuildAnswer & { words: string; script: string };

export function readBuild(stem: string): Promise<BuildRead> {
  return factoryJson<BuildRead>(`/forma/${enc(stem)}`);
}

export function postBuild(stem: string, script: string): Promise<BuildAnswer> {
  return factoryJson<BuildAnswer>(`/forma/${enc(stem)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ script }),
  });
}

/** Change the script by words: `script` is the text in the box, which the model edits. */
export function postRevise(stem: string, words: string, script: string): Promise<ReviseAnswer> {
  return factoryJson<ReviseAnswer>(`/forma/${enc(stem)}/revise`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ words, script }),
  });
}

/** Forma's own words when a script fails (the 422 body's error), else the error's message. */
export function buildError(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  return String((err as Error)?.message || err);
}

/** One build at a time, per app. */
export const useBuilding = create<{ busy: boolean }>(() => ({ busy: false }));
