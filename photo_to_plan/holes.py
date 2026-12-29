"""The places of a plan where nothing is drawn, so that the bare paper is seen in 3D: a strip between two grounds, a corner nobody drew. And
the slits of the ground itself. It is told, never filled: only who looks at the photos knows what is there."""
import math
import re

from .model import _on, _shares
from .walk import inside, near, outline

try:
    from PIL import Image, ImageDraw
except ImportError:
    Image = None

FINEST, WIDEST = .02, 1600  # metres and points of the picture the plan is painted in: two grounds closer than one point touch
LEAST_M2, LEAST_M = .02, .03  # a hole smaller, or narrower, is not seen
REST, CELL = .02, .5  # metres: what is less high above something lies on it; the side of the squares in which triangles are looked for
STEP = .01  # metres: a slit in the ground less high is not seen
COVERS = ("ground", "go_around", "closed", "enclosed")  # a roof on posts or a car hides the ground from above only


def _covers(site):
    return [(e, [tuple(p) for p in outline(e["shape"])]) for e in site["elements"] if e["look"] not in ("invisible", "steps") and (e["does"] in COVERS or e["does"] == "line")]


def empty(site, zone=None):
    """[{"place", "area_m2", "wide_m", "long_m", "beside", "d"}], the largest first: `d`, its form as an SVG path in metres."""
    Z = [tuple(p) for p in zone or ((0, 0), (site["extent"]["width_m"], 0), (site["extent"]["width_m"], site["extent"]["height_m"]), (0, site["extent"]["height_m"]))]
    (x0, x1), (y0, y1) = ((min(v), max(v)) for v in zip(*Z))
    u = max(FINEST, (x1 - x0) / WIDEST, (y1 - y0) / WIDEST)
    im = Image.new("L", (math.ceil((x1 - x0) / u) or 1, math.ceil((y1 - y0) / u) or 1))
    d, on = ImageDraw.Draw(im), lambda P: [(max(-1e6, min(1e6, (x - x0) / u)), max(-1e6, min(1e6, (y - y0) / u))) for x, y in P]
    d.polygon(on(Z), fill=1)
    L = _covers(site)
    for e, P in L:
        if e["does"] == "line":
            d.line(on(P), fill=0, width=max(1, round(e.get("thickness_m", 0) / u)))
        elif len(P) > 2:
            d.polygon(on(P), fill=0)
    data, W, root, runs, before = im.tobytes(), im.width, [], [], []

    def top(i):
        while root[i] != i:
            root[i] = i = root[root[i]]
        return i
    for y in range(im.height):  # the empty points of a line, joined to those that touch them on the line before
        now, k = [], 0
        for m in re.finditer(b"\x01+", data[y * W:(y + 1) * W]):
            a, b, i = m.start(), m.end(), len(root)
            root.append(i)
            while k < len(before) and before[k][1] <= a:
                k += 1
            for q in before[k:]:
                if q[0] >= b:
                    break
                root[top(q[2])] = top(i)
            now.append((a, b, i))
        runs += [(y, *r) for r in now]
        before = now
    G = {}
    for y, a, b, i in runs:
        G.setdefault(top(i), []).append((y, a, b))
    out = []
    for R in G.values():
        n, tall = sum(b - a for _, a, b in R), R[-1][0] - R[0][0] + 1
        long = max(math.hypot(max(b for *_, b in R) - min(a for _, a, _ in R), tall), 1) * u
        area = n * u * u
        wide = min(area / long * (1 if area / long < .5 * long else math.sqrt(2)), long)
        if area < LEAST_M2 or wide < LEAST_M:
            continue
        half = 0  # the middle of its widest line, near half of its area: always in it
        for y, a, b in R:
            half += b - a
            if half * 2 >= n:
                break
        y, a, b = max((r for r in R if abs(r[0] - y) <= max(1, tall / 8)), key=lambda r: r[2] - r[1])
        x, y = x0 + (a + b) / 2 * u, y0 + (y + .5) * u
        boxes, open_ = [], {}  # the same width on several lines makes one rectangle
        for r, a, b in R:
            s = open_.get((a, b))
            if s and s[1] == r:
                s[1] = r + 1
                continue
            if s:
                boxes.append((a, b, *s))
            open_[a, b] = [r, r + 1]
        boxes += [(*k, *v) for k, v in open_.items()]
        by = sorted((near(P if e["does"] == "line" else [*P, P[0]], x, y), e["name"]) for e in site["elements"] for P in [[tuple(p) for p in outline(e["shape"])]] if len(P) > 1)
        out.append({"place": [round(x, 2), round(y, 2)], "area_m2": round(area, 2), "wide_m": round(wide, 2), "long_m": round(long, 2), "beside": list(dict.fromkeys(name for _, name in by))[:3],
                    "d": "".join(f"M{x0 + a * u:.2f} {y0 + r * u:.2f}H{x0 + b * u:.2f}V{y0 + t * u:.2f}H{x0 + a * u:.2f}Z" for a, b, r, t in boxes)})
    return sorted(out, key=lambda o: -o["area_m2"])


def slits(site, parts):
    """[{"place", "high_m", "of"}]: where two triangles of one ground meet at different heights, with nothing standing there that holds the ground.
    The bed of a pond has upright banks: they are no slits."""
    holds = [P if e["does"] == "line" else [*P, P[0]] for e, P in _covers(site) if e["does"] in ("line", "enclosed", "closed")]
    out = []
    for o in parts:
        if o["told"].get("bed") or o["told"].get("state") != "flat" and o["told"].get("does") != "land" or not o.get("triangles"):
            continue
        key, seen = lambda p: tuple(round(v, 4) for v in p), {}
        for T in o["triangles"]:
            for a, b in zip(T, (*T[1:], T[0])):
                if math.dist(a[:2], b[:2]) > 1e-3:
                    e = frozenset((key(a), key(b)))
                    seen[e] = None if e in seen else (a, b)
        lone, cells = [e for e in seen.values() if e], {}  # shared by no other triangle: the end of this ground, or a slit
        for a, b in lone:
            for i in range(math.floor(min(a[0], b[0])), math.floor(max(a[0], b[0])) + 1):
                for j in range(math.floor(min(a[1], b[1])), math.floor(max(a[1], b[1])) + 1):
                    cells.setdefault((i, j), []).append((a, b))
        for p in {p for e in lone for p in e}:
            high = 0
            for a, b in cells.get((math.floor(p[0]), math.floor(p[1])), []):
                l = math.dist(a[:2], b[:2])
                k = ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / l ** 2
                if 0 <= k <= 1 and math.dist(p[:2], [a[i] + k * (b[i] - a[i]) for i in (0, 1)]) < 1e-3:
                    high = max(high, abs(p[2] - a[2] - k * (b[2] - a[2])))
            if high > STEP and not any(near(P, *p[:2]) < .1 for P in holds if len(P) > 1):
                if not (one := next((s for s in out if s["of"] == o["name"] and math.dist(s["place"], p[:2]) < .5), None)):  # a slit has many corners
                    out.append(one := {"place": [round(v, 2) for v in p[:2]], "high_m": 0, "of": o["name"]})
                one["high_m"] = max(one["high_m"], round(high, 3))
    return sorted(out, key=lambda s: -s["high_m"])


def floats(parts, zone=None):
    """[{"thing", "id", "place", "gap_cm", "above"}], the widest gap first: each thing, or piece of its model, with nothing under its foot
    from REST on, and that touches nothing that stands. Two triangles touch when their boxes do, REST apart: what hangs very near something is taken as held."""
    near_it = [(min(v) - CELL, max(v) + CELL) for v in zip(*zone)] if zone else [(-math.inf, math.inf)] * 2
    pieces, cells = [], {}  # pieces: (part, triangles); cells: the triangles over each square of the plan, with the piece they are of
    for o in parts:
        stands, T = "painted" in o, [t for q in o.get("painted", [o]) for t in q["triangles"]]
        if not any(all(min(p[k] for p in t) <= b and max(p[k] for p in t) >= a for k, (a, b) in enumerate(near_it)) for t in T):
            continue
        root = {}

        def top(p):
            while root.setdefault(p, p) != p:
                root[p] = p = root[root[p]]
            return p
        key, G = lambda p: tuple(round(v, 3) for v in p), {}
        for t in T if stands else ():
            a, b, c = map(key, t)
            root[top(b)] = root[top(c)] = top(a)
        for t in T:
            G.setdefault(top(key(t[0])) if stands else 0, []).append(t)
        pieces += [(o, L) for L in G.values()]
    box = lambda t: [(min(v), max(v)) for v in zip(*t)]
    over = lambda B: ((i, j) for i in range(math.floor((B[0][0] - REST) / CELL), math.floor((B[0][1] + REST) / CELL) + 1) for j in range(math.floor((B[1][0] - REST) / CELL), math.floor((B[1][1] + REST) / CELL) + 1))
    for n, (_, L) in enumerate(pieces):
        for t in L:
            B = box(t)
            for k in over(B):
                cells.setdefault(k, []).append((n, t, B))
    up = {}
    for n, (o, L) in enumerate(pieces):
        P = {p for t in L for p in map(tuple, t)}
        x, y = (sum(p[k] for p in P) / len(P) for k in (0, 1))
        if "painted" not in o or zone and not inside(zone, x, y):
            continue
        low, high = min(p[2] for p in P), max(p[2] for p in P)
        foot = sorted({p[:2] for p in P if p[2] < low + REST})
        foot = [*foot[::max(1, len(foot) // 12)], tuple(sum(v) / len(foot) for v in zip(*foot))]
        gap = None
        for q in foot:
            for m, t, B in cells.get((math.floor(q[0] / CELL), math.floor(q[1] / CELL)), ()):
                if m != n and B[2][0] <= high and all(a <= v <= b for v, (a, b) in zip(q, B)) and min(_shares(t, *q)) >= -1e-9 and (z := _on(t, *q)) <= high and (gap is None or low - z < gap[0]):
                    gap = low - z, pieces[m][0]["name"]
        if gap and gap[0] > REST:
            up[n] = {"thing": o["name"], "id": o["told"].get("id"), "place": [round(x, 2), round(y, 2)], "gap_cm": round(gap[0] * 100), "above": gap[1]}
    touch = {n: {m for t in pieces[n][1] for B in [box(t)] for k in over(B) for m, _, C in cells[k] if m != n and all(a <= d + REST and c <= b + REST for (a, b), (c, d) in zip(B, C))} for n in up}
    while held := [n for n in up if touch[n] - up.keys()]:  # by what stands, then by what that holds
        for n in held:
            del up[n]
    return sorted(up.values(), key=lambda o: -o["gap_cm"])
