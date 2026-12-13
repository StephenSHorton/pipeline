//! The dev bridge: the app's commands over HTTP on 127.0.0.1, for running the web front end in a browser during
//! development (and for headless screenshots). It calls the same `Service` the Tauri shell calls.
//!
//!   pipeline-bridge --port 5288 --settings FILE [--asset DIR]
//!
//!   POST /api/<command>     JSON arguments in, JSON result out ({"error": "..."} with status 400 on failure)
//!   GET  /api/file?rel=R    a file inside the open asset folder
//!   GET  /api/events?after=N  run events after sequence N (waits up to 2 s for one; wait=0 answers at once), as
//!                             {"events": [...], "next": M}
//!
//! Only for development: it listens on loopback only and has no sign-in.
use pipeline_app_core::runner::{RunEvent, Sink};
use pipeline_app_core::service::{RunRequest, Service};
use pipeline_app_core::settings::Settings;
use serde_json::{Value, json};
use std::path::PathBuf;
use std::sync::{Arc, Condvar, Mutex};
use std::time::Duration;
use tiny_http::{Header, Method, Request, Response, Server};

#[derive(Default)]
struct Queue {
    events: Mutex<Vec<(u64, RunEvent)>>,
    signal: Condvar,
}

impl Sink for Queue {
    fn emit(&self, ev: RunEvent) {
        let mut q = self.events.lock().unwrap();
        let seq = q.last().map(|(s, _)| s + 1).unwrap_or(1);
        q.push((seq, ev));
        self.signal.notify_all();
    }
}

impl Queue {
    fn after(&self, after: u64, wait: Duration) -> (Vec<Value>, u64) {
        let mut q = self.events.lock().unwrap();
        if q.last().is_none_or(|(s, _)| *s <= after) {
            q = self.signal.wait_timeout(q, wait).unwrap().0;
        }
        let evs: Vec<Value> = q
            .iter()
            .filter(|(s, _)| *s > after)
            .map(|(s, e)| json!({"seq": s, "event": e}))
            .collect();
        (evs, q.last().map(|(s, _)| *s).unwrap_or(0).max(after))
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

fn handle(mut req: Request, svc: &Service, queue: &Arc<Queue>) {
    let url = req.url().to_string();
    let path = url.split('?').next().unwrap_or("").to_string();
    let resp = match (req.method().clone(), path.as_str()) {
        (Method::Get, "/api/file") => {
            let rel = query(&url, "rel").unwrap_or_default();
            match svc.read_file(&rel) {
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
            let (events, next) = queue.after(after, Duration::from_secs(wait));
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
}
