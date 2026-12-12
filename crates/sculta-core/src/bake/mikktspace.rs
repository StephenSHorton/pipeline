//! MikkTSpace tangents, as a pure-Rust port of the reference C library.
//!
//! ALTERED SOURCE VERSION. This is a Rust translation of `mikktspace.c` by Morten S. Mikkelsen
//! (<https://github.com/mmikk/MikkTSpace>), not the original software. What differs:
//! - triangles only (the quad paths are left out);
//! - an explicit stack in place of the recursion that grows a group;
//! - no slow paths for when an allocation fails.
//!
//! None of these change the result: the tests hold output of the C library, built with
//! `-ffp-contract=off`, and require the same bits. The weld and the edge quicksort are kept as the C
//! code has them because their order shows: the library never sorts its last run of edges fully.
//!
//! Original notice:
//!
//! > Copyright (C) 2011 by Morten S. Mikkelsen
//! >
//! > This software is provided 'as-is', without any express or implied warranty. In no event will
//! > the authors be held liable for any damages arising from the use of this software.
//! >
//! > Permission is granted to anyone to use this software for any purpose, including commercial
//! > applications, and to alter it and redistribute it freely, subject to the following
//! > restrictions:
//! >
//! > 1. The origin of this software must not be misrepresented; you must not claim that you wrote
//! >    the original software. If you use this software in a product, an acknowledgment in the
//! >    product documentation would be appreciated but is not required.
//! > 2. Altered source versions must be plainly marked as such, and must not be misrepresented as
//! >    being the original software.
//! > 3. This notice may not be removed or altered from any source distribution.

use std::collections::HashMap;

type V3 = [f32; 3];

fn sub(a: V3, b: V3) -> V3 {
    [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}
fn add(a: V3, b: V3) -> V3 {
    [a[0] + b[0], a[1] + b[1], a[2] + b[2]]
}
fn scale(s: f32, v: V3) -> V3 {
    [s * v[0], s * v[1], s * v[2]]
}
fn dot(a: V3, b: V3) -> f32 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}
fn length(v: V3) -> f32 {
    dot(v, v).sqrt()
}
fn not_zero(x: f32) -> bool {
    x.abs() > f32::MIN_POSITIVE
}
fn normalize_if_not_zero(v: V3) -> V3 {
    if v.iter().any(|&c| not_zero(c)) {
        scale(1.0 / length(v), v)
    } else {
        v
    }
}
/// Drop the part of `v` along `n`, then normalise.
fn project(n: V3, v: V3) -> V3 {
    normalize_if_not_zero(sub(v, scale(dot(n, v), n)))
}

const NONE: u32 = u32::MAX;

#[derive(Clone)]
struct Tri {
    neighbours: [u32; 3],
    group: [u32; 3],
    s: V3,
    t: V3,
    orient: bool,
    group_with_any: bool,
}

struct Group {
    vertex: u32,
    orient: bool,
    faces: Vec<u32>,
}

/// Tangents for a triangle list given per corner (three entries per triangle), one `[x, y, z, sign]`
/// per corner, exactly as the C library's `genTangSpaceDefault` hands them to `m_setTSpaceBasic`.
///
/// The bitangent is `sign * cross(normal, tangent)` and follows `+v` as given. glTF stores `v`
/// downwards while its normal maps point up, so a glTF `TANGENT.w` is this sign negated.
///
/// Returns `None` when the slices do not describe whole triangles.
pub fn corner_tangents(positions: &[V3], normals: &[V3], uvs: &[[f32; 2]]) -> Option<Vec<[f32; 4]>> {
    let corners = positions.len();
    if corners == 0 || corners % 3 != 0 || normals.len() != corners || uvs.len() != corners {
        return None;
    }
    let weld = weld_corners(positions, normals, uvs);

    // Triangles with two corners at one position sit out and copy a neighbour's frame at the end.
    let eq = |a: u32, b: u32| positions[a as usize] == positions[b as usize];
    let (good, degenerate): (Vec<usize>, Vec<usize>) = (0..corners / 3).partition(|&t| {
        let i = &weld[t * 3..t * 3 + 3];
        !(eq(i[0], i[1]) || eq(i[0], i[2]) || eq(i[1], i[2]))
    });
    let list: Vec<[u32; 3]> =
        good.iter().map(|&t| [weld[t * 3], weld[t * 3 + 1], weld[t * 3 + 2]]).collect();
    let mut tris: Vec<Tri> = list.iter().map(|&i| first_order(i, positions, uvs)).collect();
    build_neighbours(&mut tris, &list);
    let groups = build_groups(&mut tris, &list);

    let mut out = vec![[1.0, 0.0, 0.0, -1.0]; corners];
    let threshold = f64::from((180.0f32 * std::f32::consts::PI) / 180.0).cos() as f32;
    for (gi, g) in groups.iter().enumerate() {
        let n = normals[g.vertex as usize];
        let projected: Vec<(V3, V3)> = g
            .faces
            .iter()
            .map(|&f| (project(n, tris[f as usize].s), project(n, tris[f as usize].t)))
            .collect();
        let mut done: Vec<(Vec<u32>, V3)> = Vec::new();
        for (k, &f) in g.faces.iter().enumerate() {
            let tri = &tris[f as usize];
            let mut members: Vec<u32> = g
                .faces
                .iter()
                .enumerate()
                .filter(|&(j, &t)| {
                    tri.group_with_any
                        || tris[t as usize].group_with_any
                        || t == f
                        || (dot(projected[k].0, projected[j].0) > threshold
                            && dot(projected[k].1, projected[j].1) > threshold)
                })
                .map(|(_, &t)| t)
                .collect();
            members.sort_unstable();
            let tangent = match done.iter().find(|(m, _)| *m == members) {
                Some((_, t)) => *t,
                None => {
                    let t = eval_tangent(&members, &list, &tris, positions, n, g.vertex);
                    done.push((members, t));
                    t
                }
            };
            for corner in 0..3 {
                if tri.group[corner] == gi as u32 {
                    let sign = if g.orient { 1.0 } else { -1.0 };
                    out[good[f as usize] * 3 + corner] = [tangent[0], tangent[1], tangent[2], sign];
                    break;
                }
            }
        }
    }

    if !degenerate.is_empty() {
        let mut first: HashMap<u32, usize> = HashMap::new();
        for (t, i) in list.iter().enumerate() {
            for (corner, &v) in i.iter().enumerate() {
                first.entry(v).or_insert(good[t] * 3 + corner);
            }
        }
        for c in degenerate.iter().flat_map(|&t| t * 3..t * 3 + 3) {
            if let Some(&src) = first.get(&weld[c]) {
                out[c] = out[src];
            }
        }
    }
    Some(out)
}

/// The unit directions of `+u` and `+v` on one triangle, and whether its UVs keep its winding.
fn first_order(i: [u32; 3], positions: &[V3], uvs: &[[f32; 2]]) -> Tri {
    let [p1, p2, p3] = i.map(|k| positions[k as usize]);
    let [t1, t2, t3] = i.map(|k| uvs[k as usize]);
    let (t21x, t21y) = (t2[0] - t1[0], t2[1] - t1[1]);
    let (t31x, t31y) = (t3[0] - t1[0], t3[1] - t1[1]);
    let (d1, d2) = (sub(p2, p1), sub(p3, p1));
    let area2 = t21x * t31y - t21y * t31x;
    let vs = sub(scale(t31y, d1), scale(t21y, d2));
    let vt = add(scale(-t31x, d1), scale(t21x, d2));
    let mut tri = Tri {
        neighbours: [NONE; 3],
        group: [NONE; 3],
        s: [0.0; 3],
        t: [0.0; 3],
        orient: area2 > 0.0,
        group_with_any: true,
    };
    if not_zero(area2) {
        let (ls, lt) = (length(vs), length(vt));
        let sign = if tri.orient { 1.0 } else { -1.0 };
        if not_zero(ls) {
            tri.s = scale(sign / ls, vs);
        }
        if not_zero(lt) {
            tri.t = scale(sign / lt, vt);
        }
        if not_zero(ls / area2.abs()) && not_zero(lt / area2.abs()) {
            tri.group_with_any = false;
        }
    }
    tri
}

/// Give corners with the same position, normal and UV one shared number.
fn weld_corners(positions: &[V3], normals: &[V3], uvs: &[[f32; 2]]) -> Vec<u32> {
    const CELLS: usize = 2048;
    let (mut lo, mut hi) = (positions[0], positions[0]);
    for p in positions {
        for k in 0..3 {
            if lo[k] > p[k] {
                lo[k] = p[k];
            } else if hi[k] < p[k] {
                hi[k] = p[k];
            }
        }
    }
    let axis = widest(sub(hi, lo));
    let mut cells: Vec<Vec<(V3, u32)>> = vec![Vec::new(); CELLS];
    for (c, &p) in positions.iter().enumerate() {
        // A NaN or a negative number becomes 0, as in the C code's clamp.
        let cell = CELLS as f32 * ((p[axis] - lo[axis]) / (hi[axis] - lo[axis]));
        cells[(cell as usize).min(CELLS - 1)].push((p, c as u32));
    }
    let mut weld: Vec<u32> = (0..positions.len() as u32).collect();
    let same = |a: u32, b: u32| {
        let (a, b) = (a as usize, b as usize);
        positions[a] == positions[b] && normals[a] == normals[b] && uvs[a] == uvs[b]
    };
    for cell in &mut cells {
        if cell.len() > 1 {
            merge(cell, &mut weld, &same);
        }
    }
    weld
}

/// The axis the C code splits along.
fn widest(d: V3) -> usize {
    if d[1] > d[0] && d[1] > d[2] {
        1
    } else if d[2] > d[0] {
        2
    } else {
        0
    }
}

fn merge(v: &mut [(V3, u32)], weld: &mut [u32], same: &dyn Fn(u32, u32) -> bool) {
    let (mut lo, mut hi) = (v[0].0, v[0].0);
    for (p, _) in v.iter() {
        for k in 0..3 {
            if lo[k] > p[k] {
                lo[k] = p[k];
            }
            if hi[k] < p[k] {
                hi[k] = p[k];
            }
        }
    }
    let axis = widest(sub(hi, lo));
    let mid = 0.5 * (hi[axis] + lo[axis]);
    if !mid.is_finite() {
        return;
    }
    if mid >= hi[axis] || mid <= lo[axis] {
        for i in 0..v.len() {
            let found = v[..i].iter().find(|o| same(weld[v[i].1 as usize], weld[o.1 as usize]));
            if let Some(o) = found {
                weld[v[i].1 as usize] = weld[o.1 as usize];
            }
        }
        return;
    }
    let (mut l, mut r) = (0, v.len() - 1);
    while l < r {
        while l < r && v[l].0[axis] < mid {
            l += 1;
        }
        while l < r && v[r].0[axis] >= mid {
            r -= 1;
        }
        if l < r {
            v.swap(l, r);
            l += 1;
            r -= 1;
        }
    }
    let split = if l == r && v[l].0[axis] < mid { l + 1 } else { l };
    let (left, right) = v.split_at_mut(split);
    if left.len() > 1 {
        merge(left, weld, same);
    }
    if right.len() > 1 {
        merge(right, weld, same);
    }
}

/// `[lower vertex, higher vertex, triangle]`
type Edge = [u32; 3];

const SORT_SEED: u32 = 39_871_946;

fn sort_edges(e: &mut [Edge], channel: usize, mut seed: u32) {
    if e.len() < 2 {
        return;
    }
    if e.len() == 2 {
        if e[0][channel] > e[1][channel] {
            e.swap(0, 1);
        }
        return;
    }
    seed = seed.wrapping_add(seed.rotate_left(seed & 31)).wrapping_add(3);
    let pivot = e[seed as usize % e.len()][channel];
    let (mut l, mut r) = (0isize, e.len() as isize - 1);
    while l <= r {
        while e[l as usize][channel] < pivot {
            l += 1;
        }
        while e[r as usize][channel] > pivot {
            r -= 1;
        }
        if l <= r {
            e.swap(l as usize, r as usize);
            l += 1;
            r -= 1;
        }
    }
    sort_edges(&mut e[..(r + 1) as usize], channel, seed);
    sort_edges(&mut e[l as usize..], channel, seed);
}

/// Pair up triangles that run along one welded edge in opposite directions.
fn build_neighbours(tris: &mut [Tri], list: &[[u32; 3]]) {
    let mut edges: Vec<Edge> = Vec::with_capacity(list.len() * 3);
    for (f, i) in list.iter().enumerate() {
        for k in 0..3 {
            let (a, b) = (i[k], i[(k + 1) % 3]);
            edges.push([a.min(b), a.max(b), f as u32]);
        }
    }
    sort_edges(&mut edges, 0, SORT_SEED);
    // As in the C code, the last run of each pass stays unsorted.
    for channel in [1, 2] {
        let mut start = 0;
        for i in 1..edges.len() {
            if edges[start][..channel] != edges[i][..channel] {
                sort_edges(&mut edges[start..i], channel, SORT_SEED);
                start = i;
            }
        }
    }
    // Which edge of triangle `f` this is, and the vertex it starts from.
    let locate = |[a, b, f]: Edge| {
        let i = list[f as usize];
        let on = |v: u32| v == a || v == b;
        let k = if !on(i[0]) { 1 } else if on(i[1]) { 0 } else { 2 };
        (k, i[k])
    };
    for i in 0..edges.len() {
        let (a, f) = (edges[i], edges[i][2] as usize);
        let (ka, start) = locate(a);
        if tris[f].neighbours[ka] != NONE {
            continue;
        }
        for &b in edges[i + 1..].iter().take_while(|b| b[..2] == a[..2]) {
            let (kb, other) = locate(b);
            let t = b[2] as usize;
            if other != start && tris[t].neighbours[kb] == NONE {
                tris[f].neighbours[ka] = t as u32;
                tris[t].neighbours[kb] = f as u32;
                break;
            }
        }
    }
}

fn build_groups(tris: &mut [Tri], list: &[[u32; 3]]) -> Vec<Group> {
    let mut groups: Vec<Group> = Vec::new();
    let mut stack: Vec<u32> = Vec::new();
    for f in 0..tris.len() {
        for corner in 0..3 {
            if tris[f].group_with_any || tris[f].group[corner] != NONE {
                continue;
            }
            let id = groups.len() as u32;
            let mut g = Group { vertex: list[f][corner], orient: tris[f].orient, faces: vec![f as u32] };
            tris[f].group[corner] = id;
            stack.extend(around(&tris[f], corner));
            while let Some(t) = stack.pop() {
                let Some(k) = list[t as usize].iter().position(|&v| v == g.vertex) else { continue };
                let tri = &mut tris[t as usize];
                if tri.group[k] != NONE {
                    continue;
                }
                // The first group to reach a triangle with no usable UVs decides its orientation.
                if tri.group_with_any && tri.group == [NONE; 3] {
                    tri.orient = g.orient;
                }
                if tri.orient != g.orient {
                    continue;
                }
                tri.group[k] = id;
                g.faces.push(t);
                stack.extend(around(&tris[t as usize], k));
            }
            groups.push(g);
        }
    }
    groups
}

/// The neighbours across the two edges that meet at `corner`.
fn around(tri: &Tri, corner: usize) -> impl Iterator<Item = u32> {
    [tri.neighbours[(corner + 2) % 3], tri.neighbours[corner]].into_iter().filter(|&t| t != NONE)
}

/// Average `+u` over `faces` at welded vertex `v`, weighted by the corner angle.
fn eval_tangent(faces: &[u32], list: &[[u32; 3]], tris: &[Tri], positions: &[V3], n: V3, v: u32) -> V3 {
    let mut sum = [0.0f32; 3];
    for &f in faces {
        let (tri, i) = (&tris[f as usize], list[f as usize]);
        let Some(k) = i.iter().position(|&x| x == v) else { continue };
        if tri.group_with_any {
            continue;
        }
        let p = |c: usize| positions[i[c % 3] as usize];
        let v1 = project(n, sub(p(k + 2), p(k)));
        let v2 = project(n, sub(p(k + 1), p(k)));
        let cos = dot(v1, v2).clamp(-1.0, 1.0);
        let angle = f64::from(cos).acos() as f32;
        sum = add(sum, scale(angle, project(n, tri.s)));
    }
    normalize_if_not_zero(sum)
}
