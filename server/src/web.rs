//! What is served: the tools for the AIs, behind a token, and the page. Where everyone looks it changes nothing; the person sets the plan right on an
//! address of its own, for this machine only.
use crate::{glb, look, place::{Place, Told}, plane::Shape, tools, zones::{Held, Zone}};
use axum::{Json, Router, body::{Body, Bytes}, extract::{DefaultBodyLimit, Path, Query, State}, http::{HeaderMap, Method, StatusCode, Uri, header}, response::{Html, IntoResponse, Response, sse::{Event, KeepAlive, Sse}}, routing::{any, get, post}};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{collections::HashMap, convert::Infallible, io::Write, sync::{Arc, Mutex}, time::Duration};
use tokio::sync::{Semaphore, watch};
use tokio_stream::{Stream, StreamExt, wrappers::BroadcastStream};

pub struct Served {
    pub place: Arc<Place>,
    pub tokens: Vec<String>,
    pub first: String, // what an AI is told once
    pub tools: Value,
    /// Pictures use all the threads: a few calls make them at a time, in the order they came, or some would wait for all those that came after.
    pub looks: Arc<Semaphore>,
    /// Long calculations at once: the next ones wait.
    pub long: Arc<Semaphore>,
    /// How long an AI waits for one before it is told to ask again: what stands between often cuts at 60 s.
    pub within: Duration,
    pub jobs: Mutex<HashMap<String, watch::Receiver<Option<Reply>>>>,
    /// Apart from the tools, that whoever looks at the page never holds back.
    pub page: Arc<Semaphore>,
}
const WAIT: Duration = Duration::from_secs(10); // for a picture of the page
const QUICK: [&str; 11] = ["beside", "click", "draw", "erase", "known", "look", "measure", "models", "status", "trial", "zones"]; // the others may take minutes
const PHOTO: usize = 50 << 20; // bytes of a photo sent by the page
const WAITING: usize = 64; // long calls, at work or done, whose answer nobody took yet
type On = State<Arc<Served>>;
type Reply = Arc<Result<Value, String>>;

/// `edits`: the address where the person changes the plan. It has no token: it is for this machine, or for what stands before it and knows who asks.
pub fn router(served: Arc<Served>, edits: bool) -> Router {
    let page = if edits { any(edit) } else { get(watch_only).fallback(no_change) };
    let both = Router::new()
        .route("/", page.clone())
        .route("/api/{*rest}", page)
        .route("/light", get(async || Html(include_str!("page.html"))))
        .route("/plan.json", get(plan))
        .route("/seen/{photo}", get(from))
        .route("/events", get(events))
        .route("/health", get(async || Json(json!({"status": "ok"}))));
    let all = if edits { both.layer(DefaultBodyLimit::max(PHOTO)) } else { both.route("/mcp", post(mcp)) };
    all.with_state(served)
}

async fn no_change() -> Response {
    (StatusCode::FORBIDDEN, Json(json!({"errors": ["here the plan is only looked at"]}))).into_response()
}

async fn watch_only(state: On, uri: Uri, headers: HeaderMap) -> Response {
    page(state, Method::GET, uri, headers, Bytes::new(), false).await
}

async fn edit(state: On, method: Method, uri: Uri, headers: HeaderMap, body: Bytes) -> Response {
    // the page of another site must not reach this address through a name that leads here
    let host = headers.get(header::HOST).and_then(|h| h.to_str().ok()).unwrap_or("");
    if !["127.0.0.1", "localhost", "[::1]"].contains(&host.rsplit_once(':').map_or(host, |h| h.0)) {
        return (StatusCode::FORBIDDEN, Json(json!({"errors": ["open it at http://127.0.0.1"]}))).into_response();
    }
    // nor write here: a browser asks first before it sends one of these from elsewhere, and it is told no
    let kind = headers.get(header::CONTENT_TYPE).and_then(|h| h.to_str().ok()).unwrap_or("").split(';').next().unwrap_or("").trim();
    let own = headers.get(header::ORIGIN).is_none_or(|o| o.to_str().is_ok_and(|o| o.strip_prefix("http://") == Some(host)));
    let known = match method {
        Method::GET => true,
        Method::POST => kind == "application/json",
        Method::PUT => kind == "application/json" || ["image/jpeg", "image/png"].contains(&kind) && uri.path().starts_with("/api/photo/"),
        _ => false,
    };
    if !known || !own && method != Method::GET {
        return (StatusCode::FORBIDDEN, Json(json!({"errors": ["this is not asked by the page"]}))).into_response();
    }
    page(state, method, uri, headers, body, true).await
}

/// A large answer, smaller on the way when who asks can read it so.
fn sent_small(headers: &HeaderMap, kind: &str, data: Vec<u8>) -> Result<Response, String> {
    let r = Response::builder().header(header::CONTENT_TYPE, kind).header(header::CACHE_CONTROL, "no-store").header(header::VARY, "Accept-Encoding");
    if !headers.get(header::ACCEPT_ENCODING).and_then(|v| v.to_str().ok()).is_some_and(|v| v.contains("gzip")) {
        return r.body(Body::from(data)).map_err(|e| e.to_string());
    }
    let mut to = flate2::write::GzEncoder::new(Vec::with_capacity(data.len() / 3), flate2::Compression::fast());
    let small = to.write_all(&data).and_then(|()| to.finish()).map_err(|e| e.to_string())?;
    r.header(header::CONTENT_ENCODING, "gzip").body(Body::from(small)).map_err(|e| e.to_string())
}

/// The whole page, and all it asks for: made by the other program, but for the steps, that are kept here.
async fn page(State(on): On, method: Method, uri: Uri, headers: HeaderMap, body: Bytes, edits: bool) -> Response {
    let Some(bridge) = on.place.bridge().cloned() else { return missing("this server was started without the whole page: see /light".into()) };
    let path = uri.path_and_query().map_or("/", |p| p.as_str()).to_string();
    let asked: HashMap<String, String> = Query::try_from_uri(&uri).map(|q: Query<HashMap<_, _>>| q.0).unwrap_or_default();
    let place = on.place.clone();
    let done = apart(move || {
        let told = |v: Result<Value, String>| match v {
            Ok(v) => Response::new(Body::from(json!({"tiles": [], "told": [v], "pictures": []}).to_string())),
            Err(e) => (StatusCode::BAD_REQUEST, Json(json!({"errors": [e]}))).into_response(),
        };
        let trial = asked.get("trial").and_then(|n| n.parse::<u32>().ok()).map(|n| n.to_string());
        if uri.path() == "/api/see" && asked.get("tool").is_some_and(|t| t == "erase") {
            return Ok(told(tools::steps(&place, "").map(|s| json!({"steps": s}))));
        }
        if uri.path() == "/api/solid.glb" && !asked.contains_key("thing") {
            let branch = trial.as_deref().and_then(|n| place.numbered(n)).unwrap_or_default();
            let b = place.built(&branch, asked.get("plan").map_or("", |p| p))?;
            let held = asked.get("zone").and_then(|w| Held::of(&*place.store.now("")?, w));
            let zone = held.as_ref().and_then(|h| if let Zone::Within(z) = &h.zone { Some(&**z) } else { None });
            return sent_small(&headers, "model/gltf-binary", glb::of(&b, zone));
        }
        let does = if method == Method::POST && uri.path() == "/api/do" { serde_json::from_slice::<Value>(&body).ok() } else { None };
        if let Some(from) = does.as_ref().filter(|b| b["tool"] == "erase").and_then(|b| b["with"]["back_to"].as_i64()) {
            return Ok(told(tools::take_back(&place, "", from, does.is_some_and(|b| b["with"]["everyone"] == true))));
        }
        let sent: Vec<(&str, &str)> = ["Content-Type", "If-Match", "If-None-Match", "Accept-Encoding", "X-From"].into_iter().filter(|k| does.is_none() || *k != "Accept-Encoding").filter_map(|k| Some((k, headers.get(k)?.to_str().ok()?))).collect();
        let (mut p, step) = bridge.page(edits, method.as_str(), &path, trial.as_deref(), &sent, &body)?;
        if let Some(n) = step {
            place.tell(json!({"changed": n, "trial": "", "who": "", "what": "the page"}));
            if does.is_some() && let Ok(mut v) = serde_json::from_slice::<Value>(&p.body) && v["told"][0].is_object() {
                v["told"][0]["undo"] = json!(crate::place::back(n));
                p.body = v.to_string().into_bytes();
            }
        }
        let mut r = Response::builder().status(p.code);
        for (k, v) in p.headers.iter().filter(|h| !["content-length", "connection", "server", "date"].contains(&&*h.0.to_lowercase())) {
            r = r.header(k, v);
        }
        r.body(Body::from(p.body)).map_err(|e| e.to_string())
    }).await;
    done.unwrap_or_else(|e| (StatusCode::BAD_GATEWAY, Json(json!({"errors": [e]}))).into_response())
}

/// The same time whatever is wrong in it: it tells nothing of the token.
fn same(a: &[u8], b: &[u8]) -> bool {
    a.len() == b.len() && a.iter().zip(b).fold(0, |d, (x, y)| d | (x ^ y)) == 0
}

/// Sums on their own threads: the pages and the other calls go on meanwhile.
async fn apart<T: Send + 'static>(work: impl FnOnce() -> Result<T, String> + Send + 'static) -> Result<T, String> {
    tokio::task::spawn_blocking(work).await.unwrap_or_else(|e| {
        eprintln!("a call failed: {e}");
        Err("the program failed on this call: nothing more is known here, its log says why".into())
    })
}

/// One call of a tool. A long one goes on when its answer would come too late: the same call made again gives it, once.
async fn answer(on: &Arc<Served>, name: String, asked: Value) -> Reply {
    let quick = QUICK.contains(&&*name);
    let key = format!("{name} {asked}"); // `who` is in it
    let mut job = {
        let mut jobs = on.jobs.lock().unwrap();
        match jobs.get(&key).filter(|_| !quick) {
            Some(job) => job.clone(),
            None => {
                let (done, job) = watch::channel(None);
                let place = on.place.clone();
                let turns = if quick { (name == "beside" || !asked["beside"].is_null()).then(|| on.looks.clone()) } else { Some(on.long.clone()) };
                let tool = name.clone();
                tokio::spawn(async move {
                    // held until the work is done, even if who asked has left
                    let _turn = match turns { Some(t) => t.acquire_owned().await.ok(), None => None };
                    let all = apart(move || tools::call(&place, &tool, asked)).await.map(|all| all.into_iter().map(|t| match t {
                        Told::Json(v) => json!({"type": "text", "text": v.to_string()}),
                        Told::Picture(p) => json!({"type": "image", "mimeType": "image/jpeg", "data": base64(&p)}),
                        Told::Sent(v) => v,
                    }).collect());
                    let _ = done.send(Some(Arc::new(all)));
                });
                if !quick {
                    if jobs.len() >= WAITING {
                        jobs.retain(|_, j| j.borrow().is_none()); // answers nobody came back for
                    }
                    jobs.insert(key.clone(), job.clone());
                }
                job
            }
        }
    };
    let got = tokio::time::timeout(on.within, job.wait_for(Option::is_some)).await.map(|r| r.map_or_else(|_| Arc::new(Err("the program failed on this call: its log says why".into())), |v| v.clone().unwrap()));
    match got {
        Ok(r) => {
            on.jobs.lock().unwrap().remove(&key);
            r
        }
        Err(_) => Arc::new(Ok(json!([{"type": "text", "text": json!({"running": true, "then": format!("still calculating: call {name} again, the same way, for its answer")}).to_string()}]))),
    }
}

async fn mcp(State(on): On, headers: HeaderMap, body: Bytes) -> Response {
    let told = headers.get(header::AUTHORIZATION).and_then(|v| v.as_bytes().strip_prefix(b"Bearer ")).unwrap_or_default();
    if !on.tokens.iter().fold(false, |ok, t| ok | same(told, t.as_bytes())) {
        return (StatusCode::UNAUTHORIZED, [(header::WWW_AUTHENTICATE, "Bearer")]).into_response();
    }
    let wrong = |id: Value, code: i64, why: String| Json(json!({"jsonrpc": "2.0", "id": id, "error": {"code": code, "message": why}})).into_response();
    let Ok(mut q) = serde_json::from_slice::<Value>(&body) else { return wrong(Value::Null, -32700, "not JSON".into()) };
    if !q.is_object() {
        return wrong(Value::Null, -32600, "one request at a time".into());
    }
    let id = q["id"].take();
    if id.is_null() {
        return StatusCode::ACCEPTED.into_response(); // a notification
    }
    let result = match q["method"].as_str().unwrap_or("") {
        "initialize" => {
            const KNOWN: [&str; 3] = ["2025-06-18", "2025-03-26", "2024-11-05"];
            let asked = q["params"]["protocolVersion"].as_str().unwrap_or("");
            json!({"protocolVersion": KNOWN.iter().find(|v| **v == asked).unwrap_or(&KNOWN[0]), "capabilities": {"tools": {}}, "serverInfo": {"name": "photo-to-plan", "version": env!("CARGO_PKG_VERSION")}, "instructions": on.first})
        }
        "ping" => json!({}),
        "tools/list" => json!({"tools": on.tools}),
        "tools/call" => {
            let name = q["params"]["name"].as_str().unwrap_or("").to_string();
            let asked = match q["params"]["arguments"].take() { Value::Null => json!({}), v => v };
            match answer(&on, name, asked).await.as_ref() {
                Ok(all) => json!({"content": all}),
                Err(why) => json!({"content": [{"type": "text", "text": why}], "isError": true}),
            }
        }
        other => return wrong(id, -32601, format!("no method {other}")),
    };
    Json(json!({"jsonrpc": "2.0", "id": id, "result": result})).into_response()
}

pub fn base64(bytes: &[u8]) -> String {
    const LETTERS: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::with_capacity(bytes.len().div_ceil(3) * 4);
    for c in bytes.chunks(3) {
        let n = u32::from(c[0]) << 16 | u32::from(*c.get(1).unwrap_or(&0)) << 8 | u32::from(*c.get(2).unwrap_or(&0));
        for k in 0..4 {
            out.push(if k <= c.len() { LETTERS[(n >> (18 - 6 * k) & 63) as usize] as char } else { '=' });
        }
    }
    out
}

#[derive(Default, Deserialize)]
#[serde(default)]
struct Which {
    plan: String,
    wide: Option<usize>,
}

fn missing(why: String) -> Response {
    (StatusCode::NOT_FOUND, why).into_response()
}

/// What the page draws: outlines from above, and where each photo was taken.
async fn plan(State(on): On, Query(q): Query<Which>) -> Response {
    apart(move || {
        let b = on.place.built("", &q.plan)?;
        let s = &b.scene;
        let r = |v: f64| crate::plane::round(v, 2);
        let things: Vec<_> = s.plan.site.elements.iter().map(|e| json!({"id": e.id, "name": e.name, "does": e.does, "look": e.look, "colour": e.colour, "at": Shape::outline(&e.shape).iter().map(|p| p.map(r)).collect::<Vec<_>>()})).collect();
        let photos: Vec<_> = s.plan.photos.iter().filter_map(|c| s.eye(&c.id).map(|eye| json!({"id": c.id, "name": c.name, "at": [r(eye.at[0]), r(eye.at[1])]}))).collect();
        Ok(json!({"step": b.version.n, "size": [s.plan.site.extent.width_m, s.plan.site.extent.height_m], "plans": b.version.plans(), "things": things, "photos": photos}))
    }).await.map_or_else(missing, |v| Json(v).into_response())
}

/// The 3D as a photo sees it.
async fn from(State(on): On, Path(photo): Path<String>, Query(q): Query<Which>) -> Response {
    let Ok(Ok(turn)) = tokio::time::timeout(WAIT, on.page.clone().acquire_owned()).await else {
        return (StatusCode::SERVICE_UNAVAILABLE, [(header::RETRY_AFTER, "10")], "too many pictures asked for at once").into_response();
    };
    let work = move || {
        let _turn = turn;
        look::from_photo(&on.place, &q.plan, &photo, q.wide.unwrap_or(960))
    };
    apart(work).await.map_or_else(missing, |p| ([(header::CONTENT_TYPE, "image/jpeg"), (header::CACHE_CONTROL, "no-store")], p).into_response())
}

async fn events(State(on): On) -> Sse<impl Stream<Item = Result<Event, Infallible>>> {
    // who was too slow to read them all asks for the plan again
    let all = BroadcastStream::new(on.place.live.subscribe()).map(|e| Ok(Event::default().data(e.map_or_else(|_| r#"{"changed":0}"#.to_string(), |t| t.to_string()))));
    Sse::new(all).keep_alive(KeepAlive::default())
}

#[cfg(test)]
mod tests {
    #[test]
    fn base64_as_the_standard_says() {
        for (a, b) in [("", ""), ("f", "Zg=="), ("fo", "Zm8="), ("foo", "Zm9v"), ("foob", "Zm9vYg==")] {
            assert_eq!(super::base64(a.as_bytes()), b);
        }
    }

    #[test]
    fn a_token_is_the_same_or_not() {
        assert!(super::same(b"abc", b"abc") && !super::same(b"abc", b"abd") && !super::same(b"", b"a"));
    }
}
