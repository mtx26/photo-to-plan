//! The plan as the current program writes it: what older versions refuse is in files apart, put back here. What an older version changed
//! meanwhile stays as it left it.
use crate::materials::{Material, rgb};
use serde_json::{Map, Value, json};
use std::collections::HashMap;

/// Models that program drew by itself once: a plan that uses one without holding it is given it.
const FORMER: &str = include_str!("former.json");
const NEAR: f64 = 24.; // of 255, how far the colour a material has from afar may be from the one written with the plan

/// Whether two looks are one, but for the last digits of their colour, which another version worked out its own way.
fn left(a: Option<&str>, b: Option<&str>) -> bool {
    let two = |v: Option<&str>| v.unwrap_or("").split_once('#').map_or((v.unwrap_or("").to_string(), None), |(a, c)| (a.to_string(), Some(format!("#{c}"))));
    let ((a, c), (b, d)) = (two(a), two(b));
    a == b && match (c, d) {
        (Some(c), Some(d)) => c == d || c.len() == 7 && d.len() == 7 && rgb(&c).iter().zip(rgb(&d)).all(|(i, j)| (i - j).abs() <= NEAR),
        (c, d) => c == d,
    }
}

fn text<'a>(v: &'a Value, k: &str) -> Option<&'a str> {
    v.get(k)?.as_str()
}

pub fn whole_site(mut site: Value, apart: Option<Value>) -> Value {
    let apart = apart.unwrap_or_else(|| json!({}));
    let stuffs: HashMap<String, Material> = apart.get("materials").and_then(Value::as_object).into_iter().flatten().filter_map(|(k, v)| Some((k.clone(), serde_json::from_value(v.clone()).ok()?))).collect();
    let afar = |look: &str| {
        let (name, own) = look.split_once(" #").map_or((look, None), |(a, b)| (a, Some(b)));
        let m = stuffs.get(name)?;
        Some((m.near.clone(), own.map_or_else(|| m.clone(), |c| m.tinted(&format!("#{c}"))).afar()))
    };
    let made: HashMap<&str, &Value> = apart.get("elements").and_then(Value::as_array).into_iter().flatten().filter(|o| text(o, "material").is_some_and(|m| stuffs.contains_key(m))).filter_map(|o| Some((text(o, "id")?, o))).collect();
    for e in site.get_mut("elements").and_then(Value::as_array_mut).into_iter().flatten() {
        let Some(o) = text(e, "id").and_then(|i| made.get(i)) else { continue };
        let was = text(o, "material").unwrap_or("").to_string() + &text(o, "colour").map(|c| format!(" {c}")).unwrap_or_default();
        let wrote = text(o, "left").map(String::from).or_else(|| Some(afar(&was)?.1));
        if left(wrote.as_deref(), text(e, "colour")) {
            let e = e.as_object_mut().unwrap();
            e.remove("colour");
            for k in ["material", "colour"] {
                if let Some(v) = o.get(k) {
                    e.insert(k.into(), v.clone());
                }
            }
        }
    }
    let used: Vec<String> = site.get("elements").and_then(Value::as_array).into_iter().flatten().filter_map(|e| text(e, "thing").map(String::from)).collect();
    let things = site.as_object_mut().map(|s| s.entry("things").or_insert_with(|| json!({})));
    if let Some(things) = things.and_then(Value::as_object_mut) {
        let former: Map<String, Value> = serde_json::from_str(FORMER).expect("former.json");
        for (n, m) in former {
            if used.contains(&n) && !things.contains_key(&n) {
                things.insert(n, m);
            }
        }
        for (n, m) in things.iter_mut() {
            let (own, wrote, soft) = (apart["things"].get(n), &apart["left"][n], apart["smooth"].get(n).and_then(Value::as_array));
            for (i, p) in m.get_mut("parts").and_then(Value::as_array_mut).into_iter().flatten().enumerate() {
                let Some(p) = p.as_object_mut() else { continue };
                if let Some(look) = own.and_then(|o| text(o, &i.to_string())).filter(|_| !stuffs.is_empty()) {
                    let was = text(wrote, &i.to_string()).map(String::from).or_else(|| afar(look).map(|(near, c)| format!("{near} {c}")));
                    if left(was.as_deref(), p.get("look").and_then(Value::as_str)) {
                        p.insert("look".into(), look.into());
                    }
                }
                if soft.is_some_and(|s| s.contains(&json!(i))) {
                    p.insert("smooth".into(), true.into());
                }
            }
        }
    }
    if let Some(m) = apart.get("materials") {
        site["materials"] = m.clone();
    }
    site
}

pub fn whole_heights(mut heights: Vec<Value>, later: Vec<Value>) -> Value {
    let whose = |o: &Value| ["id", "part", "plan"].map(|k| text(o, k).map(String::from));
    let more: HashMap<_, &Value> = later.iter().map(|o| (whose(o), o)).collect();
    for o in &mut heights {
        let Some(had) = more.get(&whose(o)) else { continue };
        for k in ["panels_joint", "panels_joint_m", "cover_material"] {
            if let Some(v) = had.get(k) {
                o[k] = v.clone();
            }
        }
        for deep in had.get("insets").and_then(Value::as_array).into_iter().flatten() {
            for r in o.get_mut("reads").and_then(Value::as_array_mut).into_iter().flatten() {
                if ["what", "photo", "image"].iter().all(|k| r.get(k) == deep.get(k)) {
                    r["inset_m"] = deep["inset_m"].clone();
                }
            }
        }
    }
    Value::Array(heights)
}
