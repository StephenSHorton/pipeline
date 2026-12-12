use std::process::{Command, Output};

fn sculta(args: &[&str]) -> Output {
    Command::new(env!("CARGO_BIN_EXE_sculta")).args(args).output().expect("run sculta")
}

#[test]
fn bake_rejects_bad_usage_before_reading_files() {
    for (args, message) in [
        (&["bake"][..], "requires --low, --high and --out"),
        (&["bake", "--low", "a.glb", "--relief"], "--relief requires a value"),
        (&["bake", "--size", "big"], "--size requires a whole number"),
        (&["bake", "--edge", "soft"], "--edge is share or own"),
        (&["bake", "--cage", "1"], "unknown flag '--cage'"),
    ] {
        let o = sculta(args);
        assert_eq!(o.status.code(), Some(2), "{args:?}");
        assert!(String::from_utf8_lossy(&o.stderr).contains(message), "{args:?}: {o:?}");
    }
    let help = String::from_utf8(sculta(&["bake", "--help"]).stdout).unwrap();
    assert!(help.starts_with("USAGE:\n  sculta bake --low") && help.contains("--ao-rays"));
}

#[test]
fn bakes_one_sculta_export_onto_another() {
    let dir = std::env::temp_dir().join(format!("sculta_bake_{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let path = |n: &str| dir.join(n).to_str().unwrap().to_string();
    for (name, script) in [("low", "box(1, 1, 1) | unwrap()"), ("high", "box(1, 1, 1) | subdiv(1)")] {
        std::fs::write(path("s"), format!("p = {script}\n")).unwrap();
        let o = sculta(&["eval", "--no-strict", "--out", &path(&format!("{name}.glb")), &path("s")]);
        assert!(o.status.success(), "{o:?}");
    }
    let o = sculta(&["bake", "--low", &path("low.glb"), "--high", &path("high.glb"), "--ray", "0.3", "--size", "64",
        "--ao-rays", "4", "--out", &path("out.glb"), "--maps", &path("maps")]);
    assert!(o.status.success(), "{o:?}");
    for f in ["out.glb", "maps/normal.png", "maps/normal_full.png", "maps/ao.png", "maps/report.json"] {
        assert!(dir.join(f).is_file(), "{f}");
    }
    std::fs::remove_dir_all(&dir).unwrap();
}
