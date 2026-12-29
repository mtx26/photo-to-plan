"""What beside.py draws in Python and what quick.c draws are the same to the byte."""
import array
import inspect
import math
import random
import re
import struct
import unittest
import unittest.mock

from photo_to_plan import beside, materials, photos, quick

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


@unittest.skipUnless(quick.LIB, "quick.c is not built")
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


if __name__ == "__main__":
    unittest.main()
