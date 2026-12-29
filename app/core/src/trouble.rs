//! What to say about a version that did not finish, and what Try again does about it (docs/decisions.md D30, change 5).
//! Worked out from what the version's folder already holds (version.json's message, run.log), so versions made before
//! this read the same way. The tool's own words are never the sentence: they are the details.
//!
//! The same settings and the same seed draw and build the same thing, and make-asset reuses a finished drawing and mesh.
//! So a make that failed on what it drew, built or cut fails the same way when simply made again: Try again then takes a
//! new seed, which is a new drawing and a new 3D shape. Where nothing can change by itself (a dropped model, or a cut of
//! a drawing an earlier version finished with) there is no Try again, and the hint says what can help. A missing end, a
//! part missing (a wheel the drawings have, D34) or a big hole is in the mesh itself: there Try again keeps the drawing and builds only the 3D shape again, with a new
//! `shape_seed` (from one dog's same four drawings, 7 of 8 new starts came out whole), also when a finished version had
//! the same mesh. A flat card and a sheet through the middle still get a new drawing: the same build failed on one sheet
//! and not on another (docs/generator.md section 2), and nothing has measured new starts from one drawing for those.
use crate::agent::AgentConfig;
use crate::versions::{Version, VersionState};
use serde::Serialize;
use std::path::Path;

/// What Try again does.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Again {
    /// A new version with a new seed: a new drawing and a new 3D shape.
    Drawing,
    /// A new version with a new `shape_seed` and the same seed: the same drawing, a new 3D shape.
    Shape,
    /// A new version with the same settings: what went wrong was not in them.
    Same,
    /// A new version from the same note, read again.
    Note,
    /// This version, which never started, has its note read now.
    Read,
}

#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Trouble {
    /// One plain sentence: what happened.
    pub say: String,
    /// What can be done about it, when there is something to add.
    pub hint: Option<String>,
    /// Null: pressing it again could not help, so there is no button.
    pub again: Option<Again>,
    /// The note reader is Claude Code and it is not on this Mac.
    pub get_claude: bool,
    /// The tools' own words.
    pub details: Option<String>,
}

pub const CLOSED: &str = "The app closed while this version was being made";
pub const STOPPED: &str = "Stopped";
/// Where Claude Code is got from.
pub const CLAUDE_CODE: &str = "https://claude.com/claude-code";

/// Who reads notes, as it stands now.
#[derive(Debug, Clone, PartialEq)]
pub enum Reader {
    Here(AgentConfig),
    /// Nothing was set and no Claude Code was found.
    NoClaude,
    /// Turned off in the settings.
    Off,
}

/// What the version was made from, for the rules above.
#[derive(Debug, Clone, Copy, Default)]
pub struct Made {
    /// It has a generator (else the model was dropped in).
    pub generated: bool,
    /// It draws the views first.
    pub draws: bool,
    /// The version it was made from finished.
    pub from_finished: Option<u32>,
    /// Its drawing is there already.
    pub has_drawing: bool,
    /// It draws several to pick from, and none was picked yet (D74): Try again draws. True inside when some that were asked
    /// for never came out.
    pub drawing: Option<bool>,
    /// It was built from this one of its drawings: Try again builds it again, and the others are still there.
    pub picked: Option<u32>,
}

fn step_words(step: Option<&str>) -> &'static str {
    match step {
        Some("concept") => "drawing it",
        Some("generate") => "building it in 3D",
        Some("source" | "unspill" | "delight" | "match" | "parts") => "tidying the 3D shape",
        Some("reduce") => "simplifying the 3D shape",
        Some("unwrap") => "getting the 3D shape ready for painting",
        Some("bake" | "inspect") => "painting the model",
        Some("master" | "sbox" | "unreal" | "roblox" | "verify") => "saving the game files",
        _ => "starting this version",
    }
}

/// A tool, or the Mac itself, said there is no room left.
pub fn disk_full(said: &str) -> bool {
    ["No space left on device", "os error 28"]
        .iter()
        .any(|s| said.contains(s))
}

/// A press that could not start because of the disk, in plain words; anything else as it is.
pub fn in_words(e: String) -> String {
    if disk_full(&e) {
        return "This Mac is out of disk space. Free some up, then try again.".into();
    }
    if !["(os error 13)", "(os error 30)", "(os error 1)"]
        .iter()
        .any(|s| e.ends_with(s))
    {
        return e;
    }
    let p = Path::new(e.split(": ").next().unwrap_or_default());
    if !p.is_absolute() {
        return e;
    }
    if p.exists() {
        return format!("Pipeline is not allowed to open {}", p.display());
    }
    let there = p.ancestors().find(|a| a.is_dir()).unwrap_or(p);
    format!("Pipeline is not allowed to write in {}", there.display())
}

/// The message without the checker's mark, then the last lines of the log that say something.
fn details(message: &str, log: Option<&str>) -> Option<String> {
    let said = message.trim().trim_start_matches("FAIL").trim();
    let mut out: Vec<String> = vec![];
    if !said.is_empty() && said != STOPPED {
        out.push(said.to_string());
    }
    let lines: Vec<&str> = log
        .unwrap_or("")
        .lines()
        .map(str::trim_end)
        .filter(|l| !l.trim().is_empty() && !l.starts_with("@progress"))
        .collect();
    let tail = &lines[lines.len().saturating_sub(12)..];
    if !tail.is_empty() {
        out.push(format!("The end of its log:\n{}", tail.join("\n")));
    }
    (!out.is_empty()).then(|| out.join("\n\n"))
}

/// A build's log says its 3D shape could not be used, or could not be cut or painted: the same random start would build the
/// same one. A full disk is not the shape's fault.
pub fn broken_shape(log: &str) -> bool {
    let built = log
        .lines()
        .rev()
        .find_map(crate::flow::step_from_line)
        .is_some_and(|s| s != "concept" && s != "generate");
    built
        && !disk_full(log)
        && log.lines().map(str::trim).any(|l| {
            l.starts_with("step failed (1)") || (l.starts_with("FAIL") && !l.contains("(reused from "))
        })
}

/// A version that failed, stopped or waits for a reader. None: nothing is wrong. `log`: its run.log, when its run
/// started.
pub fn of(v: &Version, log: Option<&str>, made: Made, reader: &Reader) -> Option<Trouble> {
    let msg = v.message.as_deref().unwrap_or("").trim();
    let note = v.note.as_deref().is_some_and(|n| !n.trim().is_empty());
    // the note was never turned into settings: it has to be read again, not only made again
    let unread = note && log.is_none() && v.settings_change.iter().all(|c| c.path == "size");
    let retry = if unread { Again::Note } else { Again::Same };
    let t = |say: String, hint: &str, again: Option<Again>| Trouble {
        say,
        hint: (!hint.is_empty()).then(|| hint.to_string()),
        again,
        get_claude: false,
        details: details(msg, log),
    };
    match v.state {
        VersionState::Running | VersionState::Done | VersionState::WaitingForPick => None,
        VersionState::WaitingForAgent => Some(match reader {
            _ if msg.is_empty() => return None, // it is being read now
            Reader::NoClaude => Trouble {
                get_claude: true,
                details: None,
                ..t(
                    "Notes need Claude Code, which is not on this Mac.".into(),
                    "Install it, then try again. Your note is kept.",
                    Some(Again::Read),
                )
            },
            Reader::Off => Trouble {
                details: None,
                ..t(
                    "Notes are turned off in the app's settings file.".into(),
                    "Take out note_agent there, then try again. Your note is kept.",
                    Some(Again::Read),
                )
            },
            Reader::Here(a) if msg.contains(&format!("{} was not found", a.name)) => t(
                format!("{} could not be found to read your note.", a.name),
                "Your note is kept. Try again once it is there.",
                Some(Again::Read),
            ),
            Reader::Here(a) => Trouble {
                details: None,
                ..t(
                    "Your note has not been read yet.".into(),
                    &format!("{} is here now: Try again has it read your note.", a.name),
                    Some(Again::Read),
                )
            },
        }),
        VersionState::Stopped => {
            let say = if msg == CLOSED {
                "The app closed before this version was finished."
            } else {
                "This version was stopped."
            };
            let hint = match (unread, made.has_drawing) {
                _ if made.drawing == Some(true) => "Start again draws the ones that are missing.",
                _ if made.drawing == Some(false) => "Start again draws 4 more.",
                _ if made.picked.is_some() => "Start again builds the same drawing.",
                (true, _) => "Start again has your note read again.",
                (_, true) => "Start again keeps the drawing it already made.",
                _ => "",
            };
            Some(Trouble {
                details: None,
                ..t(say.into(), hint, Some(retry))
            })
        }
        VersionState::Failed => Some(failed(v, msg, log, made, unread, retry, &t)),
    }
}

fn failed(
    v: &Version,
    msg: &str,
    log: Option<&str>,
    made: Made,
    unread: bool,
    retry: Again,
    t: &dyn Fn(String, &str, Option<Again>) -> Trouble,
) -> Trouble {
    let body = log.unwrap_or("");
    let has = |s: &str| msg.contains(s);
    let step = body.lines().rev().find_map(crate::flow::step_from_line);

    // ---- before the run: the note's reader, the models ----
    if has("Accept the model licences first")
        || has("Download the models in Settings first")
        || has("Pipeline is checking ")
    {
        return t(
            "The models it needs are not ready on this Mac.".into(),
            "Get them in Settings, then try again.",
            Some(retry),
        );
    }
    if disk_full(msg) || disk_full(body) {
        return t(
            "This Mac ran out of disk space.".into(),
            "Free some up, then try again.",
            Some(retry),
        );
    }
    if unread {
        let who = v.agent.as_deref().unwrap_or("The note reader");
        let again = "Your note is kept. Try again has it read again.";
        if let Some((name, _)) = msg.split_once(" did not answer within ") {
            return t(
                format!("{name} took too long to read your note."),
                again,
                Some(retry),
            );
        }
        if let Some((name, _)) = msg.split_once("'s answer could not be used") {
            return t(
                format!("{name}'s answer to your note could not be used."),
                again,
                Some(retry),
            );
        }
        if v.agent.is_some() {
            // it read the note and found nothing it could change: the same words would get the same answer
            let own = !has("found no setting to change");
            return Trouble {
                details: None,
                ..t(
                    format!("{who} found nothing to change for this note."),
                    &if own {
                        format!("It said: “{msg}” Say below what to change in other words.")
                    } else {
                        "Say below what to change in other words.".into()
                    },
                    None,
                )
            };
        }
        return t(
            "The note reader stopped before it answered.".into(),
            again,
            Some(retry),
        );
    }

    // ---- what was around it: worth the same make again ----
    if [
        "no shape: ",
        "no paint: ",
        "no photo: ",
        "no reference picture: ",
        "no parts file: ",
    ]
    .iter()
    .any(|s| msg.starts_with(s))
    {
        return t(
            "A file this asset is made from is missing.".into(),
            "Put it back, then try again. Details says which one.",
            Some(Again::Same),
        );
    }
    if [
        "no sculta at ",
        "no trellis-cli at ",
        "no trellis.cpp models folder",
        "no Concept Python at ",
        "could not start ",
    ]
    .iter()
    .any(|s| msg.starts_with(s))
    {
        return t(
            "A tool Pipeline needs is not set up on this Mac.".into(),
            "Set it up, then try again. Details says which one.",
            Some(Again::Same),
        );
    }
    let killed = ["(-9)", "(-15)", "(137)", "(143)", "signal: 9", "signal: 15"]
        .iter()
        .any(|s| has(s));
    // who ended it is not known: a person, another program, or macOS for want of memory. Stop and quitting never come here
    if killed {
        return t(
            format!(
                "This make was ended from outside while {}.",
                step_words(step)
            ),
            "Try again uses the same settings.",
            Some(Again::Same),
        );
    }

    if made.drawing.is_some() {
        let none = has("[concept] front view unusable");
        return t(
            if none {
                "None of the new drawings came out usable.".into()
            } else {
                "Something went wrong while drawing.".into()
            },
            if made.drawing == Some(true) {
                "Try again draws the ones that are missing."
            } else {
                "Try again draws 4 more."
            },
            Some(Again::Drawing),
        );
    }

    // ---- what it drew, built or cut: the same settings do it again ----
    let flaw = if has("[source] flat card") {
        Some("The 3D shape came out flat, like a card.")
    } else if has("[source] a sheet through the middle") {
        Some("The 3D shape came out with a flat sheet through its middle.")
    } else if has("[source] an end is missing") {
        Some("The 3D shape came out with an end missing.")
    } else if has("[source] a big hole") {
        Some("The 3D shape came out with a big hole in it.")
    } else if has("[source] a part is missing") {
        Some("The 3D shape came out with a part missing.")
    } else if has("[source] faces: ") {
        Some(if made.generated {
            "The 3D shape came out with too many triangles."
        } else {
            "This model has too many triangles for Pipeline."
        })
    } else if has("[concept] front view unusable") {
        Some("The drawing did not come out usable.")
    } else if has("nothing left of the ") {
        Some("The drawing could not be cut out of its background.")
    } else if msg.starts_with("FAIL") {
        Some(if step == Some("source") {
            "The 3D shape came out unusable."
        } else {
            "The finished model did not pass Pipeline's checks."
        })
    } else if msg.starts_with("step failed (1)") && step == Some("reduce") {
        Some("The 3D shape could not be simplified.")
    } else if msg.starts_with("step failed (1)") && step == Some("unwrap") {
        Some("The simplified 3D shape could not be made ready for painting.")
    } else if msg.starts_with("step failed (1)") && step == Some("bake") {
        Some("The 3D shape could not be painted.")
    } else {
        None
    };
    if let Some(say) = flaw {
        if !made.generated {
            let hint = if has("[source] faces: ") {
                "Make it lighter in a 3D program, then drop it in again as a new asset."
            } else {
                "The same model with the same settings would fail the same way. Say below what to change."
            };
            return t(say.into(), hint, None);
        }
        // from the flaw picked above, never from the log: source.py writes every check, so one run can have a flat card
        // or a sheet and a missing end; the message is the first FAIL, and that flaw is the one the drawing may be behind
        let hole = say == "The 3D shape came out with a big hole in it.";
        let broken = hole
            || say == "The 3D shape came out with an end missing."
            || say == "The 3D shape came out with a part missing.";
        // the mesh came from a version that finished: what this version changed is what failed, and a new seed would throw
        // away a drawing that was good. Not so when the mesh is the fault: that version was made before this was looked for,
        // and a new 3D shape from the same drawing is what helps
        if let Some(n) = made.from_finished.filter(|_| {
            !broken
                && body
                    .lines()
                    .any(|l| l.starts_with("generate: reused from "))
        }) {
            return t(
                say.into(),
                &format!(
                    "The same settings would fail the same way. Say below what to change, or go on from Version {n}."
                ),
                None,
            );
        }
        // from the person's own picture (concept 0) a new seed is only a new 3D shape, and shape_seed is not read there
        let (new, again) = match (broken || made.picked.is_some(), made.draws) {
            (true, true) => (
                "Try again keeps the drawing and builds the 3D shape again.",
                Again::Shape,
            ),
            (_, true) => ("Try again makes a new drawing.", Again::Drawing),
            (_, false) => ("Try again builds a new 3D shape.", Again::Drawing),
        };
        let or = if hole {
            "If it is meant to be open, say so below."
        } else {
            "Or say below what to change."
        };
        return t(say.into(), &format!("{new} {or}"), Some(again));
    }
    if !made.generated && step == Some("source") {
        return t(
            "Pipeline could not read this model.".into(),
            "Save it again as a .glb from a 3D program, then drop it in as a new asset.",
            None,
        );
    }
    t(
        format!("Something went wrong while {}.", step_words(step)),
        "Try again uses the same settings. Or say below what to change.",
        Some(Again::Same),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::versions::{SettingChange, Why, WhyKind};
    use std::time::Duration;

    fn v(state: VersionState, message: &str, note: Option<&str>) -> Version {
        Version {
            n: 3,
            made: None,
            state,
            why: Why {
                kind: WhyKind::Note,
                from: None,
                text: "x".into(),
                by: "you".into(),
            },
            note: note.map(str::to_string),
            pins: vec![],
            settings_change: vec![],
            accepted: false,
            checks: None,
            engine_files_at: None,
            message: (!message.is_empty()).then(|| message.to_string()),
            agent: None,
            from: Some(2),
            started: None,
            went_back_to: None,
            drawings: None,
        }
    }
    const GEN: Made = Made {
        generated: true,
        draws: true,
        from_finished: None,
        has_drawing: false,
        drawing: None,
        picked: None,
    };
    fn claude() -> Reader {
        Reader::Here(AgentConfig {
            command: "claude".into(),
            name: "Claude Code".into(),
            timeout: Duration::from_secs(1),
        })
    }
    fn fail(message: &str, log: &str, made: Made) -> Trouble {
        of(
            &v(VersionState::Failed, message, None),
            Some(log),
            made,
            &claude(),
        )
        .unwrap()
    }

    /// The failures real makes left on disk (paths taken out).
    #[test]
    fn recorded_failures_say_what_happened_and_try_again_can_work() {
        let source = "+ py -B /p/stages/generate/source.py --shape x\n";
        for (message, log, say) in [
            (
                "FAIL  [source] flat card: thinnest side 0.094 of the longest, and 0.12 of the height where the drawing has 0.88 (limit 0.02; setting flat_ratio, null turns it off)",
                source,
                "The 3D shape came out flat, like a card.",
            ),
            (
                "FAIL  [source] a sheet through the middle: it runs through the body",
                source,
                "The 3D shape came out with a flat sheet through its middle.",
            ),
            (
                "FAIL  [source] an end is missing: 0.82 m long where most models fill 1 m, and it stops 0.18 m short of its place at one end and 0.00 m at the other. Make it again: a new random start often comes out whole (setting hole_share, null turns it off)",
                source,
                "The 3D shape came out with an end missing.",
            ),
            (
                "FAIL  [source] a big hole into the hollow body: a ball 0.10 m wide gets in and reaches 54% of the skin from inside (limit 10%)",
                source,
                "The 3D shape came out with a big hole in it.",
            ),
            (
                "FAIL  [source] a part is missing: underneath, at the back. Both drawn side views have it (1.4% of their outline) and the model has nothing there",
                source,
                "The 3D shape came out with a part missing.",
            ),
            (
                "FAIL  [concept] front view unusable: pieces:front",
                "+ py /p/stages/concept/run.py\n",
                "The drawing did not come out usable.",
            ),
            (
                "step failed (1): /p/target/release/sculta unwrap",
                "+ /p/sculta reduce --in x\n+ /p/sculta unwrap --in y\nERR: unwrap: the layout failed its own check: 31 charts are mirrored\n",
                "The simplified 3D shape could not be made ready for painting.",
            ),
            (
                "step failed (1): /p/target/release/sculta reduce",
                "+ /p/sculta reduce --in x\nERR: reduce: stopped at 5,179\n",
                "The 3D shape could not be simplified.",
            ),
            (
                "FAIL  5 piece(s), joined across shared edges",
                "+ py /p/stages/judge/inspect.py x\n",
                "The finished model did not pass Pipeline's checks.",
            ),
        ] {
            let t = fail(message, log, GEN);
            assert_eq!(t.say, say);
            // a missing end or a big hole is the 3D build's fault: the drawing is kept
            let broken = message.contains("an end is missing")
                || message.contains("a big hole")
                || message.contains("a part is missing");
            let (again, hint) = if broken {
                (
                    Again::Shape,
                    "Try again keeps the drawing and builds the 3D shape again.",
                )
            } else {
                (Again::Drawing, "Try again makes a new drawing")
            };
            assert_eq!(t.again, Some(again), "{message}");
            assert!(t.hint.unwrap().starts_with(hint), "{message}");
            let d = t.details.unwrap();
            assert!(
                d.contains(message.trim_start_matches("FAIL").trim()) && !d.starts_with("FAIL")
            );
        }
        // the log's own reason is in the details, also when the message does not have it
        let t = fail(
            "step failed (1): sculta unwrap",
            "+ s unwrap x\nERR: 31 charts are mirrored\n@progress {}\n",
            GEN,
        );
        let d = t.details.unwrap();
        assert!(d.contains("31 charts are mirrored") && !d.contains("@progress"));
    }

    #[test]
    fn no_button_where_the_same_thing_would_happen_again() {
        let metal = "FAIL  [metal] 100.0% of the map is metal but no part is declared metal";
        let t = fail(
            metal,
            "+ py /p/stages/export/master/check_master.py x\n",
            Made::default(),
        );
        assert_eq!(
            (t.say.as_str(), t.again),
            ("The finished model did not pass Pipeline's checks.", None)
        );
        assert!(t.hint.unwrap().contains("Say below what to change"));
        let t = fail(
            "FAIL  [source] faces: 812,000: sculta imports at most 200,000",
            "",
            Made::default(),
        );
        assert!(t.say.contains("too many triangles") && t.again.is_none());
        // a cut of a mesh a finished version had: a new drawing would throw a good one away
        let from = Made {
            from_finished: Some(6),
            ..GEN
        };
        let log = "concept: reused from Version 6\ngenerate: reused from Version 6\n+ /p/sculta unwrap --in y\n";
        let t = fail("step failed (1): sculta unwrap", log, from);
        assert!(t.again.is_none() && t.hint.unwrap().contains("Version 6"));
        // the same failure with its own new mesh may have a new one
        let t = fail(
            "step failed (1): sculta unwrap",
            "+ /p/sculta unwrap --in y\n",
            from,
        );
        assert_eq!(t.again, Some(Again::Drawing));
    }

    /// Versions finished before these were looked for: their mesh is the fault, and going on from them keeps it.
    #[test]
    fn a_broken_mesh_from_a_finished_version_gets_a_new_one() {
        let from = Made {
            from_finished: Some(1),
            ..GEN
        };
        let log = "concept: reused from Version 1\ngenerate: reused from Version 1\n+ py /p/stages/generate/source.py x\n";
        for (m, hint) in [
            (
                "FAIL  [source] an end is missing: 0.82 m long where most models fill 1 m",
                "Try again keeps the drawing and builds the 3D shape again. Or say below what to change.",
            ),
            (
                "FAIL  [source] a big hole into the hollow body: a ball 0.10 m wide gets in",
                "Try again keeps the drawing and builds the 3D shape again. If it is meant to be open, say so below.",
            ),
        ] {
            let t = fail(m, log, from);
            assert_eq!(
                (t.again, t.hint.as_deref()),
                (Some(Again::Shape), Some(hint))
            );
        }
        // from the person's own picture (concept 0) there is no drawing to keep: a new seed builds a new 3D shape from it
        let picture = Made {
            draws: false,
            ..from
        };
        let t = fail(
            "FAIL  [source] an end is missing: 0.82 m long",
            "generate: reused from Version 1\n",
            picture,
        );
        assert_eq!(
            (t.again, t.hint.as_deref()),
            (
                Some(Again::Drawing),
                Some("Try again builds a new 3D shape. Or say below what to change.")
            )
        );
        // a flat card from a picture still builds a new one with a new seed
        let t = fail(
            "FAIL  [source] flat card: thinnest side 0.004",
            "+ py /p/stages/generate/source.py x\n",
            Made {
                draws: false,
                ..GEN
            },
        );
        assert_eq!(t.again, Some(Again::Drawing));
        // another fault in the same reused mesh still has no button
        let t = fail("FAIL  [source] flat card: thinnest side 0.004", log, from);
        assert!(t.again.is_none() && t.hint.unwrap().contains("Version 1"));
    }

    /// source.py writes every check, so a sheet (or a flat card) and a missing end can fail in one run. The message is
    /// the first FAIL, and the sheet is the fault said: Try again makes a new drawing, as it does for a sheet alone.
    #[test]
    fn a_sheet_with_a_missing_end_still_gets_a_new_drawing() {
        let log = "+ py /p/stages/generate/source.py x\n\
FAIL  [source] a sheet through the middle: it runs through the body\n\
FAIL  [source] an end is missing: 0.82 m long where most models fill 1 m\n\
FAIL  [source] a big hole into the hollow body: a ball 0.10 m wide gets in\n";
        for (m, say) in [
            (
                "FAIL  [source] a sheet through the middle: it runs through the body",
                "The 3D shape came out with a flat sheet through its middle.",
            ),
            (
                "FAIL  [source] flat card: thinnest side 0.004",
                "The 3D shape came out flat, like a card.",
            ),
        ] {
            let t = fail(m, log, GEN);
            assert_eq!(t.say, say);
            assert_eq!(t.again, Some(Again::Drawing), "{m}");
            assert_eq!(
                t.hint.as_deref(),
                Some("Try again makes a new drawing. Or say below what to change.")
            );
        }
        // and from a finished version's mesh it is that version's sheet: no button, as before
        let from = Made {
            from_finished: Some(1),
            ..GEN
        };
        let t = fail(
            "FAIL  [source] a sheet through the middle: it runs through the body",
            &format!("generate: reused from Version 1\n{log}"),
            from,
        );
        assert!(t.again.is_none() && t.hint.unwrap().contains("Version 1"));
    }

    #[test]
    fn what_was_around_the_make_gets_the_same_make_again() {
        for (m, log, say) in [
            (
                "step failed (1): x",
                "OSError: [Errno 28] No space left on device\n",
                "This Mac ran out of disk space.",
            ),
            (
                "no trellis-cli at None: run bin/build-trellis",
                "",
                "A tool Pipeline needs is not set up on this Mac.",
            ),
            (
                "no shape: /a/shape.glb",
                "",
                "A file this asset is made from is missing.",
            ),
            (
                "step failed (-9): /usr/bin/lockf -k",
                "+ py /p/stages/generate/run.py x\n",
                "This make was ended from outside while building it in 3D.",
            ),
            (
                "step failed (1): x (No space left on device (os error 28))",
                "",
                "This Mac ran out of disk space.",
            ),
            (
                "step failed (1): /usr/bin/lockf -k",
                "+ py /p/stages/generate/run.py x\n",
                "Something went wrong while building it in 3D.",
            ),
            (
                "something nobody has seen",
                "",
                "Something went wrong while starting this version.",
            ),
        ] {
            let t = fail(m, log, GEN);
            assert_eq!((t.say.as_str(), t.again), (say, Some(Again::Same)), "{m}");
            assert!(!t.say.contains(m));
        }
    }

    #[test]
    fn a_note_that_was_not_read_is_read_again() {
        let at = |msg: &str, agent: Option<&str>| {
            let mut x = v(VersionState::Failed, msg, Some("rounder wheels"));
            x.agent = agent.map(str::to_string);
            of(&x, None, GEN, &claude()).unwrap()
        };
        let t = at("Claude Code did not answer within 300 s", None);
        assert_eq!(
            (t.say.as_str(), t.again),
            (
                "Claude Code took too long to read your note.",
                Some(Again::Note)
            )
        );
        let t = at(
            "Claude Code's answer could not be used: no JSON",
            Some("Claude Code"),
        );
        assert_eq!(t.again, Some(Again::Note));
        assert_eq!(
            at("the agent stopped with exit status: 1", None).again,
            Some(Again::Note)
        );
        let t = at("Only a new drawing could do that.", Some("Claude Code"));
        assert!(
            t.again.is_none()
                && t.hint
                    .unwrap()
                    .contains("“Only a new drawing could do that.”")
        );
        // once its settings were written, the note is in them
        let mut x = v(VersionState::Stopped, STOPPED, Some("rounder wheels"));
        x.settings_change = vec![SettingChange {
            path: "faces".into(),
            from: 1.into(),
            to: 2.into(),
            reason: "r".into(),
        }];
        assert_eq!(
            of(&x, Some(""), GEN, &claude()).unwrap().again,
            Some(Again::Same)
        );
        assert_eq!(
            of(&x, None, GEN, &claude()).unwrap().again,
            Some(Again::Same)
        );
    }

    #[test]
    fn waiting_for_a_missing_agent_is_not_reading() {
        let w = |msg: &str, r: &Reader| {
            of(
                &v(VersionState::WaitingForAgent, msg, Some("n")),
                None,
                GEN,
                r,
            )
        };
        assert_eq!(w("", &claude()), None, "being read now");
        let old =
            "Waiting for an agent to read your note: no agent is set up (Settings, note_agent)";
        let t = w(old, &Reader::NoClaude).unwrap();
        assert!(t.get_claude && t.again == Some(Again::Read) && t.details.is_none());
        assert!(!w(old, &Reader::Off).unwrap().get_claude);
        assert!(
            w(old, &claude())
                .unwrap()
                .hint
                .unwrap()
                .contains("is here now")
        );
        let gone =
            "Waiting for an agent to read your note: Claude Code was not found (no such file)";
        assert!(
            w(gone, &claude())
                .unwrap()
                .say
                .contains("could not be found")
        );
    }

    #[test]
    fn stopped_and_closed() {
        let mut x = v(VersionState::Stopped, CLOSED, None);
        let t = of(
            &x,
            Some(""),
            Made {
                has_drawing: true,
                ..GEN
            },
            &claude(),
        )
        .unwrap();
        assert_eq!(t.say, "The app closed before this version was finished.");
        assert_eq!(
            t.hint.unwrap(),
            "Start again keeps the drawing it already made."
        );
        x.message = Some(STOPPED.into());
        let t = of(&x, Some(""), GEN, &claude()).unwrap();
        assert_eq!(
            (t.say.as_str(), t.hint, t.again, t.details),
            ("This version was stopped.", None, Some(Again::Same), None)
        );
        x.state = VersionState::Done;
        assert_eq!(of(&x, None, GEN, &claude()), None);
    }
}
