//! `make_model`: models of the plan's own, made or changed, each shown from four sides.
use crate::{camera::{Camera, Pose}, draw::LOOKS, drawing::given, faces::ends, images::Image, look::{self, View}, materials::Material, models::Model, picture::{Frame, Ready, seen}, place::{Answer, Place, Told, back, photo, said, some}, scene::Scene, site::{Extent, Marks, Plan, Site}, store::{Edit, Key, Refused, Version}};
use rayon::prelude::*;
use serde::Deserialize;
use serde_json::{Map, Value, json};
use std::{collections::{HashMap, HashSet}, sync::Arc};

const SHAPES: [(&str, &[&str]); 6] = [("box", &["top"]), ("ball", &["sides"]), ("lathe", &["sides"]), ("bar", &["r", "sides"]), ("plate", &["thick"]), ("cloth", &[])];
const COMMON: [&str; 7] = ["look", "at", "turn", "repeat", "mirror", "above", "smooth"];
const PARTS: [&str; 8] = ["brick", "slats", "timber", "pane", "panel", "frame", "frosted", "bark"]; // what only a part of a model can be made of, besides the looks
/// Drawn by the program itself: they have no parts, and a model of the plan of the same name holds before them.
const TOOL: [&str; 10] = ["table", "chair", "armchair", "chest", "cabinet", "shed", "tunnel", "conifer", "fruit_tree", "ivy_tree"];
const MOST: usize = 600; // triangles of one model
const COPIES: usize = 300; // of one shape, all its repeats together
const LONGEST: usize = 64; // parts of a model, places of a shape
const MODELS: u64 = 1500; // `models_most`
const SIDES: [(&str, f64, f64); 4] = [("front", 0., 12.), ("its right", 90., 12.), ("back", 180., 12.), ("above", 0., 80.)]; // around it, then how high
const ACROSS: usize = 304; // pixels of each
const TITLE: usize = 22;
const CLOSE: usize = 1200; // pixels across of a photo to compare with
const SHOWN: usize = 3; // things drawn with it that are shown at once

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct Change {
    part: usize,
    to: Map<String, Value>,
}

#[derive(Debug, Default, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct One {
    name: String,
    like: Option<String>,
    parts: Option<Vec<Value>>,
    change: Vec<Change>,
    drop: Vec<usize>,
    add: Vec<Value>,
    en: Option<String>,
    fr: Option<String>,
    about: Option<String>,
    look: Option<String>,
    photo: Option<String>,
    centre: Option<[f64; 2]>,
    wide: Option<f64>,
}

#[derive(Debug, Deserialize)]
pub struct Asked {
    #[serde(default)]
    who: String,
    #[serde(default)]
    more: Vec<One>,
    beside: Option<View>,
    #[serde(flatten)]
    first: Map<String, Value>, // a flattened struct would let through what is not known
}

type Known = HashMap<String, Arc<Material>>;

fn num(v: &Value, low: f64, high: f64) -> bool {
    v.as_f64().is_some_and(|v| (low..=high).contains(&v))
}
fn nums(v: &Value, n: usize, low: f64, high: f64) -> bool {
    v.as_array().is_some_and(|a| a.len() == n && a.iter().all(|v| num(v, low, high)))
}
fn list(v: &Value, least: usize, each: impl Fn(&Value) -> bool) -> bool {
    v.as_array().is_some_and(|a| (least..=LONGEST).contains(&a.len()) && a.iter().all(each))
}

/// How many copies the repeats of a part make; none when they are not told right.
fn copies(v: &Value) -> Option<usize> {
    let one = std::slice::from_ref(v);
    let all = v.as_array().map_or(one, |a| a);
    if let Some(places) = all.iter().find_map(|r| r.get("places")) {
        let right = |q: &Value| q.as_array().is_some_and(|q| (3..=5).contains(&q.len()) && q[..3].iter().all(|v| num(v, -100., 100.)) && q.get(3).is_none_or(|v| num(v, -360., 360.)) && q.get(4).is_none_or(|v| num(v, 0.1, 4.)));
        let places = places.as_array()?;
        return (all.len() == 1 && all[0].as_object()?.len() == 1 && (1..=COPIES).contains(&places.len()) && places.iter().all(right)).then_some(places.len());
    }
    all.iter().try_fold(1usize, |many, r| {
        let right = r.as_object()?.iter().all(|(k, v)| match &**k {
            "n" => true,
            "step" => nums(v, 3, -100., 100.),
            "turn" => num(v, -360., 360.),
            "about" => nums(v, 2, -100., 100.),
            "size" => num(v, 0.1, 4.),
            _ => false,
        });
        let n = many * usize::try_from(r["n"].as_u64()?).ok().filter(|n| (1..=COPIES).contains(n))?;
        (right && n <= COPIES).then_some(n)
    })
}

/// What is wrong with a part, in a few words. `looks`: whether something is a material.
fn wrong(p: &Value, looks: &dyn Fn(&str) -> bool) -> Option<&'static str> {
    let none = "holds one of box, ball, lathe, bar, plate, cloth";
    let Some(o) = p.as_object() else { return Some(none) };
    let mut kinds = SHAPES.iter().filter(|s| o.contains_key(s.0));
    let (Some((kind, keys)), None) = (kinds.next(), kinds.next()) else { return Some(none) };
    let good = |v: &str| {
        let colour = |c: &str| c.len() == 7 && c.starts_with('#') && c[1..].bytes().all(|b| b.is_ascii_hexdigit());
        looks(v) || colour(v) || v.rsplit_once(' ').is_some_and(|(m, c)| looks(m) && colour(c))
    };
    let far = |v: &Value, n: usize| nums(v, n, -100., 100.);
    o.iter().find_map(|(k, v)| {
        let right = match &**k {
            "box" | "ball" => nums(v, 3, 0., 100.),
            "lathe" => list(v, 2, |q| far(q, 2) && num(&q[0], 0., 100.)),
            "bar" => list(v, 2, |q| far(q, 3)),
            "plate" => list(v, 3, |q| far(q, 2)),
            "cloth" => list(v, 2, |r| list(r, 2, |q| far(q, 3)) && r.as_array().map(Vec::len) == v[0].as_array().map(Vec::len)),
            k if !keys.contains(&k) && !COMMON.contains(&k) => return Some("holds something that its shape does not take"),
            "top" => nums(v, 2, 0., 100.),
            "sides" => v.as_u64().is_some_and(|n| (if *kind == "bar" { 2 } else { 3 }..=24).contains(&n)),
            "r" => num(v, 0.001, 100.) || nums(v, o[*kind].as_array().map_or(0, Vec::len), 0., 100.),
            "thick" => num(v, 0.001, 100.),
            "look" => v.as_str().is_some_and(good),
            "at" => far(v, 3),
            "turn" => nums(v, 3, -360., 360.),
            "repeat" => copies(v).is_some(),
            "mirror" => matches!(v.as_str(), Some("x" | "y" | "xy")),
            "above" => v == false,
            _ => v.is_boolean(), // smooth
        };
        (!right).then(|| match &**k {
            "sides" => "sides is 3 to 24; 2 for a bar that is flat",
            "look" => "look is a material, a colour as #c04040, or both",
            "at" | "turn" => "at is [x, y, z]; turn is [around x, around y, around z] in degrees",
            "repeat" => "repeat is {n, step, turn, about, size}, a list of them, or {places}: 300 copies at most",
            _ => "a shape or a size of it is not told right",
        })
    })
}

/// One model made: what it is, and what is told of it.
struct Made {
    name: String,
    model: Value,
    told: Value,
    look: String, // what it is of as a whole
    users: Vec<String>, // identifiers of the things drawn with it
    of: Arc<Model>,
}

fn capital(name: &str) -> String {
    let name = name.replace('_', " ").to_lowercase();
    let mut all = name.chars();
    all.next().map_or_else(String::new, |c| c.to_uppercase().chain(all).collect())
}

/// A model as it becomes. `own`: those of the plan, with the ones made before it in the same call.
fn one(q: &One, v: &Version, own: &dyn Fn(&str) -> Option<Value>, stuffs: &Known) -> Result<Made, String> {
    let name = q.name.trim();
    if !name.chars().next().is_some_and(|c| c.is_alphabetic() || c == '_') || !name.chars().all(|c| c.is_alphanumeric() || c == '_') {
        return Err("a model is called with letters, digits and _".into());
    }
    let from = q.like.as_deref().unwrap_or(name);
    let was = own(from);
    if was.is_none() && (q.like.is_some() || TOOL.contains(&name)) {
        return Err(format!("no model of this plan is called {from}"));
    }
    let was = was.as_ref().and_then(Value::as_object);
    let mut parts = match (&q.parts, was) {
        (Some(p), _) => p.clone(),
        (None, Some(w)) => w["parts"].as_array().cloned().unwrap_or_default(),
        (None, None) => return Err("a new model needs its parts, or `like`, a model to start from".into()),
    };
    if let Some(n) = q.change.iter().map(|c| c.part).chain(q.drop.iter().copied()).find(|n| !(1..=parts.len()).contains(n)) {
        return Err(format!("no part {n}: it has {}", parts.len()));
    }
    for c in &q.change {
        let Some(p) = parts[c.part - 1].as_object_mut() else { continue };
        // another shape takes the place of the one it was
        if let Some(kind) = SHAPES.iter().map(|s| s.0).find(|k| c.to.contains_key(*k)) && !p.contains_key(kind) {
            p.retain(|k, _| COMMON.contains(&&**k));
        }
        p.extend(c.to.clone());
        p.retain(|_, v| !v.is_null());
    }
    let mut at = 0;
    parts.retain(|_| { at += 1; !q.drop.contains(&at) });
    parts.extend(q.add.iter().cloned());
    for p in parts.iter_mut().filter_map(Value::as_object_mut) { // true and false come as text from some programs
        for k in ["smooth", "above"] {
            if let Some(b) = p.get_mut(k) && let Some(is) = b.as_str().and_then(|s| s.parse::<bool>().ok()) {
                *b = json!(is);
            }
        }
    }
    let mut m = Map::from_iter(["en", "fr"].map(|k| (k.to_string(), json!(capital(name)))));
    m.extend(was.into_iter().flatten().filter(|(k, _)| *k != "size" && (q.like.is_none() || *k == "look")).map(|(k, v)| (k.clone(), v.clone())));
    m.extend([("en", &q.en), ("fr", &q.fr), ("about", &q.about), ("look", &q.look)].into_iter().filter_map(|(k, v)| Some((k.to_string(), json!(v.as_ref()?)))));
    let made = |l: &str| l != "invisible" && LOOKS.contains(&l) || PARTS.contains(&l);
    if m.get("look").is_some_and(|l| !l.as_str().is_some_and(made)) {
        return Err("look says what the model is of as a whole, for the flat plan: one of those of the tool. A material of this plan goes on its parts".into());
    }
    if !(1..=LONGEST).contains(&parts.len()) {
        return Err(format!("parts is a list of 1 to {LONGEST} shapes"));
    }
    if let Some((i, why)) = parts.iter().enumerate().find_map(|(i, p)| Some((i, wrong(p, &|l| made(l) || stuffs.contains_key(l))?))) {
        return Err(format!("part {}: {why}", i + 1));
    }
    let many = parts.len();
    let left = parts.iter().any(|p| p.get("above").is_none());
    m.insert("parts".into(), json!(parts));
    let model = Value::Object(m);
    let of = Arc::new(Model::deserialize(&model).map_err(|e| e.to_string())?);
    let triangles: usize = of.parts.iter().map(|p| p.triangles()).sum(); // before anything is repeated
    if triangles > MOST {
        return Err(format!("{triangles} triangles, {MOST} at most: fewer sides, places or repeats"));
    }
    let (lo, hi) = ends(&of.built("wood").corners).ok_or("it has no length, no width or no height")?;
    if (0..3).any(|k| hi[k] - lo[k] < 0.001) {
        return Err("it has no length, no width or no height".into());
    }
    if !left {
        return Err("nothing is left to see from above".into());
    }
    let users: Vec<_> = v.all("", "element").iter().filter(|r| r.body["thing"] == name).collect();
    let mut told = json!({"model": name, "usual_size_m": crate::draw::usual(&of), "parts": many, "triangles": triangles, "of": MOST});
    if !users.is_empty() {
        told["drawn_with_it"] = json!(users.iter().map(|r| &r.body["name"]).collect::<Vec<_>>());
    }
    Ok(Made { name: name.into(), look: model["look"].as_str().unwrap_or("wood").into(), users: users.iter().map(|r| r.id.clone()).collect(), model, told, of })
}

/// A camera around these places, from `turn` degrees on and `tilt` above, and the part of its picture that holds them.
fn around(places: &[[f64; 3]], turn: f64, tilt: f64) -> Option<(Camera, Frame)> {
    const AWAY: f64 = 8.; // times their size: from there it is hardly wider in front
    let (lo, hi) = ends(places)?;
    let c = [0, 1, 2].map(|k| (lo[k] + hi[k]) / 2.);
    let far = AWAY * places.iter().map(|p| (0..3).map(|k| (p[k] - c[k]).powi(2)).sum::<f64>().sqrt()).fold(0.01, f64::max);
    let ((s, k), (up, flat)) = (turn.to_radians().sin_cos(), tilt.to_radians().sin_cos());
    let size = ACROSS as f64;
    let eye = Camera::from(&Pose { x: c[0] + far * s * flat, y: c[1] + far * k * flat, height_m: c[2] + far * up, yaw_deg: -turn, pitch_deg: tilt, roll_deg: 0., focal_px: AWAY / 2. * size, distortion: 0., image: [size, size], centre: None, lens: None });
    let spots: Vec<_> = places.iter().filter_map(|p| eye.project(*p)).map(|[u, v]| [u, v, 0.]).collect();
    let (lo, hi) = ends(&spots)?;
    let wide = (hi[0] - lo[0]).max(hi[1] - lo[1]) / 0.86;
    Some((eye, Frame { left: (lo[0] + hi[0] - wide) / 2., top: (lo[1] + hi[1] - wide) / 2., wide, high: wide }))
}

/// A model from four sides, on a plan of its own just larger than it, at its usual size, its front down the plan.
fn sides(made: &Made, stuffs: &Known) -> Result<Vec<u8>, String> {
    let [l, w, high] = crate::draw::usual(&made.of);
    let across = 1.3 * l.max(w);
    let e = json!({"id": "t", "name": made.name, "does": "closed", "look": made.look, "thing": made.name, "height_m": high, "front_deg": 90,
        "shape": {"form": "rectangle", "x": across / 2., "y": across / 2., "length_m": l, "width_m": w, "angle_deg": 0}});
    let e = Arc::new(Deserialize::deserialize(&e).map_err(|e: serde_json::Error| e.to_string())?);
    let site = Site { name: None, extent: Extent { width_m: across, height_m: across }, settings: Default::default(), elements: vec![e], things: HashMap::from([(made.name.clone(), made.of.clone())]), materials: stuffs.clone() };
    let s = Scene::new(Arc::new(Plan { site, photos: vec![], marks: Marks::default(), heights: vec![], survey: None }), "");
    let (places, ready): (Vec<_>, Vec<_>) = s.standing(None).into_iter().map(|t| (s.dressed(t).corners, Arc::new(Ready::new(&s.drawn(t))))).unzip();
    let places = places.concat();
    let mut sheet = Image::new(SIDES.len() * ACROSS, ACROSS + TITLE);
    sheet.pixels.fill(255);
    for (i, (from, turn, tilt)) in SIDES.into_iter().enumerate() {
        let (eye, part) = around(&places, turn, tilt).ok_or("nothing of it stands")?;
        let p = seen(&ready, &eye, part, ACROSS, &HashSet::new(), None);
        sheet.paste(&Image { wide: p.wide, high: p.high, pixels: p.pixels }, i * ACROSS, TITLE);
        sheet.write(&format!("{}: {from}", made.name).chars().rev().take(ACROSS / 16).collect::<Vec<_>>().into_iter().rev().collect::<String>(), i * ACROSS + 4, 3);
    }
    sheet.jpeg()
}

/// The part of a photo to compare a model with, with a ruler in its pixels.
fn part_of(place: &Place, v: &Version, s: &Scene, q: &One) -> Result<Option<Vec<u8>>, String> {
    let Some(name) = &q.photo else {
        return if q.centre.is_some() || q.wide.is_some() { Err("centre and wide are of a photo: give photo too".into()) } else { Ok(None) };
    };
    let c = photo(s, name)?;
    let im = place.image(v, &c.id)?;
    let size = [im.wide as f64, im.high as f64];
    let at = q.centre.unwrap_or(size.map(|v| v / 2.));
    if (0..2).any(|k| !(0. ..=size[k]).contains(&at[k])) {
        return Err(format!("centre is not in {}, {} x {} pixels", c.name, im.wide, im.high));
    }
    let f = look::framed(size, at, q.wide.unwrap_or(size[0]));
    let mut out = im.part([f.left, f.top, f.wide, f.high], CLOSE, (CLOSE as f64 * f.high / f.wide).round() as usize);
    out.ruler([f.left, f.top], CLOSE as f64 / f.wide);
    out.jpeg().map(Some)
}

pub fn make(place: &Place, q: Asked) -> Answer {
    let first = One::deserialize(Value::Object(q.first)).map_err(|e| format!("{e}; nothing was kept"))?;
    let several = !q.more.is_empty();
    let all: Vec<One> = std::iter::once(first).chain(q.more).collect();
    let b = place.built(&q.who, "")?;
    // first: with a wrong photo or place, nothing is kept
    let photos = all.iter().map(|q| part_of(place, &b.version, &b.scene, q)).collect::<Result<Vec<_>, _>>()?;
    let branch = place.branch(&q.who);
    if branch == crate::store::MAIN {
        place.begins(&q.who, "make_model")?;
    }
    let what = format!("make_model {}", some(all.iter().map(|q| q.name.trim())));
    enum No {
        Refused(Refused),
        Said(String),
    }
    impl From<Refused> for No {
        fn from(r: Refused) -> Self {
            No::Refused(r)
        }
    }
    let done = place.store.change(&branch, &q.who, &what, |v| {
        let stuffs = v.all("", "material").iter().map(|r| Ok((r.id.clone(), r.read()?))).collect::<Result<Known, String>>().map_err(No::Said)?;
        let mut made: Vec<Made> = vec![];
        for q in &all {
            let own = |n: &str| made.iter().rev().find(|m| m.name == n).map(|m| m.model.clone()).or_else(|| v.get(&Key::new("", "model", n)).map(|r| r.body.clone()));
            let m = one(q, v, &own, &stuffs).map_err(|e| No::Said(format!("{}: {e}; nothing was kept", q.name)))?;
            made.push(m);
        }
        let mut edits: Vec<Edit> = vec![];
        for m in &made {
            let k = Key::new("", "model", &m.name);
            edits.retain(|e| e.0 != k);
            let at = v.get(&k).map_or_else(|| v.last("", "model") + edits.len() as f64, |r| r.place);
            edits.push((k, Some((at, m.model.clone()))));
        }
        let had = v.all("", "model").len();
        let most = v.get(&Key::new("", "head", "")).and_then(|h| h.body["settings"]["models_most"].as_u64()).unwrap_or(MODELS);
        let new = edits.iter().filter(|e| v.get(&e.0).is_none()).count();
        if new > 0 && (had + new) as u64 > most {
            return Err(No::Said(format!("this plan has {had} models of its own already, and its setting models_most is {most}: remove one first")));
        }
        if branch == crate::store::MAIN && let Some(zone) = place.store.now(&branch).and_then(|v| crate::zones::Held::of(&v, &q.who)) {
            let far = zone.outside(v, &edits);
            if !far.is_empty() {
                return Err(No::Said(format!("outside the zone of {}: {}. Nothing was kept", q.who, some(far))));
            }
        }
        Ok((edits, (made, stuffs)))
    });
    let (v, (made, stuffs)) = done.map_err(|e| match e {
        No::Refused(e) => said(&e),
        No::Said(e) => e,
    })?;
    place.tell(json!({"changed": v.n, "trial": branch, "who": q.who, "what": what}));
    let sheets = made.par_iter().map(|m| sides(m, &stuffs)).collect::<Vec<_>>();
    let then = "compare with the photo, then make_model again with change, add or drop; once it looks like it, draw with";
    let mut o = if several { json!({"models": made.iter().map(|m| &m.told).collect::<Vec<_>>(), "then": format!("{then} their names as thing")}) } else {
        let mut o = made[0].told.clone();
        o["then"] = json!(format!("{then} thing {}", made[0].name));
        o
    };
    o["undo"] = json!(back(v.n));
    // what takes the colour of a thing, in a model of several materials
    let mut coloured = Map::new();
    for (m, id) in made.iter().flat_map(|m| m.users.iter().take(SHOWN).map(move |u| (m, u))) {
        let Some(e) = v.get(&Key::new("", "element", id)).map(|r| &r.body).filter(|e| e["colour"].is_string()) else { continue };
        let look = e["look"].as_str().unwrap_or("wood");
        if let Some(to) = given(&b.scene.stuffs, &m.of.built(look), look) {
            coloured.insert(e["name"].as_str().unwrap_or("").into(), to);
        }
    }
    if !coloured.is_empty() {
        o["colour"] = Value::Object(coloured);
    }
    let mut out = vec![Told::Json(o)];
    for (sheet, photo) in sheets.into_iter().zip(photos) {
        // never refused from here on: who asked would make it twice
        out.push(sheet.map_or_else(|e| Told::Json(json!({"pictures": format!("what you gave is kept, only its picture failed: {e}")})), Told::Picture));
        out.extend(photo.map(Told::Picture));
    }
    drop(b);
    let users: Vec<String> = made.into_iter().flat_map(|m| m.users.into_iter().take(SHOWN)).take(SHOWN).collect();
    match q.beside {
        Some(view) => match look::after(place, &q.who, "", vec![], Some(view)) {
            Ok(more) => out.extend(more),
            Err(e) => out.push(Told::Json(json!({"beside": format!("what you gave is kept, only this view failed: {e}")}))),
        },
        // the things drawn with it, each in the photo that shows it best
        None if !users.is_empty() => out.extend(look::look(place, look::Asked { who: q.who, things: users, most: Some(1), ..look::Asked::default() }).unwrap_or_default()),
        None => {}
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_part_is_taken_only_when_it_is_right() {
        let looks = |l: &str| l == "wood";
        let right = |p: Value| wrong(&p, &looks).is_none();
        for p in [json!({"box": [1, 1, 0], "top": [0, 0]}), json!({"bar": [[0, 0, 0], [0, 0, 1]], "r": [0.1, 0], "sides": 2}), json!({"ball": [1, 1, 1], "look": "wood #a0B0c0", "smooth": true, "above": false, "mirror": "xy"}),
            json!({"plate": [[0, 0], [1, 0], [1, 1]], "look": "#a0b0c0", "repeat": [{"n": 30, "step": [1, 0, 0]}, {"n": 10}]}), json!({"cloth": [[[0, 0, 0], [1, 0, 0]], [[0, 1, 0], [1, 1, 0]]], "repeat": {"places": [[0, 0, 0], [1, 1, 1, 90, 2]]}})] {
            assert!(right(p.clone()), "{p}");
        }
        for p in [json!(3), json!({}), json!({"box": [1, 1, 1], "ball": [1, 1, 1]}), json!({"box": [1, 1, -1]}), json!({"box": [1, 1, 1], "sides": 8}), json!({"box": [1, 1, 1], "top": null}), json!({"box": [1, 1, 1], "look": "wool"}), json!({"box": [1, 1, 1], "look": "é#a0b0c"}),
            json!({"ball": [1, 1, 1], "sides": 2}), json!({"ball": [1, 1, 1], "above": true}), json!({"ball": [1, 1, 1], "smooth": "yes"}), json!({"bar": [[0, 0, 0], [0, 0, 1]], "r": [0.1]}), json!({"cloth": [[[0, 0, 0], [1, 0, 0]], [[0, 1, 0]]]}), json!({"lathe": [[-1, 0], [1, 1]]}),
            json!({"box": [1, 1, 1], "repeat": [{"n": 30}, {"n": 11}]}), json!({"box": [1, 1, 1], "repeat": {"n": 0}}), json!({"box": [1, 1, 1], "repeat": [{"places": [[0, 0, 0]]}, {"n": 2}]}), json!({"box": [1, 1, 1], "repeat": {"places": []}}), json!({"box": [1, 1, 1], "repeat": {"places": [[0, 0, 0, 0, 9]]}})] {
            assert!(!right(p.clone()), "{p}");
        }
        assert_eq!(capital("old_FROG"), "Old frog");
    }
}
