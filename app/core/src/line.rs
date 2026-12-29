//! The line of makes that wait (docs/decisions.md D30, change 8). Makes still run strictly one at a time: this only keeps
//! what to make next, as requests. No asset and no version folder exists for a waiting make, so a version's number is
//! given when it starts, and taking one out of the line undoes nothing on disk.
//!
//! The rules, all in `service.rs` (`submit`, `pump`):
//! - a make starts at once when nothing runs and nothing waits; else it goes to the end of the line;
//! - when a make ends, however it ends (done, failed, stopped, no agent), the next in line starts;
//! - one that cannot start (its models are gone, its asset folder is gone) stays in the line with the reason and waits to
//!   be started or removed; the one after it starts instead;
//! - the line is written beside the app settings (`line.json`), so nothing is lost when the app closes. After a restart
//!   nothing starts by itself: what was waiting is kept and waits for the person to start it or remove it.
use crate::draws::Draw;
use crate::make::{MakeRequest, More};
use crate::runner::Sink;
use crate::versions;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::path::{Path, PathBuf};
use std::sync::Arc;

/// Beside the app settings.
pub const FILE: &str = "line.json";
/// Beside it: copies of the files dropped for makes that wait, so one that is moved meanwhile is still there.
pub const KEPT: &str = "line";

/// What a waiting make is.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
#[allow(clippy::large_enum_variant)] // a handful of these at most
pub enum Want {
    /// A new asset, from the Make field's words or file.
    Asset {
        input: String,
        set: Option<String>,
        size: Option<Value>,
        /// Draw four and wait for a pick (D74).
        #[serde(default)]
        draw_four: bool,
    },
    /// A new version of an asset.
    Version {
        request: MakeRequest,
        #[serde(default)]
        more: More,
    },
}

#[derive(Debug, Clone, Serialize, Deserialize)]
struct Kept {
    id: String,
    want: Want,
    since: String,
}

#[derive(Clone)]
pub struct Item {
    pub id: String,
    pub want: Want,
    /// When it was put in line (ISO 8601, UTC).
    pub since: String,
    /// It waits for the person, not for its turn: it was in line when the app closed, or it could not start.
    pub held: bool,
    /// Why it could not start.
    pub problem: Option<String>,
    pub sink: Option<Arc<dyn Sink>>,
}

/// One waiting make, as `waiting_makes` lists it and `line-event` sends it.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Waiting {
    pub id: String,
    /// The asset folder; null for a new asset, which has none yet.
    pub asset: Option<String>,
    /// The asset folder's name, or the words or the file name a new asset is made from.
    pub name: String,
    pub note: Option<String>,
    /// The version it starts from.
    pub from: Option<u32>,
    /// The version it tries again.
    pub again: Option<u32>,
    /// `again` has its note read into itself: no new version comes of it.
    pub reads: bool,
    /// It draws four drawings to pick from (D74).
    pub draws: bool,
    /// It builds version `again` from this drawing.
    pub pick: Option<u32>,
    pub size: Option<Value>,
    pub by: String,
    pub since: String,
    pub held: bool,
    pub problem: Option<String>,
}

fn last(p: &str) -> String {
    Path::new(p)
        .file_name()
        .map(|n| n.to_string_lossy().into_owned())
        .unwrap_or_else(|| p.to_string())
}

impl Item {
    pub fn view(&self) -> Waiting {
        let w = Waiting {
            id: self.id.clone(),
            asset: None,
            name: String::new(),
            note: None,
            from: None,
            again: None,
            reads: false,
            draws: false,
            pick: None,
            size: None,
            by: "you".into(),
            since: self.since.clone(),
            held: self.held,
            problem: self.problem.clone(),
        };
        match &self.want {
            Want::Asset {
                input,
                size,
                draw_four,
                ..
            } => Waiting {
                draws: *draw_four,
                name: if Path::new(input).is_absolute() {
                    last(input)
                } else {
                    input.clone()
                },
                size: size.clone(),
                ..w
            },
            Want::Version { request: r, more } => Waiting {
                asset: Some(r.asset.clone()),
                name: last(&r.asset),
                note: r.note.clone().filter(|n| !n.trim().is_empty()),
                from: r.from,
                again: more.again.or(more.at()),
                reads: more.resume.is_some(),
                draws: matches!(more.draw, Some(Draw::More { .. })),
                pick: match more.draw {
                    Some(Draw::Pick { k, .. }) => Some(k),
                    _ => None,
                },
                size: r.size.clone(),
                by: r.by.clone().unwrap_or(w.by.clone()),
                ..w
            },
        }
    }
}

/// The line and its file. Every change is written before it is told.
pub struct Line {
    dir: PathBuf,
    pub items: Vec<Item>,
    next: u64,
}

impl Line {
    /// What was waiting when the app closed, held. A file that cannot be read is put aside, not written over.
    pub fn load(dir: &Path) -> Line {
        let f = dir.join(FILE);
        let kept: Vec<Kept> = match std::fs::read_to_string(&f) {
            Err(_) => vec![],
            Ok(t) => serde_json::from_str(&t).unwrap_or_else(|e| {
                eprintln!("{}: {e}", f.display());
                let _ = std::fs::rename(&f, dir.join("line.unread.json"));
                vec![]
            }),
        };
        let items: Vec<Item> = kept
            .into_iter()
            .map(|k| Item {
                id: k.id,
                want: k.want,
                since: k.since,
                held: true,
                problem: None,
                sink: None,
            })
            .collect();
        Line {
            dir: dir.to_path_buf(),
            next: items
                .iter()
                .filter_map(|i| i.id.parse().ok())
                .max()
                .unwrap_or(0),
            items,
        }
    }

    pub fn save(&self) {
        let f = self.dir.join(FILE);
        if self.items.is_empty() {
            let _ = std::fs::remove_file(&f);
            return;
        }
        let kept: Vec<Kept> = self
            .items
            .iter()
            .map(|i| Kept {
                id: i.id.clone(),
                want: i.want.clone(),
                since: i.since.clone(),
            })
            .collect();
        let r = std::fs::create_dir_all(&self.dir)
            .map_err(|e| e.to_string())
            .and_then(|()| versions::write_json(&f, &kept));
        if let Err(e) = r {
            eprintln!("the line of makes could not be saved: {e}");
        }
    }

    pub fn views(&self) -> Vec<Waiting> {
        self.items.iter().map(Item::view).collect()
    }

    /// The next one whose turn it is.
    pub fn turn(&self) -> Option<usize> {
        self.items.iter().position(|i| !i.held)
    }

    /// Put a make in line, at the end or (`first`) at the front; returns its id. The very same make already waiting for
    /// its turn is not put in twice. A dropped file is copied, so it may be moved meanwhile.
    pub fn add(&mut self, want: Want, first: bool, sink: Arc<dyn Sink>) -> crate::Result<String> {
        let twice = self.items.iter().find(|i| {
            !i.held
                && match (&i.want, &want) {
                    (
                        Want::Version {
                            request: a,
                            more: m,
                        },
                        Want::Version {
                            request: b,
                            more: n,
                        },
                    ) => {
                        let whole = |r: &MakeRequest, more: &More| MakeRequest {
                            more: more.clone(),
                            ..r.clone()
                        };
                        whole(a, m).same(&whole(b, n))
                    }
                    _ => false,
                }
        });
        if let Some(i) = twice {
            return Ok(i.id.clone());
        }
        self.next += 1;
        let id = self.next.to_string();
        let want = match want {
            Want::Asset {
                input,
                set,
                size,
                draw_four,
            } => Want::Asset {
                input: self.keep(&id, &input)?,
                set,
                size,
                draw_four,
            },
            w => w,
        };
        let item = Item {
            id: id.clone(),
            want,
            since: versions::now(),
            held: false,
            problem: None,
            sink: Some(sink),
        };
        if first {
            self.items.insert(0, item);
        } else {
            self.items.push(item);
        }
        self.save();
        Ok(id)
    }

    /// A dropped file's copy for make `id` (`std::fs::copy` clones on APFS, so it costs no space there). Words stay words.
    fn keep(&self, id: &str, input: &str) -> crate::Result<String> {
        use crate::make::Route;
        let (Route::Glb(p) | Route::Picture(p)) = crate::make::route(input) else {
            return Ok(input.to_string());
        };
        let to = self.dir.join(KEPT).join(id);
        let file = to.join(p.file_name().unwrap_or_default());
        std::fs::create_dir_all(&to)
            .and_then(|()| std::fs::copy(&p, &file))
            .map_err(|e| format!("{}: {e}", p.display()))?;
        Ok(file.display().to_string())
    }

    /// Take its file's copy away: it was made, or taken out of the line.
    pub fn forget(&self, id: &str) {
        let _ = std::fs::remove_dir_all(self.dir.join(KEPT).join(id));
    }
}
