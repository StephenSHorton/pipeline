use sculta_core::export_opts::write_glb_bytes_opts;
use sculta_core::import::read_glb_bytes;
use sculta_core::math::Vec3;
use sculta_core::{GlbOptions, Material, PolyMesh, Texture, Unit};
use std::path::{Path, PathBuf};
use std::process::{Command, Output};

fn unwrap(args: &[&str]) -> Output {
    Command::new(env!("CARGO_BIN_EXE_sculta")).arg("unwrap").args(args).output().expect("run sculta")
}

fn folder(name: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!("sculta-unwrap-{name}-{}", std::process::id()));
    std::fs::create_dir_all(&dir).expect("temp folder");
    dir
}

/// A painted torus as a GLB, with factors that are not the glTF defaults.
fn write_input(path: &Path) {
    let mut m = sculta_core::primitives::make_torus(1.0, 0.35, 16, 8, 1).triangulated();
    for f in &mut m.faces {
        f.uvs = vec![[0.1, 0.2]; 3];
    }
    let png = b"\x89PNG\r\n\x1a\nnot a real picture".to_vec();
    let mut mat = Material { name: "paint".into(), metallic: 0.25, roughness: 0.625, ..Default::default() };
    mat.base_color_tex = Some(Texture { name: "old".into(), mime: "image/png", data: png.into(), sampler: [9728, 9728, 0, 0] });
    m.assign_material(mat, None);
    std::fs::write(path, write_glb_bytes_opts(&m, &GlbOptions::new(true, Unit::Meter)).expect("glb")).expect("write");
}

#[test]
fn unwraps_a_glb_and_reports() {
    let dir = folder("ok");
    let path = |n: &str| dir.join(n).to_string_lossy().into_owned();
    write_input(&dir.join("in.glb"));
    let before = read_glb_bytes(&std::fs::read(dir.join("in.glb")).expect("read")).expect("glb");
    for (out, extra) in [("a.glb", &[][..]), ("b.glb", &[]), ("soft.glb", &["--shading", "soft"])] {
        let (i, o, r) = (path("in.glb"), path(out), path("r.json"));
        let mut args = vec!["--in", &i, "--out", &o, "--size", "64", "--rotations", "4", "--pack-tries", "4", "--report", &r];
        args.extend(extra);
        let run = unwrap(&args);
        assert!(run.status.success(), "{run:?}");
        let report: serde_json::Value = serde_json::from_slice(&std::fs::read(&r).expect("report")).expect("json");
        assert_eq!(report["ok"], true);
        assert_eq!(report["triangles"], before.faces.len());
        assert_eq!(report["old_images_dropped"], 1);
        assert_eq!(report["layout"]["double_claimed_texels"], 0);
        assert!(report["layout"]["min_chart_gap_texels"].as_f64().is_none_or(|g| g >= 2.0));
    }
    assert_eq!(std::fs::read(dir.join("a.glb")).expect("a"), std::fs::read(dir.join("b.glb")).expect("b"));

    let flat = read_glb_bytes(&std::fs::read(dir.join("a.glb")).expect("a")).expect("glb");
    for (x, y) in before.faces.iter().zip(&flat.faces) {
        for k in 0..3 {
            assert_eq!(before.verts[x.verts[k]], flat.verts[y.verts[k]]);
        }
        assert!(y.uvs.iter().any(|uv| *uv != [0.1, 0.2]));
    }
    let mat = &flat.materials[flat.faces[0].mat_id as usize];
    assert_eq!((mat.metallic, mat.roughness), (0.25, 0.625));
    assert!(mat.base_color_tex.is_none());
    // Flat corners are not shared, so the flat file holds more vertices than the soft one.
    let size = |n: &str| std::fs::metadata(dir.join(n)).expect("size").len();
    assert!(size("a.glb") > size("soft.glb"));
    std::fs::remove_dir_all(dir).expect("clean up");
}

#[test]
fn failures_have_their_own_exit_codes_and_write_no_mesh() {
    assert_eq!(unwrap(&[]).status.code(), Some(2));
    assert_eq!(unwrap(&["--in", "a.glb", "--out", "b.glb", "--shading", "shiny"]).status.code(), Some(2));
    assert_eq!(unwrap(&["--in", "a.glb", "--out", "b.glb", "--nope", "1"]).status.code(), Some(2));

    let dir = folder("bad");
    let path = |n: &str| dir.join(n).to_string_lossy().into_owned();
    write_input(&dir.join("in.glb"));
    let (i, o, r) = (path("in.glb"), path("out.glb"), path("r.json"));
    let run = unwrap(&["--in", &i, "--out", &o, "--density", "9000", "--size", "64", "--rotations", "4", "--pack-tries", "2", "--report", &r]);
    assert_eq!(run.status.code(), Some(1), "{run:?}");
    assert!(!Path::new(&o).exists());
    let report: serde_json::Value = serde_json::from_slice(&std::fs::read(&r).expect("report")).expect("json");
    assert_eq!(report["ok"], false);
    std::fs::remove_dir_all(dir).expect("clean up");
}

#[test]
fn lines_reads_the_painted_mesh() {
    let dir = folder("lines");
    let path = |n: &str| dir.join(n).to_string_lossy().into_owned();
    let write = |name: &str, m: &PolyMesh| {
        std::fs::write(dir.join(name), write_glb_bytes_opts(m, &GlbOptions::new(true, Unit::Meter)).expect("glb")).expect("write");
    };
    // A plate, and diagonal planks of two colours through its middle for the paint.
    write("in.glb", &sculta_core::primitives::make_box(1.0, 1.0, 0.02, 1).triangulated());
    let mut paint = PolyMesh::new();
    let ids = [0.1f32, 0.8].map(|c| paint.add_material(Material { name: format!("{c}"), color: [c, c, c, 1.0], ..Default::default() }));
    for k in -10..10i32 {
        let at = |along: f64, across: f64| Vec3::new(along * 0.86 - across * 0.52, along * 0.52 + across * 0.86, 0.0);
        let (lo, hi) = (f64::from(k) * 0.1, f64::from(k + 1) * 0.1);
        let q = [at(-2.0, lo), at(2.0, lo), at(2.0, hi), at(-2.0, hi)].map(|p| paint.add_vert(p));
        for t in [[q[0], q[1], q[2]], [q[0], q[2], q[3]]] {
            paint.add_face(t.to_vec(), 0, None);
            paint.faces.last_mut().expect("face").mat_id = ids[k.rem_euclid(2) as usize];
        }
    }
    write("paint.glb", &paint);

    let (i, p, r) = (path("in.glb"), path("paint.glb"), path("r.json"));
    let run = |out: &str, extra: &[&str]| {
        let o = path(out);
        let mut args = vec!["--in", &i, "--out", &o, "--size", "64", "--density", "24", "--pack-tries", "4", "--report", &r];
        args.extend(extra);
        let run = unwrap(&args);
        let report: serde_json::Value = serde_json::from_slice(&std::fs::read(&r).expect("report")).expect("json");
        (run, report)
    };
    let (plain, report) = run("plain.glb", &[]);
    assert!(plain.status.success() && report.get("lines").is_none());
    assert_eq!(String::from_utf8_lossy(&plain.stdout).lines().count(), 1);
    let (lined, report) = run("lined.glb", &["--lines", &p, "--ray", "0.02"]);
    assert!(lined.status.success(), "{lined:?}");
    assert!(String::from_utf8_lossy(&lined.stdout).contains("turned to the paint's lines"), "{lined:?}");
    let lines = &report["lines"];
    assert!(lines["charts_lined_up"].as_u64().is_some_and(|n| n > 0), "{lines}");
    assert!(lines["surface_share"].as_f64().is_some_and(|s| s > 0.5) && lines["density_cost"].is_number());
    assert_eq!((&lines["paint"], &lines["ray"]), (&serde_json::json!(p), &serde_json::json!(0.02)));
    assert_ne!(std::fs::read(path("plain.glb")).expect("plain"), std::fs::read(path("lined.glb")).expect("lined"));

    let (missing, report) = run("no.glb", &["--lines", &path("nope.glb")]);
    assert_eq!((missing.status.code(), &report["ok"]), (Some(1), &serde_json::json!(false)));
    assert!(!dir.join("no.glb").exists());
    assert_eq!(unwrap(&["--in", &i, "--out", "b.glb", "--ray", "0.1"]).status.code(), Some(2));
    assert_eq!(unwrap(&["--in", &i, "--out", "b.glb", "--lines", &i, "--ray", "0"]).status.code(), Some(2));
    std::fs::remove_dir_all(dir).expect("clean up");
}
