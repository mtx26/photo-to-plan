//! What must hold in a plan whoever changes it, and however: the Python code and the page refuse to read one where it does not.
use crate::{draw::LOOKS, making::PARTS, store::{Edit, Key, Version}};
use serde_json::Value;

/// Models of the tool itself, that a plan names without having them.
pub const TOOL: [&str; 10] = ["table", "chair", "armchair", "chest", "cabinet", "shed", "tunnel", "conifer", "fruit_tree", "ivy_tree"];
const LARGEST: f64 = 1e12;

fn sizes(v: &Value) -> bool {
    match v {
        Value::Number(n) => n.as_f64().is_some_and(|x| x.abs() < LARGEST),
        Value::Array(a) => a.iter().all(sizes),
        Value::Object(o) => o.values().all(sizes),
        _ => true,
    }
}

/// What does not go together in a thing drawn.
pub fn thing(e: &Value) -> Option<&'static str> {
    let (does, points) = (e["does"].as_str().unwrap_or(""), e["shape"]["points"].as_array().map(Vec::len));
    let stands = matches!(does, "closed" | "go_around");
    if !sizes(e) {
        return Some("a number is far too large");
    }
    if does == "line" && points.is_none_or(|n| n < 2) {
        return Some("a line is made of points: give them");
    }
    if points.is_some_and(|n| n < 3) && does != "line" {
        return Some("three points or more are needed: give them");
    }
    if does != "enclosed" && (e.get("roof").is_some() || e.get("home").is_some()) {
        return Some("roof and home go on an enclosed space");
    }
    if !stands && e.get("thing").is_some() {
        return Some("a model stands on an area nobody crosses or to go around");
    }
    if e.get("crown").is_some() && !(stands && e["look"] == "leaves") {
        return Some("a crown goes on leaves nobody crosses or to go around");
    }
    None
}

/// The models, materials and marks that a line of the plan names.
fn needs(k: &Key, body: &Value) -> Vec<Key> {
    let mut out = vec![];
    let mut add = |kind: &str, n: &Value| if let Some(n) = n.as_str().and_then(|n| n.split(' ').next()).filter(|n| !n.is_empty() && !n.starts_with('#')) { // a coat of paint is no material
        let own = match kind { "model" => TOOL.contains(&n), "material" => LOOKS.contains(&n) || PARTS.contains(&n), _ => false };
        if !own {
            out.push(Key::new(&k.plan, kind, n));
        }
    };
    let list = |v: &Value| v.as_array().cloned().unwrap_or_default();
    match &*k.kind {
        "element" => {
            add("model", &body["thing"]);
            add("material", &body["material"]);
        }
        "model" => list(&body["parts"]).iter().for_each(|p| add("material", &p["look"])),
        "height" => add("material", &body["cover_material"]),
        "photo" => list(&body["marks"]).iter().chain(&list(&body["unseen"])).for_each(|p| add("mark", &p["mark"])),
        "tie" => list(&body["marks"]).iter().for_each(|m| add("mark", m)),
        _ => {}
    }
    out
}

/// What these edits leave wrong in `now`, in words; not what was wrong already. `marks`: a mark that is named and not there is wrong too.
pub fn wrong(was: &Version, now: &Version, edits: &[Edit], marks: bool) -> Vec<String> {
    let mut out = vec![];
    let name = |k: &Key, b: &Value| b["name"].as_str().map_or_else(|| format!("{} {}", k.kind, k.id), String::from);
    // the height of a thing that was erased since is drawn nowhere
    let drawn = |k: &Key| k.kind != "height" || [&*k.plan, ""].iter().any(|p| now.get(&Key::new(p, "element", k.id.split('/').next().unwrap_or(""))).is_some());
    let mut lacks = |k: &Key, body: &Value, n: &Key| out.push(format!("{} needs the {} {}, which would not be there", name(k, body), n.kind, was.get(n).and_then(|r| r.body["name"].as_str()).unwrap_or(&n.id)));
    for (k, to) in edits {
        match to {
            Some((_, body)) if drawn(k) => {
                needs(k, body).iter().filter(|n| (marks || n.kind != "mark") && now.get(n).is_none() && !(was.get(k).is_some_and(|r| r.body == *body) && was.get(n).is_none())).for_each(|n| lacks(k, body, n));
            }
            None if matches!(&*k.kind, "model" | "material") || marks && k.kind == "mark" => {
                for kind in ["element", "model", "height", "photo", "tie"] {
                    for r in now.all(&k.plan, kind) {
                        let of = Key::new(&k.plan, kind, &r.id);
                        if !edits.iter().any(|e| e.0 == of) && drawn(&of) && needs(&of, &r.body).contains(k) {
                            lacks(&of, &r.body, k);
                        }
                    }
                }
            }
            _ => {}
        }
    }
    for (k, to) in edits.iter().filter(|e| e.0.kind == "element") {
        if let Some(why) = to.as_ref().and_then(|v| thing(&v.1)) {
            out.push(format!("{}: {why}", name(k, &to.as_ref().unwrap().1)));
        }
    }
    out.sort();
    out.dedup();
    out
}
