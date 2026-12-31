// One three.js renderer, one camera, one key light, drawn into several tiles with scissor (the twin view's two
// versions, or the lineup's one floor). Rendering happens only when something changes, never on a loop.
// three.js is MIT (see NOTICE).
import * as THREE from "three";
import { tokens } from "../dither";
import type { Prepared } from "../psx-viewport/prepare";
import { RIGS } from "../psx-viewport/view";
import { type CameraState, cameraPosition, distFor, FOV, framed, type Gesture, applyGesture, keyDirection, type Rect, scissorFor, seenHeight, SHARED_LIMITS, SHARED_START, sharedOn, type Vec3, type ZoomLimits } from "./camera";
import { layRow, type Outline, turnedOutline } from "./row";

export type Look = "colour" | "grey";
export type Shade = { look: Look; wire: boolean; normals: boolean };

type Slot = {
  scene: THREE.Scene;
  key: THREE.DirectionalLight;
  hemi: THREE.HemisphereLight;
  /** Turns with the turn slider. */
  pivot: THREE.Group;
  floor: THREE.Object3D;
  items: { p: Prepared; holder: THREE.Group }[];
  el: HTMLElement | null;
  /** What its own framing holds, when every tile is framed on its own (`shareCamera`). */
  fit: Vec3[] | null;
};

const GREY = 0xb3afa6;

/** A piece of the row: the turned model's outline at the size it was made, its size on the floor, and where its middle is. */
type RowPiece = { outline: Outline; scale: number; x: number };

/** The noon light every model is shown under, its key at `deg` on the light slider and `dist` away. */
export function lightNoon(key: THREE.DirectionalLight, hemi: THREE.HemisphereLight, deg: number, dist: number) {
  const rig = RIGS.noon;
  const [x, y, z] = keyDirection(deg);
  const r = Math.max(0.001, dist);
  key.color.setRGB(...rig.key.color);
  key.intensity = rig.key.intensity;
  key.position.set(x * r, y * r, z * r);
  key.target.position.set(0, 0, 0);
  hemi.color.setRGB(...rig.sky);
  hemi.groundColor.setRGB(...rig.ground);
  hemi.intensity = rig.fill;
}

export class PsxStage {
  readonly renderer: THREE.WebGLRenderer;
  /** The row's camera has no perspective: a piece at the end of it looks as big, and turned as far, as one in the middle. */
  readonly camera: THREE.PerspectiveCamera | THREE.OrthographicCamera;
  private slots: Slot[] = [];
  private cam: CameraState = { az: 30, el: 15, dist: 3, target: [0, 0, 0] };
  private limits: ZoomLimits = { min: 0.1, max: 100 };
  /** The distance everything was framed from: near and far follow it. */
  private framedAt = 3;
  private shade: Shade = { look: "colour", wire: false, normals: false };
  private light = 35;

  private pixel = 2;
  /** Where framing puts the camera: azimuth and elevation in degrees. */
  startView = { az: 30, el: 15 };
  /** The lineup's row, in the order its pieces stand (slot 0). */
  private row: RowPiece[] = [];
  /** The person moved the camera: the row is not framed again by itself. */
  private moved = false;
  private raf = 0;
  private grey = new THREE.MeshStandardMaterial({ color: GREY, roughness: 0.9, metalness: 0 });
  private greyFlat = new THREE.MeshStandardMaterial({ color: GREY, roughness: 0.9, metalness: 0, flatShading: true });
  private normal = new THREE.MeshNormalMaterial();
  private normalFlat = new THREE.MeshNormalMaterial({ flatShading: true });
  /** Called after each frame with how long it took to draw, in ms. */
  onFrame: ((ms: number) => void) | null = null;
  private lightFollows = false;
  /** Called before each frame with the slots in sight: where a clip's pose is set. */
  onPose: ((slots: number[]) => void) | null = null;
  /** Which slot's scene a tile draws; its own when nobody says. */
  shows: ((slot: number) => number) | null = null;
  /** Called after each tile is drawn, with the slot whose scene it drew and the camera and viewport still on it. */
  onTile: ((slot: number, shown: number, r: Rect, camera: THREE.Camera) => void) | null = null;

  constructor(
    private host: HTMLElement,
    count: number,
    /** "grid": a faint 3D grid (twin view). "plane": a solid floor that reads at a low, wide angle (lineup). */
    private floorKind: "grid" | "plane" | "none" = "grid",
  ) {
    this.camera = floorKind === "plane" ? new THREE.OrthographicCamera() : new THREE.PerspectiveCamera(FOV, 1, 0.01, 100);
    this.renderer = new THREE.WebGLRenderer({ antialias: false, alpha: true });
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.NoToneMapping;
    this.renderer.setClearColor(0x000000, 0);
    this.renderer.setScissorTest(true);
    this.renderer.domElement.addEventListener("webglcontextrestored", this.drawAgain);
    this.renderer.domElement.className = "psx-stage-canvas";
    host.appendChild(this.renderer.domElement);
    for (let i = 0; i < count; i++) this.slots.push(this.makeSlot());
    this.resize();
  }

  /** The graphics process stopped and is back: three.js forgets that tiles are cut out, and nothing else asks for a frame. */
  private drawAgain = () => {
    this.renderer.setScissorTest(true);
    this.requestRender();
  };

  private makeSlot(): Slot {
    const scene = new THREE.Scene();
    const key = new THREE.DirectionalLight(0xffffff, 1);
    const hemi = new THREE.HemisphereLight(0xffffff, 0x4a4540, 1);
    const pivot = new THREE.Group();
    const floor: THREE.Object3D =
      this.floorKind === "plane"
        ? new THREE.Mesh(new THREE.CircleGeometry(0.5, 48).rotateX(-Math.PI / 2), new THREE.MeshStandardMaterial({ color: 0x3a3b40, roughness: 1, metalness: 0 }))
        : new THREE.GridHelper(1, 16, 0x37383d, 0x2b2c30);
    floor.visible = false;
    scene.add(key, key.target, hemi, pivot, floor);
    return { scene, key, hemi, pivot, floor, items: [], el: null, fit: null };
  }

  setSlotElement(i: number, el: HTMLElement | null) {
    this.slots[i]!.el = el;
    this.requestRender();
  }

  /** Put models in a slot: each stands on the floor at the shared centre (versions of one asset keep their own offsets). */
  setModels(i: number, models: Prepared[]) {
    const s = this.slots[i]!;
    for (const it of s.items) s.pivot.remove(it.holder);
    s.items = models.map((p) => {
      const holder = new THREE.Group();
      holder.add(p.model);
      s.pivot.add(holder);
      return { p, holder };
    });
    this.applyShade();
    this.requestRender();
  }

  /**
   * Stand pieces side by side on one floor, each turned `turn` degrees on its own spot. The camera stays square to the row.
   * `metres`: how tall each stands; null: the size it was made at.
   */
  setRow(models: Prepared[], metres: (number | null)[], turn: number) {
    this.setModels(0, models);
    this.row = this.slots[0]!.items.map(({ p, holder }) => {
      p.model.position.set(-p.sphere.center.x, -p.minY, -p.sphere.center.z);
      holder.rotation.y = (turn * Math.PI) / 180;
      holder.updateMatrixWorld(true);
      return { outline: turnedOutline(pointsOf(p.model), this.startView.el), scale: 1, x: 0 };
    });
    this.sizeRow(metres);
  }

  /** Other heights for the pieces that stand there. */
  sizeRow(metres: (number | null)[]) {
    this.row.forEach((r, i) => {
      const own = this.slots[0]!.items[i]!.p.height;
      r.scale = metres[i] != null && own > 0 ? metres[i]! / own : 1;
    });
    this.moved = false;
    this.frameRow();
  }

  /** Place the row for the view it has now, all of it in sight. Once the person has moved the camera it stays as it is. */
  frameRow() {
    const s = this.slots[0]!;
    s.floor.visible = this.row.length > 0;
    if (!this.row.length || !s.el || this.moved) return this.requestRender();
    const [w, h] = [Math.max(1, s.el.clientWidth), Math.max(1, s.el.clientHeight)];
    const at = layRow(this.row.map((r) => ({ width: (r.outline.right - r.outline.left) * r.scale, up: r.outline.up * r.scale, down: r.outline.down * r.scale })), w, h);
    this.row.forEach((r, i) => {
      const { holder } = s.items[i]!;
      r.x = at.xs[i]!;
      holder.scale.setScalar(r.scale);
      holder.position.x = r.x - ((r.outline.left + r.outline.right) / 2) * r.scale;
    });
    const dist = distFor(h / at.perMetre);
    const tilt = Math.cos((this.startView.el * Math.PI) / 180);
    this.cam = { ...this.startView, dist, target: [0, at.middle / tilt, 0] };
    // as close as fills the view with the smallest piece
    const small = Math.min(...this.row.map((r) => (r.outline.up + r.outline.down) * r.scale));
    this.limits = { min: Math.min(dist, distFor(small * 1.5)), max: dist * 4 };
    // its back edge low behind the pieces, its front edge out of sight below the view
    const [wide, high] = [w / at.perMetre, h / at.perMetre];
    const [behind, before] = [wide * 0.63, Math.max(wide * 1.2, high * 5)];
    s.floor.scale.set(wide * 1.8, 1, behind + before);
    s.floor.position.z = (before - behind) / 2;
    this.applyLight();
    this.requestRender();
  }

  /**
   * Frame everything in every slot. The slots share one offset: the union of all their models is centred on
   * the origin and stood on the floor, so two versions of one asset line up exactly.
   */
  frameAll(opts: { keep?: boolean } = {}) {
    // every model is measured where its file puts it, then all are moved by one shared offset
    const box = new THREE.Box3();
    for (const s of this.slots)
      for (const it of s.items) {
        it.p.model.position.set(0, 0, 0);
        it.holder.updateMatrixWorld(true);
        box.expandByObject(it.p.model);
      }
    if (!box.isEmpty()) {
      const c = box.getCenter(new THREE.Vector3());
      for (const s of this.slots) for (const it of s.items) it.p.model.position.set(-c.x, -box.min.y, -c.z);
    }
    for (const s of this.slots) s.pivot.updateMatrixWorld(true);
    const box2 = new THREE.Box3();
    for (const s of this.slots) box2.expandByObject(s.pivot);
    // a tile with no model has no floor either: the canvas lies over the words that stand there
    for (const s of this.slots) s.floor.visible = this.floorKind !== "none" && s.items.length > 0;
    if (box2.isEmpty()) return this.requestRender();
    const sphere = box2.getBoundingSphere(new THREE.Sphere());
    const aspect = this.tileAspect();
    const f = framed([sphere.center.x, sphere.center.y, sphere.center.z], sphere.radius, aspect, this.startView);
    this.framedAt = f.cam.dist;
    if (opts.keep) {
      // keep where Stephen was looking; only the zoom limits follow the new models
      this.limits = f.limits;
      this.cam = { ...this.cam, dist: Math.min(f.limits.max, Math.max(f.limits.min, this.cam.dist)) };
    } else {
      this.cam = f.cam;
      this.limits = f.limits;
    }
    const size = Math.max(box2.max.x - box2.min.x, box2.max.z - box2.min.z) * 1.4 + sphere.radius * 3;
    for (const s of this.slots) {
      s.floor.scale.setScalar(size);
      s.floor.position.y = 0;
    }
    this.applyLight();
    this.requestRender();
  }

  /**
   * One camera for models of any size: from now on each tile is framed to its own `fit` (setFit), and every orbit, zoom
   * and pan is the same share of each tile. The light goes round with the camera: no side of a model is a dark one.
   */
  shareCamera() {
    this.cam = { ...SHARED_START };
    this.limits = SHARED_LIMITS;
    this.lightFollows = true;
    this.applyLight();
  }

  /** What slots hold from now on: models of one thing share `fit`, so they stand at one scale. `size`: across its floor. */
  setFit(slots: number[], fit: Vec3[], size: number) {
    for (const i of slots) {
      const s = this.slots[i]!;
      s.fit = fit;
      s.floor.visible = this.floorKind !== "none" && s.items.length > 0;
      s.floor.scale.setScalar(size);
    }
    this.requestRender();
  }

  private tileAspect(): number {
    const el = this.slots.find((s) => s.el)?.el;
    if (!el) return 1;
    return Math.max(0.1, el.clientWidth / Math.max(1, el.clientHeight));
  }

  get camState(): CameraState {
    return this.cam;
  }
  get zoomLimits(): ZoomLimits {
    return this.limits;
  }

  /** Put the camera there, inside its limits: a flight's next place. */
  look(c: CameraState) {
    this.cam = { ...c, dist: Math.min(this.limits.max, Math.max(this.limits.min, c.dist)) };
    if (this.lightFollows) this.applyLight();
    this.requestRender();
  }

  /** What goes with a slot's models and is not one of them. */
  addTo(i: number, o: THREE.Object3D) {
    this.slots[i]!.scene.add(o);
  }

  /** From the camera through a place of the page, in the scene a tile draws. Null: no tile there to look through. */
  rayAt(i: number, x: number, y: number): THREE.Ray | null {
    const rect = this.slots[i]?.el?.getBoundingClientRect();
    if (!rect?.width || !rect.height) return null;
    this.aim(Math.round(rect.width) / Math.round(rect.height), this.slots[this.shows?.(i) ?? i]!);
    const c = new THREE.Raycaster();
    c.setFromCamera(new THREE.Vector2(((x - rect.left) / rect.width) * 2 - 1, 1 - ((y - rect.top) / rect.height) * 2), this.camera);
    return c.ray;
  }

  gesture(g: Gesture, tileHeight: number) {
    this.moved = true;
    this.cam = applyGesture(this.cam, g, tileHeight, this.limits);
    if (this.lightFollows) this.applyLight();
    this.requestRender();
  }

  setShade(s: Shade) {
    this.shade = s;
    this.applyShade();
    this.requestRender();
  }

  setLight(deg: number) {
    this.light = deg;
    this.applyLight();
    this.requestRender();
  }

  setTurn(deg: number) {

    for (const s of this.slots) s.pivot.rotation.y = (deg * Math.PI) / 180;
    this.requestRender();
  }

  setPixel(px: number) {
    this.pixel = Math.max(1, px);
    this.resize();
  }

  private applyShade() {
    const { look, wire, normals } = this.shade;
    for (const s of this.slots)
      for (const it of s.items) {
        for (const h of it.p.held) {
          const flat = !h.mesh.geometry.attributes.normal;
          h.mesh.material = normals ? (flat ? this.normalFlat : this.normal) : look === "grey" ? (flat ? this.greyFlat : this.grey) : h.lit;
        }
        for (const w of it.p.wires) w.visible = wire;
      }
  }

  private applyLight() {
    const from = this.light + (this.lightFollows ? this.cam.az - SHARED_START.az : 0);
    for (const s of this.slots) lightNoon(s.key, s.hemi, from, this.cam.dist);
  }

  resize() {
    const w = this.host.clientWidth || 1;
    const h = this.host.clientHeight || 1;
    this.renderer.setPixelRatio(1 / this.pixel);
    this.renderer.setSize(w, h, false);
    this.requestRender();
  }

  /** Put the camera where its state says, for a tile this wide for its height. */
  private aim(aspect: number, s: Slot) {
    const c = this.camera;
    const cam = s.fit?.length ? sharedOn(this.cam, s.fit, aspect) : this.cam;
    // near and far follow the framing's distance
    const framedAt = s.fit?.length ? cam.dist / this.cam.dist : this.framedAt;
    if (c instanceof THREE.OrthographicCamera) {
      const h = seenHeight(cam.dist) / 2;
      [c.left, c.right, c.top, c.bottom] = [-h * aspect, h * aspect, h, -h];
      // how far it stands changes nothing that is seen: behind everything, also when zoomed in and turned to look along the row
      const s = this.slots[0]!.floor.scale.length();
      c.position.set(...cameraPosition({ ...cam, dist: s * 2 }));
      [c.near, c.far] = [0.001, s * 4];
    } else {
      c.aspect = aspect;
      c.position.set(...cameraPosition(cam));
      [c.near, c.far] = [framedAt / 100, framedAt * 10];
    }
    c.lookAt(...(cam.target as Vec3));
    c.updateProjectionMatrix();
    c.updateMatrixWorld();
  }

  requestRender() {
    if (this.raf) return;
    this.raf = requestAnimationFrame(() => {
      this.raf = 0;
      this.render();
    });
  }

  /** Draw every tile now. */
  render() {
    const t0 = performance.now();
    const canvas = this.renderer.domElement.getBoundingClientRect();
    this.renderer.setScissor(0, 0, canvas.width, canvas.height);
    this.renderer.setViewport(0, 0, canvas.width, canvas.height);
    this.renderer.clear();
    const seen = this.slots.flatMap((s, i): { i: number; r: Rect }[] => {
      if (!s.el) return [];
      const r = scissorFor(s.el.getBoundingClientRect(), canvas);
      // scrolled out of the canvas, or folded away
      return r.w <= 0 || r.h <= 0 || r.y >= canvas.height || r.y + r.h <= 0 ? [] : [{ i, r }];
    });
    this.onPose?.(seen.map((v) => v.i));
    for (const { i, r } of seen) {
      const at = this.shows?.(i) ?? i;
      const s = this.slots[at]!;
      this.aim(r.w / r.h, s);
      this.renderer.setViewport(r.x, r.y, r.w, r.h);
      this.renderer.setScissor(r.x, r.y, r.w, r.h);
      if (s.floor instanceof THREE.GridHelper) {
        // looked at from under the floor its lines would cross the model: they are drawn behind it
        const under = this.camera.position.y < s.floor.position.y;
        s.floor.renderOrder = under ? -1 : 0;
        s.floor.material.depthTest = s.floor.material.depthWrite = !under;
      }
      this.renderer.render(s.scene, this.camera);
      this.onTile?.(i, at, r, this.camera);
    }
    this.onFrame?.(performance.now() - t0);
  }

  /** Page position of a world point as the given slot draws it (for labels under lineup pieces). */
  project(i: number, p: Vec3): { x: number; y: number } | null {
    const s = this.slots[i];
    if (!s?.el) return null;
    const r = s.el.getBoundingClientRect();
    const host = this.host.getBoundingClientRect();
    this.aim(r.width / Math.max(1, r.height), s);
    const v = new THREE.Vector3(...p).applyMatrix4(s.pivot.matrixWorld).project(this.camera);
    return { x: r.left - host.left + ((v.x + 1) / 2) * r.width, y: r.top - host.top + ((1 - v.y) / 2) * r.height };
  }

  /** The middle of each piece of the row on the floor, for the names under them. */
  pieceXs(): number[] {
    return this.row.map((r) => r.x);
  }

  dispose() {
    cancelAnimationFrame(this.raf);
    this.renderer.domElement.removeEventListener("webglcontextrestored", this.drawAgain);
    this.renderer.dispose();
    // a browser keeps only so many contexts: give this one back now, not when its canvas is collected
    this.renderer.forceContextLoss();
    this.renderer.domElement.remove();
  }
}

export const WIRE_COLOUR = tokens.accent;

/** Every corner of a model, where its parents put it. */
function pointsOf(o: THREE.Object3D): Vec3[] {
  const out: Vec3[] = [];
  const v = new THREE.Vector3();
  o.traverse((m) => {
    const at = (m as THREE.Mesh).isMesh && (m as THREE.Mesh).geometry.attributes.position;
    if (at) for (let i = 0; i < at.count; i++) out.push(v.fromBufferAttribute(at, i).applyMatrix4(m.matrixWorld).toArray() as Vec3);
  });
  return out;
}
