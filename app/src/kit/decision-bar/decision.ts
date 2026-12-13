// The decision bar's rules, kept free of React so bun tests cover them.
import { time12 } from "../words";

/** "Make Version N+1 from this note" needs words in the note, and no make running anywhere. */
export function canMake(note: string, makeRunning: boolean): boolean {
  return note.trim().length > 0 && !makeRunning;
}

/** Accept is for a finished version that is not accepted yet. */
export function canAccept(state: string | null, accepted: boolean): boolean {
  return state === "done" && !accepted;
}

/**
 * Stephen is "typing" (D19: an agent's show request waits) while focus is anywhere in the decision bar (the note, a
 * pin, Make) and the note holds words. An empty note, or a draft left when focus went elsewhere, does not hold a
 * show back.
 */
export function isTyping(focusInBar: boolean, note: string): boolean {
  return focusInBar && note.trim().length > 0;
}

/** The mono line under the bar. */
export function engineLine(at: string | null): string {
  return at ? `Engine files written ${time12(at)}` : "Engine files are written when the version finishes";
}
