//! The plan in 3D, as what there is to draw: the ground, what lies on it, then each thing, in the colours of the plan. A thing whose height
//! nobody read lies on the ground as its outline.
use crate::{
    camera::Place,
    faces::{Faces, Kind, normal},
    land::Plane,
    materials::{Stuff, Stuffs, hex, rgb},
    paint,
    plane::{Point, area, core, crosses, dist, inside, mean, near_ring, sides, touches},
    scene::{Scene, State, Thing},
    shapes::{hooped, stones, within},
    site::{Does, Element, Form},
    terrain::{Line, Terrain, Triangle, dry},
};
use rayon::prelude::*;
use serde_json::{Value, json};
use std::{collections::{BTreeSet, HashMap, HashSet}, sync::Arc};

const RANK: [Does; 7] = [Does::Ground, Does::Movable, Does::GoAround, Does::Covered, Does::Closed, Does::Enclosed, Does::Line]; // what is drawn over what, as on the plan
const CLEAR: f64 = 0.7; // water over its bed: how much of its colour stays
const LEVEL: f64 = 0.005; // metres: a slab less high above what is beside it has no edge there
const SEAM: f64 = 0.02; // metres: two grounds closer than this touch

/// [fill, outline] of each look.
fn colours(look: &str) -> [&'static str; 2] {
    match look {
        "paper" => ["#fbfcfa", "#e3e8df"],
        "building" => ["#cdbba5", "#5b4a3a"],
        "wood" | "timber" => ["#c39a66", "#7a5226"],
        "mesh" => ["#dfe3e6", "#7d8790"],
        "leaves" => ["#6ea765", "#33692f"],
        "grass" => ["#cfe6b8", "#a9cf8a"],
        "gravel" => ["#e6e0d2", "#c4bba6"],
        "gravel_dark" => ["#7b7e81", "#565a5d"],
        "paving" => ["#d6d6da", "#a9a9b0"],
        "water" => ["#a9d4ee", "#5f9fc8"],
        "earth" => ["#b79a7b", "#7e6447"],
        "asphalt" => ["#b9bdc0", "#8b9095"],
        "concrete" => ["#dbdad4", "#aeada6"],
        "setts" => ["#d0c1b7", "#9d8a7e"],
        "stone" => ["#c4c5bc", "#8f9187"],
        "steps" => ["#c9c8bf", "#8f9187"],
        "logs" => ["#b98f62", "#6d4a26"],
        "crops" => ["#b0967a", "#4f7a3f"],
        "metal" => ["#aeb8c0", "#6d7881"],
        "glass" => ["#d9e2e1", "#7fa5a5"],
        "tarp" => ["#e9ecee", "#a3abb0"],
        "bark" => ["#7b6a58", "#4a3f34"],
        "panel" => ["#5d6f82", "#33414f"],
        "pane" => ["#8fa9b8", "#4c5a63"],
        "frame" => ["#f0f0ec", "#8b8b85"],
        "frosted" => ["#dde4e0", "#98a39d"],
        "brick" => ["#c0937c", "#7a5a4a"],
        "slats" => ["#7d858c", "#454b50"],
        _ => ["#999999", "#666666"],
    }
}

/// How the plan draws a thing whose model is mostly made of what only a model can be.
pub fn nearest(look: &str) -> &str {
    match look {
        "bark" | "slats" | "timber" => "wood",
        "brick" => "building",
        "pane" | "frosted" => "glass",
        "panel" | "frame" => "metal",
        l => l,
    }
}

/// Seen through: how much of its colour stays.
fn thin(look: &str) -> f64 {
    match look {
        "mesh" => 0.3,
        "glass" => 0.2,
        "frosted" => 0.7,
        _ => 1.,
    }
}

/// Faces drawn with one material.
#[derive(Clone, Debug, Default)]
pub struct Painted {
    pub look: String,
    pub fill: String,
    pub edge: String,
    pub thin: f64,
    pub bricks: Vec<String>, // their colours, then that of their joint
    pub stuff: Option<Arc<Stuff>>, // a material of this plan
    pub strokes: Option<(String, f64)>, // the colour and the width of the lines of a solar panel
    pub pieces: Option<(f64, f64, f64, String, String)>, // of a ground laid piece by piece: length, width, joint, both colours
    pub turn_deg: f64,
    pub sheet: bool, // a wall that has an opening
    pub corners: Vec<Place>,
    pub ways: Vec<Place>, // where each corner of what is smooth looks; none for the rest
    pub triangles: Vec<[u32; 3]>,
    pub lines: Vec<[u32; 2]>,
}

impl Painted {
    fn new(look: &str, fill: String, edge: String) -> Self {
        Painted { look: look.into(), fill, edge, thin: 1., ..Painted::default() }
    }
    fn with(mut self, triangles: &[Triangle], lines: &[Line]) -> Self {
        for t in triangles {
            let n = self.corners.len() as u32;
            self.corners.extend(t);
            self.triangles.push([n, n + 1, n + 2]);
        }
        for l in lines {
            let n = self.corners.len() as u32;
            self.corners.extend(l);
            self.lines.push([n, n + 1]);
        }
        self
    }
}

/// What is told of a part, for who points at it.
#[derive(Clone, Debug)]
pub struct Told {
    pub id: Option<String>,
    pub does: Option<Does>, // none for the bare ground
    pub form: Option<Form>,
    pub state: Option<State>, // none for what lies flat
    pub heights: [Option<f64>; 3], // above the ground: low, high, under
    pub margin_m: f64,
    pub why: Option<String>,
    pub bed: bool,
}

#[derive(Clone, Debug)]
pub struct Part {
    pub name: String,
    pub painted: Arc<Vec<Painted>>,
    pub told: Told,
}

fn mixed(all: &[&str], lift: Place) -> String {
    let n = all.len() as f64;
    let sum = all.iter().fold([0.; 3], |s, c| {
        let c = rgb(c);
        [0, 1, 2].map(|k| s[k] + c[k])
    });
    hex([0, 1, 2].map(|k| lift[k] * sum[k] / n))
}

/// A material, or one in a colour of its own ("leaves #2f3b2c"), or a coat of paint ("#c04040"): what it is made of, its colour, and that of its
/// edges.
fn painted(stuffs: &Stuffs, look: &str) -> Painted {
    if let Some(s) = stuffs.read(look) {
        return Painted { stuff: Some(s.clone()), ..Painted::new(&s.made.near, s.afar.clone(), mixed(&[&s.afar], [0.6; 3])) };
    }
    if let Some((made, own)) = look.rsplit_once('#') {
        let (made, own) = (made.trim(), format!("#{own}"));
        let edge = hex(rgb(&own).map(|v| (v * 6. / 10.).floor()));
        return Painted::new(if made.is_empty() { "frame" } else { made }, own, edge);
    }
    let [fill, edge] = colours(look);
    Painted::new(look, fill.into(), edge.into())
}

/// The colours of the bricks of a thing then that of their joint, when either was told.
fn bricks(t: &Thing, fill: &str) -> Vec<String> {
    if t.told.bricks.is_empty() && t.told.joint.is_none() {
        return vec![];
    }
    let mut shades = if t.told.bricks.is_empty() { vec![fill.to_string()] } else { t.told.bricks.clone() };
    let joint = t.told.joint.clone().unwrap_or_else(|| mixed(&shades.iter().map(|s| &**s).collect::<Vec<_>>(), [1.16, 1.2, 1.22]));
    shades.push(joint);
    shades
}

/// What a ground laid piece by piece shows, when it was told. The colour of the ground is that of the whole, as read in a photo: the pieces are
/// lighter than that when their joints are darker.
fn pieces(e: &Element, fill: &str) -> Option<(f64, f64, f64, String, String)> {
    let own = e.pieces.as_ref()?;
    let (size, joint_m, dark) = match &*e.look {
        "setts" => ([0.24, 0.18], 0.02, 0.85),
        "paving" => ([0.8, 0.8], 0.024, 0.95),
        _ => return None,
    };
    let [l, w] = own.size_m.unwrap_or(size);
    let j = own.joint_m.unwrap_or(joint_m).min(l.min(w) / 2.); // the usual joint of a very small piece
    let joint = own.joint.clone().unwrap_or_else(|| mixed(&[fill], [dark; 3]));
    let share = 1. - (l - j) * (w - j) / l / w;
    let (a, b) = (rgb(fill), rgb(&joint));
    Some((l, w, j, hex([0, 1, 2].map(|k| (a[k] - share * b[k]) / (1. - share))), joint))
}

/// The looks that take the colour of a thing: those of its main material; when no face is of it, as in a model whose parts have colours of their
/// own, the one that covers most.
fn main_looks(stuffs: &Stuffs, faces: &Faces, look: &str) -> HashSet<Arc<str>> {
    let mut size: Vec<(Arc<str>, f64)> = vec![];
    for (f, ring) in faces.iter() {
        let i = size.iter().position(|s| s.0 == f.look).unwrap_or_else(|| {
            size.push((f.look.clone(), 0.));
            size.len() - 1
        });
        let of = |i: usize, j: usize| area(&ring.iter().map(|p| [p[i], p[j]]).collect::<Vec<_>>());
        size[i].1 += (of(0, 1).powi(2) + of(1, 2).powi(2) + of(2, 0).powi(2)).sqrt();
    }
    size.retain(|s| !stuffs.read(&s.0).is_some_and(|s| s.roof));
    let main: HashSet<_> = size.iter().filter(|(l, _)| stuffs.read(l).map_or_else(|| nearest(l) == look, |s| s.made.near == look)).map(|s| s.0.clone()).collect();
    if !main.is_empty() {
        return main;
    }
    size.into_iter().reduce(|a, b| if b.1 > a.1 { b } else { a }).map(|s| s.0).into_iter().collect()
}

/// Which materials of a model take the colour of the thing, and which stay as they are; nothing to say when it is of one material.
pub fn given(stuffs: &Stuffs, faces: &Faces, look: &str) -> Option<Value> {
    let main = main_looks(stuffs, faces, look);
    let all: HashSet<Arc<str>> = faces.iter().map(|f| f.0.look.clone()).collect();
    let called = |l: Vec<&Arc<str>>| { let mut l: Vec<String> = l.into_iter().map(|l| stuffs.read(l).map_or_else(|| l.to_string(), |s| s.name.clone())).collect(); l.sort_unstable(); l };
    (all.len() > 1).then(|| json!({"given_to": called(main.iter().collect()), "as_in_the_model": called(all.difference(&main).collect())}))
}

/// The faces of a thing by what they are drawn with, each with its triangles and its edges.
fn painting(stuffs: &Stuffs, faces: &Faces, t: &Thing) -> Vec<Painted> {
    let all: Vec<_> = faces.iter().collect();
    let soft: Vec<&[Place]> = all.iter().filter(|(f, _)| f.smooth).map(|v| v.1).collect();
    let ways = paint::softened(&soft); // of all the soft parts together: those that meet pass the light on too
    // a boulder is of one piece: joints are for what was built, upright even when round
    let rock = all.iter().any(|(f, r)| f.kind == Kind::Curve && f.look.starts_with("stone") && (0.1..0.95).contains(&normal(r)[2].abs()));
    let raw = |f: &crate::faces::Face| (f.kind == Kind::Curve).then(|| if f.look.starts_with("wood") { "bark" } else if rock && f.look.starts_with("stone") { "concrete" } else { "" });
    type Key<'a> = (&'a str, Option<&'static str>, bool);
    let mut groups: Vec<(Key, Vec<(&[Place], bool, &[Place])>)> = vec![];
    let mut known: HashMap<Key, usize> = HashMap::new();
    let mut from = 0;
    for (f, ring) in &all {
        let own = if f.smooth {
            from += ring.len();
            &ways[from - ring.len()..from]
        } else {
            &[]
        };
        let key = (&*f.look, raw(f), f.smooth);
        let i = *known.entry(key).or_insert(groups.len());
        if i == groups.len() {
            groups.push((key, vec![]));
        }
        groups[i].1.push((ring, f.smooth || f.kind == Kind::Curve, own));
    }
    let opened = t.told.reads.iter().flatten().any(|r| r.what.opening());
    let one = |((look, raw, smooth), faces): (Key, Vec<(&[Place], bool, &[Place])>)| {
        let mut p = painted(stuffs, look);
        let made = std::mem::take(&mut p.look);
        if made == "brick" {
            let own = bricks(t, &p.fill);
            if let Some((joint, shades)) = own.split_last() {
                // from afar, all of them together: a joint is a sixth of a wall
                let shade = mixed(&shades.iter().map(|s| &**s).collect::<Vec<_>>(), [1.; 3]);
                let far = painted(stuffs, &mixed(&[&shade, &shade, &shade, &shade, &shade, joint], [1.; 3]));
                (p.fill, p.edge, p.bricks) = (far.fill, far.edge, own);
            }
        }
        if made == "panel" && (t.told.panels_joint.is_some() || t.told.panels_joint_m.is_some()) {
            p.strokes = Some((t.told.panels_joint.clone().unwrap_or("#bfd9f2".into()), t.told.panels_joint_m.unwrap_or(0.024)));
        }
        p.thin = thin(&made);
        p.sheet = opened && !matches!(&*made, "frame" | "timber" | "slats" | "pane");
        p.look = raw.filter(|r| !r.is_empty()).map_or(made, String::from);
        p.lines = paint::edges(&faces.iter().map(|f| (f.1, f.0)).collect::<Vec<_>>()).into_iter().map(|l| l.map(|i| i as u32)).collect();
        for (ring, _, own) in faces {
            let n = p.corners.len();
            p.triangles.extend(paint::triangles(ring).into_iter().map(|t| t.map(|i| (n + i) as u32)));
            p.corners.extend(ring);
            if smooth {
                p.ways.extend(own);
            }
        }
        p
    };
    groups.into_iter().map(one).collect()
}

/// How far above the ground lies what covers n others.
fn lift(n: usize) -> f64 {
    0.012 + 0.004 * n.min(20) as f64 + 0.001 * n.saturating_sub(20) as f64
}

#[derive(Clone, Copy)]
struct Frame {
    lo: Point,
    hi: Point,
}
impl Frame {
    fn of(ring: &[Point]) -> Self {
        let end = |f: fn(f64, f64) -> f64| [0, 1].map(|k| ring.iter().map(|p| p[k]).reduce(f).unwrap_or(0.));
        Frame { lo: end(f64::min), hi: end(f64::max) }
    }
    /// How far apart two are; less than nothing, how much they share.
    fn gap(&self, other: &Self) -> f64 {
        (0..2).map(|k| (self.lo[k] - other.hi[k]).max(other.lo[k] - self.hi[k])).fold(f64::NEG_INFINITY, f64::max)
    }
    fn corners(&self) -> [Point; 4] {
        [self.lo, [self.hi[0], self.lo[1]], self.hi, [self.lo[0], self.hi[1]]]
    }
}

/// Whether an outline, or a line, covers a part of another one: sharing a side is not covering.
fn covers(p: &[Point], q: &[Point], line: bool, gap: f64) -> bool {
    if gap > 0. || gap > -SEAM && !line {
        return false; // a straight line has no width
    }
    let deep = |a: &[Point], z: &[Point]| a.iter().any(|&p| inside(z, p) && near_ring(z, p) > SEAM);
    deep(p, q) || crosses(p, q, line) || !line && (deep(q, p) || inside(q, core(p, 0.01).0))
}

struct Pond {
    element: usize,
    deep: f64, // how far below its bank its surface is
    under: f64, // and its bed below that
}
struct Slab {
    element: usize,
    plane: Plane,
    covers: Vec<usize>, // waters drawn before it
}

/// A part of the edge of a water or a slab: its two places there, those of the ground beside it, and a place just past it.
struct Bank {
    of: usize,
    edge: Line,
    foot: Line,
    past: Point,
}

struct Shored {
    terrain: Terrain,
    beds: Vec<(usize, Vec<Triangle>)>,
    banks: Vec<Bank>,
    rims: HashMap<usize, Vec<Line>>, // the edge of each surface
    sides: Vec<Bank>, // the upright edges of the slabs
    lips: Vec<Bank>, // where one is level with what is beside it
    slabs: Vec<Slab>,
}

/// What the ground is at a place: the water or the slab it is of, the plane it has when it is not the ground, how far below that.
#[derive(Clone, Copy)]
struct Top<'a> {
    of: Option<usize>,
    plane: Option<&'a Plane>,
    deep: f64,
}
impl Top<'_> {
    fn at(&self, p: Place) -> Place {
        [p[0], p[1], self.plane.map_or(p[2], |q| q.at(p[0], p[1])) - self.deep]
    }
}

/// The bed of this part of a pond, and how far each of its places is under the water: as much as from the shore, `deep` at most.
fn bed(part: &[Point], shore: &[Point], deep: f64) -> Vec<[(Point, f64); 3]> {
    let around: f64 = sides(part).map(|(p, q)| dist(p, q)).sum();
    let size = (core(shore, 0.1).1 / 2.).min(deep).max(area(part).abs().sqrt() / 20.).max(around / 200.);
    let raised: Vec<Place> = part.iter().map(|p| [p[0], p[1], 0.]).collect();
    let (mut todo, mut out): (Vec<[Point; 3]>, _) = (paint::triangles(&raised).into_iter().map(|t| t.map(|i| part[i])).collect(), vec![]);
    while let Some(t) = todo.pop() {
        let [a, b, c] = [[t[1], t[2], t[0]], [t[2], t[0], t[1]], t].into_iter().reduce(|s, t| if dist(t[0], t[1]) > dist(s[0], s[1]) { t } else { s }).unwrap();
        if dist(a, b) <= size {
            out.push([a, b, c].map(|p| (p, near_ring(shore, p).min(deep))));
        } else {
            // a side too long is cut in its middle, for both the triangles that share it: no gap opens between them
            let m = [(a[0] + b[0]) / 2., (a[1] + b[1]) / 2.];
            todo.extend([[a, m, c], [m, b, c]]);
        }
    }
    out
}

struct Laid<'a> {
    element: usize,
    ring: &'a [Point],
    frame: Frame,
    line: bool,
    lying: bool,
    n: usize, // how many levels it covers
}

impl Scene {
    /// The ground cut by its walls and shores, lowered under the water and level under the slabs, the beds, the banks and the edges.
    fn shored(&self, frame: Frame, ponds: &[Pond], mut slabs: Vec<Slab>) -> Shored {
        let elements = &self.plan.site.elements;
        let ring = |i: usize| &*self.outlines[i];
        let ground = |x: f64, y: f64| self.ground.at(x, y);
        let shores: Vec<_> = ponds.iter().map(|p| p.element).chain(slabs.iter().map(|s| s.element)).flat_map(|i| sides(ring(i))).collect();
        let mut terrain = Terrain::new(&ground, frame.lo, frame.hi[0] - frame.lo[0], frame.hi[1] - frame.lo[1], &self.walls, &shores);
        for s in &mut slabs {
            // where a slab is level with the ground, it is so with the ground as it is drawn
            let own = Plane { flat: s.plane.flat, bent: vec![] };
            if !self.on.contains_key(&elements[s.element].id) {
                for (p, off, _) in s.plane.bent.iter_mut().filter(|b| b.2) {
                    *off = terrain.at(*p) - own.at(p[0], p[1]);
                }
            }
        }
        let below = |k: usize| self.on.get(&elements[k].id).map(|(id, plane)| slabs.iter().find(|s| elements[s.element].id == *id).map_or(plane, |s| &s.plane));
        let top = |p: Point| {
            let slab = slabs.iter().rev().find(|s| inside(ring(s.element), p));
            let water = ponds.iter().filter(|w| w.deep > 0. && !slab.is_some_and(|s| s.covers.contains(&w.element)) && inside(ring(w.element), p)).reduce(|a, b| if b.deep > a.deep { b } else { a });
            water.map_or(Top { of: slab.map(|s| s.element), plane: slab.map(|s| &s.plane), deep: 0. }, |w| Top { of: Some(w.element), plane: below(w.element), deep: w.deep })
        };
        let beds = ponds.iter().filter_map(|w| {
            let part = within(ring(w.element), &frame.corners());
            let plane = below(w.element);
            let place = |(p, d): (Point, f64)| [p[0], p[1], plane.map_or_else(|| terrain.at(p), |q| q.at(p[0], p[1])) - w.deep - d];
            (!part.is_empty()).then(|| (w.element, bed(&part, ring(w.element), w.under).into_iter().map(|t| t.map(place)).collect()))
        }).collect();
        let (mut banks, mut rims, mut edges, mut lips) = (vec![], HashMap::<usize, Vec<Line>>::new(), vec![], vec![]);
        // what is in the water goes down to its surface, and what is on a slab up to its top
        let cells: BTreeSet<usize> = ponds.iter().filter(|w| w.deep > 0.).map(|w| w.element).chain(slabs.iter().map(|s| s.element)).flat_map(|i| terrain.under(ring(i))).collect();
        for k in cells {
            for t in &mut terrain.cells[k] {
                let middle = mean(&t.map(|p| [p[0], p[1]]));
                let mine = top(middle);
                let Some(i) = mine.of else { continue };
                let (had, low) = (*t, t.map(|p| mine.at(p)));
                *t = low;
                let slab = slabs.iter().any(|s| s.element == i);
                for (a, (p, q)) in sides(&had).enumerate() {
                    let half = [(p[0] + q[0]) / 2., (p[1] + q[1]) / 2.];
                    if dist([p[0], p[1]], [q[0], q[1]]).hypot(p[2] - q[2]) <= 1e-6 || near_ring(ring(i), half) >= 1e-6 {
                        continue;
                    }
                    // its bank, upright, from the very edge of the ground, or of water less deep: what stands beside the water stands on the ground
                    let past = [0, 1].map(|k| half[k] + (half[k] - middle[k]) * 0.01);
                    let less = top(past);
                    let (u, v, p, q) = (low[a], low[(a + 1) % 3], less.at(p), less.at(q));
                    rims.entry(i).or_default().push([u, v]);
                    let bank = Bank { of: i, edge: [u, v], foot: [p, q], past };
                    let step = (u[2] - p[2]).abs().max((v[2] - q[2]).abs());
                    if !slab {
                        banks.push(bank);
                    } else if less.deep == 0. && step <= LEVEL {
                        lips.push(bank);
                    } else if less.deep == 0. && (less.of.is_none() || u[2] + v[2] > p[2] + q[2]) {
                        edges.push(bank); // the higher of two slabs shows its edge, and water its bank
                    }
                }
            }
        }
        Shored { beds, banks, rims, sides: edges, lips, slabs, terrain }
    }

    /// What there is to draw. With a `zone`, what is in it and nothing else.
    pub fn parts(&self, zone: Option<&[Point]>) -> Vec<Part> {
        let mut out = self.lying(zone);
        out.par_extend(self.standing(zone).par_iter().map(|t| self.drawn(t)));
        out
    }

    /// The things that stand, whose height is known.
    pub fn standing(&self, zone: Option<&[Point]>) -> Vec<&Thing> {
        let here = |t: &Thing| zone.is_none_or(|z| touches(&self.outlines[t.element], z, t.does == Does::Line));
        self.things.iter().filter(|t| !t.lies && t.low.is_some() && t.high.is_some() && here(t)).collect()
    }

    /// Whether the ground shows under a thing that stands: the place of cars under their roof, a bed under hoops.
    fn open_below(&self, t: &Thing) -> bool {
        t.does == Does::Movable && t.under.is_some() || hooped(self.element(t), t)
    }

    /// The elements drawn on the ground, and not only as what stands there: what `lying` draws comes from these.
    pub fn on_ground(&self) -> Vec<usize> {
        let mut up: HashMap<usize, bool> = HashMap::new();
        for t in self.standing(None) {
            *up.entry(t.element).or_default() |= self.open_below(t);
        }
        (0..self.outlines.len()).filter(|i| up.get(i).is_none_or(|open| *open)).collect()
    }

    /// The ground, what lies on it, the slabs and the waters.
    pub fn lying(&self, zone: Option<&[Point]>) -> Vec<Part> {
        let site = &self.plan.site;
        let elements = &site.elements;
        let ring = |i: usize| &*self.outlines[i];
        let here = |i: usize| zone.is_none_or(|z| touches(ring(i), z, elements[i].does == Does::Line));
        let frame = match zone {
            Some(z) => Frame::of(z),
            None => {
                // what is drawn past the edges is shown too, no further from the plan than it is wide: a point put far away by mistake does not take all of it along
                let e = [site.extent.width_m, site.extent.height_m];
                let mut past = vec![[0., 0.], e];
                past.extend((0..elements.len()).filter(|&i| elements[i].look != "invisible").flat_map(ring));
                let (f, span) = (Frame::of(&past), e[0].max(e[1]));
                Frame { lo: f.lo.map(|v| v.max(-span)), hi: [0, 1].map(|k| f.hi[k].min(e[k] + span)) }
            }
        };
        let stands = self.standing(zone);
        let up: HashSet<usize> = stands.iter().map(|t| t.element).collect();
        let lies: HashSet<usize> = self.things.iter().filter(|t| t.lies).map(|t| t.element).collect();
        let is_pond = |i: usize| {
            let e = &elements[i];
            e.look == "water" && e.does != Does::Line && (lies.contains(&i) || matches!(e.does, Does::Ground | Does::GoAround) && !up.contains(&i))
        };
        let pond = |i: usize| {
            let told = self.lies.get(&elements[i].id);
            Pond { element: i, deep: told.and_then(|o| o.deep_m).unwrap_or(0.), under: told.and_then(|o| o.bed_m).unwrap_or(site.settings.water_bed_m) }
        };
        let ponds: Vec<Pond> = (0..elements.len()).filter(|&i| here(i) && is_pond(i)).map(pond).collect();
        let slab = |i: usize| Some(Slab { element: i, plane: self.slabs.get(&elements[i].id)?.plane.clone()?, covers: ponds.iter().map(|w| w.element).filter(|&w| elements[w].does == Does::Ground && w < i).collect() });
        let slabs: Vec<Slab> = (0..elements.len()).filter(|&i| here(i)).filter_map(slab).collect();
        let Shored { terrain, mut beds, banks, rims, sides: edges, lips, slabs } = self.shored(frame, &ponds, slabs);
        let slab = |i: usize| slabs.iter().find(|s| s.element == i);
        let surface = |i: usize| slab(i).is_some() || ponds.iter().any(|w| w.element == i);

        let open_below = |i: usize| stands.iter().any(|t| t.element == i && self.open_below(t));
        let mut order: Vec<usize> = (0..elements.len()).filter(|&i| elements[i].look != "invisible" && here(i) && (!up.contains(&i) || open_below(i))).collect();
        order.sort_by_key(|&i| RANK.iter().position(|d| *d == elements[i].does));
        let does = |i: usize| if up.contains(&i) { Does::Ground } else { elements[i].does };
        let mut laid: Vec<Laid> = vec![];
        for i in order {
            let (ring, line) = (ring(i), does(i) == Does::Line);
            let frame = Frame::of(ring);
            // one level above what it covers, and no higher: the grounds side by side are level, and nothing shows between them
            let n = laid.iter().filter(|o| !o.line).filter(|o| covers(ring, o.ring, line, frame.gap(&o.frame))).map(|o| o.n + 1).max().unwrap_or(0);
            laid.push(Laid { element: i, ring, frame, line, lying: does(i) == Does::Ground || lies.contains(&i), n });
        }
        // up to what is laid on the ground there: the bare ground would show below its edge
        let foot = |b: &Bank| {
            let ends = Frame::of(&b.foot.map(|p| [p[0], p[1]]));
            let on = laid.iter().filter(|o| o.element != b.of && !o.line && o.frame.gap(&ends) < SEAM && inside(o.ring, b.past)).map(|o| lift(o.n)).fold(0., f64::max);
            b.foot.map(|p| [p[0], p[1], p[2] + on])
        };
        for b in &banks {
            let ([u, v], [p, q]) = (b.edge, foot(b));
            if let Some(bed) = beds.iter_mut().find(|o| o.0 == b.of) {
                bed.1.extend([[u, v, q], [u, q, p]]);
            }
        }
        let flat = |i: usize, missing: bool, bed: bool| Told { id: Some(elements[i].id.clone()), does: Some(elements[i].does), form: None, state: missing.then_some(State::Missing), heights: [None; 3], margin_m: 0., why: None, bed };
        let part = |name: String, painted: Painted, told: Told| Part { name, painted: Arc::new(vec![painted]), told };
        let mut out = vec![];
        let bare = zone.map_or_else(|| terrain.cells.concat(), |z| terrain.laid(z, 0.));
        let over: Vec<&[Point]> = ponds.iter().map(|w| w.element).chain(slabs.iter().map(|s| s.element)).map(ring).collect();
        let mut around = zone.map_or_else(|| frame.corners().to_vec(), <[Point]>::to_vec);
        around.push(around[0]);
        out.push(part("ground".into(), painted(&self.stuffs, "paper").with(&dry(bare, &over), &terrain.line(&around, 0.01, false)), Told { id: None, does: None, form: None, state: None, heights: [None; 3], margin_m: 0., why: None, bed: false }));
        out.par_extend(laid.par_iter().enumerate().map(|(k, o)| {
            let (i, e) = (o.element, &elements[o.element]);
            let steps = e.look == "steps" && o.ring.len() == 4 && !o.line; // each stone is of one piece
            let alike = |q: &Element| q.look == e.look && q.material == e.material && q.colour == e.colour;
            // no edge between two grounds of one material, nor along a slab, which draws its own
            let same: Vec<&[Point]> = if slab(i).is_some() { vec![] } else {
                let grounds = laid.iter().filter(|q| !std::ptr::eq(*q, o) && o.lying && q.lying && !o.line && !q.line && !steps && alike(&elements[q.element]) && o.frame.gap(&q.frame) < SEAM).map(|q| q.ring);
                grounds.chain(slabs.iter().map(|s| ring(s.element)).filter(|q| o.frame.gap(&Frame::of(q)) < SEAM)).collect()
            };
            let over: Vec<&[Point]> = laid[k + 1..].iter().filter(|q| surface(q.element) && o.frame.gap(&q.frame) < 0.).map(|q| q.ring).collect(); // its part under water is not seen, as on the plan: the bed is
            let up = lift(o.n);
            let rings = if steps { stones(o.ring) } else { vec![o.ring.to_vec()] };
            let mut triangles: Vec<Triangle> = if o.line { vec![] } else { rings.iter().flat_map(|r| terrain.laid(r, up)).collect() };
            if let Some(s) = self.on.get(&e.id).filter(|_| !surface(i)).and_then(|(id, _)| slab(self.at[id])) {
                // what goes a hair beyond the slab it lies on does not fall over its edge
                let edge = ring(s.element);
                for p in triangles.iter_mut().flatten() {
                    if !inside(edge, [p[0], p[1]]) || near_ring(edge, [p[0], p[1]]) <= 1e-6 {
                        p[2] = s.plane.at(p[0], p[1]) + up;
                    }
                }
            }
            let mut lines: Vec<Line> = match rims.get(&i) {
                Some(rim) => rim.iter().map(|l| l.map(|p| [p[0], p[1], p[2] + up + 0.004])).collect(),
                None => rings.iter().flat_map(|r| {
                    let mut r = r.clone();
                    if !o.line {
                        r.push(r[0]);
                    }
                    terrain.line(&r, up + 0.004, !o.lying)
                }).collect(),
            };
            let half = |l: &Line| [(l[0][0] + l[1][0]) / 2., (l[0][1] + l[1][1]) / 2.];
            lines.retain(|l| zone.is_none() || (0..2).all(|k| frame.lo[k] <= half(l)[k] && half(l)[k] <= frame.hi[k]));
            lines.retain(|l| !same.iter().any(|q| inside(q, half(l)) || near_ring(q, half(l)) < SEAM));
            let mut p = painted(&self.stuffs, &self.ground_look(e));
            p.look = if steps { "concrete" } else { &e.look }.into();
            p.thin = if ponds.iter().any(|w| w.element == i) { CLEAR } else { 1. };
            if does(i) == Does::Ground {
                p.turn_deg = (e.front_deg.unwrap_or(90.) - 90.).round_ties_even().rem_euclid(180.);
            }
            if p.stuff.is_none() {
                p.pieces = pieces(e, &p.fill);
            }
            part(e.name.clone(), p.with(&dry(triangles, &over), &dry(lines, &over)), flat(i, !o.lying, false))
        }).collect::<Vec<_>>());
        let level = |i: usize| laid.iter().find(|o| o.element == i).map_or(0., |o| lift(o.n));
        // the upright edges of a slab, from its top down to the ground beside it, or up to it; and where it is level with what is beside it, it is
        // drawn as many layers above as it covers: closed in its own colour, or the void shows there
        for (all, lip) in [(&edges, false), (&lips, true)] {
            for i in slabs.iter().map(|s| s.element) {
                let mut faces = vec![];
                for b in all.iter().filter(|b| b.of == i) {
                    let ([u, v], [p, q]) = (b.edge.map(|c| [c[0], c[1], c[2] + level(i)]), foot(b));
                    if !lip || u[2] > p[2] + 1e-6 || v[2] > q[2] + 1e-6 {
                        faces.extend([[u, v, q], [u, q, p]]);
                    }
                }
                if faces.is_empty() {
                    continue;
                }
                let (e, told) = (&elements[i], self.kept_of(&elements[i].id));
                let (own, edge) = (told.and_then(|o| o.look.as_ref()), told.and_then(|o| o.edge_colour.as_ref()));
                let look = if lip || own.is_none() && edge.is_none() { self.ground_look(e) } else {
                    let colour = edge.or(e.colour.as_ref().filter(|_| own.is_none()));
                    colour.map_or_else(|| own.unwrap_or(&e.look).clone(), |c| format!("{} {c}", own.unwrap_or(&e.look)))
                };
                let mut p = painted(&self.stuffs, &look);
                if lip {
                    p.stuff = None;
                }
                // drawn from above: on an upright face their grains would be stripes from top to bottom
                if lip || matches!(&*p.look, "grass" | "gravel" | "gravel_dark" | "earth" | "crops" | "asphalt") {
                    p.look = "concrete".into();
                }
                out.push(part(format!("{} ({})", e.name, if lip { "lip" } else { "edge" }), p.with(&faces, &[]), flat(i, false, true)));
            }
        }
        for (i, faces) in beds {
            let told = self.lies.get(&elements[i].id);
            let look = told.and_then(|o| o.bed_look.as_deref()).unwrap_or("earth");
            let look = told.and_then(|o| o.bed_colour.as_ref()).map_or(look.into(), |c| format!("{look} {c}"));
            out.push(part(format!("{} (bed)", elements[i].name), painted(&self.stuffs, &look).with(&faces, &[]), flat(i, false, true)));
        }
        out
    }

    /// What a ground is drawn with: its look, or its material of this plan, in its own colour if it has one.
    fn ground_look(&self, e: &Element) -> String {
        let look = e.material.as_ref().unwrap_or(&e.look);
        self.stuffs.told(&e.colour.as_ref().map_or(look.clone(), |c| format!("{look} {c}")), false)
    }

    /// A thing that stands, as it is drawn.
    pub fn drawn(&self, t: &Thing) -> Part {
        let e = self.element(t);
        let mut faces = self.dressed(t);
        if e.colour.is_some() || e.material.is_some() {
            // the faces of its main material take the colour it was given, or a material of this plan in place of that one
            let main = main_looks(&self.stuffs, &faces, t.told.look.as_deref().unwrap_or(&e.look));
            let stuff = e.material.as_ref().map(|m| self.stuffs.told(m, false));
            let put = |l: &str| {
                let l = stuff.as_deref().unwrap_or(l);
                let Some(c) = &e.colour else { return l.to_string() };
                let made = if l.starts_with('~') { l } else { l.rsplit_once('#').map_or(l, |v| v.0.trim()) };
                format!("{made} {c}").trim().to_string()
            };
            let main: HashMap<Arc<str>, Arc<str>> = main.into_iter().map(|l| (l.clone(), put(&l).into())).collect();
            for f in &mut faces.faces {
                if let Some(l) = main.get(&f.look) {
                    f.look = l.clone();
                }
            }
        }
        let above = |v: Option<f64>| v.map(|v| v - t.ground);
        let told = Told { id: Some(t.id.clone()), does: Some(t.does), form: t.form, state: Some(t.state), heights: [above(t.low), above(t.high), above(t.under)], margin_m: t.margins.most(), why: t.why.clone(), bed: false };
        Part { name: format!("{} {}", t.name, t.part).trim().into(), painted: Arc::new(painting(&self.stuffs, &faces, t)), told }
    }
}
