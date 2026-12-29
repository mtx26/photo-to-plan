"""What small things look like: a model is data, never code. each is made for one place, by an AI, and is in
its site file, under `things`. `things.json` names what the program draws by itself. A few plain shapes, in metres at the usual size of the thing: x to its right, y to its front, z up. The
model is then stretched to the outline and the height the plan tells, so that it never goes past them. See docs/design.md, "Models"."""
import functools
import itertools
import json
import marshal
import math
from pathlib import Path

from . import quick

MOST = 600  # triangles of one model: a garden has dozens, on a weak tablet
SOFT = " soft"  # after the kind of a face: the light passes softly from it to the next one
COPIES = 300  # of one shape, all its repeats together
SHAPES = {"box": "[length, width, height]; `top` [length, width] when its top is smaller or larger", "ball": "[length, width, height]", "lathe": "[[radius, z], ...], a profile turned around: a pot, a cone, a pillar",
          "bar": "[[x, y, z], ...], along these places, as thick as `r`, one radius or one for each", "plate": "[[x, y], ...], this form cut in a sheet as thick as `thick`",
          "cloth": "[[[x, y, z], ...], ...], rows of as many places each, one after the other: one skin through them all, without a line inside, seen from both sides: a tarp with its folds, a sail, a mound"}
KEYS = {"box": {"top"}, "ball": {"sides"}, "lathe": {"sides"}, "bar": {"r", "sides"}, "plate": {"thick"}, "cloth": set()}
COMMON = {"look", "at", "turn", "repeat", "mirror", "above", "smooth"}


def _num(v, low=-100, high=100):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and low <= v <= high


def _nums(v, n, low=-100, high=100):
    return isinstance(v, list) and len(v) == n and all(_num(q, low, high) for q in v)


def _list(v, least, n):
    return isinstance(v, list) and least <= len(v) <= 64 and all(_nums(q, n) for q in v)


def _once(work):
    """Worked out once for each model, however often it is asked: a plan holds hundreds of them and is read at every call. Only to be read."""
    kept = functools.lru_cache(maxsize=4000)(lambda data, more: work(marshal.loads(data), *more))
    return functools.wraps(work)(lambda model, *more: kept(_data(model), more))


_read = {}  # by identity, the models read from a file, and their bytes


def _data(model):
    had = _read.get(id(model))
    return had[1] if had else marshal.dumps(model, 2)  # ten times quicker than as JSON; the 2nd form is the same bytes for the same model, and 1, 1.0 and true stay three


def shared(models):
    """These models, read from a file: what is worked out of one is from now on found without going through it. They serve all who read the plan: never to be changed in place."""
    for m in models.values():
        if id(m) not in _read:
            _read[id(m)] = m, marshal.dumps(m, 2)  # itself too: as long as it is kept, no other has its identity
    for k in list(_read)[:-4000]:  # as many plans as there may be, nearly the same
        _read.pop(k, None)
    return models


@_once
def made_of(model):
    """The names of what its parts are made of, without their colours."""
    return frozenset(str(p.get("look", "")).partition(" #")[0] for p in model.get("parts", []))


@_once
def told(model):
    """A model as text, always the same for the same one."""
    return json.dumps(model, sort_keys=True)


@_once
def written(model):
    """A model as the site file holds it."""
    return json.dumps(model, ensure_ascii=False)


def own_colour(v):
    return isinstance(v, str) and len(v) == 7 and v[0] == "#" and all(c in "0123456789abcdefABCDEF" for c in v[1:])


@_once
def errors(model, looks):
    """What is wrong with a model, in words that tell how to right it. looks: the materials it may name."""
    if not isinstance(model, dict) or set(model) - {"en", "fr", "about", "look", "parts"} or not all(isinstance(model.get(k, ""), str) for k in ("en", "fr", "about")):
        return ["a model holds parts, and can hold en, fr (its name), about and look"]
    good = lambda v: isinstance(v, str) and (v in looks or own_colour(v[-7:]) and (len(v) == 7 or v[:-8] in looks and v[-8] == " "))
    out = [] if model.get("look", looks[0]) in looks else [f"look, what it is mostly made of, is one of {', '.join(looks)}"]
    if not isinstance(model.get("parts"), list) or not 1 <= len(model["parts"]) <= 64:
        return [*out, "parts is a list of 1 to 64 shapes"]
    for i, p in enumerate(model["parts"]):
        w = f"part {i + 1}"
        kind = [k for k in SHAPES if isinstance(p, dict) and k in p]
        if len(kind) != 1:
            out.append(f"{w}: holds one of {', '.join(SHAPES)}")
            continue
        k, v = kind[0], p[kind[0]]
        if wrong := set(p) - {k} - KEYS[k] - COMMON:
            out.append(f"{w}: a {k} does not take {', '.join(sorted(wrong))}")
        if not (_nums(v, 3, 0) if k in ("box", "ball") else _list(v, 2, 2) and all(q[0] >= 0 for q in v) if k == "lathe" else _list(v, 2, 3) if k == "bar" else _list(v, 3, 2) if k == "plate" else isinstance(v, list) and 2 <= len(v) <= 64 and all(_list(q, 2, 3) for q in v) and len(set(map(len, v))) == 1):
            out.append(f"{w}: {k} is {SHAPES[k]}")
        r = p.get("r", .02)
        if not (_num(r, .001) or k == "bar" and isinstance(v, list) and _nums(r, len(v), 0)):
            out.append(f"{w}: r is a radius of at least 0.001, or one for each place of the bar")
        if "top" in p and not _nums(p["top"], 2, 0) or not _num(p.get("thick", 1), .001):
            out.append(f"{w}: top is [length, width]; thick at least 0.001")
        if p.get("sides", 8) not in range(2 if k == "bar" else 3, 25):
            out.append(f"{w}: sides is 3 to 24; 2 for a bar that is flat, as a blade of grass")
        if "look" in p and not good(p["look"]):
            out.append(f"{w}: look is one of {', '.join(looks)}, a colour as #c04040, or both, a material in that colour: leaves #2f3b2c")
        if not _nums(p.get("at", [0, 0, 0]), 3) or not _nums(p.get("turn", [0, 0, 0]), 3, -360, 360):
            out.append(f"{w}: at is [x, y, z]; turn is [around x, around y, around z] in degrees")
        if p.get("mirror", "x") not in ("x", "y", "xy"):
            out.append(f"{w}: mirror is x, y or xy: the same again on the other side")
        if p.get("above") not in (None, False):
            out.append(f"{w}: above can only be false: left out of the thing seen from above, for what would hide the rest")
        if p.get("smooth", False) not in (True, False):
            out.append(f"{w}: smooth is true or false: whether the light passes softly from one of its faces to the next")
        R = _repeats(p)
        if any(isinstance(q, dict) and "places" in q for q in R):
            if len(R) > 1 or set(R[0]) != {"places"} or not isinstance(R[0]["places"], list) or not 1 <= len(R[0]["places"]) <= COPIES or not all(isinstance(q, list) and 3 <= len(q) <= 5 and _nums(q[:3], 3) and _nums(q[3:4], len(q[3:4]), -360, 360) and _nums(q[4:], len(q[4:]), .1, 4) for q in R[0]["places"]):
                out.append(f"{w}: repeat with places goes alone: a list of [x, y, z], each with its turn in degrees and its size (.1 to 4) after these if you like, {COPIES} at most")
        elif not all(isinstance(q, dict) and q.get("n") in range(1, COPIES + 1) and not set(q) - {"n", "step", "turn", "about", "size"} and _nums(q.get("step", [0, 0, 0]), 3) and _num(q.get("turn", 0), -360, 360) and _nums(q.get("about", [0, 0]), 2) and _num(q.get("size", 1), .1, 4) for q in R):
            out.append(f"{w}: repeat is {{n, step [x, y, z], turn (degrees around about [x, y]), size}}, or a list of them")
        elif math.prod(q["n"] for q in R) > COPIES:
            out.append(f"{w}: repeated more than {COPIES} times")
    if not out:
        N = [_count(p) for p in model["parts"]]  # before anything is repeated
        if sum(N) > MOST:
            out.append(f"{sum(N)} triangles, {MOST} at most: {sum(N) - MOST} to take off, by fewer sides, places or repeats. Its heaviest parts: {', '.join(f'the {i + 1} with {N[i]}' for i in sorted(range(len(N)), key=lambda i: -N[i])[:3])}")
        elif min(size(built(model))) < .001:
            out.append("it has no length, no width or no height")
        elif all("above" in p for p in model["parts"]):
            out.append("nothing is left to see from above")
    return out


def _repeats(p):
    R = p.get("repeat", [])
    return R if isinstance(R, list) else [R]


def _count(p):
    return sum(len(f) - 2 for f in _shape(p)[0]) * math.prod(q["n"] if "n" in q else len(q["places"]) for q in _repeats(p)) * 2 ** len(p.get("mirror", ""))


def count(model):
    """How many triangles a model is made of."""
    return sum(map(_count, model["parts"]))


def size(F):
    """[length, width, height] of what is built."""
    return [max(p[k] for *_, f in F for p in f) - min(p[k] for *_, f in F for p in f) for k in range(3)] if F else [0, 0, 0]


# --- the shapes, each as rings of places turning the same way, the outside on the right

def _joined(R):
    """The skin between rings, one after the other, closed at both ends."""
    flat = len(R[0]) == 2  # a ribbon: one side is enough, both are drawn
    F = [[A[i - 1], A[i], B[i], B[i - 1]] for A, B in zip(R, R[1:]) for i in range(flat, len(A))] + ([] if flat else [R[0][::-1], R[-1]])
    F = [[p for i, p in enumerate(f) if math.dist(p, f[i - 1]) > 1e-6] for f in F]  # a ring closed to a point leaves triangles
    return [f for f in F if len(f) > 2]


def _round(r, z, n):
    return [[r * math.cos(a), r * math.sin(a), z] for i in range(n) for a in [2 * math.pi * (i + .5) / n]]


def _bar(P, R, n):
    D = [[b - a for a, b in zip(P[max(0, i - 1)], P[min(len(P) - 1, i + 1)])] for i in range(len(P))]
    D = [[v / (math.hypot(*d) or 1) for v in d] for d in D]
    k = min(range(3), key=lambda k: max(abs(d[k]) for d in D))  # the axis it goes least along: the bar does not twist on its way
    rings = []
    for p, d, r in zip(P, D, R):
        u = [(j == k) - d[k] * d[j] for j in range(3)]
        m = math.hypot(*u) or 1
        u = [v / m for v in u]
        v = [d[1] * u[2] - d[2] * u[1], d[2] * u[0] - d[0] * u[2], d[0] * u[1] - d[1] * u[0]]
        turn = 0 if n == 2 else .5
        q = r * math.sqrt(2) if n == 4 else r  # a square one is as thick as it says
        rings.append([[p[j] + q * (math.cos(a) * u[j] + math.sin(a) * v[j]) for j in range(3)] for i in range(n) for a in [2 * math.pi * (i + turn) / n]])
    return _joined(rings)


def _shape(p):
    """The faces of one shape where it is written, and whether its sides are round."""
    n = p.get("sides", 8)
    if "box" in p:
        l, w, h = p["box"]
        ring = lambda l, w, z: [[i * l / 2, j * w / 2, z] for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        return _joined([ring(l, w, 0), ring(*p.get("top", (l, w)), h)]), "wall"
    if "ball" in p:
        l, w, h = p["ball"]
        m = max(2, n // 2)
        return _joined([[[x * l / 2, y * w / 2, z] for x, y, z in _round(math.sin(math.pi * i / m), h * (1 - math.cos(math.pi * i / m)) / 2, n)] for i in range(m + 1)]), "curve"
    if "lathe" in p:
        return _joined([_round(r, z, n) for r, z in p["lathe"]]), "wall" if n < 5 else "curve"
    if "bar" in p:
        n, r = p.get("sides", 4), p.get("r", .02)
        return _bar(p["bar"], r if isinstance(r, list) else [r] * len(p["bar"]), n), "wall" if n == 4 else "curve"
    if "cloth" in p:
        R = p["cloth"]
        F = [f for A, B in zip(R, R[1:]) for i in range(len(A) - 1) for f in ([A[i], A[i + 1], B[i + 1]], [A[i], B[i + 1], B[i]]) if len({tuple(q) for q in f}) == 3]
        up = sum((b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1]) for a, b, c in F) >= 0  # seen from above whichever way its rows go
        return F if up else [f[::-1] for f in F], "curve"
    P = p["plate"]
    P = P if sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(P, P[1:] + P[:1])) > 0 else P[::-1]
    return _joined([[[*q, z] for q in P] for z in (0, p.get("thick", .02))]), "wall"


@functools.lru_cache(4096)
def _way(a):
    return math.cos(math.radians(a)), math.sin(math.radians(a))


def _spun(p, a, i, j):
    if not a:  # most are not turned
        return p
    p = list(p)
    c, s = _way(a)
    p[i], p[j] = p[i] * c - p[j] * s, p[i] * s + p[j] * c
    return p


def built(model, own="wood"):
    """The faces of a model, in its own metres: [(kind, look, ring of places)], the kind of a smooth part followed by `SOFT`. own: what the thing itself is made of, for the shapes that say nothing else."""
    out = []
    for p in model["parts"]:
        F, kind = _shape(p)
        x, y, z = p.get("turn", (0, 0, 0))
        at = p.get("at", (0, 0, 0))
        if x or y or z:
            F = [[_spun(_spun(_spun(q, x, 1, 2), y, 2, 0), z, 0, 1) for q in f] for f in F]
        F = [[[q[0] + at[0], q[1] + at[1], q[2] + at[2]] for q in f] for f in F]
        for r in _repeats(p):
            if "places" in r:
                F = [[(lambda v: [a * (q[4:] or [1])[0] + b for a, b in zip(v, q)])(_spun(v, (q[3:] or [0])[0], 0, 1)) for v in f] for q in r["places"] for f in F]
                continue
            (cx, cy), copies = r.get("about", (0, 0)), []
            for i in range(r["n"]):  # what is the same for a whole copy is worked out once: a model has thousands of corners
                (c, s), k, (dx, dy, dz) = _way(r.get("turn", 0) * i), r.get("size", 1) ** i, [v * i for v in r.get("step", (0, 0, 0))]
                copies += [[[cx + (u * c - v * s) * k + dx, cy + (u * s + v * c) * k + dy, w * k + dz] for u, v, w in ((x - cx, y - cy, z) for x, y, z in f)] for f in F]
            F = copies
        for k in p.get("mirror", ""):
            F = F + [[[-v if j == "xy".index(k) else v for j, v in enumerate(q)] for q in f[::-1]] for f in F]
        out += [(kind + SOFT * bool(p.get("smooth")), p.get("look", own), f) for f in F]
    return out


# --- where the plan puts it

def frame(shape, P, long, front=None):
    """The place of a model in an outline: its middle, its direction x as an angle, its length and its width. Its front looks to `front`
    when that is told, as near as the sides allow; else its longer side goes along the longer one. drawing.js does the same."""
    a = shape.get("angle_deg", 0) if shape["form"] != "points" else (lambda s: math.degrees(math.atan2(s[1][1] - s[0][1], s[1][0] - s[0][0])))(max(zip(P, P[1:] + P[:1]), key=lambda s: round(math.dist(*s), 3)))
    c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
    U, V = [p[0] * c + p[1] * s for p in P], [p[1] * c - p[0] * s for p in P]
    u, v, l, w = (min(U) + max(U)) / 2, (min(V) + max(V)) / 2, max(U) - min(U), max(V) - min(V)
    k = int((long and w > l * 1.05) or (not long and l > w * 1.05)) if front is None else round((front - 90 - a) / 90) % 4
    return [u * c - v * s, u * s + v * c], a + 90 * k, *((w, l) if k % 2 else (l, w))


def _fit(P, c, Q):
    """How much smaller around `c` these places must be to stay inside the outline: 1 when they already are."""
    least = 1
    for x, y in Q:
        dx, dy = x - c[0], y - c[1]
        for a, b in zip(P, P[1:] + P[:1]):
            ex, ey = b[0] - a[0], b[1] - a[1]
            det = dx * ey - dy * ex
            if abs(det) > 1e-12:
                t, q = ((a[0] - c[0]) * ey - (a[1] - c[1]) * ex) / det, ((a[0] - c[0]) * dy - (a[1] - c[1]) * dx) / det
                if t > 1e-9 and -1e-9 <= q <= 1 + 1e-9:
                    least = min(least, t)
    return least


def _put(F, shape, P, front):
    """Where these faces go in an outline: their lowest and highest corner, then the middle, the direction (its cosine and sine), the length and the width they get."""
    Q = [p for *_, f in F for p in f]
    lo, hi = ([f(L) for L in zip(*Q)] for f in (min, max))
    c, a, l, w = frame(shape, P, hi[0] - lo[0] >= hi[1] - lo[1], front)
    return lo, hi, c, math.cos(math.radians(a)), math.sin(math.radians(a)), l, w


def _laid(F, shape, P, front):
    """These faces in an outline: what gives the place of a point, the lowest and the highest corner, and the length, the width and how much smaller."""
    lo, hi, c, cos, sin, l, w = _put(F, shape, P, front)
    unit = lambda p: [(p[0] - (lo[0] + hi[0]) / 2) / (hi[0] - lo[0]) * l, (p[1] - (lo[1] + hi[1]) / 2) / (hi[1] - lo[1]) * w]
    turned = lambda x, y: (c[0] + x * cos - y * sin, c[1] + x * sin + y * cos)
    s = _fit(P, c, {turned(*unit(p)) for *_, f in F for p in f})
    return lambda p: turned(*(v * s for v in unit(p))), lo, hi, (l * s, w * s, s)


def fits(model, shape, P, front=None):
    """The [length, width] a model gets in an outline, and how much smaller it was made to stay inside (1: not at all)."""
    return _laid(built(model), shape, P, front)[3]


def stood(model, shape, P, low, high, ground, look, front=None):
    """The model on the plan: [(kind, face, look)], inside the outline, from the ground to its height."""
    F = built(model, look)
    if quick.LIB:
        lo, hi, c, *more = _put(F, shape, P, front)
        if Q := quick.stand([p for *_, f in F for p in f], P, *lo, *hi, *c, *more, low, high):
            return [(k, [[x, y, z if z == z else ground(x, y)] for x, y, z in itertools.islice(Q, len(f))], m) for k, m, f in F]
    place, lo, hi, _ = _laid(F, shape, P, front)

    def at(p):
        x, y = place(p)
        z = (p[2] - lo[2]) / (hi[2] - lo[2])
        return [x, y, low + (high - low) * z if z > 1e-6 else ground(x, y)]
    return [(k, [at(p) for p in f], m) for k, m, f in F]


@_once
def usual(model):
    """Its [length, width, height] in metres, as it was made."""
    return model.get("size") or [max(.01, round(v, 2)) for v in size(built(model))]  # a sheet laid flat too: a thing without any height is not drawn


@_once
def view(model):
    """The model from right above, for the plan drawn in detail: its size, and what is seen from the lowest to the highest, [look or null for that
    of the thing, how it is lit from -1 to 1, whether its edges are drawn, rings of places from -1 to 1]."""
    F = built(model, None)
    lo, hi = ([f(p[k] for *_, g in F for p in g) for k in (0, 1)] for f in (min, max))
    out = []
    if any("above" in p for p in model["parts"]):
        F = built({"parts": [p for p in model["parts"] if "above" not in p]}, None)
    for kind, look, f in sorted(F, key=lambda q: min(p[2] for p in q[2])):
        n = [sum((a[i] - b[i]) * (a[j] + b[j]) for a, b in zip(f, f[1:] + f[:1])) for i, j in ((1, 2), (2, 0), (0, 1))]
        m = math.hypot(*n) or 1
        if n[2] / m < .08:
            continue
        lit = round(-(.55 * n[0] + .83 * n[1]) / m * 4) / 4  # as the slopes of a roof
        ring = [[round(2 * (p[k] - lo[k]) / (hi[k] - lo[k]) - 1, 3) for k in (0, 1)] for p in f]
        if out and out[-1][:3] == [look, lit, kind == "wall"]:
            out[-1][3].append(ring)
        else:
            out.append([look, lit, kind == "wall", [ring]])
    return {"size": [round(b - a, 3) for a, b in zip(lo, hi)], "seen": out}


THINGS, FORMER = (json.loads(Path(__file__).with_name(k + ".json").read_text(encoding="utf-8")) for k in ("things", "former"))


def kept(site):
    """A plan drawn when the tool had models of its own keeps those it uses: they are now among its own."""
    own = site.get("things", {}) if isinstance(site, dict) else None
    used = {n for e in site.get("elements", []) if isinstance(e, dict) and isinstance(n := e.get("thing"), str) and n in FORMER and n not in own} if isinstance(own, dict) and isinstance(site.get("elements", []), list) else ()
    return {**site, "things": {**own, **{n: FORMER[n] for n in FORMER if n in used}}} if used else site


def of(site, name):
    """The model of this name, None when the program draws it by itself, or does not know it."""
    m = site.get("things", {}).get(name) or THINGS.get(name)
    return m if m and "parts" in m else None


def views(site=None):
    """What drawing.js needs of every model: {name: its view}."""
    from . import materials  # it takes what checks a number from here
    return {k: view(materials.plain(site or {}, m)) for k, m in {**THINGS, **(site or {}).get("things", {})}.items() if "parts" in m}
