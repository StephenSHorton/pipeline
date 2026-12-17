//! The made-up Macs of the hardware banner (docs/decisions.md D32): what each one is told, and when a dismissal holds.
use super::*;

const GB: u64 = 1_000_000_000;

fn disk(free_gb: u64, device: u64) -> Disk {
    Disk {
        path: "/x".into(),
        free: Some(free_gb * GB),
        device: Some(device),
    }
}

fn mac(chip: ChipKind, name: &str, memory_gb: u64, macos: &str) -> Facts {
    Facts {
        chip,
        chip_name: name.into(),
        memory: memory_gb << 30,
        macos: macos.into(),
        models_disk: disk(500, 1),
        sets_disk: disk(500, 1),
    }
}

fn apple(memory_gb: u64) -> Facts {
    mac(ChipKind::AppleSilicon, "Apple M5 Max", memory_gb, "27.2")
}

/// Nothing installed: the sizes of stages/models.json and the measured 8-bit copies.
fn nothing_installed() -> Vec<ModelNeed> {
    let m = |id: &str, download: u64, copy: u64| ModelNeed {
        id: id.into(),
        download,
        copy,
    };
    vec![
        m("trellis2", 14_978_067_840, 0),
        m("dinov3", 606_773_440, 0),
        m("birefnet", 882_749_024, 0),
        m("qwen-image-2512", 58_554_183_206, Q8_COPIES[0].1),
        m("qwen-image-edit-2511", 58_570_062_990, Q8_COPIES[1].1),
    ]
}

fn all_installed() -> Vec<ModelNeed> {
    nothing_installed()
        .into_iter()
        .map(|m| ModelNeed {
            download: 0,
            copy: 0,
            ..m
        })
        .collect()
}

fn kinds(r: &Report) -> Vec<&'static str> {
    r.warnings.iter().map(|w| w.kind).collect()
}

fn row<'a>(r: &'a Report, label: &str) -> &'a Row {
    r.rows.iter().find(|x| x.label == label).unwrap()
}

fn fit(r: &Report, id: &str) -> Vec<(String, bool)> {
    r.models
        .iter()
        .find(|m| m.id == id)
        .map(|m| m.lines.iter().map(|l| (l.say.clone(), l.fails)).collect())
        .unwrap_or_default()
}

#[test]
fn a_16_gb_m1_is_told_drawing_will_likely_fail_or_be_very_slow() {
    let r = judge(
        &mac(ChipKind::AppleSilicon, "Apple M1", 16, "14.6"),
        &nothing_installed(),
        None,
    );
    assert_eq!(kinds(&r), ["memory"]);
    assert!(r.warnings[0].say.starts_with(
        "This Mac has 16 GB of memory. Drawing the four views needs about 52 GB, so it will likely fail or be very slow."
    ));
    assert!(
        !r.warnings[0].fails,
        "a guess about the outcome, not a fact"
    );
    let memory = r.rows.iter().find(|x| x.label == "Memory").unwrap();
    assert_eq!(memory.value, "16 GB");
    assert!(memory.warn);
}

#[test]
fn a_36_gb_m3_pro_may_be_very_slow_or_fail() {
    let r = judge(
        &mac(ChipKind::AppleSilicon, "Apple M3 Pro", 36, "15.3"),
        &nothing_installed(),
        None,
    );
    assert_eq!(kinds(&r), ["memory"]);
    assert!(r.warnings[0].say.contains("36 GB of memory"));
    assert!(
        r.warnings[0]
            .say
            .contains("so it may be very slow or fail.")
    );
}

#[test]
fn a_64_gb_mac_gets_no_banner_and_settings_says_only_128_gb_was_tested() {
    let r = judge(
        &mac(ChipKind::AppleSilicon, "Apple M4 Max", 64, "26.1"),
        &nothing_installed(),
        None,
    );
    assert!(r.warnings.is_empty(), "{:?}", r.warnings);
    let memory = r.rows.iter().find(|x| x.label == "Memory").unwrap();
    assert!(!memory.warn);
    assert!(
        memory.say.contains("tested only on a 128 GB Mac"),
        "{}",
        memory.say
    );
    let macos = r.rows.iter().find(|x| x.label == "macOS").unwrap();
    assert!(
        macos.say.contains("tested only on macOS 27"),
        "{}",
        macos.say
    );
}

#[test]
fn a_128_gb_mac_gets_no_banner() {
    let r = judge(&apple(128), &nothing_installed(), None);
    assert!(r.warnings.is_empty());
    assert!(r.rows.iter().all(|x| !x.warn));
    assert!(
        r.models.is_empty(),
        "nothing to say before any download: {:?}",
        r.models
    );
}

#[test]
fn an_intel_mac_is_told_first_that_a_picture_or_words_will_not_work() {
    let mut f = mac(ChipKind::Intel, "Intel Core i9", 16, "13.6");
    f.models_disk.free = Some(40 * GB);
    let r = judge(&f, &nothing_installed(), None);
    // the chip says it all: not "update macOS", not "may be slow", not "free space for models that cannot run"
    assert_eq!(kinds(&r), ["chip"]);
    assert!(r.warnings[0].fails);
    assert_eq!(
        r.warnings[0].say,
        "This Mac has an Intel chip. Drawing the four views needs Apple Silicon, so making from a picture or words will \
         not work here. Dropping in a finished 3D model still works."
    );
    // Settings: the chip row is red; memory, macOS and room for models do not claim anything about drawing
    let chip = row(&r, "Chip");
    assert!(chip.warn && chip.fails);
    for label in ["Memory", "macOS", "Room for models"] {
        let x = row(&r, label);
        assert!(!x.warn && !x.fails, "{label}: {}", x.say);
        assert!(!x.say.contains("enough"), "{label}: {}", x.say);
    }
    assert_eq!(row(&r, "Memory").value, "16 GB");
    assert!(row(&r, "Memory").say.contains("Intel"));
    let at_64 = judge(
        &mac(ChipKind::Intel, "Intel Core i9", 64, "14.7"),
        &nothing_installed(),
        None,
    );
    assert!(
        !row(&at_64, "Memory").say.contains("Should be enough"),
        "{}",
        row(&at_64, "Memory").say
    );
    // the drawers cannot run there at all (red); the build was never tried, which is said as that
    assert_eq!(
        fit(&r, "qwen-image-2512"),
        [(
            "This model needs Apple Silicon, so it will not run on this Mac.".to_string(),
            true
        )]
    );
    assert_eq!(
        fit(&r, "trellis2"),
        [(
            "Building in 3D has never been tried on an Intel Mac.".to_string(),
            false
        )]
    );
}

#[test]
fn low_disk_says_about_111_gb_for_a_first_make_with_nothing_installed() {
    let mut f = apple(128);
    f.models_disk.free = Some(40 * GB);
    let r = judge(&f, &nothing_installed(), None);
    assert_eq!(kinds(&r), ["models_disk"]);
    assert_eq!(
        r.warnings[0].say,
        "A first make from words needs about 111 GB of space for its models and the copy Pipeline saves on its first \
         drawing, and the disk they go on has 40 GB free. Freeing space there makes room."
    );
    assert!(
        !r.warnings[0].say.contains("ownload"),
        "the copy is not downloaded"
    );
    let room = row(&r, "Room for models");
    assert!(room.warn && !room.fails);
    // the panel says it before Download, per model: the download, the copy and what they add up to
    assert_eq!(
        fit(&r, "qwen-image-2512"),
        [(
            "This download is 58.6 GB, and Pipeline saves a smaller 36.1 GB copy of it on its first drawing, so it needs \
             about 95 GB of space. The disk models go on has 40 GB free."
                .to_string(),
            false
        )]
    );
    assert!(
        r.models.iter().all(|m| m.id != "trellis2"),
        "15 GB fits in 40 GB"
    );
}

#[test]
fn installed_models_count_as_nothing_to_download() {
    let mut f = apple(128);
    f.models_disk.free = Some(40 * GB);
    let r = judge(&f, &all_installed(), None);
    assert!(r.warnings.is_empty());
    assert_eq!(r.models_need, 0);
    // one drawer installed is enough for a first make: the other is not counted on top
    let mut needs = nothing_installed();
    for m in &mut needs {
        if m.id != "qwen-image-edit-2511" {
            m.download = 0;
            m.copy = 0;
        }
    }
    assert_eq!(models_need(&needs), 0);
}

#[test]
fn the_disk_line_names_the_make_it_counts() {
    let mut f = apple(128);
    f.models_disk.free = Some(10 * GB);
    // the words drawer installed, the picture one not: the cheaper make is from words, with only the build to get
    let mut needs = nothing_installed();
    needs[3].download = 0;
    needs[3].copy = 0;
    let r = judge(&f, &needs, None);
    assert!(
        r.warnings[0]
            .say
            .starts_with("A first make from words needs about 16 GB"),
        "{}",
        r.warnings[0].say
    );
    // the picture drawer installed instead: the make it counts is from a picture
    let mut needs = nothing_installed();
    needs[4].download = 0;
    needs[4].copy = 0;
    let r = judge(&f, &needs, None);
    assert!(
        r.warnings[0]
            .say
            .starts_with("A first make from a picture needs about 16 GB"),
        "{}",
        r.warnings[0].say
    );
}

#[test]
fn an_old_macos_is_told_it_needs_macos_14() {
    let r = judge(
        &mac(ChipKind::AppleSilicon, "Apple M1", 128, "13.6"),
        &nothing_installed(),
        None,
    );
    assert_eq!(kinds(&r), ["macos"]);
    assert!(r.warnings[0].fails);
    assert!(r.warnings[0].say.contains("macOS 13"));
    assert!(r.warnings[0].say.contains("needs macOS 14 or later"));
    assert!(
        r.warnings[0]
            .say
            .contains("Dropping in a finished 3D model still works.")
    );
    // a fact, so red in Settings and over Download too, not only in the banner
    let macos = row(&r, "macOS");
    assert!(macos.warn && macos.fails);
    assert!(fit(&r, "qwen-image-2512").iter().all(|(_, fails)| *fails));
}

#[test]
fn a_macos_newer_than_the_tested_one_is_not_called_tested() {
    let say = |v: &str| {
        row(
            &judge(
                &mac(ChipKind::AppleSilicon, "Apple M5 Max", 128, v),
                &nothing_installed(),
                None,
            ),
            "macOS",
        )
        .say
        .clone()
    };
    assert_eq!(say("27.2"), "The version Pipeline was tested on.");
    assert_eq!(
        say("28.0"),
        "Newer than macOS 27, the only version Pipeline was tested on."
    );
    assert_ne!(say("29.1"), "The version Pipeline was tested on.");
}

#[test]
fn a_full_disk_for_the_sets_warns_and_one_disk_is_not_warned_twice() {
    let mut f = apple(128);
    f.sets_disk = disk(3, 2);
    let r = judge(&f, &all_installed(), None);
    assert_eq!(kinds(&r), ["sets_disk"]);
    assert!(r.warnings[0].say.contains("3.0 GB free"));
    assert!(
        r.warnings[0]
            .say
            .contains("Freeing space there makes room.")
    );
    // one disk for both, already too full for the models: one warning
    f.models_disk = disk(3, 2);
    let r = judge(&f, &nothing_installed(), None);
    assert_eq!(kinds(&r), ["models_disk"]);
}

#[test]
fn several_warnings_come_worst_first() {
    let mut f = mac(ChipKind::AppleSilicon, "Apple M2", 16, "13.6");
    f.models_disk = disk(40, 1);
    f.sets_disk = disk(3, 2);
    let r = judge(&f, &nothing_installed(), None);
    assert_eq!(kinds(&r), ["macos", "memory", "models_disk", "sets_disk"]);
    // Intel comes before all of them (and makes the macOS, memory and models' room moot)
    f.chip = ChipKind::Intel;
    let r = judge(&f, &nothing_installed(), None);
    assert_eq!(kinds(&r), ["chip", "sets_disk"]);
}

#[test]
fn every_warning_has_its_marked_row_so_the_banner_count_matches_settings() {
    // one disk for both, too full for the models: the sets' warning is folded into the models' one, but the sets row
    // is still marked, so the banner's "N more" counts marked rows (app/src/kit/this-mac/mac.ts)
    let mut f = mac(ChipKind::AppleSilicon, "Apple M2", 24, "13.6");
    f.models_disk = disk(3, 1);
    f.sets_disk = disk(3, 1);
    let r = judge(&f, &nothing_installed(), None);
    let marked = r.rows.iter().filter(|x| x.warn).count();
    assert_eq!(kinds(&r), ["macos", "memory", "models_disk"]);
    assert_eq!(marked, 4);
    for w in &r.warnings {
        let label = match w.kind {
            "chip" => "Chip",
            "macos" => "macOS",
            "memory" => "Memory",
            "models_disk" => "Room for models",
            _ => "Room for your sets",
        };
        let x = row(&r, label);
        assert!(x.warn && x.fails == w.fails, "{label}");
    }
}

#[test]
fn no_sentence_ever_gives_a_time() {
    let mut low = apple(128);
    low.models_disk = disk(3, 2);
    low.sets_disk = disk(3, 2);
    let macs = [
        mac(ChipKind::AppleSilicon, "Apple M1", 16, "14.6"),
        mac(ChipKind::AppleSilicon, "Apple M3 Pro", 36, "15.3"),
        apple(64),
        apple(128),
        mac(ChipKind::Intel, "Intel Core i9", 64, "14.7"),
        mac(ChipKind::AppleSilicon, "Apple M1", 128, "13.6"),
        mac(ChipKind::Unknown, "", 0, ""),
        low,
    ];
    let times = ["second", "minute", "hour", " day", "week", " s ", " min"];
    for f in &macs {
        let r = judge(f, &nothing_installed(), None);
        let mut all: Vec<String> = r.warnings.iter().map(|w| w.say.clone()).collect();
        all.extend(r.rows.iter().map(|x| x.say.clone()));
        all.extend(
            r.models
                .iter()
                .flat_map(|m| m.lines.iter().map(|l| l.say.clone())),
        );
        for s in all {
            for t in times {
                assert!(!s.to_lowercase().contains(t), "{t:?} in {s:?}");
            }
        }
    }
}

#[test]
fn unknown_facts_warn_nothing_and_say_so() {
    let f = Facts {
        chip: ChipKind::Unknown,
        chip_name: String::new(),
        memory: 0,
        macos: String::new(),
        models_disk: Disk {
            path: "/x".into(),
            free: None,
            device: None,
        },
        sets_disk: Disk {
            path: "/x".into(),
            free: None,
            device: None,
        },
    };
    let r = judge(&f, &nothing_installed(), None);
    assert!(r.warnings.is_empty());
    assert!(
        r.rows
            .iter()
            .all(|x| x.say == "Pipeline could not read this." && x.value == "Not known")
    );
}

#[test]
fn a_dismissal_holds_while_the_facts_stay_in_their_tiers() {
    let mut f = mac(ChipKind::AppleSilicon, "Apple M1", 16, "14.6");
    f.models_disk.free = Some(40 * GB);
    let first = judge(&f, &nothing_installed(), None);
    assert!(!first.dismissed);
    let closed = Some(first.key.as_str());
    assert!(judge(&f, &nothing_installed(), closed).dismissed);

    // free space moves within its tier, and a model is installed: still closed
    f.models_disk.free = Some(31 * GB);
    let mut fewer = nothing_installed();
    fewer[0].download = 0;
    assert!(judge(&f, &fewer, closed).dismissed);
    f.sets_disk.free = Some(400 * GB);
    assert!(judge(&f, &fewer, closed).dismissed);

    // the disk moves across the line: back
    f.models_disk.free = Some(300 * GB);
    assert!(!judge(&f, &fewer, closed).dismissed);
    f.models_disk.free = Some(40 * GB);

    // more memory: back
    let mut more = f.clone();
    more.memory = 24 << 30;
    assert!(!judge(&more, &fewer, closed).dismissed);

    // a new macOS major version: back
    let mut newer = f.clone();
    newer.macos = "15.0".into();
    assert!(!judge(&newer, &fewer, closed).dismissed);

    // a new step need (Marigold joins the first make): back
    let mut with_delight = fewer.clone();
    with_delight.push(ModelNeed {
        id: DELIGHT_MODEL.into(),
        download: 10 * GB,
        copy: 0,
    });
    assert!(!judge(&f, &with_delight, closed).dismissed);
}

#[test]
fn the_dismissal_is_kept_in_its_own_file_beside_the_settings() {
    let dir = tempfile::tempdir().unwrap();
    let settings = dir.path().join("settings.json");
    assert_eq!(read_dismissed(&settings), None);
    write_dismissed(&settings, "chip=AppleSilicon;memory=16").unwrap();
    assert_eq!(
        read_dismissed(&settings).as_deref(),
        Some("chip=AppleSilicon;memory=16")
    );
    assert!(dir.path().join("hardware-dismissed.json").is_file());
    assert!(!settings.exists(), "the settings file is not touched");
}

#[test]
fn pretend_macs_parse_and_lay_over_what_was_read() {
    let real = apple(128);
    let m1 = Pretend::parse("m1-16").unwrap().apply(real.clone());
    assert_eq!(m1.memory_gb(), 16);
    assert_eq!(m1.chip_name, "Apple M1");
    assert_eq!(m1.models_disk, real.models_disk, "the disks stay as read");
    let low = Pretend::parse("low-disk").unwrap().apply(real.clone());
    assert_eq!(low.models_disk.free, Some(40 * GB));
    let j = Pretend::parse(r#"{"chip": "intel", "memory_gb": 8}"#)
        .unwrap()
        .apply(real);
    assert_eq!((j.chip, j.memory_gb()), (ChipKind::Intel, 8));
    assert!(Pretend::parse("m9-1024").is_err());
    assert!(Pretend::parse(r#"{"ram": 8}"#).is_err());
}

#[test]
fn this_mac_reads_its_own_facts() {
    let dir = tempfile::tempdir().unwrap();
    let f = read(&dir.path().join("not/made/yet"), dir.path());
    if cfg!(target_os = "macos") {
        assert!(f.memory > 0);
        assert!(f.macos_major().is_some(), "{:?}", f.macos);
        assert_ne!(f.chip, ChipKind::Unknown);
        assert!(
            f.models_disk.free.is_some(),
            "read from the nearest folder that exists"
        );
        assert_eq!(f.models_disk.device, f.sets_disk.device);
        let memsize = std::process::Command::new("/usr/sbin/sysctl")
            .args(["-n", "hw.memsize"])
            .output()
            .unwrap();
        let memsize: u64 = String::from_utf8_lossy(&memsize.stdout)
            .trim()
            .parse()
            .unwrap();
        assert_eq!(f.memory, memsize);
    }
    // the chip it was built for, read the same way under Rosetta (hw.optional.arm64)
    #[cfg(all(target_os = "macos", target_arch = "aarch64"))]
    assert_eq!(f.chip, ChipKind::AppleSilicon);
    #[cfg(all(target_os = "macos", target_arch = "x86_64"))]
    assert_ne!(f.chip, ChipKind::Unknown);
}

#[test]
fn a_models_folder_on_a_drive_that_is_not_plugged_in_is_not_known() {
    let gone = read_disk(Path::new(
        "/Volumes/pipeline-test-drive-not-plugged-in/models",
    ));
    assert_eq!((gone.free, gone.device), (None, None));
    // a folder not made yet on a disk that is there still reads that disk
    let dir = tempfile::tempdir().unwrap();
    assert!(read_disk(&dir.path().join("not/made/yet")).free.is_some());
    if Path::new("/Volumes").is_dir() {
        assert!(!on_missing_volume(Path::new("/Volumes")));
    }
}

#[test]
fn sizes_read_as_finder_counts_them() {
    assert_eq!(gb(111_123_456_789), "111 GB");
    assert_eq!(gb(5_800_000_000), "5.8 GB");
    assert_eq!(gb(900_000_000), "900 MB");
    // as the Download button counts a download, so the line over it gives the same number
    assert_eq!(gb_exact(58_554_183_206), "58.6 GB");
    assert_eq!(gb_exact(5_800_000_000), "5.8 GB");
}
