//! Where the time of `beside` goes, on one thread. SPENT_IN: a folder as `serve` takes it.
use plan::{images::Photos, picture::{Frame, seen}, place::Place};
use std::{collections::HashSet, path::Path, time::Instant};

#[test]
#[ignore = "a measure, on a plan of one's own"]
fn spent() {
    let folder = std::env::var("SPENT_IN").expect("SPENT_IN");
    let place = Place::open(Path::new(&folder)).unwrap();
    let b = place.built("", "").unwrap();
    let one = rayon::ThreadPoolBuilder::new().num_threads(1).build().unwrap();
    let photos = Photos::new(Path::new(&folder).join("photos"));
    one.install(|| {
        let (mut spent, mut n, none) = ([0.; 5], 0., HashSet::new());
        let ids: Vec<_> = b.scene.plan.site.elements.iter().step_by(87).map(|e| e.id.clone()).collect();
        for (i, c) in b.scene.plan.photos.iter().enumerate() {
            let Some(eye) = b.scene.eye(&c.id) else { continue };
            let part = Frame { left: 0., top: 0., wide: eye.size[0], high: eye.size[1] };
            n += 1.;
            let mut time = |k: usize, f: &mut dyn FnMut()| { let t = Instant::now(); f(); spent[k] += t.elapsed().as_secs_f64() };
            time(0, &mut || { seen(&b.ready, eye, part, 480, &none, Some(&ids[i % ids.len()])); });
            let mut p = None;
            time(1, &mut || p = Some(seen(&b.ready, eye, part, 608, &none, None)));
            let p = p.unwrap();
            let mut im = None;
            time(2, &mut || im = Some(photos.open(&c.id).unwrap()));
            time(3, &mut || { im.as_ref().unwrap().part([0., 0., eye.size[0], eye.size[1]], 608, p.high); });
            time(4, &mut || { plan::images::Image { wide: p.wide, high: p.high, pixels: p.pixels.clone() }.jpeg().unwrap(); });
        }
        for (name, s) in ["a photo tried", "a picture of the 3D", "a photo opened", "its part", "written"].iter().zip(spent) {
            println!("{name}: {:.1} ms", 1000. * s / n);
        }
    });
}
