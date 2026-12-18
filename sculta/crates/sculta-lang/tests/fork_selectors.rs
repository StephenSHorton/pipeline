//! Pipeline fork: face selectors refuse what they cannot read, and compound selectors parse.
//! The proof of 2026-12-18 found `faces="z<0.51&y<-0.37"` returned OK and changed nothing.

use sculta_core::primitives::make_box;
use sculta_core::selector::FaceSelector;
use sculta_core::{Material, Scene};
use sculta_lang::{eval_script, Dialect};

fn count(sel: &str) -> usize {
    let m = make_box(2.0, 2.0, 2.0, 1);
    FaceSelector::parse_simple(sel).unwrap_or_else(|e| panic!("{sel}: {e}")).select(&m).len()
}

#[test]
fn compound_selectors_parse_and_select() {
    let all = count("all");
    let top = count("top");
    assert!(top > 0 && top < all);
    // `&`, `and`, `|`, `or`, `!`, `not`, parentheses and spaces around comparisons.
    assert_eq!(count("z>0.5 & x>0.5"), count("z>0.5 and x > 0.5"));
    assert_eq!(count("top | bottom"), count("top") + count("bottom"));
    assert_eq!(count("top or bottom"), count("top|bottom"));
    assert_eq!(count("!top"), all - top);
    assert_eq!(count("not top"), all - top);
    assert_eq!(count("!(top | bottom)"), count("sides"));
    assert_eq!(count("top && x<0"), count("top & x < 0"));
    assert_eq!(count("(top|bottom)&x>0"), count("top&x>0") + count("bottom&x>0"));
    // `!` binds tighter than `&`, and `&` tighter than `|`.
    assert_eq!(count("top | bottom & x>0"), count("top") + count("bottom & x>0"));
    assert_eq!(count("z<=0.99"), count("z<0.99"));
    assert_eq!(count("y < -0.37"), count("y<-0.37"));
}

#[test]
fn what_cannot_be_read_is_an_error() {
    for bad in [
        "z<abc",
        "z<0.51 &",
        "& top",
        "(top",
        "top)",
        "top bottom",
        "z<0.51 y<0",
        "",
        "w<1",
        "tag:",
        "top@",
    ] {
        let e = FaceSelector::parse_simple(bad).expect_err(bad);
        assert!(e.contains("valid:") || e.contains("empty"), "{bad}: {e}");
    }
    // A bare word still names a tag, as before.
    assert!(matches!(FaceSelector::parse_simple("jaw_cap").unwrap(), FaceSelector::Tag(t) if t == "jaw_cap"));
    assert!(matches!(FaceSelector::parse_simple("tag:a b").unwrap(), FaceSelector::Tag(t) if t == "a b"));
}

#[test]
fn a_tag_no_face_has_is_refused_with_the_tags_there_are() {
    let mut m = make_box(1.0, 1.0, 1.0, 1);
    let e = m.try_assign_material(Material::default(), Some("jaw")).expect_err("no face has jaw");
    assert!(e.contains("'jaw'") && e.contains("tags here:"), "{e}");
    let e = FaceSelector::parse_simple("top | !lid").unwrap().select_checked(&m).expect_err("lid");
    assert!(e.contains("'lid'"), "{e}");
}

#[test]
fn the_proofs_selectors_now_change_the_faces_or_fail() {
    // The proof's two strings, on a box whose upper front corner they pick.
    let src = r#"p = box(2, 2, 2) | mat("dark", color=(0.1, 0.1, 0.1), faces="z<0.51&y<-0.37")
q = box(2, 2, 2) | mat("dark", color=(0.1, 0.1, 0.1), faces="z<0.51 and y<-0.37")"#;
    let mut s = Scene::new();
    eval_script(&mut s, Dialect::Pipe, src).expect("compound selectors evaluate");
    for part in ["p", "q"] {
        let m = s.get_part(part).expect(part);
        let dark = m.materials.iter().position(|mat| mat.name == "dark").expect("dark slot");
        let n = m.faces.iter().filter(|f| f.mat_id as usize == dark).count();
        let want = FaceSelector::parse_simple("z<0.51&y<-0.37").unwrap().select(m).len();
        assert!(n > 0 && n == want, "{part}: {n} dark faces, selector picks {want}");
    }
    for bad in [
        r#"p = box(1, 1, 1) | mat("x", faces="z<0.51 y<-0.37")"#,
        r#"p = box(1, 1, 1) | color(1, 0, 0, faces="no_such_tag")"#,
        r#"p = box(1, 1, 1) | extrude("no_such_tag", 0.1)"#,
    ] {
        let mut s = Scene::new();
        let e = eval_script(&mut s, Dialect::Pipe, bad).expect_err(bad);
        assert!(e.contains("valid:") || e.contains("tags here:"), "{bad}: {e}");
    }
}
