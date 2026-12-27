// A presentation's rules (docs/decisions.md D58), free of React and three.js so bun tests cover them: the one clock, which
// clip each row plays, and how tall a row is.
import type { PresentedItem } from "../../api/contract";

export type Speed = "normal" | "slow";
/** Slow is a third: slow enough to follow a leg, still one motion. */
export const RATE: Record<Speed, number> = { normal: 1, slow: 1 / 3 };

/** The clock `ms` later, in seconds. A long gap (a hidden window, a slow frame) counts as a tenth of a second. */
export const tick = (t: number, ms: number, speed: Speed): number => t + (Math.min(100, Math.max(0, ms)) / 1000) * RATE[speed];

/**
 * How far through its clip a row is at `t`, from 0 up to 1. Both sides take this one number, so before and now are at the
 * same moment of the clip also when one is longer; the row runs at the speed of the now (of the before, when only that
 * one moves).
 */
export function moment(t: number, before: number | null, now: number | null): number {
  const seconds = now || before || 0;
  return seconds > 0 ? (t % seconds) / seconds : 0;
}

/** The two lengths, when they differ by more than a frame: one moment then hides that one is faster. */
export function lengths(before: number | null, now: number | null): [string, string] | null {
  if (!before || !now || Math.abs(before - now) < 1 / 24) return null;
  return [`${before.toFixed(2)} s`, `${now.toFixed(2)} s`];
}

const clipsOf = (it: PresentedItem) => [...new Set([...it.now.clips, ...(it.before?.clips ?? [])])];

/** Every clip there is to pick, in the order the rows have them. */
export const allClips = (items: PresentedItem[]): string[] => [...new Set(items.flatMap(clipsOf))];

/** The clip a row plays: the picked one where it has it, else the one the agent asked for. */
export const clipOf = (it: PresentedItem, picked: string | null): string | null => (picked && clipsOf(it).includes(picked) ? picked : it.clip);

/** What the clip picker says: the picked clip; before a pick, the one every moving row plays, null when they differ. */
export function clipSaid(items: PresentedItem[], picked: string | null): string | null {
  if (picked) return picked;
  const playing = new Set(items.map((it) => clipOf(it, picked)).filter((c) => c != null));
  return playing.size === 1 ? [...playing][0]! : null;
}

/** Under a row's name, when it does not simply play what the picker says: its own clip, and a side that has not got it. */
export function clipNotes(it: PresentedItem, picked: string | null, said: string | null): string[] {
  const clip = clipOf(it, picked);
  if (clip == null) return [];
  const out = clip === said ? [] : [`Plays ${clip}`];
  if (it.before && !it.before.clips.includes(clip)) out.push(`Before has no ${clip}`);
  if (!it.now.clips.includes(clip)) out.push(`Now has no ${clip}`);
  return out;
}

/** The page's frames, or a test's. */
export type Frames = { now(): number; ask(f: (t: number) => void): number; cancel(id: number): void };
const PAGE: Frames = { now: () => performance.now(), ask: (f) => requestAnimationFrame(f), cancel: (id) => cancelAnimationFrame(id) };

/** Run the clock at `speed` and draw after every tick, until the answer is called. */
export function run(clock: { current: number }, speed: Speed, draw: () => void, frames: Frames = PAGE): () => void {
  let at = frames.now();
  let id = frames.ask(function step(t) {
    clock.current = tick(clock.current, t - at, speed);
    at = t;
    draw();
    id = frames.ask(step);
  });
  return () => frames.cancel(id);
}

export const ROW_GAP = 8;
/** Three rows fit; more scroll. */
export const ROWS_IN_SIGHT = 3;
const LOWEST = 140;

/** A row's height in a list `height` pixels tall. */
export function rowHeight(height: number, rows: number): number {
  const n = Math.max(1, Math.min(ROWS_IN_SIGHT, rows));
  return Math.max(LOWEST, Math.floor((height - ROW_GAP * (n - 1)) / n));
}
