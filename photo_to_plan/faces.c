/* What a thing is drawn with, from its faces (model.py): their triangles (`triangles`), the lines to draw (`edges`), and which way the corners of
   the smooth ones look (`_softened`), with `normal` of shapes.py. It is the Python there, sum for sum and in the same order: change both
   together (tests/test_quick.py works out both). quick.py calls it; built with quick.c.

   The faces come as how many corners each has, then all the corners, one after the other. A negative answer, for want of memory or for a
   number that is not finite: Python then does it. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "quick.h"

#define FAILED (-1)

static double (*volatile lib_acos)(double) = acos;

/* `round(v, digits)` of Python: the number written with so many digits that is nearest to the exact value of `v`. */
static double rounded(double v, int digits) {
    double ten = digits == 3 ? 1e3 : 1e4, at = v * ten, near = nearbyint(at);
    char text[400];
    /* the product is off by less than its last bit: only right in the middle of two is the exact value to be looked at */
    if (fabs(at) < 1e9 && fabs(fabs(at - near) - .5) > 1e-6) return near / ten;
    snprintf(text, sizeof text, "%.*f", digits, v);
    return strtod(text, NULL);
}

static void normal(const double *F, int64_t n, double *out) {
    static const int ways[3][2] = {{1, 2}, {2, 0}, {0, 1}};
    for (int k = 0; k < 3; k++) {
        sum s = {0, 0};
        int i = ways[k][0], j = ways[k][1];
        for (int64_t c = 0; c < n; c++) {
            const double *a = F + 3 * c, *b = F + 3 * (c + 1 < n ? c + 1 : 0);
            add(&s, (a[i] - b[i]) * (a[j] + b[j]));
        }
        out[k] = total(s);
    }
    double l = quick_norm(out, 3);
    for (int k = 0; k < 3; k++) out[k] /= l != 0 ? l : 1;
}

static double dot(const double *a, const double *b) {
    sum s = {0, 0};
    for (int k = 0; k < 3; k++) add(&s, a[k] * b[k]);
    return total(s);
}

typedef struct { double x, y; } flat;

static double turn(flat a, flat b, flat c) { return (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x); }
static int same(flat a, flat b) { return a.x == b.x && a.y == b.y; }

/* `triangles` of a ring of `n`, each corner told by its number from `first` on. `Q` and `left`: room for `n`. */
static void triangles(const double *F, int64_t n, int64_t first, flat *Q, int64_t *left, int32_t *out) {
    double N[3];
    normal(F, n, N);
    int most = 0;
    for (int k = 1; k < 3; k++) if (fabs(N[k]) > fabs(N[most])) most = k;
    int i = (most + 1) % 3, j = (most + 2) % 3;
    for (int64_t c = 0; c < n; c++) Q[c] = (flat){F[3 * c + i], F[3 * c + j]}, left[c] = c;
    sum s = {0, 0};
    for (int64_t c = 0; c < n; c++) {
        flat a = Q[c], b = Q[c + 1 < n ? c + 1 : 0];
        add(&s, a.x * b.y - b.x * a.y);
    }
    double way = total(s) > 0 ? 1 : -1;
    for (; n >= 3; n--) {
        int64_t m = 0, a = 0, b = 0, c = 0;
        for (; n > 3 && m < n; m++) {
            a = left[m ? m - 1 : n - 1], b = left[m], c = left[m + 1 < n ? m + 1 : 0];
            if (!(turn(Q[a], Q[b], Q[c]) * way > 0)) continue;
            int64_t q = 0;
            for (; q < n; q++) {
                int64_t d = left[q];
                if (d == a || d == b || d == c || same(Q[d], Q[a]) || same(Q[d], Q[b]) || same(Q[d], Q[c])) continue;
                if (turn(Q[a], Q[b], Q[d]) * way >= 0 && turn(Q[b], Q[c], Q[d]) * way >= 0 && turn(Q[c], Q[a], Q[d]) * way >= 0) break;
            }
            if (q == n) break;
        }
        if (n == 3) m = 1; /* the last one, in the order it is left in */
        else if (m == n) { /* nothing but points in a line, or an outline that crosses itself */
            double least = INFINITY;
            m = 0;
            for (int64_t q = 0; q < n; q++) {
                double size = fabs(turn(Q[left[q ? q - 1 : n - 1]], Q[left[q]], Q[left[q + 1 < n ? q + 1 : 0]]));
                if (size < least) least = size, m = q;
            }
        }
        *out++ = (int32_t)(first + left[m ? m - 1 : n - 1]), *out++ = (int32_t)(first + left[m]), *out++ = (int32_t)(first + left[m + 1 < n ? m + 1 : 0]);
        memmove(left + m, left + m + 1, (size_t)(n - m - 1) * sizeof *left);
    }
}

/* Things found again by the `words` numbers they are told by. `at`: 1 + the number of what is there. */
typedef struct { int64_t *at, mask, n; double *keys; int words; } book;

static int opened(book *b, int64_t most, int words) {
    int64_t room = 16;
    while (room < 2 * most) room *= 2;
    *b = (book){calloc((size_t)room, sizeof *b->at), room - 1, 0, malloc((size_t)(most + 1) * words * sizeof *b->keys), words};
    return b->at && b->keys;
}
static void shut(book *b) { free(b->at), free(b->keys); }

static int64_t found(book *b, const double *key) { /* its number, a new one the first time */
    uint64_t h = 0, w;
    for (int k = 0; k < b->words; k++) memcpy(&w, key + k, sizeof w), h = (h ^ w) * 0x9E3779B97F4A7C15u, h ^= h >> 32;
    for (int64_t i = (int64_t)(h & (uint64_t)b->mask);; i = (i + 1) & b->mask) {
        if (!b->at[i]) {
            memcpy(b->keys + b->n * b->words, key, (size_t)b->words * sizeof *key);
            b->at[i] = ++b->n;
            return b->n - 1;
        }
        if (!memcmp(b->keys + (b->at[i] - 1) * b->words, key, (size_t)b->words * sizeof *key)) return b->at[i] - 1;
    }
}

static int64_t corners(int64_t faces, const int32_t *sizes, int64_t all, const double *P, int64_t *largest) { /* 0 when these do not hold together */
    int64_t n = 0;
    *largest = 0;
    for (int64_t f = 0; f < faces; f++) {
        if (sizes[f] < 3) return 0;
        n += sizes[f];
        if (sizes[f] > *largest) *largest = sizes[f];
    }
    return n == all && all <= INT32_MAX && finite_all(P, 3 * all);
}

/* The triangles of all the faces, by the numbers of their corners (three times `all - 2 * faces`; none asked for without `out`), and the lines to
   draw, by their two ends in `lines` (room for `all`): how many. `curve`: whether each face is of something round. */
int64_t quick_faces(int64_t faces, const int32_t *sizes, const uint8_t *curve, int64_t all, const double *P, int32_t *out, int32_t *lines) {
    typedef struct { int32_t a, b, faces, round; double first[3], second[3]; } side;
    int64_t largest, n = 0;
    if (faces < 1 || !corners(faces, sizes, all, P, &largest)) return FAILED;
    flat *Q = malloc((size_t)largest * sizeof *Q);
    int64_t *left = malloc((size_t)largest * sizeof *left), at = 0;
    side *S = malloc((size_t)all * sizeof *S);
    double *R = malloc((size_t)all * 3 * sizeof *R);
    book known;
    int ready = opened(&known, all, 6) && Q && left && S && R;
    for (int64_t i = 0; ready && i < 3 * all; i++) R[i] = rounded(P[i], 3) + 0.; /* one zero, not two */
    for (int64_t f = 0; ready && f < faces; at += sizes[f++]) {
        const double *F = P + 3 * at;
        double N[3];
        if (out) triangles(F, sizes[f], at, Q, left, out), out += 3 * ((int64_t)sizes[f] - 2);
        normal(F, sizes[f], N);
        for (int64_t i = 0; i < sizes[f]; i++) {
            int64_t a = at + i, b = at + (i + 1 < sizes[f] ? i + 1 : 0);
            const double *p = R + 3 * a, *q = R + 3 * b;
            int k = 0;
            while (k < 3 && p[k] == q[k]) k++;
            if (k == 3) continue;
            double key[6];
            memcpy(key, p[k] < q[k] ? p : q, 3 * sizeof *key), memcpy(key + 3, p[k] < q[k] ? q : p, 3 * sizeof *key);
            int64_t before = known.n, s = found(&known, key);
            if (s == before) S[s] = (side){(int32_t)a, (int32_t)b, 0, 1, {N[0], N[1], N[2]}, {0, 0, 0}};
            if (S[s].faces == 1) memcpy(S[s].second, N, sizeof N);
            if (S[s].faces < 2) S[s].faces++; /* 2: two or more */
            S[s].round &= curve[f] != 0;
        }
    }
    for (int64_t s = 0; ready && s < known.n; s++)
        if (!S[s].round && (S[s].faces == 1 || fabs(dot(S[s].first, S[s].second)) < .97)) *lines++ = S[s].a, *lines++ = S[s].b, n++;
    free(Q), free(left), free(S), free(R), shut(&known);
    return ready ? n : FAILED;
}

/* `_softened`: which way each corner looks, in `out`. `sharp`: the cosine past which two faces do not pass their light on. */
int quick_soft(int64_t faces, const int32_t *sizes, int64_t all, const double *P, double sharp, double *out) {
    int64_t largest, at = 0;
    if (faces < 1 || !corners(faces, sizes, all, P, &largest)) return FAILED;
    double *N = malloc((size_t)faces * 3 * sizeof *N), *wide = malloc((size_t)all * sizeof *wide);
    int64_t *place = malloc((size_t)all * sizeof *place), *next = malloc((size_t)all * sizeof *next), *head = malloc((size_t)all * sizeof *head), *tail = malloc((size_t)all * sizeof *tail);
    int32_t *of = malloc((size_t)all * sizeof *of);
    book met;
    int ready = opened(&met, all, 3) && N && wide && place && next && head && tail && of;
    for (int64_t f = 0; ready && f < faces; at += sizes[f++]) {
        normal(P + 3 * at, sizes[f], N + 3 * f);
        for (int64_t i = 0; i < sizes[f]; i++) {
            const double *p = P + 3 * (at + i), *a = P + 3 * (at + (i ? i : sizes[f]) - 1), *b = P + 3 * (at + (i + 1 < sizes[f] ? i + 1 : 0));
            double u[3], v[3], key[3];
            for (int k = 0; k < 3; k++) u[k] = a[k] - p[k], v[k] = b[k] - p[k], key[k] = rounded(p[k], 4) + 0.;
            double long_ = quick_norm(u, 3) * quick_norm(v, 3), c = dot(u, v) / (long_ != 0 ? long_ : 1);
            int64_t c_ = at + i, before = met.n, m = found(&met, key);
            wide[c_] = lib_acos(c > 1 ? 1 : c < -1 ? -1 : c), of[c_] = (int32_t)f, place[c_] = m, next[c_] = -1;
            if (m == before) head[m] = c_;
            else next[tail[m]] = c_;
            tail[m] = c_;
        }
    }
    for (int64_t c = 0; ready && c < all; c++) {
        const double *n = N + 3 * (int64_t)of[c];
        sum s[3] = {{0, 0}, {0, 0}, {0, 0}};
        for (int64_t m = head[place[c]]; m >= 0; m = next[m]) {
            const double *o = N + 3 * (int64_t)of[m];
            if (dot(o, n) > sharp) for (int k = 0; k < 3; k++) add(s + k, o[k] * wide[m]);
        }
        double q[3] = {total(s[0]), total(s[1]), total(s[2])}, l = quick_norm(q, 3);
        for (int k = 0; k < 3; k++) out[3 * c + k] = l != 0 ? rounded(q[k] / l, 3) : n[k];
    }
    free(N), free(wide), free(place), free(next), free(head), free(tail), free(of), shut(&met);
    return ready && finite_all(out, 3 * all) ? 0 : FAILED;
}
