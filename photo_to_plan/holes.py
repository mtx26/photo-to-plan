"""The places of a plan where nothing is drawn, so that the bare paper is seen in 3D: a strip between two grounds, a corner nobody drew. The
slits of the ground itself. And the things that rest on nothing, are under the ground, or go into another. It is told, never filled: only who looks at the photos knows what is there."""
import bisect
import functools
import hashlib
import itertools
import math
import pickle
import re
from collections import Counter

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
SHIFT = .4871  # of a point of the net: its lines go through no edge that two triangles share
NET = 24  # lines at most along each side of what two things may share
DEEP = .05  # metres: what is less deep in the ground, or in another thing, is only set in it
SOFT, HOLLOW = ("leaves", "bark", "grass", "mesh", "earth", "gravel", "gravel_dark", "water"), ("enclosed", "covered", "movable")  # what other things grow in, lean on or stand in; and what is made to have things inside
COVERS = ("ground", "go_around", "closed", "enclosed")  # a roof on posts or a car hides the ground from above only


def _covers(site):
    return [(e, [tuple(p) for p in outline(e["shape"])]) for e in site["elements"] if e["look"] not in ("invisible", "steps") and (e["does"] in COVERS or e["does"] == "line")]


def _wide(area, long):
    return min(area / long * (1 if area / long < .5 * long else math.sqrt(2)), long)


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
    land, (width, height) = Image.new("L", im.size), (site["extent"][k] for k in ("width_m", "height_m"))  # a zone may go beyond the plan, where nothing is drawn
    ImageDraw.Draw(land).polygon(on([(0, 0), (width, 0), (width, height), (0, height)]), fill=255)
    im = Image.composite(im, Image.new("L", im.size), land)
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
        wide = _wide(area, long)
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
    return _open(site, map(_steps, parts))


def _open(site, steps):
    holds = [P if e["does"] == "line" else [*P, P[0]] for e, P in _covers(site) if e["does"] in ("line", "enclosed", "closed")]
    out = []
    for name, p, high in itertools.chain(*steps):
        if not any(near(P, *p[:2]) < .1 for P in holds if len(P) > 1):
            if not (one := next((s for s in out if s["of"] == name and math.dist(s["place"], p[:2]) < .5), None)):  # a slit has many corners
                out.append(one := {"place": [round(v, 2) for v in p[:2]], "high_m": 0, "of": name})
            one["high_m"] = max(one["high_m"], round(high, 3))
    return sorted(out, key=lambda s: -s["high_m"])


def _steps(o):
    """[(its name, a corner, how high)]: where a ground meets itself at another height."""
    out = []
    if not o["told"].get("bed") and (o["told"].get("state") == "flat" or o["told"].get("does") == "land") and o.get("triangles"):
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
            if high > STEP:
                out.append((o["name"], p, high))
    return out


def near_zone(parts, zone=None):
    """The parts that reach a zone, or nearly: the others say nothing of it."""
    if not zone:
        return parts
    (x0, x1), (y0, y1) = ((min(v) - CELL, max(v) + CELL) for v in zip(*zone))
    return [o for o in parts if (E := o["ends"]) and E[0][0] <= x1 and E[-1][0] >= x0 and E[0][1] <= y1 and E[-1][1] >= y0]


KEPT = 30000  # answers, some 500 bytes each: 15 MB
_kept = {}  # {what was asked, of which things as they were: the answer}. Few things change between two searches, and a copy of a plan is nearly the same


def _known(key):
    if key in _kept:
        _kept[key] = _kept.pop(key)  # the latest last
        return True


def wrong(site, parts, zone, places):
    """All that is wrong but the empty places, and how high the land is at these: in a process of its own, from the parts as `built` gives them.
    What is said of a thing depends on it and on what is around: it is worked out again when one of these is no longer the same bytes."""
    told = _searched(site, parts, zone, places)
    kept = pickle.dumps(dict(itertools.islice(_kept.items(), max(0, len(_kept) - KEPT), None)))  # copied together: they lie among all that was opened for them, and would hold 60 MB of it
    _kept.clear()
    _kept.update(pickle.loads(kept))
    return told


def _searched(site, parts, zone, places):
    marks, opened = [hashlib.sha1(o["packed"]).digest() for o in parts], functools.cache(lambda i: pickle.loads(parts[i]["packed"]))
    once = lambda key, work: _kept[key] if _known(key) else _kept.setdefault(key, work())
    painted = [once(("painted", k), lambda: "painted" in opened(i)) for i, k in enumerate(marks)]
    here = [i for i, k in enumerate(marks) if parts[i]["ends"] and (not zone or once(("near", k, repr(zone)), lambda: _reaches(opened(i), zone)))]
    boxes = {i: [q for a, b in zip(parts[i]["ends"][0], parts[i]["ends"][-1]) for q in (a, b)] for i in here}
    around, pairs = {}, {}
    for i in (i for i in here if painted[i]):
        x0, x1, y0, y1, z0, z1 = boxes[i]
        x0, x1, y0, y1 = x0 - 2 * REST, x1 + 2 * REST, y0 - 2 * REST, y1 + 2 * REST
        L = around[i] = [i, *(j for j in here if boxes[j][0] <= x1 and boxes[j][1] >= x0 and boxes[j][2] <= y1 and boxes[j][3] >= y0 and j != i)]
        pairs |= {(i, j): (marks[i], marks[j]) for j in L if j > i and painted[j] and parts[i]["told"].get("id") != parts[j]["told"].get("id") and boxes[j][4] < z1 and boxes[j][5] > z0}
    of = {i: hashlib.sha1(b"%d" % sum(j < i for j in L) + b"".join(marks[j] for j in L)).digest() for i, L in around.items()}  # their order too: of two as high, the first is named
    lone, new = {i for i, k in of.items() if not _known(k)}, {q for q, k in pairs.items() if not _known(k)}
    need = sorted({j for i in lone for j in around[i]}.union(*new))
    pieces, cells = pieces_of([opened(i) for i in need], squares=bool(lone))
    which = {id(opened(i)): i for i in need}
    if lone:
        up, under = _hung(pieces, cells, todo := {id(opened(i)) for i in lone}), _under(pieces, cells, todo)
        for i in lone:
            at = {id(opened(j)): n for n, j in enumerate(around[i])}
            of_it = lambda D: {k: v for (o, k), v in D.items() if which[o] == i}
            _kept[of[i]] = ({k: (*v, [(at[o], m) for o, m in T]) for k, (*v, T) in of_it(up).items()}, of_it(under))
    if new:
        met = {q: [] for q in new}
        for (x, o, k), (x_, o_, k_), *more in _met(pieces, lambda o, other: tuple(sorted((which[id(o)], which[id(other)]))) in new):
            q = i, j = tuple(sorted((which[o], which[o_])))
            met[q].append(((x, which[o] == j, k), (x_, which[o_] == j, k_), *more))
        for q, L in met.items():
            _kept[pairs[q]] = L
    up = {(i, k): (*v, [(L[n], m) for n, m in T]) for i, L in around.items() for k, (*v, T) in _kept[of[i]][0].items()}
    under = [v for i in around for v in _kept[of[i]][1].values()]
    met = sorted((((x, q[j], k), (x_, q[j_], k_), *more) for q, key in pairs.items() for (x, j, k), (x_, j_, k_), *more in _kept[key]), key=lambda m: m[:2])
    slits_ = _open(site, [once(("steps", k), lambda: _steps(opened(i))) for i, k in enumerate(marks)])
    land = [T for i, o in enumerate(parts) if o["told"].get("does") == "land" for T in opened(i)["triangles"]]
    return ([round(next((_on(T, *p) for T in land if min(_shares(T, *p)) >= 0), 0), 2) for p in places],
            {"slits": [o for o in slits_ if not zone or inside(zone, *o["place"])], "floating": by_thing(_in_the_air(up, zone)), "buried": by_thing(_deepest(under, zone)), "crossing": _worst(met, zone)})


def by_thing(L):
    """One line for each thing: its worst piece, which comes first, and how many of its pieces are so."""
    out = {}
    for o in L:
        one = out.setdefault(o["id"], {**o, "pieces": 0})
        one["pieces"] += 1
    return [{k: v for k, v in o.items() if k != "pieces" or v > 1} for o in out.values()]


def _box(t):
    return [(min(v), max(v)) for v in zip(*t)]


def _over(B):
    return ((i, j) for i in range(math.floor((B[0][0] - REST) / CELL), math.floor((B[0][1] + REST) / CELL) + 1) for j in range(math.floor((B[1][0] - REST) / CELL), math.floor((B[1][1] + REST) / CELL) + 1))


def _all(o):
    return [t for q in o.get("painted", [o]) for t in q["triangles"]]


def _reaches(o, zone):
    near_it = [(min(v) - CELL, max(v) + CELL) for v in zip(*zone)]
    return any(all(min(p[k] for p in t) <= b and max(p[k] for p in t) >= a for k, (a, b) in enumerate(near_it)) for t in _all(o))


def pieces_of(parts, zone=None, squares=True):
    """What `floats`, `buried` and `crossing` look at, worked out once: the pieces, (part, triangles), and the triangles over each square of the plan, with the piece they are of."""
    pieces, cells = [], {}
    for o in parts:
        stands, T = "painted" in o, _all(o)
        if not T or zone and not _reaches(o, zone):
            continue
        root, known = {}, {}

        def top(p):
            while root.setdefault(p, p) != p:
                root[p] = p = root[root[p]]
            return p

        def key(p):  # a corner is that of many triangles
            p = tuple(p)
            return known.get(p) or known.setdefault(p, (round(p[0], 3), round(p[1], 3), round(p[2], 3)))
        G = {}
        for t in T if stands else ():
            a, b, c = map(key, t)
            if a not in root or root.get(b) != root[a] or root.get(c) != root[a]:
                root[top(b)] = root[top(c)] = top(a)
        for t in T:
            G.setdefault(top(key(t[0])) if stands else 0, []).append(t)
        pieces += [(o, L) for L in G.values()]
    for n, (_, L) in enumerate(pieces if squares else ()):
        for t in L:
            one = n, t, (B := _box(t))
            for k in _over(B):
                cells.setdefault(k, []).append(one)
    return pieces, cells


def _names(pieces):
    """Each piece by its thing and which it is of that one."""
    count = Counter()
    return [(i, (count.update([i]), count[i])[1]) for i in (id(o) for o, _ in pieces)]


def _middle(P):
    return [sum(p[k] for p in P) / len(P) for k in (0, 1)]


def floats(pieces, cells, zone=None):
    """[{"thing", "id", "place", "gap_cm", "above"}], the widest gap first: each thing, or piece of its model, with nothing under its foot
    from REST on, and that touches nothing that stands. Two triangles touch when their boxes do, REST apart: what hangs very near something is taken as held."""
    return _in_the_air(_hung(pieces, cells), zone)


def _in_the_air(up, zone):
    up = {n: v for n, v in up.items() if not zone or inside(zone, *v[0])}
    while held := [n for n, (*_, touch) in up.items() if any(m not in up for m in touch)]:  # by what stands, then by what that holds
        for n in held:
            del up[n]
    return sorted((o for _, o, _ in up.values()), key=lambda o: -o["gap_cm"])


def _hung(pieces, cells, todo=None):
    """{piece: (its middle, what is told of it, the pieces it touches)}, of the things `todo`: those that neither lie on something nor touch a ground, or
    a piece of their own thing that does. Whether another thing they touch stands depends on what is around that one: `_in_the_air` tells."""
    out, there, names = {}, {}, _names(pieces)  # there: {square: {piece: the boxes of its triangles there}}, for the squares that are asked for
    grounds, own, of = {n for n, (o, _) in enumerate(pieces) if "painted" not in o}, set(), None

    def touched(n):
        """The pieces this one touches, or nothing when one is known to stand."""
        got = {n}  # itself, not to be looked at
        for t in pieces[n][1]:
            B = _box(t)
            (x0, x1), (y0, y1), (z0, z1) = ((a - REST, b + REST) for a, b in B)
            for k in _over(B):
                if k not in there:
                    there[k] = by = {}
                    for m, _, C in cells[k]:
                        by.setdefault(m, []).append(C)
                for m, L in there[k].items():
                    if m not in got and any(X[0] <= x1 and X[1] >= x0 and Y[0] <= y1 and Y[1] >= y0 and Z[0] <= z1 and Z[1] >= z0 for X, Y, Z in L):
                        got.add(m)
                        if m in grounds or m in own:
                            return None
        return got - {n}
    for n, (o, L) in enumerate(pieces):
        if n in grounds or todo is not None and id(o) not in todo:
            continue
        if of is not o:
            of, own = o, set()
        if (touch := touched(n)) is None:  # what is under it need not be looked for, which takes the longest
            own.add(n)
            continue
        P = {p for t in L for p in map(tuple, t)}
        low, high = min(p[2] for p in P), max(p[2] for p in P)
        foot = sorted({p[:2] for p in P if p[2] < low + REST})
        foot = [*foot[::max(1, len(foot) // 12)], tuple(sum(v) / len(foot) for v in zip(*foot))]
        gap = None
        for q in foot:
            x_, y_ = q
            for m, t, ((x0, x1), (y0, y1), (z0, _)) in cells.get((math.floor(x_ / CELL), math.floor(y_ / CELL)), ()):
                if x0 <= x_ <= x1 and y0 <= y_ <= y1 and z0 <= high and m != n and min(_shares(t, *q)) >= -1e-9 and (z := _on(t, *q)) <= high and (gap is None or low - z < gap[0]):
                    gap = low - z, pieces[m][0]["name"]
            if gap and gap[0] <= REST:
                break
        if gap and gap[0] > REST:
            x, y = middle = _middle(P)
            out[names[n]] = middle, {"thing": o["name"], "id": o["told"].get("id"), "place": [round(x, 2), round(y, 2)], "gap_cm": round(gap[0] * 100), "above": gap[1]}, [names[m] for m in touch]
        else:
            own.add(n)
    return out


def buried(pieces, cells, zone=None):
    """[{"thing", "id", "place", "deep_cm", "hidden_percent", "under"}], the most hidden first: each thing, or piece of its model, of which more than half
    of the height is below the ground laid there. `deep_cm`: from that ground down to its foot. Water hides nothing: its bed is the ground."""
    return _deepest(_under(pieces, cells).values(), zone)


def _deepest(L, zone):
    return sorted((o for middle, o in L if not zone or inside(zone, *middle)), key=lambda o: (-o["hidden_percent"], -o["deep_cm"]))


def _under(pieces, cells, todo=None):
    """{piece: (its middle, what is told of it)}, of the things `todo`."""
    out, bare = {}, lambda o: "painted" not in o and o["look"] != "water" and o["told"].get("state") != "missing"
    grounds = {k: G for k, L in cells.items() if (G := [(t, *B, pieces[n][0]["name"]) for n, t, B in L if bare(pieces[n][0])])}
    tallest = {k: max(z for *_, (_, z), _ in L) for k, L in grounds.items()}
    for name, (o, L) in zip(_names(pieces), pieces):
        if "painted" not in o or todo is not None and id(o) not in todo:
            continue
        P = sorted({tuple(p) for t in L for p in t})
        x, y = middle = _middle(P)
        low, high = min(p[2] for p in P), max(p[2] for p in P)
        tops = []  # the highest ground at some places of it: on a slope, one alone would mislead
        at = [(px, py, (math.floor(px / CELL), math.floor(py / CELL))) for px, py, _ in P[::max(1, len(P) // 12)]]
        if max(tallest.get(k, low) for *_, k in at) <= low + DEEP:  # nearly all of them: nothing to work out
            continue
        for px, py, k in at:
            tops += sorted((_on(t, px, py), name) for t, (a, b), (c, d), _, name in grounds.get(k, ()) if a <= px <= b and c <= py <= d and min(_shares(t, px, py)) >= -1e-9)[-1:]
        if tops and (deep := sum(z for z, _ in tops) / len(tops) - low) > max(DEEP, (high - low) / 2):
            out[name] = middle, {"thing": o["name"], "id": o["told"].get("id"), "place": [round(x, 2), round(y, 2)], "deep_cm": round(deep * 100), "hidden_percent": round(100 * min(1, deep / max(high - low, 1e-9))), "under": max(tops)[1]}
    return out


def _inside(L, A, C, u):
    """{column: [(from, to)]}: the heights at which the upright lines of a net are inside of a piece."""
    hits, (x0, x1), (y0, y1) = {}, *C[:2]
    for t, B in L:
        if B[0][1] < x0 or B[0][0] > x1 or B[1][1] < y0 or B[1][0] > y1:
            continue
        rows = range(max(0, math.ceil((B[1][0] - y0) / u - SHIFT)), math.floor((min(B[1][1], y1) - y0) / u - SHIFT) + 1)
        if not rows:
            continue
        (ax, ay, az), (bx, by, bz), (cx, cy, cz) = t  # as `_shares` and `_on`, worked out once for all the net
        px, py, qx, qy = bx - ax, by - ay, cx - ax, cy - ay
        d = px * qy - py * qx or 1e-12
        for i in range(max(0, math.ceil((B[0][0] - x0) / u - SHIFT)), math.floor((min(B[0][1], x1) - x0) / u - SHIFT) + 1):
            x = x0 + (i + SHIFT) * u - ax
            for j in rows:
                y = y0 + (j + SHIFT) * u - ay
                v, w = (x * qy - y * qx) / d, (px * y - py * x) / d
                if v >= 0 and w >= 0 and v + w <= 1:
                    hits.setdefault((i, j), []).append((1 - v - w) * az + v * bz + w * cz)
    return {k: list(zip(z[::2], z[1::2])) for k, z in hits.items() for z in [sorted([*z, A[2][0]] if len(z) % 2 else z)]}  # its underside is often not drawn


def crossing(pieces, zone=None):
    """[{"thing", "id", "into", "into_id", "place", "deep_cm"}], the deepest first: two things that share more than DEEP of room, each way. Upright lines
    are run through both: what is inside of one and of the other is shared, and `deep_cm` is its smallest side."""
    return _worst(_met(pieces), zone)


def _worst(met, zone):
    """Of two things that meet at several places, the deepest."""
    out = {}
    for *_, middle, deep, o in met:
        key = frozenset((o["id"], o["into_id"]))
        if (not zone or inside(zone, *middle)) and deep > (out[key][0] if key in out else 0):
            out[key] = deep, o
    return [o for _, o in sorted(out.values(), key=lambda v: -v[0])]


def _met(pieces, wanted=lambda o, other: True):
    """[(where the first begins and its name, the same of the second, the middle of what they share, how deep that is, what is told of it)], of the things
    `wanted`, from one end of the plan to the other."""
    S, out, of = [], [], None
    for name, (o, L) in zip(_names(pieces), pieces):
        if "painted" in o and o["told"].get("does") not in HOLLOW:
            if of is not o:  # its pieces follow one another
                of, soft = o, {id(t) for q in o["painted"] if q["look"] in SOFT for t in q["triangles"]}
            if L := [t for t in L if id(t) not in soft]:
                A = _box([p for t in L for p in t])
                if min(b - a for a, b in A) > DEEP:  # a board is too thin to share that much with anything
                    S.append((A, o, L, o["told"].get("id"), name))
    S.sort(key=lambda s: s[0][0])
    boxes = functools.cache(lambda n: [(t, _box(t)) for t in S[n][2]])
    at = [(*A[0], *A[1], *A[2], i, n) for n, (A, _, _, i, _) in enumerate(S)]
    starts = [q[0] for q in at]
    for n, (A, o, _, id_, name) in enumerate(S):
        (x0, x1), (y0, y1), (z0, z1) = A
        # those far aside, above or below are told at once: that is nearly all of them
        for m in [m for _, X, y, Y, z, Z, i, m in at[n + 1:bisect.bisect_right(starts, x1 - DEEP)] if y < y1 and Y > y0 and z < z1 and Z > z0 and i != id_]:
            B, other, *_, its_name = S[m]
            if not wanted(o, other):
                continue
            C = [(max(a, c), min(b, d)) for (a, b), (c, d) in zip(A, B)]
            if min(b - a for a, b in C) <= DEEP:
                continue
            L, M = boxes(n), boxes(m)
            u = max(DEEP / 3, (C[0][1] - C[0][0]) / NET, (C[1][1] - C[1][0]) / NET)
            mine = _inside(L, A, C, u)
            its = _inside(M, B, C, u) if mine else {}
            both = [(h, *k) for k in mine.keys() & its.keys() for h in [sum(max(0, min(b, d) - max(a, c)) for a, b in mine[k] for c, d in its[k])] if h > DEEP]
            if not both:
                continue
            long = math.hypot(*(max(v) - min(v) + 1 for v in list(zip(*both))[1:])) * u
            deep, i, j = max(both)
            deep = min(_wide(len(both) * u * u, long), deep)
            if deep > DEEP:
                out.append(((A[0][0], *name), (B[0][0], *its_name), [sum(v) / 2 for v in C[:2]], deep, {"thing": o["name"], "id": o["told"].get("id"), "into": other["name"], "into_id": other["told"].get("id"), "place": [round(C[0][0] + (i + SHIFT) * u, 2), round(C[1][0] + (j + SHIFT) * u, 2)], "deep_cm": round(deep * 100)}))
    return out
