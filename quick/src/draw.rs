//! The faces put in place as a perfect lens shows them, that picture bent to the lens of the photo, the pixels of each thing counted, the
//! wires and the lines: `seen` of beside.py before the colours, sum for sum and in the same order. `None`: Python is to draw.
use crate::maths::hypot;

const LEAST: f64 = 0.05; // metres before the lens, under which `on` gives no place
const WIDEST: usize = 1 << 15;

/// In the order of quick.py.
#[repr(C)]
#[derive(Clone, Copy)]
pub struct View {
    x: f64,
    y: f64,
    up: f64,
    focal: f64,
    cos: f64,
    sin: f64,
    fwd: [f64; 3],
    right: [f64; 2],
    down: [f64; 3],
    left: f64, // the picture of the perfect lens
    top: f64,
    k: f64,
    close: f64,
    limit: f64,
    bend: f64, // its lens (`bent` of camera.py), the square of half its width, its middle, and the part of the photo
    tube: f64,
    half2: f64,
    cu: f64,
    cv: f64,
    photo_left: f64,
    photo_top: f64,
    photo_k: f64,
}

/// In that picture, the inverse of how far, and how far.
#[derive(Clone, Copy, Default)]
struct Spot {
    x: f64,
    y: f64,
    z: f64,
    far: f64,
}

#[derive(Clone, Copy)]
struct Face {
    piece: i32,
    group: i32,
    triangle: i32, // -1 for a line
    thing: i32,
    steep: f64,
}

/// A line to draw, or half a side of a wire.
#[derive(Clone, Copy)]
struct Stroke {
    ends: [[f64; 3]; 2], // for one that goes behind the lens
    a: Spot,
    b: Spot,
    much: f64,
    colour: [f64; 3],
    piece: i32,
    group: i32,
    thing: i32,
    whole: bool,
    doubtful: bool,
}

/// A piece, as `flat` of quick.py makes it.
struct Piece<'a> {
    ends: &'a [[f64; 3]],
    corners: &'a [[f64; 3]],
    colour: &'a [[f64; 3]],
    group: &'a [[i32; 4]],
    triangle: &'a [[i32; 3]],
    line: &'a [[i32; 2]],
}

/// The inverse of how far, and the number of a face, 0 for none.
#[derive(Default)]
struct Layer {
    far: Vec<f64>,
    whose: Vec<i32>,
}

/// What a picture is told in, see quick.py.
pub struct Out<'a> {
    pub far: &'a mut [f64],
    pub whose: &'a mut [i32],
    pub shows: &'a mut [i32],
    pub veil: &'a mut [f64],
    pub more: &'a mut [i64],
}

pub struct Count<'a> {
    pub much: &'a mut [f64], // -1 for a thing that is not there: a wire may add nothing, and is told all the same
    pub order: &'a mut [i32],
    pub told: usize,
}

impl Count<'_> {
    fn add(&mut self, thing: i32, much: f64) {
        if thing < 0 {
            return;
        }
        let v = &mut self.much[thing as usize];
        if *v < 0. {
            *v = 0.;
            self.order[self.told] = thing;
            self.told += 1;
        }
        *v += much;
    }
}

impl View {
    fn on(&self, p: &[f64; 3]) -> Option<Spot> {
        let (dx, dy, dz) = (p[0] - self.x, p[1] - self.y, p[2] - self.up);
        let far = dx * self.fwd[0] + dy * self.fwd[1] + dz * self.fwd[2];
        let r = dx * self.right[0] + dy * self.right[1];
        let w = dx * self.down[0] + dy * self.down[1] + dz * self.down[2];
        if !far.is_finite() {
            return None;
        }
        if far < LEAST {
            return Some(Spot { far, ..Spot::default() });
        }
        let (a, b) = (self.focal * r / far, self.focal * w / far);
        let x = (a * self.cos - b * self.sin - self.left) * self.k;
        let y = (a * self.sin + b * self.cos - self.top) * self.k;
        (x.is_finite() && y.is_finite()).then_some(Spot { x, y, z: 1. / far, far })
    }

    /// `_cut`, then where that is: of 3 corners at most, so that 4 at most come out.
    fn cut(&self, points: &[[f64; 3]], far: &[f64]) -> Option<([Spot; 4], usize)> {
        let (mut out, mut m) = ([Spot::default(); 4], 0);
        for i in 0..points.len() {
            let j = (i + 1) % points.len();
            let (here, there) = (far[i] >= self.close, far[j] >= self.close);
            if here {
                out[m] = self.on(&points[i])?;
                m += 1;
            }
            if here != there {
                let k = (self.close - far[i]) / (far[j] - far[i]);
                out[m] = self.on(&std::array::from_fn(|c| points[i][c] + (points[j][c] - points[i][c]) * k))?;
                m += 1;
            }
        }
        Some((out, m))
    }

    /// From the picture of the perfect lens to the photo: none for what this lens does not show.
    fn bend(&self, q: Spot) -> Option<Spot> {
        let (mut x, mut y) = (q.x / self.k + self.left, q.y / self.k + self.top);
        let k = 1. - self.bend * (x * x + y * y) / self.half2;
        if !(0.2 < k && k < 2.) {
            return None;
        }
        x /= k;
        y /= k;
        if self.tube > 0. {
            let a = (x / self.tube).atan();
            x = self.tube * a;
            y *= a.cos();
        } else if self.tube != 0. {
            let r = hypot(x, y);
            if r != 0. {
                let k = -self.tube * (r / -self.tube).atan() / r;
                x *= k;
                y *= k;
            }
        }
        Some(Spot { x: (x + self.cu - self.photo_left) * self.photo_k, y: (y + self.cv - self.photo_top) * self.photo_k, ..q })
    }
}

/// Every number in it is within what it holds, or there is no piece.
fn opened(data: &[u8]) -> Option<Piece<'_>> {
    let (head, rest) = data.split_at_checked(16)?;
    let head: [i32; 4] = std::array::from_fn(|i| i32::from_ne_bytes(head[4 * i..4 * i + 4].try_into().unwrap()));
    if head.iter().any(|&n| n < 0) {
        return None;
    }
    let [n, groups, triangles, lines] = head.map(|n| n as usize);
    let doubles = 8 * (24 + 3 * n + 3 * groups);
    if rest.len() != doubles + 4 * (4 * groups + 3 * triangles + 2 * lines) {
        return None;
    }
    let (points, numbers) = rest.split_at(doubles);
    let points: &[[f64; 3]] = seen_as(points)?;
    let (group, numbers) = numbers.split_at(16 * groups);
    let (triangle, line) = numbers.split_at(12 * triangles);
    let o = Piece { ends: &points[..8], corners: &points[8..8 + n], colour: &points[8 + n..], group: seen_as(group)?, triangle: seen_as(triangle)?, line: seen_as(line)? };
    let (mut t, mut l) = (0, 0);
    for g in o.group {
        if !(0..=2).contains(&g[0]) || g[2] < 0 || g[3] < 0 {
            return None;
        }
        t += g[2] as usize;
        l += g[3] as usize;
    }
    let held = |&i: &i32| 0 <= i && (i as usize) < n;
    (t == triangles && l == lines && o.triangle.as_flattened().iter().all(held) && o.line.as_flattened().iter().all(held)).then_some(o)
}

/// Bytes as the numbers they hold, without a copy.
fn seen_as<T: Number>(data: &[u8]) -> Option<&[T]> {
    // SAFETY: `Number` is only of arrays of f64 or i32, for which any bits are a number; what is not aligned is refused.
    let (before, all, after) = unsafe { data.align_to::<T>() };
    (before.is_empty() && after.is_empty()).then_some(all)
}
trait Number {}
impl<const N: usize> Number for [f64; N] {}
impl<const N: usize> Number for [i32; N] {}

fn within(v: f64, most: usize) -> usize {
    if v > 0. { if v < most as f64 { v as usize } else { most } } else { 0 }
}

/// One face in place: how much its depth goes in a pixel, or nothing when it has no row there.
#[inline]
fn put(a: Spot, b: Spot, c: Spot, wide: usize, high: usize, layer: &mut Layer, f: i32) -> Option<Option<f64>> {
    let (y0, y1, w) = ((a.y - 0.5).ceil(), (c.y - 0.5).ceil(), wide as f64);
    if y0 == y1 || (a.x < 0. && b.x < 0. && c.x < 0.) || (a.x > w && b.x > w && c.x > w) {
        return Some(None);
    }
    let area = (b.x - a.x) * (c.y - a.y) - (c.x - a.x) * (b.y - a.y);
    if -1e-9 < area && area < 1e-9 {
        return Some(None);
    }
    let across = ((b.z - a.z) * (c.y - a.y) - (c.z - a.z) * (b.y - a.y)) / area;
    let down = ((b.x - a.x) * (c.z - a.z) - (c.x - a.x) * (b.z - a.z)) / area;
    let long = (c.x - a.x) / (c.y - a.y);
    let first = if b.y > a.y { (b.x - a.x) / (b.y - a.y) } else { 0. };
    let last = if c.y > b.y { (c.x - b.x) / (c.y - b.y) } else { 0. };
    let mut drawn = false;
    for y in within(y0, high)..within(y1, high) {
        let at = y as f64 + 0.5;
        let l = a.x + (at - a.y) * long;
        let r = if at < b.y { a.x + (at - a.y) * first } else { b.x + (at - b.y) * last };
        if !l.is_finite() || !r.is_finite() {
            return None;
        }
        let (l, r) = if l < r { (l, r) } else { (r, l) };
        let (x0, x1) = (within((l - 0.5).ceil(), wide), within((r - 0.5).ceil(), wide));
        if x0 >= x1 {
            continue;
        }
        drawn = true;
        let mut near = a.z + across * (x0 as f64 + 0.5 - a.x) + down * (at - a.y);
        let far = &mut layer.far[y * wide + x0..y * wide + x1];
        let whose = &mut layer.whose[y * wide + x0..y * wide + x1];
        if far.len() > 12 {
            // as Python does to go faster: the last bit of a sum may tell the two ways apart
            let to = near + across * (far.len() - 1) as f64;
            let (mut low, mut top) = (far[0], far[0]);
            for &v in far.iter() {
                top = if v > top { v } else { top };
                low = if v < low { v } else { low };
            }
            if top < if to < near { to } else { near } {
                for v in far {
                    *v = near;
                    near += across;
                }
                whose.fill(f);
                continue;
            }
            if low >= if to > near { to } else { near } {
                continue;
            }
        }
        for (v, w) in far.iter_mut().zip(whose) {
            if near > *v {
                *v = near;
                *w = f;
            }
            near += across;
        }
    }
    Some(drawn.then_some(across.abs() + down.abs()))
}

/// A face thinner than a pixel, its corners from the highest to the lowest, as a wire or a twig: half a side of it is drawn as a line then, that
/// much of one.
fn thin(a: Spot, b: Spot, c: Spot) -> Option<(Spot, Spot, f64)> {
    let long = |p: Spot, q: Spot| (p.x - q.x).abs() + (p.y - q.y).abs();
    let (ac, ab, bc) = (long(a, c), long(a, b), long(b, c));
    let (p, q) = if ac >= ab && ac >= bc { (a, c) } else if ab >= bc { (a, b) } else { (b, c) };
    let (size, twice) = (hypot(p.x - q.x, p.y - q.y), ((b.x - a.x) * (c.y - a.y) - (c.x - a.x) * (b.y - a.y)).abs());
    (size > 2. && twice < 0.7 * size).then(|| (p, q, twice / size / 4.))
}

fn side(a: i32, b: i32) -> u64 {
    (a.min(b) as u64) << 32 | a.max(b) as u64
}

/// The sides that two thin faces have or more, once each, in order.
fn twice_there(sides: &mut Vec<u64>) {
    sides.sort_unstable();
    let mut kept = 0;
    for i in 1..sides.len() {
        if sides[i] == sides[i - 1] && (kept == 0 || sides[kept - 1] != sides[i]) {
            sides[kept] = sides[i];
            kept += 1;
        }
    }
    sides.truncate(kept);
}

/// Sizes in pixels: of the picture of the perfect lens, and of the photo.
#[derive(Clone, Copy)]
pub struct Sizes {
    pub raw: (usize, usize),
    pub photo: (usize, usize),
}

/// The lines over what is there, and the wires as a veil (4 numbers for each pixel: a colour, and how much of what is under it is left).
#[allow(clippy::too_many_arguments)]
fn line(view: &View, strokes: &mut Vec<Stroke>, lens: bool, sizes: Sizes, out: &mut Layer, faces: &mut Vec<Face>, veil: &mut [f64], count: &mut Count) -> Option<bool> {
    let ((w_, h_), (wide, high_)) = ((sizes.raw.0 as f64, sizes.raw.1 as f64), sizes.photo);
    let (mut veiled, mut n) = (false, 0);
    while n < strokes.len() {
        // a long one that the lens bends is cut, and its halves go to the end of the list
        let mut s = strokes[n];
        n += 1;
        if !s.whole && (s.a.far < view.close || s.b.far < view.close) {
            if s.a.far < view.close && s.b.far < view.close {
                continue;
            }
            let (q, m) = view.cut(&s.ends, &[s.a.far, s.b.far])?;
            if m < 2 {
                return None;
            }
            (s.a, s.b) = (q[0], q[1]);
        }
        let (mut a, mut b) = (s.a, s.b);
        if (a.x < 0. && b.x < 0.) || (a.x > w_ && b.x > w_) || (a.y < 0. && b.y < 0.) || (a.y > h_ && b.y > h_) {
            continue;
        }
        let (long, mut much) = (hypot(a.x - b.x, a.y - b.y), s.much);
        if !long.is_finite() {
            return None;
        }
        if lens && long > 32. {
            let m = Spot { x: (a.x + b.x) / 2., y: (a.y + b.y) / 2., z: (a.z + b.z) / 2., far: (a.far + b.far) / 2. };
            if strokes.len() > 1 << 24 {
                return None;
            }
            strokes.push(Stroke { b: m, whole: true, ..s });
            strokes.push(Stroke { a: m, whole: true, ..s });
            continue;
        }
        if lens {
            let (Some(p), Some(q)) = (view.bend(a), view.bend(b)) else { continue };
            (a, b) = (p, q);
        }
        if ![a.x, a.y, b.x, b.y].iter().all(|v| v.is_finite()) {
            return None;
        }
        if much < 1. {
            // as wide as it is in the photo
            much = much * hypot(a.x - b.x, a.y - b.y) / if long != 0. { long } else { 1. };
            much = if much < 0.99 { much } else { 0.99 };
        }
        let flat = (b.x - a.x).abs() > (b.y - a.y).abs();
        let (end, high) = if flat { (wide, high_) } else { (high_, wide) };
        if !flat {
            (a.x, a.y, b.x, b.y) = (a.y, a.x, b.y, b.x);
        }
        if a.x > b.x {
            (a, b) = (b, a);
        }
        let (x0, x1, top) = (within((a.x - 0.5).ceil(), end), within((b.x - 0.5).ceil(), end), high as f64);
        if x0 >= x1 || (a.y < 0. && b.y < 0.) || (a.y > top && b.y > top) {
            continue;
        }
        let (slope, deep) = ((b.y - a.y) / (b.x - a.x), (b.z - a.z) / (b.x - a.x));
        let f = i32::try_from(faces.len()).ok()?;
        faces.push(Face { piece: s.piece, group: s.group, triangle: -1, thing: -1, steep: 0. });
        for x in x0..x1 {
            if s.doubtful && (x - x0) % 5 > 2 {
                continue;
            }
            let d = x as f64 + 0.5 - a.x;
            let (y, z) = ((a.y + slope * d).ceil() - 1., a.z + deep * d);
            if !y.is_finite() {
                return None;
            }
            if !(0. <= y && y < top) {
                continue;
            }
            let i = if flat { y as usize * wide + x } else { x * wide + y as usize };
            // a line is on the faces it ends: they are held back by how much they go away in a pixel, or they would hide it
            if !(z + faces[out.whose[i] as usize].steep >= out.far[i]) {
                continue;
            }
            if much < 1. {
                if !veiled {
                    veil.as_chunks_mut::<4>().0.fill([0., 0., 0., 1.]);
                    veiled = true;
                }
                let v = &mut veil[4 * i..4 * i + 4];
                for c in 0..3 {
                    v[c] = v[c] * (1. - much) + s.colour[c] * much;
                }
                v[3] *= 1. - much;
                count.add(s.thing, much);
            } else {
                if z > out.far[i] {
                    out.far[i] = z;
                }
                out.whose[i] = f;
            }
        }
    }
    Some(veiled)
}

/// The veil over the pixels of a picture.
pub fn cover(veil: &[f64], out: &mut [u8]) {
    for (v, o) in veil.as_chunks::<4>().0.iter().zip(out.as_chunks_mut::<3>().0) {
        for c in 0..3 {
            o[c] = (v[c] + o[c] as f64 * v[3]) as u8; // held to 0 and 255
        }
    }
}

/// The pixels of each thing in `count`; for a picture, not only a count, what `out` holds. `grid`: with a lens that bends, where every 16th
/// pixel of the photo is in the picture of the perfect one, or none.
pub fn draw(view: &View, sizes: Sizes, pieces: &[&[u8]], thing: &[i32], grid: Option<&[f64]>, count: &mut Count, out: Option<Out>) -> Option<()> {
    let ((w_, h_), (wide, high)) = (sizes.raw, sizes.photo);
    if [w_, h_, wide, high].iter().any(|n| !(1..=WIDEST).contains(n)) || if grid.is_some() { wide % 16 != 0 } else { sizes.raw != sizes.photo } {
        return None;
    }
    let (picture, shown) = (out.is_some(), wide * high);
    let mut faces = vec![Face { piece: -1, group: -1, triangle: -1, thing: -1, steep: 0. }];
    let (mut spots, mut strokes, mut sides) = (Vec::new(), Vec::new(), Vec::new());
    let mut layers: [Layer; 3] = std::array::from_fn(|_| Layer { far: vec![0.; w_ * h_], whose: vec![0; w_ * h_] }); // plain, clear, cloudy
    for (n, (data, &thing)) in pieces.iter().zip(thing).enumerate() {
        let o = opened(data)?;
        if thing < -1 || thing >= count.much.len() as i32 {
            return None;
        }
        let mut e = [Spot::default(); 8];
        for (s, p) in e.iter_mut().zip(o.ends) {
            *s = view.on(p)?;
        }
        let low = |of: fn(&Spot) -> f64| e.iter().map(of).fold(f64::INFINITY, |a, b| if b < a { b } else { a });
        let top = |of: fn(&Spot) -> f64| e.iter().map(of).fold(f64::NEG_INFINITY, |a, b| if b > a { b } else { a });
        if top(|s| s.far) < view.close || low(|s| s.far) > view.limit {
            continue;
        }
        if low(|s| s.far) >= LEAST && (top(|s| s.x) < 0. || low(|s| s.x) > w_ as f64 || top(|s| s.y) < 0. || low(|s| s.y) > h_ as f64) {
            continue;
        }
        spots.clear();
        for p in o.corners {
            spots.push(view.on(p)?);
        }
        let whole = spots.iter().all(|s| s.far >= view.close);
        let (mut triangles, mut lines) = (o.triangle, o.line);
        for (g, group) in o.group.iter().enumerate() {
            let (own, rest) = triangles.split_at(group[2] as usize);
            triangles = rest;
            let (edges, rest) = lines.split_at(group[3] as usize);
            lines = rest;
            let none = Spot::default();
            let stroke = Stroke { ends: [[0.; 3]; 2], a: none, b: none, much: 1., colour: o.colour[g], piece: n as i32, group: g as i32, thing: -1, whole: true, doubtful: false };
            sides.clear();
            for (j, t) in own.iter().enumerate() {
                let c = t.map(|i| spots[i as usize]);
                let (mut fan, mut m) = ([c[0], c[1], c[2], none], 3);
                if !whole && c.iter().any(|s| s.far < view.close) {
                    (fan, m) = view.cut(&t.map(|i| o.corners[i as usize]), &c.map(|s| s.far))?;
                }
                for i in 1..m.saturating_sub(1) {
                    let (mut a, mut b, mut c) = (fan[0], fan[i], fan[i + 1]);
                    if a.y > b.y {
                        (a, b) = (b, a);
                    }
                    if b.y > c.y {
                        (b, c) = (c, b);
                        if a.y > b.y {
                            (a, b) = (b, a);
                        }
                    }
                    if c.y < 0. || a.y > h_ as f64 {
                        continue;
                    }
                    if picture
                        && group[1] & 1 != 0
                        && let Some((a, b, much)) = thin(a, b, c)
                    {
                        sides.extend([side(t[0], t[1]), side(t[1], t[2]), side(t[2], t[0])]);
                        strokes.push(Stroke { a, b, much, thing, ..stroke });
                        continue;
                    }
                    let f = i32::try_from(faces.len()).ok()?;
                    if let Some(steep) = put(a, b, c, w_, h_, &mut layers[group[0] as usize], f)? {
                        faces.push(Face { piece: n as i32, group: g as i32, triangle: j as i32, thing, steep });
                    }
                }
            }
            if !picture {
                continue;
            }
            twice_there(&mut sides);
            for l in edges {
                if sides.binary_search(&side(l[0], l[1])).is_ok() {
                    continue; // the edge of a wire, drawn already
                }
                let [a, b] = l.map(|i| spots[i as usize]);
                strokes.push(Stroke { ends: l.map(|i| o.corners[i as usize]), a, b, whole, doubtful: group[1] & 2 != 0, ..stroke });
            }
        }
    }

    if let Some(grid) = grid {
        // each pixel of the photo takes what is there in the picture of the perfect lens
        let mut from = Vec::with_capacity(shown);
        for row in grid.chunks_exact(2 * (wide / 16 + 1)) {
            for g in row.windows(4).step_by(2) {
                let (x, y) = ((g[0] - view.left) * view.k, (g[1] - view.top) * view.k);
                let (along, down) = ((g[2] - g[0]) * view.k / 16., (g[3] - g[1]) * view.k / 16.);
                if ![x, y, along, down].iter().all(|v| v.is_finite()) {
                    return None;
                }
                from.extend((0..16).map(|n| within(y + down * n as f64, h_ - 1) * w_ + within(x + along * n as f64, w_ - 1)));
            }
        }
        for l in &mut layers {
            *l = Layer { far: from.iter().map(|&i| l.far[i]).collect(), whose: from.iter().map(|&i| l.whose[i]).collect() };
        }
    }
    let [plain, veils @ ..] = &mut layers;
    count.much.fill(-1.);
    for &f in &plain.whose {
        count.add(faces[f as usize].thing, 1.);
    }
    for l in veils {
        for ((f, &z), &before) in l.whose.iter_mut().zip(&l.far).zip(&plain.far) {
            if *f != 0 && z <= before {
                *f = 0; // what a plain face hides
            }
            count.add(faces[*f as usize].thing, 1.);
        }
    }
    let Some(out) = out else { return Some(()) };
    let veiled = line(view, &mut strokes, grid.is_some(), sizes, &mut layers[0], &mut faces, out.veil, count)?;
    let (mut number, mut seen) = (vec![0; faces.len()], 1); // only the faces that are left to see are told, numbered as they come
    out.shows[..3].fill(-1);
    for (n, l) in layers.iter().enumerate() {
        out.far[n * shown..(n + 1) * shown].copy_from_slice(&l.far);
        for (&f, to) in l.whose.iter().zip(&mut out.whose[n * shown..]) {
            let f = f as usize;
            if f != 0 && number[f] == 0 {
                out.shows[3 * seen..3 * seen + 3].copy_from_slice(&[faces[f].piece, faces[f].group, faces[f].triangle]);
                number[f] = seen as i32;
                seen += 1;
            }
            *to = number[f];
        }
    }
    out.more.copy_from_slice(&[seen as i64, i64::from(veiled)]);
    Some(())
}
