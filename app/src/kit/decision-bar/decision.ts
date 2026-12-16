// The decision bar's rules, kept free of React so bun tests cover them.
import { startsWhen, time12 } from "../words";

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

/** The mono line under the bar. */
export function engineLine(at: string | null, state: string | null = null): string {
  if (at) return `Engine files written ${time12(at)}`;
  if (state === "failed" || state === "stopped") return "No game files: this version did not finish";
  if (state === "waiting_for_agent") return "No game files: this version has not started";
  return "Game files are written when the version finishes";
}
