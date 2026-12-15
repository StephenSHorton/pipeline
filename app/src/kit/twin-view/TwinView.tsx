// Twin view (docs/design-ui.md, "Asset screen: the light table"): two versions side by side under ONE camera, one
// key light and one model turn. A drag in either tile orbits both (Shift or right drag pans, the wheel zooms within
// the PSX viewport's limits). One renderer draws both tiles with scissor, only when something changes.
// "Version N" sits inside each tile's top edge, with the tile's one action beside it if it has one ("Go back to
// Version N"); the triangle count sits under each tile.
// No bencho block draws a mesh (searched "two 3D views side by side synced camera compare": image-compare,
// resizable-panels, pillars; none renders 3D). The canvas is labelled as an image; its keyboard controls are the
// view controls docked under it. Listed in docs/kit.md under Hand-rolled parts.
import { type ReactNode, useEffect, useRef, useState } from "react";
import { parseGlb, type Prepared, prepareModel } from "../psx-viewport/prepare";
import { triLabel } from "../psx-viewport/view";
import type { Gesture } from "./camera";
import { PsxStage, type Shade } from "./stage";
import "./twin-view.css";

export type TwinSide = {
  /** "Version 4". */
  label: string;
  glb: ArrayBuffer | null;
  /** What the tile says while it has no model ("Making: cut to budget", "No model yet"). */
  empty?: string;
  /** Why this version failed, stopped or waits, in words: under `empty`, or under the triangle count of its model. */
  reason?: string | null;
  failed?: boolean;
  /** Marks the tile ("before" or "now") for assistive tech and the lab. */
  role: "before" | "now";
  /**
   * What the tile holds instead of a model while it has none (the generating state, the drawn sheet). It may hold
   * controls, so the tile is then not an image and takes no orbit drag.
   */
  content?: ReactNode;
  /** A control at the right of the tile's heading, beside the label (never over the view). */
  action?: ReactNode;
};

type Props = {
  before: TwinSide;
  now: TwinSide;
  /** Key light round the model, degrees. */
  light: number;
  /** Both models' turn, degrees. */
  turn: number;
  shade: Shade;
  /** How many screen pixels one rendered pixel covers (a look setting). */
  pixel?: number;
  /** Change it to frame both again. */
  frameKey?: number;
  onError?: (side: "before" | "now", message: string) => void;
  /** Each frame's draw time in ms (the lab shows it). */
  onFrame?: (ms: number) => void;
};

type Info = { tris: number | null; loading: boolean };

const Reason = ({ side }: { side: TwinSide }) => (
  <p className="twv-reason" data-failed={side.failed || undefined}>
    {side.reason}
  </p>
);

export function TwinView({ before, now, light, turn, shade, pixel = 2, frameKey = 0, onError, onFrame }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const tiles = useRef<(HTMLDivElement | null)[]>([null, null]);
  const stage = useRef<PsxStage | null>(null);
  const models = useRef<(Prepared | null)[]>([null, null]);
  const [info, setInfo] = useState<Info[]>([
    { tris: null, loading: false },
    { tris: null, loading: false },
  ]);
  const drag = useRef<{ x: number; y: number; pan: boolean; id: number } | null>(null);
  // frame once both models are in; after that a new model (another "before", a make step's output) keeps the view
  const framedOnce = useRef(false);
  const sides = useRef<[boolean, boolean]>([false, false]);
  const frameCb = useRef(onFrame);
  frameCb.current = onFrame;

  useEffect(() => {
    const st = new PsxStage(host.current!, 2);
    stage.current = st;
    st.onFrame = (ms) => frameCb.current?.(ms);
    st.setSlotElement(0, tiles.current[0]);
    st.setSlotElement(1, tiles.current[1]);
    const ro = new ResizeObserver(() => st.resize());
    ro.observe(host.current!);
    // a reason under one tile makes both views shorter without changing the host's size
    for (const f of host.current!.querySelectorAll(".twv-foot")) ro.observe(f);
    return () => {
      ro.disconnect();
      st.dispose();
      stage.current = null;
    };
  }, []);

  const load = (i: 0 | 1, glb: ArrayBuffer | null, side: "before" | "now") => {
    let gone = false;
    const st = stage.current;
    if (!st) return () => undefined;
    sides.current[i] = !!glb;
    if (!glb) {
      models.current[i] = null;
      st.setModels(i, []);
      st.frameAll({ keep: framedOnce.current });
      setInfo((p) => p.map((x, k) => (k === i ? { tris: null, loading: false } : x)));
      return () => undefined;
    }
    setInfo((p) => p.map((x, k) => (k === i ? { tris: x.tris, loading: true } : x)));
    parseGlb(glb).then(
      (g) => {
        if (gone || !stage.current) return;
        const p = prepareModel(g);
        models.current[i] = p;
        stage.current.setModels(i, [p]);
        stage.current.frameAll({ keep: framedOnce.current });
        if (sides.current.every((want, k) => !want || models.current[k])) framedOnce.current = true;
        setInfo((q) => q.map((x, k) => (k === i ? { tris: p.triangles, loading: false } : x)));
      },
      (e) => {
        if (gone) return;
        setInfo((q) => q.map((x, k) => (k === i ? { tris: null, loading: false } : x)));
        onError?.(side, String((e as Error)?.message ?? e));
      },
    );
    return () => {
      gone = true;
    };
  };
  // biome-ignore lint: load is stable enough; reload only when the file changes
  useEffect(() => load(0, before.glb, before.role), [before.glb]);
  // biome-ignore lint: as above
  useEffect(() => load(1, now.glb, now.role), [now.glb]);
  useEffect(() => stage.current?.setShade(shade), [shade.look, shade.wire, shade.normals]);
  useEffect(() => stage.current?.setLight(light), [light]);
  useEffect(() => stage.current?.setTurn(turn), [turn]);
  useEffect(() => stage.current?.setPixel(pixel), [pixel]);
  useEffect(() => {
    if (frameKey) stage.current?.frameAll();
  }, [frameKey]);

  const send = (g: Gesture, el: HTMLElement) => stage.current?.gesture(g, el.clientHeight);

  const ready = [before, now].every((s, i) => !s.glb || (!info[i]!.loading && info[i]!.tris != null));

  return (
    <div className="twv" ref={host} data-ready={ready || undefined}>
      {[before, now].map((s, i) => (
        <figure key={s.role} className="twv-tile" data-side={s.role}>
          <figcaption className="twv-head">
            <span className="twv-label mono">{s.label}</span>
            {s.action}
          </figcaption>
          {!s.glb && s.content ? (
            <div
              ref={(el) => {
                tiles.current[i] = el;
                stage.current?.setSlotElement(i, el);
              }}
              className="twv-view twv-content"
            >
              {s.content}
            </div>
          ) : (
          <div
            ref={(el) => {
              tiles.current[i] = el;
              stage.current?.setSlotElement(i, el);
            }}
            className="twv-view"
            role="img"
            aria-label={`${s.label}, ${s.role === "now" ? "now" : "before"}: ${s.glb ? "PSX preview" : [s.empty ?? "No model yet", s.reason].filter(Boolean).join(". ")}`}
            onPointerDown={(e) => {
              (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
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
            onWheel={(e) => send({ kind: "zoom", deltaY: e.deltaY }, e.currentTarget)}
          >
            {!s.glb && (
              <div className="twv-empty">
                <span className="mono">{s.empty ?? "No model yet"}</span>
                {s.reason && <Reason side={s} />}
              </div>
            )}
          </div>
          )}
          <div className="twv-foot">
            <p className="twv-tris mono">{info[i]!.loading ? "loading" : triLabel(info[i]!.tris).toLowerCase()}</p>
            {s.glb && s.reason && <Reason side={s} />}
          </div>
        </figure>
      ))}
    </div>
  );
}
