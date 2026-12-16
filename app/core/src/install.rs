//! Installing models (docs/generator.md 5.3 to 5.5): adopt files already on this Mac when their sha256 matches the
//! registry, else download them (resumable, sha256-checked), one model at a time. What is installed is recorded in
//! `models-installed.json` beside the app settings; only this module writes it.
//!
//! Nothing here checks the accept: the service refuses `install_models` for a model without a valid accept record
//! before anything is queued.
use crate::models::{self, Model, ModelFile};
use crate::runner::Sink;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap, HashMap, VecDeque};
use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant, UNIX_EPOCH};

pub const FILE: &str = "models-installed.json";

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ModelState {
    Missing,
    Checking,
    Downloading,
    Ready,
    Failed,
    Cancelled,
}

/// Sent on the `model-event` channel: at most every 250 ms per model, and on every state change.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct ModelEvent {
    pub model: String,
    pub state: ModelState,
    pub file: Option<String>,
    pub done_bytes: u64,
    pub total_bytes: u64,
    pub message: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct FileRecord {
    pub path: String,
    pub size: u64,
    pub mtime: u64,
    pub sha256: String,
    pub verified_at: String,
}

#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
pub struct ModelRecord {
    /// By `<folder>/<dest>`.
    pub files: BTreeMap<String, FileRecord>,
}

pub type Installed = BTreeMap<String, ModelRecord>;

pub fn path_for(settings_path: &Path) -> PathBuf {
    settings_path.parent().unwrap_or(Path::new(".")).join(FILE)
}

/// A missing file is nothing installed; a broken one is an error.
pub fn load(path: &Path) -> crate::Result<Installed> {
    match std::fs::read_to_string(path) {
        Ok(t) => serde_json::from_str(&t).map_err(|e| format!("{}: {e}", path.display())),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(Installed::new()),
        Err(e) => Err(format!("{}: {e}", path.display())),
    }
}

fn mtime(md: &std::fs::Metadata) -> u64 {
    md.modified()
        .ok()
        .and_then(|t| t.duration_since(UNIX_EPOCH).ok())
        .map(|d| d.as_secs())
        .unwrap_or(0)
}

/// Where a model stands on disk.
#[derive(Debug, Clone, PartialEq)]
pub enum Readiness {
    /// Every file is recorded with the registry's hash and still has its recorded size and time.
    Ready,
    /// Recorded, but a file changed size or time (or is gone): it must be hashed again before use.
    Stale,
    Missing,
}

pub fn readiness(rec: &Installed, m: &Model) -> Readiness {
    let Some(r) = rec.get(&m.id) else {
        return Readiness::Missing;
    };
    let mut stale = false;
    for f in &m.files {
        let Some(e) = r.files.get(&f.key()) else {
            return Readiness::Missing;
        };
        if e.sha256 != f.sha256 {
            return Readiness::Missing; // the registry pins another file now
        }
        match std::fs::metadata(&e.path) {
            Ok(md) if md.len() == e.size && mtime(&md) == e.mtime => {}
            _ => stale = true,
        }
    }
    if stale {
        Readiness::Stale
    } else {
        Readiness::Ready
    }
}

/// `path` minus its trailing `dest`: the root its folder sits under.
pub fn root_of(path: &Path, dest: &str) -> PathBuf {
    let mut p = path.to_path_buf();
    for _ in dest.split('/') {
        p.pop();
    }
    p
}

/// The root of one of a model's folders, from its install record.
pub fn folder_root(rec: &Installed, m: &Model, folder: &str) -> Option<PathBuf> {
    let r = rec.get(&m.id)?;
    let f = m.files.iter().find(|f| f.folder == folder)?;
    r.files
        .get(&f.key())
        .map(|e| root_of(Path::new(&e.path), &f.dest))
}

/// The installed path of a folder's first file (a LoRA folder holds one file).
pub fn folder_file(rec: &Installed, m: &Model, folder: &str) -> Option<PathBuf> {
    let r = rec.get(&m.id)?;
    let f = m.files.iter().find(|f| f.folder == folder)?;
    r.files.get(&f.key()).map(|e| PathBuf::from(&e.path))
}

/// Where to look and where to put files.
#[derive(Debug, Clone)]
pub struct InstallConfig {
    /// `models_dir`: downloads go to `<models_dir>/<folder>/<dest>`.
    pub models_dir: PathBuf,
    /// Folders to look in first (`model_search`, plus the old `marigold_models`).
    pub search: Vec<PathBuf>,
    /// The Hugging Face cache's `hub` folder, if any.
    pub hf_hub: Option<PathBuf>,
    /// The registry's base_url, or PIPELINE_HF_BASE (tests only).
    pub base_url: String,
    /// `models-installed.json`.
    pub record_file: PathBuf,
    /// The DINOv3 licence text (checked against the registry), copied beside the installed `dinov3.gguf`.
    pub dinov3_licence: Option<String>,
    /// Only check files already on this Mac: a file that does not match is never downloaded (D29: accepting the
    /// licences starts no download).
    pub check_only: bool,
}

/// The Hugging Face cache's hub folder: `$HF_HOME/hub`, else `~/.cache/huggingface/hub`.
pub fn default_hf_hub() -> Option<PathBuf> {
    if let Some(h) = std::env::var_os("HF_HOME").filter(|h| !h.is_empty()) {
        return Some(PathBuf::from(h).join("hub"));
    }
    std::env::var_os("HOME").map(|h| PathBuf::from(h).join(".cache/huggingface/hub"))
}

/// Where a file might already be, in the order of 5.3.
fn candidates(f: &ModelFile, prev: Option<&FileRecord>, cfg: &InstallConfig) -> Vec<PathBuf> {
    let mut out = vec![];
    if let Some(p) = prev {
        out.push(PathBuf::from(&p.path));
    }
    out.push(cfg.models_dir.join(&f.folder).join(&f.dest));
    for s in &cfg.search {
        out.push(s.join(&f.dest));
        out.push(s.join(&f.folder).join(&f.dest));
    }
    if let Some(hub) = &cfg.hf_hub {
        out.push(
            hub.join(format!("models--{}", f.repo.replace('/', "--")))
                .join("snapshots")
                .join(&f.revision)
                .join(&f.path),
        );
    }
    let mut seen = std::collections::HashSet::new();
    out.retain(|p| seen.insert(p.clone()));
    out
}

/// Where a model's files seem to be on this Mac already: the root of its first file, when every file has a candidate of
/// the right size. Sizes only: nothing is read or hashed, so this may be asked before the accept. The install hashes
/// what it finds, and downloads what does not match.
pub fn seen_on_disk(rec: &Installed, m: &Model, cfg: &InstallConfig) -> Option<PathBuf> {
    let mut first = None;
    for f in &m.files {
        let prev = rec.get(&m.id).and_then(|r| r.files.get(&f.key()));
        let at = candidates(f, prev, cfg)
            .into_iter()
            .find(|c| std::fs::metadata(c).is_ok_and(|md| md.is_file() && md.len() == f.size))?;
        first.get_or_insert_with(|| {
            let tail = if at.ends_with(&f.dest) {
                &f.dest
            } else {
                &f.path
            };
            root_of(&at, tail)
        });
    }
    first
}

enum Outcome {
    Done,
    Cancelled,
    Failed(String),
}

/// Sends a model's events: every state change, and progress at most every 250 ms.
struct Reporter {
    model: String,
    total: u64,
    sink: Arc<dyn Sink>,
    live: Arc<Mutex<HashMap<String, Live>>>,
    last: Mutex<(ModelState, Instant)>,
}

/// What `list_models` shows for a model being installed (or that failed or was cancelled).
#[derive(Debug, Clone, PartialEq)]
pub struct Live {
    pub state: ModelState,
    pub done_bytes: u64,
    pub message: Option<String>,
}

impl Reporter {
    fn send(&self, state: ModelState, file: Option<&str>, done: u64, message: Option<String>) {
        let mut last = self.last.lock().unwrap();
        let changed = last.0 != state;
        if !changed && last.1.elapsed() < Duration::from_millis(250) {
            if let Some(l) = self.live.lock().unwrap().get_mut(&self.model) {
                l.done_bytes = done;
            }
            return;
        }
        *last = (state, Instant::now());
        drop(last);
        self.live.lock().unwrap().insert(
            self.model.clone(),
            Live {
                state,
                done_bytes: done,
                message: message.clone(),
            },
        );
        self.sink.model(ModelEvent {
            model: self.model.clone(),
            state,
            file: file.map(str::to_string),
            done_bytes: done,
            total_bytes: self.total,
            message,
        });
    }
}

/// sha256 of a file, reporting bytes as it goes. None: cancelled.
fn hash_file(
    p: &Path,
    cancel: &AtomicBool,
    mut on: impl FnMut(u64),
) -> std::io::Result<Option<String>> {
    let mut f = std::fs::File::open(p)?;
    let mut h = Sha256::new();
    let mut buf = vec![0u8; 1 << 20];
    let mut n = 0u64;
    loop {
        if cancel.load(Ordering::SeqCst) {
            return Ok(None);
        }
        let k = f.read(&mut buf)?;
        if k == 0 {
            break;
        }
        h.update(&buf[..k]);
        n += k as u64;
        on(n);
    }
    Ok(Some(models::hex(&h.finalize())))
}

// ring's provider has no post-quantum key exchange (rustls 0.23.48 deprecates it for that); aws-lc-rs would add
// OpenSSL-licensed code to a GPL build. Plain TLS 1.3/1.2 to Hugging Face is what is needed here.
#[allow(deprecated)]
fn agent() -> ureq::Agent {
    use ureq::tls::{RootCerts, TlsConfig, TlsProvider};
    ureq::Agent::config_builder()
        .tls_config(
            TlsConfig::builder()
                .provider(TlsProvider::Rustls)
                .root_certs(RootCerts::PlatformVerifier)
                .unversioned_rustls_crypto_provider(Arc::new(
                    rustls::crypto::ring::default_provider(),
                ))
                .build(),
        )
        .http_status_as_error(false)
        .timeout_connect(Some(Duration::from_secs(30)))
        .timeout_recv_response(Some(Duration::from_secs(60)))
        .timeout_per_read(Some(Duration::from_secs(120)))
        .build()
        .new_agent()
}

/// Download `url` into `dest` through `<dest>.part`, resuming a part left by a cut or a cancel. The hash runs over
/// the whole file; a mismatch deletes the part. Never sends an Authorization header.
fn download(
    url: &str,
    dest: &Path,
    f: &ModelFile,
    name: &str,
    cancel: &AtomicBool,
    mut on: impl FnMut(u64),
) -> Outcome {
    let part = PathBuf::from(format!("{}.part", dest.display()));
    if let Some(d) = part.parent()
        && let Err(e) = std::fs::create_dir_all(d)
    {
        return Outcome::Failed(format!("{name}: {}: {e}", d.display()));
    }
    let mut have = std::fs::metadata(&part).map(|m| m.len()).unwrap_or(0);
    if have > f.size {
        let _ = std::fs::remove_file(&part);
        have = 0;
    }
    let mut h = Sha256::new();
    if have > 0 {
        // the hash covers the whole file: read the part already on disk first
        match hash_into(&part, &mut h) {
            Ok(n) => have = n,
            Err(e) => return Outcome::Failed(format!("{name}: {}: {e}", part.display())),
        }
    }
    on(have);
    if have < f.size {
        let mut req = agent().get(url);
        if have > 0 {
            req = req.header("Range", format!("bytes={have}-"));
        }
        let resp = match req.call() {
            Ok(r) => r,
            Err(e) => return Outcome::Failed(format!("{name}: could not download: {e}")),
        };
        let status = resp.status().as_u16();
        let append = match status {
            206 if have > 0 => true,
            200 => false,
            416 => {
                // the server has no such range: start over next time
                let _ = std::fs::remove_file(&part);
                return Outcome::Failed(format!(
                    "{name}: the download could not resume; try again"
                ));
            }
            s => return Outcome::Failed(format!("{name}: the server answered {s}")),
        };
        if !append {
            have = 0;
            h = Sha256::new();
        }
        let out = std::fs::OpenOptions::new()
            .create(true)
            .write(true)
            .append(append)
            .truncate(!append)
            .open(&part);
        let mut out = match out {
            Ok(o) => o,
            Err(e) => return Outcome::Failed(format!("{name}: {}: {e}", part.display())),
        };
        let mut body = resp.into_body().into_reader();
        let mut buf = vec![0u8; 1 << 20];
        loop {
            if cancel.load(Ordering::SeqCst) {
                return Outcome::Cancelled; // the part stays for a later resume
            }
            let k = match body.read(&mut buf) {
                Ok(0) => break,
                Ok(k) => k,
                Err(e) => {
                    return Outcome::Failed(format!(
                        "{name}: the download stopped ({e}); try again to resume it"
                    ));
                }
            };
            if let Err(e) = out.write_all(&buf[..k]) {
                return Outcome::Failed(format!("{name}: {}: {e}", part.display()));
            }
            h.update(&buf[..k]);
            have += k as u64;
            if have > f.size {
                break;
            }
            on(have);
        }
        if let Err(e) = out.flush() {
            return Outcome::Failed(format!("{name}: {}: {e}", part.display()));
        }
        if have < f.size {
            return Outcome::Failed(format!(
                "{name}: the download stopped early; try again to resume it"
            ));
        }
    }
    if have != f.size || models::hex(&h.finalize()) != f.sha256 {
        let _ = std::fs::remove_file(&part);
        return Outcome::Failed(format!(
            "{name}: the downloaded file did not match (sha256); try again"
        ));
    }
    match std::fs::rename(&part, dest) {
        Ok(()) => Outcome::Done,
        Err(e) => Outcome::Failed(format!("{name}: {}: {e}", dest.display())),
    }
}

fn hash_into(p: &Path, h: &mut Sha256) -> std::io::Result<u64> {
    let mut f = std::fs::File::open(p)?;
    let mut buf = vec![0u8; 1 << 20];
    let mut n = 0u64;
    loop {
        let k = f.read(&mut buf)?;
        if k == 0 {
            return Ok(n);
        }
        h.update(&buf[..k]);
        n += k as u64;
    }
}

fn record_for(path: &Path, sha256: &str) -> crate::Result<FileRecord> {
    let md = std::fs::metadata(path).map_err(|e| format!("{}: {e}", path.display()))?;
    Ok(FileRecord {
        path: path.display().to_string(),
        size: md.len(),
        mtime: mtime(&md),
        sha256: sha256.to_string(),
        verified_at: crate::versions::now(),
    })
}

/// Put `src` at `dst` as a hard link (a copy across volumes). `src` is resolved first, so a Hugging Face cache
/// symlink links its blob, not the link.
fn link_or_copy(src: &Path, dst: &Path) -> crate::Result<()> {
    let real = src
        .canonicalize()
        .map_err(|e| format!("{}: {e}", src.display()))?;
    if let Some(d) = dst.parent() {
        std::fs::create_dir_all(d).map_err(|e| format!("{}: {e}", d.display()))?;
    }
    if dst.exists() || dst.is_symlink() {
        if dst.canonicalize().ok().as_deref() == Some(real.as_path()) {
            return Ok(());
        }
        std::fs::remove_file(dst).map_err(|e| format!("{}: {e}", dst.display()))?;
    }
    if std::fs::hard_link(&real, dst).is_ok() {
        return Ok(());
    }
    std::fs::copy(&real, dst)
        .map(|_| ())
        .map_err(|e| format!("{}: {e}", dst.display()))
}

fn install_one(m: &Model, cfg: &InstallConfig, cancel: &AtomicBool, rep: &Reporter) -> Outcome {
    let installed = match load(&cfg.record_file) {
        Ok(r) => r,
        Err(e) => return Outcome::Failed(e),
    };
    let prev = installed.get(&m.id).cloned().unwrap_or_default();
    let mut files: BTreeMap<String, FileRecord> = BTreeMap::new();
    let mut done = 0u64;
    let mut to_fetch = vec![];
    for f in &m.files {
        let key = f.key();
        let p = prev.files.get(&key).filter(|p| p.sha256 == f.sha256);
        let mut found = None;
        for c in candidates(f, p, cfg) {
            let Ok(md) = std::fs::metadata(&c) else {
                continue;
            };
            if !md.is_file() || md.len() != f.size {
                continue;
            }
            // recorded and unchanged since it was hashed: no need to hash again
            if let Some(p) = p
                && Path::new(&p.path) == c
                && p.size == md.len()
                && p.mtime == mtime(&md)
            {
                found = Some(c);
                break;
            }
            rep.send(ModelState::Checking, Some(&f.dest), done, None);
            let base = done;
            match hash_file(&c, cancel, |n| {
                rep.send(ModelState::Checking, Some(&f.dest), base + n, None)
            }) {
                Ok(None) => return Outcome::Cancelled,
                Ok(Some(h)) if h == f.sha256 => {
                    found = Some(c);
                    break;
                }
                _ => {} // a wrong hash, or unreadable: not this one
            }
        }
        match found {
            Some(c) => {
                match record_for(&c, &f.sha256) {
                    Ok(r) => files.insert(key, r),
                    Err(e) => return Outcome::Failed(e),
                };
                done += f.size;
            }
            None => to_fetch.push(f),
        }
    }
    if cfg.check_only && !to_fetch.is_empty() {
        let size = to_fetch.iter().map(|f| f.size).sum::<u64>() as f64;
        let size = if size < 1e9 {
            format!("{:.0} MB", (size / 1e6).max(1.0))
        } else {
            format!("{:.1} GB", size / 1e9)
        };
        return Outcome::Failed(format!(
            "{}: files on this Mac did not match (sha256). Try again downloads them ({size})",
            m.short_name()
        ));
    }
    for f in to_fetch {
        let dest = cfg.models_dir.join(&f.folder).join(&f.dest);
        let url = format!(
            "{}/{}/resolve/{}/{}",
            cfg.base_url.trim_end_matches('/'),
            f.repo,
            f.revision,
            f.path
        );
        rep.send(ModelState::Downloading, Some(&f.dest), done, None);
        let base = done;
        match download(&url, &dest, f, m.short_name(), cancel, |n| {
            rep.send(ModelState::Downloading, Some(&f.dest), base + n, None)
        }) {
            Outcome::Done => {}
            other => return other,
        }
        match record_for(&dest, &f.sha256) {
            Ok(r) => files.insert(f.key(), r),
            Err(e) => return Outcome::Failed(e),
        };
        done += f.size;
    }
    // one install at a time, so reading the record again and writing it is safe
    let mut all = match load(&cfg.record_file) {
        Ok(r) => r,
        Err(e) => return Outcome::Failed(e),
    };
    all.insert(m.id.clone(), ModelRecord { files });
    // every file of one folder, across models (the GGUF set is three models), under one root: link the strays
    // into models_dir/<folder>
    for folder in m.folders() {
        let prefix = format!("{folder}/");
        let entries: Vec<(String, String, PathBuf)> = all
            .iter()
            .flat_map(|(id, r)| {
                r.files
                    .iter()
                    .filter(|(k, _)| k.starts_with(&prefix))
                    .map(|(k, e)| (id.clone(), k.clone(), PathBuf::from(&e.path)))
            })
            .collect();
        let roots: std::collections::HashSet<PathBuf> = entries
            .iter()
            .map(|(_, k, p)| root_of(p, &k[prefix.len()..]))
            .collect();
        if roots.len() <= 1 {
            continue;
        }
        let target = cfg.models_dir.join(folder);
        for (id, key, at) in entries {
            let dest = &key[prefix.len()..];
            if root_of(&at, dest) == target {
                continue;
            }
            let dst = target.join(dest);
            if let Err(e) = link_or_copy(&at, &dst) {
                return Outcome::Failed(format!("{}: {e}", m.short_name()));
            }
            let e = all[&id].files[&key].clone();
            match record_for(&dst, &e.sha256) {
                Ok(r) => all.get_mut(&id).expect("listed").files.insert(key, r),
                Err(e) => return Outcome::Failed(e),
            };
        }
    }
    // DINOv3 1.b.i: a copy of the licence goes with the weights (again after a move)
    if let (Some(text), Some(r)) = (&cfg.dinov3_licence, all.get("dinov3"))
        && let Some((k, e)) = r.files.iter().find(|(k, _)| k.ends_with("/dinov3.gguf"))
    {
        let dest = k.split_once('/').map(|x| x.1).unwrap_or(k);
        let p = root_of(Path::new(&e.path), dest).join("LICENSE-dinov3.txt");
        if std::fs::read_to_string(&p).ok().as_deref() != Some(text.as_str())
            && let Err(e) = std::fs::write(&p, text)
        {
            return Outcome::Failed(format!(
                "DINOv3: could not keep a copy of the licence beside the weights ({}: {e})",
                p.display()
            ));
        }
    }
    if let Some(d) = cfg.record_file.parent() {
        let _ = std::fs::create_dir_all(d);
    }
    if let Err(e) = crate::versions::write_json(&cfg.record_file, &all) {
        return Outcome::Failed(e);
    }
    Outcome::Done
}

struct Job {
    model: Model,
    cfg: InstallConfig,
    sink: Arc<dyn Sink>,
    cancel: Arc<AtomicBool>,
}

#[derive(Default)]
struct Queue {
    jobs: VecDeque<Job>,
    /// The model installing now, and its cancel flag.
    running: Option<(String, Arc<AtomicBool>)>,
}

/// One install at a time; the rest wait in a queue.
#[derive(Clone, Default)]
pub struct Installer {
    queue: Arc<Mutex<Queue>>,
    live: Arc<Mutex<HashMap<String, Live>>>,
}

impl Installer {
    /// What an install in progress (or a failed or cancelled one) says about a model; None when none has run.
    pub fn live(&self, id: &str) -> Option<Live> {
        self.live.lock().unwrap().get(id).cloned()
    }

    /// Is this model queued or installing?
    pub fn busy(&self, id: &str) -> bool {
        let q = self.queue.lock().unwrap();
        q.running.as_ref().is_some_and(|(r, _)| r == id) || q.jobs.iter().any(|j| j.model.id == id)
    }

    /// Queue models (already checked for an accept). A model queued or installing already is left as it is.
    pub fn install(&self, models: Vec<Model>, cfg: &InstallConfig, sink: Arc<dyn Sink>) {
        let mut q = self.queue.lock().unwrap();
        for m in models {
            let id = m.id.clone();
            if q.running.as_ref().is_some_and(|(r, _)| *r == id)
                || q.jobs.iter().any(|j| j.model.id == id)
            {
                continue;
            }
            self.live.lock().unwrap().insert(
                id.clone(),
                Live {
                    state: ModelState::Checking,
                    done_bytes: 0,
                    message: None,
                },
            );
            q.jobs.push_back(Job {
                model: m,
                cfg: cfg.clone(),
                sink: sink.clone(),
                cancel: Arc::new(AtomicBool::new(false)),
            });
        }
        if q.running.is_none() && !q.jobs.is_empty() {
            let me = self.clone();
            let first = q
                .jobs
                .front()
                .map(|j| (j.model.id.clone(), j.cancel.clone()));
            q.running = first;
            drop(q);
            std::thread::spawn(move || me.work());
        }
    }

    fn work(&self) {
        loop {
            let job = {
                let mut q = self.queue.lock().unwrap();
                match q.jobs.pop_front() {
                    Some(j) => {
                        q.running = Some((j.model.id.clone(), j.cancel.clone()));
                        j
                    }
                    None => {
                        q.running = None;
                        return;
                    }
                }
            };
            let rep = Reporter {
                model: job.model.id.clone(),
                total: job.model.size_bytes(),
                sink: job.sink.clone(),
                live: self.live.clone(),
                last: Mutex::new((ModelState::Missing, Instant::now())),
            };
            let out = install_one(&job.model, &job.cfg, &job.cancel, &rep);
            let total = job.model.size_bytes();
            match out {
                Outcome::Done => {
                    rep.send(ModelState::Ready, None, total, None);
                    self.live.lock().unwrap().remove(&job.model.id);
                }
                Outcome::Cancelled => {
                    let done = self.live(&job.model.id).map(|l| l.done_bytes).unwrap_or(0);
                    rep.send(ModelState::Cancelled, None, done, None)
                }
                Outcome::Failed(m) => {
                    let done = self.live(&job.model.id).map(|l| l.done_bytes).unwrap_or(0);
                    rep.send(ModelState::Failed, None, done, Some(m))
                }
            }
        }
    }

    /// Stop a model's install between chunks (a download's part stays for a later resume), or take it out of the
    /// queue.
    pub fn cancel(&self, id: &str) -> crate::Result<()> {
        let mut q = self.queue.lock().unwrap();
        if let Some((r, c)) = &q.running
            && r == id
        {
            c.store(true, Ordering::SeqCst);
            return Ok(());
        }
        if let Some(i) = q.jobs.iter().position(|j| j.model.id == id) {
            let j = q.jobs.remove(i).expect("just found");
            drop(q);
            self.live.lock().unwrap().insert(
                id.to_string(),
                Live {
                    state: ModelState::Cancelled,
                    done_bytes: 0,
                    message: None,
                },
            );
            j.sink.model(ModelEvent {
                model: id.to_string(),
                state: ModelState::Cancelled,
                file: None,
                done_bytes: 0,
                total_bytes: j.model.size_bytes(),
                message: None,
            });
            return Ok(());
        }
        Err(format!("{id} is not being installed"))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::models::tests::fixture;
    use crate::runner::RunEvent;

    #[derive(Default)]
    pub struct Events(pub Mutex<Vec<ModelEvent>>);
    impl Sink for Events {
        fn emit(&self, _ev: RunEvent) {}
        fn model(&self, ev: ModelEvent) {
            self.0.lock().unwrap().push(ev);
        }
    }

    /// A local file server. Each request is logged; `cut_after` bytes, when set, ends the first full answer early
    /// (a dropped connection); `no_ranges` answers 200 to a Range request.
    /// Each request's path and Range header.
    type Log = Arc<Mutex<Vec<(String, Option<String>)>>>;

    struct Server {
        port: u16,
        log: Log,
        stop: Arc<AtomicBool>,
    }

    struct Serve {
        files: HashMap<String, Vec<u8>>,
        cut_after: Option<usize>,
        no_ranges: bool,
        slow: bool,
    }

    impl Server {
        /// A plain HTTP/1.1 server on std's TcpListener: one request per connection, then it hangs up (so a cut is a
        /// real dropped connection).
        fn start(s: Serve) -> Server {
            use std::io::BufRead;
            let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
            let port = listener.local_addr().unwrap().port();
            let log = Arc::new(Mutex::new(vec![]));
            let stop = Arc::new(AtomicBool::new(false));
            let (l, st) = (log.clone(), stop.clone());
            let cut = Arc::new(Mutex::new(s.cut_after));
            std::thread::spawn(move || {
                for conn in listener.incoming() {
                    if st.load(Ordering::SeqCst) {
                        break;
                    }
                    let Ok(mut conn) = conn else { continue };
                    let (l, cut, files) = (l.clone(), cut.clone(), s.files.clone());
                    let (no_ranges, slow) = (s.no_ranges, s.slow);
                    std::thread::spawn(move || {
                        let mut r = std::io::BufReader::new(conn.try_clone().unwrap());
                        let mut first = String::new();
                        if r.read_line(&mut first).is_err() {
                            return;
                        }
                        let url = first.split_whitespace().nth(1).unwrap_or("").to_string();
                        let mut range = None;
                        loop {
                            let mut h = String::new();
                            if r.read_line(&mut h).is_err() || h.trim().is_empty() {
                                break;
                            }
                            let (k, v) = h.split_once(':').unwrap_or((&h, ""));
                            assert!(
                                !k.trim().eq_ignore_ascii_case("authorization"),
                                "never an Authorization header"
                            );
                            if k.trim().eq_ignore_ascii_case("range") {
                                range = Some(v.trim().to_string());
                            }
                        }
                        l.lock().unwrap().push((url.clone(), range.clone()));
                        let name = url.rsplit('/').next().unwrap_or("").to_string();
                        let Some(body) = files.get(&name).cloned() else {
                            let _ = conn.write_all(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n");
                            return;
                        };
                        let from = range
                            .as_deref()
                            .filter(|_| !no_ranges)
                            .and_then(|r| r.strip_prefix("bytes="))
                            .and_then(|r| r.trim_end_matches('-').parse::<usize>().ok());
                        let (status, data) = match from {
                            Some(f) => ("206 Partial Content", body[f..].to_vec()),
                            None => ("200 OK", body.clone()),
                        };
                        let _ = write!(
                            conn,
                            "HTTP/1.1 {status}\r\nContent-Length: {}\r\nConnection: close\r\n\r\n",
                            data.len()
                        );
                        // promise the whole length, send part of it, hang up
                        let upto = cut.lock().unwrap().take().unwrap_or(data.len());
                        if slow {
                            // small pieces with pauses, so a cancel lands mid-file
                            for piece in data[..upto].chunks(2048) {
                                if conn.write_all(piece).is_err() {
                                    break;
                                }
                                std::thread::sleep(Duration::from_millis(10));
                            }
                        } else {
                            let _ = conn.write_all(&data[..upto]);
                        }
                        let _ = conn.shutdown(std::net::Shutdown::Both);
                    });
                }
            });
            Server { port, log, stop }
        }

        fn base(&self) -> String {
            format!("http://127.0.0.1:{}", self.port)
        }
    }

    impl Drop for Server {
        fn drop(&mut self) {
            self.stop.store(true, Ordering::SeqCst);
        }
    }

    fn cfg(d: &Path, base: &str) -> InstallConfig {
        InstallConfig {
            models_dir: d.join("models"),
            search: vec![],
            hf_hub: None,
            base_url: base.into(),
            record_file: d.join(FILE),
            dinov3_licence: None,
            check_only: false,
        }
    }

    fn wait_state(ev: &Events, id: &str, want: &[ModelState]) -> ModelEvent {
        let t = Instant::now();
        loop {
            if let Some(e) =
                ev.0.lock()
                    .unwrap()
                    .iter()
                    .rev()
                    .find(|e| e.model == id && want.contains(&e.state))
            {
                return e.clone();
            }
            assert!(
                t.elapsed() < Duration::from_secs(20),
                "timed out waiting for {id} {want:?}: {:?}",
                ev.0.lock().unwrap()
            );
            std::thread::sleep(Duration::from_millis(10));
        }
    }

    fn bytes(n: usize, seed: u8) -> Vec<u8> {
        (0..n)
            .map(|i| (i as u8).wrapping_mul(31).wrapping_add(seed))
            .collect()
    }

    #[test]
    fn download_full_then_resume_after_a_cut_then_restart_on_200() {
        let d = tempfile::tempdir().unwrap();
        let a = bytes(300_000, 1);
        let m = fixture(&d.path().join("repo"), "dino", "terms", &[("a.gguf", &a)]);
        // full
        let srv = Server::start(Serve {
            files: [("a.gguf".to_string(), a.clone())].into(),
            cut_after: None,
            no_ranges: false,
            slow: false,
        });
        let c = cfg(d.path(), &srv.base());
        let (inst, ev) = (Installer::default(), Arc::new(Events::default()));
        inst.install(vec![m.clone()], &c, ev.clone());
        let e = wait_state(&ev, "dino", &[ModelState::Ready, ModelState::Failed]);
        assert_eq!(e.state, ModelState::Ready, "{:?}", e.message);
        assert_eq!(e.done_bytes, 300_000);
        let f = d.path().join("models/dino-files/a.gguf");
        assert_eq!(std::fs::read(&f).unwrap(), a);
        let rec = load(&c.record_file).unwrap();
        assert_eq!(readiness(&rec, &m), Readiness::Ready);
        assert_eq!(
            folder_root(&rec, &m, "dino-files").unwrap(),
            d.path().join("models/dino-files")
        );
        let states: Vec<ModelState> = ev.0.lock().unwrap().iter().map(|e| e.state).collect();
        assert_eq!(states.first(), Some(&ModelState::Downloading));
        // touching the file makes it stale; a size change too
        let file = std::fs::File::options().write(true).open(&f).unwrap();
        file.set_modified(std::time::SystemTime::now() - Duration::from_secs(3600))
            .unwrap();
        assert_eq!(
            readiness(&load(&c.record_file).unwrap(), &m),
            Readiness::Stale
        );
        // installing again re-hashes the recorded file (no download)
        let before = srv.log.lock().unwrap().len();
        let ev2 = Arc::new(Events::default());
        inst.install(vec![m.clone()], &c, ev2.clone());
        wait_state(&ev2, "dino", &[ModelState::Ready]);
        assert!(
            ev2.0
                .lock()
                .unwrap()
                .iter()
                .any(|e| e.state == ModelState::Checking)
        );
        assert_eq!(srv.log.lock().unwrap().len(), before, "nothing downloaded");
        assert_eq!(
            readiness(&load(&c.record_file).unwrap(), &m),
            Readiness::Ready
        );
        drop(srv);

        // a cut: the part stays, the next try sends Range and appends the 206
        let d = tempfile::tempdir().unwrap();
        let m = fixture(&d.path().join("repo"), "dino", "terms", &[("a.gguf", &a)]);
        let srv = Server::start(Serve {
            files: [("a.gguf".to_string(), a.clone())].into(),
            cut_after: Some(100_000),
            no_ranges: false,
            slow: false,
        });
        let c = cfg(d.path(), &srv.base());
        let ev = Arc::new(Events::default());
        inst.install(vec![m.clone()], &c, ev.clone());
        let e = wait_state(&ev, "dino", &[ModelState::Ready, ModelState::Failed]);
        assert_eq!(e.state, ModelState::Failed);
        assert!(e.message.unwrap().contains("resume"));
        let part = d.path().join("models/dino-files/a.gguf.part");
        assert_eq!(std::fs::metadata(&part).unwrap().len(), 100_000);
        let ev = Arc::new(Events::default());
        inst.install(vec![m.clone()], &c, ev.clone());
        let e = wait_state(&ev, "dino", &[ModelState::Ready, ModelState::Failed]);
        assert_eq!(e.state, ModelState::Ready, "{:?}", e.message);
        assert_eq!(
            srv.log.lock().unwrap().last().unwrap().1.as_deref(),
            Some("bytes=100000-")
        );
        assert_eq!(
            std::fs::read(d.path().join("models/dino-files/a.gguf")).unwrap(),
            a
        );
        assert!(!part.exists());
        drop(srv);

        // a server that ignores Range answers 200: the part is started over, and the file is still right
        let d = tempfile::tempdir().unwrap();
        let m = fixture(&d.path().join("repo"), "dino", "terms", &[("a.gguf", &a)]);
        std::fs::create_dir_all(d.path().join("models/dino-files")).unwrap();
        std::fs::write(
            d.path().join("models/dino-files/a.gguf.part"),
            b"garbage that is not the start",
        )
        .unwrap();
        let srv = Server::start(Serve {
            files: [("a.gguf".to_string(), a.clone())].into(),
            cut_after: None,
            no_ranges: true,
            slow: false,
        });
        let c = cfg(d.path(), &srv.base());
        let ev = Arc::new(Events::default());
        inst.install(vec![m.clone()], &c, ev.clone());
        let e = wait_state(&ev, "dino", &[ModelState::Ready, ModelState::Failed]);
        assert_eq!(e.state, ModelState::Ready, "{:?}", e.message);
        assert!(srv.log.lock().unwrap()[0].1.is_some(), "it asked to resume");
        assert_eq!(
            std::fs::read(d.path().join("models/dino-files/a.gguf")).unwrap(),
            a
        );
    }

    #[test]
    fn a_hash_mismatch_deletes_the_part() {
        let d = tempfile::tempdir().unwrap();
        let a = bytes(50_000, 2);
        let mut m = fixture(&d.path().join("repo"), "bire", "terms", &[("b.gguf", &a)]);
        m.name = "BiRefNet".into();
        let mut wrong = a.clone();
        wrong[10] ^= 1;
        let srv = Server::start(Serve {
            files: [("b.gguf".to_string(), wrong)].into(),
            cut_after: None,
            no_ranges: false,
            slow: false,
        });
        let c = cfg(d.path(), &srv.base());
        let (inst, ev) = (Installer::default(), Arc::new(Events::default()));
        inst.install(vec![m.clone()], &c, ev.clone());
        let e = wait_state(&ev, "bire", &[ModelState::Ready, ModelState::Failed]);
        assert_eq!(
            e.message.as_deref(),
            Some("BiRefNet: the downloaded file did not match (sha256); try again")
        );
        assert!(!d.path().join("models/bire-files/b.gguf.part").exists());
        assert!(!d.path().join("models/bire-files/b.gguf").exists());
        assert_eq!(inst.live("bire").unwrap().state, ModelState::Failed);
        assert_eq!(
            readiness(&load(&c.record_file).unwrap(), &m),
            Readiness::Missing
        );
    }

    #[test]
    fn cancel_keeps_the_part_and_installs_run_one_at_a_time() {
        let d = tempfile::tempdir().unwrap();
        let a = bytes(400_000, 3);
        let b = bytes(2_000, 4);
        let ma = fixture(&d.path().join("repo"), "big", "terms", &[("a.gguf", &a)]);
        let mb = fixture(&d.path().join("repo"), "small", "terms", &[("b.gguf", &b)]);
        let srv = Server::start(Serve {
            files: [
                ("a.gguf".to_string(), a.clone()),
                ("b.gguf".to_string(), b.clone()),
            ]
            .into(),
            cut_after: None,
            no_ranges: false,
            slow: true,
        });
        let c = cfg(d.path(), &srv.base());
        let (inst, ev) = (Installer::default(), Arc::new(Events::default()));
        inst.install(vec![ma.clone(), mb.clone()], &c, ev.clone());
        assert!(inst.busy("big") && inst.busy("small"));
        // queued twice: still one job
        inst.install(vec![mb.clone()], &c, ev.clone());
        wait_state(&ev, "big", &[ModelState::Downloading]);
        let t = Instant::now();
        while inst.live("big").map(|l| l.done_bytes).unwrap_or(0) < 5_000 {
            assert!(t.elapsed() < Duration::from_secs(10));
            std::thread::sleep(Duration::from_millis(10));
        }
        // the second waits for the first: nothing of it has started yet
        assert!(!ev.0.lock().unwrap().iter().any(|e| e.model == "small"));
        inst.cancel("big").unwrap();
        let e = wait_state(&ev, "big", &[ModelState::Cancelled]);
        assert!(e.done_bytes > 0);
        let part = d.path().join("models/big-files/a.gguf.part");
        let kept = std::fs::metadata(&part).unwrap().len();
        assert!(kept > 0 && kept < 400_000);
        wait_state(&ev, "small", &[ModelState::Ready]);
        // every event of small comes after big's last
        let evs = ev.0.lock().unwrap().clone();
        let last_big = evs.iter().rposition(|e| e.model == "big").unwrap();
        let first_small = evs.iter().position(|e| e.model == "small").unwrap();
        assert!(first_small > last_big);
        assert!(inst.cancel("small").is_err());
        // progress events are throttled: far fewer than the 1 KB pieces
        let big_progress = evs
            .iter()
            .filter(|e| e.model == "big" && e.state == ModelState::Downloading)
            .count();
        assert!(big_progress < 40, "{big_progress} progress events");
        // the next install resumes the part
        let ev = Arc::new(Events::default());
        inst.install(vec![ma.clone()], &c, ev.clone());
        wait_state(&ev, "big", &[ModelState::Ready]);
        assert_eq!(
            srv.log.lock().unwrap().last().unwrap().1,
            Some(format!("bytes={kept}-"))
        );
        assert_eq!(
            std::fs::read(d.path().join("models/big-files/a.gguf")).unwrap(),
            a
        );
    }

    #[test]
    fn adopt_from_search_and_hf_cache_and_link_strays_into_one_root() {
        let d = tempfile::tempdir().unwrap();
        let (x, y, z) = (bytes(1000, 5), bytes(2000, 6), bytes(3000, 7));
        let mut m = fixture(
            &d.path().join("repo"),
            "dinov3",
            "dino terms\n",
            &[("dinov3.gguf", &x), ("y.gguf", &y), ("sub/z.gguf", &z)],
        );
        for f in &mut m.files {
            f.folder = "trellis-gguf".into();
        }
        // x in a search folder (flat), y there under <folder>/, a wrong-hash y in another search folder first,
        // z only in a fake Hugging Face cache (a symlink to a blob, as the cache keeps them)
        let s1 = d.path().join("checkout/models");
        let s0 = d.path().join("elsewhere");
        std::fs::create_dir_all(&s1).unwrap();
        std::fs::create_dir_all(&s0).unwrap();
        std::fs::write(s1.join("dinov3.gguf"), &x).unwrap();
        let mut bad_y = y.clone();
        bad_y[0] ^= 1;
        std::fs::write(s0.join("y.gguf"), &bad_y).unwrap();
        std::fs::create_dir_all(s1.join("trellis-gguf")).unwrap();
        std::fs::write(s1.join("trellis-gguf/y.gguf"), &y).unwrap();
        let hub = d.path().join("hf/hub");
        let snap = hub.join(format!("models--org--repo/snapshots/{}", "a".repeat(40)));
        std::fs::create_dir_all(snap.join("sub")).unwrap();
        std::fs::create_dir_all(hub.join("models--org--repo/blobs")).unwrap();
        std::fs::write(hub.join("models--org--repo/blobs/zzz"), &z).unwrap();
        std::os::unix::fs::symlink("../../../blobs/zzz", snap.join("sub/z.gguf")).unwrap();
        let mut c = cfg(d.path(), "http://127.0.0.1:9"); // nothing may be downloaded
        c.search = vec![s0.clone(), s1.clone()];
        c.hf_hub = Some(hub.clone());
        c.dinov3_licence = Some("dino terms\n".into());
        let (inst, ev) = (Installer::default(), Arc::new(Events::default()));
        inst.install(vec![m.clone()], &c, ev.clone());
        let e = wait_state(&ev, "dinov3", &[ModelState::Ready, ModelState::Failed]);
        assert_eq!(e.state, ModelState::Ready, "{:?}", e.message);
        assert!(
            ev.0.lock()
                .unwrap()
                .iter()
                .all(|e| e.state != ModelState::Downloading)
        );
        let rec = load(&c.record_file).unwrap();
        assert_eq!(readiness(&rec, &m), Readiness::Ready);
        // three roots: all linked into models/trellis-gguf
        let root = folder_root(&rec, &m, "trellis-gguf").unwrap();
        assert_eq!(root, d.path().join("models/trellis-gguf"));
        for (f, b) in [("dinov3.gguf", &x), ("y.gguf", &y), ("sub/z.gguf", &z)] {
            assert_eq!(&std::fs::read(root.join(f)).unwrap(), b);
            assert!(
                !root.join(f).is_symlink(),
                "{f} is a real file, not a link to a link"
            );
        }
        use std::os::unix::fs::MetadataExt;
        assert_eq!(
            std::fs::metadata(root.join("dinov3.gguf")).unwrap().ino(),
            std::fs::metadata(s1.join("dinov3.gguf")).unwrap().ino(),
            "a hard link, not a copy"
        );
        // the DINOv3 licence copy sits beside the weights
        assert_eq!(
            std::fs::read_to_string(root.join("LICENSE-dinov3.txt")).unwrap(),
            "dino terms\n"
        );
        // the wrong-hash candidate was left alone
        assert_eq!(std::fs::read(s0.join("y.gguf")).unwrap(), bad_y);
    }

    /// What accepting the licences starts: files already here are hashed and adopted, and one that does not match is
    /// left for the person's own Download. The server hears nothing.
    #[test]
    fn check_only_never_downloads() {
        let d = tempfile::tempdir().unwrap();
        let (a, b) = (bytes(5_000, 1), bytes(5_000, 2));
        let good = fixture(&d.path().join("repo"), "dino", "terms", &[("a.gguf", &a)]);
        let bad = fixture(&d.path().join("repo"), "cut", "terms", &[("b.gguf", &b)]);
        let srv = Server::start(Serve {
            files: [("a.gguf".into(), a.clone()), ("b.gguf".into(), b.clone())].into(),
            cut_after: None,
            no_ranges: false,
            slow: false,
        });
        let here = d.path().join("here");
        std::fs::create_dir_all(&here).unwrap();
        std::fs::write(here.join("a.gguf"), &a).unwrap();
        // the right size, other bytes
        std::fs::write(here.join("b.gguf"), bytes(5_000, 9)).unwrap();
        let mut c = cfg(d.path(), &srv.base());
        c.search = vec![here];
        c.check_only = true;
        let (inst, ev) = (Installer::default(), Arc::new(Events::default()));
        inst.install(vec![good, bad.clone()], &c, ev.clone());
        let end = [ModelState::Ready, ModelState::Failed];
        assert_eq!(wait_state(&ev, "dino", &end).state, ModelState::Ready);
        let e = wait_state(&ev, "cut", &end);
        assert_eq!(e.state, ModelState::Failed);
        assert!(e.message.unwrap().contains("did not match"));
        assert!(srv.log.lock().unwrap().is_empty(), "nothing was asked for");
        // the person's own press downloads it
        while inst.busy("cut") {
            std::thread::sleep(Duration::from_millis(5));
        }
        c.check_only = false;
        inst.install(vec![bad], &c, ev.clone());
        wait_state(&ev, "cut", &[ModelState::Ready]);
        assert_eq!(srv.log.lock().unwrap().len(), 1);
    }

    #[test]
    fn all_in_one_search_folder_is_adopted_in_place() {
        let d = tempfile::tempdir().unwrap();
        let (x, y) = (bytes(100, 8), bytes(200, 9));
        let m = fixture(&d.path().join("repo"), "two", "t", &[("x", &x), ("y", &y)]);
        let s = d.path().join("found");
        std::fs::create_dir_all(&s).unwrap();
        std::fs::write(s.join("x"), &x).unwrap();
        std::fs::write(s.join("y"), &y).unwrap();
        let mut c = cfg(d.path(), "http://127.0.0.1:9");
        c.search = vec![s.clone()];
        let (inst, ev) = (Installer::default(), Arc::new(Events::default()));
        inst.install(vec![m.clone()], &c, ev.clone());
        wait_state(&ev, "two", &[ModelState::Ready]);
        let rec = load(&c.record_file).unwrap();
        assert_eq!(folder_root(&rec, &m, "two-files").unwrap(), s);
        assert!(!d.path().join("models").exists(), "no copy");
    }

    #[test]
    fn root_of_strips_the_dest() {
        assert_eq!(
            root_of(Path::new("/a/b/lighting/unet/x.bin"), "lighting/unet/x.bin"),
            Path::new("/a/b")
        );
        assert_eq!(
            root_of(Path::new("/m/dinov3.gguf"), "dinov3.gguf"),
            Path::new("/m")
        );
    }

    /// One real fetch (docs/generator.md 12): the GGUF repo's README.md at the pinned revision, 675 bytes, through the
    /// same download code, against Hugging Face over HTTPS.
    #[test]
    fn one_real_fetch_from_hugging_face() {
        let d = tempfile::tempdir().unwrap();
        let f = ModelFile {
            folder: "trellis-gguf".into(),
            dest: "README.md".into(),
            repo: "ilintar/trellis2-gguf".into(),
            revision: "a57397bd3d351599d9729fc144b3f87c3f87d65b".into(),
            path: "README.md".into(),
            size: 675,
            sha256: "82ec95a68b49648749fecacba7cf425b055373771b74970c318fa704c9a29511".into(),
        };
        let dest = d.path().join("README.md");
        let url = format!(
            "https://huggingface.co/{}/resolve/{}/{}",
            f.repo, f.revision, f.path
        );
        let mut last = 0;
        match download(&url, &dest, &f, "README", &AtomicBool::new(false), |n| {
            last = n
        }) {
            Outcome::Done => {}
            Outcome::Failed(m) => panic!("{m}"),
            Outcome::Cancelled => panic!("cancelled"),
        }
        assert_eq!(std::fs::metadata(&dest).unwrap().len(), 675);
        assert_eq!(last, 675);
    }
}
