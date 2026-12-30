//! The same plan in both programs. `SAME_AS`: another file made by `reference.py`, and `SAME_PLAN` the plan it is of,
//! not in this repository.
use plan::{camera::{Camera, Place, Pose, dot}, drawing::Part, faces::{Faces, Kind}, models::Model, picture::{Frame, Ready, seen}, plane::{Point, Shape, core}, scene::{Scene, State}, site::Plan, files, store::{MAIN, Store}};
use serde::Deserialize;

type Told = Vec<(String, String, Vec<Place>)>;

#[derive(Deserialize)]
struct Reference {
    models: Vec<Built>,
    stood: Vec<Stood>,
    cameras: Vec<Eye>,
    outlines: Vec<Outline>,
    scene: Heights,
    parts: Vec<Drawn>,
    pictures: Vec<Pictured>,
}
#[derive(Deserialize)]
struct Pictured {
    pose: Pose,
    size: [usize; 2],
    seen: Vec<(String, usize)>,
}
#[derive(Deserialize)]
struct Drawn {
    name: String,
    painted: Vec<Coat>,
}
/// What one material covers, in few numbers that do not hang on the order of its triangles: the sum of their areas, then of each area times the
/// middle of its triangle; the same of the lines, seen from above.
#[derive(Deserialize, Debug)]
struct Coat {
    look: String,
    fill: String,
    edge: String,
    thin: f64,
    bricks: Vec<String>,
    stuff: Option<String>,
    packed: Vec<Vec<f64>>,
    strokes: Option<(String, f64)>,
    pieces: Option<(f64, f64, f64, String, String)>,
    turn_deg: f64,
    sheet: bool,
    triangles: usize,
    area: [f64; 4],
    lines: usize,
    length: [f64; 4],
    soft: Place,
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

fn weighed<const N: usize>(corners: &[Place], all: &[[u32; N]]) -> [f64; 4] {
    all.iter().fold([0.; 4], |s, t| {
        let p = t.map(|i| corners[i as usize]);
        let to = |i: usize| [0, 1, 2].map(|k| p[i][k] - p[0][k]);
        let size = if N == 2 { to(1)[0].hypot(to(1)[1]) } else {
            let (a, b) = (to(1), to(2));
            let n = [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
            dot(n, n).sqrt() / 2.
        };
        std::array::from_fn(|k| s[k] + size * if k == 0 { 1. } else { p.iter().map(|p| p[k - 1]).sum::<f64>() / N as f64 })
    })
}

fn drawn(s: &Scene, told: &[Drawn]) -> Vec<Part> {
    let at = std::time::Instant::now();
    let parts = s.parts(None);
    println!("the 3D in {:?}: {} parts, {} triangles", at.elapsed(), parts.len(), parts.iter().flat_map(|p| p.painted.iter()).map(|p| p.triangles.len()).sum::<usize>());
    let mut off = 0;
    let mut wrong = |what: String| {
        off += 1;
        if off < 9 {
            println!("{what}");
        }
    };
    // those of slabs and beds come in the order of the plan here, and in any order there
    let (mut got, mut want): (Vec<_>, Vec<_>) = (parts.iter().collect(), told.iter().collect());
    got.sort_by(|a, b| a.name.cmp(&b.name));
    want.sort_by(|a, b| a.name.cmp(&b.name));
    if got.len() != want.len() {
        let names = |v: Vec<&String>| v.into_iter().cloned().collect::<std::collections::HashSet<_>>();
        let (a, b) = (names(got.iter().map(|p| &p.name).collect()), names(want.iter().map(|p| &p.name).collect()));
        wrong(format!("{} parts, not {}: more {:?}, less {:?}", got.len(), want.len(), a.difference(&b).take(9).collect::<Vec<_>>(), b.difference(&a).take(9).collect::<Vec<_>>()));
    }
    for (p, o) in got.iter().zip(&want) {
        if p.name != o.name || p.painted.len() != o.painted.len() {
            wrong(format!("{}: {:?}, not {}: {:?}", p.name, p.painted.iter().map(|p| (&p.look, &p.fill, p.triangles.len())).collect::<Vec<_>>(), o.name, o.painted.iter().map(|p| (&p.look, &p.fill, p.triangles)).collect::<Vec<_>>()));
            continue;
        }
        for (a, b) in p.painted.iter().zip(&o.painted) {
            let (area, length) = (weighed(&a.corners, &a.triangles), weighed(&a.corners, &a.lines));
            let soft = if a.ways.is_empty() { [0.; 3] } else { a.triangles.iter().flatten().fold([0.; 3], |s, &i| std::array::from_fn(|k| s[k] + a.ways[i as usize][k])) };
            let packed = a.stuff.as_ref().map_or(vec![], |s| s.packed.clone());
            let paint = (&a.look, &a.fill, &a.edge, &a.bricks, a.stuff.as_ref().map(|s| s.name.clone()), &a.strokes, &a.pieces, a.sheet) == (&b.look, &b.fill, &b.edge, &b.bricks, b.stuff.clone(), &b.strokes, &b.pieces, b.sheet);
            let same = paint && a.thin == b.thin && a.turn_deg == b.turn_deg && packed.len() == b.packed.len() && packed.iter().zip(&b.packed).all(|(a, b)| close(a, b, 2e-5));
            // a line right on a wall that holds the ground may take the height of either side
            let high = |off: f64| off.abs() < 0.02 * (1. + b.length[0]);
            // a sliver more or less where two cuts meet changes no area
            let shape = close(&area, &b.area, 1e-3 * (1. + b.area[0])) && a.lines.len() == b.lines && close(&length[..3], &b.length[..3], 1e-3 * (1. + b.length[0])) && high(length[3] - b.length[3]) && close(&soft, &b.soft, 0.02 * (1. + b.triangles as f64).sqrt());
            if !(same && shape) {
                wrong(format!("{}: {:?} {} {} thin {} bricks {:?} strokes {:?} pieces {:?} turn {} sheet {} {:?}, {} triangles {area:?}, {} lines {length:?}, {soft:?}\n   not {b:?}", p.name, a.look, a.fill, a.edge, a.thin, a.bricks, a.strokes, a.pieces, a.turn_deg, a.sheet, a.stuff.as_ref().map(|s| &s.name), a.triangles.len(), a.lines.len()));
            }
        }
    }
    assert_eq!(off, 0, "of {} parts", told.len());
    parts
}

/// The same pictures: a pixel in a thousand may fall on the other side of an edge.
fn pictured(parts: &[Part], told: &[Pictured], pixels: &[u8]) {
    let at = std::time::Instant::now();
    let ready: Vec<_> = parts.iter().map(|p| std::sync::Arc::new(Ready::new(p))).collect();
    println!("{} pictures, made ready in {:?}", told.len(), at.elapsed());
    let (mut from, mut wrong) = (0, 0);
    for p in told {
        let (eye, [wide, high]) = (Camera::from(&p.pose), p.size);
        let part = Frame { left: 0., top: 0., wide: eye.size[0], high: eye.size[1] };
        let at = std::time::Instant::now();
        let got = seen(&ready, &eye, part, wide, &Default::default(), None);
        let took = at.elapsed();
        let want = &pixels[from..from + 3 * wide * high];
        from += want.len();
        assert_eq!([got.wide, got.high], p.size);
        let far = got.pixels.chunks_exact(3).zip(want.chunks_exact(3)).filter(|(a, b)| a.iter().zip(*b).any(|(a, b)| a.abs_diff(*b) > 2)).count();
        let count: std::collections::HashMap<_, _> = got.seen.iter().cloned().collect();
        let less = p.seen.iter().map(|(i, n)| count.get(i).unwrap_or(&0).abs_diff(*n)).max().unwrap_or(0);
        let bad = far * 1000 > wide * high || less > 2 + wide * high / 2000;
        println!("{wide} x {high} in {took:?}: {far} pixels differ, {} things, not {}, {less} pixels at most{}", got.seen.len(), p.seen.len(), if bad { "   WRONG" } else { "" });
        wrong += usize::from(bad);
    }
    assert_eq!((from, wrong), (pixels.len(), 0));
}

fn heights(plan: &str, told: &Heights) -> Scene {
    // through the store, as the program does: kept, then opened again
    let kept = std::env::temp_dir().join(format!("same-{}-{:?}.db", std::process::id(), std::thread::current().id()));
    let lines = files::read(plan.as_ref()).unwrap();
    let at = std::time::Instant::now();
    Store::open(&kept).unwrap().change(MAIN, "", "import", |_| Ok::<_, plan::store::Refused>((lines.clone(), ()))).unwrap();
    let written = at.elapsed();
    let at = std::time::Instant::now();
    let v = Store::open(&kept).unwrap().now(MAIN).unwrap();
    println!("{} lines written in {written:?}, opened in {:?}", lines.len(), at.elapsed());
    for (k, to) in &lines {
        let (got, (place, body)) = (v.get(k).unwrap(), to.as_ref().unwrap());
        assert!(got.place == *place && got.body == *body, "{k:?}");
    }
    for f in ["", "-wal", "-shm"] {
        let _ = std::fs::remove_file(format!("{}{f}", kept.display()));
    }
    let plan = std::sync::Arc::new(Plan::of(&v, "").unwrap());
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
    s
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
    let parts = drawn(&heights(plan, &r.scene), &r.parts);
    pictured(&parts, &r.pictures, &std::fs::read(std::path::Path::new(file).with_extension("pixels")).unwrap());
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
