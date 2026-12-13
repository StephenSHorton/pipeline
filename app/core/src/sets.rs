//! Sets (docs/decisions.md D18): an asset's parent folder is its set. `<set>/set.json` holds the set's name and
//! its style brief, plain text that every drawing in the set will be made from (no palettes, no colours).
use crate::state::{looks_like_asset, merged_settings, stem_of};
use crate::versions::{self, VersionState};
use serde::{Deserialize, Serialize};
use std::path::Path;

#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
pub struct SetJson {
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub brief: String,
}

/// One piece of a set, for the lineup.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Piece {
    pub name: String,
    pub path: String,
    pub stem: String,
    /// The newest accepted version, if any.
    pub accepted: Option<u32>,
    /// The accepted version's model, relative to the piece's folder (`takes/3/hen.glb`), when the file is there.
    pub accepted_model: Option<String>,
    /// The newest version and its state.
    pub latest: Option<u32>,
    pub latest_state: Option<VersionState>,
    /// While this piece is being made: the step running now ("bake"), else null.
    pub making_step: Option<String>,
    pub making: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct SetView {
    pub name: String,
    pub path: String,
    pub brief: String,
    pub pieces: Vec<Piece>,
}

fn folder_name(p: &Path) -> String {
    p.file_name()
        .map(|n| n.to_string_lossy().into_owned())
        .unwrap_or_default()
}

pub fn read_set_json(set: &Path) -> SetJson {
    let mut j: SetJson = std::fs::read_to_string(set.join("set.json"))
        .ok()
        .and_then(|t| serde_json::from_str(&t).ok())
        .unwrap_or_default();
    if j.name.trim().is_empty() {
        j.name = folder_name(set);
    }
    j
}

/// Save the brief (text only), keeping the set's name.
pub fn set_brief(set: &Path, text: &str) -> crate::Result<SetJson> {
    if !set.is_dir() {
        return Err(format!("no such set folder: {}", set.display()));
    }
    let mut j = read_set_json(set);
    j.brief = text.trim().to_string();
    versions::write_json(&set.join("set.json"), &j)?;
    Ok(j)
}

/// The set and its pieces: every asset folder in it (settings.json, shape.glb or takes/), by name. `making` is the
/// asset being made now and its current step.
pub fn list_set(
    set: &Path,
    flow_json: Option<&Path>,
    making: Option<(&Path, Option<&str>)>,
) -> crate::Result<SetView> {
    if !set.is_dir() {
        return Err(format!("no such set folder: {}", set.display()));
    }
    let j = read_set_json(set);
    let mut dirs: Vec<_> = std::fs::read_dir(set)
        .map_err(|e| format!("{}: {e}", set.display()))?
        .flatten()
        .map(|e| e.path())
        .filter(|p| p.is_dir() && (looks_like_asset(p) || p.join("takes").is_dir()))
        .collect();
    dirs.sort();
    let pieces = dirs
        .iter()
        .map(|p| {
            let all = versions::list(p);
            let acc = all.iter().rev().find(|e| e.version.accepted);
            let stem = match acc {
                Some(e) => {
                    let (s, _, _) = crate::state::merged_settings_from(
                        &versions::settings_file(p, e),
                        flow_json,
                    );
                    stem_of(p, &s)
                }
                None => stem_of(p, &merged_settings(p, flow_json).0),
            };
            let model = acc
                .map(|e| format!("{}/{stem}.glb", e.dir))
                .filter(|m| p.join(m).is_file());
            let mk = making.filter(|(a, _)| *a == p.as_path());
            Piece {
                name: folder_name(p),
                path: p.display().to_string(),
                accepted: acc.map(|e| e.version.n),
                accepted_model: model,
                latest: all.last().map(|e| e.version.n),
                latest_state: all.last().map(|e| e.version.state),
                making_step: mk.and_then(|(_, s)| s.map(str::to_string)),
                making: mk.is_some(),
                stem,
            }
        })
        .collect();
    Ok(SetView {
        name: j.name,
        path: set.display().to_string(),
        brief: j.brief,
        pieces,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::versions::{Version, Why, WhyKind};

    fn version(a: &Path, n: u32, accepted: bool, state: VersionState) {
        std::fs::create_dir_all(versions::dir_of(a, n)).unwrap();
        versions::write(
            a,
            &Version {
                n,
                made: None,
                state,
                why: Why {
                    kind: WhyKind::First,
                    text: "x".into(),
                    by: "you".into(),
                },
                note: None,
                pins: vec![],
                settings_change: vec![],
                accepted,
                checks: None,
                engine_files_at: None,
                message: None,
                agent: None,
                from: None,
                started: None,
            },
        )
        .unwrap();
    }

    #[test]
    fn brief_and_lineup() {
        let d = tempfile::tempdir().unwrap();
        let set = d.path().join("harbour");
        let hen = set.join("hen");
        let crate_ = set.join("crate");
        std::fs::create_dir_all(&hen).unwrap();
        std::fs::write(hen.join("settings.json"), br#"{"stem":"hen"}"#).unwrap();
        std::fs::create_dir_all(&crate_).unwrap();
        std::fs::write(crate_.join("shape.glb"), b"x").unwrap();
        std::fs::create_dir_all(set.join("notes")).unwrap();
        version(&hen, 1, true, VersionState::Done);
        version(&hen, 2, false, VersionState::Running);
        std::fs::write(hen.join("takes/1/hen.glb"), b"x").unwrap();

        assert_eq!(read_set_json(&set).brief, "");
        let j = set_brief(&set, "  1930s harbour town, chipped green-black paint \n").unwrap();
        assert_eq!(j.name, "harbour");
        assert_eq!(
            read_set_json(&set).brief,
            "1930s harbour town, chipped green-black paint"
        );
        assert!(set_brief(&d.path().join("nope"), "x").is_err());

        let v = list_set(&set, None, Some((&hen, Some("bake")))).unwrap();
        assert_eq!(v.brief, "1930s harbour town, chipped green-black paint");
        let names: Vec<_> = v.pieces.iter().map(|p| p.name.as_str()).collect();
        assert_eq!(names, ["crate", "hen"]);
        let h = &v.pieces[1];
        assert_eq!((h.accepted, h.latest), (Some(1), Some(2)));
        assert_eq!(h.accepted_model.as_deref(), Some("takes/1/hen.glb"));
        assert_eq!(h.latest_state, Some(VersionState::Running));
        assert!(h.making && h.making_step.as_deref() == Some("bake"));
        assert_eq!((v.pieces[0].accepted, v.pieces[0].making), (None, false));
    }
}
