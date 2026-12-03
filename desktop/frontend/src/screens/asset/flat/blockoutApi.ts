// The Blockout panel's factory calls (scripts/blockout.py): GET /blockout/<stem> reads the blockout (or a starter
// script), POST /blockout/<stem> builds it and saves a Concept version. Both are one blocking request. The draw from
// it is a job (POST /2d/draw, actions.drawFromBlockout).
import { create } from "zustand";
import { ApiError, enc, factoryJson } from "@/lib/api";
import type { FlowState, FlowTake } from "@/lib/flow";
import type { BlockoutRead } from "./blockout";

export type BlockoutAnswer = FlowState & { take: FlowTake | null; created: boolean; blockout: BlockoutRead };

export function readBlockout(stem: string): Promise<BlockoutRead> {
  return factoryJson<BlockoutRead>(`/blockout/${enc(stem)}`);
}

export function postBlockout(stem: string, script: string): Promise<BlockoutAnswer> {
  return factoryJson<BlockoutAnswer>(`/blockout/${enc(stem)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ script }),
  });
}

/** Forma's own words when a script fails (the 422 body's error), else the error's message. */
export function blockoutError(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  return String((err as Error)?.message || err);
}

/** One blockout build at a time, per app. */
export const useBlockoutBuilding = create<{ busy: boolean }>(() => ({ busy: false }));
