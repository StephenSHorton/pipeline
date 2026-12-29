// The studio that metal reflects (D65). Metal has no colour of its own under a lamp, only what it mirrors, and the
// viewers' scenes hold nothing but the model. So a metal texel mirrors a small made-up room: a floor and a ceiling with a
// dark line between them, a wide panel round the key light, and two tall strips, on the key's side and across from it,
// so that upright faces have something to show too. The room is worked out in the
// shader from the scene's own lights (no picture, no environment map), so it dims, warms and turns with them in every
// viewer. Its light is multiplied by the texel's metalness and it is only put in a material that has any: everything else
// keeps three.js's own shader. The edit worker's pictures draw the same room (stages/edit/studio.py): change both.
import type * as THREE from "three";

/** The room's sizes and strengths. stages/edit/tests/test_metal.py checks the worker's are the same. */
export const STUDIO = {
  room: 2.2, // floor and ceiling, times the fill light
  bounce: 0.05, // the least their light is, times the key light: a lamp lights its room, however dim the fill (lantern)
  line: 0.3, // what is left of them at the dark line
  panel: 0.95, // the wide panel, times the key light
  panelEdge: 0.72, // the cosine where the wide panel ends
  strip: 0.55, // the tall strip on the key's side, times a third of the key light and the fill
  across: 0.4, // the one across from it
  stripEdge: 0.86, // the cosine, round the model, where a strip ends
  grey: 0.6, // how far the fill's colour goes to grey: a room is not as blue as the sky
};

const f = (x: number) => x.toFixed(4);

const PARS = /* glsl */ `
#include <lights_pars_begin>
float studioPanel( const in float c, const in float edge, const in float rough ) {
	float soft = 0.03 + 0.5 * rough * rough;
	return smoothstep( edge - soft, edge + soft, c );
}
vec3 studio( const in vec3 dir, const in vec3 up, const in vec3 toKey, const in vec3 key, const in vec3 sky, const in vec3 ground, const in float rough ) {
	float h = dot( dir, up );
	float soft = 0.06 + 0.9 * rough * rough;
	vec3 light = max( mix( ground, sky, smoothstep( - soft, soft, h ) ), key * ${f(STUDIO.bounce)} ) * ${f(STUDIO.room)};
	light *= mix( mix( ${f(STUDIO.line)}, 1.0, rough * rough ), 1.0, smoothstep( 0.0, 0.45, abs( h ) ) );
	light += key * ${f(STUDIO.panel)} * studioPanel( dot( dir, toKey ), ${f(STUDIO.panelEdge)}, rough );
	vec3 side = toKey - up * dot( toKey, up );
	float c = dot( dir - up * h, side ) / max( length( dir - up * h ) * length( side ), 0.001 );
	float strips = ${f(STUDIO.strip)} * studioPanel( c, ${f(STUDIO.stripEdge)}, rough ) + ${f(STUDIO.across)} * studioPanel( - c, ${f(STUDIO.stripEdge)}, rough );
	light += ( key / 3.0 + sky ) * strips * smoothstep( - 0.9, - 0.1, h ) * smoothstep( 0.0, 0.2, length( side ) );
	return light * RECIPROCAL_PI;
}`;

const REFLECT = /* glsl */ `
#include <aomap_fragment>
#if NUM_HEMI_LIGHTS > 0
if ( metalnessFactor > 0.0 ) {
	vec3 studioUp = hemisphereLights[ 0 ].direction;
	vec3 studioKey = vec3( 0.0 );
	vec3 studioToKey = studioUp;
	#if NUM_DIR_LIGHTS > 0
		studioKey = directionalLights[ 0 ].color;
		studioToKey = directionalLights[ 0 ].direction;
	#elif NUM_POINT_LIGHTS > 0
		IncidentLight studioLamp;
		getPointLightInfo( pointLights[ 0 ], geometryPosition, studioLamp );
		studioKey = studioLamp.color;
		studioToKey = studioLamp.direction;
	#endif
	float studioFacing = saturate( dot( geometryNormal, geometryViewDir ) );
	vec3 studioF0 = diffuseColor.rgb;
	vec3 studioF = studioF0 + ( max( vec3( 1.0 - roughnessFactor ), studioF0 ) - studioF0 ) * pow( 1.0 - studioFacing, 5.0 );
	vec3 studioSky = mix( hemisphereLights[ 0 ].skyColor, vec3( luminance( hemisphereLights[ 0 ].skyColor ) ), ${f(STUDIO.grey)} );
	vec3 studioLight = studio( reflect( - geometryViewDir, geometryNormal ), studioUp, studioToKey, studioKey, studioSky, hemisphereLights[ 0 ].groundColor, roughnessFactor );
	#ifdef USE_AOMAP
		studioLight *= ambientOcclusion;
	#endif
	reflectedLight.indirectSpecular += studioLight * studioF * metalnessFactor;
}
#endif`;

/** Let a material's metal reflect the studio. One with no metal is left as it is: false. */
export function reflectStudio(m: THREE.MeshStandardMaterial): boolean {
  if (!m.isMeshStandardMaterial || !(m.metalness > 0)) return false;
  m.onBeforeCompile = (s) => {
    s.fragmentShader = s.fragmentShader.replace("#include <lights_pars_begin>", PARS).replace("#include <aomap_fragment>", REFLECT);
  };
  m.customProgramCacheKey = () => "studio";
  m.needsUpdate = true;
  return true;
}
