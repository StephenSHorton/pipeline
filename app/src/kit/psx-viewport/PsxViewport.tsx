// The PSX preview: the asset's GLB drawn with three.js (MIT, see NOTICE), every texture sampled nearest with no
// mipmaps, rendered at a lower resolution and scaled up pixelated. Shows the lit model under one of three lights,
// or one bake map flat on the model; wireframe on top; the Light tool drags the light round the model.
// Behaviour here is a 3D canvas: no bencho block or UI SDK part covers it (searched bencho for "3D model viewer
// viewport canvas": flow-canvas, pillars, toolbar, image-gen; none draws a mesh). Its pointer input is orbit and
// light drag only, and it is labelled as an image for assistive tech; the buttons that drive it are the UI SDK
// toolbar. Listed in docs/kit.md under Hand-rolled parts.
import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { tokens } from "../dither";
import type { Light } from "../viewport-toolbar/tools";
import { dirVector, dragLight, frameDistance, type LightDir, MAP_SOURCE, RIGS, type ViewMode } from "./view";
import "./psx-viewport.css";

export type ViewportInfo = { triangles: number; textureSize: number | null };
export type ViewportHandle = {
  /** The current frame as a PNG data URL (for Judge's compare). */
  snapshot: () => string | null;
};

type Props = {
  glb: ArrayBuffer | null;
  mode: ViewMode;
  wire: boolean;
  light: Light;
  lightDir: LightDir;
  onLightDirChange?: (d: LightDir) => void;
  /** "orbit" turns the camera with the pointer; "light" moves the light. Anything else: no pointer input. */
  pointer: "orbit" | "light" | "none";
  /** Change it to frame the asset again. */
  frameKey?: number;
  /** Where the camera looks from when framing: azimuth, elevation in degrees. */
  view?: { az: number; el: number };
  /** How many screen pixels one rendered pixel covers (a look setting, not a PS1 rule). */
  pixel?: number;
  onLoaded?: (info: ViewportInfo) => void;
  onError?: (message: string) => void;
  label?: string;
};

type Held = { mesh: THREE.Mesh; lit: THREE.Material | THREE.Material[] };

const TEX_KEYS = ["map", "normalMap", "roughnessMap", "metalnessMap", "aoMap", "emissiveMap"] as const;

function mapMaterial(src: THREE.MeshStandardMaterial, mode: Exclude<ViewMode, "lit">): THREE.Material {
  const { texture, channel } = MAP_SOURCE[mode];
  const tex = src[texture] as THREE.Texture | null;
  if (mode === "albedo") return new THREE.MeshBasicMaterial({ map: tex, color: tex ? 0xffffff : src.color });
  // data maps are shown as stored: no colour conversion on the way out
  const pick = channel === "rgb" ? "t.rgb" : `vec3(t.${channel})`;
  return new THREE.ShaderMaterial({
    uniforms: { tex: { value: tex } },
    vertexShader: "varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }",
    fragmentShader: tex
      ? `uniform sampler2D tex; varying vec2 vUv; void main(){ vec4 t = texture2D(tex, vUv); gl_FragColor = vec4(${pick}, 1.0); }`
      : "void main(){ gl_FragColor = vec4(0.2, 0.2, 0.2, 1.0); }",
  });
}

export const PsxViewport = forwardRef<ViewportHandle, Props>(function PsxViewport(
  { glb, mode, wire, light, lightDir, onLightDirChange, pointer, frameKey = 0, view = { az: 30, el: 15 }, pixel = 2, onLoaded, onError, label = "PSX preview of the asset" },
  ref,
) {
  const box = useRef<HTMLDivElement>(null);
  const three = useRef<{
    renderer: THREE.WebGLRenderer;
    scene: THREE.Scene;
    camera: THREE.PerspectiveCamera;
    controls: OrbitControls;
    key: THREE.DirectionalLight;
    lamp: THREE.PointLight;
    hemi: THREE.HemisphereLight;
    model: THREE.Group | null;
    held: Held[];
    wires: THREE.LineSegments[];
    sphere: THREE.Sphere;
    render: () => void;
  } | null>(null);
  const [ready, setReady] = useState(false);
  const drag = useRef<{ x: number; y: number; d: LightDir } | null>(null);
  const live = useRef({ lightDir, onLightDirChange });
  live.current = { lightDir, onLightDirChange };

  // renderer, scene, camera, lights: once
  useEffect(() => {
    const el = box.current!;
    const renderer = new THREE.WebGLRenderer({ antialias: false, alpha: true });
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.NoToneMapping;
    renderer.setClearColor(0x000000, 0);
    el.appendChild(renderer.domElement);
    renderer.domElement.className = "psx-canvas";
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(35, 1, 0.01, 100);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = false;
    const key = new THREE.DirectionalLight(0xffffff, 1);
    const lamp = new THREE.PointLight(0xffffff, 1, 0, 2);
    // the ground half of the fill is dim, not black, so faces turned down or away from the key still read
    const hemi = new THREE.HemisphereLight(0xffffff, 0x4a4540, 1);
    scene.add(key, key.target, lamp, hemi);
    const t = {
      renderer, scene, camera, controls, key, lamp, hemi,
      model: null, held: [], wires: [], sphere: new THREE.Sphere(new THREE.Vector3(), 1),
      render: () => renderer.render(scene, camera),
    };
    three.current = t;
    controls.addEventListener("change", t.render);
    const fit = () => {
      const w = el.clientWidth || 1;
      const h = el.clientHeight || 1;
      renderer.setPixelRatio(1 / Math.max(1, pixelRef.current));
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      t.render();
    };
    const ro = new ResizeObserver(fit);
    ro.observe(el);
    fit();
    return () => {
      ro.disconnect();
      controls.dispose();
      renderer.dispose();
      renderer.domElement.remove();
      three.current = null;
    };
  }, []);
  const pixelRef = useRef(pixel);
  pixelRef.current = pixel;

  // the model
  useEffect(() => {
    const t = three.current;
    if (!t) return;
    setReady(false);
    if (t.model) {
      t.scene.remove(t.model);
      t.model = null;
      t.held = [];
      t.wires = [];
    }
    if (!glb) {
      t.render();
      return;
    }
    let gone = false;
    new GLTFLoader().parse(
      glb.slice(0),
      "",
      (gltf) => {
        if (gone) return;
        const model = gltf.scene;
        let triangles = 0;
        let size: number | null = null;
        // A file with no materials (the reduce cut) gets GLTFLoader's default, which is fully metallic and so
        // black wherever the key does not reach. Show bare geometry as plain grey clay instead.
        const bare = !(gltf.parser.json as { materials?: unknown[] }).materials?.length;
        model.traverse((o) => {
          const mesh = o as THREE.Mesh;
          if (!mesh.isMesh) return;
          const g = mesh.geometry;
          triangles += (g.index ? g.index.count : g.attributes.position!.count) / 3;
          const mats = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
          for (const m of mats as THREE.MeshStandardMaterial[]) {
            if (bare) {
              m.metalness = 0;
              m.roughness = 0.9;
            }
            // a file with no normals (the reduce cut) is drawn faceted, as the flow's flat shading means
            if (!g.attributes.normal) {
              m.flatShading = true;
              m.needsUpdate = true;
            }
            for (const k of TEX_KEYS) {
              const tex = m[k] as THREE.Texture | null | undefined;
              if (!tex) continue;
              // pixels stay pixels: nearest both ways, no mipmaps, whatever the file says
              tex.magFilter = THREE.NearestFilter;
              tex.minFilter = THREE.NearestFilter;
              tex.generateMipmaps = false;
              tex.anisotropy = 1;
              tex.needsUpdate = true;
              const img = tex.image as { width?: number } | undefined;
              if (k === "map" && img?.width) size = img.width;
            }
          }
          t.held.push({ mesh, lit: mesh.material });
          const lines = new THREE.LineSegments(
            new THREE.WireframeGeometry(g),
            new THREE.LineBasicMaterial({ color: tokens.accent, transparent: true, opacity: 0.6 }),
          );
          lines.visible = false;
          mesh.add(lines);
          t.wires.push(lines);
        });
        t.scene.add(model);
        t.model = model;
        new THREE.Box3().setFromObject(model).getBoundingSphere(t.sphere);
        frame();
        applyMode();
        applyLight();
        applyWire();
        t.render();
        setReady(true);
        onLoaded?.({ triangles: Math.round(triangles), textureSize: size });
      },
      (err) => onError?.(String((err as unknown as Error)?.message ?? err)),
    );
    return () => {
      gone = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [glb]);

  function frame() {
    const t = three.current;
    if (!t) return;
    const r = Math.max(0.001, t.sphere.radius);
    // the bounding sphere is looser than the model's outline, so frame a little inside it
    const d = frameDistance(r, t.camera.fov, t.camera.aspect, 0.86);
    const [x, y, z] = dirVector(view);
    t.camera.near = d / 100;
    t.camera.far = d * 10;
    t.camera.updateProjectionMatrix();
    // zoom stops at the bounding sphere (never inside the model, where it vanishes) and well before the far plane
    t.controls.minDistance = r;
    t.controls.maxDistance = d * 4;
    t.camera.position.set(t.sphere.center.x + x * d, t.sphere.center.y + y * d, t.sphere.center.z + z * d);
    t.controls.target.copy(t.sphere.center);
    t.controls.update();
  }

  function applyMode() {
    const t = three.current;
    if (!t) return;
    for (const h of t.held) {
      if (mode === "lit") {
        h.mesh.material = h.lit;
      } else {
        const src = (Array.isArray(h.lit) ? h.lit[0] : h.lit) as THREE.MeshStandardMaterial;
        h.mesh.material = mapMaterial(src, mode);
      }
    }
  }

  function applyLight() {
    const t = three.current;
    if (!t) return;
    const rig = RIGS[light];
    const [x, y, z] = dirVector(lightDir);
    const c = t.sphere.center;
    const r = Math.max(0.001, t.sphere.radius);
    t.key.visible = !rig.key.point;
    t.lamp.visible = rig.key.point;
    t.key.color.setRGB(...rig.key.color);
    t.key.intensity = rig.key.intensity;
    t.key.position.set(c.x + x * r * 4, c.y + y * r * 4, c.z + z * r * 4);
    t.key.target.position.copy(c);
    const dist = r * 2.2;
    t.lamp.color.setRGB(...rig.key.color);
    t.lamp.position.set(c.x + x * dist, c.y + y * dist, c.z + z * dist);
    t.lamp.intensity = rig.key.intensity * dist * dist;
    t.hemi.color.setRGB(...rig.sky);
    t.hemi.groundColor.setRGB(...rig.ground);
    t.hemi.intensity = rig.fill;
  }

  function applyWire() {
    for (const w of three.current?.wires ?? []) w.visible = wire;
  }

  useEffect(() => {
    applyMode();
    three.current?.render();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode]);
  useEffect(() => {
    applyLight();
    three.current?.render();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [light, lightDir.az, lightDir.el]);
  useEffect(() => {
    applyWire();
    three.current?.render();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wire]);
  useEffect(() => {
    if (three.current?.model) {
      frame();
      three.current.render();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [frameKey, view.az, view.el]);
  useEffect(() => {
    const t = three.current;
    if (!t) return;
    t.controls.enabled = pointer === "orbit";
    t.renderer.setPixelRatio(1 / Math.max(1, pixel));
    const el = box.current!;
    t.renderer.setSize(el.clientWidth || 1, el.clientHeight || 1, false);
    t.render();
  }, [pointer, pixel]);

  useImperativeHandle(ref, () => ({
    snapshot: () => {
      const t = three.current;
      if (!t?.model) return null;
      t.render();
      return t.renderer.domElement.toDataURL("image/png");
    },
  }));

  return (
    <div
      ref={box}
      className="psx"
      role="img"
      aria-label={label}
      data-ready={ready || undefined}
      data-pointer={pointer}
      onPointerDown={(e) => {
        if (pointer !== "light") return;
        (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
        drag.current = { x: e.clientX, y: e.clientY, d: live.current.lightDir };
      }}
      onPointerMove={(e) => {
        const d = drag.current;
        if (!d) return;
        live.current.onLightDirChange?.(dragLight(d.d, e.clientX - d.x, e.clientY - d.y, e.currentTarget.clientWidth));
      }}
      onPointerUp={() => {
        drag.current = null;
      }}
      onPointerCancel={() => {
        drag.current = null;
      }}
    />
  );
});
