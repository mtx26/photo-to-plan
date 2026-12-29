//! The tools the AIs call: what each is for, what it takes, and the short ones that are not worth a file of their own.
use crate::{draw::{self, LOOKS}, files::height_of, look, place::{Answer, Place, Told, element, metres, said, some}, store::{Key, MAIN, Version}};
use serde::{Deserialize, de::DeserializeOwned};
use serde_json::{Value, json};

const NAMED: usize = 12; // things told for each step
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
        tool("erase", "names: takes these things off. steps: lists the last changes. back_to: takes back all YOUR changes from this step on; those of the others stay, and are told.", json!({"names": names, "steps": yes, "back_to": {"type": "integer"}, "plan": plan}), false, json!(["who"])),
        tool("trial", "A version of the plan of your own, to try something: from start on, all you do with your `who` goes there. update: takes in what the others did since. back: puts it in the plan. end: forgets it. anyway: go on although it says that something would be lost. Without anything: lists the trials.", json!({"do": {"enum": ["start", "update", "back", "end"]}, "anyway": yes}), false, json!([])),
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
    names: Vec<String>,
    steps: bool,
    back_to: Option<i64>,
    plan: String,
}

fn erase(place: &Place, q: Erase) -> Answer {
    let branch = place.branch(&q.who);
    if [q.steps, q.back_to.is_some(), !q.names.is_empty()].iter().filter(|v| **v).count() != 1 {
        return Err("one of names, steps or back_to".into());
    }
    if q.steps {
        let all = place.store.changes(&branch, None, 40).map_err(|e| said(&e))?;
        let v = place.store.now(&branch).ok_or("no such trial")?;
        let steps = all.iter().map(|c| {
            let (many, first) = place.store.touched(c.n, NAMED).map_err(|e| said(&e))?;
            let mut names: Vec<_> = first.iter().map(|(k, was)| name(&v, k, was.as_ref())).collect();
            names.dedup();
            let more = many.saturating_sub(first.len());
            let mut o = json!({"step": c.n, "who": c.who, "did": c.what, "changed": names});
            if more > 0 {
                o["and_more"] = json!(more);
            }
            if c.undone {
                o["undone"] = json!(true);
            }
            Ok(o)
        }).collect::<Result<Vec<_>, String>>()?;
        return Ok(vec![Told::Json(json!({"steps": steps}))]);
    }
    let what;
    let mut told;
    let n = if let Some(from) = q.back_to {
        let those: Vec<i64> = place.store.changes(&branch, Some(&q.who), i64::MAX as usize).map_err(|e| said(&e))?.iter().filter(|c| c.n >= from && !c.undone).map(|c| c.n).collect();
        if those.is_empty() {
            return Err(format!("nothing of yours to take back from step {from} on: steps lists the changes"));
        }
        let (v, stays) = place.store.undo(&branch, &q.who, &those).map_err(|e| format!("{}; nothing was taken back", said(&e)))?;
        what = format!("back to {from}");
        told = json!({"taken_back": those.len()});
        if !stays.is_empty() {
            told["not_taken_back"] = json!(called(&v, &stays));
            told["why"] = json!("changed by someone else since");
        }
        v.n
    } else {
        let b = place.built(&q.who, &q.plan)?;
        what = format!("erase {}", some(&q.names));
        let mut keys = vec![];
        for n in &q.names {
            let e = element(&b.scene, n).map_err(|e| format!("{e}; nothing was erased"))?;
            keys.push(Key::new(&q.plan, "element", &e.id));
        }
        let gone = keys.len();
        let (v, ()) = place.store.change(&branch, &q.who, &what, |_| Ok((keys.into_iter().map(|k| (k, None)).collect(), ()))).map_err(|e: crate::store::Refused| said(&e))?;
        told = json!({"erased": gone});
        v.n
    };
    place.tell(json!({"changed": n, "trial": branch, "plan": q.plan, "who": q.who, "what": what}));
    told["step"] = json!(n);
    Ok(vec![Told::Json(told)])
}

#[derive(Clone, Copy, Deserialize)]
#[serde(rename_all = "lowercase")]
enum Do {
    Start,
    Update,
    Back,
    End,
}

#[derive(Default, Deserialize)]
#[serde(default, deny_unknown_fields)]
struct Trial {
    who: String,
    #[serde(rename = "do")]
    what: Option<Do>,
    anyway: bool,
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
    all.dedup();
    some(all)
}

fn trial(place: &Place, q: Trial) -> Answer {
    let (store, who) = (&place.store, &*q.who);
    let Some(what) = q.what else {
        return Ok(vec![Told::Json(json!({"trials": store.trials()}))]);
    };
    if who.is_empty() {
        return Err("give `who`, your short name: it tells which trial is yours".into());
    }
    let there = store.now(who);
    if matches!(what, Do::Start) {
        if there.is_some() {
            return Err("you have a trial already: update brings it up to date, end forgets it".into());
        }
        store.start(who).map_err(|e| said(&e))?;
        place.tell(json!({"trial": who, "began": true}));
        return Ok(vec![Told::Json(json!({"trial_of": who, "then": "all you do now goes there; back puts it in the plan"}))]);
    }
    let v = there.ok_or("you have no trial: start one first")?;
    let told = match what {
        Do::Start => unreachable!(),
        Do::Update => {
            let (now, both) = store.update(who).map_err(|e| said(&e))?;
            let mut o = json!({"up_to_date": now.n});
            if !both.is_empty() {
                o["changed_by_others_too"] = json!(called(&now, &both));
                o["then"] = json!("yours is what your trial has: look at the one of the plan before back");
            }
            o
        }
        Do::Back => {
            let (own, both) = store.own(who).map_err(|e| said(&e))?;
            if !both.is_empty() && !q.anyway {
                return Err(format!("others changed these in the plan since: {}. update, look, then back; or back with anyway to put yours over theirs. Nothing was changed", called(&v, &both)));
            }
            let to = store.bring(who, who, &format!("trial: {}", called(&v, &own)), q.anyway).map_err(|e| said(&e))?;
            place.tell(json!({"changed": to.n, "trial": MAIN, "who": who, "what": "trial put in the plan"}));
            json!({"now_in_the_plan": called(&v, &own), "step": to.n})
        }
        Do::End => {
            let (own, _) = store.own(who).map_err(|e| said(&e))?;
            if !own.is_empty() && !q.anyway {
                return Err(format!("only in this trial, and lost with it: {}. back puts it in the plan; end with anyway forgets it. Nothing was changed", called(&v, &own)));
            }
            store.end(who).map_err(|e| said(&e))?;
            place.ready.forget(who);
            place.tell(json!({"trial": who, "ended": true}));
            json!({"ended": who})
        }
    };
    Ok(vec![Told::Json(told)])
}

/// One call of a tool, by its name.
pub fn call(place: &Place, name: &str, asked: Value) -> Answer {
    fn read<T: DeserializeOwned>(v: Value) -> Result<T, String> {
        serde_json::from_value(v).map_err(|e| format!("{e}; nothing was changed"))
    }
    let who = asked["who"].as_str().unwrap_or("");
    if who.chars().count() > LONGEST || who.trim() != who || who.chars().any(char::is_control) {
        return Err(format!("who is a short name, {LONGEST} letters at most"));
    }
    if who.is_empty() && matches!(name, "draw" | "erase") {
        return Err("give `who`, your short name: going back takes back your own changes only".into());
    }
    match name {
        "status" => status(place, read(asked)?),
        "beside" => look::look(place, read(asked)?),
        "draw" => draw::draw(place, read(asked)?),
        "erase" => erase(place, read(asked)?),
        "trial" => trial(place, read(asked)?),
        _ => Err(format!("no tool is called {name}")),
    }
}
