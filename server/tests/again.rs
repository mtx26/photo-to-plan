//! After a change only what it touches is made again: the 3D must be the one made from nothing.
use plan::{built::{Built, Ready3D}, files, store::{Edit, Key, MAIN, Refused, Store}};
use serde_json::{Value, json};
use std::{sync::Arc, time::Instant};

fn told(b: &Built) -> Vec<String> {
    let mut all: Vec<_> = b.shown().map(|s| format!("{:?}", s.part)).collect();
    all.sort();
    all
}

fn hold(site: &str) {
    let folder = std::env::temp_dir().join(format!("again-{}-{}", std::process::id(), site.len()));
    std::fs::create_dir_all(&folder).unwrap();
    let store = Arc::new(Store::open(&folder.join("plan.db")).unwrap());
    let lines = files::read(site.as_ref()).unwrap();
    store.change(MAIN, "", "import", |_| Ok::<_, Refused>((lines, ()))).unwrap();
    let ready = Ready3D::new(store.clone());
    let at = Instant::now();
    let first = ready.now(MAIN, "").unwrap();
    println!("all of it in {:?}: {} parts", at.elapsed(), first.made);
    let version = store.now(MAIN).unwrap();
    // one of each kind of thing, moved, then taken off; a model changed; a height
    let mut seen = std::collections::HashSet::new();
    let mut changes: Vec<(String, Vec<Edit>)> = vec![];
    for r in version.all("", "element") {
        if !seen.insert((r.body["does"].to_string(), r.body["look"].to_string(), r.body.get("thing").is_some())) {
            continue;
        }
        let k = Key::new("", "element", &r.id);
        let mut e = r.body.clone();
        match e["shape"].get_mut("points").and_then(Value::as_array_mut) {
            Some(points) => points.iter_mut().for_each(|p| p[0] = json!(p[0].as_f64().unwrap() + 0.3)),
            None => e["shape"]["x"] = json!(e["shape"]["x"].as_f64().unwrap() + 0.3),
        }
        let said = format!("{} {}", r.body["does"], r.body["look"]);
        changes.push((format!("{said} moved"), vec![(k.clone(), Some((r.place, e)))]));
        changes.push((format!("{said} taken off"), vec![(k, None)]));
    }
    for r in version.all("", "model").iter().take(2) {
        let mut m = r.body.clone();
        m["parts"].as_array_mut().unwrap().truncate(1);
        changes.push((format!("model {}", r.id), vec![(Key::new("", "model", &r.id), Some((r.place, m)))]));
    }
    for r in version.all("", "height").iter().step_by(1 + version.all("", "height").len() / 6) {
        changes.push((format!("height of {}", r.id), vec![(Key::new("", "height", &r.id), None)]));
    }
    // a large plan is made again from nothing each time: some of the changes are enough
    let every = changes.len().div_ceil(24);
    let (mut worst, mut n) = (0., 0);
    for (said, edits) in changes.into_iter().step_by(every) {
        store.change(MAIN, "t", &said, |_| Ok::<_, Refused>((edits, ()))).unwrap();
        let at = Instant::now();
        let again = ready.now(MAIN, "").unwrap();
        let took = at.elapsed();
        worst = f64::max(worst, took.as_secs_f64());
        println!("{said}: {:?}, {} parts made of {}", took, again.made, again.ready.len());
        let whole = Built::new(again.version.clone(), "", None).unwrap();
        assert!(told(&again) == told(&whole), "{said}: not the 3D of the whole plan made again");
        n += 1;
    }
    println!("{n} changes, {worst:.3} s at worst");
    std::fs::remove_dir_all(&folder).unwrap();
}

#[test]
fn an_invented_plan() {
    hold(concat!(env!("CARGO_MANIFEST_DIR"), "/tests/plan/site.json"));
}

#[test]
#[ignore = "needs SAME_PLAN, a plan that is not in this repository"]
fn another_plan() {
    hold(&std::env::var("SAME_PLAN").expect("SAME_PLAN"));
}
