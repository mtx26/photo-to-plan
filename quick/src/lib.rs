//! What quick.py calls: the pictures of `beside`, the heavy sums of an adjustment, what a thing is drawn with, and where it stands. It is the Python
//! of photo_to_plan, sum for sum and in the same order, so that a plan and a picture are the same to the last bit: change both together
//! (tests/test_quick.py works out both).
//!
//! A negative answer, for what does not hold together, for a number that is not finite, or when something went wrong here: Python then does it.
// `!(a < b)` is not `a >= b` for what is not a number, and the sums and the numbers are those of Python, written as they are there
#![allow(clippy::neg_cmp_op_on_partial_ord, clippy::needless_range_loop, clippy::manual_range_contains, clippy::missing_safety_doc, clippy::approx_constant)]
mod clicks;
mod colour;
mod draw;
mod maths;
mod net;
mod paint;
mod shape;

use maths::finite;
use net::No;
use std::panic::{AssertUnwindSafe, catch_unwind};
use std::slice::{from_raw_parts, from_raw_parts_mut};

const VERSION: i32 = 8; // of what is passed: the same as in quick.py
const FAILED: i32 = -1;
const LOOSE: i32 = 1; // what is told does not hold the photos: Python then says so

/// `n` things from there; none for an empty array of Python, which has no address.
///
/// # Safety
/// `at` holds that many, that nothing changes meanwhile.
unsafe fn many<'a, T>(at: *const T, n: usize) -> &'a [T] {
    if at.is_null() || n == 0 { &[] } else { unsafe { from_raw_parts(at, n) } }
}
/// # Safety
/// As `many`, and nothing else reads them meanwhile.
unsafe fn many_mut<'a, T>(at: *mut T, n: usize) -> &'a mut [T] {
    if at.is_null() || n == 0 { &mut [] } else { unsafe { from_raw_parts_mut(at, n) } }
}

fn told(work: impl FnOnce() -> Option<i64>) -> i64 {
    catch_unwind(AssertUnwindSafe(work)).ok().flatten().unwrap_or(FAILED.into())
}
/// 0 when it is done.
fn done(work: impl FnOnce() -> Option<()>) -> i32 {
    tried(|| work().ok_or(No::Wrong))
}
fn tried(work: impl FnOnce() -> Result<(), No>) -> i32 {
    match catch_unwind(AssertUnwindSafe(work)) {
        Ok(Ok(())) => 0,
        Ok(Err(No::Loose)) => LOOSE,
        _ => FAILED,
    }
}

#[unsafe(no_mangle)]
pub extern "C" fn quick_version() -> i32 {
    std::panic::set_hook(Box::new(|_| ())); // it is Python that says what is wrong
    VERSION
}

/// Whether `sum` of this Python makes up for what it loses.
#[unsafe(no_mangle)]
pub extern "C" fn quick_sums(makes_up: i32) {
    maths::make_up(makes_up != 0);
}

#[unsafe(no_mangle)]
pub extern "C" fn quick_hypot(x: f64, y: f64) -> f64 {
    maths::hypot(x, y)
}

/// # Safety
/// Called by `cover` of quick.py: arrays of 4 and 3 numbers for each pixel.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn quick_cover(veil: *const f64, out: *mut u8, n: i64) {
    let n = n as usize;
    let (veil, out) = unsafe { (many(veil, 4 * n), many_mut(out, 3 * n)) };
    draw::cover(veil, out);
}

/// How many things there are, or a negative number.
///
/// # Safety
/// Called by `draw` of quick.py, which makes arrays of these sizes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn quick_draw(
    view: *const draw::View, w_: i32, h_: i32, w: i32, h: i32, pieces: i64, data: *const *const u8, size: *const i64, thing: *const i32, things: i32,
    grid: *const f64, count: *mut f64, order: *mut i32, far: *mut f64, whose: *mut i32, shows: *mut i32, veil: *mut f64, more: *mut i64,
) -> i64 {
    told(|| {
        let [w_, h_, w, h, things] = [w_, h_, w, h, things].map(|n| n.max(0) as usize);
        let (n, pieces) = (w * h, pieces.max(0) as usize);
        // SAFETY: the sizes of the arrays quick.py makes
        unsafe {
            let data = many(data, pieces).iter().zip(many(size, pieces)).map(|(&at, &n)| many(at, n.max(0) as usize)).collect::<Vec<_>>();
            let mut count = draw::Count { much: many_mut(count, things), order: many_mut(order, things), told: 0 };
            let out = (!far.is_null()).then(|| draw::Out { far: many_mut(far, 3 * n), whose: many_mut(whose, 3 * n), shows: many_mut(shows, 9 * n + 3), veil: many_mut(veil, 4 * n), more: many_mut(more, 2) });
            let grid = (!grid.is_null()).then(|| many(grid, 2 * h * (w / 16 + 1)));
            draw::draw(&*view, draw::Sizes { raw: (w_, h_), photo: (w, h) }, &data, many(thing, pieces), grid, &mut count, out)?;
            Some(count.told as i64)
        }
    })
}

/// How many pixels, or a negative number.
///
/// # Safety
/// Called by `coloured` of quick.py, which makes arrays of these sizes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn quick_coloured(
    eye: *const colour::Sight, w: i32, h: i32, ways: *const f64, far: *const f64, whose: *const i32, faces: i32, made_of: *const i32, numbers: *const f64,
    materials: i32, from: *const i64, looks: *const f64, out: *mut u8,
) -> i64 {
    told(|| {
        if w < 16 || h < 1 || w % 16 != 0 || w > 1 << 15 || h > 1 << 15 || faces < 1 || materials < 0 {
            return None;
        }
        let [w, h, faces, materials] = [w, h, faces, materials].map(|n| n as usize);
        // SAFETY: the sizes of the arrays quick.py makes
        unsafe {
            let from = many(from, materials + 1);
            let looks = many(looks, from[materials].max(0) as usize);
            let told = colour::Told { wide: w, ways: many(ways.cast(), h * (w / 16 + 1)), far: many(far, 3 * w * h), whose: many(whose, 3 * w * h), made_of: many(made_of.cast(), faces), numbers: many(numbers.cast(), faces), from, looks };
            colour::coloured(&*eye, &told, many_mut(out, 3 * w * h))?;
        }
        Some((w * h) as i64)
    })
}

/// Rows of {column: number}, as `_cells` of quick.py makes them.
///
/// # Safety
/// `starts` holds `rows + 1` numbers, `cols` and `vals` hold `cells`.
unsafe fn rows_of<'a>(rows: i64, starts: *const i64, cols: *const i32, vals: *const f64, cells: i64) -> Option<net::Rows<'a>> {
    let (rows, cells) = (usize::try_from(rows).ok()?, usize::try_from(cells).ok()?);
    let rows = unsafe { net::Rows { starts: many(starts, rows + 1), cols: many(cols, cells), vals: many(vals, cells) } };
    rows.right(cells).then_some(rows)
}

/// `Net._table` of the clicks, then of the `rows` of what else is known, in `a` (n x n) and `g` (n), both full of zeros. `ints` and `nums`: the
/// photos, as `Net._told` makes them. Without `a`, `Net.cost`, in `g`.
///
/// # Safety
/// Called by `table` and `cost` of quick.py, which make arrays of these sizes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn quick_table(
    n: i64, x: *const f64, ints: *const i32, many_ints: i64, nums: *const f64, many_nums: i64, rows: i64, gaps: *const f64, plain: *const u8, starts: *const i64, cols: *const i32, vals: *const f64, cells: i64,
    cut: f64, wrong: f64, rank: *const i32, a: *mut f64, g: *mut f64,
) -> i32 {
    done(|| {
        let (n, m, pull) = (n as usize, rows as usize, net::Pull { cut, wrong });
        // SAFETY: the sizes of the arrays quick.py makes
        let (mut x, photos, gaps, plain) = unsafe { (many(x, n).to_vec(), clicks::read(many(ints, many_ints as usize), many(nums, many_nums as usize), n)?, many(gaps, m), many(plain, m)) };
        let clicks = clicks::clicks(&photos, &mut x, !a.is_null())?;
        if a.is_null() {
            let all = clicks.gaps.iter().zip(&clicks.plain).chain(gaps.iter().zip(plain));
            let cost = maths::sum(all.map(|(&e, &plain)| pull.loss(e, plain != 0)));
            unsafe { *g = cost };
            return cost.is_finite().then_some(());
        }
        // SAFETY: as above
        let (rank, a, g, known) = unsafe { (many(rank, n), many_mut(a, n * n), many_mut(g, n), rows_of(rows, starts, cols, vals, cells)?) };
        net::table(&net::Rows { starts: &clicks.starts, cols: &clicks.cols, vals: &clicks.vals }, &clicks.gaps, &clicks.plain, &pull, rank, a, g);
        net::table(&known, gaps, plain, &pull, rank, a, g);
        finite(g).then_some(())
    })
}

/// A step of `Net.run`: its table, `damp` more on its diagonal, solved for `y`, which comes as the right side.
///
/// # Safety
/// As `quick_table`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn quick_step(n: i64, a: *const f64, steps: *const i32, many_steps: i64, damp: f64, y: *mut f64) -> i32 {
    tried(|| {
        let n = n as usize;
        // SAFETY: the sizes of the arrays quick.py makes
        let (a, steps, y) = unsafe { (many(a, n * n), many(steps, many_steps as usize), many_mut(y, n)) };
        let mut a = a.to_vec();
        for i in 0..n {
            a[i * n + i] = a[i * n + i] * (1. + damp) + 1e-9;
        }
        net::factor(&mut a, n, steps)?.solve(y);
        if finite(y) { Ok(()) } else { Err(No::Wrong) }
    })
}

/// `Net.spread` of this table, which becomes it.
///
/// # Safety
/// As `quick_table`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn quick_spread(n: i64, a: *mut f64, steps: *const i32, many_steps: i64, rank: *const i32) -> i32 {
    tried(|| {
        let n = n as usize;
        // SAFETY: the sizes of the arrays quick.py makes
        let (a, steps, rank) = unsafe { (many_mut(a, n * n), many(steps, many_steps as usize), many(rank, n)) };
        let z = net::factor(a, n, steps)?.inverse();
        for (row, &i) in a.chunks_exact_mut(n).zip(rank) {
            for (v, &j) in row.iter_mut().zip(rank) {
                *v = z[i as usize * n + j as usize];
            }
        }
        if finite(a) { Ok(()) } else { Err(No::Wrong) }
    })
}

/// `left_out`: how far each of the `n` unknowns moves without these rows, in `moved`, and the gaps of the rows, in `own`. `c`: the covariance.
///
/// # Safety
/// As `quick_table`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn quick_left_out(
    n: i64, c: *const f64, rows: i64, gaps: *const f64, weights: *const f64, starts: *const i64, cols: *const i32, vals: *const f64, cells: i64, moved: *mut f64, own: *mut f64,
) -> i32 {
    tried(|| {
        let (n, m) = (n as usize, rows as usize);
        // SAFETY: the sizes of the arrays quick.py makes
        let (known, gaps, weights, c, moved, own) = unsafe { (rows_of(rows, starts, cols, vals, cells).ok_or(No::Wrong)?, many(gaps, m), many(weights, m), many(c, n * n), many_mut(moved, n), many_mut(own, m)) };
        let (far, left) = net::left_out(&known, gaps, weights, c, n)?;
        if m == 0 || !finite(&far) || !finite(&left) {
            return Err(No::Wrong);
        }
        moved.copy_from_slice(&far);
        own.copy_from_slice(&left);
        Ok(())
    })
}

/// The corners of each face, from how many each has and all of them one after the other.
///
/// # Safety
/// `sizes` holds `faces` numbers, `places` three times `all`.
unsafe fn faces_of<'a>(faces: i64, sizes: *const i32, all: i64, places: *const f64) -> Option<Vec<&'a [paint::Place]>> {
    let (sizes, places) = unsafe { (many(sizes, faces as usize), many(places, 3 * all as usize)) };
    let mut rest = places.as_chunks().0;
    let cut = |&n: &i32| {
        let (face, more) = rest.split_at_checked(usize::try_from(n).ok().filter(|&n| n >= 3)?)?;
        rest = more;
        Some(face)
    };
    let out = sizes.iter().map(cut).collect::<Option<Vec<_>>>()?;
    (!out.is_empty() && rest.is_empty() && all <= i32::MAX.into() && finite(places)).then_some(out)
}

/// The triangles of all the faces, by the numbers of their corners (three times `all - 2 * faces`; none asked for without `triangles`), and the
/// lines to draw, by their two ends in `lines` (room for `all`): how many. `curve`: whether each face is of something round.
///
/// # Safety
/// Called by `faces` of quick.py, which makes arrays of these sizes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn quick_faces(faces: i64, sizes: *const i32, curve: *const u8, all: i64, places: *const f64, triangles: *mut i32, lines: *mut i32) -> i64 {
    told(|| {
        // SAFETY: as said above
        let (rings, curve, lines) = unsafe { (faces_of(faces, sizes, all, places)?, many(curve, faces as usize), many_mut(lines.cast::<[i32; 2]>(), all as usize)) };
        if !triangles.is_null() {
            // SAFETY: as said above
            let mut out = unsafe { many_mut(triangles.cast::<[i32; 3]>(), all as usize - 2 * rings.len()) }.iter_mut();
            let mut start = 0;
            for ring in &rings {
                for t in paint::triangles(ring) {
                    *out.next()? = t.map(|i| (start + i) as i32);
                }
                start += ring.len();
            }
        }
        let edges = paint::edges(&curve.iter().map(|&c| c != 0).zip(rings).collect::<Vec<_>>());
        for (to, l) in lines.iter_mut().zip(&edges) {
            *to = l.map(|i| i as i32);
        }
        Some(edges.len() as i64)
    })
}

/// `_softened`: which way each corner looks, in `out`.
///
/// # Safety
/// Called by `soft` of quick.py, which makes arrays of these sizes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn quick_soft(faces: i64, sizes: *const i32, all: i64, places: *const f64, sharp: f64, out: *mut f64) -> i32 {
    done(|| {
        // SAFETY: as said above
        let (rings, out) = unsafe { (faces_of(faces, sizes, all, places)?, many_mut(out, 3 * all as usize)) };
        out.copy_from_slice(paint::soft(&rings, sharp).as_flattened());
        finite(out).then_some(())
    })
}

/// The heart of an outline: how deep, then where.
///
/// # Safety
/// `ring` holds `n` places of 2 numbers, `out` 3 numbers.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn quick_core(n: i64, ring: *const f64, precision: f64, out: *mut f64) -> i32 {
    done(|| {
        // SAFETY: as said above
        let (ring, out) = unsafe { (many(ring, 2 * n as usize), many_mut(out, 3)) };
        if ring.is_empty() || !finite(ring) {
            return None;
        }
        out.copy_from_slice(&shape::core(ring.as_chunks().0, precision)?);
        Some(())
    })
}

/// # Safety
/// `points`: `n` places of 3 numbers; `walls`: `m` of 4; `out`: one number.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn quick_level(x: f64, y: f64, n: i64, points: *const f64, m: i64, walls: *const f64, near: i32, but: i64, out: *mut f64) -> i32 {
    done(|| {
        // SAFETY: as said above
        let (points, walls) = unsafe { (many(points, 3 * n as usize), many(walls.cast(), m as usize)) };
        if !(1..=shape::NEAR as i32).contains(&near) || !finite(&[x, y]) || !finite(points) {
            return None;
        }
        let level = shape::level(x, y, points.as_chunks().0, walls, near as usize, but as usize);
        unsafe { *out = level };
        level.is_finite().then_some(())
    })
}

/// # Safety
/// As `quick_level`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn quick_closest(x: f64, y: f64, n: i64, points: *const f64, m: i64, walls: *const f64, but: i64, out: *mut f64) -> i32 {
    done(|| {
        // SAFETY: as said above
        let (points, walls) = unsafe { (many(points, 3 * n as usize), many(walls.cast(), m as usize)) };
        if !finite(&[x, y]) || !finite(points) {
            return None;
        }
        unsafe { *out = shape::closest(x, y, points.as_chunks().0, walls, but as usize) };
        Some(())
    })
}

/// # Safety
/// `s`: 14 numbers; `ring`: `n` places of 2 numbers; `places`: `m` of 3.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn quick_stand(s: *const shape::Stand, n: i64, ring: *const f64, m: i64, places: *mut f64) -> i32 {
    done(|| {
        // SAFETY: as said above
        let (told, s, ring, places) = unsafe { (many(s.cast::<f64>(), shape::A_STAND), &*s, many(ring, 2 * n as usize), many_mut(places, 3 * m as usize)) };
        if !finite(told) || !finite(ring) || !finite(places) {
            return None;
        }
        shape::stand(s, ring.as_chunks().0, places.as_chunks_mut().0)
    })
}

/// What stands in the way of a sight, from `at` metres on: see `shape::hides`.
///
/// # Safety
/// `tall` and `hung`, which may be none, hold a number for each cell of the ground that `s` tells the size of; `out`: 6 numbers.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn quick_hides(s: *const shape::Sight, tall: *const f32, hung: *const u8, at: f64, was: f64, out: *mut f64) -> i32 {
    // SAFETY: as said above
    let (s, out) = unsafe { (&*s, many_mut(out, 6)) };
    let cells = (s.wide * s.high) as usize;
    let (r, told) = unsafe { shape::hides(s, many(tall, cells), many(hung, cells), at, was) };
    out.copy_from_slice(&told);
    r
}
