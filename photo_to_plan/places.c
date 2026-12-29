/* What is worked out on the plan for the 3D: the heart of an outline (`_core` of walk.py), the height of the ground from the places where it is
   known (`_level` and `_margin` of solid.py), and a model put in its outline (`stood` of things.py). It is the Python there, sum for sum and in
   the same order: change both together (tests/test_quick.py works out both). quick.py calls it; built with quick.c.

   A negative answer, for want of memory or for a number that is not finite: Python then does it. */
#include <stdlib.h>
#include "quick.h"

#define FAILED (-1)
#define NEAR 16 /* places at most that tell the height of another */

static double (*volatile lib_pow)(double, double) = pow;

static double least(double a, double b) { return b < a ? b : a; } /* `min` and `max` of Python */
static double most(double a, double b) { return b > a ? b : a; }

/* --- What stands between a camera and a point (`hides` of ground.py) --- */

static double cell(double v, double step) { /* `//` of Python */
    double left = fmod(v, step), n = (v - left) / step;
    if (left != 0 && left < 0) n -= 1;
    double whole = floor(n);
    return n == 0 ? 0 : n - whole > .5 ? whole + 1 : whole;
}

typedef struct { double x, y, dx, dy, ox, oy, clears, d, up, z, step, end; int64_t wide, high; } sight;

/* From `at` metres on: 0 when nothing is in the way, 1 where something is, 2 where something hangs over (`hung`), for Python to look at. `out`: how
   far, the place, the height of the sight there and just before, and the cell. */
int quick_hides(const sight *s, const float *tall, const unsigned char *hung, double at, double was, double *out) {
    for (double q = at; q < s->end; q += s->step * .7) {
        double by = 1 - q / s->d * s->clears, x, y, now = s->up + (s->z - s->up) * q / s->d;
        by = most(0, by);
        x = s->x + s->dx * q / s->d + s->ox * by, y = s->y + s->dy * q / s->d + s->oy * by;
        double i = cell(x, s->step), j = cell(y, s->step);
        if (i >= 0 && i < s->wide && j >= 0 && j < s->high) {
            int64_t k = (int64_t)j * s->wide + (int64_t)i;
            if (tall[k] > now || (hung && hung[k])) {
                out[0] = q, out[1] = x, out[2] = y, out[3] = now, out[4] = was, out[5] = (double)k;
                return tall[k] > now ? 1 : 2;
            }
        }
        was = now;
    }
    return 0;
}

/* --- The heart of an outline --- */

typedef struct { double v[5]; } square; /* less how deep it may be, its middle, half its side, how deep its middle is */

static int before(const double *a, const double *b, int n) { /* as Python compares tuples */
    for (int k = 0; k < n; k++) if (a[k] != b[k]) return a[k] < b[k];
    return 0;
}

static double depth(const double *P, int64_t n, double x, double y) { /* less than nothing outside */
    int in = 0;
    double best = 1e9;
    for (int64_t i = 0; i < n; i++) {
        const double *a = P + 2 * i, *b = P + 2 * (i + 1 < n ? i + 1 : 0);
        if ((a[1] > y) != (b[1] > y) && x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]) in = !in;
        double dx = b[0] - a[0], dy = b[1] - a[1], l = dx * dx + dy * dy;
        double t = l != 0 ? most(0, least(1, ((x - a[0]) * dx + (y - a[1]) * dy) / l)) : 0;
        best = least(best, quick_hypot(x - (a[0] + t * dx), y - (a[1] + t * dy)));
    }
    return best * (in ? 1 : -1);
}

typedef struct { const double *P; int64_t n, held, room; square *todo; double best[3]; } search;

static void deeper(search *s, double x, double y, double d) {
    double here[3] = {d, x, y};
    if (before(s->best, here, 3)) for (int k = 0; k < 3; k++) s->best[k] = here[k];
}

static int look(search *s, double x, double y, double half) {
    double d = depth(s->P, s->n, x, y);
    square q = {{-d - half * sqrt(2), x, y, half, d}};
    if (s->held == s->room) {
        int64_t room = 2 * s->room + 64;
        square *more = realloc(s->todo, (size_t)room * sizeof *more);
        if (!more) return 0;
        s->todo = more, s->room = room;
    }
    int64_t i = s->held++;
    for (; i && before(q.v, s->todo[(i - 1) / 2].v, 5); i = (i - 1) / 2) s->todo[i] = s->todo[(i - 1) / 2];
    s->todo[i] = q;
    deeper(s, x, y, d);
    return 1;
}

static square first(search *s) { /* taken out of the heap */
    square top = s->todo[0], last = s->todo[--s->held];
    int64_t i = 0;
    for (int64_t j; (j = 2 * i + 1) < s->held; i = j) {
        if (j + 1 < s->held && before(s->todo[j + 1].v, s->todo[j].v, 5)) j++;
        if (!before(s->todo[j].v, last.v, 5)) break;
        s->todo[i] = s->todo[j];
    }
    s->todo[i] = last;
    return top;
}

int quick_core(int64_t n, const double *P, double precision, double *out) { /* how deep, then where */
    if (n < 1 || !finite_all(P, 2 * n) || !(precision > 0)) return FAILED;
    double lo[2] = {P[0], P[1]}, hi[2] = {P[0], P[1]};
    for (int64_t i = 0; i < 2 * n; i++) lo[i % 2] = least(lo[i % 2], P[i]), hi[i % 2] = most(hi[i % 2], P[i]);
    double w = hi[0] - lo[0], h = hi[1] - lo[1], half = most(least(w, h), most(w, h) / 50) / 2;
    if (!(half > 0) || !(w > 0) || !(h > 0) || !isfinite(w / half) || !isfinite(h / half)) return FAILED;
    search s = {P, n, 0, 0, NULL, {-INFINITY, 0, 0}};
    static const int four[4][2] = {{-1, -1}, {-1, 1}, {1, -1}, {1, 1}}, by[4][2] = {{-1, 0}, {1, 0}, {0, -1}, {0, 1}};
    int ready = 1;
    for (int64_t i = 0; ready && i < (int64_t)ceil(w / half / 2); i++)
        for (int64_t j = 0; ready && j < (int64_t)ceil(h / half / 2); j++) ready = look(&s, lo[0] + half * (double)(2 * i + 1), lo[1] + half * (double)(2 * j + 1), half);
    for (int turns = 0; ready && turns < 20000 && s.held; turns++) {
        square q = first(&s);
        if (-q.v[0] <= s.best[0] + precision) break;
        for (int k = 0; ready && k < 4; k++) ready = look(&s, q.v[1] + four[k][0] * q.v[3] / 2, q.v[2] + four[k][1] * q.v[3] / 2, q.v[3] / 2);
    }
    for (double step = precision; ready && step > 1e-5;) {
        double d = s.best[0], x = s.best[1], y = s.best[2];
        for (int k = 0; k < 4; k++) deeper(&s, x + by[k][0] * step, y + by[k][1] * step, depth(P, n, x + by[k][0] * step, y + by[k][1] * step));
        if (s.best[0] <= d) step /= 2;
    }
    free(s.todo);
    for (int k = 0; k < 3; k++) out[k] = s.best[k];
    return ready && finite_all(out, 3) ? 0 : FAILED;
}

/* --- The height of the ground --- */

static double side(const double *a, const double *b, const double *p) { return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]); }

static int crossed(const double *p, const double *q, int64_t walls, const double *W) { /* whether p-q goes over one of them: `_cross` */
    double m[2], n[2];
    for (int k = 0; k < 2; k++) m[k] = p[k] + (q[k] - p[k]) * .02, n[k] = p[k] + (q[k] - p[k]) * .98;
    for (int64_t w = 0; w < walls; w++, W += 4) {
        const double *a = W, *b = W + 2;
        if (most(p[0], q[0]) < least(a[0], b[0]) || most(a[0], b[0]) < least(p[0], q[0]) || most(p[1], q[1]) < least(a[1], b[1]) || most(a[1], b[1]) < least(p[1], q[1])) continue;
        if (side(a, b, m) * side(a, b, n) < 0 && side(m, n, a) * side(m, n, b) < 0) return 1;
    }
    return 0;
}

/* The height at a place, from the `near` places closest to it among those where it is known ([x, y, z]), all but `but`: `_level`. */
int quick_level(double x, double y, int64_t n, const double *P, int64_t walls, const double *W, int near, int64_t but, double *out) {
    double at[2] = {x, y}, L[NEAR + 1][4];
    int m = 0;
    if (near < 1 || near > NEAR || !finite_all(at, 2) || !finite_all(P, 3 * n)) return FAILED;
    for (int64_t i = 0; i < n; i++) {
        const double *p = P + 3 * i;
        double q[4] = {quick_hypot(x - p[0], y - p[1]), p[0], p[1], p[2]};
        if (i == but || (m == near && !before(q, L[m - 1], 4))) continue;
        int j = m < near ? m++ : m - 1;
        for (; j && before(q, L[j - 1], 4); j--) for (int k = 0; k < 4; k++) L[j][k] = L[j - 1][k];
        for (int k = 0; k < 4; k++) L[j][k] = q[k];
    }
    sum up = {0, 0}, all = {0, 0};
    for (int i = 0; i < m; i++) {
        double w = 1 / lib_pow(L[i][0] * L[i][0] + .02, 2) * (crossed(at, L[i] + 1, walls, W) ? .02 : 1);
        add(&up, w * L[i][3]), add(&all, w);
    }
    *out = total(up) / total(all);
    return isfinite(*out) ? 0 : FAILED;
}

/* How far the closest of them is that no wall hides; less than nothing when all are hidden. */
int quick_closest(double x, double y, int64_t n, const double *P, int64_t walls, const double *W, int64_t but, double *out) {
    double at[2] = {x, y}, best = INFINITY;
    if (!finite_all(at, 2) || !finite_all(P, 3 * n)) return FAILED;
    for (int64_t i = 0; i < n; i++) {
        double d = i == but ? INFINITY : quick_hypot(x - P[3 * i], y - P[3 * i + 1]);
        if (d < best && !crossed(at, P + 3 * i, walls, W)) best = d;
    }
    *out = isinf(best) ? -1 : best;
    return 0;
}

/* --- A model in its outline --- */

typedef struct { double lo[3], hi[3], x, y, cos, sin, l, w, low, high; } stand; /* in the order of quick.py: the ends of its box, its place, its size there, its heights */

static void put(const stand *s, const double *p, double small, double *out) {
    double u = (p[0] - (s->lo[0] + s->hi[0]) / 2) / (s->hi[0] - s->lo[0]) * s->l * small, v = (p[1] - (s->lo[1] + s->hi[1]) / 2) / (s->hi[1] - s->lo[1]) * s->w * small;
    out[0] = s->x + u * s->cos - v * s->sin, out[1] = s->y + u * s->sin + v * s->cos;
}

/* The places of the model become those of the plan; not a number for the height of what lies on the ground: Python knows it. */
int quick_stand(const stand *s, int64_t ring, const double *R, int64_t n, double *P) {
    double small = 1, q[2];
    if (!finite_all((const double *)s, 14) || !finite_all(R, 2 * ring) || !finite_all(P, 3 * n)) return FAILED;
    for (int k = 0; k < 3; k++) if (!(s->hi[k] > s->lo[k])) return FAILED;
    for (int64_t i = 0; i < n; i++) { /* `_fit` */
        put(s, P + 3 * i, 1, q);
        double dx = q[0] - s->x, dy = q[1] - s->y;
        for (int64_t c = 0; c < ring; c++) {
            const double *a = R + 2 * c, *b = R + 2 * (c + 1 < ring ? c + 1 : 0);
            double ex = b[0] - a[0], ey = b[1] - a[1], det = dx * ey - dy * ex;
            if (!(fabs(det) > 1e-12)) continue;
            double t = ((a[0] - s->x) * ey - (a[1] - s->y) * ex) / det, along = ((a[0] - s->x) * dy - (a[1] - s->y) * dx) / det;
            if (t > 1e-9 && -1e-9 <= along && along <= 1 + 1e-9) small = least(small, t);
        }
    }
    for (int64_t i = 0; i < n; i++, P += 3) {
        double z = (P[2] - s->lo[2]) / (s->hi[2] - s->lo[2]);
        put(s, P, small, q);
        if (!finite_all(q, 2)) return FAILED;
        P[0] = q[0], P[1] = q[1], P[2] = z > 1e-6 ? s->low + (s->high - s->low) * z : NAN;
    }
    return 0;
}
