//! "Draw 4, I'll pick" (D74) over the whole service, with line_tests.rs's stand-in make-asset: each drawing waits for
//! `go/draw<k>` (or `go/draws`), `go/bad<k>` gives it no usable front, `go/crash<k>` ends the run there.
use super::*;
use crate::draws::Drawing;
use crate::line::Waiting;
use crate::sets::Piece;

impl World {
    /// Words, drawn four times; returns the new asset's folder.
    fn four(&self, words: &str) -> String {
        let r = self.start(words, true);
        assert!(r.ok, "{:?}", r.message);
        r.asset.expect("it started at once")
    }
    fn start(&self, what: &str, four: bool) -> crate::make::MakeFromFile {
        let set = self.set().display().to_string();
        self.svc
            .start_make(what, Some(&set), None, four, self.ev.clone())
            .unwrap()
    }
    fn drawings(&self, a: &str) -> Vec<Drawing> {
        self.svc.list_versions(a).unwrap()[0].sheets.clone()
    }
    fn done(&self, a: &str) -> Vec<u32> {
        let l = self.drawings(a);
        l.iter().filter(|d| d.done).map(|d| d.k).collect()
    }
    fn state(&self, a: &str) -> VersionState {
        self.svc.list_versions(a).unwrap()[0].entry.version.state
    }
    fn pick(&self, a: &str, k: u32) -> crate::Result<Asked> {
        self.svc.pick_drawing(a, 1, k, self.ev.clone())
    }
    fn piece(&self, a: &str) -> Piece {
        let set = self.set().display().to_string();
        let all = self.svc.list_set(&set).unwrap();
        all.into_iter().find(|p| p.asset == a).unwrap()
    }
    fn no_go(&self, f: &str) {
        std::fs::remove_file(self.w.repo().join("bin/go").join(f)).unwrap();
    }
    /// Wait until the picked build of `a` has its 3D shape (`go/built` holds it there), then stop it.
    fn stop_built(&self, a: &str) {
        wait("the 3D shape", || {
            let m = self.svc.making();
            m.is_some_and(|m| !m.draws && m.step.as_deref() == Some("generate"))
                && std::fs::metadata(Path::new(a).join("takes/1/generate/source.glb")).is_ok_and(|m| m.len() > 0)
        });
        self.svc.stop_make().unwrap();
        self.idle();
    }
    fn line(&self) -> Vec<Waiting> {
        self.svc.waiting_makes()
    }
}

fn text(p: PathBuf) -> String {
    std::fs::read_to_string(&p).unwrap_or_else(|e| panic!("{}: {e}", p.display()))
}

#[test]
fn four_are_drawn_the_line_goes_on_and_the_picked_one_is_built_as_it_was_drawn() {
    let w = World::new("off");
    let other = w.asset("other", "{}");
    let a = w.four("an old cart");
    let m = w.svc.making().unwrap();
    assert!(m.draws && m.steps == ["concept"]);
    // each shows as it is finished
    w.go("draw1");
    wait("the first", || w.done(&a) == [1]);
    let l = w.drawings(&a);
    assert_eq!(l.len(), 4);
    assert_eq!(
        l[0].sheet.as_deref(),
        Some("takes/1/drawings/1/concept/sheet.png")
    );
    // on the wire the drawings and what version.json says of them have names of their own
    let wire = serde_json::to_string(&w.svc.list_versions(&a).unwrap()[0]).unwrap();
    assert_eq!(wire.matches("\"drawings\":").count(), 1);
    assert_eq!(wire.matches("\"sheets\":[").count(), 1);
    assert!(l[0].usable && l[0].flaws == ["side"] && l[0].says == ["side: they differ"]);
    assert!(!l[1].done && l[1].sheet.is_none());
    let mut seeds: Vec<u64> = l.iter().map(|d| d.seed).collect();
    seeds.dedup();
    assert_eq!(seeds.len(), 4);
    assert!(w.pick(&a, 2).unwrap_err().contains("not finished"));
    // another make waits for the drawing only, not for the pick
    assert!(w.make(&other, None, None).waits.is_some());
    w.go("draws");
    wait("the other", || w.making() == Some(("other".into(), 1)));
    assert_eq!(w.state(&a), VersionState::WaitingForPick);
    let p = w.piece(&a);
    assert_eq!(p.to_pick.map(|t| (t.n, t.drawings)), Some((1, 4)));
    assert!(p.failed.is_none() && p.waiting.is_empty() && p.to_judge.is_none());
    assert!(w.svc.list_versions(&a).unwrap()[0].trouble.is_none());
    // picked: it takes its turn; another pick before that replaces it
    assert!(w.pick(&a, 2).unwrap().waits.is_some());
    assert!(w.pick(&a, 3).unwrap().waits.is_some());
    let l = w.line();
    assert_eq!((l.len(), l[0].pick, l[0].again), (1, Some(3), Some(1)));
    assert_eq!(w.state(&a), VersionState::WaitingForPick);
    let picked = w.drawings(&a)[2].clone();
    w.go("all");
    w.idle();
    assert_eq!(w.order(), ["an-old-cart 1", "other 1", "an-old-cart 1"]);
    let v = version(&a, 1);
    assert_eq!(v.state, VersionState::Done, "{:?}", v.message);
    assert_eq!(v.drawings.as_ref().unwrap().picked, Some(3));
    assert!(v.why.text.ends_with("an old cart. Built from drawing 3"));
    let dir = Path::new(&a).join("takes/1");
    let settings: serde_json::Value =
        serde_json::from_str(&text(dir.join("settings.json"))).unwrap();
    assert_eq!(settings["seed"], picked.seed);
    // the very sheet he saw, and the others kept beside it
    let sheet = text(dir.join("concept/sheet.png"));
    assert_eq!(sheet.trim(), format!("png 3:{}", picked.seed));
    assert_eq!(text(dir.join("drawings/3/concept/sheet.png")), sheet);
    assert_eq!(w.done(&a), [1, 2, 3, 4]);
    assert!(text(dir.join("drawings/run.log")).contains("Drawing 4"));
    assert!(!text(dir.join("run.log")).contains("Drawing 4"));
    assert!(w.pick(&a, 1).unwrap_err().contains("drawing 3 already"));
    assert!(w.svc.draw_more(&a, 1, w.ev.clone()).is_err());
    // going back to it copies the model, not the drawings nobody picked
    let set = PathBuf::from(&a);
    w.svc.go_back_to_version(&a, 1, w.ev.clone()).unwrap();
    assert!(set.join("takes/2/concept/sheet.png").is_file());
    assert!(!set.join("takes/2/drawings").exists() && version(&a, 2).drawings.is_none());
}

#[test]
fn a_pick_before_the_rest_are_drawn_stops_only_the_drawing() {
    let w = World::new("off");
    let a = w.four("a well");
    w.go("draw1");
    w.go("draw2");
    wait("two", || w.done(&a) == [1, 2]);
    assert!(w.pick(&a, 2).unwrap().waits.is_some());
    wait("its build", || {
        w.svc.making().is_some_and(|m| !m.draws && m.step.is_some())
    });
    // the same press again is the same build, and never stops it
    let _ = w.pick(&a, 2);
    std::thread::sleep(Duration::from_millis(150));
    assert!(w.svc.making().is_some_and(|m| !m.stopping));
    w.go("all");
    w.idle();
    let v = version(&a, 1);
    assert_eq!((v.state, v.message), (VersionState::Done, None));
    assert_eq!(w.done(&a), [1, 2]);
}

#[test]
fn none_is_good_four_more_or_stop() {
    let w = World::new("off");
    w.go("draws");
    let a = w.four("a gate");
    w.idle();
    assert!(w.svc.try_again(&a, 1, w.ev.clone()).is_err(), "nothing is wrong");
    w.svc.draw_more(&a, 1, w.ev.clone()).unwrap();
    w.idle();
    assert_eq!(w.done(&a), [1, 2, 3, 4, 5, 6, 7, 8]);
    assert_eq!(w.state(&a), VersionState::WaitingForPick);
    w.svc.stop_picking(&a, 1, w.ev.clone()).unwrap();
    assert_eq!(w.state(&a), VersionState::Stopped);
    let p = w.piece(&a);
    assert!(p.to_pick.is_none() && p.failed.is_none());
    assert!(w.svc.stop_picking(&a, 1, w.ev.clone()).is_err());
    let t = w.svc.list_versions(&a).unwrap()[0].trouble.clone().unwrap();
    assert_eq!(t.hint.as_deref(), Some("Start again draws 4 more."));
    // one of them after all
    w.go("all");
    w.pick(&a, 6).unwrap();
    w.idle();
    assert_eq!(version(&a, 1).drawings.unwrap().picked, Some(6));
    assert_eq!(version(&a, 1).state, VersionState::Done);
}

#[test]
fn a_bad_front_cannot_be_picked_and_a_full_disk_keeps_what_was_drawn() {
    let w = World::new("off");
    for f in ["draws", "bad1", "crash3"] {
        w.go(f);
    }
    let a = w.four("a bell");
    w.idle();
    assert_eq!(w.state(&a), VersionState::Failed);
    let t = w.svc.list_versions(&a).unwrap()[0].trouble.clone().unwrap();
    assert_eq!(t.say, "This Mac ran out of disk space.");
    assert_eq!(w.done(&a), [1, 2]);
    assert!(w.pick(&a, 1).unwrap_err().contains("front view"));
    assert!(w.pick(&a, 9).unwrap_err().contains("no drawing 9"));
    assert!(w.piece(&a).failed.is_some());
    // Try again draws only the two that are missing, with the seeds they had
    let was = w.drawings(&a);
    std::fs::remove_file(w.w.repo().join("bin/go/crash3")).unwrap();
    w.svc.try_again(&a, 1, w.ev.clone()).unwrap();
    w.idle();
    assert_eq!(w.state(&a), VersionState::WaitingForPick);
    let now = w.drawings(&a);
    let seeds = |l: &[Drawing]| l.iter().map(|d| d.seed).collect::<Vec<_>>();
    assert_eq!(seeds(&was), seeds(&now));
    assert_eq!(w.piece(&a).to_pick.unwrap().drawings, 3);
    // none usable at all is a failure, said in its own words
    for k in 2..5 {
        w.go(&format!("bad{k}"));
    }
    let b = w.four("a bucket");
    w.idle();
    let t = w.svc.list_versions(&b).unwrap()[0].trouble.clone().unwrap();
    assert_eq!(t.say, "None of the new drawings came out usable.");
    assert_eq!(t.hint.as_deref(), Some("Try again draws 4 more."));
    // the asset's folder is gone: nothing starts and nothing is made in its place
    std::fs::remove_dir_all(&a).unwrap();
    assert!(w.pick(&a, 2).unwrap_err().contains("no such asset folder"));
}

#[test]
fn closing_the_app_loses_no_drawing_and_no_pick() {
    let w = World::new("off");
    let other = w.asset("other", "{}");
    w.go("draws");
    let a = w.four("a lamp");
    w.idle();
    std::fs::remove_file(w.w.repo().join("bin/go/draws")).unwrap();
    w.go("draw1");
    let b = w.four("a mill");
    wait("one", || w.done(&b) == [1]);
    assert!(w.make(&other, None, None).waits.is_some());
    assert!(w.pick(&a, 4).unwrap().waits.is_some());
    w.svc.close();

    let svc = Service::new(w.w.settings_path.clone()).unwrap();
    let w = World { svc, ..w };
    // the pick waits for the person, like anything else that was in line; the drawings still wait for a pick
    assert!(w.line().iter().all(|x| x.held) && w.line()[1].pick == Some(4));
    assert_eq!(w.state(&a), VersionState::WaitingForPick);
    // the one being drawn was cut off, and its finished drawing can be picked
    assert_eq!(w.state(&b), VersionState::Stopped);
    assert!(w.piece(&b).failed.is_some_and(|f| f.closed));
    w.go("all");
    w.pick(&b, 1).unwrap();
    w.idle();
    assert_eq!(version(&b, 1).state, VersionState::Done);
    w.svc.start_waiting(None, w.ev.clone()).unwrap();
    wait("the rest", || w.line().is_empty() && w.svc.making().is_none());
    assert_eq!(version(&a, 1).drawings.unwrap().picked, Some(4));
    assert_eq!(version(&a, 1).state, VersionState::Done);
    // killed between the last drawing and saying so: they wait for a pick all the same
    w.go("draws");
    let c = w.four("a vane");
    w.idle();
    let mut v = version(&c, 1);
    v.state = VersionState::Running;
    versions::write(Path::new(&c), &v).unwrap();
    assert_eq!(w.state(&c), VersionState::WaitingForPick);
    assert!(w.piece(&c).to_pick.is_some());
    w.svc.stop_picking(&c, 1, w.ev.clone()).unwrap();
}

#[test]
fn the_plain_make_is_as_it_was_and_a_model_file_has_no_drawing_to_pick() {
    let w = World::new("off");
    w.go("all");
    let r = w.start("a fence", false);
    let a = r.asset.unwrap();
    w.idle();
    let v = version(&a, 1);
    assert_eq!((v.state, v.drawings), (VersionState::Done, None));
    assert!(!text(Path::new(&a).join("takes/1/version.json")).contains("drawings"));
    assert!(w.drawings(&a).is_empty());
    assert!(w.pick(&a, 1).unwrap_err().contains("no drawings"));
    let glb = w.w.dir.path().join("crate.glb");
    std::fs::write(&glb, b"glb").unwrap();
    let r = w.start(&glb.display().to_string(), true);
    assert!(!r.ok && r.message.unwrap().contains("no drawing to pick"));
    assert!(!w.set().join("crate").exists());
    // in line it is remembered, and drawn when its turn comes
    let w = World::new("off");
    let other = w.asset("other", "{}");
    w.make(&other, None, None);
    assert!(w.start("a stile", true).waits.is_some());
    assert!(w.line()[0].draws && w.line()[0].asset.is_none());
    w.go("draws");
    w.go("all");
    w.idle();
    let a = w.set().join("a-stile").display().to_string();
    assert_eq!(w.state(&a), VersionState::WaitingForPick);
}

fn settings_of(a: &str) -> serde_json::Value {
    serde_json::from_str(&text(Path::new(a).join("takes/1/settings.json"))).unwrap()
}
fn tried(l: &[Drawing]) -> Vec<u32> {
    l.iter().filter(|d| d.tried).map(|d| d.k).collect()
}

#[test]
fn a_stopped_build_gives_the_drawings_back_and_keeps_its_3d_shape() {
    let w = World::new("off");
    for f in ["draws", "all", "built"] {
        w.go(f);
    }
    let a = w.four("a pump");
    w.idle();
    assert!(tried(&w.drawings(&a)).is_empty());
    w.pick(&a, 2).unwrap();
    wait("its build", || w.svc.making().is_some_and(|m| !m.draws));
    // not while it is being built
    let no = w.pick(&a, 3).unwrap_err();
    assert!(no.contains("being built from drawing 2"), "{no}");
    assert!(w.svc.draw_more(&a, 1, w.ev.clone()).is_err());
    w.stop_built(&a);
    assert_eq!(w.state(&a), VersionState::Stopped);
    assert_eq!(tried(&w.drawings(&a)), [2]);
    let t = w.svc.list_versions(&a).unwrap()[0].trouble.clone().unwrap();
    assert_eq!(t.hint.as_deref(), Some("Start again builds the same drawing."));
    // the wrong one was pressed: another, in the same version
    w.pick(&a, 3).unwrap();
    w.stop_built(&a);
    let dir = Path::new(&a).join("takes/1");
    let second = w.drawings(&a);
    assert_eq!(tried(&second), [2, 3]);
    assert_eq!(text(dir.join("reuse")).trim(), "reuse=3");
    let at = |k: u32| text(dir.join(format!("drawings/{k}/concept/sheet.png")));
    assert_eq!(text(dir.join("drawings/2/generate/source.glb")), at(2));
    assert_eq!(text(dir.join("concept/sheet.png")), at(3));
    // back to the first: its own 3D shape is offered to it, and nothing of the other one is left
    w.no_go("built");
    w.pick(&a, 2).unwrap();
    w.idle();
    let v = version(&a, 1);
    assert_eq!(v.state, VersionState::Done, "{:?}", v.message);
    assert_eq!(v.drawings.unwrap().picked, Some(2));
    assert!(v.why.text.ends_with("a pump. Built from drawing 2"), "{}", v.why.text);
    assert_eq!(settings_of(&a)["seed"], second[1].seed);
    assert!(settings_of(&a).get("shape_seed").is_none());
    assert_eq!(text(dir.join("reuse")).trim(), "reuse=2");
    assert_eq!(text(dir.join("drawings/3/generate/source.glb")), at(3));
    assert_eq!(text(dir.join("concept/sheet.png")), at(2));
    assert_eq!(w.svc.list_versions(&a).unwrap().len(), 1);
    assert!(w.pick(&a, 3).unwrap_err().contains("drawing 2 already"));
}

#[test]
fn a_flat_shape_is_built_anew_from_the_same_drawing_never_from_a_new_one() {
    let w = World::new("off");
    for f in ["draws", "all", "flat"] {
        w.go(f);
    }
    let a = w.four("a sign");
    w.idle();
    let seeds: Vec<u64> = w.drawings(&a).iter().map(|d| d.seed).collect();
    w.pick(&a, 4).unwrap();
    w.idle();
    assert_eq!(w.state(&a), VersionState::Failed);
    assert_eq!(tried(&w.drawings(&a)), [4]);
    let t = w.svc.list_versions(&a).unwrap()[0].trouble.clone().unwrap();
    assert_eq!(t.again, Some(Again::Shape));
    assert!(t.hint.unwrap().starts_with("Try again keeps the drawing"));
    // the press on another one first: the first shape's fault is remembered with it
    w.pick(&a, 1).unwrap();
    w.idle();
    assert_eq!(settings_of(&a).get("shape_seed"), None);
    w.pick(&a, 4).unwrap();
    w.idle();
    let v = version(&a, 1);
    assert_eq!((v.state, v.drawings.unwrap().picked), (VersionState::Done, Some(4)));
    assert_eq!(settings_of(&a)["seed"], seeds[3]);
    assert!(settings_of(&a)["shape_seed"].is_u64());
    // Try again does the same in one press
    let b = w.four("a post");
    w.idle();
    w.pick(&b, 1).unwrap();
    w.idle();
    w.svc.try_again(&b, 1, w.ev.clone()).unwrap();
    w.idle();
    assert_eq!(w.state(&b), VersionState::Done);
    assert!(settings_of(&b)["shape_seed"].is_u64());
    assert_eq!(w.done(&b), [1, 2, 3, 4]);
}

#[test]
fn four_more_after_a_build_that_was_cut_off() {
    let w = World::new("off");
    for f in ["draws", "all", "built"] {
        w.go(f);
    }
    let a = w.four("a trough");
    w.idle();
    w.pick(&a, 1).unwrap();
    wait("its build", || Path::new(&a).join("takes/1/generate").is_dir());
    // killed, not closed: version.json still says running
    let was = version(&a, 1);
    w.svc.close();
    versions::write(Path::new(&a), &was).unwrap();
    let svc = Service::new(w.w.settings_path.clone()).unwrap();
    let w = World { svc, ..w };
    assert_eq!(w.state(&a), VersionState::Stopped);
    assert!(w.piece(&a).failed.is_some_and(|f| f.closed) && w.piece(&a).to_pick.is_none());
    assert_eq!(tried(&w.drawings(&a)), [1]);
    w.no_go("built");
    w.svc.draw_more(&a, 1, w.ev.clone()).unwrap();
    w.idle();
    assert_eq!(w.state(&a), VersionState::WaitingForPick);
    assert_eq!((w.done(&a).len(), tried(&w.drawings(&a))), (8, vec![1]));
    let v = version(&a, 1);
    assert!(v.drawings.unwrap().picked.is_none() && !v.why.text.contains("Built from"));
    let dir = Path::new(&a).join("takes/1");
    assert!(!dir.join("generate").exists() && dir.join("drawings/1/generate").is_dir());
    let log = text(dir.join("run.log"));
    assert!(log.contains("Drawing 1") && log.contains("Drawing 8"), "one log for all eight");
}

#[test]
fn of_two_picks_at_once_one_stays_and_what_waits_is_never_dropped_unsaid() {
    let w = World::new("off");
    let other = w.asset("other", "{}");
    w.go("draws");
    let a = w.four("a stool");
    w.idle();
    assert_eq!(w.make(&other, None, None).waits, None);
    for _ in 0..40 {
        std::thread::scope(|s| {
            for k in [1, 2] {
                let (w, a) = (&w, &a);
                s.spawn(move || w.pick(a, k).unwrap());
            }
        });
        assert_eq!(w.line().len(), 1);
    }
    // four more would take the pick out of the line: refused, in words
    let k = w.line()[0].pick.unwrap();
    let no = w.svc.draw_more(&a, 1, w.ev.clone()).unwrap_err();
    assert!(no.contains(&format!("from drawing {k}")), "{no}");
    assert_eq!(w.line()[0].pick, Some(k));
    // Stop takes it out, so nothing is built afterwards
    w.svc.stop_picking(&a, 1, w.ev.clone()).unwrap();
    assert!(w.line().is_empty());
    w.go("all");
    w.idle();
    assert_eq!(w.state(&a), VersionState::Stopped);
    assert_eq!(w.order(), ["a-stool 1", "other 1"]);
}

#[test]
fn drawings_that_are_gone_or_half_made_are_not_offered_and_a_newer_version_hides_no_pick() {
    let w = World::new("off");
    for f in ["draws", "all"] {
        w.go(f);
    }
    let a = w.four("a broom");
    w.idle();
    // an agent's plain version beside it: the drawings still wait for him
    w.make(&a, None, Some(1));
    w.idle();
    let p = w.piece(&a);
    assert_eq!((p.latest, p.to_pick.map(|t| (t.n, t.drawings))), (Some(2), Some((1, 4))));
    std::fs::remove_dir_all(Path::new(&a).join("takes/1/drawings")).unwrap();
    assert!(w.piece(&a).to_pick.is_none());
    assert_eq!(w.state(&a), VersionState::Stopped);
    // cut off between the picture and its checks: its number is drawn anew, and the old picture goes at once
    let b = w.four("a rake");
    w.idle();
    let four = Path::new(&b).join("takes/1/drawings/4/concept");
    std::fs::remove_file(four.join("concept.json")).unwrap();
    w.no_go("draws");
    w.svc.draw_more(&b, 1, w.ev.clone()).unwrap();
    assert!(w.drawings(&b)[3].sheet.is_none());
    w.go("draws");
    w.idle();
    assert_eq!(w.done(&b), [1, 2, 3, 4, 5, 6, 7]);
}
