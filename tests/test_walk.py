import copy
import math
import unittest

from photo_to_plan import site as sitefile
from photo_to_plan.ground import Ground
from photo_to_plan.walk import core, model, touches

SITE = sitefile.load("examples/site.json")


def rect(does, x, y, length, width, angle=0, **more):
    return {"id": "e", "name": "E", "does": does, "look": "wood", "shape": {"form": "rectangle", "x": x, "y": y, "length_m": length, "width_m": width, "angle_deg": angle}, **more}


def site(*elements, **more):
    s = {**copy.deepcopy(sitefile.EMPTY), "extent": {"width_m": 12, "height_m": 12}, "elements": list(elements), **more}
    assert not sitefile.errors(s), sitefile.errors(s)
    return s


class WalkTest(unittest.TestCase):
    def test_what_each_kind_becomes(self):
        made = {i: m["kind"] for i, m in model(SITE)["made"].items()}
        self.assertEqual(made, {"road": "free", "lawn": "free", "path": "free", "parking": "free", "street-fence": "closed", "side-fence": "closed",
                                "house": "outline", "shed": "closed", "bed": "step_over", "pond": "closed", "pergola": "posts"})

    def test_look_never_changes_the_walk(self):
        s = copy.deepcopy(SITE)
        for e in s["elements"]:
            e["look"] = "invisible"
        self.assertEqual(model(s), model(SITE))

    def test_narrow_is_measured_across_whatever_the_shape(self):
        # A quarter of a ring: 6 m wide overall, 0.6 m or 1 m across.
        ring = lambda w: [[r * math.cos(a * math.pi / 24), r * math.sin(a * math.pi / 24)] for r, A in ((6, range(13)), (6 - w, range(12, -1, -1))) for a in A]
        for w, kind in ((.6, "step_over"), (1, "closed")):
            e = {**rect("go_around", 0, 0, 1, 1), "shape": {"form": "points", "points": ring(w)}}
            made = model(site(e))["made"]["e"]
            self.assertEqual(made["kind"], kind)
            self.assertAlmostEqual(made["width_m"], w, 1)

    def test_exactly_one_stride_is_not_narrow(self):
        P = [[1, 1], [5, 1], [5, 1.8], [1, 1.8]]
        for shape in ({"form": "points", "points": P}, rect("ground", 3, 1.4, 4, .8, 30)["shape"]):
            self.assertEqual(model(site({**rect("go_around", 0, 0, 1, 1), "shape": shape}))["made"]["e"]["kind"], "closed")
        s = site(rect("go_around", 3, 3, 4, .8), settings={"stride_m": .9})
        self.assertEqual(model(s)["made"]["e"]["kind"], "step_over")

    def test_core_is_inside_a_concave_shape(self):
        (x, y), r = core([[0, 0], [9, 0], [9, 9], [8, 9], [8, 1], [0, 1]])
        self.assertTrue(8 < x < 9 or 0 < y < 1)
        self.assertGreater(r, .49)

    def test_what_has_a_part_in_a_zone_touches_it(self):
        zone, box = [[0, 0], [10, 0], [10, 10], [0, 10]], lambda x, y, w, h: [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]
        for P, line, said in ((box(2, 2, 1, 1), False, True), (box(-5, -5, 30, 30), False, True), (box(-5, 4, 30, 1), False, True), (box(12, 2, 1, 1), False, False),
                              ([[-5, 5], [15, 5]], True, True), ([[-5, -1], [15, -1]], True, False), ([[-5, -5], [-5, 30], [30, 30]], True, False)):  # the last goes round it, without closing
            self.assertEqual(touches(P, zone, line), said, (P, line))

    def test_a_correction_stays_on_its_element(self):
        for walk, value in (("closed", 2), ("step_over", 1), ("free", 0)):
            for does in ("enclosed", "closed", "go_around", "covered", "ground", "movable"):
                s = site(rect(does, 6, 6, 4, 4, fix={"walk": walk}))
                self.assertEqual(Ground(s).c[Ground(s).at(6, 6)], value, (does, walk))
            line = {**rect("line", 0, 0, 1, 1, fix={"walk": walk}), "shape": {"form": "points", "points": [[0, 6], [12, 6]]}}
            g = Ground(site(line))
            self.assertEqual(g.c[g.at(6, 6)], value, walk)
        self.assertEqual(model(s)["made"]["e"]["auto"], "free")

    def test_one_walks_under_a_covered_area_between_its_posts(self):
        g = Ground(site(rect("covered", 6, 6, 4, 4)))
        self.assertEqual((g.c[g.at(6, 6)], g.c[g.at(6, 4)], g.c[g.at(4, 4)]), (0, 0, 2))

    def test_an_opening_sits_on_the_closest_line_and_takes_its_angle(self):
        house = rect("enclosed", 6, 6, 5, 4, 30)
        a = math.radians(30)
        x, y = 6 + 2.3 * math.sin(a), 6 - 2.3 * math.cos(a)  # 0.3 m outside the upper side
        s = site(house, openings=[{"id": "door", "name": "Door", "x": x, "y": y, "width_m": 1}], spaces=[{"id": "out", "name": "Out", "x": 1, "y": 1}])
        g = Ground(s)
        p = g.passages[0]
        self.assertAlmostEqual(p["angle_deg"] % 180, 30, 3)
        self.assertAlmostEqual(math.dist((p["x"], p["y"]), (6, 6)), 2, 3)
        self.assertEqual(set(p["joins"]), {"out", "e"})
        self.assertEqual(g.problems, [])

    def test_an_opening_far_from_any_line_is_reported_once(self):
        s = copy.deepcopy(SITE)
        s["openings"][0]["y"] = 6
        P = Ground(s).problems
        self.assertEqual([p["id"] for p in P], ["gate"])
        self.assertTrue(P[0]["en"] and P[0]["fr"])

    def test_a_camera_sees_past_what_is_said_to_be_seen_past(self):
        s = copy.deepcopy(SITE)
        s["elements"].append({**rect("closed", 13, 5.5, 4, .5), "id": "screen"})
        self.assertNotIn("front", Ground(s).seen.get(Ground(s).at(13.4, 4.6), ()))
        s["elements"][-1]["fix"] = {"see_through": True}
        self.assertIn("front", Ground(s).seen.get(Ground(s).at(13.4, 4.6), ()))

    def test_a_camera_drawn_on_its_wall_sees_along_it(self):
        s = copy.deepcopy(SITE)
        s["cameras"][0].update(y=8, yaw_deg=300)  # on the line of the house wall, looking along it and away
        g = Ground(s)
        for x, y in ((10.5, 7.6), (10.3, 7.75), (10, 5)):
            self.assertIn("front", g.seen.get(g.at(x, y), ()), (x, y))
        self.assertNotIn("front", g.seen.get(g.at(11, 9), ()))  # not through the wall behind it
        self.assertEqual(g.sees["front"][0], [12, 7.75])  # half the wall and the clearance in front of it

    def test_a_camera_away_from_any_wall_looks_from_where_it_is(self):
        s = copy.deepcopy(SITE)
        s["cameras"][0].update(x=5, y=6)
        self.assertEqual(Ground(s).sees["front"][0], [5, 6])


if __name__ == "__main__":
    unittest.main()
