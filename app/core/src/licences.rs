//! Accept records: `licences-accepted.json` beside the app settings (docs/generator.md 5.1). Written only by
//! `accept_licence`, never by `save_settings`. A record is valid while the registry still lists the same licence
//! text (by sha256) and the bundled text still hashes to it.
use crate::models::{self, Model};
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

/// Record that the user accepted `m`'s licence text, shown to them with hash `sha256`. Refused when that hash is not
/// the registry's current one, or the bundled text does not hash to it.
pub fn accept(path: &Path, root: &Path, m: &Model, sha256: &str) -> crate::Result<AcceptRecord> {
    if sha256 != m.licence.sha256 {
        return Err(format!(
            "{}: that is not the licence text Pipeline lists now; read it again",
            m.name
        ));
    }
    models::licence_text(root, m)?;
    let mut all = Accepted::load(path)?;
    let rec = AcceptRecord {
        model: m.id.clone(),
        licence_sha256: sha256.to_string(),
        accepted_at: crate::versions::now(),
    };
    all.accepted.retain(|r| r.model != m.id);
    all.accepted.push(rec.clone());
    if let Some(dir) = path.parent() {
        std::fs::create_dir_all(dir).map_err(|e| format!("{}: {e}", dir.display()))?;
    }
    crate::versions::write_json(path, &all)?;
    Ok(rec)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::models::tests::fixture;

    #[test]
    fn accept_checks_the_hash_and_a_changed_text_invalidates() {
        let d = tempfile::tempdir().unwrap();
        let root = d.path().join("repo");
        let mut m = fixture(&root, "dino", "terms v1\n", &[("a", b"x")]);
        let file = path_for(&d.path().join("cfg/settings.json"));
        assert_eq!(file, d.path().join("cfg/licences-accepted.json"));
        assert!(!valid(&root, &m, None));
        // a wrong or stale hash is refused, and nothing is written
        assert!(accept(&file, &root, &m, &"0".repeat(64)).is_err());
        assert!(!file.exists());
        let r = accept(&file, &root, &m, &m.licence.sha256.clone()).unwrap();
        assert_eq!(r.model, "dino");
        assert!(r.accepted_at.ends_with('Z'));
        let all = Accepted::load(&file).unwrap();
        assert!(valid(&root, &m, all.record("dino")));
        // accepting again replaces the record
        accept(&file, &root, &m, &m.licence.sha256.clone()).unwrap();
        assert_eq!(Accepted::load(&file).unwrap().accepted.len(), 1);
        // the registry lists a new text: the old record no longer counts
        let old = m.clone();
        std::fs::write(root.join(&m.licence.text), "terms v2\n").unwrap();
        m.licence.sha256 = models::sha256_hex(b"terms v2\n");
        assert!(!valid(&root, &m, all.record("dino")));
        // the bundled text was changed under an unchanged registry: no longer valid either
        assert!(!valid(&root, &old, all.record("dino")));
        assert!(accept(&file, &root, &old, &old.licence.sha256).is_err());
    }

    #[test]
    fn a_broken_record_file_is_an_error() {
        let d = tempfile::tempdir().unwrap();
        let f = d.path().join(FILE);
        std::fs::write(&f, "{nope").unwrap();
        assert!(Accepted::load(&f).is_err());
    }
}
