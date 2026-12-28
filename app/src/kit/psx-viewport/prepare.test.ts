import { expect, test } from "bun:test";
import * as THREE from "three";
import type { GLTF } from "three/examples/jsm/loaders/GLTFLoader.js";
import { prepareModel } from "./prepare";

const mesh = (width: number) => {
  const map = new THREE.Texture({ width, height: width } as unknown as HTMLImageElement);
  return new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshStandardMaterial({ map }));
};

test("a file with inside parts after the skin (D61): the texture size is the skin's, the triangles are all of them", () => {
  const scene = new THREE.Group().add(mesh(512), mesh(16), mesh(16));
  const p = prepareModel({ scene, parser: { json: { materials: [{}] } } } as unknown as GLTF);
  expect([p.textureSize, p.triangles, p.held.length, p.wires.length]).toEqual([512, 36, 3, 3]);
});
