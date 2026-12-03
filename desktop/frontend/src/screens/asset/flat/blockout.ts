// The Blockout panel's pure logic and copy: the Concept stage's Blockout step (scripts/blockout.py). A Forma script
// of grey shapes for the subject's build and pose; Build renders it and saves it as a Concept version; Draw from
// blockout draws the concept from it (POST /2d/draw {"guide": "blockout"}): first the blockout dressed as the real
// subject (blockout/dressed.png), then the views from that picture. Everything here lives in out/<stem>/blockout/,
// part of the Concept version, so picking an older version brings back its blockout and dressed picture.
// BlockoutPanel.tsx lays these out; blockoutApi.ts calls the factory. No React, no fetch here.
import type { Intent } from "@/lib/api";
import { intentBody, type NestedIntent } from "@/screens/home/make";

export const BLOCKOUT_TITLE = "Blockout";
export const BLOCKOUT_HINT =
  "Grey shapes for the build and pose: how long, how tall, how big the head. Build it, then draw the concept from it with words for the look.";
export const TOGGLE_TITLE = "Draw the concept from a Forma blockout: grey shapes for its build and pose.";

export const SCRIPT_LABEL = "Script";
export const SCRIPT_TITLE = "The Forma script (Z-up, metres, facing +X, # comments).";
export const BUILD_LABEL = "Build";
export const BUILD_TITLE = "Run the script and keep the blockout in a new Concept version. The versions before it stay.";
export const BUILDING = "Building…";
export const RESET_LABEL = "Undo edits";
export const RESET_TITLE = "Put back the script of the Concept version that is picked.";

export const RENDER_LABEL = "Blockout";
export const RENDER_ALT = "The blockout from the front, the right, the top and three-quarter";
export const WORDS_LABEL = "Words for the subject";
export const WORDS_HINT = "What it is and how it looks: a farm pig, pink with dark spots";
export const DRAW_LABEL = "Draw from blockout";
export const DRAW_TITLE =
  "Dress the blockout as the real subject, then draw the views from that picture. It replaces the concept picture; the one before stays a version.";
export const DRAWING = "Drawing…";
export const DRAW_ASK = "Draw the concept from this blockout? It replaces the current picture; the one before stays a version.";
export const DRESSED_LABEL = "Dressed";
export const DRESSED_ALT = "The blockout dressed as the real subject";
export const VIEWS_LABEL = "Views";

export const NO_FORMA = "Blockout needs bin/forma. Run scripts/build_forma.sh (it needs Rust's cargo).";
export const WAIT_FOR_JOB = "Wait for the job on this asset to finish.";
export const FACTORY_BUSY = "The factory is busy with another job.";

/** GET /blockout/<stem>. Paths are under out/<stem>/, "" when the file is not there. */
export interface BlockoutRead {
  ok: boolean;
  stem: string;
  script: string;
  /** False: the script is the starter, nothing built yet. */
  saved: boolean;
  render: string;
  guide: string;
  dressed: string;
  /** The views drawn from this blockout (flat/views/<id>.png), empty when the concept's views are not from it. */
  views: string[];
  /** The words those views were drawn with ("" when they are not from this blockout). */
  prompt: string;
  /** The concept's words (flat/prompt.txt), whatever drew it. */
  words?: string;
  /** The asset's intent.json as saved (nested psx), null when it has none. */
  intent?: NestedIntent | null;
  report: unknown;
  /** bin/forma is installed. */
  forma: boolean;
}

/** Why Build can't run now, or "". */
export function buildBlock(script: string, opts: { forma: boolean; jobOnAsset: boolean; busy: boolean }): string {
  if (!opts.forma) return NO_FORMA;
  if (opts.jobOnAsset) return WAIT_FOR_JOB;
  if (opts.busy) return BUILDING;
  if (!script.trim()) return "Write a script first.";
  return "";
}

/** Why Draw from blockout can't run now, or "". The draw is from the built blockout, so unbuilt edits block it. */
export function drawBlock(read: BlockoutRead | null, words: string, opts: { dirty: boolean; anyJob: boolean; building: boolean }): string {
  if (!read?.guide) return "Build the blockout first.";
  if (!threeD(read.intent)) return NOT_3D;
  if (opts.dirty) return "Build your edits first: the draw is from the built blockout.";
  if (opts.building) return BUILDING;
  if (opts.anyJob) return FACTORY_BUSY;
  if (!words.trim()) return "Say what the subject is first.";
  return "";
}

export const NOT_3D = "A blockout draw is for a PS1 model, a 3D model or a sprite stack; this asset is not one.";

const threeD = (intent: NestedIntent | null | undefined) => !!intent && ["ps1", "model", "stack"].includes(intent.output);

/** POST /2d/draw for a draw from the blockout: the concept is redrawn, guided by out/<stem>/blockout/guide.png. The
 * asset's own intent goes back with it (the factory draws the four views only for a 3D-bound asset, and writes the
 * intent it is sent). */
export function drawBody(
  stem: string,
  words: string,
  intent: NestedIntent | null | undefined,
): { kind: "flat2d"; stem: string; prompt: string; revise: true; guide: "blockout"; intent?: Intent } {
  const body = { kind: "flat2d" as const, stem, prompt: words.trim(), revise: true as const, guide: "blockout" as const };
  return intent ? { ...body, intent: intentBody(intent) } : body;
}

/** The toast after a build: a new Concept version, or the same one when nothing changed. */
export function builtToast(created: boolean): string {
  return created ? "Blockout built: a new Concept version" : "Nothing changed: the picked version has this blockout.";
}

/** The words the field starts with: the ones the blockout's views were drawn with, else the revise field's, else
 * the concept's own. */
export function startWords(read: BlockoutRead | null, typed: string): string {
  return read?.prompt || typed || read?.words || "";
}

/** A view's name from its file (flat/views/side.png -> side). */
export function viewName(rel: string): string {
  return (rel.split("/").pop() || rel).replace(/\.[a-z]+$/i, "");
}
