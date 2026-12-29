//! `triangles` and `edges` of model.py, with `normal` of shapes.py: most of what a thing costs to draw.
use crate::maths::{norm, round, sum};
use std::collections::HashMap;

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

/// The lines to draw: where two faces meet at an angle, or where one ends. Not where a face was only cut in two, nor along what is round.
/// `faces`: whether each is round, and its ring.
pub fn edges(faces: &[(bool, &[Place])]) -> Vec<[Place; 2]> {
    let all: Vec<&Place> = faces.iter().flat_map(|f| f.1).collect();
    edges_at(faces).iter().map(|l| l.map(|i| *all[i])).collect()
}

/// The same, as places among those of all the faces.
pub fn edges_at(faces: &[(bool, &[Place])]) -> Vec<[usize; 2]> {
    struct Side {
        ends: [usize; 2],
        normals: [Place; 2], // of the first two faces that have it
        faces: usize,
        round: bool, // all of them
    }
    let at = |p: &Place| p.map(|v| (round(v, 3) + 0.).to_bits()); // one zero, not two
    let (mut known, mut seen) = (HashMap::new(), Vec::<Side>::new());
    let mut start = 0;
    for &(curve, face) in faces {
        let n = normal(face);
        for (i, (a, b)) in sides(face).enumerate() {
            let ends = [start + i, start + (i + 1) % face.len()];
            let (p, q) = (at(a), at(b));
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
    let drawn = |s: &Side| !s.round && (s.faces == 1 || sum((0..3).map(|k| s.normals[0][k] * s.normals[1][k])).abs() < 0.97);
    seen.iter().filter(|s| drawn(s)).map(|s| s.ends).collect()
}
