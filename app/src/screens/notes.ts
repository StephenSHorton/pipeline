// The note being written about each asset, and its pins, kept while the app is open: leaving the asset and coming back
// finds them as they were (D30). Sending clears them; nothing is written to disk.
import { useCallback, useSyncExternalStore } from "react";
import type { Pin } from "../api/contract";

export type Draft = { note: string; pins: Pin[] };
const EMPTY: Draft = { note: "", pins: [] };

export class Notes {
  private all = new Map<string, Draft>();
  private subs = new Set<() => void>();
  private key = (asset: string) => asset.replace(/\/+$/, "");

  get = (asset: string): Draft => this.all.get(this.key(asset)) ?? EMPTY;

  set(asset: string, change: Partial<Draft>): void {
    const next = { ...this.get(asset), ...change };
    if (next.note || next.pins.length) this.all.set(this.key(asset), next);
    else this.all.delete(this.key(asset));
    for (const s of this.subs) s();
  }

  /** `was` went to the core: clear it, unless something else was written since. */
  sent(asset: string, was: Draft): void {
    if (this.get(asset) === was) this.set(asset, EMPTY);
  }

  subscribe = (cb: () => void) => {
    this.subs.add(cb);
    return () => {
      this.subs.delete(cb);
    };
  };
}

export const notes = new Notes();

export function useNote(asset: string): [Draft, (change: Partial<Draft>) => void] {
  const draft = useSyncExternalStore(notes.subscribe, () => notes.get(asset));
  return [draft, useCallback((c) => notes.set(asset, c), [asset])];
}
