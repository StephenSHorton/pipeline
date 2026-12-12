//! Bakes of small made-up meshes.

use super::glb::Glb;
use super::*;
use serde_json::{json, Value};

/// A one-mesh GLB from per-vertex arrays.
#[derive(Clone, Default)]
struct Maker {
    p: Vec<[f32; 3]>,
    n: Vec<[f32; 3]>,
    uv: Vec<[f32; 2]>,
    faces: Vec<[u16; 3]>,
    png: Option<Vec<u8>>,
    node: Value,
    pbr: Value,
}

impl Maker {
    fn glb(&self) -> Vec<u8> {
        let mut bin: Vec<u8> = Vec::new();
        let (mut views, mut accessors, mut attrs) = (Vec::new(), Vec::new(), json!({}));
        let mut add = |name: &str, kind: &str, floats: Vec<f32>, n: usize| {
            if !floats.is_empty() {
                views.push(json!({"buffer": 0, "byteOffset": bin.len(), "byteLength": floats.len() * 4}));
                accessors.push(json!({"bufferView": views.len() - 1, "componentType": 5126, "count": n, "type": kind}));
                attrs[name] = json!(accessors.len() - 1);
                bin.extend(floats.iter().flat_map(|x| x.to_le_bytes()));
            }
        };
        add("POSITION", "VEC3", self.p.concat(), self.p.len());
        add("NORMAL", "VEC3", self.n.concat(), self.n.len());
        add("TEXCOORD_0", "VEC2", self.uv.concat(), self.uv.len());
        views.push(json!({"buffer": 0, "byteOffset": bin.len(), "byteLength": self.faces.len() * 6}));
        accessors.push(json!({"bufferView": views.len() - 1, "componentType": 5123, "count": self.faces.len() * 3, "type": "SCALAR"}));
        bin.extend(self.faces.iter().flatten().flat_map(|x| x.to_le_bytes()));
        let mut doc = json!({"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}],
            "meshes": [{"primitives": [{"attributes": attrs, "indices": accessors.len() - 1, "material": 0}]}]});
        let mut pbr = if self.pbr.is_null() { json!({}) } else { self.pbr.clone() };
        if let Some(png) = &self.png {
            views.push(json!({"buffer": 0, "byteOffset": bin.len(), "byteLength": png.len()}));
            bin.extend(png);
            doc["images"] = json!([{"bufferView": views.len() - 1, "mimeType": "image/png"}]);
            doc["textures"] = json!([{"source": 0}]);
            pbr["baseColorTexture"] = json!({"index": 0});
        }
        let mut node = if self.node.is_null() { json!({}) } else { self.node.clone() };
        node["mesh"] = json!(0);
        doc["nodes"] = json!([node]);
        doc["materials"] = json!([{"name": "m", "pbrMetallicRoughness": pbr}]);
        bin.resize(bin.len().div_ceil(4) * 4, 0);
        doc["buffers"] = json!([{"byteLength": bin.len()}]);
        doc["bufferViews"] = json!(views);
        doc["accessors"] = json!(accessors);
        let mut text = doc.to_string().into_bytes();
        text.resize(text.len().div_ceil(4) * 4, b' ');
        let mut out = b"glTF".to_vec();
        for x in [2, (28 + text.len() + bin.len()) as u32, text.len() as u32, 0x4E4F_534A] {
            out.extend(x.to_le_bytes());
        }
        out.extend(&text);
        out.extend((bin.len() as u32).to_le_bytes());
        out.extend(0x004E_4942u32.to_le_bytes());
        out.extend(&bin);
        out
    }
}

/// A unit square facing +Z, u along +X, the image's top at +Y.
fn square() -> Maker {
    Maker {
        p: vec![[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 0.0], [0.0, 1.0, 0.0]],
        n: vec![[0.0, 0.0, 1.0]; 4],
        uv: vec![[0.1, 0.9], [0.9, 0.9], [0.9, 0.1], [0.1, 0.1]],
        faces: vec![[0, 1, 2], [0, 2, 3]],
        ..Maker::default()
    }
}

/// A big dense plane through the square's middle, `rise` up per unit of x and y.
fn slope(rise: [f32; 2]) -> Maker {
    let z = |x: f32, y: f32| [x, y, (x - 0.5) * rise[0] + (y - 0.5) * rise[1]];
    Maker {
        p: vec![z(-1.0, -1.0), z(2.0, -1.0), z(2.0, 2.0), z(-1.0, 2.0)],
        faces: vec![[0, 1, 2], [0, 2, 3]],
        ..Maker::default()
    }
}

fn quick() -> BakeOptions {
    BakeOptions { size: 32, ray: 0.5, ao_rays: 8, ..BakeOptions::default() }
}

fn pixel(png: &[u8], x: usize, y: usize) -> [u8; 3] {
    let i = super::png::decode(png).unwrap();
    let o = (y * i.width + x) * 4;
    [i.rgba[o], i.rgba[o + 1], i.rgba[o + 2]]
}

fn near(a: [f64; 3], b: [f64; 3], deg: f64) {
    assert!(degrees(normalized(a).unwrap(), normalized(b).unwrap()) < deg, "{a:?} is not {b:?}");
}

#[test]
fn green_is_up_the_image_and_relief_blends_towards_the_facet() {
    // Falls away towards +Y, so its normal leans to +Y, which is up the image.
    let dense = slope([0.0, -0.5]).glb();
    for relief in [0.0, 0.5, 1.0] {
        let out = bake(&square().glb(), &dense, &BakeOptions { relief, ..quick() }).unwrap();
        let full = normalized([0.0, 0.5, 1.0]).unwrap();
        near(decode(pixel(&out.normal_png, 16, 16)), [0.0, full[1] * relief, full[2] * relief + 1.0 - relief], 0.5);
        near(decode(pixel(&out.normal_full_png, 16, 16)), full, 0.5);
        assert!(pixel(&out.normal_full_png, 16, 16)[1] > 170);
        assert_eq!(out.report.centre.hit, out.report.centre.texels);
    }
}

#[test]
fn shipped_frame_decodes_to_the_dense_normal_even_when_uvs_are_mirrored() {
    let dense = slope([0.3, -0.5]).glb();
    for mirrored in [false, true] {
        let mut low = square();
        if mirrored {
            low.uv.iter_mut().for_each(|t| t[0] = 1.0 - t[0]);
        }
        let out = bake(&low.glb(), &dense, &BakeOptions { relief: 1.0, ..quick() }).unwrap();
        // Read the frame back out of the written file, not from the bake.
        let shipped = shipped(&out.glb);
        let (t, n) = (shipped.1[0], [0.0, 0.0, 1.0]);
        let (tv, nv) = (Vec3::new(t[0].into(), t[1].into(), t[2].into()), Vec3::from_array(n));
        let b = nv.cross(tv) * f64::from(t[3]);
        assert!(b.y > 0.99, "the bitangent must point up the image");
        assert_eq!(tv.x > 0.0, !mirrored);
        let m = decode(pixel(&out.normal_png, 16, 16));
        near((tv * m[0] + b * m[1] + nv * m[2]).to_array(), [-0.3, 0.5, 1.0], 0.5);
    }
}

/// The JSON and the TANGENT values of a written file.
fn shipped(glb: &[u8]) -> (Value, Vec<[f32; 4]>) {
    let len = u32::from_le_bytes(glb[12..16].try_into().unwrap()) as usize;
    let doc: Value = serde_json::from_slice(&glb[20..20 + len]).unwrap();
    let t = bytes_of(glb, &doc, &doc["meshes"][0]["primitives"][0]["attributes"]["TANGENT"]);
    let f: Vec<f32> = t.chunks_exact(4).map(|b| f32::from_le_bytes(b.try_into().unwrap())).collect();
    (doc, f.chunks_exact(4).map(|c| [c[0], c[1], c[2], c[3]]).collect())
}

fn bytes_of(glb: &[u8], doc: &Value, accessor: &Value) -> Vec<u8> {
    let v = &doc["bufferViews"][doc["accessors"][accessor.as_u64().unwrap() as usize]["bufferView"].as_u64().unwrap() as usize];
    let start = 28 + u32::from_le_bytes(glb[12..16].try_into().unwrap()) as usize + v["byteOffset"].as_u64().unwrap() as usize;
    glb[start..start + v["byteLength"].as_u64().unwrap() as usize].to_vec()
}

#[test]
fn the_cut_ships_byte_for_byte_with_every_map_and_nearest_filtering() {
    let mut low = square();
    // Not unit length and not what the geometry would give: both must survive.
    low.n = vec![[0.1, 0.0, 0.9], [-0.2, 0.1, 1.1], [0.0, 0.0, 1.0], [0.0, -0.3, 0.8]];
    let input = low.glb();
    let mut dense = slope([0.1, 0.1]);
    dense.uv = vec![[0.5, 0.5]; 4];
    dense.png = Some(encode_png_rgb(1, 1, &[201, 100, 55]));
    dense.pbr = json!({"roughnessFactor": 0.7, "metallicFactor": 0.25});
    let out = bake(&input, &dense.glb(), &quick()).unwrap();
    let (a, (b, tangents)) = (Glb::parse(&input).unwrap().json_for_tests(), shipped(&out.glb));
    let (pa, pb) = (&a["meshes"][0]["primitives"][0], &b["meshes"][0]["primitives"][0]);
    for k in ["POSITION", "NORMAL", "TEXCOORD_0"] {
        assert_eq!(bytes_of(&input, &a, &pa["attributes"][k]), bytes_of(&out.glb, &b, &pb["attributes"][k]), "{k}");
    }
    assert_eq!(bytes_of(&input, &a, &pa["indices"]), bytes_of(&out.glb, &b, &pb["indices"]));
    assert_eq!(tangents.len(), 4);
    let m = &b["materials"][0];
    assert!(m["normalTexture"]["scale"].is_null());
    for slot in [&m["normalTexture"], &m["occlusionTexture"], &m["pbrMetallicRoughness"]["baseColorTexture"]] {
        let s = b["textures"][slot["index"].as_u64().unwrap() as usize]["sampler"].as_u64().unwrap() as usize;
        assert_eq!((&b["samplers"][s]["magFilter"], &b["samplers"][s]["minFilter"]), (&json!(9728), &json!(9728)));
    }
    // The source's own values, and colour cut to 5 bits by dropping the low ones.
    assert_eq!(m["pbrMetallicRoughness"]["roughnessFactor"], json!(0.7));
    assert_eq!(m["pbrMetallicRoughness"]["metallicFactor"], json!(0.25));
    let color = out.base_color_png.unwrap();
    assert_eq!(pixel(&color, 16, 16), [200, 96, 48]);
    // Padding reaches the corner of the image.
    assert_eq!(pixel(&color, 0, 0), [200, 96, 48]);
    let given = bake(&input, &dense.glb(), &BakeOptions { metallic: Some(0.0), color_bits: 8, ..quick() }).unwrap();
    assert_eq!((given.report.metallic, given.report.metallic_from), (0.0, "--metallic"));
    assert_eq!(pixel(&given.base_color_png.unwrap(), 16, 16), [201, 100, 55]);
}

#[test]
fn a_vertex_is_repeated_only_when_its_corners_need_different_tangents() {
    // Two triangles that share an edge and its UVs, but the second one's UVs are folded back.
    let mut low = square();
    low.uv = vec![[0.1, 0.9], [0.9, 0.9], [0.9, 0.1], [0.8, 0.9]];
    let cut = LowCut::read(&low.glb()).unwrap();
    assert_eq!(cut.vertices_split, 2);
    for (k, c) in cut.corners.iter().enumerate() {
        let v = usize::from(low.faces[k / 3][k % 3]);
        assert_eq!((c.p, c.n, c.uv), (low.p[v], low.n[v], low.uv[v]));
    }
    assert_eq!(LowCut::read(&square().glb()).unwrap().vertices_split, 0);
}

#[test]
fn painted_dense_mesh_is_welded_so_uv_seams_do_not_crease() {
    // A ridge along x = 0.5, its two sides cut apart at a UV seam.
    let mut dense = Maker {
        p: vec![[-1.0, -1.0, -0.3], [0.5, -1.0, 0.0], [0.5, 2.0, 0.0], [-1.0, 2.0, -0.3], [0.5, -1.0, 0.0], [2.0, -1.0, -0.3], [2.0, 2.0, -0.3], [0.5, 2.0, 0.0]],
        uv: vec![[0.0, 0.0], [0.4, 0.0], [0.4, 1.0], [0.0, 1.0], [0.6, 0.0], [1.0, 0.0], [1.0, 1.0], [0.6, 1.0]],
        faces: vec![[0, 1, 2], [0, 2, 3], [4, 5, 6], [4, 6, 7]],
        ..Maker::default()
    };
    // Left of the seam red, right of it blue.
    let row: Vec<u8> = (0..10).flat_map(|x| if x < 5 { [248, 0, 0] } else { [0, 0, 248] }).collect();
    dense.png = Some(encode_png_rgb(10, 1, &row));
    let out = bake(&square().glb(), &dense.glb(), &BakeOptions { relief: 1.0, ..quick() }).unwrap();
    assert_eq!((out.report.dense_vertices_read, out.report.dense_vertices_welded), (8, 6));
    // Smooth over the ridge, sharp in colour.
    near(decode(pixel(&out.normal_png, 15, 16)), [0.0, 0.0, 1.0], 2.0);
    let color = out.base_color_png.unwrap();
    assert_eq!((pixel(&color, 15, 16), pixel(&color, 16, 16)), ([248, 0, 0], [0, 0, 248]));
}

#[test]
fn rays_that_miss_fall_back_and_are_counted() {
    let mut dense = slope([0.0, 0.0]);
    dense.p.iter_mut().for_each(|p| p[2] = -0.2);
    let short = bake(&square().glb(), &dense.glb(), &BakeOptions { ray: 0.1, ..quick() }).unwrap().report;
    assert_eq!((short.centre.hit, short.centre.fell_back_no_hit), (0, short.centre.texels));
    // A second layer 0.4 above: the outermost hit is far past the nearest surface, the closest is not.
    let n = dense.p.len() as u16;
    dense.p.extend(dense.p.clone().iter().map(|p| [p[0], p[1], 0.4]));
    dense.faces.extend(dense.faces.clone().iter().map(|f| f.map(|i| i + n)));
    let both = |layer| bake(&square().glb(), &dense.glb(), &BakeOptions { far: Some(0.1), layer, ..quick() }).unwrap().report.centre;
    let outer = both(Layer::Outermost);
    assert_eq!((outer.hit, outer.far, outer.all_samples_guessed), (outer.texels, outer.texels, outer.texels));
    let closest = both(Layer::Closest);
    assert_eq!((closest.hit, closest.far, closest.all_samples_guessed), (closest.texels, 0, 0));
    // Turned over, the same sheets face away and leave the cut's own normal.
    dense.faces.iter_mut().for_each(|f| f.swap(0, 1));
    let back = bake(&square().glb(), &dense.glb(), &quick()).unwrap();
    assert_eq!(back.report.centre.fell_back_facing_away, back.report.centre.texels);
    assert_eq!(back.report.centre.no_relief, back.report.centre.texels);
    assert_eq!(pixel(&back.normal_full_png, 16, 16), [128, 128, 255]);
}

#[test]
fn a_stray_fleck_cannot_fill_a_texel() {
    // 8 source pixels per texel side, all white but one in the middle of a texel.
    let mut low = square();
    low.uv = vec![[0.0, 1.0], [1.0, 1.0], [1.0, 0.0], [0.0, 0.0]];
    let mut dense = square();
    dense.uv = low.uv.clone();
    let mut paint = vec![248u8; 128 * 128 * 3];
    paint[(68 * 128 + 68) * 3 + 1] = 0;
    dense.png = Some(encode_png_rgb(128, 128, &paint));
    let run = |color_pick| {
        let o = BakeOptions { size: 16, samples: 8, color_pick, color_bits: 8, ..quick() };
        pixel(&bake(&low.glb(), &dense.glb(), &o).unwrap().base_color_png.unwrap(), 8, 8)
    };
    assert_eq!(run(ColorPick::Middle), [248, 0, 248]);
    assert!(run(ColorPick::Average)[1] > 240);
    assert_eq!(run(ColorPick::Typical), [248; 3]);
    assert!(bake(&low.glb(), &dense.glb(), &BakeOptions { samples: 9, ..quick() }).is_err());
}

#[test]
fn occlusion_darkens_beside_a_wall_only() {
    let mut dense = slope([0.0, 0.0]);
    let open = bake(&square().glb(), &dense.glb(), &quick()).unwrap();
    assert_eq!(pixel(&open.ao_png, 16, 16), [255; 3]);
    let n = dense.p.len() as u16;
    dense.p.extend([[1.05, -1.0, 0.0], [1.05, 2.0, 0.0], [1.05, 2.0, 3.0], [1.05, -1.0, 3.0]]);
    dense.faces.extend([[n, n + 1, n + 2], [n, n + 2, n + 3]]);
    let o = BakeOptions { ray: 0.02, ao_rays: 256, ao_radius: Some(1.0), ..quick() };
    let out = bake(&square().glb(), &dense.glb(), &o).unwrap();
    let (beside, away) = (pixel(&out.ao_png, 27, 16)[0], pixel(&out.ao_png, 4, 16)[0]);
    assert!(beside < 170 && away > 235, "{beside} {away}");
}

#[test]
fn sharing_edge_texels_shrinks_the_worst_dots() {
    // A flat-shaded fold along the square's diagonal; both sides stay together in the atlas.
    let s = square();
    let lift = |p: [f32; 3]| [p[0], p[1], if p[0] == p[1] { 0.0 } else { -0.2 }];
    let mut low = Maker::default();
    for f in &s.faces {
        let c = f.map(|i| lift(s.p[usize::from(i)]));
        let v = c.map(|q| Vec3::from_array(q.map(f64::from)));
        let n = (v[1] - v[0]).cross(v[2] - v[0]).normalized().to_array().map(|x| x as f32);
        for (k, &i) in f.iter().enumerate() {
            low.faces.resize(low.p.len() / 3 + 1, [0; 3]);
            let at = low.p.len();
            low.faces[at / 3][k] = at as u16;
            low.p.push(c[k]);
            low.n.push(n);
            low.uv.push(s.uv[usize::from(i)]);
        }
    }
    let dense = slope([0.0, 0.0]).glb();
    let run = |edge| bake(&low.glb(), &dense, &BakeOptions { relief: 1.0, edge, ..quick() }).unwrap().report.edges;
    let (own, share) = (run(EdgeTexels::Own), run(EdgeTexels::Share));
    assert!(own.reads_neighbour > 0.01 && (own.reads_neighbour - share.reads_neighbour).abs() < 1e-12);
    assert!(own.full_over_20 > 0.01 && share.full_over_20 == 0.0 && share.full_rms < own.full_rms, "{own:?} {share:?}");
}

#[test]
fn a_smooth_cut_decodes_right_in_a_mikktspace_shader() {
    let mut low = square();
    low.n = vec![[-0.6, -0.6, 0.5], [0.6, -0.6, 0.5], [0.6, 0.6, 0.5], [-0.6, 0.6, 0.5]];
    low.n.iter_mut().for_each(|n| *n = Vec3::from_array(n.map(f64::from)).normalized().to_array().map(|x| x as f32));
    let out = bake(&low.glb(), &slope([0.2, -0.3]).glb(), &BakeOptions { relief: 1.0, ..quick() }).unwrap();
    let cut = LowCut::read(&low.glb()).unwrap();
    let mut seen = 0;
    for (at, readers) in Coverage::build(&cut, 32).texels.iter().enumerate() {
        let Some((tri, w)) = readers.iter().find_map(|r| Some((r.tri as usize * 3, r.centre?))) else { continue };
        let mix = |g: &dyn Fn(&glb::Corner) -> f32| -> f64 { (0..3).map(|i| f64::from(g(&cut.corners[tri + i])) * w[i]).sum() };
        let n = Vec3::new(mix(&|c| c.n[0]), mix(&|c| c.n[1]), mix(&|c| c.n[2]));
        let t = Vec3::new(mix(&|c| c.t[0]), mix(&|c| c.t[1]), mix(&|c| c.t[2]));
        let m = decode(pixel(&out.normal_png, at % 32, at / 32));
        let b = n.cross(t) * f64::from(cut.corners[tri].t[3]);
        near((t * m[0] + b * m[1] + n * m[2]).to_array(), [-0.2, 0.3, 1.0], 1.5);
        seen += 1;
    }
    assert!(seen > 500);
}

#[test]
fn unusable_inputs_are_refused_not_guessed() {
    let dense = slope([0.0, 0.0]).glb();
    let why = |m: Maker, o: BakeOptions| bake(&m.glb(), &dense, &o).err().unwrap();
    assert!(why(Maker { n: vec![], ..square() }, quick()).contains("NORMAL"));
    assert!(why(Maker { uv: vec![], ..square() }, quick()).contains("TEXCOORD_0"));
    assert!(why(Maker { node: json!({"translation": [0.0, 1.0, 0.0]}), ..square() }, quick()).contains("transform"));
    assert!(why(square(), BakeOptions { relief: 1.5, ..quick() }).contains("--relief"));
    assert!(why(square(), BakeOptions { color_bits: 0, ..quick() }).contains("--colour-bits"));
    assert!(bake(b"nope", &dense, &quick()).is_err());
    let whole = square().glb();
    for cut in (0..whole.len()).step_by(7) {
        assert!(bake(&whole[..cut], &dense, &quick()).is_err());
    }
}

/// Output of the MikkTSpace C library (built with `-ffp-contract=off`) on a mesh full of awkward cases:
/// repeated corners, two vertices in one place, mirrored and empty UV triangles, edges with many faces.
#[test]
fn mikktspace_port_matches_the_c_library_bit_for_bit() {
    const FACES: [[usize; 3]; 16] = [[2, 2, 4], [6, 2, 6], [5, 1, 3], [7, 7, 5], [0, 6, 2], [7, 8, 3], [8, 6,
2], [7, 3, 0], [5, 7, 5], [3, 8, 4], [3, 1, 1], [6, 7, 2], [5, 7, 1], [2, 4, 5], [3, 3, 1], [5, 8, 1]];
    // Position, normal and UV of each vertex, as bits.
    const VERTICES: [[u32; 8]; 9] = [[0x40000000, 0xc0000000, 0xc0000000, 0x00000000, 0xbf64f92e, 0x3ee4f92e,
0x00000000, 0x3f400000], [0xbf800000, 0xc0000000, 0x40000000, 0x3ed105eb, 0x3f5105eb, 0x3ed105eb, 0x3f000000,
0x00000000], [0x40000000, 0x00000000, 0xc0000000, 0xbf13cd3a, 0xbf13cd3a, 0x3f13cd3a, 0x3e800000, 0x3f400000],
[0xc0000000, 0xbf800000, 0x00000000, 0x3ed105eb, 0x3ed105eb, 0x3f5105eb, 0x3f000000, 0x3e800000], [0x3f800000,
0x00000000, 0xbf800000, 0xbeaaaaab, 0x3f2aaaab, 0xbf2aaaab, 0x3e800000, 0x00000000], [0xc0000000, 0x3f800000,
0x3f800000, 0xbf13cd3a, 0x3f13cd3a, 0x3f13cd3a, 0x3f400000, 0x3f400000], [0xc0000000, 0xc0000000, 0x00000000,
0xbed105eb, 0xbf5105eb, 0xbed105eb, 0x3f000000, 0x3f800000], [0xbf800000, 0x40000000, 0x00000000, 0xbf2aaaab,
0x3f2aaaab, 0x3eaaaaab, 0x3f800000, 0x3e800000], [0xbf800000, 0x40000000, 0x00000000, 0x00000000, 0xbf800000,
0x00000000, 0x3f400000, 0x3f400000]];
    const EXPECTED: [[u32; 4]; 48] = [[0xbf0540a6, 0x3f4e17ad, 0x3e91ae0c, 0xbf800000], [0xbf0540a6,
0x3f4e17ad, 0x3e91ae0c, 0xbf800000], [0xbf69c12e, 0xbecf0a2f, 0x3d55b7eb, 0x3f800000], [0xbf5d202b, 0x3e4da339,
0x3eec9d21, 0xbf800000], [0xbf0540a6, 0x3f4e17ad, 0x3e91ae0c, 0xbf800000], [0xbf5d202b, 0x3e4da339, 0x3eec9d21,
0xbf800000], [0x3efd654b, 0x3f4f52e0, 0xbea14075, 0xbf800000], [0xbd800884, 0x3ef13d4c, 0xbf613c20,
0xbf800000], [0x339a21e6, 0xbf64f92d, 0x3ee4f934, 0xbf800000], [0x3f28a2f7, 0x3f3c79e6, 0xbe1eb77d,
0xbf800000], [0x3f28a2f7, 0x3f3c79e6, 0xbe1eb77d, 0xbf800000], [0x3efd654b, 0x3f4f52e0, 0xbea14075,
0xbf800000], [0x00000000, 0x3ee4f931, 0x3f64f92d, 0xbf800000], [0xbf5d202b, 0x3e4da339, 0x3eec9d21,
0xbf800000], [0xbf0540a6, 0x3f4e17ad, 0x3e91ae0c, 0xbf800000], [0x3f28a2f7, 0x3f3c79e6, 0xbe1eb77d,
0xbf800000], [0xbf55013f, 0x00000000, 0x3f0e00d5, 0x3f800000], [0x339a21e6, 0xbf64f92d, 0x3ee4f934,
0xbf800000], [0xbf55013f, 0x00000000, 0x3f0e00d5, 0x3f800000], [0xbf639590, 0x3e820c53, 0x3ec3127c,
0x3f800000], [0xbf08d678, 0x3f4d41b3, 0x3e88d678, 0x3f800000], [0x3f28a2f7, 0x3f3c79e6, 0xbe1eb77d,
0xbf800000], [0x3dfc1767, 0x3f5c9478, 0xbefc1765, 0xbf800000], [0x3f18fd41, 0x3eb7964f, 0x3f37964d,
0xbf800000], [0x3efd654b, 0x3f4f52e0, 0xbea14075, 0xbf800000], [0x3f28a2f7, 0x3f3c79e6, 0xbe1eb77d,
0xbf800000], [0x3efd654b, 0x3f4f52e0, 0xbea14075, 0xbf800000], [0xbf30c9b4, 0xbee4c8cb, 0x3f11970c,
0x3f800000], [0xbf762670, 0x00000000, 0x3e8ca840, 0x3f800000], [0xbf69c12e, 0xbecf0a2f, 0x3d55b7eb,
0x3f800000], [0x339a21e6, 0xbf64f92d, 0x3ee4f934, 0xbf800000], [0xbd800884, 0x3ef13d4c, 0xbf613c20,
0xbf800000], [0xbd800884, 0x3ef13d4c, 0xbf613c20, 0xbf800000], [0xbf5d202b, 0x3e4da339, 0x3eec9d21,
0xbf800000], [0xbf134afc, 0xbf3e9d46, 0x3ead4925, 0xbf800000], [0xbf0540a6, 0x3f4e17ad, 0x3e91ae0c,
0xbf800000], [0x3efd654b, 0x3f4f52e0, 0xbea14075, 0xbf800000], [0x3eb65413, 0x3f2d818e, 0xbf24af08,
0xbf800000], [0xbd800884, 0x3ef13d4c, 0xbf613c20, 0xbf800000], [0xbf08d678, 0x3f4d41b2, 0x3e88d678,
0x3f800000], [0xbf48d2ab, 0x3e48d2ab, 0x3f169e01, 0x3f800000], [0xbf1e01b2, 0xbf458220, 0x3e1e01b2,
0x3f800000], [0x339a21e6, 0xbf64f92d, 0x3ee4f934, 0xbf800000], [0x339a21e6, 0xbf64f92d, 0x3ee4f934,
0xbf800000], [0xbd800884, 0x3ef13d4c, 0xbf613c20, 0xbf800000], [0x3f800000, 0x00000000, 0x00000000,
0xbf800000], [0x3f800000, 0x00000000, 0x00000000, 0xbf800000], [0x3f800000, 0x00000000, 0x00000000,
0xbf800000]];
    let corner = |k: usize| VERTICES[FACES[k / 3][k % 3]].map(f32::from_bits);
    let p: Vec<_> = (0..48).map(corner).map(|v| [v[0], v[1], v[2]]).collect();
    let n: Vec<_> = (0..48).map(corner).map(|v| [v[3], v[4], v[5]]).collect();
    let t: Vec<_> = (0..48).map(corner).map(|v| [v[6], v[7]]).collect();
    let got = mikktspace::corner_tangents(&p, &n, &t).unwrap();
    for (k, (g, e)) in got.iter().zip(EXPECTED).enumerate() {
        assert_eq!(g.map(f32::to_bits), e, "corner {k}");
    }
    assert!(mikktspace::corner_tangents(&p[..2], &n[..2], &t[..2]).is_none());
}

/// Written by zlib with dynamic Huffman codes, one row of each PNG filter in turn.
#[test]
fn png_decoder_reads_every_filter() {
    const PNG: &[u8] = &[137, 80, 78, 71, 13, 10, 26, 10, 0, 0, 0, 13, 73, 72, 68, 82, 0, 0, 0, 24, 0, 0, 0,
24, 8, 6, 0, 0, 0, 224, 119, 61, 248, 0, 0, 2, 134, 73, 68, 65, 84, 120, 218, 189, 212, 191, 107, 19, 97, 0,
198, 241, 183, 237, 93, 211, 38, 109, 147, 94, 46, 45, 54, 181, 136, 111, 134, 34, 220, 208, 14, 113, 9, 68,
17, 95, 2, 69, 108, 64, 7, 111, 208, 33, 93, 94, 136, 69, 144, 64, 167, 160, 46, 89, 222, 33, 32, 22, 178, 149,
128, 131, 102, 189, 53, 46, 66, 232, 22, 236, 220, 197, 197, 185, 255, 193, 227, 115, 233, 11, 98, 161, 210,
95, 113, 248, 16, 184, 11, 28, 207, 125, 239, 78, 8, 33, 48, 75, 30, 229, 169, 64, 1, 21, 169, 76, 21, 170, 82,
72, 53, 170, 83, 131, 154, 212, 162, 54, 117, 168, 75, 61, 138, 168, 79, 3, 26, 210, 132, 72, 196, 23, 152, 16,
227, 50, 201, 11, 8, 145, 152, 160, 73, 154, 34, 135, 92, 154, 38, 158, 76, 204, 16, 55, 38, 146, 148, 162, 57,
154, 167, 5, 74, 83, 134, 22, 137, 247, 32, 145, 37, 159, 114, 180, 68, 203, 98, 74, 44, 136, 119, 174, 51, 41,
92, 103, 202, 114, 44, 215, 154, 182, 18, 214, 140, 53, 107, 37, 173, 148, 53, 103, 205, 143, 56, 163, 5, 156,
34, 56, 70, 240, 122, 130, 135, 110, 150, 100, 3, 233, 194, 147, 73, 228, 101, 26, 5, 233, 35, 144, 183, 80,
148, 107, 40, 75, 137, 138, 92, 71, 85, 6, 8, 229, 38, 106, 242, 62, 234, 178, 132, 134, 124, 136, 166, 84,
104, 201, 45, 180, 229, 54, 58, 242, 57, 186, 50, 68, 79, 190, 66, 36, 119, 208, 151, 26, 3, 185, 139, 161,
124, 203, 200, 247, 226, 200, 211, 98, 92, 254, 67, 228, 59, 113, 228, 155, 9, 234, 58, 11, 86, 218, 202, 156,
23, 153, 11, 56, 79, 140, 78, 114, 1, 199, 94, 157, 98, 3, 149, 132, 167, 124, 228, 213, 26, 10, 106, 29, 129,
218, 68, 81, 149, 80, 86, 10, 21, 181, 141, 170, 10, 17, 170, 29, 212, 212, 46, 234, 106, 15, 13, 245, 1, 77,
101, 208, 82, 251, 104, 171, 3, 116, 212, 87, 116, 85, 132, 158, 250, 134, 72, 29, 162, 175, 142, 48, 80, 199,
24, 170, 95, 140, 252, 36, 142, 156, 18, 227, 145, 25, 87, 228, 21, 202, 219, 200, 27, 113, 228, 155, 9, 122,
106, 137, 22, 201, 27, 185, 68, 100, 46, 224, 108, 33, 184, 64, 112, 1, 191, 49, 127, 203, 218, 95, 255, 204,
113, 205, 6, 58, 13, 79, 175, 33, 175, 3, 20, 116, 9, 129, 222, 66, 81, 135, 40, 107, 141, 138, 222, 67, 85,
183, 16, 234, 125, 212, 244, 103, 212, 117, 132, 134, 254, 142, 166, 62, 66, 75, 255, 68, 91, 159, 160, 163,
29, 116, 117, 22, 61, 125, 23, 145, 222, 64, 95, 63, 192, 64, 63, 197, 80, 191, 100, 228, 55, 113, 228, 140,
184, 186, 220, 63, 207, 95, 51, 178, 127, 129, 55, 249, 81, 28, 249, 42, 65, 115, 54, 230, 159, 160, 174, 147,
181, 124, 43, 119, 221, 200, 124, 76, 121, 27, 132, 224, 2, 225, 217, 208, 103, 25, 54, 48, 62, 60, 179, 142,
188, 41, 161, 96, 182, 17, 152, 29, 20, 205, 30, 202, 198, 160, 98, 14, 80, 53, 17, 66, 115, 136, 154, 57, 70,
221, 156, 160, 97, 102, 209, 52, 183, 209, 50, 27, 104, 155, 199, 232, 152, 23, 232, 154, 215, 232, 153, 247,
136, 204, 39, 244, 205, 23, 12, 76, 31, 67, 243, 131, 145, 63, 198, 145, 115, 226, 226, 86, 196, 101, 254, 63,
230, 207, 245, 42, 111, 250, 179, 56, 242, 69, 222, 208, 69, 251, 150, 158, 31, 244, 212, 146, 181, 74, 203,
226, 55, 225, 208, 22, 11, 214, 15, 17, 101, 0, 0, 0, 0, 73, 69, 78, 68, 174, 66, 96, 130];
    let i = super::png::decode(PNG).unwrap();
    assert_eq!((i.width, i.height), (24, 24));
    for y in 0..24 {
        for x in 0..24 {
            let want = [(x * 9) as u8, (y * 7) as u8, (x * y % 251) as u8, 255];
            assert_eq!(i.rgba[(y * 24 + x) * 4..][..4], want, "{x},{y}");
        }
    }
    let rgb: Vec<u8> = (0..48).map(|k| (k * 5) as u8).collect();
    let back = super::png::decode(&encode_png_rgb(4, 4, &rgb)).unwrap().rgba;
    assert!(back.chunks_exact(4).flat_map(|c| &c[..3]).eq(&rgb));
}
