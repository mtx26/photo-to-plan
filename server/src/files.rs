//! The files of the current program, `SITE.json` and `SITE.photos/`, as lines of the store: what goes in is only read. The photos themselves
//! stay files.
use crate::{kept, store::{Edit, Key, Version}};
use serde_json::{Map, Value};
use std::{collections::{BTreeMap, HashMap, HashSet}, path::Path};

/// What a plan holds as lists of things that have an identifier, and as things by name: their names in the file, and here.
const LISTS: [(&str, &str); 4] = [("elements", "element"), ("openings", "opening"), ("spaces", "space"), ("cameras", "camera")];
const NAMED: [(&str, &str); 2] = [("things", "model"), ("materials", "material")];
/// Files beside a plan that hold something for each name: a line for each. Any other one is kept whole.
const BY_NAME: [&str; 6] = crate::store::QUIET;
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

/// The images beside a plan, each with its file: photos under their identifier, with `.asis` as they were taken, and those from above.
pub fn images(path: &Path) -> Vec<(String, std::path::PathBuf)> {
    let all = std::fs::read_dir(path.with_extension("photos")).into_iter().flatten().flatten().filter(|f| f.path().is_file());
    let mut all: Vec<_> = all.filter_map(|f| Some((f.file_name().into_string().ok()?, f.path()))).filter(|f| !f.0.ends_with(".json") && !f.0.ends_with(".new")).collect();
    all.sort();
    all
}

/// All that is kept of a plan, as the lines to be written. Of a part of its files, what they tell.
pub fn read(path: &Path) -> Result<Vec<Edit>, String> {
    let beside = path.with_extension("photos");
    let at = |name: &str| json(&beside.join(format!("{name}.json")));
    let mut out = Lines(vec![]);
    let list = |v: Option<Value>| v.and_then(|v| if let Value::Array(a) = v { Some(a) } else { None }).unwrap_or_default();
    if let Some(site) = json(path)? {
        out.site("", kept::whole_site(site, at("materials")?))?;
    }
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

/// Kept once for the plan and all its trials.
pub const COMMON: [&str; 3] = ["zones", "lent", "remarks"];

/// The files that hold a version, by name, and the kinds of lines each is made of.
pub fn names(v: &Version) -> Vec<(String, Vec<(String, String)>)> {
    let of = |plan: &str| ["head"].into_iter().chain(LISTS.iter().chain(&NAMED).map(|l| l.1)).map(|k| (plan.to_string(), k.to_string())).collect::<Vec<_>>();
    let mut out = vec![("site.json".to_string(), of(""))];
    let beside = |name: &str| format!("site.photos/{name}.json");
    out.push((beside("solids"), v.plans().into_iter().chain([""]).map(|p| (p.to_string(), "height".to_string())).collect()));
    out.push((beside("photos"), vec![(String::new(), "photo".into())]));
    out.push((beside("marks"), ["mark", "tie", "file"].map(|k| (String::new(), k.into())).to_vec()));
    for r in v.all("", "file").iter().filter(|r| r.id != "marks") {
        out.push((beside(&r.id), vec![(String::new(), "file".into())]));
    }
    for name in BY_NAME.iter().filter(|n| !v.all("", n).is_empty()) {
        out.push((beside(name), vec![(String::new(), name.to_string())]));
    }
    for p in v.plans().into_iter().filter(|p| v.get(&Key::new(p, "head", "")).is_some()) {
        out.push((beside(&format!("plans/{p}")), of(p)));
    }
    out
}

/// What one of these files holds. The materials are in the plan, and all that is told of a height with it.
pub fn content(v: &Version, name: &str) -> Value {
    let name = name.strip_prefix("site.photos/").and_then(|n| n.strip_suffix(".json"));
    let bodies = |kind: &str| Value::Array(v.all("", kind).iter().map(|r| r.body.clone()).collect());
    match name {
        None => site(v, "").unwrap_or_default(),
        Some("solids") => {
            let mut all: Vec<_> = v.plans().into_iter().chain([""]).flat_map(|p| v.all(p, "height")).collect();
            all.sort_by(|a, b| a.place.total_cmp(&b.place));
            Value::Array(all.into_iter().map(|r| r.body.clone()).collect())
        }
        Some("photos") => bodies("photo"),
        Some("marks") => {
            let mut o = v.get(&Key::new("", "file", "marks")).map_or_else(|| Value::Object(Map::new()), |r| r.body.clone());
            (o["marks"], o["ties"]) = (bodies("mark"), bodies("tie"));
            o
        }
        Some(n) if BY_NAME.contains(&n) => Value::Object(v.all("", n).iter().map(|r| (r.id.clone(), r.body.clone())).collect()),
        Some(n) => match n.strip_prefix("plans/") {
            Some(p) => site(v, p).unwrap_or_default(),
            None => v.get(&Key::new("", "file", n)).map_or(Value::Null, |r| r.body.clone()),
        },
    }
}

/// What makes a version what these lines say. A line keeps its place as long as the order allows: one taken off would else move all the next.
pub fn changes<'a>(from: &Version, now: Vec<Edit>, kinds: impl Iterator<Item = (&'a str, &'a str)>, leave: impl Fn(&Key) -> bool) -> Vec<Edit> {
    let mut by: BTreeMap<(String, String), Vec<(Key, f64, Value)>> = kinds.map(|(p, k)| ((p.to_string(), k.to_string()), vec![])).collect();
    for (k, to) in now {
        if let Some((place, body)) = to {
            by.entry((k.plan.clone(), k.kind.clone())).or_default().push((k, place, body));
        }
    }
    let mut out = vec![];
    for ((plan, kind), mut lines) in by {
        lines.sort_by(|a, b| a.1.total_cmp(&b.1));
        let was: HashMap<&str, _> = from.all(&plan, &kind).iter().map(|r| (&*r.id, r)).collect();
        let had: Vec<Option<f64>> = lines.iter().map(|l| was.get(&*l.0.id).map(|r| r.place)).collect();
        let mut last = f64::NEG_INFINITY;
        for (i, (k, _, body)) in lines.iter().enumerate() {
            let place = had[i].filter(|p| *p > last).unwrap_or_else(|| {
                let next = had[i + 1..].iter().flatten().find(|p| **p > last);
                match (last.is_finite(), next) {
                    (true, Some(n)) => (last + n) / 2.,
                    (true, None) => last + 1.,
                    (false, Some(n)) => n - 1.,
                    (false, None) => 1.,
                }
            });
            last = place;
            if !leave(k) && was.get(&*k.id).is_none_or(|r| r.place != place || r.body != *body) {
                out.push((k.clone(), Some((place, body.clone()))));
            }
        }
        let there: HashSet<&str> = lines.iter().map(|l| &*l.0.id).collect();
        out.extend(was.keys().filter(|i| !there.contains(**i)).map(|i| (Key::new(&plan, &kind, i), None)).filter(|e| !leave(&e.0)));
    }
    out
}

/// The change of a plan that these files tell, as they were and as they are, made on the plan as it is now: of a thing somebody else changed
/// meanwhile, only what the files changed.
pub fn brought(plan: &Version, was: &[Edit], now: Vec<Edit>, leave: impl Fn(&Key) -> bool) -> Vec<Edit> {
    let old: HashMap<&Key, &Value> = was.iter().filter_map(|e| Some((&e.0, &e.1.as_ref()?.1))).collect();
    let (before, after) = (Version::of(was), Version::of(&now));
    let kinds: Vec<(&str, &str)> = before.kinds().chain(after.kinds()).collect();
    let here: HashMap<(&str, &str, &str), &Value> = kinds.iter().flat_map(|&(p, k)| plan.all(p, k).iter().map(move |r| ((p, k, &*r.id), &r.body))).collect();
    let mut lines = vec![];
    for (k, to) in now {
        let Some((place, body)) = to else { continue };
        let body = match (old.get(&k), here.get(&(&*k.plan, &*k.kind, &*k.id))) {
            (Some(o), None) if **o == body => continue, // taken off meanwhile
            (Some(o), Some(h)) => met(o, h, body),
            _ => body,
        };
        lines.push((k, Some((place, body))));
    }
    let there: HashSet<Key> = lines.iter().map(|l| l.0.clone()).collect();
    changes(plan, lines, kinds.into_iter(), |k| leave(k) || !old.contains_key(k) && !there.contains(k))
}
fn met(old: &Value, here: &Value, new: Value) -> Value {
    let (Some(o), Some(h), Some(n)) = (old.as_object(), here.as_object(), new.as_object()) else { return if new == *old { here.clone() } else { new } };
    if here == old {
        return new;
    }
    let mut out = h.clone();
    for k in o.keys().chain(n.keys()).filter(|k| o.get(*k) != n.get(*k)) {
        match n.get(k) {
            Some(v) => out.insert(k.clone(), v.clone()),
            None => out.remove(k),
        };
    }
    Value::Object(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn what_was_written_apart_is_brought_to_the_plan_as_it_is() {
        let line = |id: &str, place: f64, body: Value| (Key::new("", "element", id), Some((place, body)));
        let was = vec![line("a", 0., json!({"look": "wood", "x": 1})), line("b", 1., json!({"x": 1})), line("c", 2., json!({"x": 1})), line("d", 3., json!({"x": 1}))];
        // meanwhile: a in another look, c taken off, e drawn
        let plan = Version::of(&[line("a", 5., json!({"look": "metal", "x": 1})), line("b", 6., json!({"x": 1})), line("d", 8., json!({"x": 1})), line("e", 9., json!({"x": 1}))]);
        let now = vec![line("a", 0., json!({"look": "wood", "x": 2})), line("n", 1., json!({"x": 7})), line("c", 2., json!({"x": 1})), line("d", 3., json!({"x": 1}))];
        let got = brought(&plan, &was, now.clone(), |_| false);
        assert_eq!(got, vec![line("a", 5., json!({"look": "metal", "x": 2})), line("n", 6.5, json!({"x": 7})), (Key::new("", "element", "b"), None)]);
        assert!(brought(&plan, &was, was.clone(), |_| false).is_empty() && brought(&plan, &was, now, |_| true).is_empty());
    }
}
