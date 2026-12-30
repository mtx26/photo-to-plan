//! The height of the ground anywhere, from the places where it is known. A wall may hold the ground of one side: what is known beyond one
//! tells little.
use crate::{camera::Place, plane::{Point, dist, round}, site::Survey};
use std::sync::Arc;

const NEAR: usize = 8; // places that tell a height, the closest
const SHARE: f64 = 0.7; // of the places where the ground is known, those that its margin must hold for

/// Whether p-q goes over a-b, its ends a little inside: what stands on a wall is on both sides of it.
fn over(p: Point, q: Point, [a, b]: [Point; 2]) -> bool {
    if (0..2).any(|k| p[k].max(q[k]) < a[k].min(b[k]) || a[k].max(b[k]) < p[k].min(q[k])) {
        return false;
    }
    let side = |a: Point, b: Point, p: Point| (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]);
    let mid = |t: f64| [0, 1].map(|k| p[k] + (q[k] - p[k]) * t);
    let (p, q) = (mid(0.02), mid(0.98));
    side(a, b, p) * side(a, b, q) < 0. && side(p, q, a) * side(p, q, b) < 0.
}

fn flat(p: &Place) -> Point {
    [p[0], p[1]]
}

fn first(a: &(f64, Place), b: &(f64, Place)) -> std::cmp::Ordering {
    a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal)
}

#[derive(Debug, Default, PartialEq)]
pub struct Known {
    pub places: Vec<Place>,
    pub walls: Vec<[Point; 2]>,
    rate: f64, // metres off for each metre from the closest place
}

impl Known {
    pub fn new(places: Vec<Place>, walls: Vec<[Point; 2]>) -> Self {
        let mut k = Known { places, walls, rate: 0. };
        k.sane();
        let mut rates: Vec<f64> = (0..k.places.len())
            .filter_map(|i| {
                let p = k.places[i];
                let d = k.closest(flat(&p), Some(i)).filter(|&d| d > 0.1)?;
                Some((k.level(flat(&p), Some(i)) - p[2]).abs() / d)
            })
            .collect();
        rates.sort_by(f64::total_cmp);
        k.rate = rates.get((rates.len() as f64 * SHARE) as usize).copied().unwrap_or(0.);
        k
    }

    fn walled(&self, p: Point, q: Point) -> bool {
        self.walls.iter().any(|&w| over(p, q, w))
    }

    /// Without those that no ground explains: a top clicked for a foot stands a metre above the four marks beside it. The worst goes first,
    /// and the others are judged again without it.
    fn sane(&mut self) {
        while self.places.len() > 5 {
            let off = |i: usize| {
                let p = self.places[i];
                let mut all: Vec<(f64, f64)> = self.places.iter().enumerate().filter(|(j, _)| *j != i).map(|(_, q)| (dist(flat(&p), flat(q)), q)).filter(|(d, q)| *d < 4. && !self.walled(flat(&p), flat(q))).map(|(d, q)| (d, q[2])).collect();
                all.sort_by(|a, b| a.partial_cmp(b).unwrap());
                all.truncate(5);
                if all.len() < 3 {
                    return -1.;
                }
                let mut z: Vec<f64> = all.iter().map(|v| v.1).collect();
                z.sort_by(f64::total_cmp);
                (p[2] - z[z.len() / 2]).abs() - 0.4 - 0.3 * all[all.len() / 2].0
            };
            let (i, worst) = (0..self.places.len()).map(|i| (i, off(i))).fold((0, f64::NEG_INFINITY), |a, b| if b.1 > a.1 { b } else { a });
            if worst <= 0. {
                break;
            }
            self.places.remove(i);
        }
    }

    /// What tells the height at a place: how much each counts, the closest first.
    pub fn held_by(&self, at: Point, but: Option<usize>) -> impl Iterator<Item = (f64, Place)> + '_ {
        let mut all: Vec<_> = self.places.iter().enumerate().filter(|(i, _)| Some(*i) != but).map(|(_, p)| (dist(at, flat(p)), *p)).collect();
        if all.len() > NEAR {
            all.select_nth_unstable_by(NEAR, first);
            all.truncate(NEAR);
        }
        all.sort_by(first);
        all.into_iter().map(move |(d, p)| (1. / (d * d + 0.02).powi(2) * if self.walled(at, flat(&p)) { 0.02 } else { 1. }, p))
    }

    pub fn level(&self, at: Point, but: Option<usize>) -> f64 {
        let (w, z) = self.held_by(at, but).fold((0., 0.), |(w, z), (k, p)| (w + k, z + k * p[2]));
        if w > 0. { z / w } else { 0. }
    }

    /// How far the closest place is that no wall hides.
    fn closest(&self, at: Point, but: Option<usize>) -> Option<f64> {
        let mut all: Vec<_> = self.places.iter().enumerate().filter(|(i, _)| Some(*i) != but).map(|(_, p)| (dist(at, flat(p)), *p)).collect();
        all.sort_by(first);
        all.iter().find(|(_, p)| !self.walled(at, flat(p))).map(|v| v.0)
    }

    /// How far off that height may be: as far as each known place is from what its neighbours alone tell, in proportion to how far they are.
    pub fn margin(&self, at: Point) -> f64 {
        if self.rate == 0. {
            return 0.;
        }
        self.rate * self.closest(at, None).unwrap_or_else(|| self.places.iter().map(|p| dist(at, flat(p))).fold(f64::INFINITY, f64::min))
    }
}

/// The ground of a plan: a survey, or what the marks and the feet clicked tell.
#[derive(Clone, Debug, PartialEq)]
pub enum Ground {
    Survey(Arc<Survey>),
    Known(Arc<Known>),
}

impl Ground {
    pub fn at(&self, x: f64, y: f64) -> f64 {
        match self {
            Ground::Survey(s) => s.at(x, y),
            Ground::Known(k) => k.level([round(x, 2), round(y, 2)], None),
        }
    }

    pub fn margin(&self, x: f64, y: f64) -> f64 {
        match self {
            Ground::Survey(_) => 0.,
            Ground::Known(k) => k.margin([x, y]),
        }
    }
}

/// The top of a slab: a plane, a x + b y + c; and, when it is bent, places in turn that it goes through: how far off that plane each is, and
/// whether it is level with the ground. It then goes through each, even along the line from one to the next (mean value coordinates).
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Plane {
    pub flat: Place,
    pub bent: Vec<(Point, f64, bool)>,
}

impl Plane {
    pub fn at(&self, x: f64, y: f64) -> f64 {
        let z = self.flat[0] * x + self.flat[1] * y + self.flat[2];
        let n = self.bent.len();
        if n == 0 {
            return z;
        }
        let v: Vec<Place> = self.bent.iter().map(|(p, off, _)| [p[0] - x, p[1] - y, *off]).collect();
        let far: Vec<f64> = v.iter().map(|v| v[0].hypot(v[1])).collect();
        if let Some(i) = (0..n).find(|&i| far[i] < 1e-9) {
            return z + v[i][2];
        }
        let mut tan = Vec::with_capacity(n);
        for i in 0..n {
            let j = (i + 1) % n;
            let (a, b) = (v[i], v[j]);
            let (cross, dot) = (a[0] * b[1] - a[1] * b[0], a[0] * b[0] + a[1] * b[1]);
            if cross.abs() < 1e-9 * far[i] * far[j] {
                if dot < 0. {
                    return z + (a[2] * far[j] + b[2] * far[i]) / (far[i] + far[j]); // right between them
                }
                tan.push(0.);
            } else {
                tan.push((far[i] * far[j] - dot) / cross);
            }
        }
        let (w, s) = (0..n).fold((0., 0.), |(w, s), i| {
            let k = (tan[(i + n - 1) % n] + tan[i]) / far[i];
            (w + k, s + k * v[i][2])
        });
        z + s / w
    }

    /// The plane nearest to these places; none when they are too few, or nearly on one line.
    pub fn nearest(places: &[Place]) -> Option<Self> {
        if places.len() < 3 {
            return None;
        }
        let m = [0, 1, 2].map(|k| places.iter().map(|p| p[k]).sum::<f64>() / places.len() as f64);
        let dot = |i: usize, j: usize| places.iter().map(|p| (p[i] - m[i]) * (p[j] - m[j])).sum::<f64>();
        let (xx, xy, yy, xz, yz) = (dot(0, 0), dot(0, 1), dot(1, 1), dot(0, 2), dot(1, 2));
        let d = xx * yy - xy * xy;
        if d <= 0.01 * (xx + yy).powi(2) {
            return None;
        }
        let (a, b) = ((xz * yy - yz * xy) / d, (yz * xx - xz * xy) / d);
        Some(Plane { flat: [a, b, m[2] - a * m[0] - b * m[1]], bent: vec![] })
    }
}
