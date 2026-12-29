//! What `quick.c` does, under the same names, so that quick.py calls either: the tests of one are those of the other.
//! A negative answer, also when something went wrong here: Python then draws.
// `!(a < b)` is not `a >= b` for what is not a number, and the sums are those of Python, written as they are there
#![allow(clippy::neg_cmp_op_on_partial_ord, clippy::needless_range_loop, clippy::manual_range_contains, clippy::missing_safety_doc)]
mod colour;
mod draw;
pub mod maths;
pub mod paint;

use std::panic::{AssertUnwindSafe, catch_unwind};
use std::slice::{from_raw_parts, from_raw_parts_mut};

const VERSION: i32 = 3; // of what is passed: the same as in quick.py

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
    catch_unwind(AssertUnwindSafe(work)).ok().flatten().unwrap_or(-1)
}

#[unsafe(no_mangle)]
pub extern "C" fn quick_version() -> i32 {
    VERSION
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
/// Called by `draw` of quick.py, which makes arrays of these sizes: see `quick_draw` in quick.c.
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
/// Called by `coloured` of quick.py, which makes arrays of these sizes: see `quick_coloured` in quick.c.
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
