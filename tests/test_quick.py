"""What beside.py draws in Python and what quick.c draws are the same to the byte."""
import array
import math
import random
import struct
import unittest
import unittest.mock

from photo_to_plan import beside, photos, quick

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
            fast = beside.seen(parts, *a, **k)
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
