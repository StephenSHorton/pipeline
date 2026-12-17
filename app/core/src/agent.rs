//! The note agent (docs/decisions.md D20): "Make Version N+1 from this note" hands the note to an agent, which
//! reads it with the previous version's settings and the settings schema (stages/flow.json) and answers with
//! settings changes, each with a one-line reason. The answer is checked here before anything uses it, and the
//! changes go into that version's own settings copy only.
//!
//! The agent is a shell command from the app settings (`note_agent`); the prompt goes to its stdin and its stdout
//! is read for the JSON. Unset, it is the local Claude Code CLI in print mode, with no tools (everything it needs
//! is in the prompt). `off` or an empty string turns it off.
use crate::settings::Settings;
use crate::versions::{Pin, SettingChange};
use serde_json::{Map, Value};
use std::io::{Read, Write};
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicI32, Ordering};
use std::time::{Duration, Instant};

pub const DEFAULT_TIMEOUT_S: u64 = 300;

/// The agent as configured: the shell command, the name the app shows, how long it may take.
#[derive(Debug, Clone, PartialEq)]
pub struct AgentConfig {
    pub command: String,
    pub name: String,
    pub timeout: Duration,
}

/// Where to look for the `claude` CLI when the app was opened from Finder (whose PATH is short): PATH first.
pub fn claude_candidates(path_var: &str, home: &Path) -> Vec<PathBuf> {
    let mut dirs: Vec<PathBuf> = std::env::split_paths(path_var).collect();
    for d in [".local/bin", ".claude/local", ".bun/bin"] {
        dirs.push(home.join(d));
    }
    dirs.push("/opt/homebrew/bin".into());
    dirs.push("/usr/local/bin".into());
    dirs.into_iter().map(|d| d.join("claude")).collect()
}

/// Quote one word for /bin/sh.
pub fn sh_quote(s: &str) -> String {
    format!("'{}'", s.replace('\'', r"'\''"))
}

/// The configured agent, or None when it is off or (unset) no `claude` is found.
pub fn resolve(s: &Settings) -> Option<AgentConfig> {
    let timeout = Duration::from_secs(s.note_agent_timeout_s.unwrap_or(DEFAULT_TIMEOUT_S).max(1));
    match s.note_agent.as_deref().map(str::trim) {
        Some("") | Some("off") => None,
        Some(cmd) => Some(AgentConfig {
            command: cmd.to_string(),
            name: s
                .note_agent_name
                .clone()
                .filter(|n| !n.trim().is_empty())
                .unwrap_or_else(|| {
                    let first = first_word(cmd);
                    Path::new(&first)
                        .file_name()
                        .map(|f| f.to_string_lossy().into_owned())
                        .unwrap_or_else(|| "agent".into())
                }),
            timeout,
        }),
        None => {
            let home = std::env::var_os("HOME")
                .map(PathBuf::from)
                .unwrap_or_default();
            let path = std::env::var("PATH").unwrap_or_default();
            let claude = claude_candidates(&path, &home)
                .into_iter()
                .find(|p| p.is_file())?;
            Some(AgentConfig {
                command: default_command(&claude),
                name: s
                    .note_agent_name
                    .clone()
                    .unwrap_or_else(|| "Claude Code".into()),
                timeout,
            })
        }
    }
}

/// Who reads notes as things stand now: a note that waits says what it waits for.
pub fn reader(s: &Settings) -> crate::trouble::Reader {
    use crate::trouble::Reader;
    match resolve(s) {
        Some(a) => Reader::Here(a),
        None if s.note_agent.is_none() => Reader::NoClaude,
        None => Reader::Off,
    }
}

/// The first word of a shell command, with simple quotes taken off.
fn first_word(cmd: &str) -> String {
    let cmd = cmd.trim_start();
    match cmd.chars().next() {
        Some(q @ ('\'' | '"')) => cmd[1..].split(q).next().unwrap_or("").to_string(),
        _ => cmd.split_whitespace().next().unwrap_or("agent").to_string(),
    }
}

/// Claude Code in print mode: no tools, no saved session, plain text out.
pub fn default_command(claude: &Path) -> String {
    format!(
        "{} -p --output-format text --no-session-persistence --tools ''",
        sh_quote(&claude.display().to_string())
    )
}

/// What the agent is told. `own` is the previous version's own settings.json (what the change is applied to),
/// `merged` the settings it ran with (flow.json defaults under it), both with the texture size the person picked, if any
/// (`size`); `schema` stages/flow.json with its notes.
pub fn prompt(
    asset_name: &str,
    note: &str,
    pins: &[Pin],
    size: Option<u64>,
    own: &Value,
    merged: &Value,
    schema: Option<&Value>,
) -> String {
    let pins = if pins.is_empty() {
        "none".to_string()
    } else {
        pins.iter()
            .map(|p| {
                format!(
                    "- light {}°, turn {}°{}",
                    p.light_deg,
                    p.turn_deg,
                    if p.label.is_empty() {
                        String::new()
                    } else {
                        format!(" ({})", p.label)
                    }
                )
            })
            .collect::<Vec<_>>()
            .join("\n")
    };
    let pretty = |v: &Value| serde_json::to_string_pretty(v).unwrap_or_default();
    format!(
        "You are the settings agent of Pipeline, a tool that turns a dense 3D model into a low-poly PSX-style game \
asset (reduce to a triangle budget, unwrap, bake pixel textures, export to game engines). The person looked at the \
last version of the asset \"{asset_name}\" and wrote a note about what is still wrong. Turn the note into changes to \
the asset's settings for the next version.

Rules:
- Change only settings that exist in the schema below (or a key inside one, as a dotted path like \
export_settings.roblox.name). Never change stem, never a key starting with _.
- Keep each value's type (a number stays a number). Change as little as the note needs.
- seed and shape_seed are random starts, not looks: a new seed makes a new drawing and a new 3D shape from it; a new \
shape_seed with the same seed keeps the drawing and builds only the 3D shape again (with concept 0 only seed counts). \
Never change either: Try again picks new ones. If the note asks for something only a new drawing or a new dense \
model could fix, say so in \"message\" and return no changes.
{size}- Answer with ONE JSON object and nothing else:
  {{\"settings_change\": [{{\"path\": \"faces\", \"to\": 1300, \"reason\": \"one line, plain words\"}}], \"message\": null}}

The note:
{note}

Views the person pinned to the note (key light angle and model turn):
{pins}

The asset's own settings.json for the last version (the changes apply to this):
{own}

Every setting as the last version ran with it (defaults merged in):
{merged}

The settings schema with a note on each setting (stages/flow.json):
{schema}
",
        size = size
            .map(|px| format!(
                "- The person picked the texture size for the next version: {px} px (size, already in the settings \
below). Never change it.\n"
            ))
            .unwrap_or_default(),
        own = pretty(own),
        merged = pretty(merged),
        schema = schema.map(pretty).unwrap_or_else(|| "(not found)".into()),
    )
}

/// How a call to the agent ended.
#[derive(Debug, Clone, PartialEq)]
pub enum Outcome {
    /// It answered (stdout).
    Answer(String),
    /// The command was not found (the shell's exit 127).
    Missing(String),
    Failed(String),
    TimedOut,
    Stopped,
}

/// Run the agent: the prompt on stdin, stdout back. `pid` gets its process group while it runs (0 after), so a
/// stop can kill the group; `stop` set by the caller ends the wait.
pub fn call(
    cfg: &AgentConfig,
    prompt: &str,
    cwd: &Path,
    pid: &AtomicI32,
    stop: &Arc<AtomicBool>,
) -> Outcome {
    let mut cmd = Command::new("/bin/sh");
    cmd.arg("-c")
        .arg(&cfg.command)
        .current_dir(cwd)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .process_group(0);
    let mut child = match cmd.spawn() {
        Ok(c) => c,
        Err(e) => return Outcome::Failed(format!("could not start the agent: {e}")),
    };
    pid.store(child.id() as i32, Ordering::SeqCst);
    let input = prompt.to_string();
    let mut stdin = child.stdin.take();
    let writer = std::thread::spawn(move || {
        if let Some(s) = stdin.as_mut() {
            let _ = s.write_all(input.as_bytes());
        }
    });
    let reader = |r: Option<Box<dyn Read + Send>>| {
        std::thread::spawn(move || {
            let mut b = vec![];
            if let Some(mut r) = r {
                let _ = r.read_to_end(&mut b);
            }
            String::from_utf8_lossy(&b).into_owned()
        })
    };
    let out = reader(
        child
            .stdout
            .take()
            .map(|s| Box::new(s) as Box<dyn Read + Send>),
    );
    let err = reader(
        child
            .stderr
            .take()
            .map(|s| Box::new(s) as Box<dyn Read + Send>),
    );
    let start = Instant::now();
    let kill = |child: &std::process::Child| {
        // SAFETY: killpg only sends a signal to the agent's own process group.
        unsafe {
            libc::killpg(child.id() as i32, libc::SIGKILL);
        }
    };
    let status = loop {
        match child.try_wait() {
            Ok(Some(s)) => break Ok(s),
            Ok(None) => {}
            Err(e) => break Err(e),
        }
        if stop.load(Ordering::SeqCst) {
            kill(&child);
            let _ = child.wait();
            pid.store(0, Ordering::SeqCst);
            return Outcome::Stopped;
        }
        if start.elapsed() > cfg.timeout {
            kill(&child);
            let _ = child.wait();
            pid.store(0, Ordering::SeqCst);
            return Outcome::TimedOut;
        }
        std::thread::sleep(Duration::from_millis(25));
    };
    pid.store(0, Ordering::SeqCst);
    if stop.load(Ordering::SeqCst) {
        return Outcome::Stopped; // killed by a stop between two looks
    }
    let _ = writer.join();
    let (out, err) = (
        out.join().unwrap_or_default(),
        err.join().unwrap_or_default(),
    );
    match status {
        Err(e) => Outcome::Failed(e.to_string()),
        Ok(s) if s.code() == Some(127) => Outcome::Missing(last_line(&err)),
        Ok(s) if !s.success() => Outcome::Failed(format!(
            "the agent stopped with {s}{}",
            match last_line(&err) {
                l if l.is_empty() => String::new(),
                l => format!(": {l}"),
            }
        )),
        Ok(_) => Outcome::Answer(out),
    }
}

fn last_line(s: &str) -> String {
    s.lines()
        .rev()
        .find(|l| !l.trim().is_empty())
        .unwrap_or("")
        .trim()
        .chars()
        .take(300)
        .collect()
}

/// The agent's answer, checked.
#[derive(Debug, Clone, PartialEq)]
pub struct Answer {
    pub changes: Vec<SettingChange>,
    pub message: Option<String>,
}

/// The JSON in an answer: the whole text, else a ```json fence, else the outermost {...} or [...].
pub(crate) fn find_json(text: &str) -> Option<Value> {
    let t = text.trim();
    if let Ok(v) = serde_json::from_str(t) {
        return Some(v);
    }
    if let Some(i) = t.find("```") {
        let rest = &t[i + 3..];
        let rest = rest.strip_prefix("json").unwrap_or(rest);
        if let Some(j) = rest.find("```")
            && let Ok(v) = serde_json::from_str(rest[..j].trim())
        {
            return Some(v);
        }
    }
    for (a, b) in [('{', '}'), ('[', ']')] {
        if let (Some(i), Some(j)) = (t.find(a), t.rfind(b))
            && i < j
            && let Ok(v) = serde_json::from_str(&t[i..=j])
        {
            return Some(v);
        }
    }
    None
}

fn get_path<'a>(v: &'a Value, path: &str) -> Option<&'a Value> {
    path.split('.').try_fold(v, |v, k| v.get(k))
}

fn same_kind(from: &Value, to: &Value) -> bool {
    match from {
        Value::Null | Value::String(_) => true, // "source" may become a number; null may become anything
        Value::Bool(_) => to.is_boolean(),
        Value::Number(_) => to.is_number(),
        Value::Array(_) => to.is_array(),
        Value::Object(_) => to.is_object(),
    }
}

/// Check an answer against the settings it changes. `merged` is what the last version ran with (flow.json
/// defaults merged in); `known` is the set of setting names (flow.json's keys, or merged's when flow.json is
/// missing). Every problem is named; one bad entry refuses the whole answer.
pub fn parse_answer(text: &str, merged: &Value) -> crate::Result<Answer> {
    let v = find_json(text).ok_or("the agent's answer had no JSON in it")?;
    let (list, message) = match &v {
        Value::Array(a) => (a.clone(), None),
        Value::Object(o) => (
            o.get("settings_change")
                .and_then(Value::as_array)
                .cloned()
                .ok_or("the agent's answer has no settings_change list")?,
            o.get("message")
                .and_then(Value::as_str)
                .map(str::trim)
                .filter(|m| !m.is_empty())
                .map(str::to_string),
        ),
        _ => return Err("the agent's answer is not a JSON object".into()),
    };
    if list.len() > 30 {
        return Err(format!(
            "the agent asked for {} changes; 30 at most",
            list.len()
        ));
    }
    let mut seen = std::collections::HashSet::new();
    let mut changes = vec![];
    for (i, e) in list.iter().enumerate() {
        let at = |m: &str| format!("change {}: {m}", i + 1);
        let path = e["path"]
            .as_str()
            .map(str::trim)
            .filter(|p| !p.is_empty())
            .ok_or_else(|| at("no path"))?;
        let top = path.split('.').next().unwrap_or("");
        if top.starts_with('_') || path.split('.').any(str::is_empty) {
            return Err(at(&format!("{path} is not a setting")));
        }
        if top == "stem" {
            return Err(at("stem names the files and may not change"));
        }
        if merged.get(top).is_none() {
            return Err(at(&format!(
                "{top} is not a setting (see stages/flow.json)"
            )));
        }
        let to = e
            .get("to")
            .ok_or_else(|| at(&format!("{path} has no \"to\"")))?;
        let reason = e["reason"]
            .as_str()
            .map(str::trim)
            .filter(|r| !r.is_empty())
            .ok_or_else(|| at(&format!("{path} has no reason")))?;
        let from = get_path(merged, path).cloned().unwrap_or(Value::Null);
        if !same_kind(&from, to) {
            return Err(at(&format!(
                "{path} is {from}; {to} is not the same kind of value"
            )));
        }
        if !seen.insert(path.to_string()) {
            return Err(at(&format!("{path} is changed twice")));
        }
        changes.push(SettingChange {
            path: path.to_string(),
            from,
            to: to.clone(),
            reason: reason.to_string(),
        });
    }
    Ok(Answer { changes, message })
}

/// Apply checked changes to a copy of the asset's own settings. A dotted path starts from the merged value of its
/// top setting, so the copy then holds the whole setting.
pub fn apply(own: &Value, merged: &Value, changes: &[SettingChange]) -> Value {
    let mut out: Map<String, Value> = own.as_object().cloned().unwrap_or_default();
    for c in changes {
        let mut keys = c.path.split('.');
        let top = keys.next().unwrap_or("").to_string();
        let rest: Vec<&str> = keys.collect();
        if rest.is_empty() {
            out.insert(top, c.to.clone());
            continue;
        }
        let mut v = out
            .get(&top)
            .cloned()
            .or_else(|| merged.get(&top).cloned())
            .filter(Value::is_object)
            .unwrap_or_else(|| Value::Object(Map::new()));
        let mut cur = &mut v;
        for (i, k) in rest.iter().enumerate() {
            let obj = cur.as_object_mut().expect("objects all the way down");
            if i + 1 == rest.len() {
                obj.insert(k.to_string(), c.to.clone());
                break;
            }
            let next = obj
                .entry(k.to_string())
                .or_insert_with(|| Value::Object(Map::new()));
            if !next.is_object() {
                *next = Value::Object(Map::new());
            }
            cur = next;
        }
        out.insert(top, v);
    }
    Value::Object(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn merged() -> Value {
        json!({"stem": "hen", "faces": 1107, "shading": "flat", "verify": true, "metallic": "source",
               "parts": null, "export_settings": {"roblox": {"pixelated": true}, "sbox": {}}})
    }

    #[test]
    fn good_answers_in_the_shapes_agents_write() {
        let plain = r#"{"settings_change":[{"path":"faces","to":1300,"reason":"room for the tail tip"}],"message":null}"#;
        let a = parse_answer(plain, &merged()).unwrap();
        assert_eq!(a.changes.len(), 1);
        assert_eq!(
            (a.changes[0].from.clone(), a.changes[0].to.clone()),
            (json!(1107), json!(1300))
        );
        let fenced = "Here you go:\n```json\n[{\"path\":\"export_settings.roblox.pixelated\",\"to\":false,\"reason\":\"r\"}]\n```\nDone.";
        let a = parse_answer(fenced, &merged()).unwrap();
        assert_eq!(a.changes[0].from, json!(true));
        let chatty = "I would change this. {\"settings_change\": [], \"message\": \"needs a new drawing\"} Hope it helps.";
        let a = parse_answer(chatty, &merged()).unwrap();
        assert!(a.changes.is_empty());
        assert_eq!(a.message.as_deref(), Some("needs a new drawing"));
        // "source" may become a number; null may become anything
        let a = parse_answer(
            r#"[{"path":"metallic","to":0,"reason":"a hen is not metal"},{"path":"parts","to":"parts.json","reason":"r"}]"#,
            &merged(),
        )
        .unwrap();
        assert_eq!(a.changes.len(), 2);
    }

    #[test]
    fn bad_answers_are_refused_with_the_reason() {
        let bad = |t: &str| parse_answer(t, &merged()).unwrap_err();
        assert!(bad("I think you should raise the budget.").contains("no JSON"));
        assert!(bad(r#"{"changes": []}"#).contains("no settings_change"));
        assert!(
            bad(r#"[{"path":"wings","to":2,"reason":"r"}]"#).contains("wings is not a setting")
        );
        assert!(bad(r#"[{"path":"stem","to":"x","reason":"r"}]"#).contains("stem"));
        assert!(bad(r#"[{"path":"_faces_note","to":"x","reason":"r"}]"#).contains("not a setting"));
        assert!(
            bad(r#"[{"path":"faces","to":"lots","reason":"r"}]"#).contains("not the same kind")
        );
        assert!(bad(r#"[{"path":"faces","to":1200}]"#).contains("no reason"));
        assert!(bad(r#"[{"path":"faces","reason":"r"}]"#).contains("no \"to\""));
        assert!(
            bad(r#"[{"path":"faces","to":1,"reason":"r"},{"path":"faces","to":2,"reason":"r"}]"#)
                .contains("twice")
        );
        assert!(bad("42").contains("not a JSON object"));
    }

    #[test]
    fn apply_changes_a_copy_only() {
        let own = json!({"stem": "hen", "faces": 1107, "_note": "kept"});
        let changes = parse_answer(
            r#"[{"path":"faces","to":1300,"reason":"r"},{"path":"export_settings.roblox.pixelated","to":false,"reason":"r"},
                {"path":"export_settings.unreal.scale","to":2,"reason":"r"}]"#,
            &merged(),
        )
        .unwrap()
        .changes;
        let out = apply(&own, &merged(), &changes);
        assert_eq!(out["faces"], 1300);
        assert_eq!(out["_note"], "kept");
        assert_eq!(out["export_settings"]["roblox"]["pixelated"], false);
        assert_eq!(out["export_settings"]["sbox"], json!({}));
        assert_eq!(out["export_settings"]["unreal"]["scale"], 2);
        assert_eq!(own["faces"], 1107);
    }

    #[test]
    fn config_from_settings() {
        let s = Settings {
            note_agent: Some("off".into()),
            ..Default::default()
        };
        assert_eq!(resolve(&s), None);
        let s = Settings {
            note_agent: Some("'/x/my agent.sh' --fast".into()),
            note_agent_timeout_s: Some(5),
            ..Default::default()
        };
        let c = resolve(&s).unwrap();
        assert_eq!(
            (c.name.as_str(), c.timeout),
            ("my agent.sh", Duration::from_secs(5))
        );
        let s = Settings {
            note_agent: Some("stub".into()),
            note_agent_name: Some("Pipeline Lead".into()),
            ..Default::default()
        };
        assert_eq!(resolve(&s).unwrap().name, "Pipeline Lead");
        assert_eq!(
            default_command(Path::new("/a b/claude")),
            "'/a b/claude' -p --output-format text --no-session-persistence --tools ''"
        );
        let c = claude_candidates("/one:/two", Path::new("/home/me"));
        assert_eq!(c[0], PathBuf::from("/one/claude"));
        assert!(c.contains(&PathBuf::from("/home/me/.local/bin/claude")));
    }

    #[test]
    fn prompt_carries_note_pins_settings_and_schema() {
        let p = prompt(
            "hen",
            "tail tip missing",
            &[Pin {
                light_deg: 72.0,
                turn_deg: 105.0,
                label: "Light 72° · turn 105°".into(),
            }],
            None,
            &json!({"faces": 1107}),
            &merged(),
            Some(&json!({"faces": 1107, "_faces_note": "the most triangles allowed"})),
        );
        for s in [
            "tail tip missing",
            "light 72°, turn 105°",
            "\"faces\": 1107",
            "the most triangles allowed",
            "settings_change",
            // what the two random starts do, so a note never takes shape_seed for a look, and never sets one
            "a new shape_seed with the same seed keeps the drawing",
            "Never change either",
        ] {
            assert!(p.contains(s), "{s}");
        }
        assert!(!p.contains("not in the flow yet"));
    }

    fn stub(dir: &Path, body: &str) -> AgentConfig {
        let f = dir.join("agent.sh");
        std::fs::write(&f, format!("#!/bin/sh\n{body}\n")).unwrap();
        AgentConfig {
            command: format!("/bin/sh {}", sh_quote(&f.display().to_string())),
            name: "stub".into(),
            timeout: Duration::from_secs(5),
        }
    }

    #[test]
    fn calls_a_stub_agent() {
        let d = tempfile::tempdir().unwrap();
        let (pid, stop) = (AtomicI32::new(0), Arc::new(AtomicBool::new(false)));
        // it reads the prompt from stdin and answers on stdout
        let c = stub(
            d.path(),
            "grep -q 'tail tip' && echo '[{\"path\":\"faces\",\"to\":1300,\"reason\":\"r\"}]'",
        );
        match call(&c, "tail tip missing", d.path(), &pid, &stop) {
            Outcome::Answer(t) => assert!(parse_answer(&t, &merged()).is_ok()),
            o => panic!("{o:?}"),
        }
        let c = stub(d.path(), "echo nope >&2; exit 3");
        assert!(
            matches!(call(&c, "", d.path(), &pid, &stop), Outcome::Failed(m) if m.contains("nope"))
        );
        let mut c = stub(d.path(), "sleep 30");
        c.timeout = Duration::from_millis(300);
        let t = Instant::now();
        assert_eq!(call(&c, "", d.path(), &pid, &stop), Outcome::TimedOut);
        assert!(t.elapsed() < Duration::from_secs(5));
        let c = AgentConfig {
            command: "/no/such/agent -p".into(),
            name: "x".into(),
            timeout: Duration::from_secs(5),
        };
        assert!(matches!(
            call(&c, "", d.path(), &pid, &stop),
            Outcome::Missing(_)
        ));
        stop.store(true, Ordering::SeqCst);
        let c = stub(d.path(), "sleep 30");
        assert_eq!(call(&c, "", d.path(), &pid, &stop), Outcome::Stopped);
    }
}
