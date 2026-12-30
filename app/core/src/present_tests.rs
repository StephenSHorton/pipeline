//! Presentations (D58) on the edit tests' stand-in worker, with a stand-in pack.py. No real model is read.
use super::*;
use crate::edit::tests::{World, world};
use crate::http::Events;
use serde_json::json;
use std::sync::Arc;
use std::time::Duration;

/// As stages/edit/pack.py --glb: a GLB whose JSON says what the stand-in worker's state.json holds. A model with a bone
/// called `bad` is refused.
const PACK: &str = r#"
import json, struct, sys
a = sys.argv[1:]
assert a[0] == "--glb"
shows = a[-1].split(",") if a[-2] == "--show" else None
a = a[1:-2] if shows else a[1:]
for model, out, show in zip(a[::2], a[1::2], shows or ["skin"] * len(a)):
    st = json.load(open(model + "/state.json"))
    if "bad" in st["bones"]:
        print(json.dumps({"ok": False, "error": "a bone is bad"})); continue
    j = json.dumps({"meshes": [{}], "animations": [{"name": c} for c in st["clips"]], "extras": st["triangles"], "show": show}).encode()
    j += b" " * (-len(j) % 4)
    open(out, "wb").write(b"glTF" + struct.pack("<III", 2, 20 + len(j), len(j)) + b"JSON" + j)
    print(json.dumps({"ok": True}))
"#;

pub(crate) fn glb(j: Value) -> Vec<u8> {
    let mut j = j.to_string().into_bytes();
    while !j.len().is_multiple_of(4) {
        j.push(b' ');
    }
    let mut b = b"glTF".to_vec();
    for n in [2, 20 + j.len() as u32, j.len() as u32] {
        b.extend(n.to_le_bytes());
    }
    b.extend(b"JSON");
    b.extend(j);
    b
}

pub(crate) fn ready() -> World {
    let w = world();
    let edit = w.root.join("repo/stages/edit");
    std::fs::create_dir_all(&edit).unwrap();
    std::fs::write(edit.join("pack.py"), PACK).unwrap();
    // Version 1 as a model with a clip
    let one = glb(json!({"meshes": [{}], "animations": [{"name": "Walk"}, {}]}));
    std::fs::write(w.asset.join("takes/1/export/dog/master.glb"), one).unwrap();
    w
}

pub(crate) fn file(w: &World, name: &str, j: Value) -> String {
    let p = w.root.join(name);
    std::fs::write(&p, glb(j)).unwrap();
    p.display().to_string()
}

/// What the presented file `rel` holds.
fn holds(w: &World, p: &Value, rel: &str) -> Value {
    let b = w.svc.presents.file(p["id"].as_str().unwrap(), rel).unwrap();
    crate::glb::json(&b).unwrap()
}

fn folders(w: &World) -> usize {
    std::fs::read_dir(w.root.join("cfg/presented")).map_or(0, |d| d.count())
}

#[test]
fn a_model_is_a_version_a_session_or_a_file_and_the_copies_outlive_them() {
    let w = ready();
    let id = w.open();
    let s = |name: &str, extra: Value| {
        let mut a = json!({"session": id});
        a.as_object_mut()
            .unwrap()
            .extend(extra.as_object().unwrap().clone());
        w.call(name, a).unwrap()
    };
    s("clip", json!({"name": "Walk", "seconds": 1, "loop": true}));
    s("checkpoint", json!({"tag": "walks"}));
    s("select", json!({"name": "ear", "where": {"piece": 0}}));
    s("select", json!({"name": "tail", "where": {"piece": 0}}));
    let f = file(&w, "crate.glb", json!({"meshes": [{}]}));
    let now = json!({"session": id});
    let p = w
        .call(
            "present",
            json!({"title": " The walk ", "by": "Claude Code", "items": [
                {"name": "Opened", "before": {"session": id, "at": "opened"}, "now": now},
                {"name": "Tag", "before": {"session": id, "at": "walks"}, "now": now},
                {"name": "Back", "before": {"session": id, "back": 1}, "now": now},
                {"name": "Version", "before": {"asset": w.a(), "n": 1}, "now": now},
                {"name": "File", "now": {"file": f}}]}),
        )
        .unwrap();
    assert_eq!(
        (&p["title"], &p["held"]),
        (&json!("The walk"), &json!(false))
    );
    // the state now, and each way to the state before; the session itself is as it was
    let tris = |rel: &str| holds(&w, &p, rel)["extras"].clone();
    assert_eq!(
        ["1-before.glb", "2-before.glb", "3-before.glb", "1-now.glb"].map(tris),
        [100, 100, 102, 104].map(|n| json!(n))
    );
    assert_eq!(p["items"][0]["before"]["clips"], json!([]));
    assert_eq!(p["items"][1]["before"]["clips"], json!(["Walk"]));
    assert_eq!(
        p["items"][3]["before"]["clips"],
        json!(["Walk", "animation_1"])
    );
    assert_eq!(p["items"][3]["before"]["what"], "Version 1");
    assert_eq!(p["items"][0]["now"]["what"], "edited from Version 1");
    // the clip played first: the one there is; a model with none stands
    assert_eq!(p["items"][0]["clip"], "Walk");
    assert_eq!(
        (&p["items"][4]["clip"], &p["items"][4]["before"]),
        (&Value::Null, &Value::Null)
    );
    assert_eq!(
        w.call("edit_list", json!({})).unwrap()[0]["summary"]["triangles"],
        104
    );
    // everything it was made from goes; the presentation stays, also for an app started again
    w.call("edit_close", json!({"session": id})).unwrap();
    std::fs::remove_file(&f).unwrap();
    std::fs::remove_dir_all(&w.asset).unwrap();
    assert_eq!(tris("1-now.glb"), 104);
    let again = Service::new(w.settings.clone()).unwrap();
    let read = again.presents.read(p["id"].as_str().unwrap()).unwrap();
    assert_eq!(serde_json::to_value(read).unwrap(), p);
    assert_eq!(again.presents.pending().len(), 1);
    assert!(
        again
            .presents
            .file(p["id"].as_str().unwrap(), "5-now.glb")
            .is_ok()
    );
    // no path but its own files
    for bad in ["present.json", "../settings.json", "5-before.glb", ""] {
        assert!(
            again.presents.file(p["id"].as_str().unwrap(), bad).is_err(),
            "{bad}"
        );
    }
}

#[test]
fn it_comes_forward_or_waits_while_a_note_is_typed() {
    let w = ready();
    let f = file(&w, "a.glb", json!({"meshes": [{}]}));
    let ask = || {
        w.call(
            "present",
            json!({"title": "t", "items": [{"name": "A", "now": {"file": f}}]}),
        )
        .unwrap()
    };
    w.call("set_typing", json!({"typing": true})).unwrap();
    let held = ask();
    assert_eq!(
        (&held["held"], &held["by"]),
        (&json!(true), &json!("An agent"))
    );
    w.call("set_typing", json!({"typing": false})).unwrap();
    let forward = ask();
    assert_eq!(forward["held"], false);
    let events: Arc<Events> = w.ctx.events.clone();
    let sent: Vec<Value> = events
        .after(0, Duration::ZERO)
        .0
        .iter()
        .filter(|e| e["channel"] == "present")
        .map(|e| e["event"].clone())
        .collect();
    assert_eq!(sent, vec![held.clone(), forward.clone()]);
    // a window that opens later finds both; one it has opened waits no more, and can still be read
    assert_eq!(
        w.call("pending_presentations", json!({})).unwrap(),
        json!([held, forward])
    );
    w.call("dismiss_presentation", json!({"id": held["id"]}))
        .unwrap();
    assert_eq!(
        w.call("pending_presentations", json!({})).unwrap(),
        json!([forward])
    );
    assert_eq!(
        w.call("read_presentation", json!({"id": held["id"]}))
            .unwrap(),
        held
    );
    assert!(
        w.call("dismiss_presentation", json!({"id": "p-1"}))
            .is_err()
    );
}

#[test]
fn an_agent_replaces_its_own_and_old_ones_are_cleared_away() {
    let w = ready();
    let f = file(&w, "a.glb", json!({"meshes": [{}]}));
    let ask = |by: &str, replace: Value| {
        w.call("present", json!({"title": "t", "by": by, "replace": replace, "items": [{"name": "A", "now": {"file": f}}]}))
    };
    let first = ask("Claude Code", Value::Null).unwrap();
    let r = ask("GPT", first["id"].clone()).unwrap_err();
    assert!(r.error.contains("Claude Code's, not yours (GPT)"), "{r:?}");
    let second = ask("Claude Code", first["id"].clone()).unwrap();
    assert_eq!(
        w.call("pending_presentations", json!({})).unwrap(),
        json!([second])
    );
    // the earlier round stays, to read (D79); the next one after it is of the newest
    let old = w
        .call("read_presentation", json!({"id": first["id"]}))
        .unwrap();
    assert_eq!(old["replaced_by"], second["id"]);
    assert_eq!((&second["replaces"], folders(&w)), (&first["id"], 2));
    let r = ask("Claude Code", first["id"].clone()).unwrap_err();
    assert_eq!(r.valid, vec![second["id"].as_str().unwrap()]);
    let r = ask("Claude Code", json!("p-1")).unwrap_err();
    assert_eq!(r.valid, vec![second["id"].as_str().unwrap()]);
    let newer: Vec<Value> = (0..KEEP)
        .map(|_| ask("Claude Code", Value::Null).unwrap())
        .collect();
    // the oldest went, and only it
    assert_eq!(
        w.call("pending_presentations", json!({})).unwrap(),
        json!(newer)
    );
    assert_eq!(folders(&w), KEEP);
}

#[test]
fn a_session_a_long_call_holds_is_presented_as_after_its_last_change() {
    let w = ready();
    let id = w.open();
    w.call(
        "select",
        json!({"session": id, "name": "ear", "where": {"piece": 0}}),
    )
    .unwrap();
    std::thread::scope(|sc| {
        let long = sc.spawn(|| w.call("cut", json!({"session": id, "gap": 98})));
        std::thread::sleep(Duration::from_millis(600));
        assert_eq!(w.call("edit_list", json!({})).unwrap()[0]["busy"], true);
        let p = w
            .call(
                "present",
                json!({"title": "t", "items": [
                    {"name": "A", "before": {"session": id, "at": "opened"}, "now": {"session": id}}]}),
            )
            .unwrap();
        let tris = |rel: &str| holds(&w, &p, rel)["extras"].clone();
        assert_eq!(
            (tris("1-before.glb"), tris("1-now.glb")),
            (json!(100), json!(102))
        );
        // a snapshot that is not there is refused in words, with no path in them
        std::fs::remove_dir_all(w.asset.join("edits").join(&id).join("snaps/1")).unwrap();
        let r = w
            .call(
                "present",
                json!({"title": "t", "items": [{"name": "A", "now": {"session": id}}]}),
            )
            .unwrap_err();
        assert!(
            r.error.contains("ask again") && !r.error.contains("snaps"),
            "{r:?}"
        );
        w.call("edit_close", json!({"session": id})).unwrap();
        assert!(long.join().unwrap().is_err());
    });
}

#[test]
fn a_session_in_the_middle_of_an_undo_is_presented_as_it_will_be() {
    let w = ready();
    let id = w.open();
    for name in ["slow-load", "ear"] {
        let a = json!({"session": id, "name": name, "where": {"piece": 0}});
        w.call("select", a).unwrap();
    }
    std::thread::scope(|sc| {
        let undo = sc.spawn(|| w.call("undo", json!({"session": id})));
        std::thread::sleep(Duration::from_millis(500));
        assert_eq!(w.call("edit_list", json!({})).unwrap()[0]["busy"], true);
        let p = w
            .call(
                "present",
                json!({"title": "t", "items": [{"name": "A", "now": {"session": id}}]}),
            )
            .unwrap();
        assert_eq!(holds(&w, &p, "1-now.glb")["extras"], 102);
        undo.join().unwrap().unwrap();
    });
}

#[test]
fn an_app_started_again_keeps_what_was_dismissed_and_clears_half_copies() {
    let w = ready();
    let f = file(&w, "a.glb", json!({"meshes": [{}]}));
    let ask = || {
        w.call(
            "present",
            json!({"title": "t", "items": [{"name": "A", "now": {"file": f}}]}),
        )
        .unwrap()
    };
    let (seen, waits) = (ask(), ask());
    w.call("dismiss_presentation", json!({"id": seen["id"]}))
        .unwrap();
    let half = w.root.join("cfg/presented/.new-p-1");
    std::fs::create_dir_all(&half).unwrap();
    std::fs::write(half.join("1-now.glb"), "x").unwrap();
    let again = Service::new(w.settings.clone()).unwrap();
    let pending = serde_json::to_value(again.presents.pending()).unwrap();
    assert_eq!(pending, json!([waits]));
    assert!(again.presents.read(seen["id"].as_str().unwrap()).is_ok());
    assert!(!half.exists());
}

#[test]
fn a_refusal_names_the_item_and_shows_nothing() {
    let w = ready();
    let id = w.open();
    let ok = file(
        &w,
        "ok.glb",
        json!({"meshes": [{}], "animations": [{"name": "Walk"}]}),
    );
    let empty = file(&w, "empty.glb", json!({"asset": {}}));
    let packed = file(
        &w,
        "packed.glb",
        json!({"meshes": [{}], "extensionsRequired": ["KHR_draco_mesh_compression"]}),
    );
    let apart = file(
        &w,
        "apart.glb",
        json!({"meshes": [{}], "images": [{"uri": "skin.png"}]}),
    );
    let broken = file(
        &w,
        "broken.glb",
        json!({"meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
            "accessors": [{"bufferView": 3, "componentType": 5126, "type": "VEC3", "count": 3}]}),
    );
    let short = w.root.join("short.glb");
    let b = std::fs::read(&ok).unwrap();
    std::fs::write(&short, [&b[..8], &9999u32.to_le_bytes(), &b[12..]].concat()).unwrap();
    std::fs::write(w.root.join("text.glb"), "hello, not a model at all").unwrap();
    std::fs::write(w.root.join("a.png"), "x").unwrap();
    let at = |n: &str| w.root.join(n).display().to_string();
    for (now, says) in [
        (json!({}), "name the model one way"),
        (json!({"file": ok, "session": id}), "name the model one way"),
        (json!({"asset": w.a()}), "its asset and its n"),
        (json!({"file": ok, "at": "opened"}), "for an edit session"),
        (
            json!({"session": id, "at": "opened", "back": 1}),
            "not both",
        ),
        (json!({"asset": w.a(), "n": 7}), "has no Version 7"),
        (json!({"asset": "/no/such", "n": 1}), "/no/such"),
        (json!({"session": "nope"}), "no open edit session \"nope\""),
        (
            json!({"session": id, "at": "nope"}),
            "no checkpoint \"nope\"",
        ),
        (json!({"session": id, "back": 3}), "cannot go back 3"),
        (json!({"file": "ok.glb"}), "not an absolute path"),
        (json!({"file": at("gone.glb")}), "no such file"),
        (json!({"file": at("a.png")}), "not a .glb file"),
        (json!({"file": at("text.glb")}), "not a GLB file"),
        (json!({"file": short}), "cut short"),
        (json!({"file": empty}), "no model in it"),
        (json!({"file": packed}), "KHR_draco_mesh_compression"),
        (json!({"file": apart}), "in other files"),
        (json!({"file": broken}), "the file is damaged"),
    ] {
        let items = json!([{"name": "Hen", "now": {"file": ok}}, {"name": "Horse", "before": now, "now": {"file": ok}}]);
        let r = w
            .call("present", json!({"title": "t", "items": items}))
            .unwrap_err();
        assert!(
            r.error.starts_with("Horse, before: ") && r.error.contains(says),
            "{says}: {r:?}"
        );
    }
    let one = |it: Value| {
        w.call("present", json!({"title": "t", "items": [it]}))
            .unwrap_err()
    };
    let r = one(json!({"name": "Horse", "now": {"file": ok}, "clip": "Trot"}));
    assert_eq!(
        (r.error.as_str(), r.valid),
        ("Horse has no clip \"Trot\"", vec!["Walk".to_string()])
    );
    w.call(
        "bone_add",
        json!({"session": id, "name": "bad", "head": [0, 0, 0], "tail": [0, 1, 0]}),
    )
    .unwrap();
    let r = one(json!({"name": "Horse", "now": {"session": id}}));
    assert_eq!(
        r.error,
        "Horse, now: the session's model could not be written: a bone is bad"
    );
    assert!(
        w.call(
            "present",
            json!({"title": " ", "items": [{"name": "A", "now": {"file": ok}}]})
        )
        .unwrap_err()
        .error
        .contains("title")
    );
    assert!(
        w.call("present", json!({"title": "t", "items": []}))
            .is_err()
    );
    // nothing was shown, and nothing is left behind
    assert!(w.svc.presents.pending().is_empty());
    assert_eq!(folders(&w), 0);
    assert!(
        w.ctx
            .events
            .after(0, Duration::ZERO)
            .0
            .iter()
            .all(|e| e["channel"] != "present")
    );
}

/// A session with inside parts shown as it is asked: whole, half open, the inside parts alone (D61), or cut up (D64).
#[test]
fn a_sessions_inside_parts_are_presented() {
    let w = ready();
    let id = w.open();
    let p = w
        .call(
            "present",
            json!({"title": "t", "items": [
                {"name": "A", "before": {"session": id}, "now": {"session": id, "show": "half"}},
                {"name": "B", "now": {"session": id, "show": "inside"}},
                {"name": "C", "now": {"session": id, "show": "cut"}}]}),
        )
        .unwrap();
    let show = |v: &Value| holds(&w, &p, v["file"].as_str().unwrap())["show"].clone();
    let (a, b) = (&p["items"][0], &p["items"][1]);
    assert_eq!(
        [show(&a["before"]), show(&a["now"]), show(&b["now"])],
        [json!("skin"), json!("half"), json!("inside")]
    );
    assert!(a["now"]["what"].as_str().unwrap().ends_with(", half open"));
    let c = &p["items"][2]["now"];
    assert_eq!(show(c), json!("cut"));
    assert!(c["what"].as_str().unwrap().ends_with(", limbs cut off"));
    let r = w
        .call(
            "present",
            json!({"title": "t", "items": [{"name": "A", "now": {"file": "/x.glb", "show": "half"}}]}),
        )
        .unwrap_err();
    assert!(r.error.contains("for an edit session"), "{r:?}");
}

/// A version kept with its inside parts is presented from the file that has them, and says which way it faces (D77).
#[test]
fn a_version_kept_with_its_inside_parts_is_presented_with_them() {
    let w = ready();
    let present = || {
        w.call(
            "present",
            json!({"title": "t", "items": [{"name": "A", "now": {"asset": w.a(), "n": 1}}]}),
        )
        .unwrap()
    };
    let p = present();
    assert_eq!(holds(&w, &p, "1-now.glb")["extras"], Value::Null);
    assert_eq!(p["items"][0]["now"].get("front"), None);
    let export = w.asset.join("takes/1/export/dog");
    let both = glb(json!({"meshes": [{}, {"name": "inside_body_bone"}], "extras": "both"}));
    std::fs::write(export.join("with_inside.glb"), both).unwrap();
    std::fs::write(export.join("asset.json"), r#"{"axes": {"front": "-z"}}"#).unwrap();
    let p = present();
    assert_eq!(holds(&w, &p, "1-now.glb")["extras"], "both");
    assert_eq!(p["items"][0]["now"]["front"], "-z");
    assert_eq!(p["items"][0]["now"]["what"], "Version 1");
}
