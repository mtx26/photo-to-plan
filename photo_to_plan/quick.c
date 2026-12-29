/* What `seen` of beside.py works out before the colours, a hundred times sooner: the faces put in place as a perfect lens shows them,
   that picture bent to the lens of the photo, the pixels of each thing counted, the wires and the lines. It is the Python there, sum for sum and in the same
   order, so that a picture is the same to the byte: change both together (tests/test_quick.py draws with both). quick.py calls it.

   cc -O2 -ffp-contract=off -shared -fPIC photo_to_plan/quick.c -o photo_to_plan/_quick.so -lm

   `-ffp-contract=off`: a product and a sum made in one go are rounded once, not twice as in Python.
   What Python would refuse (a number that is not finite) or what does not hold together gives a negative answer: Python then draws. */
#include <float.h>
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#if FLT_EVAL_METHOD != 0
#error "sums are not made in 64 bits here: they would not be those of Python"
#endif

#define VERSION 2 /* of what is passed between quick.py and here: a part built from an older file is not used */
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
   Modules/mathmodule.c of CPython (3.11 and later), for two finite numbers. */
double quick_hypot(double x, double y) {
    x = fabs(x), y = fabs(y);
    double most = x > y ? x : y, sum = 1, one = 0, two = 0, v[2] = {x, y}, hi, lo, t, h;
    int e;
    if (most == 0 || isinf(most)) return most;
    frexp(most, &e);
    if (e < -1023) return DBL_MIN * quick_hypot(x / DBL_MIN, y / DBL_MIN);
    double scale = ldexp(1, -e);
    for (int i = 0; i < 2; i++) {
        t = v[i] * scale;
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
