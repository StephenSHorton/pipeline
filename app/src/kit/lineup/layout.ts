import type { Height } from "../../api/contract";
import { heightWords } from "../height/height";

/** Labels under the lineup move with the camera; only re-render them when one moved half a pixel or more. */
export function labelsChanged(prev: number[], next: number[]): boolean {
  if (prev.length !== next.length) return true;
  return next.some((x, i) => Math.abs(x - prev[i]!) >= 0.5);
}

/** Where a piece's name stands, and the most room it may take, in px. */
export type Place = { at: number; room: number };

/**
 * Where the name under each piece goes. A name is centred under its piece and no wider than the way to the nearest next one, so
 * two never touch. Close to the view's edge it moves in, as far as it stays clear of the next; a piece past the edge (the
 * person zoomed or moved the view) has none. Null: the pieces are nearer to each other than `min`, so no names at all.
 */
export function labelPlaces(xs: number[], width: number, min: number): (Place | null)[] | null {
  const gaps = xs.map((x, i) => Math.min(...[xs[i - 1], xs[i + 1]].flatMap((o) => (o == null ? [] : [Math.abs(o - x) - 8]))));
  if (gaps.some((g) => g < min)) return null;
  return xs.map((x, i) => {
    if (x < 0 || x > width) return null;
    const at = Math.max(min / 2, Math.min(width - min / 2, x));
    const room = 2 * Math.min(at, width - at, gaps[i]! / 2 - Math.abs(at - x));
    return room < min ? null : { at, room };
  });
}

/** A piece's height under its name. */
export function pieceHeight(h: Height | null | undefined): string {
  if (h?.metres != null) return `${h.by === "you" ? "" : "About "}${heightWords(h.metres)}`;
  return h?.asking ? "Guessing" : "No height yet";
}

const list = (l: string[]) => (l.length > 3 ? `${l.slice(0, 2).join(", ")} and ${l.length - 2} more` : l.length < 2 ? l[0]! : `${l.slice(0, -1).join(", ")} and ${l[l.length - 1]}`);

/** Which pieces do not stand at a real height, in words; null: all do. */
export function notSized(pieces: { name: string; height?: Height | null }[]): string | null {
  const l = pieces.filter((p) => p.height?.metres == null);
  if (!l.length) return null;
  const [they, stand, were, them] = l.length === 1 ? ["it", "stands", "was", "it"] : ["they", "stand", "were", "one"];
  const names = list(l.map((p) => p.name));
  if (l.every((p) => p.height?.asking)) return `The app is guessing how tall ${names} ${l.length === 1 ? "is" : "are"}. Until then ${they} ${stand} at the size ${they} ${were} made, not the real one.`;
  return `${names} ${l.length === 1 ? "has" : "have"} no height yet, so ${they} ${stand} at the size ${they} ${were} made, not the real one. Open ${them} to say how tall it is.`;
}
