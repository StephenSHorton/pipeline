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
use crate::flow;
use crate::runner::{RunEvent, Runner, Sink};
use crate::settings::Settings;
use crate::show::ShowRequest;
use crate::state::merged_settings_from;
use crate::versions::{
    self, Checks, Pin, Version, VersionEntry, VersionEvent, VersionState, Why, WhyKind,
};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicI32, Ordering};
use std::sync::{Arc, Mutex};

/// What `make_version` takes.
#[derive(Debug, Clone, Default, Deserialize)]
#[serde(default)]
pub struct MakeRequest {
    /// The asset folder.
    pub asset: String,
    /// What's still wrong, in Stephen's words. Null or empty: make again with the same settings.
    pub note: Option<String>,
    pub pins: Vec<Pin>,
    /// Start from this version's settings (default: the newest version that has a settings copy).
    pub from: Option<u32>,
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
}

struct Making {
    info: MakingInfo,
    asset: PathBuf,
    agent_pid: Arc<AtomicI32>,
    stop: Arc<AtomicBool>,
}

/// What `start_make_from_file` answers: a make started, or a plain no.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct MakeFromFile {
    pub ok: bool,
    pub message: Option<String>,
    pub asset: Option<String>,
    pub n: Option<u32>,
}

pub const NO_GENERATOR: &str = "No generator is set up yet";

/// The make gate and what a make needs, cloned into the threads a make runs on.
#[derive(Clone, Default)]
pub struct Maker {
    making: Arc<Mutex<Option<Making>>>,
}

fn name_of(p: &Path) -> String {
    p.file_name()
        .map(|n| n.to_string_lossy().into_owned())
        .unwrap_or_default()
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

/// Change a version's version.json and tell the sink. A version that cannot be read is left alone.
fn update(asset: &Path, n: u32, sink: &dyn Sink, f: impl FnOnce(&mut Version)) {
    let Ok(mut e) = versions::read(asset, n) else {
        return;
    };
    f(&mut e.version);
    if let Err(err) = versions::write(asset, &e.version) {
        eprintln!("version.json: {err}");
    }
    sink.version(VersionEvent {
        asset: asset.display().to_string(),
        name: name_of(asset),
        n,
        state: e.version.state,
        message: e.version.message.clone(),
    });
}

impl Maker {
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
        runner
            .running()
            .map(|_| "One make at a time: a stage run is going; stop it or wait".to_string())
    }

    /// Refuse now if a make is running (before any folder is made).
    pub fn check_free(&self, runner: &Runner) -> crate::Result<()> {
        match self.busy(&self.making.lock().unwrap(), runner) {
            Some(m) => Err(m),
            None => Ok(()),
        }
    }

    /// Start a make: a new version folder, then the agent (with a note) or the run. Returns the version's number
    /// at once; what follows comes as events.
    pub fn make_version(
        &self,
        settings: &Settings,
        runner: &Runner,
        req: &MakeRequest,
        sink: Arc<dyn Sink>,
    ) -> crate::Result<u32> {
        let asset = PathBuf::from(&req.asset);
        if !asset.is_dir() {
            return Err(format!("no such asset folder: {}", req.asset));
        }
        let asset = asset.canonicalize().unwrap_or(asset);
        let name = name_of(&asset);
        let make_asset = settings
            .make_asset()
            .ok_or("set the Pipeline checkout in Settings: no bin/make-asset found")?;
        if !make_asset.is_file() {
            return Err(format!("no make-asset at {}", make_asset.display()));
        }
        let note = req
            .note
            .as_deref()
            .map(str::trim)
            .filter(|n| !n.is_empty())
            .map(str::to_string);
        let flow_json = settings.flow_json();

        let mut g = self.making.lock().unwrap();
        if let Some(m) = self.busy(&g, runner) {
            return Err(m);
        }
        versions::migrate_legacy(&asset)?;
        let all = versions::list(&asset);
        let base: Option<VersionEntry> = match req.from {
            Some(f) => Some(versions::read(&asset, f)?),
            None => all
                .iter()
                .rev()
                .find(|e| asset.join(&e.dir).join("settings.json").is_file())
                .cloned(),
        };
        let base_file = match &base {
            Some(e) => versions::settings_file(&asset, e),
            None => asset.join("settings.json"),
        };
        let own = read_obj(&base_file)?;
        let n = versions::next_n(&asset);
        let dir = versions::dir_of(&asset, n);
        std::fs::create_dir_all(versions::takes(&asset))
            .map_err(|e| format!("{}: {e}", asset.display()))?;
        // create_dir, not create_dir_all: an existing folder is never written into
        std::fs::create_dir(&dir).map_err(|e| format!("{}: {e}", dir.display()))?;
        let fresh = |r: crate::Result<()>| {
            if r.is_err() {
                let _ = std::fs::remove_dir_all(&dir);
            }
            r
        };
        fresh(versions::write_json(&dir.join("settings.json"), &own))?;
        let (merged, _, _) = merged_settings_from(&dir.join("settings.json"), flow_json.as_deref());
        let why = match &note {
            Some(t) => Why {
                kind: WhyKind::Note,
                text: t.clone(),
                by: "you".into(),
            },
            None if all.is_empty() => Why {
                kind: WhyKind::First,
                text: format!(
                    "First make, from {}",
                    merged["shape"].as_str().unwrap_or("the source model")
                ),
                by: "you".into(),
            },
            None => Why {
                kind: WhyKind::Redo,
                text: "Made again with the same settings".into(),
                by: "you".into(),
            },
        };
        let v = Version {
            n,
            made: None,
            state: if note.is_some() {
                VersionState::WaitingForAgent
            } else {
                VersionState::Running
            },
            why,
            note: note.clone(),
            pins: req.pins.clone(),
            settings_change: vec![],
            accepted: false,
            checks: None,
            engine_files_at: None,
            message: None,
            agent: None,
            from: base.as_ref().map(|e| e.version.n),
            started: Some(versions::now()),
        };
        fresh(versions::write(&asset, &v))?;
        let stop = Arc::new(AtomicBool::new(false));
        let agent_pid = Arc::new(AtomicI32::new(0));
        *g = Some(Making {
            info: MakingInfo {
                asset: asset.display().to_string(),
                name: name.clone(),
                n,
                phase: if note.is_some() {
                    Phase::Agent
                } else {
                    Phase::Run
                },
                run: None,
                step: None,
                started: v.started.clone().unwrap_or_default(),
            },
            asset: asset.clone(),
            agent_pid: agent_pid.clone(),
            stop: stop.clone(),
        });
        drop(g);
        update(&asset, n, sink.as_ref(), |_| {});

        let Some(note) = note else {
            self.start_run(settings, runner, &asset, n, sink)?;
            return Ok(n);
        };
        let Some(cfg) = agent::resolve(settings) else {
            update(&asset, n, sink.as_ref(), |v| {
                v.message = Some(
                    "Waiting for an agent to read your note: no agent is set up (Settings, note_agent)".into(),
                )
            });
            self.release(&asset, n);
            return Ok(n);
        };
        let prompt = agent::prompt(
            &name,
            &note,
            &req.pins,
            &own,
            &merged,
            flow_json
                .as_deref()
                .and_then(|f| std::fs::read_to_string(f).ok())
                .and_then(|t| serde_json::from_str::<Value>(&t).ok())
                .as_ref(),
        );
        let (me, settings, runner) = (self.clone(), settings.clone(), runner.clone());
        std::thread::spawn(move || {
            me.read_note(
                &cfg, &prompt, &own, &merged, &settings, &runner, &asset, n, &agent_pid, &stop,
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
        own: &Value,
        merged: &Value,
        settings: &Settings,
        runner: &Runner,
        asset: &Path,
        n: u32,
        pid: &AtomicI32,
        stop: &Arc<AtomicBool>,
        sink: Arc<dyn Sink>,
    ) {
        let dir = versions::dir_of(asset, n);
        let _ = std::fs::write(dir.join("agent-prompt.txt"), prompt);
        let outcome = agent::call(cfg, prompt, &dir, pid, stop);
        let answered = matches!(outcome, Outcome::Answer(_));
        let fail = |state: VersionState, msg: String| {
            update(asset, n, sink.as_ref(), |v| {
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
                    "Stopped before the agent answered".into(),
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
        if answer.changes.is_empty() {
            return fail(
                VersionState::Failed,
                answer.message.unwrap_or_else(|| {
                    format!("{} found no setting to change for this note", cfg.name)
                }),
            );
        }
        let new_own = agent::apply(own, merged, &answer.changes);
        if let Err(e) = versions::write_json(&dir.join("settings.json"), &new_own) {
            return fail(VersionState::Failed, e);
        }
        if stop.load(Ordering::SeqCst) {
            return fail(
                VersionState::Stopped,
                "Stopped before the run started".into(),
            );
        }
        update(asset, n, sink.as_ref(), |v| {
            v.settings_change = answer.changes.clone();
            v.agent = Some(cfg.name.clone());
            // message is only why a version waits, failed or stopped; with changes, their reasons say why, and the
            // agent's free text ("ok") stays in agent-answer.txt.
            v.message = None;
            v.state = VersionState::Running;
        });
        if let Some(m) = self.making.lock().unwrap().as_mut() {
            m.info.phase = Phase::Run;
        }
        if let Err(e) = self.start_run(settings, runner, asset, n, sink.clone()) {
            eprintln!("make {n}: {e}");
        }
    }

    /// Start the flow for version `n`. On a failure to start, the version fails and the gate opens.
    fn start_run(
        &self,
        settings: &Settings,
        runner: &Runner,
        asset: &Path,
        n: u32,
        sink: Arc<dyn Sink>,
    ) -> crate::Result<u64> {
        let dir = versions::dir_of(asset, n);
        let make_asset = settings.make_asset().unwrap_or_default();
        let spec = flow::make_version_command(
            &settings.python(),
            &make_asset,
            asset,
            &dir,
            &dir.join("settings.json"),
            &settings.tool_env(),
        );
        let vs = Arc::new(VersionSink {
            inner: sink.clone(),
            maker: self.clone(),
            asset: asset.to_path_buf(),
            n,
            log: Mutex::new(std::fs::File::create(dir.join("run.log")).ok()),
            checks: Mutex::new(Checks::default()),
            first_fail: Mutex::new(None),
            last_err: Mutex::new(None),
        });
        match runner.start(vec![spec], settings.pipeline_root(), vs) {
            Ok(run) => {
                if let Some(m) = self.making.lock().unwrap().as_mut()
                    && m.asset == asset
                    && m.info.n == n
                {
                    m.info.run = Some(run);
                }
                Ok(run)
            }
            Err(e) => {
                update(asset, n, sink.as_ref(), |v| {
                    v.state = VersionState::Failed;
                    v.message = Some(e.clone());
                });
                self.release(asset, n);
                Err(e)
            }
        }
    }

    /// Stop the make going on: the agent's process group, or the run's.
    pub fn stop(&self, runner: &Runner) -> crate::Result<()> {
        let g = self.making.lock().unwrap();
        let m = g.as_ref().ok_or("No make is running")?;
        m.stop.store(true, Ordering::SeqCst);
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

/// Passes run events on, tagged with the version, while keeping its run log, counting its checks and writing
/// version.json when the run ends.
struct VersionSink {
    inner: Arc<dyn Sink>,
    maker: Maker,
    asset: PathBuf,
    n: u32,
    log: Mutex<Option<std::fs::File>>,
    checks: Mutex<Checks>,
    /// The first failed check, else the last line on stderr: the plain reason a run failed.
    first_fail: Mutex<Option<String>>,
    last_err: Mutex<Option<String>>,
}

impl Sink for VersionSink {
    fn emit(&self, ev: RunEvent) {
        let ev = ev.with_version(self.n);
        match &ev {
            RunEvent::Log { line, stream, .. } => {
                if let Some(f) = self.log.lock().unwrap().as_mut() {
                    let _ = writeln!(f, "{line}");
                }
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
            }
            RunEvent::Progress { step, .. } => {
                if let Some(m) = self.maker.making.lock().unwrap().as_mut()
                    && m.asset == self.asset
                    && m.info.n == self.n
                {
                    m.info.step = Some(step.clone());
                }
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
                update(&self.asset, self.n, self.inner.as_ref(), |v| {
                    v.state = if *ok {
                        VersionState::Done
                    } else if *cancelled {
                        VersionState::Stopped
                    } else {
                        VersionState::Failed
                    };
                    v.made = ok.then(versions::now);
                    v.checks = Some(checks);
                    v.engine_files_at = (*ok && engine.is_dir()).then(versions::now);
                    v.message = if *cancelled {
                        Some("Stopped".into())
                    } else if *ok {
                        None
                    } else {
                        why.or_else(|| error.clone())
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

/// Is this file a picture (which needs a generator)?
fn is_picture(ext: &str) -> bool {
    matches!(
        ext,
        "png" | "jpg" | "jpeg" | "webp" | "heic" | "gif" | "bmp" | "tif" | "tiff" | "avif"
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

/// What the Make field does with what was dropped or typed (D20's limit: only a dense model file starts a make).
/// `Ok(None)`: a .glb to make from. `Ok(Some(answer))`: a plain no.
pub fn classify(input: &str) -> Option<MakeFromFile> {
    let no = |m: &str| {
        Some(MakeFromFile {
            ok: false,
            message: Some(m.to_string()),
            asset: None,
            n: None,
        })
    };
    let p = Path::new(input.trim());
    if input.trim().is_empty() || !p.is_file() {
        return no(NO_GENERATOR); // words, or a path that is not a file
    }
    let ext = p
        .extension()
        .map(|e| e.to_string_lossy().to_lowercase())
        .unwrap_or_default();
    match ext.as_str() {
        "glb" => None,
        e if is_picture(e) => no(NO_GENERATOR),
        "gltf" => no("Pipeline makes from .glb files: save this model as .glb"),
        e => no(&format!(
            "Pipeline can't make from a .{e} file: drop a dense .glb model, a picture or words"
        )),
    }
}

/// Make a new asset folder in `set` for a dense .glb: the file copied in as source.glb, settings that use it as
/// both shape and paint, no photo (so no unspill), then its first version.
/// `delight`: write "delight": 1 into the new asset's settings (D21: on for dropped models when the Marigold
/// weights are set up and the app setting allows it).
pub fn new_asset_from_file(set: &Path, file: &Path, delight: bool) -> crate::Result<PathBuf> {
    if !set.is_dir() {
        return Err(format!("no such set folder: {}", set.display()));
    }
    let base = asset_name(&file.file_stem().unwrap_or_default().to_string_lossy());
    let mut name = base.clone();
    let mut i = 2;
    while set.join(&name).exists() {
        name = format!("{base}-{i}");
        i += 1;
    }
    let a = set.join(&name);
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
            r#"{"stem": null, "shape": "shape.glb", "_shape_note": "dense", "faces": 1107, "_faces_note": "budget",
                "export_settings": {"roblox": {}}}"#,
        )
        .unwrap();
        std::fs::write(
            repo.join("bin/make-asset"),
            r#"#!/bin/sh
asset=$1; shift
while [ $# -gt 0 ]; do case $1 in --out) out=$2; shift;; --settings) set=$2; shift;; esac; shift; done
echo "args out=$out settings=$set"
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
            .make_version(&s, &r, &req(&a, None), sink.clone())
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
            .make_version(&s, &r, &req(&a, None), sink.clone())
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
        assert!(m.stop(&r).unwrap_err().contains("No make"));
        assert_eq!(
            m.make_version(&s, &r, &req(&a, None), sink.clone())
                .unwrap(),
            1
        );
        assert_eq!(
            versions::read(&a, 1).unwrap().version.why.kind,
            WhyKind::First
        );
        let e = m
            .make_version(&s, &r, &req(&b, None), sink.clone())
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
        m.stop(&r).unwrap();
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
        m.make_version(&s, &r, &req(&a, None), sink).unwrap();
        wait_for("the make", || m.making().is_none());
        let v = versions::read(&a, 1).unwrap().version;
        assert_eq!(v.state, VersionState::Failed);
        assert_eq!(v.checks.unwrap().fail, 1);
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
        m.make_version(&s, &r, &req(&a, None), sink.clone())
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
        let n = m.make_version(&good, &r, &rq, sink.clone()).unwrap();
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
            .make_version(&bad, &r, &req(&a, Some("tail")), sink.clone())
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
            .make_version(&wrong, &r, &req(&a, Some("tail")), sink.clone())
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
            .make_version(&slow, &r, &req(&a, Some("tail")), sink.clone())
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
            .make_version(&missing, &r, &req(&a, Some("tail")), sink.clone())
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
            .make_version(&s, &r, &req(&a, Some("tail")), sink.clone())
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
            .make_version(&slow, &r, &req(&a, Some("tail")), sink.clone())
            .unwrap();
        wait_for("the agent to start", || {
            std::fs::read_dir(a.join(format!("takes/{n}")))
                .unwrap()
                .count()
                >= 3
        });
        m.stop(&r).unwrap();
        wait_for("the stop", || m.making().is_none());
        assert_eq!(state(&a, n), VersionState::Stopped);

        // a later version starts from the newest settings copy; `from` picks another
        let mut rq = req(&a, None);
        rq.from = Some(1);
        let n = m.make_version(&s, &r, &rq, sink.clone()).unwrap();
        wait_for("redo", || m.making().is_none());
        let own: Value = serde_json::from_str(
            &std::fs::read_to_string(a.join(format!("takes/{n}/settings.json"))).unwrap(),
        )
        .unwrap();
        assert_eq!(own["faces"], 900);
        assert_eq!(versions::read(&a, n).unwrap().version.from, Some(1));
    }

    #[test]
    fn make_field_answers() {
        let d = tempfile::tempdir().unwrap();
        let glb = d.path().join("Old Lantern (dense).glb");
        let png = d.path().join("lantern.png");
        let obj = d.path().join("lantern.obj");
        for f in [&glb, &png, &obj] {
            std::fs::write(f, b"x").unwrap();
        }
        let msg = |s: &str| classify(s).and_then(|m| m.message);
        assert_eq!(msg("a rusty lantern").as_deref(), Some(NO_GENERATOR));
        assert_eq!(
            msg(&png.display().to_string()).as_deref(),
            Some(NO_GENERATOR)
        );
        assert!(msg(&obj.display().to_string()).unwrap().contains(".obj"));
        assert!(classify(&glb.display().to_string()).is_none());
        assert_eq!(asset_name("Old Lantern (dense)"), "old-lantern-dense");
        let set = d.path().join("harbour");
        std::fs::create_dir_all(set.join("old-lantern-dense")).unwrap();
        let a = new_asset_from_file(&set, &glb, true).unwrap();
        assert_eq!(a.file_name().unwrap(), "old-lantern-dense-2");
        let b = new_asset_from_file(&set, &glb, false).unwrap();
        let sb: Value =
            serde_json::from_str(&std::fs::read_to_string(b.join("settings.json")).unwrap()).unwrap();
        assert_eq!(sb["delight"].as_i64(), Some(0));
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
        assert!(new_asset_from_file(&d.path().join("nope"), &glb, false).is_err());
    }
}
