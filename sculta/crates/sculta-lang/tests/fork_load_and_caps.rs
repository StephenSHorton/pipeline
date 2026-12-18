//! Pipeline fork: `load()` says what of a GLB it drops (skins, clips), and cuts take `cap_uv`,
//! `cap_texel` or `cap_color` for their caps' paint.

use sculta_core::export::write_glb_bytes;
use sculta_core::primitives::make_box;
use sculta_core::Scene;
use sculta_lang::{eval_script, Dialect};

/// A static box GLB with a skin, three clips and weights declared, as a rigged master has.
fn rigged_box() -> Vec<u8> {
    let glb = write_glb_bytes(&make_box(1.0, 1.0, 1.0, 1), true).expect("glb");
    let len = u32::from_le_bytes([glb[12], glb[13], glb[14], glb[15]]) as usize;
    let mut j: serde_json::Value = serde_json::from_slice(&glb[20..20 + len]).expect("json");
    j["skins"] = serde_json::json!([{"joints": [0]}]);
    j["animations"] = serde_json::json!([{"channels": [], "samplers": []}, {"channels": [], "samplers": []}, {"channels": [], "samplers": []}]);
    let mut js = serde_json::to_vec(&j).expect("json");
    while js.len() % 4 != 0 {
        js.push(b' ');
    }
    let bin = &glb[20 + len..];
    let mut out = Vec::new();
    out.extend_from_slice(&glb[0..8]);
    out.extend_from_slice(&((12 + 8 + js.len() + bin.len()) as u32).to_le_bytes());
    out.extend_from_slice(&(js.len() as u32).to_le_bytes());
    out.extend_from_slice(b"JSON");
    out.extend_from_slice(&js);
    out.extend_from_slice(bin);
    out
}

#[test]
fn load_warns_that_skins_and_clips_are_dropped() {
    let mut s = Scene::new();
    s.insert_asset("rigged.glb", rigged_box());
    let obs = eval_script(&mut s, Dialect::Pipe, r#"b = load("rigged.glb")"#).expect("load");
    let w = obs.warnings.iter().find(|w| w.contains("dropped")).unwrap_or_else(|| panic!("{:?}", obs.warnings));
    assert!(w.contains("skins=1 clips=3"), "{w}");

    let mut s = Scene::new();
    s.insert_asset("plain.glb", write_glb_bytes(&make_box(1.0, 1.0, 1.0, 1), true).expect("glb"));
    let obs = eval_script(&mut s, Dialect::Pipe, r#"b = load("plain.glb")"#).expect("load");
    assert!(!obs.warnings.iter().any(|w| w.contains("dropped")), "{:?}", obs.warnings);
}

#[test]
fn cap_paint_arguments_are_read_and_refused_in_words() {
    let mut s = Scene::new();
    let e = eval_script(&mut s, Dialect::Pipe, r#"p = box(2, 2, 2) | cut(box(1, 1, 1, at=(1, 1, 1)), cap_color=(0.5, 0.1, 0.1))"#)
        .expect_err("an untextured box has no paint to take");
    assert!(e.contains("no face has a base colour texture"), "{e}");
    let e = eval_script(&mut s, Dialect::Pipe, r#"p = box(2, 2, 2) | bisect(normal=(1, 0, 0), offset=0.2, cap_texel=(1.5, 2))"#)
        .expect_err("half a pixel");
    assert!(e.contains("whole pixels"), "{e}");
    let e = eval_script(&mut s, Dialect::Pipe, r#"p = box(2, 2, 2) | cut(box(1, 1, 1), cap_uv=(0.5, 0.5), cap_texel=(1, 2))"#)
        .expect_err("two at once");
    assert!(e.contains("one of"), "{e}");
}

/// A 2 x 2 PNG: dark red at the top-left texel, light grey elsewhere.
const PNG: &[u8] = &[
    137, 80, 78, 71, 13, 10, 26, 10, 0, 0, 0, 13, 73, 72, 68, 82, 0, 0, 0, 2, 0, 0, 0, 2, 8, 2, 0, 0, 0, 253, 212, 154,
    115, 0, 0, 0, 19, 73, 68, 65, 84, 120, 156, 99, 168, 16, 17, 57, 113, 226, 4, 195, 9, 48, 0, 0, 45, 114, 7, 169, 90,
    57, 101, 159, 0, 0, 0, 0, 73, 69, 78, 68, 174, 66, 96, 130,
];

/// A painted box: every face's corners spread over the whole image.
fn painted_box() -> Vec<u8> {
    let mut m = make_box(2.0, 2.0, 2.0, 1);
    for fi in 0..m.faces.len() {
        let uvs = m.faces[fi].verts.iter().map(|&vi| {
            let p = m.verts[vi];
            [(0.5 + 0.45 * p.x) as f32, (0.5 + 0.45 * p.y) as f32]
        }).collect();
        m.faces[fi].uvs = uvs;
    }
    let tex = sculta_core::mesh::Texture { name: "base_color".into(), mime: "image/png", data: std::sync::Arc::from(PNG), sampler: [9728, 9728, 0, 0] };
    m.materials = vec![sculta_core::Material { name: "paint".into(), base_color_tex: Some(tex), ..Default::default() }];
    write_glb_bytes(&m, true).expect("glb")
}

#[test]
fn caps_of_a_painted_part_are_painted_or_warned_about() {
    let mut s = Scene::new();
    s.insert_asset("painted.glb", painted_box());
    let obs = eval_script(&mut s, Dialect::Pipe, r#"p = load("painted.glb") | cut(box(1, 1, 1, at=(1, 1, 1)))"#).expect("cut");
    assert!(obs.warnings.iter().any(|w| w.contains("cap face(s) are in a textured material with no texture points")), "{:?}", obs.warnings);

    let mut s = Scene::new();
    s.insert_asset("painted.glb", painted_box());
    let obs = eval_script(&mut s, Dialect::Pipe, r#"p = load("painted.glb") | cut(box(1, 1, 1, at=(1, 1, 1)), cap_color=(0.5, 0.1, 0.1))"#)
        .expect("cut");
    let w = obs.warnings.join(" | ");
    assert!(w.contains("painted with texel (0, 0) #781414"), "{w}");
    assert!(!w.contains("no texture points"), "{w}");
    let p = s.get_part("p").expect("p");
    assert!(p.faces.iter().all(|f| f.uvs.len() == f.verts.len()), "every face has texture points");
}
