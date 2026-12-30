// The moment of the clip (docs/decisions.md D79): drag to move through it. With a heat map on, its two curves stand on it, before
// and now, with the highest point of each; a small sign stands where a mark is.
// Look: bencho `scrubber` (Chapter scrubber: a card over the pointer names the moment, press or hold and drag) and `simple-player`,
// both Bencho Pro: read as a reference, written here in the Dither look, no code copied. Behaviour: UI SDK Slider (arrows
// a step, Page keys a tenth, Home, End) and Button.
import { Button as SdkButton } from "@ui-sdk/react/button";
import { Slider, SliderControl, SliderThumb, SliderTrack } from "@ui-sdk/react/slider";
import { type RefObject, useEffect, useMemo, useRef, useState } from "react";
import type { HeatKind, Mark } from "../../api/contract";
import { moment } from "./play";
import { beside, type Curve, curveAt, curvePath, curveTop, valueWords } from "./talk";
import "./timeline.css";

type Props = {
  /** Which row it is about; null: there is no other. */
  name: string | null;
  /** Every name it may have: its room is the widest one's. */
  names?: string[];
  seconds: [number | null, number | null];
  steps: number;
  curves: Curve[];
  kind: HeatKind | null;
  /** Every row's marks with a moment. */
  marks: Mark[];
  /** A mark in words, for its sign. */
  about?: (m: Mark) => string;
  open: string | null;
  clock: RefObject<number>;
  /** It puts here what moves its hand: called after the clock moved. */
  moved: RefObject<(() => void) | null>;
  onScrub: (share: number) => void;
  onMark: (m: Mark) => void;
  /** Lab only: the card at this share. */
  point?: number;
};

export function Timeline({ name, names = [], seconds: [b, n], steps, curves, kind, marks, about = (m) => `Mark ${m.n}`, open, clock, moved, onScrub, onMark, point }: Props) {
  const seconds = n || b || 0;
  const box = useRef<HTMLDivElement>(null);
  const share = () => moment(clock.current, b, n);
  const [step, setStep] = useState(() => Math.round(share() * steps));
  const [over, setOver] = useState<number | null>(point ?? null);
  // the hand moves by hand, every frame; what a screen reader is told follows a few times a second
  const told = useRef(0);
  const place = () => {
    const at = share();
    box.current?.style.setProperty("--at", String(at));
    const t = performance.now();
    if (t - told.current > 250) {
      told.current = t;
      setStep(Math.round(at * steps));
    }
  };
  const now = useRef(place);
  now.current = place;
  useEffect(() => {
    const f = () => now.current();
    moved.current = f;
    return () => {
      if (moved.current === f) moved.current = null;
    };
  }, [moved]);
  useEffect(() => {
    told.current = 0;
    now.current();
  }, [b, n, steps]);

  const top = curveTop(curves, kind);
  const paths = useMemo(() => curves.map((c) => ({ side: c.side, d: curvePath(c.values, top) })), [curves, top]);
  // every curve is a percentage, whatever its kind's own unit
  const value = (c: Curve, at: number) => valueWords("moved", curveAt(c, at));
  const aside = beside(marks);
  const go = (at: number) => {
    onScrub(at);
    setStep(Math.round(at * steps));
  };

  return (
    <div className="prl" ref={box} data-curves={curves.length > 0 || undefined}>
      {name && (
        <span className="prl-name mono">
          {name}
          {names.map((x, i) => (
            <i key={i} aria-hidden="true">
              {x}
            </i>
          ))}
        </span>
      )}
      <div
        className="prl-box"
        onPointerMove={(e) => {
          const r = e.currentTarget.getBoundingClientRect();
          setOver(Math.min(1 - 1e-5, Math.max(0, (e.clientX - r.left) / r.width)));
        }}
        onPointerLeave={() => setOver(point ?? null)}
      >
        <Slider className="prl-slider" min={0} max={steps} step={1} largeStep={Math.max(1, Math.round(steps / 10))} value={Math.min(step, steps)} format={(k: number) => `${((k / steps) * seconds).toFixed(2)} seconds`} onValueChange={(k) => go((Array.isArray(k) ? k[0]! : k) / steps)}>
          <SliderControl className="prl-control">
            <SliderTrack className="prl-track">
              {paths.length > 0 && (
                <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
                  {paths.map((p) => (
                    <path key={p.side} d={p.d} data-side={p.side} vectorEffect="non-scaling-stroke" />
                  ))}
                </svg>
              )}
              <i className="prl-rail" aria-hidden="true" />
              <i className="prl-hand" aria-hidden="true" />
              <SliderThumb className="prl-thumb" aria-label={name ? `Moment, ${name}` : "Moment"} />
            </SliderTrack>
          </SliderControl>
        </Slider>
        {curves.map((c) =>
          c.peak > 0 ? (
            <SdkButton key={c.side} className="prl-peak" data-side={c.side} tabIndex={-1} aria-label={`${c.side === "before" ? "Before" : "Now"}: its highest, ${value(c, c.peakAt)}`} style={{ left: `${c.peakAt * 100}%`, bottom: `calc(var(--low) + (var(--tall) * ${Math.min(1, c.peak / top)}))` }} onClick={() => go(c.peakAt)} />
          ) : null,
        )}
        {marks.map((m, i) => (
          <SdkButton key={m.id} className="prl-mark" data-who={m.who} data-open={m.id === open || undefined} data-done={m.done || undefined} tabIndex={-1} aria-label={about(m)} title={about(m)} style={{ left: `calc(${m.at! * 100}% + ${aside[i]! * 11}px)` }} onClick={() => onMark(m)} />
        ))}
        {over != null && (
          <span className="prl-card mono" aria-hidden="true" style={{ left: `clamp(var(--half), ${over * 100}%, calc(100% - var(--half)))` }}>
            {(over * seconds).toFixed(2)} s
            {curves.map((c) => (
              <span key={c.side} data-side={c.side}>
                {kind === "moved" ? value(c, over) : `${c.side === "before" ? "Before" : "Now"} ${value(c, over)}`}
              </span>
            ))}
            {curves.length > 0 && kind !== "moved" && <span>of the skin</span>}
          </span>
        )}
      </div>
    </div>
  );
}
