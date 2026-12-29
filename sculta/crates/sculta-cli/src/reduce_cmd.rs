//! `sculta reduce`: cut a dense mesh down to a small triangle budget while keeping its outline.

use sculta_core::reduce::{reduce_mesh_watched, HoldSpec, ReduceOptions, RingSpec};
use std::path::Path;

pub const USAGE: &str = "--in DENSE.(glb|obj|stl) --faces N --out CUT.(glb|obj|stl) [--report JSON] \
[--silhouette W] [--views N] [--thin P] [--thin-size S] [--thin-cap X] [--dent S] [--dent-sky X] [--slit S] [--tilt S] [--hidden X] [--crumb S] [--hole S] \
[--tunnel S] [--round S] [--max-fold DEG] [--min-shape Q] [--refine N] [--rings FILE] [--keep-pieces] [--steps DIR] [--json]\n\n  \
Sizes (S) are shares of the bounding box diagonal.\n  \
--silhouette  weight of the outline over all viewing directions; 1 = as much as the whole surface, 0 = off\n  \
--thin        extra weight for thin parts, (thin-size / thickness)^P, at most --thin-cap; 0 = off\n  \
--dent        fill dents narrower than about this before reducing; the bake still sees them; 0 = off\n  \
--dent-sky    a dent is where this share of the sky or less is seen; a right-angled groove sees half\n  \
--slit        cost of an inward fold past 90 degrees during refinement, as if its surroundings were this far off; 0 = off\n  \
--tilt        cost of surface that faces another way than the dense mesh under it, as if it were this far off; 0 = off\n  \
--hidden      take out surface that sees less of the sky than this share, such as inner skins; 0 = off\n  \
--crumb --hole --tunnel  drop loose bits, fill holes and close tunnels smaller than this\n  \
              (a loose bit up to 2.5 crumbs long goes too when all of it lies within 1.25 crumbs of the body)\n  \
--round       give round parts (wheels, posts, barrels) even sides first: as many (8 to 16) as keep each side within\n  \
              S of its circle at 1,000 triangles (a wider gap at fewer triangles, by the square root); 0 = off\n  \
--refine      rounds of refitting, edge flips and triangle moves after the collapse\n  \
--rings       keep loops of edges where the model bends: a JSON file {\"rings\": [{\"at\": [x, y, z], \"normal\": [x, y, z],\n  \
              \"reach\": R, \"sides\": N}], \"hold\": [{\"a\": [x, y, z], \"b\": [x, y, z], \"radius\": R, \"weight\": W}]}, in glTF's axes\n  \
              (Y up) and the model's units. A ring goes round `at`, no further from it than `reach`, with at least N sides;\n  \
              surface within `radius` of a hold's line weighs W times as much\n  \
--keep-pieces never drop a whole piece, even when the pieces alone need more than --faces\n  \
--steps       save the mesh after each pass to this folder, and print what each pass took";

fn number<T: std::str::FromStr>(flag: &str, value: &str) -> Result<T, String> {
    value.parse().map_err(|_| format!("{flag} got '{value}', which is not a valid number"))
}

/// The loops and holds of a `--rings` file, turned from glTF's axes (Y up) to ours (Z up, front -Y).
fn read_rings(path: &str) -> Result<(Vec<RingSpec>, Vec<HoldSpec>), String> {
    let bad = |what: &str| format!("--rings {path}: {what}");
    let text = std::fs::read_to_string(path).map_err(|e| bad(&e.to_string()))?;
    let doc: serde_json::Value = serde_json::from_str(&text).map_err(|e| bad(&e.to_string()))?;
    let list = |key: &str| match doc.get(key) {
        None => Ok(Vec::new()),
        Some(v) => v.as_array().cloned().ok_or_else(|| bad(&format!("{key} must be a list"))),
    };
    let place = |v: &serde_json::Value, key: &str| -> Result<[f64; 3], String> {
        let a: Vec<f64> = v[key].as_array().map(|a| a.iter().filter_map(serde_json::Value::as_f64).collect()).unwrap_or_default();
        if let [x, y, z] = a[..] { Ok([x, -z, y]) } else { Err(bad(&format!("{key} must be three numbers"))) }
    };
    let size = |v: &serde_json::Value, key: &str| v[key].as_f64().ok_or_else(|| bad(&format!("{key} must be a number")));
    let rings = list("rings")?
        .iter()
        .map(|r| {
            let sides = r["sides"].as_u64().ok_or_else(|| bad("sides must be a whole number"))? as usize;
            Ok(RingSpec { at: place(r, "at")?, normal: place(r, "normal")?, reach: size(r, "reach")?, sides })
        })
        .collect::<Result<_, String>>()?;
    let holds = list("hold")?
        .iter()
        .map(|h| Ok(HoldSpec { a: place(h, "a")?, b: place(h, "b")?, radius: size(h, "radius")?, weight: size(h, "weight")? }))
        .collect::<Result<_, String>>()?;
    Ok((rings, holds))
}

/// Run the command. An error carries the process exit code: 2 for bad usage, 1 for a failed run.
pub fn run(args: &[String]) -> Result<String, (i32, String)> {
    let usage = |e: String| (2, e);
    let mut opts = ReduceOptions::default();
    let (mut input, mut out, mut report, mut faces, mut steps, mut json) = (None, None, None, None, None, false);
    let mut i = 0;
    while i < args.len() {
        let flag = args[i].as_str();
        match flag {
            "--keep-pieces" => opts.drop_pieces = false,
            "--json" => json = true,
            _ => {
                let known = [
                    "--in", "--out", "-o", "--report", "--steps", "--faces", "--silhouette", "--views", "--thin", "--thin-size",
                    "--thin-cap", "--dent", "--dent-sky", "--slit", "--tilt", "--hidden", "--crumb", "--hole", "--tunnel", "--round", "--max-fold", "--min-shape", "--refine", "--rings",
                ];
                if !known.contains(&flag) {
                    return Err(usage(format!("unknown argument '{flag}' for `sculta reduce`. Run `sculta help reduce`.")));
                }
                i += 1;
                let value = args.get(i).ok_or_else(|| usage(format!("{flag} requires a value")))?;
                match flag {
                    "--in" => input = Some(value.clone()),
                    "--out" | "-o" => out = Some(value.clone()),
                    "--report" => report = Some(value.clone()),
                    "--steps" => steps = Some(value.clone()),
                    "--rings" => (opts.rings, opts.holds) = read_rings(value).map_err(usage)?,
                    "--faces" => faces = Some(number(flag, value).map_err(usage)?),
                    "--silhouette" => opts.silhouette = number(flag, value).map_err(usage)?,
                    "--views" => opts.views = number(flag, value).map_err(usage)?,
                    "--thin" => opts.thin = number(flag, value).map_err(usage)?,
                    "--thin-size" => opts.thin_size = number(flag, value).map_err(usage)?,
                    "--thin-cap" => opts.thin_cap = number(flag, value).map_err(usage)?,
                    "--dent" => opts.dent = number(flag, value).map_err(usage)?,
                    "--dent-sky" => opts.dent_sky = number(flag, value).map_err(usage)?,
                    "--slit" => opts.slit = number(flag, value).map_err(usage)?,
                    "--tilt" => opts.tilt = number(flag, value).map_err(usage)?,
                    "--hidden" => opts.hidden = number(flag, value).map_err(usage)?,
                    "--crumb" => opts.crumb = number(flag, value).map_err(usage)?,
                    "--hole" => opts.hole = number(flag, value).map_err(usage)?,
                    "--tunnel" => opts.tunnel = number(flag, value).map_err(usage)?,
                    "--round" => opts.round = number(flag, value).map_err(usage)?,
                    "--max-fold" => opts.max_fold = number(flag, value).map_err(usage)?,
                    "--min-shape" => opts.min_shape = number(flag, value).map_err(usage)?,
                    _ => opts.refine = number(flag, value).map_err(usage)?,
                }
            }
        }
        i += 1;
    }
    let need = |v: Option<String>, flag: &str| v.ok_or_else(|| usage(format!("`sculta reduce` requires {flag}")));
    let (input, out) = (need(input, "--in")?, need(out, "--out")?);
    opts.faces = faces.ok_or_else(|| usage("`sculta reduce` requires --faces".into()))?;

    let fail = |e: String| (1, e);
    let mesh = sculta_core::import::import_mesh(Path::new(&input)).map_err(fail)?;
    let start = std::time::Instant::now();
    let (mut count, mut trouble) = (0, None);
    let mut save = |name: &str, m: &sculta_core::PolyMesh| {
        let Some(dir) = &steps else { return };
        eprintln!("[{:>9.1} s] {name}: {} triangles", start.elapsed().as_secs_f64(), m.faces.len());
        let path = Path::new(dir).join(format!("{count:02}-{name}-{}.glb", m.faces.len()));
        count += 1;
        if let Err(e) = std::fs::create_dir_all(dir).map_err(|e| e.to_string()).and_then(|()| sculta_core::export::export_mesh(m, &path).map(|_| ())) {
            trouble = Some(e);
        }
    };
    let watch: Option<sculta_core::reduce::Watch> = if steps.is_some() { Some(&mut save) } else { None };
    let (cut, rep) = reduce_mesh_watched(&mesh, &opts, 1, watch).map_err(fail)?;
    if let Some(e) = trouble {
        return Err(fail(format!("cannot save a step: {e}")));
    }
    let ms = start.elapsed().as_secs_f64() * 1000.0;
    sculta_core::export::export_mesh(&cut, Path::new(&out)).map_err(fail)?;
    let full = serde_json::json!({ "ok": true, "elapsed_ms": ms, "in": input, "out": out, "options": opts, "result": rep });
    if let Some(path) = report {
        std::fs::write(&path, format!("{full:#}\n")).map_err(|e| fail(format!("cannot write {path}: {e}")))?;
    }
    if json {
        return Ok(full.to_string());
    }
    let mut text = format!(
        "OK [{ms:.0}ms] {} -> {} triangles ({} asked), {} piece(s); closed {} tunnels, filled {} holes, dropped {} crumbs, cut {} bumps; \
         open edges {}, crowded edges {}, crossing triangles {}, folds {}, slivers {}",
        rep.input_triangles, rep.triangles, opts.faces, rep.pieces, rep.tunnels_closed, rep.holes_filled,
        rep.crumbs_dropped, rep.bumps_cut, rep.open_edges, rep.crowded_edges, rep.crossing_triangles, rep.folded_edges, rep.slivers
    );
    for p in &rep.round_parts {
        text += &format!(
            "\nmade a round part {}-sided{}{}: radius {:.1}% of the diagonal, {:.1}% long, axis ({:.0}, {:.0}, {:.0})",
            p.sides,
            match p.flat_ends {
                0 => "",
                1 => ", one end flat",
                _ => ", both ends flat",
            },
            match p.held_ends {
                0 => "",
                1 => ", one end left as it was (something goes on from it)",
                _ => ", both ends left as they were (something goes on from them)",
            },
            p.radius * 100.0,
            p.length * 100.0,
            p.axis[0],
            p.axis[1],
            p.axis[2]
        );
    }
    if !rep.rings.is_empty() {
        let kept: Vec<String> = rep.rings.iter().filter(|r| r.sides > 0).map(|r| r.sides.to_string()).collect();
        text += &format!("\nkept {} of {} rings of edges, sides {}", kept.len(), rep.rings.len(), kept.join(" "));
        for (i, r) in rep.rings.iter().enumerate().filter(|(_, r)| r.sides == 0) {
            text += &format!("\nring {} was not made: {}", i + 1, r.why.as_deref().unwrap_or("an edge of it was lost"));
        }
    }
    if rep.specks_dropped > 0 {
        text += &format!(
            "\ndropped {} loose speck(s) lying on the body, the largest {:.1}% of the diagonal",
            rep.specks_dropped, rep.largest_speck * 100.0
        );
    }
    if rep.pieces_dropped > 0 {
        text += &format!("\nWARN: dropped {} whole pieces to reach the count ({:.2}% of the area)", rep.pieces_dropped, rep.dropped_area_share * 100.0);
    }
    if rep.guards_loosened > 1 {
        text += &format!("\nWARN: {} collapses needed looser guards, some of them against self-crossings", rep.loosened);
    } else if rep.loosened > 0 {
        text += &format!("\n{} collapses in tight spots let a thin triangle or a sharp fold through", rep.loosened);
    }
    if !rep.reached {
        text += &format!("\nWARN: stopped above the count; the {} pieces need at least {} triangles", rep.pieces, rep.floor);
    }
    Ok(text)
}
