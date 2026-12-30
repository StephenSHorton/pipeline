//! Pipeline app commands, with no Tauri types in them: the Tauri shell (`app/src-tauri`) and the dev bridge
//! (`src/bin/bridge.rs`) both call these, so what the browser shows in development is what the app serves.
//!
//! - [`settings`]: the app settings file (tool locations; never hard-coded paths).
//! - [`flow`]: the flow's sixteen steps, the six stages mapped onto them, and the `bin/make-asset` command line.
//! - [`state`]: what an asset folder holds: which steps have outputs, its reports, triangle count, texture size.
//! - [`glb`]: just enough of a GLB reader for the counts.
//! - [`files`]: list files and read one, inside the open asset folder.
//! - [`runner`]: run make-asset as a child process group, stream its lines and progress, cancel it.
//! - [`texture`]: the texture sizes a person can pick, and what a new asset starts at, D28.
//! - [`versions`]: an asset's versions on disk (`takes/<n>/`, version.json), D20.
//! - [`agent`]: the note agent that turns a note into settings changes, D20.
//! - [`make`]: one make at a time: a new version, the agent if there is a note, then the whole flow.
//! - [`line`]: the makes that wait their turn, D30.
//! - [`progress`]: how far a whole make is, one number that only goes up, D30.
//! - [`trouble`]: what to say about a version that did not finish, and what Try again does, D30.
//! - [`sets`]: a set's style brief and lineup, D18.
//! - [`height`]: an asset's real height, the guess of it, and its game files written at it, D31.
//! - [`show`]: `pipeline show` requests and the typing hold, D19.
//! - [`present`]: models an agent puts in front of the person, before and now side by side, D58.
//! - [`explain`]: heat maps, painted marks and what is said about them in a presentation, D79.
//! - [`explain_run`]: runs `stages/edit/explain.py` for it: the measuring in the background, marks placed, pictures.
//! - [`models`]: the model registry (`stages/models.json`), licence texts by hash, which models a make needs.
//! - [`licences`]: the user's accept records (`licences-accepted.json`), never written by save_settings.
//! - [`install`]: adopt or download model files, sha256-checked, one install at a time (`models-installed.json`).
//! - [`gate`]: which models and tools a run needs, refused in the core when one is not accepted or installed.
//! - [`hardware`]: this Mac's chip, memory, macOS and free space against what the steps need, D32 (warns, never blocks).
//! - [`service`]: the commands as the front end calls them, shared by the Tauri shell and the dev bridge.
//! - [`api`]: the one command table: dispatch, `GET /api` and the README's commands list come from it (D33).
//! - [`http`]: the commands over HTTP on loopback, for the dev bridge and the app window (D33).
//! - [`edit`]: an AI's edit sessions on a finished version, saved as the next version (D33, docs/edit-worker.md).

pub mod agent;
pub mod api;
pub mod draws;
pub mod edit;
pub mod explain;
mod explain_run;
pub mod files;
pub mod flow;
pub mod gate;
pub mod glb;
pub mod hardware;
pub mod height;
#[cfg(test)]
mod height_tests;
pub mod http;
pub mod install;
pub mod licences;
pub mod line;
#[cfg(test)]
mod line_tests;
pub mod make;
pub mod models;
pub mod present;
pub mod progress;
pub mod runner;
pub mod service;
pub mod sets;
pub mod settings;
pub mod show;
pub mod state;
pub mod texture;
pub mod trouble;
pub mod versions;

/// An error as the front end sees it: one plain sentence.
pub type Result<T> = std::result::Result<T, String>;
