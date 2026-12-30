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
use crate::service::Service;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::BTreeMap;
use std::sync::LazyLock;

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

/// A camera: degrees round the model (0 from +z, 90 from +x) and up, and how many times closer than the whole model.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct MarkView {
    pub az: f64,
    pub el: f64,
    pub zoom: f64,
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

/// The largest value of a heat map in a mark's paint at its moment, on each side. None: not measured there.
#[derive(Debug, Clone, Copy, PartialEq, Default, Serialize, Deserialize)]
pub struct Numbers {
    pub before: Option<f64>,
    pub now: Option<f64>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Mark {
    /// Kept in the next round.
    pub id: String,
    /// Its number, never given twice in a presentation and its later rounds.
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
    /// The largest value of any triangle at any moment; for `stretch` the one furthest from 1.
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

fn to_build(name: &str) -> Result<Value, Refusal> {
    Err(Refusal::new(format!("{name} is not built yet")))
}

pub fn read_measured(_svc: &Service, _a: &Value, _ctx: &Ctx) -> Result<Value, Refusal> {
    to_build("read_measured")
}

pub fn measure(_svc: &Service, _a: &Value, _ctx: &Ctx) -> Result<Value, Refusal> {
    to_build("measure_presentation")
}

pub fn mark(_svc: &Service, _a: &Value, _ctx: &Ctx) -> Result<Value, Refusal> {
    to_build("mark_presentation")
}

pub fn say(_svc: &Service, _a: &Value, _ctx: &Ctx) -> Result<Value, Refusal> {
    to_build("say_presentation")
}

pub fn wait(_svc: &Service, _a: &Value, _ctx: &Ctx) -> Result<Value, Refusal> {
    to_build("wait_presentation")
}

pub fn look(_svc: &Service, _a: &Value, _ctx: &Ctx) -> Result<Value, Refusal> {
    to_build("look_presentation")
}

pub fn list(_svc: &Service, _a: &Value, _ctx: &Ctx) -> Result<Value, Refusal> {
    to_build("list_presentations")
}

pub fn person_mark(_svc: &Service, _a: &Value, _ctx: &Ctx) -> Result<Value, Refusal> {
    to_build("person_mark")
}

pub fn person_say(_svc: &Service, _a: &Value, _ctx: &Ctx) -> Result<Value, Refusal> {
    to_build("person_say")
}

pub fn person_change(_svc: &Service, _a: &Value, _ctx: &Ctx) -> Result<Value, Refusal> {
    to_build("person_change")
}

pub fn person_answer(_svc: &Service, _a: &Value, _ctx: &Ctx) -> Result<Value, Refusal> {
    to_build("person_answer")
}

#[cfg(test)]
#[path = "explain_tests.rs"]
mod tests;
