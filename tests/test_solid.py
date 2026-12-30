import json
import marshal
import math
import os
import pickle
import re
import shutil
import statistics
import struct
import tempfile
import threading
import time
import unittest.mock
import unittest
import urllib.parse
from pathlib import Path
from types import SimpleNamespace

from photo_to_plan import ai, beside, editor, holes, materials, model, net, photos, shapes, share, solid, solid_ai, things, walk
from photo_to_plan import site as sitefile
from photo_to_plan.__main__ import main
from photo_to_plan.camera import Camera
from tests import test_ai, test_editor

SIZE = [2000, 1500]
EYES = {"south": (10, 26, 0, 3), "north": (11, -6, 180, 3), "west": (-7, 9, 90, 3), "east": (27, 10, 270, 3)}
BOX = [[7, 7], [13, 7], [13, 11], [7, 11]]


def eye(k, slope=lambda x, y: 0):
    x, y, yaw, up = EYES[k]
    return {"id": k, "name": k, "image": SIZE, "points": [], "x": x, "y": y, "height_m": up + slope(x, y), "yaw_deg": yaw, "pitch_deg": 2, "roll_deg": 1, "focal_px": 1300, "distortion": 0}


def seen(k, x, y, z, slope=lambda x, y: 0):
    return [round(v, 1) for v in Camera(eye(k, slope)).project(x, y, z)]


def marks(slope=lambda x, y: 0):
    return [{"id": f"m{i}-{j}", "name": f"m{i}-{j}", "x": i, "y": j, "z": slope(i, j), "margin_m": .02} for i in range(1, 20, 3) for j in range(1, 20, 3)]


def thing(P=BOX, does="enclosed", look="building", **more):
    return {"id": "t", "name": "thing", "does": does, "look": look, "shape": {"form": "points", "points": P}, **more}


def unfolded(parts):
    """Parts of the 3D, each with what it is drawn with as a plain list (`model.Drawn`)."""
    return [{**o, "painted": [*o["painted"]]} if "painted" in o else o for o in parts]


def told(clicks, form="flat", e=None, slope=lambda x, y: 0, **more):
    """The things of a plan of one thing, once these places were clicked: (what, photo, x, y, z)."""
    P = [{**eye(k, slope), "marks": [{"mark": m["id"], "image": [0, 0]} for m in marks()[:12]]} for k in EYES]
    reads = [{"what": w, "photo": k, "image": seen(k, x, y, z, slope)} for w, k, x, y, z in clicks]
    s = {**sitefile.EMPTY, "extent": {"width_m": 20, "height_m": 20}, "elements": [e or thing()]}
    return solid.Scene(s, P, marks(slope), [{"id": "t", "form": form, "reads": reads, **more}])


class HeightTest(unittest.TestCase):
    def test_a_flat_top_is_read_from_two_sides_and_then_sure(self):
        t, = told([("top", "south", 7, 11, 2.5), ("top", "south", 13, 11, 2.5), ("top", "west", 7, 7, 2.5)]).things
        self.assertAlmostEqual(t["low_m"], 2.5, delta=.02)
        self.assertEqual(t["state"], "done")
        self.assertEqual(told([("top", "south", 7, 11, 2.5)]).things[0]["state"], "doubtful")

    def test_a_height_nobody_read_stays_unknown(self):
        S = told([])
        self.assertEqual((S.things[0]["state"], S.things[0]["low_m"], S.faces(S.things[0])), ("missing", None, []))

    def test_photos_that_disagree_give_the_middle_and_a_doubt(self):
        t, = told([("top", "south", 7, 11, 3.6), ("top", "south", 13, 11, 3.6), ("top", "north", 10, 7, 2.6)]).things
        self.assertAlmostEqual(t["low_m"], 3.1, delta=.03)
        self.assertEqual(t["state"], "doubtful")
        self.assertGreater(t["margins_m"]["low"], .45)

    def test_which_way_a_roof_slopes_and_its_ridge_goes_is_told_by_the_clicks(self):
        t, = told([("low", "south", 8, 11, 2), ("low", "south", 12, 11, 2), ("high", "north", 8, 7, 3), ("high", "north", 12, 7, 3), ("high", "west", 7, 7, 3), ("low", "west", 7, 11, 2)], "lean").things
        self.assertEqual([round(v) for v in t["up"]], [0, -1])
        self.assertEqual([round(t[k], 1) for k in ("low_m", "high_m")], [2, 3])
        for ends in (((7, 9), (13, 9)), ((10, 7), (10, 11))):  # along the long side, then the short one
            low = [("low", "south", 7, 11, 3), ("low", "south", 13, 11, 3)]
            high = [("high", k, *p, 5) for k, p in zip(("west", "east") if ends[0][0] == 7 else ("north", "south"), ends)]
            if ends[0][0] == 10:  # seen along it only, it could go either way: this is said
                self.assertIn("say ridge long or short", told(low + high, "gable").things[0]["why"])
                high += [("high", "west", 10, 8, 5), ("high", "east", 10, 10, 5)]
            t, = told(low + high, "gable").things
            self.assertEqual({tuple(round(v) for v in p) for p in t["ridge"]}, set(ends))
            self.assertAlmostEqual(t["high_m"], 5, delta=.1)

    def test_a_click_far_beside_a_thing_is_not_believed(self):
        beside = lambda by, **more: told([("top", "south", 13 + by, 11, 2.5), ("top", "north", 13 + by, 7, 2.5)], **more).things[0]
        self.assertEqual([beside(by)["state"] for by in (0, .4, 2)], ["done", "done", "doubtful"])
        self.assertIn("m beside it in south", beside(2)["why"])
        clicks = [{"what": "top", "photo": k, "image": seen(k, 15, y, 2.5), "at": [15, y]} for k, y in (("south", 11), ("north", 7))]
        self.assertEqual(told([], reads=clicks).things[0]["state"], "done")  # its place was said

    def test_a_house_in_l_has_two_wings(self):
        L = [[4, 4], [16, 4], [16, 9], [9, 9], [9, 16], [4, 16]]
        self.assertEqual(sorted(tuple(map(tuple, sorted(w))) for w in solid.wings(L)), [((4, 4), (4, 9), (16, 4), (16, 9)), ((4, 4), (4, 16), (9, 4), (9, 16))])
        self.assertEqual(len(solid.wings([[10 + 5 * math.cos(k), 10 + 5 * math.sin(k)] for k in (i * math.pi / 40 for i in range(80))])), 1)

    def test_a_hedge_follows_the_ground_and_a_foot_on_a_slope_is_its_ground(self):
        slope = lambda x, y: .1 * x
        S = told([("top", "south", x, 11, 1.5 + slope(x, 11)) for x in (7, 13)] + [("top", "west", 7, 9, 2.2)], e=thing(look="leaves", does="closed"), slope=slope)
        t, = S.things
        self.assertTrue(t["follows"])
        self.assertAlmostEqual(t["low_m"] - t["ground_m"], 1.5, delta=.08)
        self.assertAlmostEqual(S.ground(13, 7) - S.ground(7, 7), .6, delta=.12)

    def test_a_tree_stands_up_to_its_leaves(self):
        trunk = {"id": "t", "name": "tree", "does": "go_around", "look": "logs", "shape": {"form": "ellipse", "x": 10, "y": 9, "length_m": .3, "width_m": .3, "angle_deg": 0}}
        left, right = seen("south", 8, 9, 3), seen("south", 12, 9, 3)
        S = told([("top", "south", 10, 9, 5), ("under", "south", 10, 9, 2)], "round", trunk, part="crown")
        S.kept[0]["reads"].append({"what": "sides", "photo": "south", "image": [left, right]})
        foot, crown = S._thing(trunk)
        self.assertEqual([round(v, 1) for v in (foot["low_m"], crown["under_m"], crown["high_m"])], [2, 2, 5])
        self.assertAlmostEqual(max(p[0] for p in crown["points"]) - 10, 2, delta=.1)

    def test_photos_placed_loosely_are_believed_once_they_agree_on_many_things(self):
        def scene(n):
            M = [{**m, "margin_m": .8} for m in marks()]
            P = [{**eye(k), "marks": [{"mark": m["id"], "image": [0, 0]} for m in M[:12]]} for k in EYES]
            at = [(5 + 3 * (i % 4), 5 + 3 * (i // 4)) for i in range(n)]
            s = {**sitefile.EMPTY, "extent": {"width_m": 20, "height_m": 20}, "elements": [{**thing([[x, y], [x + 1, y], [x + 1, y + 1], [x, y + 1]], "closed", "wood"), "id": f"t{i}"} for i, (x, y) in enumerate(at)]}
            return solid.Scene(s, P, M, [{"id": f"t{i}", "form": "flat", "reads": [{"what": "top", "photo": k, "image": seen(k, x + .5, y + d, 1)} for k, d in (("south", 1), ("north", 0))]} for i, (x, y) in enumerate(at)])
        self.assertIn("its photos agree", scene(2).things[0]["why"])  # two may agree by luck
        self.assertEqual({t["state"] for t in scene(12).things}, {"done"})

    def test_a_height_is_no_surer_than_the_ground_it_is_counted_from(self):
        clicks = [("top", "south", 7, 11, 6), ("top", "south", 13, 11, 6), ("top", "west", 7, 7, 6)]
        self.assertEqual(told(clicks).things[0]["state"], "done")
        t = told(clicks, slope=lambda x, y: .3 * x).things[0]  # its corners stand 1.8 m apart in height
        self.assertEqual(t["state"], "doubtful")
        self.assertIn("Click its foot", t["why"])

    def test_a_height_the_plan_gives_is_taken_and_a_foot_too_high_is_doubted(self):
        post = [[9.8, 9.8], [10.2, 9.8], [10.2, 10.2], [9.8, 10.2]]
        t = told([], e=thing(post, "closed", "wood", height_m=1.8)).things[0]
        self.assertAlmostEqual(t["low_m"] - t["ground_m"], 1.8, delta=.01)
        top = [("top", "south", 10, 10, 2), ("top", "west", 10, 10, 2)]
        self.assertEqual(told([*top, ("foot", "south", 10, 10, 0)], e=thing(post, "closed", "wood")).things[0]["state"], "done")
        self.assertIn("its foot", told([*top, ("foot", "south", 10, 10, 0), ("foot", "west", 10, 10, 1)], e=thing(post, "closed", "wood")).things[0]["why"])

    def test_leaves_whose_width_nobody_clicked_are_doubtful(self):
        e = thing([[9.9, 9.9], [10.1, 9.9], [10.1, 10.1], [9.9, 10.1]], "go_around", "wood")
        t = told([(w, k, 10, 10, z) for k in ("south", "west") for w, z in (("top", 5), ("under", 2))], "round", e, part="crown").things[-1]
        self.assertIn("give its sides", t["why"])
        S = told([(w, k, 10, 10, z) for k in ("south", "west") for w, z in (("top", 5), ("under", 2))], "round", e, part="crown")
        S.kept[0]["reads"].append({"what": "sides", "photo": "south", "image": [seen("south", x, 10, 3) for x in (8.5, 11.5)]})
        t = S._thing(e)[-1]
        self.assertNotIn("sides", t.get("why", ""))
        self.assertAlmostEqual(max(p[0] for p in t["points"]) - min(p[0] for p in t["points"]), 3, delta=.1)

    def test_a_top_taken_for_a_foot_does_not_lift_the_ground(self):
        P = [[x, y, 0] for x in range(5) for y in range(5)]
        self.assertAlmostEqual(solid.ground([*P, [2.2, 2.2, 2.1]])(2.2, 2.2), 0)

    def test_a_wall_holds_the_ground(self):
        P = [[x, y, 1 if y < 5 else 0] for x in range(10) for y in (3, 4, 6, 7)]
        g = solid.ground(P, [((0, 5), (10, 5))])
        self.assertEqual([round(g(5, y), 1) for y in (4.8, 5.2)], [1, 0])

    def test_what_is_kept_is_checked(self):
        ok = {"id": "a", "reads": [{"what": "top", "metres": 2}]}
        self.assertEqual(solid.errors([ok]), [])
        for bad in ({"reads": []}, {**ok, "form": "dome"}, {"id": "a", "reads": [{"what": "top", "metres": 1e9}]}, {"id": "a", "reads": [{"what": "top", "photo": "p"}]}, {**ok, "more": 1}):
            self.assertTrue(solid.errors([bad]), bad)


class ModelTest(unittest.TestCase):
    def test_a_ring_is_cut_in_triangles_that_cover_it(self):
        area = lambda P: abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(P, P[1:] + P[:1]))) / 2
        for P in ([(0, 0), (6, 0), (6, 2), (2, 2), (2, 5), (0, 5)], [(0, 0), (2, 0), (4, 0), (4, 3)], BOX):
            T = model.triangles(P)
            self.assertEqual(len(T), len(P) - 2)
            self.assertAlmostEqual(sum(area([P[k] for k in t]) for t in T), area(P))

    def test_what_is_laid_on_the_ground_keeps_its_area_and_lies_on_it(self):
        land = model.Land(lambda x, y: .2 * x + math.sin(y), 20, 20)
        T = land.laid([(1, 1), (6.3, 1), (6.3, 4), (3, 4), (3, 8), (1, 8)], .01)
        self.assertAlmostEqual(sum(abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) / 2 for a, b, c in T), 5.3 * 3 + 2 * 4, places=5)
        self.assertTrue(all(abs(p[2] - land.at(p[0], p[1]) - .01) < 1e-9 for t in T for p in t))

    def test_the_ground_is_cut_along_a_wall_that_holds_it(self):
        land = model.Land(lambda x, y: 1 if y < 5.2 else 0, 10, 10, [((0, 5.2), (10, 5.2))])
        self.assertEqual([round(land.at(5.1, y), 3) for y in (5.19, 5.21)], [1, 0])
        self.assertAlmostEqual(sum(abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) / 2 for a, b, c in land.whole()), 100)

    def test_the_file_is_a_glb_without_an_image_that_says_what_is_not_known(self):
        b = model.glb(told([]))
        self.assertEqual(struct.unpack("<4sII", b[:12]), (b"glTF", 2, len(b)))
        n = struct.unpack("<I", b[12:16])[0]
        j = json.loads(b[20:20 + n])
        self.assertNotIn("images", j)
        self.assertEqual([o["name"] for o in j["nodes"]], ["ground", "thing (height unknown)"])
        self.assertEqual(j["buffers"][0]["byteLength"], len(b) - 28 - n)
        for a in j["accessors"]:
            v = j["bufferViews"][a["bufferView"]]
            self.assertEqual(v["byteLength"], a["count"] * 4 * (3 if a["type"] == "VEC3" else 1))
        up = json.loads((b := model.glb(told([("top", "south", 7, 11, 2.5), ("top", "west", 7, 7, 2.5)])))[20:20 + struct.unpack("<I", b[12:16])[0]])
        self.assertAlmostEqual(up["accessors"][up["meshes"][1]["primitives"][0]["attributes"]["POSITION"]]["max"][1], 2.5, delta=.05)

    def test_every_surface_says_what_it_is_made_of_and_the_page_knows_it(self):
        page = (Path(model.__file__).parent / "editor.html").read_text(encoding="utf-8")
        made = json.loads(page.split("const MADE = ")[1].split(";")[0])
        self.assertEqual(set(model.LOOK) - {"invisible"} - set(made), set())
        self.assertEqual(len(made), len(set(made)))  # the shader tells each by its place
        for look, names in (("leaves", {"paper", "leaves", "bark"}), ("mesh", {"paper", "mesh"})):
            clicks = [(w, k, 10, 9, z) for w, z in (("top", 4), ("under", 1.5)) for k in ("south", "west")]
            b = model.glb(told(clicks, "round" if look == "leaves" else "flat", thing(BOX, "closed", look)))
            j = json.loads(b[20:20 + struct.unpack("<I", b[12:16])[0]])
            self.assertEqual({m["name"] for m in j["materials"]} - {"line"}, names)
            self.assertTrue(names <= set(made))

    def test_a_crown_is_never_wider_nor_taller_than_what_was_read(self):
        clicks = [(w, k, 10, 9, z) for w, z in (("top", 4), ("under", 1.5)) for k in ("south", "west")]
        S = told(clicks, "round", thing(BOX, "closed", "leaves"))
        F, D = S.faces(S.things[0]), [f for _, f, k in shapes.dressed(S, S.things[0]) if k == "leaves"]
        wide = lambda G: max(math.dist(p[:2], (10, 9)) for f in G for p in f)
        self.assertLessEqual(wide(D), wide([f for _, f in F]) + 1e-6)
        self.assertGreater(wide(D), .9 * wide([f for _, f in F]))
        self.assertAlmostEqual(max(p[2] for f in D for p in f), S.things[0]["low_m"], places=6)

    def test_the_command_writes_it_for_any_plan_and_leaves_the_plan_alone(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        site = os.path.join(d, "site.json")
        shutil.copy(Path(__file__).parent.parent / "examples" / "site.json", site)
        was = Path(site).read_bytes()
        self.assertEqual(main(["glb", site, os.path.join(d, "o.glb")]), 0)
        self.assertEqual(Path(os.path.join(d, "o.glb")).read_bytes()[:4], b"glTF")
        self.assertEqual(Path(site).read_bytes(), was)


class ToolsTest(unittest.TestCase):
    """`heights` and `raise`, on the invented ground."""
    srv, file, setUp, call, tool, scene = None, test_ai.AiTest.file, test_ai.AiTest.setUp, test_ai.AiTest.call, test_ai.AiTest.tool, test_ai.AiTest.scene

    def plan(self):
        self.scene()
        self.tool("adjust")
        P = photos.load(self.file)
        eyes = {c["id"]: photos.eye(c) for c in P if photos.laid(c)}
        kept = {m["id"]: m for m in net.load(self.file)["marks"] if "x" in m}
        s = sitefile.load(self.file)
        m = next(m for m in kept.values() if sum(bool((q := e.project(m["x"], m["y"], 1.2)) and 0 < q[0] < 2000 and 0 < q[1] < 1500) for e in eyes.values()) > 1)
        s["elements"] = [{"id": "p", "name": "post", "does": "go_around", "look": "stone", "shape": {"form": "rectangle", "x": m["x"], "y": m["y"], "length_m": .3, "width_m": .3, "angle_deg": 0}}]
        sitefile.save(self.file, s)
        return m, {k: [round(v, 1) for v in q] for k, e in eyes.items() if (q := e.project(m["x"], m["y"], m.get("z", 0) + 1.2)) and 0 < q[0] < 2000 and 0 < q[1] < 1500}

    def test_what_a_camera_sees_goes_by_the_heights_of_the_3d(self):
        self.plan()
        s = sitefile.load(self.file)
        block = lambda id, **more: {"id": id, "name": id, "does": "closed", "look": "stone", "shape": {"form": "rectangle", "x": 10, "y": 12, "length_m": 4, "width_m": 2, "angle_deg": 0}, **more}
        s["elements"] = [block("pebbles"), block("frame"), block("tree", look="leaves"), block("unknown", shape={"form": "rectangle", "x": 2, "y": 2, "length_m": 1, "width_m": 1, "angle_deg": 0}), block("told", height_m=.4), block("port", does="covered"), block("lawn", does="ground", look="grass")]
        eye = {"id": "cam", "name": "Cam", "x": 10, "y": 12, "image": [1280, 720], "range_m": 6, "yaw_deg": 0, "pitch_deg": 25, "focal_px": 800, "height_m": 2.5, "roll_deg": 0, "points": []}
        metres = lambda what, v: {"what": what, "metres": v}
        kept = [{"id": "pebbles", "reads": [metres("top", .1)]}, {"id": "frame", "reads": [metres("top", 2.8), metres("under", 1.5)]}, {"id": "tree", "reads": [metres("top", 1.9)]}, {"id": "tree", "part": "crown", "form": "round", "reads": [metres("top", 4), metres("under", 1.9)]},
                {"id": "port", "reads": [metres("top", 2.6), metres("under", 2.4)]}]
        h = SimpleNamespace(path_of_site=self.file, workers=1)
        sitefile.save(self.file, s)
        solid.save(self.file, kept)
        self.assertEqual(solid_ai.heights(h), {})  # no camera is there: nothing is worked out
        sitefile.save(self.file, {**s, "cameras": [eye]})
        self.assertEqual(solid_ai.heights(h), {"pebbles": (0, .1), "frame": (1.5, 2.8), "tree": (0, 4), "told": (0, .4)})
        misses = lambda: solid_ai._all_spans.cache_info().misses
        n = misses()
        sitefile.save(self.file, {**s, "elements": s["elements"][:-1], "cameras": [eye]})  # a lawn hides nothing
        solid_ai.heights(h)
        self.assertEqual(misses(), n)
        sitefile.save(self.file, {**s, "elements": s["elements"][:2], "cameras": [eye]})
        blind = lambda how, *site: [p["en"] for p in json.loads(self.call(how, "/api/check", *site)[1])["problems"] if p["id"] == "cam"]
        self.assertEqual((blind("GET"), blind("POST", sitefile.load(self.file))), ([], []))
        with unittest.mock.patch("builtins.print") as said:
            main(["check", self.file])
        self.assertNotIn("Cam", str(said.call_args))
        solid.save(self.file, [])  # nobody knows how tall they are: as before
        self.assertEqual(blind("GET"), ["Cam sees nothing: pebbles, frame hide its view"])
        Path(solid.path(self.file)).write_text("{")
        self.assertEqual(blind("GET"), ["Cam sees nothing: pebbles, frame hide its view"])  # heights that cannot be read never stop the check

    @unittest.skipUnless(test_ai.Image, "needs Pillow")
    def test_an_ai_is_shown_what_has_no_height_clicks_it_and_takes_it_back(self):
        _, at = self.plan()
        was = Path(self.file).read_bytes()
        r = self.tool("heights")
        self.assertEqual((r["no_height"], r["shown"][0]["thing"]), (["post"], "post"))
        self.assertEqual(len(self.pictures), 1)
        two = list(at.items())[:2]
        r = self.tool("raise", things=[{"thing": "post", "clicks": [{"what": "top", "photo": k, "image": q} for k, q in two]}])
        t, = solid.scene(self.file).things
        self.assertAlmostEqual(t["low_m"] - t["ground_m"], 1.2, delta=.15)
        self.assertTrue(self.pictures)
        self.assertEqual(Path(self.file).read_bytes(), was)  # the plan does not change
        self.assertFalse(self.tool("raise", things=[{"thing": "post", "form": "gable", "clicks": [{"what": "top", "photo": two[0][0], "image": two[0][1]}]}])[0])
        self.assertEqual(len(solid.load(self.file)), 1)  # what is refused changes nothing
        self.tool("raise", things=[{"thing": "post", "remove": True}])
        self.assertEqual(solid.load(self.file), [])

    @unittest.skipUnless(test_ai.Image, "needs Pillow")
    def test_a_low_thing_whose_height_is_not_known_hides_no_house(self):
        crate = thing([[7, 15], [13, 15], [13, 16], [7, 16]], "closed", "wood", **{"id": "c"})
        s = {**sitefile.EMPTY, "extent": {"width_m": 20, "height_m": 20}, "elements": [thing(), crate]}
        S = solid.Scene(s, [{**eye("south"), "marks": []}], marks(), [])
        self.assertEqual([k for k, _ in ai.solid_ai._Best(s, S).photos(S.things[0])], ["south"])

    @unittest.skipUnless(test_ai.Image, "needs Pillow")
    def test_no_photo_is_chosen_for_its_side_when_it_cuts_or_hides_the_top(self):
        wall, screen = thing([[10, 10], [13, 10], [13, 13], [10, 13]], "closed", "stone"), thing([[14.5, 8], [15, 8], [15, 12.5], [14.5, 12.5]], "closed", "stone", **{"id": "s"})
        south = {**eye("south"), "marks": [], "height_m": 1.7, "pitch_deg": 0, "roll_deg": 0}
        P = [south, {**south, "id": "again", "x": 11.5}]
        kept = [{"id": k, "form": "flat", "reads": [{"what": "top", "metres": 3}]} for k in "ts"]

        def chosen(E, **more):
            s = {**sitefile.EMPTY, "extent": {"width_m": 30, "height_m": 30}, "elements": E}
            S = solid.Scene(s, [*P, {**south, "id": "side", "x": 18, "y": 11.5, "yaw_deg": 270, **more}], marks(), kept)
            return {k for k, _ in ai.solid_ai._Best(s, S).photos(S.things[0])}
        self.assertIn("side", chosen([wall]))
        self.assertEqual(chosen([wall], x=17, pitch_deg=20), {"south", "again"})  # it stops below the top
        self.assertEqual(chosen([wall, screen], x=19), {"south", "again"})

    def lay(self, things, *P):
        """A plan of these things, [(name, outline, height, more)], in these photos."""
        self.scene()
        images = photos.folder(self.file)
        one = Path(images, photos.load(self.file)[0]["id"]).read_bytes()
        P = [{**eye("south"), "marks": [], "height_m": 1.7, "pitch_deg": 0, "roll_deg": 0, "id": c["name"], **c} for c in P]
        for c in P:
            test_editor.anew(images, c["id"]).write_bytes(one)
        photos.save(self.file, P)
        sitefile.save(self.file, {**sitefile.load(self.file), "elements": [{**thing(p, "closed", "stone"), "id": n, "name": n, **more} for n, p, _, more in things]})
        self.tool("raise", things=[{"thing": n, "height_m": z} for n, _, z, _ in things if z])

    @unittest.skipUnless(test_ai.Image, "needs Pillow")
    def test_what_a_photo_shows_is_the_same_whoever_asks(self):
        long, trunk = [[2, 8], [20, 8], [20, 9], [2, 9]], [[10.9, 14], [11.1, 14], [11.1, 14.2], [10.9, 14.2]]
        self.lay([("hedge", long, 2, {"look": "leaves"})], {"name": "end", "x": 3, "y": 16})  # its middle is out of the photo
        self.assertEqual((self.tool("beside", things=["hedge"])["shows"], self.tool("beside", photo="end")["shows"]), (["hedge"], ["hedge"]))
        self.lay([("shed", [[9.5, 8], [12.5, 8], [12.5, 9], [9.5, 9]], 2, {}), ("tree", trunk, 0, {"look": "wood"})], {"name": "front", "x": 11, "y": 20})
        self.tool("raise", things=[{"thing": "tree", "part": "crown", "form": "round", "height_m": 4, "under_m": 1.6, "wide_m": 2.4}])  # over its middle, before it
        r = self.tool("beside", things=["shed"])
        self.assertEqual((r.get("in_no_photo", []), r.get("left_to_check", 2)), ([], 2))
        self.assertIn("shed", r["shows"])
        self.assertIn("shed", self.tool("beside", photo="front")["shows"])

    def test_a_material_made_for_the_plan(self):
        self.lay([("yard", [[2, 8], [20, 8], [20, 14], [2, 14]], 0, {"does": "ground", "look": "gravel"}), ("wall", [[2, 4], [8, 4], [8, 5], [2, 5]], 2, {})])
        chips = {"shape": "chip", "size_m": [.03, .02], "every_m": [.02, .02], "colours": ["#8a9096", "#d0d4d6"], "any_way": True, "jitter": 1, "vary": .2, "rim": .3}
        make = lambda **b: self.tool("make_material", name="grit", **b)
        for wrong, said in (({"near": "gravel", "colour": "#444a50"}, "layers"), ({"near": "sand", "colour": "#444a50", "layers": [chips]}, "near"), ({"near": "gravel", "colour": "grey", "layers": [chips]}, "colour"),
                            ({"near": "gravel", "colour": "#444a50", "layers": [{**chips, "size_m": [.1, .02]}]}, "too large"), ({"near": "gravel", "colour": "#444a50", "layers": [{**chips, "gloss": 1}]}, "no gloss"), ({"like": "sand"}, "no material is called sand")):
            self.assertIn(said, str(make(**wrong)), wrong)
        self.assertIn("not one of the tool", str(self.tool("make_material", name="grass", near="grass", colour="#444a50", layers=[chips])))
        r = make(near="gravel", colour="#444a50", layers=[chips])
        self.assertRegex(r["colour_from_afar"], "^#")
        self.assertIn("no material is called sand", str(self.tool("draw", things=[{"name": "yard", "does": "ground", "material": "sand"}])))
        self.tool("draw", things=[{"name": "yard", "does": "ground", "material": "grit"}])
        self.tool("make_model", name="heap", parts=[{"ball": [1, 1, .5], "look": "grit #707880"}])
        bare = self.tool("make_model", name="stone", parts=[{"ball": [1, 1, .5], "look": "grit"}])
        self.assertEqual(bare["model"], "stone", bare)  # its picture is made elsewhere, from what it is told alone
        self.assertTrue(any("layers" in q for q in (materials.read(f[2]) or {} for f in solid_ai.catalogued(json.loads(solid_ai.in_full(sitefile.load(self.file), "stone")), "stone"))))
        self.tool("make_model", name="stone", remove=True)
        self.assertIn("wall: under_m is counted from the ground", str(self.tool("raise", things=[{"thing": "wall", "under_m": -.1}])))
        s, afar = sitefile.load(self.file), materials.afar
        drawn = {o["name"]: o for o in model.parts(solid.Scene(s, [], [], solid.load(self.file)))}["yard"]
        self.assertEqual((drawn["look"], drawn["fill"], "layers" in drawn), ("gravel", r["colour_from_afar"], True))
        self.assertTrue({"colour", "material", "pieces"}.isdisjoint(sitefile.export(s)["elements"][0]))  # footprint-map refuses a key it does not know
        self.assertNotIn("materials", sitefile.export(s))
        self.assertIn("gravel #", things.views(s)["heap"]["seen"][0][0])
        with open(self.file, encoding="utf-8") as f:  # on the disk, a plan that a version without materials opens; what it changes stays as it left it
            old = json.load(f)
        self.assertNotIn("grit", json.dumps(old))
        self.assertEqual((old["elements"][0]["look"], old["elements"][0]["colour"]), ("gravel", r["colour_from_afar"]))
        folder = Path(photos.folder(self.file), "materials.json")
        kept = json.loads(folder.read_text(encoding="utf-8"))
        # written by a version that worked out the colour from afar its own way: by this one, which keeps it, and by those before 0.40.1
        for far, before in ((60, kept), (9, {"materials": kept["materials"], "elements": [{k: v for k, v in o.items() if k != "left"} for o in kept["elements"]], "things": kept["things"]})):
            with unittest.mock.patch.object(materials, "afar", lambda look: "#" + "".join(f"{(int(afar(look)[i:i + 2], 16) + d) % 256:02x}" for i, d in ((1, far), (3, -4), (5, 7)))):
                afar_there = materials.apart(s)
            sitefile.write(self.file, sitefile.text(afar_there[0]))
            sitefile.write(folder, json.dumps(afar_there[1] if "left" in before else before))
            self.assertEqual(sitefile.load(self.file), s)
            sitefile.save(self.file, sitefile.load(self.file))  # and written again: nothing is lost
            self.assertEqual(sitefile.load(self.file), s)
        old["elements"][0]["name"], old["things"]["heap"]["parts"][0]["look"] = "court", "stone"
        sitefile.write(self.file, sitefile.text(old))
        again = sitefile.load(self.file)
        self.assertEqual((again["elements"][0]["material"], "colour" in again["elements"][0], again["things"]["heap"]["parts"][0]["look"]), ("grit", False, "stone"))
        old["elements"][0]["colour"] = "#102030"
        sitefile.write(self.file, sitefile.text(old))
        self.assertNotIn("material", sitefile.load(self.file)["elements"][0])
        sitefile.save(self.file, s)
        self.assertEqual(sitefile.load(self.file), s)
        self.assertEqual(self.tool("make_material", name="grit", colour="#202020")["made_of_it"], ["yard", "model heap"])
        self.assertIn("yard, model heap: made of it", str(make(remove=True)))
        self.tool("draw", things=[{"name": "yard", "does": "ground", "look": "gravel"}])
        self.tool("make_model", name="heap", remove=True)
        self.assertEqual(make(remove=True)["materials_of_this_plan"], [])
        self.assertNotIn("materials", sitefile.load(self.file))

    def test_a_material_has_one_colour_from_close_and_from_afar(self):
        for n, shape in enumerate(materials.SHAPES):
            m = {"near": "stone", "colour": "#303030", "layers": [{"shape": shape, "size_m": [.1, .06], **({} if shape == "cloud" else {"every_m": [.12, .1]}), "colours": ["#c0a080"], "jitter": .5, "vary": .2, "rim": .4}]}
            self.assertEqual(materials.errors(m, sitefile.LOOKS), [])
            look = materials.token("m", m)
            close = [beside._made(("layers", *materials.packed(look)), (0, 0, 0), 1, (x * .037, y * .041, 0), (x * .037, y * .041), (0, 0, 1), .001)[:3] for x in range(50) for y in range(50)]
            for v, w in zip(zip(*close), materials._rgb(materials.afar(look))):
                self.assertAlmostEqual(sum(v) / len(v), w, delta=9, msg=shape)
            for a, b in zip(materials._rgb(materials.afar(materials.tinted(look, "#806040"))), (128, 96, 64)):
                self.assertAlmostEqual(a, b, delta=2)

    def test_a_gravel_keeps_its_lightness_and_some_grain_with_distance(self):
        chips = {"shape": "chip", "size_m": [.023, .016], "every_m": [.02, .018], "colours": ["#7a7d82", "#c5c8cd"], "any_way": True, "jitter": 1, "rim": .3}
        look = ("layers", *materials.packed(materials.token("m", {"near": "gravel", "colour": "#34353a", "layers": [chips]})))
        light, grain = zip(*((statistics.mean(v), statistics.pstdev(v)) for px in (.001, .006, .01, .02, .04) for v in [[beside._made(look, (0, 0, 0), 1, (x * .137, y * .141, 0), (x * .137, y * .141), (0, 0, 1), px)[0] for x in range(45) for y in range(45)]]))
        self.assertLess(max(light) - min(light), 9)
        self.assertGreater(grain[3], grain[0] / 4)
        self.assertLess(grain[4], grain[3])

    def test_the_lines_of_solar_panels_have_the_colour_and_the_width_told(self):
        F = [("top", [[0, 0, 1], [2, 0, 1], [2, 2, 1], [0, 2, 1]], "panel #101214")]
        plain, told = (model.painting(F, t)[0] for t in ({}, {"panels_joint": "#050505", "panels_joint_m": .04}))
        self.assertNotIn("strokes", plain)
        self.assertEqual(told["strokes"], ["#050505", .04])
        self.assertEqual([beside._made(("panel", (5, 5, 5), .04), (16, 18, 20), 1, (x, .25, 1), (x, .25), (0, 0, 1), .001)[0] for x in (.5, .25)], [5, 16])
        for wrong in ({"panels_joint": "black"}, {"panels_joint_m": 3}):
            self.assertTrue(solid.errors([{"id": "a", **wrong}]), wrong)

    def test_a_model_laid_flat_is_shown(self):
        flat = {"parts": [{"cloth": [[[-.5, -.5, .075], [.5, -.5, .078]], [[-.5, .5, .078], [.5, .5, .075]]], "look": "water"}]}
        self.assertEqual(things.usual(flat)[2], .01)
        self.assertTrue(ai.solid_ai.catalogued({"things": {"flat": flat}}, "flat"))

    def test_one_height_given_alone_leaves_the_others(self):
        self.lay([("carport", BOX, 0, {"does": "covered"}), ("shelter", [[v + 6, w] for v, w in BOX], 0, {"does": "covered", "height_m": 2.5})])
        id = "carport"
        solid.save(self.file, [o for o in solid.load(self.file) if o["id"] != id] + [{"id": id, "form": "lean", "posts": True, "reads": [{"what": "low", "metres": 2.2}, {"what": "high", "metres": 3}]}])
        now = lambda: next((o["form"], o.get("posts"), {r["what"]: r["metres"] for r in o["reads"]}) for o in solid.load(self.file) if o["id"] == id)
        self.tool("raise", things=[{"thing": "carport", "under_m": 2}])
        self.assertEqual(now(), ("lean", True, {"low": 2.2, "high": 3, "under": 2}))
        self.tool("raise", things=[{"thing": "carport", "height_m": 3.2}])
        self.assertEqual(now(), ("lean", True, {"low": 2.2, "high": 3.2, "under": 2}))
        self.tool("raise", things=[{"thing": "carport", "form": "flat", "height_m": 2.8, "posts": False}])  # another form: its slope goes
        self.assertEqual(now(), ("flat", None, {"top": 2.8, "under": 2}))
        r = self.tool("raise", things=[{"thing": "shelter", "under_m": 2}])["things"][0]  # its top is told by the plan
        self.assertEqual((r["state"], solid.load(self.file)[-1]["reads"]), ("done", [{"what": "top", "metres": 2.5}, {"what": "under", "metres": 2}]))
        self.tool("raise", things=[{"thing": "carport", "only": True, "height_m": 2}])
        self.assertEqual(now(), ("flat", None, {"top": 2}))

    @unittest.skipUnless(test_ai.Image, "needs Pillow")
    def test_the_3d_is_measured_against_what_is_read_in_the_photo(self):
        self.lay([("pot", [[11, 8], [12, 8], [12, 9], [11, 9]], 1.5, {}), ("wall", [[11.5, 12], [14, 12], [14, 12.1], [11.5, 12.1]], 1, {})], {"name": "front", "x": 11.5, "y": 20})
        c = next(c for c in photos.load(self.file) if c["name"] == "front")
        L = [photos.eye(c).project(x, y, z) for x in (11, 12) for y in (8, 9) for z in (0, 1.5)]
        left, top, right, low = (f(p[i] for p in L) for f in (min, max) for i in (0, 1))
        middle, ask = [(left + right) / 2, (top + low) / 2], lambda **q: self.tool("beside", photo="front", centre=middle, wide=(right - left) * q.pop("times", 3), outline=[{"thing": "pot", **q}])
        r = ask(box=[left, top, right - left, low - top])["outline"][0]
        self.assertEqual(set(r["the_3d_is"].values()), {"the same"})
        for a, b in zip(r["3d_box"], (left, top, right - left, low - top)):
            self.assertAlmostEqual(a, b, delta=r["told_to_px"])
        self.assertIn("behind something else", r["hidden"])
        r = ask(box=[left, top, (right - left) * .8, low - top])["outline"][0]["the_3d_is"]
        self.assertRegex(r["width"], r"px wider \(\+2\d %\), about (19|20|21|22) cm")
        self.assertEqual((r["left_side"], "too far right" in r["right_side"]), ("the same", True))
        self.assertIn("goes out", ask(box=[left, top, 50, 50], times=.5)["outline"][0]["the_3d_is"]["width"])
        self.assertNotIn("the_3d_is", ask()["outline"][0])
        part = {"photo": "front", "colour_of": [round(left), round(top), 20, 20]}  # the picture is framed on it
        both = self.tool("beside", **part, outline=[{"thing": "pot"}])
        self.assertEqual(both["colour"], self.tool("beside", **part)["colour"])
        self.assertIn("3d_box", both["outline"][0])
        self.assertIn("goes with photo", str(self.tool("beside", things=["pot"], outline=[{"thing": "pot"}])))

    @unittest.skipUnless(test_ai.Image, "needs Pillow")
    def test_a_thing_found_behind_another_does_not_leave_the_count_again(self):
        self.lay([("wall", [[11, 8], [12, 8], [12, 9], [11, 9]], 1.5, {}), ("pane", [[10, 18], [13, 18], [13, 18.1], [10, 18.1]], 3, {})], {"name": "front", "x": 11.5, "y": 20})
        self.assertEqual(self.tool("beside", things=["wall"])["in_no_photo"], ["wall"])
        self.tool("beside", photo="front", without=["pane"])
        r = self.tool("beside", things=["wall"])  # shown the same way
        self.assertEqual((r["shows"], r["without"], r.get("in_no_photo", [])), (["wall"], ["pane"], []))
        r = self.tool("beside", alike=["wall"])
        self.assertEqual((r["like_their_photo"], "kept_but_seen_small" in r), (1, False))
        with unittest.mock.patch.object(solid_ai, "LARGE", 10 ** 9):
            self.assertEqual(self.tool("beside", alike=["wall"])["kept_but_seen_small"], ["wall"])
        self.assertEqual(self.tool("status", about=["wall"])["about"][0]["said_alike"]["largest_in"]["photo"], "front")
        self.assertEqual(self.tool("beside", things=["wall"]).get("like_their_photo", 1), 1)

    @unittest.skipUnless(test_ai.Image, "needs Pillow")
    def test_the_colour_of_a_part_of_a_photo_is_told_with_that_of_the_3d_there(self):
        self.lay([("wall", [[10, 8], [13, 8], [13, 9], [10, 9]], 4, {"look": "building", "colour": "#806040"})], {"name": "front", "x": 11.5, "y": 20})
        W, H = SIZE
        im = test_ai.Image.new("RGB", (W, H), "#90a0c0")
        im.paste("#ffffff", (0, 0, W // 2, 200))
        im.save(test_editor.anew(photos.folder(self.file), "front"), "PNG")
        at = lambda x, z: Camera({**eye("south"), "x": 11.5, "y": 20, "height_m": 1.7, "pitch_deg": 0, "roll_deg": 0}).project(x, 9, z)
        (l, t), (r, s) = at(10.5, 3), at(12.5, 1)
        wall, was = [l, t, r - l, s - t], Path(self.file).read_bytes()
        c = self.tool("beside", photo="front", colour_of=wall)["colour"]
        self.assertEqual(c["photo"], "#90a0c0")
        self.assertRegex(c["the_3d_is"], r"darker \(-\d+ of 255\), warmer \(\+\d+ of 100\)")
        self.assertGreater(int(c["3d"][1:3], 16), int(c["3d"][5:], 16) + 30)
        self.assertFalse({"mixed", "3d_mixed", "3d_empty"} & set(c))
        self.assertEqual(self.pictures[-1].getpixel((300, 450 // 2))[2] > self.pictures[-1].getpixel((900, 450 // 2))[2], True)  # framed on it, on both sides
        v = self.tool("look", photo="front")
        same = self.tool("beside", view=v["view"], colour_of=[q * 1200 / W for q in wall])["colour"]
        self.assertEqual((same["photo"], same["the_3d_is"]), (c["photo"], c["the_3d_is"]))
        c = self.tool("look", view=v["view"], colour_of=[540, 30, 120, 60])["colour"]
        self.assertEqual((c["photo"], c["of"]), ("#c8d0e0", [900, 50, 200, 100]))
        self.assertIn("mixed", c)
        for name in ("look", "beside"):  # several parts of one photo in one call
            one, two = self.tool(name, photo="front", colour_of=[wall, [0, 0, 50, 50]])["colour"]
            self.assertEqual([one["photo"], two["photo"]], [self.tool(name, photo="front", colour_of=q)["colour"]["photo"] for q in (wall, [0, 0, 50, 50])])
        self.assertIn("up to ten", self.tool("look", photo="front", colour_of=[[1, 2], [3]])[1])
        c = self.tool("beside", photo="front", colour_of=[0, 0, 50, 50])["colour"]
        self.assertEqual((c["photo"], c["3d"], c["why"]), ("#ffffff", None, "nothing is drawn there"))
        self.assertIn("% of that part", self.tool("beside", photo="front", colour_of=[l - 120, t, r - l, 100])["colour"]["3d_empty"])
        for asked, why in (({"photo": "front", "colour_of": [W - 10, 0, 20, 20]}, "inside the photo"), ({"view": v["view"]}, "goes with colour_of"), ({"colour_of": [0, 0, 5, 5]}, "in which photo")):
            for tool in ("look", "beside"):
                self.assertIn(why, self.tool(tool, **asked)[1])
        self.assertEqual(Path(self.file).read_bytes(), was)  # no colour is changed

    @unittest.skipUnless(test_ai.Image, "needs Pillow")
    def test_a_photo_that_shows_a_thing_whole_comes_before_a_closer_one_that_cuts_it(self):
        self.lay([("wall", [[10, 8], [13, 8], [13, 9], [10, 9]], 4, {})], {"name": "close", "x": 11.5, "y": 11}, {"name": "whole", "x": 11.5, "y": 22})
        self.assertEqual(self.tool("beside", things=["wall"])["photo"], "whole")

    def test_what_holds_once_a_height_is_taken_off_is_told(self):
        m, at = self.plan()
        s = sitefile.load(self.file)
        s["elements"][0]["height_m"] = 3
        sitefile.save(self.file, s)
        self.assertNotIn("told_by", self.tool("raise", things=[{"thing": "post", "height_m": 1}])["things"][0])
        t, = self.tool("raise", things=[{"thing": "post", "remove": True}])["things"]
        self.assertEqual((t["above_the_ground"][:10], t["told_by"]), ("top 3.00 m", "the plan"))

    @unittest.skipUnless(test_ai.Image, "needs Pillow")
    def test_two_things_of_one_name_are_told_apart(self):
        m, at = self.plan()
        s = sitefile.load(self.file)
        s["elements"].append({**s["elements"][0], "id": "p2", "shape": {**s["elements"][0]["shape"], "x": m["x"] + .5}})
        sitefile.save(self.file, s)
        self.assertEqual(sorted(self.tool("heights")["no_height"]), ["post (p)", "post (p2)"])
        self.tool("raise", things=[{"thing": "post (p2)", "height_m": 1}])
        self.assertEqual([o["id"] for o in solid.load(self.file)], ["p2"])

    def test_what_a_thing_carries_has_its_own_width_or_outline(self):
        m, at = self.plan()
        self.assertIn("give its part", self.tool("raise", things=[{"thing": "post", "height_m": 2, "wide_m": 3}])[1])
        hoops = [[1, 1], [3, 1], [3, 1.4], [1, 1.4]]
        self.tool("raise", things=[{"thing": "post", "part": "crown", "height_m": 5, "under_m": 2, "look": "wood", "wide_m": 3}, {"thing": "post", "part": "hoops", "height_m": 2.4, "open": True, "round_top": True, "points": hoops}])
        self.tool("raise", things=[{"thing": "post", "part": "crown", "wide_m": 4}])  # its heights stay
        parts = {t["part"]: t for t in solid.scene(self.file).things}
        self.assertAlmostEqual(max(p[0] for p in parts["crown"]["points"]) - min(p[0] for p in parts["crown"]["points"]), 4, delta=.1)
        self.assertAlmostEqual(parts["crown"]["high_m"] - parts["crown"]["ground_m"], 5, delta=.01)
        self.assertEqual(parts["hoops"]["points"], hoops)

    def test_a_click_added_leaves_what_the_marks_told(self):
        m, at = self.plan()
        k, q = next(iter(at.items()))
        s = sitefile.load(self.file)
        s["elements"][0]["shape"] = {"form": "ellipse", "x": m["x"], "y": m["y"], "length_m": .3, "width_m": .3, "angle_deg": 0}
        sitefile.save(self.file, s)
        self.tool("known", sizes=[{"kind": "tall", "marks": [m["name"]], "metres": 1.2}])
        self.assertEqual(len(solid.scene(self.file).things[0]["reads"]), 1)
        self.tool("raise", things=[{"thing": "post", "add": True, "clicks": [{"what": "top", "photo": k, "image": q}]}])
        self.assertEqual([("metres" in r, "photo" in r) for r in solid.load(self.file)[0]["reads"]], [(True, False), (False, True)])

    def test_a_height_taken_from_a_mark_can_be_taken_off_and_is_that_of_the_taller_thing(self):
        m, at = self.plan()
        s = sitefile.load(self.file)
        s["elements"][0].update(does="line", look="wood", shape={"form": "points", "points": [[m["x"], m["y"]], [m["x"] + 2, m["y"]]]})
        s["elements"].append({"id": "b", "name": "bed", "does": "go_around", "look": "earth", "shape": {"form": "points", "points": [[m["x"], m["y"]], [m["x"] + 2, m["y"]], [m["x"], m["y"] + 2]]}})
        sitefile.save(self.file, s)
        self.tool("known", sizes=[{"kind": "tall", "marks": [m["name"]], "metres": 1.2}])
        self.assertEqual({t["name"]: t["state"] for t in solid.scene(self.file).things}, {"post": "done", "bed": "missing"})
        self.tool("raise", things=[{"thing": "post", "remove": True}])
        self.assertEqual({t["state"] for t in solid.scene(self.file).things}, {"missing"})

    def test_one_roof_goes_beyond_the_walls_at_the_same_slope(self):
        for form, turn in (("gable", 0), ("gable", 90), ("lean", 0), ("hip", 0)):
            walls = thing([[8, 9], [12, 9], [12, 11], [8, 11]], "enclosed", "wood")
            over = {"form": "rectangle", "x": 9.5, "y": 10, "length_m": 5, "width_m": 3, "angle_deg": 0} if not turn else {"form": "rectangle", "x": 9.5, "y": 10, "length_m": 3, "width_m": 5, "angle_deg": 90}
            S = told([("low", "south", 10, 11, 2), ("high", "south", 10, 10 if form != "lean" else 9, 3)], form=form, e={**walls, "roof": {"form": form, "over": over}})
            t, F = S.things[0], S.faces(S.things[0])
            top = [p for k, f in F if k == "top" for p in f]
            self.assertEqual([round(f(p[k] for p in top), 2) for k in (0, 1) for f in (min, max)], [7, 12, 8.5, 11.5])
            self.assertAlmostEqual(min(p[2] for p in top), t["low_m"] - .5 * (t["high_m"] - t["low_m"]) / (1 if form != "lean" else 2), delta=.02)
            self.assertNotIn("post", {k for k, _ in F})
            self.assertAlmostEqual(max(p[0] for k, f in F if k == "wall" for p in f), 12, delta=.01)

    def shaped(self, top=2, does="closed", P=BOX, form="flat", **more):
        """The faces of a thing whose height is told, as they are drawn."""
        e = thing(P, does, height_m=top, **{k: v for k, v in more.items() if k in ("look", "thing", "roof")})
        S = told([], form, e, **{k: v for k, v in more.items() if k in solid.FLAGS})
        return shapes.dressed(S, S.things[0])

    def test_a_thing_told_apart_is_drawn_as_what_it_is(self):
        box = len(self.shaped())
        for more in ({"thing": "table"}, {"thing": "tunnel"}, {"round_top": True}, {"look": "water"}, {"thing": "tunnel", "does": "go_around", "look": "crops"}):
            F = self.shaped(**more)
            self.assertGreater(len(F), box, more)
            self.assertAlmostEqual(max(p[2] for _, f, _ in F for p in f), 2, delta=.03, msg=str(more))
            self.assertTrue(all(6.9 < x < 13.1 and 6.9 < y < 11.1 for _, f, _ in F for x, y, _ in f), more)
        self.assertEqual(len(self.shaped(thing="chair")), box)  # which side its back is on is not known

    def opened(self, what, corners, k="south", form="flat", clicks=(("top", "south", 7, 11, 3),), **more):
        S = told(clicks, form, **more)
        S.kept[0]["reads"].append({"what": what, "photo": k, "image": [seen(k, *p) for p in corners]})
        S.things = S._thing(S.site["elements"][0])
        return S, shapes.dressed(S, S.things[0])

    def test_a_window_is_on_the_wall_it_was_clicked_on_at_its_size(self):
        S, F = self.opened("window", ((8, 11, 1), (9.5, 11, 2.2)))
        (pane,), low = [f for _, f, k in F if k == "pane"], S.things[0]["low_m"]
        for k, (a, b) in enumerate(((8, 9.5), (10.935, 10.935), (1, 2.2))):
            self.assertAlmostEqual(min(p[k] for p in pane), a, delta=.04)
            self.assertAlmostEqual(max(p[k] for p in pane), b, delta=.04)
        self.assertAlmostEqual(low, 3, delta=.02)  # it says nothing of the height of the wall
        _, F = self.opened("door", ((8, 11, .3), (9, 11, 2)))
        self.assertAlmostEqual(min(p[2] for _, f, k in F if k == "timber" for p in f), 0, delta=.01)  # a door stands on the ground

    def test_a_window_is_set_back_into_a_hole_of_its_wall(self):
        S, F = self.opened("window", ((8, 11, 1), (9.5, 11, 2.2)))
        wall = sum(shapes._area([(p[0], p[2]) for p in f]) for k, f, look in F if look == "building" and all(abs(p[1] - 11) < .01 for p in f))
        self.assertAlmostEqual(wall, 6 * 3 - 1.5 * 1.2, delta=.15)
        self.assertAlmostEqual(next(f for _, f, k in F if k == "pane")[0][1], 11 - S.set["window_inset_m"], delta=.02)
        S.things[0]["openings"][0]["inset_m"] = .25  # its own, whatever the plan says
        self.assertAlmostEqual(next(f for _, f, k in shapes.dressed(S, S.things[0]) if k == "pane")[0][1], 10.75, delta=.02)
        del S.things[0]["openings"][0]["inset_m"]
        L = [{"id": "t", "reads": [{"what": "window", "photo": "south", "image": [[1, 2], [3, 4]], "inset_m": .25}, {"what": "top", "metres": 2}], "panels_joint": "#ffffff"}, {"id": "u"}]
        plain, later = solid.apart(L)
        self.assertNotIn("inset", str(plain))  # an older version opens it
        self.assertEqual((solid.errors(L), solid.whole(plain, later), solid.apart([{"id": "u"}])[1]), ([], L, []))
        self.assertIn("inset_m", str(solid.errors([{"id": "t", "reads": [{"what": "skylight", "photo": "p", "image": [[1, 2], [3, 4]], "inset_m": .2}]}])))
        S.things[0]["openings"].append({"what": "window", "photo": "south", "image": [seen("south", 10.5, 11, .6), seen("south", 12, 11, 1.7)]})
        for a, b in model.edges([(k, f) for k, f, look in shapes.dressed(S, S.things[0]) if look == "building"]):  # none is drawn where the wall was only cut
            if abs(a[1] - 11) < .01 and abs(b[1] - 11) < .01:
                x, z = (a[0] + b[0]) / 2, (a[2] + b[2]) / 2
                self.assertTrue(any(walk.near([(l, d), (r, d), (r, u), (l, u), (l, d)], x, z) < .05 for l, d, r, u in ((7, 0, 13, 3), (8, 1, 9.5, 2.2), (10.5, .6, 12, 1.7))), (a, b))
        S.things[0]["openings"][1:] = [{"what": "window", "photo": "south", "image": [seen("south", 10.5, 11, 1), seen("south", 12, 11, 2.203)]}]
        walls, _ = beside._ready({"told": {"id": "t"}, "painted": model.painting(shapes.dressed(S, S.things[0]), S.things[0])})  # a strip of 3 mm between two tops is a part of the wall, not a wire
        self.assertEqual({paint[0]: bool(sheet) for data, _ in walls for paint, *_, sheet in marshal.loads(data)[1]}, {"building": True, "frame": False, "pane": False})
        S.things[0]["openings"][1:] = [{"what": w, "photo": "south", "image": [seen("south", 10.5 + k, 11, k), seen("south", 11.5 - k, 11, 2 - k)]} for w, k in (("window", .2), ("door", 0))]
        F = [(f, look) for _, f, look in shapes.dressed(S, S.things[0]) if all(10.4 < p[0] < 11.6 for p in f) and all(abs(p[1] - 10.92) < .03 for p in f)]
        door, pane = (next(f[0][1] for f, look in F if look == k) for k in ("timber", "pane"))
        self.assertTrue(10.9 < door < pane < 10.95, (door, pane))  # the pane of a door goes back with it, and stays in front
        S.things[0]["openings"][1:] = []
        S.set = {**S.set, "window_inset_m": 0}
        self.assertEqual(sum(look == "building" for *_, look in shapes.dressed(S, S.things[0])), 5)  # four walls and the roof

    def test_a_skylight_lies_on_the_slope_it_was_clicked_on(self):
        clicks = [("low", "south", 7, 11, 2), ("low", "south", 13, 11, 2), ("high", "west", 7, 9, 3), ("high", "east", 13, 9, 3)]
        _, F = self.opened("skylight", ((9, 10.5, 2.25), (10, 9.7, 2.65)), form="gable", clicks=clicks)
        pane, = [f for _, f, k in F if k == "pane"]
        for x, y, z in pane:
            self.assertAlmostEqual(z, 3 - (y - 9) / 2, delta=.06)

    def test_a_cover_smaller_than_the_walls_is_laid_on_the_roof(self):
        over = {"form": "rectangle", "x": 9, "y": 9, "length_m": 2, "width_m": 2, "angle_deg": 0}
        S = told([("low", "south", 10, 11, 2), ("high", "west", 7, 9, 3)], "gable", thing(BOX, "enclosed", "mesh", roof={"form": "gable", "cover": "tarp", "over": over}))
        F = shapes.dressed(S, S.things[0])
        across = lambda look: [f(p[0] for k, q, l in F if k == "top" and l == look for p in q) for f in (min, max)]
        self.assertEqual([[round(v, 1) for v in across(k)] for k in ("mesh", "tarp")], [[7, 13], [8, 10]])

    def test_an_open_roof_is_beams_and_braces_go_from_its_posts(self):
        clicks = [(w, k, 7, 11 if k == "south" else 7, z) for w, z in (("top", 2.5), ("under", 2.3)) for k in ("south", "west")]
        e = thing(BOX, "covered", "wood")
        solid_roof, frame = (shapes.dressed(S := told(clicks, e=e, posts=True, **more), S.things[0]) for more in ({}, {"open": True}))
        area = lambda F: max(max(p[0] for p in f) - min(p[0] for p in f) for k, f, _ in F if all(abs(p[1] - 9) < 3 for p in f) and max(p[1] for p in f) - min(p[1] for p in f) > 3 and k != "post")
        self.assertGreater(area(solid_roof), 5)
        self.assertLess(area(frame), .3)
        S = told(clicks, e=e, posts=True, braces=True)
        self.assertEqual(len(shapes.dressed(S, S.things[0])) - len(solid_roof), 8 * 6)  # two for each of the four posts

    def test_a_chair_has_its_back_where_it_was_said(self):
        P = [[9.75, 9.75], [10.25, 9.75], [10.25, 10.25], [9.75, 10.25]]
        for deg, k, side in ((0, 0, 1), (180, 0, -1), (90, 1, 1), (270, 1, -1)):
            S = told([], "flat", thing(P, "closed", "wood", thing="chair", height_m=.9), back_deg=deg)
            top = [p[k] - 10 for _, f, _ in shapes.dressed(S, S.things[0]) for p in f if p[2] > .8]
            self.assertTrue(top and all(v * side > .1 for v in top), deg)

    def test_another_plan_has_its_own_things_and_its_own_heights(self):
        m, at = self.plan()
        folder = os.path.join(photos.folder(self.file), "plans")
        os.makedirs(folder)
        s = sitefile.load(self.file)
        s["elements"].append({**s["elements"][0], "id": "p2", "name": "chair"})
        sitefile.save(os.path.join(folder, "summer.json"), s)
        self.tool("raise", things=[{"thing": "post", "height_m": 1}, {"thing": "post", "height_m": 2, "plan": "summer"}])
        high = lambda plan: {t["id"]: t["low_m"] and round(t["low_m"] - t["ground_m"], 2) for t in solid.scene(self.file, plan=plan).things}
        self.assertEqual((high(""), high("summer")), ({"p": 1}, {"p": 2, "p2": None}))
        self.assertRaises(ValueError, high, "../site")
        names = lambda b: (j := json.loads(b[20:20 + struct.unpack("<I", b[12:16])[0]]), [o["name"] for o in j["nodes"]])
        first, summer = (names(self.call("GET", "/api/solid.glb" + q)[1]) for q in ("", "?plan=summer"))
        self.assertEqual(first[0]["scenes"][0]["extras"], {"plans": ["summer"]})  # the page lets one choose
        self.assertEqual(("chair (height unknown)" in first[1], "chair (height unknown)" in summer[1]), (False, True))
        self.assertEqual(self.call("GET", "/api/solid.glb?plan=other")[0], 400)

    def test_a_roof_overhead_is_seen_though_the_lens_cannot_show_all_of_it(self):
        eye = photos.eye({"id": "c", "name": "c", "image": [2000, 1500], "x": 0, "y": 0, "height_m": 1.6, "yaw_deg": 0, "pitch_deg": 0, "roll_deg": 5, "focal_px": 1500, "distortion": .01})
        roof = {"told": {"id": "roof"}, "fill": "#808080", "triangles": [[(-4, 1, 2.5), (4, 1, 2.5), (4, -5, 2.5)], [(-4, 1, 2.5), (4, -5, 2.5), (-4, -5, 2.5)]]}
        self.assertIsNone(eye.project(4, -.1, 2.5))
        (W, H), data, n = beside.seen([roof], eye, (0, 0, 2000, 1500))
        self.assertNotEqual(tuple(data[3 * W // 2:3 * W // 2 + 3]), beside.SKY)  # right above, no sky
        self.assertEqual(tuple(data[-3:]), beside.SKY)
        self.assertGreater(n["roof"], .15 * W * H)

    def test_a_pane_is_light_over_what_is_dark_and_a_wire_is_whole(self):
        eye = photos.eye({"id": "c", "name": "c", "image": [2000, 1500], "x": 0, "y": 0, "height_m": 1, "yaw_deg": 0, "pitch_deg": 0, "roll_deg": 0, "focal_px": 1500})
        wall = lambda id, fill, y, w, h, thin=1: {"told": {"id": id}, "painted": [{"fill": fill, "thin": thin, "triangles": [[(-w, y, 1 - h), (w, y, 1 - h), (w, y, 1 + h)], [(-w, y, 1 - h), (w, y, 1 + h), (-w, y, 1 + h)]]}]}
        at = lambda parts, x, y: (lambda r: r[1][3 * (y * r[0][0] + x)])(beside.seen(parts, eye, (0, 0, 2000, 1500)))
        dark, pane = wall("dark", "#202020", -6, 5, 5), lambda thin: wall("pane", "#f0f0f0", -4, 1, 1, thin)
        bare, mesh, glass = at([dark], 240, 180), at([dark, pane(.3)], 240, 180), at([dark, pane(.5)], 240, 180)
        self.assertTrue(bare < mesh < glass, (bare, mesh, glass))
        n = beside.seen([dark, pane(.5)], eye, (0, 0, 2000, 1500))[2]
        self.assertEqual(n["dark"], beside.seen([dark], eye, (0, 0, 2000, 1500))[2]["dark"])  # seen all the same through it
        (W, H), data, _ = beside.seen([wall("wire", "#000000", -6, 5, .005)], eye, (0, 0, 2000, 1500))
        drawn = [any(data[3 * (y * W + x)] < beside.SKY[0] - 40 for y in range(H)) for x in range(W)]
        self.assertTrue(all(drawn[drawn.index(True):W - drawn[::-1].index(True)]))

    def test_the_rows_of_a_paved_ground_are_turned(self):
        eye = photos.eye({"id": "c", "name": "c", "image": [1600, 1600], "x": 0, "y": 0, "height_m": 3, "yaw_deg": 0, "pitch_deg": 89.9, "roll_deg": 0, "focal_px": 1600})
        P = [(-3, -3, 0), (3, -3, 0), (3, 3, 0), (-3, 3, 0)]
        def rows(turn):  # how much more it changes down the picture than across: rows go across when above 0
            (W, H), d, _ = beside.seen([{"told": {"id": "g"}, "look": "wood", "fill": "#909090", "turn_deg": turn, "triangles": [P[:3], [P[0], P[2], P[3]]]}], eye, (0, 0, 1600, 1600))
            at = lambda x, y: d[3 * (y * W + x)]
            return sum(abs(at(x, y) - at(x, y + 3)) - abs(at(x, y) - at(x + 3, y)) for x in range(0, W - 3, 5) for y in range(0, H - 3, 5))
        self.assertLess(rows(0), 0)
        self.assertAlmostEqual(rows(90), -rows(0), delta=.3 * abs(rows(0)))
        self.assertLess(abs(rows(45)), .3 * abs(rows(0)))

    def test_the_pieces_of_a_ground_have_the_size_and_the_joints_told(self):
        q = {"look": "setts", "pieces": {"size_m": [.4, .2], "joint_m": .04, "joint": "#202020"}}
        pieces = model._pieces(q, "#808080")
        share = 1 - .36 * .16 / .08  # of the joints: the whole keeps the colour of the ground
        self.assertEqual((pieces[:3], pieces[4]), ([.4, .2, .04], "#202020"))
        self.assertAlmostEqual(int(pieces[3][1:3], 16) * (1 - share) + 32 * share, 128, delta=1)
        self.assertIsNone(model._pieces({"look": "setts"}, "#808080"))
        self.assertEqual(model._pieces({"look": "setts", "pieces": {"size_m": [.02, .02]}}, "#808080")[2], .01)
        made = ("setts", *pieces[:3], (180, 180, 180), (32, 32, 32))
        red = lambda u, v, px=.001: beside._made(made, (128, 128, 128), 1, (u, v, 0), (u, v), (0, 0, 1), px)[0]
        self.assertEqual([red(u, v) < 40 for u, v in ((.2, .1), (0, .1), (.2, .2), (.2, .3), (.4, .3), (.017, .1), (.024, .1))], [False, True, True, True, False, True, False])  # every other row is half a piece further
        self.assertEqual(red(.2, .1, 1), 128)  # from afar, its own colour
        said = lambda look="setts", **p: sitefile._element({"does": "ground", "look": look, "shape": {"form": "points", "points": [[0, 0], [1, 0], [1, 1]]}, "pieces": p})
        self.assertFalse(said(size_m=[.15, .14], joint_m=.01, joint="#222222"))
        for bad in (said("grass"), said(size_m=[.15]), said(size_m=[.15, 0]), said(size_m=[.1, .1], joint_m=.06), said(joint_m=.18), said(joint="black"), said(wide=1)):
            self.assertTrue(bad)

    def test_frosted_glass_and_water_show_behind_a_clear_pane(self):
        eye = photos.eye({"id": "c", "name": "c", "image": [400, 300], "x": 0, "y": 0, "height_m": 1, "yaw_deg": 0, "pitch_deg": 0, "roll_deg": 0, "focal_px": 400})
        def upright(id, look, fill, y, thin=1, r=5):
            P = [(-r, y, 1 - r), (r, y, 1 - r), (r, y, 1 + r), (-r, y, 1 + r)]
            return {"told": {"id": id}, "look": look, "fill": fill, "thin": thin, "triangles": [P[:3], [P[0], P[2], P[3]]]}
        wall, pane, cloudy = upright("wall", "frame", "#101010", -6), lambda y: upright("pane", "glass", "#b8d8e8", y, .2), lambda y: upright("cloudy", "frosted", "#e0e0e0", y, .7)
        def middle(*parts):
            (w, h), d, n = beside.seen(parts, eye, (0, 0, 400, 300))
            return d[3 * (h // 2 * w + w // 2)], n
        bare, through, before = middle(wall, cloudy(-4)), middle(wall, cloudy(-4), pane(-2)), middle(wall, cloudy(-2), pane(-4))
        self.assertGreater(through[1].get("cloudy", 0), 100000)
        self.assertAlmostEqual(through[0], bare[0], delta=30)
        self.assertGreater(through[0], middle(wall, pane(-2))[0] + 60)  # it hides the wall, behind the pane as well
        self.assertAlmostEqual(before[0], bare[0], delta=15)
        self.assertNotIn("cloudy", middle(wall, cloudy(-8), pane(-2))[1])  # behind the wall, it does not show

    def test_what_is_behind_a_long_board_stays_hidden_through_a_lens_that_bends(self):
        def box(x0, x1, y0, y1, z0, z1):
            P = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
            return [t for a, b, c, d in ((0, 1, 3, 2), (4, 5, 7, 6), (0, 1, 5, 4), (2, 3, 7, 6), (0, 2, 6, 4), (1, 3, 7, 5)) for t in ([P[a], P[b], P[c]], [P[a], P[c], P[d]])]
        boards = {"told": {"id": "boards"}, "look": "frame", "fill": "#e0c090", "triangles": [t for k in range(7) for t in box(-6, 6, -6.034, -6.01, k * .25, k * .25 + .25)]}
        battens = {"told": {"id": "battens"}, "look": "frame", "fill": "#404040", "triangles": [t for k in range(9) for t in box(-4 + k, -3.93 + k, -6.075, -6.056, 0, 1.75)]}
        for bend in (0, -.12):
            eye = photos.eye({"id": "c", "name": "c", "image": [2000, 1500], "x": -5, "y": -3, "height_m": 1.6, "yaw_deg": 35, "pitch_deg": 5, "roll_deg": 0, "focal_px": 1450, "distortion": bend})
            n = beside.seen([boards, battens], eye, (0, 0, 2000, 1500))[2]
            self.assertLess(n.get("battens", 0), 30, bend)
            self.assertGreater(n["boards"], 60000)

    def test_a_slab_on_the_grass_is_whole_through_a_lens_that_bends(self):
        eye = photos.eye({"id": "c", "name": "c", "image": [1920, 1080], "x": 0, "y": 0, "height_m": 2.5, "yaw_deg": 0, "pitch_deg": 17, "roll_deg": 0, "focal_px": 1340, "distortion": 0, "lens": "cylinder"})
        flat = lambda id, fill, P, z, **more: {"told": {"id": id}, "look": "frame", "fill": fill, "triangles": [[(*P[0], z), (*P[i], z), (*P[i + 1], z)] for i in range(1, len(P) - 1)], **more}
        grass = flat("grass", "#60a040", [(-30, 5), (30, 5), (30, -40), (-30, -40)], 0)
        for x, y in ((-2, -5), (0, -7), (2, -9)):
            P = [(x + .25 * math.cos(t), y + .25 * math.sin(t)) for t in [k * math.pi / 6 for k in range(12)]]
            alone, both = (beside.seen(L, eye, (0, 0, 1920, 1080))[2]["slab"] for S in [flat("slab", "#c0c0c0", P, .004)] for L in ([S], [grass, S]))
            self.assertEqual(both, alone, (x, y))
        # a wire moves nothing of what is drawn after it, in a part of the photo
        wire = {"told": {"id": "wire"}, "look": "frame", "fill": "#000000", "triangles": [[(2, -9, 0), (2.004, -9, 0), (2, -9, 1.5)]]}
        board = flat("board", "#a08060", [(-3, -8), (1, -8), (1, -7), (-3, -7)], .5, edge="#000000", lines=[((-3, -7, .5), (1, -7, .5))])
        (W, H), bare, _ = beside.seen([board], eye, (500, 200, 960, 540))
        (_, d, n) = beside.seen([wire, board], eye, (500, 200, 960, 540))
        self.assertGreater(n["wire"], 0)
        self.assertLess(sum(bare[i:i + 3] != d[i:i + 3] for i in range(0, len(d), 3)), 2 * H)

    def test_a_wire_far_away_is_as_faint_as_it_is_thin(self):
        eye = photos.eye({"id": "c", "name": "c", "image": [2000, 1500], "x": 0, "y": 0, "height_m": 1, "yaw_deg": 0, "pitch_deg": 0, "roll_deg": 0, "focal_px": 1500})
        def dark(far, w=.004):  # a square bar of 8 mm, and its edges
            P = [(x, -far + y, 1 + z) for x in (-far, far) for y, z in ((-w, -w), (w, -w), (w, w), (-w, w))]
            sides = [(k, (k + 1) % 4, (k + 1) % 4 + 4, k + 4) for k in range(4)]
            bar = {"told": {"id": "bar"}, "look": "metal", "fill": "#000000", "edge": "#000000", "triangles": [[P[i] for i in t] for a, b, c, d in sides for t in ((a, b, c), (a, c, d))], "lines": [(P[k], P[k + 4]) for k in range(4)]}
            (W, H), data, n = beside.seen([bar], eye, (0, 0, 2000, 1500))
            self.assertGreater(n["bar"], 0)
            return sum(1 - data[3 * (y * W + W // 2)] / beside.SKY[0] for y in range(H))
        for far in (6, 15, 30):  # what it darkens is what it covers, in pixels
            wide = .008 * 360 / far
            self.assertAlmostEqual(dark(far) / wide, 1, delta=.4, msg=far)

    def test_the_3d_beside_a_photo_has_the_strokes_of_the_page_and_the_edges_that_nothing_hides(self):
        page = (Path(beside.__file__).parent / "editor.html").read_text(encoding="utf-8")
        for look in json.loads(re.search(r"const MADE = (\[.*?\])", page)[1]):  # a material the page draws and that has no strokes here would look flat to an AI
            found = {beside._made(look, (100, 120, 140), .5, (x, .37, z), (x, z), n, .001) for x in [i / 50 for i in range(60)] for z in (.02, .29) for n in ((0, -1, 0), (0, 0, 1))}
            self.assertEqual(len(found) == 1, look == "frame", look)
        eye = photos.eye({"id": "c", "name": "c", "image": [2000, 1500], "x": 0, "y": 0, "height_m": 1, "yaw_deg": 0, "pitch_deg": 0, "roll_deg": 0, "focal_px": 1500})
        def wall(id, y, w, lines=()):
            a, b, c, d = (-w, y, 1 - w), (w, y, 1 - w), (w, y, 1 + w), (-w, y, 1 + w)
            return {"told": {"id": id}, "look": "frame", "fill": "#808080", "edge": "#000000", "triangles": [(a, b, c), (a, c, d)], "lines": lines}
        across = [((-1, -4, 1), (1, -4, 1))]
        dark = lambda *parts: (lambda r: (min(r[1][3 * (180 * 480 + 240) - 3 * 480 * 3::3 * 480][:6]), r[2]))(beside.seen(parts, eye, (0, 0, 2000, 1500)))
        (bare, n), (lined, same), (hidden, _) = dark(wall("w", -4, 1)), dark(wall("w", -4, 1, across)), dark(wall("w", -4, 1, across), wall("before", -2, .3))
        self.assertLess(lined, .7 * bare)
        self.assertEqual((n, hidden), (same, bare))  # a line takes nothing from what is counted as seen

    def test_the_shade_is_that_of_the_page_and_leaves_a_warm_colour_warm(self):
        page = (Path(beside.__file__).parent / "editor.html").read_text(encoding="utf-8")
        shade, sun = ([round(v, 3) for v in beside._light(n, n, 1, None)] for n in (tuple(-v for v in beside.SUN), beside.SUN))
        sun = [round(v - .03 * beside.SUN[2], 3) for v in sun]
        drawn = [[float(v) for v in L.split(",")] for L in re.search(r"vec3 l=mix\(vec3\((.*?)\),vec3\((.*?)\),light", page).groups()]
        self.assertEqual([shade, sun], drawn)
        self.assertEqual([list(q) for q in zip(shade, sun)], json.loads(re.sub(r"(?<!\d)\.", "0.", re.search(r"rgb\(\.\.\.(\[\[.*?\]\])\.map\(\(\[dark, lit\]", page)[1])))  # without WebGL 2
        self.assertLess(max(shade) - min(shade), .05)

    @unittest.skipUnless(test_ai.Image, "needs Pillow")
    def test_a_model_is_shown_with_the_materials_of_the_page(self):
        site = {**sitefile.EMPTY, "things": {n: {"en": n, "look": n, "parts": [{"box": [1, 1, 1]}]} for n in ("wood", "brick", "frame")}}
        colours = {}
        for n in site["things"]:
            im = ai.solid_ai._seen(ai.solid_ai.catalogued(site, n), 100, 0, 0)
            self.assertEqual(im.size, (100, 100))
            self.assertEqual(im.getpixel((0, 0)), beside.SKY)
            colours[n] = len(set(im.crop((30, 30, 70, 70)).getdata()))
        self.assertGreater(min(colours["wood"], colours["brick"]), 5)
        self.assertEqual(colours["frame"], 1)

    def test_one_thing_is_looked_for_without_a_picture(self):
        S = told([("top", "south", 7, 11, 2.5), ("top", "south", 13, 11, 2.5)])
        parts, box = model.parts(S), (0, 0, 2000, 1500)
        behind = {"name": "behind", "told": {"id": "behind", "state": "done"}, "look": "frame", "fill": "#000000", "edge": "#000000", "lines": [], "triangles": [((9.5, 8, .2), (10.5, 8, .2), (10, 8, 1))]}
        eye = S.eyes["south"]
        whole = beside.seen([*parts, behind], eye, box)[2]
        for i in ("t", "behind"):
            size, data, n = beside.seen([*parts, behind], eye, box, i)
            self.assertEqual((size, data, list(n)), (None, None, [i]))
            self.assertAlmostEqual(n[i], whole.get(i, 0), delta=.05 * whole["t"])
        self.assertEqual(beside.seen([behind], eye, box, "behind")[2]["behind"] > 0, True)
        self.assertEqual(n["behind"], 0)

    def test_the_3d_beside_a_photo_is_the_same_from_several_processes(self):
        self.plan()
        S = solid.scene(self.file)
        c = next(c for c in photos.load(self.file) if photos.laid(c))
        box = (0, 0, *c["image"])
        self.addCleanup(share.stop)
        self.addCleanup(beside._packed.clear)
        for parts in (model.parts(S), model.parts(S)[:1]):  # then the plan changes
            alone, several = (beside.painter(self.file, parts, n)(c, box)() for n in (1, 2))
            self.assertEqual(alone, several)
        self.assertEqual(beside.painter(self.file, model.parts(S), 2, {"p"})(c, box)()[2].get("p"), None)

    @unittest.skipUnless(test_ai.Image, "needs Pillow")
    def test_a_process_keeps_only_what_it_paints_and_once_for_several_plans(self):
        parts = model.parts(told([], "flat", thing(BOX, "go_around", "wood", height_m=2)))
        data, eye = [pickle.dumps(o) for o in parts], photos.eye({"id": "c", "name": "c", "image": SIZE, "x": 10, "y": 26, "height_m": 1.6, "yaw_deg": 0, "pitch_deg": 0, "roll_deg": 0, "focal_px": 1500})
        one = beside.unpacked(data)
        self.assertTrue(all(a is b for a, b in zip(one, beside.unpacked(data, one), strict=True)))
        self.assertFalse(any({"painted", "triangles", "lines"} & set(o) for o in one))
        box = (0, 0, *SIZE)
        shown = beside.seen(one, eye, box)
        self.assertEqual(shown, beside.seen(parts, eye, box))
        self.assertTrue(shown[2])

    def test_a_thing_is_seen_from_all_its_sides_where_it_stands(self):
        box = lambda i, x, y, l, w, **k: {**thing([[x, y], [x + l, y], [x + l, y + w], [x, y + w]], "closed", "stone", **k), "id": i, "name": i}
        sitefile.save(self.file, {**sitefile.EMPTY, "extent": {"width_m": 12, "height_m": 12}, "elements": [box("crate", 6, 6, .5, .5, height_m=.5, colour="#c02020"), box("wall", 5, 6.7, 3, .2, height_m=.7)]})
        r = self.tool("beside", around="crate")
        self.assertEqual((r["around"], r["hidden_from"]), ("crate", ["from the bottom of the plan"]))
        red = lambda k: (lambda c: c[0] > 2 * c[1])(self.pictures[0].convert("RGB").getpixel((k % 3 * 390 + 195, k // 3 * 412 + 217)))
        self.assertEqual([red(k) for k in range(5)], [False, True, True, True, True])
        self.assertEqual(self.tool("beside", around="crate", without=["wall"]).get("hidden_from"), None)
        self.assertTrue(red(0))
        self.assertIn("around goes alone", self.tool("beside", around="crate", things=["wall"])[1])
        reds = lambda: sum(r > 2 * g for r, g, _ in self.pictures[0].convert("RGB").resize((100, 102)).getdata())
        near, far = (self.tool("beside", around="crate", seen_from={"turn_deg": 135, "up_deg": 30, **w}) and reds() for w in ({}, {"wide_m": 5}))
        self.assertGreater(near, 5 * far)
        self.assertGreater(far, 20)
        self.assertIn("goes with around", self.tool("beside", things=["wall"], seen_from={"turn_deg": 0, "up_deg": 0})[1])

    def test_the_3d_is_kept_once_and_for_few_plans(self):
        self.plan()
        c, solid_ai = next(c for c in photos.load(self.file) if photos.laid(c)), ai.solid_ai
        data = [pickle.dumps(o) for o in model.parts(solid.scene(self.file))]
        self.addCleanup(beside._held.clear)
        self.addCleanup(solid_ai._made.clear)
        self.assertIsNone(beside._seen("plan 0", 0, None, set(), c, (0, 0, *c["image"])))  # it has not what it was not sent: it is asked again with it
        for n in range(beside.PLANS + 2):
            beside._seen(f"plan {n}", n, data, set(), c, (0, 0, *c["image"]))
            beside._keep(solid_ai._made, f"plan {n}", (n,))
        self.assertEqual([len(k) for k in (beside._held, solid_ai._made)], [beside.PLANS] * 2)
        self.assertFalse([o for _, L in beside._held.values() for o in L if {"painted", "triangles"} & o.keys()])

    def test_what_a_change_leaves_as_it_was_is_kept_once(self):
        self.plan()
        self.addCleanup(ai.solid_ai._made.clear)
        self.addCleanup(beside._held.clear)
        c = next(c for c in photos.load(self.file) if photos.laid(c))
        s = sitefile.load(self.file)
        post = s["elements"][0]
        s["elements"].append({**post, "id": "p2", "name": "far", "shape": {**post["shape"], "x": post["shape"]["x"] + 6}})
        sitefile.save(self.file, s)
        H = self.srv.RequestHandlerClass
        h = H.__new__(H)

        was = ai.solid_ai._prints(h)
        self.assertIs(ai.solid_ai._prints(h), was)
        solid.save(self.file, [*solid.load(self.file), {"id": "p2", "form": "flat", "reads": [{"what": "top", "metres": 1}]}])
        self.assertEqual({k for k, v in ai.solid_ai._prints(h).items() if v != was.get(k)}, {"p2"})  # as soon as either file is written
        solid.save(self.file, [o for o in solid.load(self.file) if o["id"] != "p2"])

        def painted():
            parts = ai.solid_ai.built(h)[1]
            self.assertEqual({k for o in parts for k in o}, {"told", "ends", "packed"})  # what paints them is left to who paints
            beside.painter(self.file, parts)(c, (0, 0, 40, 30))()
            return {o["told"].get("id"): o for o in beside._held[self.file][1]}
        L = [painted()]
        was = ai._site(h)
        self.assertIs(ai._site(h), was)  # read once as long as its file is the same
        s["elements"][-1]["shape"]["x"] += 1
        sitefile.save(self.file, s)
        L.append(painted())
        self.assertEqual(ai._site(h), s)
        self.assertNotEqual(was, s)
        self.assertIs(L[0]["p"], L[1]["p"])
        self.assertNotEqual(L[0]["p2"], L[1]["p2"])
        self.assertEqual(ai.solid_ai.glb(*ai.solid_ai.whole(h)), model.glb(solid.scene(self.file)))

    def test_what_other_processes_work_out_is_the_same(self):
        self.plan()
        self.addCleanup(share.stop)
        s, S = sitefile.load(self.file), solid.scene(self.file)
        alone, several = ((editor._checked.__wrapped__(json.dumps(s), n), ai.solid_ai.glb((r := share.run(n, ai.solid_ai._built, self.file))[0], [o["packed"] for o in r[1]]), ai.solid_ai._Best(s, S, n).g.c, ai._hiding.__wrapped__(json.dumps(s), n).c) for n in (1, 2))
        self.assertEqual(alone, several)
        self.assertEqual(alone[1], model.glb(S))
        share.stop()
        with unittest.mock.patch.dict(share._plans, clear=True):  # the first work of a new process, which knows nothing yet
            for apart in (self.file, None, "a trial", self.file):  # each plan in its own of the two processes for that, and always the same
                share.run(4, ai.solid_ai._built, self.file, apart=apart)
            self.assertEqual((set(share._pools), share._plans), ({0, 1, 2}, {self.file: 0, "a trial": 1}))  # it was not done here for want of a process
        self.assertRaises(ValueError, share.run, 2, editor._solid, self.file, "../other", None)  # what is wrong is told all the same

    def test_the_3d_of_who_is_followed_holds_its_zone_only(self):
        self.plan()
        s = sitefile.load(self.file)
        post = s["elements"][0]
        x, y = post["shape"]["x"], post["shape"]["y"]
        s["elements"].append({**post, "id": "p2", "name": "far", "shape": {**post["shape"], "x": x + 6}})
        sitefile.save(self.file, s)
        self.tool("zones", who="chief", set=[{"who": "trees", "zone": [[x - 1, y - 1], [x + 1, y - 1], [x + 1, y + 1], [x - 1, y + 1]]}])
        told = {q: self.call("GET", "/api/solid.glb" + q)[1] for q in ("", "?zone=trees", "?zone=chief", "?zone=nobody")}
        names = {q: {o["extras"]["id"] for o in json.loads(b[20:20 + struct.unpack("<I", b[12:16])[0]])["nodes"] if "id" in o.get("extras", {})} for q, b in told.items()}
        self.assertEqual(names, {"": {"p", "p2"}, "?zone=trees": {"p"}, "?zone=chief": {"p", "p2"}, "?zone=nobody": {"p", "p2"}})
        self.assertLess(len(told["?zone=trees"]), len(told[""]))

    def test_openings_and_heights_are_told_apart(self):
        m, at = self.plan()
        k, (x, y) = next(iter(at.items()))
        hole = lambda d: {"what": "window", "photo": k, "image": [[x - d, y], [x + d, y + 9]]}
        self.tool("raise", things=[{"thing": "post", "height_m": 1.2}])
        self.tool("raise", things=[{"thing": "post", "clicks": [hole(5)], "look": "brick"}])
        self.tool("raise", things=[{"thing": "post", "clicks": [hole(3)]}])
        o, = solid.load(self.file)
        self.assertEqual((o["look"], [r["what"] for r in o["reads"]], o["reads"][1]["image"][0][0]), ("brick", ["top", "window"], x - 3))
        self.tool("raise", things=[{"thing": "post", "height_m": 1.3}])
        self.assertEqual({r["what"]: r.get("metres") for r in solid.load(self.file)[0]["reads"]}, {"top": 1.3, "window": None})
        had = self.tool("status", about=["post"])["about"][0]["openings"]  # as they are told, they can be given again, with what changes
        self.tool("raise", things=[{"thing": "post", "clicks": [{**o, "frame_colour": "#303030"} for o in had]}])
        self.assertEqual([r for r in solid.load(self.file)[0]["reads"] if r["what"] == "window"], [{"what": "window", "photo": o["reads"][1]["photo"], "image": o["reads"][1]["image"], "frame_colour": "#303030"}])
        self.assertIn("told by raise", self.tool("draw", things=[{"name": "way in", "does": "opening", "colour": "#303030", "points": [{"plan": [1, 1]}, {"plan": [2, 1]}]}])[1])

    def test_a_wall_of_bricks_has_the_colours_it_was_told(self):
        self.plan()
        red, dark, joint = "#a0402c", "#5c2a22", "#e8e0d0"
        def wall():
            glb = self.call("GET", "/api/solid.glb")[1]
            return next(m for m in json.loads(glb[20:20 + struct.unpack("<I", glb[12:16])[0]])["materials"] if m["name"] == "brick")
        self.tool("raise", things=[{"thing": "post", "height_m": 1.2, "look": "brick"}])
        self.assertNotIn("extras", wall())
        self.tool("raise", things=[{"thing": "post", "bricks": [red, dark], "joint": joint}])  # told alone: its height stays
        self.assertEqual(wall()["extras"], {"bricks": [red, dark, joint]})
        o, = solid.load(self.file)
        self.assertEqual((o["look"], o["bricks"], o["joint"], o["reads"][0]["metres"]), ("brick", [red, dark], joint, 1.2))
        self.assertTrue(solid.errors([{**o, "bricks": ["red"]}]) and solid.errors([{**o, "bricks": [red] * 4}]))
        rgb = lambda c: tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
        look, near = ("brick", rgb(red), rgb(dark), rgb(joint)), []
        for px in (.001, 1):
            near.append([beside._made(look, (120, 60, 50), 1, (u, 0, v), (u, v), (0, 1, 0), px)[:3] for u in (.0625 + .125 * i for i in range(20)) for v in (.045, .09, .135)])
        self.assertEqual(set(near[1]), {(120, 60, 50)})  # from afar, one colour
        self.assertIn(rgb(joint), {tuple(map(round, c)) for c in near[0]})
        self.assertTrue(any(c[0] < 100 for c in near[0]) and any(140 < c[0] < 180 and c[1] < 80 for c in near[0]))

    def test_what_is_told_can_be_all_there_is(self):
        m, at = self.plan()
        k, (x, y) = next(iter(at.items()))
        self.tool("raise", things=[{"thing": "post", "height_m": 1.2, "look": "brick", "glass": True, "clicks": [{"what": "window", "photo": k, "image": [[x - 5, y], [x + 5, y + 9]]}]}])
        self.tool("raise", things=[{"thing": "post", "height_m": 1.3, "only": True}])
        self.assertEqual(solid.load(self.file), [{"id": "p", "form": "flat", "reads": [{"what": "top", "metres": 1.3}]}])

    @unittest.skipUnless(test_ai.Image, "needs Pillow")
    def test_the_person_reads_a_height_on_the_page_with_the_same_tools(self):
        self.plan()
        do = lambda b: (lambda code, r: (code, json.loads(r)))(*self.call("POST", "/api/do", b))
        self.assertEqual(do({}), (200, {}))  # only asked whether this page may change things
        code, r = self.call("GET", "/api/see?" + urllib.parse.urlencode({"tool": "heights", "with": json.dumps({"things": ["p"]})}))
        r = json.loads(r)
        self.assertEqual((code, r["kept"], len(r["pictures"]), len(r["tiles"])), (200, [], 1, 2))
        for o in r["tiles"]:
            left, top, w, h, x, y, wide = o["tile"]
            self.assertTrue(left in (0, ai.WIDE // 2) and w > 0 and wide > 0, o)
        code, r = do({"tool": "raise", "with": {"things": [{"thing": "p", "height_m": 1.2}]}})
        self.assertEqual((code, len(r["pictures"]), solid.load(self.file)[0]["reads"][0]["metres"]), (200, 1, 1.2))
        self.assertEqual(json.loads(self.call("GET", "/api/live?after=0&given=0&acted=0")[1])["given"], [])
        self.assertEqual(do({"tool": "erase", "with": {"back_to": int(r["told"][0]["undo"].split()[-1])}})[0], 200)
        self.assertEqual(solid.load(self.file), [])
        self.assertEqual([do({"tool": k, "with": b})[0] for k, b in (("click", {"photo": "south", "clicks": []}), ("add_photos", {"files": ["/etc/passwd"]}), ("nothing", {}))], [400] * 3)

    def test_water_stays_in_what_holds_it_and_a_bed_under_hoops_is_open(self):
        F = self.shaped(look="water", thing="hot_tub")
        self.assertIn("water", {k for _, _, k in F})
        self.assertLess(max(p[2] for _, f, k in F if k == "water" for p in f), 2)
        self.assertEqual({k for _, _, k in self.shaped(does="go_around", look="crops", thing="tunnel")}, {"metal"})
        S = told([], "flat", thing(BOX, "go_around", "crops", thing="tunnel", height_m=2))
        self.assertIn(model.LOOK["crops"][0], [o["fill"] for o in model.parts(S) if o.get("told", {}).get("id") == "t" and o.get("triangles")])

    def test_a_conifer_is_a_cone_and_a_crown_stands_on_a_trunk(self):
        F = self.shaped(4, look="leaves", thing="conifer")
        self.assertEqual(len({(round(x, 3), round(y, 3)) for _, f, _ in F for x, y, z in f if z > 3.9}), 1)
        self.assertEqual({k for *_, k in F}, {"leaves"})
        clicks = [(w, k, 10, 9, z) for w, z in (("top", 4), ("under", 1.5)) for k in ("south", "west")]
        S = told(clicks, "round", thing(BOX, "closed", "leaves"))
        self.assertEqual({k for *_, k in shapes.dressed(S, S.things[0])}, {"leaves", "wood"})

    def test_glass_and_wire_mesh_are_seen_through(self):
        for more, thin in (({"glass": True}, shapes.THIN["glass"]), ({"look": "mesh"}, shapes.THIN["mesh"]), ({}, None)):
            S = told([("low", "south", 7, 11, 2.5), ("low", "south", 13, 11, 2.5)], "flat", thing(BOX, "closed", more.get("look", "building"), height_m=2.5), **{k: v for k, v in more.items() if k == "glass"})
            self.assertEqual(min((shapes.THIN.get(k) for _, _, k in shapes.dressed(S, S.things[0])), key=str), thin)

    def test_a_material_takes_a_colour_of_its_own(self):
        self.assertEqual((model.paint("leaves #2f3b2c")[:2], model.paint("#c04040")[:2], model.paint("leaves")[1]), (("leaves", "#2f3b2c"), ("frame", "#c04040"), model.LOOK["leaves"][0]))
        part = {"box": [1, 1, 1]}
        wrong = lambda look: things.errors({"parts": [{**part, "look": look}]}, sitefile.MADE)
        self.assertEqual([bool(wrong(k)) for k in ("leaves #2f3b2c", "#2f3b2c", "leaves", "leaves#2f3b2c", "hay #2f3b2c", "leaves #2f3b")], [False] * 3 + [True] * 3)
        self.assertEqual(set(sitefile.MADE) - set(model.LOOK), set())
        branch = things.built({"parts": [{**part, "look": k} for k in ("bark", "bark #554433")]})
        self.assertEqual({(q["look"], q["fill"]) for q in model.painting([(k, f, l) for k, l, f in branch])}, {("bark", model.LOOK["bark"][0]), ("bark", "#554433")})
        for does, clicks in (("closed", [("top", "south", 10, 11, 1.8)]), ("ground", [])):
            e = {**thing(BOX, does, "leaves"), "colour": "#2f3b2c"}
            self.assertEqual(sitefile.errors({**sitefile.EMPTY, "elements": [e]}), [])
            painted = [q for o in model.parts(told(clicks, e=e)) if o["told"].get("id") == "t" for q in o.get("painted", [o]) if q["triangles"]]
            self.assertEqual({(q["look"], q["fill"]) for q in painted}, {("leaves", "#2f3b2c")}, does)
        self.assertTrue(sitefile.errors({**sitefile.EMPTY, "elements": [{**e, "colour": "green"}]}))

    def test_each_ground_of_a_tall_pile_lies_above_the_one_below(self):
        s = {**sitefile.EMPTY, "extent": {"width_m": 9, "height_m": 9}, "elements": [{**thing([[1, 1], [8 - k / 10, 1], [8 - k / 10, 8], [1, 8]], "ground", "earth"), "id": str(k), "name": str(k)} for k in range(24)]}
        z = [max(p[2] for T in o["triangles"] for p in T) for o in model.parts(solid.Scene(s, [], [], [])) if o["name"].isdigit()]
        self.assertEqual(len(z), 24)
        self.assertTrue(all(b - a > 5e-4 for a, b in zip(z, z[1:])), z)

    def test_grounds_side_by_side_are_level_and_of_one_piece_when_of_one_material(self):
        S = told([], e=thing([[1, 1], [4, 1], [4, 4], [1, 4]], "ground", "grass"))
        lay = lambda i, look, *P: {**S.site["elements"][0], "id": i, "name": i, "look": look, "shape": {"form": "points", "points": [list(p) for p in P]}}
        S.site["elements"] = [lay("a", "grass", (1, 1), (4, 1), (4, 4), (1, 4)), lay("b", "grass", (4, 1), (7, 1), (7, 4), (4, 4)), lay("c", "gravel", (7, 1), (9, 1), (9, 4), (7, 4)), lay("d", "concrete", (2, 2), (3, 2), (3, 3), (2, 3)),
                              *(lay(f"e{n}", "gravel", (n / 4, 6), (n / 4 + .25, 6), (n / 4 + .25, 7), (n / 4, 7)) for n in range(30))]
        P = {o["told"].get("id"): o for o in model.parts(S)}
        high = {i: round(max(p[2] for T in o["triangles"] for p in T), 3) for i, o in P.items() if i}
        self.assertEqual({high[i] for i in high if i != "d"}, {high["a"]})  # nothing to see between them, however many they are
        self.assertGreater(high["d"], high["a"])
        at = lambda i, x: [l for l in P[i]["lines"] if all(abs(p[0] - x) < .001 for p in l)]
        self.assertEqual([bool(at(*k)) for k in (("a", 1), ("a", 4), ("b", 4), ("b", 7), ("c", 7))], [True, False, False, True, True])

    def test_stepping_stones_are_apart_on_what_is_under_them(self):
        S = told([], e=thing([[2, 2], [8, 2], [8, 3], [2, 3]], "ground", "steps"))
        q = next(o for o in model.parts(S) if o.get("told", {}).get("id") == "t")
        area = sum(abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) / 2 for a, b, c in q["triangles"])
        self.assertAlmostEqual(area, 12 * 3.06 * .23 ** 2, delta=.05)
        self.assertTrue(all(2 <= x <= 8 and 2 <= y <= 3 for T in q["triangles"] for x, y, _ in T))

    def test_water_that_lies_deep_is_below_its_banks_even_past_the_edge_of_the_plan(self):
        S = told([], e=thing([[-4, 5], [30, 5], [30, 7], [-4, 7]], "go_around", "water"), flat=True, deep_m=1)
        land, water = (next(o for o in model.parts(S) if o["told"].get(k) == v and "triangles" in o) for k, v in (("does", "land"), ("id", "t")))
        high = lambda o, x, y: next(model._on(T, x, y) for T in o["triangles"] if min(model._shares(T, x, y)) >= -1e-9)
        self.assertLess(max(abs(p[2] + 1) for T in water["triangles"] for p in T), .1)
        self.assertAlmostEqual(high(water, -3, 6), -1, delta=.05)
        self.assertAlmostEqual(high(land, 10, 7.1), 0, delta=.01)
        self.assertTrue(solid.errors([{"id": "t", "flat": True, "deep_m": 0}]))
        self.assertTrue(solid.errors([{"id": "t", "flat": True, "look": "invisible"}]))  # the 3D has no colour for it

    def test_the_bed_of_a_pond_goes_down_from_its_edge_under_water_that_is_seen_through(self):
        pond = {**thing([[4, 4], [12, 4], [12, 12], [8, 9], [4, 12]], "go_around", "water"), "id": "pond"}
        lawn = {**thing([[0, 0], [20, 0], [20, 20], [0, 20]], "ground", "grass"), "id": "lawn"}
        stone = {**thing([[12.1, 7], [13, 7], [13, 8], [12.1, 8]], "closed", "stone", height_m=.3), "id": "stone"}
        for told_, surface, most in ({}, 0, .5), ({"deep_m": .4, "bed_m": 1.2}, -.4, 1.2):
            S = solid.Scene({**sitefile.EMPTY, "extent": {"width_m": 20, "height_m": 20}, "elements": [lawn, pond, stone]}, [], [], [{"id": "pond", "flat": True, **told_}])
            P = model.parts(S)
            water, = (o for o in P if o["told"].get("id") == "pond" and "thin" in o)
            self.assertTrue(all(abs(p[2] - surface) < .1 for T in water["triangles"] if shapes._area(T) > 1e-6 for p in T))
            self.assertTrue(water["lines"] and all(abs(p[2] - surface) < .1 for l in water["lines"] for p in l))  # its edge is not drawn up on the bank
            bed = lambda x, y: min(model._on(T, x, y) for o in P if o["name"] == "thing (bed)" for T in o["triangles"] if min(model._shares(T, x, y)) >= -1e-9)
            self.assertAlmostEqual(bed(4.3, 6), surface - .3, delta=.1)
            self.assertAlmostEqual(bed(6, 6), surface - most, delta=.15)
            for o in P:  # neither the land nor the grass hides the bed; both go up to the shore, level, where the stone stands
                if o["told"]["does"] in ("land", "ground"):
                    self.assertFalse([T for T in o["triangles"] if min(model._shares(T, 6, 6)) >= 0 and shapes._area(T) > 1e-6])
                    self.assertTrue(all(abs(p[2]) < .05 for T in o["triangles"] for p in T))
                    self.assertTrue([T for T in o["triangles"] if min(model._shares(T, 12.05, 6.01)) >= 0 and shapes._area(T) > 1e-6])
            self.assertEqual([(o["look"], o["fill"]) for o in P if o["name"] == "thing (bed)"], [("earth", model.LOOK["earth"][0])])
        S = solid.Scene({**sitefile.EMPTY, "extent": {"width_m": 20, "height_m": 20}, "elements": [lawn, pond]}, [], [], [{"id": "pond", "flat": True, "deep_m": .4, "bed_look": "gravel_dark", "bed_colour": "#2f2a22"}])
        self.assertEqual([(o["look"], o["fill"]) for o in model.parts(S) if o["name"] == "thing (bed)"], [("gravel_dark", "#2f2a22")])  # its banks are of the same piece
        self.assertTrue(solid.errors([{"id": "t", "flat": True, "bed_m": 0}]) and solid.errors([{"id": "t", "flat": True, "bed_look": "water"}]) and solid.errors([{"id": "t", "flat": True, "bed_colour": "dark"}]))

    def slab(self, reads=({"what": "top", "metres": .09},), more=(), rise=lambda x, y: 0, looks={}):
        known = [{"id": f"{x}-{y}", "name": "m", "x": x, "y": y, "z": rise(x, y), "margin_m": .02} for x in range(0, 13, 3) for y in range(0, 13, 3)]
        lawn = {**thing([[0, 0], [12, 0], [12, 12], [0, 12]], "ground", "grass"), "id": "lawn", "name": "lawn"}
        slab = {**thing([[3, 3], [9, 3], [9, 8], [3, 8]], "ground", "concrete"), "id": "slab", "name": "slab"}
        site = {**sitefile.EMPTY, "extent": {"width_m": 12, "height_m": 12}, "elements": [lawn, slab, *more]}
        return site, solid.Scene(site, [], known, [{"id": "slab", "form": "flat", "reads": [*reads], **looks}] if reads else [])

    def test_a_slab_with_a_level_of_its_own_is_even_with_an_upright_edge_and_moves_nothing_beside_it(self):
        high = lambda P, name, x, y: max((model._on(T, x, y) for o in P if o["name"] == name for T in o["triangles"] if shapes._area(T) > 1e-6 and min(model._shares(T, x, y)) >= -1e-9), default=None)
        post = {**thing([[2.9, 5], [3.4, 5], [3.4, 5.5], [2.9, 5.5]], "closed", "wood", height_m=1), "id": "out", "name": "out"}
        box = {**thing([[5, 5], [6, 5], [6, 6], [5, 6]], "closed", "wood", height_m=1), "id": "box", "name": "box"}
        rug = {**thing([[4, 6.5], [8, 6.5], [8, 7.5], [4, 7.5]], "ground", "gravel"), "id": "rug", "name": "rug"}
        hill = lambda x, y: .02 * x
        site, S = self.slab(more=[box, rug, post], rise=hill)
        P, before = model.parts(S), model.parts(self.slab((), [box, rug, post], hill)[1])
        top = S.ground(6, 5.5) + .09
        for x, y in ((3.1, 3.1), (6, 4), (8.9, 7.9)):
            self.assertAlmostEqual(high(P, "slab", x, y), top, delta=.03)
        self.assertAlmostEqual(high(P, "rug", 5, 7) - high(P, "slab", 5, 7), high(before, "rug", 5, 7) - high(before, "slab", 5, 7), places=6)
        for x, y in ((2.95, 5), (6, 2.95), (9.05, 5), (6, 8.05), (1, 1)):
            self.assertAlmostEqual(high(P, "lawn", x, y), high(before, "lawn", x, y), places=6)
        self.assertIsNone(high(P, "lawn", 6, 4))
        edge, = (o for o in P if o["name"] == "slab (edge)")
        self.assertEqual((edge["look"], round(sum(math.dist(*sorted({p[:2] for p in T})[::len({p[:2] for p in T}) - 1]) for T in edge["triangles"]) / 2, 3)), ("concrete", 22))  # all around, once
        self.assertTrue(all(min(abs(x - 3), abs(x - 9), abs(y - 3), abs(y - 8)) < 1e-6 for T in edge["triangles"] for x, y, _ in T))
        self.assertEqual(holes.slits(site, P), [])
        self.assertEqual({k: v[0] for k, v in S.on.items()}, {"box": "slab", "rug": "slab"})  # what goes beyond stands on the ground
        t = next(t for t in S.things if t["id"] == "box")
        self.assertAlmostEqual(t["ground_m"], top, delta=.001)
        self.assertAlmostEqual(t["low_m"] - t["ground_m"], 1, delta=.001)
        for told_ in (holes.floats, holes.buried):
            self.assertNotIn("box", [o["id"] for o in told_(*holes.pieces_of(P))])
        self.assertNotIn("painted", edge)
        self.assertEqual([o["look"] for o in model.parts(self.slab(looks={"look": "brick"})[1]) if o["name"] == "slab (edge)"], ["brick"])
        for looks, seen_ in (({"look": "gravel_dark"}, ("concrete", model.LOOK["gravel_dark"][0])), ({"look": "stone", "edge_colour": "#4a4a48"}, ("stone", "#4a4a48")), ({"edge_colour": "#4a4a48"}, ("concrete", "#4a4a48"))):
            self.assertEqual([(o["look"], o["fill"]) for o in model.parts(self.slab(looks=looks)[1]) if o["name"] == "slab (edge)"], [seen_])

    def test_what_goes_beyond_a_slab_stands_on_it_when_told_so(self):
        tub = {**thing([[2.8, 5], [3.8, 5], [3.8, 6], [2.8, 6]], "closed", "wood", height_m=.5), "id": "tub", "name": "tub"}
        plant = {**thing([[3.2, 5.2], [3.6, 5.2], [3.6, 5.6], [3.2, 5.6]], "closed", "leaves", height_m=.8), "id": "plant", "name": "plant"}
        post = {**tub, "id": "post", "name": "post", "shape": thing([[8.8, 5], [9.3, 5], [9.3, 6], [8.8, 6]])["shape"]}
        feet = lambda S: {t["id"]: round(t["ground_m"], 3) for t in S.things}
        self.assertEqual(feet(self.slab(more=[tub, plant, post])[1]), {"tub": 0, "plant": .09, "post": 0})
        site, S = self.slab(more=[tub, plant, post], looks={"carries": ["tub", "gone"]})
        self.assertEqual(feet(S), {"tub": .09, "plant": .09, "post": 0})
        self.assertNotIn("tub", [o["id"] for told_ in (holes.floats, holes.buried) for o in told_(*holes.pieces_of(model.parts(S)))])

    def test_a_slab_shows_no_edge_where_the_ground_is_as_high_and_the_higher_of_two_shows_theirs(self):
        site, S = self.slab(({"what": "top", "metres": 0},))
        self.assertFalse([o for o in model.parts(S) if o["name"] == "slab (edge)"])
        step = {**thing([[9, 3], [11, 3], [11, 8], [9, 8]], "ground", "stone"), "id": "step", "name": "step"}
        site, S = self.slab(more=[step])
        S = solid.Scene(site, [], [], [*S.kept, {"id": "step", "form": "flat", "reads": [{"what": "top", "metres": .2}]}])
        P = model.parts(S)
        between = {o["name"] for o in P if o["name"].endswith("(edge)") for T in o["triangles"] if all(abs(p[0] - 9) < 1e-6 for p in T)}
        self.assertEqual((between, holes.slits(site, P)), ({"step (edge)"}, []))

    def test_a_slab_told_a_height_at_each_corner_has_one_slope_and_no_edge_where_it_is_level_with_the_ground(self):
        at = lambda *P: [{"what": "top", "metres": z, "at": [x, y]} for x, y, z in P]
        site, S = self.slab(at((3, 3, .09), (3, 8, .09), (9, 3, 0), (9, 8, 0)))
        P = model.parts(S)
        edge, = (o for o in P if o["name"] == "slab (edge)")
        for x, high in ((3, .09), (9, 0)):
            self.assertAlmostEqual(solid._high(S.slabs["slab"]["plane"], x, 5), high, places=6)
        self.assertFalse([T for T in edge["triangles"] if all(abs(p[0] - 9) < 1e-6 for p in T)])
        self.assertEqual(holes.slits(site, P), [])
        twisted = self.slab(at((3, 3, .09), (3, 8, .09), (9, 3, 0), (9, 8, .4)))[1].slabs["slab"]
        for x, y, z in ((9, 8, .4), (3, 3, .09), (9, 3, 0), (9, 5.5, .2), (6, 3, .045)):  # no slope holds these four: it goes through each, and is even between two
            self.assertAlmostEqual(solid._high(twisted["plane"], x, y), z, places=6)
        site, S = self.slab(at((9, 8, 0), (3, 3, .09), (9, 3, 0), (3, 8, 0)), [{**thing([[4, 4], [5, 4], [5, 5], [4, 5]], "closed", "wood", height_m=1), "id": "box", "name": "box"}])  # told in any order
        P = model.parts(S)
        edge, = (o for o in P if o["name"] == "slab (edge)")
        self.assertFalse([T for T in edge["triangles"] if all(abs(p[0] - 9) < 1e-6 for p in T) or all(abs(p[1] - 8) < 1e-6 for p in T)])  # nothing where it is level with the ground, all along
        self.assertEqual(holes.slits(site, P), [])
        for told_ in (holes.floats, holes.buried):
            self.assertEqual(told_(*holes.pieces_of(P)), [])

    def test_no_void_shows_under_a_slab_level_with_what_is_beside_it(self):
        _, S = self.slab([{"what": "top", "metres": z, "at": [x, y]} for x, y, z in ((3, 3, .09), (3, 8, .09), (9, 3, 0), (9, 8, 0))])
        P = {o["name"]: o for o in model.parts(S)}
        side = lambda o: [p for T in o["triangles"] if all(abs(p[0] - 9) < 1e-6 for p in T) for p in T]
        top = max(p[2] for T in P["slab"]["triangles"] for p in T if abs(p[0] - 9) < 1e-6)
        lawn = max(p[2] for T in P["lawn"]["triangles"] for p in T)
        self.assertGreater(top, lawn)  # drawn one layer above
        heights = [p[2] for p in side(P["slab (lip)"])]
        self.assertAlmostEqual(max(heights), top, places=6)
        self.assertAlmostEqual(min(heights), lawn, places=6)
        self.assertEqual(P["slab (lip)"]["fill"], P["slab"]["fill"])

    def test_a_slab_level_with_uneven_ground_on_one_side_has_no_edge_there(self):
        bumps = lambda x, y: .06 * math.sin(x) + .05 * math.cos(1.3 * y)
        rug = {**thing([[2.99, 3], [4, 3], [4, 8], [2.99, 8]], "ground", "stone"), "id": "rug", "name": "rug"}  # a hair beyond the slab it lies on
        site, S = self.slab([{"what": "top", "metres": z, "at": [x, y]} for x, y, z in ((3, 3, .09), (3, 8, .09), (9, 3, 0), (9, 8, 0))], [rug], bumps)
        P = model.parts(S)
        edge, = (o for o in P if o["name"] == "slab (edge)")
        high = [max(p[2] for p in T) - min(p[2] for p in T) for T in edge["triangles"] if all(abs(p[0] - 9) < 1e-6 for p in T)]
        self.assertLess(max(high, default=0), .03)
        self.assertEqual(S.on["rug"][0], "slab")
        self.assertEqual([o for o in holes.slits(site, P) if o["of"] == "rug"], [])

    def test_a_slab_whose_clicks_are_lost_lies_as_the_ground_and_carries_nothing(self):
        step = {**thing([[4, 4], [6, 4], [6, 6], [4, 6]], "ground", "stone"), "id": "step", "name": "step"}
        site, S = self.slab(({"what": "top", "photo": "gone", "image": [1, 1]},), [step])
        S = solid.Scene(site, [], [], [*S.kept, {"id": "step", "form": "flat", "reads": [{"what": "top", "metres": .2}]}])
        self.assertIsNone(S.slabs["slab"]["plane"])
        self.assertAlmostEqual(S.slabs["step"]["plane"][2], .2)
        self.assertEqual({o["name"] for o in model.parts(S) if o["name"].endswith("(edge)")}, {"step (edge)"})

    def test_a_pool_in_a_slab_is_below_its_top(self):
        pool = {**thing([[5, 4], [7, 4], [7, 6], [5, 6]], "go_around", "water"), "id": "pool", "name": "pool"}
        site, S = self.slab(more=[pool])
        S = solid.Scene(site, [], [], [*S.kept, {"id": "pool", "flat": True, "deep_m": .3}])
        P = model.parts(S)
        water, = (o for o in P if o["name"] == "pool")
        self.assertTrue(all(abs(p[2] + .21) < .05 for T in water["triangles"] if shapes._area(T) > 1e-6 for p in T))
        self.assertGreater(max(p[2] for o in P if o["name"] == "pool (bed)" for T in o["triangles"] for p in T), .09)  # its banks go up to the top of the slab
        self.assertEqual(holes.slits(site, P), [])

    def test_the_clicks_on_a_slab_tell_a_level_top_or_one_steady_slope(self):
        ends = [("top", "south", 7, 11, 1), ("top", "south", 13, 11, 1), ("top", "west", 7, 7, 1), ("top", "north", 13, 7, 1)]
        S = told(ends, e=thing(does="ground", look="concrete"))
        self.assertAlmostEqual(S.slabs["t"]["plane"][2], 1, delta=.03)
        self.assertEqual(S.slabs["t"]["plane"][:2], (0, 0))
        self.assertAlmostEqual(S.ground(10, 9), 0, delta=.02)
        S = told([(*c[:4], 1 + (c[2] - 7) * .2) for c in ends], e=thing(does="ground", look="concrete"))
        self.assertAlmostEqual(S.slabs["t"]["plane"][0], .2, delta=.02)
        self.assertAlmostEqual(S.slabs["t"]["plane"][1], 0, delta=.02)

    def test_no_slit_opens_in_the_ground_around_a_pond(self):
        def slits(L):  # the corners of a triangle that lie on the side of another one, above or below it
            L, out = [T for T in L if shapes._area(T) > 1e-6], 0
            for a, b in {(a, b) for T in L for a, b in zip(T, (*T[1:], T[0]))}:
                l = math.dist(a[:2], b[:2])
                for p in {p for T in L for p in T}:
                    k = ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / l ** 2
                    out += 0 <= k <= 1 and math.dist(p[:2], [a[i] + k * (b[i] - a[i]) for i in (0, 1)]) < 1e-6 and abs(p[2] - a[2] - k * (b[2] - a[2])) > .001
            return out
        known = [{"id": f"{x}-{y}", "name": "m", "x": x, "y": y, "z": .06 * x + .15 * math.sin(1.3 * y + x), "margin_m": .02} for x in range(0, 9, 2) for y in range(0, 9, 2)]
        for n in (4, 8, 21):
            shore = [[4 + 1.5 * math.cos(2 * math.pi * k / n), 4 + 1.2 * math.sin(2 * math.pi * k / n)] for k in range(n)]
            pond = {**thing(shore, "go_around", "water"), "id": "pond"}
            earth = {**thing([[1.3, 1.4], [6.7, 1.4], [6.7, 4.3], [1.3, 4.3]], "ground", "earth"), "id": "earth", "name": "earth"}
            site = {**sitefile.EMPTY, "extent": {"width_m": 8, "height_m": 8}, "elements": [earth, pond]}
            P = model.parts(solid.Scene(site, [], known, [{"id": "pond", "flat": True, "deep_m": .3}]))
            self.assertEqual(holes.slits(site, P), [])  # its upright banks are none
            at = lambda name: {tuple(round(v, 6) for v in p[:2]): p[2] for p in sorted((p for o in P if o["name"] == name for T in o["triangles"] for p in T), key=lambda p: p[2])}
            bank, soil = at("thing (bed)"), at("earth")
            shared = [abs(bank[k] - z) for k, z in soil.items() if k in bank and k[1] < 4.29]  # not at the end of the earth
            self.assertGreater(len(shared), 3)
            self.assertLess(max(shared), 1e-6)  # the bank goes up to the earth: no bare ground between
            for name in ("ground", "earth"):
                with self.subTest(sides=n, on=name):
                    self.assertEqual(slits(next(o for o in P if o["name"] == name)["triangles"]), 0)

    def test_what_lies_whole_on_deep_water_floats_on_it_and_what_goes_over_it_does_not(self):
        pond = {**thing([[2, 2], [12, 2], [12, 12], [2, 12]], "go_around", "water"), "id": "pond"}
        square = lambda x, y, r=.4: [[x - r, y - r], [x + r, y - r], [x + r, y + r], [x - r, y + r]]
        kept = [{"id": "pond", "flat": True, "deep_m": .6}]
        for more in ({"thing": "duck"}, {"thing": "table"}, {}):
            with self.subTest(more):
                for x, foot in ((7, -.6), (16, 0), (12, 0)):  # on it, beside it, over its edge
                    s = {**sitefile.EMPTY, "extent": {"width_m": 20, "height_m": 20}, "elements": [pond, thing(square(x, 7), "closed", "wood", height_m=.5, **more)], "things": {"duck": {"parts": [{"ball": [.3, .2, .2]}]}}}
                    S = solid.Scene(s, [], [], kept)
                    t = next(t for t in S.things if t["id"] == "t")
                    Z = [p[2] for _, f, _ in shapes.dressed(S, t) for p in f]
                    self.assertAlmostEqual(min(Z), foot)
                    self.assertAlmostEqual(max(Z), foot + .5)
                    self.assertAlmostEqual(next(o for o in S.told() if o["id"] == "t")["ground_m"], foot)
                    self.assertEqual("m below the bank" in S.water.get("t", ""), x == 7)
                    self.assertEqual("goes beyond" in S.water.get("t", ""), x == 12 and "thing" in more)
        sheet = {**thing(square(7, 7), "closed", "water", height_m=.02), "thing": "sheet"}  # a sheet of water on the water
        S = solid.Scene({**s, "elements": [pond, sheet], "things": {"sheet": {"parts": [{"box": [.8, .8, .02], "look": "water"}]}}}, [], [], kept)
        self.assertEqual((list(S.afloat), next(o for o in S.told() if o["id"] == "t")["ground_m"]), (["t"], -.6))
        for does in ("go_around", "ground"):  # its water is as far below the bank whatever it is drawn as, and what lies on it with it
            S = solid.Scene({**s, "elements": [{**pond, "does": does}, sheet], "things": {"sheet": {"parts": [{"box": [.8, .8, .02], "look": "water"}]}}}, [], [], kept)
            top = {o["told"]["id"]: max(p[2] for q in o.get("painted", [o]) for T in q["triangles"] for p in T) for o in model.parts(S) if o["told"].get("id") and not o["name"].endswith("(bed)")}
            self.assertAlmostEqual(top["pond"], -.6, delta=.05, msg=does)
            self.assertAlmostEqual(top["t"], -.58, delta=.05, msg=does)
        S = solid.Scene({**s, "elements": [{**pond, "thing": "sheet"}], "things": {"sheet": {"parts": [{"box": [.8, .8, .02], "look": "water"}]}}}, [], [], kept)
        self.assertEqual((S.afloat, S.water), ({}, {}))  # a water is not on itself
        fence = {**thing([[1, 7], [13, 7]], "line", "wood", height_m=1)}
        S = solid.Scene({**s, "elements": [pond, fence]}, [], [], kept)
        self.assertAlmostEqual(min(p[2] for t in S.things if t["id"] == "t" for _, f in S.faces(t) for p in f), 0)

    def test_the_top_read_in_photos_stays_where_it_was_seen_when_the_foot_is_on_deep_water(self):
        pond = {**thing([[2, 2], [18, 2], [18, 18], [2, 18]], "go_around", "water"), "id": "pond"}
        S = told([("top", "south", 7, 11, 1.5), ("top", "south", 13, 11, 1.5)], e=thing(does="closed", look="wood"))
        P = {**S.site, "elements": [pond, *S.site["elements"]]}
        T = solid.Scene(P, list(S.photos.values()), S.marks, [*S.kept, {"id": "pond", "flat": True, "deep_m": .6}])
        t, = (t for t in T.things if t["id"] == "t")
        self.assertAlmostEqual(t["low_m"], S.things[0]["low_m"], places=2)
        self.assertAlmostEqual(t["ground_m"], -.6, places=2)

    def test_a_colour_goes_on_a_model_that_has_its_own(self):
        look = lambda parts, **more: {l for *_, l in model._coloured([(k, f, m) for k, m, f in things.built({"look": "stone", "parts": parts}, "stone")], "stone", more.get("colour"))}
        big, small = {"box": [1, 1, 1], "look": "#d9a72c"}, {"box": [.2, .2, .2], "at": [0, 0, 1], "look": "leaves #2f5b2c"}
        self.assertEqual(look([big, small]), {"#d9a72c", "leaves #2f5b2c"})
        self.assertEqual(look([big, small], colour="#102030"), {"#102030", "leaves #2f5b2c"})
        self.assertEqual(look([{**small, "box": [2, 2, 2]}, big], colour="#102030"), {"#d9a72c", "leaves #102030"})  # its material stays
        self.assertEqual(look([big, {**small, "look": "stone"}], colour="#102030"), {"#d9a72c", "stone #102030"})  # what is of the main material first, as before

    def test_a_large_thing_told_by_squares_is_seen_the_same(self):
        lawn = thing([[1, 1], [19, 1], [19, 19], [1, 19]], "ground", "grass")
        parts = model.parts(solid.Scene({**sitefile.EMPTY, "extent": {"width_m": 20, "height_m": 20}, "elements": [{**lawn, "id": "lawn", "name": "lawn"}, {**thing([[9, 9], [11, 9], [11, 11], [9, 11]], "closed", height_m=1), "id": "box", "name": "box"}]}, [], [], []))
        eye = photos.eye({"image": [1600, 1200], "x": 10, "y": 18, "height_m": 1.6, "yaw_deg": 0, "pitch_deg": 5, "roll_deg": 0, "focal_px": 1200})  # it stands on what it sees
        look = lambda few: [beside.seen([{**o} for o in parts], eye, (0, 0, 1600, 1200), only) for only in (None, "box", "lawn") for beside.FEW in (few,)]
        was = beside.FEW
        try:
            whole, cut = look(math.inf), look(10)
        finally:
            beside.FEW = was
        self.assertEqual([r[2] for r in whole], [r[2] for r in cut])
        self.assertGreater(whole[0][2]["lawn"], 1000)
        self.assertLess(sum(a != b for a, b in zip(whole[0][1], cut[0][1])), len(cut[0][1]) / 100)  # but for lines that cross in one pixel

    def test_a_thing_that_was_sent_is_kept_folded_and_reads_the_same(self):
        S = told([], "flat", thing(BOX, "go_around", "wood", height_m=2))
        model._painted.clear(), solid_ai._sent.clear()
        plain = [*map(pickle.dumps, unfolded(model.parts(S)))]
        self.assertEqual([solid_ai._packed(o)["packed"] for o in model.each_part(S)], plain)
        drawn = [v for *_, v in model._painted.values()]
        self.assertTrue(drawn and all(list.__len__(d) == 0 and d.data for d in drawn))
        self.assertEqual([*map(pickle.dumps, unfolded(model.parts(S)))], plain)
        for o in model.parts(S):  # the same drawing, told otherwise: opened again to be sent
            if "painted" in o:
                got = pickle.loads(solid_ai._packed({**o, "told": {**o["told"], "margin_m": 9}})["packed"])
                self.assertEqual((got["told"]["margin_m"], got["painted"]), (9, [*o["painted"]]))

    def test_what_did_not_change_is_kept_and_what_did_is_made_again(self):
        box = lambda i, x, y, l, does="closed", look="wood", **more: {**thing([[x, y], [x + l, y], [x + l, y + l], [x, y + l]], does, look, **more), "id": i, "name": i}
        E = [box("lawn", 1, 1, 12, "ground", "grass"), box("path", 2, 2, 3, "ground", "stone"), box("pond", 8, 2, 3, "go_around", "water"), box("shed", 5, 8, 2, height_m=2), box("post", 9, 9, .1, height_m=2), box("roof", 8.9, 8.9, 3, "covered", height_m=2.4)]
        kept = [{"id": "pond", "flat": True, "deep_m": .3}]
        made = lambda E, kept=kept, marks=(): model.parts(solid.Scene({**sitefile.EMPTY, "extent": {"width_m": 20, "height_m": 20}, "elements": E}, [], [*marks], kept))
        change = lambda i, **more: [{**e, **more} if e["id"] == i else e for e in E]
        level = [{"id": str(k), "name": str(k), "x": x, "y": y, "z": z} for k, (x, y, z) in enumerate(((0, 0, 0), (20, 0, 1), (0, 20, 0), (20, 20, 1)))]
        for args in ((change("shed", height_m=3),), (change("lawn", look="gravel"),), (change("path", colour="#808080"),), ([e for e in E if e["id"] != "pond"],), (E, [{**kept[0], "deep_m": .5}]), (E, kept, level)):
            before = made(E)
            self.assertTrue(all(o["painted"] is p["painted"] for o, p in zip(before, made(E)) if "painted" in o))
            after = made(*args)
            self.assertNotEqual(before, after)
            told_ = [unfolded(L) for L in (before, after)]
            for L, plain in zip((before, after), told_):  # as it goes to the other processes
                self.assertEqual([pickle.loads(solid_ai._packed(o)["packed"]) for o in L], plain)
            model._painted.clear()
            model._lands.clear()
            self.assertEqual(told_[1], unfolded(made(*args)))

    def test_nothing_stands_that_nobody_drew(self):
        for look in ("water", "earth", "crops", "stone"):
            self.assertEqual([o["name"] for o in model.parts(told([], e=thing(BOX, "go_around", look))) if "painted" in o], [])

    def test_what_is_kilometres_wide_by_mistake_costs_no_more_than_a_large_plan(self):
        far = [[1, 1], [9e4, 1], [9e4, 6e4], [1, 6e4]]
        for look in ("stone", "earth", "water", "steps"):
            P = model.parts(told([], e={**thing(far, "go_around", look)}))
            self.assertLess(sum(len(q["triangles"]) for o in P for q in o.get("painted", [o])), 400_000, look)
            self.assertLessEqual(max(p[0] for t in P[0]["triangles"] for p in t), 40.01)  # no further from the plan than it is wide
        long = model.Land(lambda x, y: 0, 1e6, .1)
        self.assertLess(long.nx * long.ny, 3 * model.MOST)

    def test_a_round_thing_of_stone_is_a_boulder_and_a_pot_holds_earth(self):
        stone = {**thing(BOX, "closed", "stone", height_m=.5), "shape": {"form": "ellipse", "x": 10, "y": 9, "length_m": 1, "width_m": .6, "angle_deg": 30}}
        F = shapes.dressed(*(lambda S: (S, S.things[0]))(told([], e=stone)))
        self.assertTrue(all(math.dist(p[:2], (10, 9)) <= .5001 and -.001 <= p[2] <= .5001 for _, f, _ in F for p in f))
        pot = shapes.dressed(*(lambda S: (S, S.things[0]))(told([], e=thing([[9, 9], [10, 9], [10, 9.5], [9, 9.5]], "closed", "earth", height_m=.4))))
        self.assertEqual({k for *_, k in pot}, {"earth"})

    def test_a_crown_without_leaves_is_branches_inside_what_was_read(self):
        S = told([], "round", {**thing(BOX, "closed", "leaves"), "shape": {"form": "ellipse", "x": 10, "y": 9, "length_m": 4, "width_m": 4, "angle_deg": 0}, "height_m": 6}, look="wood")
        F = shapes.dressed(S, S.things[0])
        self.assertEqual({k for *_, k in F}, {shapes.BARK})
        self.assertTrue(all(math.dist(p[:2], (10, 9)) < 2.1 and p[2] <= 6.001 for _, f, _ in F for p in f))

    def test_the_pane_of_a_door_is_in_front_of_it(self):
        S = told([("low", "south", 7, 11, 2.5), ("low", "south", 13, 11, 2.5)])
        S.things[0]["openings"] = [{"what": w, "photo": "south", "image": [seen("south", 9, 11, z0), seen("south", 11, 11, z1)]} for w, z0, z1 in (("window", 1, 1.8), ("door", 0, 2))]
        away = {k: max(p[1] for p in f) for _, f, k in shapes.dressed(S, S.things[0]) if k in ("pane", "timber")}
        self.assertGreater(away["pane"], away["timber"] + .01)

    def test_the_walls_and_the_roof_of_a_glass_building_have_bars(self):
        clicks = [("low", "south", 7, 11, 2.5), ("low", "south", 13, 11, 2.5), ("high", "south", 10, 9, 4)]
        def bars(glass=True, **more):
            S = told(clicks, "gable", thing(BOX, **more), **({"glass": True} if glass else {}))
            return [f for _, f, k in shapes.dressed(S, S.things[0]) if k == "frame"]
        walls, all_ = bars(), bars(roof={"form": "gable", "cover": "glass"})
        self.assertTrue(walls)
        self.assertGreater(len(all_), len(walls))
        self.assertEqual(len({round(sum(p[0] for p in f) / 4, 1) for f in walls if all(abs(p[1] - 11) < .1 for p in f)} & {8, 9, 10, 11, 12}), 5)  # one a metre along six metres
        for x, y, z in (p for f in all_ for p in f):  # none goes out of the building
            self.assertTrue(6.9 < x < 13.1 and 6.9 < y < 11.1 and -.1 < z < 4.2, (x, y, z))
        self.assertFalse(bars(glass=False))

    def test_a_window_has_the_panes_it_was_told(self):
        clicks = [("low", "south", 7, 11, 2.5), ("low", "south", 13, 11, 2.5), ("high", "south", 10, 9, 4)]
        def bars(**more):
            S = told(clicks, "gable", thing(BOX))
            return sum(k == "frame" for *_, k in shapes._opening(S, S.things[0], {"what": "window", "photo": "south", "image": [seen("south", 9, 11, 1), seen("south", 11, 11, 1.8)], **more}))
        one = bars() // 5  # four sides, and an upright bar in the middle of a wide one
        self.assertEqual([bars(panes=p) // one for p in ([1, 1], [2, 1], [3, 2])], [4, 5, 7])

    def test_a_door_and_its_frame_have_colours_of_their_own(self):
        o = {"what": "door", "photo": "south", "image": [seen("south", 9, 11, .3), seen("south", 10, 11, 2)]}
        S = told([("low", "south", 7, 11, 2.5), ("low", "south", 13, 11, 2.5)], "flat", thing(BOX), frames_colour="#303030")
        looks = lambda **more: (S.things[0].update(openings=[{**o, **more}]), {look for *_, look in shapes.dressed(S, S.things[0])} - {"building"})[1]
        self.assertEqual(looks(), {"timber", "frame #303030"})
        self.assertEqual(looks(colour="#6f7f8c", frame_colour="#f0f0f0"), {"timber #6f7f8c", "frame #f0f0f0"})
        wrong = lambda what, **more: solid.errors([{"id": "t", "form": "flat", "reads": [{**o, "what": what, **more}]}])
        self.assertEqual([bool(wrong("door", colour=c)) for c in ("#6f7f8c", "grey")], [False, True])
        self.assertTrue(solid.errors([{"id": "t", "form": "flat", "reads": [{"what": "top", "photo": "south", "image": [1, 1], "colour": "#6f7f8c"}]}]))

    def test_a_roof_its_panels_and_the_frames_have_colours_of_their_own(self):
        clicks, roof = [("low", "south", 7, 11, 2.5), ("low", "south", 13, 11, 2.5), ("high", "south", 10, 9, 4)], {"form": "gable", "cover": "slate", "panels": [{"form": "rectangle", "x": 10, "y": 10, "length_m": 1, "width_m": .5, "angle_deg": 0}]}
        def made(e={}, **more):
            S = told(clicks, "gable", thing(BOX, **{"roof": roof, "colour": "#d0c0a0", **e}), **more)
            S.things[0]["openings"] = [{"what": "window", "photo": "south", "image": [seen("south", 9, 11, 1), seen("south", 11, 11, 1.8)]}]
            return {(q["look"], q["fill"]) for q in model._dressed(S, S.things[0], S.site["elements"][0])}
        usual, own = {k: model.LOOK[k][0] for k in ("gravel_dark", "panel", "frame", "pane")}, {"gravel_dark": "#5a5048", "panel": "#15181c", "frame": "#202020"}
        told_, walls = {"cover_colour": own["gravel_dark"], "panels_colour": own["panel"], "frames_colour": own["frame"]}, {("building", "#d0c0a0")}
        self.assertEqual(made(), walls | set(usual.items()))
        self.assertEqual(made(**told_), walls | set({**usual, **own}.items()))
        plain = {k: v for k, v in roof.items() if k != "cover"}
        self.assertIn(("frame", "#5a5048"), made({"roof": plain}, look="brick", cover_colour="#5a5048"))  # a roof is not of bricks
        self.assertIn(("glass", "#5a5048"), made({"roof": {**roof, "cover": "glass"}}, cover_colour="#5a5048"))

    def test_a_roof_is_made_of_a_material_of_the_plan(self):
        self.plan()
        slates = lambda name, near: self.tool("make_material", name=name, near=near, colour="#303438", layers=[{"shape": "box", "size_m": [.2, .18], "every_m": [.2, .2], "colours": ["#50565c"]}])
        slates("slates", "wood"), slates("boards", "wood")
        self.assertIn("no material is called tiles here, there are: slates, boards; make_material", str(self.tool("raise", things=[{"thing": "post", "cover_material": "tiles"}])))
        self.tool("raise", things=[{"thing": "post", "height_m": 1.2, "cover_colour": "#5a5048"}])
        self.tool("raise", things=[{"thing": "post", "cover_material": "slates"}])
        self.assertEqual([solid.load(self.file)[0].get(k) for k in ("cover_material", "cover_colour")], ["slates", None])  # another material has its own colour
        with open(solid.path(self.file), encoding="utf-8") as f:
            self.assertNotIn("slates", f.read())  # an older version opens the plan
        self.assertIn("post", self.tool("make_material", name="slates", colour="#303030")["made_of_it"])
        self.assertIn("made of it", str(self.tool("make_material", name="slates", remove=True)))
        self.tool("raise", things=[{"thing": "post", "cover": "slate"}])
        self.assertNotIn("cover_material", solid.load(self.file)[0])
        site = sitefile.load(self.file)
        clicks = [("low", "south", 7, 11, 2.5), ("low", "south", 13, 11, 2.5), ("high", "south", 10, 9, 4)]
        def made(e, **more):  # {kind of face: the names of what it is drawn with}
            S = told(clicks, "gable", thing(BOX, look="wood", **e), **more)
            S.site["materials"] = site["materials"]
            F = model._coloured(shapes.dressed(S, S.things[0]), "wood", S.site["elements"][0].get("colour"), materials.told(S.site, S.site["elements"][0].get("material")))
            return {(k == "wall", (materials.read(l) or {"name": l})["name"]) for k, _, l in F}
        self.assertEqual(made({"material": "boards"}, cover_material="slates"), {(True, "boards"), (False, "slates")})  # both near wood: the walls do not paint the roof
        self.assertEqual(made({"colour": "#802020"}, cover_material="slates"), {(True, "wood #802020"), (False, "slates")})
        self.assertEqual(made({"roof": {"form": "gable", "cover": "slate"}}, cover_material="gone"), {(True, "wood"), (False, "gravel_dark")})  # taken off meanwhile: what covers it

    def test_the_colour_of_a_roof_is_told_and_taken_off(self):
        self.plan()
        self.tool("raise", things=[{"thing": "post", "height_m": 1.2, "cover_colour": "#5a5048"}])
        self.tool("raise", things=[{"thing": "post", "frames_colour": "#202020"}])  # told alone: the rest stays
        self.assertEqual([solid.load(self.file)[0][k] for k in ("cover_colour", "frames_colour")], ["#5a5048", "#202020"])
        self.assertIn("one", self.tool("raise", things=[{"thing": "post", "cover_colour": "brown"}])[1])
        self.tool("raise", things=[{"thing": "post", "cover_colour": "none"}])
        self.assertEqual({"cover_colour", "frames_colour"} & set(solid.load(self.file)[0]), {"frames_colour"})
        self.tool("raise", things=[{"thing": "post", "flat": True, "deep_m": .4}])
        self.tool("raise", things=[{"thing": "post", "bed_look": "earth", "bed_colour": "#2f2a22"}])  # what lies flat still does when its look alone is told
        self.assertEqual({k: solid.load(self.file)[0].get(k) for k in ("flat", "deep_m", "bed_colour")}, {"flat": True, "deep_m": .4, "bed_colour": "#2f2a22"})

    def test_a_ground_is_told_a_level_and_lies_as_the_ground_again(self):
        self.plan()
        self.tool("draw", things=[{"name": "deck", "does": "ground", "look": "wood", "points": [{"plan": p} for p in ([0, 0], [20, 0], [20, 20], [0, 20])]}])
        r = self.tool("raise", things=[{"thing": "deck", "height_m": .09}])
        self.assertIn("its top is 0.09 to", str(r))
        self.assertIn("post", str(r))
        self.assertEqual(self.tool("status", about=["post"])["about"][0]["on_the_slab"], "deck")
        self.assertIn("is a ground", str(self.tool("raise", things=[{"thing": "deck", "form": "gable", "height_m": 1}])))
        for bad in ([[0, 0, .1], [10, 0, .1], [20, 0, 0]], [[0, 0, .1], [10, 0, .1], [90, 90, 0]]):
            self.assertIn("nothing was kept", str(self.tool("raise", things=[{"thing": "deck", "heights_at": bad}])))
        self.assertIn("0.00 to 0.10 m above the ground", str(self.tool("raise", things=[{"thing": "deck", "heights_at": [[0, 0, .1], [20, 0, 0], [20, 20, 0], [0, 20, .1]]}])))
        self.assertTrue(self.pictures)  # its edge, over a photo
        self.assertIn("is of a ground", str(self.tool("raise", things=[{"thing": "post", "heights_at": [[0, 0, .1], [20, 0, 0], [20, 20, 0]]}])))
        self.tool("draw", things=[{"name": "tub", "does": "closed", "look": "wood", "tall_m": .5, "points": [{"plan": p} for p in ([19.5, 1], [20.2, 1], [20.2, 2], [19.5, 2])]}])
        about = lambda: self.tool("status", about=["deck"])["about"][0]["slab"]
        self.assertEqual(about()["only_partly_on_it"], ["tub"])
        self.assertIn("does not stand over", str(self.tool("raise", things=[{"thing": "deck", "carries": ["deck"]}])))
        self.assertIn("is of a ground", str(self.tool("raise", things=[{"thing": "post", "carries": ["tub"]}])))
        self.tool("raise", things=[{"thing": "deck", "carries": ["tub"]}])
        self.tool("raise", things=[{"thing": "deck", "height_m": .2}])  # still so with another height
        self.assertIn("tub", about()["on_it"])
        self.assertNotIn("only_partly_on_it", about())
        self.tool("raise", things=[{"thing": "deck", "carries": [], "edge_colour": "#4a4a48"}])
        self.assertEqual([o["edge_colour"] for o in solid.load(self.file) if "carries" in o], ["#4a4a48"])
        self.assertEqual(about()["only_partly_on_it"], ["tub"])
        had = solid.load(self.file)
        solid.save(self.file, [{**o, "reads": [{"what": "top", "photo": "gone", "image": [1, 1]}]} if o["id"] != "p" and "carries" in o else o for o in had])
        self.assertIn("deck: lies as the ground does, its level is lost", str(self.tool("heights")["levels_of_grounds"]))
        solid.save(self.file, had)
        self.tool("raise", things=[{"thing": "deck", "flat": True}])
        self.assertNotIn("slab", self.tool("status", about=["deck"])["about"][0])
        self.tool("draw", things=[{"name": "pool", "does": "ground", "look": "water", "points": [{"plan": p} for p in ([1, 1], [2, 1], [2, 2])]}])
        self.assertIn("no level of its own", str(self.tool("raise", things=[{"thing": "pool", "height_m": 1}])))
        self.tool("raise", things=[{"thing": "pool", "flat": True, "deep_m": .3}])
        self.tool("raise", things=[{"thing": "pool", "bed_look": "gravel"}])
        self.assertEqual([(o["flat"], o["deep_m"], o["bed_look"]) for o in solid.load(self.file) if "deep_m" in o], [(True, .3, "gravel")])

    def test_the_marks_that_make_the_ground_under_a_thing_are_told(self):
        m, _ = self.plan()
        r = self.tool("status", about=["post"])["about"][0]["ground_there"]
        first = r["from"][0]
        self.assertEqual((first["mark"], first["away_m"], first["counts_percent"]), (m["name"], 0, 100))
        self.assertAlmostEqual(first["height_m"], r["height_m"], delta=.01)
        self.assertGreater(first["margin_m"], 0)
        self.assertTrue(all(o["counts_percent"] >= 5 for o in r["from"]))

    def test_a_cloudy_pane_keeps_most_of_its_colour(self):
        F = things.built({"parts": [{"box": [1, 1, 1], "look": "frosted"}, {"box": [1, 1, 1], "at": [2, 0, 0], "look": "glass"}]})
        thin = {q["look"]: q["thin"] for q in model.painting([(k, f, l) for k, l, f in F])}
        self.assertLess(thin["glass"], .5)
        self.assertLess(.5, thin["frosted"])
        self.assertLess(thin["frosted"], 1)

    def test_a_bar_of_glass_crosses_no_opening_and_stands_where_it_was_told(self):
        def upright(openings=(), **more):  # along the south wall: where they stand, and from what height to what height
            S = told([("low", "south", 7, 11, 2.5), ("low", "south", 13, 11, 2.5)], e=thing(BOX), glass=True, **more)
            S.things[0]["openings"] = [{"what": w, "photo": "south", "image": [seen("south", x0, 11, z0), seen("south", x1, 11, z1)]} for w, x0, x1, z0, z1 in openings]
            G = shapes._dressed(S, S.things[0])  # without the frames of the openings
            out = {}
            for _, f, k in G:
                z = [p[2] for p in f]
                if k == "frame" and all(abs(p[1] - 11) < .1 for p in f) and max(z) - min(z) > .2 and max(p[0] for p in f) - min(p[0] for p in f) < .1:
                    out.setdefault(round(sum(p[0] for p in f) / 4), set()).add((round(min(z), 1), round(max(z), 1)))
            return {x: sorted(z) for x, z in out.items()}
        whole = [(0, 2.5)]
        self.assertEqual(upright(), dict.fromkeys(range(7, 14), whole))
        self.assertEqual(upright([("door", 9.5, 10.5, 0, 2)]), {**dict.fromkeys(range(7, 14), whole), 10: [(2, 2.5)]})
        self.assertEqual(upright([("window", 9.5, 10.5, 1, 2)]), {**dict.fromkeys(range(7, 14), whole), 10: [(0, 1), (2, 2.5)]})
        self.assertEqual(upright(bars=[[9, 11.1], [7, 9]]), dict.fromkeys((7, 9, 13), whole))  # the other one is of the west wall
        self.assertEqual(upright(bars=[]), upright())
        self.assertTrue(solid.errors([{"id": "t", "bars": [[1]]}]))

    def test_no_post_is_drawn_that_was_not_seen(self):
        clicks, roof = [("top", "south", 10, 11, 2), ("under", "south", 10, 11, 1.8)], thing([[9, 9], [11, 9], [11, 11], [9, 11]], "covered", "wood")
        kinds = lambda S: {k for k, _ in S.faces(S.things[0])}
        self.assertNotIn("post", kinds(told(clicks, e=roof)))
        self.assertIn("post", kinds(told(clicks, e=roof, posts=True)))

    def test_what_is_carried_is_open_below_and_as_thick_everywhere(self):
        S = told([("low", "south", 10, 11, 2), ("high", "north", 10, 9, 3), ("under", "south", 10, 11, 1.8)], form="lean", e=thing([[9, 9], [11, 9], [11, 11], [9, 11]], "movable", "paving"))
        self.assertEqual({round(max(z) - min(z), 1) for x, y in S.things[0]["points"] if (z := [p[2] for _, f in S.faces(S.things[0]) for p in f if math.dist(p[:2], (x, y)) < .01])}, {.2})

    def test_only_a_roof_on_posts_cuts_what_stands_under_it(self):
        post = {"id": "post", "does": "closed", "form": "flat", "points": [[9.9, 9.9], [10.1, 9.9], [10.1, 10.1], [9.9, 10.1]], "low_m": 2}
        for does, top in (("covered", 1.8), ("movable", 2), ("closed", 2)):  # a table top or a shelf is not carried by what stands near it
            S = told([("top", "south", 10, 11, 2), ("under", "south", 10, 11, 1.8)], e=thing([[9, 9], [11, 9], [11, 11], [9, 11]], does, "wood"))
            self.assertAlmostEqual(S._carried(post), top, 1, does)

    def test_the_page_gets_the_model_and_sees_that_heights_changed(self):
        self.plan()
        before = json.loads(self.call("GET", "/api/live")[1])["version"]
        solid.save(self.file, [{"id": "p", "form": "flat", "reads": [{"what": "top", "metres": 1.2}]}])
        self.assertNotEqual(json.loads(self.call("GET", "/api/live")[1])["version"], before)
        code, body = self.call("GET", "/api/solid.glb")[:2]
        self.assertEqual((code, body[:4]), (200, b"glTF" if isinstance(body, bytes) else "glTF"))

    def test_two_who_ask_for_the_3d_together_have_it_worked_out_once(self):
        self.plan()
        real = solid.scene
        with unittest.mock.patch.object(solid, "scene", side_effect=lambda *a, **k: (time.sleep(.3), real(*a, **k))[1]) as made:
            L = [threading.Thread(target=self.call, args=("GET", "/api/solid.glb")) for _ in range(2)]
            for t in L:
                t.start()
            for t in L:
                t.join()
        self.assertEqual(made.call_count, 1)


if __name__ == "__main__":
    unittest.main()
