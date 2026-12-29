//! Many flat rings of places, one after the other in one list: a plan holds hundreds of thousands of corners.
use crate::camera::Place;
use std::sync::Arc;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum Kind {
    Wall,
    Curve, // of what is round: no line is drawn along it
    Top,
    Post,
    Under,
    Eaves,
}

#[derive(Clone, Debug)]
pub struct Face {
    pub kind: Kind,
    pub smooth: bool, // the light passes softly from it to the next one
    pub look: Arc<str>,
    end: u32,
}

#[derive(Clone, Debug, Default)]
pub struct Faces {
    pub corners: Vec<Place>,
    pub faces: Vec<Face>,
}

impl Faces {
    pub fn push(&mut self, kind: Kind, smooth: bool, look: &Arc<str>, ring: impl IntoIterator<Item = Place>) {
        self.corners.extend(ring);
        self.faces.push(Face { kind, smooth, look: look.clone(), end: self.corners.len() as u32 });
    }

    pub fn len(&self) -> usize {
        self.faces.len()
    }

    pub fn is_empty(&self) -> bool {
        self.faces.is_empty()
    }

    pub fn iter(&self) -> impl Iterator<Item = (&Face, &[Place])> {
        let mut from = 0;
        self.faces.iter().map(move |f| (f, &self.corners[std::mem::replace(&mut from, f.end as usize)..f.end as usize]))
    }

    /// The lowest and the highest corner of the box around them.
    pub fn ends(&self) -> Option<(Place, Place)> {
        ends(&self.corners)
    }
}

pub fn ends(places: &[Place]) -> Option<(Place, Place)> {
    let first = *places.first()?;
    Some(places.iter().fold((first, first), |(lo, hi), p| ([0, 1, 2].map(|k| lo[k].min(p[k])), [0, 1, 2].map(|k| hi[k].max(p[k])))))
}

/// The way a ring faces, one long.
pub fn normal(ring: &[Place]) -> Place {
    let mut n = [0.; 3];
    for (i, b) in ring.iter().enumerate() {
        let a = ring[(i + ring.len() - 1) % ring.len()];
        for (k, (i, j)) in [(1, 2), (2, 0), (0, 1)].into_iter().enumerate() {
            n[k] += (a[i] - b[i]) * (a[j] + b[j]);
        }
    }
    let l = (n[0] * n[0] + n[1] * n[1] + n[2] * n[2]).sqrt();
    n.map(|v| v / if l > 0. { l } else { 1. })
}
