import copy
import json
import math
import os
import random
import tempfile
import unittest
import unittest.mock

from photo_to_plan import net, photos
from photo_to_plan.camera import Camera

# An invented ground: a cabin whose outline is known, posts and slabs around it, photos taken from all sides by one phone.
CABIN = {"c1": (10, 10), "c2": (14, 10), "c3": (14, 13), "c4": (10, 13)}
POSTS = {"p1": (7, 16), "p2": (9.5, 16), "p3": (12, 16), "p4": (14.5, 16)}
SLABS = {"s1": (7, 12), "s2": (8, 9), "s3": (16, 9.5), "s4": (17, 14), "s5": (12, 18), "s6": (11, 7.5)}
TRUE = {**CABIN, **POSTS, **SLABS}
FROM = {"south": (11, 23, 5), "west": (2, 14, 80), "north": (11, 2, 175), "east": (22, 13, 268)}


def ground(seed=1, off=1.5, hidden=(), slope=lambda x, y: 0):
    rnd, P = random.Random(seed), []
    for k, (x, y, yaw) in FROM.items():
        eye = Camera({"x": x, "y": y, "height_m": 1.6 + slope(x, y), "yaw_deg": yaw, "pitch_deg": 10, "roll_deg": 1.5, "focal_px": 1450, "distortion": -.04, "image": [2000, 1500]})
        M = []
        for m, (a, b) in TRUE.items():
            for at, z in [(None, 0)] + [("top", 1.8)] * (m in POSTS):
                uv = eye.project(a, b, z + slope(a, b))
                if uv and 0 < uv[0] < 2000 and 0 < uv[1] < 1500 and (k, m, at) not in hidden:
                    M.append({"mark": m, "image": [round(v + rnd.gauss(0, off), 1) for v in uv], **({"at": at} if at else {})})
        P.append({"id": k, "name": k, "image": [2000, 1500], "device": "phone", "points": [], "marks": M})
    marks = [{"id": k, "name": k, **({"ground": list(p), "outline": "cabin", "sure_m": .1} if k in CABIN else {})} for k, p in TRUE.items()]
    return P, marks, [{"kind": "tall", "marks": list(POSTS), "metres": 1.8}]


def adjusted(*args, _known={}, _adjust=net.adjust, **more):
    """`net.adjust`, worked out once for what several tests start from."""
    key = json.dumps([args, more])
    if key not in _known:
        _known[key] = copy.deepcopy(_adjust(*args, **more))  # what it gives back shares the clicks of who asked, who may change them
    return copy.deepcopy(_known[key])


def off(r, but=()):
    return {m["id"]: math.dist((m["x"], m["y"]), TRUE[m["id"]]) for m in r["marks"] if "x" in m and m["id"] not in but}


class SlopesTest(unittest.TestCase):
    def test_the_slopes_of_a_pixel_are_those_of_small_steps(self):
        for lens in (None, "cylinder", "fisheye"):
            c = {"x": 1, "y": 2, "height_m": 3, "yaw_deg": 200, "pitch_deg": 25, "roll_deg": 4, "focal_px": 1100, "distortion": -.08, "image": [2000, 1500], **({"lens": lens} if lens else {})}
            for k, got in zip(photos.FOUND, Camera(c).slopes(2, 9, .5)):
                h = 1e-6 if k == "distortion" else 1e-4
                a, b = (Camera({**c, k: c[k] + d}).project(2, 9, .5) for d in (h, -h))
                for g, u, v in zip(got, a, b):
                    self.assertAlmostEqual(g, (u - v) / 2 / h, delta=1e-4 * (1 + abs(g)))


class TableTest(unittest.TestCase):
    def test_a_table_is_solved_and_inverted_and_what_is_tied_to_few_leaves_first(self):
        rnd, n = random.Random(3), 9
        L = [[rnd.gauss(0, 1) if j < i and rnd.random() < .4 else 2.0 * (i == j) for j in range(n)] for i in range(n)]
        A = [[sum(a * b for a, b in zip(r, q)) for q in L] for r in L]
        b = [rnd.gauss(0, 1) for _ in range(n)]
        f = net._factor([row[:] for row in A])
        for got, want in zip(net._solve(f, b), photos._solve(A, b)):
            self.assertAlmostEqual(got, want, places=9)
        for got, want in zip(net._inverse(f), photos._inverse(A)):
            for v, w in zip(got, want):
                self.assertAlmostEqual(v, w, places=9)
        self.assertRaises(ValueError, net._factor, [[0.0, 1.0], [1.0, 1.0]])
        star = net._order({"middle": 1, **{k: 4 for k in "abcd"}}, {("middle", k) for k in "abcd"})
        self.assertGreaterEqual([k for k, _ in star].index("middle"), 3)  # first, it would tie all the others to one another

    def test_several_processes_give_the_same_result(self):
        with unittest.mock.patch.object(net, "MANY", 2):
            self.assertEqual(net.adjust(*ground(), workers=2), adjusted(*ground()))


class AdjustTest(unittest.TestCase):
    def test_photos_and_marks_find_their_place_from_one_known_outline(self):
        r = adjusted(*ground(), control=False)
        self.assertEqual(r["left"], [])
        self.assertLess(max(off(r).values()), .15)
        self.assertAlmostEqual(photos.eye(r["photos"][0]).focal, 1450, delta=40)
        for c in r["photos"]:
            self.assertLess(math.dist((c["x"], c["y"]), FROM[c["id"]][:2]), .3)

    def test_a_mark_placed_and_checked_is_sure_and_one_seen_once_is_not(self):
        P, marks, ties = ground()
        marks.append({"id": "once", "name": "once"})
        P[0]["marks"].append({"mark": "once", "image": [900, 900]})
        r = net.adjust(P, marks, ties)
        by = {m["id"]: m for m in r["marks"]}
        self.assertTrue(by["p2"]["sure"], by["p2"])
        self.assertFalse(by["once"]["sure"])

    def test_a_mark_to_check_holds_nothing_and_says_how_far_off_the_photos_put_it(self):
        P, marks, ties = ground()
        free = {m["id"]: m for m in adjusted(P, marks, ties, control=False)["marks"]}["s2"]
        next(m for m in marks if m["id"] == "s2").update(ground=[8, 8], check=True)  # said to be a metre off
        self.assertEqual(net.errors({"marks": marks, "ties": ties}, P), [])
        got = {m["id"]: m for m in net.adjust(P, marks, ties, control=False)["marks"]}["s2"]
        self.assertEqual((got["x"], got["y"], got["ground"]), (free["x"], free["y"], [8, 8]))
        self.assertAlmostEqual(got["off_m"], 1, delta=.15)
        del marks[0]["ground"]
        marks[0]["check"] = True
        self.assertTrue(net.errors({"marks": marks}))

    def test_a_wrong_click_is_named_and_does_not_carry_the_rest(self):
        P, marks, ties = ground()
        p = next(p for p in P[0]["marks"] if p["mark"] == "s1")
        p["image"][0] += 150
        r = net.adjust(P, marks, ties, control=False)
        self.assertEqual([(k, g["mark"]) for k, G in r["clicks"].items() for g in G if g["doubt"]], [("south", "s1")])
        self.assertLess(max(off(r).values()), .15)

    def test_a_wrong_click_that_pulls_the_rest_to_itself_is_named_by_the_others(self):
        P, marks, ties = ground(seed=1)
        few = {"south": {"s1", "p3"}, "west": {"s2", "p1", "c4"}, "east": {"s4", "s5"}}  # few photos: each click weighs
        P = [{**c, "marks": [p for p in c["marks"] if p["mark"] not in few[c["id"]]]} for c in P if c["id"] in few]
        right = net.adjust(P, marks, ties, control=False)
        self.assertFalse([g for G in right["clicks"].values() for g in G if g["doubt"]])
        next(p for q in P if q["id"] == "west" for p in q["marks"] if p["mark"] == "c1")["image"] = [619, 743]  # 40 pixels off
        g = next(g for g in net.adjust(P, marks, ties, control=False)["clicks"]["west"] if g["mark"] == "c1")
        self.assertLess(g["px"], 10)  # its own gap: under the five margins of two pixels from which a click is doubted
        self.assertTrue(g["doubt"])
        self.assertGreater(g["alone_cm"], 2 * g["cm"])

    def test_two_marks_taken_for_one_another_in_a_photo_are_named_and_mislead_nothing(self):
        for n, a, b in ((1, "p2", "p3"), (2, "c1", "c2")):  # two posts, and two corners known on the plan
            P, marks, ties = ground()
            M = {p["mark"]: p for p in P[n]["marks"] if "at" not in p}
            M[a]["image"], M[b]["image"] = M[b]["image"], M[a]["image"]
            r = net.adjust(P, marks, ties, control=False)
            self.assertEqual({(k, g["mark"], g.get("at"), g["is"], g["doubt"]) for k, G in r["clicks"].items() for g in G if "is" in g}, {(P[n]["id"], a, None, b, True), (P[n]["id"], b, None, a, True)})
            self.assertEqual(r["aside"], [])
            self.assertEqual([p["mark"] for p in r["photos"][n]["marks"]], [p["mark"] for p in P[n]["marks"]])  # the names stay those told
            self.assertLess(max(off(r).values()), .15)

    def test_names_set_right_twice_are_told_once(self):
        first = {("a", "p1", None): "p2", ("a", "p2", None): "p1"}
        self.assertEqual(net._then(first, {("a", "p1", None): "p3", ("a", "p3", None): "p1"}), {("a", "p1", None): "p2", ("a", "p2", None): "p3", ("a", "p3", None): "p1"})
        self.assertEqual(net._then(first, first), {})

    def test_a_mark_no_slope_leads_back_goes_where_its_photos_see_it(self):
        P, marks, ties = ground()
        r = net.adjust(P, marks, ties, control=False)
        n, *_ = net.held(r["photos"], r["marks"], ties)
        j = n.where["mark", "s2"]
        n.x[j:j + 2] = [40, 60]  # behind some of them
        self.assertEqual(n.mend(), (True, {}))
        self.assertLess(math.dist(n.x[j:j + 2], TRUE["s2"]), .3)

    def test_a_mark_two_photos_show_in_two_places_has_none(self):
        P, marks, ties = ground()
        P = [{**c, "marks": [dict(p) for p in c["marks"] if p["mark"] != "s1" or c["id"] in ("south", "west")]} for c in P]
        next(p for p in P[0]["marks"] if p["mark"] == "s1")["image"][0] += 300
        r = net.adjust(P, marks, ties, control=False)
        self.assertEqual(r["lost"], ["s1"])
        self.assertLess(max(off(r).values()), .15)

    def test_two_marks_only_two_photos_show_and_one_mixes_up_have_no_place(self):
        P, marks, ties = ground()
        P = [{**c, "marks": [dict(p) for p in c["marks"] if p["mark"] not in ("s1", "s2") or c["id"] in ("south", "west")]} for c in P]
        a, b = ([p for p in P[0]["marks"] if p["mark"] == k][0] for k in ("s1", "s2"))
        a["image"], b["image"] = b["image"], a["image"]
        r = net.adjust(P, marks, ties, control=False)
        self.assertEqual(r["lost"], ["s1", "s2"])
        self.assertLess(max(off(r).values()), .15)

    def test_two_marks_mixed_up_in_one_photo_of_three_keep_the_names_of_the_two_others(self):
        P, marks, _ = ground()
        P = [{**c, "marks": [p for p in c["marks"] if p["mark"] not in ("s1", "s5") or c["id"] != "east"]} for c in P]
        a, b = (next(p for p in P[1]["marks"] if p["mark"] == k) for k in ("s1", "s5"))
        a["image"], b["image"] = b["image"], a["image"]
        r = net.adjust(P, marks, [], control=False)
        self.assertEqual({k for k, G in r["clicks"].items() for g in G if "is" in g}, {"west"})
        self.assertLess(max(off(r).values()), .15)

    def test_two_marks_exchanged_in_most_photos_were_mixed_up_in_the_others(self):
        P, marks, ties = ground()
        r = adjusted(*ground(), control=False)
        n, *_ = net.held(r["photos"], r["marks"], [])
        both = {"s2": "s6", "s6": "s2"}
        shown = [c["id"] for c in n.pics if {"s2", "s6"} & {p["mark"] for p in c["marks"]}]
        # as if all but one had been exchanged: every name is wrong, and the places with them
        n.pics = [{**c, "marks": [{**p, "mark": both.get(p["mark"], p["mark"])} for p in c["marks"]]} for c in n.pics]
        i, j = n.where["mark", "s2"], n.where["mark", "s6"]
        n.x[i:i + 4], n.x[j:j + 4] = n.x[j:j + 4], n.x[i:i + 4]
        low = n.cost(n.x, 2)
        names = net._fewest(n, {(c, k, None): b for c in shown[1:] for k, b in both.items()})
        self.assertEqual({c for c, *_ in names}, {shown[0]})
        self.assertLess(math.dist(n.x[i:i + 2], TRUE["s2"]), .15)
        self.assertAlmostEqual(n.cost(n.x, 2), low, places=6)

    def test_a_post_far_from_its_place_goes_back_though_its_height_was_wrong_too(self):
        P, marks, ties = ground(slope=lambda x, y: .7)
        r = net.adjust(P, marks, [], {"ground_level_m": .5}, control=False)
        n, *_ = net.held(r["photos"], r["marks"], [])
        j = n.where["mark", "p2"]
        n.x[j:j + 4] = [9.5, 30, -.8, 1.4]
        n.pics = [c for c in n.pics if c["id"] in ("south", "east")]
        self.assertTrue(n.mend()[0])
        self.assertLess(math.dist(n.x[j:j + 2], TRUE["p2"]), .3)

    def test_a_known_corner_one_photo_shows_is_no_less_sure_for_it(self):
        P, marks, ties = ground()
        P = [{**c, "marks": [p for p in c["marks"] if p["mark"] != "c1" or c["id"] == "west"]} for c in P]
        self.assertLess(next(m["margin_m"] for m in net.adjust(P, marks, ties)["marks"] if m["id"] == "c1"), .25)

    def test_a_photo_that_turns_its_back_on_its_marks_is_laid_again(self):
        P, marks, ties = ground()
        r = adjusted(*ground(), control=False)
        n, *_ = net.held(r["photos"], r["marks"], ties)
        done = [{**c, "yaw_deg": c["yaw_deg"] + 180 * (c["id"] == "east")} for c in n.pictures()]
        m, left, aside, _ = net._agreed(P, done, n.places(), [], [], marks, ties, {**net.sitefile.SETTINGS, "heights": None})
        self.assertEqual((len(m.pics), left, aside), (4, [], []))
        self.assertLess(math.dist([next(c for c in m.pictures() if c["id"] == "east")[k] for k in "xy"], FROM["east"][:2]), .3)

    def test_photos_taken_along_a_slope_are_not_all_as_high(self):
        P, marks, _ = ground(slope=lambda x, y: .08 * (x - 12))
        P = [{**c, "marks": [p for p in c["marks"] if not p.get("at")]} for c in P]  # no upright thing tells which way is up
        r = net.adjust(P, marks, [], {"ground_level_m": .5}, control=False)
        west, east = (next(c["height_m"] for c in r["photos"] if c["id"] == k) for k in ("west", "east"))
        self.assertGreater(east - west, .2)  # little, but not all as high as one another

    def test_a_known_corner_carried_away_goes_back_where_it_is_known(self):
        r = adjusted(*ground(), control=False)
        n, *_ = net.held(r["photos"], r["marks"], ground()[2])
        j = n.where["mark", "c1"]
        n.x[j] += 4
        self.assertEqual(n.mend(), (True, {}))
        self.assertLess(math.dist(n.x[j:j + 2], CABIN["c1"]), .3)

    def test_a_mark_only_one_photo_shows_lies_as_high_as_the_ground_it_was_taken_from(self):
        step = lambda x, y: .7 * (y > 14.5)
        P, marks, ties = ground(slope=step)
        c = photos.eye({"x": 11, "y": 23, "height_m": 2.3, "yaw_deg": 5, "pitch_deg": 10, "roll_deg": 1.5, "focal_px": 1450, "distortion": -.04, "image": [2000, 1500]})
        P[0]["marks"].append({"mark": "once", "image": list(c.project(10, 18, .7))})
        r = net.adjust(P, marks + [{"id": "once", "name": "once"}], ties, {"ground_level_m": .5}, control=False)
        self.assertLess(math.dist(*[(m["x"], m["y"]) for m in r["marks"] if m["id"] == "once"], (10, 18)), 1)  # at the plan's zero: 2 m farther

    def test_an_outline_a_little_off_shifts_the_whole_plan_and_the_margins_say_it_apart(self):
        P, marks, ties = ground()
        for m in marks:
            if "ground" in m:
                m["ground"] = [m["ground"][0] + .06, m["ground"][1] - .05]
        r = net.adjust(P, marks, ties)
        self.assertGreater(r["whole_m"], .08)
        a, b = net._onto_plan({m["id"]: (m["x"], m["y"]) for m in r["marks"]}, TRUE)
        for m in r["marks"]:
            self.assertLessEqual(abs(a + b * complex(m["x"], m["y"]) - complex(*TRUE[m["id"]])), m["margin_m"] + .005, m)
            self.assertLessEqual(math.dist((m["x"], m["y"]), TRUE[m["id"]]), m["ground_margin_m"] + .005, m)
        self.assertGreater(sum(m["sure"] for m in r["marks"]), 8)

    def test_two_outlines_off_together_are_worth_no_more_than_one(self):
        P, marks, ties = ground()
        for n, m in enumerate(m for m in marks if "ground" in m):
            m.update(ground=[m["ground"][0] + .1, m["ground"][1] + .1], outline="ab"[n % 2], sure_m=.1)
        r = net.adjust(P, marks, ties, control=False)
        self.assertGreaterEqual(r["whole_m"], .17)
        for m in r["marks"]:
            self.assertLessEqual(math.dist((m["x"], m["y"]), TRUE[m["id"]]), m["ground_margin_m"] + .005, m)

    def test_choices_shared_between_processes_give_the_same_and_one_that_fails_is_told(self):
        P, marks, ties = ground()
        works = [(P, marks, ties, None, False, None), (P[:3], marks, ties, None, False, None), ([], marks, ties, None, False, None)]
        with unittest.mock.patch.object(net, "MANY", 1):
            one, two = net.choices(works), net.choices(works, 2)
        self.assertEqual(one, two)
        self.assertIsInstance(one[2], str)

    def test_a_wrong_size_that_moves_what_is_known_is_named_and_not_a_photo(self):
        P, marks, ties = ground()
        marks = [{**m, "sure_m": .02} if "ground" in m else m for m in marks]
        told = [{"kind": "apart", "marks": [a, b], "metres": 1.18 * math.dist(TRUE[a], TRUE[b]), "sure_m": .01} for a, b in (("p1", "p4"),)]
        r = net.adjust(P, marks, ties + told)
        self.assertEqual({tuple(o["tie"]["marks"]) for o in r["strayed"]}, {("p1", "p4")})

    def test_a_row_that_one_photo_may_count_from_the_wrong_one_is_told(self):
        def scene(extra, shift=0):
            P, marks, ties = ground()
            posts = {f"post-{n}": (4 + 2.5 * n, 19) for n in range(1, 8)}
            near = {"stone": (12, 21.5), "pole": (9, 22), "tank": (14.5, 21)} if extra else {}
            views = {**{f"far{n}": (x, y, yaw, posts) for n, (x, y, yaw) in enumerate(((6, 27, 20), (18, 27, 340)))}, "late": (12, 25, 0, posts)}
            for k, (x, y, yaw, row) in views.items():
                eye = Camera({"x": x, "y": y, "height_m": 1.6, "yaw_deg": yaw, "pitch_deg": 10, "roll_deg": 1.5, "focal_px": 1450, "distortion": -.04, "image": [2000, 1500]})
                L = [(f"post-{int(m[5:]) + (shift if k == 'late' else 0)}", p, h) for m, p in row.items() for h in (None, "top")] + [(m, p, None) for m, p in {**near, **(TRUE if k != "late" else {})}.items()]
                M = [{"mark": m, "image": [round(v, 1) for v in uv], **({"at": h} if h else {})} for m, p, h in L if m != "post-8" and (uv := eye.project(*p, 1.8 if h else 0)) and 0 < uv[0] < 2000 and 0 < uv[1] < 1500]
                P.append({"id": k, "name": k, "image": [2000, 1500], "device": "phone", "points": [], "marks": M})
            marks += [{"id": m, "name": m} for m in [*posts, *near]]
            return P, marks, [*ties, {"kind": "tall", "marks": list(posts), "metres": 1.8}]
        for shift in (0, 1):
            rows = net.adjust(*scene(False, shift))["shiftable"]
            self.assertTrue(rows, shift)
            self.assertEqual(({tuple(o["photos"]) for o in rows}, rows[0]["marks"][0]), ({("late",)}, "post-1"))
        self.assertEqual(net.adjust(*scene(True))["shiftable"], [])

    def test_a_photo_put_aside_comes_back_once_the_others_agree(self):
        P, marks, ties = ground()
        s = {**net.sitefile.SETTINGS, "heights": None}
        n, *_ = net._settled(P[:3], marks, ties, s)
        m, names = net._joined(n, P[3], marks, ties, s)
        self.assertEqual((len(m.pics), names), (4, {}))
        self.assertLess(math.dist([m.pictures()[3][k] for k in "xy"], FROM["east"][:2]), .3)
        names = [p["mark"] for p in P[3]["marks"]]
        random.Random(2).shuffle(names)
        self.assertIsNone(net._joined(n, {**P[3], "marks": [{**p, "mark": k} for p, k in zip(P[3]["marks"], names)]}, marks, ties, s))

    def test_clicks_that_do_not_agree_as_well_as_they_say_widen_the_margins(self):
        wide = lambda px: sorted(m["margin_m"] for m in net.adjust(*ground(off=px), control=False)["marks"] if "x" in m)[7]
        self.assertGreater(wide(12), 2 * wide(1.5))

    def test_a_click_that_nothing_else_checks_says_so(self):
        P, marks, ties = ground()
        marks.append({"id": "once", "name": "once"})
        P[0]["marks"].append({"mark": "once", "image": [900, 900]})
        G = {(c, g["mark"], g.get("at")): g for c, L in net.adjust(P, marks, ties, control=False)["clicks"].items() for g in L}
        self.assertTrue(G["south", "once", None]["unchecked"])
        self.assertFalse(G["south", "p2", None]["unchecked"])

    def test_a_post_whose_foot_is_hidden_is_held_by_its_top_and_its_side(self):
        P, marks, ties = ground(hidden={(k, "p2", None) for k in FROM})
        for p in P[1]["marks"]:
            if p["mark"] == "p2":
                p["at"] = "side"
        r = net.adjust(P, marks, ties, control=False)
        self.assertLess(off(r)["p2"], .15)

    def test_a_side_is_read_on_the_row_where_it_was_clicked(self):
        for lens in (None, "cylinder", "fisheye"):
            eye = Camera({"x": 0, "y": 0, "height_m": 2.3, "yaw_deg": 0, "pitch_deg": 24, "roll_deg": 2, "focal_px": 1370, "image": [1920, 1080], **({"lens": lens} if lens else {})})
            for z in (.2, 1.1):  # an upright thing leans in a photo that looks down
                u, v = eye.project(-5, -12, z)
                for got, want in zip(eye.upright(u, v, -5, -12), (u, v)):
                    self.assertAlmostEqual(got, want, places=6)
        self.assertGreater(abs(eye.project(-5, -12, .2)[0] - eye.project(-5, -12, 2.3)[0]), 5)

    def test_a_post_of_which_only_the_side_shows_is_placed_from_a_photo_that_looks_down(self):
        P, marks, ties = ground()
        marks.append({"id": "trunk", "name": "trunk"})
        for c, z in zip(P, (.4, .9, .6, 1.2)):  # halfway up, its foot hidden, never at the same height
            (x, y, yaw) = FROM[c["id"]]
            eye = Camera({"x": x, "y": y, "height_m": 1.6, "yaw_deg": yaw, "pitch_deg": 10, "roll_deg": 1.5, "focal_px": 1450, "distortion": -.04, "image": [2000, 1500]})
            if (uv := eye.project(15.5, 16.5, z)) and 0 < uv[0] < 2000 and 0 < uv[1] < 1500:
                c["marks"].append({"mark": "trunk", "image": list(uv), "at": "side"})
        self.assertGreater(sum(p["mark"] == "trunk" for c in P for p in c["marks"]), 1)
        r = net.adjust(P, marks, ties, control=False)
        trunk = r["marks"][-1]
        self.assertLess(math.dist((trunk["x"], trunk["y"]), (15.5, 16.5)), .15)
        self.assertLess(max(g["px"] for G in r["clicks"].values() for g in G if g["mark"] == "trunk"), 4)

    def test_a_result_that_places_fewer_marks_is_not_better_for_its_smaller_gaps(self):
        P, marks, ties = ground()
        full, some = (net._settled(P, M, T, {**net.sitefile.SETTINGS, "heights": None})[0] for M, T in ((marks, ties), (marks, [])))
        del some.marks["s1"]
        self.assertLess(full.gaps_with(some), full.gaps_with(full))
        self.assertAlmostEqual(full.gaps_with(full), full.low)

    def test_an_outline_a_little_shifted_keeps_its_shape(self):
        P, marks, ties = ground()
        for m in marks:
            if "ground" in m:
                m["ground"][0] += .1
        r = net.adjust(P, marks, ties, control=False)
        x = {m["id"]: m["x"] for m in r["marks"]}
        self.assertAlmostEqual(x["c2"] - x["c1"], 4, delta=.08)

    def test_a_known_distance_gives_the_scale_where_no_outline_does(self):
        P, marks, ties = ground()
        for m, shift in zip((m for m in marks if "ground" in m), ((-.4, .3), (.5, 0), (.3, .4), (-.3, -.4))):  # placed by eye
            del m["outline"]
            m["ground"], m["sure_m"] = [v + d for v, d in zip(m["ground"], shift)], .8
        ties += [{"kind": "apart", "marks": ["p1", "p2"], "metres": 2.5, "sure_m": .02}, {"kind": "line", "marks": list(POSTS), "even": True, "sure_m": .02}]
        q = {m["id"]: (m["x"], m["y"]) for m in net.adjust(P, marks, ties, control=False)["marks"]}
        self.assertAlmostEqual(math.dist(q["p1"], q["p4"]), 7.5, delta=.1)
        self.assertAlmostEqual(math.dist(q["c1"], q["c2"]), 4, delta=.12)

    def test_a_post_taken_for_its_neighbour_shows_in_the_whole(self):
        P, marks, ties = ground()
        right = adjusted(P, marks, ties, control=False)["misfit"]
        shift = {"p1": "p2", "p2": "p3", "p3": "p4"}
        P[2]["marks"] = [{**p, "mark": shift.get(p["mark"], p["mark"])} for p in P[2]["marks"] if p["mark"] != "p4"]
        r = net.adjust(P, marks, ties, control=False)
        self.assertTrue(r["aside"] or r["misfit"] > 2 * right, r["misfit"])

    def test_a_cropped_photo_is_laid_once_its_centre_is_told(self):
        P, marks, ties = ground()
        P[1] = {**P[1], "image": [1700, 1500], "centre": [700, 750], "marks": [{**p, "image": [p["image"][0] - 300, p["image"][1]]} for p in P[1]["marks"] if p["image"][0] > 300], "known": {"focal_px": [1450, 20]}}
        del P[1]["device"]
        r = net.adjust(P, marks, ties, control=False)
        self.assertLess(max(off(r).values()), .15)

    def test_clicks_that_move_what_is_certain_are_told_with_their_photo(self):
        P, marks, ties = ground()
        self.assertEqual(adjusted(P, marks, ties)["strayed"], [])
        P = [c for c in P if c["id"] in ("south", "east")]  # few photos, and what is known is clicked two metres beside in one of them
        for c in P:
            eye = Camera({**dict(zip(("x", "y", "yaw_deg"), FROM[c["id"]])), "height_m": 1.6, "pitch_deg": 10, "roll_deg": 1.5, "focal_px": 1450, "distortion": -.04, "image": [2000, 1500]})
            for p in c["marks"]:
                if p["mark"] in CABIN:
                    x, y = CABIN[p["mark"]]
                    p["image"] = [round(v, 1) for v in eye.project(x + 1.5, y)]
        o, = net.adjust(P, [{**m, "sure_m": .1} if m["id"] in CABIN else {**m, "ground": list(TRUE[m["id"]]), "sure_m": .1} for m in marks], ties)["strayed"]
        self.assertEqual((o["kind"], o["name"], o["sure_m"]), ("outline", "cabin", .1))
        self.assertGreater(o["off_m"], .3)

    def test_a_size_the_photos_contradict_is_told_with_what_they_find(self):
        P, marks, ties = ground()
        self.assertEqual(adjusted(P, marks, ties)["contradicted"], [])
        a, b = "p1", "p2"
        true = math.dist(TRUE[a], TRUE[b])
        o, = net.adjust(P, marks, [*ties, {"kind": "apart", "marks": [a, b], "metres": round(true + .6, 2), "sure_m": .01}], control=False)["contradicted"]
        self.assertEqual((o["kind"], o["marks"]), ("apart", [a, b]))
        self.assertAlmostEqual(o["found_m"], true, delta=.1)

    def test_a_tie_told_from_the_slopes_moves_what_it_moves_when_all_is_adjusted_again(self):
        P, marks, ties = ground()
        r = adjusted(P, marks, ties)
        n = net.held(r["photos"], r["marks"], ties)[0].run()
        at, foreseen = n.places(), net._foreseen(n, n.spread())
        for k in range(len(ties)):
            again = net._rest((("tie", k), None), n.pictures(), marks, ties, at, n.s).places()
            for m, q in again.items():
                j = n.where["mark", m]
                self.assertLess(math.dist(q[:2], [n.x[j + a] + foreseen["tie", k][j + a] for a in (0, 1)]), .02, (ties[k], m))

    def test_what_is_known_of_marks_holds_though_one_of_them_has_no_place(self):
        P, marks, _ = ground()
        n = lambda ties, at: net.Net([], marks, ties, {k: [*TRUE[k], 0, 1.8] for k in at}, net.sitefile.SETTINGS)
        line = {"kind": "line", "marks": list(POSTS)}
        self.assertEqual(len(n([], POSTS).tie(line, n([line], POSTS).x)), 2)
        for t, at, rows in ((line, ("p1", "p2", "p4"), 1), (line, ("p1", "p2"), 0), ({**line, "even": True}, ("p1", "p2", "p3"), 2), ({**line, "even": True}, ("p1", "p2", "p4"), 0), ({"kind": "tall", "marks": list(POSTS), "metres": 1.8}, ("p1",), 1)):
            q = n([t], at)
            self.assertEqual(len(q.tie(t, q.x)), rows, (t, at))

    def test_the_corner_nobody_sees_is_told_by_the_three_others(self):
        P, marks, ties = ground()
        P = [{**c, "marks": [p for p in c["marks"] if p["mark"] != "c4"]} for c in P]
        marks = [{"id": "c4", "name": "c4"} if m["id"] == "c4" else m for m in marks]
        right = [{"kind": "square", "marks": list(q)} for q in (("c1", "c2", "c3"), ("c2", "c3", "c4"), ("c3", "c4", "c1"))]
        long = [{"kind": "apart", "marks": list(q), "metres": m} for *q, m in (("c1", "c2", 4), ("c3", "c4", 4), ("c2", "c3", 3), ("c4", "c1", 3), ("c1", "c3", 5), ("c2", "c4", 5))]
        for known, placed in ((right, True), (long, True), (right[:2], False)):
            m = next(m for m in net.adjust(P, marks, ties + known)["marks"] if m["id"] == "c4")
            self.assertEqual("x" in m, placed)
            if placed:
                self.assertLess(math.dist((m["x"], m["y"]), TRUE["c4"]), m["margin_m"])
                self.assertEqual((m["views"], m["sure"]), (0, False))

    def test_what_is_as_high_as_something_placed_needs_one_photo_only(self):
        P, marks, ties = ground()
        eye = {k: Camera({"x": x, "y": y, "height_m": 1.6, "yaw_deg": yaw, "pitch_deg": 10, "roll_deg": 1.5, "focal_px": 1450, "distortion": -.04, "image": [2000, 1500]}) for k, (x, y, yaw) in FROM.items()}
        window = {"w1": (10.5, 13, 2.2), "w2": (13, 13, 2.2)}
        for c in P:
            c["marks"] += [{"mark": k, "image": uv} for k, q in window.items() if (k == "w1" or c["id"] == "south") and (uv := eye[c["id"]].project(*q)) and 0 < uv[0] < 2000 and 0 < uv[1] < 1500]
        marks += [{"id": k, "name": k, "raised": True} for k in window]
        for known, placed in (([], False), ([{"kind": "level", "marks": ["w2", "w1"]}], True)):
            m = next(m for m in net.adjust(P, marks, ties + known, control=False)["marks"] if m["id"] == "w2")
            self.assertEqual("x" in m, placed)
        self.assertLess(math.dist((m["x"], m["y"], m["z"]), window["w2"]), .2)

    def test_a_window_on_a_known_wall_needs_one_photo_only(self):
        P, marks, ties = ground()
        eye = Camera({"x": 11, "y": 23, "height_m": 1.6, "yaw_deg": 5, "pitch_deg": 10, "roll_deg": 1.5, "focal_px": 1450, "distortion": -.04, "image": [2000, 1500]})
        P[0]["marks"].append({"mark": "w", "image": eye.project(12.4, 13, 2.2)})
        marks.append({"id": "w", "name": "w", "raised": True})
        for known, placed in (([], False), ([{"kind": "line", "marks": ["c3", "w", "c4"]}], True)):
            m = next(m for m in net.adjust(P, marks, ties + known)["marks"] if m["id"] == "w")
            self.assertEqual("x" in m, placed)
        self.assertLess(math.dist((m["x"], m["y"], m["z"]), (12.4, 13, 2.2)), .15)
        along = net._met(eye, [1000, 750], [11, 13], [11.2, 5])
        self.assertIsNone(along)  # a wall seen end on tells nothing

    def test_a_height_shared_by_several_is_supposed_once(self):
        P, marks, _ = ground(slope=lambda x, y: .8)
        level = {"kind": "level", "marks": ["s2", "s6", "hidden"]}
        marks = [{k: v for k, v in m.items() if k not in ("ground", "outline")} for m in marks]
        n = lambda marks, ties: net.Net(P[:0], marks, ties, {m["id"]: [1, 1, .8, 2] for m in marks}, {**net.sitefile.SETTINGS, "ground_level_m": .5})
        pull = lambda q: sum(d[i] ** 2 for e, d, who in q.known(q.x) for k in level["marks"][:2] for i in [q.where["mark", k] + 2] if i in d and len(d) == 1)
        two = [m for m in marks if m["id"] in level["marks"]]
        loose, tied = n(two, []), n(two, [{**level, "marks": level["marks"][:2]}])
        for q in (loose, tied):
            q.shown = {"s2", "s6"}
        self.assertAlmostEqual(pull(tied), pull(loose) / 2)
        q = n([*two, {"id": "hidden", "name": "hidden"}], [level])
        i = q.where["mark", "hidden"] + 2
        self.assertAlmostEqual(next(e for e, d, _ in q.known(q.x) if list(d) == [i]), 0)  # nothing shows it: not drawn to the zero of the plan

    def test_a_right_angle_and_its_slopes(self):
        t, _ = {"kind": "square", "marks": ["c1", "c2", "s4"]}, 0
        n = net.Net([], ground()[1], [t], {k: [*TRUE[k], 0, 1] for k in t["marks"]}, net.sitefile.SETTINGS)
        (e, d), = n.tie(t, n.x)
        self.assertAlmostEqual(abs(e) * .05, 3, delta=1e-6)  # s4 is 3 m beside the corner c2, along the wall
        for j, v in d.items():
            x = list(n.x)
            x[j] += 1e-5
            self.assertAlmostEqual((n.tie(t, x)[0][0] - e) / 1e-5, v, delta=1e-2)
        self.assertEqual(net.errors({"marks": ground()[1], "ties": [t]}), [])
        self.assertTrue(net.errors({"marks": ground()[1], "ties": [{**t, "marks": ["c1", "c2"]}]}))

    def test_a_photo_from_a_window_is_not_pulled_down_to_eye_height(self):
        P, marks, ties = ground()
        eye = Camera({"x": 12, "y": 11.5, "height_m": 5, "yaw_deg": 180, "pitch_deg": 25, "roll_deg": 1, "focal_px": 1450, "distortion": -.04, "image": [2000, 1500]})
        seen = [{"mark": k, "image": [round(v, 1) for v in uv]} for k, p in TRUE.items() if (uv := eye.project(*p)) and 0 < uv[0] < 2000 and 0 < uv[1] < 1500]
        r = net.adjust([*P, {"id": "window", "name": "window", "image": [2000, 1500], "device": "phone", "points": [], "marks": seen}], marks, ties, control=False)
        self.assertAlmostEqual(r["photos"][-1]["height_m"], 5, delta=.1)

    def test_a_mark_that_could_be_anywhere_has_no_place(self):
        P, marks, ties = ground()
        P[0]["marks"].append({"mark": "far", "image": [1000, 540]})  # close under the horizon, seen once
        r = net.adjust(P, [*marks, {"id": "far", "name": "far"}], ties)
        self.assertEqual(r["lost"], ["far"])
        self.assertNotIn("x", next(m for m in r["marks"] if m["id"] == "far"))

    def test_a_bad_result_kept_does_not_mislead_the_next_one(self):
        P, marks, ties = ground()
        good = adjusted(P, marks, ties, control=False)
        laid = [{**c, "x": c["x"] + 9, "yaw_deg": c["yaw_deg"] + 120} for c in good["photos"]]
        spoilt = [{**m, "x": 20 - m["x"] / 2, "y": m["y"] + 6} for m in good["marks"]]
        self.assertLess(max(off(net.adjust(laid, spoilt, ties, control=False)).values()), .15)

    def test_a_click_in_doubt_does_not_place_again_the_photos_that_agree(self):
        P, marks, ties = ground()
        next(p for p in P[0]["marks"] if p["mark"] == "s1")["image"][0] += 150
        kept = net.adjust(P, marks, ties, control=False)
        with unittest.mock.patch.object(photos, "place", wraps=photos.place) as place:
            again = net.adjust(kept["photos"], kept["marks"], ties, control=False)
        self.assertEqual([c.args[0]["id"] for c in place.call_args_list], ["south"])
        self.assertLess(max(off(again).values()), .15)
        turned = [{**c, "x": c["x"] + 9, "yaw_deg": c["yaw_deg"] + 120} if c["id"] == "west" else c for c in kept["photos"]]
        self.assertLess(max(off(net.adjust(turned, kept["marks"], ties, control=False)).values()), .15)

    def test_marks_on_one_line_do_not_hold_a_photo(self):
        self.assertTrue(net._in_line([[7, 16], [9.5, 16.05], [12, 16], [14.5, 15.98]]))
        self.assertFalse(net._in_line([[7, 16], [9.5, 16.05], [12, 16], [10, 13]]))

    def test_a_slope_without_a_survey_is_found_by_the_photos(self):
        P, marks, ties = ground(slope=lambda x, y: .08 * (y - 11.5))
        flat, free = (max(off(net.adjust(P, marks, ties, {"ground_level_m": v}, control=False)).values()) for v in (.05, .5))
        self.assertLess(free, .6 * flat)

    def test_nothing_known_on_the_plan_places_nothing(self):
        P, marks, ties = ground()
        with self.assertRaisesRegex(ValueError, "three marks known"):
            net.adjust(P, [{"id": m["id"], "name": m["name"]} for m in marks], ties)


class OtherDataTest(unittest.TestCase):
    """What else can be had of a site holds the photos too: views from above, a survey of the ground."""

    def above(self, seen, **more):
        eye = photos.Above({"image": [1200, 1200], "x": 12, "y": 13, "metres_px": .025, "turn_deg": 7})
        return {"id": "sky", "name": "sky", "view": "above", "image": [1200, 1200], "points": [], "marks": [{"mark": k, "image": [round(v, 1) for v in eye.project(*TRUE[k])]} for k in seen], **more}

    def test_a_view_from_above_holds_the_photos_when_no_outline_is_known(self):
        P, marks, ties = ground()
        for m in marks:
            for k in ("ground", "outline", "sure_m"):
                m.pop(k, None)
        with self.assertRaises(ValueError):
            net.adjust(P, marks, ties, control=False)
        sky = self.above(("s1", "s2", "s3", "s4", "s5"), x=12, y=13, metres_px=.025, turn_deg=7, known={"x": [12, .05], "y": [13, .05], "metres_px": [.025, .0001], "turn_deg": [7, .1]})
        self.assertEqual(photos.errors([sky]), [])
        r = net.adjust(P + [sky], marks, ties, control=False)
        self.assertEqual(r["left"], [])
        self.assertLess(max(off(r).values()), .15)
        self.assertLess(max(g["cm"] for g in r["clicks"]["sky"]), 15)

    def test_a_view_from_above_laid_by_hand_misleads_nobody(self):
        P, marks, ties = ground()
        r = net.adjust(P + [self.above(("s1", "s2", "s3", "s4"), x=20, y=2, metres_px=.09, turn_deg=0)], marks, ties, control=False)
        sky = r["photos"][-1]
        self.assertLess(max(off(r).values()), .15)
        self.assertLess(math.dist((sky["x"], sky["y"]), (12, 13)), .1)
        self.assertAlmostEqual(sky["turn_deg"], 7, delta=.3)

    def grid(self, f, origin, step=1, n=60):
        E, N = origin["place"][0] - 20, origin["place"][1] - 45
        t = math.radians(origin.get("turn_deg", 0))
        def h(e, m):  # the height at a place of the survey, told from the plan
            e, m = e - origin["place"][0], m - origin["place"][1]
            return f(origin["plan"][0] + e * math.cos(t) - m * math.sin(t), origin["plan"][1] - e * math.sin(t) - m * math.cos(t))
        rows = [" ".join(f"{100 + h(E + i * step, N + j * step):.4f}" for i in range(n)) for j in range(n - 1, -1, -1)]
        return f"ncols {n}\nnrows {n}\nxllcenter {E}\nyllcenter {N}\ncellsize {step}\nNODATA_value -9999\n" + "\n".join(rows)

    def test_a_survey_of_the_ground_gives_the_height_of_any_place(self):
        slope = lambda x, y: .03 * x - .05 * y
        for turn in (0, 25):
            o = {"place": [5000, 7000], "plan": [2, 3], "turn_deg": turn}
            g = net.survey(self.grid(slope, o), o, {"width_m": 26, "height_m": 26}, zero=100)
            for p in ((2, 3), (20, 5), (8.3, 21.7)):
                self.assertAlmostEqual(net.height_at(g, *p), slope(*p), delta=.005, msg=(turn, p))
        lines = self.grid(slope, o).split("\n")
        i = next(i for i, line in enumerate(lines[6:], 6) if i == 6 + 59 - 40)
        for k in (i, i + 1):  # a hole in the survey: the ground beside, not a cliff
            row = lines[k].split()
            lines[k] = " ".join("-9999" if 20 < n < 24 else v for n, v in enumerate(row))
        g = net.survey("\n".join(lines), o, {"width_m": 26, "height_m": 26}, zero=100)
        E = [abs(net.height_at(g, x / 2, y / 2) - slope(x / 2, y / 2)) for x in range(4, 50) for y in range(4, 50)]
        self.assertLess(max(E), .15)
        self.assertGreater(max(E), .001)
        self.assertEqual(net.height_at(None, 1, 1), 0)
        self.assertAlmostEqual(net.survey(self.grid(slope, o), o, {"width_m": 26, "height_m": 26})["zero"], 100 + slope(2, 3), places=3)
        with self.assertRaises(ValueError):
            net.survey(self.grid(slope, o), {"place": [0, 0], "plan": [0, 0]}, {"width_m": 26, "height_m": 26})

    def test_photos_on_a_slope_are_right_with_the_survey_and_wrong_without(self):
        slope = lambda x, y: .05 * (x - 12)
        P, marks, ties = ground(slope=slope)
        o = {"place": [5000, 7000], "plan": [0, 0]}
        g = net.survey(self.grid(slope, o), o, {"width_m": 26, "height_m": 26}, zero=100)
        for c in P:  # seen once: only the height of the ground tells how far it is
            c["marks"] = [m for m in c["marks"] if m["mark"] != "s4" or c["id"] == "west"]
        flat, known = (off(net.adjust(P, marks, ties, control=False, heights=h))["s4"] for h in (None, g))
        self.assertLess(known, .25)  # a click is worth 0.2 m that far away
        self.assertGreater(flat, 3 * known)

    def test_a_survey_that_smooths_a_step_does_no_worse_than_none(self):
        step = lambda x, y: .8 * (y > 14.5) + .8 * (x > 15)  # a terrace a metre and a half from the cabin, a wall a metre from it
        P, marks, ties = ground(slope=step)
        o = {"place": [5000, 7000], "plan": [0, 0]}
        smooth = lambda x, y: sum(step(x + a / 2, y + b / 2) for a in (-1, 0, 1) for b in (-1, 0, 1)) / 9
        g = net.survey(self.grid(smooth, o), o, {"width_m": 26, "height_m": 26}, zero=100)
        without, known = (sum(off(net.adjust(P, marks, ties, s, control=False, heights=h)).values()) for h, s in ((None, {"ground_level_m": .5}), (g, None)))
        self.assertLess(known, without + .05)  # for fourteen marks together


class NextTest(unittest.TestCase):
    """What to do next, from a result that was accepted."""

    def test_a_click_a_little_wrong_shows_against_all_the_others(self):
        P, marks, ties = ground()
        self.assertEqual([g for G in adjusted(P, marks, ties, control=False)["clicks"].values() for g in G if g["doubt"]], [])
        next(p for p in P[1]["marks"] if p["mark"] == "s5")["image"][1] += 25
        r = net.adjust(P, marks, ties, control=False)
        self.assertEqual(net.doubts(net.held(r["photos"], r["marks"], ties))[0]["mark"], "s5")

    def test_a_mark_not_clicked_is_expected_where_it_is(self):
        P, marks, ties = ground(hidden={("east", "s3", None), ("west", "s2", None)})
        r = net.adjust(P, marks, ties, control=False)
        true = {(c["id"], p["mark"]): p["image"] for c in ground(off=0)[0] for p in c["marks"] if not p.get("at")}
        found = {(g["photo"], g["mark"]): g for g in net.suggest(net.held(r["photos"], r["marks"], ties)) if "at" not in g}
        for k in (("east", "s3"), ("west", "s2")):
            self.assertLess(math.dist(found[k]["image"], true[k]), found[k]["around_px"])
        r["photos"][1]["unseen"] = [{"mark": "s2"}]
        self.assertNotIn(("west", "s2"), {(g["photo"], g["mark"]) for g in net.suggest(net.held(r["photos"], r["marks"], ties))})

    def test_a_known_mark_clicked_nowhere_is_one_to_look_for(self):
        P, marks, ties = ground(hidden={(p, "s3", None) for p in ("north", "east", "south", "west")})
        for m in marks:
            if m["id"] == "s3":
                m.update(ground=list(TRUE["s3"][:2]), sure_m=.1)
        for p in P:
            p["marks"] = [c for c in p["marks"] if c["mark"] != "s3"]
        r = net.adjust(P, marks, ties, control=False)
        self.assertIn("s3", {g["mark"] for g in net.suggest(net.held(r["photos"], r["marks"], ties))})

    def test_posts_named_one_too_far_in_one_photo_are_named_in_full(self):
        P, marks, ties = ground(3)
        self.assertIsNone(net.adjust(P, marks, ties)["odd"])
        wrong = {"p1": "p2", "p2": "p3", "p3": "p4"}
        P[2]["marks"] = [{**p, "mark": wrong.get(p["mark"], p["mark"])} for p in P[2]["marks"] if p["mark"] != "p4"]
        r = net.adjust(P, marks, ties)
        odd, = r["aside"]
        self.assertEqual((odd["photo"], {q["mark"]: q["is"] for q in odd["names"]}), ("north", {v: k for k, v in wrong.items()}))
        self.assertLess(max(off(r).values()), .2)  # and the others are not spoilt by it

    def test_a_photo_added_is_not_blamed_for_the_gaps_of_the_others(self):
        P, marks, ties = ground(off=14)  # clicked in haste
        P[3]["marks"] = ground(off=0)[0][3]["marks"][:5]
        r = net.adjust(P[:3], marks, ties, control=False)
        self.assertGreater(r["misfit"] / 4 / 5, 10)  # more than would put aside a photo of five clicks
        done, _, left, aside = net.start([*r["photos"], P[3]], r["marks"], ties, {**net.sitefile.SETTINGS, "heights": None})
        self.assertEqual((len(done), left, aside), (4, [], []))

    def test_the_middle_of_a_cropped_photo_is_found(self):
        cut, rnd = (500, 300), random.Random(1)
        P, marks, ties = ground(off=0)
        for c in P:  # taken by the same phone, the left and the top cut off
            eye = Camera({**dict(zip(("x", "y", "yaw_deg"), FROM[c["id"]])), "height_m": 1.6, "pitch_deg": 10, "roll_deg": 1.5, "focal_px": 1450, "distortion": -.04, "image": [2000, 1500]})
            tall = {p["mark"] for p in c["marks"] if p.get("at")}
            seen = [(m, at, eye.project(*q, z)) for m, q in TRUE.items() for at, z in [(None, 0)] + [("top", 1.8)] * (m in tall)]
            c["marks"] = [{"mark": m, "image": [round(v + rnd.gauss(0, 1.5) - o, 1) for v, o in zip(uv, cut)], **({"at": at} if at else {})} for m, at, uv in seen if uv and 500 < uv[0] < 2000 and 300 < uv[1] < 1500]
            c["image"] = [1500, 1200]
        self.assertGreater(max(off(net.adjust(P, marks, ties, control=False)).values()), .15)
        r = net.adjust([{**c, "cropped": True} for c in P], marks, ties, control=False)
        self.assertLess(max(off(r).values()), .1)
        self.assertEqual(photos.errors(r["photos"]), [])

    def test_the_photo_advised_brings_what_it_promises(self):
        P, marks, ties = ground(2, 3)
        P = [c for c in P if c["id"] not in ("north", "east")]
        r = net.adjust(P, marks, ties)
        around = [(x, y) for x in range(0, 25, 4) for y in range(0, 25, 4) if not (9 < x < 15 and 9 < y < 14)]
        shot = net.advise(net.held(r["photos"], r["marks"], ties), around, count=1)[0]
        eye, rnd = Camera({"x": shot["x"], "y": shot["y"], "height_m": 1.6, "yaw_deg": shot["yaw_deg"], "pitch_deg": 10, "roll_deg": 1, "focal_px": 1450, "distortion": -.04, "image": [2000, 1500]}), random.Random(5)
        M = [{"mark": k, "image": [round(v + rnd.gauss(0, 3), 1) for v in uv]} for k, q in TRUE.items() if (uv := eye.project(*q)) and 0 < uv[0] < 2000 and 0 < uv[1] < 1500]
        after = {m["id"]: m["margin_m"] for m in net.adjust([*P, {"id": "new", "name": "new", "image": [2000, 1500], "device": "phone", "points": [], "marks": M}], marks, ties)["marks"]}
        best = shot["gains"][0]
        self.assertGreater(best["from_m"], .2)
        self.assertLess(after[best["mark"]], best["from_m"] / 2)
        self.assertLess(after[best["mark"]], best["to_m"] * 1.5)


class BaseTest(unittest.TestCase):
    EXTENT = {"width_m": 60, "height_m": 60}

    def test_an_aerial_image_lies_where_its_world_file_says(self):
        origin = {"place": [501000, 202000], "plan": [20, 30], "turn_deg": 0}
        c = net.aerial([1000, 800], "0.1\n0\n0\n-0.1\n500980.05\n202029.95\n", origin, .3, self.EXTENT)
        eye = photos.eye({**c, "image": [1000, 800]})
        self.assertLess(math.dist(eye.ground(200, 300)[:2], (20, 30)), .001)  # the place of the plan
        self.assertLess(math.dist(eye.ground(300, 300)[:2], (30, 30)), .001)  # ten metres east of it
        self.assertLess(math.dist(eye.ground(200, 200)[:2], (20, 20)), .001)  # ten metres north: up the plan
        self.assertEqual(net.aerial([1000, 800], [500980, 201950, 501080, 202030], origin, .3, self.EXTENT)["known"]["x"], c["known"]["x"])

    def test_an_aerial_image_kept_smaller_lies_in_the_same_place(self):
        origin = {"place": [501000, 202000], "plan": [20, 30], "turn_deg": 0}
        c = net.aerial([1000, 800], [500980, 201950, 501080, 202030], origin, .3, self.EXTENT, .5)
        self.assertLess(math.dist(photos.eye({**c, "image": [500, 400]}).ground(100, 150)[:2], (20, 30)), .001)

    def test_on_a_plan_that_is_turned(self):
        origin = {"place": [501000, 202000], "plan": [20, 30], "turn_deg": 30}
        eye = photos.eye({**net.aerial([1000, 800], [500980, 201950, 501080, 202030], origin, .3, self.EXTENT), "image": [1000, 800]})
        square = {"type": "LineString", "coordinates": [[501000, 202000], [501010, 202000], [501010, 202010]]}  # an outline falls on what the image shows
        for uv, m in zip(((200, 300), (300, 300), (300, 200)), net.outlines(square, origin, "o", .1)["marks"]):
            self.assertLess(math.dist(eye.ground(*uv)[:2], m["ground"]), .002)

    def test_an_image_in_degrees_or_elsewhere_is_refused(self):
        origin = {"place": [10.5, 45.5], "plan": [20, 30]}
        with self.assertRaisesRegex(ValueError, "in metres"):
            net.aerial([1000, 1000], [10.4995, 45.4995, 10.5005, 45.5005], origin, .3, self.EXTENT)
        with self.assertRaisesRegex(ValueError, "beside the plan"):
            net.aerial([1000, 800], [500980, 201950, 501080, 202030], {"place": [502000, 202000], "plan": [0, 0]}, .3, self.EXTENT)


class RoundTest(unittest.TestCase):
    def test_a_round_thing_from_points_of_its_edge(self):
        turn, rnd = math.radians(30), random.Random(2)
        P = [(19 + 1.5 * math.cos(t) * math.cos(turn) - math.sin(t) * math.sin(turn) + rnd.gauss(0, .01), 13 + 1.5 * math.cos(t) * math.sin(turn) + math.sin(t) * math.cos(turn) + rnd.gauss(0, .01)) for t in (0, .9, 1.7, 2.6, 3.5, 4.3, 5.4)]
        x, y, a, b, angle = net.rounded(P)
        if a < b:
            a, b, angle = b, a, angle + 90
        for got, true, near in ((x, 19, .03), (y, 13, .03), (a, 3, .06), (b, 2, .06), (angle % 180, 30, 3)):
            self.assertAlmostEqual(got, true, delta=near)
        self.assertAlmostEqual(net.rounded([(1, 0), (0, 1), (-1, 0)], circle=True)[2], 2, places=5)
        for wrong in ([(0, 0), (1, 0), (2, 0), (3, 0), (4, 0)], P[:4]):
            with self.assertRaises(ValueError):
                net.rounded(wrong)


class SlopeTest(unittest.TestCase):
    def test_photos_laid_on_a_slope_agree_with_one_another(self):
        slope = lambda x, y: -.04 * (x - 10)
        marks = [{"id": f"{x}-{y}", "x": x, "y": y, "z": slope(x, y)} for x in range(4, 22, 3) for y in range(4, 22, 3)]
        height, flat, level = photos.relief(marks), [], []
        for x, y, yaw in FROM.values():
            eye = Camera({"x": x, "y": y, "height_m": 1.6 + slope(x, y), "yaw_deg": yaw, "pitch_deg": 10, "roll_deg": 0, "focal_px": 1450, "image": [2000, 1500]})
            true = eye.project(12, 12, slope(12, 12))
            flat.append(math.dist(eye.project(12, 12), true))
            level.append(math.dist(eye.project(12, 12, height(12, 12)), true))
        self.assertGreater(max(flat), 5 * max(level))
        self.assertEqual(photos.relief([{"id": "roof", "x": 1, "y": 1, "z": 3, "raised": True}])(1, 1), 0)

    def test_what_is_clicked_on_the_ground_of_a_photo_is_found_on_the_slope(self):
        marks = [{"id": f"{x}-{y}", "x": x, "y": y, "z": -.04 * x} for x in range(0, 16, 3) for y in range(0, 16, 3)]
        c = {"image": [2000, 1500], "x": 5, "y": 9, "height_m": 1.4, "yaw_deg": 0, "pitch_deg": 20, "roll_deg": 0, "focal_px": 1450, "distortion": 0}
        uv = Camera(c).project(6, 5, photos.relief(marks)(6, 5))
        near, sky = photos.spots(c, [uv, [1000, -2000]], marks)
        self.assertLess(math.dist(near[:2], (6, 5)), .02)
        self.assertGreater(near[2], 0)
        self.assertIsNone(sky)

    def test_a_photo_is_laid_on_the_slope(self):
        c = {"image": [2000, 1500], "x": 5, "y": 9, "height_m": 1.6, "yaw_deg": 0, "pitch_deg": 20, "roll_deg": 0, "focal_px": 1450, "distortion": 0}
        r = photos.lay(c, {"width_m": 10, "height_m": 10}, {"photo_step_m": 1}, lambda x, y: -.3)
        k = round(4 - r["y"]) * r["w"] + round(5 - r["x"])
        for got, want in zip(r["nodes"][k], Camera(c).project(5, 4, -.3)):
            self.assertAlmostEqual(got, want, delta=.1)


class KeptTest(unittest.TestCase):
    def test_two_marks_cannot_have_one_name(self):
        self.assertIn("two things need two names", net.errors({"marks": [{"id": "a", "name": "Post"}, {"id": "b", "name": "post "}]})[0])

    def test_what_is_wrong_is_told(self):
        P, marks, ties = ground()
        self.assertEqual(net.errors({"marks": marks, "ties": ties}, P) + photos.errors(P), [])
        for bad in ({"kind": "apart", "marks": ["p1", "p2"]}, {"kind": "near", "marks": ["p1"]}, {"kind": "line", "marks": ["p1", "p2"]}, {"kind": "tall", "marks": ["p1"]}, {"kind": "tall", "marks": ["zz"], "metres": 1}):
            self.assertEqual(len(net.errors({"marks": marks, "ties": [bad]})), 1, bad)
        self.assertIn("does not exist", net.errors({"marks": marks[1:]}, P)[0])
        for bad in ({"marks": [{"mark": "p1"}]}, {"known": {"focal_px": 3}}, {"centre": 4}, {"marks": P[0]["marks"][:1] * 2}):
            self.assertTrue(photos.errors([{**P[0], **bad}]), bad)

    def test_marks_are_kept_from_one_start_to_the_next(self):
        _, marks, ties = ground()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "site.json")
            self.assertEqual(net.load(path), {"marks": [], "ties": []})
            net.save(path, {"marks": marks, "ties": ties})
            self.assertEqual(net.load(path), {"marks": marks, "ties": ties})
            net.save(path, {"marks": [], "ties": []})
            self.assertEqual(net.load(path), {"marks": [], "ties": []})

    def test_what_is_drawn_on_a_mark_follows_it(self):
        E = [{"id": "f", "shape": {"form": "points", "points": [[1, 2], [5, 5]]}}, {"id": "r", "shape": {"form": "rectangle", "x": 1, "y": 2}}, {"id": "far", "shape": {"form": "ellipse", "x": 1, "y": 3}}]
        moved = net.follow(E, [{"id": "m", "x": 1.004, "y": 2}], [{"id": "m", "x": 1.3, "y": 2.1}])
        self.assertEqual(moved[0]["shape"]["points"], [[1.3, 2.1], [5, 5]])
        self.assertEqual(moved[1]["shape"], {"form": "rectangle", "x": 1.3, "y": 2.1})  # a post stands on its mark
        self.assertEqual(moved[2], E[2])

    def test_an_official_outline_in_degrees_or_in_metres(self):
        ring = [[0, 0], [10, 0], [10, 5], [0, 5], [0, 0]]
        far = {"type": "FeatureCollection", "features": [{"properties": {"name": "Barn"}, "geometry": {"type": "Polygon", "coordinates": [[[600000 + x, 900000 + y] for x, y in ring]]}}]}
        r = net.outlines(far, {"place": [600000, 900000], "plan": [3, 20]}, "Survey", .3)
        self.assertEqual([m["ground"] for m in r["marks"]], [[3, 20], [13, 20], [13, 15], [3, 15]])
        self.assertEqual({m["outline"] for m in r["marks"]}, {"Barn"})
        self.assertEqual(net.errors({"marks": r["marks"]}), [])
        m = 1 / 111320
        round_ = {"type": "Polygon", "coordinates": [[[30 + x * m, y * m] for x, y in ring]]}
        r = net.outlines(round_, {"place": [30, 0], "plan": [3, 20], "turn_deg": 90}, "Survey", .3)
        self.assertAlmostEqual(math.dist(r["marks"][0]["ground"], r["marks"][1]["ground"]), 10, delta=.01)
        self.assertLess(math.dist(r["marks"][1]["ground"], (3, 10)), .1)
        with self.assertRaises(ValueError):
            net.outlines(json.loads('{"type":"Point","coordinates":[1,2]}'), {"place": [0, 0], "plan": [0, 0]}, "x", .1)


if __name__ == "__main__":
    unittest.main()
