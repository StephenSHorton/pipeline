//! Tests for `sculta_core::reduce`, on made-up shapes only.

use sculta_core::math::Vec3;
use sculta_core::ops::decimate_mesh;
use sculta_core::reduce::{reduce_mesh, ReduceOptions};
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
    assert_eq!((rep.open_edges, rep.crossing_triangles, rep.folded_edges, rep.guards_loosened), (0, 0, 0, 0));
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
    let cut = |m: &PolyMesh, dent: f64| reduce_mesh(m, &ReduceOptions { dent, ..opts(200) }, 1).unwrap();
    let floor = |m: &PolyMesh| m.verts.iter().filter(|v| v.x.hypot(v.y) < 0.25 && v.z > 0.0).map(|v| v.z).fold(1.0, f64::min);
    let narrow = pitted(0.04, 0.4);
    let (off, on) = (cut(&narrow, 0.0), cut(&narrow, 0.03));
    assert!(off.1.dent_vertices == 0 && on.1.dent_vertices > 50);
    assert!(floor(&off.0) < 0.8 && floor(&on.0) > 0.93, "{} {}", floor(&off.0), floor(&on.0));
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
