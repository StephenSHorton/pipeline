//! Outline-keeping reduction of a dense mesh to a small triangle budget.
//!
//! [`crate::ops::decimate_mesh`] is the general decimator. It leaves open edges alone, cannot close
//! tunnels and weighs every surface by area only, so on a generated mesh a small budget goes into
//! holes and ripples while toes and points turn into flat fins. This module is the separate path for
//! that job:
//!
//! 1. **Clean-up:** crumbs and specks are dropped, extra sheets on shared edges removed, skins no one can see taken
//!    out, small holes filled. Narrow dents are drawn out to a skin, narrow tunnels and pockets closed.
//! 2. **Round parts** (wheels, posts, barrels) are found and given even sides, so the collapse keeps them evenly round
//!    instead of spending their triangles by error into lumps; their flat ends are made flat.
//! 3. **Weights from shape:** for many viewing directions, the edges that form the outline against an
//!    empty background add an error plane that holds the edge and the direction, so moving the
//!    outline costs what the eye would see. Surfaces on thin parts count more than on thick ones.
//! 4. **Collapse** by quadric error (Garland and Heckbert 1997), with guards against folds, slivers
//!    and self-crossings. A refused edge is tried again when something near it changes, or with looser
//!    guards once everything much cheaper is done. Tunnels that have shrunk to a small ring are cut and
//!    capped.
//! 5. **Refine** (after Hoppe 1993, "Mesh Optimization"): vertices are refitted to the dense surface,
//!    edges flipped, and triangles moved from where they buy little to where they buy more. A slit, where
//!    the surface folds inwards past a right angle, has a cost of its own: at this budget a small pit
//!    of a generated mesh otherwise becomes a long black wedge. So has a tilt, where the cut faces another
//!    way than the dense surface under it: a long triangle that climbs a low step is close to the surface
//!    everywhere, yet under a light it shows as a sliver.
//!
//! When the caller knows where the model bends ([`ReduceOptions::rings`]), a loop of edges is first cut into the dense
//! mesh round each bend, and the passes above keep it: a point of a loop only ever moves within the loop's plane, no
//! edge of a loop is flipped, and a loop is never thinned below its least number of sides. The loops spend triangles of
//! the same budget, so the rest gets fewer; [`ReduceOptions::holds`] says where it must not.
//!
//! Nothing here knows what the model is. All other lengths in [`ReduceOptions`] are shares of the bounding
//! box diagonal.

use crate::math::{Aabb, Vec3};
use crate::mesh::PolyMesh;
use crate::spatial::closest_barycentric_on_tri;
use serde::Serialize;
use smallvec::SmallVec;
use std::collections::{BinaryHeap, HashMap, HashSet};

/// Settings for [`reduce_mesh`]. Lengths are shares of the model's bounding box diagonal.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct ReduceOptions {
    /// Most triangles the result may have.
    pub faces: usize,
    /// Weight of the outline. `1` gives all outlines together the same weight as the whole surface;
    /// `0` turns it off.
    pub silhouette: f64,
    /// Viewing directions, spread evenly over the sphere.
    pub views: usize,
    /// Extra weight for thin parts: the weight is `(thin_size / thickness)^thin`. `0` turns it off.
    pub thin: f64,
    /// Parts thinner than this get the extra weight.
    pub thin_size: f64,
    /// Upper limit of the thin weight.
    pub thin_cap: f64,
    /// Dents narrower than about this are filled before anything is measured: their inside is drawn out
    /// to a skin over the rim. `0` turns it off.
    pub dent: f64,
    /// How much of the sky the inside of a dent sees at most, looking no further than `dent`. A groove
    /// with walls at a right angle sees half.
    pub dent_sky: f64,
    /// What a slit costs during refinement: an inward fold past 90 degrees counts like a patch as long
    /// and as wide as the fold that is this far off. `0` turns it off.
    pub slit: f64,
    /// What a tilted triangle costs during refinement: cut surface that does not face the way the dense surface
    /// under it faces counts as if it were this far off, times the length of the difference of the two unit normals.
    /// `0` turns it off.
    pub tilt: f64,
    /// Surface is taken out when it sees less of the sky than this, from both sides and through every
    /// opening. `0` keeps it all.
    pub hidden: f64,
    /// Loose pieces smaller than this are dropped as crumbs, if together they hold under 1% of the area. Pieces up to
    /// two and a half times as long go too when they lie on the body, no point much further from it than this.
    pub crumb: f64,
    /// Holes with a shorter rim than this are filled.
    pub hole: f64,
    /// Tunnels that have shrunk to a ring shorter than this are closed. `0` keeps every tunnel.
    pub tunnel: f64,
    /// Sharpest fold between two triangles, in degrees (0 is flat, 180 is folded shut).
    pub max_fold: f64,
    /// Smallest triangle shape (1 is equilateral, 0 is a line).
    pub min_shape: f64,
    /// Drop whole pieces, least visible first, when the pieces alone need more than the budget.
    pub drop_pieces: bool,
    /// Rounds of refinement after the collapse. `0` turns it off.
    pub refine: usize,
    /// Round parts (wheels, posts, barrels) are given sides before the reduction, so they stay evenly round: as many
    /// sides (8 to 16) as keep each side's middle within this of its circle, at 1,000 triangles; at fewer triangles
    /// a wider gap, by the square root. `0` turns it off.
    pub round: f64,
    /// Loops of edges to keep, such as round an elbow. With none (and no `holds`) the reduction is what it was before they existed, to the bit.
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub rings: Vec<RingSpec>,
    /// Places whose surface weighs more than the rest, such as a face that must not pay for the loops.
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub holds: Vec<HoldSpec>,
}

/// A loop of edges to keep where a plane cuts a limb. In the mesh's own units and axes, not shares of the diagonal.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct RingSpec {
    /// A point inside the limb: the loop goes round it.
    pub at: [f64; 3],
    /// Square to the loop's plane: the way the limb runs there.
    pub normal: [f64; 3],
    /// No point of the loop may lie further from `at` than this: past it the plane cuts more than the limb.
    pub reach: f64,
    /// The loop keeps at least this many sides (3 or more).
    pub sides: usize,
}

/// A capsule (a ball when `a` is `b`) in which the surface weighs `weight` times as much, easing off outside it over half its radius.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct HoldSpec {
    pub a: [f64; 3],
    pub b: [f64; 3],
    pub radius: f64,
    pub weight: f64,
}

impl Default for ReduceOptions {
    fn default() -> Self {
        Self {
            faces: 1200,
            silhouette: 4.0,
            views: 128,
            thin: 0.5,
            thin_size: 0.03,
            thin_cap: 8.0,
            dent: 0.03,
            dent_sky: 0.35,
            slit: 0.01,
            tilt: 0.01,
            hidden: 0.03,
            crumb: 0.01,
            hole: 0.1,
            tunnel: 0.1,
            max_fold: 165.0,
            min_shape: 0.2,
            drop_pieces: true,
            refine: 8,
            round: 0.0034,
            rings: Vec::new(),
            holds: Vec::new(),
        }
    }
}

impl ReduceOptions {
    fn check(&self) -> Result<(), String> {
        if self.faces < 4 {
            return Err(format!("reduce: faces must be at least 4 (got {})", self.faces));
        }
        for (name, v, hi) in [
            ("silhouette", self.silhouette, f64::MAX),
            ("thin", self.thin, 8.0),
            ("thin_size", self.thin_size, 1.0),
            ("dent", self.dent, 1.0),
            ("dent_sky", self.dent_sky, 1.0),
            ("slit", self.slit, 1.0),
            ("tilt", self.tilt, 1.0),
            ("hidden", self.hidden, 0.5),
            ("crumb", self.crumb, 1.0),
            ("hole", self.hole, 100.0),
            ("tunnel", self.tunnel, 100.0),
            ("max_fold", self.max_fold, 180.0),
            ("min_shape", self.min_shape, 1.0),
            ("round", self.round, 0.1),
        ] {
            if !v.is_finite() || v < 0.0 || v > hi {
                return Err(format!("reduce: {name} must be between 0 and {hi} (got {v})"));
            }
        }
        if !self.thin_cap.is_finite() || self.thin_cap < 1.0 {
            return Err(format!("reduce: thin_cap must be at least 1 (got {})", self.thin_cap));
        }
        if self.views > 4096 {
            return Err(format!("reduce: views must be at most 4096 (got {})", self.views));
        }
        for (i, r) in self.rings.iter().enumerate() {
            let n = Vec3::from_array(r.normal);
            if r.at.iter().chain(&r.normal).any(|x| !x.is_finite()) || n.len() < 1e-9 || !r.reach.is_finite() || r.reach <= 0.0 || r.sides < 3 {
                return Err(format!("reduce: ring {} needs a place, a normal, a reach above 0 and at least 3 sides", i + 1));
            }
        }
        for (i, h) in self.holds.iter().enumerate() {
            if h.a.iter().chain(&h.b).any(|x| !x.is_finite()) || !h.radius.is_finite() || h.radius <= 0.0 || !h.weight.is_finite() || h.weight < 1.0 {
                return Err(format!("reduce: hold {} needs two places, a radius above 0 and a weight of at least 1", i + 1));
            }
        }
        Ok(())
    }
}

/// What became of one asked-for loop, in the order asked.
#[derive(Debug, Clone, Default, PartialEq, Serialize)]
pub struct RingMade {
    /// Sides of the loop in the result; 0 when it was not made.
    pub sides: usize,
    /// Why it was not made.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub why: Option<String>,
}

/// What [`reduce_mesh`] did.
#[derive(Debug, Clone, Default, Serialize)]
pub struct ReduceReport {
    pub input_triangles: usize,
    pub triangles: usize,
    pub vertices: usize,
    /// The asked-for count was reached.
    pub reached: bool,
    /// Fewest triangles the pieces kept can have: 4 for a closed piece, 1 for an open one.
    pub floor: usize,
    pub pieces: usize,
    pub crumbs_dropped: usize,
    pub crumb_triangles: usize,
    /// Loose specks a little larger than a crumb that lay on the body in the input (see `drop_specks`).
    pub specks_dropped: usize,
    /// The largest of them, as a share of the diagonal.
    pub largest_speck: f64,
    /// Bumps smaller than a crumb that a cut took off during the collapse.
    pub bumps_cut: usize,
    pub extra_sheet_triangles: usize,
    /// Triangles no one can see, taken out before the reduction.
    pub hidden_triangles: usize,
    pub holes_filled: usize,
    pub tunnels_closed: usize,
    /// Dense vertices inside dents that were drawn out to a skin over the rim.
    pub dent_vertices: usize,
    pub pieces_dropped: usize,
    /// Share of the cleaned surface area that the dropped pieces held.
    pub dropped_area_share: f64,
    pub open_edges: usize,
    /// Edges with more than two triangles.
    pub crowded_edges: usize,
    pub crossing_triangles: usize,
    pub folded_edges: usize,
    pub slivers: usize,
    /// How far the guards had to be loosened to reach the count: 0 not at all, 1 folds and shape,
    /// 2 also self-crossings.
    pub guards_loosened: u8,
    /// Collapses made with loosened guards.
    pub loosened: usize,
    pub refine_moves: usize,
    pub refine_flips: usize,
    pub refine_swaps: usize,
    /// Weighted squared error against the dense mesh, before and after refinement, with the costs of slits and tilts.
    pub error_before_refine: f64,
    pub error_after_refine: f64,
    /// Round parts given sides before the reduction.
    pub round_parts: Vec<RoundPart>,
    /// One for each of [`ReduceOptions::rings`].
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub rings: Vec<RingMade>,
}

// ------------------------------------------------------------------ small geometry

fn tri_cross(p: [Vec3; 3]) -> Vec3 {
    (p[1] - p[0]).cross(p[2] - p[0])
}

fn tri_shape(p: [Vec3; 3]) -> f64 {
    let s = (p[1] - p[0]).len_sq() + (p[2] - p[1]).len_sq() + (p[0] - p[2]).len_sq();
    if s <= 0.0 { 0.0 } else { 2.0 * 3f64.sqrt() * tri_cross(p).len() / s }
}

fn tri_box(p: [Vec3; 3]) -> (Vec3, Vec3) {
    (p[0].min(p[1]).min(p[2]), p[0].max(p[1]).max(p[2]))
}

fn boxes_apart(a: (Vec3, Vec3), b: (Vec3, Vec3)) -> bool {
    a.0.x > b.1.x || b.0.x > a.1.x || a.0.y > b.1.y || b.0.y > a.1.y || a.0.z > b.1.z || b.0.z > a.1.z
}

/// The open segment `p`-`q` passes through the inside of the triangle.
fn segment_crosses(p: Vec3, q: Vec3, t: [Vec3; 3]) -> bool {
    let vol = |a: Vec3, b: Vec3, c: Vec3, d: Vec3| (b - a).cross(c - a).dot(d - a);
    let (s0, s1) = (vol(t[0], t[1], t[2], p), vol(t[0], t[1], t[2], q));
    if s0 * s1 >= 0.0 {
        return false;
    }
    let (a, b, c) = (vol(p, q, t[0], t[1]), vol(p, q, t[1], t[2]), vol(p, q, t[2], t[0]));
    (a > 0.0 && b > 0.0 && c > 0.0) || (a < 0.0 && b < 0.0 && c < 0.0)
}

/// Two triangles pass through each other, or touch corner to corner without sharing it. Pairs that share an edge can only fold, and are left to
/// the fold check.
fn triangles_cross(ia: [usize; 3], a: [Vec3; 3], ib: [usize; 3], b: [Vec3; 3]) -> bool {
    let shared = ia.iter().filter(|i| ib.contains(i)).count();
    if shared >= 2 {
        return false;
    }
    let near = (a[1] - a[0]).len_sq().max((b[1] - b[0]).len_sq()) * 1e-6;
    for k in 0..3 {
        for j in 0..3 {
            if ia[k] != ib[j] && (a[k] - b[j]).len_sq() < near {
                return true;
            }
        }
    }
    let edges = |i: [usize; 3], p: [Vec3; 3], o: [usize; 3]| {
        (0..3)
            .filter(move |&k| !o.contains(&i[k]) && !o.contains(&i[(k + 1) % 3]))
            .map(move |k| (p[k], p[(k + 1) % 3]))
            .collect::<SmallVec<[(Vec3, Vec3); 3]>>()
    };
    edges(ia, a, ib).iter().any(|&(p, q)| segment_crosses(p, q, b))
        || edges(ib, b, ia).iter().any(|&(p, q)| segment_crosses(p, q, a))
}

/// `count` directions spread evenly over the half sphere. A direction and its opposite show the same
/// outline, so the other half adds nothing.
fn half_sphere(count: usize) -> Vec<Vec3> {
    let golden = std::f64::consts::PI * (3.0 - 5f64.sqrt());
    (0..count)
        .map(|i| {
            let z = (i as f64 + 0.5) / count as f64;
            let (r, a) = ((1.0 - z * z).sqrt(), golden * i as f64);
            Vec3::new(r * a.cos(), r * a.sin(), z)
        })
        .collect()
}

/// `f` over all items, spread over the processor cores. The order of the results does not depend on
/// how many there are.
fn spread<T: Sync, R: Send>(items: &[T], f: impl Fn(&T) -> R + Sync) -> Vec<R> {
    #[cfg(not(target_arch = "wasm32"))]
    {
        let cores = crate::threads().min(16);
        if cores > 1 && items.len() > 256 {
            let size = items.len().div_ceil(cores);
            return std::thread::scope(|s| {
                let runs: Vec<_> =
                    items.chunks(size).map(|part| s.spawn(|| part.iter().map(&f).collect::<Vec<R>>())).collect();
                runs.into_iter().flat_map(|r| r.join().unwrap_or_else(|e| std::panic::resume_unwind(e))).collect()
            });
        }
    }
    items.iter().map(f).collect()
}

// ------------------------------------------------------------------ ray and nearest-point tree

struct Tree {
    /// Box, then either `(first, count)` of a leaf or `(right child, 0)`; the left child is next.
    nodes: Vec<(Vec3, Vec3, u32, u32)>,
    order: Vec<u32>,
    tris: Vec<[Vec3; 3]>,
}

impl Tree {
    fn new(tris: Vec<[Vec3; 3]>) -> Self {
        let mut tree = Self { nodes: Vec::new(), order: (0..tris.len() as u32).collect(), tris };
        if !tree.tris.is_empty() {
            let centre: Vec<Vec3> = tree.tris.iter().map(|t| t[0] + t[1] + t[2]).collect();
            tree.split(0, tree.order.len(), &centre);
        }
        tree
    }

    fn split(&mut self, lo: usize, hi: usize, centre: &[Vec3]) {
        let mut bb = (Vec3::new(f64::MAX, f64::MAX, f64::MAX), Vec3::new(f64::MIN, f64::MIN, f64::MIN));
        let mut cb = bb;
        for &i in &self.order[lo..hi] {
            let b = tri_box(self.tris[i as usize]);
            let c = centre[i as usize];
            bb = (bb.0.min(b.0), bb.1.max(b.1));
            cb = (cb.0.min(c), cb.1.max(c));
        }
        let me = self.nodes.len();
        self.nodes.push((bb.0, bb.1, lo as u32, (hi - lo) as u32));
        if hi - lo <= 4 {
            return;
        }
        let d = cb.1 - cb.0;
        let key = |v: Vec3| if d.x >= d.y && d.x >= d.z { v.x } else if d.y >= d.z { v.y } else { v.z };
        let mid = (lo + hi) / 2;
        self.order[lo..hi].select_nth_unstable_by(mid - lo, |&a, &b| {
            key(centre[a as usize]).total_cmp(&key(centre[b as usize])).then(a.cmp(&b))
        });
        self.split(lo, mid, centre);
        let right = self.nodes.len() as u32;
        self.nodes[me].2 = right;
        self.nodes[me].3 = 0;
        self.split(mid, hi, centre);
    }

    /// Nearest hit distance along `d`, or the first hit found when `any` is set.
    fn ray(&self, o: Vec3, d: Vec3, max: f64, any: bool) -> Option<f64> {
        if self.nodes.is_empty() {
            return None;
        }
        let inv = Vec3::new(1.0 / d.x, 1.0 / d.y, 1.0 / d.z);
        let mut best = max;
        let mut hit = false;
        let mut stack: SmallVec<[u32; 64]> = SmallVec::new();
        stack.push(0);
        while let Some(n) = stack.pop() {
            let (mn, mx, a, count) = self.nodes[n as usize];
            let (x0, x1) = ((mn.x - o.x) * inv.x, (mx.x - o.x) * inv.x);
            let (y0, y1) = ((mn.y - o.y) * inv.y, (mx.y - o.y) * inv.y);
            let (z0, z1) = ((mn.z - o.z) * inv.z, (mx.z - o.z) * inv.z);
            let t0 = x0.min(x1).max(y0.min(y1)).max(z0.min(z1)).max(0.0);
            let t1 = x0.max(x1).min(y0.max(y1)).min(z0.max(z1)).min(best);
            if t0 > t1 {
                continue;
            }
            if count == 0 {
                stack.push(a);
                stack.push(n + 1);
                continue;
            }
            for &i in &self.order[a as usize..(a + count) as usize] {
                let t = self.tris[i as usize];
                let (e1, e2) = (t[1] - t[0], t[2] - t[0]);
                let p = d.cross(e2);
                let det = e1.dot(p);
                if det == 0.0 {
                    continue;
                }
                let s = (o - t[0]) * (1.0 / det);
                let u = s.dot(p);
                let q = s.cross(e1);
                let v = d.dot(q);
                let dist = e2.dot(q);
                if u >= 0.0 && v >= 0.0 && u + v <= 1.0 && dist > 0.0 && dist < best {
                    if any {
                        return Some(dist);
                    }
                    best = dist;
                    hit = true;
                }
            }
        }
        hit.then_some(best)
    }
}

impl Tree {
    /// Nearest triangle to `p` among those `keep` lets through: squared distance, triangle, weights
    /// of its corners.
    fn closest(&self, p: Vec3, keep: impl Fn(usize) -> bool) -> Option<(f64, usize, [f64; 3])> {
        let mut best: Option<(f64, usize, [f64; 3])> = None;
        let gap = |n: u32| {
            let (mn, mx, ..) = self.nodes[n as usize];
            (p - p.max(mn).min(mx)).len_sq()
        };
        let mut stack: SmallVec<[(f64, u32); 64]> = SmallVec::new();
        if !self.nodes.is_empty() {
            stack.push((gap(0), 0));
        }
        while let Some((d, n)) = stack.pop() {
            if best.is_some_and(|(b, ..)| d >= b) {
                continue;
            }
            let (.., a, count) = self.nodes[n as usize];
            if count == 0 {
                let (l, r) = ((gap(n + 1), n + 1), (gap(a), a));
                let (near, far) = if l.0 <= r.0 { (l, r) } else { (r, l) };
                stack.push(far);
                stack.push(near);
                continue;
            }
            for &i in &self.order[a as usize..(a + count) as usize] {
                if !keep(i as usize) {
                    continue;
                }
                if let Some((d, w)) = closest_barycentric_on_tri(p, &self.tris[i as usize]) {
                    if best.is_none_or(|(b, ..)| d < b) {
                        best = Some((d, i as usize, w));
                    }
                }
            }
        }
        best
    }
}

// ------------------------------------------------------------------ quadrics

/// Squared distance to a weighted set of planes: `x'Ax + 2b'x + c`, `A` as xx xy xz yy yz zz.
#[derive(Clone, Copy, Debug)]
struct Quadric {
    a: [f64; 6],
    b: Vec3,
    c: f64,
}

impl Default for Quadric {
    fn default() -> Self {
        Self { a: [0.0; 6], b: Vec3::ZERO, c: 0.0 }
    }
}

impl Quadric {
    fn plane(n: Vec3, p: Vec3, w: f64) -> Self {
        let d = -n.dot(p);
        Self {
            a: [w * n.x * n.x, w * n.x * n.y, w * n.x * n.z, w * n.y * n.y, w * n.y * n.z, w * n.z * n.z],
            b: n * (w * d),
            c: w * d * d,
        }
    }

    fn add(&mut self, o: &Self) {
        for i in 0..6 {
            self.a[i] += o.a[i];
        }
        self.b += o.b;
        self.c += o.c;
    }

    fn scaled(&self, w: f64) -> Self {
        Self { a: self.a.map(|x| x * w), b: self.b * w, c: self.c * w }
    }

    fn mul(&self, p: Vec3) -> Vec3 {
        let a = &self.a;
        Vec3::new(
            a[0] * p.x + a[1] * p.y + a[2] * p.z,
            a[1] * p.x + a[3] * p.y + a[4] * p.z,
            a[2] * p.x + a[4] * p.y + a[5] * p.z,
        )
    }

    fn eval(&self, p: Vec3) -> f64 {
        (p.dot(self.mul(p)) + 2.0 * self.b.dot(p) + self.c).max(0.0)
    }

    fn trace(&self) -> f64 {
        self.a[0] + self.a[3] + self.a[5]
    }

    /// Best point, pulled lightly to `near` along directions the planes say nothing about.
    fn best(&self, near: Vec3) -> Option<Vec3> {
        let l = self.trace() * 1e-3;
        let a = [self.a[0] + l, self.a[1], self.a[2], self.a[3] + l, self.a[4], self.a[5] + l];
        solve3(a, near * l - self.b)
    }
}

fn solve3(a: [f64; 6], r: Vec3) -> Option<Vec3> {
    let c = [
        a[3] * a[5] - a[4] * a[4],
        a[2] * a[4] - a[1] * a[5],
        a[1] * a[4] - a[2] * a[3],
        a[0] * a[5] - a[2] * a[2],
        a[1] * a[2] - a[0] * a[4],
        a[0] * a[3] - a[1] * a[1],
    ];
    let det = a[0] * c[0] + a[1] * c[1] + a[2] * c[2];
    let p = Vec3::new(
        (c[0] * r.x + c[1] * r.y + c[2] * r.z) / det,
        (c[1] * r.x + c[3] * r.y + c[4] * r.z) / det,
        (c[2] * r.x + c[4] * r.y + c[5] * r.z) / det,
    );
    p.is_finite().then_some(p)
}

// ------------------------------------------------------------------ triangle soup with adjacency

type Ring = SmallVec<[usize; 12]>;

struct Work {
    v: Vec<Vec3>,
    t: Vec<[usize; 3]>,
    /// Source face of each triangle, for its material and tags.
    src: Vec<usize>,
    live: Vec<bool>,
    vt: Vec<Ring>,
    count: usize,
}

impl Work {
    fn new(v: Vec<Vec3>, t: Vec<[usize; 3]>, src: Vec<usize>) -> Self {
        let mut w = Self { live: vec![true; t.len()], count: t.len(), vt: vec![Ring::new(); v.len()], v, t, src };
        for (i, t) in w.t.iter().enumerate() {
            for &a in t {
                w.vt[a].push(i);
            }
        }
        w
    }

    fn pts(&self, i: usize) -> [Vec3; 3] {
        self.t[i].map(|a| self.v[a])
    }

    fn area(&self, i: usize) -> f64 {
        tri_cross(self.pts(i)).len() * 0.5
    }

    fn live_tris(&self) -> impl Iterator<Item = usize> + '_ {
        (0..self.t.len()).filter(|&i| self.live[i])
    }

    /// Live triangles that use both vertices.
    fn on_edge(&self, a: usize, b: usize) -> SmallVec<[usize; 4]> {
        self.vt[a].iter().copied().filter(|&i| self.t[i].contains(&b)).collect()
    }

    /// The triangle that runs `a` then `b`, and its third vertex.
    fn left_of(&self, a: usize, b: usize) -> Option<(usize, usize)> {
        self.vt[a].iter().find_map(|&i| {
            let t = self.t[i];
            (0..3).find(|&k| t[k] == a && t[(k + 1) % 3] == b).map(|k| (i, t[(k + 2) % 3]))
        })
    }

    fn ring(&self, a: usize) -> Ring {
        let mut r = Ring::new();
        for &i in &self.vt[a] {
            for &b in &self.t[i] {
                if b != a && !r.contains(&b) {
                    r.push(b);
                }
            }
        }
        r
    }

    fn is_open(&self, a: usize) -> bool {
        self.ring(a).iter().any(|&b| self.on_edge(a, b).len() == 1)
    }

    fn link(&self, u: usize, v: usize) -> Link {
        let on = self.on_edge(u, v);
        if on.is_empty() || on.len() > 2 {
            return Link::Stuck;
        }
        let opposite: SmallVec<[usize; 2]> =
            on.iter().filter_map(|&i| self.t[i].iter().copied().find(|&x| x != u && x != v)).collect();
        let (ru, rv) = (self.ring(u), self.ring(v));
        let mut ring: Option<(f64, usize)> = None;
        for &x in &ru {
            if x != v && rv.contains(&x) && !opposite.contains(&x) {
                let long = (self.v[x] - self.v[u]).len() + (self.v[x] - self.v[v]).len();
                if ring.is_none_or(|(l, _)| long < l) {
                    ring = Some((long, x));
                }
            }
        }
        if let Some((_, x)) = ring {
            return Link::Ring(x);
        }
        if opposite.len() == 2 {
            if self.is_open(u) && self.is_open(v) {
                return Link::Stuck; // joins two rims
            }
            let has = |a: usize| self.on_edge(opposite[0], opposite[1]).iter().any(|&i| self.t[i].contains(&a));
            if has(u) && has(v) {
                return Link::Stuck; // four triangles: nothing would be left
            }
        } else if self.on_edge(u, opposite[0]).len() == 1 && self.on_edge(v, opposite[0]).len() == 1 {
            return Link::Stuck; // a single triangle
        }
        Link::Fine
    }

    fn kill(&mut self, i: usize) {
        if std::mem::take(&mut self.live[i]) {
            self.count -= 1;
            for a in self.t[i] {
                self.vt[a].retain(|x| *x != i);
            }
        }
    }

    fn push(&mut self, t: [usize; 3], src: usize) -> usize {
        let i = self.t.len();
        self.t.push(t);
        self.src.push(src);
        self.live.push(true);
        self.count += 1;
        for a in t {
            self.vt[a].push(i);
        }
        i
    }

    fn edges(&self) -> Vec<(usize, usize)> {
        let mut e: Vec<(usize, usize)> = self
            .live_tris()
            .flat_map(|i| {
                let t = self.t[i];
                [(t[0], t[1]), (t[1], t[2]), (t[2], t[0])]
            })
            .map(|(a, b)| (a.min(b), a.max(b)))
            .collect();
        e.sort_unstable();
        e.dedup();
        e
    }

    /// Live triangles grouped by piece, joined through edges that hold exactly two of them.
    fn pieces(&self) -> Vec<Vec<usize>> {
        let mut seen: Vec<bool> = self.live.iter().map(|l| !l).collect();
        let mut out = Vec::new();
        for s in 0..self.t.len() {
            if seen[s] {
                continue;
            }
            seen[s] = true;
            let mut piece = vec![s];
            let mut k = 0;
            while k < piece.len() {
                let t = self.t[piece[k]];
                k += 1;
                for e in 0..3 {
                    let on = self.on_edge(t[e], t[(e + 1) % 3]);
                    if on.len() == 2 {
                        for i in on {
                            if !std::mem::replace(&mut seen[i], true) {
                                piece.push(i);
                            }
                        }
                    }
                }
            }
            out.push(piece);
        }
        out
    }

    fn piece_size(&self, piece: &[usize]) -> f64 {
        let mut bb = Aabb::empty();
        for &i in piece {
            for p in self.pts(i) {
                bb.include(p);
            }
        }
        bb.size().len()
    }

    /// 4 for a closed piece, 1 for an open one.
    fn piece_floor(&self, piece: &[usize]) -> usize {
        let open = piece.iter().any(|&i| {
            let t = self.t[i];
            (0..3).any(|e| self.on_edge(t[e], t[(e + 1) % 3]).len() == 1)
        });
        if open { 1 } else { 4 }
    }
}

// ------------------------------------------------------------------ clean-up

fn gather(mesh: &PolyMesh) -> Work {
    let mut tris = Vec::new();
    let mut src = Vec::new();
    let mut seen = HashSet::new();
    for fi in 0..mesh.faces.len() {
        for t in mesh.triangulate_face(fi) {
            let mut key = t;
            key.sort_unstable();
            if key[0] != key[1] && key[1] != key[2] && t.iter().all(|&a| mesh.verts[a].is_finite()) && seen.insert(key) {
                tris.push(t);
                src.push(fi);
            }
        }
    }
    Work::new(mesh.verts.clone(), tris, src)
}

/// Drops loose pieces smaller than `crumb`. Many small pieces that make up the model are not crumbs, hence the area
/// limit.
fn drop_crumbs(w: &mut Work, diag: f64, opts: &ReduceOptions, rep: &mut ReduceReport) {
    let pieces = w.pieces();
    let total: f64 = w.live_tris().map(|i| w.area(i)).sum();
    let small: Vec<&Vec<usize>> = pieces.iter().filter(|p| w.piece_size(p) < opts.crumb * diag).collect();
    let small_area: f64 = small.iter().flat_map(|p| p.iter()).map(|&i| w.area(i)).sum();
    if small.len() < pieces.len() && small_area < 0.01 * total {
        rep.crumbs_dropped += small.len();
        rep.crumb_triangles += small.iter().map(|p| p.len()).sum::<usize>();
        for &i in small.into_iter().flatten() {
            w.kill(i);
        }
    }
}

/// A loose piece up to this many crumbs long can be a speck. Measured on code-built hollow skins: 1.1 to 2.3. The smallest
/// parts that must stay are tested at 3.
const SPECK: f64 = 2.5;
/// And it lies on the body when no point of it is further from it than this many crumbs: the specks reached 0.5 to 1.05,
/// the smallest part a coarse hen had really cut off 2.2.
const ON_BODY: f64 = 1.25;

/// Drops the loose specks of the input that are a little too large for a crumb: pieces under `SPECK` crumbs long that share
/// no vertex with anything and lie on the body, no point of them further than `ON_BODY` crumbs from it. Without one the
/// surface moves by no more than that anywhere, about what dropping a crumb may cost too. Left in, such a speck ends as
/// four triangles in the air. A part that stands off the body, or is larger, stays whatever it is.
///
/// Only for the input: what the reduction itself cuts loose must stay in the result, where the checks see it.
fn drop_specks(w: &mut Work, diag: f64, opts: &ReduceOptions, rep: &mut ReduceReport) {
    let crumb = opts.crumb * diag;
    let (mut small, mut body) = (Vec::new(), Vec::new());
    for piece in w.pieces() {
        let size = w.piece_size(&piece);
        if size >= crumb * SPECK {
            body.extend(piece);
        } else if size >= crumb {
            let own: HashSet<usize> = piece.iter().copied().collect();
            if piece.iter().all(|&i| w.t[i].iter().all(|&a| w.vt[a].iter().all(|x| own.contains(x)))) {
                small.push((piece, size));
            }
        }
    }
    if small.is_empty() || body.is_empty() {
        return;
    }
    let tree = Tree::new(body.iter().map(|&i| w.pts(i)).collect());
    small.retain(|(piece, _)| {
        piece.iter().flat_map(|&i| w.pts(i)).all(|p| tree.closest(p, |_| true).is_some_and(|(d, ..)| d < (crumb * ON_BODY).powi(2)))
    });
    // Many of them are no stray bits but what the model is made of.
    let total: f64 = w.live_tris().map(|i| w.area(i)).sum();
    if small.iter().flat_map(|(piece, _)| piece).map(|&i| w.area(i)).sum::<f64>() >= 0.01 * total {
        return;
    }
    for (piece, size) in small {
        rep.specks_dropped += 1;
        rep.largest_speck = rep.largest_speck.max(size / diag);
        piece.into_iter().for_each(|i| w.kill(i));
    }
}

/// Give every separate fan around a vertex its own vertex.
fn split_fans(w: &mut Work) {
    for a in 0..w.v.len() {
        let mut left: Vec<usize> = w.vt[a].to_vec();
        let mut first = true;
        while let Some(s) = left.pop() {
            let mut fan = vec![s];
            let mut k = 0;
            while k < fan.len() {
                let t = w.t[fan[k]];
                k += 1;
                left.retain(|&i| {
                    let joined = w.t[i].iter().any(|b| *b != a && t.contains(b));
                    if joined {
                        fan.push(i);
                    }
                    !joined
                });
            }
            if !std::mem::take(&mut first) {
                let n = w.v.len();
                w.v.push(w.v[a]);
                w.vt.push(Ring::new());
                for i in fan {
                    w.vt[a].retain(|x| *x != i);
                    w.vt[n].push(i);
                    for s in &mut w.t[i] {
                        if *s == a {
                            *s = n;
                        }
                    }
                }
            }
        }
    }
}

/// Surface that (almost) no ray from outside reaches goes away: the inner skins and sealed cavities of a
/// generated mesh. They would take triangles from what is seen, and two skins a hair apart can hardly
/// be reduced without passing through each other. Returns how many triangles that was.
fn drop_hidden(w: &mut Work, diag: f64, opts: &ReduceOptions) -> usize {
    const RAYS: usize = 96;
    let need = (opts.hidden * RAYS as f64).ceil() as usize;
    if need == 0 {
        return 0;
    }
    let live: Vec<usize> = w.live_tris().collect();
    let tree = Tree::new(live.iter().map(|&i| w.pts(i)).collect());
    let golden = std::f64::consts::PI * (3.0 - 5f64.sqrt());
    let this = &*w;
    let dark = spread(&live, |&i| {
        let p = this.pts(i);
        let n = tri_cross(p).normalized();
        if n.len() < 0.5 {
            return true;
        }
        let side = if n.x.abs() < 0.7 { Vec3::new(1.0, 0.0, 0.0) } else { Vec3::new(0.0, 1.0, 0.0) };
        let x = n.cross(side).normalized();
        let y = n.cross(x);
        let mid = (p[0] + p[1] + p[2]) * (1.0 / 3.0);
        // Both sides: an open sheet may be wound either way.
        [1.0, -1.0].iter().all(|&out| {
            let from = mid + n * (out * diag * 1e-5);
            let mut open = 0;
            for k in 0..RAYS {
                // A step of 37 spreads the first few rays over the half sphere.
                let k = k * 37 % RAYS;
                let u = (k as f64 + 0.5) / RAYS as f64;
                let (s, c) = (golden * k as f64).sin_cos();
                let d = (x * c + y * s) * u.sqrt() + n * (out * (1.0 - u).sqrt());
                if tree.ray(from, d, diag * 2.0, true).is_none() {
                    open += 1;
                    if open >= need {
                        return false;
                    }
                }
            }
            true
        })
    });
    let mut hidden = vec![false; w.t.len()];
    for (&i, d) in live.iter().zip(dark) {
        hidden[i] = d;
    }
    // A triangle goes along with most of its neighbours, which keeps the border short.
    for _ in 0..3 {
        let next = spread(&live, |&i| {
            let t = this.t[i];
            let (mut same, mut other) = (1, 0);
            for e in 0..3 {
                for j in this.on_edge(t[e], t[(e + 1) % 3]) {
                    if j != i {
                        if hidden[j] == hidden[i] { same += 1 } else { other += 1 }
                    }
                }
            }
            hidden[i] != (other > same)
        });
        for (&i, h) in live.iter().zip(next) {
            hidden[i] = h;
        }
    }
    seal(w, &hidden, opts.dent.max(0.01) * diag, opts.dent * diag)
}

/// Take out every connected patch of the marked triangles and close what it leaves with a skin over each
/// rim, whose new edges are no longer than `span`. A patch with a wider rim stays. What lay at the bottom of
/// a closed dent can end as a loose bit behind the skin; one smaller than `loose` goes too. Returns how
/// many triangles went.
fn seal(w: &mut Work, marked: &[bool], span: f64, loose: f64) -> usize {
    let before = w.t.len();
    let mut own = vec![false; before];
    for piece in w.pieces() {
        if w.piece_size(&piece) < loose {
            piece.iter().for_each(|&i| own[i] = true);
        }
    }
    let mut seen = vec![false; w.t.len()];
    let mut gone = 0;
    for s in 0..marked.len() {
        if !marked[s] || seen[s] || !w.live[s] {
            continue;
        }
        seen[s] = true;
        let mut patch = vec![s];
        let mut k = 0;
        while k < patch.len() {
            let t = w.t[patch[k]];
            k += 1;
            for e in 0..3 {
                for i in w.on_edge(t[e], t[(e + 1) % 3]) {
                    if marked[i] && !std::mem::replace(&mut seen[i], true) {
                        patch.push(i);
                    }
                }
            }
        }
        let held: HashSet<usize> = patch.iter().copied().collect();
        let Some(rims) = patch_rims(w, &patch, &held) else { continue };
        let Some(caps) = rims.iter().map(|r| cap(w, r, &held, span)).collect::<Option<Vec<_>>>() else { continue };
        // Two caps must not use the same new edge.
        let mut runs = HashSet::new();
        if !caps.iter().flatten().flat_map(|t| [(t[0], t[1]), (t[1], t[2]), (t[2], t[0])]).all(|e| runs.insert(e)) {
            continue;
        }
        if rims.len() > 1 && parts(w, &rims, &held, loose) {
            continue;
        }
        let src = w.src[patch[0]];
        gone += patch.len();
        for i in patch {
            w.kill(i);
        }
        for t in caps.into_iter().flatten() {
            w.push(t, src);
        }
    }
    for piece in w.pieces() {
        if w.piece_size(&piece) < loose && !piece.iter().any(|&i| i < before && own[i]) {
            gone += piece.len();
            piece.iter().for_each(|&i| w.kill(i));
        }
    }
    gone
}

/// Would taking out a patch with these rims part the surface into two or more bits of at least `least`? A
/// feather can hang on the body by nothing but a pocket between two others.
fn parts(w: &Work, rims: &[Vec<usize>], held: &HashSet<usize>, least: f64) -> bool {
    // The triangles just outside each rim. A cap will join them.
    let outside: Vec<Vec<usize>> = rims
        .iter()
        .map(|r| (0..r.len()).flat_map(|k| w.on_edge(r[k], r[(k + 1) % r.len()])).filter(|i| !held.contains(i)).collect())
        .collect();
    let mut rim_of: HashMap<usize, SmallVec<[usize; 2]>> = HashMap::new();
    for (k, o) in outside.iter().enumerate() {
        o.iter().for_each(|&i| rim_of.entry(i).or_default().push(k));
    }
    let mut met = vec![false; rims.len()];
    let mut seen = HashSet::new();
    let mut large = 0;
    while let Some(s) = met.iter().position(|m| !m) {
        let mut side = Vec::new();
        let mut reach = vec![s];
        let mut k = 0;
        loop {
            // Every rim met brings in all the triangles round it.
            while let Some(r) = reach.pop() {
                if !std::mem::replace(&mut met[r], true) {
                    side.extend(outside[r].iter().copied().filter(|&i| seen.insert(i)));
                }
            }
            if large == 0 && met.iter().all(|m| *m) && s == 0 {
                return false;
            }
            let Some(&i) = side.get(k) else { break };
            k += 1;
            reach.extend(rim_of.get(&i).into_iter().flatten().copied().filter(|&r| !met[r]));
            let t = w.t[i];
            for e in 0..3 {
                for j in w.on_edge(t[e], t[(e + 1) % 3]) {
                    if !held.contains(&j) && seen.insert(j) {
                        side.push(j);
                    }
                }
            }
        }
        large += usize::from(w.piece_size(&side) >= least);
    }
    large > 1
}

/// The rims of a patch as loops of vertices, in the direction its triangles run. Nothing when the patch
/// reaches an open edge or a tangle.
fn patch_rims(w: &Work, patch: &[usize], held: &HashSet<usize>) -> Option<Vec<Vec<usize>>> {
    let outer = |a: usize, b: usize| w.left_of(b, a).is_none_or(|(i, _)| !held.contains(&i));
    let mut starts: Vec<(usize, usize)> = Vec::new();
    for &i in patch {
        let t = w.t[i];
        for e in 0..3 {
            let (a, b) = (t[e], t[(e + 1) % 3]);
            if w.on_edge(a, b).len() != 2 || w.left_of(b, a).is_none() {
                return None;
            }
            if outer(a, b) {
                starts.push((a, b));
            }
        }
    }
    let mut used = HashSet::new();
    let mut rims = Vec::new();
    for s in starts {
        if used.contains(&s) {
            continue;
        }
        let (mut a, mut b) = s;
        let mut rim = Vec::new();
        while used.insert((a, b)) {
            rim.push(a);
            // Turn round `b` inside the patch until the next rim edge leaves it.
            let mut at = a;
            loop {
                let (_, next) = w.left_of(at, b).filter(|(i, _)| held.contains(i))?;
                if outer(b, next) {
                    (a, b) = (b, next);
                    break;
                }
                at = next;
            }
        }
        if (a, b) != s {
            return None;
        }
        rims.push(rim);
    }
    Some(rims)
}

/// Triangles over a rim, made by cutting the corner with the shortest new edge over and over.
fn cap(w: &Work, rim: &[usize], held: &HashSet<usize>, span: f64) -> Option<Vec<[usize; 3]>> {
    let n = rim.len();
    if n < 3 {
        return None;
    }
    let (mut prev, mut next): (Vec<usize>, Vec<usize>) = ((0..n).map(|k| (k + n - 1) % n).collect(), (0..n).map(|k| (k + 1) % n).collect());
    let mut ver = vec![0u32; n];
    let long = |a: usize, b: usize| (w.v[rim[a]] - w.v[rim[b]]).len();
    let mut heap: BinaryHeap<Item> = (0..n).map(|k| Item { cost: long(prev[k], next[k]), u: k, v: 0, ver: (0, 0), level: 0, ticket: 0 }).collect();
    let mut new = HashSet::new();
    let mut out = Vec::with_capacity(n - 2);
    let mut left = n;
    while left > 3 {
        let Item { cost, u: k, ver: (r, _), .. } = heap.pop()?;
        if r != ver[k] {
            continue;
        }
        if cost > span {
            return None;
        }
        let (p, q) = (prev[k], next[k]);
        let (a, b) = (rim[p], rim[q]);
        // The new edge may not be there already.
        if a == b || new.contains(&(a.min(b), a.max(b))) || w.on_edge(a, b).iter().any(|i| !held.contains(i)) {
            continue;
        }
        new.insert((a.min(b), a.max(b)));
        out.push([a, rim[k], b]);
        (next[p], prev[q]) = (q, p);
        ver[k] = u32::MAX;
        left -= 1;
        for c in [p, q] {
            ver[c] += 1;
            heap.push(Item { cost: long(prev[c], next[c]), u: c, v: 0, ver: (ver[c], 0), level: 0, ticket: 0 });
        }
    }
    let k = (0..n).find(|&k| ver[k] != u32::MAX)?;
    let t = [rim[prev[k]], rim[k], rim[next[k]]];
    (t[0] != t[1] && t[1] != t[2] && t[0] != t[2]).then(|| {
        out.push(t);
        out
    })
}

fn clean_up(mut w: Work, diag: f64, opts: &ReduceOptions, rep: &mut ReduceReport) -> Work {
    drop_crumbs(&mut w, diag, opts, rep);
    drop_specks(&mut w, diag, opts, rep);

    // An edge may hold two triangles that run opposite ways. Keep the largest such pair.
    for (a, b) in w.edges() {
        let mut on = w.on_edge(a, b);
        let runs = |w: &Work, i: usize| (0..3).any(|k| w.t[i][k] == a && w.t[i][(k + 1) % 3] == b);
        if on.len() < 2 || (on.len() == 2 && runs(&w, on[0]) != runs(&w, on[1])) {
            continue;
        }
        on.sort_by(|&i, &j| w.area(j).total_cmp(&w.area(i)).then(i.cmp(&j)));
        let keep = [on.iter().copied().find(|&i| runs(&w, i)), on.iter().copied().find(|&i| !runs(&w, i))];
        for i in on {
            if !keep.contains(&Some(i)) {
                w.kill(i);
                rep.extra_sheet_triangles += 1;
            }
        }
    }

    split_fans(&mut w);
    rep.hidden_triangles = drop_hidden(&mut w, diag, opts);
    split_fans(&mut w);

    // Holes: after the split each rim vertex has one way out.
    let mut next: HashMap<usize, (usize, usize)> = HashMap::new();
    let mut starts = Vec::new();
    for i in w.live_tris() {
        let t = w.t[i];
        for k in 0..3 {
            let (a, b) = (t[k], t[(k + 1) % 3]);
            if w.on_edge(a, b).len() == 1 {
                next.insert(b, (a, i));
                starts.push(b);
            }
        }
    }
    for s in starts {
        let mut rim = Vec::new();
        let mut at = s;
        while let Some((n, i)) = next.remove(&at) {
            rim.push((at, i));
            at = n;
        }
        if rim.len() < 3 || at != s {
            continue;
        }
        let n = rim.len();
        let long: f64 = (0..n).map(|k| (w.v[rim[k].0] - w.v[rim[(k + 1) % n].0]).len()).sum();
        if long >= opts.hole * diag {
            // A long crack can still be closed across its narrow side.
            let corners: Vec<usize> = rim.iter().map(|r| r.0).collect();
            if let Some(skin) = cap(&w, &corners, &HashSet::new(), opts.hole * diag * 0.3) {
                rep.holes_filled += 1;
                for t in skin {
                    w.push(t, rim[0].1);
                }
            }
            continue;
        }
        rep.holes_filled += 1;
        if n == 3 {
            w.push([rim[0].0, rim[1].0, rim[2].0], rim[0].1);
            continue;
        }
        let mid = rim.iter().fold(Vec3::ZERO, |s, r| s + w.v[r.0]) * (1.0 / n as f64);
        let c = w.v.len();
        w.v.push(mid);
        w.vt.push(Ring::new());
        for k in 0..n {
            w.push([rim[k].0, rim[(k + 1) % n].0, c], rim[k].1);
        }
    }
    w
}

// ------------------------------------------------------------------ weights taken from the shape

/// Local thickness at each vertex: the middle value of a few rays shot inwards.
fn thickness(w: &Work, tree: &Tree, diag: f64) -> Vec<f64> {
    let mut normal = vec![Vec3::ZERO; w.v.len()];
    for i in w.live_tris() {
        let c = tri_cross(w.pts(i));
        for a in w.t[i] {
            normal[a] += c;
        }
    }
    let raw: Vec<f64> = (0..w.v.len())
        .map(|a| {
            if w.vt[a].is_empty() {
                return diag;
            }
            let n = normal[a].normalized();
            let side = if n.x.abs() < 0.7 { Vec3::new(1.0, 0.0, 0.0) } else { Vec3::new(0.0, 1.0, 0.0) };
            let (x, y) = (n.cross(side).normalized(), n.cross(n.cross(side)).normalized());
            let mut hits: SmallVec<[f64; 7]> = (0..7)
                .map(|k| {
                    let d = if k == 6 {
                        n * -1.0
                    } else {
                        let (s, c) = (k as f64 * std::f64::consts::FRAC_PI_3).sin_cos();
                        (n * -1.0 + (x * c + y * s) * 0.45).normalized()
                    };
                    let from = w.v[a] - n * (diag * 1e-5);
                    tree.ray(from, d, diag, false).unwrap_or(diag)
                })
                .collect();
            hits.sort_by(f64::total_cmp);
            hits[3]
        })
        .collect();
    // Middle value over the neighbours, so one stray ray does not mark a thick part as thin.
    (0..w.v.len())
        .map(|a| {
            let mut near: SmallVec<[f64; 16]> = w.ring(a).iter().map(|&b| raw[b]).collect();
            near.push(raw[a]);
            near.sort_by(f64::total_cmp);
            near[near.len() / 2]
        })
        .collect()
}

/// -1 when a closed mesh is inside out, else 1. An open one is taken as it is wound.
fn facing(w: &Work) -> f64 {
    let open = w.edges().iter().any(|&(a, b)| w.on_edge(a, b).len() == 1);
    let volume: f64 = w.live_tris().map(|i| w.pts(i)[0].dot(tri_cross(w.pts(i)))).sum();
    if volume < 0.0 && !open { -1.0 } else { 1.0 }
}

/// Share of the sky each vertex sees, when only what is nearer than `reach` can block it. Averaged over
/// the neighbours.
fn sky(w: &Work, tree: &Tree, diag: f64, reach: f64) -> Vec<f64> {
    const RAYS: usize = 48;
    let golden = std::f64::consts::PI * (3.0 - 5f64.sqrt());
    let out = facing(w);
    let mut normal = vec![Vec3::ZERO; w.v.len()];
    for i in w.live_tris() {
        let c = tri_cross(w.pts(i)) * out;
        for a in w.t[i] {
            normal[a] += c;
        }
    }
    let all: Vec<usize> = (0..w.v.len()).collect();
    let raw = spread(&all, |&a| {
        let n = normal[a].normalized();
        if w.vt[a].is_empty() || n.len() < 0.5 {
            return 1.0;
        }
        let side = if n.x.abs() < 0.7 { Vec3::new(1.0, 0.0, 0.0) } else { Vec3::new(0.0, 1.0, 0.0) };
        let x = n.cross(side).normalized();
        let y = n.cross(x);
        let from = w.v[a] + n * (diag * 1e-4);
        let open = (0..RAYS)
            .filter(|&k| {
                let u = (k as f64 + 0.5) / RAYS as f64;
                let (s, c) = (golden * k as f64).sin_cos();
                let d = (x * c + y * s) * u.sqrt() + n * (1.0 - u).sqrt();
                tree.ray(from, d, reach, true).is_none()
            })
            .count();
        open as f64 / RAYS as f64
    });
    spread(&all, |&a| {
        let ring = w.ring(a);
        ring.iter().map(|&b| raw[b]).fold(raw[a], |s, x| s + x) / (ring.len() + 1) as f64
    })
}

/// Draw the inside of narrow dents out to a skin over the rim: every vertex that sees too little sky
/// goes to the middle of its neighbours, over and over, while the rest stay where they are. Returns how
/// many vertices that was.
fn fill_dents(w: &mut Work, diag: f64, opts: &ReduceOptions) -> usize {
    if opts.dent <= 0.0 || opts.dent_sky <= 0.0 {
        return 0;
    }
    let tree = Tree::new(w.live_tris().map(|i| w.pts(i)).collect());
    let seen = sky(w, &tree, diag, opts.dent * diag);
    // A dent with one rim and no handles can be drawn out to a skin. Anything else, such as a narrow
    // tunnel or a pocket joined to another, would shrink to a string or a point and hold its triangles
    // there for good; it is cut out and its rims are closed instead.
    let mut deep: Vec<bool> = (0..w.v.len()).map(|a| seen[a] < opts.dent_sky && !w.vt[a].is_empty() && !w.is_open(a)).collect();
    let mut count = deep.iter().filter(|d| **d).count();
    let mut marked = vec![false; w.t.len()];
    let mut done = vec![false; w.v.len()];
    let mut stay = Vec::new();
    for s in 0..w.v.len() {
        if !deep[s] || done[s] {
            continue;
        }
        done[s] = true;
        let mut verts = vec![s];
        let mut k = 0;
        while k < verts.len() {
            for b in w.ring(verts[k]) {
                if deep[b] && !std::mem::replace(&mut done[b], true) {
                    verts.push(b);
                }
            }
            k += 1;
        }
        // Vertices inside minus edges that touch them plus triangles that touch them: 1 for a disc.
        let mut tris: Vec<usize> = verts.iter().flat_map(|&a| w.vt[a].iter().copied()).collect();
        tris.sort_unstable();
        tris.dedup();
        let mut edges: Vec<(usize, usize)> = verts.iter().flat_map(|&a| w.ring(a).into_iter().map(move |b| (a.min(b), a.max(b)))).collect();
        edges.sort_unstable();
        edges.dedup();
        if verts.len() as i64 - edges.len() as i64 + tris.len() as i64 != 1 {
            tris.iter().for_each(|&i| marked[i] = true);
            stay.extend(verts);
        }
    }
    let before = w.t.len();
    seal(w, &marked, opts.dent * 2.0 * diag, opts.dent * diag);
    for a in stay {
        // Cut out, or left as it was.
        deep[a] = false;
        if !w.vt[a].is_empty() && w.vt[a].iter().all(|&i| i < before) {
            count -= 1;
        }
    }
    split_fans(w);
    deep.resize(w.v.len(), false);
    // Rims of open sheets hold the outline.
    let inside: Vec<(usize, Ring)> = (0..w.v.len()).filter(|&a| deep[a] && !w.vt[a].is_empty()).map(|a| (a, w.ring(a))).collect();
    let still = (diag * 1e-6).powi(2);
    for _ in 0..1000 {
        let mut most = 0.0f64;
        for (a, ring) in &inside {
            let mid = ring.iter().fold(Vec3::ZERO, |s, &b| s + w.v[b]) * (1.0 / ring.len() as f64);
            most = most.max((mid - w.v[*a]).len_sq());
            w.v[*a] = mid;
        }
        if most < still {
            break;
        }
    }
    count
}

/// Error planes of the outline at each vertex, before weighting: for each viewing direction, each edge
/// that lies on the outline against an empty background adds the plane that holds the edge and the
/// direction. Also returns the mean outline length over the directions.
fn outline_planes(w: &Work, tree: &Tree, diag: f64, views: usize) -> (Vec<Quadric>, f64) {
    let dirs = half_sphere(views);
    let mut q = vec![Quadric::default(); w.v.len()];
    let mut total = 0.0;
    let each = 1.0 / views.max(1) as f64;
    for (a, b) in w.edges() {
        let on = w.on_edge(a, b);
        let (p0, p1) = (w.v[a], w.v[b]);
        let along = p1 - p0;
        let len = along.len();
        if len <= 0.0 {
            continue;
        }
        let n: SmallVec<[Vec3; 2]> = on.iter().map(|&i| tri_cross(w.pts(i)).normalized()).collect();
        let out = n.iter().fold(Vec3::ZERO, |s, &x| s + x).normalized();
        let from = (p0 + p1) * 0.5 + out * (diag * 1e-5);
        for &d in &dirs {
            if n.len() == 2 && n[0].dot(d) * n[1].dot(d) >= 0.0 {
                continue;
            }
            let m = along.cross(d);
            let seen = m.len();
            if seen < 1e-9 * len
                || tree.ray(from, d, diag * 2.0, true).is_some()
                || tree.ray(from, d * -1.0, diag * 2.0, true).is_some()
            {
                continue;
            }
            total += seen * each;
            let plane = Quadric::plane(m * (1.0 / seen), p0, seen * each * 0.5);
            q[a].add(&plane);
            q[b].add(&plane);
        }
    }
    (q, total)
}

// ------------------------------------------------------------------ round parts

/// A round part found in the shape (a wheel, a post, a barrel), given `sides` sides before the reduction.
#[derive(Debug, Clone, Default, Serialize)]
pub struct RoundPart {
    /// Direction of its axis: one of the box's three.
    pub axis: [f64; 3],
    /// The point on the axis halfway along its round side.
    pub centre: [f64; 3],
    /// Radius, as a share of the diagonal.
    pub radius: f64,
    /// Length of its round side along the axis, as a share of the diagonal.
    pub length: f64,
    pub sides: usize,
    /// Ends made flat: a wheel's faces (0, 1 or 2).
    pub flat_ends: usize,
    /// Ends with a face that were left as they are, because something goes on from them (an axle, a body).
    pub held_ends: usize,
}

/// Vertex normals, facing out, averaged over the neighbours, and the area each vertex stands for.
fn vertex_normals(w: &Work) -> (Vec<Vec3>, Vec<f64>) {
    let out = facing(w);
    let mut raw = vec![Vec3::ZERO; w.v.len()];
    let mut area = vec![0.0; w.v.len()];
    for i in w.live_tris() {
        let c = tri_cross(w.pts(i)) * out;
        for a in w.t[i] {
            raw[a] += c;
            area[a] += c.len() / 6.0;
        }
    }
    let n = (0..w.v.len()).map(|a| w.ring(a).iter().fold(raw[a], |s, &b| s + raw[b]).normalized()).collect();
    (n, area)
}

/// The circle `(centre, radius)` nearest the weighted points, by the algebraic fit of Kåsa.
fn fit_circle(pts: &[(f64, f64, f64)]) -> Option<((f64, f64), f64)> {
    // x^2 + y^2 = a x + b y + c, least squares
    let mut m = [0.0f64; 6];
    let mut r = Vec3::ZERO;
    for &(x, y, wt) in pts {
        let z = x * x + y * y;
        m[0] += wt * x * x;
        m[1] += wt * x * y;
        m[2] += wt * x;
        m[3] += wt * y * y;
        m[4] += wt * y;
        m[5] += wt;
        r += Vec3::new(x * z, y * z, z) * wt;
    }
    let s = solve3(m, r)?;
    let (cx, cy) = (s.x / 2.0, s.y / 2.0);
    let rr = s.z + cx * cx + cy * cy;
    (rr > 0.0).then(|| ((cx, cy), rr.sqrt()))
}

/// The weighted `q` quantile of `(value, weight)` pairs.
fn quantile(mut v: Vec<(f64, f64)>, q: f64) -> f64 {
    v.sort_by(|a, b| a.0.total_cmp(&b.0));
    let total: f64 = v.iter().map(|x| x.1).sum();
    let mut acc = 0.0;
    for &(x, wt) in &v {
        acc += wt;
        if acc >= q * total {
            return x;
        }
    }
    v.last().map_or(0.0, |x| x.0)
}

/// Lateral normals at most this far off square to the axis vote for an axis.
const ROUND_LATERAL: f64 = 0.3;
/// How much more a round part's surface weighs than the rest, so its sides are the last to go.
const ROUND_HOLD: f64 = 4.0;
/// A normal this square to the axis is on the straight round side.
const ROUND_STRAIGHT: f64 = 0.12;

/// Find round parts and give each of them N sides, so that the reduction keeps a wheel a clean prism instead of a
/// lumpy crystal: every vertex near the part moves out from or in to its axis, onto the N-sided shape through its own
/// distance from the axis, so the profile along the axis stays and only the circle turns into a polygon; and an end
/// that is a flat face (a wheel's side) is made flat. Returns the parts and, for each vertex, how much it belongs to one
/// (0 to 1).
///
/// A round part is found where the normals of a band of surface all meet one axis parallel to one of the box's axes: at
/// least three quarters of the way round, its distance from the axis even (within 3% of the radius) and the same along
/// the part (within 8%), most of it square to the axis, its radius 2% to 30% of the diagonal. A ball meets every axis
/// but is not straight; a leg tapers.
fn round_parts(w: &mut Work, diag: f64, opts: &ReduceOptions) -> (Vec<RoundPart>, Vec<f64>) {
    let mut hold = vec![0.0; w.v.len()];
    if opts.round <= 0.0 {
        return (Vec::new(), hold);
    }
    let (n, area) = vertex_normals(w);
    let used: Vec<usize> = (0..w.v.len()).filter(|&a| !w.vt[a].is_empty() && area[a] > 0.0).collect();
    if used.is_empty() {
        return (Vec::new(), hold);
    }
    let (h, rmin, rmax) = (0.004 * diag, 0.02 * diag, 0.3 * diag);
    let gap = opts.round * diag * (1000.0 / opts.faces as f64).sqrt();
    let mut claimed = vec![false; w.v.len()];
    // (axis index, centre u, centre v, radius, core w range, sides, flat ends: (side, plane, core end))
    type Found = (usize, (f64, f64), f64, (f64, f64), usize, Vec<(f64, f64, f64)>, f64, usize);
    let mut found: Vec<Found> = Vec::new();
    let axes = [Vec3::new(1.0, 0.0, 0.0), Vec3::new(0.0, 1.0, 0.0), Vec3::new(0.0, 0.0, 1.0)];
    for k in 0..3 {
        let (ax, ua, va) = (axes[k], axes[(k + 1) % 3], axes[(k + 2) % 3]);
        let lat: Vec<(usize, f64, f64, f64, f64)> = used
            .iter()
            .filter(|&&a| n[a].dot(ax).abs() < ROUND_LATERAL)
            .filter_map(|&a| {
                let (mu, mv) = (n[a].dot(ua), n[a].dot(va));
                let l = (mu * mu + mv * mv).sqrt();
                (l > 1e-9).then(|| (a, w.v[a].dot(ua), w.v[a].dot(va), mu / l, mv / l))
            })
            .collect();
        if lat.is_empty() {
            continue;
        }
        let (mut u0, mut u1, mut v0, mut v1) = (f64::MAX, f64::MIN, f64::MAX, f64::MIN);
        for &a in &used {
            let (u, v) = (w.v[a].dot(ua), w.v[a].dot(va));
            (u0, u1, v0, v1) = (u0.min(u), u1.max(u), v0.min(v), v1.max(v));
        }
        let (nu, nv, nt) = (((u1 - u0) / h).ceil() as usize + 1, ((v1 - v0) / h).ceil() as usize + 1, ((rmax - rmin) / h).ceil() as usize + 1);
        let cell = |iu: usize, iv: usize, it: usize| (it * nv + iv) * nu + iu;
        // Each vertex votes along its normal, inwards, for the centre and radius of its circle.
        // Each vote also adds its direction: round a circle they cancel, along a flat side they add up.
        let mut votes = vec![[0.0f32; 3]; nu * nv * nt];
        // and which eighth of the circle it came from.
        let mut eighths = vec![0u8; nu * nv * nt];
        for &(a, u, v, mu, mv) in &lat {
            for it in 0..nt {
                let t = rmin + it as f64 * h;
                let (cu, cv) = (((u - mu * t - u0) / h).round(), ((v - mv * t - v0) / h).round());
                if cu < 0.0 || cv < 0.0 || cu >= nu as f64 || cv >= nv as f64 {
                    break;
                }
                let at = cell(cu as usize, cv as usize, it);
                eighths[at] |= 1 << (((mv.atan2(mu) + std::f64::consts::PI) / std::f64::consts::TAU * 8.0) as u32).min(7);
                let c = &mut votes[at];
                let wt = area[a] as f32;
                c[0] += wt;
                c[1] += wt * mu as f32;
                c[2] += wt * mv as f32;
            }
        }
        let near = |iu: usize, iv: usize, it: usize, f: &mut dyn FnMut(usize, usize, usize)| {
            for dt in -1i64..=1 {
                for dv in -1i64..=1 {
                    for du in -1i64..=1 {
                        let (x, y, z) = (iu as i64 + du, iv as i64 + dv, it as i64 + dt);
                        if x >= 0 && y >= 0 && z >= 0 && (x as usize) < nu && (y as usize) < nv && (z as usize) < nt {
                            f(x as usize, y as usize, z as usize);
                        }
                    }
                }
            }
        };
        let mut sum = vec![0.0f32; votes.len()];
        for it in 0..nt {
            for iv in 0..nv {
                for iu in 0..nu {
                    if votes[cell(iu, iv, it)][0] > 0.0 {
                        let (mut s, mut seen) = ([0.0f32; 3], 0u8);
                        near(iu, iv, it, &mut |x, y, z| {
                            let c = votes[cell(x, y, z)];
                            s = [s[0] + c[0], s[1] + c[1], s[2] + c[2]];
                            seen |= eighths[cell(x, y, z)];
                        });
                        sum[cell(iu, iv, it)] = (s[0] - (s[1] * s[1] + s[2] * s[2]).sqrt()) * seen.count_ones() as f32 / 8.0;
                    }
                }
            }
        }
        let mut peaks: Vec<(f32, usize, usize, usize)> = Vec::new();
        for it in 0..nt {
            let r = rmin + it as f64 * h;
            // A band a fifth of the radius wide, half of the way round.
            let least = (std::f64::consts::PI * r * 0.2 * r) as f32;
            for iv in 0..nv {
                for iu in 0..nu {
                    let s = sum[cell(iu, iv, it)];
                    if s < least {
                        continue;
                    }
                    let mut top = true;
                    near(iu, iv, it, &mut |x, y, z| top &= sum[cell(x, y, z)] <= s);
                    if top {
                        peaks.push((s, iu, iv, it));
                    }
                }
            }
        }
        // The most surface, and the most for the radius (how wide a band it is): the many small meetings of normals on
        // large flat sides come last either way.
        let order = |p: &mut Vec<(f32, usize, usize, usize)>| p.sort_by(|a, b| b.0.total_cmp(&a.0).then((a.1, a.2, a.3).cmp(&(b.1, b.2, b.3))));
        let mut wide: Vec<_> = peaks.iter().map(|&(s, iu, iv, it)| (s / (rmin + it as f64 * h) as f32, iu, iv, it)).collect();
        order(&mut peaks);
        order(&mut wide);
        let mut picked: Vec<(usize, usize, usize)> = peaks.iter().take(24).chain(wide.iter().take(24)).map(|p| (p.1, p.2, p.3)).collect();
        let mut seen = HashSet::new();
        picked.retain(|p| seen.insert(*p));
        let peaks: Vec<(f32, usize, usize, usize)> = picked.into_iter().map(|(iu, iv, it)| (0.0, iu, iv, it)).collect();
        for &(_, iu, iv, it) in &peaks {
            let (cu, cv, r0) = (u0 + iu as f64 * h, v0 + iv as f64 * h, rmin + it as f64 * h);
            let on = |c: (f64, f64), r: f64, tol: f64, lo: f64, hi: f64| -> Vec<usize> {
                lat.iter()
                    .enumerate()
                    .filter(|(_, &(a, u, v, mu, mv))| {
                        let (du, dv) = (u - c.0, v - c.1);
                        let d = (du * du + dv * dv).sqrt();
                        let x = w.v[a].dot(ax);
                        d > 0.0 && (d - r).abs() <= tol && (du * mu + dv * mv) / d >= 0.85 && x >= lo && x <= hi
                    })
                    .map(|(i, _)| i)
                    .collect()
            };
            let first = on((cu, cv), r0, (0.1 * r0).max(2.0 * h), f64::MIN, f64::MAX);
            // Parts on one axis, such as the wheels of one side and the other, are apart along it.
            let mut along: Vec<(f64, usize)> = first.iter().map(|&i| (w.v[lat[i].0].dot(ax), i)).collect();
            along.sort_by(|a, b| a.0.total_cmp(&b.0));
            let split = (0.3 * r0).max(0.01 * diag);
            let mut groups: Vec<Vec<(f64, usize)>> = Vec::new();
            for x in along {
                match groups.last_mut() {
                    Some(g) if x.0 - g[g.len() - 1].0 <= split => g.push(x),
                    _ => groups.push(vec![x]),
                }
            }
            // A few bits of something else between two parts (an axle, a bumper) do not join them: split where the
            // surface on the circle is under a twentieth of its densest.
            let bin = 0.1 * r0;
            groups = groups
                .into_iter()
                .flat_map(|g| {
                    let start = g[0].0;
                    let mut dens = vec![0.0f64; ((g[g.len() - 1].0 - start) / bin) as usize + 1];
                    for &(x, i) in &g {
                        dens[((x - start) / bin) as usize] += area[lat[i].0];
                    }
                    let top = dens.iter().fold(0.0f64, |m, &d| m.max(d));
                    let mut out: Vec<Vec<(f64, usize)>> = Vec::new();
                    let mut last = usize::MAX;
                    for x in g {
                        let b = ((x.0 - start) / bin) as usize;
                        if dens[b] < 0.05 * top {
                            continue;
                        }
                        if last == usize::MAX || dens[last.min(b)..b].iter().any(|&d| d < 0.05 * top) {
                            out.push(Vec::new());
                        }
                        out.last_mut().map(|o| o.push(x));
                        last = b;
                    }
                    out
                })
                .collect();
            for g in groups {
                let (lo, hi) = (g[0].0, g[g.len() - 1].0);
                let (mut c, mut r) = ((cu, cv), r0);
                let mut sup: Vec<usize> = g.iter().map(|x| x.1).collect();
                for _ in 0..3 {
                    let pts: Vec<(f64, f64, f64)> = sup.iter().map(|&i| (lat[i].1 - c.0, lat[i].2 - c.1, area[lat[i].0])).collect();
                    let Some((m, rr)) = fit_circle(&pts) else { break };
                    (c, r) = ((c.0 + m.0, c.1 + m.1), rr);
                    sup = on(c, r, 0.08 * r, lo - 0.15 * r, hi + 0.15 * r);
                }
                if r < rmin || r > rmax || sup.is_empty() {
                    continue;
                }
                let total: f64 = sup.iter().map(|&i| area[lat[i].0]).sum();
                if total < std::f64::consts::PI * r * 0.2 * r {
                    continue;
                }
                let mut bins = [0.0f64; 36];
                let (mut dev, mut straight) = (0.0, 0.0);
                for &i in &sup {
                    let (a, u, v, _, _) = lat[i];
                    let (du, dv) = (u - c.0, v - c.1);
                    let b = (((dv.atan2(du) + std::f64::consts::PI) / std::f64::consts::TAU * 36.0) as usize).min(35);
                    bins[b] += area[a];
                    dev += area[a] * ((du * du + dv * dv).sqrt() - r).powi(2);
                    if n[a].dot(ax).abs() < ROUND_STRAIGHT {
                        straight += area[a];
                    }
                }
                let round_enough = bins.iter().filter(|&&b| b > 0.15 * total / 36.0).count() >= 27;
                if !round_enough || (dev / total).sqrt() > 0.03 * r || straight < 0.5 * total {
                    continue;
                }
                if sup.iter().filter(|&&i| claimed[lat[i].0]).count() * 10 > sup.len() * 3 {
                    continue;
                }
                let core: Vec<(f64, f64)> =
                    sup.iter().filter(|&&i| n[lat[i].0].dot(ax).abs() < ROUND_STRAIGHT).map(|&i| (w.v[lat[i].0].dot(ax), area[lat[i].0])).collect();
                let (c0, c1) = (quantile(core.clone(), 0.02), quantile(core, 0.98));
                if c1 - c0 < 0.3 * r {
                    continue;
                }
                // Even along the part: a leg or a cone tapers.
                let mut slices = [(0.0f64, 0.0f64); 3];
                for &i in &sup {
                    let (a, u, v, _, _) = lat[i];
                    let x = w.v[a].dot(ax);
                    if x < c0 || x > c1 {
                        continue;
                    }
                    let s = (((x - c0) / (c1 - c0) * 3.0) as usize).min(2);
                    slices[s].0 += area[a] * ((u - c.0).powi(2) + (v - c.1).powi(2)).sqrt();
                    slices[s].1 += area[a];
                }
                let radii: Vec<f64> = slices.iter().filter(|s| s.1 > 0.0).map(|s| s.0 / s.1).collect();
                let spread = radii.iter().fold(f64::MIN, |m, &x| m.max(x)) - radii.iter().fold(f64::MAX, |m, &x| m.min(x));
                if spread > 0.08 * r {
                    continue;
                }
                for &i in &sup {
                    claimed[lat[i].0] = true;
                }
                let sides = if gap >= r { 8 } else { (std::f64::consts::PI / (1.0 - gap / r).acos()).round().clamp(8.0, 16.0) as usize };
                // A flat end: surface facing along the axis inside the radius, near the end of the round side, over a
                // third of the disc.
                let (mut ends, mut held) = (Vec::new(), 0);
                for (side, end) in [(-1.0, c0), (1.0, c1)] {
                    let mut face = Vec::new();
                    for &a in &used {
                        let p = w.v[a];
                        let (du, dv) = (p.dot(ua) - c.0, p.dot(va) - c.1);
                        let x = side * p.dot(ax);
                        if du * du + dv * dv < (0.95 * r).powi(2) && x >= side * end - 0.6 * r && x <= side * end + 0.4 * r && side * n[a].dot(ax) > 0.7 {
                            face.push((x, area[a]));
                        }
                    }
                    if face.iter().map(|f| f.1).sum::<f64>() <= 0.35 * std::f64::consts::PI * r * r {
                        continue;
                    }
                    // An end something else goes on from (an axle, a body, a frame: surface inside the radius past
                    // where a cap would stand) is left as it is: flattening it presses that onto the face (on the truck,
                    // the inner wheel faces: crossing triangles and a slit in the cut).
                    let past: f64 = used
                        .iter()
                        .filter(|&&a| {
                            let p = w.v[a];
                            let (du, dv) = (p.dot(ua) - c.0, p.dot(va) - c.1);
                            let x = side * p.dot(ax) - side * end;
                            du * du + dv * dv < r * r && x > 0.4 * r && x <= 1.2 * r
                        })
                        .map(|&a| area[a])
                        .sum();
                    if past > 0.1 * std::f64::consts::PI * r * r {
                        held += 1;
                        continue;
                    }
                    // The face lies where most of it is: a rim standing proud of it, or a hub, does not move it.
                    ends.push((side, side * quantile(face, 0.75).max(side * end), end));
                }
                // A ball's middle is round and square to any axis, but has no flat end and is not long.
                if ends.is_empty() && c1 - c0 < r {
                    continue;
                }
                found.push((k, c, r, (c0, c1), sides, ends, total, held));
            }
        }
    }
    // Biggest first; no more than a quarter of the budget goes to round sides and ends (about 4 triangles a side).
    found.sort_by(|a, b| b.6.total_cmp(&a.6).then(a.0.cmp(&b.0)));
    let mut spent = 0;
    found.retain(|f| {
        spent += 4 * f.4;
        spent * 4 <= opts.faces
    });
    let mut parts = Vec::new();
    for (k, c, r, (c0, c1), sides, ends, _, held) in found {
        let (ax, ua, va) = (axes[k], axes[(k + 1) % 3], axes[(k + 2) % 3]);
        // One side lies flat at the bottom; on an upright part one faces the front.
        // (Z is up, -Y the front.)
        let rest = if k == 2 { Vec3::new(0.0, -1.0, 0.0) } else { Vec3::new(0.0, 0.0, -1.0) };
        let start = rest.dot(va).atan2(rest.dot(ua));
        let step = std::f64::consts::TAU / sides as f64;
        let grow = 2.0 / (1.0 + (step / 2.0).cos());
        let lo = ends.iter().find(|e| e.0 < 0.0).map_or(c0, |e| e.1) - 0.1 * r;
        let hi = ends.iter().find(|e| e.0 > 0.0).map_or(c1, |e| e.1) + 0.1 * r;
        for a in 0..w.v.len() {
            if w.vt[a].is_empty() {
                continue;
            }
            let p = w.v[a];
            let x = p.dot(ax);
            let (du, dv) = (p.dot(ua) - c.0, p.dot(va) - c.1);
            let d = (du * du + dv * dv).sqrt();
            let along = ((lo - x).max(x - hi).max(0.0) / (0.15 * r)).min(1.0);
            let wt = (1.0 - along) * ((1.2 * r - d) / (0.12 * r)).clamp(0.0, 1.0);
            if wt <= 0.0 {
                continue;
            }
            hold[a] = f64::max(hold[a], wt);
            let mut q = p;
            if d > 0.0 {
                let th = dv.atan2(du) - start;
                let phi = th - (th / step).round() * step;
                let s = 1.0 + wt * (grow * (step / 2.0).cos() / phi.cos() - 1.0);
                q = q + (ua * du + va * dv) * (s - 1.0);
            }
            for &(side, plane, end) in &ends {
                let sx = side * x;
                // Everything from a third of the radius in from the end of the round side comes out to the face, the
                // deeper the less, and inside the rim from deeper, for a hub sunk into the face; never from past the
                // middle. No point passes another along the axis, so nothing folds over.
                let reach = (0.35 + 2.0 * ((0.95 * r - d) / (0.1 * r)).clamp(0.0, 1.0)) * r;
                let from = (side * end - reach).max(side * (lo + hi) / 2.0);
                let f = ((sx - from) / (side * end - 0.1 * r - from).max(1e-9 * diag)).clamp(0.0, 1.0)
                    * ((1.05 * r - d) / (0.05 * r)).clamp(0.0, 1.0)
                    * (1.0 - along);
                // A hub cap or a bulge standing proud of the face goes back to it too.
                let f = if sx > side * plane { ((1.05 * r - d) / (0.05 * r)).clamp(0.0, 1.0) * (1.0 - along) } else { f };
                if f > 0.0 {
                    q = q + ax * (side * (side * plane - sx) * f);
                }
            }
            w.v[a] = q;
        }
        let mid = ax * ((c0 + c1) / 2.0) + ua * c.0 + va * c.1;
        parts.push(RoundPart {
            axis: ax.to_array(),
            centre: mid.to_array(),
            radius: r / diag,
            length: (c1 - c0) / diag,
            sides,
            flat_ends: ends.len(),
            held_ends: held,
        });
    }
    (parts, hold)
}

// ------------------------------------------------------------------ loops of edges that are kept

/// How an edge may collapse when loops are kept.
enum Slide {
    /// Neither end is on a loop.
    Free,
    /// One end is on a loop: the other comes to it.
    To(Vec3),
    /// Two neighbours on one loop: anywhere in its plane.
    Within(Vec3),
    /// It would break a loop, or leave it too few sides.
    Never,
}

/// The loops of edges cut round the bends. Each vertex is on one loop at most.
#[derive(Clone, Default)]
struct Loops {
    /// Loop of each vertex, from 1; 0 or past the end: none.
    of: Vec<u32>,
    next: HashMap<usize, usize>,
    prev: HashMap<usize, usize>,
    /// Unit normal, least sides, and sides now, of each loop.
    kept: Vec<(Vec3, usize, usize)>,
}

impl Loops {
    fn at(&self, a: usize) -> usize {
        self.of.get(a).map_or(0, |&k| k as usize)
    }

    /// The normal of the plane the vertex must stay in.
    fn plane(&self, a: usize) -> Option<Vec3> {
        (self.at(a) > 0).then(|| self.kept[self.at(a) - 1].0)
    }

    /// The edge is a side of a loop.
    fn side(&self, a: usize, b: usize) -> bool {
        self.at(a) > 0 && (self.next.get(&a) == Some(&b) || self.prev.get(&a) == Some(&b))
    }

    fn slide(&self, w: &Work, u: usize, v: usize) -> Slide {
        match (self.at(u), self.at(v)) {
            (0, 0) => Slide::Free,
            (_, 0) => Slide::To(w.v[u]),
            (0, _) => Slide::To(w.v[v]),
            (k, _) if self.side(u, v) && self.kept[k - 1].2 > self.kept[k - 1].1 => Slide::Within(self.kept[k - 1].0),
            _ => Slide::Never,
        }
    }

    /// `v` has gone into `u`.
    fn merge(&mut self, u: usize, v: usize) {
        let k = self.at(v);
        if k == 0 {
            return;
        }
        let (Some(p), Some(n)) = (self.prev.remove(&v), self.next.remove(&v)) else { return };
        self.of[v] = 0;
        if self.at(u) == 0 {
            self.of.resize(self.of.len().max(u + 1), 0);
            self.of[u] = k as u32;
            self.join(p, u);
            self.join(u, n);
        } else {
            self.kept[k - 1].2 -= 1;
            if p == u {
                self.join(u, n);
            } else {
                self.join(p, u);
            }
        }
    }

    fn join(&mut self, a: usize, b: usize) {
        self.next.insert(a, b);
        self.prev.insert(b, a);
    }

    /// `m` was put into the edge between `a` and `b`.
    fn split(&mut self, a: usize, b: usize, m: usize) {
        if !self.side(a, b) {
            return;
        }
        let k = self.at(a);
        let (a, b) = if self.next.get(&a) == Some(&b) { (a, b) } else { (b, a) };
        self.of.resize(self.of.len().max(m + 1), 0);
        self.of[m] = k as u32;
        self.join(a, m);
        self.join(m, b);
        self.kept[k - 1].2 += 1;
    }

    /// Cut the asked-for loop into the mesh.
    fn cut(&mut self, w: &mut Work, spec: &RingSpec) -> Result<usize, &'static str> {
        let (at, n) = (Vec3::from_array(spec.at), Vec3::from_array(spec.normal).normalized());
        let high = |p: Vec3| (p - at).dot(n);
        let above: Vec<bool> = w.v.iter().map(|&p| high(p) >= 0.0).collect();
        let crossed = |w: &Work, i: usize| w.t[i].iter().any(|&a| above[a]) != w.t[i].iter().all(|&a| above[a]);
        // Two directions in the plane, to count how often a loop goes round the place.
        let side = if n.x.abs() < 0.6 { Vec3::new(1.0, 0.0, 0.0) } else { Vec3::new(0.0, 1.0, 0.0) };
        let e1 = n.cross(side).normalized();
        let e2 = n.cross(e1);
        let point = |w: &Work, a: usize, b: usize| {
            let (ha, hb) = (high(w.v[a]), high(w.v[b]));
            // Not right at an end: that would leave a triangle with no area.
            w.v[a] + (w.v[b] - w.v[a]) * (ha / (ha - hb)).clamp(0.05, 0.95)
        };
        let mut seen: HashSet<usize> = HashSet::new();
        let mut best: Option<(f64, Vec<(usize, usize, usize)>)> = None;
        let mut why = "the plane meets no closed loop round the place";
        for s in w.live_tris() {
            if seen.contains(&s) || !crossed(w, s) {
                continue;
            }
            // Walk from triangle to triangle over the edges that run from below to above.
            let (mut i, mut path, mut closed) = (s, Vec::new(), false);
            while seen.insert(i) {
                let t = w.t[i];
                let Some(k) = (0..3).find(|&k| !above[t[k]] && above[t[(k + 1) % 3]]) else { break };
                let (a, b) = (t[k], t[(k + 1) % 3]);
                path.push((i, a, b));
                let Some((next, _)) = w.left_of(b, a) else { break };
                if w.on_edge(a, b).len() != 2 {
                    break;
                }
                i = next;
                closed = i == s;
            }
            if !closed || path.len() < spec.sides {
                continue;
            }
            let pts: Vec<Vec3> = path.iter().map(|&(_, a, b)| point(w, a, b)).collect();
            let far = pts.iter().map(|&p| (p - at).len()).fold(0.0, f64::max);
            let flat: Vec<(f64, f64)> = pts.iter().map(|&p| ((p - at).dot(e1), (p - at).dot(e2))).collect();
            let turns: f64 = (0..flat.len())
                .map(|k| {
                    let (a, b) = (flat[k], flat[(k + 1) % flat.len()]);
                    (a.0 * b.1 - a.1 * b.0).atan2(a.0 * b.0 + a.1 * b.1)
                })
                .sum();
            if turns.abs() < std::f64::consts::PI {
                continue;
            }
            if far > spec.reach {
                why = "the loop runs past the limb, onto the body";
                continue;
            }
            if path.iter().any(|&(_, a, b)| self.side(a, b)) {
                why = "it would cross another loop";
                continue;
            }
            // The outermost: inside it may lie the wall of a hollow.
            if best.as_ref().is_none_or(|b| far > b.0) {
                best = Some((far, path));
            }
        }
        let Some((_, path)) = best else { return Err(why) };
        self.kept.push((n, spec.sides, path.len()));
        let (k, base, len) = (self.kept.len() as u32, w.v.len(), path.len());
        let mut mid: HashMap<(usize, usize), usize> = HashMap::new();
        for &(_, a, b) in &path {
            mid.insert((a, b), w.v.len());
            w.v.push(point(w, a, b));
            w.vt.push(Ring::new());
        }
        self.of.resize(w.v.len(), 0);
        for j in 0..len {
            self.of[base + j] = k;
            self.join(base + j, base + (j + 1) % len);
        }
        let m = |a: usize, b: usize| if above[b] { mid[&(a, b)] } else { mid[&(b, a)] };
        for (i, ..) in path {
            let (t, src) = (w.t[i], w.src[i]);
            let ups = t.iter().filter(|&&a| above[a]).count();
            // The corner that is alone on its side.
            let Some(o) = (0..3).find(|&o| above[t[o]] == (ups == 1)) else { continue };
            let (a, b, c) = (t[o], t[(o + 1) % 3], t[(o + 2) % 3]);
            let (ab, ca) = (m(a, b), m(c, a));
            w.kill(i);
            w.push([a, ab, ca], src);
            // The shorter way across the four-sided rest.
            if (w.v[ab] - w.v[c]).len_sq() <= (w.v[ca] - w.v[b]).len_sq() {
                w.push([ab, b, c], src);
                w.push([ab, c, ca], src);
            } else {
                w.push([ab, b, ca], src);
                w.push([ca, b, c], src);
            }
        }
        Ok(k as usize)
    }

    /// Sides of loop `k` (from 1) as they lie in the mesh; 0 when an edge of it is missing.
    fn sides(&self, w: &Work, k: usize) -> usize {
        let Some(s) = (0..self.of.len()).find(|&a| self.at(a) == k) else { return 0 };
        let (mut a, mut n) = (s, 0);
        loop {
            let Some(&b) = self.next.get(&a) else { return 0 };
            if w.on_edge(a, b).is_empty() || n > self.of.len() {
                return 0;
            }
            (a, n) = (b, n + 1);
            if a == s {
                return n;
            }
        }
    }
}

/// How much more the surface at `p` weighs for the places that are held.
fn held(holds: &[HoldSpec], p: Vec3) -> f64 {
    holds.iter().fold(1.0, |m, h| {
        let (a, b) = (Vec3::from_array(h.a), Vec3::from_array(h.b));
        let ab = b - a;
        let t = ((p - a).dot(ab) / ab.len_sq().max(f64::MIN_POSITIVE)).clamp(0.0, 1.0);
        let off = ((p - a - ab * t).len() - h.radius) / (0.5 * h.radius);
        f64::max(m, 1.0 + (h.weight - 1.0) * (1.0 - off).clamp(0.0, 1.0))
    })
}

// ------------------------------------------------------------------ grid of triangles for the crossing guard

struct Grid {
    cell: f64,
    cells: HashMap<(i32, i32, i32), Vec<u32>>,
    stamp: Vec<u32>,
    now: u32,
}

impl Grid {
    /// Cells about as large as a triangle: much smaller ones make every look-up for a large triangle
    /// visit thousands.
    fn new(w: &Work, diag: f64) -> Self {
        let area: f64 = w.live_tris().map(|i| w.area(i)).sum();
        let cell = (area / w.count.max(1) as f64).sqrt().max(diag * 5e-4) * 2.0;
        let mut g = Self { cell, cells: HashMap::new(), stamp: Vec::new(), now: 0 };
        for i in w.live_tris() {
            g.insert(i, w.pts(i));
        }
        g
    }

    fn range(&self, p: [Vec3; 3]) -> [std::ops::RangeInclusive<i32>; 3] {
        let (lo, hi) = tri_box(p);
        let k = |x: f64| (x / self.cell).floor() as i32;
        [k(lo.x)..=k(hi.x), k(lo.y)..=k(hi.y), k(lo.z)..=k(hi.z)]
    }

    fn insert(&mut self, i: usize, p: [Vec3; 3]) {
        let [rx, ry, rz] = self.range(p);
        for x in rx {
            for y in ry.clone() {
                for z in rz.clone() {
                    let c = self.cells.entry((x, y, z)).or_default();
                    if c.last() != Some(&(i as u32)) {
                        c.push(i as u32);
                    }
                }
            }
        }
    }

    /// Live triangles outside `skip` that cross this one. Entries go stale when a triangle moves, so
    /// each is checked against its current place.
    fn crossings(&mut self, w: &Work, idx: [usize; 3], p: [Vec3; 3], skip: &[usize]) -> usize {
        self.now += 1;
        self.stamp.resize(w.t.len(), 0);
        let bb = tri_box(p);
        let mut n = 0;
        let [rx, ry, rz] = self.range(p);
        for x in rx {
            for y in ry.clone() {
                for z in rz.clone() {
                    let Some(c) = self.cells.get_mut(&(x, y, z)) else { continue };
                    c.retain(|&i| w.live[i as usize]);
                    for &i in c.iter() {
                        let i = i as usize;
                        if std::mem::replace(&mut self.stamp[i], self.now) == self.now || skip.contains(&i) {
                            continue;
                        }
                        let q = w.pts(i);
                        if !boxes_apart(bb, tri_box(q)) && triangles_cross(idx, p, w.t[i], q) {
                            n += 1;
                        }
                    }
                }
            }
        }
        n
    }
}

// ------------------------------------------------------------------ collapse

struct Item {
    cost: f64,
    u: usize,
    v: usize,
    ver: (u32, u32),
    /// How far the guards are loosened for this try.
    level: u8,
    /// Only the newest entry of an edge counts.
    ticket: u32,
}

impl PartialEq for Item {
    fn eq(&self, o: &Self) -> bool {
        self.cmp(o).is_eq()
    }
}
impl Eq for Item {}
impl PartialOrd for Item {
    fn partial_cmp(&self, o: &Self) -> Option<std::cmp::Ordering> {
        Some(self.cmp(o))
    }
}
impl Ord for Item {
    fn cmp(&self, o: &Self) -> std::cmp::Ordering {
        o.cost.total_cmp(&self.cost).then_with(|| o.u.cmp(&self.u)).then_with(|| o.v.cmp(&self.v))
    }
}

/// How many times cheaper a collapse that needs looser guards must be than one that does not, for each
/// step of loosening. Less lets crossings into shapes that never needed them; more keeps triangles stuck
/// in crevices while the outline pays.
const LOOSE: f64 = 30.0;

/// New triangles that would replace old ones: vertex numbers and places.
type Patch = SmallVec<[([usize; 3], [Vec3; 3]); 16]>;

/// The triangle swings by more than about 80 degrees.
fn turned(a: [Vec3; 3], b: [Vec3; 3]) -> bool {
    let (ca, cb) = (tri_cross(a), tri_cross(b));
    let (la, lb) = (ca.len(), cb.len());
    la > 0.0 && ca.dot(cb) < 0.2 * la * lb
}

/// Replacing the triangles `old` by `new` adds no sliver, sharp fold or self-crossing that was not
/// there before. Level 1 lets slivers and sharper folds through, level 2 also crossings.
fn sound(w: &Work, grid: &mut Grid, old: &[usize], new: &Patch, opts: &ReduceOptions, diag: f64, level: u8) -> bool {
    let normals: SmallVec<[Vec3; 16]> = new.iter().map(|(_, p)| tri_cross(*p)).collect();
    if normals.iter().any(|n| n.len() <= diag * diag * 1e-14) {
        return false;
    }
    let normals: SmallVec<[Vec3; 16]> = normals.iter().map(|n| n.normalized()).collect();
    if level == 0 {
        let shape = |least: f64, p: [Vec3; 3]| least.min(tri_shape(p));
        let after = new.iter().fold(1.0, |s, (_, p)| shape(s, *p));
        if after < opts.min_shape && after < old.iter().fold(1.0, |s, &i| shape(s, w.pts(i))) {
            return false;
        }
    }
    let limit = if level == 0 { opts.max_fold } else { opts.max_fold.max(175.0) }.to_radians().cos();
    let mut worst = 1.0f64;
    for (k, (t, _)) in new.iter().enumerate() {
        for e in 0..3 {
            let (a, b) = (t[e], t[(e + 1) % 3]);
            let mut inside = false;
            for (j, (t2, _)) in new.iter().enumerate() {
                if j != k && t2.contains(&a) && t2.contains(&b) {
                    inside = true;
                    worst = worst.min(normals[k].dot(normals[j]));
                }
            }
            if !inside && a < w.v.len() && b < w.v.len() {
                for i in w.on_edge(a, b) {
                    if !old.contains(&i) {
                        worst = worst.min(normals[k].dot(tri_cross(w.pts(i)).normalized()));
                    }
                }
            }
        }
    }
    if worst < limit && worst < worst_fold(w, old) {
        return false;
    }
    if level < 2 {
        let hits: usize = new.iter().map(|(t, p)| grid.crossings(w, *t, *p, old)).sum();
        if hits > 0 && hits > old.iter().map(|&i| grid.crossings(w, w.t[i], w.pts(i), old)).sum() {
            return false;
        }
    }
    true
}

/// Cosine of the sharpest fold on the edges of these triangles.
fn worst_fold(w: &Work, tris: &[usize]) -> f64 {
    let mut worst = 1.0f64;
    for &i in tris {
        let t = w.t[i];
        let n = tri_cross(w.pts(i)).normalized();
        for k in 0..3 {
            for j in w.on_edge(t[k], t[(k + 1) % 3]) {
                if j != i {
                    worst = worst.min(n.dot(tri_cross(w.pts(j)).normalized()));
                }
            }
        }
    }
    worst
}

/// Why an edge cannot collapse now.
enum Link {
    Fine,
    Stuck,
    /// The edge and this vertex form a ring that is not a triangle: the throat of a limb or tunnel.
    Ring(usize),
}

struct Collapser<'a> {
    w: Work,
    q: Vec<Quadric>,
    ver: Vec<u32>,
    heap: BinaryHeap<Item>,
    /// How often each edge was put in the heap. Without it a refused edge comes back twice for every
    /// change near it, and its entries double each time.
    tickets: HashMap<(usize, usize), u32>,
    /// Refused edges by endpoint, tried again when that neighbourhood changes.
    refused: Vec<SmallVec<[usize; 4]>>,
    grid: Grid,
    diag: f64,
    opts: &'a ReduceOptions,
    /// Rings known to separate a limb. A collapse does not change that, a cut may: each cut empties it.
    limbs: HashSet<[usize; 3]>,
    /// Which side of a trial cut each vertex was last found on.
    mark: Vec<u32>,
    marks: u32,
    loops: Loops,
}

impl<'a> Collapser<'a> {
    fn new(w: Work, q: Vec<Quadric>, diag: f64, opts: &'a ReduceOptions, loops: Loops) -> Self {
        let n = w.v.len();
        let grid = Grid::new(&w, diag);
        let mut c = Self { q, ver: vec![0; n], heap: BinaryHeap::new(), tickets: HashMap::new(), refused: vec![SmallVec::new(); n], grid, diag, opts, limbs: HashSet::new(), mark: vec![0; n], marks: 0, loops, w };
        c.push_all();
        c
    }

    fn push_all(&mut self) {
        for (a, b) in self.w.edges() {
            self.push_edge(a, b);
        }
    }

    fn target(&self, u: usize, v: usize) -> (Quadric, Option<Vec3>) {
        let mut q = self.q[u];
        q.add(&self.q[v]);
        let (pu, pv) = (self.w.v[u], self.w.v[v]);
        let mid = (pu + pv) * 0.5;
        let reach = (pu - pv).len();
        // Along a flat or straight part many points are equally good; stay near the edge.
        let best = q.best(mid).filter(|p| (*p - mid).len() <= reach * 1.5);
        (q, best)
    }

    /// Where the edge may collapse to: nowhere when that would break a loop.
    fn places(&self, u: usize, v: usize) -> (Quadric, SmallVec<[Vec3; 4]>) {
        let (q, best) = self.target(u, v);
        let (pu, pv) = (self.w.v[u], self.w.v[v]);
        let mid = (pu + pv) * 0.5;
        let at = match self.loops.slide(&self.w, u, v) {
            Slide::Free => [Some(pu), Some(pv), Some(mid), best].into_iter().flatten().collect(),
            Slide::To(p) => SmallVec::from_slice(&[p]),
            Slide::Within(n) => [Some(pu), Some(pv), Some(mid), best.map(|p| p - n * (p - mid).dot(n))].into_iter().flatten().collect(),
            Slide::Never => SmallVec::new(),
        };
        (q, at)
    }

    fn push_edge(&mut self, a: usize, b: usize) {
        let (u, v) = (a.min(b), a.max(b));
        let (q, at) = self.places(u, v);
        let (pu, pv) = (self.w.v[u], self.w.v[v]);
        let Some(mut cost) = at.iter().map(|&p| q.eval(p)).reduce(f64::min) else { return };
        cost += (pu - pv).len_sq() * self.diag * self.diag * 1e-12;
        let ticket = self.tickets.entry((u, v)).or_default();
        *ticket += 1;
        self.heap.push(Item { cost, u, v, ver: (self.ver[u], self.ver[v]), level: 0, ticket: *ticket });
    }

    /// Would moving `u` and `v` to `p` keep the neighbourhood sound?
    fn allowed(&mut self, u: usize, v: usize, p: Vec3, level: u8) -> bool {
        let old: Ring = self.w.vt[u].iter().chain(self.w.vt[v].iter().filter(|&&i| !self.w.t[i].contains(&u))).copied().collect();
        let mut new = Patch::new();
        for &i in &old {
            let t = self.w.t[i];
            if t.contains(&u) && t.contains(&v) {
                continue;
            }
            let a = self.w.pts(i);
            let b: [Vec3; 3] = std::array::from_fn(|k| if t[k] == u || t[k] == v { p } else { a[k] });
            if turned(a, b) {
                return false;
            }
            new.push((t.map(|x| if x == v { u } else { x }), b));
        }
        sound(&self.w, &mut self.grid, &old, &new, self.opts, self.diag, level)
    }

    fn collapse(&mut self, u: usize, v: usize, p: Vec3) {
        let qv = self.q[v];
        self.loops.merge(u, v);
        self.q[u].add(&qv);
        self.w.v[u] = p;
        for i in self.w.on_edge(u, v) {
            self.w.kill(i);
        }
        for i in std::mem::take(&mut self.w.vt[v]) {
            for s in &mut self.w.t[i] {
                if *s == v {
                    *s = u;
                }
            }
            self.w.vt[u].push(i);
        }
        self.ver[v] = u32::MAX;
        let around = self.w.vt[u].clone();
        for &i in &around {
            self.grid.insert(i, self.w.pts(i));
        }
        self.touch(&[u]);
    }

    /// Rescore the edges of changed vertices and retry refused edges around them.
    fn touch(&mut self, changed: &[usize]) {
        for &u in changed {
            self.ver[u] += 1;
        }
        for &u in changed {
            for x in self.w.ring(u) {
                self.push_edge(u, x);
                for y in std::mem::take(&mut self.refused[x]) {
                    if y != u && self.ver[y] != u32::MAX && !self.w.on_edge(x, y).is_empty() {
                        self.push_edge(x, y);
                    }
                }
            }
            self.refused[u].clear();
        }
    }

    /// Cut along the ring `u`, `v`, `x` and cap both sides. Kept when it closes a tunnel, or when the
    /// part it takes off is no larger than a crumb. A cut that would take off a limb is undone.
    fn cut_ring(&mut self, u: usize, v: usize, x: usize, rep: &mut ReduceReport) -> bool {
        let p = [u, v, x].map(|a| self.w.v[a]);
        let long = (p[0] - p[1]).len() + (p[1] - p[2]).len() + (p[2] - p[0]).len();
        if long >= self.opts.tunnel * self.diag {
            return false;
        }
        let ring = [u, v, x];
        if ring.iter().any(|&a| self.loops.at(a) > 0) {
            return false;
        }
        let mut key = ring;
        key.sort_unstable();
        if self.limbs.contains(&key) {
            return false;
        }
        let spoke = self.holds_body(ring);
        // Triangles on the left of the ring at each corner.
        let mut left: [Ring; 3] = Default::default();
        for k in 0..3 {
            let (a, to, from) = (ring[k], ring[(k + 1) % 3], ring[(k + 2) % 3]);
            let mut at = to;
            loop {
                let Some((i, next)) = self.w.left_of(a, at) else { return false };
                if left[k].contains(&i) {
                    return false;
                }
                left[k].push(i);
                if next == from {
                    break;
                }
                at = next;
            }
            if left[k].len() == self.w.vt[a].len() {
                return false;
            }
        }
        let base = self.w.v.len();
        for k in 0..3 {
            let a = ring[k];
            self.w.v.push(p[k]);
            self.w.vt.push(Ring::new());
            self.q[a] = self.q[a].scaled(0.5);
            self.q.push(self.q[a]);
            self.ver.push(0);
            self.refused.push(SmallVec::new());
            self.relabel(&left[k], a, base + k);
        }
        let caps = [self.w.push(ring, self.w.src[left[0][0]]), self.w.push([base + 2, base + 1, base], self.w.src[left[0][0]])];
        let side = self.smaller_side(u, base);
        let size = side.as_ref().map(|s| self.w.piece_size(s));
        let crumb = self.opts.crumb * self.diag;
        // Cut off a bump or close a tunnel, but never part a limb or a spoke.
        if size.map_or(spoke, |s| s >= crumb) {
            for i in caps {
                self.w.kill(i);
            }
            for k in 0..3 {
                self.relabel(&left[k], base + k, ring[k]);
                self.q[ring[k]] = self.q[ring[k]].scaled(2.0);
                self.ver[base + k] = u32::MAX;
            }
            // Much larger than a crumb, it will not shrink to one.
            if size.is_some_and(|s| s > crumb * 2.0) {
                self.limbs.insert(key);
            }
            return false;
        }
        match side {
            Some(side) => {
                rep.bumps_cut += 1;
                side.into_iter().for_each(|i| self.w.kill(i));
            }
            None => rep.tunnels_closed += 1,
        }
        self.limbs.clear();
        for i in caps {
            if self.w.live[i] {
                self.grid.insert(i, self.w.pts(i));
            }
        }
        self.touch(&[u, v, x, base, base + 1, base + 2]);
        true
    }

    /// The surface at the ring faces away from its middle: the ring goes round a spoke, a rung or a limb, and
    /// cutting there would part it. Round a tunnel the surface faces the middle.
    fn holds_body(&self, ring: [usize; 3]) -> bool {
        let p = ring.map(|a| self.w.v[a]);
        let mid = (p[0] + p[1] + p[2]) * (1.0 / 3.0);
        let side: f64 = (0..3)
            .map(|k| {
                let n = self.w.vt[ring[k]].iter().fold(Vec3::ZERO, |s, &i| s + tri_cross(self.w.pts(i)));
                n.normalized().dot((p[k] - mid).normalized())
            })
            .sum();
        side > 0.0
    }

    fn relabel(&mut self, tris: &[usize], from: usize, to: usize) {
        for &i in tris {
            self.w.vt[from].retain(|x| *x != i);
            self.w.vt[to].push(i);
            for s in &mut self.w.t[i] {
                if *s == from {
                    *s = to;
                }
            }
        }
    }

    /// The smaller of two parts when `a` and `b` are no longer connected. Both sides grow in turn, so
    /// the search ends after a few steps when either is small.
    fn smaller_side(&mut self, a: usize, b: usize) -> Option<Vec<usize>> {
        self.mark.resize(self.w.v.len(), 0);
        self.marks += 2;
        let mine = [self.marks, self.marks + 1];
        (self.mark[a], self.mark[b]) = (mine[0], mine[1]);
        let mut lists = [vec![a], vec![b]];
        let mut at = [0usize; 2];
        loop {
            for s in 0..2 {
                let Some(&x) = lists[s].get(at[s]) else {
                    let mut tris: Vec<usize> = lists[s].iter().flat_map(|&x| self.w.vt[x].iter().copied()).collect();
                    tris.sort_unstable();
                    tris.dedup();
                    return Some(tris);
                };
                at[s] += 1;
                for &i in &self.w.vt[x] {
                    for y in self.w.t[i] {
                        if self.mark[y] == mine[1 - s] {
                            return None;
                        }
                        if std::mem::replace(&mut self.mark[y], mine[s]) != mine[s] {
                            lists[s].push(y);
                        }
                    }
                }
            }
        }
    }

    fn run(&mut self, goal: usize, rep: &mut ReduceReport, watch: &mut Option<Watch>) {
        let mut next = self.w.count * 7 / 10;
        while self.w.count > goal {
            if self.w.count <= next {
                show(watch, "collapse", &self.w);
                next = self.w.count * 7 / 10;
                // The triangles have grown, and the old grid is full of places they have left.
                self.grid = Grid::new(&self.w, self.diag);
            }
            let Some(Item { cost, u, v, ver, level, ticket }) = self.heap.pop() else { break };
            if self.ver[u] != ver.0 || self.ver[v] != ver.1 || self.tickets.get(&(u, v)) != Some(&ticket) {
                continue;
            }
            match self.w.link(u, v) {
                Link::Ring(x) if self.cut_ring(u, v, x, rep) => continue,
                Link::Fine => {
                    let (q, places) = self.places(u, v);
                    let mut at: SmallVec<[(f64, Vec3); 4]> = places.into_iter().map(|p| (q.eval(p), p)).collect();
                    if at.is_empty() {
                        continue; // the loop has come down to its least sides since
                    }
                    at.sort_by(|a, b| a.0.total_cmp(&b.0));
                    // A fallback point must not cost far more than the score the edge was picked for.
                    let limit = at[0].0 * 2.0 + self.diag.powi(2) * 1e-12;
                    if let Some(&(_, p)) = at.iter().find(|&&(c, p)| (c <= limit || level > 0) && self.allowed(u, v, p, level)) {
                        self.collapse(u, v, p);
                        rep.guards_loosened = rep.guards_loosened.max(level);
                        rep.loosened += usize::from(level > 0);
                        continue;
                    }
                    // A fold or a sliver where nothing shows is better than a dent where it does: try again
                    // with looser guards, but only once everything much cheaper is done.
                    if level < 2 {
                        self.heap.push(Item { cost: cost * LOOSE, u, v, ver, level: level + 1, ticket });
                    }
                }
                _ => {}
            }
            for (a, b) in [(u, v), (v, u)] {
                if !self.refused[a].contains(&b) {
                    self.refused[a].push(b);
                }
            }
        }
    }
}

// ------------------------------------------------------------------ refine

/// The dense surface as seen by the refinement: a sample per vertex with its error planes.
struct Dense {
    p: Vec<Vec3>,
    n: Vec<Vec3>,
    /// Error planes of the sample, plus a light pull to the sample itself.
    q: Vec<Quadric>,
    /// The same per unit of area, for points that stand for a share of the cut's surface.
    unit: Vec<Quadric>,
    tree: Tree,
    /// Vertices of each triangle in `tree`.
    t: Vec<[usize; 3]>,
    tn: Vec<Vec3>,
    /// Side of the patch of cut surface that one check point stands for.
    step: f64,
}

impl Dense {
    fn new(w: &Work, q: &[Quadric], tree: Tree) -> Self {
        let t: Vec<[usize; 3]> = w.live_tris().map(|i| w.t[i]).collect();
        let mut area = vec![0.0; w.v.len()];
        let mut n = vec![Vec3::ZERO; w.v.len()];
        for i in w.live_tris() {
            let c = tri_cross(w.pts(i));
            for a in w.t[i] {
                area[a] += c.len() / 6.0;
                n[a] += c;
            }
        }
        // Normals averaged over the neighbours: the ripples of a voxel surface should not decide sides.
        let raw = n.clone();
        for (a, n) in n.iter_mut().enumerate() {
            for b in w.ring(a) {
                *n += raw[b];
            }
            *n = n.normalized();
        }
        let (mut full, mut unit) = (q.to_vec(), q.to_vec());
        for a in 0..q.len() {
            let pull = q[a].trace() * 0.02;
            let p = w.v[a];
            full[a].add(&Quadric { a: [pull, 0.0, 0.0, pull, 0.0, pull], b: p * -pull, c: pull * p.len_sq() });
            unit[a] = full[a].scaled(1.0 / area[a].max(f64::MIN_POSITIVE));
        }
        let total: f64 = area.iter().sum();
        let tn = t.iter().map(|t| (n[t[0]] + n[t[1]] + n[t[2]]).normalized()).collect();
        Self { p: w.v.clone(), n, q: full, unit, tree, step: (total / t.len().max(1) as f64).sqrt() * 3.0, t, tn }
    }
}

/// Second-order model of the error as one vertex moves by `d`: `d'Hd + 2g'd`.
#[derive(Clone, Copy, Default)]
struct Pull {
    h: [f64; 6],
    g: Vec3Z,
}

/// `Vec3` with a zero default.
#[derive(Clone, Copy)]
struct Vec3Z(Vec3);
impl Default for Vec3Z {
    fn default() -> Self {
        Self(Vec3::ZERO)
    }
}

impl Pull {
    fn add(&mut self, q: &Quadric, at: Vec3, share: f64, w: f64) {
        for k in 0..6 {
            self.h[k] += q.a[k] * share * share * w;
        }
        self.g.0 += (q.mul(at) + q.b) * (share * w);
    }
}

/// What a trial patch costs: total error, and for each sample its triangle (patch place, or `!i` for
/// an old triangle `i` around the patch) and error.
struct Trial {
    cost: f64,
    back: SmallVec<[f64; 16]>,
    home: Vec<(usize, f64)>,
}

/// A change worth trying: what it adds (collapse) or saves (split), the triangles it replaces, their
/// replacement, the samples they held, and the trial that measured it.
type Plan = (f64, Vec<usize>, Patch, Vec<usize>, Trial);

struct Refiner<'a> {
    w: Work,
    grid: Grid,
    dense: &'a Dense,
    diag: f64,
    opts: &'a ReduceOptions,
    /// Samples that lie nearest to each triangle.
    on: Vec<Vec<usize>>,
    err: Vec<f64>,
    /// Error of each cut triangle's own points against the dense surface.
    back: Vec<f64>,
    /// Cost of a slit per unit of length squared.
    slit: f64,
    /// Cost of a tilt per unit of area: this times the squared difference of the unit normals.
    tilt: f64,
    /// 1 when the triangles face outwards, -1 when the whole mesh is inside out.
    out: f64,
    loops: Loops,
}

impl<'a> Refiner<'a> {
    fn new(w: Work, dense: &'a Dense, diag: f64, opts: &'a ReduceOptions, loops: Loops) -> Self {
        let grid = Grid::new(&w, diag);
        let (slit, tilt, out) = ((opts.slit * diag).powi(2), (opts.tilt * diag).powi(2), facing(&w));
        let mut r = Self { w, grid, dense, diag, opts, on: Vec::new(), err: Vec::new(), back: Vec::new(), slit, tilt, out, loops };
        r.assign();
        r
    }

    /// Give every dense sample to its nearest cut triangle that faces the same way.
    fn assign(&mut self) {
        let live: Vec<usize> = self.w.live_tris().collect();
        let tree = Tree::new(live.iter().map(|&i| self.w.pts(i)).collect());
        let normal: Vec<Vec3> = live.iter().map(|&i| tri_cross(self.w.pts(i)).normalized()).collect();
        self.on = vec![Vec::new(); self.w.t.len()];
        self.err = vec![0.0; self.dense.p.len()];
        let all: Vec<usize> = (0..self.dense.p.len()).collect();
        let near = spread(&all, |&s| {
            let p = self.dense.p[s];
            tree.closest(p, |i| normal[i].dot(self.dense.n[s]) > 0.0).or_else(|| tree.closest(p, |_| true))
        });
        for (s, near) in near.into_iter().enumerate() {
            if let Some((_, i, b)) = near {
                let t = tree.tris[i];
                self.err[s] = self.dense.q[s].eval(t[0] * b[0] + t[1] * b[1] + t[2] * b[2]);
                self.on[live[i]].push(s);
            }
        }
        self.back = vec![0.0; self.w.t.len()];
        let back = spread(&live, |&i| self.back_error(self.w.t[i], self.w.pts(i), None));
        for (i, e) in live.into_iter().zip(back) {
            self.back[i] = e;
        }
    }

    fn total(&self) -> f64 {
        self.cost_of(&self.w.live_tris().collect::<Vec<_>>())
    }

    /// Error of points spread over a cut triangle, each against the dense surface nearest to it. This
    /// is what stops the cut from reaching past the dense mesh.
    fn back_error(&self, idx: [usize; 3], p: [Vec3; 3], mut pull: Option<(usize, &mut Pull)>) -> f64 {
        let c = tri_cross(p);
        let (n, area) = (c.normalized(), c.len() * 0.5);
        let k = ((area.sqrt() / self.dense.step).round() as usize).clamp(2, 6);
        let w = area / (k * k + 3) as f64;
        let mut sum = 0.0;
        let mut point = |b: [f64; 3]| {
            let x = p[0] * b[0] + p[1] * b[1] + p[2] * b[2];
            let hit = self.dense.tree.closest(x, |i| self.dense.tn[i].dot(n) > 0.0);
            let Some((_, i, d)) = hit else { return };
            let mut q = Quadric::default();
            for (a, share) in self.dense.t[i].iter().zip(d) {
                q.add(&self.dense.unit[*a].scaled(share));
            }
            // |n - dense n|^2, for unit normals
            sum += (q.eval(x) + self.tilt * 2.0 * (1.0 - self.dense.tn[i].dot(n))) * w;
            if let Some((u, pull)) = &mut pull {
                if let Some(e) = idx.iter().position(|a| a == u) {
                    pull.add(&q, x, b[e], w);
                }
            }
        };
        for c in [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]] {
            point(c);
        }
        let s = 1.0 / k as f64;
        for i in 0..k {
            for j in 0..k - i {
                let (a, b) = ((i as f64 + 1.0 / 3.0) * s, (j as f64 + 1.0 / 3.0) * s);
                point([a, b, 1.0 - a - b]);
                if i + j + 2 <= k {
                    let (a, b) = ((i as f64 + 2.0 / 3.0) * s, (j as f64 + 2.0 / 3.0) * s);
                    point([a, b, 1.0 - a - b]);
                }
            }
        }
        sum
    }

    fn around(&self, old: &[usize]) -> Vec<usize> {
        let mut r: Vec<usize> =
            old.iter().flat_map(|&i| self.w.t[i]).flat_map(|a| self.w.vt[a].iter().copied()).filter(|i| !old.contains(i)).collect();
        r.sort_unstable();
        r.dedup();
        r
    }

    fn samples(&self, old: &[usize]) -> Vec<usize> {
        old.iter().flat_map(|&i| self.on[i].iter().copied()).collect()
    }

    fn cost_of(&self, old: &[usize]) -> f64 {
        let slits = if self.slit > 0.0 {
            self.slits(old, &old.iter().map(|&i| (self.w.t[i], self.w.pts(i))).collect())
        } else {
            0.0
        };
        slits + old.iter().map(|&i| self.back[i] + self.on[i].iter().map(|&s| self.err[s]).sum::<f64>()).sum::<f64>()
    }

    /// Cost of the slits on the edges of `new`, which stands in for the triangles `old`. A slit is an
    /// edge where the surface folds inwards past a right angle; it costs its length squared, times how
    /// far past.
    fn slits(&self, old: &[usize], new: &Patch) -> f64 {
        if self.slit <= 0.0 {
            return 0.0;
        }
        let normals: SmallVec<[Vec3; 16]> = new.iter().map(|(_, p)| tri_cross(*p).normalized()).collect();
        let mut sum = 0.0;
        for (k, (t, p)) in new.iter().enumerate() {
            for e in 0..3 {
                let (a, b) = (t[e], t[(e + 1) % 3]);
                // The triangle across the edge: its normal and its far corner.
                let mut other = None;
                for (j, (t2, p2)) in new.iter().enumerate() {
                    if j != k {
                        if let Some(c) = (0..3).find(|&c| t2[(c + 1) % 3] == b && t2[(c + 2) % 3] == a) {
                            // Seen from both sides; count it once.
                            other = (j > k).then_some((normals[j], p2[c]));
                            break;
                        }
                    }
                }
                let inside = new.iter().enumerate().any(|(j, (t2, _))| j != k && t2.contains(&a) && t2.contains(&b));
                if !inside && a < self.w.v.len() && b < self.w.v.len() {
                    if let Some(i) = self.w.on_edge(a, b).into_iter().find(|i| !old.contains(i)) {
                        let c = self.w.t[i].iter().position(|x| *x != a && *x != b).unwrap_or(0);
                        other = Some((tri_cross(self.w.pts(i)).normalized(), self.w.pts(i)[c]));
                    }
                }
                let Some((n, c)) = other else { continue };
                let turn = normals[k].dot(n);
                if turn < 0.0 && normals[k].dot(c - p[e]) * self.out > 0.0 {
                    let past = turn.max(-1.0).acos() / std::f64::consts::FRAC_PI_2 - 1.0;
                    sum += (p[(e + 1) % 3] - p[e]).len_sq() * past;
                }
            }
        }
        sum * self.slit
    }

    fn try_patch(&self, old: &[usize], new: &Patch, around: &[usize], samples: &[usize], mut pull: Option<(usize, &mut Pull)>) -> Trial {
        let mut back = SmallVec::new();
        for (t, p) in new {
            back.push(self.back_error(*t, *p, pull.as_mut().map(|(u, h)| (*u, &mut **h))));
        }
        let all: Vec<(usize, [usize; 3], [Vec3; 3], Vec3)> = new
            .iter()
            .enumerate()
            .map(|(k, (t, p))| (k, *t, *p))
            .chain(around.iter().map(|&i| (!i, self.w.t[i], self.w.pts(i))))
            .map(|(k, t, p)| (k, t, p, tri_cross(p).normalized()))
            .collect();
        let mut home = Vec::with_capacity(samples.len());
        let mut cost: f64 = back.iter().sum::<f64>() + self.slits(old, new);
        for &s in samples {
            let (p, n) = (self.dense.p[s], self.dense.n[s]);
            let mut best = (f64::MAX, 0, [0.0; 3]);
            for pass in 0..2 {
                for (k, (_, _, t, tn)) in all.iter().enumerate() {
                    if pass == 0 && tn.dot(n) <= 0.0 {
                        continue;
                    }
                    if let Some((d, b)) = closest_barycentric_on_tri(p, t) {
                        if d < best.0 {
                            best = (d, k, b);
                        }
                    }
                }
                if best.0 < f64::MAX {
                    break;
                }
            }
            let (_, k, b) = best;
            let (id, t, v, _) = all[k];
            let x = v[0] * b[0] + v[1] * b[1] + v[2] * b[2];
            let e = self.dense.q[s].eval(x);
            cost += e;
            home.push((id, e));
            if let Some((u, pull)) = &mut pull {
                if let Some(c) = t.iter().position(|a| a == u) {
                    pull.add(&self.dense.q[s], x, b[c], 1.0);
                }
            }
        }
        Trial { cost, back, home }
    }

    /// Move vertex `u` of the patch to where the error is least, in a few steps; with `plane`, square to that only.
    #[allow(clippy::too_many_arguments)]
    fn settle(&self, old: &[usize], new: &mut Patch, u: usize, around: &[usize], samples: &[usize], steps: usize, plane: Option<Vec3>) -> Trial {
        let within = |d: Vec3| plane.map_or(d, |n| d - n * d.dot(n));
        let place = |new: &Patch, p: Vec3| -> Patch {
            new.iter().map(|(t, v)| (*t, std::array::from_fn(|k| if t[k] == u { p } else { v[k] }))).collect()
        };
        let mut pull = Pull::default();
        let mut best = self.try_patch(old, new, around, samples, Some((u, &mut pull)));
        for _ in 0..steps {
            let Some(at) = new.iter().find_map(|(t, v)| t.iter().position(|&a| a == u).map(|k| v[k])) else { break };
            let l = (pull.h[0] + pull.h[3] + pull.h[5]) * 1e-3;
            let h = [pull.h[0] + l, pull.h[1], pull.h[2], pull.h[3] + l, pull.h[4], pull.h[5] + l];
            let Some(d) = solve3(h, pull.g.0 * -1.0).map(within) else { break };
            let reach = new.iter().flat_map(|(_, v)| v.iter().map(|x| (*x - at).len())).fold(0.0, f64::max);
            let d = if d.len() > reach * 0.5 { d * (reach * 0.5 / d.len()) } else { d };
            let mut next = None;
            for f in [1.0, 0.4] {
                let trial = place(new, at + d * f);
                if trial.iter().zip(new.iter()).any(|(a, b)| turned(b.1, a.1)) {
                    continue;
                }
                let mut h = Pull::default();
                let t = self.try_patch(old, &trial, around, samples, Some((u, &mut h)));
                if t.cost < best.cost * (1.0 - 1e-4) {
                    next = Some((trial, t, h));
                    break;
                }
            }
            let Some((p, t, h)) = next else { break };
            (*new, best, pull) = (p, t, h);
        }
        // The steps above follow the surface error only. Where a slit remains, also try to lift its
        // floor towards the middle of the rim.
        if self.slits(old, new) > 0.0 {
            let at = new.iter().find_map(|(t, v)| t.iter().position(|&a| a == u).map(|k| v[k]));
            let (mut rim, mut n) = (Vec3::ZERO, 0.0);
            for (t, v) in new.iter() {
                for k in 0..3 {
                    if t[k] != u {
                        rim += v[k];
                        n += 1.0;
                    }
                }
            }
            if let (Some(at), true) = (at, n > 0.0) {
                for f in [1.0, 0.6, 0.3] {
                    let trial = place(new, at + within(rim * (1.0 / n) - at) * f);
                    if trial.iter().zip(new.iter()).any(|(a, b)| turned(b.1, a.1)) {
                        continue;
                    }
                    let t = self.try_patch(old, &trial, around, samples, None);
                    if t.cost < best.cost * (1.0 - 1e-4) {
                        (*new, best) = (trial, t);
                        break;
                    }
                }
            }
        }
        best
    }

    /// Swap the old triangles for the patch, and hand over the samples.
    fn commit(&mut self, old: &[usize], new: &Patch, samples: &[usize], trial: &Trial) {
        let src: SmallVec<[(usize, Vec3); 16]> =
            old.iter().map(|&i| (self.w.src[i], self.w.pts(i).iter().fold(Vec3::ZERO, |s, p| s + *p))).collect();
        for &i in old {
            self.w.kill(i);
            self.on[i].clear();
        }
        let mut ids: SmallVec<[usize; 16]> = SmallVec::new();
        for ((t, p), &back) in new.iter().zip(&trial.back) {
            let mid = p[0] + p[1] + p[2];
            let from = src.iter().min_by(|a, b| (a.1 - mid).len_sq().total_cmp(&(b.1 - mid).len_sq())).map_or(0, |s| s.0);
            for k in 0..3 {
                if t[k] == self.w.v.len() {
                    self.w.v.push(p[k]);
                    self.w.vt.push(Ring::new());
                }
                self.w.v[t[k]] = p[k];
            }
            let i = self.w.push(*t, from);
            self.grid.insert(i, *p);
            self.on.push(Vec::new());
            self.back.push(back);
            ids.push(i);
        }
        for (&s, &(k, e)) in samples.iter().zip(&trial.home) {
            self.err[s] = e;
            self.on[if k < ids.len() { ids[k] } else { !k }].push(s);
        }
    }

    fn fits(&mut self, old: &[usize], new: &Patch) -> bool {
        sound(&self.w, &mut self.grid, old, new, self.opts, self.diag, 0)
    }

    fn move_vertices(&mut self) -> usize {
        let mut moved = 0;
        for u in 0..self.w.v.len() {
            let old = self.w.vt[u].clone();
            if old.is_empty() {
                continue;
            }
            let (around, samples) = (self.around(&old), self.samples(&old));
            let mut new: Patch = old.iter().map(|&i| (self.w.t[i], self.w.pts(i))).collect();
            let trial = self.settle(&old, &mut new, u, &around, &samples, 3, self.loops.plane(u));
            if trial.cost < self.cost_of(&old) * (1.0 - 1e-3) && self.fits(&old, &new) {
                self.commit(&old, &new, &samples, &trial);
                moved += 1;
            }
        }
        moved
    }

    fn flip_edges(&mut self) -> usize {
        let mut flips = 0;
        for (a, b) in self.w.edges() {
            let (Some((i, c)), Some((j, d))) = (self.w.left_of(a, b), self.w.left_of(b, a)) else { continue };
            if c == d || !self.w.on_edge(c, d).is_empty() || self.loops.side(a, b) {
                continue;
            }
            let old = [i, j];
            let v = |t: [usize; 3]| (t, t.map(|x| self.w.v[x]));
            let new: Patch = [v([a, d, c]), v([d, b, c])].into_iter().collect();
            let (around, samples) = (self.around(&old), self.samples(&old));
            let trial = self.try_patch(&old, &new, &around, &samples, None);
            if trial.cost < self.cost_of(&old) * 0.99 && self.fits(&old, &new) {
                self.commit(&old, &new, &samples, &trial);
                flips += 1;
            }
        }
        flips
    }

    fn plan_collapse(&self, u: usize, v: usize) -> Option<Plan> {
        if !matches!(self.w.link(u, v), Link::Fine) {
            return None;
        }
        let mut old: Vec<usize> = self.w.vt[u].iter().chain(&self.w.vt[v]).copied().collect();
        old.sort_unstable();
        old.dedup();
        let (pu, pv) = (self.w.v[u], self.w.v[v]);
        let (around, samples) = (self.around(&old), self.samples(&old));
        let mut best: Option<(Patch, Trial)> = None;
        let (at, plane): (SmallVec<[Vec3; 3]>, _) = match self.loops.slide(&self.w, u, v) {
            Slide::Free => (SmallVec::from([pu, pv, (pu + pv) * 0.5]), None),
            Slide::To(p) => (SmallVec::from_slice(&[p]), self.loops.plane(u).or(self.loops.plane(v))),
            Slide::Within(n) => (SmallVec::from([pu, pv, (pu + pv) * 0.5]), Some(n)),
            Slide::Never => return None,
        };
        for p in at {
            let new: Patch = old
                .iter()
                .filter(|&&i| !(self.w.t[i].contains(&u) && self.w.t[i].contains(&v)))
                .map(|&i| {
                    let t = self.w.t[i];
                    (t.map(|x| if x == v { u } else { x }), t.map(|x| if x == u || x == v { p } else { self.w.v[x] }))
                })
                .collect();
            let trial = self.try_patch(&old, &new, &around, &samples, None);
            if best.as_ref().is_none_or(|(_, b)| trial.cost < b.cost) {
                best = Some((new, trial));
            }
        }
        let (mut new, _) = best?;
        let trial = self.settle(&old, &mut new, u, &around, &samples, 2, plane);
        let bad = old.iter().filter(|&&i| !(self.w.t[i].contains(&u) && self.w.t[i].contains(&v)));
        if bad.zip(&new).any(|(&i, n)| turned(self.w.pts(i), n.1)) {
            return None;
        }
        Some((trial.cost - self.cost_of(&old), old, new, samples, trial))
    }

    fn plan_split(&self, a: usize, b: usize) -> Option<Plan> {
        let (Some((i, c)), Some((j, d))) = (self.w.left_of(a, b), self.w.left_of(b, a)) else { return None };
        let old = vec![i, j];
        let m = self.w.v.len();
        let mid = (self.w.v[a] + self.w.v[b]) * 0.5;
        let v = |t: [usize; 3]| (t, t.map(|x| if x == m { mid } else { self.w.v[x] }));
        let mut new: Patch = [v([a, m, c]), v([m, b, c]), v([b, m, d]), v([m, a, d])].into_iter().collect();
        let (around, samples) = (self.around(&old), self.samples(&old));
        let plane = if self.loops.side(a, b) { self.loops.plane(a) } else { None };
        let trial = self.settle(&old, &mut new, m, &around, &samples, 3, plane);
        Some((self.cost_of(&old) - trial.cost, old, new, samples, trial))
    }

    /// Take triangles out where they buy least and put them in where they buy most. Both plans are
    /// made on the mesh as it stands, so each change claims its neighbourhood for the round.
    fn swap_triangles(&mut self) -> usize {
        let edges = self.w.edges();
        let this = &*self;
        let plans = spread(&edges, |&(a, b)| {
            (this.plan_collapse(a, b).map(|p| (p.0, a, b)), this.plan_split(a, b).map(|p| (p.0, a, b)))
        });
        let mut take: Vec<(f64, usize, usize)> = plans.iter().filter_map(|p| p.0).collect();
        let mut give: Vec<(f64, usize, usize)> = plans.iter().filter_map(|p| p.1).collect();
        take.sort_by(|a, b| a.0.total_cmp(&b.0).then((a.1, a.2).cmp(&(b.1, b.2))));
        give.sort_by(|a, b| b.0.total_cmp(&a.0).then((a.1, a.2).cmp(&(b.1, b.2))));
        let mut busy = vec![false; self.w.v.len()];
        let (mut at, mut swaps) = (0, 0);
        for &(gain, a, b) in &give {
            if gain <= 0.0 {
                break;
            }
            let hood = |w: &Work, x: usize, y: usize| -> Vec<usize> { w.ring(x).iter().chain(&w.ring(y)).copied().collect() };
            if busy[a] || busy[b] {
                continue;
            }
            // A split needs room for two triangles, which cheaper collapses give back: one collapse
            // frees two, or one on an open rim.
            let mut freed = self.w.count + 2 <= self.opts.faces;
            let mut spent = 0.0;
            let mut stop = false;
            let near = hood(&self.w, a, b);
            let mut k = at;
            while !freed {
                let Some(&(cost, u, v)) = take.get(k) else {
                    stop = true;
                    break;
                };
                if (spent + cost) * 1.1 >= gain {
                    stop = true;
                    break;
                }
                k += 1;
                let mine = hood(&self.w, u, v);
                if mine.iter().any(|&x| busy[x]) || near.contains(&u) || near.contains(&v) {
                    continue;
                }
                let Some((c, old, new, samples, trial)) = self.plan_collapse(u, v) else { continue };
                if (spent + c) * 1.1 >= gain || !self.fits(&old, &new) {
                    continue;
                }
                self.commit(&old, &new, &samples, &trial);
                self.loops.merge(u, v);
                for x in mine {
                    busy[x] = true;
                }
                at = k;
                spent += c.max(0.0);
                freed = self.w.count + 2 <= self.opts.faces;
            }
            if stop {
                break;
            }
            let Some((g, old, new, samples, trial)) = self.plan_split(a, b) else { continue };
            if g > 0.0 && self.fits(&old, &new) {
                let m = self.w.v.len();
                self.commit(&old, &new, &samples, &trial);
                self.loops.split(a, b, m);
                busy.resize(self.w.v.len(), true);
                for x in near {
                    busy[x] = true;
                }
                swaps += 1;
            }
        }
        swaps
    }

    fn run(&mut self, rep: &mut ReduceReport) {
        rep.error_before_refine = self.total();
        for _ in 0..self.opts.refine {
            let swaps = self.swap_triangles();
            let flips = self.flip_edges();
            let moves = self.move_vertices();
            rep.refine_swaps += swaps;
            rep.refine_flips += flips;
            rep.refine_moves += moves;
            self.assign();
            if swaps + flips + moves == 0 {
                break;
            }
        }
        rep.error_after_refine = self.total();
    }
}

/// Separate vertices can end up in one place, such as the two sides of a closed tunnel. A reader that
/// joins equal positions would fuse them, so move such vertices slightly into the body.
fn part_touching(w: &mut Work, diag: f64) {
    let cell = diag * 2e-5;
    for _ in 0..4 {
        let mut at: HashMap<[i64; 3], usize> = HashMap::new();
        let mut again = false;
        for a in 0..w.v.len() {
            if w.vt[a].is_empty() {
                continue;
            }
            let p = w.v[a];
            let key = [p.x, p.y, p.z].map(|x| (x / cell).round() as i64);
            if at.insert(key, a).is_some() {
                let n = w.vt[a].iter().fold(Vec3::ZERO, |s, &i| s + tri_cross(w.pts(i)).normalized()).normalized();
                w.v[a] = p - n * (cell * 4.0);
                again = true;
            }
        }
        if !again {
            break;
        }
    }
}

// ------------------------------------------------------------------ entry point

/// Reduce `mesh` to at most `opts.faces` triangles while keeping its outline and thin parts. See the
/// module notes for the method. Corner colours and UVs are not carried over; materials and tags are.
pub fn reduce_mesh(mesh: &PolyMesh, opts: &ReduceOptions, op_id: u32) -> Result<(PolyMesh, ReduceReport), String> {
    reduce_mesh_watched(mesh, opts, op_id, None)
}

/// Told after each pass: its name and the mesh as it stands then.
pub type Watch<'a> = &'a mut dyn FnMut(&str, &PolyMesh);

fn show(watch: &mut Option<Watch>, name: &str, w: &Work) {
    if let Some(f) = watch {
        let mut m = PolyMesh::new();
        let mut map: HashMap<usize, usize> = HashMap::new();
        for i in w.live_tris() {
            let t = w.t[i].map(|a| *map.entry(a).or_insert_with(|| m.add_vert(w.v[a])));
            m.add_face(SmallVec::from_slice(&t), 0, None);
        }
        f(name, &m);
    }
}

/// [`reduce_mesh`], showing the mesh after each pass to `watch`.
pub fn reduce_mesh_watched(mesh: &PolyMesh, opts: &ReduceOptions, op_id: u32, mut watch: Option<Watch>) -> Result<(PolyMesh, ReduceReport), String> {
    opts.check()?;
    let mut rep = ReduceReport::default();
    let w = gather(mesh);
    if w.count == 0 {
        return Err("reduce: the mesh has no triangles".into());
    }
    rep.input_triangles = w.count;
    let diag = mesh.aabb().size().len();
    if !diag.is_finite() || diag <= 0.0 {
        return Err("reduce: the mesh has no size".into());
    }
    show(&mut watch, "input", &w);
    let mut w = clean_up(w, diag, opts, &mut rep);
    show(&mut watch, "clean", &w);

    let area: f64 = w.live_tris().map(|i| w.area(i)).sum();
    let mut pieces = w.pieces();
    rep.floor = pieces.iter().map(|p| w.piece_floor(p)).sum();
    if opts.drop_pieces && rep.floor > opts.faces {
        // What a missing piece leaves out of the picture grows with its area and its size.
        let mut rank: Vec<(f64, usize, usize, f64)> = pieces
            .iter()
            .enumerate()
            .map(|(k, p)| {
                let a: f64 = p.iter().map(|&i| w.area(i)).sum();
                (a * w.piece_size(p).powi(2), k, w.piece_floor(p), a)
            })
            .collect();
        rank.sort_by(|a, b| a.0.total_cmp(&b.0).then(a.1.cmp(&b.1)));
        for &(_, k, floor, a) in &rank[..rank.len() - 1] {
            if rep.floor * 2 <= opts.faces {
                break;
            }
            rep.floor -= floor;
            rep.pieces_dropped += 1;
            rep.dropped_area_share += a / area.max(f64::MIN_POSITIVE);
            for &i in &pieces[k] {
                w.kill(i);
            }
        }
    }

    rep.dent_vertices = fill_dents(&mut w, diag, opts);
    if rep.dent_vertices > 0 {
        // A closed dent can leave its floor loose behind the new skin.
        rep.hidden_triangles += drop_hidden(&mut w, diag, opts);
        split_fans(&mut w);
    }
    show(&mut watch, "dents", &w);
    let (round, hold) = round_parts(&mut w, diag, opts);
    rep.round_parts = round;
    if !rep.round_parts.is_empty() {
        show(&mut watch, "round", &w);
    }
    let mut loops = Loops::default();
    let made: Vec<Result<usize, &str>> = opts.rings.iter().map(|r| loops.cut(&mut w, r)).collect();
    if !loops.kept.is_empty() {
        show(&mut watch, "loops", &w);
    }
    let hold: Vec<f64> = if hold.len() < w.v.len() { hold.into_iter().chain(std::iter::repeat(0.0)).take(w.v.len()).collect() } else { hold };
    let tree = Tree::new(w.live_tris().map(|i| w.pts(i)).collect());
    let thick = if opts.thin > 0.0 { thickness(&w, &tree, diag) } else { Vec::new() };
    let boost = |a: usize| match thick.get(a) {
        Some(&t) => (opts.thin_size * diag / t.max(diag * 1e-9)).max(1.0).powf(opts.thin).min(opts.thin_cap),
        None => 1.0,
    };
    let mut q = vec![Quadric::default(); w.v.len()];
    for i in w.live_tris() {
        let (p, t) = (w.pts(i), w.t[i]);
        let c = tri_cross(p);
        let n = c.normalized();
        for a in t {
            q[a].add(&Quadric::plane(n, p[0], c.len() / 6.0 * boost(a) * (1.0 + (ROUND_HOLD - 1.0) * hold[a])));
        }
        for k in 0..3 {
            let (a, b) = (t[k], t[(k + 1) % 3]);
            if w.on_edge(a, b).len() == 1 {
                // An open rim: hold it with a plane at right angles to the surface.
                let e = w.v[b] - w.v[a];
                let rim = Quadric::plane(e.cross(n).normalized(), w.v[a], e.len_sq());
                q[a].add(&rim);
                q[b].add(&rim);
            }
        }
    }
    if opts.silhouette > 0.0 && opts.views > 0 {
        let (o, long) = outline_planes(&w, &tree, diag, opts.views);
        if long > 0.0 {
            for (q, o) in q.iter_mut().zip(&o) {
                q.add(&o.scaled(opts.silhouette * area / long));
            }
        }
    }

    if !opts.holds.is_empty() {
        for (a, q) in q.iter_mut().enumerate() {
            *q = q.scaled(held(&opts.holds, w.v[a]));
        }
    }

    let dense = (opts.refine > 0).then(|| Dense::new(&w, &q, tree));
    let mut c = Collapser::new(w, q, diag, opts, loops);
    show(&mut watch, "weights", &c.w);
    c.run(opts.faces, &mut rep, &mut watch);
    let (mut w, mut loops) = (c.w, c.loops);
    show(&mut watch, "collapsed", &w);
    if let Some(dense) = &dense {
        // Cutting bumps, closing tunnels and parting sheets can leave bits of their own. The refinement
        // can spend their triangles better.
        drop_crumbs(&mut w, diag, opts, &mut rep);
        let mut r = Refiner::new(w, dense, diag, opts, loops);
        r.run(&mut rep);
        (w, loops) = (r.w, r.loops);
        show(&mut watch, "refined", &w);
    }

    part_touching(&mut w, diag);
    // Cutting bumps, closing tunnels and parting sheets can leave bits of their own: the first four-view hen came out
    // with four pieces of two triangles and no area.
    drop_crumbs(&mut w, diag, opts, &mut rep);
    pieces = w.pieces();
    rep.pieces = pieces.len();
    rep.floor = pieces.iter().map(|p| w.piece_floor(p)).sum();
    rep.triangles = w.count;
    rep.reached = w.count <= opts.faces;
    rep.rings = made
        .into_iter()
        .map(|m| match m {
            Ok(k) => RingMade { sides: loops.sides(&w, k), why: None },
            Err(why) => RingMade { sides: 0, why: Some(why.into()) },
        })
        .collect();
    let mut grid = Grid::new(&w, diag);
    let tris: Vec<usize> = w.live_tris().collect();
    rep.crossing_triangles = tris.iter().filter(|&&i| grid.crossings(&w, w.t[i], w.pts(i), &[i]) > 0).count();
    rep.slivers = tris.iter().filter(|&&i| tri_shape(w.pts(i)) < opts.min_shape).count();
    let fold = opts.max_fold.to_radians().cos();
    for (a, b) in w.edges() {
        match w.on_edge(a, b)[..] {
            [_] => rep.open_edges += 1,
            [i, j] if tri_cross(w.pts(i)).normalized().dot(tri_cross(w.pts(j)).normalized()) < fold => rep.folded_edges += 1,
            [_, _] => {}
            _ => rep.crowded_edges += 1,
        }
    }

    let mut out = PolyMesh::new();
    out.materials = mesh.materials.clone();
    out.smooth_angle_deg = mesh.smooth_angle_deg;
    out.weighted_normals = mesh.weighted_normals;
    out.pivot = mesh.pivot;
    let mut map: HashMap<usize, usize> = HashMap::new();
    for i in tris {
        let t = w.t[i].map(|a| *map.entry(a).or_insert_with(|| out.add_vert(w.v[a])));
        let f = out.add_face(SmallVec::from_slice(&t), op_id, None);
        let from = &mesh.faces[w.src[i]];
        out.faces[f].mat_id = from.mat_id;
        out.faces[f].tags = from.tags.clone();
    }
    rep.vertices = out.verts.len();
    if rep.open_edges == 0 {
        out.ensure_outward_winding();
    }
    Ok((out, rep))
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A box and a two-triangle pillow with no area (two triangles back to back), as cutting bumps can leave one.
    #[test]
    fn a_pillow_left_by_the_collapse_is_a_crumb() {
        let mut v: Vec<Vec3> = (0..8).map(|i| Vec3::new((i & 1) as f64, (i >> 1 & 1) as f64, (i >> 2) as f64)).collect();
        let mut t = vec![
            [0, 2, 1], [1, 2, 3], [4, 5, 6], [5, 7, 6], [0, 1, 4], [1, 5, 4], [2, 6, 3], [3, 6, 7], [0, 4, 2], [2, 4, 6], [1, 3, 5], [3, 7, 5],
        ];
        v.extend([Vec3::new(0.5, 0.5, 0.5), Vec3::new(0.502, 0.5, 0.5), Vec3::new(0.5, 0.502, 0.5)]);
        t.extend([[8, 9, 10], [8, 10, 9]]);
        let src = vec![0; t.len()];
        let mut w = Work::new(v, t, src);
        assert_eq!(w.pieces().len(), 2);
        let mut rep = ReduceReport::default();
        drop_crumbs(&mut w, 3f64.sqrt(), &ReduceOptions::default(), &mut rep);
        assert_eq!((w.pieces().len(), w.count), (1, 12));
        assert_eq!((rep.crumbs_dropped, rep.crumb_triangles), (1, 2));
    }

    /// Over flat ground a triangle that leans costs its area times the tilt cost; one that lies flat costs nothing,
    /// and neither does anything with the cost turned off.
    #[test]
    fn a_leaning_triangle_over_flat_ground_costs_its_tilt() {
        let n = 20;
        let v: Vec<Vec3> = (0..=n).flat_map(|i| (0..=n).map(move |j| Vec3::new(i as f64, j as f64, 0.0) / n as f64)).collect();
        let id = |i: usize, j: usize| i * (n + 1) + j;
        let t: Vec<[usize; 3]> = (0..n)
            .flat_map(|i| (0..n).flat_map(move |j| [[id(i, j), id(i + 1, j), id(i + 1, j + 1)], [id(i, j), id(i + 1, j + 1), id(i, j + 1)]]))
            .collect();
        let src = vec![0; t.len()];
        let ground = Work::new(v, t, src);
        let tree = Tree::new(ground.live_tris().map(|i| ground.pts(i)).collect());
        // No error planes: what is left is the tilt alone.
        let dense = Dense::new(&ground, &vec![Quadric::default(); ground.v.len()], tree);
        let cost = |lift: f64, tilt: f64| {
            let p = [Vec3::new(0.2, 0.2, 0.0), Vec3::new(0.8, 0.2, 0.0), Vec3::new(0.2, 0.4, lift)];
            let opts = ReduceOptions { tilt, ..Default::default() };
            let r = Refiner::new(Work::new(p.to_vec(), vec![[0, 1, 2]], vec![0]), &dense, 1.0, &opts);
            (r.back_error([0, 1, 2], p, None), tri_cross(p))
        };
        assert_eq!(cost(0.0, 0.01).0, 0.0);
        assert_eq!(cost(0.1, 0.0).0, 0.0);
        let (leaning, c) = cost(0.1, 0.01);
        let want = 0.01f64.powi(2) * (c.normalized() - Vec3::new(0.0, 0.0, 1.0)).len_sq() * c.len() * 0.5;
        assert!((leaning - want).abs() < want * 1e-9, "{leaning} {want}");
    }
}
