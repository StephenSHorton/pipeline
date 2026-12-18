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
