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
  // the question's own words are part of it: another question in its place never finds words meant for this one
  ask: (item: number | null, question: string) => `ask:${item ?? 0}:${question}`,
};

/** A row's question, with whose it is: "Pig: Which is better?" */
export const asked = (name: string, question: string): string => `${name}: ${question}`;

type Shown = { marks: { id: string }[]; ask: { text: string } | null; items: { name: string; ask?: { text: string } | null }[] };
/** The field a key is of is on the screen. `painted`: there is paint, and so the new mark's own field. */
function there(key: string, shown: Shown, painted: boolean): boolean {
  if (key === field.mark) return painted;
  const id = /^(?:reply|edit):(.*)$/.exec(key)?.[1];
  if (id != null) return shown.marks.some((m) => m.id === id);
  return !key.startsWith("ask:") || [shown.ask && field.ask(null, shown.ask.text), ...shown.items.map((it, i) => it.ask && field.ask(i + 1, asked(it.name, it.ask.text)))].includes(key);
}

/** Some field on the screen holds words: another presentation then waits (D19). */
export const anyWords = (words: Words, shown: Shown, painted = false): boolean => Object.entries(words).some(([k, v]) => v.trim() !== "" && there(k, shown, painted));

/** Words whose question or mark is gone, for the general field: [their keys, what to put there]. A new mark's wait for the next paint. */
export function leftOver(words: Words, shown: Shown): { keys: string[]; text: string } {
  const gone = Object.entries(words).filter(([k, v]) => v.trim() !== "" && k !== field.mark && !there(k, shown, false));
  const said = gone.map(([k, v]) => {
    const question = /^ask:\d+:([^]*)$/.exec(k)?.[1];
    return question ? `On "${question}": ${v}` : v;
  });
  return { keys: gone.map(([k]) => k), text: said.join("\n") };
}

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
