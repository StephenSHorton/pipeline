// One three.js renderer, one camera, one key light, drawn into several tiles with scissor (the twin view's two
// versions, or the lineup's one floor). Rendering happens only when something changes, never on a loop.
// three.js is MIT (see NOTICE).
import * as THREE from "three";
import { tokens } from "../dither";
import type { Prepared } from "../psx-viewport/prepare";
import { RIGS } from "../psx-viewport/view";
import { type CameraState, cameraPosition, FOV, framed, type Gesture, applyGesture, keyDirection, scissorFor, type Vec3, type ZoomLimits } from "./camera";

export type Look = "colour" | "grey";
export type Shade = { look: Look; wire: boolean; normals: boolean };

type Slot = {
  scene: THREE.Scene;
  key: THREE.DirectionalLight;
  hemi: THREE.HemisphereLight;
  /** Turns with the turn slider. */
  pivot: THREE.Group;
  floor: THREE.Object3D;
  items: { p: Prepared; holder: THREE.Group; x: number }[];
  layout: "single" | "row";
  el: HTMLElement | null;
};

const GREY = 0xb3afa6;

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
  readonly camera = new THREE.PerspectiveCamera(FOV, 1, 0.01, 100);
  private slots: Slot[] = [];
  private cam: CameraState = { az: 30, el: 15, dist: 3, target: [0, 0, 0] };
  private limits: ZoomLimits = { min: 0.1, max: 100 };
  private shade: Shade = { look: "colour", wire: false, normals: false };
  private light = 35;

  private pixel = 2;
  /** Where framing puts the camera: azimuth and elevation in degrees. */
  startView = { az: 30, el: 15 };
  /** "row" layout: each piece turns this many degrees on its own spot, so a row seen square-on shows each piece
   * three-quarter instead of end-on (the camera stays square to the row, so the row does not recede). */
  rowTurn = 0;
  private raf = 0;
  private grey = new THREE.MeshStandardMaterial({ color: GREY, roughness: 0.9, metalness: 0 });
  private greyFlat = new THREE.MeshStandardMaterial({ color: GREY, roughness: 0.9, metalness: 0, flatShading: true });
  private normal = new THREE.MeshNormalMaterial();
  private normalFlat = new THREE.MeshNormalMaterial({ flatShading: true });
  /** Called after each frame with how long it took to draw, in ms. */
  onFrame: ((ms: number) => void) | null = null;

  constructor(
    private host: HTMLElement,
    count: number,
    /** "grid": a faint 3D grid (twin view). "plane": a solid floor that reads at a low, wide angle (lineup). */
    private floorKind: "grid" | "plane" | "none" = "grid",
  ) {
    this.renderer = new THREE.WebGLRenderer({ antialias: false, alpha: true });
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.NoToneMapping;
    this.renderer.setClearColor(0x000000, 0);
    this.renderer.setScissorTest(true);
    this.renderer.domElement.className = "psx-stage-canvas";
    host.appendChild(this.renderer.domElement);
    for (let i = 0; i < count; i++) this.slots.push(this.makeSlot());
    this.resize();
  }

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
    return { scene, key, hemi, pivot, floor, items: [], layout: "single", el: null };
  }

  setSlotElement(i: number, el: HTMLElement | null) {
    this.slots[i]!.el = el;
    this.requestRender();
  }

  /**
   * Put models in a slot. "single": each stands on the floor at the shared centre (versions of one asset keep
   * their own offsets relative to each other). "row": each piece stands on the floor side by side.
   */
  setModels(i: number, models: Prepared[], layout: "single" | "row" = "single") {
    const s = this.slots[i]!;
    for (const it of s.items) s.pivot.remove(it.holder);
    s.items = [];
    s.layout = layout;
    let x = 0;
    const gap = Math.max(0, ...models.map((m) => m.sphere.radius)) * 0.5;
    models.forEach((p, k) => {
      const holder = new THREE.Group();
      holder.add(p.model);
      if (layout === "row") {
        const c = p.sphere.center;
        const w = p.sphere.radius;
        if (k > 0) x += w;
        p.model.position.set(-c.x, -p.minY, -c.z);
        holder.position.set(x, 0, 0);
        holder.rotation.y = (this.rowTurn * Math.PI) / 180;
        s.items.push({ p, holder, x });
        x += w + gap;
      } else {
        s.items.push({ p, holder, x: 0 });
      }
      s.pivot.add(holder);
    });
    if (layout === "row" && s.items.length) {
      // centre the row on the origin
      const mid = (s.items[0]!.x + s.items[s.items.length - 1]!.x) / 2;
      for (const it of s.items) {
        it.x -= mid;
        it.holder.position.x = it.x;
      }
    }
    this.applyShade();
    this.requestRender();
  }

  /**
   * Frame everything in every slot. "single" slots share one offset: the union of all their models is centred on
   * the origin and stood on the floor, so two versions of one asset line up exactly.
   */
  frameAll(opts: { keep?: boolean } = {}) {
    // every "single" model is measured where its file puts it, then all are moved by one shared offset
    const box = new THREE.Box3();
    for (const s of this.slots)
      if (s.layout === "single")
        for (const it of s.items) {
          it.p.model.position.set(0, 0, 0);
          it.holder.updateMatrixWorld(true);
          box.expandByObject(it.p.model);
        }
    if (!box.isEmpty()) {
      const c = box.getCenter(new THREE.Vector3());
      for (const s of this.slots) if (s.layout === "single") for (const it of s.items) it.p.model.position.set(-c.x, -box.min.y, -c.z);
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
    if (this.slots.some((s) => s.layout === "row")) {
      // a row is wide and low: fit its box, not its bounding sphere, so the pieces are not lost in a wide floor
      const size = box2.getSize(new THREE.Vector3());
      f.cam.dist = fitBox(size.x / 2, size.y / 2, size.z / 2, aspect);
      f.cam.target = [sphere.center.x, sphere.center.y, sphere.center.z];
      f.limits = { min: Math.max(size.y, size.z) * 0.6, max: f.cam.dist * 4 };
    }
    if (opts.keep) {
      // keep where Stephen was looking; only the zoom limits follow the new models
      this.limits = f.limits;
      this.cam = { ...this.cam, dist: Math.min(f.limits.max, Math.max(f.limits.min, this.cam.dist)) };
    } else {
      this.cam = f.cam;
      this.limits = f.limits;
    }
    this.camera.near = f.cam.dist / 100;
    this.camera.far = f.cam.dist * 10;
    const size = Math.max(box2.max.x - box2.min.x, box2.max.z - box2.min.z) * 1.4 + sphere.radius * (this.slots.some((x) => x.layout === "row") ? 0.6 : 3);
    for (const s of this.slots) {
      s.floor.scale.setScalar(size);
      s.floor.position.y = 0;
    }
    this.applyLight();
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

  gesture(g: Gesture, tileHeight: number) {
    this.cam = applyGesture(this.cam, g, tileHeight, this.limits);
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
    for (const s of this.slots) lightNoon(s.key, s.hemi, this.light, this.cam.dist);
  }

  resize() {
    const w = this.host.clientWidth || 1;
    const h = this.host.clientHeight || 1;
    this.renderer.setPixelRatio(1 / this.pixel);
    this.renderer.setSize(w, h, false);
    this.requestRender();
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
    const [px, py, pz] = cameraPosition(this.cam);
    this.camera.position.set(px, py, pz);
    this.camera.lookAt(...(this.cam.target as Vec3));
    for (const s of this.slots) {
      if (!s.el) continue;
      const r = scissorFor(s.el.getBoundingClientRect(), canvas);
      if (r.w <= 0 || r.h <= 0) continue;
      this.camera.aspect = r.w / r.h;
      this.camera.updateProjectionMatrix();
      this.renderer.setViewport(r.x, r.y, r.w, r.h);
      this.renderer.setScissor(r.x, r.y, r.w, r.h);
      this.renderer.render(s.scene, this.camera);
    }
    this.onFrame?.(performance.now() - t0);
  }

  /** Page position of a world point as the given slot draws it (for labels under lineup pieces). */
  project(i: number, p: Vec3): { x: number; y: number } | null {
    const s = this.slots[i];
    if (!s?.el) return null;
    const r = s.el.getBoundingClientRect();
    const host = this.host.getBoundingClientRect();
    this.camera.aspect = r.width / Math.max(1, r.height);
    this.camera.updateProjectionMatrix();
    const v = new THREE.Vector3(...p).applyMatrix4(s.pivot.matrixWorld).project(this.camera);
    return { x: r.left - host.left + ((v.x + 1) / 2) * r.width, y: r.top - host.top + ((1 - v.y) / 2) * r.height };
  }

  /** The x of each piece in a row slot, for projecting labels. */
  pieceXs(i: number): number[] {
    return this.slots[i]?.items.map((it) => it.x) ?? [];
  }

  dispose() {
    cancelAnimationFrame(this.raf);
    this.renderer.dispose();
    // a browser keeps only so many contexts: give this one back now, not when its canvas is collected
    this.renderer.forceContextLoss();
    this.renderer.domElement.remove();
  }
}

export const WIRE_COLOUR = tokens.accent;

/** Camera distance that fits a box of half-extents hx, hy, hz seen from the front, with a little margin. */
export function fitBox(hx: number, hy: number, hz: number, aspect: number, fovDeg = FOV, margin = 1.12): number {
  const v = (fovDeg * Math.PI) / 360;
  const h = Math.atan(Math.tan(v) * Math.max(0.1, aspect));
  return Math.max((hx * margin) / Math.tan(h), (hy * margin) / Math.tan(v)) + hz;
}
