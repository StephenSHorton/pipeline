//! The Tauri 2 shell (docs/decisions.md D15). Every command is a thin wrapper over `pipeline_app_core::service`,
//! the same code the dev bridge serves, so the window and the browser in development see the same data.
use pipeline_app_core::files::Entry;
use pipeline_app_core::runner::{RunEvent, Sink};
use pipeline_app_core::service::{RunRequest, RunStarted, Service};
use pipeline_app_core::settings::Settings;
use pipeline_app_core::state::AssetState;
use std::sync::Arc;
use tauri::{AppHandle, Emitter, Manager, State};

/// Run events go to the window as `run-event`.
struct WindowSink(AppHandle);

impl Sink for WindowSink {
    fn emit(&self, ev: RunEvent) {
        let _ = self.0.emit("run-event", ev);
    }
}

#[tauri::command]
fn get_settings(svc: State<'_, Service>) -> Settings {
    svc.get_settings()
}

#[tauri::command]
fn save_settings(svc: State<'_, Service>, settings: Settings) -> Result<Settings, String> {
    svc.save_settings(settings)
}

#[tauri::command]
fn open_asset(svc: State<'_, Service>, path: String) -> Result<AssetState, String> {
    svc.open_asset(&path)
}

#[tauri::command]
fn asset_state(svc: State<'_, Service>) -> Result<AssetState, String> {
    svc.asset_state()
}

#[tauri::command]
fn list_files(svc: State<'_, Service>, sub: Option<String>) -> Result<Vec<Entry>, String> {
    svc.list_files(sub.as_deref().unwrap_or(""))
}

/// A file inside the open asset folder, as raw bytes (no JSON array of numbers).
#[tauri::command]
fn read_file(svc: State<'_, Service>, rel: String) -> Result<tauri::ipc::Response, String> {
    svc.read_file(&rel).map(tauri::ipc::Response::new)
}

#[tauri::command]
fn plan_run(svc: State<'_, Service>, request: RunRequest) -> Result<Vec<String>, String> {
    svc.plan(&request)
        .map(|p| p.iter().map(|c| c.line()).collect())
}

#[tauri::command]
fn run(app: AppHandle, svc: State<'_, Service>, request: RunRequest) -> Result<RunStarted, String> {
    svc.run(&request, Arc::new(WindowSink(app.clone())))
}

#[tauri::command]
fn cancel_run(svc: State<'_, Service>, run: u64) -> Result<(), String> {
    svc.cancel_run(run)
}

#[tauri::command]
fn running(svc: State<'_, Service>) -> Option<u64> {
    svc.runner.running()
}

pub fn start() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .setup(|app| {
            // settings.json in the app's config folder (macOS: ~/Library/Application Support/<identifier>/)
            let dir = app.path().app_config_dir()?;
            let svc = Service::new(dir.join("settings.json"))
                .map_err(|e| -> Box<dyn std::error::Error> { e.into() })?;
            app.manage(svc);
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            get_settings,
            save_settings,
            open_asset,
            asset_state,
            list_files,
            read_file,
            plan_run,
            run,
            cancel_run,
            running
        ])
        .run(tauri::generate_context!())
        .expect("error while running the Pipeline app");
}
