//! The dev bridge: the app's commands over HTTP on 127.0.0.1, for running the web front end in a browser during
//! development (and for headless screenshots). It calls the same `Service` the Tauri shell calls.
//!
//!   pipeline-bridge --port 5288 --settings FILE [--asset DIR] [--allow-accept] [--pretend-hardware MAC]
//!
//! `--pretend-hardware` makes `read_hardware` answer for a made-up Mac (`m1-16`, `m3-pro-36`, `m-64`, `m-128`, `intel`,
//! `low-disk`, `old-macos`, `many`, or JSON such as `{"memory_gb": 24}`; hardware.rs `Pretend`), for shots and tests.
//! Like `--allow-accept` it is refused on the real app settings. The app window has no such switch.
//!
//! `--allow-accept` serves `accept_licences` (otherwise refused): only for tests and proofs on a scratch settings
//! folder. The bridge will not start with it on the real app settings file, nor on any path with a `dev.pipeline.app`
//! folder in it, so this bridge never writes the user's real `licences-accepted.json` (docs/generator.md 5.2). It is a
//! guard against a mistake, not a lock: the file is the user's own, and any program they run could write it.
//!
//!   POST /api/<command>     JSON arguments in, JSON result out ({"error": "..."} with status 400 on failure)
//!   GET  /api/file?rel=R[&asset=DIR]  a file inside the open asset folder (or inside DIR)
//!   POST /api/upload?name=N   the body is a file picked or dropped in the browser, which has no path: it is written under
//!                             `picked/` beside the settings file and the answer is {"path"}. The app window has no such
//!                             route: there the Mac's own picker and the window drop give the path.
//!   GET  /api/events?after=N[&channels=C]  events after sequence N (waits up to 2 s for one; wait=0 answers at
//!                             once), as {"events": [{"seq", "channel", "event"}], "next": M}; channel is the Tauri
//!                             event name: "run-event", "version-event", "show", "model-event", "line-event" or "height-event". Only run events unless
//!                             `channels=all` or a comma list asks for more.
//!
//! `POST /api/show {"args": ["show", "<asset>", "--before", "4"], "cwd": "..."}` is what the app's single-instance
//! handoff does with a second launch's arguments (`pipeline show ...`); `{"asset", "before", "now", "by"}` works too.
//!
//! Only for development: it listens on loopback only and has no sign-in. It sends no CORS headers, so other sites
//! cannot read its answers; and it answers 403 to a request whose Host is not a loopback name (DNS rebinding) or
//! whose Origin is not a loopback page (another site's simple POST, which a browser sends without asking first).
use pipeline_app_core::hardware::Pretend;
use pipeline_app_core::height::HeightEvent;
use pipeline_app_core::install::ModelEvent;
use pipeline_app_core::licences::Agreed;
use pipeline_app_core::line::Waiting;
use pipeline_app_core::make::MakeRequest;
use pipeline_app_core::runner::{RunEvent, Sink};
use pipeline_app_core::service::{RunRequest, Service};
use pipeline_app_core::settings::Settings;
use pipeline_app_core::show::{ShowArgs, ShowRequest};
use pipeline_app_core::versions::VersionEvent;
use serde_json::{Value, json};
use std::path::PathBuf;
use std::sync::{Arc, Condvar, Mutex};
use std::time::Duration;
use tiny_http::{Header, Method, Request, Response, Server};

#[derive(Default)]
struct Queue {
    events: Mutex<Vec<(u64, &'static str, Value)>>,
    signal: Condvar,
}

impl Queue {
    fn push(&self, channel: &'static str, v: Value) {
        let mut q = self.events.lock().unwrap();
        let seq = q.last().map(|(s, _, _)| s + 1).unwrap_or(1);
        q.push((seq, channel, v));
        self.signal.notify_all();
    }

    fn after(&self, after: u64, wait: Duration) -> (Vec<Value>, u64) {
        let mut q = self.events.lock().unwrap();
        if q.last().is_none_or(|(s, _, _)| *s <= after) {
            q = self.signal.wait_timeout(q, wait).unwrap().0;
        }
        let evs: Vec<Value> = q
            .iter()
            .filter(|(s, _, _)| *s > after)
            .map(|(s, c, e)| json!({"seq": s, "channel": c, "event": e}))
            .collect();
        (evs, q.last().map(|(s, _, _)| *s).unwrap_or(0).max(after))
    }
}

impl Sink for Queue {
    fn emit(&self, ev: RunEvent) {
        self.push("run-event", json!(ev));
    }
    fn version(&self, ev: VersionEvent) {
        self.push("version-event", json!(ev));
    }
    fn show(&self, req: &ShowRequest) {
        self.push("show", json!(req));
    }
    fn model(&self, ev: ModelEvent) {
        self.push("model-event", json!(ev));
    }
    fn height(&self, ev: HeightEvent) {
        self.push("height-event", json!(ev));
    }
    fn line(&self, waiting: &[Waiting]) {
        self.push("line-event", json!(waiting));
    }
}

/// The real app's settings file: `~/Library/Application Support/dev.pipeline.app/settings.json`.
fn real_settings(home: &std::path::Path) -> PathBuf {
    home.join("Library/Application Support/dev.pipeline.app/settings.json")
}

/// The app's own folder name. No settings path with it anywhere may be used with --allow-accept.
const APP_FOLDER: &str = "dev.pipeline.app";

/// This account's home folder, from the user database: HOME is only a variable, and another value would move what
/// "the app's own settings" means.
fn account_home() -> Option<PathBuf> {
    use std::os::unix::ffi::OsStrExt;
    let mut buf = vec![0 as libc::c_char; 16384];
    let mut pw: libc::passwd = unsafe { std::mem::zeroed() };
    let mut found: *mut libc::passwd = std::ptr::null_mut();
    // SAFETY: every pointer is to a live local of the size given; pw's strings point into buf, read before it drops
    unsafe {
        let code = libc::getpwuid_r(
            libc::getuid(),
            &mut pw,
            buf.as_mut_ptr(),
            buf.len(),
            &mut found,
        );
        if code != 0 || found.is_null() || pw.pw_dir.is_null() {
            return None;
        }
        let dir = std::ffi::CStr::from_ptr(pw.pw_dir).to_bytes();
        (!dir.is_empty()).then(|| PathBuf::from(std::ffi::OsStr::from_bytes(dir)))
    }
}

/// `path` as it resolves on disk: its deepest existing folder canonical, then the parts that do not exist yet.
fn resolve(path: &std::path::Path) -> PathBuf {
    let path = std::path::absolute(path).unwrap_or_else(|_| path.to_path_buf());
    for up in path.ancestors() {
        if let Ok(p) = up.canonicalize() {
            return match path.strip_prefix(up) {
                Ok(rest) if !rest.as_os_str().is_empty() => p.join(rest),
                _ => p,
            };
        }
    }
    path
}

/// Refuse --allow-accept on the real app settings, on a settings file in the real app's folder, and on any path with
/// a folder of the app's name in it, as given or as it resolves on disk.
fn accept_allowed_for(settings: &std::path::Path, home: &std::path::Path) -> Result<(), String> {
    let real = resolve(&real_settings(home));
    let real_dir = real.parent().map(PathBuf::from).unwrap_or_default();
    let mine = resolve(settings);
    let named = |p: &std::path::Path| {
        p.components()
            .any(|c| c.as_os_str().eq_ignore_ascii_case(APP_FOLDER))
    };
    if mine == real || mine.parent() == Some(real_dir.as_path()) || named(settings) || named(&mine)
    {
        return Err(format!(
            "--allow-accept is only for a scratch settings folder, never the app's own ({})",
            real_dir.display()
        ));
    }
    Ok(())
}

fn arg(args: &[String], name: &str) -> Option<String> {
    args.iter()
        .position(|a| a == name)
        .and_then(|i| args.get(i + 1))
        .cloned()
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let port: u16 = arg(&args, "--port")
        .and_then(|p| p.parse().ok())
        .unwrap_or(5288);
    let Some(settings) = arg(&args, "--settings").map(PathBuf::from) else {
        eprintln!(
            "usage: pipeline-bridge --port N --settings FILE [--asset DIR] [--allow-accept] [--pretend-hardware MAC]"
        );
        std::process::exit(2);
    };
    let allow_accept = args.iter().any(|a| a == "--allow-accept");
    if allow_accept {
        let Some(home) = account_home() else {
            eprintln!(
                "--allow-accept: this account has no home folder to check the settings path against"
            );
            std::process::exit(2);
        };
        if let Err(e) = accept_allowed_for(&settings, &home) {
            eprintln!("{e}");
            std::process::exit(2);
        }
    }
    let pretend = arg(&args, "--pretend-hardware").map(|p| {
        let home = account_home().unwrap_or_default();
        if let Err(e) = accept_allowed_for(&settings, &home) {
            eprintln!("{}", e.replace("--allow-accept", "--pretend-hardware"));
            std::process::exit(2);
        }
        Pretend::parse(&p).unwrap_or_else(|e| {
            eprintln!("{e}");
            std::process::exit(2)
        })
    });
    let mut svc = Service::new(settings).unwrap_or_else(|e| {
        eprintln!("{e}");
        std::process::exit(2)
    });
    if let Some(p) = pretend {
        svc = svc.with_pretend_hardware(p);
    }
    let svc = Arc::new(svc);
    if let Some(a) = arg(&args, "--asset")
        && let Err(e) = svc.open_asset(&a)
    {
        eprintln!("{e}");
        std::process::exit(2);
    }
    let queue = Arc::new(Queue::default());
    let server = Server::http(("127.0.0.1", port)).unwrap_or_else(|e| {
        eprintln!("port {port}: {e}");
        std::process::exit(2)
    });
    eprintln!(
        "pipeline-bridge on http://127.0.0.1:{port} (settings {})",
        svc.settings_path().display()
    );
    for req in server.incoming_requests() {
        let (svc, queue) = (svc.clone(), queue.clone());
        std::thread::spawn(move || handle(req, &svc, &queue, allow_accept));
    }
}

fn json_response(status: u16, v: &Value) -> Response<std::io::Cursor<Vec<u8>>> {
    Response::from_data(serde_json::to_vec(v).unwrap())
        .with_status_code(status)
        .with_header(Header::from_bytes("Content-Type", "application/json").unwrap())
}

fn query(url: &str, key: &str) -> Option<String> {
    let q = url.split_once('?')?.1;
    q.split('&').find_map(|kv| {
        kv.split_once('=')
            .filter(|(k, _)| *k == key)
            .map(|(_, v)| decode(v))
    })
}

/// Percent-decoding for a query value.
fn decode(s: &str) -> String {
    let b = s.as_bytes();
    let mut out = vec![];
    let mut i = 0;
    while i < b.len() {
        match b[i] {
            b'%' if i + 2 < b.len() => match u8::from_str_radix(&s[i + 1..i + 3], 16) {
                Ok(v) => {
                    out.push(v);
                    i += 3;
                    continue;
                }
                Err(_) => out.push(b'%'),
            },
            b'+' => out.push(b' '),
            c => out.push(c),
        }
        i += 1;
    }
    String::from_utf8_lossy(&out).into_owned()
}

fn mime(rel: &str) -> &'static str {
    match rel.rsplit('.').next().unwrap_or("") {
        "png" => "image/png",
        "jpg" | "jpeg" => "image/jpeg",
        "glb" => "model/gltf-binary",
        "json" => "application/json",
        _ => "application/octet-stream",
    }
}

/// A loopback host name, with or without a port: `127.0.0.1:5288`, `localhost`, `[::1]:5287`.
fn loopback_host(h: &str) -> bool {
    let name = if let Some(rest) = h.strip_prefix('[') {
        match rest.split_once(']') {
            Some((n, port)) if port.is_empty() || port.starts_with(':') => n,
            _ => return false,
        }
    } else {
        h.split_once(':').map_or(h, |(n, _)| n)
    };
    matches!(
        name.to_ascii_lowercase().as_str(),
        "127.0.0.1" | "localhost" | "::1"
    )
}

/// Who may call: the Host must be a loopback name, and an Origin, when the browser sends one, a loopback page
/// (the Vite dev server). Scripts and curl send no Origin.
fn allowed(host: Option<&str>, origin: Option<&str>) -> bool {
    let host_ok = host.is_some_and(loopback_host);
    let origin_ok = match origin {
        None => true,
        Some(o) => o
            .strip_prefix("http://")
            .or_else(|| o.strip_prefix("https://"))
            .is_some_and(|h| !h.contains('/') && loopback_host(h)),
    };
    host_ok && origin_ok
}

fn header<'a>(req: &'a Request, name: &str) -> Option<&'a str> {
    req.headers()
        .iter()
        .find(|h| h.field.as_str().as_str().eq_ignore_ascii_case(name))
        .map(|h| h.value.as_str())
}

fn handle(mut req: Request, svc: &Service, queue: &Arc<Queue>, allow_accept: bool) {
    if !allowed(header(&req, "Host"), header(&req, "Origin")) {
        let _ = req.respond(json_response(
            403,
            &json!({"error": "the dev bridge answers only pages on this machine"}),
        ));
        return;
    }
    let url = req.url().to_string();
    let path = url.split('?').next().unwrap_or("").to_string();
    let resp = match (req.method().clone(), path.as_str()) {
        (Method::Get, "/api/file") => {
            let rel = query(&url, "rel").unwrap_or_default();
            match svc.read_asset_file(query(&url, "asset").as_deref(), &rel) {
                Ok(b) => {
                    let r = Response::from_data(b)
                        .with_header(Header::from_bytes("Content-Type", mime(&rel)).unwrap());
                    let _ = req.respond(r);
                    return;
                }
                Err(e) => json_response(404, &json!({"error": e})),
            }
        }
        (Method::Get, "/api/events") => {
            let after = query(&url, "after")
                .and_then(|a| a.parse().ok())
                .unwrap_or(0);
            // wait=0 answers at once (the client's first poll, which only learns where the queue is)
            let wait = if query(&url, "wait").as_deref() == Some("0") {
                0
            } else {
                2
            };
            // run events only, unless `channels=all` or a list (`channels=run-event,version-event,show`)
            let want = query(&url, "channels").unwrap_or_else(|| "run-event".into());
            let (events, next) = queue.after(after, Duration::from_secs(wait));
            let events: Vec<Value> = events
                .into_iter()
                .filter(|e| {
                    want == "all" || want.split(',').any(|c| e["channel"].as_str() == Some(c))
                })
                .collect();
            json_response(200, &json!({"events": events, "next": next}))
        }
        (Method::Post, "/api/upload") => {
            let mut body = vec![];
            let r = req
                .as_reader()
                .read_to_end(&mut body)
                .map_err(|e| e.to_string())
                .and_then(|_| {
                    let name = query(&url, "name").unwrap_or_default();
                    keep_picked(svc.settings_path(), &name, &body)
                });
            match r {
                Ok(p) => json_response(200, &json!({"path": p})),
                Err(e) => json_response(400, &json!({"error": e})),
            }
        }
        (Method::Post, p) if p.starts_with("/api/") => {
            let mut body = String::new();
            let _ = req.as_reader().read_to_string(&mut body);
            let a: Value = serde_json::from_str(&body).unwrap_or(json!({}));
            match command(&p[5..], &a, svc, queue, allow_accept) {
                Ok(v) => json_response(200, &v),
                Err(e) => json_response(400, &json!({"error": e})),
            }
        }
        _ => json_response(404, &json!({"error": format!("no such route: {path}")})),
    };
    let _ = req.respond(resp);
}

/// A picked file's bytes, in a folder of its own under `picked/` beside the settings file, so it keeps its name.
fn keep_picked(settings: &std::path::Path, name: &str, body: &[u8]) -> Result<PathBuf, String> {
    let name = std::path::Path::new(name)
        .file_name()
        .filter(|n| !n.to_string_lossy().starts_with('.'))
        .ok_or("a file name is needed")?;
    let all = settings.with_file_name("picked");
    for i in 1.. {
        let dir = all.join(i.to_string());
        std::fs::create_dir_all(&all).map_err(|e| format!("{}: {e}", all.display()))?;
        match std::fs::create_dir(&dir) {
            Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => continue,
            r => r.map_err(|e| format!("{}: {e}", dir.display()))?,
        }
        let p = dir.join(name);
        std::fs::write(&p, body).map_err(|e| format!("{}: {e}", p.display()))?;
        return Ok(p);
    }
    unreachable!()
}

fn n(a: &Value, k: &str) -> Result<u32, String> {
    a[k].as_u64()
        .and_then(|n| u32::try_from(n).ok())
        .ok_or_else(|| format!("{k} must be a version number"))
}

fn to<T: serde::Serialize>(r: Result<T, String>) -> Result<Value, String> {
    r.and_then(|v| serde_json::to_value(v).map_err(|e| e.to_string()))
}

fn command(
    name: &str,
    a: &Value,
    svc: &Service,
    queue: &Arc<Queue>,
    allow_accept: bool,
) -> Result<Value, String> {
    let s = |k: &str| a[k].as_str().unwrap_or("").to_string();
    match name {
        "get_settings" => to(Ok(svc.get_settings())),
        "save_settings" => {
            let st: Settings =
                serde_json::from_value(a["settings"].clone()).map_err(|e| e.to_string())?;
            to(svc.save_settings(st))
        }
        "open_asset" => to(svc.open_asset(&s("path"))),
        "asset_state" => to(svc.asset_state()),
        "list_files" => to(svc.list_files(&s("sub"))),
        "plan_run" | "run" => {
            let r: RunRequest =
                serde_json::from_value(a["request"].clone()).map_err(|e| e.to_string())?;
            if name == "plan_run" {
                to(svc
                    .plan(&r)
                    .map(|p| p.iter().map(|c| c.line()).collect::<Vec<_>>()))
            } else {
                to(svc.run(&r, queue.clone()))
            }
        }
        "cancel_run" => to(svc.cancel_run(a["run"].as_u64().unwrap_or(0))),
        "running" => to(Ok(svc.runner.running())),
        "list_versions" => to(svc.list_versions(&s("asset"))),
        "read_version" => to(svc.read_version(&s("asset"), n(a, "n")?)),
        "make_version" => {
            let r: MakeRequest = serde_json::from_value(a.clone()).map_err(|e| e.to_string())?;
            to(svc.make_version(&r, queue.clone()))
        }
        "stop_make" => to(svc.stop_make()),
        "making" => to(Ok(svc.making())),
        "try_again" => to(svc.try_again(&s("asset"), n(a, "n")?, queue.clone())),
        "waiting_makes" => to(Ok(svc.waiting_makes())),
        "remove_waiting" => to(svc.remove_waiting(&s("id"), queue.clone())),
        "start_waiting" => to(svc.start_waiting(a["id"].as_str(), queue.clone())),
        "accept_version" => to(svc.accept_version(&s("asset"), n(a, "n")?, queue.clone())),
        "unaccept_version" => to(svc.unaccept_version(&s("asset"), n(a, "n")?, queue.clone())),
        "go_back_to_version" => to(svc.go_back_to_version(&s("asset"), n(a, "n")?, queue.clone())),
        "set_brief" => to(svc.set_brief(&s("set"), &s("text"))),
        "list_set" => {
            svc.guess_heights(&s("set"), queue.clone());
            to(svc.list_set(&s("set")))
        }
        "read_height" => to(svc.read_height(&s("asset"))),
        "set_height" => {
            let m = a["metres"].as_f64().ok_or("metres must be a number")?;
            to(svc.set_height(&s("asset"), m, queue.clone()))
        }
        "write_files" => to(svc.write_files(&s("asset"), n(a, "n")?, queue.clone())),
        // says where they are; only the window opens a folder
        "open_files" => svc
            .files_folder(&s("asset"), n(a, "n")?, a["engine"].as_str())
            .map(|p| json!({"folder": p.display().to_string(), "opened": false})),
        "read_set" => to(svc.read_set(&s("set"))),
        "create_set" => to(svc.create_set(a["name"].as_str())),
        "list_sets" => to(Ok(svc.list_sets())),
        "open_set" => to(svc.open_set(&s("path"))),
        "last_place" => to(Ok(svc.last_place())),
        "start_make_from_file" => to(svc.start_make_from_file(
            &s("path"),
            a["set"].as_str(),
            a.get("size").filter(|v| !v.is_null()),
            queue.clone(),
        )),
        "show" => {
            if let Some(args) = a["args"].as_array() {
                // the handoff's argv: the program name first, as a second launch would have it
                let argv: Vec<String> = std::iter::once("pipeline".to_string())
                    .chain(args.iter().filter_map(|x| x.as_str().map(str::to_string)))
                    .collect();
                let cwd = a["cwd"]
                    .as_str()
                    .map(PathBuf::from)
                    .unwrap_or_else(|| std::env::current_dir().unwrap_or_default());
                to(svc
                    .show_argv(&argv, &cwd, queue.as_ref())
                    .and_then(|r| r.ok_or_else(|| "not a show command".to_string())))
            } else {
                let args: ShowArgs =
                    serde_json::from_value(a.clone()).map_err(|e| e.to_string())?;
                to(svc.show(&args, queue.as_ref()))
            }
        }
        "list_models" => to(svc.list_models()),
        "read_hardware" => to(svc.read_hardware()),
        "dismiss_hardware" => to(svc.dismiss_hardware(&s("key"))),
        "read_licence" => to(svc.read_licence(&s("id"))),
        "licences_due" => to(svc.licences_due()),
        "accept_licences" => {
            if !allow_accept {
                return Err(
                    "the dev bridge does not accept licences (start it with --allow-accept on a scratch settings folder)"
                        .into(),
                );
            }
            let list: Vec<Agreed> = serde_json::from_value(a["licences"].clone())
                .map_err(|e| format!("licences: {e}"))?;
            to(svc.accept_licences(&list, queue.clone()))
        }
        "install_models" => {
            let ids: Vec<String> =
                serde_json::from_value(a["ids"].clone()).map_err(|e| format!("ids: {e}"))?;
            to(svc.install_models(&ids, queue.clone()))
        }
        "cancel_install" => to(svc.cancel_install(&s("id"))),
        "pending_show" => to(Ok(svc.pending_show())),
        "dismiss_show" => {
            // the id is a string; a number is taken too
            let id = match &a["id"] {
                Value::Number(n) => n.to_string(),
                v => v.as_str().unwrap_or("").to_string(),
            };
            to(svc.dismiss_show(&id))
        }
        "set_typing" => {
            svc.set_typing(a["typing"].as_bool().unwrap_or(false));
            to(Ok(()))
        }
        _ => Err(format!("no such command: {name}")),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn allow_accept_never_on_the_real_settings() {
        let d = tempfile::tempdir().unwrap();
        let home = d.path().join("home");
        let real = real_settings(&home);
        std::fs::create_dir_all(real.parent().unwrap()).unwrap();
        assert!(accept_allowed_for(&real, &home).is_err());
        // not yet written, through a symlink, or another file in that folder: still refused
        let link = d.path().join("link");
        std::os::unix::fs::symlink(real.parent().unwrap(), &link).unwrap();
        assert!(accept_allowed_for(&link.join("settings.json"), &home).is_err());
        assert!(accept_allowed_for(&real.with_file_name("other.json"), &home).is_err());
        std::fs::write(&real, "{}").unwrap();
        assert!(accept_allowed_for(&real, &home).is_err());
        // a scratch folder is fine
        let scratch = d.path().join("scratch");
        std::fs::create_dir_all(&scratch).unwrap();
        accept_allowed_for(&scratch.join("settings.json"), &home).unwrap();
        accept_allowed_for(&scratch.join("not/there/yet/settings.json"), &home).unwrap();
        // a folder of the app's name is refused wherever it is, whatever home is believed to be, in any case
        let other = d.path().join("elsewhere/Dev.Pipeline.App/settings.json");
        assert!(accept_allowed_for(&other, &home).is_err());
        assert!(accept_allowed_for(&real, &scratch).is_err(), "another home");
        assert!(accept_allowed_for(&link.join("settings.json"), &scratch).is_err());
    }

    #[test]
    fn the_home_folder_is_the_accounts() {
        let h = account_home().unwrap();
        assert!(h.is_absolute() && h.is_dir());
    }

    /// The model commands over the bridge: list, read, accept (only with --allow-accept), install refused without an
    /// accept, the model-event channel.
    #[test]
    fn models_over_the_bridge() {
        let d = tempfile::tempdir().unwrap();
        let repo = d.path().join("repo");
        std::fs::create_dir_all(repo.join("bin")).unwrap();
        std::fs::create_dir_all(repo.join("stages")).unwrap();
        std::fs::create_dir_all(repo.join("licences")).unwrap();
        std::fs::write(repo.join("bin/make-asset"), "#!/bin/sh\n").unwrap();
        let text = "Test terms.\n";
        std::fs::write(repo.join("licences/t.txt"), text).unwrap();
        let lic_sha = pipeline_app_core::models::sha256_hex(text.as_bytes());
        let file = b"weights";
        let file_sha = pipeline_app_core::models::sha256_hex(file);
        // the file is already on this Mac in a search folder, so the install adopts it with no download
        let found = d.path().join("found");
        std::fs::create_dir_all(&found).unwrap();
        std::fs::write(found.join("w.gguf"), file).unwrap();
        std::fs::write(
            repo.join("stages/models.json"),
            json!({"version": 1, "base_url": "https://huggingface.co", "models": [{
                "id": "dinov3", "name": "DINOv3 encoder", "for": "tests", "steps": ["generate"],
                "licence": {"name": "Test", "url": "https://example.org", "text": "licences/t.txt", "sha256": lic_sha},
                "accept": true,
                "files": [{"folder": "trellis-gguf", "dest": "w.gguf", "repo": "o/r",
                           "revision": "0123456789012345678901234567890123456789", "path": "w.gguf",
                           "size": 7, "sha256": file_sha}]}]})
            .to_string(),
        )
        .unwrap();
        let cfg = d.path().join("cfg/settings.json");
        let svc = Service::new(cfg.clone()).unwrap();
        svc.save_settings(Settings {
            pipeline: Some(repo.display().to_string()),
            model_search: vec![found.display().to_string()],
            ..Default::default()
        })
        .unwrap();
        let q = Arc::new(Queue::default());
        let l = command("list_models", &json!({}), &svc, &q, false).unwrap();
        assert_eq!(l[0]["id"], "dinov3");
        assert_eq!(l[0]["state"], "missing");
        assert_eq!(l[0]["accept_valid"], false);
        assert_eq!(l[0]["licence"]["text"], text);
        assert_eq!(l[0]["size_bytes"], 7);
        let r = command("read_licence", &json!({"id": "dinov3"}), &svc, &q, false).unwrap();
        assert_eq!(
            (r["text"].as_str(), r["sha256"].as_str()),
            (Some(text), Some(lic_sha.as_str()))
        );
        let due = || {
            command("licences_due", &json!({}), &svc, &q, false).unwrap()["models"]
                .as_array()
                .unwrap()
                .iter()
                .map(|m| m["id"].clone())
                .collect::<Value>()
        };
        assert_eq!(due(), json!(["dinov3"]));
        // install refused before an accept; accept refused without --allow-accept
        assert!(
            command(
                "install_models",
                &json!({"ids": ["dinov3"]}),
                &svc,
                &q,
                false
            )
            .unwrap_err()
            .contains("accept its licence first")
        );
        assert!(
            command(
                "accept_licences",
                &json!({"licences": [{"id": "dinov3", "sha256": lic_sha}]}),
                &svc,
                &q,
                false
            )
            .unwrap_err()
            .contains("--allow-accept")
        );
        assert!(!cfg.with_file_name("licences-accepted.json").exists());
        assert!(
            command(
                "accept_licences",
                &json!({"licences": [{"id": "dinov3", "sha256": "0".repeat(64)}]}),
                &svc,
                &q,
                true
            )
            .is_err()
        );
        // before the accept, the files already here (by size) are said to be here, with nothing read or recorded
        let l = command("list_models", &json!({}), &svc, &q, false).unwrap();
        assert_eq!(l[0]["found_at"], found.display().to_string());
        assert_eq!(l[0]["state"], "missing");
        assert!(!cfg.with_file_name("models-installed.json").exists());
        let rec = command(
            "accept_licences",
            &json!({"licences": [{"id": "dinov3", "sha256": lic_sha}]}),
            &svc,
            &q,
            true,
        )
        .unwrap();
        assert_eq!(rec[0]["model"], "dinov3");
        assert_eq!(due(), json!([]), "nothing left to accept");
        // save_settings never touches the record
        let before = std::fs::read(cfg.with_file_name("licences-accepted.json")).unwrap();
        command(
            "save_settings",
            &json!({"settings": svc.get_settings()}),
            &svc,
            &q,
            false,
        )
        .unwrap();
        assert_eq!(
            std::fs::read(cfg.with_file_name("licences-accepted.json")).unwrap(),
            before
        );
        // the accept alone has the files already here checked and adopted: nothing to download
        wait("the check", || {
            command("list_models", &json!({}), &svc, &q, false).unwrap()[0]["state"] == "ready"
        });
        let l = command("list_models", &json!({}), &svc, &q, false).unwrap();
        assert_eq!(l[0]["found_at"], found.display().to_string());
        assert_eq!(l[0]["accept_valid"], true);
        let (evs, _) = q.after(0, Duration::from_millis(0));
        assert!(
            evs.iter()
                .any(|e| e["channel"] == "model-event" && e["event"]["state"] == "ready")
        );
        assert!(command("cancel_install", &json!({"id": "dinov3"}), &svc, &q, false).is_err());
    }

    #[test]
    fn a_picked_file_gets_a_path() {
        let d = tempfile::tempdir().unwrap();
        let st = d.path().join("settings.json");
        let a = keep_picked(&st, "my hen.png", b"1").unwrap();
        let b = keep_picked(&st, "../../my hen.png", b"2").unwrap();
        assert!(a.ends_with("picked/1/my hen.png") && b.ends_with("picked/2/my hen.png"));
        assert_eq!(std::fs::read(a).unwrap(), b"1");
        for bad in ["", "..", "a/..", ".hidden"] {
            assert!(keep_picked(&st, bad, b"").is_err(), "{bad}");
        }
    }

    #[test]
    fn decodes_query_values() {
        assert_eq!(decode("out%2Fhen.glb"), "out/hen.glb");
        assert_eq!(decode("a+b%20c"), "a b c");
        assert_eq!(decode("100%"), "100%");
        assert_eq!(
            query("/api/file?x=1&rel=render%2Fa.png", "rel").as_deref(),
            Some("render/a.png")
        );
    }

    #[test]
    fn only_loopback_pages_may_call() {
        let ok = |h: Option<&str>, o: Option<&str>| allowed(h, o);
        assert!(ok(Some("127.0.0.1:5288"), None));
        assert!(ok(Some("localhost:5287"), Some("http://localhost:5287")));
        assert!(ok(Some("127.0.0.1:5288"), Some("http://127.0.0.1:5287")));
        assert!(ok(Some("[::1]:5288"), Some("http://[::1]:5287")));
        // another site's page, a sandboxed frame, DNS rebinding, no Host
        assert!(!ok(Some("127.0.0.1:5288"), Some("https://evil.example")));
        assert!(!ok(
            Some("127.0.0.1:5288"),
            Some("http://localhost.evil.example")
        ));
        assert!(!ok(Some("127.0.0.1:5288"), Some("null")));
        assert!(!ok(Some("evil.example:5288"), None));
        assert!(!ok(Some("[::1]x"), None));
        assert!(!ok(None, None));
    }

    fn wait(what: &str, f: impl Fn() -> bool) {
        let t = std::time::Instant::now();
        while !f() {
            assert!(t.elapsed() < Duration::from_secs(10), "timed out: {what}");
            std::thread::sleep(Duration::from_millis(20));
        }
    }

    /// The new commands, through the bridge's own dispatch, as the browser calls them: a make into Version 1 with a
    /// fake make-asset, accept it, the set's brief and lineup, the Make field, and `pipeline show` with the typing
    /// hold.
    #[test]
    fn versions_sets_and_show_over_the_bridge() {
        let d = tempfile::tempdir().unwrap();
        let repo = d.path().join("repo");
        std::fs::create_dir_all(repo.join("bin")).unwrap();
        std::fs::create_dir_all(repo.join("stages")).unwrap();
        std::fs::write(
            repo.join("stages/flow.json"),
            r#"{"stem": null, "faces": 1107}"#,
        )
        .unwrap();
        std::fs::write(
            repo.join("bin/make-asset"),
            "#!/bin/sh\nwhile [ $# -gt 0 ]; do [ \"$1\" = --out ] && out=$2; shift; done\n\
             echo '+ sculta reduce x'; echo '  ok    a'; echo hen > \"$out/hen.glb\"\n",
        )
        .unwrap();
        let set = d.path().join("birds");
        let hen = set.join("hen");
        std::fs::create_dir_all(&hen).unwrap();
        std::fs::write(hen.join("settings.json"), r#"{"stem": "hen"}"#).unwrap();
        let svc = Service::new(d.path().join("settings.json")).unwrap();
        svc.save_settings(Settings {
            pipeline: Some(repo.display().to_string()),
            py: Some("/bin/sh".into()),
            note_agent: Some("off".into()),
            ..Default::default()
        })
        .unwrap();
        let q = Arc::new(Queue::default());
        let call = |name: &str, a: Value| command(name, &a, &svc, &q, false);
        let h = hen.display().to_string();

        let made = call("make_version", json!({"asset": h})).unwrap();
        assert_eq!((&made["n"], &made["waits"]), (&json!(1), &Value::Null));
        let more = call("make_version", json!({"asset": h})).unwrap();
        assert_eq!((&more["n"], &more["waits"]), (&Value::Null, &json!("1")));
        let l = call("waiting_makes", json!({})).unwrap();
        assert_eq!((&l[0]["asset"], &l[0]["held"]), (&json!(h), &json!(false)));
        call("remove_waiting", json!({"id": "1"})).unwrap();
        assert_eq!(call("waiting_makes", json!({})).unwrap(), json!([]));
        assert!(call("start_waiting", json!({})).is_err());
        assert!(call("try_again", json!({"asset": h, "n": 9})).is_err());
        wait("the make", || call("making", json!({})).unwrap().is_null());
        let l = call("list_versions", json!({"asset": h})).unwrap();
        assert_eq!(l[0]["state"], "done");
        assert_eq!(l[0]["dir"], "takes/1");
        assert_eq!(l[0]["checks"]["ok"], 1);
        let v = call("read_version", json!({"asset": h, "n": 1})).unwrap();
        assert_eq!(v["outputs"]["stem"], "hen");
        assert!(call("read_version", json!({"asset": h, "n": 2})).is_err());
        assert_eq!(
            call("accept_version", json!({"asset": h, "n": 1})).unwrap()["accepted"],
            true
        );
        // the bridge says where the game files are and opens nothing
        let files = |e: Value| call("open_files", json!({"asset": h, "n": 1, "engine": e}));
        assert!(
            files(json!("roblox"))
                .unwrap_err()
                .contains("not on this Mac any more")
        );
        std::fs::create_dir_all(format!("{h}/takes/1/export/hen/roblox")).unwrap();
        let r = files(json!("roblox")).unwrap();
        assert!(
            r["folder"]
                .as_str()
                .unwrap()
                .ends_with("takes/1/export/hen/roblox")
        );
        assert_eq!(r["opened"], false);
        assert!(
            files(Value::Null).unwrap()["folder"]
                .as_str()
                .unwrap()
                .ends_with("export/hen")
        );
        assert!(
            files(json!("../.."))
                .unwrap_err()
                .starts_with("no such engine")
        );

        call(
            "set_brief",
            json!({"set": set, "text": "farmyard, chalky reds"}),
        )
        .unwrap();
        assert_eq!(
            call("read_set", json!({"set": set})).unwrap()["brief"],
            "farmyard, chalky reds"
        );
        // read_file reaches another asset folder for the lineup, never just any folder
        assert!(svc.read_asset_file(Some(&h), "takes/1/hen.glb").is_ok());
        assert!(
            svc.read_asset_file(Some(&set.display().to_string()), "set.json")
                .unwrap_err()
                .starts_with("not an asset folder")
        );
        let lineup = call("list_set", json!({"set": set})).unwrap();
        assert_eq!(lineup[0]["accepted_model"], "takes/1/hen.glb");
        assert_eq!(
            (lineup[0]["accepted"].clone(), lineup[0]["state"].clone()),
            (json!(1), json!("done"))
        );

        let words = call(
            "start_make_from_file",
            json!({"path": "a rusty lantern", "set": set}),
        )
        .unwrap();
        // words need the generator's models: this checkout has no model list, so the answer says so
        assert_eq!(words["ok"], false);
        assert!(
            words["message"].as_str().unwrap().contains("models.json"),
            "{words}"
        );
        assert_eq!(words["needs"], json!([]));
        assert!(!set.join("a-rusty-lantern").exists());

        // sets: a new one in the sets folder (here beside the settings), the known ones, opening one, the last place
        let new = call("create_set", json!({})).unwrap();
        assert_eq!(new["name"], "My set");
        assert!(d.path().join("sets/My set/set.json").is_file());
        let o = call("open_set", json!({"path": h})).unwrap();
        assert!(o["asset"].as_str().unwrap().ends_with("birds/hen"));
        let l = call("list_sets", json!({})).unwrap();
        assert_eq!(
            (l[0]["name"].clone(), l[1]["name"].clone()),
            (json!("birds"), json!("My set"))
        );
        let last = call("last_place", json!({})).unwrap();
        assert_eq!(
            (last["asset"].clone(), last["set"].clone()),
            (Value::Null, o["path"].clone())
        );

        // go back to Version 1: a new version, marked; accept it, then undo: the lineup falls back to Version 1
        let back = call("go_back_to_version", json!({"asset": h, "n": 1})).unwrap();
        assert_eq!(
            (back["n"].clone(), back["went_back_to"].clone()),
            (json!(2), json!(1))
        );
        let l = call("list_versions", json!({"asset": h})).unwrap();
        assert_eq!(l.as_array().unwrap().len(), 2);
        assert!(l[0].get("went_back_to").is_none());
        let v = call("read_version", json!({"asset": h, "n": 2})).unwrap();
        assert_eq!(v["outputs"]["model"]["rel"], "takes/2/hen.glb");
        let accepted = || call("list_set", json!({"set": set})).unwrap()[0]["accepted"].clone();
        assert_eq!(accepted(), 1);
        assert!(call("unaccept_version", json!({"asset": h, "n": 2})).is_err());
        call("accept_version", json!({"asset": h, "n": 2})).unwrap();
        assert_eq!(accepted(), 2);
        assert_eq!(
            call("unaccept_version", json!({"asset": h, "n": 2})).unwrap()["accepted"],
            false
        );
        assert_eq!(accepted(), 1);
        call("unaccept_version", json!({"asset": h, "n": 1})).unwrap();
        assert_eq!(accepted(), Value::Null);
        std::fs::remove_dir_all(hen.join("takes/2")).unwrap();

        // its real height: guessed when the set was listed (no agent here: from the built-in list), then the person's
        let height = || call("read_height", json!({"asset": h})).unwrap();
        wait("the guess", || height()["metres"] == 0.45);
        let piece = call("list_set", json!({"set": set})).unwrap()[0]["height"].clone();
        assert_eq!(
            piece,
            json!({"metres": 0.45, "by": "guess", "said_by": "Pipeline", "asking": false})
        );
        for bad in [json!("1 m"), Value::Null, json!(0), json!(5000)] {
            assert!(call("set_height", json!({"asset": h, "metres": bad})).is_err());
        }
        let mine = call("set_height", json!({"asset": h, "metres": 0.5})).unwrap();
        assert_eq!((&mine["metres"], &mine["by"]), (&json!(0.5), &json!("you")));
        let (events, _) = q.after(0, Duration::ZERO);
        let last = events.iter().rfind(|e| e["channel"] == "height-event");
        assert_eq!(last.unwrap()["event"]["height"]["metres"], 0.5);
        // its one engine folder here is empty: there is nothing to write, and it says so
        assert!(
            call("write_files", json!({"asset": h, "n": 1}))
                .unwrap_err()
                .contains("not on this Mac")
        );
        let l = call("list_versions", json!({"asset": h})).unwrap();
        assert_eq!(l[0]["files"], Value::Null);

        // pipeline show: comes forward, or waits while typing
        let r = call(
            "show",
            json!({"args": ["show", "hen", "--by", "Pipeline Lead"], "cwd": set}),
        )
        .unwrap();
        assert_eq!(
            (r["now"].clone(), r["held"].clone(), r["by"].clone()),
            (json!(1), json!(false), json!("Pipeline Lead"))
        );
        call("set_typing", json!({"typing": true})).unwrap();
        let held = call("show", json!({"asset": h, "now": 1})).unwrap();
        assert_eq!(held["held"], true);
        let pending = call("pending_show", json!({})).unwrap();
        assert_eq!(pending.as_array().unwrap().len(), 1);
        call("dismiss_show", json!({"id": held["id"]})).unwrap();
        assert_eq!(call("pending_show", json!({})).unwrap(), json!([]));
        assert!(call("show", json!({"args": ["show"]})).is_err());

        // the event queue carries each channel
        let (evs, _) = q.after(0, Duration::from_millis(0));
        let channels: std::collections::HashSet<_> = evs
            .iter()
            .map(|e| e["channel"].as_str().unwrap().to_string())
            .collect();
        for c in ["run-event", "version-event", "show"] {
            assert!(channels.contains(c), "{c}");
        }
        assert!(
            evs.iter()
                .any(|e| e["channel"] == "run-event" && e["event"]["n"] == 1)
        );
    }

    /// This Mac's hardware over the bridge: a made-up 16 GB M1 is warned, a dismissal is kept beside the scratch
    /// settings and holds, and without pretending the real Mac is read.
    #[test]
    fn hardware_over_the_bridge() {
        let d = tempfile::tempdir().unwrap();
        let cfg = d.path().join("cfg/settings.json");
        let q = Arc::new(Queue::default());
        let svc = Service::new(cfg.clone())
            .unwrap()
            .with_pretend_hardware(Pretend::parse("m1-16").unwrap());
        let r = command("read_hardware", &json!({}), &svc, &q, false).unwrap();
        assert_eq!(r["facts"]["chip_name"], "Apple M1");
        assert_eq!(r["warnings"][0]["kind"], "memory");
        assert_eq!(r["dismissed"], false);
        // nothing installed in a scratch folder, and no 8-bit copy saved there: something is still to get (files in
        // this Mac's Hugging Face cache count as found, so how much depends on the Mac)
        assert!(r["models_need"].as_u64().unwrap() >= 36_000_000_000);
        let key = r["key"].as_str().unwrap().to_string();
        let r = command("dismiss_hardware", &json!({"key": key}), &svc, &q, false).unwrap();
        assert_eq!(r["dismissed"], true);
        assert!(cfg.with_file_name("hardware-dismissed.json").is_file());
        assert!(command("dismiss_hardware", &json!({}), &svc, &q, false).is_err());
        // the same settings on another made-up Mac: the banner is back
        let other = Service::new(cfg.clone())
            .unwrap()
            .with_pretend_hardware(Pretend::parse("m3-pro-36").unwrap());
        let r = command("read_hardware", &json!({}), &other, &q, false).unwrap();
        assert_eq!(r["dismissed"], false);
        // no pretending: this Mac itself
        let real = Service::new(d.path().join("cfg2/settings.json")).unwrap();
        let r = command("read_hardware", &json!({}), &real, &q, false).unwrap();
        assert!(r["facts"]["memory"].as_u64().unwrap() > 0);
    }
}
