//! The files of the current program, `SITE.json` and `SITE.photos/`, as lines of the store: what goes in is only read. The photos themselves
//! stay files.
use crate::{kept, store::{Edit, Key, Version}};
use serde_json::{Map, Value};
use std::path::Path;

/// What a plan holds as lists of things that have an identifier, and as things by name: their names in the file, and here.
const LISTS: [(&str, &str); 4] = [("elements", "element"), ("openings", "opening"), ("spaces", "space"), ("cameras", "camera")];
const NAMED: [(&str, &str); 2] = [("things", "model"), ("materials", "material")];
/// Files beside a plan that hold something for each name: a line for each. Any other one is kept whole.
const BY_NAME: [&str; 6] = ["alike", "compared", "lent", "remarks", "shown", "zones"];
/// Already put back in the plan and its heights (`kept.rs`), or lines of their own.
const TAKEN: [&str; 5] = ["later", "marks", "materials", "photos", "solids"];

fn json(path: &Path) -> Result<Option<Value>, String> {
    match std::fs::read(path) {
        Ok(data) => serde_json::from_slice(&data).map(Some).map_err(|e| format!("{}: {e}", path.display())),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(None),
        Err(e) => Err(format!("{}: {e}", path.display())),
    }
}

/// Which height a line tells: a thing, and which part of it.
pub fn height_of(id: &str, part: &str) -> String {
    if part.is_empty() { id.into() } else { format!("{id}/{part}") }
}

struct Lines(Vec<Edit>);
impl Lines {
    fn put(&mut self, plan: &str, kind: &str, id: &str, place: usize, body: Value) -> Result<(), String> {
        let k = Key::new(plan, kind, id);
        if self.0.iter().rev().any(|e| e.0 == k) {
            return Err(format!("two of {kind} are {id}"));
        }
        self.0.push((k, Some((place as f64, body))));
        Ok(())
    }
    fn site(&mut self, plan: &str, mut site: Value) -> Result<(), String> {
        let o = site.as_object_mut().ok_or("a plan is an object")?;
        for (name, kind) in LISTS {
            for (i, e) in take_list(o, name)?.into_iter().enumerate() {
                self.put(plan, kind, &text(&e, "id")?, i, e)?;
            }
        }
        for (name, kind) in NAMED {
            if let Some(Value::Object(all)) = o.remove(name) {
                for (i, (n, v)) in all.into_iter().enumerate() {
                    self.put(plan, kind, &n, i, v)?;
                }
            }
        }
        self.put(plan, "head", "", 0, site)
    }
}
fn take_list(o: &mut Map<String, Value>, name: &str) -> Result<Vec<Value>, String> {
    match o.remove(name) {
        None => Ok(vec![]),
        Some(Value::Array(v)) => Ok(v),
        Some(_) => Err(format!("{name} is not a list")),
    }
}
fn text(v: &Value, k: &str) -> Result<String, String> {
    v[k].as_str().map(String::from).ok_or_else(|| format!("no {k} in {}", v.to_string().chars().take(80).collect::<String>()))
}

/// All that is kept of a plan, as the lines to be written.
pub fn read(path: &Path) -> Result<Vec<Edit>, String> {
    let beside = path.with_extension("photos");
    let at = |name: &str| json(&beside.join(format!("{name}.json")));
    let mut out = Lines(vec![]);
    let list = |v: Option<Value>| v.and_then(|v| if let Value::Array(a) = v { Some(a) } else { None }).unwrap_or_default();
    out.site("", kept::whole_site(json(path)?.ok_or_else(|| format!("{} is not there", path.display()))?, at("materials")?))?;
    for (i, c) in list(at("photos")?).into_iter().enumerate() {
        out.put("", "photo", &text(&c, "id")?, i, c)?;
    }
    if let Some(Value::Object(mut m)) = at("marks")? {
        for (i, e) in take_list(&mut m, "marks")?.into_iter().enumerate() {
            out.put("", "mark", &text(&e, "id")?, i, e)?;
        }
        for (i, e) in take_list(&mut m, "ties")?.into_iter().enumerate() {
            out.put("", "tie", &format!("tie-{}", i + 1), i, e)?;
        }
        if !m.is_empty() {
            out.put("", "file", "marks", 0, Value::Object(m))?;
        }
    }
    for (i, o) in list(Some(kept::whole_heights(list(at("solids")?), list(at("later")?)))).into_iter().enumerate() {
        let (plan, part) = (o["plan"].as_str().unwrap_or("").to_string(), o["part"].as_str().unwrap_or("").to_string());
        out.put(&plan, "height", &height_of(&text(&o, "id")?, &part), i, o)?;
    }
    let names = |folder: &Path| -> Result<Vec<String>, String> {
        let Ok(all) = std::fs::read_dir(folder) else { return Ok(vec![]) };
        let mut all: Vec<_> = all.filter_map(|f| f.ok()?.path().to_str()?.strip_suffix(".json")?.rsplit('/').next().map(String::from)).collect();
        all.sort();
        Ok(all)
    };
    for name in names(&beside)? {
        if TAKEN.contains(&&*name) {
            continue;
        }
        match at(&name)?.unwrap_or_default() {
            Value::Object(all) if BY_NAME.contains(&&*name) => {
                for (i, (n, v)) in all.into_iter().enumerate() {
                    out.put("", &name, &n, i, v)?;
                }
            }
            v => out.put("", "file", &name, 0, v)?,
        }
    }
    for name in names(&beside.join("plans"))? {
        out.site(&name, json(&beside.join("plans").join(format!("{name}.json")))?.unwrap_or_default())?;
    }
    Ok(out.0)
}

/// A plan of the place, put together again as one: what `SITE.json` holds.
pub fn site(v: &Version, plan: &str) -> Option<Value> {
    let mut out = v.get(&Key::new(plan, "head", ""))?.body.clone();
    for (name, kind) in LISTS {
        out[name] = v.all(plan, kind).iter().map(|r| r.body.clone()).collect();
    }
    for (name, kind) in NAMED {
        let all: Map<_, _> = v.all(plan, kind).iter().map(|r| (r.id.clone(), r.body.clone())).collect();
        if !all.is_empty() {
            out[name] = Value::Object(all);
        }
    }
    Some(out)
}
