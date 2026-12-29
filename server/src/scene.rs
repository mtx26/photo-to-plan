//! How tall each thing drawn stands, worked out from what was clicked in the photos as they are laid now. A thing is its outline on the plan,
//! from the ground, or from an underside when it is carried, up to a top that is flat, has one slope or two.
use rayon::prelude::*;
use crate::{
    camera::Camera,
    land::{Ground, Known, Plane},
    materials::Stuffs,
    plane::{Point, area, core, dist, inside, mean, mid, near, near_ring, onto, round, sides},
    site::{Clicked, Does, Element, Form, Photo, Plan, Read, Settings, Told, What},
};
use std::{collections::HashMap, sync::Arc};

const AGREED: usize = 8; // second readings needed before the photos are believed better, or not, than their marks say
const TALLEST: f64 = 50.; // metres: a height beyond is a wrong click or a slip
const ASIDE: f64 = 0.5; // metres: the edge of a roof goes that far beyond the walls drawn; a click farther beside a thing is on something else
const FOLLOWS: f64 = 0.25; // metres between two places where the edge of a slab that is level with the ground is held to it
const EDGE: f64 = 0.02; // metres: what goes less beyond a slab is on it
const STANDS: [Does; 6] = [Does::Enclosed, Does::Line, Does::Closed, Does::GoAround, Does::Covered, Does::Movable]; // what has a height

/// A reading of a height: where it was read, how high, how sure.
#[derive(Clone, Debug, PartialEq)]
pub struct Reading {
    pub what: What,
    pub photo: Option<String>, // none when it was told in metres
    pub place: Option<Point>,
    pub beside: f64, // how far the sight passes beside what it is about
    pub z: Option<f64>,
    pub above: f64,
    pub margin: f64,
    pub from: Option<String>,
    pub lost: Option<&'static str>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum State {
    Done,
    Doubtful,
    Missing,
}

#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct Margins {
    pub low: Option<f64>,
    pub high: Option<f64>,
    pub under: Option<f64>,
}
impl Margins {
    fn all(&mut self) -> [&mut Option<f64>; 3] {
        [&mut self.low, &mut self.high, &mut self.under]
    }
    pub fn most(&self) -> f64 {
        [self.low, self.high, self.under].into_iter().flatten().fold(0., f64::max)
    }
}

/// A thing that stands, or a part of one.
#[derive(Clone, Debug, PartialEq)]
pub struct Thing {
    pub element: usize, // its place in the plan
    pub id: String,
    pub name: String,
    pub part: String,
    pub does: Does,
    pub look: String,
    pub told: Arc<Told>,
    pub form: Option<Form>,
    pub points: Vec<Point>,
    pub ground: f64,
    pub low: Option<f64>,
    pub high: Option<f64>,
    pub under: Option<f64>,
    pub follows: bool,
    pub ridge: Option<[Point; 2]>,
    pub up: Option<Point>, // the way a roof with one slope goes up
    pub margins: Margins,
    pub state: State,
    pub why: Option<String>,
    pub lies: bool, // told to be flat on the ground
    pub reads: Vec<Reading>,
}

#[derive(Clone, Debug, PartialEq)]
pub struct Slab {
    pub plane: Option<Plane>,
    pub margin: f64,
    pub step: (f64, f64),
    pub why: Option<&'static str>,
}

pub struct Scene {
    pub plan: Arc<Plan>,
    pub outlines: Vec<Vec<Point>>, // of each element
    pub at: HashMap<String, usize>,
    pub ground: Ground,
    pub walls: Vec<[Point; 2]>,
    pub things: Vec<Thing>,
    pub lies: HashMap<String, Arc<Told>>,
    pub slabs: HashMap<String, Slab>,
    pub on: HashMap<String, (String, Plane)>, // the slab a thing lies or stands whole on
    pub afloat: HashMap<String, f64>, // how far below the bank what lies whole on a water is
    pub on_water: HashMap<String, String>, // the same in words, for what also only goes over one
    pub kept: Vec<Arc<Told>>,
    pub stuffs: Stuffs,
    eyes: HashMap<String, Camera>,
    loose: HashMap<String, f64>,
    photos: HashMap<String, usize>,
}

/// The ground as a thing has it under it: that of the plan, a slab, or the surface of a water.
#[derive(Clone, Copy)]
pub struct Under<'a> {
    pub scene: &'a Scene,
    plane: Option<&'a Plane>,
    deep: f64,
}

type Side = (Point, Point);

pub fn slender(does: Does, ring: &[Point]) -> bool {
    matches!(does, Does::Closed | Does::GoAround) && ring.iter().all(|&a| ring.iter().all(|&b| dist(a, b) < 0.8)) && 2. * core(ring, 0.01).1 < 0.45
}

/// The direction of the longest edge of an outline, and the one across it.
fn axes(ring: &[Point]) -> (Point, Point) {
    let (a, b) = sides(ring).reduce(|s, t| if dist(t.0, t.1) > dist(s.0, s.1) { t } else { s }).unwrap_or_default();
    let l = one(dist(a, b));
    let u = [(b[0] - a[0]) / l, (b[1] - a[1]) / l];
    (u, [-u[1], u[0]])
}

/// Not nothing, for what is divided by it.
fn one(v: f64) -> f64 {
    if v == 0. { 1. } else { v }
}

pub fn along(ring: &[Point], u: Point) -> (f64, f64) {
    ring.iter().map(|p| p[0] * u[0] + p[1] * u[1]).fold((f64::INFINITY, f64::NEG_INFINITY), |(a, b), v| (a.min(v), b.max(v)))
}

fn mm(v: f64) -> f64 {
    round(v, 3)
}

fn median(mut v: Vec<f64>) -> f64 {
    v.sort_by(f64::total_cmp);
    let n = v.len();
    if n == 0 { 0. } else if n % 2 == 1 { v[n / 2] } else { (v[n / 2 - 1] + v[n / 2]) / 2. }
}

/// An outline as four-cornered parts, each as large as it goes: one for a plain house, two that overlap for an L. Their roofs then meet as
/// real ones do. An outline that is not square is held by the rectangle around it.
fn wings(ring: &[Point]) -> Vec<Vec<Point>> {
    const CLOSE: f64 = 0.6;
    if ring.len() == 4 {
        return vec![ring.to_vec()];
    }
    let (u, v) = axes(ring);
    let flat: Vec<Point> = ring.iter().map(|p| [p[0] * u[0] + p[1] * u[1], p[0] * v[0] + p[1] * v[1]]).collect();
    let back = |x: f64, y: f64| [0, 1].map(|k| mm(x * u[k] + y * v[k]));
    let steps = |k: usize| {
        let mut all: Vec<f64> = flat.iter().map(|p| p[k]).collect();
        all.sort_by(f64::total_cmp);
        let mut out: Vec<Vec<f64>> = vec![];
        for t in all {
            match out.last_mut() {
                Some(g) if t - g[g.len() - 1] <= CLOSE => g.push(t),
                _ => out.push(vec![t]),
            }
        }
        out.iter().map(|g| g.iter().sum::<f64>() / g.len() as f64).collect::<Vec<_>>()
    };
    let (x, y) = (steps(0), steps(1));
    let (nx, ny) = (x.len(), y.len());
    if nx * ny > 100 {
        // no building of a few wings: its rectangle will do
        let ((x0, x1), (y0, y1)) = ((x[0], x[nx - 1]), (y[0], y[ny - 1]));
        return vec![vec![back(x0, y0), back(x1, y0), back(x1, y1), back(x0, y1)]];
    }
    let full = |i: usize, j: usize| inside(&flat, [(x[i] + x[i + 1]) / 2., (y[j] + y[j + 1]) / 2.]);
    let mut whole = vec![];
    for a in 0..nx {
        for b in a + 1..nx {
            for c in 0..ny {
                for d in c + 1..ny {
                    if (a..b).all(|i| (c..d).all(|j| full(i, j))) {
                        whole.push((a, b, c, d));
                    }
                }
            }
        }
    }
    let all = whole.clone();
    whole.retain(|r| !all.iter().any(|q| q != r && q.0 <= r.0 && q.1 >= r.1 && q.2 <= r.2 && q.3 >= r.3));
    if whole.is_empty() || whole.len() > 4 {
        whole = vec![(0, nx - 1, 0, ny - 1)];
    }
    let corner = |x: f64, y: f64| flat.iter().position(|f| dist(*f, [x, y]) < CLOSE).map_or_else(|| back(x, y), |i| ring[i]);
    whole.into_iter().map(|(a, b, c, d)| vec![corner(x[a], y[c]), corner(x[b], y[c]), corner(x[b], y[d]), corner(x[a], y[d])]).collect()
}

/// The corners of a wing told so that its ridge goes along the first edge: its long side, or its short one.
fn turned(q: &[Point], long_way: bool) -> Vec<Point> {
    let long = dist(q[0], q[1]) + dist(q[2], q[3]) >= dist(q[1], q[2]) + dist(q[3], q[0]);
    let mut q = q.to_vec();
    if long != long_way {
        q.rotate_left(1);
    }
    q
}

/// The two ends of the ridge of a wing turned by `turned`.
fn ridge(q: &[Point], hip: bool) -> [Point; 2] {
    let (a, b) = (mid(q[3], q[0], 0.5), mid(q[1], q[2], 0.5));
    if !hip {
        return [a, b];
    }
    let t = (dist(q[1], q[2]) / 2. / one(dist(a, b))).min(0.5);
    [mid(a, b, t), mid(b, a, t)]
}

/// Where the sight of a pixel passes over the nearest of these segments, seen from above, and how squarely it meets it (0 to 1). When it
/// passes beside them all, the closest point of them, and how far beside: a corner clicked a little outside.
fn hit(eye: &Camera, uv: Point, segments: &[Side]) -> (Point, f64, f64) {
    let [dx, dy, _] = eye.sight(uv);
    let n = dx.hypot(dy).max(1e-9);
    let (dx, dy, [ex, ey, _]) = (dx / n, dy / n, eye.at);
    let mut best: Option<(f64, Point, f64)> = None;
    for (a, b) in segments {
        let (u, v) = (b[0] - a[0], b[1] - a[1]);
        let (l, det) = (u.hypot(v).max(1e-9), dx * v - dy * u);
        if det.abs() > 1e-9 {
            let (t, s) = (((a[0] - ex) * v - (a[1] - ey) * u) / det, ((a[0] - ex) * dy - (a[1] - ey) * dx) / det);
            if t > 0. && (0. ..=1.).contains(&s) && best.is_none_or(|b| t < b.0) {
                best = Some((t, [ex + t * dx, ey + t * dy], det.abs() / l));
            }
        }
    }
    if let Some((_, at, square)) = best {
        return (at, square, 0.);
    }
    let side = |p: Point| if (p[0] - ex) * dx + (p[1] - ey) * dy > 0. { ((p[0] - ex) * dy - (p[1] - ey) * dx).abs() } else { f64::INFINITY };
    let key = |p: Point| ((side(p) * 100.).round_ties_even(), dist(p, [ex, ey]));
    let p = segments.iter().flat_map(|s| [s.0, s.1]).reduce(|p, q| if key(q) < key(p) { q } else { p }).unwrap_or([ex, ey]);
    (p, 1., side(p))
}

/// How far around an outline the place of it nearest to this one is.
fn along_ring(ring: &[Point], p: Point) -> f64 {
    let (mut best, mut done) = ((f64::INFINITY, 0.), 0.);
    for (a, b) in sides(ring) {
        let q = onto(p, a, b);
        let one = ((dist(p, q) * 1e6).round_ties_even(), done + dist(a, q));
        if one < best {
            best = one;
        }
        done += dist(a, b);
    }
    best.1
}

/// The places of an outline from one of its places to the next, these two left out, `FOLLOWS` apart at most.
fn between(ring: &[Point], a: Point, b: Point) -> Vec<Point> {
    let (from, to) = (along_ring(ring, a), along_ring(ring, b));
    let whole: f64 = sides(ring).map(|(p, q)| dist(p, q)).sum();
    let long = (to - from).rem_euclid(whole);
    let (mut out, mut done) = (vec![], 0.);
    for (p, q) in sides(ring) {
        let l = dist(p, q);
        let n = (l / FOLLOWS).ceil().max(1.);
        for k in 0..n as usize {
            out.push(((done + l * k as f64 / n - from).rem_euclid(whole), mid(p, q, k as f64 / n)));
        }
        done += l;
    }
    out.sort_by(|a, b| a.partial_cmp(b).unwrap());
    out.into_iter().filter(|(t, _)| 0.001 < *t && *t < long - 0.001).map(|v| v.1).collect()
}

/// Several readings of one height: their mean, each for what it is worth, how far off it may be, and the worst when there are several. When
/// they disagree by more than they are worth, the middle: each photo is right on its own side.
fn together(all: &[&Reading], key: impl Fn(&Reading) -> f64) -> (f64, f64, Option<Reading>) {
    let low = all.iter().copied().reduce(|a, b| if key(b) < key(a) { b } else { a }).unwrap();
    let high = all.iter().copied().reduce(|a, b| if key(b) > key(a) { b } else { a }).unwrap();
    if key(high) - key(low) > 2. * low.margin.hypot(high.margin).hypot(0.1) {
        return ((key(low) + key(high)) / 2., (key(high) - key(low)) / 2., Some(high.clone()));
    }
    let (w, s) = all.iter().fold((0., 0.), |(w, s), r| (w + r.margin.powi(-2), s + r.margin.powi(-2) * key(r)));
    let z = s / w;
    let off = |r: &Reading| (key(r) - z).abs();
    let worst = all.iter().copied().reduce(|a, b| if off(b) > off(a) { b } else { a }).unwrap();
    // no better than the best one: they rest on the same marks. And two readings tell little of how far apart others would be
    let margin = all.iter().map(|r| r.margin).fold(f64::INFINITY, f64::min).max(2. * off(worst));
    (z, margin, (all.len() > 1).then(|| worst.clone()))
}

impl Scene {
    /// `season`: another plan of the same place, whose own heights hold before those told for all.
    pub fn new(plan: Arc<Plan>, season: &str) -> Self {
        let s = &plan.site;
        let own: std::collections::HashSet<(&str, &str)> = plan.heights.iter().filter(|o| !season.is_empty() && o.plan.as_deref() == Some(season)).map(|o| (&*o.id, &*o.part)).collect();
        let kept: Vec<Arc<Told>> = plan.heights.iter().filter(|o| o.plan.as_deref().unwrap_or(season) == season && (o.plan.is_some() || !own.contains(&(&*o.id, &*o.part)))).cloned().collect();
        let outlines: Vec<_> = s.elements.iter().map(|e| e.shape.outline()).collect();
        let eyes: HashMap<_, _> = plan.photos.iter().filter_map(|c| Some((c.id.clone(), Camera::from(c.pose.as_ref()?)))).collect();
        let walls: Vec<[Point; 2]> = s.elements.iter().zip(&outlines).filter(|(e, _)| e.does == Does::Line && matches!(&*e.look, "stone" | "building")).flat_map(|(_, p)| p.windows(2).map(|w| [w[0], w[1]])).collect();
        let marks = &plan.marks.marks;
        let known: Vec<_> = marks.iter().filter(|m| !m.raised).filter_map(|m| Some([m.x?, m.y?, m.z?])).collect();
        let ground = match &plan.survey {
            Some(s) => Ground::Survey(s.clone()),
            None => Ground::Known(Arc::new(Known::new(known.clone(), walls.clone()))),
        };
        let mut scene = Scene {
            at: s.elements.iter().enumerate().map(|(i, e)| (e.id.clone(), i)).collect(),
            photos: plan.photos.iter().enumerate().map(|(i, c)| (c.id.clone(), i)).collect(),
            lies: kept.iter().filter(|o| o.part.is_empty() && o.flat).map(|o| (o.id.clone(), o.clone())).collect(),
            loose: HashMap::new(),
            things: vec![],
            slabs: HashMap::new(),
            on: HashMap::new(),
            afloat: HashMap::new(),
            on_water: HashMap::new(),
            plan: plan.clone(),
            outlines,
            ground,
            walls,
            kept,
            stuffs: Stuffs::new(s.materials.clone()),
            eyes,
        };
        scene.loose = plan.photos.iter().filter(|c| scene.eyes.contains_key(&c.id)).map(|c| (c.id.clone(), scene.how_loose(c))).collect();
        let slabs = scene.raised();
        if plan.survey.is_none() {
            let known = scene.with_feet(known, &slabs);
            scene.ground = Ground::Known(Arc::new(Known::new(known, scene.walls.clone())));
        }
        scene.levels(&slabs);
        scene.waters();
        let stands: Vec<usize> = (0..s.elements.len()).filter(|&i| s.elements[i].does != Does::Ground && s.elements[i].look != "invisible").collect();
        let mut by: HashMap<&str, Vec<&Arc<Told>>> = HashMap::new();
        for o in &scene.kept {
            by.entry(&o.id).or_default().push(o);
        }
        let made: Vec<(usize, Vec<Thing>)> = stands.par_iter().map(|&i| (i, scene.thing(i, by.get(&*s.elements[i].id).map_or(&[], |v| v)))).collect();
        let k = agreement(made.iter().flat_map(|m| &m.1));
        let least = s.settings.plan_error_m;
        if k < 1. && scene.loose.values().any(|&v| v > least) {
            let read = |id: &str, things: &[Thing]| by.get(id).is_some_and(|o| o.iter().any(|o| o.reads.iter().flatten().any(|r| r.photo.is_some()))) || things.iter().any(|t| t.reads.iter().any(|r| r.photo.is_some()));
            let surer = scene.loose.iter().map(|(i, &v)| (i.clone(), v.min(least.max(k * v)))).collect();
            let had = std::mem::replace(&mut scene.loose, surer); // what no photo tells is not changed by how sure they are
            let things = made.into_par_iter().flat_map_iter(|(i, t)| if read(&s.elements[i].id, &t) { scene.thing(i, by.get(&*s.elements[i].id).map_or(&[], |v| v)) } else { t }).collect();
            drop((had, by));
            scene.things = things;
        } else {
            let things = made.into_iter().flat_map(|m| m.1).collect();
            drop(by);
            scene.things = things;
        }
        scene
    }

    fn set(&self) -> &Settings {
        &self.plan.site.settings
    }

    pub fn element(&self, t: &Thing) -> &Element {
        &self.plan.site.elements[t.element]
    }

    pub fn eye(&self, photo: &str) -> Option<&Camera> {
        self.eyes.get(photo)
    }

    fn photo_name<'a>(&'a self, id: &'a str) -> &'a str {
        self.photos.get(id).map_or(id, |&i| &self.plan.photos[i].name)
    }

    /// What was told of the whole of a thing.
    pub fn kept_of(&self, id: &str) -> Option<&Arc<Told>> {
        self.kept.iter().find(|o| o.id == id && o.part.is_empty())
    }

    /// The scene as the thing of this id stands in it: what lies whole on a slab, or on water that is deep, has its surface for ground.
    pub fn under(&self, id: &str) -> Under<'_> {
        Under { scene: self, plane: self.on.get(id).map(|v| &v.1), deep: self.afloat.get(id).copied().unwrap_or(0.) }
    }

    /// How far off a photo as a whole may be: as its marks are, and more when it has few of them. Two photos of one thing may then disagree
    /// by a metre, each clicked to the pixel.
    fn how_loose(&self, c: &Photo) -> f64 {
        let by: HashMap<&str, f64> = self.plan.marks.marks.iter().filter(|m| m.x.is_some()).filter_map(|m| Some((&*m.id, m.margin_m?))).collect();
        let mut all: Vec<f64> = c.marks.iter().filter_map(|p| by.get(&*p.mark).copied()).collect();
        all.sort_by(f64::total_cmp);
        all.get(all.len() / 2).map_or(self.set().plan_error_m, |m| m * (8. / all.len() as f64).max(1.))
    }

    /// The grounds that were told a height: slabs.
    fn raised(&self) -> Vec<usize> {
        let s = &self.plan.site;
        let told = |id: &str| self.kept.iter().any(|o| o.id == id && o.part.is_empty() && !o.flat && o.reads.iter().flatten().any(|r| r.what == What::Top));
        (0..s.elements.len()).filter(|&i| s.elements[i].does == Does::Ground && !matches!(&*s.elements[i].look, "water" | "steps" | "invisible") && told(&s.elements[i].id)).collect()
    }

    /// The last drawn of these slabs that holds this outline whole, up to its very edge.
    fn on_one(&self, slabs: impl DoubleEndedIterator<Item = usize>, ring: &[Point]) -> Option<usize> {
        slabs.rev().find(|&i| ring.iter().all(|&p| inside(&self.outlines[i], p) || near_ring(&self.outlines[i], p) < EDGE))
    }

    /// The feet clicked tell the ground too, on the side they are seen from; not those of what stands on a slab.
    fn with_feet(&self, mut known: Vec<[f64; 3]>, slabs: &[usize]) -> Vec<[f64; 3]> {
        let held: Vec<&String> = self.kept.iter().filter(|o| slabs.iter().any(|&i| self.plan.site.elements[i].id == o.id)).flat_map(|o| &o.carries).collect();
        for o in &self.kept {
            let Some(&i) = self.at.get(&o.id) else { continue };
            if !o.reads.iter().flatten().any(|r| r.what == What::Foot) || !slabs.is_empty() && (held.contains(&&o.id) || self.on_one(slabs.iter().copied(), &self.outlines[i]).is_some()) {
                continue;
            }
            let (own, e) = (o.shape.as_ref().map(|s| s.outline()), &self.plan.site.elements[i]);
            let segments = segments(e.does, own.as_deref().unwrap_or(&self.outlines[i]), o);
            for r in o.reads.iter().flatten().filter(|r| r.what == What::Foot) {
                let got = Under { scene: self, plane: None, deep: 0. }.read(r, &segments, false);
                if let (Some(z), Some([x, y]), Some(eye)) = (got.z, got.place, r.photo.as_ref().and_then(|p| self.eyes.get(p))) {
                    let d = one(dist([x, y], [eye.at[0], eye.at[1]]));
                    known.push([x + (eye.at[0] - x) * 0.15 / d, y + (eye.at[1] - y) * 0.15 / d, z]);
                }
            }
        }
        known
    }

    /// The grounds that have a level of their own, and what lies or stands whole on each. A slab may lie on another: its level counts from there.
    fn levels(&mut self, slabs: &[usize]) {
        let plan = self.plan.clone();
        let elements = &plan.site.elements;
        for &i in slabs {
            let (e, ring) = (&elements[i], self.outlines[i].clone());
            let placed = |s: &Scene, j: usize| s.slabs.get(&elements[j].id).is_some_and(|s| s.plane.is_some());
            if let Some(j) = self.on_one(slabs.iter().copied().filter(|&j| j < i && placed(self, j)), &ring) {
                let id = &elements[j].id;
                self.on.insert(e.id.clone(), (id.clone(), self.slabs[id].plane.clone().unwrap()));
            }
            let o = self.kept_of(&e.id).unwrap().clone();
            let slab = self.under(&e.id).slab(&ring, &o, &segments(e.does, o.shape.as_ref().map(|s| s.outline()).as_deref().unwrap_or(&ring), &o));
            if slab.plane.is_none() {
                self.on.remove(&e.id);
            }
            self.slabs.insert(e.id.clone(), slab);
        }
        let good: Vec<usize> = slabs.iter().copied().filter(|&i| self.slabs[&elements[i].id].plane.is_some()).collect();
        let told: HashMap<String, usize> = good.iter().flat_map(|&i| self.kept_of(&elements[i].id).unwrap().carries.iter().map(move |c| (c.clone(), i))).collect();
        for (n, e) in elements.iter().enumerate().filter(|_| !good.is_empty()) {
            if self.slabs.contains_key(&e.id) {
                continue;
            }
            let told = told.get(&e.id).copied().filter(|_| e.does != Does::Ground);
            if let Some(i) = told.or_else(|| self.on_one(good.iter().copied().filter(|&i| e.does != Does::Ground || i < n), &self.outlines[n])) {
                let id = &elements[i].id;
                self.on.insert(e.id.clone(), (id.clone(), self.slabs[id].plane.clone().unwrap()));
            }
        }
    }

    /// What lies on a water that is below its bank.
    fn waters(&mut self) {
        let plan = self.plan.clone();
        let elements = &plan.site.elements;
        let water: Vec<(usize, f64)> = elements.iter().enumerate().filter(|(_, e)| e.look == "water").filter_map(|(i, e)| Some((i, self.lies.get(&e.id)?.deep_m?))).collect();
        for (n, e) in elements.iter().enumerate() {
            for &(i, deep) in &water {
                let w = &elements[i];
                if n == i || e.does == Does::Line || e.look == "water" && e.thing.is_none() {
                    continue; // two waters side by side are not one on the other, but a sheet of water may be laid on one
                }
                let slab = self.on.get(&e.id).map(|v| &v.0);
                if slab.is_some() && w.does == Does::Ground && slab != self.on.get(&w.id).map(|v| &v.0) {
                    continue; // a slab over that water carries it
                }
                let on = self.outlines[n].iter().filter(|p| inside(&self.outlines[i], **p)).count();
                let all = self.outlines[n].len();
                if on == all {
                    self.afloat.insert(e.id.clone(), deep);
                    self.on_water.insert(e.id.clone(), format!("on the water of {}, {deep} m below the bank", w.name));
                } else if on > 0 && !self.afloat.contains_key(&e.id) && e.thing.is_some() {
                    self.on_water.insert(e.id.clone(), format!("goes beyond the water of {} ({} of its {all} points): it stands on the bank, not {deep} m lower on the water", w.name, all - on));
                }
            }
        }
    }

    /// What the plan or the marks of a thing already tell of its top: a known height, or their top clicked in photos.
    pub fn of_marks(&self, i: usize) -> Vec<Read> {
        let (e, ring) = (&self.plan.site.elements[i], &self.outlines[i]);
        let read = |from: String| Read { what: What::Top, photo: None, image: None, at: None, metres: None, sure_m: None, px: None, panes: None, inset_m: None, colour: None, frame_colour: None, from: Some(from) };
        if let Some(m) = e.height_m.filter(|m| *m != 0.) {
            return vec![Read { metres: Some(m), ..read("the plan".into()) }];
        }
        let middle = match &e.shape {
            crate::plane::Shape::Ellipse(s) => Some([s.x, s.y]),
            _ => None,
        };
        let close = |ring: &[Point], p: Point| ring.iter().any(|&q| dist(p, q) < 0.12);
        let rank = |d: Does| STANDS.iter().position(|s| *s == d);
        let mut out = vec![];
        for m in self.plan.marks.marks.iter().filter(|m| !m.raised) {
            let Some(p) = m.place() else { continue };
            if !close(ring, p) && !middle.is_some_and(|c| dist(c, p) < 0.12) {
                continue;
            }
            // the corner of a bed at the post of a fence: its top is that of the fence
            if self.plan.site.elements.iter().zip(&self.outlines).any(|(q, other)| q.look != "invisible" && rank(q.does) < rank(e.does) && rank(q.does).is_some() && close(other, p)) {
                continue;
            }
            if let Some(t) = self.plan.marks.ties.iter().find(|t| t.kind == "tall" && t.metres.is_some() && t.marks.contains(&m.id)) {
                return vec![Read { metres: t.metres, sure_m: Some(t.sure_m.unwrap_or(self.set().tie_error_m)), ..read(format!("known height of {}", m.name)) }];
            }
            for c in self.plan.photos.iter().filter(|c| self.eyes.contains_key(&c.id)) {
                for k in c.marks.iter().filter(|k| k.mark == m.id && k.at.as_deref() == Some("top")) {
                    out.push(Read { photo: Some(c.id.clone()), image: Some(Clicked::One(k.image)), at: Some(p), ..read(format!("top of {}", m.name)) });
                }
            }
        }
        out
    }

    fn thing(&self, i: usize, own: &[&Arc<Told>]) -> Vec<Thing> {
        let e = &self.plan.site.elements[i];
        let under = self.under(&e.id);
        let parts: Vec<Thing> = own.iter().filter(|o| !o.part.is_empty()).flat_map(|o| under.part(i, o)).collect();
        let mut plain = own.iter().find(|o| o.part.is_empty()).map_or_else(|| Arc::new(Told { id: e.id.clone(), ..Told::default() }), |o| (*o).clone());
        let mut crown = None;
        if plain.reads.as_ref().is_none_or(Vec::is_empty) {
            // a trunk goes up to its crown
            crown = parts.iter().find(|t| t.form == Some(Form::Round) && t.under.is_some());
            if let Some(c) = crown {
                let read = Read { what: What::Top, photo: None, image: None, at: None, metres: Some((c.under.unwrap() - c.ground).max(0.1)), sure_m: c.margins.under, px: None, panes: None, inset_m: None, colour: None, frame_colour: None, from: Some("the leaves over it".into()) };
                plain = Arc::new(Told { reads: Some(vec![read]), ..(*plain).clone() });
            }
        }
        let mut out = under.part(i, &plain);
        if crown.is_some_and(|c| c.state == State::Doubtful) {
            for t in &mut out {
                (t.state, t.why) = (State::Doubtful, Some("it goes up to its leaves, which are doubtful".into()));
            }
        }
        out.extend(parts);
        out
    }

    /// How far off the plan may be there: the margin of the mark it stands on, else what a plan is good to.
    fn place_margin(&self, p: Point) -> f64 {
        let on = self.plan.marks.marks.iter().filter(|m| m.place().is_some_and(|q| dist(p, q) < 0.3)).filter_map(|m| m.margin_m);
        on.reduce(f64::min).unwrap_or(self.set().plan_error_m)
    }
}

/// The segments of the plan a click on a thing may be on: its middle when it is slender or round.
fn segments(does: Does, ring: &[Point], o: &Told) -> Vec<Side> {
    let line = does == Does::Line && o.part.is_empty();
    if o.form == Some(Form::Round) || !line && slender(does, ring) {
        return vec![(mean(ring), mean(ring))];
    }
    sides(ring).take(ring.len() - usize::from(line)).collect()
}

/// How far apart the photos really read the same heights, for what their margins allow: 1 is as expected, less is better. Told by many
/// things together: two photos may agree by luck.
fn agreement<'a>(things: impl Iterator<Item = &'a Thing>) -> f64 {
    let (mut off, mut n) = (0., 0);
    for t in things.filter(|t| t.form != Some(Form::Round)) {
        let mut of: Vec<(What, Vec<(&str, Vec<&Reading>)>)> = vec![];
        for r in t.reads.iter().filter(|r| r.z.is_some() && r.what != What::Foot && r.from.is_none()) {
            let Some(photo) = &r.photo else { continue }; // the tops of marks held the photos: they agree by construction
            let i = of.iter().position(|o| o.0 == r.what).unwrap_or_else(|| { of.push((r.what, vec![])); of.len() - 1 });
            match of[i].1.iter_mut().find(|p| p.0 == photo) {
                Some(p) => p.1.push(r),
                None => of[i].1.push((photo, vec![r])),
            }
        }
        for (_, photos) in of {
            let all: Vec<(f64, f64)> = photos.iter().map(|(_, r)| (r.iter().map(|r| if t.follows { r.above } else { r.z.unwrap() }).sum::<f64>() / r.len() as f64, r.iter().map(|r| r.margin).fold(f64::INFINITY, f64::min))).collect();
            let z = all.iter().map(|(v, m)| v / m / m).sum::<f64>() / all.iter().map(|(_, m)| 1. / m / m).sum::<f64>();
            off += all.iter().map(|(v, m)| ((v - z) / m).powi(2)).sum::<f64>();
            n += all.len() - 1;
        }
    }
    if n >= AGREED { (off / n as f64).sqrt() } else { 1. }
}

impl Under<'_> {
    pub fn ground(&self, x: f64, y: f64) -> f64 {
        self.plane.map_or_else(|| self.scene.ground.at(x, y), |p| p.at(x, y)) - self.deep
    }

    /// One reading: its place, its height and its margin. `soft`: leaves, whose edge is a matter of taste.
    fn read(&self, r: &Read, segments: &[Side], soft: bool) -> Reading {
        let (s, set) = (self.scene, self.scene.set());
        let base = Reading { what: r.what, photo: r.photo.clone(), place: None, beside: 0., z: None, above: 0., margin: 0., from: r.from.clone(), lost: None };
        if let Some(m) = r.metres {
            return Reading { photo: None, place: r.at, above: m, margin: r.sure_m.unwrap_or(set.mark_height_margin_m), ..base };
        }
        let id = r.photo.as_deref().unwrap_or("");
        let (Some(eye), Some(Clicked::One(uv))) = (s.eyes.get(id), r.image) else {
            return Reading { lost: Some("this photo has no place any more"), ..base };
        };
        let (q, square, beside) = r.at.map_or_else(|| hit(eye, uv, segments), |at| (at, 1., 0.));
        let (far, d) = (dist(q, [eye.at[0], eye.at[1]]), eye.sight(uv));
        let rise = d[2] / d[0].hypot(d[1]).max(1e-9);
        let (z, px) = (eye.at[2] + rise * far, 2. * r.px.unwrap_or(set.photo_click_share * eye.size[0].max(eye.size[1])));
        let of = [px * far.max(0.1) * (1. + rise * rise) / eye.focal, rise * s.place_margin(q) / square.max(0.2), s.loose[id], if soft { set.leaves_m } else { 0. }];
        let above = z - self.ground(q[0], q[1]);
        if above.abs() > TALLEST {
            return Reading { lost: Some("the sight of this click passes nowhere near it"), ..base };
        }
        Reading { place: Some(q.map(mm)), beside: round(beside, 2), z: Some(z), above, margin: of.iter().map(|v| v * v).sum::<f64>().sqrt(), ..base }
    }

    /// The top of a slab, from what was told or clicked of it.
    fn slab(&self, ring: &[Point], o: &Told, segments: &[Side]) -> Slab {
        let mut reads: Vec<Reading> = o.reads.iter().flatten().filter(|r| r.what == What::Top).map(|r| self.read(r, segments, false)).collect();
        let place_by_place = |r: &Reading| r.photo.is_none() && r.place.is_some();
        let each = reads.iter().any(place_by_place); // heights told place by place hold before all that was read
        if each {
            reads.retain(place_by_place);
        }
        let ground = median(ring.iter().map(|p| self.ground(p[0], p[1])).collect());
        let lost = reads.first().and_then(|r| r.lost);
        reads.retain(|r| r.lost.is_none());
        if reads.is_empty() {
            return Slab { plane: None, margin: 0., step: (0., 0.), why: lost };
        }
        for r in &mut reads {
            r.z = Some(match r.place {
                Some([x, y]) if each => self.ground(x, y) + r.above,
                _ => r.z.unwrap_or(ground + r.above),
            });
        }
        let (z, mut margin, worst) = together(&reads.iter().collect::<Vec<_>>(), |r| r.z.unwrap());
        let mut plane = Plane { flat: [0., 0., z], bent: vec![] };
        let placed: Vec<[f64; 3]> = reads.iter().filter_map(|r| r.place.map(|p| [p[0], p[1], r.z.unwrap()])).collect();
        let tilt = worst.and_then(|_| Plane::nearest(&placed));
        let least = reads.iter().map(|r| r.margin).fold(f64::INFINITY, f64::min);
        if let Some(tilt) = &tilt {
            let mut m: Vec<f64> = reads.iter().map(|r| r.margin).collect();
            m.sort_by(|a, b| b.total_cmp(a));
            let (lo, hi) = reads.iter().map(|r| r.z.unwrap()).fold((f64::INFINITY, f64::NEG_INFINITY), |(a, b), v| (a.min(v), b.max(v)));
            if each || hi - lo > 2. * m[0].hypot(m[1]) {
                // its clicks tell a slope, more than they may be off
                plane = tilt.clone();
                margin = placed.iter().map(|p| (tilt.at(p[0], p[1]) - p[2]).abs()).fold(least, f64::max);
            }
        }
        if each {
            // no plane may go through all: the top is bent just enough to
            reads.sort_by(|a, b| along_ring(ring, a.place.unwrap()).total_cmp(&along_ring(ring, b.place.unwrap())));
            if let Some(tilt) = &tilt {
                let mut bent = vec![];
                let mut add = |p: Point, z: f64, level: bool| bent.push((p, z - tilt.at(p[0], p[1]), level));
                for (i, r) in reads.iter().enumerate() {
                    let (p, next) = (r.place.unwrap(), &reads[(i + 1) % reads.len()]);
                    add(p, r.z.unwrap(), r.above == 0.);
                    if r.above == 0. && next.above == 0. {
                        // between two places level with the ground it is so all along, whatever the ground does there
                        for q in between(ring, p, next.place.unwrap()) {
                            add(q, self.ground(q[0], q[1]), true);
                        }
                    }
                }
                if bent.iter().any(|b| b.1.abs() > 0.0005) {
                    plane.bent = bent;
                }
            }
            margin = least;
        }
        let steps = ring.iter().copied().chain(reads.iter().filter(|_| each).filter_map(|r| r.place)).map(|[x, y]| plane.at(x, y) - self.ground(x, y));
        let step = steps.fold((f64::INFINITY, f64::NEG_INFINITY), |(a, b), v| (a.min(v), b.max(v)));
        let clicked = reads[0].photo.is_some();
        let single = clicked && reads.iter().all(|r| r.photo == reads[0].photo);
        let why = if single { Some("read in one photo only: nothing checks it") } else { (clicked && margin > (z - ground).abs()).then_some("its clicks are less sure than the step is high: tell heights_at, or height_m, as measured on site") };
        Slab { plane: Some(plane), margin, step, why }
    }

    fn part(&self, i: usize, o: &Arc<Told>) -> Vec<Thing> {
        let (s, set) = (self.scene, self.scene.set());
        let e = &s.plan.site.elements[i];
        let mut ring = o.shape.as_ref().map_or_else(|| s.outlines[i].clone(), |p| p.outline());
        let (line, form) = (e.does == Does::Line && o.part.is_empty(), o.form.unwrap_or(Form::Flat));
        let middle = mean(&ring);
        let has_reads = o.reads.as_ref().is_some_and(|r| !r.is_empty());
        let segments = segments(e.does, &ring, o);
        let clicked = || o.reads.iter().flatten();
        let foot: Vec<Reading> = clicked().filter(|r| r.what == What::Foot).map(|r| self.read(r, &segments, false)).filter(|r| r.z.is_some()).collect();
        // of a wall that holds the ground, its lower side; not the mean: one corner may be over an edge
        let ground = if !foot.is_empty() && line { foot.iter().map(|r| r.z.unwrap()).sum::<f64>() / foot.len() as f64 } else { median(ring.iter().map(|p| self.ground(p[0], p[1])).collect()) };
        let mut base = Thing {
            element: i,
            id: e.id.clone(),
            name: e.name.clone(),
            part: o.part.clone(),
            does: e.does,
            look: e.look.clone(),
            told: o.clone(),
            form: (has_reads || o.form.is_some()).then_some(form),
            points: ring.clone(),
            ground,
            low: None,
            high: None,
            under: None,
            follows: false,
            ridge: None,
            up: None,
            margins: Margins::default(),
            state: State::Missing,
            why: None,
            lies: false,
            reads: vec![],
        };
        if o.flat {
            return vec![Thing { form: Some(Form::Flat), low: Some(ground), high: Some(ground), follows: true, margins: Margins { low: Some(0.05), high: Some(0.05), under: None }, state: State::Done, lies: true, ..base }];
        }
        let mut reads: Vec<Read> = clicked().filter(|r| !r.what.opening()).cloned().collect();
        let taken_off = o.reads.as_ref().is_some_and(Vec::is_empty) && e.height_m.is_none_or(|m| m == 0.); // an empty list was taken off on purpose
        if reads.is_empty() && o.part.is_empty() && !taken_off {
            reads = s.of_marks(i);
        }
        let round = form == Form::Round;
        if round {
            ring = self.round(o, middle, ring);
            base.points = ring.clone();
        }
        let read = |of: &dyn Fn(What) -> bool| reads.iter().filter(|r| of(r.what)).map(|r| self.read(r, &segments, round)).collect::<Vec<_>>();
        let mut low = read(&|w| matches!(w, What::Top | What::Low) || round && w == What::High);
        let mut under = read(&|w| w == What::Under);
        let high: Vec<&Read> = reads.iter().filter(|r| r.what == What::High).collect();
        let lost: Vec<Reading> = low.iter().chain(&under).filter(|r| r.lost.is_some()).cloned().collect();
        low.retain(|r| r.lost.is_none());
        under.retain(|r| r.lost.is_none());
        let pitched = matches!(form, Form::Gable | Form::Hip);
        if low.is_empty() && !(pitched && !high.is_empty()) {
            return vec![Thing { why: Some(lost.first().and_then(|r| r.lost).unwrap_or("its height was read in no photo").into()), reads: lost, ..base }];
        }
        // a fence follows the ground, a wall may be level: what the readings agree on best, when they are apart enough to tell
        let mut follows = form == Form::Flat && (e.look == "leaves" || line && !matches!(&*e.look, "stone" | "building"));
        let seen: Vec<&Reading> = low.iter().filter(|r| r.z.is_some()).collect();
        if seen.len() > 1 && form == Form::Flat && seen.iter().any(|a| seen.iter().any(|b| dist(a.place.unwrap(), b.place.unwrap()) > 2.)) {
            let spread = |key: &dyn Fn(&Reading) -> f64| {
                let (a, b) = seen.iter().map(|r| key(r)).fold((f64::INFINITY, f64::NEG_INFINITY), |(a, b), v| (a.min(v), b.max(v)));
                b - a
            };
            let (z, above) = (spread(&|r| r.z.unwrap()), spread(&|r| r.above));
            if (z - above).abs() > 0.1 {
                follows = above < z;
            }
        }
        for r in low.iter_mut().chain(&mut under) {
            r.z = r.z.or(Some(ground + r.above));
        }
        let off = foot.iter().map(|r| (r.z.unwrap() - ground).abs()).fold(0., f64::max);
        let mut unsure = None;
        let half = if segments.len() == 1 { ring.iter().map(|&p| dist(middle, p)).fold(0., f64::max) } else { 0. }; // read over its middle: its sides are that far
        if !round {
            let high: Vec<Reading> = high.iter().map(|r| self.read(r, &segments, false)).collect();
            if let Some(r) = low.iter().chain(&under).chain(&high).find(|r| r.beside > ASIDE + half + r.margin) {
                unsure = Some(format!("{} was clicked {:.1} m beside it in {}: on another thing, or its outline is not where it stands. If the click is right, give its place on the plan too (at)", r.what.name(), r.beside, s.photo_name(r.photo.as_deref().unwrap_or(""))));
            }
        }
        if off > foot.iter().map(|r| r.margin).fold(set.height_sure_m, f64::max) && ring.iter().all(|&a| ring.iter().all(|&b| dist(a, b) < 2.)) {
            unsure = Some(format!("its foot was clicked {off:.2} m off the ground there: what hides it was taken for it, perhaps"));
        }
        let mut out = Thing { follows, form: Some(form), reads: low.iter().chain(&under).chain(&foot).cloned().collect(), why: unsure, ..base };
        let mut worst = None;
        if !low.is_empty() {
            let (v, m, w) = together(&low.iter().collect::<Vec<_>>(), |r| if follows { r.above } else { r.z.unwrap() });
            (out.low, out.margins.low, worst) = (Some(if follows { ground + v } else { v }), Some(m), w);
        }
        if !under.is_empty() {
            let (v, m, w) = together(&under.iter().collect::<Vec<_>>(), |r| r.z.unwrap());
            (out.under, out.margins.under) = (Some(v), Some(m));
            worst = worst.or(w);
        }
        let all = match form {
            Form::Flat | Form::Round => {
                (out.high, out.margins.high) = (out.low, out.margins.low);
                if round && !o.part.is_empty() && o.shape.is_none() && !reads.iter().any(|r| r.what == What::Sides) {
                    out.why = Some("how wide it is was clicked in no photo: give its sides".into());
                }
                vec![out]
            }
            Form::Lean => vec![self.lean(out, &low, &high)],
            Form::Gable | Form::Hip => self.pitched(out, &low, &high),
        };
        all.into_iter().map(|t| self.judged(t, worst.as_ref())).collect()
    }

    /// The outline of a crown: as wide as its two sides show it, round its trunk.
    fn round(&self, o: &Told, middle: Point, ring: Vec<Point>) -> Vec<Point> {
        let wide: Vec<f64> = o.reads.iter().flatten().filter(|r| r.what == What::Sides).filter_map(|r| {
            let (eye, Some(Clicked::Two([a, b]))) = (self.scene.eyes.get(r.photo.as_ref()?)?, r.image) else { return None };
            Some(dist(a, b) * dist(middle, [eye.at[0], eye.at[1]]) / eye.focal)
        }).collect();
        if wide.is_empty() {
            return ring;
        }
        let d = round(wide.iter().sum::<f64>() / wide.len() as f64, 2);
        crate::plane::Shape::Ellipse(crate::plane::Sides { x: middle[0], y: middle[1], length_m: d, width_m: d, angle_deg: 0. }).outline()
    }

    /// One slope: which way it goes up is told by where its low and its high edge were clicked.
    fn lean(&self, mut out: Thing, low: &[Reading], high: &[&Read]) -> Thing {
        let ring = out.points.clone();
        let (all, (u, v)) = (sides(&ring).collect::<Vec<_>>(), axes(&ring));
        let high: Vec<Reading> = high.iter().map(|r| self.read(r, &all, false)).filter(|r| r.lost.is_none()).collect();
        out.reads.extend(high.iter().cloned());
        if high.is_empty() {
            return out;
        }
        let cost = |d: Point| {
            let (a, b) = along(&ring, d);
            let at = |r: &Reading| r.place.map(|p| p[0] * d[0] + p[1] * d[1]);
            low.iter().filter_map(at).map(|v| v - a).sum::<f64>() / low.len().max(1) as f64 + high.iter().filter_map(at).map(|v| b - v).sum::<f64>() / high.len() as f64
        };
        let mut ways: Vec<(f64, Point)> = [u, v, [-u[0], -u[1]], [-v[0], -v[1]]].into_iter().map(|d| (cost(d), d)).collect();
        ways.sort_by(|a, b| a.0.total_cmp(&b.0));
        (out.high, out.margins.high) = if high[0].z.is_some() {
            let (z, m, _) = together(&high.iter().filter(|r| r.z.is_some()).collect::<Vec<_>>(), |r| r.z.unwrap());
            (Some(z), Some(m))
        } else {
            (Some(out.ground + high[0].above), Some(high[0].margin))
        };
        let d = ways[0].1;
        let (a, b) = along(&ring, d);
        if ways[1].0 - ways[0].0 < 0.15 * (b - a) {
            out.why = Some("its two edges are at one height: is it flat? If not, which way it slopes is not told: click its low and its high edge again, near the middle of each".into());
        } else if !low.iter().any(|a| high.iter().any(|b| a.photo == b.photo)) {
            out.why = Some("no photo shows both its low and its high edge: two photos loosely placed make a slope out of nothing. Click both in one photo".into());
        }
        out.up = Some(d.map(|v| round(v, 4)));
        out
    }

    /// Two slopes, or four: a ridge on each wing. A height clicked on a ridge goes to the wing whose ridge it is on; a wing that has none has
    /// the slope of the others.
    fn pitched(&self, out: Thing, low: &[Reading], high: &[&Read]) -> Vec<Thing> {
        let (hip, way) = (out.form == Some(Form::Hip), out.told.ridge.clone());
        let mut all: Vec<(Thing, Vec<Reading>)> = wings(&out.points).iter().map(|q| {
            let points = turned(q, way.as_deref().unwrap_or("long") == "long");
            (Thing { ridge: Some(ridge(&points, hip)), points, ..out.clone() }, vec![])
        }).collect();
        if way.is_none() && !high.is_empty() && all.len() == 1 {
            // both ways are tried on what was clicked: eaves along the ridge, tops on it
            let mut tried: Vec<_> = [("long", true), ("short", false)].into_iter().map(|(name, long)| {
                let t = turned(&all[0].0.points, long);
                let r = ridge(&t, hip);
                let tops: Vec<Reading> = high.iter().map(|h| self.top(h, r)).collect();
                let mut off: Vec<f64> = tops.iter().filter(|r| r.photo.is_some() && r.lost.is_none()).map(|r| r.beside).collect();
                off.extend(low.iter().filter_map(|r| r.place).map(|p| near(&[t[0], t[1]], p).min(near(&[t[2], t[3]], p))));
                let (a, b) = tops.iter().filter_map(|r| r.z).fold((f64::INFINITY, f64::NEG_INFINITY), |(a, b), v| (a.min(v), b.max(v)));
                (off.iter().sum::<f64>() / off.len().max(1) as f64 + (b - a).max(0.) + if long { 0. } else { 0.1 }, name, t, r)
            }).collect();
            tried.sort_by(|a, b| a.0.total_cmp(&b.0));
            let unclear = tried[1].0 - tried[0].0 < 0.3;
            let (_, name, points, r) = tried.swap_remove(0);
            let t = &mut all[0].0;
            (t.points, t.ridge) = (points, Some(r));
            if unclear {
                t.why = Some(format!("the ridge is taken along the {name} side: the clicks do not tell; say ridge long or short"));
            }
        }
        let mut ways: Vec<Vec<(Reading, usize)>> = vec![];
        for r in high {
            let on: Vec<_> = all.iter().enumerate().map(|(i, t)| (self.top(r, t.0.ridge.unwrap()), i)).filter(|q| q.0.lost.is_none()).collect();
            let close = on.iter().map(|q| q.0.beside).fold(f64::INFINITY, f64::min);
            let on: Vec<_> = on.into_iter().filter(|q| q.0.beside <= close + 0.3).collect();
            if !on.is_empty() {
                ways.push(on);
            }
        }
        let across = |t: &Thing| dist(t.points[1], t.points[2]);
        let mut choice = vec![0; ways.len()];
        if ways.iter().map(|w| w.len() as f64).product::<f64>() <= 256. {
            // wings of one house have about the same slope, and one height for each ridge
            let odd = |choice: &[usize]| {
                let (mut apart, mut steep) = (0., (f64::INFINITY, f64::NEG_INFINITY));
                for (i, (t, _)) in all.iter().enumerate() {
                    let z: Vec<f64> = choice.iter().zip(&ways).map(|(&k, w)| &w[k]).filter(|q| q.1 == i).filter_map(|q| q.0.z).collect();
                    if z.is_empty() {
                        continue;
                    }
                    apart += z.iter().copied().fold(f64::NEG_INFINITY, f64::max) - z.iter().copied().fold(f64::INFINITY, f64::min);
                    if let Some(low) = t.low {
                        let s = (z.iter().sum::<f64>() / z.len() as f64 - low) / across(t);
                        steep = (steep.0.min(s), steep.1.max(s));
                    }
                }
                apart + 3. * (steep.1 - steep.0).max(0.)
            };
            let (mut now, mut best) = (choice.clone(), odd(&choice));
            loop {
                // the last one turns first
                let Some(k) = (0..now.len()).rev().find(|&k| now[k] + 1 < ways[k].len()) else { break };
                now[k] += 1;
                now[k + 1..].fill(0);
                let v = odd(&now);
                if v < best {
                    (best, choice) = (v, now.clone());
                }
            }
        }
        for (k, mut w) in choice.into_iter().zip(ways) {
            let (r, i) = w.swap_remove(k);
            all[i].1.push(r);
        }
        let several = all.len() > 1;
        for (n, (t, tops)) in all.iter_mut().enumerate() {
            t.reads.extend(tops.iter().cloned());
            if several {
                t.part = format!("wing {}", n + 1);
            }
            if !tops.is_empty() {
                let ground = t.ground;
                let (z, m, _) = together(&tops.iter().collect::<Vec<_>>(), |r| r.z.unwrap_or(ground + r.above));
                (t.high, t.margins.high) = (Some(z), Some(m));
            }
        }
        let known = all.iter().map(|a| &a.0).find(|t| t.high.is_some() && t.low.is_some());
        let slope = known.map(|t| ((t.high.unwrap() - t.low.unwrap()) / one(across(t) / 2.), t.margins.high, t.part.clone()));
        let mut out: Vec<Thing> = all.into_iter().map(|a| a.0).collect();
        for t in out.iter_mut().filter(|t| t.high.is_none()) {
            if let (Some((s, m, part)), Some(low)) = (&slope, t.low) {
                t.high = Some(low + s * across(t) / 2.);
                t.margins.high = m.map(|m| 2. * m);
                t.why = Some(format!("its ridge was clicked in no photo: taken with the slope of {part}"));
            }
        }
        out
    }

    /// A click on a ridge: where the sight crosses it, or its closest end when the photo looks along it, as at a gable. The roof goes a little
    /// beyond the wall, by nobody knows how much: this is counted in the margin.
    fn top(&self, r: &Read, [a, b]: [Point; 2]) -> Reading {
        let eye = r.photo.as_ref().and_then(|p| self.scene.eyes.get(p));
        let (Some(eye), Some(Clicked::One(uv)), None, None) = (eye, r.image, r.metres, r.at) else {
            return self.read(r, &[(a, b)], false);
        };
        let out = self.scene.set().roof_over_m;
        let k = out / one(dist(a, b));
        let longer = [(mid(a, b, -k), mid(a, b, 1. + k))];
        let (_, square, beside) = hit(eye, uv, &longer);
        if square > 0.35 && beside == 0. {
            return self.read(r, &longer, false);
        }
        let [dx, dy, dz] = eye.sight(uv);
        let n = dx.hypot(dy).max(1e-9);
        let from = [eye.at[0], eye.at[1]];
        let key = |p: Point| (round(((p[0] - from[0]) * dy - (p[1] - from[1]) * dx).abs() / n, 1), dist(p, from));
        let end = if key(b) < key(a) { b } else { a };
        let got = self.read(&Read { at: Some(end), ..r.clone() }, &[], false);
        Reading { beside: key(end).0, margin: got.margin.hypot(dz / n * out / 2.), ..got }
    }

    /// Whether its heights can be relied on, and why not.
    fn judged(&self, mut t: Thing, worst: Option<&Reading>) -> Thing {
        let (s, set) = (self.scene, self.scene.set());
        let round = t.form == Some(Form::Round);
        let sure = if round || t.reads.iter().any(|r| r.from.as_deref() == Some("the leaves over it")) { set.leaves_m * 1.5 } else { set.height_sure_m };
        let (read, mut off) = (t.margins.most(), 0.);
        if t.reads.iter().any(|r| r.z.is_some() && r.photo.is_some()) || t.reads.iter().any(|r| r.z.is_some()) {
            // above a ground which is not better known. Nobody sees the ground under it: its middle is told by its corners, the less the more they differ
            let n = t.points.len() as f64;
            let slope = if t.follows || t.points.len() < 2 { 0. } else {
                let z: Vec<f64> = t.points.iter().map(|p| self.ground(p[0], p[1])).collect();
                let m = z.iter().sum::<f64>() / n;
                (z.iter().map(|z| (z - m).powi(2)).sum::<f64>() / (n - 1.) / n).sqrt()
            };
            off = (t.points.iter().map(|p| s.ground.margin(p[0], p[1])).sum::<f64>() / n).hypot(slope);
            for m in t.margins.all().into_iter().flatten() {
                *m = m.hypot(off);
            }
        }
        let mut need = vec![];
        for (k, v) in [("low", t.low), ("high", t.high)] {
            if v.is_none() {
                need.push(k);
            }
        }
        if t.under.is_none() && (t.does == Does::Covered || round) {
            need.push("under");
        }
        let mut seen: Vec<(What, &str, bool)> = vec![]; // whether a second photo shows it
        for r in t.reads.iter().filter(|r| r.what != What::Foot) {
            let (Some(p), what) = (r.photo.as_deref(), if r.what == What::Top { What::Low } else { r.what }) else { continue };
            match seen.iter_mut().find(|v| v.0 == what) {
                Some(v) => v.2 |= v.1 != p,
                None => seen.push((what, p, false)),
            }
        }
        let single: Vec<What> = seen.iter().filter(|v| !v.2).map(|v| v.0).collect();
        let wide = t.margins.most();
        let level = matches!(t.form, Some(Form::Flat | Form::Round));
        let apart = |what: What| {
            let (a, b) = t.reads.iter().filter(|r| r.what == what && r.z.is_some()).map(|r| if t.follows { r.above } else { r.z.unwrap() }).fold((f64::INFINITY, f64::NEG_INFINITY), |(a, b), v| (a.min(v), b.max(v)));
            (b - a).max(0.)
        };
        let why = if !need.is_empty() {
            Some(format!("{} not read yet", need.join(" and ")))
        } else if t.why.is_some() {
            t.why.take()
        } else if let Some((w, photo)) = worst.and_then(|w| Some((w, w.photo.as_ref()?))).filter(|(w, _)| wide > sure && apart(w.what) > sure) {
            let more = if t.form == Some(Form::Flat) && matches!(t.does, Does::Enclosed | Does::Covered) { ". Keep them all if its top looks level (rows of bricks, windows): the ground slopes there more than the marks tell, and the middle is the best there is. Only if one photo shows one side of the top lower is it a lean" } else { "" };
            Some(format!("its readings disagree: {} in {} is the farthest from the others{more}", w.what.name(), s.photo_name(photo)))
        } else if wide > sure {
            let more = if read <= sure {
                format!("the ground under it is, being known to {off:.2} m there or sloping. Click its foot where it is seen, at several corners")
            } else if t.reads.iter().any(|r| r.photo.as_ref().and_then(|p| s.loose.get(p)).is_some_and(|&v| v > sure)) {
                "its photos agree, but the marks place them no better than that".into()
            } else {
                "a closer photo is needed".into()
            };
            Some(format!("good to {wide:.2} m only: {more}"))
        } else if !single.is_empty() {
            let names: Vec<_> = single.iter().map(|w| if *w == What::Low && level { "top" } else { w.name() }).collect();
            let more = if single == [What::High] && !t.part.is_empty() { ". Each wing has its own ridge: click it in two photos" } else { "" };
            Some(format!("{} read in one photo only: nothing checks it{more}", names.join(" and ")))
        } else {
            None
        };
        t.state = if t.low.is_none() || t.high.is_none() { State::Missing } else if why.is_some() { State::Doubtful } else { State::Done };
        t.why = why;
        t
    }
}

/// Whether the outline of a roof goes beyond the walls it covers.
pub fn larger(over: &[Point], ring: &[Point]) -> bool {
    area(over).abs() >= area(ring).abs()
}
