//! `present` (docs/decisions.md D58): an agent puts one or more models in front of the person, each before and now side by
//! side, playing their clip together. A model is a finished version, an open edit session (as it is now, or at a point it
//! passed) or a .glb file. The app copies every one as it is asked, so the presentation still works after the session
//! closes or the file goes.
//!
//! ```text
//! <beside the settings>/presented/<id>/
//!     present.json   the title, who asked, and each item's files; what is said and painted there (explain.rs, D79)
//!     1-before.glb, 1-now.glb, 2-now.glb ...
//! ```
//!
//! One lock (`Presents::kept`) guards what is kept. Nothing slow runs under it: no Python, no copying, no waiting (a
//! waiter gives it back while it waits).
//!
//! It follows `show` (D19): it comes forward, unless the person is typing a note; then it waits as one line under the top
//! bar. It stays pending until the UI dismisses it, so a window that opens later still finds it, also after a restart.
use crate::api::{Ctx, Refusal};
use crate::edit;
use crate::explain::{
    self, Act, Ask, Changed, Did, Kind, Mark, MarkSide, NewMark, PresentationEvent, Round, Said,
    Who, limits, one,
};
use crate::explain_run::Runs;
use crate::service::Service;
use crate::state;
use crate::versions::{self, VersionState};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::{Condvar, Mutex};
use std::time::Instant;

/// One model of an item: the app's own copy.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Shown {
    /// Its file in the presentation's folder (`1-now.glb`).
    pub file: String,
    /// What it is, in words: "Version 3", "edited from Version 2", or the file's name.
    pub what: String,
    /// Its clips, in the file's order.
    pub clips: Vec<String>,
    /// The way it faces, when the asset.json beside it says so: the Half view keeps the skin of its right side (D77).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub front: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Item {
    pub name: String,
    pub before: Option<Shown>,
    pub now: Shown,
    /// The clip to play first. None: neither model has one.
    pub clip: Option<String>,
    /// One plain line under its name: what changed (D79).
    #[serde(default)]
    pub say: Option<String>,
    #[serde(default)]
    pub ask: Option<Ask>,
}

/// A presentation as the UI gets it, and as present.json keeps it.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Presented {
    pub id: String,
    pub title: String,
    pub by: String,
    pub at: String,
    /// True: the person was typing a note, so it waits for "Show me". False: the app came forward with it.
    pub held: bool,
    /// The earlier presentation it took the place of.
    #[serde(default)]
    pub replaces: Option<String>,
    pub items: Vec<Item>,
    // ---- D79; a present.json from before it has none of these ----
    /// Counts every change of what is kept here, so a window takes the newest of two answers.
    #[serde(default)]
    pub rev: u64,
    /// The heat map it opens with. None: off.
    #[serde(default)]
    pub heat: Option<Kind>,
    /// Opens with where that map got better or worse, instead of the map of each side.
    #[serde(default)]
    pub compare: bool,
    /// About the whole presentation.
    #[serde(default)]
    pub ask: Option<Ask>,
    /// In the order of their numbers.
    #[serde(default)]
    pub marks: Vec<Mark>,
    /// Said with no mark, oldest first.
    #[serde(default)]
    pub talk: Vec<Said>,
    #[serde(default = "one")]
    pub round: u32,
    /// The thread's rounds that are still kept, oldest first, this one too. Found as it is read.
    #[serde(default)]
    pub rounds: Vec<Round>,
    /// The next round, once there is one: this one can then only be read.
    #[serde(default)]
    pub replaced_by: Option<String>,
    /// An agent waits for the person's word now (`wait_presentation`). Found as it is read.
    #[serde(default)]
    pub listening: bool,
    /// The last thing the person did (`Act::seq`), and the last an agent surely got: it asked for what came after it.
    #[serde(default)]
    pub said: u64,
    #[serde(default)]
    pub heard: u64,
}

/// present.json: the presentation, and whether it still waits to be opened.
#[derive(Clone, PartialEq, Serialize, Deserialize)]
pub(crate) struct Kept {
    #[serde(flatten)]
    pub shown: Presented,
    pub pending: bool,
    /// What the person did, for `wait_presentation` (D79).
    #[serde(default)]
    pub log: Vec<Act>,
    /// The highest number a mark made in this round has had, removed ones too: no number is given twice.
    #[serde(default)]
    pub last_mark: u32,
    /// The numbers that came along from the round before: theirs for good.
    #[serde(default)]
    pub carried: Vec<u32>,
    /// Marks explain.py still has to look at, by id: the place an agent asked for, or null for one that has its spots
    /// and lacks its words or its numbers.
    #[serde(default)]
    pub to_look: BTreeMap<String, Option<Value>>,
    // ---- of this run of the app only ----
    /// How many `wait_presentation` calls wait on it now.
    #[serde(skip)]
    pub waiters: u32,
    /// Counts what the measuring wrote, for those who wait for it.
    #[serde(skip)]
    pub tick: u64,
    /// Why what is not measured will not be.
    #[serde(skip)]
    pub trouble: Option<Trouble>,
    /// The highest number a picture has had.
    #[serde(skip)]
    pub looks: u64,
}

/// Why the measuring stopped, and the settings it was tried with: with others it is tried again.
#[derive(Debug, Clone, PartialEq)]
pub(crate) struct Trouble {
    pub why: String,
    pub with: (Option<PathBuf>, String),
}

impl Kept {
    /// Something the person did.
    pub fn act(
        &mut self,
        what: Did,
        item: Option<u32>,
        mark: Option<u32>,
        pick: Option<String>,
        text: Option<String>,
    ) {
        self.shown.said += 1;
        self.log.push(Act {
            seq: self.shown.said,
            what,
            item,
            mark,
            pick,
            text: text.filter(|t| !t.is_empty()),
            made: versions::now(),
            round: self.shown.round,
        });
        let over = self.log.len().saturating_sub(limits().log);
        self.log.drain(..over);
    }

    /// A new mark, with the next free number. Over the limit, the agents' or the person's own: refused.
    pub fn add_mark(&mut self, who: Who, by: &str, m: NewMark) -> Result<Mark, Refusal> {
        if self.shown.marks.iter().filter(|m| m.who == who).count() >= limits().marks {
            return Err(full(who));
        }
        self.last_mark += 1;
        while self.carried.contains(&self.last_mark) {
            self.last_mark += 1;
        }
        let mark = Mark {
            id: format!("m-{:010x}", crate::make::random_seed() & 0xff_ffff_ffff),
            n: self.last_mark,
            item: m.item,
            side: m.side,
            who,
            by: by.to_string(),
            made: versions::now(),
            spots: m.spots,
            clip: m.clip,
            at: m.at,
            view: m.view,
            heat: m.heat,
            place: m.place,
            bones: m.bones,
            numbers: m.numbers,
            text: m.text,
            replies: vec![],
            done: false,
            problem: None,
            round: self.shown.round,
        };
        if let Some(look) = m.look {
            self.to_look.insert(mark.id.clone(), look);
        }
        let i = self.shown.marks.partition_point(|m| m.n < mark.n);
        self.shown.marks.insert(i, mark.clone());
        Ok(mark)
    }

    /// Take over what the next round of `old` keeps: the log, and the person's marks that are not done, with their numbers. A
    /// mark of an item that is not there any more becomes a line of talk, so its words are not lost.
    fn follow(&mut self, old: &Kept) {
        let there = |i: u32| -> Option<u32> {
            let name = &old.shown.items.get(i.checked_sub(1)? as usize)?.name;
            let same = |x: &Item| x.name == *name;
            let mine = &self.shown.items;
            if mine.get(i as usize - 1).is_some_and(same) {
                return Some(i);
            }
            mine.iter().position(same).map(|p| p as u32 + 1)
        };
        self.log = old.log.clone();
        for a in &mut self.log {
            a.item = a.item.and_then(there);
        }
        self.shown.said = old.shown.said;
        self.shown.heard = old.shown.heard;
        self.shown.round = old.shown.round + 1;
        let theirs = |m: &&Mark| m.who == Who::Person && !m.done;
        for m in old.shown.marks.iter().filter(theirs) {
            let Some(i) = there(m.item) else {
                let name = old
                    .shown
                    .items
                    .get((m.item as usize).wrapping_sub(1))
                    .map_or("", |i| i.name.as_str());
                let words = if m.text.trim().is_empty() {
                    "painted here"
                } else {
                    &m.text
                };
                self.shown.talk.push(Said {
                    who: Who::Person,
                    by: m.by.clone(),
                    text: format!("{name}: {words}"),
                    made: m.made.clone(),
                });
                self.shown
                    .talk
                    .extend(m.replies.iter().filter(|r| r.who == Who::Person).cloned());
                continue;
            };
            let it = &self.shown.items[i as usize - 1];
            let mut m = m.clone();
            m.item = i;
            m.clip = m.clip.filter(|c| it.clips().contains(c));
            if it.before.is_none() {
                m.side = MarkSide::Both;
            }
            (m.place, m.problem) = (None, None);
            m.bones.clear();
            m.numbers.clear();
            self.to_look.insert(m.id.clone(), None);
            self.carried.push(m.n);
            self.shown.marks.push(m);
        }
    }
}

impl Item {
    /// Every clip either side has: the one it opens with first.
    pub fn clips(&self) -> Vec<String> {
        let theirs = self.before.iter().flat_map(|b| &b.clips);
        let mut all: Vec<String> = vec![];
        for c in self.clip.iter().chain(&self.now.clips).chain(theirs) {
            if !all.contains(c) {
                all.push(c.clone());
            }
        }
        all
    }
}

/// The agents' marks and the person's are counted apart, so neither side's keep the other from pointing at anything.
pub(crate) fn full(who: Who) -> Refusal {
    let whose = match who {
        Who::Agent => "agents' marks: remove some of yours",
        Who::Person => "marks of the person's own: remove some",
    };
    Refusal::new(format!(
        "a presentation holds at most {} {whose} first",
        limits().marks
    ))
}

/// At most this many are kept; the oldest go first.
const KEEP: usize = 20;
/// How often one who waits is looked after.
const PULSE: std::time::Duration = std::time::Duration::from_millis(500);
const FILE: &str = "present.json";

/// The presentations, oldest first, and the folder their models are in.
pub struct Presents {
    dir: PathBuf,
    kept: Mutex<Vec<Kept>>,
    /// Something in `kept` changed: for those who wait.
    changed: Condvar,
    /// The Python that measures them (explain_run.rs).
    pub(crate) runs: Runs,
}

/// What `keep` did.
struct Placed {
    shown: Presented,
    /// The round before it, as it is now.
    old: Option<PresentationEvent>,
    /// Pushed out to make room.
    cleared: Vec<String>,
}

fn at_id(all: &[Kept], id: &str) -> Option<usize> {
    all.iter().position(|k| k.shown.id == id)
}

/// The rounds of the thread `k` is in that are kept, oldest first.
fn rounds(all: &[Kept], k: &Kept) -> Vec<Round> {
    let find = |id: &Option<String>| Some(&all[at_id(all, id.as_deref()?)?]);
    let mut out = vec![k];
    while let Some(b) = find(&out[0].shown.replaces).filter(|_| out.len() < all.len()) {
        out.insert(0, b);
    }
    while let Some(n) =
        find(&out[out.len() - 1].shown.replaced_by).filter(|_| out.len() < all.len())
    {
        out.push(n);
    }
    out.iter()
        .map(|k| Round {
            id: k.shown.id.clone(),
            round: k.shown.round,
            title: k.shown.title.clone(),
            at: k.shown.at.clone(),
        })
        .collect()
}

/// A presentation as it is read: what is kept of it, its rounds, and whether an agent listens.
fn view(all: &[Kept], k: &Kept) -> Presented {
    Presented {
        listening: k.waiters > 0,
        rounds: rounds(all, k),
        ..k.shown.clone()
    }
}

/// Only the newest round takes anything new. The refusal names it.
fn newest_only(all: &[Kept], k: &Kept) -> Result<(), Refusal> {
    if k.shown.replaced_by.is_none() {
        return Ok(());
    }
    let last = rounds(all, k).pop().map(|r| r.id).unwrap_or_default();
    if last == k.shown.id {
        return Ok(()); // the next round was cleared away
    }
    Err(Refusal::with(
        format!(
            "the presentation \"{}\" has a next round, \"{last}\": speak there",
            k.shown.id
        ),
        vec![last],
    ))
}

impl Presents {
    pub fn load(dir: &Path) -> Presents {
        let mut kept: Vec<Kept> = vec![];
        for e in std::fs::read_dir(dir).into_iter().flatten().flatten() {
            let name = e.file_name().to_string_lossy().into_owned();
            if name.starts_with(".new-") {
                // the app stopped while it was being copied
                let _ = std::fs::remove_dir_all(e.path());
                continue;
            }
            if let Some(k) = std::fs::read(e.path().join(FILE))
                .ok()
                .and_then(|b| serde_json::from_slice::<Kept>(&b).ok())
                .filter(|k| k.shown.id == name)
            {
                kept.push(k);
            }
        }
        kept.sort_by(|a, b| (&a.shown.at, a.shown.round).cmp(&(&b.shown.at, b.shown.round)));
        // the app stopped after a next round was written and before the earlier one was told
        for i in 0..kept.len() {
            let (id, before) = (kept[i].shown.id.clone(), kept[i].shown.replaces.clone());
            if let Some(o) = before.and_then(|b| at_id(&kept, &b)) {
                kept[o].shown.replaced_by = Some(id);
                kept[o].pending = false;
            }
        }
        Presents {
            dir: dir.to_path_buf(),
            kept: Mutex::new(kept),
            changed: Condvar::new(),
            runs: Runs::default(),
        }
    }

    pub fn pending(&self) -> Vec<Presented> {
        let k = self.kept.lock().unwrap();
        k.iter()
            .filter(|x| x.pending)
            .map(|x| view(&k, x))
            .collect()
    }

    pub fn read(&self, id: &str) -> crate::Result<Presented> {
        let k = self.kept.lock().unwrap();
        at_id(&k, id)
            .map(|i| view(&k, &k[i]))
            .ok_or_else(|| gone(id))
    }

    /// The person opened it, or does not want it now. Its models stay until newer ones push it out.
    pub fn dismiss(&self, id: &str) -> crate::Result<()> {
        let mut all = self.kept.lock().unwrap();
        let i = at_id(&all, id).ok_or_else(|| gone(id))?;
        all[i].pending = false;
        self.write(&all[i])
    }

    /// One of its files: a model, a heat file its measurements name, or a picture an agent asked for. Only those: `rel`
    /// is never read as a path.
    pub fn file(&self, id: &str, rel: &str) -> crate::Result<Vec<u8>> {
        let p = self.read(id)?;
        let model = p
            .items
            .iter()
            .flat_map(|i| i.before.iter().chain([&i.now]))
            .any(|s| s.file == rel);
        if !model && !explain::is_picture(rel) && !explain::is_heat(&self.folder(id), rel) {
            return Err(format!("the presentation {id} has no model {rel}"));
        }
        let f = self.dir.join(id).join(rel);
        std::fs::read(&f).map_err(|e| format!("{}: {e}", f.display()))
    }

    // ---- what explain.rs and explain_run.rs do with them (D79) ----

    /// Its folder. Only ever for an id found in `kept`.
    pub(crate) fn folder(&self, id: &str) -> PathBuf {
        self.dir.join(id)
    }

    fn write(&self, k: &Kept) -> crate::Result<()> {
        versions::write_json(&self.dir.join(&k.shown.id).join(FILE), k)
    }

    /// All that is kept of one, as it is now.
    pub(crate) fn peek(&self, id: &str) -> Result<Kept, Refusal> {
        let all = self.kept.lock().unwrap();
        at_id(&all, id)
            .map(|i| all[i].clone())
            .ok_or_else(|| Refusal::new(gone(id)))
    }

    /// As `peek`, for one that still takes something new.
    pub(crate) fn open(&self, id: &str) -> Result<Kept, Refusal> {
        let all = self.kept.lock().unwrap();
        let i = at_id(&all, id).ok_or_else(|| Refusal::new(gone(id)))?;
        newest_only(&all, &all[i])?;
        Ok(all[i].clone())
    }

    /// Change what is kept of one: all of what `f` does, written before anyone hears of it, or nothing. Answers what `f`
    /// did, and the event to send when something is different.
    pub(crate) fn change<T>(
        &self,
        id: &str,
        f: impl FnOnce(&mut Kept) -> Result<T, Refusal>,
    ) -> Result<(T, Option<PresentationEvent>), Refusal> {
        self.change_in(id, true, f)
    }

    /// As `change`, also in an earlier round: for what is looked up, never for what is said.
    pub(crate) fn fill_in(
        &self,
        id: &str,
        f: impl FnOnce(&mut Kept) -> Result<(), Refusal>,
    ) -> Result<Option<PresentationEvent>, Refusal> {
        self.change_in(id, false, f).map(|(_, e)| e)
    }

    fn change_in<T>(
        &self,
        id: &str,
        newest: bool,
        f: impl FnOnce(&mut Kept) -> Result<T, Refusal>,
    ) -> Result<(T, Option<PresentationEvent>), Refusal> {
        let mut all = self.kept.lock().unwrap();
        let i = at_id(&all, id).ok_or_else(|| Refusal::new(gone(id)))?;
        if newest {
            newest_only(&all, &all[i])?;
        }
        let mut k = all[i].clone();
        let t = f(&mut k)?;
        if k == all[i] {
            return Ok((t, None));
        }
        let told = k.shown != all[i].shown;
        k.shown.rev += u64::from(told);
        self.write(&k)?;
        let ev = told.then(|| event(&k, Changed::Talk));
        all[i] = k;
        drop(all);
        self.changed.notify_all();
        Ok((t, ev))
    }

    /// Every one, the newest first, with what is kept of it.
    pub(crate) fn all(&self) -> Vec<(Presented, Kept)> {
        let all = self.kept.lock().unwrap();
        all.iter()
            .rev()
            .map(|k| (view(&all, k), k.clone()))
            .collect()
    }

    /// Something was measured, or will not be (`trouble`).
    pub(crate) fn measured(&self, id: &str, trouble: Option<Trouble>) -> Option<PresentationEvent> {
        let mut all = self.kept.lock().unwrap();
        let i = at_id(&all, id)?;
        let k = &mut all[i];
        k.tick += 1;
        k.trouble = trouble;
        let ev = event(k, Changed::Measured);
        drop(all);
        self.changed.notify_all();
        Some(ev)
    }

    /// Wait, holding no lock, until something was measured after `tick`, it is gone, or `until`.
    pub(crate) fn wait_measured(&self, id: &str, tick: u64, until: Instant) {
        let mut all = self.kept.lock().unwrap();
        while at_id(&all, id).is_some_and(|i| all[i].tick == tick) && !self.runs.closing() {
            let left = until.saturating_duration_since(Instant::now());
            if left.is_zero() {
                return;
            }
            all = self.changed.wait_timeout(all, left).unwrap().0;
        }
    }

    /// The number of its next picture.
    pub(crate) fn next_picture(&self, id: &str) -> Result<u64, Refusal> {
        let mut all = self.kept.lock().unwrap();
        let i = at_id(&all, id).ok_or_else(|| Refusal::new(gone(id)))?;
        if all[i].looks == 0 {
            // those of an earlier run of the app
            all[i].looks = explain::pictures(&self.folder(id)).pop().unwrap_or(0);
        }
        all[i].looks += 1;
        Ok(all[i].looks)
    }

    /// `wait_presentation`: what the person did after `after`, at once or as soon as they do it. The lock is given back
    /// while it waits. It tells `tell` when an agent begins or ends to listen, and what it has heard: an answer may be lost on its way, so
    /// what the person did counts as heard once an agent asks for what came after it. `gone`: whoever asked does not wait any more.
    pub(crate) fn wait(
        &self,
        id: &str,
        after: u64,
        until: Instant,
        gone_away: &dyn Fn() -> bool,
        tell: &dyn Fn(PresentationEvent),
    ) -> Result<Heard, Refusal> {
        let mut all = self.kept.lock().unwrap();
        let i = at_id(&all, id).ok_or_else(|| Refusal::new(gone(id)))?;
        newest_only(&all, &all[i])?;
        // a number of another presentation would keep it from ever hearing, and says nothing of what was heard here
        if after <= all[i].shown.said && all[i].shown.heard < after {
            all[i].shown.heard = after;
            // it is told even when this cannot be written: the acts themselves are on disk
            let _ = self.write(&all[i]);
            let ev = event(&all[i], Changed::Listening);
            drop(all);
            tell(ev);
            all = self.kept.lock().unwrap();
        }
        let i = at_id(&all, id).ok_or_else(|| Refusal::new(gone(id)))?;
        let after = after.min(all[i].shown.said);
        let mut counted = false;
        loop {
            // looked up again each time: others may have come or gone
            let i = at_id(&all, id).ok_or_else(|| Refusal::new(gone(id)))?;
            if self.runs.closing() {
                return Err("Pipeline is closing".into());
            }
            let k = &all[i];
            let next_round = k.shown.replaced_by.clone();
            let acts: Vec<Act> = if next_round.is_none() {
                k.log.iter().filter(|a| a.seq > after).cloned().collect()
            } else {
                vec![] // the next round has them
            };
            let left = until.saturating_duration_since(Instant::now());
            if next_round.is_none() && acts.is_empty() && !left.is_zero() {
                if !counted {
                    counted = true;
                    all[i].waiters += 1;
                    if all[i].waiters == 1 {
                        let ev = event(&all[i], Changed::Listening);
                        drop(all);
                        tell(ev);
                        all = self.kept.lock().unwrap();
                        continue;
                    }
                }
                // woken now and then to see whether whoever asked is still there
                all = self.changed.wait_timeout(all, left.min(PULSE)).unwrap().0;
                if gone_away() {
                    let ev = at_id(&all, id).and_then(|i| {
                        all[i].waiters = all[i].waiters.saturating_sub(1);
                        (all[i].waiters == 0).then(|| event(&all[i], Changed::Listening))
                    });
                    drop(all);
                    if let Some(ev) = ev {
                        tell(ev);
                    }
                    return Err("whoever asked went away".into());
                }
                continue;
            }
            let k = &mut all[i];
            let quiet = acts.is_empty() && next_round.is_none();
            let mut news = false;
            // a quiet one mostly asks again at once: whoever called takes it off a moment later (`stopped_listening`)
            if counted && !quiet {
                k.waiters -= 1;
                news = k.waiters == 0;
            }
            let next = if next_round.is_none() {
                k.shown.said
            } else {
                after
            };
            let heard = Heard {
                quiet,
                next,
                marks: k
                    .shown
                    .marks
                    .iter()
                    .filter(|m| acts.iter().any(|a| a.about(m)))
                    .cloned()
                    .collect(),
                acts,
                replaced_by: next_round,
                still_counted: counted && quiet,
            };
            let ev = news.then(|| event(k, Changed::Listening));
            drop(all);
            if let Some(ev) = ev {
                tell(ev);
            }
            return Ok(heard);
        }
    }

    /// A quiet wait is over and nobody asked again.
    pub(crate) fn stopped_listening(&self, id: &str) -> Option<PresentationEvent> {
        let mut all = self.kept.lock().unwrap();
        let i = at_id(&all, id)?;
        all[i].waiters = all[i].waiters.saturating_sub(1);
        (all[i].waiters == 0).then(|| event(&all[i], Changed::Listening))
    }

    /// The app is closing: whoever waits is let go, and what Python runs for them is stopped.
    pub fn close(&self) {
        self.runs.close();
        // taken, so nobody is between looking and waiting
        drop(self.kept.lock().unwrap());
        self.changed.notify_all();
    }

    /// May `by` put a new one in the place of `id`?
    fn replaceable(&self, id: &str, by: &str) -> Result<(), Refusal> {
        replaceable(&self.kept.lock().unwrap(), id, by)
    }

    /// Put the copied folder `new` in place, as the next round of `replace` when there is one: the person's word goes on
    /// in it, and the earlier round can only be read from then on.
    fn keep(
        &self,
        shown: Presented,
        marks: Vec<NewMark>,
        new: &Path,
        replace: Option<&str>,
    ) -> Result<Placed, Refusal> {
        let mut all = self.kept.lock().unwrap();
        let by = shown.by.clone();
        let mut k = Kept {
            shown,
            pending: true,
            log: vec![],
            last_mark: 0,
            carried: vec![],
            to_look: BTreeMap::new(),
            waiters: 0,
            tick: 0,
            trouble: None,
            looks: 0,
        };
        let old = match replace {
            None => None,
            Some(id) => {
                // asked again: another call may have been quicker while this one copied
                replaceable(&all, id, &by)?;
                at_id(&all, id)
            }
        };
        if let Some(o) = old {
            k.follow(&all[o]);
        }
        for m in marks {
            k.add_mark(Who::Agent, &by, m)?;
        }
        versions::write_json(&new.join(FILE), &k)?;
        let id = k.shown.id.clone();
        let to = self.dir.join(&id);
        std::fs::rename(new, &to).map_err(|e| format!("{}: {e}", to.display()))?;
        let old = old.map(|o| {
            let o: &mut Kept = &mut all[o];
            o.shown.replaced_by = Some(id);
            o.shown.rev += 1;
            o.pending = false;
            // when this fails, `load` finds it again from the next round's own file
            let _ = self.write(o);
            event(o, Changed::Talk)
        });
        all.push(k);
        let over = all.len().saturating_sub(KEEP);
        let cleared = all.drain(..over).map(|k| k.shown.id).collect();
        let shown = view(&all, &all[all.len() - 1]);
        drop(all);
        self.changed.notify_all();
        Ok(Placed {
            shown,
            old,
            cleared,
        })
    }
}

/// What `Presents::wait` heard.
pub(crate) struct Heard {
    pub quiet: bool,
    pub next: u64,
    pub acts: Vec<Act>,
    pub marks: Vec<Mark>,
    pub replaced_by: Option<String>,
    /// It still counts as listening: `stopped_listening` ends it.
    pub still_counted: bool,
}

fn event(k: &Kept, what: Changed) -> PresentationEvent {
    PresentationEvent {
        id: k.shown.id.clone(),
        rev: k.shown.rev,
        what,
    }
}

fn replaceable(all: &[Kept], id: &str, by: &str) -> Result<(), Refusal> {
    let mine = || {
        all.iter()
            .filter(|k| k.shown.by == by && newest_only(all, k).is_ok())
            .map(|k| k.shown.id.clone())
            .collect()
    };
    match at_id(all, id).map(|i| &all[i]) {
        None => Err(Refusal::with(
            format!("replace: {}; leave replace out to show a new one", gone(id)),
            mine(),
        )),
        Some(o) if o.shown.by != by => Err(Refusal::with(
            format!(
                "replace: the presentation \"{id}\" is {}'s, not yours ({by})",
                o.shown.by
            ),
            mine(),
        )),
        Some(o) => {
            newest_only(all, o).map_err(|r| Refusal::with(format!("replace: {}", r.error), r.valid))
        }
    }
}

fn gone(id: &str) -> String {
    format!("no presentation \"{id}\" (a newer one took its place, or it was cleared away)")
}

/// What a GLB holds that decides whether it can be presented: its clips. Refuses one the screen could not draw.
fn clips_of(glb: &Path) -> crate::Result<Vec<String>> {
    let b = std::fs::read(glb).map_err(|e| format!("{}: {e}", glb.display()))?;
    let j = crate::glb::json(&b)?;
    let says = u32::from_le_bytes([b[8], b[9], b[10], b[11]]);
    if (b.len() as u64) < u64::from(says) {
        return Err("the file is cut short".into());
    }
    let list = |k: &str| j[k].as_array().cloned().unwrap_or_default();
    if list("meshes").is_empty() {
        return Err("it has no model in it".into());
    }
    let outside = list("buffers")
        .iter()
        .chain(&list("images"))
        .any(|x| x["uri"].as_str().is_some_and(|u| !u.starts_with("data:")));
    if outside {
        return Err("it keeps its textures or shape in other files; save it as one .glb".into());
    }
    if let Some(x) = list("extensionsRequired")
        .iter()
        .filter_map(Value::as_str)
        .find(|x| {
            [
                "KHR_draco_mesh_compression",
                "EXT_meshopt_compression",
                "KHR_texture_basisu",
            ]
            .contains(x)
        })
    {
        return Err(format!(
            "it is packed with {x}, which the app cannot draw; save it without compression"
        ));
    }
    if !crate::glb::whole(&j, &b) {
        return Err("the file is damaged: parts of its model are not in it".into());
    }
    Ok(list("animations")
        .iter()
        .enumerate()
        // unnamed: as three.js's GLTFLoader names it, so the screen finds it
        .map(|(i, a)| {
            a["name"]
                .as_str()
                .filter(|n| !n.is_empty())
                .map_or_else(|| format!("animation_{i}"), str::to_string)
        })
        .collect())
}

/// A session's model copied out, still to be written as a GLB.
struct ToPack {
    whose: String,
    model: PathBuf,
    glb: PathBuf,
    /// skin, inside, half (D61) or cut (D64).
    show: String,
}

/// The names a mark may be placed by: the model's joints, or its nodes when it has no skin.
fn bones_of(glb: &Path) -> Vec<String> {
    let j = std::fs::read(glb)
        .ok()
        .and_then(|b| crate::glb::json(&b).ok())
        .unwrap_or_default();
    let nodes = j["nodes"].as_array().map(Vec::as_slice).unwrap_or(&[]);
    let joints: Vec<usize> = j["skins"]
        .as_array()
        .into_iter()
        .flatten()
        .flat_map(|s| s["joints"].as_array().cloned().unwrap_or_default())
        .filter_map(|i| i.as_u64().map(|i| i as usize))
        .collect();
    let mut out: Vec<String> = vec![];
    for (i, n) in nodes.iter().enumerate() {
        if (joints.is_empty() || joints.contains(&i))
            && let Some(n) = n["name"].as_str().filter(|n| !n.is_empty())
            && !out.iter().any(|o| o == n)
        {
            out.push(n.to_string());
        }
    }
    out
}

/// What a side is, in words, and the way it faces.
type Taken = (String, Option<String>);

/// Copy the model `r` names to `glb`, or its session's model beside it for `pack`. Answers what it is.
fn take(
    svc: &Service,
    r: &Value,
    whose: &str,
    glb: &Path,
    pack: &mut Vec<ToPack>,
) -> Result<Taken, Refusal> {
    let text = |k: &str| r[k].as_str().filter(|s| !s.is_empty());
    let forms = || {
        [
            "{asset, n}",
            "{session}",
            "{session, at}",
            "{session, back}",
            "{file}",
        ]
        .map(str::to_string)
        .to_vec()
    };
    let ways = ["asset", "session", "file"]
        .iter()
        .filter(|k| !r[**k].is_null())
        .count();
    if ways != 1 {
        return Err(Refusal::with(
            "name the model one way: a version, an edit session or a file",
            forms(),
        ));
    }
    if r["asset"].is_null() != r["n"].is_null() {
        return Err(Refusal::with("a version is its asset and its n", forms()));
    }
    if r["session"].is_null() && !(r["at"].is_null() && r["back"].is_null()) {
        return Err(Refusal::with(
            "at and back are for an edit session",
            forms(),
        ));
    }
    if !r["at"].is_null() && !r["back"].is_null() {
        return Err(Refusal::with("give at or back, not both", forms()));
    }
    if r["session"].is_null() && !r["show"].is_null() {
        return Err(Refusal::with(
            "show (skin, inside, half or cut) is for an edit session",
            forms(),
        ));
    }
    let copy = |from: &Path| {
        std::fs::copy(from, glb)
            .map(|_| ())
            .map_err(|e| Refusal::new(format!("{} could not be copied: {e}", from.display())))
    };
    if let Some(a) = text("asset") {
        let asset = Service::asset_dir(a)?;
        let n = r["n"].as_u64().unwrap_or(0) as u32;
        let all = versions::list(&asset);
        let done = || {
            all.iter()
                .filter(|v| v.version.state == VersionState::Done)
                .map(|v| v.version.n.to_string())
                .collect::<Vec<_>>()
        };
        let e = all
            .iter()
            .find(|v| v.version.n == n)
            .ok_or_else(|| Refusal::with(format!("{a} has no Version {n}"), done()))?;
        if e.version.state != VersionState::Done {
            return Err(Refusal::with(
                format!("Version {n} is not finished"),
                done(),
            ));
        }
        let st = svc.get_settings();
        let settings = state::merged_settings_from(
            &versions::settings_file(&asset, e),
            st.flow_json().as_deref(),
        )
        .0;
        let master = edit::master_in(&asset.join(&e.dir), &state::stem_of(&asset, &settings))
            .ok_or_else(|| Refusal::new(format!("Version {n} has no finished model")))?;
        // kept with its inside parts, it is shown from the file that has them, so the person can look under the skin (D77)
        let both = master.with_file_name(state::WITH_INSIDE);
        copy(if both.is_file() { &both } else { &master })?;
        return Ok((format!("Version {n}"), state::front_beside(&master)));
    }
    if let Some(id) = text("session") {
        let model = glb.with_extension("model");
        let words = edit::copy_model(svc, id, r["at"].as_str(), r["back"].as_u64(), &model)?;
        pack.push(ToPack {
            whose: whose.to_string(),
            model,
            glb: glb.to_path_buf(),
            show: text("show").unwrap_or("skin").to_string(),
        });
        let words = match text("show") {
            Some("half") => format!("{words}, half open"),
            Some("cut") => format!("{words}, limbs cut off"),
            Some("inside") => format!("{words}, inside parts"),
            _ => words,
        };
        return Ok((words, None));
    }
    let f = PathBuf::from(text("file").ok_or("the model's name is empty")?);
    if !f.is_absolute() {
        return Err(Refusal::new(format!(
            "{} is not an absolute path",
            f.display()
        )));
    }
    if !f.extension().is_some_and(|x| x.eq_ignore_ascii_case("glb")) {
        return Err(Refusal::new(format!("{} is not a .glb file", f.display())));
    }
    if !f.is_file() {
        return Err(Refusal::new(format!("no such file: {}", f.display())));
    }
    copy(&f)?;
    let name = f.file_name().unwrap_or_default().to_string_lossy();
    Ok((name.into_owned(), state::front_beside(&f)))
}

/// Write the sessions' models as GLBs, all in one run of `stages/edit/pack.py`.
fn pack_all(svc: &Service, list: &[ToPack]) -> Result<(), Refusal> {
    if list.is_empty() {
        return Ok(());
    }
    let st = svc.get_settings();
    let root = st
        .pipeline_root()
        .ok_or("set the Pipeline checkout in Settings: the edit tools live there")?;
    let mut c = Command::new(st.python());
    c.arg("-B")
        .arg(root.join("stages/edit/pack.py"))
        .arg("--glb");
    for p in list {
        c.arg(&p.model).arg(&p.glb);
    }
    if list.iter().any(|p| p.show != "skin") {
        let shows: Vec<&str> = list.iter().map(|p| p.show.as_str()).collect();
        c.arg("--show").arg(shows.join(","));
    }
    let out = c
        .envs(st.tool_env())
        .current_dir(&root)
        .output()
        .map_err(|e| format!("the edit session's model could not be written: {e}"))?;
    let said = String::from_utf8_lossy(&out.stdout);
    let mut lines = said.lines();
    for p in list {
        let v: Value = lines
            .next()
            .and_then(|l| serde_json::from_str(l).ok())
            .unwrap_or_default();
        if v["ok"] != true || !p.glb.is_file() {
            let err = String::from_utf8_lossy(&out.stderr);
            let why = v["error"]
                .as_str()
                .or_else(|| err.lines().rfind(|l| !l.trim().is_empty()))
                .unwrap_or("it said nothing");
            return Err(Refusal::new(format!(
                "{}: the session's model could not be written: {why}",
                p.whose
            )));
        }
        let _ = std::fs::remove_dir_all(&p.model);
    }
    Ok(())
}

pub fn present(svc: &Service, a: &Value, ctx: &Ctx) -> Result<Value, Refusal> {
    let line = |v: &Value| v.as_str().unwrap_or("").trim().to_string();
    let title = line(&a["title"]);
    if title.is_empty() {
        return Err("the title is empty: say what this shows in a few words".into());
    }
    let by = explain::signer(&a["by"])?;
    // everything that can be refused by reading the call is, before anything is copied
    let list = a["items"].as_array().map(Vec::as_slice).unwrap_or(&[]);
    let heat: Option<Kind> = serde_json::from_value(a["heat"].clone()).unwrap_or(None);
    if a["compare"] == true && heat.is_none_or(|k| k == Kind::Moved) {
        return Err(Refusal::with(
            "compare opens a heat map as better or worse: give heat with it",
            ["stretch", "twitch", "folded"].map(str::to_string).to_vec(),
        ));
    }
    let ask = explain::ask_of(&a["ask"], "the presentation")?;
    let mut said = vec![];
    let mut marks = 0;
    for it in list {
        let name = it["name"].as_str().unwrap_or("").trim();
        said.push((
            explain::line_of(&it["say"], limits().say, &format!("{name}, say"))?,
            explain::ask_of(&it["ask"], name)?,
        ));
        for (k, m) in it["marks"].as_array().into_iter().flatten().enumerate() {
            explain::check_mark(m, &format!("{name}, mark {}", k + 1))?;
            if !it["before"].is_object() {
                explain::check_side(m, &format!("{name}, mark {}", k + 1))?;
            }
            marks += 1;
        }
    }
    if marks > limits().marks {
        return Err(Refusal::new(format!(
            "a presentation holds at most {} marks (this has {marks})",
            limits().marks
        )));
    }
    let replace = a["replace"].as_str();
    if let Some(id) = replace {
        svc.presents.replaceable(id, &by)?;
    }
    let id = format!("p-{:010x}", crate::make::random_seed() & 0xff_ffff_ffff);
    let new = svc.presents.dir.join(format!(".new-{id}"));
    std::fs::create_dir_all(&new).map_err(|e| format!("{}: {e}", new.display()))?;
    let built = items(svc, a, &new).and_then(|mut items| {
        for (it, (say, ask)) in items.iter_mut().zip(said) {
            (it.say, it.ask) = (say, ask);
        }
        let marks = first_marks(list, &items, &new)?;
        let p = Presented {
            id,
            title,
            by,
            at: versions::now(),
            held: svc.shows.typing(),
            replaces: replace.map(str::to_string),
            items,
            rev: 0,
            heat,
            compare: a["compare"] == true,
            ask,
            marks: vec![],
            talk: vec![],
            round: 1,
            rounds: vec![],
            replaced_by: None,
            listening: false,
            said: 0,
            heard: 0,
        };
        svc.presents.keep(p, marks, &new, replace)
    });
    let p = built.inspect_err(|_| {
        let _ = std::fs::remove_dir_all(&new);
    })?;
    for id in &p.cleared {
        svc.presents.runs.forget(id);
        let _ = std::fs::remove_dir_all(svc.presents.folder(id));
    }
    ctx.sink.present(&p.shown);
    // in the background: nothing here waits for it
    crate::explain_run::measure_soon(svc, &p.shown.id, &ctx.sink);
    if let Some(ev) = &p.old {
        svc.presents.runs.stand_aside(&ev.id, &ctx.sink);
        ctx.sink.presentation(ev);
    }
    serde_json::to_value(p.shown).map_err(|e| Refusal::new(e.to_string()))
}

/// The marks a `present` call brings, once its models are there to check their clips and bones against.
fn first_marks(list: &[Value], items: &[Item], new: &Path) -> Result<Vec<NewMark>, Refusal> {
    let mut out = vec![];
    for (i, (it, item)) in list.iter().zip(items).enumerate() {
        let mut bones: Option<Vec<String>> = None;
        for (k, m) in it["marks"].as_array().into_iter().flatten().enumerate() {
            let whose = format!("{}, mark {}", item.name, k + 1);
            if let Some(b) = m["place"]["bone"].as_str() {
                let known = bones.get_or_insert_with(|| {
                    let mut all = bones_of(&new.join(&item.now.file));
                    for b in item
                        .before
                        .iter()
                        .flat_map(|b| bones_of(&new.join(&b.file)))
                    {
                        if !all.contains(&b) {
                            all.push(b);
                        }
                    }
                    all
                });
                if !known.iter().any(|x| x == b) {
                    return Err(Refusal::with(
                        format!("{whose}: no bone \"{b}\""),
                        known.clone(),
                    ));
                }
            }
            out.push(explain::new_mark(m, i as u32 + 1, item, &whose)?);
        }
    }
    Ok(out)
}

/// Every item's models, copied into `new`. The first thing wrong refuses the whole, naming the item and its side.
fn items(svc: &Service, a: &Value, new: &Path) -> Result<Vec<Item>, Refusal> {
    let list = a["items"].as_array().map(Vec::as_slice).unwrap_or(&[]);
    let mut pack = vec![];
    let mut taken = vec![];
    for (i, it) in list.iter().enumerate() {
        let name = it["name"].as_str().unwrap_or("").trim().to_string();
        if name.is_empty() {
            return Err(Refusal::new(format!("item {} has an empty name", i + 1)));
        }
        let mut side = |k: &str| -> Result<Option<(String, Taken)>, Refusal> {
            if it[k].is_null() {
                return Ok(None);
            }
            let (file, whose) = (format!("{}-{k}.glb", i + 1), format!("{name}, {k}"));
            take(svc, &it[k], &whose, &new.join(&file), &mut pack)
                .map(|what| Some((file, what)))
                .map_err(|r| Refusal::with(format!("{whose}: {}", r.error), r.valid))
        };
        let before = side("before")?;
        let now = side("now")?.ok_or_else(|| Refusal::new(format!("{name} needs a now")))?;
        taken.push((name, before, now, it["clip"].as_str()));
    }
    pack_all(svc, &pack)?;
    let mut out = vec![];
    for (name, before, now, clip) in taken {
        let read = |k: &str, (file, (what, front)): (String, Taken)| {
            clips_of(&new.join(&file))
                .map(|clips| Shown {
                    file,
                    what: what.clone(),
                    clips,
                    front,
                })
                .map_err(|e| Refusal::new(format!("{name}, {k}: {what} cannot be shown: {e}")))
        };
        let before = before.map(|b| read("before", b)).transpose()?;
        let now = read("now", now)?;
        let theirs = before.as_ref().map(|b| b.clips.as_slice()).unwrap_or(&[]);
        let clip = match clip {
            Some(c) if now.clips.iter().chain(theirs).any(|x| x == c) => Some(c.to_string()),
            Some(c) => {
                let mut valid = now.clips.clone();
                valid.extend(theirs.iter().filter(|x| !now.clips.contains(x)).cloned());
                return Err(Refusal::with(
                    if valid.is_empty() {
                        format!("{name} has no clips, so no \"{c}\": leave clip out")
                    } else {
                        format!("{name} has no clip \"{c}\"")
                    },
                    valid,
                ));
            }
            // the first both have, else the first there is
            None => now
                .clips
                .iter()
                .find(|c| theirs.contains(c))
                .or(now.clips.first())
                .or(theirs.first())
                .cloned(),
        };
        out.push(Item {
            name,
            before,
            now,
            clip,
            say: None,
            ask: None,
        });
    }
    Ok(out)
}

#[cfg(test)]
#[path = "present_tests.rs"]
pub(crate) mod tests;
