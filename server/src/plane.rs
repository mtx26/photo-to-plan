//! Outlines on the plan: whether a place is inside, how far from the edge, the largest circle that fits.
use serde::{Deserialize, Serialize};
use std::cmp::Ordering;
use std::collections::BinaryHeap;

pub type Point = [f64; 2];

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(tag = "form", rename_all = "lowercase")]
pub enum Shape {
    Points { points: Vec<Point> },
    Rectangle(Sides),
    Ellipse(Sides),
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Sides {
    pub x: f64,
    pub y: f64,
    pub length_m: f64,
    pub width_m: f64,
    #[serde(default)]
    pub angle_deg: f64,
}

impl Shape {
    pub fn outline(&self) -> Vec<Point> {
        let (s, corners): (_, Vec<Point>) = match self {
            Shape::Points { points } => return points.clone(),
            Shape::Rectangle(s) => (s, vec![[-1., -1.], [1., -1.], [1., 1.], [-1., 1.]]),
            Shape::Ellipse(s) => (s, (0..24).map(|k| (k as f64 * std::f64::consts::PI / 12.).sin_cos()).map(|(s, c)| [c, s]).collect()),
        };
        let (sin, cos) = s.angle_deg.to_radians().sin_cos();
        let put = |[u, v]: Point| {
            let (u, v) = (u * s.length_m / 2., v * s.width_m / 2.);
            [s.x + u * cos - v * sin, s.y + u * sin + v * cos]
        };
        corners.into_iter().map(put).collect()
    }
}

/// The number written with so many digits, 1 to 6, that is nearest to the exact value: heights hang on the side a place right between two goes to.
pub fn round(v: f64, digits: i32) -> f64 {
    let ten = 10f64.powi(digits);
    let (at, near) = (v * ten, (v * ten).round_ties_even());
    // the product is off by less than its last bit: only right in the middle of two is the exact value to be looked at
    if at.abs() < 1e9 && ((at - near).abs() - 0.5).abs() > 1e-6 { near / ten } else { format!("{v:.*}", digits as usize).parse().unwrap_or(v) }
}

pub fn dist(a: Point, b: Point) -> f64 {
    (a[0] - b[0]).hypot(a[1] - b[1])
}

/// The sides of a ring, the one that closes it last.
pub fn sides<T: Copy>(ring: &[T]) -> impl Iterator<Item = (T, T)> + Clone + '_ {
    (0..ring.len()).map(|i| (ring[i], ring[(i + 1) % ring.len()]))
}

/// Positive or not with the way the ring turns.
pub fn area(ring: &[Point]) -> f64 {
    sides(ring).map(|(a, b)| a[0] * b[1] - b[0] * a[1]).sum::<f64>() / 2.
}

pub fn mean(ring: &[Point]) -> Point {
    [0, 1].map(|k| ring.iter().map(|p| p[k]).sum::<f64>() / ring.len() as f64)
}

pub fn mid(a: Point, b: Point, t: f64) -> Point {
    [0, 1].map(|k| a[k] + (b[k] - a[k]) * t)
}

pub fn inside(ring: &[Point], [x, y]: Point) -> bool {
    sides(ring).filter(|([x1, y1], [x2, y2])| (*y1 > y) != (*y2 > y) && x < (x2 - x1) * (y - y1) / (y2 - y1) + x1).count() % 2 == 1
}

/// The place of a segment closest to this one.
pub fn onto(p: Point, a: Point, b: Point) -> Point {
    let (dx, dy) = (b[0] - a[0], b[1] - a[1]);
    let l = dx * dx + dy * dy;
    let t = if l > 0. { (((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l).clamp(0., 1.) } else { 0. };
    [a[0] + t * dx, a[1] + t * dy]
}

/// How far a place is from a line of several segments.
pub fn near(line: &[Point], p: Point) -> f64 {
    line.windows(2).map(|s| dist(p, onto(p, s[0], s[1]))).fold(1e9, f64::min)
}

/// The same from the edge of a ring, which is closed.
pub fn near_ring(ring: &[Point], p: Point) -> f64 {
    sides(ring).map(|(a, b)| dist(p, onto(p, a, b))).fold(1e9, f64::min)
}

/// Whether a side of an outline, or of a line, crosses a side of a zone.
pub fn crosses(ring: &[Point], zone: &[Point], line: bool) -> bool {
    let turn = |a: Point, b: Point, c: Point| (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
    let own = ring.len() - usize::from(line);
    sides(ring).take(own).any(|(a, b)| sides(zone).any(|(c, d)| turn(a, b, c) * turn(a, b, d) < 0. && turn(c, d, a) * turn(c, d, b) < 0.))
}

/// Whether an outline, or a line, has a part in a zone.
pub fn touches(ring: &[Point], zone: &[Point], line: bool) -> bool {
    ring.iter().any(|&p| inside(zone, p)) || !line && zone.iter().any(|&p| inside(ring, p)) || crosses(ring, zone, line)
}

/// A square of the search: how deep a place of it may be at most, its middle, half its side.
struct Square {
    most: f64,
    at: Point,
    half: f64,
}
impl PartialEq for Square {
    fn eq(&self, other: &Self) -> bool {
        self.cmp(other).is_eq()
    }
}
impl Eq for Square {}
impl PartialOrd for Square {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}
impl Ord for Square {
    fn cmp(&self, other: &Self) -> Ordering {
        self.most.total_cmp(&other.most)
    }
}

/// The place of an outline farthest from its edge, and how far: the largest circle that fits inside.
pub fn core(ring: &[Point], precision: f64) -> (Point, f64) {
    let depth = |p: Point| near_ring(ring, p) * if inside(ring, p) { 1. } else { -1. };
    let end = |k: usize, f: fn(f64, f64) -> f64| ring.iter().map(|p| p[k]).reduce(f).unwrap_or(0.);
    let (x0, y0) = (end(0, f64::min), end(1, f64::min));
    let (w, h) = (end(0, f64::max) - x0, end(1, f64::max) - y0);
    let half = w.min(h).max(w.max(h) / 50.) / 2.;
    if !(half > 0.) {
        return (ring.first().copied().unwrap_or_default(), 0.);
    }
    let (mut todo, mut best) = (BinaryHeap::new(), ([x0, y0], f64::NEG_INFINITY));
    let look = |at: Point, half: f64, best: &mut (Point, f64)| {
        let d = depth(at);
        if d > best.1 {
            *best = (at, d);
        }
        Square { most: d + half * std::f64::consts::SQRT_2, at, half }
    };
    for i in 0..(w / half / 2.).ceil() as i64 {
        for j in 0..(h / half / 2.).ceil() as i64 {
            todo.push(look([x0 + half * (2 * i + 1) as f64, y0 + half * (2 * j + 1) as f64], half, &mut best));
        }
    }
    for _ in 0..20000 {
        // bounds the work on a huge or twisted shape; the best found so far is kept
        let Some(Square { most, at, half }) = todo.pop() else { break };
        if most <= best.1 + precision {
            break;
        }
        for (i, j) in [(-1., -1.), (-1., 1.), (1., -1.), (1., 1.)] {
            todo.push(look([at[0] + i * half / 2., at[1] + j * half / 2.], half / 2., &mut best));
        }
    }
    let mut step = precision;
    while step > 1e-5 {
        // by small steps at the end: a shape exactly as wide as a stride must not measure less
        let (at, had) = best;
        for (i, j) in [(-1., 0.), (1., 0.), (0., -1.), (0., 1.)] {
            look([at[0] + i * step, at[1] + j * step], 0., &mut best);
        }
        if best.1 <= had {
            step /= 2.;
        }
    }
    (best.0, best.1.max(0.))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_core_of_a_rectangle_is_half_its_width_deep() {
        let ring = Shape::Rectangle(Sides { x: 3., y: 4., length_m: 6., width_m: 2., angle_deg: 30. }).outline();
        assert!((core(&ring, 0.01).1 - 1.).abs() < 1e-4);
        assert!(inside(&ring, [3., 4.]) && !inside(&ring, [3., 7.]));
        assert!((area(&ring).abs() - 12.).abs() < 1e-9);
    }
}
