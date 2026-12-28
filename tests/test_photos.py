import json
import math
import os
import random
import tempfile
import unittest

from photo_to_plan import photos
from photo_to_plan.camera import Camera

# A photo taken on foot on an invented ground, by a wide lens held a little askew.
TAKEN = {"x": 5, "y": 14, "image": [2000, 1500], "yaw_deg": 40, "pitch_deg": 17, "focal_px": 1400, "height_m": 1.7, "roll_deg": 2, "distortion": -.1}
SHARED = [(6, 9), (9, 9.5), (8, 6), (11, 7.5), (12, 11), (7.5, 11)]
ADDED = [(9, 11), (10, 6), (7, 7)]


def clicks(P, rnd, off=1):
    eye = Camera(TAKEN)
    return [[v + rnd.gauss(0, off) for v in eye.project(*p)] for p in P]


def straight(a, b, rnd, n=5):
    return clicks([tuple(p + (q - p) * i / (n - 1) for p, q in zip(a, b)) for i in range(n)], rnd)


def photo(seed=1, off=1, **more):
    rnd = random.Random(seed)
    return {"id": "p", "name": "P", "image": TAKEN["image"], "points": [{"image": u, "ground": list(g)} for u, g in zip(clicks(SHARED, rnd, off), SHARED)],
            "lines": [straight((6, 9), (9, 9.5), rnd), straight((8, 6), (11, 7.5), rnd), straight((7.5, 11), (12, 11), rnd)],
            "uprights": [straight((6, 9, 0), (6, 9, 2.4), rnd), straight((11, 7.5, 0), (11, 7.5, 2.4), rnd, 3)], **more}


class LocateTest(unittest.TestCase):
    def far(self, found, P=ADDED):
        eye, true = photos.eye(found), Camera(TAKEN)
        return max(math.dist(eye.ground(*true.project(*p))[:2], p) for p in P)

    def test_a_photo_finds_where_it_was_taken_from_without_a_first_guess(self):
        for seed in (1, 2, 3):
            found = photos.locate(photo(seed))["photo"]
            self.assertLess(math.dist((found["x"], found["y"]), (5, 14)), .4)
            self.assertLess(self.far(found), .15)

    def test_straight_things_give_the_bend_of_the_lens(self):
        self.assertAlmostEqual(photos.locate(photo())["photo"]["distortion"], -.1, delta=.03)

    def test_a_point_clicked_wrong_is_named_and_does_not_carry_the_rest(self):
        p = photo()
        p["points"][3]["ground"] = [11, 9.5]  # two metres off
        r = photos.locate(p)
        self.assertEqual(r["doubt"], 3)
        self.assertGreater(r["gaps_m"][3], 1)
        self.assertLess(self.far(r["photo"]), .5)
        self.assertIsNone(photos.locate(photo())["doubt"])

    def test_the_margin_told_holds_the_error_made(self):
        eye, held = Camera(TAKEN), 0
        for seed in range(4):
            r = photos.locate(photo(seed))
            for p in ADDED:
                uv = eye.project(*p)
                held += math.dist(photos.eye(r["photo"]).ground(*uv)[:2], p) <= 2 * photos.margin(r["photo"], uv, r["spread"])
        self.assertGreaterEqual(held, 10)  # of 12

    def test_a_view_from_above_is_turned_scaled_and_moved(self):
        true = {"view": "above", "image": [1000, 800], "x": 12, "y": 7, "metres_px": .025, "turn_deg": 30}
        P = [(5, 5), (15, 6), (12, 12)]
        found = photos.locate({"id": "a", "name": "A", "view": "above", "image": [1000, 800], "points": [{"image": list(photos.eye(true).project(*p)), "ground": list(p)} for p in P]})
        for k in ("x", "y", "metres_px", "turn_deg"):
            self.assertAlmostEqual(found["photo"][k], true[k], places=3)
        self.assertLess(max(found["gaps_m"]), .01)

    def test_too_few_points_are_refused(self):
        with self.assertRaises(ValueError):
            photos.locate(photo(points=[]))
        with self.assertRaises(ValueError):  # all in one place: any scale would do
            photos.locate({"id": "a", "name": "A", "view": "above", "image": [10, 10], "points": [{"image": [1, 1], "ground": [1, 1]}, {"image": [1, 1], "ground": [2, 2]}]})


class LayTest(unittest.TestCase):
    def test_the_net_tells_the_pixel_of_each_place_and_stops_where_the_photo_is_too_vague(self):
        low = {**TAKEN, "id": "p", "name": "p", "height_m": -.3}  # where the ground falls, below the zero of the plan
        self.assertEqual(photos.errors([low]), [])
        self.assertTrue(photos.lay(low, {"width_m": 30, "height_m": 20}, height=lambda x, y: -2))
        there = [{"id": f"m{k}", "name": f"m{k}", "x": x, "y": y, "z": -2} for k, (x, y) in enumerate(((5, 14), (9, 10), (12, 6)))]
        self.assertAlmostEqual(photos.spots(low, [[1000, 1000]], there)[0][2], photos.spots({**low, "height_m": 1.7}, [[1000, 1000]])[0][2], places=2)
        net = photos.lay(TAKEN, {"width_m": 30, "height_m": 20})
        i, j = round((9 - net["x"]) / net["step_m"]), round((9 - net["y"]) / net["step_m"])
        node = net["nodes"][j * net["w"] + i]
        want = Camera(TAKEN).project(net["x"] + i * net["step_m"], net["y"] + j * net["step_m"])
        self.assertLess(math.dist(node[:2], want), .2)
        self.assertEqual(node[2], 1)
        self.assertIsNone(net["nodes"][round((19 - net["y"]) / net["step_m"]) * net["w"]])  # behind the camera
        self.assertEqual(len(net["nodes"]), net["w"] * net["h"])


class FileTest(unittest.TestCase):
    def test_kept_beside_the_site_file_and_refused_when_unreadable(self):
        with tempfile.TemporaryDirectory() as d:
            site = os.path.join(d, "site.json")
            self.assertEqual(photos.load(site), [])
            photos.save(site, [photo()])
            self.assertEqual(photos.load(site), [photo()])
            self.assertEqual(os.listdir(d), ["site.photos"])
            for wrong in ([{**photo(), "id": "../x"}], [{**photo(), "more": 1}], [photo(), photo()], [{**photo(), "lines": [[[1, 1], [2, 2]]]}], [{**photo(), "uprights": [[[1, 1], [2, 2]]]}], "x", [{**photo(), "opacity": 2}]):
                with self.assertRaises(ValueError):
                    photos.save(site, wrong)
            json.dumps(photos.load(site))

    def test_the_lens_comes_before_the_place_and_the_place_before_the_drawing(self):
        site, laid = {"elements": []}, {**dict.fromkeys(photos.FOUND, 1)}
        a, b, sky = {"id": "a"}, {"id": "b", "settled": True}, {"id": "sky", "view": "above"}
        step = lambda *P, site=site: (lambda s: s and (s["do"], s["photos"]))(photos.step(list(P), site))
        self.assertIsNone(step())
        self.assertIsNone(step(sky))  # seen from above: no lens to look at
        self.assertEqual(step(a, b, sky), ("lens", ["a"]))
        self.assertEqual(photos.step([a], site, pillow=False)["do"], "place")
        for known in ({"settled": True}, {"was": {}}, {"lens": "cylinder"}, {"cropped": True}):
            self.assertEqual(step({**a, **known}, b), ("place", ["a", "b"]))
        self.assertEqual(step({**a, "settled": False, **laid}), ("lens", ["a"]))  # used, and its lens still not known
        self.assertEqual(step({**a, **laid}, b), ("draw", []))  # laid by an older version; b is not clicked in
        self.assertEqual(step({**a, **laid}, {**b, "marks": [{"mark": "m", "image": [1, 1]}]}), ("place", ["b"]))
        self.assertIsNone(step({**a, **laid}, site={"elements": [{}]}))


if __name__ == "__main__":
    unittest.main()
