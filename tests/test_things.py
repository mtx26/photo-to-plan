import copy
import json
import math
import tempfile
import re
import unittest
from pathlib import Path

from photo_to_plan import materials, model, solid, things
from photo_to_plan import site as sitefile
from photo_to_plan.ai import solid_ai
from photo_to_plan.shapes import dressed, normal
from photo_to_plan.walk import inside

DRAWING = Path(things.__file__).with_name("drawing.js").read_text(encoding="utf-8")
MODELS, ALL = things.FORMER, {**things.THINGS, **things.FORMER}
STOOL = {"parts": [{"lathe": [[.2, .4], [.2, .45]]}, {"bar": [[.1, .1, 0], [.1, .1, .4]], "mirror": "xy"}]}


def standing(name, shape, high=1.3, own=None, **more):
    """The faces of a thing of this outline and height, on the plan."""
    e = {"id": "t", "name": "t", "does": "closed", "look": "wood", "thing": name, "height_m": high, "shape": shape, **more}
    s = things.kept({**sitefile.EMPTY, "extent": {"width_m": 20, "height_m": 20}, "elements": [e], **({"things": own} if own else {})})
    assert not sitefile.errors(s), sitefile.errors(s)
    S = solid.Scene(s, [], [], [])
    return S, dressed(S, S.things[0])


class ThingsTest(unittest.TestCase):
    def test_every_model_is_right_light_and_named_in_both_languages(self):
        for name, m in ALL.items():
            with self.subTest(name):
                self.assertTrue(m["en"] and m["fr"] and m["about"])
                if "parts" in m:
                    self.assertEqual(things.errors(m, sitefile.MADE), [])
                    self.assertEqual(things.count(m), sum(len(f) - 2 for *_, f in things.built(m)))

    def test_every_name_of_the_catalogue_is_seen_in_3d_and_on_the_plan(self):
        for name in ALL:
            with self.subTest(name):
                F = solid_ai.catalogued({**sitefile.EMPTY, "things": MODELS}, name)
                for got, usual in zip(things.size([(k, look, f) for k, f, look in F]), things.usual(ALL[name])):
                    self.assertAlmostEqual(got, usual, delta=.12 * usual + .1)
                self.assertRegex(DRAWING, rf"\b{name}\b") if name not in MODELS else self.assertTrue(things.views({"things": MODELS})[name]["seen"])

    def test_a_model_stays_in_its_outline_and_its_height_and_is_the_same_each_time(self):
        shapes = ({"form": "rectangle", "x": 9, "y": 8, "length_m": 1.6, "width_m": .7, "angle_deg": 30}, {"form": "ellipse", "x": 9, "y": 8, "length_m": 1, "width_m": 1, "angle_deg": 0},
                  {"form": "points", "points": [[8, 8], [9, 8], [9.4, 8.6], [8.2, 9]]})
        for name in MODELS:
            for shape in shapes:
                with self.subTest(name, shape=shape["form"]):
                    S, F = standing(name, shape)
                    P = S.things[0]["points"]
                    c = [sum(p[k] for p in P) / len(P) for k in (0, 1)]
                    Z = [p[2] for _, f, _ in F for p in f]
                    self.assertAlmostEqual(min(Z), 0)
                    self.assertAlmostEqual(max(Z), 1.3)
                    self.assertTrue(all(inside(P, *(c[k] + (p[k] - c[k]) * .999 for k in (0, 1))) for _, f, _ in F for p in f))
                    self.assertEqual(F, standing(name, shape)[1])
                    self.assertLessEqual(sum(len(q["triangles"]) for o in model.parts(S) for q in o.get("painted", [])), things.MOST)

    def test_a_thing_read_as_round_is_drawn_by_its_model_too(self):
        e = {"id": "t", "name": "t", "does": "closed", "look": "stone", "thing": "statue", "shape": {"form": "ellipse", "x": 9, "y": 8, "length_m": .4, "width_m": .3, "angle_deg": 0}}
        F = [dressed(S, S.things[0]) for form in ("flat", "round") for S in [solid.Scene({**sitefile.EMPTY, "extent": {"width_m": 20, "height_m": 20}, "elements": [e], "things": MODELS}, [], [], [{"id": "t", "form": form, "reads": [{"what": "top", "metres": .2}]}])]]
        self.assertEqual(*F)
        self.assertIn("#dcbd8f", {look for *_, look in F[0]})

    def test_what_is_round_is_of_its_own_material_and_nothing_grows_over_a_model(self):
        e = {"id": "t", "name": "t", "does": "go_around", "look": "stone", "shape": {"form": "ellipse", "x": 9, "y": 8, "length_m": 1, "width_m": 1, "angle_deg": 0}}
        scene = lambda form, **more: solid.Scene({**sitefile.EMPTY, "extent": {"width_m": 20, "height_m": 20}, "elements": [{**e, **more}], "things": MODELS}, [], [], [{"id": "t", "form": form, "reads": [{"what": "top", "metres": .5}]}])
        S = scene("round")
        self.assertEqual({look for *_, look in dressed(S, S.things[0])}, {"stone"})
        triangles = lambda S: sum(len(q["triangles"]) for o in model.parts(S) for q in o.get("painted", []))
        S = scene("flat", thing="statue")
        self.assertEqual(triangles(S), things.count(MODELS["statue"]))

    def test_a_trunk_leans_to_its_crown_and_ivy_hides_it(self):
        crown = {"form": "ellipse", "x": 10, "y": 8, "length_m": 4, "width_m": 4, "angle_deg": 0}
        e = {"id": "t", "name": "t", "does": "closed", "look": "leaves", "crown": crown, "shape": {**crown, "x": 9, "length_m": .4, "width_m": .4}}
        kept = [{"id": "t", "part": "crown", "form": "round", "shape": crown, "reads": [{"what": "top", "metres": 7}, {"what": "under", "metres": 3}]}]
        wide = {}
        for thing in ("fruit_tree", "ivy_tree"):
            S = solid.Scene({**sitefile.EMPTY, "extent": {"width_m": 20, "height_m": 20}, "elements": [{**e, "thing": thing}]}, [], [], kept)
            F = [f for _, f, _ in dressed(S, next(t for t in S.things if not t["part"]))]
            foot, head = ([p for f in F for p in f if (p[2] < .01) == low] for low in (True, False))
            self.assertAlmostEqual(sum(p[0] for p in foot) / len(foot), 9, delta=.1)
            self.assertAlmostEqual(sum(p[0] for p in head) / len(head), 10, delta=.1)
            self.assertGreater(min(p[2] for p in head), 3)  # hidden in the leaves
            wide[thing] = max(p[0] for p in foot) - min(p[0] for p in foot)
        self.assertGreater(wide["ivy_tree"], 1.2 * wide["fruit_tree"])

    def test_a_plan_keeps_the_models_it_was_drawn_with(self):
        e = {"id": "t", "name": "t", "does": "closed", "look": "wood", "thing": "bench", "shape": {"form": "ellipse", "x": 9, "y": 8, "length_m": 1, "width_m": 1, "angle_deg": 0}}
        was = {**sitefile.EMPTY, "extent": {"width_m": 20, "height_m": 20}, "elements": [e, {**e, "id": "u", "thing": "statue"}, {**e, "id": "v", "thing": "table"}], "things": {"statue": {"parts": [{"box": [1, 1, 1]}]}}}
        self.assertTrue(sitefile.errors(was))  # the tool has no bench
        with tempfile.TemporaryDirectory() as d:
            Path(d, "site.json").write_text(json.dumps(was), encoding="utf-8")
            s = sitefile.load(f"{d}/site.json")
        self.assertEqual(s["things"], {**was["things"], "bench": things.FORMER["bench"]})  # its own statue stays
        self.assertIs(things.kept(s), s)

    def test_the_outside_of_every_shape_is_outside(self):
        for p in ({"box": [1, 2, 3], "top": [.5, .5]}, {"ball": [1, 1, 1]}, {"lathe": [[.5, 0], [.2, 1]]}, {"bar": [[0, 0, 0], [0, .3, 1], [1, 1, 1]], "r": .1}, {"plate": [[0, 0], [0, 1], [1, 0]]}):
            for more in ({}, {"mirror": "x"}, {"mirror": "xy", "turn": [20, 30, 40], "repeat": {"n": 2, "step": [9, 0, 0], "turn": 20}}):
                with self.subTest(p, more=more):
                    volume = 0
                    for *_, f in things.built({"parts": [{**p, "at": [3, 3, 0], **more}]}):
                        for a, b, c in ((f[0], f[i], f[i + 1]) for i in range(1, len(f) - 1)):
                            volume += sum(a[i] * (b[j] * c[k] - b[k] * c[j]) for i, j, k in ((0, 1, 2), (1, 2, 0), (2, 0, 1)))
                    self.assertGreater(volume, 0)

    def test_a_cloth_is_one_skin_without_lines_whichever_way_it_is_told(self):
        rows = [[[x, y, .2 * (x % 2)] for x in range(4)] for y in range(3)]
        for R in (rows, rows[::-1]):
            m = {"parts": [{"cloth": R, "look": "tarp"}]}
            F = [(kind, f) for kind, _, f in things.built(m)]
            self.assertEqual((things.errors(m, sitefile.MADE), things.count(m), len(F), model.edges(F)), ([], 12, 12, []))
            self.assertEqual(sum(len(rings) for *_, rings in things.view(m)["seen"]), 12)

    def test_the_light_passes_softly_over_a_smooth_part_only(self):
        def drawn(**k):
            part = {"lathe": [[.5, 0], [.5, 1]], "sides": 8, "look": "#808080", **k}
            self.assertFalse(things.errors({"parts": [part]}, sitefile.MADE))
            return model.painting([(k, f, look) for k, look, f in things.built({"parts": [part]})])
        (plain,), (soft,) = drawn(), drawn(smooth=True)
        self.assertEqual({k: v for k, v in soft.items() if k != "soft"}, plain)
        self.assertEqual(drawn(smooth=False), [plain])
        for T, N in zip(soft["triangles"], soft["soft"]):
            for (x, y, z), n in zip(T, N):
                side = len({q[2] for q in T}) == 2  # away from its middle all around, but its two ends stay flat
                want = [2 * x, 2 * y, 0] if side else [0, 0, 1 if z else -1]
                self.assertTrue(all(abs(a - b) < .01 for a, b in zip(n, want)), (n, want))
        for turned in ({"mirror": "x", "at": [2, 0, 0]}, {"turn": [90, 0, 0]}, {"repeat": {"n": 2, "step": [3, 0, 0], "size": .5}}):
            q, = drawn(smooth=True, **turned)
            for T, N in zip(q["triangles"], q["soft"]):
                self.assertTrue(all(sum(a * b for a, b in zip(normal(T), n)) > .9 for n in N))  # its outside stays outside
        self.assertTrue(things.errors({"parts": [{"box": [1, 1, 1], "smooth": "yes"}]}, sitefile.MADE))

    def test_an_older_version_reads_a_plan_with_smooth_parts(self):
        stone = {"near": "stone", "colour": "#808080", "layers": [{"shape": "chip", "size_m": [.03, .02], "every_m": [.04, .04], "colours": ["#cccccc"]}]}
        for more in ({}, {"materials": {"grit": stone}}):
            s = {**sitefile.EMPTY, "things": {"pot": {"parts": [{"box": [1, 1, 1], "look": "grit" if more else "stone"}, {"ball": [1, 1, 1], "smooth": True}]}}, **more}
            flat, kept = materials.apart(s)
            self.assertNotIn("smooth", str(flat))
            self.assertEqual(sitefile.whole(flat, kept), s)

    def test_models_put_back_are_kept_until_what_they_are_made_of_changes(self):
        stone = {"near": "stone", "colour": "#808080", "layers": [{"shape": "chip", "size_m": [.03, .02], "every_m": [.04, .04], "colours": ["#cccccc"]}]}
        s = {**sitefile.EMPTY, "materials": {"grit": stone}, "things": {"pot": {"parts": [{"box": [1, 1, 1], "look": "grit"}, {"ball": [1, 1, 1], "smooth": True}]}, "jar": {"parts": [{"box": [1, 1, 1]}]}}}
        flat, kept = materials.apart(copy.deepcopy(s))
        first = sitefile.whole(flat, kept)
        first["things"]["more"] = {}  # who read it adds a model to its own
        again = sitefile.whole(flat, copy.deepcopy(kept))
        self.assertEqual(again, s)
        self.assertIs(again["things"]["pot"], first["things"]["pot"])
        kept["smooth"] = {}  # in place: what was kept is not what is asked now
        self.assertNotIn("smooth", str(sitefile.whole(flat, kept)["things"]))
        kept["materials"]["grit"]["near"] = "nothing drawn"  # a material that cannot be read
        self.assertEqual(sitefile.whole(flat, kept), flat)
        thin = {**flat, "things": {**flat["things"], "pot": {"parts": flat["things"]["pot"]["parts"][:1]}}}
        self.assertEqual(sitefile.whole(thin, materials.apart(s)[1] | {"smooth": {}})["things"]["pot"]["parts"], [{"box": [1, 1, 1], "look": "grit"}])

    def test_copies_go_where_they_are_told(self):
        m = {"parts": [{"box": [1, 1, 1], "repeat": {"places": [[0, 0, 0], [5, 1, 0, 90, 2], [9, 3, 1, 45]]}}]}
        self.assertEqual((things.errors(m, sitefile.MADE), things.count(m)), ([], 36))
        F = things.built(m)
        for i, (x, y, z, high) in enumerate(((0, 0, 0, 1), (5, 1, 0, 2), (9, 3, 1, 1))):
            P = [p for *_, f in F[6 * i:6 * i + 6] for p in f]
            mid = [(min(p[k] for p in P) + max(p[k] for p in P)) / 2 for k in (0, 1)]
            self.assertTrue(all(math.isclose(a, b, abs_tol=1e-9) for a, b in zip((*mid, min(p[2] for p in P), max(p[2] for p in P)), (x, y, z, z + high))), P)

    def test_the_front_looks_where_it_is_said(self):
        arrow = {"arrow": {"parts": [{"box": [1, 1, .1]}, {"box": [.1, .1, 1], "at": [0, .45, 0], "look": "metal"}]}}
        for shape in ({"form": "rectangle", "x": 9, "y": 8, "length_m": 1, "width_m": 1, "angle_deg": 10}, {"form": "points", "points": [[8.5, 7.5], [8.5, 8.5], [9.5, 8.5], [9.5, 7.5]]}):
            for deg in (0, 90, 180, 270, -90, 460):
                with self.subTest(shape["form"], deg=deg):
                    F = [f for _, f, k in standing("arrow", shape, own=arrow, front_deg=deg)[1] if k == "metal"]
                    x, y = (sum(p[k] for f in F for p in f) / sum(map(len, F)) for k in (0, 1))
                    off = (math.degrees(math.atan2(y - 8, x - 9)) - deg + 180) % 360 - 180
                    self.assertLess(abs(off), 11)

    def test_what_is_wrong_with_a_model_is_said(self):
        for change, said in (({"parts": []}, "1 to 64"), ({"parts": [{"sphere": 1}]}, "holds one of"), ({"parts": [{"box": [1, 1]}]}, r"box is \[length"), ({"parts": [{"box": [1, 1, 1], "r": 2}]}, "does not take r"),
                             ({"parts": [{"box": [1, 1, 1], "look": "<script>"}]}, "look is one of"), ({"parts": [{"ball": [1, 1, 1], "sides": 24, "repeat": {"n": 9}}]}, r"triangles, 600 at most: [0-9]+ to take off.*parts: the 1 with"),
                             ({"parts": [{"box": [1, 1, 1], "repeat": [{"n": 300}, {"n": 300}]}]}, "more than 300"), ({"parts": [{"box": [1, 1, 0]}]}, "no height"), ({"parts": [{"cloth": [[[0, 0, 0], [1, 0, 0]], [[0, 1, 0]]]}]}, "cloth is"), ({"parts": [{"box": [1, 1, 1], "repeat": {"places": [[1, 2]]}}]}, "places goes alone"), ({"parts": [{"bar": [[0, 0, 0], [0, 0, 1]], "r": [1]}]}, "r is a radius"),
                             ({"parts": [{"box": [1, 1, float("nan")]}]}, "box is"), ({"parts": [{"box": [1, 1, 1], "above": False}]}, "from above"), ({"run": "x"}, "a model holds")):
            with self.subTest(said):
                self.assertRegex("; ".join(things.errors({**STOOL, **change}, sitefile.MADE)), said)
        for bad in (None, [], {"parts": None}, {"parts": [None, 3, {"box": None}, {"bar": [], "r": []}, {"lathe": "x"}, {"plate": [[1]]}, {"cloth": [1, [2]]}, {"cloth": None}, {"box": [1, 1, 1], "repeat": {"places": [None]}}]}, {"parts": [{"box": [1, 1, 1], "at": 1, "turn": {}, "repeat": 4, "mirror": [], "sides": []}]}):
            self.assertTrue(things.errors(bad, sitefile.MADE))

    def test_a_model_that_hangs_starts_from_its_underside(self):
        P = {"form": "rectangle", "x": 9, "y": 8, "length_m": .4, "width_m": .4, "angle_deg": 0}
        S, _ = standing("stool", P, 2.4, {"stool": STOOL}, front_deg=0)
        t = S.things[0]
        t["under_m"] = t["ground_m"] + 2
        Z = [p[2] for _, f, _ in dressed(S, t) for p in f]
        self.assertAlmostEqual(min(Z), t["under_m"], delta=.02)
        self.assertAlmostEqual(max(Z), t["low_m"], delta=.02)
        whole = len(dressed(S, t))
        S.things.append({**t, "part": "shelf"})  # an object told piece by piece: this is only its top
        self.assertLess(len(dressed(S, t)), whole)

    def test_a_place_has_models_of_its_own_that_other_programs_are_spared(self):
        S, F = standing("stool", {"form": "rectangle", "x": 9, "y": 8, "length_m": .4, "width_m": .4, "angle_deg": 0}, .45, {"stool": STOOL}, front_deg=0)
        self.assertGreater(len(F), 20)
        self.assertIn("stool", things.views(S.site))
        out = sitefile.export(S.site)
        self.assertNotIn("things", out)
        self.assertFalse({"thing", "front_deg"} & set(out["elements"][0]))
        wrong = copy.deepcopy(S.site)
        wrong["things"]["stool"]["parts"] = [{}]
        self.assertTrue(any("model stool" in m for m in sitefile.errors(wrong)))
        self.assertTrue(sitefile.errors({**S.site, "things": {"<b>": STOOL}}))

    def test_a_trunk_keeps_the_model_it_was_given_under_its_crown(self):
        crown = {"form": "ellipse", "x": 10, "y": 8, "length_m": 4, "width_m": 4, "angle_deg": 0}
        S, F = standing("old", {**crown, "length_m": .4, "width_m": .4}, 3, {"old": {"parts": [{"box": [1, 1, 1], "look": "#a0c020"}]}}, crown=crown, look="leaves")
        self.assertEqual({l for _, _, l in F}, {"#a0c020"})

    def test_a_boulder_has_no_joints_and_a_round_wall_has(self):
        looks = lambda p: {q["look"] for name in ["own"] for S, _ in [standing(name, {"form": "rectangle", "x": 9, "y": 8, "length_m": 1, "width_m": 1, "angle_deg": 0}, 1, {name: {"parts": [p]}})] for o in model.parts(S) for q in o.get("painted", [])}
        self.assertEqual(looks({"ball": [1, 1, 1], "look": "stone"}), {"concrete"})
        self.assertEqual(looks({"lathe": [[.5, 0], [.5, 1]], "sides": 24, "look": "stone"}), {"stone"})

    def test_a_colour_of_its_own_is_painted(self):
        S, _ = standing("pot", {"form": "rectangle", "x": 9, "y": 8, "length_m": .4, "width_m": .4, "angle_deg": 0}, .45, {"pot": {"parts": [{"box": [1, 1, 1], "look": "#a0c020"}]}})
        q, = next(o["painted"] for o in model.parts(S) if "painted" in o)
        self.assertEqual((q["fill"], q["look"]), ("#a0c020", "frame"))
        self.assertTrue(re.fullmatch("#[0-9a-f]{6}", q["edge"]))
        json.dumps(things.views(S.site))

    def test_a_ribbon_has_no_line_around_it_and_a_box_does(self):
        lines = lambda p: model.edges([(k, f) for k, _, f in things.built({"parts": [p]})])
        self.assertEqual(lines({"bar": [[0, 0, 0], [0, .1, .3], [0, .3, .4]], "r": .02, "sides": 2}), [])
        self.assertEqual(len(lines({"box": [1, 1, 1]})), 12)

    def test_a_file_is_read_as_json_reads_it_and_its_models_only_once(self):
        site = {**sitefile.EMPTY, "things": {"stool": STOOL, "pot": {"en": "\u00e9 \n", "parts": [{"box": [1, 1.0, 1]}]}}, "elements": [{"id": "a", "name": "things"}]}
        text = sitefile.text(site)
        a, b = sitefile.parsed(text), sitefile.parsed(text.replace('"name": "things"', '"name": "b"'))
        self.assertEqual(json.dumps(a), json.dumps(json.loads(text)))  # in the same order, and 1.0 is not 1
        self.assertIs(a["things"]["pot"], b["things"]["pot"])
        a["things"]["other"] = STOOL
        self.assertEqual(list(sitefile.parsed(text)["things"]), ["stool", "pot"])
        for other in (json.dumps(site), json.dumps(site, indent=1), json.dumps(site, indent=2), '{"a": [\n "things": {}\n]}'.replace("[", "{").replace("]", "}"), "[]"):
            self.assertEqual(json.dumps(sitefile.parsed(other)), json.dumps(json.loads(other)))

    def test_what_is_wrong_is_told_again_for_a_thing_seen_before(self):
        e = {"id": "a", "name": "a", "does": "closed", "look": "wood", "thing": "stool", "shape": {"form": "ellipse", "x": 1, "y": 1, "length_m": 1, "width_m": 1, "angle_deg": 0}}
        site = {**sitefile.EMPTY, "things": {"stool": STOOL}, "elements": [e]}
        self.assertEqual(sitefile.errors(site), [])
        self.assertIn("elements a: thing can only be one of", sitefile.errors({**site, "things": {}})[0])
        self.assertIn("material is one of those made", sitefile.errors({**site, "elements": [{**e, "material": ""}]})[0])
        self.assertEqual([len(solid.errors([o])) for o in ({"id": "a", "form": "flat"}, {"id": "a", "form": "x"}, {"id": "a", "form": "x"})], [0, 1, 1])


if __name__ == "__main__":
    unittest.main()
