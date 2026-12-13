//! The dev bridge: the app's commands over HTTP on 127.0.0.1, for running the web front end in a browser during
//! development (and for headless screenshots). It calls the same `Service` the Tauri shell calls.
//!
//!   pipeline-bridge --port 5288 --settings FILE [--asset DIR]
//!
//!   POST /api/<command>     JSON arguments in, JSON result out ({"error": "..."} with status 400 on failure)
//!   GET  /api/file?rel=R[&asset=DIR]  a file inside the open asset folder (or inside DIR)
//!   GET  /api/events?after=N[&channels=C]  events after sequence N (waits up to 2 s for one; wait=0 answers at
//!                             once), as {"events": [{"seq", "channel", "event"}], "next": M}; channel is the Tauri
//!                             event name: "run-event", "version-event" or "show". Only run events unless
//!                             `channels=all` or a comma list asks for more.
//!
//! `POST /api/show {"args": ["show", "<asset>", "--before", "4"], "cwd": "..."}` is what the app's single-instance
//! handoff does with a second launch's arguments (`pipeline show ...`); `{"asset", "before", "now", "by"}` works too.
//!
//! Only for development: it listens on loopback only and has no sign-in. It sends no CORS headers, so other sites
//! cannot read its answers; and it answers 403 to a request whose Host is not a loopback name (DNS rebinding) or
//! whose Origin is not a loopback page (another site's simple POST, which a browser sends without asking first).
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
        eprintln!("usage: pipeline-bridge --port N --settings FILE [--asset DIR]");
        std::process::exit(2);
    };
    let svc = Arc::new(Service::new(settings).unwrap_or_else(|e| {
        eprintln!("{e}");
        std::process::exit(2)
    }));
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
        std::thread::spawn(move || handle(req, &svc, &queue));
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

fn handle(mut req: Request, svc: &Service, queue: &Arc<Queue>) {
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
        (Method::Post, p) if p.starts_with("/api/") => {
            let mut body = String::new();
            let _ = req.as_reader().read_to_string(&mut body);
            let a: Value = serde_json::from_str(&body).unwrap_or(json!({}));
            match command(&p[5..], &a, svc, queue) {
                Ok(v) => json_response(200, &v),
                Err(e) => json_response(400, &json!({"error": e})),
            }
        }
        _ => json_response(404, &json!({"error": format!("no such route: {path}")})),
    };
    let _ = req.respond(resp);
}

fn n(a: &Value, k: &str) -> Result<u32, String> {
    a[k].as_u64()
        .and_then(|n| u32::try_from(n).ok())
        .ok_or_else(|| format!("{k} must be a version number"))
}

fn to<T: serde::Serialize>(r: Result<T, String>) -> Result<Value, String> {
    r.and_then(|v| serde_json::to_value(v).map_err(|e| e.to_string()))
}

fn command(name: &str, a: &Value, svc: &Service, queue: &Arc<Queue>) -> Result<Value, String> {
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
        "accept_version" => to(svc.accept_version(&s("asset"), n(a, "n")?, queue.clone())),
        "set_brief" => to(svc.set_brief(&s("set"), &s("text"))),
        "list_set" => to(svc.list_set(&s("set"))),
        "read_set" => to(svc.read_set(&s("set"))),
        "start_make_from_file" => {
            to(svc.start_make_from_file(&s("path"), a["set"].as_str(), queue.clone()))
        }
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
        assert!(!ok(Some("127.0.0.1:5288"), Some("http://localhost.evil.example")));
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
        let call = |name: &str, a: Value| command(name, &a, &svc, &q);
        let h = hen.display().to_string();

        assert_eq!(call("make_version", json!({"asset": h})).unwrap(), json!(1));
        assert!(
            call("make_version", json!({"asset": h}))
                .unwrap_err()
                .starts_with("One make at a time")
        );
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

        let words = call("start_make_from_file", json!({"path": "a rusty lantern"})).unwrap();
        assert_eq!(
            words,
            json!({"ok": false, "message": "No generator is set up yet", "asset": null, "n": null})
        );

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
}
