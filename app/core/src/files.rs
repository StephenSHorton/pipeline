//! Files inside the open asset folder: list them, read one. Paths from the front end are relative to the asset
//! folder and may not climb out of it (`..`, absolute paths). The folder's own inputs are often symlinks to
//! files elsewhere (the hen's photo.png, paint.glb, shape.glb), so a link is followed: the guard is on the path
//! the front end gives, not on where a link inside the folder points.
use serde::Serialize;
use std::path::{Component, Path, PathBuf};

#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Entry {
    pub rel: String,
    pub dir: bool,
    pub bytes: u64,
}

/// The asset-relative path, refused if it is absolute or climbs out.
pub fn inside(asset: &Path, rel: &str) -> crate::Result<PathBuf> {
    let r = Path::new(rel);
    if rel.is_empty()
        || r.is_absolute()
        || r.components()
            .any(|c| !matches!(c, Component::Normal(_) | Component::CurDir))
    {
        return Err(format!("not a path inside the asset folder: {rel}"));
    }
    Ok(asset.join(r))
}

pub fn read(asset: &Path, rel: &str) -> crate::Result<Vec<u8>> {
    let p = inside(asset, rel)?;
    std::fs::read(&p).map_err(|e| format!("{rel}: {e}"))
}

/// Everything under `sub` (the whole folder when empty), depth first, sorted, at most `limit` entries.
/// out/work (the delight step's scratch, thousands of files) is listed as a folder but not entered.
pub fn list(asset: &Path, sub: &str, limit: usize) -> crate::Result<Vec<Entry>> {
    let root = if sub.is_empty() {
        asset.to_path_buf()
    } else {
        inside(asset, sub)?
    };
    if !root.is_dir() {
        return Err(format!("no such folder in the asset: {sub}"));
    }
    let mut out = vec![];
    walk(asset, &root, limit, &mut out);
    Ok(out)
}

fn walk(asset: &Path, dir: &Path, limit: usize, out: &mut Vec<Entry>) {
    let mut kids: Vec<PathBuf> = std::fs::read_dir(dir)
        .into_iter()
        .flatten()
        .flatten()
        .map(|e| e.path())
        .collect();
    kids.sort();
    for p in kids {
        if out.len() >= limit {
            return;
        }
        let rel = p
            .strip_prefix(asset)
            .unwrap_or(&p)
            .to_string_lossy()
            .into_owned();
        let name = p
            .file_name()
            .map(|n| n.to_string_lossy().into_owned())
            .unwrap_or_default();
        if name.starts_with('.') {
            continue;
        }
        let md = std::fs::metadata(&p).ok();
        let dir = md.as_ref().is_some_and(|m| m.is_dir());
        out.push(Entry {
            rel: rel.clone(),
            dir,
            bytes: if dir {
                0
            } else {
                md.map(|m| m.len()).unwrap_or(0)
            },
        });
        // do not follow linked folders, and do not enter the delight scratch
        let linked = std::fs::symlink_metadata(&p).is_ok_and(|m| m.file_type().is_symlink());
        if dir && !linked && rel != "out/work" {
            walk(asset, &p, limit, out);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn refuses_paths_out_of_the_folder() {
        let a = Path::new("/a/hen");
        assert!(inside(a, "../cow/x.glb").is_err());
        assert!(inside(a, "out/../../x").is_err());
        assert!(inside(a, "/etc/passwd").is_err());
        assert!(inside(a, "").is_err());
        assert_eq!(
            inside(a, "out/hen.glb").unwrap(),
            PathBuf::from("/a/hen/out/hen.glb")
        );
    }

    #[test]
    fn lists_and_reads_through_links() {
        let d = tempfile::tempdir().unwrap();
        let a = d.path().join("hen");
        std::fs::create_dir_all(a.join("out/work/light")).unwrap();
        std::fs::write(d.path().join("elsewhere.png"), b"pic").unwrap();
        std::os::unix::fs::symlink(d.path().join("elsewhere.png"), a.join("photo.png")).unwrap();
        std::fs::write(a.join("out/hen.glb"), b"12345").unwrap();
        std::fs::write(a.join("out/work/light/a.png"), b"x").unwrap();
        std::fs::write(a.join(".hidden"), b"x").unwrap();
        let l = list(&a, "", 100).unwrap();
        let rels: Vec<_> = l.iter().map(|e| e.rel.as_str()).collect();
        assert_eq!(rels, ["out", "out/hen.glb", "out/work", "photo.png"]);
        assert_eq!(l[1].bytes, 5);
        assert_eq!(read(&a, "photo.png").unwrap(), b"pic");
        assert_eq!(list(&a, "", 2).unwrap().len(), 2);
        assert!(list(&a, "nope", 10).is_err());
    }
}
