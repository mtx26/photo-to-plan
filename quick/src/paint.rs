//! What a thing is drawn with, from its faces: `triangles`, `edges` and `_softened` of model.py, with `normal` of shapes.py, sum for sum
//! and in the same order.
use crate::maths::{acos, norm, round, sum};
use std::collections::HashMap;
use std::hash::{BuildHasherDefault, Hasher};

pub type Place = [f64; 3];

fn sides(ring: &[Place]) -> impl Iterator<Item = (&Place, &Place)> {
    ring.iter().zip(ring[1..].iter().chain(&ring[..1]))
}

pub fn normal(face: &[Place]) -> Place {
    let n = [(1, 2), (2, 0), (0, 1)].map(|(i, j)| sum(sides(face).map(|(a, b)| (a[i] - b[i]) * (a[j] + b[j]))));
    let long = norm(n);
    n.map(|v| v / if long == 0. { 1. } else { long })
}

/// The triangles of a flat ring, as places in it: its ears cut one after the other.
pub fn triangles(ring: &[Place]) -> Vec<[usize; 3]> {
    let n = normal(ring).map(f64::abs); // seen from the side it faces most
    let most = (1..3).fold(0, |m, k| if n[k] > n[m] { k } else { m });
    let (i, j) = [(1, 2), (2, 0), (0, 1)][most];
    let flat: Vec<_> = ring.iter().map(|p| (p[i], p[j])).collect();
    let mut left: Vec<_> = (0..ring.len()).collect();
    let mut out = Vec::with_capacity(ring.len() - 2);
    let turn = |a: usize, b: usize, c: usize| (flat[b].0 - flat[a].0) * (flat[c].1 - flat[a].1) - (flat[b].1 - flat[a].1) * (flat[c].0 - flat[a].0);
    let all = sum((0..flat.len()).map(|a| (flat[a], flat[(a + 1) % flat.len()])).map(|(a, b)| a.0 * b.1 - b.0 * a.1));
    let way = if all > 0. { 1. } else { -1. };
    while left.len() > 3 {
        let corner = |m: usize| (left[(m + left.len() - 1) % left.len()], left[m], left[(m + 1) % left.len()]);
        let ear = |&m: &usize| {
            let (a, b, c) = corner(m);
            let holds = |&d: &usize| {
                ![a, b, c].contains(&d) && ![flat[a], flat[b], flat[c]].contains(&flat[d]) && turn(a, b, d) * way >= 0. && turn(b, c, d) * way >= 0. && turn(c, a, d) * way >= 0.
            };
            turn(a, b, c) * way > 0. && !left.iter().any(holds)
        };
        let flattest = || {
            // nothing but points in a line, or an outline that crosses itself
            let size = |m: usize| {
                let (a, b, c) = corner(m);
                turn(a, b, c).abs()
            };
            (1..left.len()).fold(0, |best, m| if size(m) < size(best) { m } else { best })
        };
        let m = (0..left.len()).find(ear).unwrap_or_else(flattest);
        let (a, b, c) = corner(m);
        out.push([a, b, c]);
        left.remove(m);
    }
    out.push([left[0], left[1], left[2]]);
    out
}

/// The hash of numbers taken eight bytes at once: that of the standard library is a fifth of the time of a drawing.
#[derive(Default)]
struct Mix(u64);
impl Hasher for Mix {
    fn write(&mut self, bytes: &[u8]) {
        for b in bytes.chunks(8) {
            self.write_u64(b.iter().rev().fold(0, |v, &b| v << 8 | u64::from(b)));
        }
    }
    fn write_u64(&mut self, v: u64) {
        self.0 = (self.0 ^ v).wrapping_mul(0x9E37_79B9_7F4A_7C15);
        self.0 ^= self.0 >> 32;
    }
    fn finish(&self) -> u64 {
        self.0
    }
}
type Known<K> = HashMap<K, usize, BuildHasherDefault<Mix>>;

/// What a corner is known by, rounded; one zero, not two.
fn known_by(p: &Place, digits: i32) -> [u64; 3] {
    p.map(|v| (round(v, digits) + 0.).to_bits())
}

fn dot(a: &Place, b: &Place) -> f64 {
    sum((0..3).map(|k| a[k] * b[k]))
}

/// The lines to draw, by the numbers of their ends among the corners of all the faces: where two faces meet at an angle, or where one ends.
/// Not where a face was only cut in two, nor along what is round. `faces`: whether each is round, and its ring.
pub fn edges(faces: &[(bool, &[Place])]) -> Vec<[usize; 2]> {
    struct Side {
        ends: [usize; 2],
        normals: [Place; 2], // of the first two faces that have it
        faces: usize,
        round: bool, // all of them
    }
    let (mut known, mut seen) = (Known::default(), Vec::<Side>::new());
    let mut start = 0;
    for &(curve, face) in faces {
        let n = normal(face);
        for (i, (a, b)) in sides(face).enumerate() {
            let ends = [start + i, start + (i + 1) % face.len()];
            let (p, q) = (known_by(a, 3), known_by(b, 3));
            if p == q {
                continue;
            }
            let i = *known.entry(if p < q { (p, q) } else { (q, p) }).or_insert(seen.len());
            if i == seen.len() {
                seen.push(Side { ends, normals: [n; 2], faces: 0, round: true });
            }
            let s = &mut seen[i];
            if s.faces == 1 {
                s.normals[1] = n;
            }
            s.faces += 1;
            s.round &= curve;
        }
        start += face.len();
    }
    let drawn = |s: &Side| !s.round && (s.faces == 1 || dot(&s.normals[0], &s.normals[1]).abs() < 0.97);
    seen.iter().filter(|s| drawn(s)).map(|s| s.ends).collect()
}

/// `_softened`: which way each corner looks. `sharp`: the cosine past which two faces do not pass their light on.
pub fn soft(faces: &[&[Place]], sharp: f64) -> Vec<Place> {
    let normals: Vec<Place> = faces.iter().map(|f| normal(f)).collect();
    let (mut known, mut met, mut corners) = (Known::default(), Vec::<Vec<(usize, f64)>>::new(), Vec::new());
    for (f, face) in faces.iter().enumerate() {
        for (i, p) in face.iter().enumerate() {
            let to = |q: &Place| -> Place { std::array::from_fn(|k| q[k] - p[k]) };
            let (u, v) = (to(&face[(i + face.len() - 1) % face.len()]), to(&face[(i + 1) % face.len()]));
            let long = norm(u) * norm(v);
            let c = dot(&u, &v) / if long != 0. { long } else { 1. };
            let m = *known.entry(known_by(p, 4)).or_insert(met.len());
            if m == met.len() {
                met.push(Vec::new());
            }
            met[m].push((f, acos(c.clamp(-1., 1.))));
            corners.push((f, m));
        }
    }
    let looks = |&(f, m): &(usize, usize)| {
        let near: Vec<_> = met[m].iter().filter(|(o, _)| dot(&normals[*o], &normals[f]) > sharp).collect();
        let q: Place = std::array::from_fn(|k| sum(near.iter().map(|(o, wide)| normals[*o][k] * wide)));
        let long = norm(q);
        if long != 0. { q.map(|v| round(v / long, 3)) } else { normals[f] }
    };
    corners.iter().map(looks).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_box_has_its_twelve_edges_and_a_cut_face_none_more() {
        let p = |i: usize| [(i & 1) as f64, (i >> 1 & 1) as f64, (i >> 2) as f64];
        let faces = [[0, 1, 3, 2], [4, 5, 7, 6], [0, 1, 5, 4], [2, 3, 7, 6], [0, 2, 6, 4], [1, 3, 7, 5]].map(|f| f.map(p));
        let edges = |f: &[&[Place]]| super::edges(&f.iter().map(|f| (false, *f)).collect::<Vec<_>>()).len();
        assert_eq!(edges(&faces.each_ref().map(|f| &f[..])), 12);
        let cut: Vec<[_; 3]> = faces.iter().flat_map(|f| triangles(f).into_iter().map(|t| t.map(|i| f[i]))).collect();
        assert_eq!((cut.len(), edges(&cut.iter().map(|f| &f[..]).collect::<Vec<_>>())), (12, 12));
    }
}
