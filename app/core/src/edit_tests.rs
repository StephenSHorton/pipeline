//! Edit sessions against a stand-in worker (a small Python script that speaks docs/edit-worker.md) and a stand-in
//! check_master. Nothing here runs the real worker or any model.
use super::*;
use crate::api::{Ctx, dispatch};
use crate::http::Events;
use crate::settings::Settings;
use std::time::Duration;

/// Speaks the protocol: holds `{triangles, selections, bones, clips}` in model/state.json. `crash` exits mid-request;
/// `slow` never answers; a model with a selection `slow-load` loads slowly; `keys` refuses an unknown bone.
const FAKE: &str = r#"
import json, os, sys, shutil
d = sys.argv[sys.argv.index("--session") + 1]
model = os.path.join(d, "model")
st = {}
def save():
    os.makedirs(model, exist_ok=True)
    json.dump(st, open(os.path.join(model, "state.json"), "w"))
def summary(changed=None):
    return {"triangles": st["triangles"], "triangles_from": 100, "selections": sorted(st["selections"]),
            "joints": st["bones"], "clips": st["clips"], "skinned": bool(st["bones"]), "changed": changed}
print(json.dumps({"hello": "pipeline-edit-worker", "protocol": int(os.environ.get("FAKE_PROTOCOL", "1")),
                  "commands": ["open", "load", "save", "summary", "look", "select", "selections", "keys", "bone_add", "clip", "cut", "paint"]}), flush=True)
for line in sys.stdin:
    q = json.loads(line); cmd, a = q["cmd"], q["args"]
    out = {"id": q["id"], "ok": True, "changed": False, "result": None}
    sys.stderr.write("got " + cmd + "\n"); sys.stderr.flush()
    if cmd == "open":
        shutil.copy(a["master"], os.path.join(model, "model.glb"))
        st = {"triangles": 100, "selections": {}, "bones": [], "clips": []}
        save(); out["result"] = summary()
    elif cmd == "load":
        st = json.load(open(os.path.join(model, "state.json"))); out["result"] = summary()
        if "slow-load" in st["selections"]:
            import time; time.sleep(1.5)
    elif cmd == "select":
        st["selections"][a["name"]] = 12; st["triangles"] += 2; save()
        out.update(changed=True, result={"name": a["name"], "triangles": 12, "summary": summary("selected " + a["name"])})
    elif cmd == "paint":
        # a paint writes the map it changed into model/tex/ (docs/edit-worker.md section 3)
        os.makedirs(os.path.join(model, "tex"), exist_ok=True)
        open(os.path.join(model, "tex", "baseColor.png"), "w").write(json.dumps(a["colour"]))
        st["maps_changed"] = ["baseColor"]; save()
        out.update(changed=True, result={"summary": summary("painted " + a["select"])})
    elif cmd == "selections":
        out["result"] = [{"name": k, "triangles": v} for k, v in st["selections"].items()]
    elif cmd == "bone_add":
        st["bones"].append(a["name"]); save(); out.update(changed=True, result={"summary": summary("added bone " + a["name"])})
    elif cmd == "clip":
        st["clips"].append(a["name"]); save(); out.update(changed=True, result={"summary": summary("added clip " + a["name"])})
    elif cmd == "keys":
        if a["bone"] not in st["bones"]:
            # a half-done change the core must undo
            st["triangles"] = -1; save()
            out = {"id": q["id"], "ok": False, "error": "no bone named " + a["bone"], "valid": st["bones"]}
        else:
            out.update(changed=True, result={"summary": summary("keyed " + a["bone"])})
    elif cmd == "look":
        rel = os.path.join("edits", os.path.basename(d), "pictures", "%04d-look.png" % q["id"])
        open(os.path.join(d, "pictures", "%04d-look.png" % q["id"]), "wb").write(b"\x89PNG fake")
        out["result"] = {"pictures": [{"name": "front", "rel": rel}]}
    elif cmd == "cut":
        if a.get("gap") == 99:
            sys.stderr.write("Traceback: boom\n"); sys.stderr.flush(); sys.exit(3)
        if a.get("gap") == 98:
            import time; time.sleep(1000)
    elif cmd == "save":
        shutil.copy(os.path.join(model, "model.glb"), os.path.join(a["dir"], "master.glb"))
        rig = {"skins": 1, "joints": len(st["bones"]), "clips": st["clips"]} if st["clips"] else None
        json.dump({"format": "pipeline-asset", "rig": rig, "mesh": {"triangles": st["triangles"]}, "size_m": {"y": 0.6}},
                  open(os.path.join(a["dir"], "asset.json"), "w"))
        out["result"] = {"files": ["master.glb", "asset.json"], "rigged": bool(rig), "clips": st["clips"], "summary": summary()}
        if a["inside"]:
            out["result"]["inside"] = "kept"
            out["result"]["cuts"] = {"places": ["neck"], "left_out": []}
    elif cmd == "quit":
        print(json.dumps(out), flush=True); break
    print(json.dumps(out), flush=True)
"#;

/// Fails the master when the asset.json says more than 1,000 triangles; otherwise two ok rows and a note.
const CHECK: &str = r#"
import json, sys, os
f = sys.argv[1]
a = json.load(open(os.path.join(os.path.dirname(f), "asset.json")))
t = a["mesh"]["triangles"]
lim = int(sys.argv[sys.argv.index("--max-tris") + 1])
rows = [{"status": "ok", "id": "one_mesh", "text": "one mesh"},
        {"status": "FAIL" if t > 1000 else "ok", "id": "no_dense", "text": "%d triangles" % t},
        {"status": "ok" if t <= lim else "FAIL", "id": "triangles", "text": "%d triangles, limit %d" % (t, lim)},
        {"status": "note", "id": "rig", "text": "a note"}]
print(json.dumps({"file": f, "passed": t <= 1000, "rows": rows}))
"#;

/// As stages/export/rewrite.py: writes each engine's manifest in the version's export folder (first time or again), or
/// fails when `fail` is beside it.
const REWRITE: &str = r#"
import json, os, sys
v, a = sys.argv[1], sys.argv[2:]
stem = a[a.index("--stem") + 1]
h = float(a[a.index("--height") + 1]) if "--height" in a else None
if os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fail")):
    sys.stderr.write("Traceback\nexport_unreal: the rig has two roots\n"); sys.exit(1)
d = os.path.join(v, "export", stem)
for e in ("sbox", "unreal", "roblox"):
    os.makedirs(os.path.join(d, e), exist_ok=True)
    json.dump({} if h is None else {"height_m": h}, open(os.path.join(d, e, "manifest.json"), "w"))
"#;

pub(crate) struct World {
    _d: tempfile::TempDir,
    pub(crate) root: PathBuf,
    pub(crate) asset: PathBuf,
    pub(crate) settings: PathBuf,
    pub(crate) svc: Service,
    pub(crate) ctx: Ctx,
}

/// The smallest GLB: a header and a JSON chunk with no mesh (enough for the versions list to show it).
fn glb() -> Vec<u8> {
    let mut j = br#"{"asset":{"version":"2.0"}}"#.to_vec();
    while !j.len().is_multiple_of(4) {
        j.push(b' ');
    }
    let mut b = b"glTF".to_vec();
    b.extend(2u32.to_le_bytes());
    b.extend((20 + j.len() as u32).to_le_bytes());
    b.extend((j.len() as u32).to_le_bytes());
    b.extend(b"JSON");
    b.extend(j);
    b
}

fn python() -> String {
    "python3".into()
}

pub(crate) fn world() -> World {
    let d = tempfile::tempdir().unwrap();
    let root = d.path().canonicalize().unwrap();
    let repo = root.join("repo");
    std::fs::create_dir_all(repo.join("bin")).unwrap();
    std::fs::create_dir_all(repo.join("stages/export/master")).unwrap();
    std::fs::write(repo.join("bin/make-asset"), "#!/bin/sh\n").unwrap();
    std::fs::write(repo.join("stages/export/master/check_master.py"), CHECK).unwrap();
    std::fs::write(repo.join("stages/export/rewrite.py"), REWRITE).unwrap();
    std::fs::write(root.join("fake_worker.py"), FAKE).unwrap();
    let set = root.join("farm");
    let asset = set.join("dog");
    let v1 = asset.join("takes/1");
    std::fs::create_dir_all(v1.join("export/dog")).unwrap();
    std::fs::create_dir_all(v1.join("concept")).unwrap();
    std::fs::write(set.join("set.json"), r#"{"name": "farm", "brief": ""}"#).unwrap();
    std::fs::write(
        asset.join("settings.json"),
        r#"{"stem": "dog", "faces": null, "kind": "animal", "size": 512}"#,
    )
    .unwrap();
    std::fs::write(
        v1.join("settings.json"),
        r#"{"stem": "dog", "faces": null, "kind": "animal", "size": 512}"#,
    )
    .unwrap();
    std::fs::write(v1.join("export/dog/master.glb"), glb()).unwrap();
    std::fs::write(
        v1.join("export/dog/asset.json"),
        r#"{"format": "pipeline-asset", "rig": null}"#,
    )
    .unwrap();
    std::fs::write(v1.join("dog.glb"), glb()).unwrap();
    std::fs::write(v1.join("concept/sheet.png"), b"png").unwrap();
    let v = Version {
        n: 1,
        made: Some(versions::now()),
        state: VersionState::Done,
        why: Why {
            kind: WhyKind::First,
            text: "first".into(),
            by: "you".into(),
            from: None,
        },
        note: None,
        pins: vec![],
        settings_change: vec![],
        accepted: true,
        checks: None,
        engine_files_at: None,
        message: None,
        agent: None,
        from: None,
        started: None,
        went_back_to: None,
        drawings: None,
    };
    versions::write(&asset, &v).unwrap();
    let settings = root.join("cfg/settings.json");
    let svc = service(&settings, &repo, &root);
    let ctx = Ctx::bridge(Arc::new(Events::default()), false);
    World {
        _d: d,
        root,
        asset,
        settings,
        svc,
        ctx,
    }
}

fn service(settings: &Path, repo: &Path, root: &Path) -> Service {
    let svc = Service::new(settings.to_path_buf()).unwrap();
    svc.save_settings(Settings {
        pipeline: Some(repo.display().to_string()),
        py: Some(python()),
        note_agent: Some("off".into()),
        ..Default::default()
    })
    .unwrap();
    svc.edits.set_worker(vec![
        python(),
        "-u".into(),
        root.join("fake_worker.py").display().to_string(),
    ]);
    svc
}

impl World {
    /// Version n in list_versions once its files are in this state (they are written in the background).
    fn files_of(&self, n: usize, state: &str) -> Value {
        let t = std::time::Instant::now();
        loop {
            let l = self
                .call("list_versions", json!({"asset": self.a()}))
                .unwrap();
            if l[n - 1]["files"]["state"] == state {
                return l[n - 1].clone();
            }
            assert!(
                t.elapsed() < Duration::from_secs(20),
                "Version {n}'s files: {}",
                l[n - 1]["files"]
            );
            std::thread::sleep(Duration::from_millis(20));
        }
    }

    pub(crate) fn call(&self, name: &str, a: Value) -> Result<Value, Refusal> {
        dispatch(name, &a, &self.svc, &self.ctx)
    }
    pub(crate) fn a(&self) -> String {
        self.asset.display().to_string()
    }
    pub(crate) fn open(&self) -> String {
        self.call("open_set", json!({"path": self.root.join("farm")}))
            .unwrap();
        let o = self
            .call(
                "edit_open",
                json!({"asset": self.a(), "from": 1, "by": "Claude Code"}),
            )
            .unwrap();
        o["session"].as_str().unwrap().to_string()
    }
}

#[test]
fn a_session_opens_only_on_a_known_finished_version() {
    let w = world();
    let r = w
        .call("edit_open", json!({"asset": w.a(), "from": 1}))
        .unwrap_err();
    assert!(r.error.contains("open_set"), "{r:?}");
    w.call("open_set", json!({"path": w.root.join("farm")}))
        .unwrap();
    let r = w
        .call("edit_open", json!({"asset": w.a(), "from": 4}))
        .unwrap_err();
    assert_eq!(r.valid, vec!["1"], "{r:?}");
    assert!(
        w.call("edit_open", json!({"asset": w.a(), "from": 1, "colour": 2}))
            .unwrap_err()
            .error
            .contains("unknown argument")
    );
    let o = w
        .call(
            "edit_open",
            json!({"asset": w.a(), "from": 1, "by": "Claude Code"}),
        )
        .unwrap();
    let id = o["session"].as_str().unwrap();
    assert!(id.starts_with("dog-"));
    assert_eq!(o["summary"]["triangles"], 100);
    assert!(
        o["summary"].get("budget").is_none(),
        "an edit has no triangle budget (D41)"
    );
    let dir = w.asset.join("edits").join(id);
    assert!(dir.join("snaps/0/model.glb").is_file());
    assert!(dir.join("session.json").is_file());
    let log: Value =
        serde_json::from_slice(&std::fs::read(dir.join("edit.json")).unwrap()).unwrap();
    assert_eq!(log["calls"][0]["name"], "edit_open");
    assert_eq!(log["by"], "Claude Code");
    let (evs, _) = w.ctx.events.after(0, Duration::ZERO);
    assert!(
        evs.iter()
            .any(|e| e["channel"] == "edit-event" && e["event"]["state"] == "open")
    );
    // a worker that speaks another protocol is refused, and leaves nothing behind
    let bad = world();
    bad.svc.edits.set_worker(vec![
        "/bin/sh".into(),
        "-c".into(),
        "echo '{\"hello\": \"pipeline-edit-worker\", \"protocol\": 9}'; cat".into(),
    ]);
    bad.call("open_set", json!({"path": bad.root.join("farm")}))
        .unwrap();
    let r = bad
        .call("edit_open", json!({"asset": bad.a(), "from": 1}))
        .unwrap_err();
    assert!(r.error.contains("protocol 9"), "{r:?}");
    assert!(!bad.asset.join("edits").exists());
}

#[test]
fn changes_undo_checkpoints_and_refusals() {
    let w = world();
    let id = w.open();
    let s = |extra: Value| {
        let mut a = json!({"session": id});
        a.as_object_mut()
            .unwrap()
            .extend(extra.as_object().unwrap().clone());
        a
    };
    let r = w
        .call(
            "select",
            s(json!({"name": "lower_jaw", "where": {"box": {"min": [0, 0, 0], "max": [1, 1, 1]}}})),
        )
        .unwrap();
    assert_eq!(r["summary"]["triangles"], 102);
    assert_eq!(r["summary"]["changed"], "selected lower_jaw");
    let dir = w.asset.join("edits").join(&id);
    assert!(dir.join("snaps/1/state.json").is_file());
    // an unknown name: 400 with the valid ones, and the worker's half-done change undone
    w.call(
        "bone_add",
        s(json!({"name": "jaw", "head": [0, 0, 0], "tail": [0, 0, 1]})),
    )
    .unwrap();
    let r = w
        .call(
            "keys",
            s(json!({"clip": "Bark", "bone": "jaww", "channel": "rx", "keys": [[0, 0]]})),
        )
        .unwrap_err();
    assert_eq!(
        (r.error.as_str(), r.valid.clone()),
        ("no bone named jaww", vec!["jaw".to_string()])
    );
    let state: Value =
        serde_json::from_slice(&std::fs::read(dir.join("model/state.json")).unwrap()).unwrap();
    assert_eq!(state["triangles"], 102, "the refused call changed nothing");
    // the core's own checks come first: the worker never sees a bad ease
    let r = w
        .call(
            "keys",
            s(json!({"clip": "Bark", "bone": "jaw", "channel": "rx", "keys": [[0, 0, "elastic"]]})),
        )
        .unwrap_err();
    assert!(r.valid.contains(&"spring".to_string()));
    // a command the worker has not built
    let r = w.call("frames", s(json!({"clip": "Bark"}))).unwrap_err();
    assert!(r.error.contains("not built yet"), "{r:?}");
    // look: pictures with a URL the listener serves
    let l = w.call("look", s(json!({"views": ["front"]}))).unwrap();
    let rel = l["pictures"][0]["rel"].as_str().unwrap();
    assert!(
        l["pictures"][0]["url"]
            .as_str()
            .unwrap()
            .starts_with("/api/file?asset=")
    );
    assert_eq!(
        w.svc.read_asset_file(Some(&w.a()), rel).unwrap(),
        b"\x89PNG fake"
    );
    // the app's session row: edit_list and the edit-event give the newest look (D38)
    let listed = w.call("edit_list", json!({})).unwrap();
    assert_eq!(listed[0]["picture"], json!(rel));
    let (evs, _) = w.ctx.events.after(0, Duration::ZERO);
    assert!(evs.iter().any(|e| e["channel"] == "edit-event"
        && e["event"]["state"] == "looked"
        && e["event"]["picture"] == json!(rel)));
    // checkpoint, more changes, rollback
    let c = w.call("checkpoint", s(json!({"tag": "jaw"}))).unwrap();
    assert_eq!(c["tag"], "jaw");
    w.call("clip", s(json!({"name": "Bark", "seconds": 1.6})))
        .unwrap();
    w.call("select", s(json!({"name": "ear", "where": {"piece": 2}})))
        .unwrap();
    let r = w.call("rollback", s(json!({"tag": "nope"}))).unwrap_err();
    assert_eq!(r.valid, vec!["jaw"]);
    let back = w.call("rollback", s(json!({"tag": "jaw"}))).unwrap();
    assert_eq!(back["summary"]["clips"], json!([]));
    assert_eq!(back["changed"], "rolled back to jaw");
    assert_eq!(back["summary"]["selections"], json!(["lower_jaw"]));
    // undo: one change at a time, down to the model as opened, then refused
    let u = w.call("undo", s(json!({}))).unwrap();
    assert_eq!(u["summary"]["joints"], json!([]));
    assert_eq!(u["changed"], "undid the last change");
    let u = w.call("undo", s(json!({}))).unwrap();
    assert_eq!(u["summary"]["triangles"], 100);
    assert!(
        w.call("undo", s(json!({})))
            .unwrap_err()
            .error
            .contains("nothing to undo")
    );
    assert!(
        w.call("rollback", s(json!({"tag": "jaw"}))).is_err(),
        "the checkpoint was undone"
    );
    let snaps: Vec<_> = std::fs::read_dir(dir.join("snaps"))
        .unwrap()
        .flatten()
        .collect();
    assert_eq!(snaps.len(), 1, "only the opened model is left");
    // the log has every call, refusals too
    let log: Value =
        serde_json::from_slice(&std::fs::read(dir.join("edit.json")).unwrap()).unwrap();
    let names: Vec<&str> = log["calls"]
        .as_array()
        .unwrap()
        .iter()
        .map(|c| c["name"].as_str().unwrap())
        .collect();
    assert!(names.contains(&"keys") && names.contains(&"rollback") && names.contains(&"undo"));
    assert!(
        log["calls"]
            .as_array()
            .unwrap()
            .iter()
            .any(|c| c["ok"] == false && c["valid"] == json!(["jaw"]))
    );
    // unknown session
    assert!(
        w.call("undo", json!({"session": "cat-000000"}))
            .unwrap_err()
            .valid
            .contains(&id)
    );
}

#[test]
fn a_crash_or_a_hang_loses_nothing() {
    let w = world();
    let id = w.open();
    w.call(
        "select",
        json!({"session": id, "name": "a", "where": {"piece": 0}}),
    )
    .unwrap();
    let r = w
        .call("cut", json!({"session": id, "gap": 99}))
        .unwrap_err();
    assert!(
        r.error.contains("stopped") && r.error.contains("Traceback: boom"),
        "{r:?}"
    );
    // the next call starts a new worker on the newest snapshot
    let l = w.call("selections", json!({"session": id})).unwrap();
    assert_eq!(l, json!([{"name": "a", "triangles": 12}]));
    let dir = w.asset.join("edits").join(&id);
    assert!(
        std::fs::read_to_string(dir.join("worker.log"))
            .unwrap()
            .contains("Traceback: boom")
    );
    // the app closes and opens again: the session is listed, and goes on where it stopped
    w.svc.close();
    let again = service(&w.settings, &w.root.join("repo"), &w.root);
    let list = dispatch("edit_list", &json!({}), &again, &w.ctx).unwrap();
    assert_eq!(list[0]["session"], id);
    assert_eq!(list[0]["live"], false);
    assert_eq!(list[0]["changes"], 1);
    let l = dispatch("selections", &json!({"session": id}), &again, &w.ctx).unwrap();
    assert_eq!(l[0]["name"], "a");
    assert_eq!(
        dispatch("edit_list", &json!({}), &again, &w.ctx).unwrap()[0]["live"],
        true
    );
    // close: nothing saved, the folder gone
    dispatch("edit_close", &json!({"session": id}), &again, &w.ctx).unwrap();
    assert!(!w.asset.join("edits").exists());
    assert_eq!(versions::next_n(&w.asset), 2);
    assert_eq!(
        dispatch("edit_list", &json!({}), &again, &w.ctx).unwrap(),
        json!([])
    );
}

#[test]
#[ignore = "waits out the worker's 60 s answer time"]
fn a_hang_is_stopped() {
    let w = world();
    let id = w.open();
    let r = w
        .call("cut", json!({"session": id, "gap": 98}))
        .unwrap_err();
    assert!(r.error.contains("did not answer cut"), "{r:?}");
}

/// The choice to keep the inside parts reaches the worker, and its answer comes back; unasked, nothing is said (D61).
#[test]
fn save_passes_on_whether_the_inside_parts_stay() {
    for (args, says) in [
        (json!({}), Value::Null),
        (json!({"inside": true}), json!("kept")),
    ] {
        let w = world();
        let id = w.open();
        w.call(
            "bone_add",
            json!({"session": id, "name": "jaw", "head": [0, 0, 0], "tail": [0, 0, 1]}),
        )
        .unwrap();
        let mut a = json!({"session": id, "why": "x"});
        a.as_object_mut()
            .unwrap()
            .extend(args.as_object().unwrap().clone());
        let v = w.call("edit_save", a).unwrap();
        assert_eq!(v["inside"], says);
        // where a limb can come off is said with them, and only then (D64)
        assert_eq!(
            v["cuts"]["places"],
            if says.is_null() {
                Value::Null
            } else {
                json!(["neck"])
            }
        );
    }
}

#[test]
fn save_makes_the_next_version() {
    let w = world();
    let id = w.open();
    assert!(
        w.call("edit_save", json!({"session": id, "why": "x"}))
            .unwrap_err()
            .error
            .contains("nothing has changed")
    );
    w.call(
        "bone_add",
        json!({"session": id, "name": "jaw", "head": [0, 0, 0], "tail": [0, 0, 1]}),
    )
    .unwrap();
    w.call(
        "clip",
        json!({"session": id, "name": "Bark", "seconds": 1.6, "loop": true}),
    )
    .unwrap();
    w.call("look", json!({"session": id})).unwrap();
    // a make finished meanwhile: it came first, so the edit takes the number after it
    let v2 = w.asset.join("takes/2");
    std::fs::create_dir_all(&v2).unwrap();
    let mut v = versions::read(&w.asset, 1).unwrap().version;
    v.n = 2;
    v.accepted = false;
    versions::write(&w.asset, &v).unwrap();
    let r = w
        .call(
            "edit_save",
            json!({"session": id, "why": "Mouth opens; Bark clip"}),
        )
        .unwrap();
    assert_eq!(r["n"], 3);
    assert_eq!(r["pictures"]["folder"], "takes/3/edit");
    assert_eq!(r["pictures"]["kept"], 1);
    assert_eq!(r["rigged"], true);
    assert_eq!(r["checks"], json!({"ok": 3, "warn": 0, "fail": 0}));
    let e = versions::read(&w.asset, 3).unwrap();
    assert_eq!(e.version.why.kind, WhyKind::Edit);
    assert_eq!(
        (
            e.version.why.text.as_str(),
            e.version.why.by.as_str(),
            e.version.why.from
        ),
        ("Mouth opens; Bark clip", "Claude Code", Some(1))
    );
    assert_eq!(e.version.from, Some(1));
    assert_eq!(e.version.state, VersionState::Done);
    let json: Value =
        serde_json::from_slice(&std::fs::read(w.asset.join("takes/3/version.json")).unwrap())
            .unwrap();
    assert_eq!(
        json["why"],
        json!({"kind": "edit", "text": "Mouth opens; Bark clip", "by": "Claude Code", "from": 1})
    );
    let t = w.asset.join("takes/3");
    for f in [
        "export/dog/master.glb",
        "export/dog/asset.json",
        "dog.glb",
        "settings.json",
        "concept/sheet.png",
        "edit.json",
    ] {
        assert!(t.join(f).is_file(), "{f}");
    }
    assert_eq!(
        std::fs::read_dir(t.join("edit")).unwrap().count(),
        1,
        "every picture the session drew (it drew one)"
    );
    let log: Value = serde_json::from_slice(&std::fs::read(t.join("edit.json")).unwrap()).unwrap();
    let last = log["calls"].as_array().unwrap().last().unwrap().clone();
    assert_eq!(
        (last["name"].clone(), last["answer"]["n"].clone()),
        (json!("edit_save"), json!(3))
    );
    assert_eq!(last["answer"]["pictures"]["folder"], "takes/3/edit");
    // the session is over; the list shows its model; its game files are written by themselves (D52), for every
    // engine; an AI is told that the s&box ones were never tried there (D67)
    assert!(!w.asset.join("edits").exists());
    assert!(w.call("undo", json!({"session": id})).is_err());
    assert!(
        r["files"]
            .as_str()
            .unwrap()
            .contains(crate::service::SBOX_UNTRIED)
    );
    let three = w.files_of(3, "right");
    assert_eq!(three["model"]["rel"], "takes/3/dog.glb");
    assert_eq!(three["files"]["height"], 0.6);
    assert_eq!(three["files"]["note"], Value::Null);
    assert_eq!(three["files"]["problem"], Value::Null);
    for e in ["unreal", "roblox", "sbox"] {
        assert!(
            t.join("export/dog").join(e).join("manifest.json").is_file(),
            "{e}"
        );
    }
    // a rigged version from before s&box took rigs has none for it: said, never a failure, and written when asked for
    std::fs::remove_dir_all(t.join("export/dog/sbox")).unwrap();
    let old = w.files_of(3, "right");
    assert_eq!(old["files"]["note"], crate::height::NO_SBOX_YET);
    let wf = w
        .call("write_files", json!({"asset": w.a(), "n": 3}))
        .unwrap();
    assert_eq!(
        (wf["state"].clone(), wf["note"].clone()),
        (json!("right"), Value::Null)
    );
    assert!(t.join("export/dog/sbox/manifest.json").is_file());
    // settings that leave s&box out are kept to
    std::fs::remove_dir_all(t.join("export/dog/sbox")).unwrap();
    std::fs::write(
        t.join("settings.json"),
        r#"{"exporters": ["unreal", "roblox"]}"#,
    )
    .unwrap();
    assert_eq!(w.files_of(3, "right")["files"]["note"], Value::Null);
    w.call("write_files", json!({"asset": w.a(), "n": 3}))
        .unwrap();
    assert!(!t.join("export/dog/sbox").exists(), "nothing was written");
    let (evs, _) = w.ctx.events.after(0, Duration::ZERO);
    assert!(evs.iter().any(|e| e["channel"] == "edit-event"
        && e["event"]["state"] == "saved"
        && e["event"]["n"] == 3));
    assert!(
        evs.iter()
            .any(|e| e["channel"] == "version-event" && e["event"]["n"] == 3)
    );
    // Version 1 is as it was
    assert_eq!(
        std::fs::read(w.asset.join("takes/1/export/dog/master.glb")).unwrap(),
        glb()
    );
}

#[test]
fn a_master_that_fails_is_not_saved() {
    let w = world();
    let id = w.open();
    for i in 0..460 {
        w.call(
            "select",
            json!({"session": id, "name": format!("s{i}"), "where": {"piece": 0}}),
        )
        .unwrap();
    }
    // 1,020 triangles: over 1,000 (the stand-in check's FAIL) but under the budget
    let r = w
        .call("edit_save", json!({"session": id, "why": "too dense"}))
        .unwrap_err();
    assert!(r.error.contains("[no_dense]"), "{r:?}");
    assert_eq!(versions::next_n(&w.asset), 2);
    assert!(
        !w.asset
            .join("takes")
            .read_dir()
            .unwrap()
            .flatten()
            .any(|e| e.file_name().to_string_lossy().starts_with(".edit"))
    );
    // the session is still open, and undo makes it pass
    for _ in 0..20 {
        w.call("undo", json!({"session": id})).unwrap();
    }
    let r = w
        .call("edit_save", json!({"session": id, "why": "fewer"}))
        .unwrap();
    assert_eq!(r["n"], 2);
    assert_eq!(r["rigged"], false);
    // an edit that is not rigged gets all three engines' files, with no note
    let two = w.files_of(2, "right");
    assert_eq!(two["files"]["note"], Value::Null);
    for e in ["sbox", "unreal", "roblox"] {
        assert!(
            w.asset
                .join("takes/2/export/dog")
                .join(e)
                .join("manifest.json")
                .is_file(),
            "{e}"
        );
    }
}

#[test]
fn files_that_fail_leave_the_version_saved_and_write_files_tries_again() {
    let w = world();
    let flag = w.root.join("repo/stages/export/fail");
    std::fs::write(&flag, "").unwrap();
    let id = w.open();
    w.call(
        "select",
        json!({"session": id, "name": "s", "where": {"piece": 0}}),
    )
    .unwrap();
    let r = w
        .call("edit_save", json!({"session": id, "why": "one selection"}))
        .unwrap();
    assert_eq!(r["n"], 2);
    let two = w.files_of(2, "failed");
    assert_eq!(
        versions::read(&w.asset, 2).unwrap().version.state,
        VersionState::Done
    );
    assert!(
        two["files"]["problem"]
            .as_str()
            .unwrap()
            .contains("the rig has two roots"),
        "{two}"
    );
    assert_eq!(two["files"]["height"], Value::Null);
    let e = w
        .call("write_files", json!({"asset": w.a(), "n": 2}))
        .unwrap_err();
    assert!(e.error.contains("could not be written"), "{e:?}");
    std::fs::remove_file(&flag).unwrap();
    let f = w
        .call("write_files", json!({"asset": w.a(), "n": 2}))
        .unwrap();
    assert_eq!(f["state"], "right");
    // an edit saved before its files were written by themselves (or a version that has none) gets them on write_files
    let v1 = w
        .call("write_files", json!({"asset": w.a(), "n": 1}))
        .unwrap();
    assert_eq!(v1["state"], "right");
    assert!(
        w.asset
            .join("takes/1/export/dog/unreal/manifest.json")
            .is_file()
    );
}

#[test]
fn over_the_kinds_budget_is_not_a_warn() {
    // D41: no triangle budget for an edit; the count is information, never a row of its own
    let w = world();
    std::fs::write(
        w.asset.join("takes/1/settings.json"),
        r#"{"stem": "dog", "faces": 104, "size": 512}"#,
    )
    .unwrap();
    let id = w.open();
    for i in 0..3 {
        w.call(
            "select",
            json!({"session": id, "name": format!("s{i}"), "where": {"piece": 0}}),
        )
        .unwrap();
    }
    let r = w
        .call(
            "edit_save",
            json!({"session": id, "why": "three selections"}),
        )
        .unwrap();
    assert_eq!(r["checks"]["warn"], 0, "{r}");
    assert!(
        r["rows"]
            .as_array()
            .unwrap()
            .iter()
            .all(|r| r["id"] != "budget"),
        "{r}"
    );
    assert_eq!(
        (r["triangles"].as_u64(), r["triangles_from"].as_u64()),
        (Some(106), Some(100))
    );
    // the one row about triangles gives the two counts and no limit
    let tri = r["rows"]
        .as_array()
        .unwrap()
        .iter()
        .find(|r| r["id"] == "triangles")
        .unwrap();
    assert_eq!(tri["status"], "ok");
    let text = tri["text"].as_str().unwrap();
    assert!(
        text.starts_with("106 triangles; 100 when the session opened") && !text.contains("limit"),
        "{text}"
    );
    assert_eq!(budget_of(&json!(null), Some("vehicle")), 2000);
    assert_eq!(budget_of(&json!(null), Some("plant")), 3000);
    assert_eq!(budget_of(&json!(null), None), 1107);
}

#[test]
fn not_while_the_asset_is_being_made() {
    let w = world();
    let repo = w.root.join("repo");
    std::fs::write(
        repo.join("stages/flow.json"),
        r#"{"stem": null, "faces": 1107}"#,
    )
    .unwrap();
    std::fs::write(
        repo.join("bin/make-asset"),
        "#!/bin/sh\nwhile [ $# -gt 0 ]; do [ \"$1\" = --out ] && out=$2; shift; done\nsleep 2; echo dog > \"$out/dog.glb\"\n",
    )
    .unwrap();
    let id = w.open();
    w.call(
        "select",
        json!({"session": id, "name": "a", "where": {"piece": 0}}),
    )
    .unwrap();
    // a make of the same asset, asked the way the app asks (the folder as the caller gives it)
    let made = w.call("make_version", json!({"asset": w.a()})).unwrap();
    assert_eq!(made["n"], 2);
    let r = w
        .call("edit_open", json!({"asset": w.a(), "from": 1}))
        .unwrap_err();
    assert!(
        r.error.contains("being made") && r.error.contains("edit once"),
        "{r:?}"
    );
    let r = w
        .call("edit_save", json!({"session": id, "why": "x"}))
        .unwrap_err();
    assert!(r.error.contains("being made"), "{r:?}");
    assert!(
        w.call("selections", json!({"session": id})).is_ok(),
        "the session stays open"
    );
    let t = std::time::Instant::now();
    while w.call("making", json!({})).unwrap() != Value::Null {
        assert!(
            t.elapsed() < Duration::from_secs(20),
            "the make did not end"
        );
        std::thread::sleep(Duration::from_millis(50));
    }
    // the make took 2; the edit, saved now, takes 3
    assert_eq!(
        w.call("edit_save", json!({"session": id, "why": "after the make"}))
            .unwrap()["n"],
        3
    );
}

/// D39: a session's asset is where its folder is. A set copied with a session left open holds it twice: the commands
/// refuse it naming both, edit_close with `asset` leaves one, and a save goes into the asset that holds the folder.
#[test]
fn a_copied_set_saves_into_the_copy() {
    let w = world();
    let id = w.open();
    w.call(
        "bone_add",
        json!({"session": id, "name": "jaw", "head": [0, 0, 0], "tail": [0, 0, 1]}),
    )
    .unwrap();
    // the app closes with the session open; the set is copied (session.json still names the first asset)
    w.svc.edits.close();
    let copy = w.root.join("farm copy");
    copy_dir(&w.root.join("farm"), &copy).unwrap();
    w.call("open_set", json!({"path": copy})).unwrap();
    let r = w.call("selections", json!({"session": id})).unwrap_err();
    assert!(r.error.contains("in 2 assets"), "{r:?}");
    assert_eq!(r.valid.len(), 2, "{r:?}");
    w.call("edit_close", json!({"session": id, "asset": w.a()}))
        .unwrap();
    assert!(!w.asset.join("edits").exists());
    let listed = w.call("edit_list", json!({})).unwrap();
    assert_eq!(listed[0]["asset"], copy.join("dog").display().to_string());
    let r = w
        .call("edit_save", json!({"session": id, "why": "in the copy"}))
        .unwrap();
    assert_eq!(r["n"], 2);
    assert_eq!(r["asset"], copy.join("dog").display().to_string());
    assert!(copy.join("dog/takes/2/version.json").is_file());
    assert!(
        !w.asset.join("takes/2").exists(),
        "nothing in the first set"
    );
}

/// A session.json that names another asset and an id with `..` in it changes nothing: both come from the folder.
#[test]
fn session_json_is_not_trusted_for_where() {
    let w = world();
    let id = w.open();
    w.call(
        "bone_add",
        json!({"session": id, "name": "jaw", "head": [0, 0, 0], "tail": [0, 0, 1]}),
    )
    .unwrap();
    w.svc.edits.close();
    let elsewhere = w.root.join("elsewhere");
    std::fs::create_dir_all(elsewhere.join("takes")).unwrap();
    let p = w.asset.join("edits").join(&id).join("session.json");
    let mut meta: Value = serde_json::from_slice(&std::fs::read(&p).unwrap()).unwrap();
    meta["asset"] = json!(elsewhere);
    meta["id"] = json!("x/../../../../elsewhere");
    meta["last_look"] = json!("../../settings.json");
    std::fs::write(&p, meta.to_string()).unwrap();
    let r = w
        .call("edit_save", json!({"session": id, "why": "x"}))
        .unwrap();
    assert_eq!(r["n"], 2);
    assert!(w.asset.join("takes/2/version.json").is_file());
    assert_eq!(
        std::fs::read_dir(elsewhere.join("takes")).unwrap().count(),
        0
    );
    assert!(
        !w.asset.join("takes/2/edit").exists(),
        "a picture outside the session is not copied"
    );
}

/// The app stopped after the version was put in place and before the session folder went: the session is not listed
/// again and cannot be saved a second time.
#[test]
fn a_save_cut_short_is_not_saved_twice() {
    let w = world();
    let id = w.open();
    w.call(
        "bone_add",
        json!({"session": id, "name": "jaw", "head": [0, 0, 0], "tail": [0, 0, 1]}),
    )
    .unwrap();
    let dir = w.asset.join("edits").join(&id);
    let keep = w.root.join("kept-session");
    copy_dir(&dir, &keep).unwrap();
    assert_eq!(
        w.call("edit_save", json!({"session": id, "why": "x"}))
            .unwrap()["n"],
        2
    );
    w.svc.edits.close();
    copy_dir(&keep, &dir).unwrap();
    assert_eq!(w.call("edit_list", json!({})).unwrap(), json!([]));
    assert!(!dir.exists());
    copy_dir(&keep, &dir).unwrap();
    let r = w
        .call("edit_save", json!({"session": id, "why": "x"}))
        .unwrap_err();
    assert!(
        r.error.contains("could not be read (or was already saved)"),
        "{r:?}"
    );
    assert_eq!(versions::next_n(&w.asset), 3);
}

/// A long call holds its session: edit_list answers at once (the row marked busy), and edit_close ends the worker.
#[test]
fn list_and_stop_do_not_wait_for_a_long_call() {
    let w = world();
    let id = w.open();
    std::thread::scope(|sc| {
        let long = sc.spawn(|| w.call("cut", json!({"session": id, "gap": 98})));
        std::thread::sleep(Duration::from_millis(600));
        let t = std::time::Instant::now();
        let l = w.call("edit_list", json!({})).unwrap();
        assert_eq!(l[0]["busy"], true, "{l}");
        w.call("edit_close", json!({"session": id})).unwrap();
        assert!(t.elapsed() < Duration::from_secs(10), "{:?}", t.elapsed());
        assert!(long.join().unwrap().is_err());
    });
    assert!(!w.asset.join("edits").exists());
}

#[test]
fn undo_after_a_paint_puts_the_maps_back() {
    let w = world();
    let id = w.open();
    let dir = w.asset.join("edits").join(&id);
    let tex = dir.join("model/tex/baseColor.png");
    let paint = |c: [u8; 3]| {
        w.call(
            "paint",
            json!({"session": id, "select": "legs", "colour": c}),
        )
        .unwrap()
    };
    paint([24, 24, 28]);
    assert_eq!(std::fs::read_to_string(&tex).unwrap(), "[24, 24, 28]");
    paint([200, 10, 10]);
    assert_eq!(std::fs::read_to_string(&tex).unwrap(), "[200, 10, 10]");
    w.call("undo", json!({"session": id})).unwrap();
    assert_eq!(
        std::fs::read_to_string(&tex).unwrap(),
        "[24, 24, 28]",
        "undo puts the first paint's map back"
    );
    w.call("undo", json!({"session": id})).unwrap();
    assert!(
        !tex.exists(),
        "undo past the first paint gives the opened maps"
    );
    let state: Value =
        serde_json::from_slice(&std::fs::read(dir.join("model/state.json")).unwrap()).unwrap();
    assert!(state.get("maps_changed").is_none());
}
