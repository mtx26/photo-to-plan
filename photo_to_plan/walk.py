"""From the drawn plan to the walking model: what stops a person, what lets one through, and why.

The model is never saved: the engine and the editor both compute it here, so a correction lives on the element it corrects.
"""
import heapq
import math
from functools import lru_cache

from . import quick
from .site import SETTINGS

AUTO = {"enclosed": "outline", "line": "closed", "closed": "closed", "covered": "posts", "ground": "free", "movable": "free"}
HIDES = ("enclosed", "line", "closed")  # a camera does not see past these, unless corrected


def inside(P, x, y):
    r = False
    for (x1, y1), (x2, y2) in zip(P, P[1:] + P[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            r = not r
    return r


def crosses(P, zone, line=False):
    """Whether a side of an outline, or of a line, crosses a side of a zone."""
    turn = lambda a, b, c: (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    sides, round_it = list(zip(P, P[1:] if line else P[1:] + P[:1])), list(zip(zone, zone[1:] + zone[:1]))
    return any(turn(a, b, c) * turn(a, b, d) < 0 and turn(c, d, a) * turn(c, d, b) < 0 for a, b in sides for c, d in round_it)


def touches(P, zone, line=False):
    """Whether an outline, or a line, has a part in a zone."""
    return any(inside(zone, *p) for p in P) or not line and any(inside(P, *p) for p in zone) or crosses(P, zone, line)


def nearest(P, x, y):
    """Closest point of a line of several segments: its distance, its position, and the angle of the line there."""
    best = (1e9, x, y, 0)
    for (x1, y1), (x2, y2) in zip(P, P[1:]):
        dx, dy = x2 - x1, y2 - y1
        l = dx * dx + dy * dy
        t = max(0, min(1, ((x - x1) * dx + (y - y1) * dy) / l)) if l else 0
        u, v = x1 + t * dx, y1 + t * dy
        d = math.hypot(x - u, y - v)
        if d < best[0]:
            best = d, u, v, math.degrees(math.atan2(dy, dx))
    return best


def near(P, x, y):
    return nearest(P, x, y)[0]


def between(P, a, b):
    """The edge of an outline from a place to another, the shorter way round: both are brought onto it, its corners between them are kept."""
    ring, at = [*P, P[0]], [0]
    for p, q in zip(ring, ring[1:]):
        at.append(at[-1] + math.dist(p, q))

    def on(p):
        i, (_, x, y, _) = min(((i, nearest(ring[i:i + 2], *p)) for i in range(len(P))), key=lambda o: o[1][0])
        return [x, y], at[i] + math.dist(ring[i], (x, y))
    (a, i), (b, j), whole = on(a), on(b), at[-1]
    there = (j - i) % whole
    if there <= whole / 2:
        mid = sorted(((s - i) % whole, p) for s, p in zip(at, P) if 0 < (s - i) % whole < there)
    else:
        mid = sorted(((i - s) % whole, p) for s, p in zip(at, P) if 0 < (i - s) % whole < whole - there)
    L = [a, *(list(p) for _, p in mid), b]
    return [p for k, p in enumerate(L) if not k or math.dist(p, L[k - 1]) > .005]


def core(P, precision=.01):
    """The point of a shape farthest from its edge, and that distance: the largest circle that fits inside."""
    return _core(tuple(map(tuple, P)), precision)


@lru_cache(maxsize=16384)  # the editor asks again for every shape at every change
def _core(P, precision):
    if told := quick.core(P, precision):
        return told
    P = list(P)
    ring = P + P[:1]
    depth = lambda x, y: near(ring, x, y) * (1 if inside(P, x, y) else -1)
    X, Y = [p[0] for p in P], [p[1] for p in P]
    w, h = max(X) - min(X), max(Y) - min(Y)
    half = max(min(w, h), max(w, h) / 50) / 2
    if not half:
        return P[0], 0
    todo = []

    def look(x, y, half):  # no point of this square can be deeper than its centre plus half its diagonal
        d = depth(x, y)
        heapq.heappush(todo, (-d - half * math.sqrt(2), x, y, half, d))
        return d, x, y

    best = max(look(min(X) + half * (2 * i + 1), min(Y) + half * (2 * j + 1), half) for i in range(math.ceil(w / half / 2)) for j in range(math.ceil(h / half / 2)))
    for _ in range(20000):  # bounds the work on a huge or twisted shape; the best found so far is kept
        if not todo:
            break
        limit, x, y, half, _d = heapq.heappop(todo)
        if -limit <= best[0] + precision:
            break
        best = max(best, *(look(x + i * half / 2, y + j * half / 2, half / 2) for i in (-1, 1) for j in (-1, 1)))
    step = precision
    while step > 1e-5:  # finish by small steps: a shape exactly as wide as a stride must not measure less
        d, x, y = best
        best = max(best, *((depth(x + i * step, y + j * step), x + i * step, y + j * step) for i, j in ((-1, 0), (1, 0), (0, -1), (0, 1))))
        if best[0] <= d:
            step /= 2
    return (best[1], best[2]), max(0, best[0])


def outline(shape):
    if shape["form"] == "points":
        return shape["points"]
    l, w, a = shape["length_m"] / 2, shape["width_m"] / 2, math.radians(shape["angle_deg"])
    if shape["form"] == "rectangle":
        UV = ((-l, -w), (l, -w), (l, w), (-l, w))
    else:
        UV = [(l * math.cos(k * math.pi / 12), w * math.sin(k * math.pi / 12)) for k in range(24)]
    return [[shape["x"] + u * math.cos(a) - v * math.sin(a), shape["y"] + u * math.sin(a) + v * math.cos(a)] for u, v in UV]


def model(site):
    """Barriers (lines), objects (areas), passages (openings in the lines) and places, from the elements of a readable site.

    made: for each element, what it becomes (kind), what it would become without its correction (auto), and its width when that decided.
    problems: what a person should look at, in English and in French.
    """
    s = {**SETTINGS, **site.get("settings", {})}
    barriers, objects, places, made, problems = [], [], [], {}, []
    for e in site["elements"]:
        P, fix, does = outline(e["shape"]), e.get("fix", {}), e["does"]
        width = None
        if does == "go_around":
            width = round(2 * core(P)[1] if e["shape"]["form"] == "points" else min(e["shape"]["length_m"], e["shape"]["width_m"]), 2)
            auto = "step_over" if width < s["stride_m"] else "closed"
        else:
            auto = AUTO[does]
        kind, see = fix.get("walk", auto), fix.get("see_through", does not in HIDES)
        made[e["id"]] = {"auto": auto, "kind": kind, "see_through": see, "width_m": width}
        base = {"id": e["id"], "see_through": see}
        thickness = e.get("thickness_m", s["line_thickness_m"])
        if kind == "outline":
            # shortcut: an enclosed space drawn around another one can get its point inside it; draw them side by side until rooms matter
            x, y = core(P, .1)[0]
            barriers.append({**base, "points": P + P[:1], "thickness_m": thickness, "kind": "closed"})
            places.append({"id": e["id"], "name": e["name"], "x": x, "y": y, "indoors": True, "home": e.get("home", False)})
        elif kind == "posts":
            h = s["post_width_m"] / 2
            for x, y in P[::6] if e["shape"]["form"] == "ellipse" else P:
                objects.append({**base, "points": [[x - h, y - h], [x + h, y - h], [x + h, y + h], [x - h, y + h]], "kind": "closed"})
        elif kind != "free" and does == "line":
            barriers.append({**base, "points": P, "thickness_m": thickness, "kind": kind})
        elif kind != "free":
            objects.append({**base, "points": P, "kind": kind})
    passages = []
    for o in site["openings"]:
        d, x, y, angle = min((nearest(b["points"], o["x"], o["y"]) for b in barriers), default=(1e9, 0, 0, 0))
        if d > s["opening_reach_m"]:
            x, y, angle = o["x"], o["y"], 0
            problems.append({"id": o["id"], "en": f"{o['name']}: no line close to this opening", "fr": f"{o['name']} : aucune ligne près de cette ouverture"})
        passages.append({"id": o["id"], "name": o["name"], "x": x, "y": y, "angle_deg": o.get("angle_deg", angle), "width_m": o["width_m"]})
    places += [{**p, "indoors": False} for p in site["spaces"]]
    return {"barriers": barriers, "objects": objects, "passages": passages, "places": places, "made": made, "problems": problems}
