//! Tests for `sculta_core::reduce`, on made-up shapes only.

use sculta_core::math::Vec3;
use sculta_core::ops::decimate_mesh;
use sculta_core::reduce::{reduce_mesh, HoldSpec, ReduceOptions, RingSpec};
use sculta_core::{Material, MeshInvariants, PolyMesh};
use std::f64::consts::{PI, TAU};

fn mesh(verts: &[Vec3], tris: &[[usize; 3]]) -> PolyMesh {
    let mut m = PolyMesh::new();
    for v in verts {
        m.add_vert(*v);
    }
    for t in tris {
        m.add_face(t.to_vec(), 1, None);
    }
    m
}

/// A closed surface round the origin with radius `r(direction)`.
fn ball(rows: usize, cols: usize, at: Vec3, r: impl Fn(Vec3) -> f64) -> PolyMesh {
    let dir = |i: usize, j: usize| {
        let (a, b) = (PI * i as f64 / rows as f64, TAU * j as f64 / cols as f64);
        Vec3::new(a.sin() * b.cos(), a.sin() * b.sin(), a.cos())
    };
    let mut v = vec![Vec3::new(0.0, 0.0, 1.0)];
    for i in 1..rows {
        for j in 0..cols {
            v.push(dir(i, j));
        }
    }
    v.push(Vec3::new(0.0, 0.0, -1.0));
    let id = |i: usize, j: usize| 1 + (i - 1) * cols + j % cols;
    let mut t = Vec::new();
    for j in 0..cols {
        t.push([0, id(1, j), id(1, j + 1)]);
        t.push([v.len() - 1, id(rows - 1, j + 1), id(rows - 1, j)]);
        for i in 1..rows - 1 {
            t.push([id(i, j), id(i + 1, j), id(i + 1, j + 1)]);
            t.push([id(i, j), id(i + 1, j + 1), id(i, j + 1)]);
        }
    }
    mesh(&v.iter().map(|d| at + *d * r(*d)).collect::<Vec<_>>(), &t)
}

fn torus(rings: usize, sides: usize, big: f64, small: f64) -> PolyMesh {
    let mut v = Vec::new();
    let mut t = Vec::new();
    for i in 0..rings {
        for j in 0..sides {
            let (a, b) = (TAU * i as f64 / rings as f64, TAU * j as f64 / sides as f64);
            let r = big + small * b.cos();
            v.push(Vec3::new(r * a.cos(), r * a.sin(), small * b.sin()));
            let id = |i: usize, j: usize| (i % rings) * sides + j % sides;
            t.push([id(i, j), id(i + 1, j), id(i + 1, j + 1)]);
            t.push([id(i, j), id(i + 1, j + 1), id(i, j + 1)]);
        }
    }
    mesh(&v, &t)
}

fn opts(faces: usize) -> ReduceOptions {
    ReduceOptions { faces, refine: 2, ..Default::default() }
}

/// Vertices minus edges plus faces of a closed triangle mesh: 2 for a ball, 0 for a ring.
fn euler(m: &PolyMesh) -> i64 {
    m.verts.len() as i64 - m.faces.len() as i64 / 2
}

fn volume(m: &PolyMesh) -> f64 {
    MeshInvariants::compute(m).signed_volume
}

#[test]
fn thin_prong_keeps_its_length_and_thickness() {
    // A ball of radius 1 with a spike that reaches out to 3 and is about 0.2 thick.
    let tip = Vec3::new(0.6, 0.0, 0.8);
    let dense = ball(160, 320, Vec3::ZERO, |d| 1.0 + 2.0 * (-(d.dot(tip).clamp(-1.0, 1.0).acos() / 0.05).powi(2)).exp());
    let (cut, rep) = reduce_mesh(&dense, &opts(200), 1).unwrap();
    assert!(rep.reached && cut.faces.len() <= 200, "{rep:?}");
    assert_eq!((rep.open_edges, rep.crossing_triangles, rep.folded_edges), (0, 0, 0));
    let reach = cut.verts.iter().map(|v| v.dot(tip)).fold(0.0, f64::max);
    assert!(reach > 2.9, "the prong was cut to {reach}");
    assert!((volume(&cut) / volume(&dense) - 1.0).abs() < 0.03);
    // The corners beyond 1.5 must not lie in one plane with the axis: that would be a flat fin.
    let side = Vec3::new(0.0, 1.0, 0.0);
    let up = tip.cross(side);
    let far: Vec<(f64, f64)> =
        cut.verts.iter().filter(|v| v.dot(tip) > 1.2 && v.dot(tip) < 2.9).map(|v| (v.dot(side), v.dot(up))).collect();
    let wide = |f: &dyn Fn(&(f64, f64)) -> f64| far.iter().map(f).fold(f64::MIN, f64::max) - far.iter().map(f).fold(f64::MAX, f64::min);
    assert!(wide(&|p| p.0) > 0.05 && wide(&|p| p.1) > 0.05, "{far:?}");
}

#[test]
fn outline_weight_keeps_notches() {
    // A flat disc whose rim has 10 shallow notches. Seen from above, its rim is the outline.
    let mut dense = ball(60, 240, Vec3::ZERO, |d| 1.0 - 0.15 * (1.0 - d.z * d.z) * (d.y.atan2(d.x) * 5.0).cos().abs().powi(4));
    for v in &mut dense.verts {
        v.z *= 0.1;
    }
    let outline_error = |w: f64| {
        let (cut, rep) = reduce_mesh(&dense, &ReduceOptions { silhouette: w, thin: 0.0, ..opts(120) }, 1).unwrap();
        assert!(rep.reached);
        // Mean distance between the two outlines along fixed directions.
        let reach = |m: &PolyMesh, a: f64| {
            let d = Vec3::new(a.cos(), a.sin(), 0.0);
            let mut far = 0.0f64;
            for f in &m.faces {
                for k in 0..f.verts.len() {
                    let (p, q) = (m.verts[f.verts[k]], m.verts[f.verts[(k + 1) % f.verts.len()]]);
                    let (sp, sq) = (p.x * d.y - p.y * d.x, q.x * d.y - q.y * d.x);
                    if sp * sq <= 0.0 && sp != sq {
                        far = far.max((p + (q - p) * (sp / (sp - sq))).dot(d));
                    }
                }
            }
            far
        };
        (0..360).map(|k| (k as f64 + 0.5).to_radians()).map(|a| (reach(&cut, a) - reach(&dense, a)).abs()).sum::<f64>() / 360.0
    };
    let (off, on) = (outline_error(0.0), outline_error(4.0));
    assert!(on < off * 0.8, "outline error {off} without the weight, {on} with it");
}

/// A ball with a pit `wide` radians across and `deep` at the bottom, on the +Z side.
fn pitted(wide: f64, deep: f64) -> PolyMesh {
    ball(120, 240, Vec3::ZERO, |d| 1.0 - deep * (-(d.z.clamp(-1.0, 1.0).acos() / wide).powi(4)).exp())
}

#[test]
fn narrow_dents_are_filled_and_wide_ones_stay() {
    let cut = |m: &PolyMesh, dent: f64| reduce_mesh(m, &ReduceOptions { dent, hidden: 0.0, ..opts(200) }, 1).unwrap();
    let floor = |m: &PolyMesh| m.verts.iter().filter(|v| v.x.hypot(v.y) < 0.25 && v.z > 0.0).map(|v| v.z).fold(1.0, f64::min);
    let narrow = pitted(0.04, 0.4);
    let (off, on) = (cut(&narrow, 0.0), cut(&narrow, 0.03));
    assert!(off.1.dent_vertices == 0 && on.1.dent_vertices > 50);
    // Unfilled, this pit is too cheap to survive 200 triangles either; what must hold is that filling it works.
    assert!(floor(&on.0) > 0.93, "{}", floor(&on.0));
    let wide = pitted(0.5, 0.3);
    let (off, on) = (cut(&wide, 0.0), cut(&wide, 0.03));
    assert_eq!(on.1.dent_vertices, 0);
    assert_eq!(off.0.verts, on.0.verts);
}

#[test]
fn slits_cost_something_unless_turned_off() {
    // A ball with a sharp groove from pole to pole.
    let dense = ball(80, 320, Vec3::ZERO, |d| 1.0 - 0.3 * (-(d.y.atan2(d.x) / 0.06).powi(2)).exp() * (d.x * d.x + d.y * d.y));
    let inward = |slit: f64| {
        let (m, rep) = reduce_mesh(&dense, &ReduceOptions { slit, dent: 0.0, ..opts(160) }, 1).unwrap();
        assert_eq!((rep.open_edges, rep.crossing_triangles, rep.folded_edges), (0, 0, 0));
        let tri = |f: usize| [0, 1, 2].map(|k| m.verts[m.faces[f].verts[k]]);
        let normal = |t: [Vec3; 3]| (t[1] - t[0]).cross(t[2] - t[0]).normalized();
        let mut length = 0.0;
        for f in 0..m.faces.len() {
            for g in f + 1..m.faces.len() {
                let shared: Vec<usize> = m.faces[f].verts.iter().copied().filter(|v| m.faces[g].verts.contains(v)).collect();
                let Some(&far) = m.faces[g].verts.iter().find(|v| !shared.contains(v)) else { continue };
                let (n, o) = (normal(tri(f)), normal(tri(g)));
                if shared.len() == 2 && n.dot(o) < 0.0 && n.dot(m.verts[far] - m.verts[shared[0]]) > 0.0 {
                    length += (m.verts[shared[0]] - m.verts[shared[1]]).len();
                }
            }
        }
        length
    };
    let (off, on) = (inward(0.0), inward(0.03));
    assert!(off > 0.5 && on < off * 0.5, "{off} without the cost, {on} with it");
}

#[test]
fn small_tunnels_close_and_large_ones_stay() {
    let ring = torus(96, 48, 0.5, 0.44);
    let (kept, rep) = reduce_mesh(&ring, &ReduceOptions { tunnel: 0.0, ..opts(300) }, 1).unwrap();
    assert_eq!((euler(&kept), rep.tunnels_closed, rep.open_edges), (0, 0, 0));
    let (closed, rep) = reduce_mesh(&ring, &ReduceOptions { tunnel: 10.0, ..opts(100) }, 1).unwrap();
    assert_eq!((euler(&closed), rep.tunnels_closed, rep.open_edges), (2, 1, 0), "{rep:?}");
}

#[test]
fn a_limb_is_never_cut_as_a_tunnel() {
    // A dumb-bell: every ring round its neck separates it.
    let dense = ball(120, 120, Vec3::ZERO, |d| 0.1 + d.z * d.z);
    let (cut, rep) = reduce_mesh(&dense, &ReduceOptions { tunnel: 10.0, ..opts(120) }, 1).unwrap();
    assert_eq!((rep.pieces, rep.tunnels_closed, euler(&cut)), (1, 0, 2));
    assert!((volume(&cut) / volume(&dense) - 1.0).abs() < 0.05);
}

#[test]
fn crumbs_holes_and_extra_sheets_are_cleaned() {
    let whole = ball(60, 120, Vec3::ZERO, |_| 1.0);
    let mut v = whole.verts.clone();
    let mut t: Vec<[usize; 3]> = whole.faces.iter().map(|f| [f.verts[0], f.verts[1], f.verts[2]]).collect();
    let gone = 4000;
    let hub = whole.faces[gone].verts[0];
    t.retain(|f| !f.contains(&hub)); // a hole
    let n = v.len();
    v.push(v[t[900][0]] * 1.02);
    t.push([t[900][0], t[900][1], n]); // a fin on an edge
    for k in 0..3 {
        v.push(Vec3::new(1.1 + 0.005 * k as f64, 0.005 * (k % 2) as f64, 0.0));
    }
    t.push([n + 1, n + 2, n + 3]); // a loose crumb
    let (cut, rep) = reduce_mesh(&mesh(&v, &t), &opts(400), 1).unwrap();
    assert_eq!(rep.holes_filled, 1, "{rep:?}");
    assert!(rep.crumbs_dropped >= 1);
    assert_eq!((rep.open_edges, rep.crowded_edges, rep.pieces, euler(&cut)), (0, 0, 1, 2), "{rep:?}");
    assert!((volume(&cut) / volume(&whole) - 1.0).abs() < 0.01);
}

fn join(parts: impl Iterator<Item = PolyMesh>) -> PolyMesh {
    let mut all = PolyMesh::new();
    parts.for_each(|p| all.append_mesh(&p));
    all
}

#[test]
fn many_closed_pieces_reach_the_count_or_state_the_floor() {
    // 1,300 small balls need 4 triangles each: 5,200 is the floor unless pieces are dropped.
    let at = |k: usize| Vec3::new((k % 13) as f64, (k / 13 % 10) as f64, (k / 130) as f64) * 3.0;
    let size = |k: usize| 0.5 + 0.5 * (k as f64 / 1300.0);
    let all = join((0..1300).map(|k| ball(4, 6, at(k), move |_| size(k))));
    let stock = decimate_mesh(&all, 1.0, Some(1200), 1).unwrap();
    assert!(stock.faces.len() >= 5200, "stock reached {}", stock.faces.len());

    let keep = ReduceOptions { drop_pieces: false, ..opts(1200) };
    let (cut, rep) = reduce_mesh(&all, &keep, 1).unwrap();
    assert_eq!((rep.reached, rep.floor, cut.faces.len(), rep.pieces), (false, 5200, 5200, 1300), "{rep:?}");

    let (cut, rep) = reduce_mesh(&all, &opts(1200), 1).unwrap();
    assert!(rep.reached && cut.faces.len() <= 1200 && cut.faces.len() > 1190, "{rep:?}");
    assert_eq!(rep.pieces + rep.pieces_dropped, 1300);
    // The large ones are kept.
    let last = at(1299);
    assert!(cut.verts.iter().any(|v| (*v - last).len() < 1.5));
}

#[test]
fn many_open_pieces_reach_the_count_without_dropping_any() {
    // 100 bent sheets.
    let sheet = |k: usize| {
        let n = 12;
        let mut v = Vec::new();
        let mut t = Vec::new();
        for i in 0..=n {
            for j in 0..=n {
                let (x, y) = (i as f64 / n as f64, j as f64 / n as f64);
                v.push(Vec3::new(x, y, 0.2 * (x * 3.0).sin()) + Vec3::new((k % 10) as f64, (k / 10) as f64, 0.0) * 1.5);
                if i < n && j < n {
                    let a = i * (n + 1) + j;
                    t.push([a, a + n + 1, a + n + 2]);
                    t.push([a, a + n + 2, a + 1]);
                }
            }
        }
        mesh(&v, &t)
    };
    let all = join((0..100).map(sheet));
    let (cut, rep) = reduce_mesh(&all, &opts(1200), 1).unwrap();
    assert!(rep.reached && cut.faces.len() <= 1200, "{rep:?}");
    assert_eq!((rep.pieces, rep.pieces_dropped), (100, 0));
    let (a, b) = (all.aabb().size(), cut.aabb().size());
    assert!((a - b).len() < 0.05 * a.len(), "{a:?} {b:?}");
}

#[test]
fn materials_and_tags_carry_over_and_runs_repeat() {
    let mut dense = ball(40, 80, Vec3::ZERO, |_| 1.0);
    let mut metal = dense.materials.first().cloned().unwrap_or_else(Material::default);
    metal.name = "metal".into();
    metal.metallic = 0.7;
    metal.roughness = 0.35;
    dense.materials.push(metal);
    let id = (dense.materials.len() - 1) as u16;
    for f in &mut dense.faces {
        f.mat_id = id;
        f.tags.push("skin".into());
    }
    let (a, _) = reduce_mesh(&dense, &opts(100), 1).unwrap();
    let (b, _) = reduce_mesh(&dense, &opts(100), 1).unwrap();
    assert!(a.faces.iter().all(|f| f.mat_id == id && f.tags.iter().any(|t| t == "skin")));
    assert_eq!((a.materials[id as usize].metallic, a.materials[id as usize].roughness), (0.7, 0.35));
    assert_eq!(a.verts, b.verts);
}

#[test]
fn bad_settings_are_refused() {
    let m = ball(6, 8, Vec3::ZERO, |_| 1.0);
    assert!(reduce_mesh(&m, &opts(3), 1).is_err());
    assert!(reduce_mesh(&m, &ReduceOptions { silhouette: f64::NAN, ..opts(20) }, 1).is_err());
    assert!(reduce_mesh(&m, &ReduceOptions { thin_cap: 0.5, ..opts(20) }, 1).is_err());
    assert!(reduce_mesh(&m, &ReduceOptions { dent: -0.1, ..opts(20) }, 1).is_err());
    assert!(reduce_mesh(&m, &ReduceOptions { dent_sky: 1.5, ..opts(20) }, 1).is_err());
    assert!(reduce_mesh(&m, &ReduceOptions { slit: f64::NAN, ..opts(20) }, 1).is_err());
    assert!(reduce_mesh(&PolyMesh::new(), &opts(20), 1).is_err());
}

/// The outside of the cells of a grid that `solid` picks, each grid corner placed by `at`. `round` joins
/// the last cell along the first axis to the first. Cells must not touch at a corner or an edge only.
fn blocks(n: [usize; 3], round: bool, solid: impl Fn(usize, usize, usize) -> bool, at: impl Fn(f64, f64, f64) -> Vec3) -> PolyMesh {
    let full = |c: [i64; 3]| {
        let i = if round { c[0].rem_euclid(n[0] as i64) } else { c[0] };
        i >= 0 && c[1] >= 0 && c[2] >= 0 && i < n[0] as i64 && c[1] < n[1] as i64 && c[2] < n[2] as i64
            && solid(i as usize, c[1] as usize, c[2] as usize)
    };
    let mut ids = std::collections::HashMap::new();
    let (mut v, mut t) = (Vec::new(), Vec::new());
    for i in 0..n[0] as i64 {
        for j in 0..n[1] as i64 {
            for k in 0..n[2] as i64 {
                if !full([i, j, k]) {
                    continue;
                }
                for axis in 0..3 {
                    for side in 0..2i64 {
                        let mut next = [i, j, k];
                        next[axis] += side * 2 - 1;
                        if full(next) {
                            continue;
                        }
                        let (a, b) = ((axis + 1) % 3, (axis + 2) % 3);
                        let mut quad = [(0, 0), (1, 0), (1, 1), (0, 1)].map(|(x, y)| {
                            let mut c = [i, j, k];
                            c[axis] += side;
                            c[a] += x;
                            c[b] += y;
                            if round {
                                c[0] = c[0].rem_euclid(n[0] as i64);
                            }
                            *ids.entry(c).or_insert_with(|| {
                                v.push(at(c[0] as f64 / n[0] as f64, c[1] as f64 / n[1] as f64, c[2] as f64 / n[2] as f64));
                                v.len() - 1
                            })
                        });
                        if side == 0 {
                            quad.reverse();
                        }
                        t.push([quad[0], quad[1], quad[2]]);
                        t.push([quad[0], quad[2], quad[3]]);
                    }
                }
            }
        }
    }
    let mut m = mesh(&v, &t);
    if volume(&m) < 0.0 {
        m.faces.iter_mut().for_each(|f| f.verts.reverse());
    }
    m
}

/// A wheel of radius 1 round the X axis at `at`, with a rim, a hub and `spokes` spokes.
fn wheel(spokes: usize, at: Vec3) -> PolyMesh {
    let solid = move |i: usize, j: usize, _: usize| !(5..16).contains(&j) || i % 12 < 4;
    blocks([spokes * 12, 20, 4], true, solid, move |a, r, x| {
        let ((s, c), r) = ((a * TAU).sin_cos(), 0.1 + 0.9 * r);
        at + Vec3::new(0.15 * (x - 0.5), r * c, r * s)
    })
}

/// A barrel along Y with one open end: wall and floor 0.1 thick.
fn barrel(at: Vec3) -> PolyMesh {
    // Rings from the axis outwards; the hole round the axis is closed with a fan afterwards.
    let mut m = blocks([96, 20, 60], true, |_, j, k| j >= 18 || k < 3, |a, r, y| {
        let ((s, c), r) = ((a * TAU).sin_cos(), 0.02 + 0.98 * r);
        let bulge = 1.0 + 0.15 * (y * PI).sin();
        at + Vec3::new(r * bulge * c, 3.0 * y, r * bulge * s)
    });
    let rims: Vec<usize> = (0..m.verts.len()).filter(|&a| (m.verts[a] - at).x.hypot((m.verts[a] - at).z) < 0.024).collect();
    assert_eq!(rims.len(), 96 * 4);
    m.faces.retain(|f| !f.verts.iter().all(|a| rims.contains(a)));
    let mut next = std::collections::HashMap::new();
    for f in &m.faces {
        for k in 0..3 {
            next.insert((f.verts[k], f.verts[(k + 1) % 3]), ());
        }
    }
    let mut open: Vec<(usize, usize)> = next.keys().copied().filter(|&(a, b)| !next.contains_key(&(b, a))).collect();
    open.sort_unstable();
    for y in [0.0, 0.15] {
        let hub = m.add_vert(at + Vec3::new(0.0, y, 0.0));
        for &(a, b) in open.iter().filter(|e| (m.verts[e.0].y - at.y - y).abs() < 0.05).collect::<Vec<_>>() {
            m.add_face(vec![b, a, hub], 1, None);
        }
    }
    m
}

fn slab(lo: Vec3, hi: Vec3) -> PolyMesh {
    blocks([12, 12, 12], false, |_, _, _| true, |x, y, z| lo + Vec3::new((hi - lo).x * x, (hi - lo).y * y, (hi - lo).z * z))
}

/// How many triangles the line from `from` to `from + d` passes.
fn pierced(m: &PolyMesh, from: Vec3, d: Vec3) -> usize {
    m.faces
        .iter()
        .filter(|f| {
            let [a, b, c] = [0, 1, 2].map(|k| m.verts[f.verts[k]] - from);
            let s = [(a, b), (b, c), (c, a)].map(|(p, q)| p.cross(q).dot(d));
            let n = (b - a).cross(c - a);
            let far = a.dot(n) / d.dot(n);
            (0.0..=1.0).contains(&far) && (s.iter().all(|x| *x > 0.0) || s.iter().all(|x| *x < 0.0))
        })
        .count()
}

/// Every gap between the spokes of `wheel` lets daylight through and every spoke stops it.
fn spokes_stand(m: &PolyMesh, spokes: usize, at: Vec3) {
    for k in 0..spokes {
        let look = |share: f64| {
            let (s, c) = ((k as f64 + share) / spokes as f64 * TAU + 0.003).sin_cos();
            pierced(m, at + Vec3::new(-0.2, 0.611 * c, 0.611 * s), Vec3::new(0.4, 0.0, 0.0))
        };
        assert!(look(1.0 / 6.0) > 0, "spoke {k} is gone");
        assert_eq!(look(2.0 / 3.0), 0, "the gap after spoke {k} is closed");
    }
}

#[test]
fn a_spoked_wheel_keeps_spokes_and_daylight() {
    let dense = wheel(10, Vec3::ZERO);
    let (cut, rep) = reduce_mesh(&dense, &opts(500), 1).unwrap();
    assert!(rep.reached && rep.pieces == 1, "{rep:?}");
    assert_eq!((rep.open_edges, rep.crowded_edges, rep.crossing_triangles, rep.guards_loosened < 2), (0, 0, 0, true), "{rep:?}");
    spokes_stand(&cut, 10, Vec3::ZERO);
}

#[test]
fn an_open_barrel_stays_open() {
    let dense = barrel(Vec3::ZERO);
    let (cut, rep) = reduce_mesh(&dense, &opts(200), 1).unwrap();
    assert!(rep.reached && rep.open_edges == 0 && rep.crossing_triangles == 0, "{rep:?}");
    assert_eq!((rep.pieces, euler(&cut)), (1, 2));
    // Looking in, only the two faces of the floor are in the way.
    assert_eq!(pierced(&cut, Vec3::new(0.31, -1.0, 0.17), Vec3::new(0.0, 6.0, 0.0)), 2);
    assert!((volume(&cut) / volume(&dense) - 1.0).abs() < 0.1);
}

#[test]
fn a_table_keeps_its_legs() {
    let dense = blocks([40, 40, 30], false, |i, j, k| k >= 27 || ((i < 3 || i >= 37) && (j < 3 || j >= 37)), |x, y, z| Vec3::new(2.0 * x, 1.4 * y, z));
    let (cut, rep) = reduce_mesh(&dense, &opts(60), 1).unwrap();
    assert!(rep.reached && rep.pieces == 1 && rep.crossing_triangles == 0, "{rep:?}");
    for (x, y) in [(0.07, 0.05), (1.93, 0.05), (0.07, 1.35), (1.93, 1.35)] {
        let feet = cut.verts.iter().filter(|v| v.z < 0.01 && (v.x - x).abs() < 0.12 && (v.y - y).abs() < 0.12).count();
        assert!(feet >= 3, "the leg at {x}, {y} stands on {feet} corners");
    }
}

#[test]
fn a_cart_of_many_parts_keeps_them_all() {
    let (left, right) = (Vec3::new(-1.5, 1.5, -0.9), Vec3::new(1.5, 1.5, -0.9));
    // The parts run into each other, as in a generated mesh.
    let dense = join(
        [
            barrel(Vec3::ZERO),
            wheel(12, left),
            wheel(12, right),
            slab(Vec3::new(-1.55, 1.42, -0.98), Vec3::new(1.55, 1.58, -0.82)),
            slab(Vec3::new(-0.1, 1.0, -1.25), Vec3::new(0.1, 5.0, -1.1)),
        ]
        .into_iter(),
    );
    let (cut, rep) = reduce_mesh(&dense, &opts(1500), 1).unwrap();
    assert!(rep.reached && cut.faces.len() > 1400, "{rep:?}");
    assert_eq!((rep.open_edges, rep.crowded_edges), (0, 0), "{rep:?}");
    spokes_stand(&cut, 12, left);
    spokes_stand(&cut, 12, right);
    let (a, b) = (dense.aabb(), cut.aabb());
    assert!((a.min - b.min).len() < 0.1 && (a.max - b.max).len() < 0.1, "{a:?} {b:?}");
    let (again, _) = reduce_mesh(&dense, &opts(1500), 1).unwrap();
    assert_eq!(cut.verts, again.verts);
}

#[test]
fn skins_no_one_can_see_are_taken_out() {
    let mut inner = ball(40, 80, Vec3::ZERO, |_| 0.97);
    inner.faces.iter_mut().for_each(|f| f.verts.reverse());
    let many = inner.faces.len();
    let dense = join([ball(40, 80, Vec3::ZERO, |_| 1.0), inner].into_iter());
    let (_, rep) = reduce_mesh(&dense, &ReduceOptions { hidden: 0.0, ..opts(200) }, 1).unwrap();
    assert_eq!((rep.hidden_triangles, rep.pieces), (0, 2));
    let (cut, rep) = reduce_mesh(&dense, &opts(200), 1).unwrap();
    assert_eq!((rep.hidden_triangles, rep.pieces, euler(&cut)), (many, 1, 2), "{rep:?}");
}

#[test]
fn a_narrow_tunnel_is_closed_and_leaves_no_knot() {
    // Drawing the wall of a tunnel out to a skin shrank it to a string, whose triangles stayed for good.
    let ring = torus(96, 48, 0.5, 0.485);
    let (cut, rep) = reduce_mesh(&ring, &ReduceOptions { tunnel: 0.0, dent: 0.06, refine: 0, ..opts(100) }, 1).unwrap();
    assert_eq!((euler(&cut), rep.pieces, rep.open_edges), (2, 1, 0), "{rep:?}");
    let size = cut.aabb().size().len();
    for f in &cut.faces {
        let p = [0, 1, 2].map(|k| cut.verts[f.verts[k]]);
        assert!((0..3).any(|k| (p[k] - p[(k + 1) % 3]).len() > 0.01 * size), "a speck of a triangle: {p:?}");
    }
}

#[test]
fn a_part_that_stands_in_a_dent_is_not_cut_off() {
    // A post in a narrow well: closing the well over its rims would leave the top of the post in the air.
    let solid = |i: usize, j: usize, k: usize| {
        let (post, well) = ((29..31).contains(&i) && (29..31).contains(&j), (28..32).contains(&i) && (28..32).contains(&j));
        if k < 14 { post || !well || k < 6 } else { post }
    };
    let dense = blocks([60, 60, 24], false, solid, |x, y, z| Vec3::new(6.0 * x, 6.0 * y, 2.4 * z));
    let (cut, rep) = reduce_mesh(&dense, &opts(100), 1).unwrap();
    assert_eq!((rep.pieces, rep.open_edges), (1, 0), "{rep:?}");
    let top = cut.verts.iter().map(|v| v.z).fold(0.0, f64::max);
    assert!(top > 2.3, "the post was cut to {top}");
}

#[test]
fn a_thin_spoke_is_not_cut_as_a_tunnel() {
    // A spoke is a handle just as a tunnel is, but here the body lies inside the small ring, not outside.
    let dense = torus(96, 12, 1.0, 0.03);
    let (cut, rep) = reduce_mesh(&dense, &opts(60), 1).unwrap();
    assert_eq!((euler(&cut), rep.pieces, rep.tunnels_closed), (0, 1, 0), "{rep:?}");
}

/// A barrel-sized ball with one small loose thing beside it.
fn ball_and(thing: PolyMesh) -> PolyMesh {
    join([ball(60, 120, Vec3::ZERO, |_| 1.0), thing].into_iter())
}

#[test]
fn a_loose_speck_on_the_body_goes_and_is_counted() {
    // The diagonal is about 3.46: a speck 2.1% of it long, half sunk into the skin or just off it.
    for at in [1.0, 1.01] {
        let (cut, rep) = reduce_mesh(&ball_and(ball(4, 6, Vec3::new(at, 0.0, 0.0), |_| 0.021)), &opts(300), 1).unwrap();
        assert_eq!((rep.specks_dropped, rep.pieces, rep.pieces_dropped), (1, 1, 0), "at {at}: {rep:?}");
        assert!(rep.largest_speck > 0.01 && rep.largest_speck < 0.025, "{rep:?}");
        assert!((cut.aabb().size().x - 2.0).abs() < 0.05);
    }
}

#[test]
fn a_small_separate_part_is_no_speck() {
    let tilt = |m: PolyMesh, at: Vec3, k: f64| {
        let mut m = m;
        m.verts.iter_mut().for_each(|v| *v = at + Vec3::new(v.x, v.z, -v.y) * k);
        m
    };
    for (what, thing) in [
        // as small as a speck, but it hangs clear of the body
        ("bead", ball(6, 12, Vec3::new(0.0, -1.04, 0.0), |_| 0.02)),
        // 3% of the diagonal, against the body: a ring through which a hook goes, a boss on a shield
        ("ring", tilt(torus(24, 8, 0.03, 0.008), Vec3::new(0.0, 1.035, 0.0), 1.0)),
        ("boss", ball(8, 16, Vec3::new(1.034, 0.0, 0.0), |_| 0.032)),
        // larger ones: a lantern on its own, a wheel that touches nothing, a bucket's handle
        ("lantern", ball(10, 20, Vec3::new(1.15, 0.0, 0.0), |_| 0.08)),
        ("wheel", tilt(torus(40, 10, 0.2, 0.03), Vec3::new(0.0, 0.0, 1.1), 1.0)),
        ("handle", tilt(torus(60, 8, 1.1, 0.02), Vec3::ZERO, 1.0)),
    ] {
        let (_, rep) = reduce_mesh(&ball_and(thing), &opts(500), 1).unwrap();
        assert_eq!((rep.specks_dropped, rep.crumbs_dropped, rep.pieces), (0, 0, 2), "{what}: {rep:?}");
    }
}

#[test]
fn a_model_made_of_small_bits_on_one_body_keeps_them() {
    // Studs all over a ball: each one is speck-sized and lies on it, together they are 4% of the surface.
    let studs = (0..120).map(|i| {
        let (z, a) = (1.0 - (i as f64 + 0.5) / 60.0, 2.4 * i as f64);
        let r = (1.0 - z * z).sqrt();
        ball(4, 6, Vec3::new(r * a.cos(), r * a.sin(), z), |_| 0.021)
    });
    let m = join(std::iter::once(ball(60, 120, Vec3::ZERO, |_| 1.0)).chain(studs));
    let (_, rep) = reduce_mesh(&m, &opts(2000), 1).unwrap();
    assert_eq!((rep.specks_dropped, rep.pieces), (0, 121), "{rep:?}");
}

/// A closed drum on the X axis at `at`: radius `r`, `w` wide, its sides a little uneven as a generated mesh is.
fn drum(at: Vec3, r: f64, w: f64) -> PolyMesh {
    let (around, along) = (96, 8);
    let mut v = Vec::new();
    for i in 0..=along {
        for j in 0..around {
            let a = TAU * j as f64 / around as f64;
            let rr = r * (1.0 + 0.004 * (7.0 * a + i as f64).sin());
            v.push(at + Vec3::new(w * (i as f64 / along as f64 - 0.5), rr * a.cos(), rr * a.sin()));
        }
    }
    let id = |i: usize, j: usize| i * around + j % around;
    let mut t = Vec::new();
    for i in 0..along {
        for j in 0..around {
            t.push([id(i, j), id(i + 1, j + 1), id(i + 1, j)]);
            t.push([id(i, j), id(i, j + 1), id(i + 1, j + 1)]);
        }
    }
    // Each face: rings in to a middle.
    for (end, x) in [(0, -0.5), (along, 0.5)] {
        let mut rim: Vec<usize> = (0..around).map(|j| id(end, j)).collect();
        for k in 1..4 {
            let s = 1.0 - k as f64 / 4.0;
            let ring: Vec<usize> = (0..around)
                .map(|j| {
                    v.push(at + Vec3::new(w * x, 0.0, 0.0) + (v[id(end, j)] - at - Vec3::new(w * x, 0.0, 0.0)) * s);
                    v.len() - 1
                })
                .collect();
            for j in 0..around {
                let (a, b, c, d) = (rim[j], rim[(j + 1) % around], ring[(j + 1) % around], ring[j]);
                if end != 0 { t.push([a, b, c]); t.push([a, c, d]) } else { t.push([a, c, b]); t.push([a, d, c]) }
            }
            rim = ring;
        }
        v.push(at + Vec3::new(w * x, 0.0, 0.0));
        let mid = v.len() - 1;
        for j in 0..around {
            let (a, b) = (rim[j], rim[(j + 1) % around]);
            if end != 0 { t.push([a, b, mid]) } else { t.push([a, mid, b]) }
        }
    }
    mesh(&v, &t)
}

/// The cut's vertices on the outer rim of the drum at `at` (X axis, radius `r`, `w` wide): angle in radians round
/// the axis from +Y towards +Z, and distance from the axis.
fn rim(m: &PolyMesh, at: Vec3, r: f64, w: f64) -> Vec<(f64, f64)> {
    m.verts
        .iter()
        .map(|p| *p - at)
        .filter(|d| d.x > w * 0.45 && d.x < w && (0.8 * r..1.3 * r).contains(&(d.y * d.y + d.z * d.z).sqrt()))
        .map(|d| (d.z.atan2(d.y), (d.y * d.y + d.z * d.z).sqrt()))
        .collect()
}

#[test]
fn a_wheel_keeps_even_sides() {
    let (at, r, w) = (Vec3::new(0.0, 0.0, 0.5), 0.45, 0.3);
    let dense = join([slab(Vec3::new(-1.0, -1.5, 1.3), Vec3::new(1.0, 1.5, 2.1)), drum(at, r, w)].into_iter());
    let (cut, rep) = reduce_mesh(&dense, &opts(200), 1).unwrap();
    assert!(rep.reached && rep.pieces == 2, "{rep:?}");
    assert_eq!(rep.round_parts.len(), 1, "{:?}", rep.round_parts);
    let part = &rep.round_parts[0];
    assert!((8..=16).contains(&part.sides) && part.flat_ends == 2, "{part:?}");
    // An even polygon with one side flat at the bottom (-Z): every rim vertex on it (within 5% of the radius; the top
    // faces the slab close by), a vertex at every corner.
    let step = TAU / part.sides as f64;
    let rim = rim(&cut, at, r, w);
    let far = rim.iter().fold(0.0f64, |m, x| m.max(x.1));
    let off = |a: f64| {
        let t = a + PI / 2.0;
        t - (t / step).round() * step
    };
    for &(a, d) in &rim {
        let on = far * (step / 2.0).cos() / off(a).cos();
        assert!((d - on).abs() < 0.05 * r, "a rim vertex at {:.1} degrees is {:.3} from the axis, the polygon {on:.3}", a.to_degrees(), d);
    }
    for k in 0..part.sides {
        let corner = -PI / 2.0 + (k as f64 + 0.5) * step;
        assert!(
            rim.iter().any(|&(a, _)| (a - corner).rem_euclid(TAU).min((corner - a).rem_euclid(TAU)) < 0.05),
            "no corner at {:.1} degrees",
            corner.to_degrees()
        );
    }
}

#[test]
fn a_ball_is_not_a_round_part_and_cuts_as_before() {
    let dense = ball(48, 96, Vec3::ZERO, |d| 1.0 + 0.1 * d.z);
    let (cut, rep) = reduce_mesh(&dense, &opts(400), 1).unwrap();
    assert!(rep.round_parts.is_empty(), "{:?}", rep.round_parts);
    let (same, _) = reduce_mesh(&dense, &ReduceOptions { round: 0.0, ..opts(400) }, 1).unwrap();
    assert_eq!(cut.verts, same.verts);
}

#[test]
fn a_wheel_end_on_an_axle_is_left_as_it_is() {
    // The drum's -X face has an axle going on from it into a block: that face is left as it is (pressing what stands past
    // it onto it left crossing triangles in the truck's cut), and the far face is made flat.
    let (at, r, w) = (Vec3::new(0.0, 0.0, 0.5), 0.45, 0.3);
    let face = at.x - w / 2.0;
    let dense = join(
        [
            drum(at, r, w),
            slab(Vec3::new(face - 0.6, -0.05, 0.45), Vec3::new(face, 0.05, 0.55)),
            slab(Vec3::new(face - 1.4, -1.0, 0.0), Vec3::new(face - 0.6, 1.0, 1.4)),
        ]
        .into_iter(),
    );
    let (_, rep) = reduce_mesh(&dense, &opts(400), 1).unwrap();
    assert_eq!(rep.round_parts.len(), 1, "{:?}", rep.round_parts);
    let part = &rep.round_parts[0];
    assert!(part.flat_ends == 1 && part.held_ends == 1, "{part:?}");
    assert_eq!(rep.crossing_triangles, 0, "{rep:?}");
}

/// A tapered limb along Z, slightly rippled, on a ball: a body with one leg.
fn body_with_a_limb() -> PolyMesh {
    let down = Vec3::new(0.0, 0.0, -1.0);
    ball(200, 200, Vec3::ZERO, move |d| 1.0 + 2.2 * (-(d.dot(down).clamp(-1.0, 1.0).acos() / 0.11).powi(4)).exp() + 0.004 * (40.0 * d.x).sin())
}

fn ring(z: f64, reach: f64) -> RingSpec {
    RingSpec { at: [0.0, 0.0, z], normal: [0.0, 0.0, 1.0], reach, sides: 6 }
}

/// Sides of the closed loop of edges that lies in the plane at `z`: 0 when there is none.
fn sides_at(m: &PolyMesh, z: f64) -> usize {
    let on = |v: usize| (m.verts[v].z - z).abs() < 1e-3;
    let mut ends = std::collections::HashMap::<usize, Vec<usize>>::new();
    for f in &m.faces {
        for k in 0..3 {
            let (a, b) = (f.verts[k], f.verts[(k + 1) % 3]);
            if on(a) && on(b) {
                ends.entry(a).or_default().push(b);
            }
        }
    }
    if ends.is_empty() || ends.values().any(|e| e.len() != 1 && e.len() != 2) { 0 } else { ends.len() }
}

#[test]
fn asked_for_rings_stay_through_the_whole_reduction() {
    let dense = body_with_a_limb();
    let at = [-1.9, -2.1, -2.3];
    let (plain, before) = reduce_mesh(&dense, &opts(300), 1).unwrap();
    let (cut, rep) = reduce_mesh(&dense, &ReduceOptions { rings: at.map(|z| RingSpec { sides: 11, ..ring(z, 0.6) }).to_vec(), ..opts(300) }, 1).unwrap();
    assert!(at.iter().any(|&z| sides_at(&plain, z) == 0), "the plain cut has no ring at each place");
    for (r, z) in rep.rings.iter().zip(at) {
        assert!(r.why.is_none() && r.sides >= 11, "never thinned below its least sides: {:?}", rep.rings);
        assert_eq!(sides_at(&cut, z), r.sides, "the loop at {z} is a closed ring of edges in its plane");
    }
    assert!(before.rings.is_empty());
    assert_eq!(cut.faces.len(), plain.faces.len(), "the rings are paid for out of the same budget");
    assert_eq!((rep.open_edges, rep.crowded_edges, rep.crossing_triangles, rep.pieces), (0, 0, 0, 1), "{rep:?}");
    assert!((volume(&cut) / volume(&dense) - 1.0).abs() < 0.03);
}

#[test]
fn a_ring_past_the_limb_is_refused_and_changes_nothing() {
    let dense = body_with_a_limb();
    let (plain, _) = reduce_mesh(&dense, &opts(300), 1).unwrap();
    // The first plane cuts the body, the second meets nothing.
    let (cut, rep) = reduce_mesh(&dense, &ReduceOptions { rings: vec![ring(-0.3, 0.6), ring(-9.0, 0.6)], ..opts(300) }, 1).unwrap();
    assert!(rep.rings.iter().all(|r| r.sides == 0 && r.why.is_some()), "{:?}", rep.rings);
    assert_eq!(cut.verts, plain.verts);
    let bad = ReduceOptions { rings: vec![RingSpec { sides: 2, ..ring(-2.0, 0.6) }], ..opts(300) };
    assert!(reduce_mesh(&dense, &bad, 1).is_err());
}

#[test]
fn a_held_place_gets_more_triangles_from_the_same_budget() {
    let dense = ball(120, 160, Vec3::ZERO, |d| 1.0 + 0.05 * (9.0 * d.x).sin() * (9.0 * d.y).sin());
    let hold = HoldSpec { a: [0.0, 0.0, 1.0], b: [0.0, 0.0, 1.0], radius: 0.5, weight: 6.0 };
    let top = |o: ReduceOptions| {
        let (cut, rep) = reduce_mesh(&dense, &o, 1).unwrap();
        assert!(rep.reached);
        cut.faces.iter().filter(|f| f.verts.iter().map(|&v| cut.verts[v].z).sum::<f64>() / 3.0 > 0.8).count()
    };
    let (held, plain) = (top(ReduceOptions { holds: vec![hold], ..opts(300) }), top(opts(300)));
    assert!(held * 4 > plain * 5, "{held} against {plain}");
}
