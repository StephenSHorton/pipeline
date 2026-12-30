// Heat, marks, the brush's ring and the wireframe as part of the skin's own lit material (docs/decisions.md D79): the
// colour is put in before the light, so a painted place is shaded like the rest of the model. With nothing of it on, the
// material is three.js's own program again. The rules are rules.ts's; the pictures of stages/edit/explain.py follow them.
import * as THREE from "three";
import { tokens } from "../../dither";
import { REST, TRIANGLE } from "./skin";
import { BAYER, COLOURS } from "./rules";

const colour = (hex: string) => ({ value: new THREE.Color(hex) });

export const paintUniforms = () => ({
  xpHot: { value: false },
  xpHeat: { value: null as THREE.Texture | null },
  xpTriangles: { value: 0 },
  /** The two rows, how far between them, and the start of the scale. */
  xpRows: { value: new THREE.Vector4() },
  xpSigned: { value: false },
  xpMarked: { value: false },
  xpHead: { value: null as THREE.Texture | null },
  xpList: { value: null as THREE.Texture | null },
  xpSpots: { value: null as THREE.Texture | null },
  /** Rest space; no radius: no ring. */
  xpRing: { value: new THREE.Vector4(0, 0, 0, 0) },
  xpWire: { value: false },
  xpGrey: colour(COLOURS.grey),
  xpWarm0: colour(COLOURS.warm[0]),
  xpWarm1: colour(COLOURS.warm[1]),
  xpCold0: colour(COLOURS.cold[0]),
  xpCold1: colour(COLOURS.cold[1]),
  xpAgent: colour(COLOURS.agent),
  xpPerson: colour(COLOURS.person),
  xpLine: colour(tokens.deep),
});
export type PaintUniforms = ReturnType<typeof paintUniforms>;

/** What a painted place gives of its own colour, in no light at all: a belly's shadow hides no red. */
const GLOW = 0.3;
/** The grey skin's own: a belly seen from below keeps its shape. */
const SHAPE = 0.18;
/** What is left of the skin between a mark's dots or stripes. */
const GROUND = 0.4;

const VERTEX = /* glsl */ `
attribute vec3 ${REST};
attribute float ${TRIANGLE};
varying highp vec3 vXpRest;
varying highp vec3 vXpCorner;
flat varying highp float vXpTriangle;
void main() {
	vXpRest = ${REST};
	vXpTriangle = ${TRIANGLE};
	int xpCorner = gl_VertexID % 3;
	vXpCorner = vec3( xpCorner == 0, xpCorner == 1, xpCorner == 2 );`;

const PARS = /* glsl */ `
varying highp vec3 vXpRest;
varying highp vec3 vXpCorner;
flat varying highp float vXpTriangle;
uniform bool xpHot, xpSigned, xpMarked, xpWire;
uniform highp sampler2D xpHeat, xpHead, xpList, xpSpots;
uniform highp int xpTriangles;
uniform highp vec4 xpRows, xpRing;
uniform vec3 xpGrey, xpWarm0, xpWarm1, xpCold0, xpCold1, xpAgent, xpPerson, xpLine;
const float XP_BAYER[ 16 ] = float[ 16 ]( ${BAYER.map((b) => b.toFixed(5)).join(", ")} );
highp vec4 xpAt( highp sampler2D t, int i ) {
	int w = textureSize( t, 0 ).x;
	return texelFetch( t, ivec2( i % w, i / w ), 0 );
}
float xpValue( int row, int triangle ) {
	float b = xpAt( xpHeat, row * xpTriangles + triangle ).r * 255.0;
	return xpSigned ? ( b - 128.0 ) / 127.0 : b / 255.0;
}
void main() {
	bool xpOver = false;
	float xpGlow = 0.0;`;

const COLOUR = /* glsl */ `
#include <color_fragment>
{
	int triangle = int( vXpTriangle + 0.5 );
	ivec2 px = ivec2( gl_FragCoord.xy );
	float dots = XP_BAYER[ ( px.y & 3 ) * 4 + ( px.x & 3 ) ];
	if ( xpHot ) {
		xpOver = true;
		diffuseColor.rgb = xpGrey;
		xpGlow = ${SHAPE};
		float a = xpValue( int( xpRows.x ), triangle );
		float b = xpValue( int( xpRows.y ), triangle );
		// from pulled to pushed is a jump, not a way through nothing
		float x = a * b < 0.0 ? ( xpRows.z < 0.5 ? a : b ) : mix( a, b, xpRows.z );
		float s = ( abs( x ) - xpRows.w ) / ( 1.0 - xpRows.w );
		// under half strength one colour, over it the other
		if ( s >= 0.0 && dots < min( 1.0, 0.25 + 0.75 * max( s, 0.0625 ) ) )
			diffuseColor.rgb = x > 0.0 ? ( s < 0.5 ? xpWarm0 : xpWarm1 ) : ( s < 0.5 ? xpCold0 : xpCold1 ), xpGlow = ${GLOW};
	}
	if ( xpWire ) {
		vec3 near = vXpCorner / fwidth( vXpCorner );
		if ( min( near.x, min( near.y, near.z ) ) < 0.6 ) {
			xpOver = true;
			xpGlow = 0.0;
			diffuseColor.rgb = xpLine;
		}
	}
	if ( xpMarked ) {
		ivec2 head = ivec2( xpAt( xpHead, triangle ).rg );
		vec2 e = vec2( 0.0 ), whole = vec2( 0.0 );
		for ( int i = 0; i < head.y; i ++ ) {
			int k = int( xpAt( xpList, head.x + i ).r );
			vec4 spot = xpAt( xpSpots, k * 2 );
			vec4 how = xpAt( xpSpots, k * 2 + 1 );
			float d = clamp( ( 1.0 - distance( vXpRest, spot.xyz ) / spot.w ) / 0.4, 0.0, 1.0 );
			vec2 at = how.x < 0.5 ? vec2( d, 0.0 ) : vec2( 0.0, d );
			whole = max( whole, at );
			e = max( e, at * how.y );
		}
		// over heat a mark is a rim, dotted or drawn through: what it points at stays to be seen
		if ( xpHot ) e = step( 0.001, whole ) * step( whole, max( vec2( 0.5 ), 3.0 * fwidth( whole ) ) ) * e / max( whole, 0.001 );
		// a darker ground, so that yellow reads on a pale skin as well as on a dark one
		if ( dots < max( e.x, e.y ) ) {
			xpGlow *= ${GROUND};
			diffuseColor.rgb *= ${GROUND};
		}
		if ( dots < 0.6 * e.x ) {
			xpOver = true;
			xpGlow = ${GLOW};
			diffuseColor.rgb = xpAgent;
		}
		if ( ( xpHot || ( px.x + px.y ) % 6 < 3 ) && dots < e.y ) {
			xpOver = true;
			xpGlow = ${GLOW};
			diffuseColor.rgb = xpPerson;
		}
	}
	if ( xpRing.w > 0.0 ) {
		float d = distance( vXpRest, xpRing.xyz ) - xpRing.w;
		if ( abs( d ) < 0.8 * fwidth( d ) ) {
			xpOver = true;
			xpGlow = ${GLOW};
			diffuseColor.rgb = xpPerson;
		}
	}
}`;

/** Every place in the shaders the patch takes hold of; a test looks for them in the three.js there is. */
export const HOLDS = { vertex: ["void main() {"], fragment: ["void main() {", "#include <color_fragment>", "#include <metalnessmap_fragment>", "#include <emissivemap_fragment>"] };

/** Let a skin's material take paint. The answer turns it on and off: off is the material as it was. */
export function takePaint(materials: Iterable<THREE.Material>, uniforms: PaintUniforms): (on: boolean) => void {
  let now = false;
  const all = [...materials];
  for (const m of all) {
    const [before, key] = [m.onBeforeCompile, m.customProgramCacheKey.bind(m)];
    const was = key();
    m.onBeforeCompile = (s, r) => {
      before.call(m, s, r);
      // also when off: three.js keeps the uniforms of the program it made last for the one it goes back to
      Object.assign(s.uniforms, uniforms);
      if (!now) return;
      s.vertexShader = s.vertexShader.replace("void main() {", VERTEX);
      s.fragmentShader = s.fragmentShader
        .replace("void main() {", PARS)
        .replace("#include <color_fragment>", COLOUR)
        // paint is not metal, and of the model's own light keeps only what makes it read in the shade
        .replace("#include <metalnessmap_fragment>", "#include <metalnessmap_fragment>\nif ( xpOver ) { metalnessFactor = 0.0; roughnessFactor = 0.9; }")
        .replace("#include <emissivemap_fragment>", "#include <emissivemap_fragment>\nif ( xpOver ) totalEmissiveRadiance = diffuseColor.rgb * xpGlow;");
    };
    m.customProgramCacheKey = () => (now ? `${was} painted` : was);
    m.needsUpdate = true;
  }
  return (on) => {
    if (on === now) return;
    now = on;
    for (const m of all) m.needsUpdate = true;
  };
}
