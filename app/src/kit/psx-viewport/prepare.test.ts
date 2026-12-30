import { expect, test } from "bun:test";
import * as THREE from "three";
import type { GLTF } from "three/examples/jsm/loaders/GLTFLoader.js";
import { prepareModel } from "./prepare";

const mesh = (width: number) => {
  const map = new THREE.Texture({ width, height: width } as unknown as HTMLImageElement);
  return new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshStandardMaterial({ map }));
};

test("a file with inside parts after the skin (D61): the texture size and the triangles are the skin's (D77)", () => {
  const [bone, flesh] = ["bone", "flesh"].map((m) => Object.assign(mesh(16), { name: `inside_body_${m}` }));
  const scene = new THREE.Group().add(mesh(512), bone!, flesh!);
  const p = prepareModel({ scene, parser: { json: { materials: [{}] } } } as unknown as GLTF);
  expect([p.textureSize, p.triangles, p.held.length, p.wires.length]).toEqual([512, 12, 3, 3]);
});

test("only a material with metal reflects the studio (D65): any other keeps three.js's own shader", () => {
  const [tin, coat] = [mesh(16), mesh(16)];
  (tin.material as THREE.MeshStandardMaterial).metalness = 1;
  const untouched = coat.material.onBeforeCompile;
  const p = prepareModel({ scene: new THREE.Group().add(tin, coat), parser: { json: { materials: [{}] } } } as unknown as GLTF);
  expect(p.held.map((h) => (h.mesh.material as THREE.Material).onBeforeCompile === untouched)).toEqual([false, true]);
  expect((coat.material as THREE.Material).customProgramCacheKey()).not.toBe((tin.material as THREE.Material).customProgramCacheKey());
  const s = { fragmentShader: THREE.ShaderLib.physical.fragmentShader };
  (tin.material as THREE.Material).onBeforeCompile(s as never, null as never);
  // both of its places are still in this three.js
  expect([s.fragmentShader.includes("vec3 studio("), s.fragmentShader.includes("studioLight * studioF")]).toEqual([true, true]);
});
