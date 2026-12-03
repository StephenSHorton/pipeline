//! forma: Unix-composable headless 3D modeling CLI for LLM agents (Pipeline's fork; see README.md).
//!
//! Usage:
//!   forma eval [--dialect pipe|compact] [--strict] [--json] [--out FILE] [SCRIPT_FILE | -]
//!   forma spec [--dialect pipe|compact]
//!   forma version

use forma::Scene;
use forma::lang::{eval_script, spec_topic, Dialect, SPEC_COMPACT, SPEC_PIPE, SPEC_PIPE_GBNF};
use std::io::{self, Read};
use std::path::PathBuf;
use std::process::{self, Command};

fn print_help() {
    println!(
        "forma 0.4.1-pipeline.1 — Pipeline's fork of Forma 0.4.1 (MIT), a headless scripted 3D modeler\n\
         \n\
         USAGE:\n\
           forma eval [--dialect pipe|compact] [--strict|--no-strict] [--json] [--out path.(glb|obj|stl|3mf|step|blend)] [--scene] [--objects DIR] [--budget TRIS] [--render preview.png] [--draw blueprint.svg] [file|-]\n\
           forma render [--size 512] --out preview.png [file|-]\n\
           forma draw --out blueprint.svg [file|-]\n\
           forma spec [--dialect pipe|compact] [--gbnf]\n\
           forma --help\n\
         \n\
         Reads modeling commands from file or stdin, runs automatic topological invariant checks,\n\
         emits compact spatial/topological diagnostics to stdout, and exports deterministically.\n\
         \n\
         --scene        with --out x.glb: every part as its own node, each object's parts under one node\n\
         --objects DIR  one GLB per object (`object NAME {{ ... }}` in the script; a part outside every\n\
                        object block is an object of its own): DIR/NAME.glb\n\
         --budget TRIS  the most triangles the output may have (overrides the script's budget(N)).\n\
                        Parts Forma built are decimated to fit; loaded or UV'd parts never are. Still\n\
                        over: exit 4, nothing written.\n\
         --render PNG   preview of every part together"
    );
}

fn export_with_blend_bridge(scene: &Scene, out: &PathBuf) -> Result<(), String> {
    let ext = out
        .extension()
        .and_then(|s| s.to_str())
        .map(|s| s.to_lowercase())
        .unwrap_or_default();
    if ext == "blend" {
        let tmp_glb = out.with_extension("tmp_forma.glb");
        scene.export(&tmp_glb, None).map_err(|e| e.to_string())?;
        let blender = std::env::var("BLENDER_BIN")
            .unwrap_or_else(|_| "/Applications/Blender.app/Contents/MacOS/Blender".into());
        let py = format!(
            "import bpy; bpy.ops.wm.read_factory_settings(use_empty=True); \
             bpy.ops.import_scene.gltf(filepath={:?}); \
             bpy.ops.wm.save_as_mainfile(filepath={:?})",
            tmp_glb.to_string_lossy(),
            out.to_string_lossy()
        );
        let status = Command::new(&blender)
            .args(["--background", "--factory-startup", "--python-expr", &py])
            .output()
            .map_err(|e| format!("failed to invoke blender bridge ({blender}): {e}"))?;
        let _ = std::fs::remove_file(&tmp_glb);
        if !status.status.success() {
            return Err(format!(
                "blender .blend bridge failed: {}",
                String::from_utf8_lossy(&status.stderr)
            ));
        }
        Ok(())
    } else {
        scene.export(out, None).map(|_| ()).map_err(|e| e.to_string())
    }
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.is_empty() || args[0] == "-h" || args[0] == "--help" || args[0] == "help" {
        print_help();
        return;
    }

    match args[0].as_str() {
        "version" | "--version" | "-V" => {
            println!("forma 0.4.1-pipeline.1");
            return;
        }
        "spec" => {
            let mut dialect = Dialect::Pipe;
            let mut gbnf = false;
            let mut topic: Option<String> = None;
            let mut i = 1;
            while i < args.len() {
                if (args[i] == "--dialect" || args[i] == "-d") && i + 1 < args.len() {
                    dialect = Dialect::parse_name(&args[i + 1]).unwrap_or_else(|e| {
                        eprintln!("ERR: {e}");
                        process::exit(2);
                    });
                    i += 2;
                } else if (args[i] == "--topic" || args[i] == "-t") && i + 1 < args.len() {
                    topic = Some(args[i + 1].clone());
                    i += 2;
                } else if args[i] == "--gbnf" {
                    gbnf = true;
                    i += 1;
                } else if !args[i].starts_with('-') && topic.is_none() {
                    topic = Some(args[i].clone());
                    i += 1;
                } else {
                    i += 1;
                }
            }
            if let Some(t) = topic {
                match spec_topic(&t) {
                    Ok(s) => println!("{s}"),
                    Err(e) => {
                        eprintln!("ERR: {e}");
                        process::exit(2);
                    }
                }
            } else if gbnf {
                println!("{SPEC_PIPE_GBNF}");
            } else {
                println!(
                    "{}",
                    match dialect {
                        Dialect::Pipe => SPEC_PIPE,
                        Dialect::Compact => SPEC_COMPACT,
                    }
                );
            }
            return;
        }
        "eval" | "render" | "draw" => {}
        other => {
            eprintln!("ERR: unknown subcommand '{other}'. Run `forma --help`.");
            process::exit(2);
        }
    }

    let is_render_cmd = args[0] == "render";
    let is_draw_cmd = args[0] == "draw";
    let mut dialect = Dialect::Pipe;
    let mut strict = true;
    let mut as_json = false;
    let mut export_scene = false;
    let mut out_path: Option<PathBuf> = None;
    let mut render_path: Option<PathBuf> = None;
    let mut draw_path: Option<PathBuf> = None;
    let mut render_size: usize = 512;
    let mut objects_dir: Option<PathBuf> = None;
    let mut budget: Option<usize> = None;
    let mut in_file: Option<String> = None;

    let mut i = 1;
    while i < args.len() {
        match args[i].as_str() {
            "--dialect" | "-d" => {
                if i + 1 >= args.len() {
                    eprintln!("ERR: --dialect requires value (pipe|compact)");
                    process::exit(2);
                }
                dialect = Dialect::parse_name(&args[i + 1]).unwrap_or_else(|e| {
                    eprintln!("ERR: {e}");
                    process::exit(2);
                });
                i += 2;
            }
            "--out" | "-o" => {
                if i + 1 >= args.len() {
                    eprintln!("ERR: --out requires path");
                    process::exit(2);
                }
                if is_render_cmd {
                    render_path = Some(PathBuf::from(&args[i + 1]));
                } else if is_draw_cmd {
                    draw_path = Some(PathBuf::from(&args[i + 1]));
                } else {
                    out_path = Some(PathBuf::from(&args[i + 1]));
                }
                i += 2;
            }
            "--render" => {
                if i + 1 >= args.len() {
                    eprintln!("ERR: --render requires PNG path");
                    process::exit(2);
                }
                render_path = Some(PathBuf::from(&args[i + 1]));
                i += 2;
            }
            "--draw" => {
                if i + 1 >= args.len() {
                    eprintln!("ERR: --draw requires SVG path");
                    process::exit(2);
                }
                draw_path = Some(PathBuf::from(&args[i + 1]));
                i += 2;
            }
            "--size" => {
                if i + 1 >= args.len() {
                    eprintln!("ERR: --size requires pixel integer");
                    process::exit(2);
                }
                render_size = args[i + 1].parse().unwrap_or(512);
                i += 2;
            }
            "--objects" => {
                if i + 1 >= args.len() {
                    eprintln!("ERR: --objects requires a folder");
                    process::exit(2);
                }
                objects_dir = Some(PathBuf::from(&args[i + 1]));
                i += 2;
            }
            "--budget" => {
                let n = args.get(i + 1).and_then(|v| v.parse::<usize>().ok()).filter(|n| *n > 0);
                match n {
                    Some(n) => budget = Some(n),
                    None => {
                        eprintln!("ERR: --budget requires a positive number of triangles");
                        process::exit(2);
                    }
                }
                i += 2;
            }
            "--strict" => {
                strict = true;
                i += 1;
            }
            "--no-strict" => {
                strict = false;
                i += 1;
            }
            "--json" => {
                as_json = true;
                i += 1;
            }
            "--scene" => {
                export_scene = true;
                i += 1;
            }
            arg => {
                in_file = Some(arg.to_string());
                i += 1;
            }
        }
    }

    let src = match in_file.as_deref() {
        None | Some("-") => {
            let mut buf = String::new();
            if let Err(e) = io::stdin().read_to_string(&mut buf) {
                eprintln!("ERR: stdin read failed: {e}");
                process::exit(1);
            }
            buf
        }
        Some(path) => match std::fs::read_to_string(path) {
            Ok(s) => s,
            Err(e) => {
                eprintln!("ERR: cannot read '{path}': {e}");
                process::exit(1);
            }
        },
    };

    let mut scene = Scene::new();
    scene.strict_manifold = strict;
    if let Some(path) = in_file.as_deref().filter(|p| *p != "-") {
        scene.base_dir = std::path::Path::new(path).parent().map(|d| d.to_path_buf());
    }

    match eval_script(&mut scene, dialect, &src) {
        Ok(mut obs) => {
            // The triangle budget is held before anything is written.
            if let Some(b) = budget.or(scene.tri_budget) {
                match scene.enforce_budget(b) {
                    Ok(notes) => {
                        if !notes.is_empty() {
                            // Parts changed: report the scene as it will be written.
                            let ms = obs.elapsed_ms;
                            obs = scene.observe(ms, None);
                            obs.text.push_str(&format!("\n{}", notes.join("\n")));
                            obs.warnings.extend(notes);
                        }
                        obs.text.push_str(&format!("\nbudget: {} / {} tris", scene.total_triangles(), b));
                    }
                    Err(e) => {
                        if as_json {
                            println!("{}", serde_json::json!({ "ok": false, "error": e.to_string() }));
                        } else {
                            eprintln!("ERR: {e}");
                        }
                        process::exit(4);
                    }
                }
            }
            if let Some(ref dir) = objects_dir {
                let files = scene.export_object_glbs(true).unwrap_or_else(|e| {
                    eprintln!("ERR: object export failed: {e}");
                    process::exit(1);
                });
                if let Err(e) = std::fs::create_dir_all(dir) {
                    eprintln!("ERR: cannot make {}: {e}", dir.display());
                    process::exit(1);
                }
                for (name, bytes) in files {
                    let safe: String = name
                        .chars()
                        .map(|c| if c.is_ascii_alphanumeric() || c == '_' || c == '-' || c == '.' { c } else { '_' })
                        .collect();
                    let path = dir.join(format!("{safe}.glb"));
                    if let Err(e) = std::fs::write(&path, bytes) {
                        eprintln!("ERR: cannot write {}: {e}", path.display());
                        process::exit(1);
                    }
                    obs.text.push_str(&format!("\nobject: {name} -> {}", path.display()));
                }
            }
            if let Some(ref out) = out_path {
                if export_scene {
                    match scene.export_scene_glb_bytes(true) {
                        Ok(bytes) => {
                            if let Err(e) = std::fs::write(out, bytes) {
                                eprintln!("ERR: scene export failed: {e}");
                                process::exit(1);
                            }
                        }
                        Err(e) => {
                            eprintln!("ERR: scene export failed: {e}");
                            process::exit(1);
                        }
                    }
                } else if let Err(e) = export_with_blend_bridge(&scene, out) {
                    eprintln!("ERR: export failed: {e}");
                    process::exit(1);
                }
            }
            if let Some(ref png) = render_path {
                if let Err(e) = scene.render_preview(png, None, render_size) {
                    eprintln!("ERR: render failed: {e}");
                    process::exit(1);
                }
            }
            if let Some(ref svg) = draw_path {
                if let Err(e) = scene.export_blueprint_svg(svg, None) {
                    eprintln!("ERR: draw failed: {e}");
                    process::exit(1);
                }
            }
            if as_json {
                println!("{}", serde_json::to_string(&obs).unwrap());
            } else {
                println!("{}", obs.text);
            }
            if strict && !obs.ok {
                process::exit(3);
            }
        }
        Err(e) => {
            if as_json {
                println!("{}", serde_json::json!({ "ok": false, "error": e }));
            } else {
                eprintln!("ERR: {e}");
            }
            process::exit(1);
        }
    }
}
