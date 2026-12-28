import io
import json
import math
import os
import random
import tempfile
import unittest

from photo_to_plan import lens, photos

try:
    from PIL import Image, ImageDraw, ImageFilter
except ImportError:
    Image = None

W, H = 1400, 1050
LENSES = {"bent": (-.2, 0), "cylinder": (0, W / 1.6), "fisheye": (0, -W / 1.8)}


def scene():
    """An invented yard: walls, rails and slabs, straight; a path and shrubs, curved."""
    rnd = random.Random(3)
    im = Image.new("RGB", (W, H), (150, 170, 140))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, W, 330), fill=(190, 205, 220))
    d.polygon([(90, 260), (640, 200), (640, 620), (90, 690)], fill=(200, 180, 150))
    d.polygon([(640, 200), (960, 280), (960, 580), (640, 620)], fill=(150, 130, 105))
    d.polygon([(40, 270), (660, 190), (560, 90), (170, 130)], fill=(120, 60, 50))
    for x in (180, 330, 480):
        d.rectangle((x, 330, x + 80, 470), fill=(70, 80, 95))
    for n in range(7):
        d.line((990 + 65 * n, 330 + 12 * n, 985 + 68 * n, 640 + 26 * n), fill=(90, 70, 50), width=9)
    d.line((960, 350, W, 430), fill=(95, 75, 55), width=12)
    d.line((960, 560, W, 720), fill=(95, 75, 55), width=12)
    d.polygon([(0, 1000), (900, 790), (W, 900), (W, 1010), (880, 880), (0, H)], fill=(190, 190, 185))
    d.arc((200, 650, 1100, 1300), 180, 300, fill=(120, 100, 80), width=14)
    for _ in range(25):
        x, y, r = rnd.randrange(W), rnd.randrange(700, H), rnd.randrange(8, 40)
        d.ellipse((x, y, x + r, y + r), fill=(60 + rnd.randrange(50), 110, 60))
    return im.filter(ImageFilter.GaussianBlur(1))


def through(im, by, back=None):
    """What a camera with this lens would have drawn. `back`: another lens than those the tool knows."""
    bend, tube = by or (0, 0)
    back = back or (lambda u, v: lens.unbent(u, v, bend, W, tube))
    n, X, Y = 60, [round(W * i / 60) for i in range(61)], [round(H * i / 60) for i in range(61)]
    far = [back(u, v) for u, v in ((W / 2, 0), (0, H / 2), (W / 2, H / 2))]
    k = min(1, W / 2 / max(abs(p[0]) for p in far), H / 2 / max(abs(p[1]) for p in far))  # the scene fills the image
    see = lambda x, y: (lambda q: (W / 2 + q[0] * k, H / 2 + q[1] * k))(back(x - W / 2, y - H / 2))
    return im.transform((W, H), Image.MESH, [((X[i], Y[j], X[i + 1], Y[j + 1]), (*see(X[i], Y[j]), *see(X[i], Y[j + 1]), *see(X[i + 1], Y[j + 1]), *see(X[i + 1], Y[j]))) for i in range(n) for j in range(n)], Image.BICUBIC)


@unittest.skipIf(Image is None, "Pillow is not installed")
class LensTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.flat = scene()
        cls.seen = {k: through(cls.flat, v) for k, v in LENSES.items()}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = tmp.name

    def photo(self, name, im, **more):
        im.save(os.path.join(self.folder, name), "JPEG", quality=95)
        return {"id": name, "name": name, "image": list(im.size), "points": [], **more}

    def off(self, r, true):
        found = r.get("distortion", 0), lens.curve(r.get("lens"), r.get("focal_px", 0))
        return lens.apart(true, found, (W, H))

    def test_the_lens_is_found_from_what_the_image_shows(self):
        for k, im in self.seen.items():
            r = lens.find(lens.edges(im), (W, H))
            self.assertTrue(r["known"], (k, r))
            self.assertLess(self.off(r, LENSES[k]), .012, (k, r))
            self.assertGreater(r["bent_px"], 3 * r["left_px"], (k, r))

    def test_the_same_edge_seen_many_times_tells_no_more_than_once(self):
        bow = lambda x: [(x + 60 * (1 - (y / 500) ** 2), 525 + y) for y in range(-500, 501, 100)]  # a bent window post, its glass, its frame
        self.assertTrue(len({*lens._things([(bow(x), 1) for x in (100, 112, 124, 136)], W)}) == 1)
        self.assertFalse(lens.find([bow(x) for x in (100, 112, 124, 136)], (W, H))["known"])

    def test_a_straight_image_is_left_as_it_is(self):
        c = self.photo("a", self.flat, marks=[{"mark": "m", "image": [90, 690]}])
        with open(os.path.join(self.folder, "a"), "rb") as f:
            before = f.read()
        r = lens.settle(self.folder, [c], c)
        self.assertFalse(r["corrected"], r)
        with open(os.path.join(self.folder, "a"), "rb") as f:
            self.assertEqual(f.read(), before)
        self.assertEqual(c["marks"][0]["image"], [90, 690])

    def test_an_image_that_shows_nothing_straight_is_not_guessed(self):
        c = self.photo("a", self.bare())
        r = lens.settle(self.folder, [c], c)
        self.assertFalse(r["settled"] or r["corrected"], r)

    def test_set_right_with_its_clicks_and_back(self):
        c = self.photo("a", self.seen["cylinder"], device="cam", marks=[{"mark": "m", "image": [300.0, 250.0]}])
        o = self.photo("b", self.seen["cylinder"], device="cam")
        other = self.photo("c", self.flat, device="phone")
        r = lens.settle(self.folder, [c, o, other], c)
        self.assertTrue(r["settled"] and r["corrected"], r)
        self.assertEqual(r["with"], ["b"])
        self.assertIn("was", o)
        self.assertNotIn("was", other)
        with Image.open(os.path.join(self.folder, "a")) as im:
            self.assertEqual(list(im.size), c["image"])
            left = lens.find(lens.edges(im.convert("RGB")), im.size)
        self.assertLess(lens.apart((0, 0), (left.get("distortion", 0), lens.curve(left.get("lens"), left.get("focal_px", 0))), c["image"]), .012, left)
        self.assertNotEqual(c["marks"][0]["image"], [300, 250])
        self.assertAlmostEqual(c["known"]["focal_px"][0] / (W / 1.6), 1, delta=.08)  # the radius of the cylinder is the focal length
        self.assertEqual(photos.errors([c, o, other]), [])
        lens.settle(self.folder, [c, o, other], c, {"undo": True})
        self.assertLess(math.dist(c["marks"][0]["image"], [300, 250]), .05)
        self.assertEqual(c["image"], [W, H])
        self.assertNotIn("was", c)
        self.assertEqual(os.listdir(self.folder).count("a.asis"), 0)

    def test_a_kind_of_lens_that_is_told_stands_when_nothing_shows_how_strong_it_is(self):
        im = Image.new("RGB", (W, H), (90, 120, 80))
        c, o = self.photo("a", im, device="cam"), self.photo("b", im, device="cam")
        self.assertFalse(lens.settle(self.folder, [c, o], c)["settled"])
        self.assertIs(c["settled"], False)
        r = lens.settle(self.folder, [c, o], c, {"kind": "cylinder"})
        self.assertEqual((r["settled"], r["corrected"], r["told"]), (True, False, "cylinder"))
        self.assertEqual([(q["lens"], q["settled"], "was" in q) for q in (c, o)], [("cylinder", True, False)] * 2)
        self.assertEqual(photos.errors([c, o]), [])
        late = self.photo("c", im, device="cam")  # one more of this device: not taken for ordinary
        self.assertEqual((lens.settle(self.folder, [c, o, late], late)["told"], late["lens"]), ("cylinder", "cylinder"))
        lens.settle(self.folder, [c, o], c, {"undo": True})
        self.assertFalse({"lens", "settled"} & set(c))
        self.assertNotIn("settled", o)  # back as taken too: it tells nothing of the lens they share

    def bare(self):
        """An image of the same camera, that shows nothing straight."""
        im = Image.new("RGB", (W, H), (90, 120, 80))
        d, rnd = ImageDraw.Draw(im), random.Random(1)
        for _ in range(200):
            x, y, r = rnd.randrange(W), rnd.randrange(H), rnd.randrange(20, 90)
            d.ellipse((x, y, x + r, y + r), fill=tuple(rnd.randrange(40, 160) for _ in range(3)))
        return im

    def test_a_photo_added_takes_the_lens_its_device_already_has(self):
        for kind, was in (("bent", {"image": [W, H], "distortion": -.2}), ("flat", None)):
            a = self.photo("a", self.bare(), device="cam")
            if was:  # told by hand: the edges alone do not give it
                lens.apply(self.folder, a, (-.2, 0))
            a["settled"] = True
            c = self.photo("b", self.bare(), device="cam")
            r = lens.settle(self.folder, [a, c], c)
            self.assertTrue(r["settled"] and a["settled"] and c["settled"], (kind, r))
            self.assertEqual((a.get("was"), c.get("was"), r["distortion"]), (was, was, was["distortion"] if was else 0), kind)

    def test_a_stored_photo_that_says_how_it_was_held_is_set_right_like_an_upright_one(self):
        e = Image.Exif()
        e[0x112] = 6
        got = []
        for name, im, more in (("a", self.seen["bent"], {}), ("b", self.seen["bent"].transpose(Image.ROTATE_90), {"exif": e})):
            path = os.path.join(self.folder, name)
            im.save(path, "PNG", **more)
            c = {"id": name, "name": name, "image": [W, H], "points": [], "marks": [{"mark": "m", "image": [300.0, 250.0]}]}
            r = lens.settle(self.folder, [c], c)
            self.assertTrue(r["corrected"], r)
            with Image.open(path) as f:
                self.assertEqual(list(f.size), c["image"])
                got.append((c["marks"], c["image"], r["found"], f.convert("RGB").tobytes()))
            lens.settle(self.folder, [c], c, {"undo": True})
            self.assertEqual(c["image"], [W, H])
            self.assertLess(math.dist(c["marks"][0]["image"], [300, 250]), .05)
        self.assertEqual(*got)

    def test_a_bend_the_lines_do_not_settle_is_not_given(self):
        rnd = random.Random(4)  # clicked by hand, to a pixel, on two short things in the middle of a straight image
        lines = [[[x + rnd.gauss(0, 1), y + (x - 600) / 9 + rnd.gauss(0, 1)] for x in range(600, 860, 40)] for y in (480, 560)]
        self.assertEqual(lens.straighten(lines, [W, H])["distortion"], 0)

    def test_a_camera_drawn_on_a_cylinder_is_not_bent_twice(self):
        focal = W / 1.6
        line = [[v + m for v, m in zip(lens.bent(x - W / 2, 380 - H / 2, 0, W, focal), (W / 2, H / 2))] for x in range(-300, 1700, 200)]
        r = lens.straighten([line], [W, H], "cylinder", focal)
        self.assertEqual(r["distortion"], 0)
        self.assertGreater(r["bend_px"], 5)
        self.assertLess(r["left_px"], .1)

    def test_an_edge_is_followed_from_its_two_ends(self):
        im, by = self.seen["bent"], LENSES["bent"]
        far = [lens.unbent(u, v, *by[:1], W, by[1]) for u, v in ((W / 2, 0), (0, H / 2), (W / 2, H / 2))]
        k = min(1, W / 2 / max(abs(p[0]) for p in far), H / 2 / max(abs(p[1]) for p in far))
        put = lambda x, y: [v + m for v, m in zip(lens.bent((x - W / 2) / k, (y - H / 2) / k, by[0], W), (W / 2, H / 2))]
        a, b = (90, 690), (640, 620)  # the foot of the wall
        L = lens.trace(im, [[v + 6 for v in put(*a)], [v - 5 for v in put(*b)]])
        self.assertGreater(len(L), 15)
        line = [put(a[0] + (b[0] - a[0]) * t / 400, a[1] + (b[1] - a[1]) * t / 400) for t in range(401)]
        self.assertLess(sorted(min(math.dist(p, q) for q in line) for p in L)[len(L) // 2], 1)
        with self.assertRaises(ValueError):
            lens.trace(Image.new("RGB", (W, H)), [[100, 100], [900, 200]])

    def test_a_lens_that_is_none_of_those_known_is_not_set_right_with_confidence(self):
        def back(u, v):  # it bows one way in the middle, the other way at the edges
            r = x = math.hypot(u, v) / (W / 2)
            for _ in range(30 if r else 0):
                x -= (x * (1 - .25 * x ** 2 + .06 * x ** 4) - r) / (1 - .75 * x ** 2 + .3 * x ** 4)
            return (u * x / r, v * x / r) if r else (u, v)
        r = lens.find(lens.edges(through(self.flat, None, back)), (W, H))
        self.assertTrue(r["odd"] and not r["known"], r)

    def test_a_poor_image_says_what_a_click_in_it_is_worth(self):
        for im, least in ((self.flat, None), (self.flat.filter(ImageFilter.GaussianBlur(3)), 2), (self.flat.resize((600, 450)), 1)):
            c = self.photo("a", im)
            r = lens.settle(self.folder, [c], c)
            self.assertTrue(r["click_px"] >= least if least else "click_px" not in r, r)
        for size in ((1, 1), (6, 6), (3000, 4)):  # an icon among the photos of a folder
            c = self.photo("a", self.flat.resize(size))
            self.assertFalse(lens.settle(self.folder, [c], c)["settled"])

    def test_what_a_phone_writes_is_read_and_not_kept(self):
        e = Image.Exif()
        e[0x10F], e[0x110], e[0x112] = "Maker", "One", 6  # held upright
        e.get_ifd(0x8769)[0xA405] = 26
        f = io.BytesIO()
        self.flat.save(f, "JPEG", exif=e, comment=b"Maker at home", xmp=b"<x>Maker</x>")
        im, told = lens.read(io.BytesIO(f.getvalue()))
        self.assertEqual(im.size, (H, W))
        self.assertAlmostEqual(told["known"]["focal_px"][0], 26 / 43.27 * math.hypot(W, H), delta=1)
        self.assertEqual(told["device"], "Maker One (26)")
        g = io.BytesIO()
        lens.redrawn(im, (-.1, 0)).save(g, "JPEG")
        im.save(g, "JPEG")
        self.assertNotIn(b"Maker", g.getvalue())


if __name__ == "__main__":
    unittest.main()
