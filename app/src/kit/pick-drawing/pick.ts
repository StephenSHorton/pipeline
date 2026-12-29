// How each of the drawings to pick from stands (kit/pick-drawing). No React, so bun tests cover it.

/** How many are drawn at a time (app/core/src/draws.rs). */
export const FOUR = 4;

export type Shot = {
  k: number;
  /** Its sheet as a URL the page can show, once it is there. */
  src: string | null;
  /** Drawn and checked. */
  done: boolean;
  /** It can be built. */
  usable: boolean;
  /** What the checks found, in words. */
  flaws: string[];
  /** It was built from, and that build was stopped or failed. */
  tried?: boolean;
};

/** The newest four first, each four in the order they were drawn. */
export function newestFour<S extends { k: number }>(l: S[]): S[] {
  const at = l.length > FOUR ? l.length - FOUR : 0;
  return [...l.slice(at), ...l.slice(0, at)];
}

export type ShotState = {
  /** ready: a press builds it. next: its turn to be drawn has not come. missing: it was never finished. */
  state: "ready" | "drawing" | "next" | "missing" | "useless" | "picked";
  /** Beside its name, for the one that was pressed: it waits in line, or it was tried. */
  mark: string | null;
  say: string | null;
};

export function shotState(s: Shot, all: Shot[], now: { drawing?: boolean; picked?: number | null }): ShotState {
  if (now.picked === s.k) return { state: "picked", mark: "Waits in line", say: null };
  const mark = s.tried ? "Tried" : null;
  if (s.done) return s.usable ? { state: "ready", mark, say: s.tried ? "Build it again" : "Build this one" } : { state: "useless", mark, say: "Cannot be built" };
  if (!now.drawing) return { state: "missing", mark, say: "Not drawn" };
  // they are drawn one after the other
  return all.find((x) => !x.done)?.k === s.k ? { state: "drawing", mark, say: s.src ? "Being checked" : "Being drawn" } : { state: "next", mark, say: null };
}
