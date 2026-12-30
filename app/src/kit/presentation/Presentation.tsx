// A presentation (docs/design-ui.md, "Presentation", D58, D79): the models an agent puts in front of the person. One row per
// model, Before and Now side by side, every tile under one camera and on one clock; heat, painted marks and layers over them;
// the conversation at the side.
// Look: the twin view's tiles and the view controls' row. Bencho: searched "before and after grid of 3D models compared
// side by side" (nothing draws 3D), "play pause button media control" (`simple-player`, Bencho Pro, read as a reference:
// paused from the start for reduced motion; not copied) and "playback speed normal or slow segmented switch" (nothing
// close). Behaviour: UI SDK Button, SegmentedControl, Select, Toggle, ScrollArea. The 3D is Explain (explain/): one renderer, scissor.
import { SegmentedControl, SegmentedControlIndicator, SegmentedControlItem } from "@ui-sdk/react/segmented-control";
import { Select, SelectContent, SelectItem, SelectItemIndicator, SelectTrigger } from "@ui-sdk/react/select";
import { Button as SdkButton } from "@ui-sdk/react/button";
import { Toggle } from "@ui-sdk/react/toggle";
import { ArrowLeft, Check, ChevronDown, Pause, Play } from "lucide-react";
import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import type { HeatKind, Mark, MarkView, Measured, Presentation as Presented } from "../../api/contract";
import { Button } from "../button/Button";
import type { InsideView } from "../inside-view/inside";
import { InsideSwitch } from "../inside-view/InsideSwitch";
import { SoftScroll } from "../soft-scroll/SoftScroll";
import type { Gesture } from "../twin-view/camera";
import { AskBox } from "./AskBox";
import { Column } from "./Column";
import { anyWords, field, keptOf, leftOver, useDrafts } from "./drafts";
import { Explain } from "./explain/Explain";
import { COLOURS } from "./explain/rules";
import { type ExplainView, type Layers, NO_LAYERS, type Painted, slotOf, type Tag } from "./explain/types";
import { LookControls } from "./LookControls";
import { allClips, clipNotes, clipOf, clipSaid, clockAt, lengths, moment, ROW_GAP, rowHeight, run, type Speed, stackedIn, stepsIn, stepTo } from "./play";
import { clipMeasured, compared, curvesOf, heardWord, heatKinds, heatNote, mostChanged, paintsOf, saysAnything, type Talk, timeSaid, walkTo } from "./talk";
import { Timeline } from "./Timeline";
import "../menu.css";
import "../size-picker/size-picker.css";
import "../view-controls/view-controls.css";
import "./presentation.css";

type Props = {
  shown: Presented;
  /** What was measured of its items; null: nothing, and nothing is coming. */
  measured?: Measured[] | null;
  /** What the person can do to it. Left out: it can only be looked at. */
  talk?: Talk;
  /** Words or paint wait to be sent: another presentation holds back (D19). */
  onTyping?: (typing: boolean) => void;
  /** Another round of it. */
  onRound?: (id: string) => void;
  /** One of its models' bytes, or a heat file's. */
  load: (file: string) => Promise<ArrayBuffer>;
  /** The words on the way back ("Back to Hen"). */
  back: string;
  onBack: () => void;
  /** How many screen pixels one rendered pixel covers (a look setting). Left out: the light table's 2 for one row, whose
   * tiles are as tall as its own; 1 for more, whose tiles are a half or a third of that: a model keeps about as many. */
  pixel?: number;
};

const still = () => typeof matchMedia !== "undefined" && matchMedia("(prefers-reduced-motion: reduce)").matches;
const SIDES = ["before", "now"] as const;

/** The keys of a field, a menu or a slider are its own. */
const typesIn = (el: HTMLElement) => el.matches("textarea, [contenteditable], input:not([type=range])") || !!el.closest("[role=menu], [role=listbox], [role=dialog]");

export function Presentation({ shown, measured = null, talk: mayTalk, onTyping, onRound, load, back, onBack, pixel: asked }: Props) {
  // a live update brings new objects: the models stay as long as their files do
  const same = JSON.stringify(shown.items.map(({ name, before, now, clip }) => ({ name, before, now, clip })));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const items = useMemo(() => shown.items, [same]);
  const thread = shown.rounds[0]?.id ?? shown.id;
  const drafts = useDrafts(thread);
  const pixel = asked ?? (items.length > 1 ? 1 : 2);
  // slot 2k is row k's before, 2k + 1 its now; a slot with no model draws nothing
  const files = useMemo(() => items.flatMap((it) => [it.before?.file ?? null, it.now.file]), [items]);
  const host = useRef<HTMLDivElement>(null);
  const stage = useRef<ExplainView | null>(null);
  const [state, setState] = useState<("loading" | "ready" | string)[]>(() => files.map(() => "loading"));
  const [playing, setPlaying] = useState(() => !still());
  const [speed, setSpeed] = useState<Speed>("normal");
  const [picked, setPicked] = useState<string | null>(null);
  const [height, setHeight] = useState(0);
  const [wide, setWide] = useState(0);
  const [view, setView] = useState<InsideView>("skin");
  const viewNow = useRef(view);
  viewNow.current = view;
  const clock = useRef(0);
  const clips = useMemo(() => allClips(items), [items]);
  const root = useRef<HTMLElement>(null);
  const [layers, setLayers] = useState<Omit<Layers, "heat" | "compare" | "worst">>(NO_LAYERS);
  /** The map the person picked; null: they never did, and it is the agent's, also when that changes. */
  const [own, setOwn] = useState<{ heat: HeatKind | null; compare: boolean } | null>(null);
  /** The map the open mark is about, until it closes or the person picks. */
  const [lent, setLent] = useState<HeatKind | null>(null);
  /** Null: as the map needs it (below). */
  const [worst, setWorst] = useState<boolean | null>(null);
  const [last, setLast] = useState<HeatKind | null>(shown.heat);
  const [flip, setFlip] = useState(false);
  const [brush, setBrush] = useState(false);
  const [size, setSize] = useState(0.06);
  const [painted, setPainted] = useState<Painted | null>(null);
  const [strokes, setStrokes] = useState(0);
  const wrote = painted != null || anyWords(drafts.words, shown);
  // an earlier round is only read; words begun before the next one came are still finished
  const talk = shown.replaced_by && !wrote ? null : (mayTalk ?? null);
  /** Space is down: with the brush, dragging turns the camera. */
  const [held, setHeld] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  /** The mark to fly to, once its clip plays. */
  const [flight, setFlight] = useState<Mark | null>(null);
  const flown = useRef(false);
  /** The row whose mark the camera was last brought to. */
  const visited = useRef<number | null>(null);
  /** The row that fills the stage. */
  const [zoom, setZoom] = useState<number | null>(null);
  /** The row last pressed, or pointed at for a moment. */
  const [touched, setTouched] = useState<number | null>(null);
  const [column, setColumn] = useState(() => keptOf(thread).column);
  const [trouble, setTrouble] = useState<string | null>(null);
  const moved = useRef<(() => void) | null>(null);
  const heats = useRef<(string | null)[]>([]);
  const stroke = useRef<{ at: number; view: MarkView } | null>(null);

  const secondsOf = (row: number) => {
    const clip = clipOf(items[row]!, picked);
    return [0, 1].map((k) => stage.current?.seconds(row * 2 + k, clip) ?? null) as [number | null, number | null];
  };
  const loaded = state.every((s, i) => files[i] == null || s !== "loading");

  useEffect(() => {
    const el = host.current!;
    const st = new Explain(el, { rows: items.length, pixel, clock: () => clock.current, still: still() });
    st.setInside(viewNow.current);
    items.forEach((it, r) => st.setClip(r, clipOf(it, picked)));
    stage.current = st;
    heats.current = [];
    st.brush.onChange = () => {
      setPainted(st.brush.painted());
      if (st.brush.painted()) setTrouble(null);
    };
    st.onTags = placeTags;
    for (const t of el.querySelectorAll<HTMLElement>("[data-slot-at]")) st.setTile(Number(t.dataset.slotAt), t);
    const size = () => {
      setHeight(el.clientHeight);
      setWide(el.clientWidth);
      st.resize();
    };
    size();
    const ro = new ResizeObserver(size);
    ro.observe(el);
    const scrolled = () => st.requestRender();
    el.addEventListener("scroll", scrolled, { capture: true, passive: true });
    let gone = false;
    files.forEach((file, i) => {
      if (!file) return;
      const it = items[i >> 1]!;
      load(file)
        .then((b) => st.load(i, b, (i % 2 ? it.now : it.before)?.front))
        .then(() => "ready")
        .catch((e) => String((e as Error)?.message ?? e) || "It could not be read")
        .then((s) => !gone && setState((p) => p.map((x, k) => (k === i ? s : x))));
    });
    return () => {
      gone = true;
      el.removeEventListener("scroll", scrolled, { capture: true });
      ro.disconnect();
      st.dispose();
      stage.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [files]);
  useEffect(() => stage.current?.setPixel(pixel), [pixel]);

  useEffect(() => {
    stage.current?.setInside(view);
  }, [view]);
  // read with every render: a model that comes in is a change of `state`
  const opens = state.includes("ready") && stage.current?.has.inside;

  // frame each row for the clip it plays, once all its models are in
  const rowsIn = items.map((_, r) => [0, 1].every((k) => files[r * 2 + k] == null || state[r * 2 + k] !== "loading")).join();
  useEffect(() => {
    items.forEach((it, r) => {
      stage.current?.setClip(r, clipOf(it, picked));
      if (rowsIn.split(",")[r] === "true") stage.current?.frame(r);
    });
  }, [items, rowsIn, picked]);

  // the row's height reaches the page after React draws it
  const row = rowHeight(height, zoom != null ? 1 : items.length);
  // one row alone has its name over it, and its two tiles beside or over each other: as its models are larger
  const alone = zoom ?? (items.length === 1 ? 0 : null);
  const stacked = alone != null && !!items[alone]!.before && loaded && stackedIn(wide, height, stage.current?.shape(alone) ?? 1);
  useEffect(() => stage.current?.requestRender(), [row, loaded, zoom, stacked]);

  // ---- what is drawn over the models ----
  const heat = useMemo(() => heatKinds(measured), [measured]);
  const clipNow = (r: number) => clipOf(items[r]!, picked);
  const clipsNow = items.map((_, r) => clipMeasured(measured?.find((m) => m.item === r + 1), clipNow(r)));
  // the kind asked for, as soon as any row has it
  const base = own ? own.heat : shown.heat;
  const asks = base && (lent ?? base);
  const heatOn = asks && heat.kinds.includes(asks) ? asks : null;
  const compares = heatOn != null && compared(clipsNow).includes(heatOn);
  const compareOn = compares && (own ? own.compare : shown.compare);
  // a jump of the skin is there for one moment, and two walks are not at the same step at one: these open as the worst in the clip
  const worstOn = worst ?? (compareOn || (heatOn === "twitch" && shown.marks.find((m) => m.id === open)?.at == null));
  const drawnLayers = useMemo<Layers>(() => ({ ...layers, heat: heatOn, compare: compareOn, worst: worstOn }), [layers, heatOn, compareOn, worstOn]);
  const lastKind = last && (heat.kinds.includes(last) || heat.coming) ? last : (heat.kinds[0] ?? null);
  useEffect(() => {
    if (shown.heat) setLast(shown.heat);
  }, [shown.heat]);
  const change = ({ heat: kind, compare, worst: most, ...rest }: Partial<Layers>) => {
    if (kind) setLast(kind);
    if (kind !== undefined || compare !== undefined) {
      setOwn({ heat: kind !== undefined ? kind : heatOn, compare: compare ?? (own ? own.compare : shown.compare) });
      setLent(null);
    }
    if (most !== undefined) setWorst(most);
    if (Object.keys(rest).length) setLayers((l) => ({ ...l, ...rest }));
  };
  useEffect(() => stage.current?.setLayers(drawnLayers), [files, drawnLayers]);
  useEffect(() => items.forEach((it, r) => stage.current?.setMarks(r, paintsOf(shown.marks, r, clipOf(it, picked)))), [items, files, picked, shown.marks]);
  useEffect(() => stage.current?.setOpen(open), [files, open]);
  useEffect(() => stage.current?.setFlip(flip), [files, flip]);
  useEffect(() => {
    if (stage.current) stage.current.brush.size = size;
  }, [files, size]);
  // a row's heat files are read when a heat map is first turned on, and again when another clip plays
  useEffect(() => {
    const st = stage.current;
    if (!heatOn || !st) return;
    items.forEach((it, r) => {
      const c = clipMeasured(measured?.find((m) => m.item === r + 1), clipOf(it, picked));
      for (const side of SIDES) {
        const slot = slotOf(r, side);
        const name = c?.[side]?.heat ?? null;
        if ((heats.current[slot] ?? null) === name) continue;
        heats.current[slot] = name;
        st.setHeat(slot, null);
        if (!name) continue;
        const wanted = () => stage.current === st && heats.current[slot] === name;
        load(name).then(
          (b) => wanted() && st.setHeat(slot, b),
          // read again at the next chance
          () => wanted() && (heats.current[slot] = null),
        );
      }
    });
  }, [items, files, measured, picked, heatOn, load]);

  // ---- the moment ----
  const moving = (r: number) => loaded && secondsOf(r).some((s) => s);
  const opened = shown.marks.find((m) => m.id === open);
  const timeRow = zoom ?? [opened && items[opened.item - 1] ? opened.item - 1 : null, touched].find((r) => r != null && moving(r)) ?? mostChanged(clipsNow, shown.heat, moving);
  const timeSeconds = loaded ? secondsOf(timeRow) : ([null, null] as [null, null]);
  const timeClip = clipsNow[timeRow] ?? null;
  const steps = stepsIn(timeClip?.moments ?? null, timeSeconds[1] || timeSeconds[0]);
  const scrub = (share: number, r = timeRow) => {
    setPlaying(false);
    clock.current = clockAt(share, ...secondsOf(r));
    stage.current?.requestRender();
    moved.current?.();
  };
  const curves = useMemo(() => curvesOf(timeClip, heatOn), [timeClip, heatOn]);

  // ---- the marks ----
  const go = (m: Mark | null) => {
    setOpen(m?.id ?? null);
    // off stays off; what was picked comes back when the mark closes
    setLent(m?.heat && heatOn && heat.kinds.includes(m.heat) ? m.heat : null);
    if (!m) {
      // back out of the flight, unless the person has turned the models since
      if (flown.current) stage.current?.home();
      flown.current = false;
      return;
    }
    if (!m.spots.length) return;
    const r = m.item - 1;
    if (!items[r]) return;
    setTouched(r);
    if (zoom != null) setZoom(r);
    if (!layers.marks) change({ marks: true });
    const other = m.clip != null && m.clip !== clipNow(r) && allClips([items[r]!]).includes(m.clip);
    if (other) setPicked(m.clip);
    setPlaying(false);
    if (m.at != null) {
      const ends = [0, 1].map((k) => stage.current?.seconds(r * 2 + k, other ? m.clip : clipNow(r)) ?? null) as [number | null, number | null];
      clock.current = clockAt(m.at, ...ends);
    }
    setFlight(m);
  };
  // after the frame for its clip (above) and the row that fills the stage
  useEffect(() => {
    if (!flight || !loaded) return;
    setFlight(null);
    moved.current?.();
    host.current?.querySelectorAll(".prs-rows > li")[flight.item - 1]?.scrollIntoView({ block: "nearest" });
    flown.current = true;
    visited.current = flight.item - 1;
    void stage.current?.flyTo(flight.item - 1, flight.spots, flight.side, flight.view);
  }, [flight, loaded]);
  const walk = (by: 1 | -1) => {
    const m = walkTo(shown.marks, open, by);
    if (m) go(m);
  };
  /** A row alone on the stage, or all of them again. The camera at another row's mark would show half of this one. */
  const fill = (r: number | null) => {
    if (r != null && visited.current != null && visited.current !== r) {
      if (opened && opened.item !== r + 1) go(null);
      stage.current?.home();
      flown.current = false;
      visited.current = null;
    }
    setZoom(r);
  };
  const markOf = (id: string | null) => shown.marks.find((m) => m.id === id) ?? null;

  // the numbers on the models are moved by hand after a frame
  const tags = useRef(new Map<string, HTMLElement>());
  const stood = useRef<Tag[]>([]);
  function placeTags(list: Tag[]) {
    stood.current = list;
    const on = new Set<string>();
    for (const t of list) {
      const key = `${t.slot}:${t.key}`;
      const el = tags.current.get(key);
      if (!el) continue;
      on.add(key);
      el.style.transform = `translate(${Math.round(t.x)}px, ${Math.round(t.y)}px)`;
      el.style.visibility = "visible";
      el.toggleAttribute("data-behind", t.hidden);
    }
    for (const [key, el] of tags.current) if (!on.has(key)) el.style.visibility = "hidden";
  }
  useEffect(() => placeTags(stood.current), [shown.marks, layers.marks, picked]);

  // ---- the brush ----
  const mayBrush = !!talk;
  const brushOn = brush && mayBrush;
  const setBrushOn = (on: boolean) => {
    setBrush(on);
    if (!on) stage.current?.brush.leave();
    // the next thing is to paint: Space and the size keys are the models'
    host.current?.focus({ preventScroll: true });
  };
  const resize = (by: number) => setSize((s) => Math.min(0.25, Math.max(0.02, Math.round((s + by) * 100) / 100)));
  const discard = () => {
    stage.current?.brush.clear();
    setPainted(null);
    // its words were about that paint
    drafts.set(field.mark, null);
  };
  const sendMark = async (text: string) => {
    if (!painted || !talk) return;
    const clip = clipNow(painted.row);
    const held = stage.current?.brush.held();
    await talk.mark({ item: painted.row + 1, side: painted.side, spots: painted.spots, clip, at: clip == null ? null : (stroke.current?.at ?? null), view: stroke.current?.view ?? null, heat: heatOn, text });
    // paint and words begun meanwhile are the next mark's
    stage.current?.brush.clear(held);
    if (!stage.current?.brush.painted() && !drafts.get(field.mark)) host.current?.focus({ preventScroll: true });
  };
  const brushKey = (e: { key: string; metaKey: boolean; ctrlKey: boolean }) => {
    if (!brushOn) return false;
    if ((e.metaKey || e.ctrlKey) && e.key === "z") stage.current?.brush.undo();
    else if (e.metaKey || e.ctrlKey) return false;
    else if (e.key === "[") resize(-0.01);
    else if (e.key === "]") resize(0.01);
    else return false;
    return true;
  };

  /** The brush's keys in the new mark's field, while it is empty: Space held still turns the models. */
  const wordKey = (e: React.KeyboardEvent) => {
    if (!brushOn || e.key !== " ") return brushKey(e);
    setHeld(true);
    return true;
  };

  const typing = !!talk && wrote;
  const report = useRef(onTyping);
  report.current = onTyping;
  useEffect(() => report.current?.(typing), [typing]);
  // words to a question or a mark that is no longer here: in the general field, to be seen, sent or thrown away
  const lost = shown.replaced_by || !talk ? "" : leftOver(drafts.words, shown).text;
  useEffect(() => {
    if (!lost) return;
    // as they are now: React may run this twice
    const { keys, text } = leftOver(keptOf(thread).words, shown);
    if (!text) return;
    const had = drafts.get(field.talk);
    for (const k of keys) drafts.set(k, null);
    drafts.set(field.talk, had ? `${had}\n${text}` : text);
    setColumn(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lost]);
  // leaving the screen with words in a field must not hold others back for good
  useEffect(() => () => report.current?.(false), []);

  // ---- the keys, when no field has the keyboard ----
  const key = (e: KeyboardEvent) => {
    const at = e.target as HTMLElement;
    const here = root.current!;
    // the page's own bar counts too: the button that brought this up may still have the keyboard
    if ((at.closest(".prs") ?? document.querySelector(".prs")) !== here) return;
    if (e.defaultPrevented || e.isComposing || e.altKey || typesIn(at)) return;
    if (brushKey(e)) return e.preventDefault();
    if (e.metaKey || e.ctrlKey) return;
    // with paint on the model a letter is the first of its words, never a shortcut: it is typed where the keyboard now is
    if (painted && talk && e.key.length === 1 && e.key !== " ") {
      here.querySelector<HTMLElement>(".prc-new textarea")?.focus({ preventScroll: true });
      return;
    }
    const k = e.key.toLowerCase();
    if (k === " ") {
      if (at.closest("button, [role=radio], [role=slider], input")) return;
      e.preventDefault();
      if (brushOn) setHeld(true);
      else if (!e.repeat && clips.length) setPlaying((p) => !p);
      return;
    }
    if ((k === "," || k === ".") && clips.length) {
      e.preventDefault();
      return scrub(stepTo(moment(clock.current, ...timeSeconds), steps, k === "." ? 1 : -1));
    }
    if (e.repeat) return;
    if (k === "h" && lastKind) change({ heat: heatOn ? null : lastKind });
    else if (k === "m" && shown.marks.length) change({ marks: !layers.marks });
    else if (k === "b" && mayBrush) setBrushOn(!brushOn);
    else if (k === "f" && pair) setFlip(true);
    else if (k === "n" || k === "p") walk(k === "n" ? 1 : -1);
    else if (k === "escape") {
      if (brushOn) setBrushOn(false);
      else if (zoom != null) fill(null);
      else if (open) go(null);
      else return;
    } else return;
    e.preventDefault();
  };
  const keyNow = useRef(key);
  keyNow.current = key;
  useEffect(() => {
    const down = (e: KeyboardEvent) => keyNow.current(e);
    const up = (e: KeyboardEvent) => {
      if (e.key === " ") setHeld(false);
      if (e.key.toLowerCase() === "f" && !typesIn(e.target as HTMLElement)) setFlip(false);
    };
    const away = () => {
      setHeld(false);
      setFlip(false);
    };
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    window.addEventListener("blur", away);
    return () => {
      window.removeEventListener("keydown", down);
      window.removeEventListener("keyup", up);
      window.removeEventListener("blur", away);
    };
  }, []);

  // the clock runs only while something plays: a paused presentation draws nothing
  useEffect(() => {
    if (!playing || !loaded || !clips.length) return;
    return run(clock, speed, () => {
      stage.current?.render();
      moved.current?.();
    });
  }, [playing, loaded, speed, clips.length]);

  /** What a pointer that is down does: turn, move, or paint. `still`: it has not moved, so it is a press. */
  const drag = useRef<{ x: number; y: number; does: "orbit" | "pan" | "paint"; id: number; still: boolean } | null>(null);
  // half a turn is the height of the whole stage, not of one low tile: a small drag stays a small turn
  const send = (g: Gesture, el: HTMLElement) => {
    flown.current = false;
    stage.current?.gesture(g, (g.kind === "orbit" ? host.current! : el).clientHeight);
  };

  // the wheel zooms; where the rows scroll it scrolls them, and a pinch (or Ctrl with the wheel) zooms
  useEffect(() => {
    const el = host.current!;
    const wheel = (e: WheelEvent) => {
      const tile = (e.target as HTMLElement).closest<HTMLElement>(".prs-view");
      const list = el.querySelector(".sfs-viewport")!;
      if (!tile || (list.scrollHeight > list.clientHeight + 1 && !e.ctrlKey && !e.metaKey)) return;
      e.preventDefault();
      send({ kind: "zoom", deltaY: e.ctrlKey ? e.deltaY * 6 : e.deltaY }, tile);
    };
    el.addEventListener("wheel", wheel, { passive: false });
    return () => el.removeEventListener("wheel", wheel);
  }, []);

  // the arrow keys turn the models; up and down scroll the rows instead when there are more than fit
  const keys = (e: React.KeyboardEvent<HTMLDivElement>) => {
    const by = { ArrowLeft: [-30, 0], ArrowRight: [30, 0], ArrowUp: [0, -20], ArrowDown: [0, 20] }[e.key];
    if (!by || e.target !== e.currentTarget) return;
    e.preventDefault();
    const list = e.currentTarget.querySelector(".sfs-viewport")!;
    if (by[1] && list.scrollHeight > list.clientHeight + 1) list.scrollBy(0, Math.sign(by[1]) * (row + ROW_GAP));
    else send({ kind: "orbit", dx: by[0]!, dy: by[1]! }, e.currentTarget);
  };

  // a pointer on its way to the timeline crosses rows: only one it rests on is pointed at
  const resting = useRef<ReturnType<typeof setTimeout>>(undefined);
  const point = (r: number | null) => {
    clearTimeout(resting.current);
    if (r != null) resting.current = setTimeout(() => setTouched(r), 350);
  };
  useEffect(() => () => clearTimeout(resting.current), []);

  const pair = items.some((it) => it.before);
  const said = clipSaid(items, picked);
  const showColumn = brushOn || painted != null || (column ?? saysAnything(shown));
  const says = shown.items.some((it) => it.say || it.ask);
  const status = heardWord(shown);
  const timed = clips.length > 0 && loaded && (timeSeconds[0] || timeSeconds[1]);

  return (
    <main
      className="prs"
      ref={root}
      data-ready={loaded || undefined}
      data-pair={pair || undefined}
      data-says={says || undefined}
      data-alone={alone != null || undefined}
      data-stacked={stacked || undefined}
      data-brush={(brushOn && !held) || undefined}
      style={{ "--agent": COLOURS.agent, "--person": COLOURS.person } as React.CSSProperties}
    >
      <header className="prs-head">
        <Button className="prs-back" onClick={onBack}>
          <ArrowLeft size={14} strokeWidth={2} aria-hidden="true" />
          {back}
        </Button>
        <h1>{shown.title}</h1>
        <span className="prs-by">
          {shown.by}
          {status && (
            <span className="prs-status" data-now={status === "Listening" || undefined} role="status">
              {status}
            </span>
          )}
        </span>
        {shown.rounds.length > 1 && onRound && (
          <Select modal={false} value={shown.id} onValueChange={(v) => v != null && v !== shown.id && onRound(v as string)}>
            <SelectTrigger className="szp" aria-label="Round" data-old={!!shown.replaced_by || undefined}>
              <span>Round </span>
              <span className="mono prs-clip">{shown.round}</span>
              <ChevronDown size={14} strokeWidth={2} aria-hidden="true" />
            </SelectTrigger>
            <SelectContent className="kmenu szp-menu" side="bottom" align="end" sideOffset={6} alignItemWithTrigger={false}>
              {[...shown.rounds].reverse().map((x) => (
                <SelectItem key={x.id} className="kmenu-item szp-item" value={x.id} label={`Round ${x.round}`}>
                  <SelectItemIndicator className="szp-check" keepMounted>
                    <Check size={13} strokeWidth={2.5} aria-hidden="true" />
                  </SelectItemIndicator>
                  <span>
                    Round {x.round}
                    <span className="kmenu-sub">{timeSaid(x.at)}</span>
                  </span>
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        )}
        {(talk || saysAnything(shown)) && (
          <Toggle
            className="prs-tog prs-side"
            pressed={showColumn}
            onPressedChange={(p) => {
              if (!p) {
                setBrush(false);
                discard();
              }
              keptOf(thread).column = p;
              setColumn(p);
            }}
          >
            Talk
          </Toggle>
        )}
      </header>
      <div className="prs-body" data-column={showColumn || undefined}>
        <div className="prs-main">
          {pair && alone == null && (
            <div className="prs-row prs-cols mono">
              <span />
              <span>Before</span>
              <span>{flip ? "Before" : "Now"}</span>
            </div>
          )}
          <div className="prs-stage" ref={host} role="group" aria-label="Models" tabIndex={0} onKeyDown={keys} style={{ "--prs-row": `${row}px`, "--prs-gap": `${ROW_GAP}px` } as React.CSSProperties}>
            <SoftScroll>
              <ul className="prs-rows">
                {items.map((it, r) => {
                  const secs = loaded ? lengths(...secondsOf(r)) : null;
                  const notes = [...clipNotes(it, picked, said), ...(secs ? [`Before ${secs[0]}`, `Now ${secs[1]}`] : [])];
                  const { say, ask } = shown.items[r]!;
                  const note = heatOn && heatNote(measured?.find((m) => m.item === r + 1), clipOf(it, picked), heatOn, compareOn);
                  const name = (
                    <div className="prs-name">
                      <h2>
                        {items.length > 1 ? (
                          <SdkButton className="prs-fill" aria-pressed={zoom === r} title={zoom === r ? "Show all" : "Show it alone"} onClick={() => fill(zoom === r ? null : r)}>
                            {it.name}
                          </SdkButton>
                        ) : (
                          it.name
                        )}
                      </h2>
                      {say && <p className="prs-told">{say}</p>}
                      {notes.map((n) => (
                        <p key={n} className="mono">
                          {n}
                        </p>
                      ))}
                      {/* its line is kept while no map is on: turning one on moves nothing */}
                      {(note || heat.kinds.length > 0 || heat.coming) && <p className="mono prs-note">{note}</p>}
                      {ask && <AskBox ask={ask} item={r + 1} about={it.name} talk={talk} drafts={drafts} onTrouble={setTrouble} />}
                    </div>
                  );
                  return (
                    <li key={r} className="prs-row" hidden={zoom != null && zoom !== r} onPointerEnter={() => point(r)} onPointerLeave={() => point(null)}>
                      {/* what is said of a low row may be taller than it */}
                      {says ? <SoftScroll className="prs-names">{name}</SoftScroll> : name}
                      {SIDES.map((side, k) => {
                        const m = it[side];
                        const i = r * 2 + k;
                        if (!m) return <Fragment key={side}>{pair && <span />}</Fragment>;
                        const s = state[i]!;
                        return (
                          <div
                            key={side}
                            className="prs-view"
                            data-side={side}
                            data-slot-at={i}
                            role="img"
                            aria-label={`${it.name}, ${side}: ${m.what}`}
                            onPointerDown={(e) => {
                              e.currentTarget.setPointerCapture(e.pointerId);
                              point(null);
                              setTouched(r);
                              const pan = e.shiftKey || e.button === 2;
                              let does: "orbit" | "pan" | "paint" = pan ? "pan" : "orbit";
                              if (brushOn && !held && !pan && e.button === 0) {
                                setPlaying(false);
                                // off the model there is nothing to paint: the drag turns it
                                if (stage.current?.brush.start(i, e.clientX, e.clientY)) does = "paint";
                              }
                              drag.current = { x: e.clientX, y: e.clientY, does, id: e.pointerId, still: true };
                            }}
                            onPointerMove={(e) => {
                              const d = drag.current;
                              const painting = brushOn && !held && (!d || d.does === "paint");
                              if (painting) stage.current?.brush.hover(i, e.clientX, e.clientY);
                              if (!d || d.id !== e.pointerId) return;
                              if (d.still && Math.hypot(e.clientX - d.x, e.clientY - d.y) < 4) return;
                              d.still = false;
                              if (d.does === "paint") stage.current?.brush.move(i, e.clientX, e.clientY);
                              else send({ kind: d.does, dx: e.clientX - d.x, dy: e.clientY - d.y }, e.currentTarget);
                              d.x = e.clientX;
                              d.y = e.clientY;
                            }}
                            onPointerLeave={() => stage.current?.brush.leave()}
                            onPointerUp={(e) => {
                              const d = drag.current;
                              drag.current = null;
                              if (d?.does === "paint") {
                                const st = stage.current!;
                                stroke.current = { at: moment(clock.current, ...secondsOf(r)), view: st.view() };
                                st.brush.end();
                                setStrokes((n) => n + 1);
                              } else if (d?.still && d.does === "orbit" && !brushOn) {
                                const m = markOf(stage.current?.markAt(i, e.clientX, e.clientY) ?? null);
                                if (m) go(m.id === open ? null : m);
                              }
                            }}
                            onPointerCancel={() => {
                              if (drag.current?.does === "paint") stage.current?.brush.end();
                              drag.current = null;
                            }}
                            onDoubleClick={() => items.length > 1 && !brushOn && fill(zoom === r ? null : r)}
                            onContextMenu={(e) => e.preventDefault()}
                          >
                            <span className="prs-what mono">
                              {alone != null && it.before && <b>{k === 0 || flip ? "Before" : "Now"}</b>}
                              {flip && k === 1 && it.before ? it.before.what : m.what}
                            </span>
                            {s !== "ready" && <span className="prs-say mono">{s}</span>}
                          </div>
                        );
                      })}
                    </li>
                  );
                })}
              </ul>
            </SoftScroll>
            {layers.marks && (
              <div className="prs-tags">
                {items.map((it, r) =>
                  paintsOf(shown.marks, r, clipOf(it, picked)).flatMap((p) =>
                    SIDES.filter((side) => it[side] && (p.side === "both" || p.side === side)).map((side) => {
                      const at = `${slotOf(r, side)}:${p.key}`;
                      return (
                        <SdkButton
                          key={at}
                          ref={(el: HTMLElement | null) => void (el ? tags.current.set(at, el) : tags.current.delete(at))}
                          className="prs-n prs-tag mono"
                          data-who={p.who}
                          data-open={p.key === open || undefined}
                          tabIndex={-1}
                          aria-label={`Mark ${p.n}`}
                          onClick={() => go(p.key === open ? null : markOf(p.key))}
                        >
                          {p.n}
                        </SdkButton>
                      );
                    }),
                  ),
                )}
              </div>
            )}
          </div>
          <div className="vcl prs-play">
            {clips.length > 0 && (
              <div className="prs-time" role="group" aria-label="Playback">
                <Button className="prs-toggle" onClick={() => setPlaying((p) => !p)}>
                  {playing ? <Pause size={14} strokeWidth={2} aria-hidden="true" /> : <Play size={14} strokeWidth={2} aria-hidden="true" />}
                  {playing ? "Pause" : "Play"}
                </Button>
                <SegmentedControl className="vcl-look" aria-label="Speed" value={speed} onValueChange={(v) => v && setSpeed(v as Speed)}>
                  <SegmentedControlIndicator className="vcl-look-ind" />
                  <SegmentedControlItem className="vcl-look-item mono" value="normal">
                    Normal
                  </SegmentedControlItem>
                  <SegmentedControlItem className="vcl-look-item mono" value="slow">
                    Slow
                  </SegmentedControlItem>
                </SegmentedControl>
                {timed ? (
                  <Timeline
                    name={items.filter((_, r) => moving(r)).length > 1 ? items[timeRow]!.name : null}
                    names={items.map((it) => it.name)}
                    seconds={timeSeconds}
                    steps={steps}
                    curves={curves}
                    kind={heatOn}
                    marks={layers.marks ? shown.marks.filter((m) => m.at != null && items[m.item - 1] && (m.clip == null || m.clip === clipNow(m.item - 1))) : []}
                    about={(m) => (items.length > 1 ? `Mark ${m.n}, ${items[m.item - 1]!.name}` : `Mark ${m.n}`)}
                    open={open}
                    clock={clock}
                    moved={moved}
                    onScrub={scrub}
                    onMark={go}
                  />
                ) : (
                  <span className="prs-gap" />
                )}
                {clips.length > 1 && (
                  <Select
                    modal={false}
                    value={said}
                    onValueChange={(v) => {
                      if (v == null) return;
                      clock.current = 0;
                      setPicked(v as string);
                    }}
                  >
                    <SelectTrigger className="szp" aria-label="Clip">
                      <span>Clip </span>
                      <span className="mono prs-clip">{said ?? "–"}</span>
                      <ChevronDown size={14} strokeWidth={2} aria-hidden="true" />
                    </SelectTrigger>
                    <SelectContent className="kmenu szp-menu" side="top" align="start" sideOffset={6} alignItemWithTrigger={false}>
                      {clips.map((c) => (
                        <SelectItem key={c} className="kmenu-item szp-item" value={c} label={c}>
                          <SelectItemIndicator className="szp-check" keepMounted>
                            <Check size={13} strokeWidth={2.5} aria-hidden="true" />
                          </SelectItemIndicator>
                          <span className="mono">{c}</span>
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                )}
              </div>
            )}
            <LookControls
              layers={drawnLayers}
              compares={compares}
              onLayers={change}
              heat={heat}
              last={lastKind}
              hasMarks={shown.marks.length > 0}
              has={stage.current?.has ?? { inside: false, bones: false, trails: false, ghost: false }}
              flip={pair ? { on: flip, onChange: setFlip } : null}
              brush={mayBrush ? { on: brushOn, onChange: setBrushOn } : null}
            >
              {opens && <InsideSwitch value={view} onChange={setView} />}
            </LookControls>
          </div>
        </div>
        {showColumn && (
          <Column
            shown={shown}
            talk={talk}
            heat={heatOn}
            open={open}
            onOpen={go}
            onWalk={walk}
            drafts={drafts}
            brush={brushOn || painted ? { size, onSize: setSize, painted, onUndo: () => stage.current?.brush.undo(), onDiscard: discard, onSend: sendMark, onKey: wordKey, strokes } : null}
            trouble={trouble}
            onTrouble={setTrouble}
            onLeave={() => host.current?.focus({ preventScroll: true })}
          />
        )}
      </div>
    </main>
  );
}
