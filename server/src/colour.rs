//! What each thing is made of, pixel by pixel. The page hints at the same strokes: FACES in editor.html, with the same names and numbers.
//! `px` is the size of a pixel there, in metres: what is smaller fades out.
use crate::{camera::{Place, dot}, drawing::Painted, materials::rgb, scene::State};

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

const NAMES: [&str; 27] = ["frame", "grass", "gravel", "wood", "bark", "leaves", "water", "earth", "crops", "paving", "concrete", "setts", "stone", "logs", "mesh", "glass", "panel", "metal", "building", "tarp", "asphalt", "paper", "pane", "brick", "slats", "frosted", "timber"];

const SUN: Place = [-0.08999437552728883, 0.5999625035152588, 0.794950317157718]; // where it stands, one long
const A_LAYER: usize = 30; // numbers: the 28 of `Stuff::packed`, then the cosine and the sine of its turn
const RIMMED: [f64; 4] = [0.59, 0.52, 0.66, 0.58]; // AREA of materials.rs

/// A material as pixels are made of it.
#[derive(Clone, Debug)]
pub struct Paint {
    what: usize,
    pub colour: [f64; 3],
    pub thin: f64,
    pale: f64, // when its height is not known, or not sure
    land: bool,
    way: (f64, f64), // of its strokes on the ground: a cosine and a sine
    own: Vec<f64>,
    layers: Vec<[f64; A_LAYER]>,
}

impl Paint {
    pub fn new(p: &Painted, land: bool, state: Option<State>) -> Self {
        let name = match &*p.look {
            "gravel_dark" => "gravel",
            "steps" => "stone",
            l => l,
        };
        let (mut own, mut layers, mut what) = (vec![], vec![], NAMES.iter().position(|n| *n == name).unwrap_or(0));
        if let Some(s) = &p.stuff {
            what = LAYERS;
            own.extend(rgb(&s.made.colour));
            layers = s.packed.iter().map(|l| std::array::from_fn(|i| match i { 28 => l[8].cos(), 29 => l[8].sin(), _ => l[i] })).collect();
        } else if let Some((joint, shades)) = p.bricks.split_last() {
            what = BRICKS;
            own.push(shades.len() as f64);
            own.extend(rgb(joint));
            own.extend(shades.iter().flat_map(|s| rgb(s)));
        } else if let Some((colour, wide)) = &p.strokes {
            what = STROKES;
            own.extend(rgb(colour));
            own.push(*wide);
        } else if let Some((long, wide, joint, shade, between)) = &p.pieces {
            what = PIECES;
            own.extend([f64::from(p.look == "setts"), *long, *wide, *joint]);
            own.extend(rgb(shade));
            own.extend(rgb(between));
        }
        let pale = match state {
            Some(State::Missing) => 0.55,
            Some(State::Doubtful) => 0.22,
            _ => 0.,
        };
        let (s, c) = p.turn_deg.to_radians().sin_cos();
        Paint { what, colour: rgb(&p.fill), thin: p.thin, pale, land, way: (c, s), own, layers }
    }

    /// Whether it is of one colour all over a flat face.
    pub fn even(&self) -> bool {
        self.what == 0
    }
}

/// Where each corner of a smooth face looks, as its first corner, then what that is there and how much it changes along each axis.
#[derive(Clone, Copy, Debug)]
pub struct Soft {
    from: Place,
    ways: [[f64; 4]; 3],
}

/// A face as it is seen from a place.
#[derive(Clone, Debug)]
pub struct Turned<'a> {
    paint: &'a Paint,
    n: Place,
    along: Place,
    light: [f64; 3],
    soft: Option<Soft>,
}

/// What the light leaves of each colour, on what looks to `n` in a face turned to `way`. No shadow is cast here, as some are on the page.
fn lit(n: Place, way: Place, thin: f64, land: bool) -> [f64; 3] {
    let mut sun = if dot(way, SUN) > 0. { 1. } else if thin < 1. { 0.6 } else { 0. };
    if sun != 0. {
        sun *= step(-0.1, 0.75, dot(n, SUN));
    }
    let up = 0.03 * n[2].max(0.);
    let light = [0.69 + 0.33 * sun + up, 0.7 + 0.3 * sun + up, 0.72 + 0.23 * sun + up]; // shade is nearly neutral: a bluer one turns beige, brick and wood grey
    if land { light.map(|v| v + (1. - v) * 0.35) } else { light }
}

fn unit(w: Place) -> Place {
    let s = dot(w, w).sqrt();
    w.map(|v| v / if s == 0. { 1. } else { s })
}

impl<'a> Turned<'a> {
    /// A face has no back: it looks to the `eye` from either side. `ways`: where the corners of a smooth one look.
    pub fn new(paint: &'a Paint, corners: [Place; 3], ways: Option<[Place; 3]>, eye: Place) -> Self {
        let less = |a: Place, b: Place| [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
        let (r, q) = (less(corners[1], corners[0]), less(corners[2], corners[0]));
        let mut n = [r[1] * q[2] - r[2] * q[1], r[2] * q[0] - r[0] * q[2], r[0] * q[1] - r[1] * q[0]];
        let back = if dot(n, less(corners[0], eye)) > 0. { -1. } else { 1. };
        n = unit(n.map(|v| v * back));
        let soft = ways.map(|w| {
            let (rr, rq, qq) = (dot(r, r), dot(r, q), dot(q, q));
            let det = rr * qq - rq * rq;
            let det = if det == 0. { 1. } else { det };
            let (u, v) = ([0, 1, 2].map(|i| (qq * r[i] - rq * q[i]) / det), [0, 1, 2].map(|i| (rr * q[i] - rq * r[i]) / det));
            let turns = |k: usize| {
                let (a, b, c) = (w[0][k], w[1][k], w[2][k]);
                std::array::from_fn(|i| back * if i == 0 { a } else { u[i - 1] * (b - a) + v[i - 1] * (c - a) })
            };
            Soft { from: corners[0], ways: [turns(0), turns(1), turns(2)] }
        });
        let flat = n[0].hypot(n[1]);
        let flat = if flat == 0. { 1. } else { flat };
        let along = if n[2] > 0.97 { [paint.way.0, paint.way.1, 0.] } else { [-n[1] / flat, n[0] / flat, 1. / flat.max(0.2)] };
        Turned { paint, n, along, light: lit(n, n, paint.thin, paint.land), soft }
    }

    /// The colour of the place seen from `eye` along `ray`, whose length ahead is one, `1 / z` ahead, and how much that hides. `scale`: pixels for
    /// what is as wide as it is far.
    pub fn shade(&self, eye: Place, scale: f64, ray: Place, z: f64, met: &mut Met) -> [f64; 4] {
        let (t, n, along) = (self.paint, &self.n, &self.along);
        let [x, y, up] = [0, 1, 2].map(|i| eye[i] + ray[i] / z);
        // a pixel covers more of what is seen along it: between its two sides, or the ground would have no strokes but at one's feet
        let px = 1. / (z * scale * (dot(ray, *n).abs() / dot(ray, ray).sqrt()).max(0.02).sqrt());
        let (mut turn, mut light) = (*n, self.light);
        if let Some(s) = &self.soft {
            let d = [x - s.from[0], y - s.from[1], up - s.from[2]];
            turn = s.ways.map(|w| w[0] + w[1] * d[0] + w[2] * d[1] + w[3] * d[2]);
            light = lit(unit(turn), turn, t.thin, false);
        }
        if t.what == LEAVES && px < 0.18 {
            // tufts, that take the light each its own way
            let (x, y, z, s) = (3.2 * x, 3.2 * y, 3.2 * up, 1.1 * fade(0.3, px));
            let w = [
                turn[0] + s * (soft(x + z * 0.7, y + z * 0.7, 0.) - 0.5),
                turn[1] + s * (soft(y + x * 0.7 + 9., z + x * 0.7 + 9., 0.) - 0.5),
                turn[2] + s * (soft(z + y * 0.7 + 17., x + y * 0.7 + 17., 0.) - 0.5),
            ];
            light = lit(unit(w), turn, t.thin, false);
        }
        let mut c = [t.colour[0], t.colour[1], t.colour[2], t.thin];
        let (u, v) = if self.soft.is_some() && t.what == TARP {
            (x, y)
        } else {
            (x * along[0] + y * along[1], if n[2] > 0.97 { y * along[0] - x * along[1] } else { up * along[2] })
        };
        made(t, n, &mut c, [x, y, up], u, v, px, met);
        for i in 0..3 {
            c[i] = ((c[i] + (255. - c[i]) * t.pale) * light[i]).min(255.);
        }
        c
    }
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

/// The first of 1, 2, 4, 8... that is not under it.
fn doubled(v: f64) -> f64 {
    if v <= 1. {
        return 1.;
    }
    let under = f64::from_bits(v.to_bits() & 0x7ff0_0000_0000_0000);
    if under == v { v } else { 2. * under }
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

fn whole(v: f64) -> i64 {
    let i = v as i64;
    i - i64::from(i as f64 > v)
}

fn soft(x: f64, y: f64, px: f64) -> f64 {
    if px >= 0.6 {
        return 0.5;
    }
    let (i, j) = (whole(x), whole(y));
    let (mut a, b, c, d) = (hash(i, j), hash(i + 1, j), hash(i, j + 1), hash(i + 1, j + 1));
    let (x, y) = (x - i as f64, y - j as f64);
    let (x, y) = (x * x * (3. - 2. * x), y * y * (3. - 2. * y));
    a += (b - a) * x;
    let t = a + (c + (d - c) * x - a) * y;
    if px <= 0.2 { t } else { 0.5 + (t - 0.5) * fade(1., px) }
}

fn dots(x: f64, y: f64, every: f64, r: f64, px: f64) -> f64 {
    if px >= 0.6 * every {
        return 0.;
    }
    let (x, y) = (x / every, y / every);
    let (i, j) = (whole(x), whole(y));
    let d = f64::hypot(x - i as f64 - 0.5 - (hash(i, j) - 0.5) * 0.5, y - j as f64 - 0.5 - (hash(i + 7, j + 7) - 0.5) * 0.5);
    (1. - step(r - px / every, r + px / every, d)) * fade(every, px)
}

fn grain(x: f64, y: f64, size: f64, px: f64) -> f64 {
    if px < 0.9 * size { (soft(x / size, y / size, 0.) - 0.5) * fade(size * 1.5, px) } else { 0. }
}

/// A shape of a layer: a petal, a pebble, a blade... The same for all the pixels it covers.
#[derive(Clone, Copy, Default)]
struct One {
    at: f64,
    up: f64,
    a: i64,
    b: i64,
    turned: Option<(f64, f64)>, // worked out for the first pixel it may cover, as the next two
    sides: [[f64; 3]; 5],
    own: usize,
    lit: f64,
}

/// The shapes that may cover a square of a layer, the highest first.
#[derive(Clone, Copy, Default)]
struct Square {
    of: Option<(*const [f64; A_LAYER], i64, i64)>,
    many: usize,
    shapes: [One; 12],
}

/// The squares met last, since the next pixel is nearly always in one of them. For one picture: a layer is known by where it lies in memory.
pub struct Met(Vec<Square>);
const MET: usize = 64;
impl Default for Met {
    fn default() -> Self {
        Met(vec![Square::default(); MET])
    }
}
impl Met {
    fn square(&mut self, l: &[f64; A_LAYER], i: i64, j: i64, seed: i64) -> &mut Square {
        let of = Some((std::ptr::from_ref(l), i, j));
        let s = &mut self.0[(i + 5 * j + 11 * (std::ptr::from_ref(l) as usize / size_of::<[f64; A_LAYER]>()) as i64) as usize % MET];
        if s.of == of {
            return s;
        }
        let ([_, _, _, _, ex, ey], [shift, jitter, share]) = ([l[0], l[1], l[2], l[3], l[4], l[5]], [l[10], l[11], l[12]]);
        let (mut all, mut n) = ([(0., 0., 0., 0, 0); 12], 0);
        for b in j - 1 + seed..=j + 1 + seed {
            let s = rest(shift * (b - seed) as f64);
            for a in i - 1 + seed..=i + 2 + seed {
                if share != 1. && !(hash(a + 7, b + 15) < share) {
                    continue;
                }
                let at = ((a - seed) as f64 + 0.5 + jitter * (hash(a, b) - 0.5) - s) * ex;
                let up = ((b - seed) as f64 + 0.5 + jitter * (hash(a + 5, b + 5) - 0.5)) * ey;
                let one = (hash(a + 3, b + 3), at, up, a, b);
                let mut m = n;
                while m > 0 && one > all[m - 1] {
                    all[m] = all[m - 1];
                    m -= 1;
                }
                all[m] = one;
                n += 1;
            }
        }
        *s = Square { of, many: n, shapes: all.map(|(_, at, up, a, b)| One { at, up, a, b, ..One::default() }) };
        s
    }
}

/// `_layer`, with `_shapes` and `_shape`: a colour under one more layer.
fn layered(c: &mut [f64; 4], l: &[f64; A_LAYER], u: f64, v: f64, px: f64, met: &mut Met) {
    let [what, strength, cover, fine, ex, ey, hl, hw, _, any, _, _, share, vary, rim, count, ..] = *l;
    let (what, any) = (what as usize, any as i64);
    let seed = any / 2 * 31;
    let pick = |v: f64| 16 + 4 * f64::min(v * count, count - 1.) as i32 as usize;
    let mut f = fade(fine, px);
    let (x, mut y) = (u * l[28] + v * l[29], v * l[28] - u * l[29]);
    let under = [c[0], c[1], c[2]];
    for i in 0..3 {
        c[i] += (l[19 + 4 * i] - c[i]) * strength * cover * (1. - f);
    }
    if what < 4 && f < 1. {
        let s = fine * doubled(px / fine);
        let one = hash(whole(u / s) + seed + 17, whole(v / s) + 9) / cover;
        let lit = 1. - rim * (1. - RIMMED[what]);
        let k = strength * (1. - f) / (1. + (px / fine) * (px / fine));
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
        k = step(0.3, 0.7, soft(x / hl / 2., y / hw / 2., 0.));
    } else if what == 4 {
        y += rim * f64::sin(6.2832 * x / ex);
        let i = whole(y / ey + 0.5) + seed;
        if hash(i + 7, 15) >= share {
            return;
        }
        let own = pick(hash(i + 13, 2));
        let lit = 1. + vary * (2. * hash(i + 4, 11) - 1.);
        d = std::array::from_fn(|n| l[own + n] * lit);
        k = rule(y, ey, hw, px);
        f = 1.;
    } else {
        let edge = px / f64::min(hl, hw) / 4.;
        let wide = 1. + edge;
        let far = (hl * hl + hw * hw) * wide * wide;
        let (i, j) = (whole(x / ex), whole(y / ey));
        let square = met.square(l, i, j, seed);
        let mut found = None;
        for s in &mut square.shapes[..square.many] {
            let (p, q, a, b) = (x - s.at, y - s.up, s.a, s.b);
            if p * p + q * q > far {
                continue;
            }
            let (cs, sn) = *s.turned.get_or_insert_with(|| {
                let t = if any % 2 != 0 { 6.2832 * hash(a + 9, b + 1) } else { 0. };
                if what == 1 {
                    s.sides = std::array::from_fn(|z| {
                        let w = 1.2566 * z as f64 + 1.1 * hash(a + z as i64, b + 20);
                        [0.6 + 0.4 * hash(a + 20, b + z as i64), f64::cos(w), f64::sin(w)]
                    });
                }
                s.own = pick(hash(a + 13, b + 2));
                s.lit = 1. + vary * (2. * hash(a + 4, b + 11) - 1.);
                (f64::cos(t), f64::sin(t))
            });
            let (g, h) = ((p * cs + q * sn) / hl, (q * cs - p * sn) / hw);
            if g > wide || g < -wide || h > wide || h < -wide {
                continue;
            }
            let e = match what {
                0 => 1. - (g * g + h * h).sqrt(),
                1 => s.sides.iter().fold(f64::INFINITY, |e, [far, cs, sn]| f64::min(e, far - g * cs - h * sn)),
                2 => 1. - g * g - h.abs(),
                _ => 1. - f64::max(g.abs(), h.abs()),
            };
            if !(e > -edge) {
                continue;
            }
            let (own, lit, rimmed) = (s.own, s.lit, 1. - rim * (1. - f64::max(0., f64::min(1., 2. * e))));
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
fn made(t: &Paint, n: &Place, c: &mut [f64; 4], [mut x, mut y, mut z]: [f64; 3], mut u: f64, mut v: f64, mut px: f64, met: &mut Met) {
    let own = &t.own;
    let (up, wall) = (n[2] > 0.97, n[2].abs() < 0.3);
    let odd = |i: i64| (i & 1) as f64;
    let [mut r, mut s, mut b, mut a] = *c;
    let (mut k, mut white) = (1., 0.);
    match t.what {
        LAYERS => {
            c[..3].copy_from_slice(own);
            for l in &t.layers {
                layered(c, l, u, v, px, met);
            }
            return;
        }
        STROKES => {
            let w = f64::max(rule(u, 0.5, own[3] / 2., px), rule(v, 0.5, own[3] / 2., px));
            for m in 0..3 {
                c[m] += (own[m] - c[m]) * w;
            }
            return;
        }
        PIECES => {
            let (long, wide, joint) = (own[1], own[2], own[3]);
            let f = if up { fade(f64::min(long, wide), px) } else { 0. };
            let i = whole(v / wide);
            if own[0] != 0. {
                u += odd(i) * long / 2.;
            }
            let k = 0.93 + 0.14 * hash(i, whole(u / long));
            let w = f64::max(rule(v, wide, joint / 2., px), rule(u, long, joint / 2., px));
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
            let i = whole(v / 0.09);
            let j = whole(u / 0.25 + odd(i) * 0.5);
            let one = &own[4 + 3 * f64::min(hash(j + 5, i) * own[0], own[0] - 1.) as usize..];
            let k = 0.93 + 0.14 * hash(i, j);
            let w = f64::max(rule(v, 0.09, 0.006, px), rule(u + odd(i) * 0.125, 0.25, 0.006, px));
            for m in 0..3 {
                let d = one[m];
                c[m] += (d * k + (own[1 + m] - d * k) * w - c[m]) * f;
            }
            return;
        }
        GRASS => {
            k = 0.93 + 0.17 * (soft(x * 0.45, y * 0.45, px * 0.45) * 0.5 + soft(x * 1.7, y * 1.7, px * 1.7) * 0.3);
            let w = grain(x, y * 0.6, 0.045, px) + 0.6 * grain(x, y, 0.16, px);
            r *= 1. + 0.17 * w;
            s *= 1. + 0.12 * w;
            b *= 1. + 0.2 * w;
        }
        GRAVEL if up || wall => {
            k = (0.95 + 0.1 * soft(x * 1.3, y * 1.3, px * 1.3)) * (1. + 0.3 * grain(x, y, 0.1, px));
            if px < 0.024 {
                let i = whole(y / 0.04);
                x += 0.04 * hash(i, 1);
                k *= 1. + (0.8 * hash(whole(x / 0.04), i) - 0.38) * dots(x, y, 0.04, 0.42, px);
            }
        }
        GRAVEL if px < 0.18 => {
            let i = whole(v / 0.3);
            k = (0.95 + 0.1 * hash(i, whole(u / 0.35 + odd(i) * 0.5))) * (1. - 0.2 * rule(v, 0.3, 0.012, px) - 0.1 * rule(u + odd(i) * 0.175, 0.35, 0.006, px));
        }
        WOOD => {
            let w = if wall { v } else { u };
            k = if px < 0.1 { (0.95 + 0.1 * hash(whole(w / 0.16 + 0.5), 3)) * (1. - 0.22 * rule(w, 0.16, 0.008, px)) } else { 1. };
        }
        BARK => k = 0.88 + 0.24 * soft(n[1].atan2(n[0]) * 5., z * 1.3, px * 1.3),
        LEAVES => {
            x *= 3.2;
            y *= 3.2;
            z *= 3.2;
            px *= 3.2;
            k = 0.84 + 0.32 * (soft(x * 1.8 + z * 1.3, y * 1.8 + z * 1.3, px * 1.8) * 0.6 + soft(y * 3.1 + x, z * 3.1 + x, px * 3.1) * 0.4);
        }
        WATER => {
            let w = y + 0.12 * f64::sin(x * 2.6) + 0.1 * soft(x * 1.4, y * 1.4, px * 1.4);
            white = rule(w, 0.55, 0.018, px) * step(0.5, 0.85, soft(x * 1.1, y * 2.3, px * 2.3)) * 0.55;
            k = 0.96 + 0.08 * soft(x * 0.8, y * 0.8, px * 0.8);
        }
        EARTH | CROPS => {
            k = (0.93 + 0.14 * soft(x * 1.6, y * 1.6, px * 1.6)) * (1. + 0.35 * grain(x, y, 0.05, px) + 0.25 * grain(x, y, 0.18, px));
            let w = if t.what == CROPS { dots(x + 0.1, y + 0.1, 0.4, 0.26, px) } else { 0. };
            if w != 0. {
                r = r * k * (1. - w) + 115. * w;
                s = s * k * (1. - w) + 166. * w;
                b = b * k * (1. - w) + 89. * w;
                k = 1.;
            }
        }
        PAVING | CONCRETE => {
            let w = if t.what == PAVING { 0.8 } else { 2.5 };
            k = 1. - 0.05 * f64::max(rule(u, w, 0.012, px), rule(v, w, 0.012, px));
        }
        SETTS if px < 0.14 => {
            let i = whole(v / 0.18);
            k = (0.93 + 0.14 * hash(i, whole(u / 0.24 + odd(i) * 0.5))) * (1. - 0.15 * f64::max(rule(v, 0.18, 0.01, px), rule(u + odd(i) * 0.12, 0.24, 0.01, px)));
        }
        STONE if px < 0.2 => {
            // with `_stones`: the two nearest
            let (mut d, mut e, mut h) = (f64::INFINITY, f64::INFINITY, 0.);
            u /= 0.34;
            v /= 0.34;
            let f = fade(0.34, px);
            let (i, j) = (whole(u), whole(v));
            for p in i - 1..=i + 1 {
                for q in j - 1..=j + 1 {
                    let far = f64::hypot(p as f64 + 0.2 + 0.6 * hash(p, q) - u, q as f64 + 0.2 + 0.6 * hash(p + 5, q + 5) - v);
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
            let (j, f) = (whole(v / 0.17), fade(0.17, px));
            u = u / 0.17 + odd(j) * 0.5;
            let i = whole(u);
            let d = f64::hypot(u - i as f64 - 0.5, v / 0.17 - j as f64 - 0.5);
            let w = 1. - step(0.4, 0.47, d);
            k = (1. - f + f * (0.55 * (1. - w) + (1.05 + 0.25 * hash(i, j)) * w)) * (1. - 0.18 * f * (1. - step(0.03, 0.06 + px / 0.17, (d - 0.22).abs())));
        }
        LOGS => k = 1. - 0.18 * rule(u, 0.17, 0.01, px),
        MESH => {
            let (w, f) = (f64::max(rule(u + v, 0.22, 0.008, px), rule(u - v, 0.22, 0.008, px)), fade(0.22, px));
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
            let w = 0.6 * f64::max(rule(u, 0.5, 0.012, px), rule(v, 0.5, 0.012, px));
            r += (191. - r) * w;
            s += (217. - s) * w;
            b += (242. - b) * w;
        }
        METAL if wall => k = 1. - 0.1 * rule(u, 0.2, 0.015, px),
        BUILDING => k = 0.985 + 0.03 * soft(u * 1.3, v * 1.3, px * 1.3),
        TARP => k = 0.96 + 0.08 * soft(u * 2.2, v * 2.2, px * 2.2),
        ASPHALT => k = 0.97 + 0.06 * soft(x * 6., y * 6., px * 6.),
        PAPER => {
            let w = 0.03 * soft(x * 3., y * 3., px * 3.);
            r *= 0.915 + w;
            s *= 0.93 + w;
            b *= 0.915 + w;
        }
        PANE => {
            let w = u + v * 0.9;
            white = (rule(w, 1.3, 0.09, px) + rule(w + 0.24, 1.3, 0.03, px)) * 0.35;
        }
        BRICK if wall && px < 0.15 => {
            let i = whole(v / 0.09);
            k = 0.93 + 0.14 * hash(i, whole(u / 0.25 + odd(i) * 0.5));
            let w = 0.7 * f64::max(rule(v, 0.09, 0.006, px), rule(u + odd(i) * 0.125, 0.25, 0.006, px));
            r *= 1. + 0.16 * w;
            s *= 1. + 0.2 * w;
            b *= 1. + 0.22 * w;
        }
        SLATS if wall => k = 1. - 0.3 * rule(v, 0.14, 0.014, px),
        FROSTED => k = 0.95 + 0.1 * soft(u * 2.2, v * 1.1, px * 2.2),
        TIMBER => k = 0.93 + 0.14 * soft(u * 28., v * 1.6, px * 28.),
        _ => {}
    }
    k *= 1. - white;
    white *= 255.;
    *c = [r * k + white, s * k + white, b * k + white, a];
}
