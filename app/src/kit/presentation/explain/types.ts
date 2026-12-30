// The line between the presentation's screen and its 3D (docs/decisions.md D79). The screen (Presentation.tsx and
// what is round it) knows only these; `Explain` (Explain.ts) does everything three.js. Free of three.js.
// A slot is a tile: row r's before is slot 2r, its now 2r + 1.
import type { Front, HeatKind, MarkSide, MarkView, Place, Side, Spot, Who } from "../../../api/contract";
import type { InsideView } from "../../inside-view/inside";
import type { Gesture } from "../../twin-view/camera";

export const slotOf = (row: number, side: Side): number => row * 2 + (side === "now" ? 1 : 0);
export const rowSide = (slot: number): { row: number; side: Side } => ({ row: slot >> 1, side: slot % 2 ? "now" : "before" });

/** What is drawn over the models, on every tile at once. */
export type Layers = {
  /** The skin goes grey while there is one. */
  heat: HeatKind | null;
  /** With heat: every triangle's worst over the clip, the same at every moment. */
  worst: boolean;
  /** With heat: where the now is better or worse than the before, on both. */
  compare: boolean;
  marks: boolean;
  ghost: boolean;
  bones: boolean;
  trails: boolean;
  wire: boolean;
};
export const NO_LAYERS: Layers = { heat: null, worst: false, compare: false, marks: true, ghost: false, bones: false, trails: false, wire: false };

/** A mark as it is drawn. `key`: the mark's id. */
export type Paint = { key: string; n: number; who: Who; side: MarkSide; spots: Spot[] };

/** Where a mark's number stands now: pixels from the top left of the host. `hidden`: behind the model. */
export type Tag = { slot: number; key: string; n: number; x: number; y: number; hidden: boolean };

/** What the brush has painted and nobody sent yet: one row's. */
export type Painted = { row: number; side: MarkSide; spots: Spot[] };

/** What there is to turn on, so a control with nothing to show is not there. Changes as models come in. */
export type Has = { inside: boolean; bones: boolean; trails: boolean; ghost: boolean };

export type ExplainOptions = {
  rows: number;
  pixel: number;
  /** The one clock, seconds (play.ts): read for every frame. */
  clock: () => number;
  /** No flights: the camera is there at once. */
  still: boolean;
};

export interface ExplainView {
  // ---- tiles and models ----
  /** The tile a slot is drawn in; null: none. A tile that is not laid out (display: none) is not drawn. */
  setTile(slot: number, el: HTMLElement | null): void;
  /** Rejects in words a person can read. */
  load(slot: number, glb: ArrayBuffer, front?: Front): Promise<void>;
  /** The clip's length on that model; null: it has none, or is not here. */
  seconds(slot: number, clip: string | null): number | null;
  /** The clip a row plays from the next frame on. */
  setClip(row: number, clip: string | null): void;
  /** Stand and frame a row for its clip, once its models are in; again when the clip changes. */
  frame(row: number): void;
  readonly has: Has;
  setInside(view: InsideView): void;

  // ---- drawing ----
  /** Now. */
  render(): void;
  /** Before the next frame of the page. */
  requestRender(): void;
  /** The host's size changed. */
  resize(): void;
  setPixel(px: number): void;
  setLayers(layers: Layers): void;
  /** A slot's heat file for the clip its row plays; null: none yet. All its kinds are in it. */
  setHeat(slot: number, file: ArrayBuffer | null): void;
  /** A row's marks on view: those with spots, for the clip on. */
  setMarks(row: number, marks: Paint[]): void;
  /** The mark that is open: its paint stands out; null: none. */
  setOpen(key: string | null): void;
  /** The before in the now's tile, at the same camera and moment. */
  setFlip(on: boolean): void;
  /** Called after a frame, when a tag moved: move the labels by hand, not through React. */
  onTags: ((tags: Tag[]) => void) | null;

  // ---- camera ----
  gesture(g: Gesture, tileHeight: number): void;
  /** Where the camera is and what it looks at, for a new mark. */
  view(): MarkView;
  /**
   * Fly until the row's spots, posed at the clock's moment on `side` (both: the now), are in the middle of its tiles, seen from `view`
   * (null: from outside the surface there). A view with a `target` is one the person had: exactly that again. Resolves when it is there or a gesture ended it. Set the clip and the clock first.
   */
  flyTo(row: number, spots: Spot[], side: MarkSide, view: MarkView | null): Promise<void>;
  /** The whole model again. */
  home(): void;
  /** How wide a row's models are for their height, turned any way; null: none is here. */
  shape(row: number): number | null;

  // ---- pointer: page pixels (clientX, clientY) ----
  /** The mark whose paint or tag is there; null: none. */
  markAt(slot: number, x: number, y: number): string | null;
  /** The skin there: a place in rest space. */
  placeAt(slot: number, x: number, y: number): Place | null;

  // ---- the brush ----
  readonly brush: BrushView;

  dispose(): void;
}

export interface BrushView {
  /** Share of the model's size, 0.02 to 0.25. */
  size: number;
  /** The ring under the pointer; null takes it away. */
  hover(slot: number, x: number, y: number): void;
  leave(): void;
  /** False: nothing is there to paint, or the paint not sent yet is on another row. */
  start(slot: number, x: number, y: number): boolean;
  move(slot: number, x: number, y: number): void;
  end(): void;
  /** The last stroke goes. */
  undo(): void;
  /** What is painted now, to clear just that once it is sent. */
  held(): readonly object[];
  /** Sent (those strokes), or thrown away (all). */
  clear(only?: readonly object[]): void;
  /** All that is not sent, at most LIMITS.spots spots; null: nothing. Painted on both sides of a row, its side is `both`. */
  painted(): Painted | null;
  /** After a stroke, an undo or a clear. */
  onChange: (() => void) | null;
}
