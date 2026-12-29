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

const TABLES: &str = "
CREATE TABLE IF NOT EXISTS row (branch TEXT, plan TEXT, kind TEXT, id TEXT, place REAL NOT NULL, body TEXT, PRIMARY KEY (branch, plan, kind, id)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS change (n INTEGER PRIMARY KEY AUTOINCREMENT, branch TEXT NOT NULL, at INTEGER NOT NULL, who TEXT NOT NULL, what TEXT NOT NULL, undoes INTEGER, undone INTEGER);
CREATE TABLE IF NOT EXISTS was (n INTEGER, plan TEXT, kind TEXT, id TEXT, place REAL, body TEXT, PRIMARY KEY (n, plan, kind, id)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS was_of ON was (plan, kind, id, n);
CREATE TABLE IF NOT EXISTS trial (name TEXT PRIMARY KEY, began INTEGER NOT NULL) WITHOUT ROWID;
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
    fn edit(&self, k: &Key) -> Edit {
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

#[derive(Debug)]
pub enum Refused {
    /// It could not be written: nothing changed.
    Disk(String),
    /// Somebody else changed these meanwhile.
    Taken(Vec<Key>),
    Unknown(String),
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
                // shortcut: started again, a trial takes in the plan as it is by then, as `update` does; what both changed is still told, `began` being the old one
                let from = now.get(MAIN).map_or_else(Version::default, |v| (**v).clone());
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
        let n = self.keep(&mut file, branch, &from, who, what, &edits, None)?;
        Ok((self.set(branch, &from, n, &edits), out))
    }

    fn set(&self, branch: &str, from: &Version, n: i64, edits: &[Edit]) -> Arc<Version> {
        let to = Arc::new(from.with(n, edits));
        let mut now = self.now.write().unwrap();
        now.insert(branch.into(), to.clone());
        to
    }

    #[allow(clippy::too_many_arguments)]
    fn keep(&self, file: &mut Connection, branch: &str, from: &Version, who: &str, what: &str, edits: &[Edit], undoes: Option<i64>) -> Done<i64> {
        let t = file.transaction()?;
        let n = write(&t, branch, from, who, what, edits, undoes)?;
        t.commit()?;
        Ok(n)
    }

    /// The last changes of a branch, the latest first; those of one AI alone when `who` is told.
    pub fn changes(&self, branch: &str, who: Option<&str>, most: usize) -> Done<Vec<Change>> {
        let file = self.file.lock().unwrap_or_else(|e| e.into_inner());
        let mut q = file.prepare_cached("SELECT n, at, who, what, undone IS NOT NULL FROM change WHERE branch = ?1 AND undoes IS NULL AND (?2 IS NULL OR who = ?2) ORDER BY n DESC LIMIT ?3")?;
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

    /// Takes back these changes, and nothing that others did: what somebody else changed since stays, and is told. Refused when that is all.
    pub fn undo(&self, branch: &str, who: &str, those: &[i64]) -> Done<(Arc<Version>, Vec<Key>)> {
        let mut file = self.file.lock().unwrap_or_else(|e| e.into_inner());
        let from = self.now(branch).ok_or_else(|| Refused::Unknown(branch.into()))?;
        let mut those = those.to_vec();
        those.sort_unstable_by(|a, b| b.cmp(a));
        those.dedup();
        let mut back: BTreeMap<Key, Option<(f64, Value)>> = BTreeMap::new();
        let mut taken = HashSet::new();
        for &n in &those {
            let known: Option<bool> = file.query_row("SELECT undone IS NULL FROM change WHERE n = ?1 AND branch = ?2 AND undoes IS NULL", params![n, branch], |r| r.get(0)).optional()?;
            if known != Some(true) {
                return Err(Refused::Unknown(format!("change {n}")));
            }
            let mut q = file.prepare_cached("SELECT plan, kind, id, place, body FROM was WHERE n = ?")?;
            let mut later = file.prepare_cached("SELECT c.n FROM was w JOIN change c ON c.n = w.n WHERE w.plan = ?1 AND w.kind = ?2 AND w.id = ?3 AND w.n > ?4 AND c.branch = ?5 AND c.undoes IS NULL AND c.undone IS NULL")?;
            let mut rows = q.query([n])?;
            while let Some(r) = rows.next()? {
                let k = Key { plan: r.get(0)?, kind: r.get(1)?, id: r.get(2)? };
                let since = later.query_map(params![k.plan, k.kind, k.id, n, branch], |r| r.get(0))?.collect::<Result<Vec<i64>, _>>()?;
                if since.iter().any(|m| !those.contains(m)) {
                    taken.insert(k);
                    continue;
                }
                let body = r.get::<_, Option<String>>(4)?.map(|b| serde_json::from_str(&b).map_err(|e| Refused::Disk(e.to_string()))).transpose()?;
                let place: Option<f64> = r.get(3)?;
                back.insert(k, body.map(|b| (place.unwrap_or(0.), b))); // the oldest comes last, and stays
            }
        }
        let mut taken: Vec<_> = taken.into_iter().collect();
        taken.sort();
        if back.is_empty() && !taken.is_empty() {
            return Err(Refused::Taken(taken));
        }
        let edits: Vec<Edit> = back.into_iter().collect();
        let t = file.transaction()?;
        let mut n = 0;
        for (i, &m) in those.iter().enumerate() {
            n = write(&t, branch, &from, who, "undo", if i == 0 { &edits } else { &[] }, Some(m))?;
            t.execute("UPDATE change SET undone = ?1 WHERE n = ?2", params![n, m])?;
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
        file.execute("INSERT INTO trial VALUES (?1, ?2)", params![name, from.n])?;
        self.now.write().unwrap().insert(name.into(), from.clone());
        Ok(from)
    }

    /// Takes in what the others did in the plan since. What both changed is told, and stays as the trial has it.
    pub fn update(&self, name: &str) -> Done<(Arc<Version>, Vec<Key>)> {
        let mut file = self.file.lock().unwrap_or_else(|e| e.into_inner());
        let (own, both) = self.apart(&file, name)?;
        let main = self.now(MAIN).unwrap();
        let t = file.transaction()?;
        t.execute("UPDATE trial SET began = ?1 WHERE name = ?2", params![main.n, name])?;
        t.commit()?;
        Ok((self.set(name, &main, main.n, &own), both))
    }

    /// What the trial changed becomes a change of the plan. Refused when somebody changed the same meanwhile, unless these were seen (`anyway`).
    pub fn bring(&self, name: &str, who: &str, what: &str, anyway: bool) -> Done<Arc<Version>> {
        let mut file = self.file.lock().unwrap_or_else(|e| e.into_inner());
        let (own, both) = self.apart(&file, name)?;
        if !both.is_empty() && !anyway {
            return Err(Refused::Taken(both));
        }
        let from = self.now(MAIN).unwrap();
        let edits: Vec<Edit> = own.into_iter().filter(|e| from.edit(&e.0) != *e).collect();
        let t = file.transaction()?;
        let n = if edits.is_empty() { from.n } else { write(&t, MAIN, &from, who, what, &edits, None)? };
        t.execute("DELETE FROM row WHERE branch = ?", [name])?; // it is now as the plan is
        t.execute("UPDATE trial SET began = ?1 WHERE name = ?2", params![n, name])?;
        t.commit()?;
        let to = if edits.is_empty() { from } else { self.set(MAIN, &from, n, &edits) };
        self.now.write().unwrap().insert(name.into(), to.clone());
        Ok(to)
    }

    /// Forgets a trial, with what was only there.
    pub fn end(&self, name: &str) -> Done<()> {
        let mut file = self.file.lock().unwrap_or_else(|e| e.into_inner());
        if name == MAIN || self.now(name).is_none() {
            return Err(Refused::Unknown(name.into()));
        }
        let t = file.transaction()?;
        t.execute("DELETE FROM row WHERE branch = ?", [name])?;
        t.execute("DELETE FROM was WHERE n IN (SELECT n FROM change WHERE branch = ?)", [name])?;
        t.execute("DELETE FROM change WHERE branch = ?", [name])?;
        t.execute("DELETE FROM trial WHERE name = ?", [name])?;
        t.commit()?;
        self.now.write().unwrap().remove(name);
        Ok(())
    }

    /// What only a trial has, and which of these the plan changed too since they parted.
    pub fn own(&self, name: &str) -> Done<(Vec<Key>, Vec<Key>)> {
        let file = self.file.lock().unwrap_or_else(|e| e.into_inner());
        let (own, both) = self.apart(&file, name)?;
        let main = self.now(MAIN).unwrap();
        Ok((own.into_iter().filter(|e| main.edit(&e.0) != *e).map(|e| e.0).collect(), both))
    }

    pub fn trials(&self) -> Vec<String> {
        let mut all: Vec<_> = self.now.read().unwrap().keys().filter(|k| *k != MAIN).cloned().collect();
        all.sort();
        all
    }

    /// What a trial has that is its own, and which of these the plan changed too since they parted.
    fn apart(&self, file: &Connection, name: &str) -> Done<(Vec<Edit>, Vec<Key>)> {
        let there = self.now(name).filter(|_| name != MAIN).ok_or_else(|| Refused::Unknown(name.into()))?;
        let began: i64 = file.query_row("SELECT began FROM trial WHERE name = ?", [name], |r| r.get(0))?;
        let keys = file.prepare_cached("SELECT plan, kind, id FROM row WHERE branch = ? ORDER BY plan, kind, id")?.query_map([name], |r| Ok(Key { plan: r.get(0)?, kind: r.get(1)?, id: r.get(2)? }))?.collect::<Result<Vec<_>, _>>()?;
        let main = self.now(MAIN).unwrap();
        let mut since = file.prepare_cached("SELECT 1 FROM was w JOIN change c ON c.n = w.n WHERE w.plan = ?1 AND w.kind = ?2 AND w.id = ?3 AND w.n > ?4 AND c.branch = '' LIMIT 1")?;
        let mut both = vec![];
        for k in &keys {
            if main.edit(k) != there.edit(k) && since.exists(params![k.plan, k.kind, k.id, began])? {
                both.push(k.clone());
            }
        }
        Ok((keys.iter().map(|k| there.edit(k)).collect(), both))
    }
}

/// One change, and what each thing it touches was before.
fn write(t: &Transaction, branch: &str, from: &Version, who: &str, what: &str, edits: &[Edit], undoes: Option<i64>) -> Done<i64> {
    let at = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map_or(0, |d| d.as_secs() as i64);
    t.execute("INSERT INTO change (branch, at, who, what, undoes) VALUES (?1, ?2, ?3, ?4, ?5)", params![branch, at, who, what, undoes])?;
    let n = t.last_insert_rowid();
    let mut was = t.prepare_cached("INSERT INTO was VALUES (?1, ?2, ?3, ?4, ?5, ?6)")?;
    let mut put = t.prepare_cached("INSERT OR REPLACE INTO row VALUES (?1, ?2, ?3, ?4, ?5, ?6)")?;
    let mut off = t.prepare_cached("DELETE FROM row WHERE branch = ?1 AND plan = ?2 AND kind = ?3 AND id = ?4")?;
    for (k, to) in edits {
        let had = from.get(k);
        was.execute(params![n, k.plan, k.kind, k.id, had.map(|r| r.place), had.map(|r| r.body.to_string())])?;
        match to {
            None if branch == MAIN => off.execute(params![branch, k.plan, k.kind, k.id])?,
            // a trial tells what it took off, or the plan would give it back
            None => put.execute(params![branch, k.plan, k.kind, k.id, 0., None::<String>])?,
            Some((place, body)) => put.execute(params![branch, k.plan, k.kind, k.id, place, body.to_string()])?,
        };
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
        assert!(matches!(s.undo(MAIN, "a", &[a]), Err(Refused::Taken(_))), "changed since");
        s.undo(MAIN, "a", &[a2, a]).unwrap();
        assert_eq!(all(&s, MAIN), told(&[("y", 1)]), "only what was asked");
        assert!(s.undo(MAIN, "a", &[a]).is_err(), "once");
        let (p, q) = (put(&s, MAIN, "a", "y", 3), put(&s, MAIN, "a", "q", 1));
        put(&s, MAIN, "b", "y", 1);
        assert_eq!(s.undo(MAIN, "a", &[p, q]).unwrap().1, [Key::new("", "element", "y")], "that of b stays, the rest goes");
        assert_eq!(all(&s, MAIN), told(&[("y", 1)]));
        assert_eq!(s.touched(p, 9).unwrap(), (1, vec![(Key::new("", "element", "y"), Some(json!({"v": 1})))]));

        s.start("t").unwrap();
        put(&s, "t", "a", "y", 5);
        put(&s, "t", "a", "z", 5);
        assert_eq!(all(&s, MAIN), told(&[("y", 1)]), "a trial changes nothing");
        put(&s, MAIN, "b", "w", 7);
        assert!(s.update("t").unwrap().1.is_empty());
        assert_eq!(all(&s, "t"), told(&[("w", 7), ("y", 5), ("z", 5)]));
        put(&s, MAIN, "b", "y", 9);
        assert!(matches!(s.bring("t", "a", "keep", false), Err(Refused::Taken(k)) if k == [Key::new("", "element", "y")]));

        let again = Store::open(&path).unwrap();
        for branch in [MAIN, "t"] {
            assert_eq!(all(&again, branch), all(&s, branch), "read again from the disk");
        }
        drop(again);
        s.bring("t", "a", "keep", true).unwrap();
        assert_eq!(all(&s, MAIN), told(&[("w", 7), ("y", 5), ("z", 5)]));
        put(&s, "t", "a", "z", -1);
        assert_eq!(all(&Store::open(&path).unwrap(), "t"), told(&[("w", 7), ("y", 5)]), "taken off in a trial");
        s.end("t").unwrap();
        assert_eq!((all(&s, MAIN).len(), s.trials().len(), s.changes(MAIN, Some("b"), 9).unwrap().iter().any(|c| c.n == b)), (3, 0, true));
        std::fs::remove_dir_all(&folder).unwrap();
    }
}
