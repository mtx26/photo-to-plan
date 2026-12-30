//! `draw`: things put on the plan, or changed there. Only what is told of a thing drawn already changes.
use crate::{problems, built::Built, files::height_of, look::{self, View}, models::{Model, Seat, frame}, place::{Answer, Place, Spot, Told, back, element, metres, nearest, said, some}, plane::{Point, area, dist, onto, round, sides}, scene::Scene, site::{Does, Element}, store::{Edit, Key, MAIN, Refused, Version}};
use serde::Deserialize;
use serde_json::{Map, Value, json};
use std::collections::{HashMap, HashSet};

pub const LOOKS: [&str; 21] = ["building", "wood", "mesh", "leaves", "grass", "gravel", "gravel_dark", "paving", "water", "earth", "asphalt", "concrete", "setts", "stone", "steps", "logs", "crops", "metal", "glass", "tarp", "invisible"];
const TALLEST: f64 = 50.; // metres
const SQUARE: f64 = 0.05; // metres: four corners this close to a rectangle are one

const PROBLEMS: usize = 12; // told of one call

#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Note {
    pub is: String,
    pub why: Option<String>,
}

#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Drawn {
    pub name: String,
    pub rename: Option<String>,
    pub does: Option<Does>,
    pub look: Option<String>,
    pub colour: Option<String>,
    pub material: Option<String>,
    pub thing: Option<String>,
    pub front_deg: Option<f64>,
    #[serde(default)]
    pub points: Vec<Spot>,
    pub middle: Option<Spot>,
    pub size_m: Option<[f64; 2]>,
    pub tall_m: Option<f64>,
    pub note: Option<Note>,
}

#[derive(Debug, Deserialize)]
#[serde(untagged)]
pub enum After {
    Best(bool),
    View(View),
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Asked {
    #[serde(default)]
    pub who: String,
    #[serde(default)]
    pub plan: String,
    pub things: Vec<Drawn>,
    pub beside: Option<After>,
}

/// The rectangle whose corners, in turn, are these four points; none when they make another form.
fn squared(p: &[Point]) -> Option<Value> {
    let &[a, b, c, d] = p else { return None };
    let [x, y] = [0, 1].map(|k| (a[k] + b[k] + c[k] + d[k]) / 4.);
    let u = [0, 1].map(|k| (b[k] - a[k] + c[k] - d[k]) / 2.);
    let v = [0, 1].map(|k| (c[k] - b[k] + d[k] - a[k]) / 2.);
    let (long, wide, (s, t)) = (u[0].hypot(u[1]), v[0].hypot(v[1]), u[1].atan2(u[0]).sin_cos());
    let side = if u[0] * v[1] - u[1] * v[0] > 0. { 1. } else { -1. };
    let there = [(-1., -1.), (1., -1.), (1., 1.), (-1., 1.)].map(|(i, j)| [x + i * long / 2. * t - j * side * wide / 2. * s, y + i * long / 2. * s + j * side * wide / 2. * t]);
    let off = there.iter().zip(p).map(|(a, b)| dist(*a, *b)).fold(0., f64::max);
    (long.min(wide) > 0. && off < SQUARE).then(|| json!({"form": "rectangle", "x": round(x, 3), "y": round(y, 3), "length_m": round(long, 3), "width_m": round(wide, 3), "angle_deg": round(u[1].atan2(u[0]).to_degrees(), 2)}))
}

/// The edge of an outline from a place to another, the shorter way round: both are brought onto it, its corners between them are kept.
fn between(ring: &[Point], a: Point, b: Point) -> Vec<Point> {
    let mut at = vec![0.];
    for (p, q) in sides(ring) {
        at.push(at.last().unwrap() + dist(p, q));
    }
    let whole = at[ring.len()];
    let on = |p: Point| {
        let (i, q) = sides(ring).enumerate().map(|(i, (u, v))| (i, onto(p, u, v))).min_by(|m, n| dist(m.1, p).total_cmp(&dist(n.1, p))).unwrap();
        (q, at[i] + dist(ring[i], q))
    };
    let ((a, i), (b, j)) = (on(a), on(b));
    let there = (j - i).rem_euclid(whole);
    let (way, far) = if there <= whole / 2. { (1., there) } else { (-1., whole - there) };
    let mut mid: Vec<(f64, Point)> = ring.iter().zip(&at).map(|(p, s)| ((way * (s - i)).rem_euclid(whole), *p)).filter(|m| 0. < m.0 && m.0 < far).collect();
    mid.sort_by(|a, b| a.0.total_cmp(&b.0));
    let mut out = vec![a];
    for p in mid.into_iter().map(|m| m.1).chain([b]) {
        if dist(p, out[out.len() - 1]) > 0.005 {
            out.push(p);
        }
    }
    out
}

/// The angle at each corner of an outline, inside it: read as it is, nothing is set right.
fn angles(ring: &[Point]) -> Vec<f64> {
    let way = |a: Point, b: Point| (b[1] - a[1]).atan2(b[0] - a[0]).to_degrees();
    let (turn, n) = (area(ring).signum(), ring.len());
    (0..n).map(|i| { let (a, b, c) = (ring[(i + n - 1) % n], ring[i], ring[(i + 1) % n]); ((way(b, a) - way(b, c)) * turn).rem_euclid(360.) }).collect()
}

/// The length, the width and the height a model was made in.
pub fn usual(m: &Model) -> [f64; 3] {
    if let Some(s) = m.size {
        return s;
    }
    let faces = m.built("wood");
    let all: Vec<_> = faces.iter().flat_map(|f| f.1).collect();
    [0, 1, 2].map(|k| {
        let (a, b) = all.iter().fold((f64::INFINITY, f64::NEG_INFINITY), |(a, b), p| (a.min(p[k]), b.max(p[k])));
        round(b - a, 2).max(0.01)
    })
}

/// The points of a thing, with the corners of the edges it follows, and how sure each is.
fn edged(s: &Scene, ring_of: &dyn Fn(&str) -> Result<Vec<Point>, String>, all: &[Spot]) -> Result<Vec<(Point, Option<f64>)>, String> {
    let at = all.iter().map(|p| if p.along.is_some() { Ok(None) } else { p.at(s).map(Some) }).collect::<Result<Vec<_>, _>>()?;
    let n = all.len();
    let mut out = vec![];
    for (i, p) in at.iter().enumerate() {
        let follows = |k: usize| all[k % n].along.is_some();
        if let Some(name) = &all[i].along {
            let (Some(a), Some(b), true) = (at[(i + n - 1) % n], at[(i + 1) % n], n > 2) else {
                return Err("along goes between two points, where the edge is left and where it is met again".into());
            };
            out.extend(between(&ring_of(name)?, a.0, b.0).into_iter().map(|p| (p, None)));
        } else if !follows(i + n - 1) && !follows(i + 1) {
            out.push(p.unwrap()); // the two points beside an edge are those brought onto it
        }
    }
    Ok(out)
}

fn colour(v: &str) -> Result<(), String> {
    if v.len() == 7 && v.starts_with('#') && v[1..].bytes().all(|b| b.is_ascii_hexdigit()) { Ok(()) } else { Err(format!("{v} is not a colour as #2f3b2c")) }
}

/// The outline of a thing told by its middle: of the size told, of the one it had, or of that of its model.
fn sized(s: &Scene, t: &Drawn, old: Option<&Element>, does: Does, at: Point) -> Result<Value, String> {
    let model = |n: Option<&String>| n.and_then(|n| s.plan.site.things.get(n));
    if let (Some(o), None, None, None) = (old, t.size_m, t.front_deg, &t.thing) {
        let mut shape = serde_json::to_value(&o.shape).unwrap();
        let ring = o.shape.outline();
        if let Some(points) = shape.get_mut("points") {
            let c = frame(&o.shape, &ring, true, None).0;
            *points = ring.iter().map(|p| json!([round(p[0] + at[0] - c[0], 3), round(p[1] + at[1] - c[1], 3)])).collect();
        } else {
            (shape["x"], shape["y"]) = (json!(round(at[0], 3)), json!(round(at[1], 3)));
        }
        return Ok(shape);
    }
    let own = model(t.thing.as_ref()).or_else(|| model(old.and_then(|o| o.thing.as_ref())));
    let mut turned = 0.;
    let mut had = None;
    if let (Some(o), None) = (old, &t.thing) {
        let long = own.is_none_or(|m| { let u = usual(m); u[0] >= u[1] });
        let front = if does == Does::Ground { None } else { o.front_deg }; // that of a ground is of its paving, not of its outline
        let (_, deg, l, w) = frame(&o.shape, &o.shape.outline(), long, front);
        turned = front.map_or(deg, |f| f - 90.);
        had = Some([l, w]);
    }
    if let Some(f) = t.front_deg {
        turned = f - 90.;
    }
    let size = t.size_m.or(had).or_else(|| own.map(|m| { let u = usual(m); [u[0], u[1]] })).ok_or("with middle, say its size too (size_m), or a thing that has a model")?;
    if !size.iter().all(|v| *v > 0. && *v < 1000.) {
        return Err("size_m is in metres, above 0".into());
    }
    let form = if t.thing.is_none() && old.is_some_and(|o| matches!(o.shape, crate::plane::Shape::Ellipse(_))) { "ellipse" } else { "rectangle" };
    Ok(json!({"form": form, "x": round(at[0], 3), "y": round(at[1], 3), "length_m": round(size[0], 3), "width_m": round(size[1], 3), "angle_deg": round(turned.rem_euclid(360.), 1)}))
}

/// What is over a thing goes with it: the crown of a tree with its trunk, a roof with its walls.
fn carried(body: &mut Map<String, Value>, by: Point) {
    let go = |shape: &mut Value| {
        if let Some(points) = shape.get_mut("points").and_then(Value::as_array_mut) {
            for p in points {
                for k in 0..2 {
                    p[k] = json!(round(p[k].as_f64().unwrap_or(0.) + by[k], 3));
                }
            }
        } else {
            for (k, n) in ["x", "y"].iter().enumerate() {
                if let Some(v) = shape.get(n).and_then(Value::as_f64) {
                    shape[*n] = json!(round(v + by[k], 3));
                }
            }
        }
    };
    if let Some(crown) = body.get_mut("crown") {
        go(crown);
    }
    if let Some(over) = body.get_mut("roof").and_then(|r| r.get_mut("over")) {
        go(over);
    }
}

struct Work<'a> {
    tag: &'a str, // before the identifiers given in a trial: the plan goes on giving its own
    s: &'a Scene,
    v: &'a Version,
    season: &'a str,
    bodies: HashMap<String, (f64, Value)>, // the things changed in this call, as they are now
    ids: HashSet<String>,
    last: f64,
}

impl Work<'_> {
    /// A thing as it is now, drawn by this call or before.
    fn had(&self, name: &str) -> Result<Option<(String, f64, Value)>, String> {
        let is = |k: &str| k.trim().to_lowercase() == name.trim().to_lowercase();
        if let Some((id, (place, body))) = self.bodies.iter().find(|(id, (_, b))| *id == name || b["name"].as_str().is_some_and(is)) {
            return Ok(Some((id.clone(), *place, body.clone())));
        }
        let all = self.v.all(self.season, "element");
        let found: Vec<_> = all.iter().filter(|r| r.id == name).collect();
        let found = if found.is_empty() { all.iter().filter(|r| r.body["name"].as_str().is_some_and(is) && !self.bodies.contains_key(&r.id)).collect() } else { found };
        match found[..] {
            [] => Ok(None),
            [r] => Ok(Some((r.id.clone(), r.place, r.body.clone()))),
            _ => Err(format!("{} things drawn are named {name}: give the identifier of the one you mean ({}), or a new name for another thing", found.len(), found.iter().map(|r| &*r.id).collect::<Vec<_>>().join(", "))),
        }
    }

    fn one(&mut self, t: &Drawn) -> Result<(Value, Vec<Edit>), String> {
        if t.name.trim().is_empty() {
            return Err("a thing needs a name".into());
        }
        let had = self.had(&t.name)?;
        let old: Option<Element> = had.as_ref().map(|h| serde_json::from_value(h.2.clone())).transpose().map_err(|e| e.to_string())?;
        let ring_of = |n: &str| -> Result<Vec<Point>, String> {
            let shape = match self.had(n)? {
                Some(h) => serde_json::from_value(h.2["shape"].clone()).map_err(|e| e.to_string())?,
                None => element(self.s, n)?.shape.clone(),
            };
            Ok(crate::plane::Shape::outline(&shape))
        };
        let points = edged(self.s, &ring_of, &t.points)?;
        let is_new = || {
            let names = self.s.plan.site.elements.iter().map(|e| &*e.name);
            format!("it is not drawn yet: say what it does, and its points; or is it another name? {}", nearest(&t.name, names))
        };
        let does = t.does.or(old.as_ref().map(|o| o.does)).or(t.thing.as_ref().map(|_| Does::Closed)).ok_or_else(is_new)?;
        let said_does = serde_json::to_value(does).unwrap();
        let (id, place, mut body) = match &had {
            Some((id, place, body)) => (id.clone(), *place, body.as_object().cloned().unwrap_or_default()),
            None => {
                let kind = said_does.as_str().unwrap().replace('_', "-");
                let id = (1..).map(|n| format!("{}{kind}-{n}", self.tag)).find(|i| !self.ids.contains(i)).unwrap();
                (id, self.last, Map::from_iter([("name".into(), json!(t.name.trim()))]))
            }
        };
        body.insert("id".into(), json!(id));
        body.insert("does".into(), said_does);
        if let Some(n) = &t.rename {
            if old.is_none() || n.trim().is_empty() {
                return Err("rename is the new name of a thing drawn already".into());
            }
            body.insert("name".into(), json!(n.trim()));
        }
        // where it is
        let least = if does == Does::Line { 2 } else { 3 };
        let shape = if let Some(m) = &t.middle {
            if !points.is_empty() || does == Does::Line {
                return Err("middle goes without points, and not for a line".into());
            }
            Some(sized(self.s, t, old.as_ref(), does, m.at(self.s)?.0)?)
        } else if points.is_empty() && old.is_some() {
            match (t.size_m, &old) {
                (Some(_), Some(o)) => Some(sized(self.s, t, Some(o), does, frame(&o.shape, &o.shape.outline(), true, None).0)?),
                _ => None,
            }
        } else if points.len() < least {
            return Err(format!("{least} points or more are needed, not {}", points.len()));
        } else {
            let ring: Vec<Point> = points.iter().map(|p| p.0).collect();
            let was_square = old.as_ref().is_some_and(|o| matches!(o.shape, crate::plane::Shape::Rectangle(_)));
            Some(squared(&ring).filter(|_| was_square).unwrap_or_else(|| json!({"form": "points", "points": ring.iter().map(|p| [round(p[0], 3), round(p[1], 3)]).collect::<Vec<_>>()})))
        };
        if let Some(shape) = shape {
            let now: crate::plane::Shape = serde_json::from_value(shape.clone()).map_err(|e| e.to_string())?;
            let ring = now.outline();
            if !ring.iter().flatten().all(|v| v.is_finite() && v.abs() < 1e5) {
                return Err("a point is far out of the plan".into());
            }
            if does != Does::Line && area(&ring).abs() < 1e-4 {
                return Err("these points hold no area".into());
            }
            if let Some(o) = &old {
                let middle = |s: &crate::plane::Shape| match s {
                    crate::plane::Shape::Points { points } => crate::plane::mean(points),
                    crate::plane::Shape::Rectangle(s) | crate::plane::Shape::Ellipse(s) => [s.x, s.y],
                };
                let (a, b) = (middle(&o.shape), middle(&now));
                carried(&mut body, [b[0] - a[0], b[1] - a[1]]);
            }
            body.insert("shape".into(), shape);
        }
        self.made_of(t, does, &mut body)?;
        if let Some(n) = &t.note {
            match &*n.is {
                "none" => { body.remove("note"); }
                "supposed" | "again" if !(1..=200).contains(&n.why.as_deref().unwrap_or("").trim().chars().count()) => return Err(format!("note says what it is ({}) and why, in 200 letters at most", n.is)),
                "supposed" | "again" => { body.insert("note".into(), json!({"is": n.is, "why": n.why.as_deref().unwrap_or("").trim()})); }
                _ => return Err("note is supposed, again or none".into()),
            }
        }
        // what only goes with what it was
        let look = body["look"].as_str().unwrap_or("");
        for (k, fits, on) in [("crown", look == "leaves" && matches!(does, Does::Closed | Does::GoAround), "leaves nobody crosses or to go around"), ("roof", does == Does::Enclosed, "an enclosed space"), ("home", does == Does::Enclosed, "an enclosed space"), ("pieces", matches!(look, "setts" | "paving"), "setts or paving")] {
            if !fits && body.contains_key(k) {
                return Err(format!("{k} goes on {on}"));
            }
        }
        let body = Value::Object(body);
        let now: Element = serde_json::from_value(body.clone()).map_err(|e| e.to_string())?;
        let mut edits = vec![(Key::new(self.season, "element", &id), Some((place, body.clone())))];
        let model = now.thing.as_ref().and_then(|n| self.s.plan.site.things.get(n));
        let tall = t.tall_m.or_else(|| model.filter(|_| old.is_none() && t.size_m.is_none() && t.middle.is_some()).map(|m| usual(m)[2]));
        if let Some(tall) = tall {
            edits.push(self.stands(&id, does, tall)?);
        }
        if had.is_none() {
            self.last += 1.;
            self.ids.insert(id.clone());
        }
        let name = now.name.clone();
        self.bodies.insert(id, (place, body));
        let mut told = json!({"drawn": name, "points": points.iter().map(|(p, m)| json!({"plan": [metres(p[0]), metres(p[1])], "margin_m": m.map(metres)})).collect::<Vec<_>>()});
        if let Some(m) = &t.middle {
            let (p, sure) = m.at(self.s)?;
            told["points"] = json!([{"plan": [metres(p[0]), metres(p[1])], "margin_m": sure.map(metres)}]);
        }
        if let Some(o) = &old {
            if let (crate::plane::Shape::Points { points }, crate::plane::Shape::Rectangle(_)) = (&o.shape, &now.shape) && points.len() != 4 {
                told["outline"] = json!(format!("now a rectangle, instead of its {} points", points.len()));
            }
            if let (Some(c), None) = (&o.colour, &now.colour) && t.colour.as_deref() != Some("none") {
                told["colour_taken_off"] = json!(format!("{c}: it was that of its former material; give colour for the new one"));
            }
        }
        if let Some(n) = &now.thing {
            told["thing"] = json!(n);
        }
        if let (Some(m), Some(_)) = (model, &now.colour) && let Some(o) = crate::drawing::given(&self.s.stuffs, &m.built(&now.look), &now.look) {
            told["colour"] = o;
        }
        let ring = now.shape.outline();
        let placed = t.middle.is_some() || t.size_m.is_some() || !points.is_empty();
        if placed && (4..=8).contains(&ring.len()) && does != Does::Line && !matches!(now.shape, crate::plane::Shape::Ellipse(_)) {
            told["sides_m"] = sides(&ring).map(|(a, b)| metres(dist(a, b))).collect();
            told["angles_deg"] = angles(&ring).into_iter().map(|a| round(a, 1)).collect();
        }
        if (placed || t.thing.is_some() || t.tall_m.is_some()) && let Some(m) = model {
            let made = usual(m);
            let faces = m.built("wood");
            if let Some(seat) = Seat::of(&faces.corners, &now.shape, &ring, now.front_deg) {
                let stands: Vec<f64> = [seat.length, seat.width].into_iter().chain(tall).collect();
                let by: Vec<f64> = stands.iter().zip(made).map(|(v, m)| round(v / m, 2)).collect();
                let (least, most) = by.iter().fold((f64::INFINITY, 0f64), |(a, b), v| (a.min(*v), b.max(*v)));
                if most > 1.15 * least || seat.smaller < 0.95 {
                    let mut o = json!({"made_m": made, "stands_m": stands.into_iter().map(metres).collect::<Vec<_>>(), "times": by});
                    if seat.smaller < 0.95 {
                        o["smaller_to_stay_inside"] = metres(seat.smaller);
                    }
                    o["then"] = json!("right if the real one is so; else give its middle and front_deg instead of points, or its real size_m and tall_m");
                    told["model_not_as_made"] = o;
                }
            }
        }
        Ok((told, edits))
    }

    /// Its look, its model, its colour, its material.
    fn made_of(&self, t: &Drawn, does: Does, body: &mut Map<String, Value>) -> Result<(), String> {
        let site = &self.s.plan.site;
        let told = |v: &Option<String>| v.clone().filter(|v| v != "none");
        if let Some(l) = &t.look
            && !LOOKS.contains(&&**l)
        {
            return Err(format!("no look is called {l}: {}", LOOKS.join(", ")));
        }
        if let Some(n) = told(&t.thing)
            && !site.things.contains_key(&n)
        {
            return Err(format!("no model is called {n}; {}. None that fits: leave thing out, it stays a plain shape", nearest(&n, site.things.keys().map(|k| &**k))));
        }
        let stands = matches!(does, Does::Closed | Does::GoAround);
        if told(&t.thing).is_some() && !stands {
            return Err("a model goes on something closed or to go around".into());
        }
        if t.thing.is_some() || !stands {
            // a thing drawn again as something else keeps no model
            body.remove("thing");
            if told(&t.thing).is_none() && does != Does::Ground {
                body.remove("front_deg");
            }
        }
        if let Some(n) = told(&t.thing) {
            body.insert("thing".into(), json!(n));
        }
        if let Some(f) = t.front_deg {
            body.insert("front_deg".into(), json!(f));
        }
        if t.look.is_some() || t.material.is_some() {
            body.remove("material");
            body.remove("colour"); // another material has its own colour
        }
        if let Some(l) = &t.look {
            if body.get("look") != Some(&json!(l)) {
                body.remove("pieces");
            }
            body.insert("look".into(), json!(l));
        }
        if let Some(m) = told(&t.material) {
            let made = site.materials.get(&m).ok_or_else(|| format!("no material is called {m}; {}", nearest(&m, site.materials.keys().map(|k| &**k))))?;
            body.insert("material".into(), json!(m));
            if t.look.is_none() {
                body.insert("look".into(), json!(made.near));
            }
        }
        match t.colour.as_deref() {
            Some("none") => { body.remove("colour"); }
            Some(c) => {
                colour(c)?;
                body.insert("colour".into(), json!(c));
            }
            None => {}
        }
        body.entry("look").or_insert_with(|| {
            let own = told(&t.thing).and_then(|n| site.things.get(&n)).and_then(|m| m.look.clone()).map(|l| crate::drawing::nearest(&l).to_string()).filter(|l| LOOKS.contains(&&**l));
            json!(own.unwrap_or_else(|| match does {
                Does::Enclosed => "building",
                Does::Line | Does::Covered => "wood",
                Does::Closed => "leaves",
                Does::GoAround => "earth",
                Does::Ground => "grass",
                Does::Movable => "gravel",
            }.into()))
        });
        Ok(())
    }

    /// How tall a thing is, told while drawing it: what else was told of its height stays, its openings too.
    fn stands(&self, id: &str, does: Does, tall: f64) -> Result<Edit, String> {
        if !matches!(does, Does::Enclosed | Does::Closed | Does::GoAround | Does::Movable) {
            return Err("tall_m is of something that stands alone".into());
        }
        if !(tall > 0. && tall <= TALLEST) {
            return Err(format!("tall_m is in metres, above 0 and {TALLEST} at most"));
        }
        let k = Key::new(self.season, "height", &height_of(id, ""));
        let had = self.v.get(&k).or_else(|| self.v.get(&Key::new("", "height", &height_of(id, ""))));
        let mut o = had.map_or_else(|| json!({"id": id}), |r| r.body.clone());
        if matches!(o["form"].as_str(), Some("lean" | "gable" | "hip")) {
            return Err("its top slopes: tell its heights with raise".into());
        }
        let opening = |r: &Value| matches!(r["what"].as_str(), Some("window" | "door" | "gate" | "skylight"));
        let mut reads: Vec<Value> = o["reads"].as_array().into_iter().flatten().filter(|r| opening(r)).cloned().collect();
        reads.push(json!({"what": "top", "metres": round(tall, 3)}));
        o["reads"] = json!(reads);
        let form = o["form"].as_str().unwrap_or("flat").to_string();
        o["form"] = json!(form);
        o.as_object_mut().unwrap().remove("flat");
        if !self.season.is_empty() {
            o["plan"] = json!(self.season);
        }
        Ok((k.clone(), Some((self.v.get(&k).map_or_else(|| self.v.last(self.season, "height"), |r| r.place), o))))
    }
}

pub fn draw(place: &Place, q: Asked) -> Answer {
    if q.things.is_empty() {
        return Err("things: what to draw?".into());
    }
    let branch = place.branch(&q.who);
    let b: std::sync::Arc<Built> = place.built(&q.who, &q.plan)?;
    let zone = place.zone(&q.who, "draw")?;
    let tag = if branch == MAIN { String::new() } else { format!("t{}-", place.store.number(&branch).map_err(|e| said(&e))?) };
    enum No {
        Refused(Refused),
        Said(String),
    }
    impl From<Refused> for No {
        fn from(r: Refused) -> Self {
            No::Refused(r)
        }
    }
    let done = place.store.change(&branch, &q.who, "draw", |v| {
        let mut ids: HashSet<String> = HashSet::new();
        for plan in v.plans().into_iter().chain([""]) {
            for kind in ["element", "opening", "space", "camera"] {
                ids.extend(v.all(plan, kind).iter().map(|r| r.id.clone()));
            }
            // a thing taken off may leave its height: a new one must not get it
            ids.extend(v.all(plan, "height").iter().filter_map(|r| r.body["id"].as_str().map(String::from)));
        }
        // nor what was said of it, nor to whom it was given
        for kind in ["lent", "remarks"] {
            ids.extend(v.all("", kind).iter().map(|r| r.id.clone()));
        }
        // shortcut: marks and the ground are those of the version just read; `adjust` in the same second is not seen by a point told by its mark
        let mut w = Work { tag: &tag, s: &b.scene, v, season: &q.plan, bodies: HashMap::new(), ids, last: v.last(&q.plan, "element") };
        let (mut told, mut refused, mut edits) = (vec![], vec![], HashMap::new());
        for t in &q.things {
            let unsound = |e: &[Edit]| e.iter().filter(|e| e.0.kind == "element").find_map(|e| crate::sound::thing(&e.1.as_ref()?.1));
            match w.one(t).and_then(|(o, e)| unsound(&e).map_or(Ok((o, e)), |why| Err(why.into()))) {
                Ok((_, e)) if zone.as_ref().is_some_and(|z| !z.outside(v, &e).is_empty()) => refused.push(json!({"name": t.name, "why": format!("outside the zone of {}: ask an AI whose zone holds it, or whose thing it is", q.who)})),
                Ok((o, e)) => {
                    told.push(o);
                    edits.extend(e);
                }
                Err(why) => refused.push(json!({"name": t.name, "why": why})),
            }
        }
        if told.is_empty() {
            return Err(No::Said(refused.iter().map(|r| format!("{}: {}", r["name"].as_str().unwrap_or(""), r["why"].as_str().unwrap_or(""))).collect::<Vec<_>>().join("; ") + "; nothing was drawn"));
        }
        Ok((edits.into_iter().collect(), (told, refused, w.bodies.into_keys().collect::<Vec<_>>())))
    });
    let (v, (told, refused, ids)) = done.map_err(|e| match e {
        No::Refused(e) => said(&e),
        No::Said(e) => e,
    })?;
    let what = format!("draw {}", some(told.iter().map(|o| o["drawn"].as_str().unwrap_or(""))));
    place.tell(json!({"changed": v.n, "trial": branch, "plan": q.plan, "who": q.who, "what": what, "things": ids}));
    let things: Result<Vec<std::sync::Arc<Element>>, String> = v.all(&q.plan, "element").iter().map(|r| r.read()).collect();
    let wrong = problems::of(&things.unwrap_or_default(), &b.scene.plan.site.settings, &ids.iter().cloned().collect());
    let mut o = json!({"things": told, "problems": wrong.iter().take(PROBLEMS).collect::<Vec<_>>(), "undo": back(v.n)});
    if wrong.len() > PROBLEMS {
        o["and_more"] = json!(wrong.len() - PROBLEMS);
    }
    let e = &b.scene.plan.site.extent;
    let drawn: Vec<(&String, &Value)> = ids.iter().filter_map(|i| Some((i, &v.get(&Key::new(&q.plan, "element", i))?.body))).collect();
    let clicked: HashSet<&str> = told.iter().filter(|t| t["points"].as_array().is_some_and(|p| !p.is_empty())).filter_map(|t| t["drawn"].as_str()).collect();
    let shapes: Vec<Vec<Point>> = drawn.iter().filter(|d| d.1["name"].as_str().is_some_and(|n| clicked.contains(n))).filter_map(|d| Some(crate::plane::Shape::deserialize(&d.1["shape"]).ok()?.outline())).collect();
    let out = shapes.iter().flatten().filter(|p| !(-0.01..=e.width_m + 0.01).contains(&p[0]) || !(-0.01..=e.height_m + 0.01).contains(&p[1])).count();
    if out > 0 {
        o["outside_the_plan"] = json!(format!("{out} of these points: the plan is {} x {} m. A point clicked close to the horizon is read far too far; if it is right, base with extent makes the plan larger", e.width_m, e.height_m));
    }
    let low: Vec<&str> = drawn.iter().filter(|d| d.1["thing"].is_string() && [&*q.plan, ""].iter().all(|p| v.get(&Key::new(p, "height", &height_of(d.0, ""))).is_none())).filter_map(|d| d.1["name"].as_str()).collect();
    if !low.is_empty() {
        (o["no_height_yet"], o["then"]) = (json!(low), json!("raise tells how tall they are: they stand in 3D from then on"));
    }
    // an object is seen at once: a front turned the wrong way shows only there
    let objects: Vec<String> = drawn.iter().filter(|d| d.1["thing"].is_string()).map(|d| d.0.clone()).collect();
    let turned = q.things.iter().any(|t| t.thing.is_some() || t.front_deg.is_some() || t.middle.is_some() || t.tall_m.is_some());
    let laid = b.scene.plan.photos.iter().any(|c| b.scene.eye(&c.id).is_some());
    let shown = if q.beside.is_none() && turned && laid && low.is_empty() { objects } else { vec![] };
    if q.beside.is_none() && shown.is_empty() && b.scene.plan.photos.iter().any(|c| b.scene.eye(&c.id).is_some()) {
        o["next_time"] = json!("`beside`: true in this same call shows the change beside its photo at once");
    }
    if !refused.is_empty() {
        o["refused"] = json!(refused);
        o["then"] = json!("the rest is done: send again only these, set right");
    }
    let mut out = vec![Told::Json(o)];
    let view = match q.beside {
        None if !shown.is_empty() => {
            // one photo of each: `beside` gives the others
            out.extend(look::look(place, look::Asked { who: q.who, plan: q.plan, things: shown.into_iter().take(4).collect(), most: Some(1), ..look::Asked::default() }).unwrap_or_default());
            return Ok(out);
        }
        None | Some(After::Best(false)) => return Ok(out),
        Some(After::Best(true)) => None,
        Some(After::View(v)) => Some(v),
    };
    match look::after(place, &q.who, &q.plan, ids, view) {
        Ok(more) => out.extend(more),
        Err(e) => out.push(Told::Json(json!({"beside": format!("what you gave is kept, only this view failed: {e}")}))),
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::plane::near;

    #[test]
    fn an_edge_is_followed_the_shorter_way() {
        let ring = [[0., 0.], [4., 0.], [4., 2.], [0., 2.]];
        assert_eq!(between(&ring, [3., -0.1], [4.1, 1.]), [[3., 0.], [4., 0.], [4., 1.]]);
        assert_eq!(between(&ring, [4.1, 1.], [3., -0.1]), [[4., 1.], [4., 0.], [3., 0.]]);
        assert_eq!(between(&ring, [0., 1.], [1., 0.]), [[0., 1.], [0., 0.], [1., 0.]]);
        assert!(near(&ring, [2., 0.]) < 1e-9);
    }

    #[test]
    fn four_corners_are_a_rectangle_when_they_are_one() {
        let r = squared(&[[0., 0.], [3., 0.01], [3., 2.], [0., 2.]]).unwrap();
        assert_eq!((r["length_m"].as_f64(), r["width_m"].as_f64()), (Some(3.), Some(1.995)));
        assert!(squared(&[[0., 0.], [3., 0.], [2., 2.], [0., 2.]]).is_none());
    }
}
