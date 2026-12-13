//! The commands the front end calls, in one place. The Tauri shell wraps each in a `#[tauri::command]`; the dev
//! bridge serves each at `POST /api/<name>`. Both keep one `Service`.
use crate::files::{self, Entry};
use crate::flow::{self, CommandSpec};
use crate::make::{self, MakeFromFile, MakeRequest, Maker, MakingInfo};
use crate::runner::{Runner, Sink};
use crate::sets::{self, Piece, SetJson, SetView};
use crate::settings::Settings;
use crate::show::{self, ShowArgs, ShowBoard, ShowRequest};
use crate::state::{self, AssetState};
use crate::versions::{self, VersionEntry, VersionEvent, VersionState};
use serde::{Deserialize, Serialize};
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};

pub struct Service {
    settings_path: PathBuf,
    settings: Mutex<Settings>,
    asset: Mutex<Option<PathBuf>>,
    pub runner: Runner,
    /// One make at a time (D16): a new version, its note agent, its run.
    pub maker: Maker,
    /// `pipeline show` requests and the typing hold (D19).
    pub shows: ShowBoard,
}

/// One version with what its folder holds (`read_version`).
#[derive(Debug, Serialize)]
pub struct VersionView {
    #[serde(flatten)]
    pub entry: VersionEntry,
    /// Its outputs read like an asset's state, from the version's folder and its own settings copy.
    pub outputs: AssetState,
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
            maker: Maker::default(),
            shows: ShowBoard::default(),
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
        self.maker.check_free(&self.runner)?;
        let commands = specs.iter().map(CommandSpec::line).collect();
        let cwd = self.get_settings().pipeline_root();
        let run = self.runner.start(specs, cwd, sink)?;
        Ok(RunStarted { run, commands })
    }

    pub fn cancel_run(&self, run: u64) -> crate::Result<()> {
        self.runner.cancel(run)
    }

    // ---- versions (D20) ----

    fn asset_dir(path: &str) -> crate::Result<PathBuf> {
        let p = PathBuf::from(path);
        if !p.is_dir() {
            return Err(format!("no such asset folder: {path}"));
        }
        Ok(p.canonicalize().unwrap_or(p))
    }

    /// A version left `running` (or waiting on an agent that is no longer asked) by an app that closed mid-make
    /// reads as stopped. Only the answer changes, not the file.
    fn fix_stale(&self, asset: &Path, mut e: VersionEntry) -> VersionEntry {
        let v = &mut e.version;
        let stale = match v.state {
            VersionState::Running => true,
            VersionState::WaitingForAgent => v.message.is_none(),
            _ => false,
        };
        if stale && !self.maker.is_making(asset, v.n) {
            v.state = VersionState::Stopped;
            v.message = Some("The app closed while this version was being made".into());
        }
        e
    }

    /// Every version of an asset, oldest first.
    pub fn list_versions(&self, asset: &str) -> crate::Result<Vec<VersionEntry>> {
        let a = Self::asset_dir(asset)?;
        Ok(versions::list(&a)
            .into_iter()
            .map(|e| self.fix_stale(&a, e))
            .collect())
    }

    /// One version, with its outputs read like an asset's state.
    pub fn read_version(&self, asset: &str, n: u32) -> crate::Result<VersionView> {
        let a = Self::asset_dir(asset)?;
        let entry = self.fix_stale(&a, versions::read(&a, n)?);
        let outputs = state::read_state_in(
            &a,
            &entry.dir,
            &versions::settings_file(&a, &entry),
            self.get_settings().flow_json().as_deref(),
        )?;
        Ok(VersionView { entry, outputs })
    }

    /// Start a make (refused while one runs anywhere). Returns the new version's number.
    pub fn make_version(&self, req: &MakeRequest, sink: Arc<dyn Sink>) -> crate::Result<u32> {
        self.maker
            .make_version(&self.get_settings(), &self.runner, req, sink)
    }

    pub fn stop_make(&self) -> crate::Result<()> {
        self.maker.stop(&self.runner)
    }

    /// The make going on now, for the status line.
    pub fn making(&self) -> Option<MakingInfo> {
        self.maker.making()
    }

    /// Accept a finished version. Accepted versions stand in the set's lineup (the newest accepted one).
    pub fn accept_version(
        &self,
        asset: &str,
        n: u32,
        sink: Arc<dyn Sink>,
    ) -> crate::Result<VersionEntry> {
        let a = Self::asset_dir(asset)?;
        let e = self.fix_stale(&a, versions::read(&a, n)?);
        if e.version.state != VersionState::Done {
            return Err(format!(
                "Version {n} is not finished: only a finished version can be accepted"
            ));
        }
        if e.legacy {
            versions::migrate_legacy(&a)?;
        }
        let mut e = versions::read(&a, n)?;
        e.version.accepted = true;
        versions::write(&a, &e.version)?;
        sink.version(VersionEvent {
            asset: a.display().to_string(),
            name: a
                .file_name()
                .unwrap_or_default()
                .to_string_lossy()
                .into_owned(),
            n,
            state: e.version.state,
            message: e.version.message.clone(),
        });
        Ok(e)
    }

    // ---- sets (D18) ----

    pub fn set_brief(&self, set: &str, text: &str) -> crate::Result<SetJson> {
        sets::set_brief(Path::new(set), text)
    }

    /// The set's name and brief (`set.json`; the name defaults to the folder's).
    pub fn read_set(&self, set: &str) -> crate::Result<SetView> {
        let p = Path::new(set);
        if !p.is_dir() {
            return Err(format!("no such set folder: {set}"));
        }
        let j = sets::read_set_json(p);
        Ok(SetView {
            name: j.name,
            path: p.display().to_string(),
            brief: j.brief,
        })
    }

    pub fn list_set(&self, set: &str) -> crate::Result<Vec<Piece>> {
        let making = self.maker.making();
        let m = making
            .as_ref()
            .map(|m| (PathBuf::from(&m.asset), m.step.clone()));
        sets::list_set(
            Path::new(set),
            self.get_settings().flow_json().as_deref(),
            m.as_ref().map(|(p, s)| (p.as_path(), s.as_deref())),
        )
    }

    /// The Make field: a dense .glb becomes a new asset in `set` (default: the open asset's set) and its first
    /// version starts. A picture or words: "No generator is set up yet".
    pub fn start_make_from_file(
        &self,
        path: &str,
        set: Option<&str>,
        sink: Arc<dyn Sink>,
    ) -> crate::Result<MakeFromFile> {
        if let Some(no) = make::classify(path) {
            return Ok(no);
        }
        let set = match set.filter(|s| !s.trim().is_empty()) {
            Some(s) => PathBuf::from(s),
            None => self
                .current()
                .ok()
                .and_then(|a| a.parent().map(Path::to_path_buf))
                .ok_or("Open an asset first, so the new one has a set to go in")?,
        };
        self.maker.check_free(&self.runner)?;
        let st = self.get_settings();
        let a = make::new_asset_from_file(&set, Path::new(path.trim()), st.delight_dropped())?;
        let req = MakeRequest {
            asset: a.display().to_string(),
            ..Default::default()
        };
        let n = self.make_version(&req, sink)?;
        Ok(MakeFromFile {
            ok: true,
            message: None,
            asset: Some(a.display().to_string()),
            n: Some(n),
        })
    }

    /// A file inside an asset folder: the open one, or `asset` (the lineup reads several).
    pub fn read_asset_file(&self, asset: Option<&str>, rel: &str) -> crate::Result<Vec<u8>> {
        match asset.filter(|a| !a.is_empty()) {
            // only an asset folder (the lineup's pieces), never any folder a caller names
            Some(a) => {
                let dir = Self::asset_dir(a)?;
                if !(crate::state::looks_like_asset(&dir) || dir.join("takes").is_dir()) {
                    return Err(format!("not an asset folder: {a}"));
                }
                files::read(&dir, rel)
            }
            None => self.read_file(rel),
        }
    }

    // ---- pipeline show (D19) ----

    /// Take a show request: it comes forward, or waits in the top bar while the note is being typed. The sink hears
    /// it either way (the shell brings the window forward when it is not held).
    pub fn show(&self, args: &ShowArgs, sink: &dyn Sink) -> crate::Result<ShowRequest> {
        let r = self.shows.request(args)?;
        sink.show(&r);
        Ok(r)
    }

    /// A launch's arguments (`pipeline show ...`, forwarded by the single-instance handoff). Ok(None): not `show`.
    pub fn show_argv(
        &self,
        argv: &[String],
        cwd: &Path,
        sink: &dyn Sink,
    ) -> crate::Result<Option<ShowRequest>> {
        match show::parse_args(argv, cwd) {
            None => Ok(None),
            Some(args) => self.show(&args?, sink).map(Some),
        }
    }

    pub fn pending_show(&self) -> Vec<ShowRequest> {
        self.shows.pending()
    }

    pub fn dismiss_show(&self, id: &str) -> crate::Result<()> {
        self.shows.dismiss(id)
    }

    /// The UI says whether the note field is being typed in (show requests then wait).
    pub fn set_typing(&self, typing: bool) {
        self.shows.set_typing(typing)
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
