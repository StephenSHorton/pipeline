import { useCallback } from "react";
import type { PresentedItem } from "../../api/contract";
import { SAMPLE_PRESENTATION } from "../../api/samples";
import { Presentation } from "../../kit/presentation/Presentation";
import { SAMPLE_GLB } from "../sampleMeshes";
import { Page, State } from "../State";

const noop = () => undefined;
const { items } = SAMPLE_PRESENTATION;
const [pony, , lamp] = items as [PresentedItem, PresentedItem, PresentedItem];
const alone = (it: PresentedItem): PresentedItem => ({ ...it, before: null });
const inside = { file: "walkerInside", what: "Version 4", clips: ["Walk", "Nod"] };
const FIVE = ["Pony", "Calf", "Donkey", "Mule", "Foal"].map((name) => ({ ...pony, name }));

function Shown({ title = SAMPLE_PRESENTATION.title, items }: { title?: string; items: PresentedItem[] }) {
  const load = useCallback(async (file: string) => {
    const g = SAMPLE_GLB[file as keyof typeof SAMPLE_GLB];
    if (!g) throw new Error("The model could not be read");
    return g;
  }, []);
  return (
    <div className="lab-prs">
      <Presentation shown={{ title, by: SAMPLE_PRESENTATION.by, items }} load={load} back="Back to Hen" onBack={noop} />
    </div>
  );
}

export function PresentationLab() {
  return (
    <Page title="Presentation" intro="What an agent puts in front of the person: one row per model, before and now, under one camera and on one clock. The animals and lamps are built in code; every name is a sample.">
      <State name="Three models" note="Drag any tile: all turn. The lamp has no clip and stands." wide>
        <Shown items={items} />
      </State>
      <State name="More rows than fit" note="They scroll; a pinch zooms." wide>
        <Shown items={FIVE} />
      </State>
      <State name="Models with inside parts" note="Skin, Half and Inside while they walk; the first row's before has none and keeps its skin." wide>
        <Shown title="Under the skin" items={[{ ...pony, now: inside }, { ...pony, name: "Calf", before: null, now: inside }]} />
      </State>
      <State name="New models, with nothing before" wide>
        <Shown title="Two new models" items={[alone(lamp), alone(pony)]} />
      </State>
      <State name="One row without a before, one that cannot be read" wide>
        <Shown items={[pony, alone(pony), { ...lamp, now: { ...lamp.now, file: "gone" } }]} />
      </State>
    </Page>
  );
}
