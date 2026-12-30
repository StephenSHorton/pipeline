// What an agent presents (docs/decisions.md D58, D79): its models from the core's own copies, in the kit's Presentation, live:
// what is said and measured is read again when the core says so, and nothing else on the screen moves.
import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../api/client";
import type { Measured, NewMark, Presentation as Presented } from "../api/contract";
import { Button } from "../kit/button/Button";
import { Presentation } from "../kit/presentation/Presentation";
import { newer, type Talk } from "../kit/presentation/talk";
import { useShell } from "./App";
import { oneAtATime } from "./logic";

type Props = { id: string; back: string; onBack: () => void; onRound: (id: string) => void };

export function PresentScreen({ id, back, onBack, onRound }: Props) {
  const a = api();
  const shell = useShell();
  const [shown, setShown] = useState<Presented | null>(null);
  const [measured, setMeasured] = useState<Measured[] | null>(null);
  const [gone, setGone] = useState(false);
  // many events come close together: one read at a time, and one more when something changed meanwhile
  const read = useMemo(
    () => ({
      talk: oneAtATime(() => a.read_presentation(id).then((p) => setShown((had) => newer(had, p)), () => setGone(true))),
      // a core that measures nothing has no heat maps to show
      measured: oneAtATime(() => a.read_measured(id).then(setMeasured, () => undefined)),
    }),
    [a, id],
  );
  useEffect(() => {
    read.talk();
    read.measured();
    return shell.listen((e) => {
      if (e.channel === "presentation-event" && e.event.id === id) (e.event.what === "measured" ? read.measured : read.talk)();
      // its next round came while something was typed here: this one can now only be read
      else if (e.channel === "present" && e.event.replaces === id) read.talk();
    });
  }, [id, read, shell.listen]);
  const load = useCallback((file: string) => a.read_presented(id, file), [a, id]);
  const talk = useMemo<Talk>(() => {
    // done once it shows: the core's event comes too, and may come later
    const then = async <T,>(p: Promise<T>) => {
      const x = await p;
      await a.read_presentation(id).then((got) => setShown((had) => newer(had, got)), () => undefined);
      return x;
    };
    // words begun before the next round came go to the newest, where the agent waits now
    const newest = async (): Promise<Presented> => {
      let p = await a.read_presentation(id);
      while (p.replaced_by) p = await a.read_presentation(p.replaced_by);
      return p;
    };
    const onNewest = async (m: NewMark) => {
      const [here, there] = [await a.read_presentation(id), await newest()];
      if (here.id === there.id) return a.person_mark(id, m);
      const item = there.items.findIndex((x) => x.name === here.items[m.item - 1]?.name) + 1;
      if (!item) throw new Error("This model is not in the next round");
      return a.person_mark(there.id, { ...m, item });
    };
    return {
      mark: (m) => then(onNewest(m)),
      say: (text, mark) => then(mark == null ? newest().then((p) => a.person_say(p.id, text, null)) : a.person_say(id, text, mark)),
      change: (mark, change) => then(a.person_change(id, mark, change)),
      answer: (item, answer) => then(a.person_answer(id, item, answer)),
    };
  }, [a, id]);
  if (gone && !shown)
    return (
      <main className="app-empty">
        <p>This presentation is no longer here.</p>
        <Button onClick={onBack}>{back}</Button>
      </main>
    );
  if (!shown) return <main className="app-empty" aria-busy="true" />;
  return <Presentation shown={shown} measured={measured} talk={talk} onTyping={shell.setTyping} onRound={onRound} load={load} back={back} onBack={onBack} />;
}
