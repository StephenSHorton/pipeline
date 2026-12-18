//! Tests of the Pipeline fork's changes: texture points (UVs) through cuts and bisects, painted
//! caps, all four maps and the bake note through a GLB round trip, and the note on what an
//! import drops (skins, clips).

use crate::boolean::{boolean_op, BoolOp};
use crate::cap_paint::{paint_faces, CapPaint};
use crate::math::Vec3;
use crate::mesh::{Material, PolyMesh, Texture};
use crate::primitives::{make_box, make_sphere};
use std::sync::Arc;

/// A UV that is linear in position, so the right UV anywhere on a flat face is known exactly.
fn f(p: Vec3) -> [f32; 2] {
    [(0.5 + 0.2 * p.x + 0.05 * p.z) as f32, (0.5 + 0.15 * p.y - 0.05 * p.z) as f32]
}

fn with_uvs(mut m: PolyMesh) -> PolyMesh {
    for fi in 0..m.faces.len() {
        let uvs = m.faces[fi].verts.iter().map(|&vi| f(m.verts[vi])).collect();
        m.faces[fi].uvs = uvs;
    }
    m
}

/// Every face either has a UV per corner equal to `f` there, or lies on the cutter's surface.
fn check_uvs(m: &PolyMesh, on_cutter: impl Fn(Vec3) -> bool) -> (usize, usize) {
    let (mut with, mut caps) = (0, 0);
    for (fi, face) in m.faces.iter().enumerate() {
        if face.uvs.is_empty() {
            assert!(on_cutter(m.face_centroid(fi)), "face {fi} lost its UVs away from the cut");
            caps += 1;
            continue;
        }
        assert_eq!(face.uvs.len(), face.verts.len());
        for (k, &vi) in face.verts.iter().enumerate() {
            let want = f(m.verts[vi]);
            let got = face.uvs[k];
            assert!(
                (want[0] - got[0]).abs() < 2e-6 && (want[1] - got[1]).abs() < 2e-6,
                "face {fi} corner {k}: uv {got:?}, the surface there has {want:?}"
            );
        }
        with += 1;
    }
    (with, caps)
}

fn on_box(c: Vec3, half: Vec3) -> impl Fn(Vec3) -> bool {
    move |p: Vec3| {
        let d = p - c;
        let inside = d.x.abs() <= half.x + 1e-6 && d.y.abs() <= half.y + 1e-6 && d.z.abs() <= half.z + 1e-6;
        let on = (d.x.abs() - half.x).abs() < 1e-6 || (d.y.abs() - half.y).abs() < 1e-6 || (d.z.abs() - half.z).abs() < 1e-6;
        inside && on
    }
}

#[test]
fn a_cut_keeps_texture_points_on_split_faces() {
    // An axis-aligned box cut by a box (the box-box path), a turned box (the general path) and a
    // sphere (large enough for the localized path).
    let a = with_uvs(make_box(2.0, 2.0, 2.0, 1));
    let mut b = make_box(1.0, 1.0, 1.0, 2);
    b.translate(Vec3::new(0.8, 0.7, 0.9));
    let r = boolean_op(&a, &b, BoolOp::Difference, None, 3).expect("cut");
    let (with, caps) = check_uvs(&r, on_box(Vec3::new(0.8, 0.7, 0.9), Vec3::new(0.5, 0.5, 0.5)));
    assert!(with > 0 && caps > 0, "{with} textured, {caps} caps");

    let mut b = make_box(1.0, 1.0, 1.0, 2);
    b.rotate_deg(0.0, 0.0, 30.0);
    b.translate(Vec3::new(0.0, 0.0, 1.0));
    let r = boolean_op(&a, &b, BoolOp::Difference, None, 3).expect("cut");
    let caps = r.faces.iter().filter(|f| f.uvs.is_empty()).count();
    assert!(caps > 0);
    // The caps lie on the turned box; check the rest against f.
    for (fi, face) in r.faces.iter().enumerate() {
        if !face.uvs.is_empty() {
            for (k, &vi) in face.verts.iter().enumerate() {
                let (w, g) = (f(r.verts[vi]), face.uvs[k]);
                assert!((w[0] - g[0]).abs() < 2e-6 && (w[1] - g[1]).abs() < 2e-6, "face {fi}");
            }
        }
    }

    let s = with_uvs(make_sphere(1.0, 32, 16, 1));
    let mut b = make_box(0.4, 0.4, 0.4, 2);
    b.translate(Vec3::new(0.0, 0.0, 1.0));
    let r = boolean_op(&s, &b, BoolOp::Difference, None, 3).expect("cut");
    let (with, caps) = check_uvs(&r, on_box(Vec3::new(0.0, 0.0, 1.0), Vec3::new(0.2, 0.2, 0.2)));
    assert!(with > s.faces.len() / 2 && caps > 0, "{with} textured, {caps} caps");
    // Faces the cut never touched keep their UVs bit for bit.
    let untouched = s.faces.iter().filter(|sf| {
        r.faces.iter().any(|rf| {
            rf.verts.len() == sf.verts.len()
                && rf.verts.iter().zip(&sf.verts).all(|(&a, &b)| r.verts[a] == s.verts[b])
                && rf.uvs == sf.uvs
        })
    });
    assert!(untouched.count() > s.faces.len() / 2);

    // A second cut on the first one's result: its faces are many coplanar triangles, each its own
    // source, which the cleanup must not merge across.
    let mut b2 = make_box(0.6, 3.0, 0.6, 2);
    b2.translate(Vec3::new(-0.7, 0.0, 0.7));
    let first = boolean_op(&a, &{ let mut b = make_box(1.0, 1.0, 1.0, 2); b.translate(Vec3::new(0.8, 0.7, 0.9)); b }, BoolOp::Difference, None, 3).expect("cut");
    let r2 = boolean_op(&first, &b2, BoolOp::Difference, None, 4).expect("second cut");
    for (fi, face) in r2.faces.iter().enumerate() {
        for (k, &vi) in face.verts.iter().enumerate().filter(|_| !face.uvs.is_empty()) {
            let (w, g) = (f(r2.verts[vi]), face.uvs[k]);
            assert!((w[0] - g[0]).abs() < 2e-6 && (w[1] - g[1]).abs() < 2e-6, "second cut, face {fi} corner {k}: {g:?} vs {w:?}");
        }
    }
    assert!(r2.faces.iter().filter(|f| f.uvs.is_empty()).count() > 0);

    // A mesh without UVs comes out without them, as before.
    let plain = boolean_op(&make_box(2.0, 2.0, 2.0, 1), &b, BoolOp::Difference, None, 3).expect("cut");
    assert!(plain.faces.iter().all(|f| f.uvs.is_empty()));
}

#[test]
fn a_bisect_keeps_texture_points_and_colours() {
    let mut s = with_uvs(make_sphere(1.0, 24, 12, 1));
    for fi in 0..s.faces.len() {
        let n = s.faces[fi].verts.len();
        s.faces[fi].colors = vec![[0.2, 0.4, 0.6, 1.0]; n];
    }
    let r = crate::remesh::bisect_mesh(&s, Vec3::new(1.0, 0.0, 0.0), 0.3, false, 5).expect("bisect");
    let (with, caps) = check_uvs(&r, |p| (p.x - 0.3).abs() < 1e-6);
    assert!(with > 0 && caps > 0);
    for face in r.faces.iter().filter(|f| !f.uvs.is_empty()) {
        assert!(face.colors.iter().all(|c| (c[2] - 0.6).abs() < 1e-6), "colours kept");
    }
}

/// A 4 x 4 PNG: dark red at texel (1, 2), light grey elsewhere.
fn texture() -> Texture {
    let mut rgb = vec![200u8; 4 * 4 * 3];
    let o = (2 * 4 + 1) * 3;
    rgb[o..o + 3].copy_from_slice(&[120, 20, 20]);
    Texture { name: "base_color".into(), mime: "image/png", data: Arc::from(crate::render::encode_png_rgb(4, 4, &rgb)), sampler: [9728, 9728, 33071, 33071] }
}

#[test]
fn caps_take_a_texel_of_the_paint() {
    let mut a = with_uvs(make_box(2.0, 2.0, 2.0, 1));
    a.materials = vec![Material { name: "paint".into(), base_color_tex: Some(texture()), ..Default::default() }];
    // Spread the UVs over the whole image so every texel is under some face.
    for face in &mut a.faces {
        for uv in &mut face.uvs {
            *uv = [(uv[0] - 0.25) * 2.0, (uv[1] - 0.25) * 2.0];
        }
    }
    let mut b = make_box(1.0, 1.0, 1.0, 2);
    b.translate(Vec3::new(0.8, 0.7, 0.9));
    b.materials = vec![Material { name: "cutter".into(), ..Default::default() }];
    let mut r = boolean_op(&a, &b, BoolOp::Difference, None, 3).expect("cut");
    let caps: Vec<usize> = (0..r.faces.len()).filter(|&fi| r.faces[fi].uvs.is_empty()).collect();
    assert!(!caps.is_empty());
    let note = paint_faces(&mut r, &caps, CapPaint::Color([0.5, 0.1, 0.1])).expect("paint");
    assert_eq!(note.texel, [1, 2], "{}", note.line());
    assert_eq!(note.rgb, [120, 20, 20]);
    let slot = note.material as usize;
    assert!(r.materials[slot].base_color_tex.is_some());
    for &fi in &caps {
        let face = &r.faces[fi];
        assert_eq!(face.mat_id as usize, slot);
        // Each corner inside texel (1, 2): u in [1/4, 2/4), v (up) in [1/4, 2/4).
        for uv in &face.uvs {
            assert!((0.25..0.5).contains(&uv[0]) && (0.25..0.5).contains(&uv[1]), "{uv:?}");
        }
        let [p, q, s] = [face.uvs[0], face.uvs[1], face.uvs[2]];
        let area = (q[0] - p[0]) * (s[1] - p[1]) - (s[0] - p[0]) * (q[1] - p[1]);
        assert!(area.abs() > 1e-4, "a cap's UV triangle has area, so its tangents are defined");
    }
    let note = paint_faces(&mut r, &caps, CapPaint::Texel([3, 0])).expect("texel");
    assert_eq!(note.rgb, [200, 200, 200]);
    assert!(paint_faces(&mut r, &caps, CapPaint::Texel([4, 0])).is_err(), "outside the image");
    let mut plain = make_box(1.0, 1.0, 1.0, 1);
    assert!(paint_faces(&mut plain, &[0], CapPaint::Uv([0.5, 0.5])).is_err(), "no texture to paint from");
}

#[test]
fn a_glb_keeps_all_four_maps_the_bake_note_and_flat_shading() {
    let tex = |name: &str, shade: u8| Texture {
        name: name.into(),
        mime: "image/png",
        data: Arc::from(crate::render::encode_png_rgb(2, 2, &[shade; 12])),
        sampler: [9728, 9728, 33071, 33071],
    };
    let mut extras = serde_json::Map::new();
    extras.insert("sculta_bake".into(), serde_json::json!({"relief": 0.8, "samples": 4}));
    let mut m = with_uvs(make_box(1.0, 1.0, 1.0, 1));
    m.smooth_angle_deg = None;
    m.materials = vec![Material {
        name: "paint".into(),
        base_color_tex: Some(tex("base_color", 10)),
        normal_tex: Some(tex("normal", 20)),
        normal_scale: 0.5,
        occlusion_tex: Some(tex("occlusion", 30)),
        metallic_roughness_tex: Some(tex("metallic_roughness", 40)),
        asset_extras: Some(Arc::new(extras)),
        ..Default::default()
    }];
    for bytes in [
        crate::export::write_glb_bytes(&m, true).expect("write"),
        crate::export::write_scene_glb_bytes(&[("box", &Arc::new(m.clone()), [0.0; 3])], true).expect("scene write"),
    ] {
        let len = u32::from_le_bytes([bytes[12], bytes[13], bytes[14], bytes[15]]) as usize;
        let j: serde_json::Value = serde_json::from_slice(&bytes[20..20 + len]).expect("json");
        assert_eq!(j["asset"]["extras"]["sculta_bake"]["relief"], 0.8, "the bake note goes back into asset.extras");
        let mat = &j["materials"][0];
        assert_eq!(mat["normalTexture"]["scale"], 0.5);
        assert!(mat["occlusionTexture"]["index"].is_u64() && mat["pbrMetallicRoughness"]["metallicRoughnessTexture"]["index"].is_u64());
        assert!(j["meshes"][0]["primitives"][0]["attributes"]["TANGENT"].is_u64(), "a normal map comes with tangents");

        let back = crate::import::read_glb_bytes(&bytes).expect("read");
        let bm = back.materials.iter().find(|x| x.normal_tex.is_some()).expect("normal map kept");
        for (got, want) in [
            (&bm.base_color_tex, &m.materials[0].base_color_tex),
            (&bm.normal_tex, &m.materials[0].normal_tex),
            (&bm.occlusion_tex, &m.materials[0].occlusion_tex),
            (&bm.metallic_roughness_tex, &m.materials[0].metallic_roughness_tex),
        ] {
            assert_eq!(got.as_ref().map(|t| t.data.clone()), want.as_ref().map(|t| t.data.clone()), "maps byte for byte");
        }
        assert_eq!(bm.normal_scale, 0.5);
        assert_eq!(bm.asset_extras.as_ref().and_then(|e| e.get("sculta_bake")), Some(&serde_json::json!({"relief": 0.8, "samples": 4})));
        assert!(back.smooth_angle_deg.is_none(), "flat normals read back as flat shading");
    }
}

#[test]
fn an_import_says_what_it_drops() {
    let glb = |json: &str| {
        let mut j = json.as_bytes().to_vec();
        while j.len() % 4 != 0 {
            j.push(b' ');
        }
        let mut out = Vec::new();
        out.extend_from_slice(b"glTF");
        out.extend_from_slice(&2u32.to_le_bytes());
        out.extend_from_slice(&((20 + j.len()) as u32).to_le_bytes());
        out.extend_from_slice(&(j.len() as u32).to_le_bytes());
        out.extend_from_slice(b"JSON");
        out.extend_from_slice(&j);
        out
    };
    let rigged = glb(r#"{"asset":{"version":"2.0"},"skins":[{"joints":[0]}],"animations":[{},{},{}],"meshes":[{"primitives":[{"attributes":{"POSITION":0,"JOINTS_0":1,"WEIGHTS_0":2}}]}]}"#);
    let note = crate::import::glb_dropped_note(&rigged).expect("a note");
    assert!(note.starts_with("dropped skins=1 clips=3 weighted_primitives=1 morph_targets=0"), "{note}");
    let still = glb(r#"{"asset":{"version":"2.0"},"meshes":[{"primitives":[{"attributes":{"POSITION":0}}]}]}"#);
    assert!(crate::import::glb_dropped_note(&still).is_none());
}
