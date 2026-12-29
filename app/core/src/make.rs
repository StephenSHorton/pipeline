//! A make: one new version of an asset (docs/decisions.md D16, D17, D20). One make at a time, anywhere in the app:
//! the gate covers the agent reading a note as well as the run, and a stage run into out/ counts too.
//!
//! 1. A new folder `takes/<n>/` with a copy of the settings it starts from (the previous version's copy, or the
//!    asset's settings.json) and version.json.
//! 2. With a note: version.json says `waiting_for_agent`, the note agent answers with settings changes, which are
//!    checked and written into this version's settings copy only, then the state turns to `running`. With no agent
//!    set up the version stays `waiting_for_agent` and says so, and the gate opens again.
//! 3. The whole flow runs: `bin/make-asset <asset> --out takes/<n> --settings takes/<n>/settings.json`. Each line
//!    goes to the run log (`takes/<n>/run.log`) and the checks are counted; at the end version.json gets the state,
//!    the time and the checks.
use crate::agent::{self, Outcome};
use crate::draws::{self, Draw};
use crate::flow;
use crate::gate::Gate;
use crate::progress::Bar;
use crate::runner::{RunEvent, Runner, Sink};
use crate::show::ShowRequest;
use crate::state::{merge_values, merged_settings_from, step_outputs};
use crate::texture;
use crate::trouble;
use crate::versions::{
    self, Checks, Pin, SettingChange, Version, VersionEntry, VersionEvent, VersionState, Why,
    WhyKind,
};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::HashMap;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicI32, Ordering};
use std::sync::{Arc, Mutex, OnceLock};

/// What `make_version` takes.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct MakeRequest {
    /// The asset folder.
    pub asset: String,
    /// What's still wrong, in Stephen's words. Null or empty: make again with the same settings.
    pub note: Option<String>,
    pub pins: Vec<Pin>,
    /// Start from this version's settings (default: the newest version that has a settings copy).
    pub from: Option<u32>,
    /// Who asked for this version: "you" (the default) or an agent's name. Written to `why.by`.
    pub by: Option<String>,
    /// Settings changes an agent decided on itself (docs/generator.md 9.4): checked against the merged settings
    /// (flow.json plus the base version's own copy) and recorded with their real `from`; the note agent is skipped.
    pub changes: Vec<ChangeRequest>,
    /// The texture size the person picked (D28), checked against the list. It wins over `changes` and over what the
    /// note agent answers. Null: the base version's own size.
    pub size: Option<Value>,
    /// Make it in place of the version of this asset being made now: it goes to the front of the line and that one is
    /// stopped ("Redraw with this note").
    pub instead: bool,
    /// What the app itself adds; a caller cannot.
    #[serde(skip)]
    pub more: More,
}

impl MakeRequest {
    /// The very same thing asked for again. Try again draws a new seed or shape_seed at each press, so that is not compared.
    pub fn same(&self, o: &MakeRequest) -> bool {
        let bare = |r: &MakeRequest| MakeRequest {
            more: More::default(),
            ..r.clone()
        };
        bare(self) == bare(o)
            && self.more.again == o.more.again
            && self.more.resume == o.more.resume
            && self.more.draw == o.more.draw
    }
}

/// What the Make field and Try again add to a make. Kept beside the request in the line's own file.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct More {
    /// The why of a first version ("First make, from hen.png") or of one made again.
    pub why: Option<String>,
    /// Try again's own change: a new seed (a new drawing), or a new shape_seed (the same drawing, a new 3D shape).
    pub change: Option<SettingChange>,
    /// The version this one tries again.
    pub again: Option<u32>,
    /// No new version: this one, which waited for an agent and never started, has its note read now.
    pub resume: Option<u32>,
    /// Draw several to pick from, or build the picked one (D74).
    pub draw: Option<Draw>,
}

impl More {
    /// The version that is there already and goes on, when no new one is made.
    pub fn at(&self) -> Option<u32> {
        self.resume.or(self.draw.and_then(|d| d.at()))
    }
}

/// One change in `MakeRequest.changes`.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ChangeRequest {
    pub path: String,
    pub to: Value,
    pub reason: String,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Phase {
    Agent,
    Run,
}

/// The make going on now, for the top bar's status line.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct MakingInfo {
    pub asset: String,
    pub name: String,
    pub n: u32,
    pub phase: Phase,
    /// The runner's id once the flow runs.
    pub run: Option<u64>,
    /// The step running now.
    pub step: Option<String>,
    pub started: String,
    /// The steps these settings run, in order.
    pub steps: Vec<String>,
    /// An agent reads a note first.
    pub note: bool,
    /// How far the whole make is, 0 to 1. Never less than it was (progress.rs).
    pub done: f64,
    /// It draws or builds in 3D, which can take over an hour.
    pub long: bool,
    /// The last `detail` event of the step running now that said something, for a screen opened after it was sent: a
    /// step can say nothing new for many minutes.
    pub detail: Option<RunEvent>,
    /// It only draws, for the person to pick from (D74).
    pub draws: bool,
    /// It was told to stop, and has not ended yet.
    pub stopping: bool,
}

struct Making {
    info: MakingInfo,
    bar: Bar,
    asset: PathBuf,
    agent_pid: Arc<AtomicI32>,
    stop: Arc<AtomicBool>,
    /// It is stopped because a drawing was picked: the version goes on waiting, for that build's turn.
    picked: bool,
    /// What was asked for, so the very same press twice is one make.
    asked: MakeRequest,
}

/// What `start_make_from_file` answers: a make started, or it waits in line, or a plain no.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct MakeFromFile {
    pub ok: bool,
    pub message: Option<String>,
    pub asset: Option<String>,
    pub n: Option<u32>,
    /// Its place in the line, when another make runs: no asset folder exists yet.
    pub waits: Option<String>,
    /// Models the make needs that are not accepted and installed yet (registry ids). For a picture or words any of
    /// these refuses the make; for a .glb only `marigold-iid` can be here, and it never blocks (delight stays off).
    pub needs: Vec<String>,
}

impl MakeFromFile {
    pub fn no(message: impl Into<String>, needs: Vec<String>) -> MakeFromFile {
        MakeFromFile {
            ok: false,
            message: Some(message.into()),
            asset: None,
            n: None,
            waits: None,
            needs,
        }
    }
}

const NO_AGENT: &str =
    "Waiting for an agent to read your note: no agent is set up (Settings, note_agent)";

/// The make gate and what a make needs, cloned into the threads a make runs on.
#[derive(Clone, Default)]
pub struct Maker {
    making: Arc<Mutex<Option<Making>>>,
    /// Called each time the gate opens, so the next make in line can start.
    free: Arc<OnceLock<Box<dyn Fn() + Send + Sync>>>,
    /// The app is closing: what stops now was stopped by that.
    closing: Arc<AtomicBool>,
    /// How versions stand whose version.json could not be written (a full disk). Read in place of the file, and written
    /// again each time one is looked at, so nothing is lost while the app is open.
    unsaved: Arc<Mutex<HashMap<(PathBuf, u32), Version>>>,
}

/// A version worked out from a request, before anything is written.
struct Plan {
    base: Option<VersionEntry>,
    /// The settings it starts with, the picked size and Try again's change in them.
    own: Value,
    picked: Option<u64>,
    /// The picked size and Try again's change, as changes.
    set: Vec<SettingChange>,
    /// The caller's own changes.
    changes: Vec<SettingChange>,
}

fn steps_of(settings: &Value) -> Vec<String> {
    flow::STEPS
        .iter()
        .filter(|s| step_outputs(s, settings, "x").0)
        .map(|s| s.to_string())
        .collect()
}

fn trimmed(note: &Option<String>) -> Option<String> {
    note.as_deref()
        .map(str::trim)
        .filter(|n| !n.is_empty())
        .map(str::to_string)
}

fn name_of(p: &Path) -> String {
    p.file_name()
        .map(|n| n.to_string_lossy().into_owned())
        .unwrap_or_default()
}

/// An agent's changes without the texture size, when the person picked one.
fn without_size(mut changes: Vec<SettingChange>, picked: Option<u64>) -> Vec<SettingChange> {
    changes.retain(|c| picked.is_none() || c.path != "size");
    changes
}

fn read_obj(p: &Path) -> crate::Result<Value> {
    match std::fs::read_to_string(p) {
        Ok(t) => {
            let v: Value = serde_json::from_str(&t).map_err(|e| format!("{}: {e}", p.display()))?;
            if v.is_object() {
                Ok(v)
            } else {
                Err(format!("{}: not a JSON object", p.display()))
            }
        }
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(Value::Object(Default::default())),
        Err(e) => Err(format!("{}: {e}", p.display())),
    }
}

/// At the end of a picked version's why, before the drawing's number.
const BUILT_FROM: &str = ". Built from drawing ";

/// Tell the sink how a version stands now.
pub(crate) fn tell(asset: &Path, v: &Version, sink: &dyn Sink) {
    sink.version(VersionEvent {
        asset: asset.display().to_string(),
        name: name_of(asset),
        n: v.n,
        state: v.state,
        message: v.message.clone(),
    });
}

impl Maker {
    /// Change a version's version.json and tell the sink. One that cannot be read is left alone; one that cannot be
    /// written is kept in memory (`unsaved`).
    fn update(&self, asset: &Path, n: u32, sink: &dyn Sink, f: impl FnOnce(&mut Version)) {
        let v = {
            let mut left = self.unsaved.lock().unwrap();
            let key = (asset.to_path_buf(), n);
            let mut v = match left.remove(&key) {
                Some(v) => v,
                None => match versions::read(asset, n) {
                    Ok(e) => e.version,
                    Err(_) => return,
                },
            };
            f(&mut v);
            if let Err(err) = versions::write(asset, &v) {
                eprintln!("version.json: {err}");
                left.insert(key, v.clone());
            }
            v
        };
        tell(asset, &v, sink);
    }

    /// Write what could not be written before. What still cannot stays in memory.
    pub fn save_left(&self) {
        self.unsaved
            .lock()
            .unwrap()
            .retain(|(a, _), v| versions::write(a, v).is_err());
    }

    /// How version `n` stands, when its version.json could not be written.
    pub fn unsaved(&self, asset: &Path, n: u32) -> Option<Version> {
        let key = (asset.to_path_buf(), n);
        self.unsaved.lock().unwrap().get(&key).cloned()
    }

    /// The version being made from this very request, if there is one. Only for a request that names the version it starts
    /// from: one that does not means the newest, which is the one being made now.
    pub fn making_this(&self, req: &MakeRequest) -> Option<u32> {
        let g = self.making.lock().unwrap();
        let named = req.from.is_some() || req.more.at().is_some();
        g.as_ref()
            .filter(|m| named && m.asked.same(req))
            .map(|m| m.info.n)
    }

    /// The make going on now.
    pub fn making(&self) -> Option<MakingInfo> {
        self.making.lock().unwrap().as_ref().map(|m| m.info.clone())
    }

    /// Is this asset's version `n` the one being made?
    pub fn is_making(&self, asset: &Path, n: u32) -> bool {
        self.making
            .lock()
            .unwrap()
            .as_ref()
            .is_some_and(|m| m.asset == asset && m.info.n == n)
    }

    fn release(&self, asset: &Path, n: u32) {
        let mut g = self.making.lock().unwrap();
        if g.as_ref()
            .is_some_and(|m| m.asset == asset && m.info.n == n)
        {
            *g = None;
            drop(g);
            if let Some(f) = self.free.get() {
                f();
            }
        }
    }

    /// Call `f` each time a make is over. Once, when the app starts.
    pub fn when_free(&self, f: impl Fn() + Send + Sync + 'static) {
        let _ = self.free.set(Box::new(f));
    }

    /// Stop the make going on and wait until its version says so: the app is closing. Nothing may start after this.
    pub fn close(&self, runner: &Runner) {
        self.closing.store(true, Ordering::SeqCst);
        let _ = self.stop(runner, None);
        runner.close();
        let t = std::time::Instant::now();
        while self.making().is_some() && t.elapsed() < std::time::Duration::from_secs(2) {
            std::thread::sleep(std::time::Duration::from_millis(20));
        }
        self.save_left();
    }

    fn stopped_message(&self, otherwise: &str) -> String {
        if self.closing.load(Ordering::SeqCst) {
            trouble::CLOSED.into()
        } else {
            otherwise.into()
        }
    }

    /// The refusal when something is already making, else None.
    fn busy(&self, g: &Option<Making>, runner: &Runner) -> Option<String> {
        if let Some(m) = g {
            return Some(format!(
                "One make at a time: {} Version {} is running",
                m.info.name, m.info.n
            ));
        }
        if runner.running().is_some() {
            return Some("One make at a time: a stage run is going; stop it or wait".into());
        }
        runner.held_elsewhere().then(|| {
            "One make at a time: another copy of Pipeline is still making something".into()
        })
    }

    /// Refuse now if a make is running (before any folder is made).
    pub fn check_free(&self, runner: &Runner) -> crate::Result<()> {
        match self.busy(&self.making.lock().unwrap(), runner) {
            Some(m) => Err(m),
            None => Ok(()),
        }
    }

    /// The refusal when this asset's own files are being written: its make, or a stage run (which writes into out/).
    fn writing(&self, g: &Option<Making>, runner: &Runner, asset: &Path) -> crate::Result<()> {
        match g {
            Some(m) if m.asset == asset => Err(format!(
                "{} Version {} is being made: go back once it is finished",
                m.info.name, m.info.n
            )),
            None if runner.running().is_some() => {
                Err("A stage run is going: go back once it is finished".into())
            }
            _ => Ok(()),
        }
    }

    /// Refuse while this asset is being made, or a stage run writes into it (an edit session opens and saves only then).
    pub fn not_making(&self, runner: &Runner, asset: &Path) -> crate::Result<()> {
        let g = self.making.lock().unwrap();
        self.writing(&g, runner, asset)
            .map_err(|e| e.replace("go back once", "edit once"))
    }

    /// Put a finished version made elsewhere (`tmp`, a folder under takes/ whose name is not a number) in place as the
    /// next version, its number taken now, under the gate: `write` gets that number and writes its version.json first.
    /// An edit session's save (edit.rs). Refused while this asset is being made.
    pub fn place(
        &self,
        runner: &Runner,
        asset: &Path,
        tmp: &Path,
        write: impl FnOnce(u32) -> crate::Result<()>,
    ) -> crate::Result<u32> {
        let g = self.making.lock().unwrap();
        self.writing(&g, runner, asset)
            .map_err(|e| e.replace("go back once", "save once"))?;
        versions::migrate_legacy(asset)?;
        let n = versions::next_n(asset);
        write(n)?;
        let dir = versions::dir_of(asset, n);
        std::fs::rename(tmp, &dir).map_err(|e| format!("{}: {e}", dir.display()))?;
        Ok(n)
    }

    /// A finished version whose files may be written in its own folder. One still in the old out/ is moved to takes/1 first, so
    /// nothing a stage run writes is ever touched; refused while one is going.
    pub fn finished(&self, runner: &Runner, asset: &Path, n: u32) -> crate::Result<VersionEntry> {
        let g = self.making.lock().unwrap();
        let e = versions::read(asset, n)?;
        if e.version.state != VersionState::Done {
            return Err(format!("Version {n} is not finished"));
        }
        if !e.legacy {
            return Ok(e);
        }
        if g.is_none() && (runner.running().is_some() || runner.held_elsewhere()) {
            return Err("A stage run is going: try again once it is finished".into());
        }
        versions::migrate_legacy(asset)?;
        versions::read(asset, n)
    }

    /// Go back to a finished version: it is copied whole into a new version, the newest, and every other version stays
    /// as it is. The gate is not held while the files are copied, only to check it and to put the copy in place.
    pub fn go_back(
        &self,
        runner: &Runner,
        asset: &Path,
        n: u32,
        sink: &dyn Sink,
    ) -> crate::Result<VersionEntry> {
        {
            let g = self.making.lock().unwrap();
            self.writing(&g, runner, asset)?;
            if versions::read(asset, n)?.version.state != VersionState::Done {
                return Err(format!(
                    "Version {n} is not finished: only a finished version can be gone back to"
                ));
            }
            versions::migrate_legacy(asset)?;
        }
        let copied = versions::copy_back(asset, n)?;
        let e = {
            let g = self.making.lock().unwrap();
            self.writing(&g, runner, asset)?;
            copied.put_in_place()?
        };
        tell(asset, &e.version, sink);
        Ok(e)
    }

    /// Work a request out against the versions there are. Reads only: the same look is taken when a make is put in line
    /// and again when it starts.
    fn plan(gate: &Gate, asset: &Path, req: &MakeRequest) -> crate::Result<Plan> {
        let settings = &gate.settings;
        let mut picked = req.size.as_ref().map(texture::check).transpose()?;
        let make_asset = settings
            .make_asset()
            .ok_or("set the Pipeline checkout in Settings: no bin/make-asset found")?;
        if !make_asset.is_file() {
            return Err(format!("no make-asset at {}", make_asset.display()));
        }
        let flow: Option<Value> = settings
            .flow_json()
            .and_then(|f| std::fs::read_to_string(f).ok())
            .and_then(|t| serde_json::from_str(&t).ok());
        if let Some(n) = req.more.resume {
            let e = versions::read(asset, n)?;
            if e.version.state != VersionState::WaitingForAgent || e.version.note.is_none() {
                return Err(format!("Version {n} is not waiting for an agent"));
            }
            let own = read_obj(&versions::settings_file(asset, &e))?;
            gate.check(&merge_values(flow.as_ref(), &own), None)?;
            let set = e.version.settings_change.clone();
            picked = set
                .iter()
                .find(|c| c.path == "size")
                .and_then(|c| c.to.as_u64());
            return Ok(Plan {
                // the version it was made from may be gone by now: then nothing is reused
                base: e.version.from.and_then(|f| versions::read(asset, f).ok()),
                own,
                picked,
                set,
                changes: vec![],
            });
        }
        if let Some(at) = req.more.draw.and_then(|d| d.at()) {
            let e = versions::read(asset, at)?;
            let mut own = read_obj(&versions::settings_file(asset, &e))?;
            match req.more.draw {
                // the build runs with the seed the picked drawing was made with
                Some(Draw::Pick { k, .. }) => {
                    own["seed"] = draws::pickable(asset, &e.version, k)?.seed.into();
                    let shape = draws::shape_seed(asset, &e.version, k, &own);
                    if let Some(o) = own.as_object_mut() {
                        o.remove("shape_seed");
                        o.extend(shape.map(|s| ("shape_seed".to_string(), s)));
                    }
                }
                _ => {
                    draws::next(asset, Some(&e.version), 1, false)?;
                }
            }
            gate.check(&merge_values(flow.as_ref(), &own), None)?;
            return Ok(Plan {
                base: None,
                own,
                picked: None,
                set: vec![],
                changes: vec![],
            });
        }
        let base: Option<VersionEntry> = match req.from {
            Some(f) => Some(versions::read(asset, f)?),
            None => versions::list(asset)
                .into_iter()
                .rev()
                .find(|e| asset.join(&e.dir).join("settings.json").is_file()),
        };
        let base_file = match &base {
            Some(e) => versions::settings_file(asset, e),
            None => asset.join("settings.json"),
        };
        let own = read_obj(&base_file)?;
        // an agent's own changes go through the same checks as the note agent's, against the merged settings, so
        // each `from` is the value the base version really ran with
        let (own, changes) = if req.changes.is_empty() {
            (own, vec![])
        } else {
            let defaults = flow.as_ref().ok_or("flow.json is missing")?;
            let merged = merge_values(Some(defaults), &own);
            let text = serde_json::json!({ "settings_change": req.changes }).to_string();
            let a = agent::parse_answer(&text, &merged)?;
            let asked = without_size(a.changes, picked);
            (agent::apply(&own, &merged, &asked), asked)
        };
        // the picked size, on top of everything else; the size the base version already has is no change
        let resize = match picked {
            None => None,
            Some(px) => {
                let defaults = flow.as_ref().ok_or("flow.json is missing")?;
                let merged = merge_values(Some(defaults), &own);
                (merged["size"] != px).then(|| SettingChange {
                    path: "size".into(),
                    from: merged["size"].clone(),
                    to: px.into(),
                    reason: format!("Texture size picked: {px} px"),
                })
            }
        };
        let set: Vec<SettingChange> = resize.into_iter().chain(req.more.change.clone()).collect();
        let own = agent::apply(&own, &own, &set);
        // the gate: the models and tools these settings need, refused before any folder exists
        gate.check(&merge_values(flow.as_ref(), &own), None)?;
        Ok(Plan {
            base,
            own,
            picked,
            set,
            changes,
        })
    }

    /// Would this make start, if nothing else ran? Writes nothing.
    pub fn check(&self, gate: &Gate, req: &MakeRequest) -> crate::Result<()> {
        let asset = PathBuf::from(&req.asset);
        if !asset.is_dir() {
            return Err(format!("no such asset folder: {}", req.asset));
        }
        Self::plan(gate, &asset, req).map(|_| ())
    }

    /// Start a make: a new version folder, then the agent (with a note) or the run. Returns the version's number
    /// at once; what follows comes as events.
    pub fn make_version(
        &self,
        gate: &Gate,
        runner: &Runner,
        req: &MakeRequest,
        sink: Arc<dyn Sink>,
    ) -> crate::Result<u32> {
        let settings = &gate.settings;
        let asset = PathBuf::from(&req.asset);
        if !asset.is_dir() {
            return Err(format!("no such asset folder: {}", req.asset));
        }
        let asset = asset.canonicalize().unwrap_or(asset);
        let name = name_of(&asset);
        let by = req
            .by
            .as_deref()
            .map(str::trim)
            .filter(|b| !b.is_empty())
            .unwrap_or("you")
            .to_string();
        let flow_json = settings.flow_json();

        let mut g = self.making.lock().unwrap();
        if self.closing.load(Ordering::SeqCst) {
            return Err("The app is closing".into());
        }
        if let Some(m) = self.busy(&g, runner) {
            return Err(m);
        }
        req.size.as_ref().map(texture::check).transpose()?;
        versions::migrate_legacy(&asset)?;
        let all = versions::list(&asset);
        let Plan {
            base,
            own,
            picked,
            set,
            changes,
        } = Self::plan(gate, &asset, req)?;
        let at = req.more.at();
        let resumed = match at {
            Some(n) => Some(versions::read(&asset, n)?.version),
            None => None,
        };
        let note = resumed
            .as_ref()
            .map_or_else(|| trimmed(&req.note), |v| v.note.clone());
        let pins = resumed
            .as_ref()
            .map_or_else(|| req.pins.clone(), |v| v.pins.clone());
        let n = at.unwrap_or_else(|| versions::next_n(&asset));
        // a drawing built before keeps its 3D shape
        let reuse_from = match req.more.draw {
            Some(Draw::Pick { k, .. }) => Some(draws::beside(&asset, n, k)),
            _ => base
                .as_ref()
                .map(|e| asset.join(&e.dir))
                .filter(|d| d.is_dir()),
        };
        let dir = versions::dir_of(&asset, n);
        let fresh = |r: crate::Result<()>| {
            if r.is_err() && at.is_none() {
                let _ = std::fs::remove_dir_all(&dir);
            }
            r
        };
        if resumed.is_none() {
            std::fs::create_dir_all(versions::takes(&asset))
                .map_err(|e| format!("{}: {e}", asset.display()))?;
            // create_dir, not create_dir_all: an existing folder is never written into
            std::fs::create_dir(&dir).map_err(|e| format!("{}: {e}", dir.display()))?;
            // a version of this number that was deleted by hand has no say any more
            self.unsaved.lock().unwrap().remove(&(asset.clone(), n));
            fresh(versions::write_json(&dir.join("settings.json"), &own))?;
        }
        let (merged, _, _) = merged_settings_from(&dir.join("settings.json"), flow_json.as_deref());
        let ask_agent = note.is_some() && req.changes.is_empty() && req.more.draw.is_none();
        // what is drawn now, and what version.json then says of the drawings
        let (sheets, drawings) = match req.more.draw {
            None | Some(Draw::Pick { .. }) => (vec![], None),
            Some(d) => {
                let first = merged["seed"].as_u64().unwrap_or_else(random_seed);
                let rest = matches!(d, Draw::More { rest: true, .. });
                let (now, all) = draws::next(&asset, resumed.as_ref(), first, rest)?;
                (now, Some(all))
            }
        };
        let why = match &note {
            _ if !changes.is_empty() => Why {
                kind: WhyKind::Note,
                from: None,
                text: note.clone().unwrap_or_else(|| {
                    changes
                        .iter()
                        .map(|c| c.reason.as_str())
                        .collect::<Vec<_>>()
                        .join("; ")
                }),
                by: by.clone(),
            },
            Some(t) => Why {
                kind: WhyKind::Note,
                from: None,
                text: t.clone(),
                by: by.clone(),
            },
            None if all.is_empty() => Why {
                kind: WhyKind::First,
                from: None,
                text: req.more.why.clone().unwrap_or_else(|| {
                    format!(
                        "First make, from {}",
                        merged["shape"].as_str().unwrap_or("the source model")
                    )
                }),
                by: by.clone(),
            },
            None => Why {
                kind: WhyKind::Redo,
                from: None,
                text: req
                    .more
                    .why
                    .clone()
                    .or_else(|| set.first().map(|c| c.reason.clone()))
                    .unwrap_or_else(|| "Made again with the same settings".into()),
                by: by.clone(),
            },
        };
        let started = versions::now();
        let v = Version {
            n,
            made: None,
            state: if ask_agent {
                VersionState::WaitingForAgent
            } else {
                VersionState::Running
            },
            why,
            note: note.clone(),
            pins: pins.clone(),
            settings_change: set.iter().chain(&changes).cloned().collect(),
            accepted: false,
            checks: None,
            engine_files_at: None,
            message: None,
            agent: None,
            from: base.as_ref().map(|e| e.version.n),
            started: Some(started.clone()),
            went_back_to: None,
            drawings: drawings.clone(),
        };
        // a version that only waited keeps all it says, but for why it waited
        let v = match resumed {
            Some(old) => {
                let mut v = Version {
                    message: None,
                    started: Some(started.clone()),
                    ..old
                };
                if let Some(d) = req.more.draw {
                    let was = v.drawings.as_ref().and_then(|d| d.picked);
                    v.state = VersionState::Running;
                    v.checks = None;
                    v.drawings = drawings.or(v.drawings);
                    if let Some((first, _)) = v.why.text.rsplit_once(BUILT_FROM) {
                        v.why.text = first.to_string();
                    }
                    if let (Draw::Pick { k, .. }, Some(of)) = (d, v.drawings.as_mut()) {
                        of.picked = Some(k);
                        v.why.text = format!("{}{BUILT_FROM}{k}", v.why.text);
                        draws::put_in_place(&asset, n, was, k)?;
                        versions::write_json(&dir.join("settings.json"), &own)?;
                    } else {
                        draws::make_room(&asset, n, was, &sheets)?;
                    }
                }
                v
            }
            None => v,
        };
        fresh(versions::write(&asset, &v)).inspect_err(|_| {
            if matches!(req.more.draw, Some(Draw::Pick { .. })) {
                let _ = std::fs::remove_dir_all(dir.join("concept")); // it still waits, with nothing picked
            }
        })?;
        let stop = Arc::new(AtomicBool::new(false));
        let agent_pid = Arc::new(AtomicI32::new(0));
        let steps = if sheets.is_empty() {
            steps_of(&merged)
        } else {
            vec!["concept".to_string()]
        };
        *g = Some(Making {
            picked: false,
            info: MakingInfo {
                asset: asset.display().to_string(),
                name: name.clone(),
                n,
                phase: if ask_agent { Phase::Agent } else { Phase::Run },
                run: None,
                step: None,
                started,
                steps: steps.clone(),
                note: ask_agent,
                done: 0.0,
                long: false,
                detail: None,
                draws: !sheets.is_empty(),
                stopping: false,
            },
            bar: Bar::new(&steps, ask_agent),
            asset: asset.clone(),
            agent_pid: agent_pid.clone(),
            stop: stop.clone(),
            asked: req.clone(),
        });
        drop(g);
        self.update(&asset, n, sink.as_ref(), |_| {});

        let Some(note) = note.filter(|_| ask_agent) else {
            let how = match req.more.draw {
                None => How::Whole(reuse_from.as_deref()),
                Some(Draw::Pick { .. }) => How::Picked(reuse_from.as_deref()),
                Some(_) => How::Draws(draws::argument(&sheets)),
            };
            self.start_run(gate, runner, &asset, n, how, sink)?;
            return Ok(n);
        };
        let Some(cfg) = agent::resolve(settings) else {
            self.update(&asset, n, sink.as_ref(), |v| {
                v.message = Some(NO_AGENT.into())
            });
            self.release(&asset, n);
            return Ok(n);
        };
        let prompt = agent::prompt(
            &name,
            &note,
            &pins,
            picked,
            &own,
            &merged,
            flow_json
                .as_deref()
                .and_then(|f| std::fs::read_to_string(f).ok())
                .and_then(|t| serde_json::from_str::<Value>(&t).ok())
                .as_ref(),
        );
        let (me, gate, runner) = (self.clone(), gate.clone(), runner.clone());
        std::thread::spawn(move || {
            me.read_note(
                &cfg,
                &prompt,
                picked,
                &set,
                &own,
                &merged,
                &gate,
                &runner,
                &asset,
                n,
                reuse_from.as_deref(),
                &agent_pid,
                &stop,
                sink,
            )
        });
        Ok(n)
    }

    #[allow(clippy::too_many_arguments)]
    fn read_note(
        &self,
        cfg: &agent::AgentConfig,
        prompt: &str,
        picked: Option<u64>,
        set: &[SettingChange],
        own: &Value,
        merged: &Value,
        gate: &Gate,
        runner: &Runner,
        asset: &Path,
        n: u32,
        reuse_from: Option<&Path>,
        pid: &AtomicI32,
        stop: &Arc<AtomicBool>,
        sink: Arc<dyn Sink>,
    ) {
        let dir = versions::dir_of(asset, n);
        let _ = std::fs::write(dir.join("agent-prompt.txt"), prompt);
        let outcome = agent::call(cfg, prompt, &dir, pid, stop);
        let answered = matches!(outcome, Outcome::Answer(_));
        let fail = |state: VersionState, msg: String| {
            self.update(asset, n, sink.as_ref(), |v| {
                v.state = state;
                v.message = Some(msg);
                if answered {
                    v.agent = Some(cfg.name.clone()); // it read the note, even if nothing came of it
                }
            });
            self.release(asset, n);
        };
        let text = match outcome {
            Outcome::Answer(t) => t,
            Outcome::Missing(m) => {
                return fail(
                    VersionState::WaitingForAgent,
                    format!(
                        "Waiting for an agent to read your note: {} was not found{}",
                        cfg.name,
                        if m.is_empty() {
                            String::new()
                        } else {
                            format!(" ({m})")
                        }
                    ),
                );
            }
            Outcome::Failed(m) => return fail(VersionState::Failed, m),
            Outcome::TimedOut => {
                return fail(
                    VersionState::Failed,
                    format!(
                        "{} did not answer within {} s",
                        cfg.name,
                        cfg.timeout.as_secs()
                    ),
                );
            }
            Outcome::Stopped => {
                return fail(
                    VersionState::Stopped,
                    self.stopped_message("Stopped before the agent answered"),
                );
            }
        };
        let _ = std::fs::write(dir.join("agent-answer.txt"), &text);
        let answer = match agent::parse_answer(&text, merged) {
            Ok(a) => a,
            Err(e) => {
                return fail(
                    VersionState::Failed,
                    format!("{}'s answer could not be used: {e}", cfg.name),
                );
            }
        };
        // the picked size is already in `own`: the agent's own idea of it is left out
        let asked = without_size(answer.changes, picked);
        // with nothing from the agent, a newly picked size is still a version to make
        if asked.is_empty() && set.is_empty() {
            return fail(
                VersionState::Failed,
                answer.message.unwrap_or_else(|| {
                    format!("{} found no setting to change for this note", cfg.name)
                }),
            );
        }
        let new_own = agent::apply(own, merged, &asked);
        if let Err(e) = versions::write_json(&dir.join("settings.json"), &new_own) {
            return fail(VersionState::Failed, e);
        }
        // the agent's changes may need a model (delight on): the gate again, before the run
        let (merged_new, _, _) = merged_settings_from(
            &dir.join("settings.json"),
            gate.settings.flow_json().as_deref(),
        );
        if let Err(e) = gate.check(&merged_new, None) {
            return fail(VersionState::Failed, e);
        }
        if stop.load(Ordering::SeqCst) {
            return fail(
                VersionState::Stopped,
                self.stopped_message("Stopped before the run started"),
            );
        }
        self.update(asset, n, sink.as_ref(), |v| {
            v.settings_change = set.iter().chain(&asked).cloned().collect();
            v.agent = Some(cfg.name.clone());
            // message is only why a version waits, failed or stopped; with changes, their reasons say why, and the
            // agent's free text ("ok") stays in agent-answer.txt.
            v.message = None;
            v.state = VersionState::Running;
        });
        if let Some(m) = self.making.lock().unwrap().as_mut() {
            let steps = steps_of(&merged_new);
            m.bar.run(&steps, true);
            m.info.phase = Phase::Run;
            m.info.steps = steps;
            m.info.done = m.bar.value();
        }
        if let Err(e) = self.start_run(gate, runner, asset, n, How::Whole(reuse_from), sink.clone()) {
            eprintln!("make {n}: {e}");
        }
    }

    /// Start the flow for version `n`. On a failure to start, the version fails and the gate opens.
    fn start_run(
        &self,
        gate: &Gate,
        runner: &Runner,
        asset: &Path,
        n: u32,
        how: How,
        sink: Arc<dyn Sink>,
    ) -> crate::Result<u64> {
        let settings = &gate.settings;
        let dir = versions::dir_of(asset, n);
        let make_asset = settings.make_asset().unwrap_or_default();
        let mut spec = flow::make_version_command(
            &settings.python(),
            &make_asset,
            asset,
            &dir,
            &dir.join("settings.json"),
            match how {
                How::Whole(reuse_from) | How::Picked(reuse_from) => reuse_from,
                How::Draws(_) => None,
            },
            &gate.env(),
        );
        let draws = matches!(how, How::Draws(_));
        match how {
            How::Whole(_) => {}
            How::Draws(sheets) => spec.args.extend(["--draw".into(), sheets]),
            How::Picked(_) => spec.args.push("--as-drawn".into()),
        }
        let log = dir.join("run.log");
        let vs = Arc::new(VersionSink {
            inner: sink.clone(),
            maker: self.clone(),
            asset: asset.to_path_buf(),
            n,
            draws,
            log: Mutex::new(
                std::fs::File::options()
                    .create(true)
                    .write(true)
                    .truncate(!draws) // four more go on in the same log
                    .append(draws)
                    .open(log)
                    .ok(),
            ),
            checks: Mutex::new(Checks::default()),
            first_fail: Mutex::new(None),
            last_err: Mutex::new(None),
            full: Mutex::new(None),
        });
        match runner.start(vec![spec], settings.pipeline_root(), vs) {
            Ok(run) => {
                let mut stopped = false;
                if let Some(m) = self.making.lock().unwrap().as_mut()
                    && m.asset == asset
                    && m.info.n == n
                {
                    m.info.run = Some(run);
                    // Stop came before there was a run to stop
                    stopped = m.stop.load(Ordering::SeqCst);
                }
                if stopped {
                    let _ = runner.cancel(run);
                }
                Ok(run)
            }
            Err(e) => {
                self.update(asset, n, sink.as_ref(), |v| {
                    v.state = VersionState::Failed;
                    v.message = Some(e.clone());
                });
                self.release(asset, n);
                Err(e)
            }
        }
    }

    /// Version `n` stops waiting for a pick (service.rs has looked that it does).
    pub fn stop_waiting(&self, asset: &Path, n: u32, sink: &dyn Sink) {
        self.update(asset, n, sink, |v| {
            v.state = VersionState::Stopped;
            v.message = Some(trouble::STOPPED.into());
        });
    }

    /// Stop version `n`'s drawing run, if that is what runs, because one of its drawings was picked. That very run is ended and
    /// no other: its build may start the moment the drawing is over.
    pub fn stop_drawing(&self, runner: &Runner, asset: &Path, n: u32) {
        let run = match self.making.lock().unwrap().as_mut() {
            Some(m) if m.asset == asset && m.info.n == n && m.info.draws => {
                m.picked = true;
                m.info.stopping = true;
                m.stop.store(true, Ordering::SeqCst); // for a run that has not started yet
                m.info.run
            }
            _ => None,
        };
        if let Some(run) = run {
            let _ = runner.cancel(run);
        }
    }

    /// Stop the make going on: the agent's process group, or the run's. `only`: this version's make and no other, so one
    /// that began meanwhile is left alone.
    pub fn stop(&self, runner: &Runner, only: Option<(&Path, u32)>) -> crate::Result<()> {
        let mut g = self.making.lock().unwrap();
        let m = g
            .as_mut()
            .filter(|m| only.is_none_or(|(a, n)| m.asset == a && m.info.n == n))
            .ok_or("No make is running")?;
        m.stop.store(true, Ordering::SeqCst);
        m.info.stopping = true;
        if let Some(run) = m.info.run {
            drop(g);
            return runner.cancel(run);
        }
        let pid = m.agent_pid.load(Ordering::SeqCst);
        if pid > 0 {
            // SAFETY: killpg only sends a signal to the agent's own process group.
            unsafe {
                libc::killpg(pid, libc::SIGKILL);
            }
        }
        Ok(())
    }
}

/// How make-asset is run for a version.
enum How<'a> {
    /// All of it, with what can be reused from another version's folder.
    Whole(Option<&'a Path>),
    /// Only drawings, to pick from: `--draw`'s argument.
    Draws(String),
    /// All of it from the drawing that lies in the version's folder, never drawn again; the rest as `Whole`.
    Picked(Option<&'a Path>),
}

/// Passes run events on, tagged with the version, while keeping its run log, counting its checks and writing
/// version.json when the run ends.
struct VersionSink {
    inner: Arc<dyn Sink>,
    maker: Maker,
    asset: PathBuf,
    n: u32,
    /// This run draws several to pick from.
    draws: bool,
    log: Mutex<Option<std::fs::File>>,
    checks: Mutex<Checks>,
    /// The first failed check, else the last line on stderr: the plain reason a run failed.
    first_fail: Mutex<Option<String>>,
    last_err: Mutex<Option<String>>,
    /// The disk ran out: a tool said so, or this make's log could not be written for it.
    full: Mutex<Option<String>>,
}

impl VersionSink {
    fn note_full(&self, said: &str) {
        if trouble::disk_full(said) {
            self.full
                .lock()
                .unwrap()
                .get_or_insert_with(|| said.trim().to_string());
        }
    }

    /// Move this make's bar, and say where it is now and whether that is further than before.
    fn bar(&self, f: impl FnOnce(&mut Making)) -> Option<(f64, bool)> {
        let mut g = self.maker.making.lock().unwrap();
        let m = g
            .as_mut()
            .filter(|m| m.asset == self.asset && m.info.n == self.n)?;
        f(m);
        let was = m.info.done;
        m.info.done = m.bar.value();
        m.info.long = m.bar.long() && !m.info.draws;
        Some((m.info.done, m.info.done > was))
    }
}

impl Sink for VersionSink {
    fn emit(&self, ev: RunEvent) {
        let mut ev = ev.with_version(self.n);
        match &mut ev {
            RunEvent::Log {
                run, line, stream, ..
            } => {
                if let Some(f) = self.log.lock().unwrap().as_mut()
                    && let Err(e) = writeln!(f, "{line}")
                {
                    self.note_full(&e.to_string());
                }
                self.note_full(line);
                self.checks.lock().unwrap().count(line);
                let t = line.trim();
                if t.split_whitespace().next() == Some("FAIL") {
                    self.first_fail
                        .lock()
                        .unwrap()
                        .get_or_insert_with(|| t.to_string());
                }
                if *stream == "stderr" && !t.is_empty() {
                    *self.last_err.lock().unwrap() = Some(t.to_string());
                }
                // a line that moves the bar without a progress line of its own (the light estimate's passes)
                let mut step = None;
                if let Some((overall, true)) = self.bar(|m| {
                    m.bar.line(line);
                    step = m.info.step.clone();
                }) && let Some(step) = step
                {
                    self.inner.emit(RunEvent::Detail {
                        run: *run,
                        version: Some(self.n),
                        step,
                        done: 0.0,
                        what: None,
                        image: None,
                        overall: Some(overall),
                        part: None,
                        started: None,
                        usual: None,
                        note: None,
                    });
                }
            }
            RunEvent::Progress { step, overall, .. } => {
                *overall = self
                    .bar(|m| {
                        m.info.step = Some(step.clone());
                        m.info.detail = None;
                        m.bar.step(step);
                    })
                    .map(|b| b.0);
            }
            RunEvent::Detail {
                step,
                done,
                overall,
                ..
            } => {
                *overall = self.bar(|m| m.bar.detail(step, *done)).map(|b| b.0);
                let said = ev.clone();
                self.bar(|m| m.info.detail = Some(said));
            }
            RunEvent::Finished {
                ok,
                cancelled,
                error,
                ..
            } => {
                let checks = *self.checks.lock().unwrap();
                let dir = versions::dir_of(&self.asset, self.n);
                let stem = {
                    let (s, _, _) = merged_settings_from(&dir.join("settings.json"), None);
                    crate::state::stem_of(&self.asset, &s)
                };
                let engine = dir.join("export").join(&stem);
                let why = self
                    .first_fail
                    .lock()
                    .unwrap()
                    .clone()
                    .or_else(|| self.last_err.lock().unwrap().clone());
                let full = self.full.lock().unwrap().clone();
                let picked = self.draws
                    && self
                        .maker
                        .making
                        .lock()
                        .unwrap()
                        .as_ref()
                        .is_some_and(|m| m.picked);
                self.maker
                    .update(&self.asset, self.n, self.inner.as_ref(), |v| {
                        if self.draws && (*ok || picked) {
                            v.state = VersionState::WaitingForPick;
                            v.message = None;
                            return;
                        }
                        v.state = if *ok {
                            VersionState::Done
                        } else if *cancelled {
                            VersionState::Stopped
                        } else {
                            VersionState::Failed
                        };
                        v.made = ok.then(versions::now);
                        // the drawings' own checks are with each of them
                        v.checks = (!self.draws).then_some(checks);
                        v.engine_files_at = (*ok && engine.is_dir()).then(versions::now);
                        v.message = if *cancelled {
                            Some(self.maker.stopped_message(trouble::STOPPED))
                        } else if *ok {
                            None
                        } else {
                            let why = why.or_else(|| error.clone());
                            // run.log may have lost the line that says it, so the message does
                            match (why, full) {
                                (Some(w), Some(f)) if !trouble::disk_full(&w) => {
                                    Some(format!("{w} ({f})"))
                                }
                                (w, f) => w.or(f),
                            }
                        };
                    });
                self.maker.release(&self.asset, self.n);
            }
            RunEvent::Started { .. } => {}
        }
        self.inner.emit(ev);
    }

    fn version(&self, ev: VersionEvent) {
        self.inner.version(ev)
    }

    fn show(&self, req: &ShowRequest) {
        self.inner.show(req)
    }
}

/// Picture files the generator reads.
fn is_picture(ext: &str) -> bool {
    matches!(ext, "png" | "jpg" | "jpeg" | "webp")
}

/// Other picture types: saved as PNG or JPEG first.
fn is_other_picture(ext: &str) -> bool {
    matches!(
        ext,
        "heic" | "heif" | "gif" | "bmp" | "tif" | "tiff" | "avif" | "svg"
    )
}

/// A folder name for a new asset, from a file name: lower-case letters, digits, `.`, `_` and `-`.
pub fn asset_name(stem: &str) -> String {
    let mut s: String = stem
        .to_lowercase()
        .chars()
        .map(|c| {
            if c.is_ascii_alphanumeric() || matches!(c, '.' | '_' | '-') {
                c
            } else {
                '-'
            }
        })
        .collect();
    while s.contains("--") {
        s = s.replace("--", "-");
    }
    let s = s.trim_matches(['-', '.']).to_string();
    if s.is_empty() { "asset".into() } else { s }
}

/// What the Make field was given (docs/generator.md 9.1).
#[derive(Debug, Clone, PartialEq)]
pub enum Route {
    /// A dense model to make from (D21).
    Glb(PathBuf),
    /// A picture: a reference the four-view sheet is drawn from.
    Picture(PathBuf),
    /// Words to draw the sheet from.
    Words(String),
    /// A plain no.
    No(String),
}

/// `~/x` as a path in the home folder.
fn expand_home(s: &str) -> PathBuf {
    match (s.strip_prefix("~/"), std::env::var_os("HOME")) {
        (Some(rest), Some(h)) => PathBuf::from(h).join(rest),
        _ => PathBuf::from(s),
    }
}

/// Read the Make field's input: a file path (dropped) or typed words.
pub fn route(input: &str) -> Route {
    let t = input.trim();
    if t.is_empty() {
        return Route::No("Type what to make, or drop a picture or a .glb model".into());
    }
    let p = expand_home(t);
    let ext = p
        .extension()
        .map(|e| e.to_string_lossy().to_lowercase())
        .unwrap_or_default();
    if p.is_absolute() && p.is_dir() {
        return Route::No(format!(
            "That is a folder: {t}. Drop a picture or a .glb model"
        ));
    }
    if !p.is_file() {
        // text that looks like a path but names no file is a mistake, not words: a file that was moved or renamed since
        // it was picked, also with spaces in its path. Every path on this Mac begins in a folder that is there.
        let on_this_mac = p.is_absolute()
            && p.components()
                .nth(1)
                .is_some_and(|c| Path::new("/").join(c).is_dir());
        let typed = (t.starts_with('/') || t.starts_with('~'))
            && !ext.is_empty()
            && ext.chars().all(char::is_alphanumeric);
        return if on_this_mac || typed {
            Route::No(format!("No such file: {t}"))
        } else {
            Route::Words(t.split_whitespace().collect::<Vec<_>>().join(" "))
        };
    }
    match ext.as_str() {
        "glb" => Route::Glb(p),
        e if is_picture(e) => Route::Picture(p),
        e if is_other_picture(e) => Route::No("Save it as PNG or JPEG first".into()),
        "gltf" => Route::No("Pipeline makes from .glb files: save this model as .glb".into()),
        e => Route::No(format!(
            "Pipeline can't make from a .{e} file: drop a dense .glb model, a picture or words"
        )),
    }
}

/// A random seed from 1 to 2147483647 (std's per-process random keys, mixed with the time).
pub fn random_seed() -> u64 {
    use std::hash::{BuildHasher, Hasher};
    let mut h = std::collections::hash_map::RandomState::new().build_hasher();
    h.write_u128(
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0),
    );
    h.write_u32(std::process::id());
    h.finish() % 2_147_483_647 + 1
}

/// The words a picture's file name gives (`a-ps1-style-graphics-of-a-chicken-2` is "a ps1 style graphics of a
/// chicken 2"), when it has letters.
pub fn words_from_stem(stem: &str) -> Option<String> {
    if !stem.chars().any(char::is_alphabetic) {
        return None;
    }
    let w = stem
        .replace(['-', '_'], " ")
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ");
    (!w.is_empty()).then_some(w)
}

/// A new asset's first settings for a picture or words (docs/generator.md 9.1). `metallic` 0 goes in the asset's own
/// settings (TRELLIS.2 paints metal everywhere); `unspill` 0 (the fringe is cleaned in 2D before generating).
/// `delight`: Marigold is accepted and ready. Half strength here, not a dropped model's 1 (D21): the drawing is already
/// in flat light, and 1 turned the hen's grey tail cream. `match` 1: TRELLIS.2 does not keep the hues it was
/// shown, so the paint's hues go back to the drawing's (docs/generator.md 7.10). `size`: the texture size picked, 512
/// when none was (D28).
pub fn first_settings(route: &Route, delight: bool, seed: u64, size: u64) -> Option<Value> {
    let (about, prompt, reference) = match route {
        Route::Picture(p) => {
            let ext = p
                .extension()
                .map(|e| e.to_string_lossy().to_lowercase())
                .unwrap_or_default();
            (
                p.file_name()
                    .unwrap_or_default()
                    .to_string_lossy()
                    .into_owned(),
                words_from_stem(&p.file_stem().unwrap_or_default().to_string_lossy()),
                Some(format!("reference.{ext}")),
            )
        }
        Route::Words(w) => (format!("words: {w}"), Some(w.clone()), None),
        _ => return None,
    };
    Some(serde_json::json!({
        "_about": format!("Made by the Pipeline app from {about}"),
        "generator": "trellis2",
        "concept": 1,
        "prompt": prompt,
        "reference": reference,
        "seed": seed,
        "metallic": 0,
        "ground": true,
        "photo": null,
        "unspill": 0,
        "match": 1,
        "size": size,
        "delight": if delight { serde_json::json!(0.5) } else { serde_json::json!(0) }
    }))
}

/// Version 1's why: the words, or the file as it was named when it was dropped (its copy has another name).
pub fn first_why(route: &Route) -> Option<String> {
    match route {
        Route::Picture(p) | Route::Glb(p) => Some(format!(
            "First make, from {}",
            p.file_name().unwrap_or_default().to_string_lossy()
        )),
        Route::Words(w) => Some(format!("First make, from words: {w}")),
        Route::No(_) => None,
    }
}

/// A free folder name in `set` for `base`.
fn free_name(set: &Path, base: &str) -> PathBuf {
    let mut name = base.to_string();
    let mut i = 2;
    while set.join(&name).exists() {
        name = format!("{base}-{i}");
        i += 1;
    }
    set.join(name)
}

/// The first six words, for a folder's name; a cut that ends on a small word ("a tin milk churn with a") goes back to
/// the word before it.
fn short_words(w: &str) -> String {
    const SMALL: [&str; 17] = [
        "a", "an", "the", "with", "of", "and", "or", "in", "on", "at", "to", "for", "by", "from",
        "its", "that", "very",
    ];
    let all: Vec<&str> = w.split_whitespace().collect();
    let mut l = all[..all.len().min(6)].to_vec();
    while l.len() > 1
        && l.len() < all.len()
        && SMALL.contains(&l[l.len() - 1].to_lowercase().as_str())
    {
        l.pop();
    }
    l.join(" ")
}

/// Make a new asset folder in `set` for a picture or words: the picture copied in byte for byte as
/// `reference.<ext>`, and `settings` (from [`first_settings`]) as its settings.json.
pub fn new_asset_generated(set: &Path, route: &Route, settings: &Value) -> crate::Result<PathBuf> {
    if !set.is_dir() {
        return Err(format!("no such set folder: {}", set.display()));
    }
    let base = match route {
        Route::Picture(p) => asset_name(&p.file_stem().unwrap_or_default().to_string_lossy()),
        Route::Words(w) => asset_name(&short_words(w)),
        _ => return Err("not a picture or words".into()),
    };
    let a = free_name(set, &base);
    std::fs::create_dir(&a).map_err(|e| format!("{}: {e}", a.display()))?;
    let made = (|| {
        if let (Route::Picture(p), Some(r)) = (route, settings["reference"].as_str()) {
            std::fs::copy(p, a.join(r)).map_err(|e| format!("{}: {e}", p.display()))?;
        }
        versions::write_json(&a.join("settings.json"), settings)
    })();
    if let Err(e) = made {
        let _ = std::fs::remove_dir_all(&a);
        return Err(e);
    }
    Ok(a)
}

/// Make a new asset folder in `set` for a dense .glb: the file copied in as source.glb, settings that use it as
/// both shape and paint, no photo (so no unspill), then its first version.
/// `delight`: write "delight": 1 into the new asset's settings (D21: on for dropped models when the Marigold
/// weights are set up and the app setting allows it). `size`: as in [`first_settings`].
pub fn new_asset_from_file(
    set: &Path,
    file: &Path,
    delight: bool,
    size: u64,
) -> crate::Result<PathBuf> {
    if !set.is_dir() {
        return Err(format!("no such set folder: {}", set.display()));
    }
    let a = free_name(
        set,
        &asset_name(&file.file_stem().unwrap_or_default().to_string_lossy()),
    );
    std::fs::create_dir(&a).map_err(|e| format!("{}: {e}", a.display()))?;
    let made = (|| {
        std::fs::copy(file, a.join("source.glb"))
            .map_err(|e| format!("{}: {e}", file.display()))?;
        versions::write_json(
            &a.join("settings.json"),
            &serde_json::json!({
                "_about": format!("Made by the Pipeline app from {}", file.file_name().unwrap_or_default().to_string_lossy()),
                "shape": "source.glb",
                "paint": "source.glb",
                "photo": null,
                "unspill": 0,
                "size": size,
                "delight": if delight { 1 } else { 0 }
            }),
        )
    })();
    if let Err(e) = made {
        let _ = std::fs::remove_dir_all(&a);
        return Err(e);
    }
    Ok(a)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::settings::Settings;
    use std::time::{Duration, Instant};

    #[derive(Default)]
    struct Collect {
        runs: Mutex<Vec<RunEvent>>,
        versions: Mutex<Vec<VersionEvent>>,
    }
    impl Sink for Collect {
        fn emit(&self, ev: RunEvent) {
            self.runs.lock().unwrap().push(ev);
        }
        fn version(&self, ev: VersionEvent) {
            self.versions.lock().unwrap().push(ev);
        }
    }

    /// A checkout with a fake make-asset: it records its arguments, prints check lines and writes the outputs a
    /// version needs; `sleep` in settings makes it wait, `fail` makes it fail.
    fn checkout(d: &Path) -> Settings {
        let repo = d.join("repo");
        std::fs::create_dir_all(repo.join("bin")).unwrap();
        std::fs::create_dir_all(repo.join("stages")).unwrap();
        std::fs::write(
            repo.join("stages/flow.json"),
            r#"{"stem": null, "shape": "shape.glb", "_shape_note": "dense", "faces": 1107, "_faces_note": "budget", "size": 256,
                "export_settings": {"roblox": {}}}"#,
        )
        .unwrap();
        std::fs::write(
            repo.join("bin/make-asset"),
            r#"#!/bin/sh
asset=$1; shift
while [ $# -gt 0 ]; do case $1 in --out) out=$2; shift;; --settings) set=$2; shift;; --reuse-from) reuse=$2; shift;; esac; shift; done
echo "args out=$out settings=$set reuse=${reuse:-}"
echo "TRELLIS_MODELS=${TRELLIS_MODELS:-}"; echo "QWEN_IMAGE=${QWEN_IMAGE:-}"; echo "PIPELINE_MODEL_LOCK=${PIPELINE_MODEL_LOCK:-}"; echo "TRELLIS_CLI=${TRELLIS_CLI:-}"
grep -q '"sleep"' "$set" && sleep 30
echo "+ sculta reduce --in x"
echo "  ok    GLB 2.0"; echo "  ok    triangles"; echo "  warn  [x] y"
grep -q '"fail"' "$set" && { echo "  FAIL  z"; exit 4; }
mkdir -p "$out/export/$(basename "$asset")"; echo glb > "$out/$(basename "$asset").glb"
echo "done: x"
"#,
        )
        .unwrap();
        Settings {
            pipeline: Some(repo.display().to_string()),
            py: Some("/bin/sh".into()),
            note_agent: Some("off".into()),
            ..Default::default()
        }
    }

    /// A gate over these settings with no records (a make that needs no model passes it).
    fn g(s: &Settings) -> Gate {
        Gate::new(s, Path::new("/nonexistent-pipeline-test/settings.json"))
    }

    fn wait_for(what: &str, f: impl Fn() -> bool) {
        let t = Instant::now();
        while !f() {
            assert!(
                t.elapsed() < Duration::from_secs(10),
                "timed out waiting for {what}"
            );
            std::thread::sleep(Duration::from_millis(20));
        }
    }

    fn state(a: &Path, n: u32) -> VersionState {
        versions::read(a, n).unwrap().version.state
    }

    fn req(a: &Path, note: Option<&str>) -> MakeRequest {
        MakeRequest {
            asset: a.display().to_string(),
            note: note.map(str::to_string),
            ..Default::default()
        }
    }

    /// Every file under `d` with its bytes (or where a link points) and its time.
    fn snapshot(d: &Path) -> std::collections::BTreeMap<PathBuf, (Vec<u8>, std::time::SystemTime)> {
        let mut out = std::collections::BTreeMap::new();
        for e in std::fs::read_dir(d).unwrap().flatten() {
            let (p, m) = (e.path(), e.path().symlink_metadata().unwrap());
            if m.is_dir() {
                out.extend(snapshot(&p));
            } else if m.is_symlink() {
                let to = std::fs::read_link(&p).unwrap();
                out.insert(p, (to.display().to_string().into(), m.modified().unwrap()));
            } else {
                out.insert(
                    p.clone(),
                    (std::fs::read(&p).unwrap(), m.modified().unwrap()),
                );
            }
        }
        out
    }

    fn names(d: &Path) -> Vec<String> {
        let mut v: Vec<String> = std::fs::read_dir(d)
            .unwrap()
            .flatten()
            .map(|e| e.file_name().to_string_lossy().into_owned())
            .collect();
        v.sort();
        v
    }

    #[test]
    fn going_back_adds_a_copy_and_leaves_every_version_alone() {
        use std::os::unix::fs::{MetadataExt, symlink};
        let d = tempfile::tempdir().unwrap();
        let s = checkout(d.path());
        let a = d.path().join("hén");
        std::fs::create_dir_all(&a).unwrap();
        let a = a.canonicalize().unwrap();
        std::fs::write(a.join("settings.json"), br#"{"faces": 900}"#).unwrap();
        let (m, r, sink) = (
            Maker::default(),
            Runner::new(),
            Arc::new(Collect::default()),
        );
        for _ in 0..2 {
            m.make_version(&g(&s), &r, &req(&a, None), sink.clone())
                .unwrap();
            wait_for("the make", || m.making().is_none());
        }
        // Version 1 was asked for in a note, is accepted, and has reports, links and its own work files
        let one = a.join("takes/1");
        m.update(&a, 1, sink.as_ref(), |v| {
            v.note = Some("comb too flat".into());
            v.why = Why {
                kind: WhyKind::Note,
                from: None,
                text: "comb too flat".into(),
                by: "you".into(),
            };
            v.pins = vec![Pin {
                light_deg: 1.0,
                turn_deg: 2.0,
                label: "x".into(),
            }];
            v.settings_change = vec![crate::versions::SettingChange {
                path: "faces".into(),
                from: 1.into(),
                to: 2.into(),
                reason: "r".into(),
            }];
            v.agent = Some("Claude Code".into());
            v.accepted = true;
        });
        std::fs::create_dir_all(one.join("maps/half")).unwrap();
        std::fs::create_dir_all(one.join("generate")).unwrap();
        std::fs::write(one.join("agent-prompt.txt"), "the note").unwrap();
        std::fs::write(one.join("settings.json"), br#"{"faces": 1234}"#).unwrap();
        let own = |f: &str| one.join(f).display().to_string();
        let ten = a.join("takes/10/cut.glb").display().to_string();
        std::fs::write(
            one.join("maps/reduce.json"),
            serde_json::json!({"out": own("cut.glb"), "dir": one, "other": ten, "n": 1.50})
                .to_string(),
        )
        .unwrap();
        // the same path as Python writes it
        std::fs::write(
            one.join("maps/half/report.json"),
            format!("{{\"in\": \"{}\"}}", own("x").replace('é', "\\u00e9")),
        )
        .unwrap();
        // a reused step's record keeps its words; its files are hard links into other versions
        let record = format!("{{\"key\": \"k\", \"input\": \"{}\"}}", own("c.json"));
        std::fs::write(one.join("generate/generate.json"), &record).unwrap();
        std::fs::write(a.join("shared.glb"), b"mesh").unwrap();
        std::fs::hard_link(a.join("shared.glb"), one.join("generate/source.glb")).unwrap();
        symlink(one.join("generate/source.glb"), one.join("whole.glb")).unwrap();
        symlink("generate/source.glb", one.join("near.glb")).unwrap();
        let old_time = std::time::SystemTime::now() - Duration::from_secs(90_000);
        std::fs::File::open(one.join("generate/source.glb"))
            .unwrap()
            .set_modified(old_time)
            .unwrap();
        let before = snapshot(&a);
        let events = sink.versions.lock().unwrap().len();

        let e = m.go_back(&r, &a, 1, sink.as_ref()).unwrap();
        assert_eq!((e.version.n, e.dir.as_str()), (3, "takes/3"));
        assert_eq!(names(&a.join("takes")), ["1", "2", "3"]);
        let after = snapshot(&a);
        for (p, x) in &before {
            assert_eq!(after.get(p), Some(x), "{} changed", p.display());
        }
        let three = a.join("takes/3");
        let v = versions::read(&a, 3).unwrap().version;
        assert_eq!(v, e.version);
        assert_eq!((v.went_back_to, v.from), (Some(1), Some(1)));
        assert_eq!(v.why.text, "Went back to Version 1");
        assert_eq!((v.state, v.accepted), (VersionState::Done, false));
        assert!(v.note.is_none() && v.pins.is_empty() && v.settings_change.is_empty());
        assert!(v.agent.is_none() && v.message.is_none() && v.made.is_some());
        let of = versions::read(&a, 1).unwrap().version;
        assert!(of.accepted && of.went_back_to.is_none());
        assert_eq!(
            (v.checks, &v.engine_files_at),
            (of.checks, &of.engine_files_at)
        );
        assert!(!three.join("agent-prompt.txt").exists());
        // the same files, as files of their own, with their times
        let glb = three.join("generate/source.glb");
        assert_eq!(std::fs::read(&glb).unwrap(), b"mesh");
        let meta = std::fs::metadata(&glb).unwrap();
        assert_eq!((meta.nlink(), meta.modified().unwrap()), (1, old_time));
        assert_eq!(
            std::fs::read_link(three.join("whole.glb")).unwrap(),
            three.join("generate/source.glb")
        );
        assert_eq!(
            std::fs::read_link(three.join("near.glb")).unwrap(),
            Path::new("generate/source.glb")
        );
        // reports name the copy's files; only whole folder names; a reused step's record is kept to the byte
        let rep = read_obj(&three.join("maps/reduce.json")).unwrap();
        assert_eq!(rep["out"], three.join("cut.glb").display().to_string());
        assert_eq!(rep["dir"], three.display().to_string());
        assert_eq!(rep["other"], ten);
        assert_eq!(
            read_obj(&three.join("maps/half/report.json")).unwrap()["in"],
            three.join("x").display().to_string()
        );
        assert_eq!(
            std::fs::read_to_string(three.join("generate/generate.json")).unwrap(),
            record
        );
        let evs = sink.versions.lock().unwrap().clone();
        assert_eq!((evs.len(), evs.last().unwrap().n), (events + 1, 3));

        // a make from it starts from its own settings and reuses its own folder
        let from = MakeRequest {
            from: Some(3),
            ..req(&a, None)
        };
        assert_eq!(m.make_version(&g(&s), &r, &from, sink.clone()).unwrap(), 4);
        wait_for("the make", || m.making().is_none());
        assert_eq!(state(&a, 4), VersionState::Done);
        assert_eq!(
            read_obj(&a.join("takes/4/settings.json")).unwrap()["faces"],
            1234
        );
        let log = std::fs::read_to_string(a.join("takes/4/run.log")).unwrap();
        assert!(log.contains(&format!("reuse={}", three.display())), "{log}");
    }

    #[test]
    fn going_back_is_refused_or_cleaned_up() {
        use std::os::unix::net::UnixListener;
        let d = tempfile::tempdir().unwrap();
        let s = checkout(d.path());
        let a = d.path().join("hen");
        std::fs::create_dir_all(a.join("out/maps")).unwrap();
        let a = a.canonicalize().unwrap();
        std::fs::write(a.join("out/hen.glb"), b"old").unwrap();
        std::fs::write(
            a.join("out/maps/reduce.json"),
            serde_json::json!({"out": a.join("out/cut.glb")}).to_string(),
        )
        .unwrap();
        std::fs::write(a.join("settings.json"), br#"{"faces": 900}"#).unwrap();
        let (m, r, sink) = (
            Maker::default(),
            Runner::new(),
            Arc::new(Collect::default()),
        );
        let back = |n: u32| m.go_back(&r, &a, n, sink.as_ref());
        assert!(back(9).unwrap_err().contains("no Version 9"));
        assert!(a.join("out").is_dir(), "a refusal moves nothing");
        // an asset made before versions: out/ becomes Version 1, the copy Version 2
        assert_eq!(back(1).unwrap().version.n, 2);
        assert_eq!(std::fs::read(a.join("takes/1/hen.glb")).unwrap(), b"old");
        assert_eq!(std::fs::read(a.join("takes/2/hen.glb")).unwrap(), b"old");
        assert_eq!(
            read_obj(&a.join("takes/2/settings.json")).unwrap()["faces"],
            900
        );
        assert_eq!(
            read_obj(&a.join("takes/2/maps/reduce.json")).unwrap()["out"],
            a.join("takes/2/cut.glb").display().to_string()
        );

        // while this asset is being made: refused; another asset's make does not stop it
        std::fs::write(
            a.join("takes/2/settings.json"),
            br#"{"sleep": 1, "faces": 900}"#,
        )
        .unwrap();
        m.make_version(&g(&s), &r, &req(&a, None), sink.clone())
            .unwrap();
        assert_eq!(
            back(1).unwrap_err(),
            "hen Version 3 is being made: go back once it is finished"
        );
        let b = d.path().join("pig");
        std::fs::create_dir_all(b.join("out")).unwrap();
        let b = b.canonicalize().unwrap();
        assert_eq!(m.go_back(&r, &b, 1, sink.as_ref()).unwrap().version.n, 2);
        m.stop(&r, None).unwrap();
        wait_for("the stop", || m.making().is_none());
        assert!(back(3).unwrap_err().contains("Version 3 is not finished"));
        assert_eq!(names(&a.join("takes")), ["1", "2", "3"]);

        // a copy that fails half way (a socket cannot be copied) leaves nothing behind, and no version changes
        let _sock = UnixListener::bind(a.join("takes/1/s")).unwrap();
        let before = snapshot_files(&a);
        assert!(
            back(1)
                .unwrap_err()
                .starts_with("Version 1 could not be copied")
        );
        assert_eq!(names(&a.join("takes")), ["1", "2", "3"]);
        assert_eq!(snapshot_files(&a), before);
        // a half-made copy left by a crash is never read as a version, and its number is not taken
        std::fs::create_dir_all(a.join("takes/.copy-1-0")).unwrap();
        std::fs::copy(
            a.join("takes/1/version.json"),
            a.join("takes/.copy-1-0/version.json"),
        )
        .unwrap();
        assert_eq!(versions::list(&a).len(), 3);
        assert_eq!(versions::next_n(&a), 4);
    }

    /// File names and sizes only (a socket has no bytes to read).
    fn snapshot_files(d: &Path) -> Vec<(PathBuf, u64)> {
        let mut v = vec![];
        for e in std::fs::read_dir(d).unwrap().flatten() {
            let m = e.path().symlink_metadata().unwrap();
            if m.is_dir() {
                v.extend(snapshot_files(&e.path()));
            } else {
                v.push((e.path(), m.len()));
            }
        }
        v.sort();
        v
    }

    /// Presses Stop as soon as a version is there, which is before its run has started.
    #[derive(Default)]
    struct StopsAtOnce {
        maker: Maker,
        runner: Runner,
        pressed: AtomicBool,
        seen: Mutex<Option<bool>>,
    }
    impl Sink for StopsAtOnce {
        fn emit(&self, _: RunEvent) {}
        fn version(&self, _: VersionEvent) {
            if !self.pressed.swap(true, Ordering::SeqCst) {
                self.maker.stop(&self.runner, None).unwrap();
                *self.seen.lock().unwrap() = self.maker.making().map(|m| m.stopping);
            }
        }
    }

    #[test]
    fn a_stop_before_the_run_has_started_still_stops_it() {
        let d = tempfile::tempdir().unwrap();
        let s = checkout(d.path());
        let a = d.path().join("hen");
        std::fs::create_dir_all(&a).unwrap();
        std::fs::write(a.join("settings.json"), br#"{"sleep": 1}"#).unwrap();
        let sink = Arc::new(StopsAtOnce {
            runner: Runner::new(),
            ..Default::default()
        });
        sink.maker
            .make_version(&g(&s), &sink.runner, &req(&a, None), sink.clone())
            .unwrap();
        wait_for("the stop", || sink.maker.making().is_none());
        assert_eq!(state(&a, 1), VersionState::Stopped);
        assert_eq!(
            *sink.seen.lock().unwrap(),
            Some(true),
            "a screen opened now says Stopping"
        );
    }

    #[test]
    fn a_make_writes_a_new_version_and_never_touches_the_old() {
        let d = tempfile::tempdir().unwrap();
        let s = checkout(d.path());
        let a = d.path().join("set/hen");
        std::fs::create_dir_all(a.join("out")).unwrap();
        std::fs::write(a.join("out/hen.glb"), b"old").unwrap();
        std::fs::write(a.join("settings.json"), br#"{"faces": 900}"#).unwrap();
        let (m, r, sink) = (
            Maker::default(),
            Runner::new(),
            Arc::new(Collect::default()),
        );
        let n = m
            .make_version(&g(&s), &r, &req(&a, None), sink.clone())
            .unwrap();
        assert_eq!(n, 2, "the old out/ is Version 1");
        assert_eq!(std::fs::read(a.join("takes/1/hen.glb")).unwrap(), b"old");
        assert!(
            m.making()
                .is_some_and(|i| i.n == 2 && i.phase == Phase::Run)
        );
        wait_for("the make", || m.making().is_none());
        let v = versions::read(&a, 2).unwrap().version;
        assert_eq!(v.state, VersionState::Done, "{:?}", v.message);
        assert_eq!(v.why.kind, WhyKind::Redo);
        assert_eq!(v.from, Some(1));
        assert_eq!(
            v.checks,
            Some(Checks {
                ok: 2,
                warn: 1,
                fail: 0
            })
        );
        assert!(v.made.is_some() && v.engine_files_at.is_some());
        assert_eq!(std::fs::read(a.join("takes/2/hen.glb")).unwrap(), b"glb\n");
        assert_eq!(std::fs::read(a.join("takes/1/hen.glb")).unwrap(), b"old");
        let log = std::fs::read_to_string(a.join("takes/2/run.log")).unwrap();
        assert!(log.contains(&format!(
            "out={}",
            a.join("takes/2").canonicalize().unwrap().display()
        )));
        assert!(log.contains("settings.json"));
        // every run event carries the version
        assert!(sink.runs.lock().unwrap().iter().all(|e| matches!(
            e,
            RunEvent::Started {
                version: Some(2),
                ..
            } | RunEvent::Log {
                version: Some(2),
                ..
            } | RunEvent::Progress {
                version: Some(2),
                ..
            } | RunEvent::Finished {
                version: Some(2),
                ..
            }
        )));
        let states: Vec<_> = sink
            .versions
            .lock()
            .unwrap()
            .iter()
            .map(|e| e.state)
            .collect();
        assert_eq!(states, [VersionState::Running, VersionState::Done]);
        // a third make, then the versions are 1, 2, 3
        let n = m
            .make_version(&g(&s), &r, &req(&a, None), sink.clone())
            .unwrap();
        assert_eq!(n, 3);
        wait_for("the make", || m.making().is_none());
        assert_eq!(versions::list(&a).len(), 3);
    }

    #[test]
    fn one_make_at_a_time_and_stop() {
        let d = tempfile::tempdir().unwrap();
        let s = checkout(d.path());
        let a = d.path().join("hen");
        let b = d.path().join("cow");
        for x in [&a, &b] {
            std::fs::create_dir_all(x).unwrap();
            std::fs::write(x.join("settings.json"), br#"{"sleep": 1}"#).unwrap();
        }
        let (m, mut r, sink) = (
            Maker::default(),
            Runner::new(),
            Arc::new(Collect::default()),
        );
        r.grace = Duration::from_millis(200);
        assert!(m.stop(&r, None).unwrap_err().contains("No make"));
        assert_eq!(
            m.make_version(&g(&s), &r, &req(&a, None), sink.clone())
                .unwrap(),
            1
        );
        assert_eq!(
            versions::read(&a, 1).unwrap().version.why.kind,
            WhyKind::First
        );
        let e = m
            .make_version(&g(&s), &r, &req(&b, None), sink.clone())
            .unwrap_err();
        assert_eq!(e, "One make at a time: hen Version 1 is running");
        assert!(
            !b.join("takes").exists(),
            "a refused make leaves nothing behind"
        );
        assert!(m.check_free(&r).is_err());
        wait_for("the run to start", || {
            m.making().and_then(|i| i.run).is_some()
        });
        m.stop(&r, None).unwrap();
        wait_for("the stop", || m.making().is_none());
        assert_eq!(state(&a, 1), VersionState::Stopped);
        m.check_free(&r).unwrap();
    }

    #[test]
    fn a_failed_run_fails_the_version() {
        let d = tempfile::tempdir().unwrap();
        let s = checkout(d.path());
        let a = d.path().join("hen");
        std::fs::create_dir_all(&a).unwrap();
        std::fs::write(a.join("settings.json"), br#"{"fail": 1}"#).unwrap();
        let (m, r, sink) = (
            Maker::default(),
            Runner::new(),
            Arc::new(Collect::default()),
        );
        m.make_version(&g(&s), &r, &req(&a, None), sink).unwrap();
        wait_for("the make", || m.making().is_none());
        let v = versions::read(&a, 1).unwrap().version;
        assert_eq!(v.state, VersionState::Failed);
        assert_eq!(
            v.checks.unwrap().fail,
            1,
            "{:?} {}",
            v.message,
            std::fs::read_to_string(a.join("takes/1/run.log")).unwrap_or_default()
        );
        assert!(v.made.is_none());
        assert_eq!(v.message.as_deref(), Some("FAIL  z"));
    }

    fn with_agent(s: &Settings, d: &Path, body: &str, timeout: u64) -> Settings {
        let f = d.join(format!("agent-{}.sh", body.len()));
        std::fs::write(&f, format!("#!/bin/sh\n{body}\n")).unwrap();
        Settings {
            note_agent: Some(format!(
                "/bin/sh {}",
                agent::sh_quote(&f.display().to_string())
            )),
            note_agent_name: Some("Stub".into()),
            note_agent_timeout_s: Some(timeout),
            ..s.clone()
        }
    }

    #[test]
    fn a_note_goes_through_the_agent_into_this_version_only() {
        let d = tempfile::tempdir().unwrap();
        let s = checkout(d.path());
        let a = d.path().join("hen");
        std::fs::create_dir_all(&a).unwrap();
        std::fs::write(a.join("settings.json"), br#"{"faces": 900}"#).unwrap();
        let (m, r, sink) = (
            Maker::default(),
            Runner::new(),
            Arc::new(Collect::default()),
        );
        m.make_version(&g(&s), &r, &req(&a, None), sink.clone())
            .unwrap();
        wait_for("v1", || m.making().is_none());

        // good JSON: the agent reads the note and the settings from the prompt
        let good = with_agent(
            &s,
            d.path(),
            r#"p=$(cat); echo "$p" | grep -q 'tail tip' && echo "$p" | grep -q '"faces": 900' && echo "$p" | grep -q budget || exit 9
echo 'Sure. {"settings_change":[{"path":"faces","to":1300,"reason":"room for the tail tip"}]}'"#,
            5,
        );
        let mut rq = req(&a, Some("  tail tip missing "));
        rq.pins = vec![Pin {
            light_deg: 72.0,
            turn_deg: 105.0,
            label: "Light 72° · turn 105°".into(),
        }];
        let n = m.make_version(&g(&good), &r, &rq, sink.clone()).unwrap();
        assert_eq!(n, 2);
        wait_for("v2", || m.making().is_none());
        let v = versions::read(&a, 2).unwrap().version;
        assert_eq!(v.state, VersionState::Done, "{:?}", v.message);
        assert_eq!(
            (v.why.kind, v.why.text.as_str(), v.note.as_deref()),
            (WhyKind::Note, "tail tip missing", Some("tail tip missing"))
        );
        assert_eq!(v.agent.as_deref(), Some("Stub"));
        assert_eq!(v.pins.len(), 1);
        assert_eq!(v.settings_change[0].path, "faces");
        assert_eq!(
            (
                v.settings_change[0].from.clone(),
                v.settings_change[0].to.clone()
            ),
            (900.into(), 1300.into())
        );
        let own2: Value = serde_json::from_str(
            &std::fs::read_to_string(a.join("takes/2/settings.json")).unwrap(),
        )
        .unwrap();
        assert_eq!(own2["faces"], 1300);
        let own1: Value = serde_json::from_str(
            &std::fs::read_to_string(a.join("takes/1/settings.json")).unwrap(),
        )
        .unwrap();
        assert_eq!(
            own1["faces"], 900,
            "the earlier version's settings never change"
        );
        assert_eq!(
            std::fs::read_to_string(a.join("settings.json")).unwrap(),
            r#"{"faces": 900}"#
        );
        let states: Vec<_> = sink
            .versions
            .lock()
            .unwrap()
            .iter()
            .filter(|e| e.n == 2)
            .map(|e| e.state)
            .collect();
        assert_eq!(
            states,
            [
                VersionState::WaitingForAgent,
                VersionState::Running,
                VersionState::Done
            ]
        );

        // bad JSON: the version fails and says why; the run never starts
        let bad = with_agent(&s, d.path(), "echo 'raise the budget a bit'", 5);
        let n = m
            .make_version(&g(&bad), &r, &req(&a, Some("tail")), sink.clone())
            .unwrap();
        wait_for("v3", || m.making().is_none());
        let v = versions::read(&a, n).unwrap().version;
        assert_eq!(v.state, VersionState::Failed);
        assert_eq!(v.agent.as_deref(), Some("Stub"));
        assert!(
            v.message
                .unwrap()
                .contains("Stub's answer could not be used: the agent's answer had no JSON")
        );
        assert!(!a.join(format!("takes/{n}/run.log")).exists());

        // a setting that does not exist is refused too
        let wrong = with_agent(
            &s,
            d.path(),
            r#"echo '[{"path":"wings","to":2,"reason":"r"}]'"#,
            5,
        );
        let n = m
            .make_version(&g(&wrong), &r, &req(&a, Some("tail")), sink.clone())
            .unwrap();
        wait_for("v4", || m.making().is_none());
        assert!(
            versions::read(&a, n)
                .unwrap()
                .version
                .message
                .unwrap()
                .contains("wings is not a setting")
        );

        // timeout
        let slow = with_agent(&s, d.path(), "sleep 30", 1);
        let n = m
            .make_version(&g(&slow), &r, &req(&a, Some("tail")), sink.clone())
            .unwrap();
        assert!(m.making().is_some_and(|i| i.phase == Phase::Agent));
        wait_for("v5", || m.making().is_none());
        let v = versions::read(&a, n).unwrap().version;
        assert_eq!(
            (v.state, v.message.as_deref()),
            (VersionState::Failed, Some("Stub did not answer within 1 s"))
        );

        // missing agent command: the version waits for an agent
        let missing = Settings {
            note_agent: Some("/no/such/agent -p".into()),
            ..s.clone()
        };
        let n = m
            .make_version(&g(&missing), &r, &req(&a, Some("tail")), sink.clone())
            .unwrap();
        wait_for("v6", || m.making().is_none());
        let v = versions::read(&a, n).unwrap().version;
        assert_eq!(v.state, VersionState::WaitingForAgent);
        assert!(
            v.message
                .unwrap()
                .starts_with("Waiting for an agent to read your note: agent was not found")
        );

        // no agent set up at all
        let n = m
            .make_version(&g(&s), &r, &req(&a, Some("tail")), sink.clone())
            .unwrap();
        assert!(
            m.making().is_none(),
            "a version waiting for an agent does not hold the gate"
        );
        let v = versions::read(&a, n).unwrap().version;
        assert_eq!(v.state, VersionState::WaitingForAgent);
        assert!(v.message.unwrap().contains("no agent is set up"));

        // stop while the agent thinks
        let n = m
            .make_version(&g(&slow), &r, &req(&a, Some("tail")), sink.clone())
            .unwrap();
        wait_for("the agent to start", || {
            std::fs::read_dir(a.join(format!("takes/{n}")))
                .unwrap()
                .count()
                >= 3
        });
        m.stop(&r, None).unwrap();
        wait_for("the stop", || m.making().is_none());
        assert_eq!(state(&a, n), VersionState::Stopped);

        // a later version starts from the newest settings copy; `from` picks another
        let mut rq = req(&a, None);
        rq.from = Some(1);
        let n = m.make_version(&g(&s), &r, &rq, sink.clone()).unwrap();
        wait_for("redo", || m.making().is_none());
        let own: Value = serde_json::from_str(
            &std::fs::read_to_string(a.join(format!("takes/{n}/settings.json"))).unwrap(),
        )
        .unwrap();
        assert_eq!(own["faces"], 900);
        assert_eq!(versions::read(&a, n).unwrap().version.from, Some(1));
    }

    #[test]
    fn a_picked_texture_size_makes_the_next_version() {
        let d = tempfile::tempdir().unwrap();
        let s = checkout(d.path());
        let a = d.path().join("hen");
        std::fs::create_dir_all(&a).unwrap();
        std::fs::write(a.join("settings.json"), br#"{"faces": 900}"#).unwrap();
        let (m, r, sink) = (
            Maker::default(),
            Runner::new(),
            Arc::new(Collect::default()),
        );
        let make = |s: &Settings, rq: MakeRequest| {
            let n = m.make_version(&g(s), &r, &rq, sink.clone()).unwrap();
            wait_for("the make", || m.making().is_none());
            let own = read_obj(&a.join(format!("takes/{n}/settings.json"))).unwrap();
            (versions::read(&a, n).unwrap().version, own)
        };
        let pick = |note: Option<&str>, from: u32, px: Value| MakeRequest {
            from: Some(from),
            size: Some(px),
            ..req(&a, note)
        };
        let change = |v: &Version| {
            v.settings_change
                .iter()
                .map(|c| (c.path.clone(), c.from.clone(), c.to.clone()))
                .collect::<Vec<_>>()
        };
        let size = |from: u64, to: u64| ("size".to_string(), Value::from(from), Value::from(to));
        make(&s, req(&a, None));
        let first = snapshot(&a.join("takes/1"));

        // no note: no agent, one recorded change, from the default the base version ran with
        let (v, own) = make(&s, pick(None, 1, 1024.into()));
        assert_eq!(v.state, VersionState::Done, "{:?}", v.message);
        assert_eq!((change(&v), v.from), (vec![size(256, 1024)], Some(1)));
        assert_eq!(v.settings_change[0].reason, "Texture size picked: 1024 px");
        assert_eq!(
            (v.why.kind, v.why.text.as_str()),
            (WhyKind::Redo, "Texture size picked: 1024 px")
        );
        assert!(v.note.is_none() && v.agent.is_none());
        assert_eq!(own, serde_json::json!({"faces": 900, "size": 1024}));
        assert_eq!(
            snapshot(&a.join("takes/1")),
            first,
            "Version 1 is untouched"
        );

        // the size it already has is no change
        let (v, _) = make(&s, pick(None, 2, 1024.into()));
        assert!(v.settings_change.is_empty());
        assert_eq!(v.why.text, "Made again with the same settings");

        // not in the list: refused in words, no folder
        for px in [Value::from(300), "512".into(), 2048.into()] {
            let e = m
                .make_version(&g(&s), &r, &pick(None, 1, px), sink.clone())
                .unwrap_err();
            assert!(
                e.starts_with("Texture size must be 128, 256, 512 or 1024 px, not "),
                "{e}"
            );
        }
        assert_eq!(versions::list(&a).len(), 3);

        // with a note the agent is told, and its own size loses to the pick
        let both = with_agent(
            &s,
            d.path(),
            r#"grep -q 'texture size for the next version: 128 px' || exit 9
echo '{"settings_change":[{"path":"size","to":512,"reason":"sharper"},{"path":"faces","to":1300,"reason":"room"}]}'"#,
            5,
        );
        let (v, own) = make(&both, pick(Some("too rough"), 2, 128.into()));
        assert_eq!(v.state, VersionState::Done, "{:?}", v.message);
        assert_eq!(
            change(&v),
            [size(1024, 128), ("faces".into(), 900.into(), 1300.into())]
        );
        assert_eq!(
            (v.agent.as_deref(), v.why.text.as_str()),
            (Some("Stub"), "too rough")
        );
        assert_eq!(own, serde_json::json!({"faces": 1300, "size": 128}));

        // an agent that finds nothing else to change: the picked size is still made
        let none = with_agent(&s, d.path(), r#"echo '{"settings_change":[]}'"#, 5);
        let (v, own) = make(&none, pick(Some("sharper please"), 1, 512.into()));
        assert_eq!(v.state, VersionState::Done, "{:?}", v.message);
        assert_eq!(
            (change(&v), own["size"].as_u64()),
            (vec![size(256, 512)], Some(512))
        );
        // with no size picked, its size is used as ever, and nothing to change still fails
        let (v, own) = make(
            &with_agent(
                &s,
                d.path(),
                r#"echo '[{"path":"size","to":2048,"reason":"sharper"}]'"#,
                5,
            ),
            MakeRequest {
                from: Some(1),
                ..req(&a, Some("sharper"))
            },
        );
        assert_eq!(
            (change(&v), own["size"].as_u64()),
            (vec![size(256, 2048)], Some(2048))
        );
        assert_eq!(
            make(&none, req(&a, Some("x"))).0.state,
            VersionState::Failed
        );
        // a version at a size that cannot be picked is still made again as it is
        let (v, own) = make(
            &s,
            MakeRequest {
                from: Some(6),
                ..req(&a, None)
            },
        );
        assert_eq!(
            (v.state, own["size"].as_u64()),
            (VersionState::Done, Some(2048))
        );

        // an agent's own changes with a size: the pick wins there too
        let (v, _) = make(
            &s,
            MakeRequest {
                changes: vec![ChangeRequest {
                    path: "size".into(),
                    to: 512.into(),
                    reason: "r".into(),
                }],
                ..pick(None, 1, 128.into())
            },
        );
        assert_eq!(change(&v), [size(256, 128)]);
        // no flow.json: refused, never recorded with a null from
        std::fs::remove_file(d.path().join("repo/stages/flow.json")).unwrap();
        assert_eq!(
            m.make_version(&g(&s), &r, &pick(None, 1, 128.into()), sink.clone())
                .unwrap_err(),
            "flow.json is missing"
        );
    }

    #[test]
    fn make_field_answers() {
        let d = tempfile::tempdir().unwrap();
        let glb = d.path().join("Old Lantern (dense).glb");
        let png = d.path().join("a-ps1-style-graphics-of-a-chicken-2.PNG");
        let heic = d.path().join("lantern.heic");
        let obj = d.path().join("lantern.obj");
        for f in [&glb, &png, &heic, &obj] {
            std::fs::write(f, b"x").unwrap();
        }
        let no = |s: &str| match route(s) {
            Route::No(m) => m,
            r => panic!("{r:?}"),
        };
        assert_eq!(
            route("  a rusty   lantern "),
            Route::Words("a rusty lantern".into())
        );
        assert_eq!(
            route(&png.display().to_string()),
            Route::Picture(png.clone())
        );
        assert_eq!(route(&glb.display().to_string()), Route::Glb(glb.clone()));
        assert_eq!(
            no(&heic.display().to_string()),
            "Save it as PNG or JPEG first"
        );
        assert!(no(&obj.display().to_string()).contains(".obj"));
        assert_eq!(no("/no/such/hen.png"), "No such file: /no/such/hen.png");
        assert_eq!(
            no("~/no-such-folder-here/hen.png"),
            "No such file: ~/no-such-folder-here/hen.png"
        );
        assert!(no("  ").starts_with("Type what to make"));
        // a sentence with a slash in it is still words
        for w in [
            "/ a slash",
            "/nowhere near a barn",
            "~ish rope",
            "/very old cart",
        ] {
            assert!(matches!(route(w), Route::Words(_)), "{w}");
        }
        for (w, name) in [
            ("a tin milk churn with a dented lid", "a tin milk churn"),
            ("a gate with a", "a gate with a"),
            ("a", "a"),
        ] {
            assert_eq!(short_words(w), name);
        }
        assert!(matches!(route("a red/blue barrel"), Route::Words(_)));
        assert_eq!(asset_name("Old Lantern (dense)"), "old-lantern-dense");
        let set = d.path().join("harbour");
        std::fs::create_dir_all(set.join("old-lantern-dense")).unwrap();
        let a = new_asset_from_file(&set, &glb, true, 512).unwrap();
        assert_eq!(a.file_name().unwrap(), "old-lantern-dense-2");
        let b = new_asset_from_file(&set, &glb, false, 128).unwrap();
        let sb: Value =
            serde_json::from_str(&std::fs::read_to_string(b.join("settings.json")).unwrap())
                .unwrap();
        assert_eq!(
            (sb["delight"].as_i64(), sb["size"].as_i64()),
            (Some(0), Some(128))
        );
        assert!(a.join("source.glb").is_file());
        let st: Value =
            serde_json::from_str(&std::fs::read_to_string(a.join("settings.json")).unwrap())
                .unwrap();
        assert_eq!(
            (
                st["shape"].as_str(),
                st["paint"].as_str(),
                st["unspill"].as_i64(),
                st["delight"].as_i64()
            ),
            (Some("source.glb"), Some("source.glb"), Some(0), Some(1))
        );
        assert!(new_asset_from_file(&d.path().join("nope"), &glb, false, 512).is_err());

        // a picture: reference copied byte for byte, the first settings of 9.1
        let pic = Route::Picture(png.clone());
        let s = first_settings(&pic, false, 1418210377, 512).unwrap();
        assert_eq!(
            s,
            serde_json::json!({"_about": "Made by the Pipeline app from a-ps1-style-graphics-of-a-chicken-2.PNG",
                "generator": "trellis2", "concept": 1, "prompt": "a ps1 style graphics of a chicken 2",
                "reference": "reference.png", "seed": 1418210377, "metallic": 0, "ground": true, "photo": null,
                "unspill": 0, "match": 1, "size": 512, "delight": 0})
        );
        let a = new_asset_generated(&set, &pic, &s).unwrap();
        assert_eq!(
            a.file_name().unwrap(),
            "a-ps1-style-graphics-of-a-chicken-2"
        );
        assert_eq!(std::fs::read(a.join("reference.png")).unwrap(), b"x");
        assert_eq!(
            first_why(&pic).unwrap(),
            "First make, from a-ps1-style-graphics-of-a-chicken-2.PNG"
        );
        // words: no reference, the prompt is the words, the name their first six
        let w = Route::Words("a rusty lantern with a cracked glass door and a hook".into());
        let s = first_settings(&w, true, 7, 1024).unwrap();
        assert_eq!(
            (
                s["reference"].clone(),
                s["prompt"].as_str(),
                s["delight"].as_f64()
            ),
            (
                Value::Null,
                Some("a rusty lantern with a cracked glass door and a hook"),
                Some(0.5)
            )
        );
        let a = new_asset_generated(&set, &w, &s).unwrap();
        assert_eq!(a.file_name().unwrap(), "a-rusty-lantern-with-a-cracked");
        assert_eq!(
            std::fs::read_dir(&a).unwrap().count(),
            1,
            "only settings.json"
        );
        assert_eq!(
            first_why(&w).unwrap(),
            "First make, from words: a rusty lantern with a cracked glass door and a hook"
        );
        // a picture named only with digits gives no words
        assert_eq!(words_from_stem("IMG_0042"), Some("IMG 0042".into()));
        assert_eq!(words_from_stem("0042"), None);
        for _ in 0..100 {
            let r = random_seed();
            assert!((1..=2_147_483_647).contains(&r));
        }
    }

    #[test]
    fn changes_from_an_agent_record_the_real_from_and_who() {
        let d = tempfile::tempdir().unwrap();
        let s = checkout(d.path());
        // flow.json with the real metallic default
        let flow = d.path().join("repo/stages/flow.json");
        std::fs::write(
            &flow,
            r#"{"stem": null, "faces": 1107, "metallic": "source", "relief": 0.5}"#,
        )
        .unwrap();
        let a = d.path().join("hen");
        std::fs::create_dir_all(&a).unwrap();
        std::fs::write(a.join("settings.json"), br#"{"faces": 900}"#).unwrap();
        let (m, r, sink) = (
            Maker::default(),
            Runner::new(),
            Arc::new(Collect::default()),
        );
        m.make_version(&g(&s), &r, &req(&a, None), sink.clone())
            .unwrap();
        wait_for("v1", || m.making().is_none());
        let rq = MakeRequest {
            asset: a.display().to_string(),
            note: Some("Turn metal off: TRELLIS.2 painted it everywhere".into()),
            by: Some("Pipeline Lead".into()),
            changes: vec![ChangeRequest {
                path: "metallic".into(),
                to: 0.into(),
                reason: "nothing on a hen is metal".into(),
            }],
            ..Default::default()
        };
        let n = m.make_version(&g(&s), &r, &rq, sink.clone()).unwrap();
        wait_for("v2", || m.making().is_none());
        let v = versions::read(&a, n).unwrap().version;
        assert_eq!(v.state, VersionState::Done, "{:?}", v.message);
        assert_eq!(v.why.by, "Pipeline Lead");
        assert_eq!(v.why.kind, WhyKind::Note);
        assert_eq!(
            v.why.text,
            "Turn metal off: TRELLIS.2 painted it everywhere"
        );
        assert_eq!(v.settings_change.len(), 1);
        assert_eq!(v.settings_change[0].from, Value::from("source"));
        assert_eq!(v.settings_change[0].to, Value::from(0));
        assert!(v.agent.is_none(), "no note agent ran");
        assert!(!a.join(format!("takes/{n}/agent-prompt.txt")).exists());
        let own: Value = serde_json::from_str(
            &std::fs::read_to_string(a.join(format!("takes/{n}/settings.json"))).unwrap(),
        )
        .unwrap();
        assert_eq!(
            (own["metallic"].clone(), own["faces"].clone()),
            (Value::from(0), Value::from(900))
        );
        // the base version's folder is handed to make-asset for reuse
        let log = std::fs::read_to_string(a.join(format!("takes/{n}/run.log"))).unwrap();
        assert!(
            log.contains(&format!(
                "reuse={}",
                a.canonicalize().unwrap().join("takes/1").display()
            )),
            "{log}"
        );
        // a change the settings do not have is refused, nothing made
        let before = versions::list(&a).len();
        let bad = MakeRequest {
            changes: vec![ChangeRequest {
                path: "wings".into(),
                to: 2.into(),
                reason: "r".into(),
            }],
            ..rq.clone()
        };
        assert!(
            m.make_version(&g(&s), &r, &bad, sink.clone())
                .unwrap_err()
                .contains("wings is not a setting")
        );
        assert_eq!(versions::list(&a).len(), before);
        // no flow.json: refused, never recorded with a null from
        std::fs::remove_file(&flow).unwrap();
        assert_eq!(
            m.make_version(&g(&s), &r, &rq, sink.clone()).unwrap_err(),
            "flow.json is missing"
        );
        assert_eq!(versions::list(&a).len(), before);
        // without changes, a plain redo by an agent is that agent's
        let n = m
            .make_version(
                &g(&s),
                &r,
                &MakeRequest {
                    by: Some("Pipeline Lead".into()),
                    ..req(&a, None)
                },
                sink.clone(),
            )
            .unwrap();
        wait_for("v3", || m.making().is_none());
        let v = versions::read(&a, n).unwrap().version;
        assert_eq!(
            (v.why.kind, v.why.by.as_str()),
            (WhyKind::Redo, "Pipeline Lead")
        );
    }

    #[test]
    fn the_gate_refuses_before_any_folder() {
        let w = crate::gate::tests::World::new();
        let d = w.dir.path();
        // the fake make-asset goes into World's checkout (both are <dir>/repo), beside its registry and licences
        let s = checkout(d);
        assert_eq!(s.pipeline, w.settings.pipeline);
        let a = d.join("hen");
        std::fs::create_dir_all(&a).unwrap();
        std::fs::write(
            a.join("settings.json"),
            br#"{"generator": "trellis2", "prompt": "a hen", "reference": null, "seed": 9}"#,
        )
        .unwrap();
        let gate = Gate::new(&s, &w.settings_path);
        let (m, r, sink) = (
            Maker::default(),
            Runner::new(),
            Arc::new(Collect::default()),
        );
        let e = m
            .make_version(&gate, &r, &req(&a, None), sink.clone())
            .unwrap_err();
        assert_eq!(
            e,
            "Accept the model licences first: TRELLIS.2, DINOv3, BiRefNet, Qwen-Image-2512"
        );
        assert!(
            !a.join("takes").exists(),
            "a refused make leaves nothing behind"
        );
        // a bad seed
        std::fs::write(
            a.join("settings.json"),
            br#"{"generator": "trellis2", "seed": 0}"#,
        )
        .unwrap();
        assert!(
            m.make_version(&gate, &r, &req(&a, None), sink.clone())
                .unwrap_err()
                .starts_with("seed must be")
        );
        // a bad shape_seed, in the settings or from an agent's change, is refused the same way
        std::fs::write(
            a.join("settings.json"),
            br#"{"generator": "trellis2", "seed": 9, "shape_seed": 0}"#,
        )
        .unwrap();
        assert!(
            m.make_version(&gate, &r, &req(&a, None), sink.clone())
                .unwrap_err()
                .starts_with("shape_seed must be")
        );
        std::fs::write(
            a.join("settings.json"),
            br#"{"generator": "trellis2", "seed": 9, "shape_seed": null}"#,
        )
        .unwrap();
        let bad = MakeRequest {
            changes: vec![ChangeRequest {
                path: "shape_seed".into(),
                to: 2147483648u64.into(),
                reason: "r".into(),
            }],
            ..req(&a, None)
        };
        assert!(
            m.make_version(&gate, &r, &bad, sink.clone())
                .unwrap_err()
                .starts_with("shape_seed must be")
        );
        assert!(!a.join("takes").exists());
        // all accepted and installed, tools set up: the make runs, with the model folders in its environment
        w.accept(&["trellis2", "dinov3", "birefnet", "qwen-image-2512"]);
        w.install(&["trellis2", "dinov3", "birefnet", "qwen-image-2512"]);
        let (cli, py) = (d.join("trellis-cli"), d.join("concept-python"));
        std::fs::write(&cli, "").unwrap();
        std::fs::write(&py, "").unwrap();
        std::fs::write(
            a.join("settings.json"),
            br#"{"generator": "trellis2", "reference": null, "seed": 9}"#,
        )
        .unwrap();
        let gate = Gate::new(
            &Settings {
                trellis_cli: Some(cli.display().to_string()),
                concept_py: Some(py.display().to_string()),
                model_lock: Some("/tmp/x.lock".into()),
                ..s.clone()
            },
            &w.settings_path,
        );
        let n = m
            .make_version(&gate, &r, &req(&a, None), sink.clone())
            .unwrap();
        wait_for("the make", || m.making().is_none());
        let log = std::fs::read_to_string(a.join(format!("takes/{n}/run.log"))).unwrap();
        assert!(
            log.contains(&format!(
                "TRELLIS_MODELS={}",
                d.join("models/trellis-gguf").display()
            )),
            "{log}"
        );
        assert!(log.contains(&format!(
            "QWEN_IMAGE={}",
            d.join("models/qwen-image-2512").display()
        )));
        assert!(log.contains("PIPELINE_MODEL_LOCK=/tmp/x.lock"));
        assert!(log.contains(&format!("TRELLIS_CLI={}", cli.display())));
    }
}
