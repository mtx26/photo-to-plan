"""All photos adjusted together: one mark clicked in several of them ties them to one another.

The unknowns are where each photo was taken from, the lens of each device, and the place of each mark. What holds them:
the clicks, the marks known on the plan (an official outline, to its own precision), and what is known of the marks
(how far apart, how tall, in line). Nothing drawn before is a support unless it is said to be one.
"""
import array
import itertools
import json
import math
import multiprocessing
import operator
import os
import random
import re
import statistics
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from functools import lru_cache

from . import photos, quick
from . import site as sitefile
from .camera import Camera

POSE = ("x", "y", "height_m", "yaw_deg", "pitch_deg", "roll_deg")
KINDS = ("apart", "tall", "level", "line", "square", "camera")
AT = ("top", "side")  # a click on the top of a mark, or one that only tells left from right: its foot is hidden
MANY = 10  # photos: fewer are adjusted before other processes have started
LEFT = 1e-4  # of its weight is left to a thing left out: what it alone holds, the place of a photo, then stays where it is
HARDLY_M = .02  # a tie that moves nothing by more when it is left out: told from the slopes
SLOPES_M = .2  # farther than that the slopes foresee nothing good to start from
CLOSE = 2  # margins: past this a gap counts for its size, no longer for its square
TWO_WAYS = 1.73  # from how far off a place is on average, both ways together, to what it stays under 19 times out of 20
FAR = 60  # metres: a mark first seen farther than this is not placed from one photo


def _order(sizes, pairs):
    """The order in which to leave the unknowns that fills their table the least: each time, those tied to the fewest others.
    `sizes` says how many numbers each holds, `pairs` which are tied. Each comes with those it is still tied to when it leaves."""
    keys, number = list(sizes), {k: i for i, k in enumerate(sizes)}
    ties = [0] * len(keys)  # those tied to each, one bit for each: many are joined at once
    for a, b in pairs:
        if a != b:
            ties[number[a]] |= 1 << number[b]
            ties[number[b]] |= 1 << number[a]
    alike = {n: sum(1 << i for i, k in enumerate(keys) if sizes[k] == n) for n in set(sizes.values())}
    weigh = lambda t: sum(n * (t & those).bit_count() for n, those in alike.items())
    out, weight = [], dict(enumerate(map(weigh, ties)))
    while weight:
        i = min(weight, key=weight.__getitem__)
        del weight[i]
        near = [j for j in weight if ties[i] >> j & 1]
        out.append((keys[i], {keys[j] for j in near}))
        for j in near:
            ties[j] = (ties[j] | ties[i]) & ~(1 << i | 1 << j)
            weight[j] = weigh(ties[j])
    return out


def _steps(order, sizes):
    """The rows of the table that leave together, four at most, as (first, last + 1, the columns filled after them): rows one
    after the other that are filled at the same places. All unknowns come by two at least (`sizes` is even)."""
    first, out, at = {}, [], 0
    for k, _ in order:
        first[k] = at
        at += sizes[k]
    for k, near in order:
        end = first[k] + sizes[k]
        far = sorted(i for j in near for i in range(first[j], first[j] + sizes[j]))
        for i in range(first[k], end, 2):
            J = [*range(i + 2, end), *far]
            if out and out[-1][1] - out[-1][0] == 2 and out[-1][2] == [i, i + 1, *J]:
                out[-1] = (i - 2, i + 2, J)
            else:
                out.append((i, i + 2, J))
    return out


def _factor(rows, steps=None):
    """A symmetric table, as L D Lt; only what is right of its diagonal is read, and it is used up. `steps`: where it is
    filled (`_steps`), else everywhere. Rows that leave together go through the cells below once, not once each."""
    out, n = [], len(rows)
    for i, end, J in steps or [(i, min(i + 4, n), range(i + 4, n)) for i in range(0, n, 4)]:
        four = rows[i:end]
        V, L = [[row[j] for j in J] for row in four], []
        for p, row in enumerate(four):
            d = row[i + p]
            if d <= 0:
                raise ValueError("these clicks do not hold the photos")
            near = [row[k] / d for k in range(i + p + 1, end)]
            for q, f in enumerate(near, p + 1):
                for k in range(i + q, end):
                    four[q][k] -= f * row[k]
                V[q] = [a - f * b for a, b in zip(V[q], V[p])]
            L.append([v / d for v in V[p]])
            out.append((d, [*range(i + p + 1, end), *J], near + L[p]))
        none = [[0.0] * len(J)] * (4 - len(four))
        cells = list(zip(J, *V, *none))
        for q, (j, e, f, g, h) in enumerate(zip(J, *L, *none)):
            below = rows[j]
            for k, a, b, c, d in cells[q:]:
                below[k] -= e * a + f * b + g * c + h * d
    return out


def _solve(factor, b):
    y = list(b)
    for i, (_, J, L) in enumerate(factor):
        if t := y[i]:
            for j, f in zip(J, L):
                y[j] -= f * t
    y = [v / d for v, (d, *_) in zip(y, factor)]
    for i in range(len(y) - 1, -1, -1):
        _, J, L = factor[i]
        y[i] -= sum([f * y[j] for j, f in zip(J, L)])
    return y


def _inverse(factor):
    """The whole inverse, from its last row up: each row comes from those below it."""
    n = len(factor)
    Z = [[0.0] * n for _ in factor]
    for i in range(n - 1, -1, -1):
        d, J, L = factor[i]
        right = [0.0] * (n - i - 1)
        for k, f in zip(J, L):
            right = [v - f * z for v, z in zip(right, Z[k][i + 1:])]
        Z[i][i] = 1 / d - sum([f * right[k - i - 1] for k, f in zip(J, L)])
        Z[i][i + 1:] = right
        for j, v in enumerate(right, i + 1):
            Z[j][i] = v
    return Z


def _over(c):
    return c.get("view") == "above"


def _wide(c):  # its scale is told by how wide it is, in metres: a number of the size of the others
    return [c["x"], c["y"], c["metres_px"] * max(c["image"]), c["turn_deg"]]


def _narrow(c, x):
    return {"x": x[0], "y": x[1], "metres_px": x[2] / max(c["image"]), "turn_deg": x[3]}


def _worth(c, s):
    """How many pixels a click is good to: from above, what the image shows is coarser than its pixels."""
    return s["above_click_m"] / c["metres_px"] if _over(c) else s["photo_click_share"] * max(c["image"])


class Net:
    """One adjustment. `pics` are photos with a first place, `at` the first place of each mark: [x, y, height, top].
    Past `wrong` margins a click is taken for a mistake: the farther it is, the less it pulls. Not before all have a place."""

    def __init__(self, pics, marks, ties, at, s, wrong=math.inf):
        self.pics, self.s, self.ties, self.wrong = pics, s, ties, wrong
        self.marks = {m["id"]: m for m in marks if m["id"] in at}
        self.x, self.where = [], {}
        for c in pics:
            self._new(("photo", c["id"]), _wide(c) if _over(c) else [c[k] for k in POSE])
        for c in pics:
            if not _over(c) and (k := self.lens(c)) not in self.where:
                self._new(k, [c["focal_px"] / max(c["image"]), c.get("distortion", 0) * self._long(c)])
        for c in pics:
            if c.get("cropped") and not _over(c):  # where the middle of the lens falls in what is left of the image
                self._new(("centre", c["id"]), [v / max(c["image"]) for v in c.get("centre") or (c["image"][0] / 2, c["image"][1] / 2)])
        for m in self.marks.values():
            if m.get("outline") and m.get("ground") and ("outline", m["outline"]) not in self.where:
                self._new(("outline", m["outline"]), [0, 0])
        for k in self.marks:
            self._new(("mark", k), at[k])
        self.held, self.rough = {k: list(at[k]) for k in self.marks}, {}
        self.alike = {k: math.sqrt(sum(b in self.marks and "height_m" not in self.marks[b] for b in t["marks"]) or 1) for t in ties if t["kind"] == "level" for k in t["marks"]}
        seen = {}
        for c in pics:
            for k in {p["mark"] for p in c.get("marks", [])}:
                seen.setdefault(k, []).append(c)
        self.shown = set(seen)
        # where the ground slopes, a mark only one photo shows stands about as high as the feet of who took it, not at the plan's zero
        self.foot = {k: self.where["photo", c["id"]] + 2 for k, (c, *more) in seen.items() if not more and not _over(c) and not c.get("high") and "height_m" not in c.get("known", {})} if not s.get("heights") and s["ground_level_m"] > s["photo_height_margin_m"] else {}
        keys = list(self.where)
        size = {k: e - self.where[k] for k, e in zip(keys, [*list(self.where.values())[1:], len(self.x)])}
        order = _order(size, self._tied())
        self.steps = _steps(order, size)
        self.flat = array.array("i", [v for i, end, J in self.steps for v in (i, end, len(J), *J)])  # the same as C reads them
        order = [i for k, _ in order for i in range(self.where[k], self.where[k] + size[k])]
        self.rank = array.array("i", sorted(range(len(order)), key=order.__getitem__))  # the row of each unknown in the table

    def _new(self, key, values):
        self.where[key] = len(self.x)
        self.x += values

    def _tied(self):
        """Which unknowns hang on one another: a photo with its lens and the marks clicked in it, a mark with its outline, the marks of a tie."""
        groups = [[*(("mark", k) for k in t["marks"]), ("photo", t.get("photo"))] for t in self.ties]
        groups += [[("mark", k), ("outline", m.get("outline"))] for k, m in self.marks.items()]
        for c in self.pics:
            own = [("photo", c["id"]), self.lens(c), ("centre", c["id"])]
            groups += [own] + [[*own, ("mark", p["mark"])] for p in c.get("marks", [])]
        return {(a, b) for g in groups for a in g for b in g if a in self.where and b in self.where}

    def _table(self, rows, cut):
        """The normal equations of these rows, in the order of `self.rank`: the table right of its diagonal, and its right side."""
        A, g = [[0.0] * len(self.x) for _ in self.x], [0.0] * len(self.x)
        for e, d, who in rows:
            w = self.weight(e, who, cut)
            cells = sorted([(self.rank[i], a) for i, a in d.items()])
            for n, (i, a) in enumerate(cells):
                row, a = A[i], w * a
                g[i] -= a * e
                for j, b in cells[n:]:
                    row[j] += a * b
        return A, g

    @staticmethod
    def lens(c):
        return "lens", c.get("device") or "photo " + c["id"]

    @staticmethod
    def _long(c):  # the bend is told in half widths: one phone held upright or level has one lens
        return (max(c["image"]) / c["image"][0]) ** 2

    def cam(self, c, x, i, l):
        o = self.where.get(("centre", c["id"]))
        return Camera({**c, **({"centre": [v * max(c["image"]) for v in x[o:o + 2]]} if o is not None else {}), **dict(zip(POSE, x[i:i + 6])), "focal_px": x[l] * max(c["image"]), "distortion": x[l + 1] / self._long(c)})

    def _eye(self, c, x):
        """A photo as it stands, and the unknowns it has: where each is, and the change that tells its slope."""
        i = self.where["photo", c["id"]]
        if _over(c):
            return (lambda: photos.Above({**c, **_narrow(c, x[i:i + 4])})), [*range(i, i + 4)], (1e-4, 1e-4, 1e-3, 1e-3)
        l = self.where[self.lens(c)]
        o = self.where.get(("centre", c["id"]))
        more, steps = ([], ()) if o is None else ([o, o + 1], (1e-5, 1e-5))
        return (lambda: self.cam(c, x, i, l)), [*range(i, i + 6), l, l + 1, *more], (1e-4, 1e-4, 1e-4, 1e-3, 1e-3, 1e-3, 1e-5, 1e-5, *steps)

    def clicks(self, x, slopes=True):
        """A row for each number read in a photo: how many margins it is off, and by which unknowns."""
        rows = []
        for c in self.pics:
            (made, cols, step), share = self._eye(c, x), _worth(c, self.s)
            eyes = [made()]
            if slopes and (_over(c) or c.get("lines") or c.get("uprights") or any(p.get("at") == "side" for p in c.get("marks", []))):
                for k, h in zip(cols, step):
                    y = x[k]
                    x[k] += h
                    eyes.append(made())
                    x[k] = y
            px = share
            for how, seen in (("lines", photos._straight), ("uprights", lambda e, L: photos._upright(e, L, math.asin(-e.fwd[2])))):
                for L in [] if _over(c) else c.get(how, []):
                    seen_by = [seen(e, L) for e in eyes]
                    for n, v in enumerate(seen_by[0]):
                        rows.append((v / px, {k: (q[n] - v) / h / px for k, q, h in zip(cols, seen_by[1:], step) if q[n] != v}, None))
            for p in c.get("marks", []):
                if ("mark", p["mark"]) not in self.where or _over(c) and p.get("at"):
                    continue
                j, how, px = self.where["mark", p["mark"]], p.get("at"), p.get("px", share)
                z = j + 3 if how == "top" else j + 2
                P = (x[j], x[j + 1], x[z])
                # left from right only: compared as high as it was clicked
                see = (lambda e, P: e.upright(*p["image"], P[0], P[1])) if how == "side" else (lambda e, P: e.project(*P))
                uv = see(eyes[0], P)
                if uv is None:  # behind the photo: nothing to go by, but it must cost
                    rows += [(50.0, {}, (c["id"], p["mark"], how))]
                    continue
                if slopes and how != "side" and not _over(c):  # the camera tells it at once, without a step for each unknown
                    J, wide = eyes[0].slopes(*P), max(c["image"])
                    J[7] = [v / self._long(c) for v in J[7]]
                    J[6] = [v * wide for v in J[6]]
                    J += [(wide, 0), (0, wide)][:len(cols) - 8]
                    J = [*zip(cols, J), *((k, (-u, -v)) for k, (u, v) in zip((j, j + 1, z), J))]
                    rows += [((uv[a] - p["image"][a]) / px, {k: d[a] / px for k, d in J}, (c["id"], p["mark"], how)) for a in (0, 1)]
                    continue
                to = [(k, see(e, P), h) for k, e, h in zip(cols, eyes[1:], step)]
                if slopes:
                    to += [(k, see(eyes[0], [v + 1e-4 * (n == q) for q, v in enumerate(P)]), 1e-4) for n, k in enumerate((j, j + 1, z)) if n < 2 or how != "side"]
                for a in (0,) if how == "side" else (0, 1):
                    rows.append(((uv[a] - p["image"][a]) / px, {k: (q[a] - uv[a]) / h / px for k, q, h in to if q}, (c["id"], p["mark"], how)))
        return rows

    def known(self, x):
        """A row for each thing known beside the clicks."""
        rows, s = [], self.s
        for c in self.pics:
            if _over(c):  # a survey says where its image is, to its margin; else hardly more than nothing holds it but its marks
                i, first = self.where["photo", c["id"]], _wide(c)
                for n, (k, f) in enumerate(zip(photos.ABOVE, (1, 1, 1 / max(c["image"]), 1))):
                    v, m = c.get("known", {}).get(k, (first[n] * f, (30, 30, first[2] * f, 90)[n]))
                    e = x[i + n] * f - v
                    rows.append(((e + 180) % 360 - 180 if k == "turn_deg" else e, f, i + n, m))
                continue
            i, l, own = self.where["photo", c["id"]], self.where[self.lens(c)], c.get("known", {})
            side = max(c["image"])
            for k, (v, margin) in own.items():
                j, f = (l, side) if k == "focal_px" else (l + 1, 1 / self._long(c)) if k == "distortion" else (i + POSE.index(k), 1)
                e = x[j] * f - v
                rows.append(((e + 180) % 360 - 180 if k == "yaw_deg" else e, f, j, margin))
            if "height_m" not in own:  # an upstairs window is far from it, and then this no longer holds
                ground, level = (height_at(s["heights"], x[i], x[i + 1]), 0) if s.get("heights") else (0, s["ground_level_m"])
                rows.append((x[i + 2] - ground - s["photo_height_m"], 1, i + 2, self._uneven(math.hypot(level, s["photo_high_m" if c.get("high") else "photo_height_margin_m"]), x[i], x[i + 1])))
            if "roll_deg" not in own:
                rows.append((x[i + 5], 1, i + 5, 5))
            if (o := self.where.get(("centre", c["id"]))) is not None:
                rows += [(x[o + n] - v / 2 / side, 1, o + n, s["crop_share"]) for n, v in enumerate(c["image"])]
            if "focal_px" not in own:
                rows.append((x[l] - s["photo_focal_share"], 1, l, .2 * s["photo_focal_share"]))
            if "distortion" not in own:
                rows.append((x[l + 1], 1, l + 1, .001 if c.get("lens") else .05))
        rows = [(e / m, {j: f / m}, None) for e, f, j, m in rows]
        for k, m in self.marks.items():
            j, g, sure = self.where["mark", k], m.get("ground"), m.get("sure_m", s["plan_error_m"])
            o = self.where.get(("outline", m.get("outline")))
            for a in (0, 1):
                if g and o is not None:  # an outline is right in shape, and may be shifted as a whole
                    w = s["outline_shape_m"]
                    rows.append(((x[j + a] - x[o + a] - g[a]) / w, {j + a: 1 / w, o + a: -1 / w}, ("mark", k, None)))
                elif g:
                    rows.append(((x[j + a] - g[a]) / sure, {j + a: 1 / sure}, ("mark", k, None)))
                rows.append(((x[j + a] - self.held[k][a]) / 30, {j + a: 1 / 30}, None))
            # one that no photo shows stands as high as those it is said to be level with: nothing else is supposed of it
            high, lie = m.get("height_m", None if m.get("raised") or k in self.alike and k not in self.shown else 0), (0, 0)
            if high == 0 and "height_m" not in m and s.get("heights"):  # and how the ground lies there: moved, a mark is higher or lower
                high, *there = (height_at(s["heights"], x[j] + a, x[j + 1] + b) for a, b in ((0, 0), (.1, 0), (0, .1)))
                lie = [(v - high) / .1 for v in there]
            w = 3 if high is None else s["mark_height_margin_m" if "height_m" in m or s.get("heights") else "ground_level_m"]
            if "height_m" not in m and not (s.get("heights") and high is not None):
                w *= self.alike.get(k, 1)  # as high as others: one height is supposed, not one for each
            foot = {}
            if high == 0 and "height_m" not in m and k in self.foot:
                high, foot = x[self.foot[k]] - s["photo_height_m"], {self.foot[k]: -1 / w}
            if "height_m" not in m and high is not None:
                w = self._uneven(w, x[j], x[j + 1])
            rows.append(((x[j + 2] - (self.held[k][2] if high is None else high)) / w, {j + 2: 1 / w, **foot, **{j + a: -v / w for a, v in enumerate(lie) if v}}, None))
            rows.append(((x[j + 3] - self.held[k][3]) / 3, {j + 3: 1 / 3}, None))
        for (kind, k), o in self.where.items():
            if kind == "outline":
                sure = max(m.get("sure_m", s["plan_error_m"]) for m in self.marks.values() if m.get("outline") == k)
                rows += [(x[o + a] / sure, {o + a: 1 / sure}, None) for a in (0, 1)]
        for n, t in enumerate(self.ties):
            rows += [(e, d, ("tie", n, None)) for e, d in self.tie(t, x)]
        return rows

    def _uneven(self, w, x, y):
        """The margin `w` of a height read in the survey, wider where the ground is not even: near a step or a wall, a survey
        tells neither the top nor the foot."""
        g = self.s.get("heights")
        if not g:
            return w
        k = tuple(math.floor(v) for v in _cell(g, x, y))
        if k not in self.rough:
            self.rough[k] = uneven(g, *k)
        return math.hypot(w, self.rough[k])

    def tie(self, t, x):
        row = [self.where.get(("mark", k)) for k in t["marks"]]
        if t["kind"] == "camera":  # clicked in other photos, it stands where this one was taken from
            j, i, w = row[0], self.where.get(("photo", t["photo"])), t.get("sure_m", self.s["tie_error_m"])
            return [] if None in (i, j) else [((x[j + a] - x[i + b]) / w, {j + a: 1 / w, i + b: -1 / w}) for a, b in ((0, 0), (1, 1), (3, 2))]
        J = [j for j in row if j is not None]  # those without a place yet do not undo what is known of the others
        if len(J) < (2 if t["kind"] == "apart" else 3 if t["kind"] in ("line", "square") else 1):
            return []
        w = t.get("sure_m", self.s["tie_error_m"])
        if t["kind"] == "square":  # how far the third is from the right angle at the second
            a, b, c = J
            ux, uy, vx, vy = x[a] - x[b], x[a + 1] - x[b + 1], x[c] - x[b], x[c + 1] - x[b + 1]
            d = math.hypot(ux, uy) or 1e-9
            ux, uy = ux / d, uy / d
            e = ux * vx + uy * vy
            gx, gy = (vx - e * ux) / d, (vy - e * uy) / d
            return [(e / w, {a: gx / w, a + 1: gy / w, c: ux / w, c + 1: uy / w, b: -(gx + ux) / w, b + 1: -(gy + uy) / w})]
        if t["kind"] == "apart":
            a, b = J
            dx, dy = x[a] - x[b], x[a + 1] - x[b + 1]
            d = math.hypot(dx, dy) or 1e-9
            dx, dy = dx / d / w, dy / d / w
            return [((d - t["metres"]) / w, {a: dx, a + 1: dy, b: -dx, b + 1: -dy})]
        if t["kind"] == "level":  # as high as each other, nobody knows how high
            return [((x[j + 2] - x[i + 2]) / w, {j + 2: 1 / w, i + 2: -1 / w}) for i, j in zip(J, J[1:])]
        if t["kind"] == "tall":  # from the foot to the top; of no known size: all as tall
            tall = [x[j + 3] - x[j + 2] for j in J]
            if "metres" in t:
                return [((h - t["metres"]) / w, {j + 3: 1 / w, j + 2: -1 / w}) for j, h in zip(J, tall)]
            return [((h - g) / w, {j + 3: 1 / w, j + 2: -1 / w, i + 3: -1 / w, i + 2: 1 / w}) for (i, g), (j, h) in zip(zip(J, tall), list(zip(J, tall))[1:])]
        if t.get("even"):  # each in the middle of its two neighbours
            return [((x[a + k] + x[c + k] - 2 * x[b + k]) / 2 / w, {a + k: .5 / w, c + k: .5 / w, b + k: -1 / w}) for a, b, c in zip(row, row[1:], row[2:]) if None not in (a, b, c) for k in (0, 1)]
        a, b = J[0], J[-1]
        dx, dy = x[b] - x[a], x[b + 1] - x[a + 1]
        d = math.hypot(dx, dy) or 1e-9
        nx, ny = -dy / d / w, dx / d / w
        rows = []
        for j in J[1:-1]:
            f = ((x[j] - x[a]) * dx + (x[j + 1] - x[a + 1]) * dy) / d / d
            rows.append(((x[j] - x[a]) * nx + (x[j + 1] - x[a + 1]) * ny, {j: nx, j + 1: ny, a: (f - 1) * nx, a + 1: (f - 1) * ny, b: -f * nx, b + 1: -f * ny}))
        return [(e, d) for e, d in rows]

    def weight(self, e, who=("click",), cut=CLOSE):
        """How much of its pull a gap of `e` margins keeps: only a click or a size told can be a mistake."""
        e = abs(e)
        return 1 if e < cut else cut / e * (1 if e < self.wrong or not who or who[0] == "mark" else self.wrong / e)

    def loss(self, e, who=("click",), cut=CLOSE):
        """What that gap costs: `weight` is its slope."""
        e = abs(e)
        if e < cut:
            return e * e
        far = e if e < self.wrong or not who or who[0] == "mark" else self.wrong * (1 + math.log(e / self.wrong))
        return 2 * cut * far - cut * cut

    def _told(self):
        """The photos as adjust.c reads them (`photos` there), None without it: whole numbers, then the others."""
        if not quick.LIB:
            return None
        ints, nums = array.array("i"), array.array("d")
        for c in self.pics:
            over, (W, H), share = _over(c), c["image"], _worth(c, self.s)
            L = [] if over else [(up, l) for up, how in enumerate(("lines", "uprights")) for l in c.get(how, [])]
            M = [p for p in c.get("marks", []) if ("mark", p["mark"]) in self.where and not (over and p.get("at"))]
            lens = (self.where[self.lens(c)], self.where.get(("centre", c["id"]), -1)) if not over else (0, -1)
            ints.extend((over, {"cylinder": 1, "fisheye": 2}.get(c.get("lens"), 0), self.where["photo", c["id"]], *lens, len(L), len(M)))
            ints.extend(v for up, l in L for v in (up, len(l)))
            ints.extend(v for p in M for v in (self.where["mark", p["mark"]], (None, *AT).index(p.get("at"))))
            nums.extend((W, H, *(c.get("centre") or (W / 2, H / 2)), self._long(c), share))
            nums.extend(v for _, l in L for q in l for v in q)
            nums.extend(v for p in M for v in (*p["image"], p.get("px", share)))
        return ints, nums

    def _normal(self, x, cut, told):
        """The normal equations of all that is known: from adjust.c, in one piece, or as `_table` gives them."""
        known = self.known(x)
        return told and quick.table(x, told, known, cut, self.wrong, self.rank) or self._table(self.clicks(x) + known, cut)

    def _step(self, A, g, damp):
        """Where these equations say to go, `damp` holding back."""
        if isinstance(A, array.array):
            if step := quick.step(A, g, damp, self.flat):
                return step
            A = quick.Rows(A)
        B = [row[:] for row in A]
        for i, row in enumerate(B):  # what nothing tells yet stays where it is
            row[i] = row[i] * (1 + damp) + 1e-9
        return _solve(_factor(B, self.steps), g)

    def cost(self, x, cut, told=None):
        known = self.known(x)
        if (told := told or self._told()) and (c := quick.cost(x, told, known, cut, self.wrong)) is not None:
            return c
        return sum(self.loss(e, who, cut) for e, _, who in self.clicks(x, False) + known)

    def gaps_with(self, other):
        """All gaps but those of the marks `other` has no place for: with fewer marks placed, gaps are smaller for nothing."""
        return sum(e * e if abs(e) < 2 else 4 * abs(e) - 4 for e, _, who in self.clicks(self.x, False) + self.known(self.x) if not who or who[0] == "tie" or who[1] in other.marks)

    def run(self, cut=CLOSE, rounds=40):
        """Least squares by slopes (Levenberg-Marquardt). Past `cut` margins a gap counts for its size, no longer for
        its square: a wrong click, or a wrong support, does not carry the rest."""
        x, damp, told = self.x, 1e-3, self._told()
        low = self.cost(x, cut, told)
        for _ in range(rounds):
            A, g = self._normal(x, cut, told)
            for _ in range(10):
                try:
                    step = self._step(A, g, damp)
                    y = [v + step[i] for v, i in zip(x, self.rank)]
                    c, held = self.cost(y, cut, told), True
                    if c < low:
                        break
                except ValueError:  # too bold a step for the figures: a shorter one
                    held = False
                damp *= 6
            else:
                if not held:
                    raise ValueError("these clicks do not hold the photos")
                break
            done, x, low, damp = low - c < 1e-4 * low, y, c, max(damp / 6, 1e-9)
            if done:
                break
        self.x, self.low = x, low
        return self

    def strayed(self):
        """What the plan says for certain and the clicks have moved well beyond its margin: {(kind, id): (metres, margin)}."""
        far, s = {}, self.s
        for k, m in self.marks.items():
            if g := m.get("ground"):
                what, o = _held(m), self.where.get(("outline", m.get("outline")))
                j = self.where["mark", k]
                shift = self.x[o:o + 2] if o is not None else (0, 0)  # of the whole outline; and it may have lost its shape
                d, sure = max(math.hypot(*shift), math.dist(self.x[j:j + 2], [v + w for v, w in zip(g, shift)])), m.get("sure_m", s["plan_error_m"])
                far[what] = max(far.get(what, (0, 0)), (d, sure))
        return {k: v for k, v in far.items() if v[0] > s["base_moved_times"] * v[1]}

    def contradicted(self):
        """The ties that all the rest does not follow: what was told of them is probably a mistake."""
        out = []
        for n, t in enumerate(self.ties):
            off = [abs(e) for e, d in self.tie(t, self.x)]
            if off and max(off) > self.wrong:
                far = {"off_m": round(max(off) * t.get("sure_m", self.s["tie_error_m"]), 2)}
                if t["kind"] == "apart":
                    a, b = (self.where["mark", k] for k in t["marks"])
                    far["found_m"] = round(math.dist(self.x[a:a + 2], self.x[b:b + 2]), 2)
                out.append({**{k: t[k] for k in ("kind", "marks", "metres", "photo") if k in t}, **far})
        return sorted(out, key=lambda t: -t["off_m"])

    def pictures(self):
        out = []
        for c in self.pics:
            i = self.where["photo", c["id"]]
            if _over(c):
                out.append({**c, **_narrow(c, self.x[i:i + 4])})
                continue
            e = self.cam(c, self.x, i, self.where[self.lens(c)])
            out.append({**c, **dict(zip(POSE, self.x[i:i + 6])), "yaw_deg": self.x[i + 3] % 360, "focal_px": e.focal, "distortion": e.bend, **({"centre": [round(e.cu, 1), round(e.cv, 1)]} if ("centre", c["id"]) in self.where else {})})
        return out

    def places(self):
        return {k: self.x[(j := self.where["mark", k]):j + 4] for k in self.marks}

    def spread(self):
        """What the clicks and the supports promise: how each unknown may be off with each other (their covariance)."""
        A, _g = self._normal(self.x, CLOSE, self._told())
        if isinstance(A, array.array):
            if C := quick.spread(A[:], self.flat, self.rank):
                return C
            A = quick.Rows(A)
        Z = _inverse(_factor(A, self.steps))
        return [[row[j] for j in self.rank] for row in (Z[i] for i in self.rank)]

    def _strain(self):
        """How many times larger the gaps are than the clicks are said to be good to, and so the margins: a plan that does not
        agree with itself is not sure of anything."""
        gaps = [self.loss(e, who) for e, _, who in self.clicks(self.x, False) + self.known(self.x)]
        return math.sqrt(max(1, sum(gaps) / max(1, len(gaps) - len(self.x))))

    def margins(self, C):
        """For each mark, in metres, the plan and its place in the world together: too hopeful, see `adjust`."""
        wide = self._strain()
        return {k: wide * math.sqrt(max(C[j][j], C[j + 1][j + 1])) for k in self.marks for j in [self.where["mark", k]]}

    def within(self, C):
        """The two parts of a margin, for each mark: how far it may be off within the plan, and how far the whole plan may be
        shifted or turned there. No photo tells the second: an outline that is a little off takes everything with it. Two outlines
        of one file are off together, and so may be two files made from one another: many are worth no more than the best."""
        wide, at, worth = self._strain(), self.places(), {k: 1 / (C[j][j] + C[j + 1][j + 1]) for k in self.marks for j in [self.where["mark", k]]}
        W = sum(worth.values())
        mx, my = (sum(w * at[k][a] for k, w in worth.items()) / W for a in (0, 1))
        far = sum(w * math.dist(at[k][:2], (mx, my)) ** 2 for k, w in worth.items()) or 1
        fit, out = [{}, {}, {}], {}  # what the shift and the turn of the plan are made of
        for k, w in worth.items():
            j = self.where["mark", k]
            fit[0][j] = fit[1][j + 1] = w / W
            fit[2][j], fit[2][j + 1] = w * (my - at[k][1]) / far, w * (at[k][0] - mx) / far
        tied = [[sum(v * C[j][i] for j, v in f.items()) for i in range(len(C))] for f in fit]
        whole = [[sum(v * t[j] for j, v in f.items()) for f in fit] for t in tied]
        best = min([m.get("sure_m", self.s["plan_error_m"]) for m in self.marks.values() if m.get("ground")] + [c["known"]["x"][1] for c in self.pics if _over(c) and "x" in c.get("known", {})], default=0)
        for k in self.marks:
            j, own, all_ = self.where["mark", k], 0, 0
            for i, g in (j, (1, 0, my - at[k][1])), (j + 1, (0, 1, at[k][0] - mx)):
                moves = sum(a * b * v for a, row in zip(g, whole) for b, v in zip(g, row))
                own, all_ = own + C[i][i] - 2 * sum(a * t[i] for a, t in zip(g, tied)) + moves, all_ + moves
            out[k] = wide * TWO_WAYS * math.sqrt(max(0, own)), max(wide * TWO_WAYS * math.sqrt(max(0, all_)), TWO_WAYS * best)
        return out

    def _seat(self, k, L, now):
        """The place from which the clicks `L` of a mark are best explained, the photos where they are: (cost, place)."""
        m, tall = self.marks[k], now[3] - now[2]
        if m.get("ground"):
            return sum(self._gap(*c, now) for c in L), now
        tries = [now]
        for n, (eye, p, _) in enumerate(L):
            if not p.get("at") and not m.get("raised") and (g := stands(eye, p["image"], m, self.s)):
                tries.append([*g, g[2] + tall])
            for e, q, _ in L[:n]:
                flat = "side" in (p.get("at"), q.get("at"))
                if e is eye or not all(isinstance(o, Camera) for o in (e, eye)) or not flat and p.get("at") != q.get("at"):
                    continue
                if c := _crossed([(eye, p["image"]), (e, q["image"])], flat):
                    foot, top = (sorted(_rise(o, r["image"], c) for o, r, _ in L if isinstance(o, Camera) and r.get("at") == how) for how in (None, "top"))
                    h = foot[len(foot) // 2] if foot else top[len(top) // 2] - tall if top else m.get("height_m", height_at(self.s.get("heights"), *c[:2]))
                    tries.append([*c[:2], h, top[len(top) // 2] if top else h + tall])
        low, best = math.inf, now
        for q in tries:
            total = 0
            for c in L:
                if (total := total + self._gap(*c, q)) >= low:
                    break  # already worse than another
            else:
                low, best = total, q
        return low, best

    def _gap(self, eye, p, px, q):
        """What a click costs when its mark is at `q`."""
        how = p.get("at")
        uv = eye.upright(*p["image"], *q[:2]) if how == "side" else eye.project(*q[:2], q[3 if how == "top" else 2])
        return self.loss(50) if uv is None else sum(self.loss((a - b) / px) for a, b in [*zip(uv, p["image"])][:1 if how == "side" else 2])

    def mend(self):
        """Sets right what no slope leads out of, the photos where they are: a mark that one of its clicks sent elsewhere goes
        where the others see it, and two marks of a photo that each explain the click of the other were taken for one another.
        Returns whether marks were moved, and the names to exchange: {(photo, mark, at): mark}."""
        at, own, shown, pulled = self.places(), {}, {}, {}
        for k, m in self.marks.items():
            if g := m.get("ground"):  # what is known is where it is said to be, however the clicks have pulled it
                o = self.where.get(("outline", m.get("outline")))
                there = [v + (0 if o is None else self.x[o + a]) for a, v in enumerate(g)]
                if (d := math.dist(there, at[k][:2]) / (m.get("sure_m", self.s["plan_error_m"]) if o is None else self.s["outline_shape_m"])) > self.wrong:
                    pulled[k] = list(at[k]), self.loss(d, ("mark",))
                at[k][:2] = there
        for c in self.pictures():
            eye, share = photos.eye(c), _worth(c, self.s)
            for p in c["marks"]:
                if p["mark"] in at and not (_over(c) and p.get("at")):
                    own.setdefault(p["mark"], []).append(q := (eye, p, p.get("px", share)))
                    shown.setdefault((c["id"], p.get("at")), []).append((p["mark"], q))
        off = 2 * self.loss(self.wrong)  # what a click costs from which it is taken for a mistake
        cost, moved = {k: sum(self._gap(*c, at[k]) for c in L) for k, L in own.items()}, False

        def go(k, q):
            j = self.where["mark", k]
            self.x[j:j + 4] = at[k] = self.held[k] = list(q)
        for k, (q, far) in pulled.items():  # one wrong click may hold it well away: no slope leads back
            if k in own and cost[k] < sum(self._gap(*c, q) for c in own[k]) + far:
                go(k, at[k])
                moved = True
        for k in [k for k in own if cost[k] > off]:
            c, q = self._seat(k, own[k], at[k])
            if c < .7 * cost[k] and math.dist(q[:2], at[k][:2]) > .01:
                cost[k], moved = c, True
                go(k, q)
        bad, tries = {k for k in own if cost[k] > off}, []
        for (photo, how), L in shown.items():
            for a, p in L:
                for b, q in L:
                    # a mark that nothing contradicts is tried only where the other is expected
                    # and nothing is tried for two marks that cost less than an exchange must save
                    if a == b or a not in bad or b in bad and b < a or cost[a] + cost[b] <= 2 * off or b not in bad and self._gap(*q, at[a]) > off:
                        continue
                    seat = lambda k, mine, other: self._seat(k, [*(c for c in own[k] if c is not mine), other], at[k])
                    A = seat(a, p, q)
                    if cost[a] + cost[b] - A[0] <= 2 * off or self._gap(*q, A[1]) >= off:
                        continue
                    B = seat(b, q, p)
                    if (gain := cost[a] + cost[b] - A[0] - B[0]) > 2 * off and self._gap(*p, B[1]) < off:
                        tries.append((gain, photo, how, (a, A[1]), (b, B[1])))
        names, used = {}, set()
        for _, photo, how, (a, qa), (b, qb) in sorted(tries, key=lambda t: -t[0]):  # one exchange for each mark at a time
            if used.isdisjoint((a, b)):
                used |= {a, b}
                names.update({(photo, a, how): b, (photo, b, how): a})
                go(a, qa)
                go(b, qb)
        return moved, names

    def disputed(self, names):
        """The marks that one photo shows here and the others elsewhere, and two exchanged (`names`) in half of the
        photos that show them: the others may as well be those that mix them up. Nothing says which is right."""
        agree, twice = {}, {k for pair, (there, rest) in _swapped(self, names).items() if len(rest) <= len(there) for k in pair}
        for e, _, who in self.clicks(self.x, False):
            if who and "ground" not in self.marks[who[1]]:
                L = agree.setdefault(who[1], {})
                L[who[0]] = L.get(who[0], True) and abs(e) < self.wrong
        return {k for k, L in agree.items() if k in twice or len(L) > 1 and sum(L.values()) < 2}

    def judged(self, C):
        """Each click judged by the others: where they put it without it, {(photo, mark, at): (gap in pixels, how many times
        what is expected there, the share of the click that something else checks)}. A click that few others hold pulls the
        adjustment to itself: its own gap then hides that it is wrong."""
        of, clicks = {}, {}
        for e, d, who in self.clicks(self.x):
            if who and d:
                of.setdefault(who, []).append((e, d, self.weight(e, who)))
        worth = {(c["id"], p["mark"], p.get("at")): p.get("px", _worth(c, self.s)) for c in self.pics for p in c.get("marks", [])}
        for who, R in of.items():
            # the part of the gap the click has not taken to itself; its inverse gives the gap without the click
            left = [[(i == j) - w * sum(v * u * C[a][b] for a, v in d.items() for b, u in q.items()) for j, (_, q, _) in enumerate(R)] for i, (_, d, w) in enumerate(R)]
            if len(R) == 1:
                free = max(left[0][0], 1e-6)
                alone, share = [R[0][0] / free], free
            else:
                (a, b), (c, d) = left
                det = max(a * d - b * c, 1e-9)
                alone = [(d * R[0][0] - b * R[1][0]) / det, (a * R[1][0] - c * R[0][0]) / det]
                share = max(0, (a + d) / 2 - math.sqrt(max(0, ((a - d) / 2) ** 2 + b * c)))  # the way in which it is checked least
            times = math.sqrt(max(0, sum(e * v for (e, _, _), v in zip(R, alone))))
            clicks[who] = math.hypot(*alone) * worth[who], times, share
        # a click clearly wrong puts the others of its mark off too: they are not to blame
        worst = {}
        for (_, k, _at), (_, times, _s) in clicks.items():
            worst[k] = max(worst.get(k, 0), times)
        return {who: (px, times if times > worst[who[1]] / 2 else 0, share) for who, (px, times, share) in clicks.items()}


def _onto_plan(there, at):
    """The shift and the turn that lay the places `there` best on those of `at`, as complex numbers: z -> a + b z. The few
    that moved apart from the others do not lead it."""
    both = [(complex(*q[:2]), complex(*at[k][:2])) for k, q in there.items() if k in at]
    worth, a, b = [1] * len(both), 0, 1
    for _ in range(12):
        W = sum(worth)
        p, q = (sum(w * z[n] for w, z in zip(worth, both)) / W for n in (0, 1))
        b = sum(w * (v - q) * (u - p).conjugate() for w, (u, v) in zip(worth, both))
        b = b / abs(b) if abs(b) > 1e-9 else 1
        a = q - b * p
        worth = [1 / max(abs(a + b * u - v), .005) for u, v in both]
    return a, b


def _tall(marks, ties):
    """How tall a mark is taken to be before anything is measured: what a tie says, else a metre and a half."""
    return {m["id"]: next((t["metres"] for t in ties if t["kind"] == "tall" and "metres" in t and m["id"] in t["marks"]), 1.5) for m in marks}


def _rise(eye, uv, q):
    """How high the line of sight of a pixel passes over a place."""
    d = eye._sight(*uv)
    return eye.height + d[2] / (math.hypot(*d[:2]) or 1e-9) * math.dist(q[:2], (eye.x, eye.y))


def _crossed(sights, flat=False):
    """The point of the air closest to where several photos see it, or None when they look at it from one side only. `flat`: seen from
    right above, for what only tells left from right."""
    A, b, seen = [[0] * 3 for _ in range(3)], [0] * 3, []
    for eye, uv in sights:
        d, o = eye._sight(*uv), (eye.x, eye.y, eye.height)
        if flat:
            d, o = (*d[:2], 0), (*o[:2], 0)
        n = math.hypot(*d) or 1e-9
        d = [v / n for v in d]
        seen.append(d)
        for i in range(3):
            for j in range(3):
                w = (i == j) - d[i] * d[j]
                A[i][j] += w
                b[i] += w * o[j]
    if not any(math.hypot(*(a - b for a, b in zip(d, seen[0]))) > .15 for d in seen):  # less than 9 degrees apart
        return None
    q = photos._solve(A, b)
    return q if all(math.dist(q[:2], (e.x, e.y)) < FAR for e, _ in sights) else None


CLICK = 2  # pixels: how well an edge or a branch is followed by eye


def followed(one, two):
    """A line in the air (a trunk, a branch, a gutter) followed in two photos: its points, [x, y, height, margin], in the order of the first.
    `one` and `two`: (eye, pixels along it); the clicks of one need not be those of the other. Each sight of one crosses the line in the
    other at one place or more: what is kept goes along both without coming back. Nothing where the line runs along the sights."""
    found = []
    for turn, ((eye, L), (other, M)) in enumerate(((one, two), (two, one))):
        rays = [other._sight(*p) for p in M]
        past = other.W / 100  # an end is not clicked at the very same place in both
        for i, uv in enumerate(L):
            d = eye._sight(*uv)
            for j, (e, f) in enumerate(zip(rays, rays[1:])):
                n = (e[1] * f[2] - e[2] * f[1], e[2] * f[0] - e[0] * f[2], e[0] * f[1] - e[1] * f[0])
                across = abs(sum(map(operator.mul, n, d))) / ((math.hypot(*n) or 1e-9) * math.hypot(*d))
                if across < .15:  # less than 9 degrees
                    continue
                t, a, b = photos._solve([[d[k], -e[k], -f[k]] for k in range(3)], [other.x - eye.x, other.y - eye.y, other.height - eye.height])
                if t <= 0 or a + b <= 0:
                    continue
                q, more = b / (a + b), past / (math.dist(M[j], M[j + 1]) or 1e-9)
                if -(more if j == 0 else 0) <= q <= 1 + (more if j == len(M) - 2 else 0):
                    at = eye.x + t * d[0], eye.y + t * d[1], eye.height + t * d[2]
                    off = CLICK / across * math.hypot(*(math.dist(at, (o.x, o.y, o.height)) / o.focal for o in (eye, other)))
                    found.append(((i, j + q) if turn == 0 else (j + q, i), (*at, off)))
    best = []
    for way in (1, -1):  # the second may have been followed from the other end
        chains = []
        for (i, j), p in sorted(found):
            before = [c for c in chains if c[2][0] < i - 1e-9 and c[2][1] * way < j * way - 1e-9]
            n, less, _, L = max(before, key=lambda c: (c[0], c[1] - math.dist(c[3][-1][:3], p[:3])), default=(0, 0, None, []))
            chains.append((n + 1, less - math.dist(L[-1][:3], p[:3]) if L else 0, (i, j), [*L, p]))
        best += chains
    return max(best, key=lambda c: c[:2])[3] if best else []


def _met(eye, uv, a, b):
    """Where the sight of a pixel meets the upright plane through two places: [x, y, height], or None when it runs along it, or meets it far
    beyond them."""
    (dx, dy, dz), ux, uy = eye._sight(*uv), b[0] - a[0], b[1] - a[1]
    across, long = ux * dy - uy * dx, math.hypot(ux, uy)
    if abs(across) < .15 * long * math.hypot(dx, dy):  # less than 9 degrees
        return None
    t = (ux * (a[1] - eye.y) - uy * (a[0] - eye.x)) / across
    q = [eye.x + t * dx, eye.y + t * dy, eye.height + t * dz]
    return q if 0 < t * math.hypot(dx, dy) < FAR and max(math.dist(q[:2], a[:2]), math.dist(q[:2], b[:2])) < 2 * long else None


def _rectangles(ties):
    """The rectangles that right angles or real sizes tell, their corners in turn: three right angles are enough."""
    size = {frozenset(t["marks"]): t["metres"] for t in ties if t["kind"] == "apart"}
    right = {(frozenset((a, c)), b) for a, b, c in (t["marks"] for t in ties if t["kind"] == "square")}
    for one, two in itertools.combinations(size, 2):
        if len(b := one & two) == 1 and abs(math.hypot(size[one], size[two]) - size.get(one ^ two, math.inf)) < .001:
            right.add((one ^ two, *b))
    at = {}
    for ends, b in right:
        at.setdefault(b, []).append(ends)
    for ends, b in right:
        for a, c in itertools.permutations(ends):
            for d in (d for more in at.get(c, []) if b in more for d in more - {b, a}):
                if (frozenset((b, d)), a) in right or (frozenset((a, c)), d) in right:
                    yield a, b, c, d


def start(pics, marks, ties, s):
    """A first place for every photo and mark: from the marks known on the plan, one photo after the other, each giving
    places to the marks it sees. A photo that contradicts those placed before it is put aside, and tried once more when all
    the others hold the marks better. Returns the photos placed, the marks placed, the photos left and those put aside."""
    tall, by, at = _tall(marks, ties), {m["id"]: m for m in marks}, {}
    flat = {tuple(L[k:] + L[:k]) for L in _rectangles(ties) for k in range(4)}
    level = {k: t["marks"] for t in ties if t["kind"] == "level" for k in t["marks"]}

    def put(m, x, y):
        z = m.get("height_m", height_at(s.get("heights"), x, y))
        at[m["id"]] = [x, y, m.get("z", z), m.get("top", z + tall[m["id"]])]

    for m in marks:
        if m.get("ground") or "x" in m:
            put(m, *((m["x"], m["y"]) if "x" in m else m["ground"]))
    # from above: a first place by hand is no measure, and could mislead all the others
    again, aside, late, low = [], [], False, None
    ready = lambda c: photos.laid(c) and (not _over(c) or c.get("known"))
    done, left = [c for c in pics if ready(c)], [c for c in pics if not ready(c)]
    while True:
        for c in done:
            eye = photos.eye(c)
            for p in c.get("marks", []):
                m = by[p["mark"]]
                if m.get("raised") and "height_m" not in m and (z := next((at[k][2] for k in level.get(m["id"], ()) if k in at), None)) is not None:
                    m = {**m, "height_m": z}  # as high as one that has its place: one photo is enough
                if m["id"] in at or p.get("at") or m.get("raised") and "height_m" not in m:
                    continue
                if g := stands(eye, p["image"], m, s):
                    put(m, *g[:2])
        for m in marks:
            for how in (None, "top", "side"):  # a corner of a roof, or a post whose foot is hidden: two photos are needed
                if m["id"] not in at and (q := _crossed([(Camera(c), p["image"]) for c in done if not _over(c) for p in c.get("marks", []) if p["mark"] == m["id"] and p.get("at") == how], how == "side")):
                    put({**m, "top": q[2]} if how == "top" else m if how else {**m, "z": q[2]}, *q[:2])
        for t in ties:  # on a wall whose ends are placed, one photo is enough: where its sight meets the wall
            if t["kind"] == "line" and len(on := [k for k in t["marks"] if k in at]) > 1:
                a, b = max(itertools.combinations(on, 2), key=lambda q: math.dist(at[q[0]][:2], at[q[1]][:2]))
                for m in (by[k] for k in t["marks"] if k not in at):
                    if q := next((q for c in done if not _over(c) for p in c.get("marks", []) if p["mark"] == m["id"] and p.get("at") != "top" and (q := _met(photos.eye(c), p["image"], at[a], at[b]))), None):
                        put({**m, "z": q[2]} if m.get("raised") else m, *q[:2])
        for a, b, c, d in flat:  # the corner nobody sees
            if d in by and d not in at and {a, b, c} <= at.keys():
                put(by[d], *(at[a][k] + at[c][k] - at[b][k] for k in (0, 1)))
        for t in ties:  # a fixed camera laid from its image shows where to look for it in the others
            if t["kind"] == "camera" and t["marks"][0] not in at and (c := next((c for c in done if c["id"] == t["photo"]), None)):
                put({**by[t["marks"][0]], "top": c["height_m"]}, c["x"], c["y"])
        use = lambda c: [p for p in c.get("marks", []) if p["mark"] in at and p.get("at") not in (("side", "top") if _over(c) else ("side",))]
        left.sort(key=lambda c: -len(use(c)) - _over(c))  # two are enough from above
        if not left or len(use(left[0])) + _over(left[0]) < 3:
            if late or not aside:
                break
            late, left, aside = True, left + aside, []
            continue
        c = left.pop(0)
        if low is None:  # the gaps of the photos already laid are theirs, not those of the first one added
            low = (n := Net(done, marks, ties, at, s).run(6, 15)).cost(n.x, 2) if done else 0
        before = [*done], {**at}
        P = [{"image": p["image"], "ground": [*at[p["mark"]][:2], at[p["mark"]][3 if p.get("at") == "top" else 2]]} for p in use(c)]
        done.append({**c, **photos._above({**c, "points": P})} if _over(c) else photos.place(c, P, s))
        if len(done) > 1:
            n = Net(done, marks, ties, at, s).run(6, 15)
            cost = n.cost(n.x, 2)
            # past two margins a gap counts for four times its size: what each click of this photo adds, in margins
            if (cost - low) / 4 / len(c["marks"]) > s["aside_margins"] and len(use(c)) > 3:
                (done, at), aside = before, [*aside, next(p for p in pics if p["id"] == c["id"])]
                continue
            low = cost
            done, at = n.pictures(), n.places()
            for c in done:  # a photo that turns its back on what it shows was placed too early: once more, with more marks
                if c["id"] not in again and _turned(c, at):
                    again.append(c["id"])
                    done = [d for d in done if d is not c]
                    left.append(next(p for p in pics if p["id"] == c["id"]))
                    break
    return done, at, [c["id"] for c in left], [c["id"] for c in aside]


def _turned(c, at):
    """Whether a photo turns its back on most of what it shows."""
    M = [p for p in c.get("marks", []) if p["mark"] in at and not p.get("at")]
    return not _over(c) and 2 * sum(photos.eye(c).project(*at[p["mark"]][:3]) is None for p in M) > len(M)


def _pointed(pics, marks):
    """The points of the plan clicked in one photo alone, as marks of their own."""
    marks, out = list(marks), []
    for c in pics:
        P = c.get("points", [])
        marks += [{"id": f"{c['id']}/{n}", "ground": p["ground"]} for n, p in enumerate(P)]
        out.append({**c, "marks": c.get("marks", []) + [{"mark": f"{c['id']}/{n}", "image": p["image"]} for n, p in enumerate(P)]})
    return out, marks


def _held(m):
    return ("outline", m["outline"]) if m.get("outline") else ("mark", m["id"])


def _supports(marks, ties):
    """What can be left out beside a photo: an outline, a mark known on the plan, a tie."""
    held = dict.fromkeys(_held(m) for m in marks if m.get("ground"))
    return [*held, *(("tie", n) for n in range(len(ties)))]


def _without(what, pics, marks, ties):
    kind, k = what
    loose = lambda m: {a: v for a, v in m.items() if a not in ("ground", "outline")}
    return ([c for c in pics if (kind, k) != ("photo", c["id"])],
            [loose(m) if (kind, k) in (("outline", m.get("outline")), ("mark", m["id"])) else m for m in marks],
            [t for n, t in enumerate(ties) if (kind, k) != ("tie", n)])


def _free(marks):
    """A mark to check holds nothing: its known place is left out."""
    return [{k: v for k, v in m.items() if k not in ("ground", "outline")} if m.get("check") else m for m in marks]


def _high(n, s):
    """A photo taken from a window or a wall is no longer held at eye height."""
    for c, d in zip(n.pics, n.pictures()):
        if not _over(c) and "height_m" not in c.get("known", {}):
            c["high"] = abs(d["height_m"] - s["photo_height_m"] - height_at(s.get("heights"), d["x"], d["y"])) > s["photo_high_m"]


def _settled(pics, every, ties, s):
    """All photos and marks at their best place together: the adjustment, the photos left and those put aside."""
    done, at, left, aside = start(pics, every, ties, s)
    if len(aside) > len(done):  # the first ones were the wrong ones: once more without them, and they are judged by the rest
        first = [c["id"] for c in done]
        trial = start([c for c in pics if c["id"] not in first], every, ties, s)
        if len(trial[0]) > len(done):
            done, at, left, aside = trial[0], trial[1], trial[2], trial[3] + first
    if not done:
        raise ValueError("no photo can be placed: three marks known on the plan are needed in one of them")
    got = _agreed(pics, done, at, left, aside, every, ties, s)
    if got[0].strayed() and len(done) > 2:  # the first photo laid may have misled all the others: once more, and it comes last
        t = start([c for c in pics if c["id"] != done[0]["id"]], every, ties, s)
        try:
            other = _agreed(pics, *t[:3], [*t[3], done[0]["id"]], every, ties, s) if t[0] else got
            if len(other[1]) + len(other[2]) <= len(got[1]) + len(got[2]) + 1:  # that photo at most is lost for it
                got = min(got, other, key=lambda g: (bool(g[0].strayed()), len(g[1]) + len(g[2]), g[0].low))
        except ValueError:
            pass
    return got


def _agreed(pics, done, at, left, aside, every, ties, s):
    """All adjusted from there, what contradicts the rest set right, and the photos put aside tried again."""
    n = Net(done, every, ties, at, s).run(6)
    _high(n, s)
    n.wrong = s["click_wrong_margins"]
    n, names = _mended(n.run(), every, ties, s)
    if back := {c["id"] for c in n.pictures() if _turned(c, n.places())}:  # nothing holds it any more, and nothing would tell how sure the rest is
        n, names = _mended(Net([c for c in done if c["id"] not in back], every, ties, n.places(), s, n.wrong).run(), every, ties, s)
        aside += back
    for k in list(aside):  # it may have been judged by marks that were not in their place yet
        if m := _joined(n, next(c for c in pics if c["id"] == k), every, ties, s):
            n, more = m
            names = _then(names, more)
            aside.remove(k)
    return n, left, aside, _fewest(n, names)


def _swapped(n, names):
    """The pairs exchanged, with the photos where they were and those that show either under the name told."""
    out = {}
    for (photo, k, _), b in names.items():
        out.setdefault(tuple(sorted((k, b))), set()).add(photo)
    return {pair: (there, {c["id"] for c in n.pics for p in c["marks"] if p["mark"] in pair} - there) for pair, there in out.items()}


def _fewest(n, names):
    """Two marks exchanged in more photos than not were mixed up in the others: the drawing is the same, their names are not."""
    fixed = {k for t in n.ties for k in t["marks"]} | {k for k, m in n.marks.items() if m.get("ground") or "height_m" in m}
    for (a, b), (there, rest) in _swapped(n, names).items():
        if len(there) <= len(rest) or fixed & {a, b} or not {a, b} <= n.marks.keys():
            continue
        other, i, j = {a: b, b: a}, n.where["mark", a], n.where["mark", b]
        n.x[i:i + 4], n.x[j:j + 4] = n.x[j:j + 4], n.x[i:i + 4]
        n.held[a], n.held[b] = n.held[b], n.held[a]
        told = {(c, now, how): k for (c, k, how), now in names.items()}
        names = {q: k for q, k in names.items() if k not in other}
        for c in n.pics:
            for p in c["marks"]:
                if p["mark"] in other and (k := told.get((c["id"], p["mark"], p.get("at")), p["mark"])) != other[p["mark"]]:
                    names[c["id"], k, p.get("at")] = other[p["mark"]]
        n.pics = [{**c, "marks": [{**p, "mark": other.get(p["mark"], p["mark"])} for p in c["marks"]]} for c in n.pics]
    return names


def _named(c, names):
    return {**c, "marks": [{**p, "mark": names.get((c["id"], p["mark"], p.get("at")), p["mark"])} for p in c["marks"]]}


def _mended(n, every, ties, s):
    """`Net.mend` until there is nothing left to set right. Returns the adjustment and the marks taken for one another."""
    names = {}
    for _ in range(5):
        moved, found = n.mend()
        if not moved and not found:
            break
        n = Net([_named(c, found) for c in n.pictures()], every, ties, n.places(), s, n.wrong).run()
        names = _then(names, found)
    return n, names


def _then(names, more):
    """Names set right, then set right once more: {(photo, the mark told, at): the mark it is}."""
    now = {(c, b, how) for (c, _, how), b in names.items()}
    both = {**{(c, k, how): more.get((c, b, how), b) for (c, k, how), b in names.items()}, **{k: b for k, b in more.items() if k not in now}}
    return {k: b for k, b in both.items() if b != k[1]}


def _joined(n, c, every, ties, s):
    """A photo put aside, once the others agree: laid on the marks they are sure of, with the names it seems to mix up set
    right. None when it still contradicts them."""
    sd = n.margins(n.spread())
    sure = {k: q for k, q in n.places().items() if sd[k] < s["camera_point_m"]}

    def laid(names):
        d, at = _named(c, names), n.places()
        P = [{"image": p["image"], "ground": [*at[p["mark"]][:2], at[p["mark"]][3 if p.get("at") == "top" else 2]]} for p in d["marks"] if p["mark"] in sure and p.get("at") != "side"]
        if _over(c) or len(P) < 4:
            return None
        try:
            d = photos.place({k: v for k, v in d.items() if k not in photos.FOUND}, P, s)
            tall, eye = _tall(every, ties), photos.eye(d)
            for p in d["marks"]:  # what it alone shows
                if p["mark"] not in at and not p.get("at") and (g := stands(eye, p["image"], {}, s)):
                    at[p["mark"]] = [*g, g[2] + tall[p["mark"]]]
            m, more = _mended(Net([*n.pictures(), d], every, ties, at, s, n.wrong).run(), every, ties, s)
            m.spread()
        except ValueError:
            return None
        # half of its clicks may be mistakes, no more
        return (m, _then(names, more)) if m.low - n.low < len(c["marks"]) * m.loss(m.wrong) else None
    if done := laid({}):
        return done
    found = {(q["mark"], q.get("at")): q["is"] for q in misnamed(c, n, every, s, sure)}
    names = {(c["id"], *k): b for k, b in found.items() if found.get((b, k[1])) == k[0]}
    return laid(names) if names else None


def _rest(what, done, every, ties, at, s):
    """All adjusted again without one photo or one support, from where the slopes foresee it (`what` is with it); None when what
    is left does not hold."""
    what, first = what
    try:
        n = Net(*_without(what, done, every, ties), at, s, s["click_wrong_margins"])
        near = [v for k, i in n.where.items() for v in first[k]] if first else n.x
        if n.cost(near, CLOSE) < n.cost(n.x, CLOSE):
            n.x = near
        return n.run(CLOSE, 8)
    except ValueError:
        return None


def left_out(R, C, pose):
    """What becomes of an adjustment when these rows are left out: how far the unknowns `pose` move, and the gaps of the rows
    themselves, which then no longer hold anything. Worked out from the slopes, without adjusting again."""
    if quick.LIB and isinstance(C, quick.Rows) and (told := quick.left_out(R, C, pose)):
        return told
    CJ = [{k: sum(v * C[i][k] for i, v in d.items()) for k in {*pose, *(k for _, q, _ in R for k in q)}} for _, d, _ in R]
    M = [[(i == j) * (1 + LEFT) / w - sum(v * CJ[j][k] for k, v in d.items()) for j in range(len(R))] for i, (_, d, w) in enumerate(R)]
    y = photos._solve(M, [e for e, *_ in R])
    return [sum(q[k] * v for q, v in zip(CJ, y)) for k in pose], [v / w for v, (*_, w) in zip(y, R)]


def _foreseen(n, C):
    """Where the slopes say all goes without each photo and each support: {(kind, id): how far each unknown moves}."""
    of, every = {}, range(len(n.x))
    for e, d, who in n.clicks(n.x) + n.known(n.x):
        if who and d:
            what = who[:2] if who[0] == "tie" else _held(n.marks[who[1]]) if who[0] == "mark" else ("photo", who[0])
            of.setdefault(what, []).append((e, d, n.weight(e, who)))
    return {what: left_out(R, C, every)[0] for what, R in of.items()}


def _share(*work):  # in a process of its own: told once, not again for each
    global _work
    _work = work


def _shared(what):
    return _rest(what, *_work)


def _each(whats, workers, *work):
    """`_rest` of each in turn, over several processes when they are asked for and there is enough to do for them."""
    if min(workers, len(whats)) < 2 or len(work[0]) < MANY:
        yield from (_rest(what, *work) for what in whats)
        return
    # started afresh, not copied: a copy of a server with threads can stop for ever
    with ProcessPoolExecutor(min(workers, len(whats)), multiprocessing.get_context("spawn"), _share, work) as pool:
        try:
            yield from pool.map(_shared, whats)
        except BrokenProcessPool:
            raise ValueError("a calculation was stopped, for want of memory perhaps: ask for fewer --workers") from None


def _choice(work):
    try:
        return adjust(*work)
    except ValueError as e:
        return str(e)


def choices(works, workers=1):
    """Several adjustments (what `adjust` is given), shared between processes. Returns the result of each, or why it failed."""
    if min(workers, len(works)) < 2 or len(works[0][0]) < MANY:
        return [_choice(w) for w in works]
    with ProcessPoolExecutor(min(workers, len(works)), multiprocessing.get_context("spawn")) as pool:
        try:
            return list(pool.map(_choice, works))
        except BrokenProcessPool:
            raise ValueError("a calculation was stopped, for want of memory perhaps: ask for fewer --workers") from None


def adjust(P, marks, ties, settings=None, control=True, heights=None, workers=1):
    """Places all the photos and marks together. Returns the photos and marks with their places, the photos that could
    not be placed (`left`: too few marks known in them; `aside`: they contradict the others), the gap of every click, and `misfit`, all gaps together: of two ways to name the posts of a fence, the
    right one has the smaller. With `control`, each photo and each support is left out in turn: how
    far that moves a mark among the others is its margin, which tells more than what the clicks alone promise; `whole_m` is how
    far the plan itself may be shifted or turned, and `ground_margin_m` of a mark counts both. A mark known on the plan to
    `check` holds nothing: how far from there the photos put it, `off_m`, judges the work from outside.
    The last result is where it starts from; when what comes out does not hold together, that may be why: the photos in
    doubt start once more from nothing, all of them when they are half or when a known place has moved, and the better of
    the two is kept.
    `heights` is a survey of the ground (`survey`): marks on the ground that say no height take theirs from it.
    `workers` processes share the leaving out; the result is the same. A script that asks for several needs `if __name__ == "__main__":`."""
    s = {**sitefile.SETTINGS, **(settings or {}), "heights": heights}
    given, marks = marks, _free(marks)
    pics, every = _pointed([c for c in P if c.get("marks") or c.get("points") and not _over(c)], marks)
    n = fault = None
    try:
        n, left, aside, names = _settled(pics, every, ties, s)
    except ValueError as e:
        fault = e
    odd = {c["id"] for c in pics} if not n or n.strayed() else {*aside, *(c["id"] for c in n.pictures() if any(g["doubt"] for g in gaps(c, n.places(), s)))}
    if odd and any(photos.laid(c) and not _over(c) for c in pics):
        if 2 * len(odd) >= len(pics):
            odd = {c["id"] for c in pics}
        # what holds together stays where it is: only the photos in doubt, and the marks no other shows, are placed again from nothing
        by, at = ({c["id"]: c for c in n.pictures()}, n.places()) if n else ({}, {})
        bare = [c if _over(c) else {k: v for k, v in c.items() if k not in photos.FOUND} if c["id"] in odd else {**by[c["id"]], "marks": c["marks"]} if c["id"] in by else c for c in pics]
        firm = {p["mark"] for c in pics if c["id"] not in odd and c["id"] in by for p in c["marks"]}
        again = [{**{k: v for k, v in m.items() if k not in ("x", "y", "z", "top")}, **(dict(zip(("x", "y", "z", "top"), at[m["id"]])) if m["id"] in firm and m["id"] in at else {})} for m in every]
        try:
            again = _settled(bare, again, ties, s)
            if not n or (len(again[1]) + len(again[2]), again[0].gaps_with(n)) < (len(left) + len(aside), n.gaps_with(again[0])):
                n, left, aside, names = again
        except ValueError:  # what was laid by hand, or before, is all there is to start from
            pass
    if not n:
        raise fault
    done, at = n.pictures(), n.places()
    views = {k: len({c["id"] for c in done for p in c["marks"] if p["mark"] == k}) for k in at}
    C = n.spread()
    judged, parts = n.judged(C), n.within(C)
    sd, whole = ({k: v[i] for k, v in parts.items()} for i in (0, 1))
    moved, alike = {k: (0, None) for k in at}, {}
    strayed = {k: {"kind": k[0], "name": k[1], "off_m": round(d, 2), "sure_m": sure} for k, (d, sure) in n.strayed().items() if "/" not in k[1]}
    least = {k: d for k, (d, _) in n.strayed().items()}
    if control:
        whats = [("photo", c["id"]) for c in done if len(done) > 1] + _supports([m for m in every if m["id"] in at], ties)
        near, first, places = _foreseen(n, C), {}, {}
        for what, d in near.items():
            x, far = [v + w for v, w in zip(n.x, d)], max(abs(d[n.where["mark", k] + a]) for k in at for a in (0, 1))
            if what[0] == "tie" and far < HARDLY_M:
                places[what] = {k: x[(j := n.where["mark", k]):j + 2] for k in at}
            elif far < SLOPES_M:
                first[what] = {k: x[j:e] for (k, j), e in zip(n.where.items(), [*list(n.where.values())[1:], len(x)])}
        whats = [what for what in whats if what not in places]
        for what, rest in itertools.chain(zip(whats, _each([(what, first.get(what)) for what in whats], workers, done, every, ties, at, s)), places.items()):
            if not rest:
                continue
            there = places.get(what) or rest.places()
            if what[0] == "photo":
                alike[what[1]] = rest.low
            if strayed and what[0] in ("photo", "tie") and not places.get(what):
                still = rest.strayed()
                for k, o in strayed.items():  # the photo, or the size told, without which it goes back to its place the most
                    if (d := still.get(k, (0, 0))[0]) < .7 * least[k]:
                        least[k] = d
                        o.pop("photo", None), o.pop("tie", None)
                        o.update({"photo": what[1]} if what[0] == "photo" else {"tie": {a: ties[what[1]][a] for a in ("kind", "marks", "metres") if a in ties[what[1]]}})
            # the plan may move as a whole, which is told apart
            a, b = _onto_plan(there, at)
            for k, q in there.items():
                if n.marks[k].get("ground") and what == _held(n.marks[k]):
                    continue  # where it goes when nobody knows its place any more is no doubt on that place
                moved[k] = max(moved[k], (abs(a + b * complex(*q[:2]) - complex(*at[k][:2])), what), key=lambda t: t[0])
    rows = shiftable(n, every, ties, s) if control else []
    shaky = {p["mark"] for o in rows for c in done if c["id"] in o["photos"] for p in c["marks"]} - {p["mark"] for o in rows for c in done if c["id"] not in o["photos"] for p in c["marks"]}
    by, out, lost, disputed = {c["id"]: c for c in done}, [], [], n.disputed(names)
    for m in given:
        m = {k: v for k, v in m.items() if k not in ("x", "y", "z", "top", "margin_m", "ground_margin_m", "views", "sure", "by", "off_m")}
        if (k := m["id"]) in at and not m.get("ground") and (k in disputed or max(sd[k], moved[k][0]) > s["mark_lost_m"]):
            lost.append(k)  # no place at all is better than one that misleads
        elif k in at:
            # clicks all a little wrong the same way stretch the plan without disagreeing: it is no better in shape than what it grows from
            margin, held = math.hypot(TWO_WAYS * s["outline_shape_m"], max(sd[k], moved[k][0])), views[k] + bool(m.get("ground") and not m.get("check"))
            if m.get("check"):
                m["off_m"] = round(math.dist(at[k][:2], m["ground"]), 2)
            m.update(zip(("x", "y", "z", "top"), (round(v, 3) for v in at[k])), margin_m=round(margin, 2), ground_margin_m=round(math.hypot(margin, whole[k]), 2), views=views[k])
            if control:
                m["sure"] = held >= s["mark_sure_views"] and margin <= s["mark_sure_m"] and k not in shaky
                if moved[k][1]:
                    m["by"] = list(moved[k][1])
        out.append(m)
    keep = {*photos.FOUND, *photos.ABOVE}
    middle = lambda c: {"centre": c["centre"]} if c.get("cropped") and "centre" in c else {}
    placed = [{**c, **{k: round(v, 7 if k == "metres_px" else 5) for k, v in by[c["id"]].items() if k in keep}, **middle(by[c["id"]])} if c["id"] in by else c for c in P]
    clicks = {c["id"]: gaps(c, at, s, judged) for c in done}
    for (photo, k, how), b in names.items():  # under the name it was given, and named
        for g in clicks.get(photo, []):
            if g["mark"] == b and g.get("at") == how and "is" not in g:
                g.update({"mark": k, "is": b, "doubt": True})
    odd = min(alike, key=alike.get, default=None)
    if odd and alike[odd] < s["odd_photo_share"] * n.low and sum(g["doubt"] for g in clicks[odd]) > 1 and len(done) > 2:
        rest = Net(*_without(("photo", odd), done, every, ties), at, s)
        for cut in (6, CLOSE):
            rest.run(cut)
        odd = {"photo": odd, "names": misnamed(next(c for c in done if c["id"] == odd), rest, every, s)}
    else:
        odd = None
    aside = [{"photo": k, "names": misnamed(c, n, every, s), "worst": _worst(c, at, s)} for k in aside for c in pics if c["id"] == k]
    gone = {a["photo"] for a in aside}
    placed = [{a: v for a, v in c.items() if a not in photos.FOUND} if c["id"] in gone else c for c in placed]
    return {"photos": placed, "marks": out, "whole_m": round(max((whole[m["id"]] for m in out if "x" in m), default=0), 2), "left": left, "misfit": round(n.low), "clicks": clicks, "odd": odd, "aside": aside, "strayed": list(strayed.values()), "contradicted": n.contradicted(), "shiftable": rows, "lost": lost, "in_line": [c["id"] for c in done if not _over(c) and _in_line([at[p["mark"]] for p in c["marks"] if p["mark"] in at and not p.get("at")])]}


def _rows(marks, ties, at):
    """Things all alike, one after the other at even steps: a photo named one too far along them looks as right. Told by a tie, or
    by their names (post-3, post-4) when their places are evenly spaced too. Returns lists of marks, in their order."""
    out, named = [t["marks"] for t in ties if t.get("even")], {}
    for m in marks:
        if q := re.search(r"(?<!\d)\d{1,9}(?=\D{0,20}$)", m["name"]):  # bounded: a name may come from anywhere
            named.setdefault(m["name"][:q.start()], {})[int(q[0])] = m["id"]
    for L in named.values():
        run = []
        for n in sorted(L):
            if run and n != last + 1:
                out.append(run)
                run = []
            run, last = [*run, L[n]], n
        out.append(run)
    rows = []
    for row in out:
        row = [k for k in row if k in at]
        steps = sorted(math.dist(at[a][:2], at[b][:2]) for a, b in zip(row, row[1:]))
        if len(row) > 3 and steps[-1] < 1.4 * steps[0] and not any(set(row) <= set(o) for o in rows):
            rows.append(row)
    return rows


def _apart(n, group, row, every, ties, s):
    """The photos of `group` alone, on the marks that the others or the plan hold: what a row named otherwise does to them, without
    working out all the rest again."""
    at, pics, out = n.places(), [c for c in n.pictures() if c["id"] in group], [c for c in n.pics if c["id"] not in group]
    mine, held = {p["mark"] for c in pics for p in c["marks"]} | set(row), {p["mark"] for c in out for p in c["marks"]}
    marks = [{**{k: v for k, v in m.items() if k not in ("outline", "check")}, **({"ground": at[k][:2], "height_m": at[k][2], "sure_m": .05} if k in held or m.get("ground") else {})} for m in every if (k := m["id"]) in mine and k in at]
    pics = [{**c, "known": {**c.get("known", {}), "focal_px": [c["focal_px"], .01 * c["focal_px"]], "distortion": [c.get("distortion", 0), .002]}} if not _over(c) else c for c in pics]
    there = {m["id"] for m in marks}
    return Net([{**c, "marks": [p for p in c["marks"] if p["mark"] in there]} for c in pics], marks, [t for t in ties if t["kind"] in ("tall", "level", "apart") and set(t["marks"]) <= there], {k: at[k] for k in there}, s, n.wrong).run(rounds=15)


def _shifted(n, row, by, ties, s):
    """The same photos, with the marks of `row` named `by` places further: they move along with it."""
    then, at = {a: b for a, b in zip(row[max(0, -by):], row[max(0, by):])}, n.places()
    step = [statistics.mean(at[b][a] - at[k][a] for k, b in then.items() if k in at and b in at) for a in (0, 1)]
    pics = [{**c, "x": c["x"] + step[0], "y": c["y"] + step[1], "marks": [{**p, "mark": then.get(p["mark"], p["mark"])} for p in c["marks"] if p["mark"] not in row or p["mark"] in then]} for c in n.pictures()]
    at = {k: q if n.marks[k].get("ground") else [q[0] + step[0], q[1] + step[1], *q[2:]] for k, q in at.items()}
    return Net(pics, list(n.marks.values()), ties, at, s, n.wrong).run(rounds=15)


def shiftable(n, every, ties, s):
    """The rows that some photos may show one place too far: named so, the rest agrees nearly as well. A group is what little
    but the row ties to the other photos. Returns [{"marks", "photos", "by", "gap"}]: how much all gaps grow so, less than 0 when
    they shrink."""
    at, out, pics = n.places(), [], [c for c in n.pics if not _over(c)]
    for row in _rows(every, ties, at):
        shows = {c["id"]: {p["mark"] for p in c["marks"]} for c in pics}
        if any(n.marks[k].get("ground") and "outline" not in n.marks[k] for k in row):
            continue
        groups = []
        for least in (1, 2, 3, 4):  # photos that share this many other marks hold together
            left = set(shows)
            while left:
                group, new = set(), {left.pop()}
                while new:
                    group |= new
                    left -= new
                    new = {b for b in left if any(len(shows[a] & shows[b] - set(row)) >= least for a in new)}
                among, rest = (set().union(*(shows[k] for k in L)) for L in (group, set(shows) - group))
                held = {k for k in (among - set(row)) & n.marks.keys() if k in rest or n.marks[k].get("ground")}  # six of them settle it, and this is long to try
                if any(len(shows[a] & set(row)) > 1 for a in group) and 2 * len(group) <= len(shows) and len(held) < 6 and group not in groups:
                    groups.append(group)
        for group in groups:
            try:
                alone = _apart(n, group, row, every, ties, s)
            except ValueError:
                continue
            named = sum(p["mark"] in row for c in pics if c["id"] in group for p in c["marks"])
            for by in (-1, 1):
                try:
                    m = _shifted(alone, row, by, alone.ties, s)
                except (ValueError, statistics.StatisticsError):
                    continue
                lost = named - sum(p["mark"] in row for c in m.pics if c["id"] in group for p in c["marks"])
                if m.low - alone.low < s["row_shift_gap"] and lost < named / 2:
                    out.append({"marks": row, "photos": sorted(group), "by": by, "gap": round(m.low - alone.low, 1)})
    return out


def _in_line(P):
    """Whether the points that hold a photo are nearly on one line: it can then turn round that line."""
    n = len(P) or 1
    x, y = (sum(p[k] for p in P) / n for k in (0, 1))
    a, b, c = (sum((p[i] - (x, y)[i]) * (p[j] - (x, y)[j]) for p in P) for i, j in ((0, 0), (1, 1), (0, 1)))
    half = math.hypot((a - b) / 2, c)
    return (a + b) / 2 - half < .05 ** 2 * ((a + b) / 2 + half)


def _worst(c, at, s):
    """The clicks of a photo farthest from the places the others give, once it is laid on them as well as it can be."""
    if _over(c):
        return []
    P = [{"image": p["image"], "ground": [*at[p["mark"]][:2], at[p["mark"]][3 if p.get("at") == "top" else 2]]} for p in c["marks"] if p["mark"] in at and p.get("at") != "side"]
    G = gaps(photos.place(c, P, s), at, s) if len(P) > 3 else []
    return [{k: g[k] for k in ("mark", "at", "px", "cm") if k in g} for g in sorted(G, key=lambda g: -g.get("px", math.inf))[:3]]


def misnamed(c, n, marks, s, at=None):
    """In a photo that does not agree with all the others, the marks taken for one another: a post for its neighbour. `n` are
    the others, adjusted without it, `at` the marks to go by when not all; it is laid on a few of its clicks at a time, and the laying that explains the most of
    them, under their own name or another, is kept. Returns [{"mark", "at", "is": the mark it looks to be}]."""
    at, seen = at or n.places(), {p["mark"] for d in n.pics for p in d["marks"]}
    if _over(c):
        return []
    sure = {m["id"] for m in marks if m.get("ground")} | seen
    high = lambda j, how: at[j][:2] + [at[j][3 if how == "top" else 2]]
    P, near = [p for p in c["marks"] if p.get("at") != "side" and p["mark"] in at and p["mark"] in sure], s["odd_photo_near"] * max(c["image"])
    same = next((d for d in n.pics if not _over(d) and n.lens(d) == n.lens(c)), None)
    first = {**{a: v for a, v in c.items() if a not in photos.FOUND}, "known": {**({"focal_px": [same["focal_px"] * max(c["image"]) / max(same["image"]), 10], "distortion": [same.get("distortion", 0), .005]} if same else {}), **c.get("known", {})}}
    tops, best = {q["mark"] for d in [*n.pics, c] for q in d["marks"] if q.get("at") == "top"}, (0, [])
    rnd = random.Random(1)
    for _ in range(min(30, math.comb(len(P), 4)) if len(P) > 4 else 0):
        Q = rnd.sample(P, 4)
        try:
            eye = photos.eye(photos.place(first, [{"image": p["image"], "ground": high(p["mark"], p.get("at"))} for p in Q], s))
        except (ValueError, ZeroDivisionError):
            continue
        uv = {(j, how): eye.project(*high(j, how)) for j in sure if j in at for how in (None, "top") if not how or j in tops}
        off = lambda j, p: math.dist(uv[j, p.get("at")], p["image"]) if uv.get((j, p.get("at"))) else math.inf
        found, held = [], 0
        for p in P:
            if off(p["mark"], p) < near:
                held += 1
                continue
            j = min(sure & at.keys(), key=lambda j: off(j, p))
            if off(j, p) < near:
                found.append({"mark": p["mark"], **({"at": p["at"]} if p.get("at") else {}), "is": j})
        score = held + .9 * len(found)  # its own name first
        if held > 2 and score > best[0]:
            best = score, found
    return best[1] if best[0] > .7 * len(P) else []


def seen(c, marks, settings=None):
    """The gaps of a photo already laid, from the marks as they are kept."""
    at = {m["id"]: [m[k] for k in ("x", "y", "z", "top")] for m in marks if all(k in m for k in ("x", "y", "z", "top"))}
    return gaps(c, at, {**sitefile.SETTINGS, **(settings or {})}) if photos.laid(c) else []


def gaps(c, at, s, judged=None):
    """Where each mark clicked in a photo falls once all is adjusted, how far off in pixels and in centimetres. With what
    `Net.judged` found, a click is doubted by where the others put it, and one that nothing else checks says so."""
    eye, out, share = photos.eye(c), [], _worth(c, s)
    for p in c.get("marks", []):
        if p["mark"] not in at:
            continue
        x, y, z, top = at[p["mark"]]
        if _over(c) and p.get("at"):
            continue
        how, z = p.get("at"), eye.height if p.get("at") == "side" else top if p.get("at") == "top" else z
        g = {"mark": p["mark"], "image": p["image"], **({"at": how} if how else {}), "seen": None}
        if uv := eye.upright(*p["image"], x, y) if how == "side" else eye.project(x, y, z):
            uv = (uv[0], p["image"][1]) if how == "side" else uv
            px, cm = math.dist(uv, p["image"]), 100 * (c["metres_px"] if _over(c) else math.dist((x, y, z), (eye.x, eye.y, eye.height)) / eye.focal)
            g.update(seen=[round(v, 1) for v in uv], px=round(px, 1), cm=round(px * cm, 1))
        g["doubt"] = uv is None or px > s["photo_doubt_times"] * 2 * p.get("px", share)
        if uv and judged and (j := judged.get((c["id"], p["mark"], how))):
            g.update(alone_cm=round(j[0] * cm, 1), doubt=j[1] > s["photo_doubt_times"] * 2, unchecked=j[2] < s["click_checked_share"])
        out.append(g)
    return out


def held(P, marks, ties, settings=None, spread=True):
    """The adjustment as it was accepted: its marks, their places, how each may be off with the others, and the settings."""
    s = {**sitefile.SETTINGS, **(settings or {})}
    pics, every = _pointed([c for c in P if photos.laid(c) and c.get("marks")], _free(marks))
    at = {m["id"]: [m[k] for k in ("x", "y", "z", "top")] for m in marks if all(k in m for k in ("x", "y", "z", "top"))}
    at.update({m["id"]: [*m["ground"], 0, 0] for m in every if "/" in m["id"]})
    if not at or not any(not _over(c) for c in pics):
        raise ValueError("adjust the photos and accept the result first")
    n = Net(pics, every, ties, at, s, s["click_wrong_margins"])
    _high(n, s)
    return n, at, spread and n.spread(), marks, s


def doubts(kept):
    """The clicks to look at again, the most out of place first."""
    n, at, C, _marks, s = kept
    judged = n.judged(C)
    out = [{"photo": c["id"], **g} for c in n.pics for g in gaps(c, at, s, judged) if g["doubt"]]
    return sorted(out, key=lambda g: -g.get("alone_cm", math.inf))


def _slopes(eye, x, y, z):
    """How a thing of the plan moves in the image when it is elsewhere: two rows, for x, y and z."""
    uv, near = eye.project(x, y, z), [eye.project(*(v + 1e-3 * (i == j) for j, v in enumerate((x, y, z)))) for i in range(3)]
    return uv and None not in near and [[(q[a] - uv[a]) / 1e-3 for q in near] for a in (0, 1)]


def suggest(kept, hidden=lambda c, x, y, z: False):
    """Where the marks should be in the laid photos in which they were not clicked: a pixel, and how far around it to
    look. To be confirmed by who looks at the photo: a thing seen there may hide the mark, or look like it."""
    n, at, C, marks, s = kept
    by, out = {m["id"]: m for m in marks}, []
    tops = {p["mark"] for c in n.pics for p in c["marks"] if p.get("at") == "top"}
    for c in n.pics:
        if _over(c):
            continue
        (made, cols, step), done = n._eye(c, n.x), {(p["mark"], p.get("at")) for p in c["marks"]} | {(u["mark"], u.get("at")) for u in c.get("unseen", [])}
        eye, (W, H), share = made(), c["image"], _worth(c, s)
        for k in at:
            if k not in by or (k, "side") in done:
                continue
            x, y, z, top = at[k]
            for how in (None, "top") if k in tops else (None,):
                h = top if how else z
                uv = None if (k, how) in done else eye.project(x, y, h)
                if not uv or not (0 < uv[0] < W and 0 < uv[1] < H) or hidden(c, x, y, h) or not (J := _slopes(eye, x, y, h)):
                    continue
                j = n.where["mark", k]
                own, rows, shift = [j, j + 1, j + 3 if how else j + 2], [], []
                for i, d in zip(cols, step):
                    v = n.x[i]
                    n.x[i] += d
                    shift.append((made().project(x, y, h), d))
                    n.x[i] = v
                for a in (0, 1):
                    rows.append({**{i: (q[a] - uv[a]) / d for i, (q, d) in zip(cols, shift) if q}, **dict(zip(own, J[a]))})
                far = math.sqrt(sum(v * w * C[i][q] for r in rows for i, v in r.items() for q, w in r.items()) + 2 * share ** 2)
                if 2 * far < max(W, H) / 8:  # wider than that, it says nothing
                    out.append({"photo": c["id"], "mark": k, **({"at": how} if how else {}), "image": [round(v, 1) for v in uv], "around_px": round(2 * far, 1)})
    worth = lambda g: (by[g["mark"]].get("sure", False), -by[g["mark"]].get("margin_m", 0) / max(1, by[g["mark"]].get("views", 1)))
    return sorted(out, key=worth)


def advise(kept, places, hidden=lambda c, x, y, z: False, count=3):
    """The next photos to take: from where, which way, and how much each should make the unsure marks surer. Every one of
    the `places` is tried in eight directions with the camera most photos were taken with; those that show the most unsure
    marks are then worked out in full. What it promises supposes that every mark seen from there is clicked."""
    n, at, C, marks, s = kept
    M = {m["id"]: m for m in marks if m["id"] in at and "margin_m" in m}
    sd, margin, views = n.margins(C), {k: m["margin_m"] for k, m in M.items()}, {k: m.get("views", 0) for k, m in M.items()}
    taken = [c for c in n.pics if not _over(c) and "height_m" not in c.get("known", {})] or [c for c in n.pics if not _over(c)]
    kinds = [n.lens(c) for c in taken]
    lens = next(c for c in taken if n.lens(c) == max(kinds, key=kinds.count))
    W, H = lens["image"]
    lens, share = {k: v for k, v in lens.items() if k in ("focal_px", "distortion", "image", "lens")}, _worth(lens, s)
    look = lambda x, y, yaw: {**lens, "x": x, "y": y, "height_m": s["photo_height_m"], "yaw_deg": yaw, "pitch_deg": 10, "roll_deg": 0}
    weak = lambda k: margin[k] > s["mark_sure_m"] or views[k] < s["mark_sure_views"]
    tries = []
    for x, y in places:
        near = [k for k in M if 1 < math.dist((x, y), at[k][:2]) < FAR / 2]
        near = [k for k in near if not hidden(look(x, y, math.degrees(math.atan2(at[k][0] - x, y - at[k][1]))), *at[k][:3])] if any(weak(k) for k in near) else []
        for yaw in range(0, 360, 45):
            eye, seen = Camera(look(x, y, yaw)), []
            for k in near:
                uv = eye.project(*at[k][:3])
                if uv and .03 * W < uv[0] < .97 * W and .03 * H < uv[1] < .97 * H:
                    seen.append(k)
            if len(seen) > 3 and any(map(weak, seen)):
                tries.append((x, y, yaw, seen))

    def worth(t):
        """The marks seen and the margin each would have: the photo is one more unknown, held by the clicks in it."""
        x, y, yaw, seen = t
        seen = sorted(seen, key=lambda k: math.dist((x, y), at[k][:2]))
        sure = [k for k in seen if not weak(k)][:6]  # what ties the photo to the rest: a person must frame them too
        seen = [k for k in seen if weak(k)][:16 - len(sure)] + sure
        c = look(x, y, yaw)
        eye, loose = Camera(c), (30, 30, s["photo_height_margin_m"], 90, 90, 5)
        J, pose = [], []
        for k in seen:
            uv, m = eye.project(*at[k][:3]), _slopes(eye, *at[k][:3])
            moved = [(Camera({**c, p: c[p] + 1e-3}).project(*at[k][:3]) or uv) for p in POSE]
            if not m:
                return 0, []
            for a in (0, 1):
                J.append(m[a])
                pose.append([(q[a] - uv[a]) / 1e-3 * f for q, f in zip(moved, loose)])
        wide, j = [margin[k] / sd[k] for k in seen], [n.where["mark", k] for k in seen]  # as unsure as leaving out showed, not as promised
        prior = [[wide[a] * wide[b] * C[j[a] + p][j[b] + q] for b in range(len(seen)) for q in range(3)] for a in range(len(seen)) for p in range(3)]
        cross = [[sum(J[r][q] * row[3 * (r // 2) + q] for q in range(3)) for r in range(len(J))] for row in prior]  # each mark with each click
        S = [[sum(J[r][q] * cross[3 * (r // 2) + q][t] for q in range(3)) + sum(u * v for u, v in zip(pose[r], pose[t])) + (r == t) * share ** 2 for t in range(len(J))] for r in range(len(J))]
        f = _factor(S)
        out, least = [], min(margin.values())  # no surer than the surest: the supports have their own error
        for a, k in enumerate(seen):
            left = [prior[3 * a + p][3 * a + p] - sum(u * v for u, v in zip(cross[3 * a + p], _solve(f, cross[3 * a + p]))) for p in (0, 1)]
            out.append((k, min(margin[k], max(least, math.sqrt(max(*left, 0))))))
        return sum(margin[k] - v for k, v in out if weak(k)), out

    out = []
    for _ in range(count):
        first = lambda t: -sum(margin[k] * min(1, 8 / math.dist(t[:2], at[k][:2])) for k in t[3] if weak(k))
        best = max(((*worth(t), t) for t in sorted(tries, key=first)[:40]), key=lambda b: b[0], default=(0, [], None))
        gains = [(k, margin[k], v) for k, v in best[1] if weak(k) and margin[k] - v > .02]
        if not gains:
            break
        x, y, yaw, _seen = best[2]
        aim = min((k for k, *_ in gains), key=lambda k: abs(math.remainder(math.degrees(math.atan2(at[k][0] - x, y - at[k][1])) - yaw, 360)))
        out.append({"x": x, "y": y, "yaw_deg": yaw, "aim": aim, "gains": [{"mark": k, "from_m": round(a, 2), "to_m": round(b, 2)} for k, a, b in sorted(gains, key=lambda g: g[2] - g[1])[:12]],
                    "with": [k for k, _ in best[1] if not weak(k)]})
        for k, v in best[1]:
            margin[k], views[k] = v, views[k] + 1
        tries = [t for t in tries if t != best[2]]
    return out


def rounded(P, circle=False):
    """The ellipse, or the circle, through points of the edge of a round thing: [x, y, length, width, angle in degrees].
    Least squares; five points are needed, three for a circle, well spread round it."""
    if len(P) < (3 if circle else 5):
        raise ValueError("five points of the edge are needed for an ellipse, three for a circle")
    x0, y0 = (sum(p[k] for p in P) / len(P) for k in (0, 1))
    r = max(math.dist(p, (x0, y0)) for p in P) or 1
    rows = [((x * x + y * y, x, y) if circle else (x * x, x * y, y * y, x, y)) for x, y in (((p[0] - x0) / r, (p[1] - y0) / r) for p in P)]
    n = len(rows[0])
    q = photos._solve([[sum(w[i] * w[j] for w in rows) + 1e-9 * (i == j) for j in range(n)] for i in range(n)], [sum(w[i] for w in rows) for i in range(n)])
    a, b, c, d, e = (q[0], 0, q[0], q[1], q[2]) if circle else q
    if 4 * a * c - b * b <= 0:
        raise ValueError("these points are not on the edge of one round thing")
    u, v = (b * e - 2 * c * d) / (4 * a * c - b * b), (b * d - 2 * a * e) / (4 * a * c - b * b)
    k = 1 + a * u * u + b * u * v + c * v * v
    turn = .5 * math.atan2(b, a - c)
    axes = [a * math.cos(t) ** 2 + b * math.cos(t) * math.sin(t) + c * math.sin(t) ** 2 for t in (turn, turn + math.pi / 2)]
    if min(k / w if w else -1 for w in axes) <= 0:
        raise ValueError("these points are not on the edge of one round thing")
    return [x0 + r * u, y0 + r * v, *(2 * r * math.sqrt(k / w) for w in axes), math.degrees(turn)]


def squared(P, off=.05):
    """The rectangle whose corners, in turn, are these four points, to 5 cm or as told; None when they make another form."""
    if len(P) != 4:
        return None
    x, y = (sum(p[k] for p in P) / 4 for k in (0, 1))
    u, v = ([(P[b][k] - P[a][k] + P[c][k] - P[d][k]) / 2 for k in (0, 1)] for a, b, c, d in ((0, 1, 2, 3), (1, 2, 3, 0)))
    length, width, turn = math.hypot(*u), math.hypot(*v), math.atan2(u[1], u[0])
    form = {"form": "rectangle", "x": round(x, 3), "y": round(y, 3), "length_m": round(length, 3), "width_m": round(width, 3), "angle_deg": round(math.degrees(turn), 2)}
    side = 1 if u[0] * v[1] - u[1] * v[0] > 0 else -1
    there = [(x + a * length / 2 * math.cos(turn) - b * side * width / 2 * math.sin(turn), y + a * length / 2 * math.sin(turn) + b * side * width / 2 * math.cos(turn)) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    return form if min(length, width) > 0 and max(map(math.dist, there, P)) < off else None


def carried(e, old):
    """A thing drawn that moved, with what is drawn over it: the crown of a tree goes with its trunk, a roof with its walls."""
    middle = lambda s: [sum(p[k] for p in s["points"]) / len(s["points"]) for k in (0, 1)] if s["form"] == "points" else [s["x"], s["y"]]
    if e["shape"] == old["shape"]:
        return e
    dx, dy = (b - a for a, b in zip(middle(old["shape"]), middle(e["shape"])))
    new = lambda c: {**c, "points": [[round(x + dx, 3), round(y + dy, 3)] for x, y in c["points"]]} if c["form"] == "points" else {**c, "x": round(c["x"] + dx, 3), "y": round(c["y"] + dy, 3)}
    return {**e, **({"crown": new(e["crown"])} if "crown" in e else {}), **({"roof": {**e["roof"], "over": new(e["roof"]["over"])}} if "over" in e.get("roof", {}) else {})}


def follow(elements, before, after):
    """What was drawn on a mark goes where the mark goes: the points of a free shape, the middle of a rectangle or of an
    ellipse (a post, a trunk). Returns the elements moved, the others as they are."""
    went = [((a["x"], a["y"]), (b["x"], b["y"])) for a in before if "x" in a for b in after if b["id"] == a["id"] and "x" in b]
    new = lambda p: next(([round(v, 2) for v in b] for a, b in went if math.dist(a, p) < .011), p)
    out = []
    for e in elements:
        s = e["shape"]
        if s["form"] == "points":
            s = {**s, "points": [new(p) for p in s["points"]]}
        elif (at := new(here := [s["x"], s["y"]])) != here:
            s = {**s, "x": at[0], "y": at[1]}
        out.append(carried({**e, "shape": s}, e))
    return out


def _onto(origin):
    """From a place of an official file to the plan. `origin` says where the plan is: a place of the file (longitude,
    latitude, or metres to the east and the north), the point of the plan it falls on, and how much the plan is turned
    clockwise from north up."""
    (e0, n0), (x0, y0), turn = origin["place"], origin["plan"], math.radians(origin.get("turn_deg", 0))
    deg = abs(e0) <= 180 and abs(n0) <= 90
    ke, kn = (111320 * math.cos(math.radians(n0)), 110574 + 1120 * math.sin(math.radians(n0)) ** 2) if deg else (1, 1)

    def put(p):
        e, n = (p[0] - e0) * ke, (p[1] - n0) * kn
        return [x0 + e * math.cos(turn) - n * math.sin(turn), y0 - e * math.sin(turn) - n * math.cos(turn)]
    return put


def aerial(image, where, origin, sure_m, extent, shrunk=1):
    """Where an image from above lies on the plan, from what comes with it: a world file (six numbers: the size of a pixel
    and the place of the first one), or the places of its edges [west, south, east, north]. `image` is its size when it was made; it is kept `shrunk` times that."""
    W, H = image
    if isinstance(where, str):
        try:
            a, d, b, e, c, f = map(float, where.split())
        except ValueError:
            raise ValueError("a world file holds six numbers") from None
        c, f = c - (a + b) / 2, f - (d + e) / 2  # it gives the middle of the first pixel
    else:
        west, south, east, north = where
        a, d, b, e, c, f = (east - west) / W, 0, 0, (south - north) / H, west, north
    put = _onto(origin)
    at = lambda u, v: put((a * u + b * v + c, d * u + e * v + f))
    (x, y), (xr, yr), (xd, yd) = at(W / 2, H / 2), at(W, H / 2), at(W / 2, H)
    across, down = math.hypot(xr - x, yr - y) / (W / 2), math.hypot(xd - x, yd - y) / (H / 2)
    if not across or abs(down / across - 1) > .01 or abs((xr - x) * (xd - x) + (yr - y) * (yd - y)) > .01 * across * down * W * H / 4 or (xr - x) * (yd - y) - (yr - y) * (xd - x) <= 0:
        raise ValueError("a metre is not as long across this image as down it: it is needed in metres, not in degrees")
    if not (-W * across / 2 < x < extent["width_m"] + W * across / 2 and -W * across / 2 < y < extent["height_m"] + W * across / 2):
        raise ValueError("this image falls beside the plan: is the place of the plan told in the same coordinates?")
    turn = math.degrees(math.atan2(yr - y, xr - x))
    across /= shrunk
    lies = {"x": round(x, 3), "y": round(y, 3), "metres_px": across, "turn_deg": round(turn, 4)}
    return {"view": "above", **lies, "known": {"x": [lies["x"], sure_m], "y": [lies["y"], sure_m], "metres_px": [across, .002 * across], "turn_deg": [lies["turn_deg"], .2]}}


def outlines(geo, origin, name, sure_m):
    """Official outlines (GeoJSON) as marks known on the plan: each corner, held in the shape of its outline.
    `origin`: see `_onto`."""
    onto = _onto(origin)
    put = lambda p: [round(v, 3) for v in onto(p)]
    marks, shapes = [], []
    whole = geo.get("features", [geo]) if isinstance(geo, dict) else []
    for f in whole:
        g, props = f.get("geometry", f) or {}, f.get("properties") or {}
        C, kind = g.get("coordinates"), g.get("type")
        rings = {"LineString": [C], "Polygon": C, "MultiLineString": C, "MultiPolygon": [r for p in C or [] for r in p] if kind == "MultiPolygon" else None}.get(kind) or []
        for ring in rings:
            n, label = len(shapes) + 1, str(props.get("name") or f"{name} {len(shapes) + 1}")
            if label.lower() in {s["name"].lower() for s in shapes}:  # two buildings of one name, a courtyard: two outlines
                label = f"{label} ({n})"
            closed = len(ring) > 3 and ring[0] == ring[-1]
            P = [put(p) for p in (ring[:-1] if closed else ring)]
            shapes.append({"name": label, "closed": closed, "points": P})
            marks += [{"id": f"{re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')[:40] or 'outline'}-{n}-{i + 1}", "name": f"{label}, {i + 1}", "ground": p, "outline": label, "sure_m": sure_m} for i, p in enumerate(P)]
    if not marks:
        raise ValueError("no line and no outline in this file: GeoJSON is expected")
    return {"marks": marks, "outlines": shapes}


def survey(text, origin, extent, zero=None):
    """The heights of the ground of a site, from a survey as an ESRI ASCII grid in metres. `origin` as for `outlines`;
    `zero` is the height counted as 0 on the plan, that of its point `origin.plan` when it is not said."""
    head, lines = {}, text.split("\n")
    while lines and (w := lines[0].split()) and re.match(r"[A-Za-z]", w[0]):
        head[w[0].lower()] = float(w[1])
        lines.pop(0)
    w, h, step, none = int(head["ncols"]), int(head["nrows"]), head["cellsize"], head.get("nodata_value", -9999)
    V = [float(v) for line in lines for v in line.split()]
    if len(V) != w * h or step <= 0:
        raise ValueError("the grid does not have the size it says")
    e0, n0 = (head[f"{k}llcenter"] if f"{k}llcenter" in head else head[f"{k}llcorner"] + step / 2 for k in "xy")
    grid = {"e": e0, "n": n0, "step_m": step, "place": origin["place"], "plan": origin["plan"], "turn_deg": origin.get("turn_deg", 0), "zero": 0}
    at = [_cell(grid, x, y) for x in (0, extent["width_m"]) for y in (0, extent["height_m"])]
    a, b, c, d = (f(v) for v, f in ((min(p[0] for p in at), math.floor), (max(p[0] for p in at), math.ceil), (min(p[1] for p in at), math.floor), (max(p[1] for p in at), math.ceil)))
    a, b, c, d = max(0, a - 2), min(w - 1, b + 2), max(0, c - 2), min(h - 1, d + 2)  # only the site is kept
    if a >= b or c >= d:
        raise ValueError("this survey does not cover the plan: check the place and the point of the plan it falls on")
    rows = [[None if (v := V[(h - 1 - j) * w + i]) == none or v != v else v for i in range(a, b + 1)] for j in range(c, d + 1)]  # from the south up
    empty = {(i, j) for j, r in enumerate(rows) for i, v in enumerate(r) if v is None}
    if len(empty) == len(rows) * len(rows[0]):
        raise ValueError("this survey has no height on the plan")
    while empty:  # under a building, or past the edge of the survey: as high as the ground beside, not a cliff
        beside = {(i, j): [rows[q][p] for q in range(max(0, j - 1), j + 2) for p in range(max(0, i - 1), i + 2) if q < len(rows) and p < len(rows[0]) and rows[q][p] is not None] for i, j in empty}
        for (i, j), near in beside.items():
            if near:
                rows[j][i] = round(sum(near) / len(near), 3)
                empty.discard((i, j))
    grid.update(e=e0 + a * step, n=n0 + c * step, rows=rows)
    return {**grid, "zero": height_at(grid, *origin["plan"]) if zero is None else zero}


def _cell(g, x, y):
    t, x, y = math.radians(g["turn_deg"]), x - g["plan"][0], y - g["plan"][1]
    return ((g["place"][0] + x * math.cos(t) - y * math.sin(t) - g["e"]) / g["step_m"], (g["place"][1] - x * math.sin(t) - y * math.cos(t) - g["n"]) / g["step_m"])


def height_at(g, x, y):
    """The height of the ground at a place of the plan, between the four heights around it; 0 without a survey."""
    if not g:
        return 0
    R = g["rows"]
    u, v = (max(0, min(w, n - 1.001)) for w, n in zip(_cell(g, x, y), (len(R[0]), len(R))))
    i, j = int(u), int(v)
    u, v = u - i, v - j
    return (R[j][i] * (1 - u) + R[j][i + 1] * u) * (1 - v) + (R[j + 1][i] * (1 - u) + R[j + 1][i + 1] * u) * v - g["zero"]


def uneven(g, i, j):
    """How far off the survey may be in a cell, in metres: three times what the heights around it are from one slope. Across a
    step this comes to a little more than half of it, which is what a survey that smooths it is wrong by."""
    R = g["rows"]
    near = [(u, v, R[max(0, min(j + v, len(R) - 1))][max(0, min(i + u, len(R[0]) - 1))]) for u in (-1, 0, 1, 2) for v in (-1, 0, 1, 2)]
    mean = sum(h for *_, h in near) / 16
    a, b = (sum((n[k] - .5) * n[2] for n in near) / 20 for k in (0, 1))  # 20: the sum of the squares of -1.5, -.5, .5 and 1.5, four times
    return 3 * math.sqrt(sum((h - mean - a * (u - .5) - b * (v - .5)) ** 2 for u, v, h in near) / 16)


def stands(eye, uv, m, s):
    """Where on the ground a mark clicked in a photo stands: [x, y, height], or None when it is too far or in the sky."""
    z = m.get("height_m", height_at(s.get("heights"), eye.x, eye.y))
    for _ in range(8 if s.get("heights") and "height_m" not in m else 1):  # the ground is as high as where the sight meets it
        if not (g := eye.ground(*uv, z)) or g[2] >= FAR:
            return None
        q, z = [*g[:2], z], height_at(s.get("heights"), *g[:2])
    return q


def heights(site_path):
    try:
        p = os.path.join(photos.folder(site_path), "heights.json")
        return _heights(p, os.stat(p).st_mtime_ns)
    except FileNotFoundError:
        return None


@lru_cache(maxsize=4)  # the same one as long as its file is: what was worked out on it holds
def _heights(path, written):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def errors(kept, P=()):
    """What stops the editor from reading the marks and what ties them."""
    num, point, out = sitefile._num, sitefile._point, []
    if not isinstance(kept, dict) or set(kept) - {"marks", "ties"} or not all(isinstance(kept.get(k, []), list) for k in ("marks", "ties")):
        return ["the marks are not an object with marks and ties"]
    seen, names, above = set(), set(), {"sure_m", "margin_m", "ground_margin_m"}
    for n, m in enumerate(kept.get("marks", [])):
        w = f"mark {n + 1}"
        if not isinstance(m, dict) or not isinstance(m.get("id"), str) or not re.fullmatch(r"[\w-]{1,60}", m["id"]) or not isinstance(m.get("name"), str) or not m["name"].strip():
            out.append(f"{w}: needs an id (letters, figures, - and _) and a name")
            continue
        w = m["name"]
        if m["id"] in seen or m["name"].strip().lower() in names:
            out.append(f"{w}: two marks have this name or this id: two things need two names")
        seen.add(m["id"])
        names.add(m["name"].strip().lower())
        if unknown := set(m) - {"id", "name", "ground", "sure_m", "outline", "raised", "height_m", "x", "y", "z", "top", "margin_m", "ground_margin_m", "views", "sure", "by", "check", "off_m"}:
            out.append(f"{w}: unknown {', '.join(sorted(map(str, unknown)))}")
        if "ground" in m and not point(m["ground"]) or not all(num(m[k]) and (k not in above or m[k] >= (.001 if k == "sure_m" else 0)) for k in ("sure_m", "height_m", "x", "y", "z", "top", "margin_m", "ground_margin_m", "views", "off_m") if k in m) or ("x" in m) != ("y" in m):
            out.append(f"{w}: ground is [x, y]; sure_m, height_m and the rest are numbers")
        if m.get("check", True) is not True or "check" in m and "ground" not in m:
            out.append(f"{w}: only a mark known on the plan (ground) can be a check, and check can only be true")
        if not isinstance(m.get("outline", ""), str) or m.get("raised", True) is not True or not isinstance(m.get("sure", True), bool) or not isinstance(m.get("by", []), list):
            out.append(f"{w}: outline is a name, raised can only be true")
    for n, t in enumerate(kept.get("ties", [])):
        w = f"tie {n + 1}"
        if not isinstance(t, dict) or t.get("kind") not in KINDS or set(t) - {"kind", "marks", "metres", "sure_m", "even", "photo"} or not isinstance(t.get("marks"), list) or not all(isinstance(k, str) and k in seen for k in t["marks"]) or len(set(t["marks"])) < len(t["marks"]):
            out.append(f"{w}: kind is {', '.join(KINDS)}, and marks are identifiers of different marks")
        elif not all(num(t[k]) and t[k] > 0 for k in ("metres", "sure_m") if k in t) or t.get("even", True) is not True:
            out.append(f"{w}: metres and sure_m are above 0, even can only be true")
        elif (t["kind"] == "camera") != isinstance(t.get("photo"), str) or t["kind"] == "camera" and len(t["marks"]) != 1:
            out.append(f"{w}: a camera is one mark, and the photo it took")
        elif t["kind"] != "camera" and (t["kind"] == "apart" and (len(t["marks"]) != 2 or "metres" not in t) or t["kind"] == "line" and len(t["marks"]) < 3 or t["kind"] == "square" and len(t["marks"]) != 3 or len(t["marks"]) < (1 if "metres" in t else 2)):
            out.append(f"{w}: two marks and metres apart, three marks in line or at a right angle, or two as tall or as high as each other")
    out += [f"{c['name']}: the mark {p['mark']} does not exist" for c in P for p in c.get("marks", []) if p["mark"] not in seen]
    return list(dict.fromkeys(out))


def load(site_path):
    try:
        with open(os.path.join(photos.folder(site_path), "marks.json"), encoding="utf-8") as f:
            kept = json.load(f)
    except FileNotFoundError:
        return {"marks": [], "ties": []}
    if e := errors(kept):
        raise ValueError("; ".join(e))
    return {"marks": [], "ties": [], **kept}


def save(site_path, kept):
    if e := errors(kept):
        raise ValueError("; ".join(e))
    os.makedirs(photos.folder(site_path), exist_ok=True)
    lines = ",\n".join(f' "{k}": [\n  ' + ",\n  ".join(json.dumps(v, ensure_ascii=False) for v in kept.get(k, [])) + "\n ]" for k in ("marks", "ties"))
    sitefile.write(os.path.join(photos.folder(site_path), "marks.json"), "{\n" + lines + "\n}\n")


def keep_heights(site_path, grid):
    path = os.path.join(photos.folder(site_path), "heights.json")
    if grid is None:
        if os.path.exists(path):
            os.remove(path)
        return
    os.makedirs(photos.folder(site_path), exist_ok=True)
    sitefile.write(path, json.dumps(grid))
