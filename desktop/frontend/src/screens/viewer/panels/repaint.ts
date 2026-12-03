// Paint again: the 3D stage's repaint (POST /generate {stem, repaint: true, remesh?}, scripts/factory_http.py
// start_generate). It paints the model the stage is on, the Build's when a Build is in use (flow.uses()), else the AI
// shape, and keeps the AI shape as it is; the result is a new 3D version. An optional quad count remeshes it first.
// The copy and rules here; PaintPanel.tsx lays them out and starts the job. No React, no fetch here.
import type { FlowState } from "@/lib/flow";
import { displayStem } from "@/lib/jobs";
import { usesLine } from "./build";

export const REPAINT_LABEL = "Paint again";
export const REPAINT_TITLE =
  "Paint the model this stage is on with the paint model, as a new 3D version. The shape stays as it is; the versions before it stay.";
export const REPAINT_SECTION = "Paint with AI";
export const QUADS_LABEL = "Remesh to quads";
export const QUADS_PLACEHOLDER = "off";
export const QUADS_TITLE = "Optional: a quad count from 100 to 200000. The model is remeshed to about that many quads before it is painted.";
/** The server's bounds (start_generate): a quad count from 100 to 200000. */
export const QUADS = { min: 100, max: 200000 } as const;

export const WAIT_FOR_JOB = "Wait for the job on this asset to finish.";
export const FACTORY_BUSY = "The factory is busy with another job.";
export const NOTHING_TO_PAINT = "Make the 3D model first.";

/** The quad box: "" is off (null); anything else must be a whole number in bounds. */
export function parseQuads(text: string): { quads: number | null; error: string } {
  const t = text.trim().replace(/[\s,_]/g, "");
  if (!t) return { quads: null, error: "" };
  if (!/^\d+$/.test(t)) return { quads: null, error: "The quad count is a whole number, or leave it empty." };
  const n = Number(t);
  if (n < QUADS.min || n > QUADS.max) return { quads: null, error: `The quad count is from ${QUADS.min} to ${QUADS.max}.` };
  return { quads: n, error: "" };
}

/** What Paint again will paint, for the line above the button: the Build panel's words. */
export function repaintUses(flow: FlowState | null | undefined): string {
  return usesLine(flow);
}

/** Why Paint again can't run now, or "". */
export function repaintBlock(flow: FlowState | null | undefined, quadsText: string, opts: { jobOnAsset: boolean; factoryBusy: boolean }): string {
  if (flow?.uses?.source === "none") return NOTHING_TO_PAINT;
  if (opts.jobOnAsset) return WAIT_FOR_JOB;
  if (opts.factoryBusy) return FACTORY_BUSY;
  return parseQuads(quadsText).error;
}

/** The POST /generate body. remesh only when a count is given. */
export function repaintSpec(stem: string, quads: number | null): Record<string, unknown> {
  return quads == null ? { stem, repaint: true } : { stem, repaint: true, remesh: quads };
}

/** The job's title on the chip and the overlay. */
export function repaintTitle(stem: string, quads: number | null): string {
  return quads == null ? `Painting ${displayStem(stem)} again` : `Remeshing and painting ${displayStem(stem)}`;
}
