//! Who may change what: each AI has a zone of the plan, or all of it, or only makes objects. A thing may also be given to one AI, wherever it is.
use crate::{plane::{Point, Shape, inside, mean, near_ring}, store::{Edit, Version, Key}};
use serde::Deserialize;
use serde_json::Value;
use std::collections::HashMap;

const EDGE: f64 = 0.05; // metres: closer than this to the edge of a zone is in it
const OVER: f64 = 1.6; // metres, `zone_over_m`: how far a thing that stands may go beyond the edge of the zone that has its middle
const STANDS: [&str; 5] = ["line", "closed", "go_around", "covered", "movable"];

#[derive(Clone, Debug)]
pub enum Zone {
    Whole,
    Within(Vec<Point>),
    /// Makes objects, and draws nothing but what it was given.
    Nowhere,
}
impl Zone {
    fn read(v: &Value) -> Zone {
        match Vec::<Point>::deserialize(v) {
            _ if v.is_null() => Zone::Whole,
            Ok(p) if !p.is_empty() => Zone::Within(p),
            _ => Zone::Nowhere, // what cannot be read gives nothing
        }
    }
}

/// The zone of an AI, and the things given one by one, to it or to another.
pub struct Held {
    who: String,
    pub zone: Zone,
    given: HashMap<String, (String, Zone)>,
    over: f64,
}

fn spots_of(o: &Value) -> Vec<Point> {
    let ring = |v: &Value| Shape::deserialize(v).map(|s| s.outline()).unwrap_or_default();
    if o["shape"].is_object() {
        return [ring(&o["shape"]), if o["crown"].is_object() { ring(&o["crown"]) } else { vec![] }].concat();
    }
    match (o["x"].as_f64(), o["y"].as_f64()) {
        (Some(x), Some(y)) => vec![[x, y]],
        _ => Point::deserialize(&o["plan"]).into_iter().collect(),
    }
}

impl Held {
    /// None: this AI has not been given a zone yet.
    pub fn of(main: &Version, who: &str) -> Option<Held> {
        let all = main.all("", "zones");
        let zone = Zone::read(&all.iter().find(|r| r.id == who)?.body);
        let there = |w: &str| all.iter().any(|r| r.id == w);
        let given = main.all("", "lent").iter().filter_map(|r| Some((r.id.clone(), (r.body["to"].as_str().filter(|w| there(w))?.to_string(), Zone::read(&r.body["zone"]))))).collect();
        let over = main.get(&Key::new("", "head", "")).and_then(|h| h.body["settings"]["zone_over_m"].as_f64()).unwrap_or(OVER);
        Some(Held { who: who.into(), zone, given, over })
    }

    pub fn draws(&self) -> bool {
        !matches!(self.zone, Zone::Nowhere) || self.given.values().any(|g| g.0 == self.who)
    }

    fn within(&self, zone: &Zone, o: &Value) -> bool {
        let ring = match zone {
            Zone::Whole => return true,
            Zone::Nowhere => return false,
            Zone::Within(ring) => ring,
        };
        let at = spots_of(o);
        let out: Vec<Point> = at.iter().filter(|p| !inside(ring, **p)).copied().collect();
        if out.is_empty() {
            return true;
        }
        // what stands belongs to a zone by its middle; a ground stops at the edge
        let beyond = STANDS.contains(&o["does"].as_str().unwrap_or("")) && inside(ring, mean(&at));
        out.iter().all(|p| { let d = near_ring(ring, *p); d < EDGE || beyond && d <= self.over })
    }

    /// Whether a thing or a mark is this AI's to change.
    pub fn has(&self, o: &Value) -> bool {
        if matches!(self.zone, Zone::Whole) {
            return true;
        }
        if let Some((to, zone)) = o["id"].as_str().and_then(|i| self.given.get(i)) {
            if *to != self.who {
                return false;
            }
            if self.within(zone, o) {
                return true;
            }
        }
        self.within(&self.zone, o)
    }

    /// Which points of these versions of a thing are out of this zone, how far, and the AIs whose zone holds them all; nothing when it is all in it.
    pub fn far(&self, main: &Version, all: &[Value]) -> Option<String> {
        let out: Vec<&Value> = all.iter().filter(|o| !self.has(o)).collect();
        let first = out.first()?;
        if let Some((to, _)) = first["id"].as_str().and_then(|i| self.given.get(i)).filter(|g| g.0 != self.who) {
            return Some(format!("{} is the thing of {to}, whatever zone it is in: tell that AI with a note (wrong)", first["name"].as_str().unwrap_or("this")));
        }
        let mut spots: Vec<Point> = vec![];
        for p in out.iter().flat_map(|o| spots_of(o)) {
            if !spots.contains(&p) {
                spots.push(p);
            }
        }
        let off = |ring: &[Point], p: Point| if inside(ring, p) { 0. } else { near_ring(ring, p) };
        let far: Vec<String> = spots.iter().filter_map(|p| {
            let d = if let Zone::Within(ring) = &self.zone { off(ring, *p) } else { 0. };
            (d >= EDGE || matches!(self.zone, Zone::Nowhere)).then(|| format!("[{:.2}, {:.2}] by {d:.2} m", p[0], p[1]))
        }).collect();
        let can: Vec<&str> = main.all("", "zones").iter().filter(|r| r.id != self.who && match Zone::read(&r.body) {
            Zone::Whole => true,
            Zone::Nowhere => false,
            Zone::Within(ring) => spots.iter().all(|p| off(&ring, *p) < EDGE),
        }).map(|r| &*r.id).take(3).collect();
        Some(format!("outside the zone of {}: {}{}{}", self.who, far[..far.len().min(6)].join(", "), if far.len() > 6 { format!(" and {} more", far.len() - 6) } else { String::new() }, if can.is_empty() { String::new() } else { format!(". {} can do it", can.join(", ")) }))
    }

    /// Whether things that are not this AI's are drawn with a model or a material.
    pub fn uses(&self, main: &Version, k: &Key) -> bool {
        let looks = |v: &Value| v.as_str().is_some_and(|l| l.split(' ').next() == Some(&k.id));
        let made = |m: &str| main.get(&Key::new(&k.plan, "model", m)).is_some_and(|r| r.body["parts"].as_array().into_iter().flatten().any(|p| looks(&p["look"])));
        let with = |e: &Value| if k.kind == "model" { e["thing"] == *k.id } else {
            looks(&e["material"]) || e["thing"].as_str().is_some_and(made)
                || main.all(&k.plan, "height").iter().any(|r| r.id.split('/').next() == e["id"].as_str() && looks(&r.body["cover_material"]))
        };
        main.all(&k.plan, "element").iter().any(|r| with(&r.body) && !self.has(&r.body))
    }

    /// What these edits change that is not this AI's, by name: things as they were and as they are, their heights, and those drawn with a model.
    pub fn outside(&self, was: &Version, edits: &[Edit]) -> Vec<String> {
        if matches!(self.zone, Zone::Whole) {
            return vec![];
        }
        let now = |k: &Key| edits.iter().find(|e| e.0 == *k).map_or_else(|| was.get(k).map(|r| &r.body), |e| e.1.as_ref().map(|v| &v.1));
        let mut out: Vec<String> = vec![];
        let mut judge = |o: Option<&Value>| if let Some(o) = o && !self.has(o) {
            out.push(o["name"].as_str().or(o["id"].as_str()).unwrap_or("?").to_string());
        };
        for (k, to) in edits {
            let body = to.as_ref().map(|v| &v.1);
            match &*k.kind {
                "element" | "opening" | "space" | "camera" | "mark" => {
                    judge(was.get(k).map(|r| &r.body));
                    judge(body);
                }
                "height" => {
                    let id = k.id.split('/').next().unwrap_or("");
                    for plan in [&*k.plan, ""] {
                        let e = Key::new(plan, "element", id);
                        let (a, b) = (was.get(&e).map(|r| &r.body), now(&e));
                        if a.is_some() || b.is_some() {
                            judge(a);
                            judge(b);
                            break;
                        }
                    }
                }
                "model" if !matches!(self.zone, Zone::Nowhere) => was.all(&k.plan, "element").iter().filter(|r| r.body["thing"].as_str() == Some(&k.id)).for_each(|r| judge(Some(&r.body))),
                _ => {}
            }
        }
        out.sort();
        out.dedup();
        out
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn what_stands_may_go_a_little_beyond_and_what_is_given_wins() {
        let k = |kind: &str, id: &str| Key::new("", kind, id);
        let square = |x: f64| json!({"form": "points", "points": [[x, 1.], [x + 1., 1.], [x + 1., 2.], [x, 2.]]});
        let thing = |id: &str, does: &str, x: f64| json!({"id": id, "name": id, "does": does, "shape": square(x)});
        let lines: Vec<Edit> = [
            (k("zones", "a"), json!([[0, 0], [10, 0], [10, 10], [0, 10]])), (k("zones", "b"), Value::Null), (k("zones", "c"), json!([])),
            (k("lent", "far"), json!({"to": "a", "zone": null})), (k("lent", "near"), json!({"to": "b", "zone": null})),
        ].into_iter().enumerate().map(|(i, (k, v))| (k, Some((i as f64, v)))).collect();
        let v = Version::of(&lines);
        let (a, b, c) = (Held::of(&v, "a").unwrap(), Held::of(&v, "b").unwrap(), Held::of(&v, "c").unwrap());
        assert!(Held::of(&v, "d").is_none());
        assert!(a.has(&thing("x", "ground", 5.)) && !a.has(&thing("x", "ground", 9.4)) && a.has(&thing("x", "closed", 9.4)) && !a.has(&thing("x", "closed", 9.7)));
        assert!(a.has(&thing("far", "ground", 50.)) && !a.has(&thing("near", "ground", 5.)) && b.has(&thing("x", "ground", 50.)));
        assert!(!c.draws() && a.draws() && !c.has(&thing("x", "ground", 5.)));
        let edit = |x| vec![(k("element", "x"), Some((1., thing("x", "ground", x))))];
        assert_eq!((a.outside(&v, &edit(50.)), a.outside(&v, &edit(5.)).len()), (vec!["x".to_string()], 0));
    }
}
