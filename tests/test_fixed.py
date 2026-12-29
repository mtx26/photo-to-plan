import copy
import functools
import importlib
import json
import math
import os
import random
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from photo_to_plan import __main__, fixed, lens, net, photos
from photo_to_plan import site as sitefile
from photo_to_plan.camera import Camera
from photo_to_plan.fit import crooked
from tests import test_ai, test_editor
from tests.test_net import POSTS, SLABS, TRUE, ground

try:
    from PIL import Image, ImageDraw
except ImportError:
    Image = None

EXAMPLE = Path(__file__).parents[1] / "examples" / "site.json"
SITE = {**sitefile.EMPTY, "extent": {"width_m": 26, "height_m": 26}}
EYE = {"x": 19.5, "y": 20.5, "height_m": 2.7, "yaw_deg": 318, "pitch_deg": 14, "roll_deg": 2, "focal_px": 1300, "distortion": 0, "lens": "cylinder", "image": [1920, 1080]}


def watched(off=.5, bend=None, unclicked=()):
    """The invented ground, seen by a fixed camera too, and all of it adjusted."""
    return copy.deepcopy(_watched(off, bend, unclicked))


@functools.lru_cache
def _watched(off, bend, unclicked):
    eye = {**{k: v for k, v in EYE.items() if k != "lens"}, "distortion": bend} if bend else EYE
    P, marks, ties = ground(off=off)
    rnd, cam, M = random.Random(4), Camera(eye), []
    for m, (x, y) in TRUE.items():
        for at, z in [(None, 0)] + [("top", 1.8)] * (m in POSTS):
            uv = cam.project(x, y, z)
            if uv and 0 < uv[0] < 1920 and 0 < uv[1] < 1080 and m not in unclicked:
                M.append({"mark": m, "image": [round(v + rnd.gauss(0, off), 2) for v in uv], **({"at": at} if at else {})})
    P.append({"id": "cam", "name": "gate image", "image": [1920, 1080], "device": "gate", "points": [], "marks": M, "known": {"height_m": [2.7, 1]}, **({"lens": eye["lens"]} if "lens" in eye else {})})
    r = net.adjust(P, marks, ties, control=False)
    return r["photos"], {"marks": r["marks"], "ties": ties}


class PlaceTest(unittest.TestCase):
    def test_a_camera_is_found_within_its_margin_and_draws_what_was_not_clicked(self):
        P, kept = watched(unclicked=("s4", "p2"))
        r = fixed.place(P, kept, SITE, None, "cam", [1280, 720])
        for k in ("x", "y", "height_m", "yaw_deg", "pitch_deg", "roll_deg"):
            self.assertLess(abs(r["camera"][k] - EYE[k]), 3 * r["margin"][k] + .02, k)
        self.assertLess(r["margin"]["x"], .3)
        got, true = Camera(r["camera"]), Camera(EYE)
        for m in ("s4", "p2"):  # used by nothing here
            a, b = got.project(*TRUE[m]), true.project(*TRUE[m])
            self.assertLess(math.dist([v * 1.5 for v in a], b), 4, m)
        self.assertEqual({tuple(p["ground"]) for p in r["camera"]["points"]} & {TRUE["p2"]}, set())
        self.assertGreater(len(r["camera"]["points"]), 3)
        self.assertTrue(all(0 <= v <= size for p in r["camera"]["points"] for v, size in zip(p["image"], (1280, 720))))
        self.assertIn("p2", {g["mark"] for g in r["find"]})

    def test_the_other_photos_that_show_the_camera_hold_its_place(self):
        P, kept = watched(off=2, unclicked=("s1", "s5", *POSTS))  # little in its own image
        off = lambda r: math.dist((r["camera"]["x"], r["camera"]["y"]), (EYE["x"], EYE["y"]))
        alone = fixed.place(P, kept, SITE, None, "cam")
        west = next(c for c in P if c["id"] == "west")
        self.assertEqual([g["photo"] for g in alone["shown_in"]], ["west", "north"])  # the closest first
        self.assertLess(math.dist(alone["shown_in"][0]["image"], Camera(west).project(EYE["x"], EYE["y"], EYE["height_m"])), 2 * alone["shown_in"][0]["around_px"])
        behind = fixed.place(P, kept, SITE, None, "cam", hidden=lambda c, *_: c["id"] == "west")["shown_in"]
        self.assertEqual([(g["photo"], g.get("maybe_hidden", False)) for g in behind], [("north", False), ("west", True)])
        kept["marks"].append({"id": "lens", "name": "its lens"})
        west["marks"].append({"mark": "lens", "at": "top", "image": [round(v + 1.5, 1) for v in Camera(west).project(EYE["x"], EYE["y"], EYE["height_m"])]})
        ties = [*kept["ties"], {"kind": "camera", "marks": ["lens"], "photo": "cam"}]
        self.assertEqual(net.errors({"marks": kept["marks"], "ties": ties}), [])
        r = net.adjust(P, kept["marks"], ties, control=False)
        self.assertEqual((r["left"], r["aside"]), ([], []))
        got = fixed.place(r["photos"], {"marks": r["marks"], "ties": ties}, SITE, None, "cam")
        self.assertLess(off(got), .5 * off(alone))
        self.assertTrue(all(got["margin"][k] < alone["margin"][k] for k in ("x", "y", "height_m")))
        self.assertEqual(([g["photo"] for g in got["shown_in"]], "outside" in got), (["north"], False))  # one photo gives a direction, not a place
        next(c for c in r["photos"] if c["id"] == "north")["marks"].append({"mark": "lens", "at": "top", "image": [round(v, 1) for v in Camera(next(c for c in P if c["id"] == "north")).project(EYE["x"], EYE["y"], EYE["height_m"])]})
        r = net.adjust(r["photos"], r["marks"], ties, control=False)
        got = fixed.place(r["photos"], {"marks": r["marks"], "ties": ties}, SITE, None, "cam")
        self.assertEqual(got["outside"]["photos"], ["north", "west"])
        self.assertLess(got["outside"]["apart_m"], .5)
        self.assertLess(off(got), .15)
        for wrong in ({"kind": "camera", "marks": ["lens"]}, {"kind": "camera", "marks": ["lens", "p1"], "photo": "cam"}, {"kind": "tall", "marks": ["p1"], "metres": 1, "photo": "cam"}):
            self.assertTrue(net.errors({"marks": kept["marks"], "ties": [wrong]}), wrong)

    def test_the_margin_and_the_marks_left_out_are_those_of_an_adjustment_made_again(self):
        P, kept = watched(off=2)
        n, at, _, marks, s = net.held(P, kept["marks"], kept["ties"])
        n.run(2)
        C, at, i = n.spread(), n.places(), n.where["photo", "cam"]
        for photo, mark in (("east", None), ("cam", "s4")):
            R = [(e, d, 1 if abs(e) < 2 else 2 / abs(e)) for e, d, who in n.clicks(n.x) if who and d and who[0] == photo and mark in (None, who[1])]
            moved, gaps = net.left_out(R, C, [*range(i, i + 6)])
            pics = [{**c, "marks": [p for p in c["marks"] if c["id"] != photo or mark and p["mark"] != mark]} for c in n.pictures()]
            again = net.Net([c for c in pics if c["marks"]], marks, kept["ties"], at, s).run(2)
            j = again.where["photo", "cam"]
            for a, b in zip(moved, (u - v for u, v in zip(again.x[j:j + 6], n.x[i:i + 6]))):
                self.assertLess(abs(a - b), .02 + .15 * abs(b))
            if mark:
                eye = photos.eye(next(c for c in again.pictures() if c["id"] == "cam"))
                uv, put = next(p["image"] for p in P[-1]["marks"] if p["mark"] == mark), eye.project(*again.places()[mark][:3])
                self.assertAlmostEqual(math.hypot(*gaps) * net._worth(P[-1], s), math.dist(uv, put), delta=.5)

    def test_a_wrong_click_is_told_and_the_honest_gap_shows_it(self):
        P, kept = watched()
        right = fixed.place(P, kept, SITE, None, "cam")
        self.assertFalse([g for g in right["clicks"] if g["doubt"]])
        self.assertLess(right["left_out_px"], 3)
        next(p for p in P[-1]["marks"] if p["mark"] == "s4" and not p.get("at"))["image"][0] += 60
        r = net.adjust(P, kept["marks"], kept["ties"], control=False)
        r = fixed.place(r["photos"], {**kept, "marks": r["marks"]}, SITE, None, "cam")
        self.assertEqual(r["clicks"][0]["mark"], "s4")
        self.assertTrue(r["clicks"][0]["doubt"])
        self.assertGreater(r["clicks"][0]["left_out_px"], 40)

    def test_clicks_made_since_the_adjustment_are_not_passed_in_silence(self):
        P, kept = watched()
        for p in P[-1]["marks"]:
            p["image"][0] += 80
        with self.assertRaisesRegex(ValueError, "adjust first"):
            fixed.place(P, kept, SITE, None, "cam")
        with self.assertRaisesRegex(ValueError, "not placed"):
            fixed.place([{k: v for k, v in c.items() if k != "x"} for c in P], kept, SITE, None, "cam")

    def test_the_clicks_tell_the_kind_of_lens_an_image_was_wrongly_set_right_for(self):
        P, kept = watched()  # drawn on a cylinder, and taken for a fisheye
        c, was = P[-1], {"image": [1920, 1080], "lens": "fisheye", "focal_px": 1300}
        size, to, _, k = lens.right([1920, 1080], (0, -1300))
        c.pop("lens")
        c.update(image=list(size), was=was, focal_px=1300 * k, distortion=0, known={"focal_px": [1300 * k, 65 * k]}, marks=[{**p, "image": to(p["image"])} for p in c["marks"]])
        r = net.adjust(P, kept["marks"], kept["ties"], control=False)
        self.assertIsNone(fixed.mistaken(r, kept["ties"], {}))  # this ground is small: all still agrees, and nothing is looked for
        bad = {**r, "misfit": 9999, "clicks": {**r["clicks"], "cam": [{**g, "px": 99} for g in r["clicks"]["cam"]]}}
        self.assertEqual(fixed.mistaken(bad, kept["ties"], {}), {"photo": "cam", "kind": "cylinder"})
        got = fixed.place(r["photos"], {**kept, "marks": r["marks"]}, SITE, None, "cam")["camera"]
        self.assertEqual(got["lens"], "cylinder")
        self.assertLess(math.dist((got["x"], got["y"]), (EYE["x"], EYE["y"])), .15)

    def test_an_image_set_right_gives_the_camera_as_it_films(self):
        eye = {**{k: v for k, v in EYE.items() if k != "lens"}, "distortion": -.12}
        P, kept = watched(bend=-.12)
        size, to, _, k = lens.right([1920, 1080], (-.12, 0))
        c = P[-1]
        c.update(image=list(size), was={"image": [1920, 1080], "distortion": -.12}, focal_px=c["focal_px"] * k, distortion=0, marks=[{**p, "image": to(p["image"])} for p in c["marks"]])
        r = net.adjust(P, kept["marks"], kept["ties"], control=False)
        got = fixed.place(r["photos"], {**kept, "marks": r["marks"]}, SITE, None, "cam", [1280, 720])["camera"]
        self.assertAlmostEqual(got["distortion"], -.12, delta=.02)
        for m in SLABS:
            if (b := Camera(eye).project(*TRUE[m])) and 0 < b[0] < 1920 and 0 < b[1] < 1080:
                self.assertLess(math.dist([v * 1.5 for v in Camera(got).project(*TRUE[m])], b), 4, m)


class ConvertTest(unittest.TestCase):
    def test_one_camera_told_for_an_image_of_another_size_or_a_part_of_it(self):
        for more in ({"lens": "cylinder", "distortion": -.02}, {"distortion": -.15}, {"lens": "fisheye"}):
            c = {**{k: v for k, v in EYE.items() if k != "lens"}, **more}
            for image, part in (([1280, 720], None), ([640, 360], None), ([1280, 720], [320, 0, 1600, 900]), ([960, 1080], [0, 0, 960, 1080])):
                got, way = fixed.converted(c, image, part)
                self.assertEqual("centre" in got, part is not None)
                for x, y, z in ((12, 14, 0), (15, 17, 1.8), (9, 11, 0), (16, 12, .5)):
                    a, b = Camera(c).project(x, y, z), Camera(got).project(x, y, z)
                    self.assertLess(math.dist(way(a), b), .01, (more, part))

    def test_an_image_that_cannot_be_the_same_one_is_refused(self):
        for image, part in (([640, 480], None), ([640, 360], [0, 0, 3000, 1000]), ([640, 360], [0, 0, 900, 900])):
            with self.assertRaises(ValueError):
                fixed.converted(EYE, image, part)

    def test_straight_things_turn_about_the_centre_of_a_cropped_image(self):
        c = {"x": 0, "y": 0, "height_m": 2.5, "yaw_deg": 0, "pitch_deg": 20, "roll_deg": 0, "focal_px": 500, "image": [1000, 600], "lens": "fisheye", "centre": [380, 340]}
        edge = [list(Camera(c).project(-3 + k, -6)) for k in range(7)]
        self.assertLess(max(crooked([edge], 0, c["image"], -500, c["centre"])), .01)
        self.assertGreater(max(crooked([edge], 0, c["image"], -500)), .3)


class HeldTest(unittest.TestCase):
    def test_what_to_do_next_is_not_held_by_a_mark_to_check(self):
        P, kept = watched()
        next(m for m in kept["marks"] if m["id"] == "s2").update(ground=[2, 2], check=True)
        n, *_ = net.held(P, kept["marks"], kept["ties"])
        self.assertNotIn("ground", n.marks["s2"])

    def test_nor_is_a_photo_from_a_window_held_at_eye_height(self):
        P, kept = watched()
        del P[-1]["known"]
        P[-1]["height_m"] = 5.5
        n, *_ = net.held(P, kept["marks"], kept["ties"])
        self.assertTrue(next(c for c in n.pics if c["id"] == "cam")["high"])


class ToolTest(unittest.TestCase):
    srv, file, setUp, call, tool = None, test_editor.EditorTest.file, test_editor.EditorTest.setUp, test_editor.EditorTest.call, test_ai.AiTest.tool

    def scene(self):
        P, kept = watched()
        self.call("PUT", "/api/site", {**SITE, "settings": {"plan_error_m": .1, "stride_m": .7}, "cameras": [{"id": "gate", "name": "Gate camera", "frigate": "gate_cam", "x": 19, "y": 21, "range_m": 12, "image": [1280, 720], "points": [{"image": [1, 2], "ground": [3, 4]}]}]})
        self.call("PUT", "/api/marks", kept)
        self.call("PUT", "/api/photos", P)

    def site(self):
        return json.loads(self.call("GET", "/api/site")[1])["site"]

    def test_a_camera_clicked_in_other_photos_is_told_and_goes_with_its_image(self):
        self.scene()
        self.tool("known", sizes=[{"kind": "camera", "marks": ["gate lens"], "photo": "gate image"}])
        self.assertIn({"kind": "camera", "marks": ["gate lens"], "photo": "gate image"}, self.tool("known")["sizes"])
        self.tool("erase", name="gate image")
        self.assertNotIn("camera", [t["kind"] for t in self.tool("known")["sizes"]])

    def test_a_camera_is_placed_put_back_and_placed_again(self):
        self.scene()
        before = self.site()["cameras"][0]
        r = self.tool("camera", camera="gate_cam", photo="gate image")
        self.assertTrue(r["kept"])
        now = self.site()["cameras"][0]
        self.assertEqual((now["id"], now["name"], now["frigate"], now["range_m"], now["image"]), ("gate", "Gate camera", "gate_cam", 12, [1280, 720]))
        self.assertLess(math.dist((now["x"], now["y"]), (EYE["x"], EYE["y"])), .3)
        self.assertNotIn([1, 2], [p["image"] for p in now["points"]])
        self.tool("camera", camera="gate", undo=True)
        self.assertEqual(self.site()["cameras"][0], before)
        self.tool("camera", camera="gate", undo=True)
        self.assertEqual(self.site()["cameras"][0], now)
        self.assertIs(self.tool("camera", camera="nowhere", undo=True)[0], False)

    def test_a_new_camera_and_a_doubtful_click(self):
        self.scene()
        r = self.tool("camera", camera="yard", photo="gate image", image=[640, 360], range_m=9)
        c = self.site()["cameras"][1]
        self.assertEqual((r["kept"], c["id"], c["image"], c["range_m"]), (True, "yard", [640, 360], 9))
        self.assertIs(self.tool("camera", camera="yard", photo="gate image", image=[640, 480])[0], False)
        P = photos.load(self.file)
        next(p for p in P[-1]["marks"] if p["mark"] == "s4")["image"][0] += 60
        self.call("PUT", "/api/photos", P)
        self.tool("adjust", anyway=True)
        before, r = self.site(), self.tool("camera", camera="yard", photo="gate image")
        self.assertEqual((r["kept"], [g["mark"] for g in r["look_again"]][:1]), (False, ["s4"]))
        self.assertEqual(self.site(), before)
        self.assertTrue(self.tool("camera", camera="yard", photo="gate image", anyway=True)["kept"])

    def test_the_page_is_given_the_place_and_writes_nothing_until_it_saves(self):
        self.scene()
        before = self.site()
        r = json.loads(self.call("POST", "/api/camera", {"photo": "cam", "camera": "gate"})[1])
        self.assertFalse(r["kept"])
        self.assertEqual(self.site(), before)
        self.call("PUT", "/api/site", {**before, "cameras": [r["camera"]]})
        self.assertEqual(fixed.before(self.file)["gate"], before["cameras"][0])

    def test_the_plan_is_exported_without_what_only_serves_here(self):
        self.scene()
        r = self.tool("export")
        self.assertEqual((r["file"]["settings"], r["not_fitted"]), ({"stride_m": .7}, ["Gate camera"]))
        self.assertEqual(json.loads(self.call("POST", "/api/export", self.site())[1]), r["file"])

    @unittest.skipUnless(Image, "pictures need Pillow")
    def test_a_sharper_place_is_proposed_and_never_taken_in_silence(self):
        self.scene()
        im = Image.new("RGB", (1920, 1080), (70, 80, 70))
        ImageDraw.Draw(im).rectangle((900, 500, 1100, 700), fill=(200, 200, 190))  # its corner is at 900, 500
        im.save(f"{photos.folder(self.file)}/cam", "PNG")
        r = self.tool("click", photo="gate image", clicks=[{"mark": "Slab", "image": [902, 498.5]}, {"mark": "Lawn", "image": [300, 300]}])["clicks"]
        self.assertLess(math.dist(r[0]["sharper"]["image"], (900, 500)), .3)
        self.assertNotIn("sharper", r[1])
        self.assertIn([902, 498.5], [p["image"] for p in photos.load(self.file)[-1]["marks"]])


@unittest.skipUnless(Image, "pictures need Pillow")
class SharperTest(unittest.TestCase):
    def shown(self, x, y, turn, edge=False):
        k = 16
        im, c, s = Image.new("L", (100 * k, 100 * k), 70), math.cos(turn), math.sin(turn)
        ImageDraw.Draw(im).polygon([((x + a * c - b * s) * k, (y + a * s + b * c) * k) for a, b in ((-80 * edge, 0), (80, 0), (80, 80), (-80 * edge, 80))], fill=190)
        return im.reduce(k).convert("RGB")

    def test_a_corner_and_an_edge_are_read_to_a_fraction_of_a_pixel(self):
        rnd = random.Random(3)
        for _ in range(12):
            x, y, turn = 50 + rnd.random(), 50 + rnd.random(), rnd.uniform(0, 6.28)
            click = x + rnd.uniform(-2.5, 2.5), y + rnd.uniform(-2.5, 2.5)
            r = lens.sharper(self.shown(x, y, turn), click, 5)
            self.assertEqual(r["kind"], "corner")
            self.assertLess(math.dist(r["image"], (x, y)), .3)
            r = lens.sharper(self.shown(x, y, turn, True), click, 5)
            self.assertEqual(r["kind"], "edge")
            self.assertLess(abs((r["image"][1] - y) * math.cos(turn) - (r["image"][0] - x) * math.sin(turn)), .15)

    def test_nothing_is_proposed_where_nothing_is_sharp_or_too_far(self):
        noise = Image.effect_noise((100, 100), 6).convert("RGB")
        self.assertIsNone(lens.sharper(noise, (50, 50), 5))
        self.assertIsNone(lens.sharper(self.shown(50, 50, .3), (58, 45), 5))
        self.assertIsNone(lens.sharper(self.shown(50, 50, .3), (2, 50), 5))


class ExportTest(unittest.TestCase):
    def test_a_file_that_is_not_there_is_told_in_one_line(self):
        with unittest.mock.patch("sys.argv", ["photo-to-plan", "check", "nowhere.json"]), self.assertRaises(SystemExit) as told:
            __main__.cli()
        self.assertIn("nowhere.json", told.exception.code)

    def test_from_the_command_line(self):
        with tempfile.TemporaryDirectory() as d:
            site = json.loads(EXAMPLE.read_text())
            Path(d, "a.json").write_text(json.dumps({**site, "settings": {"twin_m": .2, "step_m": .2, "link_seconds": 60}}))
            self.assertEqual(__main__.main(["export", f"{d}/a.json", f"{d}/b.json"]), 0)
            self.assertEqual(sitefile.load(f"{d}/b.json"), {**site, "settings": {"step_m": .2, "link_seconds": 60}})  # the last one is of the program that reads it

    @unittest.skipUnless(os.path.isdir(os.path.join(os.environ.get("FOOTPRINT_MAP", ""), "footprint_map")), "FOOTPRINT_MAP: a checkout of footprint-map")
    def test_footprint_map_reads_it_and_puts_the_same_points_at_the_same_places(self):
        sys.path.insert(0, os.environ["FOOTPRINT_MAP"])
        self.addCleanup(sys.path.remove, os.environ["FOOTPRINT_MAP"])
        read, seen, grounds = (importlib.import_module("footprint_map." + m) for m in ("site", "camera", "ground"))
        P, kept = watched()
        camera = fixed.place(P, kept, SITE, None, "cam", [1280, 720])["camera"]
        site = {**json.loads(EXAMPLE.read_text()), "extent": SITE["extent"], "settings": {"plan_error_m": .1, "click_sharper_px": 4, "stride_m": .7}}
        site, *_ = fixed.put(site, camera, "gate-camera", 14)
        self.assertTrue(read.errors(site))  # what only serves here is refused there: the export is needed
        with tempfile.TemporaryDirectory() as d:
            sitefile.save(f"{d}/site.json", sitefile.export(site))
            there = read.load(f"{d}/site.json")
        c = next(c for c in there["cameras"] if c["id"] == "gate-camera")
        self.assertTrue(read.fitted(c))
        a, b = Camera(camera), seen.Camera(c)
        for x, y in TRUE.values():
            for z in (0, 1.7):
                p, q = a.project(x, y, z), b.project(x, y, z)
                self.assertEqual(p is None, q is None)
                if p:
                    self.assertLess(math.dist(p, q), 1e-6)
                    self.assertLess(math.dist(a.ground(*p, z)[:2], b.ground(*p, z)[:2]), 1e-6) if a.ground(*p, z) else None
        self.assertTrue(grounds.Ground(there).sees["gate-camera"])
