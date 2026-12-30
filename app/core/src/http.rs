//! The app's commands over HTTP on 127.0.0.1 (D33): the dev bridge (`src/bin/bridge.rs`) and the app window (the Tauri
//! shell) both serve them from here, from the one command table in [`crate::api`].
//!
//!   GET  /api                 every command in a line, the event channels and what there are recipes for (`api::index`)
//!   GET  /api/recipes         the order of calls for common asks
//!   GET  /api/<command>       one command's long help
//!   POST /api/<command>       JSON arguments in, JSON result out; a refusal is status 400 `{"error", "valid"}`
//!   GET  /api/file?rel=R[&asset=DIR]  a file inside the open asset folder (or inside DIR)
//!   GET  /api/file?rel=R&presentation=ID  a model of a presentation (D58), or what is measured of it (D79)
//!   GET  /api/events?after=N[&channels=C]  events after sequence N (waits up to 2 s for one; wait=0 answers at once),
//!                             as {"events": [{"seq", "channel", "event"}], "next": M}; only run events unless
//!                             `channels=all` or a comma list asks for more
//!   POST /api/upload?name=N   (dev bridge only) a file picked in the browser, kept under `picked/` beside the settings
//!
//! It listens on loopback only and has no sign-in. It sends no CORS headers, so other sites cannot read its answers; and
//! it answers 403 to a request whose Host is not a loopback name (DNS rebinding) or whose Origin is not a loopback page
//! (another site's simple POST, which a browser sends without asking first).
use crate::api::{self, Ctx};
use crate::edit::EditEvent;
use crate::explain::PresentationEvent;
use crate::height::HeightEvent;
use crate::install::ModelEvent;
use crate::line::Waiting;
use crate::present::Presented;
use crate::runner::{RunEvent, Sink};
use crate::service::Service;
use crate::show::ShowRequest;
use crate::versions::VersionEvent;
use serde_json::{Value, json};
use std::net::SocketAddr;
use std::os::fd::{AsRawFd, FromRawFd, OwnedFd};
use std::path::{Path, PathBuf};
use std::sync::{Arc, Condvar, Mutex};
use std::time::Duration;
use tiny_http::{Header, Method, Request, Response, Server};

/// The app window's port when it is free (D33; a pick, see decisions.md D36). Taken: the next free one.
pub const DEFAULT_PORT: u16 = 7417;

/// The file beside the settings that says where the app window listens: `{url, pid, started}`.
pub const SERVER_FILE: &str = "server.json";

/// Every event, numbered, for `GET /api/events`. It is a sink itself (the dev bridge's only one).
#[derive(Default)]
pub struct Events {
    events: Mutex<Vec<(u64, &'static str, Value)>>,
    signal: Condvar,
}

/// The most events kept; older ones are dropped (a poller that far behind starts again from `next`).
const KEEP: usize = 20_000;

impl Events {
    pub fn push(&self, channel: &'static str, v: Value) {
        let mut q = self.events.lock().unwrap();
        let seq = q.last().map(|(s, _, _)| s + 1).unwrap_or(1);
        q.push((seq, channel, v));
        if q.len() > KEEP {
            let over = q.len() - KEEP;
            q.drain(..over);
        }
        self.signal.notify_all();
    }

    pub fn after(&self, after: u64, wait: Duration) -> (Vec<Value>, u64) {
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

impl Sink for Events {
    fn emit(&self, ev: RunEvent) {
        self.push("run-event", json!(ev));
    }
    fn version(&self, ev: VersionEvent) {
        self.push("version-event", json!(ev));
    }
    fn show(&self, req: &ShowRequest) {
        self.push("show", json!(req));
    }
    fn present(&self, p: &Presented) {
        self.push("present", json!(p));
    }
    fn presentation(&self, ev: &PresentationEvent) {
        self.push("presentation-event", json!(ev));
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
    fn edit(&self, ev: &EditEvent) {
        self.push("edit-event", json!(ev));
    }
}

/// The event channels, as `GET /api` lists them.
pub const CHANNELS: [&str; 9] = [
    "run-event",
    "version-event",
    "show",
    "present",
    "presentation-event",
    "model-event",
    "line-event",
    "height-event",
    "edit-event",
];

/// Listen on 127.0.0.1 at `port`, or at the next free port above it (up to `tries` of them).
pub fn bind(port: u16, tries: u16) -> crate::Result<(Server, u16)> {
    let mut last = String::new();
    for p in port..port.saturating_add(tries.max(1)) {
        match Server::http(("127.0.0.1", p)) {
            Ok(s) => return Ok((s, p)),
            Err(e) => last = format!("port {p}: {e}"),
        }
    }
    Err(last)
}

/// Answer requests until the server is dropped, each on its own thread.
pub fn serve(server: Server, svc: Arc<Service>, ctx: Arc<Ctx>) {
    for req in server.incoming_requests() {
        let (svc, ctx) = (svc.clone(), ctx.clone());
        std::thread::spawn(move || handle(req, &svc, &ctx));
    }
}

/// `server.json` beside the settings file: where the app window listens.
pub fn server_file(settings: &Path) -> PathBuf {
    settings.with_file_name(SERVER_FILE)
}

pub fn write_server_file(settings: &Path, url: &str) -> crate::Result<()> {
    let v = json!({"url": url, "pid": std::process::id(), "started": crate::versions::now()});
    crate::versions::write_json(&server_file(settings), &v)
}

/// Take `server.json` away, if it is this process's own.
pub fn remove_server_file(settings: &Path) {
    let p = server_file(settings);
    let mine = std::fs::read(&p)
        .ok()
        .and_then(|b| serde_json::from_slice::<Value>(&b).ok())
        .is_some_and(|v| v["pid"].as_u64() == Some(std::process::id() as u64));
    if mine {
        let _ = std::fs::remove_file(p);
    }
}

/// The URL in `server.json`, when the process that wrote it is still alive. What `pipeline api` prints.
pub fn running_url(settings: &Path) -> Option<String> {
    let v: Value = serde_json::from_slice(&std::fs::read(server_file(settings)).ok()?).ok()?;
    let pid = i32::try_from(v["pid"].as_u64()?).ok()?;
    // SAFETY: signal 0 only asks whether the process exists
    let alive = pid > 0 && unsafe { libc::kill(pid, 0) } == 0;
    alive.then(|| v["url"].as_str().map(str::to_string))?
}

pub fn json_response(status: u16, v: &Value) -> Response<std::io::Cursor<Vec<u8>>> {
    Response::from_data(serde_json::to_vec_pretty(v).unwrap())
        .with_status_code(status)
        .with_header(Header::from_bytes("Content-Type", "application/json").unwrap())
}

pub fn query(url: &str, key: &str) -> Option<String> {
    let q = url.split_once('?')?.1;
    q.split('&').find_map(|kv| {
        kv.split_once('=')
            .filter(|(k, _)| *k == key)
            .map(|(_, v)| decode(v))
    })
}

/// Percent-decoding for a query value.
pub fn decode(s: &str) -> String {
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

/// Percent-encoding for a query value (what `decode` reads back).
pub fn encode(s: &str) -> String {
    let mut out = String::new();
    for b in s.bytes() {
        if b.is_ascii_alphanumeric() || b"-_.~/".contains(&b) {
            out.push(b as char);
        } else {
            out.push_str(&format!("%{b:02X}"));
        }
    }
    out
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
pub fn loopback_host(h: &str) -> bool {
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
pub fn allowed(host: Option<&str>, origin: Option<&str>) -> bool {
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

/// The app window's listener is for programs (curl, scripts, an AI's shell), never web pages: its own screens talk to
/// the core inside the app, not over HTTP. So on the window a request that a browser page sent (an Origin, or a
/// Sec-Fetch-Site other than "none", which is a person typing the address) is refused too, even from a loopback page
/// (another project's dev server). The dev bridge serves the Vite page, so it keeps the loopback Origin rule (D39).
pub fn allowed_on_window(origin: Option<&str>, fetch_site: Option<&str>) -> bool {
    origin.is_none() && fetch_site.is_none_or(|s| s.eq_ignore_ascii_case("none"))
}

fn header<'a>(req: &'a Request, name: &str) -> Option<&'a str> {
    req.headers()
        .iter()
        .find(|h| h.field.as_str().as_str().eq_ignore_ascii_case(name))
        .map(|h| h.value.as_str())
}

/// The base URL a request reached, for `GET /api`'s `url`.
fn base_url(req: &Request) -> String {
    format!("http://{}", header(req, "Host").unwrap_or("127.0.0.1"))
}

/// The routes that are not commands: `GET /api/<name>` never reads them as one.
pub const ROUTES: [&str; 4] = ["file", "events", "upload", "recipes"];

thread_local! {
    /// The connection of the request this thread answers, while a command waits for it.
    static CALLER: std::cell::RefCell<Option<OwnedFd>> = const { std::cell::RefCell::new(None) };
}

/// A hold of our own on the connection from `peer`, on this process's port `port`. tiny_http has it and does not say which it is.
fn connection(peer: SocketAddr, port: u16) -> Option<OwnedFd> {
    // SAFETY: only asks how many files there may be, and what each is
    let most = unsafe { libc::getdtablesize() }.clamp(0, 4096);
    (0..most).find_map(|fd| {
        let name =
            |ask: unsafe extern "C" fn(i32, *mut libc::sockaddr, *mut libc::socklen_t) -> i32| {
                let mut a: libc::sockaddr_in = unsafe { std::mem::zeroed() };
                let mut n = size_of::<libc::sockaddr_in>() as libc::socklen_t;
                // SAFETY: `a` is as large as `n` says
                let ok = unsafe { ask(fd, (&raw mut a).cast(), &raw mut n) } == 0;
                (ok && i32::from(a.sin_family) == libc::AF_INET).then(|| u16::from_be(a.sin_port))
            };
        if name(libc::getpeername)? != peer.port() || name(libc::getsockname)? != port {
            return None;
        }
        // SAFETY: a new descriptor of the same connection, this one's to close
        let own = unsafe { libc::fcntl(fd, libc::F_DUPFD_CLOEXEC, 0) };
        (own >= 0).then(|| unsafe { OwnedFd::from_raw_fd(own) })
    })
}

/// Whether the program this thread answers has hung up (a stopped curl). False when that cannot be told.
pub fn caller_gone() -> bool {
    CALLER.with_borrow(|c| {
        c.as_ref().is_some_and(|c| {
            let mut b = 0u8;
            // SAFETY: looks at one byte and leaves it there; never waits
            let n = unsafe {
                libc::recv(
                    c.as_raw_fd(),
                    (&raw mut b).cast(),
                    1,
                    libc::MSG_PEEK | libc::MSG_DONTWAIT,
                )
            };
            let e = std::io::Error::last_os_error().kind();
            n == 0 || (n < 0 && e == std::io::ErrorKind::ConnectionReset)
        })
    })
}

fn handle(mut req: Request, svc: &Service, ctx: &Ctx) {
    if !allowed(header(&req, "Host"), header(&req, "Origin")) {
        let _ = req.respond(json_response(
            403,
            &json!({"error": "Pipeline answers only programs and pages on this Mac", "valid": []}),
        ));
        return;
    }
    if !ctx.is_bridge()
        && !allowed_on_window(header(&req, "Origin"), header(&req, "Sec-Fetch-Site"))
    {
        let _ = req.respond(json_response(
            403,
            &json!({"error": "the app window answers programs on this Mac (curl, scripts), not web pages", "valid": []}),
        ));
        return;
    }
    let url = req.url().to_string();
    let path = url.split('?').next().unwrap_or("").to_string();
    let path = path.trim_end_matches('/');
    let resp = match (req.method().clone(), path) {
        (Method::Get, "/api") | (Method::Get, "") => {
            json_response(200, &api::index(&base_url(&req), ctx))
        }
        (Method::Get, "/api/recipes") => json_response(200, &api::recipes()),
        (Method::Get, "/api/file") => {
            let rel = query(&url, "rel").unwrap_or_default();
            let read = match query(&url, "presentation") {
                Some(id) => svc.presents.file(&id, &rel),
                None => svc.read_asset_file(query(&url, "asset").as_deref(), &rel),
            };
            match read {
                Ok(b) => {
                    let r = Response::from_data(b)
                        .with_header(Header::from_bytes("Content-Type", mime(&rel)).unwrap());
                    let _ = req.respond(r);
                    return;
                }
                Err(e) => json_response(404, &json!({"error": e, "valid": []})),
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
            let (events, next) = ctx.events.after(after, Duration::from_secs(wait));
            let events: Vec<Value> = events
                .into_iter()
                .filter(|e| {
                    want == "all" || want.split(',').any(|c| e["channel"].as_str() == Some(c))
                })
                .collect();
            json_response(200, &json!({"events": events, "next": next}))
        }
        (Method::Post, "/api/upload") if ctx.is_bridge() => {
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
                Err(e) => json_response(400, &json!({"error": e, "valid": []})),
            }
        }
        (Method::Get, p) if p.starts_with("/api/") => match api::help(&p[5..], ctx) {
            Ok(v) => json_response(200, &v),
            Err(r) => json_response(404, &r.to_json()),
        },
        (Method::Post, p) if p.starts_with("/api/") => {
            let mut body = String::new();
            let read = req.as_reader().read_to_string(&mut body);
            let args = match read {
                Err(e) => Err(api::Refusal::new(format!("the request could not be read: {e}"))),
                Ok(_) if body.trim().is_empty() => Ok(json!({})),
                Ok(_) => serde_json::from_str::<Value>(&body).map_err(|e| {
                    api::Refusal::new(format!(
                        "the body is not JSON ({e}); send one object, such as -d '{{\"asset\": \"...\"}}'"
                    ))
                }),
            };
            if &p[5..] == "wait_presentation" {
                let port = header(&req, "Host").and_then(|h| h.rsplit(':').next()?.parse().ok());
                let caller = req.remote_addr().zip(port);
                CALLER.set(caller.and_then(|(peer, port)| connection(*peer, port)));
            }
            let done = args.and_then(|a| api::dispatch(&p[5..], &a, svc, ctx));
            CALLER.set(None);
            match done {
                Ok(v) => json_response(200, &v),
                Err(r) => json_response(400, &r.to_json()),
            }
        }
        _ => json_response(
            404,
            &json!({"error": format!("no such route: {} {path}; GET /api lists every command", req.method()), "valid": []}),
        ),
    };
    let _ = req.respond(resp);
}

/// A picked file's bytes, in a folder of its own under `picked/` beside the settings file, so it keeps its name.
pub fn keep_picked(settings: &Path, name: &str, body: &[u8]) -> Result<PathBuf, String> {
    let name = Path::new(name)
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::api::Ctx;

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
        assert_eq!(decode(&encode("/a b/é+x")), "/a b/é+x");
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

    #[test]
    fn the_window_answers_no_web_page() {
        assert!(allowed_on_window(None, None));
        assert!(
            allowed_on_window(None, Some("none")),
            "a person typing the address"
        );
        assert!(!allowed_on_window(Some("http://localhost:3000"), None));
        assert!(!allowed_on_window(None, Some("same-site")));
        assert!(!allowed_on_window(None, Some("cross-site")));
    }

    /// Over a real socket: the window's listener answers curl and refuses a loopback web page; the bridge serves both.
    #[test]
    fn the_window_refuses_a_page_over_http() {
        use std::io::{Read, Write};
        let status = |port: u16, extra: &str| {
            let mut c = std::net::TcpStream::connect(("127.0.0.1", port)).unwrap();
            write!(
                c,
                "GET /api HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n{extra}Connection: close\r\n\r\n"
            )
            .unwrap();
            let mut out = String::new();
            c.read_to_string(&mut out).unwrap();
            out.split(' ').nth(1).unwrap_or("").to_string()
        };
        let d = tempfile::tempdir().unwrap();
        let svc = Arc::new(Service::new(d.path().join("settings.json")).unwrap());
        let events = Arc::new(Events::default());
        for (window, page) in [(true, "403"), (false, "200")] {
            let (server, port) = bind(56_460, 30).unwrap();
            let ctx = Arc::new(if window {
                Ctx::window(events.clone(), events.clone())
            } else {
                Ctx::bridge(events.clone(), false)
            });
            let s = svc.clone();
            std::thread::spawn(move || serve(server, s, ctx));
            assert_eq!(status(port, ""), "200", "curl, window {window}");
            assert_eq!(
                status(port, "Origin: http://localhost:3000\r\n"),
                page,
                "a loopback page, window {window}"
            );
            assert_eq!(
                status(port, "Sec-Fetch-Site: same-site\r\n"),
                page,
                "a page's GET, window {window}"
            );
        }
    }

    #[test]
    fn the_next_free_port_and_server_json() {
        let (first, p) = bind(56_410, 20).unwrap();
        let (_second, q) = bind(p, 20).unwrap();
        assert!(q > p, "the taken port is skipped");
        drop(first);
        let d = tempfile::tempdir().unwrap();
        let st = d.path().join("settings.json");
        assert_eq!(running_url(&st), None);
        write_server_file(&st, "http://127.0.0.1:7417").unwrap();
        assert_eq!(running_url(&st).as_deref(), Some("http://127.0.0.1:7417"));
        let v: Value = serde_json::from_slice(&std::fs::read(server_file(&st)).unwrap()).unwrap();
        assert_eq!(v["pid"], std::process::id());
        assert!(v["started"].as_str().unwrap().ends_with('Z'));
        // a file left by a process that is gone says nothing
        std::fs::write(
            server_file(&st),
            json!({"url": "http://127.0.0.1:1", "pid": 9_999_999}).to_string(),
        )
        .unwrap();
        assert_eq!(running_url(&st), None);
        remove_server_file(&st);
        assert!(server_file(&st).exists(), "not this process's own");
        write_server_file(&st, "http://127.0.0.1:7417").unwrap();
        remove_server_file(&st);
        assert!(!server_file(&st).exists());
    }

    /// A raw HTTP/1.1 request; the status and the JSON body.
    fn request(port: u16, method: &str, path: &str, host: &str, body: &str) -> (u16, Value) {
        use std::io::{Read, Write};
        let mut c = std::net::TcpStream::connect(("127.0.0.1", port)).unwrap();
        write!(c, "{method} {path} HTTP/1.0\r\nHost: {host}\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}", body.len()).unwrap();
        let mut out = String::new();
        c.read_to_string(&mut out).unwrap();
        let status = out[9..12].parse().unwrap();
        let body = out.split_once("\r\n\r\n").map(|(_, b)| b).unwrap_or("");
        (status, serde_json::from_str(body).unwrap_or(Value::Null))
    }

    /// The listener as curl meets it: GET /api, one command's help, a call, refusals as 400 {error, valid}, a page
    /// from elsewhere refused.
    #[test]
    fn curl_meets_the_listener() {
        let d = tempfile::tempdir().unwrap();
        let svc = Arc::new(Service::new(d.path().join("settings.json")).unwrap());
        let (server, port) = bind(56_430, 30).unwrap();
        let ctx = Arc::new(Ctx::bridge(Arc::new(Events::default()), false));
        std::thread::spawn(move || serve(server, svc, ctx));
        let host = format!("127.0.0.1:{port}");
        let (st, api) = request(port, "GET", "/api", &host, "");
        assert_eq!(st, 200);
        assert_eq!(api["url"], format!("http://{host}"));
        assert!(
            api["commands"]
                .as_array()
                .unwrap()
                .iter()
                .any(|c| c["name"] == "edit_open")
        );
        assert!(
            api["events"]["channels"]
                .as_array()
                .unwrap()
                .contains(&json!("edit-event"))
        );
        let (st, h) = request(port, "GET", "/api/edit_save", &host, "");
        assert_eq!((st, h["name"].clone()), (200, json!("edit_save")));
        let (st, h) = request(port, "GET", "/api/edit_sav", &host, "");
        assert_eq!(st, 404);
        assert!(h["valid"].as_array().unwrap().contains(&json!("edit_save")));
        assert_eq!(
            request(port, "POST", "/api/list_sets", &host, ""),
            (200, json!([]))
        );
        let (st, r) = request(port, "POST", "/api/list_sets", &host, "{bad");
        assert_eq!(st, 400);
        assert!(r["error"].as_str().unwrap().contains("not JSON"));
        let (st, r) = request(port, "POST", "/api/list_sets", &host, r#"{"set": "x"}"#);
        assert_eq!(
            (st, r["valid"].clone()),
            (400, json!([])),
            "list_sets takes nothing"
        );
        let (st, r) = request(
            port,
            "POST",
            "/api/edit_open",
            &host,
            r#"{"asset": "/nowhere", "from": 1, "colour": 2}"#,
        );
        assert_eq!(st, 400);
        assert!(r["valid"].as_array().unwrap().contains(&json!("from")));
        let (st, _) = request(port, "GET", "/api", &format!("evil.example:{port}"), "");
        assert_eq!(st, 403);
    }
}
