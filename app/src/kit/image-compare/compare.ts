// Image compare logic (docs/design-ui.md, "Image compare in Judge").

/** Flick thresholds: speed in fractions of the width per ms, and how recent the last move must be. */
export const FLICK_SPEED = 0.0025;
export const FLICK_RECENT_MS = 90;

/**
 * Where the line goes when the pointer lets go. A fast, recent move glides to the edge in its direction
 * (0 or 100); otherwise the line stays where it was let go (null).
 */
export function flickTarget(speed: number, msSinceMove: number): 0 | 100 | null {
  if (Math.abs(speed) <= FLICK_SPEED || msSinceMove >= FLICK_RECENT_MS) return null;
  return speed > 0 ? 100 : 0;
}

/** Arrow keys move the line 5 %. */
export const KEY_STEP = 5;

/**
 * The UI SDK slider steps by its fine drag `step`; the reference moves 5 % per arrow key. Given the value
 * before and the value the slider asks for after a key, return the value to use: arrow-sized moves are
 * widened to KEY_STEP in the same direction, larger moves (Home, End, PageUp, PageDown) pass through.
 */
export function keyValue(prev: number, asked: number, fineStep: number): number {
  const d = asked - prev;
  if (d === 0 || Math.abs(d) > fineStep * 1.5) return asked;
  return Math.min(100, Math.max(0, prev + Math.sign(d) * KEY_STEP));
}

/** Tags fade out when the line covers them: the left tag under 30 %, the right one over 70 %. */
export function tagsShown(p: number): { left: boolean; right: boolean } {
  return { left: p >= 30, right: p <= 70 };
}
