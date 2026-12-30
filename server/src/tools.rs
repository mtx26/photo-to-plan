//! The tools the AIs call: what each is for, what it takes, and the short ones that are not worth a file of their own.
use crate::{draw::{self, LOOKS}, files::height_of, holes, look::{self, View}, making, place::{Answer, Place, Told, back, element, metres, said, some}, store::{Edit, Key, MAIN, PAGE, Refused, Version}, zones::{Held, Zone}};
use serde::{Deserialize, de::DeserializeOwned};
use serde_json::{Value, json};

const NAMED: usize = 12; // things told for each step
const MOST: usize = 300; // names of what a trial changed
const STEPS: usize = 40; // changes listed, the latest
const LOOKS_AFTER: [&str; 3] = ["draw", "raise", "make_model"]; // the change and the view of it in one answer
const LONGEST: usize = 24; // letters of the name an AI gives itself

/// What an AI is told once, before the tools.
pub const FIRST: &str = "Photos in, an exact plan out: you recognise things, the program does the geometry. Places are [x, y] in metres, y down the plan; pixels are those of the full photo. Give `who`, one short name for you, at every call. A thing is finished once `beside` shows the 3D as the photo is: draw can answer with that view at once (`beside`: true). Every change is kept and can be taken back with erase. `plan` names another season of the same place; without it, the main plan. To try something without touching the plan: trial.";

pub fn list() -> Value {
    let text = json!({"type": "string"});
    let number = json!({"type": "number"});
    let names = json!({"type": "array", "items": {"type": "string"}});
    let yes = json!({"type": "boolean"});
    let xy = json!({"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2});
    let who = json!({"type": "string", "description": "your short name"});
    let plan = json!({"type": "string", "description": "another season; without it, the main plan"});
    let spot = json!({"type": "object", "additionalProperties": false, "description": "one of: mark; plan [x, y]; photo and image [x, y], on the ground or up_m above it; along: follow the edge of this thing from the point before to the one after",
        "properties": {"mark": text, "plan": xy, "photo": text, "image": xy, "up_m": number, "along": text}});
    let view = json!({"type": "object", "additionalProperties": false, "required": ["photo"], "properties": {"photo": text, "centre": xy, "wide": number}});
    let thing = json!({"type": "object", "additionalProperties": false, "required": ["name"], "properties": {
        "name": {"type": "string", "description": "of a new thing, or the name or identifier of one drawn: only what you tell of it changes"},
        "rename": text,
        "does": {"enum": ["enclosed", "covered", "closed", "go_around", "line", "ground", "movable"], "description": "enclosed: a building; covered: a roof on posts; closed: nobody walks there; go_around; line: fence, wall, hedge; ground; movable"},
        "look": {"enum": LOOKS}, "colour": {"type": "string", "description": "#rrggbb, or none"}, "material": {"type": "string", "description": "one made for this plan, or none"},
        "thing": {"type": "string", "description": "its model, or none"}, "front_deg": {"type": "number", "description": "where its front looks: 0 is x, 90 is y"},
        "points": {"type": "array", "items": spot}, "middle": spot,
        "size_m": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2, "description": "with middle: [along its front, front to back]; without, that of its model"},
        "tall_m": number, "note": {"type": "object", "additionalProperties": false, "required": ["is"], "properties": {"is": {"enum": ["supposed", "again", "none"]}, "why": text}}}});
    let tool = |name: &str, about: &str, takes: Value, reads: bool, need: Value| {
        let mut takes = takes;
        takes["who"] = who.clone();
        json!({"name": name, "description": about, "inputSchema": {"type": "object", "additionalProperties": false, "properties": takes, "required": need}, "annotations": {"readOnlyHint": reads, "openWorldHint": false}})
    };
    json!([
        tool("status", "Where the plan is at, in a few lines. about: all that is told of these things, their place, look and height.", json!({"about": names, "plan": plan}), true, json!([])),
        tool("beside", "Photos beside the 3D seen from the same place. things: up to 4, each in the photos that show it best; or photo (centre and wide in its pixels to see closely), or views. without: things left out because they hide what is behind.", json!({"things": names, "photo": text, "centre": xy, "wide": number, "views": {"type": "array", "items": view, "maxItems": 4}, "without": names, "plan": plan}), true, json!([])),
        tool("draw", "Draws things or changes them, many at once. A thing is told by its points, or by its middle with a size or a model. beside: true answers with the best photos beside the 3D as it is now, or a view {photo, centre, wide}.", json!({"things": {"type": "array", "items": thing, "minItems": 1}, "beside": {"anyOf": [yes, view]}, "plan": plan}), false, json!(["who", "things"])),
        tool("erase", "names: takes these things off. steps: lists the last changes. back_to: takes back all YOUR changes from this step on; those of the others stay, and are told.", json!({"names": names, "steps": yes, "back_to": {"type": "integer"}, "everyone": yes, "plan": plan}), false, json!(["who"])),
tool("trial", "A version of the plan of your own, to try something: from start on, all you do with your `who` goes there. update: takes in what the others did since. back: puts it in the plan. report: what it showed. end: the `who` whose trial is forgotten. anyway: go on although it says that something would be lost. Without anything: lists the trials.", json!({"start": yes, "update": yes, "back": yes, "report": text, "end": text, "anyway": yes}), false, json!([])),
    ])
}

#[derive(Default, Deserialize)]
#[serde(default, deny_unknown_fields)]
struct Status {
    who: String,
    about: Vec<String>,
    plan: String,
}

fn status(place: &Place, q: Status) -> Answer {
    let b = place.built(&q.who, &q.plan)?;
    let (v, site, s) = (&b.version, &b.scene.plan.site, &b.scene);
    let branch = place.branch(&q.who);
    if !q.about.is_empty() {
        let of = |n: &String| -> Result<Value, String> {
            let e = element(s, n)?;
            let mut o = v.get(&Key::new(&q.plan, "element", &e.id)).map_or(Value::Null, |r| r.body.clone());
            let told = Key::new(&q.plan, "height", &height_of(&e.id, ""));
            if let Some(h) = v.get(&told).or_else(|| v.get(&Key::new("", "height", &told.id))) {
                o["height"] = h.body.clone();
            }
            Ok(o)
        };
        return Ok(vec![Told::Json(json!(q.about.iter().map(|n| of(n).unwrap_or_else(|why| json!({"name": n, "why": why}))).collect::<Vec<_>>()))]);
    }
    let away: Vec<_> = b.scene.plan.photos.iter().filter(|c| s.eye(&c.id).is_none()).map(|c| &c.name).collect();
    let mut o = json!({"size_m": [metres(site.extent.width_m), metres(site.extent.height_m)], "things": site.elements.len(), "models": site.things.len(), "photos": s.plan.photos.len(), "marks": s.plan.marks.marks.len(), "step": v.n});
    if !away.is_empty() {
        o["photos_not_placed_or_from_above"] = json!(some(away));
    }
    let plans = v.plans();
    if !plans.is_empty() {
        o["other_plans"] = json!(plans);
    }
    if branch != MAIN {
        o["you_are_in"] = json!("your trial");
    }
    Ok(vec![Told::Json(o)])
}

#[derive(Default, Deserialize)]
#[serde(default, deny_unknown_fields)]
struct Erase {
    who: String,
    name: Option<String>,
    names: Vec<String>,
    steps: bool,
    back_to: Option<i64>,
    everyone: bool,
    plan: String,
}

pub fn steps(place: &Place, branch: &str) -> Result<Value, String> {
    let all = place.store.changes(branch, None, STEPS).map_err(|e| said(&e))?;
    let v = place.store.now(branch).ok_or("no such trial")?;
    all.iter().map(|c| {
        let (many, first) = place.store.touched(c.n, NAMED).map_err(|e| said(&e))?;
        let mut names: Vec<_> = first.iter().map(|(k, was)| name(&v, k, was.as_ref())).collect();
        names.dedup();
        let more = many.saturating_sub(first.len());
        let mut o = json!({"step": c.n});
        if !c.who.is_empty() {
            o["who"] = json!(c.who);
        }
        (o["before"], o["changed"], o["when"]) = (json!(c.what), json!(names), json!(when(c.at)));
        if more > 0 {
            o["and_more"] = json!(more);
        }
        if c.undone {
            o["undone"] = json!(true);
        }
        Ok(o)
    }).collect()
}

/// Whether an AI may change all of the plan, or of its trial.
fn whole(place: &Place, who: &str) -> bool {
    who.is_empty() || who == PAGE || place.branch(who) != MAIN || place.store.now(MAIN).and_then(|v| Held::of(&v, who)).map_or(place.bridge().is_none(), |h| matches!(h.zone, Zone::Whole))
}

/// Takes back all the changes of an AI from a step on, or those of everyone.
pub fn take_back(place: &Place, who: &str, from: i64, everyone: bool) -> Result<Value, String> {
    if everyone && !whole(place, who) {
        return Err("everyone takes back what others did too: ask an AI whose zone is the whole plan".into());
    }
    let branch = place.branch(who);
    let all = place.store.changes(&branch, None, i64::MAX as usize).map_err(|e| said(&e))?;
    if !place.store.kept(&branch, from).map_err(|e| said(&e))? {
        return Err(format!("no step {from} is kept: call erase with steps true, it lists them"));
    }
    let those: Vec<i64> = all.iter().filter(|c| c.n >= from && (everyone || c.who == who)).map(|c| c.n).collect();
    if those.is_empty() {
        let mut others: Vec<&str> = all.iter().filter(|c| c.n >= from).map(|c| &*c.who).collect();
        others.sort_unstable();
        others.dedup();
        return Err(format!("since step {from} only others changed the plan ({}): nothing of yours to undo. everyone undoes theirs, once the person agrees", others.join(", ")));
    }
    // who has no zone, such as the person, takes back what is theirs
    let zone = if branch == MAIN { place.store.now(MAIN).and_then(|v| Held::of(&v, who)) } else { None };
    let what = format!("back to {from}");
    let mut others: Vec<String> = all.iter().filter(|c| c.n >= from && c.who != who && !c.undone).map(|c| if c.who.is_empty() { "an AI without a name".into() } else { c.who.clone() }).collect();
    others.sort();
    others.dedup();
    let (v, stays) = place.store.undo(&branch, who, &what, &those, |v, edits| {
        let far = zone.as_ref().map(|z| z.outside(v, edits)).filter(|f| !f.is_empty())?;
        Some(format!("outside the zone of {who}: {}; ask an AI whose zone holds it, or whose thing it is", some(far)))
    }).map_err(|e| format!("{}; nothing was taken back", said(&e)))?;
    let mut told = json!({"back_to": from, "undo": back(v.n)});
    if !others.is_empty() {
        let others = others.join(", ");
        if everyone {
            told["also_undone"] = json!(format!("{others} had changed the plan since then: that is undone too. Tell the person, or take this back with `undo`"));
        } else {
            told["others_kept"] = json!(format!("{others} changed the plan since: that stays"));
        }
    }
    if !stays.is_empty() {
        told["not_undone"] = json!(called(&v, &stays));
        told["why"] = json!("changed by someone else since");
    }
    place.tell(json!({"changed": v.n, "trial": branch, "who": who, "what": what}));
    Ok(told)
}

/// Things drawn are taken off here; None: what is told is something else, a photo or a mark.
fn erase(place: &Place, mut q: Erase) -> Result<Option<Vec<Told>>, String> {
    let one = q.name.is_some() && q.names.is_empty();
    q.names.extend(q.name.take());
    if [q.steps, q.back_to.is_some(), !q.names.is_empty()].iter().filter(|v| **v).count() != 1 {
        return Err("one of names, steps or back_to".into());
    }
    let branch = place.branch(&q.who);
    if q.steps {
        return Ok(Some(vec![Told::Json(json!({"steps": steps(place, &branch)?}))]));
    }
    if let Some(from) = q.back_to {
        place.begins(&q.who, "erase")?;
        return take_back(place, &q.who, from, q.everyone).map(|o| Some(vec![Told::Json(o)]));
    }
    let b = place.built(&q.who, &q.plan)?;
    let found: Result<Vec<Key>, String> = q.names.iter().map(|n| element(&b.scene, n).map(|e| Key::new(&q.plan, "element", &e.id))).collect();
    let mut keys = match found {
        Ok(keys) => keys,
        Err(_) if place.bridge().is_some() && q.plan.is_empty() => return Ok(None),
        Err(e) => return Err(format!("{e}; nothing was erased")),
    };
    keys.sort();
    keys.dedup();
    let called: Vec<String> = keys.iter().map(|k| b.scene.at.get(&k.id).map_or_else(|| k.id.clone(), |&i| b.scene.plan.site.elements[i].name.clone())).collect();
    let too = |n: &str| {
        let same = |m: &str| m.trim().to_lowercase() == n.trim().to_lowercase();
        let also: Vec<&str> = [("a photo", b.scene.plan.photos.iter().any(|c| same(&c.name))), ("a mark", b.scene.plan.marks.marks.iter().any(|m| same(&m.name)))].iter().filter(|a| a.1).map(|a| a.0).collect();
        let mut o = json!({"erased": n, "from": "the plan"});
        if !also.is_empty() {
            o["still_there"] = json!(format!("{} of this name: call again to erase it too", also.join(" and ")));
        }
        o
    };
    let mut told = if one { too(&called[0]) } else { json!({"erased": called.iter().map(|n| too(n)).collect::<Vec<_>>()}) };
    // a thing goes with its heights, unless it is still drawn in another plan, that reads them here
    let v = &b.version;
    let others = |id: &str| q.plan.is_empty() && v.plans().iter().any(|p| v.get(&Key::new(p, "element", id)).is_some());
    let heights = v.all(&q.plan, "height").iter().filter(|r| r.id.split('/').next().is_some_and(|id| keys.iter().any(|k| k.id == id) && !others(id))).map(|r| Key::new(&q.plan, "height", &r.id));
    let edits: Vec<_> = heights.collect::<Vec<_>>().into_iter().chain(keys.iter().cloned()).map(|k| (k, None)).collect();
    if let Some(far) = place.zone(&q.who, "erase")?.map(|z| z.outside(&b.version, &edits)).filter(|f| !f.is_empty()) {
        return Err(format!("outside the zone of {}: {}. Nothing was erased; ask an AI whose zone holds it, or whose thing it is", q.who, some(far)));
    }
    let what = format!("erase {}", some(&q.names));
    let (v, ()) = place.store.change(&branch, &q.who, &what, |_| Ok((edits, ()))).map_err(|e: Refused| said(&e))?;
    place.tell(json!({"changed": v.n, "trial": branch, "plan": q.plan, "who": q.who, "what": what}));
    told["undo"] = json!(back(v.n));
    Ok(Some(vec![Told::Json(told)]))
}

#[derive(Default, Deserialize)]
#[serde(default, deny_unknown_fields)]
struct Trial {
    who: String,
    start: bool,
    update: bool,
    back: bool,
    report: Option<String>,
    end: Option<String>,
}

/// What a row is, for who reads: a thing by its name, its height as well.
fn name(v: &Version, k: &Key, was: Option<&Value>) -> String {
    let own = |b: &Value| b["name"].as_str().map(String::from);
    let of = was.or_else(|| v.get(k).map(|r| &r.body));
    let thing = || of?["id"].as_str().and_then(|id| own(&v.get(&Key::new(&k.plan, "element", id))?.body));
    of.and_then(own).or_else(thing).unwrap_or_else(|| if k.kind == "element" { k.id.clone() } else { format!("{} {}", k.kind, k.id) })
}
fn called(v: &Version, keys: &[Key]) -> String {
    let mut all: Vec<_> = keys.iter().map(|k| name(v, k, None)).collect();
    all.sort();
    all.dedup();
    some(all)
}

/// The names of what a trial changed, each once: who brings it back reads them all first.
fn listed(main: &Version, there: &Version, keys: &[Key]) -> Vec<String> {
    let mut all: Vec<String> = vec![];
    for k in keys {
        let photo = Key::new("", "photo", k.id.strip_suffix(".asis").unwrap_or(&k.id));
        let k = if k.kind == "image" { &photo } else { k };
        let n = name(if there.get(k).is_some() { there } else { main }, k, None);
        if !all.contains(&n) {
            all.push(n);
        }
    }
    if all.len() > MOST {
        let more = all.len() - MOST;
        all.truncate(MOST);
        all.push(format!("and {more} more"));
    }
    all
}

const APART: &str = "photos, clicks, marks and what is of the whole plan do not come: do those in the plan";

/// Why what a trial changed does not go into the plan, when it does not. Nothing said: it never does, and this is told once for all of it.
fn stays(from: &Version, there: &Version, zone: Option<&Held>, e: &Edit) -> Option<String> {
    let k = &e.0;
    if matches!(&*k.kind, "photo" | "image" | "mark" | "tie" | "camera" | "head" | "file") {
        return Some(String::new());
    }
    let unknown = |r: &Value| r["photo"].as_str().is_some_and(|p| from.get(&Key::new("", "photo", p)).is_none());
    if k.kind == "height" && e.1.as_ref().is_some_and(|v| v.1["reads"].as_array().into_iter().flatten().any(unknown)) {
        return Some("its height was clicked in a photo that only the trial has: add that photo to the plan, or give its height (tall_m, height_m)".into());
    }
    let drawn = |v: &Version| [&*k.plan, ""].iter().any(|p| v.get(&Key::new(p, "element", k.id.split('/').next().unwrap_or(""))).is_some());
    if k.kind == "height" && e.1.is_some() && !drawn(there) && !drawn(from) {
        return Some(String::new()); // that of a thing erased since
    }
    let zone = zone?;
    if matches!(&*k.kind, "model" | "material") {
        return (from.get(k).is_some() && zone.uses(from, k)).then(|| "things out of your zone are drawn with it".into());
    }
    // a height goes with its thing, drawn in the trial perhaps
    let thing = if k.kind == "height" { Key::new(&k.plan, "element", k.id.split('/').next().unwrap_or("")) } else { k.clone() };
    let of = |v: &Version| v.get(&thing).map(|r| r.body.clone());
    let all: Vec<Value> = [of(from), of(there), e.1.as_ref().map(|v| v.1.clone()).filter(|_| k.kind != "height")].into_iter().flatten().collect();
    zone.far(from, &all)
}

fn trial(place: &Place, q: Trial) -> Answer {
    let (store, who) = (&place.store, &*q.who);
    let fail = |e: Refused| said(&e);
    if [q.start, q.update, q.back, q.report.is_some(), q.end.is_some()].iter().filter(|v| **v).count() > 1 {
        return Err("one at a time: start, update, back, report or end; nothing was changed".into());
    }
    if q.start {
        if store.now(who).is_some() {
            return Err(format!("{who} has a trial already: update brings it up to date, end erases it"));
        }
        let _idle = place.idle(who)?; // what waits to be written in the plan would go in the trial
        store.start(who).map_err(fail)?;
        place.tell(json!({"trial": who, "began": true}));
        return Ok(vec![Told::Json(json!({"trial_of": who, "then": "all you do with this `who` now goes into your copy. When done: trial with report"}))]);
    }
    if let Some(end) = &q.end {
        let end = end.trim();
        let v = store.now(end).filter(|_| !end.is_empty()).ok_or_else(|| format!("no trial of {end}: call trial without anything, it lists them"))?;
        let own_zone = store.now(MAIN).and_then(|v| Held::of(&v, who));
        if end != who && !own_zone.is_some_and(|h| matches!(h.zone, Zone::Whole)) {
            return Err(format!("this trial is not yours: {end} ends it, or an AI whose zone is the whole plan; nothing was changed"));
        }
        let _idle = place.idle(end)?;
        let left = listed(&*store.now(MAIN).ok_or("no plan")?, &v, &store.own(end).map_err(fail)?);
        if !left.is_empty() && !place.warned(end, &left) { // told once, before it is lost
            return Err(format!("only in this trial, not in the plan: {}. Ending it erases them for good. Bring them with back, or ask the AI whose zone it is; when nothing of it is to be kept, to erase them all the same, call end again. Nothing was changed", left.join(", ")));
        }
        store.end(end).map_err(fail)?;
        place.ready.forget(end);
        place.tell(json!({"trial": end, "ended": true}));
        let mut o = json!({"ended": end});
        if !left.is_empty() {
            o["erased_with_it"] = json!(left);
        }
        return Ok(vec![Told::Json(o)]);
    }
    if q.back && let Some(b) = place.bridge() {
        b.tell_seen_in(who)?; // what was found alike comes with it
    }
    let there = store.now(who).filter(|_| !who.is_empty());
    let mut zone = store.now(MAIN).and_then(|v| Held::of(&v, who));
    if q.back && zone.is_none() && let Some(b) = place.bridge() {
        b.place(who, "trial")?; // as for any tool that changes the plan
        zone = Some(store.now(MAIN).and_then(|v| Held::of(&v, who)).ok_or_else(|| format!("{who} has no zone in the plan: nothing was changed"))?);
    }
    let why = |main: &Version, v: &Version, stay: &[(Key, String)]| {
        let mut out = serde_json::Map::new();
        for (k, w) in stay.iter().filter(|s| !s.1.is_empty()) {
            listed(main, v, std::slice::from_ref(k)).into_iter().for_each(|n| { out.entry(n).or_insert(json!(w)); });
        }
        out
    };
    if !q.update && !q.back && q.report.is_none() {
        let (mut all, mut o) = (vec![], json!({}));
        for t in store.trials() {
            let (at, report) = store.about(&t).map_err(fail)?;
            let mut one = json!({"who": t, "began": when(at)});
            if let Some(v) = there.as_ref().filter(|_| t == who) {
                let (own, main) = (store.own(who).map_err(fail)?, store.now(MAIN).ok_or("no plan")?);
                one["changed"] = json!(listed(&main, v, &own));
                let left: Vec<_> = own.into_iter().filter_map(|k| { let w = stays(&main, v, zone.as_ref(), &v.edit(&k))?; Some((k, w)) }).collect();
                let mut left = why(&main, v, &left);
                if !left.is_empty() {
                    let more = left.len().saturating_sub(NAMED);
                    let over: Vec<String> = left.keys().skip(NAMED).cloned().collect();
                    over.iter().for_each(|k| { left.shift_remove(k); });
                    o["back_would_leave"] = Value::Object(left);
                    if more > 0 {
                        o["and_more"] = json!(more);
                    }
                }
            }
            if let Some(r) = report {
                one["report"] = json!(r);
            }
            all.push(one);
        }
        if there.is_some() && zone.is_none() && let Some(main) = store.now(MAIN) && !main.all("", "zones").is_empty() {
            o["no_zone"] = json!("you have none in the plan, so back may be refused: before that, ask an AI whose zone holds the place to give you one (zones, set)");
        }
        o["trials"] = json!(all);
        return Ok(vec![Told::Json(o)]);
    }
    let v = there.ok_or_else(|| format!("{who} has no trial: call trial with start first"))?;
    if let Some(said) = &q.report {
        store.report(who, &said.chars().take(4000).collect::<String>()).map_err(fail)?;
        return Ok(vec![Told::Json(json!({"kept": true, "then": "tell the AI that asked for this trial: it reads the report with trial, then ends it"}))]);
    }
    let _idle = place.idle(who)?;
    if q.update {
        let (now, lost) = store.update(who).map_err(fail)?;
        let main = store.now(MAIN).ok_or("no plan")?;
        let mut o = json!({"up_to_date": who, "still_changed": listed(&main, &now, &store.own(who).map_err(fail)?)});
        if !lost.is_empty() {
            o["plan_stands"] = json!(listed(&main, &v, &lost));
        }
        return Ok(vec![Told::Json(o)]);
    }
    let before = store.now(MAIN).ok_or("no plan")?;
    let got = store.bring(who, who, "trial back", |from, e| stays(from, &v, zone.as_ref(), e)).map_err(fail)?;
    let (stands, kept) = (listed(&before, &v, &got.stands), listed(&before, &v, &got.kept));
    let came: Vec<_> = listed(&before, &v, &got.came).into_iter().filter(|n| !stands.contains(n)).collect();
    let mut o = json!({"now_in_the_plan": came});
    if got.version.n != before.n {
        o["undo"] = json!(format!("end the trial, then {}", back(got.version.n)));
        place.tell(json!({"changed": got.version.n, "trial": MAIN, "who": who, "what": "trial put in the plan"}));
    }
    let left = why(&before, &v, &got.stays);
    if !left.is_empty() {
        o["stays_in_the_trial"] = Value::Object(left);
    }
    if !stands.is_empty() {
        o["plan_stands"] = json!(stands);
    }
    if !kept.is_empty() {
        o["yours_only_in_your_copy"] = json!(kept);
        o["why"] = json!("both changed them: look at the one of the plan. update would put it in your copy, over yours");
    }
    o["then"] = json!(format!("{APART}. All you do still goes into your copy"));
    Ok(vec![Told::Json(o)])
}


/// The tools the page may call for the person, and those of an AI, by name. What is told that is not known here goes to the other program.
pub fn call(place: &Place, name: &str, mut asked: Value) -> Answer {
    let Some(o) = asked.as_object_mut() else { return Err("the arguments of a tool are an object".into()) };
    o.retain(|_, v| !v.is_null());
    let who = asked["who"].as_str().unwrap_or("").split_whitespace().collect::<Vec<_>>().join(" ");
    if who.chars().count() > LONGEST || who.chars().any(char::is_control) {
        return Err(format!("who is a short name, {LONGEST} letters at most"));
    }
    asked["who"] = json!(who);
    if who == PAGE {
        return Err(format!("{PAGE} is the person: give a name of your own"));
    }
    // with the other program an AI alone on the plan needs none: it is asked for once there are two
    if who.is_empty() && place.bridge().is_none() && matches!(name, "draw" | "erase" | "raise" | "make_model" | "make_material") && asked["steps"] != true {
        return Err("give `who`, your short name: going back takes back your own changes only".into());
    }
    if who.is_empty() && name == "trial" && asked.as_object().is_some_and(|o| o.len() > 1) {
        return Err("give `who`, your short name: it tells which copy is yours".into());
    }
    let began = std::time::Instant::now();
    let (branch, _at_work) = place.at_work(&who, name)?;
    let number = || if branch == MAIN || name == "trial" { None } else { place.store.number(&branch).ok() };
    let its = number();
    let over = |r: Answer| if r.is_err() && number() != its { Err("your trial ended or was moved meanwhile: call again; nothing was changed".into()) } else { r };
    let out = native(place, name, &asked);
    let Some(out) = out.transpose() else { return over(beyond(place, &branch, &who, name, asked)) };
    let mut out = over(out);
    if let Some(b) = place.bridge() {
        tell_beside(place, &branch, &who, name, &asked, began.elapsed().as_secs_f64(), &out);
        if let Ok(all) = &mut out && remarked(place, &who) && let Some(Told::Json(Value::Object(first))) = all.first_mut() {
            match b.remarks(&who) {
                Ok(said) => first.extend(said),
                Err(e) => eprintln!("remarks not told to {who}: {e}"), // the work is done: it is not told as refused
            }
        }
    }
    out
}

/// What is done here; None: not known here, all of it or something told.
fn native(place: &Place, name: &str, asked: &Value) -> Result<Option<Vec<Told>>, String> {
    let other = place.bridge().is_some();
    fn read<T: DeserializeOwned>(v: &Value, other: bool) -> Result<Option<T>, String> {
        match T::deserialize(v) {
            Ok(q) => Ok(Some(q)),
            Err(_) if other => Ok(None), // it says better what is wrong, or knows more
            Err(e) => Err(format!("{e}; nothing was changed")),
        }
    }
    // nothing was changed: the other program says why with more words, such as who has what is missing here
    let better = |r: Result<Option<Vec<Told>>, String>| if r.is_err() && other && asked["plan"].as_str().is_none_or(str::is_empty) && asked["back_to"].is_null() { Ok(None) } else { r };
    match name {
        "status" if !other => read(asked, other)?.map(|q| status(place, q)).transpose(),
        "beside" if other && !asked["views"].is_null() && ["things", "photo", "centre", "wide"].iter().any(|k| !asked[*k].is_null()) => Ok(None), // it says why not
        "beside" if other && ["things", "views", "photo"].iter().all(|k| asked[*k].is_null()) => Ok(None), // what is left to check, or what is wrong in what was told
        "beside" => read(asked, other)?.map(|q| look::look(place, q)).transpose(),
        "draw" if other && asked["things"].as_array().into_iter().flatten().any(|t| t["note"]["is"] == "wrong" || t["note"]["is"] == "settled") => Ok(None), // said of the thing of another
        "draw" => better(read(asked, other)?.map(|q| draw::draw(place, q)).transpose()),
        "holes" => read(asked, other)?.map(|q| holes::holes(place, q)).transpose(),
        "make_model" => better(read(asked, other)?.map(|q| making::make(place, q)).transpose()),
        "erase" => better(match read(asked, other)? { Some(q) => erase(place, q), None => Ok(None) }),
        "trial" => read(asked, false)?.map(|q| trial(place, q)).transpose(),
        _ if other => Ok(None),
        _ => Err(format!("no tool is called {name}")),
    }
}

/// A tool of the other program. The view asked for with a change is made here.
fn beyond(place: &Place, branch: &str, who: &str, name: &str, mut asked: Value) -> Answer {
    let bridge = place.bridge().ok_or("no such tool")?;
    let after = if LOOKS_AFTER.contains(&name) { asked.as_object_mut().and_then(|o| o.remove("beside")) } else { None };
    if asked["plan"] == "" {
        asked.as_object_mut().map(|o| o.remove("plan"));
    }
    let season = asked["plan"].as_str().unwrap_or("").to_string();
    let (all, step) = bridge.call(branch, who, name, &asked)?;
    let mut out: Vec<Told> = all.into_iter().map(|o| if o["type"] == "image" { Told::Sent(o) } else { Told::Json(o) }).collect();
    if let Some(Told::Json(Value::Object(first))) = out.first_mut() {
        if let Some(n) = step {
            first.insert("undo".into(), json!(back(n)));
        }
        if after.is_some() {
            first.remove("next_time");
        }
    }
    if let Some(n) = step {
        place.tell(json!({"changed": n, "trial": branch, "who": who, "what": name}));
    }
    if let Some(v) = after {
        let seen = if v == true { Err("tell the photo".to_string()) } else { View::deserialize(&v).map_err(|e| e.to_string()) }.and_then(|v| look::after(place, who, &season, vec![], Some(v)));
        match seen {
            Ok(more) => out.extend(more),
            Err(e) => out.push(Told::Json(json!({"beside": format!("what you gave is kept, only this view failed: {e}")}))),
        }
    }
    Ok(out)
}

/// Whether somebody said something of the things of this AI, or settled what it said, that it was not told.
fn remarked(place: &Place, who: &str) -> bool {
    let told = |r: &Value| r["told"].as_array().is_some_and(|t| t.iter().any(|w| w == who));
    !who.is_empty() && place.store.now(MAIN).is_some_and(|v| v.all("", "remarks").iter().any(|r| r.body.as_array().into_iter().flatten().any(|r| !told(r) && r.get("settled").is_some() == (r["who"] == who))))
}

/// What was done here, for who follows on the page.
fn tell_beside(place: &Place, branch: &str, who: &str, name: &str, asked: &Value, took: f64, out: &Answer) {
    let mut about: Vec<&str> = vec![];
    for o in std::iter::once(asked).chain(["views", "things", "more"].iter().flat_map(|k| asked[*k].as_array().into_iter().flatten())) {
        about.extend(["photo", "name"].iter().filter_map(|k| o[*k].as_str()));
    }
    about.extend(["things", "names"].iter().flat_map(|k| asked[*k].as_array().into_iter().flatten()).filter_map(Value::as_str));
    let mut act = json!({"tool": name, "took_s": (took * 10.).round() / 10., "about": about});
    let (mut looks, mut pictures) = (vec![], vec![]);
    match out {
        Err(e) => act["error"] = json!(e),
        Ok(all) => for t in all {
            match t {
                Told::Json(o) if o["wide"].is_number() && o["photo"].is_string() => looks.push(json!({"photo": o["photo"], "centre": o["centre"], "wide": o["wide"]})),
                Told::Picture(p) => pictures.push(crate::web::base64(p)),
                _ => {}
            }
        }
    }
    // a part of a photo is told by its corner there
    let looks: Vec<Value> = place.store.now(branch).map(|v| looks.into_iter().filter_map(|l| {
        let c = v.all("", "photo").iter().find(|r| r.body["name"] == l["photo"])?;
        let ([w, h], wide) = (<[f64; 2]>::deserialize(&c.body["image"]).ok()?, l["wide"].as_f64()?);
        let at = <[f64; 2]>::deserialize(&l["centre"]).ok()?;
        Some(json!({"id": c.id, "box": [(at[0] - wide / 2.).max(0.), (at[1] - wide * h / w / 2.).max(0.), wide]}))
    }).collect()).unwrap_or_default();
    place.did(branch, json!({"who": who, "act": act, "looks": looks, "pictures": pictures}));
}

/// The tools as the AIs are told of them: those of the other program, and what is done here besides.
pub fn all(place: &Place) -> Result<(String, Value), String> {
    let Some(b) = place.bridge() else { return Ok((FIRST.into(), list())) };
    let mut t = b.tools()?;
    for o in t["tools"].as_array_mut().into_iter().flatten() {
        let name = o["name"].as_str().unwrap_or("").to_string();
        let has = &mut o["inputSchema"]["properties"];
        let season = json!({"type": "string", "description": "Another season of the same place; without it, the main plan"});
        if matches!(&*name, "draw" | "erase" | "beside") && has["plan"].is_null() {
            has["plan"] = season;
        }
        if LOOKS_AFTER.contains(&&*name) {
            let view = has["beside"].take();
            has["beside"] = if name == "draw" { json!({"description": "To see the place right after this change, without another call: true, the photos that show it best beside the 3D; or one photo, as the tool `beside` shows it", "anyOf": [{"type": "boolean"}, view]}) } else { view };
        }
    }
    let first = t["first"].as_str().unwrap_or("").to_string();
    Ok((first, t["tools"].take()))
}

fn when(at: i64) -> String {
    let ago = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map_or(0, |d| d.as_secs() as i64 - at);
    match ago {
        ..90 => format!("{ago} s ago"),
        90..5400 => format!("{} min ago", ago / 60),
        5400..172_800 => format!("{} h ago", ago / 3600),
        _ => format!("{} days ago", ago / 86400),
    }
}
