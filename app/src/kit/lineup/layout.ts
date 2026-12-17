import type { Height } from "../../api/contract";
import { heightWords } from "../height/height";

/** Labels under the lineup move with the camera; only re-render them when one moved half a pixel or more. */
export function labelsChanged(prev: number[], next: number[]): boolean {
  if (prev.length !== next.length) return true;
  return next.some((x, i) => Math.abs(x - prev[i]!) >= 0.5);
}

/**
 * The room for the name under each piece, in px. Every name is centred under its piece and no wider than the way to the
 * nearest next one, or than fits beside the view's edge, so two never touch.
 */
export function labelRooms(xs: number[], width: number): number[] {
  return xs.map((x, i) => Math.max(0, Math.min(2 * x, 2 * (width - x), ...[xs[i - 1], xs[i + 1]].flatMap((o) => (o == null ? [] : [Math.abs(o - x) - 8])))));
}

/** A piece's height under its name. */
export function pieceHeight(h: Height | null | undefined): string {
  if (h?.metres != null) return `${h.by === "you" ? "" : "About "}${heightWords(h.metres)}`;
  return h?.asking ? "Guessing its height" : "Height not known";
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
