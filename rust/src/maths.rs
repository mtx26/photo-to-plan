//! Sums that must come out as those of Python, to the last bit.
use std::hint::black_box;

/// The power of two `n`, from -1074 to 1023.
pub fn two(n: i32) -> f64 {
    if n >= -1022 { f64::from_bits(((n + 1023) as u64) << 52) } else { f64::from_bits(1 << (n + 1074)) }
}

/// `math.hypot` of Python, which is not that of the C library: the last bit differs now and then. After vector_norm in
/// Modules/mathmodule.c of CPython (3.11 and later), for two finite numbers.
pub fn hypot(x: f64, y: f64) -> f64 {
    let (x, y) = (x.abs(), y.abs());
    let most = if x > y { x } else { y };
    if most == 0. || most.is_infinite() {
        return most;
    }
    let exponent = |v: f64| ((v.to_bits() >> 52) & 0x7ff) as i32 - 1022; // as frexp tells it
    let e = if most >= f64::MIN_POSITIVE { exponent(most) } else { exponent(most * two(54)) - 54 };
    if e < -1023 {
        return f64::MIN_POSITIVE * hypot(x / f64::MIN_POSITIVE, y / f64::MIN_POSITIVE);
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
    for v in [x, y] {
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
