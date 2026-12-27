// What an agent presents (docs/decisions.md D58): its models from the core's own copies, in the kit's Presentation.
import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import type { Presentation as Presented } from "../api/contract";
import { Button } from "../kit/button/Button";
import { Presentation } from "../kit/presentation/Presentation";

type Props = { id: string; back: string; onBack: () => void };

export function PresentScreen({ id, back, onBack }: Props) {
  const a = api();
  const [shown, setShown] = useState<Presented | null>(null);
  const [gone, setGone] = useState(false);
  useEffect(() => {
    a.read_presentation(id).then(setShown, () => setGone(true));
  }, [a, id]);
  const load = useCallback((file: string) => a.read_presented(id, file), [a, id]);
  if (gone)
    return (
      <main className="app-empty">
        <p>This presentation is no longer here.</p>
        <Button onClick={onBack}>{back}</Button>
      </main>
    );
  if (!shown) return <main className="app-empty" aria-busy="true" />;
  return <Presentation shown={shown} load={load} back={back} onBack={onBack} />;
}
