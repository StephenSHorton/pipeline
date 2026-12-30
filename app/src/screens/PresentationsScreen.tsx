// What agents have shown and the app still keeps (docs/decisions.md D79), to open again.
import { ArrowLeft } from "lucide-react";
import type { KeptPresentation } from "../api/contract";
import { Button } from "../kit/button/Button";
import { PastList } from "../kit/presentation/PastList";

type Props = { list: KeptPresentation[]; back: string; onBack: () => void; onOpen: (id: string) => void };

export function PresentationsScreen({ list, back, onBack, onOpen }: Props) {
  return (
    <main className="pss">
      <header>
        <Button onClick={onBack}>
          <ArrowLeft size={14} strokeWidth={2} aria-hidden="true" />
          {back}
        </Button>
        <h1>Presentations</h1>
      </header>
      {list.length ? <PastList list={list} onOpen={onOpen} /> : <p>No presentations are kept.</p>}
    </main>
  );
}
