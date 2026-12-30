//! A place at work: what is kept of it, its 3D, its photos, and what goes on, for who follows.
use crate::{bridge::Bridge, built::{Built, Ready3D}, images::{Image, Photos}, plane::{Point, dist}, scene::Scene, site::{Element, Photo}, store::{Key, MAIN, Refused, Store, Version}, zones::Held};
use serde_json::{Value, json};
use std::{collections::HashMap, path::Path, sync::{Arc, Mutex, OnceLock, mpsc::{RecvTimeoutError, SyncSender, sync_channel}}, time::{Duration, Instant}};
use tokio::sync::broadcast;

pub struct Place {
    pub store: Arc<Store>,
    pub ready: Ready3D,
    pub photos: Arc<Photos>,
    pub live: broadcast::Sender<Arc<str>>, // what goes on, as JSON
    warned: Mutex<HashMap<String, Vec<String>>>, // what an AI was told it would lose with a trial
    busy: Busy,
    beside: OnceLock<(Arc<Bridge>, SyncSender<(String, Value)>)>, // the tools seldom called, and what is told to who follows there
}

type Busy = Arc<Mutex<HashMap<String, Option<usize>>>>; // by AI: its tools that may write, at work or waiting for their turn; None: its trial begins, ends or is moved
const READS: [&str; 11] = ["above", "beside", "compare", "export", "heights", "holes", "look", "measure", "models", "next", "status"]; // these change nothing of the plan
const TOGETHER: Duration = Duration::from_secs(3); // what was compared is told together, this often
const TOLD: usize = 64; // things done that wait to be told: more are not

impl Place {
    pub fn open(folder: &Path) -> Result<Self, String> {
        let store = Arc::new(Store::open(&folder.join("plan.db")).map_err(|e| said(&e))?);
        Ok(Place { ready: Ready3D::new(store.clone()), store, photos: Arc::new(Photos::new(folder.join("photos"))), live: broadcast::channel(256).0, warned: Mutex::default(), busy: Busy::default(), beside: OnceLock::new() })
    }

    /// The other program goes with this place from now on.
    pub fn with(&self, bridge: Bridge) {
        let (send, all) = sync_channel::<(String, Value)>(TOLD);
        let bridge = Arc::new(bridge);
        let (to, here) = (bridge.clone(), self.store.clone());
        std::thread::spawn(move || {
            let mut last = Instant::now();
            loop {
                let done = match all.recv_timeout(TOGETHER) {
                    Ok((branch, what)) => to.did(&branch, what).or_else(|e| if here.now(&branch).is_none() { Ok(()) } else { Err(e) }), // its trial is over: nobody follows there
                    Err(RecvTimeoutError::Timeout) => Ok(()),
                    Err(RecvTimeoutError::Disconnected) => return,
                };
                // the plan is written there before what was compared is told: not for each picture
                let done = if last.elapsed() < TOGETHER { done } else { last = Instant::now(); done.and(to.tell_seen()) };
                if let Err(e) = done {
                    eprintln!("not told to who follows: {e}");
                }
            }
        });
        let _ = self.beside.set((bridge, send));
    }
    pub fn bridge(&self) -> Option<&Arc<Bridge>> {
        self.beside.get().map(|b| &b.0)
    }
    /// A tool done here, told to who follows on the page. Nobody waits for it.
    pub fn did(&self, branch: &str, what: Value) {
        if let Some((_, to)) = self.beside.get() {
            let _ = to.try_send((branch.into(), what));
        }
    }

    /// The image of a photo, as a version of the plan has it.
    pub fn image(&self, v: &Version, id: &str) -> Result<Arc<Image>, String> {
        let row = v.get(&Key::new("", "image", id)).ok_or_else(|| format!("no image is kept of {id}"))?;
        self.photos.open(row.body["file"].as_str().unwrap_or(""))
    }

    /// An AI that changes the plan for the first time is given its zone, or told why it has none.
    pub fn begins(&self, who: &str, name: &str) -> Result<(), String> {
        match self.bridge() {
            Some(b) if self.branch(who) == MAIN && self.store.now(MAIN).is_none_or(|v| Held::of(&v, who).is_none()) => b.place(who, name),
            _ => Ok(()),
        }
    }

    /// What an AI may change with this tool: nothing told, all of it. One that begins is given its zone.
    pub fn zone(&self, who: &str, name: &str) -> Result<Option<Held>, String> {
        if self.branch(who) != MAIN {
            return Ok(None); // alone in its trial
        }
        self.begins(who, name)?;
        let held = self.store.now(MAIN).and_then(|v| Held::of(&v, who));
        if held.as_ref().is_some_and(|h| !h.draws()) {
            return Err(format!("{who} makes objects and draws nothing ({name}): ask the AI whose zone holds the place; nothing was changed"));
        }
        Ok(held)
    }

    /// The plan an AI works on: its trial when it has one.
    pub fn branch(&self, who: &str) -> String {
        if !who.is_empty() && self.store.now(who).is_some() { who.into() } else { MAIN.into() }
    }

    pub fn built(&self, who: &str, season: &str) -> Result<Arc<Built>, String> {
        let branch = self.branch(who);
        let v = self.store.now(&branch).ok_or("no such trial")?;
        self.known(&v, season)?;
        self.ready.now(&branch, season)
    }

    /// The trial of this number, as the page tells it.
    pub fn numbered(&self, n: &str) -> Option<String> {
        self.store.trials().into_iter().find(|t| self.store.number(t).is_ok_and(|m| m.to_string() == n))
    }

    /// Refuses a plan of the place that is not there, with the names of those that are.
    pub fn known(&self, v: &Version, season: &str) -> Result<(), String> {
        if season.is_empty() || v.plans().contains(&season) {
            return Ok(());
        }
        Err(format!("no other plan is called {season}: there is {}", some(v.plans())))
    }

    /// Whether this was told already of a trial about to end; from now on it was.
    pub fn warned(&self, trial: &str, of: &[String]) -> bool {
        self.warned.lock().unwrap().insert(trial.into(), of.to_vec()).is_some_and(|had| had == of)
    }

    /// The plan this tool works on, that stays the same as long as what is given back is held.
    pub fn at_work(&self, who: &str, name: &str) -> Result<(String, Option<AtWork>), String> {
        if name == "zones" {
            return Ok((MAIN.into(), None)); // who works where is of the plan
        }
        let mut busy = self.busy.lock().unwrap(); // held: its trial cannot begin nor end in between
        if who.is_empty() || name == "trial" || READS.contains(&name) {
            return Ok((self.branch(who), None));
        }
        match busy.entry(who.into()).or_insert(Some(0)) {
            Some(n) => *n += 1,
            None => return Err("your trial begins, ends or is moved right now: call again; nothing was changed".into()),
        }
        Ok((self.branch(who), Some(AtWork { busy: self.busy.clone(), who: who.into() })))
    }
    /// The trial of this AI does not begin, end nor move under a tool of it that will write; and none begins to while what is given back is held.
    pub fn idle(&self, who: &str) -> Result<AtWork, String> {
        let mut busy = self.busy.lock().unwrap();
        if busy.contains_key(who) {
            return Err(format!("a tool of {who} is still at work: wait for its answer; nothing was changed"));
        }
        busy.insert(who.into(), None);
        Ok(AtWork { busy: self.busy.clone(), who: who.into() })
    }

    pub fn tell(&self, what: Value) {
        let _ = self.live.send(what.to_string().into()); // nobody follows: nothing to do
    }
}

pub struct AtWork {
    busy: Busy,
    who: String,
}
impl Drop for AtWork {
    fn drop(&mut self) {
        let mut busy = self.busy.lock().unwrap();
        match busy.get_mut(&self.who) {
            Some(Some(n)) if *n > 1 => *n -= 1,
            _ => { busy.remove(&self.who); }
        }
    }
}

/// How to take back a change, for its answer.
pub fn back(step: i64) -> String {
    format!("erase, back_to {step}")
}

/// What a change that was refused says to who asked for it.
pub fn said(e: &Refused) -> String {
    match e {
        Refused::Disk(e) => format!("it could not be written ({e}): nothing was changed"),
        Refused::Taken(keys) => format!("changed by someone else since: {}", some(keys.iter().map(|k| k.id.clone()))),
        Refused::Unknown(what) => format!("there is no {what}"),
        Refused::Unsound(why) => format!("the plan would not hold together: {}", some(why)),
        Refused::Held(why) => why.clone(),
    }
}

/// The first of a long list, and how many more there are.
pub fn some<T: ToString>(all: impl IntoIterator<Item = T>) -> String {
    let all: Vec<_> = all.into_iter().map(|v| v.to_string()).collect();
    match all.len() {
        0 => "none".into(),
        n if n <= 12 => all.join(", "),
        n => format!("{} and {} more", all[..12].join(", "), n - 12),
    }
}

/// A name without what people write one way or the other: capitals, dashes, spaces.
fn loose(name: &str) -> String {
    name.to_lowercase().split(|c: char| c.is_whitespace() || ",._-".contains(c)).filter(|w| !w.is_empty()).collect::<Vec<_>>().join(" ")
}

/// How alike two names are, from 0 to 1: the pairs of letters they share.
fn alike(a: &str, b: &str) -> f64 {
    let pairs = |s: &str| -> Vec<(char, char)> { let c: Vec<char> = loose(s).chars().collect(); c.windows(2).map(|w| (w[0], w[1])).collect() };
    let (a, mut b) = (pairs(a), pairs(b));
    let all = a.len() + b.len();
    let both = a.iter().filter(|p| b.iter().position(|q| q == *p).map(|i| b.swap_remove(i)).is_some()).count();
    2. * both as f64 / all.max(1) as f64
}

/// The names closest to one that nobody has.
pub fn nearest<'a>(name: &str, names: impl IntoIterator<Item = &'a str>) -> String {
    let mut all: Vec<_> = names.into_iter().map(|n| (alike(name, n), n)).collect();
    all.sort_by(|a, b| b.0.total_cmp(&a.0).then(a.1.cmp(b.1)));
    all.dedup();
    let near: Vec<_> = all.iter().filter(|a| a.0 > 0.4).take(5).map(|a| a.1).collect();
    if near.is_empty() { format!("there are: {}", some(all.iter().map(|a| a.1))) } else { format!("the closest: {}", near.join(", ")) }
}

/// The one that has this identifier or this name; else the only one whose name differs by its capitals, dashes or spaces.
pub fn find<'a, T>(all: &'a [Arc<T>], of: impl Fn(&T) -> (&str, &str), name: &str, what: &str) -> Result<&'a Arc<T>, String> {
    let name = name.trim();
    if let Some(o) = all.iter().find(|o| of(o).0 == name) {
        return Ok(o);
    }
    let mut found: Vec<_> = all.iter().filter(|o| of(o).1.trim().to_lowercase() == name.to_lowercase()).collect();
    if found.is_empty() {
        found = all.iter().filter(|o| loose(of(o).1) == loose(name)).collect();
    }
    match found[..] {
        [one] => Ok(one),
        [] => Err(format!("no {what} {name}; {}", nearest(name, all.iter().map(|o| of(o).1)))),
        _ => Err(format!("{} are called {name}: give the identifier of the one you mean ({})", found.len(), some(found.iter().map(|o| of(o).0)))),
    }
}
pub fn element<'a>(s: &'a Scene, name: &str) -> Result<&'a Arc<Element>, String> {
    find(&s.plan.site.elements, |e| (&e.id, &e.name), name, "thing drawn")
}
pub fn photo<'a>(s: &'a Scene, name: &str) -> Result<&'a Arc<Photo>, String> {
    find(&s.plan.photos, |c| (&c.id, &c.name), name, "photo")
}

/// The height of the ground as the photos were laid on it: from the marks that stand on it alone, every two metres and in a straight line between.
fn relief(marks: &[Arc<crate::site::Mark>], [x, y]: Point) -> f64 {
    let node = |i: f64, j: f64| {
        let (all, z) = marks.iter().filter(|m| !m.raised).filter_map(|m| Some((m.place()?, m.z?))).fold((0., 0.), |(w, s), (p, z)| {
            let k = 1. / ((2. * i - p[0]).powi(2) + (2. * j - p[1]).powi(2) + 0.25);
            (w + k, s + k * z)
        });
        if all > 0. { z / all } else { 0. }
    };
    let (i, j) = ((x / 2.).floor(), (y / 2.).floor());
    let (a, b) = (x / 2. - i, y / 2. - j);
    (node(i, j) * (1. - a) + node(i + 1., j) * a) * (1. - b) + (node(i, j + 1.) * (1. - a) + node(i + 1., j + 1.) * a) * b
}

/// A place as an AI tells it: a mark, a place of the plan, or a pixel of a laid photo, on the ground or `up_m` above it.
#[derive(Clone, Debug, serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Spot {
    pub mark: Option<String>,
    pub plan: Option<Point>,
    pub photo: Option<String>,
    pub image: Option<Point>,
    #[serde(default)]
    pub up_m: f64,
    pub along: Option<String>,
}

impl Spot {
    /// Where it is, and how sure in metres when something tells it.
    pub fn at(&self, s: &Scene) -> Result<(Point, Option<f64>), String> {
        if let Some(p) = self.plan {
            return Ok((p, None)); // as typed: nothing says how sure
        }
        let marks = &s.plan.marks.marks;
        if let Some(name) = &self.mark {
            let m = find(marks, |m| (&m.id, &m.name), name, "mark")?;
            let p = m.place().ok_or_else(|| format!("{} has no place yet: click it in photos, then adjust", m.name))?;
            return Ok((p, Some(m.margin_m.unwrap_or(0.))));
        }
        let (Some(name), Some(uv)) = (&self.photo, self.image) else { return Err("a place is told by mark, by plan [x, y], or by photo and image [x, y]".into()) };
        let c = photo(s, name)?;
        let eye = s.eye(&c.id).ok_or_else(|| format!("{} is not placed yet, or is a view from above", c.name))?;
        // the height is read where the sight meets the ground, which depends on the height
        let ground = |p: Point| relief(marks, p) + self.up_m;
        let (mut z, mut at) = (ground([eye.at[0], eye.at[1]]), None);
        for _ in 0..20 {
            at = eye.ground(uv, z);
            let Some(p) = at else { break };
            z = ground(p);
        }
        let p = at.ok_or_else(|| format!("{uv:?} in {} is not {}: its sight never comes down to it", c.name, if self.up_m == 0. { "on the ground".into() } else { format!("{} m above the ground", self.up_m) }))?;
        let far = dist(p, [eye.at[0], eye.at[1]]);
        let click = far * far * eye.size[0].max(eye.size[1]) * s.plan.site.settings.photo_click_share / (eye.focal * (eye.at[2] - z).abs().max(0.1));
        let mut held: Vec<f64> = marks.iter().filter(|m| c.marks.iter().any(|k| k.mark == m.id)).filter_map(|m| m.margin_m).collect();
        held.sort_by(f64::total_cmp);
        Ok((p.map(|v| crate::plane::round(v, 2)), Some(click.hypot(held.get(held.len() / 2).copied().unwrap_or(0.))))) // the click, and what holds the photo itself
    }
}

/// What a tool answers: words as JSON, and pictures.
pub enum Told {
    Json(Value),
    Picture(Vec<u8>), // JPEG
    /// A picture of the other program, as it is sent.
    Sent(Value),
}
pub type Answer = Result<Vec<Told>, String>;

pub fn metres(v: f64) -> Value {
    json!(crate::plane::round(v, 2))
}
