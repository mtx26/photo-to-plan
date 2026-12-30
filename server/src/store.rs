//! What is kept of the plans of a place, in one SQLite file: a line for each thing, and one for each change. All of it is in memory as well, as
//! versions that share what did not change: who reads keeps the version it began with, and nobody waits for anybody.
//!
//! A trial is a version of its own that shares all it did not change with the plan (`branch`). A change is on the disk before it is answered.
use rusqlite::{Connection, OptionalExtension, Transaction, params};
use serde::de::DeserializeOwned;
use serde_json::Value;
use std::{any::Any, collections::{BTreeMap, HashMap, HashSet}, path::Path, sync::{Arc, Mutex, OnceLock, RwLock}};

/// The plan itself, not a trial.
pub const MAIN: &str = "";
pub const PAGE: &str = "the page"; // who the person is, among those who change the plan

const TABLES: &str = "
CREATE TABLE IF NOT EXISTS row (branch TEXT, plan TEXT, kind TEXT, id TEXT, place REAL NOT NULL, body TEXT, base TEXT, PRIMARY KEY (branch, plan, kind, id)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS change (n INTEGER PRIMARY KEY AUTOINCREMENT, branch TEXT NOT NULL, at INTEGER NOT NULL, who TEXT NOT NULL, what TEXT NOT NULL, undone INTEGER);
CREATE TABLE IF NOT EXISTS undoing (n INTEGER, m INTEGER, PRIMARY KEY (n, m)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS was (n INTEGER, plan TEXT, kind TEXT, id TEXT, place REAL, body TEXT, PRIMARY KEY (n, plan, kind, id)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS was_of ON was (plan, kind, id, n);
CREATE TABLE IF NOT EXISTS trial (name TEXT PRIMARY KEY, n INTEGER NOT NULL, began INTEGER NOT NULL, at INTEGER NOT NULL, report TEXT) WITHOUT ROWID;
";

/// One thing as it is kept: a thing drawn, a model, a photo laid, a height told... `place`: where it comes among those of its kind.
pub struct Row {
    pub id: String,
    pub place: f64,
    pub body: Value,
    read: OnceLock<Arc<dyn Any + Send + Sync>>,
}
impl Row {
    fn new(id: &str, place: f64, body: Value) -> Arc<Self> {
        Arc::new(Row { id: id.into(), place, body, read: OnceLock::new() })
    }
    /// The same as the program works with it, read once for all the versions that share it.
    pub fn read<T: DeserializeOwned + Send + Sync + 'static>(&self) -> Result<Arc<T>, String> {
        if let Some(Ok(v)) = self.read.get().map(|v| v.clone().downcast()) {
            return Ok(v);
        }
        let v = Arc::new(T::deserialize(&self.body).map_err(|e| format!("{}: {e}", self.id))?);
        let _ = self.read.set(v.clone());
        Ok(v)
    }
}

const STEPS_KEPT: f64 = 300.; // the setting `steps_kept`
/// What is kept beside a plan and is no change of it: who works where, what was looked at, found alike, said of it. Not among the steps.
pub const QUIET: [&str; 6] = ["alike", "compared", "lent", "remarks", "shown", "zones"];

/// Which thing: of which plan of the place ("" for the main one, or another season), of which kind, its identifier.
#[derive(Clone, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct Key {
    pub plan: String,
    pub kind: String,
    pub id: String,
}
impl Key {
    pub fn new(plan: &str, kind: &str, id: &str) -> Self {
        Key { plan: plan.into(), kind: kind.into(), id: id.into() }
    }
}

/// What a thing becomes: its place and what is kept of it, or nothing when it is taken off.
pub type Edit = (Key, Option<(f64, Value)>);

/// All that is kept, as it was after the change `n`.
#[derive(Clone, Default)]
pub struct Version {
    pub n: i64,
    tables: BTreeMap<(String, String), Arc<Vec<Arc<Row>>>>,
}

impl Version {
    /// Those of one kind, in order.
    pub fn all(&self, plan: &str, kind: &str) -> &[Arc<Row>] {
        self.tables.get(&(plan.to_string(), kind.to_string())).map_or(&[], |t| t)
    }
    pub fn get(&self, k: &Key) -> Option<&Arc<Row>> {
        self.all(&k.plan, &k.kind).iter().find(|r| r.id == k.id)
    }
    /// The other plans of the place.
    pub fn plans(&self) -> Vec<&str> {
        let mut all: Vec<_> = self.tables.keys().map(|k| &*k.0).filter(|p| !p.is_empty()).collect();
        all.dedup();
        all
    }
    /// A place after all those of a kind.
    pub fn last(&self, plan: &str, kind: &str) -> f64 {
        self.all(plan, kind).last().map_or(1., |r| r.place + 1.)
    }
    /// Whether both hold the very same lines of a kind: tables that did not change are shared.
    pub fn same(&self, other: &Version, plan: &str, kind: &str) -> bool {
        let of = |v: &Version| v.tables.get(&(plan.to_string(), kind.to_string())).map(Arc::as_ptr);
        of(self) == of(other)
    }
    /// The plan each kind of line is of, and the kind.
    pub fn kinds(&self) -> impl Iterator<Item = (&str, &str)> {
        self.tables.keys().map(|k| (&*k.0, &*k.1))
    }
    /// Whether the plan is the same, whatever was looked at meanwhile.
    pub fn as_drawn(&self, other: &Version) -> bool {
        self.kinds().chain(other.kinds()).all(|(p, k)| QUIET.contains(&k) || self.same(other, p, k))
    }
    /// Made of these lines alone.
    pub fn of(lines: &[Edit]) -> Self {
        Version::default().with(0, lines)
    }
    /// The same with these edits: only the tables they touch are made again.
    fn with(&self, n: i64, edits: &[Edit]) -> Self {
        let mut out = Version { n, tables: self.tables.clone() };
        let mut by: BTreeMap<(&str, &str), HashMap<&str, &Option<(f64, Value)>>> = BTreeMap::new();
        for (k, to) in edits {
            by.entry((&k.plan, &k.kind)).or_default().insert(&k.id, to);
        }
        for ((plan, kind), to) in by {
            let mut rows: Vec<_> = self.all(plan, kind).iter().filter(|r| !to.contains_key(&*r.id)).cloned().collect();
            rows.extend(to.into_iter().filter_map(|(id, v)| v.as_ref().map(|(place, body)| Row::new(id, *place, body.clone()))));
            rows.sort_by(|a, b| a.place.total_cmp(&b.place).then_with(|| a.id.cmp(&b.id)));
            let key = (plan.to_string(), kind.to_string());
            if rows.is_empty() { out.tables.remove(&key) } else { out.tables.insert(key, Arc::new(rows)) };
        }
        out
    }
    pub fn edit(&self, k: &Key) -> Edit {
        (k.clone(), self.get(k).map(|r| (r.place, r.body.clone())))
    }
}

#[derive(Clone, Debug)]
pub struct Change {
    pub n: i64,
    pub at: i64, // seconds since 1970
    pub who: String,
    pub what: String,
    pub undone: bool,
}

/// What came of a trial put in the plan.
pub struct Brought {
    pub version: Arc<Version>,
    pub came: Vec<Key>,
    pub stays: Vec<(Key, String)>,
    pub stands: Vec<Key>, // both changed the same of them: the plan keeps its own
    pub kept: Vec<Key>,   // the trial keeps its own of these
}

/// One thing of a trial that is not as the plan has it: how the plan and the trial have it, and how it was before either changed it.
struct Apart {
    key: Key,
    here: Option<(f64, Value)>,
    was: Option<Value>,
    there: Option<(f64, Value)>,
}
impl Apart {
    /// What both did, together; and where they did not do the same, the version of `stands`.
    fn met(&self, stands: Stands) -> (Edit, bool) {
        let mut lost = false;
        let of = |v: &'_ Option<(f64, Value)>| v.as_ref().map(|v| v.1.clone());
        let body = merged(of(&self.here).as_ref(), self.was.as_ref(), of(&self.there).as_ref(), stands, &mut lost);
        let place = self.here.as_ref().or(self.there.as_ref()).map_or(0., |v| v.0);
        ((self.key.clone(), body.map(|b| (place, b))), lost)
    }
}

#[derive(Clone, Copy, PartialEq)]
enum Stands {
    Plan,
    Before,
    Trial,
}

/// `now` with what changed from `old` to `new` changed in it too, thing by thing and field by field. `lost`: both changed the same.
fn merged(now: Option<&Value>, old: Option<&Value>, new: Option<&Value>, stands: Stands, lost: &mut bool) -> Option<Value> {
    if old == new || now == new {
        return now.cloned();
    }
    if now == old {
        return if stands == Stands::Before { old } else { new }.cloned();
    }
    if let (Some(Value::Object(a)), Some(Value::Object(b)), Some(Value::Object(c))) = (now, old, new) {
        let mut out = a.clone();
        for k in b.keys().chain(c.keys().filter(|k| !b.contains_key(*k))) {
            match merged(a.get(k), b.get(k), c.get(k), stands, lost) {
                Some(v) => out.insert(k.clone(), v),
                None => out.remove(k),
            };
        }
        return Some(Value::Object(out));
    }
    if let (Some(Value::Array(a)), Some(Value::Array(b)), Some(Value::Array(c))) = (now, old, new) && let (Some(a), Some(b), Some(c)) = (by(a), by(b), by(c)) {
        let mut out: Vec<(String, Value)> = a.iter().map(|(k, v)| (k.clone(), (*v).clone())).collect();
        let of = |l: &[(String, &'_ Value)], k: &str| l.iter().find(|o| o.0 == k).map(|o| o.1.clone());
        for k in b.iter().chain(c.iter().filter(|o| of(&b, &o.0).is_none())).map(|o| &o.0) {
            let v = merged(of(&a, k).as_ref(), of(&b, k).as_ref(), of(&c, k).as_ref(), stands, lost);
            let at = out.iter().position(|o| o.0 == *k);
            match (at, v) {
                (Some(i), Some(v)) => out[i].1 = v,
                (Some(i), None) => drop(out.remove(i)),
                (None, Some(v)) => out.push((k.clone(), v)),
                (None, None) => {}
            }
        }
        return Some(out.into_iter().map(|o| o.1).collect());
    }
    *lost = true;
    match stands { Stands::Plan => now, Stands::Before => old, Stands::Trial => new }.cloned()
}

/// The things of a list, each by what tells it from the others; None when nothing does.
fn by(list: &[Value]) -> Option<Vec<(String, &Value)>> {
    let of = |o: &Value, keys: &[&str]| keys.iter().map(|k| o[*k].to_string()).collect::<Vec<_>>().join(" ");
    let mut seen = HashSet::new();
    list.iter().map(|o| {
        let o1 = o.as_object()?;
        let k = of(o, if o1.contains_key("id") { &["id", "part", "plan"] } else if o1.contains_key("mark") { &["mark", "at"] } else { &["kind", "marks", "photo"] });
        seen.insert(k.clone()).then_some((k, o))
    }).collect()
}

/// What goes together: a thing and all its heights, a photo and its images.
fn whose(k: &Key) -> (String, String, String) {
    let thing = matches!(&*k.kind, "element" | "opening" | "space" | "height");
    let photo = matches!(&*k.kind, "photo" | "image");
    let id = if thing { k.id.split('/').next().unwrap_or("") } else { k.id.strip_suffix(".asis").filter(|_| photo).unwrap_or(&k.id) };
    (k.plan.clone(), if thing { "thing" } else if photo { "photo" } else { &*k.kind }.into(), id.into())
}

#[derive(Debug)]
pub enum Refused {
    /// It could not be written: nothing changed.
    Disk(String),
    /// Somebody else changed these meanwhile.
    Taken(Vec<Key>),
    Unknown(String),
    /// The plan would not hold together.
    Unsound(Vec<String>),
    /// Who asks may not.
    Held(String),
}
impl From<rusqlite::Error> for Refused {
    fn from(e: rusqlite::Error) -> Self {
        Refused::Disk(e.to_string())
    }
}
type Done<T> = Result<T, Refused>;

pub struct Store {
    file: Mutex<Connection>, // who changes something holds it
    now: RwLock<HashMap<String, Arc<Version>>>, // by branch
}

impl Store {
    pub fn open(path: &Path) -> Done<Self> {
        let file = Connection::open(path)?;
        file.pragma_update(None, "journal_mode", "WAL")?;
        file.pragma_update(None, "synchronous", "FULL")?;
        file.execute_batch(TABLES)?;
        let mut now: HashMap<String, Arc<Version>> = HashMap::new();
        {
            let n: i64 = file.query_row("SELECT coalesce(max(n), 0) FROM change", [], |r| r.get(0))?;
            let mut names = vec![MAIN.to_string()];
            names.extend(file.prepare("SELECT name FROM trial")?.query_map([], |r| r.get(0))?.collect::<Result<Vec<String>, _>>()?);
            let mut rows = file.prepare("SELECT plan, kind, id, place, body FROM row WHERE branch = ?")?;
            for name in names {
                let edits = rows.query_map([&name], |r| Ok((Key { plan: r.get(0)?, kind: r.get(1)?, id: r.get(2)? }, r.get(3)?, r.get::<_, Option<String>>(4)?)))?;
                let edits = edits.map(|e| {
                    let (k, place, body) = e?;
                    let body = body.map(|b| serde_json::from_str(&b).map_err(|e| Refused::Disk(format!("{k:?}: {e}")))).transpose()?;
                    Ok((k, body.map(|b| (place, b))))
                }).collect::<Done<Vec<Edit>>>()?;
                // a trial stands on the plan as it was when they parted: what each thing was before the first change since
                let mut from = now.get(MAIN).map_or_else(Version::default, |v| (**v).clone());
                if name != MAIN {
                    let mut since = file.prepare("SELECT w.plan, w.kind, w.id, w.place, w.body FROM was w JOIN change c ON c.n = w.n WHERE c.branch = '' AND w.n > (SELECT began FROM trial WHERE name = ?) ORDER BY w.n DESC")?;
                    let mut had: HashMap<Key, Option<(f64, Value)>> = HashMap::new();
                    let mut rows = since.query([&name])?;
                    while let Some(r) = rows.next()? {
                        let body = r.get::<_, Option<String>>(4)?.map(|b| serde_json::from_str(&b).map_err(|e| Refused::Disk(e.to_string()))).transpose()?;
                        let place: Option<f64> = r.get(3)?;
                        had.insert(Key { plan: r.get(0)?, kind: r.get(1)?, id: r.get(2)? }, body.map(|b| (place.unwrap_or(0.), b)));
                    }
                    from = from.with(n, &had.into_iter().collect::<Vec<_>>());
                }
                now.insert(name, Arc::new(from.with(n, &edits)));
            }
        }
        Ok(Store { file: Mutex::new(file), now: RwLock::new(now) })
    }

    /// The plan, or a trial, as it is now.
    pub fn now(&self, branch: &str) -> Option<Arc<Version>> {
        self.now.read().unwrap().get(branch).cloned()
    }

    /// Works out a change of the plan as it is, and keeps it. Changes come one after the other, reading goes on meanwhile.
    pub fn change<T, E: From<Refused>>(&self, branch: &str, who: &str, what: &str, work: impl FnOnce(&Version) -> Result<(Vec<Edit>, T), E>) -> Result<(Arc<Version>, T), E> {
        let mut file = self.file.lock().unwrap_or_else(|e| e.into_inner());
        let from = self.now(branch).ok_or_else(|| Refused::Unknown(branch.into()))?;
        let (edits, out) = work(&from)?;
        let edits: Vec<Edit> = edits.into_iter().filter(|e| from.edit(&e.0) != *e).collect();
        if edits.is_empty() {
            return Ok((from, out)); // nothing to undo either
        }
        let quiet = edits.iter().all(|e| QUIET.contains(&&*e.0.kind));
        if !quiet {
            // what `work` relied on may have gone while it was worked out. The page writes the clicks, then the marks they are on
            let wrong = crate::sound::wrong(&from, &from.with(from.n, &edits), &edits, false);
            if !wrong.is_empty() {
                return Err(Refused::Unsound(wrong).into());
            }
        }
        let what = if quiet { "" } else { what };
        let n = self.keep(&mut file, branch, &from, who, what, &edits)?;
        Ok((self.set(branch, &from, n, &edits), out))
    }

    fn set(&self, branch: &str, from: &Version, n: i64, edits: &[Edit]) -> Arc<Version> {
        let to = Arc::new(from.with(n, edits));
        let mut now = self.now.write().unwrap();
        now.insert(branch.into(), to.clone());
        to
    }

    fn keep(&self, file: &mut Connection, branch: &str, from: &Version, who: &str, what: &str, edits: &[Edit]) -> Done<i64> {
        let t = file.transaction()?;
        let n = write(&t, branch, from, who, what, edits)?;
        t.commit()?;
        Ok(n)
    }

    /// Whether this step is known, of the plan or of this branch. Going back to one that is not, such as that of a trial since it was brought up to date,
    /// would take back something else.
    pub fn kept(&self, branch: &str, n: i64) -> Done<bool> {
        let file = self.file.lock().unwrap_or_else(|e| e.into_inner());
        Ok(file.query_row("SELECT EXISTS (SELECT 1 FROM change WHERE n = ?1 AND branch IN ('', ?2))", params![n, branch], |r| r.get(0))?)
    }

    /// The last changes of a branch, the latest first; those of one AI alone when `who` is told.
    pub fn changes(&self, branch: &str, who: Option<&str>, most: usize) -> Done<Vec<Change>> {
        let file = self.file.lock().unwrap_or_else(|e| e.into_inner());
        let mut q = file.prepare_cached("SELECT n, at, who, what, undone IS NOT NULL FROM change WHERE branch = ?1 AND what <> '' AND (?2 IS NULL OR who = ?2) ORDER BY n DESC LIMIT ?3")?;
        let all = q.query_map(params![branch, who, most as i64], |r| Ok(Change { n: r.get(0)?, at: r.get(1)?, who: r.get(2)?, what: r.get(3)?, undone: r.get(4)? }))?.collect::<Result<_, _>>()?;
        Ok(all)
    }

    /// How many things a change touched, and the first of them, each as it was before.
    pub fn touched(&self, n: i64, most: usize) -> Done<(usize, Vec<(Key, Option<Value>)>)> {
        let file = self.file.lock().unwrap_or_else(|e| e.into_inner());
        let many: i64 = file.query_row("SELECT count(*) FROM was WHERE n = ?", [n], |r| r.get(0))?;
        let mut q = file.prepare_cached("SELECT plan, kind, id, body FROM was WHERE n = ?1 ORDER BY kind, id LIMIT ?2")?;
        let all = q.query_map(params![n, most as i64], |r| Ok((Key { plan: r.get(0)?, kind: r.get(1)?, id: r.get(2)? }, r.get::<_, Option<String>>(3)?)))?.collect::<Result<Vec<_>, _>>()?;
        Ok((many as usize, all.into_iter().map(|(k, b)| (k, b.and_then(|b| serde_json::from_str(&b).ok()))).collect()))
    }

    /// Takes back these changes, and nothing that others did: what somebody else changed since stays, and is told. Refused when that is all. This is a
    /// change like the others: it can be taken back too.
    pub fn undo(&self, branch: &str, who: &str, what: &str, those: &[i64], held: impl Fn(&Version, &[Edit]) -> Option<String>) -> Done<(Arc<Version>, Vec<Key>)> {
        let mut file = self.file.lock().unwrap_or_else(|e| e.into_inner());
        let from = self.now(branch).ok_or_else(|| Refused::Unknown(branch.into()))?;
        let mut those = those.to_vec();
        those.sort_unstable_by(|a, b| b.cmp(a));
        those.dedup();
        let mut back: BTreeMap<Key, Option<(f64, Value)>> = BTreeMap::new();
        let mut taken = HashSet::new();
        for &n in &those {
            let known: Option<i64> = file.query_row("SELECT n FROM change WHERE n = ?1 AND branch = ?2", params![n, branch], |r| r.get(0)).optional()?;
            if known.is_none() {
                return Err(Refused::Unknown(format!("change {n}")));
            }
            let mut q = file.prepare_cached("SELECT plan, kind, id, place, body FROM was WHERE n = ?")?;
            let mut later = file.prepare_cached("SELECT c.n FROM was w JOIN change c ON c.n = w.n WHERE w.plan = ?1 AND w.kind = ?2 AND w.id = ?3 AND w.n > ?4 AND c.branch = ?5 AND c.undone IS NULL")?;
            let mut rows = q.query([n])?;
            while let Some(r) = rows.next()? {
                let k = Key { plan: r.get(0)?, kind: r.get(1)?, id: r.get(2)? };
                let since = later.query_map(params![k.plan, k.kind, k.id, n, branch], |r| r.get(0))?.collect::<Result<Vec<i64>, _>>()?;
                if since.iter().any(|m| !those.contains(m)) {
                    taken.insert(k.clone());
                }
                let body = r.get::<_, Option<String>>(4)?.map(|b| serde_json::from_str(&b).map_err(|e| Refused::Disk(e.to_string()))).transpose()?;
                let place: Option<f64> = r.get(3)?;
                back.insert(k, body.map(|b| (place.unwrap_or(0.), b))); // the oldest comes last, and stays
            }
        }
        let mut taken: Vec<_> = taken.into_iter().filter(|k| from.edit(k).1 != back[k]).collect();
        taken.sort();
        back.retain(|k, _| taken.binary_search(k).is_err());
        if back.is_empty() && !taken.is_empty() {
            return Err(Refused::Taken(taken));
        }
        let edits: Vec<Edit> = back.into_iter().filter(|e| from.edit(&e.0) != *e).collect();
        if edits.is_empty() {
            return Err(Refused::Unknown("change of yours left to take back".into()));
        }
        if let Some(why) = held(&from, &edits) {
            return Err(Refused::Held(why));
        }
        stands(&from, &from, &edits)?;
        let t = file.transaction()?;
        let n = write(&t, branch, &from, who, what, &edits)?;
        for &m in &those {
            t.execute("UPDATE change SET undone = ?1 WHERE n = ?2", params![n, m])?;
            t.execute("INSERT INTO undoing VALUES (?1, ?2)", params![n, m])?;
            // what this one had taken back, done before all of these, is there again
            t.execute("UPDATE change SET undone = NULL WHERE n < ?1 AND undone = ?2", params![those.last(), m])?;
        }
        t.commit()?;
        Ok((self.set(branch, &from, n, &edits), taken))
    }

    /// A version of its own to try something in: nothing is copied.
    pub fn start(&self, name: &str) -> Done<Arc<Version>> {
        let file = self.file.lock().unwrap_or_else(|e| e.into_inner());
        if name == MAIN || self.now(name).is_some() {
            return Err(Refused::Unknown(name.into()));
        }
        let from = self.now(MAIN).unwrap();
        file.execute("INSERT INTO trial VALUES (?1, (SELECT coalesce(max(n), 0) + 1 FROM trial), ?2, ?3, NULL)", params![name, from.n, now()])?;
        self.now.write().unwrap().insert(name.into(), from.clone());
        Ok(from)
    }

    /// A trial of another program, as it was: its number, when it began, its report.
    pub fn take_trial(&self, name: &str, n: i64, at: i64, report: Option<&str>) -> Done<()> {
        self.start(name)?;
        let file = self.file.lock().unwrap_or_else(|e| e.into_inner());
        file.execute("UPDATE trial SET n = ?1, at = ?2, report = ?3 WHERE name = ?4", params![n, at, report, name])?;
        Ok(())
    }

    /// A change made with another program: its number, when it was kept by it, and its hour.
    pub fn take_change(&self, branch: &str, of: (Option<i64>, i64), who: &str, what: &str, work: impl FnOnce(&Version) -> Vec<Edit>) -> Done<()> {
        let mut file = self.file.lock().unwrap_or_else(|e| e.into_inner());
        let from = self.now(branch).ok_or_else(|| Refused::Unknown(branch.into()))?;
        let edits: Vec<Edit> = work(&from).into_iter().filter(|e| from.edit(&e.0) != *e).collect();
        if !edits.is_empty() {
            let t = file.transaction()?;
            let n = write_as(&t, of, branch, &from, who, what, &edits)?;
            t.commit()?;
            self.set(branch, &from, n, &edits);
        }
        Ok(())
    }

    /// Nothing is left beside the file.
    pub fn close(self) -> Done<()> {
        self.file.into_inner().unwrap_or_else(|e| e.into_inner()).close().map_err(|e| e.1.into())
    }

    /// The rows of a trial, written again: what it has that the plan has not, and of what both changed how it was before.
    fn left(t: &Transaction, name: &str, began: i64, main: &Version, own: &[(Edit, Option<Option<Value>>)]) -> Done<Vec<Edit>> {
        t.execute("DELETE FROM row WHERE branch = ?", [name])?;
        let mut out = vec![];
        for ((k, to), base) in own.iter().filter(|o| main.edit(&o.0.0).1.map(|v| v.1) != o.0.1.as_ref().map(|v| v.1.clone())) {
            let base = base.as_ref().map(|b| b.as_ref().map_or("null".to_string(), Value::to_string));
            t.execute("INSERT INTO row VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)", params![name, k.plan, k.kind, k.id, to.as_ref().map_or(0., |v| v.0), to.as_ref().map(|v| v.1.to_string()), base])?;
            out.push((k.clone(), to.clone()));
        }
        t.execute("UPDATE trial SET began = ?1 WHERE name = ?2", params![began, name])?;
        Ok(out)
    }

    /// Takes in what the others did in the plan since, field by field. Of what both changed the same, the plan stands, and it is told.
    pub fn update(&self, name: &str) -> Done<(Arc<Version>, Vec<Key>)> {
        let mut file = self.file.lock().unwrap_or_else(|e| e.into_inner());
        let main = self.now(MAIN).unwrap();
        let (mut own, mut lost) = (vec![], vec![]);
        for a in self.apart(&file, name)? {
            let (e, both) = a.met(Stands::Plan);
            if both {
                lost.push(a.key);
            }
            own.push((e, None));
        }
        let edits: Vec<Edit> = own.iter().map(|o: &(Edit, _)| o.0.clone()).filter(|e| main.edit(&e.0) != *e).collect();
        stands(&*self.now(name).ok_or_else(|| Refused::Unknown(name.into()))?, &main, &edits)?;
        let t = file.transaction()?;
        let left = Self::left(&t, name, main.n, &main, &own)?;
        let n = Self::anew(&t, name)?;
        t.commit()?;
        Ok((self.set(name, &main, n, &left), lost))
    }

    /// What the trial changed becomes a change of the plan, thing by thing: all that is told of one comes, or none of it. `held` gives a reason for
    /// what does not come. Of what both changed the same, the plan keeps its own and the trial its own.
    pub fn bring(&self, name: &str, who: &str, what: &str, held: impl Fn(&Version, &Edit) -> Option<String>) -> Done<Brought> {
        let mut file = self.file.lock().unwrap_or_else(|e| e.into_inner());
        let from = self.now(MAIN).unwrap();
        let mut out = Brought { version: from.clone(), came: vec![], stays: vec![], stands: vec![], kept: vec![] };
        let all = self.apart(&file, name)?;
        let quiet = |a: &Apart| QUIET.contains(&&*a.key.kind);
        let mut stay = HashSet::new();
        for a in all.iter().filter(|a| !quiet(a)) {
            // as it is in the trial, and as it would be in the plan: what others did to it since is in there
            if let Some(why) = held(&from, &(a.key.clone(), a.there.clone())).or_else(|| held(&from, &a.met(Stands::Plan).0)) {
                out.stays.push((a.key.clone(), why));
                stay.insert(whose(&a.key));
            }
        }
        let (mut edits, mut own) = (vec![], vec![]);
        for a in all.iter().filter(|a| !quiet(a)) {
            let ((e, both), stays) = (a.met(Stands::Plan), stay.contains(&whose(&a.key)));
            if both {
                out.kept.push(a.key.clone());
                own.push((a.met(Stands::Trial).0, Some(a.met(Stands::Before).0.1.map(|v| v.1))));
            } else if stays {
                own.push((e.clone(), None));
            }
            if !stays {
                if both { out.stands.push(a.key.clone()) } else { out.came.push(a.key.clone()) }
                edits.push(e);
            }
        }
        // found alike in the trial: so it is in the plan, when it is the same there
        for a in all.iter().filter(|a| quiet(a)) {
            let thing = Key::new(&a.key.plan, "element", &a.key.id);
            let same = !stay.contains(&whose(&thing)) && !out.kept.iter().any(|k| whose(k) == whose(&thing)) && held(&from, &self.now(name).unwrap().edit(&thing)).is_none();
            if a.key.kind == "alike" && same && a.there.as_ref().is_some_and(|v| v.1.get("unseen").is_none()) {
                edits.push((a.key.clone(), a.there.clone()));
            } else {
                own.push(((a.key.clone(), a.there.clone()), None));
            }
        }
        edits.retain(|e| from.edit(&e.0) != *e);
        stands(&from, &from, &edits)?;
        let t = file.transaction()?;
        let n = if edits.is_empty() { from.n } else { write(&t, MAIN, &from, who, what, &edits)? };
        let main = from.with(n, &edits);
        let left = Self::left(&t, name, n, &main, &own)?;
        let next = Self::anew(&t, name)?;
        t.commit()?;
        if !edits.is_empty() {
            out.version = self.set(MAIN, &from, n, &edits);
        }
        self.set(name, &out.version, next, &left);
        Ok(out)
    }

    /// The number of a trial that stands on the plan as it is now. Its steps go: they tell of things as they were on another, and one taken back would
    /// undo what somebody did in the plan.
    fn anew(t: &Transaction, name: &str) -> Done<i64> {
        forget(t, name, i64::MAX)?;
        t.execute("INSERT INTO change (branch, at, who, what) VALUES (?1, ?2, ?1, '')", params![name, now()])?;
        Ok(t.last_insert_rowid())
    }

    /// How the things of a trial that another program made were before it: where the plan changed them too, both are told apart.
    pub fn stood_on(&self, name: &str, base: &[Edit]) -> Done<()> {
        let mut file = self.file.lock().unwrap_or_else(|e| e.into_inner());
        let (main, base) = (self.now(MAIN).unwrap(), Version::of(base));
        let there = self.now(name).ok_or_else(|| Refused::Unknown(name.into()))?;
        let t = file.transaction()?;
        for (plan, kind) in there.kinds().chain(main.kinds()).chain(base.kinds()).filter(|k| !QUIET.contains(&k.1)).collect::<HashSet<_>>() {
            for id in main.all(plan, kind).iter().chain(base.all(plan, kind)).map(|r| &r.id).collect::<HashSet<_>>() {
                let k = Key::new(plan, kind, id);
                let of = |v: &Version| v.get(&k).map(|r| r.body.clone());
                if of(&base) != of(&main) {
                    t.execute("UPDATE row SET base = ?1 WHERE branch = ?2 AND plan = ?3 AND kind = ?4 AND id = ?5", params![of(&base).unwrap_or_default().to_string(), name, plan, kind, id])?;
                }
            }
        }
        t.commit()?;
        Ok(())
    }

    /// Forgets a trial, with what was only there.
    pub fn end(&self, name: &str) -> Done<()> {
        let mut file = self.file.lock().unwrap_or_else(|e| e.into_inner());
        if name == MAIN || self.now(name).is_none() {
            return Err(Refused::Unknown(name.into()));
        }
        let t = file.transaction()?;
        t.execute("DELETE FROM row WHERE branch = ?", [name])?;
        forget(&t, name, i64::MAX)?;
        t.execute("DELETE FROM trial WHERE name = ?", [name])?;
        t.commit()?;
        self.now.write().unwrap().remove(name);
        Ok(())
    }

    /// What only a trial has: all that `back` or `end` is about.
    pub fn own(&self, name: &str) -> Done<Vec<Key>> {
        let file = self.file.lock().unwrap_or_else(|e| e.into_inner());
        Ok(self.apart(&file, name)?.into_iter().map(|a| a.key).filter(|k| !QUIET.contains(&&*k.kind)).collect())
    }

    /// The number of a trial, for the identifiers of what is first drawn there: the plan goes on giving its own.
    pub fn number(&self, name: &str) -> Done<i64> {
        let file = self.file.lock().unwrap_or_else(|e| e.into_inner());
        Ok(file.query_row("SELECT n FROM trial WHERE name = ?", [name], |r| r.get(0))?)
    }

    /// When a trial began, and what its AI said of it.
    pub fn about(&self, name: &str) -> Done<(i64, Option<String>)> {
        let file = self.file.lock().unwrap_or_else(|e| e.into_inner());
        Ok(file.query_row("SELECT at, report FROM trial WHERE name = ?", [name], |r| Ok((r.get(0)?, r.get(1)?)))?)
    }
    pub fn report(&self, name: &str, said: &str) -> Done<()> {
        let file = self.file.lock().unwrap_or_else(|e| e.into_inner());
        if file.execute("UPDATE trial SET report = ?1 WHERE name = ?2", params![said, name])? == 1 { Ok(()) } else { Err(Refused::Unknown(name.into())) }
    }

    pub fn trials(&self) -> Vec<String> {
        let mut all: Vec<_> = self.now.read().unwrap().keys().filter(|k| *k != MAIN).cloned().collect();
        all.sort();
        all
    }

    /// What a trial has that is not as in the plan.
    fn apart(&self, file: &Connection, name: &str) -> Done<Vec<Apart>> {
        let there = self.now(name).filter(|_| name != MAIN).ok_or_else(|| Refused::Unknown(name.into()))?;
        let began: i64 = file.query_row("SELECT began FROM trial WHERE name = ?", [name], |r| r.get(0))?;
        let rows = file.prepare_cached("SELECT plan, kind, id, base FROM row WHERE branch = ?")?.query_map([name], |r| Ok((Key { plan: r.get(0)?, kind: r.get(1)?, id: r.get(2)? }, r.get::<_, Option<String>>(3)?)))?.collect::<Result<Vec<_>, _>>()?;
        let main = self.now(MAIN).unwrap();
        // the first change of the plan since they parted tells how it was
        let mut since = file.prepare_cached("SELECT w.body FROM was w JOIN change c ON c.n = w.n WHERE w.plan = ?1 AND w.kind = ?2 AND w.id = ?3 AND w.n > ?4 AND c.branch = '' ORDER BY w.n LIMIT 1")?;
        let read = |b: Option<String>| b.map(|b| serde_json::from_str(&b).map_err(|e| Refused::Disk(e.to_string()))).transpose();
        let mut out = vec![];
        for (key, base) in rows {
            let (here, there) = (main.edit(&key).1, there.edit(&key).1);
            if here.as_ref().map(|v| &v.1) == there.as_ref().map(|v| &v.1) {
                continue;
            }
            let was = match base {
                Some(b) => read(Some(b))?.filter(|v: &Value| !v.is_null()),
                None => match since.query_row(params![key.plan, key.kind, key.id, began], |r| r.get::<_, Option<String>>(0)).optional()? {
                    Some(body) => read(body)?,
                    None => here.as_ref().map(|v| v.1.clone()),
                },
            };
            if !QUIET.contains(&&*key.kind) && there.as_ref().map(|v| &v.1) == was.as_ref() {
                continue; // changed in the plan alone
            }
            out.push(Apart { key, here, was, there });
        }
        // the clicks of a photo are told in its pixels: with another image, one of the two versions stands whole
        let images: HashSet<_> = out.iter().filter(|a| a.key.kind == "image").map(|a| whose(&a.key)).collect();
        let changed = |k: &Key| [String::new(), ".asis".into()].iter().any(|end| since.query_row(params!["", "image", format!("{}{end}", k.id), began], |_| Ok(())).optional().is_ok_and(|v| v.is_some()));
        let turned: HashSet<_> = out.iter().filter(|a| a.key.kind == "photo" && a.here.as_ref().map(|v| &v.1) != a.was.as_ref()).map(|a| a.key.clone()).collect();
        let mut changed = changed;
        for a in out.iter_mut().filter(|a| turned.contains(&a.key)) {
            if images.contains(&whose(&a.key)) || changed(&a.key) {
                a.was = Some(Value::Null); // nothing of the two can be put together
            }
        }
        let rank = |k: &Key| ["element", "opening", "space", "camera", "photo", "image", "mark", "tie", "height", "model", "material"].iter().position(|n| *n == k.kind).unwrap_or(99);
        out.sort_by(|a, b| {
            let at = |a: &Apart| a.there.as_ref().or(a.here.as_ref()).map_or(0., |v| v.0);
            (rank(&a.key), &a.key.plan).cmp(&(rank(&b.key), &b.key.plan)).then(at(a).total_cmp(&at(b))).then(a.key.cmp(&b.key))
        });
        Ok(out)
    }
}

fn now() -> i64 {
    std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map_or(0, |d| d.as_secs() as i64)
}

/// Refuses a plan that would not hold together: `from` with these edits. What was wrong already in `was` is not told.
fn stands(was: &Version, from: &Version, edits: &[Edit]) -> Done<()> {
    let wrong = crate::sound::wrong(was, &from.with(from.n, edits), edits, true);
    if wrong.is_empty() { Ok(()) } else { Err(Refused::Unsound(wrong)) }
}

/// The steps of a branch before this one are no longer kept.
fn forget(t: &Transaction, branch: &str, before: i64) -> Done<()> {
    t.execute("DELETE FROM was WHERE n IN (SELECT n FROM change WHERE branch = ?1 AND n < ?2)", params![branch, before])?;
    t.execute("DELETE FROM undoing WHERE n IN (SELECT n FROM change WHERE branch = ?1 AND n < ?2)", params![branch, before])?;
    t.execute("DELETE FROM change WHERE branch = ?1 AND n < ?2", params![branch, before])?;
    Ok(())
}

/// One change, and what each thing it touches was before.
fn write(t: &Transaction, branch: &str, from: &Version, who: &str, what: &str, edits: &[Edit]) -> Done<i64> {
    write_as(t, (None, now()), branch, from, who, what, edits)
}
/// The same, with the number and the hour it had elsewhere.
fn write_as(t: &Transaction, (n, at): (Option<i64>, i64), branch: &str, from: &Version, who: &str, what: &str, edits: &[Edit]) -> Done<i64> {
    t.execute("INSERT INTO change (n, branch, at, who, what) VALUES (?1, ?2, ?3, ?4, ?5)", params![n, branch, at, who, what])?;
    let n = t.last_insert_rowid();
    let quiet = what.is_empty() && edits.iter().all(|e| QUIET.contains(&&*e.0.kind)); // nobody takes it back: hundreds an hour
    if quiet {
        t.execute("DELETE FROM change WHERE branch = ?1 AND what = '' AND n < ?2 AND NOT EXISTS (SELECT 1 FROM was WHERE was.n = change.n)", params![branch, n])?;
    }
    let mut was = t.prepare_cached("INSERT INTO was VALUES (?1, ?2, ?3, ?4, ?5, ?6)")?;
    let mut put = t.prepare_cached("INSERT INTO row (branch, plan, kind, id, place, body) VALUES (?1, ?2, ?3, ?4, ?5, ?6) ON CONFLICT DO UPDATE SET place = excluded.place, body = excluded.body")?;
    let mut off = t.prepare_cached("DELETE FROM row WHERE branch = ?1 AND plan = ?2 AND kind = ?3 AND id = ?4")?;
    for (k, to) in edits {
        let had = from.get(k);
        if !quiet {
            was.execute(params![n, k.plan, k.kind, k.id, had.map(|r| r.place), had.map(|r| r.body.to_string())])?;
        }
        match to {
            None if branch == MAIN => off.execute(params![branch, k.plan, k.kind, k.id])?,
            // a trial tells what it took off, or the plan would give it back
            None => put.execute(params![branch, k.plan, k.kind, k.id, 0., None::<String>])?,
            Some((place, body)) => put.execute(params![branch, k.plan, k.kind, k.id, place, body.to_string()])?,
        };
    }
    if !quiet {
        // the last steps alone are kept, and what the trials need to tell what changed since they began
        let most = from.get(&Key::new("", "head", "")).and_then(|r| r.body["settings"]["steps_kept"].as_f64()).unwrap_or(STEPS_KEPT).max(1.) as i64;
        let last: Option<i64> = t.query_row("SELECT n FROM change WHERE branch = ?1 AND what <> '' ORDER BY n DESC LIMIT 1 OFFSET ?2", params![branch, most - 1], |r| r.get(0)).optional()?;
        let began: Option<i64> = if branch == MAIN { t.query_row("SELECT min(began) FROM trial", [], |r| r.get(0))? } else { None };
        if let Some(last) = last {
            forget(t, branch, last.min(began.map_or(i64::MAX, |b| b + 1)))?;
        }
    }
    Ok(n)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn put(s: &Store, branch: &str, who: &str, id: &str, v: i64) -> i64 {
        let edit = |_: &Version| Ok::<_, Refused>((vec![(Key::new("", "element", id), (v >= 0).then(|| (1., json!({"v": v}))))], ()));
        s.change(branch, who, "test", edit).unwrap().0.n
    }
    fn all(s: &Store, branch: &str) -> Vec<(String, i64)> {
        s.now(branch).unwrap().all("", "element").iter().map(|r| (r.id.clone(), r.body["v"].as_i64().unwrap())).collect()
    }
    fn told(v: &[(&str, i64)]) -> Vec<(String, i64)> {
        v.iter().map(|(i, n)| (i.to_string(), *n)).collect()
    }

    #[test]
    fn what_two_did_to_one_thing_goes_together() {
        let (old, now, new) = (json!({"a": 1, "b": 1, "marks": [{"mark": "p", "at": 1}, {"mark": "q", "at": 1}]}), json!({"a": 2, "b": 1, "marks": [{"mark": "q", "at": 1}]}), json!({"a": 1, "b": 3, "marks": [{"mark": "p", "at": 1}, {"mark": "q", "at": 1}, {"mark": "r", "at": 1}]}));
        let mut lost = false;
        let met = |new: &Value, stands, lost: &mut bool| merged(Some(&now), Some(&old), Some(new), stands, lost).unwrap();
        assert_eq!(met(&new, Stands::Plan, &mut lost), json!({"a": 2, "b": 3, "marks": [{"mark": "q", "at": 1}, {"mark": "r", "at": 1}]}));
        assert!(!lost);
        let other = json!({"a": 5, "b": 3, "marks": old["marks"]});
        assert_eq!([Stands::Plan, Stands::Before, Stands::Trial].map(|s| met(&other, s, &mut lost)["a"].as_i64().unwrap()), [2, 1, 5]);
        assert!(lost);
    }

    #[test]
    fn what_is_done_can_be_undone_and_tried_apart() {
        let folder = std::env::temp_dir().join(format!("store-{}", std::process::id()));
        std::fs::create_dir_all(&folder).unwrap();
        let path = folder.join("plan.db");
        let s = Store::open(&path).unwrap();
        let a = put(&s, MAIN, "a", "x", 1);
        let b = put(&s, MAIN, "b", "y", 1);
        let before = s.now(MAIN).unwrap();
        let a2 = put(&s, MAIN, "a", "x", 2);
        assert_eq!(before.all("", "element")[0].body["v"], 1, "who reads keeps its version");
        assert!(matches!(s.undo(MAIN, "a", "back", &[a], |_, _| None), Err(Refused::Taken(_))), "changed since");
        let back = s.undo(MAIN, "a", "back", &[a2], |_, _| None).unwrap().0.n;
        assert_eq!(all(&s, MAIN), told(&[("x", 1), ("y", 1)]));
        let again = s.undo(MAIN, "a", "back", &[back], |_, _| None).unwrap().0.n;
        assert_eq!(all(&s, MAIN), told(&[("x", 2), ("y", 1)]), "what was taken back is there again");
        s.undo(MAIN, "a", "back", &[again, a2, a], |_, _| None).unwrap();
        assert_eq!(all(&s, MAIN), told(&[("y", 1)]), "only what was asked");
        assert!(s.undo(MAIN, "a", "back", &[a], |_, _| None).is_err(), "once");
        let (p, q) = (put(&s, MAIN, "a", "y", 3), put(&s, MAIN, "a", "q", 1));
        put(&s, MAIN, "b", "y", 4);
        assert_eq!(s.undo(MAIN, "a", "back", &[p, q], |_, _| None).unwrap().1, [Key::new("", "element", "y")], "that of b stays, the rest goes");
        assert_eq!(all(&s, MAIN), told(&[("y", 4)]));
        put(&s, MAIN, "b", "y", 1);
        assert_eq!(s.touched(p, 9).unwrap(), (1, vec![(Key::new("", "element", "y"), Some(json!({"v": 1})))]));

        s.start("t").unwrap();
        put(&s, "t", "a", "y", 5);
        put(&s, "t", "a", "z", 5);
        assert_eq!(all(&s, MAIN), told(&[("y", 1)]), "a trial changes nothing");
        put(&s, MAIN, "b", "w", 7);
        assert_eq!(all(&Store::open(&path).unwrap(), "t"), all(&s, "t"), "started again, a trial does not take in what the plan became");
        let (old, own) = (s.now("t").unwrap().n, s.changes("t", None, 9).unwrap()[0].n);
        assert!(s.update("t").unwrap().1.is_empty());
        assert_eq!(all(&s, "t"), told(&[("w", 7), ("y", 5), ("z", 5)]));
        assert!(s.now("t").unwrap().n > old, "another version has another number");
        assert!(s.undo("t", "a", "back", &[own], |_, _| None).is_err(), "a step made on another plan would undo what was done in this one");
        put(&s, MAIN, "b", "y", 9);
        let got = s.bring("t", "a", "keep", |_, _| None).unwrap();
        assert_eq!((got.stands, got.came), (vec![Key::new("", "element", "y")], vec![Key::new("", "element", "z")]));
        assert_eq!((all(&s, MAIN), all(&s, "t")), (told(&[("w", 7), ("y", 9), ("z", 5)]), told(&[("w", 7), ("y", 5), ("z", 5)])), "what both changed stays in the trial");

        let again = Store::open(&path).unwrap();
        for branch in [MAIN, "t"] {
            assert_eq!(all(&again, branch), all(&s, branch), "read again from the disk");
        }
        drop(again);
        let more = s.bring("t", "a", "keep", |_, _| None).unwrap();
        assert_eq!((more.stands.len(), more.came.len(), all(&s, "t")), (1, 0, told(&[("w", 7), ("y", 5), ("z", 5)])), "told again, and changed nowhere");
        assert_eq!((s.update("t").unwrap().1.len(), all(&s, "t")), (1, told(&[("w", 7), ("y", 9), ("z", 5)])), "the plan stands once it is asked for");
        put(&s, "t", "a", "z", -1);
        assert_eq!(all(&Store::open(&path).unwrap(), "t"), told(&[("w", 7), ("y", 9)]), "taken off in a trial");
        s.end("t").unwrap();
        assert_eq!((all(&s, MAIN).len(), s.trials().len(), s.changes(MAIN, Some("b"), 9).unwrap().iter().any(|c| c.n == b)), (3, 0, true));
        let few = |_: &Version| Ok::<_, Refused>((vec![(Key::new("", "head", ""), Some((1., json!({"settings": {"steps_kept": 3}}))))], ()));
        s.change(MAIN, "", "fewer", few).unwrap();
        s.start("t").unwrap();
        for v in 20..30 {
            put(&s, MAIN, "b", "y", v);
        }
        assert_eq!((s.changes(MAIN, None, 99).unwrap().len() > 9, all(&Store::open(&path).unwrap(), "t")), (true, all(&s, "t")), "what a trial needs is kept");
        s.end("t").unwrap();
        put(&s, MAIN, "b", "y", 30);
        assert_eq!(s.changes(MAIN, None, 99).unwrap().len(), 3, "the last steps alone");
        std::fs::remove_dir_all(&folder).unwrap();
    }
}
