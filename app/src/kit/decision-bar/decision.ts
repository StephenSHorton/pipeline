// The decision bar's rules, kept free of React so bun tests cover them.
import { time12 } from "../words";

/** Make needs words in the note or another texture size picked (D28), and no make running anywhere. */
export function canMake(note: string, makeRunning: boolean, size: number | null = null): boolean {
  return (note.trim().length > 0 || size != null) && !makeRunning;
}

/**
 * Why Make is off, beside it in words (D30): only when there is something to make and a running make holds it. With an empty
 * note the button itself says what it wants.
 */
export function whyOff(note: string, running: string | null, size: number | null): string | null {
  if (!running || !canMake(note, false, size)) return null;
  return `Make turns on when ${running} is done. Your ${note.trim() ? "note" : "texture size"} is kept.`;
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
export function engineLine(at: string | null): string {
  return at ? `Engine files written ${time12(at)}` : "Engine files are written when the version finishes";
}
