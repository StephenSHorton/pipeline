// Where the person's word goes when the presentation on screen has a next round by now (docs/decisions.md D79): to the newest,
// where the agent waits. Free of React, so bun tests cover it.
import type { NewMark, Presentation, VersionsApi } from "../api/contract";
import { LIMITS } from "../kit/presentation/explain/rules";
import type { Talk } from "../kit/presentation/talk";

type Core = Pick<VersionsApi, "read_presentation" | "person_mark" | "person_say" | "person_change" | "person_answer">;

const QUOTE = 80;
const short = (s: string) => (s.length > QUOTE ? `${s.slice(0, QUOTE - 1).trimEnd()}…` : s);

/** What the person can do to presentation `id`; `after` reads it again, so that what was done shows once it is done. */
export function talkOf(a: Core, id: string, after: () => Promise<unknown>): Talk {
  const newest = async (): Promise<Presentation> => {
    let p = await a.read_presentation(id);
    while (p.replaced_by) p = await a.read_presentation(p.replaced_by);
    return p;
  };
  /** `here`: the round on screen; `there`: the newest. A round that came in the middle of it: once more, to that one. */
  const send = async <T>(f: (here: Presentation, there: Presentation) => Promise<T>): Promise<T> => {
    const here = await a.read_presentation(id);
    let there = await newest();
    for (;;) {
      try {
        const done = await f(here, there);
        await after();
        return done;
      } catch (e) {
        const next = await newest();
        if (next.id === there.id) throw e;
        there = next;
      }
    }
  };
  /** In the round's own talk, with what it is about in front; words that leave no room for that follow in a line of their own. */
  const aside = async (there: Presentation, about: string, text: string) => {
    const whole = `${about}: ${text}`;
    for (const line of whole.length <= LIMITS.text ? [whole] : [`${about}:`, text]) await a.person_say(there.id, line, null);
  };
  const markIn = (p: Presentation, n: number) => p.marks.find((m) => m.n === n);
  const itemIn = (here: Presentation, there: Presentation, item: number) => there.items.findIndex((x) => x.name === here.items[item - 1]?.name) + 1;

  return {
    mark: (m: NewMark) =>
      send((here, there) => {
        const item = here.id === there.id ? m.item : itemIn(here, there, m.item);
        if (!item) throw new Error("This model is not in the next round");
        return a.person_mark(there.id, { ...m, item });
      }),
    say: (text, mark) =>
      send<unknown>((here, there) => {
        if (mark == null || here.id === there.id) return a.person_say(there.id, text, mark);
        const m = markIn(here, mark);
        // a number is a round's own, an id goes on
        const same = m && there.marks.find((x) => x.id === m.id);
        if (same) return a.person_say(there.id, text, same.n);
        const said = m?.text || m?.place;
        return aside(there, `On mark ${mark}${said ? `, "${short(said)}"` : ""}`, text);
      }),
    change: (mark, change) =>
      send<unknown>((here, there) => {
        if (here.id === there.id) return a.person_change(id, mark, change);
        const m = markIn(here, mark);
        const same = m && there.marks.find((x) => x.id === m.id);
        if (same) return a.person_change(there.id, same.n, change);
        if (change.text) return aside(there, `On mark ${mark}`, change.text);
        throw new Error("This mark is not in the next round");
      }),
    answer: (item, answer) =>
      send<unknown>((here, there) => {
        if (here.id === there.id) return a.person_answer(id, item, answer);
        const ask = item == null ? here.ask : here.items[item - 1]?.ask;
        const to = item == null ? null : itemIn(here, there, item);
        const asks = to == null ? there.ask : there.items[to - 1]?.ask;
        if (ask && asks && asks.text === ask.text && (answer.pick == null || asks.options.includes(answer.pick))) return a.person_answer(there.id, to, answer);
        const said = [answer.pick, answer.text].filter(Boolean).join(". ");
        if (!ask || !said) throw new Error("This question is not in the next round");
        return aside(there, `On "${item == null ? "" : `${here.items[item - 1]!.name}: `}${ask.text}"`, said);
      }),
  };
}
