//! The commands the front end calls, in one place. The Tauri shell wraps each in a `#[tauri::command]`; the dev
//! bridge serves each at `POST /api/<name>`. Both keep one `Service`.
use crate::files::{self, Entry};
use crate::flow::{self, CommandSpec};
use crate::runner::{Runner, Sink};
use crate::settings::Settings;
use crate::state::{self, AssetState};
use serde::{Deserialize, Serialize};
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};

pub struct Service {
    settings_path: PathBuf,
    settings: Mutex<Settings>,
    asset: Mutex<Option<PathBuf>>,
    pub runner: Runner,
}

/// What `run` takes: a stage name, or a step range, plus `--set` overrides.
#[derive(Debug, Default, Deserialize)]
#[serde(default)]
pub struct RunRequest {
    pub stage: Option<String>,
    pub start: Option<String>,
    pub stop: Option<String>,
    pub sets: Vec<String>,
}

#[derive(Debug, Serialize)]
pub struct RunStarted {
    pub run: u64,
    pub commands: Vec<String>,
}

impl Service {
    pub fn new(settings_path: PathBuf) -> crate::Result<Service> {
        let settings = Settings::load(&settings_path)?;
        Ok(Service {
            settings_path,
            settings: Mutex::new(settings),
            asset: Mutex::new(None),
            runner: Runner::new(),
        })
    }

    pub fn settings_path(&self) -> &Path {
        &self.settings_path
    }

    pub fn get_settings(&self) -> Settings {
        self.settings.lock().unwrap().clone()
    }

    pub fn save_settings(&self, s: Settings) -> crate::Result<Settings> {
        s.save(&self.settings_path)?;
        *self.settings.lock().unwrap() = s.clone();
        Ok(s)
    }

    fn current(&self) -> crate::Result<PathBuf> {
        self.asset
            .lock()
            .unwrap()
            .clone()
            .ok_or_else(|| "no asset folder is open".to_string())
    }

    /// Open an asset folder and remember it as the last one.
    pub fn open_asset(&self, path: &str) -> crate::Result<AssetState> {
        let p = PathBuf::from(path);
        if !p.is_dir() {
            return Err(format!("no such folder: {path}"));
        }
        let p = p.canonicalize().unwrap_or(p);
        let st = state::read_state(&p, self.get_settings().flow_json().as_deref())?;
        *self.asset.lock().unwrap() = Some(p.clone());
        let mut s = self.get_settings();
        if s.last_asset.as_deref() != Some(&*p.to_string_lossy()) {
            s.last_asset = Some(p.display().to_string());
            // remembering the folder is a convenience: the folder is open even if this save fails
            if let Err(e) = self.save_settings(s) {
                eprintln!("could not remember the asset folder: {e}");
            }
        }
        Ok(st)
    }

    pub fn asset_state(&self) -> crate::Result<AssetState> {
        state::read_state(&self.current()?, self.get_settings().flow_json().as_deref())
    }

    pub fn list_files(&self, sub: &str) -> crate::Result<Vec<Entry>> {
        files::list(&self.current()?, sub, 5000)
    }

    pub fn read_file(&self, rel: &str) -> crate::Result<Vec<u8>> {
        files::read(&self.current()?, rel)
    }

    /// The commands a run would start, without starting them.
    pub fn plan(&self, req: &RunRequest) -> crate::Result<Vec<CommandSpec>> {
        let asset = self.current()?;
        let s = self.get_settings();
        let make_asset = s
            .make_asset()
            .ok_or("set the Pipeline checkout in Settings: no bin/make-asset found")?;
        if !make_asset.is_file() {
            return Err(format!("no make-asset at {}", make_asset.display()));
        }
        let ranges = flow::parse_ranges(
            req.stage.as_deref(),
            req.start.as_deref(),
            req.stop.as_deref(),
        )?;
        for kv in &req.sets {
            if !kv.contains('=') {
                return Err(format!("--set needs key=value: {kv}"));
            }
        }
        Ok(ranges
            .iter()
            .map(|r| {
                flow::make_asset_command(
                    &s.python(),
                    &make_asset,
                    &asset,
                    r,
                    &req.sets,
                    &s.tool_env(),
                )
            })
            .collect())
    }

    pub fn run(&self, req: &RunRequest, sink: Arc<dyn Sink>) -> crate::Result<RunStarted> {
        let specs = self.plan(req)?;
        let commands = specs.iter().map(CommandSpec::line).collect();
        let cwd = self.get_settings().pipeline_root();
        let run = self.runner.start(specs, cwd, sink)?;
        Ok(RunStarted { run, commands })
    }

    pub fn cancel_run(&self, run: u64) -> crate::Result<()> {
        self.runner.cancel(run)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn plan_needs_an_open_asset_and_a_checkout() {
        let d = tempfile::tempdir().unwrap();
        let svc = Service::new(d.path().join("settings.json")).unwrap();
        assert!(
            svc.plan(&RunRequest {
                stage: Some("export".into()),
                ..Default::default()
            })
            .unwrap_err()
            .contains("no asset")
        );
        let asset = d.path().join("hen");
        std::fs::create_dir_all(&asset).unwrap();
        std::fs::create_dir_all(d.path().join("repo/bin")).unwrap();
        std::fs::write(d.path().join("repo/bin/make-asset"), "#!/bin/sh\n").unwrap();
        svc.save_settings(Settings {
            pipeline: Some(d.path().join("repo").display().to_string()),
            py: Some("/py".into()),
            ..Default::default()
        })
        .unwrap();
        svc.open_asset(&asset.display().to_string()).unwrap();
        // opening remembers the folder
        assert!(
            Settings::load(&d.path().join("settings.json"))
                .unwrap()
                .last_asset
                .unwrap()
                .ends_with("hen")
        );
        let p = svc
            .plan(&RunRequest {
                stage: Some("bake".into()),
                sets: vec!["faces=900".into()],
                ..Default::default()
            })
            .unwrap();
        assert_eq!(p.len(), 2);
        assert_eq!(
            p[0].args[3..7],
            ["--start-at", "unspill", "--stop-after", "parts"]
        );
        assert_eq!(
            p[1].args[3..7],
            ["--start-at", "bake", "--stop-after", "bake"]
        );
        assert_eq!(p[0].args[7..], ["--set", "faces=900"]);
        assert!(
            svc.plan(&RunRequest {
                stage: Some("generate".into()),
                ..Default::default()
            })
            .is_err()
        );
        assert!(
            svc.plan(&RunRequest {
                stage: Some("export".into()),
                sets: vec!["faces".into()],
                ..Default::default()
            })
            .is_err()
        );
    }
}
