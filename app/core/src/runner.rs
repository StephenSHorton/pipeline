//! Runs `bin/make-asset` as child processes, one run at a time: streams every output line, reports which step
//! is running from the `+ command` lines make-asset prints, and cancels the whole process group (make-asset starts
//! sculta, Python and Marigold as children of its own; killing only make-asset would leave them running).
use crate::flow::{CommandSpec, step_from_line};
use serde::Serialize;
use std::fs::File;
use std::io::{BufRead, BufReader, Read};
use std::os::fd::AsRawFd;
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::mpsc;
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

#[derive(Debug, Clone, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum RunEvent {
    Started {
        run: u64,
        /// The version this run makes (null for a stage run into out/). Sent as `n`.
        #[serde(rename = "n")]
        version: Option<u32>,
        commands: Vec<String>,
        steps: Vec<String>,
    },
    Log {
        run: u64,
        #[serde(rename = "n")]
        version: Option<u32>,
        stream: &'static str,
        line: String,
    },
    /// `step` is running; `index` of `total` steps in this run have started before it.
    Progress {
        run: u64,
        #[serde(rename = "n")]
        version: Option<u32>,
        step: String,
        index: usize,
        total: usize,
        /// How far the whole make is, 0 to 1 (progress.rs); null for a stage run.
        overall: Option<f64>,
    },
    /// A step's own progress, from a `@progress {json}` line it printed (docs/generator.md 7.8). `done` is 0 to 1;
    /// `image` is relative to the version folder (the sheet, shown as soon as it exists). The last four say more about
    /// a stretch where `done` cannot move; a step that does not print them leaves them null.
    Detail {
        run: u64,
        #[serde(rename = "n")]
        version: Option<u32>,
        step: String,
        done: f64,
        what: Option<String>,
        image: Option<String>,
        overall: Option<f64>,
        /// The stretch of work this belongs to ("cut").
        part: Option<String>,
        /// When that stretch began, in seconds since 1970.
        started: Option<f64>,
        /// The shortest and the longest whole seconds it took in earlier makes.
        usual: Option<[u64; 2]>,
        /// A sentence that explains a number standing still.
        note: Option<String>,
    },
    Finished {
        run: u64,
        #[serde(rename = "n")]
        version: Option<u32>,
        ok: bool,
        code: Option<i32>,
        cancelled: bool,
        error: Option<String>,
    },
}

impl RunEvent {
    pub fn run(&self) -> u64 {
        match self {
            RunEvent::Started { run, .. }
            | RunEvent::Log { run, .. }
            | RunEvent::Progress { run, .. }
            | RunEvent::Detail { run, .. }
            | RunEvent::Finished { run, .. } => *run,
        }
    }

    /// Tag the event with the version its run makes.
    pub fn with_version(mut self, n: u32) -> RunEvent {
        match &mut self {
            RunEvent::Started { version, .. }
            | RunEvent::Log { version, .. }
            | RunEvent::Progress { version, .. }
            | RunEvent::Detail { version, .. }
            | RunEvent::Finished { version, .. } => *version = Some(n),
        }
        self
    }
}

/// Where events go: the Tauri window, the dev bridge's queue, or a test's list.
pub trait Sink: Send + Sync + 'static {
    fn emit(&self, ev: RunEvent);
    /// A version changed state (written to its version.json first).
    fn version(&self, _ev: crate::versions::VersionEvent) {}
    /// The line of waiting makes changed (`line-event`): what waits now.
    fn line(&self, _waiting: &[crate::line::Waiting]) {}
    /// An asset's real height, or the size of its game files, may have changed (`height-event`).
    fn height(&self, _ev: crate::height::HeightEvent) {}
    /// An agent asked to show Stephen a model (`pipeline show`).
    fn show(&self, _req: &crate::show::ShowRequest) {}
    /// An agent put models in front of the person (`present`, D58).
    fn present(&self, _p: &crate::present::Presented) {}
    /// Something in a presentation changed: what was said, who listens, what is measured (`presentation-event`, D79).
    fn presentation(&self, _ev: &crate::explain::PresentationEvent) {}
    /// A model's install moved on (`model-event`).
    fn model(&self, _ev: crate::install::ModelEvent) {}
    /// An AI's edit session opened, changed, saved or closed (`edit-event`, D33).
    fn edit(&self, _ev: &crate::edit::EditEvent) {}
}

/// A `@progress {"step", "done", "what", "image", "part", "started", "usual", "note"}` line as a Detail event (without
/// its run). Only `step` must be there. Anything else: None.
pub fn detail_from_line(run: u64, line: &str) -> Option<RunEvent> {
    let j: serde_json::Value =
        serde_json::from_str(line.trim().strip_prefix("@progress")?.trim()).ok()?;
    let text = |k: &str| j[k].as_str().filter(|s| !s.is_empty()).map(str::to_string);
    Some(RunEvent::Detail {
        run,
        version: None,
        step: text("step")?,
        done: j["done"].as_f64().unwrap_or(0.0).clamp(0.0, 1.0),
        what: text("what"),
        image: text("image"),
        overall: None,
        part: text("part"),
        started: j["started"].as_f64(),
        usual: serde_json::from_value::<[u64; 2]>(j["usual"].clone())
            .ok()
            .filter(|[low, high]| low <= high),
        note: text("note"),
    })
}

#[derive(Default)]
struct Inner {
    next: u64,
    current: Option<Current>,
}

struct Current {
    run: u64,
    /// Held until the run is over (see `Runner::guarded`).
    _door: Option<Arc<File>>,
    /// The running child's process group (its pid), 0 between children.
    pgid: i32,
    cancelled: bool,
}

#[derive(Clone, Default)]
pub struct Runner {
    inner: Arc<Mutex<Inner>>,
    /// How long cancel waits after SIGTERM before SIGKILL.
    pub grace: Duration,
    /// The folder of `make.lock` and `make.json`, when this runner keeps them.
    guard: Option<PathBuf>,
}

/// `make.json`: the run going on, so an app that was killed finds what it left running.
#[derive(Serialize, serde::Deserialize)]
struct Left {
    pgid: i32,
    /// The asset folder, which its command lines name.
    asset: String,
}

const STILL: &str = "The last make is still stopping. Press it again in a moment";

/// Take the lock, or None when another process holds it.
fn take(dir: &Path) -> crate::Result<Option<File>> {
    let p = dir.join("make.lock");
    let f = std::fs::create_dir_all(dir)
        .and_then(|()| File::options().create(true).append(true).open(&p))
        .map_err(|e| format!("{}: {e}", p.display()))?;
    // a child being started anywhere in this app has a copy of every open file until it execs, so a lock just let go can
    // look taken for a moment
    for _ in 0..15 {
        match f.try_lock() {
            Ok(()) => return Ok(Some(f)),
            Err(std::fs::TryLockError::WouldBlock) => std::thread::sleep(Duration::from_millis(20)),
            Err(e) => return Err(format!("{}: {e}", p.display())),
        }
    }
    Ok(None)
}

/// Is something of this run left over from an app that is gone? Its group's leader then has launchd for a parent, or is
/// gone itself, and a command in the group names the run's asset folder (a group number used again by something else
/// does not).
fn left_running(l: &Left) -> bool {
    let out = Command::new("/bin/ps")
        .args(["-axww", "-o", "pid=,ppid=,pgid=,command="])
        .output();
    let (Ok(out), true) = (out, l.pgid > 1 && !l.asset.is_empty()) else {
        return false;
    };
    let text = String::from_utf8_lossy(&out.stdout).into_owned();
    let mut leader_has_parent = false;
    let mut ours = false;
    for line in text.lines() {
        let mut w = line
            .split_whitespace()
            .map(|x| x.parse::<i32>().unwrap_or(-1));
        let (Some(pid), Some(ppid), Some(pgid)) = (w.next(), w.next(), w.next()) else {
            continue;
        };
        if pgid == l.pgid {
            leader_has_parent |= pid == pgid && ppid != 1;
            ours |= line.contains(&l.asset);
        }
    }
    ours && !leader_has_parent
}

impl Runner {
    pub fn new() -> Runner {
        Runner {
            inner: Arc::default(),
            grace: Duration::from_secs(3),
            guard: None,
        }
    }

    /// A runner that keeps `make.lock` and `make.json` in `dir`, so no second make starts while one from before still
    /// runs. Children run in their own process group and outlive an app that is killed; they hold the lock with it. What
    /// such an app left running is stopped here, and only that: a process of the recorded group, whose command is that
    /// run's and whose parent is gone.
    pub fn guarded(dir: &Path) -> Runner {
        let r = Runner {
            guard: Some(dir.to_path_buf()),
            ..Runner::new()
        };
        let file = dir.join("make.json");
        let left = std::fs::read_to_string(&file)
            .ok()
            .and_then(|t| serde_json::from_str::<Left>(&t).ok());
        if let Some(l) = left
            && left_running(&l)
        {
            kill_group(l.pgid, libc::SIGTERM);
            let t = Instant::now();
            while left_running(&l) && t.elapsed() < r.grace {
                std::thread::sleep(Duration::from_millis(50));
            }
            if left_running(&l) {
                kill_group(l.pgid, libc::SIGKILL);
            }
            let _ = std::fs::remove_file(&file);
        }
        r
    }

    /// Nothing runs here, but something outside this app still does under the same settings (it holds the lock): another
    /// copy of the app, or what is left of a run.
    pub fn held_elsewhere(&self) -> bool {
        let g = self.inner.lock().unwrap();
        g.current.is_none()
            && self
                .guard
                .as_ref()
                .is_some_and(|d| matches!(take(d), Ok(None)))
    }

    /// Stop what runs and wait until it is gone (the app is closing).
    pub fn close(&self) {
        let Some(run) = self.running() else { return };
        let _ = self.cancel(run);
        let t = Instant::now();
        while self.running().is_some() && t.elapsed() < self.grace + Duration::from_secs(2) {
            std::thread::sleep(Duration::from_millis(20));
        }
    }

    /// The run in progress, if any.
    pub fn running(&self) -> Option<u64> {
        self.inner.lock().unwrap().current.as_ref().map(|c| c.run)
    }

    /// Start `specs` one after another; a failure or a cancel stops the rest. Returns the run's id at once.
    pub fn start(
        &self,
        specs: Vec<CommandSpec>,
        cwd: Option<PathBuf>,
        sink: Arc<dyn Sink>,
    ) -> crate::Result<u64> {
        if specs.is_empty() {
            return Err("nothing to run".into());
        }
        let (run, door) = {
            let mut g = self.inner.lock().unwrap();
            if let Some(c) = &g.current {
                return Err(format!("run {} is still going: cancel it or wait", c.run));
            }
            let door = match &self.guard {
                None => None,
                Some(d) => Some(Arc::new(take(d)?.ok_or(STILL)?)),
            };
            g.next += 1;
            let run = g.next;
            g.current = Some(Current {
                run,
                _door: door.clone(),
                pgid: 0,
                cancelled: false,
            });
            (run, door)
        };
        let steps: Vec<String> = specs
            .iter()
            .flat_map(|s| s.steps.iter().map(|x| x.to_string()))
            .collect();
        sink.emit(RunEvent::Started {
            run,
            version: None,
            commands: specs.iter().map(CommandSpec::line).collect(),
            steps: steps.clone(),
        });
        let inner = self.inner.clone();
        let guard = self.guard.clone().zip(door);
        let grace = self.grace;
        std::thread::spawn(move || {
            let fin = drive(
                run,
                &specs,
                cwd,
                &steps,
                &inner,
                guard.as_ref(),
                grace,
                sink.as_ref(),
            );
            if let Some((dir, _)) = &guard {
                let _ = std::fs::remove_file(dir.join("make.json"));
            }
            drop(guard);
            inner.lock().unwrap().current = None;
            sink.emit(fin);
        });
        Ok(run)
    }

    /// Stop run `run`: SIGTERM to the running child's whole process group, SIGKILL after the grace time.
    pub fn cancel(&self, run: u64) -> crate::Result<()> {
        let pgid = {
            let mut g = self.inner.lock().unwrap();
            match g.current.as_mut() {
                Some(c) if c.run == run => {
                    c.cancelled = true;
                    c.pgid
                }
                _ => return Err(format!("run {run} is not running")),
            }
        };
        if pgid > 0 {
            kill_group(pgid, libc::SIGTERM);
            let inner = self.inner.clone();
            let grace = self.grace;
            std::thread::spawn(move || {
                std::thread::sleep(grace);
                let still = inner
                    .lock()
                    .unwrap()
                    .current
                    .as_ref()
                    .is_some_and(|c| c.run == run && c.pgid == pgid);
                if still {
                    kill_group(pgid, libc::SIGKILL);
                }
            });
        }
        Ok(())
    }
}

fn kill_group(pgid: i32, sig: i32) {
    // SAFETY: killpg only sends a signal; a stale group id fails with ESRCH and nothing happens.
    unsafe {
        libc::killpg(pgid, sig);
    }
}

fn group_alive(pgid: i32) -> bool {
    // SAFETY: signal 0 only asks whether the group has a process left.
    unsafe { libc::killpg(pgid, 0) == 0 }
}

#[allow(clippy::too_many_arguments)]
fn drive(
    run: u64,
    specs: &[CommandSpec],
    cwd: Option<PathBuf>,
    steps: &[String],
    inner: &Arc<Mutex<Inner>>,
    guard: Option<&(PathBuf, Arc<File>)>,
    grace: Duration,
    sink: &dyn Sink,
) -> RunEvent {
    let total = steps.len();
    let mut at = 0usize; // steps before this one have started
    let fin = |ok, code, cancelled, error: Option<String>| RunEvent::Finished {
        run,
        version: None,
        ok,
        code,
        cancelled,
        error,
    };
    for spec in specs {
        if inner
            .lock()
            .unwrap()
            .current
            .as_ref()
            .is_some_and(|c| c.cancelled)
        {
            return fin(false, None, true, None);
        }
        let mut cmd = Command::new(&spec.program);
        for k in crate::gate::MODEL_VARS {
            cmd.env_remove(k);
        }
        cmd.args(&spec.args)
            .envs(spec.env.iter().cloned())
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        cmd.process_group(0);
        if let Some(d) = &cwd {
            cmd.current_dir(d);
        }
        if let Some((_, door)) = guard {
            let fd = door.as_raw_fd();
            // SAFETY: only fcntl, between fork and exec, on a descriptor this thread keeps open past the spawn. The child
            // keeps the lock: it is let go when the last of the run is gone, whatever became of the app.
            unsafe {
                cmd.pre_exec(move || match libc::fcntl(fd, libc::F_SETFD, 0) {
                    -1 => Err(std::io::Error::last_os_error()),
                    _ => Ok(()),
                });
            }
        }
        let mut child = match cmd.spawn() {
            Ok(c) => c,
            Err(e) => {
                return fin(
                    false,
                    None,
                    false,
                    Some(format!("could not start {}: {e}", spec.program)),
                );
            }
        };
        if let Some((dir, _)) = guard {
            let left = Left {
                pgid: child.id() as i32,
                asset: spec.args.get(2).cloned().unwrap_or_default(),
            };
            if let Err(e) = crate::versions::write_json(&dir.join("make.json"), &left) {
                eprintln!("{e}");
            }
        }
        {
            let mut g = inner.lock().unwrap();
            if let Some(c) = g.current.as_mut() {
                c.pgid = child.id() as i32;
                if c.cancelled {
                    kill_group(c.pgid, libc::SIGTERM);
                }
            }
        }
        let (tx, rx) = mpsc::channel::<(&'static str, String)>();
        let readers: Vec<_> = [
            (
                "stdout",
                child
                    .stdout
                    .take()
                    .map(|s| Box::new(s) as Box<dyn Read + Send>),
            ),
            (
                "stderr",
                child
                    .stderr
                    .take()
                    .map(|s| Box::new(s) as Box<dyn Read + Send>),
            ),
        ]
        .into_iter()
        .filter_map(|(name, r)| r.map(|r| (name, r)))
        .map(|(name, r)| {
            let tx = tx.clone();
            std::thread::spawn(move || {
                let mut r = BufReader::new(r);
                let mut buf = vec![];
                while r.read_until(b'\n', &mut buf).is_ok_and(|n| n > 0) {
                    let line = String::from_utf8_lossy(&buf)
                        .trim_end_matches(['\n', '\r'])
                        .to_string();
                    if tx.send((name, line)).is_err() {
                        break;
                    }
                    buf.clear();
                }
            })
        })
        .collect();
        drop(tx);
        for (stream, line) in rx {
            if let Some(step) = step_from_line(&line) {
                // the next start of this step at or after where the run is
                if let Some(i) = steps
                    .iter()
                    .enumerate()
                    .skip(at.saturating_sub(1))
                    .find(|(_, s)| *s == step)
                    .map(|(i, _)| i)
                    && i + 1 != at
                {
                    at = i + 1;
                    sink.emit(RunEvent::Progress {
                        run,
                        version: None,
                        step: step.to_string(),
                        index: i,
                        total,
                        overall: None,
                    });
                }
            }
            if let Some(d) = detail_from_line(run, &line) {
                sink.emit(d);
            }
            // the line is still a log line, so it stays in run.log
            sink.emit(RunEvent::Log {
                run,
                version: None,
                stream,
                line,
            });
        }
        for r in readers {
            let _ = r.join();
        }
        let status = child.wait();
        // the run is over when all of its group is: a model that outlives make-asset must not meet the next one's
        let group = child.id() as i32;
        let t = Instant::now();
        while group_alive(group) {
            if t.elapsed() > grace {
                kill_group(group, libc::SIGKILL);
                break;
            }
            std::thread::sleep(Duration::from_millis(20));
        }
        let cancelled = {
            let mut g = inner.lock().unwrap();
            let c = g.current.as_mut();
            c.map(|c| {
                c.pgid = 0;
                c.cancelled
            })
            .unwrap_or(false)
        };
        match status {
            Err(e) => return fin(false, None, cancelled, Some(e.to_string())),
            Ok(s) if cancelled => return fin(false, s.code(), true, None),
            Ok(s) if !s.success() => {
                return fin(
                    false,
                    s.code(),
                    false,
                    Some(format!("{} stopped with {}", spec.program, s)),
                );
            }
            Ok(_) => {}
        }
    }
    fin(true, Some(0), false, None)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[derive(Default)]
    struct Collect(Mutex<Vec<RunEvent>>);
    impl Sink for Collect {
        fn emit(&self, ev: RunEvent) {
            self.0.lock().unwrap().push(ev);
        }
    }

    fn sh(script: &str, steps: &[&'static str]) -> CommandSpec {
        CommandSpec {
            program: "/bin/sh".into(),
            args: vec!["-c".into(), script.into()],
            env: vec![("FAKE".into(), "yes".into())],
            steps: steps.to_vec(),
        }
    }

    fn wait_done(sink: &Collect) -> RunEvent {
        let t = Instant::now();
        loop {
            if let Some(f) = sink
                .0
                .lock()
                .unwrap()
                .iter()
                .find(|e| matches!(e, RunEvent::Finished { .. }))
            {
                return f.clone();
            }
            assert!(t.elapsed() < Duration::from_secs(10), "run did not finish");
            std::thread::sleep(Duration::from_millis(20));
        }
    }

    fn alive(pid: i32) -> bool {
        // SAFETY: signal 0 only checks the process exists
        unsafe { libc::kill(pid, 0) == 0 }
    }

    #[test]
    fn streams_lines_and_progress_from_a_fake_make_asset() {
        let sink = Arc::new(Collect::default());
        let r = Runner::new();
        let fake = "echo \"+ py master/master.py x\"; echo env=$FAKE; echo oops >&2; \
                    echo \"+ py check_master.py x\"; echo \"+ py roblox/export_roblox.py x\"; echo done: x";
        let id = r
            .start(
                vec![
                    sh(fake, &["master", "roblox"]),
                    sh("echo \"+ py verify/verify.py\"", &["verify"]),
                ],
                None,
                sink.clone(),
            )
            .unwrap();
        let fin = wait_done(&sink);
        assert_eq!(
            fin,
            RunEvent::Finished {
                run: id,
                version: None,
                ok: true,
                code: Some(0),
                cancelled: false,
                error: None
            }
        );
        let ev = sink.0.lock().unwrap().clone();
        assert!(
            matches!(&ev[0], RunEvent::Started { steps, .. } if steps == &["master", "roblox", "verify"])
        );
        let logs: Vec<_> = ev
            .iter()
            .filter_map(|e| {
                if let RunEvent::Log { line, .. } = e {
                    Some(line.as_str())
                } else {
                    None
                }
            })
            .collect();
        assert!(logs.contains(&"env=yes"));
        assert!(
            ev.iter().any(
                |e| matches!(e, RunEvent::Log { stream: "stderr", line, .. } if line == "oops")
            )
        );
        let prog: Vec<_> = ev
            .iter()
            .filter_map(|e| {
                if let RunEvent::Progress {
                    step, index, total, ..
                } = e
                {
                    Some((step.as_str(), *index, *total))
                } else {
                    None
                }
            })
            .collect();
        // check_master is still the master step: no second progress event for it
        assert_eq!(prog, [("master", 0, 3), ("roblox", 1, 3), ("verify", 2, 3)]);
        assert_eq!(r.running(), None);
    }

    #[test]
    fn progress_lines_become_details() {
        let sink = Arc::new(Collect::default());
        let r = Runner::new();
        let script = r#"echo '+ py stages/generate/run.py --out x'; echo '@progress {"step": "generate", "done": 0.42, "what": "Building the source mesh", "image": "concept/sheet.png"}'; echo '@progress not json'"#;
        r.start(vec![sh(script, &["generate"])], None, sink.clone())
            .unwrap();
        wait_done(&sink);
        let ev = sink.0.lock().unwrap().clone();
        let details: Vec<_> = ev
            .iter()
            .filter(|e| matches!(e, RunEvent::Detail { .. }))
            .collect();
        assert_eq!(details.len(), 1);
        assert!(
            matches!(details[0], RunEvent::Detail { step, done, what: Some(w), image: Some(i), .. }
            if step == "generate" && (*done - 0.42).abs() < 1e-9 && w == "Building the source mesh" && i == "concept/sheet.png")
        );
        let wire = serde_json::to_value(details[0].clone().with_version(3)).unwrap();
        assert_eq!(wire["kind"], "detail");
        assert_eq!(wire["n"], 3);
        // both lines also stay log lines
        assert_eq!(
            ev.iter()
                .filter(
                    |e| matches!(e, RunEvent::Log { line, .. } if line.starts_with("@progress"))
                )
                .count(),
            2
        );
        assert!(
            detail_from_line(1, "@progress {\"done\": 1}").is_none(),
            "no step, no detail"
        );
        // what a still number needs (docs/generator.md 7.8), as trellis_progress.py prints it
        let said = |line: &str| serde_json::to_value(detail_from_line(1, line).unwrap()).unwrap();
        let cut = said(
            r#"@progress {"step": "generate", "done": 0.02, "what": "Cutting out drawing 2 of 4", "part": "cut", "started": 1797457264.3, "usual": [739, 1092], "note": "Nothing until this drawing is done."}"#,
        );
        assert_eq!(
            (&cut["part"], &cut["started"]),
            (&"cut".into(), &1797457264.3.into())
        );
        assert_eq!(cut["usual"], serde_json::json!([739, 1092]));
        assert_eq!(cut["note"], "Nothing until this drawing is done.");
        // none of them, or nonsense in them: the line still counts
        let odd = said(
            r#"@progress {"step": "generate", "started": "now", "usual": [9, 3], "note": ""}"#,
        );
        for k in ["part", "started", "usual", "note"] {
            assert!(odd[k].is_null() && wire[k].is_null(), "{k}");
        }
    }

    #[test]
    fn a_failing_step_stops_the_rest() {
        let sink = Arc::new(Collect::default());
        let r = Runner::new();
        r.start(
            vec![
                sh("echo first; exit 3", &["master"]),
                sh("echo never", &["verify"]),
            ],
            None,
            sink.clone(),
        )
        .unwrap();
        let fin = wait_done(&sink);
        assert!(matches!(
            fin,
            RunEvent::Finished {
                ok: false,
                code: Some(3),
                cancelled: false,
                ..
            }
        ));
        assert!(
            !sink
                .0
                .lock()
                .unwrap()
                .iter()
                .any(|e| matches!(e, RunEvent::Log { line, .. } if line == "never"))
        );
    }

    #[test]
    fn a_missing_program_is_an_error_not_a_hang() {
        let sink = Arc::new(Collect::default());
        let spec = CommandSpec {
            program: "/no/such/python".into(),
            args: vec![],
            env: vec![],
            steps: vec!["master"],
        };
        Runner::new().start(vec![spec], None, sink.clone()).unwrap();
        assert!(
            matches!(wait_done(&sink), RunEvent::Finished { ok: false, error: Some(e), .. } if e.contains("could not start"))
        );
    }

    #[test]
    fn one_run_at_a_time() {
        let sink = Arc::new(Collect::default());
        let r = Runner::new();
        let id = r
            .start(vec![sh("sleep 5", &["master"])], None, sink.clone())
            .unwrap();
        assert!(
            r.start(vec![sh("true", &["master"])], None, sink.clone())
                .unwrap_err()
                .contains("still going")
        );
        assert!(r.cancel(id + 7).is_err());
        r.cancel(id).unwrap();
        wait_done(&sink);
    }

    #[test]
    fn cancel_kills_the_whole_group_including_grandchildren() {
        let d = tempfile::tempdir().unwrap();
        let pidfile = d.path().join("grandchild.pid");
        let sink = Arc::new(Collect::default());
        let mut r = Runner::new();
        r.grace = Duration::from_millis(300);
        // the fake make-asset starts a sleeping grandchild (as make-asset starts sculta), then waits on it
        let script = format!(
            "sleep 30 & echo $! > {}; echo \"+ x/sculta reduce\"; wait",
            pidfile.display()
        );
        let id = r
            .start(
                vec![sh(&script, &["reduce"]), sh("echo never", &["unwrap"])],
                None,
                sink.clone(),
            )
            .unwrap();
        let t = Instant::now();
        while !pidfile.exists() || std::fs::read_to_string(&pidfile).unwrap().trim().is_empty() {
            assert!(t.elapsed() < Duration::from_secs(5));
            std::thread::sleep(Duration::from_millis(20));
        }
        let grandchild: i32 = std::fs::read_to_string(&pidfile)
            .unwrap()
            .trim()
            .parse()
            .unwrap();
        assert!(alive(grandchild));
        r.cancel(id).unwrap();
        let fin = wait_done(&sink);
        assert!(
            matches!(
                fin,
                RunEvent::Finished {
                    ok: false,
                    cancelled: true,
                    ..
                }
            ),
            "{fin:?}"
        );
        let t = Instant::now();
        while alive(grandchild) {
            assert!(
                t.elapsed() < Duration::from_secs(3),
                "grandchild {grandchild} survived the cancel"
            );
            std::thread::sleep(Duration::from_millis(20));
        }
        assert!(
            !sink
                .0
                .lock()
                .unwrap()
                .iter()
                .any(|e| matches!(e, RunEvent::Log { line, .. } if line == "never"))
        );
    }

    /// An app that is killed leaves its run going (its own process group). The next one stops it before anything else
    /// can start, and leaves every other process alone.
    #[test]
    fn a_run_left_by_a_killed_app_is_stopped_first() {
        let d = tempfile::tempdir().unwrap();
        let asset = d.path().join("hen").display().to_string();
        // the killed app: its child is started by a shell that goes away at once, so launchd is its parent
        let pid = d.path().join("pid");
        let script = format!(
            "set -m; /bin/sh -c 'sleep 60; echo never' -u '{asset}' >/dev/null 2>&1 & echo $! > '{}'",
            pid.display()
        );
        assert!(
            Command::new("/bin/bash")
                .args(["-c", &script])
                .status()
                .unwrap()
                .success()
        );
        let pgid: i32 = std::fs::read_to_string(&pid)
            .unwrap()
            .trim()
            .parse()
            .unwrap();
        assert!(alive(pgid));
        let left = |asset: &str| {
            crate::versions::write_json(
                &d.path().join("make.json"),
                &Left {
                    pgid,
                    asset: asset.into(),
                },
            )
            .unwrap()
        };
        // the same number but not that run: left alone
        left("/another/asset");
        Runner::guarded(d.path());
        assert!(alive(pgid));
        left(&asset);
        Runner::guarded(d.path());
        let t = Instant::now();
        while alive(pgid) {
            assert!(t.elapsed() < Duration::from_secs(5), "still running");
            std::thread::sleep(Duration::from_millis(20));
        }
    }

    #[test]
    fn the_lock_is_held_while_a_run_lives_and_a_second_runner_cannot_start() {
        let d = tempfile::tempdir().unwrap();
        let (a, b) = (Runner::guarded(d.path()), Runner::guarded(d.path()));
        let sink = Arc::new(Collect::default());
        let run = a
            .start(vec![sh("sleep 30", &[])], None, sink.clone())
            .unwrap();
        let refused = b.start(vec![sh("echo", &[])], None, Arc::new(Collect::default()));
        assert_eq!(refused.unwrap_err(), STILL);
        // a runner made while that app lives does not stop its run
        Runner::guarded(d.path());
        assert_eq!(a.running(), Some(run));
        a.close();
        assert_eq!(a.running(), None);
        assert!(matches!(
            wait_done(&sink),
            RunEvent::Finished {
                cancelled: true,
                ..
            }
        ));
        let sink = Arc::new(Collect::default());
        b.start(vec![sh("echo", &[])], None, sink.clone()).unwrap();
        wait_done(&sink);
        assert!(!d.path().join("make.json").exists());
    }
}
