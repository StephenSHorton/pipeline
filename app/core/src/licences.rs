//! Accept records: `licences-accepted.json` beside the app settings (docs/generator.md 5.1). Written only by
//! `accept_licences` (the agreements screen's one "Accept all", D29), never by `save_settings`. A record is valid while
//! the registry still lists the same licence text (by sha256) and the bundled text still hashes to it.

use crate::models::{self, Model, Registry};
use serde::{Deserialize, Serialize};
use std::path::{Path, PathBuf};

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct AcceptRecord {
    pub model: String,
    pub licence_sha256: String,
    pub accepted_at: String,
}

#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
pub struct Accepted {
    #[serde(default)]
    pub accepted: Vec<AcceptRecord>,
}

pub const FILE: &str = "licences-accepted.json";

/// The record file for a settings file: beside it.
pub fn path_for(settings_path: &Path) -> PathBuf {
    settings_path.parent().unwrap_or(Path::new(".")).join(FILE)
}

impl Accepted {
    /// A missing file is no records; a broken one is an error (never silently treated as none and overwritten).
    pub fn load(path: &Path) -> crate::Result<Accepted> {
        match std::fs::read_to_string(path) {
            Ok(t) => serde_json::from_str(&t).map_err(|e| format!("{}: {e}", path.display())),
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(Accepted::default()),
            Err(e) => Err(format!("{}: {e}", path.display())),
        }
    }

    pub fn record(&self, model: &str) -> Option<&AcceptRecord> {
        self.accepted.iter().find(|r| r.model == model)
    }
}

/// Is this record good for the model as the registry lists it now, with the bundled text intact?
pub fn valid(root: &Path, m: &Model, r: Option<&AcceptRecord>) -> bool {
    r.is_some_and(|r| {
        r.model == m.id
            && r.licence_sha256 == m.licence.sha256
            && models::licence_text(root, m).is_ok()
    })
}

/// The models whose licence is not validly accepted, in registry order: what the agreements screen lists. An error when
/// one of their bundled texts is not the one the registry lists: it could be neither shown nor accepted.
pub fn due<'a>(root: &Path, reg: &'a Registry, acc: &Accepted) -> crate::Result<Vec<&'a Model>> {
    let mut out = vec![];
    for m in &reg.models {
        if !valid(root, m, acc.record(&m.id)) {
            models::licence_text(root, m)?;
            out.push(m);
        }
    }
    Ok(out)
}

/// One licence the screen listed: the model and the hash of the text it offered to read.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Agreed {
    pub id: String,
    pub sha256: String,
}

/// Record that the user accepted exactly these licences, all or nothing: refused, with nothing written, when the list is
/// empty or names a model twice, a model is not in the registry, a hash is not the registry's current one, or a bundled
/// text does not hash to it.
pub fn accept(
    path: &Path,
    root: &Path,
    reg: &Registry,
    list: &[Agreed],
) -> crate::Result<Vec<AcceptRecord>> {
    if list.is_empty() {
        return Err("no licence was named, so nothing was accepted".into());
    }
    let at = crate::versions::now();
    let mut recs: Vec<AcceptRecord> = vec![];
    for a in list {
        let m = reg.get(&a.id)?;
        if a.sha256 != m.licence.sha256 {
            return Err(format!(
                "{}: its licence changed since this list was made. Nothing was accepted",
                m.name
            ));
        }
        models::licence_text(root, m)?;
        if recs.iter().any(|r| r.model == m.id) {
            return Err(format!("{} is named twice. Nothing was accepted", m.name));
        }
        recs.push(AcceptRecord {
            model: m.id.clone(),
            licence_sha256: a.sha256.clone(),
            accepted_at: at.clone(),
        });
    }
    let mut all = Accepted::load(path)?;
    all.accepted
        .retain(|r| recs.iter().all(|n| n.model != r.model));
    all.accepted.extend(recs.iter().cloned());
    if let Some(dir) = path.parent() {
        std::fs::create_dir_all(dir).map_err(|e| format!("{}: {e}", dir.display()))?;
    }
    crate::versions::write_json(path, &all)?;
    Ok(recs)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::models::tests::{fixture, write_registry};

    fn agreed(m: &Model) -> Agreed {
        Agreed {
            id: m.id.clone(),
            sha256: m.licence.sha256.clone(),
        }
    }

    fn ids(v: Vec<&Model>) -> Vec<&str> {
        v.into_iter().map(|m| m.id.as_str()).collect()
    }

    #[test]
    fn accept_all_is_all_or_nothing() {
        let d = tempfile::tempdir().unwrap();
        let root = d.path().join("repo");
        let a = fixture(&root, "dino", "terms of dino\n", &[("a", b"x")]);
        let b = fixture(&root, "cut", "terms of cut\n", &[("b", b"y")]);
        let reg = write_registry(&root, vec![a.clone(), b.clone()]);
        let file = path_for(&d.path().join("cfg/settings.json"));
        assert_eq!(file, d.path().join("cfg/licences-accepted.json"));
        let due_now = |reg: &Registry| {
            ids(due(&root, reg, &Accepted::load(&file).unwrap()).unwrap())
                .into_iter()
                .map(str::to_string)
                .collect::<Vec<_>>()
        };
        assert_eq!(due_now(&reg), ["dino", "cut"]);
        // one bad line refuses the whole list, whatever comes before it, and nothing is written
        let stale = Agreed {
            sha256: "0".repeat(64),
            ..agreed(&b)
        };
        let gone = Agreed {
            id: "gone".into(),
            sha256: "0".repeat(64),
        };
        for (list, why) in [
            (vec![], "nothing was accepted"),
            (vec![agreed(&a), stale.clone()], "changed since"),
            (vec![agreed(&a), gone], "no model called gone"),
            (vec![agreed(&a), agreed(&b), agreed(&a)], "named twice"),
        ] {
            let e = accept(&file, &root, &reg, &list).unwrap_err();
            assert!(e.contains(why), "{e}");
            assert!(!file.exists());
        }
        // a bundled text that is not the listed one: cannot be listed or accepted
        std::fs::write(root.join(&b.licence.text), "other words\n").unwrap();
        assert!(due(&root, &reg, &Accepted::default()).is_err());
        assert!(accept(&file, &root, &reg, &[agreed(&a), agreed(&b)]).is_err());
        assert!(!file.exists());
        std::fs::write(root.join(&b.licence.text), "terms of cut\n").unwrap();

        let r = accept(&file, &root, &reg, &[agreed(&a), agreed(&b)]).unwrap();
        assert_eq!(
            r.iter().map(|r| r.model.as_str()).collect::<Vec<_>>(),
            ["dino", "cut"]
        );
        assert!(r.iter().all(|r| r.accepted_at.ends_with('Z')));
        assert_eq!(Accepted::load(&file).unwrap().accepted, r);
        assert!(due_now(&reg).is_empty());
        // a refused list leaves the records as they were, to the byte; accepting again replaces, never doubles
        let was = std::fs::read(&file).unwrap();
        assert!(accept(&file, &root, &reg, &[agreed(&a), stale]).is_err());
        assert_eq!(std::fs::read(&file).unwrap(), was);
        accept(&file, &root, &reg, &[agreed(&a)]).unwrap();
        assert_eq!(Accepted::load(&file).unwrap().accepted.len(), 2);
    }

    #[test]
    fn only_a_changed_text_or_a_new_model_is_due_again() {
        let d = tempfile::tempdir().unwrap();
        let root = d.path().join("repo");
        let a = fixture(&root, "dino", "terms v1\n", &[("a", b"x")]);
        let b = fixture(&root, "cut", "terms of cut\n", &[("b", b"y")]);
        let reg = write_registry(&root, vec![a.clone(), b.clone()]);
        let file = d.path().join(FILE);
        accept(&file, &root, &reg, &[agreed(&a), agreed(&b)]).unwrap();
        let acc = Accepted::load(&file).unwrap();
        // the text changed under an unchanged registry: no longer valid
        std::fs::write(root.join(&a.licence.text), "terms v2\n").unwrap();
        assert!(!valid(&root, &a, acc.record("dino")));
        // the registry lists the new text, and a model was added
        let mut a2 = a.clone();
        a2.licence.sha256 = models::sha256_hex(b"terms v2\n");
        let c = fixture(&root, "draw", "terms of draw\n", &[("c", b"z")]);
        let reg2 = write_registry(&root, vec![a2.clone(), b, c.clone()]);
        assert_eq!(ids(due(&root, &reg2, &acc).unwrap()), ["dino", "draw"]);
        // the hash the old screen showed is refused; the new ones settle it
        assert!(accept(&file, &root, &reg2, &[agreed(&a), agreed(&c)]).is_err());
        accept(&file, &root, &reg2, &[agreed(&a2), agreed(&c)]).unwrap();
        let acc = Accepted::load(&file).unwrap();
        assert!(due(&root, &reg2, &acc).unwrap().is_empty());
        assert_eq!(acc.accepted.len(), 3);
    }

    #[test]
    fn a_broken_record_file_is_an_error() {
        let d = tempfile::tempdir().unwrap();
        let f = d.path().join(FILE);
        std::fs::write(&f, "{nope").unwrap();
        assert!(Accepted::load(&f).is_err());
    }
}
