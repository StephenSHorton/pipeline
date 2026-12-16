//! The model gate (docs/generator.md 5.2): before a make, a stage run or an install, the core works out which
//! models the settings need and refuses when one is not accepted (a valid accept record) and installed (a ready
//! install record). The UI cannot get around it: every path that runs a model step comes through here. Also the
//! environment that tells make-asset where the models and tools are (section 7.2).
use crate::install::{self, InstallConfig, Installed, Installer, Readiness};
use crate::licences::{self, Accepted};
use crate::models::{self, Model, Registry};
use crate::runner::Sink;
use crate::settings::Settings;
use serde_json::Value;
use std::path::{Path, PathBuf};
use std::sync::Arc;

/// What one needed model still lacks.
#[derive(Debug, Clone, PartialEq)]
pub struct Missing {
    pub id: String,
    pub name: String,
    /// The accept record is missing or no longer matches the licence text.
    pub needs_accept: bool,
    /// Accepted and recorded, but a file changed on disk: it is being checked again.
    pub checking: bool,
}

/// The settings and record files a check reads. Cheap to make; made fresh for each command.
#[derive(Clone)]
pub struct Gate {
    pub settings: Settings,
    /// The folder of the app settings file (the records and the default models folder live there).
    pub settings_dir: PathBuf,
    /// With an installer, a stale install (a file changed on disk) is queued to be checked again at once.
    pub recheck: Option<(Installer, Arc<dyn Sink>)>,
}

/// The variables that name model files. make-asset gets them only from [`Gate::env`]; the runner clears them from
/// what the app itself inherited, so a folder exported in a shell never stands in for an accepted model.
pub const MODEL_VARS: [&str; 6] = [
    "TRELLIS_MODELS",
    "QWEN_IMAGE",
    "QWEN_IMAGE_LORA",
    "QWEN_EDIT",
    "QWEN_EDIT_LORA",
    "MARIGOLD_MODELS",
];

/// The Hugging Face base address: PIPELINE_HF_BASE (tests only), else the registry's.
fn base_url(reg: &Registry) -> String {
    std::env::var("PIPELINE_HF_BASE")
        .ok()
        .filter(|b| !b.trim().is_empty())
        .unwrap_or_else(|| reg.base_url.clone())
}

impl Gate {
    pub fn new(settings: &Settings, settings_path: &Path) -> Gate {
        Gate {
            settings: settings.clone(),
            settings_dir: settings_path
                .parent()
                .map(Path::to_path_buf)
                .unwrap_or_default(),
            recheck: None,
        }
    }

    pub fn with_recheck(mut self, inst: &Installer, sink: Arc<dyn Sink>) -> Gate {
        self.recheck = Some((inst.clone(), sink));
        self
    }

    pub fn accepted_file(&self) -> PathBuf {
        self.settings_dir.join(licences::FILE)
    }

    pub fn installed_file(&self) -> PathBuf {
        self.settings_dir.join(install::FILE)
    }

    /// The Pipeline checkout the registry and licence texts come from.
    pub fn root(&self) -> crate::Result<PathBuf> {
        self.settings
            .pipeline_root()
            .ok_or_else(|| "set the Pipeline checkout in Settings: no bin/make-asset found".into())
    }

    pub fn registry(&self) -> crate::Result<Registry> {
        Registry::load(&models::registry_path(&self.root()?))
    }

    pub fn accepted(&self) -> crate::Result<Accepted> {
        Accepted::load(&self.accepted_file())
    }

    pub fn installed(&self) -> crate::Result<Installed> {
        install::load(&self.installed_file())
    }

    pub fn install_config(&self, reg: &Registry) -> crate::Result<InstallConfig> {
        let root = self.root()?;
        let dinov3_licence = reg
            .get("dinov3")
            .ok()
            .and_then(|m| models::licence_text(&root, m).ok());
        Ok(InstallConfig {
            models_dir: self.settings.models_dir(&self.settings_dir),
            search: self.settings.model_search(),
            hf_hub: install::default_hf_hub(),
            base_url: base_url(reg),
            record_file: self.installed_file(),
            dinov3_licence,
            check_only: false,
        })
    }

    /// Is this model accepted and installed?
    pub fn ready(&self, id: &str) -> bool {
        self.missing(&[id]).is_ok_and(|m| m.is_empty())
    }

    /// The needed models that are not ready, in the order given. A stale install with a valid accept is queued to
    /// be hashed again when this gate has an installer.
    pub fn missing(&self, needed: &[&str]) -> crate::Result<Vec<Missing>> {
        if needed.is_empty() {
            return Ok(vec![]);
        }
        let root = self.root()?;
        let reg = self.registry()?;
        let acc = self.accepted()?;
        let inst = self.installed()?;
        let mut out = vec![];
        let mut recheck: Vec<Model> = vec![];
        for id in needed {
            let m = reg.get(id)?;
            let ok = licences::valid(&root, m, acc.record(id));
            let r = install::readiness(&inst, m);
            if ok && r == Readiness::Ready {
                continue;
            }
            let busy = self.recheck.as_ref().is_some_and(|(i, _)| i.busy(id));
            let checking = ok && (busy || (r == Readiness::Stale && self.recheck.is_some()));
            if ok && r == Readiness::Stale && !busy {
                recheck.push(m.clone());
            }
            out.push(Missing {
                id: m.id.clone(),
                name: m.short_name().to_string(),
                needs_accept: !ok,
                checking,
            });
        }
        if let Some((i, sink)) = &self.recheck
            && !recheck.is_empty()
        {
            i.install(recheck, &self.install_config(&reg)?, sink.clone());
        }
        Ok(out)
    }

    /// The one-line refusal for a make or a stage run that needs these models.
    pub fn refusal(missing: &[Missing]) -> String {
        let names = |f: &dyn Fn(&Missing) -> bool| {
            missing
                .iter()
                .filter(|m| f(m))
                .map(|m| m.name.as_str())
                .collect::<Vec<_>>()
                .join(", ")
        };
        let accept = names(&|m| m.needs_accept);
        if !accept.is_empty() {
            return format!("Accept the model licences first: {accept}");
        }
        let get = names(&|m| !m.checking);
        if !get.is_empty() {
            return format!("Download the models in Settings first: {get}");
        }
        format!(
            "Pipeline is checking {} on this Mac; make again when it is ready",
            names(&|_| true)
        )
    }

    /// The machine tools these settings need, for the steps run (`None`: all).
    pub fn check_tools(&self, merged: &Value, steps: Option<&[&str]>) -> crate::Result<()> {
        let has = |s: &str| steps.is_none_or(|l| l.contains(&s));
        let file = |p: Option<PathBuf>| p.is_some_and(|p| p.is_file());
        if models::generator(merged).is_some() {
            if has("generate") && !file(self.settings.trellis_cli()) {
                return Err("Set up trellis.cpp first: run bin/build-trellis".into());
            }
            if has("concept") && models::concept_on(merged) && !file(self.settings.concept_py()) {
                return Err("Set up the drawing step first: run bin/setup-concept".into());
            }
        }
        if has("delight")
            && models::delight_on(merged)
            && self
                .settings
                .marigold_py
                .as_deref()
                .is_none_or(|p| p.trim().is_empty())
        {
            return Err("Delight is on: set MARIGOLD_PY in Settings first".into());
        }
        Ok(())
    }

    /// Everything a run with these settings needs before it starts: a valid delight and seed, the models, the tools.
    pub fn check(&self, merged: &Value, steps: Option<&[&str]>) -> crate::Result<()> {
        models::check_delight(merged)?;
        if steps.is_none_or(|l| l.contains(&"concept") || l.contains(&"generate")) {
            models::check_seed(merged)?;
        }
        let missing = self.missing(&models::needed(merged, steps))?;
        if !missing.is_empty() {
            return Err(Gate::refusal(&missing));
        }
        self.check_tools(merged, steps)
    }

    /// The environment for make-asset (docs/generator.md 7.2): the tools from the settings and the models' folders
    /// from the install record, each only for a model that is accepted and ready. Only what is known is set; make-asset
    /// fails plainly on what it lacks.
    pub fn env(&self) -> Vec<(String, String)> {
        let mut env = self.settings.tool_env();
        let mut put = |k: &str, v: PathBuf| {
            env.retain(|(x, _)| x != k);
            env.push((k.to_string(), v.display().to_string()));
        };
        if let Some(p) = self.settings.trellis_cli() {
            put("TRELLIS_CLI", p);
        }
        if let Some(p) = self.settings.concept_py() {
            put("CONCEPT_PY", p);
        }
        put(
            "PIPELINE_Q8",
            self.settings.models_dir(&self.settings_dir).join("derived"),
        );
        if let Some(l) = self.settings.model_lock() {
            put("PIPELINE_MODEL_LOCK", PathBuf::from(l));
        }
        let (Ok(reg), Ok(inst), Ok(acc), Ok(checkout)) = (
            self.registry(),
            self.installed(),
            self.accepted(),
            self.root(),
        ) else {
            return env;
        };
        let usable = |id: &str| {
            reg.get(id).ok().filter(|m| {
                licences::valid(&checkout, m, acc.record(id))
                    && install::readiness(&inst, m) == Readiness::Ready
            })
        };
        let root = |id: &str, folder: &str| {
            usable(id).and_then(|m| install::folder_root(&inst, m, folder))
        };
        let file = |id: &str, folder: &str| {
            usable(id).and_then(|m| install::folder_file(&inst, m, folder))
        };
        // one folder holds all three models' files: named only when all three may be used
        let gguf = ["trellis2", "dinov3", "birefnet"]
            .map(|id| root(id, "trellis-gguf"))
            .into_iter()
            .reduce(Option::and)
            .flatten();
        for (k, v) in [
            ("TRELLIS_MODELS", gguf),
            ("QWEN_IMAGE", root("qwen-image-2512", "qwen-image-2512")),
            (
                "QWEN_IMAGE_LORA",
                file("qwen-image-2512", "qwen-image-2512-lora"),
            ),
            (
                "QWEN_EDIT",
                root("qwen-image-edit-2511", "qwen-image-edit-2511"),
            ),
            (
                "QWEN_EDIT_LORA",
                file("qwen-image-edit-2511", "qwen-image-edit-2511-lora"),
            ),
            // the install record replaces the old marigold_models setting
            ("MARIGOLD_MODELS", root("marigold-iid", "marigold-iid")),
        ] {
            if let Some(v) = v {
                put(k, v);
            }
        }
        env
    }
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;
    use crate::install::{FileRecord, ModelRecord};
    use crate::models::tests::{fixture, write_registry};
    use serde_json::json;

    /// A checkout with a registry of the six real ids (tiny fake files), licence texts, and a settings folder.
    pub struct World {
        pub dir: tempfile::TempDir,
        pub settings: Settings,
        pub settings_path: PathBuf,
        pub reg: Registry,
    }

    impl World {
        pub fn new() -> World {
            let dir = tempfile::tempdir().unwrap();
            let repo = dir.path().join("repo");
            std::fs::create_dir_all(repo.join("bin")).unwrap();
            std::fs::write(repo.join("bin/make-asset"), "#!/bin/sh\n").unwrap();
            let mut ms = vec![];
            for (id, folder, name) in [
                ("trellis2", "trellis-gguf", "TRELLIS.2 flows"),
                ("dinov3", "trellis-gguf", "DINOv3 encoder"),
                ("birefnet", "trellis-gguf", "BiRefNet cut"),
                (
                    "qwen-image-2512",
                    "qwen-image-2512",
                    "Qwen-Image-2512 drawer",
                ),
                (
                    "qwen-image-edit-2511",
                    "qwen-image-edit-2511",
                    "Qwen-Image-Edit-2511 drawer",
                ),
                ("marigold-iid", "marigold-iid", "Marigold IID"),
            ] {
                let fname = format!("{id}.bin");
                let mut m = fixture(
                    &repo,
                    id,
                    &format!("terms of {id}\n"),
                    &[(&fname, id.as_bytes())],
                );
                m.name = name.into();
                m.files[0].folder = folder.into();
                if id.starts_with("qwen") {
                    let mut lora = m.files[0].clone();
                    lora.folder = format!("{folder}-lora");
                    lora.dest = "lora.safetensors".into();
                    lora.path = "lora.safetensors".into();
                    m.files.push(lora);
                }
                ms.push(m);
            }
            let reg = write_registry(&repo, ms);
            let settings = Settings {
                pipeline: Some(repo.display().to_string()),
                ..Default::default()
            };
            let settings_path = dir.path().join("cfg/settings.json");
            std::fs::create_dir_all(settings_path.parent().unwrap()).unwrap();
            World {
                dir,
                settings,
                settings_path,
                reg,
            }
        }

        pub fn gate(&self) -> Gate {
            Gate::new(&self.settings, &self.settings_path)
        }

        pub fn repo(&self) -> PathBuf {
            self.dir.path().join("repo")
        }

        pub fn accept(&self, ids: &[&str]) {
            for id in ids {
                let m = self.reg.get(id).unwrap();
                licences::accept(
                    &self.gate().accepted_file(),
                    &self.repo(),
                    &self.reg,
                    &[licences::Agreed {
                        id: m.id.clone(),
                        sha256: m.licence.sha256.clone(),
                    }],
                )
                .unwrap();
            }
        }

        /// Record the models as installed under `<dir>/models/<folder>/<dest>`, writing the files.
        pub fn install(&self, ids: &[&str]) {
            let g = self.gate();
            let mut all = g.installed().unwrap();
            for id in ids {
                let m = self.reg.get(id).unwrap();
                let mut files = std::collections::BTreeMap::new();
                for f in &m.files {
                    let p = self.dir.path().join("models").join(&f.folder).join(&f.dest);
                    std::fs::create_dir_all(p.parent().unwrap()).unwrap();
                    std::fs::write(&p, id.as_bytes()).unwrap();
                    let md = std::fs::metadata(&p).unwrap();
                    files.insert(
                        f.key(),
                        FileRecord {
                            path: p.display().to_string(),
                            size: md.len(),
                            mtime: md
                                .modified()
                                .unwrap()
                                .duration_since(std::time::UNIX_EPOCH)
                                .unwrap()
                                .as_secs(),
                            sha256: f.sha256.clone(),
                            verified_at: "now".into(),
                        },
                    );
                }
                all.insert(id.to_string(), ModelRecord { files });
            }
            crate::versions::write_json(&g.installed_file(), &all).unwrap();
        }
    }

    #[test]
    fn the_gate_names_what_is_missing() {
        let w = World::new();
        let g = w.gate();
        let s =
            json!({"generator": "trellis2", "concept": 1, "reference": "reference.png", "seed": 5});
        assert_eq!(
            g.check(&s, None).unwrap_err(),
            "Accept the model licences first: TRELLIS.2, DINOv3, BiRefNet, Qwen-Image-Edit-2511"
        );
        w.accept(&["trellis2", "dinov3", "birefnet", "qwen-image-edit-2511"]);
        assert_eq!(
            g.check(&s, None).unwrap_err(),
            "Download the models in Settings first: TRELLIS.2, DINOv3, BiRefNet, Qwen-Image-Edit-2511"
        );
        w.install(&["trellis2", "dinov3", "birefnet", "qwen-image-edit-2511"]);
        // models ready: now the tools
        assert_eq!(
            g.check(&s, None).unwrap_err(),
            "Set up trellis.cpp first: run bin/build-trellis"
        );
        let cli = w.dir.path().join("trellis-cli");
        let py = w.dir.path().join("python");
        std::fs::write(&cli, "").unwrap();
        std::fs::write(&py, "").unwrap();
        let g = Gate::new(
            &Settings {
                trellis_cli: Some(cli.display().to_string()),
                ..w.settings.clone()
            },
            &w.settings_path,
        );
        assert_eq!(
            g.check(&s, None).unwrap_err(),
            "Set up the drawing step first: run bin/setup-concept"
        );
        let g = Gate::new(
            &Settings {
                trellis_cli: Some(cli.display().to_string()),
                concept_py: Some(py.display().to_string()),
                ..w.settings.clone()
            },
            &w.settings_path,
        );
        g.check(&s, None).unwrap();
        // a bad seed is refused first
        assert!(
            g.check(&json!({"generator": "trellis2", "seed": 0}), None)
                .unwrap_err()
                .starts_with("seed must be")
        );
        // the env names every installed folder
        let env: std::collections::HashMap<_, _> = g.env().into_iter().collect();
        let models = w.dir.path().join("models");
        assert_eq!(
            env["TRELLIS_MODELS"],
            models.join("trellis-gguf").display().to_string()
        );
        assert_eq!(
            env["QWEN_EDIT"],
            models.join("qwen-image-edit-2511").display().to_string()
        );
        assert_eq!(
            env["QWEN_EDIT_LORA"],
            models
                .join("qwen-image-edit-2511-lora/lora.safetensors")
                .display()
                .to_string()
        );
        assert_eq!(env["TRELLIS_CLI"], cli.display().to_string());
        assert_eq!(env["CONCEPT_PY"], py.display().to_string());
        assert_eq!(
            env["PIPELINE_Q8"],
            w.dir
                .path()
                .join("cfg/models/derived")
                .display()
                .to_string()
        );
        assert!(!env.contains_key("QWEN_IMAGE"), "not installed");
        assert!(!env.contains_key("PIPELINE_MODEL_LOCK"));
        // a stage run that loads no model needs nothing
        let none = Gate::new(&Settings::default(), &w.settings_path);
        none.check(&json!({"delight": 0}), None).unwrap();
    }

    /// `"delight": "1"` (or true) in a settings file used to start Marigold with nothing accepted.
    #[test]
    fn delight_never_gets_past_the_accept() {
        let mut w = World::new();
        w.settings.marigold_py = Some("/m/py".into());
        w.settings.marigold_models = Some("/old/marigold".into());
        for v in [json!("1"), json!("0.5"), json!(true)] {
            assert_eq!(
                w.gate().check(&json!({"delight": v}), None).unwrap_err(),
                "delight must be a number from 0 to 1"
            );
        }
        assert!(
            w.gate()
                .check(&json!({"delight": 0.5}), None)
                .unwrap_err()
                .starts_with("Accept the model licences")
        );
    }

    /// A model's folder is named to make-asset only once the model is accepted, whatever is on the disk.
    #[test]
    fn env_names_only_accepted_models() {
        let mut w = World::new();
        w.settings.marigold_models = Some("/old/marigold".into());
        let all = ["trellis2", "dinov3", "birefnet", "marigold-iid"];
        w.install(&all);
        let has = |w: &World, k: &str| w.gate().env().iter().any(|(x, _)| x == k);
        for k in MODEL_VARS {
            assert!(!has(&w, k), "{k} with nothing accepted");
        }
        w.accept(&["trellis2", "birefnet"]);
        assert!(
            !has(&w, "TRELLIS_MODELS"),
            "the folder holds DINOv3 too, not accepted yet"
        );
        w.accept(&["dinov3", "marigold-iid"]);
        assert!(has(&w, "TRELLIS_MODELS"));
        let env: std::collections::HashMap<_, _> = w.gate().env().into_iter().collect();
        assert_eq!(
            env["MARIGOLD_MODELS"],
            w.dir
                .path()
                .join("models/marigold-iid")
                .display()
                .to_string()
        );
    }

    #[test]
    fn a_changed_file_is_checked_again() {
        let w = World::new();
        w.accept(&["dinov3"]);
        w.install(&["dinov3"]);
        assert!(w.gate().ready("dinov3"));
        let p = w.dir.path().join("models/trellis-gguf/dinov3.bin");
        let f = std::fs::File::options().write(true).open(&p).unwrap();
        f.set_modified(std::time::SystemTime::now() - std::time::Duration::from_secs(999))
            .unwrap();
        // without an installer: missing, to download or check from Settings
        let m = w.gate().missing(&["dinov3"]).unwrap();
        assert!(!m[0].needs_accept && !m[0].checking);
        // with one: queued at once, and the refusal says it is being checked
        #[derive(Default)]
        struct Ev(std::sync::Mutex<Vec<install::ModelEvent>>);
        impl Sink for Ev {
            fn emit(&self, _: crate::runner::RunEvent) {}
            fn model(&self, e: install::ModelEvent) {
                self.0.lock().unwrap().push(e);
            }
        }
        let ev = Arc::new(Ev::default());
        let inst = Installer::default();
        let g = w.gate().with_recheck(&inst, ev.clone());
        let m = g.missing(&["dinov3"]).unwrap();
        assert!(m[0].checking);
        assert!(Gate::refusal(&m).starts_with("Pipeline is checking DINOv3"));
        let t = std::time::Instant::now();
        while !w.gate().ready("dinov3") {
            assert!(t.elapsed().as_secs() < 10);
            std::thread::sleep(std::time::Duration::from_millis(20));
        }
        assert!(
            ev.0.lock()
                .unwrap()
                .iter()
                .any(|e| e.state == install::ModelState::Checking)
        );
    }
}
