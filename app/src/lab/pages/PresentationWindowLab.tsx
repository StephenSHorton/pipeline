// A presentation as the app shows it: the whole window under the top bar. One variant at a time, `#/presentation-window/<variant>`.
import { useEffect, useState } from "react";
import { Presentation } from "../../kit/presentation/Presentation";
import type { MakeField } from "../../kit/start-make/field";
import { TopBar } from "../../kit/top-bar/TopBar";
import { loadSample, useLabTalk, VARIANTS } from "../samplePresent";

const noop = () => undefined;
const FIELD: MakeField = { words: "", onWordsChange: noop, file: null, onRemoveFile: noop, onPick: noop, size: 512, onSizeChange: noop, four: false, onFourChange: noop, onMake: noop };
const variant = () => window.location.hash.split("/")[2] || "explained";

export function PresentationWindowLab() {
  const [v, setV] = useState(variant);
  useEffect(() => {
    const on = () => setV(variant());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return <Window key={v} name={v in VARIANTS ? v : "explained"} />;
}

function Window({ name }: { name: string }) {
  const { shown: start, measured } = VARIANTS[name]!;
  const { shown, talk, agent } = useLabTalk(start);
  const [typing, setTyping] = useState(false);
  // the agent speaks while the person looks
  useEffect(() => {
    if (name !== "live") return;
    const t = [setTimeout(() => agent.mark(), 5000), setTimeout(() => agent.say("The back no longer drops. Look at mark 1."), 6000)];
    return () => t.forEach(clearTimeout);
  }, [name, agent]);
  return (
    <div className="lab-window" data-typing={typing || undefined}>
      <TopBar set={{ name: "farm", path: "/sets/farm", sets: [], onGo: noop, onNew: noop, onFolder: noop, onPresentations: noop }} assetName="Presentation" make={FIELD} needs={[]} onNeed={noop} onSettings={noop} />
      <Presentation shown={shown} measured={measured} talk={talk} onTyping={setTyping} onRound={(id) => (window.location.hash = id === "p-1" ? "#/presentation-window/older" : "#/presentation-window/three")} load={loadSample} back="Back to Hen" onBack={noop} />
    </div>
  );
}
