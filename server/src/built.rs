//! The 3D of a plan, kept ready to be looked at. After a change, only what it touches is made again.
use crate::{drawing::Part, picture::Ready, scene::{Scene, Thing, slender}, site::{Does, Plan}, store::{MAIN, Row, Store, Version}};
use rayon::prelude::*;
use std::{collections::{HashMap, HashSet}, sync::{Arc, Mutex}};

#[derive(Clone)]
pub struct Shown {
    pub part: Arc<Part>,
    pub ready: Arc<Ready>,
}
impl Shown {
    fn new(part: Part) -> Self {
        Shown { ready: Arc::new(Ready::new(&part)), part: Arc::new(part) }
    }
}

/// A plan of the place, at one version: its heights and its 3D.
pub struct Built {
    pub version: Arc<Version>,
    pub season: String,
    pub scene: Scene,
    pub lying: Vec<Shown>,
    pub standing: Vec<Shown>, // in the order of `Scene::standing`
    pub ready: Vec<Arc<Ready>>, // all of them
    pub made: usize, // how many had to be made
}

/// Whether a kind of line is the very same in both: tables that did not change are shared.
fn same_rows(a: &[Arc<Row>], b: &[Arc<Row>]) -> bool {
    a.len() == b.len() && a.iter().zip(b).all(|(a, b)| Arc::ptr_eq(a, b))
}

impl Built {
    pub fn new(version: Arc<Version>, season: &str, had: Option<&Built>) -> Result<Self, String> {
        let scene = Scene::new(Arc::new(Plan::of(&version, season)?), season);
        let had = had.filter(|h| {
            // what all the 3D hangs on
            let same = |plan: &str, kind: &str| same_rows(version.all(plan, kind), h.version.all(plan, kind));
            h.season == season && same(season, "head") && same(season, "material") && same("", "photo") && h.scene.ground == scene.ground && h.scene.walls == scene.walls
        });
        let standing = scene.standing(None);
        let kept = had.map(|h| Kept::new(h, &scene));
        let lying: Vec<Shown> = match (&kept, had) {
            (Some(k), Some(h)) if k.lying => h.lying.clone(),
            _ => scene.lying(None).into_par_iter().map(Shown::new).collect(),
        };
        let was: Vec<Option<&Shown>> = standing.iter().map(|t| kept.as_ref()?.of(t, &scene)).collect();
        let made = was.iter().filter(|w| w.is_none()).count() + if kept.as_ref().is_some_and(|k| k.lying) { 0 } else { lying.len() };
        let shown: Vec<Shown> = standing.par_iter().zip(was).map(|(t, was)| was.cloned().unwrap_or_else(|| Shown::new(scene.drawn(t)))).collect();
        let ready = lying.iter().chain(&shown).map(|s| s.ready.clone()).collect();
        drop(standing);
        Ok(Built { season: season.into(), lying, standing: shown, ready, made, scene, version })
    }

    pub fn shown(&self) -> impl Iterator<Item = &Shown> {
        self.lying.iter().chain(&self.standing)
    }
}

/// What of a 3D can serve again for another version of the plan.
struct Kept<'a> {
    had: &'a Built,
    by: HashMap<&'a str, Vec<(&'a Thing, &'a Shown)>>,
    lying: bool,
    roofs: bool, // whether what stands under a roof, and what a roof stands on, are as they were
    posts: bool,
    parts: HashSet<String>, // things that have as many parts as they had, each the same
}

fn post(t: &Thing) -> bool {
    t.does == Does::Closed && t.points.len() == 4
}

impl<'a> Kept<'a> {
    fn new(had: &'a Built, now: &Scene) -> Self {
        let was = &had.scene;
        let mut by: HashMap<&str, Vec<_>> = HashMap::new();
        for (t, s) in was.standing(None).into_iter().zip(&had.standing) {
            by.entry(&t.id).or_default().push((t, s));
        }
        let group = |s: &'a Scene| -> HashMap<&'a str, Vec<&'a Thing>> {
            let mut out: HashMap<&str, Vec<&Thing>> = HashMap::new();
            s.things.iter().for_each(|t| out.entry(&t.id).or_default().push(t));
            out
        };
        // where an element comes among the others changes nothing for what stands
        let alike = |a: &Thing, b: &Thing| *a == Thing { element: a.element, ..b.clone() };
        let old = group(was);
        let mut new: HashMap<&str, Vec<&Thing>> = HashMap::new();
        now.things.iter().for_each(|t| new.entry(&t.id).or_default().push(t));
        let parts: HashSet<String> = new.iter().filter(|(id, all)| old.get(*id).is_some_and(|o| o.len() == all.len() && o.iter().zip(*all).all(|(a, b)| alike(a, b)))).map(|(id, _)| id.to_string()).collect();
        let moved = |of: fn(&Thing) -> bool| old.iter().chain(&new).any(|(id, all)| !parts.contains(*id) && all.iter().any(|t| of(t)));
        // the ground, and all that is drawn on it: the same things, in the same order
        let on = |s: &Scene| -> Vec<(usize, Option<usize>)> {
            s.on_ground().into_iter().map(|i| {
                let id = &s.plan.site.elements[i].id;
                (Arc::as_ptr(&s.plan.site.elements[i]) as usize, s.kept_of(id).map(|o| Arc::as_ptr(o) as usize))
            }).collect()
        };
        let planes = |s: &Scene| s.on_ground().into_iter().map(|i| s.on.get(&s.plan.site.elements[i].id).cloned()).collect::<Vec<_>>();
        let lying = was.slabs == now.slabs && on(was) == on(now) && planes(was) == planes(now);
        Kept { had, by, lying, roofs: !moved(|t| t.does == Does::Covered), posts: !moved(post), parts }
    }

    /// What was made of this thing, if it would come out the same.
    fn of(&self, t: &Thing, now: &Scene) -> Option<&'a Shown> {
        let was = &self.had.scene;
        let (_, shown) = self.by.get(&*t.id)?.iter().find(|(o, _)| o.part == t.part && self.parts.contains(&t.id))?;
        let (e, o) = (now.element(t), &was.plan.site.elements[*was.at.get(&t.id)?]);
        let same = std::ptr::eq(e, &**o)
            && e.thing.as_ref().is_none_or(|m| match (now.plan.site.things.get(m), was.plan.site.things.get(m)) {
                (Some(a), Some(b)) => Arc::ptr_eq(a, b),
                (a, b) => a.is_none() && b.is_none(),
            })
            && now.on.get(&t.id) == was.on.get(&t.id)
            && now.afloat.get(&t.id) == was.afloat.get(&t.id)
            && (self.roofs || !slender(t.does, &t.points))
            && (self.posts && self.roofs || t.does != Does::Covered);
        same.then_some(*shown)
    }
}

/// The 3D of the plans of a store, and of their trials: the last version of each is kept.
pub struct Ready3D {
    store: Arc<Store>,
    kept: Mutex<HashMap<(String, String), Arc<Mutex<Option<Arc<Built>>>>>>,
}
impl Ready3D {
    pub fn new(store: Arc<Store>) -> Self {
        Ready3D { store, kept: Mutex::default() }
    }

    fn slot(&self, branch: &str, season: &str) -> Arc<Mutex<Option<Arc<Built>>>> {
        self.kept.lock().unwrap().entry((branch.into(), season.into())).or_default().clone()
    }

    /// The plan as it is now. Those who ask while it is being made wait for it, and it is made once.
    pub fn now(&self, branch: &str, season: &str) -> Result<Arc<Built>, String> {
        let slot = self.slot(branch, season);
        let mut slot = slot.lock().unwrap_or_else(|e| e.into_inner());
        let version = self.store.now(branch).ok_or_else(|| format!("no trial is called {branch}"))?;
        if let Some(b) = slot.as_ref().filter(|b| Arc::ptr_eq(&b.version, &version)) {
            return Ok(b.clone());
        }
        // a trial begins as the plan is
        let main = if slot.is_none() && branch != MAIN { self.slot(MAIN, season).try_lock().ok().and_then(|m| m.clone()) } else { None };
        let built = Arc::new(Built::new(version, season, slot.as_deref().or(main.as_deref()))?);
        *slot = Some(built.clone());
        Ok(built)
    }

    pub fn forget(&self, branch: &str) {
        self.kept.lock().unwrap().retain(|k, _| k.0 != branch);
    }
}
