// Lines over a model, some pixels wide on a dark edge so they read on any skin, always in front (docs/decisions.md D79).
import * as THREE from "three";
import { LineMaterial } from "three/examples/jsm/lines/LineMaterial.js";
import { LineSegments2 } from "three/examples/jsm/lines/LineSegments2.js";
import { LineSegmentsGeometry } from "three/examples/jsm/lines/LineSegmentsGeometry.js";
import { tokens } from "../../dither";

const over = { depthTest: false, depthWrite: false, transparent: true } as const;

/** A fixed number of lines and of square dots, moved in place: a new buffer a frame would pile up. */
export class Lines {
  readonly group = new THREE.Group();
  private at: THREE.InterleavedBuffer | null = null;
  private spots: THREE.BufferAttribute | null = null;
  private free: { dispose(): void }[] = [];

  constructor(lines: number, dots: number, look: { colour: string; dot?: string; wide: number; dotWide: number }) {
    if (lines) {
      const g = new LineSegmentsGeometry();
      g.setPositions(new Float32Array(lines * 6));
      this.at = (g.attributes.instanceStart as THREE.InterleavedBufferAttribute).data;
      this.free.push(g);
      [[tokens.deep, look.wide + 2], [look.colour, look.wide]].forEach(([color, linewidth], i) => {
        const m = new LineMaterial({ color: new THREE.Color(color as string).getHex(), linewidth: linewidth as number, ...over });
        this.add(new LineSegments2(g, m), m, i);
      });
    }
    if (dots) {
      const g = new THREE.BufferGeometry();
      this.spots = new THREE.BufferAttribute(new Float32Array(dots * 3), 3);
      g.setAttribute("position", this.spots);
      this.free.push(g);
      [[tokens.deep, look.dotWide + 2], [look.dot ?? look.colour, look.dotWide]].forEach(([color, size], i) => {
        const m = new THREE.PointsMaterial({ color: color as string, size: size as number, sizeAttenuation: false, ...over });
        this.add(new THREE.Points(g, m), m, 2 + i);
      });
    }
  }

  private add(o: THREE.Object3D, m: THREE.Material, order: number) {
    o.frustumCulled = false;
    o.renderOrder = 10 + order;
    this.free.push(m);
    this.group.add(o);
  }

  line(i: number, a: THREE.Vector3, b: THREE.Vector3) {
    a.toArray(this.at!.array, i * 6);
    b.toArray(this.at!.array, i * 6 + 3);
    this.at!.needsUpdate = true;
  }
  dot(i: number, p: THREE.Vector3) {
    p.toArray(this.spots!.array, i * 3);
    this.spots!.needsUpdate = true;
  }

  dispose() {
    this.group.removeFromParent();
    for (const f of this.free) f.dispose();
  }
}
