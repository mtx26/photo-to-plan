//! The colours: `_coloured` of beside.py and what it calls for each pixel, under the same names there. What is worked out once for a face or
//! a material comes from Python (`coloured` of quick.py). `None`: Python is to draw.
use crate::maths::{cos, hypot, least, most, sin, square, two};

// LOOKS of quick.py, by their numbers there
const GRASS: usize = 1;
const GRAVEL: usize = 2;
const WOOD: usize = 3;
const BARK: usize = 4;
const LEAVES: usize = 5;
const WATER: usize = 6;
const EARTH: usize = 7;
const CROPS: usize = 8;
const PAVING: usize = 9;
const CONCRETE: usize = 10;
const SETTS: usize = 11;
const STONE: usize = 12;
const LOGS: usize = 13;
const MESH: usize = 14;
const GLASS: usize = 15;
const PANEL: usize = 16;
const METAL: usize = 17;
const BUILDING: usize = 18;
const TARP: usize = 19;
const ASPHALT: usize = 20;
const PAPER: usize = 21;
const PANE: usize = 22;
const BRICK: usize = 23;
const SLATS: usize = 24;
const FROSTED: usize = 25;
const TIMBER: usize = 26;
const LAYERS: usize = 27;
const STROKES: usize = 28;
const PIECES: usize = 29;
const BRICKS: usize = 30;

const TOLD: usize = 9; // numbers before those of its own look, for each material
const A_LAYER: usize = 30; // numbers: the 28 of `materials.packed`, then the cosine and the sine of its turn
pub const A_FACE: usize = 19; // numbers
const RIMMED: [f64; 4] = [0.59, 0.52, 0.66, 0.58]; // AREA of materials.py

/// In the order of quick.py.
#[repr(C)]
pub struct Sight {
    x: f64,
    y: f64,
    up: f64,
    scale: f64,
    sun: [f64; 3],
}

/// A face as `turned` tells it.
#[derive(Clone, Default)]
struct Turned<'a> {
    look: &'a [f64], // empty: no material
    soft: Option<&'a [f64]>,
    what: usize,
    known: f64, // 1, -1 when it is seen from behind, 0 when no pixel showed it yet
    n: [f64; 3],
    along: [f64; 3],
    light: [f64; 3],
}

fn rest(v: f64) -> f64 {
    // v % 1 of Python
    let r = if v.abs() < 1e15 { v - (v as i64) as f64 } else { v % 1. };
    if r < 0. { r + 1. } else { r }
}

fn hash(i: i64, j: i64) -> f64 {
    let (mut x, mut y) = (rest(i as f64 * 0.1031), rest(j as f64 * 0.1030));
    let d = x * (y + 33.33) + y * (x + 33.33);
    x += d;
    y += d;
    rest((x + y) * x * y * 7.)
}

fn step(a: f64, b: f64, x: f64) -> f64 {
    let x = if x <= a { 0. } else if x >= b { 1. } else { (x - a) / (b - a) };
    x * x * (3. - 2. * x)
}

fn fade(size: f64, px: f64) -> f64 {
    1. - step(0.2, 0.6, px / size)
}

fn rule(x: f64, every: f64, wide: f64, px: f64) -> f64 {
    if px >= 0.6 * every {
        return 0.;
    }
    let d = (rest(x / every + 0.5) - 0.5).abs() * every;
    if d >= wide + px { 0. } else { (1. - step(wide, wide + px, d)) * fade(every, px) }
}

/// Whether a place was too far for the number of its cell to be told.
#[derive(Default)]
struct Lost(bool);

impl Lost {
    fn whole(&mut self, v: f64) -> i64 {
        // math.floor
        if !(v.abs() < 1e15) {
            self.0 = true;
            return 0;
        }
        let i = v as i64;
        i - i64::from(i as f64 > v)
    }

    fn soft(&mut self, x: f64, y: f64, px: f64) -> f64 {
        if px >= 0.6 {
            return 0.5;
        }
        let (i, j) = (self.whole(x), self.whole(y));
        let (mut a, b, c, d) = (hash(i, j), hash(i + 1, j), hash(i, j + 1), hash(i + 1, j + 1));
        let (x, y) = (x - i as f64, y - j as f64);
        let (x, y) = (x * x * (3. - 2. * x), y * y * (3. - 2. * y));
        a += (b - a) * x;
        let t = a + (c + (d - c) * x - a) * y;
        if px <= 0.2 { t } else { 0.5 + (t - 0.5) * fade(1., px) }
    }

    fn dots(&mut self, x: f64, y: f64, every: f64, r: f64, px: f64) -> f64 {
        if px >= 0.6 * every {
            return 0.;
        }
        let (x, y) = (x / every, y / every);
        let (i, j) = (self.whole(x), self.whole(y));
        let d = hypot(x - i as f64 - 0.5 - (hash(i, j) - 0.5) * 0.5, y - j as f64 - 0.5 - (hash(i + 7, j + 7) - 0.5) * 0.5);
        (1. - step(r - px / every, r + px / every, d)) * fade(every, px)
    }

    fn grain(&mut self, x: f64, y: f64, size: f64, px: f64) -> f64 {
        if px < 0.9 * size { (self.soft(x / size, y / size, 0.) - 0.5) * fade(size * 1.5, px) } else { 0. }
    }

    /// `_layer`, with `_shapes` and `_shape`: a colour under one more layer.
    fn layered(&mut self, c: &mut [f64; 4], l: &[f64; A_LAYER], u: f64, v: f64, px: f64) {
        let [what, strength, cover, fine, ex, ey, hl, hw, _, any, shift, jitter, share, vary, rim, count, ..] = *l;
        let (what, any) = (what as usize, any as i64);
        let seed = any / 2 * 31;
        let pick = |v: f64| 16 + 4 * least(v * count, count - 1.) as i32 as usize;
        let mut f = fade(fine, px);
        let (x, mut y) = (u * l[28] + v * l[29], v * l[28] - u * l[29]);
        let under = [c[0], c[1], c[2]];
        for i in 0..3 {
            c[i] += (l[19 + 4 * i] - c[i]) * strength * cover * (1. - f);
        }
        if what < 4 && f < 1. {
            let n = most(0., (px / fine).log2().ceil());
            if !(n < 1000.) {
                self.0 = true;
                return;
            }
            let s = fine * two(n as i32);
            let one = hash(self.whole(u / s) + seed + 17, self.whole(v / s) + 9) / cover;
            let lit = 1. - rim * (1. - RIMMED[what]);
            let k = strength * (1. - f) / (1. + square(px / fine));
            let own = if one < 1. { pick(one) } else { 16 };
            for i in 0..3 {
                c[i] += ((if one < 1. { l[own + i] * lit - under[i] } else { 0. }) - cover * (l[19 + 4 * i] - under[i])) * k;
            }
        }
        if f == 0. {
            return;
        }
        let (d, mut k): ([f64; 3], f64);
        if what == 5 {
            d = [l[16], l[17], l[18]];
            k = step(0.3, 0.7, self.soft(x / hl / 2., y / hw / 2., 0.));
        } else if what == 4 {
            y += rim * sin(6.2832 * x / ex);
            let i = self.whole(y / ey + 0.5) + seed;
            if hash(i + 7, 15) >= share {
                return;
            }
            let own = pick(hash(i + 13, 2));
            let lit = 1. + vary * (2. * hash(i + 4, 11) - 1.);
            d = std::array::from_fn(|n| l[own + n] * lit);
            k = rule(y, ey, hw, px);
            f = 1.;
        } else {
            let edge = px / least(hl, hw) / 4.;
            let wide = 1. + edge;
            let far = (hl * hl + hw * hw) * wide * wide;
            let (i, j) = (self.whole(x / ex), self.whole(y / ey));
            // of the shapes that may cover this place, the highest first: how high it lies, its middle, which it is
            let (mut shapes, mut n) = ([(0., 0., 0., 0, 0); 12], 0);
            for b in j - 1 + seed..=j + 1 + seed {
                let s = rest(shift * (b - seed) as f64);
                for a in i - 1 + seed..=i + 2 + seed {
                    if share != 1. && !(hash(a + 7, b + 15) < share) {
                        continue;
                    }
                    let at = ((a - seed) as f64 + 0.5 + jitter * (hash(a, b) - 0.5) - s) * ex;
                    let up = ((b - seed) as f64 + 0.5 + jitter * (hash(a + 5, b + 5) - 0.5)) * ey;
                    let (p, q) = (x - at, y - up);
                    if p * p + q * q > far {
                        continue;
                    }
                    let one = (hash(a + 3, b + 3), at, up, a, b);
                    let mut m = n;
                    while m > 0 && one > shapes[m - 1] {
                        shapes[m] = shapes[m - 1];
                        m -= 1;
                    }
                    shapes[m] = one;
                    n += 1;
                }
            }
            let mut found = None;
            for &(_, at, up, a, b) in &shapes[..n] {
                let (p, q) = (x - at, y - up);
                let t = if any % 2 != 0 { 6.2832 * hash(a + 9, b + 1) } else { 0. };
                let (cs, sn) = (cos(t), sin(t));
                let (g, h) = ((p * cs + q * sn) / hl, (q * cs - p * sn) / hw);
                if g > wide || g < -wide || h > wide || h < -wide {
                    continue;
                }
                let e = match what {
                    0 => 1. - (g * g + h * h).sqrt(),
                    1 => (0..5).fold(f64::INFINITY, |e, z| {
                        let w = 1.2566 * z as f64 + 1.1 * hash(a + z, b + 20);
                        least(e, 0.6 + 0.4 * hash(a + 20, b + z) - g * cos(w) - h * sin(w))
                    }),
                    2 => 1. - g * g - h.abs(),
                    _ => 1. - most(g.abs(), h.abs()),
                };
                if !(e > -edge) {
                    continue;
                }
                let own = pick(hash(a + 13, b + 2));
                let (lit, rimmed) = (1. + vary * (2. * hash(a + 4, b + 11) - 1.), 1. - rim * (1. - most(0., least(1., 2. * e))));
                found = Some((std::array::from_fn(|z| l[own + z] * lit * rimmed), step(-edge, edge, e)));
                break;
            }
            let Some(one) = found else { return };
            (d, k) = one;
        }
        k *= strength * f;
        for i in 0..3 {
            c[i] += (d[i] - c[i]) * k;
        }
    }

    /// `_made`: `c` comes as the colour of the thing and how much it hides, and leaves as those of the place.
    fn made(&mut self, t: &Turned, c: &mut [f64; 4], [mut x, mut y, mut z]: [f64; 3], mut u: f64, mut v: f64, mut px: f64) {
        let (n, own) = (&t.n, &t.look[TOLD..]);
        let (up, wall) = (n[2] > 0.97, n[2].abs() < 0.3);
        let odd = |i: i64| (i & 1) as f64;
        let [mut r, mut s, mut b, mut a] = *c;
        let (mut k, mut white) = (1., 0.);
        match t.what {
            LAYERS => {
                c[..3].copy_from_slice(&own[1..4]);
                for l in own[4..].as_chunks::<A_LAYER>().0 {
                    self.layered(c, l, u, v, px);
                }
                return;
            }
            STROKES => {
                let w = most(rule(u, 0.5, own[3] / 2., px), rule(v, 0.5, own[3] / 2., px));
                for m in 0..3 {
                    c[m] += (own[m] - c[m]) * w;
                }
                return;
            }
            PIECES => {
                let (long, wide, joint) = (own[1], own[2], own[3]);
                let f = if up { fade(least(long, wide), px) } else { 0. };
                let i = self.whole(v / wide);
                if own[0] != 0. {
                    u += odd(i) * long / 2.;
                }
                let k = 0.93 + 0.14 * hash(i, self.whole(u / long));
                let w = most(rule(v, wide, joint / 2., px), rule(u, long, joint / 2., px));
                for m in 0..3 {
                    let d = own[4 + m];
                    c[m] += (d * k + (own[7 + m] - d * k) * w - c[m]) * f;
                }
                return;
            }
            BRICKS => {
                let f = if wall { fade(0.09, px) } else { 0. };
                if f == 0. {
                    return;
                }
                let i = self.whole(v / 0.09);
                let j = self.whole(u / 0.25 + odd(i) * 0.5);
                let one = &own[4 + 3 * least(hash(j + 5, i) * own[0], own[0] - 1.) as usize..];
                let k = 0.93 + 0.14 * hash(i, j);
                let w = most(rule(v, 0.09, 0.006, px), rule(u + odd(i) * 0.125, 0.25, 0.006, px));
                for m in 0..3 {
                    let d = one[m];
                    c[m] += (d * k + (own[1 + m] - d * k) * w - c[m]) * f;
                }
                return;
            }
            GRASS => {
                k = 0.93 + 0.17 * (self.soft(x * 0.45, y * 0.45, px * 0.45) * 0.5 + self.soft(x * 1.7, y * 1.7, px * 1.7) * 0.3);
                let w = self.grain(x, y * 0.6, 0.045, px) + 0.6 * self.grain(x, y, 0.16, px);
                r *= 1. + 0.17 * w;
                s *= 1. + 0.12 * w;
                b *= 1. + 0.2 * w;
            }
            GRAVEL if up || wall => {
                k = (0.95 + 0.1 * self.soft(x * 1.3, y * 1.3, px * 1.3)) * (1. + 0.3 * self.grain(x, y, 0.1, px));
                if px < 0.024 {
                    let i = self.whole(y / 0.04);
                    x += 0.04 * hash(i, 1);
                    k *= 1. + (0.8 * hash(self.whole(x / 0.04), i) - 0.38) * self.dots(x, y, 0.04, 0.42, px);
                }
            }
            GRAVEL if px < 0.18 => {
                let i = self.whole(v / 0.3);
                k = (0.95 + 0.1 * hash(i, self.whole(u / 0.35 + odd(i) * 0.5))) * (1. - 0.2 * rule(v, 0.3, 0.012, px) - 0.1 * rule(u + odd(i) * 0.175, 0.35, 0.006, px));
            }
            WOOD => {
                let w = if wall { v } else { u };
                k = if px < 0.1 { (0.95 + 0.1 * hash(self.whole(w / 0.16 + 0.5), 3)) * (1. - 0.22 * rule(w, 0.16, 0.008, px)) } else { 1. };
            }
            BARK => k = 0.88 + 0.24 * self.soft(n[1].atan2(n[0]) * 5., z * 1.3, px * 1.3),
            LEAVES => {
                x *= 3.2;
                y *= 3.2;
                z *= 3.2;
                px *= 3.2;
                k = 0.84 + 0.32 * (self.soft(x * 1.8 + z * 1.3, y * 1.8 + z * 1.3, px * 1.8) * 0.6 + self.soft(y * 3.1 + x, z * 3.1 + x, px * 3.1) * 0.4);
            }
            WATER => {
                let w = y + 0.12 * sin(x * 2.6) + 0.1 * self.soft(x * 1.4, y * 1.4, px * 1.4);
                white = rule(w, 0.55, 0.018, px) * step(0.5, 0.85, self.soft(x * 1.1, y * 2.3, px * 2.3)) * 0.55;
                k = 0.96 + 0.08 * self.soft(x * 0.8, y * 0.8, px * 0.8);
            }
            EARTH | CROPS => {
                k = (0.93 + 0.14 * self.soft(x * 1.6, y * 1.6, px * 1.6)) * (1. + 0.35 * self.grain(x, y, 0.05, px) + 0.25 * self.grain(x, y, 0.18, px));
                let w = if t.what == CROPS { self.dots(x + 0.1, y + 0.1, 0.4, 0.26, px) } else { 0. };
                if w != 0. {
                    r = r * k * (1. - w) + 115. * w;
                    s = s * k * (1. - w) + 166. * w;
                    b = b * k * (1. - w) + 89. * w;
                    k = 1.;
                }
            }
            PAVING | CONCRETE => {
                let w = if t.what == PAVING { 0.8 } else { 2.5 };
                k = 1. - 0.05 * most(rule(u, w, 0.012, px), rule(v, w, 0.012, px));
            }
            SETTS if px < 0.14 => {
                let i = self.whole(v / 0.18);
                k = (0.93 + 0.14 * hash(i, self.whole(u / 0.24 + odd(i) * 0.5))) * (1. - 0.15 * most(rule(v, 0.18, 0.01, px), rule(u + odd(i) * 0.12, 0.24, 0.01, px)));
            }
            STONE if px < 0.2 => {
                // with `_stones`: the two nearest
                let (mut d, mut e, mut h) = (f64::INFINITY, f64::INFINITY, 0.);
                u /= 0.34;
                v /= 0.34;
                let f = fade(0.34, px);
                let (i, j) = (self.whole(u), self.whole(v));
                for p in i - 1..=i + 1 {
                    for q in j - 1..=j + 1 {
                        let far = hypot(p as f64 + 0.2 + 0.6 * hash(p, q) - u, q as f64 + 0.2 + 0.6 * hash(p + 5, q + 5) - v);
                        let one = hash(p + 3, q + 3);
                        if far < d || (far == d && one < h) {
                            (e, d, h) = (d, far, one);
                        } else if far < e {
                            e = far;
                        }
                    }
                }
                k = (1. + f * (0.2 * h - 0.1)) * (1. - 0.25 * f * (1. - step(0.04, 0.12 + px / 0.34, e - d)));
            }
            LOGS if wall && px < 0.1 => {
                let (j, f) = (self.whole(v / 0.17), fade(0.17, px));
                u = u / 0.17 + odd(j) * 0.5;
                let i = self.whole(u);
                let d = hypot(u - i as f64 - 0.5, v / 0.17 - j as f64 - 0.5);
                let w = 1. - step(0.4, 0.47, d);
                k = (1. - f + f * (0.55 * (1. - w) + (1.05 + 0.25 * hash(i, j)) * w)) * (1. - 0.18 * f * (1. - step(0.03, 0.06 + px / 0.17, (d - 0.22).abs())));
            }
            LOGS => k = 1. - 0.18 * rule(u, 0.17, 0.01, px),
            MESH => {
                let (w, f) = (most(rule(u + v, 0.22, 0.008, px), rule(u - v, 0.22, 0.008, px)), fade(0.22, px));
                k = 1. - 0.38 * w * f;
                a += (0.12 + 0.83 * w - a) * f;
            }
            GLASS => {
                let w = u + v * 0.9;
                let w = rule(w, 2.7, 0.16, px) * 0.5 + rule(w + 0.45, 2.7, 0.05, px) * 0.5;
                white = w * 0.5;
                a += w * 0.12;
            }
            PANEL => {
                let w = 0.6 * most(rule(u, 0.5, 0.012, px), rule(v, 0.5, 0.012, px));
                r += (191. - r) * w;
                s += (217. - s) * w;
                b += (242. - b) * w;
            }
            METAL if wall => k = 1. - 0.1 * rule(u, 0.2, 0.015, px),
            BUILDING => k = 0.985 + 0.03 * self.soft(u * 1.3, v * 1.3, px * 1.3),
            TARP => k = 0.96 + 0.08 * self.soft(u * 2.2, v * 2.2, px * 2.2),
            ASPHALT => k = 0.97 + 0.06 * self.soft(x * 6., y * 6., px * 6.),
            PAPER => {
                let w = 0.03 * self.soft(x * 3., y * 3., px * 3.);
                r *= 0.915 + w;
                s *= 0.93 + w;
                b *= 0.915 + w;
            }
            PANE => {
                let w = u + v * 0.9;
                white = (rule(w, 1.3, 0.09, px) + rule(w + 0.24, 1.3, 0.03, px)) * 0.35;
            }
            BRICK if wall && px < 0.15 => {
                let i = self.whole(v / 0.09);
                k = 0.93 + 0.14 * hash(i, self.whole(u / 0.25 + odd(i) * 0.5));
                let w = 0.7 * most(rule(v, 0.09, 0.006, px), rule(u + odd(i) * 0.125, 0.25, 0.006, px));
                r *= 1. + 0.16 * w;
                s *= 1. + 0.2 * w;
                b *= 1. + 0.22 * w;
            }
            SLATS if wall => k = 1. - 0.3 * rule(v, 0.14, 0.014, px),
            FROSTED => k = 0.95 + 0.1 * self.soft(u * 2.2, v * 1.1, px * 2.2),
            TIMBER => k = 0.93 + 0.14 * self.soft(u * 28., v * 1.6, px * 28.),
            _ => {}
        }
        k *= 1. - white;
        white *= 255.;
        *c = [r * k + white, s * k + white, b * k + white, a];
    }
}

impl Sight {
    /// `_light`
    fn lit(&self, n: &[f64; 3], way: &[f64; 3], thin: f64, land: bool) -> [f64; 3] {
        let to = |w: &[f64; 3]| w[0] * self.sun[0] + w[1] * self.sun[1] + w[2] * self.sun[2];
        let mut sun = if to(way) > 0. { 1. } else if thin < 1. { 0.6 } else { 0. };
        if sun != 0. {
            sun *= step(-0.1, 0.75, to(n));
        }
        let up = 0.03 * most(n[2], 0.);
        let light = [0.69 + 0.33 * sun + up, 0.7 + 0.3 * sun + up, 0.72 + 0.23 * sun + up];
        if land { light.map(|v| v + (1. - v) * 0.35) } else { light }
    }

    /// The same, for a way of any length.
    fn lit_along(&self, w: &[f64; 3], way: &[f64; 3], thin: f64) -> [f64; 3] {
        let s = (w[0] * w[0] + w[1] * w[1] + w[2] * w[2]).sqrt();
        self.lit(&w.map(|v| v / if s == 0. { 1. } else { s }), way, thin, false)
    }

    /// `turned`, for the first pixel that shows the face: `face` holds what quick.py worked out of it.
    fn turn_to(&self, t: &mut Turned, face: &[f64; A_FACE], ray: &[f64; 3]) {
        let size = if face[0] * ray[0] + face[1] * ray[1] + face[2] * ray[2] > 0. { -face[3] } else { face[3] };
        let n = [face[0] / size, face[1] / size, face[2] / size];
        let flat = hypot(n[0], n[1]);
        let flat = if flat == 0. { 1. } else { flat };
        t.along = if n[2] > 0.97 { [t.look[7], t.look[8], 0.] } else { [-n[1] / flat, n[0] / flat, 1. / most(0.2, flat)] };
        t.light = self.lit(&n, &n, t.look[4], t.look[6] != 0.);
        t.n = n;
        t.known = if size < 0. { -1. } else { 1. };
    }

    /// `shade`: a colour, and how much it hides. None: a number Python would refuse, or nearly.
    fn shade(&self, t: &mut Turned, face: &[f64; A_FACE], ray: &[f64; 3], z: f64) -> Option<[f64; 4]> {
        if t.look.is_empty() {
            return Some([face[0], face[1], face[2], 1.]);
        }
        if !(z > 0.) {
            return None;
        }
        if t.known == 0. {
            self.turn_to(t, face, ray);
        }
        let (n, along, [p, q, r]) = (&t.n, &t.along, *ray);
        let (thin, pale) = (t.look[4], t.look[5]);
        let (x, y, up, far) = (self.x + p / z, self.y + q / z, self.up + r / z, (p * p + q * q + r * r).sqrt());
        let px = 1. / (z * self.scale * most(0.02, (p * n[0] + q * n[1] + r * n[2]).abs() / far).sqrt());
        if ![x, y, up, far, px].iter().all(|v| v.is_finite()) || !(far > 0.) || !(px > 0.) {
            return None;
        }
        let (mut lost, mut turn, mut light) = (Lost::default(), *n, t.light);
        if let Some(soft) = t.soft {
            let (i, j, k) = (x - soft[0], y - soft[1], up - soft[2]);
            turn = std::array::from_fn(|m| {
                let s = &soft[3 + 4 * m..7 + 4 * m];
                t.known * s[0] + t.known * s[1] * i + t.known * s[2] * j + t.known * s[3] * k
            });
            light = self.lit_along(&turn, &turn, thin);
        }
        if t.what == LEAVES && px < 0.18 {
            let (x, y, z, s) = (3.2 * x, 3.2 * y, 3.2 * up, 1.1 * fade(0.3, px));
            let w = [
                turn[0] + s * (lost.soft(x + z * 0.7, y + z * 0.7, 0.) - 0.5),
                turn[1] + s * (lost.soft(y + x * 0.7 + 9., z + x * 0.7 + 9., 0.) - 0.5),
                turn[2] + s * (lost.soft(z + y * 0.7 + 17., x + y * 0.7 + 17., 0.) - 0.5),
            ];
            light = self.lit_along(&w, &turn, thin);
        }
        let mut c = [t.look[1], t.look[2], t.look[3], thin];
        let (mut u, mut v) = (x * along[0] + y * along[1], up * along[2]);
        if t.soft.is_some() && t.what == TARP {
            (u, v) = (x, y);
        } else if n[2] > 0.97 {
            v = y * along[0] - x * along[1];
        }
        lost.made(t, &mut c, [x, y, up], u, v, px);
        for i in 0..3 {
            if pale != 0. {
                c[i] += (255. - c[i]) * pale;
            }
            c[i] *= light[i];
            c[i] = if c[i] < 255. { c[i] } else { 255. };
        }
        (!lost.0 && c.iter().all(|v| v.is_finite())).then_some(c)
    }
}

/// What a material is made of, or nothing when its numbers do not hold together.
fn looked(l: &[f64]) -> Option<usize> {
    if l.len() < TOLD || !l.iter().all(|v| v.is_finite()) || !(l[0] >= 0. && l[0] <= BRICKS as f64) {
        return None;
    }
    let (what, own) = (l[0] as usize, &l[TOLD..]);
    let some = || own.first().filter(|&&n| (1. ..=1000.).contains(&n)).map(|&n| n as usize);
    match what {
        LAYERS => {
            let layers = own.get(4..)?.as_chunks::<A_LAYER>();
            let right = |l: &[f64; A_LAYER]| l[0] >= 0. && l[0] <= 5. && l[9] >= 0. && l[9] < 1e6 && l[15] >= 1. && l[15] <= 3. && l[2..8].iter().all(|&v| v > 0.); // what is divided by
            layers.1.is_empty() && some()? == layers.0.len() && layers.0.iter().all(right)
        }
        STROKES => own.len() == 4,
        PIECES => own.len() == 10 && own[1] > 0. && own[2] > 0.,
        BRICKS => own.len() == 4 + 3 * some()?,
        _ => own.is_empty(),
    }
    .then_some(what)
}

/// What `coloured` of quick.py passes. `ways`: the way of every 16th pixel, wide / 16 + 1 for each row. `far` and `whose`: those of `draw`.
/// `made_of`: for each face, its material (-1: none, its colour is in place of its numbers) and whether it is smooth. `numbers`: the way it
/// faces, and how long that is; then, when it is smooth, its first corner, and which way it looks there and how much that changes along
/// each axis. The numbers of material `m` are from `from[m]` to `from[m + 1]` in `looks`.
pub struct Told<'a> {
    pub wide: usize,
    pub ways: &'a [[f64; 3]],
    pub far: &'a [f64],
    pub whose: &'a [i32],
    pub made_of: &'a [[i32; 2]],
    pub numbers: &'a [[f64; A_FACE]],
    pub from: &'a [i64],
    pub looks: &'a [f64],
}

/// The pixels of a picture, 3 numbers for each.
pub fn coloured(eye: &Sight, told: &Told, out: &mut [u8]) -> Option<()> {
    let materials = told.from.windows(2).map(|w| {
        let l = told.looks.get(usize::try_from(w[0]).ok()?..usize::try_from(w[1]).ok()?)?;
        Some((l, looked(l)?))
    });
    let materials = materials.collect::<Option<Vec<_>>>()?;
    let turned = told.made_of.iter().zip(told.numbers).map(|(&[m, smooth], face)| {
        if m < -1 || !face.iter().all(|v| v.is_finite()) {
            return None;
        }
        if m < 0 {
            return Some(Turned::default());
        }
        let &(look, what) = materials.get(m as usize)?;
        (face[3] > 0.).then(|| Turned { look, what, soft: (smooth != 0).then_some(&face[4..]), ..Turned::default() })
    });
    let mut turned = turned.collect::<Option<Vec<_>>>()?;
    let pixels = told.far.len() / 3;
    let mut shade = |at: usize, ray: &[f64; 3]| {
        let f = usize::try_from(told.whose[at]).ok()?;
        eye.shade(turned.get_mut(f)?, &told.numbers[f], ray, told.far[at])
    };
    for (y, row) in out.chunks_exact_mut(3 * told.wide).enumerate() {
        let ways = &told.ways[y * (told.wide / 16 + 1)..][..told.wide / 16 + 1];
        for (x, o) in row.as_chunks_mut::<3>().0.iter_mut().enumerate() {
            let (i, k, w) = (y * told.wide + x, (x % 16) as f64 / 16., &ways[x / 16..]);
            let ray = std::array::from_fn(|n| w[0][n] + (w[1][n] - w[0][n]) * k);
            let mut c = shade(i, &ray)?;
            let (clear, cloudy) = (pixels + i, 2 * pixels + i);
            for at in if told.far[cloudy] > told.far[clear] { [clear, cloudy] } else { [cloudy, clear] } {
                // the farther first
                if told.whose[at] == 0 {
                    continue;
                }
                let g = shade(at, &ray)?;
                for m in 0..3 {
                    c[m] = g[m] * g[3] + c[m] * (1. - g[3]);
                }
            }
            for m in 0..3 {
                if !(c[m] > -1. && c[m] < 256.) {
                    return None;
                }
                o[m] = c[m] as u8;
            }
        }
    }
    Some(())
}
