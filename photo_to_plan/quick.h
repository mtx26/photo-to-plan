/* What quick.c, adjust.c, faces.c and places.c share: sums that come out as those of Python. */
#include <math.h>
#include <stdint.h>

extern int quick_makes_up; /* `sum` of Python 3.12 and later makes up for what each sum of two numbers loses */

double quick_norm(const double *v, int n); /* `math.hypot` of up to three numbers */
double quick_hypot(double x, double y);

typedef struct { double all, lost; } sum;

static inline void add(sum *s, double x) {
    double t = s->all + x;
    if (quick_makes_up) s->lost += fabs(s->all) >= fabs(x) ? (s->all - t) + x : (x - t) + s->all;
    s->all = t;
}
static inline double total(sum s) { return s.lost != 0 && isfinite(s.lost) ? s.all + s.lost : s.all; }

static inline int finite_all(const double *v, int64_t n) {
    for (int64_t i = 0; i < n; i++) if (!isfinite(v[i])) return 0;
    return 1;
}
