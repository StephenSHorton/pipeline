//! The model registry, `stages/models.json` (docs/generator.md section 3): every model Pipeline can use, the
//! licence text each one needs accepted (bundled in `licences/`, pinned by sha256) and its files, pinned by size and
//! sha256. Also which models a make needs (section 5.2).
use serde::{Deserialize, Serialize};
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::path::{Path, PathBuf};

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Licence {
    pub name: String,
    pub url: String,
    /// The bundled text, relative to the Pipeline checkout (`licences/<file>`).
    pub text: String,
    pub sha256: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ModelFile {
    /// A sub-folder of the models folder. Every file of one folder ends up under one root.
    pub folder: String,
    /// The path inside that folder.
    pub dest: String,
    pub repo: String,
    pub revision: String,
    /// The path inside the repo at that revision.
    pub path: String,
    pub size: u64,
    pub sha256: String,
}

impl ModelFile {
    /// The install record's key: `<folder>/<dest>`.
    pub fn key(&self) -> String {
        format!("{}/{}", self.folder, self.dest)
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Model {
    pub id: String,
    pub name: String,
    #[serde(rename = "for")]
    pub for_: String,
    pub steps: Vec<String>,
    pub licence: Licence,
    pub accept: bool,
    #[serde(default)]
    pub source_note: Option<String>,
    pub files: Vec<ModelFile>,
}

impl Model {
    /// The name's first word, for one-line messages ("DINOv3", "BiRefNet").
    pub fn short_name(&self) -> &str {
        self.name.split_whitespace().next().unwrap_or(&self.id)
    }

    pub fn size_bytes(&self) -> u64 {
        self.files.iter().map(|f| f.size).sum()
    }

    /// The folders this model's files go in, in registry order, each once.
    pub fn folders(&self) -> Vec<&str> {
        let mut out: Vec<&str> = vec![];
        for f in &self.files {
            if !out.contains(&f.folder.as_str()) {
                out.push(&f.folder);
            }
        }
        out
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Registry {
    pub version: u32,
    pub base_url: String,
    pub models: Vec<Model>,
}

/// The steps a model may name (bin/make-asset's).
const STEPS: [&str; 3] = ["concept", "generate", "delight"];

fn hex64(s: &str) -> bool {
    s.len() == 64
        && s.bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

/// A relative path with no `..`, no empty part and no leading `/`.
fn clean_rel(s: &str) -> bool {
    !s.is_empty()
        && !s.starts_with('/')
        && !s.contains('\\')
        && s.split('/').all(|p| !p.is_empty() && p != "." && p != "..")
}

fn id_ok(s: &str) -> bool {
    !s.is_empty()
        && s.bytes()
            .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'-')
}

impl Registry {
    pub fn parse(text: &str) -> crate::Result<Registry> {
        let r: Registry =
            serde_json::from_str(text).map_err(|e| format!("stages/models.json: {e}"))?;
        r.check()?;
        Ok(r)
    }

    pub fn load(path: &Path) -> crate::Result<Registry> {
        let t = std::fs::read_to_string(path)
            .map_err(|e| format!("the model list {}: {e}", path.display()))?;
        Registry::parse(&t)
    }

    /// The rules of docs/generator.md 3.1, each broken one named.
    pub fn check(&self) -> crate::Result<()> {
        let bad = |m: String| Err(format!("stages/models.json: {m}"));
        if self.version != 1 {
            return bad(format!("version {} is not 1", self.version));
        }
        if !self.base_url.starts_with("https://") {
            return bad("base_url must be https".into());
        }
        let mut ids = std::collections::HashSet::new();
        let mut keys = std::collections::HashSet::new();
        for m in &self.models {
            if !id_ok(&m.id) {
                return bad(format!(
                    "id {:?}: lower-case letters, digits and - only",
                    m.id
                ));
            }
            if !ids.insert(m.id.as_str()) {
                return bad(format!("{} is listed twice", m.id));
            }
            if m.steps.is_empty() || m.steps.iter().any(|s| !STEPS.contains(&s.as_str())) {
                return bad(format!("{}: steps must name {}", m.id, STEPS.join(", ")));
            }
            if !m.licence.text.starts_with("licences/") || !clean_rel(&m.licence.text) {
                return bad(format!("{}: the licence text must be in licences/", m.id));
            }
            if !hex64(&m.licence.sha256) {
                return bad(format!("{}: licence sha256 is not 64 hex digits", m.id));
            }
            if !m.accept {
                // docs/generator.md 3.2: every model needs an accept
                return bad(format!("{}: every model needs \"accept\": true", m.id));
            }
            if m.files.is_empty() {
                return bad(format!("{} has no files", m.id));
            }
            for f in &m.files {
                if !id_ok(&f.folder) {
                    return bad(format!(
                        "{}: folder {:?} must be one plain name",
                        m.id, f.folder
                    ));
                }
                if !clean_rel(&f.dest) || !clean_rel(&f.path) {
                    return bad(format!("{}: bad path {:?} / {:?}", m.id, f.dest, f.path));
                }
                if !hex64(&f.sha256) {
                    return bad(format!("{}: {} sha256 is not 64 hex digits", m.id, f.dest));
                }
                if f.repo.split('/').count() != 2 || !clean_rel(&f.repo) {
                    return bad(format!("{}: repo {:?} is not owner/name", m.id, f.repo));
                }
                if f.revision.len() != 40 || !f.revision.bytes().all(|b| b.is_ascii_hexdigit()) {
                    return bad(format!("{}: revision must be a full commit", m.id));
                }
                if !keys.insert(f.key()) {
                    return bad(format!("{} is listed twice", f.key()));
                }
            }
        }
        Ok(())
    }

    pub fn get(&self, id: &str) -> crate::Result<&Model> {
        self.models
            .iter()
            .find(|m| m.id == id)
            .ok_or_else(|| format!("no model called {id}"))
    }

    /// The download address of one file.
    pub fn url(&self, base: &str, f: &ModelFile) -> String {
        format!(
            "{}/{}/resolve/{}/{}",
            base.trim_end_matches('/'),
            f.repo,
            f.revision,
            f.path
        )
    }
}

pub fn sha256_hex(bytes: &[u8]) -> String {
    hex(&Sha256::digest(bytes))
}

pub fn hex(b: &[u8]) -> String {
    b.iter().map(|x| format!("{x:02x}")).collect()
}

/// The bundled licence text of a model, checked against the registry's sha256. A changed file is refused: it is
/// never shown or accepted.
pub fn licence_text(root: &Path, m: &Model) -> crate::Result<String> {
    let p = root.join(&m.licence.text);
    let bytes = std::fs::read(&p).map_err(|e| {
        format!(
            "{}: its licence text {} could not be read ({e})",
            m.name, m.licence.text
        )
    })?;
    if sha256_hex(&bytes) != m.licence.sha256 {
        return Err(format!(
            "{}: the bundled licence text {} is not the one Pipeline lists (sha256)",
            m.name, m.licence.text
        ));
    }
    String::from_utf8(bytes).map_err(|_| format!("{} is not UTF-8 text", m.licence.text))
}

/// The registry and the licences beside it, from a Pipeline checkout.
pub fn registry_path(root: &Path) -> PathBuf {
    root.join("stages/models.json")
}

fn on(v: &Value) -> bool {
    match v {
        Value::Null => false,
        Value::Bool(b) => *b,
        Value::Number(n) => n.as_f64().is_some_and(|x| x != 0.0),
        Value::String(s) => !s.is_empty() && s != "0",
        _ => true,
    }
}

/// The asset's generator (`"trellis2"`), if one is set.
pub fn generator(merged: &Value) -> Option<&str> {
    merged["generator"].as_str().filter(|g| !g.is_empty())
}

/// Concept is on unless the settings say 0 (flow.json's default is 1).
pub fn concept_on(merged: &Value) -> bool {
    merged.get("concept").is_none_or(on)
}

/// Delight is off only for null, a missing value or the number 0. Anything else counts as on, so a value this file and
/// bin/make-asset might read differently ("1", true) never slips past the Marigold accept.
pub fn delight_on(merged: &Value) -> bool {
    match &merged["delight"] {
        Value::Null => false,
        Value::Number(n) => n.as_f64() != Some(0.0),
        _ => true,
    }
}

/// `delight` must be null or a plain JSON number from 0 to 1: bin/make-asset refuses the rest by the same rule.
pub fn check_delight(merged: &Value) -> crate::Result<()> {
    match &merged["delight"] {
        Value::Null => Ok(()),
        Value::Number(n) if n.as_f64().is_some_and(|d| (0.0..=1.0).contains(&d)) => Ok(()),
        _ => Err("delight must be a number from 0 to 1".into()),
    }
}

/// The reference picture, if one is set (make-asset reads an empty string as none).
fn has_reference(merged: &Value) -> bool {
    !matches!(&merged["reference"], Value::Null) && merged["reference"] != ""
}

/// The models a run with these merged settings loads (docs/generator.md 5.2), limited to the steps it covers
/// (`None`: every step).
pub fn needed(merged: &Value, steps: Option<&[&str]>) -> Vec<&'static str> {
    let has = |s: &str| steps.is_none_or(|l| l.contains(&s));
    let mut out = vec![];
    if generator(merged) == Some("trellis2") {
        if has("generate") {
            out.extend(["trellis2", "dinov3", "birefnet"]);
        }
        if has("concept") && concept_on(merged) {
            out.push(if has_reference(merged) {
                "qwen-image-edit-2511"
            } else {
                "qwen-image-2512"
            });
        }
    }
    if has("delight") && delight_on(merged) {
        out.push("marigold-iid");
    }
    out
}

/// A `seed` a generated asset may use: a whole number from 1 to 2147483647. `shape_seed`, the 3D build's own start, may
/// also be null (the build then takes `seed`); when set it is held to the same rule.
pub fn check_seed(merged: &Value) -> crate::Result<()> {
    if generator(merged).is_none() {
        return Ok(());
    }
    for key in ["seed", "shape_seed"] {
        let v = &merged[key];
        if key == "shape_seed" && v.is_null() {
            continue;
        }
        match v.as_u64() {
            Some(s) if (1..=2_147_483_647).contains(&s) => {}
            _ => return Err(format!("{key} must be a whole number from 1 to 2147483647")),
        }
    }
    Ok(())
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;
    use serde_json::json;

    /// A one-model registry whose licence is `text` (written into `root/licences/test.txt`) and whose files are
    /// `files` (name, bytes), from `base_url`.
    pub fn fixture(root: &Path, id: &str, text: &str, files: &[(&str, &[u8])]) -> Model {
        std::fs::create_dir_all(root.join("licences")).unwrap();
        let lic = format!("licences/{id}.txt");
        std::fs::write(root.join(&lic), text).unwrap();
        Model {
            id: id.into(),
            name: format!("Model {id}"),
            for_: "tests".into(),
            steps: vec!["generate".into()],
            licence: Licence {
                name: "Test Licence".into(),
                url: "https://example.org/licence".into(),
                text: lic,
                sha256: sha256_hex(text.as_bytes()),
            },
            accept: true,
            source_note: None,
            files: files
                .iter()
                .map(|(name, bytes)| ModelFile {
                    folder: format!("{id}-files"),
                    dest: name.to_string(),
                    repo: "org/repo".into(),
                    revision: "a".repeat(40),
                    path: name.to_string(),
                    size: bytes.len() as u64,
                    sha256: sha256_hex(bytes),
                })
                .collect(),
        }
    }

    pub fn write_registry(root: &Path, models: Vec<Model>) -> Registry {
        let r = Registry {
            version: 1,
            base_url: "https://huggingface.co".into(),
            models,
        };
        std::fs::create_dir_all(root.join("stages")).unwrap();
        std::fs::write(
            registry_path(root),
            serde_json::to_string_pretty(&r).unwrap(),
        )
        .unwrap();
        r
    }

    #[test]
    fn rules_are_checked() {
        let d = tempfile::tempdir().unwrap();
        let m = fixture(d.path(), "dino", "terms", &[("a.gguf", b"abc")]);
        let ok = Registry {
            version: 1,
            base_url: "https://huggingface.co".into(),
            models: vec![m.clone()],
        };
        ok.check().unwrap();
        let broken = |f: &dyn Fn(&mut Registry)| {
            let mut r = ok.clone();
            f(&mut r);
            r.check().unwrap_err()
        };
        assert!(broken(&|r| r.models[0].id = "Dino".into()).contains("lower-case"));
        assert!(broken(&|r| r.models.push(r.models[0].clone())).contains("twice"));
        assert!(broken(&|r| r.models[0].steps = vec!["bake".into()]).contains("steps"));
        assert!(broken(&|r| r.models[0].licence.text = "../x.txt".into()).contains("licences/"));
        assert!(broken(&|r| r.models[0].licence.sha256 = "abc".into()).contains("hex"));
        assert!(broken(&|r| r.models[0].accept = false).contains("accept"));
        assert!(broken(&|r| r.models[0].files[0].dest = "../a".into()).contains("bad path"));
        assert!(broken(&|r| r.models[0].files[0].folder = "a/b".into()).contains("folder"));
        assert!(broken(&|r| r.models[0].files[0].revision = "main".into()).contains("commit"));
        assert!(broken(&|r| r.base_url = "http://x".into()).contains("https"));
        // two models may share a folder (the GGUF set), never a file
        let mut two = ok.clone();
        let mut o = two.models[0].clone();
        o.id = "other".into();
        o.files[0].dest = "b.gguf".into();
        two.models.push(o);
        two.check().unwrap();
        assert!(
            broken(&|r| {
                let mut o = r.models[0].clone();
                o.id = "other".into();
                r.models.push(o)
            })
            .contains("listed twice")
        );
        assert_eq!(
            ok.url("https://hf.test/", &m.files[0]),
            format!("https://hf.test/org/repo/resolve/{}/a.gguf", "a".repeat(40))
        );
    }

    #[test]
    fn licence_text_is_checked_by_hash() {
        let d = tempfile::tempdir().unwrap();
        let m = fixture(d.path(), "dino", "the terms\n", &[("a", b"x")]);
        assert_eq!(licence_text(d.path(), &m).unwrap(), "the terms\n");
        std::fs::write(d.path().join(&m.licence.text), "other terms\n").unwrap();
        assert!(
            licence_text(d.path(), &m)
                .unwrap_err()
                .contains("not the one Pipeline lists")
        );
    }

    #[test]
    fn needs_follow_the_settings() {
        let none: Vec<&str> = vec![];
        assert_eq!(
            needed(&json!({"delight": 0, "generator": null}), None),
            none
        );
        assert_eq!(
            needed(
                &json!({"generator": "trellis2", "reference": "reference.png"}),
                None
            ),
            ["trellis2", "dinov3", "birefnet", "qwen-image-edit-2511"]
        );
        assert_eq!(
            needed(
                &json!({"generator": "trellis2", "concept": 1, "reference": null, "delight": 1}),
                None
            ),
            [
                "trellis2",
                "dinov3",
                "birefnet",
                "qwen-image-2512",
                "marigold-iid"
            ]
        );
        assert_eq!(
            needed(
                &json!({"generator": "trellis2", "concept": 0, "reference": "r.png"}),
                None
            ),
            ["trellis2", "dinov3", "birefnet"]
        );
        // a stage run needs only what its steps load
        let s = json!({"generator": "trellis2", "delight": 0.5});
        assert_eq!(needed(&s, Some(&["master", "verify"])), none);
        assert_eq!(
            needed(&s, Some(&["unspill", "delight", "parts"])),
            ["marigold-iid"]
        );
        assert_eq!(needed(&s, Some(&["concept"])), ["qwen-image-2512"]);
        // an empty reference is no reference, as make-asset reads it
        let s = json!({"generator": "trellis2", "reference": ""});
        assert_eq!(needed(&s, Some(&["concept"])), ["qwen-image-2512"]);
    }

    /// What Python's float() would read as a number still needs the Marigold accept, and is refused by name.
    #[test]
    fn delight_that_is_not_a_plain_number() {
        for bad in [
            json!("1"),
            json!("0.5"),
            json!(true),
            json!(false),
            json!(""),
            json!([1]),
        ] {
            let s = json!({"delight": bad});
            assert_eq!(needed(&s, None), ["marigold-iid"], "{s}");
            assert_eq!(
                check_delight(&s).unwrap_err(),
                "delight must be a number from 0 to 1",
                "{s}"
            );
        }
        for bad in [json!(-1), json!(1.5)] {
            assert!(check_delight(&json!({"delight": bad})).is_err());
        }
        for (ok, on) in [
            (json!(null), false),
            (json!(0), false),
            (json!(0.0), false),
            (json!(0.5), true),
            (json!(1), true),
        ] {
            let s = json!({"delight": ok});
            check_delight(&s).unwrap();
            assert_eq!(delight_on(&s), on, "{s}");
        }
        check_delight(&json!({})).unwrap();
        assert!(!delight_on(&json!({})));
    }

    #[test]
    fn seeds() {
        assert!(check_seed(&json!({"generator": null})).is_ok());
        assert!(check_seed(&json!({"generator": "trellis2", "seed": 7})).is_ok());
        for bad in [
            json!(null),
            json!(0),
            json!(2147483648u64),
            json!(1.5),
            json!("7"),
        ] {
            assert_eq!(
                check_seed(&json!({"generator": "trellis2", "seed": bad})).unwrap_err(),
                "seed must be a whole number from 1 to 2147483647"
            );
        }
        // the 3D build's own start: null takes seed; anything else is held to the same rule
        for ok in [json!(null), json!(1), json!(2147483647u64)] {
            assert!(
                check_seed(&json!({"generator": "trellis2", "seed": 7, "shape_seed": ok})).is_ok()
            );
        }
        for bad in [
            json!(0),
            json!(2147483648u64),
            json!(1.5),
            json!("7"),
            json!(true),
        ] {
            assert_eq!(
                check_seed(&json!({"generator": "trellis2", "seed": 7, "shape_seed": bad}))
                    .unwrap_err(),
                "shape_seed must be a whole number from 1 to 2147483647"
            );
        }
    }

    /// The checked-in registry follows the rules, and every bundled licence text hashes to what it lists (skipped
    /// when licences/ is absent).
    #[test]
    fn the_real_registry() {
        let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
        let p = registry_path(&root);
        if !p.is_file() {
            eprintln!("no stages/models.json yet");
            return;
        }
        let r = Registry::load(&p).unwrap();
        for id in [
            "trellis2",
            "dinov3",
            "birefnet",
            "qwen-image-2512",
            "qwen-image-edit-2511",
            "marigold-iid",
        ] {
            r.get(id).unwrap();
        }
        assert_eq!(r.models.len(), 6);
        if root.join("licences").is_dir() {
            for m in &r.models {
                licence_text(&root, m).unwrap();
            }
        }
        let gguf = r.get("trellis2").unwrap();
        assert_eq!(gguf.files.len(), 8);
        assert!(r.models.iter().all(|m| m.id != "qwen-image-2-1-turbo"));
    }
}
