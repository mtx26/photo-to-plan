import math
import copy
import os
import random
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from photo_to_plan import editor, ground
from photo_to_plan import site as sitefile
from photo_to_plan.camera import Camera
from photo_to_plan.fit import fit
from photo_to_plan.lens import straighten
from photo_to_plan.ground import Ground

SITE = sitefile.load("examples/site.json")
G = Ground(SITE)
FRONT, BACK = (15, 6), (15, 17)
TRIES = 12000  # of a fit: enough for what is checked here, one test keeps those of a real one


class GroundTest(unittest.TestCase):
    def test_what_hides_a_thing_does_not_wait_for_what_cameras_see(self):
        quick = Ground(SITE, views=False)
        self.assertFalse(hasattr(quick, "seen"))
        c = SITE["cameras"][0]
        for k in range(0, len(G.c), 97):
            self.assertEqual((quick.standable(k), quick.hides(c, *G.xy(k))), (G.standable(k), G.hides(c, *G.xy(k))))

    @unittest.skipUnless(ground.quick.LIB, "the part in Rust is not built")
    def test_what_hides_a_place_is_the_same_worked_out_in_rust(self):
        g, r, met = Ground(SITE, views=False), random.Random(4), set()
        g.over = {k: [(r.uniform(0, 3), 4, r.choice("ab"))] for k in r.sample(range(len(g.c)), len(g.c) // 50)}  # roofs here and there: Rust leaves these to Python
        for n in range(3000):
            c = {**r.choice(SITE["cameras"]), **({"x": r.uniform(-2, 45), "y": r.uniform(-2, 35), "yaw_deg": r.uniform(0, 360), "height_m": r.uniform(.5, 6)} if n % 3 else {})}
            to = r.uniform(-3, 50), r.uniform(-3, 40), r.choice((0, r.uniform(0, 5)))
            fast = g.hides(c, *to)
            with unittest.mock.patch.object(ground.quick, "LIB", None):
                self.assertEqual(fast, g.hides(c, *to), (c, to))
            met.add(bool(fast))
        self.assertEqual(met, {True, False})

    def test_example_has_no_problem(self):
        self.assertEqual(G.problems, [])

    def test_passages_join_their_places(self):
        joins = {p["id"]: set(p["joins"]) for p in G.passages}
        self.assertEqual(joins, {"gate": {"street", "garden"}, "front-door": {"garden", "house"}, "back-door": {"garden", "house"}})

    def test_way_outdoors_goes_round_the_house_on_the_open_side(self):
        w = next(w for w in G.between(FRONT, BACK) if not w["passages"])
        self.assertGreater(max(x for x, _ in w["points"]), 20)  # the side fence closes the left
        self.assertGreater(w["length_m"], 16)
        cells = [G.at(*p) for p in w["points"]]
        self.assertFalse([k for a, b in zip(cells, cells[1:]) for k in G._between_cells(a, b) if G.c[k] == 2])

    def test_way_through_the_house_names_both_doors(self):
        self.assertIn(["front-door", "back-door"], [w["passages"] for w in G.between(FRONT, BACK)])

    def test_street_is_reached_by_the_gate_only(self):
        self.assertTrue(all("gate" in w["passages"] for w in G.between((15, 2), FRONT)))

    def test_too_fast_cannot_be_the_same_person(self):
        self.assertFalse(any(w["possible"] for w in G.between(FRONT, BACK, 1)))
        self.assertTrue(any(w["possible"] for w in G.between(FRONT, BACK, 20)))

    def test_narrow_bed_is_stepped_over(self):
        w = G.between((25, 8.5), (25, 10.5))[0]
        self.assertTrue(w["steps_over"])
        self.assertLess(w["length_m"], 3)

    def test_lost_near_the_front_door(self):
        self.assertEqual(G.lost((15, 7.3), 3)[0]["id"], "front-door")
        self.assertEqual(G.lost((15, 7.3), 3)[0]["to"], "house")

    def test_cameras_see_their_side_only(self):
        self.assertIn("front", G.seen.get(G.at(13, 5.5), ()))
        self.assertNotIn("front", G.seen.get(G.at(*BACK), ()))
        self.assertIn("back", G.seen.get(G.at(17, 17), ()))
        self.assertEqual(next(p for p in G.passages if p["id"] == "gate")["seen_by"], ["front"])

    def test_position_in_a_wall_moves_to_ground_the_camera_sees(self):
        k = G.free(14, 8.05, seen_by="front")  # just inside the house wall
        self.assertEqual(G.zone[k], "garden")

    def test_a_place_in_an_obstacle_goes_back_along_the_line_of_sight(self):
        # A camera is surer of the direction of a person than of their distance, the more so the farther they are:
        # a place computed in an obstacle is wrong in distance first, and must not slide sideways to its end.
        s = copy.deepcopy(SITE)
        s["elements"].append({"id": "low-wall", "name": "Low wall", "does": "closed", "look": "building", "shape": {"form": "rectangle", "x": 14.4, "y": 1.2, "length_m": 3, "width_m": 0.6, "angle_deg": 20}})
        g = Ground(s)
        cam = next(c for c in s["cameras"] if c["id"] == "front")
        ex, ey = g._eye(cam)
        x, y = 14.4 + 1.25 * math.cos(math.radians(20)), 1.2 + 1.25 * math.sin(math.radians(20))  # in the wall, a step from its end
        self.assertFalse(g.standable(g.at(x, y)))
        fx, fy = g.xy(g.free(x, y, seen_by="front"))
        d = math.hypot(x - ex, y - ey)
        across = abs((fx - x) * (y - ey) - (fy - y) * (x - ex)) / d  # how far the place moved off the line of sight
        self.assertLess(across, .15)

    def test_what_stands_between_a_camera_and_the_feet_hides_them_by_its_height(self):
        s = copy.deepcopy(SITE)
        s["elements"].append({"id": "crate", "name": "Crate", "does": "closed", "look": "wood", "fix": {"see_through": True}, "shape": {"form": "rectangle", "x": 13.4, "y": 4.9, "length_m": 1.2, "width_m": .6, "angle_deg": 25}})
        g = Ground(s)
        cam = next(c for c in s["cameras"] if c["id"] == "front")
        ex, ey = g._eye(cam)
        beyond = lambda m: (13.4 + (13.4 - ex) / math.hypot(13.4 - ex, 4.9 - ey) * m, 4.9 + (4.9 - ey) / math.hypot(13.4 - ex, 4.9 - ey) * m)
        self.assertTrue(g.hides(cam, *beyond(.8)))  # just behind the crate, a metre high: the feet are not seen
        self.assertFalse(g.hides(cam, *beyond(3)))  # far behind it the line of sight passes over
        self.assertFalse(g.hides(cam, 15, 6))  # nothing in the way
        self.assertIn("front", g.seen.get(g.at(*beyond(.8)), ()))  # yet the person is seen there, head and shoulders
        s["elements"][-1]["height_m"] = 3  # taller than the camera: nothing is seen behind it
        g = Ground(s)
        self.assertNotIn("front", g.seen.get(g.at(*beyond(.8)), ()))
        self.assertTrue(g.hides(cam, *beyond(3)))
        self.assertTrue(sitefile.errors({**s, "elements": s["elements"][:-1] + [{**s["elements"][-1], "height_m": -1}]}))
        for k in ("height_m", "focal_px"):  # a camera on the ground or with no lens divides by zero later
            self.assertTrue(sitefile.errors({**SITE, "cameras": [{**SITE["cameras"][0], k: 0}] + SITE["cameras"][1:]}))

    def test_a_camera_sees_over_what_is_low_and_under_what_hangs(self):
        s = copy.deepcopy(SITE)
        cam = next(c for c in s["cameras"] if c["id"] == "front")  # 2.5 m up, on the wall of the house, turned to the street
        block = lambda id, x, y, l, w: {"id": id, "name": id.title(), "does": "closed", "look": "stone", "shape": {"form": "rectangle", "x": x, "y": y, "length_m": l, "width_m": w, "angle_deg": 0}}
        E = len(s["elements"])
        sees = lambda heights=None: (lambda g: (sum("front" in v for v in g.seen.values()), g))(Ground(s, heights=heights))
        free = sees()[0]
        with self.subTest("low, at its foot"):
            s["elements"][E:] = [block("pebbles", 12, 7.6, 4, .8)]
            n, g = sees()
            self.assertEqual(n, 0)  # nobody knows how tall: as before, it hides all
            self.assertEqual([(p["en"], p["fr"], p["with"]) for p in g.problems if p["id"] == "front"], [("Front camera sees nothing: Pebbles hides its view", "Front camera ne voit rien : Pebbles cache sa vue", "pebbles")])
            n, g = sees({"pebbles": (0, .1)})
            self.assertGreater(n, .95 * free)
            self.assertEqual(g.problems, [])
            self.assertGreater(max(math.dist(g.sees["front"][0], p) for p in g.sees["front"]), 5)  # drawn so as well
            self.assertEqual(sees({"pebbles": (0, 3)})[0], 0)  # known, and tall
        with self.subTest("above it"):
            s["elements"][E:] = [block("frame", 12, 6, 6, 4)]
            self.assertEqual(sees()[0], 0)
            for heights in ((2.6, 2.9), (1.5, 2.9)):  # right over the camera; around it, with its braces: a frame, or no camera would be there
                n, g = sees({"frame": heights})
                self.assertGreater(n, .95 * free, heights)
                self.assertFalse(g.hides(cam, 13, 4.5))
        with self.subTest("before it"):
            s["elements"][E:] = [block("beam", 13, 5.6, 5, .3)]
            spot = Ground(s).at(13.6, 4.6)
            self.assertNotIn("front", Ground(s).seen.get(spot, ()))
            for heights, seen in (((0, 3), False), ((0, .5), True), ((2.6, 3), True), ((2.0, 2.2), True), ((.2, 3), False)):
                self.assertEqual("front" in sees({"beam": heights})[1].seen.get(spot, ()), seen, heights)
            for heights, hidden in (((0, .5), False), ((2.6, 3), False), ((1, 3), True), ((0, 3), True)):  # their feet
                self.assertEqual(bool(sees({"beam": heights})[1].hides(cam, 13.6, 3.6)), hidden, heights)

    def test_nobody_is_seen_in_a_low_shed_from_outside_but_a_camera_in_it_sees(self):
        s = copy.deepcopy(SITE)
        s["elements"].append({"id": "hut", "name": "Hut", "does": "enclosed", "look": "wood", "shape": {"form": "rectangle", "x": 14, "y": 5.4, "length_m": 3, "width_m": 2, "angle_deg": 0}})
        inside = Ground(s).at(14, 5.4)
        self.assertNotIn("front", Ground(s, heights={"hut": (0, 2)}).seen.get(inside, ()))
        s["cameras"][0].update(x=13.2, y=5.4, yaw_deg=90, height_m=1.9)
        for heights in (None, {"hut": (0, 2)}):
            self.assertIn("front", Ground(s, heights=heights).seen.get(inside, ()), heights)

    def test_a_camera_that_sees_nothing_and_that_nothing_hides(self):
        s = copy.deepcopy(SITE)
        s["cameras"][0]["pitch_deg"] = -80  # to the sky
        self.assertEqual([p["en"] for p in Ground(s).problems if p["id"] == "front"], ["Front camera sees nothing of the plan: see where it is and which way it looks"])

    def test_feet_shown_beside_a_fence_are_not_hidden_from_a_camera_drawn_in_its_wall(self):
        s = copy.deepcopy(SITE)
        cam = next(c for c in s["cameras"] if c["id"] == "front")
        cam.update(y=8.15)  # in the house wall, which is looked past from in front of it
        s["elements"] += [{"id": "fence", "name": "Fence", "does": "line", "look": "wood", "thickness_m": .05, "height_m": 1.8, "shape": {"form": "points", "points": [[13.7, 6.45], [13.7, 4.6]]}},
                          {"id": "porch", "name": "Porch side", "does": "line", "look": "wood", "thickness_m": .05, "shape": {"form": "points", "points": [[17, 8], [17, 7]]}}]
        g = Ground(s)
        self.assertFalse(g.hides(cam, 16, 4.5))  # the image shows them past the end of the fence, two metres away
        self.assertTrue(g.hides(cam, 16, 3))  # really behind the fence
        self.assertFalse(g.hides(cam, 10.3, 7.7))  # along the wall that carries the camera
        self.assertTrue(g.hides(cam, 12, 11))  # through that wall
        self.assertTrue(g.hides(cam, 20, 7.6))  # along the wall, behind what stands out of it

    def test_a_camera_sees_what_is_in_its_image_whatever_its_lens(self):
        cam = next(c for c in SITE["cameras"] if c["id"] == "front")
        wide = {**cam, "lens": "cylinder"}  # the same focal length on a cylinder holds a wider field
        self.assertGreaterEqual(Camera(wide).field_deg, math.degrees(cam["image"][0] / cam["focal_px"]) - 1)  # tilted down, wider still at its feet
        self.assertGreater(Camera(wide).field_deg, Camera(cam).field_deg + 10)
        g, c = Ground(SITE), Camera(cam)
        inside = lambda p: p is not None and 0 <= p[0] <= c.W and 0 <= p[1] <= c.H
        seen = [g.xy(k) for k, by in g.seen.items() if "front" in by]
        self.assertTrue(seen)  # under the camera and beside its image, nobody is seen: neither feet nor head
        self.assertTrue(all(inside(c.project(x, y)) or inside(c.project(x, y, g.set["person_height_m"])) for x, y in seen))

    def test_a_way_estimated_keeps_out_of_what_cameras_see_when_there_is_time(self):
        plain = copy.deepcopy(SITE)
        plain.setdefault("settings", {})["seen_cost"] = 1  # as before: the shortest way, in view or not
        a, b = (11.0, 19.0), (27.5, 17.0)
        in_view = lambda w: w["length_m"] - w["unseen_m"]
        short, hidden = Ground(plain).between(a, b)[0], Ground(SITE).between(a, b)[0]
        self.assertLess(in_view(hidden), in_view(short) - 1)  # no camera saw them meanwhile: they were hardly in view
        # With no time for the way round, the short one it is.
        self.assertEqual(Ground(SITE).between(a, b, 1)[0]["points"], Ground(plain).between(a, b, 1)[0]["points"])

    def test_gap_in_a_fence_is_reported(self):
        s = copy.deepcopy(SITE)
        next(e for e in s["elements"] if e["id"] == "street-fence")["shape"]["points"] = [[0, 4], [20, 4]]
        self.assertTrue(any("open to" in p["en"] for p in Ground(s).problems))


class CameraTest(unittest.TestCase):
    CAM = SITE["cameras"][0]

    def test_image_to_ground_and_back(self):
        c = Camera(self.CAM)
        x, y, d = c.ground(*c.project(14, 3))
        self.assertAlmostEqual(x, 14, 6)
        self.assertAlmostEqual(y, 3, 6)
        self.assertAlmostEqual(d, 5.2, 1)
        self.assertIsNone(Camera({**self.CAM, "pitch_deg": 10}).ground(640, 0))  # above the horizon

    def test_fit_finds_a_camera_from_clicked_points(self):
        true = Camera(self.CAM)
        pts = [{"image": list(true.project(x, y)), "ground": [x, y]} for x, y in ((13, 4), (16, 4.5), (12, 6), (15, 6.5), (18, 5))]
        start = {k: self.CAM[k] for k in ("id", "name", "x", "y", "image", "range_m")}
        fitted, err = fit(start, pts)
        self.assertLess(max(err), .15)
        self.assertLess(abs(fitted["yaw_deg"] - 20), 3)

    def test_a_wide_lens_bends_the_image_and_the_way_back_undoes_it(self):
        wide, straight = Camera({**self.CAM, "distortion": -.12}), Camera(self.CAM)
        for x, y in ((13, 4), (16, 4.5), (11, 5), (17, 3.5)):
            gx, gy, _ = wide.ground(*wide.project(x, y))
            self.assertAlmostEqual(gx, x, delta=.02)
            self.assertAlmostEqual(gy, y, delta=.02)
        (u, _), (s, _) = wide.project(11, 5), straight.project(11, 5)  # towards the edge, a barrel lens draws things closer to the centre
        self.assertLess(abs(u - wide.W / 2), abs(s - straight.W / 2))
        self.assertEqual(sitefile.errors({**SITE, "cameras": [{**SITE["cameras"][0], "distortion": -.1, "lines": [[[10, 10], [300, 14], [600, 10]]]}] + SITE["cameras"][1:]}), [])
        self.assertTrue(sitefile.errors({**SITE, "cameras": [{**SITE["cameras"][0], "lines": [[[10, 10], [300, 14]]]}] + SITE["cameras"][1:]}))  # a line needs three points

    def test_straight_things_clicked_in_the_image_give_the_bend_of_the_lens(self):
        wide = Camera({**self.CAM, "distortion": -.15})
        bent = lambda a, b: [list(wide.project(a[0] + (b[0] - a[0]) * i / 5, a[1] + (b[1] - a[1]) * i / 5)) for i in range(6)]
        lines = [bent((11, 5), (17, 3.5)), bent((11.5, 4.5), (15, 5)), bent((14, 3), (15, 5)), bent((12, 3.5), (16, 4.5))]  # three straight edges on the ground
        found = straighten(lines, self.CAM["image"])
        self.assertAlmostEqual(found["distortion"], -.15, delta=.02)
        self.assertGreater(found["bend_px"], 5 * found["left_px"])
        self.assertEqual(straighten([[[0, 100], [640, 100], [1280, 100]]], [1280, 720])["distortion"], 0)  # straight already

    def test_people_seen_near_and_far_hold_what_a_few_points_cannot(self):
        true = Camera(self.CAM)
        pts = [{"image": list(true.project(x, y)), "ground": [x, y]} for x, y in ((13, 4), (16, 4.5), (15, 5))]  # three points close together: height and tilt are not told apart
        def box(x, y, tall=1.7):  # the box Frigate draws round a person standing there: [left, top, width, height], 0 to 1
            (u, v), (_, top) = true.project(x, y), true.project(x, y, tall)
            return [u / true.W - .03, top / true.H, .06, (v - top) / true.H]
        people = [box(x, y) for x, y in ((13, 4), (14, 3), (15, 5), (16, 4.5), (17, 3.5), (12.5, 4.5), (15, 3), (14, 5.2))]
        start = {**{k: self.CAM[k] for k in ("id", "name", "x", "y", "image", "range_m")}, "height_m": 3.4, "pitch_deg": 33}
        alone, _ = fit(start, pts, tries=TRIES)
        helped, _ = fit(start, pts, people=people, person_height_m=1.7, tries=TRIES)
        self.assertLess(abs(helped["height_m"] - self.CAM["height_m"]), abs(alone["height_m"] - self.CAM["height_m"]))
        self.assertLess(abs(helped["height_m"] - self.CAM["height_m"]), .25)

    def test_enough_points_tell_the_bend_of_the_lens_with_the_rest(self):
        true = Camera({**self.CAM, "distortion": -.15})
        spots = ((13, 4), (16, 4.5), (12, 6), (15, 6.5), (18, 5), (11, 5), (17, 3.5), (14, 3), (12.5, 4.5), (16.5, 6))
        pts = [{"image": list(true.project(x, y)), "ground": [x, y]} for x, y in spots]
        start = {k: self.CAM[k] for k in ("id", "name", "x", "y", "image", "range_m")}
        fitted, err = fit(start, pts, tries=TRIES)
        self.assertAlmostEqual(fitted["distortion"], -.15, delta=.05)
        self.assertLess(max(err), .2)
        # A plan that is wrong pulls the bend away; straight things clicked in the image, which show the lens alone, hold it.
        wrong = [{**q, "ground": [q["ground"][0] + .5 * (i % 3 - 1), q["ground"][1] + .4 * (i % 2)]} for i, q in enumerate(pts)]
        bent = lambda a, b: [list(true.project(a[0] + (b[0] - a[0]) * i / 5, a[1] + (b[1] - a[1]) * i / 5)) for i in range(6)]
        lines = [bent((11, 5), (17, 3.5)), bent((11.5, 4.5), (12, 6.5)), bent((17.5, 3.5), (18, 6))]
        alone, _ = fit(start, wrong, tries=TRIES)
        held, _ = fit({**start, "lines": lines}, wrong, tries=TRIES)
        self.assertLessEqual(abs(held["distortion"] + .15), abs(alone["distortion"] + .15))
        self.assertAlmostEqual(held["distortion"], -.15, delta=.04)
        few, _ = fit(start, pts[:5], tries=TRIES)  # too few to tell the bend from the focal length: it is left as it was given
        self.assertNotIn("distortion", few)

    def test_a_camera_put_a_little_off_on_the_plan_is_moved_where_the_points_say(self):
        true = Camera({**self.CAM, "x": self.CAM["x"] + .6, "y": self.CAM["y"] - .4})  # where the camera really is
        spots = ((13, 4), (16, 4.5), (12, 6), (15, 6.5), (18, 5), (11, 5), (17, 3.5), (14, 3), (12.5, 4.5), (16.5, 6))
        pts = [{"image": list(true.project(x, y)), "ground": [x, y]} for x, y in spots]
        start = {k: self.CAM[k] for k in ("id", "name", "x", "y", "image", "range_m")}  # where it was drawn
        fixed, err = fit(start, pts, tries=TRIES)
        moved, better = fit(start, pts, reach_m=1, tries=TRIES)
        self.assertEqual((fixed["x"], fixed["y"]), (start["x"], start["y"]))  # without leave to move it, it stays
        self.assertLess(math.dist((moved["x"], moved["y"]), (true.x, true.y)), .3)
        self.assertLess(max(better), max(err))
        self.assertLess(max(better), .2)

    def test_a_camera_that_draws_its_image_on_a_cylinder(self):
        # Many wide cameras straighten their own lens this way: upright things stay straight, level ones bow.
        tube, flat = Camera({**self.CAM, "lens": "cylinder", "roll_deg": 0}), Camera({**self.CAM, "roll_deg": 0})
        for x, y in ((13, 4), (16, 4.5), (11, 5), (17, 3.5)):
            gx, gy, _ = tube.ground(*tube.project(x, y))
            self.assertAlmostEqual(gx, x, delta=.01)
            self.assertAlmostEqual(gy, y, delta=.01)
        from photo_to_plan.fit import crooked
        post = [list(tube.project(17, 3.5, z)) for z in (0, .5, 1, 1.5, 2)]  # an upright post, off to one side
        edge = [list(tube.project(11 + 6 * k / 5, 5 - 1.5 * k / 5)) for k in range(6)]  # a straight edge on the ground, across the image
        self.assertLess(max(crooked([post], 0, self.CAM["image"])), .5)  # straight in the image as it is
        self.assertGreater(max(crooked([edge], 0, self.CAM["image"])), 2)  # bowed in the image
        self.assertLess(max(crooked([edge], 0, self.CAM["image"], tube.focal)), .1)  # straight once the cylinder is unrolled
        self.assertEqual(sitefile.errors({**SITE, "cameras": [{**SITE["cameras"][0], "lens": "cylinder"}] + SITE["cameras"][1:]}), [])
        self.assertTrue(sitefile.errors({**SITE, "cameras": [{**SITE["cameras"][0], "lens": "fish"}] + SITE["cameras"][1:]}))
        # the straight things clicked in the image then hold the focal length: it is the radius of the cylinder
        pts = [{"image": list(tube.project(x, y)), "ground": [x, y]} for x, y in ((13, 4), (16, 4.5), (12, 6), (15, 6.5), (18, 5))]
        start = {**{k: self.CAM[k] for k in ("id", "name", "x", "y", "image", "range_m")}, "lens": "cylinder", "lines": [edge, post]}
        fitted, err = fit(start, pts, tries=TRIES)
        self.assertLess(abs(fitted["focal_px"] - self.CAM["focal_px"]) / self.CAM["focal_px"], .1)
        self.assertLess(max(err), .3)

    def test_a_fence_seen_far_away_holds_the_far_end_though_no_post_is_known(self):
        true = Camera(self.CAM)
        near = ((13, 4), (14, 4.5), (12.5, 5), (13.5, 5.5), (14.5, 5), (12, 4.5), (13, 6))  # known points, all close by, and a little wrong
        pts = [{"image": list(true.project(x, y)), "ground": [x + .25 * (i % 3 - 1), y + .2 * (i % 2)]} for i, (x, y) in enumerate(near)]
        fence = [[10, 1], [19, 2.5]]  # a line of the plan: somewhere along it, the feet of posts were clicked
        along = [{"image": list(true.project(10 + 9 * k, 1 + 1.5 * k)), "line": fence} for k in (.2, .45, .7, .9)]
        start = {k: self.CAM[k] for k in ("id", "name", "x", "y", "image", "range_m")}
        far = lambda c: math.dist(Camera(c).ground(*true.project(17, 2.2))[:2], (17, 2.2))  # a place by the fence, on no point
        alone, _ = fit(start, pts, tries=TRIES)
        held, _ = fit({**start, "along": along}, pts, tries=TRIES)
        self.assertLess(far(held), far(alone))
        self.assertLess(far(held), .5)
        self.assertEqual(sitefile.errors({**SITE, "cameras": [{**SITE["cameras"][0], "along": along}] + SITE["cameras"][1:]}), [])
        self.assertTrue(sitefile.errors({**SITE, "cameras": [{**SITE["cameras"][0], "along": [{"image": [1, 2], "line": [[0, 0]]}]}] + SITE["cameras"][1:]}))

    def test_fit_needs_three_points(self):
        with self.assertRaises(ValueError):
            fit(self.CAM, [])


class SiteTest(unittest.TestCase):
    def test_errors_are_named(self):
        s = copy.deepcopy(SITE)
        s["elements"][0]["does"] = "wall"
        s["openings"][1]["id"] = "house"  # one set of ids for the whole file
        e = sitefile.errors(s)
        self.assertTrue(any("does" in m for m in e) and any("twice" in m for m in e), e)

    def test_what_the_page_draws_is_checked(self):
        bad = '"><img src=x onerror=alert(1)>'
        shape = lambda **k: lambda s: s["elements"][0]["shape"].update(k)
        element = lambda **k: lambda s: s["elements"][0].update(k)
        camera = lambda **k: lambda s: s["cameras"][0].update(k)
        for n, change in enumerate((
                lambda s: s["openings"][0].update(angle_deg=bad), lambda s: s["openings"][0].update(x=bad), lambda s: s["openings"][0].update(width_m=0),
                lambda s: s["spaces"][0].update(y=float("nan")), lambda s: s.update(background={"x": bad, "y": 0, "width_m": 1, "height_m": 1}),
                camera(yaw_deg=bad), camera(points=[{"image": [bad, 0], "ground": [0, 0]}]), camera(points="x"), camera(image=[0, 5]),
                shape(form=bad), shape(form=["points"]), shape(x=bad), shape(length_m=0), shape(angle_deg=None), shape(form="points"), shape(form="points", points=[[0, 0], [1, 1], [bad, 1]]),
                element(look=bad), element(look=[]), element(thickness_m=bad), element(fix={"walk": bad}), element(fix={"see_through": 1}), element(fix={"other": 1}), element(fix=[]),
                element(does="line"), element(colour=bad), shape(colour=bad), shape(points=[]), camera(colour=bad), lambda s: s.update(colour=bad),
                lambda s: s["openings"][0].update(points=[[bad, 0]]), lambda s: s["spaces"][0].update(indoors=bad), lambda s: s.update(background={"x": 0, "y": 0, "width_m": 1, "height_m": 1, "href": bad}), element(shape=None), lambda s: s.update(settings=[1]), lambda s: s["elements"].append(3))):
            s = copy.deepcopy(SITE)
            change(s)
            self.assertTrue(sitefile.errors(s), n)

    def test_a_thing_is_an_area_of_its_own(self):
        s = copy.deepcopy(SITE)
        shed, lawn = (next(e for e in s["elements"] if e["id"] == i) for i in ("shed", "lawn"))
        shed["thing"] = "table"
        self.assertEqual(sitefile.errors(s), [])
        for e, bad in ((shed, "throne"), (shed, ["table"]), (lawn, "table")):
            with self.subTest(e["id"], bad=bad):
                e["thing"] = bad
                self.assertTrue(any("thing" in m for m in sitefile.errors(s)))
                e.pop("thing")

    def test_a_crown_goes_on_leaves_and_never_changes_the_walk(self):
        s = copy.deepcopy(SITE)
        tree = {"id": "tree", "name": "Tree", "does": "closed", "look": "leaves", "shape": {"form": "ellipse", "x": 22, "y": 6, "length_m": .5, "width_m": .5, "angle_deg": 0}}
        s["elements"].append(tree)
        bare = Ground(copy.deepcopy(s))
        tree["crown"] = {"form": "ellipse", "x": 21.5, "y": 6.5, "length_m": 4, "width_m": 3, "angle_deg": 0}
        self.assertEqual(sitefile.errors(s), [])
        self.assertEqual(Ground(s).zone, bare.zone)
        for change in ({"crown": 4}, {"crown": {"form": "ellipse"}}, {"crown": {"form": "points", "points": [[0, 0], [1, 1]]}}, {"look": "wood"}, {"does": "covered"}):
            with self.subTest(change):
                self.assertTrue(any("crown" in m for m in sitefile.errors({**s, "elements": [*SITE["elements"], {**tree, **change}]})))

    def test_what_is_kept_changes_nothing(self):
        s = copy.deepcopy(SITE)
        E = {e["id"]: e for e in s["elements"]}
        crate = {"id": "crate", "name": "Crate", "does": "closed", "look": "wood", "shape": {"form": "rectangle", "x": 16, "y": 4, "length_m": 2, "width_m": 1, "angle_deg": 10}}
        border = {**copy.deepcopy(E["lawn"]), "id": "border", "name": "Border", "look": "gravel"}
        told = lambda: (editor.check(s), {k: v for k, v in vars(Ground(s)).items() if k != "site"})
        for n, change in enumerate((lambda: None, lambda: E["shed"].update(name="Hut"), lambda: s["elements"].append(crate), lambda: crate["shape"].update(x=14.5), lambda: crate.update(height_m=.5),
                                    lambda: s["elements"].append(border), lambda: s["elements"].append({**crate, "id": "twin", "name": "Twin"}), lambda: s["elements"].remove(crate), lambda: s["elements"].remove(E["street-fence"]),
                                    lambda: s["openings"][0].update(width_m=.3), lambda: s["openings"].pop(), lambda: s["cameras"][0].update(yaw_deg=s["cameras"][0]["yaw_deg"] + 20),
                                    lambda: s.update(settings={"step_m": .2, "person_radius_m": .3}), lambda: s["extent"].update(width_m=s["extent"]["width_m"] - 1))):
            with self.subTest(n):
                change()
                kept = told()
                for f in (ground._along, ground._view, editor._strips):
                    f.cache_clear()
                self.assertEqual(kept, told())
                self.assertEqual(kept[0]["errors"], [])

    def test_the_page_knows_every_look_and_thing(self):
        page = Path("photo_to_plan/editor.html").read_text(encoding="utf-8")
        for name in sitefile.LOOKS:
            self.assertRegex(page, rf'\b{name}: \["[A-Z]', name)
        for name in sitefile.THINGS:
            self.assertRegex(editor.page(), rf'"{name}":\["[A-Z]', name)

    def test_a_setting_of_another_program_is_kept_and_told(self):
        s = {**SITE, "settings": {"stride_m": .9, "other_m": 2}}
        self.assertEqual((sitefile.errors(s), sitefile.unknown(s)), ([], ["other_m"]))
        self.assertTrue(sitefile.errors({**SITE, "settings": {"other_m": "<b>"}}))

    def test_a_save_that_stops_halfway_leaves_the_plan_that_was_there(self):
        with tempfile.TemporaryDirectory() as d:
            path, link = f"{d}/site.json", f"{d}/link.json"
            sitefile.save(path, SITE)
            os.chmod(path, 0o600)
            os.symlink(path, link)
            with unittest.mock.patch("os.replace", side_effect=OSError("stopped")), self.assertRaises(OSError):
                sitefile.save(path, sitefile.EMPTY)
            self.assertEqual(sitefile.load(path), SITE)
            sitefile.save(link, sitefile.EMPTY)
            self.assertTrue(os.path.islink(link))
            self.assertEqual((sitefile.load(path), os.stat(path).st_mode & 0o777), (sitefile.EMPTY, 0o600))

    def test_a_number_too_large_to_work_with_is_told(self):
        self.assertTrue(sitefile.errors({**SITE, "extent": {"width_m": 10 ** 400, "height_m": 3}}))
        self.assertTrue(sitefile.errors({**SITE, "spaces": [{"id": "a", "name": "A", "x": 1e200, "y": 0}]}))

    def test_empty_site_is_readable(self):
        self.assertEqual(sitefile.errors(sitefile.EMPTY), [])


if __name__ == "__main__":
    unittest.main()
