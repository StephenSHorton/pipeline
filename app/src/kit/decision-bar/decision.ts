// The decision bar's rules, kept free of React so bun tests cover them.
import { setWords, startsWhen } from "../words";

/** Make needs words in the note or another texture size picked (D28). While a make runs it goes in line (D30). */
export function canMake(note: string, size: number | null = null): boolean {
  return note.trim().length > 0 || size != null;
}

/**
 * What stands beside Make about the line (D30): what it would wait for, while there is something to make; else the notes on
 * this asset that wait already, so a note that was sent can still be read.
 */
export function lineSays(note: string, size: number | null, running: string | null, ahead: string[], sent: string[]): string | null {
  if (canMake(note, size) && (running || ahead.length)) return `Makes run one at a time. ${startsWhen(running, ahead)}`;
  if (sent.length) return `Waiting in line: ${sent.join(", ")}`;
  return null;
}

/** "Make Version 7 from this note"; with only a size picked, "Make Version 7 at 1024 px". */
export function makeLabel(next: number, note: string, size: number | null): string {
  return `Make Version ${next} ${size != null && !note.trim() ? `at ${size} px` : "from this note"}`;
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

/**
 * Where a version with no game files stands; the line under the bar says this alone. `why`: what the core says of a
 * finished one's files that are not there yet: being written for the first time (an AI's edit, D52), or why that failed.
 */
export function noFiles(state: string | null, why?: string | null): string {
  if (state === "done" && why) return why;
  if (state === "failed" || state === "stopped") return "No game files: this version did not finish";
  if (state === "waiting_for_agent") return "No game files: this version has not started";
  return state === "done" ? "This version has no game files" : "Game files are written when the version finishes";
}

/**
 * What Accept did, or will do (D30). The set holds one version of each piece, the newest accepted one (`standing`), so an
 * older version says which one that is.
 */
export function inTheSet(set: string, now: number, standing: number | null): { words: string; there: boolean } {
  if (standing === now) return { words: `In ${setWords(set)}`, there: true };
  if (standing != null && standing > now) return { words: `Version ${standing} is in ${setWords(set)}`, there: false };
  return { words: `Accept puts it in ${setWords(set)}`, there: false };
}
