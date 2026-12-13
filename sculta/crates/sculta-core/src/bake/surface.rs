//! Ray and nearest-point queries on the dense mesh, over Sculta's own [`Bvh4`].
//!
//! The ray-triangle test, the closest-point test and the area-weighted vertex normals follow Hullyeah's
//! `bvh.rs` (<https://github.com/wrong-nebula/hullyeah>, commit `da43dee`, MIT; see `NOTICE`).

use super::glb::Dense;
use crate::bvh4::Bvh4;
use crate::math::{Aabb, Vec3};

/// A point on the dense mesh: triangle number and barycentric weights.
#[derive(Clone, Copy, Debug)]
pub(super) struct Spot {
    pub tri: usize,
    pub bary: [f64; 3],
}

pub(super) struct Surface {
    corners: Vec<[Vec3; 3]>,
    normals: Vec<Vec3>,
    tris: Vec<[u32; 3]>,
    bvh: Bvh4,
    pad: f64,
}

impl Surface {
    pub fn build(dense: &Dense) -> Self {
        let p: Vec<Vec3> = dense.positions.iter().map(|&q| Vec3::from_array(q)).collect();
        let corners: Vec<[Vec3; 3]> = dense.tris.iter().map(|t| t.map(|i| p[i as usize])).collect();
        let mut normals = vec![Vec3::ZERO; p.len()];
        for (t, c) in dense.tris.iter().zip(&corners) {
            let n = (c[1] - c[0]).cross(c[2] - c[0]);
            for &i in t {
                normals[i as usize] += n;
            }
        }
        let bvh = Bvh4::build(
            corners.len(),
            |i| {
                let mut b = Aabb::empty();
                corners[i].iter().for_each(|&v| b.include(v));
                b
            },
            |i| corners[i][0] + corners[i][1] + corners[i][2],
        );
        let pad = bvh.root_aabb.size().len() * 1e-9;
        for n in &mut normals {
            *n = unit(*n).unwrap_or(Vec3::ZERO);
        }
        Self { corners, normals, tris: dense.tris.clone(), bvh, pad }
    }

    /// Smooth normal at a spot; `None` where the vertex normals cancel out.
    pub fn normal(&self, s: Spot) -> Option<Vec3> {
        let t = self.tris[s.tri].map(|i| self.normals[i as usize]);
        unit(t[0] * s.bary[0] + t[1] * s.bary[1] + t[2] * s.bary[2])
    }

    /// First hit along `dir` (unit length) with `0 <= t <= t_max`.
    pub fn first_hit(&self, origin: Vec3, dir: Vec3, t_max: f64) -> Option<(f64, Spot)> {
        let (mut best, mut found) = (t_max, None);
        self.bvh.traverse_ray_ordered(origin, dir, self.pad, &mut best, |leaf, best| {
            for &i in leaf {
                if let Some((t, bary)) = ray_triangle(origin, dir, &self.corners[i as usize]) {
                    if t >= 0.0 && t <= *best {
                        *best = t;
                        found = Some((t, Spot { tri: i as usize, bary }));
                    }
                }
            }
        });
        found
    }

    /// Of all hits with `0 <= t <= t_max` whose smooth normal `fits`, the one whose `t` is nearest to `goal`.
    pub fn hit_nearest_to(&self, origin: Vec3, dir: Vec3, t_max: f64, goal: f64, fits: impl Fn(Vec3) -> bool) -> Option<(f64, Spot)> {
        // Hits past the goal can be cut off as better ones turn up. Those before it are few.
        let (mut best, mut found, mut gap) = (t_max, None, f64::INFINITY);
        self.bvh.traverse_ray_ordered(origin, dir, self.pad, &mut best, |leaf, best| {
            for &i in leaf {
                let Some((t, bary)) = ray_triangle(origin, dir, &self.corners[i as usize]) else { continue };
                let spot = Spot { tri: i as usize, bary };
                if t >= 0.0 && t <= t_max && (t - goal).abs() < gap && self.normal(spot).is_some_and(&fits) {
                    gap = (t - goal).abs();
                    found = Some((t, spot));
                    *best = best.min(goal + gap);
                }
            }
        });
        found
    }

    /// Whether anything lies between `t_min` and `t_max` along `dir`.
    pub fn blocked(&self, origin: Vec3, dir: Vec3, t_min: f64, t_max: f64) -> bool {
        let (mut best, mut hit) = (t_max, false);
        self.bvh.traverse_ray_ordered(origin, dir, self.pad, &mut best, |leaf, best| {
            if !hit && leaf.iter().any(|&i| {
                ray_triangle(origin, dir, &self.corners[i as usize]).is_some_and(|(t, _)| (t_min..=t_max).contains(&t))
            }) {
                hit = true;
                // Nothing is nearer than this, so the walk stops.
                *best = -1.0;
            }
        });
        hit
    }

    /// Nearest point of the surface and its distance.
    pub fn nearest(&self, p: Vec3) -> Option<(Vec3, f64, Spot)> {
        let (mut best, mut found) = (f64::INFINITY, None);
        self.bvh.traverse_closest(&Aabb { min: p, max: p }, &mut best, false, |leaf, best| {
            for &i in leaf {
                let (q, bary) = closest_on_triangle(p, &self.corners[i as usize]);
                let d2 = (q - p).len_sq();
                if d2 < *best {
                    *best = d2;
                    found = Some((q, Spot { tri: i as usize, bary }));
                }
            }
            false
        });
        found.map(|(q, s)| (q, best.sqrt(), s))
    }
}

/// `v` at length 1, or `None` when it has no direction. [`Vec3::normalized`] has a fixed cut-off that
/// tiny triangles fall under.
pub(super) fn unit(v: Vec3) -> Option<Vec3> {
    let l = v.len();
    (l > 1e-150 && l.is_finite()).then(|| v * (1.0 / l))
}

fn ray_triangle(o: Vec3, d: Vec3, [a, b, c]: &[Vec3; 3]) -> Option<(f64, [f64; 3])> {
    let (e1, e2) = (*b - *a, *c - *a);
    let h = d.cross(e2);
    let det = e1.dot(h);
    if det == 0.0 {
        return None;
    }
    let s = o - *a;
    let u = s.dot(h) / det;
    let q = s.cross(e1);
    let v = d.dot(q) / det;
    // A hair of slack, so a ray cannot slip between two triangles that share an edge.
    const E: f64 = 1e-9;
    if !(u >= -E && v >= -E && u + v <= 1.0 + E) {
        return None;
    }
    let t = e2.dot(q) / det;
    t.is_finite().then_some((t, [1.0 - u - v, u, v]))
}

fn closest_on_triangle(p: Vec3, &[a, b, c]: &[Vec3; 3]) -> (Vec3, [f64; 3]) {
    let (ab, ac, ap) = (b - a, c - a, p - a);
    let (d1, d2) = (ab.dot(ap), ac.dot(ap));
    if d1 <= 0.0 && d2 <= 0.0 {
        return (a, [1.0, 0.0, 0.0]);
    }
    let bp = p - b;
    let (d3, d4) = (ab.dot(bp), ac.dot(bp));
    if d3 >= 0.0 && d4 <= d3 {
        return (b, [0.0, 1.0, 0.0]);
    }
    let vc = d1 * d4 - d3 * d2;
    if vc <= 0.0 && d1 >= 0.0 && d3 <= 0.0 {
        let v = d1 / (d1 - d3);
        return (a + ab * v, [1.0 - v, v, 0.0]);
    }
    let cp = p - c;
    let (d5, d6) = (ab.dot(cp), ac.dot(cp));
    if d6 >= 0.0 && d5 <= d6 {
        return (c, [0.0, 0.0, 1.0]);
    }
    let vb = d5 * d2 - d1 * d6;
    if vb <= 0.0 && d2 >= 0.0 && d6 <= 0.0 {
        let w = d2 / (d2 - d6);
        return (a + ac * w, [1.0 - w, 0.0, w]);
    }
    let va = d3 * d6 - d5 * d4;
    if va <= 0.0 && d4 >= d3 && d5 >= d6 {
        let w = (d4 - d3) / ((d4 - d3) + (d5 - d6));
        return (b + (c - b) * w, [0.0, 1.0 - w, w]);
    }
    let k = 1.0 / (va + vb + vc);
    let (v, w) = (vb * k, vc * k);
    (a + ab * v + ac * w, [1.0 - v - w, v, w])
}
