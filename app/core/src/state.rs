//! What an asset folder holds, read from disk each time: its settings (stages/flow.json overridden by the folder's
//! settings.json, as make-asset merges them), which flow steps have their outputs, the reports in out/maps, the
//! finished model's triangle count and texture size, the export folders and any judge pictures. Every number the
//! Workbench shows comes from here; nothing is a sample.
use crate::flow::{STAGES, STEPS, stage_of};
use crate::glb::{self, GlbSummary};
use serde::Serialize;
use serde_json::{Map, Value};
use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::sync::{LazyLock, Mutex};
use std::time::{SystemTime, UNIX_EPOCH};

#[derive(Debug, Clone, Serialize)]
pub struct AssetState {
    pub path: String,
    /// The folder's name.
    pub name: String,
    /// The asset name make-asset uses for its files (setting `stem`, else the folder's name).
    pub stem: String,
    pub set: SetInfo,
    /// flow.json defaults overridden by the asset's settings.json (notes left out).
    pub settings: Value,
    pub has_settings_file: bool,
    /// Whether stages/flow.json was found; without it only the asset's own settings are known.
    pub has_flow_defaults: bool,
    pub inputs: Vec<FileInfo>,
    pub steps: Vec<StepState>,
    /// The furthest stage whose outputs are all there: reduce, bake or export (None: nothing made yet).
    pub stage: Option<String>,
    /// The reports in out/maps, by step: unspill, light (delight), match, parts, reduce, unwrap, bake (maps/half).
    pub reports: Map<String, Value>,
    /// out/<stem>.glb, the finished model (relief as set).
    pub model: Option<Model>,
    /// out/export/<stem>/asset.json.
    pub asset_json: Option<Value>,
    /// The bake's map pictures in out/maps/half.
    pub maps: Vec<FileInfo>,
    /// Judge pictures (render/*.png, drawn by stages/judge/hens.py outside make-asset).
    pub judge_pictures: Vec<FileInfo>,
    pub export: Vec<EngineOut>,
}

#[derive(Debug, Clone, Serialize)]
pub struct SetInfo {
    pub name: String,
    pub path: String,
    pub assets: Vec<SetAsset>,
}

#[derive(Debug, Clone, Serialize)]
pub struct SetAsset {
    pub name: String,
    pub path: String,
    pub stage: Option<String>,
    pub open: bool,
}

#[derive(Debug, Clone, Serialize)]
pub struct FileInfo {
    /// Path relative to the asset folder.
    pub rel: String,
    /// The setting it came from (inputs only).
    pub key: Option<String>,
    pub exists: bool,
    pub bytes: u64,
    /// Seconds since 1970, from the file's modified time.
    pub modified: Option<u64>,
    /// Picture size, for PNG and JPEG files.
    pub size: Option<(u32, u32)>,
}

#[derive(Debug, Clone, Serialize)]
pub struct StepState {
    pub step: String,
    pub stage: String,
    /// Off by the asset's settings (delight 0, no parts file, exporter not listed, verify false): make-asset skips it.
    pub on: bool,
    /// Files the step writes, relative to the asset folder. Empty for steps that only print (inspect, verify).
    pub outputs: Vec<String>,
    pub missing: Vec<String>,
    /// On, writes files, and every one is there.
    pub done: bool,
    /// The newest output's modified time.
    pub modified: Option<u64>,
}

#[derive(Debug, Clone, Serialize)]
pub struct Model {
    pub rel: String,
    pub summary: Option<GlbSummary>,
    pub error: Option<String>,
}

/// The engines game files are written for: the exporters' names, and their folders'.
pub const ENGINES: [&str; 3] = ["sbox", "unreal", "roblox"];

#[derive(Debug, Clone, Serialize)]
pub struct EngineOut {
    pub engine: String,
    pub on: bool,
    pub rel: String,
    pub files: usize,
    pub bytes: u64,
}

/// The model a version shows (its tile, and its picture in the versions list).
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct ShownModel {
    /// Relative to the asset folder.
    pub rel: String,
    pub bytes: u64,
    /// Seconds since 1970, from the file's modified time.
    pub modified: Option<u64>,
    /// Its outermost points, to frame it by (`glb::outline`); empty when the file does not say.
    pub outline: Vec<[f32; 3]>,
}

/// A model file's outline, worked out once per file: the versions list is read again on every step of a make.
fn outline_of(p: &Path, md: &std::fs::Metadata) -> Option<Vec<[f32; 3]>> {
    type Known = HashMap<PathBuf, (u64, SystemTime, Vec<[f32; 3]>)>;
    static KNOWN: LazyLock<Mutex<Known>> = LazyLock::new(Default::default);
    let modified = md.modified().ok()?;
    let mut known = KNOWN.lock().unwrap_or_else(|e| e.into_inner());
    if let Some((len, at, o)) = known.get(p)
        && *len == md.len()
        && *at == modified
    {
        return Some(o.clone());
    }
    let o = glb::outline(p).ok()?;
    known.insert(p.to_path_buf(), (md.len(), modified, o.clone()));
    Some(o)
}

/// The finished model under `out`, else the reduced cut once Reduce has written all its files. None: no model yet.
pub fn shown_model(
    asset: &Path,
    out: &str,
    settings_file: &Path,
    flow_json: Option<&Path>,
) -> Option<ShownModel> {
    let settings = merged_settings_from(settings_file, flow_json).0;
    let stem = stem_of(asset, &settings);
    let read = |rel: String| {
        let p = asset.join(&rel);
        let md = std::fs::metadata(&p).ok()?;
        Some(ShownModel {
            rel,
            bytes: md.len(),
            modified: mtime(&p),
            outline: outline_of(&p, &md)?,
        })
    };
    read(format!("{out}/{stem}.glb")).or_else(|| {
        step_outputs_in("reduce", &settings, &stem, out)
            .1
            .iter()
            .all(|r| asset.join(r).is_file())
            .then(|| read(format!("{out}/cut.glb")))?
    })
}

/// The file an edit was saved with to keep its inside parts (D61): the skin again, and what is under it.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct InsideFile {
    /// Relative to the asset folder.
    pub rel: String,
    pub bytes: u64,
    /// Seconds since 1970, from the file's modified time.
    pub modified: Option<u64>,
    /// The way the model faces, when its asset.json says so: the Half view keeps the skin of its right side.
    pub front: Option<String>,
}

/// The inside parts of the version whose outputs are under `out`. None: it was saved without any.
pub fn inside_file(asset: &Path, out: &str, stem: &str) -> Option<InsideFile> {
    let rel = format!("{out}/export/{stem}/{WITH_INSIDE}");
    let p = asset.join(&rel);
    let md = std::fs::metadata(&p).ok()?;
    (md.is_file() && md.len() > 0).then(|| InsideFile {
        rel,
        bytes: md.len(),
        modified: mtime(&p),
        front: front_beside(&p),
    })
}

/// Beside a version's master when its inside parts were kept (stages/edit/pack.py).
pub const WITH_INSIDE: &str = "with_inside.glb";

/// The way a model faces, as the asset.json beside it declares (`axes.front`); None when it does not say.
pub fn front_beside(glb: &Path) -> Option<String> {
    let doc = read_json(&glb.with_file_name("asset.json"))?;
    let f = doc["axes"]["front"].as_str()?;
    ["+z", "-z", "+x", "-x"].contains(&f).then(|| f.to_string())
}

fn mtime(p: &Path) -> Option<u64> {
    std::fs::metadata(p)
        .ok()?
        .modified()
        .ok()?
        .duration_since(UNIX_EPOCH)
        .ok()
        .map(|d| d.as_secs())
}

fn info(asset: &Path, rel: &str, key: Option<&str>) -> FileInfo {
    let p = asset.join(rel);
    let md = std::fs::metadata(&p).ok();
    let picture = rel.ends_with(".png") || rel.ends_with(".jpg") || rel.ends_with(".jpeg");
    let size = if picture && md.is_some() {
        read_head(&p).as_deref().and_then(glb::image_size)
    } else {
        None
    };
    FileInfo {
        rel: rel.to_string(),
        key: key.map(str::to_string),
        exists: md.as_ref().is_some_and(|m| m.is_file()),
        bytes: md.as_ref().map(|m| m.len()).unwrap_or(0),
        modified: mtime(&p),
        size,
    }
}

/// The first 64 KB of a file (enough for a picture's header).
fn read_head(p: &Path) -> Option<Vec<u8>> {
    use std::io::Read;
    let mut b = vec![0; 65536];
    let n = std::fs::File::open(p).ok()?.read(&mut b).ok()?;
    b.truncate(n);
    Some(b)
}

fn read_json(p: &Path) -> Option<Value> {
    serde_json::from_str(&std::fs::read_to_string(p).ok()?).ok()
}

/// flow.json's defaults overridden by the asset's settings.json, notes (keys starting with `_`) left out.
pub fn merged_settings(asset: &Path, flow_json: Option<&Path>) -> (Value, bool, bool) {
    merged_settings_from(&asset.join("settings.json"), flow_json)
}

/// flow.json's defaults (a parsed flow.json, if any) overridden by an asset's own settings, notes left out.
pub fn merge_values(defaults: Option<&Value>, own: &Value) -> Value {
    let mut s = Map::new();
    for src in [defaults, Some(own)].into_iter().flatten() {
        if let Some(m) = src.as_object() {
            for (k, v) in m {
                if !k.starts_with('_') {
                    s.insert(k.clone(), v.clone());
                }
            }
        }
    }
    Value::Object(s)
}

/// flow.json's defaults overridden by one settings file (a version's own copy, or the asset's).
pub fn merged_settings_from(file: &Path, flow_json: Option<&Path>) -> (Value, bool, bool) {
    let mut s = Map::new();
    let defaults = flow_json.and_then(read_json);
    let own = read_json(file);
    for src in [&defaults, &own].into_iter().flatten() {
        if let Some(m) = src.as_object() {
            for (k, v) in m {
                if !k.starts_with('_') {
                    s.insert(k.clone(), v.clone());
                }
            }
        }
    }
    (Value::Object(s), defaults.is_some(), own.is_some())
}

fn truthy(v: &Value) -> bool {
    match v {
        Value::Null => false,
        Value::Bool(b) => *b,
        Value::Number(n) => n.as_f64().is_some_and(|x| x != 0.0),
        Value::String(s) => !s.is_empty() && s != "0",
        _ => true,
    }
}

pub fn stem_of(asset: &Path, settings: &Value) -> String {
    settings["stem"]
        .as_str()
        .filter(|s| !s.is_empty())
        .map(str::to_string)
        .unwrap_or_else(|| {
            asset
                .file_name()
                .map(|n| n.to_string_lossy().into_owned())
                .unwrap_or_default()
        })
}

/// Whether make-asset runs a step for these settings, and the files it writes (relative to the asset folder).
/// Mirrors bin/make-asset.
pub fn step_outputs(step: &str, s: &Value, stem: &str) -> (bool, Vec<String>) {
    step_outputs_in(step, s, stem, "out")
}

/// [`step_outputs`] for outputs under `out` (relative to the asset folder): `out`, or a version's `takes/<n>`.
pub fn step_outputs_in(step: &str, s: &Value, stem: &str, out: &str) -> (bool, Vec<String>) {
    let o = |f: &str| format!("{out}/{f}");
    let export = |f: &str| format!("{out}/export/{stem}/{f}");
    let engines_on = |e: &str| {
        s["exporters"]
            .as_array()
            .is_none_or(|a| a.iter().any(|x| x == e))
    };
    let generated = s["generator"].as_str().is_some_and(|g| !g.is_empty());
    match step {
        "concept" => (
            generated && crate::models::concept_on(s),
            vec![o("concept/sheet.png"), o("concept/concept.json")],
        ),
        "generate" => (
            generated,
            vec![o("generate/source.glb"), o("generate/generate.json")],
        ),
        // source: checks every source (and may stand it on the ground); its report is not required, so an asset made
        // before the step existed still reads as made
        "source" => (true, vec![]),
        "unspill" => (
            truthy(&s["unspill"]),
            vec![o("paint_clean.glb"), o("maps/unspill.json")],
        ),
        "delight" => (
            truthy(&s["delight"]),
            vec![o("paint_unlit.glb"), o("maps/light.json")],
        ),
        // only for a generated asset with its drawing (bin/make-asset)
        "match" => (
            generated && crate::models::concept_on(s) && truthy(&s["match"]),
            vec![o("paint_matched.glb"), o("maps/match.json")],
        ),
        "parts" => (
            truthy(&s["parts"]),
            vec![
                o("paint_parts.glb"),
                o("maps/parts.json"),
                o("maps/parts.png"),
            ],
        ),
        "reduce" => (true, vec![o("cut.glb"), o("maps/reduce.json")]),
        "unwrap" => (true, vec![o("cut_uv.glb"), o("maps/unwrap.json")]),
        "bake" => (
            true,
            vec![
                o(&format!("{stem}.glb")),
                o(&format!("{stem}_full.glb")),
                o(&format!("{stem}_flat.glb")),
                o("maps/half/report.json"),
            ],
        ),
        "master" => (true, vec![export("master.glb"), export("asset.json")]),
        "sbox" | "unreal" | "roblox" => (
            engines_on(step),
            vec![export(&format!("{step}/manifest.json"))],
        ),
        "verify" => (truthy(&s["verify"]), vec![]),
        _ => (true, vec![]), // inspect: prints only
    }
}

fn steps_of(asset: &Path, s: &Value, stem: &str) -> Vec<StepState> {
    steps_in(asset, s, stem, "out")
}

fn steps_in(asset: &Path, s: &Value, stem: &str, out: &str) -> Vec<StepState> {
    STEPS
        .iter()
        .map(|step| {
            let (on, outputs) = step_outputs_in(step, s, stem, out);
            let missing: Vec<String> = outputs
                .iter()
                .filter(|r| !asset.join(r).is_file())
                .cloned()
                .collect();
            let modified = outputs.iter().filter_map(|r| mtime(&asset.join(r))).max();
            StepState {
                step: step.to_string(),
                stage: stage_of(step).unwrap_or("").to_string(),
                on,
                done: on && !outputs.is_empty() && missing.is_empty(),
                outputs,
                missing,
                modified,
            }
        })
        .collect()
}

/// The furthest stage reached: every step of it that is on and writes files has them.
pub fn reached_stage(steps: &[StepState]) -> Option<String> {
    let mut reached = None;
    for st in STAGES {
        let mine: Vec<_> = steps
            .iter()
            .filter(|s| s.stage == st && s.on && !s.outputs.is_empty())
            .collect();
        if mine.is_empty() {
            continue;
        }
        if mine.iter().all(|s| s.done) {
            reached = Some(st.to_string());
        } else {
            break;
        }
    }
    reached
}

/// Is this folder an asset folder? It has a settings.json or a shape.glb.
pub fn looks_like_asset(p: &Path) -> bool {
    p.join("settings.json").is_file() || p.join("shape.glb").exists()
}

fn set_of(asset: &Path, flow_json: Option<&Path>) -> SetInfo {
    let parent = asset
        .parent()
        .map(Path::to_path_buf)
        .unwrap_or_else(|| PathBuf::from("/"));
    let mut assets: Vec<SetAsset> = std::fs::read_dir(&parent)
        .into_iter()
        .flatten()
        .flatten()
        .map(|e| e.path())
        .filter(|p| p.is_dir() && (looks_like_asset(p) || p == asset))
        .map(|p| {
            let (s, _, _) = merged_settings(&p, flow_json);
            let stem = stem_of(&p, &s);
            SetAsset {
                name: p
                    .file_name()
                    .map(|n| n.to_string_lossy().into_owned())
                    .unwrap_or_default(),
                path: p.display().to_string(),
                stage: reached_stage(&steps_of(&p, &s, &stem)),
                open: p == asset,
            }
        })
        .collect();
    assets.sort_by(|a, b| a.name.cmp(&b.name));
    SetInfo {
        name: parent
            .file_name()
            .map(|n| n.to_string_lossy().into_owned())
            .unwrap_or_default(),
        path: parent.display().to_string(),
        assets,
    }
}

fn list_pictures(asset: &Path, sub: &str) -> Vec<FileInfo> {
    let mut v: Vec<FileInfo> = std::fs::read_dir(asset.join(sub))
        .into_iter()
        .flatten()
        .flatten()
        .filter_map(|e| {
            let n = e.file_name().to_string_lossy().into_owned();
            (n.ends_with(".png") && e.path().is_file())
                .then(|| info(asset, &format!("{sub}/{n}"), None))
        })
        .collect();
    v.sort_by(|a, b| a.rel.cmp(&b.rel));
    v
}

fn dir_totals(p: &Path) -> (usize, u64) {
    let mut n = (0, 0);
    for e in std::fs::read_dir(p).into_iter().flatten().flatten() {
        let path = e.path();
        if path.is_dir() {
            let (a, b) = dir_totals(&path);
            n = (n.0 + a, n.1 + b);
        } else if let Ok(m) = e.metadata() {
            n = (n.0 + 1, n.1 + m.len());
        }
    }
    n
}

/// Read an asset folder's whole state.
pub fn read_state(asset: &Path, flow_json: Option<&Path>) -> crate::Result<AssetState> {
    read_state_in(asset, "out", &asset.join("settings.json"), flow_json)
}

/// An asset's state with its outputs under `out` (relative to the asset folder) and its settings from
/// `settings_file`: the old single `out/` with the asset's settings.json, or one version's `takes/<n>` with that
/// version's settings copy. Paths in the state stay relative to the asset folder.
pub fn read_state_in(
    asset: &Path,
    out: &str,
    settings_file: &Path,
    flow_json: Option<&Path>,
) -> crate::Result<AssetState> {
    if !asset.is_dir() {
        return Err(format!("no such folder: {}", asset.display()));
    }
    let (settings, has_flow_defaults, has_settings_file) =
        merged_settings_from(settings_file, flow_json);
    let stem = stem_of(asset, &settings);
    let steps = steps_in(asset, &settings, &stem, out);

    let inputs = ["shape", "paint", "photo", "parts"]
        .iter()
        .filter_map(|k| settings[*k].as_str().map(|rel| info(asset, rel, Some(k))))
        .collect();

    let mut reports = Map::new();
    for (key, rel) in [
        ("unspill", "maps/unspill.json"),
        ("light", "maps/light.json"),
        ("match", "maps/match.json"),
        ("parts", "maps/parts.json"),
        ("reduce", "maps/reduce.json"),
        ("unwrap", "maps/unwrap.json"),
        ("bake", "maps/half/report.json"),
    ] {
        if let Some(v) = read_json(&asset.join(out).join(rel)) {
            reports.insert(key.into(), v);
        }
    }

    let model_rel = format!("{out}/{stem}.glb");
    let model =
        asset
            .join(&model_rel)
            .is_file()
            .then(|| match glb::read(&asset.join(&model_rel)) {
                Ok(s) => Model {
                    rel: model_rel.clone(),
                    summary: Some(s),
                    error: None,
                },
                Err(e) => Model {
                    rel: model_rel.clone(),
                    summary: None,
                    error: Some(e),
                },
            });

    let export = ENGINES
        .iter()
        .map(|e| {
            let rel = format!("{out}/export/{stem}/{e}");
            let (files, bytes) = dir_totals(&asset.join(&rel));
            EngineOut {
                engine: e.to_string(),
                on: step_outputs_in(e, &settings, &stem, out).0,
                rel,
                files,
                bytes,
            }
        })
        .collect();

    Ok(AssetState {
        path: asset.display().to_string(),
        name: asset
            .file_name()
            .map(|n| n.to_string_lossy().into_owned())
            .unwrap_or_default(),
        set: set_of(asset, flow_json),
        stage: reached_stage(&steps),
        stem: stem.clone(),
        has_settings_file,
        has_flow_defaults,
        inputs,
        steps,
        reports,
        model,
        asset_json: read_json(&asset.join(format!("{out}/export/{stem}/asset.json"))),
        maps: list_pictures(asset, &format!("{out}/maps/half")),
        judge_pictures: list_pictures(asset, "render"),
        export,
        settings,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    fn flow(dir: &Path) -> PathBuf {
        let f = dir.join("flow.json");
        fs::write(
            &f,
            r#"{"_about":"x","stem":null,"shape":"shape.glb","paint":"paint.glb","photo":"photo.png","unspill":1,
                "delight":0,"parts":null,"faces":1107,"size":256,"exporters":["sbox","unreal","roblox"],"verify":false}"#,
        )
        .unwrap();
        f
    }

    fn touch(p: &Path, b: &[u8]) {
        fs::create_dir_all(p.parent().unwrap()).unwrap();
        fs::write(p, b).unwrap();
    }

    #[test]
    fn settings_merge_like_make_asset() {
        let d = tempfile::tempdir().unwrap();
        let f = flow(d.path());
        let a = d.path().join("set/hen");
        touch(
            &a.join("settings.json"),
            br#"{"stem":"hen","delight":1,"_delight_note":"n","faces":900}"#,
        );
        let (s, defaults, own) = merged_settings(&a, Some(&f));
        assert!(defaults && own);
        assert_eq!(s["faces"], 900);
        assert_eq!(s["size"], 256);
        assert_eq!(s["delight"], 1);
        assert!(s.get("_about").is_none() && s.get("_delight_note").is_none());
        assert_eq!(stem_of(&a, &s), "hen");
        let (s2, _, _) = merged_settings(&d.path().join("set/other"), Some(&f));
        assert_eq!(stem_of(&d.path().join("set/other"), &s2), "other");
    }

    #[test]
    fn steps_follow_the_settings() {
        let s = serde_json::json!({"unspill": 1, "delight": 0, "parts": null, "exporters": ["roblox"], "verify": false});
        assert!(step_outputs("unspill", &s, "hen").0);
        assert!(!step_outputs("delight", &s, "hen").0);
        // match: a generated asset with its drawing, and turned on
        assert!(!step_outputs("match", &s, "hen").0);
        let m = |v: &str| step_outputs("match", &serde_json::from_str(v).unwrap(), "hen").0;
        assert!(m(r#"{"generator": "trellis2", "concept": 1, "match": 1}"#));
        assert!(!m(r#"{"generator": "trellis2", "concept": 1, "match": 0}"#));
        assert!(!m(r#"{"generator": "trellis2", "concept": 0, "match": 1}"#));
        assert!(!m(r#"{"generator": null, "concept": 1, "match": 1}"#));
        assert!(!step_outputs("parts", &s, "hen").0);
        assert!(!step_outputs("sbox", &s, "hen").0);
        assert!(step_outputs("roblox", &s, "hen").0);
        assert!(!step_outputs("verify", &s, "hen").0);
        assert_eq!(step_outputs("bake", &s, "hen").1[0], "out/hen.glb");
        assert_eq!(
            step_outputs("master", &s, "hen").1,
            ["out/export/hen/master.glb", "out/export/hen/asset.json"]
        );
    }

    #[test]
    fn state_of_a_half_made_asset() {
        let d = tempfile::tempdir().unwrap();
        let f = flow(d.path());
        let a = d.path().join("birds/hen");
        touch(&a.join("settings.json"), br#"{"stem":"hen"}"#);
        touch(&a.join("photo.png"), &crate::glb::test_glb(1, 3, 4)[..0]);
        touch(&d.path().join("birds/cow/shape.glb"), b"x");
        fs::create_dir_all(d.path().join("birds/not-an-asset")).unwrap();
        // unspill, reduce and unwrap done; bake half done
        for r in [
            "out/paint_clean.glb",
            "out/cut.glb",
            "out/cut_uv.glb",
            "out/hen_full.glb",
        ] {
            touch(&a.join(r), b"x");
        }
        touch(
            &a.join("out/maps/unspill.json"),
            br#"{"changed_share":0.07}"#,
        );
        touch(
            &a.join("out/maps/reduce.json"),
            br#"{"result":{"triangles":1106,"input_triangles":79982}}"#,
        );
        touch(&a.join("out/maps/unwrap.json"), br#"{"charts":44}"#);
        touch(
            &a.join("out/hen.glb"),
            &crate::glb::test_glb(1106, 3318, 256),
        );
        touch(
            &a.join("render/three_light.png"),
            &crate::glb::test_glb(0, 0, 0)[..0],
        );

        let st = read_state(&a, Some(&f)).unwrap();
        assert_eq!(st.stem, "hen");
        assert_eq!(st.stage.as_deref(), Some("reduce"));
        let step = |n: &str| st.steps.iter().find(|s| s.step == n).unwrap();
        assert!(step("unspill").done && step("reduce").done && step("unwrap").done);
        assert!(!step("delight").on && !step("delight").done);
        assert!(!step("bake").done);
        assert_eq!(
            step("bake").missing,
            ["out/hen_flat.glb", "out/maps/half/report.json"]
        );
        assert_eq!(st.reports["reduce"]["result"]["triangles"], 1106);
        assert!(st.reports.get("bake").is_none());
        let m = st.model.unwrap().summary.unwrap();
        assert_eq!((m.triangles, m.textures[0].width), (1106, 256));
        assert_eq!(st.judge_pictures[0].rel, "render/three_light.png");
        assert!(
            st.inputs
                .iter()
                .find(|i| i.key.as_deref() == Some("photo"))
                .unwrap()
                .exists
        );
        assert!(
            !st.inputs
                .iter()
                .find(|i| i.key.as_deref() == Some("shape"))
                .unwrap()
                .exists
        );
        // the set is the parent folder's asset folders
        assert_eq!(st.set.name, "birds");
        let names: Vec<_> = st
            .set
            .assets
            .iter()
            .map(|x| (x.name.as_str(), x.open))
            .collect();
        assert_eq!(names, [("cow", false), ("hen", true)]);
        assert!(st.export.iter().all(|e| e.files == 0 && e.on));
    }

    #[test]
    fn a_version_shows_its_model_else_its_cut() {
        let d = tempfile::tempdir().unwrap();
        let f = flow(d.path());
        let a = d.path().join("hen");
        let own = a.join("takes/1/settings.json");
        touch(&own, br#"{"stem":"hen"}"#);
        let shown = || shown_model(&a, "takes/1", &own, Some(&f));
        assert_eq!(shown(), None);
        // a cut whose step has not finished writing is not shown yet
        touch(
            &a.join("takes/1/cut.glb"),
            &crate::glb::test_glb(9, 27, 256),
        );
        assert_eq!(shown(), None);
        touch(&a.join("takes/1/maps/reduce.json"), b"{}");
        assert_eq!(shown().unwrap().rel, "takes/1/cut.glb");
        // a finished model that cannot be read leaves the cut
        touch(&a.join("takes/1/hen.glb"), b"x");
        assert_eq!(shown().unwrap().rel, "takes/1/cut.glb");
        touch(
            &a.join("takes/1/hen.glb"),
            &crate::glb::test_glb(9, 27, 256),
        );
        let m = shown().unwrap();
        assert_eq!((m.rel.as_str(), m.outline), ("takes/1/hen.glb", vec![]));
        assert!(m.modified.is_some() && m.bytes > 20);
    }

    #[test]
    fn a_version_kept_with_its_inside_parts_names_their_file() {
        let d = tempfile::tempdir().unwrap();
        let a = d.path().join("dog");
        let file = || inside_file(&a, "takes/2", "dog");
        touch(&a.join("takes/2/export/dog/master.glb"), b"x");
        assert_eq!(file(), None);
        touch(&a.join("takes/2/export/dog/with_inside.glb"), b"both");
        let f = file().unwrap();
        assert_eq!(
            (f.rel.as_str(), f.bytes, f.front),
            ("takes/2/export/dog/with_inside.glb", 4, None)
        );
        let json = a.join("takes/2/export/dog/asset.json");
        for (says, front) in [("-z", Some("-z")), ("up", None)] {
            touch(
                &json,
                format!(r#"{{"axes": {{"front": "{says}"}}}}"#).as_bytes(),
            );
            assert_eq!(file().unwrap().front.as_deref(), front);
        }
    }

    #[test]
    fn finished_export_reaches_export() {
        let d = tempfile::tempdir().unwrap();
        let f = flow(d.path());
        let a = d.path().join("hen");
        touch(&a.join("settings.json"), br#"{"stem":"hen","unspill":0}"#);
        for r in [
            "out/cut.glb",
            "out/maps/reduce.json",
            "out/cut_uv.glb",
            "out/maps/unwrap.json",
            "out/hen.glb",
            "out/hen_full.glb",
            "out/hen_flat.glb",
            "out/maps/half/report.json",
            "out/export/hen/master.glb",
            "out/export/hen/asset.json",
            "out/export/hen/sbox/manifest.json",
            "out/export/hen/unreal/manifest.json",
            "out/export/hen/roblox/manifest.json",
            "out/export/hen/roblox/hen.glb",
        ] {
            touch(&a.join(r), b"{}");
        }
        let st = read_state(&a, Some(&f)).unwrap();
        assert_eq!(st.stage.as_deref(), Some("export"));
        let rb = st.export.iter().find(|e| e.engine == "roblox").unwrap();
        assert_eq!((rb.files, rb.bytes), (2, 4));
    }

    #[test]
    fn missing_folder_is_an_error() {
        assert!(read_state(Path::new("/no/such/asset/folder"), None).is_err());
    }
}
