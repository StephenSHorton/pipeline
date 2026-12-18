//! Bake a dense mesh's detail onto a low-poly cut that already has UVs and normals.
//!
//! [`bake`] makes a tangent-space normal map, a ray-traced ambient occlusion map and a base colour map,
//! and writes a GLB holding the cut *exactly as it was read* plus `TANGENT` and the maps. The tangents in
//! the file are the ones the bake used, so nothing between the two can drift.
//!
//! Conventions: glTF's. Y up in the file, green up in the normal map, MikkTSpace tangents.
//!
//! How a texel finds its point on the dense mesh, the fallback to the nearest point and the ambient
//! occlusion rays are ported from Hullyeah (<https://github.com/wrong-nebula/hullyeah>, commit
//! `da43dee`, MIT; see `NOTICE`). What is new: the cut's own normals, MikkTSpace, the ray distance as a
//! setting with a report, relief strength, and texels that several triangles read.

mod glb;
pub(crate) mod lines;
pub mod mikktspace;
pub(crate) mod png;
mod surface;
#[cfg(test)]
mod tests;

use crate::math::Vec3;
use crate::render::encode_png_rgb;
use glb::{Dense, LowCut, OutputMaps};
use serde::Serialize;
use smallvec::SmallVec;
use std::f64::consts::TAU;
use surface::{unit, Spot, Surface};

pub use glb::StatedPbr;
pub use lines::PaintedMesh;

/// What to store in a texel that several triangles read.
///
/// With nearest filtering a pixel near a triangle's edge can read a texel whose centre is on the
/// triangle next door. A flat-shaded cut turns its tangent frame sharply at that edge, so the pixel
/// decodes the value in the wrong frame and shows up as a dot.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum EdgeTexels {
    /// What the triangle under the texel's centre wants, exactly. Edges show as dashed lines.
    Own,
    /// The average of what each triangle wants there, weighted by how much of its surface reads it.
    /// The worst dots get weaker, but more of the edge is slightly off.
    #[default]
    Share,
}

/// Which of the dense surfaces on a texel's ray counts, among those that face the same way as the cut.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Layer {
    /// The one closest to the cut. The right one where thin layers lie over each other, because the cut
    /// follows one of them and the ray starts beyond the next.
    #[default]
    Closest,
    /// The first one met from outside, whatever it faces, as Hullyeah does. One that faces away ends
    /// the search.
    Outermost,
}

/// Which of a texel's samples make its colour.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum ColorPick {
    /// All of them, averaged as light. Smooth, but small marks such as an eye wash out.
    Average,
    /// The one in the middle. Speckled paint stays crisp, but a stray fleck can fill a texel.
    Middle,
    /// The one in the middle, unless few of the others look like it: then the one most like the rest.
    /// Always a colour the paint really has, so edges stay crisp, and a stray fleck cannot fill a texel.
    #[default]
    Typical,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum ColorSource {
    /// From the dense mesh, or the cut's own texture when the dense mesh has no colour.
    #[default]
    High,
    /// Keep the cut's own base colour texture, byte for byte.
    Low,
}

/// Every look and quality choice of a bake. Lengths are in the file's units (metres).
#[derive(Clone, Debug)]
pub struct BakeOptions {
    /// Map width and height in texels.
    pub size: u32,
    /// How far in front of and behind the cut to look for the dense surface.
    pub ray: f64,
    /// 0 keeps the cut's own shading, 1 is the dense mesh's full normal.
    pub relief: f64,
    pub ao_rays: u32,
    /// How far an occluder can be. Default: 40% of the cut's diagonal.
    pub ao_radius: Option<f64>,
    /// How far above the surface occlusion rays start. Default: 0.4% of the cut's diagonal.
    pub ao_bias: Option<f64>,
    /// Bits kept per colour channel, 1 to 8.
    pub color_bits: u32,
    /// Report a texel whose ray hit is this much further than the nearest surface. Default: half of `ray`.
    pub far: Option<f64>,
    /// How many texels to grow the maps past the charts. Default: the whole image.
    pub padding: Option<u32>,
    pub edge: EdgeTexels,
    pub layer: Layer,
    /// Points per texel side to look from, 1 to 8. The normals, colours and occlusion found are averaged,
    /// so a fleck or a pit smaller than a texel cannot fill it. 1 reads the texel's middle only.
    pub samples: u32,
    pub color_pick: ColorPick,
    pub color_from: ColorSource,
    /// Use these instead of what the materials state.
    pub roughness: Option<f64>,
    pub metallic: Option<f64>,
}

impl Default for BakeOptions {
    fn default() -> Self {
        Self {
            size: 256,
            ray: 0.015,
            relief: 0.5,
            ao_rays: 64,
            ao_radius: None,
            ao_bias: None,
            color_bits: 5,
            far: None,
            padding: None,
            edge: EdgeTexels::Share,
            layer: Layer::Closest,
            samples: 4,
            color_pick: ColorPick::Typical,
            color_from: ColorSource::High,
            roughness: None,
            metallic: None,
        }
    }
}

/// Where the texels found their point on the dense mesh, judged at the middle of each texel.
#[derive(Clone, Copy, Debug, Default, Serialize)]
pub struct HitCounts {
    pub texels: usize,
    /// The ray met a surface facing the same way.
    pub hit: usize,
    /// The ray's first surface faces away; the nearest point was used.
    pub fell_back_facing_away: usize,
    /// The ray met nothing; the nearest point was used.
    pub fell_back_no_hit: usize,
    /// Of the fallbacks: the nearest surface faces away too, so the texel keeps the cut's own normal.
    pub no_relief: usize,
    /// Of the hits: more than `far` beyond the nearest surface, so probably another layer.
    pub far: usize,
    /// Hits whose normal is more than 45 degrees from the nearest surface's.
    pub over_45_from_nearest: usize,
    /// Texels where not one sample was a hit within `far` of the nearest surface, so all of them were guesses.
    pub all_samples_guessed: usize,
}

/// What nearest filtering does at triangle edges, weighted by surface area.
#[derive(Clone, Copy, Debug, Default, Serialize)]
pub struct EdgeReport {
    /// Share of the surface that reads a texel owned by another triangle.
    pub reads_neighbour: f64,
    /// Share of the surface shaded more than 10 / 20 degrees off what its own triangle wants.
    pub relief_over_10: f64,
    pub relief_over_20: f64,
    pub full_over_10: f64,
    pub full_over_20: f64,
    /// Root mean square of the same error over the whole surface, in degrees.
    pub relief_rms: f64,
    pub full_rms: f64,
}

#[derive(Clone, Debug, Serialize)]
pub struct BakeReport {
    pub size: u32,
    pub ray: f64,
    pub relief: f64,
    pub ao_rays: u32,
    pub ao_radius: f64,
    pub ao_bias: f64,
    pub color_bits: u32,
    pub far_distance: f64,
    pub edge: EdgeTexels,
    pub layer: Layer,
    pub samples: u32,
    pub color_pick: ColorPick,
    pub low_triangles: usize,
    pub dense_triangles: usize,
    pub dense_vertices_read: usize,
    pub dense_vertices_welded: usize,
    /// Texels whose centre is on a triangle.
    pub centre: HitCounts,
    /// Texels whose centre is just outside a chart but that some triangle still reads.
    pub border: HitCounts,
    /// Texel centres that two triangles both cover: overlapping UVs.
    pub overlapping_texels: usize,
    pub triangles_without_uv_area: usize,
    /// Triangles with no texel centre of their own.
    pub triangles_without_texel: usize,
    pub edges: EdgeReport,
    pub mean_ao: f64,
    pub tangents_invented: usize,
    pub vertices_split: usize,
    /// Where the base colour, roughness and metallic came from.
    pub color_from: &'static str,
    pub roughness: f64,
    pub roughness_from: &'static str,
    pub metallic: f64,
    pub metallic_from: &'static str,
    pub warnings: Vec<String>,
}

pub struct BakeOutput {
    pub glb: Vec<u8>,
    pub base_color_png: Option<Vec<u8>>,
    /// The normal map in the GLB, at the chosen relief.
    pub normal_png: Vec<u8>,
    /// The same map at full relief.
    pub normal_full_png: Vec<u8>,
    pub ao_png: Vec<u8>,
    pub metallic_roughness_png: Option<Vec<u8>>,
    pub report: BakeReport,
}

/// Samples per texel side when working out which triangles read a texel.
const SUB: usize = 8;

/// One triangle that reads a texel.
#[derive(Clone, Copy)]
struct Reader {
    tri: u32,
    samples: u32,
    sum: [f64; 3],
    /// Barycentrics of the texel's centre, when it is inside this triangle.
    centre: Option<[f64; 3]>,
}

impl Reader {
    /// The point of the triangle that stands for this texel.
    fn point(&self) -> [f64; 3] {
        self.centre.unwrap_or_else(|| self.sum.map(|s| s / f64::from(self.samples)))
    }
}

type Readers = SmallVec<[Reader; 2]>;

/// What one triangle wants in a texel: the full normal, the blended one, and how much surface asks.
type Want = ([f64; 3], [f64; 3], f64);

struct Frame {
    p: Vec3,
    /// The cut's shading normal, unit length.
    n: Vec3,
    /// Rows that take a direction into the tangent frame a viewer decodes with.
    into: [Vec3; 3],
    /// The cut's own normal in that frame is `(0, 0, up)`.
    up: f64,
}

#[derive(Clone, Copy, PartialEq)]
enum Found {
    Hit,
    FacingAway,
    NoHit,
}

#[derive(Clone, Copy)]
struct Match {
    p: Vec3,
    n: Vec3,
    spot: Spot,
    found: Found,
    no_relief: bool,
    far: bool,
    over_45: bool,
}

impl Match {
    /// Not a guess: the ray hit, and what it hit is not another layer.
    fn sure(&self) -> bool {
        self.found == Found::Hit && !self.far
    }
}

/// What one triangle finds in one texel.
struct Seen {
    /// At the middle.
    centre: Match,
    /// The samples that count: the sure ones, or all of them when none is sure.
    used: SmallVec<[Match; 16]>,
    /// Their mean normal.
    n: Vec3,
}

impl Seen {
    fn look(surface: &Surface, low: &LowCut, cover: &Coverage, r: &Reader, at: [usize; 2], o: &BakeOptions, far: f64) -> Self {
        let tri = r.tri as usize;
        let look = |w: [f64; 3]| {
            let f = frame(low, tri, w);
            find(surface, f.p, f.n, o.ray, far, o.layer)
        };
        let centre = look(r.point());
        let mut used: SmallVec<[Match; 16]> = SmallVec::new();
        if o.samples > 1 {
            let k = o.samples as usize;
            let step = |i: usize| (i as f64 + 0.5) / k as f64;
            for i in 0..k * k {
                let w = cover.bary(low, tri, at[0] as f64 + step(i % k), at[1] as f64 + step(i / k));
                if w.iter().all(|&x| x >= -1e-9) {
                    used.push(look(w));
                }
            }
        }
        if used.is_empty() {
            used.push(centre);
        }
        if used.iter().any(Match::sure) {
            used.retain(|m| m.sure());
        }
        let n = match used[..] {
            [one] => one.n,
            _ => unit(used.iter().fold(Vec3::ZERO, |s, m| s + m.n)).unwrap_or(centre.n),
        };
        Self { centre, used, n }
    }
}

/// The finished values of one texel.
struct Texel {
    at: usize,
    relief: [u8; 3],
    full: [u8; 3],
    color: [u8; 3],
    ao: f64,
    pbr: [f64; 2],
    centre: bool,
    stats: Match,
    guessed: bool,
    /// Surface area that reads the texel, and of that: through another triangle, then off by
    /// angle, then the squared angles.
    area: [f64; 8],
}

/// Bake `high` onto `low`. Both are GLB files in the same placed frame.
pub fn bake(low: &[u8], high: &[u8], opts: &BakeOptions) -> Result<BakeOutput, String> {
    check(opts)?;
    let low = LowCut::read(low).map_err(|e| format!("low cut: {e}"))?;
    let dense = Dense::read(high).map_err(|e| format!("dense mesh: {e}"))?;
    let surface = Surface::build(&dense);
    let mut warnings = [low.warnings.clone(), dense.warnings.clone()].concat();

    let (mut lo, mut hi) = (low.corners[0].p.map(f64::from), low.corners[0].p.map(f64::from));
    for c in &low.corners {
        for k in 0..3 {
            lo[k] = lo[k].min(f64::from(c.p[k]));
            hi[k] = hi[k].max(f64::from(c.p[k]));
        }
    }
    let diagonal = (Vec3::from_array(hi) - Vec3::from_array(lo)).len();
    let ao = AoRays::new(
        opts.ao_rays,
        opts.ao_radius.unwrap_or(diagonal * 0.4),
        opts.ao_bias.unwrap_or(diagonal * 4e-3),
    );
    let far = opts.far.unwrap_or(opts.ray * 0.5);
    let size = opts.size as usize;
    let cover = Coverage::build(&low, size);
    if cover.overlapping > 0 {
        warnings.push(format!("{} texels are claimed by two triangles: the cut's UVs overlap", cover.overlapping));
    }

    let has_color = dense.colors.is_some()
        || dense.materials.iter().any(|m| m.color_image.is_some() || m.base_color != [1.0; 3]);
    let use_dense_color = has_color && opts.color_from == ColorSource::High;
    let pbr = Pbr::resolve(opts, &low, &dense);
    if pbr.value[1] > 0.0 && pbr.from[1] != "--metallic" && !pbr.mapped {
        warnings.push(format!(
            "metallic is {} from {}; many tools write 1 when nothing was measured. Give --metallic to set it",
            pbr.value[1], pbr.from[1]
        ));
    }

    let shade = |at: usize| -> Option<Texel> {
        let readers = &cover.texels[at];
        let own = owner(readers)?;
        // What each triangle that reads this texel wants stored in it, in its own tangent frame.
        let mut seen: SmallVec<[Seen; 2]> = SmallVec::new();
        let wants: SmallVec<[Want; 2]> = readers
            .iter()
            .map(|r| {
                let f = frame(&low, r.tri as usize, r.point());
                let s = Seen::look(&surface, &low, &cover, r, [at % size, at / size], opts, far);
                let dense = f.into.map(|row| row.dot(s.n));
                seen.push(s);
                (blend(dense, 1.0, f.up), blend(dense, opts.relief, f.up), f64::from(r.samples) * cover.density[r.tri as usize])
            })
            .collect();
        let store = |pick: &dyn Fn(usize) -> [f64; 3]| -> [u8; 3] {
            let mut v = pick(own);
            if opts.edge == EdgeTexels::Share && wants.len() > 1 {
                let mut sum = [0.0; 3];
                for (i, w) in wants.iter().enumerate() {
                    let x = pick(i);
                    (0..3).for_each(|k| sum[k] += x[k] * w.2);
                }
                v = normalized(sum).unwrap_or(v);
            }
            v.map(|c| ((c * 0.5 + 0.5) * 255.0).round().clamp(0.0, 255.0) as u8)
        };
        let full = store(&|i| wants[i].0);
        let relief = store(&|i| wants[i].1);
        let mut area = [0.0; 8];
        for (i, w) in wants.iter().enumerate() {
            area[0] += w.2;
            if i != own {
                area[1] += w.2;
            }
            if wants.len() > 1 {
                for (k, stored, ideal) in [(0, relief, w.1), (1, full, w.0)] {
                    let off = degrees(decode(stored), ideal);
                    area[2 + 2 * k] += if off > 10.0 { w.2 } else { 0.0 };
                    area[3 + 2 * k] += if off > 20.0 { w.2 } else { 0.0 };
                    area[6 + k] += w.2 * off * off;
                }
            }
        }
        let s = seen.swap_remove(own);
        Some(Texel {
            at,
            relief,
            full,
            color: match opts.color_pick {
                _ if !use_dense_color => [0; 3],
                ColorPick::Average => dense.mean_color(&s.used, opts.color_bits),
                ColorPick::Middle => dense.color(s.centre.spot, opts.color_bits),
                ColorPick::Typical => dense.typical_color(s.centre.spot, &s.used, opts.color_bits),
            },
            ao: ao.open_share(&surface, &s.used, at % size, at / size),
            pbr: pbr.mean(&dense, &s.used),
            centre: readers[own].centre.is_some(),
            guessed: !s.used[0].sure(),
            stats: s.centre,
            area,
        })
    };
    let texels = in_parallel(size * size, shade);

    let blank = |c: [u8; 3]| -> Vec<u8> { c.repeat(size * size) };
    let (mut normal, mut full, mut color, mut occl, mut mr) =
        (blank([128, 128, 255]), blank([128, 128, 255]), blank([0; 3]), blank([255; 3]), blank([255, 255, 0]));
    let mut filled = vec![false; size * size];
    let (mut centre, mut border) = (HitCounts::default(), HitCounts::default());
    let (mut area, mut ao_sum) = ([0.0; 8], 0.0);
    let byte = |x: f64| (x.clamp(0.0, 1.0) * 255.0).round() as u8;
    for t in &texels {
        let o = t.at * 3;
        normal[o..o + 3].copy_from_slice(&t.relief);
        full[o..o + 3].copy_from_slice(&t.full);
        color[o..o + 3].copy_from_slice(&t.color);
        occl[o..o + 3].fill(byte(t.ao));
        mr[o + 1] = byte(t.pbr[0]);
        mr[o + 2] = byte(t.pbr[1]);
        filled[t.at] = true;
        if t.centre { &mut centre } else { &mut border }.add(&t.stats, t.guessed);
        ao_sum += t.ao;
        (0..8).for_each(|k| area[k] += t.area[k]);
    }
    if texels.is_empty() {
        return Err("the low cut's UVs cover no texels".into());
    }
    pad(&filled, size, opts.padding.unwrap_or(opts.size), &mut [&mut normal, &mut full, &mut color, &mut occl, &mut mr]);

    let png = |rgb: &[u8]| encode_png_rgb(opts.size, opts.size, rgb);
    let (normal_png, normal_full_png, ao_png) = (png(&normal), png(&full), png(&occl));
    let mr_png = pbr.mapped.then(|| png(&mr));
    let (base_color_png, color_from) = if use_dense_color {
        (Some(png(&color)), "dense mesh")
    } else {
        match low.base_color_png.clone() {
            Some(p) => (Some(p), "low cut, unchanged"),
            None => {
                warnings.push("neither mesh has a colour, so there is no base colour map".into());
                (None, "none")
            }
        }
    };
    let share = |k: usize| area[k] / area[0];
    let report = BakeReport {
        size: opts.size,
        ray: opts.ray,
        relief: opts.relief,
        ao_rays: opts.ao_rays,
        ao_radius: ao.radius,
        ao_bias: ao.bias,
        color_bits: opts.color_bits,
        far_distance: far,
        edge: opts.edge,
        layer: opts.layer,
        samples: opts.samples,
        color_pick: opts.color_pick,
        low_triangles: low.corners.len() / 3,
        dense_triangles: dense.tris.len(),
        dense_vertices_read: dense.vertices_read,
        dense_vertices_welded: dense.positions.len(),
        centre,
        border,
        overlapping_texels: cover.overlapping,
        triangles_without_uv_area: cover.no_area,
        triangles_without_texel: cover.no_centre,
        edges: EdgeReport {
            reads_neighbour: share(1),
            relief_over_10: share(2),
            relief_over_20: share(3),
            full_over_10: share(4),
            full_over_20: share(5),
            relief_rms: share(6).sqrt(),
            full_rms: share(7).sqrt(),
        },
        mean_ao: ao_sum / texels.len() as f64,
        tangents_invented: low.tangents_invented,
        vertices_split: low.vertices_split,
        color_from,
        roughness: pbr.value[0],
        roughness_from: pbr.from[0],
        metallic: pbr.value[1],
        metallic_from: pbr.from[1],
        warnings,
    };
    let note = serde_json::json!({
        "normal_map": "tangent space, +Y (green) up, MikkTSpace",
        "relief": opts.relief, "ray": opts.ray, "ao_rays": opts.ao_rays, "ao_radius": ao.radius,
        "color_bits": opts.color_bits, "edge": opts.edge,
        "layer": opts.layer, "samples": opts.samples, "color_pick": opts.color_pick,
    });
    let maps = OutputMaps {
        base_color: base_color_png.as_deref(),
        normal: &normal_png,
        ao: &ao_png,
        metallic_roughness: mr_png.as_deref(),
    };
    let glb = low.write(&maps, if pbr.mapped { [1.0; 2] } else { pbr.value }, &note)?;
    Ok(BakeOutput { glb, base_color_png, normal_png, normal_full_png, ao_png, metallic_roughness_png: mr_png, report })
}

fn check(o: &BakeOptions) -> Result<(), String> {
    let positive = |x: f64| x.is_finite() && x > 0.0;
    let unit_range = |x: f64| (0.0..=1.0).contains(&x);
    if !(16..=4096).contains(&o.size) {
        return Err("--size must be 16 to 4096".into());
    }
    if !positive(o.ray) || o.ao_radius.is_some_and(|x| !positive(x)) {
        return Err("--ray and --ao-radius must be above 0".into());
    }
    if o.ao_bias.into_iter().chain(o.far).any(|x| !x.is_finite() || x < 0.0) {
        return Err("--ao-bias and --far cannot be negative".into());
    }
    if !unit_range(o.relief) || o.roughness.into_iter().chain(o.metallic).any(|x| !unit_range(x)) {
        return Err("--relief, --roughness and --metallic must be 0 to 1".into());
    }
    if !(1..=4096).contains(&o.ao_rays) {
        return Err("--ao-rays must be 1 to 4096".into());
    }
    if !(1..=8).contains(&o.samples) {
        return Err("--samples must be 1 to 8".into());
    }
    if !(1..=8).contains(&o.color_bits) {
        return Err("--colour-bits must be 1 to 8".into());
    }
    Ok(())
}

fn normalized(v: [f64; 3]) -> Option<[f64; 3]> {
    unit(Vec3::from_array(v)).map(Vec3::to_array)
}

/// `unit(s * n + (1 - s) * (0, 0, up))`: the dense normal eased towards the cut's own.
fn blend(n: [f64; 3], s: f64, up: f64) -> [f64; 3] {
    normalized([n[0] * s, n[1] * s, n[2] * s + (1.0 - s) * up]).unwrap_or([0.0, 0.0, 1.0])
}

fn decode(c: [u8; 3]) -> [f64; 3] {
    normalized(c.map(|x| f64::from(x) / 255.0 * 2.0 - 1.0)).unwrap_or([0.0, 0.0, 1.0])
}

fn degrees(a: [f64; 3], b: [f64; 3]) -> f64 {
    Vec3::from_array(a).dot(Vec3::from_array(b)).clamp(-1.0, 1.0).acos().to_degrees()
}

/// The triangle a texel belongs to: the one under its centre, else the one that reads most of it.
fn owner(readers: &Readers) -> Option<usize> {
    readers
        .iter()
        .position(|r| r.centre.is_some())
        .or_else(|| (0..readers.len()).max_by_key(|&i| (readers[i].samples, std::cmp::Reverse(i))))
}

/// The frame a MikkTSpace shader decodes with: normal and tangent interpolated and left as they come,
/// bitangent `w * cross(n, t)`. On a flat-shaded cut it is square and unit length. On a smooth one it is
/// skewed, so the way in is its inverse, not three dot products.
fn frame(low: &LowCut, tri: usize, w: [f64; 3]) -> Frame {
    let c = &low.corners[tri * 3..tri * 3 + 3];
    let mix = |g: &dyn Fn(usize) -> [f32; 3]| {
        (0..3).fold(Vec3::ZERO, |s, k| s + Vec3::from_array(g(k).map(f64::from)) * w[k])
    };
    let p = mix(&|k| c[k].p);
    let mut raw_n = mix(&|k| c[k].n);
    let n = unit(raw_n).unwrap_or_else(|| {
        let q = [0, 1, 2].map(|k| Vec3::from_array(c[k].p.map(f64::from)));
        raw_n = unit((q[1] - q[0]).cross(q[2] - q[0])).unwrap_or(Vec3::Z);
        raw_n
    });
    let mut t = mix(&|k| [c[k].t[0], c[k].t[1], c[k].t[2]]);
    if unit(t).is_none_or(|u| u.cross(n).len() < 1e-3) {
        // The corners' tangents cancel out here, so there is no right answer. Keep it finite.
        let axis = if n.x.abs() < 0.9 { Vec3::X } else { Vec3::Y };
        t = (axis - n * n.dot(axis)).normalized();
    }
    let sign = if (0..3).map(|k| f64::from(c[k].t[3]) * w[k]).sum::<f64>() < 0.0 { -1.0 } else { 1.0 };
    let b = raw_n.cross(t) * sign;
    let k = 1.0 / t.dot(b.cross(raw_n));
    Frame { p, n, into: [b.cross(raw_n) * k, raw_n.cross(t) * k, t.cross(b) * k], up: 1.0 / raw_n.len() }
}

/// Shoot from `ray` outside the cut to `ray` inside it and take the surface that `layer` picks among
/// those that face the same way; otherwise take the nearest point.
fn find(surface: &Surface, p: Vec3, n: Vec3, ray: f64, far: f64, layer: Layer) -> Match {
    let from = p + n * ray;
    let Some((near_p, near_d, near_spot)) = surface.nearest(p) else {
        let spot = Spot { tri: 0, bary: [1.0, 0.0, 0.0] };
        return Match { p, n, spot, found: Found::NoHit, no_relief: true, far: false, over_45: false };
    };
    let near_n = surface.normal(near_spot);
    let mut found = Found::NoHit;
    let first = || surface.first_hit(from, n * -1.0, ray * 2.0);
    let hit = match layer {
        // When nothing on the ray faces the same way, the first hit tells which kind of miss it is.
        Layer::Closest => surface.hit_nearest_to(from, n * -1.0, ray * 2.0, ray, |m| m.dot(n) > 0.05).or_else(first),
        Layer::Outermost => first(),
    };
    if let Some((t, spot)) = hit {
        match surface.normal(spot) {
            Some(m) if m.dot(n) > 0.05 => {
                let over_45 = near_n.is_some_and(|near| near.dot(m) < std::f64::consts::FRAC_1_SQRT_2);
                let far = (t - ray).abs() - near_d > far;
                return Match { p: from - n * t, n: m, spot, found: Found::Hit, no_relief: false, far, over_45 };
            }
            _ => found = Found::FacingAway,
        }
    }
    let usable = near_n.filter(|m| m.dot(n) >= 0.0);
    Match {
        p: near_p,
        n: usable.unwrap_or(n),
        spot: near_spot,
        found,
        no_relief: usable.is_none(),
        far: false,
        over_45: false,
    }
}

impl HitCounts {
    fn add(&mut self, m: &Match, guessed: bool) {
        self.all_samples_guessed += usize::from(guessed);
        self.texels += 1;
        match m.found {
            Found::Hit => self.hit += 1,
            Found::FacingAway => self.fell_back_facing_away += 1,
            Found::NoHit => self.fell_back_no_hit += 1,
        }
        self.no_relief += usize::from(m.no_relief);
        self.far += usize::from(m.far);
        self.over_45_from_nearest += usize::from(m.over_45);
    }
}

struct AoRays {
    dirs: Vec<Vec3>,
    radius: f64,
    bias: f64,
}

impl AoRays {
    /// Cosine-weighted directions about +Z, spread by the golden angle.
    fn new(count: u32, radius: f64, bias: f64) -> Self {
        let golden = std::f64::consts::PI * (3.0 - 5.0f64.sqrt());
        let dirs = (0..count)
            .map(|i| {
                let u = (f64::from(i) + 0.5) / f64::from(count);
                let (s, c) = (golden * f64::from(i)).sin_cos();
                Vec3::new(u.sqrt() * c, u.sqrt() * s, (1.0 - u).sqrt())
            })
            .collect();
        Self { dirs, radius, bias }
    }

    /// Share of the sky a texel sees. The rays are dealt out over its samples, and each texel turns the
    /// pattern so neighbours do not band.
    fn open_share(&self, surface: &Surface, samples: &[Match], x: usize, y: usize) -> f64 {
        let starts: SmallVec<[[Vec3; 4]; 16]> = samples
            .iter()
            .map(|m| {
                let up = if m.n.z.abs() < 0.9 { Vec3::Z } else { Vec3::X };
                let t = up.cross(m.n).normalized();
                [m.p + m.n * self.bias, t, m.n.cross(t), m.n]
            })
            .collect();
        let hash = x.wrapping_mul(73_856_093) ^ y.wrapping_mul(19_349_663);
        let (ss, cs) = ((hash & 0xFFFF) as f64 * (TAU / 65536.0)).sin_cos();
        let blocked = self
            .dirs
            .iter()
            .enumerate()
            .filter(|(i, d)| {
                let [from, t, b, n] = starts[i % starts.len()];
                let (rx, ry) = (d.x * cs - d.y * ss, d.x * ss + d.y * cs);
                surface.blocked(from, (t * rx + b * ry + n * d.z).normalized(), self.bias * 0.5, self.radius)
            })
            .count();
        1.0 - blocked as f64 / self.dirs.len() as f64
    }
}

fn to_linear(c: f64) -> f64 {
    if c <= 0.04045 { c / 12.92 } else { ((c + 0.055) / 1.055).powf(2.4) }
}

fn to_srgb(c: f64) -> f64 {
    let c = c.clamp(0.0, 1.0);
    if c <= 0.003_130_8 { c * 12.92 } else { 1.055 * c.powf(1.0 / 2.4) - 0.055 }
}

/// Keep the top `bits` of a channel, as 15-bit console textures do. 5 bits gives 0, 8, ... 248.
fn keep_bits(c: u8, bits: u32) -> u8 {
    (c >> (8 - bits)) << (8 - bits)
}

impl Dense {
    /// The samples' colours averaged as light, then cut to `bits`.
    fn mean_color(&self, samples: &[Match], bits: u32) -> [u8; 3] {
        if let [one] = samples {
            return self.color(one.spot, bits);
        }
        let mut sum = [0.0; 3];
        for m in samples {
            let c = self.color(m.spot, 8);
            (0..3).for_each(|k| sum[k] += to_linear(f64::from(c[k]) / 255.0));
        }
        sum.map(|x| keep_bits((to_srgb(x / samples.len() as f64) * 255.0).round() as u8, bits))
    }

    /// The middle's colour, or the samples' most central one where the middle is a fleck.
    fn typical_color(&self, middle: Spot, samples: &[Match], bits: u32) -> [u8; 3] {
        /// Colours this near to each other (of 255, straight-line distance) count as alike.
        const ALIKE: f64 = 72.0;
        /// The middle is a fleck when fewer than one in this many samples are like it.
        const FLECK: usize = 4;
        let apart = |a: [u8; 3], b: [u8; 3]| {
            (0..3).map(|k| (f64::from(a[k]) - f64::from(b[k])).powi(2)).sum::<f64>().sqrt()
        };
        let mid = self.color(middle, 8);
        let all: SmallVec<[[u8; 3]; 16]> = samples.iter().map(|m| self.color(m.spot, 8)).collect();
        let like = all.iter().filter(|&&c| apart(c, mid) < ALIKE).count();
        let pick = if like * FLECK >= all.len() {
            mid
        } else {
            let far = |c: [u8; 3]| all.iter().map(|&o| apart(c, o)).sum::<f64>();
            all.iter().copied().min_by(|&a, &b| far(a).total_cmp(&far(b))).unwrap_or(mid)
        };
        pick.map(|x| keep_bits(x, bits))
    }

    fn uv(&self, s: Spot) -> [f64; 2] {
        let uv = self.uvs[s.tri];
        [0, 1].map(|k| (0..3).map(|i| uv[i][k] * s.bary[i]).sum())
    }

    fn color(&self, s: Spot, bits: u32) -> [u8; 3] {
        let m = &self.materials[self.tri_material[s.tri] as usize];
        let texel = m.color_image.map(|i| self.images[i].nearest(self.uv(s)));
        if let (Some(c), None, true) = (texel, &self.colors, m.base_color == [1.0; 3]) {
            return c.map(|x| keep_bits(x, bits));
        }
        let vertex = self.colors.as_ref().map_or([1.0; 3], |c| {
            let c = c[s.tri];
            [0, 1, 2].map(|k| (0..3).map(|i| c[i][k] * s.bary[i]).sum())
        });
        [0, 1, 2].map(|k| {
            let t = texel.map_or(1.0, |c| to_linear(f64::from(c[k]) / 255.0));
            keep_bits((to_srgb(t * m.base_color[k] * vertex[k]) * 255.0).round() as u8, bits)
        })
    }
}

/// Roughness and metallic: one pair for the model, or a map when the dense mesh varies.
struct Pbr {
    value: [f64; 2],
    from: [&'static str; 2],
    given: [Option<f64>; 2],
    mapped: bool,
}

impl Pbr {
    fn resolve(opts: &BakeOptions, low: &LowCut, dense: &Dense) -> Self {
        let given = [opts.roughness, opts.metallic];
        let pair = |s: StatedPbr| [s.roughness, s.metallic];
        let first = pair(dense.materials[0].stated);
        let differs = dense.materials.iter().any(|m| m.mr_image.is_some() || pair(m.stated) != first);
        let mapped = differs && given.contains(&None);
        let (mut value, mut from) = ([1.0; 2], [""; 2]);
        for k in 0..2 {
            (value[k], from[k]) = if let Some(v) = given[k] {
                (v, ["--roughness", "--metallic"][k])
            } else if mapped {
                (1.0, "the dense mesh, as a map")
            } else if let Some(v) = first[k] {
                (v, "the dense mesh's material")
            } else if let Some(v) = pair(low.stated_pbr())[k] {
                (v, "the low cut's material")
            } else {
                (1.0, "glTF's default: no material states it")
            };
        }
        Self { value, from, given, mapped }
    }

    fn mean(&self, dense: &Dense, samples: &[Match]) -> [f64; 2] {
        let all: SmallVec<[[f64; 2]; 16]> = samples.iter().map(|m| self.at(dense, m.spot)).collect();
        [0, 1].map(|k| all.iter().map(|x| x[k]).sum::<f64>() / all.len() as f64)
    }

    fn at(&self, dense: &Dense, s: Spot) -> [f64; 2] {
        if !self.mapped {
            return self.value;
        }
        let m = &dense.materials[dense.tri_material[s.tri] as usize];
        let texel = m.mr_image.map_or([255; 3], |i| dense.images[i].nearest(dense.uv(s)));
        let stated = [m.stated.roughness, m.stated.metallic];
        [0, 1].map(|k| self.given[k].unwrap_or(stated[k].unwrap_or(1.0) * f64::from(texel[k + 1]) / 255.0))
    }
}

/// Which triangles read which texels.
struct Coverage {
    size: f64,
    texels: Vec<Readers>,
    /// Surface area behind one texel sample, per triangle.
    density: Vec<f64>,
    overlapping: usize,
    no_area: usize,
    no_centre: usize,
}

impl Coverage {
    /// Weights of a triangle's corners at a place in the image, in texels.
    fn bary(&self, low: &LowCut, tri: usize, x: f64, y: f64) -> [f64; 3] {
        let q = [0, 1, 2].map(|k| low.corners[tri * 3 + k].uv.map(|c| f64::from(c) * self.size));
        let det = (q[1][1] - q[2][1]) * (q[0][0] - q[2][0]) + (q[2][0] - q[1][0]) * (q[0][1] - q[2][1]);
        let a = ((q[1][1] - q[2][1]) * (x - q[2][0]) + (q[2][0] - q[1][0]) * (y - q[2][1])) / det;
        let b = ((q[2][1] - q[0][1]) * (x - q[2][0]) + (q[0][0] - q[2][0]) * (y - q[2][1])) / det;
        [a, b, 1.0 - a - b]
    }

    fn build(low: &LowCut, size: usize) -> Self {
        let mut c = Self { size: size as f64, texels: vec![Readers::new(); size * size], density: Vec::new(), overlapping: 0, no_area: 0, no_centre: 0 };
        let s = size as f64;
        for (tri, corner) in low.corners.chunks_exact(3).enumerate() {
            let q = [0, 1, 2].map(|k| corner[k].uv.map(|x| f64::from(x) * s));
            let det = (q[1][1] - q[2][1]) * (q[0][0] - q[2][0]) + (q[2][0] - q[1][0]) * (q[0][1] - q[2][1]);
            let p = [0, 1, 2].map(|k| Vec3::from_array(corner[k].p.map(f64::from)));
            let area = (p[1] - p[0]).cross(p[2] - p[0]).len();
            if det.abs() < 1e-10 {
                c.no_area += 1;
                c.density.push(0.0);
                continue;
            }
            c.density.push(area / det.abs());
            let inside = |w: [f64; 3]| w.iter().all(|&x| x >= -1e-9);
            let range = |k: usize| {
                let (lo, hi) = (q[0][k].min(q[1][k]).min(q[2][k]), q[0][k].max(q[1][k]).max(q[2][k]));
                (lo.max(0.0) as usize).min(size - 1)..=(hi.max(0.0) as usize).min(size - 1)
            };
            let (mut any_centre, mut any_sample) = (false, false);
            for y in range(1) {
                for x in range(0) {
                    let mut r = Reader { tri: tri as u32, samples: 0, sum: [0.0; 3], centre: None };
                    for k in 0..SUB * SUB {
                        let at = |i: usize| (i as f64 + 0.5) / SUB as f64;
                        let w = c.bary(low, tri, x as f64 + at(k % SUB), y as f64 + at(k / SUB));
                        if inside(w) {
                            r.samples += 1;
                            (0..3).for_each(|j| r.sum[j] += w[j]);
                        }
                    }
                    let w = c.bary(low, tri, x as f64 + 0.5, y as f64 + 0.5);
                    let list = &mut c.texels[y * size + x];
                    if inside(w) {
                        any_centre = true;
                        if list.iter().any(|o| o.centre.is_some_and(|v| v.iter().chain(&w).all(|&b| b > 1e-6))) {
                            c.overlapping += 1;
                        }
                        // Centres exactly on a shared edge go to the first triangle.
                        if list.iter().all(|o| o.centre.is_none()) {
                            r.centre = Some(w);
                        }
                        if r.samples == 0 {
                            (r.samples, r.sum) = (1, w);
                        }
                    }
                    if r.samples > 0 {
                        any_sample = true;
                        list.push(r);
                    }
                }
            }
            if !any_sample {
                // Too thin for any sample: its middle still reads a texel.
                let at = |k: usize| (((q[0][k] + q[1][k] + q[2][k]) / 3.0).max(0.0) as usize).min(size - 1);
                c.texels[at(1) * size + at(0)].push(Reader { tri: tri as u32, samples: 1, sum: [1.0 / 3.0; 3], centre: None });
            }
            c.no_centre += usize::from(!any_centre);
        }
        c
    }
}

/// Grow every map outwards from the baked texels, each new texel copying its nearest baked one.
fn pad(filled: &[bool], size: usize, rings: u32, maps: &mut [&mut Vec<u8>]) {
    let mut source: Vec<usize> = (0..filled.len()).map(|i| if filled[i] { i } else { usize::MAX }).collect();
    let mut edge: Vec<usize> = (0..filled.len()).filter(|&i| filled[i]).collect();
    let dist = |a: usize, b: usize| (a % size).abs_diff(b % size).pow(2) + (a / size).abs_diff(b / size).pow(2);
    for _ in 0..rings {
        let mut next: Vec<(usize, usize)> = Vec::new();
        for &i in &edge {
            let (x, y) = (i % size, i / size);
            for ny in y.saturating_sub(1)..=(y + 1).min(size - 1) {
                for nx in x.saturating_sub(1)..=(x + 1).min(size - 1) {
                    let j = ny * size + nx;
                    if source[j] == usize::MAX {
                        next.push((j, source[i]));
                    }
                }
            }
        }
        if next.is_empty() {
            break;
        }
        next.sort_unstable_by_key(|&(j, s)| (j, dist(j, s), s));
        next.dedup_by_key(|e| e.0);
        edge.clear();
        for (j, s) in next {
            source[j] = s;
            edge.push(j);
        }
    }
    for map in maps {
        for (i, &s) in source.iter().enumerate() {
            if s != i && s != usize::MAX {
                map.copy_within(s * 3..s * 3 + 3, i * 3);
            }
        }
    }
}

/// `f(0..n)` over all cores, results in order.
fn in_parallel<R: Send>(n: usize, f: impl Fn(usize) -> Option<R> + Sync) -> Vec<R> {
    // Small blocks, handed out as workers come free: charts bunch up in parts of the atlas.
    in_blocks(n, 256, f)
}

/// The same, handing out `block` numbers at a time.
fn in_blocks<R: Send>(n: usize, block: usize, f: impl Fn(usize) -> Option<R> + Sync) -> Vec<R> {
    let workers = if cfg!(target_arch = "wasm32") { 1 } else { std::thread::available_parallelism().map_or(1, |x| x.get()) };
    if workers <= 1 {
        return (0..n).filter_map(f).collect();
    }
    let next = std::sync::atomic::AtomicUsize::new(0);
    let mut blocks: Vec<(usize, Vec<R>)> = std::thread::scope(|s| {
        let run = || {
            let mut out = Vec::new();
            loop {
                let b = next.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
                if b * block >= n {
                    return out;
                }
                out.push((b, (b * block..((b + 1) * block).min(n)).filter_map(&f).collect()));
            }
        };
        let handles: Vec<_> = (0..workers).map(|_| s.spawn(run)).collect();
        handles.into_iter().flat_map(|h| h.join().expect("bake worker panicked")).collect()
    });
    blocks.sort_unstable_by_key(|b| b.0);
    blocks.into_iter().flat_map(|b| b.1).collect()
}
