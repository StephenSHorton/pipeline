// Everything three.js of a presentation (docs/decisions.md D58, D79), behind `ExplainView` (types.ts): one PsxStage, two
// tiles a row, every tile posed from the one clock right before it is drawn.
import type { Front, MarkView, Place } from "../../../api/contract";
import type { InsideView } from "../../inside-view/inside";
import { parseGlb } from "../../psx-viewport/prepare";
import { type Gesture, START_LIGHT } from "../../twin-view/camera";
import { PsxStage } from "../../twin-view/stage";
import { type Posed, posable, poseRow, standRow } from "../pose";
import type { BrushView, ExplainOptions, ExplainView, Has, Tag } from "./types";

export class Explain implements ExplainView {
  private stage: PsxStage;
  private models: (Posed | null)[];
  private clips: (string | null)[];
  private inside: InsideView = "skin";
  private gone = false;
  onTags: ((tags: Tag[]) => void) | null = null;
  readonly brush: BrushView = new NoBrush();

  constructor(host: HTMLElement, opts: ExplainOptions) {
    this.models = Array.from({ length: opts.rows * 2 }, () => null);
    this.clips = Array.from({ length: opts.rows }, () => null);
    this.stage = new PsxStage(host, opts.rows * 2);
    this.stage.shareCamera();
    this.stage.setLight(START_LIGHT);
    this.stage.setPixel(opts.pixel);
    this.stage.onPose = (slots) => {
      for (const row of new Set(slots.map((i) => i >> 1))) poseRow(this.models[row * 2]!, this.models[row * 2 + 1]!, this.clips[row]!, opts.clock());
    };
  }

  setTile(slot: number, el: HTMLElement | null) {
    this.stage.setSlotElement(slot, el);
  }

  async load(slot: number, glb: ArrayBuffer, front?: Front) {
    // three.js's own words say nothing to a person
    const g = await parseGlb(glb).catch(() => Promise.reject(new Error("This model could not be drawn")));
    if (this.gone) return;
    const m = posable(g, front);
    m.prepared.inside?.show(this.inside);
    this.models[slot] = m;
    this.stage.setModels(slot, [m.prepared]);
  }

  seconds(slot: number, clip: string | null) {
    return this.models[slot]?.seconds(clip) ?? null;
  }

  setClip(row: number, clip: string | null) {
    this.clips[row] = clip;
    this.stage.requestRender();
  }

  frame(row: number) {
    const slots = [row * 2, row * 2 + 1].filter((i) => this.models[i]);
    if (!slots.length) return;
    const { fit, floor } = standRow(slots.map((i) => ({ m: this.models[i]!, clip: this.clips[row]! })));
    this.stage.setFit(slots, fit, floor);
  }

  get has(): Has {
    return { inside: this.models.some((m) => m?.prepared.inside), bones: false, trails: false, ghost: false };
  }

  setInside(view: InsideView) {
    this.inside = view;
    for (const m of this.models) m?.prepared.inside?.show(view);
    this.stage.requestRender();
  }

  render() {
    this.stage.render();
  }
  requestRender() {
    this.stage.requestRender();
  }
  resize() {
    this.stage.resize();
  }
  setPixel(px: number) {
    this.stage.setPixel(px);
  }

  gesture(g: Gesture, tileHeight: number) {
    this.stage.gesture(g, tileHeight);
  }

  view(): MarkView {
    const { az, el, dist } = this.stage.camState;
    return { az, el, zoom: 1 / dist };
  }

  dispose() {
    this.gone = true;
    this.stage.dispose();
  }

  // ---- to build (D79) ----
  setLayers() {}
  setHeat() {}
  setMarks() {}
  setOpen() {}
  setFlip() {}
  async flyTo() {}
  home() {}
  markAt(): string | null {
    return null;
  }
  placeAt(): Place | null {
    return null;
  }
}

/** To build: a brush that paints nothing. */
class NoBrush implements BrushView {
  size = 0.06;
  onChange: (() => void) | null = null;
  hover() {}
  leave() {}
  start() {
    return false;
  }
  move() {}
  end() {}
  undo() {}
  clear() {}
  painted() {
    return null;
  }
}
