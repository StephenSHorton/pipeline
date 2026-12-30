// What is under a model's skin (docs/decisions.md D61, D64, D77). `inside_meshes` in stages/edit/pack.py says the `region` of every
// mesh it adds: `inside_...` the parts, `skin_...` and `cap_...` the pieces a game shows once a limb comes off, never shown here.
// The skin says none, whatever its own name is.
import * as THREE from "three";
import type { Front } from "../../api/contract";
import { halfSkin } from "./cut";

/** The skin (as always), the skin of one side with the parts under it, or the parts alone. */
export type InsideView = "skin" | "half" | "inside";

export type Inside = {
  /** Show the model so from now on. The first Half cuts the skin. */
  show(view: InsideView): void;
};

type Roles = { skin: THREE.Mesh[]; inside: THREE.Mesh[]; pieces: THREE.Mesh[] };

const boxOf = (meshes: THREE.Mesh[]) => {
  const box = new THREE.Box3();
  for (const m of meshes) box.union(new THREE.Box3().setFromBufferAttribute(m.geometry.attributes.position as THREE.BufferAttribute));
  return box;
};

/**
 * The meshes of a file that has a whole skin and parts under it; null for any other. What an edit session presents half
 * open, taken apart or without its skin (D61, D64) is a picture already: it is shown as it is.
 */
export function rolesIn(model: THREE.Object3D): Roles | null {
  const r: Roles = { skin: [], inside: [], pieces: [] };
  model.traverse((o) => {
    const m = o as THREE.Mesh;
    if (m.isMesh) r[!("region" in m.userData) ? "skin" : m.name.startsWith("inside_") ? "inside" : "pieces"].push(m);
  });
  if (!r.skin.length || !r.inside.length) return null;
  // half a skin ends at the middle of its parts
  const [skin, inside] = [boxOf(r.skin), boxOf(r.inside)];
  const slack = inside.getSize(new THREE.Vector3()).multiplyScalar(0.1);
  return skin.expandByVector(slack).containsBox(inside) ? r : null;
}

/** `hold` makes a mesh one of the model's own (its material kept, its wireframe made). */
export function insideOf({ skin, inside }: Roles, front: Front | undefined, hold: (m: THREE.Mesh) => void): Inside {
  let half: THREE.Mesh[] | null = null;
  // by the time of the cut a stage may have put its grey or its normals on the skin
  const own = skin.map((m) => m.material);
  const cut = () =>
    skin.flatMap((m, i) => {
      const g = halfSkin(m.geometry, front);
      if (!g) return [];
      const lit = own[i]!;
      const both = [lit].flat().some((x) => x.side === THREE.DoubleSide);
      return [like(m, g, lit), ...(both ? [] : [like(m, turnedIn(g), dark(lit))])].map((x) => {
        hold(x);
        m.parent!.add(x);
        return x;
      });
    });
  return {
    show(view) {
      if (view === "half") half ??= cut();
      for (const m of skin) m.visible = view === "skin";
      for (const m of half ?? []) m.visible = view === "half";
      for (const m of inside) m.visible = view !== "skin";
    },
  };
}

/** A mesh where `m` is, on the same bones. */
function like(m: THREE.Mesh, g: THREE.BufferGeometry, material: THREE.Material | THREE.Material[]): THREE.Mesh {
  const from = m as THREE.SkinnedMesh;
  const out = from.isSkinnedMesh ? new THREE.SkinnedMesh(g, material) : new THREE.Mesh(g, material);
  if (from.isSkinnedMesh) (out as THREE.SkinnedMesh).bind(from.skeleton, from.bindMatrix);
  out.position.copy(m.position);
  out.quaternion.copy(m.quaternion);
  out.scale.copy(m.scale);
  return out;
}

/** The same surface seen from behind: without it the far half would be nothing but its outline (`back_side` in stages/edit/pack.py). */
function turnedIn(g: THREE.BufferGeometry): THREE.BufferGeometry {
  const out = g.clone();
  out.setIndex(Array.from({ length: g.attributes.position!.count }, (_, i) => i - (i % 3) + 2 - (i % 3)));
  const n = out.attributes.normal;
  if (n) for (let i = 0; i < n.count; i++) n.setXYZ(i, -n.getX(i), -n.getY(i), -n.getZ(i));
  out.deleteAttribute("tangent");
  return out;
}

function dark(lit: THREE.Material | THREE.Material[]): THREE.Material {
  const { map } = [lit].flat()[0] as THREE.MeshStandardMaterial;
  return new THREE.MeshStandardMaterial({ color: new THREE.Color(0.12, 0.12, 0.12), map: map ?? null, metalness: 0, roughness: 1 });
}
