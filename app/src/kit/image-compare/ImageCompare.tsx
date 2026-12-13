// Judge: reference against render. Look and structure: bencho `image-compare` (MIT, see NOTICE), restyled
// to Dither and changed to the reference screen (straight ink line, square grip, Home/End, 5 % keys,
// 90 ms flick rule). Behaviour: UI SDK Slider (pointer press/drag with capture, keys, ARIA). The flick
// glide is the block's own and sits on top: it only watches the pointer's speed and sets the value after.
import { Slider, SliderControl, SliderThumb, SliderTrack } from "@ui-sdk/react/slider";
import { type CSSProperties, useRef, useState } from "react";
import { flickTarget, keyValue, tagsShown } from "./compare";
import "./image-compare.css";

const FINE = 0.1;

type Props = {
  reference: string;
  render: string;
  /** Alt text of the render when Compare is off. */
  alt?: string;
  /** With Compare off the tile is a plain image. */
  comparing?: boolean;
  defaultValue?: number;
  value?: number;
  onValueChange?: (v: number) => void;
  referenceTag?: string;
  renderTag?: string;
  size?: number;
  disabled?: boolean;
  /** Lab only: "hover", "focus", "held". */
  force?: string;
  /** Show the render with nearest filtering (pixel art). */
  pixelated?: boolean;
};

export function ImageCompare({
  reference,
  render,
  alt = "PSX render",
  comparing = true,
  defaultValue = 50,
  value,
  onValueChange,
  referenceTag = "Reference · front",
  renderTag = "PSX render · Noon sun",
  size = 360,
  disabled,
  force,
  pixelated = true,
}: Props) {
  const [inner, setInner] = useState(defaultValue);
  const p = value ?? inner;
  const last = useRef({ x: 0, t: 0, speed: 0 });
  const at = (e: { clientX: number; currentTarget: Element }) => {
    const r = e.currentTarget.getBoundingClientRect();
    return (e.clientX - r.left) / r.width;
  };
  const set = (n: number) => {
    setInner(n);
    onValueChange?.(n);
  };

  if (!comparing) {
    return (
      <div className="cmp cmp-off" style={{ width: size, height: size }} data-force={force}>
        <img className="cmp-img" src={render} alt={alt} data-pixelated={pixelated || undefined} draggable={false} />
      </div>
    );
  }

  const tags = tagsShown(p);

  return (
    <Slider
      className="cmp"
      min={0}
      max={100}
      step={FINE}
      largeStep={5}
      value={p}
      disabled={disabled}
      format={(n: number) => `${Math.round(n)} % reference`}
      data-force={force}
      style={{ width: size, height: size, "--p": `${p}%` } as CSSProperties}
      onValueChange={(n, details) => {
        const next = Array.isArray(n) ? n[0]! : n;
        if (details.reason === "step-key") {
          set(keyValue(p, next, FINE));
          return;
        }
        set(next);
      }}
    >
      <SliderControl
        className="cmp-control"
        // The pointer's own speed, in widths per ms, from the moves the slider is already handling.
        onPointerDown={(e) => {
          last.current = { x: at(e), t: performance.now(), speed: 0 };
        }}
        onPointerMove={(e) => {
          const l = last.current;
          if (!l.t || e.buttons === 0) return;
          const now = performance.now();
          const x = at(e);
          l.speed = (x - l.x) / Math.max(1, now - l.t);
          l.x = x;
          l.t = now;
        }}
        onPointerUp={() => {
          const l = last.current;
          const to = l.t ? flickTarget(l.speed, performance.now() - l.t) : null;
          last.current = { x: 0, t: 0, speed: 0 };
          // after the slider's own release has run, so the glide is not cut short
          if (to !== null) requestAnimationFrame(() => set(to));
        }}
      >
        <SliderTrack className="cmp-track">
          <img className="cmp-img" src={render} alt="" data-pixelated={pixelated || undefined} draggable={false} />
          <div className="cmp-ref">
            <img className="cmp-img" src={reference} alt="" draggable={false} />
          </div>
          <span className="cmp-tag mono" data-off={!tags.left || undefined} aria-hidden="true">
            {referenceTag}
          </span>
          <span className="cmp-tag cmp-tag-r mono" data-off={!tags.right || undefined} aria-hidden="true">
            {renderTag}
          </span>
          <span className="cmp-line" aria-hidden="true">
            <span className="cmp-grip">
              <svg width="16" height="10" viewBox="0 0 16 10" aria-hidden="true">
                <path d="M5 1 1 5l4 4M11 1l4 4-4 4" fill="none" stroke="currentColor" strokeWidth="2" />
              </svg>
            </span>
          </span>
          <SliderThumb className="cmp-thumb" aria-label="Reference against render" />
        </SliderTrack>
      </SliderControl>
    </Slider>
  );
}
