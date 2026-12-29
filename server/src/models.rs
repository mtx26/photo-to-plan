//! What small things look like: a model is data, never code. A few plain shapes, in metres at the usual size of the thing: x to its right,
//! y to its front, z up. It is then stretched to the outline and the height the plan tells, and never goes past them.
use crate::camera::Place;
use crate::faces::{Faces, Kind, ends};
use crate::plane::{Point, Shape, dist, sides};
use serde::Deserialize;
use std::f64::consts::PI;
use std::sync::Arc;

#[derive(Clone, Debug, Deserialize)]
pub struct Model {
    pub look: Option<String>,
    pub size: Option<[f64; 3]>, // as it was made; else that of its parts
    pub parts: Vec<Part>,
}

#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Part {
    #[serde(rename = "box")]
    pub block: Option<Place>,
    pub ball: Option<Place>,
    pub lathe: Option<Vec<[f64; 2]>>,
    pub bar: Option<Vec<Place>>,
    pub plate: Option<Vec<Point>>,
    pub cloth: Option<Vec<Vec<Place>>>,
    pub top: Option<[f64; 2]>,
    pub sides: Option<usize>,
    pub r: Option<Thick>,
    pub thick: Option<f64>,
    pub look: Option<String>,
    pub at: Place,
    pub turn: Place,
    pub repeat: Repeats,
    pub mirror: String,
    pub above: Option<bool>, // false: left out of the thing seen from above
    pub smooth: bool,
}

#[derive(Clone, Debug, Deserialize)]
#[serde(untagged)]
pub enum Thick {
    One(f64),
    Each(Vec<f64>),
}

#[derive(Clone, Debug, Deserialize)]
#[serde(untagged)]
pub enum Repeats {
    One(Repeat),
    Each(Vec<Repeat>),
}
impl Default for Repeats {
    fn default() -> Self {
        Repeats::Each(vec![])
    }
}

#[derive(Clone, Debug, Deserialize)]
#[serde(untagged)]
pub enum Repeat {
    Places {
        places: Vec<Vec<f64>>, // each with its turn and its size, or not
    },
    Steps {
        n: usize,
        #[serde(default)]
        step: Place,
        #[serde(default)]
        turn: f64,
        #[serde(default)]
        about: Point,
        #[serde(default = "one")]
        size: f64,
    },
}
fn one() -> f64 {
    1.
}

/// The rings of one shape, not yet given a look.
#[derive(Default)]
struct Rings {
    corners: Vec<Place>,
    ends: Vec<usize>,
}

impl Rings {
    /// A ring without the corners that are where the one before is: one closed to a point leaves triangles.
    fn push(&mut self, ring: &[Place]) {
        let from = self.corners.len();
        let apart = |i: &usize| {
            let (a, b) = (ring[*i], ring[(i + ring.len() - 1) % ring.len()]);
            [0, 1, 2].map(|k| (a[k] - b[k]).powi(2)).iter().sum::<f64>().sqrt() > 1e-6
        };
        self.corners.extend((0..ring.len()).filter(apart).map(|i| ring[i]));
        if self.corners.len() < from + 3 {
            self.corners.truncate(from);
        } else {
            self.ends.push(self.corners.len());
        }
    }

    fn iter(&self) -> impl Iterator<Item = &[Place]> {
        let mut from = 0;
        self.ends.iter().map(move |&end| &self.corners[std::mem::replace(&mut from, end)..end])
    }

    /// The skin between rings of as many places, closed at both ends.
    fn skin(rings: &[Vec<Place>]) -> Self {
        let mut out = Rings::default();
        let n = rings[0].len();
        let ribbon = n == 2; // one side is enough, both are drawn
        for two in rings.windows(2) {
            for i in usize::from(ribbon)..n {
                let h = (i + n - 1) % n;
                out.push(&[two[0][h], two[0][i], two[1][i], two[1][h]]);
            }
        }
        if !ribbon {
            out.push(&rings[0].iter().rev().copied().collect::<Vec<_>>());
            out.push(&rings[rings.len() - 1]);
        }
        out
    }

    /// As many copies as there are ways of putting a place.
    fn copied<F: Fn(Place) -> Place>(self, ways: impl IntoIterator<Item = F>) -> Self {
        let mut out = Rings::default();
        for put in ways {
            let from = out.corners.len();
            out.corners.extend(self.corners.iter().map(|&p| put(p)));
            out.ends.extend(self.ends.iter().map(|e| from + e));
        }
        out
    }
}

/// A sum with what each step of it loses given back, as Python does. The way of a cloth that hangs upright or closes on itself, which comes
/// to nothing, hangs on it: the models of existing plans keep theirs.
fn sum(v: impl Iterator<Item = f64>) -> f64 {
    let (mut all, mut lost) = (0f64, 0.);
    for x in v {
        let t = all + x;
        lost += if all.abs() >= x.abs() { (all - t) + x } else { (x - t) + all };
        all = t;
    }
    all + lost
}

fn circle(r: f64, z: f64, n: usize) -> Vec<Place> {
    (0..n).map(|i| (2. * PI * (i as f64 + 0.5) / n as f64).sin_cos()).map(|(s, c)| [r * c, r * s, z]).collect()
}

fn along(places: &[Place], thick: &[f64], n: usize) -> Rings {
    let long = |v: Place| Some((v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).sqrt()).filter(|&l| l > 0.).unwrap_or(1.);
    let last = places.len() - 1;
    let ways: Vec<Place> = (0..=last)
        .map(|i| {
            let (a, b) = (places[i.saturating_sub(1)], places[(i + 1).min(last)]);
            let d = [0, 1, 2].map(|k| b[k] - a[k]);
            let l = long(d);
            d.map(|v| v / l)
        })
        .collect();
    let most = |k: usize| ways.iter().map(|d| d[k].abs()).fold(0., f64::max);
    let least = (1..3).fold(0, |a, k| if most(k) < most(a) { k } else { a }); // the axis it goes least along: the bar does not twist on its way
    let rings: Vec<_> = places
        .iter()
        .zip(&ways)
        .zip(thick)
        .map(|((p, d), r)| {
            let u = [0, 1, 2].map(|j| f64::from(j == least) - d[least] * d[j]);
            let l = long(u);
            let u = u.map(|v| v / l);
            let v = [d[1] * u[2] - d[2] * u[1], d[2] * u[0] - d[0] * u[2], d[0] * u[1] - d[1] * u[0]];
            let turn = if n == 2 { 0. } else { 0.5 };
            let r = if n == 4 { r * 2f64.sqrt() } else { *r }; // a square one is as thick as it says
            (0..n)
                .map(|i| {
                    let (s, c) = (2. * PI * (i as f64 + turn) / n as f64).sin_cos();
                    [0, 1, 2].map(|j| p[j] + r * (c * u[j] + s * v[j]))
                })
                .collect()
        })
        .collect();
    Rings::skin(&rings)
}

/// The faces of one shape where it is written, and whether its sides are round.
fn shaped(p: &Part) -> (Rings, Kind) {
    let n = p.sides.unwrap_or(8);
    if let Some([l, w, h]) = p.block {
        let ring = |l: f64, w: f64, z: f64| [[-1., -1.], [1., -1.], [1., 1.], [-1., 1.]].map(|[i, j]: Point| [i * l / 2., j * w / 2., z]).to_vec();
        let [a, b] = p.top.unwrap_or([l, w]);
        return (Rings::skin(&[ring(l, w, 0.), ring(a, b, h)]), Kind::Wall);
    }
    if let Some([l, w, h]) = p.ball {
        let m = (n / 2).max(2);
        let ring = |i: usize| {
            let (s, c) = (PI * i as f64 / m as f64).sin_cos();
            circle(s, h * (1. - c) / 2., n).into_iter().map(|[x, y, z]| [x * l / 2., y * w / 2., z]).collect()
        };
        return (Rings::skin(&(0..=m).map(ring).collect::<Vec<_>>()), Kind::Curve);
    }
    if let Some(profile) = &p.lathe {
        return (Rings::skin(&profile.iter().map(|&[r, z]| circle(r, z, n)).collect::<Vec<_>>()), if n < 5 { Kind::Wall } else { Kind::Curve });
    }
    if let Some(places) = &p.bar {
        let n = p.sides.unwrap_or(4);
        let each = match &p.r {
            Some(Thick::Each(r)) => r.clone(),
            Some(Thick::One(r)) => vec![*r; places.len()],
            None => vec![0.02; places.len()],
        };
        return (along(places, &each, n), if n == 4 { Kind::Wall } else { Kind::Curve });
    }
    if let Some(rows) = &p.cloth {
        let mut out: Vec<[Place; 3]> = vec![];
        for two in rows.windows(2) {
            for i in 0..two[0].len() - 1 {
                let (a, b) = (&two[0], &two[1]);
                out.extend([[a[i], a[i + 1], b[i + 1]], [a[i], b[i + 1], b[i]]].into_iter().filter(|[a, b, c]| a != b && b != c && a != c));
            }
        }
        // seen from above whichever way its rows go
        let up = sum(out.iter().map(|[a, b, c]| (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1]))) >= 0.;
        let corners: Vec<_> = out.into_iter().flat_map(|[a, b, c]| if up { [a, b, c] } else { [c, b, a] }).collect();
        return (Rings { ends: (1..=corners.len() / 3).map(|i| 3 * i).collect(), corners }, Kind::Curve);
    }
    let mut ring = p.plate.clone().unwrap_or_default();
    if crate::plane::area(&ring) <= 0. {
        ring.reverse();
    }
    let at = |z: f64| ring.iter().map(|q| [q[0], q[1], z]).collect();
    (Rings::skin(&[at(0.), at(p.thick.unwrap_or(0.02))]), Kind::Wall)
}

fn spun(mut p: Place, deg: f64, i: usize, j: usize) -> Place {
    if deg != 0. {
        let (s, c) = deg.to_radians().sin_cos();
        (p[i], p[j]) = (p[i] * c - p[j] * s, p[i] * s + p[j] * c);
    }
    p
}

impl Part {
    /// How many triangles it is made of, told without making its copies.
    pub fn triangles(&self) -> usize {
        let each = match &self.repeat {
            Repeats::One(r) => std::slice::from_ref(r),
            Repeats::Each(r) => r,
        };
        let copies: usize = each.iter().map(|r| match r { Repeat::Places { places } => places.len(), Repeat::Steps { n, .. } => *n }).product();
        (shaped(self).0.iter().map(|f| f.len() - 2).sum::<usize>() * copies) << self.mirror.len()
    }

    fn rings(&self) -> (Rings, Kind) {
        let (mut rings, kind) = shaped(self);
        for q in &mut rings.corners {
            let p = spun(spun(spun(*q, self.turn[0], 1, 2), self.turn[1], 2, 0), self.turn[2], 0, 1);
            *q = [0, 1, 2].map(|k| p[k] + self.at[k]);
        }
        let each = match &self.repeat {
            Repeats::One(r) => std::slice::from_ref(r),
            Repeats::Each(r) => r,
        };
        for r in each {
            rings = match r {
                Repeat::Places { places } => rings.copied(places.iter().map(|q| {
                    let (turn, size) = (q.get(3).copied().unwrap_or(0.), q.get(4).copied().unwrap_or(1.));
                    move |p| {
                        let p = spun(p, turn, 0, 1);
                        [0, 1, 2].map(|k| p[k] * size + q[k])
                    }
                })),
                Repeat::Steps { n, step, turn, about, size } => rings.copied((0..*n).map(|i| {
                    let ((s, c), k) = ((turn * i as f64).to_radians().sin_cos(), size.powi(i as i32));
                    move |p: Place| {
                        let (u, v) = (p[0] - about[0], p[1] - about[1]);
                        [about[0] + (u * c - v * s) * k + step[0] * i as f64, about[1] + (u * s + v * c) * k + step[1] * i as f64, p[2] * k + step[2] * i as f64]
                    }
                })),
            };
        }
        for way in self.mirror.bytes() {
            let axis = usize::from(way == b'y');
            let (had, ends) = (rings.corners.len(), rings.ends.len());
            let mut from = 0;
            for e in 0..ends {
                let to = rings.ends[e];
                for i in (from..to).rev() {
                    // the other way round, so that its outside stays outside
                    let mut p = rings.corners[i];
                    p[axis] = -p[axis];
                    rings.corners.push(p);
                }
                rings.ends.push(had + to);
                from = to;
            }
        }
        (rings, kind)
    }
}

impl Model {
    /// Its faces, in its own metres. `own`: what the thing itself is made of, for the shapes that say nothing else.
    pub fn built(&self, own: &str) -> Faces {
        let mut out = Faces::default();
        let own: Arc<str> = own.into();
        for p in &self.parts {
            let look = p.look.as_deref().map_or_else(|| own.clone(), Arc::from);
            let (rings, kind) = p.rings();
            for f in rings.iter() {
                out.push(kind, p.smooth, &look, f.iter().copied());
            }
        }
        out
    }

    /// The model on the plan, inside the outline, from the ground to its height. `front`: which way it looks, when that is told.
    pub fn stood(&self, shape: &Shape, ring: &[Point], low: f64, high: f64, ground: impl Fn(f64, f64) -> f64, look: &str, front: Option<f64>) -> Faces {
        let mut out = self.built(look);
        if let Some(seat) = Seat::of(&out.corners, shape, ring, front) {
            for p in &mut out.corners {
                let [x, y] = seat.at(p);
                let z = (p[2] - seat.lo[2]) / (seat.hi[2] - seat.lo[2]);
                *p = [x, y, if z > 1e-6 { low + (high - low) * z } else { ground(x, y) }];
            }
        }
        out
    }
}

/// Where a model goes in an outline.
pub struct Seat {
    lo: Place,
    hi: Place,
    at: Point,
    turn: (f64, f64), // sine, cosine
    pub length: f64,
    pub width: f64,
    pub smaller: f64, // how much, to stay inside: 1 when it already was
}

impl Seat {
    pub fn of(corners: &[Place], shape: &Shape, ring: &[Point], front: Option<f64>) -> Option<Self> {
        let (lo, hi) = ends(corners)?;
        let (at, deg, length, width) = frame(shape, ring, hi[0] - lo[0] >= hi[1] - lo[1], front);
        let mut seat = Seat { lo, hi, at, turn: deg.to_radians().sin_cos(), length, width, smaller: 1. };
        let mut least: f64 = 1.;
        for p in corners {
            let [x, y] = seat.at(p);
            let (dx, dy) = (x - at[0], y - at[1]);
            for (a, b) in sides(ring) {
                let (ex, ey) = (b[0] - a[0], b[1] - a[1]);
                let det = dx * ey - dy * ex;
                if det.abs() > 1e-12 {
                    let t = ((a[0] - at[0]) * ey - (a[1] - at[1]) * ex) / det;
                    let q = ((a[0] - at[0]) * dy - (a[1] - at[1]) * dx) / det;
                    if t > 1e-9 && (-1e-9..=1. + 1e-9).contains(&q) {
                        least = least.min(t);
                    }
                }
            }
        }
        (seat.length, seat.width, seat.smaller) = (length * least, width * least, least);
        Some(seat)
    }

    fn at(&self, p: &Place) -> Point {
        let along = |k: usize, l: f64| (p[k] - (self.lo[k] + self.hi[k]) / 2.) / (self.hi[k] - self.lo[k]) * l;
        let (x, y, (s, c)) = (along(0, self.length), along(1, self.width), self.turn);
        [self.at[0] + x * c - y * s, self.at[1] + x * s + y * c]
    }
}

/// The middle of the place a model has in an outline, its direction x in degrees, its length and its width. Its front looks to `front` as near
/// as the sides allow; else its longer side goes along the longer one.
pub fn frame(shape: &Shape, ring: &[Point], long: bool, front: Option<f64>) -> (Point, f64, f64, f64) {
    let deg = match shape {
        Shape::Rectangle(s) | Shape::Ellipse(s) => s.angle_deg,
        Shape::Points { .. } => {
            let mm = |s: (Point, Point)| (dist(s.0, s.1) * 1000.).round();
            let (a, b) = sides(ring).reduce(|a, b| if mm(b) > mm(a) { b } else { a }).unwrap_or_default();
            (b[1] - a[1]).atan2(b[0] - a[0]).to_degrees()
        }
    };
    let (s, c) = deg.to_radians().sin_cos();
    let span = |f: &dyn Fn(&Point) -> f64| ring.iter().map(f).fold((f64::INFINITY, f64::NEG_INFINITY), |(a, b), v| (a.min(v), b.max(v)));
    let ((u0, u1), (v0, v1)) = (span(&|p| p[0] * c + p[1] * s), span(&|p| p[1] * c - p[0] * s));
    let (u, v, l, w) = ((u0 + u1) / 2., (v0 + v1) / 2., u1 - u0, v1 - v0);
    let k = match front {
        Some(f) => ((f - 90. - deg) / 90.).round_ties_even().rem_euclid(4.),
        None => f64::from(long && w > l * 1.05 || !long && l > w * 1.05),
    };
    let (l, w) = if k % 2. == 1. { (w, l) } else { (l, w) };
    ([u * c - v * s, u * s + v * c], deg + 90. * k, l, w)
}
