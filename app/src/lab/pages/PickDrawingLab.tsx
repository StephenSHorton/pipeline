import { useState } from "react";
import { sampleSheet } from "../../api/samples";
import type { Shot } from "../../kit/pick-drawing/pick";
import { PickDrawing } from "../../kit/pick-drawing/PickDrawing";
import { Trouble } from "../../kit/trouble/Trouble";
import { flawWords } from "../../kit/words";
import { Page, State } from "../State";

const SHEET = sampleSheet();
const noop = () => undefined;
const shot = (k: number, o: Partial<Shot> = {}): Shot => ({ k, src: SHEET, done: true, usable: true, flaws: [], ...o });
const NONE: Partial<Shot> = { src: null, done: false, usable: false };
const FOUR: Shot[] = [shot(1), shot(2, { flaws: [flawWords("side"), flawWords("colour")] }), shot(3, { usable: false, flaws: [`front view is not used: ${flawWords("empty:front")}`] }), shot(4)];

function Live() {
  const [n, setN] = useState(4);
  const [picked, setPicked] = useState<number | null>(null);
  const shots = Array.from({ length: n }, (_, i) => FOUR[i] ?? shot(i + 1));
  return <PickDrawing shots={shots} picked={picked} onPick={setPicked} onMore={() => setN(n + 4)} onStop={() => setPicked(null)} />;
}

export function PickDrawingLab() {
  return (
    <Page
      title="Drawings to pick from"
      intro="What stands where the model will be while the drawings of “Draw 4, I'll pick” are made and wait. The sheets are plain synthetic shapes."
    >
      <State name="Live: waiting for a pick" note="A press on a drawing builds it; here it only says so. Another press changes the pick. Draw 4 more puts the new ones first." wide>
        <div className="lab-pick" data-live>
          <Live />
        </div>
      </State>
      <State name="Being drawn: one is there, the second is on its way" note="The first can be picked before the rest are done." wide>
        <div className="lab-pick">
          <PickDrawing shots={[shot(1), shot(2, NONE), shot(3, NONE), shot(4, NONE)]} drawing onPick={noop} paused />
        </div>
      </State>
      <State name="Hover, keyboard focus, one that is being checked" wide>
        <div className="lab-pick">
          <PickDrawing shots={[shot(1), shot(2), shot(3, { done: false, usable: false }), shot(4, NONE)]} drawing onPick={noop} force={{ 1: "hover", 2: "focus" }} paused />
        </div>
      </State>
      <State name="Picked, and waiting in line" wide>
        <div className="lab-pick">
          <PickDrawing shots={FOUR} picked={4} onPick={noop} onMore={noop} onStop={noop} />
        </div>
      </State>
      <State name="4 more wait in line" wide>
        <div className="lab-pick">
          <PickDrawing shots={FOUR} onPick={noop} onMore={noop} onStop={noop} moreInLine />
        </div>
      </State>
      <State name="Stopped half way" note="What was drawn can still be picked." wide>
        <div className="lab-pick">
          <PickDrawing
            shots={[shot(1), shot(2), shot(3, NONE), shot(4, NONE)]}
            onPick={noop}
            trouble={<Trouble under stopped trouble={{ say: "You stopped it.", hint: "Start again draws the ones that are missing.", again: "same", get_claude: false, details: null }} onAgain={noop} />}
          />
        </div>
      </State>
    </Page>
  );
}
