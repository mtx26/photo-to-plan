"""Where a person can walk on a site, what each camera sees of it, and the likely ways between two points.

The site as a grid. Cell values: 0 free, 1 can be stepped over, 2 blocked.
"""
import functools
import heapq
import json
from array import array
import math

from . import quick
from .camera import Camera
from .site import SETTINGS, fitted
from .walk import model, nearest, outline


@functools.lru_cache(maxsize=4096)  # those of a plan and of what it was: a change works out again only the lines it touches
def _along(P, m, st, w, h):
    f, near = lambda v, n: max(0, min(n - 1, int(v / st))), {}
    for (x1, y1), (x2, y2) in zip(P, P[1:]):  # piece by piece: the box of a long line would cover the whole grid
        dx, dy = x2 - x1, y2 - y1
        l = dx * dx + dy * dy or 1
        I = range(f(min(x1, x2) - m, w), f(max(x1, x2) + m, w) + 1)
        for j in range(f(min(y1, y2) - m, h), f(max(y1, y2) + m, h) + 1):
            y = (j + .5) * st
            for i in I:
                x = (i + .5) * st
                q = max(0, min(1, ((x - x1) * dx + (y - y1) * dy) / l))
                d = math.hypot(x - x1 - q * dx, y - y1 - q * dy)
                if d <= m and d < near.get(j * w + i, math.inf):
                    near[j * w + i] = d
    return array("L", near), array("d", near.values())  # a tenth of the memory of the pairs


@functools.lru_cache(maxsize=32)
def _view(camera, eye, around, tall, st, w, h):
    """Where what this camera saw last is kept: [(cells its rays met, what stood on them, what it saw)]."""
    return []


def _merged(bands, a, b):
    """These stretches, in order and apart from one another, with one more."""
    apart = [q for q in bands if q[1] < a or b < q[0]]
    beside = [q for q in bands if not (q[1] < a or b < q[0])]
    return sorted([*apart, (min(a, *(q[0] for q in beside)), max(b, *(q[1] for q in beside))) if beside else (a, b)])


class Ground:
    def __init__(self, site, views=True, heights=None):
        """`views`: what each camera sees too (`seen`, `clear`, `sees`), half of the work; not needed for `hides` nor `standable`.
        `heights`: {id: (underside, top)} above the ground of what the 3D knows (`solid_ai.heights`), the underside 0 for what stands on it."""
        self.site, m = site, model(site)
        self.made, self.places, self.problems = m["made"], m["places"], m["problems"]
        self.set = s = {**SETTINGS, **site.get("settings", {})}
        self.step = st = s["step_m"]
        r = s["person_radius_m"]
        self.w, self.h = math.ceil(site["extent"]["width_m"] / st), math.ceil(site["extent"]["height_m"] / st)
        self.c = bytearray(self.w * self.h)
        self.opaque = bytearray(self.w * self.h)
        # How tall what stands on each cell is: it hides the feet of who is behind, and the whole person when taller.
        self.tall = array("f", bytes(4 * self.w * self.h))
        does = {e["id"]: e for e in site["elements"]}
        # What hides the view is as tall as needed to hide it all, unless it says its height; what is seen past is low.
        heights = heights or {}
        self.over = {}  # and what hangs over each cell, or is the inside of a building: [(underside, top, id)]
        known = lambda o: None if o["see_through"] else heights.get(o["id"])
        low = lambda o: (z := known(o)) is not None and not z[0] and z[1] <= s["person_height_m"]  # who is behind is seen all the same, and it carries no camera
        high = lambda o: known(o)[1] if known(o) else does.get(o["id"], {}).get("height_m", s.get(f'height_{does[o["id"]]["does"]}_m', 0) if o["see_through"] and o["id"] in does else 0 if o["see_through"] else math.inf)

        def hang(cells, o):
            what = (*known(o), o["id"])
            for k in cells:
                self.over.setdefault(k, []).append(what)

        for o in m["objects"]:
            P = o["points"]
            v, grow = (1, 0) if o["kind"] == "step_over" else (2, r)
            up, hides, hangs = high(o), not o["see_through"] and not low(o), known(o) and known(o)[0] > 0
            if hangs:
                hang(self.filled(P), o)
            for k in self.filled(P):
                if self.c[k] < v:
                    self.c[k] = v
                if hangs:
                    continue
                if hides:
                    self.opaque[k] = 1
                if self.tall[k] < up:
                    self.tall[k] = up
            if grow:
                for k, d in self.along(P + P[:1], grow):
                    if d < grow and self.c[k] < v:
                        self.c[k] = v
        solid = bytes(self.c)
        for b in m["barriers"]:
            t = b["thickness_m"] / 2
            v, grow = (1, max(t, st * .75)) if b["kind"] == "step_over" else (2, t + r)
            up, hides, hangs = high(b), not low(b), known(b) and known(b)[0] > 0
            for k, d in self.along(b["points"], max(grow, st)):
                if d < grow and self.c[k] < v:
                    self.c[k] = v
                if not b["see_through"] and d < max(t, st * .75):  # a mesh hides nothing, however tall
                    if hangs:
                        hang((k,), b)
                        continue
                    if hides:
                        self.opaque[k] = 1
                    self.tall[k] = max(self.tall[k], up)
            if known(b) and does[b["id"]]["does"] == "enclosed":  # seen over its walls, it has a roof all the same
                hang(self.filled(b["points"][:-1]), b)
        # A passage opens the barriers it crosses, never the objects.
        self.passages = m["passages"]
        self.door = {}
        for j, p in enumerate(self.passages):
            a = math.radians(p["angle_deg"])
            l = max(st, p["width_m"] / 2 - r)
            e = s["passage_depth_m"]
            for k in self.box([(p["x"] - l - e, p["y"] - l - e), (p["x"] + l + e, p["y"] + l + e)], 0):
                x, y = self.xy(k)
                along = (x - p["x"]) * math.cos(a) + (y - p["y"]) * math.sin(a)
                across = -(x - p["x"]) * math.sin(a) + (y - p["y"]) * math.cos(a)
                if abs(along) <= l and abs(across) <= e:
                    self.c[k] = solid[k]
                    if abs(across) <= st:
                        self.door[k] = j
        # What can carry a camera: the lines and the edges of the areas that hide the view, with half their thickness.
        self.beside = {}  # the wall nearest to a place
        self.walls = [(b["points"], b["thickness_m"] / 2) for b in m["barriers"] if not b["see_through"] and not low(b)]
        self.walls += [(o["points"] + o["points"][:1], 0) for o in m["objects"] if not o["see_through"] and not low(o)]
        self._cache = {}
        self.indoors = {p["id"] for p in self.places if p["indoors"]}
        # Who goes in a home, or away through a gate to a space beyond the grounds, is no longer followed.
        self.homes = {p["id"] for p in self.places if p.get("home") or p.get("away")}
        self.away = {p["id"] for p in self.places if p.get("away")}  # beyond the grounds: seen there, a person left
        self.tells = {}  # for each camera, the spaces beyond the grounds it can tell of: those it sees a gate to
        # Where what stands comes and goes (parked cars), and a little around: people come and leave with it.
        self.parked = {}
        for e in site["elements"]:
            if e["does"] == "movable":
                P = outline(e["shape"])
                self.parked.update({k: e["id"] for k in self.filled(P)})
                self.parked.update({k: e["id"] for k, _ in self.along(P + P[:1], s["vehicle_reach_m"])})
        self._zones()
        if views:
            self._views()

    def xy(self, k):
        return (k % self.w + .5) * self.step, (k // self.w + .5) * self.step

    def at(self, x, y):
        """Cell of a point, or -1 outside the site."""
        i, j = int(x // self.step), int(y // self.step)
        return j * self.w + i if 0 <= i < self.w and 0 <= j < self.h else -1

    def box(self, P, m):
        X, Y = [p[0] for p in P], [p[1] for p in P]
        f = lambda v, n: max(0, min(n - 1, int(v / self.step)))
        for j in range(f(min(Y) - m, self.h), f(max(Y) + m, self.h) + 1):
            for i in range(f(min(X) - m, self.w), f(max(X) + m, self.w) + 1):
                yield j * self.w + i

    def filled(self, P):
        """The cells whose centre is inside a shape, row by row: much faster than asking each cell."""
        st = self.step
        Y = [p[1] for p in P]
        for j in range(max(0, int(min(Y) / st - .5)), min(self.h - 1, int(max(Y) / st)) + 1):
            y = (j + .5) * st
            X = sorted((x2 - x1) * (y - y1) / (y2 - y1) + x1 for (x1, y1), (x2, y2) in zip(P, P[1:] + P[:1]) if (y1 > y) != (y2 > y))
            for x1, x2 in zip(X[::2], X[1::2]):
                yield from range(j * self.w + max(0, math.ceil(x1 / st - .5)), j * self.w + min(self.w - 1, math.ceil(x2 / st - .5) - 1) + 1)

    def along(self, P, m):
        """The cells within a margin of a line, and how far each is from it."""
        return zip(*_along(tuple(map(tuple, P)), m, self.step, self.w, self.h))

    def standable(self, k):
        return 0 <= k < len(self.c) and self.c[k] < 2 and k not in self.door

    def free(self, x, y, reach=2.0, seen_by=None):
        """Closest cell a person can stand on, or None: a measured position is often a little inside a wall.

        seen_by: a camera id. Near a door or a wall, the closest free place can be on the wrong side:
        the closest one this camera really sees is the right one. And closest is counted as that camera errs: little
        across its line of sight, more along it.
        """
        good = lambda k: self.standable(k) and (seen_by is None or seen_by in self.seen.get(k, ()))
        a = self.at(x, y)
        if good(a):
            return a
        # A camera is surer of the direction of a person than of their distance: one pixel is worth that much more
        # along its line of sight as the person is far, in heights of the camera. A place moved along that line
        # counts for that much less than one moved across it.
        ux = uy = 0
        far = 1
        c = next((c for c in self.site["cameras"] if c["id"] == seen_by), None) if seen_by else None
        if c and fitted(c):
            ex, ey = self._eye(c)
            d = math.hypot(x - ex, y - ey)
            if d > 0:
                ux, uy, far = (x - ex) / d, (y - ey) / d, max(1, d / c["height_m"])
        best = None
        for k in self.box([(x, y)], reach):
            if good(k):
                px, py = self.xy(k)
                dx, dy = px - x, py - y
                if math.hypot(dx, dy) <= reach:
                    cost = math.hypot((dx * ux + dy * uy) / far, dx * uy - dy * ux) if far > 1 else math.hypot(dx, dy)
                    if best is None or cost < best[0]:
                        best = cost, k
        return best and best[1]

    def _zones(self):
        """Places separated by passages: doors shut, then flood fill from the point of each place."""
        self.zone = {}
        known = {p["id"] for p in self.problems}
        names = {p["id"]: p["name"] for p in self.places}
        side = self.set["passage_side_m"]
        w, left = self.w, bytearray(v < 2 for v in self.c)  # where one can stand and nobody came yet
        for k in self.door:
            left[k] = 0
        for p in self.places:
            k = self.free(p["x"], p["y"])
            if k is None:
                self.problems.append({"id": p["id"], "en": f"{p['name']}: nowhere to stand in this space", "fr": f"{p['name']} : nulle part où se tenir dans cet espace"})
                continue
            if k in self.zone:
                o = names[self.zone[k]]
                self.problems.append({"id": p["id"], "en": f"{p['name']} is open to {o}: a line has a gap", "fr": f"{p['name']} communique avec {o} : une ligne a un trou"})
                continue
            todo = [k]
            while todo:  # row by row: much faster than cell by cell
                k = todo.pop()
                if not left[k]:
                    continue
                row = k // w * w
                a, b = max(row, left.rfind(0, row, k) + 1), left.find(0, k, row + w)
                b = row + w if b < 0 else b
                left[a:b] = bytes(b - a)
                self.zone.update(dict.fromkeys(range(a, b), p["id"]))
                for up in (-w, w):
                    if 0 <= row + up < len(left):
                        q = left.find(1, a + up, b + up)
                        while q >= 0:  # the start of each stretch beside this one
                            todo.append(q)
                            q = left.find(0, q, b + up)
                            q = q if q < 0 else left.find(1, q, b + up)
        for p in self.passages:
            a = math.radians(p["angle_deg"])
            p["joins"], p["sides"] = [], []
            for s in (-1, 1):
                k = self.free(p["x"] - s * side * math.sin(a), p["y"] + s * side * math.cos(a), .5)
                p["joins"].append(self.zone.get(k))
                p["sides"].append(None if k is None else [round(v, 2) for v in self.xy(k)])
            if self.site["spaces"] and p["id"] not in known and (None in p["joins"] or p["joins"][0] == p["joins"][1]):
                a, b = (names.get(z, "?") for z in p["joins"])
                self.problems.append({"id": p["id"], "en": f"{p['name']} does not join two named spaces: {a} and {b}; this only matters to know where people can walk", "fr": f"{p['name']} ne relie pas deux espaces nommés : {a} et {b} ; cela ne compte que pour savoir où on peut marcher"})

    def _eye(self, c, reach="camera_reach_m", clearance="camera_clearance_m"):
        """Where a camera looks from. Drawn on the wall that carries it, it would look from inside the wall:
        a real one stands out of it, on the side it looks at, and sees along the wall too."""
        out = self.set[clearance]
        if (at := (c["x"], c["y"])) not in self.beside:  # asked again for each thing looked at from one place
            self.beside[at] = min(((*nearest(P, *at), t) for P, t in self.walls), default=(1e9, 0, 0, 0, 0))
        d, x, y, angle, t = self.beside[at]
        if d > self.set[reach]:
            return c["x"], c["y"]
        a, yaw = math.radians(angle), math.radians(c["yaw_deg"])
        side = 1 if -math.sin(a) * math.sin(yaw) - math.cos(a) * math.cos(yaw) >= 0 else -1
        return x - side * math.sin(a) * (t + out), y + side * math.cos(a) * (t + out)

    def _around(self, c):
        """What a camera is in: under a roof by its beams, or in a room. It is a frame or walls there, not a block: it does not hide what this one sees."""
        return {i for at in ((c["x"], c["y"]), self._eye(c)) for low, up, i in self.over.get(self.at(*at), ()) if low < c["height_m"] < up} if self.over else set()

    def _hung(self):
        """The cells something hangs over, for C."""
        if self.over and not hasattr(self, "_marked"):
            marked = array("B", bytes(self.w * self.h))
            for k in self.over:
                marked[k] = 1
            self._marked = marked  # whole at once: several threads may ask
        return self._marked if self.over else None

    def hides(self, c, x, y, z=0):
        """Whether something of the plan stands between a camera and a point at height z: taller, where the line of
        sight passes, than that line. The feet of a person (z = 0) behind a crate are hidden while the person is seen. Answers with
        the place where it stands."""
        cx, cy = c["x"], c["y"]
        # The image is fitted from where the camera is drawn: the line of sight starts there, and is moved out only as
        # far as it takes to clear the wall that carries the camera. A place behind that wall is looked at from in front.
        ox, oy = (e - v for e, v in zip(self._eye(c), (cx, cy)))
        clears = max(1, ((x - cx) * ox + (y - cy) * oy) / (ox * ox + oy * oy or 1))
        d, up = math.hypot(x - cx, y - cy), c["height_m"]
        q, was, around, end = self.step, up, self._around(c), d - 2 * self.set["person_radius_m"]  # what the person stands against does not hide them
        between = lambda k, now, was: any(low < max(was, now) and top > min(was, now) and i not in around for low, top, i in self.over.get(k, ()))
        if quick.LIB:
            return quick.hides((cx, cy, x - cx, y - cy, ox, oy, clears, d, up, z, self.step, end, self.w, self.h), self.tall, self._hung(), between)
        while q < end:
            out = max(0, 1 - q / d * clears)
            px, py = cx + (x - cx) * q / d + ox * out, cy + (y - cy) * q / d + oy * out
            k = self.at(px, py)
            now = up + (z - up) * q / d
            if k >= 0 and (self.tall[k] > now or self.over and between(k, now, was)):
                return px, py
            was = now
            q += self.step * .7
        return False

    def _views(self):
        """The ground on which each fitted camera sees a person: its field, less what something taller than the line
        of sight to their head hides. Behind a low thing the person is seen; behind a wall, not."""
        self.seen = {}
        self.clear = set()  # the ground a camera sees otherwise than through a building (a glazed corner): there, people are not missed
        self.sees = {}
        built = bytearray(len(self.c))  # walls and all
        for e in self.site["elements"]:
            if e["does"] == "enclosed":
                for k in self.filled(outline(e["shape"])):
                    built[k] = 1
        for c in self.site["cameras"]:
            if not fitted(c):
                continue
            around = self._around(c)
            kept = _view(json.dumps(c), self._eye(c), frozenset(around), self.set["person_height_m"], self.step, self.w, self.h)
            read = lambda met: [array("f", map(g.__getitem__, met)) for g in (self.opaque, self.tall, built)] + [[self.over.get(k) for k in met] if self.over else None]
            met, was, out = kept[0] if kept else ((), None, None)
            if read(met) != was:  # something changed where it looks
                met, *out = self._seen_by(c, built, around)
                kept[:] = [(met, read(met), out)]
            seen, clear, self.sees[c["id"]] = out
            for k in seen:
                self.seen.setdefault(k, set()).add(c["id"])
            self.clear.update(clear)
            if not seen:
                L = self._before(c, around)
                who, many = ", ".join(e["name"] for e in L), len(L) > 1
                self.problems.append({"id": c["id"], "en": f"{c['name']} sees nothing: {who} {'hide' if many else 'hides'} its view", "fr": f"{c['name']} ne voit rien : {who} {'cachent' if many else 'cache'} sa vue", "with": L[0]["id"]} if L else
                                     {"id": c["id"], "en": f"{c['name']} sees nothing of the plan: see where it is and which way it looks", "fr": f"{c['name']} ne voit rien du plan : voir où elle est et de quel côté elle regarde"})
        for p in self.passages:
            p["seen_by"] = sorted(set().union(*(self.seen.get(self.at(*q), set()) for q in p["sides"] if q)))
            for cam in p["seen_by"]:
                self.tells.setdefault(cam, set()).update(self.away & set(p["joins"]))

    def _before(self, c, around, most=3):
        """The elements a camera that sees nothing meets first, those before most of its view at the head."""
        (x, y), half, first = self._eye(c), Camera(c).field_deg / 2, {}
        for d in range(int(-half), int(half) + 1):
            a, q = math.radians(c["yaw_deg"] + d), self.step * .7
            while q < c["range_m"] and (k := self.at(x + math.sin(a) * q, y - math.cos(a) * q)) >= 0:
                if self.opaque[k] or self.tall[k] >= c["height_m"] or any(i not in around for _, _, i in self.over.get(k, ())):
                    first[k] = first.get(k, 0) + 1
                    break
                q += self.step * .7
        found = []
        for e in self.site["elements"]:
            if self.made[e["id"]]["kind"] != "free" and e["id"] not in around:
                P, line = outline(e["shape"]), e["does"] == "line"
                on = {k for k, d in self.along(P if line else P + P[:1], self.step) if d < max(e.get("thickness_m", self.set["line_thickness_m"]) / 2, self.step * .75)} if line or e["does"] == "enclosed" else set(self.filled(P))
                if (n := sum(v for k, v in first.items() if k in on)) and (not self.made[e["id"]]["see_through"] or e.get("height_m", 0) >= c["height_m"]):
                    found.append((-n, len(found), e))
        return [e for *_, e in sorted(found)[:most]]

    def _seen_by(self, c, built, around):
        """The cells met by the rays of a camera, those where it sees a person, those it sees otherwise than through a building, and its field."""
        cam = Camera(c)
        half, tall = cam.field_deg / 2, self.set["person_height_m"]
        # In the image: the feet or the head of a person standing there. Under a camera and beside its image, neither.
        shown = lambda p: p is not None and 0 <= p[0] <= cam.W and 0 <= p[1] <= cam.H
        inside = {}  # of each cell met: rays a quarter of a degree apart pass many times over the same ones
        met, seen, clear = set(), set(), set()
        x, y = self._eye(c)
        over = c["height_m"] - tall  # how far the camera is above a head
        P = [[round(x, 2), round(y, 2)]]
        for d in range(int(-half * 4), int(half * 4) + 1):
            a = math.radians(c["yaw_deg"] + d / 4)
            s, t, q = math.sin(a), -math.cos(a), self.step * .7
            through = False
            edge, low = None, math.inf  # where the view first stops, for the drawing; the lowest line of sight left open
            bands, last = [], {}  # the lines of sight that what hangs there closes, as how much they go down in a metre; those of each at the step before
            while q < c["range_m"]:
                k = self.at(x + s * q, y + t * q)
                if k < 0:
                    break
                met.add(k)
                through = through or built[k]
                if self.opaque[k]:
                    edge = edge or q
                elif bands and not self._shows(bands, over / q, min(low, c["height_m"] / q)):
                    edge = edge or q
                elif over / q <= low:
                    if k not in inside:
                        inside[k] = shown(cam.project(*self.xy(k))) or shown(cam.project(*self.xy(k), tall))
                    if inside[k]:
                        seen.add(k)
                        if not through:
                            clear.add(k)
                if self.tall[k]:
                    low = min(low, (c["height_m"] - self.tall[k]) / q)
                    if low <= 0:  # as tall as the camera: nothing is seen behind
                        break
                now = {}
                for under, top, i in self.over.get(k, ()) if self.over else ():
                    if i not in around:
                        now[i] = a, b = (c["height_m"] - top) / q, (c["height_m"] - under) / q
                        was = last.get(i, (a, b))  # without a gap from one step to the next, however thin it is
                        bands = _merged(bands, min(a, was[0]), max(b, was[1]))
                last = now
                q += self.step * .7
            if d % 2 == 0:
                q = edge or q
                P.append([round(x + s * q, 2), round(y + t * q, 2)])
        return *(array("L", L) for L in (met, seen, clear)), P

    @staticmethod
    def _shows(bands, head, feet):
        """Whether a part of a person, from the line of sight to their head to the one to their feet, shows between these bands."""
        for a, b in bands:
            if a <= head < b:
                head = b
        return head < feet

    def spread(self, a, shut=(), only=None, limit=1e9, goal=None, known=(), watched=1, closed=()):
        """Distance in metres from a cell to every other one (Dijkstra), and the way back.

        goal: stop once this cell is reached, and look towards it first (A*, bounded by the straight distance):
        the distance and the way to the goal are exact, the other cells are those met on the way.
        known: distances from other cells to every cell (those kept for the doors). The way from n to the goal
        is at least the difference of their distances to any third cell: a much closer bound round a building.
        watched: what a metre in view of a camera counts as, for the way of someone no camera saw meanwhile.
        closed: cells nobody crosses for now (a parked car).
        """
        known = [(K, K[goal]) for K in known if goal in K]
        ahead = (lambda n, g=self.xy(goal): max(0, math.dist(self.xy(n), g), *(abs(K.get(n, kg) - kg) for K, kg in known))) if goal is not None else (lambda n: 0)
        D, P, H, done = {a: 0}, {a: None}, [(ahead(a), 0, a)], set()
        w, o, c = self.w, self.step, self.c
        steps = [(q, o * l) for q, l in ((1, 1), (-1, 1), (w, 1), (-w, 1), (w + 1, 1.4142), (w - 1, 1.4142), (1 - w, 1.4142), (-w - 1, 1.4142))]
        while H:
            f, d, k = heapq.heappop(H)
            if k in done:
                continue
            done.add(k)
            if f > limit or k == goal:
                break
            for q, l in steps:
                n = k + q
                if not 0 <= n < len(c) or abs(n % w - k % w) > 1 or c[n] == 2 or n in done or n in closed:
                    continue
                if l > o and (c[k + (1 if q in (w + 1, 1 - w) else -1)] == 2 or c[k + (w if q > 1 else -w)] == 2):
                    continue  # no cutting corners
                if n in self.door:
                    if self.door[n] in shut:
                        continue
                elif only and self.zone.get(n) not in only:
                    continue
                e = d + l * (self.set["step_over_cost"] if c[n] else 1) * (watched if watched != 1 and n in self.seen else 1)
                if e < D.get(n, 1e9):
                    D[n] = e
                    P[n] = k
                    heapq.heappush(H, (e + ahead(n), e, n))
        if goal not in done:
            D.pop(goal, None)  # met but not reached within the limit
        return D, P

    def _between_cells(self, a, b):
        (x, y), (u, v) = self.xy(a), self.xy(b)
        n = max(1, int(math.hypot(u - x, v - y) / self.step * 4))
        return [self.at(x + (u - x) * i / n, y + (v - y) * i / n) for i in range(n)]

    def _sight(self, a, b, closed=()):
        m = max(self.c[a], self.c[b])
        return all(self.c[k] <= m and k not in self.door and k not in closed for k in self._between_cells(a, b))

    def _line(self, P, b, closed=()):
        """Way back to the start, its useless corners removed."""
        L = [b]
        while P[L[-1]] is not None:
            L.append(P[L[-1]])
        L.reverse()
        out, i = [L[0]], 0
        while i < len(L) - 1:
            j = min(len(L) - 1, i + 400)
            while j > i + 1 and not self._sight(L[i], L[j], closed):
                j = i + max(1, (j - i) * 3 // 4)
            i = j
            out.append(L[i])
        return out

    def _way(self, cells, seconds):
        pts = [self.xy(k) for k in cells]
        full = [k for a, b in zip(cells, cells[1:]) for k in self._between_cells(a, b)]
        length = sum(math.dist(p, q) for p, q in zip(pts, pts[1:]))
        doors = []
        for k in full:
            if k in self.door and doors[-1:] != [self.passages[self.door[k]]["id"]]:
                doors.append(self.passages[self.door[k]]["id"])
        out = {"length_m": round(length, 1), "duration_s": round(length / self.set["walk_speed_m_s"]), "passages": doors,
               "unseen_m": round(length * sum(k not in self.seen for k in full) / max(1, len(full)), 1),
               "steps_over": any(self.c[k] == 1 for k in full), "points": [[round(v, 2) for v in p] for p in pts]}
        if seconds is not None:
            v = length / max(seconds, .1)
            out["speed_m_s"] = round(v, 1)
            out["possible"] = v <= self.set["max_speed_m_s"]
        return out

    def _kept(self, key, make):
        """What depends on the site only is computed once: the distances from each door, the way across it."""
        if key not in self._cache:
            self._cache[key] = make()
        return self._cache[key]

    def between(self, a, b, seconds=None, in_view=False):
        """The shortest way outdoors, and the ways through a building by each pair of doors. The five shortest.
        Outdoors, the way of someone no camera saw meanwhile keeps out of what cameras see (`seen_cost`) when there
        is time for it; in_view: not so, for the way between two places where a camera did see them.

        Indoors the way is a straight guess from door to door: rooms and inner walls are unknown.
        """
        a, b = self.free(*a), self.free(*b)
        if a is None or b is None:
            return []
        IN, H = self.indoors, self.passages
        ok = [j for j, p in enumerate(H) if None not in p["joins"]]
        entry = [j for j in ok if sum(z in IN for z in H[j]["joins"]) == 1]
        side = lambda j, outdoors: self.at(*H[j]["sides"][[z in IN for z in H[j]["joins"]].index(not outdoors)])
        back = lambda L: L[::-1]

        def through(j):  # across one door, from its outdoor side to its indoor side
            D, P = self.spread(side(j, True), [k for k in entry if k != j], limit=3)
            q = side(j, False)
            return self._line(P, q) if q in D else None

        if self.zone.get(a) in IN or self.zone.get(b) in IN:
            Da, Pa = self.spread(a, entry)
            Db, Pb = self.spread(b, entry)
            out = [self._line(Pa, b)] if b in Da else []
            if b not in Da:
                for j in entry:
                    o, i, L = side(j, True), side(j, False), through(j)
                    if L and o in Da and i in Db:
                        out.append(self._line(Pa, o) + L[1:] + back(self._line(Pb, i))[1:])
                    elif L and i in Da and o in Db:
                        out.append(self._line(Pa, i) + back(L)[1:] + back(self._line(Pb, o))[1:])
            return sorted((self._way(L, seconds) for L in out), key=lambda w: w["length_m"])[:5]
        # Through a building: by the distances kept for each door, the lines being drawn for the shortest only.
        outside = lambda j: self._kept(("out", j), lambda: self.spread(side(j, True), entry))
        inside_ = lambda j: self._kept(("in", j), lambda: self.spread(side(j, False), entry, IN))
        across = lambda j: self._kept(("across", j), lambda: through(j))
        D, P = self.spread(a, entry, goal=b, known=[outside(j)[0] for j in entry])
        out = [self._line(P, b)] if b in D else []
        if out and not in_view and self.set["seen_cost"] != 1:
            # No camera saw them meanwhile: the way that keeps out of view is the likely one, when there is time for it.
            _, Q = self.spread(a, entry, goal=b, known=[outside(j)[0] for j in entry], watched=self.set["seen_cost"])
            hidden = self._way(self._line(Q, b), seconds)
            if hidden.get("possible", True):
                out = [self._line(Q, b)]
        pairs = []
        for j in entry:
            if a not in outside(j)[0] or not across(j):
                continue
            for k in entry:
                if k != j and side(k, False) in inside_(j)[0] and b in outside(k)[0] and across(k):
                    pairs.append((outside(j)[0][a] + inside_(j)[0][side(k, False)] + outside(k)[0][b], j, k))
        for _, j, k in sorted(pairs)[:4]:
            out.append(back(self._line(outside(j)[1], a)) + across(j)[1:] + self._line(inside_(j)[1], side(k, False))[1:] + back(across(k))[1:] + self._line(outside(k)[1], b)[1:])
        return sorted((self._way(L, seconds) for L in out), key=lambda w: w["length_m"])[:5]

    def around(self, a, b, closed, longer):
        """The points of the way from a to b that keeps off some cells, outdoors, or None when it is `longer` than straight by more than that."""
        p, q = self.free(*a), self.free(*b)
        if p is None or q is None:
            return None
        closed = closed - {p, q}
        indoors = [j for j, h in enumerate(self.passages) if self.indoors & set(h["joins"])]
        D, P = self.spread(p, indoors, limit=math.dist(a, b) + longer, goal=q, closed=closed)
        return [self.xy(k) for k in self._line(P, q, closed)] if q in D else None

    def lost(self, a, seconds):
        """Doors and gates within reach of someone no longer seen, closest first. distance_m: along the ground, to
        the ground in front of the door (`passage_side_m` from it); door_m: straight to the door itself. clear_m: how
        much of that way is on ground a camera sees well; hidden: none sees well the ground in front of the door."""
        x, y = a
        a = self.free(*a)
        if a is None:
            return []
        D, back = self.spread(a, range(len(self.passages)), limit=seconds * self.set["max_speed_m_s"])
        out = []
        for p in self.passages:
            d = [D[self.at(*q)] for q in p["sides"] if q and self.at(*q) in D]
            if d:
                k = front = min((self.at(*q) for q in p["sides"] if q and self.at(*q) in D), key=D.get)
                clear = 0
                while back[k] is not None:
                    clear += (D[k] - D[back[k]]) * (k in self.clear)
                    k = back[k]
                out.append({"id": p["id"], "name": p["name"], "to": next((z for z in p["joins"] if z != self.zone.get(a)), None),
                            "distance_m": round(min(d), 1), "door_m": round(math.hypot(x - p["x"], y - p["y"]), 1), "clear_m": round(clear, 1), "hidden": front not in self.clear, "duration_s": round(min(d) / self.set["walk_speed_m_s"]), "seen_by": p["seen_by"]})
        return sorted(out, key=lambda p: p["distance_m"])
