// The Build panel's factory calls (scripts/forma_build.py): GET /forma/<stem> reads the script (or a starter that
// loads the picked 3D version), POST /forma/<stem> runs it and saves a Build version. Both are one blocking request.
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
}

export type BuildAnswer = FlowState & { take: FlowTake; created: boolean; report?: BuildReport };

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

/** Forma's own words when a script fails (the 422 body's error), else the error's message. */
export function buildError(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  return String((err as Error)?.message || err);
}

/** One build at a time, per app. */
export const useBuilding = create<{ busy: boolean }>(() => ({ busy: false }));
