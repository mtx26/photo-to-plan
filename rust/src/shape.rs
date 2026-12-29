//! Shapes on the plan: the heart of an outline (`_core` of walk.py), the height of the ground (`_level` of solid.py), and a model put in
//! its place (`stood` of things.py), sum for sum and in the same order.
use crate::maths::{hypot, least, most, square, sum};
use std::cmp::Ordering;
use std::collections::BinaryHeap;

pub type Point = [f64; 2];

fn round_it(ring: &[Point]) -> impl Iterator<Item = (&Point, &Point)> {
    ring.iter().zip(ring[1..].iter().chain(&ring[..1]))
}

/// How deep a place is in an outline: less than nothing outside.
fn depth(ring: &[Point], x: f64, y: f64) -> f64 {
    let (mut inside, mut best) = (false, 1e9);
    for (&[x1, y1], &[x2, y2]) in round_it(ring) {
        if (y1 > y) != (y2 > y) && x < (x2 - x1) * (y - y1) / (y2 - y1) + x1 {
            inside = !inside;
        }
        let (dx, dy) = (x2 - x1, y2 - y1);
        let l = dx * dx + dy * dy;
        let t = if l != 0. { most(0., least(1., ((x - x1) * dx + (y - y1) * dy) / l)) } else { 0. };
        let d = hypot(x - (x1 + t * dx), y - (y1 + t * dy));
        if d < best {
            best = d;
        }
    }
    best * if inside { 1. } else { -1. }
}

/// Compared as Python does tuples of numbers.
#[derive(PartialEq, PartialOrd, Clone, Copy)]
struct Square([f64; 5]);
impl Eq for Square {}
impl Ord for Square {
    fn cmp(&self, other: &Self) -> Ordering {
        other.partial_cmp(self).unwrap_or(Ordering::Equal) // the least first
    }
}

/// The point of an outline farthest from its edge, and how far: (far, x, y).
pub fn core(ring: &[Point], precision: f64) -> [f64; 3] {
    let end = |k: usize, f: fn(f64, f64) -> f64| ring[1..].iter().fold(ring[0][k], |a, p| f(a, p[k]));
    let (x0, y0) = (end(0, least), end(1, least));
    let (w, h) = (end(0, most) - x0, end(1, most) - y0);
    let half = most(least(w, h), most(w, h) / 50.) / 2.;
    let mut todo = BinaryHeap::new();
    let look = |todo: &mut BinaryHeap<Square>, x: f64, y: f64, half: f64| {
        let d = depth(ring, x, y);
        todo.push(Square([-d - half * std::f64::consts::SQRT_2, x, y, half, d]));
        [d, x, y]
    };
    let deeper = |a: [f64; 3], b: [f64; 3]| if b > a { b } else { a };
    let mut best = [f64::NEG_INFINITY; 3];
    for i in 0..(w / half / 2.).ceil() as i64 {
        for j in 0..(h / half / 2.).ceil() as i64 {
            best = deeper(best, look(&mut todo, x0 + half * (2 * i + 1) as f64, y0 + half * (2 * j + 1) as f64, half));
        }
    }
    for _ in 0..20000 {
        let Some(Square([limit, x, y, half, _])) = todo.pop() else { break };
        if -limit <= best[0] + precision {
            break;
        }
        for (i, j) in [(-1., -1.), (-1., 1.), (1., -1.), (1., 1.)] {
            best = deeper(best, look(&mut todo, x + i * half / 2., y + j * half / 2., half / 2.));
        }
    }
    let mut step = precision;
    while step > 1e-5 {
        // finish by small steps
        let [d, x, y] = best;
        for (i, j) in [(-1., 0.), (1., 0.), (0., -1.), (0., 1.)] {
            best = deeper(best, [depth(ring, x + i * step, y + j * step), x + i * step, y + j * step]);
        }
        if best[0] <= d {
            step /= 2.;
        }
    }
    best
}

/// `_cross`: whether p-q goes over a-b, its ends a little inside.
fn cross(p: Point, q: Point, a: Point, b: Point) -> bool {
    if (0..2).any(|k| most(p[k], q[k]) < least(a[k], b[k]) || most(a[k], b[k]) < least(p[k], q[k])) {
        return false;
    }
    let side = |a: Point, b: Point, p: Point| (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]);
    let mid = |t: f64| std::array::from_fn(|k| p[k] + (q[k] - p[k]) * t);
    let (p, q) = (mid(0.02), mid(0.98));
    side(a, b, p) * side(a, b, q) < 0. && side(p, q, a) * side(p, q, b) < 0.
}

/// The height of the ground at a place, from the `near` places closest to it where it is known.
pub fn level(x: f64, y: f64, points: &[[f64; 3]], walls: &[[Point; 2]], near: usize) -> f64 {
    let mut all: Vec<_> = points.iter().map(|p| (hypot(x - p[0], y - p[1]), p)).collect();
    all.sort_by(|a, b| a.partial_cmp(b).unwrap_or(Ordering::Equal));
    all.truncate(near);
    let weights: Vec<f64> = all.iter().map(|(d, p)| 1. / square(d * d + 0.02) * if walls.iter().any(|w| cross([x, y], [p[0], p[1]], w[0], w[1])) { 0.02 } else { 1. }).collect();
    sum(weights.iter().zip(&all).map(|(w, (_, p))| w * p[2])) / sum(weights.iter().copied())
}

/// Where a model goes: the ends of its box, its place in its outline, its length and its width there, and its heights.
#[repr(C)]
pub struct Stand {
    lo: [f64; 3],
    hi: [f64; 3],
    at: Point,
    cos: f64,
    sin: f64,
    long: f64,
    wide: f64,
    low: f64,
    high: f64,
}

/// Its places on the plan, in place of those of the model; no height where the ground tells it.
pub fn stand(s: &Stand, ring: &[Point], places: &mut [[f64; 3]]) {
    let unit = |p: &[f64; 3]| [(0, s.long), (1, s.wide)].map(|(k, l)| (p[k] - (s.lo[k] + s.hi[k]) / 2.) / (s.hi[k] - s.lo[k]) * l);
    let turned = |x: f64, y: f64| [s.at[0] + x * s.cos - y * s.sin, s.at[1] + x * s.sin + y * s.cos];
    let mut small: f64 = 1.;
    for p in &*places {
        let [x, y] = unit(p);
        let [x, y] = turned(x, y);
        let (dx, dy) = (x - s.at[0], y - s.at[1]);
        for (a, b) in round_it(ring) {
            let (ex, ey) = (b[0] - a[0], b[1] - a[1]);
            let det = dx * ey - dy * ex;
            if det.abs() > 1e-12 {
                let t = ((a[0] - s.at[0]) * ey - (a[1] - s.at[1]) * ex) / det;
                let q = ((a[0] - s.at[0]) * dy - (a[1] - s.at[1]) * dx) / det;
                if t > 1e-9 && (-1e-9..=1. + 1e-9).contains(&q) {
                    small = least(small, t);
                }
            }
        }
    }
    for p in places {
        let [x, y] = unit(p);
        let [x, y] = turned(x * small, y * small);
        let z = (p[2] - s.lo[2]) / (s.hi[2] - s.lo[2]);
        *p = [x, y, if z > 1e-6 { s.low + (s.high - s.low) * z } else { f64::NAN }];
    }
}
