//! What is served: the tools for the AIs, behind a token, and a page that shows the plan live and changes nothing.
use crate::{look, place::{Place, Told}, plane::Shape, tools};
use axum::{Json, Router, body::Bytes, extract::{Path, Query, State}, http::{HeaderMap, StatusCode, header}, response::{Html, IntoResponse, Response, sse::{Event, KeepAlive, Sse}}, routing::{get, post}};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{convert::Infallible, sync::Arc, time::Duration};
use tokio::sync::Semaphore;
use tokio_stream::{Stream, StreamExt, wrappers::BroadcastStream};

pub struct Served {
    pub place: Arc<Place>,
    pub token: String,
    /// Pictures use all the threads: a few calls make them at a time, in the order they came, or some would wait for all those that came after.
    pub looks: Arc<Semaphore>,
    /// Apart from the tools, that whoever looks at the page never holds back.
    pub page: Arc<Semaphore>,
}
const WAIT: Duration = Duration::from_secs(10); // for a picture of the page
type On = State<Arc<Served>>;

pub fn router(served: Served) -> Router {
    Router::new()
        .route("/mcp", post(mcp))
        .route("/", get(async || Html(include_str!("page.html"))))
        .route("/plan.json", get(plan))
        .route("/seen/{photo}", get(from))
        .route("/events", get(events))
        .with_state(Arc::new(served))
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

async fn mcp(State(on): On, headers: HeaderMap, body: Bytes) -> Response {
    let told = headers.get(header::AUTHORIZATION).and_then(|v| v.as_bytes().strip_prefix(b"Bearer ")).unwrap_or_default();
    if !same(told, on.token.as_bytes()) {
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
            json!({"protocolVersion": KNOWN.iter().find(|v| **v == asked).unwrap_or(&KNOWN[0]), "capabilities": {"tools": {}}, "serverInfo": {"name": "photo-to-plan", "version": env!("CARGO_PKG_VERSION")}, "instructions": tools::FIRST})
        }
        "ping" => json!({}),
        "tools/list" => json!({"tools": tools::list()}),
        "tools/call" => {
            let name = q["params"]["name"].as_str().unwrap_or("").to_string();
            let asked = match q["params"]["arguments"].take() { Value::Null => json!({}), v => v };
            let place = on.place.clone();
            let turn = if name == "beside" || !asked["beside"].is_null() { on.looks.clone().acquire_owned().await.ok() } else { None };
            let work = move || {
                let _turn = turn; // given back once the work is done, even if who asked has left
                tools::call(&place, &name, asked)
            };
            match apart(work).await {
                Ok(all) => json!({"content": all.into_iter().map(|t| match t {
                    Told::Json(v) => json!({"type": "text", "text": v.to_string()}),
                    Told::Picture(p) => json!({"type": "image", "mimeType": "image/jpeg", "data": base64(&p)}),
                }).collect::<Vec<_>>()}),
                Err(why) => json!({"content": [{"type": "text", "text": why}], "isError": true}),
            }
        }
        other => return wrong(id, -32601, format!("no method {other}")),
    };
    Json(json!({"jsonrpc": "2.0", "id": id, "result": result})).into_response()
}

fn base64(bytes: &[u8]) -> String {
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
