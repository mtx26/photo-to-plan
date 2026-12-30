//! Shapes on the plan: the heart of an outline (`_core` of walk.py), the height of the ground (`_level` and `_margin` of solid.py), what stands
//! between a camera and a place (`hides` of ground.py), and a model put in its place (`stood` of things.py), sum for sum and in the same order.
use crate::maths::{finite, hypot, least, most, square, sum};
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
#[derive(PartialEq, Clone, Copy)]
struct Square([f64; 5]);
impl Eq for Square {}
impl Ord for Square {
    fn cmp(&self, other: &Self) -> Ordering {
        other.0.partial_cmp(&self.0).unwrap_or(Ordering::Equal) // the least first
    }
}
impl PartialOrd for Square {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}

/// The point of an outline farthest from its edge, and how far: (far, x, y). None for one that has no inside.
pub fn core(ring: &[Point], precision: f64) -> Option<[f64; 3]> {
    let end = |k: usize, f: fn(f64, f64) -> f64| ring[1..].iter().fold(ring[0][k], |a, p| f(a, p[k]));
    let (x0, y0) = (end(0, least), end(1, least));
    let (w, h) = (end(0, most) - x0, end(1, most) - y0);
    let half = most(least(w, h), most(w, h) / 50.) / 2.;
    if !(half > 0. && w > 0. && h > 0. && precision > 0. && (w / half).is_finite() && (h / half).is_finite()) {
        return None;
    }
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
    finite(&best).then_some(best)
}

/// `_cross`: whether p-q, its ends a little inside, goes over one of these walls.
fn crossed(p: Point, q: Point, walls: &[[Point; 2]]) -> bool {
    let side = |a: Point, b: Point, p: Point| (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]);
    let mid = |t: f64| -> Point { std::array::from_fn(|k| p[k] + (q[k] - p[k]) * t) };
    let (m, n) = (mid(0.02), mid(0.98));
    walls.iter().any(|&[a, b]| {
        !(0..2).any(|k| most(p[k], q[k]) < least(a[k], b[k]) || most(a[k], b[k]) < least(p[k], q[k])) && side(a, b, m) * side(a, b, n) < 0. && side(m, n, a) * side(m, n, b) < 0.
    })
}

pub const NEAR: usize = 16; // places at most that tell the height of another

/// The height of the ground at a place, from the `near` places closest to it among those where it is known, all but `but`: `_level`.
pub fn level(x: f64, y: f64, points: &[[f64; 3]], walls: &[[Point; 2]], near: usize, but: usize) -> f64 {
    let (mut close, mut m) = ([[0.; 4]; NEAR], 0);
    for (i, p) in points.iter().enumerate() {
        let q = [hypot(x - p[0], y - p[1]), p[0], p[1], p[2]];
        if i == but || (m == near && !(q < close[m - 1])) {
            continue;
        }
        m = near.min(m + 1);
        let mut j = m - 1;
        while j > 0 && q < close[j - 1] {
            close[j] = close[j - 1];
            j -= 1;
        }
        close[j] = q;
    }
    let close = &close[..m];
    let weights: [f64; NEAR] = std::array::from_fn(|i| close.get(i).map_or(0., |q| 1. / square(q[0] * q[0] + 0.02) * if crossed([x, y], [q[1], q[2]], walls) { 0.02 } else { 1. }));
    let weights = &weights[..m];
    sum(weights.iter().zip(close).map(|(w, q)| w * q[3])) / sum(weights.iter().copied())
}

/// How far the closest of them is that no wall hides; less than nothing when all are hidden.
pub fn closest(x: f64, y: f64, points: &[[f64; 3]], walls: &[[Point; 2]], but: usize) -> f64 {
    let mut best = f64::INFINITY;
    for (i, p) in points.iter().enumerate() {
        let d = if i == but { f64::INFINITY } else { hypot(x - p[0], y - p[1]) };
        if d < best && !crossed([x, y], [p[0], p[1]], walls) {
            best = d;
        }
    }
    if best.is_infinite() { -1. } else { best }
}

/// What a camera and a place are told by (`hides` of ground.py), in the order of `_Sight` of quick.py.
#[repr(C)]
pub struct Sight {
    x: f64,
    y: f64,
    dx: f64,
    dy: f64,
    ox: f64,
    oy: f64,
    clears: f64,
    d: f64,
    up: f64,
    z: f64,
    step: f64,
    end: f64,
    pub wide: i64,
    pub high: i64,
}

/// `//` of Python.
fn cell(v: f64, step: f64) -> f64 {
    let left = v % step;
    let mut n = (v - left) / step;
    if left != 0. && left < 0. {
        n -= 1.;
    }
    let whole = n.floor();
    if n == 0. {
        0.
    } else if n - whole > 0.5 {
        whole + 1.
    } else {
        whole
    }
}

/// From `at` metres on: 0 when nothing is in the way, 1 where something is, 2 where something hangs over (`hung`), for Python to look at; how far,
/// the place, the height of the sight there and just before, and the cell.
pub fn hides(s: &Sight, tall: &[f32], hung: &[u8], at: f64, mut was: f64) -> (i32, [f64; 6]) {
    let mut q = at;
    while q < s.end {
        let by = most(0., 1. - q / s.d * s.clears);
        let now = s.up + (s.z - s.up) * q / s.d;
        let (x, y) = (s.x + s.dx * q / s.d + s.ox * by, s.y + s.dy * q / s.d + s.oy * by);
        let (i, j) = (cell(x, s.step), cell(y, s.step));
        if i >= 0. && i < s.wide as f64 && j >= 0. && j < s.high as f64 {
            let k = j as usize * s.wide as usize + i as usize;
            let stands = f64::from(tall[k]) > now;
            if stands || (!hung.is_empty() && hung[k] != 0) {
                return (if stands { 1 } else { 2 }, [q, x, y, now, was, k as f64]);
            }
        }
        was = now;
        q += s.step * 0.7;
    }
    (0, [0.; 6])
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
pub const A_STAND: usize = 14; // numbers

/// Its places on the plan, in place of those of the model; no height where the ground tells it. None for a flat model, or for a number that is not finite.
pub fn stand(s: &Stand, ring: &[Point], places: &mut [[f64; 3]]) -> Option<()> {
    if !(0..3).all(|k| s.hi[k] > s.lo[k]) {
        return None;
    }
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
        if !finite(&[x, y]) {
            return None;
        }
        let z = (p[2] - s.lo[2]) / (s.hi[2] - s.lo[2]);
        *p = [x, y, if z > 1e-6 { s.low + (s.high - s.low) * z } else { f64::NAN }];
    }
    Some(())
}
