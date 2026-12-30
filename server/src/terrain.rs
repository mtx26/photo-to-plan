//! The ground as flat triangles between heights read every `step` metres, cut along the walls that may hold it: it can be higher on one side of
//! them. It is cut along the shores of water too, and stays as it was: the pieces of one side can then be taken off or lowered. What is drawn on
//! it is cut along these triangles, so that it lies on it.
use crate::{camera::Place, plane::{Point, dist, inside, mean, mid, sides}, shapes::within};
use rayon::prelude::*;

const CELL: f64 = 1.; // metres between two heights of the ground
const MOST: f64 = 40000.; // cells: a larger site has larger ones

pub type Triangle = [Place; 3];
pub type Line = [Place; 2];

pub struct Terrain {
    corner: Point,
    step: f64,
    size: [f64; 2], // of a cell
    many: [usize; 2],
    pub cells: Vec<Vec<Triangle>>,
}

fn flat(p: Place) -> Point {
    [p[0], p[1]]
}

/// What each corner of a triangle counts for at a place; all positive inside it.
pub fn shares([a, b, c]: &Triangle, [x, y]: Point) -> Place {
    let d = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
    let d = if d == 0. { 1e-12 } else { d };
    let v = ((x - a[0]) * (c[1] - a[1]) - (y - a[1]) * (c[0] - a[0])) / d;
    let w = ((b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0])) / d;
    [1. - v - w, v, w]
}

pub fn on(t: &Triangle, p: Point) -> f64 {
    let s = shares(t, p);
    s[0] * t[0][2] + s[1] * t[1][2] + s[2] * t[2][2]
}

fn fan(ring: &[Place]) -> impl Iterator<Item = Triangle> + '_ {
    (1..ring.len().max(2) - 1).map(|k| [ring[0], ring[k], ring[k + 1]])
}

/// A triangle of the ground cut by a wall: along it, each piece has the height of its own side. Without `ground`, both keep that of the
/// triangle: its neighbour may not be cut there, and any other height would open a slit between them.
fn split(t: Triangle, a: Point, b: Point, ground: Option<&(dyn Fn(f64, f64) -> f64 + Sync)>) -> Vec<Triangle> {
    let l = dist(a, b);
    let (n, u) = ([-(b[1] - a[1]) / l, (b[0] - a[0]) / l], [(b[0] - a[0]) / l, (b[1] - a[1]) / l]);
    let along = |p: Place, d: Point| (p[0] - a[0]) * d[0] + (p[1] - a[1]) * d[1];
    let span = |d: Point| t.iter().map(|&p| along(p, d)).fold((f64::INFINITY, f64::NEG_INFINITY), |(a, b), v| (a.min(v), b.max(v)));
    let ((low, high), (first, last)) = (span(n), span(u));
    if high < 1e-6 || low > -1e-6 || last < 0. || first > l {
        return vec![t];
    }
    let mut out = vec![];
    for side in [1., -1.] {
        let mut part = vec![];
        for (p, q) in sides(&t) {
            let (s, e) = (side * along(p, n), side * along(q, n));
            if s >= 0. {
                part.push(p);
            }
            if s * e < 0. {
                let [x, y] = mid(flat(p), flat(q), s / (s - e));
                part.push([x, y, ground.map_or_else(|| p[2] + (q[2] - p[2]) * s / (s - e), |g| g(x + side * n[0] * 0.05, y + side * n[1] * 0.05))]);
            }
        }
        out.extend(fan(&part));
    }
    out
}

impl Terrain {
    pub fn new(ground: &(dyn Fn(f64, f64) -> f64 + Sync), corner: Point, wide: f64, high: f64, walls: &[[Point; 2]], shores: &[(Point, Point)]) -> Self {
        let step = CELL.max((wide * high / MOST).sqrt()).max(wide.max(high) / MOST); // the last one for a long and narrow site
        let many = [wide, high].map(|v| (v / step).ceil().max(1.) as usize);
        let size = [wide / many[0] as f64, high / many[1] as f64];
        let node = |i: usize, j: usize| (corner[0] + i as f64 * size[0], corner[1] + j as f64 * size[1]);
        let heights: Vec<f64> = (0..(many[0] + 1) * (many[1] + 1)).into_par_iter().map(|k| node(k % (many[0] + 1), k / (many[0] + 1))).map(|(x, y)| ground(x, y)).collect();
        let place = |i: usize, j: usize| {
            let (x, y) = node(i, j);
            [x, y, heights[j * (many[0] + 1) + i]]
        };
        let cell = |k: usize| {
            let (i, j) = (k % many[0], k / many[0]);
            let [a, b, c, d] = [place(i, j), place(i + 1, j), place(i + 1, j + 1), place(i, j + 1)];
            vec![[a, b, d], [b, c, d]]
        };
        let mut t = Terrain { corner, step, size, many, cells: (0..many[0] * many[1]).map(cell).collect() };
        let cuts = walls.iter().map(|w| (w[0], w[1], Some(ground))).chain(shores.iter().map(|s| (s.0, s.1, None)));
        for (a, b, ground) in cuts.filter(|(a, b, _)| a != b) {
            for k in t.under(&[a, b]) {
                t.cells[k] = std::mem::take(&mut t.cells[k]).into_iter().flat_map(|t| split(t, a, b, ground)).collect();
            }
        }
        t
    }

    /// The cells under the rectangle around these places.
    pub fn under(&self, ring: &[Point]) -> Vec<usize> {
        let span = |k: usize| {
            let (a, b) = ring.iter().map(|p| p[k] - self.corner[k]).fold((f64::INFINITY, f64::NEG_INFINITY), |(a, b), v| (a.min(v), b.max(v)));
            (a / self.size[k]).max(0.) as usize..(((b / self.size[k]) as i64 + 1).max(0) as usize).min(self.many[k])
        };
        let across = span(0);
        span(1).flat_map(|j| across.clone().map(move |i| (i, j))).map(|(i, j)| j * self.many[0] + i).collect()
    }

    pub fn at(&self, p: Point) -> f64 {
        let [i, j] = [0, 1].map(|k| (((p[k] - self.corner[k]) / self.size[k]).max(0.) as usize).min(self.many[k] - 1));
        let least = |t: &Triangle| shares(t, p).into_iter().fold(f64::INFINITY, f64::min);
        self.cells[j * self.many[0] + i].iter().reduce(|a, b| if least(b) > least(a) { b } else { a }).map_or(0., |t| on(t, p))
    }

    /// An outline as triangles that lie on the ground.
    pub fn laid(&self, ring: &[Point], lift: f64) -> Vec<Triangle> {
        let up = |p: Place| [p[0], p[1], p[2] + lift];
        let mut out = vec![];
        let raised: Vec<Place> = ring.iter().map(|p| [p[0], p[1], 0.]).collect();
        for t in crate::paint::triangles(&raised) {
            let t = t.map(|k| ring[k]);
            let turn = if (t[1][0] - t[0][0]) * (t[2][1] - t[0][1]) > (t[1][1] - t[0][1]) * (t[2][0] - t[0][0]) { 1. } else { -1. };
            let edges: Vec<Place> = sides(&t).map(|(p, q)| [-(q[1] - p[1]) * turn, (q[0] - p[0]) * turn, ((q[1] - p[1]) * p[0] - (q[0] - p[0]) * p[1]) * turn]).collect();
            for k in self.under(&t) {
                let [x, y] = [(k % self.many[0]) as f64 * self.size[0] + self.corner[0], (k / self.many[0]) as f64 * self.size[1] + self.corner[1]];
                let span = |e: &Place| [(x, y), (x + self.size[0], y), (x, y + self.size[1]), (x + self.size[0], y + self.size[1])].map(|(x, y)| e[0] * x + e[1] * y + e[2]).into_iter().fold((f64::INFINITY, f64::NEG_INFINITY), |(a, b), v| (a.min(v), b.max(v)));
                let (least, most) = edges.iter().map(span).fold((f64::INFINITY, f64::INFINITY), |(a, b), (lo, hi)| (a.min(lo), b.min(hi)));
                if most <= 0. {
                    continue; // the whole cell is beside it
                }
                if least >= 0. {
                    out.extend(self.cells[k].iter().map(|t| t.map(up))); // or in it
                    continue;
                }
                for own in &self.cells[k] {
                    let part: Vec<Place> = within(&t, &own.map(flat)).into_iter().map(|p| up([p[0], p[1], on(own, p)])).collect();
                    out.extend(fan(&part));
                }
            }
        }
        out
    }

    /// The part of a line over the ground, by its two ends.
    fn crossing(&self, a: Point, b: Point) -> Option<[Point; 2]> {
        let (mut from, mut to) = (0f64, 1f64);
        for k in 0..2 {
            let (d, lo, hi) = (b[k] - a[k], self.corner[k] - a[k], self.corner[k] + self.many[k] as f64 * self.size[k] - a[k]);
            if d == 0. {
                if lo > 0. || hi < 0. {
                    return None;
                }
                continue;
            }
            (from, to) = (from.max((lo / d).min(hi / d)), to.min((lo / d).max(hi / d)));
        }
        (from < to).then(|| [mid(a, b, from), mid(a, b, to)])
    }

    /// A line laid on the ground; in dashes, of the size of those of the plan.
    pub fn line(&self, line: &[Point], lift: f64, dashed: bool) -> Vec<Line> {
        let mut out = vec![];
        for s in line.windows(2) {
            let (a, b, l) = (s[0], s[1], dist(s[0], s[1]));
            if l == 0. {
                continue;
            }
            if l > 2. * (self.many[0] as f64 * self.size[0] + self.many[1] as f64 * self.size[1]) {
                // it goes far beyond the ground: only what crosses it is drawn
                out.extend(self.crossing(a, b).into_iter().flat_map(|ends| self.line(&ends, lift, dashed)));
                continue;
            }
            let (step, drawn) = if dashed { (0.4, 0.25) } else { (l / (l / self.step * 2.).ceil(), l / (l / self.step * 2.).ceil()) };
            let at = |d: f64| {
                let p = mid(a, b, (d / l).min(1.));
                [p[0], p[1], self.at(p) + lift]
            };
            out.extend((0..(l / step - 1e-9).ceil() as usize).map(|i| i as f64 * step).map(|d| [at(d), at(d + drawn)]));
        }
        out
    }
}

/// What is not under this water, of triangles or lines cut along its shore.
pub fn dry<const N: usize>(mut all: Vec<[Place; N]>, over: &[&[Point]]) -> Vec<[Place; N]> {
    for ring in over {
        let end = |k: usize, f: fn(f64, f64) -> f64, by: f64| ring.iter().map(|p| p[k]).reduce(f).unwrap_or(0.) + by;
        let (lo, hi) = ([end(0, f64::min, -1e-6), end(1, f64::min, -1e-6)], [end(0, f64::max, 1e-6), end(1, f64::max, 1e-6)]);
        all.retain(|f| !((0..2).all(|k| lo[k] <= f[0][k] && f[0][k] <= hi[k]) && inside(ring, mean(&f.map(flat)))));
    }
    all
}
