//! The app settings file: where the tools are on this machine. These are machine settings, the same ones
//! `bin/make-asset` reads from the environment (PY, SCULTA, MARIGOLD_PY, PIPELINE_MIKK); asset
//! settings stay in the asset folder's settings.json. Nothing here is hard-coded: an empty field means "not set",
//! and make-asset then uses its own default.
use serde::{Deserialize, Serialize};
use std::path::{Path, PathBuf};

#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Settings {
    /// The Pipeline checkout whose `bin/make-asset` and `stages/flow.json` the app runs. Empty: the checkout this
    /// app was built from, when it is still there.
    pub pipeline: Option<String>,
    /// PY: Python with requirements.txt. Empty: `python3` on PATH.
    pub py: Option<String>,
    /// SCULTA: the sculta binary. Empty: make-asset's default, target/release/sculta in the checkout.
    pub sculta: Option<String>,
    /// MARIGOLD_PY: Python with requirements-marigold.txt (only for delight, opt-in).
    pub marigold_py: Option<String>,
    /// An older setting: a folder with the Marigold weights. Only one more place to look for them (`model_search`); it
    /// is never passed to make-asset, which gets MARIGOLD_MODELS from the install record after the accept (gate.rs).
    pub marigold_models: Option<String>,
    /// PIPELINE_MIKK: the MikkTSpace library for the master check (optional).
    pub pipeline_mikk: Option<String>,
    /// The asset folder open last time.
    pub last_asset: Option<String>,
    /// The note agent (D20): a shell command that reads the prompt on stdin and prints its JSON answer. Unset: the
    /// local `claude` CLI in print mode, if found. "off" or empty: no agent (a note then waits).
    pub note_agent: Option<String>,
    /// The agent's name as the app shows it ("Claude Code" for the default).
    pub note_agent_name: Option<String>,
    /// Seconds the agent may take before the version fails (default 300).
    pub note_agent_timeout_s: Option<u64>,
    /// D21: delight new assets. Unset: on, when MARIGOLD_PY is set and the `marigold-iid` model is accepted and
    /// installed (docs/generator.md 3.2). false: off.
    pub delight_dropped: Option<bool>,
    /// Where models are downloaded to (`<models_dir>/<folder>/<dest>`). Empty: `models/` beside this settings file.
    pub models_dir: Option<String>,
    /// Folders to look in for model files already on this Mac, before downloading (docs/generator.md 5.3).
    pub model_search: Vec<String>,
    /// TRELLIS_CLI: the trellis.cpp program. Empty: `target/trellis-cpp/build/trellis-cli` in the checkout (what
    /// bin/build-trellis makes).
    pub trellis_cli: Option<String>,
    /// CONCEPT_PY: Python with requirements-concept.txt. Empty: `target/concept-venv/bin/python` in the checkout
    /// (what bin/setup-concept makes).
    pub concept_py: Option<String>,
    /// PIPELINE_MODEL_LOCK: a lock file every model process waits on (`lockf`), so only one model loads at a time.
    pub model_lock: Option<String>,
}

fn set(v: &Option<String>) -> Option<&str> {
    v.as_deref().map(str::trim).filter(|s| !s.is_empty())
}

impl Settings {
    /// Whether a new asset's first settings may turn delight on (D21): the app setting allows it and MARIGOLD_PY is
    /// set. The service also needs the `marigold-iid` model accepted and installed.
    pub fn delight_dropped(&self) -> bool {
        self.delight_dropped.unwrap_or(true) && set(&self.marigold_py).is_some()
    }

    /// The models folder: the setting, else `models/` beside the settings file.
    pub fn models_dir(&self, settings_dir: &Path) -> PathBuf {
        set(&self.models_dir)
            .map(PathBuf::from)
            .unwrap_or_else(|| settings_dir.join("models"))
    }

    /// The folders to look in for model files: `model_search`, then the old `marigold_models` setting.
    pub fn model_search(&self) -> Vec<PathBuf> {
        self.model_search
            .iter()
            .map(|s| s.trim())
            .filter(|s| !s.is_empty())
            .chain(set(&self.marigold_models))
            .map(PathBuf::from)
            .collect()
    }

    /// The trellis.cpp program: the setting, else bin/build-trellis's output in the checkout.
    pub fn trellis_cli(&self) -> Option<PathBuf> {
        set(&self.trellis_cli).map(PathBuf::from).or_else(|| {
            self.pipeline_root()
                .map(|r| r.join("target/trellis-cpp/build/trellis-cli"))
        })
    }

    /// The Concept step's Python: the setting, else bin/setup-concept's venv in the checkout.
    pub fn concept_py(&self) -> Option<PathBuf> {
        set(&self.concept_py).map(PathBuf::from).or_else(|| {
            self.pipeline_root()
                .map(|r| r.join("target/concept-venv/bin/python"))
        })
    }

    pub fn model_lock(&self) -> Option<&str> {
        set(&self.model_lock)
    }

    /// Read the file; a missing file is the empty settings. A broken file is an error, never silently reset.
    pub fn load(path: &Path) -> crate::Result<Settings> {
        match std::fs::read_to_string(path) {
            Ok(text) => serde_json::from_str(&text)
                .map_err(|e| format!("settings file {}: {e}", path.display())),
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(Settings::default()),
            Err(e) => Err(format!("settings file {}: {e}", path.display())),
        }
    }

    pub fn save(&self, path: &Path) -> crate::Result<()> {
        if let Some(dir) = path.parent() {
            std::fs::create_dir_all(dir).map_err(|e| format!("{}: {e}", dir.display()))?;
        }
        let text = serde_json::to_string_pretty(self).map_err(|e| e.to_string())?;
        // write then rename, so a crash never leaves half a file; the temp name is unique so two saves at once
        // (the dev bridge answers each request on its own thread) never rename each other's file away
        static SAVES: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);
        let n = SAVES.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
        let tmp = path.with_extension(format!("json.{}.{n}.tmp", std::process::id()));
        std::fs::write(&tmp, text + "\n").map_err(|e| format!("{}: {e}", tmp.display()))?;
        std::fs::rename(&tmp, path).map_err(|e| format!("{}: {e}", path.display()))
    }

    /// The Pipeline checkout: the setting, else the one this crate was built in (`app/core/../..`), if it has
    /// bin/make-asset.
    pub fn pipeline_root(&self) -> Option<PathBuf> {
        if let Some(p) = set(&self.pipeline) {
            return Some(PathBuf::from(p));
        }
        let built = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
        built
            .join("bin/make-asset")
            .is_file()
            .then(|| built.canonicalize().unwrap_or(built))
    }

    pub fn make_asset(&self) -> Option<PathBuf> {
        self.pipeline_root().map(|r| r.join("bin/make-asset"))
    }

    pub fn flow_json(&self) -> Option<PathBuf> {
        self.pipeline_root().map(|r| r.join("stages/flow.json"))
    }

    /// The Python that runs make-asset.
    pub fn python(&self) -> String {
        set(&self.py).unwrap_or("python3").to_string()
    }

    /// The environment make-asset reads its tools from: only the fields that are set. No model folder is here: those
    /// come from the gate, for accepted models only.
    pub fn tool_env(&self) -> Vec<(String, String)> {
        [
            ("PY", &self.py),
            ("SCULTA", &self.sculta),
            ("MARIGOLD_PY", &self.marigold_py),
            ("PIPELINE_MIKK", &self.pipeline_mikk),
        ]
        .into_iter()
        .filter_map(|(k, v)| set(v).map(|v| (k.to_string(), v.to_string())))
        .collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn missing_file_is_empty_settings_and_save_round_trips() {
        let dir = tempfile::tempdir().unwrap();
        let f = dir.path().join("deep/settings.json");
        assert_eq!(Settings::load(&f).unwrap(), Settings::default());
        let s = Settings {
            py: Some("/x/python".into()),
            sculta: Some("  ".into()),
            ..Default::default()
        };
        s.save(&f).unwrap();
        assert_eq!(Settings::load(&f).unwrap(), s);
    }

    #[test]
    fn saves_at_once_from_many_threads_all_succeed() {
        let dir = tempfile::tempdir().unwrap();
        let f = dir.path().join("settings.json");
        let handles: Vec<_> = (0..16)
            .map(|i| {
                let f = f.clone();
                std::thread::spawn(move || {
                    let s = Settings {
                        last_asset: Some(format!("/a/{i}")),
                        ..Default::default()
                    };
                    s.save(&f)
                })
            })
            .collect();
        for h in handles {
            h.join().unwrap().unwrap();
        }
        assert!(Settings::load(&f).unwrap().last_asset.is_some());
        let left: Vec<_> = std::fs::read_dir(dir.path()).unwrap().collect();
        assert_eq!(left.len(), 1, "no temp files left behind");
    }

    #[test]
    fn broken_file_is_an_error() {
        let dir = tempfile::tempdir().unwrap();
        let f = dir.path().join("settings.json");
        std::fs::write(&f, "{ not json").unwrap();
        assert!(Settings::load(&f).is_err());
    }

    #[test]
    fn tool_env_has_only_set_fields() {
        let s = Settings {
            py: Some("/py".into()),
            sculta: Some(" ".into()),
            marigold_py: Some("/m/py".into()),
            marigold_models: Some("/weights".into()),
            ..Default::default()
        };
        assert_eq!(
            s.tool_env(),
            vec![
                ("PY".to_string(), "/py".to_string()),
                ("MARIGOLD_PY".to_string(), "/m/py".to_string())
            ],
            "the old marigold_models setting is not passed on: the Marigold folder needs the accept (gate.rs)"
        );
        assert_eq!(s.python(), "/py");
        assert_eq!(Settings::default().python(), "python3");
    }

    #[test]
    fn pipeline_setting_wins() {
        let s = Settings {
            pipeline: Some("/somewhere".into()),
            ..Default::default()
        };
        assert_eq!(
            s.make_asset().unwrap(),
            PathBuf::from("/somewhere/bin/make-asset")
        );
        assert_eq!(
            s.flow_json().unwrap(),
            PathBuf::from("/somewhere/stages/flow.json")
        );
    }

    #[test]
    fn delight_dropped_needs_marigold_and_allows_off() {
        let mut s = Settings::default();
        assert!(!s.delight_dropped());
        s.marigold_py = Some("/x/py".into());
        assert!(s.delight_dropped());
        s.delight_dropped = Some(false);
        assert!(!s.delight_dropped());
    }

    #[test]
    fn model_paths_and_defaults() {
        let s = Settings {
            pipeline: Some("/repo".into()),
            model_search: vec!["/a".into(), " ".into()],
            marigold_models: Some("/old/marigold".into()),
            ..Default::default()
        };
        assert_eq!(
            s.models_dir(Path::new("/cfg")),
            PathBuf::from("/cfg/models")
        );
        assert_eq!(
            s.model_search(),
            [PathBuf::from("/a"), PathBuf::from("/old/marigold")]
        );
        assert_eq!(
            s.trellis_cli().unwrap(),
            PathBuf::from("/repo/target/trellis-cpp/build/trellis-cli")
        );
        assert_eq!(
            s.concept_py().unwrap(),
            PathBuf::from("/repo/target/concept-venv/bin/python")
        );
        let t = Settings {
            models_dir: Some("/big/models".into()),
            trellis_cli: Some("/x/trellis-cli".into()),
            ..s
        };
        assert_eq!(
            t.models_dir(Path::new("/cfg")),
            PathBuf::from("/big/models")
        );
        assert_eq!(t.trellis_cli().unwrap(), PathBuf::from("/x/trellis-cli"));
        // an old settings file (no new fields) still reads
        let old: Settings = serde_json::from_str(r#"{"py": "/py"}"#).unwrap();
        assert!(old.model_search.is_empty());
    }
}
