// A presentation (docs/design-ui.md, "Presentation", D58): the models an agent puts in front of the person. One row per
// model, Before and Now side by side, every tile under one camera and on one clock.
// Look: the twin view's tiles and the view controls' row. Bencho: searched "before and after grid of 3D models compared
// side by side" (nothing draws 3D), "play pause button media control" (`simple-player`, Bencho Pro, read as a reference:
// paused from the start for reduced motion; not copied) and "playback speed normal or slow segmented switch" (nothing
// close). Behaviour: UI SDK Button, SegmentedControl, Select, ScrollArea. The canvas is PsxStage: one renderer, scissor.
import { SegmentedControl, SegmentedControlIndicator, SegmentedControlItem } from "@ui-sdk/react/segmented-control";
import { Select, SelectContent, SelectItem, SelectItemIndicator, SelectTrigger } from "@ui-sdk/react/select";
import { ArrowLeft, Check, ChevronDown, Pause, Play } from "lucide-react";
import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import type { Presentation as Presented } from "../../api/contract";
import { Button } from "../button/Button";
import type { InsideView } from "../inside-view/inside";
import { InsideSwitch } from "../inside-view/InsideSwitch";
import { parseGlb } from "../psx-viewport/prepare";
import { SoftScroll } from "../soft-scroll/SoftScroll";
import { type Gesture, START_LIGHT } from "../twin-view/camera";
import { PsxStage } from "../twin-view/stage";
import { allClips, clipNotes, clipOf, clipSaid, lengths, ROW_GAP, rowHeight, run, type Speed } from "./play";
import { type Posed, posable, poseRow, standRow } from "./pose";
import "../menu.css";
import "../size-picker/size-picker.css";
import "../view-controls/view-controls.css";
import "./presentation.css";

type Props = {
  shown: Pick<Presented, "title" | "by" | "items">;
  /** One of its models' bytes. */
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

export function Presentation({ shown, load, back, onBack, pixel: asked }: Props) {
  const { items } = shown;
  const pixel = asked ?? (items.length > 1 ? 1 : 2);
  // slot 2k is row k's before, 2k + 1 its now; a slot with no model draws nothing
  const files = useMemo(() => items.flatMap((it) => [it.before?.file ?? null, it.now.file]), [items]);
  const host = useRef<HTMLDivElement>(null);
  const stage = useRef<PsxStage | null>(null);
  const models = useRef<(Posed | null)[]>([]);
  const [state, setState] = useState<("loading" | "ready" | string)[]>(() => files.map(() => "loading"));
  const [playing, setPlaying] = useState(() => !still());
  const [speed, setSpeed] = useState<Speed>("normal");
  const [picked, setPicked] = useState<string | null>(null);
  const [height, setHeight] = useState(0);
  const [view, setView] = useState<InsideView>("skin");
  const viewNow = useRef(view);
  viewNow.current = view;
  const clock = useRef(0);
  const clips = useMemo(() => allClips(items), [items]);
  const now = useRef({ items, picked });
  now.current = { items, picked };

  const secondsOf = (row: number) => {
    const clip = clipOf(items[row]!, picked);
    return [0, 1].map((k) => models.current[row * 2 + k]?.seconds(clip) ?? null) as [number | null, number | null];
  };
  const loaded = state.every((s, i) => files[i] == null || s !== "loading");

  useEffect(() => {
    const el = host.current!;
    const st = new PsxStage(el, files.length);
    st.shareCamera();
    st.setLight(START_LIGHT);
    st.setPixel(pixel);
    // every tile in sight takes its pose from the one clock, right before it is drawn
    st.onPose = (slots) => {
      for (const row of new Set(slots.map((i) => i >> 1)))
        poseRow(models.current[row * 2] ?? null, models.current[row * 2 + 1] ?? null, clipOf(now.current.items[row]!, now.current.picked), clock.current);
    };
    stage.current = st;
    models.current = files.map(() => null);
    for (const t of el.querySelectorAll<HTMLElement>("[data-slot-at]")) st.setSlotElement(Number(t.dataset.slotAt), t);
    const size = () => {
      setHeight(el.clientHeight);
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
      load(file)
        // three.js's own words say nothing to a person
        .then((b) => parseGlb(b).catch(() => Promise.reject(new Error("This model could not be drawn"))))
        .then((g) => {
          if (gone) return;
          const it = items[i >> 1]!;
          const m = posable(g, (i % 2 ? it.now : it.before)?.front);
          m.prepared.inside?.show(viewNow.current);
          models.current[i] = m;
          st.setModels(i, [m.prepared]);
          return "ready";
        })
        .catch((e) => String((e as Error)?.message ?? e) || "It could not be read")
        .then((s) => !gone && setState((p) => p.map((x, k) => (k === i ? s! : x))));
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
    for (const m of models.current) m?.prepared.inside?.show(view);
    stage.current?.requestRender();
  }, [view]);
  // read with every render: a model that comes in is a change of `state`
  const opens = state.some((s, i) => s === "ready" && models.current[i]?.prepared.inside);

  // frame each row for the clip it plays, once all its models are in
  const rowsIn = items.map((_, r) => [0, 1].every((k) => files[r * 2 + k] == null || state[r * 2 + k] !== "loading")).join();
  useEffect(() => {
    items.forEach((it, r) => {
      const slots = [r * 2, r * 2 + 1].filter((i) => models.current[i]);
      if (!slots.length || !rowsIn.split(",").map((s) => s === "true")[r]) return;
      const { fit, floor } = standRow(slots.map((i) => ({ m: models.current[i]!, clip: clipOf(it, picked) })));
      stage.current?.setFit(slots, fit, floor);
    });
  }, [items, rowsIn, picked]);

  // the row's height reaches the page after React draws it
  const row = rowHeight(height, items.length);
  useEffect(() => stage.current?.requestRender(), [row, loaded]);

  // the clock runs only while something plays: a paused presentation draws nothing
  useEffect(() => {
    if (!playing || !loaded || !clips.length) return;
    return run(clock, speed, () => stage.current?.render());
  }, [playing, loaded, speed, clips.length]);

  const drag = useRef<{ x: number; y: number; pan: boolean; id: number } | null>(null);
  // half a turn is the height of the whole stage, not of one low tile: a small drag stays a small turn
  const send = (g: Gesture, el: HTMLElement) => stage.current?.gesture(g, (g.kind === "orbit" ? host.current! : el).clientHeight);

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

  const pair = items.some((it) => it.before);
  const said = clipSaid(items, picked);

  return (
    <main className="prs" data-ready={loaded || undefined} data-pair={pair || undefined}>
      <header className="prs-head">
        <Button className="prs-back" onClick={onBack}>
          <ArrowLeft size={14} strokeWidth={2} aria-hidden="true" />
          {back}
        </Button>
        <h1>{shown.title}</h1>
        <span className="prs-by">{shown.by}</span>
      </header>
      {pair && (
        <div className="prs-row prs-cols mono" aria-hidden="true">
          <span />
          <span>Before</span>
          <span>Now</span>
        </div>
      )}
      <div className="prs-stage" ref={host} role="group" aria-label="Models" tabIndex={0} onKeyDown={keys} style={{ "--prs-row": `${row}px`, "--prs-gap": `${ROW_GAP}px` } as React.CSSProperties}>
        <SoftScroll>
          <ul className="prs-rows">
            {items.map((it, r) => {
              const secs = loaded ? lengths(...secondsOf(r)) : null;
              const notes = [...clipNotes(it, picked, said), ...(secs ? [`Before ${secs[0]}`, `Now ${secs[1]}`] : [])];
              return (
                <li key={r} className="prs-row">
                  <div className="prs-name">
                    <h2>{it.name}</h2>
                    {notes.map((n) => (
                      <p key={n} className="mono">
                        {n}
                      </p>
                    ))}
                  </div>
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
                          drag.current = { x: e.clientX, y: e.clientY, pan: e.shiftKey || e.button === 2, id: e.pointerId };
                        }}
                        onPointerMove={(e) => {
                          const d = drag.current;
                          if (!d || d.id !== e.pointerId) return;
                          send({ kind: d.pan ? "pan" : "orbit", dx: e.clientX - d.x, dy: e.clientY - d.y }, e.currentTarget);
                          d.x = e.clientX;
                          d.y = e.clientY;
                        }}
                        onPointerUp={() => {
                          drag.current = null;
                        }}
                        onPointerCancel={() => {
                          drag.current = null;
                        }}
                        onContextMenu={(e) => e.preventDefault()}
                      >
                        <span className="prs-what mono">{m.what}</span>
                        {s !== "ready" && <span className="prs-say mono">{s}</span>}
                      </div>
                    );
                  })}
                </li>
              );
            })}
          </ul>
        </SoftScroll>
      </div>
      {(clips.length > 0 || opens) && (
        <div className="vcl prs-play" role="group" aria-label={!opens ? "Playback" : clips.length ? "Playback and view" : "View"}>
          {clips.length > 0 && (
            <>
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
            </>
          )}
          {opens && <InsideSwitch value={view} onChange={setView} />}
        </div>
      )}
    </main>
  );
}
