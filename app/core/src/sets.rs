//! Sets (docs/decisions.md D18): an asset's parent folder is its set. `<set>/set.json` holds the set's name and
//! its style brief, plain text that every drawing in the set will be made from (no palettes, no colours).
use crate::height::HeightView;
use crate::state::{self, ShownModel, looks_like_asset, merged_settings, stem_of};
use crate::versions::{self, VersionState};
use serde::{Deserialize, Serialize};
use std::path::{Path, PathBuf};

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
    /// The piece's asset folder.
    pub asset: String,
    pub name: String,
    pub stem: String,
    /// The newest accepted version, if any.
    pub accepted: Option<u32>,
    /// The accepted version's model, relative to the piece's folder (`takes/3/hen.glb`), when the file is there.
    pub accepted_model: Option<String>,
    /// The newest version and its state.
    pub latest: Option<u32>,
    /// The newest version's state.
    pub state: Option<VersionState>,
    /// While this piece is being made: the step running now ("bake"), else null.
    pub making_step: Option<String>,
    pub making: bool,
    /// Every version waiting for an agent to read its note, oldest first (not only the newest).
    pub waiting: Vec<u32>,
    /// The newest finished version that is newer than the accepted one and not accepted, if any: the one to judge,
    /// even under newer failed or stopped versions. Going back is a judgement too: a version made by it is never the
    /// one to judge, and neither is anything older than it.
    pub to_judge: Option<u32>,
    /// The newest version whose drawings wait for the person to pick one (D74), also under newer ones: only a pick or a Stop
    /// ends the wait. How many there are is filled in by the service.
    pub to_pick: Option<ToPick>,
    /// The newest version, when it failed or the app closed during it. Filled in by the service. One the person stopped
    /// is not here.
    pub failed: Option<Failed>,
    /// Its real height, shared by all its versions (D31). Filled in by the service.
    pub height: HeightView,
    /// The model this piece's picture shows: what there is to judge, else what stands in the set.
    pub picture: Option<Picture>,
}

/// The version a piece's picture is of, and its model.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Picture {
    pub n: u32,
    #[serde(flatten)]
    pub model: ShownModel,
}

/// A version whose drawings wait for a pick, and how many there are to pick from.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct ToPick {
    pub n: u32,
    pub drawings: usize,
}

/// A newest version that did not finish, for "Needs you".
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Failed {
    pub n: u32,
    /// What happened, in one plain sentence (trouble.rs).
    pub say: String,
    /// It did not fail: the app closed while it was being made.
    pub closed: bool,
}

/// `read_set`: the set's name, folder and brief.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct SetView {
    pub name: String,
    pub path: String,
    pub brief: String,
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

// ---- the sets this app knows, and making one (D30) ----

/// What the app calls the folder new sets go in: in the person's home folder.
pub const HOME_FOLDER: &str = "Pipeline sets";
/// The first set's name, and any set made with no name given.
pub const FIRST_SET: &str = "My set";
/// The sets opened before, newest first, beside the app settings.
pub const FILE: &str = "sets.json";

#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
struct Known {
    #[serde(default)]
    sets: Vec<String>,
}

/// One set the app knows (`list_sets`).
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct KnownSet {
    pub name: String,
    pub path: String,
}

/// `open_set`: the set, and the piece picked when the folder given was an asset inside it.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct OpenedSet {
    pub name: String,
    pub path: String,
    pub brief: String,
    pub asset: Option<String>,
}

/// `last_place`: what was open last and is still there. Both null: nothing is open.
#[derive(Debug, Clone, Default, PartialEq, Serialize)]
pub struct LastPlace {
    pub asset: Option<String>,
    pub set: Option<String>,
}

pub fn is_asset(p: &Path) -> bool {
    p.is_dir() && (looks_like_asset(p) || p.join("takes").is_dir())
}

/// A folder is a set when it has a set.json or holds an asset.
pub fn is_set(p: &Path) -> bool {
    p.join("set.json").is_file() || holds_assets(p)
}

fn holds_assets(p: &Path) -> bool {
    std::fs::read_dir(p)
        .into_iter()
        .flatten()
        .flatten()
        .any(|e| is_asset(&e.path()))
}

fn known_file(settings_path: &Path) -> PathBuf {
    settings_path.parent().unwrap_or(Path::new(".")).join(FILE)
}

/// The folders opened before, newest first. The list is a convenience: one that cannot be read is an empty one.
pub fn known(settings_path: &Path) -> Vec<PathBuf> {
    std::fs::read_to_string(known_file(settings_path))
        .ok()
        .and_then(|t| serde_json::from_str::<Known>(&t).ok())
        .unwrap_or_default()
        .sets
        .into_iter()
        .map(PathBuf::from)
        .collect()
}

/// Put a set first in the known list.
pub fn remember(settings_path: &Path, set: &Path) -> crate::Result<()> {
    let mut all = known(settings_path);
    if all.first().is_some_and(|p| p == set) {
        return Ok(());
    }
    all.retain(|p| p != set);
    all.insert(0, set.to_path_buf());
    let file = known_file(settings_path);
    if let Some(d) = file.parent() {
        std::fs::create_dir_all(d).map_err(|e| format!("{}: {e}", d.display()))?;
    }
    let sets = all.iter().map(|p| p.display().to_string()).collect();
    versions::write_json(&file, &Known { sets })
}

/// Make a new, empty set in `home` (made too when missing). A folder already there is never touched: the next free
/// name is taken ("My set 2"). Returns the set's folder.
pub fn create(home: &Path, name: &str) -> crate::Result<PathBuf> {
    // a folder name: no separators (":" is one in Finder), not hidden
    let clean: String = name
        .chars()
        .map(|c| {
            if c == '/' || c == ':' || c.is_control() {
                ' '
            } else {
                c
            }
        })
        .collect();
    let clean = clean.split_whitespace().collect::<Vec<_>>().join(" ");
    let clean = clean.trim_start_matches(['.', ' ']);
    let base = if clean.is_empty() { FIRST_SET } else { clean };
    let no = |p: &Path, e: std::io::Error| {
        format!("Pipeline could not make the folder {}: {e}", p.display())
    };
    std::fs::create_dir_all(home).map_err(|e| no(home, e))?;
    for i in 1.. {
        let name = if i == 1 {
            base.to_string()
        } else {
            format!("{base} {i}")
        };
        let p = home.join(&name);
        // create_dir, not create_dir_all: an existing folder or file is never written into
        match std::fs::create_dir(&p) {
            Ok(()) => {
                let j = SetJson {
                    name,
                    brief: String::new(),
                };
                if let Err(e) = versions::write_json(&p.join("set.json"), &j) {
                    remove_if_unused(&p);
                    return Err(e);
                }
                return Ok(p.canonicalize().unwrap_or(p));
            }
            Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => {}
            Err(e) => return Err(no(&p, e)),
        }
    }
    unreachable!()
}

/// A set with nothing in it but its own set.json (and hidden files Finder leaves).
pub fn unused(set: &Path) -> bool {
    set.join("set.json").is_file()
        && std::fs::read_dir(set).is_ok_and(|d| {
            d.flatten().all(|e| {
                let n = e.file_name();
                n == "set.json" || n.to_string_lossy().starts_with('.')
            })
        })
}

/// Take away a set this app has just made and put nothing in.
pub fn remove_if_unused(set: &Path) {
    let _ = std::fs::read_dir(set).map(|d| {
        if d.flatten().all(|e| e.file_name() == "set.json") {
            let _ = std::fs::remove_file(set.join("set.json"));
            let _ = std::fs::remove_dir(set);
        }
    });
}

/// The set and its pieces: every asset folder in it (settings.json, shape.glb or takes/), by name. `making` is the
/// asset being made now and its current step.
pub fn list_set(
    set: &Path,
    flow_json: Option<&Path>,
    making: Option<(&Path, Option<&str>)>,
) -> crate::Result<Vec<Piece>> {
    if !set.is_dir() {
        return Err(format!("no such set folder: {}", set.display()));
    }
    let mut dirs: Vec<_> = std::fs::read_dir(set)
        .map_err(|e| format!("{}: {e}", set.display()))?
        .flatten()
        .map(|e| e.path())
        .filter(|p| is_asset(p))
        .collect();
    dirs.sort();
    Ok(dirs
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
            let accepted = acc.map(|e| e.version.n);
            let waiting = all
                .iter()
                // one with no message was left by an app that closed while its agent read: list_versions reads
                // it as stopped, so it is not waiting (the one being made now is in `making`)
                .filter(|e| {
                    e.version.state == VersionState::WaitingForAgent && e.version.message.is_some()
                })
                .map(|e| e.version.n)
                .collect();
            let to_judge = all
                .iter()
                .rev()
                .filter(|e| e.version.state == VersionState::Done)
                .take_while(|e| !e.version.accepted && e.version.went_back_to.is_none())
                .map(|e| e.version.n)
                .next();
            let to_pick = all
                .iter()
                .rev()
                .find(|e| e.version.state == VersionState::WaitingForPick)
                .map(|e| ToPick {
                    n: e.version.n,
                    drawings: 0,
                });
            // the one to judge, the accepted one, the newest finished one, else the newest that got as far as a model
            let mut shown: Vec<&versions::VersionEntry> = vec![];
            shown.extend(all.iter().find(|e| Some(e.version.n) == to_judge));
            shown.extend(acc);
            let ended = |want: fn(VersionState) -> bool| {
                all.iter().rev().filter(move |e| want(e.version.state))
            };
            shown.extend(ended(|s| s == VersionState::Done));
            shown.extend(ended(|s| {
                matches!(s, VersionState::Failed | VersionState::Stopped)
            }));
            let picture = shown.into_iter().find_map(|e| {
                let model =
                    state::shown_model(p, &e.dir, &versions::settings_file(p, e), flow_json)?;
                Some(Picture {
                    n: e.version.n,
                    model,
                })
            });
            Piece {
                asset: p.display().to_string(),
                name: folder_name(p),
                accepted,
                accepted_model: model,
                latest: all.last().map(|e| e.version.n),
                state: all.last().map(|e| e.version.state),
                making_step: mk.and_then(|(_, s)| s.map(str::to_string)),
                making: mk.is_some(),
                stem,
                waiting,
                to_judge,
                to_pick,
                failed: None,
                height: HeightView::default(),
                picture,
            }
        })
        .collect())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::versions::{Version, Why, WhyKind};

    fn version(a: &Path, n: u32, accepted: bool, state: VersionState) {
        version_msg(a, n, accepted, state, Some("x"));
    }

    fn version_msg(a: &Path, n: u32, accepted: bool, state: VersionState, message: Option<&str>) {
        std::fs::create_dir_all(versions::dir_of(a, n)).unwrap();
        versions::write(
            a,
            &Version {
                n,
                made: None,
                state,
                why: Why {
                    kind: WhyKind::First,
                    from: None,
                    text: "x".into(),
                    by: "you".into(),
                },
                note: None,
                pins: vec![],
                settings_change: vec![],
                accepted,
                checks: None,
                engine_files_at: None,
                message: message.map(str::to_string),
                agent: None,
                from: None,
                started: None,
                went_back_to: None,
                drawings: None,
            },
        )
        .unwrap();
    }

    #[test]
    fn a_new_set_never_touches_what_is_there() {
        let d = tempfile::tempdir().unwrap();
        let home = d.path().join("Pipeline sets");
        let one = create(&home, FIRST_SET).unwrap();
        assert!(one.ends_with("Pipeline sets/My set"));
        assert!(unused(&one) && is_set(&one));
        std::fs::write(
            one.join("set.json"),
            r#"{"name": "farm", "brief": "chalky"}"#,
        )
        .unwrap();
        std::fs::write(home.join("My set 2"), "a file of his own").unwrap();
        let three = create(&home, FIRST_SET).unwrap();
        assert!(three.ends_with("My set 3"));
        assert_eq!(read_set_json(&three).name, "My set 3");
        assert_eq!(read_set_json(&one).brief, "chalky");
        assert_eq!(
            std::fs::read_to_string(home.join("My set 2")).unwrap(),
            "a file of his own"
        );
        // a name cannot climb out, hide, or be empty
        assert!(
            create(&home, "../a/b: c")
                .unwrap()
                .ends_with("Pipeline sets/a b c")
        );
        assert!(create(&home, " / ").unwrap().ends_with("My set 4"));
        // only a set with nothing in it is taken away
        remove_if_unused(&three);
        assert!(!three.exists());
        std::fs::create_dir(one.join("hen")).unwrap();
        remove_if_unused(&one);
        assert!(one.join("set.json").is_file() && !unused(&one));
    }

    #[test]
    fn known_sets_newest_first() {
        let d = tempfile::tempdir().unwrap();
        let f = d.path().join("cfg/settings.json");
        assert!(known(&f).is_empty());
        for s in ["/a", "/b", "/a"] {
            remember(&f, Path::new(s)).unwrap();
        }
        assert_eq!(known(&f), [PathBuf::from("/a"), PathBuf::from("/b")]);
        std::fs::write(f.with_file_name(FILE), "{nope").unwrap();
        assert!(known(&f).is_empty());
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

        let pieces = list_set(&set, None, Some((&hen, Some("bake")))).unwrap();
        let names: Vec<_> = pieces.iter().map(|p| p.name.as_str()).collect();
        assert_eq!(names, ["crate", "hen"]);
        let h = &pieces[1];
        assert!(h.asset.ends_with("harbour/hen"));
        assert_eq!((h.accepted, h.latest), (Some(1), Some(2)));
        assert_eq!(h.accepted_model.as_deref(), Some("takes/1/hen.glb"));
        assert_eq!(h.state, Some(VersionState::Running));
        assert!(h.making && h.making_step.as_deref() == Some("bake"));
        assert_eq!((pieces[0].accepted, pieces[0].making), (None, false));
        assert_eq!((h.waiting.clone(), h.to_judge), (vec![], None));
    }

    #[test]
    fn needs_reach_past_the_newest_version() {
        let d = tempfile::tempdir().unwrap();
        let set = d.path().join("s");
        let hen = set.join("hen");
        std::fs::create_dir_all(&hen).unwrap();
        std::fs::write(hen.join("settings.json"), br#"{"stem":"hen"}"#).unwrap();
        version(&hen, 1, true, VersionState::Done);
        version(&hen, 2, false, VersionState::Done);
        version(&hen, 3, false, VersionState::Done);
        version(&hen, 4, false, VersionState::WaitingForAgent);
        version(&hen, 5, false, VersionState::WaitingForAgent);
        version(&hen, 6, false, VersionState::Failed);
        // left by an app that closed while its agent read (no message): stopped, not waiting
        version_msg(&hen, 7, false, VersionState::WaitingForAgent, None);
        version(&hen, 8, false, VersionState::Failed);
        let h = &list_set(&set, None, None).unwrap()[0];
        assert_eq!(h.state, Some(VersionState::Failed));
        assert_eq!(h.waiting, vec![4, 5]);
        assert_eq!(h.to_judge, Some(3));
        // Nothing newer than the accepted version is finished: nothing to judge.
        version(&hen, 9, true, VersionState::Done);
        let h = &list_set(&set, None, None).unwrap()[0];
        assert_eq!(h.to_judge, None);
    }

    #[test]
    fn a_piece_is_pictured_by_what_there_is_to_judge() {
        let d = tempfile::tempdir().unwrap();
        let set = d.path().join("s");
        let hen = set.join("hen");
        std::fs::create_dir_all(&hen).unwrap();
        std::fs::write(hen.join("settings.json"), br#"{"stem":"hen"}"#).unwrap();
        let of = || list_set(&set, None, None).unwrap()[0].picture.clone();
        let glb = |n: u32| {
            let f = hen.join(format!("takes/{n}/hen.glb"));
            std::fs::write(f, crate::glb::test_glb(3, 9, 16)).unwrap();
        };
        // a failed one that got as far as a model, when there is nothing better
        version(&hen, 1, false, VersionState::Failed);
        assert_eq!(of(), None);
        glb(1);
        assert_eq!(of().unwrap().n, 1);
        version(&hen, 2, true, VersionState::Done);
        glb(2);
        version(&hen, 3, false, VersionState::Done);
        glb(3);
        version(&hen, 4, false, VersionState::Failed);
        glb(4);
        let p = of().unwrap();
        assert_eq!((p.n, p.model.rel.as_str()), (3, "takes/3/hen.glb"));
        version(&hen, 5, false, VersionState::Running);
        version(&hen, 6, true, VersionState::Done);
        glb(6);
        assert_eq!(of().unwrap().n, 6);
    }

    #[test]
    fn going_back_leaves_nothing_to_judge() {
        let d = tempfile::tempdir().unwrap();
        let set = d.path().join("s");
        let hen = set.join("hen");
        version(&hen, 1, false, VersionState::Done);
        version(&hen, 2, false, VersionState::Done);
        let to_judge = || list_set(&set, None, None).unwrap()[0].to_judge;
        assert_eq!(to_judge(), Some(2));
        // Stephen went back from Version 2 to Version 1: he chose it himself, and he is done with Version 2
        version(&hen, 3, false, VersionState::Done);
        let mut v = versions::read(&hen, 3).unwrap().version;
        v.went_back_to = Some(1);
        versions::write(&hen, &v).unwrap();
        assert_eq!(to_judge(), None);
        // a make after that is his to judge again
        version(&hen, 4, false, VersionState::Done);
        assert_eq!(to_judge(), Some(4));
    }
}
