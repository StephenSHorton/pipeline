//! The flow as `bin/make-asset` runs it, and the app's six stages mapped onto it.
//!
//! make-asset's steps, in its order: concept, generate, source, unspill, delight, match, parts, reduce, unwrap, bake,
//! inspect, master, sbox, unreal, roblox, verify (docs/generator.md 7.1; concept and generate run only when the asset
//! has a `generator`). The Workbench shows six stages (docs/design-ui.md, "Workbench"). Bake's steps are not one stretch of that order (reduce and unwrap sit between parts and bake), so a
//! Bake run is two make-asset runs: unspill..parts, then bake..bake.
use serde::Serialize;
use std::path::Path;

pub const STEPS: [&str; 16] = [
    "concept", "generate", "source", "unspill", "delight", "match", "parts", "reduce", "unwrap", "bake",
    "inspect", "master", "sbox", "unreal", "roblox", "verify",
];

pub const STAGES: [&str; 6] = ["concept", "generate", "reduce", "bake", "judge", "export"];

/// One make-asset run: `--start-at start --stop-after stop`.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Range {
    pub start: &'static str,
    pub stop: &'static str,
}

impl Range {
    /// The steps this range covers, in flow order.
    pub fn steps(&self) -> Vec<&'static str> {
        let a = step_index(self.start).unwrap_or(0);
        let b = step_index(self.stop).unwrap_or(STEPS.len() - 1);
        STEPS[a..=b].to_vec()
    }
}

pub fn step_index(step: &str) -> Option<usize> {
    STEPS.iter().position(|s| *s == step)
}

/// The make-asset runs for one stage, in order. Empty: the stage is not in the flow yet.
pub fn stage_ranges(stage: &str) -> Vec<Range> {
    let r = |start, stop| Range { start, stop };
    match stage {
        "concept" => vec![r("concept", "concept")],
        "generate" => vec![r("generate", "source")],
        "reduce" => vec![r("reduce", "unwrap")],
        "bake" => vec![r("unspill", "parts"), r("bake", "bake")],
        "judge" => vec![r("inspect", "inspect")],
        "export" => vec![r("master", "verify")],
        _ => vec![],
    }
}

/// Which stage a flow step belongs to.
pub fn stage_of(step: &str) -> Option<&'static str> {
    STAGES
        .iter()
        .copied()
        .find(|st| stage_ranges(st).iter().any(|r| r.steps().contains(&step)))
}

/// Ranges from the front end: a stage name, or an explicit "start..stop" for one step or a stretch.
pub fn parse_ranges(
    stage: Option<&str>,
    start: Option<&str>,
    stop: Option<&str>,
) -> crate::Result<Vec<Range>> {
    if let Some(st) = stage {
        let ranges = stage_ranges(st);
        if ranges.is_empty() {
            return Err(format!(
                "{st} is not in the flow yet: there is nothing to run"
            ));
        }
        return Ok(ranges);
    }
    let known = |s: &str| {
        STEPS
            .iter()
            .copied()
            .find(|x| *x == s)
            .ok_or_else(|| format!("no such step: {s}"))
    };
    let a = known(start.ok_or("give a stage, or a step to start at")?)?;
    let b = known(stop.unwrap_or(a))?;
    if step_index(a) > step_index(b) {
        return Err(format!("{a} comes after {b} in the flow"));
    }
    Ok(vec![Range { start: a, stop: b }])
}

/// A process to start: program, arguments and the extra environment.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct CommandSpec {
    pub program: String,
    pub args: Vec<String>,
    pub env: Vec<(String, String)>,
    /// The steps this run covers, for progress.
    pub steps: Vec<&'static str>,
}

impl CommandSpec {
    /// The command as one line, for the log.
    pub fn line(&self) -> String {
        std::iter::once(self.program.as_str())
            .chain(self.args.iter().map(String::as_str))
            .collect::<Vec<_>>()
            .join(" ")
    }
}

/// The make-asset command line for one range. `sets` are `key=value` overrides (make-asset's `--set`).
pub fn make_asset_command(
    python: &str,
    make_asset: &Path,
    asset: &Path,
    range: &Range,
    sets: &[String],
    tool_env: &[(String, String)],
) -> CommandSpec {
    let mut args = vec![
        "-u".to_string(),
        make_asset.display().to_string(),
        asset.display().to_string(),
        "--start-at".into(),
        range.start.into(),
        "--stop-after".into(),
        range.stop.into(),
    ];
    for s in sets {
        args.push("--set".into());
        args.push(s.clone());
    }
    let mut env = tool_env.to_vec();
    // lines as they happen, not in clumps when the pipe's buffer fills
    env.push(("PYTHONUNBUFFERED".into(), "1".into()));
    CommandSpec {
        program: python.to_string(),
        args,
        env,
        steps: range.steps(),
    }
}

/// The make-asset command line for a whole make into one version: every step, outputs into `out` (the version's
/// folder), settings from `settings_file` (the version's own copy). `reuse_from`: the base version's folder, whose
/// concept and generate outputs make-asset reuses when their keys match (docs/generator.md 7.7).
pub fn make_version_command(
    python: &str,
    make_asset: &Path,
    asset: &Path,
    out: &Path,
    settings_file: &Path,
    reuse_from: Option<&Path>,
    tool_env: &[(String, String)],
) -> CommandSpec {
    let mut c = make_asset_command(
        python,
        make_asset,
        asset,
        &Range {
            start: STEPS[0],
            stop: STEPS[STEPS.len() - 1],
        },
        &[],
        tool_env,
    );
    c.args.extend([
        "--out".to_string(),
        out.display().to_string(),
        "--settings".to_string(),
        settings_file.display().to_string(),
    ]);
    if let Some(r) = reuse_from {
        c.args
            .extend(["--reuse-from".to_string(), r.display().to_string()]);
    }
    c
}

/// Which step a make-asset log line starts, from the `+ command` lines it prints before each tool.
pub fn step_from_line(line: &str) -> Option<&'static str> {
    let cmd = line.strip_prefix("+ ")?;
    let has = |s: &str| cmd.contains(s);
    let sculta = |verb: &str| cmd.split_whitespace().nth(1) == Some(verb);
    Some(if has("stages/concept/run.py") {
        "concept"
    } else if has("stages/generate/run.py") {
        "generate"
    } else if has("stages/generate/source.py") {
        "source"
    } else if has("unspill.py") {
        "unspill"
    } else if has("delit.sh") {
        "delight"
    } else if has("bake/match.py") {
        "match"
    } else if has("bake/parts.py") {
        "parts"
    } else if sculta("reduce") {
        "reduce"
    } else if sculta("unwrap") {
        "unwrap"
    } else if sculta("bake") {
        "bake"
    } else if has("judge/inspect.py") {
        "inspect"
    } else if has("master/master.py") || has("check_master.py") {
        "master"
    } else if has("export_sbox.py") {
        "sbox"
    } else if has("export_unreal.py") {
        "unreal"
    } else if has("export_roblox.py") {
        "roblox"
    } else if has("verify/verify.py") {
        "verify"
    } else {
        return None;
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn stages_map_onto_the_flow() {
        assert_eq!(stage_ranges("concept")[0].steps(), ["concept"]);
        assert_eq!(stage_ranges("generate")[0].steps(), ["generate", "source"]);
        assert_eq!(stage_ranges("reduce")[0].steps(), ["reduce", "unwrap"]);
        let bake: Vec<_> = stage_ranges("bake").iter().flat_map(Range::steps).collect();
        assert_eq!(bake, ["unspill", "delight", "match", "parts", "bake"]);
        assert_eq!(stage_ranges("judge")[0].steps(), ["inspect"]);
        assert_eq!(
            stage_ranges("export")[0].steps(),
            ["master", "sbox", "unreal", "roblox", "verify"]
        );
        // every step belongs to exactly one stage
        for s in STEPS {
            let n = STAGES
                .iter()
                .filter(|st| stage_ranges(st).iter().any(|r| r.steps().contains(&s)))
                .count();
            assert_eq!(n, 1, "{s}");
        }
        assert_eq!(stage_of("unwrap"), Some("reduce"));
        assert_eq!(stage_of("delight"), Some("bake"));
    }

    #[test]
    fn ranges_from_the_front_end() {
        assert_eq!(
            parse_ranges(Some("export"), None, None).unwrap(),
            stage_ranges("export")
        );
        assert!(
            parse_ranges(Some("nope"), None, None)
                .unwrap_err()
                .contains("not in the flow yet")
        );
        assert_eq!(
            parse_ranges(Some("generate"), None, None).unwrap(),
            vec![Range {
                start: "generate",
                stop: "source"
            }]
        );
        assert_eq!(
            parse_ranges(None, Some("master"), None).unwrap(),
            vec![Range {
                start: "master",
                stop: "master"
            }]
        );
        assert!(parse_ranges(None, Some("verify"), Some("master")).is_err());
        assert!(parse_ranges(None, Some("nope"), None).is_err());
        assert!(parse_ranges(None, None, None).is_err());
    }

    #[test]
    fn make_asset_arguments() {
        let r = Range {
            start: "master",
            stop: "verify",
        };
        let env = vec![("PY".to_string(), "/py".to_string())];
        let c = make_asset_command(
            "/py",
            Path::new("/p/bin/make-asset"),
            Path::new("/a/hen"),
            &r,
            &["faces=900".into()],
            &env,
        );
        assert_eq!(c.program, "/py");
        assert_eq!(
            c.args,
            [
                "-u",
                "/p/bin/make-asset",
                "/a/hen",
                "--start-at",
                "master",
                "--stop-after",
                "verify",
                "--set",
                "faces=900"
            ]
        );
        assert!(c.env.contains(&("PY".into(), "/py".into())));
        assert!(c.env.contains(&("PYTHONUNBUFFERED".into(), "1".into())));
        assert_eq!(c.steps, ["master", "sbox", "unreal", "roblox", "verify"]);
        assert!(
            c.line()
                .starts_with("/py -u /p/bin/make-asset /a/hen --start-at master")
        );
    }

    #[test]
    fn steps_from_log_lines() {
        let cases = [
            (
                "+ /c/py /r/stages/concept/run.py --out o/concept",
                Some("concept"),
            ),
            (
                "+ /py /r/stages/generate/run.py --out o/generate",
                Some("generate"),
            ),
            (
                "+ /py /r/stages/generate/source.py --shape s",
                Some("source"),
            ),
            ("+ /py -B /r/stages/bake/unspill.py --in x", Some("unspill")),
            (
                "+ sh /r/stages/bake/delight/delit.sh a b c",
                Some("delight"),
            ),
            ("+ /py -B /r/stages/bake/match.py --in x", Some("match")),
            ("+ /py -B /r/stages/bake/parts.py --in x", Some("parts")),
            ("+ /r/target/release/sculta reduce --in x", Some("reduce")),
            ("+ /r/target/release/sculta unwrap --in x", Some("unwrap")),
            ("+ /r/target/release/sculta bake --low x", Some("bake")),
            (
                "+ /py -B /r/stages/judge/inspect.py /o/hen.glb",
                Some("inspect"),
            ),
            (
                "+ /py -B /r/stages/export/master/master.py x",
                Some("master"),
            ),
            (
                "+ /py -B /r/stages/export/master/check_master.py x",
                Some("master"),
            ),
            (
                "+ /py -B /r/stages/export/sbox/export_sbox.py x",
                Some("sbox"),
            ),
            (
                "+ /py -B /r/stages/export/unreal/export_unreal.py x",
                Some("unreal"),
            ),
            (
                "+ /py -B /r/stages/export/roblox/export_roblox.py x",
                Some("roblox"),
            ),
            (
                "+ /py -B /r/stages/export/verify/verify.py x",
                Some("verify"),
            ),
            ("  ok    1106 triangles", None),
            ("done: /x", None),
        ];
        for (line, want) in cases {
            assert_eq!(step_from_line(line), want, "{line}");
        }
    }
}
