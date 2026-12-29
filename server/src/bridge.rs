//! The tools seldom called and the page as they were, in Python: one process beside this one, that works on files kept as the store has them.
//!
//! The store alone holds the plan. Before a request the files whose lines changed are written (`sync`); what the other program then writes is put
//! aside by it, as it was and as it is, and becomes a change of the store (`collect`), made on the plan as it is by then.
use crate::{files::{self, COMMON}, images::Photos, place::said, store::{Key, MAIN, QUIET, Refused, Store, Version}};
use axum::body::Bytes;
use serde_json::{Map, Value, json};
use std::{collections::{BTreeMap, HashMap, VecDeque}, fs, io::{BufRead, BufReader, Read, Write}, net::TcpStream, path::PathBuf, process::{Child, Command, Stdio}, sync::{Arc, Mutex, MutexGuard, atomic::{AtomicI64, Ordering}}, time::Duration};

const LONGEST: Duration = Duration::from_secs(3600); // for a tool to answer
const COUNTS: [&str; 4] = ["beside", "status", "next", "trial"]; // tools that ask what was compared
const KEPT: usize = 1000; // changes told to nobody yet

pub struct Started {
    pub python: String,
    pub files: Option<String>,
    pub frigate: Option<String>,
    pub workers: usize,
    pub cameras: bool, // whether the AIs, and those who only look, see the images of Frigate
}

struct Other {
    child: Child,
    port: u16,
}
impl Drop for Other {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

#[derive(Default)]
struct At {
    other: Option<Other>,
    had: HashMap<String, Arc<Version>>, // what the files of each branch say
    trials: Value,
    done: BTreeMap<i64, (i64, Result<Option<i64>, String>)>, // the request that made each change of the other program, and the step it became
}

pub struct Bridge {
    work: PathBuf,
    key: String,
    how: Started,
    store: Arc<Store>,
    photos: Arc<Photos>,
    at: Mutex<At>,
    asked: AtomicI64, // the requests, by number
    seen: Mutex<VecDeque<Arc<Seen>>>, // told before the next tool that asks what was compared, and nobody waits for it meanwhile
    telling: Mutex<()>, // one at a time; each stays in `seen` until it is told
}

/// Pictures of `beside` made here: what they showed of the plan as it was then.
pub struct Seen {
    pub branch: String,
    pub who: String,
    pub version: Arc<Version>,
    pub shots: Vec<Value>, // {photo: its identifier, box: [left, top, width, height], count: {a thing: its pixels}, of: the thing it was made for, without: what was left out}
    pub nowhere: Vec<String>, // looked for in all photos, and seen in none
}

pub struct Page {
    pub code: u16,
    pub headers: Vec<(String, String)>,
    pub body: Bytes, // shared by those it is sent to
}

fn key() -> Result<String, String> {
    let mut b = [0u8; 24];
    fs::File::open("/dev/urandom").and_then(|mut f| f.read_exact(&mut b)).map_err(|e| e.to_string())?;
    Ok(b.iter().map(|b| format!("{b:02x}")).collect())
}

impl Bridge {
    /// `work` is a folder of its own, on the disk of the images: it is made anew.
    pub fn new(work: PathBuf, how: Started, store: Arc<Store>, photos: Arc<Photos>) -> Result<Self, String> {
        let b = Bridge { work, key: key()?, how, store, photos, at: Mutex::default(), asked: AtomicI64::default(), seen: Mutex::default(), telling: Mutex::default() };
        b.sync("")?;
        Ok(b)
    }

    fn at(&self) -> MutexGuard<'_, At> {
        self.at.lock().unwrap_or_else(|e| {
            let mut at = e.into_inner();
            at.had.clear(); // stopped halfway: the files are written again
            at
        })
    }

    /// Starts the other program, the first time and when it stopped.
    fn awake(&self, at: &mut At) -> Result<u16, String> {
        if let Some(o) = &mut at.other {
            match o.child.try_wait() {
                Ok(None) => return Ok(o.port),
                stopped => eprintln!("the program beside stopped ({stopped:?}): started again"),
            }
        }
        *at = At::default();
        let said = |e: std::io::Error| format!("the program beside: {e}");
        if self.work.exists() {
            fs::remove_dir_all(&self.work).map_err(said)?;
        }
        fs::create_dir_all(self.work.join("main")).map_err(said)?;
        let mut c = Command::new(&self.how.python);
        c.args(["-m", "photo_to_plan.bridge"]).arg(self.work.join("main/site.json")).arg(format!("--workers={}", self.how.workers));
        for (name, v) in [("files", &self.how.files), ("frigate", &self.how.frigate)] {
            if let Some(v) = v {
                c.arg(format!("--{name}={v}"));
            }
        }
        let mut child = c.env("BRIDGE_KEY", &self.key).stdin(Stdio::piped()).stdout(Stdio::piped()).spawn().map_err(said)?;
        let mut line = String::new();
        BufReader::new(child.stdout.take().unwrap()).read_line(&mut line).map_err(said)?;
        let port = line.trim().parse().map_err(|_| "the program beside did not start: its log says why".to_string());
        let mut other = Other { child, port: 0 }; // stopped with this value if it did not start
        other.port = port?;
        let port = other.port;
        at.other = Some(other);
        Ok(port)
    }

    /// The number of a request, by which what it changes is known.
    fn number_of_ask(&self) -> i64 {
        self.asked.fetch_add(1, Ordering::Relaxed) + 1
    }

    fn ask(&self, port: u16, of: i64, method: &str, path: &str, headers: &[(&str, &str)], body: &[u8]) -> Result<Page, String> {
        let said = |e: std::io::Error| format!("the program beside does not answer ({e}): nothing more is known of this call");
        let mut s = TcpStream::connect(("127.0.0.1", port)).map_err(said)?;
        s.set_read_timeout(Some(LONGEST)).map_err(said)?;
        s.set_nodelay(true).map_err(said)?;
        let mut head = format!("{method} {path} HTTP/1.0\r\nHost: 127.0.0.1\r\nX-Bridge: {}\r\nX-Ask: {of}\r\nContent-Length: {}\r\n", self.key, body.len());
        for (k, v) in headers {
            head += &format!("{k}: {v}\r\n");
        }
        s.write_all((head + "\r\n").as_bytes()).and_then(|()| s.write_all(body)).map_err(said)?;
        let mut all = vec![];
        s.read_to_end(&mut all).map_err(said)?;
        let end = all.windows(4).position(|w| w == b"\r\n\r\n").ok_or("the program beside stopped during this call: nothing more is known of it")?;
        let head = String::from_utf8_lossy(&all[..end]).into_owned();
        let mut lines = head.split("\r\n");
        let code = lines.next().and_then(|l| l.split(' ').nth(1)?.parse().ok()).ok_or("not an answer")?;
        let headers = lines.filter_map(|l| l.split_once(": ")).map(|(k, v)| (k.to_string(), v.to_string())).collect();
        all.drain(..end + 4);
        Ok(Page { code, headers, body: all.into() })
    }

    fn told(&self, port: u16, what: &str, b: &Value) -> Result<Value, String> {
        self.told_as(port, 0, what, b)
    }
    fn told_as(&self, port: u16, of: i64, what: &str, b: &Value) -> Result<Value, String> {
        let p = self.ask(port, of, "POST", &format!("/bridge/{what}"), &[("X-Cameras", if self.how.cameras { "yes" } else { "no" })], b.to_string().as_bytes())?;
        serde_json::from_slice(&p.body).map_err(|e| format!("the program beside: {e}"))
    }

    /// A trial by its number there; nothing for the plan.
    fn number(&self, branch: &str) -> Result<String, String> {
        if branch == MAIN { Ok(String::new()) } else { self.store.number(branch).map(|n| n.to_string()).map_err(|e| said(&e)) }
    }

    /// The files of the plan, and of a trial, as the store has them now.
    fn sync(&self, branch: &str) -> Result<u16, String> {
        let mut at = self.at();
        let port = self.awake(&mut at)?;
        self.trials(&mut at, port)?;
        for b in [MAIN, branch].into_iter().take(if branch == MAIN { 1 } else { 2 }) {
            self.put(&mut at, port, b)?;
        }
        Ok(port)
    }

    /// Which trials there are.
    fn trials(&self, at: &mut At, port: u16) -> Result<(), String> {
        let trials: Map<String, Value> = self.store.trials().into_iter().map(|t| Ok((self.number(&t)?, json!(t)))).collect::<Result<_, String>>()?;
        if at.trials != Value::Object(trials.clone()) {
            self.told(port, "trials", &json!({"trials": trials}))?;
            at.had.retain(|b, _| b == MAIN || trials.values().any(|t| t == b));
            at.trials = Value::Object(trials);
        }
        Ok(())
    }

    fn put(&self, at: &mut At, port: u16, branch: &str) -> Result<(), String> {
        loop {
            self.collect(at, port, Some(branch))?;
            let v = self.store.now(branch).ok_or("no such trial")?;
            let had = at.had.get(branch);
            let all = files::names(&v);
            let mut out: Map<String, Value> = all.iter().filter(|(_, made)| had.is_none_or(|h| made.iter().any(|(p, k)| !h.same(&v, p, k)))).map(|(n, _)| (n.clone(), files::content(&v, n))).collect();
            for (n, _) in had.map(|h| files::names(h)).unwrap_or_default() {
                if !all.iter().any(|a| a.0 == n) {
                    out.insert(n, Value::Null);
                }
            }
            if branch != MAIN {
                COMMON.iter().for_each(|n| { out.remove(&format!("site.photos/{n}.json")); });
                if had.is_none() {
                    out.insert("site.photos/zones.json".into(), json!({branch: null})); // alone there: all of it is its zone
                }
            }
            let mut images = Map::new();
            if had.is_none_or(|h| !h.same(&v, "", "image")) {
                let of = |v: &Version| -> HashMap<String, String> { v.all("", "image").iter().filter_map(|r| Some((r.id.clone(), r.body["file"].as_str()?.to_string()))).collect() };
                let (old, new) = (had.map(|h| of(h)).unwrap_or_default(), of(&v));
                images.extend(old.keys().filter(|k| !new.contains_key(*k)).map(|k| (k.clone(), Value::Null)));
                images.extend(new.iter().filter(|(k, f)| old.get(*k) != Some(*f)).filter_map(|(k, f)| Some((k.clone(), json!(fs::canonicalize(self.photos.path(f)?).ok()?)))));
            }
            if !out.is_empty() || !images.is_empty() {
                let r = self.told(port, "put", &json!({"trial": self.number(branch)?, "files": out, "images": images}))?;
                if let Some(e) = r["error"].as_str() {
                    return Err(format!("the program beside could not take in the plan: {e}"));
                }
                if r["again"] == true {
                    continue;
                }
            }
            at.had.insert(branch.into(), v);
            return Ok(());
        }
    }

    /// What the other program wrote, made changes of the plan, in the order it was written. `of`: with what somebody wrote by hand in the files of
    /// this branch.
    fn collect(&self, at: &mut At, port: u16, of: Option<&str>) -> Result<(), String> {
        let r = self.told(port, "took", &of.map_or(Ok(json!({})), |b| Ok::<_, String>(json!({"of": self.number(b)?})))?)?;
        for t in r["takes"].as_array().into_iter().flatten() {
            let n = t["n"].as_i64().unwrap_or(0);
            let trial = t["trial"].as_str().unwrap_or("");
            let branch = if trial.is_empty() { MAIN.to_string() } else { at.trials[trial].as_str().unwrap_or("?").to_string() };
            let came = self.take_in(t, n, &branch);
            if came.is_err() {
                at.had.remove(&branch); // the files say what the store does not
            }
            if let Err(e) = &came {
                eprintln!("what {} did was not kept: {e}", t["who"]);
            }
            at.done.insert(n, (t["ask"].as_i64().unwrap_or(0), came));
            if at.done.len() > KEPT {
                at.done.pop_first();
            }
        }
        Ok(())
    }

    fn take_in(&self, t: &Value, n: i64, branch: &str) -> Result<Option<i64>, String> {
        let from = self.work.join("out").join(n.to_string());
        let (was, mut now) = (files::read(&from.join("was/site.json"))?, files::read(&from.join("now/site.json"))?);
        let mut gone = vec![];
        let image = |id: &str| crate::store::Key::new("", "image", id);
        for f in fs::read_dir(from.join("images")).into_iter().flatten().flatten() {
            let id = f.file_name().to_string_lossy().into_owned();
            now.push((image(&id), Some((0., json!({"file": self.photos.keep(&f.path())?})))));
        }
        gone.extend(t["gone"].as_array().into_iter().flatten().filter_map(|g| Some((image(g.as_str()?), None))));
        let (who, what) = (t["who"].as_str().unwrap_or(""), t["what"].as_str().unwrap_or(""));
        let (v, drawn) = self.store.change(branch, who, what, |v| {
            let (images, lines): (Vec<_>, Vec<_>) = now.into_iter().partition(|e| e.0.kind == "image");
            let mut edits = files::brought(v, &was, lines, |k| branch != MAIN && COMMON.contains(&&*k.kind));
            for (i, (k, to)) in images.into_iter().enumerate() {
                let place = v.get(&k).map_or_else(|| v.last("", "image") + i as f64, |r| r.place);
                edits.push((k, to.map(|(_, body)| (place, body))));
            }
            edits.extend(gone);
            let drawn = edits.iter().any(|e| !QUIET.contains(&&*e.0.kind) && v.edit(&e.0) != *e);
            Ok::<_, Refused>((edits, drawn))
        }).map_err(|e| said(&e))?;
        let _ = fs::remove_dir_all(&from);
        Ok(drawn.then_some(v.n))
    }

    /// The last step that this request became. An error when something it changed could not be kept: it must not be told as done.
    fn steps(&self, port: u16, of: i64) -> Result<Option<i64>, String> {
        let mut at = self.at();
        self.collect(&mut at, port, None)?;
        let its: Vec<i64> = at.done.iter().filter(|d| d.1.0 == of).map(|d| *d.0).collect();
        its.into_iter().filter_map(|n| at.done.remove(&n)).try_fold(None, |last, (_, came)| Ok(came?.or(last)))
    }

    pub fn saw(&self, seen: Seen) {
        self.waiting().push_back(Arc::new(seen));
    }
    fn waiting(&self) -> MutexGuard<'_, VecDeque<Arc<Seen>>> {
        self.seen.lock().unwrap_or_else(|e| e.into_inner())
    }
    /// The same, when something seen in this trial waits to be told.
    pub fn tell_seen_in(&self, branch: &str) -> Result<(), String> {
        let its = self.waiting().iter().any(|s| s.branch == branch);
        if its { self.tell_seen() } else { Ok(()) }
    }
    /// The same, when something of this thing waits to be told: nobody waits for the rest.
    pub fn tell_seen_of(&self, id: &str) -> Result<(), String> {
        let its = self.waiting().iter().any(|s| s.shots.iter().any(|o| o["of"] == id || o["count"].get(id).is_some()));
        if its { self.tell_seen() } else { Ok(()) }
    }

    /// Tells what was compared here. A thing changed since is left out: that picture says nothing of it as it is.
    pub fn tell_seen(&self) -> Result<(), String> {
        let _one = self.telling.lock().unwrap_or_else(|e| e.into_inner()); // who asks next finds it told
        let many = self.waiting().len(); // and what comes meanwhile is for the next
        for _ in 0..many {
            let Some(s) = self.waiting().front().cloned() else { break };
            let told = self.tell_one(&s);
            self.waiting().pop_front();
            told?;
        }
        Ok(())
    }

    fn tell_one(&self, s: &Seen) -> Result<(), String> {
        let Some(now) = self.store.now(&s.branch) else { return Ok(()) };
        let of = |v: &Version, kind: &str, id: &str| v.get(&Key::new("", kind, id)).map(|r| r.body.clone());
        let heights = |v: &Version, id: &str| v.all("", "height").iter().filter(|r| r.id.split('/').next() == Some(id)).map(|r| r.body.clone()).collect::<Vec<_>>();
        let stuff = now.same(&s.version, "", "material");
        let as_was = |id: &str| {
            let e = of(&now, "element", id);
            let model = e.as_ref().and_then(|e| e["thing"].as_str()).unwrap_or("").to_string();
            stuff && e.is_some() && e == of(&s.version, "element", id) && heights(&now, id) == heights(&s.version, id) && of(&now, "model", &model) == of(&s.version, "model", &model)
        };
        let mut shots = s.shots.clone();
        for shot in &mut shots {
            if let Some(count) = shot["count"].as_object_mut() {
                count.retain(|id, _| as_was(id));
            }
        }
        let nowhere: Vec<_> = s.nowhere.iter().filter(|id| as_was(id)).collect();
        let port = self.sync(&s.branch)?;
        let of = self.number_of_ask();
        let r = self.told_as(port, of, "saw", &json!({"trial": self.number(&s.branch)?, "who": s.who, "shots": shots, "nowhere": nowhere}))?;
        self.steps(port, of)?;
        if let Some(e) = r["error"].as_str() {
            return Err(e.into());
        }
        Ok(())
    }

    /// One tool of the other program: what it answers, and the step it made.
    pub fn call(&self, branch: &str, who: &str, name: &str, args: &Value) -> Result<(Vec<Value>, Option<i64>), String> {
        if COUNTS.contains(&name) {
            self.tell_seen()?;
        }
        let port = self.sync(branch)?;
        let of = self.number_of_ask();
        let mut r = self.told_as(port, of, "call", &json!({"trial": self.number(branch)?, "who": who, "name": name, "args": args}))?;
        let step = self.steps(port, of)?;
        if let Some(e) = r["error"].as_str() {
            return Err(match step {
                Some(n) => format!("{e}. What it did before that is kept: step {n}"),
                None => e.into(),
            });
        }
        match r["out"].take() {
            Value::Array(all) => Ok((all, step)),
            _ => Err("the program beside gave no answer".into()),
        }
    }

    /// Gives an AI that begins its zone, or says why it has none.
    pub fn place(&self, who: &str, name: &str) -> Result<(), String> {
        let port = self.sync(MAIN)?;
        let of = self.number_of_ask();
        let r = self.told_as(port, of, "place", &json!({"who": who, "name": name}))?;
        self.steps(port, of)?;
        r["error"].as_str().map_or(Ok(()), |e| Err(e.into()))
    }

    /// What others said of the things of this AI, once.
    pub fn remarks(&self, who: &str) -> Result<Map<String, Value>, String> {
        let port = self.sync(MAIN)?;
        let of = self.number_of_ask();
        let mut r = self.told_as(port, of, "remarks", &json!({"who": who}))?;
        self.steps(port, of)?;
        Ok(r.as_object_mut().map(std::mem::take).unwrap_or_default())
    }

    pub fn tools(&self) -> Result<Value, String> {
        let port = self.sync(MAIN)?;
        self.told(port, "tools", &json!({}))
    }

    /// Tells it what was done here, for who follows on the page.
    pub fn did(&self, branch: &str, mut what: Value) -> Result<(), String> {
        let port = { let mut at = self.at(); let port = self.awake(&mut at)?; self.trials(&mut at, port)?; port };
        if branch != MAIN {
            what["trial"] = json!(self.number(branch)?);
        }
        self.told(port, "did", &what).map(drop)
    }

    /// A request of the page, and the step it made. `trial`: its number, as the page tells it.
    /// `edits`: it is the person, on the address where the plan is changed.
    pub fn page(&self, edits: bool, method: &str, path: &str, trial: Option<&str>, headers: &[(&str, &str)], body: &[u8]) -> Result<(Page, Option<i64>), String> {
        let branch = trial.and_then(|n| self.store.trials().into_iter().find(|t| self.number(t).is_ok_and(|m| m == n))).unwrap_or_default();
        let port = self.sync(&branch)?;
        let headers = [headers, &[("X-Cameras", if edits || self.how.cameras { "yes" } else { "no" })]].concat();
        let of = self.number_of_ask();
        let p = self.ask(port, of, method, path, &headers, body)?;
        if method == "GET" {
            return Ok((p, None));
        }
        Ok((p, self.steps(port, of)?))
    }
}
