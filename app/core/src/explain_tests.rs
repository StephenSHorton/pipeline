//! The shapes D79 keeps and sends. app/src/api/contract.ts mirrors them by hand.
use super::*;
use crate::present::Presented;
use serde_json::json;

#[test]
fn a_presentation_from_before_d79_still_loads() {
    let old = json!({"id": "p-1", "title": "The walk", "by": "Claude Code", "at": "2026-12-29T16:05:00", "held": false,
        "items": [{"name": "Horse", "before": null, "now": {"file": "1-now.glb", "what": "Version 2", "clips": ["Walk"]}, "clip": "Walk"}]});
    let p: Presented = serde_json::from_value(old).unwrap();
    assert_eq!((p.round, p.rev, p.marks.len(), p.heat), (1, 0, 0, None));
    assert_eq!((&p.items[0].say, &p.items[0].ask), (&None, &None));
    let v = serde_json::to_value(&p).unwrap();
    assert_eq!(
        (&v["marks"], &v["ask"], &v["listening"]),
        (&json!([]), &Value::Null, &json!(false))
    );
}

#[test]
fn marks_and_measurements_keep_their_shape() {
    let mark = json!({"id": "m-1", "n": 1, "item": 1, "side": "both", "who": "person", "by": "You", "made": "2026-12-30T16:05:00",
        "spots": [{"at": [0.1, 0.4, 0.2], "r": 0.05}], "clip": "Walk", "at": 0.35, "view": {"az": 68.0, "el": 10.0, "zoom": 2.0},
        "heat": null, "place": null, "bones": [], "numbers": {"stretch": {"before": 1.7, "now": null}}, "text": "It folds here",
        "replies": [{"who": "agent", "by": "Claude Code", "text": "Yes", "made": "2026-12-30T16:06:00"}], "done": false,
        "problem": null, "round": 1});
    let m: Mark = serde_json::from_value(mark.clone()).unwrap();
    assert_eq!(serde_json::to_value(m).unwrap(), mark);
    let looked = json!({"az": 68.0, "el": 10.0, "zoom": 2.0, "target": [0.1, -0.2, 0.0]});
    let v: MarkView = serde_json::from_value(looked.clone()).unwrap();
    assert_eq!(serde_json::to_value(v).unwrap(), looked);
    let side = json!({"heat": "1-now.0.heat", "why": null, "triangles": 1106, "seconds": 1.0, "missing": {"folded": "it has no skin"},
        "kinds": {"stretch": {"curve": [0.0, 2.5], "mean": 1.25, "peak": 2.5, "peak_at": 0.5, "most": 0.4, "worst": [
            {"value": 0.4, "at": 0.5, "spot": {"at": [0.0, 1.0, 0.0], "r": 0.1}, "bones": ["chest"], "place": "chest, top"}]}}});
    let all = json!({"item": 1, "state": "ready", "why": null, "size": 0.73, "per": "height", "moved_by": null,
        "clips": [{"clip": "Walk", "moments": 2, "before": null, "now": side, "changed": {"stretch": [
            {"better": true, "before": 0.4, "now": 0.9, "at": 0.5, "spot": {"at": [0.0, 1.0, 0.0], "r": 0.1}, "bones": ["chest"], "place": "chest, top"}]}}]});
    let m: Measured = serde_json::from_value(all.clone()).unwrap();
    assert_eq!(serde_json::to_value(m).unwrap(), all);
    // what a failed item is allowed to leave out
    let m: Measured = serde_json::from_value(
        json!({"item": 2, "state": "failed", "why": "It has 72,000 triangles"}),
    )
    .unwrap();
    assert!(m.clips.is_empty());
}

#[test]
fn the_shared_table_has_every_kind_and_limit() {
    let v: Value = serde_json::from_str(include_str!("../../explain.json")).unwrap();
    let kinds: Vec<&String> = v["kinds"].as_object().unwrap().keys().collect();
    assert_eq!(kinds.len(), KINDS.len());
    assert!(KINDS.iter().all(|k| v["kinds"][k]["full"].is_number()));
    assert_eq!(limits().triangles, 60_000);
}

// ---- the commands, on a stand-in explain.py; no model is read ----

use crate::api::invoke;
use crate::edit::tests::World;
use crate::http::Events;
use crate::present::tests::{file, ready};
use std::path::PathBuf;
use std::sync::Arc;
use std::sync::atomic::Ordering;

/// As stages/edit/explain.py. Files beside it steer it: `hold` (measuring stops after the first line of every clip until
/// it is gone), `crash`, `mute` (says nothing for ever), `nomarks` (fails to place), `slowmarks` (takes its time).
const EXPLAIN: &str = r#"
import json, os, sys, time
here = os.path.dirname(os.path.abspath(__file__))
on = lambda n: os.path.exists(os.path.join(here, n))
use, job = sys.argv[1], json.load(sys.stdin)
open(os.path.join(here, "jobs.log"), "a").write(json.dumps([use, job, os.getpriority(os.PRIO_PROCESS, 0)]) + "\n")
def say(v): print(json.dumps(v), flush=True)
def side(item, name, c, path, value):
    f = "%d-%s.%d.heat" % (item, name, c)
    open(os.path.join(job["out"], f), "wb").write(b"PHEA" + path.encode())
    k = {"curve": [0, value], "mean": value, "peak": value * 2, "peak_at": 0.25, "most": 1.9,
         "worst": [{"value": 1.9, "at": 0.25, "spot": {"at": [0, 1, 0], "r": 0.1}, "bones": ["chest"], "place": "chest, top"}]}
    return {"heat": f, "why": None, "triangles": 4, "seconds": 1.0, "kinds": {"stretch": k, "moved": k}, "missing": {"folded": "it is too big for it"}}
if use == "measure":
    if on("mute"): time.sleep(1000)
    if on("crash"): sys.stderr.write("Traceback\nValueError: a bad model\n"); sys.exit(1)
    for it in job["items"]:
        m = {"item": it["item"], "state": "measuring", "why": None, "size": 0.7, "per": "height", "moved_by": None, "clips": []}
        def keep():
            p = os.path.join(job["out"], "%d-measure.json" % it["item"])
            json.dump(m, open(p + ".tmp", "w")); os.replace(p + ".tmp", p)
        for c, clip in enumerate(it["clips"] or [None]):
            while on("hold") and c > 0: time.sleep(0.01)
            m["clips"].append({"clip": clip, "moments": 2, "before": side(it["item"], "before", c, "b", 3.0) if it["before"] else None,
                               "now": side(it["item"], "now", c, "n", 1.0)})
            keep(); say({"item": it["item"], "clip": clip, "state": "measuring"})
        m["state"] = "ready"; keep(); say({"item": it["item"], "state": "ready"})
elif use == "marks":
    if on("nomarks"): sys.stderr.write("boom\n"); sys.exit(1)
    if on("slowmarks"): time.sleep(0.5)
    out = []
    items = {i["item"]: i for i in job["items"]}
    for m in job["marks"]:
        p, i = m["place"], items[m["item"]]
        a = {"key": m["key"], "ok": True, "clip": m["clip"] or i["clip"], "at": m["at"], "view": m["view"] or {"az": 1, "el": 2, "zoom": 3},
             "place": "chest, top", "bones": ["chest"], "numbers": {}}
        got = json.load(open(i["measured"])) if i["measured"] else {"clips": []}
        if any(c["clip"] == a["clip"] for c in got["clips"]): a["numbers"] = {"stretch": {"before": 1.9, "now": 1.2}}
        if "spots" in p: a["spots"] = p["spots"]
        elif "bone" in p: a["spots"] = [{"at": [0, 2, 0], "r": 0.2}]
        elif "worst" in p:
            a["spots"], a["at"] = [{"at": [0, 1, 0], "r": 0.1}], 0.25
            if p.get("nth", 1) > 1: a = {"key": m["key"], "ok": False, "error": "there is only one", "valid": ["1"]}
        elif p["at"][1] > 50: a = {"key": m["key"], "ok": False, "error": "that is 49 m from the skin", "valid": []}
        else: a["spots"] = [{"at": p["at"], "r": p.get("r") or 0.05}]
        out.append(a)
    say({"marks": out})
else:
    open(job["out"], "wb").write(b"\x89PNG"); json.dump(job, open(os.path.join(here, "picture.json"), "w"))
    say({"ok": True, "width": 1024, "height": 540, "clip": job["clip"], "at": job["at"], "view": job["view"]})
"#;

fn tool(w: &World, name: &str) -> PathBuf {
    w.root.join("repo/stages/edit").join(name)
}

fn steer(w: &World, name: &str) {
    std::fs::write(tool(w, name), "").unwrap();
}

fn let_go(w: &World, name: &str) {
    std::fs::remove_file(tool(w, name)).unwrap();
}

/// The jobs explain.py was given for this use.
fn jobs(w: &World, use_: &str) -> Vec<Value> {
    let text = std::fs::read_to_string(tool(w, "jobs.log")).unwrap_or_default();
    text.lines()
        .map(|l| serde_json::from_str::<Value>(l).unwrap())
        .filter(|v| v[0] == use_)
        .collect()
}

fn stage() -> World {
    let w = ready();
    std::fs::write(tool(&w, "explain.py"), EXPLAIN).unwrap();
    let clips = |names: &[&str]| {
        json!({"meshes": [{}], "nodes": [{"name": "root"}, {"name": "chest"}, {"name": "crate"}], "skins": [{"joints": [0, 1]}],
            "animations": names.iter().map(|n| json!({"name": n})).collect::<Vec<_>>()})
    };
    file(&w, "one.glb", clips(&["Walk"]));
    file(&w, "two.glb", clips(&["Trot", "Walk"]));
    file(
        &w,
        "still.glb",
        json!({"meshes": [{}], "nodes": [{"name": "crate"}]}),
    );
    w
}

fn model(w: &World, name: &str) -> Value {
    json!({"file": w.root.join(name)})
}

/// Horse: before and now, opening on Walk, Trot too. Crate: a still model alone.
fn items(w: &World) -> Value {
    json!([{"name": "Horse", "before": model(w, "one.glb"), "now": model(w, "two.glb")}, {"name": "Crate", "now": model(w, "still.glb")}])
}

fn show(w: &World, extra: Value) -> Value {
    let mut a = json!({"title": "t", "by": "Claude Code", "items": items(w)});
    a.as_object_mut()
        .unwrap()
        .extend(extra.as_object().unwrap().clone());
    w.call("present", a).unwrap()
}

fn call(w: &World, name: &str, id: &Value, mut a: Value) -> Result<Value, Refusal> {
    a["id"] = id.clone();
    w.call(name, a)
}

fn until(what: &str, f: impl Fn() -> bool) {
    let t = Instant::now();
    while !f() {
        assert!(t.elapsed() < Duration::from_secs(20), "{what}");
        std::thread::sleep(Duration::from_millis(10));
    }
}

fn read(w: &World, id: &Value) -> Value {
    call(w, "read_presentation", id, json!({})).unwrap()
}

fn measured_all(w: &World, id: &Value) -> Value {
    let m = call(w, "measure_presentation", id, json!({"seconds": 20})).unwrap();
    assert_eq!(m["ready"], true, "{m}");
    m
}

fn spot(x: f64) -> Value {
    json!([{"at": [x, 1.0, 0.0], "r": 0.1}])
}

fn paint(w: &World, id: &Value, item: u32, text: &str) -> Value {
    call(
        w,
        "person_mark",
        id,
        json!({"item": item, "side": "now", "spots": spot(0.5), "text": text}),
    )
    .unwrap()
}

fn sent(w: &World, id: &Value) -> Vec<String> {
    let all = w.ctx.events.after(0, Duration::ZERO).0;
    all.iter()
        .filter(|e| e["channel"] == "presentation-event" && e["event"]["id"] == *id)
        .map(|e| e["event"]["what"].as_str().unwrap().to_string())
        .collect()
}

#[test]
fn it_is_measured_in_the_background_and_the_agent_gets_the_numbers() {
    let w = stage();
    steer(&w, "hold");
    let t = Instant::now();
    let p = show(&w, json!({}));
    assert!(
        t.elapsed() < Duration::from_secs(5),
        "present waits for nothing"
    );
    let id = &p["id"];
    // the first clip of the horse is there while the rest is still measured
    let m = call(
        &w,
        "measure_presentation",
        id,
        json!({"item": "Horse", "clip": "Walk", "seconds": 20}),
    )
    .unwrap();
    assert_eq!(
        (&m["ready"], &m["items"][0]["state"]),
        (&json!(true), &json!("measuring"))
    );
    assert_eq!(m["items"].as_array().unwrap().len(), 1);
    let c = &m["items"][0]["clips"][0];
    assert_eq!(c["kinds"]["stretch"]["change"], -2.0);
    assert_eq!(c["kinds"]["moved"]["change"], Value::Null);
    assert_eq!(
        c["kinds"]["stretch"]["worst"]["before"][0]["place"],
        "chest, top"
    );
    assert_eq!(
        c["missing"]["now"]["kinds"]["folded"],
        "it is too big for it"
    );
    assert_eq!(c["kinds"]["stretch"]["now"].get("curve"), None);
    let m = call(&w, "measure_presentation", id, json!({"seconds": 0})).unwrap();
    assert_eq!(m["ready"], false);
    assert_eq!(
        call(&w, "read_measured", id, json!({})).unwrap()[1]["state"],
        "waiting"
    );
    let_go(&w, "hold");
    let m = measured_all(&w, id);
    assert_eq!(m["items"][1]["clips"][0]["clip"], Value::Null);
    let m = call(
        &w,
        "measure_presentation",
        id,
        json!({"item": 1, "curves": true}),
    )
    .unwrap();
    assert_eq!(m["items"][0]["clips"][1]["clip"], "Trot");
    assert_eq!(
        m["items"][0]["clips"][1]["kinds"]["stretch"]["now"]["curve"],
        json!([0.0, 1.0])
    );
    let r = call(&w, "measure_presentation", id, json!({"item": "Hen"})).unwrap_err();
    assert_eq!(r.valid, vec!["Horse", "Crate"]);
    let r = call(&w, "measure_presentation", id, json!({"clip": "Fly"})).unwrap_err();
    assert_eq!(r.valid, vec!["Walk", "Trot"]);
    // one job, niced, the opening clip first; the revision is not moved by measuring
    let j = jobs(&w, "measure");
    assert_eq!(j.len(), 1);
    assert_eq!(j[0][1]["items"][0]["clips"], json!(["Walk", "Trot"]));
    assert!(j[0][2].as_i64().unwrap() >= 10);
    until("four lines told", || sent(&w, id).len() >= 5);
    assert!(sent(&w, id).iter().all(|e| e == "measured"));
    assert_eq!(read(&w, id)["rev"], 0);
}

#[test]
fn only_its_own_files_are_served() {
    let w = stage();
    let p = show(&w, json!({}));
    let id = p["id"].as_str().unwrap();
    measured_all(&w, &p["id"]);
    let get = |rel: &str| w.svc.presents.file(id, rel);
    assert!(get("1-now.0.heat").unwrap().starts_with(b"PHEA"));
    assert!(get("2-now.0.heat").is_ok());
    let dir = w.root.join("cfg/presented").join(id);
    // measured data that names something else opens nothing
    std::fs::write(w.root.join("cfg/presented/secret.heat"), "x").unwrap();
    std::fs::write(dir.join("3-now.0.heat"), "x").unwrap();
    let mut m: Value =
        serde_json::from_slice(&std::fs::read(dir.join("1-measure.json")).unwrap()).unwrap();
    m["clips"][0]["now"]["heat"] = json!("../secret.heat");
    std::fs::write(dir.join("1-measure.json"), m.to_string()).unwrap();
    for bad in [
        "../secret.heat",
        "3-now.0.heat",
        "1-now.0.heat",
        "1-measure.json",
        "present.json",
        "look-1.png",
        "look-../1.png",
        "1-now.9.heat",
        "/etc/hosts",
        "1-now../x.heat",
    ] {
        assert!(get(bad).is_err(), "{bad}");
    }
}

#[test]
fn a_measuring_that_fails_says_why_and_is_not_tried_again_for_ever() {
    let w = stage();
    steer(&w, "crash");
    let p = show(
        &w,
        json!({"items": [{"name": "Horse", "now": model(&w, "one.glb"),
        "marks": [{"place": {"worst": "stretch"}, "text": "a"}, {"place": {"bone": "chest"}, "text": "b"}]}]}),
    );
    let id = &p["id"];
    let m = measured_all(&w, id);
    assert_eq!(m["items"][0]["state"], "failed");
    let why = m["items"][0]["why"].as_str().unwrap();
    assert!(why.contains("a bad model"), "{why}");
    for _ in 0..3 {
        call(&w, "read_measured", id, json!({})).unwrap();
    }
    assert_eq!(jobs(&w, "measure").len(), 1);
    let r = call(
        &w,
        "mark_presentation",
        id,
        json!({"add": [{"place": {"worst": "stretch"}, "text": "x"}]}),
    )
    .unwrap_err();
    assert!(r.error.contains("no worst places"), "{r:?}");
    // the app started again tries once more
    let_go(&w, "crash");
    let again = Service::new(w.settings.clone()).unwrap();
    let r = crate::api::dispatch(
        "measure_presentation",
        &json!({"id": id, "seconds": 20}),
        &again,
        &w.ctx,
    )
    .unwrap();
    assert_eq!(r["items"][0]["state"], "ready");
    // silence: it is stopped
    let w = stage();
    steer(&w, "mute");
    w.svc.presents.runs.silence.store(300, Ordering::SeqCst);
    let p = show(&w, json!({}));
    let m = measured_all(&w, &p["id"]);
    assert!(
        m["items"][1]["why"].as_str().unwrap().contains("too long"),
        "{m}"
    );
    // no measuring tool at all: shown all the same
    let w = stage();
    std::fs::remove_file(tool(&w, "explain.py")).unwrap();
    let p = show(
        &w,
        json!({"items": [{"name": "A", "now": model(&w, "one.glb"), "marks": [{"place": {"bone": "chest"}, "text": "b"}]}]}),
    );
    let m = measured_all(&w, &p["id"]);
    assert!(
        m["items"][0]["why"]
            .as_str()
            .unwrap()
            .contains("no measuring tool")
    );
    until("the mark says why", || {
        read(&w, &p["id"])["marks"][0]["problem"].is_string()
    });
    // and once it is there under other settings, it is measured
    std::fs::write(tool(&w, "explain.py"), EXPLAIN).unwrap();
    let mut st = w.svc.get_settings();
    st.py = Some("/usr/bin/env".into());
    w.svc.save_settings(st.clone()).unwrap();
    st.py = Some("python3".into());
    call(&w, "read_measured", &p["id"], json!({})).unwrap();
    until("tried with the other", || {
        let m = call(&w, "read_measured", &p["id"], json!({})).unwrap();
        m[0]["why"]
            .as_str()
            .is_some_and(|y| !y.contains("no measuring tool"))
    });
    w.svc.save_settings(st).unwrap();
    assert_eq!(measured_all(&w, &p["id"])["items"][0]["state"], "ready");
}

#[test]
fn one_call_makes_a_whole_explained_presentation() {
    let w = stage();
    let p = show(
        &w,
        json!({"heat": "twitch", "ask": {"text": "Keep it?", "options": ["Yes", "No"]}, "items": [
        {"name": "Horse", "before": model(&w, "one.glb"), "now": model(&w, "two.glb"), "say": " The elbow\nis lower ", "ask": {"text": "Which?"},
         "marks": [{"place": {"at": [0, 1, 0], "r": 0.05}, "text": "here"}, {"place": {"worst": "stretch"}, "text": "torn"},
                   {"place": {"bone": "chest"}, "text": "low", "side": "now", "clip": "Trot", "at": 0.5},
                   {"place": {"at": [0, 99, 0], "r": 1}, "text": "far"}, {"place": {"worst": "stretch", "nth": 3}, "text": "none"}]},
        {"name": "Crate", "now": model(&w, "still.glb")}]}),
    );
    assert_eq!(
        (&p["heat"], &p["items"][0]["say"]),
        (&json!("twitch"), &json!("The elbow is lower"))
    );
    assert_eq!(p["items"][0]["ask"]["options"], json!(["Before", "Now"]));
    assert_eq!(p["marks"][0]["spots"][0]["r"], 0.05);
    assert_eq!(
        (&p["marks"][1]["spots"], &p["marks"][1]["n"]),
        (&json!([]), &json!(2))
    );
    measured_all(&w, &p["id"]);
    until("all are looked up", || {
        w.svc
            .presents
            .peek(p["id"].as_str().unwrap())
            .unwrap()
            .to_look
            .is_empty()
    });
    let q = read(&w, &p["id"]);
    let m = q["marks"].as_array().unwrap();
    assert_eq!((&m[1]["at"], &m[1]["clip"]), (&json!(0.25), &json!("Walk")));
    assert_eq!(
        (&m[2]["at"], &m[2]["clip"], &m[2]["view"]["az"]),
        (&json!(0.5), &json!("Trot"), &json!(1.0))
    );
    for (i, m) in m.iter().enumerate().take(3) {
        assert_eq!(
            (&m["place"], &m["numbers"]["stretch"]["now"]),
            (&json!("chest, top"), &json!(1.2)),
            "{i}"
        );
        assert_eq!(
            (&m["who"], &m["by"]),
            (&json!("agent"), &json!("Claude Code"))
        );
    }
    assert_eq!(
        (&m[3]["spots"], &m[3]["problem"]),
        (&json!([]), &json!("that is 49 m from the skin"))
    );
    assert_eq!(m[4]["problem"], "there is only one");
    assert!(sent(&w, &p["id"]).contains(&"talk".to_string()));
    assert!(q["rev"].as_u64().unwrap() > 0);
}

#[test]
fn a_call_that_is_wrong_shows_nothing() {
    let w = stage();
    let long = "x".repeat(2001);
    let mark =
        |m: Value| json!({"items": [{"name": "Horse", "now": model(&w, "one.glb"), "marks": [m]}]});
    for (extra, says) in [
        (mark(json!({"place": {}, "text": "a"})), "one way"),
        (
            mark(json!({"place": {"bone": "chest", "worst": "stretch"}, "text": "a"})),
            "one way",
        ),
        (
            mark(json!({"place": {"bone": "chest", "nth": 2}, "text": "a"})),
            "nth in a place goes with worst or changed",
        ),
        (
            mark(json!({"place": {"changed": "stretch"}, "text": "a"})),
            "has no before",
        ),
        (json!({"compare": true}), "give heat with it"),
        (
            mark(json!({"place": {"bone": "tail"}, "text": "a"})),
            "no bone \"tail\"",
        ),
        (
            mark(json!({"place": {"bone": "crate"}, "text": "a"})),
            "no bone \"crate\"",
        ),
        (
            mark(json!({"place": {"bone": "chest"}, "text": "a", "clip": "Fly"})),
            "no clip \"Fly\"",
        ),
        (
            mark(json!({"place": {"bone": "chest"}, "text": "a", "side": "before"})),
            "has no before",
        ),
        (
            mark(json!({"place": {"bone": "chest"}, "text": " \u{7} "})),
            "is empty",
        ),
        (
            mark(json!({"place": {"bone": "chest"}, "text": long})),
            "at most 2000",
        ),
        (json!({"by": " you "}), "how the person's own"),
        (json!({"by": "Y\u{200b}o.u"}), "how the person's own"),
        (json!({"by": "You (the person)"}), "how the person's own"),
        (json!({"by": "Y\u{43e}u"}), "how the person's own"),
        (
            json!({"by": "y\u{301}o\u{308}u, really"}),
            "how the person's own",
        ),
        (json!({"by": "Y o u (again)"}), "how the person's own"),
        (
            json!({"by": "\u{1d418}\u{1d428}\u{1d42e}"}),
            "how the person's own",
        ),
        (json!({"by": "x".repeat(61)}), "at most 60"),
        (
            json!({"ask": {"text": "?", "options": ["A", "A"]}}),
            "twice",
        ),
        (json!({"ask": {"text": "x".repeat(301)}}), "at most 300"),
    ] {
        let mut a = json!({"title": "t", "items": items(&w)});
        a.as_object_mut()
            .unwrap()
            .extend(extra.as_object().unwrap().clone());
        let r = w.call("present", a).unwrap_err();
        assert!(r.error.contains(says), "{says}: {r:?}");
    }
    let many: Vec<Value> = (0..20)
        .map(|_| json!({"place": {"bone": "chest"}, "text": "a"}))
        .collect();
    let row = json!({"name": "A", "now": model(&w, "one.glb"), "marks": many});
    let r = w
        .call(
            "present",
            json!({"title": "t", "items": [row, row, row, row]}),
        )
        .unwrap_err();
    assert!(r.error.contains("at most 60 marks"), "{r:?}");
    assert!(w.svc.presents.pending().is_empty());
    assert_eq!(
        std::fs::read_dir(w.root.join("cfg/presented")).map_or(0, |d| d.count()),
        0
    );
}

#[test]
fn an_agent_marks_changes_and_removes_all_or_nothing() {
    let w = stage();
    let p = show(&w, json!({}));
    let id = &p["id"];
    let theirs = paint(&w, id, 1, "folds");
    assert_eq!(
        (&theirs["n"], &theirs["by"], &theirs["who"]),
        (&json!(1), &json!("You"), &json!("person"))
    );
    let mark = |a: Value| call(&w, "mark_presentation", id, a);
    let r = mark(json!({"by": "GPT", "add": [{"item": "Horse", "place": {"worst": "stretch", "side": "before"}, "text": "torn"},
        {"item": 2, "place": {"at": [0, 1, 0]}, "text": "the lid"}]})).unwrap();
    assert_eq!(r["added"], json!([2, 3]));
    assert_eq!(
        (
            &r["marks"][0]["at"],
            &r["marks"][0]["by"],
            &r["marks"][1]["item"]
        ),
        (&json!(0.25), &json!("GPT"), &json!(2))
    );
    measured_all(&w, id);
    until("looked up", || {
        w.svc
            .presents
            .peek(id.as_str().unwrap())
            .unwrap()
            .to_look
            .is_empty()
    });
    let before = read(&w, id);
    for (a, says) in [
        (json!({}), "nothing to do"),
        (json!({"remove": [1]}), "the person's own"),
        (
            json!({"change": [{"mark": 1, "text": "mine now"}]}),
            "the person's own",
        ),
        (json!({"remove": [2, 9]}), "no mark 9"),
        (
            json!({"remove": [2], "change": [{"mark": 2, "text": "x"}]}),
            "both removed and changed",
        ),
        (json!({"change": [{"mark": 2}]}), "nothing to change"),
        (
            json!({"remove": [2], "add": [{"place": {"bone": "chest"}, "text": "x"}]}),
            "add 1: say which item",
        ),
        (
            json!({"remove": [2], "add": [{"item": 1, "place": {"at": [0, 99, 0]}, "text": "x"}]}),
            "add 1: that is 49 m",
        ),
        (
            json!({"remove": [2], "add": [{"item": "Crate", "place": {"at": [0, 1, 0]}, "side": "before", "text": "x"}]}),
            "no before",
        ),
        (json!({"by": "You", "remove": [2]}), "how the person's own"),
    ] {
        let r = mark(a).unwrap_err();
        assert!(r.error.contains(says), "{says}: {r:?}");
        assert_eq!(read(&w, id), before, "{says}");
    }
    let r = mark(json!({"remove": [3], "change": [{"mark": 2, "text": "torn here", "place": {"bone": "chest"}}]})).unwrap();
    let m = &r["marks"][0];
    assert_eq!(
        (&m["text"], &m["spots"][0]["r"], &m["at"]),
        (&json!("torn here"), &json!(0.2), &Value::Null)
    );
    // another clip: its numbers are looked up again
    mark(json!({"change": [{"mark": 2, "clip": "Trot", "at": 0.75}]})).unwrap();
    until("numbers of the other clip", || {
        read(&w, id)["marks"][1]["numbers"]["stretch"]["now"] == 1.2
    });
    assert_eq!(read(&w, id)["marks"][1]["clip"], "Trot");
    // a number is not given twice in a round
    let r = mark(json!({"add": [{"item": 1, "place": {"bone": "chest"}, "text": "x"}]})).unwrap();
    assert_eq!(r["added"], json!([4]));
    // it is there for an app started again
    let again = Service::new(w.settings.clone()).unwrap();
    assert_eq!(
        serde_json::to_value(again.presents.read(id.as_str().unwrap()).unwrap()).unwrap(),
        read(&w, id)
    );
    // the most there can be, from two agents at once
    std::thread::scope(|sc| {
        for _ in 0..2 {
            sc.spawn(|| {
                for _ in 0..4 {
                    let add: Vec<Value> = (0..10)
                        .map(|_| json!({"item": 1, "place": {"bone": "chest"}, "text": "x"}))
                        .collect();
                    let _ = mark(json!({"add": add}));
                }
            });
        }
    });
    let all = read(&w, id)["marks"].as_array().unwrap().clone();
    let ns: std::collections::BTreeSet<u64> =
        all.iter().map(|m| m["n"].as_u64().unwrap()).collect();
    assert_eq!((all.len(), ns.len()), (53, 53));
    // full of the agents' own: the person can still paint, and the next round's marks do not wait for theirs
    let mine = json!({"item": 1, "side": "now", "spots": spot(0.5)});
    while call(&w, "person_mark", id, mine.clone()).is_ok() {}
    while mark(json!({"add": [{"item": 1, "place": {"bone": "chest"}, "text": "x"}]})).is_ok() {}
    let r =
        mark(json!({"add": [{"item": 1, "place": {"bone": "chest"}, "text": "x"}]})).unwrap_err();
    assert!(r.error.contains("remove some of yours"), "{r:?}");
    let r = call(
        &w,
        "person_mark",
        id,
        json!({"item": 1, "side": "now", "spots": spot(0.5)}),
    )
    .unwrap_err();
    assert!(r.error.contains("the person's own"), "{r:?}");
    let next = show(
        &w,
        json!({"replace": id, "items": [{"name": "Horse", "now": model(&w, "one.glb"),
        "marks": [{"place": {"bone": "chest"}, "text": "new"}]}]}),
    );
    assert_eq!(next["marks"].as_array().unwrap().len(), limits().marks + 1);
}

/// Names a person might really have.
#[test]
fn an_agent_may_be_called_almost_anything() {
    for by in [
        "Claude Code",
        "Young",
        "Youssef",
        "Codex (for you)",
        "日本",
        "Юрий",
        "Yo",
        "GPT 5",
    ] {
        assert_eq!(signer(&json!(by)).unwrap(), by);
    }
    assert_eq!(signer(&json!("\u{202e}Codex\u{200b}")).unwrap(), "Codex");
    // turned round, it is shown as it is written
    assert_eq!(signer(&json!("\u{202e}uoY")).unwrap(), "uoY");
    assert_eq!(signer(&json!("\u{200b}")).unwrap(), "An agent");
}

#[test]
fn an_agent_says_it_again_once_it_has_the_numbers() {
    let w = stage();
    let p = show(
        &w,
        json!({"ask": {"text": "Good?"}, "items": [{"name": "Horse", "before": model(&w, "one.glb"), "now": model(&w, "one.glb"),
        "say": "first", "ask": {"text": "Which?"}}, {"name": "Crate", "now": model(&w, "still.glb")}]}),
    );
    let id = &p["id"];
    let change = |a: Value| call(&w, "change_presentation", id, a);
    call(&w, "person_answer", id, json!({"item": 1, "pick": "Now"})).unwrap();
    // small letters will do; the same question keeps its answer, and what is left out stays
    let q = change(json!({"heat": "stretch", "compare": true, "items": [{"item": "horse", "say": "a third less", "ask": {"text": "Which?"}}]})).unwrap();
    let h = &q["items"][0];
    assert_eq!(
        (&h["say"], &h["ask"]["answer"]["pick"]),
        (&json!("a third less"), &json!("Now"))
    );
    assert_eq!(
        (&q["heat"], &q["compare"], &q["ask"]["text"]),
        (&json!("stretch"), &json!(true), &json!("Good?"))
    );
    assert_eq!(q, read(&w, id));
    assert!(sent(&w, id).contains(&"talk".to_string()));
    // another question, or another set of answers, has none yet
    let q = change(json!({"items": [{"item": 1, "ask": {"text": "Which?", "options": ["A", "B"]}}, {"item": 2, "say": "as it was"}], "ask": {"text": "Go on?"}})).unwrap();
    assert_eq!(
        (
            &q["items"][0]["ask"]["answer"],
            &q["items"][1]["say"],
            &q["ask"]["text"]
        ),
        (&Value::Null, &json!("as it was"), &json!("Go on?"))
    );
    let q = change(json!({"items": [{"item": 2, "say": ""}]})).unwrap();
    assert_eq!(
        (&q["items"][1]["say"], &q["items"][0]["say"]),
        (&Value::Null, &json!("a third less"))
    );
    for (a, says) in [
        (json!({}), "nothing to change"),
        (json!({"items": [{"item": 1}]}), "Horse: nothing to change"),
        (json!({"items": [{"item": "Hen", "say": "x"}]}), "no item"),
        (json!({"by": "You", "heat": "moved"}), "person's own words"),
        (
            json!({"items": [{"item": 1, "say": "x".repeat(201)}]}),
            "at most 200",
        ),
    ] {
        let r = change(a).unwrap_err();
        assert!(r.error.contains(says), "{says}: {r:?}");
    }
    let next = show(&w, json!({"replace": id}));
    assert_eq!(
        change(json!({"heat": "moved"})).unwrap_err().valid,
        vec![next["id"].as_str().unwrap()]
    );
}

/// A curl that was stopped, over the real listener: it does not go on being shown as listening, and what the person says then is
/// not taken as read.
#[test]
fn one_who_hangs_up_no_longer_listens() {
    use std::io::Write;
    let w = stage();
    let p = show(&w, json!({}));
    let id = &p["id"];
    let (server, port) = crate::http::bind(56_490, 30).unwrap();
    let ctx = Arc::new(Ctx::bridge(Arc::new(Events::default()), false));
    let svc = Arc::new(w.svc.clone());
    std::thread::spawn(move || crate::http::serve(server, svc, ctx));
    let body = json!({"id": id, "after": 0, "seconds": 60}).to_string();
    let mut c = std::net::TcpStream::connect(("127.0.0.1", port)).unwrap();
    write!(c, "POST /api/wait_presentation HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nContent-Length: {}\r\n\r\n{body}", body.len()).unwrap();
    until("it listens", || read(&w, id)["listening"] == true);
    std::thread::sleep(Duration::from_millis(1200));
    assert_eq!(read(&w, id)["listening"], true, "it is still there");
    drop(c);
    let t = Instant::now();
    until("it is seen to be gone", || {
        read(&w, id)["listening"] == false
    });
    assert!(t.elapsed() < Duration::from_secs(3));
    paint(&w, id, 1, "is anyone there");
    let q = read(&w, id);
    assert_eq!((&q["said"], &q["heard"]), (&json!(1), &json!(0)));
    assert_eq!(
        w.call("list_presentations", json!({})).unwrap()[0]["unheard"],
        1
    );
}

#[test]
fn an_agent_that_waits_hears_the_person_at_once() {
    let w = stage();
    let p = show(
        &w,
        json!({"ask": {"text": "Keep it?"}, "items": [{"name": "Horse", "before": model(&w, "one.glb"), "now": model(&w, "one.glb"), "ask": {"text": "Which?"}}]}),
    );
    let id = &p["id"];
    let wait = |after: u64, seconds: u64| {
        call(
            &w,
            "wait_presentation",
            id,
            json!({"after": after, "seconds": seconds}),
        )
        .unwrap()
    };
    let r = wait(0, 0);
    assert_eq!(
        (&r["quiet"], &r["acts"], &r["next"]),
        (&json!(true), &json!([]), &json!(0))
    );
    std::thread::scope(|sc| {
        // two agents listen
        let (a, b) = (sc.spawn(|| wait(0, 30)), sc.spawn(|| wait(7, 30)));
        until("they listen", || {
            w.svc.presents.peek(id.as_str().unwrap()).unwrap().waiters == 2
        });
        assert_eq!(read(&w, id)["listening"], true);
        // nothing is held meanwhile
        w.call("list_presentations", json!({})).unwrap();
        call(
            &w,
            "say_presentation",
            id,
            json!({"text": "look at the elbow"}),
        )
        .unwrap();
        let t = Instant::now();
        paint(&w, id, 1, "here");
        for r in [a.join().unwrap(), b.join().unwrap()] {
            assert_eq!((&r["quiet"], &r["next"]), (&json!(false), &json!(1)));
            assert_eq!(
                (
                    &r["acts"][0]["what"],
                    &r["acts"][0]["mark"],
                    &r["acts"][0]["text"]
                ),
                (&json!("mark"), &json!(1), &json!("here"))
            );
            assert_eq!(r["marks"][0]["text"], "here");
        }
        assert!(t.elapsed() < Duration::from_secs(5));
    });
    let q = read(&w, id);
    assert_eq!(
        (&q["listening"], &q["said"], &q["heard"]),
        (&json!(false), &json!(1), &json!(0)),
        "told, but nobody has said yet that it arrived"
    );
    // a number from somewhere else says nothing of it; the one it was given does
    wait(7, 0);
    assert_eq!(read(&w, id)["heard"], 0);
    wait(1, 0);
    assert_eq!(read(&w, id)["heard"], 1);
    assert!(sent(&w, id).contains(&"listening".to_string()));
    // everything else they can do
    call(&w, "person_say", id, json!({"mark": 1, "text": "still"})).unwrap();
    call(
        &w,
        "person_say",
        id,
        json!({"text": "<b>hello</b>\u{1b}\nthere"}),
    )
    .unwrap();
    call(
        &w,
        "person_change",
        id,
        json!({"mark": 1, "text": "there", "done": true}),
    )
    .unwrap();
    call(&w, "person_change", id, json!({"mark": 1, "done": true})).unwrap();
    call(&w, "person_change", id, json!({"mark": 1, "done": false})).unwrap();
    call(&w, "person_answer", id, json!({"item": 1, "pick": "Now"})).unwrap();
    call(&w, "person_answer", id, json!({"item": 1, "pick": "Now"})).unwrap();
    call(&w, "person_answer", id, json!({"item": 1})).unwrap();
    call(&w, "person_answer", id, json!({"text": "both"})).unwrap();
    call(&w, "person_change", id, json!({"mark": 1, "remove": true})).unwrap();
    let r = wait(1, 0);
    let did: Vec<&str> = r["acts"]
        .as_array()
        .unwrap()
        .iter()
        .map(|a| a["what"].as_str().unwrap())
        .collect();
    assert_eq!(
        did,
        [
            "reply", "message", "change", "done", "reopen", "answer", "answer", "answer", "remove"
        ]
    );
    assert_eq!(r["acts"][1]["text"], "<b>hello</b>\nthere");
    assert_eq!((&r["next"], &r["marks"]), (&json!(10), &json!([])));
    let q = read(&w, id);
    assert_eq!(
        (&q["items"][0]["ask"]["answer"], &q["ask"]["answer"]["text"]),
        (&Value::Null, &json!("both"))
    );
    // an agent that stops asking no longer listens, a moment later
    let r = wait(10, 1);
    assert_eq!(r["quiet"], true);
    assert_eq!(read(&w, id)["listening"], true);
    until("it stopped", || read(&w, id)["listening"] == false);
}

#[test]
fn who_speaks_is_never_an_argument() {
    let w = stage();
    let p = show(
        &w,
        json!({"items": [{"name": "A", "now": model(&w, "one.glb"), "marks": [{"place": {"bone": "chest"}, "text": "m"}]}]}),
    );
    let id = &p["id"];
    // the app window: over HTTP nothing of the person's is served, its own screens reach it
    let window = Ctx::window(Arc::new(Events::default()), Arc::new(Events::default()));
    for (name, a) in [
        (
            "person_mark",
            json!({"id": id, "item": 1, "side": "now", "spots": spot(0.0)}),
        ),
        ("person_say", json!({"id": id, "text": "yes"})),
        ("person_change", json!({"id": id, "mark": 1, "done": true})),
        ("person_answer", json!({"id": id, "pick": "Now"})),
    ] {
        let r = crate::api::dispatch(name, &a, &w.svc, &window).unwrap_err();
        assert!(r.error.contains("not served over HTTP"), "{r:?}");
    }
    assert_eq!(read(&w, id)["said"], 0);
    let r = crate::api::dispatch(
        "say_presentation",
        &json!({"id": id, "text": "x", "who": "person"}),
        &w.svc,
        &window,
    )
    .unwrap_err();
    assert!(r.error.contains("unknown argument"));
    for by in ["You", "YOU ", "\"you\""] {
        let r = call(&w, "say_presentation", id, json!({"by": by, "text": "x"})).unwrap_err();
        assert!(r.error.contains("person's own words"), "{by}");
    }
    let s = call(
        &w,
        "say_presentation",
        id,
        json!({"by": "GPT", "text": "x", "mark": 1, "done": true}),
    )
    .unwrap();
    assert_eq!((&s["who"], &s["by"]), (&json!("agent"), &json!("GPT")));
    assert_eq!(read(&w, id)["marks"][0]["done"], true);
    assert_eq!(
        read(&w, id)["said"],
        0,
        "what agents do is not the person's"
    );
    let said = invoke(
        "person_say",
        &json!({"id": id, "text": "mine"}),
        &w.svc,
        &window,
    )
    .unwrap();
    assert_eq!(
        (&said["who"], &said["by"]),
        (&json!("person"), &json!("You"))
    );
    // an agent's mark is not the person's to rewrite, and what is wrong says so
    for (name, a, says) in [
        (
            "person_change",
            json!({"mark": 1, "text": "x"}),
            "an agent's",
        ),
        (
            "person_change",
            json!({"mark": 1, "remove": true}),
            "an agent's",
        ),
        ("person_change", json!({"mark": 1}), "nothing to change"),
        ("person_answer", json!({"pick": "Now"}), "nothing was asked"),
        (
            "person_mark",
            json!({"item": 2, "side": "now", "spots": spot(0.0)}),
            "no item 2",
        ),
        (
            "person_mark",
            json!({"item": 1, "side": "before", "spots": spot(0.0)}),
            "no before",
        ),
        (
            "person_mark",
            json!({"item": 1, "side": "now", "spots": spot(0.0), "clip": "Fly"}),
            "no clip",
        ),
        (
            "person_say",
            json!({"text": "x".repeat(2001)}),
            "at most 2000",
        ),
        (
            "say_presentation",
            json!({"text": "x", "done": true}),
            "which with mark",
        ),
        (
            "say_presentation",
            json!({"text": "x", "mark": 4}),
            "no mark 4",
        ),
    ] {
        let r = call(&w, name, id, a).unwrap_err();
        assert!(r.error.contains(says), "{says}: {r:?}");
    }
    assert_eq!(read(&w, id)["said"], 1);
}

#[test]
fn the_next_round_carries_what_the_person_said() {
    let w = stage();
    let p = show(&w, json!({"ask": {"text": "ok?"}}));
    let id = &p["id"];
    paint(&w, id, 1, "one");
    paint(&w, id, 2, "the lid");
    paint(&w, id, 1, "finished");
    call(&w, "person_change", id, json!({"mark": 3, "done": true})).unwrap();
    let a = json!({"add": [{"item": 1, "place": {"bone": "chest"}, "text": "agent's"}]});
    call(&w, "mark_presentation", id, a).unwrap();
    call(
        &w,
        "say_presentation",
        id,
        json!({"mark": 1, "text": "I see it"}),
    )
    .unwrap();
    call(
        &w,
        "wait_presentation",
        id,
        json!({"after": 0, "seconds": 0}),
    )
    .unwrap();
    measured_all(&w, id);
    // the horse stands second now, the crate is gone; an agent still waits on the first round
    let next = std::thread::scope(|sc| {
        let waits = sc.spawn(|| {
            call(
                &w,
                "wait_presentation",
                id,
                json!({"after": 4, "seconds": 30}),
            )
            .unwrap()
        });
        until("it listens", || read(&w, id)["listening"] == true);
        let next = show(
            &w,
            json!({"replace": id, "items": [{"name": "Hen", "now": model(&w, "still.glb")},
            {"name": "Horse", "now": model(&w, "one.glb"), "marks": [{"place": {"bone": "chest"}, "text": "new"}]}]}),
        );
        let r = waits.join().unwrap();
        assert_eq!(
            (&r["replaced_by"], &r["quiet"], &r["next"]),
            (&next["id"], &json!(false), &json!(4))
        );
        next
    });
    assert_eq!(
        (&next["round"], &next["said"], &next["heard"]),
        (&json!(2), &json!(4), &json!(4))
    );
    // the new round's own take the free numbers from 1: here 1 is the person's
    let m = next["marks"].as_array().unwrap();
    assert_eq!(m.len(), 2);
    assert_eq!(
        (
            &m[0]["n"],
            &m[0]["item"],
            &m[0]["round"],
            &m[0]["replies"][0]["text"]
        ),
        (&json!(1), &json!(2), &json!(1), &json!("I see it"))
    );
    assert_eq!((&m[1]["n"], &m[1]["round"]), (&json!(2), &json!(2)));
    assert_eq!(
        (&next["talk"][0]["text"], &next["talk"][0]["who"]),
        (&json!("Crate: the lid"), &json!("person"))
    );
    assert_eq!(next["ask"], Value::Null);
    let ids: Vec<&Value> = next["rounds"]
        .as_array()
        .unwrap()
        .iter()
        .map(|r| &r["id"])
        .collect();
    assert_eq!(ids, [id, &next["id"]]);
    // what was done to 2 in the first round is not about the 2 of this one
    let r = call(
        &w,
        "wait_presentation",
        &next["id"],
        json!({"after": 0, "seconds": 0}),
    )
    .unwrap();
    let ns: Vec<&Value> = r["marks"]
        .as_array()
        .unwrap()
        .iter()
        .map(|m| &m["n"])
        .collect();
    assert_eq!(
        (ns, &r["acts"][1]["mark"], &r["acts"][1]["round"]),
        (vec![&json!(1)], &json!(2), &json!(1))
    );
    // its place and numbers are of the new model
    measured_all(&w, &next["id"]);
    until("looked up again", || {
        read(&w, &next["id"])["marks"][0]["numbers"]["stretch"]["now"] == 1.2
    });
    // the first round can be read and measured, and takes nothing new
    let old = read(&w, id);
    assert_eq!(
        (&old["replaced_by"], old["marks"].as_array().unwrap().len()),
        (&next["id"], 4)
    );
    measured_all(&w, id);
    for (name, a) in [
        ("say_presentation", json!({"text": "x"})),
        ("mark_presentation", json!({"remove": [4]})),
        ("wait_presentation", json!({"seconds": 0})),
        ("person_say", json!({"text": "x"})),
        ("person_answer", json!({"text": "x"})),
    ] {
        let r = call(&w, name, id, a).unwrap_err();
        assert_eq!(r.valid, vec![next["id"].as_str().unwrap()], "{name}");
    }
    assert_eq!(
        w.call("pending_presentations", json!({}))
            .unwrap()
            .as_array()
            .unwrap()
            .len(),
        1
    );
    // a list has the thread once
    show(&w, json!({}));
    paint(&w, &next["id"], 1, "unread");
    let l = w.call("list_presentations", json!({})).unwrap();
    assert_eq!(l.as_array().unwrap().len(), 2);
    let l = &l[1];
    assert_eq!(
        (
            &l["id"],
            &l["round"],
            &l["rounds"],
            &l["unheard"],
            &l["open_marks"],
            &l["items"]
        ),
        (
            &next["id"],
            &json!(2),
            &json!(2),
            &json!(1),
            &json!(3),
            &json!(2)
        )
    );
    // the same for an app started again, also when it stopped between the two files
    let file = w
        .root
        .join("cfg/presented")
        .join(id.as_str().unwrap())
        .join("present.json");
    let mut k: Value = serde_json::from_slice(&std::fs::read(&file).unwrap()).unwrap();
    k["replaced_by"] = Value::Null;
    std::fs::write(&file, k.to_string()).unwrap();
    let again = Service::new(w.settings.clone()).unwrap();
    let old = again.presents.read(id.as_str().unwrap()).unwrap();
    assert_eq!(old.replaced_by.as_deref(), next["id"].as_str());
    let new = again.presents.read(next["id"].as_str().unwrap()).unwrap();
    assert_eq!(serde_json::to_value(new).unwrap(), read(&w, &next["id"]));
}

#[test]
fn a_presentation_replaced_or_cleared_away_while_it_is_measured() {
    let w = stage();
    steer(&w, "hold");
    let first = show(&w, json!({}));
    let id = &first["id"];
    let walk = json!({"clip": "Walk", "item": 1, "seconds": 20});
    call(&w, "measure_presentation", id, walk.clone()).unwrap();
    // the next round does not wait for the rest of the first
    let next = show(&w, json!({"replace": id}));
    let m = call(&w, "measure_presentation", &next["id"], walk).unwrap();
    assert_eq!(m["ready"], true);
    let_go(&w, "hold");
    measured_all(&w, &next["id"]);
    assert_eq!(
        measured_all(&w, id)["items"][0]["state"],
        "ready",
        "and the first is finished after it"
    );
    // cleared away by twenty newer ones, while an agent waits on it and it is measured
    steer(&w, "hold");
    let doomed = show(&w, json!({}));
    let did = doomed["id"].as_str().unwrap();
    let small = json!({"items": [{"name": "A", "now": model(&w, "still.glb")}]});
    until("it is measured", || {
        w.root
            .join("cfg/presented")
            .join(did)
            .join("1-measure.json")
            .exists()
    });
    std::thread::scope(|sc| {
        let waits = sc.spawn(|| {
            call(
                &w,
                "wait_presentation",
                &doomed["id"],
                json!({"seconds": 30}),
            )
        });
        let numbers = sc.spawn(|| {
            call(
                &w,
                "measure_presentation",
                &doomed["id"],
                json!({"seconds": 30}),
            )
        });
        until("it listens", || {
            read(&w, &doomed["id"])["listening"] == true
        });
        for _ in 0..20 {
            show(&w, small.clone());
        }
        for r in [waits.join().unwrap(), numbers.join().unwrap()] {
            assert!(r.unwrap_err().error.contains("cleared away"));
        }
    });
    let_go(&w, "hold");
    let last = show(&w, small);
    measured_all(&w, &last["id"]);
    assert!(!w.root.join("cfg/presented").join(did).exists());
}

#[test]
fn closing_lets_everyone_go_and_leaves_nothing_running() {
    let w = stage();
    steer(&w, "mute");
    let p = show(&w, json!({}));
    let id = &p["id"];
    until("it runs", || jobs(&w, "measure").len() == 1);
    std::thread::scope(|sc| {
        let a = sc.spawn(|| call(&w, "wait_presentation", id, json!({"seconds": 60})));
        let b = sc.spawn(|| call(&w, "measure_presentation", id, json!({"seconds": 60})));
        until("it listens", || read(&w, id)["listening"] == true);
        let t = Instant::now();
        w.svc.close();
        assert!(a.join().unwrap().unwrap_err().error.contains("closing"));
        assert!(b.join().unwrap().unwrap_err().error.contains("closing"));
        assert!(t.elapsed() < Duration::from_secs(5));
    });
    let script = tool(&w, "explain.py").display().to_string();
    until("no Python is left", || {
        let out = std::process::Command::new("/bin/ps")
            .args(["-axww", "-o", "command="])
            .output()
            .unwrap();
        !String::from_utf8_lossy(&out.stdout).contains(&script)
    });
    // nothing says it failed: an app started again goes on with it
    let_go(&w, "mute");
    let again = Service::new(w.settings.clone()).unwrap();
    crate::api::dispatch("read_measured", &json!({"id": id}), &again, &w.ctx).unwrap();
    until("it goes on", || {
        let m = crate::api::dispatch("read_measured", &json!({"id": id}), &again, &w.ctx).unwrap();
        m[1]["state"] == "ready"
    });
}

#[test]
fn a_mark_that_changes_while_it_is_looked_up_keeps_what_was_said_last() {
    let w = stage();
    let p = show(&w, json!({}));
    let id = &p["id"];
    measured_all(&w, id);
    steer(&w, "slowmarks");
    paint(&w, id, 1, "one");
    until("it is asked", || !jobs(&w, "marks").is_empty());
    let t = Instant::now();
    call(
        &w,
        "person_change",
        id,
        json!({"mark": 1, "text": "other words"}),
    )
    .unwrap();
    paint(&w, id, 1, "two");
    assert!(
        t.elapsed() < Duration::from_millis(400),
        "the person never waits for Python"
    );
    until("both are looked up", || {
        let q = read(&w, id);
        (0..2).all(|i| {
            q["marks"][i]["place"] == "chest, top"
                && q["marks"][i]["numbers"]["stretch"]["now"] == 1.2
        })
    });
    let q = read(&w, id);
    assert_eq!(
        (
            &q["marks"][0]["text"],
            &q["marks"][0]["clip"],
            &q["marks"][0]["at"]
        ),
        (&json!("other words"), &Value::Null, &Value::Null)
    );
    // removed while it is looked up: it stays removed
    paint(&w, id, 1, "three");
    call(&w, "person_change", id, json!({"mark": 3, "remove": true})).unwrap();
    until("nothing is left to look up", || {
        w.svc
            .presents
            .peek(id.as_str().unwrap())
            .unwrap()
            .to_look
            .is_empty()
    });
    assert_eq!(read(&w, id)["marks"].as_array().unwrap().len(), 2);
    // the tool fails: the paint stays, without words
    let_go(&w, "slowmarks");
    steer(&w, "nomarks");
    paint(&w, id, 1, "four");
    until("it is given up", || {
        w.svc
            .presents
            .peek(id.as_str().unwrap())
            .unwrap()
            .to_look
            .is_empty()
    });
    let q = read(&w, id);
    assert_eq!(
        (
            &q["marks"][2]["place"],
            &q["marks"][2]["problem"],
            q["marks"][2]["spots"].as_array().unwrap().len()
        ),
        (&Value::Null, &Value::Null, 1)
    );
    let r = call(
        &w,
        "mark_presentation",
        id,
        json!({"add": [{"item": 1, "place": {"bone": "chest"}, "text": "x"}]}),
    )
    .unwrap_err();
    assert!(r.error.contains("could not be placed"), "{r:?}");
}

#[test]
fn a_picture_of_what_the_person_sees() {
    let w = stage();
    let p = show(&w, json!({}));
    let id = &p["id"];
    let look = |a: Value| call(&w, "look_presentation", id, a);
    let job = || {
        serde_json::from_slice::<Value>(&std::fs::read(tool(&w, "picture.json")).unwrap()).unwrap()
    };
    paint(&w, id, 1, "here");
    call(
        &w,
        "mark_presentation",
        id,
        json!({"add": [{"item": 1, "place": {"worst": "stretch"}, "text": "torn"},
        {"item": 1, "place": {"bone": "chest"}, "clip": "Trot", "text": "on the other clip"}]}),
    )
    .unwrap();
    let r = look(json!({"mark": 2, "heat": "stretch", "worst": true})).unwrap();
    assert_eq!(
        (&r["rel"], &r["item"], &r["at"], &r["view"]["az"]),
        (&json!("look-1.png"), &json!(1), &json!(0.25), &json!(1.0))
    );
    let j = job();
    let ns: Vec<&Value> = j["marks"]
        .as_array()
        .unwrap()
        .iter()
        .map(|m| &m["n"])
        .collect();
    assert_eq!(ns, [2, 1], "its own first, and none of another clip");
    assert!(
        j["heat"]["before"]
            .as_str()
            .unwrap()
            .ends_with("1-before.0.heat")
    );
    assert_eq!(
        (&j["sides"], &j["mark"], &j["size"]),
        (&json!(["before", "now"]), &json!(2), &json!(512))
    );
    let r = look(json!({"item": "Horse", "heat": "stretch", "marks": false, "sides": ["now"], "view": "front"})).unwrap();
    assert_eq!(
        (&r["at"], &r["view"]),
        (&json!(0.25), &json!("front")),
        "the moment it shows most"
    );
    assert_eq!(
        (&job()["marks"], &job()["sides"]),
        (&json!([]), &json!(["now"]))
    );
    let url = r["url"].as_str().unwrap();
    assert_eq!(
        url,
        format!(
            "/api/file?presentation={}&rel=look-2.png",
            id.as_str().unwrap()
        )
    );
    assert!(
        w.svc
            .presents
            .file(id.as_str().unwrap(), "look-2.png")
            .is_ok()
    );
    // a mark about a map and with no moment: where that map shows most
    call(&w, "mark_presentation", id, json!({"add": [{"item": 1, "place": {"bone": "chest"}, "heat": "stretch", "text": "about it"}]})).unwrap();
    assert_eq!(look(json!({"mark": 4})).unwrap()["at"], 0.25);
    for (a, says) in [
        (json!({}), "say which item"),
        (json!({"item": 2, "mark": 1}), "mark 1 is on Horse"),
        (json!({"mark": 9}), "no mark 9"),
        (json!({"item": 2, "sides": ["before"]}), "no before"),
        (json!({"item": 1, "worst": true}), "goes with heat"),
        (json!({"item": 1, "compare": true}), "goes with heat"),
        (
            json!({"item": 1, "compare": true, "heat": "moved"}),
            "leave compare out",
        ),
        (
            json!({"item": 1, "compare": true, "heat": "stretch"}),
            "not one mesh",
        ),
        (json!({"item": 1, "heat": "folded"}), "it is too big for it"),
        (json!({"item": 1, "clip": "Fly"}), "no clip"),
    ] {
        let r = look(a).unwrap_err();
        assert!(r.error.contains(says), "{says}: {r:?}");
    }
    // two at once get two names; the newest 20 stay
    std::thread::scope(|sc| {
        for _ in 0..4 {
            sc.spawn(|| (0..5).for_each(|_| drop(look(json!({"item": 2})).unwrap())));
        }
    });
    let dir = w.root.join("cfg/presented").join(id.as_str().unwrap());
    assert_eq!(pictures(&dir), (4..=23).collect::<Vec<u64>>());
    let again = Service::new(w.settings.clone()).unwrap();
    let r = crate::api::dispatch(
        "look_presentation",
        &json!({"id": id, "item": 2}),
        &again,
        &w.ctx,
    )
    .unwrap();
    assert_eq!(r["rel"], "look-24.png");
}

#[test]
fn what_is_kept_has_limits_and_a_write_that_fails_changes_nothing() {
    let w = stage();
    let p = show(
        &w,
        json!({"items": [{"name": "A", "now": model(&w, "still.glb")}]}),
    );
    let id = &p["id"];
    for i in 0..limits().talk {
        call(&w, "person_say", id, json!({"text": i.to_string()})).unwrap();
    }
    for name in ["person_say", "say_presentation"] {
        let r = call(&w, name, id, json!({"text": "one more"})).unwrap_err();
        assert!(r.error.contains("at most 300"), "{r:?}");
    }
    let mut k = w.svc.presents.peek(id.as_str().unwrap()).unwrap();
    for _ in 0..limits().log {
        k.act(Did::Message, None, None, None, None);
    }
    assert_eq!((k.log.len(), k.log[0].seq, k.shown.said), (1000, 301, 1300));
    // a disk that takes nothing: refused, and what is read is as it was
    let dir = w.root.join("cfg/presented").join(id.as_str().unwrap());
    measured_all(&w, id);
    let was = read(&w, id);
    use std::os::unix::fs::PermissionsExt;
    std::fs::set_permissions(&dir, std::fs::Permissions::from_mode(0o500)).unwrap();
    let r = call(
        &w,
        "person_mark",
        id,
        json!({"item": 1, "side": "now", "spots": spot(0.0)}),
    );
    std::fs::set_permissions(&dir, std::fs::Permissions::from_mode(0o700)).unwrap();
    assert!(r.is_err());
    assert_eq!(read(&w, id), was);
}

#[test]
fn a_mark_knows_which_heat_map_it_is_about() {
    let w = stage();
    let p = show(
        &w,
        json!({"items": [{"name": "Horse", "before": model(&w, "one.glb"), "now": model(&w, "two.glb"), "marks": [
        {"place": {"worst": "stretch"}, "text": "its worst place says it"},
        {"place": {"at": [0, 1, 0], "r": 0.05}, "text": "named", "heat": "twitch"},
        {"place": {"at": [0, 1, 0], "r": 0.05}, "text": "none"}]}]}),
    );
    let id = &p["id"];
    let heats = |p: &Value| -> Vec<Value> {
        let m = p["marks"].as_array().unwrap();
        m.iter().map(|m| m["heat"].clone()).collect()
    };
    assert_eq!(heats(&p), [json!("stretch"), json!("twitch"), Value::Null]);
    measured_all(&w, id);
    call(
        &w,
        "person_mark",
        id,
        json!({"item": 1, "side": "now", "spots": spot(0.5), "text": "mine", "heat": "moved"}),
    )
    .unwrap();
    call(
        &w,
        "mark_presentation",
        id,
        json!({"change": [{"mark": 3, "heat": "folded"}, {"mark": 2, "text": "new words"}]}),
    )
    .unwrap();
    assert_eq!(
        heats(&read(&w, id)),
        [
            json!("stretch"),
            json!("twitch"),
            json!("folded"),
            json!("moved")
        ]
    );
}
