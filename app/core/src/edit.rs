//! Edit sessions (D33): an AI opens a finished version, changes it through the edit commands, and saves the result as
//! the asset's next version. The core keeps the session (its folder, snapshots after each change, undo, checkpoints, the
//! log) and saves it; the Python edit worker holds the model. How the two talk is docs/edit-worker.md.
//!
//! ```text
//! <asset>/edits/<id>/
//!     session.json   who opened it, from which version, the snapshot history and checkpoints
//!     edit.json      every call and its answer
//!     model/         the worker's live model
//!     snaps/<k>/     model/ after change k (0: as opened)
//!     pictures/      what look and frames drew
//!     worker.log     the worker's stderr
//! ```
//!
//! A session survives the app closing: `edit_list` finds it in the known sets' assets, and the next call starts a worker on
//! its newest snapshot. Nothing is saved without `edit_save`; nothing overwrites a version.
use crate::api::{self, Ctx, Refusal};
use crate::service::Service;
use crate::state;
use crate::versions::{self, Checks, Version, VersionState, Why, WhyKind};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::{BTreeMap, HashMap, HashSet, VecDeque};
use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::atomic::{AtomicU32, Ordering};
use std::sync::mpsc::{Receiver, RecvTimeoutError, channel};
use std::sync::{Arc, Mutex, TryLockError};
use std::time::Duration;

/// The protocol version this core speaks (docs/edit-worker.md).
pub const PROTOCOL: u64 = 1;

/// Sent on the `edit-event` channel whenever a session opens, changes, saves or closes.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct EditEvent {
    pub asset: String,
    pub name: String,
    pub session: String,
    pub from: u32,
    pub by: String,
    /// `open`, `changed`, `looked`, `saved` or `closed`.
    pub state: &'static str,
    /// The last action in plain words ("cut lower_jaw free; 0 open edges").
    pub last: Option<String>,
    /// The newest picture, relative to the asset folder.
    pub picture: Option<String>,
    /// The version it was saved as.
    pub n: Option<u32>,
}

/// `session.json`. `id`, `asset` and `name` are written for people reading the file, but never trusted when it is
/// read back: they come from where the folder is (`<asset>/edits/<id>/`), so a set copied with a session open saves
/// into the copy, and a hand-written file cannot point a save anywhere else (D39).
#[derive(Debug, Clone, Serialize, Deserialize)]
struct Meta {
    id: String,
    asset: String,
    name: String,
    stem: String,
    from: u32,
    by: String,
    opened: String,
    /// The snapshots, oldest first; the last is the model now.
    history: Vec<u32>,
    tags: BTreeMap<String, u32>,
    next_k: u32,
    seq: u32,
    kind: Option<String>,
    budget: u64,
    size: Option<u64>,
    summary: Value,
    last: Option<String>,
    last_look: Option<String>,
    last_frames: Option<String>,
    /// The newest picture of a look or frames call (its first view), for the app's session row.
    #[serde(default)]
    picture: Option<String>,
    /// Where the kind came from ("set", "from the words \"dog\"", ...), as the worker resolved it.
    #[serde(default)]
    kind_from: Option<String>,
}

/// A running worker process.
struct Worker {
    child: Child,
    stdin: ChildStdin,
    lines: Receiver<Option<String>>,
    next: u64,
    commands: HashSet<String>,
    tail: Arc<Mutex<VecDeque<String>>>,
}

impl Drop for Worker {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

struct Session {
    dir: PathBuf,
    meta: Meta,
    worker: Option<Worker>,
    /// The running worker's pid (0: none), readable without the session's lock, so Stop can end a long look at once.
    pid: Arc<AtomicU32>,
}

/// One session this app holds: its folder and its pid are readable while a long call holds the session.
#[derive(Clone)]
struct Held {
    dir: PathBuf,
    pid: Arc<AtomicU32>,
    s: Arc<Mutex<Session>>,
}

/// The open sessions this app holds, and the worker command (tests give their own).
#[derive(Default)]
pub struct Edits {
    open: Mutex<HashMap<String, Held>>,
    worker: Mutex<Option<Vec<String>>>,
}

impl Edits {
    /// Use this command for the worker in place of `<py> -u <checkout>/stages/edit/worker.py` (tests).
    pub fn set_worker(&self, cmd: Vec<String>) {
        *self.worker.lock().unwrap() = Some(cmd);
    }

    /// The app is closing: every worker is stopped; the sessions stay on disk.
    pub fn close(&self) {
        let all: Vec<_> = self.open.lock().unwrap().drain().map(|(_, h)| h).collect();
        for h in all {
            kill(&h.pid);
            if let Ok(mut s) = h.s.lock() {
                quit(&mut s);
            }
        }
    }
}

/// What went wrong in one exchange with the worker.
enum Trouble {
    Refused(Refusal),
    Died(String),
}

fn timeout_of(cmd: &str) -> Duration {
    Duration::from_secs(match cmd {
        // a select may draw a lasso's view (D50); pick draws one view
        "look" | "frames" | "select" | "pick" => 120,
        // our pick (D49): the footprints loop over triangles in Python; a subdivided model of 90,000 takes tens of seconds
        "paint" | "recolour" | "metal" | "weather" => 180,
        // stiff (D70) paints its new ends; joint_sweep holds every part against every other at each step: 13 joints of a 4,100
        // triangle golem took about a minute on a busy Mac; check_motion does so for a clip's frames
        // make_move (D84): 1 to 7 s, and up to 37 s for a jump on an odd skeleton when the Mac was very busy
        "stiff" | "check_motion" | "make_move" => 180,
        "joint_sweep" => 600,
        "open" | "save" | "load" | "subdivide" => 180,
        // folding a large mesh down runs in Python: 149 s for 90,000 triangles to 2,000 on this Mac (2026-12-18)
        "reduce" => 600,
        // the muscle under the leg tops (D60, D62): about a minute of processor time for 1,100 triangles. Near 4,000, the most it is
        // made for (MOST in muscle.py), the longest way through took 290 to 730 s of processor time, 170 to 980 s by the clock on a
        // Mac kept busy by others
        "skin_auto" => 1200,
        // the anatomy (D61), by the clock on a very busy Mac: 90 to 160 s for 1,100 triangles of skin, 430 s near 4,000, the most it
        // is made for, and 540 s with a clip hardly a part can follow, where it stops looking (MOST and LOOKS in inside_anatomy.py)
        "inside_make" => 900,
        _ => 60,
    })
}

fn tail_text(tail: &Arc<Mutex<VecDeque<String>>>) -> String {
    let t = tail.lock().unwrap();
    t.back()
        .cloned()
        .unwrap_or_else(|| "it said nothing".into())
}

impl Worker {
    fn start(
        cmd: &[String],
        cwd: Option<&Path>,
        env: &[(String, String)],
        dir: &Path,
    ) -> Result<Worker, String> {
        let (prog, rest) = cmd.split_first().ok_or("no edit worker command")?;
        let mut c = Command::new(prog);
        c.args(rest)
            .arg("--session")
            .arg(dir)
            .env("PYTHONUNBUFFERED", "1")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        for (k, v) in env {
            c.env(k, v);
        }
        if let Some(d) = cwd {
            c.current_dir(d);
        }
        let mut child = c
            .spawn()
            .map_err(|e| format!("the edit worker could not start ({prog}): {e}"))?;
        let stdin = child.stdin.take().unwrap();
        let out = child.stdout.take().unwrap();
        let err = child.stderr.take().unwrap();
        let (tx, lines) = channel();
        std::thread::spawn(move || {
            for l in BufReader::new(out).lines() {
                match l {
                    Ok(l) => {
                        if tx.send(Some(l)).is_err() {
                            return;
                        }
                    }
                    Err(_) => break,
                }
            }
            let _ = tx.send(None);
        });
        let tail: Arc<Mutex<VecDeque<String>>> = Arc::default();
        let (t, log) = (tail.clone(), dir.join("worker.log"));
        std::thread::spawn(move || {
            let mut f = std::fs::OpenOptions::new()
                .create(true)
                .append(true)
                .open(log)
                .ok();
            for l in BufReader::new(err).lines().map_while(Result::ok) {
                if let Some(f) = f.as_mut() {
                    let _ = writeln!(f, "{l}");
                }
                let mut q = t.lock().unwrap();
                if !l.trim().is_empty() {
                    q.push_back(l);
                }
                if q.len() > 20 {
                    q.pop_front();
                }
            }
        });
        let mut w = Worker {
            child,
            stdin,
            lines,
            next: 1,
            commands: HashSet::new(),
            tail,
        };
        let hello = match w.lines.recv_timeout(Duration::from_secs(30)) {
            Ok(Some(l)) => serde_json::from_str::<Value>(&l).ok(),
            Ok(None) | Err(_) => None,
        };
        let Some(hello) = hello.filter(|h| h["hello"] == "pipeline-edit-worker") else {
            return Err(format!(
                "the edit worker did not start: {}",
                tail_text(&w.tail)
            ));
        };
        if hello["protocol"].as_u64() != Some(PROTOCOL) {
            return Err(format!(
                "the edit worker speaks protocol {}, this app {PROTOCOL}: the checkout and the app do not match",
                hello["protocol"]
            ));
        }
        w.commands = hello["commands"]
            .as_array()
            .map(|a| {
                a.iter()
                    .filter_map(|x| x.as_str().map(str::to_string))
                    .collect()
            })
            .unwrap_or_default();
        Ok(w)
    }

    /// One request, one answer: `(result, changed)`.
    fn ask(&mut self, cmd: &str, args: &Value) -> Result<(Value, bool), Trouble> {
        let id = self.next;
        self.next += 1;
        let line = json!({"id": id, "cmd": cmd, "args": args}).to_string();
        let died = |w: &Worker, what: &str| {
            Trouble::Died(format!(
                "the edit worker {what}: {}; the session is as it was after the last change",
                tail_text(&w.tail)
            ))
        };
        if writeln!(self.stdin, "{line}")
            .and_then(|()| self.stdin.flush())
            .is_err()
        {
            return Err(died(self, "stopped"));
        }
        let answer = match self.lines.recv_timeout(timeout_of(cmd)) {
            Ok(Some(l)) => l,
            Ok(None) | Err(RecvTimeoutError::Disconnected) => {
                // give stderr a moment to arrive, for the message
                std::thread::sleep(Duration::from_millis(50));
                return Err(died(self, "stopped"));
            }
            Err(RecvTimeoutError::Timeout) => {
                return Err(died(
                    self,
                    &format!("did not answer {cmd} in {} s", timeout_of(cmd).as_secs()),
                ));
            }
        };
        let Ok(v) = serde_json::from_str::<Value>(&answer) else {
            return Err(died(self, "answered something that is not the protocol"));
        };
        if v["id"].as_u64() != Some(id) {
            return Err(died(self, "answered something that is not the protocol"));
        }
        if v["ok"] == true {
            Ok((v["result"].clone(), v["changed"] == true))
        } else {
            let valid = v["valid"]
                .as_array()
                .map(|a| {
                    a.iter()
                        .map(|x| {
                            x.as_str()
                                .map(str::to_string)
                                .unwrap_or_else(|| x.to_string())
                        })
                        .collect()
                })
                .unwrap_or_default();
            Err(Trouble::Refused(Refusal::with(
                v["error"]
                    .as_str()
                    .unwrap_or("the edit worker refused it")
                    .to_string(),
                valid,
            )))
        }
    }
}

/// End a running worker by its pid (its Child is not reaped until dropped, so the pid is still its own).
fn kill(pid: &AtomicU32) {
    let p = pid.load(Ordering::SeqCst);
    if p != 0 {
        // SAFETY: kill(2) with a pid this process spawned and has not yet waited for
        unsafe {
            libc::kill(p as libc::pid_t, libc::SIGKILL);
        }
    }
}

fn quit(s: &mut Session) {
    s.pid.store(0, Ordering::SeqCst);
    if let Some(mut w) = s.worker.take() {
        let _ = w.ask("quit", &json!({}));
        drop(w.stdin.flush());
        let t = std::time::Instant::now();
        while t.elapsed() < Duration::from_secs(3) {
            if let Ok(Some(_)) = w.child.try_wait() {
                break;
            }
            std::thread::sleep(Duration::from_millis(20));
        }
    }
}

// ---- files ----

fn copy_dir(from: &Path, to: &Path) -> std::io::Result<()> {
    std::fs::create_dir_all(to)?;
    for e in std::fs::read_dir(from)? {
        let e = e?;
        let (src, dst) = (e.path(), to.join(e.file_name()));
        let kind = e.file_type()?;
        if kind.is_symlink() {
            // a link stays a link (a drawing linked from elsewhere is not copied whole)
            std::os::unix::fs::symlink(std::fs::read_link(&src)?, &dst)?;
        } else if kind.is_dir() {
            copy_dir(&src, &dst)?;
        } else {
            std::fs::copy(&src, &dst)?;
        }
    }
    Ok(())
}

fn io(what: &Path) -> impl Fn(std::io::Error) -> Refusal + '_ {
    move |e| Refusal::new(format!("{}: {e}", what.display()))
}

impl Session {
    fn asset(&self) -> PathBuf {
        PathBuf::from(&self.meta.asset)
    }

    /// The worker now running (or none), its pid kept where Stop can read it.
    fn set_worker(&mut self, w: Option<Worker>) {
        self.pid
            .store(w.as_ref().map_or(0, |w| w.child.id()), Ordering::SeqCst);
        self.worker = w;
    }

    fn save_meta(&self) -> Result<(), Refusal> {
        versions::write_json(&self.dir.join("session.json"), &self.meta).map_err(Refusal::from)
    }

    /// Copy model/ to a new snapshot, the newest.
    fn snapshot(&mut self) -> Result<(), Refusal> {
        let k = self.meta.next_k;
        let to = self.dir.join("snaps").join(k.to_string());
        let _ = std::fs::remove_dir_all(&to);
        copy_dir(&self.dir.join("model"), &to).map_err(io(&to))?;
        self.meta.next_k += 1;
        self.meta.history.push(k);
        Ok(())
    }

    /// Put the newest snapshot back over model/.
    fn restore(&self) -> Result<(), Refusal> {
        let k = *self
            .meta
            .history
            .last()
            .ok_or("this session has no snapshot")?;
        self.restore_k(k)
    }

    /// Put snapshot k over model/: copied beside it first, so a failed copy leaves model/ as it was.
    fn restore_k(&self, k: u32) -> Result<(), Refusal> {
        let (from, model, next) = (
            self.dir.join("snaps").join(k.to_string()),
            self.dir.join("model"),
            self.dir.join("model.next"),
        );
        let _ = std::fs::remove_dir_all(&next);
        copy_dir(&from, &next).map_err(io(&from))?;
        let _ = std::fs::remove_dir_all(&model);
        std::fs::rename(&next, &model).map_err(io(&model))
    }

    /// Append one call to edit.json.
    fn log(&mut self, name: &str, args: &Value, answer: &Result<Value, Refusal>, changed: bool) {
        self.meta.seq += 1;
        let p = self.dir.join("edit.json");
        let mut log: Value = std::fs::read(&p)
            .ok()
            .and_then(|b| serde_json::from_slice(&b).ok())
            .unwrap_or_else(|| json!({"calls": []}));
        let mut entry = json!({"seq": self.meta.seq, "at": versions::now(), "name": name, "args": args, "ok": answer.is_ok(), "changed": changed});
        match answer {
            Ok(v) => entry["answer"] = v.clone(),
            Err(r) => {
                entry["error"] = json!(r.error);
                entry["valid"] = json!(r.valid);
            }
        }
        if let Some(calls) = log["calls"].as_array_mut() {
            calls.push(entry);
        }
        for k in ["session", "asset", "from", "by", "opened"] {
            log[k] = match k {
                "session" => json!(self.meta.id),
                "asset" => json!(self.meta.name),
                "from" => json!(self.meta.from),
                "by" => json!(self.meta.by),
                _ => json!(self.meta.opened),
            };
        }
        if let Err(e) = versions::write_json(&p, &log) {
            eprintln!("edit.json: {e}");
        }
    }

    fn event(&self, state: &'static str, n: Option<u32>) -> EditEvent {
        EditEvent {
            asset: self.meta.asset.clone(),
            name: self.meta.name.clone(),
            session: self.meta.id.clone(),
            from: self.meta.from,
            by: self.meta.by.clone(),
            state,
            last: self.meta.last.clone(),
            picture: self.picture(),
            n,
        }
    }

    /// The newest picture: the first view of the newest look or frames call.
    fn picture(&self) -> Option<String> {
        self.meta
            .picture
            .clone()
            .or(self.meta.last_frames.clone())
            .or(self.meta.last_look.clone())
    }

    fn listed(&self) -> Value {
        json!({"picture": self.picture(), "stem": self.meta.stem, "session": self.meta.id, "asset": self.meta.asset, "name": self.meta.name, "from": self.meta.from,
               "by": self.meta.by, "opened": self.meta.opened, "calls": self.meta.seq,
               "changes": self.meta.history.len().saturating_sub(1), "last": self.meta.last,
               "live": self.worker.is_some(), "summary": self.meta.summary})
    }
}

/// The worker command for this service: the tests' own, else `<py> -u <checkout>/stages/edit/worker.py`.
/// The worker's command line, the folder it runs in and its environment.
type WorkerCmd = (Vec<String>, Option<PathBuf>, Vec<(String, String)>);

fn worker_cmd(svc: &Service) -> Result<WorkerCmd, Refusal> {
    let st = svc.get_settings();
    let root = st.pipeline_root();
    if let Some(c) = svc.edits.worker.lock().unwrap().clone() {
        return Ok((c, root, st.tool_env()));
    }
    let root = root.ok_or("set the Pipeline checkout in Settings: the edit worker lives there")?;
    let script = root.join("stages/edit/worker.py");
    if !script.is_file() {
        return Err(Refusal::new(format!(
            "no edit worker in this checkout ({})",
            script.display()
        )));
    }
    Ok((
        vec![st.python(), "-u".into(), script.display().to_string()],
        Some(root),
        st.tool_env(),
    ))
}

/// Start a worker for this session if none runs, on its newest snapshot.
fn ensure(svc: &Service, s: &mut Session) -> Result<(), Refusal> {
    if s.worker.is_some() {
        return Ok(());
    }
    s.restore()?;
    let (cmd, cwd, env) = worker_cmd(svc)?;
    let mut w = Worker::start(&cmd, cwd.as_deref(), &env, &s.dir)?;
    match w.ask("load", &json!({})) {
        Ok((summary, _)) => {
            s.meta.summary = summary;
            s.set_worker(Some(w));
            Ok(())
        }
        Err(Trouble::Refused(r)) => Err(Refusal::new(format!(
            "the edit worker could not load this session: {}",
            r.error
        ))),
        Err(Trouble::Died(e)) => Err(Refusal::new(e)),
    }
}

/// One exchange; a worker that died is dropped and the newest snapshot put back.
fn ask(svc: &Service, s: &mut Session, cmd: &str, args: &Value) -> Result<(Value, bool), Refusal> {
    ensure(svc, s)?;
    let w = s.worker.as_mut().unwrap();
    match w.ask(cmd, args) {
        Ok(r) => Ok(r),
        Err(Trouble::Refused(r)) => Err(r),
        Err(Trouble::Died(e)) => {
            s.set_worker(None);
            let _ = s.restore();
            Err(Refusal::new(e))
        }
    }
}

/// After a refused change: the newest snapshot back, and the worker told to read it.
fn put_back(svc: &Service, s: &mut Session) {
    if s.restore().is_ok()
        && let Some(w) = s.worker.as_mut()
        && w.ask("load", &json!({})).is_err()
    {
        s.set_worker(None);
    }
    let _ = svc;
}

// ---- finding sessions ----

fn id_of(a: &Value) -> String {
    a["session"].as_str().unwrap_or("").to_string()
}

/// Every session folder in the known sets' assets: (id, folder).
fn on_disk(svc: &Service) -> Vec<(String, PathBuf)> {
    let mut out = vec![];
    for set in svc.list_sets() {
        for asset in std::fs::read_dir(&set.path).into_iter().flatten().flatten() {
            for s in std::fs::read_dir(asset.path().join("edits"))
                .into_iter()
                .flatten()
                .flatten()
            {
                let p = s.path();
                if p.join("session.json").is_file() {
                    out.push((s.file_name().to_string_lossy().into_owned(), p));
                }
            }
        }
    }
    out
}

/// One plain name: a single path component, not "." or "..".
fn plain(name: &str) -> bool {
    !name.is_empty() && name != "." && name != ".." && !name.contains(['/', '\\', '\0'])
}

/// The version this session was already saved as: a take whose edit.json names this session (the app stopped after
/// the version was put in place and before the session folder was removed).
fn saved_as(asset: &Path, id: &str, opened: &str) -> Option<u32> {
    versions::list(asset)
        .into_iter()
        .filter(|v| v.version.why.kind == WhyKind::Edit)
        .find_map(|v| {
            let b = std::fs::read(asset.join(&v.dir).join("edit.json")).ok()?;
            let log: Value = serde_json::from_slice(&b).ok()?;
            (log["session"] == id && log["opened"] == opened).then_some(v.version.n)
        })
}

/// A session folder as it is on disk. Its asset, id and name are where the folder is, never what session.json says;
/// a stem that is not a plain name, or a picture outside the session's own pictures/, is not taken. A session already
/// saved as a version is removed here (the save had finished), so it is neither listed nor saved twice.
fn load(dir: &Path) -> Option<Session> {
    let mut meta: Meta =
        serde_json::from_slice(&std::fs::read(dir.join("session.json")).ok()?).ok()?;
    let id = dir.file_name()?.to_str()?.to_string();
    let edits = dir.parent()?;
    if edits.file_name()? != "edits" || !plain(&id) || !plain(&meta.stem) {
        return None;
    }
    let asset = edits.parent()?;
    meta.id = id;
    meta.asset = asset.display().to_string();
    meta.name = asset.file_name()?.to_string_lossy().into_owned();
    let pics = format!("edits/{}/pictures/", meta.id);
    for p in [
        &mut meta.last_look,
        &mut meta.last_frames,
        &mut meta.picture,
    ] {
        if p.as_deref()
            .is_some_and(|r| !r.strip_prefix(pics.as_str()).is_some_and(plain))
        {
            *p = None;
        }
    }
    if saved_as(asset, &meta.id, &meta.opened).is_some() {
        let _ = std::fs::remove_dir_all(dir);
        if std::fs::read_dir(edits).is_ok_and(|mut d| d.next().is_none()) {
            let _ = std::fs::remove_dir(edits);
        }
        return None;
    }
    Some(Session {
        dir: dir.to_path_buf(),
        meta,
        worker: None,
        pid: Arc::default(),
    })
}

fn canon(p: &Path) -> PathBuf {
    p.canonicalize().unwrap_or_else(|_| p.to_path_buf())
}

/// The session `id`, held or on disk. `asset` picks one when a copied set holds the same session twice (else that is
/// refused, naming both assets).
fn find(svc: &Service, id: &str, asset: Option<&Path>) -> Result<Held, Refusal> {
    let in_asset = |dir: &Path| {
        asset.is_none_or(|a| dir.parent().and_then(Path::parent).map(canon) == Some(canon(a)))
    };
    if let Some(h) = svc.edits.open.lock().unwrap().get(id).cloned()
        && h.dir.join("session.json").is_file()
        && in_asset(&h.dir)
    {
        return Ok(h);
    }
    let all = on_disk(svc);
    let mut found: Vec<PathBuf> = all
        .iter()
        .filter(|(i, d)| i == id && in_asset(d))
        .map(|(_, d)| d.clone())
        .collect();
    found.sort_by_key(|d| canon(d));
    found.dedup_by_key(|d| canon(d));
    match found.as_slice() {
        [dir] => {
            let s = load(dir).ok_or_else(|| {
                Refusal::new(format!(
                    "the edit session \"{id}\" could not be read (or was already saved)"
                ))
            })?;
            let h = Held {
                dir: dir.clone(),
                pid: s.pid.clone(),
                s: Arc::new(Mutex::new(s)),
            };
            let mut open = svc.edits.open.lock().unwrap();
            match open.get(id) {
                Some(old) if canon(&old.dir) == canon(dir) => Ok(old.clone()),
                _ => {
                    open.insert(id.to_string(), h.clone());
                    Ok(h)
                }
            }
        }
        [] => {
            let mut valid: Vec<String> = svc.edits.open.lock().unwrap().keys().cloned().collect();
            valid.extend(all.into_iter().map(|(i, _)| i));
            valid.sort();
            valid.dedup();
            Err(Refusal::with(
                format!("no open edit session \"{id}\"; edit_list lists them"),
                valid,
            ))
        }
        many => Err(Refusal::with(
            format!(
                "the edit session \"{id}\" is in {} assets (a set was copied while it was open): edit_close it with \
the asset it should leave, then the other is the only one",
                many.len()
            ),
            many.iter()
                .filter_map(|d| d.parent().and_then(Path::parent))
                .map(|a| a.display().to_string())
                .collect(),
        )),
    }
}

fn session(svc: &Service, id: &str) -> Result<Arc<Mutex<Session>>, Refusal> {
    Ok(find(svc, id, None)?.s)
}

/// The kind's triangle budget when `faces` is null (D34): vehicle and building 2,000, plant 3,000, others 1,107.
pub fn budget_of(faces: &Value, kind: Option<&str>) -> u64 {
    faces.as_u64().filter(|f| *f >= 4).unwrap_or(match kind {
        Some("vehicle") | Some("building") => 2000,
        Some("plant") => 3000,
        _ => 1107,
    })
}

fn new_id(stem: &str) -> String {
    let slug: String = stem
        .chars()
        .filter(|c| c.is_ascii_alphanumeric() || *c == '-' || *c == '_')
        .take(24)
        .collect();
    format!(
        "{}-{:06x}",
        if slug.is_empty() { "edit" } else { &slug },
        crate::make::random_seed() & 0xff_ffff
    )
}

fn url_of(asset: &str, rel: &str) -> String {
    format!(
        "/api/file?asset={}&rel={}",
        crate::http::encode(asset),
        crate::http::encode(rel)
    )
}

/// A finished version's model: its master, else its plain `<stem>.glb`.
pub(crate) fn master_in(version: &Path, stem: &str) -> Option<PathBuf> {
    [
        version.join("export").join(stem).join("master.glb"),
        version.join(format!("{stem}.glb")),
    ]
    .into_iter()
    .find(|p| p.is_file())
}

/// Copy the model a session holds into the new folder `to` (D58): as it is now, as it was at `at` ("opened", or a
/// checkpoint's tag), or `back` changes ago. The session is only read: nothing is undone. Answers what it is, in words.
/// One a long call holds now is read from its folder, as it was after its last change.
pub(crate) fn copy_model(
    svc: &Service,
    id: &str,
    at: Option<&str>,
    back: Option<u64>,
    to: &Path,
) -> Result<String, Refusal> {
    let h = find(svc, id, None)?;
    let copy = |s: &Session| -> Result<String, Refusal> {
        let (history, of) = (
            &s.meta.history,
            format!("edited from Version {}", s.meta.from),
        );
        let now = history
            .len()
            .checked_sub(1)
            .ok_or("this session has no snapshot")?;
        let (k, words) = match (at, back) {
            // a checkpoint of that very name is what its agent means
            (Some(tag), _) => match s.meta.tags.get(tag) {
                Some(k) => (*k, format!("{of}, at {tag}")),
                None if tag == "opened" => (history[0], format!("Version {}", s.meta.from)),
                None => {
                    let mut valid = vec!["opened".to_string()];
                    valid.extend(s.meta.tags.keys().cloned());
                    return Err(Refusal::with(
                        format!("the session \"{id}\" has no checkpoint \"{tag}\""),
                        valid,
                    ));
                }
            },
            (None, Some(b)) => {
                let i = usize::try_from(b)
                    .ok()
                    .and_then(|b| now.checked_sub(b))
                    .ok_or_else(|| {
                        Refusal::new(format!(
                            "the session \"{id}\" has {now} changes, so it cannot go back {b}"
                        ))
                    })?;
                (history[i], of)
            }
            (None, None) => (history[now], of),
        };
        let from = s.dir.join("snaps").join(k.to_string());
        copy_dir(&from, to).map_err(|e| {
            let _ = std::fs::remove_dir_all(to);
            Refusal::new(format!(
                "the session \"{id}\" could not be copied ({}); if it was changing just now, ask again",
                e.kind()
            ))
        })?;
        Ok(words)
    };
    let held = || {
        load(&h.dir)
            .ok_or_else(|| Refusal::new(format!("the edit session \"{id}\" is closing")))
            .and_then(|s| copy(&s))
    };
    match h.s.try_lock() {
        Ok(s) => copy(&s),
        Err(TryLockError::Poisoned(p)) => copy(&p.into_inner()),
        // an undo may take the snapshot away while it is copied: its session.json then names the one before
        Err(TryLockError::WouldBlock) => held().or_else(|_| held()),
    }
}

// ---- the commands ----

pub fn open(svc: &Service, a: &Value, ctx: &Ctx) -> Result<Value, Refusal> {
    let asset = Service::asset_dir(a["asset"].as_str().unwrap_or(""))?;
    let from = a["from"]
        .as_u64()
        .and_then(|n| u32::try_from(n).ok())
        .ok_or("from must be a version number")?;
    let by = a["by"]
        .as_str()
        .filter(|b| !b.trim().is_empty())
        .unwrap_or("An agent")
        .to_string();
    // only sets this app knows (the plan's rule): open_set first
    let sets: Vec<PathBuf> = svc
        .list_sets()
        .into_iter()
        .map(|k| PathBuf::from(k.path))
        .collect();
    let parent = asset
        .parent()
        .map(|p| p.canonicalize().unwrap_or_else(|_| p.to_path_buf()));
    if !parent.as_ref().is_some_and(|p| {
        sets.iter()
            .any(|k| k.canonicalize().unwrap_or_else(|_| k.clone()) == *p)
    }) {
        return Err(Refusal::with(
            "Pipeline does not know this asset's set: open it first (open_set)",
            sets.iter().map(|p| p.display().to_string()).collect(),
        ));
    }
    if !state::looks_like_asset(&asset) && !asset.join("takes").is_dir() {
        return Err(Refusal::new(format!(
            "not an asset folder: {}",
            asset.display()
        )));
    }
    svc.maker.not_making(&svc.runner, &asset)?;
    let e = svc
        .maker
        .finished(&svc.runner, &asset, from)
        .map_err(|err| {
            let done: Vec<String> = versions::list(&asset)
                .into_iter()
                .filter(|v| v.version.state == VersionState::Done)
                .map(|v| v.version.n.to_string())
                .collect();
            Refusal::with(
                format!("{err}: only a finished version can be edited"),
                done,
            )
        })?;
    let st = svc.get_settings();
    let settings_file = versions::settings_file(&asset, &e);
    let settings = state::merged_settings_from(&settings_file, st.flow_json().as_deref()).0;
    let stem = state::stem_of(&asset, &settings);
    let vdir = asset.join(&e.dir);
    let export = vdir.join("export").join(&stem);
    let master = master_in(&vdir, &stem)
        .ok_or_else(|| Refusal::new(format!("Version {from} has no finished model to edit")))?;
    // the kind and its budget are resolved by the worker, as make-asset does (stages/common/kinds.py: the setting, the
    // guess kept with the height, then the asset's own words); these are only what it falls back on
    let kind = settings["kind"]
        .as_str()
        .map(str::to_string)
        .or_else(|| crate::height::read(&asset).and_then(|h| h.kind));
    let budget = budget_of(&settings["faces"], kind.as_deref());
    let name = asset
        .file_name()
        .unwrap_or_default()
        .to_string_lossy()
        .into_owned();
    let id = new_id(&stem);
    let dir = asset.join("edits").join(&id);
    for sub in ["model", "snaps", "pictures"] {
        std::fs::create_dir_all(dir.join(sub)).map_err(io(&dir))?;
    }
    let meta = Meta {
        id: id.clone(),
        asset: asset.display().to_string(),
        name,
        stem: stem.clone(),
        from,
        by,
        opened: versions::now(),
        history: vec![],
        tags: BTreeMap::new(),
        next_k: 0,
        seq: 0,
        kind: kind.clone(),
        budget,
        size: settings["size"].as_u64(),
        summary: Value::Null,
        last: None,
        last_look: None,
        last_frames: None,
        picture: None,
        kind_from: None,
    };
    let mut s = Session {
        dir: dir.clone(),
        meta,
        worker: None,
        pid: Arc::default(),
    };
    let opened = (|| {
        let (cmd, cwd, env) = worker_cmd(svc)?;
        let mut w = Worker::start(&cmd, cwd.as_deref(), &env, &dir)?;
        let asset_json = export.join("asset.json");
        let args = json!({"master": master, "asset_json": asset_json.is_file().then_some(&asset_json), "stem": stem,
                          "kind": kind, "height_m": crate::height::metres(&asset), "budget": budget,
                          "faces": settings["faces"], "settings": settings});
        let summary = match w.ask("open", &args) {
            Ok((v, _)) => v,
            Err(Trouble::Refused(r)) => return Err(r),
            Err(Trouble::Died(e)) => return Err(Refusal::new(e)),
        };
        // the worker's kind and budget win: it resolved the kind as make-asset does
        if let Some(k) = summary["kind"].as_str() {
            s.meta.kind = Some(k.to_string());
        }
        if let Some(b) = summary["budget"].as_u64() {
            s.meta.budget = b;
        }
        s.meta.kind_from = summary["kind_from"].as_str().map(str::to_string);
        s.meta.summary = summary;
        s.set_worker(Some(w));
        s.snapshot()?;
        s.save_meta()
    })();
    if let Err(r) = opened {
        quit(&mut s);
        let _ = std::fs::remove_dir_all(&dir);
        if std::fs::read_dir(asset.join("edits")).is_ok_and(|mut d| d.next().is_none()) {
            let _ = std::fs::remove_dir(asset.join("edits"));
        }
        return Err(r);
    }
    let answer = json!({"session": id, "asset": s.meta.asset, "name": s.meta.name, "from": from, "by": s.meta.by, "summary": s.meta.summary});
    s.log("edit_open", a, &Ok(answer.clone()), false);
    let _ = s.save_meta();
    ctx.sink.edit(&s.event("open", None));
    let held = Held {
        dir: s.dir.clone(),
        pid: s.pid.clone(),
        s: Arc::new(Mutex::new(s)),
    };
    svc.edits.open.lock().unwrap().insert(id, held);
    Ok(answer)
}

/// Every session, held or on disk. One a long call holds now (a look takes a while) is read from its folder and marked
/// `busy`, so the list never waits on it.
pub fn list(svc: &Service) -> Result<Value, Refusal> {
    let held: Vec<Held> = svc.edits.open.lock().unwrap().values().cloned().collect();
    let mut out = vec![];
    let mut seen = HashSet::new();
    for h in held {
        if !h.dir.join("session.json").is_file() {
            continue;
        }
        let row = match h.s.try_lock() {
            Ok(s) => Some(s.listed()),
            Err(TryLockError::WouldBlock) => load(&h.dir).map(|s| {
                let mut v = s.listed();
                v["live"] = json!(true);
                v["busy"] = json!(true);
                v
            }),
            Err(TryLockError::Poisoned(_)) => None,
        };
        if let Some(r) = row {
            out.push(r);
            seen.insert(canon(&h.dir));
        }
    }
    for (_, dir) in on_disk(svc) {
        if seen.insert(canon(&dir))
            && let Some(s) = load(&dir)
        {
            out.push(s.listed());
        }
    }
    out.sort_by(|a, b| a["opened"].as_str().cmp(&b["opened"].as_str()));
    Ok(Value::Array(out))
}

/// A worker-backed command (docs/edit-worker.md section 7).
pub fn call_worker(svc: &Service, name: &str, a: &Value, ctx: &Ctx) -> Result<Value, Refusal> {
    let changes = api::find(name).is_some_and(|c| c.changes_model);
    let s = session(svc, &id_of(a))?;
    let mut s = s.lock().unwrap();
    let mut args = a.clone();
    if let Some(o) = args.as_object_mut() {
        o.remove("session");
        o.retain(|_, v| !v.is_null());
    }
    let answer = (|| {
        ensure(svc, &mut s)?;
        if !s.worker.as_ref().unwrap().commands.contains(name) {
            return Err(Refusal::new(format!(
                "{name} is not built yet in the edit worker"
            )));
        }
        let (mut result, changed) = ask(svc, &mut s, name, &args)?;
        if changed {
            s.snapshot()?;
            if let Some(sum) = result.get("summary").filter(|v| v.is_object()) {
                s.meta.summary = sum.clone();
            }
        }
        let line = s.meta.summary["changed"].as_str().map(str::to_string);
        if changed {
            s.meta.last = line.or_else(|| Some(name.to_string()));
        }
        // pictures: a URL beside each, and the newest look and frames kept for the save
        if let Some(pics) = result.get_mut("pictures").and_then(Value::as_array_mut) {
            if name == "look" || name == "frames" {
                s.meta.picture = pics
                    .first()
                    .and_then(|p| p["rel"].as_str())
                    .map(str::to_string);
            }
            for p in pics.iter_mut() {
                if let Some(rel) = p["rel"].as_str().map(str::to_string) {
                    p["url"] = json!(url_of(&s.meta.asset, &rel));
                    if name == "frames" {
                        s.meta.last_frames = Some(rel);
                    } else if name == "look" {
                        s.meta.last_look = Some(rel);
                    }
                }
            }
        }
        Ok((result, changed))
    })();
    let changed = answer.as_ref().is_ok_and(|(_, c)| *c);
    let answer = answer.map(|(r, _)| r);
    if answer.is_err() && changes {
        put_back(svc, &mut s);
    }
    s.log(name, a, &answer, changed);
    let _ = s.save_meta();
    if answer.is_ok() {
        let state = if changed { "changed" } else { "looked" };
        ctx.sink.edit(&s.event(state, None));
    }
    answer
}

/// Go back to snapshot index `keep` in the history (dropping every later one), and have the worker read it.
fn go_to(svc: &Service, s: &mut Session, keep: usize) -> Result<Value, Refusal> {
    // the model goes back first: if that fails, the history is as it was
    s.restore_k(s.meta.history[keep])?;
    let dropped = s.meta.history.split_off(keep + 1);
    let history: HashSet<u32> = s.meta.history.iter().copied().collect();
    s.meta.tags.retain(|_, k| history.contains(k));
    // written before the snapshots go: `copy_model` reads this file while the worker is still loading
    let _ = s.save_meta();
    for k in dropped {
        let _ = std::fs::remove_dir_all(s.dir.join("snaps").join(k.to_string()));
    }
    match s.worker.as_mut().map(|w| w.ask("load", &json!({}))) {
        Some(Ok((sum, _))) => s.meta.summary = sum,
        Some(Err(_)) | None => {
            s.set_worker(None);
            ensure(svc, s)?;
        }
    }
    Ok(s.meta.summary.clone())
}

pub fn undo(svc: &Service, a: &Value, ctx: &Ctx) -> Result<Value, Refusal> {
    let s = session(svc, &id_of(a))?;
    let mut s = s.lock().unwrap();
    let r = if s.meta.history.len() < 2 {
        Err(Refusal::new(
            "nothing to undo: the model is as the session opened it",
        ))
    } else {
        let keep = s.meta.history.len() - 2;
        go_to(svc, &mut s, keep)
    };
    // answered as every editing command answers: what this call did, and the summary
    let r = r.map(|sum| json!({"changed": "undid the last change", "summary": sum}));
    if r.is_ok() {
        s.meta.last = Some("undid the last change".into());
    }
    s.log("undo", a, &r, r.is_ok());
    let _ = s.save_meta();
    if r.is_ok() {
        ctx.sink.edit(&s.event("changed", None));
    }
    r
}

pub fn checkpoint(svc: &Service, a: &Value, _ctx: &Ctx) -> Result<Value, Refusal> {
    let s = session(svc, &id_of(a))?;
    let mut s = s.lock().unwrap();
    let tag = a["tag"].as_str().unwrap_or("").trim().to_string();
    let r = if tag.is_empty() {
        Err(Refusal::new("a checkpoint needs a tag"))
    } else {
        let k = *s.meta.history.last().unwrap_or(&0);
        s.meta.tags.insert(tag.clone(), k);
        Ok(
            json!({"tag": tag, "tags": s.meta.tags.keys().collect::<Vec<_>>(), "summary": s.meta.summary}),
        )
    };
    s.log("checkpoint", a, &r, false);
    let _ = s.save_meta();
    r
}

pub fn rollback(svc: &Service, a: &Value, ctx: &Ctx) -> Result<Value, Refusal> {
    let s = session(svc, &id_of(a))?;
    let mut s = s.lock().unwrap();
    let tag = a["tag"].as_str().unwrap_or("");
    let r = match s.meta.tags.get(tag).copied() {
        None => Err(Refusal::with(
            format!("no checkpoint \"{tag}\""),
            s.meta.tags.keys().cloned().collect(),
        )),
        Some(k) => match s.meta.history.iter().position(|h| *h == k) {
            Some(i) => go_to(svc, &mut s, i),
            None => Err(Refusal::new(format!("checkpoint \"{tag}\" was undone"))),
        },
    };
    let r = r
        .map(|sum| json!({"tag": tag, "changed": format!("rolled back to {tag}"), "summary": sum}));
    if r.is_ok() {
        s.meta.last = Some(format!("rolled back to {tag}"));
    }
    s.log("rollback", a, &r, r.is_ok());
    let _ = s.save_meta();
    if r.is_ok() {
        ctx.sink.edit(&s.event("changed", None));
    }
    r
}

pub fn close(svc: &Service, a: &Value, ctx: &Ctx) -> Result<Value, Refusal> {
    let id = id_of(a);
    let pick = a["asset"].as_str().map(PathBuf::from);
    let h = find(svc, &id, pick.as_deref())?;
    // Stop does not wait for a long look: the worker is ended, and the call it was answering comes back at once
    let mut s = match h.s.try_lock() {
        Ok(s) => s,
        Err(TryLockError::WouldBlock) => {
            kill(&h.pid);
            h.s.lock().unwrap_or_else(|p| p.into_inner())
        }
        Err(TryLockError::Poisoned(p)) => p.into_inner(),
    };
    quit(&mut s);
    std::fs::remove_dir_all(&s.dir).map_err(io(&s.dir))?;
    let edits = s.asset().join("edits");
    if std::fs::read_dir(&edits).is_ok_and(|mut d| d.next().is_none()) {
        let _ = std::fs::remove_dir(&edits);
    }
    {
        let mut open = svc.edits.open.lock().unwrap();
        if open
            .get(&id)
            .is_some_and(|o| canon(&o.dir) == canon(&h.dir))
        {
            open.remove(&id);
        }
    }
    ctx.sink.edit(&s.event("closed", None));
    Ok(Value::Null)
}

/// check_master on the new master: its rows, or why it could not run.
fn check_master(
    svc: &Service,
    master: &Path,
    size: Option<u64>,
    limit: u64,
) -> Result<Vec<Value>, Refusal> {
    let st = svc.get_settings();
    let root = st
        .pipeline_root()
        .ok_or("set the Pipeline checkout in Settings")?;
    let script = root.join("stages/export/master/check_master.py");
    let mut c = Command::new(st.python());
    c.arg("-B")
        .arg(&script)
        .arg(master)
        .arg("--max-tris")
        .arg(limit.to_string())
        .arg("--json");
    if let Some(px) = size {
        c.arg("--size").arg(px.to_string());
    }
    for (k, v) in st.tool_env() {
        c.env(k, v);
    }
    let out = c
        .current_dir(&root)
        .output()
        .map_err(|e| format!("check_master could not run: {e}"))?;
    let v: Value = serde_json::from_slice(&out.stdout).map_err(|_| {
        Refusal::new(format!(
            "check_master gave no answer: {}",
            String::from_utf8_lossy(&out.stderr)
                .lines()
                .last()
                .unwrap_or("")
        ))
    })?;
    Ok(v["rows"].as_array().cloned().unwrap_or_default())
}

pub fn save(svc: &Service, a: &Value, ctx: &Ctx) -> Result<Value, Refusal> {
    let s = session(svc, &id_of(a))?;
    let mut s = s.lock().unwrap();
    let r = save_locked(svc, &mut s, a, ctx);
    if r.is_err() {
        s.log("edit_save", a, &r, false);
        let _ = s.save_meta();
    }
    r
}

fn save_locked(svc: &Service, s: &mut Session, a: &Value, ctx: &Ctx) -> Result<Value, Refusal> {
    let asset = s.asset();
    let why = a["why"].as_str().unwrap_or("").trim().to_string();
    if why.is_empty() {
        return Err(Refusal::new("say why in one line: what changed"));
    }
    let by = a["by"]
        .as_str()
        .filter(|b| !b.trim().is_empty())
        .map(str::to_string)
        .unwrap_or(s.meta.by.clone());
    svc.maker.not_making(&svc.runner, &asset)?;
    if !plain(&s.meta.stem) || !plain(&s.meta.id) {
        return Err(Refusal::new(
            "this session's folder or stem is not a plain name",
        ));
    }
    if let Some(n) = saved_as(&asset, &s.meta.id, &s.meta.opened) {
        quit(s);
        let _ = std::fs::remove_dir_all(&s.dir);
        return Err(Refusal::with(
            format!(
                "this session was already saved as Version {n} (the app stopped before it closed the session); it is closed now"
            ),
            vec![n.to_string()],
        ));
    }
    if s.meta.history.len() < 2 {
        return Err(Refusal::new(
            "nothing has changed since the session opened: there is nothing to save",
        ));
    }
    let tmp = versions::takes(&asset).join(format!(".edit-{}", s.meta.id));
    let _ = std::fs::remove_dir_all(&tmp);
    let export = tmp.join("export").join(&s.meta.stem);
    std::fs::create_dir_all(&export).map_err(io(&export))?;
    let built = (|| -> Result<(Value, Vec<Value>, Checks), Refusal> {
        let (saved, _) = ask(
            svc,
            s,
            "save",
            &json!({"dir": export, "inside": a["inside"] == true}),
        )?;
        let master = export.join("master.glb");
        if !master.is_file() || !export.join("asset.json").is_file() {
            return Err(Refusal::new(
                "the edit worker did not write master.glb and asset.json",
            ));
        }
        std::fs::copy(&master, tmp.join(format!("{}.glb", s.meta.stem))).map_err(io(&master))?;
        // from the version it was opened from: its settings (a later make starts from them) and its drawing
        let from = versions::read(&asset, s.meta.from)?;
        let settings = versions::settings_file(&asset, &from);
        if settings.is_file() {
            std::fs::copy(&settings, tmp.join("settings.json")).map_err(io(&settings))?;
        }
        let concept = asset.join(&from.dir).join("concept");
        if concept.is_dir() {
            copy_dir(&concept, &tmp.join("concept")).map_err(io(&concept))?;
        }
        // every picture the session drew goes with the version (a rigged version cannot be opened again to draw more)
        let pics = s.dir.join("pictures");
        let mut drawn: Vec<PathBuf> = std::fs::read_dir(&pics)
            .map(|d| {
                d.flatten()
                    .map(|e| e.path())
                    .filter(|p| p.is_file())
                    .collect()
            })
            .unwrap_or_default();
        drawn.sort();
        for p in &drawn {
            if let Some(f) = p.file_name() {
                std::fs::create_dir_all(tmp.join("edit")).map_err(io(&tmp))?;
                std::fs::copy(p, tmp.join("edit").join(f)).map_err(io(p))?;
            }
        }
        let tris = std::fs::read(export.join("asset.json"))
            .ok()
            .and_then(|b| serde_json::from_slice::<Value>(&b).ok())
            .and_then(|v| v["mesh"]["triangles"].as_u64())
            .or_else(|| s.meta.summary["triangles"].as_u64())
            .unwrap_or(0);
        // no triangle budget for an edit (D41, the owner: "there should be no budget limits"): check_master's own limit
        // is never below the model's count, and nothing is said about the kind's budget
        let mut rows = check_master(svc, &master, s.meta.size, s.meta.budget.max(tris))?;
        // its triangles row says "N triangles, limit M": for an edit it gives the two counts and no limit
        let from = s.meta.summary["triangles_from"].as_u64();
        for r in rows.iter_mut().filter(|r| r["id"] == "triangles") {
            r["status"] = json!("ok");
            r["text"] = json!(match from {
                Some(f) => format!(
                    "{tris} triangles; {f} when the session opened (information: an edit has no triangle budget)"
                ),
                None => format!("{tris} triangles (information: an edit has no triangle budget)"),
            });
        }
        let mut checks = Checks::default();
        for r in &rows {
            checks.count(&format!("{} x", r["status"].as_str().unwrap_or("")));
        }
        let fails: Vec<String> = rows
            .iter()
            .filter(|r| r["status"] == "FAIL")
            .map(|r| {
                format!(
                    "[{}] {}",
                    r["id"].as_str().unwrap_or(""),
                    r["text"].as_str().unwrap_or("")
                )
            })
            .collect();
        if !fails.is_empty() {
            return Err(Refusal::with(
                format!(
                    "the new master fails check_master, so nothing was saved: {}",
                    fails.join("; ")
                ),
                vec![],
            ));
        }
        Ok((saved, rows, checks))
    })();
    let (saved, rows, checks) = match built {
        Ok(b) => b,
        Err(r) => {
            let _ = std::fs::remove_dir_all(&tmp);
            return Err(r);
        }
    };
    let rigged = crate::service::rigged(&export);
    let (m_asset, m_name, m_from) = (s.meta.asset.clone(), s.meta.name.clone(), s.meta.from);
    let kept = std::fs::read_dir(tmp.join("edit"))
        .map(|d| d.count())
        .unwrap_or(0);
    let answer_of = |n: u32| {
        let mut v = json!({"pictures": {"kept": kept, "folder": format!("takes/{n}/edit"), "how": "GET /api/file?asset=<asset>&rel=<folder>/<name>: every picture the session drew"},
               "asset": m_asset, "name": m_name, "n": n, "from": m_from, "checks": checks, "rows": rows,
               "triangles": saved["summary"]["triangles"], "triangles_from": saved["summary"]["triangles_from"],
               "rigged": rigged, "clips": saved["clips"], "files": files_words(rigged)});
        // only a session that had inside parts says what became of them (D61)
        if let Some(i) = saved["inside"].as_str() {
            v["inside"] = json!(i);
        }
        // and, kept, where a limb can come off (D64)
        if saved["cuts"].is_object() {
            v["cuts"] = saved["cuts"].clone();
        }
        v
    };
    // the log goes with the version, its last entry the save itself
    s.log("edit_save", a, &Ok(answer_of(0)), false);
    let _ = std::fs::copy(s.dir.join("edit.json"), tmp.join("edit.json"));
    let (meta, tmp_dir) = (s.meta.clone(), tmp.clone());
    let placed = svc.maker.place(&svc.runner, &asset, &tmp, |n| {
        // the log's last entry with the number it got
        if let Ok(b) = std::fs::read(tmp_dir.join("edit.json"))
            && let Ok(mut log) = serde_json::from_slice::<Value>(&b)
        {
            if let Some(last) = log["calls"].as_array_mut().and_then(|c| c.last_mut()) {
                last["answer"]["n"] = json!(n);
                last["answer"]["pictures"]["folder"] = json!(format!("takes/{n}/edit"));
            }
            let _ = versions::write_json(&tmp_dir.join("edit.json"), &log);
        }
        let v = Version {
            n,
            made: Some(versions::now()),
            state: VersionState::Done,
            why: Why {
                kind: WhyKind::Edit,
                text: why.clone(),
                by: by.clone(),
                from: Some(meta.from),
            },
            note: None,
            pins: vec![],
            settings_change: vec![],
            accepted: false,
            checks: Some(checks),
            engine_files_at: None,
            message: None,
            agent: Some(by.clone()),
            from: Some(meta.from),
            started: Some(meta.opened.clone()),
            went_back_to: None,
            drawings: None,
        };
        versions::write_json(&tmp_dir.join("version.json"), &v)
    });
    let n = match placed {
        Ok(n) => n,
        Err(e) => {
            let _ = std::fs::remove_dir_all(&tmp);
            return Err(Refusal::new(e));
        }
    };
    if let Ok(e) = versions::read(&asset, n) {
        crate::make::tell(&asset, &e.version, ctx.sink.as_ref());
    }
    // its game files are written now, in the background (D52); a failure there does not undo the save: the files say so
    svc.size_files(&asset, n, ctx.sink.clone());
    let answer = answer_of(n);
    quit(s);
    let _ = std::fs::remove_dir_all(&s.dir);
    let edits = asset.join("edits");
    if std::fs::read_dir(&edits).is_ok_and(|mut d| d.next().is_none()) {
        let _ = std::fs::remove_dir(&edits);
    }
    {
        let mut open = svc.edits.open.lock().unwrap();
        if open
            .get(&s.meta.id)
            .is_some_and(|o| canon(&o.dir) == canon(&s.dir))
        {
            open.remove(&s.meta.id);
        }
    }
    ctx.sink.edit(&s.event("saved", Some(n)));
    Ok(answer)
}

/// What `edit_save` says of the new version's game files (D52, D67).
fn files_words(rigged: bool) -> String {
    let mut w = "being written now for every engine, in the background: list_versions shows files.state \"writing\", \
                 then \"right\", or \"failed\" with the reason (the version stays saved either way)"
        .to_string();
    if rigged {
        w.push_str(&format!(
            "; Unreal and Roblox get one animated .glb with its bones and every clip. {}",
            crate::service::SBOX_UNTRIED
        ));
    }
    w
}

#[cfg(test)]
#[path = "edit_tests.rs"]
pub(crate) mod tests;
