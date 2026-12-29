//! The line of makes, Try again and closing the app, over the whole service with a stand-in make-asset (no model runs).
use crate::make::MakeRequest;
use crate::runner::{RunEvent, Sink};
use crate::service::{Asked, Service};
use crate::settings::Settings;
use crate::trouble::{Again, CLOSED};
use crate::versions::{self, Version, VersionState};
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

#[derive(Default)]
struct Ev {
    overall: Mutex<Vec<(u32, f64)>>,
    lines: Mutex<u32>,
}
impl Sink for Ev {
    fn emit(&self, ev: RunEvent) {
        if let RunEvent::Progress {
            version: Some(n),
            overall: Some(o),
            ..
        }
        | RunEvent::Detail {
            version: Some(n),
            overall: Some(o),
            ..
        } = ev
        {
            self.overall.lock().unwrap().push((n, o));
        }
    }
    fn line(&self, _: &[crate::line::Waiting]) {
        *self.lines.lock().unwrap() += 1;
    }
}

struct World {
    w: crate::gate::tests::World,
    svc: Service,
    ev: Arc<Ev>,
}

/// A make waits until `go/<asset>` or `go/all` is there, and writes "start" and "end" to one file, so two at once would
/// show. `go/built` holds it once the 3D shape is there, and with `go/flat` that shape is flat until a shape_seed is set. A seed of 7 comes out flat; a seed of 8 with no shape_seed comes out with an end missing; "fail" in the settings
/// fails at the cut.
const FAKE: &str = r#"#!/bin/sh
here=$(dirname "$0"); asset=$1; shift; draw=; as=; ok=
while [ $# -gt 0 ]; do case $1 in --out) out=$2; shift;; --settings) set=$2; shift;; --reuse-from) reuse=$2; shift;; --draw) draw=$2; shift;; --as-drawn) as=1;; esac; shift; done
name=$(basename "$asset")
echo "start $name $(basename "$out")" >> "$here/log"
trap 'echo "end $name $(basename "$out")" >> "$here/log"' EXIT
trap 'exit 143' TERM
echo "reuse=$(basename "${reuse:-none}")" > "$out/reuse"
echo '+ py stages/concept/run.py x'
echo '@progress {"step": "concept", "done": 0.5, "what": "Drawing four views"}'
if [ -n "$draw" ]; then
  for s in $(echo "$draw" | tr , ' '); do k=${s%%:*}
    until [ -e "$here/go/draw$k" ] || [ -e "$here/go/draws" ]; do sleep 0.02; done
    [ -e "$here/go/crash$k" ] && { echo 'OSError: [Errno 28] No space left on device' >&2; exit 1; }
    d="$out/drawings/$k/concept"; mkdir -p "$d/views"; echo "png $s" > "$d/sheet.png"; echo png > "$d/views/front.png"
    if [ -e "$here/go/bad$k" ]; then echo "  FAIL  [concept] front view unusable: empty:front"; v='[]'; else v='[{"id": "front"}]'; ok=1; fi
    echo "{\"views\": $v, \"flaws\": [\"side\"], \"rows\": [{\"status\": \"warn\", \"text\": \"side: they differ\"}]}" > "$d/concept.json"
    echo "@progress {\"step\": \"concept\", \"done\": 0.5, \"what\": \"Drawing $k\", \"image\": \"drawings/$k/concept/sheet.png\"}"
  done
  [ -n "$ok" ] && exit 0; exit 1
fi
[ -n "$as" ] && echo 'concept: reused from the drawing that was picked'
[ -n "$as" ] || { mkdir -p "$out/concept"; echo '{}' > "$out/concept/concept.json"; echo png > "$out/concept/sheet.png"; }
while [ ! -e "$here/go/$name" ] && [ ! -e "$here/go/all" ]; do sleep 0.02; done
echo '+ py stages/generate/run.py x'
mkdir -p "$out/generate"; cat "$out/concept/sheet.png" > "$out/generate/source.glb"
while [ -e "$here/go/built" ]; do sleep 0.02; done
echo '+ py stages/generate/source.py x'
[ -e "$here/go/flat" ] && ! grep -Eq '"shape_seed": [0-9]' "$set" && { echo '  FAIL  [source] flat card: thinnest side 0.004'; exit 1; }
grep -Eq '"seed": 7(,|$)' "$set" && { echo '  FAIL  [source] flat card: thinnest side 0.004'; exit 1; }
grep -Eq '"seed": 8(,|$)' "$set" && ! grep -Eq '"shape_seed": [0-9]' "$set" && { echo '  FAIL  [source] an end is missing: 0.82 m long where a whole model fills 1 m'; exit 1; }
echo '+ sculta reduce --in x'
grep -q '"fail"' "$set" && { echo 'ERR: no' >&2; exit 1; }
echo glb > "$out/$name.glb"
echo '  ok    a'
"#;

impl World {
    fn new(agent: &str) -> World {
        let w = crate::gate::tests::World::new();
        let repo = w.repo();
        std::fs::create_dir_all(repo.join("bin/go")).unwrap();
        std::fs::write(repo.join("bin/make-asset"), FAKE).unwrap();
        std::fs::write(
            repo.join("stages/flow.json"),
            r#"{"stem": null, "metallic": "source", "delight": 0, "concept": 1, "generator": null, "seed": null, "shape_seed": null, "shape": "source.glb", "size": 256, "faces": 1107, "prompt": null}"#,
        )
        .unwrap();
        for f in ["cli", "py"] {
            std::fs::write(w.dir.path().join(f), "").unwrap();
        }
        std::fs::create_dir_all(w.dir.path().join("farm")).unwrap();
        let all = [
            "trellis2",
            "dinov3",
            "birefnet",
            "qwen-image-2512",
            "qwen-image-edit-2511",
        ];
        w.accept(&all);
        w.install(&all);
        let svc = Service::new(w.settings_path.clone()).unwrap();
        let at = |f: &str| Some(w.dir.path().join(f).display().to_string());
        svc.save_settings(Settings {
            py: Some("/bin/sh".into()),
            note_agent: Some(agent.into()),
            trellis_cli: at("cli"),
            concept_py: at("py"),
            ..w.settings.clone()
        })
        .unwrap();
        World {
            w,
            svc,
            ev: Arc::default(),
        }
    }
    fn set(&self) -> PathBuf {
        self.w.dir.path().canonicalize().unwrap().join("farm")
    }
    fn asset(&self, name: &str, settings: &str) -> String {
        let a = self.set().join(name);
        std::fs::create_dir_all(&a).unwrap();
        std::fs::write(a.join("settings.json"), settings).unwrap();
        a.display().to_string()
    }
    fn make(&self, asset: &str, note: Option<&str>, from: Option<u32>) -> Asked {
        self.ask(MakeRequest {
            asset: asset.into(),
            note: note.map(str::to_string),
            from,
            ..Default::default()
        })
        .unwrap()
    }
    fn ask(&self, r: MakeRequest) -> crate::Result<Asked> {
        self.svc.make_version(&r, self.ev.clone())
    }
    fn go(&self, name: &str) {
        std::fs::write(self.w.repo().join("bin/go").join(name), "").unwrap();
    }
    fn log(&self) -> Vec<String> {
        std::fs::read_to_string(self.w.repo().join("bin/log"))
            .unwrap_or_default()
            .lines()
            .map(str::to_string)
            .collect()
    }
    /// What was started, in order, having checked that one always ended before the next began.
    fn order(&self) -> Vec<String> {
        let l = self.log();
        for p in l.chunks(2) {
            assert_eq!(
                p[0].replace("start", "end"),
                p.get(1).cloned().unwrap_or_default(),
                "two at once: {l:?}"
            );
        }
        l.iter()
            .filter_map(|x| x.strip_prefix("start ").map(str::to_string))
            .collect()
    }
    fn making(&self) -> Option<(String, u32)> {
        self.svc.making().map(|m| (m.name, m.n))
    }
    fn idle(&self) {
        wait("everything to end", || {
            self.svc.making().is_none()
                && self.svc.waiting_makes().iter().all(|w| w.held)
                && self.svc.runner.running().is_none()
        });
    }
}

fn wait(what: &str, f: impl Fn() -> bool) {
    let t = Instant::now();
    while !f() {
        assert!(t.elapsed() < Duration::from_secs(15), "waited for {what}");
        std::thread::sleep(Duration::from_millis(10));
    }
}

fn version(a: &str, n: u32) -> Version {
    versions::read(Path::new(a), n).unwrap().version
}

#[path = "draws_tests.rs"]
mod draws_tests;

const GEN: &str = r#"{"generator": "trellis2", "prompt": "a gate", "seed": 5}"#;

#[test]
fn makes_run_one_at_a_time_in_the_order_they_were_asked() {
    let w = World::new("off");
    let (hen, gate) = (w.asset("hen", "{}"), w.asset("gate", "{}"));
    assert_eq!(w.make(&hen, None, None).n, Some(1));
    // the same asset twice, another asset, and a new one from a file that is moved away meanwhile
    assert_eq!(w.make(&hen, None, Some(1)).waits.as_deref(), Some("1"));
    let sized = MakeRequest {
        asset: hen.clone(),
        from: Some(1),
        size: Some(512.into()),
        ..Default::default()
    };
    assert_eq!(w.ask(sized.clone()).unwrap().waits.as_deref(), Some("2"));
    assert_eq!(
        w.ask(sized).unwrap().waits.as_deref(),
        Some("2"),
        "the very same one is not put in twice"
    );
    w.make(&gate, None, None);
    let glb = w.w.dir.path().join("crate.glb");
    std::fs::write(&glb, b"glb").unwrap();
    let set = w.set().display().to_string();
    let r = w
        .svc
        .start_make_from_file(&glb.display().to_string(), Some(&set), None, w.ev.clone())
        .unwrap();
    assert_eq!((r.ok, r.asset, r.waits.as_deref()), (true, None, Some("4")));
    std::fs::remove_file(&glb).unwrap();
    assert!(!w.set().join("crate").exists(), "nothing until its turn");
    let l = w.svc.waiting_makes();
    assert_eq!(
        l.iter().map(|x| x.name.as_str()).collect::<Vec<_>>(),
        ["hen", "hen", "gate", "crate.glb"]
    );
    assert!(l.iter().all(|x| !x.held) && l[3].asset.is_none());
    // what could never start is refused at the press, not found out later
    assert!(
        w.ask(MakeRequest {
            asset: hen.clone(),
            from: Some(9),
            ..Default::default()
        })
        .is_err()
    );
    let no = |x: &str| {
        w.svc
            .start_make_from_file(x, Some(&set), None, w.ev.clone())
            .unwrap()
    };
    assert!(!no("/no/such.png").ok);
    // one taken out again
    w.svc.remove_waiting("3", w.ev.clone()).unwrap();
    assert!(w.svc.remove_waiting("3", w.ev.clone()).is_err());
    assert_eq!(w.making(), Some(("hen".into(), 1)));
    w.go("all");
    w.idle();
    assert_eq!(w.order(), ["hen 1", "hen 2", "hen 3", "crate 1"]);
    assert!(versions::list(Path::new(&gate)).is_empty());
    assert_eq!(version(&hen, 3).settings_change[0].to, 512);
    assert_eq!(
        w.set().join("crate/source.glb").metadata().unwrap().len(),
        3
    );
    assert!(*w.ev.lines.lock().unwrap() >= 8);
    let cfg = w.w.settings_path.parent().unwrap();
    assert!(!cfg.join("line.json").exists());
    assert_eq!(std::fs::read_dir(cfg.join("line")).unwrap().count(), 0);
}

#[test]
fn a_failure_or_a_stop_ends_that_make_only() {
    let w = World::new("off");
    let bad = w.asset("bad", r#"{"fail": 1}"#);
    let (a, b) = (w.asset("a", "{}"), w.asset("b", "{}"));
    w.make(&bad, None, None);
    w.make(&a, None, None);
    w.make(&b, None, None);
    w.go("bad");
    wait("a", || w.making() == Some(("a".into(), 1)));
    assert_eq!(version(&bad, 1).state, VersionState::Failed);
    wait("a to run", || {
        w.svc.making().is_some_and(|m| m.step.is_some())
    });
    w.svc.stop_make().unwrap();
    wait("b", || w.making() == Some(("b".into(), 1)));
    assert_eq!(version(&a, 1).state, VersionState::Stopped);
    w.go("all");
    w.idle();
    assert_eq!(version(&b, 1).state, VersionState::Done);
    // both are told apart in the set: a failure is the person's to look at, a stop was theirs
    let set = w.svc.list_set(&w.set().display().to_string()).unwrap();
    let failed: Vec<_> = set.iter().filter_map(|p| p.failed.clone()).collect();
    assert_eq!(failed.len(), 1);
    assert!(!failed[0].closed && failed[0].n == 1);
}

#[test]
fn one_that_cannot_start_stays_with_its_reason_and_the_next_one_goes() {
    let w = World::new("off");
    let (a, b, c) = (w.asset("a", "{}"), w.asset("b", GEN), w.asset("c", "{}"));
    w.make(&a, None, None);
    w.make(&b, None, None);
    w.make(&c, None, None);
    // a model the second one needs goes away while it waits
    let rec = w.w.gate().installed_file();
    let was = std::fs::read(&rec).unwrap();
    std::fs::write(&rec, "{}").unwrap();
    w.go("all");
    w.idle();
    assert_eq!(w.order(), ["a 1", "c 1"]);
    let l = w.svc.waiting_makes();
    assert!(
        l[0].held
            && l[0]
                .problem
                .as_deref()
                .unwrap()
                .starts_with("Download the models")
    );
    assert!(versions::list(Path::new(&b)).is_empty(), "no folder for it");
    // a new make is not held up by it
    assert_eq!(w.make(&a, None, None).n, Some(2));
    w.idle();
    std::fs::write(&rec, was).unwrap();
    w.svc.start_waiting(Some(&l[0].id), w.ev.clone()).unwrap();
    wait("b", || w.svc.waiting_makes().is_empty());
    w.idle();
    assert_eq!(version(&b, 1).state, VersionState::Done);
}

/// Closing stops the make and says so; the line is kept and nothing starts by itself when the app is back.
#[test]
fn after_a_restart_nothing_starts_by_surprise_and_nothing_is_lost() {
    let w = World::new("off");
    let (a, b) = (w.asset("a", "{}"), w.asset("b", "{}"));
    w.make(&a, None, None);
    w.make(&b, None, None);
    w.make(&a, Some("rounder"), Some(1));
    let set = w.set().display().to_string();
    w.svc
        .start_make_from_file("a tin churn", Some(&set), None, w.ev.clone())
        .unwrap();
    wait("a to run", || {
        w.svc.making().is_some_and(|m| m.step.is_some())
    });
    w.svc.close();
    assert!(w.svc.making().is_none() && w.svc.runner.running().is_none());
    std::thread::sleep(Duration::from_millis(200));
    assert_eq!(
        w.order(),
        ["a 1"],
        "the next one did not start while closing"
    );
    assert_eq!(version(&a, 1).message.as_deref(), Some(CLOSED));

    let svc = Service::new(w.w.settings_path.clone()).unwrap();
    w.go("all");
    std::thread::sleep(Duration::from_millis(300));
    assert!(svc.making().is_none());
    let l = svc.waiting_makes();
    assert!(l.len() == 3 && l.iter().all(|x| x.held && x.problem.is_none()));
    assert_eq!(
        (l[1].note.as_deref(), l[2].name.as_str()),
        (Some("rounder"), "a tin churn")
    );
    let p = svc.list_set(&set).unwrap();
    assert!(p[0].failed.as_ref().is_some_and(|f| f.closed));
    // a make asked for now starts at once, and does not set the old ones going
    let ev = Arc::new(Ev::default());
    let req = MakeRequest {
        asset: b.clone(),
        ..Default::default()
    };
    assert_eq!(svc.make_version(&req, ev.clone()).unwrap().n, Some(1));
    wait("it", || svc.making().is_none());
    std::thread::sleep(Duration::from_millis(200));
    assert_eq!(svc.waiting_makes().len(), 3);
    // until the person says so
    svc.remove_waiting(&l[1].id, ev.clone()).unwrap();
    svc.start_waiting(None, ev).unwrap();
    wait("the rest", || {
        svc.waiting_makes().is_empty() && svc.making().is_none()
    });
    assert_eq!(w.order(), ["a 1", "b 1", "b 2", "a-tin-churn 1"]);
}

#[test]
fn redraw_takes_the_place_of_the_make_it_stops() {
    let w = World::new("off");
    let (a, b) = (w.asset("a", GEN), w.asset("b", "{}"));
    w.make(&a, None, None);
    w.make(&b, None, None);
    wait("the drawing", || {
        w.svc.making().is_some_and(|m| m.step.is_some())
    });
    let r = MakeRequest {
        asset: a.clone(),
        from: Some(1),
        size: Some(512.into()),
        instead: true,
        ..Default::default()
    };
    assert!(w.ask(r).unwrap().waits.is_some());
    wait("Version 2", || w.making() == Some(("a".into(), 2)));
    w.go("all");
    w.idle();
    assert_eq!(w.order(), ["a 1", "a 2", "b 1"]);
    assert_eq!(version(&a, 1).state, VersionState::Stopped);
}

#[test]
fn try_again_after_a_flat_shape_takes_a_new_seed() {
    let w = World::new("off");
    let a = w.asset("gate", &GEN.replace("\"seed\": 5", "\"seed\": 7"));
    w.go("all");
    w.make(&a, None, None);
    w.idle();
    let l = w.svc.list_versions(&a).unwrap();
    let t = l[0].trouble.clone().unwrap();
    assert_eq!(
        (t.say.as_str(), t.again),
        (
            "The 3D shape came out flat, like a card.",
            Some(Again::Drawing)
        )
    );
    assert_eq!(l[0].drawing.as_deref(), Some("takes/1/concept/sheet.png"));
    let r = w.svc.try_again(&a, 1, w.ev.clone()).unwrap();
    assert_eq!(r.n, Some(2));
    w.idle();
    let v = version(&a, 2);
    assert_eq!(v.state, VersionState::Done, "{:?}", v.message);
    let c = &v.settings_change[0];
    assert!(c.path == "seed" && c.from == 7 && c.to != 7);
    assert!(v.why.text.starts_with("Tried again with a new drawing."));
    assert_eq!(v.from, Some(1));
    assert!(w.svc.list_versions(&a).unwrap()[1].trouble.is_none());
    assert!(w.svc.try_again(&a, 2, w.ev.clone()).is_err());
    // the bar of each make only went up
    let o = w.ev.overall.lock().unwrap();
    assert!(o.iter().any(|(n, _)| *n == 2));
    assert!(
        o.windows(2).all(|p| p[0].0 != p[1].0 || p[0].1 <= p[1].1),
        "{o:?}"
    );
}

/// A missing end is the 3D build's fault: Try again keeps the seed (so the drawing) and sets a new shape_seed.
#[test]
fn try_again_after_a_missing_end_keeps_the_drawing() {
    let w = World::new("off");
    let a = w.asset("gate", &GEN.replace("\"seed\": 5", "\"seed\": 8"));
    w.go("all");
    w.make(&a, None, None);
    w.idle();
    let t = w.svc.list_versions(&a).unwrap()[0].trouble.clone().unwrap();
    assert_eq!(
        (t.say.as_str(), t.again, t.hint.as_deref()),
        (
            "The 3D shape came out with an end missing.",
            Some(Again::Shape),
            Some(
                "Try again keeps the drawing and builds the 3D shape again. Or say below what to change."
            )
        )
    );
    assert_eq!(w.svc.try_again(&a, 1, w.ev.clone()).unwrap().n, Some(2));
    w.idle();
    let v = version(&a, 2);
    assert_eq!(v.state, VersionState::Done, "{:?}", v.message);
    assert_eq!(v.settings_change.len(), 1);
    let c = &v.settings_change[0];
    assert!(c.path == "shape_seed" && c.from.is_null(), "{c:?}");
    let to = c.to.as_u64().unwrap();
    assert!((1..=2_147_483_647).contains(&to));
    assert!(
        v.why
            .text
            .starts_with("Made again: same drawing, new 3D shape. Version 1: The 3D shape came out with an end missing."),
        "{}",
        v.why.text
    );
    let own: serde_json::Value = serde_json::from_str(
        &std::fs::read_to_string(Path::new(&a).join("takes/2/settings.json")).unwrap(),
    )
    .unwrap();
    assert_eq!(
        (own["seed"].as_u64(), own["shape_seed"].as_u64()),
        (Some(8), Some(to))
    );
    // it was made from Version 1's folder, so make-asset reuses that drawing (tests/test_flow.py proves the reuse)
    let reuse = std::fs::read_to_string(Path::new(&a).join("takes/2/reuse")).unwrap();
    assert_eq!(reuse.trim(), "reuse=1");
}

#[test]
fn start_again_keeps_the_settings_and_a_dropped_model_gets_no_empty_promise() {
    let w = World::new("off");
    let a = w.asset("a", GEN);
    w.make(&a, None, None);
    wait("the drawing", || {
        Path::new(&a).join("takes/1/concept/concept.json").is_file()
    });
    w.svc.stop_make().unwrap();
    w.idle();
    w.go("all");
    assert_eq!(w.svc.try_again(&a, 1, w.ev.clone()).unwrap().n, Some(2));
    w.idle();
    assert!(version(&a, 2).settings_change.is_empty());
    let reuse = std::fs::read_to_string(Path::new(&a).join("takes/2/reuse")).unwrap();
    assert_eq!(
        reuse.trim(),
        "reuse=1",
        "the drawing it made is offered to the next"
    );
    let b = w.asset("b", r#"{"fail": 1}"#);
    w.make(&b, None, None);
    w.idle();
    let t = w.svc.list_versions(&b).unwrap()[0].trouble.clone().unwrap();
    assert!(t.details.unwrap().contains("ERR: no"));
}

/// No agent: the version waits, Needs you lists it, the line goes on; with one there, Try again reads the note into the
/// same version.
#[test]
fn a_note_without_an_agent_waits_and_is_read_into_the_same_version() {
    let w = World::new("off");
    w.go("all");
    let a = w.asset("a", "{}");
    w.make(&a, None, None);
    w.idle();
    let r = MakeRequest {
        asset: a.clone(),
        note: Some("fewer triangles".into()),
        from: Some(1),
        size: Some(512.into()),
        ..Default::default()
    };
    assert_eq!(w.ask(r).unwrap().n, Some(2));
    w.idle();
    let t = || w.svc.list_versions(&a).unwrap()[1].trouble.clone().unwrap();
    assert_eq!(t().again, Some(Again::Read));
    let set = || w.svc.list_set(&w.set().display().to_string()).unwrap()[0].clone();
    assert_eq!(set().waiting, [2]);
    // still nobody: it goes on waiting, and no other version is made for it
    assert_eq!(w.svc.try_again(&a, 2, w.ev.clone()).unwrap().n, Some(2));
    w.idle();
    assert_eq!(version(&a, 2).state, VersionState::WaitingForAgent);
    let agent = r#"cat > /dev/null; echo '{"settings_change": [{"path": "faces", "to": 900, "reason": "fewer"}]}'"#;
    w.svc
        .save_settings(Settings {
            note_agent: Some(agent.into()),
            note_agent_name: Some("Reader".into()),
            ..w.svc.get_settings()
        })
        .unwrap();
    assert!(t().hint.unwrap().starts_with("Reader is here now"));
    w.svc.try_again(&a, 2, w.ev.clone()).unwrap();
    w.idle();
    let v = version(&a, 2);
    assert_eq!(v.state, VersionState::Done, "{:?}", v.message);
    let paths: Vec<_> = v.settings_change.iter().map(|c| c.path.as_str()).collect();
    assert_eq!(paths, ["size", "faces"]);
    assert_eq!(v.note.as_deref(), Some("fewer triangles"));
    assert_eq!(w.svc.list_versions(&a).unwrap().len(), 2);
    assert!(set().waiting.is_empty());
}

/// Two copies of the app on one settings folder: the second one's make waits, leaves nothing on disk, and starts by itself.
#[test]
fn a_second_copy_of_the_app_waits_for_the_first() {
    let w = World::new("off");
    let (a, b) = (w.asset("a", "{}"), w.asset("b", "{}"));
    w.make(&a, None, None);
    let other = Service::new(w.w.settings_path.clone()).unwrap();
    assert_eq!(w.making(), Some(("a".into(), 1)), "its run is not stopped");
    let req = MakeRequest {
        asset: b.clone(),
        ..Default::default()
    };
    let ev = Arc::new(Ev::default());
    assert!(other.make_version(&req, ev).unwrap().waits.is_some());
    std::thread::sleep(Duration::from_millis(300));
    assert!(!Path::new(&b).join("takes").exists());
    assert!(other.waiting_makes().iter().all(|x| !x.held));
    w.go("all");
    wait("the other copy's make", || {
        other.waiting_makes().is_empty() && other.making().is_none()
    });
    assert_eq!(w.order(), ["a 1", "b 1"]);
    assert_eq!(version(&b, 1).state, VersionState::Done);
}

/// A process of the make that goes on after make-asset is gone (its output goes elsewhere) is waited for, then killed,
/// before the next make starts.
#[test]
fn the_next_make_waits_for_all_of_the_one_before() {
    let w = World::new("off");
    let script = w.w.repo().join("bin/make-asset");
    let linger = r#"sh -c 'trap "" TERM; echo "start model 1" >> "$0/log"; sleep 1; echo "end model 1" >> "$0/log"' "$here" > /dev/null 2>&1 &"#;
    std::fs::write(
        &script,
        FAKE.replacen(
            "while [ ! -e",
            &format!("[ \"$name\" = a ] && {{ {linger} }}\nwhile [ ! -e"),
            1,
        ),
    )
    .unwrap();
    let (a, b) = (w.asset("a", "{}"), w.asset("b", "{}"));
    w.make(&a, None, None);
    w.make(&b, None, None);
    wait("the model", || w.log().iter().any(|l| l == "start model 1"));
    w.svc.stop_make().unwrap();
    w.go("b");
    wait("b", || w.log().iter().any(|l| l == "start b 1"));
    let l = w.log();
    let at = |x: &str| l.iter().position(|y| y == x);
    assert!(
        at("end model 1").is_some_and(|m| m < at("start b 1").unwrap()),
        "{l:?}"
    );
    w.idle();
    assert_eq!(version(&b, 1).state, VersionState::Done);
    assert!(w.svc.waiting_makes().is_empty());
}

/// A picked or dropped file that is gone by the time Make is pressed is never taken for words, also with spaces in its path.
#[test]
fn a_file_that_is_gone_starts_nothing() {
    let w = World::new("off");
    let dir = w.w.dir.path().join("my files");
    std::fs::create_dir_all(dir.join("a barn")).unwrap();
    let set = w.set().display().to_string();
    let press = |p: PathBuf| {
        w.svc
            .start_make_from_file(&p.display().to_string(), Some(&set), None, w.ev.clone())
            .unwrap()
    };
    let refused = || {
        for f in ["gone picture.png", "gone model.glb", "no ending at all"] {
            let r = press(dir.join(f));
            assert!(!r.ok && r.asset.is_none() && r.waits.is_none(), "{f}");
            let m = r.message.unwrap();
            assert!(m.starts_with("No such file: ") && m.ends_with(f), "{m}");
        }
        let m = press(dir.join("a barn")).message.unwrap();
        assert!(m.starts_with("That is a folder: "), "{m}");
    };
    refused();
    assert_eq!(std::fs::read_dir(w.set()).unwrap().count(), 0);
    // nor does one go in line
    let a = w.asset("a", "{}");
    w.make(&a, None, None);
    refused();
    assert!(w.svc.waiting_makes().is_empty());
    // one in line has its own copy; if that goes too, the make is held with the reason, not made from its path
    let pic = dir.join("a tin churn.png");
    std::fs::write(&pic, b"png").unwrap();
    let id = press(pic).waits.unwrap();
    let cfg = w.w.settings_path.parent().unwrap();
    std::fs::remove_dir_all(cfg.join("line").join(id)).unwrap();
    w.go("all");
    w.idle();
    let l = w.svc.waiting_makes();
    assert!(l[0].problem.as_deref().unwrap().starts_with("No such file"));
    assert_eq!(std::fs::read_dir(w.set()).unwrap().count(), 1);
}

/// A version folder nothing can be written in while the make ends, as on a full disk.
#[test]
fn an_ending_that_could_not_be_written_is_told_and_written_later() {
    use std::os::unix::fs::PermissionsExt;
    let w = World::new("off");
    let lock = |a: &str, mode: u32| {
        let d = Path::new(a).join("takes/1");
        std::fs::set_permissions(d, std::fs::Permissions::from_mode(mode)).unwrap();
    };
    let script = w.w.repo().join("bin/make-asset");
    std::fs::write(
        &script,
        FAKE.replace(
            "echo '+ sculta reduce --in x'",
            "echo '+ sculta reduce --in x'\n[ \"$name\" = full ] && { echo 'OSError: [Errno 28] No space left on device' >&2; echo 'step failed (1): sculta reduce' >&2; exit 1; }\n[ \"$name\" = good ] && exit 0",
        ),
    )
    .unwrap();
    for (name, state) in [("full", VersionState::Failed), ("good", VersionState::Done)] {
        let a = w.asset(name, "{}");
        w.make(&a, None, None);
        wait("the drawing", || {
            Path::new(&a).join("takes/1/concept/sheet.png").is_file()
        });
        lock(&a, 0o555);
        w.go(name);
        w.idle();
        assert_eq!(version(&a, 1).state, VersionState::Running, "the file");
        let v = w.svc.list_versions(&a).unwrap().remove(0);
        assert_eq!(v.entry.version.state, state);
        assert_eq!(
            w.svc.read_version(&a, 1).unwrap().entry.version.state,
            state
        );
        if state == VersionState::Failed {
            let t = v.trouble.unwrap();
            assert_eq!(t.say, "This Mac ran out of disk space.");
            assert!(t.details.unwrap().contains("No space left on device"));
            let set = w.svc.list_set(&w.set().display().to_string()).unwrap();
            assert!(!set[0].failed.as_ref().unwrap().closed);
        } else {
            assert!(w.svc.accept_version(&a, 1, w.ev.clone()).is_err());
        }
        // there is room again: the next look writes it, and a new start of the app reads it
        lock(&a, 0o755);
        w.svc.list_versions(&a).unwrap();
        assert_eq!(version(&a, 1).state, state);
        assert!(version(&a, 1).message.as_deref() != Some(CLOSED));
        let again = Service::new(w.w.settings_path.clone()).unwrap();
        assert_eq!(
            again.list_versions(&a).unwrap()[0].entry.version.state,
            state
        );
    }
}

#[test]
fn the_same_press_twice_is_one_make() {
    let w = World::new(
        "cat > /dev/null; echo '{\"settings_change\": [{\"path\": \"faces\", \"to\": 900, \"reason\": \"fewer\"}]}'",
    );
    let a = w.asset("a", "{}");
    w.go("all");
    w.make(&a, None, None);
    w.idle();
    std::fs::remove_file(w.w.repo().join("bin/go/all")).unwrap();
    let press = |note: &str| w.make(&a, Some(note), Some(1));
    assert_eq!(press("fewer triangles").n, Some(2));
    let twice = press("fewer triangles");
    assert_eq!((twice.n, twice.waits), (Some(2), None));
    assert!(w.svc.waiting_makes().is_empty());
    // another note is another make
    assert!(press("rounder").waits.is_some());
    w.go("all");
    w.idle();
    // and once it is over, the same note asks for a new one
    press("fewer triangles");
    w.idle();
    assert_eq!(version(&a, 4).note.as_deref(), Some("fewer triangles"));
}

/// The stop a redraw sends reaches the version it was pressed on and no other.
#[test]
fn a_stop_meant_for_one_version_leaves_the_next_alone() {
    let w = World::new("off");
    let a = w.asset("a", "{}");
    w.make(&a, None, None);
    let at = Path::new(&a).canonicalize().unwrap();
    for other in [(at.as_path(), 2), (at.parent().unwrap(), 1)] {
        assert!(w.svc.maker.stop(&w.svc.runner, Some(other)).is_err());
    }
    assert_eq!(w.making(), Some(("a".into(), 1)));
    w.go("all");
    w.idle();
    assert_eq!(version(&a, 1).state, VersionState::Done);
}

#[test]
fn a_note_stays_with_the_versions_tried_again_for_it() {
    let w = World::new(
        "cat > /dev/null; echo '{\"settings_change\": [{\"path\": \"faces\", \"to\": 900, \"reason\": \"fewer\"}]}'",
    );
    let a = w.asset("a", GEN);
    w.go("all");
    w.make(&a, None, None);
    w.idle();
    std::fs::remove_file(w.w.repo().join("bin/go/all")).unwrap();
    w.make(&a, Some("fewer triangles"), Some(1));
    for n in [2, 3] {
        wait("its run", || {
            w.svc.making().is_some_and(|m| m.n == n && m.step.is_some())
        });
        w.svc.stop_make().unwrap();
        w.idle();
        w.svc.try_again(&a, n, w.ev.clone()).unwrap();
    }
    w.go("all");
    w.idle();
    for n in [3, 4] {
        assert_eq!(
            version(&a, n).why.text,
            format!(
                "Version {} did not finish. Your note for Version 2: “fewer triangles”",
                n - 1
            )
        );
    }
}

#[test]
fn a_set_that_cannot_be_written_in_is_said_in_words() {
    use std::os::unix::fs::PermissionsExt;
    let w = World::new("off");
    let mode = |m| std::fs::set_permissions(w.set(), std::fs::Permissions::from_mode(m)).unwrap();
    mode(0o555);
    let set = w.set().display().to_string();
    let r = w
        .svc
        .start_make_from_file("a cow", Some(&set), None, w.ev.clone());
    mode(0o755);
    assert_eq!(
        r.unwrap_err(),
        format!("Pipeline is not allowed to write in {set}")
    );
}

/// A screen opened in the middle of a silent stretch still gets the words said before it opened; the next step's start
/// takes them away.
#[test]
fn the_last_words_of_the_running_step_are_kept_for_a_screen_opened_later() {
    let w = World::new("off");
    let a = w.asset("a", "{}");
    w.make(&a, None, None);
    wait("the words", || {
        w.svc.making().is_some_and(|m| m.detail.is_some())
    });
    let m = serde_json::to_value(w.svc.making().unwrap()).unwrap();
    assert_eq!(m["detail"]["what"], "Drawing four views");
    assert_eq!(
        (&m["detail"]["n"], &m["detail"]["step"]),
        (&1.into(), &m["step"])
    );
    assert_eq!(m["detail"]["overall"], m["done"]);
    w.go("all");
    w.idle();
}
