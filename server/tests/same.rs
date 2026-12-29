//! The same plan in both programs. `SAME_AS`: another file made by `reference.py`, and `SAME_PLAN` the plan it is of,
//! not in this repository.
use plan::{camera::{Camera, Place, Pose}, faces::{Faces, Kind}, models::Model, plane::{Point, Shape, core}, scene::{Scene, State}, site::Plan};
use serde::Deserialize;

type Told = Vec<(String, String, Vec<Place>)>;

#[derive(Deserialize)]
struct Reference {
    models: Vec<Built>,
    stood: Vec<Stood>,
    cameras: Vec<Eye>,
    outlines: Vec<Outline>,
    scene: Heights,
}
#[derive(Deserialize)]
struct Heights {
    ground: Vec<[f64; 4]>,
    things: Vec<Raised>,
    slabs: Vec<(String, Vec<Place>)>,
    on: Vec<(String, String)>,
    afloat: Vec<(String, f64)>,
}
#[derive(Deserialize, Debug)]
struct Raised {
    id: String,
    part: String,
    form: Option<String>,
    points: Vec<Point>,
    ground_m: f64,
    low_m: Option<f64>,
    high_m: Option<f64>,
    under_m: Option<f64>,
    ridge: Option<Vec<Point>>,
    up: Option<Point>,
    margins_m: std::collections::HashMap<String, f64>,
    state: String,
    why: Option<String>,
}
#[derive(Deserialize)]
struct Built {
    name: String,
    model: Model,
    faces: Told,
}
#[derive(Deserialize)]
struct Stood {
    name: String,
    model: Model,
    shape: Shape,
    front: Option<f64>,
    faces: Told,
}
#[derive(Deserialize)]
struct Eye {
    pose: Pose,
    pixels: Vec<Point>,
    sights: Vec<Place>,
    places: Vec<Place>,
    projected: Vec<Option<Point>>,
}
#[derive(Deserialize)]
struct Outline {
    shape: Shape,
    outline: Vec<Point>,
    core: (Point, f64),
}

fn close(a: &[f64], b: &[f64], off: f64) -> bool {
    a.len() == b.len() && a.iter().zip(b).all(|(a, b)| (a - b).abs() <= off)
}

fn same(name: &str, got: &Faces, told: &Told) {
    assert_eq!(got.len(), told.len(), "{name}: as many faces");
    for (i, ((face, ring), (kind, look, places))) in got.iter().zip(told).enumerate() {
        let of = match face.kind {
            Kind::Wall => "wall",
            Kind::Curve => "curve",
            Kind::Top => "top",
            Kind::Post => "post",
            Kind::Under => "under",
            Kind::Eaves => "eaves",
        };
        assert_eq!((format!("{of}{}", if face.smooth { " soft" } else { "" }).as_str(), &*face.look), (kind.as_str(), look.as_str()), "{name}, face {i}");
        assert!(ring.len() == places.len() && ring.iter().zip(places).all(|(a, b)| close(a, b, 1e-9)), "{name}, face {i}: {ring:?}, not {places:?}");
    }
}

fn heights(plan: &str, told: &Heights) {
    let plan = std::sync::Arc::new(Plan::read(plan.as_ref()).unwrap());
    let at = std::time::Instant::now();
    let s = Scene::new(plan, "");
    println!("the heights in {:?}", at.elapsed());
    for [x, y, z, m] in &told.ground {
        assert!((s.ground.at(*x, *y) - z).abs() < 1e-6 && (s.ground.margin(*x, *y) - m).abs() < 1e-6, "ground at {x}, {y}: {} ± {}, not {z} ± {m}", s.ground.at(*x, *y), s.ground.margin(*x, *y));
    }
    for (id, places) in &told.slabs {
        for [x, y, z] in places {
            assert!((s.slabs[id].plane.as_ref().unwrap().at(*x, *y) - z).abs() < 1e-6, "slab {id} at {x}, {y}: {}, not {z}, {:?}", s.slabs[id].plane.as_ref().unwrap().at(*x, *y), s.slabs[id]);
        }
    }
    let mut on: Vec<_> = s.on.iter().map(|(i, v)| (i.clone(), v.0.clone())).collect();
    on.sort();
    let mut afloat: Vec<_> = s.afloat.clone().into_iter().collect();
    afloat.sort_by(|a, b| a.0.cmp(&b.0));
    assert_eq!((on, afloat), (told.on.clone(), told.afloat.clone()));
    assert_eq!(s.things.len(), told.things.len());
    let near = |a: Option<f64>, b: Option<f64>| a.is_some() == b.is_some() && a.is_none_or(|a| (a - b.unwrap()).abs() < 1e-6);
    let mut off = 0;
    for (t, o) in s.things.iter().zip(&told.things) {
        let state = match t.state { State::Done => "done", State::Doubtful => "doubtful", State::Missing => "missing" };
        let margin = |k: &str| o.margins_m.get(k).copied();
        let good = t.id == o.id && t.part == o.part && t.form.map(|f| format!("{f:?}").to_lowercase()) == o.form && state == o.state && t.why == o.why && near(Some(t.ground), Some(o.ground_m)) && near(t.low, o.low_m) && near(t.high, o.high_m) && near(t.under, o.under_m)
            && near(t.margins.low, margin("low")) && near(t.margins.high, margin("high")) && near(t.margins.under, margin("under"))
            && t.points.len() == o.points.len() && t.points.iter().zip(&o.points).all(|(a, b)| close(a, b, 1e-6)) && t.ridge.is_some() == o.ridge.is_some() && t.ridge.iter().flatten().zip(o.ridge.iter().flatten()).all(|(a, b)| close(a, b, 1e-6)) && t.up.is_some() == o.up.is_some() && t.up.is_none_or(|u| close(&u, &o.up.unwrap(), 1e-6));
        if !good {
            off += 1;
            if off < 6 {
                println!("{} {}: {:?} {state} ground {} low {:?} high {:?} under {:?} {:?} {:?}\n   not {o:?}", t.id, t.part, t.form, t.ground, t.low, t.high, t.under, t.margins, t.why);
            }
        }
    }
    assert_eq!(off, 0, "of {} things", s.things.len());
}

fn hold(file: &str, plan: &str) {
    let r: Reference = serde_json::from_slice(&std::fs::read(file).unwrap_or_else(|e| panic!("{file}: {e}"))).unwrap();
    assert!(!r.models.is_empty() && !r.stood.is_empty() && !r.outlines.is_empty(), "{file} tells nothing");
    for m in &r.models {
        same(&m.name, &m.model.built("wood"), &m.faces);
    }
    for s in &r.stood {
        same(&s.name, &s.model.stood(&s.shape, &s.shape.outline(), 1., 3., |x, y| 0.1 * x - 0.05 * y, "wood", s.front), &s.faces);
    }
    for c in &r.cameras {
        let eye = Camera::from(&c.pose);
        for (p, told) in c.pixels.iter().zip(&c.sights) {
            assert!(close(&eye.sight(*p), told, 1e-6), "{p:?}");
        }
        for (p, told) in c.places.iter().zip(&c.projected) {
            let got = eye.project(*p);
            assert!(got.is_some() == told.is_some() && got.is_none_or(|g| close(&g, &told.unwrap(), 1e-6)), "{p:?}: {got:?}, not {told:?}");
        }
    }
    for o in &r.outlines {
        let ring = o.shape.outline();
        assert!(ring.iter().zip(&o.outline).all(|(a, b)| close(a, b, 1e-9)));
        assert!((core(&ring, 0.01).1 - o.core.1).abs() <= 0.01, "{:?}: {}, not {}", o.shape, core(&ring, 0.01).1, o.core.1); // as sure as it was asked for; its middle may be any of several
    }
    heights(plan, &r.scene);
    println!("{file}: {} models, {} stood, {} cameras, {} outlines", r.models.len(), r.stood.len(), r.cameras.len(), r.outlines.len());
}

#[test]
fn an_invented_plan() {
    hold(concat!(env!("CARGO_MANIFEST_DIR"), "/tests/invented.json"), concat!(env!("CARGO_MANIFEST_DIR"), "/tests/plan/site.json"));
}

#[test]
#[ignore = "needs SAME_AS and SAME_PLAN, see above"]
fn another_plan() {
    let told = |k| std::env::var(k).expect(k);
    hold(&told("SAME_AS"), &told("SAME_PLAN"));
}
