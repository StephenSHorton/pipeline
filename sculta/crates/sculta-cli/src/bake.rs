//! `sculta bake`: a dense mesh's normals, occlusion and colour onto a low-poly cut.

use sculta_core::bake::{bake, BakeOptions, BakeReport, ColorPick, ColorSource, EdgeTexels, HitCounts, Layer};
use std::path::{Path, PathBuf};
use std::process;

pub const USAGE: &str = "--low CUT.glb --high DENSE.glb --out|-o MODEL.glb [--maps DIR] [--size 256] [--ray 0.015] [--relief 0.5] [--ao-rays 64] [--ao-radius M] [--ao-bias M] [--colour-bits 5] [--colour-from high|low] [--colour-pick typical|average|middle] [--edge share|own] [--layer closest|outermost] [--samples 4] [--far M] [--padding PX] [--roughness R] [--metallic M] [--json]\n\n  \
Both files must sit in the same place. Lengths are metres.\n  \
--ray          How far in front of and behind the cut to look for the dense surface\n  \
--relief       0 keeps the cut's own shading, 1 is the dense mesh's full normal\n  \
--ao-radius    How far an occluder can be (default: 40% of the cut's diagonal)\n  \
--ao-bias      How far above the surface occlusion rays start (default: 0.4% of it)\n  \
--colour-bits  Bits kept per colour channel, 1 to 8\n  \
--colour-from  low keeps the cut's own texture as it is\n  \
--colour-pick  average: the mean of a texel's samples. middle: the one in its middle, crisper but speckled.\n                 typical: the middle one unless it is a stray fleck\n  \
--edge         own: a texel holds what the triangle under its centre wants. share: the average of all that read it\n  \
--layer        Of the dense surfaces on a texel's ray that face the same way, use the one closest to the cut, or the outermost\n  \
--samples      Points per texel side, 1 to 8; what they find is averaged. 1 reads the texel's middle only\n  \
--far          Report ray hits this much further than the nearest surface (default: half of --ray)\n  \
--padding      Texels to grow past the charts (default: fill the image)\n  \
--roughness, --metallic  Use these instead of the source material's\n  \
--maps         Also write the maps as PNGs, the full-strength normal map, and report.json";

fn fail(code: i32, message: &str) -> ! {
    eprintln!("ERR: {message}");
    process::exit(code);
}

pub fn run(args: &[String]) {
    let mut opts = BakeOptions::default();
    let (mut low, mut high, mut out, mut maps) = (None, None, None, None);
    let mut as_json = false;
    let mut i = 0;
    while i < args.len() {
        let flag = args[i].as_str();
        if flag == "--json" {
            as_json = true;
            i += 1;
            continue;
        }
        if !flag.starts_with('-') {
            fail(2, &format!("unexpected argument '{flag}' for `sculta bake`. Run `sculta bake --help`."));
        }
        let text = || match super::option_value(args, i) {
            Some(v) => v,
            None => fail(2, &format!("{flag} requires a value")),
        };
        let number = || match text().parse::<f64>() {
            Ok(v) if v.is_finite() => v,
            _ => fail(2, &format!("{flag} requires a number, not '{}'", text())),
        };
        let whole = || match text().parse::<u32>() {
            Ok(v) => v,
            Err(_) => fail(2, &format!("{flag} requires a whole number, not '{}'", text())),
        };
        match flag {
            "--low" => low = Some(PathBuf::from(text())),
            "--high" => high = Some(PathBuf::from(text())),
            "--out" | "-o" => out = Some(PathBuf::from(text())),
            "--maps" => maps = Some(PathBuf::from(text())),
            "--size" => opts.size = whole(),
            "--ray" => opts.ray = number(),
            "--relief" => opts.relief = number(),
            "--ao-rays" => opts.ao_rays = whole(),
            "--ao-radius" => opts.ao_radius = Some(number()),
            "--ao-bias" => opts.ao_bias = Some(number()),
            "--colour-bits" | "--color-bits" => opts.color_bits = whole(),
            "--colour-from" | "--color-from" => {
                opts.color_from = match text() {
                    "high" => ColorSource::High,
                    "low" => ColorSource::Low,
                    other => fail(2, &format!("{flag} is high or low, not '{other}'")),
                }
            }
            "--colour-pick" | "--color-pick" => {
                opts.color_pick = match text() {
                    "average" => ColorPick::Average,
                    "middle" => ColorPick::Middle,
                    "typical" => ColorPick::Typical,
                    other => fail(2, &format!("{flag} is average, middle or typical, not '{other}'")),
                }
            }
            "--edge" => {
                opts.edge = match text() {
                    "share" => EdgeTexels::Share,
                    "own" => EdgeTexels::Own,
                    other => fail(2, &format!("--edge is own or share, not '{other}'")),
                }
            }
            "--layer" => {
                opts.layer = match text() {
                    "closest" => Layer::Closest,
                    "outermost" => Layer::Outermost,
                    other => fail(2, &format!("--layer is closest or outermost, not '{other}'")),
                }
            }
            "--samples" => opts.samples = whole(),
            "--far" => opts.far = Some(number()),
            "--padding" => opts.padding = Some(whole()),
            "--roughness" => opts.roughness = Some(number()),
            "--metallic" => opts.metallic = Some(number()),
            _ => fail(2, &format!("unknown flag '{flag}' for `sculta bake`. Run `sculta bake --help`.")),
        }
        i += 2;
    }
    let (Some(low), Some(high), Some(out)) = (low, high, out) else {
        fail(2, "`sculta bake` requires --low, --high and --out");
    };
    let read = |p: &Path| std::fs::read(p).unwrap_or_else(|e| fail(1, &format!("cannot read {}: {e}", p.display())));
    let t0 = std::time::Instant::now();
    let result = bake(&read(&low), &read(&high), &opts).unwrap_or_else(|e| fail(1, &e));
    let ms = t0.elapsed().as_secs_f64() * 1000.0;
    let write = |p: &Path, data: &[u8]| {
        if let Some(dir) = p.parent().filter(|d| !d.as_os_str().is_empty()) {
            std::fs::create_dir_all(dir).unwrap_or_else(|e| fail(1, &format!("cannot make {}: {e}", dir.display())));
        }
        std::fs::write(p, data).unwrap_or_else(|e| fail(1, &format!("cannot write {}: {e}", p.display())));
    };
    write(&out, &result.glb);
    let report = serde_json::to_string_pretty(&result.report).unwrap_or_else(|e| fail(1, &e.to_string()));
    if let Some(dir) = &maps {
        write(&dir.join("normal.png"), &result.normal_png);
        write(&dir.join("normal_full.png"), &result.normal_full_png);
        write(&dir.join("ao.png"), &result.ao_png);
        for (name, png) in [("base_color.png", &result.base_color_png), ("metallic_roughness.png", &result.metallic_roughness_png)] {
            if let Some(png) = png {
                write(&dir.join(name), png);
            }
        }
        write(&dir.join("report.json"), report.as_bytes());
    }
    let text = if as_json { report } else { format!("OK [{ms:.0}ms] {}\n{}", out.display(), summary(&result.report)) };
    super::write_stdout_line(&text);
}

fn summary(r: &BakeReport) -> String {
    let hits = |name: &str, h: &HitCounts| {
        let pc = |n: usize| 100.0 * n as f64 / h.texels.max(1) as f64;
        format!(
            "{name}: {} texels; hit {} ({:.2}%); fell back to the nearest surface {} (facing away {}, no hit {}), {} of them kept the cut's normal; \
             hit over {:.1} mm past the nearest surface {} ({:.2}%); hit over 45 deg from its normal {} ({:.2}%); no sure sample at all {}",
            h.texels,
            h.hit,
            pc(h.hit),
            h.fell_back_facing_away + h.fell_back_no_hit,
            h.fell_back_facing_away,
            h.fell_back_no_hit,
            h.no_relief,
            r.far_distance * 1000.0,
            h.far,
            pc(h.far),
            h.over_45_from_nearest,
            pc(h.over_45_from_nearest),
            h.all_samples_guessed,
        )
    };
    let e = &r.edges;
    let mut lines = vec![
        format!(
            "{} triangles, {} px, ray {:.1} mm, relief {}, {} samples per texel, {} occlusion rays, {} bits per colour channel",
            r.low_triangles, r.size, r.ray * 1000.0, r.relief, r.samples * r.samples, r.ao_rays, r.color_bits
        ),
        format!(
            "dense mesh: {} triangles, {} vertices welded to {}",
            r.dense_triangles, r.dense_vertices_read, r.dense_vertices_welded
        ),
        hits("on the charts", &r.centre),
        hits("on chart borders", &r.border),
        format!(
            "UVs: {} texels claimed twice; {} triangles without a texel centre; {} without UV area",
            r.overlapping_texels, r.triangles_without_texel, r.triangles_without_uv_area
        ),
        format!(
            "edge dots (share of surface): {:.1}% reads another triangle's texel; off by over 10 deg {:.2}% (full relief {:.2}%), over 20 deg {:.2}% (full {:.2}%), rms {:.2} deg (full {:.2})",
            100.0 * e.reads_neighbour,
            100.0 * e.relief_over_10,
            100.0 * e.full_over_10,
            100.0 * e.relief_over_20,
            100.0 * e.full_over_20,
            e.relief_rms,
            e.full_rms
        ),
        format!(
            "tangents: MikkTSpace, green up; {} vertices repeated for them, {} corners had no usable UVs",
            r.vertices_split, r.tangents_invented
        ),
        format!(
            "colour from {}; roughness {} from {}; metallic {} from {}; mean occlusion {:.3}",
            r.color_from, r.roughness, r.roughness_from, r.metallic, r.metallic_from, r.mean_ao
        ),
    ];
    lines.extend(r.warnings.iter().map(|w| format!("WARN: {w}")));
    lines.join("\n")
}
