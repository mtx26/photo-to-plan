"""What a thing of the plan looks like in 3D once its height is known: the plan says that it is a table, a tunnel or a hot tub, what covers
its roof and what it is made of; the photos tell the rest. Only what is told is drawn: a chair whose back may be on any side stays a box."""
import math

from . import materials, things
from .beside import _cut
from .walk import inside, near, outline

THIN = {"mesh": .3, "glass": .2, "frosted": .7}  # seen through: how much of its colour stays, in tenths
BARK = "#8a837a"  # of a trunk under its crown
COVER = {"slate": "gravel_dark", "shingle": "gravel_dark", "glass": "glass", "sheet": "metal", "tarp": "tarp"}  # of a roof, in the colours of the plan
RIM_M = {"go_around": .35, "closed": .08}  # what holds the water of a pond, of a pool
HOOP_M = 1.2  # between two hoops: they are not counted in the photos
STEP = 10  # sides of what is round
BEAM_M = .06  # half the side of a beam
BRACE_M = .7  # how far down its post, and along the roof, a brace goes
RAFTER_M = .8  # between two beams of an open roof, not counted either
SEAT_M = .45  # height of any seat
MANY = 1000  # pieces put in one thing without counting them, at most: those of a very large one lie further apart
ON_WALL = .02  # metres: how far in front of its wall a door is drawn, before it is set back
BAR_M = .3  # how far from a wall of glass a bar told on the plan may be, to be one of its own
BAY_M = 1.  # between two bars of a wall of glass, at most: they are not counted in the photos


def dressed(S, t):
    """The faces of a thing, each with what it is and the look it is drawn with."""
    S = S.under(t["id"])
    F = _dressed(S, t)
    holes = []
    for o in sorted(t["openings"], key=lambda o: o["what"] == "window") if F else []:  # the pane of a door goes back with it
        R = _opening(S, t, o)
        F, R = _set_back(F, R, o.get("inset_m", S.set["window_inset_m"])) if R and o["what"] != "skylight" else (F, R)
        holes += R
    F = F + holes + (_braces(S, t) if t["braces"] else [])
    own = {"panel": t["panels_colour"], "frame": t["frames_colour"]}
    return [(k, f, f"{look} {own[look]}" if own.get(look) else materials.told(S.site, look)) for k, f, look in F]


def _covered(S, t, cover, look):
    """What the roof is drawn with: a material of this plan or what covers it, in a colour of its own when it was told one."""
    if t["cover_material"] in S.site.get("materials", {}):
        return materials.told(S.site, " ".join(filter(None, (t["cover_material"], t["cover_colour"]))), roof=True)
    made, own = COVER.get(cover, look), t["cover_colour"]
    return f"{made} {own}" if own and made != "brick" else own or made  # no roof is of bricks: it only takes the look of its walls


def _dressed(S, t):
    F = S.faces(t)
    e = next(e for e in S.site["elements"] if e["id"] == t["id"])
    back = e["front_deg"] + 180 if "front_deg" in e else t["back_deg"]
    look, thing, roof = t["own_look"] or t["look"], e.get("thing"), e.get("roof", {})
    crowned = next((o for o in S.things if o["id"] == t["id"] and o["part"] and o["form"] == "round"), None)
    pieces = t["under_m"] is not None and any(o["id"] == t["id"] and o["part"] for o in S.things)  # told piece by piece: this one is not the whole object
    if F and t["form"] in ("flat", "round") and not t["part"] and not pieces and (not crowned or thing in S.site.get("things", {})) and (model := things.of(S.site, thing)):
        hung = t["under_m"]  # a nest box, a lantern: it starts from its underside, not from the ground
        return things.stood(model, e["shape"], t["points"], t["ground_m"] if hung is None else hung, t["low_m"], S.ground if hung is None else lambda x, y: hung, look, None if back is None else back - 180)
    if F and (t["form"] == "round" or thing == "conifer" and not crowned):  # the height of a conifer is enough for its cone
        return _tree(S, t, F, thing, look)
    if F and look == "leaves" and crowned and t["form"] == "flat":
        return _trunk(S, t, crowned) + (_ivy(S, t, crowned) if thing == "ivy_tree" else [])
    if t["does"] == "enclosed" and not t["part"]:
        cover = t["cover"] or roof.get("cover")
        wall, top, patch = "glass" if t["glass"] or cover == "glass" else look, _covered(S, t, cover, look), "over" in roof and not S._over(t)
        G = [(k, f, wall if patch or k in ("wall", "curve") else top) for k, f in F]
        return G + (_laid(F, roof["over"], top) if patch else []) + _panels(F, roof.get("panels", [])) + (_glazing(glass, [o[0][1] for o in (_opening(S, t, o) for o in t["openings"]) if o], t["bars"] or []) if (glass := [f for _, f, look in G if look[:5] == "glass"]) else [])
    if t["glass"]:
        look = "glass"
    if hooped(e, t) or t["round_top"] and t["open"] and len(t["points"]) == 4:
        return _hoops(S, t)
    if F and t["does"] == "covered" and t["open"] and len(t["points"]) == 4 and t["form"] == "flat":
        return _beams(S, t, F, look)
    if F and t["does"] in ("covered", "movable"):
        return [(k, f, _grain(look) if k == "post" else _covered(S, t, t["cover"], look) if k == "top" else look) for k, f in F]
    flat = t["form"] == "flat" and t["does"] in ("closed", "go_around") and t["under_m"] is None
    if flat and len(t["points"]) == 4 and (t["round_top"] or thing == "table" or thing == "tunnel" and t["does"] == "closed"):
        return (_arch if t["round_top"] or thing == "tunnel" else _table)(S, t, look)
    if flat and len(t["points"]) == 4 and thing in ("chair", "armchair") and back is not None:
        return _chairs(S, {**t, "back_deg": back}, look)
    if flat and t["low_m"] - t["ground_m"] > 1.5 and look == "wood" and _frame(t["points"])[1] < .25 and len(t["points"]) == 4:
        look = "timber"  # a post, of one piece from its foot to its top
    if flat and look == "stone" and not t["part"] and e["shape"]["form"] == "ellipse":  # a boulder
        s, a = e["shape"], math.radians(e["shape"].get("angle_deg", 0))
        turn = lambda p: [s["x"] + p[0] * math.cos(a) - p[1] * math.sin(a), s["y"] + p[0] * math.sin(a) + p[1] * math.cos(a), p[2]]
        return [("curve", [turn(p) for p in f], look) for f in _lump(0, 0, t["ground_m"], s["length_m"] / 2, s["width_m"] / 2, t["low_m"] - t["ground_m"], (s["x"] + s["y"]) % 1, 9)]
    if flat and look == "earth" and t["does"] == "closed":  # a pot or a planter
        return _tub(F, t, look, look)
    if flat and look == "water" and t["low_m"] - t["ground_m"] > .05:
        return _tub(F, t, "wood" if thing == "hot_tub" else "stone" if t["does"] == "go_around" else "concrete")
    return [(k, f, look) for k, f in F]


def _frame(P):
    """The middle of a rectangle, its two directions, the longer one first, and half its sides."""
    c = [sum(p[k] for p in P) / 4 for k in (0, 1)]
    a, b = ([(P[i][k] - P[j][k] + P[m][k] - P[n][k]) / 4 for k in (0, 1)] for i, j, m, n in ((1, 0, 2, 3), (2, 1, 3, 0)))
    a, b = sorted((a, b), key=lambda v: -math.hypot(*v))
    l, w = math.hypot(*a) or 1, math.hypot(*b) or 1
    return lambda u, v, z: [c[0] + a[0] / l * u + b[0] / w * v, c[1] + a[1] / l * u + b[1] / w * v, z], l, w


def _bar(p, q, r=.025):
    """A square bar between two places, upright or not."""
    d = [b - a for a, b in zip(p, q)]
    n = math.hypot(*d) or 1
    d = [v / n for v in d]
    s = [1, 0, 0] if abs(d[0]) < .7 else [0, 1, 0]
    u = [d[1] * s[2] - d[2] * s[1], d[2] * s[0] - d[0] * s[2], d[0] * s[1] - d[1] * s[0]]
    m = math.hypot(*u)
    u = [v / m for v in u]
    v = [d[1] * u[2] - d[2] * u[1], d[2] * u[0] - d[0] * u[2], d[0] * u[1] - d[1] * u[0]]
    A, B = ([[o[k] + r * (i * u[k] + j * v[k]) for k in range(3)] for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))] for o in (p, q))
    return [A, B] + [[A[i], A[i - 3], B[i - 3], B[i]] for i in range(4)]


def _beside(p, q, O):
    """What is left of a bar once the openings of its wall are cut out of it."""
    left = [(0, 1)]
    for o in O:
        n = normal(o)
        off = lambda s: sum(a * (b - c) for a, b, c in zip(n, s, o[0]))
        if max(abs(off(p)), abs(off(q))) > .1:  # of another wall
            continue
        a, b = 0, 1
        for i in range(4):
            e = [o[i - 3][k] - o[i][k] for k in range(3)]
            m = [n[1] * e[2] - n[2] * e[1], n[2] * e[0] - n[0] * e[2], n[0] * e[1] - n[1] * e[0]]  # towards the middle
            u, v = (sum(x * (y - z) for x, y, z in zip(m, s, o[i])) - .01 * math.hypot(*m) for s in (p, q))  # along its edge is not across it
            if u <= 0 and v <= 0:
                b = 0
            elif u < 0:
                a = max(a, u / (u - v))
            elif v < 0:
                b = min(b, u / (u - v))
        if a < b:
            left = [(c, d) for x, y in left for c, d in ((x, min(y, a)), (max(x, b), y)) if c < d]
    return [[[s + (e - s) * k for s, e in zip(p, q)] for k in part] for part in left]


def _glazing(F, O=(), at=()):
    """What holds the glass of a wall or of a roof: bars along its edges, upright ones between, and a rail where one of its sides ends lower.
    None crosses an opening. The upright ones of a wall stand where they were told (`at`, on the plan), or else are spread."""
    L = {}
    for f in F:
        for p, q in zip(f, f[1:] + f[:1]):
            L[tuple(sorted((tuple(round(v, 2) for v in p), tuple(round(v, 2) for v in q))))] = p, q  # once for two faces that share it
        p, q = max(((p, q) for p, q in zip(f, f[1:] + f[:1]) if abs(p[2] - q[2]) < .3), key=lambda s: math.dist(*s), default=(f[0], f[1]))  # its foot
        l = math.dist(p[:2], q[:2]) or 1
        u = [(q[k] - p[k]) / l for k in (0, 1)]
        across = lambda s: (s[0] - p[0]) * u[0] + (s[1] - p[1]) * u[1]
        cut = lambda way, at: [[a + (b - a) * (at - way(s)) / (way(e) - way(s)) for a, b in zip(s, e)] for s, e in zip(f, f[1:] + f[:1]) if (way(s) < at) != (way(e) < at)]
        n = min(MANY, math.ceil(l / BAY_M - .05))
        told = [a for x, y in at if abs((x - p[0]) * u[1] - (y - p[1]) * u[0]) < BAR_M and 0 < (a := across((x, y))) < l] if abs(normal(f)[2]) < .1 else []
        bars = [cut(across, a) for a in told or [i * l / n for i in range(1, n)]]
        top = [s[2] for s in f if s[2] > max(p[2], q[2]) + .3]
        if abs(normal(f)[2]) < .1 and top and max(top) - min(top) > .3:
            bars.append(cut(lambda s: s[2], min(top) - .01))
        L.update({(id(f), i, j): c for i, b in enumerate(bars) if len(b) == 2 for j, c in enumerate(_beside(*b, O))})
    return [("wall", g, "frame") for p, q in L.values() if math.dist(p, q) > .05 for g in _bar(p, q)]


def stones(P):
    """Stepping stones along a straight strip, left then right: as the live map of footprint-map draws them, for they are not counted."""
    at, l, w = _frame(P)
    n, r = min(MANY, max(1, round(4 * l))), min(.23, w * .56)
    return [[at((2 * i + 1 - n) * l / n + r * math.cos(k * math.pi / 8), (w - r) * (i % 2 * 2 - 1) + r * math.sin(k * math.pi / 8), 0)[:2] for k in range(16)] for i in range(n)]


def _lump(x, y, z, l, w, h, seed=0, sides=7):
    """Something uneven that lies on the ground, wider at its foot: a stone."""
    R = [[[x + k * l * u * math.cos(a), y + k * w * u * math.sin(a), z + v * h] for i in range(sides) for a in [2 * math.pi * (i + seed) / sides] for u in [.86 + .14 * math.sin(7 * i + 9 * seed)]] for k, v in ((1, 0), (.85, .62), (.35, 1))]
    return [[A[i], A[i - sides + 1], B[i - sides + 1], B[i]] for A, B in zip(R, R[1:]) for i in range(sides)] + [R[2]]


def _area(P):
    return abs(sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(P, P[1:] + P[:1]))) / 2


def _along(L, n):
    """That many places, as far from one another, along a line."""
    D = [math.dist(p, q) for p, q in zip(L, L[1:])]
    step, out, gone = sum(D) / n, [], 0
    for (p, q), d in zip(zip(L, L[1:]), D):
        while d and len(out) < n and len(out) * step <= gone + d:
            k = (len(out) * step - gone) / d
            out.append((p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k))
        gone += d
    return out


def _bare(c, P, low, high):
    """The branches of a tree without leaves: a trunk that gets thinner, and what leaves it reaches the edge of the crown that was read."""
    def stick(p, q, r, s):
        A, B = ([[o[0] + k * math.cos(2.1 * i), o[1] + k * math.sin(2.1 * i), o[2]] for i in range(3)] for o, k in ((p, r), (q, s)))
        return [[A[i], A[i - 2], B[i - 2], B[i]] for i in range(3)]
    tall, wide = high - low, sum(math.dist(p, c) for p in P) / len(P)
    r = min(.2, .06 * wide)
    F = stick([*c, low], [*c, high - .1 * tall], r, .02)
    for i in range(16):
        k = i / 16
        a = P[i * 5 % len(P)]
        z0, z1 = low + .5 * k * tall, low + (.4 + .55 * k) * tall
        reach = .95 * math.sqrt(max(0, 1 - (2 * (z1 - low) / tall - 1) ** 2))
        to = lambda f, z, turn=0: [c[0] + f * reach * ((a[0] - c[0]) * math.cos(turn) - (a[1] - c[1]) * math.sin(turn)), c[1] + f * reach * ((a[0] - c[0]) * math.sin(turn) + (a[1] - c[1]) * math.cos(turn)), z]
        bend, end = to(.5, z0 + .25 * (z1 - z0), .25 * (-1) ** i), to(1, z1)
        F += stick([*c, z0], bend, .5 * r, .3 * r) + stick(bend, end, .3 * r, .008)
        for f, turn in ((.72, -.3), (.85, .28), (.97, -.14), (.93, .12)):  # twigs, from the bend and from half of the way after it
            foot = bend if f < .9 else [(u + v) / 2 for u, v in zip(bend, end)]
            F += stick(foot, to(f, min(high, z1 + .06 * tall * math.sin(9 * f + i)), turn), .13 * r, .006)
    return F


def _slab(at, u, v, z0, z1):
    A, B = ([at(i * u, j * v, z) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))] for z in (z0, z1))
    return [A, B] + [[A[i], A[i - 3], B[i - 3], B[i]] for i in range(4)]


def _table(S, t, look):
    at, l, w = _frame(t["points"])
    legs = [at(i * (l - .05), j * (w - .05), 0) for i in (-1, 1) for j in (-1, 1)]
    return [("wall", f, look) for f in _slab(at, l, w, t["low_m"] - .04, t["low_m"]) + [f for p in legs for f in _bar([*p[:2], S.ground(*p[:2])], [*p[:2], t["low_m"] - .04])]]


def _across(t):
    """The frame of what has a round top: along it first, which is its longer side unless its ridge is said short."""
    at, l, w = _frame(t["points"])
    return (lambda u, v, z: at(v, u, z), w, l) if t["short"] else (at, l, w)


def _ring(S, t, i):
    """The round top of a tunnel, `i` of the way from its middle (0) to its end (1)."""
    at, l, w = _across(t)
    out = []
    for k in range(STEP + 1):
        x, y, _ = at(i * l, -w * math.cos(math.pi * k / STEP), 0)
        z = S.ground(x, y)
        out.append([x, y, z + (t["low_m"] - z) * math.sin(math.pi * k / STEP)])
    return out


def hooped(e, t):
    """A bed under hoops that nothing covers: it lies on the ground, and its height is that of the hoops."""
    return e.get("thing") == "tunnel" and t["does"] == "go_around" and t["form"] == "flat" and len(t["points"]) == 4


def _hoops(S, t):
    n = max(1, round(2 * _across(t)[1] / HOOP_M))
    R = [_ring(S, t, 2 * i / n - 1) for i in range(n + 1)]
    bars = [(p, q) for r in R for p, q in zip(r, r[1:])] + [(a[STEP // 2], b[STEP // 2]) for a, b in zip(R, R[1:])]
    return [("curve", f, "metal") for p, q in bars for f in _bar(p, q, .02)]


def _arch(S, t, look):
    A, B = _ring(S, t, -1), _ring(S, t, 1)
    return [("wall", A, look), ("wall", B, look)] + [("curve", [A[k], A[k + 1], B[k + 1], B[k]], look) for k in range(STEP)]


def _tub(F, t, side, inside="water"):
    """Water, or earth, inside what holds it, a little lower than its edge."""
    P, z = t["points"], t["low_m"]
    c = [sum(p[k] for p in P) / len(P) for k in (0, 1)]
    r = min(math.dist(p, c) for p in P)
    k = 1 - min(.4, RIM_M.get(t["does"], .1) / (r or 1))
    I = [[c[0] + (p[0] - c[0]) * k, c[1] + (p[1] - c[1]) * k] for p in P]
    low = z - min(.08, (z - t["ground_m"]) / 2)
    turn = list(zip(range(len(P)), [*range(1, len(P)), 0]))
    return [(k, f, side) for k, f in F if k != "top"] + [("top", [[*P[i], z], [*P[j], z], [*I[j], z], [*I[i], z]], side) for i, j in turn] + [
        ("wall", [[*I[i], z], [*I[j], z], [*I[j], low], [*I[i], low]], side) for i, j in turn] + [("top", [[*p, low] for p in I], inside)]


def _grain(look):
    return "timber" if look == "wood" else look


def _beams(S, t, F, look):
    """A roof that is only beams: around it, and across its shorter side."""
    (at, l, w), z, b = _frame(t["points"]), t["low_m"], min(BEAM_M, _frame(t["points"])[2] / 4)
    n = max(1, round(2 * l / RAFTER_M))
    L = [(at(-l, j, z - b), at(l, j, z - b)) for j in (b - w, w - b)] + [(at(i, -w, z - b), at(i, w, z - b)) for i in (b - l + k * 2 * (l - b) / n for k in range(n + 1))]
    return [(k, f, _grain(look)) for k, f in F if k == "post"] + [("wall", f, _grain(look)) for p, q in L for f in _bar(p, q, b)]


def _braces(S, t):
    """From each post under this roof to the roof, both ways along its edge."""
    out = []
    if t["under_m"] is None or t["low_m"] is None or t["high_m"] is None:
        return out
    P, ring = t["points"], [*t["points"], t["points"][0]]
    posts = P if t["posts"] else [_frame(o["points"])[0](0, 0, 0)[:2] for o in S.things if o["does"] == "closed" and o["id"] != t["id"] and len(o["points"]) == 4 and _frame(o["points"])[1] < .25 and o["low_m"] is not None and abs(S._carried(o) - S.beneath(t, *_frame(o["points"])[0](0, 0, 0)[:2])) < .05]
    for x, y in posts:
        for a, b in zip(ring, ring[1:]):
            l = math.dist(a, b) or 1
            u = [(b[k] - a[k]) / l for k in (0, 1)]
            if near([a, b], x, y) > BRACE_M / 2:
                continue
            for s in (-BRACE_M, BRACE_M):
                p = [x + s * u[0], y + s * u[1]]
                if inside(P, *p) or near(ring, *p) < 1e-6:
                    out += [("post", f, _grain(t["own_look"] or t["look"])) for f in _bar([x, y, S.beneath(t, x, y) - BRACE_M], [*p, S.beneath(t, *p)], .04)]
    return out


def _chairs(S, t, look):
    """A seat, its legs and its back, on the side of the plan `back_deg` points to. Stacked ones show the seat and the back of each."""
    P, a = t["points"], math.radians(t["back_deg"])
    at, l, w = _frame(P)
    mid = at(0, 0, 0)
    ways = [([at(l, 0, 0)[k] - mid[k] for k in (0, 1)], l, w, lambda u, v, z: at(u, v, z)), ([at(0, w, 0)[k] - mid[k] for k in (0, 1)], w, l, lambda u, v, z: at(v, u, z))]
    (d, deep, wide, on) = max(ways, key=lambda q: abs(q[0][0] * math.cos(a) + q[0][1] * math.sin(a)) / q[1])
    s = 1 if d[0] * math.cos(a) + d[1] * math.sin(a) > 0 else -1
    g, top, n = t["ground_m"], t["low_m"], t["stack"] or 1
    seat = min(SEAT_M, .55 * (top - g))
    rise = (top - g - 2 * seat) / (n - 1) if n > 1 else 0  # the back of the last one ends at the top
    F = [f for p in (on(i * (deep - .03), j * (wide - .03), 0)[:2] for i in (-1, 1) for j in (-1, 1)) for f in _bar([*p, S.ground(*p)], [*p, g + seat], .02)]
    for k in range(n):
        z = g + seat + max(0, k * rise)
        F += _slab(on, deep, wide, z - .04, z) + _slab(lambda u, v, h: on(s * (deep - .03) + u, v, h), .03, wide, z, top if k == n - 1 else min(top, z + seat))
    return [("wall", f, look) for f in F]


def _laid(F, over, look):
    """A cover laid on a part of a roof: it follows its slopes, a little above."""
    out = []
    for k, f in F:
        if k == "top" and (n := normal(f))[2]:
            P = within(outline(over), f)
            if P:
                out.append(("top", [[x, y, f[0][2] - (n[0] * (x - f[0][0]) + n[1] * (y - f[0][1])) / n[2] + .04] for x, y in P], look))
    return out


def _opening(S, t, o):
    """A window, a door or a gate on the wall it was seen on, a skylight on its roof: between the two corners clicked, level."""
    if not (eye := S.eyes.get(o["photo"])):
        return []
    mine, best = [q for q in S.things if q["id"] == t["id"] and q["part"].startswith("wing") == t["part"].startswith("wing")], None
    from_ = (eye.x, eye.y, eye.height)
    sights = [eye._sight(*uv) for uv in o["image"]]
    middle = [sum(d[k] / (math.hypot(*d) or 1) for d in sights) for k in range(3)]
    for q in mine:
        for k, f in S.faces(q):
            if k != ("top" if o["what"] == "skylight" else "wall"):
                continue
            n = normal(f)
            hit = lambda d: (dot := sum(a * b for a, b in zip(n, d))) and sum(a * (b - c) for a, b, c in zip(n, f[0], from_)) / dot
            far = hit(middle)
            if far <= 0 or best and far >= best[0]:
                continue
            h = (-n[1], n[0], 0) if math.hypot(n[0], n[1]) > 1e-6 else (1, 0, 0)
            m = math.hypot(*h)
            h = [v / m for v in h]
            v = [n[1] * h[2] - n[2] * h[1], n[2] * h[0] - n[0] * h[2], n[0] * h[1] - n[1] * h[0]]
            on = lambda p: (sum((p[i] - f[0][i]) * h[i] for i in range(3)), sum((p[i] - f[0][i]) * v[i] for i in range(3)))
            at = lambda d: on([a + hit(d) * b for a, b in zip(from_, d)])
            if _in(at(middle), [on(p) for p in f]) and all(hit(d) > 0 for d in sights):
                out = 1 if sum(a * b for a, b in zip(n, middle)) < 0 else -1  # towards who took the photo
                best = far, q, f[0], h, v, [out * a for a in n], [at(d) for d in sights]
    if not best or best[1] is not t:
        return []
    _, _, o0, h, v, n, ((a, b), (c, d)) = best
    a, c, b, d = *sorted((a, c)), *sorted((b, d))
    put = lambda x, y, z: [o0[i] + h[i] * x + v[i] * y + n[i] * z for i in range(3)]
    if o["what"] in ("door", "gate"):  # down to the ground, wherever its foot was clicked
        foot = lambda x, y: S.ground(*put(x, y, 0)[:2]) - put(x, y, 0)[2]
        b, d = (b + foot(a, b) / v[2], d) if v[2] > 0 else (b, d + foot(a, d) / v[2])
    leaf = {"door": "timber", "gate": "slats"}.get(o["what"], "pane")
    frame, painted = (f"{k} {o[c]}" if c in o else k for k, c in (("frame", "frame_colour"), (leaf, "colour")))
    off = ON_WALL if o["what"] in ("door", "gate") else .035  # the pane of a door is in front of it
    rim = min(.05, (c - a) / 5, (d - b) / 5)
    R = [("wall", [put(a, b, off), put(c, b, off), put(c, d, off), put(a, d, off)], painted)]
    X = [(a, b, c, b), (a, d, c, d), (a, b, a, d), (c, b, c, d)] + ([((a + c) / 2, b, (a + c) / 2, d)] if leaf != "slats" and c - a > 1 and "panes" not in o else [])
    m, k = o.get("panes", (1, 1))
    X += [(x, b, x, d) for i in range(1, m) for x in [a + (c - a) * i / m]] + [(a, y, c, y) for i in range(1, k) for y in [b + (d - b) * i / k]]
    return R + [("wall", f, frame) for x, y, z, w in X for f in _bar(put(x, y, off), put(z, w, off), rim / 2)]


def _set_back(F, R, deep):
    """These faces with a hole for an opening, and that opening set back into it. On a wall of glass it stays where it was seen."""
    P = R[0][1]
    W, H = math.dist(P[0], P[1]), math.dist(P[0], P[3])
    h, v, n = [(b - a) / W for a, b in zip(P[0], P[1])], [(b - a) / H for a, b in zip(P[0], P[3])], normal(P)
    along = lambda p, d: sum((a - b) * c for a, b, c in zip(p, P[0], d))
    out, wall, hole = [], None, False
    for k, f, look in F:
        off = along(f[0], n)
        if deep <= 0 or k != "wall" or look.startswith(("glass", "frame", "frosted")) or abs(off) > .1 or any(abs(along(p, n) - off) > .005 for p in f):
            out.append((k, f, look))
            continue
        wall = off, look
        for left, right in ((None, 0), (0, W), (W, None)):  # across all the wall, so that its parts share whole sides: no line is drawn there
            for low, high in ((None, 0), (0, H), (H, None)):
                part = [tuple(p) for p in f]
                for d, least, most in ((h, left, right), (v, low, high)):
                    part = _cut(part, [along(p, d) for p in part], least) if least is not None else part
                    part = _cut(part, [-along(p, d) for p in part], -most) if most is not None else part
                if len(part) < 3 or _area([(along(p, h), along(p, v)) for p in part]) < 1e-5:
                    continue
                if left == low == 0:
                    hole = True
                else:
                    out.append((k, part, look))
    if not wall:
        return F, R
    off, look = wall
    to = lambda p, by: [a + b * by for a, b in zip(p, n)]
    face, back = [to(p, off) for p in P], [to(p, off + math.copysign(deep, off)) for p in P]
    by = math.copysign(deep + ON_WALL, off)  # what was in front of another stays so
    return out, [("wall", [face[i - 1], face[i], back[i], back[i - 1]], look) for i in range(4) if hole] + [(k, [to(p, by) for p in f], l) for k, f, l in R]


def _tree(S, t, F, thing, look):
    """A crown that no trunk was drawn for stands on one; that of a conifer is a cone."""
    P, under = t["points"], t["under_m"] if t["under_m"] is not None else t["ground_m"]
    c = [sum(p[k] for p in P) / len(P) for k in (0, 1)]
    if thing == "conifer":
        r = sum(math.dist(p, c) for p in P) / len(P)
        ring = [[c[0] + r * math.cos(2 * math.pi * k / 12), c[1] + r * math.sin(2 * math.pi * k / 12), under] for k in range(12)]
        F = [("curve", [p, q, [*c, t["low_m"]]]) for p, q in zip(ring, ring[1:] + ring[:1])] + [("curve", ring)]
    elif t["own_look"] == "wood":  # its leaves are down
        return [("curve", f, BARK) for f in _bare(c, P, under if t["part"] else t["ground_m"], t["low_m"])]
    else:
        F = [(k, [(_shaggy if thing == "ivy_tree" else _leafy)(c, p) for p in f]) for k, f in S._ball(t, under, *((24, 12) if math.dist(P[0], c) > 1 else (12, 6)))]
    stem = _bar([*c, S.ground(*c)], [*c, under + .1 * (t["low_m"] - under)], .06) if not t["part"] and under - t["ground_m"] > .05 else []
    skin = "leaves" if t["part"] or look == "wood" else look  # a ball of stone is of stone; wood is the trunk of a tree
    return [("curve", f, skin) for _, f in F] + [("curve", f, "wood") for f in stem]


def _stem(S, t, crown, low, high):
    """The skin of a trunk, from its foot to under the middle of its crown, `low` and `high` times as wide as it is on the plan."""
    foot, head = ([sum(p[k] for p in P) / len(P) for k in (0, 1)] for P in (t["points"], crown["points"]))
    r, z = math.sqrt(_area(t["points"]) / math.pi), crown["under_m"] if crown["under_m"] is not None else t["low_m"]
    up = z + .15 * (crown["low_m"] - z) if crown["low_m"] and crown["own_look"] != "wood" else z  # its head is hidden in the leaves
    A, B = ([[c[0] + r * k * u * math.cos(a), c[1] + r * k * u * math.sin(a)] for i in range(9) for a in [2 * math.pi * i / 9] for u in [.88 + .12 * math.sin(5 * i)]] for c, k in ((foot, low), (head, high)))
    A, B = [[*p, S.ground(*p)] for p in A], [[*p, max(up, t["ground_m"] + .1)] for p in B]
    return [[A[i - 1], A[i], B[i], B[i - 1]] for i in range(9)] + [B]


def _trunk(S, t, crown):
    return [("curve", f, BARK) for f in _stem(S, t, crown, 1, .75)]


def _ivy(S, t, crown):
    """Ivy goes up a trunk and hides it."""
    return [("curve", f, "leaves") for f in _stem(S, t, crown, 1.25, 1.9)]


def _leafy(c, p):
    """The side of a crown is uneven, and never wider than what was read."""
    dx, dy = p[0] - c[0], p[1] - c[1]
    a = math.atan2(dy, dx)
    k = 1 - .07 * (1 + math.sin(5 * a + 2.1 * p[2]) * math.cos(1.7 * p[2] + a)) - .05 * (1 + math.sin(11 * a - 3.7 * p[2]) * math.sin(4.3 * p[2] + 7 * a))
    return [c[0] + dx * k, c[1] + dy * k, p[2]]


def _shaggy(c, p):
    """Ivy hangs in heaps: its side goes in and out more than that of a tree."""
    dx, dy = p[0] - c[0], p[1] - c[1]
    k = 1 - .1 * (1 + math.sin(3 * math.atan2(dy, dx) + 1.3 * p[2])) - .05 * (1 + math.cos(8 * math.atan2(dy, dx) - 2.9 * p[2]))
    return [c[0] + dx * k, c[1] + dy * k, p[2]]


def _panels(F, panels):
    """Solar panels lie on the slope that is under their middle."""
    out = []
    for p in panels:
        P = outline(p)
        c = [sum(q[k] for q in P) / len(P) for k in (0, 1)]
        for k, f in F:
            if k == "top" and _in(c, f):
                (x, y, z), a, b = f[0], *([q[i] - f[0][i] for i in range(3)] for q in (f[1], f[2]))
                n = [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
                if n[2]:
                    out.append(("top", [[*q, z - (n[0] * (q[0] - x) + n[1] * (q[1] - y)) / n[2] + .05] for q in P], "panel"))
                break
    return out


def _in(c, f):
    odd = False
    for (x, y, *_), (u, v, *_) in zip(f, f[1:] + f[:1]):
        if (y > c[1]) != (v > c[1]) and c[0] < (u - x) * (c[1] - y) / (v - y) + x:
            odd = not odd
    return odd


def normal(F):
    n = [sum((a[i] - b[i]) * (a[j] + b[j]) for a, b in zip(F, F[1:] + F[:1])) for i, j in ((1, 2), (2, 0), (0, 1))]
    l = math.hypot(*n) or 1
    return [v / l for v in n]


def within(P, C):
    """The part of a convex ring inside another one, both turning the same way or not."""
    C = [c[:2] for c in C]
    if (C[1][0] - C[0][0]) * (C[2][1] - C[0][1]) - (C[1][1] - C[0][1]) * (C[2][0] - C[0][0]) < 0:
        C = C[::-1]
    for (ax, ay), (bx, by) in zip(C, C[1:] + C[:1]):
        side = [(bx - ax) * (q[1] - ay) - (by - ay) * (q[0] - ax) for q in P]
        out = []
        for i, q in enumerate(P):
            r, s, t = P[i - 1], side[i - 1], side[i]
            if (s < 0) != (t < 0):
                k = s / (s - t)
                out.append((r[0] + (q[0] - r[0]) * k, r[1] + (q[1] - r[1]) * k))
            if t >= 0:
                out.append((q[0], q[1]))
        P = out
        if len(P) < 3:
            return []
    return P
