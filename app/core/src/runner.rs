//! Runs `bin/make-asset` as child processes, one run at a time: streams every output line, reports which step
//! is running from the `+ command` lines make-asset prints, and cancels the whole process group (make-asset starts
//! sculta, Python and Marigold as children of its own; killing only make-asset would leave them running).
use crate::flow::{CommandSpec, step_from_line};
use serde::Serialize;
use std::io::{BufRead, BufReader, Read};
use std::os::unix::process::CommandExt;
use std::path::PathBuf;
use std::process::{Command, Stdio};
use std::sync::mpsc;
use std::sync::{Arc, Mutex};
use std::time::Duration;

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
    },
    /// A step's own progress, from a `@progress {json}` line it printed (docs/generator.md 7.8). `done` is 0 to 1;
    /// `image` is relative to the version folder (the sheet, shown as soon as it exists).
    Detail {
        run: u64,
        #[serde(rename = "n")]
        version: Option<u32>,
        step: String,
        done: f64,
        what: Option<String>,
        image: Option<String>,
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
    /// An agent asked to show Stephen a model (`pipeline show`).
    fn show(&self, _req: &crate::show::ShowRequest) {}
    /// A model's install moved on (`model-event`).
    fn model(&self, _ev: crate::install::ModelEvent) {}
}

/// A `@progress {"step", "done", "what", "image"}` line as a Detail event (without its run). Anything else: None.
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
    })
}

#[derive(Default)]
struct Inner {
    next: u64,
    current: Option<Current>,
}

struct Current {
    run: u64,
    /// The running child's process group (its pid), 0 between children.
    pgid: i32,
    cancelled: bool,
}

#[derive(Clone, Default)]
pub struct Runner {
    inner: Arc<Mutex<Inner>>,
    /// How long cancel waits after SIGTERM before SIGKILL.
    pub grace: Duration,
}

impl Runner {
    pub fn new() -> Runner {
        Runner {
            inner: Arc::default(),
            grace: Duration::from_secs(3),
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
        let run = {
            let mut g = self.inner.lock().unwrap();
            if let Some(c) = &g.current {
                return Err(format!("run {} is still going: cancel it or wait", c.run));
            }
            g.next += 1;
            let run = g.next;
            g.current = Some(Current {
                run,
                pgid: 0,
                cancelled: false,
            });
            run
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
        std::thread::spawn(move || {
            let fin = drive(run, &specs, cwd, &steps, &inner, sink.as_ref());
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

fn drive(
    run: u64,
    specs: &[CommandSpec],
    cwd: Option<PathBuf>,
    steps: &[String],
    inner: &Arc<Mutex<Inner>>,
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
    use std::time::Instant;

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
}
