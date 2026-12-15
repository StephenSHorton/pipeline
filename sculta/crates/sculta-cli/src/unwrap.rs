//! `sculta unwrap`: texel-exact UVs for a low-poly GLB.

use sculta_core::bake::PaintedMesh;
use sculta_core::export_opts::write_glb_bytes_opts_named;
use sculta_core::import::{read_glb_bytes, read_glb_bytes_with_opts, read_glb_parts};
use sculta_core::texel_uv::{unwrap_texels, unwrap_texels_to_paint, PaintGuide, TexelUvOptions, TexelUvReport};
use sculta_core::{GlbOptions, PolyMesh, Unit};
use serde_json::{json, Value};
use std::process;
use std::str::FromStr;

pub const USAGE: &str = "--in FILE.glb --out FILE.glb [--size PX] [--padding TEXELS] [--density TEXELS_PER_METRE] [--shading flat|soft] [--soft-angle DEG] [--max-stretch RATIO] [--max-span SHARE] [--rotations N] [--pack-tries N] [--lines PAINTED.glb [--ray 0.015]] [--report FILE.json]\n\n  \
--lines  The painted mesh the bake will read. Charts are turned so that lines painted on it, such as the gaps between\n           planks, run along the pixels. Charts without clear lines are turned freely, as they all are without this.\n           Never leaves more triangles without a texel, and gives up at most 3% of the texel density\n  \
--ray    The bake's: how far in front of and behind the cut to look for the paint, in metres";

fn usage_error(msg: &str) -> ! {
    eprintln!("ERR: {msg}. Run `sculta unwrap --help`.");
    process::exit(2);
}

fn number<T: FromStr>(flag: &str, value: &str) -> T {
    value.parse().unwrap_or_else(|_| usage_error(&format!("{flag} got '{value}', which is not a valid number")))
}

struct Job {
    input: String,
    output: String,
    report: Option<String>,
    /// The painted mesh whose lines the charts follow, and how far from the cut to look for it.
    lines: Option<(String, f64)>,
    /// `None` is flat; `Some(angle)` smooths across creases up to that angle.
    smooth: Option<f64>,
    options: TexelUvOptions,
}

fn parse(args: &[String]) -> Job {
    let (mut input, mut output, mut report, mut lines, mut ray) = (None, None, None, None, None);
    // Above 90 degrees, corners on thin folded parts get normals that face away from their triangle.
    let (mut soft, mut soft_angle) = (false, 90.0f64);
    let mut options = TexelUvOptions::default();
    let mut i = 1;
    while i < args.len() {
        let flag = args[i].as_str();
        if !flag.starts_with('-') {
            usage_error(&format!("unexpected argument '{flag}'"));
        }
        let value = args.get(i + 1).filter(|v| !v.starts_with("--"));
        let Some(value) = value.map(String::as_str) else { usage_error(&format!("{flag} needs a value, or is not known")) };
        match flag {
            "--in" | "-i" => input = Some(value.to_string()),
            "--out" | "-o" => output = Some(value.to_string()),
            "--report" => report = Some(value.to_string()),
            "--lines" => lines = Some(value.to_string()),
            "--ray" => ray = Some(number::<f64>(flag, value)),
            "--size" => options.size = number(flag, value),
            "--padding" => options.padding = number(flag, value),
            "--density" => options.density = Some(number(flag, value)),
            "--max-stretch" => options.max_stretch = number(flag, value),
            "--max-span" => options.max_span = number(flag, value),
            "--rotations" => options.rotations = number(flag, value),
            "--pack-tries" => options.pack_tries = number(flag, value),
            "--soft-angle" => soft_angle = number(flag, value),
            "--shading" => {
                soft = match value {
                    "flat" => false,
                    "soft" => true,
                    _ => usage_error(&format!("--shading must be flat or soft, not '{value}'")),
                }
            }
            _ => usage_error(&format!("unknown flag '{flag}'")),
        }
        i += 2;
    }
    if !(soft_angle > 0.0 && soft_angle <= 180.0) {
        usage_error("--soft-angle must be above 0 and at most 180");
    }
    if ray.is_some_and(|r| !r.is_finite() || r <= 0.0) {
        usage_error("--ray must be above 0");
    }
    if ray.is_some() && lines.is_none() {
        usage_error("--ray is for --lines");
    }
    Job {
        input: input.unwrap_or_else(|| usage_error("--in is required")),
        output: output.unwrap_or_else(|| usage_error("--out is required")),
        report,
        lines: lines.map(|l| (l, ray.unwrap_or(0.015))),
        smooth: soft.then_some(soft_angle),
        options,
    }
}

/// The JSON chunk of a GLB the reader has already accepted.
fn glb_json(bytes: &[u8]) -> Option<Value> {
    let len = u32::from_le_bytes(bytes.get(12..16)?.try_into().ok()?) as usize;
    serde_json::from_slice(bytes.get(20..20usize.checked_add(len)?)?).ok()
}

/// Triangles listed in the file, counting a mesh once per node of the active scene that uses it.
fn listed_triangles(gltf: &Value) -> Option<u64> {
    let at = |list: &str, i: u64| gltf.get(list)?.get(usize::try_from(i).ok()?);
    let scene = at("scenes", gltf.get("scene").and_then(Value::as_u64).unwrap_or(0))?;
    let mut open: Vec<u64> = scene.get("nodes")?.as_array()?.iter().filter_map(Value::as_u64).collect();
    let (mut total, mut visited) = (0u64, 0usize);
    while let Some(n) = open.pop() {
        visited += 1;
        if visited > 1_000_000 {
            return None;
        }
        let node = at("nodes", n)?;
        open.extend(node.get("children").and_then(Value::as_array).into_iter().flatten().filter_map(Value::as_u64));
        let Some(mesh) = node.get("mesh").and_then(Value::as_u64) else { continue };
        for p in at("meshes", mesh)?.get("primitives")?.as_array()? {
            if p.get("mode").and_then(Value::as_u64).unwrap_or(4) != 4 {
                return None;
            }
            let acc = p.get("indices").or_else(|| p.get("attributes")?.get("POSITION"))?.as_u64()?;
            total += at("accessors", acc)?.get("count")?.as_u64()? / 3;
        }
    }
    Some(total)
}

/// Each triangle's corner positions as the file stores them.
fn corner_bits(mesh: &PolyMesh) -> Vec<[u32; 9]> {
    mesh.faces
        .iter()
        .map(|f| {
            let mut out = [0; 9];
            for (k, &v) in f.verts.iter().take(3).enumerate() {
                for (c, x) in mesh.verts[v].to_array().into_iter().enumerate() {
                    // Adding zero turns -0 into 0; the axis swap can change a zero's sign.
                    out[3 * k + c] = (x as f32 + 0.0).to_bits();
                }
            }
            out
        })
        .collect()
}

fn run_job(job: &Job) -> Result<(TexelUvReport, Value), String> {
    let bytes = std::fs::read(&job.input).map_err(|e| format!("cannot read {}: {e}", job.input))?;
    let mut mesh = read_glb_bytes(&bytes)?;
    let gltf = glb_json(&bytes).unwrap_or(Value::Null);
    let listed = listed_triangles(&gltf);
    if let Some(n) = listed.filter(|&n| n != mesh.faces.len() as u64) {
        return Err(format!(
            "{} lists {n} triangles but {} were read; triangles whose corners coincide must be removed first",
            job.input,
            mesh.faces.len()
        ));
    }
    let name = read_glb_parts(&bytes, None).ok().and_then(|p| p.into_iter().next()).map_or_else(|| "mesh".into(), |p| p.0);

    let report = match &job.lines {
        None => unwrap_texels(&mut mesh, &job.options)?,
        Some((path, ray)) => {
            let painted = std::fs::read(path).map_err(|e| format!("cannot read {path}: {e}"))?;
            let paint = PaintedMesh::read(&painted, *ray).map_err(|e| format!("{path}: {e}"))?;
            // The bake works in the file's own axes, so look the paint up there too.
            let raw = read_glb_bytes_with_opts(&bytes, Some(false))?;
            let corners: Vec<_> = raw.faces.iter().map(|f| [0, 1, 2].map(|k| raw.verts[f.verts[k]])).collect();
            unwrap_texels_to_paint(&mut mesh, &job.options, &PaintGuide { paint: &paint, corners: &corners })?
        }
    };

    // Images were painted for the old UVs. Factors carry over as they were.
    let images_dropped = gltf.get("images").and_then(Value::as_array).map_or(0, Vec::len);
    for m in &mut mesh.materials {
        m.base_color_tex = None;
        m.emissive_tex = None;
    }
    mesh.smooth_angle_deg = job.smooth;
    let glb = write_glb_bytes_opts_named(&mesh, &GlbOptions::new(true, Unit::Meter), &name)?;

    let back = read_glb_bytes(&glb)?;
    if back.faces.len() != mesh.faces.len() || corner_bits(&back) != corner_bits(&mesh) {
        return Err("the written file does not hold the same triangles in the same order".into());
    }
    std::fs::write(&job.output, &glb).map_err(|e| format!("cannot write {}: {e}", job.output))?;

    let mut out = serde_json::to_value(&report).map_err(|e| e.to_string())?;
    out["ok"] = json!(true);
    out["input"] = json!(job.input);
    out["output"] = json!(job.output);
    out["shading"] = job.smooth.map_or_else(|| json!("flat"), |a| json!({ "soft_angle_deg": a }));
    out["old_images_dropped"] = json!(images_dropped);
    if let Some((path, ray)) = &job.lines {
        out["lines"]["paint"] = json!(path);
        out["lines"]["ray"] = json!(ray);
    }
    out["density_unit"] = json!("texels per metre");
    Ok((report, out))
}

pub fn run(args: &[String]) {
    let job = parse(args);
    let result = run_job(&job);
    if let Some(path) = &job.report {
        let body = match &result {
            Ok((_, v)) => v.clone(),
            Err(e) => json!({ "ok": false, "input": job.input, "error": e }),
        };
        if let Err(e) = std::fs::write(path, format!("{body:#}\n")) {
            eprintln!("ERR: cannot write {path}: {e}");
            process::exit(1);
        }
    }
    match result {
        Ok((r, _)) => {
            let l = &r.layout;
            crate::write_stdout_line(&format!(
                "OK {} triangles, {} charts ({} single), {:.1}% used, {:.1} texels/m (min {:.1}, max {:.1}), gap {}, {} triangles without a texel",
                r.triangles,
                l.charts,
                l.single_triangle_charts,
                l.used_share * 100.0,
                r.texel_density.median,
                r.texel_density.min,
                r.texel_density.max,
                l.min_chart_gap_texels.map_or_else(|| "n/a".into(), |g| format!("{g:.2} texels")),
                l.unowned_triangles.len(),
            ));
            if let Some(n) = &r.lines {
                let density = if n.density_cost > 0.0 { "lower" } else { "higher" };
                let by = n.density_cost.abs() * 100.0;
                let density = if by < 0.05 { "same texel density".into() } else { format!("{by:.1}% {density} texel density") };
                crate::write_stdout_line(&format!(
                    "lines: {} of {} charts ({:.1}% of the surface) turned to the paint's lines; {:.0}% of painted edges follow the pixels, {:.0}% without; {density}",
                    n.charts_lined_up,
                    l.charts,
                    n.surface_share * 100.0,
                    n.edges_on_grid * 100.0,
                    n.edges_on_grid_before * 100.0,
                ));
            }
        }
        Err(e) => {
            eprintln!("ERR: {e}");
            process::exit(1);
        }
    }
}
