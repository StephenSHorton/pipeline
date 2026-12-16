// Draws one version's picture: one small WebGL renderer off the page, made on first use and reused for every picture
// of every asset, with the twin view's materials, filtering and noon light. Each model is freed as soon as it is drawn.
// three.js is MIT (see NOTICE).
import * as THREE from "three";
import { parseGlb, prepareModel } from "../psx-viewport/prepare";
import { type CameraState, cameraPosition, FOV, framed, START_LIGHT, START_VIEW } from "../twin-view/camera";
import { lightNoon } from "../twin-view/stage";
import { THUMB } from "./thumbs";

type Booth = { renderer: THREE.WebGLRenderer; scene: THREE.Scene; camera: THREE.PerspectiveCamera };
let booth: Booth | null = null;

function open(): Booth {
  if (booth && !booth.renderer.getContext().isContextLost()) return booth;
  booth?.renderer.dispose();
  const renderer = new THREE.WebGLRenderer({ antialias: false, alpha: true });
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.NoToneMapping;
  renderer.setClearColor(0x000000, 0);
  const scene = new THREE.Scene();
  const key = new THREE.DirectionalLight();
  const hemi = new THREE.HemisphereLight();
  lightNoon(key, hemi, START_LIGHT, 1);
  scene.add(key, key.target, hemi);
  booth = { renderer, scene, camera: new THREE.PerspectiveCamera(FOV, 1) };
  return booth;
}

/** Free everything a drawn model held: its buffers, materials, textures and their decoded pictures. */
function free(model: THREE.Object3D) {
  model.traverse((o) => {
    const mesh = o as THREE.Mesh;
    if (!mesh.isMesh) return;
    mesh.geometry.dispose();
    for (const m of [mesh.material].flat()) {
      for (const v of Object.values(m)) {
        if (!(v instanceof THREE.Texture)) continue;
        (v.image as { close?: () => void } | null)?.close?.();
        v.dispose();
      }
      m.dispose();
    }
  });
}

/** A picture of a model as a PNG data URL. `cam` null: the file does not say its size, so it is framed on its own. */
export async function drawThumb(glb: ArrayBuffer, cam: CameraState | null, size = THUMB): Promise<string> {
  const p = prepareModel(await parseGlb(glb), { wires: false });
  try {
    const { renderer, scene, camera } = open();
    if (renderer.domElement.width !== size) renderer.setSize(size, size, false);
    const c = cam ?? framed(p.sphere.center.toArray(), p.sphere.radius, 1, START_VIEW).cam;
    camera.near = c.dist / 100;
    camera.far = c.dist * 10;
    camera.position.set(...cameraPosition(c));
    camera.lookAt(...c.target);
    camera.updateProjectionMatrix();
    scene.add(p.model);
    renderer.render(scene, camera);
    // read in the same task: the drawing buffer is not kept after it
    const url = renderer.domElement.toDataURL("image/png");
    scene.remove(p.model);
    if (renderer.getContext().isContextLost()) throw new Error("the drawing context was lost");
    return url;
  } finally {
    free(p.model);
  }
}

/** What the renderer still holds, for scripts/prove-screens.ts: no geometry between pictures, and one texture however many were made. */
export const held = () => booth && { ...booth.renderer.info.memory };
