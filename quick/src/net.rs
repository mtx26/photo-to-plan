//! The adjustment of the photos: the table of net.py, its factors, what they give, and what becomes of it all when rows are left out
//! (`_table`, `_factor`, `_solve`, `_inverse`, `left_out`), sum for sum and in the same order.
use crate::maths::{lost, makes_up, sum, whole};

/// Why there is no answer: these do not hold together, or what is told does not hold the photos, which Python says as well.
#[derive(Debug, PartialEq)]
pub enum No {
    Wrong,
    Loose,
}

const LEFT: f64 = 1e-4; // of its weight is left to a thing left out, as in net.py

/// Rows of numbers that each fill a few columns: those of row `i` are from `starts[i]` to `starts[i + 1]`.
pub struct Rows<'a> {
    pub starts: &'a [i64],
    pub cols: &'a [i32],
    pub vals: &'a [f64],
}

impl Rows<'_> {
    pub fn right(&self, cells: usize) -> bool {
        self.starts.first() == Some(&0) && self.starts.last() == Some(&(cells as i64)) && self.starts.is_sorted()
    }
    fn cells(&self, i: usize) -> impl Iterator<Item = (usize, f64)> + '_ {
        let at = self.starts[i] as usize..self.starts[i + 1] as usize;
        self.cols[at.clone()].iter().zip(&self.vals[at]).map(|(&c, &v)| (c as usize, v))
    }
    fn len(&self) -> usize {
        self.starts.len() - 1
    }
}

/// How much of its pull a gap keeps (`weight`). `plain`: of what cannot be a mistake.
pub struct Pull {
    pub cut: f64,
    pub wrong: f64,
}

impl Pull {
    fn of(&self, e: f64, plain: bool) -> f64 {
        let e = e.abs();
        if e < self.cut { 1. } else { self.cut / e * if e < self.wrong || plain { 1. } else { self.wrong / e } }
    }

    /// What that gap costs.
    pub fn loss(&self, e: f64, plain: bool) -> f64 {
        let e = e.abs();
        if e < self.cut {
            return e * e;
        }
        let far = if e < self.wrong || plain { e } else { self.wrong * (1. + (e / self.wrong).ln()) };
        2. * self.cut * far - self.cut * self.cut
    }
}

/// The normal equations: the table right of its diagonal in `a`, its right side in `g`, both full of zeros. `rank`: the row of each unknown.
pub fn table(rows: &Rows, gaps: &[f64], plain: &[u8], pull: &Pull, rank: &[i32], a: &mut [f64], g: &mut [f64]) {
    let (n, mut cells) = (g.len(), Vec::new());
    for (i, &e) in gaps.iter().enumerate() {
        let w = pull.of(e, plain[i] != 0);
        cells.clear();
        cells.extend(rows.cells(i).map(|(c, v)| (rank[c] as usize, v)));
        cells.sort_by_key(|c| c.0);
        for (m, &(i, v)) in cells.iter().enumerate() {
            let (row, v) = (&mut a[i * n..(i + 1) * n], w * v);
            g[i] -= v * e;
            for &(j, b) in &cells[m..] {
                row[j] += v * b;
            }
        }
    }
}

/// `L D Lt`: for each row its `D`, then where it is filled and with what.
pub struct Factor(Vec<(f64, Vec<usize>, Vec<f64>)>);

/// Uses the table up. `steps`: as `_steps` gives them, each as its first row, its last + 1, how many columns are filled after them, and which.
pub fn factor(rows: &mut [f64], n: usize, mut steps: &[i32]) -> Result<Factor, No> {
    let mut out = Vec::with_capacity(n);
    while let [i, end, many, rest @ ..] = steps {
        let (i, end) = (*i as usize, *end as usize);
        if i != out.len() || end <= i || end - i > 4 || end > n {
            return Err(No::Wrong);
        }
        let (cols, rest) = rest.split_at(*many as usize);
        steps = rest;
        let cols: Vec<usize> = cols.iter().map(|&j| j as usize).collect();
        if !cols.iter().all(|j| (end..n).contains(j)) {
            return Err(No::Wrong);
        }
        let (mut v, mut l) = ([const { Vec::new() }; 4], [const { Vec::new() }; 4]);
        for p in 0..end - i {
            v[p] = cols.iter().map(|&j| rows[(i + p) * n + j]).collect();
        }
        for p in 0..end - i {
            let at = |q: usize, k: usize| (i + q) * n + k;
            let d = rows[at(p, i + p)];
            if d <= 0. {
                return Err(No::Loose);
            }
            let mut near: Vec<f64> = (i + p + 1..end).map(|k| rows[at(p, k)] / d).collect();
            for (q, &f) in (p + 1..).zip(&near) {
                for k in i + q..end {
                    rows[at(q, k)] -= f * rows[at(p, k)];
                }
                let (before, after) = v.split_at_mut(q);
                for (a, b) in after[0].iter_mut().zip(&before[p]) {
                    *a -= f * b;
                }
            }
            l[p] = v[p].iter().map(|v| v / d).collect::<Vec<f64>>();
            near.extend(&l[p]);
            out.push((d, (i + p + 1..end).chain(cols.iter().copied()).collect(), near));
        }
        for p in end - i..4 {
            (v[p], l[p]) = (vec![0.; cols.len()], vec![0.; cols.len()]);
        }
        let [a, b, c, d] = &v;
        for (q, &j) in cols.iter().enumerate() {
            let (below, [e, f, g, h]) = (&mut rows[j * n..(j + 1) * n], std::array::from_fn(|p| l[p][q]));
            for ((((&k, a), b), c), d) in cols[q..].iter().zip(&a[q..]).zip(&b[q..]).zip(&c[q..]).zip(&d[q..]) {
                below[k] -= e * a + f * b + g * c + h * d;
            }
        }
    }
    if out.len() == n && steps.is_empty() { Ok(Factor(out)) } else { Err(No::Wrong) }
}

impl Factor {
    pub fn solve(&self, y: &mut [f64]) {
        for (i, (_, cols, l)) in self.0.iter().enumerate() {
            let t = y[i];
            if t != 0. {
                for (&j, f) in cols.iter().zip(l) {
                    y[j] -= f * t;
                }
            }
        }
        for (v, (d, ..)) in y.iter_mut().zip(&self.0) {
            *v /= d;
        }
        for (i, (_, cols, l)) in self.0.iter().enumerate().rev() {
            y[i] -= sum(cols.iter().zip(l).map(|(&j, f)| f * y[j]));
        }
    }

    /// The whole inverse, from its last row up: each row comes from those below it.
    pub fn inverse(&self) -> Vec<f64> {
        let n = self.0.len();
        let mut z = vec![0.; n * n];
        for (i, (d, cols, l)) in self.0.iter().enumerate().rev() {
            let (above, below) = z.split_at_mut((i + 1) * n);
            let right = &mut above[i * n + i + 1..];
            for (&k, f) in cols.iter().zip(l) {
                for (v, z) in right.iter_mut().zip(&below[(k - i - 1) * n + i + 1..]) {
                    *v -= f * z;
                }
            }
            let own = 1. / d - sum(cols.iter().zip(l).map(|(&k, f)| f * right[k - i - 1]));
            for (row, &v) in below.chunks_exact_mut(n).zip(&*right) {
                row[i] = v;
            }
            z[i * n + i] = own;
        }
        z
    }
}

/// Sums of Python made side by side, one for each column.
struct Sums {
    all: Vec<f64>,
    lost: Vec<f64>,
}

impl Sums {
    fn new(n: usize) -> Self {
        Self { all: vec![0.; n], lost: vec![0.; n] }
    }
    fn add(&mut self, row: &[f64], v: f64) {
        let makes_up = makes_up();
        for ((all, gone), x) in self.all.iter_mut().zip(&mut self.lost).zip(row) {
            let x = v * x;
            let t = *all + x;
            if makes_up {
                *gone += lost(*all, x, t);
            }
            *all = t;
        }
    }
    fn told(self) -> Vec<f64> {
        self.all.into_iter().zip(self.lost).map(|(a, l)| whole(a, l)).collect()
    }
}

/// `_solve` of photos.py. Each row ends with its right side.
fn solved(mut m: Vec<Vec<f64>>) -> Result<Vec<f64>, No> {
    let n = m.len();
    for i in 0..n {
        let p = (i + 1..n).fold(i, |p, r| if m[r][i].abs() > m[p][i].abs() { r } else { p });
        m.swap(i, p);
        if m[i][i] == 0. {
            return Err(No::Loose);
        }
        let own = std::mem::take(&mut m[i]);
        for (r, row) in m.iter_mut().enumerate() {
            if r == i {
                continue;
            }
            let f = row[i] / own[i];
            if f != 0. {
                for (a, c) in row.iter_mut().zip(&own) {
                    *a -= f * c;
                }
            }
        }
        m[i] = own;
    }
    Ok(m.iter().enumerate().map(|(i, row)| row[n] / row[i]).collect())
}

/// How far each unknown moves when these rows are left out, and the gap each row then has. `c`: the covariance.
pub fn left_out(rows: &Rows, gaps: &[f64], weights: &[f64], c: &[f64], n: usize) -> Result<(Vec<f64>, Vec<f64>), No> {
    let cj: Vec<Vec<f64>> = (0..rows.len())
        .map(|i| {
            let mut s = Sums::new(n);
            rows.cells(i).for_each(|(k, v)| s.add(&c[k * n..(k + 1) * n], v));
            s.told()
        })
        .collect();
    let row = |i: usize| {
        let own = |j: usize| if i == j { (1. + LEFT) / weights[i] } else { 0. };
        (0..rows.len()).map(|j| own(j) - sum(rows.cells(i).map(|(k, v)| v * cj[j][k]))).chain([gaps[i]]).collect()
    };
    let y = solved((0..rows.len()).map(row).collect())?;
    let mut s = Sums::new(n);
    cj.iter().zip(&y).for_each(|(q, &v)| s.add(q, v));
    Ok((s.told(), y.iter().zip(weights).map(|(y, w)| y / w).collect()))
}
