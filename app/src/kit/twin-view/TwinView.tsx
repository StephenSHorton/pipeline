// Twin view (docs/design-ui.md, "Asset screen: the light table"): two versions side by side under ONE camera, one
// key light and one model turn. A drag in either tile orbits both (Shift or right drag pans, the wheel zooms within
// the PSX viewport's limits). One renderer draws both tiles with scissor, only when something changes.
// "Before · Version N" and "Now · Version N" sit inside each tile's top edge, the same two words as the versions list's
// switch, with the tile's one action beside them if it has one ("Go back to Version N"). Under each tile: the drawn model's
// triangles and texture size, in bold where the two differ (D30), and the tile's own extra at the right (the checks).
// No bencho block draws a mesh (searched "two 3D views side by side synced camera compare": image-compare,
// resizable-panels, pillars; none renders 3D). The canvas is labelled as an image; its keyboard controls are the
// view controls docked under it. Listed in docs/kit.md under Hand-rolled parts.
import { type ReactNode, useEffect, useRef, useState } from "react";
import type { Front } from "../../api/contract";
import type { InsideView } from "../inside-view/inside";
import { freeModel, parseGlb, type Prepared, prepareModel } from "../psx-viewport/prepare";
import type { Gesture } from "./camera";
import { PsxStage, type Shade } from "./stage";
import "./twin-view.css";

export type TwinSide = {
  /** "Version 4"; the tile puts "Before ·" or "Now ·" in front. */
  label: string;
  /** The label stands alone: there is no version on this side ("No earlier version", "The drawing it is made from"). */
  bare?: boolean;
  glb: ArrayBuffer | null;
  /** The file with what is under its skin, once it is read (D77): drawn in place of `glb` for Half and Inside. */
  inside?: { glb: ArrayBuffer; front: Front | null } | null;
  /** What the tile says while it has no model ("Making: cut to budget", "No model yet"). */
  empty?: string;
  /** After the label, how its version stands: "failed", "stopped", "not started", "not painted yet". */
  state?: string | null;
  /** The state is a failure: red. */
  bad?: boolean;
  /** Marks the tile ("before" or "now") for assistive tech and the lab. */
  role: "before" | "now";
  /**
   * What the tile holds instead of a model while it has none (the generating state, the drawn sheet). It may hold
   * controls, so the tile is then not an image and takes no orbit drag.
   */
  content?: ReactNode;
  /** A control at the right of the tile's heading, beside the label (never over the view). */
  action?: ReactNode;
  /** At the right under the tile, in line with its triangle count (the checks). */
  foot?: ReactNode;
  /** Under the tile when what it holds is not a model ("Front · right · back · left"). */
  caption?: string | null;
  /** One row under the tile, below a model that is there (why its version did not finish). */
  under?: ReactNode;
};

type Props = {
  before: TwinSide;
  now: TwinSide;
  /** Key light round the model, degrees. */
  light: number;
  /** Both models' turn, degrees. */
  turn: number;
  shade: Shade;
  /** What of a model with inside parts is shown; one without keeps its skin. */
  view?: InsideView;
  /** How many screen pixels one rendered pixel covers (a look setting). */
  pixel?: number;
  /** Change it to frame both again. */
  frameKey?: number;
  onError?: (side: "before" | "now", message: string) => void;
  /** A side's `inside` file cannot be drawn, or has nothing under its skin: the skin stays. */
  onNoInside?: (side: "before" | "now") => void;
  /** Each frame's draw time in ms (the lab shows it). */
  onFrame?: (ms: number) => void;
};

type Info = { tris: number | null; px: number | null; loading: boolean };
const NO_INFO: Info = { tris: null, px: null, loading: false };
const FACTS = [
  ["tris", (n: number) => `${n.toLocaleString("en-US")} triangles`],
  ["px", (n: number) => `${n} px`],
] as const;

/** What the drawn model is made of, read from the model itself: a grey cut has no texture, so it says its triangles alone. */
export function Facts({ mine, other }: { mine: Info; other: Info }) {
  if (mine.loading) return <p className="twv-tris mono">loading</p>;
  const said = FACTS.filter(([k]) => mine[k] != null);
  return (
    <p className="twv-tris mono">
      {said.map(([k, words], i) => (
        <span key={k}>
          {i > 0 && " · "}
          {other[k] != null && other[k] !== mine[k] ? <b>{words(mine[k]!)}</b> : words(mine[k]!)}
        </span>
      ))}
    </p>
  );
}

export function TwinView({ before, now, light, turn, shade, view = "skin", pixel = 2, frameKey = 0, onError, onNoInside, onFrame }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const tiles = useRef<(HTMLDivElement | null)[]>([null, null]);
  const stage = useRef<PsxStage | null>(null);
  const models = useRef<(Prepared | null)[]>([null, null]);
  /** The same models with what is under their skin, read once asked for. */
  const opened = useRef<(Prepared | null)[]>([null, null]);
  /** Models that were replaced, per tile: freed once the tile draws another. */
  const old = useRef<Prepared[][]>([[], []]);
  const replace = (kept: typeof models, i: 0 | 1, p: Prepared | null) => {
    if (kept.current[i]) old.current[i]!.push(kept.current[i]!);
    kept.current[i] = p;
  };
  /** Tiles whose file had nothing to show under the skin. */
  const none = useRef([false, false]);
  const viewNow = useRef(view);
  viewNow.current = view;
  const [info, setInfo] = useState<Info[]>([NO_INFO, NO_INFO]);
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
      for (const i of [0, 1] as const) {
        replace(models, i, null);
        replace(opened, i, null);
      }
      old.current.flat().forEach(freeModel);
      old.current = [[], []];
      st.dispose();
      stage.current = null;
    };
  }, []);

  /** Draw a tile's model as the view asks: the two files hold the same skin in the same place, so nothing moves. */
  const put = (i: 0 | 1) => {
    const st = stage.current;
    if (!st) return;
    const open = viewNow.current !== "skin" && models.current[i] ? opened.current[i] : null;
    open?.inside!.show(viewNow.current);
    const p = open ?? models.current[i];
    st.setModels(i, p ? [p] : []);
    old.current[i]!.splice(0).forEach(freeModel);
    st.frameAll({ keep: framedOnce.current });
  };

  const load = (i: 0 | 1, glb: ArrayBuffer | null, side: "before" | "now") => {
    let gone = false;
    const st = stage.current;
    if (!st) return () => undefined;
    sides.current[i] = !!glb;
    if (!glb) {
      replace(models, i, null);
      put(i);
      setInfo((p) => p.map((x, k) => (k === i ? NO_INFO : x)));
      return () => undefined;
    }
    setInfo((p) => p.map((x, k) => (k === i ? { ...x, loading: true } : x)));
    parseGlb(glb).then(
      (g) => {
        if (gone || !stage.current) return;
        const p = prepareModel(g);
        replace(models, i, p);
        put(i);
        if (sides.current.every((want, k) => !want || models.current[k])) framedOnce.current = true;
        setInfo((q) => q.map((x, k) => (k === i ? { tris: p.triangles, px: p.textureSize, loading: false } : x)));
      },
      (e) => {
        if (gone) return;
        setInfo((q) => q.map((x, k) => (k === i ? NO_INFO : x)));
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
  const open = (i: 0 | 1, from: TwinSide["inside"], side: "before" | "now") => {
    let gone = false;
    none.current[i] = false;
    const nothing = () => {
      none.current[i] = true;
      onNoInside?.(side);
    };
    replace(opened, i, null);
    if (!from) {
      // the skin again, when the parts of the version that stood here were on view
      if (viewNow.current !== "skin") put(i);
      return () => undefined;
    }
    parseGlb(from.glb).then(
      (g) => {
        if (gone) return;
        const p = prepareModel(g, { front: from.front ?? undefined });
        if (!p.inside) return nothing();
        replace(opened, i, p);
        put(i);
      },
      () => !gone && nothing(),
    );
    return () => {
      gone = true;
    };
  };
  // biome-ignore lint: as above
  useEffect(() => open(0, before.inside, before.role), [before.inside?.glb]);
  // biome-ignore lint: as above
  useEffect(() => open(1, now.inside, now.role), [now.inside?.glb]);
  const viewWas = useRef(view);
  useEffect(() => {
    if (viewWas.current === view) return;
    const asked = viewWas.current === "skin";
    viewWas.current = view;
    for (const i of [0, 1] as const) {
      if (opened.current[i]) put(i);
      else if (asked && none.current[i]) onNoInside?.([before, now][i]!.role);
    }
  }, [view]);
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
            <span className="twv-title mono">
              {!s.bare && <span className="twv-side">{s.role === "now" ? "Now" : "Before"} · </span>}
              <span className="twv-label">{s.label}</span>
              {s.state && (
                <span className="twv-state" data-bad={s.bad || undefined}>
                  {" · "}
                  {s.state}
                </span>
              )}
            </span>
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
            aria-label={`${s.label}, ${s.role === "now" ? "now" : "before"}: ${s.glb ? "PSX preview" : (s.empty ?? "No model yet")}`}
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
              </div>
            )}
          </div>
          )}
          <div className="twv-foot">
            <div className="twv-facts">
              {s.caption && !s.glb ? <p className="twv-tris mono">{s.caption}</p> : <Facts mine={info[i]!} other={before.bare || now.bare ? NO_INFO : info[1 - i]!} />}
              {s.foot}
            </div>
            {s.under}
          </div>
        </figure>
      ))}
    </div>
  );
}
