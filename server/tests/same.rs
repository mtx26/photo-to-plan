//! The same plan in both programs. `SAME_AS`: another file made by `reference.py`, of a plan that is not in this repository.
use plan::{camera::{Camera, Place, Pose}, faces::{Faces, Kind}, models::Model, plane::{Point, Shape, core}};
use serde::Deserialize;

type Told = Vec<(String, String, Vec<Place>)>;

#[derive(Deserialize)]
struct Reference {
    models: Vec<Built>,
    stood: Vec<Stood>,
    cameras: Vec<Eye>,
    outlines: Vec<Outline>,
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

fn hold(file: &str) {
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
    println!("{file}: {} models, {} stood, {} cameras, {} outlines", r.models.len(), r.stood.len(), r.cameras.len(), r.outlines.len());
}

#[test]
fn an_invented_plan() {
    hold(concat!(env!("CARGO_MANIFEST_DIR"), "/tests/invented.json"));
}

#[test]
#[ignore = "needs SAME_AS, a file made by reference.py"]
fn another_plan() {
    hold(&std::env::var("SAME_AS").expect("SAME_AS"));
}
