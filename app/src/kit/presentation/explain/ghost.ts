// The before over the now (docs/decisions.md D79): its outline as whole pixels, and a thin dither where it stood and the
// now does not. Worked out on the picture, not on the models: nothing of the two can fight for depth.
import * as THREE from "three";
import { FullScreenQuad } from "three/examples/jsm/postprocessing/Pass.js";
import { tokens } from "../../dither";
import type { Rect } from "../../twin-view/camera";
import { BAYER } from "./rules";

const SHADER = /* glsl */ `
precision highp float;
precision highp int;
uniform sampler2D before, now, depth;
uniform vec3 line;
uniform vec2 corner;
uniform vec2 range;
uniform float step_;
const float XP_BAYER[ 16 ] = float[ 16 ]( ${BAYER.map((b) => b.toFixed(5)).join(", ")} );
ivec2 last;
bool there( sampler2D t, ivec2 p ) { return texelFetch( t, clamp( p, ivec2( 0 ), last ), 0 ).a > 0.5; }
float away( ivec2 p ) {
	float z = texelFetch( depth, clamp( p, ivec2( 0 ), last ), 0 ).r * 2.0 - 1.0;
	return 2.0 * range.x * range.y / ( range.y + range.x - z * ( range.y - range.x ) );
}
void main() {
	last = textureSize( before, 0 ) - 1;
	ivec2 p = ivec2( gl_FragCoord.xy - corner );
	if ( ! there( before, p ) ) discard;
	bool edge = false;
	float z = away( p );
	for ( int i = 0; i < 4; i ++ ) {
		ivec2 q = p + ivec2( i == 0 ? 1 : i == 1 ? -1 : 0, i == 2 ? 1 : i == 3 ? -1 : 0 );
		// its own edge, and a leg's before its belly
		edge = edge || ! there( before, q ) || away( q ) - z > step_;
	}
	bool thin = ! there( now, p ) && XP_BAYER[ ( p.y & 3 ) * 4 + ( p.x & 3 ) ] < 0.25;
	if ( ! edge && ! thin ) discard;
	gl_FragColor = vec4( line, 1.0 );
	#include <colorspace_fragment>
}`;

export class Ghost {
  private before = target(true);
  private now = target(false);
  private flat = new THREE.MeshBasicMaterial({ color: 0xffffff, side: THREE.DoubleSide });
  private quad = new FullScreenQuad(
    new THREE.ShaderMaterial({
      uniforms: {
        before: { value: this.before.texture },
        now: { value: this.now.texture },
        depth: { value: this.before.depthTexture },
        line: { value: new THREE.Color(tokens.ink) },
        corner: { value: new THREE.Vector2() },
        range: { value: new THREE.Vector2() },
        step_: { value: 0 },
      },
      vertexShader: "void main() { gl_Position = vec4( position.xy, 0.0, 1.0 ); }",
      fragmentShader: SHADER,
      depthTest: false,
      depthWrite: false,
    }),
  );

  /** Over what stands in the tile `r`, seen by `camera`, already drawn. `size`: the model's. Leaves the renderer on the page. */
  draw(renderer: THREE.WebGLRenderer, camera: THREE.PerspectiveCamera, r: Rect, before: THREE.Object3D, now: THREE.Object3D, size: number) {
    const k = renderer.getPixelRatio();
    // the pixels the tile covers on the canvas, as the renderer rounds them
    const [x, y, w, h] = [Math.round(r.x * k), Math.round(r.y * k), Math.max(1, Math.round(r.w * k)), Math.max(1, Math.round(r.h * k))];
    renderer.setScissorTest(false);
    for (const [t, model] of [[this.before, before], [this.now, now]] as const) {
      t.setSize(w, h);
      t.viewport.set(0, 0, w, h);
      renderer.setRenderTarget(t);
      renderer.clear();
      this.scene.overrideMaterial = this.flat;
      // drawn where it stands, without its scene's floor and lights
      this.scene.children = [model];
      renderer.render(this.scene, camera);
      this.scene.children = [];
    }
    renderer.setRenderTarget(null);
    renderer.setScissorTest(true);
    const u = (this.quad.material as THREE.ShaderMaterial).uniforms;
    u.corner!.value.set(x, y);
    u.range!.value.set(camera.near, camera.far);
    u.step_!.value = size * 0.06;
    // over the tile, not instead of it
    const clears = renderer.autoClear;
    renderer.autoClear = false;
    this.quad.render(renderer);
    renderer.autoClear = clears;
  }
  private scene = Object.assign(new THREE.Scene(), { matrixWorldAutoUpdate: false });

  dispose() {
    for (const t of [this.before, this.now]) {
      t.depthTexture?.dispose();
      t.dispose();
    }
    this.flat.dispose();
    (this.quad.material as THREE.Material).dispose();
    this.quad.dispose();
  }
}

function target(deep: boolean): THREE.WebGLRenderTarget {
  const t = new THREE.WebGLRenderTarget(1, 1, { minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter, generateMipmaps: false });
  if (deep) t.depthTexture = new THREE.DepthTexture(1, 1, THREE.UnsignedIntType);
  return t;
}
