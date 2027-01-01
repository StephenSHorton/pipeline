//! The one command table (D33). Every command the app serves over HTTP is a row here: its name, group, summary, its
//! arguments as JSON Schema, what it returns, an example, whether it changes a model, where it is served and its
//! handler. The dev bridge and the app window's listener dispatch from it (`http.rs`), `GET /api` and `GET /api/<name>`
//! are made from it, and the commands list in app/README.md is checked against it by a test, so the three cannot drift.
//!
//! Arguments are checked against the schema before the handler runs: a wrong type, a value outside its list or range
//! and an unknown argument are refused with `{"error", "valid"}` (status 400), and a refused call changes nothing.
//! A null for an optional argument is the same as leaving it out (the app's own front end sends nulls).
use crate::edit::{self};
use crate::explain::KINDS;
use crate::http::{CHANNELS, Events};
use crate::licences::Agreed;
use crate::make::MakeRequest;
use crate::runner::Sink;
use crate::service::{RunRequest, Service};
use crate::settings::Settings;
use crate::show::ShowArgs;
use serde_json::{Value, json};
use std::path::PathBuf;
use std::sync::{Arc, LazyLock};

/// Who is serving: the dev bridge (with or without `--allow-accept`) or the app window's own listener.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Host {
    Bridge { allow_accept: bool },
    Window,
}

/// What a handler gets besides its arguments.
pub struct Ctx {
    /// Where events go: the bridge's queue, or the window and its queue.
    pub sink: Arc<dyn Sink>,
    /// The numbered events `GET /api/events` serves.
    pub events: Arc<Events>,
    pub host: Host,
}

impl Ctx {
    /// The dev bridge: its event queue is its only sink.
    pub fn bridge(events: Arc<Events>, allow_accept: bool) -> Ctx {
        Ctx {
            sink: events.clone(),
            events,
            host: Host::Bridge { allow_accept },
        }
    }

    /// The app window: events go to the window (which also feeds `events`).
    pub fn window(sink: Arc<dyn Sink>, events: Arc<Events>) -> Ctx {
        Ctx {
            sink,
            events,
            host: Host::Window,
        }
    }

    pub fn is_bridge(&self) -> bool {
        matches!(self.host, Host::Bridge { .. })
    }
}

/// A refused call: one sentence that says what to do, and the names or values that would have been accepted.
#[derive(Debug, Clone, PartialEq)]
pub struct Refusal {
    pub error: String,
    pub valid: Vec<String>,
}

impl Refusal {
    pub fn new(error: impl Into<String>) -> Refusal {
        Refusal {
            error: error.into(),
            valid: vec![],
        }
    }

    pub fn with(error: impl Into<String>, valid: Vec<String>) -> Refusal {
        Refusal {
            error: error.into(),
            valid,
        }
    }

    pub fn to_json(&self) -> Value {
        json!({"error": self.error, "valid": self.valid})
    }
}

impl From<String> for Refusal {
    fn from(e: String) -> Refusal {
        Refusal::new(e)
    }
}

impl From<&str> for Refusal {
    fn from(e: &str) -> Refusal {
        Refusal::new(e)
    }
}

/// Where a command is served.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Served {
    /// Over HTTP by the bridge and the app window, and in the window by `invoke`.
    Everywhere,
    /// Over HTTP by the dev bridge only (and in the window by `invoke`, behind the person's own click): it writes what only
    /// the person may write (a licence accept, the settings with their shell command for the note agent).
    BridgeOnly,
    /// In the window by `invoke` only: it opens something on the person's screen.
    WindowOnly,
    /// Over HTTP as a GET route (`GET /api/file`), in the window by `invoke`.
    Get,
}

impl Served {
    fn word(self) -> &'static str {
        match self {
            Served::Everywhere => "everywhere",
            Served::BridgeOnly => "dev bridge only",
            Served::WindowOnly => "app window only (invoke)",
            Served::Get => "GET route",
        }
    }
}

pub type Handler = fn(&Service, &str, &Value, &Ctx) -> Result<Value, Refusal>;

/// One row of the table.
pub struct Command {
    pub name: &'static str,
    pub group: &'static str,
    pub summary: &'static str,
    /// JSON Schema of the arguments (an object; unknown arguments refused).
    pub args: Value,
    pub returns: &'static str,
    pub example: Value,
    pub changes_model: bool,
    pub served: Served,
    /// Its long help, with its refusals (`GET /api/<name>`).
    pub help: &'static str,
    /// Run by the edit worker (docs/edit-worker.md), not by the core.
    pub worker: bool,
    pub run: Handler,
}

impl Command {
    fn listed(&self) -> Value {
        json!({"name": self.name, "group": self.group, "summary": self.summary, "args": self.args,
               "returns": self.returns, "example": self.example, "changes_model": self.changes_model})
    }

    /// May this host serve it over HTTP? None: yes; else why not.
    fn refused_on(&self, ctx: &Ctx) -> Option<String> {
        match (self.served, ctx.host) {
            (Served::Everywhere, _) | (Served::BridgeOnly, Host::Bridge { .. }) => None,
            (Served::BridgeOnly, Host::Window) => Some(format!(
                "{} is the person's own to do, by a click in the app window; it is not served over HTTP",
                self.name
            )),
            (Served::WindowOnly, _) => Some(format!(
                "{} opens something on the person's screen and is only for the app window's own buttons",
                self.name
            )),
            (Served::Get, _) => Some(format!(
                "{} is GET /api/file?rel=<path in the asset>&asset=<asset folder>",
                self.name
            )),
        }
    }
}

// ---- schema helpers ----

fn props(p: Value, required: &[&str]) -> Value {
    json!({"type": "object", "properties": p, "required": required, "additionalProperties": false})
}

fn none() -> Value {
    props(json!({}), &[])
}

fn t(ty: &str, d: &str) -> Value {
    json!({"type": ty, "description": d})
}

fn one_of(values: &[&str], d: &str) -> Value {
    json!({"type": "string", "enum": values, "description": d})
}

fn point(d: &str) -> Value {
    json!({"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3, "description": d})
}

fn version_n() -> Value {
    json!({"type": "integer", "minimum": 1, "description": "a version number (Version N)"})
}

fn session() -> Value {
    t("string", "the session id edit_open answered")
}

fn box_() -> Value {
    json!({"type": "object", "properties": {"min": point("lowest corner, metres"), "max": point("highest corner, metres")},
           "required": ["min", "max"], "additionalProperties": false, "description": "an axis-aligned box in metres"})
}

/// What of a model with inside parts is drawn (D61, D64).
pub const SHOWS: [&str; 4] = ["skin", "inside", "half", "cut"];
pub const VIEWS: [&str; 6] = ["front", "back", "left", "right", "top", "three_quarter"];
pub const EASES: [&str; 8] = [
    "linear", "in", "out", "inout", "hold", "step", "back", "spring",
];
/// The ready-made moves (stages/edit/moves.py); which of them an animal has, the worker says.
pub const MOVES: [&str; 8] = ["run", "jump", "attack", "attack_2", "hurt", "death", "idle", "eat"];
pub const CHANNELS_KEYED: [&str; 6] = ["rx", "ry", "rz", "x", "y", "z"];

/// A view to draw or read a picture on: a named view, or a camera {from, at}.
fn view_one() -> Value {
    json!({"anyOf": [one_of(&VIEWS, "a named view, turned to the model's front as look turns it"),
        {"type": "object", "properties": {"from": point("camera position"), "at": point("where it looks")}, "required": ["from", "at"], "additionalProperties": false}],
        "description": "a named view or {from, at}, as look takes it"})
}

fn pic_size() -> Value {
    json!({"type": "integer", "minimum": 64, "maximum": 2048, "description": "the picture's size in pixels, as look drew it (default 512)"})
}

fn pixel() -> Value {
    json!({"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2,
           "description": "[x, y] picture pixels, (0, 0) the top-left corner, y down; on a look sheet subtract k * size from x for the k-th view"})
}

fn where_() -> Value {
    json!({"type": "object", "description": "which triangles: exactly one of box, sphere, plane, piece, selection, next_to, paint, lasso, pick, linked, and, or, not",
        "properties": {
            "box": box_(),
            "sphere": {"type": "object", "properties": {"centre": point("metres"), "radius": {"type": "number", "minimum": 0}},
                       "required": ["centre", "radius"], "additionalProperties": false},
            "plane": {"type": "object", "properties": {"point": point("a point on the plane"), "normal": point("its normal"),
                      "side": {"type": "string", "enum": ["above", "below"], "description": "the side the normal points to (above, the default) or the other"}},
                      "required": ["point", "normal"], "additionalProperties": false},
            "piece": {"type": "integer", "minimum": 0, "description": "a separate piece, by its number in the summary"},
            "selection": t("string", "a named selection"),
            "next_to": t("string", "a named selection: its triangles and every triangle with a corner on one of theirs (a cut's two sides do not touch, so next_to a cut part's cap is that part's rim along the cut)"),
            "paint": {"type": "object", "properties": {"colour": colour(), "within": {"type": "integer", "minimum": 0, "maximum": 765,
                      "description": "how far from the colour a triangle's paint (the mean over its texture: a pixel texture is speckled) may be: the sum of the R, G and B differences, default 90"}},
                      "required": ["colour"], "additionalProperties": false, "description": "the triangles painted near this colour (paint_at finds the model's colours); with and/box for \"the red triangles above the head\""},
            "lasso": {"type": "object", "properties": {"view": view_one(), "points": {"type": "array", "minItems": 3, "items": pixel(), "description": "the polygon's corners, in picture pixels"},
                      "size": pic_size(), "through": t("boolean", "also the triangles hidden behind (default false: only those seen)")},
                      "required": ["view", "points"], "additionalProperties": false,
                      "description": "the triangles drawn inside a polygon on a view as look draws it (at rest): draw it on a look picture of the same size; not on select's zoomed pictures"},
            "pick": {"type": "object", "properties": {"view": view_one(), "at": pixel(), "size": pic_size()}, "required": ["view", "at"], "additionalProperties": false,
                     "description": "the one triangle seen under a pixel of a view as look draws it"},
            "linked": {"type": "object", "properties": {"from": {"$where": true, "description": "a where to grow from (a pick on a view, a selection)"},
                       "within": {"type": "integer", "minimum": 0, "maximum": 765, "description": "how far a neighbour's paint may be from the from triangles' mean paint: the sum of the R, G and B differences, default 90"}},
                       "required": ["from"], "additionalProperties": false,
                       "description": "grow from triangles across shared edges (never across a cut) while the paint stays near theirs: a whole leg from one pick"},
            "and": {"type": "array", "items": {"$where": true}, "minItems": 1, "description": "all of these (each a where)"},
            "or": {"type": "array", "items": {"$where": true}, "minItems": 1, "description": "any of these (each a where)"},
            "not": {"$where": true, "description": "everything but this (a where)"}
        }, "additionalProperties": false, "minProperties": 1, "maxProperties": 1})
}

/// A model to present, named one of three ways (D58). One flat object, so a refusal can say what is wrong with it.
fn shown(d: &str) -> Value {
    json!({"type": "object", "properties": {
            "asset": t("string", "an asset folder, with n"),
            "n": version_n(),
            "session": t("string", "an open edit session's id: the model as it is now, not saved"),
            "at": t("string", "with session: \"opened\" (as it was opened) or a checkpoint's tag"),
            "back": {"type": "integer", "minimum": 1, "description": "with session: this many changes ago"},
            "show": one_of(&SHOWS, "with session: the skin (default), its inside parts alone, half: the skin of one side only, the inside parts showing on the other, or cut: its limbs drawn off at the cut places"),
            "file": t("string", "a .glb file, absolute path")},
        "additionalProperties": false, "description": format!("{d}: {{asset, n}}, {{session}} or {{file}}")})
}

// ---- presentations (D79) ----

fn pid() -> Value {
    t("string", "the presentation's id, as present answered it")
}

fn who() -> Value {
    t("string", "your name (default \"An agent\")")
}

fn mark_n() -> Value {
    json!({"type": "integer", "minimum": 1, "description": "the mark's number"})
}

/// Which item: its name or its number, from 1.
fn item() -> Value {
    json!({"type": ["string", "integer"], "description": "the item's name, or its number from 1 (may be left out when there is one)"})
}

fn seconds(most: u32, d: &str) -> Value {
    json!({"type": "integer", "minimum": 0, "maximum": most, "description": d})
}

fn share() -> Value {
    json!({"type": "number", "minimum": 0, "maximum": 1, "description": "the moment, as a share of the clip (0.35)"})
}

fn mark_side() -> Value {
    one_of(&["before", "now", "both"], "which model is painted (default both)")
}

fn mark_view() -> Value {
    json!({"type": "object", "properties": {
            "az": {"type": "number", "description": "degrees round the model: 0 from +z, 90 from +x"},
            "el": {"type": "number", "minimum": -60, "maximum": 85, "description": "degrees up"},
            "zoom": {"type": "number", "minimum": 0.34, "maximum": 5, "description": "1: the whole model; 2: twice as close"},
            "target": {"type": "array", "items": {"type": "number", "minimum": -10, "maximum": 10}, "minItems": 3, "maxItems": 3,
                "description": "what it looks at, from the middle of the whole view, in shares of how far off that is seen from (default: the mark)"}},
        "required": ["az", "el", "zoom"], "additionalProperties": false, "description": "where the camera stands (default: found for the place)"})
}

fn radius() -> Value {
    json!({"type": "number", "exclusiveMinimum": 0, "description": "how far the paint reaches, metres (default: fits the place)"})
}

fn spots() -> Value {
    json!({"type": "array", "minItems": 1, "maxItems": crate::explain::limits().spots, "items": {"type": "object",
        "properties": {"at": point("a place on the model at rest, metres"), "r": radius()}, "required": ["at", "r"], "additionalProperties": false}})
}

/// Where a mark goes. One flat object, so a refusal can say what is wrong with it.
fn place() -> Value {
    json!({"type": "object", "properties": {
            "at": point("a place on the model at rest, metres; with r"),
            "spots": spots(),
            "bone": t("string", "round this bone (\"front_upper_l\"); with r"),
            "worst": one_of(&KINDS, "the worst place of this heat map; with nth and side"),
            "changed": one_of(&["stretch", "twitch", "folded"], "where this heat map changed the most between before and now, better or worse; with nth"),
            "nth": {"type": "integer", "minimum": 1, "maximum": 5, "description": "with worst or changed: the second is 2"},
            "side": one_of(&["before", "now"], "with worst: measured on this one (default now)"),
            "r": radius()},
        "additionalProperties": false, "description": "one of {at, r}, {spots}, {bone, r}, {worst, nth, side} or {changed, nth}"})
}

fn mark_heat() -> Value {
    one_of(
        &KINDS,
        "the heat map it is about: its numbers are shown first, and opening it changes to that map when one is on (default: the worst or changed place's)",
    )
}

/// A mark as an agent asks for it; inside `present` its item is the one it stands in.
fn mark_ask(with_item: bool) -> Value {
    let mut p = json!({"place": place(), "text": t("string", "what is wrong or better here, in plain words"), "side": mark_side(),
        "clip": t("string", "the clip it is about (default: the item's)"), "at": share(), "view": mark_view(), "heat": mark_heat()});
    if with_item {
        p["item"] = item();
    }
    props(p, &["place", "text"])
}

fn ask() -> Value {
    json!({"type": "object", "properties": {"text": t("string", "one question"),
            "options": {"type": "array", "minItems": 2, "maxItems": 4, "items": {"type": "string"}, "description": "default [\"Before\", \"Now\"]"}},
        "required": ["text"], "additionalProperties": false, "description": "the person answers with one click and may add words"})
}

/// The paint of new faces: one of `words`, or a colour [r, g, b] (the texel nearest it).
fn paint_new(words: &[&str], d: &str) -> Value {
    json!({"anyOf": [one_of(words, ""), colour()], "description": d})
}

/// A paint's clip: places in space only (D51), tested on each texel's point on the surface.
fn clip() -> Value {
    json!({"$where": true, "description": "only the texels whose point on the surface lies inside: box, sphere, plane, and their and, or, not (D51)"})
}

fn colour() -> Value {
    json!({"type": "array", "items": {"type": "integer", "minimum": 0, "maximum": 255}, "minItems": 3, "maxItems": 3,
           "description": "[r, g, b], 0 to 255"})
}

// ---- small readers for handlers ----

fn s(a: &Value, k: &str) -> String {
    a[k].as_str().unwrap_or("").to_string()
}

fn n(a: &Value, k: &str) -> Result<u32, Refusal> {
    a[k].as_u64()
        .and_then(|n| u32::try_from(n).ok())
        .ok_or_else(|| Refusal::new(format!("{k} must be a version number")))
}

fn to<T: serde::Serialize>(r: Result<T, String>) -> Result<Value, Refusal> {
    r.and_then(|v| serde_json::to_value(v).map_err(|e| e.to_string()))
        .map_err(Refusal::from)
}

fn worker(svc: &Service, name: &str, a: &Value, ctx: &Ctx) -> Result<Value, Refusal> {
    edit::call_worker(svc, name, a, ctx)
}

#[allow(clippy::too_many_arguments)]
fn row(
    name: &'static str,
    group: &'static str,
    summary: &'static str,
    args: Value,
    returns: &'static str,
    example: Value,
    run: Handler,
) -> Command {
    Command {
        name,
        group,
        summary,
        args,
        returns,
        example,
        changes_model: false,
        served: Served::Everywhere,
        help: "",
        worker: false,
        run,
    }
}

impl Command {
    fn changes(mut self) -> Command {
        self.changes_model = true;
        self
    }
    fn served(mut self, s: Served) -> Command {
        self.served = s;
        self
    }
    fn help(mut self, h: &'static str) -> Command {
        self.help = h;
        self
    }
    fn by_worker(mut self) -> Command {
        self.worker = true;
        self
    }
}

const ASSET: &str = "an asset folder (absolute path), as list_set answers it";

/// Every command, in the order `GET /api` lists them.
pub fn table() -> &'static [Command] {
    static TABLE: LazyLock<Vec<Command>> = LazyLock::new(build);
    &TABLE
}

pub fn find(name: &str) -> Option<&'static Command> {
    table().iter().find(|c| c.name == name)
}

fn build() -> Vec<Command> {
    let asset = || t("string", ASSET);
    let asset_n = || props(json!({"asset": asset(), "n": version_n()}), &["asset", "n"]);
    let set = || {
        t(
            "string",
            "a set folder (absolute path), as list_sets answers it",
        )
    };
    vec![
        // ---- sets ----
        row("list_sets", "Sets", "The sets this app knows, the one opened last first", none(),
            "[{name, path}]", json!({}), |svc, _, _, _| to(Ok(svc.list_sets()))),
        row("list_set", "Sets", "A set's pieces: each asset with its newest, accepted and shown versions",
            props(json!({"set": set()}), &["set"]),
            "[{asset, name, stem, accepted, accepted_model, latest, state, making, making_step, waiting, to_judge, failed, height, picture}]",
            json!({"set": "/path/to/My set"}),
            |svc, _, a, ctx| {
                svc.guess_heights(&s(a, "set"), ctx.sink.clone());
                to(svc.list_set(&s(a, "set")))
            }),
        row("read_set", "Sets", "A set's name, folder and style brief", props(json!({"set": set()}), &["set"]),
            "{name, path, brief}", json!({"set": "/path/to/My set"}), |svc, _, a, _| to(svc.read_set(&s(a, "set")))),
        row("set_brief", "Sets", "Write a set's style brief", props(json!({"set": set(), "text": t("string", "the brief, plain text")}), &["set", "text"]),
            "{name, brief}", json!({"set": "/path/to/My set", "text": "farmyard, chalky reds"}),
            |svc, _, a, _| to(svc.set_brief(&s(a, "set"), &s(a, "text")))),
        row("create_set", "Sets", "A new, empty set in the sets folder", props(json!({"name": t("string", "default \"My set\"; the next free name is taken")}), &[]),
            "{name, path, brief}", json!({"name": "Farm"}), |svc, _, a, _| to(svc.create_set(a["name"].as_str()))),
        row("open_set", "Sets", "Open a set (or an asset in one) so the app knows it", props(json!({"path": t("string", "a set's folder, or an asset folder in one")}), &["path"]),
            "{name, path, brief, asset}", json!({"path": "/path/to/My set"}), |svc, _, a, _| to(svc.open_set(&s(a, "path")))),
        row("last_place", "Sets", "The last asset, else the last set", none(), "{asset, set}", json!({}),
            |svc, _, _, _| to(Ok(svc.last_place()))),
        // ---- versions ----
        row("list_versions", "Versions", "An asset's versions, oldest first, with the model and drawing each shows",
            props(json!({"asset": asset()}), &["asset"]), "Version[] (version.json + dir, legacy, model, drawing, sheets, source, trouble, files)",
            json!({"asset": "/path/to/My set/dog"}), |svc, _, a, _| to(svc.list_versions(&s(a, "asset")))),
        row("read_version", "Versions", "One version with what its folder holds", asset_n(),
            "the version + outputs (an AssetState)", json!({"asset": "/path/to/My set/dog", "n": 2}),
            |svc, _, a, _| to(svc.read_version(&s(a, "asset"), n(a, "n")?))),
        row("accept_version", "Versions", "Accept a finished version: it stands in the set", asset_n(), "the version",
            json!({"asset": "/path/to/My set/dog", "n": 2}),
            |svc, _, a, ctx| to(svc.accept_version(&s(a, "asset"), n(a, "n")?, ctx.sink.clone()))),
        row("unaccept_version", "Versions", "Take an accept back", asset_n(), "the version",
            json!({"asset": "/path/to/My set/dog", "n": 2}),
            |svc, _, a, ctx| to(svc.unaccept_version(&s(a, "asset"), n(a, "n")?, ctx.sink.clone()))),
        row("go_back_to_version", "Versions", "Go back to a finished version: a new version that is a copy of it", asset_n(),
            "the new version", json!({"asset": "/path/to/My set/dog", "n": 1}),
            |svc, _, a, ctx| to(svc.go_back_to_version(&s(a, "asset"), n(a, "n")?, ctx.sink.clone()))),
        // ---- making ----
        row("make_version", "Make", "Make the next version, from a note (read by the note agent) or an agent's own settings changes",
            props(json!({"asset": asset(), "note": t("string", "what is still wrong, in words"),
                "pins": {"type": "array", "items": {"type": "object"}, "description": "[{light_deg, turn_deg, label}]"},
                "from": version_n(), "by": t("string", "who asks (default \"you\")"),
                "changes": {"type": "array", "items": {"type": "object", "properties": {"path": {"type": "string"}, "to": {}, "reason": {"type": "string"}},
                            "required": ["path", "to", "reason"], "additionalProperties": false}},
                "size": t("integer", "a texture size from texture-size.json"),
                "instead": t("boolean", "in place of this asset's version being made now")}), &["asset"]),
            "{n, asset, waits}", json!({"asset": "/path/to/My set/dog", "note": "the tail is too short", "by": "Claude Code"}),
            |svc, _, a, ctx| {
                let r: MakeRequest = serde_json::from_value(a.clone()).map_err(|e| e.to_string())?;
                to(svc.make_version(&r, ctx.sink.clone()))
            }),
        row("stop_make", "Make", "Stop the make that runs", none(), "null", json!({}), |svc, _, _, _| to(svc.stop_make())),
        row("making", "Make", "The make going on now, or null", none(),
            "null | {asset, name, n, phase, run, step, started, steps, note, done, long, detail, stopping}", json!({}),
            |svc, _, _, _| to(Ok(svc.making()))),
        row("try_again", "Make", "Make a version that did not finish again, the way its trouble says", asset_n(),
            "{n, asset, waits}", json!({"asset": "/path/to/My set/dog", "n": 3}),
            |svc, _, a, ctx| to(svc.try_again(&s(a, "asset"), n(a, "n")?, ctx.sink.clone()))),
        row("waiting_makes", "Make", "The makes waiting in line", none(), "[{id, asset, name, note, from, again, reads, draws, pick, size, by, since, held, problem}]",
            json!({}), |svc, _, _, _| to(Ok(svc.waiting_makes()))),
        row("remove_waiting", "Make", "Take a make out of the line", props(json!({"id": t("string", "its id in the line")}), &["id"]),
            "null", json!({"id": "1"}), |svc, _, a, ctx| to(svc.remove_waiting(&s(a, "id"), ctx.sink.clone()))),
        row("start_waiting", "Make", "Start a held make (or all of them)", props(json!({"id": t("string", "its id; none: all that are held")}), &[]),
            "null", json!({}), |svc, _, a, ctx| to(svc.start_waiting(a["id"].as_str(), ctx.sink.clone()))),
        row("start_make_from_file", "Make", "A new asset from a model file, a picture or words, and its Version 1",
            props(json!({"path": t("string", "a .glb, a picture, or the words"), "set": set(), "size": t("integer", "texture size"),
                "pick": t("boolean", "draw four and wait for a pick, then build only that one (words or a picture)")}), &["path"]),
            "{ok, message, asset, n, waits, needs}", json!({"path": "a rusty lantern"}),
            |svc, _, a, ctx| to(svc.start_make(&s(a, "path"), a["set"].as_str(), a.get("size").filter(|v| !v.is_null()), a["pick"] == true, ctx.sink.clone())))
            .help("With `pick` Version 1 draws four drawings from four seeds and then waits (state waiting_for_pick); other makes run meanwhile. \
list_versions has them under `sheets`: `sheet` is the picture with the four views (read_file), `usable`, and `says`, what the checks found. pick_drawing builds \
one, also before the others are finished; draw_more draws four more; stop_picking ends the wait. Refused for a model file: it has no drawing."),
        row("pick_drawing", "Make", "Build a version from one of its drawings, exactly as it was drawn",
            props(json!({"asset": asset(), "n": version_n(), "k": {"type": "integer", "minimum": 1, "description": "the drawing's number, as list_versions has it"}}), &["asset", "n", "k"]),
            "{n, asset, waits}", json!({"asset": "/path/to/My set/lantern", "n": 1, "k": 3}),
            |svc, _, a, ctx| to(svc.pick_drawing(&s(a, "asset"), n(a, "n")?, n(a, "k")?, ctx.sink.clone())))
            .help("For a version made with `pick`. Nothing is drawn again: its seed, sheet and views are the ones you saw. The build takes its turn in line \
(`waits`), and drawings still being made are stopped. Until the build starts another pick replaces this one. After a build that was stopped or failed you can pick again, the same one or another. Refused: a \
drawing that is not finished, one whose front view cannot be used, a version being built now (stop_make first), and a finished one."),
        row("draw_more", "Make", "Draw four more drawings to pick from, beside the ones a version has", asset_n(),
            "{n, asset, waits}", json!({"asset": "/path/to/My set/lantern", "n": 1}),
            |svc, _, a, ctx| to(svc.draw_more(&s(a, "asset"), n(a, "n")?, ctx.sink.clone()))),
        row("stop_picking", "Make", "Stop waiting for a pick; the drawings stay and one can still be picked", asset_n(),
            "null", json!({"asset": "/path/to/My set/lantern", "n": 1}),
            |svc, _, a, ctx| to(svc.stop_picking(&s(a, "asset"), n(a, "n")?, ctx.sink.clone()))),
        // ---- heights and game files ----
        row("read_height", "Height", "An asset's real height (D31)", props(json!({"asset": asset()}), &["asset"]),
            "{metres, by, said_by, asking}", json!({"asset": "/path/to/My set/dog"}), |svc, _, a, _| to(svc.read_height(&s(a, "asset")))),
        row("set_height", "Height", "Set an asset's real height; its used game files follow",
            props(json!({"asset": asset(), "metres": {"type": "number", "minimum": 0.01, "maximum": 1000}}), &["asset", "metres"]),
            "{metres, by, said_by, asking}", json!({"asset": "/path/to/My set/dog", "metres": 0.6}),
            |svc, _, a, ctx| to(svc.set_height(&s(a, "asset"), a["metres"].as_f64().unwrap_or(0.0), ctx.sink.clone()))),
        row("write_files", "Height", "Have a finished version's game files at the asset's height", asset_n(),
            "{height, state, problem, details, note}", json!({"asset": "/path/to/My set/dog", "n": 2}),
            |svc, _, a, ctx| to(svc.write_files(&s(a, "asset"), n(a, "n")?, ctx.sink.clone()))),
        row("open_files", "Height", "Where a version's game files are (the window's button also opens Finder)",
            props(json!({"asset": asset(), "n": version_n(), "engine": one_of(&["sbox", "unreal", "roblox"], "none: all of them")}), &["asset", "n"]),
            "{folder, opened}", json!({"asset": "/path/to/My set/dog", "n": 2, "engine": "roblox"}),
            |svc, _, a, _| svc.files_folder(&s(a, "asset"), n(a, "n")?, a["engine"].as_str())
                .map(|p| json!({"folder": p.display().to_string(), "opened": false})).map_err(Refusal::from)),
        // ---- show (D19) ----
        row("show", "App", "Ask to show the person two versions side by side (waits while they type a note)",
            props(json!({"asset": asset(), "before": version_n(), "now": version_n(), "by": t("string", "who asks"),
                "args": {"type": "array", "items": {"type": "string"}, "description": "a second launch's arguments (`show <asset> --before N`)"},
                "cwd": t("string", "the folder those arguments were given in")}), &[]),
            "{id, asset, name, before, now, by, at, held}", json!({"asset": "/path/to/My set/dog", "before": 2, "now": 3, "by": "Claude Code"}),
            |svc, _, a, ctx| {
                if let Some(args) = a["args"].as_array() {
                    let argv: Vec<String> = std::iter::once("pipeline".to_string())
                        .chain(args.iter().filter_map(|x| x.as_str().map(str::to_string)))
                        .collect();
                    let cwd = a["cwd"].as_str().map(PathBuf::from).unwrap_or_else(|| std::env::current_dir().unwrap_or_default());
                    to(svc.show_argv(&argv, &cwd, ctx.sink.as_ref()).and_then(|r| r.ok_or_else(|| "not a show command".to_string())))
                } else {
                    let args: ShowArgs = serde_json::from_value(a.clone()).map_err(|e| e.to_string())?;
                    to(svc.show(&args, ctx.sink.as_ref()))
                }
            }),
        row("pending_show", "App", "Show requests not yet dismissed", none(), "ShowRequest[]", json!({}), |svc, _, _, _| to(Ok(svc.pending_show()))),
        row("dismiss_show", "App", "Dismiss a show request", props(json!({"id": {"type": ["string", "integer"]}}), &["id"]),
            "null", json!({"id": "1"}),
            |svc, _, a, _| {
                let id = match &a["id"] { Value::Number(n) => n.to_string(), v => v.as_str().unwrap_or("").to_string() };
                to(svc.dismiss_show(&id))
            }),
        row("present", "App", "Put models in front of the person: before and now side by side, playing their clip together (waits while they type a note)",
            props(json!({
                "title": t("string", "what this shows, in a few plain words"),
                "by": t("string", "who asks (default \"An agent\")"),
                "items": {"type": "array", "minItems": 1, "maxItems": 12, "description": "one row per model, in order", "items": {
                    "type": "object", "properties": {
                        "name": t("string", "what the model is (\"Horse\")"),
                        "before": shown("the model before the change (leave it out to show the new one alone)"),
                        "now": shown("the model now"),
                        "clip": t("string", "the clip to play first (default: the first both have)"),
                        "say": t("string", "one plain line under its name: what changed"),
                        "ask": ask(),
                        "marks": {"type": "array", "minItems": 1, "maxItems": 20, "items": mark_ask(false), "description": "places to paint, with words"}},
                    "required": ["name", "now"], "additionalProperties": false}},
                "replace": t("string", "the id of an earlier presentation of yours that this one takes the place of: the next round"),
                "ask": ask(),
                "heat": one_of(&KINDS, "the heat map it opens with (default: off)"),
                "compare": t("boolean", "with heat: open it as better or worse, where that map is less now and where it is more")}), &["title", "items"]),
            "{id, title, by, at, held, replaces, items: [{name, clip, before: {file, what, clips, front}, now: {file, what, clips, front}, say, ask}], rev, heat, compare, ask, marks: [Mark], talk, round, rounds, replaced_by, listening, said, heard}",
            json!({"title": "The back no longer squeezes in the walk", "by": "Claude Code", "items": [
                {"name": "Horse", "before": {"session": "horse-1a2b3c", "at": "opened"}, "now": {"session": "horse-1a2b3c"}, "clip": "Walk"},
                {"name": "Pig", "before": {"asset": "/path/to/My set/pig", "n": 2}, "now": {"asset": "/path/to/My set/pig", "n": 3}},
                {"name": "Dog", "now": {"file": "/path/to/dog.glb"}}]}),
            |svc, _, a, ctx| crate::present::present(svc, a, ctx))
            .help("Each model is named one of three ways: {asset, n} a finished version; {session} an open edit session as it is now, unsaved \
changes and clips included; {file} a .glb file by its absolute path. For the state before your edit, with nothing saved or undone: {session, at: \"opened\"} \
as the session opened it, {session, at: \"<checkpoint>\"} a checkpoint, or {session, back: 2} two changes ago. \
A session with inside parts can show them: {session, show: \"half\"} (or \"inside\", or \"cut\"). \
A version saved with them, or a .glb file that has them under its whole skin, needs no word: the person picks Skin, Half or Inside there (D77). \
The app copies every model as you ask, so the presentation still works after you go on editing, close the session or remove a file. \
It comes forward at once, or, while the person types a note (held: true), waits as one line under the top bar: do not send it again. \
All models turn under one camera and play on one clock; each row is framed to its own size, and before and now share a scale. \
Corrected something? Send it again with `replace` and the id you got: it is the next round of the same presentation. The person can still \
read the earlier one, and their marks that are not done come along on an item of the same name, with their numbers: answer each with \
say_presentation. An earlier round takes nothing new; a refusal names the newest one. \
To explain a change in the same call: `say` per item is one plain line under its name; `ask` (per item, or for the whole) is a question they answer \
with one click; `marks` paints places with words (see mark_presentation for the ways to name a place); `heat` opens with that heat map on, and \
`compare: true` with where it got better or worse. `say`, `ask`, `heat` and `compare` can be set or changed later, once you have the numbers: \
change_presentation. A new round's own marks are numbered from 1 again; the person's keep their numbers. Marks \
that need the measuring (`worst`, `changed`) come a little later; one that could not be placed says why in `problem` (read_presentation). \
Refused, with nothing shown: a model that is not there, naming the item; a file the app cannot draw; a clip neither model has."),
        row("pending_presentations", "App", "Presentations the person has not opened yet", none(), "Presented[]", json!({}), |svc, _, _, _| to(Ok(svc.presents.pending()))),
        row("read_presentation", "App", "One presentation; its models are GET /api/file?presentation=<id>&rel=<file>", props(json!({"id": t("string", "its id")}), &["id"]),
            "Presented", json!({"id": "p-1a2b3c"}), |svc, _, a, _| to(svc.presents.read(&s(a, "id")))),
        row("dismiss_presentation", "App", "A presentation was opened, or is not wanted now: it no longer waits", props(json!({"id": t("string", "its id")}), &["id"]),
            "null", json!({"id": "p-1a2b3c"}), |svc, _, a, _| to(svc.presents.dismiss(&s(a, "id")))),
        // ---- presentations that explain themselves (D79) ----
        row("list_presentations", "Presentations", "The presentations still kept, the newest first; a thread of rounds is one, by its newest", none(),
            "[{id, title, by, at, items, round, rounds, waiting, marks, open_marks, unheard}]", json!({}), |svc, _, a, ctx| crate::explain::list(svc, a, ctx))
            .help("Find a presentation again, also after it was closed or the app was started again; the newest 20 are kept. `open_marks`: marks not ticked off. \
`unheard`: how many things the person did that no agent surely got; read them with wait_presentation {id, after: 0, seconds: 0}, and wait on with its `next`: \
that says you have them."),
        row("read_measured", "Presentations", "Everything measured of a presentation's items, with the heat files' names",
            props(json!({"id": pid()}), &["id"]), "Measured[]", json!({"id": "p-1a2b3c"}), |svc, _, a, ctx| crate::explain::read_measured(svc, a, ctx))
            .help("The whole of it, as the app draws it: every curve, and the names of the heat files (GET /api/file?presentation=<id>&rel=<file>). It answers at once with \
what there is; `state` is waiting, measuring, ready or failed (`why` says why). For the numbers alone use measure_presentation."),
        row("measure_presentation", "Presentations", "What changed, in numbers: stretch, moved, twitch and folded, before and now, with the worst places",
            props(json!({"id": pid(), "item": {"type": ["string", "integer"], "description": "one item only: its name, or its number from 1 (default: every item)"}, "clip": t("string", "one clip only (default: every clip measured)"),
                "curves": t("boolean", "the value at every moment too"), "seconds": seconds(120, "how long to wait for the measuring to finish (default 60)")}), &["id"]),
            "{id, ready, items: [{item, name, state, why, size, per, moved_by, clips: [{clip, moments, seconds, kinds: {stretch: {before: {mean, peak, peak_at, most}, now, worst: {before: [Worst], now: [Worst]}, change, changed: [{better, before, now, at, spot, bones, place}]}}, missing}]}]}",
            json!({"id": "p-1a2b3c", "item": "Horse"}), |svc, _, a, ctx| crate::explain::measure(svc, a, ctx))
            .help("Measured in the background from the moment you present; this waits up to `seconds` for it and answers what there is (`ready: false`: ask again for the rest). \
stretch: how far the skin is pulled or squashed against its rest shape, times (1 is as at rest, under 1 squashed). moved: how far the surface is from \
the before's at the same moment. twitch: sudden jolts of the skin. folded: skin buried in the body deeper than at rest. The last three are % of the \
model's height (`per: length`: of its longest side, for a flat one). `mean` and `peak` are the % of the skin's area past where the heat map starts to show, \
over the clip and at its worst moment `peak_at` (a share of the clip); for moved, the mean distance. `most` is the largest single value of any triangle, so it \
can be further out than the first `worst` place, which must be large enough to see; it is what the app shows under the item's name. `change` is \
now's mean minus before's: below 0 is less of it. `changed` is where it got better or worse the most, the largest change first, each with the largest value \
there over the clip before and now: argue from these; it is there when before and now are one mesh. moved has neither: it is itself the difference \
between the two, so it is given once, as now's. An item's name may be in small or capital letters. \
Each `worst` place has its value, moment, bones and words; paint one with mark_presentation {place: {worst: \"stretch\", nth: 1, side: \"now\"}}, or a changed one with {place: {changed: \"stretch\", nth: 1}}. \
A kind that means nothing there (no skin, no clip, no before) is not listed; one that could not be measured is in `missing`, with why."),
        row("mark_presentation", "Presentations", "Paint marks on the models with words, change or remove your own: the person sees them at once",
            props(json!({"id": pid(), "by": who(),
                "add": {"type": "array", "minItems": 1, "maxItems": 20, "items": mark_ask(true)},
                "change": {"type": "array", "minItems": 1, "maxItems": 20, "items": {"type": "object", "properties": {
                    "mark": mark_n(), "text": t("string", "its new words"), "place": place(), "side": mark_side(),
                    "clip": t("string", "a clip"), "at": share(), "view": mark_view(), "heat": mark_heat()}, "required": ["mark"], "additionalProperties": false}},
                "remove": {"type": "array", "minItems": 1, "items": mark_n()}}), &["id"]),
            "{added: [n], marks: [Mark]}",
            json!({"id": "p-1a2b3c", "by": "Claude Code", "add": [{"item": "Horse", "place": {"worst": "stretch", "side": "before"}, "text": "The skin tore here"}]}),
            |svc, _, a, ctx| crate::explain::mark(svc, a, ctx))
            .help("A mark is paint on the model that moves with its skin, a number, and your words. Name its place one way: {worst: \"stretch\", nth: 2, side: \"before\"} \
the second worst measured place (it brings its own clip and moment); {changed: \"stretch\", nth: 1} where it got better or worse the most; {bone: \"front_upper_l\"} round a bone; {at: [x, y, z], r: 0.05} a place on the skin of the \
model at rest, metres; {spots: [{at, r}]} several. `side` is which model is painted (default both); `at` beside `clip` is the moment, a share \
of the clip, where opening the mark stops the clock. The camera is found for you unless you give a view. \
`remove` is done first, then `change`, then `add`; one thing wrong refuses the whole call and changes nothing. Only agents' marks can be changed or \
removed: answer the person's with say_presentation. It may wait up to a minute for the measuring when you name a worst place. \
Paint stays on the skin that hangs together with its middle: a large r never reaches the other leg. \
Answers the new numbers, and every mark added or changed as it now stands: `place` in words, its bones, and `numbers`, the largest value in its paint over the \
whole clip, before and now (for a changed place, that place's own). At most 60 marks of agents'; the person's are counted apart. \
Look at your own marks with look_presentation before you argue from them."),
        row("say_presentation", "Presentations", "Say something in a presentation: under a mark, or in general",
            props(json!({"id": pid(), "by": who(), "text": t("string", "plain words"), "mark": mark_n(),
                "done": t("boolean", "with mark: tick it off (false: open it again)")}), &["id", "text"]),
            "Said", json!({"id": "p-1a2b3c", "by": "Claude Code", "mark": 3, "text": "Lowered the elbow; look again in the next round"}),
            |svc, _, a, ctx| crate::explain::say(svc, a, ctx))
            .help("With `mark` it is a reply under that mark, yours or the person's; without, a line for the whole presentation. The person sees it at once. \
`done: true` ticks the mark off (they can open it again); do it only when the thing is right, not when you have read it. At most 2,000 characters; text is shown as \
text, no links or markup."),
        row("change_presentation", "Presentations", "Set or change an item's line, a question, or the heat map it opens with, while the person looks at it",
            props(json!({"id": pid(), "by": who(),
                "items": {"type": "array", "minItems": 1, "maxItems": 12, "items": {"type": "object", "properties": {
                    "item": item(), "say": t("string", "one plain line under its name: what changed (empty: none)"), "ask": ask()}, "additionalProperties": false}},
                "ask": ask(), "heat": one_of(&KINDS, "the heat map it opens with"),
                "compare": t("boolean", "open it as better or worse")}), &["id"]),
            "Presented", json!({"id": "p-1a2b3c", "by": "Claude Code", "items": [{"item": "Horse", "say": "The knee stretches a third less; the hip is as it was"}]}),
            |svc, _, a, ctx| crate::explain::change(svc, a, ctx))
            .help("Show first, measure, then say what the numbers say: this sets the line and the questions of a presentation the person already has open. What you leave out \
stays. A question with other words, or without the option they picked, loses its answer; the same one keeps it. `heat` and `compare` are how it opens: \
where the person has it open and has not touched the map, it changes at once."),
        row("wait_presentation", "Presentations", "Wait until the person says something: new marks, replies, answers",
            props(json!({"id": pid(), "after": {"type": "integer", "minimum": 0, "description": "the `next` of your last answer (default 0: everything they did)"},
                "seconds": seconds(300, "how long to wait (default 60)")}), &["id"]),
            "{id, quiet, next, acts: [Act], marks: [Mark], replaced_by}", json!({"id": "p-1a2b3c", "after": 0, "seconds": 60}),
            |svc, _, a, ctx| crate::explain::wait(svc, a, ctx))
            .help("It answers at once when the person did something after `after`, else as soon as they do, else after `seconds` with {quiet: true, acts: []}. Give each answer's \
`next` as the next `after`. `acts` is what they did, in order (mark, change, remove, reply, message, answer, done, reopen); `marks` are the marks those are about, whole, \
with `place`, `bones` and `numbers` (null for a moment after they paint: read_presentation has them soon after). An act's `round` is the round it was done in: its `mark` is a \
number of that round. The app says they were read once you wait again with that `next`, so do it also before you go and work. While you wait, the app shows them that you \
listen, so wait short and ask again. Leave this running in the background and go on when it ends: \
while r=$(curl -s $URL/api/wait_presentation -d '{\"id\":\"p-1\",\"after\":4,\"seconds\":60}'); echo \"$r\" | grep -q '\"quiet\": true'; do :; done; echo \"$r\" \
`replaced_by`: a next round took its place while you waited; wait on that one, with the same `after`."),
        row("look_presentation", "Presentations", "A picture of an item as the person sees it: before and now side by side, with the heat and the paint",
            props(json!({"id": pid(), "item": item(), "heat": one_of(&KINDS, "a heat map (default: none)"),
                "worst": t("boolean", "with heat: every triangle's worst over the whole clip"),
                "compare": t("boolean", "with heat: where it got better (blue) or worse (red) over the whole clip, or at `at`"),
                "marks": t("boolean", "draw the marks (default true)"),
                "mark": {"type": "integer", "minimum": 1, "description": "look at this mark: its view, clip and moment"},
                "view": {"anyOf": [one_of(&VIEWS, "a named view"), mark_view()], "description": "default: from the front left, the whole model"},
                "clip": t("string", "default: the item's"), "at": share(),
                "sides": {"type": "array", "minItems": 1, "maxItems": 2, "items": one_of(&["before", "now"], ""), "description": "default: both"},
                "size": {"type": "integer", "minimum": 128, "maximum": 1024, "description": "pixels a side, default 512"}}), &["id"]),
            "{path, rel, url, width, height, item, clip, at, view}", json!({"id": "p-1a2b3c", "item": "Horse", "heat": "stretch", "mark": 1}),
            |svc, _, a, ctx| crate::explain::look(svc, a, ctx))
            .help("Writes a PNG and answers its path: before and now side by side from the same camera, with the paint and, when asked, a heat map, as the person sees them. \
`mark` looks where that mark is, at its moment, or, when it has none, where the map it is about is highest; give clip, at or view to look elsewhere. With heat and no moment \
it takes the one where the heat is highest; `worst: true` shows every triangle at its own worst instead. Marks that are done are not drawn. The newest 20 pictures of a presentation stay."),
        row("person_mark", "Presentations", "The person's own mark, painted with the brush",
            props(json!({"id": pid(), "item": {"type": "integer", "minimum": 1}, "side": mark_side(), "spots": spots(), "clip": {"type": "string"},
                "at": share(), "view": mark_view(), "heat": mark_heat(), "text": {"type": "string"}}), &["id", "item", "side", "spots"]),
            "Mark", json!({"id": "p-1a2b3c", "item": 1, "side": "now", "spots": [{"at": [0.1, 0.4, 0.2], "r": 0.05}], "clip": "Walk", "at": 0.35, "text": "Still folds here"}),
            |svc, _, a, ctx| crate::explain::person_mark(svc, a, ctx)).served(Served::BridgeOnly),
        row("person_say", "Presentations", "The person's own words: under a mark, or in general",
            props(json!({"id": pid(), "text": {"type": "string"}, "mark": mark_n()}), &["id", "text"]),
            "Said", json!({"id": "p-1a2b3c", "mark": 1, "text": "Yes, that is the place"}),
            |svc, _, a, ctx| crate::explain::person_say(svc, a, ctx)).served(Served::BridgeOnly),
        row("person_change", "Presentations", "The person ticks a mark off, or changes or removes one of their own",
            props(json!({"id": pid(), "mark": mark_n(), "text": {"type": "string"}, "done": {"type": "boolean"}, "remove": {"type": "boolean"}}), &["id", "mark"]),
            "Mark or null", json!({"id": "p-1a2b3c", "mark": 1, "done": true}),
            |svc, _, a, ctx| crate::explain::person_change(svc, a, ctx)).served(Served::BridgeOnly),
        row("person_answer", "Presentations", "The person's answer to an item's ask, or to the presentation's",
            props(json!({"id": pid(), "item": {"type": "integer", "minimum": 1}, "pick": {"type": "string"}, "text": {"type": "string"}}), &["id"]),
            "Ask", json!({"id": "p-1a2b3c", "item": 1, "pick": "Now"}),
            |svc, _, a, ctx| crate::explain::person_answer(svc, a, ctx)).served(Served::BridgeOnly),
        row("set_typing", "App", "The note field is being typed in (what an agent shows waits)", props(json!({"typing": t("boolean", "")}), &["typing"]),
            "null", json!({"typing": false}), |svc, _, a, _| { svc.set_typing(a["typing"].as_bool().unwrap_or(false)); to(Ok(())) }),
        row("read_file", "App", "A file inside an asset folder, as bytes",
            props(json!({"rel": t("string", "a path inside the asset folder"), "asset": asset(), "presentation": t("string", "or a presentation's id: rel is then one of its files")}), &["rel"]),
            "bytes", json!({"rel": "takes/2/concept/sheet.png", "asset": "/path/to/My set/dog"}),
            |_, _, _, _| Err(Refusal::new("GET /api/file?rel=<path>&asset=<asset folder>"))).served(Served::Get),
        // ---- settings, stage runs ----
        row("get_settings", "Settings", "The app settings", none(), "Settings", json!({}), |svc, _, _, _| to(Ok(svc.get_settings()))),
        row("save_settings", "Settings", "Write the app settings", props(json!({"settings": t("object", "the whole Settings")}), &["settings"]),
            "Settings", json!({"settings": {}}),
            |svc, _, a, _| {
                let st: Settings = serde_json::from_value(a["settings"].clone()).map_err(|e| e.to_string())?;
                to(svc.save_settings(st))
            }).served(Served::BridgeOnly),
        row("open_asset", "Stage runs", "Open an asset folder for the stage runs", props(json!({"path": asset()}), &["path"]),
            "AssetState", json!({"path": "/path/to/My set/dog"}), |svc, _, a, _| to(svc.open_asset(&s(a, "path")))),
        row("asset_state", "Stage runs", "What the open asset folder holds", none(), "AssetState", json!({}), |svc, _, _, _| to(svc.asset_state())),
        row("list_files", "Stage runs", "Files in the open asset folder", props(json!({"sub": t("string", "a folder inside it")}), &[]),
            "[{rel, dir, bytes}]", json!({"sub": "takes/2"}), |svc, _, a, _| to(svc.list_files(&s(a, "sub")))),
        row("plan_run", "Stage runs", "The make-asset lines a stage run would run", props(json!({"request": t("object", "{stage, start, stop, sets}")}), &["request"]),
            "[line]", json!({"request": {"stage": "export"}}),
            |svc, _, a, _| {
                let r: RunRequest = serde_json::from_value(a["request"].clone()).map_err(|e| e.to_string())?;
                to(svc.plan(&r).map(|p| p.iter().map(|c| c.line()).collect::<Vec<_>>()))
            }),
        row("run", "Stage runs", "Run make-asset steps on the open asset (writes its out/)", props(json!({"request": t("object", "{stage, start, stop, sets}")}), &["request"]),
            "{run}", json!({"request": {"stage": "export"}}),
            |svc, _, a, ctx| {
                let r: RunRequest = serde_json::from_value(a["request"].clone()).map_err(|e| e.to_string())?;
                to(svc.run(&r, ctx.sink.clone()))
            }),
        row("cancel_run", "Stage runs", "Stop a stage run", props(json!({"run": t("integer", "its id")}), &["run"]), "null", json!({"run": 1}),
            |svc, _, a, _| to(svc.cancel_run(a["run"].as_u64().unwrap_or(0)))),
        row("running", "Stage runs", "The stage run going on, or null", none(), "null | run id", json!({}), |svc, _, _, _| to(Ok(svc.runner.running()))),
        // ---- models, licences, this Mac ----
        row("list_models", "Models", "The models, their licences and whether they are here", none(), "ModelView[]", json!({}), |svc, _, _, _| to(svc.list_models())),
        row("read_licence", "Models", "A model's licence text", props(json!({"id": t("string", "a model id")}), &["id"]),
            "{id, name, url, text, sha256}", json!({"id": "dinov3"}), |svc, _, a, _| to(svc.read_licence(&s(a, "id")))),
        row("licences_due", "Models", "The licences not validly accepted", none(), "{models, again}", json!({}), |svc, _, _, _| to(svc.licences_due())),
        row("accept_licences", "Models", "Accept licences (the person's own click; the dev bridge only with --allow-accept)",
            props(json!({"licences": {"type": "array", "items": {"type": "object"}, "description": "[{id, sha256}], exactly what the screen listed"}}), &["licences"]),
            "[{model, licence_sha256, accepted_at}]", json!({"licences": [{"id": "dinov3", "sha256": "..."}]}),
            |svc, _, a, ctx| {
                if ctx.host != (Host::Bridge { allow_accept: true }) {
                    return Err(Refusal::new("the dev bridge does not accept licences (start it with --allow-accept on a scratch settings folder)"));
                }
                let list: Vec<Agreed> = serde_json::from_value(a["licences"].clone()).map_err(|e| format!("licences: {e}"))?;
                to(svc.accept_licences(&list, ctx.sink.clone()))
            }).served(Served::BridgeOnly),
        row("install_models", "Models", "Find or download accepted models", props(json!({"ids": {"type": "array", "items": {"type": "string"}}}), &["ids"]),
            "null", json!({"ids": ["dinov3"]}),
            |svc, _, a, ctx| {
                let ids: Vec<String> = serde_json::from_value(a["ids"].clone()).map_err(|e| format!("ids: {e}"))?;
                to(svc.install_models(&ids, ctx.sink.clone()))
            }),
        row("cancel_install", "Models", "Stop a download between chunks", props(json!({"id": t("string", "a model id")}), &["id"]),
            "null", json!({"id": "dinov3"}), |svc, _, a, _| to(svc.cancel_install(&s(a, "id")))),
        row("read_hardware", "Models", "This Mac against what the steps need (D32)", none(), "{facts, warnings, rows, models, models_need, key, dismissed, measured}",
            json!({}), |svc, _, _, _| to(svc.read_hardware())),
        row("dismiss_hardware", "Models", "Close the hardware banner", props(json!({"key": t("string", "from read_hardware")}), &["key"]),
            "as read_hardware", json!({"key": "..."}), |svc, _, a, _| to(svc.dismiss_hardware(&s(a, "key")))),
        row("open_licence_page", "Models", "Open a licence's source page in the browser", props(json!({"id": t("string", "a model id")}), &["id"]),
            "null", json!({"id": "dinov3"}), |_, _, _, _| Err(Refusal::new("only the app window opens pages"))).served(Served::WindowOnly),
        row("open_claude_page", "Models", "Open the page Claude Code is got from", none(), "null", json!({}),
            |_, _, _, _| Err(Refusal::new("only the app window opens pages"))).served(Served::WindowOnly),
        // ---- edit sessions (D33) ----
        row("edit_open", "Session", "Open an edit session on a finished version; nothing is saved until edit_save",
            props(json!({"asset": asset(), "from": version_n(), "by": t("string", "who edits, as the version will say (default \"An agent\")")}), &["asset", "from"]),
            "{session, asset, from, summary}", json!({"asset": "/path/to/My set/dog", "from": 2, "by": "Claude Code"}),
            |svc, _, a, ctx| edit::open(svc, a, ctx))
            .help("Copies the version's master into edits/<id>/ inside the asset and starts the edit worker on it. Refused: a version that is \
not finished; an asset being made now (try again once it is finished); an asset in a set this app does not know (open_set it first); a \
version with no master. The summary gives triangles (and triangles_from, the count it opened with: information, never a limit), \
bounds and height in metres, pieces, open edges and holes, the paint maps, skin, joints and clips."),
        row("edit_list", "Session", "The open edit sessions, also those left open when the app closed", none(),
            "[{session, asset, name, stem, from, by, opened, calls, changes, last, picture, live, summary}]", json!({}), |svc, _, _, _| edit::list(svc)),
        row("undo", "Session", "Take back the last change", props(json!({"session": session()}), &["session"]),
            "{changed, summary}", json!({"session": "dog-1a2b3c"}), |svc, _, a, ctx| edit::undo(svc, a, ctx))
            .help("Refused when nothing has changed since the session opened (or since the last rollback took it there)."),
        row("checkpoint", "Session", "Name this point, to roll back to", props(json!({"session": session(), "tag": t("string", "a name")}), &["session", "tag"]),
            "{tag, summary}", json!({"session": "dog-1a2b3c", "tag": "before-cut"}), |svc, _, a, ctx| edit::checkpoint(svc, a, ctx)),
        row("rollback", "Session", "Go back to a checkpoint; the changes after it are gone", props(json!({"session": session(), "tag": t("string", "a checkpoint's name")}), &["session", "tag"]),
            "{tag, changed, summary}", json!({"session": "dog-1a2b3c", "tag": "before-cut"}), |svc, _, a, ctx| edit::rollback(svc, a, ctx))
            .help("An unknown tag is refused with the tags there are. A checkpoint taken back by undo is gone."),
        row("edit_close", "Session", "Close a session without saving; its folder is removed",
            props(json!({"session": session(), "asset": t("string", "only when the same session is in two assets (a copied set): the one to close it in")}), &["session"]),
            "null", json!({"session": "dog-1a2b3c"}), |svc, _, a, ctx| edit::close(svc, a, ctx))
            .help("Ends the session's worker at once, also in the middle of a long look, and removes edits/<id>/. Nothing is saved. \
A set copied while a session was open holds that session twice; every other command then refuses it, naming both assets, and \
edit_close with `asset` closes it in the one given."),
        row("edit_save", "Session", "Save the session as the asset's next version (Version N+1), beside the one it was opened from",
            props(json!({"session": session(), "why": t("string", "one line: what changed and why"), "by": t("string", "who edited (default: as opened)"),
                "inside": t("boolean", "keep the inside parts in the version, for a game that opens the model up (default false: they are left out)")}), &["session", "why"]),
            "{asset, n, checks, rows, triangles, triangles_from, pictures, rigged, files, inside, cuts}", json!({"session": "dog-1a2b3c", "why": "Mouth opens; Bark clip", "by": "Claude Code"}),
            |svc, _, a, ctx| edit::save(svc, a, ctx))
            .help("Writes takes/<N+1>/ (the number is taken at this moment) with export/<stem>/master.glb and asset.json, <stem>.glb, \
settings.json and concept/ from the version it was opened from, edit.json (every call and answer) and edit/ (every \
picture the session drew; `pictures` in the answer says where). version.json says why: {kind: \"edit\", text, by, from}. Refused, with the session kept open: while the asset is being made; \
with no change; when check_master fails the new master (its rows are given). There is no triangle budget for an edit: the answer \
gives triangles and triangles_from as information, and the triangles row says the two counts and no limit. Its game files are then written in the background for every engine, as a made version's are (`files` says so; \
list_versions shows them writing, then right or failed; a failure does not undo the save, and write_files tries again). A rigged \
version's Unreal and Roblox files are one animated .glb each with its bones and every clip (D52), and its s&box files \
one .fbx with the same (D67: checked with other readers, never opened in s&box). A session with inside parts (inside_make): they are left out unless inside is true, and \
closing the session then loses them, so save with them when a game may want them. Kept, the version has with_inside.glb beside its \
master: the same skin, bones and clips, and each limb's insides as named meshes of their own; Unreal gets one file a limb, Roblox \
<stem>_with_inside.glb, s&box the skin only. On a four-legged animal the same file also has the skin in pieces and closed cut faces, for the game to keep \
hidden until it takes a limb off (D64): `cuts` names the places (front_l_upper, neck ...) and says why any was left out. The master and every other file are the same either way. `inside` in the answer says kept or left out; \
inside parts that are out of date refuse the save when it is true. Kept, the person can look at them on the asset screen: Skin, Half or Inside under the two views (D77). The session is closed once saved."),
        // ---- the edit worker's commands (docs/edit-worker.md) ----
        row("look", "Look", "Pictures of the model in the PSX look, textured, nearest texels",
            props(json!({"session": session(),
                "views": {"type": "array", "minItems": 1, "items": {"anyOf": [one_of(&VIEWS, "a named view"),
                    {"type": "object", "properties": {"from": point("camera position"), "at": point("where it looks")}, "required": ["from", "at"], "additionalProperties": false}]},
                    "description": "default [\"three_quarter\"]"},
                "size": {"type": "integer", "minimum": 64, "maximum": 2048, "description": "pixels, default 512"},
                "highlight": t("string", "a selection to mark"),
                "colour_by": {"type": "string", "pattern": "^(paint|part|bone|weight:.+)$", "description": "paint (default), part, bone, or weight:<bone>"},
                "ticks": t("boolean", "a metric ruler on the picture, labelled in the model's own metres"),
                "wire": t("boolean", "darken the edges between the triangles you can see (where the mesh runs)"),
                "sheet": t("boolean", "all the views side by side in one picture"),
                "show": one_of(&SHOWS, "of a model with inside parts: the skin (default), the inside parts alone, half: the skin of the model's right side only, or cut: the limbs drawn off where a game may cut them, with their cut faces"),
                "clip": t("string", "pose it at a clip's time"), "time": {"type": "number", "minimum": 0}}), &["session"]),
            "{pictures: [{name, rel, url, path}]}", json!({"session": "dog-1a2b3c", "views": ["front", "right"], "ticks": true, "wire": true, "sheet": true}), worker)
            .help("Draws on the CPU in the PSX look: base colour with nearest texels, times occlusion, two lights, flat faces. Each \
picture comes back as `path` (the PNG on this Mac: read it directly when you can read files, no second call), `rel` and `url` \
(GET it: /api/file?asset=...&rel=...). `sheet` puts every view in one picture, so one read sees them all. `wire` shows where the \
triangles run. Named views: front (from +z), back, right (from -x: it faces right), left (from +x), top, three_quarter; a camera \
{from, at} looks from `from` at `at` and shows a square |from - at| wide. `ticks` labels the model's own coordinates in metres \
on the bottom and left edges, with the axis named (\"<- z (m)\" means z grows to the left). `highlight` marks a selection in \
acid yellow. `show` inside or half draws the inside parts (inside_make), posed with the skin, from the model's left for half, and cut the limbs drawn off along their cuts; \
it takes no colour_by or highlight. Refused: inside parts that are not there or are out of date, an unknown view, selection or bone, \
colour_by bone or weight:<bone> before skin_auto, a time past the \
clip's end, a time without a clip.")
            .by_worker(),
        row("measure", "Inspect", "Bounds, height, or the distance between two points, in metres",
            props(json!({"session": session(), "what": one_of(&["bounds", "height", "distance"], ""), "a": point("for distance"), "b": point("for distance")}), &["session", "what"]),
            "metres", json!({"session": "dog-1a2b3c", "what": "bounds"}), worker).by_worker(),
        row("slice", "Inspect", "Triangle counts in bands along an axis, with gaps flagged: how a lip line or a hinge is found",
            props(json!({"session": session(), "axis": one_of(&["x", "y", "z"], ""), "bins": {"type": "integer", "minimum": 2, "maximum": 1000}, "within": box_()}), &["session", "axis"]),
            "{bands: [{from, to, triangles, gap}]}", json!({"session": "dog-1a2b3c", "axis": "y", "bins": 40}), worker).by_worker(),
        row("paint_at", "Inspect", "The paint at a point, box or selection, and the darkest spot there",
            props(json!({"session": session(), "point": point("metres"), "box": box_(), "select": t("string", "a selection")}), &["session"]),
            "{colour, brightness, darkest: {point, colour}}", json!({"session": "dog-1a2b3c", "box": {"min": [-0.05, 0.4, 0.45], "max": [0.05, 0.5, 0.52]}}), worker).by_worker(),
        row("select", "Select", "Name a set of triangles by place; later commands use the name",
            props(json!({"session": session(), "name": t("string", "the selection's name"), "where": where_()}), &["session", "name", "where"]),
            "{name, triangles, bounds, pictures, summary}", json!({"session": "dog-1a2b3c", "name": "lower_jaw", "where": {"and": [{"box": {"min": [-0.05, 0.4, 0.45], "max": [0.05, 0.47, 0.53]}}, {"plane": {"point": [0, 0.5, 0.45], "normal": [0, 1, 0], "side": "below"}}]}}), worker)
            .help("A triangle is in when its middle (the mean of its corners) is: selecting never splits a triangle, so on a coarse \
mesh a box follows the triangles' own edges. To get a border that runs exactly along a line, put a plane in the where as a term \
of a top-level `and` (with a box): a later `cut` between this selection and \"rest\" first splits the triangles the plane \
crosses inside the box, then cuts along that border. A plane keeps the side its normal points to (`above`, the default) or \
`below`. `piece` counts separate pieces largest first (0), as the summary does. Naming \"rest\" is refused (cut uses it for \
everything else). The answer has a picture of the selection from three sides (`pictures[0].path`). By a picture (D50): `lasso` \
{view, points, size} takes the triangles whose middles are drawn inside the polygon on that view as `look` draws it at rest, only \
the ones seen there unless `through`; `pick` {view, at, size} the one triangle under a pixel; `linked` {from, within} grows from a \
where across shared edges while the paint stays within `within` of theirs (a whole leg from one pick). Draw points on a `look` \
picture of the same size (on a sheet subtract k * size from x for the k-th view), never on select's zoomed pictures. With a lasso \
or pick the answer also has that view with the polygon or point drawn and the selection marked (`pictures[1]`). Refused: a lasso \
of fewer than 3 points, one holding nothing seen (it says to try through), a pick on the background.")
            .changes().by_worker(),
        row("selections", "Select", "The named selections", props(json!({"session": session()}), &["session"]),
            "[{name, triangles}]", json!({"session": "dog-1a2b3c"}), worker).by_worker(),
        // ---- new colours (Slice 4, D49 and D50) ----
        row("paint", "Paint", "Give a selection one new colour (any RGB); nothing else on the model changes",
            props(json!({"session": session(), "select": t("string", "a selection"), "colour": colour(), "clip": clip()}), &["session", "select", "colour"]),
            "{triangles, texels_painted, colour, colour_asked, moved: {triangles, texels, turned}, in_place, free_before, free_after, clip: {triangles_touched}, pictures, summary}",
            json!({"session": "bench-1a2b3c", "select": "legs", "colour": [24, 24, 28]}), worker)
            .help("Paints every texel the selection's triangles show (their footprint) one flat colour, snapped to the texture's own \
colour steps (6 bits a channel on a baked master: every value a multiple of 4; `colour` is what was painted, `colour_asked` what \
was asked). Nothing outside the selection changes: a selected triangle that shares texels with an unselected one (on the border \
of the part, inside one texture island) first gets its own copy of every texel it reads, in all four maps, in free space in the \
texture, with one texel of padding (turned a quarter turn only when it fits no other way); the rest are painted where they are. \
With `clip` (places in space: box, sphere, plane and their and, or, not) only the texels whose own point on the surface lies \
inside are painted, so a collar or stripe gets edges that follow its planes texel by texel through the triangles (no subdivide, \
no new triangles); only the selected triangles holding such a texel are touched or moved. \
The normal, occlusion and metal-roughness maps are not changed, so the new colour is still shaded by the bake. To keep the drawn \
shading and grain and only change the colour, use `recolour`; to make a part metal, `metal`. A moved triangle makes a texture seam, so `reduce` folds less freely \
there afterwards. The answer has a before and after picture of the selection (`pictures[0].path`). Refused, changing nothing: an \
unknown selection, a model with no base colour map, no room in the texture for the border triangles (it says how many and the \
texels they need; growing the texture is not built), a clip holding no texel of the selection or naming whole triangles \
(selection, piece, paint, lasso: put those in the selection), maps of different sizes when a triangle must move.")
            .changes().by_worker(),
        row("recolour", "Paint", "Move a selection's paint toward a colour, keeping its drawn shading, grain and speckle",
            props(json!({"session": session(), "select": t("string", "a selection"), "colour": colour(),
                "strength": {"type": "number", "minimum": 0, "maximum": 1, "description": "1 (default) moves the part's mean colour all the way to `colour`, 0.5 halfway"},
                "clip": clip()}), &["session", "select", "colour"]),
            "{triangles, texels, mean_before, mean_after, colour, strength, detail_kept: {lightness_corr, lightness_spread_ratio}, clipped, moved, in_place, clip: {triangles_touched}, pictures, summary}",
            json!({"session": "hen-1a2b3c", "select": "comb", "colour": [150, 20, 30], "strength": 1}), worker)
            .help("Moves every texel the selection shows by the same step in OKLab (a colour space where equal steps look equal), so \
the part's mean colour lands on `colour` (or `strength` of the way) and each texel keeps its difference from the mean: black iron \
legs keep their drawn shading, a deeper red comb keeps its speckle. A texel whose colour a screen cannot show keeps its lightness \
and loses some strength of colour; the colour step is then made again so the part's mean still lands on the colour asked. Near \
pure black or white the shading itself is squeezed (nothing is darker than black): `detail_kept` shows it. Results snap to the \
texture's colour steps. Nothing outside the selection changes (the same own-texels step as `paint`); `clip` limits it to the \
texels inside places in space, as in `paint`. `detail_kept` says how much of the shading was kept (lightness correlation before \
and after; spread ratio); `clipped` is the share of texels whose new colour was past what a screen shows (lighter than white, \
darker than black, or a stronger colour) and was brought back: information, never a limit. Refused, changing nothing: strength 0 \
(nothing to do), an unknown selection, no room in the texture, a clip as paint refuses.")
            .changes().by_worker(),
        row("metal", "Paint", "Say a selection is metal, all of it or only where its bare metal shows, or that it is not",
            props(json!({"session": session(), "select": t("string", "a selection: its name is kept as the metal part's name"),
                "on": t("boolean", "false: it is not metal after all (default true)"),
                "roughness": {"type": "number", "minimum": 0, "maximum": 1, "description": "0.2 polished, 0.4 (default) worn iron or tin, 0.7 dull cast iron"},
                "colour": colour(),
                "clip": clip(),
                "bare": {"type": "object", "description": "only the texels painted near this colour: the chips in a coat of paint",
                    "properties": {"colour": colour(), "within": {"type": "number", "minimum": 0, "maximum": 765, "description": "the sum of the R, G and B differences, default 90"}},
                    "required": ["colour"], "additionalProperties": false}}), &["session", "select"]),
            "{triangles, texels, metal, roughness, metal_parts, metal_share, moved, in_place, pictures, summary}",
            json!({"session": "cart-1a2b3c", "select": "hoops", "roughness": 0.4, "bare": {"colour": [69, 66, 60], "within": 70}}), worker)
            .help("Judge by what it looks like: bare or worn metal is metal, a coat of paint over metal is not, and neither is thick rust. \
Metal shows no colour of its own, only what it reflects times its paint colour, so near-black paint stays near-black: give `colour` \
(worn iron about [150, 146, 138], tin or steel [180, 180, 176], brass [200, 160, 80]) to move just the metal texels toward it, their grain kept \
as in `recolour`. A texel is metal or it is not. `clip` keeps it to places in space, `bare` to texels painted near one colour, both \
together to where both hold: one mask for metal, roughness and colour. Nothing outside the selection changes (the same \
own-texels step as `paint`). `look`, `present` and the app draw metal reflecting a small studio; everything else is drawn as before. The \
save writes the part's name and `metal: true` in asset.json, without which the check refuses metal. `on: false` takes the metal \
off again and leaves the roughness unless you give one (undo brings the old one back). `paint` does not take metal off: after a \
coat of paint call this with `on: false`. Refused, changing nothing: an unknown selection, a clip or bare that holds no texel of \
it, no room in the texture for the border triangles.")
            .changes().by_worker(),
        row("weather", "Paint", "Age a selection: rust, chipped edges, grime in the hollows or dust on the tops, in patches that follow the shape",
            props(json!({"session": session(), "select": t("string", "a selection"),
                "kind": one_of(&["rust", "chips", "grime", "dust"], "one a call: call again for the next"),
                "amount": {"type": "number", "minimum": 0, "maximum": 1, "description": "0.25 light, 0.5 medium, 0.85 heavy"},
                "seed": {"type": "integer", "minimum": 0, "maximum": 1000000, "description": "another number puts the patches elsewhere (default 0)"},
                "on": {"type": "object", "properties": {"metal": {"type": "boolean", "enum": [true]}, "colour": colour(), "within": {"type": "number", "minimum": 0, "maximum": 765}}, "additionalProperties": false,
                    "description": "{metal: true}: only what is metal (said with `metal`). {colour, within}: only where the paint is near this colour (sum of the R, G and B differences, default 90), texel by texel: rust on the iron and not on the wood beside it"},
                "clip": clip()}), &["session", "select", "kind", "amount"]),
            "{kind, amount, seed, triangles, texels_worn, worn, could, roughness, moved: {triangles, texels, turned}, in_place, free_after, clip: {triangles_touched}, pictures, summary}",
            json!({"session": "cart-1a2b3c", "select": "hoops", "kind": "rust", "amount": 0.5, "on": {"colour": [62, 62, 58], "within": 42}}), worker)
            .help("Paints wear into the colour and roughness texels the selection shows, over the drawn paint, which still shows through. \
`rust` starts at edges and grooves; `chips` are pale spots on edges that stand out; `grime` gathers in hollows, corners and the dark \
gaps the paint draws; `dust` lies on what faces up (+Y), so give the model its standing pose first. Rust goes where \
you say. Surest: say what is metal first (`metal`), then `on` {metal: true}. Else select the iron, or give its colour as `on` (read it with \
paint_at): wood of a like colour rusts too. The shape is read from the model's \
own surface, normal map and occlusion map. `worn` is the share of the selection now worn, `could` the share this kind can take. Good \
order: rust, chips, grime, dust, each once; the same call again only lays it thicker on much the same places. \
Edges are a texel or two wide at 512 px, so `chips` stays faint on soft or painted edges. It takes 5 to 30 seconds. On a part said to be `metal`, \
rust, grime and dust hide the metal where they lie; chips leave it. Border triangles get their own texels as in `paint`, and `clip` works as there. \
Refused, changing nothing: amount 0, no place that kind can lie on, no paint near `on`, and what paint refuses.")
            .changes().by_worker(),
        row("pick", "Paint", "What lies under one pixel of a view: triangle, point, normal, colour, selections",
            props(json!({"session": session(), "view": view_one(), "at": pixel(), "size": pic_size()}), &["session", "view", "at"]),
            "{triangle, point, normal, colour, piece, selections, depth_m} or {triangle: null}",
            json!({"session": "dog-1a2b3c", "view": "right", "at": [212, 148], "size": 512}), worker)
            .help("Reads the pixel `at` of the view as `look` draws it at rest at `size` (default 512): the triangle seen there, the \
point on it in metres, its face normal, the colour shown (nearest texel), its piece, the selections holding it, and how far it \
lies behind the nearest point of the model in that view (`depth_m`). Over the background: {triangle: null}. Use it to check \
your reading of a picture before a `select` with `pick`, `lasso` or `linked`. Refused: an unknown view, a pixel outside the \
picture.")
            .by_worker(),
        row("cut", "Mesh", "Cut a selection free (or along a plane) in place; split faces keep their UVs, caps take a painted texel",
            props(json!({"session": session(),
                "between": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 2, "description": "[selection, \"rest\"]"},
                "plane": {"type": "object", "properties": {"point": point(""), "normal": point("")}, "required": ["point", "normal"], "additionalProperties": false},
                "cap": {"type": "object", "properties": {"paint": {"anyOf": [one_of(&["darkest"], "the darkest texel near the cut"), colour()]}, "inside": t("boolean", "cap the inside (a mouth)")}, "additionalProperties": false},
                "gap": {"type": "number", "minimum": 0, "description": "metres between the two sides"}}), &["session"]),
            "{triangles_added, open_edges, caps, summary}", json!({"session": "dog-1a2b3c", "between": ["lower_jaw", "rest"], "cap": {"paint": "darkest", "inside": true}}), worker)
            .help("Two forms, never both. `between: [selection, \"rest\"]` (or two selections) cuts that selection free where it meets \
the rest; when the selection's where is `and: [box, plane]`, the triangles the plane crosses inside the box are split along the \
plane first, so the border is the plane, not the triangles' edges (this is how a lower jaw is cut along a lip line). `plane` \
alone cuts the WHOLE model in two along the plane (selections `above` and `below`): it cannot be limited to a part; for that \
use the selection form. Split triangles keep their texture; each opening is closed by a cap of new triangles painted one texel \
(`darkest` under the cut, or the texel nearest [r, g, b]); `inside` sinks the caps into their own side, as a mouth's palate \
and tongue. The caps are named <selection>_cap and <selection>_cap_rest. 0 open edges is expected. A cap takes a texel the \
texture already has; then `paint` it any colour (D49). Refused: both forms or neither, an unknown selection, two selections that \
do not touch, a gap over 5 cm, a colour the texture does not have.")
            .changes().by_worker(),
        // ---- shape edits that keep the paint (Slice 3, D41) ----
        row("transform", "Mesh", "Move, turn or scale a selection, with an optional soft falloff into its neighbours",
            props(json!({"session": session(), "select": t("string", "a selection"), "move": point("metres"),
                "rotate": point("degrees about x, then y, then z"), "scale": {"anyOf": [{"type": "number"}, point("per axis")], "description": "a number or [x, y, z]"},
                "pivot": point("where it turns and scales about (default: the middle of the selection's bounds)"),
                "falloff": {"type": "object", "properties": {"radius": {"type": "number", "minimum": 0, "description": "metres along the surface"},
                    "curve": one_of(&["smooth", "sharp", "linear"], "default smooth")}, "required": ["radius"], "additionalProperties": false}}), &["session", "select"]),
            "{spots_moved, spots_partly, corners_moved, pivot, largest_stretch, most_squash, turned_over, triangles, summary}",
            json!({"session": "hen-1a2b3c", "select": "comb", "scale": 1.3, "pivot": [0, 0.93, 0.37], "falloff": {"radius": 0.03, "curve": "smooth"}}), worker)
            .help("Moves every spot of the selection's triangles: scale, then turn (x, then y, then z, degrees, as keys turns a bone), \
then move, about `pivot`. The neighbours stay joined: their corners at the selection's border move with it, so their faces stretch. \
`falloff` moves the spots within `radius` metres of the selection (measured along the surface, so it never drags the other lip) \
part of the way: smooth, sharp (quick fade) or linear. The texture goes with the surface; nothing is added. The answer gives the \
largest stretch of an edge and how many triangles turned inside out (a fold: undo and use a falloff or a smaller turn); a \
negative scale mirrors the part and turns its faces back the right way. Refused: no move, rotate or scale; a scale of 0.")
            .changes().by_worker(),
        row("smooth", "Mesh", "Even out a selection: bumps, ledges and spikes settle into the surface round them",
            props(json!({"session": session(), "select": t("string", "a selection; its border stays where it is"),
                "amount": {"type": "number", "exclusiveMinimum": 0, "maximum": 1, "description": "how far to go, default 1 (all the way)"}}), &["session", "select"]),
            "{spots_moved, largest_move, faces_turned_past_90, largest_stretch, most_squash, triangles, summary}",
            json!({"session": "dog-1a2b3c", "select": "chest_ledge"}), worker)
            .help("Moves the spots inside the selection to the smoothest surface that meets its surroundings; the spots on the \
selection's border and on open edges stay, so nothing outside changes. Select a little wider than the fault, so the border lies on \
good surface. The triangles, the texture and the skin weights stay as they are. A sharp ledge's faces turn past 90 degrees as it \
opens out: `faces_turned_past_90` counts them, so look at the result. Refused: no spot inside the selection, a whole piece.")
            .changes().by_worker(),
        row("thicken", "Mesh", "Give a thin part depth along its normals (or one way), closing its rim",
            props(json!({"session": session(), "select": t("string", "a selection"), "depth": {"type": "number", "exclusiveMinimum": 0, "description": "metres"},
                "side": one_of(&["out", "in", "both"], "for an open sheet: grow out (default), in behind it, or half each way"),
                "direction": point("grow this way instead of along each spot's normal, e.g. [0, -1, 0] for down"),
                "paint": paint_new(&["neighbours", "darkest"], "the side faces: neighbours (default, the paint beside the edge they grow from), darkest, or [r, g, b]")}), &["session", "select", "depth"]),
            "{walls, back, sheet, rim, open_edges, triangles_added, triangles, pictures, summary}",
            json!({"session": "dog-1a2b3c", "select": "jaw_skin", "depth": 0.02, "direction": [0, -1, 0]}), worker)
            .help("Two cases, found by itself. A part of a closed surface (a jaw, a brim attached to a hat): its triangles move `depth` \
metres out along their normals (or along `direction`), and where it meets the rest new side faces close the gap (<select>_rim), \
so the model stays closed. An open sheet (every border edge open: a leaf, a lone flap): it becomes a solid, a turned copy behind \
it (<select>_back) and side faces round its rim. Select only the faces that should move: a jaw cut with cut has a tongue cap \
on top (<name>_cap) that should stay, so select {and: [{selection: lower_jaw}, {not: {selection: lower_jaw_cap}}]} and \
thicken that with direction [0, -1, 0]: the jaw grows down and its sides read from the side. Side faces take the paint beside \
the edge they grow from (`neighbours`), or one texel. On a skinned model the moved corners keep their weights. Refused: side \
in or both on a part of a closed surface (it would dent it: use extrude with a negative distance), a paint colour the texture \
does not have. New faces take a texel the texture already has; then `paint` them any colour (D49).")
            .changes().by_worker(),
        row("extrude", "Mesh", "Push a selection out (or in) with new side faces round it",
            props(json!({"session": session(), "select": t("string", "a selection"), "distance": t("number", "metres along each spot's normal; negative goes in"),
                "along": point("metres, one way for every spot"),
                "paint": paint_new(&["neighbours", "darkest"], "the side faces (default neighbours)")}), &["session", "select"]),
            "{walls, sides, open_edges, triangles_added, triangles, pictures, summary}",
            json!({"session": "hen-1a2b3c", "select": "tail_tip", "along": [0, 0.03, -0.04]}), worker)
            .help("Moves the selection's triangles by `distance` along their normals or by the vector `along` (give one), and joins \
its border to where its neighbours still are with side faces (<select>_sides). The moved faces keep their paint; the side faces \
take the paint beside the edge they grow from (`neighbours`) or one texel (darkest under the part, or the texel nearest \
[r, g, b]); then `paint` <select>_sides any colour (D49). Refused: both or neither of distance and along, a zero move, a colour \
the texture does not have.")
            .changes().by_worker(),
        row("inset", "Mesh", "Set a selection's border in by a distance, making a ring of faces (and push it in or out)",
            props(json!({"session": session(), "select": t("string", "a selection"), "by": {"type": "number", "exclusiveMinimum": 0, "description": "metres in from the border"},
                "depth": t("number", "metres along the normals for the inner part (negative: in), default 0")}), &["session", "select", "by"]),
            "{walls, ring, triangles_added, triangles, summary}", json!({"session": "dog-1a2b3c", "select": "eye", "by": 0.005, "depth": -0.004}), worker)
            .help("The selection's border spots move `by` metres in along the surface; a ring of faces (<select>_ring) joins the old \
border to the new. The paint stays where it was on the surface (the moved corners take the texture point under their new \
place). With `depth` the inner part also moves along its normals (an eye socket, a button). Refused: a selection with no border \
(closed all round).")
            .changes().by_worker(),
        row("delete", "Mesh", "Remove a selection's triangles; the summary's holes say what is left open",
            props(json!({"session": session(), "select": t("string", "a selection")}), &["session", "select"]),
            "{triangles_removed, open_edges, holes, selections_gone, triangles, summary}", json!({"session": "dog-1a2b3c", "select": "stray"}), worker)
            .help("Removes the triangles; their corners go too. The opening is left open (`holes`, numbered as the summary numbers them): \
close it with fill, or leave it when a whole piece was removed. Selections left with no triangles are dropped (named in \
`selections_gone`). Refused: the whole model.")
            .changes().by_worker(),
        row("add", "Mesh", "Add a new part: a box, cylinder, cone, sphere or tube, painted from the model's own texels",
            props(json!({"session": session(), "shape": one_of(&["box", "cyl", "cone", "sphere", "tube"], ""),
                "at": point("its middle, metres"), "size": {"anyOf": [{"type": "number", "exclusiveMinimum": 0}, point("width, height, depth")], "description": "metres: a number or [x, y, z] before turning"},
                "rot": point("degrees about x, then y, then z"), "paint": paint_new(&["surface", "darkest"], "surface (default: the paint of the model nearest `at`), darkest, or the texel nearest [r, g, b]"),
                "name": t("string", "the part's selection (default: the shape's name)"),
                "segments": {"type": "integer", "minimum": 3, "maximum": 64, "description": "round shapes: sides around (default 8)"},
                "inner": {"type": "number", "exclusiveMinimum": 0, "maximum": 1, "description": "tube: the hole's share of its width (default 0.6)"},
                "join": {"type": "boolean", "description": "make it one surface with the model (a union by the sculta fork): what is inside the model goes, the model's triangles it crosses are split and keep their paint (default false: a piece of its own)"}}), &["session", "shape", "at", "size"]),
            "{name, triangles_added, bounds, paint, pieces, weights, triangles, pictures, summary; with join also joined, split, triangles_removed, pieces_before, open_edges, across_seams}",
            json!({"session": "hen-1a2b3c", "shape": "cyl", "name": "hat_crown", "at": [0, 0.965, 0.29], "size": [0.085, 0.085, 0.08], "paint": [20, 20, 20], "segments": 12}), worker)
            .help("Makes a closed low-poly shape, its middle at `at`, `size` metres across (y is its height: a cylinder, cone or tube \
stands up the y axis before `rot` turns it), and names it as a selection (so transform, thicken and weights can use it). Without \
`join` it is a piece of its own pushed into the model (the summary's pieces goes up; that is a warn, not a failure). With `join` \
the sculta fork makes the part and the model one surface (a union): the part's faces inside the model and the model's inside the \
part go, the model's triangles along the seam are split and keep their paint and weights where they lie, every other triangle \
stays exactly as it was, and pieces does not go up; only the pieces of the model the part reaches are joined. Join before a cut: \
a union cannot work on the edge a cut leaves shared by four triangles, nor on a cut part lying in place (refused in sculta's \
words, nothing added). The selection names only the part's outside that shows. It takes \
one texel of the texture as it is: the model's paint nearest `at`, the darkest, or the texel nearest [r, g, b]; a colour the \
texture does not have within 90 is refused; then `paint` the part's selection any colour (D49). On a skinned model its corners \
take the weights of the nearest point of the model's surface (a hat follows the head). Refused: an unknown shape, a name already \
used, a colour the texture does not have; with join, a part wholly inside the model, one that touches no part of it, and no \
sculta fork built (bin/build-sculta, or the sculta binary in Settings).")
            .changes().by_worker(),
        row("subdivide", "Mesh", "Split a selection's triangles into smaller ones (finer to edit), shape and paint unchanged",
            props(json!({"session": session(), "select": t("string", "a selection"), "cuts": {"type": "integer", "minimum": 1, "maximum": 8, "description": "points added along each edge (default 1: each triangle becomes 4)"}}), &["session", "select"]),
            "{triangles_added, split, neighbours_split, open_edges, triangles, summary}", json!({"session": "dog-1a2b3c", "select": "lower_jaw", "cuts": 1}), worker)
            .help("Each triangle becomes (cuts + 1) squared, flat: the shape and the paint do not change, there are only more spots to \
move. The neighbours across a split edge are split to match, so no crack opens. Use it before a transform with a falloff on a \
coarse part, or before a cut that has to follow a curve.")
            .changes().by_worker(),
        row("weld", "Mesh", "Join spots closer than a distance into one",
            props(json!({"session": session(), "tol": {"type": "number", "exclusiveMinimum": 0, "description": "metres"}, "select": t("string", "only within a selection")}), &["session", "tol"]),
            "{spots_merged, triangles_dropped, widest_gap_closed, open_edges, open_edges_before, triangles, summary}", json!({"session": "dog-1a2b3c", "tol": 0.00002}), worker)
            .help("Spots within `tol` metres of each other become one at their middle; triangles that fold to nothing are dropped. \
It closes hairline cracks. A cut keeps its two sides 0.05 mm apart (5e-5 m) on purpose, so a weld at that tol or more joins a \
cut mouth shut again: the answer says when it may have. Refused: nothing within tol.")
            .changes().by_worker(),
        row("symmetrize", "Mesh", "Make one side a mirror of the other",
            props(json!({"session": session(), "axis": one_of(&["x", "y", "z"], "default x (left and right)"), "from": one_of(&["+", "-"], "the side kept and copied across (default +)"),
                "at": t("number", "the mirror plane's place on the axis, default 0")}), &["session"]),
            "{kept_side, triangles_removed, triangles_mirrored, corners_on_plane, open_edges, bones_mirrored, triangles, summary}",
            json!({"session": "hen-1a2b3c", "axis": "x", "from": "+"}), worker)
            .help("Cuts the model along the plane (the triangles it crosses are split exactly, keeping their paint), drops the other \
side and copies the kept side across, faces turned the right way. The copy shows the same texels (mirrored paint). Spots on the \
plane are put on it exactly, so the two halves join. On a skinned model the copy takes the mirror bone's weights (names with _l and \
_r, left and right). Selections hold both halves. Refused: a plane that does not cross the model.")
            .changes().by_worker(),
        row("fill", "Mesh", "Close an opening (a hole from the summary's holes)",
            props(json!({"session": session(), "hole": {"type": "integer", "minimum": 0, "description": "its number in the summary's holes"},
                "near": point("the hole nearest this point"), "all": t("boolean", "every hole"),
                "paint": paint_new(&["neighbours", "darkest"], "neighbours (default), darkest, or [r, g, b]"),
                "name": t("string", "the new faces' selection (default fill)")}), &["session"]),
            "{holes_filled, triangles_added, open_edges, selection, triangles, summary}", json!({"session": "dog-1a2b3c", "hole": 0}), worker)
            .help("Closes the opening with a fan of faces to its middle. The summary lists holes when open_edges is above 0: \
{hole, edges, centre, across}, the longest first. Give one of hole, near or all. `neighbours` paints each new face with the strip \
beside the edge it closes. New faces take a texel the texture already has; then `paint` the fill's selection any colour (D49). Refused: no holes, an unknown hole, more or less than one of hole, near and all.")
            .changes().by_worker(),
        row("reduce", "Mesh", "Fewer triangles, keeping the paint and the outline (a tool to choose, never forced)",
            props(json!({"session": session(), "to": {"type": "integer", "minimum": 4, "description": "the triangle count to reach"}, "select": t("string", "only inside a selection (its border stays)")}), &["session", "to"]),
            "{triangles_before, triangles, reached, outline_change_m: {largest, mean}, open_edges, triangles, summary}", json!({"session": "dog-1a2b3c", "to": 1000}), worker)
            .help("Folds spots into their neighbours, the ones that change the shape least first (quadric error), until `to`. A spot \
is only folded where no paint smears across a texture seam, no face turns over and open edges stay. It stops early when no fold \
keeps those (`reached` false says why). `outline_change_m` says how far the surface moved. There is no triangle limit on an edit: \
reduce is only for when fewer triangles look as good.")
            .changes().by_worker(),
        row("rig_auto", "Rig", "A skeleton for the model's kind (four-legged animals in Slice 1)",
            props(json!({"session": session(), "kind": one_of(&["animal", "character", "vehicle", "building", "plant", "prop"], "default: the asset's kind (the summary's kind)")}), &["session"]),
            "{joints: [{name, parent, head, tail}], summary}", json!({"session": "dog-1a2b3c"}), worker)
            .help("Fits a skeleton by the model's shape: for an animal, a spine, neck, head, a jaw when the head has a mouth, four legs \
and a tail. The kind is the summary's (`kind`, and `kind_from` says where it came from: the setting, the guess kept with the \
height, or the asset's own words); pass `kind` to say otherwise. Only animal is built in Slice 1; other kinds are refused by \
name. Check where the jaw bone's head sits in the answer's joints (head and tail in metres; it should be the back of the mouth, \
the hinge) and move it with bone_set; look colour_by bone shows the parts once skin_auto has weighted the corners.")
            .changes().by_worker(),
        row("bone_add", "Rig", "Add a bone",
            props(json!({"session": session(), "name": t("string", ""), "parent": t("string", "a bone, or none for a root"), "head": point("metres"), "tail": point("metres")}), &["session", "name", "head", "tail"]),
            "the bone, summary", json!({"session": "dog-1a2b3c", "name": "jaw", "parent": "head", "head": [0, 0.47, 0.42], "tail": [0, 0.44, 0.52]}), worker).changes().by_worker(),
        row("bone_set", "Rig", "Move or re-parent a bone",
            props(json!({"session": session(), "name": t("string", ""), "parent": t("string", ""), "head": point("metres"), "tail": point("metres")}), &["session", "name"]),
            "the bone, summary", json!({"session": "dog-1a2b3c", "name": "jaw", "head": [0, 0.465, 0.42]}), worker).changes().by_worker(),
        row("skin_auto", "Rig", "Weight every corner to the skeleton", props(json!({"session": session()}), &["session"]),
            "{corners_weighted, largest_jump, leg_tops: {used, why}, thin: {turned, split}, summary}", json!({"session": "dog-1a2b3c"}), worker)
            .help("Weights each corner by nearness to the bones. On a four-legged animal from rig_auto the skin round the tops of the legs is then \
made over muscle, for its own walk, trot and bigger moves (gallop, jump, eat...), which takes two or three minutes; `leg_tops` says whether it was, and why not. Long thin triangles \
of its body are turned or split first (`thin` counts them), so the triangle count may rise a little. It sets every corner \
again, so do it before weights. Near a mouth that leaves partial jaw weight on the upper muzzle, the \
throat and the palate (the inside cap): look colour_by weight:jaw (acid yellow is 1, red partial, blue none) and fix it with \
weights, as the \"rig a four-legged animal\" recipe does.")
            .changes().by_worker(),
        row("weights", "Rig", "Set a bone's weight on a selection",
            props(json!({"session": session(), "bone": t("string", ""), "select": t("string", "a selection"),
                "value": {"type": "number", "minimum": 0, "maximum": 1}, "blend": {"type": "number", "minimum": 0, "description": "metres to blend over at the edge"}}), &["session", "bone", "select", "value"]),
            "{spots_set, corners_changed, across_cut, largest_jump, summary}", json!({"session": "dog-1a2b3c", "bone": "jaw", "select": "lower_jaw", "value": 1}), worker)
            .help("Gives every spot of the selection this weight for the bone; the rest of each spot's weight goes to its other bones in \
proportion. `spots_set` counts the spots given the weight; `corners_changed` counts the corners whose weights are now \
different (0 when they already had it). `blend` fades the weight out over that many metres along the surface (never across a \
cut); leave it 0 for a part that moves whole, as a jaw. `across_cut` names caps on the other side of a cut that still follow \
the bone: give them their own side's bone (value 1 for head on lower_jaw_cap_rest).")
            .changes().by_worker(),
        row("inside_make", "Rig", "Put parts inside the skin (what shows when a game opens the model up), on its own bones",
            props(json!({"session": session(), "maker": one_of(&["anatomy"], "what makes them; anatomy (default): the muscle, tendon and bone of a four-legged animal")}), &["session"]),
            "{parts, regions, materials, triangles, maker, left_out, slimmed, shows, eyes, fitted_to, moments, bones_that_give, summary}", json!({"session": "dog-1a2b3c"}), worker)
            .help("anatomy is for a four-legged animal from rig_auto with skin_auto done, and takes two or three minutes with the walk and the trot alone, four to seven with every ready-made move (up to ten \
for a skin of 4,000 triangles or a busy Mac). It fits about 120 to 150 closed parts, fewer the more big moves there are (a deep fold leaves no room), under this animal's own skin in the session's clips and its own walk and trot (`fitted_to`), so make \
the clips first and make the parts again after adding one: in a clip they were not fitted to, a part may come through the skin. `left_out` names \
each part that had no room, and why; `shows` each that stays though a little of it comes through in some moment, and how far \
(a share of the body's length); `eyes` says if the skull was set by the painted eyes. Look at the result. The parts are kept beside the skin, never in it: every other command works on the skin \
alone, and the skin's own files stay the same. Made again, they replace the ones there. `summary.inside` says what there is, and \
`out_of_date` when the joints, the skin weights or the skin's shape changed since: then make them again (or undo); look, present and \
edit_save will not show or keep them until you do. See them with look's show (inside, half, cut) or in present. edit_save leaves them out \
unless inside is true.")
            .changes().by_worker(),
        row("inside_remove", "Rig", "Take the inside parts out: all, or one region's",
            props(json!({"session": session(), "region": t("string", "one of summary.inside.regions (front_l_lower, head ...); left out: all of them")}), &["session"]),
            "{removed, left, summary}", json!({"session": "dog-1a2b3c", "region": "tail"}), worker).changes().by_worker(),
        row("stiff", "Rig", "Cut a model into solid parts that turn on its bones' joints and do not bend: robots, golems, machines",
            props(json!({"session": session(),
                "joints": {"type": "array", "minItems": 1, "description": "the bones a part begins at; left out: every bone but the body's. A bone's name, or {bone, at, normal, swing, ball}",
                    "items": {"anyOf": [t("string", "a bone"), props(json!({"bone": t("string", ""), "at": point("the middle of the limb there, when the bone's head is not"),
                        "normal": point("the way the limb runs there, when its bone does not run along it (a foot)"),
                        "swing": {"type": "number", "minimum": 0, "maximum": 120}, "ball": {"type": "number", "minimum": 0.3, "maximum": 1.2}}), &["bone"])]}},
                "swing": {"type": "number", "minimum": 0, "maximum": 120, "description": "degrees each joint turns any way before its two ends touch (default 5). It turns further, the ends sinking into each other out of sight; more swing cuts the ends to longer cones and thins a short limb"},
                "ball": {"type": "number", "minimum": 0.3, "maximum": 1.2, "description": "the joint's ball against its usual size (default 1)"}}), &["session"]),
            "{parts, joints: [{bone, turns_on, at, moved, width, ends}], left_out, density, free_after, pictures, summary}", json!({"session": "golem-1a2b3c", "swing": 20}), worker)
            .help("Place the bones first (bone_add): each bone's head at its joint, its tail at the far end of its part, so that it runs the way the part does. One bone \
for the body. Do not use skin_auto. Each joint is cut where the limb is thinnest within an eighth of the bone from the head, both ends are closed, a ball fills the \
joint, and the bone's head is moved to the middle of the cut (`moved`, metres). The new faces get texels of their own, copied from the part's own skin, all four maps. Every part hangs on one bone at full \
weight and is a selection named after it. With `joints` left out, a place that cannot be cut is in `left_out` with why, and stays with the part above; a joint you name is refused instead. \
Then joint_sweep, for how far each joint may turn; then clip and keys, or walk. Not for what bends: an animal wants rig_auto and skin_auto.")
            .changes().by_worker(),
        row("joint_sweep", "Rig", "Turn every joint of a stiff model through its travel: where parts hit or a gap opens, and the usable range",
            props(json!({"session": session(), "joints": {"type": "array", "minItems": 1, "items": t("string", ""), "description": "these bones only (default all)"},
                "most": {"type": "number", "minimum": 5, "maximum": 120, "description": "degrees each way (default 120)"}}), &["session"]),
            "{joints: [{joint, width, crack_at_rest, rx+: {clear, usable, stops, sinks, opens}, rx-, ry+, ...}], step, most, touch_m, note}", json!({"session": "golem-1a2b3c"}), worker)
            .help("One joint and one axis at a time from standing, 5 degrees a step. `clear`: nothing touches. `usable`: the joint's two ends sink into each other by no more than a quarter \
of its width and no other part is touched. `stops`: what ends it. `sinks` and `opens`: metres, the most within usable. Keep a clip's keys inside usable, and check the clip itself with check_motion, whose \
`parts` row looks at all parts in every pose.").by_worker(),
        row("clip", "Animate", "Add a clip (the clips already there are kept)",
            props(json!({"session": session(), "name": t("string", ""), "seconds": {"type": "number", "exclusiveMinimum": 0, "maximum": 600},
                "fps": {"type": "integer", "minimum": 1, "maximum": 120, "description": "default 30"}, "loop": t("boolean", "")}), &["session", "name", "seconds"]),
            "the clip, summary", json!({"session": "dog-1a2b3c", "name": "Bark", "seconds": 1.6, "loop": true}), worker).changes().by_worker(),
        row("keys", "Animate", "Key one channel of one bone in a clip",
            props(json!({"session": session(), "clip": t("string", ""), "bone": t("string", ""), "channel": one_of(&CHANNELS_KEYED, "rotations in degrees, moves in metres"),
                "keys": {"type": "array", "minItems": 1, "items": {"type": "array", "minItems": 2, "maxItems": 3,
                    "prefixItems": [{"type": "number", "minimum": 0, "description": "seconds"}, {"type": "number"}, one_of(&EASES, "into this key (default linear)")]},
                    "description": "[[time, value, ease]]"}}), &["session", "clip", "bone", "channel", "keys"]),
            "the keys, summary", json!({"session": "dog-1a2b3c", "clip": "Bark", "bone": "jaw", "channel": "rx", "keys": [[0.33, 0, "in"], [0.39, 30, "back"], [0.65, 0, "out"]]}), worker)
            .changes().by_worker(),
        row("walk", "Animate", "Make a walk for a four-legged animal, or a slow heavy one for a two-legged figure, from its own legs and real size",
            props(json!({"session": session(), "name": t("string", "the clip's name (default Walk)"),
                "back_bend": {"type": "number", "minimum": 0, "maximum": 15, "description": "degrees the back bends each step; default 7 for an animal with paws, 3 for one with hooves"}}), &["session"]),
            "{clip, speed_at_real_height_m_per_s, stride_m, period_s, back_bend_degrees, max_reach, notes, plan, summary}", json!({"session": "dog-1a2b3c"}), worker)
            .help("Needs rig_auto and skin_auto first; or, for two legs, the bones thigh_l, shin_l and foot_l (and _r), each hung from the one before and both thighs from one \
body bone, with stiff or skin_auto done (upper_arm_, forearm_ and head swing too when there; no back_bend). Adds a looping clip that walks in place; made again, it replaces the clip of that \
name. Both sides step alike, half a cycle apart. `speed_m_per_s` is how fast the game must move the model for the feet to stay \
still on the ground; it is saved in the file with the clip. The step's timing comes from the asset's real height. Then: frames \
to see it, check_motion to check it (read `notes` first: it names a paw or a stride that did not fit), keys to change one bone (a channel keyed by hand replaces the walk's own). For a faster gait: trot, then make_move run, whose help says how a game goes from one to the next.")
            .changes().by_worker(),
        row("trot", "Animate", "Make a trot for a four-legged animal from its own legs and real size: diagonal pairs, with a moment in the air",
            props(json!({"session": session(), "name": t("string", "the clip's name (default Jog)")}), &["session"]),
            "{clip, speed_at_real_height_m_per_s, stride_m, stride_cut, period_s, rise_share_of_hip, max_reach, notes, plan, summary}", json!({"session": "dog-1a2b3c"}), worker)
            .help("Needs rig_auto and skin_auto first. Only for four legs: a figure on two is refused. Adds a looping clip that trots in place, beside the walk; made again, it \
replaces the clip of that name. A front foot and the hind foot across from it land and leave together, and twice a cycle no foot is down. `clip.speed_m_per_s` is how fast \
the game must move the model, in the file's own metres, for the feet to stay still on the ground; it is saved in the file with the clip. `speed_at_real_height_m_per_s` is the same \
for a model shown at its real height, as the exports for the engines are. Bounce and timing come from the asset's real height, so a small animal trots quicker. skin_auto makes the skin for this trot \
too: a skin made by an older Pipeline was made for another, so run skin_auto again on one. Walk and trot both start as the left hind foot lands: in a game play them at the same \
share of the cycle and fade from one to the other, never start the second afresh. When to change, and the gallop: make_move. Then: frames to see it, check_motion to check it (`in_air`, `pairs` and `landing` say whether it is a trot; \
read `notes` first: it names a paw or a stride that did not fit), keys to change one bone.")
            .changes().by_worker(),
        row("make_move", "Animate", "Give a four-legged animal a ready-made move: run, jump, attack, a second attack, hurt, death, idle or eat",
            props(json!({"session": session(), "move": one_of(&MOVES, "run is a gallop; attack a lunge with paws and a headbutt with hooves; attack_2 a kick, which paws have not; hurt a flinch"),
                "name": t("string", "the clip's name (default the move's, as Run)")}), &["session", "move"]),
            "{clip, speed_at_real_height_m_per_s, change_up_at_real_height_m_per_s, change_down_at_real_height_m_per_s, notes, moves, plan, summary}", json!({"session": "dog-1a2b3c", "move": "run"}), worker)
            .help("Needs rig_auto and skin_auto first, and four legs. One call makes one clip; made again, it replaces the clip of that name. `moves` in the answer lists what this animal has. \
Every animal has the same names, what a game asks for and not how this animal does it: keep to them, and name a clip of your own so too. run, idle and eat loop. jump, attack, attack_2, hurt and death play once. A jump starts and ends on the gallop's first moment and goes on at its speed, so play it in the gallop's place as the gallop's loop comes round. \
attack, attack_2 and hurt start and end standing, as idle starts. With hooves attack is a headbutt and attack_2 a kick; with paws attack is a lunge, a snap forward with the mouth hardly open, as most models' mouths are one closed skin: a real bite \
needs a mouth cut into the mesh and jaw keys of your own. After a death hold its last moment. \
From walk to trot to gallop in a game: each clip says in its extras (and here in `clip`) the speed it is made for, `speed_m_per_s`, the speed from which the next faster gait plays, `change_up_m_per_s`, and the \
speed below which the next slower one does, `change_down_m_per_s`, 10% lower so that it does not flicker between two. They are in the file's own metres; the exports write them for the exported height, in the \
clips of their manifest.json. Play each gait at the model's speed over its `speed_m_per_s`, so that the feet do not slide. Walk and trot start as the left hind foot lands and the gallop does not: its extras say when \
that foot lands, `left_hind_lands_s`. To go over, fade while both play, the gallop started at that time plus the share of the trot's cycle already played (round the loop), never afresh. The walk becomes a \
trot at 0.35 on the Froude scale (speed squared over 9.81 times hip height) for all; the trot becomes a gallop at 1.1 with hooves and 0.55 with paws, so a dog runs sooner for its size: on three test \
animals, dog 1.2 then 1.5 m/s, pig 1.4 then 2.5, horse 2.1 then 3.75. \
skin_auto fits the skin to these moves too, but lightly, the walk and the trot first, and the jump and death still bend it the most: look at frames, and read `triangles` in check_motion. Above 2,500 triangles it fits \
the walk and the trot only (`leg_tops.without_moves` says so), and a skin made by an older Pipeline knew no moves: run skin_auto again. `notes` says what does not suit this animal, as a joint folded further than a leg should on short legs. Then: frames to see it, check_motion to check it \
by what that move is allowed to do.")
            .changes().by_worker(),
        row("frames", "Animate", "One sheet of the posed, textured model through a clip",
            props(json!({"session": session(), "clip": t("string", ""), "count": {"type": "integer", "minimum": 1, "maximum": 64, "description": "default 8"},
                "view": {"anyOf": [one_of(&VIEWS, "")]}}), &["session", "clip"]),
            "{pictures}", json!({"session": "dog-1a2b3c", "clip": "Bark", "count": 8, "view": "right"}), worker).by_worker(),
        row("check_motion", "Animate", "Tearing, stretch, single triangles gone flat or wide, foot slide, a trot's beat, what a ready-made move is held to, loop ends (that they meet, and at one speed) and joint ranges, each ok, warn or fail",
            props(json!({"session": session(), "clip": t("string", "")}), &["session", "clip"]),
            "{rows: [{check, value, status, text}]}", json!({"session": "dog-1a2b3c", "clip": "Bark"}), worker)
            .help("A clip made by walk, trot or make_move is held to what it is. A gallop has a moment with no foot down; a jump leaves the ground in one go. A death may lie down, does not loop, and must end \
lying still. jump, attack, attack_2 and hurt need not loop, but end as they start (`ends`). `starts_from` says how far a move played once starts from the clip it plays out of: the gallop for a jump, the idle for \
the others. warn is something to look at, fail something that is wrong.").by_worker(),
    ]
}

// ---- argument checks ----

fn type_ok(ty: &str, v: &Value) -> bool {
    match ty {
        "string" => v.is_string(),
        "number" => v.is_number(),
        "integer" => v.is_i64() || v.is_u64() || v.as_f64().is_some_and(|f| f.fract() == 0.0),
        "boolean" => v.is_boolean(),
        "object" => v.is_object(),
        "array" => v.is_array(),
        "null" => v.is_null(),
        _ => true,
    }
}

fn strings(v: &Value) -> Vec<String> {
    v.as_array()
        .map(|a| {
            a.iter()
                .map(|x| {
                    x.as_str()
                        .map(str::to_string)
                        .unwrap_or_else(|| x.to_string())
                })
                .collect()
        })
        .unwrap_or_default()
}

/// Check `v` against `schema` (the subset the table uses). `at` names the value in the refusal.
pub fn check(schema: &Value, v: &Value, at: &str) -> Result<(), Refusal> {
    // a where inside a where (`and`, `or`, `not`): checked as the whole form again
    if schema["$where"] == true {
        return check(&where_(), v, at);
    }
    if let Some(any) = schema["anyOf"].as_array() {
        if any.iter().any(|s| check(s, v, at).is_ok()) {
            return Ok(());
        }
        let valid: Vec<String> = any.iter().flat_map(|s| strings(&s["enum"])).collect();
        return Err(Refusal::with(
            format!("{at}: {v} is not one of the accepted forms"),
            valid,
        ));
    }
    if let Some(ty) = schema.get("type") {
        let types: Vec<&str> = match ty {
            Value::String(s) => vec![s.as_str()],
            Value::Array(a) => a.iter().filter_map(Value::as_str).collect(),
            _ => vec![],
        };
        if !types.is_empty() && !types.iter().any(|t| type_ok(t, v)) {
            return Err(Refusal::new(format!(
                "{at} must be {} (got {v})",
                types.join(" or ")
            )));
        }
    }
    if let Some(e) = schema.get("enum")
        && !e.as_array().is_some_and(|a| a.contains(v))
    {
        let shown = v
            .as_str()
            .map(str::to_string)
            .unwrap_or_else(|| v.to_string());
        return Err(Refusal::with(
            format!("{at}: no such value \"{shown}\""),
            strings(e),
        ));
    }
    if let Some(x) = v.as_f64() {
        if schema["minimum"].as_f64().is_some_and(|m| x < m) {
            return Err(Refusal::new(format!(
                "{at} must be at least {}",
                schema["minimum"]
            )));
        }
        if schema["maximum"].as_f64().is_some_and(|m| x > m) {
            return Err(Refusal::new(format!(
                "{at} must be at most {}",
                schema["maximum"]
            )));
        }
        if schema["exclusiveMinimum"].as_f64().is_some_and(|m| x <= m) {
            return Err(Refusal::new(format!(
                "{at} must be more than {}",
                schema["exclusiveMinimum"]
            )));
        }
    }
    if let (Some(p), Some(text)) = (schema["pattern"].as_str(), v.as_str()) {
        // the table's patterns are only `^(a|b|c:.+)$`: alternatives, each a word or a prefix with ":.+"
        let inner = p.trim_start_matches("^(").trim_end_matches(")$");
        let ok = inner.split('|').any(|alt| match alt.strip_suffix(".+") {
            Some(prefix) => text.len() > prefix.len() && text.starts_with(prefix),
            None => text == alt,
        });
        if !ok {
            return Err(Refusal::with(
                format!("{at}: no such value \"{text}\""),
                inner
                    .split('|')
                    .map(|a| a.replace(".+", "<name>"))
                    .collect(),
            ));
        }
    }
    if let Some(a) = v.as_array() {
        if schema["minItems"]
            .as_u64()
            .is_some_and(|m| (a.len() as u64) < m)
        {
            return Err(Refusal::new(format!(
                "{at} needs at least {} items",
                schema["minItems"]
            )));
        }
        if schema["maxItems"]
            .as_u64()
            .is_some_and(|m| (a.len() as u64) > m)
        {
            return Err(Refusal::new(format!(
                "{at} takes at most {} items",
                schema["maxItems"]
            )));
        }
        let prefix = schema["prefixItems"].as_array();
        for (i, x) in a.iter().enumerate() {
            let s = prefix
                .and_then(|p| p.get(i))
                .or_else(|| schema.get("items"));
            if let Some(s) = s {
                check(s, x, &format!("{at}[{i}]"))?;
            }
        }
    }
    if let Some(o) = v.as_object() {
        let known = schema["properties"].as_object();
        let names = || {
            known
                .map(|k| k.keys().cloned().collect::<Vec<_>>())
                .unwrap_or_default()
        };
        for r in strings(&schema["required"]) {
            if o.get(&r).is_none_or(Value::is_null) {
                return Err(Refusal::with(
                    format!("{at}{}{r} is needed", if at.is_empty() { "" } else { "." }),
                    vec![r],
                ));
            }
        }
        let present = o.iter().filter(|(_, x)| !x.is_null()).count() as u64;
        if schema["minProperties"]
            .as_u64()
            .is_some_and(|m| present < m)
            || schema["maxProperties"]
                .as_u64()
                .is_some_and(|m| present > m)
        {
            return Err(Refusal::with(
                format!("{at} takes exactly one of these"),
                names(),
            ));
        }
        for (k, x) in o {
            match known.and_then(|p| p.get(k)) {
                Some(s) if !x.is_null() => check(
                    s,
                    x,
                    &if at.is_empty() {
                        k.clone()
                    } else {
                        format!("{at}.{k}")
                    },
                )?,
                Some(_) => {}
                None if schema["additionalProperties"] == false => {
                    let whose = if at.is_empty() {
                        String::new()
                    } else {
                        format!(" in {at}")
                    };
                    return Err(Refusal::with(
                        format!("unknown argument \"{k}\"{whose}"),
                        names(),
                    ));
                }
                None => {}
            }
        }
    }
    Ok(())
}

/// Run a command from the table, as the HTTP listeners do: checked against where it is served and its schema first.
pub fn dispatch(name: &str, args: &Value, svc: &Service, ctx: &Ctx) -> Result<Value, Refusal> {
    let Some(c) = find(name) else {
        return Err(Refusal::with(
            format!("no such command: {name}; GET /api lists them"),
            table()
                .iter()
                .filter(|c| c.refused_on(ctx).is_none())
                .map(|c| c.name.to_string())
                .collect(),
        ));
    };
    if let Some(why) = c.refused_on(ctx) {
        return Err(Refusal::new(why));
    }
    run(c, args, svc, ctx)
}

fn run(c: &Command, args: &Value, svc: &Service, ctx: &Ctx) -> Result<Value, Refusal> {
    if !args.is_object() {
        return Err(Refusal::new(format!(
            "{} takes one JSON object of arguments",
            c.name
        )));
    }
    check(&c.args, args, "")?;
    (c.run)(svc, c.name, args, ctx)
}

/// A command from the window's own `invoke`, the person's own ones too. Never reached over HTTP.
pub fn invoke(name: &str, args: &Value, svc: &Service, ctx: &Ctx) -> crate::Result<Value> {
    let c = find(name).ok_or_else(|| format!("no such command: {name}"))?;
    run(c, args, svc, ctx).map_err(|r| r.error)
}

/// Recipes: the order of calls for common asks, as data. They teach the order, not any one model's numbers.
pub fn recipes() -> Value {
    json!([
        {"ask": "open a mouth", "calls": [
            {"name": "edit_open", "why": "a session on the finished version"},
            {"name": "look", "args": {"views": ["front", "right", "top"], "ticks": true}, "why": "see the head with a ruler; compare with the drawing (GET /api/file?rel=<version>/concept/...)"},
            {"name": "slice", "args": {"axis": "y", "bins": 40, "within": "a box around the muzzle"}, "why": "a band with few triangles or a gap is where the lips meet"},
            {"name": "paint_at", "args": {"box": "the muzzle's front"}, "why": "painted lips are the darkest line there"},
            {"name": "look", "args": {"views": ["right", "front"], "wire": true, "sheet": true}, "why": "where the triangles run near the lips: a coarse mesh only cuts cleanly along a plane"},
            {"name": "checkpoint", "args": {"tag": "before-cut"}},
            {"name": "select", "args": {"name": "lower_jaw", "where": {"and": [{"box": "around the muzzle, below the nose"}, {"plane": {"point": "on the lip line", "normal": [0, 1, 0], "side": "below"}}]}}, "why": "the plane, inside the box, is where the cut will run (a bare plane cut would cut the whole model); start the box in front of the throat, or the cap shows under the chin"},
            {"name": "look", "args": {"highlight": "lower_jaw"}, "why": "check the selection before cutting"},
            {"name": "cut", "args": {"between": ["lower_jaw", "rest"], "cap": {"paint": "darkest", "inside": true}}, "why": "free it along the plane; 0 open edges expected; caps lower_jaw_cap (tongue) and lower_jaw_cap_rest (palate)"},
            {"name": "checkpoint", "args": {"tag": "cut"}}
        ]},
        {"ask": "find a hinge", "calls": [
            {"name": "measure", "args": {"what": "bounds"}},
            {"name": "slice", "args": {"axis": "z", "bins": 40}, "why": "a narrow band between two parts is where one turns on the other"},
            {"name": "look", "args": {"views": ["left"], "ticks": true}}
        ]},
        {"ask": "rig a four-legged animal", "calls": [
            {"name": "rig_auto", "why": "uses the summary's kind; pass kind \"animal\" when the summary says otherwise. Its joints give each bone's head and tail: the jaw's head should sit at the back of the mouth, the hinge"},
            {"name": "bone_set", "args": {"name": "jaw", "head": "the hinge", "tail": "the chin"}, "why": "when it does not"},
            {"name": "bone_add", "args": {"name": "jaw", "parent": "head"}, "why": "only when the auto rig gave no jaw"},
            {"name": "skin_auto", "why": "weights every corner; a colour_by bone look needs it"},
            {"name": "look", "args": {"colour_by": "bone", "views": ["right"]}, "why": "each part in its bone's colour: the jaw's colour should stop at the lip line"},
            {"name": "weights", "args": {"bone": "jaw", "select": "lower_jaw", "value": 1}, "why": "the jaw moves whole: no blend"},
            {"name": "weights", "args": {"bone": "jaw", "select": "lower_jaw_cap", "value": 1}, "why": "the tongue cap goes with the jaw"},
            {"name": "weights", "args": {"bone": "head", "select": "lower_jaw_cap_rest", "value": 1}, "why": "the palate stays with the head (the answer's across_cut names it)"},
            {"name": "look", "args": {"colour_by": "weight:jaw", "views": ["right", "front"], "sheet": true}, "why": "red on the upper muzzle or the throat is partial jaw weight that will stretch"},
            {"name": "select", "args": {"name": "head_not_jaw", "where": {"and": [{"box": "the head"}, {"not": {"selection": "lower_jaw"}}, {"not": {"selection": "lower_jaw_cap"}}]}}},
            {"name": "weights", "args": {"bone": "jaw", "select": "head_not_jaw", "value": 0}, "why": "nothing but the jaw follows the jaw"}
        ]},
        {"ask": "make an animal walk and trot", "calls": [
            {"name": "rig_auto"}, {"name": "skin_auto"},
            {"name": "walk", "why": "one call: the steps are sized to this animal's legs and its real height"},
            {"name": "frames", "args": {"clip": "Walk", "count": 8, "view": "right"}},
            {"name": "check_motion", "args": {"clip": "Walk"}, "why": "stretch names the bone where the skin pulls most"},
            {"name": "trot", "why": "the faster gait, one call too: a second clip beside the walk. Leave out whichever was not asked for"},
            {"name": "frames", "args": {"clip": "Jog", "count": 12, "view": "right"}},
            {"name": "check_motion", "args": {"clip": "Jog"}, "why": "in_air, pairs and landing: that it is a trot; the skin is pulled further than in the walk, so look where triangles says"}
        ]},
        {"ask": "make an animal run, jump, attack, be hurt, die, stand or eat", "calls": [
            {"name": "rig_auto"}, {"name": "skin_auto"},
            {"name": "make_move", "args": {"move": "run"}, "why": "one call a move; the answer's moves lists what this animal has: attack_2 only with hooves"},
            {"name": "make_move", "args": {"move": "jump"}, "why": "runs out of the gallop and back into it"},
            {"name": "make_move", "args": {"move": "idle"}, "why": "the attacks, the hurt and the death start as it does"},
            {"name": "frames", "args": {"clip": "Run", "count": 12, "view": "right"}},
            {"name": "check_motion", "args": {"clip": "Jump"}, "why": "it is allowed what a jump does; the skin bends further than in a walk, so look where triangles says"}
        ]},
        {"ask": "rig a robot or a golem (solid parts, no bending)", "calls": [
            {"name": "look", "args": {"views": ["front", "right"], "ticks": true, "sheet": true}, "why": "where each joint is, in the model's own metres"},
            {"name": "bone_add", "args": {"name": "torso", "head": "between the hips", "tail": "the base of the neck"}, "why": "one bone for the body; then head, upper_arm_l, forearm_l, hand_l, thigh_l, shin_l, foot_l (and _r), each with its head at its joint, in the middle of the limb, and its tail where the part ends"},
            {"name": "stiff", "why": "cuts, closes and hangs every part; read left_out and moved, and look at the picture"},
            {"name": "joint_sweep", "why": "how far each joint may turn"},
            {"name": "walk", "why": "on two legs named as above; else clip and keys"},
            {"name": "check_motion", "args": {"clip": "Walk"}, "why": "the parts row: which parts go into each other"}
        ]},
        {"ask": "add a clip", "calls": [
            {"name": "clip", "args": {"name": "Bark", "seconds": 1.6, "loop": true}},
            {"name": "keys", "args": {"clip": "Bark", "bone": "jaw", "channel": "rx", "keys": [[0, 0, "linear"], [0.4, 25, "back"], [0.7, 0, "out"]]}},
            {"name": "frames", "args": {"clip": "Bark", "count": 8, "view": "right"}},
            {"name": "check_motion", "args": {"clip": "Bark"}}
        ]},
        {"ask": "give a part depth", "calls": [
            {"name": "look", "args": {"views": ["right", "front"], "wire": true, "sheet": true, "ticks": true}, "why": "how thin it is, and where its triangles run"},
            {"name": "select", "args": {"name": "jaw_under", "where": {"and": [{"selection": "lower_jaw"}, {"not": {"selection": "lower_jaw_cap"}}, {"not": {"next_to": "lower_jaw_cap"}}]}}, "why": "a cut jaw's skin without its tongue cap and without its rim along the cut (next_to the cap): the lip stays where it meets the muzzle"},
            {"name": "checkpoint", "args": {"tag": "before-depth"}},
            {"name": "transform", "args": {"select": "jaw_under", "move": [0, -0.01, 0]}, "why": "move it, no walls: the rim's triangles lean from the still lip down to it, so the closed mouth shows no ledge. A fold is refused naming a falloff radius that works"},
            {"name": "look", "args": {"views": ["right", "three_quarter", "front"], "sheet": true}, "why": "closed: no step or pale strip along the lip; with a clip, an open frame too (clip, time): a solid jaw, not a plate"},
            {"name": "thicken", "args": {"select": "a part that is not a cut jaw (an ear, a sheet)", "depth": "a few cm"}, "why": "grows walls where the part meets the rest; on a cut jaw's lip those walls show as a ledge when the mouth is closed, so move the jaw instead"},
            {"name": "rollback", "args": {"tag": "before-depth"}, "why": "only when it looks wrong: try another depth or direction"}
        ]},
        {"ask": "add a part (hat, horn, collar)", "calls": [
            {"name": "look", "args": {"views": ["right", "front"], "ticks": true, "sheet": true}, "why": "where the part goes, in the model's own metres"},
            {"name": "paint_at", "args": {"box": "a part of the model with the colour wanted"}, "why": "added parts take a texel the texture already has: find one near the colour wanted, then `paint` the part any colour"},
            {"name": "add", "args": {"shape": "cyl", "name": "hat_brim", "at": "on top of the head, sunk in a little", "size": "[wide, thin, wide]", "paint": "[r, g, b]", "join": true}, "why": "a hat is a flat cylinder (brim) and a taller one (crown); a horn is a cone turned with rot; a collar is a tube round the neck. join makes it one surface with the model (no seam, no extra piece); join before any cut"},
            {"name": "add", "args": {"shape": "cyl", "name": "hat_crown", "at": "on the brim", "size": "[narrower, tall, narrower]", "paint": "[r, g, b]", "join": true}},
            {"name": "look", "args": {"views": ["right", "front", "three_quarter"], "highlight": "hat_crown", "sheet": true}, "why": "it sits on the head, not floating or sunk"},
            {"name": "undo", "args": {}, "why": "a joined part is placed by adding it again: undo, then add with a better at, size or rot (without join, transform moves it instead)"},
            {"name": "weights", "args": {"bone": "head", "select": "hat_crown", "value": 1}, "why": "on a rigged model only, when it should follow one bone exactly (it already takes the weights of the surface nearest it)"}
        ]},
        {"ask": "change a part's colour", "calls": [
            {"name": "look", "args": {"views": ["front", "right", "three_quarter"], "sheet": true}, "why": "see the part"},
            {"name": "paint_at", "args": {"box": "around the part"}, "why": "its colour now"},
            {"name": "select", "args": {"name": "legs", "where": "by paint with a box: {and: [{paint: {colour}}, {box}]}; or {linked: {from: {pick: {view, at}}}} from one point on a look picture; or {lasso: {view, points}}"}, "why": "check the select picture; fix the edges with next_to and not"},
            {"name": "checkpoint", "args": {"tag": "before-paint"}},
            {"name": "recolour", "args": {"select": "legs", "colour": "[r, g, b]"}, "why": "keeps the drawn shading and grain (\"black iron legs\", \"a deeper red comb\"); it never changes another part"},
            {"name": "paint", "args": {"select": "band", "colour": "[r, g, b]", "clip": "a band or stripe: {and: [{plane: {point, normal}}, {plane: {point, normal, side: below}}]}"}, "why": "or: one flat new colour; for a collar or stripe select the part round it generously and give the band as clip: its edges follow the planes texel by texel, with no subdividing"},
            {"name": "metal", "args": {"select": "hoops", "colour": "[r, g, b], when its paint is too dark to shine"}, "why": "only for a part that looks like bare or worn metal (blades, armour, hoops): it then reflects; painted iron stays paint"},
            {"name": "look", "args": {"views": ["front", "right", "three_quarter"], "sheet": true}, "why": "compare from the same views; rollback before-paint if it is wrong"},
            {"name": "edit_save", "args": {"why": "one line: what changed", "by": "your name"}}
        ]},
        {"ask": "make it look old (rust, grime, dust)", "calls": [
            {"name": "select", "args": {"name": "all", "where": "a box round the whole model"}},
            {"name": "paint_at", "args": {"box": "on the iron"}, "why": "its colour, for `on`"},
            {"name": "checkpoint", "args": {"tag": "before-wear"}},
            {"name": "weather", "args": {"select": "all", "kind": "rust", "amount": 0.5, "on": {"colour": "[r, g, b] of the iron", "within": 45}}, "why": "only on metal parts; one call for each colour of metal"},
            {"name": "weather", "args": {"select": "all", "kind": "grime", "amount": 0.5}},
            {"name": "weather", "args": {"select": "all", "kind": "dust", "amount": 0.3}, "why": "last: it lies on top of the rest"},
            {"name": "look", "args": {"views": ["three_quarter", "back", "top"], "sheet": true}, "why": "rust on wood means `within` is too wide; blotches mean amount is too high: rollback and try again"}
        ]},
        {"ask": "review a finished model before you show it", "calls": [
            {"name": "measure", "args": {"what": "bounds"}, "why": "before the first edit, write 3 to 6 goals in the person's own words, and keep them as they are to the end"},
            {"name": "look", "args": {"views": ["front", "right", "back", "three_quarter"], "sheet": true}, "why": "when you think it is done: the pictures for the reviewer"},
            {"name": "frames", "args": {"clip": "Walk", "count": 8, "view": "right"}, "why": "only when it has a clip"},
            {"name": "look", "args": {"views": ["front", "right", "back", "three_quarter"], "sheet": true}, "why": "a fresh agent that did not do the work gets only the goals, the drawing and these pictures, not your reasons. It names each fault by its place and says how to fix it; no score. Fix, then look again from the same views. The same fault twice: stop adjusting, and go back a stage or change the method. After 3 rounds, show the person what is left and say so"}
        ]},
        {"ask": "save and show", "calls": [
            {"name": "edit_save", "args": {"why": "one line: what changed", "by": "your name"}},
            {"name": "show", "args": {"before": "the version opened", "now": "the saved one", "by": "your name"}}
        ]},
        {"ask": "show the person before and now", "calls": [
            {"name": "checkpoint", "args": {"tag": "before-walk"}, "why": "only when before is not the model as you opened it"},
            {"name": "present", "args": {"title": "what changed, in a few plain words", "by": "your name", "items": [{"name": "Horse", "before": {"session": "its session", "at": "opened"}, "now": {"session": "its session"}, "clip": "Walk"}]}, "why": "one item per model, up to 12, each with its own session, version or .glb file; nothing has to be saved first"},
            {"name": "present", "args": {"title": "the same, corrected", "items": "as before", "replace": "the id the first one answered"}, "why": "only after a correction: the next round, in the first one's place"}
        ]},
        {"ask": "explain a change to the person, and argue it out with them", "calls": [
            {"name": "present", "args": {"title": "what changed, in a few plain words", "by": "your name", "heat": "stretch", "items": [{"name": "Horse", "before": {"session": "its session", "at": "opened"}, "now": {"session": "its session"}, "clip": "Walk", "say": "one plain line: what changed", "ask": {"text": "Which walk is better?"}}]}, "why": "one call shows it all; the measuring goes on behind it"},
            {"name": "measure_presentation", "args": {"id": "its id"}, "why": "what really changed, in numbers, and where it changed most: argue from these, and say so when something got worse"},
            {"name": "change_presentation", "args": {"id": "its id", "by": "your name", "heat": "stretch", "compare": true, "items": [{"item": "Horse", "say": "what the numbers say, in one plain line"}]}, "why": "the line and the map it opens with, now that you know"},
            {"name": "mark_presentation", "args": {"id": "its id", "by": "your name", "add": [{"item": "Horse", "place": {"changed": "stretch"}, "text": "The skin tore here; it holds now"}, {"item": "Horse", "place": {"bone": "front_upper_l"}, "text": "The elbow is lower now"}]}, "why": "few marks, in the order you would tell it: the person walks through them"},
            {"name": "look_presentation", "args": {"id": "its id", "item": "Horse", "mark": 1, "heat": "stretch"}, "why": "see your own mark before you argue from it"},
            {"name": "wait_presentation", "args": {"id": "its id", "after": 0, "seconds": 60}, "why": "in the background, in the loop its help gives; you wake when the person paints, writes or answers"},
            {"name": "say_presentation", "args": {"id": "its id", "by": "your name", "mark": 3, "text": "what you see there, and what you will do"}, "why": "answer every mark of theirs in words; go on waiting with the `next` you got"},
            {"name": "present", "args": {"title": "the same, corrected", "items": "as before", "replace": "its id"}, "why": "after the correction: the next round. Their open marks come along: say under each what you did, done: true when it is right"}
        ]}
    ])
}

/// `GET /api`: everything a cold AI needs to start.
pub fn index(url: &str, ctx: &Ctx) -> Value {
    let commands: Vec<Value> = table()
        .iter()
        .filter(|c| c.refused_on(ctx).is_none())
        // short: all of it at once is more than an AI can read
        .map(|c| json!({"name": c.name, "group": c.group, "summary": c.summary}))
        .collect();
    let recipes = recipes();
    let asks: Vec<&Value> = recipes
        .as_array()
        .into_iter()
        .flatten()
        .map(|r| &r["ask"])
        .collect();
    json!({
        "app": "Pipeline",
        "version": env!("CARGO_PKG_VERSION"),
        "url": url,
        "served_by": if ctx.is_bridge() { "dev bridge" } else { "app window" },
        "how": format!("curl -s {url}/api/<name> -d '<json arguments>'. A refusal is status 400 {{\"error\", \"valid\"}} and changes nothing."),
        "docs": "GET /api/<name>: a command's arguments, answer, long help and an example; read it before you call one. GET /api/recipes: the calls for each ask below, in order. app/README.md and docs/edit-worker.md in the Pipeline checkout",
        "units": "metres, in the model's own glTF axes: +y up, the ground at its lowest point, +z the front unless the summary's `front` says otherwise (the named views follow it: front shows the face); rotations in degrees; times in seconds",
        "files": "GET /api/file?rel=<path inside the asset>&asset=<asset folder>: pictures, drawings and models",
        "events": {"route": "GET /api/events?after=<seq>&channels=all", "channels": CHANNELS},
        "address": format!("the app window listens on 127.0.0.1:{} or the next free port, and writes {{url, pid, started}} to server.json beside its settings; `pipeline api` prints the URL", crate::http::DEFAULT_PORT),
        "recipes": asks,
        "commands": commands,
    })
}

/// `GET /api/<name>`: one command's long help.
pub fn help(name: &str, ctx: &Ctx) -> Result<Value, Refusal> {
    let route = |what: &str| Ok(json!({"name": name, "route": what}));
    match name {
        "file" => {
            return route(
                "GET /api/file?rel=<path inside the asset>&asset=<asset folder>: the file's bytes",
            );
        }
        "events" => {
            return route(
                "GET /api/events?after=<seq>&channels=all: {events: [{seq, channel, event}], next}",
            );
        }
        "upload" => {
            return route(
                "POST /api/upload?name=<file name> (dev bridge only): the body is kept beside the settings; answers {path}",
            );
        }
        "recipes" => {
            return route("GET /api/recipes: [{ask, calls}]: the order of calls for common asks");
        }
        _ => {}
    }
    let c = find(name).ok_or_else(|| {
        Refusal::with(
            format!("no such command: {name}"),
            table().iter().map(|c| c.name.to_string()).collect(),
        )
    })?;
    let mut v = c.listed();
    v["served"] = json!(c.served.word());
    if let Some(why) = c.refused_on(ctx) {
        v["not_here"] = json!(why);
    }
    v["help"] = json!(if c.help.is_empty() && c.worker {
        "Answered by the edit worker on the session's model (docs/edit-worker.md). A name it does not know (a bone, clip or selection) is refused with the ones there are. A command that changes the model answers its summary too: triangles and the count it opened with, bounds, pieces, open edges, holes, maps, skin, joints, clips, selections, and what changed."
    } else {
        c.help
    });
    v["by_worker"] = json!(c.worker);
    v["refusals"] = json!(
        "A wrong type, a value outside its list or range, a missing argument and an unknown argument are refused as 400 {error, valid}; valid lists what would have been accepted. A refused call changes nothing."
    );
    v["call"] = json!(format!("curl -s $URL/api/{name} -d '{}'", c.example));
    Ok(v)
}

/// The commands list in app/README.md, made from the table (a test keeps the README's copy the same).
pub fn readme_block() -> String {
    let mut out = String::from(
        "| Command | Group | Arguments (required in bold) | Served | Summary |\n|---|---|---|---|---|\n",
    );
    for c in table() {
        let required = strings(&c.args["required"]);
        let args: Vec<String> = c.args["properties"]
            .as_object()
            .map(|p| {
                p.keys()
                    .map(|k| {
                        if required.contains(k) {
                            format!("**`{k}`**")
                        } else {
                            format!("`{k}`")
                        }
                    })
                    .collect()
            })
            .unwrap_or_default();
        out.push_str(&format!(
            "| `{}` | {} | {} | {} | {}{} |\n",
            c.name,
            c.group,
            if args.is_empty() {
                "none".to_string()
            } else {
                args.join(", ")
            },
            c.served.word(),
            c.summary,
            if c.changes_model {
                " (changes the model)"
            } else {
                ""
            },
        ));
    }
    out
}

pub const README_START: &str = "<!-- commands table: made from app/core/src/api.rs; PIPELINE_WRITE_README=1 cargo test -p pipeline-app-core readme rewrites it -->";
pub const README_END: &str = "<!-- end of the commands table -->";

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashSet;

    fn bridge() -> Ctx {
        Ctx::bridge(Arc::new(Events::default()), false)
    }

    #[test]
    fn names_are_unique_and_every_schema_is_an_object_that_refuses_unknowns() {
        let mut seen = HashSet::new();
        for c in table() {
            assert!(seen.insert(c.name), "{} twice", c.name);
            assert_eq!(c.args["type"], "object", "{}", c.name);
            assert_eq!(c.args["additionalProperties"], false, "{}", c.name);
            assert!(!c.summary.is_empty(), "{}", c.name);
            assert!(
                !crate::http::ROUTES.contains(&c.name),
                "{} is a route",
                c.name
            );
            // every required argument is a property, and the example passes its own schema
            let props = c.args["properties"].as_object().unwrap();
            for r in strings(&c.args["required"]) {
                assert!(props.contains_key(&r), "{}: {r}", c.name);
            }
            check(&c.args, &c.example, "")
                .unwrap_or_else(|r| panic!("{}'s example: {r:?}", c.name));
            // the worker's commands all take a session; every command that changes a model is the worker's
            if c.worker {
                assert!(
                    strings(&c.args["required"]).contains(&"session".to_string()),
                    "{}",
                    c.name
                );
            }
            if c.changes_model {
                assert!(c.worker, "{}", c.name);
            }
        }
        // what the plan's P0 list needs is all here
        for n in [
            "edit_open",
            "edit_list",
            "undo",
            "checkpoint",
            "rollback",
            "edit_close",
            "edit_save",
            "look",
            "measure",
            "slice",
            "paint_at",
            "select",
            "selections",
            "cut",
            "rig_auto",
            "bone_add",
            "bone_set",
            "skin_auto",
            "stiff",
            "joint_sweep",
            "inside_make",
            "inside_remove",
            "weights",
            "clip",
            "keys",
            "walk",
            "trot",
            "make_move",
            "frames",
            "check_motion",
            "transform",
            "smooth",
            "thicken",
            "extrude",
            "inset",
            "delete",
            "add",
            "subdivide",
            "weld",
            "symmetrize",
            "fill",
            "reduce",
            "paint",
            "recolour",
            "metal",
            "weather",
            "pick",
            "list_sets",
            "list_set",
            "list_versions",
            "read_version",
            "show",
            "present",
        ] {
            assert!(find(n).is_some(), "{n}");
        }
    }

    #[test]
    fn arguments_are_checked() {
        let keys = &find("keys").unwrap().args;
        let ok = json!({"session": "s", "clip": "Bark", "bone": "jaw", "channel": "rx", "keys": [[0, 0], [0.4, 25, "back"]]});
        check(keys, &ok, "").unwrap();
        let mut bad = ok.clone();
        bad["keys"][1][2] = json!("elastic");
        let r = check(keys, &bad, "").unwrap_err();
        assert!(r.error.contains("elastic"), "{r:?}");
        assert_eq!(r.valid, EASES.map(String::from).to_vec());
        let mut bad = ok.clone();
        bad["channel"] = json!("roll");
        assert_eq!(
            check(keys, &bad, "").unwrap_err().valid,
            CHANNELS_KEYED.map(String::from).to_vec()
        );
        let mut bad = ok.clone();
        bad["speed"] = json!(2);
        let r = check(keys, &bad, "").unwrap_err();
        assert!(r.error.contains("unknown argument \"speed\""), "{r:?}");
        assert!(r.valid.contains(&"channel".to_string()));
        let r = check(keys, &json!({"session": "s"}), "").unwrap_err();
        assert_eq!(r.valid, vec!["clip"]);
        // a null optional argument is as if left out; a null required one is missing
        check(
            &find("look").unwrap().args,
            &json!({"session": "s", "size": null}),
            "",
        )
        .unwrap();
        assert!(check(keys, &json!({"session": null}), "").is_err());
        // the where of select: exactly one form, nested unknowns refused
        let sel = &find("select").unwrap().args;
        let w = |w: Value| check(sel, &json!({"session": "s", "name": "j", "where": w}), "");
        w(json!({"box": {"min": [0, 0, 0], "max": [1, 1, 1]}})).unwrap();
        assert!(w(json!({"box": {"min": [0, 0], "max": [1, 1, 1]}})).is_err());
        assert!(
            w(json!({"cube": {}}))
                .unwrap_err()
                .valid
                .contains(&"sphere".to_string())
        );
        assert!(w(json!({})).is_err());
        assert!(w(json!({"piece": 0, "selection": "a"})).is_err());
        w(json!({"and": [{"piece": 0}, {"not": {"selection": "a"}}]})).unwrap();
        // select by paint and by a selection's rim (D46)
        w(json!({"and": [{"paint": {"colour": [216, 54, 62], "within": 90}}, {"not": {"next_to": "lower_jaw_cap"}}]})).unwrap();
        w(json!({"paint": {"colour": [216, 54, 62]}})).unwrap();
        assert!(w(json!({"paint": {"colour": [216, 54]}})).is_err());
        assert!(w(json!({"paint": {"colour": [216, 54, 62], "near": 3}})).is_err());
        assert!(w(json!({"paint": {"colour": [216, 54, 62], "within": 2000}})).is_err());
        assert!(w(json!({"next_to": 3})).is_err());
        let r = w(json!({"and": [{"piece": 0}, {"not": {"cube": 1}}]})).unwrap_err();
        assert!(
            r.valid.contains(&"plane".to_string()),
            "nested forms are checked too: {r:?}"
        );
        // select by a picture (D50): lasso, pick and linked, nested ones too
        w(json!({"lasso": {"view": "front", "points": [[1, 2], [30, 2], [30, 40]], "size": 512, "through": true}})).unwrap();
        w(json!({"lasso": {"view": {"from": [1, 1, 1], "at": [0, 0, 0]}, "points": [[1, 2], [30, 2], [30, 40]]}})).unwrap();
        assert!(w(json!({"lasso": {"view": "front", "points": [[1, 2], [30, 2]]}})).is_err());
        assert!(w(json!({"lasso": {"view": "front", "points": [[1, 2, 3], [30, 2], [3, 4]]}})).is_err());
        assert!(w(json!({"lasso": {"view": "sideways", "points": [[1, 2], [30, 2], [3, 4]]}})).is_err());
        assert!(w(json!({"lasso": {"points": [[1, 2], [30, 2], [3, 4]]}})).is_err());
        w(json!({"pick": {"view": "right", "at": [212, 148]}})).unwrap();
        assert!(w(json!({"pick": {"view": "right", "at": [212, 148], "through": true}})).is_err());
        w(json!({"linked": {"from": {"pick": {"view": "right", "at": [212, 148]}}, "within": 60}})).unwrap();
        w(json!({"and": [{"linked": {"from": {"selection": "a"}}}, {"not": {"lasso": {"view": "top", "points": [[0, 0], [9, 0], [9, 9]]}}}]})).unwrap();
        let r = w(json!({"linked": {"from": {"cube": 1}}})).unwrap_err();
        assert!(r.valid.contains(&"lasso".to_string()), "linked's from is a where: {r:?}");
        assert!(w(json!({"linked": {"within": 3}})).is_err());
        assert!(w(json!({"not": {"pick": {"view": "front", "at": [1, 2], "size": 9}}})).is_err());
        // paint, recolour and pick (D49)
        let paint = &find("paint").unwrap().args;
        check(paint, &json!({"session": "s", "select": "legs", "colour": [24, 24, 28]}), "").unwrap();
        assert!(check(paint, &json!({"session": "s", "select": "legs", "colour": [24, 24, 300]}), "").is_err());
        assert!(check(paint, &json!({"session": "s", "select": "legs"}), "").is_err());
        let rc = &find("recolour").unwrap().args;
        check(rc, &json!({"session": "s", "select": "comb", "colour": [150, 20, 30], "strength": 0.5}), "").unwrap();
        assert!(check(rc, &json!({"session": "s", "select": "comb", "colour": [150, 20, 30], "strength": 2}), "").is_err());
        let mt = &find("metal").unwrap().args; // D65
        check(mt, &json!({"session": "s", "select": "hoops", "bare": {"colour": [69, 66, 60], "within": 70}, "on": true}), "").unwrap();
        assert!(check(mt, &json!({"session": "s", "select": "hoops", "roughness": 2}), "").is_err());
        assert!(check(mt, &json!({"session": "s", "select": "hoops", "bare": {"within": 70}}), "").is_err());
        assert!(find("metal").unwrap().changes_model);
        // weather (D66)
        let we = &find("weather").unwrap().args;
        check(we, &json!({"session": "s", "select": "hoops", "kind": "rust", "amount": 0.5, "seed": 3, "on": {"colour": [62, 62, 58], "within": 42}, "clip": {"sphere": {"centre": [0, 0, 0], "radius": 1}}}), "").unwrap();
        let r = check(we, &json!({"session": "s", "select": "hoops", "kind": "moss", "amount": 0.5}), "").unwrap_err();
        assert!(r.valid.contains(&"grime".to_string()), "{r:?}");
        assert!(check(we, &json!({"session": "s", "select": "hoops", "kind": "rust", "amount": 2}), "").is_err());
        assert!(check(we, &json!({"session": "s", "select": "hoops", "kind": "rust"}), "").is_err());
        check(we, &json!({"session": "s", "select": "all", "kind": "rust", "amount": 0.5, "on": {"metal": true}}), "").unwrap();
        assert!(check(we, &json!({"session": "s", "select": "all", "kind": "rust", "amount": 0.5, "on": {"metal": false}}), "").is_err());
        assert!(find("weather").unwrap().changes_model);
        // stiff parts (D70)
        let st = &find("stiff").unwrap().args;
        check(st, &json!({"session": "s"}), "").unwrap();
        check(st, &json!({"session": "s", "joints": ["head", {"bone": "foot_l", "normal": [0, -1, 0], "swing": 30}], "swing": 50}), "").unwrap();
        assert!(check(st, &json!({"session": "s", "swing": 200}), "").is_err());
        assert!(check(st, &json!({"session": "s", "joints": [{"at": [0, 0, 0]}]}), "").is_err());
        assert!(find("stiff").unwrap().changes_model && !find("joint_sweep").unwrap().changes_model);
        // the gaits (D55, D83): a trot takes a name and nothing else
        let tr = find("trot").unwrap();
        check(&tr.args, &json!({"session": "s", "name": "Trot"}), "").unwrap();
        check(&find("walk").unwrap().args, &json!({"session": "s", "back_bend": 5}), "").unwrap();
        assert!(check(&tr.args, &json!({"session": "s", "back_bend": 5}), "").is_err());
        assert!(check(&tr.args, &json!({}), "").is_err());
        assert!(tr.changes_model && tr.worker);
        // the ready-made moves (D84): one command, told which
        let mv = find("make_move").unwrap();
        for m in MOVES {
            check(&mv.args, &json!({"session": "s", "move": m}), "").unwrap();
        }
        check(&mv.args, &json!({"session": "s", "move": "run", "name": "Dash"}), "").unwrap();
        assert!(check(&mv.args, &json!({"session": "s"}), "").is_err());
        assert_eq!(check(&mv.args, &json!({"session": "s", "move": "moonwalk"}), "").unwrap_err().valid, MOVES);
        assert!(mv.changes_model && mv.worker);
        let pk = &find("pick").unwrap().args;
        assert!(check(pk, &json!({"session": "s", "view": "front"}), "").is_err());
        assert!(find("paint").unwrap().changes_model && find("recolour").unwrap().changes_model && !find("pick").unwrap().changes_model);
        // views: a name or a camera; colour_by: the four forms
        let look = &find("look").unwrap().args;
        check(look, &json!({"session": "s", "views": ["front", {"from": [1, 1, 1], "at": [0, 0, 0]}], "colour_by": "weight:jaw"}), "").unwrap();
        let r = check(look, &json!({"session": "s", "views": ["sideways"]}), "").unwrap_err();
        assert!(r.valid.contains(&"three_quarter".to_string()), "{r:?}");
        assert!(check(look, &json!({"session": "s", "colour_by": "weight:"}), "").is_err());
        assert!(check(look, &json!({"session": "s", "colour_by": "texture"}), "").is_err());
        // cap paint: darkest or a colour
        let cut = &find("cut").unwrap().args;
        check(
            cut,
            &json!({"session": "s", "cap": {"paint": [10, 5, 5]}}),
            "",
        )
        .unwrap();
        assert_eq!(
            check(
                cut,
                &json!({"session": "s", "cap": {"paint": "lightest"}}),
                ""
            )
            .unwrap_err()
            .valid,
            vec!["darkest"]
        );
    }

    #[test]
    fn dispatch_refuses_before_running() {
        let d = tempfile::tempdir().unwrap();
        let svc = Service::new(d.path().join("settings.json")).unwrap();
        let ctx = bridge();
        let r = dispatch("no_such", &json!({}), &svc, &ctx).unwrap_err();
        assert!(r.valid.contains(&"edit_open".to_string()));
        let r = dispatch(
            "list_versions",
            &json!({"asset": "/x", "colour": 1}),
            &svc,
            &ctx,
        )
        .unwrap_err();
        assert!(r.error.contains("unknown argument"));
        assert!(dispatch("list_versions", &json!([1]), &svc, &ctx).is_err());
        assert!(
            dispatch("read_version", &json!({"asset": "/x", "n": 0}), &svc, &ctx)
                .unwrap_err()
                .error
                .contains("at least 1")
        );
        // the window serves neither the person's accept nor the settings over HTTP, and no command opens a page
        let window = Ctx::window(Arc::new(Events::default()), Arc::new(Events::default()));
        for c in [
            "accept_licences",
            "save_settings",
            "person_mark",
            "person_say",
            "person_change",
            "person_answer",
            "open_licence_page",
            "open_claude_page",
        ] {
            let r = dispatch(c, &json!({}), &svc, &window).unwrap_err();
            assert!(
                r.error.contains("not served over HTTP") || r.error.contains("app window"),
                "{c}: {r:?}"
            );
            assert!(
                index("http://127.0.0.1:7417", &window)["commands"]
                    .as_array()
                    .unwrap()
                    .iter()
                    .all(|x| x["name"] != c),
                "{c}"
            );
        }
        assert!(
            dispatch("accept_licences", &json!({"licences": []}), &svc, &ctx)
                .unwrap_err()
                .error
                .contains("--allow-accept")
        );
        assert!(
            dispatch("read_file", &json!({"rel": "a"}), &svc, &ctx)
                .unwrap_err()
                .error
                .contains("GET /api/file")
        );
        // GET /api and its help come from the same rows
        let i = index("http://127.0.0.1:5600", &ctx);
        let names: Vec<&str> = i["commands"]
            .as_array()
            .unwrap()
            .iter()
            .map(|c| c["name"].as_str().unwrap())
            .collect();
        assert!(
            names.contains(&"edit_save")
                && names.contains(&"save_settings")
                && !names.contains(&"read_file")
        );
        assert_eq!(i["recipes"][0], "open a mouth");
        assert!(
            i.to_string().len() < 30_000,
            "an AI reads all of it at once"
        );
        assert!(
            recipes()
                .as_array()
                .unwrap()
                .iter()
                .any(|r| r["ask"] == "change a part's colour"
                    && r["calls"]
                        .as_array()
                        .unwrap()
                        .iter()
                        .any(|c| c["name"] == "recolour")),
            "the recipe for a part's colour is listed"
        );
        let h = help("keys", &ctx).unwrap();
        assert_eq!(h["args"], find("keys").unwrap().args);
        assert!(h["call"].as_str().unwrap().contains("/api/keys"));
        assert!(
            help("nope", &ctx)
                .unwrap_err()
                .valid
                .contains(&"keys".to_string())
        );
        assert!(
            help("file", &ctx).unwrap()["route"]
                .as_str()
                .unwrap()
                .contains("rel=")
        );
    }

    /// app/README.md's commands table is the table's own; and every command the hand-written versions table names is in
    /// the table, with every argument it names. `PIPELINE_WRITE_README=1` writes it.
    #[test]
    fn readme_commands_table_matches() {
        let path = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../README.md");
        let text = std::fs::read_to_string(&path).unwrap();
        let (Some(a), Some(b)) = (text.find(README_START), text.find(README_END)) else {
            panic!("app/README.md has no commands table between the markers");
        };
        let start = a + README_START.len() + 1;
        let block = &text[start..b];
        let want = readme_block();
        if block != want {
            if std::env::var("PIPELINE_WRITE_README").is_ok() {
                std::fs::write(&path, format!("{}{}{}", &text[..start], want, &text[b..])).unwrap();
            } else {
                panic!(
                    "app/README.md's commands table differs from api.rs; run PIPELINE_WRITE_README=1 cargo test -p pipeline-app-core readme"
                );
            }
        }
        // the hand-written table: | `name` | `arg` (...), `arg2` ... | returns |
        let hand = text
            .split("### Commands")
            .nth(1)
            .unwrap()
            .split("\n## ")
            .next()
            .unwrap();
        for line in hand.lines().filter(|l| l.starts_with("| `")) {
            let cells: Vec<&str> = line.split(" | ").collect();
            let name = cells[0].trim_start_matches("| `").trim_end_matches('`');
            let c = find(name)
                .unwrap_or_else(|| panic!("README names {name}, which is not in the table"));
            let props = c.args["properties"].as_object().unwrap();
            // the arguments cell: each backticked word that starts the cell or follows ", " is an argument
            // (what is in brackets explains an argument: its values are not arguments)
            let mut cell = String::new();
            let mut depth = 0;
            for ch in cells.get(1).copied().unwrap_or("").chars() {
                match ch {
                    '(' => depth += 1,
                    ')' => depth -= 1,
                    _ if depth == 0 => cell.push(ch),
                    _ => {}
                }
            }
            for part in cell.split(", ") {
                if let Some(rest) = part.strip_prefix('`')
                    && let Some(arg) = rest.split('`').next()
                    && arg.chars().all(|ch| ch.is_ascii_lowercase() || ch == '_')
                {
                    assert!(
                        props.contains_key(arg),
                        "README: {name} takes `{arg}`, the table does not"
                    );
                }
            }
        }
    }
}
