// Getting a parsed glTF ready for the PSX look, shared by the PSX viewport, the twin view and the lineup:
// every texture nearest with no mipmaps, bare geometry as grey clay (not GLTFLoader's black metal), files with no
// normals faceted, metal with a studio to reflect (studio.ts), a hidden accent wireframe per mesh, and the triangle count and texture size.
import * as THREE from "three";
import type { GLTF } from "three/examples/jsm/loaders/GLTFLoader.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { tokens } from "../dither";
import { reflectStudio } from "./studio";

export type Held = { mesh: THREE.Mesh; lit: THREE.Material | THREE.Material[] };
export type Prepared = {
  model: THREE.Group;
  held: Held[];
  wires: THREE.LineSegments[];
  triangles: number;
  textureSize: number | null;
  /** The model's bounding sphere in its own space. */
  sphere: THREE.Sphere;
  /** The lowest point of the model, for standing it on a floor. */
  minY: number;
  /** From its lowest point to its highest, in the file's own units: what a real height scales (D31). */
  height: number;
};

const TEX_KEYS = ["map", "normalMap", "roughnessMap", "metalnessMap", "aoMap", "emissiveMap"] as const;

/** `wires: false` leaves the hidden wireframes out, for a model that is drawn once. */
export function prepareModel(gltf: GLTF, opts: { wires?: boolean } = {}): Prepared {
  const model = gltf.scene;
  const held: Held[] = [];
  const wires: THREE.LineSegments[] = [];
  let triangles = 0;
  let size: number | null = null;
  // A file with no materials (the reduce cut) gets GLTFLoader's default, which is fully metallic and so
  // black wherever the key does not reach. Show bare geometry as plain grey clay instead.
  const bare = !(gltf.parser.json as { materials?: unknown[] }).materials?.length;
  model.traverse((o) => {
    const mesh = o as THREE.Mesh;
    if (!mesh.isMesh) return;
    // a clip moves the mesh out of the bounds it is culled by
    if ((mesh as THREE.SkinnedMesh).isSkinnedMesh) mesh.frustumCulled = false;
    const g = mesh.geometry;
    triangles += (g.index ? g.index.count : g.attributes.position!.count) / 3;
    const mats = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
    for (const m of mats as THREE.MeshStandardMaterial[]) {
      if (bare) {
        m.metalness = 0;
        m.roughness = 0.9;
      }
      reflectStudio(m);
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
        // the skin comes first in a file; inside parts after it (D61) have a small picture of their own
        if (k === "map" && img?.width) size ??= img.width;
      }
    }
    held.push({ mesh, lit: mesh.material });
    if (opts.wires === false) return;
    const lines = new THREE.LineSegments(
      new THREE.WireframeGeometry(g),
      new THREE.LineBasicMaterial({ color: tokens.accent, transparent: true, opacity: 0.6 }),
    );
    lines.visible = false;
    mesh.add(lines);
    wires.push(lines);
  });
  const box = new THREE.Box3().setFromObject(model);
  const sphere = new THREE.Sphere();
  box.getBoundingSphere(sphere);
  return { model, held, wires, triangles: Math.round(triangles), textureSize: size, sphere, minY: box.min.y, height: box.max.y - box.min.y };
}

export function parseGlb(glb: ArrayBuffer): Promise<GLTF> {
  return new Promise((res, rej) => new GLTFLoader().parse(glb.slice(0), "", res, (e) => rej(e)));
}
