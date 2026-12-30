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
        "place": null, "bones": [], "numbers": {"stretch": {"before": 1.7, "now": null}}, "text": "It folds here",
        "replies": [{"who": "agent", "by": "Claude Code", "text": "Yes", "made": "2026-12-30T16:06:00"}], "done": false,
        "problem": null, "round": 1});
    let m: Mark = serde_json::from_value(mark.clone()).unwrap();
    assert_eq!(serde_json::to_value(m).unwrap(), mark);
    let side = json!({"heat": "1-now.0.heat", "why": null, "triangles": 1106, "seconds": 1.0, "missing": {"folded": "it has no skin"},
        "kinds": {"stretch": {"curve": [0.0, 2.5], "mean": 1.25, "peak": 2.5, "peak_at": 0.5, "most": 0.4, "worst": [
            {"value": 0.4, "at": 0.5, "spot": {"at": [0.0, 1.0, 0.0], "r": 0.1}, "bones": ["chest"], "place": "chest, top"}]}}});
    let all = json!({"item": 1, "state": "ready", "why": null, "size": 0.73, "per": "height", "moved_by": null,
        "clips": [{"clip": "Walk", "moments": 2, "before": null, "now": side}]});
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
