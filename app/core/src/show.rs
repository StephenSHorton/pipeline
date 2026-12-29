//! `pipeline show` (docs/decisions.md D19): an agent asks the app to show Stephen an asset with two versions side
//! by side. The request reaches the running app (the Tauri single-instance plugin forwards the second launch's
//! arguments) or starts it. The app comes forward, unless the UI reports that the note field is being typed in:
//! then the request waits as one line in the top bar ("<agent> wants to show you <asset>, Version N against M").
//!
//!   pipeline show <asset folder> [--before N] [--now M] [--by NAME]
//!
//! `--now` defaults to the newest version, `--before` to the one before it, `--by` to "An agent".
use crate::versions;
use serde::{Deserialize, Serialize};
use std::path::{Path, PathBuf};
use std::sync::Mutex;

#[derive(Debug, Clone, Default, PartialEq, Deserialize)]
#[serde(default)]
pub struct ShowArgs {
    pub asset: String,
    pub before: Option<u32>,
    pub now: Option<u32>,
    pub by: Option<String>,
}

pub const USAGE: &str = "usage: pipeline show <asset folder> [--before N] [--now M] [--by NAME]";

/// The show command in a launch's arguments (`argv[0]` is the program). None: the launch is not `show`.
/// A relative asset folder is read against `cwd` (the folder the command was run in).
pub fn parse_args(argv: &[String], cwd: &Path) -> Option<crate::Result<ShowArgs>> {
    let i = argv.iter().skip(1).position(|a| a == "show")? + 1;
    Some(parse_rest(&argv[i + 1..], cwd))
}

fn parse_rest(rest: &[String], cwd: &Path) -> crate::Result<ShowArgs> {
    let mut a = ShowArgs::default();
    let mut it = rest.iter();
    while let Some(x) = it.next() {
        let mut val = |name: &str| {
            it.next()
                .cloned()
                .ok_or_else(|| format!("{name} needs a value. {USAGE}"))
        };
        let num = |v: String, name: &str| {
            v.parse::<u32>()
                .ok()
                .filter(|n| *n > 0)
                .ok_or_else(|| format!("{name} takes a version number, not {v}. {USAGE}"))
        };
        match x.as_str() {
            "--before" => a.before = Some(num(val("--before")?, "--before")?),
            "--now" => a.now = Some(num(val("--now")?, "--now")?),
            "--by" => a.by = Some(val("--by")?),
            f if f.starts_with("--") => return Err(format!("unknown option {f}. {USAGE}")),
            p if a.asset.is_empty() => a.asset = p.to_string(),
            p => return Err(format!("one asset folder only ({p}?). {USAGE}")),
        }
    }
    if a.asset.is_empty() {
        return Err(USAGE.into());
    }
    let p = PathBuf::from(&a.asset);
    a.asset = if p.is_absolute() { p } else { cwd.join(p) }
        .display()
        .to_string();
    Ok(a)
}

/// A show request as the UI gets it.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct ShowRequest {
    /// A string, so it passes through JSON and the UI unchanged.
    pub id: String,
    /// The asset folder (absolute).
    pub asset: String,
    /// Its folder name, for the top bar line.
    pub name: String,
    pub before: Option<u32>,
    pub now: u32,
    /// Who asked ("Pipeline Lead"; "An agent" when not given).
    pub by: String,
    /// When it came (ISO 8601, UTC).
    pub at: String,
    /// True: Stephen was typing a note, so it waits in the top bar for "Show me". False: the app came forward
    /// with it; the UI opens it and dismisses it.
    pub held: bool,
}

/// Turn arguments into a request: the folder must be an asset with the named versions.
pub fn resolve(args: &ShowArgs, id: String, held: bool) -> crate::Result<ShowRequest> {
    let asset = Path::new(&args.asset);
    if !asset.is_dir() {
        return Err(format!("no such asset folder: {}", args.asset));
    }
    let asset = asset.canonicalize().unwrap_or_else(|_| asset.to_path_buf());
    let name = asset
        .file_name()
        .map(|n| n.to_string_lossy().into_owned())
        .unwrap_or_default();
    let ns: Vec<u32> = versions::list(&asset).iter().map(|e| e.version.n).collect();
    let has = |n: u32| {
        if ns.contains(&n) {
            Ok(n)
        } else {
            Err(format!("{name} has no Version {n}"))
        }
    };
    let now = match args.now {
        Some(n) => has(n)?,
        None => *ns
            .last()
            .ok_or_else(|| format!("{name} has no versions yet"))?,
    };
    let before = match args.before {
        Some(n) => Some(has(n)?),
        None => ns.iter().rev().find(|n| **n < now).copied(),
    };
    Ok(ShowRequest {
        id,
        asset: asset.display().to_string(),
        name,
        before,
        now,
        by: args
            .by
            .clone()
            .map(|b| b.trim().to_string())
            .filter(|b| !b.is_empty())
            .unwrap_or_else(|| "An agent".into()),
        at: versions::now(),
        held,
    })
}

/// The app's show requests and whether the note field is being typed in.
#[derive(Default)]
pub struct ShowBoard {
    inner: Mutex<Board>,
}

#[derive(Default)]
struct Board {
    next: u64,
    typing: bool,
    pending: Vec<ShowRequest>,
}

/// At most this many requests wait; the oldest go first.
const KEEP: usize = 20;

impl ShowBoard {
    pub fn set_typing(&self, typing: bool) {
        self.inner.lock().unwrap().typing = typing;
    }

    pub fn typing(&self) -> bool {
        self.inner.lock().unwrap().typing
    }

    /// Take a request: held while typing, else to be shown at once. Either way it stays until dismissed, so a
    /// window that opens after the request still finds it.
    pub fn request(&self, args: &ShowArgs) -> crate::Result<ShowRequest> {
        let mut b = self.inner.lock().unwrap();
        let r = resolve(args, (b.next + 1).to_string(), b.typing)?;
        b.next += 1;
        // a newer request for the same asset replaces the older one
        b.pending.retain(|p| p.asset != r.asset);
        b.pending.push(r.clone());
        let n = b.pending.len();
        if n > KEEP {
            b.pending.drain(..n - KEEP);
        }
        Ok(r)
    }

    pub fn pending(&self) -> Vec<ShowRequest> {
        self.inner.lock().unwrap().pending.clone()
    }

    pub fn dismiss(&self, id: &str) -> crate::Result<()> {
        let mut b = self.inner.lock().unwrap();
        let n = b.pending.len();
        b.pending.retain(|p| p.id != id);
        if b.pending.len() == n {
            return Err(format!("no show request {id}"));
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::versions::{Version, VersionState, Why, WhyKind};

    fn argv(s: &str) -> Vec<String> {
        s.split_whitespace().map(str::to_string).collect()
    }

    #[test]
    fn parses_the_show_command() {
        let cwd = Path::new("/work");
        assert!(parse_args(&argv("pipeline"), cwd).is_none());
        assert!(parse_args(&argv("pipeline --foo"), cwd).is_none());
        let a = parse_args(
            &argv("pipeline show birds/hen --before 4 --now 5 --by Lead"),
            cwd,
        )
        .unwrap()
        .unwrap();
        assert_eq!(
            a,
            ShowArgs {
                asset: "/work/birds/hen".into(),
                before: Some(4),
                now: Some(5),
                by: Some("Lead".into())
            }
        );
        assert_eq!(
            parse_args(&argv("/A/pipeline show /x/hen"), cwd)
                .unwrap()
                .unwrap()
                .asset,
            "/x/hen"
        );
        for bad in [
            "p show",
            "p show hen --before",
            "p show hen --now five",
            "p show hen --now 0",
            "p show hen --wat 1",
            "p show hen cow",
        ] {
            assert!(parse_args(&argv(bad), cwd).unwrap().is_err(), "{bad}");
        }
    }

    fn asset_with(d: &Path, ns: &[u32]) -> PathBuf {
        let a = d.join("hen");
        for &n in ns {
            std::fs::create_dir_all(versions::dir_of(&a, n)).unwrap();
            versions::write(
                &a,
                &Version {
                    n,
                    made: None,
                    state: VersionState::Done,
                    why: Why {
                        kind: WhyKind::First,
                        from: None,
                        text: "x".into(),
                        by: "you".into(),
                    },
                    note: None,
                    pins: vec![],
                    settings_change: vec![],
                    accepted: false,
                    checks: None,
                    engine_files_at: None,
                    message: None,
                    agent: None,
                    from: None,
                    started: None,
                    went_back_to: None,
                    drawings: None,
                },
            )
            .unwrap();
        }
        a
    }

    #[test]
    fn requests_come_forward_or_wait_while_typing() {
        let d = tempfile::tempdir().unwrap();
        let a = asset_with(d.path(), &[1, 2, 4]);
        let args = |s: &str| {
            parse_args(&argv(&format!("p show {} {s}", a.display())), d.path())
                .unwrap()
                .unwrap()
        };
        let b = ShowBoard::default();
        let r = b.request(&args("")).unwrap();
        assert_eq!(
            (r.before, r.now, r.held, r.by.as_str(), r.name.as_str()),
            (Some(2), 4, false, "An agent", "hen")
        );
        assert_eq!(b.request(&args("--now 2")).unwrap().before, Some(1));
        assert_eq!(b.request(&args("--now 1")).unwrap().before, None);
        assert!(
            b.request(&args("--now 3"))
                .unwrap_err()
                .contains("hen has no Version 3")
        );
        assert!(b.request(&args("--before 9")).is_err());
        // the same asset again replaces the older request
        assert_eq!(b.pending().len(), 1);
        b.set_typing(true);
        let held = b
            .request(&args("--before 1 --now 4 --by Pipeline"))
            .unwrap();
        assert!(held.held && held.by == "Pipeline");
        assert_eq!(b.pending(), vec![held.clone()]);
        assert!(b.dismiss("100").is_err());
        b.dismiss(&held.id).unwrap();
        assert!(b.pending().is_empty());
        b.set_typing(false);
        assert!(!b.typing());
        let empty = d.path().join("empty");
        std::fs::create_dir_all(&empty).unwrap();
        assert!(
            b.request(&ShowArgs {
                asset: empty.display().to_string(),
                ..Default::default()
            })
            .unwrap_err()
            .contains("no versions yet")
        );
        assert!(
            b.request(&ShowArgs {
                asset: "/no/such".into(),
                ..Default::default()
            })
            .is_err()
        );
    }
}
