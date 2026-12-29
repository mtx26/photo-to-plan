//! The places of a plan where nothing is drawn, so that the bare paper is seen in 3D; the slits of the ground itself; and the things that rest on
//! nothing, are under the ground, or go into another. It is told, never filled: only who looks at the photos knows what is there.
use crate::{built::Built, camera::Place, drawing::Part, images::Image, place::{Answer, Place as Site, Told, element, some}, plane::{Point, dist, inside, near, near_ring, round, sides}, scene::State, site::{Does, Element}, store::MAIN, terrain::{Triangle, on, shares}, zones::{Held, Zone}};
use rayon::prelude::*;
use serde::Deserialize;
use serde_json::{Map, Value, json};
use std::{collections::{HashMap, HashSet}, sync::Arc};

const FINEST: f64 = 0.02; // metres of a point of the picture the plan is painted in: two grounds closer than one point touch
const WIDEST: f64 = 1600.; // points of that picture
const LEAST_M2: f64 = 0.02; // a hole smaller, or narrower, is not seen
const LEAST_M: f64 = 0.03;
const REST: f64 = 0.02; // metres: what is less high above something lies on it
const CELL: f64 = 0.2; // metres: the side of the squares in which triangles are looked for
const NEAR: f64 = 0.5; // metres beyond a zone: what is there may hold what is in it
const STEP: f64 = 0.01; // metres: a slit in the ground less high is not seen
const SHIFT: f64 = 0.4871; // of a point of the net: its lines go through no edge that two triangles share
const NET: f64 = 24.; // lines at most along each side of what two things may share
const DEEP: f64 = 0.05; // metres: what is less deep in the ground, or in another thing, is only set in it
const SOFT: [&str; 8] = ["leaves", "bark", "grass", "mesh", "earth", "gravel", "gravel_dark", "water"]; // what other things grow in, lean on or stand in
const MANY: f64 = 4096.; // squares under one triangle
const MOST: usize = 40; // of each kind told at once, the worst first
const ACROSS: f64 = 1000.; // pixels of the picture
const AROUND: f64 = 0.5; // metres around the things asked about

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Asked {
    #[serde(default)]
    who: String,
    #[serde(default)]
    plan: String,
    #[serde(default)]
    about: Vec<String>,
    #[serde(default)]
    everywhere: bool,
}

type Box3 = [[f64; 2]; 3]; // the least and the most along each axis
type Square = (i32, i32);

fn ends(points: impl IntoIterator<Item = Place>) -> Box3 {
    points.into_iter().fold([[f64::INFINITY, f64::NEG_INFINITY]; 3], |b, p| [0, 1, 2].map(|k| [b[k][0].min(p[k]), b[k][1].max(p[k])]))
}
fn meet(a: &Box3, b: &Box3, by: f64) -> bool {
    (0..3).all(|k| a[k][0] - by <= b[k][1] && a[k][1] + by >= b[k][0])
}
fn flat(p: Place) -> Point {
    [p[0], p[1]]
}
fn holds(t: &Triangle, p: Point) -> bool {
    shares(t, p).into_iter().all(|s| s >= -1e-9)
}
fn wide(area: f64, long: f64) -> f64 {
    (area / long * if area / long < 0.5 * long { 1. } else { 2f64.sqrt() }).min(long)
}
fn cm(v: f64) -> i64 {
    (v * 100.).round_ties_even() as i64
}

/// The roots of what was joined.
struct Joined(Vec<u32>);
impl Joined {
    fn one(&mut self) -> u32 {
        self.0.push(self.0.len() as u32);
        self.0.len() as u32 - 1
    }
    fn top(&mut self, mut i: u32) -> u32 {
        while self.0[i as usize] != i {
            self.0[i as usize] = self.0[self.0[i as usize] as usize];
            i = self.0[i as usize];
        }
        i
    }
    fn join(&mut self, a: u32, b: u32) {
        let (a, b) = (self.top(a), self.top(b));
        self.0[a as usize] = b;
    }
}

/// The plan seen from above, in points of `u` metres: 1 where the paper shows.
struct Painted {
    wide: usize,
    high: usize,
    dots: Vec<u8>,
}
impl Painted {
    fn row(&mut self, y: i64, from: i64, to: i64, v: u8) {
        if y >= 0 && y < self.high as i64 && to >= 0 && from < self.wide as i64 {
            let at = y as usize * self.wide;
            self.dots[at + from.max(0) as usize..=at + to.min(self.wide as i64 - 1) as usize].fill(v);
        }
    }
    /// An outline whose corners are brought to whole points, its edge with it.
    fn fill(&mut self, ring: &[Point], v: u8) {
        let ring: Vec<[i64; 2]> = ring.iter().map(|p| p.map(|v| v.clamp(-1e6, 1e6) as i64)).collect();
        let (low, high) = ring.iter().fold((i64::MAX, i64::MIN), |(a, b), p| (a.min(p[1]), b.max(p[1])));
        let edges: Vec<([i64; 2], [i64; 2])> = sides(&ring).map(|(a, b)| if a[1] <= b[1] { (a, b) } else { (b, a) }).collect();
        for (a, b) in edges.iter().filter(|(a, b)| a[1] == b[1]) {
            self.row(a[1], a[0].min(b[0]), a[0].max(b[0]), v);
        }
        let mut at: Vec<f64> = vec![];
        for y in low.max(0)..=high.min(self.high as i64 - 1) {
            at.clear();
            for (a, b) in edges.iter().filter(|(a, b)| a[1] < b[1] && a[1] <= y && y <= b[1]) {
                let x = a[0] as f64 + (y - a[1]) as f64 * (b[0] - a[0]) as f64 / (b[1] - a[1]) as f64;
                at.push(x);
                if y == b[1] && y < high {
                    at.push(x); // where an edge ends another begins
                }
            }
            at.sort_by(f64::total_cmp);
            for p in at.chunks_exact(2) {
                self.row(y, (p[0] + 0.5).floor() as i64, (p[1] - 0.5).ceil() as i64, v);
            }
        }
    }
    fn line(&mut self, line: &[Point], thick: f64, v: u8) {
        for s in line.windows(2) {
            let [a, b] = [s[0], s[1]].map(|p| p.map(|v| v.clamp(-1e6, 1e6).trunc()));
            let (dx, dy, l) = (b[0] - a[0], b[1] - a[1], dist(a, b));
            if thick > 1. && l > 0. {
                let half = (thick - 1.) / 2.;
                let [least, most] = [(half - 0.5).ceil() / l, (half + 0.5).floor() / l];
                let by = |k: f64, d: f64| if k * d >= 0. { (k * d - 0.5).ceil() } else { -(-k * d - 0.5).ceil() };
                let ([x, y], [x_, y_]) = ([by(least, dy), by(most, dx)], [by(most, dy), by(least, dx)]);
                self.fill(&[[a[0] - x, a[1] + y], [b[0] - x, b[1] + y], [b[0] + x_, b[1] - y_], [a[0] + x_, a[1] - y_]], v);
                continue;
            }
            // only what is over the picture: a line may go very far
            let n = dx.abs().max(dy.abs()).max(1.);
            let (mut from, mut to) = (0f64, 1f64);
            for (k, d, size) in [(0, dx, self.wide as f64), (1, dy, self.high as f64)] {
                if d != 0. {
                    let (p, q) = ((-1. - a[k]) / d, (size - a[k]) / d);
                    (from, to) = (from.max(p.min(q)), to.min(p.max(q)));
                }
            }
            for i in (from * n).floor() as i64..=(to * n).ceil() as i64 {
                let k = i as f64 / n;
                if (0. ..=1.).contains(&k) {
                    let (x, y) = ((a[0] + k * dx).round() as i64, (a[1] + k * dy).round() as i64);
                    self.row(y, x, x, v);
                }
            }
        }
    }
}

pub struct Hole {
    at: Point, // to the last digit
    pub place: Point,
    pub area: f64,
    pub wide: f64,
    pub long: f64,
    boxes: Vec<[f64; 4]>, // left, top, right, low, in metres
}
impl Hole {
    fn path(&self) -> String {
        self.boxes.iter().map(|[x, y, x_, y_]| format!("M{x:.2} {y:.2}H{x_:.2}V{y_:.2}H{x:.2}Z")).collect()
    }
}

/// What hides the ground: a roof on posts or a car does from above only.
fn covers(e: &Element) -> bool {
    e.look != "invisible" && e.look != "steps" && matches!(e.does, Does::Ground | Does::GoAround | Does::Closed | Does::Enclosed | Does::Line)
}

/// The places where nothing is drawn, the largest first.
pub fn empty(all: &[Arc<Element>], extent: Point, zone: Option<&[Point]>) -> Vec<Hole> {
    let whole = [[0., 0.], [extent[0], 0.], extent, [0., extent[1]]];
    let zone = zone.unwrap_or(&whole);
    let b = ends(zone.iter().map(|p| [p[0], p[1], 0.]));
    let (x0, y0) = (b[0][0], b[1][0]);
    let u = FINEST.max((b[0][1] - x0) / WIDEST).max((b[1][1] - y0) / WIDEST);
    let (w, h) = (((b[0][1] - x0) / u).ceil().max(1.) as usize, ((b[1][1] - y0) / u).ceil().max(1.) as usize);
    let to = |ring: &[Point]| ring.iter().map(|p| [(p[0] - x0) / u, (p[1] - y0) / u]).collect::<Vec<Point>>();
    let blank = || Painted { wide: w, high: h, dots: vec![0; w * h] };
    let (mut im, mut land) = (blank(), blank());
    im.fill(&to(zone), 1);
    for e in all.iter().filter(|e| covers(e)) {
        let ring = to(&e.shape.outline());
        if e.does == Does::Line { im.line(&ring, (e.thickness_m.unwrap_or(0.) / u).round_ties_even().max(1.), 0) } else if ring.len() > 2 { im.fill(&ring, 0) }
    }
    land.fill(&to(&whole), 1); // a zone may go beyond the plan, where nothing is drawn
    im.dots.iter_mut().zip(&land.dots).for_each(|(a, b)| *a &= b);

    // the empty points of a line, joined to those that touch them on the line before
    let (mut root, mut runs, mut before) = (Joined(vec![]), vec![], 0..0);
    for (y, row) in im.dots.chunks_exact(w).enumerate() {
        let (first, mut k, mut x) = (runs.len(), before.start, 0);
        while let Some(a) = row[x..].iter().position(|v| *v == 1).map(|a| a + x) {
            let b = row[a..].iter().position(|v| *v == 0).map_or(w, |b| a + b);
            let i = root.one();
            while k < before.end && { let (_, _, end): (usize, usize, usize) = runs[k]; end <= a } {
                k += 1;
            }
            for q in (k..before.end).take_while(|q| runs[*q].1 < b) {
                root.join(q as u32, i);
            }
            runs.push((y, a, b));
            x = b;
        }
        before = first..runs.len();
    }
    let (mut groups, mut at): (Vec<Vec<(usize, usize, usize)>>, HashMap<u32, usize>) = (vec![], HashMap::new());
    for (i, r) in runs.iter().enumerate() {
        let g = *at.entry(root.top(i as u32)).or_insert_with(|| { groups.push(vec![]); groups.len() - 1 });
        groups[g].push(*r);
    }
    let mut out: Vec<Hole> = groups.into_iter().filter_map(|rows| {
        let n: usize = rows.iter().map(|(_, a, b)| b - a).sum();
        let tall = rows[rows.len() - 1].0 - rows[0].0 + 1;
        let across = rows.iter().map(|r| r.2).max()? - rows.iter().map(|r| r.1).min()?;
        let (area, long) = (n as f64 * u * u, (across as f64).hypot(tall as f64) * u);
        let narrow = wide(area, long);
        if area < LEAST_M2 || narrow < LEAST_M {
            return None;
        }
        // the middle of its widest line, near half of its area: always in it
        let mut half = 0;
        let y = rows.iter().find(|(_, a, b)| { half += b - a; half * 2 >= n })?.0;
        let near = (tall as f64 / 8.).max(1.);
        let (y, a, b) = *rows.iter().filter(|r| r.0.abs_diff(y) as f64 <= near).rev().max_by_key(|r| r.2 - r.1)?;
        let at = [x0 + (a + b) as f64 / 2. * u, y0 + (y as f64 + 0.5) * u];
        // the same width on several lines makes one rectangle
        let (mut boxes, mut open): (Vec<[usize; 4]>, HashMap<(usize, usize), usize>) = (vec![], HashMap::new());
        for (r, a, b) in rows {
            match open.get(&(a, b)) {
                Some(&i) if boxes[i][3] == r => boxes[i][3] = r + 1,
                _ => {
                    open.insert((a, b), boxes.len());
                    boxes.push([a, r, b, r + 1]);
                }
            }
        }
        let boxes = boxes.into_iter().map(|[a, r, b, t]| [x0 + a as f64 * u, y0 + r as f64 * u, x0 + b as f64 * u, y0 + t as f64 * u]).collect();
        Some(Hole { at, place: at.map(|v| round(v, 2)), area: round(area, 2), wide: round(narrow, 2), long: round(long, 2), boxes })
    }).collect();
    out.sort_by(|a, b| b.area.total_cmp(&a.area));
    out
}

/// The three things closest to a place.
fn beside(all: &[Arc<Element>], p: Point) -> Vec<&str> {
    let mut by: Vec<(f64, &str)> = all.iter().filter_map(|e| {
        let ring = e.shape.outline();
        (ring.len() > 1).then(|| (if e.does == Does::Line { near(&ring, p) } else { near_ring(&ring, p) }, &*e.name))
    }).collect();
    by.sort_by(|a, b| a.0.total_cmp(&b.0).then(a.1.cmp(b.1)));
    let mut out: Vec<&str> = vec![];
    for (_, name) in by {
        if out.len() < 3 && !out.contains(&name) {
            out.push(name);
        }
    }
    out
}

/// Where a ground meets itself at another height: a corner, and how high.
fn steps(part: &Part) -> Vec<(Place, f64)> {
    let key = |p: Place| p.map(|v| (v * 1e4).round() as i64);
    let mut seen: HashMap<_, Option<(Place, Place)>> = HashMap::new();
    let mut order = vec![];
    for t in part.painted.iter().flat_map(triangles).map(|t| t.0) {
        for (a, b) in sides(&t).filter(|(a, b)| dist(flat(*a), flat(*b)) > 1e-3) {
            let (p, q) = (key(a), key(b));
            let e = (p.min(q), p.max(q));
            seen.entry(e).and_modify(|v| *v = None).or_insert_with(|| { order.push(e); Some((a, b)) });
        }
    }
    let lone: Vec<(Place, Place)> = order.iter().filter_map(|e| seen[e]).collect(); // shared by no other triangle: the end of this ground, or a slit
    let mut cells: HashMap<Square, Vec<(Place, Place)>> = HashMap::new();
    // squares as wide as the longest edge: each is in a few, however large the site
    let side = lone.iter().map(|(a, b)| (a[0] - b[0]).abs().max((a[1] - b[1]).abs())).fold(1., f64::max);
    let least = |a: f64, b: f64| (a.min(b) / side).floor() as i32..=(a.max(b) / side).floor() as i32;
    for (a, b) in &lone {
        for i in least(a[0], b[0]) {
            least(a[1], b[1]).for_each(|j| cells.entry((i, j)).or_default().push((*a, *b)));
        }
    }
    let mut done = HashSet::new();
    lone.iter().flat_map(|e| [e.0, e.1]).filter(|p| done.insert(p.map(f64::to_bits))).filter_map(|p| {
        let high = cells.get(&((p[0] / side).floor() as i32, (p[1] / side).floor() as i32)).into_iter().flatten().filter_map(|(a, b)| {
            let l = dist(flat(*a), flat(*b));
            let k = ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / (l * l);
            let there = [0, 1, 2].map(|i| a[i] + k * (b[i] - a[i]));
            ((0. ..=1.).contains(&k) && dist(flat(p), flat(there)) < 1e-3).then(|| (p[2] - there[2]).abs())
        }).fold(0., f64::max);
        (high > STEP).then_some((p, high))
    }).collect()
}

/// Where two triangles of one ground meet at different heights, with nothing standing there that holds the ground. The bed of a pond has upright
/// banks: they are no slits.
fn slits(all: &[Arc<Element>], lying: &[&Part]) -> Vec<(Point, f64, String)> {
    let held: Vec<(bool, Vec<Point>)> = all.iter().filter(|e| covers(e) && matches!(e.does, Does::Line | Does::Enclosed | Does::Closed)).map(|e| (e.does == Does::Line, e.shape.outline())).filter(|o| o.1.len() > 1).collect();
    let mut out: Vec<(Point, f64, String)> = vec![];
    let found: Vec<_> = lying.par_iter().filter(|o| !o.told.bed && o.told.state.is_none()).map(|o| (&o.name, steps(o))).collect();
    for (name, p, high) in found.iter().flat_map(|(n, all)| all.iter().map(move |(p, h)| (n, flat(*p), *h))) {
        if held.iter().any(|(line, ring)| (if *line { near(ring, p) } else { near_ring(ring, p) }) < 0.1) {
            continue;
        }
        match out.iter_mut().find(|s| s.2 == **name && dist(s.0, p) < 0.5) { // a slit has many corners
            Some(s) => s.1 = s.1.max(round(high, 3)),
            None => out.push((p.map(|v| round(v, 2)), round(high, 3), (*name).clone())),
        }
    }
    out.sort_by(|a, b| b.1.total_cmp(&a.1));
    out
}

fn triangles(p: &crate::drawing::Painted) -> impl Iterator<Item = (Triangle, bool)> + '_ {
    let soft = SOFT.contains(&&*p.look);
    p.triangles.iter().map(move |t| (t.map(|i| p.corners[i as usize]), soft))
}

/// What of a part holds together: a ground is of one piece, a thing has one for each heap of triangles that share a corner.
struct Piece {
    part: usize,
    ground: bool,
    name: String,
    id: Option<String>,
    all: Vec<(Triangle, bool, Box3)>, // whether other things may go into it
    ends: Box3,
}

fn pieces(n: usize, part: &Part, ground: bool, zone: Option<&Box3>) -> Vec<Piece> {
    let all: Vec<(Triangle, bool, Box3)> = part.painted.iter().flat_map(triangles).map(|(t, soft)| (t, soft, ends(t))).collect();
    if all.is_empty() || zone.is_some_and(|z| !all.iter().any(|t| (0..2).all(|k| t.2[k][0] <= z[k][1] && t.2[k][1] >= z[k][0]))) {
        return vec![];
    }
    let mut groups: Vec<Vec<(Triangle, bool, Box3)>> = vec![];
    if ground {
        groups.push(all);
    } else {
        let (mut root, mut corners) = (Joined(vec![]), HashMap::new());
        let of: Vec<u32> = all.iter().map(|(t, ..)| {
            let [a, b, c] = t.map(|p| *corners.entry(p.map(|v| (v * 1000.).round_ties_even() as i64)).or_insert_with(|| root.one()));
            root.join(b, a);
            root.join(c, a);
            a
        }).collect();
        let mut at: HashMap<u32, usize> = HashMap::new();
        for (t, a) in all.into_iter().zip(of) {
            let g = *at.entry(root.top(a)).or_insert_with(|| { groups.push(vec![]); groups.len() - 1 });
            groups[g].push(t);
        }
    }
    groups.into_iter().map(|all| Piece { part: n, ground, name: part.name.clone(), id: part.told.id.clone(), ends: ends(all.iter().flat_map(|t| t.0)), all }).collect()
}

/// The squares a triangle is over, or nearly.
fn over(b: &Box3) -> impl Iterator<Item = Square> + use<> {
    let [i, j] = [0, 1].map(|k| ((b[k][0] - REST) / CELL).floor() as i32..=((b[k][1] + REST) / CELL).floor() as i32);
    i.flat_map(move |i| j.clone().map(move |j| (i, j)))
}
fn square(p: Point) -> Square {
    let [i, j] = p.map(|v| (v / CELL).floor() as i32);
    (i, j)
}

/// The triangles over each square: the piece, and which of it.
#[derive(Default)]
struct Squares {
    by: HashMap<Square, Vec<(u32, u32)>>,
    large: Vec<(u32, u32)>, // over so many that they are looked at every time: a thing drawn by mistake over kilometres
}
impl Squares {
    fn at(&self, p: Point) -> impl Iterator<Item = &(u32, u32)> {
        self.by.get(&square(p)).into_iter().flatten().chain(&self.large)
    }
    /// The triangles of the first pieces that may be near this one, some of them several times.
    fn near<'a>(&'a self, b: &Box3, pieces: u32) -> impl Iterator<Item = &'a (u32, u32)> {
        let first = move |all: &'a Vec<(u32, u32)>| all.iter().take_while(move |t| t.0 < pieces);
        let (all, some) = if large(b) { (Some(self.by.values()), None) } else { (None, Some(over(b).filter_map(|k| self.by.get(&k)))) };
        all.into_iter().flatten().chain(some.into_iter().flatten()).chain([&self.large]).flat_map(first)
    }
}
fn large(b: &Box3) -> bool {
    ((b[0][1] - b[0][0]) / CELL + 1.) * ((b[1][1] - b[1][0]) / CELL + 1.) > MANY
}

fn squares(all: &[Piece]) -> Squares {
    let mut out = Squares::default();
    for (n, p) in all.iter().enumerate() {
        for (i, t) in p.all.iter().enumerate() {
            let one = (n as u32, i as u32);
            if large(&t.2) { out.large.push(one) } else { over(&t.2).for_each(|k| out.by.entry(k).or_default().push(one)) }
        }
    }
    out
}

/// The corners of a piece, each once, in order.
fn corners(p: &Piece) -> Vec<Place> {
    let mut all: Vec<Place> = p.all.iter().flat_map(|t| t.0).collect();
    all.sort_by(|a, b| a.partial_cmp(b).unwrap());
    all.dedup();
    all
}
fn middle(all: &[Place]) -> Point {
    [0, 1].map(|k| all.iter().map(|p| p[k]).sum::<f64>() / all.len() as f64)
}
fn within(zone: Option<&[Point]>, p: Point) -> bool {
    zone.is_none_or(|z| inside(z, p))
}
/// Some twelve of them.
fn few<T: Copy>(all: &[T]) -> Vec<T> {
    all.iter().step_by((all.len() / 12).max(1)).copied().collect()
}

struct Off {
    piece: usize,
    place: Point,
    much: [i64; 2], // what is told of it, the worst first
    of: String,
}

/// One line for each thing: its worst piece, which comes first, and how many of its pieces are so.
fn by_thing(pieces: &[Piece], all: Vec<Off>, keys: [&str; 3]) -> Vec<Value> {
    let (mut out, mut at): (Vec<(Map<String, Value>, usize)>, HashMap<Option<&str>, usize>) = (vec![], HashMap::new());
    for o in all {
        let p = &pieces[o.piece];
        let i = *at.entry(p.id.as_deref()).or_insert_with(|| {
            let mut m = Map::new();
            m.insert("thing".into(), json!(p.name));
            m.insert("id".into(), json!(p.id));
            m.insert("place".into(), json!(o.place.map(|v| round(v, 2))));
            keys.iter().zip([json!(o.much[0]), json!(o.much[1]), json!(o.of)]).filter(|k| !k.0.is_empty()).for_each(|(k, v)| drop(m.insert((*k).into(), v)));
            out.push((m, 0));
            out.len() - 1
        });
        out[i].1 += 1;
    }
    out.into_iter().map(|(mut m, n)| {
        if n > 1 {
            m.insert("pieces".into(), json!(n));
        }
        Value::Object(m)
    }).collect()
}

/// Each piece with nothing under its foot from REST on, and that touches nothing that stands, the widest gap first. Two triangles touch when their
/// boxes do, REST apart: what hangs very near something is taken as held.
fn floating(all: &[Piece], cells: &Squares, zone: Option<&[Point]>) -> Vec<Off> {
    let grounds = all.iter().take_while(|p| p.ground).count() as u32; // they come first, among those of a square too
    let lies = |n: usize| all[n].all.iter().any(|(.., b)| cells.near(b, grounds).any(|(m, i)| meet(b, &all[*m as usize].all[*i as usize].2, REST)));
    let hung = |n: usize| -> Option<Off> {
        let p = &all[n];
        let [low, high] = p.ends[2];
        let mut foot: Vec<Point> = p.all.iter().flat_map(|t| t.0).filter(|q| q[2] < low + REST).map(flat).collect();
        foot.sort_by(|a, b| a.partial_cmp(b).unwrap());
        foot.dedup();
        let mid = crate::plane::mean(&foot);
        let mut gap: Option<(f64, usize)> = None;
        for q in few(&foot).into_iter().chain([mid]) {
            for (m, i) in cells.at(q) {
                let (t, _, b) = &all[*m as usize].all[*i as usize];
                if *m as usize != n && (0..2).all(|k| b[k][0] <= q[k] && q[k] <= b[k][1]) && b[2][0] <= high && holds(t, q) {
                    let z = on(t, q);
                    if z <= high && gap.is_none_or(|g| low - z < g.0) {
                        gap = Some((low - z, *m as usize));
                    }
                }
            }
            if gap.is_some_and(|g| g.0 <= REST) {
                return None;
            }
        }
        let (gap, below) = gap?;
        let place = middle(&corners(p));
        within(zone, place).then(|| Off { piece: n, place, much: [cm(gap), 0], of: all[below].name.clone() })
    };
    let hang: Vec<Option<Off>> = (0..all.len()).into_par_iter().map(|n| if all[n].ground || lies(n) { None } else { hung(n) }).collect();
    // the pieces each one touches, or none when one of them stands. `known`: those found for this one, so as not to look at them again
    let touched = |known: &mut Vec<u32>, n: usize| -> Option<Vec<u32>> {
        let mut got = vec![];
        for (.., b) in &all[n].all {
            for (m, i) in cells.near(b, u32::MAX) {
                if *m as usize != n && known[*m as usize] != n as u32 && meet(b, &all[*m as usize].all[*i as usize].2, REST) {
                    if hang[*m as usize].is_none() {
                        return None;
                    }
                    known[*m as usize] = n as u32;
                    got.push(*m);
                }
            }
        }
        Some(got)
    };
    let touch: Vec<Option<Vec<u32>>> = (0..all.len()).into_par_iter().map_init(|| vec![u32::MAX; all.len()], |known, n| hang[n].as_ref().and_then(|_| touched(known, n))).collect();
    let mut up: Vec<Option<(Off, Vec<u32>)>> = hang.into_iter().zip(touch).map(|(h, t)| h.zip(t)).collect();
    // by what stands, then by what that holds
    let mut held: Vec<usize> = (0..up.len()).filter(|n| up[*n].as_ref().is_some_and(|u| u.1.iter().any(|m| up[*m as usize].is_none()))).collect();
    let mut by: HashMap<u32, Vec<usize>> = HashMap::new();
    up.iter().enumerate().for_each(|(n, u)| u.iter().flat_map(|u| &u.1).for_each(|m| by.entry(*m).or_default().push(n)));
    while let Some(n) = held.pop() {
        if up[n].take().is_some() {
            held.extend(by.get(&(n as u32)).into_iter().flatten());
        }
    }
    let mut out: Vec<Off> = up.into_iter().flatten().map(|u| u.0).collect();
    out.sort_by_key(|o| -o.much[0]);
    out
}

/// Each piece of which more than half of the height is below the ground laid there, the most hidden first. Water hides nothing: its bed is the ground.
fn buried(all: &[Piece], bare: &[bool], cells: &Squares, zone: Option<&[Point]>) -> Vec<Off> {
    let mut out: Vec<Off> = all.par_iter().enumerate().filter(|(_, p)| !p.ground).filter_map(|(n, p)| {
        let points = corners(p);
        let place = middle(&points);
        let [low, high] = p.ends[2];
        // the highest ground at some places of it: on a slope, one alone would mislead
        let tops: Vec<(f64, &str)> = few(&points).into_iter().map(flat).filter_map(|q| {
            cells.at(q).filter(|(m, _)| bare[*m as usize]).filter_map(|(m, i)| {
                let (t, _, b) = &all[*m as usize].all[*i as usize];
                ((0..2).all(|k| b[k][0] <= q[k] && q[k] <= b[k][1]) && holds(t, q)).then(|| (on(t, q), &*all[*m as usize].name))
            }).max_by(|a, b| a.partial_cmp(b).unwrap())
        }).collect();
        let deep = tops.iter().map(|t| t.0).sum::<f64>() / tops.len().max(1) as f64 - low;
        (!tops.is_empty() && deep > DEEP.max((high - low) / 2.) && within(zone, place)).then(|| {
            let share = (100. * (deep / (high - low).max(1e-9)).min(1.)).round_ties_even() as i64;
            Off { piece: n, place, much: [cm(deep), share], of: tops.iter().max_by(|a, b| a.partial_cmp(b).unwrap()).unwrap().1.into() }
        })
    }).collect();
    out.sort_by_key(|o| (-o.much[1], -o.much[0]));
    out
}

type Net = HashMap<(i32, i32), Vec<f64>>;

/// The heights at which the upright lines of a net go in and out of a piece.
fn through(p: &Piece, c: &Box3, u: f64) -> Net {
    let mut hits = Net::new();
    let lines = |k: usize, b: &Box3| (((b[k][0] - c[k][0]) / u - SHIFT).ceil().max(0.) as i32)..=(((b[k][1].min(c[k][1]) - c[k][0]) / u - SHIFT).floor() as i32);
    for (t, soft, b) in &p.all {
        if *soft || (0..2).any(|k| b[k][1] < c[k][0] || b[k][0] > c[k][1]) {
            continue;
        }
        for i in lines(0, b) {
            for j in lines(1, b) {
                let q = [c[0][0] + (f64::from(i) + SHIFT) * u, c[1][0] + (f64::from(j) + SHIFT) * u];
                let s = shares(t, q);
                if s[1] >= 0. && s[2] >= 0. && s[1] + s[2] <= 1. {
                    hits.entry((i, j)).or_default().push(s[0] * t[0][2] + s[1] * t[1][2] + s[2] * t[2][2]);
                }
            }
        }
    }
    let low = hard(p)[2][0];
    for z in hits.values_mut() {
        if z.len() % 2 == 1 {
            z.push(low); // its underside is often not drawn
        }
        z.sort_by(f64::total_cmp);
    }
    hits
}
fn hard(p: &Piece) -> Box3 {
    ends(p.all.iter().filter(|t| !t.1).flat_map(|t| t.0))
}

/// Two things that share more than DEEP of room, each way, the deepest first. Upright lines are run through both: what is inside of one and of the
/// other is shared, and its smallest side is told.
fn crossing(all: &[Piece], hollow: &[bool], zone: Option<&[Point]>) -> Vec<Value> {
    let mut those: Vec<(usize, Box3)> = all.par_iter().enumerate().filter(|(n, p)| !p.ground && !hollow[*n]).map(|(n, p)| (n, hard(p))).filter(|(_, b)| b.iter().all(|[a, b]| b - a > DEEP)).collect(); // a board is too thin to share that much with anything
    those.sort_by(|a, b| a.1[0][0].total_cmp(&b.1[0][0]));
    let met = |(k, (n, a)): (usize, &(usize, Box3))| -> Vec<(f64, usize, usize, Point)> {
        those[k + 1..].iter().take_while(|(_, b)| b[0][0] <= a[0][1] - DEEP).filter_map(|(m, b)| {
            let (p, q) = (&all[*n], &all[*m]);
            let c = [0, 1, 2].map(|k| [a[k][0].max(b[k][0]), a[k][1].min(b[k][1])]);
            if p.id == q.id || c.iter().any(|[a, b]| b - a <= DEEP) || !within(zone, [0, 1].map(|k| (c[k][0] + c[k][1]) / 2.)) {
                return None;
            }
            let u = (DEEP / 3.).max((c[0][1] - c[0][0]) / NET).max((c[1][1] - c[1][0]) / NET);
            let mine = through(p, &c, u);
            if mine.is_empty() {
                return None;
            }
            let its = through(q, &c, u);
            let both: Vec<(f64, i32, i32)> = mine.iter().filter_map(|(k, a)| {
                let b = its.get(k)?;
                let h: f64 = a.chunks_exact(2).flat_map(|a| b.chunks_exact(2).map(move |b| (a[1].min(b[1]) - a[0].max(b[0])).max(0.))).sum();
                (h > DEEP).then_some((h, k.0, k.1))
            }).collect();
            let span = |of: fn(&(f64, i32, i32)) -> i32| Some(f64::from(both.iter().map(of).max()? - both.iter().map(of).min()? + 1));
            let long = span(|b| b.1)?.hypot(span(|b| b.2)?) * u;
            let (deep, i, j) = both.iter().copied().max_by(|a, b| a.partial_cmp(b).unwrap())?;
            let deep = wide(both.len() as f64 * u * u, long).min(deep);
            (deep > DEEP).then(|| (deep, *n, *m, [c[0][0] + (f64::from(i) + SHIFT) * u, c[1][0] + (f64::from(j) + SHIFT) * u]))
        }).collect()
    };
    let mut found: Vec<_> = those.par_iter().enumerate().flat_map_iter(met).collect();
    found.sort_by(|a, b| b.0.total_cmp(&a.0));
    let mut had = HashSet::new(); // of two things that meet at several places, the deepest
    found.into_iter().filter(|(_, n, m, _)| { let (a, b) = (&all[*n].id, &all[*m].id); had.insert((a.min(b), a.max(b))) }).map(|(deep, n, m, at)| {
        json!({"thing": all[n].name, "id": all[n].id, "into": all[m].name, "into_id": all[m].id, "place": at.map(|v| round(v, 2)), "deep_cm": cm(deep)})
    }).collect()
}

/// All that is wrong but the empty places, each kind with its worst first.
fn wrong(b: &Built, zone: Option<&[Point]>) -> [(&'static str, Vec<Value>); 4] {
    let near = zone.map(|z| ends(z.iter().map(|p| [p[0], p[1], 0.])).map(|[a, b]| [a - NEAR, b + NEAR]));
    let parts: Vec<(&Part, bool)> = b.lying.iter().map(|s| (&*s.part, true)).chain(b.standing.iter().map(|s| (&*s.part, false))).collect();
    let all: Vec<Piece> = parts.par_iter().enumerate().flat_map_iter(|(n, (p, ground))| pieces(n, p, *ground, near.as_ref())).collect();
    let cells = squares(&all);
    let of = |p: &Piece| parts[p.part].0;
    let bare: Vec<bool> = all.iter().map(|p| p.ground && of(p).painted.first().is_none_or(|q| q.look != "water") && of(p).told.state != Some(State::Missing)).collect();
    let hollow: Vec<bool> = all.iter().map(|p| matches!(of(p).told.does, Some(Does::Enclosed | Does::Covered | Does::Movable))).collect();
    let lying: Vec<&Part> = b.lying.iter().map(|s| &*s.part).collect();
    let ((slits, up), (under, met)) = rayon::join(
        || rayon::join(|| slits(&b.scene.plan.site.elements, &lying), || floating(&all, &cells, zone)),
        || rayon::join(|| buried(&all, &bare, &cells, zone), || crossing(&all, &hollow, zone)),
    );
    [
        ("slits", slits.into_iter().filter(|s| within(zone, s.0)).map(|(p, high, of)| json!({"place": p, "high_m": high, "of": of})).collect()),
        ("floating", by_thing(&all, up, ["gap_cm", "", "above"])),
        ("buried", by_thing(&all, under, ["deep_cm", "hidden_percent", "under"])),
        ("crossing", met),
    ]
}

/// The zone, its grounds outlined, and the holes in red with their number.
fn picture(all: &[Arc<Element>], [x0, x1, y0, y1]: [f64; 4], holes: &[Hole]) -> Image {
    let k = ACROSS / (x1 - x0).max(y1 - y0).max(1e-6);
    let mut im = Image::new(((x1 - x0) * k).round().max(200.) as usize, ((y1 - y0) * k).round().max(200.) as usize);
    im.pixels.as_chunks_mut::<3>().0.fill([245, 246, 243]);
    let to = |p: Point| [(p[0] - x0) * k, (p[1] - y0) * k];
    for e in all {
        let mut ring: Vec<Point> = e.shape.outline().into_iter().map(to).collect();
        if e.does != Does::Line {
            ring.extend(ring.first().copied());
        }
        ring.windows(2).for_each(|s| im.line(s[0], s[1], [120, 130, 115]));
    }
    for [x, y, x_, y_] in holes.iter().flat_map(|h| &h.boxes) {
        im.fill(to([*x, *y]), to([*x_, *y_]), [214, 40, 40]);
    }
    for (n, h) in holes.iter().enumerate() {
        let [x, y] = to(h.place);
        im.write(&(n + 1).to_string(), x.max(0.) as usize, y.max(0.) as usize);
    }
    im
}

pub fn holes(place: &Site, q: Asked) -> Answer {
    if q.everywhere && !q.about.is_empty() {
        return Err("about or everywhere, not both".into());
    }
    let b = place.built(&q.who, &q.plan)?;
    let site = &b.scene.plan.site;
    let own = if q.everywhere { None } else { place.store.now(MAIN).and_then(|v| Held::of(&v, &q.who)).and_then(|h| if let Zone::Within(ring) = h.zone { Some(ring) } else { None }) };
    let only = q.about.iter().map(|n| element(&b.scene, n)).collect::<Result<Vec<_>, _>>()?;
    let zone = if only.is_empty() { own } else {
        let [[x0, x1], [y0, y1], _] = ends(only.iter().flat_map(|e| std::iter::once(&e.shape).chain(&e.crown).flat_map(|s| s.outline())).map(|p| [p[0], p[1], 0.]));
        Some(vec![[x0 - AROUND, y0 - AROUND], [x1 + AROUND, y0 - AROUND], [x1 + AROUND, y1 + AROUND], [x0 - AROUND, y1 + AROUND]])
    };
    let zone = zone.as_deref();
    let extent = [site.extent.width_m, site.extent.height_m];
    let (mut found, wrong) = rayon::join(|| empty(&site.elements, extent, zone), || wrong(&b, zone));
    let more = found.len().saturating_sub(MOST);
    found.truncate(MOST);
    let mut o = json!({"holes": found.iter().enumerate().map(|(n, h)| json!({"n": n + 1, "place": h.place, "area_m2": h.area, "wide_m": h.wide, "long_m": h.long, "beside": beside(&site.elements, h.at)})).collect::<Vec<_>>()});
    if more > 0 {
        o["smaller_ones"] = json!(more);
    }
    o["in"] = json!(if only.is_empty() { if zone.is_some() { "your zone" } else { "the whole plan" }.to_string() } else { format!("around {}", some(only.iter().map(|e| &e.name))) });
    let mut left = Map::new();
    for (kind, mut all) in wrong {
        if all.len() > MOST {
            left.insert(kind.into(), json!(all.len() - MOST));
            all.truncate(MOST);
        }
        if !all.is_empty() {
            o[kind] = json!(all);
        }
    }
    if !left.is_empty() {
        o["not_listed"] = Value::Object(left);
        o["why"] = json!(format!("{MOST} of each at most, the worst first: set these right, then call holes again"));
    }
    o["then"] = json!(if !found.is_empty() { "look at each place in the photos (look, at), draw what is there, then call holes again" } else if !only.is_empty() { "no hole there" } else { "no hole left: every place has a ground or a thing" });
    if q.plan.is_empty() {
        // for who follows on the page, in red
        let land: Vec<Triangle> = b.lying.iter().filter(|s| s.part.told.does.is_none()).flat_map(|s| s.part.painted.iter().flat_map(triangles).map(|t| t.0)).collect();
        let at = |p: Point| land.iter().find(|t| shares(t, p).into_iter().all(|s| s >= 0.)).map_or(0., |t| round(on(t, p), 2));
        let all: Vec<Value> = found.iter().map(|h| json!({"who": q.who, "place": h.place, "z": at(h.place), "d": h.path()})).collect();
        place.did(&place.branch(&q.who), json!({"holes": all, "zone": zone, "who": q.who}));
    }
    let [x, y, _] = zone.map_or([[0., extent[0]], [0., extent[1]], [0.; 2]], |z| ends(z.iter().map(|p| [p[0], p[1], 0.])));
    let im = picture(&site.elements, [x[0], x[1], y[0], y[1]], &found);
    Ok(vec![Told::Json(o), Told::Picture(im.jpeg()?)])
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::drawing::{Painted, Told as Said};

    fn part(name: &str, does: Option<Does>, look: &str, all: &[Triangle]) -> Part {
        let painted = Painted { look: look.into(), corners: all.concat(), triangles: (0..all.len() as u32).map(|n| [3 * n, 3 * n + 1, 3 * n + 2]).collect(), ..Painted::default() };
        Part { name: name.into(), painted: Arc::new(vec![painted]), told: Said { id: does.map(|_| name.into()), does, form: None, state: does.map(|_| State::Done), heights: [None; 3], margin_m: 0., why: None, bed: false } }
    }
    /// Its top, its underside and its four sides.
    fn cube(x: f64, y: f64, z: f64, w: f64, h: f64) -> Vec<Triangle> {
        let p = |i: usize| [x + w * (i & 1) as f64, y + w * (i >> 1 & 1) as f64, z + h * (i >> 2) as f64];
        [[0, 1, 3, 2], [4, 5, 7, 6], [0, 1, 5, 4], [2, 3, 7, 6], [0, 2, 6, 4], [1, 3, 7, 5]].iter().flat_map(|q| [[p(q[0]), p(q[1]), p(q[2])], [p(q[0]), p(q[2]), p(q[3])]]).collect()
    }
    fn all(parts: &[Part]) -> (Vec<Piece>, Squares) {
        let all: Vec<Piece> = parts.iter().enumerate().flat_map(|(n, p)| pieces(n, p, n == 0, None)).collect();
        let cells = squares(&all);
        (all, cells)
    }

    #[test]
    fn what_rests_on_nothing_is_under_the_ground_or_in_another_thing_is_told() {
        let thing = |name: &str, x: f64, z: f64| part(name, Some(Does::Closed), "wood", &cube(x, 0., z, 0.2, 0.2));
        let two = part("two stones", Some(Does::Closed), "stone", &[cube(3., 0., 0., 0.2, 0.2), cube(3.5, 0., 0.08, 0.2, 0.2)].concat());
        let land = part("ground", None, "paper", &[[[-9., -9., 0.], [9., -9., 0.], [0., 9., 0.]]]);
        let (p, cells) = all(&[land, thing("lies", 0., 0.01), thing("hangs", 2., 0.3), thing("on it", 0., 0.21), two, thing("gone", -3., -0.4), thing("in it", -3.1, -0.4), thing("far arm", -2.42, 0.5), thing("arm", -2.21, 0.5), part("post", Some(Does::Closed), "wood", &cube(-2., 0., 0., 0.2, 0.9))]);
        let up: Vec<(&str, i64, String)> = floating(&p, &cells, None).into_iter().map(|o| (&*p[o.piece].name, o.much[0], o.of)).collect();
        assert_eq!(up, [("hangs", 30, "ground".to_string()), ("two stones", 8, "ground".into())]); // the far arm is held by the post, through the other
        let bare: Vec<bool> = p.iter().map(|p| p.ground).collect();
        let under: Vec<_> = buried(&p, &bare, &cells, None).into_iter().map(|o| (&*p[o.piece].name, o.much)).collect();
        assert_eq!(under, [("gone", [40, 100]), ("in it", [40, 100])]);
        let met = crossing(&p, &vec![false; p.len()], None);
        assert_eq!((met.len(), &met[0]["thing"], &met[0]["into"]), (1, &json!("in it"), &json!("gone")));
        assert!((9..=10).contains(&met[0]["deep_cm"].as_i64().unwrap()), "{met:?}"); // by the lines of the net
        assert!(crossing(&p, &vec![true; p.len()], None).is_empty());
        // a thing drawn by mistake over kilometres is found, and does not fill the memory
        let (p, cells) = all(&[part("ground", None, "paper", &[[[-9., -9., 0.], [9., -9., 0.], [0., 9., 0.]]]), part("wall", Some(Does::Closed), "wood", &cube(0., 0., 1., 9e6, 0.2))]);
        assert!(cells.by.len() < 5000 && floating(&p, &cells, None).iter().map(|o| &*p[o.piece].name).eq(["wall"]));
    }

    #[test]
    fn a_strip_nobody_drew_is_found_and_a_seam_is_not() {
        let thing = |id: &str, [x, y, a, b]: [f64; 4]| Arc::new(serde_json::from_value::<Element>(json!({"id": id, "name": id, "does": "ground", "look": "grass", "shape": {"form": "points", "points": [[x, y], [a, y], [a, b], [x, b]]}})).unwrap());
        let drawn = [thing("lawn", [0., 0., 10., 20.]), thing("path", [10.08, 0., 20., 14.]), thing("bed", [10.01, 14., 20., 20.])];
        let found = empty(&drawn, [20., 20.], None);
        assert!(found.len() == 1 && (found[0].wide - 0.08).abs() <= 0.021 && (found[0].place[0] - 10.04).abs() < 0.03, "{:?}", found.iter().map(|h| (h.place, h.wide, h.long)).collect::<Vec<_>>());
        assert_eq!(beside(&drawn, found[0].place)[..2].iter().collect::<HashSet<_>>(), HashSet::from([&"lawn", &"path"]));
        assert!(empty(&drawn, [20., 20.], Some(&[[1., 1.], [9., 1.], [9., 9.], [1., 9.]])).is_empty());
        assert_eq!(empty(&drawn[..1], [20., 20.], Some(&[[-5., -5.], [9., -5.], [9., 9.], [-5., 9.]])).len(), 0, "beyond the edge there is no plan");
    }

    #[test]
    fn a_ground_that_comes_apart_is_told() {
        let near = part("lawn", None, "grass", &[[[0., 0., 0.], [8., 0., 0.], [0., 8., 0.]], [[4., 0., 0.1], [0., 0., 0.], [4., -4., 0.]]]);
        let got = slits(&[], &[&near]);
        assert_eq!(got, [([4., 0.], 0.1, "lawn".to_string())]);
    }
}
