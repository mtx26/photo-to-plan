/* What `seen` of beside.py works out, a hundred times sooner: the faces put in place as a perfect lens shows them,
   that picture bent to the lens of the photo, the pixels of each thing counted, the wires and the lines, then the colours. It is the Python there, sum for sum and in the same
   order, so that a picture is the same to the byte: change both together (tests/test_quick.py draws with both). quick.py calls it.

   cc -O2 -ffp-contract=off -shared -fPIC photo_to_plan/quick.c photo_to_plan/adjust.c photo_to_plan/faces.c photo_to_plan/places.c -o photo_to_plan/_quick.so -lm

   `-ffp-contract=off`: a product and a sum made in one go are rounded once, not twice as in Python.
   What Python would refuse (a number that is not finite) or what does not hold together gives a negative answer: Python then draws. */
#include <float.h>
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include "quick.h"

#if FLT_EVAL_METHOD != 0
#error "sums are not made in 64 bits here: they would not be those of Python"
#endif

#define VERSION 6 /* of what is passed between quick.py and here: a part built from an older file is not used */
#define LEAST .05 /* metres before the lens, under which `on` gives no place */

typedef struct { /* in the order of quick.py */
    double x, y, up, focal, cos, sin, fwd[3], right[2], down[3]; /* the eye */
    double left, top, k;                                         /* the picture of the perfect lens */
    double close, limit;
    double bend, tube, half2, cu, cv, photo_left, photo_top, photo_k; /* its lens (`bent` of camera.py), the square of half its width, its middle, and the part of the photo */
} view;

typedef struct { double x, y, z, far; } spot; /* in that picture, the inverse of how far, and how far */

typedef struct { int32_t piece, group, triangle, thing; double steep; } face; /* `triangle`: -1 for a line */

typedef struct { /* a line to draw, or half a side of a wire */
    double P[2][3]; /* its ends, for one that goes behind the lens */
    spot a, b;
    double much;
    const double *colour;
    int32_t piece, group, thing;
    int whole, doubtful;
} stroke;

typedef struct { stroke *at; int64_t n, room; } strokes;

typedef struct { /* a piece, as `flat` of quick.py makes it */
    int64_t n, groups, triangles, lines;
    const double *ends, *corners, *colour;
    const int32_t *group, *triangle;
} piece;

typedef struct { double *far; int32_t *whose; } layer; /* the inverse of how far, and the number of a face, 0 for none */

int quick_version(void) { return VERSION; }

static int grow(void *at, int64_t *room, int64_t need, size_t each) { /* `at`: the address of a pointer */
    if (need <= *room) return 1;
    void *old, *more;
    memcpy(&old, at, sizeof old);
    int64_t n = need + need / 2 + 64;
    if ((uint64_t)n > SIZE_MAX / each || !(more = realloc(old, (size_t)n * each))) return 0;
    memcpy(at, &more, sizeof more);
    *room = n;
    return 1;
}

/* `math.hypot` of Python, which is not that of the C library: the last bit differs now and then. After vector_norm in
   Modules/mathmodule.c of CPython (3.11 and later), for up to three finite numbers. */
double quick_norm(const double *v, int n) {
    double most = 0, sum = 1, one = 0, two = 0, w[3], hi, lo, t, h;
    int e;
    for (int i = 0; i < n; i++) most = fabs(v[i]) > most ? fabs(v[i]) : most;
    if (most == 0 || isinf(most)) return most;
    frexp(most, &e);
    if (e < -1023) {
        for (int i = 0; i < n; i++) w[i] = v[i] / DBL_MIN;
        return DBL_MIN * quick_norm(w, n);
    }
    double scale = ldexp(1, -e);
    for (int i = 0; i < n; i++) {
        t = fabs(v[i]) * scale;
        hi = t * t, lo = fma(t, t, -hi);
        t = sum + hi, two += (sum - t) + hi, sum = t, one += lo;
    }
    h = sqrt(sum - 1 + (one + two));
    hi = -h * h, lo = fma(-h, h, -hi);
    t = sum + hi, two += (sum - t) + hi, sum = t, one += lo;
    t = sum - 1 + (one + two);
    h += t / (2 * h);
    return h / scale;
}
double quick_hypot(double x, double y) { return quick_norm((double[2]){x, y}, 2); }

static int on(const view *v, const double *p, spot *s) {
    double dx = p[0] - v->x, dy = p[1] - v->y, dz = p[2] - v->up;
    double far = dx * v->fwd[0] + dy * v->fwd[1] + dz * v->fwd[2], r = dx * v->right[0] + dy * v->right[1];
    double w = dx * v->down[0] + dy * v->down[1] + dz * v->down[2];
    s->far = far, s->x = s->y = s->z = 0;
    if (!isfinite(far)) return 0;
    if (far < LEAST) return 1;
    double a = v->focal * r / far, b = v->focal * w / far;
    s->x = (a * v->cos - b * v->sin - v->left) * v->k, s->y = (a * v->sin + b * v->cos - v->top) * v->k, s->z = 1 / far;
    return isfinite(s->x) && isfinite(s->y);
}

/* `_cut`, then where that is: `n` corners at most 3, so 4 at most come out. -1: not finite */
static int cut(const view *v, int n, const double *const *P, const double *far, spot *out) {
    int m = 0;
    for (int i = 0; i < n; i++) {
        int j = (i + 1) % n, here = far[i] >= v->close, there = far[j] >= v->close;
        if (here && !on(v, P[i], out + m++)) return -1;
        if (here != there) {
            double k = (v->close - far[i]) / (far[j] - far[i]), p[3];
            for (int c = 0; c < 3; c++) p[c] = P[i][c] + (P[j][c] - P[i][c]) * k;
            if (!on(v, p, out + m++)) return -1;
        }
    }
    return m;
}

static int opened(const uint8_t *data, int64_t size, piece *o) { /* 0 unless every number in it is within what it holds */
    int32_t head[4];
    if (!data || size < (int64_t)sizeof head) return 0;
    memcpy(head, data, sizeof head);
    o->n = head[0], o->groups = head[1], o->triangles = head[2], o->lines = head[3];
    if (o->n < 0 || o->groups < 0 || o->triangles < 0 || o->lines < 0) return 0;
    if (size != 16 + 8 * (24 + 3 * o->n + 3 * o->groups) + 4 * (4 * o->groups + 3 * o->triangles + 2 * o->lines)) return 0;
    o->ends = (const double *)(data + 16), o->corners = o->ends + 24;
    o->colour = o->corners + 3 * o->n;
    o->group = (const int32_t *)(o->colour + 3 * o->groups), o->triangle = o->group + 4 * o->groups;
    int64_t t = 0, l = 0;
    for (int64_t g = 0; g < o->groups; g++) {
        const int32_t *G = o->group + 4 * g;
        if (G[0] < 0 || G[0] > 2 || G[2] < 0 || G[3] < 0) return 0;
        t += G[2], l += G[3];
    }
    if (t != o->triangles || l != o->lines) return 0;
    for (int64_t i = 0; i < 3 * t + 2 * l; i++) /* the lines are right after the triangles */
        if (o->triangle[i] < 0 || o->triangle[i] >= o->n) return 0;
    return 1;
}

static int within(double v, int most) { return v > 0 ? v < most ? (int)v : most : 0; }

/* One face in place: 1 when it has a row there, 0 when it has none, -1 when not finite. `f` is its number, `steep` how much its depth goes in a pixel. */
static int put(spot a, spot b, spot c, int W, int H, layer L, int32_t f, double *steep) {
    double y0 = ceil(a.y - .5), y1 = ceil(c.y - .5);
    if (y0 == y1 || (a.x < 0 && b.x < 0 && c.x < 0) || (a.x > W && b.x > W && c.x > W)) return 0;
    double area = (b.x - a.x) * (c.y - a.y) - (c.x - a.x) * (b.y - a.y);
    if (-1e-9 < area && area < 1e-9) return 0;
    double across = ((b.z - a.z) * (c.y - a.y) - (c.z - a.z) * (b.y - a.y)) / area;
    double down = ((b.x - a.x) * (c.z - a.z) - (c.x - a.x) * (b.z - a.z)) / area;
    double lng = (c.x - a.x) / (c.y - a.y), first = b.y > a.y ? (b.x - a.x) / (b.y - a.y) : 0, last = c.y > b.y ? (c.x - b.x) / (c.y - b.y) : 0;
    int drawn = 0;
    *steep = fabs(across) + fabs(down);
    for (int y = within(y0, H), end = within(y1, H); y < end; y++) {
        double at = y + .5, l = a.x + (at - a.y) * lng, r = at < b.y ? a.x + (at - a.y) * first : b.x + (at - b.y) * last;
        if (!isfinite(l) || !isfinite(r)) return -1;
        int x0 = within(ceil((l < r ? l : r) - .5), W), x1 = within(ceil((l < r ? r : l) - .5), W);
        if (x0 >= x1) continue;
        drawn = 1;
        double near = a.z + across * (x0 + .5 - a.x) + down * (at - a.y);
        double *far = L.far + (int64_t)y * W;
        int32_t *whose = L.whose + (int64_t)y * W;
        if (x1 - x0 > 12) { /* as Python does to go faster: the last bit of a sum may tell the two ways apart */
            double to = near + across * (x1 - x0 - 1), low = far[x0], high = far[x0];
            for (int x = x0 + 1; x < x1; x++) {
                if (far[x] > high) high = far[x];
                if (far[x] < low) low = far[x];
            }
            if (high < (to < near ? to : near)) {
                for (int x = x0; x < x1; x++, near += across) far[x] = near, whose[x] = f;
                continue;
            }
            if (low >= (to > near ? to : near)) continue;
        }
        for (int x = x0; x < x1; x++, near += across)
            if (near > far[x]) far[x] = near, whose[x] = f;
    }
    return drawn;
}

/* Whether this face, its corners from the highest to the lowest, is thinner than a pixel, as a wire or a twig: half a side of it is drawn as a line then. */
static int thin(spot a, spot b, spot c, stroke *s) {
    double ac = fabs(a.x - c.x) + fabs(a.y - c.y), ab = fabs(a.x - b.x) + fabs(a.y - b.y), bc = fabs(b.x - c.x) + fabs(b.y - c.y);
    if (ac >= ab && ac >= bc) s->a = a, s->b = c;
    else if (ab >= bc) s->a = a, s->b = b;
    else s->a = b, s->b = c;
    double size = quick_hypot(s->a.x - s->b.x, s->a.y - s->b.y), twice = fabs((b.x - a.x) * (c.y - a.y) - (c.x - a.x) * (b.y - a.y));
    s->much = twice / size / 4;
    return size > 2 && twice < .7 * size;
}

static uint64_t side(int32_t a, int32_t b) { return a < b ? (uint64_t)a << 32 | (uint32_t)b : (uint64_t)b << 32 | (uint32_t)a; }

static int by_side(const void *a, const void *b) {
    uint64_t x, y;
    memcpy(&x, a, sizeof x), memcpy(&y, b, sizeof y);
    return (x > y) - (x < y);
}

/* The sides that two thin faces have or more, once each, in order: how many. */
static int64_t twice_there(uint64_t *S, int64_t n) {
    int64_t kept = 0;
    if (n) qsort(S, (size_t)n, sizeof *S, by_side);
    for (int64_t i = 1; i < n; i++)
        if (S[i] == S[i - 1] && (!kept || S[kept - 1] != S[i])) S[kept++] = S[i];
    return kept;
}

/* From the picture of the perfect lens to the photo: 0 for what this lens does not show. */
static int bend(const view *v, spot *q) {
    double x = q->x / v->k + v->left, y = q->y / v->k + v->top, k = 1 - v->bend * (x * x + y * y) / v->half2, r;
    if (!(.2 < k && k < 2)) return 0;
    x /= k, y /= k;
    if (v->tube > 0) {
        double a = atan(x / v->tube);
        x = v->tube * a, y = y * cos(a);
    } else if (v->tube != 0 && (r = quick_hypot(x, y)) != 0) {
        k = -v->tube * atan(r / -v->tube) / r;
        x *= k, y *= k;
    }
    q->x = (x + v->cu - v->photo_left) * v->photo_k, q->y = (y + v->cv - v->photo_top) * v->photo_k;
    return 1;
}

/* The lines over what is there, and the wires as a veil (4 numbers for each pixel: a colour, and how much of what is under it is left). */
static int line(const view *v, strokes *S, int lens, int W_, int H_, int W, int H, layer out, face **F, int64_t *faces, int64_t *room,
                double *veil, int64_t *veiled, double *count, int32_t *order, int64_t *told) {
    for (int64_t n = 0; n < S->n; n++) { /* a long one that the lens bends is cut, and its halves go to the end of the list */
        stroke s = S->at[n];
        if (!s.whole && (s.a.far < v->close || s.b.far < v->close)) {
            if (s.a.far < v->close && s.b.far < v->close) continue;
            const double *P[2] = {s.P[0], s.P[1]};
            double far[2] = {s.a.far, s.b.far};
            spot Q[4];
            if (cut(v, 2, P, far, Q) < 2) return 0;
            s.a = Q[0], s.b = Q[1];
        }
        spot a = s.a, b = s.b, t;
        if ((a.x < 0 && b.x < 0) || (a.x > W_ && b.x > W_) || (a.y < 0 && b.y < 0) || (a.y > H_ && b.y > H_)) continue;
        double lng = quick_hypot(a.x - b.x, a.y - b.y), much = s.much;
        if (!isfinite(lng)) return 0;
        if (lens && lng > 32) {
            spot m = {(a.x + b.x) / 2, (a.y + b.y) / 2, (a.z + b.z) / 2, (a.far + b.far) / 2};
            if (S->n > 1 << 24 || !grow(&S->at, &S->room, S->n + 2, sizeof *S->at)) return 0;
            s.whole = 1;
            s.b = m, S->at[S->n++] = s;
            s.a = m, s.b = b, S->at[S->n++] = s;
            continue;
        }
        if (lens && (!bend(v, &a) || !bend(v, &b))) continue;
        if (!isfinite(a.x) || !isfinite(a.y) || !isfinite(b.x) || !isfinite(b.y)) return 0;
        if (much < 1) { /* as wide as it is in the photo */
            much = much * quick_hypot(a.x - b.x, a.y - b.y) / (lng != 0 ? lng : 1);
            much = much < .99 ? much : .99;
        }
        int flat = fabs(b.x - a.x) > fabs(b.y - a.y), end = flat ? W : H, high = flat ? H : W;
        double swap;
        if (!flat) swap = a.x, a.x = a.y, a.y = swap, swap = b.x, b.x = b.y, b.y = swap;
        if (a.x > b.x) t = a, a = b, b = t;
        int x0 = within(ceil(a.x - .5), end), x1 = within(ceil(b.x - .5), end);
        if (x0 >= x1 || (a.y < 0 && b.y < 0) || (a.y > high && b.y > high)) continue;
        double slope = (b.y - a.y) / (b.x - a.x), deep = (b.z - a.z) / (b.x - a.x);
        if (*faces == INT32_MAX || !grow(F, room, *faces + 1, sizeof **F)) return 0;
        int32_t f = (int32_t)*faces;
        (*F)[(*faces)++] = (face){s.piece, s.group, -1, -1, 0};
        for (int x = x0; x < x1; x++) {
            if (s.doubtful && (x - x0) % 5 > 2) continue;
            double d = x + .5 - a.x, y = ceil(a.y + slope * d) - 1, z = a.z + deep * d;
            if (!isfinite(y)) return 0;
            if (!(0 <= y && y < high)) continue;
            int64_t i = flat ? (int64_t)(int)y * W + x : (int64_t)x * W + (int)y;
            /* a line is on the faces it ends: they are held back by how much they go away in a pixel, or they would hide it */
            if (!(z + (*F)[out.whose[i]].steep >= out.far[i])) continue;
            if (much < 1) {
                if (!*veiled)
                    for (int64_t p = 0; p < (int64_t)W * H; p++) veil[4 * p] = veil[4 * p + 1] = veil[4 * p + 2] = 0, veil[4 * p + 3] = 1;
                *veiled = 1;
                double *V = veil + 4 * i;
                for (int c = 0; c < 3; c++) V[c] = V[c] * (1 - much) + s.colour[c] * much;
                V[3] *= 1 - much;
                if (s.thing >= 0) {
                    if (count[s.thing] < 0) count[s.thing] = 0, order[(*told)++] = s.thing;
                    count[s.thing] += much;
                }
            } else {
                if (z > out.far[i]) out.far[i] = z;
                out.whose[i] = f;
            }
        }
    }
    return 1;
}

/* The veil over the `n` pixels of a picture. */
void quick_cover(const double *veil, uint8_t *out, int64_t n) {
    for (int64_t i = 0; i < n; i++)
        for (int c = 0; c < 3; c++) {
            double v = veil[4 * i + c] + out[3 * i + c] * veil[4 * i + 3];
            out[3 * i + c] = (uint8_t)(v > 0 ? v < 255 ? v : 255 : 0);
        }
}

/* The pixels of each of the `things` in `count`, and in `order` which they are, as they come: how many those are, or a negative number.
   For a picture, not only a count: `far` and `whose`, the three layers of the photo one after the other; `shown`, for each number in `whose`,
   the piece, its group and its triangle (-1: a line), `more[0]` of them; `veil`, for `quick_cover`, when `more[1]`. `shown` holds
   3 numbers for each place of the three layers and one more. None of them for a count alone.
   `grid`: with a lens that bends, where every 16th pixel of the photo (W x H) is in the picture of the perfect one (W_ x H_), or none. */
int64_t quick_draw(const view *v, int W_, int H_, int W, int H, int64_t pieces, const uint8_t *const *data, const int64_t *size,
                   const int32_t *thing, int32_t things, const double *grid, double *count, int32_t *order,
                   double *far, int32_t *whose, int32_t *shows, double *veil, int64_t *more) {
    if (W_ < 1 || H_ < 1 || W < 1 || H < 1 || W_ > 1 << 15 || H_ > 1 << 15 || W > 1 << 15 || H > 1 << 15 || (grid ? W % 16 : W != W_ || H != H_)) return -1;
    int64_t pixels = (int64_t)W_ * H_, shown = (int64_t)W * H, told = -1, faces = 1, room = 0, spots = 0, room_s = 0, veiled = 0;
    layer raw[3] = {{0}}, out[3] = {{0}}; /* plain, clear, cloudy: before the lens, and after */
    face *F = NULL;
    spot *C = NULL;
    strokes S = {0};
    uint64_t *sides = NULL; /* those of the faces thinner than a pixel */
    int32_t *number = NULL;
    if (!grow(&F, &room, 1, sizeof *F)) goto end;
    F[0] = (face){-1, -1, -1, -1, 0};
    for (int i = 0; i < 3; i++)
        if (!(raw[i].far = calloc((size_t)pixels, sizeof(double))) || !(raw[i].whose = calloc((size_t)pixels, sizeof(int32_t)))) goto end;

    for (int64_t n = 0; n < pieces; n++) {
        piece o;
        spot E[8];
        if (!opened(data[n], size[n], &o) || thing[n] < -1 || thing[n] >= things) goto end;
        int ahead = 0, whole = 1;
        for (int i = 0; i < 8; i++) {
            if (!on(v, o.ends + 3 * i, E + i)) goto end;
            ahead += E[i].far >= v->close, whole &= E[i].far >= LEAST;
        }
        spot least = E[0], most = E[0];
        for (int i = 1; i < 8; i++) {
            if (E[i].far < least.far) least.far = E[i].far;
            if (E[i].x < least.x) least.x = E[i].x;
            if (E[i].y < least.y) least.y = E[i].y;
            if (E[i].x > most.x) most.x = E[i].x;
            if (E[i].y > most.y) most.y = E[i].y;
        }
        if (!ahead || least.far > v->limit) continue;
        if (whole && (most.x < 0 || least.x > W_ || most.y < 0 || least.y > H_)) continue;
        if (!grow(&C, &spots, o.n, sizeof *C)) goto end;
        for (int64_t i = 0; i < o.n; i++)
            if (!on(v, o.corners + 3 * i, C + i)) goto end;
        whole = 1;
        for (int64_t i = 0; i < o.n; i++) whole &= C[i].far >= v->close; /* below, of the whole piece */
        const int32_t *t = o.triangle, *l = o.triangle + 3 * o.triangles;
        for (int64_t g = 0; g < o.groups; g++) {
            const int32_t *G = o.group + 4 * g;
            stroke s = {.much = 1, .colour = o.colour + 3 * g, .piece = (int32_t)n, .group = (int32_t)g, .thing = -1, .whole = 1};
            int64_t thins = 0;
            for (int32_t j = 0; j < G[2]; j++, t += 3) {
                spot fan[4] = {C[t[0]], C[t[1]], C[t[2]]};
                int m = 3;
                if (fan[0].far < v->close || fan[1].far < v->close || fan[2].far < v->close) {
                    const double *P[3] = {o.corners + 3 * (int64_t)t[0], o.corners + 3 * (int64_t)t[1], o.corners + 3 * (int64_t)t[2]};
                    double ahead3[3] = {fan[0].far, fan[1].far, fan[2].far};
                    if ((m = cut(v, 3, P, ahead3, fan)) < 0) goto end;
                }
                for (int i = 1; i < m - 1; i++) {
                    spot a = fan[0], b = fan[i], c = fan[i + 1], u;
                    if (a.y > b.y) u = a, a = b, b = u;
                    if (b.y > c.y) {
                        u = b, b = c, c = u;
                        if (a.y > b.y) u = a, a = b, b = u;
                    }
                    if (c.y < 0 || a.y > H_) continue;
                    if (far && G[1] & 1 && thin(a, b, c, &s)) {
                        if (!grow(&sides, &room_s, thins + 3, sizeof *sides) || !grow(&S.at, &S.room, S.n + 1, sizeof *S.at)) goto end;
                        for (int e = 0; e < 3; e++) sides[thins++] = side(t[e], t[(e + 1) % 3]);
                        s.thing = thing[n], S.at[S.n++] = s;
                        continue;
                    }
                    if (faces == INT32_MAX || !grow(&F, &room, faces + 1, sizeof *F)) goto end;
                    double steep = 0;
                    int drawn = put(a, b, c, W_, H_, raw[G[0]], (int32_t)faces, &steep);
                    if (drawn < 0) goto end;
                    if (drawn) F[faces++] = (face){(int32_t)n, (int32_t)g, j, thing[n], steep};
                }
            }
            if (!far) continue;
            thins = twice_there(sides, thins);
            s.much = 1, s.thing = -1, s.whole = whole, s.doubtful = G[1] >> 1 & 1;
            for (int32_t j = 0; j < G[3]; j++, l += 2) {
                uint64_t e = side(l[0], l[1]);
                if (thins && bsearch(&e, sides, (size_t)thins, sizeof e, by_side)) continue; /* the edge of a wire, drawn already */
                if (!grow(&S.at, &S.room, S.n + 1, sizeof *S.at)) goto end;
                memcpy(s.P[0], o.corners + 3 * (int64_t)l[0], sizeof s.P[0]), memcpy(s.P[1], o.corners + 3 * (int64_t)l[1], sizeof s.P[1]);
                s.a = C[l[0]], s.b = C[l[1]], S.at[S.n++] = s;
            }
        }
    }

    if (!grid) memcpy(out, raw, sizeof raw), memset(raw, 0, sizeof raw);
    else { /* each pixel of the photo takes what is there in the picture of the perfect lens */
        for (int i = 0; i < 3; i++)
            if (!(out[i].far = malloc((size_t)shown * sizeof(double))) || !(out[i].whose = malloc((size_t)shown * sizeof(int32_t)))) goto end;
        int64_t at = 0;
        for (int y = 0; y < H; y++, grid += 2) /* one more than there are lengths of 16 */
            for (int x = 0; x < W / 16; x++, grid += 2) {
                double x_ = (grid[0] - v->left) * v->k, y_ = (grid[1] - v->top) * v->k;
                double along = (grid[2] - grid[0]) * v->k / 16, down = (grid[3] - grid[1]) * v->k / 16;
                if (!isfinite(x_) || !isfinite(y_) || !isfinite(along) || !isfinite(down)) goto end;
                for (int n = 0; n < 16; n++, at++) {
                    int64_t from = (int64_t)within(y_ + down * n, H_ - 1) * W_ + within(x_ + along * n, W_ - 1);
                    for (int i = 0; i < 3; i++) out[i].far[at] = raw[i].far[from], out[i].whose[at] = raw[i].whose[from];
                }
            }
    }
    told = 0;
    for (int32_t i = 0; i < things; i++) count[i] = -1; /* not there: a wire may add nothing, and is told all the same */
    for (int n = 0; n < 3; n++)
        for (int64_t i = 0; i < shown; i++) {
            int32_t f = out[n].whose[i];
            if (f && n && out[n].far[i] <= out[0].far[i]) f = out[n].whose[i] = 0; /* what a plain face hides */
            if (F[f].thing < 0) continue;
            if (count[F[f].thing] < 0) count[F[f].thing] = 0, order[told++] = F[f].thing;
            count[F[f].thing]++;
        }
    if (!far) goto end;
    if (!line(v, &S, grid != NULL, W_, H_, W, H, out[0], &F, &faces, &room, veil, &veiled, count, order, &told) || !(number = calloc((size_t)faces, sizeof *number))) {
        told = -1;
        goto end;
    }
    int32_t seen = 1; /* only the faces that are left to see are told, numbered as they come */
    memset(shows, -1, 3 * sizeof *shows);
    for (int n = 0; n < 3; n++)
        for (int64_t i = 0; i < shown; i++) {
            int32_t f = out[n].whose[i];
            if (f && !number[f]) {
                shows[3 * (int64_t)seen] = F[f].piece, shows[3 * (int64_t)seen + 1] = F[f].group, shows[3 * (int64_t)seen + 2] = F[f].triangle;
                number[f] = seen++;
            }
            whose[n * shown + i] = number[f], far[n * shown + i] = out[n].far[i];
        }
    more[0] = seen, more[1] = veiled;
end:
    for (int i = 0; i < 3; i++) free(raw[i].far), free(raw[i].whose), free(out[i].far), free(out[i].whose);
    free(F), free(C), free(S.at), free(sides), free(number);
    return told;
}

/* The colours: `_coloured` of beside.py and what it calls for each pixel, under the same names there. What is worked out once for a face or a
   material comes from Python (`coloured` of quick.py). */

/* Through pointers the compiler cannot see behind, so that it is the C library that works these out, as for Python: it would put `x * x` for a power
   and do a sine and a cosine in one go, whose last bit may differ. */
static double (*volatile lib_cos)(double) = cos, (*volatile lib_sin)(double) = sin, (*volatile lib_log2)(double) = log2;
static double (*volatile lib_atan2)(double, double) = atan2, (*volatile lib_pow)(double, double) = pow;

enum { PLAIN, GRASS, GRAVEL, WOOD, BARK, LEAVES, WATER, EARTH, CROPS, PAVING, CONCRETE, SETTS, STONE, LOGS, MESH, GLASS, PANEL, METAL, BUILDING, TARP, ASPHALT,
       PAPER, PANE, BRICK, SLATS, FROSTED, TIMBER, LAYERS, STROKES, PIECES, BRICKS }; /* LOOKS of quick.py */

#define TOLD 9    /* numbers before those of its own look, for each material */
#define A_LAYER 30 /* numbers: the 28 of `materials.packed`, then the cosine and the sine of its turn */
#define A_FACE 19  /* numbers */

typedef struct { double x, y, up, scale, sun[3]; } sight; /* in the order of quick.py */

typedef struct { /* a face as `turned` tells it */
    const double *look, *soft;
    double n[3], along[3], light[3];
    int what, known;
} turned;

static double least(double a, double b) { return b < a ? b : a; }
static double most(double a, double b) { return b > a ? b : a; }

static double rest(double v) { /* v % 1 of Python */
    double r = fabs(v) < 1e15 ? v - (double)(int64_t)v : fmod(v, 1);
    return r < 0 ? r + 1 : r;
}

static int64_t whole(double v, int *lost) { /* math.floor; `lost`: too far for its number to be told */
    if (!(fabs(v) < 1e15)) return *lost = 1, 0;
    int64_t i = (int64_t)v;
    return i - ((double)i > v);
}

static double hash(int64_t i, int64_t j) {
    double x = rest((double)i * .1031), y = rest((double)j * .1030), d = x * (y + 33.33) + y * (x + 33.33);
    x += d, y += d;
    return rest((x + y) * x * y * 7);
}

static double step(double a, double b, double x) {
    x = x <= a ? 0 : x >= b ? 1 : (x - a) / (b - a);
    return x * x * (3 - 2 * x);
}

static double fade(double size, double px) { return 1 - step(.2, .6, px / size); }

static double soft(double x, double y, double px, int *lost) {
    if (px >= .6) return .5;
    int64_t i = whole(x, lost), j = whole(y, lost);
    double a = hash(i, j), b = hash(i + 1, j), c = hash(i, j + 1), d = hash(i + 1, j + 1);
    x -= (double)i, y -= (double)j;
    x = x * x * (3 - 2 * x), y = y * y * (3 - 2 * y);
    a += (b - a) * x;
    double t = a + (c + (d - c) * x - a) * y;
    return px <= .2 ? t : .5 + (t - .5) * fade(1, px);
}

static double rule(double x, double every, double wide, double px) {
    double d;
    if (px >= .6 * every || (d = fabs(rest(x / every + .5) - .5) * every) >= wide + px) return 0;
    return (1 - step(wide, wide + px, d)) * fade(every, px);
}

static double dots(double x, double y, double every, double r, double px, int *lost) {
    if (px >= .6 * every) return 0;
    x /= every, y /= every;
    int64_t i = whole(x, lost), j = whole(y, lost);
    double d = quick_hypot(x - (double)i - .5 - (hash(i, j) - .5) * .5, y - (double)j - .5 - (hash(i + 7, j + 7) - .5) * .5);
    return (1 - step(r - px / every, r + px / every, d)) * fade(every, px);
}

static double grain(double x, double y, double size, double px, int *lost) {
    return px < .9 * size ? (soft(x / size, y / size, 0, lost) - .5) * fade(size * 1.5, px) : 0;
}

typedef struct { double h, x, y; int64_t a, b; } shape; /* of a layer: how high it lies, its middle, which it is */

static int above(const shape *s, const shape *t) {
    if (s->h != t->h) return s->h > t->h;
    if (s->x != t->x) return s->x > t->x;
    if (s->y != t->y) return s->y > t->y;
    return s->a != t->a ? s->a > t->a : s->b > t->b;
}

/* `_layer`, with `_shapes` and `_shape`: a colour under one more layer. */
static void layered(double *c, const double *l, double u, double v, double px, int *lost) {
    static const double RIMMED[4] = {.59, .52, .66, .58}; /* AREA of materials.py */
    int what = (int)l[0], count = (int)l[15];
    double strength = l[1], cover = l[2], fine = l[3], ex = l[4], ey = l[5], hl = l[6], hw = l[7], shift = l[10], jitter = l[11], share = l[12], vary = l[13], rim = l[14];
    int64_t any = (int64_t)l[9], seed = any / 2 * 31;
    double f = fade(fine, px), x = u * l[28] + v * l[29], y = v * l[28] - u * l[29], under[3], d[3], k;
    for (int i = 0; i < 3; i++) under[i] = c[i], c[i] = c[i] + (l[19 + 4 * i] - c[i]) * strength * cover * (1 - f);
    if (what < 4 && f < 1) {
        double n = most(0, ceil(lib_log2(px / fine)));
        if (!(n < 1000)) { *lost = 1; return; }
        double s = fine * ldexp(1, (int)n), one = hash(whole(u / s, lost) + seed + 17, whole(v / s, lost) + 9) / cover;
        double lit = 1 - rim * (1 - RIMMED[what]);
        k = strength * (1 - f) / (1 + lib_pow(px / fine, 2));
        const double *own = l + 16 + (one < 1 ? 4 * (int)least(one * count, count - 1) : 0);
        for (int i = 0; i < 3; i++) c[i] += ((one < 1 ? own[i] * lit - under[i] : 0) - cover * (l[19 + 4 * i] - under[i])) * k;
    }
    if (f == 0) return;
    if (what == 5) {
        memcpy(d, l + 16, sizeof d);
        k = step(.3, .7, soft(x / hl / 2, y / hw / 2, 0, lost));
    } else if (what == 4) {
        y += rim * lib_sin(6.2832 * x / ex);
        int64_t i = whole(y / ey + .5, lost) + seed;
        if (hash(i + 7, 15) >= share) return;
        const double *own = l + 16 + 4 * (int)least(hash(i + 13, 2) * count, count - 1);
        double lit = 1 + vary * (2 * hash(i + 4, 11) - 1);
        for (int n = 0; n < 3; n++) d[n] = own[n] * lit;
        k = rule(y, ey, hw, px), f = 1;
    } else {
        double edge = px / least(hl, hw) / 4, wide = 1 + edge, far = (hl * hl + hw * hw) * wide * wide;
        int64_t i = whole(x / ex, lost), j = whole(y / ey, lost);
        shape S[12];
        int n = 0, found = 0;
        for (int64_t b = j - 1 + seed; b <= j + 1 + seed; b++) {
            double s = rest(shift * (double)(b - seed));
            for (int64_t a = i - 1 + seed; a <= i + 2 + seed; a++) {
                if (share != 1 && !(hash(a + 7, b + 15) < share)) continue;
                shape t = {0, ((double)(a - seed) + .5 + jitter * (hash(a, b) - .5) - s) * ex, ((double)(b - seed) + .5 + jitter * (hash(a + 5, b + 5) - .5)) * ey, a, b};
                double p = x - t.x, q = y - t.y;
                if (p * p + q * q > far) continue;
                t.h = hash(a + 3, b + 3);
                int m = n++;
                for (; m && above(&t, S + m - 1); m--) S[m] = S[m - 1];
                S[m] = t;
            }
        }
        for (int m = 0; m < n && !found; m++) {
            int64_t a = S[m].a, b = S[m].b;
            double p = x - S[m].x, q = y - S[m].y, t = any % 2 ? 6.2832 * hash(a + 9, b + 1) : 0, cs = lib_cos(t), sn = lib_sin(t), e;
            double g = (p * cs + q * sn) / hl, h = (q * cs - p * sn) / hw;
            if (g > wide || g < -wide || h > wide || h < -wide) continue;
            if (what == 0) e = 1 - sqrt(g * g + h * h);
            else if (what == 1) {
                e = INFINITY;
                for (int z = 0; z < 5; z++) {
                    double w = 1.2566 * z + 1.1 * hash(a + z, b + 20);
                    e = least(e, .6 + .4 * hash(a + 20, b + z) - g * lib_cos(w) - h * lib_sin(w));
                }
            } else e = what == 2 ? 1 - g * g - fabs(h) : 1 - most(fabs(g), fabs(h));
            if (!(e > -edge)) continue;
            const double *own = l + 16 + 4 * (int)least(hash(a + 13, b + 2) * count, count - 1);
            double lit = 1 + vary * (2 * hash(a + 4, b + 11) - 1), rimmed = 1 - rim * (1 - most(0, least(1, 2 * e)));
            for (int z = 0; z < 3; z++) d[z] = own[z] * lit * rimmed;
            k = step(-edge, edge, e), found = 1;
        }
        if (!found) return;
    }
    k *= strength * f;
    for (int i = 0; i < 3; i++) c[i] += (d[i] - c[i]) * k;
}

/* `_made`: `c` comes as the colour of the thing and how much it hides, and leaves as those of the place. */
static void made(const turned *t, double *c, double x, double y, double z, double u, double v, double px, int *lost) {
    const double *n = t->n, *own = t->look + TOLD;
    double r = c[0], s = c[1], b = c[2], a = c[3], k = 1, white = 0, w, f, d;
    int up = n[2] > .97, wall = fabs(n[2]) < .3;
    int64_t i, j;
    switch (t->what) {
    case LAYERS:
        memcpy(c, own + 1, 3 * sizeof *c);
        for (int m = 0; m < (int)own[0]; m++) layered(c, own + 4 + A_LAYER * m, u, v, px, lost);
        return;
    case STROKES:
        w = most(rule(u, .5, own[3] / 2, px), rule(v, .5, own[3] / 2, px));
        for (int m = 0; m < 3; m++) c[m] += (own[m] - c[m]) * w;
        return;
    case PIECES: {
        double lng = own[1], wide = own[2], joint = own[3];
        f = up ? fade(least(lng, wide), px) : 0;
        i = whole(v / wide, lost);
        if (own[0] != 0) u += (double)(i & 1) * lng / 2;
        k = .93 + .14 * hash(i, whole(u / lng, lost)), w = most(rule(v, wide, joint / 2, px), rule(u, lng, joint / 2, px));
        for (int m = 0; m < 3; m++) d = own[4 + m], c[m] += (d * k + (own[7 + m] - d * k) * w - c[m]) * f;
        return;
    }
    case BRICKS: {
        f = wall ? fade(.09, px) : 0;
        if (f == 0) return;
        i = whole(v / .09, lost), j = whole(u / .25 + (double)(i & 1) * .5, lost);
        int count = (int)own[0];
        const double *joint = own + 1, *one = own + 4 + 3 * (int)least(hash(j + 5, i) * count, count - 1);
        k = .93 + .14 * hash(i, j), w = most(rule(v, .09, .006, px), rule(u + (double)(i & 1) * .125, .25, .006, px));
        for (int m = 0; m < 3; m++) d = one[m], c[m] += (d * k + (joint[m] - d * k) * w - c[m]) * f;
        return;
    }
    case GRASS:
        k = .93 + .17 * (soft(x * .45, y * .45, px * .45, lost) * .5 + soft(x * 1.7, y * 1.7, px * 1.7, lost) * .3);
        w = grain(x, y * .6, .045, px, lost) + .6 * grain(x, y, .16, px, lost);
        r *= 1 + .17 * w, s *= 1 + .12 * w, b *= 1 + .2 * w;
        break;
    case GRAVEL:
        if (up || wall) {
            k = (.95 + .1 * soft(x * 1.3, y * 1.3, px * 1.3, lost)) * (1 + .3 * grain(x, y, .1, px, lost));
            if (px < .024) {
                i = whole(y / .04, lost);
                x += .04 * hash(i, 1);
                k *= 1 + (.8 * hash(whole(x / .04, lost), i) - .38) * dots(x, y, .04, .42, px, lost);
            }
        } else if (px < .18) {
            i = whole(v / .3, lost);
            k = (.95 + .1 * hash(i, whole(u / .35 + (double)(i & 1) * .5, lost))) * (1 - .2 * rule(v, .3, .012, px) - .1 * rule(u + (double)(i & 1) * .175, .35, .006, px));
        }
        break;
    case WOOD:
        w = wall ? v : u;
        k = px < .1 ? (.95 + .1 * hash(whole(w / .16 + .5, lost), 3)) * (1 - .22 * rule(w, .16, .008, px)) : 1;
        break;
    case BARK:
        k = .88 + .24 * soft(lib_atan2(n[1], n[0]) * 5, z * 1.3, px * 1.3, lost);
        break;
    case LEAVES:
        x *= 3.2, y *= 3.2, z *= 3.2, px *= 3.2;
        k = .84 + .32 * (soft(x * 1.8 + z * 1.3, y * 1.8 + z * 1.3, px * 1.8, lost) * .6 + soft(y * 3.1 + x, z * 3.1 + x, px * 3.1, lost) * .4);
        break;
    case WATER:
        w = y + .12 * lib_sin(x * 2.6) + .1 * soft(x * 1.4, y * 1.4, px * 1.4, lost);
        white = rule(w, .55, .018, px) * step(.5, .85, soft(x * 1.1, y * 2.3, px * 2.3, lost)) * .55;
        k = .96 + .08 * soft(x * .8, y * .8, px * .8, lost);
        break;
    case EARTH:
    case CROPS:
        k = (.93 + .14 * soft(x * 1.6, y * 1.6, px * 1.6, lost)) * (1 + .35 * grain(x, y, .05, px, lost) + .25 * grain(x, y, .18, px, lost));
        if (t->what == CROPS && (w = dots(x + .1, y + .1, .4, .26, px, lost)) != 0) r = r * k * (1 - w) + 115 * w, s = s * k * (1 - w) + 166 * w, b = b * k * (1 - w) + 89 * w, k = 1;
        break;
    case PAVING:
    case CONCRETE:
        w = t->what == PAVING ? .8 : 2.5;
        k = 1 - .05 * most(rule(u, w, .012, px), rule(v, w, .012, px));
        break;
    case SETTS:
        if (!(px < .14)) break;
        i = whole(v / .18, lost);
        k = (.93 + .14 * hash(i, whole(u / .24 + (double)(i & 1) * .5, lost))) * (1 - .15 * most(rule(v, .18, .01, px), rule(u + (double)(i & 1) * .12, .24, .01, px)));
        break;
    case STONE: { /* with `_stones`: the two nearest */
        if (!(px < .2)) break;
        double e = INFINITY, h = 0;
        u /= .34, v /= .34, f = fade(.34, px), d = INFINITY;
        i = whole(u, lost), j = whole(v, lost);
        for (int64_t p = i - 1; p <= i + 1; p++)
            for (int64_t q = j - 1; q <= j + 1; q++) {
                double far = quick_hypot((double)p + .2 + .6 * hash(p, q) - u, (double)q + .2 + .6 * hash(p + 5, q + 5) - v), one = hash(p + 3, q + 3);
                if (far < d || (far == d && one < h)) e = d, d = far, h = one;
                else if (far < e) e = far;
            }
        k = (1 + f * (.2 * h - .1)) * (1 - .25 * f * (1 - step(.04, .12 + px / .34, e - d)));
        break;
    }
    case LOGS:
        if (!(wall && px < .1)) {
            k = 1 - .18 * rule(u, .17, .01, px);
            break;
        }
        j = whole(v / .17, lost), f = fade(.17, px);
        u = u / .17 + (double)(j & 1) * .5;
        i = whole(u, lost);
        d = quick_hypot(u - (double)i - .5, v / .17 - (double)j - .5);
        w = 1 - step(.4, .47, d);
        k = (1 - f + f * (.55 * (1 - w) + (1.05 + .25 * hash(i, j)) * w)) * (1 - .18 * f * (1 - step(.03, .06 + px / .17, fabs(d - .22))));
        break;
    case MESH:
        w = most(rule(u + v, .22, .008, px), rule(u - v, .22, .008, px)), f = fade(.22, px);
        k = 1 - .38 * w * f, a = a + (.12 + .83 * w - a) * f;
        break;
    case GLASS:
        w = u + v * .9;
        w = rule(w, 2.7, .16, px) * .5 + rule(w + .45, 2.7, .05, px) * .5;
        white = w * .5, a = a + w * .12;
        break;
    case PANEL:
        w = .6 * most(rule(u, .5, .012, px), rule(v, .5, .012, px));
        r = r + (191 - r) * w, s = s + (217 - s) * w, b = b + (242 - b) * w;
        break;
    case METAL:
        if (wall) k = 1 - .1 * rule(u, .2, .015, px);
        break;
    case BUILDING:
        k = .985 + .03 * soft(u * 1.3, v * 1.3, px * 1.3, lost);
        break;
    case TARP:
        k = .96 + .08 * soft(u * 2.2, v * 2.2, px * 2.2, lost);
        break;
    case ASPHALT:
        k = .97 + .06 * soft(x * 6, y * 6, px * 6, lost);
        break;
    case PAPER:
        w = .03 * soft(x * 3, y * 3, px * 3, lost);
        r *= .915 + w, s *= .93 + w, b *= .915 + w;
        break;
    case PANE:
        w = u + v * .9;
        white = (rule(w, 1.3, .09, px) + rule(w + .24, 1.3, .03, px)) * .35;
        break;
    case BRICK:
        if (!(wall && px < .15)) break;
        i = whole(v / .09, lost);
        k = .93 + .14 * hash(i, whole(u / .25 + (double)(i & 1) * .5, lost));
        w = .7 * most(rule(v, .09, .006, px), rule(u + (double)(i & 1) * .125, .25, .006, px));
        r *= 1 + .16 * w, s *= 1 + .2 * w, b *= 1 + .22 * w;
        break;
    case SLATS:
        if (wall) k = 1 - .3 * rule(v, .14, .014, px);
        break;
    case FROSTED:
        k = .95 + .1 * soft(u * 2.2, v * 1.1, px * 2.2, lost);
        break;
    case TIMBER:
        k = .93 + .14 * soft(u * 28, v * 1.6, px * 28, lost);
        break;
    default:
        break;
    }
    k *= 1 - white;
    white *= 255;
    c[0] = r * k + white, c[1] = s * k + white, c[2] = b * k + white, c[3] = a;
}

static void lit(const sight *e, const double *n, const double *way, double thin, int land, double *L) { /* `_light` */
    double sun = way[0] * e->sun[0] + way[1] * e->sun[1] + way[2] * e->sun[2] > 0 ? 1 : thin < 1 ? .6 : 0;
    if (sun != 0) sun *= step(-.1, .75, n[0] * e->sun[0] + n[1] * e->sun[1] + n[2] * e->sun[2]);
    double up = .03 * most(n[2], 0);
    L[0] = .69 + .33 * sun + up, L[1] = .7 + .3 * sun + up, L[2] = .72 + .23 * sun + up;
    for (int i = 0; land && i < 3; i++) L[i] = L[i] + (1 - L[i]) * .35;
}

static void lit_along(const sight *e, const double *w, const double *way, double thin, double *L) { /* the same, for a way of any length */
    double s = sqrt(w[0] * w[0] + w[1] * w[1] + w[2] * w[2]);
    if (s == 0) s = 1;
    double n[3] = {w[0] / s, w[1] / s, w[2] / s};
    lit(e, n, way, thin, 0, L);
}

/* `turned`, for the first pixel that shows the face: `F` holds what quick.py worked out of it. */
static void turn_to(const sight *e, turned *t, const double *F, const double *ray) {
    double size = F[0] * ray[0] + F[1] * ray[1] + F[2] * ray[2] > 0 ? -F[3] : F[3], *n = t->n;
    for (int i = 0; i < 3; i++) n[i] = F[i] / size;
    double flat = quick_hypot(n[0], n[1]);
    if (flat == 0) flat = 1;
    if (n[2] > .97) t->along[0] = t->look[7], t->along[1] = t->look[8], t->along[2] = 0;
    else t->along[0] = -n[1] / flat, t->along[1] = n[0] / flat, t->along[2] = 1 / most(.2, flat);
    lit(e, n, n, t->look[4], t->look[6] != 0, t->light);
    t->known = size < 0 ? -1 : 1;
}

/* `shade`: a colour, and how much it hides. 0: a number Python would refuse, or nearly. */
static int shade(const sight *e, turned *t, const double *F, const double *ray, double z, double *c) {
    if (!t->look) return memcpy(c, F, 3 * sizeof *c), c[3] = 1, 1;
    if (!(z > 0)) return 0;
    if (!t->known) turn_to(e, t, F, ray);
    const double *n = t->n, *A = t->along, *L = t->light;
    double thin = t->look[4], pale = t->look[5], p = ray[0], q = ray[1], r = ray[2], turn[3] = {n[0], n[1], n[2]}, own[3];
    double x = e->x + p / z, y = e->y + q / z, up = e->up + r / z, far = sqrt(p * p + q * q + r * r);
    double px = 1 / (z * e->scale * sqrt(most(.02, fabs(p * n[0] + q * n[1] + r * n[2]) / far)));
    int lost = 0;
    if (!isfinite(x) || !isfinite(y) || !isfinite(up) || !isfinite(far) || !(far > 0) || !isfinite(px) || !(px > 0)) return 0;
    if (t->soft) {
        double i = x - t->soft[0], j = y - t->soft[1], k = up - t->soft[2];
        for (int m = 0; m < 3; m++) {
            const double *S = t->soft + 3 + 4 * m;
            turn[m] = t->known * S[0] + t->known * S[1] * i + t->known * S[2] * j + t->known * S[3] * k;
        }
        lit_along(e, turn, turn, thin, own), L = own;
    }
    if (t->what == LEAVES && px < .18) {
        double X = 3.2 * x, Y = 3.2 * y, Z = 3.2 * up, s = 1.1 * fade(.3, px);
        double w[3] = {turn[0] + s * (soft(X + Z * .7, Y + Z * .7, 0, &lost) - .5), turn[1] + s * (soft(Y + X * .7 + 9, Z + X * .7 + 9, 0, &lost) - .5), turn[2] + s * (soft(Z + Y * .7 + 17, X + Y * .7 + 17, 0, &lost) - .5)};
        lit_along(e, w, turn, thin, own), L = own;
    }
    memcpy(c, t->look + 1, 4 * sizeof *c);
    double u = x * A[0] + y * A[1], v = up * A[2];
    if (t->soft && t->what == TARP) u = x, v = y;
    else if (n[2] > .97) v = y * A[0] - x * A[1];
    made(t, c, x, y, up, u, v, px, &lost);
    for (int i = 0; i < 3; i++) {
        if (pale != 0) c[i] = c[i] + (255 - c[i]) * pale;
        c[i] *= L[i];
        c[i] = c[i] < 255 ? c[i] : 255;
        if (!isfinite(c[i])) return 0;
    }
    return !lost && isfinite(c[3]);
}

/* What a material is made of, or -1 when its `n` numbers do not hold together. */
static int looked(const double *l, int64_t n) {
    if (n < TOLD) return -1;
    for (int64_t i = 0; i < n; i++)
        if (!isfinite(l[i])) return -1;
    if (!(l[0] >= PLAIN && l[0] <= BRICKS)) return -1;
    int what = (int)l[0];
    const double *own = l + TOLD;
    n -= TOLD;
    if (what < LAYERS) return n ? -1 : what;
    if (what == STROKES) return n == 4 ? what : -1;
    if (what == PIECES) return n == 10 && own[1] > 0 && own[2] > 0 ? what : -1;
    if (n < 1 || !(own[0] >= 1 && own[0] <= 1000)) return -1;
    if (what == BRICKS) return n == 4 + 3 * (int64_t)own[0] ? what : -1;
    if (n != 4 + A_LAYER * (int64_t)own[0]) return -1;
    for (const double *L = own + 4; L < own + n; L += A_LAYER) {
        if (!(L[0] >= 0 && L[0] <= 5 && L[9] >= 0 && L[9] < 1e6 && L[15] >= 1 && L[15] <= 3)) return -1;
        for (int i = 2; i < 8; i++) /* what is divided by */
            if (!(L[i] > 0)) return -1;
    }
    return what;
}

/* The pixels of a picture in `out`, 3 for each, or a negative number. `ways`: the way of every 16th pixel, W / 16 + 1 for each row. `far` and `whose`: those of
   `quick_draw`. Each of the `faces` has a material (-1: none, its colour is in place of its numbers) and whether it is smooth in `made_of`, and A_FACE `numbers`: the way it
   faces, and how long that is; then, when it is smooth, its first corner, and which way it looks there and how much that changes along each axis.
   The numbers of material `m` are from `from[m]` to `from[m + 1]` in `looks`. */
int64_t quick_coloured(const sight *e, int W, int H, const double *ways, const double *far, const int32_t *whose, int32_t faces, const int32_t *made_of, const double *numbers,
                       int32_t materials, const int64_t *from, const double *looks, uint8_t *out) {
    if (W < 16 || H < 1 || W % 16 || W > 1 << 15 || H > 1 << 15 || faces < 1 || materials < 0 || from[0] != 0) return -1;
    int64_t N = (int64_t)W * H, done = -1;
    int *what = malloc(((size_t)materials + 1) * sizeof *what);
    turned *T = calloc((size_t)faces, sizeof *T);
    if (!what || !T) goto end;
    for (int32_t m = 0; m < materials; m++)
        if (from[m + 1] < from[m] || (what[m] = looked(looks + from[m], from[m + 1] - from[m])) < 0) goto end;
    for (int32_t f = 0; f < faces; f++) {
        int32_t m = made_of[2 * (int64_t)f];
        if (m < -1 || m >= materials) goto end;
        for (int i = 0; i < A_FACE; i++)
            if (!isfinite(numbers[A_FACE * (int64_t)f + i])) goto end;
        if (m < 0) continue;
        if (!(numbers[A_FACE * (int64_t)f + 3] > 0)) goto end;
        T[f].look = looks + from[m], T[f].what = what[m];
        if (made_of[2 * (int64_t)f + 1]) T[f].soft = numbers + A_FACE * (int64_t)f + 4;
    }
    for (int64_t i = 0; i < N; i++) {
        int x = (int)(i % W);
        const double *K = ways + 3 * (i / W * (W / 16 + 1) + x / 16);
        double k = x % 16 / 16., ray[3], c[4], g[4];
        for (int n = 0; n < 3; n++) ray[n] = K[n] + (K[3 + n] - K[n]) * k;
        int layers[3] = {0, 1, 2};
        if (!(far[2 * N + i] > far[N + i])) layers[1] = 2, layers[2] = 1; /* the farther first */
        for (int n = 0; n < 3; n++) {
            int64_t at = layers[n] * N + i;
            int32_t f = whose[at];
            if (f < 0 || f >= faces) goto end;
            if (n && !f) continue;
            if (!shade(e, T + f, numbers + A_FACE * (int64_t)f, ray, far[at], n ? g : c)) goto end;
            for (int m = 0; n && m < 3; m++) c[m] = g[m] * g[3] + c[m] * (1 - g[3]);
        }
        for (int m = 0; m < 3; m++) {
            if (!(c[m] > -1 && c[m] < 256)) goto end;
            out[3 * i + m] = (uint8_t)c[m];
        }
    }
    done = N;
end:
    free(what), free(T);
    return done;
}
