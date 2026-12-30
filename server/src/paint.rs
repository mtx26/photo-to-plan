//! The faces of a thing as triangles, the lines to draw along them, and which way each corner of what is smooth looks.
use crate::{camera::{Place, dot}, faces::normal, plane::{round, sides}};
use std::collections::HashMap;

const SHARP: f64 = 0.25881904510252074; // the cosine of 75 degrees: between two smooth faces, a wider angle stays an edge

/// The triangles of a flat ring, as places in it: its ears cut one after the other.
pub fn triangles(ring: &[Place]) -> Vec<[usize; 3]> {
    let n = normal(ring).map(f64::abs); // seen from the side it faces most
    let most = (1..3).fold(0, |m, k| if n[k] > n[m] { k } else { m });
    let (i, j) = [(1, 2), (2, 0), (0, 1)][most];
    let flat: Vec<_> = ring.iter().map(|p| (p[i], p[j])).collect();
    let mut left: Vec<_> = (0..ring.len()).collect();
    let mut out = Vec::with_capacity(ring.len() - 2);
    let turn = |a: usize, b: usize, c: usize| (flat[b].0 - flat[a].0) * (flat[c].1 - flat[a].1) - (flat[b].1 - flat[a].1) * (flat[c].0 - flat[a].0);
    let all = sides(&flat).map(|(a, b)| a.0 * b.1 - b.0 * a.1).sum::<f64>();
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
/// `faces`: whether each is round, and its ring. As places among those of all the faces.
pub fn edges(faces: &[(bool, &[Place])]) -> Vec<[usize; 2]> {
    struct Side {
        ends: [usize; 2],
        normals: [Place; 2], // of the first two faces that have it
        faces: usize,
        round: bool, // all of them
    }
    let at = |p: Place| p.map(|v| (round(v, 3) + 0.).to_bits()); // one zero, not two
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
    let drawn = |s: &Side| !s.round && (s.faces == 1 || dot(s.normals[0], s.normals[1]).abs() < 0.97);
    seen.iter().filter(|s| drawn(s)).map(|s| s.ends).collect()
}

/// Which way each corner of these faces looks, for the light alone: as all that meet there and are less than `SHARP` from each other, the wider
/// their corner there the more.
pub fn softened(faces: &[&[Place]]) -> Vec<Place> {
    let at = |p: Place| p.map(|v| (round(v, 4) + 0.).to_bits());
    let ways: Vec<Place> = faces.iter().map(|f| normal(f)).collect();
    let mut met: HashMap<[u64; 3], Vec<(Place, f64)>> = HashMap::new();
    for (f, n) in faces.iter().zip(&ways) {
        for (i, &p) in f.iter().enumerate() {
            let to = |q: Place| [0, 1, 2].map(|k| q[k] - p[k]);
            let (u, v) = (to(f[(i + f.len() - 1) % f.len()]), to(f[(i + 1) % f.len()]));
            let size = (dot(u, u) * dot(v, v)).sqrt();
            met.entry(at(p)).or_default().push((*n, (dot(u, v) / if size > 0. { size } else { 1. }).clamp(-1., 1.).acos()));
        }
    }
    let mut out = vec![];
    for (f, n) in faces.iter().zip(&ways) {
        for &p in *f {
            let q = met[&at(p)].iter().filter(|(m, _)| dot(*m, *n) > SHARP).fold([0.; 3], |q, (m, wide)| [0, 1, 2].map(|k| q[k] + m[k] * wide));
            let l = dot(q, q).sqrt();
            out.push(if l > 0. { q.map(|v| round(v / l, 3)) } else { *n });
        }
    }
    out
}
