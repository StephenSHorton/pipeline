//! Presentations that explain themselves (docs/decisions.md D79): what a presentation holds beside its models. Heat maps
//! measured by `stages/edit/explain.py` (the only place anything is measured), marks painted on the models by an agent or
//! by the person, what both say about them, and the answers to what an agent asks.
//!
//! ```text
//! <beside the settings>/presented/<id>/
//!     present.json            the presentation (present.rs), its marks and talk, and the log of what the person did
//!     1-measure.json          a `Measured`: written by explain.py, again after every clip
//!     1-before.0.heat, 1-now.0.heat ...   item 1's first clip, every triangle at every moment
//!     look-1.png ...          pictures an agent asked for
//! ```
//!
//! Who said what is never read from an argument: the agents' commands make `Who::Agent` entries, the `person_*` commands
//! `Who::Person` ones, and those are served by the window's own `invoke` and by the dev bridge only.
use crate::api::{Ctx, Refusal};
use crate::explain_run::{self as run, find_places, has_clip};
use crate::present::{Item, Kept, Presented};
use crate::service::Service;
use crate::versions;
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::BTreeMap;
use std::path::Path;
use std::sync::LazyLock;
use std::time::{Duration, Instant};

/// What a heat map shows.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Kind {
    Stretch,
    Moved,
    Twitch,
    Folded,
}

pub const KINDS: [&str; 4] = ["stretch", "moved", "twitch", "folded"];

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Side {
    Before,
    Now,
}

/// Where a mark's paint is.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum MarkSide {
    Before,
    Now,
    #[default]
    Both,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Who {
    Agent,
    Person,
}

/// A round patch of paint. `at`: a place in the model's rest space, metres; `r`: how far it reaches there.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct Spot {
    pub at: [f64; 3],
    pub r: f64,
}

/// A camera: degrees round the model (0 from +z, 90 from +x) and up, and how many times closer than the whole model. `target`: what
/// it looks at, from the middle of the whole view, in shares of how far off that is seen from. None: the mark itself.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct MarkView {
    pub az: f64,
    pub el: f64,
    pub zoom: f64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub target: Option<[f64; 3]>,
}

/// Something said: under a mark, or in general.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Said {
    pub who: Who,
    pub by: String,
    pub text: String,
    /// When (ISO).
    pub made: String,
}

/// The largest value of a heat map in a mark's paint over the whole clip, on each side: the same measure as `MeasuredKind::most` of the
/// whole skin. None: not measured there.
#[derive(Debug, Clone, Copy, PartialEq, Default, Serialize, Deserialize)]
pub struct Numbers {
    pub before: Option<f64>,
    pub now: Option<f64>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Mark {
    /// Kept in the next round.
    pub id: String,
    /// Its number, never given twice in one round. The person's own keeps its in the next round; the next round's new ones take the free
    /// numbers from 1.
    pub n: u32,
    /// Which item, from 1, as in the files' names.
    pub item: u32,
    pub side: MarkSide,
    pub who: Who,
    pub by: String,
    pub made: String,
    /// Empty while it is being placed, or when it could not be (`problem`).
    pub spots: Vec<Spot>,
    pub clip: Option<String>,
    /// The moment it is about, a share of the clip from 0 up to 1. None: any.
    pub at: Option<f64>,
    pub view: Option<MarkView>,
    /// The heat map it is about: opening it shows that one, when one is on.
    #[serde(default)]
    pub heat: Option<Kind>,
    /// Where it is, in words ("left front leg top, inner side"), once explain.py has looked.
    #[serde(default)]
    pub place: Option<String>,
    /// The bones that hold the skin there, the strongest first.
    #[serde(default)]
    pub bones: Vec<String>,
    /// What was measured there, once it is.
    #[serde(default)]
    pub numbers: BTreeMap<Kind, Numbers>,
    pub text: String,
    #[serde(default)]
    pub replies: Vec<Said>,
    #[serde(default)]
    pub done: bool,
    /// Why it stands nowhere, for the agent that made it.
    #[serde(default)]
    pub problem: Option<String>,
    /// The round it was made in.
    #[serde(default = "one")]
    pub round: u32,
}

pub fn one() -> u32 {
    1
}

/// What an agent asks, and what the person picked. They may change it.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Ask {
    pub text: String,
    /// One is picked with a click. Default: Before, Now.
    pub options: Vec<String>,
    #[serde(default)]
    pub answer: Option<Answer>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Answer {
    pub pick: Option<String>,
    pub text: Option<String>,
    pub made: String,
}

/// A presentation of the same thread, for the Round picker.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Round {
    pub id: String,
    pub round: u32,
    pub title: String,
    pub at: String,
}

/// What the person did, in order: what `wait_presentation` answers. Kept beside the presentation in present.json.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Act {
    /// Counts up, on through later rounds.
    pub seq: u64,
    pub what: Did,
    /// The item it is about, from 1. None: the whole presentation.
    pub item: Option<u32>,
    /// The mark's number.
    pub mark: Option<u32>,
    pub pick: Option<String>,
    pub text: Option<String>,
    pub made: String,
    /// The round it was done in: `mark` is a number of that round.
    #[serde(default = "one")]
    pub round: u32,
}

impl Act {
    /// Whether it is about this mark, and not about one of an earlier round that had its number.
    pub fn about(&self, m: &Mark) -> bool {
        self.mark == Some(m.n) && self.round >= m.round
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Did {
    /// A new mark.
    Mark,
    /// Other words on a mark of theirs.
    Change,
    /// Took a mark of theirs away.
    Remove,
    Reply,
    /// Said, with no mark.
    Message,
    Answer,
    /// Ticked a mark off.
    Done,
    /// Opened it again.
    Reopen,
}

/// `presentation-event`: read it again. A window that shows it updates in place.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct PresentationEvent {
    pub id: String,
    pub rev: u64,
    pub what: Changed,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Changed {
    /// Marks, replies, messages, answers: `read_presentation`.
    Talk,
    /// Whether an agent listens, or what it has heard: `read_presentation`; `rev` is as it was.
    Listening,
    /// `read_measured`; `rev` is as it was.
    Measured,
}

// ---- what explain.py measures ----

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum MeasureState {
    /// Its turn has not come.
    #[default]
    Waiting,
    Measuring,
    Ready,
    /// `why` says why nothing was measured.
    Failed,
}

/// How a place on the before is found on the now.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum MovedBy {
    /// The same mesh: each point against itself.
    Point,
    /// Another mesh: against the nearest place on the surface.
    Nearest,
}

/// What percentages are of.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Per {
    #[default]
    Height,
    /// A flat model: its longest side.
    Length,
}

/// `<item>-measure.json`: everything measured of one item.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Measured {
    pub item: u32,
    pub state: MeasureState,
    pub why: Option<String>,
    /// Metres; 100% of every percentage.
    #[serde(default)]
    pub size: f64,
    #[serde(default)]
    pub per: Per,
    /// None: there is no before.
    #[serde(default)]
    pub moved_by: Option<MovedBy>,
    /// In the order asked, as they are finished. A still model has one, with no clip.
    #[serde(default)]
    pub clips: Vec<MeasuredClip>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct MeasuredClip {
    pub clip: Option<String>,
    /// Rows in the heat files and points in every curve: point k is the moment k / moments. 1 for a still model.
    pub moments: u32,
    pub before: Option<MeasuredSide>,
    pub now: MeasuredSide,
    /// Where each kind changed the most, the largest change first. Only for one mesh before and now (`MovedBy::Point`).
    #[serde(default)]
    pub changed: BTreeMap<Kind, Vec<ChangedPlace>>,
}

/// A place that got better or worse: the largest value there over the clip, before and now.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ChangedPlace {
    pub better: bool,
    pub before: f64,
    pub now: f64,
    /// The moment the worse of the two is at its worst.
    pub at: f64,
    pub spot: Spot,
    pub bones: Vec<String>,
    pub place: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct MeasuredSide {
    /// Its heat file in the presentation's folder. None: nothing to show, or `why`.
    pub heat: Option<String>,
    pub why: Option<String>,
    /// Of its skin: as many as the heat file has in a row.
    pub triangles: u32,
    /// None: it has no such clip and stands.
    pub seconds: Option<f64>,
    #[serde(default)]
    pub kinds: BTreeMap<Kind, MeasuredKind>,
    /// Kinds that could not be measured here, and why.
    #[serde(default)]
    pub missing: BTreeMap<Kind, String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct MeasuredKind {
    /// At each moment, % of the skin's area past the kind's `start`; for `moved` the mean distance, % of the size.
    pub curve: Vec<f64>,
    pub mean: f64,
    pub peak: f64,
    /// The share of the clip where the curve is highest.
    pub peak_at: f64,
    /// The largest value of any triangle at any moment, also of one too small to be a worst place; for `stretch` the one furthest from 1.
    pub most: f64,
    /// Places apart from each other, the worst first.
    pub worst: Vec<Worst>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Worst {
    /// In the kind's unit: times its rest size (`stretch`: under 1 is squashed), or % of the size.
    pub value: f64,
    pub at: f64,
    /// Rest space, metres.
    pub spot: Spot,
    pub bones: Vec<String>,
    /// In words, or the strongest bone's name.
    pub place: String,
}

// ---- app/explain.json ----

#[derive(Debug, Clone, Deserialize)]
pub struct Limits {
    pub triangles: usize,
    pub clips: usize,
    pub moments: u32,
    pub cells: usize,
    pub worst: usize,
    pub marks: usize,
    pub spots: usize,
    pub text: usize,
    pub say: usize,
    pub ask: usize,
    pub options: usize,
    pub option: usize,
    pub replies: usize,
    pub talk: usize,
    pub log: usize,
    pub pictures: usize,
    pub wait: u64,
}

pub fn limits() -> &'static Limits {
    static L: LazyLock<Limits> = LazyLock::new(|| {
        let v: Value =
            serde_json::from_str(include_str!("../../explain.json")).expect("app/explain.json");
        serde_json::from_value(v["limits"].clone()).expect("app/explain.json's limits")
    });
    &L
}

// ---- the commands (api.rs has their arguments and help) ----

/// How long a mark on a worst place, or a picture with heat, waits for the measuring.
const WAIT_MEASURED: Duration = Duration::from_secs(60);
/// The person, as their entries are signed. No agent may sign so.
const PERSON: &str = "You";

fn out(v: impl Serialize) -> Result<Value, Refusal> {
    serde_json::to_value(v).map_err(|e| Refusal::new(e.to_string()))
}

fn id_of(a: &Value) -> &str {
    a["id"].as_str().unwrap_or("")
}

fn tell(ctx: &Ctx, ev: Option<PresentationEvent>) {
    if let Some(ev) = ev {
        ctx.sink.presentation(&ev);
    }
}

// ---- what is written, checked ----

fn short(text: &str, most: usize, what: &str) -> Result<(), Refusal> {
    let n = text.chars().count();
    if n > most {
        return Err(Refusal::new(format!(
            "{what}: at most {most} characters (this has {n})"
        )));
    }
    Ok(())
}

/// Text as it was written, without control characters but the newline. Empty: refused.
fn words(v: &Value, what: &str) -> Result<String, Refusal> {
    let t = maybe_words(v, what)?;
    if t.trim().is_empty() {
        return Err(Refusal::new(format!("{what} is empty")));
    }
    Ok(t)
}

fn maybe_words(v: &Value, what: &str) -> Result<String, Refusal> {
    let t: String = v
        .as_str()
        .unwrap_or("")
        .chars()
        .filter(|c| *c == '\n' || !c.is_control())
        .collect();
    short(&t, limits().text, what)?;
    Ok(t)
}

/// One line of at most `most` characters. None: nothing was given.
pub fn line_of(v: &Value, most: usize, what: &str) -> Result<Option<String>, Refusal> {
    let t: String = v
        .as_str()
        .unwrap_or("")
        .chars()
        .map(|c| if c.is_control() { ' ' } else { c })
        .collect();
    let t = t.trim();
    short(t, most, what)?;
    Ok(Some(t.to_string()).filter(|t| !t.is_empty()))
}

/// Characters nobody sees: they turn a name round, or hide in it.
fn unseen(c: char) -> bool {
    matches!(c, '\u{ad}' | '\u{34f}' | '\u{61c}' | '\u{115f}' | '\u{1160}' | '\u{17b4}' | '\u{17b5}' | '\u{180b}'..='\u{180f}' | '\u{200b}'..='\u{200f}'
        | '\u{2028}'..='\u{202e}' | '\u{2060}'..='\u{206f}' | '\u{3164}' | '\u{fe00}'..='\u{fe0f}' | '\u{feff}' | '\u{ffa0}'
        | '\u{fff0}'..='\u{fffb}' | '\u{e0000}'..='\u{e0fff}')
}

/// The letter of "you" a letter looks like. Anything else is itself, in lower case.
fn plain(c: char) -> char {
    let c = match c {
        // letters for mathematics: thirteen alphabets of 26 capitals and 26 small ones
        '\u{1d400}'..='\u{1d6a3}' => char::from(b'a' + ((c as u32 - 0x1d400) % 26) as u8),
        '\u{ff21}'..='\u{ff3a}' | '\u{ff41}'..='\u{ff5a}' => {
            char::from(b'a' + ((c as u32 - 0xff21) % 32) as u8)
        }
        '\u{24b6}'..='\u{24e9}' => char::from(b'a' + ((c as u32 - 0x24b6) % 26) as u8),
        c => c.to_lowercase().next().unwrap_or(c),
    };
    match c {
        'ý' | 'ÿ' | 'ŷ' | 'ƴ' | 'ɏ' | 'ỳ' | 'ỵ' | 'ỷ' | 'ỹ' | 'ʏ' | 'у' | 'ү' | 'ұ' | 'ў' | 'ӯ'
        | 'ӱ' | 'ӳ' | 'γ' | 'ყ' | '¥' => 'y',
        'ò'..='ö'
        | 'ø'
        | 'ō'
        | 'ŏ'
        | 'ő'
        | 'ơ'
        | 'ǒ'
        | 'ȯ'
        | 'ọ'
        | 'ỏ'
        | 'ο'
        | 'ό'
        | 'σ'
        | 'о'
        | 'ӧ'
        | 'օ'
        | 'ס'
        | 'ᴏ'
        | '०'
        | '০'
        | '๐'
        | '0'
        | '○' => 'o',
        'ù'..='ü'
        | 'ũ'
        | 'ū'
        | 'ŭ'
        | 'ů'
        | 'ű'
        | 'ų'
        | 'ư'
        | 'ǔ'
        | 'ụ'
        | 'ủ'
        | 'υ'
        | 'ύ'
        | 'ս'
        | 'ц'
        | 'ᴜ'
        | 'ʊ' => 'u',
        c => c,
    }
}

/// How an agent signs. Never as the person: a name that begins with "you", however it is dressed up, is refused.
pub fn signer(v: &Value) -> Result<String, Refusal> {
    let by = line_of(v, 60, "by")?.unwrap_or_default();
    let by: String = by.chars().filter(|c| !unseen(*c)).collect();
    let by = match by.trim() {
        "" => "An agent".to_string(),
        by => by.to_string(),
    };
    // marks that only stand on a letter are not letters: "y\u{301}ou"
    let on = |c: &char| !matches!(c, '\u{300}'..='\u{36f}');
    let bare: String = by.chars().filter(on).map(plain).collect();
    let words = || {
        bare.split(|c: char| !c.is_alphanumeric())
            .filter(|w| !w.is_empty())
    };
    let first = words()
        .next()
        .unwrap_or("")
        .trim_end_matches(|c: char| c.is_ascii_digit());
    // "Y o u"
    let spelled: String = words().take_while(|w| w.chars().count() == 1).collect();
    let you = PERSON.to_lowercase();
    if first == you || spelled == you || words().collect::<String>() == you {
        return Err("by: \"You\" is how the person's own words are signed; give your name".into());
    }
    Ok(by)
}

/// What an agent asks of `whose`.
pub fn ask_of(v: &Value, whose: &str) -> Result<Option<Ask>, Refusal> {
    if v.is_null() {
        return Ok(None);
    }
    let text = line_of(&v["text"], limits().ask, &format!("{whose}, ask"))?
        .ok_or_else(|| Refusal::new(format!("{whose}, ask: the question is empty")))?;
    let mut options: Vec<String> = vec![];
    for o in v["options"].as_array().into_iter().flatten() {
        let what = format!("{whose}, ask, an option");
        let o = line_of(o, limits().option, &what)?
            .ok_or_else(|| Refusal::new(format!("{what} is empty")))?;
        if options.contains(&o) {
            return Err(Refusal::new(format!("{what}: \"{o}\" is there twice")));
        }
        options.push(o);
    }
    if options.is_empty() {
        options = vec!["Before".into(), "Now".into()];
    }
    if options.len() < 2 || options.len() > limits().options {
        return Err(Refusal::new(format!(
            "{whose}, ask: 2 to {} options",
            limits().options
        )));
    }
    Ok(Some(Ask {
        text,
        options,
        answer: None,
    }))
}

/// A mark still to be made: checked, and where it stands as far as that is known.
#[derive(Debug, Clone)]
pub struct NewMark {
    pub item: u32,
    pub side: MarkSide,
    pub spots: Vec<Spot>,
    pub clip: Option<String>,
    pub at: Option<f64>,
    pub view: Option<MarkView>,
    pub heat: Option<Kind>,
    pub place: Option<String>,
    pub bones: Vec<String>,
    pub numbers: BTreeMap<Kind, Numbers>,
    pub text: String,
    /// What explain.py still has to look up: a place, or (None) only its words and numbers.
    pub look: Option<Option<Value>>,
}

/// Where explain.py says a mark stands.
#[derive(Debug, Clone, Deserialize)]
pub struct Found {
    pub spots: Vec<Spot>,
    #[serde(default)]
    pub clip: Option<String>,
    #[serde(default)]
    pub at: Option<f64>,
    #[serde(default)]
    pub view: Option<MarkView>,
    #[serde(default)]
    pub place: Option<String>,
    #[serde(default)]
    pub bones: Vec<String>,
    #[serde(default)]
    pub numbers: BTreeMap<Kind, Numbers>,
}

/// A place that only the measuring knows.
pub fn measured_place(p: &Value) -> bool {
    !(p["worst"].is_null() && p["changed"].is_null())
}

/// A place is named exactly one way.
fn check_place(p: &Value, whose: &str) -> Result<(), Refusal> {
    let forms = [
        "{at, r}",
        "{spots}",
        "{bone, r}",
        "{worst, nth, side}",
        "{changed, nth}",
    ];
    let ways = ["at", "spots", "bone", "worst", "changed"]
        .iter()
        .filter(|k| !p[**k].is_null())
        .count();
    let forms = || forms.map(str::to_string).to_vec();
    if ways != 1 {
        return Err(Refusal::with(
            format!("{whose}: name the place one way"),
            forms(),
        ));
    }
    if !measured_place(p) && !p["nth"].is_null() {
        return Err(Refusal::with(
            format!("{whose}: nth in a place goes with worst or changed"),
            forms(),
        ));
    }
    if p["worst"].is_null() && !p["side"].is_null() {
        return Err(Refusal::with(
            format!("{whose}: side in a place goes with worst"),
            forms(),
        ));
    }
    if !p["spots"].is_null() && !p["r"].is_null() {
        return Err(Refusal::with(
            format!("{whose}: each of the spots has its own r"),
            forms(),
        ));
    }
    Ok(())
}

/// What can be said of a mark an agent asks for before its model is there.
pub fn check_mark(m: &Value, whose: &str) -> Result<(), Refusal> {
    words(&m["text"], &format!("{whose}, text"))?;
    check_place(&m["place"], whose)
}

/// A mark on an item that has no before.
pub fn check_side(m: &Value, whose: &str) -> Result<(), Refusal> {
    if m["side"] == "before" || m["place"]["side"] == "before" || !m["place"]["changed"].is_null() {
        return Err(Refusal::with(
            format!("{whose}: the item has no before"),
            vec!["now".into()],
        ));
    }
    Ok(())
}

fn check_clip(it: &Item, clip: &Value, whose: &str) -> Result<Option<String>, Refusal> {
    let Some(c) = clip.as_str() else {
        return Ok(None);
    };
    let all = it.clips();
    if !all.iter().any(|x| x == c) {
        return Err(Refusal::with(
            format!("{whose}: {} has no clip \"{c}\"", it.name),
            all,
        ));
    }
    Ok(Some(c.to_string()))
}

fn view_of(v: &Value) -> Option<MarkView> {
    serde_json::from_value(v.clone()).ok()
}

/// The heat map a mark is about: the one it names, else that of its worst or changed place.
fn heat_of(m: &Value) -> Option<Kind> {
    serde_json::from_value(m["heat"].clone())
        .or_else(|_| serde_json::from_value(m["place"]["worst"].clone()))
        .or_else(|_| serde_json::from_value(m["place"]["changed"].clone()))
        .ok()
}

/// Spots with every radius given are on the model at once; explain.py still says whether they are on it.
fn spots_of(place: &Value) -> Vec<Spot> {
    if !place["spots"].is_null() {
        return serde_json::from_value(place["spots"].clone()).unwrap_or_default();
    }
    let one = json!({"at": place["at"], "r": place["r"]});
    serde_json::from_value::<Spot>(one).into_iter().collect()
}

/// A mark an agent asks for on `it`, still to be placed.
pub fn new_mark(m: &Value, item: u32, it: &Item, whose: &str) -> Result<NewMark, Refusal> {
    check_mark(m, whose)?;
    if it.before.is_none() {
        check_side(m, whose)?;
    }
    let mut clip = check_clip(it, &m["clip"], whose)?;
    let spots = spots_of(&m["place"]);
    if !spots.is_empty() {
        clip = clip.or(it.clip.clone());
    }
    Ok(NewMark {
        item,
        side: serde_json::from_value(m["side"].clone()).unwrap_or_default(),
        spots,
        clip,
        at: m["at"].as_f64(),
        view: view_of(&m["view"]),
        heat: heat_of(m),
        place: None,
        bones: vec![],
        numbers: BTreeMap::new(),
        text: words(&m["text"], whose)?,
        look: Some(Some(m["place"].clone())),
    })
}

fn names(p: &Presented) -> Vec<String> {
    p.items.iter().map(|i| i.name.clone()).collect()
}

/// Which item: its name (the first of that name; in small or capital letters) or its number. None: it was left out.
fn item_named(p: &Presented, v: &Value) -> Result<Option<u32>, Refusal> {
    let found = match v {
        Value::Null => return Ok(None),
        Value::String(s) => {
            let (s, small) = (s.trim(), s.trim().to_lowercase());
            let exact = p.items.iter().position(|i| i.name == s);
            exact.or_else(|| p.items.iter().position(|i| i.name.to_lowercase() == small))
        }
        v => v
            .as_u64()
            .and_then(|n| usize::try_from(n).ok()?.checked_sub(1))
            .filter(|i| *i < p.items.len()),
    };
    match found {
        Some(i) => Ok(Some(i as u32 + 1)),
        None => Err(Refusal::with(format!("no item {v} there"), names(p))),
    }
}

/// As `item_named`, where one is needed: it may be left out when there is only one.
fn item_of(p: &Presented, v: &Value) -> Result<u32, Refusal> {
    match item_named(p, v)? {
        Some(i) => Ok(i),
        None if p.items.len() == 1 => Ok(1),
        None => Err(Refusal::with("say which item", names(p))),
    }
}

fn mark_n(a: &Value) -> Option<u32> {
    a["mark"].as_u64().and_then(|n| u32::try_from(n).ok())
}

fn no_mark(p: &Presented, n: u32) -> Refusal {
    Refusal::with(
        format!("no mark {n} there"),
        p.marks.iter().map(|m| m.n.to_string()).collect(),
    )
}

fn the_mark(p: &mut Presented, n: u32) -> Result<&mut Mark, Refusal> {
    match p.marks.iter().position(|m| m.n == n) {
        Some(i) => Ok(&mut p.marks[i]),
        None => Err(no_mark(p, n)),
    }
}

/// Add a reply to mark `n`, or a line of talk. Answers the mark's item.
fn add_said(p: &mut Presented, mark: Option<u32>, said: &Said) -> Result<Option<u32>, Refusal> {
    let full = |most: usize, what: &str| {
        Refusal::new(format!("{what} holds at most {most}: show a next round"))
    };
    match mark {
        Some(n) => {
            let m = the_mark(p, n)?;
            if m.replies.len() >= limits().replies {
                return Err(full(limits().replies, "a mark's replies: it"));
            }
            m.replies.push(said.clone());
            Ok(Some(m.item))
        }
        None => {
            if p.talk.len() >= limits().talk {
                return Err(full(limits().talk, "a presentation's talk"));
            }
            p.talk.push(said.clone());
            Ok(None)
        }
    }
}

// ---- what is measured, as its files have it ----

/// Nothing more comes for it.
pub fn settled(m: &Measured) -> bool {
    matches!(m.state, MeasureState::Ready | MeasureState::Failed)
}

fn read_item(dir: &Path, item: u32) -> Option<Measured> {
    let b = std::fs::read(dir.join(format!("{item}-measure.json"))).ok()?;
    serde_json::from_slice::<Measured>(&b)
        .ok()
        .filter(|m| m.item == item)
}

/// Every item as far as it is measured. `trouble`: why those that are not will not be.
pub fn measured(dir: &Path, p: &Presented, trouble: Option<&str>) -> Vec<Measured> {
    (1..=p.items.len() as u32)
        .map(|item| {
            let mut m = read_item(dir, item).unwrap_or(Measured {
                item,
                state: MeasureState::Waiting,
                why: None,
                size: 0.0,
                per: Per::default(),
                moved_by: None,
                clips: vec![],
            });
            if let Some(why) = trouble.filter(|_| !settled(&m)) {
                m.state = MeasureState::Failed;
                m.why = Some(why.to_string());
            }
            m
        })
        .collect()
}

/// `look-<k>.png`, and nothing that only looks like it.
pub fn is_picture(rel: &str) -> bool {
    picture_n(rel).is_some_and(|n| rel == format!("look-{n}.png"))
}

fn picture_n(rel: &str) -> Option<u64> {
    rel.strip_prefix("look-")?
        .strip_suffix(".png")?
        .parse()
        .ok()
}

/// The pictures in a presentation's folder, the oldest first.
pub fn pictures(dir: &Path) -> Vec<u64> {
    let files = std::fs::read_dir(dir).into_iter().flatten().flatten();
    let mut all: Vec<u64> = files
        .filter_map(|e| picture_n(&e.file_name().to_string_lossy()))
        .collect();
    all.sort_unstable();
    all
}

/// A heat file the item's own measurements name. The name is checked too: a measurement is a file, and it could name
/// anything.
pub fn is_heat(dir: &Path, rel: &str) -> bool {
    let Some((item, rest)) = rel.split_once('-') else {
        return false;
    };
    let plain = |s: &str| !s.is_empty() && s.len() < 5 && s.bytes().all(|b| b.is_ascii_digit());
    let clip = rest
        .strip_prefix("before.")
        .or_else(|| rest.strip_prefix("now."))
        .and_then(|r| r.strip_suffix(".heat"));
    if !plain(item) || !clip.is_some_and(plain) {
        return false;
    }
    let m = item.parse().ok().and_then(|n| read_item(dir, n));
    m.is_some_and(|m| {
        m.clips
            .iter()
            .flat_map(|c| c.before.iter().chain([&c.now]))
            .any(|s| s.heat.as_deref() == Some(rel))
    })
}

/// Wait until `ready` says so of what is measured, at most until `until`, holding no lock. Starts the measuring when
/// nothing does it. Answers what there is then, and whether it is enough.
fn wait_for(
    svc: &Service,
    ctx: &Ctx,
    id: &str,
    until: Instant,
    ready: &dyn Fn(&[Measured]) -> bool,
) -> Result<(Vec<Measured>, bool), Refusal> {
    loop {
        // before the files are read, so a line that comes between is not missed
        let k = svc.presents.peek(id)?;
        let trouble = run::trouble(&svc.get_settings(), &k);
        let all = measured(&svc.presents.folder(id), &k.shown, trouble.as_deref());
        if ready(&all) {
            return Ok((all, true));
        }
        if svc.presents.runs.closing() {
            return Err("Pipeline is closing".into());
        }
        if !all.iter().all(settled) {
            run::measure_soon(svc, id, &ctx.sink);
        }
        if Instant::now() >= until {
            return Ok((all, false));
        }
        svc.presents.wait_measured(id, k.tick, until);
    }
}

// ---- reading ----

pub fn list(svc: &Service, _a: &Value, _ctx: &Ctx) -> Result<Value, Refusal> {
    let all = svc.presents.all();
    let last = |p: &Presented| p.rounds.last().is_none_or(|r| r.id == p.id);
    let lines: Vec<Value> = all
        .iter()
        .filter(|(p, _)| last(p))
        .map(|(p, k)| {
            json!({"id": p.id, "title": p.title, "by": p.by, "at": p.at, "items": p.items.len(), "round": p.round,
                "rounds": p.rounds.len(), "waiting": k.pending, "marks": p.marks.len(),
                "open_marks": p.marks.iter().filter(|m| !m.done).count(),
                "unheard": k.log.iter().filter(|a| a.seq > p.heard).count()})
        })
        .collect();
    Ok(json!(lines))
}

pub fn read_measured(svc: &Service, a: &Value, ctx: &Ctx) -> Result<Value, Refusal> {
    let id = id_of(a);
    let k = svc.presents.peek(id)?;
    let trouble = run::trouble(&svc.get_settings(), &k);
    let all = measured(&svc.presents.folder(id), &k.shown, trouble.as_deref());
    if !all.iter().all(settled) {
        run::measure_soon(svc, id, &ctx.sink);
    } else if !k.to_look.is_empty() {
        run::place_soon(svc, id, &ctx.sink);
    }
    out(all)
}

fn few(x: f64) -> f64 {
    (x * 1e4).round() / 1e4
}

fn digest_side(k: &MeasuredKind, curves: bool) -> Value {
    let mut v = json!({"mean": k.mean, "peak": k.peak, "peak_at": k.peak_at, "most": k.most});
    if curves {
        v["curve"] = json!(k.curve);
    }
    v
}

/// One clip for an agent. `moved` is one number for both sides of one mesh, so it is said once, as the now's.
fn digest_clip(c: &MeasuredClip, curves: bool) -> Value {
    let before = c.before.as_ref();
    let mut kinds = serde_json::Map::new();
    for name in KINDS {
        let Ok(kind) = serde_json::from_value::<Kind>(json!(name)) else {
            continue;
        };
        let (b, n) = (
            before.and_then(|s| s.kinds.get(&kind)),
            c.now.kinds.get(&kind),
        );
        if b.is_none() && n.is_none() {
            continue;
        }
        let b = b.filter(|b| kind != Kind::Moved || n != Some(b));
        let worst = |k: Option<&MeasuredKind>| k.map_or_else(|| json!([]), |k| json!(k.worst));
        let mut v = json!({"before": b.map(|k| digest_side(k, curves)), "now": n.map(|k| digest_side(k, curves)),
            "worst": {"before": worst(b), "now": worst(n)}});
        if kind != Kind::Moved {
            v["change"] = json!(b.zip(n).map(|(b, n)| few(n.mean - b.mean)));
            if let Some(places) = c.changed.get(&kind) {
                v["changed"] = json!(places);
            }
        }
        kinds.insert(name.into(), v);
    }
    // what could not be measured, in words: a kind, or a whole side
    let missing = |s: Option<&MeasuredSide>| s.map(|s| json!({"why": s.why, "kinds": s.missing}));
    json!({"clip": c.clip, "moments": c.moments, "seconds": {"before": before.and_then(|s| s.seconds), "now": c.now.seconds},
        "kinds": kinds, "missing": {"before": missing(before), "now": missing(Some(&c.now))}})
}

pub fn measure(svc: &Service, a: &Value, ctx: &Ctx) -> Result<Value, Refusal> {
    let id = id_of(a);
    let p = svc.presents.read(id)?;
    let only = item_named(&p, &a["item"])?;
    let mine = |m: &Measured| only.is_none_or(|i| i == m.item);
    let clip = a["clip"].as_str().map(str::to_string);
    if let Some(c) = &clip {
        let mut there: Vec<String> = vec![];
        for (i, it) in p.items.iter().enumerate() {
            if only.is_none_or(|n| n as usize == i + 1) {
                there.extend(it.clips());
            }
        }
        if !there.contains(c) {
            return Err(Refusal::with(format!("no clip \"{c}\" there"), there));
        }
    }
    let until = Instant::now() + Duration::from_secs(a["seconds"].as_u64().unwrap_or(60));
    let enough = |all: &[Measured]| {
        all.iter().filter(|m| mine(m)).all(|m| match &clip {
            // an item without that clip has nothing to wait for
            Some(c) if !p.items[m.item as usize - 1].clips().contains(c) => true,
            Some(_) => has_clip(m, clip.as_ref()),
            None => settled(m),
        })
    };
    let (all, ready) = wait_for(svc, ctx, id, until, &enough)?;
    let curves = a["curves"] == true;
    let items: Vec<Value> = all
        .iter()
        .filter(|m| mine(m))
        .map(|m| {
            let clips = m.clips.iter().filter(|c| clip.is_none() || c.clip == clip);
            json!({"item": m.item, "name": p.items[m.item as usize - 1].name, "state": m.state, "why": m.why, "size": m.size,
                "per": m.per, "moved_by": m.moved_by, "clips": clips.map(|c| digest_clip(c, curves)).collect::<Vec<_>>()})
        })
        .collect();
    Ok(json!({"id": id, "ready": ready, "items": items}))
}

// ---- an agent's marks and words ----

/// Whether explain.py must be asked again once the clip of mark `m` is measured, for its numbers.
fn numbers_to_come(all: &[Measured], it: &Item, item: u32, clip: Option<&String>) -> bool {
    all.get(item as usize - 1)
        .is_some_and(|m| !has_clip(m, clip.or(it.clip.as_ref())))
}

pub fn mark(svc: &Service, a: &Value, ctx: &Ctx) -> Result<Value, Refusal> {
    let id = id_of(a);
    let by = signer(&a["by"])?;
    let k = svc.presents.open(id)?;
    let p = &k.shown;
    let list = |key: &str| a[key].as_array().cloned().unwrap_or_default();
    let (remove, change, add) = (list("remove"), list("change"), list("add"));
    if remove.is_empty() && change.is_empty() && add.is_empty() {
        return Err(Refusal::with(
            "nothing to do: give add, change or remove",
            ["add", "change", "remove"].map(str::to_string).to_vec(),
        ));
    }
    // everything is looked at first; nothing changes until all of it is right
    let remove: Vec<u32> = remove
        .iter()
        .filter_map(|n| n.as_u64().and_then(|n| u32::try_from(n).ok()))
        .collect();
    let theirs = |p: &Presented, n: u32| -> Result<Mark, Refusal> {
        let m = p.marks.iter().find(|m| m.n == n);
        let m = m.ok_or_else(|| no_mark(p, n))?;
        if m.who == Who::Person {
            return Err(Refusal::new(format!(
                "mark {n} is the person's own: answer it with say_presentation"
            )));
        }
        Ok(m.clone())
    };
    for n in &remove {
        theirs(p, *n)?;
    }
    let mut job: Vec<Value> = vec![];
    let mut waits: Vec<(u32, Option<String>, String)> = vec![];
    let mut ask = |key: String, item: u32, m: Value, whose: &str| {
        if measured_place(&m["place"]) {
            let clip = m["clip"].as_str().map(str::to_string);
            waits.push((item, clip, whose.to_string()));
        }
        job.push(json!({"key": key, "item": item, "side": m["side"], "place": m["place"], "clip": m["clip"], "at": m["at"], "view": m["view"]}));
    };
    let mut changes = vec![];
    for (i, c) in change.iter().enumerate() {
        let n = mark_n(c).unwrap_or(0);
        let whose = format!("mark {n}");
        if remove.contains(&n) {
            return Err(Refusal::new(format!("{whose} is both removed and changed")));
        }
        let m = theirs(p, n)?;
        let it = &p.items[m.item as usize - 1];
        if it.before.is_none() {
            check_side(c, &whose)?;
        }
        let clip = check_clip(it, &c["clip"], &whose)?;
        let text = Some(&c["text"]).filter(|t| !t.is_null());
        let text = text.map(|t| words(t, &whose)).transpose()?;
        let side: Option<MarkSide> = serde_json::from_value(c["side"].clone()).unwrap_or(None);
        if !c["place"].is_null() {
            check_place(&c["place"], &whose)?;
            // a measured place has its own clip; any other stays in the mark's
            let own = measured_place(&c["place"]);
            let clip = clip.clone().or(m.clip.clone().filter(|_| !own));
            let asked = json!({"place": c["place"], "side": side.unwrap_or(m.side), "clip": clip, "at": c["at"], "view": c["view"]});
            ask(format!("change-{i}"), m.item, asked, &whose);
        }
        if c.as_object()
            .is_none_or(|o| o.iter().all(|(k, v)| k == "mark" || v.is_null()))
        {
            return Err(Refusal::new(format!("{whose}: nothing to change")));
        }
        changes.push((n, c, clip, text, side));
    }
    let mut new = vec![];
    for (i, m) in add.iter().enumerate() {
        let whose = format!("add {}", i + 1);
        let item = item_of(p, &m["item"])
            .map_err(|r| Refusal::with(format!("{whose}: {}", r.error), r.valid))?;
        let mark = new_mark(m, item, &p.items[item as usize - 1], &whose)?;
        let mut asked = m.clone();
        asked["side"] = json!(mark.side);
        asked["clip"] = json!(mark.clip);
        ask(format!("add-{i}"), item, asked, &whose);
        new.push(mark);
    }
    let mine = p.marks.iter().filter(|m| m.who == Who::Agent);
    if mine.filter(|m| !remove.contains(&m.n)).count() + new.len() > limits().marks {
        return Err(crate::present::full(Who::Agent));
    }
    // a worst place is not known before its clip is measured
    let clip_of = |item: u32, clip: &Option<String>| {
        clip.clone()
            .or_else(|| p.items[item as usize - 1].clip.clone())
    };
    let (all, ready) = if waits.is_empty() {
        let trouble = run::trouble(&svc.get_settings(), &k);
        let dir = svc.presents.folder(id);
        (measured(&dir, p, trouble.as_deref()), true)
    } else {
        wait_for(svc, ctx, id, Instant::now() + WAIT_MEASURED, &|all| {
            waits
                .iter()
                .all(|(i, c, _)| has_clip(&all[*i as usize - 1], clip_of(*i, c).as_ref()))
        })?
    };
    if !ready {
        return Err("still being measured; try again".into());
    }
    for (i, _, whose) in &waits {
        let m = &all[*i as usize - 1];
        if m.state == MeasureState::Failed && m.clips.is_empty() {
            let why = m.why.as_deref().unwrap_or("it could not be measured");
            return Err(Refusal::new(format!(
                "{whose}: {} has no worst places: {why}",
                p.items[*i as usize - 1].name
            )));
        }
    }
    let keys: Vec<String> = job
        .iter()
        .map(|j| j["key"].as_str().unwrap_or("").to_string())
        .collect();
    let mut found: BTreeMap<String, Found> = BTreeMap::new();
    if !job.is_empty() {
        let answers =
            find_places(svc, &k, job).map_err(|e| format!("the marks could not be placed: {e}"))?;
        for (key, f) in keys.into_iter().zip(answers) {
            let whose = match key.split_once('-') {
                Some(("add", i)) => format!("add {}", i.parse::<usize>().unwrap_or(0) + 1),
                Some((_, i)) => {
                    let i = i.parse::<usize>().unwrap_or(0);
                    format!("mark {}", changes.get(i).map_or(0, |c| c.0))
                }
                None => key.clone(),
            };
            let f = f.map_err(|r| Refusal::with(format!("{whose}: {}", r.error), r.valid))?;
            found.insert(key, f);
        }
    }
    let ((added, marks, more), ev) = svc.presents.change(id, |k| {
        for n in &remove {
            // gone meanwhile is as good
            if k.shown.marks.iter().any(|m| m.n == *n) {
                let m = theirs(&k.shown, *n)?;
                k.shown.marks.retain(|x| x.n != *n);
                k.to_look.remove(&m.id);
            }
        }
        let mut touched = vec![];
        let mut more = false;
        for (i, (n, c, clip, text, side)) in changes.iter().enumerate() {
            theirs(&k.shown, *n)?;
            let items = k.shown.items.clone();
            let m = the_mark(&mut k.shown, *n)?;
            let was = (m.clip.clone(), m.at);
            if let Some(t) = text {
                m.text = t.clone();
            }
            m.side = side.unwrap_or(m.side);
            m.heat = heat_of(c).or(m.heat);
            if let Some(f) = found.get(&format!("change-{i}")) {
                m.spots = f.spots.clone();
                m.clip = f.clip.clone().or(clip.clone()).or(m.clip.take());
                m.at = f.at;
                m.view = f.view;
                m.place = f.place.clone();
                m.bones = f.bones.clone();
                m.numbers = f.numbers.clone();
                m.problem = None;
                k.to_look.remove(&m.id);
                if numbers_to_come(&all, &items[m.item as usize - 1], m.item, m.clip.as_ref()) {
                    k.to_look.insert(m.id.clone(), None);
                    more = true;
                }
            } else {
                m.clip = clip.clone().or(m.clip.take());
                m.at = c["at"].as_f64().or(m.at);
                m.view = view_of(&c["view"]).or(m.view);
                if was != (m.clip.clone(), m.at) {
                    // other numbers belong to another moment
                    m.numbers.clear();
                    if !m.spots.is_empty() {
                        m.place = None;
                        k.to_look.entry(m.id.clone()).or_insert(None);
                    }
                    more = true;
                }
            }
            touched.push(*n);
        }
        let mut added = vec![];
        for (i, mut m) in new.clone().into_iter().enumerate() {
            let f = found
                .get(&format!("add-{i}"))
                .ok_or("a mark was not placed")?;
            m.spots = f.spots.clone();
            m.clip = f.clip.clone().or(m.clip);
            m.at = f.at.or(m.at);
            m.view = f.view.or(m.view);
            m.place = f.place.clone();
            m.bones = f.bones.clone();
            m.numbers = f.numbers.clone();
            let it = &k.shown.items[m.item as usize - 1];
            m.look = numbers_to_come(&all, it, m.item, m.clip.as_ref()).then_some(None);
            more |= m.look.is_some();
            let m = k.add_mark(Who::Agent, &by, m)?;
            added.push(m.n);
            touched.push(m.n);
        }
        let marks: Vec<Mark> = k
            .shown
            .marks
            .iter()
            .filter(|m| touched.contains(&m.n))
            .cloned()
            .collect();
        Ok((added, marks, more))
    })?;
    tell(ctx, ev);
    if more {
        run::place_soon(svc, id, &ctx.sink);
    }
    Ok(json!({"added": added, "marks": marks}))
}

/// What an agent says of the presentation itself, changed while the person looks at it: a line, a question, the map it opens with.
pub fn change(svc: &Service, a: &Value, ctx: &Ctx) -> Result<Value, Refusal> {
    let id = id_of(a);
    signer(&a["by"])?;
    let p = svc.presents.open(id)?.shown;
    let heat: Option<Kind> = serde_json::from_value(a["heat"].clone()).unwrap_or(None);
    let compare = a["compare"].as_bool();
    let ask = ask_of(&a["ask"], "the presentation")?;
    let mut items = vec![];
    for (k, it) in a["items"].as_array().into_iter().flatten().enumerate() {
        let i = item_of(&p, &it["item"])
            .map_err(|r| Refusal::with(format!("items {}: {}", k + 1, r.error), r.valid))?;
        let name = &p.items[i as usize - 1].name;
        // an empty line takes it away; none leaves it
        let say = (!it["say"].is_null())
            .then(|| line_of(&it["say"], limits().say, &format!("{name}, say")))
            .transpose()?;
        let ask = ask_of(&it["ask"], name)?;
        if say.is_none() && ask.is_none() {
            return Err(Refusal::with(
                format!("{name}: nothing to change"),
                vec!["say".into(), "ask".into()],
            ));
        }
        items.push((i as usize - 1, say, ask));
    }
    if heat.is_none() && compare.is_none() && ask.is_none() && items.is_empty() {
        return Err(Refusal::with(
            "nothing to change",
            ["items", "ask", "heat", "compare"]
                .map(str::to_string)
                .to_vec(),
        ));
    }
    // the same question again keeps its answer, while that is still one of the options
    let again = |new: &Ask, old: &Option<Ask>| -> Ask {
        let kept = old.as_ref().filter(|o| o.text == new.text);
        let answer = kept.and_then(|o| o.answer.clone());
        let fits = |a: &Answer| a.pick.as_ref().is_none_or(|p| new.options.contains(p));
        Ask {
            answer: answer.filter(fits),
            ..new.clone()
        }
    };
    let (_, ev) = svc.presents.change(id, |k| {
        let p = &mut k.shown;
        p.heat = heat.or(p.heat);
        p.compare = compare.unwrap_or(p.compare);
        if let Some(new) = &ask {
            p.ask = Some(again(new, &p.ask));
        }
        for (i, say, ask) in &items {
            let it = &mut p.items[*i];
            if let Some(say) = say {
                it.say = say.clone();
            }
            if let Some(new) = ask {
                it.ask = Some(again(new, &it.ask));
            }
        }
        Ok(())
    })?;
    tell(ctx, ev);
    out(svc.presents.read(id)?)
}

pub fn say(svc: &Service, a: &Value, ctx: &Ctx) -> Result<Value, Refusal> {
    let n = mark_n(a);
    let done = a["done"].as_bool();
    if done.is_some() && n.is_none() {
        return Err("done ticks a mark off: say which with mark".into());
    }
    let said = Said {
        who: Who::Agent,
        by: signer(&a["by"])?,
        text: words(&a["text"], "text")?,
        made: versions::now(),
    };
    let (_, ev) = svc.presents.change(id_of(a), |k| {
        add_said(&mut k.shown, n, &said)?;
        if let (Some(n), Some(done)) = (n, done) {
            the_mark(&mut k.shown, n)?.done = done;
        }
        Ok(())
    })?;
    tell(ctx, ev);
    out(said)
}

pub fn wait(svc: &Service, a: &Value, ctx: &Ctx) -> Result<Value, Refusal> {
    let id = id_of(a);
    let after = a["after"].as_u64().unwrap_or(0);
    let seconds = a["seconds"].as_u64().unwrap_or(60).min(limits().wait);
    let until = Instant::now() + Duration::from_secs(seconds);
    let h = svc
        .presents
        .wait(id, after, until, &crate::http::caller_gone, &|ev| {
            ctx.sink.presentation(&ev)
        })?;
    if h.still_counted {
        // the loop in the help asks again at once: only an agent that does not has stopped listening
        let (svc, id, sink) = (svc.clone(), id.to_string(), ctx.sink.clone());
        std::thread::spawn(move || {
            std::thread::sleep(Duration::from_secs(1));
            if let Some(ev) = svc.presents.stopped_listening(&id) {
                sink.presentation(&ev);
            }
        });
    }
    Ok(
        json!({"id": id, "quiet": h.quiet, "next": h.next, "acts": h.acts, "marks": h.marks, "replaced_by": h.replaced_by}),
    )
}

// ---- a picture for an agent ----

pub fn look(svc: &Service, a: &Value, ctx: &Ctx) -> Result<Value, Refusal> {
    let id = id_of(a);
    let k = svc.presents.peek(id)?;
    let p = &k.shown;
    let mark = match mark_n(a) {
        None => None,
        Some(n) => {
            let m = p.marks.iter().find(|m| m.n == n);
            let m = m.ok_or_else(|| no_mark(p, n))?;
            if m.spots.is_empty() {
                let why = m.problem.as_deref().unwrap_or("it is still being placed");
                return Err(Refusal::new(format!("mark {n} is not on the model: {why}")));
            }
            Some(m)
        }
    };
    let item = match (mark, item_named(p, &a["item"])?) {
        (Some(m), Some(i)) if i != m.item => {
            return Err(Refusal::new(format!(
                "mark {} is on {}",
                m.n,
                p.items[m.item as usize - 1].name
            )));
        }
        (Some(m), _) => m.item,
        (None, _) => item_of(p, &a["item"])?,
    };
    let it = &p.items[item as usize - 1];
    let clip = check_clip(it, &a["clip"], "clip")?
        .or_else(|| mark.and_then(|m| m.clip.clone()))
        .or_else(|| it.clip.clone());
    let sides: Vec<Side> = match a["sides"].as_array() {
        Some(s) if it.before.is_none() && s.iter().any(|x| x == "before") => {
            return Err(Refusal::with(
                format!("{} has no before", it.name),
                vec!["now".into()],
            ));
        }
        // in the order they stand, each once
        Some(s) => [(Side::Before, "before"), (Side::Now, "now")]
            .into_iter()
            .filter(|(_, w)| s.iter().any(|x| x == w))
            .map(|(s, _)| s)
            .collect(),
        None if it.before.is_none() => vec![Side::Now],
        None => vec![Side::Before, Side::Now],
    };
    let kind: Option<Kind> = serde_json::from_value(a["heat"].clone()).unwrap_or(None);
    let (worst, compare) = (a["worst"] == true, a["compare"] == true);
    if (worst || compare) && kind.is_none() {
        let what = if worst { "worst" } else { "compare" };
        return Err(Refusal::with(
            format!("{what} goes with heat"),
            KINDS.map(str::to_string).to_vec(),
        ));
    }
    if compare && kind == Some(Kind::Moved) {
        return Err(Refusal::with(
            "moved is itself the difference between the two: leave compare out",
            vec!["stretch".into(), "twitch".into(), "folded".into()],
        ));
    }
    let dir = svc.presents.folder(id);
    let mut at = a["at"].as_f64().or(mark.and_then(|m| m.at));
    // a mark about a map, with no moment of its own: where that map shows most, once it is measured
    if let (None, None, Some(about)) = (at, kind, mark.and_then(|m| m.heat)) {
        let trouble = run::trouble(&svc.get_settings(), &k);
        let all = measured(&dir, p, trouble.as_deref());
        let c = all[item as usize - 1].clips.iter().find(|c| c.clip == clip);
        let side = c.and_then(|c| match sides.last() {
            Some(Side::Before) => c.before.as_ref(),
            _ => Some(&c.now),
        });
        at = side.and_then(|s| s.kinds.get(&about)).map(|k| k.peak_at);
    }
    let mut heat = Value::Null;
    if let Some(kind) = kind {
        let (all, ready) = wait_for(svc, ctx, id, Instant::now() + WAIT_MEASURED, &|all| {
            has_clip(&all[item as usize - 1], clip.as_ref())
        })?;
        if !ready {
            return Err("still being measured; try again".into());
        }
        let m = &all[item as usize - 1];
        let c = m.clips.iter().find(|c| c.clip == clip);
        let of = |s: Side| match s {
            Side::Before => c.and_then(|c| c.before.as_ref()),
            Side::Now => c.map(|c| &c.now),
        };
        // only a file by its own name, however the measurement spells it
        let file = |s: Side| {
            of(s)
                .filter(|x| x.kinds.contains_key(&kind))
                .and_then(|x| x.heat.as_deref())
                .filter(|h| is_heat(&dir, h))
                .map(|h| dir.join(h))
        };
        if sides.iter().all(|s| file(*s).is_none()) {
            let both = || sides.iter().filter_map(|s| of(*s));
            let why = both()
                .find_map(|x| x.missing.get(&kind).cloned().or(x.why.clone()))
                .or(m.why.clone())
                .unwrap_or_else(|| "it means nothing there".into());
            let mut valid: Vec<String> = both()
                .flat_map(|x| x.kinds.keys())
                .filter_map(|k| json!(k).as_str().map(str::to_string))
                .collect();
            valid.sort();
            valid.dedup();
            return Err(Refusal::with(
                format!("that heat map was not measured on {}: {why}", it.name),
                valid,
            ));
        }
        if compare && !c.is_some_and(|c| c.changed.contains_key(&kind)) {
            return Err(format!(
                "{} cannot be compared place by place: before and now are not one mesh, or it was not measured on both",
                it.name
            )
            .into());
        }
        // no moment given: where it shows most
        at = at.or_else(|| {
            let peak = |s: Side| of(s).and_then(|x| x.kinds.get(&kind)).map(|k| k.peak_at);
            peak(*sides.last()?).filter(|_| !worst)
        });
        // what changed is drawn over the whole clip unless a moment is asked for: two walks need not be at the same step at one
        let over = worst || (compare && a["at"].is_null());
        heat = json!({"kind": kind, "worst": over, "compare": compare, "before": file(Side::Before), "now": file(Side::Now)});
    }
    let mut marks: Vec<&Mark> = mark.into_iter().collect();
    if a["marks"] != false {
        marks.extend(p.marks.iter().filter(|m| {
            let here = m.clip.is_none() || m.clip == clip;
            m.item == item && !m.done && here && mark.is_none_or(|x| x.n != m.n)
        }));
        marks.retain(|m| !m.spots.is_empty());
    }
    let view = if a["view"].is_null() {
        json!(mark.and_then(|m| m.view))
    } else {
        a["view"].clone()
    };
    let n = svc.presents.next_picture(id)?;
    let rel = format!("look-{n}.png");
    let path = dir.join(&rel);
    let job = json!({"out": path, "size": a["size"].as_u64().unwrap_or(512),
        "item": {"before": it.before.as_ref().map(|b| dir.join(&b.file)), "now": dir.join(&it.now.file), "front": it.now.front},
        "clip": clip, "at": at.unwrap_or(0.0), "sides": sides, "heat": heat, "marks": marks, "mark": mark.map(|m| m.n), "view": view});
    let v = svc
        .presents
        .runs
        .ask(&svc.get_settings(), "picture", &job)
        .map_err(|e| format!("the picture could not be made: {e}"))?;
    // cleared away meanwhile
    if let Err(gone) = svc.presents.peek(id) {
        let _ = std::fs::remove_dir_all(&dir);
        return Err(gone);
    }
    if v["ok"] != true || !path.is_file() {
        let why = v["error"].as_str().unwrap_or("nothing was drawn");
        return Err(Refusal::new(format!(
            "the picture could not be made: {why}"
        )));
    }
    run::prune_pictures(&dir, &pictures(&dir), limits().pictures);
    Ok(
        json!({"path": path, "rel": rel, "url": format!("/api/file?presentation={id}&rel={rel}"), "width": v["width"],
        "height": v["height"], "item": item, "clip": v.get("clip").cloned().unwrap_or(json!(clip)), "at": v["at"], "view": v["view"]}),
    )
}

// ---- the person's own: api.rs serves these to the window's `invoke` and the dev bridge only ----

fn person_said(text: String) -> Said {
    Said {
        who: Who::Person,
        by: PERSON.into(),
        text,
        made: versions::now(),
    }
}

pub fn person_mark(svc: &Service, a: &Value, ctx: &Ctx) -> Result<Value, Refusal> {
    let id = id_of(a);
    let text = maybe_words(&a["text"], "text")?;
    let (mark, ev) = svc.presents.change(id, |k: &mut Kept| {
        let item = item_of(&k.shown, &a["item"])?;
        let it = &k.shown.items[item as usize - 1];
        if it.before.is_none() {
            check_side(a, &it.name)?;
        }
        let m = NewMark {
            item,
            side: serde_json::from_value(a["side"].clone()).unwrap_or_default(),
            spots: serde_json::from_value(a["spots"].clone()).map_err(|e| format!("spots: {e}"))?,
            clip: check_clip(it, &a["clip"], "clip")?,
            at: a["at"].as_f64(),
            view: view_of(&a["view"]),
            heat: heat_of(a),
            place: None,
            bones: vec![],
            numbers: BTreeMap::new(),
            text: text.clone(),
            look: Some(None),
        };
        let m = k.add_mark(Who::Person, PERSON, m)?;
        k.act(Did::Mark, Some(item), Some(m.n), None, Some(text));
        Ok(m)
    })?;
    tell(ctx, ev);
    run::place_soon(svc, id, &ctx.sink);
    out(mark)
}

pub fn person_say(svc: &Service, a: &Value, ctx: &Ctx) -> Result<Value, Refusal> {
    let n = mark_n(a);
    let said = person_said(words(&a["text"], "text")?);
    let (_, ev) = svc.presents.change(id_of(a), |k| {
        let item = add_said(&mut k.shown, n, &said)?;
        let what = if n.is_some() {
            Did::Reply
        } else {
            Did::Message
        };
        k.act(what, item, n, None, Some(said.text.clone()));
        Ok(())
    })?;
    tell(ctx, ev);
    out(said)
}

pub fn person_change(svc: &Service, a: &Value, ctx: &Ctx) -> Result<Value, Refusal> {
    let n = mark_n(a).unwrap_or(0);
    let remove = a["remove"] == true;
    let done = a["done"].as_bool();
    let text = Some(&a["text"])
        .filter(|t| !t.is_null())
        .map(|t| maybe_words(t, "text"))
        .transpose()?;
    if !remove && done.is_none() && text.is_none() {
        return Err("nothing to change: give text, done or remove".into());
    }
    let (mark, ev) = svc.presents.change(id_of(a), |k| {
        let m = the_mark(&mut k.shown, n)?;
        let (item, mid) = (m.item, m.id.clone());
        if (remove || text.is_some()) && m.who != Who::Person {
            return Err("that mark is an agent's: only its tick is yours to change".into());
        }
        if remove {
            k.shown.marks.retain(|m| m.n != n);
            k.to_look.remove(&mid);
            k.act(Did::Remove, Some(item), Some(n), None, None);
            return Ok(None);
        }
        let new_text = text.clone().filter(|t| *t != m.text);
        if let Some(t) = &new_text {
            m.text = t.clone();
        }
        let new_done = done.filter(|d| *d != m.done);
        m.done = new_done.unwrap_or(m.done);
        let m = m.clone();
        if new_text.is_some() {
            k.act(Did::Change, Some(item), Some(n), None, new_text);
        }
        if let Some(d) = new_done {
            let what = if d { Did::Done } else { Did::Reopen };
            k.act(what, Some(item), Some(n), None, None);
        }
        Ok(Some(m))
    })?;
    tell(ctx, ev);
    out(mark)
}

pub fn person_answer(svc: &Service, a: &Value, ctx: &Ctx) -> Result<Value, Refusal> {
    let pick = a["pick"].as_str().map(str::to_string);
    let text = Some(maybe_words(&a["text"], "text")?).filter(|t| !t.trim().is_empty());
    let (ask, ev) = svc.presents.change(id_of(a), |k| {
        let item = item_named(&k.shown, &a["item"])?;
        let ask = match item {
            Some(i) => &mut k.shown.items[i as usize - 1].ask,
            None => &mut k.shown.ask,
        };
        let ask = ask.as_mut().ok_or("nothing was asked there")?;
        if let Some(p) = pick.as_ref().filter(|p| !ask.options.contains(p)) {
            return Err(Refusal::with(
                format!("\"{p}\" is not one of the answers"),
                ask.options.clone(),
            ));
        }
        let was = ask.answer.as_ref().map(|x| (&x.pick, &x.text));
        if was.unwrap_or((&None, &None)) == (&pick, &text) {
            return Ok(ask.clone());
        }
        ask.answer = (pick.is_some() || text.is_some()).then(|| Answer {
            pick: pick.clone(),
            text: text.clone(),
            made: versions::now(),
        });
        let ask = ask.clone();
        k.act(Did::Answer, item, None, pick.clone(), text.clone());
        Ok(ask)
    })?;
    tell(ctx, ev);
    out(ask)
}

#[cfg(test)]
#[path = "explain_tests.rs"]
mod tests;
