// Everything three.js of a presentation (docs/decisions.md D58, D79), behind `ExplainView` (types.ts): one PsxStage, two
// tiles a row, every tile posed from the one clock right before it is drawn. Heat and paint are part of the skin's own
// material (patch.ts), the before's outline is worked out on the picture (ghost.ts), bones and trails are lines (skeleton.ts).
import * as THREE from "three";
import type { Front, MarkSide, MarkView, Place, Spot } from "../../../api/contract";
import type { InsideView } from "../../inside-view/inside";
import { freeModel, parseGlb } from "../../psx-viewport/prepare";
import { type CameraState, type Gesture, type Rect, SHARED_START, START_LIGHT, type Vec3 } from "../../twin-view/camera";
import { PsxStage } from "../../twin-view/stage";
import { type Posed, posable, poseRow, standRow } from "../pose";
import { Brush } from "./brush";
import { around, facing, FLIGHT_MS, lookingAt, onTheWay, seenFrom, zoomFor } from "./flight";
import { Ghost } from "./ghost";
import { between, Heat, scaleOf, table } from "./heat";
import { Joined, listsOf, type Reach, reachOf } from "./paint";
import { paintUniforms, takePaint } from "./patch";
import { paints } from "./rules";
import { Bones, type Joint, jointsOf, Trails } from "./skeleton";
import { readySkin, REST, type Skin } from "./skin";
import { type On, Surface } from "./surface";
import { type BrushView, type ExplainOptions, type ExplainView, type Has, type Layers, NO_LAYERS, type Paint, type Painted, rowSide, type Tag } from "./types";

/** A mark on one slot: what its spots reach, and where its number stands on each thing the skin may be shown as. */
type Put = { paint: Paint; reach: Reach; stands: Map<InsideView, Stand> };
/** `far`: the skin that is shown has nothing there. */
type Stand = { surface: Surface; on: On; far: boolean };

type Slot = {
  posed: Posed;
  skin: Skin;
  joined: Joined;
  joints: Joint[];
  uniforms: ReturnType<typeof paintUniforms>;
  paintOn: (on: boolean) => void;
  heat: Heat;
  marks: Put[];
  tables: THREE.DataTexture[];
  /** The skin as it is, and as each view shows it. */
  whole: Surface[];
  shown: Map<InsideView, Surface[]>;
  bones: Bones | null;
  trails: { clip: string; made: Trails } | null;
  /** Which pose it has: a new number with every new one. */
  stamp: number;
  hidden: Map<string, { stamp: number; seen: string; hidden: boolean }>;
};

/** The key of what the brush has painted and nobody sent. */
const WET = "wet";
/** About how many triangles are looked at in one frame to say which numbers are behind the models: with more, each number waits its turn. */
const LOOKS = 40_000;
/** Triangles looked at in all to find a view of a mark nobody gave one for. */
const TRIES = 1_500_000;
/** How near a number a press must be, pixels. */
const TAG = 12;
let stamps = 0;

export class Explain implements ExplainView {
  private stage: PsxStage;
  private slots: (Slot | null)[];
  private tiles: (HTMLElement | null)[];
  private clips: (string | null)[];
  private at: number[];
  private fits: Vec3[][];
  private marks: Paint[][];
  /** Files that came before their models. */
  private files: (ArrayBuffer | null)[];
  private inside: InsideView = "skin";
  private layers: Layers = NO_LAYERS;
  private open: string | null = null;
  private wet: Painted | null = null;
  private flip = false;
  private gone = false;
  private ghost: Ghost | null = null;
  private tags: Tag[] = [];
  private told: Tag[] = [];
  /** Frames drawn, triangles there were to look at in this one, and in how many frames each number has its turn. */
  private frames = 0;
  private looks = 0;
  private turns = 1;
  private flying: { stop: () => void } | null = null;
  onTags: ((tags: Tag[]) => void) | null = null;
  readonly brush: BrushView;

  constructor(
    private host: HTMLElement,
    private opts: ExplainOptions,
  ) {
    const each = <T>(n: number, make: () => T) => Array.from({ length: n }, make);
    this.slots = each(opts.rows * 2, () => null);
    this.tiles = each(opts.rows * 2, () => null);
    this.files = each(opts.rows * 2, () => null);
    this.clips = each(opts.rows, () => null);
    this.at = each(opts.rows, () => 0);
    this.fits = each(opts.rows, () => []);
    this.marks = each(opts.rows, () => []);
    this.stage = new PsxStage(host, opts.rows * 2);
    this.stage.shareCamera();
    this.stage.setLight(START_LIGHT);
    this.stage.setPixel(opts.pixel);
    this.stage.onPose = (slots) => {
      for (const row of new Set(slots.map((i) => i >> 1))) this.pose(row);
      this.tags = [];
      this.frames++;
      this.turns = Math.max(1, Math.ceil(this.looks / LOOKS));
      this.looks = 0;
    };
    this.stage.shows = (i) => (this.flip && i % 2 && this.slots[i - 1] ? i - 1 : i);
    this.stage.onTile = (slot, shown, r, camera) => {
      if (this.layers.ghost && slot % 2 && shown === slot) this.drawGhost(slot, r, camera as THREE.PerspectiveCamera);
      if (this.onTags && this.layers.marks) this.standTags(slot, shown, r, camera);
    };
    this.stage.onFrame = () => this.tell();
    this.brush = new Brush({
      placeAt: (slot, x, y) => this.placeAt(slot, x, y),
      size: (row) => this.size(row),
      wet: (p) => this.setWet(p),
      ring: (o) => {
        this.slots.forEach((s, i) => s?.uniforms.xpRing.value.set(...(o && i === o.slot ? o.at : ([0, 0, 0] as Place)), o && i === o.slot ? o.r : 0));
        this.dress();
      },
    });
  }

  // ---- tiles and models ----

  setTile(slot: number, el: HTMLElement | null) {
    this.tiles[slot] = el;
    this.stage.setSlotElement(slot, el);
  }

  async load(slot: number, glb: ArrayBuffer, front?: Front) {
    // three.js's own words say nothing to a person
    const words = () => Promise.reject(new Error("This model could not be drawn"));
    const g = await parseGlb(glb).catch(words);
    let made: Slot;
    try {
      // before anything is taken out of the scene or moves it
      const skin = readySkin(g.scene);
      const joints = jointsOf(g.scene, skin, g.animations);
      const posed = posable(g, front);
      const uniforms = paintUniforms();
      uniforms.xpTriangles.value = skin.triangles;
      const paintOn = takePaint(new Set(skin.meshes.flatMap((m) => m.material)), uniforms);
      made = { posed, skin, joined: new Joined(skin.rest), joints, uniforms, paintOn, heat: new Heat(skin.triangles), marks: [], tables: [], whole: skin.meshes.map((m) => new Surface(m)), shown: new Map(), bones: null, trails: null, stamp: ++stamps, hidden: new Map() };
    } catch {
      return words();
    }
    if (this.gone) return freeModel(made.posed.prepared);
    this.free(slot);
    made.posed.prepared.inside?.show(this.inside);
    made.heat.set(this.files[slot]!);
    this.slots[slot] = made;
    this.stage.setModels(slot, [made.posed.prepared]);
    this.place(slot);
    this.dress();
  }

  seconds(slot: number, clip: string | null) {
    return this.slots[slot]?.posed.seconds(clip) ?? null;
  }

  setClip(row: number, clip: string | null) {
    if (this.clips[row] === clip) return;
    this.clips[row] = clip;
    for (const s of this.slots.slice(row * 2, row * 2 + 2)) if (s) s.stamp = ++stamps;
    this.dress();
  }

  frame(row: number) {
    const slots = [row * 2, row * 2 + 1].filter((i) => this.slots[i]);
    if (!slots.length) return;
    const { fit, floor } = standRow(slots.map((i) => ({ m: this.slots[i]!.posed, clip: this.clips[row]! })));
    // looked at in many poses, and stood somewhere else
    for (const i of slots) this.slots[i]!.stamp = ++stamps;
    this.fits[row] = fit;
    this.stage.setFit(slots, fit, floor);
    this.dress();
  }

  get has(): Has {
    const some = (f: (s: Slot, i: number) => unknown) => this.slots.some((s, i) => s && f(s, i));
    return {
      inside: some((s) => s.posed.prepared.inside),
      bones: some((s) => s.joints.length > 1),
      trails: some((s, i) => s.joints.length && s.posed.seconds(this.clips[i >> 1]!)),
      ghost: some((_, i) => i % 2 && this.slots[i - 1]),
    };
  }

  setInside(view: InsideView) {
    if (view === this.inside) return;
    this.inside = view;
    for (const s of this.slots) {
      s?.posed.prepared.inside?.show(view);
      s?.hidden.clear();
    }
    this.stage.requestRender();
  }

  // ---- drawing ----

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

  setLayers(layers: Layers) {
    this.layers = layers;
    this.dress();
  }

  setHeat(slot: number, file: ArrayBuffer | null) {
    if (this.files[slot] === file) return;
    this.files[slot] = file;
    this.slots[slot]?.heat.set(file);
    this.dress();
  }

  /** The heat a slot shows: its own file's, or for better and worse the now's, on both. */
  private heatOf(slot: number): { heat: Heat; compare: boolean } {
    const { compare } = this.layers;
    return { heat: this.slots[compare ? slot | 1 : slot]?.heat ?? this.slots[slot]!.heat, compare };
  }

  setMarks(row: number, marks: Paint[]) {
    const with_ = marks.filter((m) => m.spots.length);
    if (JSON.stringify(with_) === JSON.stringify(this.marks[row])) return;
    this.marks[row] = with_;
    for (const slot of [row * 2, row * 2 + 1]) this.place(slot);
    this.dress();
  }

  setOpen(key: string | null) {
    if (key === this.open) return;
    this.open = key;
    this.slots.forEach((_, i) => this.list(i));
    this.dress();
  }

  private setWet(p: Painted | null) {
    const was = this.wet;
    this.wet = p;
    for (const row of new Set([was?.row, p?.row])) if (row != null) for (const slot of [row * 2, row * 2 + 1]) this.place(slot);
    this.dress();
  }

  setFlip(on: boolean) {
    if (on === this.flip) return;
    this.flip = on;
    this.stage.requestRender();
  }

  /** Work out what each spot of a slot's marks reaches; what was worked out for a mark that did not change is kept. */
  private place(slot: number) {
    const s = this.slots[slot];
    if (!s) return;
    const { row, side } = rowSide(slot);
    const wet = this.wet?.row === row ? [{ key: WET, n: 0, who: "person" as const, side: this.wet.side, spots: this.wet.spots }] : [];
    const old = new Map(s.marks.map((m) => [m.paint.key, m]));
    s.marks = [...this.marks[row]!, ...wet].filter((m) => paints(m, side)).map((paint): Put => {
      const was = old.get(paint.key);
      if (was && JSON.stringify(was.paint.spots) === JSON.stringify(paint.spots)) return { ...was, paint };
      return { paint, reach: reachOf(paint.spots, s.joined), stands: new Map() };
    });
    s.hidden.clear();
    this.list(slot);
  }

  /** The marks as the pictures the material reads. */
  private list(slot: number) {
    const s = this.slots[slot];
    if (!s) return;
    for (const t of s.tables) t.dispose();
    s.tables = [];
    const u = s.uniforms;
    if (s.marks.length) {
      const l = listsOf(s.marks, s.skin.triangles, this.open);
      s.tables = [table(l.head, 2), table(l.list, 1), table(l.spots, 4)];
    }
    [u.xpHead.value, u.xpList.value, u.xpSpots.value] = [s.tables[0] ?? null, s.tables[1] ?? null, s.tables[2] ?? null];
  }

  /** Every slot as the layers say; then a frame. */
  private dress() {
    const { heat, worst, marks, bones, trails, wire } = this.layers;
    this.slots.forEach((s, i) => {
      if (!s) return;
      const u = s.uniforms;
      const from = this.heatOf(i);
      const same = from.heat.triangles === s.skin.triangles;
      const picture = heat && same && from.heat.picture(heat, from.compare);
      u.xpHeat.value = picture || null;
      u.xpHot.value = !!picture;
      if (heat && picture) {
        const { signed, start } = scaleOf(heat, from.compare);
        u.xpSigned.value = signed;
        const { a, b, mix } = between(this.at[i >> 1]!, from.heat.moments, worst, heat);
        u.xpRows.value.set(a, b, mix, start);
      }
      // what is being painted is seen also with the marks off
      u.xpMarked.value = s.marks.length > 0 && (marks || this.wet?.row === i >> 1);
      u.xpWire.value = wire;
      s.paintOn(!!picture || u.xpMarked.value || wire || u.xpRing.value.w > 0);
      if (bones && !s.bones && s.joints.length > 1) this.stage.addTo(i, (s.bones = new Bones(s.joints, rowSide(i).side)).lines.group);
      if (s.bones) s.bones.lines.group.visible = bones;
      if (trails) this.trail(i, s);
      if (s.trails?.made.lines) s.trails.made.lines.group.visible = trails && s.trails.clip === this.clips[i >> 1];
    });
    this.stage.requestRender();
  }

  private trail(i: number, s: Slot) {
    const clip = this.clips[i >> 1]!;
    const seconds = s.posed.seconds(clip);
    if (!seconds || s.trails?.clip === clip || !s.joints.length) return;
    s.trails?.made.lines?.dispose();
    const { model } = s.posed.prepared;
    const made = new Trails(s.joints, rowSide(i).side, seconds, s.skin, model.position, (at) => {
      s.posed.pose(clip, at);
      model.updateWorldMatrix(true, true);
    });
    s.stamp = ++stamps;
    s.trails = { clip, made };
    if (made.lines) this.stage.addTo(i, made.lines.group);
  }

  /** Put a row at the clock's moment, and what goes with its pose. */
  private pose(row: number) {
    const [before, now] = [this.slots[row * 2] ?? null, this.slots[row * 2 + 1] ?? null];
    const at = poseRow(before?.posed ?? null, now?.posed ?? null, this.clips[row]!, this.opts.clock());
    const { heat, worst, bones, trails } = this.layers;
    for (const [k, s] of [before, now].entries()) {
      if (!s) continue;
      if (at !== this.at[row]) s.stamp = ++stamps;
      s.posed.prepared.model.updateWorldMatrix(true, true);
      if (bones) s.bones?.follow();
      if (trails) s.trails?.made.follow(s.posed.prepared.model.position);
      if (heat && s.uniforms.xpHot.value) {
        const from = this.heatOf(row * 2 + k);
        const { a, b, mix } = between(at, from.heat.moments, worst, heat);
        s.uniforms.xpRows.value.set(a, b, mix, scaleOf(heat, from.compare).start);
      }
    }
    this.at[row] = at;
  }

  private drawGhost(slot: number, r: Rect, camera: THREE.PerspectiveCamera) {
    const [before, now] = [this.slots[slot - 1], this.slots[slot]];
    if (!before || !now) return;
    this.ghost ??= new Ghost();
    this.ghost.draw(this.stage.renderer, camera, r, before.posed.prepared.model, now.posed.prepared.model, now.skin.size);
  }

  // ---- where the skin is ----

  /** 100% of a row: the now's size at rest. */
  private size = (row: number) => (this.slots[row * 2 + 1] ?? this.slots[row * 2])?.skin.size ?? 1;

  /** The skin as the view shows it: whole, half (with the inside of it), or not at all. */
  private surfaces(s: Slot): Surface[] {
    if (!s.posed.prepared.inside || this.inside === "skin") return s.whole;
    let l = s.shown.get(this.inside);
    if (!l) {
      l = s.posed.prepared.held.filter(({ mesh }) => mesh.visible && mesh.geometry.attributes[REST]).map(({ mesh }) => new Surface(mesh));
      s.shown.set(this.inside, l);
    }
    return l;
  }

  private follow(s: Slot, surfaces: Surface[]) {
    for (const f of surfaces) f.follow(s.stamp);
  }

  private hit(slot: number, x: number, y: number): { at: Place; triangle: number } | null {
    const s = this.slots[this.stage.shows!(slot)];
    if (!s) return null;
    // a clip or a clock that has moved on since the last frame
    this.pose(slot >> 1);
    const ray = this.stage.rayAt(slot, x, y);
    if (!ray) return null;
    const surfaces = this.surfaces(s);
    this.follow(s, surfaces);
    let [far, place]: [number, { at: Place; triangle: number } | null] = [Infinity, null];
    for (const f of surfaces) {
      const h = f.meet(ray.origin.toArray() as Place, ray.direction.toArray() as Place, far);
      if (h) [far, place] = [h.far, { at: f.restAt(h), triangle: f.number(h.tri) }];
    }
    return place;
  }

  placeAt(slot: number, x: number, y: number): Place | null {
    return this.hit(slot, x, y)?.at ?? null;
  }

  markAt(slot: number, x: number, y: number): string | null {
    if (!this.layers.marks) return null;
    const box = this.host.getBoundingClientRect();
    const near = this.tags
      .filter((t) => t.slot === slot && !t.hidden)
      .map((t) => ({ t, d: Math.hypot(t.x - (x - box.left), t.y - (y - box.top)) }))
      .filter((n) => n.d <= TAG)
      .sort((a, b) => a.d - b.d)[0];
    if (near) return near.t.key;
    const s = this.slots[this.stage.shows!(slot)];
    const on = s?.marks.length ? this.hit(slot, x, y) : null;
    if (!on) return null;
    const p = on.at;
    let best: { key: string; r: number } | null = null;
    // of paint over paint the smaller patch: the larger can be pressed beside it
    for (const { paint } of s!.marks)
      for (const spot of paint.spots) {
        const { at, r } = spot;
        if (paint.key !== WET && r < (best?.r ?? Infinity) && Math.hypot(p[0] - at[0], p[1] - at[1], p[2] - at[2]) < r && s!.joined.paints(spot, on.triangle)) best = { key: paint.key, r };
      }
    return best?.key ?? null;
  }

  /** Where on the skin a mark's number stands: nearest the middle of its first spot. */
  private stand(s: Slot, m: Put): Stand | null {
    const had = m.stands.get(this.inside);
    if (had) return had;
    const { at, r } = m.paint.spots[0]!;
    const find = (l: Surface[]) => {
      let best: { surface: Surface; on: On; d: number } | null = null;
      for (const surface of l) {
        const h = surface.nearest(at);
        if (h && h.far < (best?.d ?? Infinity)) best = { surface, on: h, d: h.far };
      }
      return best;
    };
    const whole = find(s.whole);
    const shown = this.surfaces(s) === s.whole ? whole : find(this.surfaces(s));
    const got = shown && shown.d <= Math.max(r, whole!.d * 1.01) ? { ...shown, far: false } : whole && { ...whole, far: true };
    if (got) m.stands.set(this.inside, got);
    return got;
  }

  private standTags(slot: number, shown: number, r: Rect, camera: THREE.Camera) {
    const s = this.slots[shown];
    if (!s || !this.host.clientHeight) return;
    const eye = camera.position.toArray() as Place;
    const from = `${eye.map((v) => v.toFixed(5))}`;
    const v = new THREE.Vector3();
    const surfaces = this.surfaces(s);
    for (const m of s.marks) {
      if (m.paint.key === WET) continue;
      const at = this.stand(s, m);
      if (!at) continue;
      at.surface.follow(s.stamp);
      const p = at.surface.posedAt(at.on);
      v.fromArray(p).project(camera);
      // out of the tile, or behind the camera
      if (Math.abs(v.x) > 1 || Math.abs(v.y) > 1 || v.z > 1) continue;
      const key = `${slot} ${m.paint.key}`;
      let was = s.hidden.get(key);
      if (!was || was.stamp !== s.stamp || was.seen !== from) {
        for (const f of surfaces) this.looks += f.triangles;
        if (!was || (this.frames + this.tags.length) % this.turns === 0) {
          this.follow(s, surfaces);
          s.hidden.set(key, (was = { stamp: s.stamp, seen: from, hidden: at.far || behind(surfaces, eye, p, s.skin.size) }));
        } else this.stage.requestRender();
      }
      this.tags.push({ slot, key: m.paint.key, n: m.paint.n, x: r.x + ((v.x + 1) / 2) * r.w, y: this.host.clientHeight - r.y - ((v.y + 1) / 2) * r.h, hidden: was?.hidden ?? false });
    }
  }

  private tell() {
    if (!this.onTags) return;
    const same = this.tags.length === this.told.length && this.tags.every((t, i) => {
      const o = this.told[i]!;
      return t.slot === o.slot && t.key === o.key && t.n === o.n && t.hidden === o.hidden && Math.abs(t.x - o.x) < 0.25 && Math.abs(t.y - o.y) < 0.25;
    });
    if (same) return;
    this.told = this.tags;
    this.onTags(this.tags);
  }

  // ---- camera ----

  gesture(g: Gesture, tileHeight: number) {
    this.flying?.stop();
    this.stage.gesture(g, tileHeight);
  }

  view(): MarkView {
    const { az, el, dist, target } = this.stage.camState;
    return { az, el, zoom: 1 / dist, target: [...target] };
  }

  private aspect(row: number): number {
    const el = this.tiles[row * 2 + 1] ?? this.tiles[row * 2];
    return el?.clientHeight ? Math.max(0.1, el.clientWidth / el.clientHeight) : 1;
  }

  async flyTo(row: number, spots: Spot[], side: MarkSide, view: MarkView | null) {
    const s = this.slots[row * 2 + (side === "before" ? 0 : 1)] ?? this.slots[row * 2 + 1] ?? this.slots[row * 2];
    const fit = this.fits[row]!;
    if (!s || !fit.length || !spots.length) return;
    if (view?.target) {
      const { az, el, zoom, target } = view;
      return this.fly(() => ({ az, el, dist: 1 / zoom, target }));
    }
    this.pose(row);
    this.follow(s, s.whole);
    const mean: Place = [0, 0, 0];
    const out: Place = [0, 0, 0];
    const at: Place[] = [];
    for (const { at: p } of spots) {
      const f = s.whole.map((f) => ({ f, h: f.nearest(p)! })).sort((a, b) => a.h.far - b.h.far)[0];
      if (!f) return;
      const [q, n] = [f.f.posedAt(f.h), f.f.normal(f.h.tri)];
      const l = Math.hypot(...n) || 1;
      at.push(q);
      for (let k = 0; k < 3; k++) {
        mean[k]! += q[k]! / spots.length;
        out[k]! += n[k]! / l;
      }
    }
    let goal = view;
    if (!goal) {
      const aspect = this.aspect(row);
      const reach = Math.max(...at.map((q, i) => Math.hypot(q[0] - mean[0], q[1] - mean[1], q[2] - mean[2]) + spots[i]!.r));
      const from = (v: { az: number; el: number }): MarkView => ({ ...v, zoom: zoomFor(reach * 2, v, fit, aspect) });
      // the paint on every side it is on, where most of it is seen; the least turn that does it
      const on = [0, 1].map((k) => this.slots[row * 2 + k]).filter((x) => x && (side === "both" || x === s)) as Slot[];
      const views = around(facing(out)).map(from);
      const looks = on.map((x) => {
        this.follow(x, x.whole);
        return { x, at: patch(x, spots, Math.max(1, Math.min(12, Math.floor(TRIES / (views.length * on.length * x.skin.triangles))))) };
      });
      const seen = (v: MarkView, turn: number) => {
        const c = seenFrom(lookingAt(mean, v, fit, aspect), fit, aspect);
        const a = [(c.az * Math.PI) / 180, (c.el * Math.PI) / 180] as const;
        const eye: Place = [c.target[0] + Math.sin(a[0]) * Math.cos(a[1]) * c.dist, c.target[1] + Math.sin(a[1]) * c.dist, c.target[2] + Math.cos(a[0]) * Math.cos(a[1]) * c.dist];
        return looks.reduce((n, l) => n + l.at.filter((p) => !behind(l.x.whole, eye, p, l.x.skin.size)).length / Math.max(1, l.at.length), 0) / looks.length - turn * 0.02;
      };
      goal = views.map((v, i) => ({ v, score: seen(v, i) })).reduce((a, b) => (b.score > a.score ? b : a)).v;
    }
    const to = goal;
    // worked out again on the way: the row may be given the whole stage while the camera flies
    return this.fly(() => lookingAt(mean, to, fit, this.aspect(row)));
  }

  shape(row: number): number | null {
    const fit = this.fits[row]!;
    if (!fit.length) return null;
    const across = (k: number) => Math.max(...fit.map((p) => p[k]!)) - Math.min(...fit.map((p) => p[k]!));
    return across(0) / (across(1) || 1);
  }

  home() {
    void this.fly(() => SHARED_START);
  }

  private fly(to: () => CameraState): Promise<void> {
    this.flying?.stop();
    if (this.opts.still || this.gone) {
      if (!this.gone) this.stage.look(to());
      return Promise.resolve();
    }
    return new Promise((done) => {
      const from = this.stage.camState;
      const start = performance.now();
      let id = 0;
      const me = {
        stop: () => {
          cancelAnimationFrame(id);
          if (this.flying === me) this.flying = null;
          done();
        },
      };
      this.flying = me;
      const step = (now: number) => {
        const t = Math.min(1, Math.max(0, now - start) / FLIGHT_MS);
        this.stage.look(onTheWay(from, to(), t));
        if (t < 1) id = requestAnimationFrame(step);
        else me.stop();
      };
      id = requestAnimationFrame(step);
    });
  }

  // ---- the end ----

  private free(slot: number) {
    const s = this.slots[slot];
    if (!s) return;
    this.slots[slot] = null;
    s.heat.dispose();
    for (const t of s.tables) t.dispose();
    s.bones?.lines.dispose();
    s.trails?.made.lines?.dispose();
    freeModel(s.posed.prepared);
  }

  dispose() {
    this.gone = true;
    this.flying?.stop();
    this.slots.forEach((_, i) => this.free(i));
    this.ghost?.dispose();
    this.stage.dispose();
  }
}

/** Up to `most` places of the posed skin that spots reach, spread over them. */
function patch(s: Slot, spots: Spot[], most: number): Place[] {
  const out: Place[] = [];
  let first = 0;
  const { tris } = reachOf(spots, s.joined);
  for (const f of s.whole) {
    const start = first;
    first += f.triangles;
    for (const tri of tris.filter((t) => t >= start && t < first).map((t) => t - start))
      for (const share of [[1 / 3, 1 / 3, 1 / 3], [0.8, 0.1, 0.1], [0.1, 0.8, 0.1], [0.1, 0.1, 0.8]] as On["share"][]) {
        const p = f.restAt({ tri, share });
        if (spots.some(({ at, r }) => Math.hypot(p[0] - at[0], p[1] - at[1], p[2] - at[2]) < r * 0.8)) out.push(f.posedAt({ tri, share }));
      }
  }
  const step = Math.max(1, out.length / most);
  return Array.from({ length: Math.min(most, out.length) }, (_, i) => out[Math.floor(i * step)]!);
}

/** Something of the skin stands between the eye and a place on it. */
function behind(surfaces: Surface[], eye: Place, p: Place, size: number): boolean {
  const d: Place = [p[0] - eye[0], p[1] - eye[1], p[2] - eye[2]];
  // its own triangle, and the ones beside it on a round skin, are not in its way
  const until = 1 - (size * 0.015) / (Math.hypot(...d) || 1);
  return surfaces.some((f) => f.meet(eye, d, until, true));
}
