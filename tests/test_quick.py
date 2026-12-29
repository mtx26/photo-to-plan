"""What beside.py, net.py and model.py work out in Python, or walk.py, solid.py and things.py, and the C files, are the same to the last bit."""
import array
import contextlib
import inspect
import itertools
import math
import random
import re
import struct
import unittest
import unittest.mock

from photo_to_plan import beside, materials, model, net, photos, quick, solid, things, walk
from photo_to_plan import site as sitefile

LENSES = ({}, {"distortion": -.12}, {"distortion": .05}, {"lens": "cylinder"}, {"lens": "fisheye", "distortion": -.03})


def eye(r, **lens):
    return photos.eye({"id": "c", "name": "c", "image": [2000, 1500], "x": r.uniform(-3, 3), "y": r.uniform(-3, 3), "height_m": r.uniform(.5, 4), "yaw_deg": r.uniform(0, 360), "pitch_deg": r.uniform(-5, 40), "roll_deg": r.uniform(-6, 6), "focal_px": 1400, "distortion": 0, **lens})


def box(x, y, z, a, b, c):
    P = [(i, j, k) for i in (x, x + a) for j in (y, y + b) for k in (z, z + c)]
    faces = [t for i, j, k, l in ((0, 1, 3, 2), (4, 5, 7, 6), (0, 1, 5, 4), (2, 3, 7, 6), (0, 2, 6, 4), (1, 3, 7, 5)) for t in ([P[i], P[j], P[k]], [P[i], P[k], P[l]])]
    return faces, [(P[i], P[j]) for i, j in ((0, 1), (0, 2), (0, 4), (1, 3), (1, 5), (2, 3), (2, 6), (3, 7), (4, 5), (4, 6), (5, 7), (6, 7))]


def plan(r):
    """Things all around the eye, some around it: ground in whole metres, walls, panes, water, wires, smooth and doubtful ones, two in the very same place."""
    G = [(x, y, 0) for x in range(-12, 12, 3) for y in range(-12, 12, 3)]
    out = [{"told": {"id": "lawn", "does": "land"}, "look": "grass", "fill": "#60a040", "triangles": [t for x, y, z in G for a, b, c in [((x + 3, y, z), (x + 3, y + 3, z), (x, y + 3, z))] for t in ([(x, y, z), a, b], [(x, y, z), b, c])]}]
    for n in range(40):
        what = r.choice(("wall", "wall", "pane", "water", "wire", "wire", "strip", "none"))
        x, y, z, a, b, c = r.uniform(-9, 9), r.uniform(-9, 9), r.choice((0, 0, r.uniform(-1, 3))), *(r.uniform(.05, 3) for _ in range(3))
        if what in ("wire", "strip"):
            a, b = r.uniform(.001, .02), r.uniform(.001, .02)
        T, L = box(x, y, z, a, b, c)
        if what == "wire" and n % 2:
            L = []
        q = {"look": r.choice(("frame", "wood", "stone", "leaves")), "fill": f"#{r.randrange(1 << 24):06x}", "edge": "#101010", "triangles": T, "lines": L, "thin": {"pane": .3, "water": .7}.get(what, 1), **({"sheet": True} if what == "strip" else {})}
        if n % 5 == 0:
            q["soft"] = [tuple((math.cos(k + i), math.sin(k + i), 0) for i in range(3)) for k in range(len(T))]
        out.append({"told": {"id": None if what == "none" else f"{what} {n}", "state": r.choice((None, "doubtful", "missing", "flat"))}, "painted": [q, {**q, "fill": "#334455", "triangles": T[:4]}]})
    return [*out, {"told": {"id": "nothing"}, "painted": []}]


@unittest.skipUnless(quick.LIB, "the part in Rust is not built")
class Quick(unittest.TestCase):
    def same(self, parts, *a, **k):
        [beside._ready(o) for o in parts]
        with unittest.mock.patch.object(quick, "LIB", None):
            slow = beside.seen(parts, *a, **k)
        with unittest.mock.patch.object(quick, "draw", side_effect=quick.draw) as drew:
            colour, coloured = quick.coloured, []
            with unittest.mock.patch.object(quick, "coloured", side_effect=lambda *a: coloured.append(colour(*a)) or coloured[-1]):
                fast = beside.seen(parts, *a, **k)
        self.assertNotIn(None, coloured)  # none was left to Python
        self.assertEqual(repr(fast), repr(slow))  # the order of what is counted too
        return drew.call_count, fast

    def test_a_rough_look_counts_the_same(self):
        r = random.Random(1)
        for lens in LENSES:
            parts, e, found = plan(r), eye(r, **lens), 0
            for only in ["lawn", "nobody", *(o["told"]["id"] for o in parts[1:8] if o["told"]["id"])]:
                called, (_, _, n) = self.same(parts, e, (400, 300, 1100, 800), only)
                self.assertEqual(called, 1)
                found += n[only]
            self.assertGreater(found, 1000)

    def test_a_picture_is_the_same_to_the_byte(self):
        r, wires = random.Random(2), 0
        for n, lens in enumerate((*LENSES, {}, *LENSES)):
            parts, e = plan(r), eye(r, **lens)
            called, (_, out, count) = self.same(parts, e, (0, 0, 2000, 1500) if n % 2 else (500, 400, 700, 500), across=256)
            self.assertEqual(called, 1)
            self.assertGreater(len(set(zip(*[iter(out)] * 3))), 200)
            wires += sum(k.startswith("wire") for k in count)
        self.assertGreater(wires, 5)

    def test_every_material_has_the_same_colours(self):
        r, layer = random.Random(5), lambda shape, **more: {"shape": shape, "size_m": [.3, .1], "colours": ["#8a7a5c", "#302010", "#c0c8d0"], **({} if shape == "cloud" else {"every_m": [.35, .2]}), **more}
        own = [[layer("round", any_way=True, jitter=.6, vary=.3, rim=.5), layer("line", bend_m=.1, share=.8, turn_deg=30)], [layer("cloud", colours=["#406080"], strength=.6), layer("chip", share=.7, shift=.5)],
               [layer("leaf", any_way=True, jitter=1, turn_deg=-70), layer("box", shift=.5, rim=1)], [layer("box", size_m=[.02, .01], every_m=[.02, .01], colours=["#ffffff", "#000000"])]]
        made = [{"look": n} for n in (*(n for n in quick.LOOKS if n[0] != "="), "unheard of")]
        made += [{"look": "own", "layers": materials.token("own", {"near": "stone", "colour": "#6b6255", "layers": L})} for L in own]
        made += [{"look": "brick", "bricks": ["#a04030", "#803020", "#c06050", "#d0d0c0"]}, {"look": "panel", "strokes": ["#203040", .05]}, *({"look": n, "pieces": [.4, .2, .02, "#908070", "#404040"]} for n in ("setts", "paving"))]
        self.assertLessEqual(set(re.findall(r'"([a-z_]+)"', " ".join(re.findall(r"look (?:==|in) .*", inspect.getsource(beside._made))))), set(quick.LOOKS))  # a new one would be drawn plain
        for q in made:
            parts = []
            for x, y, smooth in ((-2.2, 0, False), (.2, 0, True)):
                T, L = box(x, y, 0, 2, 2, 1.5)
                soft = {"soft": [tuple((math.cos(k + i), math.sin(k + i), .5) for i in range(3)) for k in range(len(T))]} if smooth else {}
                parts.append({"told": {"id": f"thing {x}", "does": r.choice(("land", None)), "state": r.choice((None, "missing", "doubtful"))}, "painted": [{**q, "fill": "#90a060", "turn_deg": 25, "thin": r.choice((1, .4, .7)), "triangles": T, "lines": L, **soft}]})
            for far in (1.5, 4, 30):
                e = photos.eye({"id": "c", "name": "c", "image": [2000, 1500], "x": r.uniform(-1, 1), "y": 2 + far, "height_m": 1.5 + far / 2, "yaw_deg": r.uniform(-10, 10), "pitch_deg": 28, "roll_deg": 3, "focal_px": 1400 * max(1, far / 6), **r.choice(LENSES)})
                with self.subTest(q=q, far=far):
                    self.assertGreater(sum(self.same(parts, e, (0, 0, 2000, 1500), across=128)[1][2].values()), 400)

    def test_colours_that_do_not_hold_together_are_left_to_python(self):
        corners, view = [(-9, -9, 0), (9, -9, 0), (0, 9, 0)], lambda x: photos.eye({"id": "c", "name": "c", "image": [16, 1], "x": x, "y": 0, "height_m": 2, "yaw_deg": 0, "pitch_deg": 90, "roll_deg": 0, "focal_px": 20})

        def draw(paint=("grass", (90, 120, 60), 1, None, 0), at=1, z=.5, way=(0, 0, -1), size=(16, 1), x=0):
            return quick.coloured(view(x), beside.SUN, 20, [*way] * 2, size, [(None, None, beside.SKY, None, 0), ("a", paint, corners, (0, 1, 2), 0)], beside._facing, beside.PALE, (array.array("d", [z] * 48), array.array("i", [at] * 16 + [0] * 32)))
        layers = lambda **more: ("layers", (1, 2, 3), (tuple({**dict(enumerate(materials.packed(materials.token("a", {"near": "stone", "colour": "#6b6255", "layers": [{"shape": "round", "size_m": [.1, .1], "every_m": [.2, .2], "colours": ["#000000"]}]}))[1][0])), **{int(k[1:]): v for k, v in more.items()}}.values()),))
        paint = lambda look: (look, (90, 120, 60), 1, None, 0)
        self.assertEqual([len(draw()), len(draw(paint(layers()))), draw(at=0)], [48, 48, bytes(beside.SKY) * 16])
        for bad in ({"at": 2}, {"at": -1}, {"z": 0}, {"z": math.nan}, {"z": 1e-320}, {"x": 1e18}, {"way": (0, 0, math.nan)}, {"way": (0, 0, 0)}, {"way": (1e200, 0, -1)}, {"size": (15, 1)}, {"size": (0, 1)}, {"paint": ("grass", (math.inf, 0, 0), 1, None, 0)}, {"paint": ("frame", (-300, 0, 0), 1, None, 0)},
                    *({"paint": paint(look)} for look in (("setts", 0, .1, .01, (1, 2, 3), (4, 5, 6)), ("brick", (1, 2, 3)), ("panel", (1, 2, 3, 4), .1), layers(_0=6), layers(_3=0), layers(_4=-1), layers(_9=1e9), layers(_15=4), layers(_15=0), layers(_28=1)))):
            self.assertIsNone(draw(**bad), bad)

    def test_the_root_of_two_squares_is_that_of_python(self):
        r = random.Random(4)
        for _ in range(50000):
            x, y = (r.uniform(-1, 1) * 10 ** r.choice((0, 0, 1, 2, 3, r.uniform(-320, 308))) for _ in "xy")
            self.assertEqual(quick.LIB.quick_hypot(x, y), math.hypot(x, y), (x, y))

    def test_what_does_not_hold_together_is_left_to_python(self):
        r = random.Random(3)
        parts, e, draw = plan(r), eye(r), lambda parts: quick.draw(parts, e, (-1000, -750, .24, 480, 360), (0, 0, .24), (480, 360), beside.CLOSE, math.inf, None, None)
        [beside._ready(o) for o in parts]
        self.assertTrue(draw(parts))
        good = parts[0]["flat"][0]
        n, groups, triangles, lines = struct.unpack("4i", good[:16])
        ints = len(good) - 4 * (4 * groups + 3 * triangles + 2 * lines)
        put = lambda at, v: good[:at] + struct.pack("i", v) + good[at + 4:]
        for bad in (b"", good[:9], good[:-4], good + bytes(8), put(0, -1), put(0, 1 << 30), put(4, 0), put(ints, 3), put(ints, -1), put(ints + 8, 1 << 30), put(ints + 16 * groups, n), put(ints + 16 * groups, -1),
                    good[:16] + array.array("d", [math.nan]).tobytes() + good[24:], good[:208] + array.array("d", [math.inf]).tobytes() + good[216:]):
            self.assertIsNone(draw([{**parts[0], "flat": [bad]}]))
        self.assertIsNone(draw([{"told": {"id": "old"}, "ready": parts[0]["ready"]}]))


def site(r, wrong=math.inf):
    """An adjustment with all that a photo can tell: every lens, a photo cropped, one from above, lines and uprights, tops, sides, a mark behind who looks."""
    true = {f"m{i}": [r.uniform(0, 20), r.uniform(0, 20), 0.0, 1.8] for i in range(14)}
    P = []
    for i, (yaw, more) in enumerate(((0, {}), (90, {"lens": "cylinder"}), (180, {"lens": "fisheye", "distortion": -.03}), (270, {"cropped": True, "centre": [1010, 740]}), (45, {"distortion": .02}))):
        c = {"id": f"p{i}", "name": f"p{i}", "image": [2000, 1500], "device": f"d{i}", "x": 10 - 18 * math.sin(math.radians(yaw)), "y": 10 + 18 * math.cos(math.radians(yaw)), "height_m": 1.6, "yaw_deg": yaw, "pitch_deg": 8, "roll_deg": 2, "focal_px": 1300, "distortion": -.04, **more}
        e, M = photos.eye(c), []
        for k, (x, y, z, top) in true.items():
            for at in (None, "top", "side"):
                if (uv := e.project(x, y, top if at else z)) and r.random() < .7:
                    M.append({"mark": k, "image": [v + r.gauss(0, 60 if r.random() < .05 else 2) for v in uv], **({"at": at} if at else {}), **({"px": 5} if r.random() < .2 else {})})
        P.append({**c, "marks": M, "lines": [[[x, 200 + .1 * x + r.gauss(0, 2)] for x in range(100, 1900, 300)]], "uprights": [[[700 + r.gauss(0, 2), y] for y in range(300, 1300, 200)]]})
    P.append({"id": "sky", "name": "sky", "view": "above", "image": [800, 600], "x": 10, "y": 10, "metres_px": .05, "turn_deg": 12, "marks": [{"mark": k, "image": [400 + 20 * (x - 10), 300 + 20 * (y - 10)]} for k, (x, y, *_) in true.items()]})
    marks = [{"id": k, "name": k, **({"ground": p[:2], "outline": "o", "sure_m": .1} if i < 5 else {})} for i, (k, p) in enumerate(true.items())]
    ties = [{"kind": "tall", "marks": ["m6", "m7"], "metres": 1.8}, {"kind": "apart", "marks": ["m8", "m9"], "metres": math.dist(true["m8"][:2], true["m9"][:2])}, {"kind": "line", "marks": ["m1", "m2", "m3"]}]
    return net.Net(P, marks, ties, {k: [v + r.gauss(0, .3) for v in p] for k, p in true.items()}, {**sitefile.SETTINGS, "heights": None}, wrong)


@unittest.skipUnless(quick.LIB, "the part in Rust is not built")
class Adjust(unittest.TestCase):
    def both(self, work):
        """What this gives in Rust, after a check that Python gives the same and that nothing was left to it."""
        with unittest.mock.patch.object(quick, "LIB", None):
            slow = work()
        with unittest.mock.patch.multiple(net, _factor=None, _inverse=None), unittest.mock.patch.object(net.Net, "_table", None):
            fast = work()
        self.assertEqual(repr(fast), repr(slow))
        return fast

    def test_the_rows_their_table_and_what_they_cost_are_the_same(self):
        r, behind = random.Random(6), 0
        for wrong in (math.inf, 4):
            for _ in range(4):
                n = site(r, wrong)
                n.x[n.where["photo", "p1"] + 3] += r.choice((0, 180))  # turned round: all its marks are behind it
                behind += sum(not d for _, d, _ in n.clicks(n.x))
                for cut in (net.CLOSE, 15):
                    def table():
                        A, g = n._normal(n.x, cut, n._told())
                        return [list(row) for row in (quick.Rows(A) if isinstance(A, array.array) else A)], list(g)
                    self.both(table)
                    self.assertGreater(self.both(lambda: n.cost(n.x, cut)), 0)
        self.assertGreater(behind, 10)

    def test_an_adjustment_its_covariance_and_what_is_left_out_are_the_same(self):
        r = random.Random(7)
        for wrong in (math.inf, 4):
            n = site(r, wrong)
            def all_():
                q = site(random.Random(8), wrong)
                q.run()
                C = q.spread()
                R = [(e, d, q.weight(e, who)) for e, d, who in q.clicks(q.x) if d and who and who[0] == "p2"]
                return q.x, q.low, [list(row) for row in C], net.left_out(R, C, range(len(q.x))), net.left_out(R, C, [3, 1]), net._foreseen(q, C)
            self.assertLess(self.both(all_)[1], n.cost(n.x, net.CLOSE))

    def test_what_does_not_hold_together_is_left_to_python_or_told(self):
        n = site(random.Random(9))
        ints, nums = n._told()
        A, g = n._normal(n.x, 2, (ints, nums))
        known = n.known(n.x)
        table = lambda ints=ints, nums=nums, x=n.x, known=known, rank=n.rank: quick.table(x, (ints, nums), known, 2, math.inf, rank)
        put = lambda a, at, v: a[:at] + array.array(a.typecode, [v]) + a[at + 1:]
        self.assertTrue(table())
        last = len(ints) - 2
        for bad in ({"ints": ints[:-1]}, {"ints": ints[:5]}, {"nums": nums[:-1]}, {"nums": put(nums, 0, math.nan)}, {"x": [math.nan] * len(n.x)}, {"rank": put(n.rank, 0, len(n.x))}, {"rank": put(n.rank, 0, -1)}, {"known": [(0, {len(n.x): 1}, None)]}, {"known": [(math.inf, {0: 1}, None)]},
                    *({"ints": put(ints, at, v)} for at in (2, 3, last) for v in (-1, len(n.x) - 1, 1 << 30)), {"ints": put(ints, 4, -2)}, {"ints": put(ints, 5, -1)}, {"ints": put(ints, 6, 1 << 30)}, {"ints": put(ints, 8, 1 << 30)}, {"ints": put(ints, last + 1, 3)}):
            self.assertIsNone(table(**bad), str(bad)[:80])
        self.assertTrue(quick.step(A, g, 1e-3, n.flat))
        for bad in (n.flat[:-1], n.flat[3:], put(n.flat, 0, 2), put(n.flat, 1, 9), put(n.flat, 2, -1), put(n.flat, 2, 1 << 30), put(n.flat, 3, len(n.x)), put(n.flat, 3, 0)):
            self.assertIsNone(quick.step(A, g, 1e-3, bad))
            self.assertIsNone(quick.spread(A[:], bad, n.rank))
        self.assertRaises(ValueError, quick.step, array.array("d", [-1] * len(A)), g, 1e-3, n.flat)
        self.assertRaises(ValueError, quick.spread, array.array("d", bytes(8 * len(A))), n.flat, n.rank)
        self.assertIsNone(quick.left_out([(1, {len(n.x): 1}, 1)], quick.Rows(A), [0]))
        self.assertIsNone(quick.left_out([(1, {0: math.nan}, 1)], quick.Rows(A), [0]))


@unittest.skipUnless(quick.LIB, "the part in Rust is not built")
class Faces(unittest.TestCase):
    def both(self, work):
        with unittest.mock.patch.object(quick, "LIB", None):
            slow = work()
        with unittest.mock.patch.object(model, "normal", None):  # nothing is left to Python
            fast = work()
        self.assertEqual(repr(fast), repr(slow))
        return fast

    def solids(self, r):
        """Outlines raised, turned any way: convex or not, crossing themselves, with corners in a line, twice in one place or in the middle of two roundings."""
        out = []
        for n in range(30):
            k, cross = r.choice((3, 4, 5, 8, 13, 24)), r.random() < .15
            ring = [(r.uniform(.2, 2) * math.cos(a), r.uniform(.2, 2) * math.sin(a)) for a in (r.uniform(0, 6.283) if cross else 2 * math.pi * i / k for i in range(k))]
            if r.random() < .3:
                ring = [tuple(round(v * 2000) / 2000 for v in p) for p in ring]
            if r.random() < .3:
                ring.insert(1, r.choice((ring[0], tuple((a + b) / 2 for a, b in zip(ring[0], ring[1])))))
            t, z, x = (0, 0, 0) if r.random() < .4 else (r.uniform(0, 6), r.uniform(-1, 3), r.uniform(-50, 50))
            put = lambda p, h: [p[0] * math.cos(t) - h * math.sin(t) + x, p[1], p[0] * math.sin(t) + h * math.cos(t) + z]
            low, high, kind = [put(p, 0) for p in ring], [put(p, .5) for p in ring], r.choice(("curve", "wall"))
            out += [("top", high), ("low", low[::-1]), *((kind, [a, b, c, d]) for a, b, c, d in zip(low, low[1:] + low[:1], high[1:] + high[:1], high))]
        return out

    def test_the_triangles_and_the_lines_of_faces_are_the_same(self):
        r, lines = random.Random(10), 0
        for _ in range(12):
            F = self.solids(r)
            lines += len(self.both(lambda: model._cut(F))[1])
            self.both(lambda: model.edges(F))
        self.assertGreater(lines, 3000)

    def test_the_light_of_smooth_faces_is_the_same(self):
        r = random.Random(11)
        for _ in range(12):
            F = [f for _, f in self.solids(r)]
            self.assertEqual([len(f) for f in F], [len(s) for s in self.both(lambda: model._softened(F))])
        self.assertEqual(self.both(lambda: model._softened([[(0, 0, 0)] * 3])), [[(0.0, 0.0, 0.0)] * 3])

    def test_a_number_is_rounded_as_python_does(self):
        r = random.Random(12)
        for _ in range(400):
            P = [[r.choice((r.uniform(-9, 9), r.randrange(-9999, 9999) / 2000, r.randrange(-9999, 9999) / 20000, r.uniform(-1, 1) * 10 ** r.randrange(12), -1e-5)) for _ in range(3)] for _ in range(4)]
            Q = [[math.nextafter(v, r.choice((-math.inf, math.inf))) for v in p] for p in P]
            self.both(lambda: model.edges([("top", P), ("top", Q), ("wall", P[::-1])]))

    def test_what_a_thing_is_drawn_with_is_the_same_and_what_does_not_hold_together_is_left_to_python(self):
        F = [(k + s, f, look) for (k, f), s, look in zip(self.solids(random.Random(13)), itertools.cycle(("", model.things.SOFT, "")), itertools.cycle(("wood", "stone", "stone")))]
        with unittest.mock.patch.object(quick, "LIB", None):
            slow = model.painting(F)
        self.assertEqual(repr(model.painting(F)), repr(slow))
        for bad in ([], [("top", [])], [("top", [(0, 0, 0), (1, 0, 0)])], [("top", [(0, 0), (1, 0), (1, 1)])], [("top", [(0, 0, 0), (1, 0, 0), (1, math.nan, 0)])], [("top", [(0, 0, 0), (1, 0, 0), (1, math.inf, 0)])]):
            self.assertIsNone(quick.faces(bad))
            self.assertIsNone(quick.soft([f for _, f in bad], .5))


@unittest.skipUnless(quick.LIB, "the part in Rust is not built")
class Places(unittest.TestCase):
    def both(self, work, **left):
        """The same with and without Rust. `left`: {function of Python: its module}, not to be called with it."""
        with unittest.mock.patch.object(quick, "LIB", None):
            slow = work()
        with contextlib.ExitStack() as stack:
            [stack.enter_context(unittest.mock.patch.object(where, name, None)) for name, where in left.items()]
            fast = work()
        self.assertEqual(repr(fast), repr(slow))
        return fast

    def ring(self, r):
        n = r.choice((3, 4, 4, 6, 12, 30))
        P = [(r.uniform(.3, 3) * math.cos(2 * math.pi * i / n), r.uniform(.3, 9) * math.sin(2 * math.pi * i / n)) for i in range(n)]
        return r.choice((P, [tuple(round(v, 1) for v in p) for p in P], [(0, 0), (4, 0), (4, 2), (0, 2)], [(0, 0), (30, 0), (30, .2), (0, .2)], [(0, 0), (4, 0), (4, 4), (2, 4), (2, 2), (0, 2)]))

    def test_the_heart_of_an_outline_is_the_same(self):
        r = random.Random(14)
        core = walk._core.__wrapped__  # not what was kept
        for _ in range(120):
            P, precision = self.ring(r), r.choice((.01, .1))
            self.assertGreaterEqual(self.both(lambda: core(tuple(P), precision), near=walk)[1], 0)
        for flat in (((0, 0), (1, 0), (2, 0)), ((1, 1), (1, 1), (1, 1)), ((0, 0), (1, 1), (0, math.nan))):
            self.assertIsNone(quick.core(flat, .01))
        self.assertEqual(self.both(lambda: core(((1, 1),) * 3, .01)), ((1, 1), 0))

    def test_the_height_of_the_ground_and_its_margin_are_the_same(self):
        r = random.Random(15)
        for n in (1, 2, 7, 60):
            for walls in ([], [((r.uniform(0, 20), r.uniform(0, 20)), (r.uniform(0, 20), r.uniform(0, 20))) for _ in range(12)]):
                P = tuple((r.uniform(0, 20), r.uniform(0, 20), r.uniform(-1, 1) / 4) for _ in range(n))
                P += tuple((*p[:2], p[2] + .1) for p in P[:2])  # two heights in one place: the lowest first
                at = [(round(r.uniform(-2, 22), 2), round(r.uniform(-2, 22), 2)) for _ in range(80)] + [p[:2] for p in P]

                def heights():
                    g, m = solid._ground.__wrapped__(P, tuple(walls), 8), solid._margin.__wrapped__(P, tuple(walls))
                    return [(g(*q), m(*q)) for q in at]
                self.both(heights, _level=solid)
        known = quick.Known([(0, 0, 1)], [((1, -1), (1, 1))])
        self.assertEqual([known.closest(2, 0), known.closest(0, 1), known.closest(0, 0, 0)], [-1, 1, -1])
        self.assertEqual([known.level(math.nan, 0, 8), known.level(0, 0, 8, 0), known.level(0, 0, 99)], [None] * 3)

    def test_a_model_is_put_in_its_outline_the_same(self):
        r, some = random.Random(16), {"parts": [{"box": [1, .4, .7], "turn": [0, 0, 20]}, {"ball": [.5, .5, .5], "at": [.3, 0, .7], "smooth": True}, {"bar": [[0, 0, 0], [0, .2, 1.2]], "r": .05, "look": "metal"}]}
        for _ in range(40):
            P, front = self.ring(r), r.choice((None, 0, 130))
            F = self.both(lambda: things.stood(some, {"form": "points"}, P, .5, r.choice((2,)), lambda x, y: x / 10 - y / 7, "wood", front), _laid=things)
            self.assertEqual(len(F), len(things.built(some)))
        self.assertIsNone(quick.stand([(0, 0, 0), (1, 1, 0)], [(0, 0), (1, 0), (1, 1)], 0, 0, 0, 1, 1, 0, 0, 0, 1, 0, 1, 1, 0, 1))  # flat
        self.assertIsNone(quick.stand([(0, 0), (1, 1)], [(0, 0), (1, 0), (1, 1)], *[0, 0, 0, 1, 1, 1, 0, 0, 1, 0, 1, 1, 0, 1]))


if __name__ == "__main__":
    unittest.main()
