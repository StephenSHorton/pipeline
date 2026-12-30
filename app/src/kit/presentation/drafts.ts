// Words typed in a presentation and not sent yet (docs/decisions.md D79): kept outside the screen by the first round's id,
// so they outlive a live update, another presentation and the next round. Only for this run of the app.
import { useCallback, useState } from "react";

type Words = Record<string, string>;
export type Kept = { words: Words; /** The column opened or closed by the person; null: they never did. */ column: boolean | null };
const all = new Map<string, Kept>();
export const keptOf = (thread: string): Kept => {
  let k = all.get(thread);
  if (!k) all.set(thread, (k = { words: {}, column: null }));
  return k;
};

/** Which field: general words, a new mark's, a reply, a mark's own words, or words to an answer. */
export const field = {
  talk: "talk",
  mark: "mark",
  reply: (id: string) => `reply:${id}`,
  edit: (id: string) => `edit:${id}`,
  ask: (item: number | null) => `ask:${item ?? 0}`,
};

/** Some field still there holds words: another presentation then waits (D19). `gone`: marks that are no longer. */
export const anyWords = (words: Words, marks: { id: string }[]): boolean =>
  Object.entries(words).some(([k, v]) => {
    const id = /^(?:reply|edit):(.*)$/.exec(k)?.[1];
    return v.trim() !== "" && (id == null || marks.some((m) => m.id === id));
  });

export type Drafts = { words: Words; get(key: string): string; set(key: string, text: string | null): void };

export function useDrafts(thread: string): Drafts {
  const kept = keptOf(thread);
  const [, draw] = useState(0);
  const set = useCallback(
    (key: string, text: string | null) => {
      const { [key]: _, ...rest } = kept.words;
      kept.words = text ? { ...rest, [key]: text } : rest;
      draw((n) => n + 1);
    },
    [kept],
  );
  return { words: kept.words, get: (key) => kept.words[key] ?? "", set };
}
