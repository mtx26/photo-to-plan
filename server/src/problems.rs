//! What is told of a thing right after it is drawn: another one drawn at the same place, a strip that two grounds leave or cover both.
use crate::{plane::{Point, dist, inside, near, near_ring, sides}, site::{Does, Element, Settings}};
use std::{collections::HashSet, sync::Arc};

const SEAM: f64 = 0.02; // metres: two grounds closer than this touch
type Bounds = [f64; 4];
const APART: f64 = 0.3; // the sine from which two sides do not run the same way
const PIECES: f64 = 200.; // of a side at most, longer ones for a side drawn by mistake over kilometres

fn bounds(ring: &[Point]) -> Bounds {
    ring.iter().fold([f64::INFINITY, f64::INFINITY, f64::NEG_INFINITY, f64::NEG_INFINITY], |b, p| [b[0].min(p[0]), b[1].min(p[1]), b[2].max(p[0]), b[3].max(p[1])])
}
fn close(p: &Bounds, q: &Bounds, most: f64) -> bool {
    p[0] - most <= q[2] && q[0] - most <= p[2] && p[1] - most <= q[3] && q[1] - most <= p[3]
}

struct Thing<'a> {
    e: &'a Element,
    ring: Vec<Point>,
    bounds: Bounds,
}
impl Thing<'_> {
    fn line(&self) -> bool {
        self.e.does == Does::Line
    }
    fn far(&self, p: Point) -> f64 {
        if self.line() { near(&self.ring, p) } else { near_ring(&self.ring, p) }
    }
    fn ground(&self) -> bool {
        self.e.look != "invisible" && matches!(self.e.does, Does::Ground | Does::GoAround) && self.e.thing.is_none() && self.e.height_m.is_none()
    }
}

/// Where the sides of two grounds run side by side with a strip between them that both cover, or that neither does: how wide, its middle, how long.
fn strips(a: &Thing, b: &Thing, most: f64) -> [Vec<(f64, Point, f64)>; 2] {
    let mut found = [vec![], vec![]];
    let along = |t: &Thing, other: &Bounds| sides(&t.ring).filter_map(|(p, q)| { let o = bounds(&[p, q]); (dist(p, q) > 0. && close(&o, other, most)).then_some((p, q, dist(p, q), o)) }).collect::<Vec<_>>();
    let there = along(b, &a.bounds);
    for (p, q, l, r) in along(a, &b.bounds) {
        let u = [(q[0] - p[0]) / l, (q[1] - p[1]) / l];
        for (c, d, m, o) in &there {
            let v = [(d[0] - c[0]) / m, (d[1] - c[1]) / m];
            if (u[0] * v[1] - u[1] * v[0]).abs() > APART || !close(&r, o, most) {
                continue;
            }
            let at = |z: &Point| (z[0] - p[0]) * u[0] + (z[1] - p[1]) * u[1];
            let (t0, t1) = (at(c).min(at(d)).max(0.), at(c).max(at(d)).min(l));
            // in pieces as long as the widest strip: it may close, or be covered, further on
            let n = ((t1 - t0) / most).clamp(0., PIECES).ceil();
            for j in 0..n as usize {
                let t = t0 + (t1 - t0) * (j as f64 + 0.5) / n;
                let x = [p[0] + t * u[0], p[1] + t * u[1]];
                let w = (c[0] - x[0]) * v[1] - (c[1] - x[1]) * v[0];
                let mid = [x[0] + w * v[1] / 2., x[1] - w * v[0] / 2.];
                let both = inside(&a.ring, mid);
                if SEAM < w.abs() && w.abs() <= most && both == inside(&b.ring, mid) {
                    found[usize::from(both)].push((w.abs(), mid, (t1 - t0) / n));
                }
            }
        }
    }
    found
}

/// What is wrong with these things among all those of the plan.
pub fn of(all: &[Arc<Element>], set: &Settings, mine: &HashSet<String>) -> Vec<String> {
    let all: Vec<Thing> = all.iter().map(|e| { let ring = e.shape.outline(); Thing { e, bounds: bounds(&ring), ring } }).collect();
    let pairs = |keep: &dyn Fn(&Thing) -> bool| {
        let those: Vec<&Thing> = all.iter().filter(|t| keep(t)).collect();
        let mut out = vec![];
        for (i, a) in those.iter().enumerate() {
            for b in &those[i + 1..] {
                if mine.contains(&a.e.id) || mine.contains(&b.e.id) {
                    out.push((*a, *b));
                }
            }
        }
        out
    };
    let mut out = vec![];
    for (a, b) in pairs(&|t| t.e.does != Does::Ground) {
        let small = |t: &Thing| set.twin_m.min(dist([t.bounds[0], t.bounds[1]], [t.bounds[2], t.bounds[3]]) / 4.); // small things stand close without being one
        let off = small(a).min(small(b));
        if a.bounds.iter().zip(&b.bounds).all(|(u, v)| (u - v).abs() <= off) && a.ring.iter().all(|p| b.far(*p) <= off) && b.ring.iter().all(|p| a.far(*p) <= off) {
            out.push(format!("{} and {} are drawn at the same place: one thing drawn twice?", b.e.name, a.e.name));
        }
    }
    let most = set.gap_m;
    for (a, b) in pairs(&|t| t.ground()) {
        if !close(&a.bounds, &b.bounds, most) {
            continue;
        }
        let [mut bare, both] = strips(a, b, most);
        if !bare.is_empty() {
            // something else is drawn there: a border, a wall, a lawn under two paths
            let other: Vec<&Thing> = all.iter().filter(|t| t.e.look != "invisible" && t.e.id != a.e.id && t.e.id != b.e.id && close(&a.bounds, &t.bounds, most) && close(&b.bounds, &t.bounds, most)).collect();
            bare.retain(|z| !other.iter().any(|t| if t.line() { near(&t.ring, z.1) <= z.0.max(t.e.thickness_m.unwrap_or(0.)) / 2. + SEAM } else { inside(&t.ring, z.1) }));
        }
        let meant = a.e.look == b.e.look || a.e.laps.contains(&b.e.id) || b.e.laps.contains(&a.e.id);
        for (strip, said) in [(bare, "leave a gap of"), (if meant { vec![] } else { both }, "overlap by")] {
            let long: f64 = strip.iter().map(|z| z.2).sum();
            let Some((w, at, _)) = strip.into_iter().max_by(|x, y| x.0.total_cmp(&y.0)) else { continue };
            if long >= set.gap_long_m.max(2. * w) { // else they meet at a corner only
                out.push(format!("{} and {} {said} {w:.2} m at [{:.2}, {:.2}], along {long:.1} m: if they touch there, give both the same points", b.e.name, a.e.name, at[0], at[1]));
            }
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn a_strip_and_a_thing_drawn_twice_are_told_once() {
        let thing = |id: &str, does: &str, look: &str, [x, y, a, b]: [f64; 4]| Arc::new(serde_json::from_value::<Element>(json!({"id": id, "name": id, "does": does, "look": look, "shape": {"form": "points", "points": [[x, y], [a, y], [a, b], [x, b]]}})).unwrap());
        let mut all = vec![thing("lawn", "ground", "grass", [0., 0., 4., 4.]), thing("path", "ground", "gravel", [4.1, 0., 6., 4.]), thing("shed", "closed", "wood", [1., 1., 3., 3.]), thing("hut", "closed", "wood", [1.1, 1., 3., 3.1]), thing("yard", "ground", "paving", [0., 3.9, 4., 8.])];
        let told = |all: &[Arc<Element>], mine: &str| of(all, &Settings::default(), &HashSet::from([mine.to_string()]));
        let path = told(&all, "path"); // as wide all along: which place is told does not matter
        assert!(path.len() == 1 && path[0].starts_with("path and lawn leave a gap of 0.10 m at [4.05, "), "{path:?}");
        assert_eq!(told(&all, "hut"), ["hut and shed are drawn at the same place: one thing drawn twice?"]);
        assert!(told(&all, "yard").iter().any(|p| p.starts_with("yard and lawn overlap by 0.10 m")));
        all.push(thing("border", "closed", "stone", [4., 0., 4.1, 4.]));
        assert!(told(&all, "path").is_empty(), "something is drawn there");
    }
}
