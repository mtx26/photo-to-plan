//! Sums that must come out as those of Python, to the last bit.
use std::hint::black_box;
use std::sync::atomic::{AtomicBool, Ordering::Relaxed};

/// The power of two `n`, from -1074 to 1023.
pub fn two(n: i32) -> f64 {
    if n >= -1022 { f64::from_bits(((n + 1023) as u64) << 52) } else { f64::from_bits(1 << (n + 1074)) }
}

/// `math.hypot` of Python, which is not that of the C library: the last bit differs now and then. After vector_norm in
/// Modules/mathmodule.c of CPython (3.11 and later), for finite numbers.
pub fn hypot(x: f64, y: f64) -> f64 {
    norm([x, y])
}

/// The same for as many numbers as there are: `math.hypot` and, of differences, `math.dist`.
pub fn norm<const N: usize>(v: [f64; N]) -> f64 {
    let v = v.map(f64::abs);
    let most = v.iter().fold(0., |a, &b| if b > a { b } else { a });
    if most == 0. || most.is_infinite() {
        return most;
    }
    let exponent = |v: f64| ((v.to_bits() >> 52) & 0x7ff) as i32 - 1022; // as frexp tells it
    let e = if most >= f64::MIN_POSITIVE { exponent(most) } else { exponent(most * two(54)) - 54 };
    if e < -1023 {
        return f64::MIN_POSITIVE * norm(v.map(|v| v / f64::MIN_POSITIVE));
    }
    let scale = two(-e);
    let (mut sum, mut one, mut other) = (1., 0., 0.);
    let mut add = |hi: f64, lo: f64| {
        let t = sum + hi;
        other += (sum - t) + hi;
        sum = t;
        one += lo;
        sum - 1. + (one + other)
    };
    for v in v {
        let t = v * scale;
        let hi = t * t;
        add(hi, t.mul_add(t, -hi));
    }
    let mut h = add(0., 0.).sqrt();
    let hi = -h * h;
    h += add(hi, (-h).mul_add(h, -hi)) / (2. * h);
    h / scale
}

// Through `black_box`, so that it is the C library that works these out, as for Python: the compiler would put `x * x` for a power and do a
// sine and a cosine in one go, whose last bit may differ.
pub fn cos(x: f64) -> f64 {
    black_box(x).cos()
}
pub fn sin(x: f64) -> f64 {
    black_box(x).sin()
}
pub fn acos(x: f64) -> f64 {
    black_box(x).acos()
}
pub fn square(x: f64) -> f64 {
    x.powf(black_box(2.))
}

/// The smaller, the first when they are equal, as `min` of Python; `most` is its `max`.
pub fn least(a: f64, b: f64) -> f64 {
    if b < a { b } else { a }
}
pub fn most(a: f64, b: f64) -> f64 {
    if b > a { b } else { a }
}

static MAKES_UP: AtomicBool = AtomicBool::new(true);

/// `sum` of Python 3.12 and later makes up for what each sum of two numbers loses; before, it does not.
pub fn make_up(yes: bool) {
    MAKES_UP.store(yes, Relaxed);
}
pub fn makes_up() -> bool {
    MAKES_UP.load(Relaxed)
}

/// What adding `x` to `all` loses.
pub fn lost(all: f64, x: f64, t: f64) -> f64 {
    if all.abs() >= x.abs() { (all - t) + x } else { (x - t) + all }
}
/// A sum with what it lost.
pub fn whole(all: f64, lost: f64) -> f64 {
    if lost != 0. && lost.is_finite() { all + lost } else { all }
}

/// `sum` of Python.
pub fn sum(v: impl IntoIterator<Item = f64>) -> f64 {
    let (mut all, mut gone, makes_up) = (0., 0., makes_up());
    for x in v {
        let t: f64 = all + x;
        if makes_up {
            gone += lost(all, x, t);
        }
        all = t;
    }
    whole(all, gone)
}

pub fn finite(v: &[f64]) -> bool {
    v.iter().all(|v| v.is_finite())
}

/// `round(v, digits)` of Python, for 1 to 6 digits: the number written with so many that is nearest to the exact value of `v`.
pub fn round(v: f64, digits: i32) -> f64 {
    let ten = [1., 1e1, 1e2, 1e3, 1e4, 1e5, 1e6][digits as usize];
    let (at, near) = (v * ten, (v * ten).round_ties_even());
    // the product is off by less than its last bit: only right in the middle of two is the exact value to be looked at
    if at.abs() < 1e9 && ((at - near).abs() - 0.5).abs() > 1e-6 { near / ten } else { format!("{v:.*}", digits as usize).parse().unwrap_or(v) }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sums_and_rounds_are_those_of_python() {
        assert_eq!(sum([0.1; 10]), 1.0); // one by one they give 0.9999999999999999
        assert_eq!([round(2.675, 2), round(0.0005, 3), round(1.0005, 3), round(-0.0015, 3)], [2.67, 0.001, 1.0, -0.002]);
    }
}
