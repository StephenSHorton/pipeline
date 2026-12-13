//! Pipeline app commands, with no Tauri types in them: the Tauri shell (`app/src-tauri`) and the dev bridge
//! (`src/bin/bridge.rs`) both call these, so what the browser shows in development is what the app serves.
//!
//! - [`settings`]: the app settings file (tool locations; never hard-coded paths).
//! - [`flow`]: the flow's twelve steps, the six stages mapped onto them, and the `bin/make-asset` command line.
//! - [`state`]: what an asset folder holds: which steps have outputs, its reports, triangle count, texture size.
//! - [`glb`]: just enough of a GLB reader for the counts.
//! - [`files`]: list files and read one, inside the open asset folder.
//! - [`runner`]: run make-asset as a child process group, stream its lines and progress, cancel it.
//! - [`service`]: the commands as the front end calls them, shared by the Tauri shell and the dev bridge.

pub mod files;
pub mod flow;
pub mod glb;
pub mod runner;
pub mod service;
pub mod settings;
pub mod state;

/// An error as the front end sees it: one plain sentence.
pub type Result<T> = std::result::Result<T, String>;
