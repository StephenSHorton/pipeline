import { useEffect, useRef, useState } from "react";
import { SAMPLE_EXPLAINED, SAMPLE_KEPT, SAMPLE_PRESENTATION } from "../../api/samples";
import type { Ask, Presentation as Presented, PresentedItem } from "../../api/contract";
import { AskBox } from "../../kit/presentation/AskBox";
import { Column } from "../../kit/presentation/Column";
import { useDrafts } from "../../kit/presentation/drafts";
import { COLOURS, KINDS } from "../../kit/presentation/explain/rules";
import { NO_LAYERS } from "../../kit/presentation/explain/types";
import { HeatKey, LookControls } from "../../kit/presentation/LookControls";
import { PastList } from "../../kit/presentation/PastList";
import { Presentation } from "../../kit/presentation/Presentation";
import { curvesOf, type Talk } from "../../kit/presentation/talk";
import { Timeline } from "../../kit/presentation/Timeline";
import { herd, loadSample, VARIANTS } from "../samplePresent";
import { SAMPLE_MEASURED } from "../sampleHeat";
import { Page, State } from "../State";
import "../../kit/view-controls/view-controls.css";

const noop = () => undefined;
const { items } = SAMPLE_PRESENTATION;
const [pony, , lamp] = items as [PresentedItem, PresentedItem, PresentedItem];
const alone = (it: PresentedItem): PresentedItem => ({ ...it, before: null });
const inside = { file: "walkerInside", what: "Version 4", clips: ["Walk", "Nod"] };

function Shown({ title = SAMPLE_PRESENTATION.title, items }: { title?: string; items: PresentedItem[] }) {
  return (
    <div className="lab-prs">
      <Presentation shown={{ ...SAMPLE_PRESENTATION, title, items }} load={loadSample} back="Back to Hen" onBack={noop} />
    </div>
  );
}

const idle: Talk = { mark: () => new Promise(noop), say: async () => undefined, change: async () => undefined, answer: async () => undefined };
/** The paint's two colours, as the presentation gives them to its parts. */
const paint = { "--agent": COLOURS.agent, "--person": COLOURS.person } as React.CSSProperties;

function Time({ curves = false, at = 0.3, point, marks = false }: { curves?: boolean; at?: number; point?: number; marks?: boolean }) {
  const clock = useRef(at);
  const moved = useRef<(() => void) | null>(null);
  return (
    <div className="lab-wide vcl" style={paint}>
      <Timeline
        name={curves ? "Pony" : null}
        seconds={[1, 1]}
        steps={48}
        curves={curves ? curvesOf(SAMPLE_MEASURED[0]!.clips[0]!, "stretch") : []}
        kind={curves ? "stretch" : null}
        marks={marks ? SAMPLE_EXPLAINED.marks.filter((m) => m.at != null).map((m, i) => ({ ...m, at: 0.25 + i * 0.3 })) : []}
        open={marks ? "m-1" : null}
        clock={clock}
        moved={moved}
        onScrub={(x) => {
          clock.current = x;
          moved.current?.();
        }}
        onMark={noop}
        point={point}
      />
    </div>
  );
}

function Side({ shown, talk = idle, open = null, brush, trouble = null, thread }: { shown: Presented; talk?: Talk | null; open?: string | null; brush?: "ready" | "painted"; trouble?: string | null; thread: string }) {
  const [on, setOn] = useState(open);
  const drafts = useDrafts(thread);
  return (
    <div className="lab-prc" style={paint}>
      <Column
        shown={shown}
        talk={talk}
        heat="stretch"
        open={on}
        onOpen={(m) => setOn(m?.id ?? null)}
        onWalk={noop}
        drafts={drafts}
        brush={brush ? { size: 0.08, onSize: noop, painted: brush === "painted" ? { row: 0, side: "now" } : null, onUndo: noop, onDiscard: noop, onSend: async () => undefined, onKey: () => false } : null}
        trouble={trouble}
        onTrouble={noop}
        onLeave={noop}
      />
    </div>
  );
}

function Asked({ ask, talk = idle }: { ask: Ask; talk?: Talk | null }) {
  const drafts = useDrafts("lab-ask");
  return (
    <div className="lab-ask">
      <AskBox ask={ask} item={1} about="Pony" talk={talk} drafts={drafts} onTrouble={noop} />
    </div>
  );
}

const ask: Ask = { text: "Which is better?", options: ["Before", "Now"], answer: null };
const HAS = { inside: false, bones: true, trails: true, ghost: true };
const heat = { kinds: [...KINDS], coming: false };
const control = { onLayers: noop, last: "stretch" as const, hasMarks: true, has: HAS, flip: { on: false, onChange: noop }, brush: { on: false, onChange: noop } };

export function PresentationLab() {
  // still pictures of the open menus: a menu that is open from the start would take the page's focus
  const [menus, setMenus] = useState(false);
  useEffect(() => setMenus(true), []);
  return (
    <Page
      title="Presentation"
      intro={
        <>
          What an agent puts in front of the person: one row per model, before and now, under one camera and on one clock. The animals and lamps are built in code; every name and number is a sample. In a whole window:{" "}
          {Object.keys(VARIANTS).map((v) => (
            <a key={v} className="lab-link" href={`#/presentation-window/${v}`}>
              {v}
            </a>
          ))}
        </>
      }
    >
      <State name="Three models" note="Drag any tile: all turn. The lamp has no clip and stands." wide>
        <Shown items={items} />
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
      <State name="More rows than fit" note="They scroll; a pinch zooms." wide>
        <Shown items={herd(5)} />
      </State>
      <State name="Timeline, no heat map" wide>
        <Time />
      </State>
      <State name="Timeline with a heat map's curves" note="Before broken, now whole; the highest point of each." wide>
        <Time curves />
      </State>
      <State name="Timeline, pointed at, with marks" note="The agent's square, the person's round; one is open." wide>
        <Time curves marks point={0.62} />
      </State>
      <State name="Controls, all off" wide>
        <div className="vcl lab-wide">
          <LookControls {...control} layers={NO_LAYERS} heat={heat} />
        </div>
      </State>
      <State name="Controls, on" wide>
        <div className="vcl lab-wide">
          <LookControls {...control} layers={{ ...NO_LAYERS, heat: "stretch", ghost: true, bones: true }} heat={heat} flip={{ on: true, onChange: noop }} brush={{ on: true, onChange: noop }} />
        </div>
      </State>
      <State name="Controls, better or worse" wide>
        <div className="vcl lab-wide">
          <LookControls {...control} layers={{ ...NO_LAYERS, heat: "twitch", compare: true, worst: true }} heat={heat} last="twitch" compares />
        </div>
      </State>
      <State name="Controls, still measuring" wide>
        <div className="vcl lab-wide">
          <LookControls {...control} layers={NO_LAYERS} heat={{ kinds: [], coming: true }} last={null} hasMarks={false} />
        </div>
      </State>
      <State name="Heat menu">
        <div className="lab-up">{menus && <LookControls {...control} layers={{ ...NO_LAYERS, heat: "stretch" }} heat={heat} compares hasMarks={false} flip={null} brush={null} open="heat" />}</div>
      </State>
      <State name="Layers menu">
        <div className="lab-up">{menus && <LookControls {...control} layers={{ ...NO_LAYERS, bones: true }} heat={{ kinds: [], coming: false }} hasMarks={false} flip={null} brush={null} open="layers" />}</div>
      </State>
      <State name="The colours' key">
        <div className="lab-keys">
          {KINDS.map((k) => (
            <HeatKey key={k} kind={k} />
          ))}
          <HeatKey kind="stretch" compare />
        </div>
      </State>
      <State name="Asked">
        <Asked ask={ask} />
      </State>
      <State name="Answered, with words">
        <Asked ask={{ ...ask, answer: { pick: "Now", text: "But look at mark 1", made: SAMPLE_PRESENTATION.at } }} />
      </State>
      <State name="Long answers, only to read">
        <Asked talk={null} ask={{ text: "Where should the weight go while it turns?", options: ["Onto the outer front leg", "Even on all four", "Onto the hind legs"], answer: { pick: "Even on all four", text: null, made: SAMPLE_PRESENTATION.at } }} />
      </State>
      <State name="Conversation">
        <Side shown={SAMPLE_EXPLAINED} thread="lab-1" />
      </State>
      <State name="A mark is open">
        <Side shown={SAMPLE_EXPLAINED} open="m-1" thread="lab-2" />
      </State>
      <State name="An earlier round, only to read">
        <Side shown={SAMPLE_EXPLAINED} open="m-1" talk={null} thread="lab-3" />
      </State>
      <State name="Nothing said yet">
        <Side shown={SAMPLE_PRESENTATION} thread="lab-4" />
      </State>
      <State name="Brush, nothing painted">
        <Side shown={SAMPLE_EXPLAINED} brush="ready" thread="lab-5" />
      </State>
      <State name="Brush, painted">
        <Side shown={SAMPLE_EXPLAINED} brush="painted" thread="lab-6" />
      </State>
      <State name="Refused">
        <Side shown={{ ...SAMPLE_PRESENTATION, talk: SAMPLE_EXPLAINED.talk }} trouble="There are 300 lines already; up to 300 are kept" thread="lab-7" />
      </State>
      <State name="Past presentations" wide>
        <div className="lab-wide">
          <PastList list={SAMPLE_KEPT} onOpen={noop} />
        </div>
      </State>
    </Page>
  );
}
