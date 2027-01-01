// Getting a parsed glTF ready for the PSX look, shared by the PSX viewport, the twin view and the lineup:
// every texture nearest with no mipmaps, bare geometry as grey clay (not GLTFLoader's black metal), files with no
// normals faceted, metal with a studio to reflect (studio.ts), a hidden accent wireframe per mesh, and the triangle count and texture size.
import * as THREE from "three";
import type { GLTF } from "three/examples/jsm/loaders/GLTFLoader.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import type { Front } from "../../api/contract";
import { tokens } from "../dither";
import { type Inside, insideOf, rolesIn } from "../inside-view/inside";
import { reflectStudio } from "./studio";

export type Held = { mesh: THREE.Mesh; lit: THREE.Material | THREE.Material[] };
export type Prepared = {
  model: THREE.Group;
  held: Held[];
  wires: THREE.LineSegments[];
  /** What is under its skin, when its file has that (D61): the skin is what shows until asked. */
  inside: Inside | null;
  /** The skin's alone: its texture size too. */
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

/** `wires: false` leaves the hidden wireframes out, for a model that is drawn once. `front`: the way it faces, for the Half view. */
export function prepareModel(gltf: GLTF, opts: { wires?: boolean; front?: Front } = {}): Prepared {
  const model = gltf.scene;
  const held: Held[] = [];
  const wires: THREE.LineSegments[] = [];
  let triangles = 0;
  let size: number | null = null;
  // A file with no materials (the reduce cut) gets GLTFLoader's default, which is fully metallic and so
  // black wherever the key does not reach. Show bare geometry as plain grey clay instead.
  const bare = !(gltf.parser.json as { materials?: unknown[] }).materials?.length;
  // the pieces a game shows once a limb is cut off lie on the skin: they are not for looking at whole
  const roles = rolesIn(model);
  for (const m of roles?.pieces ?? []) {
    m.removeFromParent();
    m.geometry.dispose();
  }
  const hold = (mesh: THREE.Mesh) => {
    // a clip moves the mesh out of the bounds it is culled by
    if ((mesh as THREE.SkinnedMesh).isSkinnedMesh) mesh.frustumCulled = false;
    const g = mesh.geometry;
    const counted = !roles || roles.skin.includes(mesh);
    if (counted) triangles += (g.index ? g.index.count : g.attributes.position!.count) / 3;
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
        if (counted && k === "map" && img?.width) size ??= img.width;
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
  };
  const meshes: THREE.Mesh[] = [];
  model.traverse((o) => void ((o as THREE.Mesh).isMesh && meshes.push(o as THREE.Mesh)));
  meshes.forEach(hold);
  const inside = roles && insideOf(roles, opts.front, hold);
  inside?.show("skin");
  const box = new THREE.Box3().setFromObject(model);
  const sphere = new THREE.Sphere();
  box.getBoundingSphere(sphere);
  return { model, held, wires, inside, triangles: Math.round(triangles), textureSize: size, sphere, minY: box.min.y, height: box.max.y - box.min.y };
}

/** Free everything a model that is drawn no more held: its buffers, materials, textures and their decoded pictures. */
export function freeModel(p: Prepared) {
  const drop = (m: THREE.Material) => {
    for (const v of Object.values(m)) {
      if (!(v instanceof THREE.Texture)) continue;
      (v.image as { close?: () => void } | null)?.close?.();
      v.dispose();
    }
    m.dispose();
  };
  for (const { mesh, lit } of p.held) {
    mesh.geometry.dispose();
    (mesh as THREE.SkinnedMesh).skeleton?.dispose();
    [lit].flat().forEach(drop);
  }
  for (const w of p.wires) {
    w.geometry.dispose();
    (w.material as THREE.Material).dispose();
  }
}

export function parseGlb(glb: ArrayBuffer): Promise<GLTF> {
  const loader = new GLTFLoader();
  // an image bitmap is lost with the web view's graphics process, and its model comes back black: an image element is read again
  loader.register((parser) => {
    parser.textureLoader = new THREE.TextureLoader(parser.options.manager);
    return { name: "PIPELINE_kept_images" };
  });
  return new Promise((res, rej) => loader.parse(glb.slice(0), "", res, (e) => rej(e)));
}
