/* The heavy sums of an adjustment (net.py): what the photos tell at each step (`Net.clicks`, with `Camera` of camera.py and what photos.py
   makes of lines), the table of it all, its factors, and what they give. It is the Python there, sum for sum and in the same order, so that
   a plan is the same to the last bit: change both together (tests/test_quick.py works out both). quick.py calls it; built with quick.c.

   An answer below zero, for want of memory or for what does not hold together, or a number that is not finite: Python then does it. */
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

double quick_hypot(double x, double y); /* of quick.c */

#define RADIANS (3.141592653589793 / 180)
#define LEFT 1e-4      /* as in net.py */
#define UNKNOWNS 10    /* of a photo at most: its place, its lens, its middle */
#define FAILED (-1)
#define LOOSE 1        /* what is told does not hold the photos */

/* as in quick.c: so that it is the C library that works these out, as for Python */
static double (*volatile lib_cos)(double) = cos, (*volatile lib_sin)(double) = sin;
static double (*volatile lib_pow)(double, double) = pow;

static int makes_up = 1;
void quick_sums(int yes) { makes_up = yes; } /* `sum` of Python 3.12 and later makes up for what each sum of two numbers loses */

typedef struct { double all, lost; } sum;

static void add(sum *s, double x) {
    double t = s->all + x;
    if (makes_up) s->lost += fabs(s->all) >= fabs(x) ? (s->all - t) + x : (x - t) + s->all;
    s->all = t;
}
static double total(sum s) { return s.lost != 0 && isfinite(s.lost) ? s.all + s.lost : s.all; }

static int finite_all(const double *v, int64_t n) {
    for (int64_t i = 0; i < n; i++) if (!isfinite(v[i])) return 0;
    return 1;
}

/* --- What a photo shows --- */

typedef struct { double u, v; } pair;

typedef struct {
    int above;
    double x, y, W, H;
    double c, s;                                          /* from above: its scale and its turn */
    double up, focal, bend, half2, cu, cv, tube;          /* `half2`: the square of half the width */
    double cos, sin, cb, sb, fwd[3], right[2], down[3];
} eye;

static int bent(double u, double v, double bend, double half2, double tube, pair *out) { /* 0: folded back on itself */
    double k = 1 - bend * (u * u + v * v) / half2, r;
    if (!(.2 < k && k < 2)) return 0;
    u /= k, v /= k;
    if (tube > 0) {
        double a = atan(u / tube);
        u = tube * a, v = v * lib_cos(a);
    } else if (tube != 0 && (r = quick_hypot(u, v)) != 0) {
        k = -tube * atan(r / -tube) / r;
        u = u * k, v = v * k;
    }
    out->u = u, out->v = v;
    return 1;
}

static pair unbent(double u, double v, const eye *e) {
    double tube = e->tube, r;
    if (tube > 0) {
        double a = fmax(-1.5, fmin(1.5, u / tube));
        u = tube * tan(a), v = v / lib_cos(a);
    } else if (tube != 0 && (r = quick_hypot(u, v)) != 0) {
        double k = -tube * tan(fmin(1.5, r / -tube)) / r;
        u = u * k, v = v * k;
    }
    double q = e->bend * (u * u + v * v) / e->half2;
    if (q == 0) return (pair){u, v};
    double k = (sqrt(fmax(0, 1 + 4 * q)) - 1) / (2 * q);
    return (pair){u * k, v * k};
}

static void ahead(const eye *e, const double *p, double *far) {
    double dx = p[0] - e->x, dy = p[1] - e->y, dz = p[2] - e->up;
    far[0] = dx * e->fwd[0] + dy * e->fwd[1] + dz * e->fwd[2];
    far[1] = dx * e->right[0] + dy * e->right[1];
    far[2] = dx * e->down[0] + dy * e->down[1] + dz * e->down[2];
}

static int project(const eye *e, const double *p, pair *out) { /* 0: not seen */
    if (e->above) {
        double x = p[0] - e->x, y = p[1] - e->y, k = lib_pow(e->c, 2) + lib_pow(e->s, 2);
        out->u = e->W / 2 + (e->c * x + e->s * y) / k, out->v = e->H / 2 + (e->c * y - e->s * x) / k;
        return 1;
    }
    double f[3];
    ahead(e, p, f);
    if (f[0] < .05) return 0;
    double u = e->focal * f[1] / f[0], v = e->focal * f[2] / f[0];
    if (!bent(u * e->cos - v * e->sin, u * e->sin + v * e->cos, e->bend, e->half2, e->tube, out)) return 0;
    out->u = e->cu + out->u, out->v = e->cv + out->v;
    return 1;
}

static pair slope(pair e, pair a, double d) { return (pair){(e.u - a.u) / d, (e.v - a.v) / d}; }

static int slopes(const eye *e, const double *at, pair *out) { /* `Camera.slopes`: eight pairs */
    double far[3];
    ahead(e, at, far);
    double f = far[0], r = far[1], w = far[2], F = e->focal, c = e->cos, s = e->sin, bend = e->bend, h2 = e->half2, tube = e->tube;
    double u = F * r / f, v = F * w / f, p = u * c - v * s, q = u * s + v * c;
    double b = bend < 0 ? 1e-6 : -1e-6, h = p > 0 ? -.001 : .001, k = q > 0 ? -.001 : .001;
    pair a, m, by_p, by_q, by_tube = {0, 0};
    if (!bent(p, q, bend, h2, tube, &a) || !bent(p + h, q, bend, h2, tube, &m)) return 0;
    by_p = slope(m, a, h);
    if (!bent(p, q + k, bend, h2, tube, &m)) return 0;
    by_q = slope(m, a, k);
    if (!bent(p, q, bend + b, h2, tube, &m)) return 0;
    out[7] = slope(m, a, b);
    if (tube != 0) {
        if (!bent(p, q, bend, h2, tube * (1 + 1e-6), &m)) return 0;
        by_tube = slope(m, a, 1e-6);
    }
    double way[5][3] = {{-e->fwd[0], -e->right[0], -e->down[0]}, {-e->fwd[1], -e->right[1], -e->down[1]}, {-e->fwd[2], 0, -e->down[2]},
                        {e->cb * r * RADIANS, (e->sb * w - e->cb * f) * RADIANS, -e->sb * r * RADIANS}, {w * RADIANS, 0, -f * RADIANS}};
    for (int n = 0; n < 5; n++) {
        double i = (F * way[n][1] - u * way[n][0]) / f, j = (F * way[n][2] - v * way[n][0]) / f;
        double x = i * c - j * s, y = i * s + j * c;
        out[n] = (pair){x * by_p.u + y * by_q.u, x * by_p.v + y * by_q.v};
    }
    out[5] = (pair){(p * by_q.u - q * by_p.u) * RADIANS, (p * by_q.v - q * by_p.v) * RADIANS};
    out[6] = (pair){(p * by_p.u + q * by_q.u + by_tube.u) / F, (p * by_p.v + q * by_q.v + by_tube.v) / F};
    return 1;
}

static pair unrolled(const eye *e, const double *uv) {
    pair p = unbent(uv[0] - e->cu, uv[1] - e->cv, e);
    return (pair){p.u * e->cos + p.v * e->sin, -p.u * e->sin + p.v * e->cos};
}

static int upright(const eye *e, const double *uv, double x, double y, pair *out) { /* `Camera.upright` */
    pair p = unrolled(e, uv);
    double d[3], right[3] = {e->right[0], e->right[1], 0};
    for (int i = 0; i < 3; i++) d[i] = e->focal * e->fwd[i] + p.u * right[i] + p.v * e->down[i];
    double flat = quick_hypot(d[0], d[1]);
    double at[3] = {x, y, e->up + d[2] / (flat != 0 ? flat : 1e-9) * quick_hypot(x - e->x, y - e->y)};
    return project(e, at, out);
}

static void off_line(const eye *e, const double *L, int64_t n, int up, pair *P, double *out) { /* `_straight` of photos.py, or `_upright` */
    sum mx = {0, 0}, my = {0, 0}, both = {0, 0}, apart = {0, 0};
    for (int64_t i = 0; i < n; i++) P[i] = unrolled(e, L + 2 * i), add(&mx, P[i].u), add(&my, P[i].v);
    double x = total(mx) / n, y = total(my) / n;
    if (up) {
        double pitch = asin(-e->fwd[2]), dx = x * lib_sin(pitch), dy = y * lib_sin(pitch) - e->focal * lib_cos(pitch), long_ = quick_hypot(dx, dy);
        for (int64_t i = 0; i < n; i++) out[i] = ((P[i].u - x) * dy - (P[i].v - y) * dx) / long_;
        return;
    }
    for (int64_t i = 0; i < n; i++) add(&both, (P[i].u - x) * (P[i].v - y)), add(&apart, lib_pow(P[i].u - x, 2) - lib_pow(P[i].v - y, 2));
    double a = atan2(2 * total(both), total(apart)) / 2;
    for (int64_t i = 0; i < n; i++) out[i] = (P[i].v - y) * lib_cos(a) - (P[i].u - x) * lib_sin(a);
}

/* --- The rows, each put in the table, or its cost counted, as soon as it is known --- */

typedef struct {
    int64_t n;
    double cut, wrong, *A, *g; /* `A`: none when only the cost is asked for */
    const int32_t *rank;
    int32_t *k;                /* the unknowns of the row being made, and how much each counts */
    double *v;
    int64_t m;
    sum cost;
} table;

static void cell(table *t, int64_t k, double v) { t->k[t->m] = (int32_t)k, t->v[t->m++] = v; }

static double weight(const table *t, double e, int plain) {
    e = fabs(e);
    return e < t->cut ? 1 : t->cut / e * (e < t->wrong || plain ? 1 : t->wrong / e);
}

static double loss(const table *t, double e, int plain) {
    e = fabs(e);
    if (e < t->cut) return e * e;
    double far = e < t->wrong || plain ? e : t->wrong * (1 + log(e / t->wrong));
    return 2 * t->cut * far - t->cut * t->cut;
}

static void row(table *t, double e, int plain) { /* `plain`: of what cannot be a mistake */
    int64_t m = t->m;
    t->m = 0;
    if (!t->A) {
        add(&t->cost, loss(t, e, plain));
        return;
    }
    for (int64_t i = 0; i < m; i++) { /* in the order of the table */
        int32_t k = t->rank[t->k[i]];
        double v = t->v[i];
        int64_t j = i;
        for (; j && t->k[j - 1] > k; j--) t->k[j] = t->k[j - 1], t->v[j] = t->v[j - 1];
        t->k[j] = k, t->v[j] = v;
    }
    double w = weight(t, e, plain);
    for (int64_t i = 0; i < m; i++) {
        double a = w * t->v[i], *A = t->A + t->k[i] * t->n;
        t->g[t->k[i]] -= a * e;
        for (int64_t j = i; j < m; j++) A[t->k[j]] += a * t->v[j];
    }
}

typedef struct { /* a photo, as `Net._told` makes it */
    int above, lens, lines, marks; /* `lens`: 1 a cylinder, 2 a fisheye */
    int64_t own, focal, middle;    /* where its unknowns are; -1: its middle is known */
    double W, H, cu, cv, long_, share, side;
} photo;

static void look(const photo *c, const double *x, eye *e) {
    const double *own = x + c->own;
    memset(e, 0, sizeof *e);
    e->above = c->above, e->x = own[0], e->y = own[1], e->W = c->W, e->H = c->H;
    if (c->above) {
        double a = own[3] * RADIANS, metres = own[2] / c->side;
        e->c = metres * lib_cos(a), e->s = metres * lib_sin(a);
        return;
    }
    double a = own[3] * RADIANS, b = own[4] * RADIANS, roll = own[5] * RADIANS;
    double sa = lib_sin(a), ca = lib_cos(a), sb = lib_sin(b), cb = lib_cos(b);
    e->up = own[2], e->focal = x[c->focal] * c->side, e->bend = x[c->focal + 1] / c->long_, e->half2 = lib_pow(c->W / 2, 2);
    e->cu = c->middle < 0 ? c->cu : x[c->middle] * c->side, e->cv = c->middle < 0 ? c->cv : x[c->middle + 1] * c->side;
    e->tube = c->lens == 1 ? e->focal : c->lens == 2 ? -e->focal : 0;
    e->cos = lib_cos(roll), e->sin = lib_sin(roll), e->cb = cb, e->sb = sb;
    e->fwd[0] = sa * cb, e->fwd[1] = -ca * cb, e->fwd[2] = -sb;
    e->right[0] = ca, e->right[1] = sa;
    e->down[0] = -sa * sb, e->down[1] = ca * sb, e->down[2] = -cb;
}

static int one_mark(const photo *c, const eye *eyes, const int64_t *cols, const double *step, int unknowns, const double *x, int64_t j, int how, const double *at, table *t) {
    double px = at[2];
    int64_t marks[3] = {j, j + 1, how == 1 ? j + 3 : j + 2};
    double P[3] = {x[marks[0]], x[marks[1]], x[marks[2]]};
    int side = how == 2, ways = side ? 1 : 2; /* `side`: it only tells left from right */
    pair uv, all[UNKNOWNS + 3];
    if (!(side ? upright(eyes, at, P[0], P[1], &uv) : project(eyes, P, &uv))) {
        row(t, 50, 0); /* behind the photo: nothing to go by, but it must cost */
        return 0;
    }
    double gap[2] = {(uv.u - at[0]) / px, (uv.v - at[1]) / px};
    if (!t->A) {
        for (int a = 0; a < ways; a++) row(t, gap[a], 0);
        return 0;
    }
    if (!side && !c->above) { /* the camera tells it at once, without a step for each unknown */
        if (!slopes(eyes, P, all)) return FAILED;
        all[7].u /= c->long_, all[7].v /= c->long_;
        all[6].u *= c->side, all[6].v *= c->side;
        all[8] = (pair){c->side, 0}, all[9] = (pair){0, c->side};
        for (int a = 0; a < 2; a++) {
            for (int i = 0; i < unknowns; i++) cell(t, cols[i], (a ? all[i].v : all[i].u) / px);
            for (int i = 0; i < 3; i++) cell(t, marks[i], -(a ? all[i].v : all[i].u) / px);
            row(t, gap[a], 0);
        }
        return 0;
    }
    int seen[UNKNOWNS + 3], n = unknowns + (side ? 2 : 3);
    for (int i = 0; i < n; i++) {
        double Q[3] = {P[0], P[1], P[2]};
        const eye *e = i < unknowns ? eyes + 1 + i : eyes;
        if (i >= unknowns) Q[i - unknowns] += 1e-4;
        seen[i] = side ? upright(e, at, Q[0], Q[1], all + i) : project(e, Q, all + i);
    }
    for (int a = 0; a < ways; a++) {
        for (int i = 0; i < n; i++)
            if (seen[i]) cell(t, i < unknowns ? cols[i] : marks[i - unknowns], ((a ? all[i].v : all[i].u) - (a ? uv.v : uv.u)) / (i < unknowns ? step[i] : 1e-4) / px);
        row(t, gap[a], 0);
    }
    return 0;
}

static int one_photo(const photo *c, const int32_t *I, const double *N, double *x, table *t) {
    static const double from_above[4] = {1e-4, 1e-4, 1e-3, 1e-3}, from_here[UNKNOWNS] = {1e-4, 1e-4, 1e-4, 1e-3, 1e-3, 1e-3, 1e-5, 1e-5, 1e-5, 1e-5};
    const double *step = c->above ? from_above : from_here;
    const int32_t *M = I + 2 * (int64_t)c->lines;
    int64_t cols[UNKNOWNS];
    int unknowns = c->above ? 4 : c->middle < 0 ? 8 : 10, stepped = c->above || c->lines;
    eye eyes[UNKNOWNS + 1];
    for (int i = 0; i < unknowns; i++) cols[i] = c->above || i < 6 ? c->own + i : i < 8 ? c->focal + i - 6 : c->middle + i - 8;
    for (int i = 0; i < c->marks; i++) stepped |= M[2 * i + 1] == 2;
    look(c, x, eyes);
    if (!t->A) stepped = 0;
    for (int i = 0; stepped && i < unknowns; i++) {
        double was = x[cols[i]];
        x[cols[i]] += step[i];
        look(c, x, eyes + 1 + i);
        x[cols[i]] = was;
    }
    for (int l = 0; l < c->lines; l++) {
        int64_t n = I[2 * l + 1];
        int many = stepped ? unknowns : 0;
        pair *P = malloc((size_t)(n + 1) * sizeof *P);
        double *off = malloc((size_t)(n + 1) * (many + 1) * sizeof *off);
        if (P && off) {
            for (int i = 0; i <= many; i++) off_line(eyes + i, N, n, I[2 * l], P, off + i * n);
            for (int64_t p = 0; p < n; p++) {
                for (int i = 0; i < many; i++)
                    if (off[(i + 1) * n + p] != off[p]) cell(t, cols[i], (off[(i + 1) * n + p] - off[p]) / step[i] / c->share);
                row(t, off[p] / c->share, 1);
            }
        }
        int failed = !P || !off;
        free(P), free(off);
        if (failed) return FAILED;
        N += 2 * n;
    }
    for (int m = 0; m < c->marks; m++, N += 3)
        if (one_mark(c, eyes, cols, step, unknowns, x, M[2 * m], M[2 * m + 1], N, t)) return FAILED;
    return 0;
}

/* All the photos, from their whole numbers and the others; every size and every index is looked at before it is used. */
static int photos(const int32_t *I, int64_t ints, const double *N, int64_t nums, double *x, table *t) {
    int64_t n = t->n;
    while (ints) {
        if (ints < 7 || nums < 6) return FAILED;
        photo c = {I[0], I[1], I[5], I[6], I[2], I[3], I[4], N[0], N[1], N[2], N[3], N[4], N[5], N[1] > N[0] ? N[1] : N[0]};
        I += 7, ints -= 7, N += 6, nums -= 6;
        if (c.lines < 0 || c.marks < 0 || ints < 2 * ((int64_t)c.lines + c.marks) || c.own < 0 || c.own + (c.above ? 4 : 6) > n) return FAILED;
        if (!c.above && (c.focal < 0 || c.focal + 2 > n || c.middle < -1 || (c.middle >= 0 && c.middle + 2 > n))) return FAILED;
        if (c.above && c.lines) return FAILED;
        int64_t need = 0;
        for (int l = 0; l < c.lines; l++) {
            if (I[2 * l + 1] < 0) return FAILED;
            need += 2 * (int64_t)I[2 * l + 1];
        }
        for (int m = c.lines; m < c.lines + c.marks; m++, need += 3)
            if (I[2 * m] < 0 || (int64_t)I[2 * m] + 4 > n || I[2 * m + 1] < 0 || I[2 * m + 1] > 2) return FAILED;
        if (nums < need || one_photo(&c, I, N, x, t)) return FAILED;
        I += 2 * ((int64_t)c.lines + c.marks), ints -= 2 * ((int64_t)c.lines + c.marks), N += need, nums -= need;
    }
    return 0;
}

static int in_order(int64_t rows, const int64_t *starts, const int32_t *cols, int64_t cells, int64_t n) { /* rows that hold together */
    if (rows < 0 || starts[0] != 0 || starts[rows] != cells) return 0;
    for (int64_t i = 0; i < rows; i++) if (starts[i + 1] < starts[i] || starts[i + 1] - starts[i] > n) return 0;
    for (int64_t i = 0; i < cells; i++) if (cols[i] < 0 || cols[i] >= n) return 0;
    return 1;
}

/* `Net._table` of the clicks, then of the `rows` of what else is known: `A` (n x n) and `g` (n), both full of zeros. Without `A`, `Net.cost`, in `g`. */
int quick_table(int64_t n, const double *at, const int32_t *ints, int64_t many_ints, const double *nums, int64_t many_nums, int64_t rows, const double *gaps, const uint8_t *plain,
                const int64_t *starts, const int32_t *cols, const double *vals, int64_t cells, double cut, double wrong, const int32_t *rank, double *A, double *g) {
    if (n < 1 || (A && !in_order(rows, starts, cols, cells, n))) return FAILED;
    for (int64_t i = 0; A && i < n; i++) if (rank[i] < 0 || rank[i] >= n) return FAILED;
    table t = {.n = n, .cut = cut, .wrong = wrong, .A = A, .g = g, .rank = rank};
    double *x = malloc((size_t)n * sizeof *x);
    t.k = malloc((size_t)(n + UNKNOWNS + 3) * sizeof *t.k), t.v = malloc((size_t)(n + UNKNOWNS + 3) * sizeof *t.v);
    int out = FAILED;
    if (x && t.k && t.v) {
        memcpy(x, at, (size_t)n * sizeof *x);
        out = photos(ints, many_ints, nums, many_nums, x, &t);
        for (int64_t i = 0; !out && i < rows; i++) {
            for (int64_t c = A ? starts[i] : 0; A && c < starts[i + 1]; c++) cell(&t, cols[c], vals[c]);
            row(&t, gaps[i], plain[i]);
        }
        if (!A) *g = total(t.cost);
        if (!finite_all(g, A ? n : 1)) out = FAILED;
    }
    free(x), free(t.k), free(t.v);
    return out;
}

/* --- The table solved --- */

typedef struct { double d, *l; const int32_t *cols; int64_t m; int near; } line; /* a row of `L D Lt`: filled in the `near` columns after it, then in `cols` */

typedef struct { line *row; double *all; } factor;

/* `_factor`: uses the table up. `steps`: as `_steps` gives them, each as its first row, its last + 1, how many columns are filled after them, and which. */
static int factored(double *A, int64_t n, const int32_t *steps, int64_t many, factor *f) {
    int64_t room = 0, at = 0;
    for (int64_t s = 0; s < many; s += 3 + steps[s + 2]) {
        if (many - s < 3 || steps[s] != at || steps[s + 1] <= at || steps[s + 1] > n || steps[s + 1] - at > 4 || steps[s + 2] < 0 || steps[s + 2] > n || steps[s + 2] > many - s - 3) return FAILED;
        for (int64_t i = 0; i < steps[s + 2]; i++) if (steps[s + 3 + i] < steps[s + 1] || steps[s + 3 + i] >= n) return FAILED;
        room += (steps[s + 1] - at) * (3 + (int64_t)steps[s + 2]), at = steps[s + 1];
    }
    if (at != n) return FAILED;
    f->row = malloc((size_t)n * sizeof *f->row), f->all = malloc((size_t)(room + 4 * n) * sizeof *f->all);
    if (!f->row || !f->all) return FAILED;
    double *left = f->all + 4 * n, *V[4] = {f->all, f->all + n, f->all + 2 * n, f->all + 3 * n};
    for (int64_t s = 0; s < many; s += 3 + steps[s + 2]) {
        int64_t i = steps[s], m = steps[s + 2];
        int four = steps[s + 1] - steps[s];
        const int32_t *J = steps + s + 3;
        double *L[4];
        for (int p = 0; p < four; p++) for (int64_t j = 0; j < m; j++) V[p][j] = A[(i + p) * n + J[j]];
        for (int p = 0; p < four; p++) {
            double *own = A + (i + p) * n + i, d = own[p];
            if (d <= 0) return LOOSE;
            line *r = f->row + i + p;
            *r = (line){d, left, J, m, four - p - 1};
            for (int k = p + 1; k < four; k++) *left++ = own[k] / d;
            for (int q = p + 1; q < four; q++) {
                double g = r->l[q - p - 1], *under = A + (i + q) * n + i;
                for (int k = q; k < four; k++) under[k] -= g * own[k];
                for (int64_t j = 0; j < m; j++) V[q][j] = V[q][j] - g * V[p][j];
            }
            L[p] = left;
            for (int64_t j = 0; j < m; j++) *left++ = V[p][j] / d;
        }
        for (int p = four; p < 4; p++) { /* fewer than four leave: nothing for the others */
            memset(V[p], 0, (size_t)m * sizeof *V[p]);
            L[p] = V[p];
        }
        for (int64_t q = 0; q < m; q++) {
            double *below = A + J[q] * n;
            double e = L[0][q], g = L[1][q], h = L[2][q], k = L[3][q];
            for (int64_t j = q; j < m; j++) below[J[j]] -= e * V[0][j] + g * V[1][j] + h * V[2][j] + k * V[3][j];
        }
    }
    return 0;
}

static int64_t column(const line *r, int64_t i, int64_t c) { return c < r->near ? i + 1 + c : r->cols[c - r->near]; }

static void solve(const line *F, int64_t n, double *y) {
    for (int64_t i = 0; i < n; i++) {
        double t = y[i];
        for (int64_t c = 0; t != 0 && c < F[i].near + F[i].m; c++) y[column(F + i, i, c)] -= F[i].l[c] * t;
    }
    for (int64_t i = 0; i < n; i++) y[i] /= F[i].d;
    for (int64_t i = n - 1; i >= 0; i--) {
        sum s = {0, 0};
        for (int64_t c = 0; c < F[i].near + F[i].m; c++) add(&s, F[i].l[c] * y[column(F + i, i, c)]);
        y[i] -= total(s);
    }
}

/* A step of `Net.run`: its table, `damp` more on its diagonal, solved for `y`, which comes as the right side. */
int quick_step(int64_t n, const double *table, const int32_t *steps, int64_t many, double damp, double *y) {
    factor f = {0};
    double *A = n > 0 ? malloc((size_t)n * (size_t)n * sizeof *A) : NULL;
    int out = FAILED;
    if (A) {
        memcpy(A, table, (size_t)n * (size_t)n * sizeof *A);
        for (int64_t i = 0; i < n; i++) A[i * n + i] = A[i * n + i] * (1 + damp) + 1e-9;
        if (!(out = factored(A, n, steps, many, &f))) {
            solve(f.row, n, y);
            if (!finite_all(y, n)) out = FAILED;
        }
    }
    free(A), free(f.row), free(f.all);
    return out;
}

/* `Net.spread` of this table, which becomes it. */
int quick_spread(int64_t n, double *A, const int32_t *steps, int64_t many, const int32_t *rank) {
    if (n < 1) return FAILED;
    for (int64_t i = 0; i < n; i++) if (rank[i] < 0 || rank[i] >= n) return FAILED;
    factor f = {0};
    double *Z = calloc((size_t)n * (size_t)n, sizeof *Z);
    int out = Z ? factored(A, n, steps, many, &f) : FAILED;
    for (int64_t i = n - 1; !out && i >= 0; i--) { /* `_inverse`, from its last row up: each row comes from those below it */
        const line *r = f.row + i;
        double *own = Z + i * n;
        sum s = {0, 0};
        for (int64_t c = 0; c < r->near + r->m; c++) {
            const double *under = Z + column(r, i, c) * n;
            for (int64_t j = i + 1; j < n; j++) own[j] = own[j] - r->l[c] * under[j];
        }
        for (int64_t c = 0; c < r->near + r->m; c++) add(&s, r->l[c] * own[column(r, i, c)]);
        own[i] = 1 / r->d - total(s);
        for (int64_t j = i + 1; j < n; j++) Z[j * n + i] = own[j];
    }
    if (!out) {
        for (int64_t i = 0; i < n; i++) for (int64_t j = 0; j < n; j++) A[i * n + j] = Z[rank[i] * n + rank[j]];
        if (!finite_all(A, n * n)) out = FAILED;
    }
    free(Z), free(f.row), free(f.all);
    return out;
}

/* `left_out`: how far each of the `n` unknowns moves without these rows, in `moved`, and the gaps of the rows, in `own`. `C`: the covariance. */
int quick_left_out(int64_t n, const double *C, int64_t rows, const double *gaps, const double *weights, const int64_t *starts, const int32_t *cols, const double *vals, int64_t cells,
                   double *moved, double *own) {
    if (n < 1 || rows < 1 || !in_order(rows, starts, cols, cells, n)) return FAILED;
    int64_t wide = rows + 1;
    sum *S = malloc((size_t)n * sizeof *S);
    double *CJ = malloc((size_t)rows * (size_t)n * sizeof *CJ), *M = malloc((size_t)rows * (size_t)wide * sizeof *M);
    int out = S && CJ && M ? 0 : FAILED;
    for (int64_t i = 0; !out && i < rows; i++) {
        memset(S, 0, (size_t)n * sizeof *S);
        for (int64_t c = starts[i]; c < starts[i + 1]; c++) for (int64_t k = 0; k < n; k++) add(S + k, vals[c] * C[cols[c] * n + k]);
        for (int64_t k = 0; k < n; k++) CJ[i * n + k] = total(S[k]);
    }
    for (int64_t i = 0; !out && i < rows; i++) {
        for (int64_t j = 0; j < rows; j++) {
            sum s = {0, 0};
            for (int64_t c = starts[i]; c < starts[i + 1]; c++) add(&s, vals[c] * CJ[j * n + cols[c]]);
            M[i * wide + j] = (i == j ? (1 + LEFT) / weights[i] : 0) - total(s);
        }
        M[i * wide + rows] = gaps[i];
    }
    for (int64_t i = 0; !out && i < rows; i++) { /* `_solve` of photos.py */
        int64_t p = i;
        for (int64_t r = i + 1; r < rows; r++) if (fabs(M[r * wide + i]) > fabs(M[p * wide + i])) p = r;
        double *top = M + i * wide, *other = M + p * wide;
        for (int64_t c = 0; p != i && c < wide; c++) {
            double v = top[c];
            top[c] = other[c], other[c] = v;
        }
        if (top[i] == 0) out = LOOSE;
        for (int64_t r = 0; !out && r < rows; r++) {
            double *R = M + r * wide, f = r == i ? 0 : R[i] / top[i];
            for (int64_t c = 0; f != 0 && c < wide; c++) R[c] = R[c] - f * top[c];
        }
    }
    if (!out) {
        memset(S, 0, (size_t)n * sizeof *S);
        for (int64_t i = 0; i < rows; i++) {
            double y = M[i * wide + rows] / M[i * wide + i];
            for (int64_t k = 0; k < n; k++) add(S + k, CJ[i * n + k] * y);
            own[i] = y / weights[i];
        }
        for (int64_t k = 0; k < n; k++) moved[k] = total(S[k]);
        if (!finite_all(moved, n) || !finite_all(own, rows)) out = FAILED;
    }
    free(S), free(CJ), free(M);
    return out;
}
