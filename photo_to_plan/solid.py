"""The plan in height: how tall each thing drawn stands, read in the photos already placed, and its shape in 3D.

One way to say it for everything: a thing is its outline on the plan, from the ground, or from an underside when it is carried,
up to a top that is flat, has one slope or two (`FORMS`). What is kept is what was clicked, in `SITE.photos/solids.json`: the
heights are worked out again from the photos as they are placed now. The plan itself never changes.
"""
import copy
import itertools
import json
import marshal
import math
import os
import statistics
from functools import cached_property, lru_cache

from . import net, photos, quick
from . import site as sitefile
from .walk import core, inside, near, outline

FORMS = ("flat", "lean", "gable", "hip", "round")
# what was seen of a thing and changes how it is drawn: posts under a roof, walls of glass, a top rounded along it, only its frame (beams, hoops), braces from the posts to the roof
FLAGS = ("posts", "glass", "round_top", "open", "braces")
SEEN = ("brick", "slats")  # materials told by the photos that the plan has no use for
OWN = (*(k for k in sitefile.LOOKS if k != "invisible"), *SEEN)  # what stands is seen: a thing that is not is drawn so, not raised so
OPENINGS = ("window", "door", "gate", "skylight")  # on a wall, the last one on a roof: told by two opposite corners
WHAT = ("top", "low", "high", "under", "sides", "foot", *OPENINGS)  # top: of what is flat; low, high: the lower and the upper edge of a sloping one
PAIRS = ("sides", *OPENINGS)  # what takes two clicks in one photo
LOOKS = ("look", "cover", "back_deg", "stack", "deep_m", "bed_m", "bars", "bricks", "joint", "cover_colour", "panels_colour", "panels_joint", "panels_joint_m", "frames_colour", "bed_look", "bed_colour", "carries", "edge_colour", "cover_material")  # what it is made of, what covers its roof, which way the back of a chair is, how many are stacked, how far below the ground its water is, how deep that water is, where the bars of its walls of glass stand, the colours of its bricks, of what joins them, of its roof, of the solar panels on it and of its frames, what the banks and the bed of its water are made of and their colour, what stands on it though it goes beyond its edge, the colour of that edge, the material of this plan its roof is made of
SHARE = .7  # of the places where the ground is known, those that its margin must hold for
AGREED = 8  # second readings needed before the photos are believed better, or not, than their marks say
TALLEST = 50  # metres: a height beyond is a wrong click or a slip, as for the heights of a plan
ASIDE = .5  # metres: the edge of a roof goes that far beyond the walls drawn; a click farther beside a thing is on something else
FOLLOWS = .25  # metres between two places where the edge of a slab that is level with the ground is held to it
EDGE = .02  # metres: what goes less beyond a slab is on it
BEDS = tuple(k for k in sitefile.LOOKS if k not in ("invisible", "water"))
NO_SLAB = ("water", "steps", "invisible")  # grounds that take no level of their own
STANDS = ("enclosed", "line", "closed", "go_around", "covered", "movable")  # what has a height; the ground is drawn as it lies


# --- what is kept

def path(site_path):
    return os.path.join(photos.folder(site_path), "solids.json")


def errors(L):
    if not isinstance(L, list) or not all(isinstance(o, dict) for o in L):
        return ["the heights are not a list"]
    return [m for o in L for m in _wrong(marshal.dumps(o, 2))]


@lru_cache(1 << 12)
def _wrong(data):  # of one height, told by its bytes: all are looked at again at each call, and one or two have changed
    num, point, out, o = sitefile._num, sitefile._point, [], marshal.loads(data)
    w = f"height of {o.get('id')}"
    if not isinstance(o.get("id"), str) or not isinstance(o.get("part", ""), str) or set(o) - {"id", "part", "plan", "form", "ridge", "flat", *FLAGS, *LOOKS, "shape", "reads"}:
        out.append(f"{w}: needs an id; can hold part, plan, form, ridge, flat, {', '.join((*FLAGS, *LOOKS))}, shape and reads")
        return out
    if o.get("form", "flat") not in FORMS or o.get("ridge", "long") not in ("long", "short") or any(o.get(k, True) is not True for k in ("flat", *FLAGS)):
        out.append(f"{w}: form is {', '.join(FORMS)}; ridge long or short; flat, {', '.join(FLAGS)} can only be true")
    if o.get("look", "wood") not in OWN or o.get("cover", "tarp") not in sitefile.COVERS or not num(o.get("back_deg", 0)) or o.get("stack", 2) not in range(2, 21) or not num(o.get("deep_m", 1)) or not 0 < o.get("deep_m", 1) <= TALLEST or not num(o.get("bed_m", 1)) or not 0 < o.get("bed_m", 1) <= TALLEST or not num(o.get("panels_joint_m", .01)) or not .002 <= o.get("panels_joint_m", .01) <= .2 or not isinstance(o.get("plan", ""), str) or not isinstance(o.get("cover_material", ""), str) or not isinstance(o.get("bars", []), list) or not all(map(point, o.get("bars", []))) or not isinstance(o.get("bricks", []), list) or len(o.get("bricks", [])) > 3 or not all(map(sitefile.own_colour, [*o.get("bricks", []), *(o.get(k, "#000000") for k in ("joint", "cover_colour", "panels_colour", "panels_joint", "frames_colour", "bed_colour", "edge_colour"))])) or o.get("bed_look", "earth") not in BEDS or not isinstance(o.get("carries", []), list) or not all(isinstance(i, str) for i in o.get("carries", [])):
        out.append(f"{w}: look is {', '.join(OWN)}; cover {', '.join(sitefile.COVERS)}; back_deg an angle; stack 2 to 20; deep_m and bed_m above 0; bars places [x, y]; bricks up to 3 colours as #a0563c, joint, cover_colour, panels_colour, panels_joint, frames_colour, bed_colour and edge_colour one; bed_look {', '.join(BEDS)}; carries identifiers; panels_joint_m 0.002 to 0.2; plan and cover_material a name")
    if "shape" in o:
        out += [f"{w}: {m}" for m in sitefile._shape(o["shape"])]
    for r in o.get("reads", []) if isinstance(o.get("reads", []), list) else [None]:
        if not isinstance(r, dict) or r.get("what") not in WHAT or set(r) - {"what", "photo", "image", "at", "metres", "sure_m", "px", "panes", "inset_m", "colour", "frame_colour"} or not (
                num(r.get("metres")) and 0 <= r["metres"] <= TALLEST if "metres" in r else isinstance(r.get("photo"), str) and (point(r.get("image")) if r["what"] not in PAIRS else isinstance(r.get("image"), list) and len(r["image"]) == 2 and all(map(point, r["image"])))
        ) or r["what"] in OPENINGS and "metres" in r or {"colour", "frame_colour"} & set(r) and not (r["what"] in OPENINGS and all(sitefile.own_colour(r[k]) for k in ("colour", "frame_colour") if k in r)) or "panes" in r and not (r["what"] in OPENINGS and isinstance(r["panes"], list) and len(r["panes"]) == 2 and all(type(v) is int and 1 <= v <= 12 for v in r["panes"])) or "inset_m" in r and not (r["what"] in OPENINGS and r["what"] != "skylight" and num(r["inset_m"]) and 0 <= r["inset_m"] <= 1) or "at" in r and not point(r["at"]) or not all(num(r[k]) and r[k] > 0 for k in ("sure_m", "px") if k in r):
            out.append(f"{w}: a reading needs what ({', '.join(WHAT)}) and a photo with the pixel clicked, or metres above the ground (0 to {TALLEST}); inset_m, 0 to 1, is of a window, a door or a gate")
    return out


LATER = ("panels_joint", "panels_joint_m", "cover_material")  # what older versions refuse: kept apart, so that they still open the plan. An option added to LOOKS goes here too; `inset_m` of a click is kept there as well


def text(L):
    return "[\n " + ",\n ".join(json.dumps(o, ensure_ascii=False) for o in L) + "\n]\n" if L else "[]\n"


_whose = lambda o: tuple(o.get(k) for k in ("id", "part", "plan"))


def apart(L):
    """The heights as any version reads them, and what `whole` puts back."""
    plain, later = [], []
    for o in L:
        deep = [r for r in o.get("reads", []) if "inset_m" in r]
        plain.append({**{k: v for k, v in o.items() if k not in LATER}, **({"reads": [{k: v for k, v in r.items() if k != "inset_m"} for r in o["reads"]]} if deep else {})})
        if deep or set(LATER) & set(o):
            later.append({**{k: v for k, v in o.items() if k in ("id", "part", "plan", *LATER)}, **({"insets": [{k: r[k] for k in ("what", "photo", "image", "inset_m")} for r in deep]} if deep else {})})
    return plain, later


def whole(L, later):
    more = {_whose(o): o for o in later}

    def one(o, had):
        deep = {repr([r[k] for k in ("what", "photo", "image")]): r["inset_m"] for r in had.get("insets", [])}
        reads = lambda: [{**r, "inset_m": deep[i]} if (i := repr([r.get(k) for k in ("what", "photo", "image")])) in deep else r for r in o["reads"]]
        return {**o, **{k: had[k] for k in LATER if k in had}, **({"reads": reads()} if deep and "reads" in o else {})}
    return [one(o, more[_whose(o)]) if _whose(o) in more else o for o in L]


def raw(file):
    """The heights as they are on the disk, not checked."""
    read = lambda p: json.loads(sitefile._read(p) or "[]")
    return whole(read(file), read(os.path.join(os.path.dirname(file), "later.json")))


def load(site_path):
    L = raw(path(site_path))
    if e := errors(L):
        raise ValueError("; ".join(e))
    return L


def save(site_path, L):
    if e := errors(L):
        raise ValueError("; ".join(e))
    os.makedirs(photos.folder(site_path), exist_ok=True)
    L, later = apart(L)
    sitefile.aside(os.path.join(photos.folder(site_path), "later.json"), later)
    sitefile.write(path(site_path), text(L))


# --- the shape on the plan

def slender(t):
    """A trunk or a post: its height is read over its middle, whatever the side it is seen from."""
    P = t["points"]
    return t["does"] in ("closed", "go_around") and 2 * core(P)[1] < .45 and max(math.dist(a, b) for a in P for b in P) < .8


def _axes(P):
    """The two directions of an outline, that of its longest edge first."""
    a, b = max(zip(P, P[1:] + P[:1]), key=lambda s: math.dist(*s))
    l = math.dist(a, b) or 1
    u = ((b[0] - a[0]) / l, (b[1] - a[1]) / l)
    return u, (-u[1], u[0])


def _along(P, u):
    T = [p[0] * u[0] + p[1] * u[1] for p in P]
    return min(T), max(T)


def wings(P, close=.6):
    """An outline as four-cornered parts, each as large as it goes: one for a plain house, two that overlap for an L. Their roofs
    then meet as real ones do. An outline that is not square is held by the rectangle around it."""
    if len(P) == 4:
        return [[list(p) for p in P]]
    u, v = _axes(P)
    flat = [(p[0] * u[0] + p[1] * u[1], p[0] * v[0] + p[1] * v[1]) for p in P]

    def steps(k):
        out = []
        for t in sorted(p[k] for p in flat):
            if not out or t - out[-1][-1] > close:
                out.append([])
            out[-1].append(t)
        return [sum(g) / len(g) for g in out]
    X, Y = steps(0), steps(1)
    if len(X) * len(Y) > 100:  # no building of a few wings: its rectangle will do
        X, Y = ([L[0], L[-1]] for L in (X, Y))
        return [[[round(x * u[k] + y * v[k], 3) for k in (0, 1)] for x, y in ((X[0], Y[0]), (X[1], Y[0]), (X[1], Y[1]), (X[0], Y[1]))]]
    full = {(i, j) for i in range(len(X) - 1) for j in range(len(Y) - 1) if inside(flat, (X[i] + X[i + 1]) / 2, (Y[j] + Y[j + 1]) / 2)}
    whole = [(a, b, c, d) for a in range(len(X)) for b in range(a + 1, len(X)) for c in range(len(Y)) for d in range(c + 1, len(Y)) if all((i, j) in full for i in range(a, b) for j in range(c, d))]
    whole = [r for r in whole if not any(q != r and q[0] <= r[0] and q[1] >= r[1] and q[2] <= r[2] and q[3] >= r[3] for q in whole)]
    if not whole or len(whole) > 4:
        whole = [(0, len(X) - 1, 0, len(Y) - 1)]
    corner = lambda x, y: next((list(p) for p, f in zip(P, flat) if math.dist(f, (x, y)) < close), [round(x * u[k] + y * v[k], 3) for k in (0, 1)])
    return [[corner(X[a], Y[c]), corner(X[b], Y[c]), corner(X[b], Y[d]), corner(X[a], Y[d])] for a, b, c, d in whole]


def _turned(Q, way):
    """The corners of a wing told so that its ridge goes along the first edge: its long side, or its short one."""
    long = math.dist(Q[0], Q[1]) + math.dist(Q[2], Q[3]) >= math.dist(Q[1], Q[2]) + math.dist(Q[3], Q[0])
    return Q if long == (way == "long") else Q[1:] + Q[:1]


def _area(P):
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(P, P[1:] + P[:1])) / 2


def _mid(a, b, t=.5):
    return [a[k] + (b[k] - a[k]) * t for k in (0, 1)]


def _ridge(Q, form):
    """The two ends of the ridge of a wing turned by `_turned`."""
    a, b = _mid(Q[3], Q[0]), _mid(Q[1], Q[2])
    if form != "hip":
        return a, b
    t = min(.5, (math.dist(Q[1], Q[2]) / 2) / (math.dist(a, b) or 1))
    return _mid(a, b, t), _mid(b, a, t)


# --- the ground

def _cross(p, q, a, b):
    """Whether p-q goes over a-b, its ends a little inside: what stands on a wall is on both sides of it."""
    if max(p[0], q[0]) < min(a[0], b[0]) or max(a[0], b[0]) < min(p[0], q[0]) or max(p[1], q[1]) < min(a[1], b[1]) or max(a[1], b[1]) < min(p[1], q[1]):
        return False  # beside it, as nearly all walls are: asked millions of times for one plan
    side = lambda a, b, p: (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
    p, q = _mid(p, q, .02), _mid(p, q, .98)
    return side(a, b, p) * side(a, b, q) < 0 and side(p, q, a) * side(p, q, b) < 0


def _sane(points, walls, near=5, step=.4, slope=.3):
    """These places without those that no ground explains: a top clicked for a foot stands a metre above the four marks beside it. The
    worst goes first, and the others are judged again without it."""
    points = list(points)
    while len(points) > near:
        def off(p):
            L = sorted((d, q[2]) for q in points if q is not p and (d := math.dist(p[:2], q[:2])) < 4 and not any(_cross(p, q, a, b) for a, b in walls))[:near]
            return abs(p[2] - sorted(z for _, z in L)[len(L) // 2]) - step - slope * L[len(L) // 2][0] if len(L) > 2 else -1
        worst = max(points, key=off)
        if off(worst) <= 0:
            break
        points.remove(worst)
    return points


def ground(points, walls=(), near=8):
    """The height of the ground anywhere, from the places where it is known: [x, y, z]. Closer to them than `photos.relief`, which only
    has to be smooth: here things stand on it. A wall may hold the ground of one side: what is known beyond one tells little."""
    return _ground(_fixed(points), _fixed(walls), near)


def _fixed(L):
    return tuple(tuple(tuple(v) if isinstance(v, (list, tuple)) else v for v in p) for p in L)


@lru_cache(maxsize=8)  # most changes of a plan leave the ground as it was, with all that was worked out on it
def _ground(points, walls, near):
    points = _sane(points, walls)
    if not points:
        return lambda x, y: 0

    known = quick.Known(points, walls)
    at = lru_cache(maxsize=20000)(lambda x, y: _level(x, y, points, walls, near) if (z := known.level(x, y, near)) is None else z)
    return lambda x, y: at(round(x, 2), round(y, 2))


def _held_by(x, y, points, walls, near=8):
    """What tells the height of the ground at a place: [(how much each counts, the place where it is known)], the closest first."""
    L = sorted((math.dist((x, y), p[:2]), p) for p in points)[:near]
    return [(1 / (d * d + .02) ** 2 * (.02 if any(_cross((x, y), p, a, b) for a, b in walls) else 1), p) for d, p in L]


def _level(x, y, points, walls, near=8):
    W = _held_by(x, y, points, walls, near)
    return sum(w * p[2] for w, p in W) / sum(w for w, _ in W)


def ground_margin(points, walls=()):
    """How far off that ground may be anywhere: as far as each place where it is known is from what its neighbours alone would tell, in
    proportion to how far they are."""
    return _margin(_fixed(points), _fixed(walls))


@lru_cache(maxsize=8)
def _margin(points, walls):
    points = _sane(points, walls)
    known = quick.Known(points, walls)
    first = lambda x, y, L: next((d for d, p in sorted((math.dist((x, y), p[:2]), p) for p in L) if not any(_cross((x, y), p, a, b) for a, b in walls)), None)  # the closest first: the walls are looked at for few of them

    def nearest(x, y, L, but=-1):
        d = known.closest(x, y, but)
        return first(x, y, L) if d is None else d if d >= 0 else None
    rates = []
    for i, p in enumerate(points):
        rest = points[:i] + points[i + 1:]
        if (d := nearest(*p[:2], rest, i)) and d > .1:
            z = known.level(*p[:2], 8, i)
            rates.append(abs((_level(*p[:2], rest, walls) if z is None else z) - p[2]) / d)
    if not rates:
        return lambda x, y: 0
    rate = sorted(rates)[int(len(rates) * SHARE)]
    return lru_cache(maxsize=20000)(lambda x, y: rate * (min(math.dist((x, y), p[:2]) for p in points) if (d := nearest(x, y, points)) is None else d))


# --- a height read in a photo

def _hit(eye, uv, S):
    """Where the sight of a pixel passes over the nearest of these segments, seen from above, and how squarely it meets it (0 to 1).
    When it passes beside them all, the closest point of them: a corner clicked a little outside."""
    dx, dy, _ = eye._sight(*uv)
    n = math.hypot(dx, dy) or 1e-9
    dx, dy, best = dx / n, dy / n, None
    for a, b in S:
        ex, ey = b[0] - a[0], b[1] - a[1]
        l, det = math.hypot(ex, ey) or 1e-9, dx * ey - dy * ex
        if abs(det) > 1e-9:
            t, s = ((a[0] - eye.x) * ey - (a[1] - eye.y) * ex) / det, ((a[0] - eye.x) * dy - (a[1] - eye.y) * dx) / det
            if t > 0 and 0 <= s <= 1 and (best is None or t < best[0]):
                best = t, [eye.x + t * dx, eye.y + t * dy], abs(det) / l
    if best:
        return best[1], best[2], 0
    side = lambda p: abs((p[0] - eye.x) * dy - (p[1] - eye.y) * dx) if (p[0] - eye.x) * dx + (p[1] - eye.y) * dy > 0 else math.inf
    p = min((p for s in S for p in s), key=lambda p: (round(side(p), 2), math.dist(p, (eye.x, eye.y))))
    return list(p), 1, side(p)


def _on_one(slabs, P):
    """The last drawn of these slabs, (element, outline), that holds this outline whole, up to its very edge."""
    return next((e["id"] for e, Q in reversed(slabs) if all(inside(Q, *p) or near([*Q, Q[0]], *p) < EDGE for p in P)), None)


@lru_cache(maxsize=20000)  # each corner is asked for by its height, its margin and its faces, and again after a change elsewhere
def _high(plane, x, y):
    """How high the top of a slab is at a place. plane: (a, b, c), a x + b y + c; or (a, b, c, R), R the places in turn, (x, y, how far off that plane it is
    there, whether it is level with the ground): it then goes through each, even along the line from one to the next (mean value coordinates)."""
    z = plane[0] * x + plane[1] * y + plane[2]
    if len(plane) < 4:
        return z
    V = [(px - x, py - y, off) for px, py, off, _ in plane[3]]
    far, tan = [math.hypot(*v[:2]) for v in V], []
    if min(far) < 1e-9:
        return z + V[far.index(min(far))][2]
    for i, (a, b) in enumerate(zip(V, V[1:] + V[:1])):
        j = (i + 1) % len(V)
        cross, dot = a[0] * b[1] - a[1] * b[0], a[0] * b[0] + a[1] * b[1]
        if abs(cross) < 1e-9 * far[i] * far[j]:
            if dot < 0:  # right between them
                return z + (a[2] * far[j] + b[2] * far[i]) / (far[i] + far[j])
            tan.append(0)
        else:
            tan.append((far[i] * far[j] - dot) / cross)
    W = [(tan[i - 1] + tan[i]) / far[i] for i in range(len(V))]
    return z + sum(w * v[2] for w, v in zip(W, V)) / sum(W)


def _along_ring(P, x, y):
    """How far around an outline the place of it nearest to this one is."""
    best, done = (math.inf, 0), 0
    for a, b in zip(P, [*P[1:], P[0]]):
        l = math.dist(a, b)
        t = max(0, min(1, ((x - a[0]) * (b[0] - a[0]) + (y - a[1]) * (b[1] - a[1])) / (l * l or 1)))
        best, done = min(best, (round(math.dist((x, y), (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))), 6), done + t * l)), done + l
    return best[1]


def _between(P, a, b):
    """The places of an outline from one of its places to the next, these two left out, FOLLOWS apart at most."""
    ring = [_along_ring(P, *p) for p in (a, b)]
    marks, done, whole = [], 0, sum(math.dist(p, q) for p, q in zip(P, [*P[1:], P[0]]))
    long = (ring[1] - ring[0]) % whole
    for p, q in zip(P, [*P[1:], P[0]]):
        l = math.dist(p, q)
        n = math.ceil(l / FOLLOWS) or 1
        marks += [((done + l * k / n - ring[0]) % whole, (p[0] + (q[0] - p[0]) * k / n, p[1] + (q[1] - p[1]) * k / n)) for k in range(n)]
        done += l
    return [p for t, p in sorted(marks) if .001 < t < long - .001]


def _plane(P):
    """The plane, (a, b, c), nearest to these [x, y, z]; None when they are too few, or nearly on one line."""
    if len(P) < 3:
        return None
    x, y, z = (sum(v) / len(P) for v in zip(*P))
    dot = lambda i, j: sum((p[i] - (x, y, z)[i]) * (p[j] - (x, y, z)[j]) for p in P)
    xx, xy, yy, xz, yz = dot(0, 0), dot(0, 1), dot(1, 1), dot(0, 2), dot(1, 2)
    d = xx * yy - xy * xy
    if d <= .01 * (xx + yy) ** 2:
        return None
    a, b = (xz * yy - yz * xy) / d, (yz * xx - xz * xy) / d
    return a, b, z - a * x - b * y


class Scene:
    """The things of a plan with their heights, worked out from what was clicked."""

    def __init__(self, site, P, marks, kept, ties=(), survey=None, plan=""):
        own = {(o["id"], o.get("part", "")) for o in kept if plan and o.get("plan") == plan}  # what was told of a thing for this plan holds before what was told for all
        kept = [o for o in kept if o.get("plan", plan) == plan and ("plan" in o or (o["id"], o.get("part", "")) not in own)]
        self.site, self.set = site, {**sitefile.SETTINGS, **site.get("settings", {})}
        self.photos, self.marks, self.ties = {c["id"]: c for c in P if photos.laid(c)}, marks, ties
        self.eyes = {k: photos.eye(c) for k, c in self.photos.items()}
        self.loose = {k: self._loose(c) for k, c in self.photos.items()}
        self.walls = [s for e in site["elements"] if e["does"] == "line" and e["look"] in ("stone", "building") for P in [outline(e["shape"])] for s in zip(P, P[1:])]  # they may hold the ground
        self.survey = survey
        raised = {o["id"] for o in kept if not o.get("part") and not o.get("flat") and any(r["what"] == "top" for r in o.get("reads", []))}
        slabs = [(e, outline(e["shape"])) for e in site["elements"] if e["id"] in raised and e["does"] == "ground" and e["look"] not in NO_SLAB]
        held = {i for o in kept if o["id"] in {e["id"] for e, _ in slabs} for i in o.get("carries", [])}
        self.kept, self.ground, self.ground_m, self.known = kept, (lambda x, y: net.height_at(survey, x, y)), (lambda x, y: 0), []
        if not survey:
            known, drawn = [[m["x"], m["y"], m["z"]] for m in marks if "z" in m and not m.get("raised")], {e["id"]: e for e in site["elements"]}
            self.ground = ground(known, self.walls)
            feet = [(self._read(r, self._sides(drawn[o["id"]], o)), self.eyes.get(r.get("photo"))) for o in kept if o["id"] in drawn and not (slabs and (o["id"] in held or _on_one(slabs, outline(drawn[o["id"]]["shape"])))) for r in o.get("reads", []) if r["what"] == "foot"]  # what stands on a slab tells nothing of the ground
            # a foot is on the side it is seen from
            known += [[r["place"][0] + (eye.x - r["place"][0]) * .15 / d, r["place"][1] + (eye.y - r["place"][1]) * .15 / d, r["z"]] for r, eye in feet if r.get("z") is not None for d in [math.dist(r["place"], (eye.x, eye.y)) or 1]]
            self.ground, self.ground_m, self.known = ground(known, self.walls), ground_margin(known, self.walls), known
        self.afloat, self.on = {}, {}
        self.rests_on = survey or self.ground  # the same one from a scene to the next as long as the ground is
        self.lies = {o["id"]: o for o in kept if not o.get("part") and o.get("flat")}
        self._levels(slabs)
        water = [(outline(e["shape"]), self.lies[e["id"]]["deep_m"], e) for e in site["elements"] if e["look"] == "water" and "deep_m" in self.lies.get(e["id"], {})]
        self.water = {}  # how far below the bank what lies whole on a water is; and in words, for what also only goes over one
        for e, (P, d, on_it) in itertools.product(site["elements"], water):
            if e is on_it or e["does"] == "line" or e["look"] == "water" and "thing" not in e:  # two waters side by side are not one on the other, but a sheet of water may be laid on one
                continue
            on = [inside(P, *p) for p in outline(e["shape"])]
            if e["id"] in self.on and on_it["does"] == "ground" and self.on[e["id"]][0] not in self.on.get(on_it["id"], ()):  # a slab over that water carries it
                continue
            if all(on):
                self.afloat[e["id"]] = d
                self.water[e["id"]] = f"on the water of {on_it['name']}, {d:g} m below the bank"
            elif any(on) and e["id"] not in self.afloat and "thing" in e:
                self.water[e["id"]] = f"goes beyond the water of {on_it['name']} ({on.count(False)} of its {len(on)} points): it stands on the bank, not {d:g} m lower on the water"
        made = [(e, self._thing(e)) for e in site["elements"] if e["does"] in STANDS and e["look"] != "invisible"]
        self.things = [t for _, L in made for t in L]
        k, least = self._agreement(), self.set["plan_error_m"]
        if k < 1 and any(v > least for v in self.loose.values()):
            self.loose = {i: min(v, max(least, k * v)) for i, v in self.loose.items()}
            again = {o["id"] for o in kept if any("photo" in r for r in o.get("reads", []))} | {t["id"] for t in self.things if any("photo" in r for r in t["reads"])}  # what no photo tells is not changed by how sure they are
            self.things = [t for e, L in made for t in (self._thing(e) if e["id"] in again else L)]

    def kept_of(self, id):
        """What was told of the whole of a thing."""
        return next((o for o in self.kept if o["id"] == id and not o.get("part")), {})

    def _levels(self, slabs):
        """The grounds that have a level of their own. `slabs`: {id: {"plane", ...}}, its top as (a, b, c), a x + b y + c high; `on`: {id: (slab, plane)}, the
        slab each other thing lies or stands whole on. A slab may lie on another: its level counts from there."""
        self.slabs, self.on, order = {}, {}, {e["id"]: i for i, e in enumerate(self.site["elements"])}
        for e, P in slabs:
            if (under := _on_one([s for s in slabs if order[s[0]["id"]] < order[e["id"]] and self.slabs[s[0]["id"]]["plane"]], P)):
                self.on[e["id"]] = under, self.slabs[under]["plane"]
            S, o = self.under(e["id"]), self.kept_of(e["id"])
            reads = [S._read(r, S._sides(e, o)) for r in o["reads"] if r["what"] == "top"]
            reads = (each := [r for r in reads if "metres" in r and "at" in r]) or reads  # heights told place by place hold before all that was read
            ground, L = statistics.median(S.ground(*p) for p in P), [r for r in reads if "lost" not in r]
            if not L:
                self.on.pop(e["id"], None)
                self.slabs[e["id"]] = {"plane": None, "why": reads[0]["lost"]}
                continue
            L = [{**r, "z": S.ground(*r["at"]) + r["above"], "place": r["at"]} if each else {**r, "z": ground + r["above"] if r["z"] is None else r["z"]} for r in L]
            z, margin, worst = self._together(L, "z")
            plane, tilt = (0, 0, z), _plane([(*r["place"], r["z"]) for r in L if "place" in r]) if worst else None
            if tilt and (each or max(r["z"] for r in L) - min(r["z"] for r in L) > 2 * math.hypot(*sorted(r["margin_m"] for r in L)[-2:])):  # its clicks tell a slope, more than they may be off
                plane, margin = tilt, max(min(r["margin_m"] for r in L), *(abs(_high(tilt, *r["place"]) - r["z"]) for r in L if "place" in r))
            if each:  # no plane may go through all: the top is bent just enough to
                L.sort(key=lambda r: _along_ring(P, *r["place"]))
                T = [(*r["place"], r["z"], r["above"] == 0) for r in L]
                for k in reversed(range(len(L))):  # between two places level with the ground it is so all along, whatever the ground does there
                    if L[k]["above"] == 0 == L[(k + 1) % len(L)]["above"]:
                        T[k + 1:k + 1] = [(*p, S.ground(*p), True) for p in _between(P, L[k]["place"], L[(k + 1) % len(L)]["place"])]
                off = [(x, y, z - _high(tilt, x, y), level) for x, y, z, level in T] if tilt else []
                if any(abs(q[2]) > .0005 for q in off):
                    plane = (*tilt, tuple(off))
                margin = min(r["margin_m"] for r in L)
            steps = [_high(plane, *p) - S.ground(*p) for p in (*P, *(r["place"] for r in L if each))]
            single = len({r.get("photo") for r in L}) < 2 and "photo" in L[0]
            unsure = "photo" in L[0] and margin > abs(z - ground) and "its clicks are less sure than the step is high: tell heights_at, or height_m, as measured on site"
            self.slabs[e["id"]] = {"plane": plane, "margin_m": margin, "step_m": (min(steps), max(steps)), "reads": L, **({"why": "read in one photo only: nothing checks it" if single else unsure} if single or unsure else {})}
        good = [s for s in slabs if self.slabs[s[0]["id"]]["plane"]]
        told = {i: e["id"] for e, _ in good for i in self.kept_of(e["id"]).get("carries", [])}
        for e in self.site["elements"] if good else ():
            if e["id"] not in self.slabs and (i := e["does"] in STANDS and told.get(e["id"]) or _on_one([s for s in good if e["does"] != "ground" or order[s[0]["id"]] < order[e["id"]]], outline(e["shape"]))):
                self.on[e["id"]] = i, self.slabs[i]["plane"]

    def ground_at(self, x, y):
        """The height of the ground at a place, and what tells it: how high it is there, how far, how sure along the plan, how much of the height it makes."""
        if not self.known:
            return {"height_m": round(self.ground(x, y), 2), "from": "the survey of the ground" if self.survey else "nothing: no mark tells a height"}
        r, near = lambda v: round(v, 2), {(m["x"], m["y"], m["z"]): m for m in self.marks if "z" in m}
        W = _held_by(x, y, _sane(self.known, self.walls), self.walls)
        whole = sum(w for w, _ in W)
        said = lambda p: {"mark": m["name"], **({"margin_m": r(m["margin_m"])} if "margin_m" in m else {})} if (m := near.get(tuple(p))) else {"foot": "clicked with raise"}
        return {"height_m": r(self.ground(x, y)), "margin_m": r(self.ground_m(x, y)),
                "from": [{**said(p), "height_m": r(p[2]), "away_m": r(math.dist((x, y), p[:2])), "counts_percent": n} for w, p in W if (n := round(100 * w / whole)) >= 5]}  # less moves the height by a hair: ten lines of them for each thing

    # what a reading is worth

    def _loose(self, c):
        """How far off a photo as a whole may be: as its marks are, and more when it has few of them. Two photos of one thing may then
        disagree by a metre, each clicked to the pixel."""
        by = {m["id"]: m["margin_m"] for m in self.marks if "x" in m and "margin_m" in m}
        L = sorted(by[p["mark"]] for p in c.get("marks", []) if p["mark"] in by)
        return L[len(L) // 2] * max(1, 8 / len(L)) if L else self.set["plan_error_m"]

    def _agreement(self):
        """How far apart the photos really read the same heights, for what their margins allow: 1 is as expected, less is better. Marks may
        be badly known along the plan while the photos agree on every height. Told by many things together: two photos may agree by luck."""
        off = n = 0
        for t in self.things:
            of = {}
            for r in t["reads"] if t["form"] != "round" else ():
                if "photo" in r and r.get("z") is not None and r["what"] != "foot" and "from" not in r:  # the tops of marks held the photos: they agree by construction
                    of.setdefault(r["what"], {}).setdefault(r["photo"], []).append(r)
            for L in of.values():
                L = [(statistics.mean(r["above" if t.get("follows") else "z"] for r in R), min(r["margin_m"] for r in R)) for R in L.values()]
                z = sum(v / m ** 2 for v, m in L) / sum(1 / m ** 2 for _, m in L)
                off, n = off + sum(((v - z) / m) ** 2 for v, m in L), n + len(L) - 1
        return math.sqrt(off / n) if n >= AGREED else 1

    def _place_m(self, q):
        """How far off the plan may be there: the margin of the mark it stands on, else what a plan is good to."""
        return min((m["margin_m"] for m in self.marks if "x" in m and "margin_m" in m and math.dist((m["x"], m["y"]), q) < .3), default=self.set["plan_error_m"])

    def _read(self, r, S, soft=False):
        """One reading: its place, its height and its margin. S: the segments of the plan it may be on. soft: leaves,
        whose edge is a matter of taste."""
        if "metres" in r:
            return {**r, "z": None, "above": r["metres"], "margin_m": r.get("sure_m", self.set["mark_height_margin_m"])}
        if r["photo"] not in self.eyes:
            return {**r, "lost": "this photo has no place any more"}
        eye, c = self.eyes[r["photo"]], self.photos[r["photo"]]
        q, square, beside = (r["at"], 1, 0) if "at" in r else _hit(eye, r["image"], S)
        far, d = max(.1, math.dist(q, (eye.x, eye.y))), eye._sight(*r["image"])
        rise = d[2] / (math.hypot(d[0], d[1]) or 1e-9)
        z, px = net._rise(eye, r["image"], q), 2 * r.get("px", net._worth(c, self.set))
        margin = math.hypot(px * far * (1 + rise * rise) / eye.focal, rise * self._place_m(q) / max(.2, square), self.loose[r["photo"]], self.set["leaves_m"] if soft else 0)
        if abs(z - self.ground(*q)) > TALLEST:
            return {**r, "lost": "the sight of this click passes nowhere near it"}
        return {**r, "place": [round(v, 3) for v in q], "beside_m": round(beside, 2), "z": z, "above": z - self.ground(*q), "margin_m": margin}

    def _together(self, R, key):
        """Several readings of one height: their mean, each for what it is worth, and how far off it may be. The worst says so. When they
        disagree by more than they are worth, the middle: what the ground does between two sides of a thing is not known, and each
        photo is right on its own side."""
        low, high = (f(R, key=lambda r: r[key]) for f in (min, max))
        if high[key] - low[key] > 2 * math.hypot(low["margin_m"], high["margin_m"], .1):
            return (low[key] + high[key]) / 2, (high[key] - low[key]) / 2, high
        W = [1 / r["margin_m"] ** 2 for r in R]
        z = sum(w * r[key] for w, r in zip(W, R)) / sum(W)
        off = max(abs(r[key] - z) for r in R)
        # no better than the best one: they rest on the same marks. And two readings tell little of how far apart others would be
        return z, max(min(r["margin_m"] for r in R), 2 * off), max(R, key=lambda r: abs(r[key] - z)) if len(R) > 1 else None

    def of_marks(self, e):
        """The same, as clicks to keep."""
        return [{k: v for k, v in r.items() if k != "from"} for r in self._of_marks(e, outline(e["shape"]))]

    @cached_property
    def _outlines(self):
        return [(q, outline(q["shape"])) for q in self.site["elements"] if q["does"] in STANDS and q["look"] != "invisible"]

    def _of_marks(self, e, P):
        """What the plan or the marks of a thing already tell of its top: a known height, or their top clicked in photos."""
        if e.get("height_m"):
            return [{"what": "top", "metres": e["height_m"], "from": "the plan"}]
        out, ids = [], {m["id"]: m for m in self.marks if "x" in m and not m.get("raised")}
        on = [m for m in ids.values() if min(math.dist((m["x"], m["y"]), p) for p in P) < .12 or e["shape"]["form"] == "ellipse" and math.dist((m["x"], m["y"]), (e["shape"]["x"], e["shape"]["y"])) < .12]
        above = [P2 for q, P2 in self._outlines if q["does"] in STANDS[:STANDS.index(e["does"])]] if on else []
        for m in on:
            if any(math.dist((m["x"], m["y"]), p) < .12 for P2 in above for p in P2):  # the corner of a bed at the post of a fence: its top is that of the fence
                continue
            tall = next((t for t in self.ties if t["kind"] == "tall" and "metres" in t and m["id"] in t["marks"]), None)
            if tall:
                return [{"what": "top", "metres": tall["metres"], "sure_m": tall.get("sure_m", self.set["tie_error_m"]), "from": f"known height of {m['name']}"}]
            out += [{"what": "top", "photo": c["id"], "image": p["image"], "at": [m["x"], m["y"]], "from": f"top of {m['name']}"} for c in self.photos.values() if c.get("view") != "above" for p in c.get("marks", []) if p["mark"] == m["id"] and p.get("at") == "top"]
        return out

    # one thing

    def under(self, id):
        """The scene as the thing of this id stands in it: what lies whole on a slab, or on water that is deep, has its surface for ground."""
        if id not in self.afloat and id not in self.on:
            return self
        S, deep = copy.copy(self), self.afloat.get(id, 0)
        high = (lambda x, y: _high(self.on[id][1], x, y)) if id in self.on else self.ground
        S.ground, S.afloat, S.on = (lambda x, y: high(x, y) - deep), {}, {}
        return S

    def _thing(self, e):
        self = self.under(e["id"])
        own = [o for o in self.kept if o["id"] == e["id"]]
        parts = [t for o in own if o.get("part") for t in self._part(e, o)]
        plain = next((o for o in own if not o.get("part")), {"id": e["id"]})
        crown = None
        if not plain.get("reads") and (crown := next((t for t in parts if t["form"] == "round" and t["under_m"] is not None), None)):  # a trunk goes up to its crown
            plain = {**plain, "reads": [{"what": "top", "metres": max(.1, crown["under_m"] - crown["ground_m"]), "sure_m": crown["margins_m"]["under"], "from": "the leaves over it"}]}
        trunk = self._part(e, plain)
        if crown and crown["state"] == "doubtful":
            trunk = [{**t, "state": "doubtful", "why": "it goes up to its leaves, which are doubtful"} for t in trunk]
        return [*trunk, *parts]

    def _sides(self, e, o):
        """The segments of the plan a click on a thing may be on: its middle when it is slender or round."""
        P, form = outline(o.get("shape") or e["shape"]), o.get("form", "flat")
        line = e["does"] == "line" and not o.get("part")
        if form == "round" or not line and slender({"does": e["does"], "points": P}):
            mid = [sum(p[k] for p in P) / len(P) for k in (0, 1)]
            return [(mid, mid)]
        return list(zip(P, P[1:] + ([] if line else P[:1])))

    def _part(self, e, o):
        P = [list(p) for p in outline(o.get("shape") or e["shape"])]
        line, form = e["does"] == "line" and not o.get("part"), o.get("form", "flat")
        mid = [sum(p[k] for p in P) / len(P) for k in (0, 1)]
        base = {"id": e["id"], "name": e["name"], "part": o.get("part", ""), "does": e["does"], "look": e["look"], **{k: k in o for k in FLAGS}, "own_look": o.get("look"), **{k: o.get(k) for k in LOOKS[1:]}, "short": o.get("ridge") == "short", "openings": [r for r in o.get("reads", []) if r["what"] in OPENINGS], "points": P, "form": form if o.get("reads") or o.get("form") else None}
        G = [self.ground(*p) for p in P]
        S = self._sides(e, o)
        foot = [r for r in (self._read(r, S) for r in o.get("reads", []) if r["what"] == "foot") if r.get("z") is not None]
        ground = sum(r["z"] for r in foot) / len(foot) if foot and line else statistics.median(G)  # of a wall that holds the ground, its lower side; not the mean: one corner may be over an edge
        base["ground_m"] = ground
        if o.get("flat"):
            return [{**base, "form": "flat", "low_m": ground, "high_m": ground, "under_m": None, "follows": True, "ridge": None, "margins_m": {"low": .05, "high": .05}, "state": "done", "lies": True, "reads": []}]
        reads = [r for r in o.get("reads", []) if r["what"] not in OPENINGS] or ([] if o.get("part") or o.get("reads") == [] and not e.get("height_m") else self._of_marks(e, P))  # an empty list was taken off on purpose
        if form == "round":
            P = self._round(o, mid, P)
            base["points"] = P
        soft = form == "round"
        low = [self._read(r, S, soft) for r in reads if r["what"] in ("top", "low") or form == "round" and r["what"] == "high"]
        under = [self._read(r, S, soft) for r in reads if r["what"] == "under"]
        high = [r for r in reads if r["what"] == "high"]
        lost = [r for r in low + under if "lost" in r]
        low, under = ([r for r in L if "lost" not in r] for L in (low, under))
        if not low and not (form in ("gable", "hip") and high):
            return [{**base, "low_m": None, "high_m": None, "under_m": None, "ridge": None, "margins_m": {}, "state": "missing", "why": lost[0]["lost"] if lost else "its height was read in no photo", "reads": lost}]
        # a fence follows the ground, a wall may be level: what the readings agree on best, when they are apart enough to tell
        follows = form == "flat" and (e["look"] == "leaves" or line and e["look"] not in ("stone", "building"))
        seen = [r for r in low if r["z"] is not None]
        if len(seen) > 1 and form == "flat" and max(math.dist(a["place"], b["place"]) for a in seen for b in seen) > 2:
            spread = lambda k: max(r[k] for r in seen) - min(r[k] for r in seen)
            if abs(spread("z") - spread("above")) > .1:
                follows = spread("above") < spread("z")
        for r in low + under:
            if r["z"] is None:
                r["z"] = ground + r["above"]
        off = max((abs(r["z"] - ground) for r in foot), default=0)
        out = {**base, "follows": follows, "ridge": None, "reads": low + under + foot, "under_m": None, "margins_m": {}, "form": form}
        half = max(math.dist(mid, p) for p in P) if len(S) == 1 else 0  # read over its middle: its sides are that far
        if form != "round" and (r := next((r for r in (*low, *under, *(self._read(r, S) for r in high)) if r.get("beside_m", 0) > ASIDE + half + r["margin_m"]), None)):
            out["unsure"] = f"{r['what']} was clicked {r['beside_m']:.1f} m beside it in {self.photos[r['photo']]['name']}: on another thing, or its outline is not where it stands. If the click is right, give its place on the plan too (at)"
        if off > max(self.set["height_sure_m"], *(r["margin_m"] for r in foot), 0) and max(math.dist(a, b) for a in P for b in P) < 2:
            out["unsure"] = f"its foot was clicked {off:.2f} m off the ground there: what hides it was taken for it, perhaps"
        worst = None
        if low:
            v, m, worst = self._together(low, "above" if follows else "z")
            out.update(low_m=ground + v if follows else v)
            out["margins_m"]["low"] = m
        if under:
            out["under_m"], out["margins_m"]["under"], w = self._together(under, "z")
            worst = worst or w
        if form in ("flat", "round"):
            out.update(high_m=out["low_m"])
            out["margins_m"]["high"] = out["margins_m"]["low"]
            if form == "round" and o.get("part") and not o.get("shape") and not any(r["what"] == "sides" for r in reads):
                out["unsure"] = "how wide it is was clicked in no photo: give its sides"
            L = [out]
        elif form == "lean":
            L = [self._lean(out, P, low, high)]
        else:
            L = self._pitched(out, P, low, high, o.get("ridge"))
        return [self._judged(t, worst) for t in L]

    def _round(self, o, mid, P):
        """The outline of a crown: as wide as its two sides show it, round its trunk."""
        wide = [math.dist(*r["image"]) * math.dist(mid, (eye.x, eye.y)) / eye.focal for r in o.get("reads", []) if r["what"] == "sides" and (eye := self.eyes.get(r["photo"]))]
        if not wide:
            return P
        d = round(sum(wide) / len(wide), 2)
        return outline({"form": "ellipse", "x": mid[0], "y": mid[1], "length_m": d, "width_m": d, "angle_deg": 0})

    def _lean(self, out, P, low, high):
        """One slope: which way it goes up is told by where its low and its high edge were clicked."""
        S, (u, v) = list(zip(P, P[1:] + P[:1])), _axes(P)
        H = [r for r in (self._read(r, S) for r in high) if "lost" not in r]
        out["reads"] = out["reads"] + H
        if not H:
            return {**out, "high_m": None, "lacks": "high"}

        def cost(d):
            a, b = _along(P, d)
            at = lambda r: r["place"][0] * d[0] + r["place"][1] * d[1]
            return sum(at(r) - a for r in low if "place" in r) / max(1, len(low)) + sum(b - at(r) for r in H if "place" in r) / len(H)
        ways = sorted(((cost(d), d) for d in (u, v, (-u[0], -u[1]), (-v[0], -v[1]))), key=lambda t: t[0])
        out["high_m"], out["margins_m"]["high"], _ = self._together(H, "z") if H[0]["z"] is not None else (out["ground_m"] + H[0]["above"], H[0]["margin_m"], None)
        d = ways[0][1]
        if ways[1][0] - ways[0][0] < .15 * (_along(P, d)[1] - _along(P, d)[0]):
            out["unsure"] = "its two edges are at one height: is it flat? If not, which way it slopes is not told: click its low and its high edge again, near the middle of each"
        elif not {r.get("photo") for r in low} & {r.get("photo") for r in H}:
            out["unsure"] = "no photo shows both its low and its high edge: two photos loosely placed make a slope out of nothing. Click both in one photo"
        return {**out, "up": [round(k, 4) for k in d]}

    def _pitched(self, out, P, low, high, way):
        """Two slopes, or four: a ridge on each wing. A height clicked on a ridge goes to the wing whose ridge it is on; a wing that has
        none has the slope of the others."""
        L = []
        for Q in wings(P):
            T = _turned(Q, way or "long")
            L.append({**out, "margins_m": dict(out["margins_m"]), "reads": list(out["reads"]), "points": T, "ridge": _ridge(T, out["form"]), "H": []})
        if not way and high and len(L) == 1:  # both ways are tried on what was clicked: eaves along the ridge, tops on it
            tried = []
            for w in ("long", "short"):
                T = _turned(L[0]["points"], w)
                R = _ridge(T, out["form"])
                eaves = ((T[0], T[1]), (T[2], T[3]))
                off = [r["beside_m"] for r in (self._top(r, R) for r in high) if "beside_m" in r] + [min(near(list(e), *r["place"]) for e in eaves) for r in low if "place" in r]
                Z = [r["z"] for r in (self._top(r, R) for r in high) if r.get("z") is not None]
                tried.append((sum(off) / max(1, len(off)) + (max(Z) - min(Z) if len(Z) > 1 else 0) + (.1 if w == "short" else 0), w, T, R))
            tried.sort(key=lambda t: t[0])
            L[0].update(points=tried[0][2], ridge=tried[0][3])
            if tried[1][0] - tried[0][0] < .3:
                L[0]["unsure"] = f"the ridge is taken along the {tried[0][1]} side: the clicks do not tell; say ridge long or short"
        ways = []
        for r in high:
            R = [q for q in ((self._top(r, t["ridge"]), t) for t in L) if "lost" not in q[0]]
            if R:
                close = min(q.get("beside_m", 0) for q, _ in R)
                ways.append([q for q in R if q[0].get("beside_m", 0) <= close + .3])

        def odd(way):  # wings of one house have about the same slope, and one height for each ridge
            Z = [[q["z"] for q, o in way if o is t and q["z"] is not None] for t in L]
            steep = [(sum(z) / len(z) - t["low_m"]) / math.dist(t["points"][1], t["points"][2]) for t, z in zip(L, Z) if z and t.get("low_m") is not None]
            return sum(max(z) - min(z) for z in Z if z) + 3 * (max(steep) - min(steep) if steep else 0)
        for q, t in min(itertools.product(*ways), key=odd) if math.prod(map(len, ways)) <= 256 else [w[0] for w in ways]:
            t["H"].append(q)
        slope = lambda t: (t["high_m"] - t["low_m"]) / (math.dist(t["points"][1], t["points"][2]) / 2 or 1)
        for n, t in enumerate(L):
            H = t.pop("H")
            t["reads"] = t["reads"] + H
            t["high_m"] = None
            if len(L) > 1:
                t["part"] = f"wing {n + 1}"
            for r in H:
                if r["z"] is None:
                    r["z"] = t["ground_m"] + r["above"]
            if H:
                t["high_m"], t["margins_m"]["high"], _ = self._together(H, "z")
        have = [t for t in L if t["high_m"] is not None and t.get("low_m") is not None]
        for t in L:
            t.setdefault("low_m", None)
            if t["high_m"] is None:
                t["lacks"] = "high"
                if have and t["low_m"] is not None:
                    s = have[0]
                    t["high_m"] = t["low_m"] + slope(s) * math.dist(t["points"][1], t["points"][2]) / 2
                    t["margins_m"]["high"] = 2 * s["margins_m"]["high"]
                    t["unsure"] = f"its ridge was clicked in no photo: taken with the slope of {s['part']}"
            if t["low_m"] is None:
                t["lacks"] = "low"
        return L

    def _top(self, r, ridge):
        """A click on a ridge: where the sight crosses it, or its closest end when the photo looks along it, as at a gable. The roof goes
        a little beyond the wall, by nobody knows how much: this is counted in the margin."""
        if "metres" in r or "at" in r or r["photo"] not in self.eyes:
            return self._read(r, [ridge])
        eye, (a, b), out = self.eyes[r["photo"]], ridge, self.set["roof_over_m"]
        k = out / (math.dist(a, b) or 1)
        q, square, beside = _hit(eye, r["image"], [(_mid(a, b, -k), _mid(a, b, 1 + k))])
        if square > .35 and not beside:
            return self._read(r, [(_mid(a, b, -k), _mid(a, b, 1 + k))])
        dx, dy, dz = eye._sight(*r["image"])
        n = math.hypot(dx, dy) or 1e-9
        beside, _, end = min((round(abs((p[0] - eye.x) * dy - (p[1] - eye.y) * dx) / n, 1), math.dist(p, (eye.x, eye.y)), p) for p in ridge)
        got = self._read({**r, "at": end}, [])
        return {**got, "beside_m": beside, "margin_m": math.hypot(got["margin_m"], dz / n * out / 2)}

    @staticmethod
    def _apart(t, what):
        """How far apart its readings of one height are."""
        L = [r["above" if t.get("follows") else "z"] for r in t["reads"] if r["what"] == what and r.get("z") is not None]
        return max(L) - min(L) if L else 0

    def _judged(self, t, worst):
        """Whether its heights can be relied on, and why not."""
        s, M = self.set["leaves_m"] * 1.5 if t["form"] == "round" or any(r.get("from") == "the leaves over it" for r in t["reads"]) else self.set["height_sure_m"], t["margins_m"]
        read, off = max(M.values(), default=0), 0
        if any(r.get("z") is not None for r in t["reads"]):  # above a ground which is not better known; what was measured on site is as told
            P = t["points"]  # nobody sees the ground under it: its middle is told by its corners, the less the more they differ
            Z = [] if t.get("follows") else [self.ground(*p) for p in P]  # by hand: `statistics` is exact, and takes a hundred times longer
            slope = math.sqrt(sum((z - sum(Z) / len(Z)) ** 2 for z in Z) / (len(Z) - 1) / len(Z)) if len(Z) > 1 else 0
            off = math.hypot(sum(self.ground_m(*p) for p in P) / len(P), slope)
            M = t["margins_m"] = {k: math.hypot(v, off) for k, v in M.items()}
        need = [k for k in ("low", "high") if t.get(k + "_m") is None] + (["under"] if t["does"] == "covered" and t["under_m"] is None or t["form"] == "round" and t["under_m"] is None else [])
        seen = {}
        for r in t["reads"]:
            if "metres" not in r and r["what"] != "foot":
                seen.setdefault({"top": "low"}.get(r["what"], r["what"]), set()).add(r["photo"])
        single = [k for k, L in seen.items() if len(L) < 2]
        wide = max(M.values(), default=0)
        why = f"{' and '.join(need)} not read yet" if need else t.get("unsure") or (
            f"its readings disagree: {worst['what']} in {self.photos[worst['photo']]['name']} is the farthest from the others" + (". Keep them all if its top looks level (rows of bricks, windows): the ground slopes there more than the marks tell, and the middle is the best there is. Only if one photo shows one side of the top lower is it a lean" if t["form"] == "flat" and t["does"] in ("enclosed", "covered") else "") if worst and "photo" in worst and wide > s and self._apart(t, worst["what"]) > s else f"good to {wide:.2f} m only: " + (f"the ground under it is, being known to {off:.2f} m there or sloping. Click its foot where it is seen, at several corners" if read <= s else "its photos agree, but the marks place them no better than that" if any(self.loose.get(r.get("photo"), 0) > s for r in t["reads"]) else "a closer photo is needed") if wide > s else
            f"{' and '.join('top' if k == 'low' and t['form'] in ('flat', 'round') else k for k in single)} read in one photo only: nothing checks it" + (". Each wing has its own ridge: click it in two photos" if single == ["high"] and t["part"] else "") if single else None)
        return {**t, "state": "missing" if t.get("low_m") is None or t.get("high_m") is None else "doubtful" if why else "done", **({"why": why} if why else {})}

    # its faces, for the drawing

    def faces(self, t):
        """The faces of a thing, each a flat ring of [x, y, z], with what it is: wall, top, post. None of them when its height is not known."""
        if t["low_m"] is None or t["high_m"] is None:
            return []
        self = self.under(t["id"])
        P, low, high, under, g = t["points"], t["low_m"], t["high_m"], t["under_m"], self.ground
        if t["form"] == "round":
            return self._ball(t, under if under is not None else t["ground_m"])
        if t["does"] == "line" and not t["part"]:
            return self._long(t)
        if t["form"] in ("gable", "hip") and len(P) == 4:
            (a, b), up = t["ridge"], lambda p: [*p, low]
            A, B, C, D, a, b = *map(up, P), [*a, high], [*b, high]
            tops = [[A, B, b, a], [C, D, a, b]] + ([[B, C, b], [D, A, a]] if t["form"] == "hip" else [])
            ends = {} if t["form"] == "hip" else {1: b, 3: a}  # the triangle of a gable is one with the wall under it
            z = lambda p: low
        else:
            if t["form"] == "lean" and "up" in t:
                d, (m, n) = t["up"], _along(P, t["up"])
                z = lambda p: low + (high - low) * (p[0] * d[0] + p[1] * d[1] - m) / ((n - m) or 1)
            elif t.get("follows"):
                z = lambda p: g(*p) + low - t["ground_m"]
            else:
                top = self._carried(t)
                z = lambda p: top
            tops, ends = [[[*p, z(p)] for p in P]], {}
        if over := self._over(t):
            return self._roofed(t, over, z)
        out, side = [("top", f) for f in tops], "curve" if len(P) == 24 else "wall"  # the side of a round thing has no edges
        if t["does"] == "covered":  # a roof with nothing under it; its posts are drawn only once seen, for it may be the end of the roof of a shed
            thick = (low - under) if under is not None else self.set["roof_thick_m"]
            thick = max(.02, thick)
            out += [("wall", [[*p, z(p) - thick], [*q, z(q) - thick], [*q, z(q)], *([ends[i]] if i in ends else []), [*p, z(p)]]) for i, (p, q) in enumerate(zip(P, P[1:] + P[:1]))]
            h = self.set["post_width_m"] / 2
            for x, y in () if not t["posts"] else P[::6] if len(P) == 24 else P:
                C = [[x - h, y - h], [x + h, y - h], [x + h, y + h], [x - h, y + h]]
                out += [("post", [[*p, g(x, y)], [*q, g(x, y)], [*q, z((x, y)) - thick], [*p, z((x, y)) - thick]]) for p, q in zip(C, C[1:] + C[:1])]
            return out
        foot = lambda p: g(*p) if under is None else z(p) - max(.02, low - under)  # what is carried is as thick everywhere
        return out + [(side, [[*p, foot(p)], [*q, foot(q)], [*q, z(q)], *([ends[i]] if i in ends else []), [*p, z(p)]]) for i, (p, q) in enumerate(zip(P, P[1:] + P[:1]))]

    @cached_property
    def _roofs(self):
        return [r for r in self.things if r["does"] == "covered" and r["under_m"] is not None and r["form"] in ("flat", "lean") and r["low_m"] is not None and r["high_m"] is not None]

    def _carried(self, t):
        """The top of a post that stands under a roof whose underside is known is that underside, for both are the same place."""
        P, low = t["points"], t["low_m"]
        x, y = (sum(p[k] for p in P) / len(P) for k in (0, 1))
        for r in self._roofs if t["does"] == "closed" and slender(t) else ():
            if r["id"] != t["id"]:
                near = 0 if inside(r["points"], x, y) else min(math.dist((x, y), _mid(a, b, max(0, min(1, ((x - a[0]) * (b[0] - a[0]) + (y - a[1]) * (b[1] - a[1])) / (math.dist(a, b) ** 2 or 1))))) for a, b in zip(r["points"], r["points"][1:] + r["points"][:1]))
                z = self.beneath(r, x, y)
                if near < .3 and abs(z - low) < .6:
                    return z
        return low

    @staticmethod
    def beneath(r, x, y):
        """The underside of a roof on posts at a place."""
        if "up" not in r:
            return r["under_m"]
        m, n = _along(r["points"], r["up"])
        return r["under_m"] + (r["high_m"] - r["low_m"]) * max(0, min(1, (x * r["up"][0] + y * r["up"][1] - m) / ((n - m) or 1)))

    def _over(self, t):
        """All that the roof of a building covers, once it is said to go beyond its walls. Smaller than them, it is a cover laid on a
        part of the roof, which `shapes` draws."""
        over = next(e for e in self.site["elements"] if e["id"] == t["id"]).get("roof", {}).get("over")
        alone = over and not t["part"] and t["form"] != "round" and len(t["points"]) == 4 and sum(o["id"] == t["id"] for o in self.things) == 1
        O = [list(p) for p in outline(over)] if alone else None
        return O if O and abs(_area(O)) >= abs(_area(t["points"])) else None

    def _roofed(self, t, O, z):
        """Walls, and one roof that goes beyond them: its slopes go on at the same angle, and it has the thickness of a roof."""
        P, low, high, g, thick = t["points"], t["low_m"], t["high_m"], self.ground, self.set["roof_thick_m"]
        if t["form"] in ("gable", "hip"):
            a, b = t["ridge"]
            l = math.dist(a, b) or 1
            u = ((b[0] - a[0]) / l, (b[1] - a[1]) / l)
            along, aside = lambda p: (p[0] - a[0]) * u[0] + (p[1] - a[1]) * u[1], lambda p: (p[1] - a[1]) * u[0] - (p[0] - a[0]) * u[1]
            half = max(abs(aside(p)) for p in P) or 1
            z = lambda p: high - (high - low) * abs(aside(p)) / half
            A, B, C, D = sorted(O, key=lambda p: (aside(p) > 0, along(p) * (1 if aside(p) > 0 else -1)))  # one side then the other, turning
            if t["form"] == "gable":  # the ridge goes as far as the roof
                cut = lambda p, q: _mid(p, q, aside(p) / (aside(p) - aside(q)) if aside(p) * aside(q) < 0 else .5)
                a, b = cut(D, A), cut(B, C)
            A, B, C, D, a, b = *([*p, z(p)] for p in (A, B, C, D)), [*a, high], [*b, high]
            tops, ring = [[A, B, b, a], [C, D, a, b]], [A, B, C, D]
            if t["form"] == "hip":
                tops += [[B, C, b], [D, A, a]]
            else:
                ring = [A, B, b, C, D, a]
        else:
            ring = [[*p, z(p)] for p in O]
            tops = [ring]
        down = lambda p: [*p[:2], p[2] - thick]
        ends = {1: t["ridge"][1], 3: t["ridge"][0]} if t["form"] == "gable" else {}  # the wall goes up to the ridge there
        return [("top", f) for f in tops] + [("under", [down(p) for p in f]) for f in tops] + [("eaves", [down(p), down(q), q, p]) for p, q in zip(ring, ring[1:] + ring[:1])] + [
            ("wall", [[*p, g(*p)], [*q, g(*q)], down([*q, z(q)]), *([down([*ends[i], high])] if i in ends else []), down([*p, z(p)])]) for i, (p, q) in enumerate(zip(P, P[1:] + P[:1]))]

    def _long(self, t):
        """A fence or a wall: as thick as it is drawn, following the ground when its height does."""
        e = next(e for e in self.site["elements"] if e["id"] == t["id"])
        h, g, out = e.get("thickness_m", self.set["line_thickness_m"]) / 2, self.ground, []
        for a, b in zip(t["points"], t["points"][1:]):
            l = math.dist(a, b)
            if not l:
                continue
            nx, ny, n = -(b[1] - a[1]) / l * h, (b[0] - a[0]) / l * h, max(1, math.ceil(l / 2))
            C = [_mid(a, b, k / n) for k in range(n + 1)]
            z = lambda p: g(*p) + t["low_m"] - t["ground_m"] if t["follows"] else t["low_m"]
            foot = lambda p, side: min(g(*p), g(p[0] + side * .5 * nx / h, p[1] + side * .5 * ny / h))  # one side of a wall that holds the ground is lower
            for p, q in zip(C, C[1:]):
                (x, y), (v, w) = p, q
                A, B, D, F = [x + nx, y + ny], [v + nx, w + ny], [v - nx, w - ny], [x - nx, y - ny]
                out += [("top", [[*A, z(p)], [*B, z(q)], [*D, z(q)], [*F, z(p)]]), ("wall", [[*A, foot(p, 1)], [*B, foot(q, 1)], [*B, z(q)], [*A, z(p)]]), ("wall", [[*F, foot(p, -1)], [*D, foot(q, -1)], [*D, z(q)], [*F, z(p)]])]
            for p in (C[0], C[-1]):
                out.append(("wall", [[p[0] + nx, p[1] + ny, g(*p)], [p[0] - nx, p[1] - ny, g(*p)], [p[0] - nx, p[1] - ny, z(p)], [p[0] + nx, p[1] + ny, z(p)]]))
        return out

    def _ball(self, t, under, n=12, rings=6):
        """A crown: round from above, and from its underside to its top."""
        P = t["points"]
        x, y = (sum(p[k] for p in P) / len(P) for k in (0, 1))
        r, mid, half = sum(math.dist(p, (x, y)) for p in P) / len(P), (t["low_m"] + under) / 2, (t["low_m"] - under) / 2
        at = lambda i, j: [x + r * math.sin(math.pi * i / rings) * math.cos(2 * math.pi * j / n), y + r * math.sin(math.pi * i / rings) * math.sin(2 * math.pi * j / n), mid + half * math.cos(math.pi * i / rings)]
        return [("top", [at(i, j), at(i, j + 1), at(i + 1, j + 1), at(i + 1, j)] if 0 < i < rings - 1 else [at(i, j), at(i + 1, j + 1), at(i + 1, j)] if not i else [at(i, j), at(i, j + 1), at(i + 1, j)]) for i in range(rings) for j in range(n)]

    def _upper(self, t):
        """The high edge of a roof with one slope."""
        if "up" in t:
            return max(zip(t["points"], t["points"][1:] + t["points"][:1]), key=lambda s: sum(p[k] * t["up"][k] for p in s for k in (0, 1)))

    def told(self):
        """The things as figures, for another program: heights from the zero of the plan."""
        r = lambda v: None if v is None else round(v, 3)
        return [{**{k: t[k] for k in ("id", "name", "part", "does", "look", "form", "state")}, "points": [[r(v) for v in p] for p in t["points"]], "ground_m": r(t["ground_m"]), **{k: r(t[k]) for k in ("low_m", "high_m", "under_m")},
                 "ridge": (edge := t["ridge"] or self._upper(t)) and [[r(v) for v in p] for p in edge], "margins_m": {k: r(v) for k, v in t["margins_m"].items()}} for t in self.things if "lies" not in t]


def plans(site_path):
    """The other plans of the same place, in another season for instance: {name: file}. The photos, the marks and the heights are common."""
    folder = os.path.join(photos.folder(site_path), "plans")
    return {f[:-5]: os.path.join(folder, f) for f in sorted(os.listdir(folder) if os.path.isdir(folder) else ()) if f.endswith(".json")}


def scene(site_path, site=None, solids=None, plan=""):
    kept, others = net.load(site_path), plans(site_path)
    if plan and plan not in others:
        raise ValueError(f"no plan is called {plan}")
    S = Scene(site or sitefile.load(others[plan] if plan else site_path), photos.load(site_path), kept["marks"], load(site_path) if solids is None else solids, kept["ties"], net.heights(site_path), plan)
    S.plans = list(others)
    return S
