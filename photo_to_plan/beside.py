"""The 3D as a photo should show it: the same place, the same lens, the same frame, to be put beside that photo. Each pixel tells which
thing it is of, so that what an AI says it has checked is what it had before its eyes."""
import functools
import hashlib
import itertools
import marshal
import math
import pickle
import threading
from collections import Counter

from . import materials, photos, quick, share
from .camera import bent, unbent

SKY, WIDE = (214, 228, 238), 480  # the colour of what has none, and pixels across
CLOSE = .1  # metres before the lens, where faces are cut
ROUGH = 2  # pixels for each place tested, only to know what a picture would show


PLANS = 16  # that each process keeps ready: the plan, and the copies where something is tried. What is the same in several is kept once
_packed, _held, _lock, _marks = {}, {}, threading.Lock(), itertools.count()


def _keep(kept, path, what):
    kept.pop(path, None)
    while len(kept) >= PLANS:
        del kept[next(iter(kept))]
    kept[path] = what


def unpacked(data, old=()):
    """The parts of a plan, each from its bytes. Those that are as they were in `old` are the very same, with what was worked out on them: a
    large plan weighs 100 MB, a copy where something is tried is nearly the same, and calls that began before a change still hold the one they were given.
    Only what is painted is kept, not what it was made of, one thing after the other: a process hardly ever gives back the most it held."""
    known = {o["packed"]: o for o in old}
    return [known.get(k) or _lighter({**pickle.loads(b), "packed": k}) for b in data for k in [hashlib.sha1(b).digest()]]  # the bytes themselves are not needed any more


def _lighter(o):
    _ready(o)
    return {k: v for k, v in o.items() if k not in ("painted", "triangles", "lines")}


def _seen(path, mark, data, without, c, box, only=None):
    """`seen`, in a process of its own, which keeps the parts it was given as long as the plan does not change. Without `data`, nothing
    when it has them not."""
    with _lock:
        kept = _held.get(path, (None,))
        if kept[0] != mark:
            if data is None:
                return None
            _keep(_held, path, kept := (mark, unpacked(data, [o for _, L in _held.values() for o in L])))
    return seen([o for o in kept[1] if o["told"].get("id") not in without], photos.eye(c), box, only)


def painter(path, parts, workers=1, without=()):
    """What draws the `parts` of a plan as a photo `c` shows them in `box`: asked for at once, shared between processes, and waited for by
    calling what it returns. `only`: just how much of this one thing is there, ten times sooner."""
    with _lock:
        if _packed.get(path, (None,))[0] is not parts:
            _keep(_packed, path, (parts, next(_marks), [o.get("packed") or pickle.dumps(o) for o in parts]))
        kept = _packed[path]
    _, mark, data = kept

    def draw(c, box, only=None):  # tens of MB on a large plan: sent only to a process that asks for them
        first = share.ask(workers, _seen, path, mark, None, set(without), c, box, only)
        return lambda: first() or share.ask(workers, _seen, path, mark, data, set(without), c, box, only)()
    return draw


def _cut(P, far, least=0):
    """The part of a face where `far`, told for each corner, is `least` or more."""
    out = []
    for p, q, a, b in zip(P, P[1:] + P[:1], far, far[1:] + far[:1]):
        if a >= least:
            out.append(p)
        if (a >= least) != (b >= least):
            k = (least - a) / (b - a)
            out.append(tuple(i + (j - i) * k for i, j in zip(p, q)))
    return out


TILE = 3  # metres: a ground or a long wall is told apart by squares of this size, since a photo shows few of them
FEW = 60  # faces: what has fewer stays whole


def ends(P):
    """The corners of the box around these points, the lowest of all three first and the highest last."""
    return [(x, y, z) for L in [[(min(v), max(v)) for v in zip(*P)]] for x in L[0] for y in L[1] for z in L[2]] if P else []


def _ready(o):
    """A thing piece by piece (its corners, its faces and its lines by what they are made of, and the corners of the box that holds
    them), and the corners of the box around it all: worked out once, it does not change. A piece is kept as bytes, four times lighter than
    its corners and its faces: a picture shows few of them, and each process keeps those of the whole plan."""
    if "ready" not in o:
        rgb, told = lambda c: tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)), o["told"]
        kind = "land" if told.get("does") == "land" else told.get("state")
        Q = o.get("painted", [o])
        few = sum(len(q["triangles"]) for q in Q) <= FEW
        tile = lambda ps: None if few else (ps[0][0] // TILE, ps[0][1] // TILE)
        pieces = {}
        for n, q in enumerate(Q):
            paint = ("layers", *materials.packed(q["layers"])) if "layers" in q else ("brick", *map(rgb, q["bricks"])) if "bricks" in q else (q["look"], rgb(q["strokes"][0]), q["strokes"][1]) if "strokes" in q else (q["look"], *q["pieces"][:3], *map(rgb, q["pieces"][3:])) if "pieces" in q else q.get("look", ""), rgb(q["fill"]), q.get("thin", 1), kind, math.radians(q.get("turn_deg", 0))
            edge = tuple(v * .92 for v in rgb(q.get("edge", q["fill"])))
            for k, L, N in ((1, q["triangles"], q.get("soft")), (3, q.get("lines", ()), None)):
                for ps, soft in zip(L, N or itertools.repeat(())):
                    P, faces = pieces.setdefault(tile(ps), ({}, {}))  # each corner once, however many faces meet there
                    faces.setdefault(n, (paint, [], edge, [], q.get("sheet")))[k].append(tuple([P.setdefault(tuple(p), len(P)) for p in ps]) + soft)  # of a smooth face, which way each corner looks too
        L = [(marshal.dumps((list(P), list(faces.values()))), ends(P)) for P, faces in pieces.values()]
        if quick.LIB:
            o["flat"] = [quick.flat(P, faces.values(), E) for (P, faces), (_, E) in zip(pieces.values(), L)]
        o["ready"] = L, ends([p for _, E in L for p in E])
    return o["ready"]


# What each thing is made of is hinted by the strokes of the page: FACES in editor.html, where each has the same name and numbers, and `made` in
# quick/src/colour.rs. The three are changed together. `px` is the size of a pixel there, in metres: what is smaller fades out.
SUN = tuple(v / math.hypot(-.09, .6, .795) for v in (-.09, .6, .795))


def _hash(x, y):
    x, y = x * .1031 % 1, y * .1030 % 1
    d = x * (y + 33.33) + y * (x + 33.33)
    x, y = x + d, y + d
    return (x + y) * x * y * 7 % 1


@functools.lru_cache(1 << 14)
def _cell(i, j):
    return _hash(i, j), _hash(i + 1, j), _hash(i, j + 1), _hash(i + 1, j + 1)


@functools.lru_cache(1 << 12)
def _stones(i, j):
    return [(p + .2 + .6 * _hash(p, q), q + .2 + .6 * _hash(p + 5, q + 5), _hash(p + 3, q + 3)) for p in (i - 1, i, i + 1) for q in (j - 1, j, j + 1)]


def _step(a, b, x):
    x = 0 if x <= a else 1 if x >= b else (x - a) / (b - a)
    return x * x * (3 - 2 * x)


def _fade(size, px):
    return 1 - _step(.2, .6, px / size)


def _soft(x, y, px):
    """Told in cells, and so is the pixel: past one cell for a pixel it would be noise, where the page has more pixels."""
    if px >= .6:
        return .5
    i, j = math.floor(x), math.floor(y)
    a, b, c, d = _cell(i, j)
    x, y = x - i, y - j
    x, y = x * x * (3 - 2 * x), y * y * (3 - 2 * y)
    a += (b - a) * x
    t = a + (c + (d - c) * x - a) * y
    return t if px <= .2 else .5 + (t - .5) * _fade(1, px)


def _rule(x, step, wide, px):
    if px >= .6 * step or (d := abs((x / step + .5) % 1 - .5) * step) >= wide + px:
        return 0
    return (1 - _step(wide, wide + px, d)) * _fade(step, px)


def _dots(x, y, step, r, px):
    if px >= .6 * step:
        return 0
    x, y = x / step, y / step
    i, j = math.floor(x), math.floor(y)
    d = math.hypot(x - i - .5 - (_cell(i, j)[0] - .5) * .5, y - j - .5 - (_cell(i + 7, j + 7)[0] - .5) * .5)
    return (1 - _step(r - px / step, r + px / step, d)) * _fade(step, px)


def _grain(x, y, size, px):
    return (_soft(x / size, y / size, 0) - .5) * _fade(size * 1.5, px) if px < .9 * size else 0


@functools.lru_cache(1 << 14)
def _shapes(l, i, j):
    """The shapes of a layer that may cover this part of it, one step wide, the highest first: their middle, and which they are."""
    _, _, _, _, ex, ey, _, _, _, any_, shift, jitter, share = l[:13]
    seed, out = any_ // 2 * 31, []
    for b in (j - 1 + seed, j + seed, j + 1 + seed):
        s = shift * (b - seed) % 1
        for a in (i - 1 + seed, i + seed, i + 1 + seed, i + 2 + seed):
            if share == 1 or _hash(a + 7, b + 15) < share:
                out.append((_hash(a + 3, b + 3), (a - seed + .5 + jitter * (_hash(a, b) - .5) - s) * ex, (b - seed + .5 + jitter * (_hash(a + 5, b + 5) - .5)) * ey, a, b))
    return sorted(out, reverse=True)


@functools.lru_cache(1 << 15)
def _shape(l, a, b):
    """One of them: its way, its colour, and the sides of a chip."""
    t, k, lit = 6.2832 * _hash(a + 9, b + 1) if l[9] % 2 else 0, 16 + 4 * int(_hash(a + 13, b + 2) * l[15]), 1 + l[13] * (2 * _hash(a + 4, b + 11) - 1)
    return math.cos(t), math.sin(t), [v * lit for v in l[k:k + 3]], [(math.cos(w := 1.2566 * n + 1.1 * _hash(a + n, b + 20)), math.sin(w), .6 + .4 * _hash(a + 20, b + n)) for n in range(5)] if l[0] == 1 else ()


RIMMED = [light for _, light in materials.AREA.values()]


def _layer(c, l, u, v, px):
    """A colour under one more layer of a material made for the plan (`materials.packed`)."""
    shape, strength, cover, fine, ex, ey, hl, hw, turn, any_, _, _, share, vary, bend, count = l[:16]
    f, x, y = _fade(fine, px), u * math.cos(turn) + v * math.sin(turn), v * math.cos(turn) - u * math.sin(turn)
    under, c = c, [a + (b - a) * strength * cover * (1 - f) for a, b in zip(c, (l[19], l[23], l[27]))]
    if shape < 4 and f < 1:  # too small to be told apart: a place is one of them or none, the fainter the more of them a pixel holds
        s = fine * 2 ** max(0, math.ceil(math.log2(px / fine)))
        one, k = _hash(math.floor(u / s) + any_ // 2 * 31 + 17, math.floor(v / s) + 9) / cover, strength * (1 - f) / (1 + (px / fine) ** 2)
        n, lit = 16 + 4 * int(one * count), 1 - bend * (1 - RIMMED[shape])
        c = [a + ((l[n + i] * lit - b if one < 1 else 0) - cover * (m - b)) * k for i, (a, b, m) in enumerate(zip(c, under, (l[19], l[23], l[27])))]
    if not f:
        return c
    if shape == 5:
        d, k = l[16:19], _step(.3, .7, _soft(x / hl / 2, y / hw / 2, 0))
    elif shape == 4:
        y += bend * math.sin(6.2832 * x / ex)
        i = math.floor(y / ey + .5) + any_ // 2 * 31
        if _hash(i + 7, 15) >= share:
            return c
        n, lit = 16 + 4 * int(_hash(i + 13, 2) * count), 1 + vary * (2 * _hash(i + 4, 11) - 1)
        d, k, f = [q * lit for q in l[n:n + 3]], _rule(y, ey, hw, px), 1
    else:
        soft = px / min(hl, hw) / 4  # half of its edge, narrow: under it is often another one, not the ground
        wide = 1 + soft
        far = (hl * hl + hw * hw) * wide * wide
        for _, p, q, a, b in _shapes(l, math.floor(x / ex), math.floor(y / ey)):
            p, q = x - p, y - q
            if p * p + q * q > far:
                continue
            cos, sin, d, sides = _shape(l, a, b)
            a, b = (p * cos + q * sin) / hl, (q * cos - p * sin) / hw
            if a > wide or a < -wide or b > wide or b < -wide:
                continue
            e = 1 - math.sqrt(a * a + b * b) if shape == 0 else min(r - a * m - b * n for m, n, r in sides) if shape == 1 else 1 - a * a - abs(b) if shape == 2 else 1 - max(abs(a), abs(b))
            if e > -soft:
                k, lit = _step(-soft, soft, e), 1 - bend * (1 - max(0, min(1, 2 * e)))
                d = [q * lit for q in d]
                break
        else:
            return c
    k *= strength * f
    return [a + (b - a) * k for a, b in zip(c, d)]


def _made(look, c, a, at, g, n, px):
    """The colour of a place, and how much it hides: `g` is its place along its face, `n` the way that faces."""
    (r, s, b), (x, y, z), (u, v), k, white = c, at, g, 1, 0
    up, wall = n[2] > .97, abs(n[2]) < .3
    if type(look) is tuple and look[0] == "layers":  # made for this plan
        c = look[1]
        for l in look[2]:
            c = _layer(c, l, u, v, px)
        return *c, a
    if type(look) is tuple and look[0] == "panel":  # lines of a colour and a width of their own
        w = max(_rule(u, .5, look[2] / 2, px), _rule(v, .5, look[2] / 2, px))
        return *(c + (d - c) * w for c, d in zip((r, s, b), look[1])), a
    if type(look) is tuple and look[0] != "brick":  # pieces of a size of their own, then the colour of one and of a joint
        made, l, w, j, own, joint = look
        f = _fade(min(l, w), px) if up else 0
        i = math.floor(v / w)
        u += i % 2 * l / 2 if made == "setts" else 0
        k, w = .93 + .14 * _hash(i, math.floor(u / l)), max(_rule(v, w, j / 2, px), _rule(u, l, j / 2, px))
        return *(c + (d * k + (e - d * k) * w - c) * f for c, d, e in zip((r, s, b), own, joint)), a
    if type(look) is tuple:  # bricks of several colours, then their joint
        f = _fade(.09, px) if wall else 0
        if not f:
            return r, s, b, a
        i = math.floor(v / .09)
        j = math.floor(u / .25 + i % 2 * .5)
        shade, k, w = look[1 + int(_hash(j + 5, i) * (len(look) - 2))], .93 + .14 * _hash(i, j), max(_rule(v, .09, .006, px), _rule(u + i % 2 * .125, .25, .006, px))
        return *(c + (d * k + (e - d * k) * w - c) * f for c, d, e in zip((r, s, b), shade, look[-1])), a
    if look == "frame":  # a coat of paint: the only one without strokes
        return r, s, b, a
    if look == "grass":
        k = .93 + .17 * (_soft(x * .45, y * .45, px * .45) * .5 + _soft(x * 1.7, y * 1.7, px * 1.7) * .3)
        w = _grain(x, y * .6, .045, px) + .6 * _grain(x, y, .16, px)
        r, s, b = r * (1 + .17 * w), s * (1 + .12 * w), b * (1 + .2 * w)
    elif look in ("gravel", "gravel_dark"):
        if up or wall:
            k = (.95 + .1 * _soft(x * 1.3, y * 1.3, px * 1.3)) * (1 + .3 * _grain(x, y, .1, px))
            if px < .024:
                i = math.floor(y / .04)
                x += .04 * _hash(i, 1)
                k *= 1 + (.8 * _hash(math.floor(x / .04), i) - .38) * _dots(x, y, .04, .42, px)
        elif px < .18:
            i = math.floor(v / .3)
            k = (.95 + .1 * _hash(i, math.floor(u / .35 + i % 2 * .5))) * (1 - .2 * _rule(v, .3, .012, px) - .1 * _rule(u + i % 2 * .175, .35, .006, px))
    elif look == "wood":
        w = v if wall else u
        k = (.95 + .1 * _hash(math.floor(w / .16 + .5), 3)) * (1 - .22 * _rule(w, .16, .008, px)) if px < .1 else 1
    elif look == "bark":
        k = .88 + .24 * _soft(math.atan2(n[1], n[0]) * 5, z * 1.3, px * 1.3)
    elif look == "leaves":
        x, y, z, px = x * 3.2, y * 3.2, z * 3.2, px * 3.2
        k = .84 + .32 * (_soft(x * 1.8 + z * 1.3, y * 1.8 + z * 1.3, px * 1.8) * .6 + _soft(y * 3.1 + x, z * 3.1 + x, px * 3.1) * .4)
    elif look == "water":
        w = y + .12 * math.sin(x * 2.6) + .1 * _soft(x * 1.4, y * 1.4, px * 1.4)
        white = _rule(w, .55, .018, px) * _step(.5, .85, _soft(x * 1.1, y * 2.3, px * 2.3)) * .55
        k = .96 + .08 * _soft(x * .8, y * .8, px * .8)
    elif look in ("earth", "crops"):
        k = (.93 + .14 * _soft(x * 1.6, y * 1.6, px * 1.6)) * (1 + .35 * _grain(x, y, .05, px) + .25 * _grain(x, y, .18, px))
        if look == "crops" and (w := _dots(x + .1, y + .1, .4, .26, px)):
            r, s, b, k = r * k * (1 - w) + 115 * w, s * k * (1 - w) + 166 * w, b * k * (1 - w) + 89 * w, 1
    elif look in ("paving", "concrete"):
        w = .8 if look == "paving" else 2.5
        k = 1 - .05 * max(_rule(u, w, .012, px), _rule(v, w, .012, px))
    elif look == "setts" and px < .14:
        i = math.floor(v / .18)
        k = (.93 + .14 * _hash(i, math.floor(u / .24 + i % 2 * .5))) * (1 - .15 * max(_rule(v, .18, .01, px), _rule(u + i % 2 * .12, .24, .01, px)))
    elif look in ("stone", "steps") and px < .2:
        u, v, f = u / .34, v / .34, _fade(.34, px)
        (d, h), (e, _) = sorted([(math.hypot(p - u, q - v), h) for p, q, h in _stones(math.floor(u), math.floor(v))])[:2]
        k = (1 + f * (.2 * h - .1)) * (1 - .25 * f * (1 - _step(.04, .12 + px / .34, e - d)))
    elif look == "logs" and wall and px < .1:
        j, f = math.floor(v / .17), _fade(.17, px)
        u = u / .17 + j % 2 * .5
        i = math.floor(u)
        d = math.hypot(u - i - .5, v / .17 - j - .5)
        w = 1 - _step(.4, .47, d)
        k = (1 - f + f * (.55 * (1 - w) + (1.05 + .25 * _hash(i, j)) * w)) * (1 - .18 * f * (1 - _step(.03, .06 + px / .17, abs(d - .22))))
    elif look == "logs":
        k = 1 - .18 * _rule(u, .17, .01, px)
    elif look == "mesh":
        w, f = max(_rule(u + v, .22, .008, px), _rule(u - v, .22, .008, px)), _fade(.22, px)
        k, a = 1 - .38 * w * f, a + (.12 + .83 * w - a) * f
    elif look == "glass":
        w = u + v * .9
        w = _rule(w, 2.7, .16, px) * .5 + _rule(w + .45, 2.7, .05, px) * .5
        white, a = w * .5, a + w * .12
    elif look == "panel":
        w = .6 * max(_rule(u, .5, .012, px), _rule(v, .5, .012, px))
        r, s, b = r + (191 - r) * w, s + (217 - s) * w, b + (242 - b) * w
    elif look == "metal" and wall:
        k = 1 - .1 * _rule(u, .2, .015, px)
    elif look == "building":
        k = .985 + .03 * _soft(u * 1.3, v * 1.3, px * 1.3)
    elif look == "tarp":
        k = .96 + .08 * _soft(u * 2.2, v * 2.2, px * 2.2)
    elif look == "asphalt":
        k = .97 + .06 * _soft(x * 6, y * 6, px * 6)
    elif look == "paper":
        w = .03 * _soft(x * 3, y * 3, px * 3)
        r, s, b = r * (.915 + w), s * (.93 + w), b * (.915 + w)
    elif look == "pane":
        w = u + v * .9
        white = (_rule(w, 1.3, .09, px) + _rule(w + .24, 1.3, .03, px)) * .35
    elif look == "brick" and wall and px < .15:
        i = math.floor(v / .09)
        k = .93 + .14 * _hash(i, math.floor(u / .25 + i % 2 * .5))
        w = .7 * max(_rule(v, .09, .006, px), _rule(u + i % 2 * .125, .25, .006, px))
        r, s, b = r * (1 + .16 * w), s * (1 + .2 * w), b * (1 + .22 * w)
    elif look == "slats" and wall:
        k = 1 - .3 * _rule(v, .14, .014, px)
    elif look == "frosted":
        k = .95 + .1 * _soft(u * 2.2, v * 1.1, px * 2.2)
    elif look == "timber":
        k = .93 + .14 * _soft(u * 28, v * 1.6, px * 28)
    k *= 1 - white
    white *= 255
    return r * k + white, s * k + white, b * k + white, a


def _light(n, side, thin, kind):
    """What the light leaves of each colour, on what faces `n` in a face turned to `side`. No shadow is cast here, as some are on the page."""
    sun = 1 if side[0] * SUN[0] + side[1] * SUN[1] + side[2] * SUN[2] > 0 else .6 if thin < 1 else 0
    sun = sun and sun * _step(-.1, .75, n[0] * SUN[0] + n[1] * SUN[1] + n[2] * SUN[2])
    up = .03 * max(n[2], 0)
    L = .69 + .33 * sun + up, .7 + .3 * sun + up, .72 + .23 * sun + up  # shade is nearly neutral: a bluer one turns beige, brick and wood grey
    return tuple(v + (1 - v) * .35 for v in L) if kind == "land" else L


PALE = {"missing": .55, "doubtful": .22}  # when its height is not known, or not sure


def _facing(corners, t):
    """Which way a face looks, how long that is told, and for a smooth one its first corner, then which way it looks there and how much that
    changes along each axis: as its corners turn, the other way round when it is seen from behind."""
    a, b, c = (corners[i] for i in t[:3])
    (p, q, r), (l, m, o) = ([j - i for i, j in zip(a, e)] for e in (b, c))
    n, soft = (q * o - r * m, r * l - p * o, p * m - q * l), None
    if len(t) > 3:
        q_, r_ = (l, m, o), (p, q, r)
        pp, pq, qq = sum(v * v for v in r_), sum(v * w for v, w in zip(r_, q_)), sum(v * v for v in q_)
        det = pp * qq - pq * pq or 1
        U, V = [(qq * v - pq * w) / det for v, w in zip(r_, q_)], [(pp * w - pq * v) / det for v, w in zip(r_, q_)]
        soft = a, [(i, *(u * (j - i) + v * (k - i) for u, v in zip(U, V))) for i, j, k in zip(*t[3:])]
    return n, math.hypot(*n) or 1, soft


def _coloured(eye, box, shown, plain, veils, W):
    """The pixels: each thing seen in one is worked out there once, not at each of the places tested in it."""
    left, top, wide, high = box
    (far, whose), ((near, over), (near2, over2)) = plain, veils
    side, F, faces = wide / W, eye.focal * W / wide, {}

    def turned(f, ray):
        """What is the same all over a face: made of, turned to, lit."""
        _, (look, c, thin, kind, way), corners, t, _ = shown[f]
        n, size, soft = _facing(corners, t)
        if n[0] * ray[0] + n[1] * ray[1] + n[2] * ray[2] > 0:  # a face has no back
            size = -size
            soft = soft and (soft[0], [[-v for v in L] for L in soft[1]])
        n = n[0] / size, n[1] / size, n[2] / size
        flat = math.hypot(n[0], n[1]) or 1
        faces[f] = got = look, c, thin, PALE.get(kind, 0), n, (math.cos(way), math.sin(way)) if n[2] > .97 else (-n[1] / flat, n[0] / flat, 1 / max(.2, flat)), _light(n, n, thin, kind), soft
        return got

    def shade(f, ray, z):
        got = faces.get(f) or (turned(f, ray) if shown[f][1] else None)
        if not got:
            return shown[f][2]
        look, c, thin, pale, n, along, light, soft = got
        (p, q, r), (l, m, o) = ray, n
        x, y, up = eye.x + p / z, eye.y + q / z, eye.height + r / z
        # a pixel covers more of what is seen along it: between its two sides, or the ground would have no strokes but at one's feet
        px = 1 / (z * F * math.sqrt(max(.02, abs(p * l + q * m + r * o) / math.sqrt(p * p + q * q + r * r))))
        turn = n
        if soft:
            i, j, k = x - soft[0][0], y - soft[0][1], up - soft[0][2]
            l, m, o = turn = [v + a * i + b * j + d * k for v, a, b, d in soft[1]]
            s = math.sqrt(l * l + m * m + o * o) or 1
            light = _light((l / s, m / s, o / s), turn, thin, None)
        if look == "leaves" and px < .18:  # tufts, that take the light each its own way
            X, Y, Z, s = 3.2 * x, 3.2 * y, 3.2 * up, 1.1 * _fade(.3, px)
            l, m, o = l + s * (_soft(X + Z * .7, Y + Z * .7, 0) - .5), m + s * (_soft(Y + X * .7 + 9, Z + X * .7 + 9, 0) - .5), o + s * (_soft(Z + Y * .7 + 17, X + Y * .7 + 17, 0) - .5)
            s = math.sqrt(l * l + m * m + o * o) or 1
            light = _light((l / s, m / s, o / s), turn, thin, None)
        r, s, b, a = _made(look, c, thin, (x, y, up), (x, y) if soft and look == "tarp" else (x * along[0] + y * along[1], y * along[0] - x * along[1]) if n[2] > .97 else (x * along[0] + y * along[1], up * along[2]), n, px)
        if pale:
            r, s, b = r + (255 - r) * pale, s + (255 - s) * pale, b + (255 - b) * pale
        r, s, b = r * light[0], s * light[1], b * light[2]
        return r if r < 255 else 255, s if s < 255 else 255, b if b < 255 else 255, a

    out, step, even = bytearray(), W // 16, {}  # what has no strokes is of one colour all over a face
    for y in range(len(far) // W):
        if not any(whose[y * W:y * W + W]) and not any(over[y * W:y * W + W]) and not any(over2[y * W:y * W + W]):
            out += bytes(SKY) * W
            continue
        # the way of each pixel, between those of a few: a lens bends little from one to the next
        K = [[v / eye.focal for v in eye._sight(left + side * (16 * x + .5), top + side * (y + .5))] for x in range(step + 1)]
        rays = [(a + (d - a) * k, b + (e - b) * k, c + (f - c) * k) for (a, b, c), (d, e, f) in zip(K, K[1:]) for k in (v / 16 for v in range(16))]
        for i, (ray, f, g, m) in enumerate(zip(rays, whose[y * W:y * W + W], over[y * W:y * W + W], over2[y * W:y * W + W]), y * W):
            if not g and not m and f in even:
                out += even[f]
                continue
            C = shade(f, ray, far[i])
            for g_, z in ((g, near[i]), (m, near2[i])) if near2[i] > near[i] else ((m, near2[i]), (g, near[i])):  # the farther first
                if not g_:
                    continue
                *G, k = shade(g_, ray, z)
                C = [u * k + v * (1 - k) for u, v in zip(G, C)]
            C = bytes((int(C[0]), int(C[1]), int(C[2])))
            if not g and not m and (not shown[f][1] or shown[f][1][0] == "frame" and len(shown[f][3]) == 3):
                even[f] = C
            out += C
    return (W, len(out) // 3 // W), bytes(out)


def seen(parts, eye, box, only=None, across=WIDE):
    """This part of the photo ([left, top, wide, high]) as the 3D: its size, its pixels in RGB, and how many of them each thing has.
    `only`: no picture, just how many of them this thing has, counted from one place in `ROUGH` x `ROUGH`.
    `across`: how many pixels, a multiple of 16."""
    left, top, wide, high = box
    W, H = (n := across // (ROUGH if only else 1), max(1, round(n * high / wide)))
    k, lens = W / wide, bool(eye.bend or eye.tube)
    # The faces are drawn as a perfect lens would show them: there what is straight stays so, and how far it is goes evenly. That picture is
    # bent into the photo after that. `W_`, `H_`: its size, `left_`, `top_`: its corner from the middle of the image, `k_`: its scale.
    here = lambda u, v: unbent(u - eye.cu, v - eye.cv, eye.bend, eye.W, eye.tube)
    left_, top_, k_, W_, H_ = left - eye.cu, top - eye.cv, k, W, H
    if lens:
        rim = [here(left + wide * a, top + high * b) for i in range(17) for a, b in ((i / 16, 0), (i / 16, 1), (0, i / 16), (1, i / 16))]
        (left_, right_), (top_, low_) = ((min(q[i] for q in rim), max(q[i] for q in rim)) for i in (0, 1))
        k_ = min(k, 2 * W / (right_ - left_), 2 * H / (low_ - top_))
        W_, H_ = math.ceil((right_ - left_) * k_) + 1, math.ceil((low_ - top_) * k_) + 1
    limit = max((eye._ahead(*p)[0] for o in parts if o["told"].get("id") == only for p in _ready(o)[1]), default=0) if only else math.inf  # what is farther does not hide it
    if quick.LIB and not W % 16:  # the same as what follows, in Rust: change both
        [_ready(o) for o in parts]
        grid = lens and [v for y in range(H) for x in range(W // 16 + 1) for v in here(left + (16 * x + .5) / k, top + (y + .5) / k)]
        got = quick.draw(parts, eye, (left_, top_, k_, W_, H_), (left, top, k), (W, H), CLOSE, limit, grid or None, only)
        if got is not None and only:
            return None, None, {only: int(got.get(only, 0)) * ROUGH ** 2}
        if got is not None:
            places, faces, cover, count = got
            pieces, opened, shown = [(o, data) for o in parts for data, _ in _ready(o)[0]], {}, [(None, None, SKY, None, 0)]
            for n, group, t in faces:  # only the pieces that are seen are opened
                o, data = pieces[n]
                corners, F = opened.get(n) or opened.setdefault(n, marshal.loads(data))
                paint, T, edge, *_ = F[group]
                shown.append((o["told"].get("id"), paint, corners, T[t], 0) if t >= 0 else (None, None, edge, None, 0))
            ways = [v / eye.focal for y in range(H) for x in range(W // 16 + 1) for v in eye._sight(left + wide / W * (16 * x + .5), top + wide / W * (y + .5))]
            out = quick.coloured(eye, SUN, eye.focal * W / wide, ways, (W, H), shown, _facing, PALE, places)
            if out is None:
                plain, *veils = ([a[i:i + W * H] for a in places] for i in range(0, 3 * W * H, W * H))
                out = _coloured(eye, box, shown, plain, veils, W)[1]
            return (W, H), cover(out), {k: math.ceil(n) for k, n in count.items()}
    # What each place shows is the number of a face in `shown`, and the inverse of how far it is; what it looks like is worked out at the
    # end, for what is left to see. What is seen through is kept apart: the nearest clear pane, and the nearest
    # of what is cloudy (water, frosted glass), which shows behind a clear one. shortcut: one of each, two alike one behind the other show as one.
    plain, glass, cloudy = (([0.0] * (W_ * H_), [0] * (W_ * H_)) for _ in range(3))
    shown, strokes, veil, ceil = [(None, None, SKY, None, 0)], [], {}, math.ceil

    def on(p):  # its place in that picture, the inverse of how far it is, and how far
        far, r, w = eye._ahead(*p)
        if far < .05:
            return None, None, None, far
        u, v = eye.focal * r / far, eye.focal * w / far
        return (u * eye.cos - v * eye.sin - left_) * k_, (u * eye.sin + v * eye.cos - top_) * k_, 1 / far, far

    def cut(P, Q):  # what is before the lens
        return [on(p) for p in _cut(P, [q[3] for q in Q], CLOSE)]

    def bend(q):  # from that picture to the photo
        if not lens:
            return q[:3]
        uv = bent(q[0] / k_ + left_, q[1] / k_ + top_, eye.bend, eye.W, eye.tube)
        return uv and ((uv[0] + eye.cu - left) * k, (uv[1] + eye.cv - top) * k, q[2])
    for o, (data, ends) in ((o, piece) for o in parts for piece in _ready(o)[0]):
        B = [on(p) for p in ends]
        if all(p[3] < CLOSE for p in B) or min(p[3] for p in B) > limit:
            continue
        # out of this part of the photo, as most things are
        if all(p[0] is not None for p in B) and (max(p[0] for p in B) < 0 or min(p[0] for p in B) > W_ or max(p[1] for p in B) < 0 or min(p[1] for p in B) > H_):
            continue
        corners, faces = marshal.loads(data)
        id, C = o["told"].get("id"), [on(p) for p in corners]
        whole = all(q[0] is not None and q[3] >= CLOSE for q in C)
        for paint, T, edge, lines, sheet in faces:
            depth, whose = plain if paint[2] == 1 else cloudy if paint[2] > .5 else glass
            fine = Counter()  # the sides of faces thinner than a pixel
            for t in T:
                a, b, c = C[t[0]], C[t[1]], C[t[2]]
                fan = ((a, b, c),)
                if not whole and (a[0] is None or b[0] is None or c[0] is None or a[3] < CLOSE or b[3] < CLOSE or c[3] < CLOSE):
                    if max(a[3], b[3], c[3]) < CLOSE:
                        continue
                    Q = cut([corners[i] for i in t[:3]], (a, b, c))
                    fan = [(Q[0], Q[i], Q[i + 1]) for i in range(1, len(Q) - 1)]
                for a, b, c in fan:
                    if a[1] > b[1]:
                        a, b = b, a
                    if b[1] > c[1]:
                        b, c = c, b
                        if a[1] > b[1]:
                            a, b = b, a
                    (ax, ay, az, _), (bx, by, bz, _), (cx, cy, cz, _) = a, b, c
                    if cy < 0 or ay > H_:
                        continue
                    if not only and not sheet and paint[2] == 1 and paint[3] not in ("land", "flat"):  # not a strip of a wall that was cut round its openings: thinner than a pixel, as a wire or a twig: it would be on the middle of a few only, and is drawn as a line, as faint as it is thin
                        p, q = max(((a, c), (a, b), (b, c)), key=lambda s: abs(s[0][0] - s[1][0]) + abs(s[0][1] - s[1][1]))
                        size, twice = math.hypot(p[0] - q[0], p[1] - q[1]), abs((bx - ax) * (cy - ay) - (cx - ax) * (by - ay))
                        if size > 2 and twice < .7 * size:
                            fine.update(map(frozenset, ((t[0], t[1]), (t[1], t[2]), (t[2], t[0]))))
                            # half a side of the wire, and the side behind it, which nothing hides here, is drawn as well
                            strokes.append((tuple(v * .85 for v in paint[1]), None, (), (p, q), True, twice / size / 4, id))
                            continue
                    y0, y1 = ceil(ay - .5), ceil(cy - .5)
                    if y0 == y1 or ax < 0 and bx < 0 and cx < 0 or ax > W_ and bx > W_ and cx > W_:  # outside, or so small that it is on the middle of no pixel
                        continue
                    area = (bx - ax) * (cy - ay) - (cx - ax) * (by - ay)
                    if -1e-9 < area < 1e-9:
                        continue
                    across = ((bz - az) * (cy - ay) - (cz - az) * (by - ay)) / area
                    down = ((bx - ax) * (cz - az) - (cx - ax) * (bz - az)) / area
                    long, first, last = (cx - ax) / (cy - ay), (bx - ax) / (by - ay) if by > ay else 0, (cx - bx) / (cy - by) if cy > by else 0
                    f = 0
                    for y in range(y0 if y0 > 0 else 0, y1 if y1 < H_ else H_):
                        at = y + .5
                        l, r = ax + (at - ay) * long, ax + (at - ay) * first if at < by else bx + (at - by) * last
                        x0, x1 = (ceil(l - .5), ceil(r - .5)) if l < r else (ceil(r - .5), ceil(l - .5))
                        if x0 < 0:
                            x0 = 0
                        if x1 > W_:
                            x1 = W_
                        if x0 >= x1:
                            continue
                        if not f:
                            f = len(shown)
                            shown.append((id, paint, corners, t, abs(across) + abs(down)))
                        near, i, j = az + across * (x0 + .5 - ax) + down * (at - ay), y * W_ + x0, y * W_ + x1
                        if j - i > 12:  # a long row is all before or all behind what is there, nearly always
                            end = near + across * (j - i - 1)
                            there = depth[i:j]
                            if max(there) < min(near, end):
                                depth[i:j] = itertools.islice(itertools.count(near, across), j - i)
                                whose[i:j] = [f] * (j - i)
                                continue
                            if min(there) >= max(near, end):
                                continue
                        for i in range(i, j):
                            if near > depth[i]:
                                depth[i], whose[i] = near, f
                            near += across
            strokes += [] if only else [(edge, paint[3], [corners[i] for i in l], [C[i] for i in l], whole, 1, None) for l in lines if fine[frozenset(l)] < 2]
    if lens:  # each pixel of the photo takes what is there in the picture of the perfect lens
        take = []
        for y in range(H):
            K = [here(left + (16 * x + .5) / k, top + (y + .5) / k) for x in range(W // 16 + 1)]
            for (a, b), (c, d) in zip(K, K[1:]):
                x_, y_, along, down = (a - left_) * k_, (b - top_) * k_, (c - a) * k_ / 16, (d - b) * k_ / 16
                take += [min(H_ - 1, max(0, int(y_ + down * n))) * W_ + min(W_ - 1, max(0, int(x_ + along * n))) for n in range(16)]
        plain, glass, cloudy = (tuple([L[i] for i in take] for L in q) for q in (plain, glass, cloudy))
    far, whose = plain
    for near, over in (glass, cloudy):
        for i, f in enumerate(over):
            if f and near[i] <= far[i]:
                over[i] = 0
    count = Counter()
    for L in (whose, glass[1], cloudy[1]):  # before the lines: they are of no thing
        for f, n in Counter(L).items():
            if f and shown[f][0] is not None:
                count[shown[f][0]] += n
    if only:
        return None, None, {only: count[only] * ROUGH ** 2}
    for edge, kind, P, Q, whole, much, id in strokes:  # a long one that the lens bends is cut, and its halves go to the end of the list
        if not whole and any(q[3] < CLOSE for q in Q):
            if max(q[3] for q in Q) < CLOSE:
                continue
            Q = cut(P, Q)
        a, b = Q[:2]
        if max(a[0], b[0]) < 0 or min(a[0], b[0]) > W_ or max(a[1], b[1]) < 0 or min(a[1], b[1]) > H_:
            continue
        long_ = math.hypot(a[0] - b[0], a[1] - b[1])
        if lens and long_ > 32:
            m = tuple((v + w) / 2 for v, w in zip(a, b))
            strokes += [(edge, kind, P, pair, True, much, id) for pair in ((a, m), (m, b))]
            continue
        if not (a := bend(a)) or not (b := bend(b)):
            continue
        (ax, ay, az), (bx, by, bz) = a, b
        if much < 1:
            much = min(.99, much * math.hypot(ax - bx, ay - by) / (long_ or 1))  # as wide as it is in the photo
        flat = abs(bx - ax) > abs(by - ay)
        if not flat:
            ax, ay, bx, by = ay, ax, by, bx
        if ax > bx:
            ax, ay, az, bx, by, bz = bx, by, bz, ax, ay, az
        (long, high), (one, next) = ((W, H), (1, W)) if flat else ((H, W), (W, 1))
        x0, x1 = max(0, ceil(ax - .5)), min(long, ceil(bx - .5))
        if x0 >= x1 or max(ay, by) < 0 or min(ay, by) > high:
            continue
        slope, deep = (by - ay) / (bx - ax), (bz - az) / (bx - ax)
        shown.append((None, None, edge, None, 0))
        f = len(shown) - 1
        for x in range(x0, x1):
            if kind == "doubtful" and (x - x0) % 5 > 2:
                continue
            d = x + .5 - ax
            y, z = ceil(ay + slope * d) - 1, az + deep * d
            if 0 <= y < high:
                i = x * one + y * next
                # a line is on the faces it ends: they are held back by how much they go away in a pixel, or they would hide it
                if z + shown[whose[i]][4] >= far[i]:
                    if much < 1:
                        *was, bare = veil.get(i, (0, 0, 0, 1))
                        veil[i] = *(v * (1 - much) + e * much for v, e in zip(was, edge)), bare * (1 - much)
                        count[id] += much
                    else:
                        far[i], whose[i] = max(z, far[i]), f
    size, out = _coloured(eye, box, shown, plain, (glass, cloudy), W)
    if veil:
        out = bytearray(out)
        for i, (*c, bare) in veil.items():
            out[3 * i:3 * i + 3] = bytes(int(v + w * bare) for v, w in zip(c, out[3 * i:3 * i + 3]))
    count.pop(None, None)
    return size, bytes(out), {k: math.ceil(n) for k, n in count.items()}
