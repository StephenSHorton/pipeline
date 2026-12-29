//! Versions of an asset, kept on disk (docs/decisions.md D20). Every make writes a new folder
//! `<asset>/takes/<n>/` (n = 1, 2, ...) holding `version.json`, the settings copy it ran with (`settings.json`),
//! its run log (`run.log`) and everything `bin/make-asset --out` writes. Nothing overwrites an earlier version.
//! The app always says "Version N"; "takes" is only the folder name.
//!
//! An asset made before versions has a single `out/` folder. It is read in place as Version 1 (`dir` "out",
//! `legacy` true) and moved to `takes/1/` by the first new make, so from then on every version lives in `takes/`.
use crate::draws::Drawings;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum VersionState {
    WaitingForAgent,
    /// Its drawings wait for the person to pick one (D74). An app older than this drops such a version from its list.
    WaitingForPick,
    Running,
    Done,
    Failed,
    Stopped,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum WhyKind {
    First,
    Note,
    Redo,
    /// An AI edited a finished version through the edit commands and saved it (D33). An app older than this drops such a version from its list.
    Edit,
}

/// Why a version exists, in Stephen's words or the app's.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Why {
    pub kind: WhyKind,
    pub text: String,
    /// "you", or an agent's name.
    pub by: String,
    /// The version it was edited from (edits only).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub from: Option<u32>,
}

/// What Stephen was looking at when he pinned it to the note.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Pin {
    pub light_deg: f64,
    pub turn_deg: f64,
    #[serde(default)]
    pub label: String,
}

/// One settings change an agent made for this version, with its reason.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct SettingChange {
    /// A setting name from stages/flow.json, or a dotted path into one (`export_settings.roblox.x`).
    pub path: String,
    pub from: Value,
    pub to: Value,
    pub reason: String,
}

#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct Checks {
    pub ok: u32,
    pub warn: u32,
    pub fail: u32,
}

impl Checks {
    /// Count one log line if it is a check line: make-asset's checkers (inspect.py, check_master.py, verify.py)
    /// start each check with `ok`, `warn` or `FAIL` (`FAILED n check(s)` is a summary, not a check).
    pub fn count(&mut self, line: &str) {
        match line.split_whitespace().next() {
            Some("ok") => self.ok += 1,
            Some("warn") => self.warn += 1,
            Some("FAIL") => self.fail += 1,
            _ => {}
        }
    }
}

/// `version.json`. The fields after `engine_files_at` are additions to the shared contract; each is optional on
/// disk.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Version {
    pub n: u32,
    /// When the make finished (ISO 8601, UTC); null until then.
    pub made: Option<String>,
    pub state: VersionState,
    pub why: Why,
    pub note: Option<String>,
    #[serde(default)]
    pub pins: Vec<Pin>,
    #[serde(default)]
    pub settings_change: Vec<SettingChange>,
    #[serde(default)]
    pub accepted: bool,
    pub checks: Option<Checks>,
    /// When the engine folders were written (the make finished with export/<stem>/ in place).
    pub engine_files_at: Option<String>,
    /// One plain line about the state: why it waits, failed or stopped. Null when there is nothing to say.
    #[serde(default)]
    pub message: Option<String>,
    /// The agent that read the note (its configured name), once one has.
    #[serde(default)]
    pub agent: Option<String>,
    /// The version whose settings this one started from (null: the asset's own settings.json).
    #[serde(default)]
    pub from: Option<u32>,
    /// When the make started (ISO 8601, UTC).
    #[serde(default)]
    pub started: Option<String>,
    /// This version is a copy of that one: Stephen went back to it. Absent on every other version.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub went_back_to: Option<u32>,
    /// The drawings to pick one from, and the picked one (D74). Absent on a version that draws one and goes on.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub drawings: Option<Drawings>,
}

/// A version as `list_versions` / `read_version` return it: version.json plus where its files are.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct VersionEntry {
    #[serde(flatten)]
    pub version: Version,
    /// Its outputs, relative to the asset folder: `takes/<n>`, or `out` for an asset made before versions.
    pub dir: String,
    /// Read in place from the old single out/ (moved to takes/1 by the next make).
    pub legacy: bool,
}

/// Sent whenever a version's state changes (on the `version-event` channel).
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct VersionEvent {
    pub asset: String,
    pub name: String,
    pub n: u32,
    pub state: VersionState,
    pub message: Option<String>,
}

pub fn takes(asset: &Path) -> PathBuf {
    asset.join("takes")
}

pub fn dir_of(asset: &Path, n: u32) -> PathBuf {
    takes(asset).join(n.to_string())
}

/// ISO 8601 in UTC, to the second, from a time since 1970.
pub fn iso(t: SystemTime) -> String {
    let secs = t
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0) as i64;
    let (days, rem) = (secs.div_euclid(86400), secs.rem_euclid(86400));
    // civil-from-days (Howard Hinnant's algorithm)
    let z = days + 719_468;
    let era = z.div_euclid(146_097);
    let doe = z - era * 146_097;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146_096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    let y = yoe + era * 400 + i64::from(m <= 2);
    format!(
        "{y:04}-{m:02}-{d:02}T{:02}:{:02}:{:02}Z",
        rem / 3600,
        rem % 3600 / 60,
        rem % 60
    )
}

pub fn now() -> String {
    iso(SystemTime::now())
}

/// Write JSON whole or not at all (temp file, then rename).
pub fn write_json<T: Serialize>(path: &Path, v: &T) -> crate::Result<()> {
    let text = serde_json::to_string_pretty(v).map_err(|e| e.to_string())?;
    static N: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);
    let n = N.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
    let tmp = path.with_extension(format!("json.{}.{n}.tmp", std::process::id()));
    std::fs::write(&tmp, text + "\n")
        .map_err(|e| format!("{}: {e}", tmp.display()))
        .and_then(|()| std::fs::rename(&tmp, path).map_err(|e| format!("{}: {e}", path.display())))
        .inspect_err(|_| {
            // a full disk leaves an empty one behind
            let _ = std::fs::remove_file(&tmp);
        })
}

pub fn write(asset: &Path, v: &Version) -> crate::Result<()> {
    write_json(&dir_of(asset, v.n).join("version.json"), v)
}

/// The numbered folders under takes/, ascending.
fn numbered(asset: &Path) -> Vec<u32> {
    let mut ns: Vec<u32> = std::fs::read_dir(takes(asset))
        .into_iter()
        .flatten()
        .flatten()
        .filter(|e| e.path().is_dir())
        .filter_map(|e| e.file_name().to_str()?.parse().ok())
        .filter(|n| *n > 0)
        .collect();
    ns.sort();
    ns
}

/// The old single out/ is read as Version 1 while takes/1 does not exist.
fn has_legacy(asset: &Path) -> bool {
    asset.join("out").is_dir() && !dir_of(asset, 1).exists()
}

fn mtime(p: &Path) -> Option<SystemTime> {
    std::fs::metadata(p).ok()?.modified().ok()
}

/// Version 1 for an asset made before versions, read from out/ in place.
fn legacy_version(asset: &Path) -> Version {
    let out = asset.join("out");
    let made = std::fs::read_dir(&out)
        .into_iter()
        .flatten()
        .flatten()
        .filter_map(|e| mtime(&e.path()))
        .max()
        .or_else(|| mtime(&out));
    let export = out.join("export");
    Version {
        n: 1,
        made: made.map(iso),
        state: VersionState::Done,
        why: Why {
            kind: WhyKind::First,
            from: None,
            text: "Made before versions were kept".into(),
            by: "you".into(),
        },
        note: None,
        pins: vec![],
        settings_change: vec![],
        accepted: false,
        checks: None,
        engine_files_at: export.is_dir().then(|| mtime(&export)).flatten().map(iso),
        message: None,
        agent: None,
        from: None,
        started: None,
        went_back_to: None,
        drawings: None,
    }
}

/// Read one version. A folder without a readable version.json is an error that says which.
pub fn read(asset: &Path, n: u32) -> crate::Result<VersionEntry> {
    if n == 1 && has_legacy(asset) {
        return Ok(VersionEntry {
            version: legacy_version(asset),
            dir: "out".into(),
            legacy: true,
        });
    }
    let f = dir_of(asset, n).join("version.json");
    let text = std::fs::read_to_string(&f).map_err(|_| {
        format!(
            "{} has no Version {n}",
            asset.file_name().unwrap_or_default().to_string_lossy()
        )
    })?;
    let mut version: Version =
        serde_json::from_str(&text).map_err(|e| format!("{}: {e}", f.display()))?;
    version.n = n; // the folder's number is the truth
    Ok(VersionEntry {
        version,
        dir: format!("takes/{n}"),
        legacy: false,
    })
}

/// Every version, oldest first. Folders under takes/ with no version.json are skipped.
pub fn list(asset: &Path) -> Vec<VersionEntry> {
    let mut v = vec![];
    if has_legacy(asset) {
        v.push(VersionEntry {
            version: legacy_version(asset),
            dir: "out".into(),
            legacy: true,
        });
    }
    for n in numbered(asset) {
        if let Ok(e) = read(asset, n) {
            v.push(e);
        }
    }
    v
}

/// The number the next make gets: one past the highest folder (or the old out/, which is Version 1).
pub fn next_n(asset: &Path) -> u32 {
    let top = numbered(asset).last().copied().unwrap_or(0);
    top.max(u32::from(has_legacy(asset))) + 1
}

/// Move the old single out/ to takes/1 with a version.json and a copy of the asset's settings, so every version
/// lives in takes/. Does nothing for an asset without one.
pub fn migrate_legacy(asset: &Path) -> crate::Result<()> {
    if !has_legacy(asset) {
        return Ok(());
    }
    let v = legacy_version(asset);
    std::fs::create_dir_all(takes(asset)).map_err(|e| format!("{}: {e}", asset.display()))?;
    let one = dir_of(asset, 1);
    std::fs::rename(asset.join("out"), &one).map_err(|e| format!("moving out/ to takes/1: {e}"))?;
    let own = asset.join("settings.json");
    if own.is_file() && !one.join("settings.json").exists() {
        std::fs::copy(&own, one.join("settings.json"))
            .map_err(|e| format!("{}: {e}", own.display()))?;
    }
    write(asset, &v)
}

/// Copy everything under `from` into the new folder `to`. `std::fs::copy` clones on APFS, so a gigabyte of work files
/// costs no space; hard links become files of their own, so a later write here never reaches the other version. Links
/// stay links (one that names a file inside `from` by its full path names the same file inside `last`, where the copy
/// will live), and times are kept, so the steps read as finished in the same order.
pub(crate) fn copy_tree(from: &Path, to: &Path, last: &Path, skip: &[&str]) -> std::io::Result<()> {
    fn walk(
        root: &Path,
        from: &Path,
        to: &Path,
        last: &Path,
        skip: &[&str],
    ) -> std::io::Result<()> {
        std::fs::create_dir(to)?;
        for e in std::fs::read_dir(from)? {
            let e = e?;
            if skip.iter().any(|s| e.file_name() == *s) {
                continue;
            }
            let (src, dst) = (e.path(), to.join(e.file_name()));
            let kind = e.file_type()?;
            if kind.is_dir() {
                walk(root, &src, &dst, last, &[])?;
            } else if kind.is_symlink() {
                let target = std::fs::read_link(&src)?;
                let target = match target.strip_prefix(root) {
                    Ok(rel) => last.join(rel),
                    Err(_) => target,
                };
                std::os::unix::fs::symlink(target, &dst)?;
            } else {
                std::fs::copy(&src, &dst)?;
                let modified = e.metadata()?.modified()?;
                // a read-only file can still be given its time through a read handle
                std::fs::File::open(&dst)?.set_modified(modified)?;
            }
        }
        Ok(())
    }
    walk(from, from, to, last, skip)
}

/// The step reports (`maps/**/*.json`) name their version's own files by full path: make them name the copy's. Only the
/// path's text changes. `concept/`, `generate/` and `work/` keep theirs: those already name whichever version drew or
/// built them, and a later make checks them against their recorded keys. run.log stays the log of the run that was.
fn rename_in_reports(dir: &Path, olds: &[PathBuf], new: &Path) -> crate::Result<()> {
    // a path as JSON text, without the quotes: as Rust writes it, and as Python does (only ASCII)
    let plain = |p: &Path| {
        let q = serde_json::to_string(&p.display().to_string()).unwrap_or_default();
        q[1..q.len().max(2) - 1].to_string()
    };
    let ascii = |s: &str| {
        let mut out = String::new();
        for c in s.chars() {
            if c.is_ascii() {
                out.push(c);
            } else {
                for u in c.encode_utf16(&mut [0; 2]) {
                    out.push_str(&format!("\\u{u:04x}"));
                }
            }
        }
        out
    };
    for e in std::fs::read_dir(dir).into_iter().flatten().flatten() {
        let p = e.path();
        let Ok(kind) = e.file_type() else { continue };
        if kind.is_dir() {
            rename_in_reports(&p, olds, new)?;
        } else if kind.is_file() && p.extension().is_some_and(|x| x == "json") {
            let Ok(text) = std::fs::read_to_string(&p) else {
                continue;
            };
            let mut t = text.clone();
            for old in olds {
                for (a, b) in [
                    (plain(old), plain(new)),
                    (ascii(&plain(old)), ascii(&plain(new))),
                ] {
                    // whole folder names only: takes/1 is not the start of takes/10
                    for end in ["/", "\""] {
                        t = t.replace(&format!("{a}{end}"), &format!("{b}{end}"));
                    }
                }
            }
            if t != text {
                let modified = std::fs::metadata(&p).and_then(|m| m.modified());
                std::fs::write(&p, t)
                    .and_then(|()| std::fs::File::open(&p)?.set_modified(modified?))
                    .map_err(|e| format!("{}: {e}", p.display()))?;
            }
        }
    }
    Ok(())
}

/// A copy of a finished version that is ready to become Version `n`, in a folder under takes/ whose name is not a
/// number, so it is never read as a version. Dropped before `put_in_place`, it takes its folder (and nothing else) away.
pub struct Copied {
    asset: PathBuf,
    n: u32,
    tmp: PathBuf,
    placed: bool,
}

impl Drop for Copied {
    fn drop(&mut self) {
        if !self.placed {
            let _ = std::fs::remove_dir_all(&self.tmp);
        }
    }
}

/// Copy version `of` (already in takes/) whole, as the next version: a new version.json that says it went back, and
/// nothing of what the original was asked for (its note, pins, settings changes, and what its note agent was told and
/// said). Only reads the original.
pub fn copy_back(asset: &Path, of: u32) -> crate::Result<Copied> {
    static K: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);
    let old = read(asset, of)?;
    let n = next_n(asset);
    let (from, to) = (dir_of(asset, of), dir_of(asset, n));
    let k = K.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
    let tmp = takes(asset).join(format!(".copy-{}-{k}", std::process::id()));
    if tmp.symlink_metadata().is_ok() {
        return Err(format!("{} is in the way", tmp.display()));
    }
    let c = Copied {
        asset: asset.to_path_buf(),
        n,
        tmp,
        placed: false,
    };
    let fail = |e: std::io::Error| format!("Version {of} could not be copied: {e}");
    // the drawings that were not picked stay with the version he picked from
    let leave = [
        "version.json",
        "agent-prompt.txt",
        "agent-answer.txt",
        "drawings",
    ];
    copy_tree(&from, &c.tmp, &to, &leave).map_err(fail)?;
    // a version without its own settings copy ran with the asset's: the copy keeps them
    let (own, settings) = (c.tmp.join("settings.json"), settings_file(asset, &old));
    if !own.exists() && settings.is_file() {
        std::fs::copy(&settings, &own).map_err(fail)?;
    }
    let mut olds = vec![from];
    if of == 1 && !asset.join("out").exists() {
        olds.push(asset.join("out")); // where Version 1 of an asset made before versions was made
    }
    rename_in_reports(&c.tmp.join("maps"), &olds, &to)?;
    let v = Version {
        n,
        made: Some(now()),
        state: VersionState::Done,
        // a kind an older app knows: it would drop a version with one it does not
        why: Why {
            kind: WhyKind::Redo,
            from: None,
            text: format!("Went back to Version {of}"),
            by: "you".into(),
        },
        note: None,
        pins: vec![],
        settings_change: vec![],
        accepted: false,
        checks: old.version.checks,
        engine_files_at: old.version.engine_files_at,
        message: None,
        agent: None,
        from: Some(of),
        started: None,
        went_back_to: Some(of),
        drawings: None,
    };
    write_json(&c.tmp.join("version.json"), &v)?;
    Ok(c)
}

impl Copied {
    /// One rename makes it a version. The caller holds the make gate.
    pub fn put_in_place(mut self) -> crate::Result<VersionEntry> {
        if next_n(&self.asset) != self.n {
            return Err("Another version was made meanwhile: press it again".into());
        }
        let dir = dir_of(&self.asset, self.n);
        std::fs::rename(&self.tmp, &dir).map_err(|e| format!("{}: {e}", dir.display()))?;
        self.placed = true;
        read(&self.asset, self.n)
    }
}

/// The settings file a version ran with: its own copy, or (for an old out/) the asset's settings.json.
pub fn settings_file(asset: &Path, e: &VersionEntry) -> PathBuf {
    let own = asset.join(&e.dir).join("settings.json");
    if own.is_file() {
        own
    } else {
        asset.join("settings.json")
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::Duration;

    #[test]
    fn iso_times() {
        assert_eq!(iso(UNIX_EPOCH), "1970-01-01T00:00:00Z");
        assert_eq!(
            iso(UNIX_EPOCH + Duration::from_secs(1_797_177_480)),
            "2026-12-13T15:58:00Z"
        );
        assert_eq!(
            iso(UNIX_EPOCH + Duration::from_secs(951_782_400)),
            "2000-02-29T00:00:00Z"
        );
    }

    #[test]
    fn counts_check_lines() {
        let mut c = Checks::default();
        for l in [
            "  ok    GLB 2.0, 10 bytes",
            "ok   [beak] found",
            "  warn  [x] outside",
            "  FAIL  triangles",
            "FAIL [comb] missing",
            "  FAILED 2 check(s)",
            "  note  metallicFactor",
            "okay then",
        ] {
            c.count(l);
        }
        assert_eq!(
            c,
            Checks {
                ok: 2,
                warn: 1,
                fail: 2
            }
        );
    }

    fn v(n: u32) -> Version {
        Version {
            n,
            made: None,
            state: VersionState::Running,
            why: Why {
                kind: WhyKind::Note,
                from: None,
                text: "tail".into(),
                by: "you".into(),
            },
            note: Some("tail".into()),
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
        }
    }

    #[test]
    fn legacy_out_is_version_one_until_moved() {
        let d = tempfile::tempdir().unwrap();
        let a = d.path().join("hen");
        std::fs::create_dir_all(a.join("out/export")).unwrap();
        std::fs::write(a.join("out/hen.glb"), b"x").unwrap();
        std::fs::write(a.join("settings.json"), b"{\"faces\": 900}").unwrap();
        let l = list(&a);
        assert_eq!(l.len(), 1);
        assert!(l[0].legacy && l[0].dir == "out" && l[0].version.state == VersionState::Done);
        assert!(l[0].version.engine_files_at.is_some());
        assert_eq!(next_n(&a), 2);
        migrate_legacy(&a).unwrap();
        assert!(!a.join("out").exists());
        assert!(a.join("takes/1/hen.glb").is_file());
        assert_eq!(
            std::fs::read_to_string(a.join("takes/1/settings.json")).unwrap(),
            "{\"faces\": 900}"
        );
        let l = list(&a);
        assert_eq!(
            (l.len(), l[0].legacy, l[0].dir.as_str()),
            (1, false, "takes/1")
        );
        assert_eq!(next_n(&a), 2);
        // a second migrate does nothing
        migrate_legacy(&a).unwrap();
    }

    #[test]
    fn versions_round_trip_and_number_from_folders() {
        let d = tempfile::tempdir().unwrap();
        let a = d.path().join("hen");
        std::fs::create_dir_all(&a).unwrap();
        assert!(list(&a).is_empty());
        assert_eq!(next_n(&a), 1);
        for n in [1, 2, 10] {
            std::fs::create_dir_all(dir_of(&a, n)).unwrap();
            write(&a, &v(n)).unwrap();
        }
        std::fs::create_dir_all(a.join("takes/notes")).unwrap();
        std::fs::create_dir_all(a.join("takes/11")).unwrap(); // no version.json: skipped, but still taken
        let ns: Vec<_> = list(&a).iter().map(|e| e.version.n).collect();
        assert_eq!(ns, [1, 2, 10]);
        assert_eq!(next_n(&a), 12);
        assert_eq!(read(&a, 2).unwrap().version, v(2));
        assert!(read(&a, 3).unwrap_err().contains("hen has no Version 3"));
        // the contract's field names on disk
        let j: Value =
            serde_json::from_str(&std::fs::read_to_string(a.join("takes/2/version.json")).unwrap())
                .unwrap();
        for k in [
            "n",
            "made",
            "state",
            "why",
            "note",
            "pins",
            "settings_change",
            "accepted",
            "checks",
            "engine_files_at",
        ] {
            assert!(j.get(k).is_some(), "{k}");
        }
        assert_eq!(j["state"], "running");
        assert_eq!(j["why"]["kind"], "note");
    }
}
