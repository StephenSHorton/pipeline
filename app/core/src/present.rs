//! `present` (docs/decisions.md D58): an agent puts one or more models in front of the person, each before and now side by
//! side, playing their clip together. A model is a finished version, an open edit session (as it is now, or at a point it
//! passed) or a .glb file. The app copies every one as it is asked, so the presentation still works after the session
//! closes or the file goes.
//!
//! ```text
//! <beside the settings>/presented/<id>/
//!     present.json   the title, who asked, and each item's files
//!     1-before.glb, 1-now.glb, 2-now.glb ...
//! ```
//!
//! It follows `show` (D19): it comes forward, unless the person is typing a note; then it waits as one line under the top
//! bar. It stays pending until the UI dismisses it, so a window that opens later still finds it, also after a restart.
use crate::api::{Ctx, Refusal};
use crate::edit;
use crate::explain::{Act, Ask, Kind, Mark, Round, Said, one};
use crate::service::Service;
use crate::state;
use crate::versions::{self, VersionState};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::Mutex;

/// One model of an item: the app's own copy.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Shown {
    /// Its file in the presentation's folder (`1-now.glb`).
    pub file: String,
    /// What it is, in words: "Version 3", "edited from Version 2", or the file's name.
    pub what: String,
    /// Its clips, in the file's order.
    pub clips: Vec<String>,
    /// The way it faces, when the asset.json beside it says so: the Half view keeps the skin of its right side (D77).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub front: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Item {
    pub name: String,
    pub before: Option<Shown>,
    pub now: Shown,
    /// The clip to play first. None: neither model has one.
    pub clip: Option<String>,
    /// One plain line under its name: what changed (D79).
    #[serde(default)]
    pub say: Option<String>,
    #[serde(default)]
    pub ask: Option<Ask>,
}

/// A presentation as the UI gets it, and as present.json keeps it.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Presented {
    pub id: String,
    pub title: String,
    pub by: String,
    pub at: String,
    /// True: the person was typing a note, so it waits for "Show me". False: the app came forward with it.
    pub held: bool,
    /// The earlier presentation it took the place of.
    #[serde(default)]
    pub replaces: Option<String>,
    pub items: Vec<Item>,
    // ---- D79; a present.json from before it has none of these ----
    /// Counts every change of what is kept here, so a window takes the newest of two answers.
    #[serde(default)]
    pub rev: u64,
    /// The heat map it opens with. None: off.
    #[serde(default)]
    pub heat: Option<Kind>,
    /// About the whole presentation.
    #[serde(default)]
    pub ask: Option<Ask>,
    /// In the order of their numbers.
    #[serde(default)]
    pub marks: Vec<Mark>,
    /// Said with no mark, oldest first.
    #[serde(default)]
    pub talk: Vec<Said>,
    #[serde(default = "one")]
    pub round: u32,
    /// The thread's rounds that are still kept, oldest first, this one too. Found as it is read.
    #[serde(default)]
    pub rounds: Vec<Round>,
    /// The next round, once there is one: this one can then only be read.
    #[serde(default)]
    pub replaced_by: Option<String>,
    /// An agent waits for the person's word now (`wait_presentation`). Found as it is read.
    #[serde(default)]
    pub listening: bool,
    /// The last thing the person did (`Act::seq`), and the last an agent was told of.
    #[serde(default)]
    pub said: u64,
    #[serde(default)]
    pub heard: u64,
}

/// present.json: the presentation, and whether it still waits to be opened.
#[derive(Clone, Serialize, Deserialize)]
struct Kept {
    #[serde(flatten)]
    shown: Presented,
    pending: bool,
    /// What the person did, for `wait_presentation` (D79).
    #[serde(default)]
    log: Vec<Act>,
    /// The highest number a mark has had, removed ones and earlier rounds' too: no number is given twice.
    #[serde(default)]
    last_mark: u32,
}

/// At most this many are kept; the oldest go first.
const KEEP: usize = 20;
const FILE: &str = "present.json";

/// The presentations, oldest first, and the folder their models are in.
pub struct Presents {
    dir: PathBuf,
    kept: Mutex<Vec<Kept>>,
}

impl Presents {
    pub fn load(dir: &Path) -> Presents {
        let mut kept: Vec<Kept> = vec![];
        for e in std::fs::read_dir(dir).into_iter().flatten().flatten() {
            let name = e.file_name().to_string_lossy().into_owned();
            if name.starts_with(".new-") {
                // the app stopped while it was being copied
                let _ = std::fs::remove_dir_all(e.path());
                continue;
            }
            if let Some(k) = std::fs::read(e.path().join(FILE))
                .ok()
                .and_then(|b| serde_json::from_slice::<Kept>(&b).ok())
                .filter(|k| k.shown.id == name)
            {
                kept.push(k);
            }
        }
        kept.sort_by(|a, b| a.shown.at.cmp(&b.shown.at));
        Presents {
            dir: dir.to_path_buf(),
            kept: Mutex::new(kept),
        }
    }

    pub fn pending(&self) -> Vec<Presented> {
        let k = self.kept.lock().unwrap();
        k.iter()
            .filter(|k| k.pending)
            .map(|k| k.shown.clone())
            .collect()
    }

    pub fn read(&self, id: &str) -> crate::Result<Presented> {
        let k = self.kept.lock().unwrap();
        k.iter()
            .find(|k| k.shown.id == id)
            .map(|k| k.shown.clone())
            .ok_or_else(|| gone(id))
    }

    /// The person opened it, or does not want it now. Its models stay until newer ones push it out.
    pub fn dismiss(&self, id: &str) -> crate::Result<()> {
        let mut all = self.kept.lock().unwrap();
        let k = all
            .iter_mut()
            .find(|k| k.shown.id == id)
            .ok_or_else(|| gone(id))?;
        k.pending = false;
        versions::write_json(&self.dir.join(id).join(FILE), k)
    }

    /// One of its models. Only the files it lists: `rel` is never read as a path.
    pub fn file(&self, id: &str, rel: &str) -> crate::Result<Vec<u8>> {
        let p = self.read(id)?;
        p.items
            .iter()
            .flat_map(|i| i.before.iter().chain([&i.now]))
            .find(|s| s.file == rel)
            .ok_or_else(|| format!("the presentation {id} has no model {rel}"))?;
        let f = self.dir.join(id).join(rel);
        std::fs::read(&f).map_err(|e| format!("{}: {e}", f.display()))
    }

    /// May `by` put a new one in the place of `id`?
    fn replaceable(&self, id: &str, by: &str) -> Result<(), Refusal> {
        let k = self.kept.lock().unwrap();
        let mine = || {
            k.iter()
                .filter(|k| k.shown.by == by)
                .map(|k| k.shown.id.clone())
                .collect()
        };
        match k.iter().find(|k| k.shown.id == id) {
            None => Err(Refusal::with(
                format!("replace: {}; leave replace out to show a new one", gone(id)),
                mine(),
            )),
            Some(o) if o.shown.by != by => Err(Refusal::with(
                format!(
                    "replace: the presentation \"{id}\" is {}'s, not yours ({by})",
                    o.shown.by
                ),
                mine(),
            )),
            Some(_) => Ok(()),
        }
    }

    /// Put the copied folder `new` in place, in place of `replace` when there is one.
    fn keep(&self, shown: &Presented, new: &Path, replace: Option<&str>) -> crate::Result<()> {
        let mut all = self.kept.lock().unwrap();
        let k = Kept {
            shown: shown.clone(),
            pending: true,
            log: vec![],
            last_mark: 0,
        };
        versions::write_json(&new.join(FILE), &k)?;
        let to = self.dir.join(&shown.id);
        std::fs::rename(new, &to).map_err(|e| format!("{}: {e}", to.display()))?;
        all.push(k);
        let over = all.len().saturating_sub(KEEP);
        let mut n = 0;
        all.retain(|k| {
            n += 1;
            let stays = n > over && Some(k.shown.id.as_str()) != replace;
            if !stays {
                let _ = std::fs::remove_dir_all(self.dir.join(&k.shown.id));
            }
            stays
        });
        Ok(())
    }
}

fn gone(id: &str) -> String {
    format!("no presentation \"{id}\" (a newer one took its place, or it was cleared away)")
}

/// What a GLB holds that decides whether it can be presented: its clips. Refuses one the screen could not draw.
fn clips_of(glb: &Path) -> crate::Result<Vec<String>> {
    let b = std::fs::read(glb).map_err(|e| format!("{}: {e}", glb.display()))?;
    let j = crate::glb::json(&b)?;
    let says = u32::from_le_bytes([b[8], b[9], b[10], b[11]]);
    if (b.len() as u64) < u64::from(says) {
        return Err("the file is cut short".into());
    }
    let list = |k: &str| j[k].as_array().cloned().unwrap_or_default();
    if list("meshes").is_empty() {
        return Err("it has no model in it".into());
    }
    let outside = list("buffers")
        .iter()
        .chain(&list("images"))
        .any(|x| x["uri"].as_str().is_some_and(|u| !u.starts_with("data:")));
    if outside {
        return Err("it keeps its textures or shape in other files; save it as one .glb".into());
    }
    if let Some(x) = list("extensionsRequired")
        .iter()
        .filter_map(Value::as_str)
        .find(|x| {
            [
                "KHR_draco_mesh_compression",
                "EXT_meshopt_compression",
                "KHR_texture_basisu",
            ]
            .contains(x)
        })
    {
        return Err(format!(
            "it is packed with {x}, which the app cannot draw; save it without compression"
        ));
    }
    if !crate::glb::whole(&j, &b) {
        return Err("the file is damaged: parts of its model are not in it".into());
    }
    Ok(list("animations")
        .iter()
        .enumerate()
        // unnamed: as three.js's GLTFLoader names it, so the screen finds it
        .map(|(i, a)| {
            a["name"]
                .as_str()
                .filter(|n| !n.is_empty())
                .map_or_else(|| format!("animation_{i}"), str::to_string)
        })
        .collect())
}

/// A session's model copied out, still to be written as a GLB.
struct ToPack {
    whose: String,
    model: PathBuf,
    glb: PathBuf,
    /// skin, inside, half (D61) or cut (D64).
    show: String,
}

/// What a side is, in words, and the way it faces.
type Taken = (String, Option<String>);

/// Copy the model `r` names to `glb`, or its session's model beside it for `pack`. Answers what it is.
fn take(
    svc: &Service,
    r: &Value,
    whose: &str,
    glb: &Path,
    pack: &mut Vec<ToPack>,
) -> Result<Taken, Refusal> {
    let text = |k: &str| r[k].as_str().filter(|s| !s.is_empty());
    let forms = || {
        [
            "{asset, n}",
            "{session}",
            "{session, at}",
            "{session, back}",
            "{file}",
        ]
        .map(str::to_string)
        .to_vec()
    };
    let ways = ["asset", "session", "file"]
        .iter()
        .filter(|k| !r[**k].is_null())
        .count();
    if ways != 1 {
        return Err(Refusal::with(
            "name the model one way: a version, an edit session or a file",
            forms(),
        ));
    }
    if r["asset"].is_null() != r["n"].is_null() {
        return Err(Refusal::with("a version is its asset and its n", forms()));
    }
    if r["session"].is_null() && !(r["at"].is_null() && r["back"].is_null()) {
        return Err(Refusal::with(
            "at and back are for an edit session",
            forms(),
        ));
    }
    if !r["at"].is_null() && !r["back"].is_null() {
        return Err(Refusal::with("give at or back, not both", forms()));
    }
    if r["session"].is_null() && !r["show"].is_null() {
        return Err(Refusal::with(
            "show (skin, inside, half or cut) is for an edit session",
            forms(),
        ));
    }
    let copy = |from: &Path| {
        std::fs::copy(from, glb)
            .map(|_| ())
            .map_err(|e| Refusal::new(format!("{} could not be copied: {e}", from.display())))
    };
    if let Some(a) = text("asset") {
        let asset = Service::asset_dir(a)?;
        let n = r["n"].as_u64().unwrap_or(0) as u32;
        let all = versions::list(&asset);
        let done = || {
            all.iter()
                .filter(|v| v.version.state == VersionState::Done)
                .map(|v| v.version.n.to_string())
                .collect::<Vec<_>>()
        };
        let e = all
            .iter()
            .find(|v| v.version.n == n)
            .ok_or_else(|| Refusal::with(format!("{a} has no Version {n}"), done()))?;
        if e.version.state != VersionState::Done {
            return Err(Refusal::with(
                format!("Version {n} is not finished"),
                done(),
            ));
        }
        let st = svc.get_settings();
        let settings = state::merged_settings_from(
            &versions::settings_file(&asset, e),
            st.flow_json().as_deref(),
        )
        .0;
        let master = edit::master_in(&asset.join(&e.dir), &state::stem_of(&asset, &settings))
            .ok_or_else(|| Refusal::new(format!("Version {n} has no finished model")))?;
        // kept with its inside parts, it is shown from the file that has them, so the person can look under the skin (D77)
        let both = master.with_file_name(state::WITH_INSIDE);
        copy(if both.is_file() { &both } else { &master })?;
        return Ok((format!("Version {n}"), state::front_beside(&master)));
    }
    if let Some(id) = text("session") {
        let model = glb.with_extension("model");
        let words = edit::copy_model(svc, id, r["at"].as_str(), r["back"].as_u64(), &model)?;
        pack.push(ToPack {
            whose: whose.to_string(),
            model,
            glb: glb.to_path_buf(),
            show: text("show").unwrap_or("skin").to_string(),
        });
        let words = match text("show") {
            Some("half") => format!("{words}, half open"),
            Some("cut") => format!("{words}, limbs cut off"),
            Some("inside") => format!("{words}, inside parts"),
            _ => words,
        };
        return Ok((words, None));
    }
    let f = PathBuf::from(text("file").ok_or("the model's name is empty")?);
    if !f.is_absolute() {
        return Err(Refusal::new(format!(
            "{} is not an absolute path",
            f.display()
        )));
    }
    if !f.extension().is_some_and(|x| x.eq_ignore_ascii_case("glb")) {
        return Err(Refusal::new(format!("{} is not a .glb file", f.display())));
    }
    if !f.is_file() {
        return Err(Refusal::new(format!("no such file: {}", f.display())));
    }
    copy(&f)?;
    let name = f.file_name().unwrap_or_default().to_string_lossy();
    Ok((name.into_owned(), state::front_beside(&f)))
}

/// Write the sessions' models as GLBs, all in one run of `stages/edit/pack.py`.
fn pack_all(svc: &Service, list: &[ToPack]) -> Result<(), Refusal> {
    if list.is_empty() {
        return Ok(());
    }
    let st = svc.get_settings();
    let root = st
        .pipeline_root()
        .ok_or("set the Pipeline checkout in Settings: the edit tools live there")?;
    let mut c = Command::new(st.python());
    c.arg("-B")
        .arg(root.join("stages/edit/pack.py"))
        .arg("--glb");
    for p in list {
        c.arg(&p.model).arg(&p.glb);
    }
    if list.iter().any(|p| p.show != "skin") {
        let shows: Vec<&str> = list.iter().map(|p| p.show.as_str()).collect();
        c.arg("--show").arg(shows.join(","));
    }
    let out = c
        .envs(st.tool_env())
        .current_dir(&root)
        .output()
        .map_err(|e| format!("the edit session's model could not be written: {e}"))?;
    let said = String::from_utf8_lossy(&out.stdout);
    let mut lines = said.lines();
    for p in list {
        let v: Value = lines
            .next()
            .and_then(|l| serde_json::from_str(l).ok())
            .unwrap_or_default();
        if v["ok"] != true || !p.glb.is_file() {
            let err = String::from_utf8_lossy(&out.stderr);
            let why = v["error"]
                .as_str()
                .or_else(|| err.lines().rfind(|l| !l.trim().is_empty()))
                .unwrap_or("it said nothing");
            return Err(Refusal::new(format!(
                "{}: the session's model could not be written: {why}",
                p.whose
            )));
        }
        let _ = std::fs::remove_dir_all(&p.model);
    }
    Ok(())
}

pub fn present(svc: &Service, a: &Value, ctx: &Ctx) -> Result<Value, Refusal> {
    let line = |v: &Value| v.as_str().unwrap_or("").trim().to_string();
    let title = line(&a["title"]);
    if title.is_empty() {
        return Err("the title is empty: say what this shows in a few words".into());
    }
    let by = Some(line(&a["by"]))
        .filter(|b| !b.is_empty())
        .unwrap_or_else(|| "An agent".into());
    // D79, to build: until then a call that asks for them is refused, not half done
    let asks = |v: &Value, keys: &[&str]| keys.iter().any(|k| !v[*k].is_null());
    let list = a["items"].as_array().map(Vec::as_slice).unwrap_or(&[]);
    if asks(a, &["ask", "heat"]) || list.iter().any(|i| asks(i, &["say", "ask", "marks"])) {
        return Err("say, ask, marks and heat are not built yet".into());
    }
    let replace = a["replace"].as_str();
    if let Some(id) = replace {
        svc.presents.replaceable(id, &by)?;
    }
    let id = format!("p-{:010x}", crate::make::random_seed() & 0xff_ffff_ffff);
    let new = svc.presents.dir.join(format!(".new-{id}"));
    std::fs::create_dir_all(&new).map_err(|e| format!("{}: {e}", new.display()))?;
    let built = items(svc, a, &new).and_then(|items| {
        let p = Presented {
            id,
            title,
            by,
            at: versions::now(),
            held: svc.shows.typing(),
            replaces: replace.map(str::to_string),
            items,
            rev: 0,
            heat: None,
            ask: None,
            marks: vec![],
            talk: vec![],
            round: 1,
            rounds: vec![],
            replaced_by: None,
            listening: false,
            said: 0,
            heard: 0,
        };
        svc.presents.keep(&p, &new, replace)?;
        Ok(p)
    });
    let p = built.inspect_err(|_| {
        let _ = std::fs::remove_dir_all(&new);
    })?;
    ctx.sink.present(&p);
    serde_json::to_value(p).map_err(|e| Refusal::new(e.to_string()))
}

/// Every item's models, copied into `new`. The first thing wrong refuses the whole, naming the item and its side.
fn items(svc: &Service, a: &Value, new: &Path) -> Result<Vec<Item>, Refusal> {
    let list = a["items"].as_array().map(Vec::as_slice).unwrap_or(&[]);
    let mut pack = vec![];
    let mut taken = vec![];
    for (i, it) in list.iter().enumerate() {
        let name = it["name"].as_str().unwrap_or("").trim().to_string();
        if name.is_empty() {
            return Err(Refusal::new(format!("item {} has an empty name", i + 1)));
        }
        let mut side = |k: &str| -> Result<Option<(String, Taken)>, Refusal> {
            if it[k].is_null() {
                return Ok(None);
            }
            let (file, whose) = (format!("{}-{k}.glb", i + 1), format!("{name}, {k}"));
            take(svc, &it[k], &whose, &new.join(&file), &mut pack)
                .map(|what| Some((file, what)))
                .map_err(|r| Refusal::with(format!("{whose}: {}", r.error), r.valid))
        };
        let before = side("before")?;
        let now = side("now")?.ok_or_else(|| Refusal::new(format!("{name} needs a now")))?;
        taken.push((name, before, now, it["clip"].as_str()));
    }
    pack_all(svc, &pack)?;
    let mut out = vec![];
    for (name, before, now, clip) in taken {
        let read = |k: &str, (file, (what, front)): (String, Taken)| {
            clips_of(&new.join(&file))
                .map(|clips| Shown {
                    file,
                    what: what.clone(),
                    clips,
                    front,
                })
                .map_err(|e| Refusal::new(format!("{name}, {k}: {what} cannot be shown: {e}")))
        };
        let before = before.map(|b| read("before", b)).transpose()?;
        let now = read("now", now)?;
        let theirs = before.as_ref().map(|b| b.clips.as_slice()).unwrap_or(&[]);
        let clip = match clip {
            Some(c) if now.clips.iter().chain(theirs).any(|x| x == c) => Some(c.to_string()),
            Some(c) => {
                let mut valid = now.clips.clone();
                valid.extend(theirs.iter().filter(|x| !now.clips.contains(x)).cloned());
                return Err(Refusal::with(
                    if valid.is_empty() {
                        format!("{name} has no clips, so no \"{c}\": leave clip out")
                    } else {
                        format!("{name} has no clip \"{c}\"")
                    },
                    valid,
                ));
            }
            // the first both have, else the first there is
            None => now
                .clips
                .iter()
                .find(|c| theirs.contains(c))
                .or(now.clips.first())
                .or(theirs.first())
                .cloned(),
        };
        out.push(Item {
            name,
            before,
            now,
            clip,
            say: None,
            ask: None,
        });
    }
    Ok(out)
}

#[cfg(test)]
#[path = "present_tests.rs"]
mod tests;
