//! The commands the front end calls, in one place. The Tauri shell wraps each in a `#[tauri::command]`; the dev
//! bridge serves each at `POST /api/<name>`. Both keep one `Service`.
use crate::agent;
use crate::draws::{self, Draw};
use crate::files::{self, Entry};
use crate::flow::{self, CommandSpec};
use crate::gate::Gate;
use crate::hardware::{self, ModelNeed, Pretend};
use crate::height::{self, Files, FilesSize, Guesser, HeightView, Rewrite};
use crate::install::{self, Installer, ModelState, Readiness};
use crate::licences::{self, AcceptRecord, Agreed};
use crate::line::{Item, Line, Waiting, Want};
use crate::make::{self, MakeFromFile, MakeRequest, Maker, MakingInfo, More, Route};
use crate::models;
use crate::present::Presents;
use crate::runner::{RunEvent, Runner, Sink};
use crate::sets::{self, KnownSet, LastPlace, OpenedSet, Piece, SetJson, SetView};
use crate::settings::Settings;
use crate::show::{self, ShowArgs, ShowBoard, ShowRequest};
use crate::state::{self, AssetState};
use crate::texture;
use crate::trouble::{self, Again, Made, Trouble};
use crate::versions::{self, SettingChange, Version, VersionEntry, VersionState, WhyKind};
use serde::{Deserialize, Serialize};
use std::collections::{HashMap, HashSet};
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};

/// Cheap to clone: every clone is the same service (the line starts the next make from its own thread).
#[derive(Clone)]
pub struct Service {
    settings_path: PathBuf,
    settings: Arc<Mutex<Settings>>,
    asset: Arc<Mutex<Option<PathBuf>>>,
    /// The folder new sets are made in.
    sets_home: Arc<Mutex<PathBuf>>,
    /// The makes that wait their turn (line.rs). Held while a make is being started, so no two start at once and none
    /// slips in front of one that waits.
    line: Arc<Mutex<Line>>,
    pub runner: Runner,
    /// One make at a time (D16): a new version, its note agent, its run.
    pub maker: Maker,
    /// `pipeline show` requests and the typing hold (D19).
    pub shows: Arc<ShowBoard>,
    /// Models agents put in front of the person, with the app's own copies of them (D58).
    pub presents: Arc<Presents>,
    /// Model installs, one at a time (docs/generator.md 5.3).
    pub installer: Installer,
    /// Guesses of real heights, and game files being written at them (height.rs).
    guesser: Guesser,
    files: Files,
    sizing: Arc<Mutex<Sizing>>,
    /// Made-up hardware for the dev bridge and tests (`with_pretend_hardware`); the app window never sets it.
    pretend: Arc<Mutex<Option<Pretend>>>,
    /// The AI's edit sessions (D33, edit.rs).
    pub edits: Arc<crate::edit::Edits>,
}

/// Which versions' game files still have to be looked at for their size.
#[derive(Default)]
struct Sizing {
    /// Versions being made while their asset's height came or changed: the make may have read the old one.
    after_make: HashMap<(PathBuf, u32), Arc<dyn Sink>>,
    /// Assets begun since the app opened. Game files of theirs written before the guess came are written again; an older
    /// asset's are left as they are until the person asks for something.
    fresh: HashSet<PathBuf>,
}

/// What an AI that saved a rigged version is told of its s&box files (D67).
pub const SBOX_UNTRIED: &str = "s&box gets one .fbx with its bones and every clip. It was checked with other readers, \
     never opened in s&box: say so to the person";

/// Is the master under `export` (`takes/<n>/export/<stem>`) rigged? Its asset.json says so (`rig` not null).
pub fn rigged(export: &Path) -> bool {
    std::fs::read(export.join("asset.json"))
        .ok()
        .and_then(|b| serde_json::from_slice::<serde_json::Value>(&b).ok())
        .is_some_and(|v| v["rig"].is_object())
}

/// Do these settings have game files written for s&box? They do unless they name the engines and leave it out.
fn sbox_wanted(settings: &serde_json::Value) -> bool {
    settings["exporters"]
        .as_array()
        .is_none_or(|a| a.iter().any(|e| e == "sbox"))
}

/// One licence that still needs accepting, as the agreements screen lists it.
#[derive(Debug, Clone, Serialize)]
pub struct DueLicence {
    pub id: String,
    pub name: String,
    #[serde(rename = "for")]
    pub for_: String,
    pub licence: DueText,
}

#[derive(Debug, Clone, Serialize)]
pub struct DueText {
    pub name: String,
    pub url: String,
    pub sha256: String,
}

/// What `licences_due` answers: nothing in `models` means the app may open.
#[derive(Debug, Clone, Serialize)]
pub struct LicencesDue {
    pub models: Vec<DueLicence>,
    /// Something was accepted before: these are new, or their text changed.
    pub again: bool,
}

/// A model's licence as `read_licence` answers it, and as `ModelView` carries it.
#[derive(Debug, Clone, Serialize)]
pub struct LicenceView {
    pub id: String,
    pub name: String,
    pub url: String,
    /// The full bundled text (empty when it does not match the registry's hash; `message` then says so).
    pub text: String,
    pub sha256: String,
}

/// One registry model with its accept and install state (docs/generator.md 5.5).
#[derive(Debug, Clone, Serialize)]
pub struct ModelView {
    pub id: String,
    pub name: String,
    #[serde(rename = "for")]
    pub for_: String,
    pub steps: Vec<String>,
    pub licence: LicenceLine,
    pub size_bytes: u64,
    /// The record, even if stale.
    pub accepted: Option<AcceptRecord>,
    /// The record matches the current licence text.
    pub accept_valid: bool,
    pub state: ModelState,
    pub done_bytes: u64,
    pub message: Option<String>,
    /// The root folder of the adopted or installed files; before that, where files of the right sizes already are
    /// (every one of them, sizes only, nothing read): its button then checks those instead of downloading.
    pub found_at: Option<String>,
}

#[derive(Debug, Clone, Serialize)]
pub struct LicenceLine {
    pub name: String,
    pub url: String,
    pub text: String,
    pub sha256: String,
}

/// One version as `list_versions` returns it: with the model its tile and its picture show, if it has one.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct ListedVersion {
    #[serde(flatten)]
    pub entry: VersionEntry,
    pub model: Option<state::ShownModel>,
    /// The file with what is under its skin (D61, D77). Null when it was saved without inside parts, or never had any.
    pub inside: Option<state::InsideFile>,
    /// Its drawn sheet, relative to the asset folder, once there is one.
    pub drawing: Option<String>,
    /// The drawings to pick from (D74), in order; empty for a version made the ordinary way.
    pub sheets: Vec<draws::Drawing>,
    /// What it was made from when nothing was drawn: the dense model, relative to the asset folder.
    pub source: Option<String>,
    /// Why it did not finish and what can be done (trouble.rs). Null for a finished one and the one being made.
    pub trouble: Option<Trouble>,
    /// How tall its game files stand, against the asset's real height (D31). Null when it has none, or is not finished.
    pub files: Option<FilesSize>,
}

/// What a press on Make or Try again came to: a version's number, or its place in the line.
#[derive(Debug, Clone, Default, PartialEq, Serialize)]
pub struct Asked {
    pub n: Option<u32>,
    pub asset: Option<String>,
    pub waits: Option<String>,
}

/// The note an unfinished version was made from, for the why of the one tried in its place: that one starts from its
/// settings, so the note is in them, and it would show nowhere else. One tried again itself has it from further back.
fn note_of(asset: &Path, v: &Version) -> String {
    let mut v = v.clone();
    loop {
        if let Some(note) = v.note.as_deref().map(str::trim).filter(|n| !n.is_empty()) {
            let whose = match v.why.by.as_str() {
                "you" => "Your note".to_string(),
                by => format!("{by}'s note"),
            };
            return format!(" {whose} for Version {}: “{note}”", v.n);
        }
        let earlier = v
            .from
            .filter(|f| v.why.kind == WhyKind::Redo && *f < v.n)
            .and_then(|f| versions::read(asset, f).ok())
            .map(|e| e.version)
            .filter(|e| e.state != VersionState::Done);
        match earlier {
            Some(e) => v = e,
            None => return String::new(),
        }
    }
}

/// Passes a stage run's events on, and gives the line its turn when it ends.
struct AfterRun {
    inner: Arc<dyn Sink>,
    svc: Service,
}

impl Sink for AfterRun {
    fn emit(&self, ev: RunEvent) {
        let over = matches!(ev, RunEvent::Finished { .. });
        self.inner.emit(ev);
        if over {
            self.svc.pump();
        }
    }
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
        let dir = settings_path
            .parent()
            .map(Path::to_path_buf)
            .unwrap_or_default();
        let svc = Service {
            // beside the settings unless told otherwise, so a test or the dev bridge never writes in the home folder
            sets_home: Arc::new(Mutex::new(settings_path.with_file_name("sets"))),
            line: Arc::new(Mutex::new(Line::load(&dir))),
            settings_path,
            settings: Arc::new(Mutex::new(settings)),
            asset: Arc::default(),
            // stops what an app that was killed left running, before anything here can start
            runner: Runner::guarded(&dir),
            maker: Maker::default(),
            shows: Arc::default(),
            presents: Arc::new(Presents::load(&dir.join("presented"))),
            installer: Installer::default(),
            guesser: Guesser::default(),
            files: Files::default(),
            sizing: Arc::default(),
            pretend: Arc::default(),
            edits: Arc::default(),
        };
        let next = svc.clone();
        svc.maker.when_free(move || {
            next.size_after_make();
            next.pump()
        });
        Ok(svc)
    }

    /// The app is closing: stop the make going on and wait for it. What waits in line stays in its file.
    pub fn close(&self) {
        self.presents.close();
        self.edits.close();
        self.guesser.close();
        self.files.close();
        self.maker.close(&self.runner);
    }

    /// Make new sets in this folder (the app window: `sets::HOME_FOLDER` in the person's home folder).
    pub fn with_sets_home(self, sets_home: PathBuf) -> Service {
        *self.sets_home.lock().unwrap() = sets_home;
        self
    }

    /// Pretend this hardware in `read_hardware` (the dev bridge's `--pretend-hardware`, and tests). Never the app window.
    pub fn with_pretend_hardware(self, p: Pretend) -> Service {
        *self.pretend.lock().unwrap() = Some(p);
        self
    }

    fn sets_home(&self) -> PathBuf {
        self.sets_home.lock().unwrap().clone()
    }

    /// The model gate over the current settings and this settings file's records.
    pub fn gate(&self) -> Gate {
        Gate::new(&self.get_settings(), &self.settings_path)
    }

    /// The gate that also queues a re-check of a model whose files changed on disk.
    fn gate_rechecking(&self, sink: &Arc<dyn Sink>) -> Gate {
        self.gate().with_recheck(&self.installer, sink.clone())
    }

    // ---- models and licences (docs/generator.md 3 to 5) ----

    /// Every registry model, with its licence text, accept record and install state.
    pub fn list_models(&self) -> crate::Result<Vec<ModelView>> {
        let g = self.gate();
        let root = g.root()?;
        let reg = g.registry()?;
        let acc = g.accepted()?;
        let inst = g.installed()?;
        let cfg = g.install_config(&reg)?;
        Ok(reg
            .models
            .iter()
            .map(|m| {
                let text = models::licence_text(&root, m);
                let rec = acc.record(&m.id).cloned();
                let accept_valid = licences::valid(&root, m, rec.as_ref());
                let ready = install::readiness(&inst, m);
                let live = self.installer.live(&m.id);
                let busy = self.installer.busy(&m.id);
                let (state, done_bytes, mut message) = match (&live, &ready) {
                    (Some(l), _) if busy => (l.state, l.done_bytes, l.message.clone()),
                    (_, Readiness::Ready) => (ModelState::Ready, m.size_bytes(), None),
                    (Some(l), _) if matches!(l.state, ModelState::Failed | ModelState::Cancelled) => {
                        (l.state, l.done_bytes, l.message.clone())
                    }
                    (_, Readiness::Stale) => (
                        ModelState::Missing,
                        0,
                        Some("Its files changed on this Mac; Pipeline checks them again before the next make".into()),
                    ),
                    _ => (ModelState::Missing, 0, None),
                };
                if let Err(e) = &text {
                    message = Some(e.clone());
                }
                let found_at = (ready == Readiness::Ready)
                    .then(|| {
                        m.folders()
                            .first()
                            .and_then(|f| install::folder_root(&inst, m, f))
                    })
                    .flatten()
                    .or_else(|| {
                        (ready != Readiness::Ready)
                            .then(|| install::seen_on_disk(&inst, m, &cfg))
                            .flatten()
                    })
                    .map(|p| p.display().to_string());
                ModelView {
                    id: m.id.clone(),
                    name: m.name.clone(),
                    for_: m.for_.clone(),
                    steps: m.steps.clone(),
                    licence: LicenceLine {
                        name: m.licence.name.clone(),
                        url: m.licence.url.clone(),
                        text: text.unwrap_or_default(),
                        sha256: m.licence.sha256.clone(),
                    },
                    size_bytes: m.size_bytes(),
                    accepted: rec,
                    accept_valid,
                    state,
                    done_bytes,
                    message,
                    found_at,
                }
            })
            .collect())
    }

    // ---- this Mac's hardware (D32) ----

    /// The models a first make from a picture or words loads, and what each still costs on disk: nothing when it is
    /// installed or its files were found on this Mac; a drawer's 8-bit copy until it is saved under `derived/`.
    fn hardware_needs(&self) -> crate::Result<Vec<ModelNeed>> {
        let g = self.gate();
        let reg = g.registry()?;
        let inst = g.installed()?;
        let cfg = g.install_config(&reg)?;
        let derived = g.settings.models_dir(&g.settings_dir).join("derived");
        let mut ids: Vec<&str> = hardware::BUILD_MODELS.to_vec();
        ids.extend(hardware::DRAWERS);
        if g.settings.delight_dropped() {
            ids.push(hardware::DELIGHT_MODEL);
        }
        Ok(ids
            .into_iter()
            .filter_map(|id| reg.get(id).ok())
            .map(|m| {
                let here = install::readiness(&inst, m) != install::Readiness::Missing
                    || install::seen_on_disk(&inst, m, &cfg).is_some();
                let copy = hardware::Q8_COPIES
                    .iter()
                    .find(|(id, _)| *id == m.id)
                    .filter(|_| !derived.join(format!("{}-q8", m.id)).is_dir())
                    .map_or(0, |(_, b)| *b);
                // a download stopped part way keeps its bytes (its .part files), so only the rest is still to come
                let fetched = self
                    .installer
                    .live(&m.id)
                    .filter(|l| matches!(l.state, ModelState::Downloading | ModelState::Cancelled))
                    .map_or(0, |l| l.done_bytes);
                ModelNeed {
                    id: m.id.clone(),
                    download: if here {
                        0
                    } else {
                        m.size_bytes().saturating_sub(fetched)
                    },
                    copy,
                }
            })
            .collect())
    }

    /// This Mac's chip, memory, macOS and free space, judged against what a first make needs (hardware.rs). Read on
    /// this Mac only; nothing is sent anywhere.
    pub fn read_hardware(&self) -> crate::Result<hardware::Report> {
        let st = self.get_settings();
        let dir = self
            .settings_path
            .parent()
            .map(Path::to_path_buf)
            .unwrap_or_default();
        let sets_dir = self
            .last_place()
            .asset
            .and_then(|a| Path::new(&a).parent().map(Path::to_path_buf))
            .or_else(|| self.last_place().set.map(PathBuf::from))
            .unwrap_or_else(|| self.sets_home());
        let mut facts = hardware::read(&st.models_dir(&dir), &sets_dir);
        if let Some(p) = self.pretend.lock().unwrap().as_ref() {
            facts = p.apply(facts);
        }
        let needs = self.hardware_needs()?;
        Ok(hardware::judge(
            &facts,
            &needs,
            hardware::read_dismissed(&self.settings_path).as_deref(),
        ))
    }

    /// The person closed the banner: keep it closed while `key` (the facts it stood on) stays the same.
    pub fn dismiss_hardware(&self, key: &str) -> crate::Result<hardware::Report> {
        if key.trim().is_empty() {
            return Err("nothing to dismiss".into());
        }
        hardware::write_dismissed(&self.settings_path, key)?;
        self.read_hardware()
    }

    /// One model's licence text, refused when the bundled file does not hash to the registry's value.
    pub fn read_licence(&self, id: &str) -> crate::Result<LicenceView> {
        let g = self.gate();
        let reg = g.registry()?;
        let m = reg.get(id)?;
        Ok(LicenceView {
            id: m.id.clone(),
            name: m.licence.name.clone(),
            url: m.licence.url.clone(),
            text: models::licence_text(&g.root()?, m)?,
            sha256: m.licence.sha256.clone(),
        })
    }

    /// Every model whose licence is not validly accepted: while there is one, the app shows only the agreements screen
    /// (D29). Reads the registry, the accept records and the texts, never the install record, so a broken install
    /// record cannot hold the app shut.
    pub fn licences_due(&self) -> crate::Result<LicencesDue> {
        let g = self.gate();
        let reg = g.registry()?;
        let acc = g.accepted()?;
        Ok(LicencesDue {
            models: licences::due(&g.root()?, &reg, &acc)?
                .into_iter()
                .map(|m| DueLicence {
                    id: m.id.clone(),
                    name: m.name.clone(),
                    for_: m.for_.clone(),
                    licence: DueText {
                        name: m.licence.name.clone(),
                        url: m.licence.url.clone(),
                        sha256: m.licence.sha256.clone(),
                    },
                })
                .collect(),
            again: !acc.accepted.is_empty(),
        })
    }

    /// The source page of a model's licence, for the person's own browser. Only an address the registry lists.
    pub fn licence_url(&self, id: &str) -> crate::Result<String> {
        let url = self.gate().registry()?.get(id)?.licence.url.clone();
        if !url.starts_with("https://") {
            return Err(format!("{id}: its licence page is not an https address"));
        }
        Ok(url)
    }

    /// Record that the user accepted exactly the licences the screen listed, all or nothing. Only the user's own click
    /// may call this: the dev bridge serves it only with --allow-accept and never on the real settings file. Models
    /// whose files are all on this Mac already are then checked; nothing is downloaded.
    pub fn accept_licences(
        &self,
        list: &[Agreed],
        sink: Arc<dyn Sink>,
    ) -> crate::Result<Vec<AcceptRecord>> {
        let g = self.gate();
        let reg = g.registry()?;
        let recs = licences::accept(&g.accepted_file(), &g.root()?, &reg, list)?;
        // the accept stands whatever becomes of the check: a model not checked here keeps its button in Settings
        if let (Ok(inst), Ok(mut cfg)) = (g.installed(), g.install_config(&reg)) {
            cfg.check_only = true;
            let here: Vec<models::Model> = recs
                .iter()
                .filter_map(|r| reg.get(&r.model).ok())
                .filter(|m| install::readiness(&inst, m) != Readiness::Ready)
                .filter(|m| install::seen_on_disk(&inst, m, &cfg).is_some())
                .cloned()
                .collect();
            self.installer.install(here, &cfg, sink);
        }
        Ok(recs)
    }

    /// Queue models to be found on this Mac or downloaded. Refused, with nothing queued, unless every one has a
    /// valid accept.
    pub fn install_models(&self, ids: &[String], sink: Arc<dyn Sink>) -> crate::Result<()> {
        let g = self.gate();
        let root = g.root()?;
        let reg = g.registry()?;
        let acc = g.accepted()?;
        let mut list = vec![];
        for id in ids {
            let m = reg.get(id)?;
            if !licences::valid(&root, m, acc.record(id)) {
                return Err(format!(
                    "{}: accept its licence first; nothing was downloaded",
                    m.short_name()
                ));
            }
            list.push(m.clone());
        }
        let cfg = g.install_config(&reg)?;
        self.installer.install(list, &cfg, sink);
        Ok(())
    }

    pub fn cancel_install(&self, id: &str) -> crate::Result<()> {
        self.installer.cancel(id)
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
        if let Some(set) = p.parent() {
            self.remember_set(set);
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

    /// The commands a run would start, without starting them. Refused when a step in the range needs a model that is
    /// not accepted and installed.
    pub fn plan(&self, req: &RunRequest) -> crate::Result<Vec<CommandSpec>> {
        self.plan_with(req, self.gate())
    }

    fn plan_with(&self, req: &RunRequest, gate: Gate) -> crate::Result<Vec<CommandSpec>> {
        let asset = self.current()?;
        let s = gate.settings.clone();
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
        // the settings this run reads: flow.json, the asset's own, the --set overrides
        let (mut merged, _, own) = state::merged_settings(&asset, s.flow_json().as_deref());
        if !own && asset.join("settings.json").exists() {
            // make-asset's Python reads some files this cannot (NaN): never check the defaults in their place
            return Err(format!(
                "{}: not readable as JSON",
                asset.join("settings.json").display()
            ));
        }
        for kv in &req.sets {
            let (k, v) = kv.split_once('=').unwrap_or((kv, ""));
            merged[k] = serde_json::from_str(v).unwrap_or_else(|_| serde_json::Value::from(v));
        }
        for r in &ranges {
            gate.check(&merged, Some(&r.steps()))?;
        }
        let env = gate.env();
        Ok(ranges
            .iter()
            .map(|r| flow::make_asset_command(&s.python(), &make_asset, &asset, r, &req.sets, &env))
            .collect())
    }

    pub fn run(&self, req: &RunRequest, sink: Arc<dyn Sink>) -> crate::Result<RunStarted> {
        let specs = self.plan_with(req, self.gate_rechecking(&sink))?;
        let l = self.line.lock().unwrap();
        self.maker.check_free(&self.runner)?;
        if l.turn().is_some() {
            return Err("One make at a time: another one is about to start".into());
        }
        let commands = specs.iter().map(CommandSpec::line).collect();
        let cwd = self.get_settings().pipeline_root();
        let after = Arc::new(AfterRun {
            inner: sink,
            svc: self.clone(),
        });
        let run = self.runner.start(specs, cwd, after)?;
        Ok(RunStarted { run, commands })
    }

    pub fn cancel_run(&self, run: u64) -> crate::Result<()> {
        self.runner.cancel(run)
    }

    // ---- versions (D20) ----

    pub(crate) fn asset_dir(path: &str) -> crate::Result<PathBuf> {
        let p = PathBuf::from(path);
        if !p.is_dir() {
            return Err(format!("no such asset folder: {path}"));
        }
        Ok(p.canonicalize().unwrap_or(p))
    }

    /// A version left `running` (or waiting on an agent that is no longer asked) by an app that closed mid-make
    /// reads as stopped. Only the answer changes, not the file.
    /// One whose ending could not be written (a full disk) reads as it ended.
    fn fix_stale(&self, asset: &Path, mut e: VersionEntry) -> VersionEntry {
        let open = |v: &Version| match v.state {
            VersionState::Running => true,
            VersionState::WaitingForAgent => v.message.is_none(),
            _ => false,
        };
        let kept = |e: &mut VersionEntry| {
            let v = self.maker.unsaved(asset, e.version.n);
            v.map(|v| e.version = v).is_some()
        };
        kept(&mut e);
        if e.version.state == VersionState::WaitingForPick
            && !draws::list(asset, &e.version).iter().any(|d| d.usable)
        {
            // its drawings were deleted: there is nothing to wait for
            e.version.state = VersionState::Stopped;
            e.version.message = Some(trouble::STOPPED.into());
        }
        if !open(&e.version) || self.maker.is_making(asset, e.version.n) {
            return e;
        }
        // its make may have ended between the read and now: look again before saying the app closed
        if !kept(&mut e)
            && let Ok(now) = versions::read(asset, e.version.n)
        {
            e = now;
        }
        let drawn = draws::open(&e.version)
            && draws::list(asset, &e.version).iter().all(|d| d.done);
        if open(&e.version) && drawn {
            // closed between the last drawing and saying so
            e.version.state = VersionState::WaitingForPick;
        } else if open(&e.version) {
            e.version.state = VersionState::Stopped;
            e.version.message = Some(trouble::CLOSED.into());
        }
        e
    }

    /// Refuse while version `n`'s own file does not say yet how it ended.
    fn saved(&self, asset: &Path, n: u32) -> crate::Result<()> {
        self.maker.save_left();
        match self.maker.unsaved(asset, n) {
            None => Ok(()),
            Some(_) => Err(format!(
                "Version {n} could not be saved yet. Make room on the disk, then try again"
            )),
        }
    }

    /// What went wrong with a version and what can be done about it, from what its folder holds.
    fn trouble(&self, a: &Path, e: &VersionEntry) -> Option<Trouble> {
        let v = &e.version;
        if matches!(v.state, VersionState::Done | VersionState::Running) {
            return None;
        }
        let st = self.get_settings();
        let s =
            state::merged_settings_from(&versions::settings_file(a, e), st.flow_json().as_deref())
                .0;
        let dir = a.join(&e.dir);
        let log = std::fs::read(dir.join("run.log"))
            .ok()
            .map(|b| String::from_utf8_lossy(&b).into_owned());
        let picked = v.drawings.as_ref().and_then(|d| d.picked);
        let made = Made {
            generated: models::generator(&s).is_some(),
            draws: models::concept_on(&s),
            from_finished: v.from.filter(|f| {
                versions::read(a, *f).is_ok_and(|b| b.version.state == VersionState::Done)
            }),
            has_drawing: dir.join("concept/concept.json").is_file(),
            drawing: (draws::open(v) && picked.is_none())
                .then(|| draws::list(a, v).iter().any(|d| !d.done)),
            picked,
        };
        trouble::of(v, log.as_deref(), made, &agent::reader(&st))
    }

    /// Every version of an asset, oldest first.
    pub fn list_versions(&self, asset: &str) -> crate::Result<Vec<ListedVersion>> {
        self.maker.save_left();
        let a = Self::asset_dir(asset)?;
        let flow = self.get_settings().flow_json();
        Ok(versions::list(&a)
            .into_iter()
            .map(|e| {
                let entry = self.fix_stale(&a, e);
                let own = versions::settings_file(&a, &entry);
                let model = state::shown_model(&a, &entry.dir, &own, flow.as_deref());
                // an empty one was cut off by a full disk: there is nothing to show
                let there = |rel: String| {
                    let m = std::fs::metadata(a.join(&rel));
                    m.is_ok_and(|m| m.is_file() && m.len() > 0).then_some(rel)
                };
                let drawing = there(format!("{}/concept/sheet.png", entry.dir));
                let s = state::merged_settings_from(&own, flow.as_deref()).0;
                let source = (models::generator(&s).is_none())
                    .then(|| s["shape"].as_str().map(str::to_string))
                    .flatten()
                    .and_then(there);
                let inside = state::inside_file(&a, &entry.dir, &state::stem_of(&a, &s));
                let trouble = self.trouble(&a, &entry);
                let files = self.files_size(&a, &entry, &s);
                let sheets = draws::list(&a, &entry.version);
                ListedVersion {
                    sheets,
                    entry,
                    model,
                    inside,
                    drawing,
                    source,
                    trouble,
                    files,
                }
            })
            .collect())
    }

    /// One version, with its outputs read like an asset's state.
    pub fn read_version(&self, asset: &str, n: u32) -> crate::Result<VersionView> {
        self.maker.save_left();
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

    /// Make a version: now, or in line when a make runs or waits already (line.rs). Returns its number, or its place in
    /// the line. Refused, in words, when it could not start even if nothing else ran.
    pub fn make_version(&self, req: &MakeRequest, sink: Arc<dyn Sink>) -> crate::Result<Asked> {
        self.maker.save_left();
        // in place of the version of this asset being made now
        let here = Self::asset_dir(&req.asset).unwrap_or_default();
        let instead = self
            .making()
            .filter(|m| req.instead && Path::new(&m.asset) == here)
            .map(|m| m.n);
        let request = MakeRequest {
            instead: false,
            more: More::default(),
            ..req.clone()
        };
        let more = req.more.clone();
        let asked = self.submit(Want::Version { request, more }, instead.is_some(), sink)?;
        if let Some(n) = instead.filter(|_| asked.waits.is_some()) {
            // it may have just ended by itself: then the next in line, this one, is starting already and is not stopped
            let _ = self.maker.stop(&self.runner, Some((&here, n)));
        }
        Ok(asked)
    }

    /// Put a version that failed, stopped or never had its note read right, in the way trouble.rs says can work.
    pub fn try_again(&self, asset: &str, n: u32, sink: Arc<dyn Sink>) -> crate::Result<Asked> {
        self.maker.save_left();
        let a = Self::asset_dir(asset)?;
        let e = self.fix_stale(&a, versions::read(&a, n)?);
        let v = &e.version;
        let t = self
            .trouble(&a, &e)
            .ok_or_else(|| format!("There is nothing wrong with Version {n}"))?;
        let again = t
            .again
            .ok_or("Making it again as it is would fail the same way: say what to change")?;
        let mut more = More {
            again: Some(n),
            why: Some(format!("Version {n} did not finish.{}", note_of(&a, v))),
            ..Default::default()
        };
        if let Some(d) = v.drawings.as_ref() {
            return match d.picked {
                Some(k) => self.pick_drawing(asset, n, k, sink),
                None => self.draw_again(&a, n, true, sink),
            };
        }
        let mut request = MakeRequest {
            asset: a.display().to_string(),
            from: Some(n),
            ..Default::default()
        };
        match again {
            Again::Same => {}
            Again::Drawing => {
                let own = versions::settings_file(&a, &e);
                let was = state::merged_settings_from(&own, None).0["seed"].clone();
                more.why = Some(format!(
                    "Tried again with a new drawing. Version {n}: {}{}",
                    t.say,
                    note_of(&a, v)
                ));
                more.change = Some(SettingChange {
                    path: "seed".into(),
                    from: was,
                    to: make::random_seed().into(),
                    reason: "The same seed draws and builds the same thing again".into(),
                });
            }
            Again::Shape => {
                // the same seed, so the drawing is reused; only the build starts anew (trouble.rs gives this only to a
                // version that draws)
                let own = versions::settings_file(&a, &e);
                let was = state::merged_settings_from(&own, None).0["shape_seed"].clone();
                more.why = Some(format!(
                    "Made again: same drawing, new 3D shape. Version {n}: {}{}",
                    t.say,
                    note_of(&a, v)
                ));
                more.change = Some(SettingChange {
                    path: "shape_seed".into(),
                    from: was,
                    to: make::random_seed().into(),
                    reason: "A new random start for the 3D shape; the same drawing is kept".into(),
                });
            }
            Again::Note => {
                request.from = v.from;
                request.note = v.note.clone();
                request.pins = v.pins.clone();
                request.by = Some(v.why.by.clone());
                request.size = v
                    .settings_change
                    .iter()
                    .find(|c| c.path == "size")
                    .map(|c| c.to.clone());
            }
            Again::Read => {
                more = More {
                    resume: Some(n),
                    ..Default::default()
                };
            }
        }
        self.submit(Want::Version { request, more }, false, sink)
    }

    // ---- drawings to pick from (D74) ----

    /// What waits in line for version `n`'s drawings.
    fn draw_of(i: &Item, a: &Path, n: u32) -> Option<Draw> {
        match &i.want {
            Want::Version { request, more } if Path::new(&request.asset) == a => {
                more.draw.filter(|d| d.at() == Some(n))
            }
            _ => None,
        }
    }

    /// Put `draw` in line, or start it, in place of what waits there for the same version: the newest press counts. Under one
    /// hold of the line, so of two at once only one stays.
    fn submit_draw(
        &self,
        a: &Path,
        n: u32,
        draw: Draw,
        sink: Arc<dyn Sink>,
    ) -> crate::Result<Asked> {
        let request = MakeRequest {
            asset: a.display().to_string(),
            ..Default::default()
        };
        let more = More {
            draw: Some(draw),
            ..Default::default()
        };
        let mut l = self.line.lock().unwrap();
        let was = l.items.clone();
        l.items.retain(|i| Self::draw_of(i, a, n).is_none());
        let fewer = l.items.len() != was.len();
        let asked = match self.submit_in(&mut l, Want::Version { request, more }, false, &sink) {
            Ok(asked) => asked,
            Err(e) => {
                l.items = was;
                return Err(trouble::in_words(e));
            }
        };
        if fewer {
            l.save();
            sink.line(&l.views());
        }
        drop(l);
        self.pump();
        Ok(asked)
    }

    /// The version as it stands, when its drawings can be picked from or added to; not while one of them is being built.
    fn not_building(&self, a: &Path, n: u32) -> crate::Result<Version> {
        self.saved(a, n)?;
        let v = self.fix_stale(a, versions::read(a, n)?).version;
        match v.drawings.as_ref().and_then(|d| d.picked) {
            Some(k) if v.state == VersionState::Running => Err(format!(
                "Version {n} is being built from drawing {k}: stop it to pick another"
            )),
            _ => Ok(v),
        }
    }

    /// Build version `n` from its drawing `k`: now, or when its turn comes. The rest stop being drawn. After a build that was
    /// stopped or failed, the same one again or another.
    pub fn pick_drawing(
        &self,
        asset: &str,
        n: u32,
        k: u32,
        sink: Arc<dyn Sink>,
    ) -> crate::Result<Asked> {
        let a = Self::asset_dir(asset)?;
        draws::pickable(&a, &self.not_building(&a, n)?, k)?;
        let asked = self.submit_draw(&a, n, Draw::Pick { n, k }, sink)?;
        if asked.waits.is_some() {
            self.maker.stop_drawing(&self.runner, &a, n);
        }
        Ok(asked)
    }

    /// Draw four more for version `n`, beside the ones it has.
    pub fn draw_more(&self, asset: &str, n: u32, sink: Arc<dyn Sink>) -> crate::Result<Asked> {
        let a = Self::asset_dir(asset)?;
        self.draw_again(&a, n, false, sink)
    }

    fn draw_again(
        &self,
        a: &Path,
        n: u32,
        rest: bool,
        sink: Arc<dyn Sink>,
    ) -> crate::Result<Asked> {
        draws::next(a, Some(&self.not_building(a, n)?), 1, false)?;
        if self.maker.is_making(a, n) {
            return Err(format!("Version {n} is being drawn already"));
        }
        let picked = self.line.lock().unwrap().items.iter().find_map(|i| {
            match Self::draw_of(i, a, n) {
                Some(Draw::Pick { k, .. }) => Some(k),
                _ => None,
            }
        });
        if let Some(k) = picked {
            return Err(format!(
                "Version {n} waits in line to be built from drawing {k}: take that out of the line first"
            ));
        }
        self.submit_draw(a, n, Draw::More { n, rest }, sink)
    }

    /// None of version `n`'s drawings will do: it stops waiting for a pick. They stay, and one can still be picked.
    pub fn stop_picking(&self, asset: &str, n: u32, sink: Arc<dyn Sink>) -> crate::Result<()> {
        let a = Self::asset_dir(asset)?;
        self.saved(&a, n)?;
        let e = self.fix_stale(&a, versions::read(&a, n)?);
        if e.version.state != VersionState::WaitingForPick {
            return Err(format!("Version {n} is not waiting for you to pick a drawing"));
        }
        {
            let mut l = self.line.lock().unwrap();
            l.items.retain(|i| Self::draw_of(i, &a, n).is_none());
            l.save();
            sink.line(&l.views());
        }
        self.maker.stop_waiting(&a, n, sink.as_ref());
        Ok(())
    }

    // ---- the line (D30, change 8) ----

    fn submit(&self, want: Want, first: bool, sink: Arc<dyn Sink>) -> crate::Result<Asked> {
        self.submit_raw(want, first, sink)
            .map_err(trouble::in_words)
    }

    fn submit_raw(&self, want: Want, first: bool, sink: Arc<dyn Sink>) -> crate::Result<Asked> {
        let mut l = self.line.lock().unwrap();
        let asked = self.submit_in(&mut l, want, first, &sink)?;
        drop(l);
        if asked.waits.is_some() {
            // the one that ran may have ended just now
            self.pump();
        }
        Ok(asked)
    }

    /// The same, with the line held by the caller, who lets go of it and calls `pump`.
    fn submit_in(
        &self,
        l: &mut Line,
        want: Want,
        first: bool,
        sink: &Arc<dyn Sink>,
    ) -> crate::Result<Asked> {
        let free = self.maker.check_free(&self.runner).is_ok();
        if free && (first || l.turn().is_none()) {
            return self.begin(&want, sink.clone());
        }
        if let Want::Version { request, more } = &want {
            let req = MakeRequest {
                more: more.clone(),
                ..request.clone()
            };
            // Enter pressed twice: the second finds the first being made already
            if let Some(n) = self.maker.making_this(&req).filter(|_| !first) {
                return Ok(Asked {
                    n: Some(n),
                    ..Default::default()
                });
            }
            self.maker.check(&self.gate_rechecking(sink), &req)?;
        }
        let id = l.add(want, first, sink.clone())?;
        sink.line(&l.views());
        Ok(Asked {
            waits: Some(id),
            ..Default::default()
        })
    }

    /// Start one make. The line is locked by the caller and nothing runs.
    fn begin(&self, want: &Want, sink: Arc<dyn Sink>) -> crate::Result<Asked> {
        match want {
            Want::Version { request, more } => {
                let req = MakeRequest {
                    more: more.clone(),
                    ..request.clone()
                };
                let gate = self.gate_rechecking(&sink);
                let n = self.maker.make_version(&gate, &self.runner, &req, sink)?;
                Ok(Asked {
                    n: Some(n),
                    ..Default::default()
                })
            }
            Want::Asset {
                input,
                set,
                size,
                draw_four,
            } => {
                let r =
                    self.start_new(input, set.as_deref(), size.as_ref(), *draw_four, sink)?;
                if !r.ok {
                    return Err(r.message.unwrap_or_default());
                }
                Ok(Asked {
                    n: r.n,
                    asset: r.asset,
                    waits: None,
                })
            }
        }
    }

    /// Start the next make in line, if nothing runs. On its own thread: it is called where a make has just ended.
    fn pump(&self) {
        let svc = self.clone();
        std::thread::spawn(move || {
            let mut l = svc.line.lock().unwrap();
            // nothing of ours will say when another copy of the app is done: look again
            while l.turn().is_some() && svc.runner.held_elsewhere() {
                drop(l);
                std::thread::sleep(std::time::Duration::from_secs(1));
                l = svc.line.lock().unwrap();
            }
            while svc.maker.check_free(&svc.runner).is_ok()
                && let Some(i) = l.turn()
            {
                let Some(sink) = l.items[i].sink.clone() else {
                    l.items[i].held = true;
                    continue;
                };
                match svc.begin(&l.items[i].want.clone(), sink.clone()) {
                    Ok(_) => {
                        let it = l.items.remove(i);
                        l.forget(&it.id);
                    }
                    Err(e) => {
                        // it keeps its place and its words, says why, and the next one gets its turn
                        l.items[i].held = true;
                        l.items[i].problem = Some(trouble::in_words(e));
                    }
                }
                l.save();
                sink.line(&l.views());
            }
        });
    }

    /// The makes that wait, in the order they will start.
    pub fn waiting_makes(&self) -> Vec<Waiting> {
        self.line.lock().unwrap().views()
    }

    /// Take a make out of the line. Nothing was made for it yet.
    pub fn remove_waiting(&self, id: &str, sink: Arc<dyn Sink>) -> crate::Result<()> {
        let mut l = self.line.lock().unwrap();
        let i = l
            .items
            .iter()
            .position(|i| i.id == id)
            .ok_or("It is not waiting any more")?;
        l.items.remove(i);
        l.forget(id);
        l.save();
        sink.line(&l.views());
        Ok(())
    }

    /// Give makes that wait for the person their turn: one, or (`None`) all of them.
    pub fn start_waiting(&self, id: Option<&str>, sink: Arc<dyn Sink>) -> crate::Result<()> {
        let mut l = self.line.lock().unwrap();
        let mut any = false;
        for i in l
            .items
            .iter_mut()
            .filter(|i| i.held && id.is_none_or(|x| x == i.id))
        {
            i.held = false;
            i.problem = None;
            i.sink = Some(sink.clone());
            any = true;
        }
        if !any {
            return Err("It is not waiting any more".into());
        }
        sink.line(&l.views());
        drop(l);
        self.pump();
        Ok(())
    }

    /// Stop the make going on. Only that one: the next in line starts.
    pub fn stop_make(&self) -> crate::Result<()> {
        self.maker.stop(&self.runner, None)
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
        self.saved(&a, n)?;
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
        make::tell(&a, &e.version, sink.as_ref());
        // it stands in the set now, whose pieces are shown and written at their real heights
        self.size_files(&a, n, sink);
        Ok(e)
    }

    /// Undo an accept: the set's lineup falls back to the version accepted before it, or none.
    pub fn unaccept_version(
        &self,
        asset: &str,
        n: u32,
        sink: Arc<dyn Sink>,
    ) -> crate::Result<VersionEntry> {
        let a = Self::asset_dir(asset)?;
        self.saved(&a, n)?;
        let mut e = versions::read(&a, n)?;
        if !e.version.accepted {
            return Err(format!("Version {n} is not accepted"));
        }
        e.version.accepted = false;
        versions::write(&a, &e.version)?;
        make::tell(&a, &e.version, sink.as_ref());
        Ok(e)
    }

    /// The folder that holds a version's game files for one engine ("sbox", "unreal", "roblox"), or all of them. The
    /// window opens it; nothing else does.
    pub fn files_folder(
        &self,
        asset: &str,
        n: u32,
        engine: Option<&str>,
    ) -> crate::Result<PathBuf> {
        let a = Self::asset_dir(asset)?;
        let e = versions::read(&a, n)?;
        let flow = self.get_settings().flow_json();
        let own = versions::settings_file(&a, &e);
        let stem = state::stem_of(&a, &state::merged_settings_from(&own, flow.as_deref()).0);
        let mut p = a.join(&e.dir).join("export").join(stem);
        if let Some(x) = engine {
            if !state::ENGINES.contains(&x) {
                return Err(format!("no such engine: {x}"));
            }
            p.push(x);
        }
        if !p.is_dir() {
            return Err(format!(
                "Version {n}'s game files are not on this Mac any more: {}",
                p.display()
            ));
        }
        Ok(p)
    }

    /// Go back to a finished version: a new version that is a copy of it. No version is changed or taken away.
    pub fn go_back_to_version(
        &self,
        asset: &str,
        n: u32,
        sink: Arc<dyn Sink>,
    ) -> crate::Result<VersionEntry> {
        let a = Self::asset_dir(asset)?;
        self.saved(&a, n)?;
        let e = {
            // not a copy of game files half way from one size to another
            let dir = a.join(versions::read(&a, n)?.dir);
            let _still = height::hold_still(&dir);
            self.maker.go_back(&self.runner, &a, n, sink.as_ref())?
        };
        self.size_files(&a, e.version.n, sink);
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

    /// Remembering a set is a convenience: what was asked for goes ahead even if this save fails.
    fn remember_set(&self, set: &Path) {
        if let Err(e) = sets::remember(&self.settings_path, set) {
            eprintln!("could not remember the set: {e}");
        }
    }

    /// Make a new, empty set in the sets folder. Never writes into a folder that is already there: the next free name
    /// is taken. No name: "My set".
    pub fn create_set(&self, name: Option<&str>) -> crate::Result<SetView> {
        let p = sets::create(&self.sets_home(), name.unwrap_or(sets::FIRST_SET))?;
        self.remember_set(&p);
        self.read_set(&p.display().to_string())
    }

    /// The sets this app knows and that are still there, the one opened last first: those opened before, the last
    /// asset's, and those in the sets folder.
    pub fn list_sets(&self) -> Vec<KnownSet> {
        let mut dirs = sets::known(&self.settings_path);
        dirs.extend(
            self.get_settings()
                .last_asset
                .and_then(|a| Path::new(&a).parent().map(Path::to_path_buf)),
        );
        let mut made: Vec<PathBuf> = std::fs::read_dir(self.sets_home())
            .into_iter()
            .flatten()
            .flatten()
            .map(|e| e.path())
            .map(|p| p.canonicalize().unwrap_or(p))
            .collect();
        made.sort();
        dirs.extend(made);
        let mut out: Vec<KnownSet> = vec![];
        for p in dirs.iter().filter(|p| sets::is_set(p)) {
            let path = p.display().to_string();
            if out.iter().all(|k| k.path != path) {
                out.push(KnownSet {
                    name: sets::read_set_json(p).name,
                    path,
                });
            }
        }
        out
    }

    /// Open a set the person picked: its folder, or an asset's folder inside it (then that asset is named too). Writes
    /// nothing in it. A folder that is neither is refused.
    pub fn open_set(&self, path: &str) -> crate::Result<OpenedSet> {
        let p = Path::new(path);
        if !p.is_dir() {
            return Err(format!("no such set folder: {path}"));
        }
        let p = p.canonicalize().map_err(|e| format!("{path}: {e}"))?;
        let (set, asset) = if sets::is_set(&p) {
            (p, None)
        } else if let (true, Some(set)) = (sets::is_asset(&p), p.parent()) {
            (set.to_path_buf(), Some(p.display().to_string()))
        } else {
            let name = p.file_name().unwrap_or_default().to_string_lossy();
            return Err(format!(
                "There are no assets in \"{name}\". Pick the folder your assets are in"
            ));
        };
        self.remember_set(&set);
        let j = sets::read_set_json(&set);
        Ok(OpenedSet {
            name: j.name,
            path: set.display().to_string(),
            brief: j.brief,
            asset,
        })
    }

    /// What to show when the app opens: the last asset, else (it is gone, or none was opened) the last set, else
    /// nothing.
    pub fn last_place(&self) -> LastPlace {
        let asset = self
            .get_settings()
            .last_asset
            .filter(|a| Path::new(a).is_dir());
        LastPlace {
            set: match asset {
                Some(_) => None,
                None => sets::known(&self.settings_path)
                    .into_iter()
                    .find(|p| sets::is_set(p))
                    .map(|p| p.display().to_string()),
            },
            asset,
        }
    }

    pub fn list_set(&self, set: &str) -> crate::Result<Vec<Piece>> {
        self.maker.save_left();
        let making = self.maker.making();
        let m = making
            .as_ref()
            .map(|m| (PathBuf::from(&m.asset), m.step.clone()));
        let mut all = sets::list_set(
            Path::new(set),
            self.get_settings().flow_json().as_deref(),
            m.as_ref().map(|(p, s)| (p.as_path(), s.as_deref())),
        )?;
        for p in &mut all {
            let a = PathBuf::from(&p.asset);
            p.height = self.height_of(&a);
            let Some(e) = p.latest.and_then(|n| versions::read(&a, n).ok()) else {
                continue;
            };
            let e = self.fix_stale(&a, e);
            p.state = Some(e.version.state);
            let older = p.to_pick.take().filter(|t| t.n != e.version.n);
            let older = older.and_then(|t| versions::read(&a, t.n).ok());
            p.to_pick = [Some(e.clone()), older.map(|o| self.fix_stale(&a, o))]
                .into_iter()
                .flatten()
                .find(|e| e.version.state == VersionState::WaitingForPick)
                .map(|e| sets::ToPick {
                    n: e.version.n,
                    drawings: draws::list(&a, &e.version).iter().filter(|d| d.usable).count(),
                });
            // the newest version only: one made after it is the answer to it
            let closed = e.version.message.as_deref() == Some(trouble::CLOSED);
            if e.version.state == VersionState::Failed || closed {
                p.failed = self.trouble(&a, &e).map(|t| sets::Failed {
                    n: e.version.n,
                    say: t.say,
                    closed,
                });
            }
        }
        Ok(all)
    }

    // ---- real heights (D31) ----

    /// An asset's real height, who set it, and whether a guess is on its way.
    pub fn read_height(&self, asset: &str) -> crate::Result<HeightView> {
        Ok(self.height_of(&Self::asset_dir(asset)?))
    }

    fn height_of(&self, a: &Path) -> HeightView {
        let asking = self
            .guesser
            .asking(&a.canonicalize().unwrap_or_else(|_| a.to_path_buf()));
        // read after that: a guess that has just landed is never "not known, and nobody is asked"
        let h = height::read(a);
        HeightView {
            metres: h.as_ref().and_then(|h| h.metres),
            by: h.as_ref().map(|h| h.by),
            said_by: h.as_ref().and_then(|h| h.said_by.clone()),
            asking: asking && h.is_none(),
        }
    }

    /// The person's own height for an asset. It is saved at once, whatever runs. Then the game files that are used are
    /// written at it, in the background: the version that stands in the set's, the newest finished one's, and those of one
    /// being made as soon as it is finished.
    pub fn set_height(
        &self,
        asset: &str,
        metres: f64,
        sink: Arc<dyn Sink>,
    ) -> crate::Result<HeightView> {
        let a = Self::asset_dir(asset)?;
        if !sets::is_asset(&a) {
            return Err(format!("not an asset folder: {asset}"));
        }
        height::set(&a, metres).map_err(trouble::in_words)?;
        let h = self.height_of(&a);
        height::tell(&a, h.clone(), sink.as_ref());
        self.size_after(&a, sink.clone());
        self.size_used(&a, sink);
        Ok(h)
    }

    /// Guess the height of every asset in a set that has none, in the background. Writes a height.json and nothing else.
    pub fn guess_heights(&self, set: &str, sink: Arc<dyn Sink>) {
        let all = std::fs::read_dir(set).into_iter().flatten().flatten();
        let mut all: Vec<PathBuf> = all
            .map(|e| e.path())
            .filter(|p| sets::is_asset(p))
            .map(|p| p.canonicalize().unwrap_or(p))
            .collect();
        all.sort();
        self.guess(&all, sink);
    }

    fn guess(&self, assets: &[PathBuf], sink: Arc<dyn Sink>) {
        let cwd = self.settings_path.parent().unwrap_or(Path::new("."));
        let svc = self.clone();
        self.guesser
            .guess(assets, &self.get_settings(), cwd, move |a| {
                height::tell(a, svc.height_of(a), sink.as_ref());
                svc.size_after(a, sink.clone());
                if svc.sizing.lock().unwrap().fresh.contains(a) {
                    svc.size_used(a, sink.clone());
                }
            });
    }

    /// The version of this asset being made now, if there is one, is looked at again when it is finished.
    fn size_after(&self, a: &Path, sink: Arc<dyn Sink>) {
        if let Some(m) = self.making().filter(|m| Path::new(&m.asset) == a) {
            let key = (a.to_path_buf(), m.n);
            self.sizing.lock().unwrap().after_make.insert(key, sink);
            // it may have finished in between
            self.size_after_make();
        }
    }

    fn size_after_make(&self) {
        let over: Vec<_> = {
            let mut s = self.sizing.lock().unwrap();
            let keys: Vec<_> = s.after_make.keys().cloned().collect();
            keys.into_iter()
                .filter(|(a, n)| !self.maker.is_making(a, *n))
                .filter_map(|k| s.after_make.remove(&k).map(|sink| (k, sink)))
                .collect()
        };
        for ((a, n), sink) in over {
            self.size_files(&a, n, sink);
        }
    }

    /// The versions whose game files are used: the one that stands in the set, and the newest finished one.
    fn size_used(&self, a: &Path, sink: Arc<dyn Sink>) {
        let all = versions::list(a);
        let done = |e: &&VersionEntry| e.version.state == VersionState::Done;
        let used: HashSet<u32> = [
            all.iter().rev().filter(done).find(|e| e.version.accepted),
            all.iter().rev().find(done),
        ]
        .into_iter()
        .flatten()
        .map(|e| e.version.n)
        .collect();
        for n in used {
            self.size_files(a, n, sink.clone());
        }
    }

    /// Write a version's game files at the asset's height, if it has one and they have another; or for the first time,
    /// when it has none (a version an AI edit saved, D52), at that height or else the model's own size.
    pub(crate) fn size_files(&self, a: &Path, n: u32, sink: Arc<dyn Sink>) {
        match self.rewrite_of(a, n) {
            Ok(w) => {
                let (svc, a) = (self.clone(), a.to_path_buf());
                self.files.write(w, move || {
                    height::tell(&a, svc.height_of(&a), sink.as_ref())
                });
            }
            // not finished, or a stage run writes there: its files say what size they have
            Err(e) => eprintln!("game files of Version {n}: {e}"),
        }
    }

    fn rewrite_of(&self, a: &Path, n: u32) -> crate::Result<Rewrite> {
        self.saved(a, n)?;
        let e = self.maker.finished(&self.runner, a, n)?;
        let st = self.get_settings();
        let settings_file = versions::settings_file(a, &e);
        let settings = state::merged_settings_from(&settings_file, st.flow_json().as_deref()).0;
        let stem = state::stem_of(a, &settings);
        Ok(Rewrite {
            asset: a.to_path_buf(),
            n,
            export: a.join(&e.dir).join("export").join(&stem),
            stem,
            sbox: sbox_wanted(&settings),
            settings_file,
            python: st.python(),
            script: st
                .pipeline_root()
                .ok_or("set the Pipeline checkout in Settings")?
                .join("stages/export/rewrite.py"),
        })
    }

    fn files_size(
        &self,
        a: &Path,
        e: &VersionEntry,
        settings: &serde_json::Value,
    ) -> Option<FilesSize> {
        if e.version.state != VersionState::Done {
            return None;
        }
        let stem = state::stem_of(a, settings);
        let export = a.join(&e.dir).join("export").join(stem);
        self.files
            .size(a, e.version.n, &export, sbox_wanted(settings))
    }

    /// Have a version's game files at the asset's real height, and wait for it (a few seconds; nothing when they have it).
    /// Any finished version: an older one keeps its old size until this is asked. An error leaves the files as they were.
    /// A version with none yet (an AI edit saved it, D52) gets them now, at the height or else the model's own size.
    pub fn write_files(
        &self,
        asset: &str,
        n: u32,
        sink: Arc<dyn Sink>,
    ) -> crate::Result<FilesSize> {
        let a = Self::asset_dir(asset)?;
        let w = self.rewrite_of(&a, n)?;
        let gone = || format!("Version {n}'s game files are not on this Mac any more");
        if height::files_height(&w.export).is_none() && !w.export.join("master.glb").is_file() {
            return Err(gone());
        }
        let (svc, at) = (self.clone(), a.clone());
        self.files.write(w.clone(), move || {
            height::tell(&at, svc.height_of(&at), sink.as_ref())
        });
        self.files.wait(&a, n)?;
        self.files
            .size(&a, n, &w.export, w.sbox)
            .ok_or_else(gone)
    }

    /// The Make field (docs/generator.md 9.1): a dense .glb becomes a new asset in `set` (default: the open asset's
    /// set; with nothing open, a new first set, D30) and its first version starts (D21). A picture or words does the same with the generator, after the gate:
    /// any needed model not accepted and installed, or a tool not set up, and nothing is created. `size`: the texture
    /// size picked for the new asset (D28); None is the app's default.
    pub fn start_make_from_file(
        &self,
        path: &str,
        set: Option<&str>,
        size: Option<&serde_json::Value>,
        sink: Arc<dyn Sink>,
    ) -> crate::Result<MakeFromFile> {
        self.start_make(path, set, size, false, sink)
    }

    /// The same; `draw_four`: draw four and wait for the person to pick the one to build (D74). Refused for a model file.
    pub fn start_make(
        &self,
        path: &str,
        set: Option<&str>,
        size: Option<&serde_json::Value>,
        draw_four: bool,
        sink: Arc<dyn Sink>,
    ) -> crate::Result<MakeFromFile> {
        if draw_four && matches!(make::route(path), Route::Glb(_)) {
            return Ok(MakeFromFile::no(
                "A model file is made as it is: there is no drawing to pick",
                vec![],
            ));
        }
        // the set is settled at the press: another one may be open when its turn comes
        let set = set
            .filter(|s| !s.trim().is_empty())
            .map(str::to_string)
            .or_else(|| {
                let a = self.current().ok()?;
                a.parent()
                    .filter(|s| s.is_dir())
                    .map(|s| s.display().to_string())
            });
        {
            let mut l = self.line.lock().unwrap();
            if self.maker.check_free(&self.runner).is_err() || l.turn().is_some() {
                // the same answers as when it starts, so a make that could not start is refused now
                let (no, needs) = self.new_asset_check(path, set.as_deref(), size, &sink)?;
                if let Some(no) = no {
                    return Ok(no);
                }
                let want = Want::Asset {
                    input: path.trim().to_string(),
                    set,
                    size: size.cloned(),
                    draw_four,
                };
                let id = l.add(want, false, sink.clone())?;
                sink.line(&l.views());
                drop(l);
                self.pump();
                return Ok(MakeFromFile {
                    ok: true,
                    message: None,
                    asset: None,
                    n: None,
                    waits: Some(id),
                    needs,
                });
            }
            self.start_new(path, set.as_deref(), size, draw_four, sink)
                .map_err(trouble::in_words)
        }
    }

    /// Make the new asset and start its first version. The line is locked by the caller.
    fn start_new(
        &self,
        path: &str,
        set: Option<&str>,
        size: Option<&serde_json::Value>,
        draw_four: bool,
        sink: Arc<dyn Sink>,
    ) -> crate::Result<MakeFromFile> {
        let mut fresh = None;
        let r = self.start_make_in(path, set, size, draw_four, sink, &mut fresh);
        match (&r, &fresh) {
            (Ok(m), Some(s)) if m.ok => self.remember_set(s),
            // nothing was made after all: the set made for it goes too
            (_, Some(s)) => sets::remove_if_unused(s),
            _ => {}
        }
        r
    }

    /// The set a make goes in, when none was named and none is open: the first set, made now. One made before that is
    /// still empty is used as it is.
    fn first_set(&self, fresh: &mut Option<PathBuf>) -> crate::Result<PathBuf> {
        let there = self.sets_home().join(sets::FIRST_SET);
        if sets::unused(&there) {
            return Ok(there.canonicalize().unwrap_or(there));
        }
        let p = sets::create(&self.sets_home(), sets::FIRST_SET)?;
        *fresh = Some(p.clone());
        Ok(p)
    }

    /// Could this become a new asset? A plain no (with the models it lacks), else the models that only make it better.
    /// Writes nothing.
    #[allow(clippy::type_complexity)]
    fn new_asset_check(
        &self,
        path: &str,
        set: Option<&str>,
        size: Option<&serde_json::Value>,
        sink: &Arc<dyn Sink>,
    ) -> crate::Result<(Option<MakeFromFile>, Vec<String>)> {
        let no = |m: String, needs| Ok((Some(MakeFromFile::no(m, needs)), vec![]));
        let route = make::route(path);
        if let Route::No(m) = &route {
            return no(m.clone(), vec![]);
        }
        if let Some(Err(m)) = size.map(texture::check) {
            return no(m, vec![]);
        }
        if let Some(s) = set.filter(|s| !Path::new(s).is_dir()) {
            return Err(format!("no such set folder: {s}"));
        }
        let gate = self.gate_rechecking(sink);
        let st = &gate.settings;
        let marigold = !st.delight_dropped() || gate.ready("marigold-iid");
        if matches!(route, Route::Glb(_)) {
            let needs = if marigold {
                vec![]
            } else {
                vec!["marigold-iid".to_string()]
            };
            return Ok((None, needs));
        }
        let first = make::first_settings(&route, st.delight_dropped() && marigold, 1, 1)
            .ok_or("not a picture or words")?;
        let flow: Option<serde_json::Value> = st
            .flow_json()
            .and_then(|f| std::fs::read_to_string(f).ok())
            .and_then(|t| serde_json::from_str(&t).ok());
        let merged = state::merge_values(flow.as_ref(), &first);
        let from = if matches!(route, Route::Picture(_)) {
            "a picture"
        } else {
            "words"
        };
        let missing = match gate.missing(&models::needed(&merged, None)) {
            Ok(m) => m,
            Err(e) => return no(e, vec![]),
        };
        if !missing.is_empty() {
            let needs: Vec<String> = missing.iter().map(|m| m.id.clone()).collect();
            let k = missing.iter().filter(|m| m.needs_accept).count();
            let plural = |n: usize, w: &str| format!("{n} {w}{}", if n == 1 { "" } else { "s" });
            let msg = if k > 0 {
                format!(
                    "Accept {} first, before Pipeline can make from {from}",
                    plural(k, "model licence")
                )
            } else if missing.iter().any(|m| !m.checking) {
                let names: Vec<&str> = missing
                    .iter()
                    .filter(|m| !m.checking)
                    .map(|m| m.name.as_str())
                    .collect();
                format!(
                    "{} to download first: {}",
                    plural(names.len(), "model"),
                    names.join(", ")
                )
            } else {
                format!(
                    "Pipeline is checking {} on this Mac before it can make from {from}",
                    plural(missing.len(), "model")
                )
            };
            return no(msg, needs);
        }
        if let Err(e) = gate.check_tools(&merged, None) {
            return no(e, vec![]);
        }
        Ok((None, vec![]))
    }

    /// `fresh`: the set made for this make, if one was.
    #[allow(clippy::too_many_arguments)]
    fn start_make_in(
        &self,
        path: &str,
        set: Option<&str>,
        size: Option<&serde_json::Value>,
        draw_four: bool,
        sink: Arc<dyn Sink>,
        fresh: &mut Option<PathBuf>,
    ) -> crate::Result<MakeFromFile> {
        self.maker.check_free(&self.runner)?;
        let (no, needs) = self.new_asset_check(path, set, size, &sink)?;
        if let Some(no) = no {
            return Ok(no);
        }
        let route = make::route(path);
        let size = size.map_or_else(|| Ok(texture::new_asset()), texture::check)?;
        // only once nothing can refuse the make any more: a refused one leaves no folder
        let set = match set {
            Some(s) => PathBuf::from(s),
            None => self.first_set(fresh)?,
        };
        let gate = self.gate_rechecking(&sink);
        // D21 with the Marigold accept: delight only when marigold-iid is accepted and installed
        let delight = gate.settings.delight_dropped() && gate.ready("marigold-iid");
        let a = match &route {
            Route::Glb(p) => make::new_asset_from_file(&set, p, delight, size)?,
            _ => {
                let first = make::first_settings(&route, delight, make::random_seed(), size)
                    .ok_or("not a picture or words")?;
                make::new_asset_generated(&set, &route, &first)?
            }
        };
        let req = MakeRequest {
            asset: a.display().to_string(),
            more: More {
                why: make::first_why(&route),
                draw: draw_four.then_some(Draw::New),
                ..Default::default()
            },
            ..Default::default()
        };
        let guess_sink = sink.clone();
        let n = match self.maker.make_version(&gate, &self.runner, &req, sink) {
            Ok(n) => n,
            Err(e) => {
                // the new folder holds nothing yet but its settings: take it away again
                if versions::list(&a).is_empty() {
                    let _ = std::fs::remove_dir_all(&a);
                }
                return Err(e);
            }
        };
        // only now: a make refused above takes its folder away again
        let a = a.canonicalize().unwrap_or(a);
        self.sizing.lock().unwrap().fresh.insert(a.clone());
        self.guess(std::slice::from_ref(&a), guess_sink);
        Ok(MakeFromFile {
            ok: true,
            message: None,
            asset: Some(a.display().to_string()),
            n: Some(n),
            waits: None,
            needs,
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
    use crate::versions::VersionState;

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
        // generate is in the flow now; with no generator set it loads no model, so nothing stops it
        let g = svc
            .plan(&RunRequest {
                stage: Some("generate".into()),
                ..Default::default()
            })
            .unwrap();
        assert_eq!(
            g[0].args[3..7],
            ["--start-at", "generate", "--stop-after", "source"]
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

    #[test]
    fn sets_are_created_listed_and_opened() {
        let d = tempfile::tempdir().unwrap();
        let root = d.path().canonicalize().unwrap();
        let svc = Service::new(root.join("cfg/settings.json")).unwrap();
        assert!(svc.list_sets().is_empty());
        let names = || {
            let l = svc.list_sets();
            l.into_iter().map(|s| s.name).collect::<Vec<_>>()
        };
        // a set made before the app knew sets: the last asset's folder is enough to find it
        let hen = root.join("farm/hen");
        std::fs::create_dir_all(&hen).unwrap();
        std::fs::write(hen.join("settings.json"), "{}").unwrap();
        svc.save_settings(Settings {
            last_asset: Some(hen.display().to_string()),
            ..Default::default()
        })
        .unwrap();
        assert_eq!(names(), ["farm"]);
        let s = svc.create_set(Some("Harbour town")).unwrap();
        assert_eq!(
            s.path,
            root.join("cfg/sets/Harbour town").display().to_string()
        );
        assert_eq!(svc.create_set(None).unwrap().name, "My set");
        assert_eq!(names(), ["My set", "Harbour town", "farm"]);
        // the last asset wins over the last set
        assert_eq!(svc.last_place().asset, Some(hen.display().to_string()));
        // opening a set, or a piece in it, writes nothing there
        let o = svc
            .open_set(&root.join("farm").display().to_string())
            .unwrap();
        assert_eq!((o.name.as_str(), o.asset), ("farm", None));
        let o = svc.open_set(&hen.display().to_string()).unwrap();
        assert_eq!(o.path, root.join("farm").display().to_string());
        assert_eq!(o.asset, Some(hen.display().to_string()));
        assert_eq!(std::fs::read_dir(root.join("farm")).unwrap().count(), 1);
        assert_eq!(names(), ["farm", "My set", "Harbour town"]);
        std::fs::create_dir(root.join("Downloads")).unwrap();
        assert_eq!(
            svc.open_set(&root.join("Downloads").display().to_string())
                .unwrap_err(),
            "There are no assets in \"Downloads\". Pick the folder your assets are in"
        );
        // the asset is gone: its set, if it is still one; a set that is gone is not listed
        std::fs::remove_dir_all(&hen).unwrap();
        let last = svc.last_place();
        assert_eq!(last.asset, None);
        assert!(last.set.unwrap().ends_with("My set"));
        assert_eq!(names(), ["My set", "Harbour town"]);
    }

    #[derive(Default)]
    struct Quiet;
    impl Sink for Quiet {
        fn emit(&self, _ev: crate::runner::RunEvent) {}
    }

    fn wait_free(svc: &Service) {
        let t = std::time::Instant::now();
        while svc.making().is_some() {
            assert!(t.elapsed().as_secs() < 10, "the make did not end");
            std::thread::sleep(std::time::Duration::from_millis(20));
        }
    }

    fn read(p: &Path) -> serde_json::Value {
        serde_json::from_str(&std::fs::read_to_string(p).unwrap()).unwrap()
    }

    /// The Make field with a picture, words and a .glb, through the gate (docs/generator.md 9.1 and 12).
    #[test]
    fn make_field_through_the_gate() {
        let w = crate::gate::tests::World::new();
        let d = w.dir.path();
        let repo = w.repo();
        std::fs::write(
            repo.join("bin/make-asset"),
            "#!/bin/sh\nwhile [ $# -gt 0 ]; do [ \"$1\" = --out ] && out=$2; shift; done\necho '  ok    a'\n",
        )
        .unwrap();
        std::fs::write(
            repo.join("stages/flow.json"),
            r#"{"stem": null, "metallic": "source", "delight": 0, "concept": 1, "generator": null, "seed": null}"#,
        )
        .unwrap();
        let (cli, py) = (d.join("trellis-cli"), d.join("concept-python"));
        std::fs::write(&cli, "").unwrap();
        std::fs::write(&py, "").unwrap();
        let svc = Service::new(w.settings_path.clone()).unwrap();
        svc.save_settings(Settings {
            py: Some("/bin/sh".into()),
            note_agent: Some("off".into()),
            trellis_cli: Some(cli.display().to_string()),
            concept_py: Some(py.display().to_string()),
            marigold_py: Some("/x/marigold-python".into()),
            ..w.settings.clone()
        })
        .unwrap();
        let set = d.join("farm");
        std::fs::create_dir_all(&set).unwrap();
        let png = d.join("hen-photo.png");
        std::fs::write(&png, b"\x89PNG fake hen").unwrap();
        let sink: Arc<dyn Sink> = Arc::new(Quiet);
        let setp = set.display().to_string();
        let make = |input: &str| {
            svc.start_make_from_file(input, Some(&setp), None, sink.clone())
                .unwrap()
        };
        let empty = || std::fs::read_dir(&set).unwrap().count() == 0;

        // nothing accepted: refused with the needs, nothing created
        let r = make(&png.display().to_string());
        assert!(!r.ok);
        assert_eq!(
            r.message.as_deref(),
            Some("Accept 4 model licences first, before Pipeline can make from a picture")
        );
        assert_eq!(
            r.needs,
            ["trellis2", "dinov3", "birefnet", "qwen-image-edit-2511"]
        );
        assert!(empty());
        let r = make("a rusty lantern");
        assert_eq!(
            r.needs,
            ["trellis2", "dinov3", "birefnet", "qwen-image-2512"]
        );
        assert!(r.message.unwrap().ends_with("can make from words"));
        assert!(empty());
        // Accept all, for models with no file here: recorded in one go, and no install starts
        let due = svc.licences_due().unwrap();
        assert!(!due.again);
        let list: Vec<Agreed> = due
            .models
            .iter()
            .filter(|m| !["qwen-image-2512", "marigold-iid"].contains(&m.id.as_str()))
            .map(|m| Agreed {
                id: m.id.clone(),
                sha256: m.licence.sha256.clone(),
            })
            .collect();
        assert_eq!(svc.accept_licences(&list, sink.clone()).unwrap().len(), 4);
        for a in &list {
            assert!(svc.installer.live(&a.id).is_none(), "{} was queued", a.id);
        }
        let due = svc.licences_due().unwrap();
        assert!(due.again);
        let left: Vec<&str> = due.models.iter().map(|m| m.id.as_str()).collect();
        assert_eq!(left, ["qwen-image-2512", "marigold-iid"]);
        assert_eq!(
            svc.licence_url("dinov3").unwrap(),
            "https://example.org/licence"
        );
        assert!(svc.licence_url("https://evil.example").is_err());
        let r = make(&png.display().to_string());
        assert_eq!(
            r.message.as_deref(),
            Some("4 models to download first: TRELLIS.2, DINOv3, BiRefNet, Qwen-Image-Edit-2511")
        );
        assert!(empty());
        // install_models is refused for a model with no accept: nothing queued
        assert!(
            svc.install_models(&["qwen-image-2512".into()], sink.clone())
                .unwrap_err()
                .contains("accept its licence first")
        );
        assert!(!svc.installer.busy("qwen-image-2512"));

        // a .glb: marigold-iid is not ready, so delight stays off and the make goes ahead, needs saying why
        let glb = d.join("crate.glb");
        std::fs::write(&glb, b"glb").unwrap();
        let r = make(&glb.display().to_string());
        assert!(r.ok, "{:?}", r.message);
        assert_eq!(r.needs, ["marigold-iid"]);
        let st = read(&set.join("crate/settings.json"));
        assert_eq!(
            (st["delight"].clone(), st["size"].clone()),
            (0.into(), 512.into())
        );
        wait_free(&svc);

        // installed: the picture makes Version 1
        w.install(&["trellis2", "dinov3", "birefnet", "qwen-image-edit-2511"]);
        let r = make(&png.display().to_string());
        assert!(r.ok, "{:?}", r.message);
        assert_eq!((r.n, r.needs.len()), (Some(1), 0));
        let a = PathBuf::from(r.asset.unwrap());
        assert_eq!(a.file_name().unwrap(), "hen-photo");
        assert_eq!(
            std::fs::read(a.join("reference.png")).unwrap(),
            b"\x89PNG fake hen"
        );
        let st = read(&a.join("settings.json"));
        assert_eq!(st["generator"], "trellis2");
        assert_eq!(st["prompt"], "hen photo");
        assert_eq!(st["reference"], "reference.png");
        assert_eq!(st["size"], 512, "nothing picked: the app's default");
        let seed = st["seed"].as_u64().unwrap();
        assert!((1..=2_147_483_647).contains(&seed));
        assert_eq!(
            (st["metallic"].clone(), st["ground"].clone()),
            (0.into(), true.into())
        );
        assert_eq!(
            (st["unspill"].clone(), st["delight"].clone()),
            (0.into(), 0.into())
        );
        wait_free(&svc);
        let v = versions::read(&a, 1).unwrap().version;
        assert_eq!(v.why.text, "First make, from hen-photo.png");
        assert_eq!(v.state, VersionState::Done, "{:?}", v.message);

        // Marigold accepted and installed: an asset made from a picture starts at delight 0.5 (docs/generator.md 9.1)
        w.accept(&["marigold-iid"]);
        w.install(&["marigold-iid"]);
        let r = make(&png.display().to_string());
        assert!(r.ok, "{:?}", r.message);
        assert_eq!(read(&set.join("hen-photo-2/settings.json"))["delight"], 0.5);
        wait_free(&svc);

        // nothing open and no set named: the first set is made, and only once the make can start
        let home = d.join("home/Pipeline sets");
        let new = Service::new(d.join("new/settings.json"))
            .unwrap()
            .with_sets_home(home.clone());
        new.save_settings(svc.get_settings()).unwrap();
        assert_eq!(new.last_place(), LastPlace::default());
        let first = |input: &str| new.start_make_from_file(input, None, None, sink.clone());
        assert!(
            !first("a rusty lantern").unwrap().ok,
            "nothing accepted here"
        );
        assert!(!first("/no/such.png").unwrap().ok);
        let odd = d.join("notes.txt");
        std::fs::write(&odd, "x").unwrap();
        assert!(!first(&odd.display().to_string()).unwrap().ok);
        assert!(!home.exists(), "a refused make leaves no set");
        let r = first(&glb.display().to_string()).unwrap();
        assert!(r.ok, "{:?}", r.message);
        wait_free(&new);
        let made = home.canonicalize().unwrap().join("My set");
        assert_eq!(r.asset.unwrap(), made.join("crate").display().to_string());
        assert_eq!(new.list_sets()[0].name, "My set");
        // still nothing open: the set that has a piece in it is left alone, and the next one gets its own
        assert!(first(&glb.display().to_string()).unwrap().ok);
        wait_free(&new);
        assert!(home.join("My set 2/crate/takes/1").is_dir());
        // a set made for a make that then cannot start goes again; one that was there and empty is used and stays
        let third = home.join("My set 3");
        let flow = repo.join("bin/make-asset");
        let script = std::fs::read(&flow).unwrap();
        std::fs::remove_file(&flow).unwrap();
        assert!(first(&glb.display().to_string()).is_err());
        assert!(!third.exists());
        std::fs::write(&flow, script).unwrap();
        // an open asset's set is where the next one goes
        new.open_asset(&made.join("crate").display().to_string())
            .unwrap();
        assert!(first(&glb.display().to_string()).unwrap().ok);
        wait_free(&new);
        assert!(made.join("crate-2/takes/1").is_dir());

        // a picked texture size goes into the first settings; one not in the list is refused and creates nothing
        let pick = |input: &str, px: serde_json::Value| {
            svc.start_make_from_file(input, Some(&setp), Some(&px), sink.clone())
                .unwrap()
        };
        let there = std::fs::read_dir(&set).unwrap().count();
        let r = pick(&glb.display().to_string(), 2048.into());
        assert_eq!(
            (r.ok, r.message.as_deref()),
            (
                false,
                Some("Texture size must be 128, 256, 512 or 1024 px, not 2048")
            )
        );
        assert_eq!(std::fs::read_dir(&set).unwrap().count(), there);
        for (input, px, name) in [(&glb, 128, "crate-2"), (&png, 1024, "hen-photo-3")] {
            assert!(pick(&input.display().to_string(), px.into()).ok);
            assert_eq!(read(&set.join(name).join("settings.json"))["size"], px);
            wait_free(&svc);
        }

        // a stage run needing a model that is not ready is refused; one that needs none is not
        std::fs::write(
            a.join("settings.json"),
            r#"{"generator": "trellis2", "seed": 4, "reference": null, "delight": 0}"#,
        )
        .unwrap();
        svc.open_asset(&a.display().to_string()).unwrap();
        let concept = RunRequest {
            stage: Some("concept".into()),
            ..Default::default()
        };
        assert_eq!(
            svc.plan(&concept).unwrap_err(),
            "Accept the model licences first: Qwen-Image-2512"
        );
        assert!(svc.run(&concept, sink.clone()).is_err());
        svc.plan(&RunRequest {
            stage: Some("export".into()),
            ..Default::default()
        })
        .unwrap();
        // --set turning delight on needs Marigold, which is ready now; turning the seed bad is refused
        svc.plan(&RunRequest {
            stage: Some("bake".into()),
            sets: vec!["delight=1".into()],
            ..Default::default()
        })
        .unwrap();
        assert!(
            svc.plan(&RunRequest {
                stage: Some("generate".into()),
                sets: vec!["seed=0".into()],
                ..Default::default()
            })
            .unwrap_err()
            .starts_with("seed must be")
        );
        // a delight make-asset's Python would turn into a number is refused, from --set or from the file
        let bake = |sets: Vec<String>| {
            svc.plan(&RunRequest {
                stage: Some("bake".into()),
                sets,
                ..Default::default()
            })
        };
        for v in ["\"1\"", "\"0.5\"", "true", "NaN"] {
            assert_eq!(
                bake(vec![format!("delight={v}")]).unwrap_err(),
                "delight must be a number from 0 to 1",
                "{v}"
            );
        }
        let good = std::fs::read(a.join("settings.json")).unwrap();
        std::fs::write(a.join("settings.json"), r#"{"delight": "1"}"#).unwrap();
        assert_eq!(
            bake(vec![]).unwrap_err(),
            "delight must be a number from 0 to 1"
        );
        // a file only Python can read is refused, never checked as if it were empty
        std::fs::write(a.join("settings.json"), r#"{"delight": 1, "x": NaN}"#).unwrap();
        assert!(bake(vec![]).unwrap_err().ends_with("not readable as JSON"));
        std::fs::write(a.join("settings.json"), good).unwrap();
        // make_version on a generated asset whose model is not ready: refused, no version folder
        let b = set.join("lantern");
        std::fs::create_dir_all(&b).unwrap();
        std::fs::copy(a.join("settings.json"), b.join("settings.json")).unwrap();
        assert!(
            svc.make_version(
                &MakeRequest {
                    asset: b.display().to_string(),
                    ..Default::default()
                },
                sink.clone()
            )
            .unwrap_err()
            .contains("Qwen-Image-2512")
        );
        assert!(!b.join("takes").exists());
        // list_models shows the states
        let l = svc.list_models().unwrap();
        let by = |id: &str| l.iter().find(|m| m.id == id).unwrap().clone();
        assert_eq!(by("dinov3").state, ModelState::Ready);
        assert!(by("dinov3").accept_valid);
        assert_eq!(by("qwen-image-2512").state, ModelState::Missing);
        assert!(by("qwen-image-2512").accepted.is_none());
        assert_eq!(by("qwen-image-2512").found_at, None);
        assert!(
            by("dinov3")
                .found_at
                .unwrap()
                .ends_with("models/trellis-gguf")
        );
        // every file of the right size in a search folder, whatever is in it: found, before the accept. One missing, or
        // of another size: not found.
        let here = d.join("already-here");
        let m = w.reg.get("qwen-image-2512").unwrap();
        let found = || {
            let l = svc.list_models().unwrap();
            let v = l.iter().find(|m| m.id == "qwen-image-2512").unwrap();
            assert_eq!((v.state, v.accept_valid), (ModelState::Missing, false));
            v.found_at.clone()
        };
        svc.save_settings(Settings {
            model_search: vec![here.display().to_string()],
            ..svc.get_settings()
        })
        .unwrap();
        for f in &m.files {
            assert_eq!(found(), None, "not until every file is here");
            let p = here.join(&f.folder).join(&f.dest);
            std::fs::create_dir_all(p.parent().unwrap()).unwrap();
            std::fs::write(&p, vec![b'?'; f.size as usize]).unwrap();
        }
        let root = here.join(&m.files[0].folder).display().to_string();
        assert_eq!(found(), Some(root));
        let last = m.files.last().unwrap();
        std::fs::write(here.join(&last.folder).join(&last.dest), b"").unwrap();
        assert_eq!(found(), None);
        assert_eq!(
            svc.read_licence("dinov3").unwrap().text,
            "terms of dinov3\n"
        );
    }
}
