//! The 3D as a photo should show it: the same place, the same lens, the same frame, to be put beside that photo. Each pixel tells which
//! thing it is of, so that what an AI says it has checked is what it had before its eyes.
//!
//! The faces are drawn first as a perfect lens would show them: there what is straight stays so, and how far it is goes evenly. That picture
//! is bent into the photo after that, and only then does what is left to see take its colour.
use crate::{
    camera::{Camera, Lens, Place},
    colour::{Met, Paint, Turned},
    drawing::Part,
    materials::rgb,
    scene::State,
};
use rayon::prelude::*;
use std::{collections::{HashMap, HashSet}, sync::Arc};

pub const SKY: [u8; 3] = [214, 228, 238]; // the colour of what has none
const CLOSE: f64 = 0.1; // metres before the lens, where faces are cut
const LEAST: f64 = 0.05; // under which a place has no pixel
const TILE: f64 = 3.; // metres: a ground or a long wall is told apart by squares of this size, since a photo shows few of them
const FEW: usize = 60; // faces: what has fewer stays whole
const ROUGH: usize = 2; // pixels for each place tested, only to know what a picture would show

/// The faces and the lines of a piece that are made of the same.
#[derive(Debug)]
struct Group {
    paint: Paint,
    edge: [f64; 3],
    layer: usize, // 0 for what hides, 1 for what is clear, 2 for what is cloudy
    wiry: bool, // may be a wire or a twig: not a strip of a wall that was cut round its openings
    dashed: bool, // its lines, when its height is not sure
    triangles: Vec<[u32; 3]>,
    ways: Vec<[Place; 3]>, // of a smooth one: where each corner looks; none for the rest
    lines: Vec<[u32; 2]>,
}

#[derive(Debug)]
struct Piece {
    box_: [Place; 8],
    corners: Vec<Place>,
    groups: Vec<Group>,
}

/// A part of the 3D as pictures are drawn from it, worked out once: it does not change.
#[derive(Debug)]
pub struct Ready {
    pub id: Option<String>,
    pub unsure: bool, // its height is not known, or not sure
    pieces: Vec<Piece>,
}

impl Ready {
    pub fn new(part: &Part) -> Self {
        let told = &part.told;
        let land = told.does.is_none();
        let few = part.painted.iter().map(|p| p.triangles.len()).sum::<usize>() <= FEW;
        let tile = |p: Place| if few { (0, 0) } else { ((p[0] / TILE).floor() as i64, (p[1] / TILE).floor() as i64) };
        let mut at: HashMap<(i64, i64), usize> = HashMap::new();
        let mut pieces: Vec<(Piece, HashMap<[u64; 3], u32>, HashMap<usize, usize>)> = vec![];
        for (m, p) in part.painted.iter().enumerate() {
            let paint = Paint::new(p, land, told.state);
            // which piece, which group in it, and the corners there: each once, however many faces meet
            let mut put = |corners: &[u32]| {
                let places: Vec<Place> = corners.iter().map(|&i| p.corners[i as usize]).collect();
                let n = *at.entry(tile(places[0])).or_insert_with(|| {
                    pieces.push((Piece { box_: [[0.; 3]; 8], corners: vec![], groups: vec![] }, HashMap::new(), HashMap::new()));
                    pieces.len() - 1
                });
                let (piece, known, of) = &mut pieces[n];
                let g = *of.entry(m).or_insert_with(|| {
                    piece.groups.push(Group {
                        edge: rgb(&p.edge).map(|v| v * 0.92),
                        layer: if p.thin == 1. { 0 } else if p.thin > 0.5 { 2 } else { 1 },
                        wiry: !p.sheet && p.thin == 1. && !land && told.state.is_some(),
                        dashed: told.state == Some(State::Doubtful) && !land,
                        paint: paint.clone(),
                        triangles: vec![],
                        ways: vec![],
                        lines: vec![],
                    });
                    piece.groups.len() - 1
                });
                let own: Vec<u32> = places.iter().map(|q| *known.entry(q.map(f64::to_bits)).or_insert_with(|| {
                    piece.corners.push(*q);
                    piece.corners.len() as u32 - 1
                })).collect();
                (n, g, own)
            };
            let mut to = Vec::with_capacity(p.triangles.len());
            for t in &p.triangles {
                to.push(put(t));
            }
            let lines: Vec<_> = p.lines.iter().map(|l| put(l)).collect();
            for ((n, g, own), t) in to.into_iter().zip(&p.triangles) {
                let group = &mut pieces[n].0.groups[g];
                group.triangles.push([own[0], own[1], own[2]]);
                if !p.ways.is_empty() {
                    group.ways.push(t.map(|i| p.ways[i as usize]));
                }
            }
            for (n, g, own) in lines {
                pieces[n].0.groups[g].lines.push([own[0], own[1]]);
            }
        }
        let pieces = pieces.into_iter().map(|(mut p, ..)| {
            let end = |k: usize, f: fn(f64, f64) -> f64| p.corners.iter().map(|c| c[k]).reduce(f).unwrap();
            let (lo, hi) = ([0, 1, 2].map(|k| end(k, f64::min)), [0, 1, 2].map(|k| end(k, f64::max)));
            p.box_ = std::array::from_fn(|i| std::array::from_fn(|k| if i >> k & 1 == 0 { lo[k] } else { hi[k] }));
            p.corners.shrink_to_fit();
            p
        }).collect();
        Ready { id: told.id.clone(), unsure: matches!(told.state, Some(State::Doubtful | State::Missing)), pieces }
    }

    /// The corners of the box around it.
    pub fn ends(&self) -> Vec<Place> {
        let all = self.pieces.iter().flat_map(|p| [p.box_[0], p.box_[7]]);
        let Some((lo, hi)) = all.map(|p| (p, p)).reduce(|a, b| ([0, 1, 2].map(|k| a.0[k].min(b.0[k])), [0, 1, 2].map(|k| a.1[k].max(b.1[k])))) else { return vec![] };
        (0..8).map(|i| std::array::from_fn(|k| if i >> k & 1 == 0 { lo[k] } else { hi[k] })).collect()
    }
}

/// The part of a photo that is shown, in its pixels.
#[derive(Clone, Copy, Debug)]
pub struct Frame {
    pub left: f64,
    pub top: f64,
    pub wide: f64,
    pub high: f64,
}

#[derive(Debug)]
pub struct Picture {
    pub wide: usize,
    pub high: usize,
    pub pixels: Vec<u8>, // three for each
    pub seen: Vec<(String, usize)>, // how many pixels each thing has
}

/// A place in the picture of the perfect lens, the inverse of how far, and how far.
#[derive(Clone, Copy, Default)]
struct Spot {
    x: f64,
    y: f64,
    z: f64,
    far: f64,
}

/// A face that some pixel may show. Of a line, only its colour is told.
#[derive(Clone, Copy)]
struct Face<'a> {
    piece: &'a Piece,
    group: &'a Group,
    triangle: u32, // LINE for a line
    thing: u32, // NONE for what is of no thing
    steep: f64, // how much it goes away in a pixel
}
const LINE: u32 = u32::MAX;
const NONE: u32 = u32::MAX;

/// A line to draw, or half a side of a wire.
#[derive(Clone, Copy)]
struct Stroke<'a> {
    piece: &'a Piece,
    group: &'a Group,
    ends: [Place; 2], // for one that goes behind the lens
    a: Spot,
    b: Spot,
    much: f64, // of a pixel; one for a line
    thing: u32,
    whole: bool,
}

/// The inverse of how far, and the number of a face, 0 for none.
struct Layer {
    far: Vec<f64>,
    whose: Vec<u32>,
}

struct View<'a> {
    eye: &'a Camera,
    left: f64, // the picture of the perfect lens, from the middle of the photo, and its scale
    top: f64,
    k: f64,
    wide: usize,
    high: usize,
}

impl View<'_> {
    fn on(&self, p: Place) -> Spot {
        let [far, r, d] = self.eye.seen_from(p);
        if far < LEAST {
            return Spot { far, ..Spot::default() };
        }
        let (u, v, (c, s)) = (self.eye.focal * r / far, self.eye.focal * d / far, self.eye.roll);
        Spot { x: (u * c - v * s - self.left) * self.k, y: (u * s + v * c - self.top) * self.k, z: 1. / far, far }
    }

    /// What is before the lens of a line or a face of three corners: four come out at most.
    fn cut(&self, points: &[Place], far: &[f64]) -> ([Spot; 4], usize) {
        let (mut out, mut m) = ([Spot::default(); 4], 0);
        for i in 0..points.len() {
            let j = (i + 1) % points.len();
            let (here, there) = (far[i] >= CLOSE, far[j] >= CLOSE);
            if here {
                out[m] = self.on(points[i]);
                m += 1;
            }
            if here != there && m < 4 {
                let k = (CLOSE - far[i]) / (far[j] - far[i]);
                out[m] = self.on([0, 1, 2].map(|c| points[i][c] + (points[j][c] - points[i][c]) * k));
                m += 1;
            }
        }
        (out, m)
    }
}

/// A number of pixels, from 0 to `most`.
fn within(v: f64, most: usize) -> usize {
    (v.max(0.) as usize).min(most)
}

/// One face in place, its corners from the highest to the lowest: how much its depth goes in a pixel, or none when it has no row there.
#[inline]
fn put([a, b, c]: [Spot; 3], wide: usize, high: usize, layer: &mut Layer, f: u32) -> Option<f64> {
    let (y0, y1, w) = ((a.y - 0.5).ceil(), (c.y - 0.5).ceil(), wide as f64);
    if y0 == y1 || (a.x < 0. && b.x < 0. && c.x < 0.) || (a.x > w && b.x > w && c.x > w) {
        return None;
    }
    let area = (b.x - a.x) * (c.y - a.y) - (c.x - a.x) * (b.y - a.y);
    if area.abs() < 1e-9 {
        return None;
    }
    let across = ((b.z - a.z) * (c.y - a.y) - (c.z - a.z) * (b.y - a.y)) / area;
    let down = ((b.x - a.x) * (c.z - a.z) - (c.x - a.x) * (b.z - a.z)) / area;
    let long = (c.x - a.x) / (c.y - a.y);
    let first = if b.y > a.y { (b.x - a.x) / (b.y - a.y) } else { 0. };
    let last = if c.y > b.y { (c.x - b.x) / (c.y - b.y) } else { 0. };
    let mut drawn = false;
    for y in within(y0, high)..within(y1, high) {
        let at = y as f64 + 0.5;
        let l = a.x + (at - a.y) * long;
        let r = if at < b.y { a.x + (at - a.y) * first } else { b.x + (at - b.y) * last };
        let (l, r) = if l < r { (l, r) } else { (r, l) };
        let (x0, x1) = (within((l - 0.5).ceil(), wide), within((r - 0.5).ceil(), wide));
        if x0 >= x1 {
            continue;
        }
        drawn = true;
        let near = a.z + across * (x0 as f64 + 0.5 - a.x) + down * (at - a.y);
        let (far, whose) = (&mut layer.far[y * wide + x0..y * wide + x1], &mut layer.whose[y * wide + x0..y * wide + x1]);
        for (i, (v, w)) in far.iter_mut().zip(whose).enumerate() {
            let z = near + across * i as f64;
            if z > *v {
                (*v, *w) = (z, f);
            }
        }
    }
    drawn.then_some(across.abs() + down.abs())
}

/// A face thinner than a pixel, as a wire or a twig, would be on the middle of a few only: it is drawn as a line, as faint as it is thin. Its
/// longest side, and how much of a pixel half of it is: the side behind it, which nothing hides here, is drawn as well.
fn thin([a, b, c]: [Spot; 3]) -> Option<(Spot, Spot, f64)> {
    let long = |p: Spot, q: Spot| (p.x - q.x).abs() + (p.y - q.y).abs();
    let (ac, ab, bc) = (long(a, c), long(a, b), long(b, c));
    let (p, q) = if ac >= ab && ac >= bc { (a, c) } else if ab >= bc { (a, b) } else { (b, c) };
    let (size, twice) = ((p.x - q.x).hypot(p.y - q.y), ((b.x - a.x) * (c.y - a.y) - (c.x - a.x) * (b.y - a.y)).abs());
    (size > 2. && twice < 0.7 * size).then(|| (p, q, twice / size / 4.))
}

fn side(a: u32, b: u32) -> [u32; 2] {
    [a.min(b), a.max(b)]
}

/// The box of a piece, whether some of it may be in the picture.
fn shows(view: &View, box_: &[Place; 8], limit: f64) -> bool {
    let e = box_.map(|p| view.on(p));
    let end = |of: fn(&Spot) -> f64, f: fn(f64, f64) -> f64| e.iter().map(of).reduce(f).unwrap();
    if end(|s| s.far, f64::max) < CLOSE || end(|s| s.far, f64::min) > limit {
        return false;
    }
    end(|s| s.far, f64::min) < LEAST || !(end(|s| s.x, f64::max) < 0. || end(|s| s.x, f64::min) > view.wide as f64 || end(|s| s.y, f64::max) < 0. || end(|s| s.y, f64::min) > view.high as f64)
}

/// All the faces in place, and the lines to be drawn after them.
fn faces<'a>(view: &View, parts: &'a [Arc<Ready>], names: &HashMap<&str, u32>, limit: f64, picture: bool) -> ([Layer; 3], Vec<Face<'a>>, Vec<Stroke<'a>>) {
    let size = view.wide * view.high;
    let mut layers: [Layer; 3] = std::array::from_fn(|_| Layer { far: vec![0.; size], whose: vec![0; size] });
    let (mut faces, mut strokes, mut spots, mut sides): (Vec<Face>, Vec<Stroke>, Vec<Spot>, HashMap<[u32; 2], u32>) = Default::default();
    for (part, piece) in parts.iter().flat_map(|p| p.pieces.iter().map(move |q| (p, q))) {
        if !shows(view, &piece.box_, limit) {
            continue;
        }
        let thing = part.id.as_deref().map_or(NONE, |i| names[i]);
        spots.clear();
        spots.extend(piece.corners.iter().map(|&p| view.on(p)));
        let whole = spots.iter().all(|s| s.far >= CLOSE);
        for group in &piece.groups {
            sides.clear();
            let stroke = |a: Spot, b: Spot| Stroke { piece, group, ends: [[0.; 3]; 2], a, b, much: 1., thing: NONE, whole: true };
            for (j, t) in group.triangles.iter().enumerate() {
                let c = t.map(|i| spots[i as usize]);
                let (mut fan, mut m) = ([c[0], c[1], c[2], Spot::default()], 3);
                if !whole && c.iter().any(|s| s.far < CLOSE) {
                    (fan, m) = view.cut(&t.map(|i| piece.corners[i as usize]), &c.map(|s| s.far));
                }
                for i in 1..m.saturating_sub(1) {
                    let mut tri = [fan[0], fan[i], fan[i + 1]];
                    tri.sort_by(|a, b| a.y.total_cmp(&b.y));
                    if tri[2].y < 0. || tri[0].y > view.high as f64 {
                        continue;
                    }
                    if picture && group.wiry && let Some((a, b, much)) = thin(tri) {
                        for l in [side(t[0], t[1]), side(t[1], t[2]), side(t[2], t[0])] {
                            *sides.entry(l).or_default() += 1;
                        }
                        strokes.push(Stroke { much, thing, ..stroke(a, b) });
                        continue;
                    }
                    if let Some(steep) = put(tri, view.wide, view.high, &mut layers[group.layer], faces.len() as u32 + 1) {
                        faces.push(Face { piece, group, triangle: j as u32, thing, steep });
                    }
                }
            }
            if picture {
                // but the edge of a wire, drawn already
                strokes.extend(group.lines.iter().filter(|l| sides.get(&side(l[0], l[1])).is_none_or(|&n| n < 2)).map(|l| Stroke { ends: l.map(|i| piece.corners[i as usize]), whole, ..stroke(spots[l[0] as usize], spots[l[1] as usize]) }));
            }
        }
    }
    (layers, faces, strokes)
}

/// How many pixels each thing has.
#[derive(Default)]
struct Count(Vec<f64>);
impl Count {
    fn add(&mut self, thing: u32, much: f64) {
        if thing != NONE {
            self.0[thing as usize] += much;
        }
    }
}

/// The photo, what of it is shown, and at which scale.
struct Shown {
    part: Frame,
    k: f64,
    wide: usize,
    high: usize,
}

/// The lines over what is there, and the wires as a veil: a colour, and how much of what is under it is left.
fn lines<'a>(view: &View, shown: &Shown, mut strokes: Vec<Stroke<'a>>, lens: bool, out: &mut Layer, faces: &mut Vec<Face<'a>>, count: &mut Count) -> HashMap<usize, [f64; 4]> {
    let (w_, h_) = (view.wide as f64, view.high as f64);
    let mut veil = HashMap::new();
    let mut n = 0;
    while let Some(&s) = strokes.get(n) {
        n += 1; // a long one that the lens bends is cut, and its halves go to the end of the list
        let (mut a, mut b, mut much) = (s.a, s.b, s.much);
        if !s.whole && (a.far < CLOSE || b.far < CLOSE) {
            let (q, m) = view.cut(&s.ends, &[a.far, b.far]);
            if m < 2 {
                continue;
            }
            (a, b) = (q[0], q[1]);
        }
        if (a.x < 0. && b.x < 0.) || (a.x > w_ && b.x > w_) || (a.y < 0. && b.y < 0.) || (a.y > h_ && b.y > h_) {
            continue;
        }
        let long = (a.x - b.x).hypot(a.y - b.y);
        if lens {
            if long > 32. {
                let m = Spot { x: (a.x + b.x) / 2., y: (a.y + b.y) / 2., z: (a.z + b.z) / 2., far: (a.far + b.far) / 2. };
                strokes.extend([Stroke { a, b: m, whole: true, ..s }, Stroke { a: m, b, whole: true, ..s }]);
                continue;
            }
            let bend = |q: Spot| {
                let [u, v] = view.eye.bent([q.x / view.k + view.left, q.y / view.k + view.top])?;
                Some(Spot { x: (u + view.eye.centre[0] - shown.part.left) * shown.k, y: (v + view.eye.centre[1] - shown.part.top) * shown.k, ..q })
            };
            let (Some(p), Some(q)) = (bend(a), bend(b)) else { continue };
            (a, b) = (p, q);
        }
        if much < 1. {
            much = (much * (a.x - b.x).hypot(a.y - b.y) / if long != 0. { long } else { 1. }).min(0.99); // as wide as it is in the photo
        }
        let flat = (b.x - a.x).abs() > (b.y - a.y).abs();
        let (end, high) = if flat { (shown.wide, shown.high) } else { (shown.high, shown.wide) };
        if !flat {
            (a.x, a.y, b.x, b.y) = (a.y, a.x, b.y, b.x);
        }
        if a.x > b.x {
            (a, b) = (b, a);
        }
        let (x0, x1, top) = (within((a.x - 0.5).ceil(), end), within((b.x - 0.5).ceil(), end), high as f64);
        if x0 >= x1 || (a.y < 0. && b.y < 0.) || (a.y > top && b.y > top) {
            continue;
        }
        let (slope, deep) = ((b.y - a.y) / (b.x - a.x), (b.z - a.z) / (b.x - a.x));
        faces.push(Face { piece: s.piece, group: s.group, triangle: LINE, thing: NONE, steep: 0. });
        for x in x0..x1 {
            if much == 1. && s.group.dashed && (x - x0) % 5 > 2 {
                continue;
            }
            let d = x as f64 + 0.5 - a.x;
            let (y, z) = ((a.y + slope * d).ceil() - 1., a.z + deep * d);
            if !(0. <= y && y < top) {
                continue;
            }
            let i = if flat { y as usize * shown.wide + x } else { x * shown.wide + y as usize };
            // a line is on the faces it ends: they are held back by how much they go away in a pixel, or they would hide it
            let steep = (out.whose[i] as usize).checked_sub(1).map_or(0., |f| faces[f].steep);
            if z + steep < out.far[i] {
                continue;
            }
            if much < 1. {
                let v = veil.entry(i).or_insert([0., 0., 0., 1.]);
                for c in 0..3 {
                    v[c] = v[c] * (1. - much) + s.group.paint.colour[c] * 0.85 * much;
                }
                v[3] *= 1. - much;
                count.add(s.thing, much);
            } else {
                out.far[i] = out.far[i].max(z);
                out.whose[i] = faces.len() as u32;
            }
        }
    }
    veil
}

/// This part of a photo as the 3D, `across` pixels wide, a multiple of 16, without the things of `without`. `only`: no picture, just how many
/// pixels this thing has, which is much sooner.
pub fn seen(parts: &[Arc<Ready>], eye: &Camera, part: Frame, across: usize, without: &HashSet<String>, only: Option<&str>) -> Picture {
    let wide = (across / if only.is_some() { ROUGH } else { 1 }).next_multiple_of(16);
    let high = ((wide as f64 * part.high / part.wide).round_ties_even() as usize).max(1);
    let shown = Shown { part, k: wide as f64 / part.wide, wide, high };
    let kept: Vec<Arc<Ready>>;
    let parts = if without.is_empty() {
        parts
    } else {
        kept = parts.iter().filter(|p| p.id.as_ref().is_none_or(|i| !without.contains(i))).cloned().collect();
        &kept
    };
    let lens = eye.bend != 0. || eye.lens != Lens::Flat;
    let here = |u: f64, v: f64| eye.straightened([u - eye.centre[0], v - eye.centre[1]]);
    let mut view = View { eye, left: part.left - eye.centre[0], top: part.top - eye.centre[1], k: shown.k, wide, high };
    if lens {
        let rim: Vec<_> = (0..=16).map(|i| i as f64 / 16.).flat_map(|a| [(a, 0.), (a, 1.), (0., a), (1., a)]).map(|(a, b)| here(part.left + part.wide * a, part.top + part.high * b)).collect();
        let end = |k: usize, f: fn(f64, f64) -> f64| rim.iter().map(|q| q[k]).reduce(f).unwrap();
        let (left, right, top, low) = (end(0, f64::min), end(0, f64::max), end(1, f64::min), end(1, f64::max));
        let k = shown.k.min(2. * wide as f64 / (right - left)).min(2. * high as f64 / (low - top));
        view = View { eye, left, top, k, wide: ((right - left) * k).ceil() as usize + 1, high: ((low - top) * k).ceil() as usize + 1 };
    }
    // what is farther than the only thing asked for does not hide it
    let limit = only.map_or(f64::INFINITY, |id| parts.iter().filter(|p| p.id.as_deref() == Some(id)).flat_map(|p| &p.pieces).flat_map(|p| p.box_).map(|p| eye.seen_from(p)[0]).fold(0., f64::max));
    let mut names: Vec<&str> = parts.iter().filter_map(|p| p.id.as_deref()).collect();
    names.sort_unstable();
    names.dedup();
    let number = names.iter().enumerate().map(|(i, n)| (*n, i as u32)).collect();
    let (mut layers, mut faces, strokes) = faces(&view, parts, &number, limit, only.is_none());
    if lens {
        // each pixel of the photo takes what is there in the picture of the perfect lens
        let from: Vec<usize> = (0..high).into_par_iter().flat_map_iter(|y| {
            let row: Vec<_> = (0..=wide / 16).map(|x| here(part.left + (16. * x as f64 + 0.5) / shown.k, part.top + (y as f64 + 0.5) / shown.k)).collect();
            let view = &view;
            (0..wide).map(move |x| {
                let (g, h, n) = (row[x / 16], row[x / 16 + 1], (x % 16) as f64 / 16.);
                let at = |k: usize, from: f64| (g[k] + (h[k] - g[k]) * n - from) * view.k;
                within(at(1, view.top), view.high - 1) * view.wide + within(at(0, view.left), view.wide - 1)
            })
        }).collect();
        layers.par_iter_mut().for_each(|l| *l = Layer { far: from.iter().map(|&i| l.far[i]).collect(), whose: from.iter().map(|&i| l.whose[i]).collect() });
    }
    let [plain, clear, cloudy] = &mut layers;
    let mut count = Count(vec![0.; names.len()]);
    let mut tell = |l: &Layer| l.whose.iter().filter(|&&f| f != 0).for_each(|&f| count.add(faces[f as usize - 1].thing, 1.));
    tell(plain);
    for l in [&mut *clear, &mut *cloudy] {
        for ((f, z), before) in l.whose.iter_mut().zip(&l.far).zip(&plain.far) {
            if z <= before {
                *f = 0; // what a plain face hides
            }
        }
        tell(l);
    }
    let told = |count: Count, k: usize| names.iter().zip(count.0).filter(|(_, n)| *n > 0.).map(|(i, n)| (i.to_string(), n.ceil() as usize * k)).collect();
    if let Some(id) = only {
        let seen: Vec<_> = told(count, ROUGH * ROUGH);
        return Picture { wide, high, pixels: vec![], seen: seen.into_iter().filter(|s| s.0 == id).collect() };
    }
    let veil = lines(&view, &shown, strokes, lens, plain, &mut faces, &mut count);
    let mut pixels = coloured(eye, &shown, &faces, [plain, clear, cloudy]);
    for (i, v) in veil {
        for c in 0..3 {
            pixels[3 * i + c] = (v[c] + f64::from(pixels[3 * i + c]) * v[3]) as u8;
        }
    }
    Picture { wide, high, pixels, seen: told(count, 1) }
}

/// The pixels: what is seen in each takes its colour there, once.
fn coloured(eye: &Camera, shown: &Shown, faces: &[Face], [plain, clear, cloudy]: [&Layer; 3]) -> Vec<u8> {
    let (wide, step) = (shown.wide, shown.wide / 16);
    let scale = eye.focal * shown.k;
    // the same all over a face: what it is made of, turned to, lit. Only of the faces that are left to see
    let mut left = vec![false; faces.len() + 1];
    for l in [plain, clear, cloudy] {
        l.whose.iter().for_each(|&f| left[f as usize] = true);
    }
    enum Look<'a> {
        Hidden,
        Even([u8; 3]),
        Made(Turned<'a>),
    }
    let looks: Vec<Look> = faces.par_iter().with_min_len(256).enumerate().map(|(i, f)| {
        if !left[i + 1] {
            return Look::Hidden;
        }
        if f.triangle == LINE {
            return Look::Even(f.group.edge.map(|v| v as u8));
        }
        let t = f.triangle as usize;
        let turned = Turned::new(&f.group.paint, f.group.triangles[t].map(|i| f.piece.corners[i as usize]), f.group.ways.get(t).copied(), eye.at);
        if f.group.layer == 0 && f.group.paint.even() && f.group.ways.is_empty() {
            let c = turned.shade(eye.at, scale, [0., 0., -1.], 1., &mut Met::default());
            return Look::Even([0, 1, 2].map(|k| c[k] as u8));
        }
        Look::Made(turned)
    }).collect();
    let mut out = vec![0; 3 * wide * shown.high];
    out.par_chunks_exact_mut(3 * wide).enumerate().with_min_len(16).for_each_init(Met::default, |met, (y, row)| {
        // the way of each pixel, between those of a few: a lens bends little from one to the next
        let ways: Vec<Place> = (0..=step).map(|x| eye.sight([shown.part.left + (16. * x as f64 + 0.5) / shown.k, shown.part.top + (y as f64 + 0.5) / shown.k]).map(|v| v / eye.focal)).collect();
        for (x, to) in row.as_chunks_mut::<3>().0.iter_mut().enumerate() {
            let i = y * wide + x;
            let mut shade = |l: &Layer| {
                let (a, b, k) = (ways[x / 16], ways[x / 16 + 1], (x % 16) as f64 / 16.);
                match &looks[l.whose[i] as usize - 1] {
                    Look::Hidden => unreachable!("a pixel shows it"),
                    Look::Even(c) => [f64::from(c[0]), f64::from(c[1]), f64::from(c[2]), 1.],
                    Look::Made(t) => t.shade(eye.at, scale, [0, 1, 2].map(|n| a[n] + (b[n] - a[n]) * k), l.far[i], met),
                }
            };
            let mut c = if plain.whose[i] == 0 { [f64::from(SKY[0]), f64::from(SKY[1]), f64::from(SKY[2]), 1.] } else { shade(plain) };
            for l in if cloudy.far[i] > clear.far[i] { [clear, cloudy] } else { [cloudy, clear] } {
                // the farther first
                if l.whose[i] != 0 {
                    let g = shade(l);
                    for m in 0..3 {
                        c[m] = g[m] * g[3] + c[m] * (1. - g[3]);
                    }
                }
            }
            *to = [0, 1, 2].map(|m| c[m] as u8);
        }
    });
    out
}
