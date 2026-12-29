//! "Draw 4, I'll pick" (docs/decisions.md D74): a first version that draws several sheets, waits for the person to pick one, and
//! builds only that one. All of it is one version. Its drawings lie in `takes/<n>/drawings/<k>/concept/`, each as a make's own
//! `concept/` would be; the picked one is copied to `takes/<n>/concept/` when its build starts and the rest stay where they
//! are. While it waits nothing is held: the gate is open and other makes run.
//!
//! What the state says is how the drawing run ended (`waiting_for_pick`, `stopped`, `failed`). A finished drawing can be picked
//! in each of them, so a crash or a failure never loses the ones that came out.
use crate::make::random_seed;
use crate::versions::{self, Version};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::path::{Path, PathBuf};

/// How many are drawn at a time.
pub const FOUR: usize = 4;
/// In the version's folder.
const FOLDER: &str = "drawings";

/// One drawing asked for: its number from 1, and its seed.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct Sheet {
    pub k: u32,
    pub seed: u64,
}

/// In version.json: what was drawn to pick from, and which one was built.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
pub struct Drawings {
    pub asked: Vec<Sheet>,
    #[serde(default)]
    pub picked: Option<u32>,
}

/// What a make does with drawings.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Draw {
    /// A new version that draws four.
    New,
    /// Four more for version `n`; `rest`: only those that were asked for and never finished, when there are any.
    More { n: u32, rest: bool },
    /// Build version `n` from drawing `k`.
    Pick { n: u32, k: u32 },
}

impl Draw {
    /// The version that is there already.
    pub fn at(&self) -> Option<u32> {
        match self {
            Draw::New => None,
            Draw::More { n, .. } | Draw::Pick { n, .. } => Some(*n),
        }
    }
}

/// One drawing as `list_versions` answers it.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Drawing {
    pub k: u32,
    pub seed: u64,
    /// Its sheet with the four views, relative to the asset folder, once there is one.
    pub sheet: Option<String>,
    /// Drawn and checked: it can be picked if it is `usable`.
    pub done: bool,
    /// Its front view can be built from.
    pub usable: bool,
    /// The checks' flaw codes, as concept.json has them (the screen has words for each).
    pub flaws: Vec<String>,
    /// What the checks warned of, in words.
    pub says: Vec<String>,
}

pub fn folder(asset: &Path, n: u32, k: u32) -> PathBuf {
    versions::dir_of(asset, n)
        .join(FOLDER)
        .join(k.to_string())
        .join("concept")
}

/// How one drawing stands on disk. concept.json is written last, so one that reads is a whole drawing.
fn look(asset: &Path, n: u32, s: Sheet) -> Drawing {
    let dir = folder(asset, n, s.k);
    let doc: Value = std::fs::read_to_string(dir.join("concept.json"))
        .ok()
        .and_then(|t| serde_json::from_str(&t).ok())
        .unwrap_or_default();
    let there = std::fs::metadata(dir.join("sheet.png")).is_ok_and(|m| m.is_file() && m.len() > 0);
    let front = |v: &Value| v["id"] == "front";
    let list = |k: &str| doc[k].as_array().cloned().unwrap_or_default();
    let done = there && doc.is_object();
    Drawing {
        k: s.k,
        seed: s.seed,
        sheet: there.then(|| format!("takes/{n}/{FOLDER}/{}/concept/sheet.png", s.k)),
        done,
        usable: done && list("views").iter().any(front) && dir.join("views/front.png").is_file(),
        flaws: list("flaws")
            .iter()
            .filter_map(|f| f.as_str().map(str::to_string))
            .collect(),
        says: list("rows")
            .iter()
            .filter(|r| r["status"] == "warn" || r["status"] == "FAIL")
            .filter_map(|r| r["text"].as_str().map(str::to_string))
            .collect(),
    }
}

/// Every drawing asked for, in order; none for a version made the ordinary way.
pub fn list(asset: &Path, v: &Version) -> Vec<Drawing> {
    let asked = v.drawings.iter().flat_map(|d| &d.asked);
    asked.map(|s| look(asset, v.n, *s)).collect()
}

/// It has drawings and none was picked yet.
pub fn open(v: &Version) -> bool {
    v.drawings.as_ref().is_some_and(|d| d.picked.is_none())
}

/// The version's drawings, when one can still be picked or added.
fn still_open(v: &Version) -> crate::Result<&Drawings> {
    let d = v
        .drawings
        .as_ref()
        .ok_or_else(|| format!("Version {} has no drawings to pick from", v.n))?;
    match d.picked {
        Some(k) => Err(format!("Version {} is made from drawing {k} already", v.n)),
        None => Ok(d),
    }
}

/// The drawing a pick names, or a plain no.
pub fn pickable(asset: &Path, v: &Version, k: u32) -> crate::Result<Sheet> {
    let d = still_open(v)?;
    let s = d.asked.iter().find(|s| s.k == k).ok_or_else(|| {
        let all: Vec<String> = d.asked.iter().map(|s| s.k.to_string()).collect();
        format!(
            "Version {} has no drawing {k}: it has {}",
            v.n,
            all.join(", ")
        )
    })?;
    let l = look(asset, v.n, *s);
    if !l.done {
        return Err(format!("Drawing {k} is not finished"));
    }
    if !l.usable {
        return Err(format!(
            "Drawing {k} cannot be built: its front view is not usable"
        ));
    }
    Ok(*s)
}

/// What to draw now, and the drawings as version.json then has them.
pub fn next(
    asset: &Path,
    v: Option<&Version>,
    first_seed: u64,
    rest: bool,
) -> crate::Result<(Vec<Sheet>, Drawings)> {
    let mut d = match v {
        Some(v) => still_open(v)?.clone(),
        None => Drawings::default(),
    };
    if let Some(v) = v {
        let left: Vec<Sheet> = list(asset, v)
            .iter()
            .filter(|l| !l.done)
            .map(|l| Sheet {
                k: l.k,
                seed: l.seed,
            })
            .collect();
        if rest && !left.is_empty() {
            return Ok((left, d));
        }
        // one that never came out is not shown, so its number is free again
        d.asked.retain(|s| !left.contains(s));
    }
    let mut now = vec![];
    while now.len() < FOUR {
        let seed = if d.asked.is_empty() {
            first_seed
        } else {
            random_seed()
        };
        if d.asked.iter().any(|s| s.seed == seed) {
            continue;
        }
        let k = d.asked.iter().map(|s| s.k).max().unwrap_or(0) + 1;
        d.asked.push(Sheet { k, seed });
        now.push(Sheet { k, seed });
    }
    Ok((now, d))
}

/// bin/make-asset's `--draw`.
pub fn argument(sheets: &[Sheet]) -> String {
    let each: Vec<String> = sheets
        .iter()
        .map(|s| format!("{}:{}", s.k, s.seed))
        .collect();
    each.join(",")
}

/// Put drawing `k` where the build reads it, whole or not at all, and the drawings' log beside them (the build writes its
/// own). A copy, so nothing a later run writes reaches the drawing he picked from; on APFS it costs no space.
pub fn put_in_place(asset: &Path, n: u32, k: u32) -> crate::Result<()> {
    let dir = versions::dir_of(asset, n);
    let (tmp, to) = (dir.join(".concept"), dir.join("concept"));
    let _ = std::fs::remove_dir_all(&tmp);
    let _ = std::fs::remove_dir_all(&to);
    versions::copy_tree(&folder(asset, n, k), &tmp, &to, &[])
        .and_then(|()| std::fs::rename(&tmp, &to))
        .map_err(|e| {
            let _ = std::fs::remove_dir_all(&tmp);
            format!("{}: {e}", to.display())
        })?;
    let _ = std::fs::rename(dir.join("run.log"), dir.join(FOLDER).join("run.log"));
    Ok(())
}
