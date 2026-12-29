/* What `seen` of beside.py works out before the colours, a hundred times sooner: the faces put in place as a perfect lens shows them,
   that picture bent to the lens of the photo, and the pixels of each thing counted. It is the Python there, sum for sum and in the same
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

#define VERSION 1 /* of what is passed between quick.py and here: a part built from an older file is not used */
#define LEAST .05 /* metres before the lens, under which `on` gives no place */

typedef struct { /* in the order of quick.py */
    double x, y, up, focal, cos, sin, fwd[3], right[2], down[3]; /* the eye */
    double left, top, k;                                         /* the picture of the perfect lens */
    double close, limit;
} view;

typedef struct { double x, y, z, far; } spot; /* in that picture, the inverse of how far, and how far */

typedef struct { int32_t thing; } face;

typedef struct { /* a piece, as `flat` of quick.py makes it */
    int64_t n, groups, triangles, lines;
    const double *ends, *corners;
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
    const double *colour = o->corners + 3 * o->n;
    o->group = (const int32_t *)(colour + 3 * o->groups), o->triangle = o->group + 4 * o->groups;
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

/* One face in place: 1 when it has a row there, 0 when it has none, -1 when not finite. `f` is its number. */
static int put(spot a, spot b, spot c, int W, int H, layer L, int32_t f) {
    double y0 = ceil(a.y - .5), y1 = ceil(c.y - .5);
    if (y0 == y1 || (a.x < 0 && b.x < 0 && c.x < 0) || (a.x > W && b.x > W && c.x > W)) return 0;
    double area = (b.x - a.x) * (c.y - a.y) - (c.x - a.x) * (b.y - a.y);
    if (-1e-9 < area && area < 1e-9) return 0;
    double across = ((b.z - a.z) * (c.y - a.y) - (c.z - a.z) * (b.y - a.y)) / area;
    double down = ((b.x - a.x) * (c.z - a.z) - (c.x - a.x) * (b.z - a.z)) / area;
    double lng = (c.x - a.x) / (c.y - a.y), first = b.y > a.y ? (b.x - a.x) / (b.y - a.y) : 0, last = c.y > b.y ? (c.x - b.x) / (c.y - b.y) : 0;
    int drawn = 0;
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

/* The pixels of each of the `things` in `count`, and in `order` which they are, as they come: how many those are, or a negative number.
   `grid`: with a lens that bends, where every 16th pixel of the photo (W x H) is in the picture of the perfect one (W_ x H_), or none. */
int64_t quick_draw(const view *v, int W_, int H_, int W, int H, int64_t pieces, const uint8_t *const *data, const int64_t *size,
                   const int32_t *thing, int32_t things, const double *grid, double *count, int32_t *order) {
    if (W_ < 1 || H_ < 1 || W < 1 || H < 1 || W_ > 1 << 15 || H_ > 1 << 15 || W > 1 << 15 || H > 1 << 15 || (grid ? W % 16 : W != W_ || H != H_)) return -1;
    int64_t pixels = (int64_t)W_ * H_, shown = (int64_t)W * H, told = -1, faces = 1, room = 0, spots = 0;
    layer raw[3] = {{0}}, out[3] = {{0}}; /* plain, clear, cloudy: before the lens, and after */
    face *F = NULL;
    spot *C = NULL;
    if (!grow(&F, &room, 1, sizeof *F)) goto end;
    F[0].thing = -1;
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
        const int32_t *t = o.triangle;
        for (int64_t g = 0; g < o.groups; g++) {
            const int32_t *G = o.group + 4 * g;
            for (int32_t j = 0; j < G[2]; j++, t += 3) {
                spot fan[4] = {C[t[0]], C[t[1]], C[t[2]]};
                int m = 3;
                if (fan[0].far < v->close || fan[1].far < v->close || fan[2].far < v->close) {
                    const double *P[3] = {o.corners + 3 * (int64_t)t[0], o.corners + 3 * (int64_t)t[1], o.corners + 3 * (int64_t)t[2]};
                    double far[3] = {fan[0].far, fan[1].far, fan[2].far};
                    if ((m = cut(v, 3, P, far, fan)) < 0) goto end;
                }
                for (int i = 1; i < m - 1; i++) {
                    spot a = fan[0], b = fan[i], c = fan[i + 1], s;
                    if (a.y > b.y) s = a, a = b, b = s;
                    if (b.y > c.y) {
                        s = b, b = c, c = s;
                        if (a.y > b.y) s = a, a = b, b = s;
                    }
                    if (c.y < 0 || a.y > H_) continue;
                    if (faces == INT32_MAX || !grow(&F, &room, faces + 1, sizeof *F)) goto end;
                    int drawn = put(a, b, c, W_, H_, raw[G[0]], (int32_t)faces);
                    if (drawn < 0) goto end;
                    if (drawn) F[faces++].thing = thing[n];
                }
            }
        }
    }

    if (!grid) memcpy(out, raw, sizeof raw), memset(raw, 0, sizeof raw);
    else { /* each pixel of the photo takes what is there in the picture of the perfect lens */
        for (int i = 0; i < 3; i++)
            if (!(out[i].far = malloc((size_t)shown * sizeof(double))) || !(out[i].whose = malloc((size_t)shown * sizeof(int32_t)))) goto end;
        int64_t at = 0;
        for (int y = 0; y < H; y++, grid += 2)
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
    for (int32_t i = 0; i < things; i++) count[i] = 0;
    for (int n = 0; n < 3; n++)
        for (int64_t i = 0; i < shown; i++) {
            int32_t f = out[n].whose[i];
            if (f && n && out[n].far[i] <= out[0].far[i]) f = out[n].whose[i] = 0; /* what a plain face hides */
            if (F[f].thing >= 0 && !count[F[f].thing]++) order[told++] = F[f].thing;
        }
end:
    for (int i = 0; i < 3; i++) free(raw[i].far), free(raw[i].whose), free(out[i].far), free(out[i].whose);
    free(F), free(C);
    return told;
}
