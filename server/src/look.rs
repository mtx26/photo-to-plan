//! `beside`: photos beside the 3D seen from the same place.
use crate::{built::Built, bridge::Seen, camera::Camera, images::Image, picture::{Frame, seen}, place::{Answer, Place, Told, element, photo}, plane::Point, site::Photo, store::{Key, Version}};
use rayon::prelude::*;
use serde::Deserialize;
use serde_json::{Value, json};
use std::{collections::{HashMap, HashSet}, sync::Arc};

pub const HALF: usize = 608; // pixels across of the photo, and of the 3D beside it
const TRIED: usize = 480; // pixels across of the pictures that tell which photos show a thing
const AT_ONCE: usize = 6; // of these
const PLAIN: usize = 150; // pixels a thing has in a picture of 480 across to be seen there: some 12 x 12
const SMALL: usize = 1200; // and to be judged there, not only found: some 35 x 35
const SIDES: usize = 3; // photos shown of one thing, two when several are asked for

#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct View {
    pub photo: String,
    pub centre: Option<Point>,
    pub wide: Option<f64>,
}

#[derive(Debug, Default, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct Asked {
    pub who: String,
    pub things: Vec<String>,
    pub photo: Option<String>,
    pub centre: Option<Point>,
    pub wide: Option<f64>,
    pub views: Vec<View>,
    pub without: Vec<String>,
    pub plan: String,
    #[serde(skip)]
    pub most: Option<usize>, // photos of each thing
}

/// A photo laid, and the part of it to be shown.
struct Shot<'a> {
    photo: &'a Photo,
    eye: &'a Camera,
    part: Frame,
    of: Option<&'a str>, // the thing it is made for
    without: Option<Vec<String>>, // what stands before it, found once with these left out
}

/// What a picture shows: how many pixels of each thing, as if it were 480 across.
type Count = serde_json::Map<String, Value>;

/// As much of a photo as asked, inside it: in its proportions.
fn framed(eye: &Camera, [u, v]: Point, wide: f64) -> Frame {
    let [w, h] = eye.size;
    let wide = wide.clamp(40., w.max(40.));
    let high = wide * h / w;
    Frame { left: (u - wide / 2.).clamp(0., (w - wide).max(0.)), top: (v - high / 2.).clamp(0., (h - high).max(0.)), wide, high }
}

/// The photos that show a thing best, one of each side first: tried on the 3D itself, those that may show it largest first, until no other
/// could be chosen.
fn best<'a>(b: &'a Built, id: &'a str, without: &HashSet<String>, most: usize) -> Vec<Shot<'a>> {
    let ends: Vec<_> = b.ready.iter().filter(|r| r.id.as_deref() == Some(id)).flat_map(|r| r.ends()).collect();
    if ends.is_empty() {
        return vec![];
    }
    let n = ends.len() as f64;
    let middle = [0, 1].map(|k| ends.iter().map(|p| p[k]).sum::<f64>() / n);
    let mut may: Vec<(f64, f64, Shot)> = b.scene.plan.photos.iter().filter_map(|c| {
        let eye = b.scene.eye(&c.id)?;
        let [w, h] = eye.size;
        if ends.iter().all(|p| eye.seen_from(*p)[0] < 0.05) {
            return None;
        }
        let spots: Option<Vec<Point>> = ends.iter().map(|p| eye.project(*p)).collect();
        // a part of it behind the lens: it may be anywhere
        let [x0, y0, x1, y1] = spots.map_or([0., 0., w, h], |s| s.iter().fold([f64::INFINITY, f64::INFINITY, f64::NEG_INFINITY, f64::NEG_INFINITY], |a, p| [a[0].min(p[0]), a[1].min(p[1]), a[2].max(p[0]), a[3].max(p[1])]));
        if x1 <= 0. || y1 <= 0. || x0 >= w || y0 >= h {
            return None;
        }
        let (x0, y0, x1, y1) = (x0.max(0.), y0.max(0.), x1.min(w), y1.min(h));
        let part = framed(eye, [(x0 + x1) / 2., (y0 + y1) / 2.], (1.2 * (x1 - x0)).max(1.2 * (y1 - y0) * w / h).max(w / 12.));
        // whole, rather than closer and cut by the edge
        let there = ends.iter().filter(|p| eye.project(**p).is_some_and(|q| (0. ..w).contains(&q[0]) && (0. ..h).contains(&q[1]))).count();
        let whole = ((1 + there) as f64 / (1. + n)).powi(2);
        let close = whole * ((x1 - x0).max(y1 - y0) / HALF as f64).min(1.).powi(2); // closer than the picture tells no more
        // all of its box, and a pixel around: it cannot have more. A lens that bends may show a little more than the ends tell
        let k = TRIED as f64 / part.wide;
        let could = 1.2 * ((x1 - x0) * k + 4.) * ((y1 - y0) * k + 4.) * close;
        Some((could, close, Shot { photo: c, eye, part, of: Some(id), without: None }))
    }).collect();
    may.sort_by(|a, b| b.0.total_cmp(&a.0));
    let mut found: Vec<(f64, i64, Shot)> = vec![];
    let mut top: f64 = 0.;
    while let Some(next) = may.first() {
        if next.0 < top / 4. && found.iter().filter(|f| f.0 >= top / 4.).count() >= most {
            break;
        }
        let those: Vec<_> = may.drain(..may.len().min(AT_ONCE)).collect();
        found.par_extend(those.into_par_iter().filter_map(|(_, close, shot)| {
            let there = seen(&b.ready, shot.eye, shot.part, TRIED, without, Some(id)).seen.first().map_or(0, |s| s.1);
            let side = ((shot.eye.at[1] - middle[1]).atan2(shot.eye.at[0] - middle[0]) / std::f64::consts::FRAC_PI_4).floor() as i64;
            (there >= PLAIN).then_some((there as f64 * close, side, shot))
        }));
        top = found.iter().map(|f| f.0).fold(0., f64::max);
    }
    found.sort_by(|a, b| b.0.total_cmp(&a.0));
    let mut had: HashMap<i64, usize> = HashMap::new();
    let mut order: Vec<_> = found.into_iter().enumerate().map(|(i, (worth, side, shot))| {
        let n = had.entry(side).or_default();
        *n += 1;
        ((worth < top / 4., *n, i), shot)
    }).collect();
    order.sort_by_key(|o| o.0);
    order.into_iter().take(most).map(|o| o.1).collect()
}

/// A thing that something hides in every photo, seen once with that left out: shown the same way.
fn found_before<'a>(b: &'a Built, now: &Version, id: &'a str, without: &HashSet<String>) -> Option<Shot<'a>> {
    let row = now.get(&Key::new("", "alike", id))?;
    let (name, centre, wide, left) = <(String, Point, f64, Vec<String>)>::deserialize(&row.body["in"]).ok()?;
    let c = photo(&b.scene, &name).ok()?;
    let eye = b.scene.eye(&c.id)?;
    let part = framed(eye, centre, wide);
    let all: HashSet<String> = without.iter().chain(&left).cloned().collect();
    let there = seen(&b.ready, eye, part, TRIED, &all, None).seen.iter().find(|s| s.0 == id).map_or(0, |s| s.1);
    (there >= PLAIN).then_some(Shot { photo: c, eye, part, of: Some(id), without: Some(left) })
}

/// A photo beside the 3D: what the 3D shows there, and the picture.
fn beside(place: &Place, b: &Built, shot: &Shot, without: &HashSet<String>) -> Result<(Value, Vec<u8>, Count), String> {
    let own: HashSet<String>;
    let without = match &shot.without {
        Some(l) => { own = without.iter().chain(l).cloned().collect(); &own }
        None => without,
    };
    let mut left_out: Vec<String> = without.iter().filter_map(|i| Some(b.scene.plan.site.elements[*b.scene.at.get(i)?].name.clone())).collect();
    left_out.sort();
    let names = left_out.join(", ");
    let (photo, drawn) = rayon::join(|| place.image(&b.version, &shot.photo.id), || seen(&b.ready, shot.eye, shot.part, HALF, without, None));
    let (photo, mut count, high) = (photo?, drawn.seen, drawn.high);
    let mut both = Image::new(2 * HALF, high);
    both.paste(&photo.part([shot.part.left, shot.part.top, shot.part.wide, shot.part.high], HALF, high), 0, 0);
    both.paste(&Image { wide: drawn.wide, high, pixels: drawn.pixels }, HALF, 0);
    both.write(&shot.photo.name.chars().take(36).collect::<String>(), 6, 6);
    both.write(&if names.is_empty() { "3D".into() } else { format!("3D, without {names}").chars().take(36).collect::<String>() }, HALF + 6, 6);
    count.sort_by(|a, b| b.1.cmp(&a.1));
    let scale = (HALF * HALF) as f64 / (480. * 480.);
    let name = |id: &str| b.scene.at.get(id).map(|&i| b.scene.plan.site.elements[i].name.clone());
    let shows: Vec<_> = count.iter().filter(|c| c.1 as f64 >= PLAIN as f64 * scale).filter_map(|c| Some((name(&c.0)?, (c.1 as f64) < SMALL as f64 * scale))).collect();
    let list = |small: bool| shows.iter().filter(|s| s.1 == small).map(|s| s.0.clone()).collect::<Vec<_>>();
    let r = |v: f64| v.round() as i64;
    let mut told = json!({"photo": shot.photo.name, "centre": [r(shot.part.left + shot.part.wide / 2.), r(shot.part.top + shot.part.high / 2.)], "wide": r(shot.part.wide), "shows": list(false)});
    if shows.iter().any(|s| s.1) {
        told["only_small_here"] = json!(list(true));
    }
    if !left_out.is_empty() {
        told["without"] = json!(left_out);
    }
    let unsure: Vec<String> = count.iter().filter(|c| b.ready.iter().any(|r| r.unsure && r.id.as_ref() == Some(&c.0))).filter_map(|c| name(&c.0)).filter(|n| shows.iter().any(|s| s.0 == *n)).collect();
    if !unsure.is_empty() {
        (told["paler_in_the_page"], told["why"]) = (json!(unsure), json!("their height is not sure: settle it with heights and raise, and leave their colour as it is"));
    }
    let count = count.iter().filter(|c| c.1 as f64 >= PLAIN as f64 * scale && b.scene.at.contains_key(&c.0)).map(|c| (c.0.clone(), json!((c.1 as f64 / scale).round()))).collect();
    Ok((told, both.jpeg()?, count))
}

pub fn look(place: &Place, q: Asked) -> Answer {
    let b = place.built(&q.who, &q.plan)?;
    let s = &b.scene;
    let without = q.without.iter().map(|n| Ok(element(s, n)?.id.clone())).collect::<Result<HashSet<String>, String>>()?;
    let mut views = q.views;
    if let Some(photo) = q.photo {
        views.push(View { photo, centre: q.centre, wide: q.wide });
    } else if q.centre.is_some() || q.wide.is_some() {
        return Err("centre and wide are of a photo: give photo too; things frames each thing by itself".into());
    }
    if views.is_empty() && q.things.is_empty() {
        return Err("what to look at? things: names of things drawn, or photo".into());
    }
    if q.things.len() > 4 || views.len() > 4 {
        return Err("four at most in one call".into());
    }
    let (mut shots, mut told) = (vec![], json!({}));
    let (mut nowhere, mut hidden) = (vec![], vec![]);
    let mut flat = vec![];
    for n in &q.things {
        let e = element(s, n)?;
        if !b.ready.iter().any(|r| r.id.as_ref() == Some(&e.id)) {
            flat.push(e.name.clone());
            continue;
        }
        let mut found = best(&b, &e.id, &without, q.most.unwrap_or(if q.things.len() > 1 { SIDES - 1 } else { SIDES }));
        if found.is_empty() && q.plan.is_empty() {
            if let Some(bridge) = place.bridge() {
                bridge.tell_seen_of(&e.id)?; // seen a moment ago perhaps
            }
            found.extend(place.store.now(&place.branch(&q.who)).and_then(|v| found_before(&b, &v, &e.id, &without)));
        }
        if found.is_empty() {
            nowhere.push(e.name.clone());
            hidden.push(e.id.clone());
        }
        shots.extend(found);
    }
    for v in &views {
        let c = photo(s, &v.photo)?;
        let eye = s.eye(&c.id).ok_or_else(|| format!("{} is not a placed photo taken from the ground", c.name))?;
        let [w, h] = eye.size;
        shots.push(Shot { photo: c, eye, part: framed(eye, v.centre.unwrap_or([w / 2., h / 2.]), v.wide.unwrap_or(w)), of: None, without: None });
    }
    if !nowhere.is_empty() {
        told["in_no_photo"] = json!(nowhere);
        told["then"] = json!("something hides it in every photo: `without` leaves out what stands before it");
    }
    if !flat.is_empty() {
        told["no_height_yet"] = json!(flat);
    }
    let made = shots.par_iter().map(|shot| beside(place, &b, shot, &without)).collect::<Result<Vec<_>, _>>()?;
    place.tell(json!({"looks": made.iter().map(|m| &m.0).map(|o| json!({"photo": o["photo"], "centre": o["centre"], "wide": o["wide"]})).collect::<Vec<_>>(), "who": q.who}));
    if let (Some(bridge), true) = (place.bridge(), q.plan.is_empty()) { // what is said of the plan itself is of its own pictures
        let shots = shots.iter().zip(&made).map(|(s, m)| json!({"photo": s.photo.id, "box": [s.part.left, s.part.top, s.part.wide, s.part.high], "of": s.of, "count": m.2, "without": without.iter().chain(s.without.iter().flatten()).collect::<HashSet<_>>()})).collect();
        let nowhere = if without.is_empty() { hidden } else { vec![] };
        bridge.saw(Seen { branch: place.branch(&q.who), who: q.who.clone(), version: b.version.clone(), shots, nowhere });
    }
    let mut out = vec![];
    let mut made = made.into_iter();
    let mut more = told;
    if let Some((mut o, picture, _)) = made.next() { // what is said of all goes with the first
        more.as_object_mut().into_iter().for_each(|m| m.append(o.as_object_mut().unwrap()));
        out.extend([Told::Json(more), Told::Picture(picture)]);
    } else {
        out.push(Told::Json(more));
    }
    for (o, picture, _) in made {
        out.extend([Told::Json(o), Told::Picture(picture)]);
    }
    Ok(out)
}

/// The photos and the 3D of what was just changed: the best view of each, or the one asked for.
pub fn after(place: &Place, who: &str, plan: &str, things: Vec<String>, view: Option<View>) -> Answer {
    if view.as_ref().is_some_and(|v| v.photo.trim().is_empty()) {
        return Err("photo missing: centre and wide are of a photo".into());
    }
    let (photo, centre, wide) = view.map_or((None, None, None), |v| (Some(v.photo), v.centre, v.wide));
    let things = if photo.is_some() { vec![] } else { things.into_iter().take(4).collect() };
    look(place, Asked { who: who.into(), plan: plan.into(), things, photo, centre, wide, ..Asked::default() })
}

/// The 3D alone from a photo, for the page.
pub fn from_photo(place: &Place, plan: &str, id: &str, across: usize) -> Result<Vec<u8>, String> {
    let b: Arc<Built> = place.built("", plan)?;
    let eye = b.scene.eye(id).ok_or("this photo is not placed")?;
    let p = seen(&b.ready, eye, Frame { left: 0., top: 0., wide: eye.size[0], high: eye.size[1] }, across.clamp(160, 1600), &HashSet::new(), None);
    Image { wide: p.wide, high: p.high, pixels: p.pixels }.jpeg()
}
