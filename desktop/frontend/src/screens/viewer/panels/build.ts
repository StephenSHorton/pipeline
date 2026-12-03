// The Build panel's pure logic and copy: the 3D stage's Build step (scripts/forma_build.py), crafted Forma parts on
// or beside the AI mesh. Its script is out/<stem>/forma/model.forma, which can load("../mesh.glb"), the picked 3D
// version; each build is a version of the flow's build stage, stale when the 3D version it was made from moves.
// BuildPanel.tsx lays these out; buildApi.ts calls the factory. No React, no fetch here.
import { flowEntry, staleNote, type FlowEntry, type FlowState } from "@/lib/flow";

/** The 3D stage's steps in order, Build among them (the card: shape -> Build -> remesh -> paint -> rig -> stack). */
export const BUILD_STEPS = ["Shape", "Build", "Remesh", "Paint", "Rig", "Stack"] as const;
export const BUILD_STEP = "Build";
export const STEPS_LABEL = "Steps in 3D";

export const BUILD_HINT =
  "Crafted parts on or beside the AI mesh, written as a Forma script. It runs after the shape and before remesh, paint and rigging.";

/** The revise box: the script itself. */
export const SCRIPT_LABEL = "Script";
export const SCRIPT_TITLE = "The Forma script (Z-up, metres, # comments). load(\"../mesh.glb\") is the picked 3D version.";

/** The words box: say the change, and a text model edits the script and builds it. */
export const WORDS_LABEL = "Change by words";
export const WORDS_PLACEHOLDER = "taller antenna, two knobs on the front";
export const WORDS_TITLE = "Say what to change. Claude edits the script below and builds it as a new version, noted with your words.";
export const CHANGE_LABEL = "Change";
export const CHANGING = "Changing…";
/** A version's note is kept to 200 characters (scripts/flow.py), so the words are too. */
export const MAX_WORDS = 200;
export const NO_REVISER = "Changing by words needs Claude Code (the claude program) on this computer.";
/** The note a version built by hand gets: no words to show beside it. */
export const BY_HAND = "Built";

export const BUILD_LABEL = "Build";
export const BUILD_TITLE = "Run the script and keep the result as a new version. The versions before it stay.";
export const BUILDING = "Building…";
export const SHOW_LABEL = "Show";
export const SHOW_TITLE = "Show the built model in the viewer.";
export const RESET_LABEL = "Undo edits";
export const RESET_TITLE = "Put back the script of the version that is picked.";

/** Where the built model is, under out/<stem>/. */
export const BUILD_GLB = "forma/model.glb";

export const NO_FORMA = "Build needs bin/forma. Run scripts/build_forma.sh (it needs Rust's cargo).";
export const WAIT_FOR_JOB = "Wait for the job on this asset to finish.";

export interface BuildVersion {
  id: string;
  label: string;
  pressed: boolean;
  title: string;
  /** The words that made it, "" for a version built by hand. */
  words: string;
}

/** The build stage's entry in the flow. */
export const buildEntry = (flow: FlowState | null | undefined): FlowEntry | null => flowEntry(flow, "build");

/** The Build versions, "Version N" each (never "take"); the picked one pressed unless the files on disk differ. */
export function buildVersions(entry: FlowEntry | null): BuildVersion[] {
  if (!entry) return [];
  return entry.takes.map((t, i) => {
    const made = Number(t.made);
    const when = made ? new Date(made * 1000).toLocaleString() : "";
    const from = t.from?.mesh ? `from 3D version ${t.from.mesh.replace(/^t/, "")}` : "";
    return {
      id: t.id,
      label: `Version ${i + 1}`,
      pressed: t.id === entry.pick && !entry.unsaved,
      title: [`Version ${i + 1}`, t.note, from, when].filter(Boolean).join(" · "),
      words: versionWords(t.note),
    };
  });
}

/** The words a version was made from: its note, unless it was built by hand. */
export function versionWords(note: string | undefined): string {
  const n = (note ?? "").trim();
  return n === BY_HAND ? "" : n;
}

/** Stale: the 3D version it was made from is no longer the picked one. "" when fresh. */
export function buildStale(entry: FlowEntry | null): string {
  const note = staleNote(entry);
  return note ? `${note} Build again to use the picked one.` : "";
}

/** The Build version's label ("Version N") by its id, or "" when it is not in the list. */
function versionLabel(entry: FlowEntry | null, id: string | null): string {
  const i = entry?.takes.findIndex((t) => t.id === id) ?? -1;
  return i >= 0 ? `Version ${i + 1}` : "";
}

export const USES_LABEL = "Paint and rig use";

/** Which model paint (and remesh) and the rig will use, in one or two plain sentences; "" from an older factory. */
export function usesLine(flow: FlowState | null | undefined): string {
  const u = flow?.uses;
  if (!u) return "";
  if (u.source === "none") return "nothing yet: make the 3D model first.";
  const v = `Build ${versionLabel(buildEntry(flow), u.build) || "version"}`;
  if (u.source === "build") {
    return u.painted
      ? `${v}, crafted parts included. It is painted, so the rig has its parts too.`
      : `${v}, crafted parts included. Not painted yet: the rig takes it as built, unpainted, each crafted part in its own colour.`;
  }
  if (u.why === "stale") return `the AI shape. ${v} was made from another 3D version: build again to use its parts.`;
  if (u.why === "missing") return `the AI shape. ${v} has no built model: build again to use its parts.`;
  return "the AI shape (no Build yet).";
}

/** Why Build can't run now, or "". */
export function buildBlock(script: string, opts: { forma: boolean; jobOnAsset: boolean; busy: boolean }): string {
  if (!opts.forma) return NO_FORMA;
  if (opts.jobOnAsset) return WAIT_FOR_JOB;
  if (opts.busy) return BUILDING;
  if (!script.trim()) return "Write a script first.";
  return "";
}

/** The toast after a build: a new version, or the same one when nothing changed. */
export function builtToast(created: boolean, versions: number): string {
  return created ? `Built: Version ${versions}` : "Nothing changed: the picked version is this script.";
}

/** Why Change can't run now, or "". */
export function reviseBlock(words: string, opts: { forma: boolean; reviser: boolean; jobOnAsset: boolean; busy: boolean }): string {
  if (!opts.forma) return NO_FORMA;
  if (!opts.reviser) return NO_REVISER;
  if (opts.jobOnAsset) return WAIT_FOR_JOB;
  if (opts.busy) return BUILDING;
  if (!words.trim()) return "Say what to change first.";
  if (words.trim().length > MAX_WORDS) return `Keep the change under ${MAX_WORDS} characters.`;
  return "";
}

/** The toast after a change by words. */
export function changedToast(created: boolean, versions: number): string {
  return created ? `Changed: Version ${versions}` : "That change made a version you already have: it is picked.";
}
