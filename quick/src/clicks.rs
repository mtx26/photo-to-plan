//! What the photos tell at each step of the adjustment: `Net.clicks` of net.py, with `Camera` of camera.py and the views from above of
//! photos.py, sum for sum and in the same order.
use crate::maths::{cos, hypot, sin, square, sum};

type Pair = (f64, f64);

/// `bent` of camera.py. `half2`: the square of half the width.
fn bent(u: f64, v: f64, bend: f64, half2: f64, tube: f64) -> Option<Pair> {
    let k = 1. - bend * (u * u + v * v) / half2;
    if !(0.2 < k && k < 2.) {
        return None;
    }
    let (u, v) = (u / k, v / k);
    if tube > 0. {
        let a = (u / tube).atan();
        return Some((tube * a, v * cos(a)));
    }
    let r = if tube != 0. { hypot(u, v) } else { 0. };
    if r == 0. {
        return Some((u, v));
    }
    let k = -tube * (r / -tube).atan() / r;
    Some((u * k, v * k))
}

fn unbent(mut u: f64, mut v: f64, bend: f64, half2: f64, tube: f64) -> Pair {
    if tube > 0. {
        let a = (u / tube).clamp(-1.5, 1.5);
        (u, v) = (tube * a.tan(), v / cos(a));
    } else if tube != 0. {
        let r = hypot(u, v);
        if r != 0. {
            let k = -tube * (r / -tube).min(1.5).tan() / r;
            (u, v) = (u * k, v * k);
        }
    }
    let q = bend * (u * u + v * v) / half2;
    if q == 0. {
        return (u, v);
    }
    let k = ((1. + 4. * q).max(0.).sqrt() - 1.) / (2. * q);
    (u * k, v * k)
}

enum Eye {
    Above { at: Pair, half: Pair, c: f64, s: f64 },
    Photo(Camera),
}

struct Camera {
    at: [f64; 3],
    focal: f64,
    bend: f64,
    half2: f64,
    centre: Pair,
    tube: f64,
    cos: f64,
    sin: f64,
    up: Pair,
    fwd: [f64; 3],
    right: [f64; 3],
    down: [f64; 3],
}

impl Camera {
    fn ahead(&self, p: [f64; 3]) -> [f64; 3] {
        let [dx, dy, dz] = std::array::from_fn(|k| p[k] - self.at[k]);
        let (f, r, d) = (&self.fwd, &self.right, &self.down);
        [dx * f[0] + dy * f[1] + dz * f[2], dx * r[0] + dy * r[1], dx * d[0] + dy * d[1] + dz * d[2]]
    }

    fn project(&self, p: [f64; 3]) -> Option<Pair> {
        let [f, r, w] = self.ahead(p);
        if f < 0.05 {
            return None;
        }
        let (u, v) = (self.focal * r / f, self.focal * w / f);
        let uv = bent(u * self.cos - v * self.sin, u * self.sin + v * self.cos, self.bend, self.half2, self.tube)?;
        Some((self.centre.0 + uv.0, self.centre.1 + uv.1))
    }

    /// How the pixel moves with x, y, height_m, yaw_deg, pitch_deg, roll_deg, focal_px and distortion.
    fn slopes(&self, p: [f64; 3]) -> Option<[Pair; 8]> {
        let [f, r, w] = self.ahead(p);
        let (focal, c, s, (cb, sb), turn) = (self.focal, self.cos, self.sin, self.up, std::f64::consts::PI / 180.);
        let (u, v) = (focal * r / f, focal * w / f);
        let (p, q, bend, half2, tube) = (u * c - v * s, u * s + v * c, self.bend, self.half2, self.tube);
        let a = bent(p, q, bend, half2, tube)?;
        let (b, h, k) = (if bend < 0. { 1e-6 } else { -1e-6 }, if p > 0. { -0.001 } else { 0.001 }, if q > 0. { -0.001 } else { 0.001 });
        let slope = |e: Pair, d: f64| ((e.0 - a.0) / d, (e.1 - a.1) / d);
        let (pu, pv) = slope(bent(p + h, q, bend, half2, tube)?, h);
        let (qu, qv) = slope(bent(p, q + k, bend, half2, tube)?, k);
        let by_bend = slope(bent(p, q, bend + b, half2, tube)?, b);
        let moved = |[df, dr, dw]: [f64; 3]| {
            let (i, j) = ((focal * dr - u * df) / f, (focal * dw - v * df) / f);
            let (i, j) = (i * c - j * s, i * s + j * c);
            (i * pu + j * qu, i * pv + j * qv)
        };
        let axis = |k: usize| moved([-self.fwd[k], -self.right[k], -self.down[k]]);
        let (tu, tv) = if tube != 0. { slope(bent(p, q, bend, half2, tube * (1. + 1e-6))?, 1e-6) } else { (0., 0.) };
        Some([
            axis(0),
            axis(1),
            axis(2),
            moved([cb * r * turn, (sb * w - cb * f) * turn, -sb * r * turn]),
            moved([w * turn, 0., -f * turn]),
            ((p * qu - q * pu) * turn, (p * qv - q * pv) * turn),
            ((p * pu + q * qu + tu) / focal, (p * pv + q * qv + tv) / focal),
            by_bend,
        ])
    }

    /// The direction of what is seen at a pixel, in the axes of the photo then in the site.
    fn unrolled(&self, (u, v): Pair) -> Pair {
        let (u, v) = unbent(u - self.centre.0, v - self.centre.1, self.bend, self.half2, self.tube);
        (u * self.cos + v * self.sin, -u * self.sin + v * self.cos)
    }

    fn upright(&self, uv: Pair, x: f64, y: f64) -> Option<Pair> {
        let (u, v) = self.unrolled(uv);
        let d: [f64; 3] = std::array::from_fn(|i| self.focal * self.fwd[i] + u * self.right[i] + v * self.down[i]);
        let flat = hypot(d[0], d[1]);
        self.project([x, y, self.at[2] + d[2] / if flat == 0. { 1e-9 } else { flat } * hypot(x - self.at[0], y - self.at[1])])
    }

    /// `_straight` of photos.py, or `_upright`.
    fn off(&self, line: &[Pair], upright: bool) -> Vec<f64> {
        let points: Vec<Pair> = line.iter().map(|&p| self.unrolled(p)).collect();
        let n = points.len() as f64;
        let (mx, my) = (sum(points.iter().map(|p| p.0)) / n, sum(points.iter().map(|p| p.1)) / n);
        if upright {
            let pitch = (-self.fwd[2]).asin();
            let (dx, dy) = (mx * sin(pitch), my * sin(pitch) - self.focal * cos(pitch));
            let n = hypot(dx, dy);
            return points.iter().map(|&(x, y)| ((x - mx) * dy - (y - my) * dx) / n).collect();
        }
        let both = 2. * sum(points.iter().map(|&(x, y)| (x - mx) * (y - my)));
        let a = both.atan2(sum(points.iter().map(|&(x, y)| square(x - mx) - square(y - my)))) / 2.;
        points.iter().map(|&(x, y)| (y - my) * cos(a) - (x - mx) * sin(a)).collect()
    }
}

impl Eye {
    fn project(&self, p: [f64; 3]) -> Option<Pair> {
        match self {
            Eye::Photo(c) => c.project(p),
            Eye::Above { at, half, c, s } => {
                let (x, y, k) = (p[0] - at.0, p[1] - at.1, square(*c) + square(*s));
                Some((half.0 + (c * x + s * y) / k, half.1 + (c * y - s * x) / k))
            }
        }
    }
}

/// A photo as `Net._told` tells it.
pub struct Picture {
    above: bool,
    lens: i32, // 0 flat, 1 a cylinder, 2 a fisheye
    own: usize,
    focal: usize,
    middle: Option<usize>, // where its unknowns are
    size: Pair,
    centre: Pair,
    long: f64,
    share: f64, // how many pixels a click is good to
    lines: Vec<(bool, Vec<Pair>)>, // whether it is upright, and its points
    marks: Vec<Click>,
}

struct Click {
    mark: usize,
    how: i32, // 0 its foot, 1 its top, 2 one side of it
    at: Pair,
    px: f64,
}

/// Rows of the adjustment, ready for `net::table`.
#[derive(Default)]
pub struct Told {
    pub gaps: Vec<f64>,
    pub plain: Vec<u8>,
    pub starts: Vec<i64>,
    pub cols: Vec<i32>,
    pub vals: Vec<f64>,
}

impl Told {
    fn row(&mut self, gap: f64, plain: bool, cells: impl IntoIterator<Item = (usize, f64)>) {
        self.gaps.push(gap);
        self.plain.push(plain.into());
        for (k, v) in cells {
            self.cols.push(k as i32);
            self.vals.push(v);
        }
        self.starts.push(self.cols.len() as i64);
    }
}

/// The photos, from their whole numbers and the others: see `Net._told`. None when they do not hold together, or go past the
/// `n` unknowns.
pub fn read(mut ints: &[i32], mut nums: &[f64], n: usize) -> Option<Vec<Picture>> {
    let mut one = || nums.split_off_first().copied();
    let mut out = Vec::new();
    while let Some((&[above, lens, own, focal, middle, lines, marks], rest)) = ints.split_first_chunk() {
        let held = |at: i32, many: usize| usize::try_from(at).is_ok_and(|at| at + many <= n);
        let right = if above != 0 { held(own, 4) && lines == 0 } else { held(own, 6) && held(focal, 2) && (middle == -1 || held(middle, 2)) };
        if !right || lines < 0 || marks < 0 || !(0..=2).contains(&lens) {
            return None;
        }
        let (l, m) = rest.split_at_checked(2 * lines as usize)?;
        let (m, rest) = m.split_at_checked(2 * marks as usize)?;
        ints = rest;
        if m.chunks(2).any(|m| !held(m[0], 4) || !(0..=2).contains(&m[1])) {
            return None;
        }
        let (size, centre, long, share) = ((one()?, one()?), (one()?, one()?), one()?, one()?);
        let lines = l.chunks(2).map(|l| Some((l[0] != 0, (0..l[1]).map(|_| Some((one()?, one()?))).collect::<Option<_>>()?))).collect::<Option<_>>()?;
        let marks = m.chunks(2).map(|m| Some(Click { mark: m[0] as usize, how: m[1], at: (one()?, one()?), px: one()? })).collect::<Option<_>>()?;
        out.push(Picture { above: above != 0, lens, own: own as usize, focal: focal as usize, middle: usize::try_from(middle).ok(), size, centre, long, share, lines, marks });
    }
    nums.is_empty().then_some(out)
}

impl Picture {
    fn wide(&self) -> f64 {
        if self.size.1 > self.size.0 { self.size.1 } else { self.size.0 }
    }

    fn eye(&self, x: &[f64]) -> Eye {
        let own = &x[self.own..];
        if self.above {
            let (a, metres) = (own[3].to_radians(), own[2] / self.wide());
            return Eye::Above { at: (own[0], own[1]), half: (self.size.0 / 2., self.size.1 / 2.), c: metres * cos(a), s: metres * sin(a) };
        }
        let focal = x[self.focal] * self.wide();
        let [a, b, roll] = [own[3], own[4], own[5]].map(f64::to_radians);
        let (sa, ca, sb, cb) = (sin(a), cos(a), sin(b), cos(b));
        Eye::Photo(Camera {
            at: [own[0], own[1], own[2]],
            focal,
            bend: x[self.focal + 1] / self.long,
            half2: square(self.size.0 / 2.),
            centre: self.middle.map_or(self.centre, |o| (x[o] * self.wide(), x[o + 1] * self.wide())),
            tube: [0., focal, -focal][self.lens as usize],
            cos: cos(roll),
            sin: sin(roll),
            up: (cb, sb),
            fwd: [sa * cb, -ca * cb, -sb],
            right: [ca, sa, 0.],
            down: [-sa * sb, ca * sb, -cb],
        })
    }

    /// A row for each number read in it: how many margins it is off, and by which unknowns.
    fn clicks(&self, x: &mut [f64], slopes: bool, out: &mut Told) -> Option<()> {
        let mut cols: Vec<(usize, f64)> = if self.above {
            [1e-4, 1e-4, 1e-3, 1e-3].iter().enumerate().map(|(n, &h)| (self.own + n, h)).collect()
        } else {
            let own = [1e-4, 1e-4, 1e-4, 1e-3, 1e-3, 1e-3].iter().enumerate().map(|(n, &h)| (self.own + n, h));
            own.chain([(self.focal, 1e-5), (self.focal + 1, 1e-5)]).collect()
        };
        cols.extend(self.middle.iter().flat_map(|&o| [(o, 1e-5), (o + 1, 1e-5)]));
        let first = self.eye(x);
        let mut stepped = Vec::new();
        if slopes && (self.above || !self.lines.is_empty() || self.marks.iter().any(|m| m.how == 2)) {
            for &(k, h) in &cols {
                let was = x[k];
                x[k] += h;
                stepped.push(self.eye(x));
                x[k] = was;
            }
        }
        for (upright, line) in &self.lines {
            let off = |e: &Eye| if let Eye::Photo(c) = e { c.off(line, *upright) } else { Vec::new() };
            let (here, there): (_, Vec<_>) = (off(&first), stepped.iter().map(off).collect());
            for (n, &v) in here.iter().enumerate() {
                out.row(v / self.share, true, cols.iter().zip(&there).filter(|(_, q)| q[n] != v).map(|(&(k, h), q)| (k, (q[n] - v) / h / self.share)));
            }
        }
        for m in &self.marks {
            let (j, px) = (m.mark, m.px);
            let z = if m.how == 1 { j + 3 } else { j + 2 };
            let place = [x[j], x[j + 1], x[z]];
            let see = |e: &Eye, p: [f64; 3]| match e {
                Eye::Photo(c) if m.how == 2 => c.upright(m.at, p[0], p[1]),
                _ => e.project(p),
            };
            let Some(uv) = see(&first, place) else {
                out.row(50., false, []); // behind the photo: nothing to go by, but it must cost
                continue;
            };
            let gaps = [(uv.0 - m.at.0) / px, (uv.1 - m.at.1) / px];
            let ways = if m.how == 2 { 1 } else { 2 };
            if !slopes {
                gaps[..ways].iter().for_each(|&e| out.row(e, false, []));
                continue;
            }
            let marks = [j, j + 1, z];
            if let (Eye::Photo(c), true) = (&first, m.how != 2) {
                // the camera tells it at once, without a step for each unknown
                let mut s = c.slopes(place)?;
                s[7] = (s[7].0 / self.long, s[7].1 / self.long);
                s[6] = (s[6].0 * self.wide(), s[6].1 * self.wide());
                let middle = [(self.wide(), 0.), (0., self.wide())];
                let all: Vec<_> = cols.iter().map(|c| c.0).zip(s.into_iter().chain(middle)).chain(marks.into_iter().zip(s.map(|(u, v)| (-u, -v)))).collect();
                out.row(gaps[0], false, all.iter().map(|&(k, d)| (k, d.0 / px)));
                out.row(gaps[1], false, all.iter().map(|&(k, d)| (k, d.1 / px)));
                continue;
            }
            let mut to: Vec<_> = cols.iter().zip(&stepped).map(|(&(k, h), e)| (k, see(e, place), h)).collect();
            for (n, &k) in marks.iter().enumerate().take(if m.how == 2 { 2 } else { 3 }) {
                let mut p = place;
                p[n] += 1e-4;
                to.push((k, see(&first, p), 1e-4));
            }
            for a in 0..ways {
                let of = |p: Pair| if a == 0 { p.0 } else { p.1 };
                out.row(gaps[a], false, to.iter().filter_map(|&(k, q, h)| Some((k, (of(q?) - of(uv)) / h / px))));
            }
        }
        Some(())
    }
}

pub fn clicks(pictures: &[Picture], x: &mut [f64], slopes: bool) -> Option<Told> {
    let mut out = Told { starts: vec![0], ..Told::default() };
    pictures.iter().try_for_each(|p| p.clicks(x, slopes, &mut out))?;
    Some(out)
}
