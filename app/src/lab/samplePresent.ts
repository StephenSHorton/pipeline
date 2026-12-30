// The lab's presentations that explain themselves (docs/decisions.md D79), and a stand-in for the core: what the person says or
// paints is added here, in memory.
import { useCallback, useMemo, useRef, useState } from "react";
import type { Mark, Measured, Presentation, PresentedItem, Said } from "../api/contract";
import { QUIET, SAMPLE_EXPLAINED, SAMPLE_PRESENTATION } from "../api/samples";
import type { Talk } from "../kit/presentation/talk";
import { SAMPLE_HEAT, SAMPLE_MEASURED } from "./sampleHeat";
import { SAMPLE_GLB } from "./sampleMeshes";

export async function loadSample(file: string): Promise<ArrayBuffer> {
  const g = SAMPLE_GLB[file as keyof typeof SAMPLE_GLB] ?? SAMPLE_HEAT[file];
  if (!g) throw new Error("The model could not be read");
  return g;
}

const NAMES = ["Pony", "Calf", "Donkey", "Mule", "Foal", "Goat", "Ram", "Ewe", "Lamb", "Hound", "Fox", "Boar"];
const [pony] = SAMPLE_PRESENTATION.items as [PresentedItem];
/** Every row the walker's walk. */
export const herd = (n: number): PresentedItem[] => NAMES.slice(0, n).map((name) => ({ ...pony, name }));
export const measuredHerd = (n: number): Measured[] => herd(n).map((_, i) => ({ ...SAMPLE_MEASURED[0]!, item: i + 1 }));

/** Three animals, all explained: the opening mark each way, a question a row. */
const three: Presentation = {
  ...SAMPLE_EXPLAINED,
  items: herd(3).map((it, i) => ({
    ...it,
    say: ["The back holds still while the legs swing", "The hind legs land softer", "The neck follows the step"][i],
    ask: { text: "Which is better?", options: ["Before", "Now"], answer: i === 0 ? SAMPLE_EXPLAINED.items[0]!.ask!.answer : null },
  })),
};
const one: Presentation = {
  ...SAMPLE_EXPLAINED,
  items: SAMPLE_EXPLAINED.items.slice(0, 1),
  marks: SAMPLE_EXPLAINED.marks.filter((m) => m.item === 1),
};
const twelve: Presentation = { ...three, items: herd(12).map((it, i) => ({ ...it, say: i % 3 ? "The back holds still" : null })), ask: { ...SAMPLE_EXPLAINED.ask! } };
const older: Presentation = { ...three, id: "p-1", round: 1, replaced_by: "p-2", listening: false };

export const VARIANTS: Record<string, { shown: Presentation; measured: Measured[] | null }> = {
  plain: { shown: SAMPLE_PRESENTATION, measured: null },
  "plain-one": { shown: { ...SAMPLE_PRESENTATION, items: herd(1) }, measured: null },
  "plain-twelve": { shown: { ...SAMPLE_PRESENTATION, items: herd(12) }, measured: null },
  measured: { shown: { ...SAMPLE_PRESENTATION, heat: "stretch" }, measured: SAMPLE_MEASURED },
  measuring: { shown: { ...SAMPLE_PRESENTATION, heat: "stretch" }, measured: SAMPLE_PRESENTATION.items.map((_, i) => ({ ...SAMPLE_MEASURED[1]!, item: i + 1 })) },
  explained: { shown: SAMPLE_EXPLAINED, measured: SAMPLE_MEASURED },
  one: { shown: one, measured: measuredHerd(1) },
  better: { shown: { ...three, compare: true, marks: [] }, measured: measuredHerd(3) },
  three: { shown: three, measured: measuredHerd(3) },
  twelve: { shown: twelve, measured: measuredHerd(12) },
  older: { shown: older, measured: measuredHerd(3) },
  live: { shown: { ...SAMPLE_PRESENTATION, ...QUIET }, measured: measuredHerd(3) },
};

export function useLabTalk(start: Presentation): { shown: Presentation; talk: Talk; agent: { say(text: string): void; mark(): void } } {
  const [shown, setShown] = useState(start);
  const now = useRef(shown);
  const put = useCallback((change: (p: Presentation) => Partial<Presentation>) => {
    now.current = { ...now.current, rev: now.current.rev + 1, ...change(now.current) };
    setShown(now.current);
  }, []);
  const said = (who: Said["who"], text: string): Said => ({ who, by: who === "person" ? "You" : "Claude Code", text, made: new Date().toISOString() });
  const talk = useMemo<Talk>(() => {
    const change = (n: number, f: (m: Mark) => Mark) => put((p) => ({ marks: p.marks.map((m) => (m.n === n ? f(m) : m)) }));
    return {
      async mark(m) {
        const n = Math.max(0, ...now.current.marks.map((x) => x.n)) + 1;
        const mark: Mark = { ...m, id: `m-${n}`, n, who: "person", by: "You", made: new Date().toISOString(), place: null, bones: [], numbers: {}, replies: [], done: false, problem: null, round: now.current.round };
        put((p) => ({ marks: [...p.marks, mark] }));
        return mark;
      },
      async say(text, mark) {
        if (text === "refuse") throw new Error("There are 300 lines already");
        if (mark == null) put((p) => ({ talk: [...p.talk, said("person", text)] }));
        else change(mark, (m) => ({ ...m, replies: [...m.replies, said("person", text)] }));
      },
      async change(n, c) {
        if (c.remove) put((p) => ({ marks: p.marks.filter((m) => m.n !== n) }));
        else change(n, (m) => ({ ...m, text: c.text ?? m.text, done: c.done ?? m.done }));
      },
      async answer(item, a) {
        const ask = <T extends Presentation["ask"]>(x: T): T => (x ? { ...x, answer: a.pick || a.text ? { ...a, made: new Date().toISOString() } : null } : x);
        put((p) => (item == null ? { ask: ask(p.ask) } : { items: p.items.map((it, i) => (i === item - 1 ? { ...it, ask: ask(it.ask ?? null) } : it)) }));
      },
    };
  }, [put]);
  const agent = useMemo(
    () => ({
      say: (text: string) => put((p) => ({ talk: [...p.talk, said("agent", text)] })),
      mark: () => put((p) => ({ marks: [...p.marks, { ...SAMPLE_EXPLAINED.marks[1]!, id: `m-${p.marks.length + 1}`, n: p.marks.length + 1 }] })),
    }),
    [put],
  );
  return { shown, talk, agent };
}
