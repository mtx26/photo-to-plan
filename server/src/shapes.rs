//! What a thing of the plan looks like in 3D once its height is known: the plan says that it is a table, a tunnel or a hot tub, what covers
//! its roof and what it is made of; the photos tell the rest. Only what is told is drawn: a chair whose back may be on any side stays a box.
use crate::{
    camera::{Place, dot},
    faces::{Faces, Kind, normal},
    plane::{Point, Shape, area, dist, inside, mean, mid, near, near_ring, onto, round, sides},
    scene::{Scene, Thing, Under, along, larger, slender},
    site::{Clicked, Does, Element, Form, Read, What},
};
use std::{collections::HashMap, f64::consts::PI, sync::Arc};

const BARK: &str = "#8a837a"; // of a trunk under its crown
const HOOP_M: f64 = 1.2; // between two hoops: they are not counted in the photos
const STEP: usize = 10; // sides of what is round
const BEAM_M: f64 = 0.06; // half the side of a beam
const BRACE_M: f64 = 0.7; // how far down its post, and along the roof, a brace goes
const RAFTER_M: f64 = 0.8; // between two beams of an open roof, not counted either
const SEAT_M: f64 = 0.45; // height of any seat
const MANY: f64 = 1000.; // pieces put in one thing without counting them, at most: those of a very large one lie further apart
const ON_WALL: f64 = 0.02; // metres: how far in front of its wall a door is drawn, before it is set back
const BAR_M: f64 = 0.3; // how far from a wall of glass a bar told on the plan may be, to be one of its own
const BAY_M: f64 = 1.; // between two bars of a wall of glass, at most

pub type Ring = Vec<Place>;

struct Piece {
    kind: Kind,
    ring: Ring,
    look: String,
}

fn piece(kind: Kind, ring: impl Into<Ring>, look: &str) -> Piece {
    Piece { kind, ring: ring.into(), look: look.into() }
}

/// What covers a roof, in the colours of the plan.
fn cover_look(cover: &str) -> Option<&'static str> {
    Some(match cover {
        "slate" | "shingle" => "gravel_dark",
        "glass" => "glass",
        "sheet" => "metal",
        "tarp" => "tarp",
        _ => return None,
    })
}

fn at([x, y]: Point, z: f64) -> Place {
    [x, y, z]
}
fn flat(p: Place) -> Point {
    [p[0], p[1]]
}
fn less(a: Place, b: Place) -> Place {
    [0, 1, 2].map(|k| a[k] - b[k])
}
fn cross(a: Place, b: Place) -> Place {
    [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
}
fn long(v: Place) -> f64 {
    dot(v, v).sqrt()
}
fn one(v: f64) -> f64 {
    if v == 0. { 1. } else { v }
}
fn part_way(a: Place, b: Place, t: f64) -> Place {
    [0, 1, 2].map(|k| a[k] + (b[k] - a[k]) * t)
}

/// A rectangle: its middle, its two directions, the longer one first, and half its sides.
#[derive(Clone, Copy)]
struct Frame {
    middle: Point,
    ways: [Point; 2],
    half: [f64; 2],
}

impl Frame {
    fn of(p: &[Point]) -> Self {
        let way = |i: usize, j: usize, m: usize, n: usize| [0, 1].map(|k| (p[i][k] - p[j][k] + p[m][k] - p[n][k]) / 4.);
        let (mut a, mut b) = (way(1, 0, 2, 3), way(2, 1, 3, 0));
        if b[0].hypot(b[1]) > a[0].hypot(a[1]) {
            (a, b) = (b, a);
        }
        let half = [a, b].map(|v| one(v[0].hypot(v[1])));
        Frame { middle: mean(&p[..4]), ways: [a.map(|v| v / half[0]), b.map(|v| v / half[1])], half }
    }
    fn turned(self) -> Self {
        Frame { middle: self.middle, ways: [self.ways[1], self.ways[0]], half: [self.half[1], self.half[0]] }
    }
    fn at(&self, u: f64, v: f64, z: f64) -> Place {
        at([0, 1].map(|k| self.middle[k] + self.ways[0][k] * u + self.ways[1][k] * v), z)
    }
    /// A block around a place of it.
    fn slab(&self, [u, v]: Point, half: [f64; 2], z0: f64, z1: f64) -> Vec<Ring> {
        let ring = |z: f64| CORNERS.map(|[i, j]| self.at(u + i * half[0], v + j * half[1], z));
        block(ring(z0), ring(z1))
    }
}

const CORNERS: [Point; 4] = [[-1., -1.], [1., -1.], [1., 1.], [-1., 1.]];

fn block(a: [Place; 4], b: [Place; 4]) -> Vec<Ring> {
    let mut out = vec![a.to_vec(), b.to_vec()];
    out.extend((0..4).map(|i| vec![a[i], a[(i + 1) % 4], b[(i + 1) % 4], b[i]]));
    out
}

/// A square bar between two places, upright or not.
fn bar(p: Place, q: Place, r: f64) -> Vec<Ring> {
    let d = less(q, p);
    let l = one(long(d));
    let d = d.map(|v| v / l);
    let u = cross(d, if d[0].abs() < 0.7 { [1., 0., 0.] } else { [0., 1., 0.] });
    let m = long(u);
    let u = u.map(|v| v / m);
    let v = cross(d, u);
    let ring = |o: Place| CORNERS.map(|[i, j]| [0, 1, 2].map(|k| o[k] + r * (i * u[k] + j * v[k])));
    block(ring(p), ring(q))
}

/// The part of a ring that is this far or more. `far`: how far each corner is.
fn cut(ring: &[Place], far: impl Fn(Place) -> f64, least: f64) -> Ring {
    let mut out = vec![];
    for (p, q) in sides(ring) {
        let (a, b) = (far(p), far(q));
        if a >= least {
            out.push(p);
        }
        if (a >= least) != (b >= least) {
            out.push(part_way(p, q, (least - a) / (b - a)));
        }
    }
    out
}

/// The part of a ring inside a convex one, both turning the same way or not.
pub fn within(ring: &[Point], convex: &[Point]) -> Vec<Point> {
    let turn = (convex[1][0] - convex[0][0]) * (convex[2][1] - convex[0][1]) - (convex[1][1] - convex[0][1]) * (convex[2][0] - convex[0][0]);
    let mut out = ring.to_vec();
    let n = convex.len();
    for i in 0..n {
        let (a, b) = if turn < 0. { (convex[n - 1 - i], convex[(2 * n - 2 - i) % n]) } else { (convex[i], convex[(i + 1) % n]) };
        let side = |q: Point| (b[0] - a[0]) * (q[1] - a[1]) - (b[1] - a[1]) * (q[0] - a[0]);
        let mut kept = Vec::with_capacity(out.len() + 1);
        for (j, &q) in out.iter().enumerate() {
            let r = out[(j + out.len() - 1) % out.len()];
            let (s, t) = (side(r), side(q));
            if (s < 0.) != (t < 0.) {
                kept.push(mid(r, q, s / (s - t)));
            }
            if t >= 0. {
                kept.push(q);
            }
        }
        if kept.len() < 3 {
            return vec![];
        }
        out = kept;
    }
    out
}

/// Stepping stones along a straight strip, left then right: they are not counted.
pub fn stones(ring: &[Point]) -> Vec<Vec<Point>> {
    let f = Frame::of(ring);
    let [l, w] = f.half;
    let (n, r) = ((4. * l).round_ties_even().clamp(1., MANY), (w * 0.56).min(0.23));
    let stone = |i: usize| (0..16).map(|k| (k as f64 * PI / 8.).sin_cos()).map(|(s, c)| flat(f.at((2. * i as f64 + 1. - n) * l / n + r * c, (w - r) * if i % 2 == 1 { 1. } else { -1. } + r * s, 0.))).collect();
    (0..n as usize).map(stone).collect()
}

/// Something uneven that lies on the ground, wider at its foot: a stone.
fn lump(z: f64, l: f64, w: f64, h: f64, seed: f64, n: usize) -> Vec<Ring> {
    let ring = |k: f64, v: f64| -> Ring {
        (0..n).map(|i| i as f64).map(|i| {
            let ((s, c), u) = ((2. * PI * (i + seed) / n as f64).sin_cos(), 0.86 + 0.14 * (7. * i + 9. * seed).sin());
            [k * l * u * c, k * w * u * s, z + v * h]
        }).collect()
    };
    let rings = [ring(1., 0.), ring(0.85, 0.62), ring(0.35, 1.)];
    let mut out: Vec<Ring> = rings.windows(2).flat_map(|r| (0..n).map(|i| vec![r[0][i], r[0][(i + 1) % n], r[1][(i + 1) % n], r[1][i]]).collect::<Vec<_>>()).collect();
    out.push(rings[2].clone());
    out
}

/// A bed under hoops that nothing covers: it lies on the ground, and its height is that of the hoops.
pub fn hooped(e: &Element, t: &Thing) -> bool {
    e.thing.as_deref() == Some("tunnel") && t.does == Does::GoAround && t.form == Some(Form::Flat) && t.points.len() == 4
}

fn grain(look: &str) -> &str {
    if look == "wood" { "timber" } else { look }
}

/// The side of a crown is uneven, and never wider than what was read.
fn leafy(c: Point, p: Place) -> Place {
    let (dx, dy, z) = (p[0] - c[0], p[1] - c[1], p[2]);
    let a = dy.atan2(dx);
    let k = 1. - 0.07 * (1. + (5. * a + 2.1 * z).sin() * (1.7 * z + a).cos()) - 0.05 * (1. + (11. * a - 3.7 * z).sin() * (4.3 * z + 7. * a).sin());
    [c[0] + dx * k, c[1] + dy * k, z]
}

/// Ivy hangs in heaps: its side goes in and out more than that of a tree.
fn shaggy(c: Point, p: Place) -> Place {
    let (dx, dy, z) = (p[0] - c[0], p[1] - c[1], p[2]);
    let a = dy.atan2(dx);
    let k = 1. - 0.1 * (1. + (3. * a + 1.3 * z).sin()) - 0.05 * (1. + (8. * a - 2.9 * z).cos());
    [c[0] + dx * k, c[1] + dy * k, z]
}

/// The branches of a tree without leaves: a trunk that gets thinner, and what leaves it reaches the edge of the crown that was read.
fn bare(c: Point, ring: &[Point], low: f64, high: f64) -> Vec<Ring> {
    let stick = |p: Place, q: Place, r: f64, s: f64| {
        let end = |o: Place, k: f64| [0, 1, 2].map(|i| (2.1 * i as f64).sin_cos()).map(|(s, c)| [o[0] + k * c, o[1] + k * s, o[2]]);
        let (a, b) = (end(p, r), end(q, s));
        (0..3).map(move |i| vec![a[i], a[(i + 1) % 3], b[(i + 1) % 3], b[i]])
    };
    let (tall, wide) = (high - low, ring.iter().map(|&p| dist(p, c)).sum::<f64>() / ring.len() as f64);
    let r = (0.06 * wide).min(0.2);
    let mut out: Vec<Ring> = stick(at(c, low), at(c, high - 0.1 * tall), r, 0.02).collect();
    for i in 0..16 {
        let k = i as f64 / 16.;
        let a = ring[i * 5 % ring.len()];
        let (z0, z1) = (low + 0.5 * k * tall, low + (0.4 + 0.55 * k) * tall);
        let reach = 0.95 * (1. - (2. * (z1 - low) / tall - 1.).powi(2)).max(0.).sqrt();
        let to = |f: f64, z: f64, turn: f64| {
            let ((s, n), dx, dy) = (turn.sin_cos(), a[0] - c[0], a[1] - c[1]);
            [c[0] + f * reach * (dx * n - dy * s), c[1] + f * reach * (dx * s + dy * n), z]
        };
        let (bend, end) = (to(0.5, z0 + 0.25 * (z1 - z0), if i % 2 == 0 { 0.25 } else { -0.25 }), to(1., z1, 0.));
        out.extend(stick(at(c, z0), bend, 0.5 * r, 0.3 * r));
        out.extend(stick(bend, end, 0.3 * r, 0.008));
        for (f, turn) in [(0.72, -0.3), (0.85, 0.28), (0.97, -0.14), (0.93, 0.12)] {
            // twigs, from the bend and from half of the way after it
            let foot = if f < 0.9 { bend } else { part_way(bend, end, 0.5) };
            out.extend(stick(foot, to(f, high.min(z1 + 0.06 * tall * (9. * f + i as f64).sin()), turn), 0.13 * r, 0.006));
        }
    }
    out
}

/// Water, or earth, inside what holds it, a little lower than its edge.
fn tub(faces: Vec<(Kind, Ring)>, t: &Thing, side: &str, inner: &str) -> Vec<Piece> {
    let (ring, z) = (&t.points, t.low.unwrap());
    let c = mean(ring);
    let r = ring.iter().map(|&p| dist(p, c)).fold(f64::INFINITY, f64::min);
    let rim = match t.does {
        Does::GoAround => 0.35, // what holds the water of a pond
        Does::Closed => 0.08, // of a pool
        _ => 0.1,
    };
    let k = 1. - (rim / one(r)).min(0.4);
    let inside: Vec<Point> = ring.iter().map(|&p| mid(c, p, k)).collect();
    let low = z - ((z - t.ground) / 2.).min(0.08);
    let mut out: Vec<Piece> = faces.into_iter().filter(|f| f.0 != Kind::Top).map(|(k, f)| piece(k, f, side)).collect();
    let turn = || sides(ring).zip(sides(&inside));
    out.extend(turn().map(|((p, q), (a, b))| piece(Kind::Top, [at(p, z), at(q, z), at(b, z), at(a, z)], side)));
    out.extend(turn().map(|(_, (a, b))| piece(Kind::Wall, [at(a, z), at(b, z), at(b, low), at(a, low)], side)));
    out.push(piece(Kind::Top, inside.iter().map(|&p| at(p, low)).collect::<Ring>(), inner));
    out
}

/// What is left of a bar once the openings of its wall are cut out of it.
fn beside(p: Place, q: Place, openings: &[Ring]) -> Vec<(Place, Place)> {
    let mut left = vec![(0., 1.)];
    for o in openings {
        let n = normal(o);
        let off = |s: Place| dot(n, less(s, o[0])).abs();
        if off(p).max(off(q)) > 0.1 {
            continue; // of another wall
        }
        let (mut a, mut b) = (0f64, 1f64);
        for i in 0..4 {
            let m = cross(n, less(o[(i + 1) % 4], o[i])); // towards the middle
            let [u, v] = [p, q].map(|s| dot(m, less(s, o[i])) - 0.01 * long(m)); // along its edge is not across it
            if u <= 0. && v <= 0. {
                b = 0.;
            } else if u < 0. {
                a = a.max(u / (u - v));
            } else if v < 0. {
                b = b.min(u / (u - v));
            }
        }
        if a < b {
            left = left.into_iter().flat_map(|(x, y): (f64, f64)| [(x, y.min(a)), (x.max(b), y)]).filter(|(c, d)| c < d).collect();
        }
    }
    left.into_iter().map(|(a, b)| (part_way(p, q, a), part_way(p, q, b))).collect()
}

/// What holds the glass of a wall or of a roof: bars along its edges, upright ones between, and a rail where one of its sides ends lower. None
/// crosses an opening. The upright ones of a wall stand where they were told, on the plan, or else are spread.
fn glazing(glass: &[Ring], openings: &[Ring], told: &[Point]) -> Vec<Piece> {
    let (mut bars, mut known): (Vec<(Place, Place)>, HashMap<[u64; 6], usize>) = (vec![], HashMap::new());
    for f in glass {
        for (p, q) in sides(f) {
            let cm = |p: Place| p.map(|v| round(v, 2) + 0.);
            let (a, b) = (cm(p), cm(q));
            let (a, b) = if a <= b { (a, b) } else { (b, a) };
            let i = *known.entry([a[0], a[1], a[2], b[0], b[1], b[2]].map(f64::to_bits)).or_insert(bars.len()); // once for two faces that share it
            if i == bars.len() {
                bars.push((p, q));
            } else {
                bars[i] = (p, q);
            }
        }
        let size = |s: &(Place, Place)| long(less(s.1, s.0));
        let (p, q) = sides(f).filter(|(p, q)| (p[2] - q[2]).abs() < 0.3).reduce(|a, b| if size(&b) > size(&a) { b } else { a }).unwrap_or((f[0], f[1])); // its foot
        let l = one(dist(flat(p), flat(q)));
        let u = [(q[0] - p[0]) / l, (q[1] - p[1]) / l];
        let across = |s: Place| (s[0] - p[0]) * u[0] + (s[1] - p[1]) * u[1];
        let slice = |way: &dyn Fn(Place) -> f64, at: f64| -> Ring { sides(f).filter(|(s, e)| (way(*s) < at) != (way(*e) < at)).map(|(s, e)| part_way(s, e, (at - way(s)) / (way(e) - way(s)))).collect() };
        let n = (l / BAY_M - 0.05).ceil().min(MANY);
        let wall = normal(f)[2].abs() < 0.1;
        let mut at: Vec<f64> = told.iter().filter(|_| wall).filter(|b| ((b[0] - p[0]) * u[1] - (b[1] - p[1]) * u[0]).abs() < BAR_M).map(|b| across([b[0], b[1], 0.])).filter(|a| 0. < *a && *a < l).collect();
        if at.is_empty() {
            at = (1..n.max(1.) as usize).map(|i| i as f64 * l / n).collect();
        }
        let mut cuts: Vec<Ring> = at.into_iter().map(|a| slice(&across, a)).collect();
        let (low, high) = f.iter().map(|s| s[2]).filter(|z| *z > p[2].max(q[2]) + 0.3).fold((f64::INFINITY, f64::NEG_INFINITY), |(a, b), z| (a.min(z), b.max(z)));
        if wall && high - low > 0.3 {
            cuts.push(slice(&|s| s[2], low - 0.01));
        }
        bars.extend(cuts.iter().filter(|b| b.len() == 2).flat_map(|b| beside(b[0], b[1], openings)));
    }
    bars.into_iter().filter(|(p, q)| long(less(*q, *p)) > 0.05).flat_map(|(p, q)| bar(p, q, 0.025)).map(|f| piece(Kind::Wall, f, "frame")).collect()
}

/// A cover laid on a part of a roof: it follows its slopes, a little above.
fn laid(faces: &[(Kind, Ring)], over: &Shape, look: &str) -> Vec<Piece> {
    let over = over.outline();
    let tops = faces.iter().filter(|f| f.0 == Kind::Top).map(|f| (normal(&f.1), &f.1)).filter(|(n, _)| n[2] != 0.);
    tops.filter_map(|(n, f)| {
        let part = within(&over, &f.iter().map(|&p| flat(p)).collect::<Vec<_>>());
        (!part.is_empty()).then(|| piece(Kind::Top, part.iter().map(|p| at(*p, f[0][2] - (n[0] * (p[0] - f[0][0]) + n[1] * (p[1] - f[0][1])) / n[2] + 0.04)).collect::<Ring>(), look))
    }).collect()
}

/// Solar panels lie on the slope that is under their middle.
fn panels(faces: &[(Kind, Ring)], panels: &[Shape]) -> Vec<Piece> {
    panels.iter().filter_map(|p| {
        let ring = p.outline();
        let c = mean(&ring);
        let f = &faces.iter().find(|f| f.0 == Kind::Top && inside(&f.1.iter().map(|&p| flat(p)).collect::<Vec<_>>(), c))?.1;
        let n = cross(less(f[1], f[0]), less(f[2], f[0]));
        (n[2] != 0.).then(|| piece(Kind::Top, ring.iter().map(|q| at(*q, f[0][2] - (n[0] * (q[0] - f[0][0]) + n[1] * (q[1] - f[0][1])) / n[2] + 0.05)).collect::<Ring>(), "panel"))
    }).collect()
}

/// These faces with a hole for an opening, and that opening set back into it. On a wall of glass it stays where it was seen.
fn set_back(faces: Vec<Piece>, opening: Vec<Piece>, deep: f64) -> (Vec<Piece>, Vec<Piece>) {
    let p = opening[0].ring.clone();
    let (w, h) = (long(less(p[1], p[0])), long(less(p[3], p[0])));
    let (right, up, n) = (less(p[1], p[0]).map(|v| v / w), less(p[3], p[0]).map(|v| v / h), normal(&p));
    let along = |q: Place, d: Place| dot(less(q, p[0]), d);
    let (mut out, mut wall, mut hole) = (vec![], None, false);
    let hollow = |l: &str| ["glass", "frame", "frosted"].iter().any(|k| l.starts_with(k));
    for f in faces {
        let off = along(f.ring[0], n);
        if deep <= 0. || f.kind != Kind::Wall || hollow(&f.look) || off.abs() > 0.1 || f.ring.iter().any(|&q| (along(q, n) - off).abs() > 0.005) {
            out.push(f);
            continue;
        }
        for (i, (left, to)) in [(None, Some(0.)), (Some(0.), Some(w)), (Some(w), None)].into_iter().enumerate() {
            // across all the wall, so that its parts share whole sides: no line is drawn there
            for (j, (low, high)) in [(None, Some(0.)), (Some(0.), Some(h)), (Some(h), None)].into_iter().enumerate() {
                let mut part = f.ring.clone();
                for (d, least, most) in [(right, left, to), (up, low, high)] {
                    if let Some(v) = least {
                        part = cut(&part, |q| along(q, d), v);
                    }
                    if let Some(v) = most {
                        part = cut(&part, |q| -along(q, d), -v);
                    }
                }
                if part.len() < 3 || area(&part.iter().map(|&q| [along(q, right), along(q, up)]).collect::<Vec<_>>()).abs() < 1e-5 {
                    continue;
                }
                if (i, j) == (1, 1) {
                    hole = true;
                } else {
                    out.push(piece(f.kind, part, &f.look));
                }
            }
        }
        wall = Some((off, f.look));
    }
    let Some((off, look)) = wall else { return (out, opening) };
    let to = |q: Place, by: f64| [0, 1, 2].map(|k| q[k] + n[k] * by);
    let by = |v: f64| v.copysign(if off == 0. { 1. } else { off });
    let (face, back): (Ring, Ring) = (p.iter().map(|&q| to(q, off)).collect(), p.iter().map(|&q| to(q, off + by(deep))).collect());
    let behind = by(deep + ON_WALL); // what was in front of another stays so
    let mut set: Vec<Piece> = (0..4).filter(|_| hole).map(|i| (i, (i + 3) % 4)).map(|(i, h)| piece(Kind::Wall, [face[h], face[i], back[i], back[h]], &look)).collect();
    set.extend(opening.into_iter().map(|f| Piece { ring: f.ring.iter().map(|&q| to(q, behind)).collect(), ..f }));
    (out, set)
}

impl Scene {
    /// The faces of a thing, each with the look it is drawn with. `t`: one of `things`.
    pub fn dressed(&self, t: &Thing) -> Faces {
        let (under, e) = (self.under(&t.id), self.element(t));
        let look = t.told.look.as_deref().unwrap_or(&t.look);
        let mut out = Faces::default();
        let told = |l: &str| -> Arc<str> {
            let own = match l {
                "panel" => &t.told.panels_colour,
                "frame" => &t.told.frames_colour,
                _ => &None,
            };
            own.as_ref().map_or_else(|| self.stuffs.told(l, false), |c| format!("{l} {c}")).into()
        };
        let faces = under.faces(t);
        let mut pieces = match under.model(t, e, look, !faces.is_empty()) {
            Some(mut f) => {
                let mut known: HashMap<Arc<str>, Arc<str>> = HashMap::new();
                for one in &mut f.faces {
                    one.look = known.entry(one.look.clone()).or_insert_with(|| told(&one.look)).clone();
                }
                if t.told.reads.iter().flatten().all(|r| !r.what.opening()) && !t.told.braces {
                    return f;
                }
                // shortcut: a model with an opening loses its soft light, as none has both; keep `smooth` on pieces if one ever does
                f.iter().map(|(k, ring)| piece(k.kind, ring, &k.look)).collect()
            }
            None => under.pieces(t, e, look, faces),
        };
        let mut holes = vec![];
        let mut openings: Vec<&Read> = t.told.reads.iter().flatten().filter(|r| r.what.opening()).collect();
        openings.sort_by_key(|o| o.what == What::Window); // the pane of a door goes back with it
        if pieces.is_empty() {
            openings.clear();
        }
        for o in openings {
            let mut made = self.opening(t, o);
            if !made.is_empty() && o.what != What::Skylight {
                (pieces, made) = set_back(pieces, made, o.inset_m.unwrap_or(self.plan.site.settings.window_inset_m));
            }
            holes.extend(made);
        }
        pieces.extend(holes);
        if t.told.braces {
            pieces.extend(under.braces(t, look));
        }
        let mut known: HashMap<String, Arc<str>> = HashMap::new();
        for p in pieces {
            let look = known.entry(p.look).or_insert_with_key(|l| if l.starts_with('~') { l.as_str().into() } else { told(l) });
            out.push(p.kind, false, look, p.ring);
        }
        out
    }

    /// A window, a door or a gate on the wall it was seen on, a skylight on its roof: between the two corners clicked, level.
    fn opening(&self, t: &Thing, o: &Read) -> Vec<Piece> {
        let (Some(eye), Some(Clicked::Two(corners))) = (o.photo.as_ref().and_then(|p| self.eye(p)), o.image) else { return vec![] };
        let wing = |t: &Thing| t.part.starts_with("wing");
        let sights = corners.map(|uv| eye.sight(uv));
        let middle = [0, 1, 2].map(|k| sights.iter().map(|d| d[k] / one(long(*d))).sum::<f64>());
        struct On<'a> {
            far: f64,
            thing: &'a Thing,
            from: Place,
            right: Place,
            up: Place,
            out: Place,
            corners: [Point; 2],
        }
        let mut best: Option<On> = None;
        for q in self.things.iter().filter(|q| q.id == t.id && wing(q) == wing(t)) {
            for (k, f) in self.under(&q.id).faces(q) {
                if k != if o.what == What::Skylight { Kind::Top } else { Kind::Wall } {
                    continue;
                }
                let n = normal(&f);
                let hit = |d: Place| {
                    let way = dot(n, d);
                    if way == 0. { 0. } else { dot(n, less(f[0], eye.at)) / way }
                };
                let far = hit(middle);
                if far <= 0. || best.as_ref().is_some_and(|b| far >= b.far) {
                    continue;
                }
                let flat = n[0].hypot(n[1]);
                let right = if flat > 1e-6 { [-n[1] / flat, n[0] / flat, 0.] } else { [1., 0., 0.] };
                let up = cross(n, right);
                let on = |p: Place| [dot(less(p, f[0]), right), dot(less(p, f[0]), up)];
                let seen = |d: Place| on([0, 1, 2].map(|k| eye.at[k] + hit(d) * d[k]));
                if inside(&f.iter().map(|&p| on(p)).collect::<Vec<_>>(), seen(middle)) && sights.iter().all(|&d| hit(d) > 0.) {
                    let out = if dot(n, middle) < 0. { 1. } else { -1. }; // towards who took the photo
                    best = Some(On { far, thing: q, from: f[0], right, up, out: n.map(|v| out * v), corners: sights.map(seen) });
                }
            }
        }
        let Some(on) = best.filter(|b| std::ptr::eq(b.thing, t)) else { return vec![] };
        let [[a, b], [c, d]] = on.corners;
        let ((a, c), (mut b, mut d)) = ((a.min(c), a.max(c)), (b.min(d), b.max(d)));
        let put = |x: f64, y: f64, z: f64| [0, 1, 2].map(|i| on.from[i] + on.right[i] * x + on.up[i] * y + on.out[i] * z);
        let stands = matches!(o.what, What::Door | What::Gate);
        if stands {
            // down to the ground, wherever its foot was clicked
            let under = self.under(&t.id);
            let foot = |x: f64, y: f64| {
                let p = put(x, y, 0.);
                (under.ground(p[0], p[1]) - p[2]) / on.up[2]
            };
            if on.up[2] > 0. { b += foot(a, b) } else { d += foot(a, d) }
        }
        let leaf = match o.what {
            What::Door => "timber",
            What::Gate => "slats",
            _ => "pane",
        };
        let own = |k: &str, c: &Option<String>| c.as_ref().map_or(k.to_string(), |c| format!("{k} {c}"));
        let (frame, painted) = (own("frame", &o.frame_colour), own(leaf, &o.colour));
        let off = if stands { ON_WALL } else { 0.035 }; // the pane of a door is in front of it
        let rim = ((c - a) / 5.).min((d - b) / 5.).min(0.05);
        let mut bars = vec![(a, b, c, b), (a, d, c, d), (a, b, a, d), (c, b, c, d)];
        if leaf != "slats" && c - a > 1. && o.panes.is_none() {
            bars.push(((a + c) / 2., b, (a + c) / 2., d));
        }
        let [m, k] = o.panes.unwrap_or([1, 1]).map(f64::from);
        bars.extend((1..m as usize).map(|i| a + (c - a) * i as f64 / m).map(|x| (x, b, x, d)));
        bars.extend((1..k as usize).map(|i| b + (d - b) * i as f64 / k).map(|y| (a, y, c, y)));
        let mut out = vec![piece(Kind::Wall, [put(a, b, off), put(c, b, off), put(c, d, off), put(a, d, off)], &painted)];
        out.extend(bars.into_iter().flat_map(|(x, y, z, w)| bar(put(x, y, off), put(z, w, off), rim / 2.)).map(|f| piece(Kind::Wall, f, &frame)));
        out
    }

    /// All that the roof of a building covers, once it is said to go beyond its walls. Smaller than them, it is a cover laid on a part of the roof.
    fn over(&self, t: &Thing) -> Option<Vec<Point>> {
        let over = self.element(t).roof.over.as_ref()?;
        let alone = t.part.is_empty() && t.form != Some(Form::Round) && t.points.len() == 4 && self.things.iter().filter(|o| o.id == t.id).count() == 1;
        let over = over.outline();
        (alone && larger(&over, &t.points) && (over.len() == 4 || matches!(t.form, Some(Form::Flat | Form::Lean)))).then_some(over)
    }
}

/// The underside of a roof on posts at a place.
fn beneath(r: &Thing, p: Point) -> f64 {
    let (Some(under), Some(up)) = (r.under, r.up) else { return r.under.unwrap_or(0.) };
    let (m, n) = along(&r.points, up);
    under + (r.high.unwrap_or(under) - r.low.unwrap_or(under)) * ((p[0] * up[0] + p[1] * up[1] - m) / one(n - m)).clamp(0., 1.)
}

impl<'a> Under<'a> {
    fn on_ground(&self, p: Point) -> Place {
        at(p, self.ground(p[0], p[1]))
    }

    /// The top of a post that stands under a roof whose underside is known is that underside, for both are the same place.
    pub fn carried(&self, t: &Thing) -> f64 {
        let low = t.low.unwrap_or(0.);
        if !slender(t.does, &t.points) || t.does != Does::Closed {
            return low;
        }
        let c = mean(&t.points);
        let roofs = self.scene.things.iter().filter(|r| r.does == Does::Covered && r.under.is_some() && matches!(r.form, Some(Form::Flat | Form::Lean)) && r.low.is_some() && r.high.is_some() && r.id != t.id);
        roofs.filter(|r| inside(&r.points, c) || sides(&r.points).any(|(a, b)| dist(c, onto(c, a, b)) < 0.3)).map(|r| beneath(r, c)).find(|z| (z - low).abs() < 0.6).unwrap_or(low)
    }

    /// The faces of a thing, each a flat ring; none when its height is not known.
    pub fn faces(&self, t: &Thing) -> Vec<(Kind, Ring)> {
        let (Some(low), Some(high)) = (t.low, t.high) else { return vec![] };
        let (p, set) = (&t.points, &self.scene.plan.site.settings);
        if t.form == Some(Form::Round) {
            return self.ball(t, t.under.unwrap_or(t.ground), 12, 6);
        }
        if t.does == Does::Line && t.part.is_empty() {
            return self.fence(t, low);
        }
        let top: Box<dyn Fn(Point) -> f64 + '_>;
        let (tops, ends): (Vec<Ring>, HashMap<usize, Place>);
        if let (Some(Form::Gable | Form::Hip), 4, Some([a, b])) = (t.form, p.len(), t.ridge) {
            let ([q, r, s, u], a, b) = ([0, 1, 2, 3].map(|i| at(p[i], low)), at(a, high), at(b, high));
            let mut all = vec![vec![q, r, b, a], vec![s, u, a, b]];
            ends = if t.form == Some(Form::Hip) {
                all.extend([vec![r, s, b], vec![u, q, a]]);
                HashMap::new()
            } else {
                HashMap::from([(1, b), (3, a)]) // the triangle of a gable is one with the wall under it
            };
            tops = all;
            top = Box::new(move |_| low);
        } else {
            top = if let (Some(Form::Lean), Some(up)) = (t.form, t.up) {
                let (m, n) = along(p, up);
                Box::new(move |q| low + (high - low) * (q[0] * up[0] + q[1] * up[1] - m) / one(n - m))
            } else if t.follows {
                Box::new(move |q| self.ground(q[0], q[1]) + low - t.ground)
            } else {
                let top = self.carried(t);
                Box::new(move |_| top)
            };
            (tops, ends) = (vec![p.iter().map(|&q| at(q, top(q))).collect()], HashMap::new());
        }
        if let Some(over) = self.scene.over(t) {
            return self.roofed(t, over, &*top);
        }
        let round = p.len() == 24;
        let mut out: Vec<(Kind, Ring)> = tops.into_iter().map(|f| (Kind::Top, f)).collect();
        let wall = |i: usize, (a, b): (Point, Point), foot: &dyn Fn(Point) -> f64| {
            let mut f = vec![at(a, foot(a)), at(b, foot(b)), at(b, top(b))];
            f.extend(ends.get(&i));
            f.push(at(a, top(a)));
            f
        };
        if t.does == Does::Covered {
            // a roof with nothing under it; its posts are drawn only once seen, for it may be the end of the roof of a shed
            let thick = t.under.map_or(set.roof_thick_m, |u| low - u).max(0.02);
            out.extend(sides(p).enumerate().map(|(i, s)| (Kind::Wall, wall(i, s, &|q| top(q) - thick))));
            let h = set.post_width_m / 2.;
            for &q in p.iter().step_by(if round { 6 } else { 1 }).filter(|_| t.told.posts) {
                let (foot, head) = (self.ground(q[0], q[1]), top(q) - thick);
                let c = CORNERS.map(|[i, j]| [q[0] + i * h, q[1] + j * h]);
                out.extend(sides(&c).map(|(a, b)| (Kind::Post, vec![at(a, foot), at(b, foot), at(b, head), at(a, head)])));
            }
            return out;
        }
        let side = if round { Kind::Curve } else { Kind::Wall }; // the side of a round thing has no edges
        // what is carried is as thick everywhere
        out.extend(sides(p).enumerate().map(|(i, s)| (side, wall(i, s, &|q| t.under.map_or_else(|| self.ground(q[0], q[1]), |u| top(q) - (low - u).max(0.02))))));
        out
    }

    /// Walls, and one roof that goes beyond them: its slopes go on at the same angle, and it has the thickness of a roof.
    fn roofed(&self, t: &Thing, mut over: Vec<Point>, top: &dyn Fn(Point) -> f64) -> Vec<(Kind, Ring)> {
        let (low, high, thick) = (t.low.unwrap(), t.high.unwrap(), self.scene.plan.site.settings.roof_thick_m);
        let gable = t.form == Some(Form::Gable);
        let (slope, tops, ring): (Box<dyn Fn(Point) -> f64 + '_>, Vec<Ring>, Ring);
        if let (true, Some([mut a, mut b])) = (gable || t.form == Some(Form::Hip), t.ridge) {
            let l = one(dist(a, b));
            let (o, u) = (a, [(b[0] - a[0]) / l, (b[1] - a[1]) / l]);
            let far = move |p: Point| (p[0] - o[0]) * u[0] + (p[1] - o[1]) * u[1];
            let aside = move |p: Point| (p[1] - o[1]) * u[0] - (p[0] - o[0]) * u[1];
            let half = one(t.points.iter().map(|&p| aside(p).abs()).fold(0., f64::max));
            slope = Box::new(move |p| high - (high - low) * aside(p).abs() / half);
            let key = |p: Point| (aside(p) > 0., far(p) * if aside(p) > 0. { 1. } else { -1. });
            over.sort_by(|p, q| key(*p).partial_cmp(&key(*q)).unwrap()); // one side then the other, turning
            if gable {
                // the ridge goes as far as the roof
                let cut = |p: Point, q: Point| mid(p, q, if aside(p) * aside(q) < 0. { aside(p) / (aside(p) - aside(q)) } else { 0.5 });
                (a, b) = (cut(over[3], over[0]), cut(over[1], over[2]));
            }
            let ([p, q, r, s], a, b) = ([0, 1, 2, 3].map(|i| at(over[i], slope(over[i]))), at(a, high), at(b, high));
            let mut all = vec![vec![p, q, b, a], vec![r, s, a, b]];
            if gable {
                ring = vec![p, q, b, r, s, a];
            } else {
                all.extend([vec![q, r, b], vec![s, p, a]]);
                ring = vec![p, q, r, s];
            }
            tops = all;
        } else {
            slope = Box::new(top);
            ring = over.iter().map(|&p| at(p, top(p))).collect();
            tops = vec![ring.clone()];
        }
        let down = |p: Place| [p[0], p[1], p[2] - thick];
        let mut out: Vec<(Kind, Ring)> = tops.iter().map(|f| (Kind::Top, f.clone())).collect();
        out.extend(tops.iter().map(|f| (Kind::Under, f.iter().map(|&p| down(p)).collect())));
        out.extend(sides(&ring).map(|(p, q)| (Kind::Eaves, vec![down(p), down(q), q, p])));
        for (i, (p, q)) in sides(&t.points).enumerate() {
            let mut f = vec![self.on_ground(p), self.on_ground(q), down(at(q, slope(q)))];
            if let (true, Some([a, b])) = (gable && i % 2 == 1, t.ridge) {
                f.push(down(at(if i == 1 { b } else { a }, high))); // the wall goes up to the ridge there
            }
            f.push(down(at(p, slope(p))));
            out.push((Kind::Wall, f));
        }
        out
    }

    /// A fence or a wall: as thick as it is drawn, following the ground when its height does.
    fn fence(&self, t: &Thing, low: f64) -> Vec<(Kind, Ring)> {
        let set = &self.scene.plan.site.settings;
        let h = self.scene.element(t).thickness_m.unwrap_or(set.line_thickness_m) / 2.;
        let g = |p: Point| self.ground(p[0], p[1]);
        let top = |p: Point| if t.follows { g(p) + low - t.ground } else { low };
        let mut out = vec![];
        for s in t.points.windows(2) {
            let (a, b) = (s[0], s[1]);
            let l = dist(a, b);
            if l == 0. {
                continue;
            }
            let (u, n) = ([-(b[1] - a[1]) / l, (b[0] - a[0]) / l], (l / 2.).ceil().max(1.));
            let to = |p: Point, by: f64| [p[0] + u[0] * by, p[1] + u[1] * by];
            let foot = |p: Point, side: f64| g(p).min(g(to(p, side * 0.5))); // one side of a wall that holds the ground is lower
            let c: Vec<Point> = (0..=n as usize).map(|k| mid(a, b, k as f64 / n)).collect();
            for w in c.windows(2) {
                let (p, q) = (w[0], w[1]);
                let (zp, zq) = (top(p), top(q));
                out.push((Kind::Top, vec![at(to(p, h), zp), at(to(q, h), zq), at(to(q, -h), zq), at(to(p, -h), zp)]));
                out.extend([1., -1.].map(|s| (Kind::Wall, vec![at(to(p, s * h), foot(p, s)), at(to(q, s * h), foot(q, s)), at(to(q, s * h), zq), at(to(p, s * h), zp)])));
            }
            for p in [c[0], c[c.len() - 1]] {
                out.push((Kind::Wall, vec![at(to(p, h), g(p)), at(to(p, -h), g(p)), at(to(p, -h), top(p)), at(to(p, h), top(p))]));
            }
        }
        out
    }

    /// A crown: round from above, and from its underside to its top.
    fn ball(&self, t: &Thing, under: f64, n: usize, rings: usize) -> Vec<(Kind, Ring)> {
        let (c, top) = (mean(&t.points), t.low.unwrap());
        let (r, middle, half) = (t.points.iter().map(|&p| dist(p, c)).sum::<f64>() / t.points.len() as f64, (top + under) / 2., (top - under) / 2.);
        let place = |i: usize, j: usize| {
            let ((s, k), (sj, cj)) = ((PI * i as f64 / rings as f64).sin_cos(), (2. * PI * j as f64 / n as f64).sin_cos());
            [c[0] + r * s * cj, c[1] + r * s * sj, middle + half * k]
        };
        let face = |(i, j): (usize, usize)| {
            let [a, b, c, d] = [place(i, j), place(i, j + 1), place(i + 1, j + 1), place(i + 1, j)];
            (Kind::Top, if i == 0 { vec![a, c, d] } else if i == rings - 1 { vec![a, b, d] } else { vec![a, b, c, d] })
        };
        (0..rings).flat_map(|i| (0..n).map(move |j| (i, j))).map(face).collect()
    }

    fn crown(&self, t: &Thing) -> Option<&'a Thing> {
        self.scene.things.iter().find(|o| o.id == t.id && !o.part.is_empty() && o.form == Some(Form::Round))
    }

    fn back(&self, t: &Thing, e: &Element) -> Option<f64> {
        e.front_deg.map(|d| d + 180.).or(t.told.back_deg)
    }

    /// The thing as its model tells it, when it has one and is not told piece by piece.
    fn model(&self, t: &Thing, e: &Element, look: &str, seen: bool) -> Option<Faces> {
        let model = self.scene.plan.site.things.get(e.thing.as_ref()?)?;
        let pieces = t.under.is_some() && self.scene.things.iter().any(|o| o.id == t.id && !o.part.is_empty());
        if !seen || !matches!(t.form, Some(Form::Flat | Form::Round)) || !t.part.is_empty() || pieces {
            return None;
        }
        let front = self.back(t, e).map(|b| b - 180.);
        // a nest box, a lantern: it starts from its underside, not from the ground
        Some(match t.under {
            Some(hung) => model.stood(&e.shape, &t.points, hung, t.low?, |_, _| hung, look, front),
            None => model.stood(&e.shape, &t.points, t.ground, t.low?, |x, y| self.ground(x, y), look, front),
        })
    }

    /// What the roof is drawn with: a material of this plan or what covers it, in a colour of its own when it was told one.
    fn covered(&self, t: &Thing, cover: Option<&str>, look: &str) -> String {
        let (stuffs, own) = (&self.scene.stuffs, t.told.cover_colour.as_deref());
        if let Some(m) = t.told.cover_material.as_ref().filter(|m| stuffs.made.contains_key(*m)) {
            return stuffs.told(&own.map_or(m.clone(), |c| format!("{m} {c}")), true);
        }
        let made = cover.and_then(cover_look).unwrap_or(look);
        match own {
            Some(c) if made != "brick" => format!("{made} {c}"),
            Some(c) => c.into(), // no roof is of bricks: it only takes the look of its walls
            None => made.into(),
        }
    }

    /// The thing as it is told, without a model.
    fn pieces(&self, t: &Thing, e: &Element, look: &str, faces: Vec<(Kind, Ring)>) -> Vec<Piece> {
        if faces.is_empty() {
            return vec![];
        }
        let (thing, whole, low) = (e.thing.as_deref().unwrap_or(""), t.part.is_empty(), t.low.unwrap());
        let (crown, level, four) = (self.crown(t), t.form == Some(Form::Flat), t.points.len() == 4);
        let all = |look: &str, faces: Vec<(Kind, Ring)>| faces.into_iter().map(|(k, f)| piece(k, f, look)).collect::<Vec<_>>();
        if t.form == Some(Form::Round) || thing == "conifer" && crown.is_none() {
            return self.tree(t, thing, look); // the height of a conifer is enough for its cone
        }
        if let (true, Some(crown)) = (look == "leaves" && level, crown) {
            let mut out = all(BARK, self.stem(t, crown, 1., 0.75));
            if thing == "ivy_tree" {
                out.extend(all("leaves", self.stem(t, crown, 1.25, 1.9))); // ivy goes up a trunk and hides it
            }
            return out;
        }
        if t.does == Does::Enclosed && whole {
            let cover = t.told.cover.as_deref().or(e.roof.cover.as_deref());
            let wall = if t.told.glass || cover == Some("glass") { "glass" } else { look };
            let (top, patch) = (self.covered(t, cover, look), e.roof.over.as_ref().filter(|_| self.scene.over(t).is_none()));
            let mut out: Vec<Piece> = faces.iter().map(|(k, f)| piece(*k, f.clone(), if patch.is_some() || matches!(k, Kind::Wall | Kind::Curve) { wall } else { &top })).collect();
            let glass: Vec<Ring> = out.iter().filter(|p| p.look.starts_with("glass")).map(|p| p.ring.clone()).collect();
            if let Some(over) = patch {
                out.extend(laid(&faces, over, &top));
            }
            out.extend(panels(&faces, &e.roof.panels));
            if !glass.is_empty() {
                let openings: Vec<Ring> = t.told.reads.iter().flatten().filter(|r| r.what.opening()).filter_map(|r| self.scene.opening(t, r).into_iter().next()).map(|p| p.ring).collect();
                out.extend(glazing(&glass, &openings, &t.told.bars));
            }
            return out;
        }
        let mut look = if t.told.glass { "glass" } else { look };
        if hooped(e, t) || t.told.round_top && t.told.open && four {
            return self.hoops(t, low);
        }
        if t.does == Does::Covered && t.told.open && four && level {
            // a roof that is only beams: around it, and across its shorter side
            let f = Frame::of(&t.points);
            let ([l, w], b) = (f.half, BEAM_M.min(f.half[1] / 4.));
            let n = (2. * l / RAFTER_M).round_ties_even().max(1.);
            let mut out: Vec<Piece> = faces.into_iter().filter(|f| f.0 == Kind::Post).map(|(k, f)| piece(k, f, grain(look))).collect();
            let mut beams: Vec<_> = [b - w, w - b].map(|j| (f.at(-l, j, low - b), f.at(l, j, low - b))).to_vec();
            beams.extend((0..=n as usize).map(|k| b - l + k as f64 * 2. * (l - b) / n).map(|i| (f.at(i, -w, low - b), f.at(i, w, low - b))));
            out.extend(beams.into_iter().flat_map(|(p, q)| bar(p, q, b)).map(|f| piece(Kind::Wall, f, grain(look))));
            return out;
        }
        if matches!(t.does, Does::Covered | Does::Movable) {
            let top = self.covered(t, t.told.cover.as_deref(), look);
            return faces.into_iter().map(|(k, f)| piece(k, f, match k { Kind::Post => grain(look), Kind::Top => &top, _ => look })).collect();
        }
        let plain = level && matches!(t.does, Does::Closed | Does::GoAround) && t.under.is_none();
        if plain && four && (t.told.round_top || thing == "tunnel" && t.does == Does::Closed) {
            let (a, b) = (self.hoop(t, low, -1.), self.hoop(t, low, 1.));
            let mut out: Vec<Piece> = (0..STEP).map(|k| piece(Kind::Curve, [a[k], a[k + 1], b[k + 1], b[k]], look)).collect();
            out.splice(0..0, [piece(Kind::Wall, a, look), piece(Kind::Wall, b, look)]);
            return out;
        }
        if plain && four && thing == "table" {
            let f = Frame::of(&t.points);
            let [l, w] = f.half;
            let mut out = f.slab([0., 0.], [l, w], low - 0.04, low);
            for (i, j) in [(-1., -1.), (-1., 1.), (1., -1.), (1., 1.)] {
                let p = flat(f.at(i * (l - 0.05), j * (w - 0.05), 0.));
                out.extend(bar(self.on_ground(p), at(p, low - 0.04), 0.025));
            }
            return out.into_iter().map(|f| piece(Kind::Wall, f, look)).collect();
        }
        if let (true, Some(back)) = (plain && four && matches!(thing, "chair" | "armchair"), self.back(t, e)) {
            return self.chairs(t, low, back).into_iter().map(|f| piece(Kind::Wall, f, look)).collect();
        }
        if plain && low - t.ground > 1.5 && look == "wood" && four && Frame::of(&t.points).half[1] < 0.25 {
            look = "timber"; // a post, of one piece from its foot to its top
        }
        if let (true, Shape::Ellipse(s)) = (plain && look == "stone" && whole, &e.shape) {
            // a boulder
            let (sin, cos) = s.angle_deg.to_radians().sin_cos();
            let turn = |p: Place| [s.x + p[0] * cos - p[1] * sin, s.y + p[0] * sin + p[1] * cos, p[2]];
            return lump(t.ground, s.length_m / 2., s.width_m / 2., low - t.ground, (s.x + s.y).rem_euclid(1.), 9).into_iter().map(|f| piece(Kind::Curve, f.into_iter().map(turn).collect::<Ring>(), look)).collect();
        }
        if plain && look == "earth" && t.does == Does::Closed {
            return tub(faces, t, look, look); // a pot or a planter
        }
        if plain && look == "water" && low - t.ground > 0.05 {
            return tub(faces, t, if thing == "hot_tub" { "wood" } else if t.does == Does::GoAround { "stone" } else { "concrete" }, "water");
        }
        all(look, faces)
    }

    /// The round top of a tunnel, `i` of the way from its middle (0) to its end (1). It goes along its longer side unless its ridge is said short.
    fn hoop(&self, t: &Thing, low: f64, i: f64) -> Ring {
        let f = self.across(t);
        (0..=STEP).map(|k| (PI * k as f64 / STEP as f64).sin_cos()).map(|(s, c)| {
            let p = f.at(i * f.half[0], -f.half[1] * c, 0.);
            let z = self.ground(p[0], p[1]);
            [p[0], p[1], z + (low - z) * s]
        }).collect()
    }

    fn across(&self, t: &Thing) -> Frame {
        let f = Frame::of(&t.points);
        if t.told.ridge.as_deref() == Some("short") { f.turned() } else { f }
    }

    fn hoops(&self, t: &Thing, low: f64) -> Vec<Piece> {
        let n = (2. * self.across(t).half[0] / HOOP_M).round_ties_even().max(1.);
        let rings: Vec<Ring> = (0..=n as usize).map(|i| self.hoop(t, low, 2. * i as f64 / n - 1.)).collect();
        let mut bars: Vec<(Place, Place)> = rings.iter().flat_map(|r| r.windows(2).map(|w| (w[0], w[1]))).collect();
        bars.extend(rings.windows(2).map(|r| (r[0][STEP / 2], r[1][STEP / 2])));
        bars.into_iter().flat_map(|(p, q)| bar(p, q, 0.02)).map(|f| piece(Kind::Curve, f, "metal")).collect()
    }

    /// A seat, its legs and its back, on the side of the plan `back` points to. Stacked ones show the seat and the back of each.
    fn chairs(&self, t: &Thing, top: f64, back: f64) -> Vec<Ring> {
        let (s, c) = back.to_radians().sin_cos();
        let f = Frame::of(&t.points);
        let towards = |f: &Frame| f.ways[0][0] * c + f.ways[0][1] * s;
        let f = if towards(&f.turned()).abs() > towards(&f).abs() { f.turned() } else { f };
        let ([deep, wide], side) = (f.half, if towards(&f) > 0. { 1. } else { -1. });
        let (g, n) = (t.ground, t.told.stack.unwrap_or(1).max(1));
        let seat = (0.55 * (top - g)).min(SEAT_M);
        let rise = if n > 1 { (top - g - 2. * seat) / f64::from(n - 1) } else { 0. }; // the back of the last one ends at the top
        let mut out = vec![];
        for (i, j) in [(-1., -1.), (-1., 1.), (1., -1.), (1., 1.)] {
            let p = flat(f.at(i * (deep - 0.03), j * (wide - 0.03), 0.));
            out.extend(bar(self.on_ground(p), at(p, g + seat), 0.02));
        }
        for k in 0..n {
            let z = g + seat + (f64::from(k) * rise).max(0.);
            out.extend(f.slab([0., 0.], [deep, wide], z - 0.04, z));
            out.extend(f.slab([side * (deep - 0.03), 0.], [0.03, wide], z, if k == n - 1 { top } else { top.min(z + seat) }));
        }
        out
    }

    /// From each post under this roof to the roof, both ways along its edge.
    fn braces(&self, t: &Thing, look: &str) -> Vec<Piece> {
        if t.under.is_none() || t.low.is_none() || t.high.is_none() {
            return vec![];
        }
        let post = |o: &Thing| {
            let f = (o.does == Does::Closed && o.id != t.id && o.points.len() == 4 && o.low.is_some()).then(|| Frame::of(&o.points))?;
            (f.half[0] < 0.25 && (self.carried(o) - beneath(t, f.middle)).abs() < 0.05).then_some(f.middle)
        };
        let posts: Vec<Point> = if t.told.posts { t.points.clone() } else { self.scene.things.iter().filter_map(post).collect() };
        let mut out = vec![];
        for p in posts {
            for (a, b) in sides(&t.points) {
                let l = one(dist(a, b));
                if near(&[a, b], p) > BRACE_M / 2. {
                    continue;
                }
                for s in [-BRACE_M, BRACE_M] {
                    let q = [p[0] + s * (b[0] - a[0]) / l, p[1] + s * (b[1] - a[1]) / l];
                    if inside(&t.points, q) || near_ring(&t.points, q) < 1e-6 {
                        out.extend(bar(at(p, beneath(t, p) - BRACE_M), at(q, beneath(t, q)), 0.04).into_iter().map(|f| piece(Kind::Post, f, grain(look))));
                    }
                }
            }
        }
        out
    }

    /// A crown that no trunk was drawn for stands on one; that of a conifer is a cone.
    fn tree(&self, t: &Thing, thing: &str, look: &str) -> Vec<Piece> {
        let (p, top, under, whole) = (&t.points, t.low.unwrap(), t.under.unwrap_or(t.ground), t.part.is_empty());
        let c = mean(p);
        let faces: Vec<Ring> = if thing == "conifer" {
            let r = p.iter().map(|&p| dist(p, c)).sum::<f64>() / p.len() as f64;
            let ring: Ring = (0..12).map(|k| (2. * PI * k as f64 / 12.).sin_cos()).map(|(s, k)| [c[0] + r * k, c[1] + r * s, under]).collect();
            sides(&ring).map(|(p, q)| vec![p, q, at(c, top)]).chain([ring.clone()]).collect()
        } else if t.told.look.as_deref() == Some("wood") {
            // its leaves are down
            return bare(c, p, if whole { t.ground } else { under }, top).into_iter().map(|f| piece(Kind::Curve, f, BARK)).collect();
        } else {
            let (n, rings) = if dist(p[0], c) > 1. { (24, 12) } else { (12, 6) };
            let side = if thing == "ivy_tree" { shaggy } else { leafy };
            self.ball(t, under, n, rings).into_iter().map(|(_, f)| f.into_iter().map(|p| side(c, p)).collect()).collect()
        };
        let skin = if !whole || look == "wood" { "leaves" } else { look }; // a ball of stone is of stone; wood is the trunk of a tree
        let mut out: Vec<Piece> = faces.into_iter().map(|f| piece(Kind::Curve, f, skin)).collect();
        if whole && under - t.ground > 0.05 {
            out.extend(bar(self.on_ground(c), at(c, under + 0.1 * (top - under)), 0.06).into_iter().map(|f| piece(Kind::Curve, f, "wood")));
        }
        out
    }

    /// The skin of a trunk, from its foot to under the middle of its crown, `low` and `high` times as wide as it is on the plan.
    fn stem(&self, t: &Thing, crown: &Thing, low: f64, high: f64) -> Vec<(Kind, Ring)> {
        let r = (area(&t.points).abs() / PI).sqrt();
        let z = crown.under.or(t.low).unwrap();
        // its head is hidden in the leaves
        let up = crown.low.filter(|l| *l != 0. && crown.told.look.as_deref() != Some("wood")).map_or(z, |l| z + 0.15 * (l - z)).max(t.ground + 0.1);
        let ring = |c: Point, k: f64| (0..9).map(|i| i as f64).map(move |i| {
            let ((s, n), u) = ((2. * PI * i / 9.).sin_cos(), 0.88 + 0.12 * (5. * i).sin());
            [c[0] + r * k * u * n, c[1] + r * k * u * s]
        });
        let foot: Ring = ring(mean(&t.points), low).map(|p| self.on_ground(p)).collect();
        let head: Ring = ring(mean(&crown.points), high).map(|p| at(p, up)).collect();
        let mut out: Vec<(Kind, Ring)> = (0..9).map(|i| (i, (i + 8) % 9)).map(|(i, h)| (Kind::Curve, vec![foot[h], foot[i], head[i], head[h]])).collect();
        out.push((Kind::Curve, head));
        out
    }
}
