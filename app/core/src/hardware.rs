//! This Mac's hardware against what Pipeline's steps need (docs/decisions.md D32): the chip, the memory, the macOS
//! version and the free space where models and sets live, read on this Mac only (nothing is sent anywhere), then
//! judged against what was measured. It only warns and never blocks.
//!
//! Everything measured comes from one Mac, an M5 Max with 128 GB. So the words never give a time for another Mac:
//! they say "may be slow" or "likely", and say what is known. The numbers below and where they come from:
//!
//! - Drawing the four views (Qwen-Image through MLX, 8-bit) peaked at about 52 GB (median of 16 runs) and 54.9 GB at
//!   most (`/usr/bin/time -l` peak memory footprint). Its 8-bit weights alone are 36.1 GB (from words) and 37.5 GB
//!   (from a picture). Every other step is far smaller (the build's largest seen 10.9 GB, taking the light out about
//!   13 GB), and model steps run one at a time, so the drawing step is what a make needs.
//! - mlx 0.32 and torch 2.15 are published only for Apple Silicon (arm64) on macOS 14 or later, so on an Intel Mac or
//!   an older macOS the drawing and light steps cannot even be set up.
//! - One version of an asset takes about 1 GB on disk (at most 1.7 GB, 28 versions).
//!
//! [`read`] reads the facts; [`judge`] is a plain function of the facts and the models still needed, so the tests try
//! made-up Macs. The dev bridge may pretend hardware ([`Pretend`], its `--pretend-hardware` flag) for shots and
//! tests; the app window never does.
use serde::{Deserialize, Serialize};
use std::path::{Path, PathBuf};

/// The drawing step's measured peak memory, as the words say it (GB).
pub const DRAW_GB: u64 = 52;
/// The largest drawing peak measured (54.9 GB), rounded up: memory at or above this fits it, with room to spare only
/// from [`ENOUGH_GB`] up.
pub const DRAW_MAX_GB: u64 = 55;
/// The drawing step's 8-bit weights alone (36.1 GB from words, 37.5 GB from a picture, measured): a Mac with less memory
/// than this cannot even hold them.
pub const WEIGHTS_GB: u64 = 36;
/// From here no banner: above the measured peak, with about 9 GB to spare. A guess; only 128 GB was tested.
pub const ENOUGH_GB: u64 = 64;
/// The memory of the one Mac everything was measured on.
pub const TESTED_GB: u64 = 128;
/// The oldest macOS the drawing and light steps install on (mlx and torch wheel tags).
pub const MIN_MACOS: u32 = 14;
/// The macOS version everything was tested on.
pub const TESTED_MACOS: u32 = 27;
/// Under this much free space where the sets are, room for only a few versions (about 1 GB each, measured). A guess.
pub const SET_LOW_BYTES: u64 = 5_000_000_000;

/// The 8-bit copy the drawing step saves beside the models on its first drawing (`<models_dir>/derived/<id>-q8`,
/// stages/concept/drawers.py), measured with du on the M5 Max. Not in stages/models.json, because it is made here.
pub const Q8_COPIES: [(&str, u64); 2] = [
    ("qwen-image-2512", 36_100_000_000),
    ("qwen-image-edit-2511", 37_500_000_000),
];

/// The models a first make from a picture or words loads (models.rs `needed`): the build's three, one drawer, and
/// Marigold when delight is on.
pub const BUILD_MODELS: [&str; 3] = ["trellis2", "dinov3", "birefnet"];
pub const DRAWERS: [&str; 2] = ["qwen-image-2512", "qwen-image-edit-2511"];
pub const DELIGHT_MODEL: &str = "marigold-iid";

/// What kind of chip.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ChipKind {
    AppleSilicon,
    Intel,
    /// Could not be read.
    Unknown,
}

/// Free space on the disk a folder is on.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Disk {
    /// The folder asked about (it may not exist yet: its nearest existing parent was read).
    pub path: String,
    /// Bytes free for this user; null when it could not be read.
    pub free: Option<u64>,
    /// The disk's device number, to tell one disk from two; null when unknown.
    #[serde(skip_serializing_if = "Option::is_none", default)]
    pub device: Option<u64>,
}

/// The facts read on this Mac.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Facts {
    pub chip: ChipKind,
    /// "Apple M3 Pro"; empty when unknown.
    pub chip_name: String,
    /// Total memory in bytes; 0 when unknown.
    pub memory: u64,
    /// "15.3.1"; empty when unknown.
    pub macos: String,
    /// Where model downloads go.
    pub models_disk: Disk,
    /// Where the sets are.
    pub sets_disk: Disk,
}

impl Facts {
    /// Memory in GB as Apple counts it (16 GB is 16 x 2^30 bytes).
    pub fn memory_gb(&self) -> u64 {
        (self.memory as f64 / (1u64 << 30) as f64).round() as u64
    }

    pub fn macos_major(&self) -> Option<u32> {
        self.macos.split('.').next()?.trim().parse().ok()
    }

    fn same_disk(&self) -> bool {
        matches!((self.models_disk.device, self.sets_disk.device), (Some(a), Some(b)) if a == b)
    }
}

/// One model a first make may need, and what getting it costs on disk.
#[derive(Debug, Clone, PartialEq)]
pub struct ModelNeed {
    pub id: String,
    /// What the files download (0 when they are installed, or found on this Mac already).
    pub download: u64,
    /// The 8-bit copy the first drawing saves (0 when it is there, or this model has none).
    pub copy: u64,
}

/// Bytes the models still to get will take where models go: the build's, the cheaper of the two drawers (a first make
/// is from words or a picture, not both) and Marigold when it is in the list.
pub fn models_need(needs: &[ModelNeed]) -> u64 {
    let cost = |m: &ModelNeed| m.download + m.copy;
    let fixed: u64 = needs
        .iter()
        .filter(|m| !DRAWERS.contains(&m.id.as_str()))
        .map(cost)
        .sum();
    let draw = needs
        .iter()
        .filter(|m| DRAWERS.contains(&m.id.as_str()))
        .map(cost)
        .min()
        .unwrap_or(0);
    fixed + draw
}

/// "A first make from words": the make [`models_need`] counts, by the drawer it took (the cheaper one still to get).
fn first_make(needs: &[ModelNeed]) -> &'static str {
    let drawer = needs
        .iter()
        .filter(|m| DRAWERS.contains(&m.id.as_str()))
        .min_by_key(|m| m.download + m.copy);
    match drawer.map(|m| m.id.as_str()) {
        Some("qwen-image-2512") => "A first make from words",
        Some(_) => "A first make from a picture",
        None => "A first make",
    }
}

/// One warning, worst first in [`Report::warnings`].
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Warning {
    /// `chip`, `macos`, `memory`, `models_disk` or `sets_disk`.
    pub kind: &'static str,
    /// The sentence the person reads.
    pub say: String,
    /// True when it is known not to work at all (a fact), false for "may be slow or fail" (a guess).
    pub fails: bool,
}

/// One line of Settings, This Mac.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Row {
    pub label: &'static str,
    /// The fact itself: "Apple M3 Pro", "36 GB", "macOS 15.3", "40 GB free".
    pub value: String,
    /// What it means for Pipeline.
    pub say: String,
    /// It is a warning.
    pub warn: bool,
    /// The warning is known not to work at all (a fact, drawn red), not only "may be slow or fail".
    pub fails: bool,
}

/// One line over a model's Download.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct FitLine {
    pub say: String,
    /// Known not to work at all (drawn red), not only "may be slow or fail".
    pub fails: bool,
}

/// What a model's download panel says about this Mac before Download.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct ModelFit {
    pub id: String,
    pub lines: Vec<FitLine>,
}

/// `read_hardware`'s answer.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Report {
    pub facts: Facts,
    /// Worst first; empty when this Mac should be fine.
    pub warnings: Vec<Warning>,
    /// Settings, This Mac.
    pub rows: Vec<Row>,
    /// Per model, for the download panel; only models with something to say.
    pub models: Vec<ModelFit>,
    /// Bytes the models still to get need where models go.
    pub models_need: u64,
    /// The facts the warnings stand on, in tiers: a dismissal holds while this stays the same.
    pub key: String,
    /// The person closed the banner for this very key.
    pub dismissed: bool,
    /// What was measured where, in one line.
    pub measured: String,
}

/// "111 GB", "5.8 GB", "900 MB": decimal, as Finder counts.
pub fn gb(bytes: u64) -> String {
    let g = bytes as f64 / 1e9;
    if g >= 10.0 {
        format!("{} GB", g.round() as u64)
    } else if g >= 1.0 {
        format!("{:.1} GB", g)
    } else {
        format!("{} MB", (bytes as f64 / 1e6).round() as u64)
    }
}

/// "58.6 GB": one decimal also above 10 GB, as the Download button counts a download.
pub fn gb_exact(bytes: u64) -> String {
    if bytes >= 1_000_000_000 {
        format!("{:.1} GB", bytes as f64 / 1e9)
    } else {
        gb(bytes)
    }
}

const MEASURED: &str = "Measured on one Mac only: an M5 Max with 128 GB and macOS 27. \
How long a make takes on other Macs is not known.";

/// What the chip means, or nothing for Apple Silicon (and for a chip that could not be read).
fn chip_warning(f: &Facts) -> Option<Warning> {
    (f.chip == ChipKind::Intel).then(|| Warning {
        kind: "chip",
        say: "This Mac has an Intel chip. Drawing the four views needs Apple Silicon, so making from a picture or words \
              will not work here. Dropping in a finished 3D model still works."
            .into(),
        fails: true,
    })
}

/// The drawing step cannot run on this chip at all, so memory, macOS and the models' room do not decide it.
fn intel(f: &Facts) -> bool {
    f.chip == ChipKind::Intel
}

fn macos_warning(f: &Facts) -> Option<Warning> {
    // on Intel the chip already says it: updating macOS would not help
    let v = f.macos_major().filter(|v| *v < MIN_MACOS && !intel(f))?;
    Some(Warning {
        kind: "macos",
        say: format!(
            "This Mac has macOS {v}. Drawing the four views needs macOS {MIN_MACOS} or later, so making from a picture or \
             words will not work until macOS is updated. Dropping in a finished 3D model still works."
        ),
        fails: true,
    })
}

/// The memory tier: 0 under the weights, 1 under the fit line with room, 2 should be enough, 3 tested; None unknown.
fn memory_tier(f: &Facts) -> Option<u8> {
    let g = f.memory_gb();
    match g {
        0 => None,
        _ if g < WEIGHTS_GB => Some(0),
        _ if g < ENOUGH_GB => Some(1),
        _ if g < TESTED_GB => Some(2),
        _ => Some(3),
    }
}

/// "Drawing the four views needs about 52 GB, so it may be very slow or fail."; None when memory is enough or unknown.
fn memory_need(f: &Facts) -> Option<String> {
    if intel(f) {
        return None;
    }
    let outcome = match memory_tier(f)? {
        0 => "it will likely fail or be very slow",
        1 => "it may be very slow or fail",
        _ => return None,
    };
    Some(format!(
        "Drawing the four views needs about {DRAW_GB} GB, so {outcome}."
    ))
}

fn memory_sentence(f: &Facts) -> Option<String> {
    Some(format!(
        "This Mac has {} GB of memory. {}",
        f.memory_gb(),
        memory_need(f)?
    ))
}

fn memory_warning(f: &Facts) -> Option<Warning> {
    Some(Warning {
        kind: "memory",
        say: format!(
            "{} Dropping in a finished 3D model needs far less.",
            memory_sentence(f)?
        ),
        fails: false,
    })
}

fn models_low(f: &Facts, need: u64) -> Option<bool> {
    // on Intel these models are for steps that cannot run there
    f.models_disk
        .free
        .map(|free| !intel(f) && need > 0 && free < need)
}

fn sets_low(f: &Facts) -> Option<bool> {
    f.sets_disk.free.map(|free| free < SET_LOW_BYTES)
}

fn models_disk_warning(f: &Facts, needs: &[ModelNeed], need: u64) -> Option<Warning> {
    models_low(f, need).filter(|l| *l)?;
    Some(Warning {
        kind: "models_disk",
        say: format!(
            "{} needs about {} of space for its models and the copy Pipeline saves on its first drawing, and the disk \
             they go on has {} free. Freeing space there makes room.",
            first_make(needs),
            gb(need),
            gb(f.models_disk.free?)
        ),
        fails: false,
    })
}

fn sets_disk_warning(f: &Facts, need: u64) -> Option<Warning> {
    sets_low(f).filter(|l| *l)?;
    // one disk for both, already too full for the models: that warning says it
    if f.same_disk() && models_low(f, need) == Some(true) {
        return None;
    }
    Some(Warning {
        kind: "sets_disk",
        say: format!(
            "The disk your sets are on has {} free. Each version of an asset takes about 1 GB, so there is room for \
             only a few. Freeing space there makes room.",
            gb(f.sets_disk.free?)
        ),
        fails: false,
    })
}

fn tier(low: Option<bool>) -> &'static str {
    match low {
        Some(true) => "low",
        Some(false) => "ok",
        None => "unknown",
    }
}

/// The facts a dismissal stands on: chip kind, memory, macOS major version, each disk's tier and the step's need with
/// the models a first make loads. Free space moving within a tier, or a model being installed, keeps it.
pub fn key(f: &Facts, needs: &[ModelNeed]) -> String {
    let mut ids: Vec<&str> = needs.iter().map(|m| m.id.as_str()).collect();
    ids.sort_unstable();
    let need = models_need(needs);
    format!(
        "chip={:?};memory={};macos={};models_disk={};sets_disk={};draw={DRAW_GB};models={}",
        f.chip,
        f.memory_gb(),
        f.macos_major().map(|v| v.to_string()).unwrap_or_default(),
        tier(models_low(f, need)),
        tier(sets_low(f)),
        ids.join("+"),
    )
}

fn rows(f: &Facts, needs: &[ModelNeed], need: u64) -> Vec<Row> {
    let unknown = "Pipeline could not read this.".to_string();
    let chip = match f.chip {
        ChipKind::AppleSilicon => ("Apple Silicon, which Pipeline needs.".to_string(), false),
        ChipKind::Intel => (
            "Drawing the four views and taking the light out need Apple Silicon, so making from a picture or words \
             will not work here."
                .to_string(),
            true,
        ),
        ChipKind::Unknown => (unknown.clone(), false),
    };
    let g = f.memory_gb();
    let memory = match memory_tier(f) {
        None => (unknown.clone(), false),
        Some(_) if intel(f) => (
            "Drawing does not run on an Intel chip, so memory does not decide it.".to_string(),
            false,
        ),
        Some(0 | 1) => (memory_need(f).unwrap_or_default(), true),
        Some(2) => (
            format!(
                "Should be enough: drawing needs about {DRAW_GB} GB. Pipeline was tested only on a \
                 {TESTED_GB} GB Mac."
            ),
            false,
        ),
        Some(_) => (
            format!("Enough: drawing needs about {DRAW_GB} GB, measured on a {TESTED_GB} GB Mac."),
            false,
        ),
    };
    let macos = match f.macos_major() {
        None => (unknown.clone(), false),
        Some(_) if intel(f) => (
            "Drawing does not run on an Intel chip, so macOS does not decide it.".to_string(),
            false,
        ),
        Some(v) if v < MIN_MACOS => (
            format!(
                "Drawing the four views and taking the light out need macOS {MIN_MACOS} or later."
            ),
            true,
        ),
        Some(v) if v < TESTED_MACOS => (
            format!(
                "The drawing and light steps install on macOS {MIN_MACOS} or later. Pipeline was tested only on macOS {TESTED_MACOS}."
            ),
            false,
        ),
        Some(TESTED_MACOS) => ("The version Pipeline was tested on.".to_string(), false),
        Some(_) => (
            format!("Newer than macOS {TESTED_MACOS}, the only version Pipeline was tested on."),
            false,
        ),
    };
    let models_disk = match (f.models_disk.free, models_low(f, need)) {
        (Some(_), _) if intel(f) => (
            "Making from a picture or words will not work here, so these models are not needed."
                .to_string(),
            false,
        ),
        (Some(_), Some(true)) => (
            format!(
                "{} needs about {} for its models and the copy saved on its first drawing.",
                first_make(needs),
                gb(need)
            ),
            true,
        ),
        (Some(_), _) if need == 0 => ("Every model a first make needs is here.".to_string(), false),
        (Some(_), _) => (
            format!("Room for the models still to get, about {}.", gb(need)),
            false,
        ),
        (None, _) => (unknown.clone(), false),
    };
    let sets_disk = match (f.sets_disk.free, sets_low(f)) {
        (Some(_), Some(true)) => (
            "Each version of an asset takes about 1 GB, so there is room for only a few."
                .to_string(),
            true,
        ),
        (Some(_), _) => (
            "Each version of an asset takes about 1 GB.".to_string(),
            false,
        ),
        (None, _) => (unknown, false),
    };
    let free = |d: &Disk| {
        d.free
            .map(|b| format!("{} free", gb(b)))
            .unwrap_or_else(|| "Not known".into())
    };
    vec![
        Row {
            label: "Chip",
            value: if f.chip_name.is_empty() {
                "Not known".into()
            } else {
                f.chip_name.clone()
            },
            say: chip.0,
            warn: chip.1,
            fails: chip.1,
        },
        Row {
            label: "Memory",
            value: if g == 0 {
                "Not known".into()
            } else {
                format!("{g} GB")
            },
            say: memory.0,
            warn: memory.1,
            fails: false,
        },
        Row {
            label: "macOS",
            value: if f.macos.is_empty() {
                "Not known".into()
            } else {
                f.macos.clone()
            },
            say: macos.0,
            warn: macos.1,
            fails: macos.1,
        },
        Row {
            label: "Room for models",
            value: free(&f.models_disk),
            say: models_disk.0,
            warn: models_disk.1,
            fails: false,
        },
        Row {
            label: "Room for your sets",
            value: free(&f.sets_disk),
            say: sets_disk.0,
            warn: sets_disk.1,
            fails: false,
        },
    ]
}

/// What the download panel says for each model still to get, before Download.
fn fits(f: &Facts, needs: &[ModelNeed]) -> Vec<ModelFit> {
    let old_macos = f.macos_major().is_some_and(|v| v < MIN_MACOS);
    let line = |say: String, fails: bool| FitLine { say, fails };
    needs
        .iter()
        .filter_map(|m| {
            let mut lines = vec![];
            let draws = DRAWERS.contains(&m.id.as_str());
            let apple_only = draws || m.id == DELIGHT_MODEL;
            if apple_only && intel(f) {
                lines.push(line(
                    "This model needs Apple Silicon, so it will not run on this Mac.".into(),
                    true,
                ));
            } else if apple_only && old_macos {
                lines.push(line(
                    format!(
                        "This model needs macOS {MIN_MACOS} or later, so it will not run on this Mac yet."
                    ),
                    true,
                ));
            } else if intel(f) && BUILD_MODELS.contains(&m.id.as_str()) {
                lines.push(line(
                    "Building in 3D has never been tried on an Intel Mac.".into(),
                    false,
                ));
            }
            if draws {
                lines.extend(memory_sentence(f).map(|s| line(s, false)));
            }
            let cost = m.download + m.copy;
            let room = f
                .models_disk
                .free
                .filter(|free| !(apple_only && intel(f)) && m.download > 0 && *free < cost);
            if let Some(free) = room {
                lines.push(line(
                    if m.copy > 0 {
                        format!(
                            "This download is {}, and Pipeline saves a smaller {} copy of it on its first drawing, so it \
                             needs about {} of space. The disk models go on has {} free.",
                            gb_exact(m.download),
                            gb_exact(m.copy),
                            gb(cost),
                            gb(free)
                        )
                    } else {
                        format!(
                            "This download is {}, and the disk models go on has {} free.",
                            gb_exact(cost),
                            gb(free)
                        )
                    },
                    false,
                ));
            }
            (!lines.is_empty()).then(|| ModelFit {
                id: m.id.clone(),
                lines,
            })
        })
        .collect()
}

/// Judge the facts against the models a first make needs. `dismissed_key`: the key the person last closed the banner on.
pub fn judge(f: &Facts, needs: &[ModelNeed], dismissed_key: Option<&str>) -> Report {
    let need = models_need(needs);
    let warnings: Vec<Warning> = [
        chip_warning(f),
        macos_warning(f),
        memory_warning(f),
        models_disk_warning(f, needs, need),
        sets_disk_warning(f, need),
    ]
    .into_iter()
    .flatten()
    .collect();
    let key = key(f, needs);
    Report {
        dismissed: dismissed_key == Some(key.as_str()),
        rows: rows(f, needs, need),
        models: fits(f, needs),
        models_need: need,
        warnings,
        key,
        facts: f.clone(),
        measured: MEASURED.into(),
    }
}

// ---- reading this Mac ----

#[cfg(target_os = "macos")]
fn sysctl_bytes(name: &str) -> Option<Vec<u8>> {
    let c = std::ffi::CString::new(name).ok()?;
    let mut len: libc::size_t = 0;
    // SAFETY: a size query with a null buffer, then a read into a buffer of that size
    unsafe {
        if libc::sysctlbyname(
            c.as_ptr(),
            std::ptr::null_mut(),
            &mut len,
            std::ptr::null_mut(),
            0,
        ) != 0
        {
            return None;
        }
        let mut buf = vec![0u8; len];
        if libc::sysctlbyname(
            c.as_ptr(),
            buf.as_mut_ptr().cast(),
            &mut len,
            std::ptr::null_mut(),
            0,
        ) != 0
        {
            return None;
        }
        buf.truncate(len);
        Some(buf)
    }
}

#[cfg(not(target_os = "macos"))]
fn sysctl_bytes(_name: &str) -> Option<Vec<u8>> {
    None
}

fn sysctl_string(name: &str) -> Option<String> {
    let b = sysctl_bytes(name)?;
    let s = String::from_utf8_lossy(&b)
        .trim_end_matches('\0')
        .trim()
        .to_string();
    (!s.is_empty()).then_some(s)
}

fn sysctl_number(name: &str) -> Option<u64> {
    let b = sysctl_bytes(name)?;
    match b.len() {
        4 => Some(u32::from_ne_bytes(b[..4].try_into().ok()?) as u64),
        8 => Some(u64::from_ne_bytes(b[..8].try_into().ok()?)),
        _ => None,
    }
}

/// The nearest folder of `p` (or `p` itself) that exists: a models folder may not be made yet.
fn existing(p: &Path) -> Option<PathBuf> {
    let mut at = Some(p);
    while let Some(d) = at {
        if d.exists() {
            return Some(d.to_path_buf());
        }
        at = d.parent();
    }
    None
}

/// A folder on a drive that is not plugged in: `/Volumes/<name>/...` with no `/Volumes/<name>`. Its nearest existing
/// folder would be `/Volumes` on the startup disk, whose free space says nothing about that drive.
fn on_missing_volume(p: &Path) -> bool {
    let mut parts = p.components();
    let volumes = matches!(parts.next(), Some(std::path::Component::RootDir))
        && parts.next().is_some_and(|c| c.as_os_str() == "Volumes");
    match parts.next() {
        Some(name) if volumes => !Path::new("/Volumes").join(name).exists(),
        _ => false,
    }
}

/// Free space on the disk `path` is on, for this user (what a download may use). Not known for a drive that is not
/// plugged in.
pub fn read_disk(path: &Path) -> Disk {
    let at = if on_missing_volume(path) {
        None
    } else {
        existing(path)
    };
    let free = at.as_deref().and_then(|d| {
        use std::os::unix::ffi::OsStrExt;
        let c = std::ffi::CString::new(d.as_os_str().as_bytes()).ok()?;
        // SAFETY: statvfs fills the struct it is given
        unsafe {
            let mut s: libc::statvfs = std::mem::zeroed();
            (libc::statvfs(c.as_ptr(), &mut s) == 0).then(|| s.f_bavail as u64 * s.f_frsize as u64)
        }
    });
    let device = at.as_deref().and_then(|d| {
        use std::os::unix::fs::MetadataExt;
        std::fs::metadata(d).ok().map(|m| m.dev())
    });
    Disk {
        path: path.display().to_string(),
        free,
        device,
    }
}

/// Read this Mac: sysctl for the chip, memory and macOS version (no system_profiler: slow, and it reads serial numbers),
/// statvfs for the two folders.
pub fn read(models_dir: &Path, sets_dir: &Path) -> Facts {
    // hw.optional.arm64 is 1 on Apple Silicon also for a program running under Rosetta; it is missing on Intel
    let chip = match sysctl_number("hw.optional.arm64") {
        Some(1) => ChipKind::AppleSilicon,
        _ if sysctl_string("machdep.cpu.brand_string").is_some_and(|s| s.contains("Intel")) => {
            ChipKind::Intel
        }
        Some(_) => ChipKind::Intel,
        None => ChipKind::Unknown,
    };
    Facts {
        chip,
        chip_name: sysctl_string("machdep.cpu.brand_string").unwrap_or_default(),
        memory: sysctl_number("hw.memsize").unwrap_or(0),
        macos: sysctl_string("kern.osproductversion").unwrap_or_default(),
        models_disk: read_disk(models_dir),
        sets_disk: read_disk(sets_dir),
    }
}

// ---- pretending (the dev bridge and tests only) ----

/// Made-up hardware laid over what was read. Only the dev bridge's `--pretend-hardware` and the tests make one; the
/// app window has no way to.
#[derive(Debug, Clone, Default, PartialEq, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct Pretend {
    pub chip: Option<ChipKind>,
    pub chip_name: Option<String>,
    pub memory_gb: Option<u64>,
    pub macos: Option<String>,
    pub models_free_gb: Option<u64>,
    pub sets_free_gb: Option<u64>,
}

impl Pretend {
    /// A named made-up Mac, or JSON with the fields above.
    pub fn parse(s: &str) -> crate::Result<Pretend> {
        let apple = |name: &str, gb: u64, macos: &str| Pretend {
            chip: Some(ChipKind::AppleSilicon),
            chip_name: Some(name.into()),
            memory_gb: Some(gb),
            macos: Some(macos.into()),
            ..Pretend::default()
        };
        Ok(match s.trim() {
            "m1-16" => apple("Apple M1", 16, "14.6"),
            "m3-pro-36" => apple("Apple M3 Pro", 36, "15.3"),
            "m-64" => apple("Apple M4 Max", 64, "26.1"),
            "m-128" => apple("Apple M5 Max", 128, "27.2"),
            "intel" => Pretend {
                chip: Some(ChipKind::Intel),
                chip_name: Some("Intel Core i9".into()),
                memory_gb: Some(64),
                macos: Some("14.7".into()),
                ..Pretend::default()
            },
            "low-disk" => Pretend {
                models_free_gb: Some(40),
                sets_free_gb: Some(40),
                ..apple("Apple M5 Max", 128, "27.2")
            },
            "old-macos" => apple("Apple M1", 128, "13.6"),
            "many" => Pretend {
                models_free_gb: Some(40),
                sets_free_gb: Some(3),
                ..apple("Apple M2", 24, "13.6")
            },
            t if t.starts_with('{') => {
                serde_json::from_str(t).map_err(|e| format!("--pretend-hardware: {e}"))?
            }
            t => {
                return Err(format!(
                    "--pretend-hardware: no made-up Mac called {t:?} (m1-16, m3-pro-36, m-64, m-128, intel, low-disk, \
                     old-macos, many, or JSON)"
                ));
            }
        })
    }

    pub fn apply(&self, mut f: Facts) -> Facts {
        if let Some(c) = self.chip {
            f.chip = c;
        }
        if let Some(n) = &self.chip_name {
            f.chip_name = n.clone();
        }
        if let Some(g) = self.memory_gb {
            f.memory = g << 30;
        }
        if let Some(v) = &self.macos {
            f.macos = v.clone();
        }
        if let Some(g) = self.models_free_gb {
            f.models_disk.free = Some(g * 1_000_000_000);
        }
        if let Some(g) = self.sets_free_gb {
            f.sets_disk.free = Some(g * 1_000_000_000);
        }
        f
    }
}

// ---- the dismissal, beside the settings file ----

#[derive(Serialize, Deserialize)]
struct Dismissed {
    key: String,
}

pub fn dismissed_path(settings_path: &Path) -> PathBuf {
    settings_path.with_file_name("hardware-dismissed.json")
}

pub fn read_dismissed(settings_path: &Path) -> Option<String> {
    let t = std::fs::read_to_string(dismissed_path(settings_path)).ok()?;
    serde_json::from_str::<Dismissed>(&t).ok().map(|d| d.key)
}

pub fn write_dismissed(settings_path: &Path, key: &str) -> crate::Result<()> {
    let p = dismissed_path(settings_path);
    if let Some(d) = p.parent() {
        std::fs::create_dir_all(d).map_err(|e| format!("{}: {e}", d.display()))?;
    }
    let text = serde_json::to_string(&Dismissed { key: key.into() }).map_err(|e| e.to_string())?;
    let tmp = p.with_extension(format!("json.{}.tmp", std::process::id()));
    std::fs::write(&tmp, text + "\n").map_err(|e| format!("{}: {e}", tmp.display()))?;
    std::fs::rename(&tmp, &p).map_err(|e| format!("{}: {e}", p.display()))
}

#[cfg(test)]
#[path = "hardware_tests.rs"]
mod tests;
