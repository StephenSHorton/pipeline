//! The Tauri 2 shell (docs/decisions.md D15). Every command is a thin wrapper over `pipeline_app_core::service`,
//! the same code the dev bridge serves, so the window and the browser in development see the same data.
//!
//! Events: `run-event` (make-asset output, with the version it makes), `version-event` (a version changed state),
//! `show` (an agent asked to show a model, `pipeline show`, D19), `present` (an agent put models in front of the person, D58),
//! `presentation-event` (something in one changed, D79), `model-event` (a model install moved on,
//! docs/generator.md 5.5), `line-event` (the makes that wait changed, D30) and `height-event` (an asset's real height, or
//! the size of its game files, may have changed, D31).
//!
//! `accept_licences` is here, behind the user's own click on "Accept all" (decisions.md D29); it is the only way a real accept
//! record is written.
//!
//! While the window is open it also serves every command of the core's table over HTTP on 127.0.0.1 (D33): port 7417, or
//! the next free one, written to `server.json` beside the settings; `pipeline api` prints that URL. The same loopback
//! guard as the dev bridge; the person's own clicks (accepting licences, the settings) are not served there.
//!
//! `pipeline show <asset> [--before N] [--now M] [--by NAME]`: the single-instance plugin hands a second launch's
//! arguments to the running app (a Unix socket under /tmp, named from the bundle identifier) and the second launch
//! exits; with no app running, this launch becomes the app and reads its own arguments.
use pipeline_app_core::api::{self, Ctx};
use pipeline_app_core::edit::EditEvent;
use pipeline_app_core::explain::PresentationEvent;
use pipeline_app_core::files::Entry;
use pipeline_app_core::height::{FilesSize, HeightEvent, HeightView};
use pipeline_app_core::http::{self, Events};
use pipeline_app_core::install::ModelEvent;
use pipeline_app_core::licences::{AcceptRecord, Agreed};
use pipeline_app_core::line::Waiting;
use pipeline_app_core::make::{ChangeRequest, MakeFromFile, MakeRequest, MakingInfo};
use pipeline_app_core::present::Presented;
use pipeline_app_core::runner::{RunEvent, Sink};
use pipeline_app_core::service::{
    Asked, LicenceView, LicencesDue, ListedVersion, ModelView, RunRequest, RunStarted, Service,
    VersionView,
};
use pipeline_app_core::sets::{self, KnownSet, LastPlace, OpenedSet, Piece, SetJson, SetView};
use pipeline_app_core::settings::Settings;
use pipeline_app_core::show::ShowRequest;
use pipeline_app_core::state::AssetState;
use pipeline_app_core::trouble::CLAUDE_CODE;
use pipeline_app_core::versions::{Pin, VersionEntry, VersionEvent};
use serde_json::json;
use std::path::Path;
use std::sync::Arc;
use tauri::{AppHandle, Emitter, Manager, State};

/// Events go to the window, and to the numbered queue its HTTP listener serves (`GET /api/events`); a show request that
/// is not held brings the window forward.
struct WindowSink(AppHandle);

impl WindowSink {
    fn queue(&self) -> Option<Arc<Events>> {
        self.0.try_state::<Arc<Events>>().map(|e| e.inner().clone())
    }

    fn come_forward(&self) {
        if let Some(w) = self.0.get_webview_window("main") {
            let _ = w.unminimize();
            let _ = w.show();
            let _ = w.set_focus();
        }
    }
}

impl Sink for WindowSink {
    fn emit(&self, ev: RunEvent) {
        if let Some(q) = self.queue() {
            q.emit(ev.clone());
        }
        let _ = self.0.emit("run-event", ev);
    }

    fn version(&self, ev: VersionEvent) {
        if let Some(q) = self.queue() {
            q.version(ev.clone());
        }
        let _ = self.0.emit("version-event", ev);
    }

    fn edit(&self, ev: &EditEvent) {
        if let Some(q) = self.queue() {
            q.edit(ev);
        }
        let _ = self.0.emit("edit-event", ev);
    }

    fn show(&self, req: &ShowRequest) {
        if let Some(q) = self.queue() {
            q.show(req);
        }
        if !req.held {
            self.come_forward();
        }
        let _ = self.0.emit("show", req);
    }

    fn present(&self, p: &Presented) {
        if let Some(q) = self.queue() {
            q.present(p);
        }
        if !p.held {
            self.come_forward();
        }
        let _ = self.0.emit("present", p);
    }

    fn presentation(&self, ev: &PresentationEvent) {
        if let Some(q) = self.queue() {
            q.presentation(ev);
        }
        let _ = self.0.emit("presentation-event", ev);
    }

    fn model(&self, ev: ModelEvent) {
        if let Some(q) = self.queue() {
            q.model(ev.clone());
        }
        let _ = self.0.emit("model-event", ev);
    }

    fn height(&self, ev: HeightEvent) {
        if let Some(q) = self.queue() {
            q.height(ev.clone());
        }
        let _ = self.0.emit("height-event", ev);
    }

    fn line(&self, waiting: &[Waiting]) {
        if let Some(q) = self.queue() {
            q.line(waiting);
        }
        let _ = self.0.emit("line-event", waiting);
    }
}

fn sink(app: &AppHandle) -> Arc<dyn Sink> {
    Arc::new(WindowSink(app.clone()))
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

/// A file inside the open asset folder (or inside `asset`), or a presentation's model, as raw bytes (no JSON array of
/// numbers).
#[tauri::command]
fn read_file(
    svc: State<'_, Service>,
    rel: String,
    asset: Option<String>,
    presentation: Option<String>,
) -> Result<tauri::ipc::Response, String> {
    match presentation {
        Some(id) => svc.presents.file(&id, &rel),
        None => svc.read_asset_file(asset.as_deref(), &rel),
    }
    .map(tauri::ipc::Response::new)
}

#[tauri::command]
fn plan_run(svc: State<'_, Service>, request: RunRequest) -> Result<Vec<String>, String> {
    svc.plan(&request)
        .map(|p| p.iter().map(|c| c.line()).collect())
}

#[tauri::command]
fn run(app: AppHandle, svc: State<'_, Service>, request: RunRequest) -> Result<RunStarted, String> {
    svc.run(&request, sink(&app))
}

#[tauri::command]
fn cancel_run(svc: State<'_, Service>, run: u64) -> Result<(), String> {
    svc.cancel_run(run)
}

#[tauri::command]
fn running(svc: State<'_, Service>) -> Option<u64> {
    svc.runner.running()
}

#[tauri::command]
fn list_versions(svc: State<'_, Service>, asset: String) -> Result<Vec<ListedVersion>, String> {
    svc.list_versions(&asset)
}

#[tauri::command]
fn read_version(svc: State<'_, Service>, asset: String, n: u32) -> Result<VersionView, String> {
    svc.read_version(&asset, n)
}

// the arguments are the command's wire fields (MakeRequest), so they stay separate
#[allow(clippy::too_many_arguments)]
#[tauri::command]
fn make_version(
    app: AppHandle,
    svc: State<'_, Service>,
    asset: String,
    note: Option<String>,
    pins: Option<Vec<Pin>>,
    from: Option<u32>,
    by: Option<String>,
    changes: Option<Vec<ChangeRequest>>,
    size: Option<serde_json::Value>,
    instead: Option<bool>,
) -> Result<Asked, String> {
    let req = MakeRequest {
        asset,
        note,
        pins: pins.unwrap_or_default(),
        from,
        by,
        changes: changes.unwrap_or_default(),
        size,
        instead: instead.unwrap_or(false),
        ..Default::default()
    };
    svc.make_version(&req, sink(&app))
}

#[tauri::command]
fn stop_make(svc: State<'_, Service>) -> Result<(), String> {
    svc.stop_make()
}

#[tauri::command]
fn try_again(
    app: AppHandle,
    svc: State<'_, Service>,
    asset: String,
    n: u32,
) -> Result<Asked, String> {
    svc.try_again(&asset, n, sink(&app))
}

#[tauri::command]
fn waiting_makes(svc: State<'_, Service>) -> Vec<Waiting> {
    svc.waiting_makes()
}

#[tauri::command]
fn remove_waiting(app: AppHandle, svc: State<'_, Service>, id: String) -> Result<(), String> {
    svc.remove_waiting(&id, sink(&app))
}

#[tauri::command]
fn start_waiting(
    app: AppHandle,
    svc: State<'_, Service>,
    id: Option<String>,
) -> Result<(), String> {
    svc.start_waiting(id.as_deref(), sink(&app))
}

#[tauri::command]
fn making(svc: State<'_, Service>) -> Option<MakingInfo> {
    svc.making()
}

#[tauri::command]
fn accept_version(
    app: AppHandle,
    svc: State<'_, Service>,
    asset: String,
    n: u32,
) -> Result<VersionEntry, String> {
    svc.accept_version(&asset, n, sink(&app))
}

#[tauri::command]
fn unaccept_version(
    app: AppHandle,
    svc: State<'_, Service>,
    asset: String,
    n: u32,
) -> Result<VersionEntry, String> {
    svc.unaccept_version(&asset, n, sink(&app))
}

// async: it copies a version's files, which must not hold the window's own thread
#[tauri::command(async)]
fn go_back_to_version(
    app: AppHandle,
    svc: State<'_, Service>,
    asset: String,
    n: u32,
) -> Result<VersionEntry, String> {
    svc.go_back_to_version(&asset, n, sink(&app))
}

#[tauri::command]
fn set_brief(svc: State<'_, Service>, set: String, text: String) -> Result<SetJson, String> {
    svc.set_brief(&set, &text)
}

#[tauri::command]
fn list_set(app: AppHandle, svc: State<'_, Service>, set: String) -> Result<Vec<Piece>, String> {
    // in the background, and only for pieces with no height yet
    svc.guess_heights(&set, sink(&app));
    svc.list_set(&set)
}

#[tauri::command]
fn read_height(svc: State<'_, Service>, asset: String) -> Result<HeightView, String> {
    svc.read_height(&asset)
}

#[tauri::command]
fn set_height(
    app: AppHandle,
    svc: State<'_, Service>,
    asset: String,
    metres: f64,
) -> Result<HeightView, String> {
    svc.set_height(&asset, metres, sink(&app))
}

// async: it waits for the files, which must not hold the window's own thread
#[tauri::command(async)]
fn write_files(
    app: AppHandle,
    svc: State<'_, Service>,
    asset: String,
    n: u32,
) -> Result<FilesSize, String> {
    svc.write_files(&asset, n, sink(&app))
}

/// An AI's edit sessions, for the versions list's session row (D33, D36): through the command table, as over HTTP.
fn table_call(
    app: &AppHandle,
    name: &str,
    args: serde_json::Value,
) -> Result<serde_json::Value, String> {
    let events = app.state::<Arc<Events>>().inner().clone();
    let ctx = Ctx::window(sink(app), events);
    pipeline_app_core::api::dispatch(name, &args, app.state::<Service>().inner(), &ctx)
        .map_err(|r| r.error)
}

#[tauri::command(async)]
fn edit_list(app: AppHandle) -> Result<serde_json::Value, String> {
    table_call(&app, "edit_list", serde_json::json!({}))
}

/// Stop on the session row: the session closes without saving.
#[tauri::command(async)]
fn edit_close(app: AppHandle, session: String) -> Result<serde_json::Value, String> {
    table_call(&app, "edit_close", serde_json::json!({"session": session}))
}

#[tauri::command]
fn read_set(svc: State<'_, Service>, set: String) -> Result<SetView, String> {
    svc.read_set(&set)
}

#[tauri::command]
fn create_set(svc: State<'_, Service>, name: Option<String>) -> Result<SetView, String> {
    svc.create_set(name.as_deref())
}

#[tauri::command]
fn list_sets(svc: State<'_, Service>) -> Vec<KnownSet> {
    svc.list_sets()
}

#[tauri::command]
fn open_set(svc: State<'_, Service>, path: String) -> Result<OpenedSet, String> {
    svc.open_set(&path)
}

#[tauri::command]
fn last_place(svc: State<'_, Service>) -> LastPlace {
    svc.last_place()
}

#[tauri::command]
fn start_make_from_file(
    app: AppHandle,
    svc: State<'_, Service>,
    path: String,
    set: Option<String>,
    size: Option<serde_json::Value>,
    pick: Option<bool>,
) -> Result<MakeFromFile, String> {
    svc.start_make(
        &path,
        set.as_deref(),
        size.as_ref(),
        pick == Some(true),
        sink(&app),
    )
}

/// Build a version from one of its four drawings (D74).
#[tauri::command]
fn pick_drawing(
    app: AppHandle,
    svc: State<'_, Service>,
    asset: String,
    n: u32,
    k: u32,
) -> Result<Asked, String> {
    svc.pick_drawing(&asset, n, k, sink(&app))
}

#[tauri::command]
fn draw_more(
    app: AppHandle,
    svc: State<'_, Service>,
    asset: String,
    n: u32,
) -> Result<Asked, String> {
    svc.draw_more(&asset, n, sink(&app))
}

#[tauri::command]
fn stop_picking(
    app: AppHandle,
    svc: State<'_, Service>,
    asset: String,
    n: u32,
) -> Result<(), String> {
    svc.stop_picking(&asset, n, sink(&app))
}

#[tauri::command]
fn list_models(svc: State<'_, Service>) -> Result<Vec<ModelView>, String> {
    svc.list_models()
}

#[tauri::command]
fn read_licence(svc: State<'_, Service>, id: String) -> Result<LicenceView, String> {
    svc.read_licence(&id)
}

/// This Mac's hardware against what the steps need (D32). Always the real Mac: the window has no way to pretend.
#[tauri::command]
fn read_hardware(svc: State<'_, Service>) -> Result<pipeline_app_core::hardware::Report, String> {
    svc.read_hardware()
}

#[tauri::command]
fn dismiss_hardware(
    svc: State<'_, Service>,
    key: String,
) -> Result<pipeline_app_core::hardware::Report, String> {
    svc.dismiss_hardware(&key)
}

#[tauri::command]
fn licences_due(svc: State<'_, Service>) -> Result<LicencesDue, String> {
    svc.licences_due()
}

#[tauri::command]
fn accept_licences(
    app: AppHandle,
    svc: State<'_, Service>,
    licences: Vec<Agreed>,
) -> Result<Vec<AcceptRecord>, String> {
    svc.accept_licences(&licences, sink(&app))
}

/// A licence's source page, in the person's own browser: the window itself opens no second window, so a plain outside
/// link does nothing in it. Takes a model, never an address, so only the registry's own pages can be opened.
#[tauri::command]
fn open_licence_page(svc: State<'_, Service>, id: String) -> Result<(), String> {
    open_page(&svc.licence_url(&id)?)
}

/// Where Claude Code is got from, in the person's own browser. Takes no address: only this one page.
#[tauri::command]
fn open_claude_page() -> Result<(), String> {
    open_page(CLAUDE_CODE)
}

fn open_page(url: &str) -> Result<(), String> {
    std::process::Command::new("open")
        .arg(url)
        .status()
        .map_err(|e| e.to_string())
        .and_then(|s| {
            s.success()
                .then_some(())
                .ok_or_else(|| format!("{url} could not be opened"))
        })
}

#[tauri::command]
fn install_models(app: AppHandle, svc: State<'_, Service>, ids: Vec<String>) -> Result<(), String> {
    svc.install_models(&ids, sink(&app))
}

#[tauri::command]
fn cancel_install(svc: State<'_, Service>, id: String) -> Result<(), String> {
    svc.cancel_install(&id)
}

#[tauri::command]
fn pending_show(svc: State<'_, Service>) -> Vec<ShowRequest> {
    svc.pending_show()
}

#[tauri::command]
fn dismiss_show(svc: State<'_, Service>, id: String) -> Result<(), String> {
    svc.dismiss_show(&id)
}

#[tauri::command]
fn pending_presentations(svc: State<'_, Service>) -> Vec<Presented> {
    svc.presents.pending()
}

#[tauri::command]
fn read_presentation(svc: State<'_, Service>, id: String) -> Result<Presented, String> {
    svc.presents.read(&id)
}

#[tauri::command]
fn dismiss_presentation(svc: State<'_, Service>, id: String) -> Result<(), String> {
    svc.presents.dismiss(&id)
}

/// A presentation's own commands (D79), the person's among them, checked against the core's table as HTTP's are.
fn presentation(
    app: &AppHandle,
    name: &str,
    args: serde_json::Value,
) -> Result<serde_json::Value, String> {
    let events = app.state::<Arc<Events>>().inner().clone();
    let ctx = Ctx::window(sink(app), events);
    api::invoke(name, &args, &app.state::<Service>(), &ctx)
}

#[tauri::command]
fn list_presentations(app: AppHandle) -> Result<serde_json::Value, String> {
    presentation(&app, "list_presentations", json!({}))
}

#[tauri::command(async)]
fn read_measured(app: AppHandle, id: String) -> Result<serde_json::Value, String> {
    presentation(&app, "read_measured", json!({"id": id}))
}

// the arguments are the command's wire fields, so they stay separate
#[allow(clippy::too_many_arguments)]
#[tauri::command]
fn person_mark(
    app: AppHandle,
    id: String,
    item: u32,
    side: String,
    spots: serde_json::Value,
    clip: Option<String>,
    at: Option<f64>,
    view: Option<serde_json::Value>,
    heat: Option<String>,
    text: Option<String>,
) -> Result<serde_json::Value, String> {
    presentation(
        &app,
        "person_mark",
        json!({"id": id, "item": item, "side": side, "spots": spots, "clip": clip, "at": at, "view": view, "heat": heat, "text": text}),
    )
}

#[tauri::command]
fn person_say(
    app: AppHandle,
    id: String,
    text: String,
    mark: Option<u32>,
) -> Result<serde_json::Value, String> {
    presentation(
        &app,
        "person_say",
        json!({"id": id, "text": text, "mark": mark}),
    )
}

#[tauri::command]
fn person_change(
    app: AppHandle,
    id: String,
    mark: u32,
    text: Option<String>,
    done: Option<bool>,
    remove: Option<bool>,
) -> Result<serde_json::Value, String> {
    presentation(
        &app,
        "person_change",
        json!({"id": id, "mark": mark, "text": text, "done": done, "remove": remove}),
    )
}

#[tauri::command]
fn person_answer(
    app: AppHandle,
    id: String,
    item: Option<u32>,
    pick: Option<String>,
    text: Option<String>,
) -> Result<serde_json::Value, String> {
    presentation(
        &app,
        "person_answer",
        json!({"id": id, "item": item, "pick": pick, "text": text}),
    )
}

#[tauri::command]
fn set_typing(svc: State<'_, Service>, typing: bool) {
    svc.set_typing(typing)
}

/// What `open_files` answers: the folder, and whether Finder opened it (the dev bridge never opens anything).
#[derive(serde::Serialize)]
struct OpenedFiles {
    folder: String,
    opened: bool,
}

/// The game file buttons under the decision bar: open one engine's folder, or the one all of them are in, in Finder.
#[tauri::command]
fn open_files(
    svc: State<'_, Service>,
    asset: String,
    n: u32,
    engine: Option<String>,
) -> Result<OpenedFiles, String> {
    let p = svc.files_folder(&asset, n, engine.as_deref())?;
    // Finder by name: a folder called "x.app" must open as a folder
    let s = std::process::Command::new("open")
        .args(["-a", "Finder"])
        .arg(&p)
        .status()
        .map_err(|e| e.to_string())?;
    if !s.success() {
        return Err(format!("Finder could not open {}", p.display()));
    }
    Ok(OpenedFiles {
        folder: p.display().to_string(),
        opened: true,
    })
}

/// A launch's `pipeline show ...` arguments, from this launch or handed over by a second one.
fn take_show(app: &AppHandle, argv: &[String], cwd: &Path) {
    let svc = app.state::<Service>();
    if let Err(e) = svc.show_argv(argv, cwd, &WindowSink(app.clone())) {
        eprintln!("pipeline show: {e}");
    }
}

/// The settings file the window uses (`app_config_dir`), for `pipeline api`, which runs before any window.
fn settings_path() -> Option<std::path::PathBuf> {
    let home = std::env::var_os("HOME")?;
    Some(
        std::path::PathBuf::from(home)
            .join("Library/Application Support/dev.pipeline.app/settings.json"),
    )
}

/// Serve the core's command table on 127.0.0.1 while the window is open (D33), and say where in `server.json`.
fn listen(app: &AppHandle, settings: &Path) {
    let (server, port) = match http::bind(http::DEFAULT_PORT, 50) {
        Ok(s) => s,
        Err(e) => {
            eprintln!(
                "Pipeline's HTTP commands: no free port from {}: {e}",
                http::DEFAULT_PORT
            );
            return;
        }
    };
    let url = format!("http://127.0.0.1:{port}");
    if let Err(e) = http::write_server_file(settings, &url) {
        eprintln!("server.json: {e}");
    }
    let events = app.state::<Arc<Events>>().inner().clone();
    let ctx = Arc::new(Ctx::window(sink(app), events));
    let svc = Arc::new(app.state::<Service>().inner().clone());
    std::thread::spawn(move || http::serve(server, svc, ctx));
}

pub fn start() {
    // `pipeline api`: the URL of the open app's commands, from server.json; nothing else starts
    if std::env::args().nth(1).as_deref() == Some("api") {
        match settings_path().and_then(|p| http::running_url(&p)) {
            Some(url) => {
                println!("{url}");
                std::process::exit(0)
            }
            None => {
                eprintln!(
                    "Pipeline is not open: open the app, then ask again (its commands are served only while it is open)"
                );
                std::process::exit(1)
            }
        }
    }
    tauri::Builder::default()
        // first, so a second launch hands over its arguments before anything else starts
        .plugin(tauri_plugin_single_instance::init(|app, argv, cwd| {
            take_show(app, &argv, Path::new(&cwd));
        }))
        .plugin(tauri_plugin_dialog::init())
        .setup(|app| {
            // settings.json in the app's config folder (macOS: ~/Library/Application Support/<identifier>/)
            let dir = app.path().app_config_dir()?;
            let svc = Service::new(dir.join("settings.json"))
                .map_err(|e| -> Box<dyn std::error::Error> { e.into() })?
                // new sets go where the person can find them
                .with_sets_home(app.path().home_dir()?.join(sets::HOME_FOLDER));
            let settings = svc.settings_path().to_path_buf();
            app.manage(svc);
            app.manage(Arc::new(Events::default()));
            listen(app.handle(), &settings);
            let argv: Vec<String> = std::env::args().collect();
            let cwd = std::env::current_dir().unwrap_or_default();
            take_show(app.handle(), &argv, &cwd);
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
            running,
            list_versions,
            read_version,
            make_version,
            stop_make,
            try_again,
            waiting_makes,
            remove_waiting,
            start_waiting,
            making,
            accept_version,
            unaccept_version,
            go_back_to_version,
            set_brief,
            list_set,
            read_height,
            set_height,
            write_files,
            read_set,
            create_set,
            list_sets,
            open_set,
            last_place,
            start_make_from_file,
            pick_drawing,
            draw_more,
            stop_picking,
            list_models,
            read_licence,
            licences_due,
            read_hardware,
            dismiss_hardware,
            accept_licences,
            open_licence_page,
            open_claude_page,
            install_models,
            cancel_install,
            pending_show,
            dismiss_show,
            pending_presentations,
            read_presentation,
            dismiss_presentation,
            list_presentations,
            read_measured,
            person_mark,
            person_say,
            person_change,
            person_answer,
            set_typing,
            open_files,
            edit_list,
            edit_close
        ])
        .build(tauri::generate_context!())
        .expect("error while starting the Pipeline app")
        .run(|app, ev| {
            // a make runs in its own process group and would go on without the app
            if let tauri::RunEvent::Exit = ev {
                let svc = app.state::<Service>();
                http::remove_server_file(svc.settings_path());
                svc.close();
            }
        });
}
