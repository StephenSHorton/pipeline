//! Texel-exact UV unwrapping for small nearest-filtered textures.
//!
//! [`crate::uv::unwrap_lscm`] works in fractions of the atlas and checks only for flipped
//! triangles, so a chart can still fold over itself and give one texel to two triangles. At
//! 256 px that shows. This module reuses its chart solver (LSCM, then ARAP) and adds:
//!
//! - charts grown by merging across the longest shared seam, each merge kept only if the new
//!   chart is a disk, has no flipped triangle, does not touch itself, and stays inside the
//!   stretch limit (one limit covers shape and texel density);
//! - one texel density for the whole model;
//! - a rotation and sub-texel offset per chart that give as many triangles as possible a texel
//!   centre of their own;
//! - a packer that works on the charts' real outlines, on whole-texel steps;
//! - [`verify_layout`], which checks the coordinates as written, in integer arithmetic, and
//!   shares no state with the packer.
//!
//! Given the paint as well ([`unwrap_texels_to_paint`]), charts are also turned so that painted lines, such
//! as the gaps between planks, run along the pixels. A line at any other angle bakes as a saw's teeth.
//!
//! Mirrored charts are never made. Output depends only on the input mesh, the paint and the options.

use crate::bake::lines::{measure, Lines, Tile};
use crate::bake::PaintedMesh;
use crate::math::Vec3;
use crate::mesh::{edge_key, PolyMesh};
use crate::uv::{relax_chart_arap, solve_chart_lscm};
use serde::Serialize;
use smallvec::SmallVec;
use std::collections::{BTreeMap, BTreeSet, BinaryHeap, HashMap};
use std::sync::atomic::{AtomicUsize, Ordering};

/// Written UVs are multiples of 2^-20: exact in `f32`, and so is `1 - v`.
const UV_GRID: f64 = (1u32 << 20) as f64;
/// Packer cells per texel, along one axis.
const SUB: usize = 4;
/// Extra clearance the packer keeps, in texels; covers the rounding to `UV_GRID`.
const SNAP_SLACK: f64 = 0.002;
const MAX_SIZE: u32 = 4096;

/// A chart has lines to follow when this share of its paint's change runs within 5 degrees of one direction
/// or across it. Even noise gives 0.12; the big plank charts of a cart and a gate are at 0.40 to 0.73. It was 0.28
/// first: the planks inside the cart's barrel (0.26), some wheel spokes (0.26) and a hen's wing edge (0.26) were then
/// left at any angle and baked as a saw, and all three look clean lined up, at no more cost in density.
const CLEAR_LINES: f64 = 0.24;
/// Fewest measured texels that can show a direction; in less, a few flecks look like a line.
const MIN_TEXELS: f64 = 16.0;
/// Weakest lines that count, as change of colour per texel of 255. Less is lost when colours are cut to 6 bits.
const MIN_CONTRAST: f64 = 2.0;
/// Most texel density that lining up may cost.
const MAX_DENSITY_COST: f64 = 0.03;
/// Extra turns, in degrees, tried on a lined-up chart that leaves a triangle without a texel.
const TILTS: [f64; 4] = [0.25, -0.25, 0.5, -0.5];

/// Settings for [`unwrap_texels`].
#[derive(Debug, Clone, Serialize)]
pub struct TexelUvOptions {
    /// Atlas width and height in texels.
    pub size: u32,
    /// Smallest allowed gap between two charts, in texels.
    pub padding: f64,
    /// Texels per model unit. `None` looks for the highest density that fits.
    pub density: Option<f64>,
    /// Largest allowed stretch of one triangle: lengths may grow or shrink by this factor.
    pub max_stretch: f64,
    /// Longest a chart may grow (long side of its tightest box), as a share of the side of a square with the model's surface
    /// area. A chart about as long as the atlas fits only one way and holds the density down.
    pub max_span: f64,
    /// Chart rotations tried while packing (spread over a full turn).
    pub rotations: usize,
    /// Packing orders tried at each density.
    pub pack_tries: usize,
}

impl Default for TexelUvOptions {
    fn default() -> Self {
        Self { size: 256, padding: 2.0, density: None, max_stretch: 1.3, max_span: 1.0, rotations: 16, pack_tries: 12 }
    }
}

impl TexelUvOptions {
    fn validate(&self) -> Result<(), String> {
        if !(8..=MAX_SIZE).contains(&self.size) {
            return Err(format!("unwrap: size must be 8 to {MAX_SIZE} texels"));
        }
        if !(0.0..=64.0).contains(&self.padding) || self.padding * 4.0 > f64::from(self.size) {
            return Err("unwrap: padding must be 0 to 64 texels and at most a quarter of the size".into());
        }
        if self.density.is_some_and(|d| !d.is_finite() || d <= 0.0) {
            return Err("unwrap: density must be a positive number of texels per unit".into());
        }
        if !(1.01..=10.0).contains(&self.max_stretch) {
            return Err("unwrap: max stretch must be 1.01 to 10".into());
        }
        if !(0.05..=100.0).contains(&self.max_span) {
            return Err("unwrap: max span must be 0.05 to 100".into());
        }
        if !(1..=64).contains(&self.rotations) || !(1..=1000).contains(&self.pack_tries) {
            return Err("unwrap: rotations must be 1 to 64 and pack tries 1 to 1000".into());
        }
        Ok(())
    }
}

#[derive(Debug, Clone, Serialize)]
pub struct Spread {
    pub min: f64,
    /// Middle value by surface area.
    pub median: f64,
    pub max: f64,
}

/// What [`verify_layout`] measured on the written coordinates.
#[derive(Debug, Clone, Serialize)]
pub struct LayoutCheck {
    pub charts: usize,
    pub single_triangle_charts: usize,
    /// Texel centres inside, or on the edge of, more than one triangle.
    pub double_claimed_texels: usize,
    /// Triangle pairs whose insides overlap.
    pub overlapping_triangle_pairs: usize,
    /// Smallest distance between two charts, in texels. `None` with fewer than two charts.
    pub min_chart_gap_texels: Option<f64>,
    /// Fewest unclaimed texels between texels of two charts (counted up to 8).
    pub min_free_texels_between_charts: Option<usize>,
    /// Triangles that own no texel centre.
    pub unowned_triangles: Vec<usize>,
    /// Charts whose triangles all run clockwise (V up).
    pub mirrored_charts: usize,
    /// Triangles that run against the rest of their chart.
    pub flipped_triangles: Vec<usize>,
    pub inside_unit_square: bool,
    /// Share of the atlas covered by triangles.
    pub used_share: f64,
    /// Share of texels whose centre is claimed.
    pub claimed_share: f64,
}

impl LayoutCheck {
    /// The hard requirements that failed, in words. Empty means the layout is good.
    pub fn failures(&self, padding: f64) -> Vec<String> {
        let mut out = Vec::new();
        if self.double_claimed_texels > 0 {
            out.push(format!("{} texel centres are claimed twice", self.double_claimed_texels));
        }
        if self.overlapping_triangle_pairs > 0 {
            out.push(format!("{} triangle pairs overlap", self.overlapping_triangle_pairs));
        }
        if let Some(gap) = self.min_chart_gap_texels.filter(|g| *g < padding) {
            out.push(format!("charts come within {gap:.4} texels (padding is {padding})"));
        }
        let want = padding.floor() as usize;
        if let Some(free) = self.min_free_texels_between_charts.filter(|f| *f < want.min(8)) {
            out.push(format!("only {free} free texels between two charts (padding is {padding})"));
        }
        if self.mirrored_charts > 0 {
            out.push(format!("{} charts are mirrored", self.mirrored_charts));
        }
        if !self.flipped_triangles.is_empty() {
            out.push(format!("{} triangles are flipped inside their chart", self.flipped_triangles.len()));
        }
        if !self.inside_unit_square {
            out.push("UVs leave the 0..1 square".into());
        }
        out
    }
}

#[derive(Debug, Clone, Serialize)]
pub struct TexelUvReport {
    pub options: TexelUvOptions,
    pub triangles: usize,
    /// Density all charts were scaled to, texels per model unit.
    pub target_density: f64,
    /// Density of each triangle as written.
    pub texel_density: Spread,
    /// Longest over shortest scale of a triangle (1 = no shape change).
    pub stretch_mean: f64,
    pub stretch_max: f64,
    /// Edges where the texture is cut, and their length in model units. An edge used by four
    /// triangles counts as two, one for each pair it joins; open borders are not counted.
    pub seam_edges: usize,
    pub seam_length: f64,
    /// Triangles with no area in 3D; they cannot own a texel.
    pub zero_area_triangles: Vec<usize>,
    pub layout: LayoutCheck,
    /// Only when the paint was given.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub lines: Option<LineReport>,
}

/// What lining charts up with the paint's lines did.
#[derive(Debug, Clone, Serialize)]
pub struct LineReport {
    /// Charts turned so that their painted lines follow the pixels.
    pub charts_lined_up: usize,
    /// Their share of the model's surface.
    pub surface_share: f64,
    /// Charts whose paint has a clear direction, and their share of the surface.
    pub charts_with_lines: usize,
    pub surface_with_lines: f64,
    /// Charts with lines that were turned freely after all: to keep a texel for every triangle, or to keep
    /// the texel density.
    pub released_for_texels: usize,
    pub released_for_density: usize,
    /// Share of the paint's edges, weighted by contrast, within 5 degrees of the pixel grid, in the layout
    /// made without looking at the paint and in this one.
    pub edges_on_grid_before: f64,
    pub edges_on_grid: f64,
    /// Of the layout made without looking at the paint.
    pub density_before: f64,
    pub unowned_before: usize,
    /// Share of the texel density given up; below 0 is a gain.
    pub density_cost: f64,
    /// The limits used.
    pub clear_lines: f64,
    pub max_density_cost: f64,
    /// Every chart, largest first.
    pub charts: Vec<ChartLines>,
}

#[derive(Debug, Clone, Serialize)]
pub struct ChartLines {
    /// Lowest triangle number in the chart.
    pub first_triangle: usize,
    pub triangles: usize,
    pub surface_share: f64,
    /// Share of the change in the paint that runs along or across the main direction.
    pub strength: f64,
    /// Change of colour from texel to texel along those lines, of 255.
    pub contrast: f64,
    pub measured_texels: f64,
    pub result: LineResult,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LineResult {
    LinedUp,
    /// No clear direction, so the chart was turned freely.
    NoLines,
    ReleasedForTexels,
    ReleasedForDensity,
}

/// The paint to line charts up with.
pub struct PaintGuide<'a> {
    pub paint: &'a PaintedMesh,
    /// Every triangle's corners in the paint's own frame, in the mesh's order: the mesh may have been read
    /// with its axes swapped.
    pub corners: &'a [[Vec3; 3]],
}

// ---------------------------------------------------------------------------------------------
// Charts

type P2 = [f64; 2];

fn cross(o: P2, a: P2, b: P2) -> f64 {
    (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
}

fn point_segment(p: P2, a: P2, b: P2) -> f64 {
    let (dx, dy) = (b[0] - a[0], b[1] - a[1]);
    let l2 = dx * dx + dy * dy;
    let t = if l2 > 0.0 { (((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2).clamp(0.0, 1.0) } else { 0.0 };
    let (ex, ey) = (p[0] - a[0] - t * dx, p[1] - a[1] - t * dy);
    (ex * ex + ey * ey).sqrt()
}

fn segment_distance(a: P2, b: P2, c: P2, d: P2) -> f64 {
    let opposite = |x: f64, y: f64| (x > 0.0 && y < 0.0) || (x < 0.0 && y > 0.0);
    if opposite(cross(a, b, c), cross(a, b, d)) && opposite(cross(c, d, a), cross(c, d, b)) {
        return 0.0;
    }
    point_segment(a, c, d).min(point_segment(b, c, d)).min(point_segment(c, a, b)).min(point_segment(d, a, b))
}

fn bbox(pts: &[P2]) -> [f64; 4] {
    pts.iter().fold([f64::INFINITY, f64::INFINITY, f64::NEG_INFINITY, f64::NEG_INFINITY], |b, p| {
        [b[0].min(p[0]), b[1].min(p[1]), b[2].max(p[0]), b[3].max(p[1])]
    })
}

/// Longest and shortest scale of the map from a 3D triangle to a 2D one.
fn triangle_scales(p: [Vec3; 3], t: [P2; 3]) -> Option<(f64, f64)> {
    let (e1, e2) = (p[1] - p[0], p[2] - p[0]);
    let l = e1.len();
    let area2 = e1.cross(e2).len();
    if l <= 0.0 || area2 <= 1e-14 * l * l {
        return None;
    }
    let (x2, y2) = (e1.dot(e2) / l, area2 / l);
    let (u1, v1) = (t[1][0] - t[0][0], t[1][1] - t[0][1]);
    let (u2, v2) = (t[2][0] - t[0][0], t[2][1] - t[0][1]);
    let (a, c) = (u1 / l, v1 / l);
    let (b, d) = ((u2 - a * x2) / y2, (v2 - c * x2) / y2);
    let (sum, det) = (a * a + b * b + c * c + d * d, a * d - b * c);
    let root = (sum * sum - 4.0 * det * det).max(0.0).sqrt();
    let big = ((sum + root) * 0.5).sqrt();
    Some((big, if big > 0.0 { det.abs() / big } else { 0.0 }))
}

/// Triangles with edges paired up. Half-edge `3 * f + k` runs from corner `k` to corner `k + 1`.
struct Topology {
    pos: Vec<Vec3>,
    tri: Vec<[usize; 3]>,
    /// The half-edge on the other side. An edge used by more than two triangles is paired off
    /// by smallest bend, so such edges can still lie inside a chart.
    mate: Vec<Option<usize>>,
    area: Vec<f64>,
}

impl Topology {
    /// `scale` brings the surface area to 1 so the solver's fixed tolerances fit any model size.
    fn new(mesh: &PolyMesh, scale: f64) -> Self {
        let pos: Vec<Vec3> = mesh.verts.iter().map(|&v| v * scale).collect();
        let tri: Vec<[usize; 3]> = mesh.faces.iter().map(|f| [f.verts[0], f.verts[1], f.verts[2]]).collect();
        let normal: Vec<Vec3> = (0..tri.len()).map(|f| mesh.face_normal(f)).collect();
        let area = tri.iter().map(|t| 0.5 * (pos[t[1]] - pos[t[0]]).cross(pos[t[2]] - pos[t[0]]).len()).collect();
        let mut sides: BTreeMap<(usize, usize), [Vec<usize>; 2]> = BTreeMap::new();
        for (f, t) in tri.iter().enumerate() {
            for k in 0..3 {
                let (a, b) = (t[k], t[(k + 1) % 3]);
                sides.entry(edge_key(a, b)).or_default()[usize::from(a > b)].push(3 * f + k);
            }
        }
        let mut mate = vec![None; tri.len() * 3];
        for [fwd, back] in sides.values() {
            let mut pairs: Vec<(f64, usize, usize)> = Vec::new();
            for &h in fwd {
                for &m in back {
                    if h / 3 != m / 3 {
                        pairs.push((normal[h / 3].dot(normal[m / 3]), h, m));
                    }
                }
            }
            pairs.sort_by(|x, y| y.0.total_cmp(&x.0).then((x.1, x.2).cmp(&(y.1, y.2))));
            for (_, h, m) in pairs {
                if mate[h].is_none() && mate[m].is_none() {
                    mate[h] = Some(m);
                    mate[m] = Some(h);
                }
            }
        }
        Self { pos, tri, mate, area }
    }

    fn edge_len(&self, h: usize) -> f64 {
        let t = self.tri[h / 3];
        (self.pos[t[h % 3]] - self.pos[t[(h % 3 + 1) % 3]]).len()
    }
}

/// A flattened chart. Coordinates use the normalized model's units, so its 2D area equals its
/// 3D area and every chart has the same density.
#[derive(Clone)]
struct Island {
    faces: Vec<usize>,
    corners: Vec<[usize; 3]>,
    uv: Vec<P2>,
    /// Outline, as pairs of `uv` indices.
    outline: Vec<[usize; 2]>,
    perimeter: f64,
}

struct Charter<'a> {
    topo: &'a Topology,
    joined: Vec<bool>,
    chart_of: Vec<usize>,
    max_stretch: f64,
    max_span: f64,
    /// Closest a chart may come to itself.
    self_gap: f64,
}

impl Charter<'_> {
    /// Flatten `faces`, with `extra` half-edges (and their mates) joined on top of the current ones.
    /// `None` if the result is not a disk or breaks a limit.
    fn solve(&self, faces: &[usize], extra: &[usize]) -> Option<Island> {
        let topo = self.topo;
        let slot: HashMap<usize, usize> = faces.iter().enumerate().map(|(i, &f)| (f, i)).collect();
        let mut added: BTreeSet<usize> = extra.iter().copied().collect();
        added.extend(extra.iter().filter_map(|&h| topo.mate[h]));
        let is_joined = |h: usize| self.joined[h] || added.contains(&h);

        // Corners joined around a vertex share one UV; a cut between them gives it two.
        let mut parent: Vec<usize> = (0..faces.len() * 3).collect();
        fn find(p: &mut [usize], mut i: usize) -> usize {
            while p[i] != i {
                p[i] = p[p[i]];
                i = p[i];
            }
            i
        }
        let mut join = |a: usize, b: usize| {
            let (a, b) = (find(&mut parent, a), find(&mut parent, b));
            parent[a.max(b)] = a.min(b);
        };
        let mut joined_edges = 0usize;
        for (i, &f) in faces.iter().enumerate() {
            for k in 0..3 {
                let h = 3 * f + k;
                let Some(m) = topo.mate[h].filter(|m| h < *m && is_joined(h)) else { continue };
                let j = 3 * slot.get(&(m / 3))?;
                join(3 * i + k, j + (m % 3 + 1) % 3);
                join(3 * i + (k + 1) % 3, j + m % 3);
                joined_edges += 1;
            }
        }
        let mut id = vec![usize::MAX; faces.len() * 3];
        let mut sub = PolyMesh::new();
        let mut corners = vec![[0usize; 3]; faces.len()];
        for c in 0..faces.len() * 3 {
            let r = find(&mut parent, c);
            if id[r] == usize::MAX {
                id[r] = sub.add_vert(topo.pos[topo.tri[faces[c / 3]][c % 3]]);
            }
            corners[c / 3][c % 3] = id[r];
        }
        // One disk: V - E + F = 1 for a connected chart.
        if sub.verts.len() + joined_edges != 2 * faces.len() + 1 {
            return None;
        }
        for c in &corners {
            sub.add_face(SmallVec::from_slice(c), 0, None);
        }

        let all: Vec<usize> = (0..faces.len()).collect();
        let chart = solve_chart_lscm(&sub, &all);
        if chart.bad_tris > 0 {
            return None;
        }
        // The solver numbers vertices its own way; put them back in ours.
        let mut uv = vec![[0.0; 2]; sub.verts.len()];
        for (lv, c) in chart.face_local_verts.iter().zip(&corners) {
            for k in 0..3 {
                uv[c[k]] = chart.uvs[lv[k]];
            }
        }
        let area: f64 = faces.iter().map(|&f| topo.area[f]).sum();
        let mut worst = self.worst_stretch(faces, &corners, &uv)?;
        if faces.len() > 1 && area > 0.0 {
            let ident: Vec<usize> = (0..uv.len()).collect();
            let mut relaxed = uv.clone();
            for _ in 0..4 {
                if !relax_chart_arap(&sub, &ident, &corners, &mut relaxed, area, 8) {
                    break;
                }
                match self.worst_stretch(faces, &corners, &relaxed) {
                    Some(w) if w < worst => {
                        worst = w;
                        uv.clone_from(&relaxed);
                    }
                    _ => break,
                }
            }
        }
        if worst > self.max_stretch {
            return None;
        }
        let mut outline = Vec::new();
        let mut perimeter = 0.0;
        for (i, &f) in faces.iter().enumerate() {
            for k in 0..3 {
                let h = 3 * f + k;
                if topo.mate[h].is_none() || !is_joined(h) {
                    outline.push([corners[i][k], corners[i][(k + 1) % 3]]);
                    perimeter += topo.edge_len(h);
                }
            }
        }
        if faces.len() > 1 && tightest_box(&uv, &outline).1 > self.max_span * (1.0 + 1e-6) {
            return None;
        }
        // A disk without flipped triangles overlaps itself only if its outline does.
        outline_is_simple(&uv, &outline, self.self_gap).then(|| Island {
            faces: faces.to_vec(),
            corners,
            uv,
            outline,
            perimeter,
        })
    }

    /// Worst stretch after scaling the chart to its 3D area; `None` if a triangle is flipped.
    fn worst_stretch(&self, faces: &[usize], corners: &[[usize; 3]], uv: &[P2]) -> Option<f64> {
        let mut worst = 1.0f64;
        for (&f, c) in faces.iter().zip(corners) {
            let t = [uv[c[0]], uv[c[1]], uv[c[2]]];
            let Some((big, small)) = triangle_scales(self.topo.tri[f].map(|v| self.topo.pos[v]), t) else {
                continue;
            };
            if cross(t[0], t[1], t[2]) <= 0.0 || small <= 0.0 {
                return None;
            }
            worst = worst.max(big).max(1.0 / small);
        }
        Some(worst)
    }

    /// Runs of cut edges between chart `a` and chart `b` (both may be the same chart), longest
    /// first. Edges belong to one run when they meet at a vertex that is one point in both charts.
    fn seam_runs(&self, islands: &[Option<Island>], a: usize, b: usize) -> Vec<(f64, Vec<usize>)> {
        let (Some(ia), Some(ib)) = (&islands[a], &islands[b]) else { return Vec::new() };
        let slot = |isl: &Island| -> HashMap<usize, usize> { isl.faces.iter().enumerate().map(|(i, &f)| (f, i)).collect() };
        let (sa, sb) = (slot(ia), slot(ib));
        let mut edges = Vec::new();
        for &f in &ia.faces {
            for h in 3 * f..3 * f + 3 {
                let Some(m) = self.topo.mate[h] else { continue };
                if self.joined[h] || self.chart_of[m / 3] != b || (a == b && h > m) {
                    continue;
                }
                let (ca, cb) = (ia.corners[sa[&f]], ib.corners[sb[&(m / 3)]]);
                let (k, l) = (h % 3, m % 3);
                edges.push((h, [(ca[k], cb[(l + 1) % 3]), (ca[(k + 1) % 3], cb[l])]));
            }
        }
        edges.sort_unstable_by_key(|e| e.0);
        let mut runs = Vec::new();
        let mut left = edges;
        while let Some(first) = left.pop() {
            let mut run = vec![first];
            let mut i = 0;
            while i < run.len() {
                let ends = run[i].1;
                let mut j = 0;
                while j < left.len() {
                    if left[j].1.iter().any(|e| ends.contains(e)) {
                        run.push(left.swap_remove(j));
                    } else {
                        j += 1;
                    }
                }
                i += 1;
            }
            let mut hs: Vec<usize> = run.into_iter().map(|e| e.0).collect();
            hs.sort_unstable();
            runs.push((hs.iter().map(|&h| self.topo.edge_len(h)).sum::<f64>(), hs));
        }
        runs.sort_by(|x, y| y.0.total_cmp(&x.0).then_with(|| x.1.cmp(&y.1)));
        runs
    }

    fn join(&mut self, half_edges: &[usize]) {
        for &h in half_edges {
            self.joined[h] = true;
            if let Some(m) = self.topo.mate[h] {
                self.joined[m] = true;
            }
        }
    }
}

fn outline_is_simple(uv: &[P2], outline: &[[usize; 2]], gap: f64) -> bool {
    let mut order: Vec<(f64, f64, [usize; 2])> =
        outline.iter().map(|e| (uv[e[0]][0].min(uv[e[1]][0]), uv[e[0]][0].max(uv[e[1]][0]), *e)).collect();
    order.sort_by(|a, b| a.0.total_cmp(&b.0).then(a.2.cmp(&b.2)));
    for (i, &(_, hi, e)) in order.iter().enumerate() {
        let (a, b) = (uv[e[0]], uv[e[1]]);
        for &(lo, _, g) in &order[i + 1..] {
            if lo > hi + gap {
                break;
            }
            let (c, d) = (uv[g[0]], uv[g[1]]);
            let shared = [(a, b, c, d, e[0] == g[0]), (a, b, d, c, e[0] == g[1]), (b, a, c, d, e[1] == g[0]), (b, a, d, c, e[1] == g[1])]
                .into_iter()
                .find(|s| s.4);
            let d = match shared {
                // Edges that meet: look at how far apart their free ends are.
                Some((from, to, _, other, _)) => {
                    let tiny = 1e-3 * (to[0] - from[0]).hypot(to[1] - from[1]).min((other[0] - from[0]).hypot(other[1] - from[1]));
                    if point_segment(to, from, other).min(point_segment(other, from, to)) <= tiny.min(gap) { 0.0 } else { f64::INFINITY }
                }
                None => segment_distance(a, b, c, d),
            };
            if d <= gap {
                return false;
            }
        }
    }
    true
}

/// Heap entry; larger `score` first, then lower ids, so ties never depend on memory layout.
struct Merge {
    score: f64,
    a: usize,
    b: usize,
}
impl PartialEq for Merge {
    fn eq(&self, o: &Self) -> bool {
        self.cmp(o).is_eq()
    }
}
impl Eq for Merge {}
impl PartialOrd for Merge {
    fn partial_cmp(&self, o: &Self) -> Option<std::cmp::Ordering> {
        Some(self.cmp(o))
    }
}
impl Ord for Merge {
    fn cmp(&self, o: &Self) -> std::cmp::Ordering {
        self.score.total_cmp(&o.score).then_with(|| (o.a, o.b).cmp(&(self.a, self.b)))
    }
}

/// Cut the surface into charts: start with one per triangle and keep merging.
fn make_charts(topo: &Topology, opt: &TexelUvOptions, self_gap: f64) -> (Vec<Island>, Vec<bool>) {
    let nf = topo.tri.len();
    let mut ch = Charter {
        topo,
        joined: vec![false; nf * 3],
        chart_of: (0..nf).collect(),
        max_stretch: opt.max_stretch,
        max_span: opt.max_span,
        self_gap,
    };
    let mut islands: Vec<Option<Island>> = (0..nf)
        .map(|f| {
            ch.solve(&[f], &[]).or_else(|| {
                // A triangle without area: lay it out as measured so it still gets coordinates.
                let [a, b, c] = topo.tri[f].map(|v| topo.pos[v]);
                let l = (b - a).len();
                let x = if l > 0.0 { (c - a).dot(b - a) / l } else { (c - a).len() };
                Some(Island {
                    faces: vec![f],
                    corners: vec![[0, 1, 2]],
                    uv: vec![[0.0, 0.0], [l, 0.0], [x, 0.0]],
                    outline: vec![[0, 1], [1, 2], [2, 0]],
                    perimeter: (0..3).map(|k| topo.edge_len(3 * f + k)).sum(),
                })
            })
        })
        .collect();

    let score = |ch: &Charter, islands: &[Option<Island>], a: usize, b: usize| -> Option<Merge> {
        let run = ch.seam_runs(islands, a, b).into_iter().next()?.0;
        let shortest = islands[a].as_ref()?.perimeter.min(islands[b].as_ref()?.perimeter);
        Some(Merge { score: run / shortest.max(1e-12), a: a.min(b), b: a.max(b) })
    };
    let neighbours = |ch: &Charter, isl: &Island, me: usize| -> BTreeSet<usize> {
        isl.faces
            .iter()
            .flat_map(|&f| (3 * f..3 * f + 3).filter_map(|h| topo.mate[h]))
            .map(|m| ch.chart_of[m / 3])
            .filter(|&c| c != me)
            .collect()
    };
    let mut heap = BinaryHeap::new();
    for a in 0..nf {
        let Some(isl) = &islands[a] else { continue };
        for b in neighbours(&ch, isl, a) {
            if a < b {
                heap.extend(score(&ch, &islands, a, b));
            }
        }
    }
    while let Some(Merge { a, b, .. }) = heap.pop() {
        let (Some(ia), Some(ib)) = (&islands[a], &islands[b]) else { continue };
        let mut faces: Vec<usize> = ia.faces.iter().chain(&ib.faces).copied().collect();
        faces.sort_unstable();
        for (_, run) in ch.seam_runs(&islands, a, b).into_iter().take(3) {
            if let Some(merged) = ch.solve(&faces, &run) {
                ch.join(&run);
                let c = islands.len();
                for &f in &faces {
                    ch.chart_of[f] = c;
                }
                islands[a] = None;
                islands[b] = None;
                let near = neighbours(&ch, &merged, c);
                islands.push(Some(merged));
                for n in near {
                    heap.extend(score(&ch, &islands, n, c));
                }
                break;
            }
        }
    }
    // Close cuts that run inside a chart wherever it can stay flat enough.
    for c in 0..islands.len() {
        while let Some(isl) = &islands[c] {
            let faces = isl.faces.clone();
            let closed = ch.seam_runs(&islands, c, c).into_iter().find_map(|(_, run)| {
                let one_by_one = run.iter().map(|&h| vec![h]).collect::<Vec<_>>();
                std::iter::once(run).chain(one_by_one).find_map(|r| ch.solve(&faces, &r).map(|i| (i, r)))
            });
            let Some((better, run)) = closed else { break };
            ch.join(&run);
            islands[c] = Some(better);
        }
    }
    (islands.into_iter().flatten().collect(), ch.joined)
}

// ---------------------------------------------------------------------------------------------
// Packing

/// One chart at one rotation, density and sub-texel offset. Placed by whole texels.
struct Shape {
    pts: Vec<P2>,
    /// Size in whole texels.
    w: usize,
    h: usize,
    /// Cells (quarter texels) the outline passes through, plus enough of the inside that no
    /// placed chart can hide in there.
    cells: Vec<(u32, u32)>,
    /// Texels whose centre the chart claims.
    claims: Vec<(u32, u32)>,
}

fn covers_centre(t: &[P2; 3], p: P2) -> f64 {
    // Smallest signed distance-like value: > 0 inside, 0 on an edge (counter-clockwise triangle).
    cross(t[0], t[1], p).min(cross(t[1], t[2], p)).min(cross(t[2], t[0], p))
}

/// Call `hit(x, y, strictly_inside)` for each texel centre in or on the triangle.
fn each_centre(t: &[P2; 3], mut hit: impl FnMut(i64, i64, bool)) {
    let b = bbox(t);
    let eps = 1e-9;
    for y in (b[1] - 0.5).ceil() as i64..=(b[3] - 0.5).floor() as i64 {
        for x in (b[0] - 0.5).ceil() as i64..=(b[2] - 0.5).floor() as i64 {
            let d = covers_centre(t, [x as f64 + 0.5, y as f64 + 0.5]);
            if d >= -eps {
                hit(x, y, d > eps);
            }
        }
    }
}

impl Shape {
    fn triangles<'a>(isl: &'a Island, pts: &'a [P2]) -> impl Iterator<Item = [P2; 3]> + 'a {
        isl.corners.iter().map(move |c| [pts[c[0]], pts[c[1]], pts[c[2]]])
    }

    /// Rotate and scale a chart, then pick the sub-texel offset that leaves the fewest triangles
    /// without a texel centre. `steps` offsets are tried along each axis. Points are put on
    /// the grid of written UVs first, so what is counted here is what gets written. `None` if the
    /// chart is larger than the atlas.
    fn place(isl: &Island, angle: f64, scale: f64, steps: usize, size: u32) -> Option<(Vec<P2>, usize)> {
        let grid = f64::from(size) / UV_GRID;
        let (s, c) = angle.sin_cos();
        let mut pts: Vec<P2> = isl.uv.iter().map(|p| [(p[0] * c - p[1] * s) * scale, (p[0] * s + p[1] * c) * scale]).collect();
        let b = bbox(&pts);
        // Stay a quarter texel off the atlas border.
        let edge = 1.0 / SUB as f64 + SNAP_SLACK;
        for p in &mut pts {
            *p = [p[0] - b[0] + edge, p[1] - b[1] + edge].map(|v| (v / grid).round() * grid);
        }
        if (b[2] - b[0]).max(b[3] - b[1]) + 2.0 * edge > f64::from(size) {
            return None;
        }
        let mut best = (usize::MAX, 0.0, [0.0; 2]);
        for i in 0..steps * steps {
            let off = [(i % steps) as f64 / steps as f64, (i / steps) as f64 / steps as f64];
            let (mut unowned, mut ties) = (0usize, 0usize);
            for t in Self::triangles(isl, &pts) {
                let mut owns = false;
                each_centre(&t.map(|p| [p[0] + off[0], p[1] + off[1]]), |_, _, inside| {
                    owns |= inside;
                    ties += usize::from(!inside);
                });
                unowned += usize::from(!owns);
            }
            let cost = if ties > 0 { unowned + isl.faces.len() + 1 } else { unowned };
            // Among equals, the offset that rounds up to the smallest box.
            let b = bbox(&pts);
            let room = (b[2] + off[0] + edge).ceil() * (b[3] + off[1] + edge).ceil();
            if (cost, room) < (best.0, best.1) || best.0 == usize::MAX {
                best = (cost, room, off);
            }
        }
        for p in &mut pts {
            *p = [p[0] + best.2[0], p[1] + best.2[1]];
        }
        Some((pts, best.0))
    }

    fn new(isl: &Island, pts: Vec<P2>, padding: f64) -> Self {
        let b = bbox(&pts);
        let edge = 1.0 / SUB as f64 + SNAP_SLACK;
        let (w, h) = ((b[2] + edge).ceil() as usize, (b[3] + edge).ceil() as usize);
        let mut cells = Vec::new();
        let sub = SUB as f64;
        for e in &isl.outline {
            near_segment(pts[e[0]], pts[e[1]], 0.0, |x, y| {
                cells.push((y as u32, x as u32));
            });
        }
        // Sparse inside cells: a placed chart is grown by the padding, so it cannot slip between them.
        let step = ((padding * sub) as usize).clamp(1, SUB);
        let mut claims = Vec::new();
        for t in Self::triangles(isl, &pts) {
            let b = bbox(&t);
            let lo = |v: f64| (v * sub / step as f64).floor().max(0.0) as usize * step;
            for y in (lo(b[1])..=(b[3] * sub) as usize).step_by(step) {
                for x in (lo(b[0])..=(b[2] * sub) as usize).step_by(step) {
                    if covers_centre(&t, [(x as f64 + 0.5) / sub, (y as f64 + 0.5) / sub]) >= 0.0 {
                        cells.push((y as u32, x as u32));
                    }
                }
            }
            each_centre(&t, |x, y, _| {
                claims.push((y as u32, x as u32));
            });
        }
        let flip = |mut s: Vec<(u32, u32)>| {
            s.sort_unstable();
            s.dedup();
            s.into_iter().map(|(y, x)| (x, y)).collect()
        };
        Self { pts, w, h, cells: flip(cells), claims: flip(claims) }
    }
}

/// Visit the cells (quarter texels) whose box comes within `reach` texels of a segment.
fn near_segment(a: P2, b: P2, reach: f64, mut hit: impl FnMut(i64, i64)) {
    let sub = SUB as f64;
    let (a, b, reach) = ([a[0] * sub, a[1] * sub], [b[0] * sub, b[1] * sub], reach * sub + 1e-6);
    let bb = bbox(&[a, b]);
    for y in (bb[1] - reach).floor() as i64..=(bb[3] + reach).floor() as i64 {
        // Only the stretch of the segment that comes near this row matters.
        let y0 = y as f64;
        let (mut t0, mut t1) = (0.0f64, 1.0f64);
        let dy = b[1] - a[1];
        if dy.abs() > 1e-9 {
            let (u, v) = ((y0 - reach - a[1]) / dy, (y0 + 1.0 + reach - a[1]) / dy);
            t0 = t0.max(u.min(v));
            t1 = t1.min(u.max(v));
        }
        let (xa, xb) = (a[0] + t0 * (b[0] - a[0]), a[0] + t1 * (b[0] - a[0]));
        for x in (xa.min(xb) - reach - 1e-6).floor() as i64..=(xa.max(xb) + reach + 1e-6).floor() as i64 {
            let x0 = x as f64;
            let c = [[x0, y0], [x0 + 1.0, y0], [x0 + 1.0, y0 + 1.0], [x0, y0 + 1.0]];
            let inside = |p: P2| p[0] >= x0 && p[0] <= x0 + 1.0 && p[1] >= y0 && p[1] <= y0 + 1.0;
            if inside(a) || inside(b) || (0..4).any(|k| segment_distance(a, b, c[k], c[(k + 1) % 4]) <= reach) {
                hit(x, y);
            }
        }
    }
}

/// Which cells are taken, kept as bit rows so a chart can be tested at 64 columns at once.
struct Atlas {
    size: usize,
    words: usize,
    /// `rows[(y * SUB + x % SUB) * words ..]` holds, for cell row `y`, every `SUB`th cell of column phase `x % SUB`.
    rows: Vec<u64>,
    /// Texels no other chart may claim.
    texels: Vec<u64>,
}

impl Atlas {
    fn new(size: usize) -> Self {
        let words = size.div_ceil(64);
        Self { size, words, rows: vec![0; size * SUB * SUB * words], texels: vec![0; size * words] }
    }

    /// Lowest `y + h`, then lowest `x`, where the shape fits; `limit` is the `y + h` to beat.
    fn find(&self, s: &Shape, limit: usize) -> Option<(usize, usize)> {
        if s.w > self.size || s.h > self.size {
            return None;
        }
        let w = self.words;
        let last_x = self.size - s.w;
        let mut blocked = vec![0u64; w];
        for y in 0..=(self.size - s.h).min(limit.checked_sub(s.h + 1)?) {
            for (i, b) in blocked.iter_mut().enumerate() {
                // Columns past `last_x` are never allowed.
                let first = i * 64;
                *b = if first > last_x {
                    u64::MAX
                } else if last_x - first >= 63 {
                    0
                } else {
                    u64::MAX << (last_x - first + 1)
                };
            }
            let mut add = |row: &[u64], shift: usize| -> bool {
                let (q, r) = (shift / 64, shift % 64);
                let mut free = false;
                for (i, b) in blocked.iter_mut().enumerate() {
                    let lo = row.get(i + q).copied().unwrap_or(0) >> r;
                    let hi = if r > 0 { row.get(i + q + 1).copied().unwrap_or(0) << (64 - r) } else { 0 };
                    *b |= lo | hi;
                    free |= *b != u64::MAX;
                }
                free
            };
            let fits = s.claims.iter().all(|&(cx, cy)| {
                let r = (y + cy as usize) * w;
                add(&self.texels[r..r + w], cx as usize)
            }) && s.cells.iter().all(|&(cx, cy)| {
                let (cx, cy) = (cx as usize, cy as usize);
                let r = ((y * SUB + cy) * SUB + cx % SUB) * w;
                add(&self.rows[r..r + w], cx / SUB)
            });
            if fits {
                if let Some((i, b)) = blocked.iter().enumerate().find(|(_, b)| **b != u64::MAX) {
                    return Some((i * 64 + b.trailing_ones() as usize, y));
                }
            }
        }
        None
    }

    fn add(&mut self, s: &Shape, isl: &Island, x: usize, y: usize, padding: f64) {
        let cells = (self.size * SUB) as i64;
        let (ox, oy) = ((x * SUB) as i64, (y * SUB) as i64);
        let w = self.words;
        let rows = &mut self.rows;
        let mut mark = |cx: i64, cy: i64| {
            let (cx, cy) = (cx + ox, cy + oy);
            if (0..cells).contains(&cx) && (0..cells).contains(&cy) {
                let (cx, cy) = (cx as usize, cy as usize);
                rows[(cy * SUB + cx % SUB) * w + cx / SUB / 64] |= 1 << (cx / SUB % 64);
            }
        };
        for e in &isl.outline {
            near_segment(s.pts[e[0]], s.pts[e[1]], padding + SNAP_SLACK, &mut mark);
        }
        for t in Shape::triangles(isl, &s.pts) {
            let sub = SUB as f64;
            let b = bbox(&t);
            for cy in (b[1] * sub) as i64..=(b[3] * sub) as i64 {
                for cx in (b[0] * sub) as i64..=(b[2] * sub) as i64 {
                    if covers_centre(&t, [(cx as f64 + 0.5) / sub, (cy as f64 + 0.5) / sub]) >= 0.0 {
                        mark(cx, cy);
                    }
                }
            }
        }
        // Keep `padding` whole texels free between claimed texels too.
        let reach = padding.floor() as i64;
        for &(cx, cy) in &s.claims {
            for ty in (cy as usize + y) as i64 - reach..=(cy as usize + y) as i64 + reach {
                for tx in (cx as usize + x) as i64 - reach..=(cx as usize + x) as i64 + reach {
                    if (0..self.size as i64).contains(&tx) && (0..self.size as i64).contains(&ty) {
                        self.texels[ty as usize * w + tx as usize / 64] |= 1 << (tx % 64);
                    }
                }
            }
        }
    }
}

/// Deterministic noise in 0..1.
fn noise(seed: &mut u64) -> f64 {
    *seed = seed.wrapping_add(0x9E37_79B9_7F4A_7C15);
    let mut z = *seed;
    z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
    z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
    (z ^ (z >> 31)) as f64 / u64::MAX as f64
}

/// The outline direction that gives the smallest bounding box, and that box's longer side.
fn tightest_box(uv: &[P2], outline: &[[usize; 2]]) -> (f64, f64) {
    let mut best = (f64::INFINITY, 0.0, 0.0);
    for e in outline {
        let (a, b) = (uv[e[0]], uv[e[1]]);
        let angle = -(b[1] - a[1]).atan2(b[0] - a[0]);
        let (s, c) = angle.sin_cos();
        // Every point that matters is on the outline.
        let bb = outline.iter().map(|o| uv[o[0]]).fold(bbox(&[]), |t, p| {
            let (x, y) = (p[0] * c - p[1] * s, p[0] * s + p[1] * c);
            [t[0].min(x), t[1].min(y), t[2].max(x), t[3].max(y)]
        });
        let (w, h) = (bb[2] - bb[0], bb[3] - bb[1]);
        if w * h < best.0 * (1.0 - 1e-9) {
            best = (w * h, angle, w.max(h));
        }
    }
    (best.1, best.2)
}

/// How a chart may be turned.
#[derive(Clone, Copy)]
struct Turn {
    /// Where the free rotations start.
    free: f64,
    /// The turn that puts the paint's lines on the pixel grid. Only quarter turns from there are tried, unless
    /// that leaves a triangle without a texel that a free turn would give one.
    lined: Option<f64>,
}

/// A full set of charts in the atlas.
struct Placed {
    /// Every chart's corner points in texels (V up).
    points: Vec<Vec<P2>>,
    /// Charts that stayed on their lines.
    lined: Vec<bool>,
}

/// Place every chart, or `None` if they do not all fit.
fn pack(islands: &[Island], turns: &[Turn], scale: f64, opt: &TexelUvOptions) -> Option<Placed> {
    let size = opt.size as usize;
    let turn = std::f64::consts::TAU;
    // The charts' area is 1 at scale 1, so past this they cannot fit; do not draw them to find out.
    if scale > size as f64 {
        return None;
    }
    let (shapes, lined): (Vec<Vec<Shape>>, Vec<bool>) = islands
        .iter()
        .zip(turns)
        .map(|(isl, way)| {
            let tries = |base: f64, n: usize, steps: usize| -> Vec<(Vec<P2>, usize)> {
                (0..n).filter_map(|r| Shape::place(isl, base + turn * r as f64 / n as f64, scale, steps, opt.size)).collect()
            };
            let fewest = |found: &[(Vec<P2>, usize)]| found.iter().map(|f| f.1).min().unwrap_or(usize::MAX);
            let mut lined = Vec::new();
            if let Some(base) = way.lined {
                lined = tries(base, 4, 8);
                for tilt in TILTS {
                    if fewest(&lined) > 0 {
                        lined.extend(tries(base + tilt.to_radians(), 4, 8));
                    }
                }
            }
            let mut found = Vec::new();
            if fewest(&lined) > 0 {
                found = tries(way.free, opt.rotations, 4);
                if found.iter().all(|f| f.1 > 0) {
                    // Some triangle always misses: look harder before giving up on it.
                    found.extend(tries(way.free, opt.rotations.max(8) * 4, 8));
                }
            }
            let stays = !lined.is_empty() && fewest(&lined) <= fewest(&found);
            if stays {
                found = lined;
            }
            let least = fewest(&found);
            (found.into_iter().filter(|f| f.1 == least).map(|(p, _)| Shape::new(isl, p, opt.padding)).collect(), stays)
        })
        .unzip();
    if shapes.iter().any(Vec::is_empty) {
        return None;
    }
    let run = |attempt: usize| pack_once(islands, &shapes, attempt, opt);
    // The first try that works wins, whichever thread finishes first.
    let threads = if cfg!(target_arch = "wasm32") { 1 } else { std::thread::available_parallelism().map_or(1, usize::from) };
    if threads == 1 || opt.pack_tries == 1 {
        return (0..opt.pack_tries).find_map(run).map(|points| Placed { points, lined });
    }
    let next = AtomicUsize::new(0);
    let winner = AtomicUsize::new(usize::MAX);
    let mut found: Vec<(usize, Vec<Vec<P2>>)> = std::thread::scope(|scope| {
        let work = || {
            let mut found = Vec::new();
            loop {
                let i = next.fetch_add(1, Ordering::Relaxed);
                if i >= opt.pack_tries || i > winner.load(Ordering::Relaxed) {
                    return found;
                }
                if let Some(p) = run(i) {
                    winner.fetch_min(i, Ordering::Relaxed);
                    found.push((i, p));
                }
            }
        };
        let handles: Vec<_> = (0..threads.min(opt.pack_tries)).map(|_| scope.spawn(work)).collect();
        handles.into_iter().flat_map(|h| h.join().expect("packing thread")).collect()
    });
    found.sort_by_key(|f| f.0);
    found.into_iter().next().map(|f| Placed { points: f.1, lined })
}

/// Place every chart in one order, each as low as it goes. `attempt` picks the order.
fn pack_once(islands: &[Island], shapes: &[Vec<Shape>], attempt: usize, opt: &TexelUvOptions) -> Option<Vec<Vec<P2>>> {
    let size = opt.size as usize;
    let mut seed = attempt as u64 * 1_000_003;
    let mut order: Vec<(f64, usize)> = shapes
        .iter()
        .enumerate()
        .map(|(i, s)| {
            let s0 = &s[0];
            let key = match attempt % 3 {
                0 => (s0.w * s0.h) as f64,
                1 => s0.w.max(s0.h) as f64,
                _ => s0.cells.len() as f64,
            };
            (if attempt < 3 { key } else { key * (0.6 + 0.8 * noise(&mut seed)) }, i)
        })
        .collect();
    order.sort_by(|a, b| b.0.total_cmp(&a.0).then(a.1.cmp(&b.1)));
    let mut atlas = Atlas::new(size);
    let mut out = vec![Vec::new(); islands.len()];
    for (_, i) in order {
        let mut best: Option<(usize, usize, usize)> = None;
        for (k, s) in shapes[i].iter().enumerate() {
            if let Some((x, y)) = atlas.find(s, best.map_or(size + 1, |b| b.0)) {
                best = Some((y + s.h, x, k));
            }
        }
        let (top, x, k) = best?;
        let s = &shapes[i][k];
        let y = top - s.h;
        atlas.add(s, &islands[i], x, y, opt.padding);
        out[i] = s.pts.iter().map(|p| [p[0] + x as f64, p[1] + y as f64]).collect();
    }
    Some(out)
}

// ---------------------------------------------------------------------------------------------
// Public entry points

/// Give `mesh` (triangles only) new UVs. Positions, triangle order and materials are untouched.
///
/// Fails, leaving the mesh as it was, if the charts do not fit at the asked density or if
/// [`verify_layout`] finds a broken requirement in the result.
pub fn unwrap_texels(mesh: &mut PolyMesh, opt: &TexelUvOptions) -> Result<TexelUvReport, String> {
    unwrap(mesh, opt, None)
}

/// [`unwrap_texels`], with each chart turned so that the lines painted on it follow the pixel grid.
///
/// The layout without the paint is made first. The lined-up one replaces it only if it leaves no more
/// triangles without a texel and costs at most a few percent of texel density; the charts with the faintest
/// lines are let go until it does.
pub fn unwrap_texels_to_paint(mesh: &mut PolyMesh, opt: &TexelUvOptions, guide: &PaintGuide) -> Result<TexelUvReport, String> {
    if guide.corners.len() != mesh.faces.len() {
        return Err("unwrap: the paint guide needs one set of corners per triangle".into());
    }
    unwrap(mesh, opt, Some(guide))
}

/// A layout that passed its own check.
struct Layout {
    /// Texels per normalized unit.
    scale: f64,
    placed: Placed,
    /// Per triangle, as written.
    uvs: Vec<[[f32; 2]; 3]>,
    check: LayoutCheck,
}

fn unwrap(mesh: &mut PolyMesh, opt: &TexelUvOptions, guide: Option<&PaintGuide>) -> Result<TexelUvReport, String> {
    opt.validate()?;
    if mesh.faces.is_empty() {
        return Err("unwrap: empty mesh".into());
    }
    if mesh.faces.iter().any(|f| f.verts.len() != 3) {
        return Err("unwrap: every face must be a triangle".into());
    }
    let area: f64 = (0..mesh.faces.len()).map(|f| mesh.face_area(f)).sum();
    if !area.is_finite() || area <= 0.0 {
        return Err("unwrap: the mesh has no surface area".into());
    }
    let norm = 1.0 / area.sqrt();
    let size = f64::from(opt.size);
    let topo = Topology::new(mesh, norm);
    let likely = opt.density.map_or(size * 0.75, |d| d / norm);
    let (islands, joined) = make_charts(&topo, opt, 0.02 / likely);
    let free: Vec<Turn> = islands.iter().map(|i| Turn { free: tightest_box(&i.uv, &i.outline).0, lined: None }).collect();

    // `scale` is texels per normalized unit; its square over the texel count is the used share.
    let try_scale = |turns: &[Turn], scale: f64| pack(&islands, turns, scale, opt).map(|p| (scale, p));
    // Step down from `start` until the charts fit, then back up in ever smaller steps.
    let search = |turns: &[Turn], start: f64, lowest: f64, mut step: f64| {
        let mut best = None;
        let mut scale = start;
        while best.is_none() && scale > lowest {
            best = try_scale(turns, scale);
            if best.is_none() {
                scale /= step;
            }
        }
        while step > 1.003 {
            step = step.sqrt();
            while let Some((s, _)) = &best {
                let next = s * step;
                if next > size {
                    break;
                }
                let Some(found) = try_scale(turns, next) else { break };
                best = Some(found);
            }
        }
        best
    };
    let full_search = || search(&free, size * 0.70, 1.0, 1.10);
    let first = match opt.density {
        None => full_search().ok_or("unwrap: the charts do not fit; use a larger size or less padding")?,
        Some(d) => match try_scale(&free, d / norm) {
            Some(found) => found,
            None => {
                let hint = full_search().map_or_else(String::new, |(s, _)| format!("; the highest density found is {:.2}", s * norm));
                return Err(format!("unwrap: the charts do not fit at {d} texels per unit{hint}"));
            }
        },
    };

    let old: Vec<Vec<[f32; 2]>> = mesh.faces.iter().map(|f| f.uvs.clone()).collect();
    let snap = |v: f64| ((v / size * UV_GRID).round() / UV_GRID) as f32;
    let mut settle = |turns: &[Turn], (mut scale, mut placed): (f64, Placed)| -> Result<Layout, String> {
        let mut tries = 0;
        loop {
            let mut uvs = vec![[[0.0f32; 2]; 3]; topo.tri.len()];
            for (isl, pts) in islands.iter().zip(&placed.points) {
                for (&f, c) in isl.faces.iter().zip(&isl.corners) {
                    uvs[f] = c.map(|i| [snap(pts[i][0]), snap(pts[i][1])]);
                }
            }
            for (f, uv) in mesh.faces.iter_mut().zip(&uvs) {
                f.uvs = uv.to_vec();
            }
            let check = verify_layout(mesh, opt.size)?;
            let failures = check.failures(opt.padding);
            if failures.is_empty() {
                return Ok(Layout { scale, placed, uvs, check });
            }
            // An edge can land exactly on a texel centre. A hair's change of scale moves it off.
            tries += 1;
            let again = if tries < 6 { try_scale(turns, scale * (1.0 - 1e-5)) } else { None };
            let Some(found) = again else {
                return Err(format!("unwrap: the layout failed its own check: {}", failures.join("; ")));
            };
            (scale, placed) = found;
        }
    };
    let made = settle(&free, first).map(|plain| match guide {
        None => (plain, None),
        Some(guide) => {
            let lines = chart_lines(&islands, guide, likely);
            let (layout, report) = line_up(&islands, &topo, &free, &lines, plain, norm, |turns, before| {
                let found = match opt.density {
                    None => search(turns, before, before * (1.0 - MAX_DENSITY_COST), 1.01),
                    Some(_) => try_scale(turns, before),
                };
                settle(turns, found?).ok()
            });
            (layout, Some(report))
        }
    });
    let (Layout { scale, uvs, check: layout, .. }, lines) = match made {
        Ok(done) => done,
        Err(e) => {
            for (f, uv) in mesh.faces.iter_mut().zip(old) {
                f.uvs = uv;
            }
            return Err(e);
        }
    };
    for (f, uv) in mesh.faces.iter_mut().zip(&uvs) {
        f.uvs = uv.to_vec();
    }

    let (mut density, mut stretch_sum, mut stretch_max) = (Vec::new(), 0.0, 1.0f64);
    let mut zero_area = Vec::new();
    for (f, face) in mesh.faces.iter().enumerate() {
        let t = [0, 1, 2].map(|k| face.uvs[k].map(|v| f64::from(v) * size));
        let p = [0, 1, 2].map(|k| mesh.verts[face.verts[k]]);
        let Some((big, small)) = triangle_scales(p, t) else {
            zero_area.push(f);
            continue;
        };
        let a = mesh.face_area(f);
        density.push(((big * small).sqrt(), a));
        let ratio = big / small.max(1e-12);
        stretch_sum += ratio * a;
        stretch_max = stretch_max.max(ratio);
    }
    density.sort_by(|a, b| a.0.total_cmp(&b.0));
    let half = density.iter().map(|d| d.1).sum::<f64>() * 0.5;
    let mut seen = 0.0;
    let median = density
        .iter()
        .find(|d| {
            seen += d.1;
            seen >= half
        })
        .map_or(0.0, |d| d.0);
    let seams: Vec<usize> = (0..joined.len()).filter(|&h| !joined[h] && topo.mate[h].is_some_and(|m| h < m)).collect();
    Ok(TexelUvReport {
        options: opt.clone(),
        triangles: mesh.faces.len(),
        target_density: scale * norm,
        texel_density: Spread {
            min: density.first().map_or(0.0, |d| d.0),
            median,
            max: density.last().map_or(0.0, |d| d.0),
        },
        stretch_mean: stretch_sum / (2.0 * half).max(1e-300),
        stretch_max,
        seam_edges: seams.len(),
        seam_length: seams.iter().map(|&h| topo.edge_len(h)).sum::<f64>() / norm,
        zero_area_triangles: zero_area,
        layout,
        lines,
    })
}

/// Read the paint under every chart, at about the size its texels will have.
fn chart_lines(islands: &[Island], guide: &PaintGuide, scale: f64) -> Vec<Lines> {
    let charts: Vec<Vec<Tile>> = islands
        .iter()
        .map(|isl| {
            let flat = |c: &[usize; 3]| c.map(|i| isl.uv[i].map(|v| v * scale));
            isl.faces.iter().zip(&isl.corners).map(|(&f, c)| Tile { p: guide.corners[f], t: flat(c) }).collect()
        })
        .collect();
    measure(guide.paint, &charts)
}

/// How far a placed chart was turned, in degrees.
fn turned_by(isl: &Island, pts: &[P2]) -> f64 {
    let far = |i: usize| (isl.uv[i][0] - isl.uv[0][0]).hypot(isl.uv[i][1] - isl.uv[0][1]);
    let k = (0..isl.uv.len()).max_by(|&a, &b| far(a).total_cmp(&far(b))).unwrap_or(0);
    let angle = |p: &[P2]| (p[k][1] - p[0][1]).atan2(p[k][0] - p[0][0]);
    (angle(pts) - angle(&isl.uv)).to_degrees()
}

/// Turn the charts that have clear lines onto the grid, as many as the limits allow. `plain` is the layout
/// made without the paint; `make` packs a set of turns near its scale.
fn line_up(
    islands: &[Island],
    topo: &Topology,
    free: &[Turn],
    lines: &[Lines],
    plain: Layout,
    norm: f64,
    mut make: impl FnMut(&[Turn], f64) -> Option<Layout>,
) -> (Layout, LineReport) {
    let found: Vec<(f64, f64)> = lines.iter().map(|l| l.main().unwrap_or((0.0, 0.0))).collect();
    let clear = |i: usize| found[i].1 >= CLEAR_LINES && lines[i].texels() >= MIN_TEXELS && lines[i].contrast() >= MIN_CONTRAST;
    // Most visible first: the longest, strongest lines show the worst teeth.
    let mut order: Vec<usize> = (0..islands.len()).filter(|&i| clear(i)).collect();
    let visible = |i: usize| found[i].1 * lines[i].weight();
    order.sort_by(|&a, &b| visible(b).total_cmp(&visible(a)).then(a.cmp(&b)));

    let mut attempt = |keep: usize| -> Option<Layout> {
        let mut turns = free.to_vec();
        for &i in &order[..keep] {
            turns[i].lined = Some(-found[i].0.to_radians());
        }
        make(&turns, plain.scale).filter(|l| {
            l.scale >= plain.scale * (1.0 - MAX_DENSITY_COST) && l.check.unowned_triangles.len() <= plain.check.unowned_triangles.len()
        })
    };
    // All of them if that works; otherwise halve in on how many can stay.
    let (mut good, mut bad) = (0, order.len() + 1);
    let mut best = None;
    let mut next = order.len();
    for _ in 0..6 {
        if next <= good {
            break;
        }
        match attempt(next) {
            Some(l) => (good, best) = (next, Some(l)),
            None => bad = next,
        }
        next = (good + bad) / 2;
    }

    let on_grid = |l: &Layout| {
        let all: f64 = lines.iter().map(Lines::weight).sum();
        let on: f64 = islands.iter().zip(&l.placed.points).zip(lines).map(|((i, p), l)| l.on_grid(turned_by(i, p))).sum();
        if all > 0.0 { on / all } else { 0.0 }
    };
    let (edges_on_grid_before, density_before, unowned_before) = (on_grid(&plain), plain.scale * norm, plain.check.unowned_triangles.len());
    let layout = best.unwrap_or(plain);
    let mut result = vec![LineResult::NoLines; islands.len()];
    for (rank, &i) in order.iter().enumerate() {
        result[i] = match (rank < good, layout.placed.lined[i]) {
            (true, true) => LineResult::LinedUp,
            (true, false) => LineResult::ReleasedForTexels,
            (false, _) => LineResult::ReleasedForDensity,
        };
    }
    let share: Vec<f64> = islands.iter().map(|i| i.faces.iter().map(|&f| topo.area[f]).sum()).collect();
    let count = |r: LineResult| result.iter().filter(|&&x| x == r).count();
    let area = |fits: &dyn Fn(LineResult) -> bool| (0..islands.len()).filter(|&i| fits(result[i])).fold(0.0, |sum, i| sum + share[i]);
    let mut charts: Vec<ChartLines> = (0..islands.len())
        .map(|i| ChartLines {
            first_triangle: islands[i].faces[0],
            triangles: islands[i].faces.len(),
            surface_share: share[i],
            strength: found[i].1,
            contrast: lines[i].contrast(),
            measured_texels: lines[i].texels(),
            result: result[i],
        })
        .collect();
    charts.sort_by(|a, b| b.surface_share.total_cmp(&a.surface_share).then(a.first_triangle.cmp(&b.first_triangle)));
    let report = LineReport {
        charts_lined_up: count(LineResult::LinedUp),
        surface_share: area(&|r| r == LineResult::LinedUp),
        charts_with_lines: order.len(),
        surface_with_lines: area(&|r| r != LineResult::NoLines),
        released_for_texels: count(LineResult::ReleasedForTexels),
        released_for_density: count(LineResult::ReleasedForDensity),
        edges_on_grid_before,
        edges_on_grid: on_grid(&layout),
        density_before,
        unowned_before,
        density_cost: 1.0 - layout.scale * norm / density_before,
        clear_lines: CLEAR_LINES,
        max_density_cost: MAX_DENSITY_COST,
        charts,
    };
    (layout, report)
}

/// Measure the UVs on a triangle mesh at `size` texels, from the coordinates alone.
///
/// Coordinates are read to 2^-24 and every claim and overlap test is exact from there.
pub fn verify_layout(mesh: &PolyMesh, size: u32) -> Result<LayoutCheck, String> {
    if size == 0 || size > MAX_SIZE {
        return Err(format!("unwrap: size must be 1 to {MAX_SIZE} texels"));
    }
    // Texel centre (i + 0.5) / size becomes the integer (2i + 1) * ONE.
    const ONE: i64 = 1 << 24;
    let unit = 2 * i64::from(size);
    type I2 = [i64; 2];
    let side = |o: I2, a: I2, b: I2| -> i128 {
        i128::from(a[0] - o[0]) * i128::from(b[1] - o[1]) - i128::from(a[1] - o[1]) * i128::from(b[0] - o[0])
    };
    let nf = mesh.faces.len();
    let mut tris: Vec<[I2; 3]> = Vec::with_capacity(nf);
    let mut inside_unit_square = true;
    for f in &mesh.faces {
        if f.verts.len() != 3 || f.uvs.len() != 3 {
            return Err("unwrap: every face must be a triangle with UVs".into());
        }
        let mut t = [[0i64; 2]; 3];
        for (corner, uv) in t.iter_mut().zip(&f.uvs) {
            for (out, &v) in corner.iter_mut().zip(uv) {
                let v = f64::from(v);
                if !v.is_finite() || v.abs() > 64.0 {
                    return Err("unwrap: UV out of range".into());
                }
                inside_unit_square &= (0.0..=1.0).contains(&v);
                *out = (v * ONE as f64).round() as i64 * unit;
            }
        }
        tris.push(t);
    }

    // Charts: triangles that share an edge in 3D and in the texture.
    let mut chart: Vec<usize> = (0..nf).collect();
    fn find(p: &mut [usize], mut i: usize) -> usize {
        while p[i] != i {
            p[i] = p[p[i]];
            i = p[i];
        }
        i
    }
    let mut edges: HashMap<[(usize, I2); 2], Vec<usize>> = HashMap::new();
    for (f, t) in tris.iter().enumerate() {
        let v = &mesh.faces[f].verts;
        for k in 0..3 {
            let l = (k + 1) % 3;
            let mut e = [(v[k], t[k]), (v[l], t[l])];
            e.sort_unstable();
            edges.entry(e).or_default().push(f);
        }
    }
    for faces in edges.values() {
        for &g in &faces[1..] {
            let (a, b) = (find(&mut chart, faces[0]), find(&mut chart, g));
            chart[a.max(b)] = a.min(b);
        }
    }
    let chart: Vec<usize> = (0..nf).map(|f| find(&mut chart, f)).collect();
    let mut members: BTreeMap<usize, Vec<usize>> = BTreeMap::new();
    for (f, &c) in chart.iter().enumerate() {
        members.entry(c).or_default().push(f);
    }

    let turn: Vec<i32> = tris.iter().map(|t| side(t[0], t[1], t[2]).signum() as i32).collect();
    let mut mirrored_charts = 0;
    let mut flipped_triangles = Vec::new();
    for faces in members.values() {
        let sum: f64 = faces.iter().map(|&f| side(tris[f][0], tris[f][1], tris[f][2]) as f64).sum();
        mirrored_charts += usize::from(sum < 0.0);
        let main = if sum < 0.0 { -1 } else { 1 };
        flipped_triangles.extend(faces.iter().copied().filter(|&f| turn[f] == -main));
    }
    flipped_triangles.sort_unstable();

    // Texel centres.
    let n = size as usize;
    let mut count = vec![0u32; n * n];
    let mut owner = vec![usize::MAX; n * n];
    let mut unowned_triangles = Vec::new();
    let mut covered = 0.0;
    let full = (ONE * unit) as f64;
    for (f, t) in tris.iter().enumerate() {
        covered += side(t[0], t[1], t[2]).unsigned_abs() as f64 * 0.5 / full / full;
        let mut owns = false;
        if turn[f] != 0 {
            let s = i128::from(turn[f]);
            let range = |c: usize| {
                let (lo, hi) = (t.iter().map(|p| p[c]).min().unwrap_or(0), t.iter().map(|p| p[c]).max().unwrap_or(0));
                (lo.div_euclid(2 * ONE).max(0), hi.div_euclid(2 * ONE).min(i64::from(size) - 1))
            };
            let ((x0, x1), (y0, y1)) = (range(0), range(1));
            for y in y0..=y1 {
                for x in x0..=x1 {
                    let p = [(2 * x + 1) * ONE, (2 * y + 1) * ONE];
                    let least = (0..3).map(|k| s * side(t[k], t[(k + 1) % 3], p)).min().unwrap_or(-1);
                    if least >= 0 {
                        let i = y as usize * n + x as usize;
                        count[i] += 1;
                        owner[i] = chart[f];
                        owns |= least > 0;
                    }
                }
            }
        }
        if !owns {
            unowned_triangles.push(f);
        }
    }

    // Overlapping pairs: two triangles are apart exactly when an edge of one has the other
    // wholly on its far side.
    let apart = |a: usize, b: usize| {
        let s = i128::from(turn[a]);
        (0..3).any(|k| (0..3).all(|j| s * side(tris[a][k], tris[a][(k + 1) % 3], tris[b][j]) <= 0))
    };
    let range = |f: usize, c: usize| {
        let t = &tris[f];
        (t[0][c].min(t[1][c]).min(t[2][c]), t[0][c].max(t[1][c]).max(t[2][c]))
    };
    let mut order: Vec<usize> = (0..nf).filter(|&f| turn[f] != 0).collect();
    order.sort_by_key(|&f| (range(f, 0).0, f));
    let mut overlapping_triangle_pairs = 0;
    for (i, &a) in order.iter().enumerate() {
        let (ax, ay) = (range(a, 0), range(a, 1));
        for &b in &order[i + 1..] {
            if range(b, 0).0 >= ax.1 {
                break;
            }
            let by = range(b, 1);
            if by.0 < ay.1 && ay.0 < by.1 && !apart(a, b) && !apart(b, a) {
                overlapping_triangle_pairs += 1;
            }
        }
    }

    // Distance between charts, over outline edges only.
    let texel = |p: I2| [p[0] as f64 / (2 * ONE) as f64, p[1] as f64 / (2 * ONE) as f64];
    let mut outline: Vec<(P2, P2, usize, f64, f64)> = edges
        .iter()
        .filter(|(_, f)| f.len() == 1)
        .map(|(e, f)| {
            let (a, b) = (texel(e[0].1), texel(e[1].1));
            (a, b, chart[f[0]], a[0].min(b[0]), a[0].max(b[0]))
        })
        .collect();
    outline.sort_by(|a, b| a.3.total_cmp(&b.3));
    let mut gap = f64::INFINITY;
    for (i, a) in outline.iter().enumerate() {
        for b in &outline[i + 1..] {
            if b.3 - a.4 > gap {
                break;
            }
            if a.2 != b.2 {
                gap = gap.min(segment_distance(a.0, a.1, b.0, b.1));
            }
        }
    }
    let mut free: Option<usize> = None;
    if members.len() > 1 {
        let mut nearest = 9i64;
        for y in 0..n as i64 {
            for x in 0..n as i64 {
                let o = owner[y as usize * n + x as usize];
                if o == usize::MAX {
                    continue;
                }
                let reach = nearest - 1;
                for dy in 0..=reach {
                    for dx in -reach..=reach {
                        let (tx, ty) = (x + dx, y + dy);
                        if (0..n as i64).contains(&tx) && (0..n as i64).contains(&ty) {
                            let p = owner[ty as usize * n + tx as usize];
                            if p != usize::MAX && p != o {
                                nearest = nearest.min(dx.abs().max(dy));
                            }
                        }
                    }
                }
            }
        }
        free = Some(nearest.max(1) as usize - 1);
    }

    Ok(LayoutCheck {
        charts: members.len(),
        single_triangle_charts: members.values().filter(|m| m.len() == 1).count(),
        double_claimed_texels: count.iter().filter(|&&c| c > 1).count(),
        overlapping_triangle_pairs,
        min_chart_gap_texels: gap.is_finite().then_some(gap),
        min_free_texels_between_charts: free,
        unowned_triangles,
        mirrored_charts,
        flipped_triangles,
        inside_unit_square,
        used_share: covered,
        claimed_share: count.iter().filter(|&&c| c > 0).count() as f64 / (n * n) as f64,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::f64::consts::TAU;

    fn mesh(verts: &[[f64; 3]], tris: &[[usize; 3]]) -> PolyMesh {
        let mut m = PolyMesh::new();
        for v in verts {
            m.add_vert(Vec3::new(v[0], v[1], v[2]));
        }
        for t in tris {
            m.add_face(SmallVec::from_slice(t), 0, None);
        }
        m
    }

    /// A grid of quads, each cut in two. `wrap` joins the last column or row to the first.
    fn grid(nu: usize, nv: usize, wrap: [bool; 2], at: impl Fn(f64, f64) -> [f64; 3]) -> PolyMesh {
        let (cu, cv) = (nu + usize::from(!wrap[0]), nv + usize::from(!wrap[1]));
        let mut verts = Vec::new();
        for j in 0..cv {
            for i in 0..cu {
                verts.push(at(i as f64 / nu as f64, j as f64 / nv as f64));
            }
        }
        let id = |i: usize, j: usize| (j % cv) * cu + i % cu;
        let mut tris = Vec::new();
        for j in 0..nv {
            for i in 0..nu {
                tris.push([id(i, j), id(i + 1, j), id(i + 1, j + 1)]);
                tris.push([id(i, j), id(i + 1, j + 1), id(i, j + 1)]);
            }
        }
        mesh(&verts, &tris)
    }

    fn torus() -> PolyMesh {
        grid(20, 10, [true, true], |u, v| {
            let r = 1.0 + 0.35 * (TAU * v).cos();
            [r * (TAU * u).cos(), r * (TAU * u).sin(), 0.35 * (TAU * v).sin()]
        })
    }

    fn tube() -> PolyMesh {
        grid(16, 5, [true, false], |u, v| [0.4 * (TAU * u).cos(), 0.4 * (TAU * u).sin(), 2.0 * v])
    }

    fn bumpy_sphere() -> PolyMesh {
        grid(18, 12, [true, false], |u, v| {
            let t = 0.02 + v * 3.1;
            let r = 1.0 + 0.2 * (3.0 * TAU * u).sin() * t.sin();
            [r * t.sin() * (TAU * u).cos(), r * t.sin() * (TAU * u).sin(), -t.cos()]
        })
    }

    /// Enough packing effort for a test.
    fn quick(size: u32, padding: f64) -> TexelUvOptions {
        TexelUvOptions { size, padding, rotations: 4, pack_tries: 3, ..Default::default() }
    }

    fn check(m: &mut PolyMesh, opt: &TexelUvOptions) -> TexelUvReport {
        let before = (m.verts.clone(), m.faces.iter().map(|f| f.verts.clone()).collect::<Vec<_>>());
        let r = unwrap_texels(m, opt).expect("unwrap");
        assert_eq!(before, (m.verts.clone(), m.faces.iter().map(|f| f.verts.clone()).collect()));
        let l = verify_layout(m, opt.size).expect("verify");
        assert!(l.failures(opt.padding).is_empty(), "{:?}", l.failures(opt.padding));
        assert_eq!(l.unowned_triangles, r.layout.unowned_triangles);
        r
    }

    #[test]
    fn closed_and_open_shapes_meet_every_requirement() {
        for (name, mut m) in [("torus", torus()), ("tube", tube()), ("sphere", bumpy_sphere())] {
            for (size, padding) in [(128, 2.0), (64, 1.0), (100, 1.5)] {
                let opt = quick(size, padding);
                let r = check(&mut m, &opt);
                assert!(r.texel_density.max / r.texel_density.min <= opt.max_stretch.powi(2) * 1.05, "{:?}", r.texel_density);
                assert!(r.layout.used_share > 0.4, "{name} {size}: {}", r.layout.used_share);
                assert!(r.layout.charts <= m.faces.len() / 8, "{name}: {} charts", r.layout.charts);
                // The sphere's polar triangles are smaller than a texel.
                assert!(size < 128 || name == "sphere" || r.layout.unowned_triangles.is_empty(), "{name}");
            }
        }
    }

    #[test]
    fn a_tube_opens_along_one_cut() {
        let mut m = tube();
        let r = check(&mut m, &TexelUvOptions { max_span: 2.0, ..quick(64, 2.0) });
        assert_eq!(r.layout.charts, 1);
        assert_eq!(r.seam_edges, 5);
    }

    #[test]
    fn same_input_gives_the_same_bits() {
        let run = || {
            let mut m = bumpy_sphere();
            unwrap_texels(&mut m, &TexelUvOptions { pack_tries: 8, ..quick(64, 1.0) }).expect("unwrap");
            m.faces.iter().flat_map(|f| f.uvs.iter().flatten().map(|v| v.to_bits()).collect::<Vec<_>>()).collect::<Vec<_>>()
        };
        assert_eq!(run(), run());
    }

    #[test]
    fn edges_shared_by_four_triangles_are_handled() {
        // Two square sheets crossing along the y axis.
        let mut m = mesh(
            &[[0., 0., 0.], [0., 1., 0.], [1., 0., 0.], [-1., 0., 0.], [0., 0., 1.], [0., 0., -1.]],
            &[[0, 2, 1], [0, 1, 3], [0, 4, 1], [0, 1, 5]],
        );
        let r = check(&mut m, &TexelUvOptions { max_span: 2.0, ..quick(64, 2.0) });
        assert_eq!(r.layout.charts, 2);
    }

    #[test]
    fn slivers_and_empty_triangles_are_listed_not_hidden() {
        let mut m = mesh(
            &[[0., 0., 0.], [1., 0., 0.], [0., 1., 0.], [3., 0., 0.], [3.5, 0., 0.], [3.2, 1e-5, 0.], [4., 0., 0.], [5., 0., 0.], [6., 0., 0.]],
            &[[0, 1, 2], [3, 4, 5], [6, 7, 8]],
        );
        let r = check(&mut m, &TexelUvOptions { max_span: 2.0, ..quick(64, 2.0) });
        assert_eq!(r.layout.unowned_triangles, vec![1, 2]);
        assert_eq!(r.zero_area_triangles, vec![2]);
    }

    #[test]
    fn a_fixed_density_is_kept_or_refused() {
        let mut m = tube();
        let opt = TexelUvOptions { density: Some(20.0), ..quick(128, 2.0) };
        let r = check(&mut m, &opt);
        assert!((r.texel_density.median - 20.0).abs() < 0.5, "{:?}", r.texel_density);
        let uvs = m.faces[0].uvs.clone();
        let err = unwrap_texels(&mut m, &TexelUvOptions { density: Some(4000.0), ..opt }).expect_err("too dense");
        assert!(err.contains("do not fit") && err.contains("highest density"), "{err}");
        assert_eq!(m.faces[0].uvs, uvs);
    }

    #[test]
    fn bad_settings_are_refused() {
        for opt in [
            TexelUvOptions { size: 0, ..Default::default() },
            TexelUvOptions { padding: f64::NAN, ..Default::default() },
            TexelUvOptions { density: Some(0.0), ..Default::default() },
            TexelUvOptions { max_stretch: 0.5, ..Default::default() },
            TexelUvOptions { pack_tries: 0, ..Default::default() },
        ] {
            assert!(unwrap_texels(&mut tube(), &opt).is_err(), "{opt:?}");
        }
        assert!(unwrap_texels(&mut PolyMesh::new(), &TexelUvOptions::default()).is_err());
    }

    /// Two separate triangles with given UVs, in texels of a 16 px atlas.
    fn two(a: [[f32; 2]; 3], b: [[f32; 2]; 3]) -> LayoutCheck {
        let mut m = mesh(
            &[[0., 0., 0.], [1., 0., 0.], [0., 1., 0.], [5., 0., 0.], [6., 0., 0.], [5., 1., 0.]],
            &[[0, 1, 2], [3, 4, 5]],
        );
        for (f, t) in m.faces.iter_mut().zip([a, b]) {
            f.uvs = t.iter().map(|p| [p[0] / 16.0, p[1] / 16.0]).collect();
        }
        verify_layout(&m, 16).expect("verify")
    }

    #[test]
    fn the_checker_catches_bad_layouts() {
        let base = [[1., 1.], [5., 1.], [1., 5.]];
        let good = two(base, [[8., 1.], [12., 1.], [8., 5.]]);
        assert!(good.failures(2.0).is_empty(), "{good:?}");
        assert_eq!(good.min_chart_gap_texels, Some(3.0));

        let overlap = two(base, [[2., 1.], [6., 1.], [2., 5.]]);
        assert!(overlap.double_claimed_texels > 0);
        assert_eq!(overlap.overlapping_triangle_pairs, 1);
        assert_eq!(overlap.min_chart_gap_texels, Some(0.0));

        let same = two(base, base);
        assert_eq!(same.overlapping_triangle_pairs, 1);

        let close = two(base, [[6., 1.], [10., 1.], [6., 5.]]);
        assert_eq!(close.min_chart_gap_texels, Some(1.0));
        assert!(!close.failures(2.0).is_empty());

        let mirrored = two(base, [[8., 1.], [8., 5.], [12., 1.]]);
        assert_eq!(mirrored.mirrored_charts, 1);
        assert!(!mirrored.failures(2.0).is_empty());

        let outside = two(base, [[14., 1.], [18., 1.], [14., 5.]]);
        assert!(!outside.inside_unit_square);

        let tiny = two(base, [[8., 1.], [8.3, 1.], [8., 1.3]]);
        assert_eq!(tiny.unowned_triangles, vec![1]);
    }

    #[test]
    fn the_checker_sees_a_chart_folded_over_itself() {
        // A flat fan whose last triangle swings back over the first: no triangle is flipped.
        let turn = |d: f64| [(d.to_radians().cos() * 3.0 + 8.0) as f32 / 16.0, (d.to_radians().sin() * 3.0 + 8.0) as f32 / 16.0];
        let n = 5;
        let verts: Vec<[f64; 3]> = (0..=n + 1).map(|i| [i as f64, (i * i) as f64, 1.0]).collect();
        let tris: Vec<[usize; 3]> = (0..n).map(|i| [0, i + 1, i + 2]).collect();
        let mut m = mesh(&verts, &tris);
        for (i, f) in m.faces.iter_mut().enumerate() {
            f.uvs = vec![[0.5, 0.5], turn(80.0 * i as f64), turn(80.0 * (i + 1) as f64)];
        }
        let l = verify_layout(&m, 16).expect("verify");
        assert_eq!((l.charts, l.mirrored_charts, l.flipped_triangles.len()), (1, 0, 0));
        assert_eq!(l.overlapping_triangle_pairs, 1);
        assert!(l.double_claimed_texels > 0);
    }

    // ---- paint -----------------------------------------------------------------------------

    /// A file of `m` painted with stripes; `uv` gives each corner its place across (u) and along them.
    fn painted(m: &PolyMesh, uv: impl Fn(usize, Vec3) -> [f64; 2], colors: [[u8; 3]; 2]) -> Vec<u8> {
        use crate::mesh::{Material, Texture};
        let mut m = m.clone();
        let rgb: Vec<u8> = (0..128 * 128).flat_map(|i| colors[i % 128 / 8 % 2]).collect();
        let png = crate::render::encode_png_rgb(128, 128, &rgb);
        let tex = Texture { name: "stripes".into(), mime: "image/png", data: png.into(), sampler: [9728, 9728, 0, 0] };
        m.assign_material(Material { name: "paint".into(), base_color_tex: Some(tex), ..Default::default() }, None);
        for f in 0..m.faces.len() {
            m.faces[f].uvs = m.faces[f].verts.iter().map(|&v| uv(f, m.verts[v]).map(|x| x as f32)).collect();
        }
        let opt = crate::GlbOptions::new(true, crate::Unit::Meter);
        crate::export_opts::write_glb_bytes_opts(&m, &opt).expect("glb")
    }

    const DARK_AND_LIGHT: [[u8; 3]; 2] = [[70, 50, 40], [210, 190, 160]];

    fn corners_of(glb: &[u8]) -> Vec<[Vec3; 3]> {
        let raw = crate::import::read_glb_bytes_with_opts(glb, Some(false)).expect("read");
        raw.faces.iter().map(|f| [0, 1, 2].map(|k| raw.verts[f.verts[k]])).collect()
    }

    fn unwrap_to(m: &mut PolyMesh, opt: &TexelUvOptions, glb: &[u8]) -> TexelUvReport {
        let paint = PaintedMesh::read(glb, 0.05).expect("paint");
        let corners = corners_of(glb);
        let r = unwrap_texels_to_paint(m, opt, &PaintGuide { paint: &paint, corners: &corners }).expect("unwrap");
        let l = verify_layout(m, opt.size).expect("verify");
        assert!(l.failures(opt.padding).is_empty(), "{:?}", l.failures(opt.padding));
        assert_eq!(l.unowned_triangles, r.layout.unowned_triangles);
        r
    }

    /// How far a 3D direction lies from the nearest pixel axis on a triangle, in degrees.
    fn off_grid(m: &PolyMesh, f: usize, d: Vec3) -> f64 {
        let p = [0, 1, 2].map(|k| m.verts[m.faces[f].verts[k]]);
        let t = [0, 1, 2].map(|k| m.faces[f].uvs[k].map(f64::from));
        let (e, g) = (p[1] - p[0], p[2] - p[0]);
        let (a, b, c, x, y) = (e.dot(e), e.dot(g), g.dot(g), e.dot(d), g.dot(d));
        let det = a * c - b * b;
        let (s, r) = ((c * x - b * y) / det, (a * y - b * x) / det);
        let way = [0, 1].map(|k| s * (t[1][k] - t[0][k]) + r * (t[2][k] - t[0][k]));
        let deg = way[1].atan2(way[0]).to_degrees().rem_euclid(90.0);
        deg.min(90.0 - deg)
    }

    /// A box with every side cut in 8, its stripes at `deg` to the sides' edges. Returns each triangle's stripe direction.
    fn striped_box(deg: f64, colors: [[u8; 3]; 2]) -> (PolyMesh, Vec<Vec3>, Vec<u8>) {
        let m = crate::primitives::make_box(1.0, 1.4, 0.8, 1).triangulated();
        let axes = |f: usize| {
            let n = m.face_normal(f);
            let u = if n.x.abs() > 0.5 { Vec3::Y } else { Vec3::X };
            (u, n.cross(u))
        };
        let (s, c) = deg.to_radians().sin_cos();
        let along: Vec<Vec3> = (0..m.faces.len()).map(|f| axes(f).0 * c + axes(f).1 * s).collect();
        let glb = painted(&m, |f, p| {
            let (u, v) = axes(f);
            [p.dot(v * c - u * s), p.dot(along[f])]
        }, colors);
        (m, along, glb)
    }

    /// Sides stay charts of their own.
    fn sides(size: u32) -> TexelUvOptions {
        TexelUvOptions { max_span: 0.65, rotations: 16, ..quick(size, 2.0) }
    }

    #[test]
    fn painted_stripes_end_up_along_the_pixels() {
        // Tilted rectangles pack badly; a fixed density with room to spare keeps that out of this test.
        let opt = TexelUvOptions { density: Some(22.0), ..sides(128) };
        for deg in [31.0, 10.0, 45.0, 78.0] {
            let (mut m, along, glb) = striped_box(deg, DARK_AND_LIGHT);
            let worst = |m: &PolyMesh| (0..along.len()).map(|f| off_grid(m, f, along[f])).fold(0.0, f64::max);
            let plain = unwrap_texels(&mut m, &opt).expect("unwrap");
            assert!(plain.lines.is_none());
            assert!(worst(&m) > 4.0 || deg == 45.0, "{deg}: without the paint they lie {}", worst(&m));
            let r = unwrap_to(&mut m, &opt, &glb);
            assert!(worst(&m) < 1.0, "{deg}: {} degrees off", worst(&m));
            let l = r.lines.expect("lines");
            assert_eq!((l.charts_lined_up, r.layout.charts), (6, 6), "{l:?}");
            assert!((l.surface_share - 1.0).abs() < 1e-9 && l.edges_on_grid > 0.8, "{l:?}");
        }
    }

    #[test]
    fn stripes_that_would_cost_too_much_density_are_let_go() {
        // Upright rectangles fill the atlas well. Tilted by their stripes they do not.
        let (mut m, along, glb) = striped_box(31.0, DARK_AND_LIGHT);
        let r = unwrap_to(&mut m, &sides(128), &glb);
        let l = r.lines.expect("lines");
        assert_eq!(l.charts_with_lines, 6);
        assert!(l.released_for_density > 0 && l.density_cost <= MAX_DENSITY_COST + 1e-9, "{l:?}");
        assert_eq!(l.charts_lined_up + l.released_for_density + l.released_for_texels, 6);
        for c in l.charts.iter().filter(|c| c.result == LineResult::LinedUp) {
            assert!(off_grid(&m, c.first_triangle, along[c.first_triangle]) < 1.0, "{c:?}");
        }
    }

    fn bits(m: &PolyMesh) -> Vec<u32> {
        m.faces.iter().flat_map(|f| f.uvs.iter().flatten().map(|v| v.to_bits()).collect::<Vec<_>>()).collect()
    }

    #[test]
    fn paint_without_lines_changes_nothing() {
        // One colour, and two that nobody can tell apart.
        for colors in [[[120, 90, 60]; 2], [[120, 90, 60], [121, 90, 60]]] {
            let (mut m, _, glb) = striped_box(31.0, colors);
            unwrap_texels(&mut m, &sides(64)).expect("unwrap");
            let before = bits(&m);
            let r = unwrap_to(&mut m, &sides(64), &glb);
            assert_eq!(bits(&m), before);
            let l = r.lines.expect("lines");
            assert_eq!((l.charts_lined_up, l.charts_with_lines, l.density_cost), (0, 0, 0.0));
        }
        // No texture at all, only the material's colour.
        let mut m = tube();
        let glb = crate::export_opts::write_glb_bytes_opts(&m, &crate::GlbOptions::new(true, crate::Unit::Meter)).expect("glb");
        unwrap_texels(&mut m, &quick(64, 1.0)).expect("unwrap");
        let before = bits(&m);
        assert_eq!(unwrap_to(&mut m, &quick(64, 1.0), &glb).lines.expect("lines").charts_lined_up, 0);
        assert_eq!(bits(&m), before);
    }

    #[test]
    fn planks_of_plain_materials_make_lines_too() {
        use crate::mesh::Material;
        // Planks of two materials without a texture, at an angle to a square sheet.
        let (s, c) = 31f64.to_radians().sin_cos();
        let mut planks = PolyMesh::new();
        let ids = [[0.2f32, 0.15, 0.1, 1.0], [0.8, 0.7, 0.6, 1.0]]
            .map(|color| planks.add_material(Material { name: format!("{color:?}"), color, ..Default::default() }));
        for i in -12..12i32 {
            let at = |a: f64, b: f64| Vec3::new(0.5 + a * c - b * s, 0.5 + a * s + b * c, 0.0);
            let (lo, hi) = (f64::from(i) * 0.08, f64::from(i + 1) * 0.08);
            let q = [at(-2.0, lo), at(2.0, lo), at(2.0, hi), at(-2.0, hi)].map(|p| planks.add_vert(p));
            for t in [[q[0], q[1], q[2]], [q[0], q[2], q[3]]] {
                planks.add_face(SmallVec::from_slice(&t), 0, None);
                planks.faces.last_mut().expect("face").mat_id = ids[i.rem_euclid(2) as usize];
            }
        }
        let opt = crate::GlbOptions::new(true, crate::Unit::Meter);
        let glb = crate::export_opts::write_glb_bytes_opts(&planks, &opt).expect("glb");
        // The last triangle has no area.
        let mut sheet = mesh(&[[0., 0., 0.], [1., 0., 0.], [1., 1., 0.], [0., 1., 0.], [2., 0., 0.], [3., 0., 0.], [4., 0., 0.]], &[[0, 1, 2], [0, 2, 3], [4, 5, 6]]);
        let paint = PaintedMesh::read(&glb, 0.05).expect("paint");
        let corners: Vec<[Vec3; 3]> =
            sheet.faces.iter().map(|f| [0, 1, 2].map(|k| sheet.verts[f.verts[k]]).map(|v| Vec3::new(v.x, v.z, -v.y))).collect();
        let opt = TexelUvOptions { max_span: 2.0, rotations: 16, ..quick(64, 2.0) };
        let r = unwrap_texels_to_paint(&mut sheet, &opt, &PaintGuide { paint: &paint, corners: &corners }).expect("unwrap");
        assert_eq!(r.lines.expect("lines").charts_lined_up, 1);
        assert!(off_grid(&sheet, 0, Vec3::new(c, s, 0.0)) < 1.0);
        assert_eq!(r.layout.unowned_triangles, vec![2]);
    }

    #[test]
    fn following_lines_never_costs_a_texel_or_much_density() {
        for (name, mut m) in [("torus", torus()), ("tube", tube()), ("sphere", bumpy_sphere())] {
            let glb = painted(&m, |_, p| [p.x * 1.3 + p.y * 0.8 + p.z * 0.4, 0.0], DARK_AND_LIGHT);
            for size in [128, 48, 24] {
                let opt = quick(size, 1.0);
                let r = unwrap_to(&mut m, &opt, &glb);
                let l = r.lines.clone().expect("lines");
                assert!(r.layout.unowned_triangles.len() <= l.unowned_before, "{name} {size}");
                assert!(l.density_cost <= MAX_DENSITY_COST + 1e-9, "{name} {size}: {}", l.density_cost);
                let again = bits(&m);
                unwrap_to(&mut m, &opt, &glb);
                assert_eq!(bits(&m), again, "{name} {size}");
            }
        }
    }

    #[test]
    fn the_faintest_lines_are_let_go_first() {
        // Four separate squares. The last has the strongest lines.
        let mut verts = Vec::new();
        let mut tris = Vec::new();
        for i in 0..4 {
            let x = 2.0 * i as f64;
            verts.extend([[x, 0., 0.], [x + 1., 0., 0.], [x + 1., 1., 0.], [x, 1., 0.]]);
            tris.extend([[4 * i, 4 * i + 1, 4 * i + 2], [4 * i, 4 * i + 2, 4 * i + 3]]);
        }
        let m = mesh(&verts, &tris);
        let topo = Topology::new(&m, 0.5);
        let opt = quick(64, 2.0);
        let (islands, _) = make_charts(&topo, &opt, 1e-4);
        let free = vec![Turn { free: 0.0, lined: None }; 4];
        let lines: Vec<Lines> = islands.iter().map(|i| Lines::one_way(30, 1e4 * (1 + i.faces[0]) as f64, 1000)).collect();
        let layout = |scale: f64, turns: &[Turn]| {
            let mut m = m.clone();
            unwrap_texels(&mut m, &opt).expect("unwrap");
            Layout {
                scale,
                placed: Placed { points: islands.iter().map(|i| i.uv.clone()).collect(), lined: turns.iter().map(|t| t.lined.is_some()).collect() },
                uvs: Vec::new(),
                check: verify_layout(&m, 64).expect("verify"),
            }
        };
        for fits in 0..=4 {
            let (_, r) = line_up(&islands, &topo, &free, &lines, layout(40.0, &free), 0.5, |turns, scale| {
                let n = turns.iter().filter(|t| t.lined.is_some()).count();
                Some(layout(if n > fits { scale * 0.9 } else { scale * 0.99 }, turns))
            });
            assert_eq!((r.charts_lined_up, r.released_for_density), (fits, 4 - fits));
            for c in &r.charts {
                assert_eq!(c.result == LineResult::LinedUp, c.first_triangle / 2 >= 4 - fits, "{fits}: {c:?}");
            }
        }
    }
}
