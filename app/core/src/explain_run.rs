//! Runs `stages/edit/explain.py` for presentations (docs/decisions.md D79): the measuring, one presentation at a time in
//! the background; where marks stand; and pictures. No lock is held while Python runs. What it answers is only taken over
//! where it still fits: a presentation may be replaced, cleared away or changed meanwhile.
use crate::api::Refusal;
use crate::explain::{Found, Measured, Spot, limits, measured, measured_place, settled};
use crate::present::{Kept, Trouble};
use crate::runner::Sink;
use crate::service::Service;
use crate::settings::Settings;
use serde_json::{Value, json};
use std::collections::HashMap;
use std::io::{BufRead, BufReader, Write};
use std::os::unix::process::CommandExt;
use std::path::Path;
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::mpsc::{Receiver, RecvTimeoutError, channel};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

/// A measuring that says nothing for this long is stopped.
const SILENCE: Duration = Duration::from_secs(600);
/// As long as marks or a picture may take.
pub const PATIENCE: Duration = Duration::from_secs(120);

pub struct Runs {
    closing: AtomicBool,
    /// What runs now, so the app can stop it as it closes.
    live: Mutex<Vec<Proc>>,
    queue: Mutex<Queue>,
    /// Presentations whose marks are being placed. True: look again when it is done, something was added.
    placing: Mutex<HashMap<String, bool>>,
    /// Milliseconds; `SILENCE` but in tests.
    pub silence: AtomicU64,
}

impl Default for Runs {
    fn default() -> Runs {
        Runs {
            closing: AtomicBool::new(false),
            live: Mutex::default(),
            queue: Mutex::default(),
            placing: Mutex::default(),
            silence: AtomicU64::new(SILENCE.as_millis() as u64),
        }
    }
}

#[derive(Default)]
struct Queue {
    /// Asked last goes first: it is the one being looked at.
    waiting: Vec<(String, Arc<dyn Sink>)>,
    now: Option<Now>,
    /// A thread works through it.
    working: bool,
}

struct Now {
    id: String,
    proc: Option<Proc>,
    /// It was stopped to let another go first, or because its presentation is gone.
    stopped: bool,
}

/// A process this app started. Its number is only used while it is not collected yet, so never for another process.
#[derive(Clone)]
struct Proc(Arc<Mutex<Child>>);

impl Proc {
    fn stop(&self) {
        let mut c = self.0.lock().unwrap();
        if let Ok(None) = c.try_wait() {
            // SAFETY: killpg only sends a signal; the child leads a group of its own and is not collected yet
            unsafe {
                libc::killpg(c.id() as i32, libc::SIGKILL);
            }
        }
    }

    /// Wait for its end; one that closed its output and does not go is stopped.
    fn end(&self) -> bool {
        let t = Instant::now();
        loop {
            match self.0.lock().unwrap().try_wait() {
                Ok(Some(s)) => return s.success(),
                Err(_) => return false,
                Ok(None) => {}
            }
            if t.elapsed() > Duration::from_secs(5) {
                self.stop();
            }
            std::thread::sleep(Duration::from_millis(10));
        }
    }
}

/// explain.py at work: its lines, and the last thing it complained of.
struct Work {
    proc: Proc,
    lines: Receiver<String>,
    last: Receiver<String>,
}

impl Runs {
    pub fn closing(&self) -> bool {
        self.closing.load(Ordering::SeqCst)
    }

    pub fn close(&self) {
        // under the lock a start is made under, so none slips through
        let live = self.live.lock().unwrap();
        self.closing.store(true, Ordering::SeqCst);
        live.iter().for_each(Proc::stop);
    }

    fn start(&self, st: &Settings, what: &str, job: &Value, slow: bool) -> Result<Work, String> {
        let root = st
            .pipeline_root()
            .ok_or("set the Pipeline checkout in Settings: the measuring tool lives there")?;
        let script = root.join("stages/edit/explain.py");
        if !script.is_file() {
            return Err("the Pipeline checkout in Settings has no measuring tool".into());
        }
        let mut c = if slow {
            // it never takes the Mac from the person, nor from a make
            let mut c = Command::new("/usr/bin/nice");
            c.args(["-n", "10"]).arg(st.python());
            c
        } else {
            Command::new(st.python())
        };
        c.arg("-B")
            .arg(script)
            .arg(what)
            .envs(st.tool_env())
            .current_dir(&root)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .process_group(0);
        let mut live = self.live.lock().unwrap();
        if self.closing() {
            return Err("Pipeline is closing".into());
        }
        let mut child = c
            .spawn()
            .map_err(|e| format!("the measuring tool did not start: {e}"))?;
        let (stdin, out, err) = (child.stdin.take(), child.stdout.take(), child.stderr.take());
        let proc = Proc(Arc::new(Mutex::new(child)));
        live.push(proc.clone());
        drop(live);
        // each on its own thread, so none waits for another with a full pipe
        let text = job.to_string();
        std::thread::spawn(move || {
            if let Some(mut i) = stdin {
                let _ = i.write_all(text.as_bytes());
            }
        });
        let (say, lines) = channel();
        std::thread::spawn(move || {
            for l in out.into_iter().flat_map(|o| BufReader::new(o).split(b'\n')) {
                let Ok(l) = l else { return };
                if say.send(String::from_utf8_lossy(&l).into_owned()).is_err() {
                    return;
                }
            }
        });
        let (say, last) = channel();
        std::thread::spawn(move || {
            let mut last = String::new();
            for l in err.into_iter().flat_map(|e| BufReader::new(e).split(b'\n')) {
                let Ok(l) = l else { break };
                let l = String::from_utf8_lossy(&l).trim().to_string();
                if !l.is_empty() {
                    last = l;
                }
            }
            let _ = say.send(last);
        });
        Ok(Work { proc, lines, last })
    }

    /// It is over: did it end well, and what it said last.
    fn finish(&self, w: &Work) -> (bool, String) {
        let ok = w.proc.end();
        self.live
            .lock()
            .unwrap()
            .retain(|p| !Arc::ptr_eq(&p.0, &w.proc.0));
        let last = w.last.recv_timeout(Duration::from_secs(1));
        (ok, last.unwrap_or_default().chars().take(200).collect())
    }

    /// One job, one line of answer.
    pub fn ask(&self, st: &Settings, what: &str, job: &Value) -> Result<Value, String> {
        let w = self.start(st, what, job, false)?;
        let line = w.lines.recv_timeout(PATIENCE);
        if line.is_err() {
            w.proc.stop();
        }
        let (_, last) = self.finish(&w);
        if self.closing() {
            return Err("Pipeline is closing".into());
        }
        match line {
            Ok(l) => serde_json::from_str(&l)
                .map_err(|_| "the measuring tool's answer could not be read".to_string()),
            Err(RecvTimeoutError::Timeout) => Err("it took too long".into()),
            Err(RecvTimeoutError::Disconnected) => Err(stopped(&last)),
        }
    }

    /// The presentation is gone: stop measuring it.
    pub fn forget(&self, id: &str) {
        let mut q = self.queue.lock().unwrap();
        q.waiting.retain(|(w, _)| w != id);
        q.stop(id);
    }

    /// Its next round is there: that one goes first, then the rest of this one.
    pub fn stand_aside(&self, id: &str, sink: &Arc<dyn Sink>) {
        let mut q = self.queue.lock().unwrap();
        if q.stop(id) {
            q.waiting.insert(0, (id.to_string(), sink.clone()));
        }
    }
}

impl Queue {
    fn stop(&mut self, id: &str) -> bool {
        let Some(n) = self.now.as_mut().filter(|n| n.id == id && !n.stopped) else {
            return false;
        };
        n.stopped = true;
        if let Some(p) = &n.proc {
            p.stop();
        }
        true
    }
}

fn stopped(last: &str) -> String {
    if last.is_empty() {
        "the measuring stopped before it was done".into()
    } else {
        format!("the measuring stopped before it was done ({last})")
    }
}

/// Measure what is not measured of it, after what is measured now. Never waits.
pub fn measure_soon(svc: &Service, id: &str, sink: &Arc<dyn Sink>) {
    let runs = &svc.presents.runs;
    let mut q = runs.queue.lock().unwrap();
    if runs.closing() || q.now.as_ref().is_some_and(|n| n.id == id && !n.stopped) {
        return;
    }
    q.waiting.retain(|(w, _)| w != id);
    q.waiting.push((id.to_string(), sink.clone()));
    if q.working {
        return;
    }
    q.working = true;
    drop(q);
    let svc = svc.clone();
    std::thread::spawn(move || {
        loop {
            let runs = &svc.presents.runs;
            let (id, sink) = {
                let mut q = runs.queue.lock().unwrap();
                q.now = None;
                match q.waiting.pop().filter(|_| !runs.closing()) {
                    Some(next) => {
                        q.now = Some(Now {
                            id: next.0.clone(),
                            proc: None,
                            stopped: false,
                        });
                        next
                    }
                    None => {
                        q.waiting.clear();
                        q.working = false;
                        return;
                    }
                }
            };
            measure(&svc, &id, &sink);
        }
    });
}

/// Why nothing more is measured of it, unless the settings changed since.
pub fn trouble(st: &Settings, k: &Kept) -> Option<String> {
    let t = k.trouble.as_ref()?;
    (t.with == (st.pipeline_root(), st.python())).then(|| t.why.clone())
}

fn measure(svc: &Service, id: &str, sink: &Arc<dyn Sink>) {
    let (presents, st) = (&svc.presents, svc.get_settings());
    // a bone's place needs no measuring, so its paint is there at once
    place(svc, id, sink);
    let Ok(k) = presents.peek(id) else { return };
    let dir = presents.folder(id);
    let left = |k: &Kept| -> Vec<u32> {
        measured(&dir, &k.shown, None)
            .iter()
            .filter(|m| !settled(m))
            .map(|m| m.item)
            .collect()
    };
    let todo = left(&k);
    if todo.is_empty() || trouble(&st, &k).is_some() {
        return;
    }
    let items: Vec<Value> = todo
        .iter()
        .map(|n| {
            let it = &k.shown.items[*n as usize - 1];
            let mut clips = it.clips();
            clips.truncate(limits().clips);
            json!({"item": n, "before": it.before.as_ref().map(|b| dir.join(&b.file)), "now": dir.join(&it.now.file), "clips": clips})
        })
        .collect();
    let tell = |trouble: Option<Trouble>| {
        if let Some(ev) = presents.measured(id, trouble) {
            sink.presentation(&ev);
            place(svc, id, sink);
        }
    };
    let went = follow(svc, &st, id, &json!({"out": dir, "items": items}), &|| {
        tell(None)
    });
    let runs = &presents.runs;
    let put_aside = {
        let q = runs.queue.lock().unwrap();
        q.now.as_ref().is_some_and(|n| n.stopped)
    };
    let Ok(k) = presents.peek(id) else {
        // cleared away while it was measured: what was written after that goes too
        let _ = std::fs::remove_dir_all(&dir);
        return;
    };
    if put_aside || runs.closing() || left(&k).is_empty() {
        return;
    }
    tell(Some(Trouble {
        why: went.err().unwrap_or_else(|| stopped("")),
        with: (st.pipeline_root(), st.python()),
    }));
}

/// Run one measuring to its end, telling of every line.
fn follow(
    svc: &Service,
    st: &Settings,
    id: &str,
    job: &Value,
    tell: &dyn Fn(),
) -> Result<(), String> {
    let runs = &svc.presents.runs;
    let w = runs.start(st, "measure", job, true)?;
    {
        let mut q = runs.queue.lock().unwrap();
        match q.now.as_mut().filter(|n| n.id == id) {
            Some(n) if !n.stopped => n.proc = Some(w.proc.clone()),
            // put aside between asking and starting
            _ => w.proc.stop(),
        }
    }
    let silence = Duration::from_millis(runs.silence.load(Ordering::SeqCst));
    let mut late = false;
    loop {
        match w.lines.recv_timeout(silence) {
            Ok(l) if serde_json::from_str::<Value>(&l).is_ok_and(|v| v["item"].is_u64()) => tell(),
            Ok(_) => {}
            Err(RecvTimeoutError::Timeout) => {
                late = true;
                w.proc.stop();
                break;
            }
            Err(RecvTimeoutError::Disconnected) => break,
        }
    }
    let (ok, last) = runs.finish(&w);
    if late {
        return Err("the measuring took too long and was stopped".into());
    }
    if ok { Ok(()) } else { Err(stopped(&last)) }
}

// ---- where marks stand ----

/// `place`, on a thread of its own; and measure what is not measured, which the numbers wait for.
pub fn place_soon(svc: &Service, id: &str, sink: &Arc<dyn Sink>) {
    let (svc, id, sink) = (svc.clone(), id.to_string(), sink.clone());
    std::thread::spawn(move || {
        place(&svc, &id, &sink);
        if svc.presents.peek(&id).is_ok_and(|k| !k.to_look.is_empty()) {
            measure_soon(&svc, &id, &sink);
        }
    });
}

/// Look up the marks that wait for it: their spots, words, bones and numbers. One at a time for a presentation; asked
/// while it goes on, it goes round once more.
fn place(svc: &Service, id: &str, sink: &Arc<dyn Sink>) {
    let placing = &svc.presents.runs.placing;
    {
        let mut p = placing.lock().unwrap();
        if let Some(again) = p.get_mut(id) {
            *again = true;
            return;
        }
        p.insert(id.to_string(), false);
    }
    loop {
        if let Some(ev) = place_once(svc, id) {
            sink.presentation(&ev);
        }
        let mut p = placing.lock().unwrap();
        match p.get_mut(id) {
            Some(again) if *again => *again = false,
            _ => {
                p.remove(id);
                return;
            }
        }
    }
}

struct Asked {
    mark: String,
    /// As it was: a mark that changed meanwhile is left to its own asking.
    was: (Vec<Spot>, Option<String>, Option<f64>),
    place: Option<Value>,
    /// Its clip is measured, or never will be: there is nothing more to wait for.
    last: bool,
}

fn place_once(svc: &Service, id: &str) -> Option<crate::explain::PresentationEvent> {
    let k = svc.presents.peek(id).ok()?;
    if k.to_look.is_empty() {
        return None;
    }
    let st = svc.get_settings();
    let dir = svc.presents.folder(id);
    let all = measured(&dir, &k.shown, trouble(&st, &k).as_deref());
    let mut asked = vec![];
    let mut job = vec![];
    for (mark, place) in &k.to_look {
        let Some(m) = k.shown.marks.iter().find(|m| m.id == *mark) else {
            continue;
        };
        let (Some(it), Some(ms)) = (
            k.shown.items.get(m.item as usize - 1),
            all.get(m.item as usize - 1),
        ) else {
            continue;
        };
        let last = has_clip(ms, m.clip.as_ref().or(it.clip.as_ref()));
        let waits = match place {
            Some(p) => measured_place(p),
            None => m.place.is_some(),
        };
        if waits && !last {
            continue;
        }
        let place_or_spots = place.clone().unwrap_or_else(|| json!({"spots": m.spots}));
        job.push(json!({"key": mark, "item": m.item, "side": m.side, "place": place_or_spots, "clip": m.clip, "at": m.at, "view": m.view}));
        asked.push(Asked {
            mark: mark.clone(),
            was: (m.spots.clone(), m.clip.clone(), m.at),
            place: place.clone(),
            last,
        });
    }
    if asked.is_empty() {
        return None;
    }
    let found = find_places(svc, &k, job);
    if svc.presents.runs.closing() {
        return None;
    }
    svc.presents
        .fill_in(id, |k| {
            for (i, a) in asked.iter().enumerate() {
                let Some(m) = k.shown.marks.iter_mut().find(|m| m.id == a.mark) else {
                    k.to_look.remove(&a.mark);
                    continue;
                };
                let same = (&m.spots, &m.clip, &m.at) == (&a.was.0, &a.was.1, &a.was.2)
                    && k.to_look.get(&a.mark) == Some(&a.place);
                if !same {
                    continue;
                }
                match found.as_ref().map(|f| &f[i]) {
                    Ok(Ok(f)) => {
                        if a.place.is_some() {
                            m.spots = f.spots.clone();
                            m.clip = f.clip.clone().or(m.clip.take());
                            m.at = f.at.or(m.at);
                            m.problem = None;
                        }
                        m.view = m.view.or(f.view);
                        m.place = f.place.clone();
                        m.bones = f.bones.clone();
                        m.numbers = f.numbers.clone();
                        k.to_look.insert(a.mark.clone(), None);
                    }
                    // the tool itself failed before the measuring: it is asked again after it
                    Err(_) if !a.last => continue,
                    Ok(Err(r)) => {
                        if a.place.is_some() {
                            m.spots.clear();
                            m.problem = Some(r.error.clone());
                        }
                        k.to_look.remove(&a.mark);
                    }
                    Err(e) => {
                        if a.place.is_some() && m.spots.is_empty() {
                            m.problem = Some(format!("it could not be placed: {e}"));
                        }
                        k.to_look.remove(&a.mark);
                    }
                }
                if a.last {
                    k.to_look.remove(&a.mark);
                }
            }
            Ok(())
        })
        .ok()
        .flatten()
}

/// Is this clip measured, or will it never be?
pub fn has_clip(m: &Measured, clip: Option<&String>) -> bool {
    settled(m) || m.clips.iter().any(|c| c.clip.as_ref() == clip)
}

/// Ask explain.py where marks stand. One answer for each of `marks`, in order; an error when it could not be asked.
pub fn find_places(
    svc: &Service,
    k: &Kept,
    marks: Vec<Value>,
) -> Result<Vec<Result<Found, Refusal>>, String> {
    let dir = svc.presents.folder(&k.shown.id);
    let items: Vec<Value> = k
        .shown
        .items
        .iter()
        .enumerate()
        .filter(|(i, _)| marks.iter().any(|m| m["item"] == i + 1))
        .map(|(i, it)| {
            let m = dir.join(format!("{}-measure.json", i + 1));
            json!({"item": i + 1, "before": it.before.as_ref().map(|b| dir.join(&b.file)), "now": dir.join(&it.now.file),
                "clip": it.clip, "measured": Some(m).filter(|m: &std::path::PathBuf| m.is_file())})
        })
        .collect();
    let keys: Vec<Value> = marks.iter().map(|m| m["key"].clone()).collect();
    let answer = svc.presents.runs.ask(
        &svc.get_settings(),
        "marks",
        &json!({"items": items, "marks": marks}),
    )?;
    let list = answer["marks"].as_array().cloned().unwrap_or_default();
    Ok(keys
        .iter()
        .map(|key| {
            let a = list
                .iter()
                .find(|a| a["key"] == *key)
                .ok_or("the measuring tool said nothing of it")?;
            if a["ok"] != true {
                let valid = a["valid"].as_array().into_iter().flatten();
                return Err(Refusal::with(
                    a["error"].as_str().unwrap_or("it could not be placed"),
                    valid
                        .filter_map(|v| v.as_str().map(str::to_string))
                        .collect(),
                ));
            }
            let mut f: Found = serde_json::from_value(a.clone())
                .map_err(|_| "the measuring tool's answer could not be read")?;
            f.spots.truncate(limits().spots);
            if f.spots.is_empty() {
                return Err("no place was found for it".into());
            }
            Ok(f)
        })
        .collect())
}

/// Take what is not among the newest `keep` pictures away.
pub fn prune_pictures(dir: &Path, all: &[u64], keep: usize) {
    for n in &all[..all.len().saturating_sub(keep)] {
        let _ = std::fs::remove_file(dir.join(format!("look-{n}.png")));
    }
}
