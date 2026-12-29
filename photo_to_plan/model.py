"""The plan in 3D as one glTF file (GLB): what the 3D screen of the editor shows, and what another program opens. Plain shapes in the
colours of the plan, never an image. A thing whose height nobody read lies on the ground as its outline, and says so."""
import json
import marshal
import math
import operator
import pickle
import re
import struct
from functools import lru_cache
from pathlib import Path

from . import materials, quick, things
from .site import NEAREST, PIECES
from .solid import _high
from .shapes import THIN, _area, dressed, hooped, normal, stones, within
from .walk import core, crosses, inside, near, outline, touches

# [fill, outline] of each look: told once, where the plan is drawn
LOOK = {k: (fill, edge) for k, fill, edge in re.findall(r'(\w+): \["(#\w{6})", "(#\w{6})"\]', next(l for l in (Path(__file__).parent / "editor.html").read_text(encoding="utf-8").splitlines() if l.startswith("const LOOK =")))}
# what the plan does not draw: solar panels, the panes and the frame of a window, a cloudy pane, bricks, horizontal slats, the grain of a post, bark
LOOK |= {"bark": ("#7b6a58", "#4a3f34"), "panel": ("#5d6f82", "#33414f"), "pane": ("#8fa9b8", "#4c5a63"), "frame": ("#f0f0ec", "#8b8b85"), "frosted": ("#dde4e0", "#98a39d"), "brick": ("#c0937c", "#7a5a4a"), "slats": ("#7d858c", "#454b50"), "timber": LOOK["wood"]}
LYING = ("grass", "gravel", "gravel_dark", "earth", "crops", "asphalt")  # drawn from above: on an upright face their grains would be stripes from top to bottom
PAPER, CONTOUR = "#fbfcfa", "#e3e8df"
RANK = ("ground", "movable", "go_around", "covered", "closed", "enclosed", "line")  # what is drawn over what, as on the plan
CLEAR = .7  # water over its bed: how much of its colour stays, in tenths, as for what is `THIN`
CELL = 1  # metres between two heights of the ground, which is cut besides along walls and deep water
LEVEL = .005  # metres: a slab less high above what is beside it has no edge there
SHARP = math.cos(math.radians(75))  # between two smooth faces, a wider angle stays an edge: the lip of a pot does, the six sides of a post do not
SEAM = .02  # metres: two grounds closer than this touch
MOST = 40000  # cells: a larger site has larger ones


class Land:
    """The ground as flat triangles between heights read every `step` metres, cut along the walls that may hold it: it can be higher on
    one side of them. It is cut along the shores of water too, and stays as it was: the pieces of one side can then be taken off or lowered. What is drawn on it is cut along these triangles, so that it lies on it."""

    def __init__(self, ground, wide, high, walls=(), corner=(0, 0), shores=()):
        self.corner = corner
        self.step = max(CELL, math.sqrt(wide * high / MOST), max(wide, high) / MOST)  # the last one for a long and narrow site
        self.nx, self.ny = math.ceil(wide / self.step), math.ceil(high / self.step)
        self.sx, self.sy = wide / self.nx, high / self.ny
        x0, y0 = corner
        Z = [[ground(x0 + i * self.sx, y0 + j * self.sy) for i in range(self.nx + 1)] for j in range(self.ny + 1)]
        self.cells = {}
        for j in range(self.ny):
            for i in range(self.nx):
                A, B, C, D = ((x0 + k * self.sx, y0 + l * self.sy, Z[l][k]) for k, l in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)))
                self.cells[i, j] = [(A, B, D), (B, C, D)]
        for a, b, ground in [*((a, b, ground) for a, b in walls), *((a, b, None) for a, b in shores)]:
            l = math.dist(a, b)
            for k in self._under([a, b]) if l else ():
                self.cells[k] = [t for T in self.cells[k] for t in _split(T, a, b, l, ground)]

    def _under(self, P):
        """The cells under the rectangle around these places."""
        (x0, x1), (y0, y1) = ((min(p[k] for p in P) - self.corner[k], max(p[k] for p in P) - self.corner[k]) for k in (0, 1))
        return [(i, j) for i in range(max(0, int(x0 / self.sx)), min(self.nx, int(x1 / self.sx) + 1)) for j in range(max(0, int(y0 / self.sy)), min(self.ny, int(y1 / self.sy) + 1))]

    def at(self, x, y):
        k = max(0, min(self.nx - 1, int((x - self.corner[0]) / self.sx))), max(0, min(self.ny - 1, int((y - self.corner[1]) / self.sy)))
        return _on(max(self.cells[k], key=lambda T: min(_shares(T, x, y))), x, y)

    def whole(self):
        return [t for L in self.cells.values() for t in L]

    def laid(self, P, lift):
        """An outline as triangles that lie on the ground."""
        out = []
        for t in triangles(P):
            t = [P[k][:2] for k in t]
            (ax, ay), (bx, by), (cx, cy) = t
            turn = 1 if (bx - ax) * (cy - ay) > (by - ay) * (cx - ax) else -1
            sides = [(-(q[1] - p[1]) * turn, (q[0] - p[0]) * turn, ((q[1] - p[1]) * p[0] - (q[0] - p[0]) * p[1]) * turn) for p, q in zip(t, t[1:] + t[:1])]
            for k in self._under(t):
                x, y = self.corner[0] + k[0] * self.sx, self.corner[1] + k[1] * self.sy
                off = [[u * i + v * j + w for i in (x, x + self.sx) for j in (y, y + self.sy)] for u, v, w in sides]
                if any(max(L) <= 0 for L in off):  # the whole cell is beside it
                    continue
                if all(min(L) >= 0 for L in off):  # or in it
                    out += [tuple((*c[:2], c[2] + lift) for c in T) for T in self.cells[k]]
                    continue
                for T in self.cells[k]:
                    c = [(*p, _on(T, *p) + lift) for p in within(t, T)]
                    out += [(c[0], c[k], c[k + 1]) for k in range(1, len(c) - 1)]
        return out

    def _crossing(self, a, b):
        """The part of a line over the ground, by its two ends."""
        t0, t1 = 0, 1
        for k, size in ((0, self.nx * self.sx), (1, self.ny * self.sy)):
            d, lo, hi = b[k] - a[k], self.corner[k] - a[k], self.corner[k] + size - a[k]
            if not d:
                if lo > 0 or hi < 0:
                    return None
                continue
            t0, t1 = max(t0, min(lo / d, hi / d)), min(t1, max(lo / d, hi / d))
        return [[a[k] + (b[k] - a[k]) * t for k in (0, 1)] for t in (t0, t1)] if t0 < t1 else None

    def line(self, P, lift, dashed=False):
        """The edges of an outline, laid on the ground; in dashes, of the size of those of the plan."""
        out = []
        for a, b in zip(P, P[1:]):
            if not (l := math.dist(a[:2], b[:2])):
                continue
            step, drawn = (.4, .25) if dashed else (l / math.ceil(l / self.step * 2),) * 2
            if l > 2 * (self.nx * self.sx + self.ny * self.sy):  # it goes far beyond the ground: only what crosses it is drawn
                ends = self._crossing(a, b)
                out += self.line(ends, lift, dashed) if ends else []
                continue
            at = lambda d: (lambda x, y: (x, y, self.at(x, y) + lift))(*(a[k] + (b[k] - a[k]) * min(1, d / l) for k in (0, 1)))
            out += [(at(i * step), at(i * step + drawn)) for i in range(math.ceil(l / step - 1e-9))]
        return out


def _shares(T, x, y):
    """What each corner of a triangle counts for at a place; all positive inside it."""
    (ax, ay, _), (bx, by, _), (cx, cy, _) = T
    d = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax) or 1e-12
    v, w = ((x - ax) * (cy - ay) - (y - ay) * (cx - ax)) / d, ((bx - ax) * (y - ay) - (by - ay) * (x - ax)) / d
    return 1 - v - w, v, w


def _on(T, x, y):
    return sum(s * p[2] for s, p in zip(_shares(T, x, y), T))


def _mean(P):
    return [sum(p[k] for p in P) / len(P) for k in (0, 1)]


def _dry(L, over):
    """What is not under this water, of triangles or lines cut along its shore."""
    for Q in over:
        x0, x1, y0, y1 = (f(p[k] for p in Q) + d for k in (0, 1) for f, d in ((min, -1e-6), (max, 1e-6)))
        L = [f for f in L if not (x0 <= f[0][0] <= x1 and y0 <= f[0][1] <= y1 and inside(Q, *_mean(f)))]
    return L


def _split(T, a, b, l, ground):
    """A triangle of the ground cut by a wall: along it, each piece has the height of its own side. Without `ground`, both keep that of the triangle:
    its neighbour may not be cut there, and any other height would open a slit between them."""
    n, u = (-(b[1] - a[1]) / l, (b[0] - a[0]) / l), ((b[0] - a[0]) / l, (b[1] - a[1]) / l)
    away = lambda p: (p[0] - a[0]) * n[0] + (p[1] - a[1]) * n[1]
    along = [(p[0] - a[0]) * u[0] + (p[1] - a[1]) * u[1] for p in T]
    if max(map(away, T)) < 1e-6 or min(map(away, T)) > -1e-6 or max(along) < 0 or min(along) > l:
        return [T]
    out = []
    for side in (1, -1):
        P = []
        for p, q in zip(T, T[1:] + T[:1]):
            s, t = side * away(p), side * away(q)
            if s >= 0:
                P.append(p)
            if s * t < 0:
                x, y = (p[k] + (q[k] - p[k]) * s / (s - t) for k in (0, 1))
                P.append((x, y, ground(x + side * n[0] * .05, y + side * n[1] * .05) if ground else p[2] + (q[2] - p[2]) * s / (s - t)))
        out += [(P[0], P[k], P[k + 1]) for k in range(1, len(P) - 1)]
    return out


def triangles(P):
    """The triangles of a flat ring, as places in it: its ears cut one after the other. Seen from above, or from the side for a wall."""
    i, j = 0, 1
    if len(P[0]) > 2:  # seen from the side it faces most
        n = normal(P)
        i, j = ((1, 2), (2, 0), (0, 1))[max(range(3), key=lambda k: abs(n[k]))]
    Q, left, out = [(p[i], p[j]) for p in P], list(range(len(P))), []
    turn = lambda a, b, c: (Q[b][0] - Q[a][0]) * (Q[c][1] - Q[a][1]) - (Q[b][1] - Q[a][1]) * (Q[c][0] - Q[a][0])
    way = 1 if sum(Q[a][0] * Q[b][1] - Q[b][0] * Q[a][1] for a, b in zip(left, left[1:] + left[:1])) > 0 else -1
    while len(left) > 3:
        for m, b in enumerate(left):
            a, c = left[m - 1], left[(m + 1) % len(left)]
            if turn(a, b, c) * way > 0 and not any(turn(a, b, d) * way >= 0 and turn(b, c, d) * way >= 0 and turn(c, a, d) * way >= 0 for d in left if d not in (a, b, c) and Q[d] not in (Q[a], Q[b], Q[c])):
                break
        else:  # nothing but points in a line, or an outline that crosses itself
            m = min(range(len(left)), key=lambda m: abs(turn(left[m - 1], left[m], left[(m + 1) % len(left)])))
        out.append((left[m - 1], left[m], left[(m + 1) % len(left)]))
        del left[m]
    return [*out, tuple(left)]


def edges(faces):
    """The lines to draw: where two faces meet at an angle, or where one ends. Not where a face was only cut in two, nor along what is round or a ribbon."""
    if told := quick.faces(faces, cut=False):
        return told[1]
    at, seen = lambda p: tuple(round(v, 3) for v in p), {}
    for kind, F in faces:
        n = normal(F)
        for a, b in zip(F, F[1:] + F[:1]):
            if at(a) != at(b):
                seen.setdefault(frozenset((at(a), at(b))), []).append((kind, n, a, b))
    return [(L[0][2], L[0][3]) for L in seen.values() if not all(k == "curve" for k, *_ in L) and (len(L) == 1 or abs(sum(u * v for u, v in zip(L[0][1], L[1][1]))) < .97)]


def _cut(L):
    """The triangles of these faces [(kind, ring)], by the numbers of their corners, those of all the faces one after the other, and the lines to draw."""
    if told := quick.faces(L):
        return told
    T, at = [], 0
    for _, f in L:
        T += [tuple(at + k for k in t) for t in triangles(f)]
        at += len(f)
    return T, edges(L)


@lru_cache(maxsize=64)  # the plan is drawn again after each change, and few of them are of a pond
def bed(P, shore, deep):
    """The bed of this part of a pond, as triangles of places and how far each is under the water: as much as from the shore, `deep` at most."""
    size = max(min(core(shore, .1)[1] / 2, deep), math.sqrt(_area(P)) / 20, sum(math.dist(p, q) for p, q in zip(P, P[1:] + P[:1])) / 200)
    todo, out = [tuple(P[k] for k in t) for t in triangles(P)], []
    while todo:
        a, b, c = max(((T[k - 2], T[k - 1], T[k]) for T in [todo.pop()] for k in range(3)), key=lambda T: math.dist(*T[:2]))
        if math.dist(a, b) <= size:
            out.append((a, b, c))
        else:  # a side too long is cut in its middle, for both the triangles that share it: no gap opens between them
            m = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
            todo += [(a, m, c), (m, b, c)]
    under = {p: min(deep, near([*shore, shore[0]], *p)) for T in out for p in T}
    return [[(*p, under[p]) for p in T] for T in out]


# a change of the plan is seldom one of more than a few things: what the others were made of tells that they are as they were
_painted = {}  # {(thing, part): (the ground, what it is made of, what it is drawn with)}
_lands = []  # the last ones, the newest last: (the ground, what it is cut by, the land with its banks, {what is laid: what it is drawn with})
LANDS = 4  # the plan, and the zones that are looked at


class Drawn(list):
    """What a thing is drawn with. Once it is sent, `fold` leaves only the bytes that were sent, five times lighter: who reads it again opens them.
    Only to go through then: its length is no longer told."""
    data = None

    def fold(self, data):
        self.data = data
        self.clear()

    def __iter__(self):
        return iter(pickle.loads(self.data)["painted"]) if self.data else super().__iter__()


def _dressed(S, t, e):
    """What a thing is drawn with."""
    alone = not t["braces"]  # those go to the posts around
    made = marshal.dumps((e, materials.of(S.site, e, [t]), [o for o in S.things if o["id"] == t["id"]], things.of(S.site, e.get("thing")), S.set, S.afloat.get(t["id"]), S.on.get(t["id"]), t["does"] == "closed" and t["low_m"] is not None and S.under(t["id"])._carried(t)), 2) if alone else None  # ten times quicker than `repr`: a model holds thousands of figures
    had = _painted.get((t["id"], t["part"]))
    if had and alone and had[0] is S.rests_on and had[1] == made:
        return had[2]
    out = Drawn(painting(_coloured(dressed(S, t), t.get("own_look") or e["look"], e.get("colour"), materials.told(S.site, e.get("material"))), t))
    _painted[t["id"], t["part"]] = S.rests_on, made, out
    return out


def paint(look):
    """A material, or one in a colour of its own ("leaves #2f3b2c"), or a coat of paint ("#c04040"): what it is made of, its colour, and that of its edges."""
    if m := materials.read(look):
        return m["near"], (fill := materials.afar(look)), _mixed([fill], (.6,) * 3)
    made, _, own = look.rpartition("#")
    return (made.strip() or "frame", "#" + own, "#" + "".join(f"{int(own[k:k + 2], 16) * 6 // 10:02x}" for k in (0, 2, 4))) if own != look else (look, *LOOK[look])


def _ground(S, q):
    """What a ground is drawn with: its look, or its material of this plan, in its own colour if it has one."""
    return materials.told(S.site, " ".join([q.get("material") or q["look"], *([q["colour"]] if "colour" in q else [])]))


def _bricks(t, fill):
    """The colours of the bricks of a thing then that of their joint, when either was told."""
    if not (t.get("bricks") or t.get("joint")):
        return None
    shades = t.get("bricks") or [fill]
    return [*shades, t.get("joint") or _mixed(shades, (1.16, 1.2, 1.22))]


def _pieces(q, fill):
    """What a ground laid piece by piece shows, when it was told: the size of a piece, of a joint, and the colour of both. The colour of
    the ground is that of the whole, as read in a photo: the pieces are lighter than that when their joints are darker."""
    if "pieces" not in q:
        return None
    size, joint_m, dark = PIECES[q["look"]]
    (l, w), j = q["pieces"].get("size_m", size), q["pieces"].get("joint_m", joint_m)
    j = min(j, min(l, w) / 2)  # the usual joint of a very small piece
    joint, share = q["pieces"].get("joint") or _mixed([fill], (dark,) * 3), 1 - (l - j) * (w - j) / l / w
    return [l, w, j, "#" + "".join(f"{min(255, max(0, round((a - share * b) / (1 - share)))):02x}" for a, b in ((int(c[i:i + 2], 16) for c in (fill, joint)) for i in (1, 3, 5))), joint]


def _mixed(L, lift=(1, 1, 1)):
    return "#" + "".join(f"{min(255, round(k * sum(int(c[i:i + 2], 16) for c in L) / len(L))):02x}" for i, k in zip((1, 3, 5), lift))


def _softened(F):
    """Which way each corner of these faces looks, for the light alone: as all that meet there and are less than `SHARP` from each other,
    the wider their corner there the more."""
    if told := quick.soft(F, SHARP):
        return told
    at, met, N = lambda p: tuple(round(v, 4) for v in p), {}, [normal(f) for f in F]
    for f, n in zip(F, N):
        for a, p, b in zip(f[-1:] + f[:-1], f, f[1:] + f[:1]):
            u, v = ([i - j for i, j in zip(q, p)] for q in (a, b))
            wide = math.acos(max(-1, min(1, sum(map(operator.mul, u, v)) / (math.hypot(*u) * math.hypot(*v) or 1))))
            met.setdefault(at(p), []).append((n, wide))
    out = []
    for f, n in zip(F, N):
        L = [[sum(m[k] * wide for m, wide in met[at(p)] if sum(map(operator.mul, m, n)) > SHARP) for k in range(3)] for p in f]
        out.append([tuple(round(v / l, 3) for v in q) if (l := math.hypot(*q)) else tuple(n) for q in L])
    return out


def painting(F, t={}):
    """The faces of a thing by what they are drawn with, each with its triangles and its edges."""
    soft, F = [k.endswith(things.SOFT) for k, *_ in F], [(k.removesuffix(things.SOFT), f, l) for k, f, l in F]
    looks = iter(_softened([f for (_, f, _), s in zip(F, soft) if s]))
    soft = [next(looks) if s else None for s in soft]  # of all the soft parts together: those that meet pass the light on too
    painted = []
    rock = any(k == "curve" and l[:5] == "stone" and .1 < abs(normal(f)[2]) < .95 for k, f, l in F)  # a boulder is of one piece: joints are for what was built, upright even when round
    cut = lambda k, l: k == "curve" and ("bark" if l[:4] == "wood" else "concrete" if rock and l[:5] == "stone" else "")
    for look, raw, even in dict.fromkeys((l, cut(k, l), not s) for (k, _, l), s in zip(F, soft)):
        L, S = zip(*[(("curve" if s else k, f), s) for (k, f, l), s in zip(F, soft) if (l, cut(k, l), not s) == (look, raw, even)])
        T, lines = _cut(L)
        P, N = [p for _, f in L for p in f], () if even else [n for s in S for n in s]
        made, fill, edge = paint(look)
        bricks = _bricks(t, fill) if made == "brick" else None
        if bricks:  # from afar, all of them together: a joint is a sixth of a wall
            _, fill, edge = paint(_mixed([_mixed(bricks[:-1])] * 5 + bricks[-1:]))
        painted.append({"look": raw or made, "fill": fill, "edge": edge, **({"bricks": bricks} if bricks else {}), **({"layers": look} if materials.read(look) else {}), **({"strokes": [t.get("panels_joint") or "#bfd9f2", t.get("panels_joint_m") or .024]} if made == "panel" and (t.get("panels_joint") or t.get("panels_joint_m")) else {}), "thin": THIN.get(made, 1), **({"sheet": True} if t.get("openings") and made not in ("frame", "timber", "slats", "pane") else {}), "triangles": [(P[a], P[b], P[c]) for a, b, c in T], **({} if even else {"soft": [(N[a], N[b], N[c]) for a, b, c in T]}), "lines": lines})
    return painted


def _coloured(F, look, colour, stuff=None):
    """The faces of a thing that are of its main material, in the colour it was given; when none is, as in a model whose parts have
    colours of their own, those that cover most of it. stuff: a material of this plan, in place of that one."""
    if not colour and not stuff:
        return F
    main = main_looks(F, look)
    put = lambda l: materials.tinted(l, colour) if materials.read(l) else f"{l.rpartition('#')[0].strip() if '#' in l else l} {colour}".strip()
    return [(k, f, put(stuff or l) if l in main else l) for k, f, l in F]


def main_looks(F, look):
    """What the faces that take the colour of a thing are drawn with."""
    F = [f for f in F if not (materials.read(f[2]) or {}).get("roof")]
    main = {l for *_, l in F if NEAREST.get(l, m["near"] if (m := materials.read(l)) else l) == look}
    if not main:
        size = {}
        for _, f, l in F:
            size[l] = size.get(l, 0) + math.hypot(*(_area([p[i:] + p[:i] for p in map(tuple, f)]) for i in range(3)))
        main = {max(size, key=size.get)} if size else main
    return main


def _lift(n):
    """How far above the ground lies what covers n others."""
    return .012 + .004 * min(n, 20) + .001 * max(0, n - 20)


def _gap(P, Q):
    """How far apart the boxes around two outlines are; less than nothing, how much they share."""
    return max(min(p[k] for p in A) - max(q[k] for q in B) for A, B in ((P, Q), (Q, P)) for k in (0, 1))


@lru_cache(maxsize=8192)  # most outlines are where they were at the last change
def _over(P, Q, line):
    """Whether an outline, or a line, covers a part of another one: sharing a side is not covering."""
    if (gap := _gap(P, Q)) > 0 or gap > -SEAM and not line:  # a straight line has no width
        return False
    deep = lambda L, Z: any(inside(Z, *p) and near([*Z, Z[0]], *p) > SEAM for p in L)
    return deep(P, Q) or crosses(P, Q, line) or not line and (deep(Q, P) or inside(Q, *core(P)[0]))


def _shored(S, frame, ponds, slabs):
    """The ground cut by its walls and shores, lowered under the water and level under the slabs, the bed of each water, its banks, the upright
    edges of each slab, and the edge of each surface. slabs: {id: (outline, plane, waters it covers)}."""
    x0, y0, W, H = frame

    def top(x, y):
        """What the ground is at a place: the water or the slab it is of, the plane it has when it is not the ground, how far below that."""
        i, (_, plane, covers) = next(((i, s) for i, s in reversed(slabs.items()) if inside(s[0], x, y)), (None, (None, None, ())))
        d, k = max(((d, k) for k, (P, d, _) in ponds.items() if d and k not in covers and inside(P, x, y)), default=(0, None), key=lambda v: v[0])
        return (k, below(k), d) if d else (i, plane, 0)
    below = lambda k: (slabs[on[0]][1] if on[0] in slabs else on[1]) if (on := S.on.get(k)) else None
    high = lambda at, p: (_high(at[1], *p[:2]) if at[1] else p[2]) - at[2]
    land = Land(S.ground, W - x0, H - y0, S.walls, (x0, y0), [w for P, *_ in (*ponds.values(), *slabs.values()) for w in zip(P, [*P[1:], P[0]])])
    # where a slab is level with the ground, it is so with the ground as it is drawn
    slabs = {i: (P, (*plane[:3], tuple((x, y, land.at(x, y) - _high(plane[:3], x, y) if level and i not in S.on else off, level) for x, y, off, level in plane[3])) if len(plane) > 3 else plane, covers) for i, (P, plane, covers) in slabs.items()}
    beds = {i: [[(x, y, (_high(below(i), x, y) if i in S.on else land.at(x, y)) - deep - d) for x, y, d in T] for T in bed(tuple(part), tuple(P), under)] for i, (P, deep, under) in ponds.items() if len(part := within(P, [(x0, y0), (W, y0), (W, H), (x0, H)])) > 2}
    banks, rims, sides, lips = [], {}, {}, {}  # the edge of the surface, where the ground has two heights
    for k in {k for P in (*(P for P, deep, _ in ponds.values() if deep), *(P for P, *_ in slabs.values())) for k in land._under(P)}:  # what is in the water goes down to its surface, and what is on a slab up to its top
        for m, T in enumerate(land.cells[k]):
            i, *_ = mine = top(*_mean(T))
            if i is None:
                continue
            low = land.cells[k][m] = tuple((*p[:2], high(mine, p)) for p in T)
            P = (slabs if i in slabs else ponds)[i][0]
            for (p, q), (u, v) in zip(zip(T, T[1:] + T[:1]), zip(low, low[1:] + low[:1])):
                x, y = _mean([p, q])
                if math.dist(p, q) > 1e-6 and near([*P, P[0]], x, y) < 1e-6:  # its bank, upright, from the very edge of the ground, or of water less deep: what stands beside the water stands on the ground
                    cx, cy = _mean(T)
                    less = top(*(past_it := (x + (x - cx) * .01, y + (y - cy) * .01)))
                    p, q = (*p[:2], high(less, p)), (*q[:2], high(less, q))
                    rims.setdefault(i, []).append((u, v))
                    if i not in slabs:
                        banks.append((i, u, v, q, p, past_it))
                    elif not less[2] and max(abs(u[2] - p[2]), abs(v[2] - q[2])) > LEVEL and (less[0] is None or u[2] + v[2] > p[2] + q[2]):  # the higher of two slabs shows its edge, and water its bank
                        sides.setdefault(i, []).append((u, v, q, p, past_it))
                    elif not less[2] and max(abs(u[2] - p[2]), abs(v[2] - q[2])) <= LEVEL:
                        lips.setdefault(i, []).append((u, v, q, p, past_it))
    return land, beds, banks, rims, sides, lips, slabs


def parts(S, zone=None):
    return [*each_part(S, zone)]


def each_part(S, zone=None):
    """What there is to draw: the ground, what lies on it, then each thing: {name, look, triangles, lines, told}. With a `zone`, what
    is in it and nothing else: little to work out, to send and to paint."""
    s = S.site
    e = s["extent"]
    known = {q["id"]: outline(q["shape"]) for q in s["elements"]}
    here = {q["id"] for q in s["elements"] if zone is None or touches([tuple(p) for p in known[q["id"]]], zone, q["does"] == "line")}
    past = [(0, 0), (e["width_m"], e["height_m"]), *(p for q in s["elements"] if q["look"] != "invisible" for p in known[q["id"]])]  # what is drawn past the edges is shown too
    span = max(past[1])  # no further from the plan than it is wide: a point put far away by mistake does not take all of it along
    (x0, W), (y0, H) = ((max(-span, min(p[k] for p in past)), min(past[1][k] + span, max(p[k] for p in past))) for k in (0, 1))
    if zone:
        (x0, W), (y0, H) = ((min(p[k] for p in zone), max(p[k] for p in zone)) for k in (0, 1))
    seen = lambda L: L if zone is None else [l for l in L if x0 <= (l[0][0] + l[1][0]) / 2 <= W and y0 <= (l[0][1] + l[1][1]) / 2 <= H]
    E, order = {q["id"]: q for q in s["elements"]}, {q["id"]: i for i, q in enumerate(s["elements"])}
    up = {t["id"] for t in S.things if t["id"] in here and "lies" not in t and S.faces(t)}
    lies = {t["id"]: t for t in S.things if "lies" in t}
    # the water that is not held above the ground: its outline, how far below its banks its surface is, how deep it is
    ponds = {q["id"]: ([tuple(p) for p in known[q["id"]]], t.get("deep_m") or 0, t.get("bed_m") or S.set["water_bed_m"]) for q in s["elements"] if q["look"] == "water" and q["does"] != "line" and q["id"] in here and (q["id"] in lies or q["does"] in ("ground", "go_around") and q["id"] not in up) for t in [S.lies.get(q["id"], {})]}  # one drawn as a ground is not among the things that stand
    slabs = {q["id"]: ([tuple(p) for p in known[q["id"]]], S.slabs[q["id"]]["plane"], [i for i in ponds if E[i]["does"] == "ground" and order[i] < order[q["id"]]]) for q in s["elements"] if S.slabs.get(q["id"], {}).get("plane") and q["id"] in here}
    cut = repr((x0, y0, W, H, zone, S.walls, ponds, *([slabs, S.on] if slabs else [])))
    had = next((l for l in _lands if l[0] is S.rests_on and l[1] == cut), None)
    if had:
        _lands.remove(had)
    else:
        had = S.rests_on, cut, _shored(S, (x0, y0, W, H), ponds, slabs), {}
    _lands.append(had)
    del _lands[:-LANDS]
    (land, beds, banks, rims, sides, lips, slabs), sheets = had[2:]
    beds = {i: [*F] for i, F in beds.items()}
    out = [{"name": "ground", "look": "paper", "fill": PAPER, "edge": CONTOUR, "triangles": _dry(land.laid(zone, 0) if zone else land.whole(), [P for P, *_ in (*ponds.values(), *slabs.values())]), "lines": land.line([*zone, zone[0]] if zone else [(x0, y0), (W, y0), (W, H), (x0, H), (x0, y0)], .01), "told": {"does": "land"}}]
    open_below = {t["id"] for t in S.things if t["id"] in up and (t["does"] == "movable" and t["under_m"] is not None or hooped(E[t["id"]], t))}  # the place of cars under their roof, a bed under hoops: the ground is seen
    flat = [{**q, "does": "ground"} if q["id"] in up else q for q in sorted(s["elements"], key=lambda q: RANK.index(q["does"])) if (q["id"] not in up or q["id"] in open_below) and q["look"] != "invisible" and q["id"] in here]
    box = lambda P: (*(min(p[k] for p in P) for k in (0, 1)), *(max(p[k] for p in P) for k in (0, 1)))
    laid, boxes, apart = [], {}, lambda A, B: A[0] > B[2] or B[0] > A[2] or A[1] > B[3] or B[1] > A[3]  # told at once for nearly all of them
    for q in flat:
        P, line = tuple(tuple(p) for p in outline(q["shape"])), q["does"] == "line"
        boxes[q["id"]] = B = box(P)
        # one level above what it covers, and no higher: the grounds side by side are level, and nothing shows between them
        laid.append((q, P, line, q["does"] == "ground" or q["id"] in lies, 1 + max((n for o, Q, other, _, n in laid if not other and not apart(B, boxes[o["id"]]) and _over(P, Q, line)), default=-1)))
    def beside_it(i, p, q, past_it):  # up to what is laid on the ground there: the bare ground would show below its edge
        B = box([p, q, past_it])
        up_to = max((_lift(n) for o, Q, line, _, n in laid if o["id"] != i and not line and not apart(B, boxes[o["id"]]) and inside(Q, *past_it) and _gap(Q, [p, q]) < SEAM), default=0)
        return ((*a[:2], a[2] + up_to) for a in (p, q))
    for i, u, v, q, p, past_it in banks:
        p, q = beside_it(i, p, q, past_it)
        beds[i] += [(u, v, q), (u, q, p)]
    used = set()
    for i, (q, P, line, lying, n) in enumerate(laid):
        (x, y, X, Y) = boxes[q["id"]]
        near_it = x - SEAM, y - SEAM, X + SEAM, Y + SEAM
        steps = q["look"] == "steps" and len(P) == 4 and not line  # each stone is of one piece
        same = [[*Q, Q[0]] for o, Q, other, there, _ in laid if o is not q and q["id"] not in slabs and lying and there and not line and not other and not steps and all(o.get(k) == q.get(k) for k in ("look", "material", "colour")) and not apart(near_it, boxes[o["id"]]) and _gap(P, Q) < SEAM]
        over = [Q for o, Q, *_ in laid[i + 1:] if (o["id"] in ponds or o["id"] in slabs) and _gap(P, Q) < 0]  # its part under water is not seen, as on the plan: the bed is
        made = repr((q, stuff := _ground(S, q), line, lying, n, same, over))
        if made not in sheets:
            (_, fill, edge), lift = paint(stuff), _lift(n)
            same = same if q["id"] in slabs else [*same, *([*Q, Q[0]] for Q, *_ in slabs.values() if _gap(P, Q) < SEAM)]  # nor along a slab, which draws its own
            bare = lambda L: [l for l in L if not any(inside(Q[:-1], x, y) or near(Q, x, y) < SEAM for x, y in [[(l[0][k] + l[1][k]) / 2 for k in (0, 1)]] for Q in same)]  # no edge between two grounds of one material
            rings = stones(P) if steps else [P]
            under = S.on.get(q["id"]) if q["id"] not in slabs and q["id"] not in ponds else None
            hung = (lambda f: tuple(p if inside(ring_ := slabs[under[0]][0], *p[:2]) and near([*ring_, ring_[0]], *p[:2]) > 1e-6 else (*p[:2], _high(slabs[under[0]][1], *p[:2]) + lift) for p in f)) if under and under[0] in slabs else lambda f: f  # what goes a hair beyond the slab it lies on does not fall over its edge
            edges = [tuple((*p[:2], p[2] + lift + .004) for p in l) for l in rims[q["id"]]] if q["id"] in rims else [b for R in rings for b in land.line(R if line else [*R, R[0]], lift + .004, not lying)]
            sheets[made] = {"name": q["name"], "look": "concrete" if steps else q["look"], "fill": fill, "edge": edge, **({"thin": CLEAR} if q["id"] in ponds else {}), **({"turn_deg": turn} if q["does"] == "ground" and (turn := round(q.get("front_deg", 90) - 90) % 180) else {}), **({"layers": stuff} if materials.read(stuff) else {"pieces": pieces} if (pieces := _pieces(q, fill)) else {}), "triangles": [] if line else _dry([hung(f) for R in rings for f in land.laid(R, lift)], over),
                            "lines": _dry(bare(seen(edges)), over), "told": {"id": q["id"], "does": q["does"], "state": "flat" if lying else "missing"}}
        out.append({**sheets[made]})
        used.add(made)
    for made in sheets.keys() - used:
        del sheets[made]
    for i, L in sides.items():  # the upright edges of a slab, from its top down to the ground beside it, or up to it
        (said, q), F, over = (S.kept_of(i), E[i]), [], next(_lift(n) for o, *_, n in laid if o["id"] == i)
        own = said.get("look")
        stuff = " ".join([own or q["look"], *([c] if (c := said.get("edge_colour") or not own and q.get("colour")) else [])]) if own or said.get("edge_colour") else _ground(S, q)
        look, fill, edge = paint(stuff)
        look = "concrete" if look in LYING else look
        for u, v, b, a, past_it in L:
            a, b = beside_it(i, a, b, past_it)
            u, v = ((*c[:2], c[2] + over) for c in (u, v))
            F += [(u, v, b), (u, b, a)]
        out.append({"name": q["name"] + " (edge)", "look": look, "fill": fill, "edge": edge, "triangles": F, "lines": [], **({"layers": stuff} if materials.read(stuff) else {}), "told": {"id": i, "does": q["does"], "state": "flat", "bed": True}})
    for i, L in lips.items():  # level with what is beside it, a slab is drawn as many layers above as it covers: closed in its own colour, or the void shows there
        q, F, over = E[i], [], next(_lift(n) for o, *_, n in laid if o["id"] == i)
        for u, v, b, a, past_it in L:
            a, b = beside_it(i, a, b, past_it)
            u, v = ((*c[:2], c[2] + over) for c in (u, v))
            if u[2] > a[2] + 1e-6 or v[2] > b[2] + 1e-6:
                F += [(u, v, b), (u, b, a)]
        if F:
            _, fill, edge = paint(_ground(S, q))
            out.append({"name": q["name"] + " (lip)", "look": "concrete", "fill": fill, "edge": edge, "triangles": F, "lines": [], "told": {"id": i, "does": q["does"], "state": "flat", "bed": True}})
    for i, F in beds.items():
        look, fill, edge = paint(f"{(said := S.lies.get(i, {})).get('bed_look', 'earth')} {said.get('bed_colour', '')}".strip())
        out.append({"name": E[i]["name"] + " (bed)", "look": look, "fill": fill, "edge": edge, "triangles": F, "lines": [], "told": {"id": i, "does": E[i]["does"], "state": "flat", "bed": True}})
    yield from out  # then each thing as it is made, for who sends it and forgets it: unfolded, those of a large plan take 100 MB
    for t in (t for t in S.things if t["id"] in up):  # nothing that nobody drew: neither stones around water nor plants in a bed
        above = lambda k: round(t[k] - t["ground_m"], 2) if t.get(k) is not None else None
        told = {"id": t["id"], "does": t["does"], "form": t["form"], "state": t["state"], **{k: v for k in ("low_m", "high_m", "under_m") if (v := above(k)) is not None}, "margin_m": round(max(t["margins_m"].values(), default=0), 2), **({"why": t["why"]} if "why" in t else {})}
        yield {"name": f"{t['name']} {t['part']}".strip(), "painted": _dressed(S, t, E[t["id"]]), "told": told}


def _linear(colour, thin=1):
    """glTF tells colours by the light they give, not as the web does."""
    return [round(v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4, 5) for v in (int(colour[k:k + 2], 16) / 255 for k in (1, 3, 5))] + [thin]


def glb(S, P=None, zone=None):
    """The whole plan as the bytes of a GLB file, in metres: x as on the plan, y up, z down the plan. `P`, its parts when they are known."""
    data, views, accessors, meshes, nodes, inks = bytearray(), [], [], [], [], []

    def material(colour, thin, name, extras):
        m = {"name": name, "doubleSided": True, "pbrMetallicRoughness": {"baseColorFactor": _linear(colour, thin), "metallicFactor": 0, "roughnessFactor": 1}, **({"alphaMode": "BLEND"} if thin < 1 else {}), **({"extras": extras} if extras else {})}
        if m not in inks:
            inks.append(m)
        return inks.index(m)

    def primitive(L, mode, colour, thin=1, look="line", extras=None, soft=None):
        known, index = {}, []
        for p in (p for one in L for p in one) if not soft else (p + n for one, N in zip(L, soft) for p, n in zip(map(tuple, one), N)):
            index.append(known.setdefault(tuple(round(p[k], 3) for k in ((0, 2, 1) if not soft else (0, 2, 1, 3, 5, 4))), len(known)))
        N, known = [p[3:] for p in known], [p[:3] for p in known]
        for values, code, kind, target in (([v for p in known for v in p], "f", "VEC3", 34962), (index, "I", "SCALAR", 34963)):
            views.append({"buffer": 0, "byteOffset": len(data), "byteLength": 4 * len(values), "target": target})
            data.extend(struct.pack(f"<{len(values)}{code}", *values))
            accessors.append({"bufferView": len(views) - 1, "componentType": 5126 if code == "f" else 5125, "count": len(known) if code == "f" else len(index), "type": kind})
        low, high = zip(*((min(v), max(v)) for v in zip(*known)))
        accessors[-2].update(min=[struct.unpack("<f", struct.pack("<f", v))[0] for v in low], max=[struct.unpack("<f", struct.pack("<f", v))[0] for v in high])
        at = {"POSITION": len(accessors) - 2}
        if soft:
            views.append({"buffer": 0, "byteOffset": len(data), "byteLength": 12 * len(N), "target": 34962})
            data.extend(struct.pack(f"<{3 * len(N)}f", *(v / math.hypot(*n) for n in N for v in n)))
            accessors.append({"bufferView": len(views) - 1, "componentType": 5126, "count": len(N), "type": "VEC3"})
            at["NORMAL"] = len(accessors) - 1
        return {"attributes": at, "indices": at["POSITION"] + 1, "mode": mode, "material": material(colour, thin, look, extras)}
    for o in P or parts(S, zone):
        P = [primitive(q[k], mode, q[c], *((q.get("thin", 1), q["look"], {**{k: q[k] for k in ("bricks", "turn_deg", "pieces", "strokes") if q.get(k)}, **({"material": materials.read(q["layers"]), "packed": materials.packed(q["layers"])} if "layers" in q else {})}, q.get("soft")) if mode == 4 else ())) for q in o.get("painted", [o]) for k, mode, c in (("triangles", 4, "fill"), ("lines", 1, "edge")) if q[k]]
        if P:
            meshes.append({"name": o["name"], "primitives": P})
            nodes.append({"name": o["name"] + (" (height unknown)" if o["told"].get("state") == "missing" else ""), "mesh": len(meshes) - 1, "extras": o["told"]})
    head = json.dumps({"asset": {"version": "2.0", "generator": "photo-to-plan"}, "scene": 0, "scenes": [{"name": S.site.get("name") or "plan", "nodes": list(range(len(nodes))), "extras": {"plans": getattr(S, "plans", [])}}], "nodes": nodes, "meshes": meshes, "materials": inks, "accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": len(data)}]}, ensure_ascii=False, separators=(",", ":")).encode()
    head += b" " * (-len(head) % 4)
    return struct.pack("<4sII", b"glTF", 2, 28 + len(head) + len(data)) + struct.pack("<I4s", len(head), b"JSON") + head + struct.pack("<I4s", len(data), b"BIN\0") + bytes(data)
