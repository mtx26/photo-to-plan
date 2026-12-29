import json
import os
import re
import types
import unittest
import unittest.mock
from pathlib import Path

from photo_to_plan import ai, editor, photos, trial
from tests import test_ai
from tests.test_editor import copy_of


@unittest.skipUnless(ai.Image, "Pillow")
class TrialTest(unittest.TestCase):
    """An AI tries something in a copy of the plan: the plan does not move."""
    srv, file, setUp, call, tool, scene = None, test_ai.AiTest.file, test_ai.AiTest.setUp, test_ai.AiTest.call, test_ai.AiTest.tool, test_ai.AiTest.scene

    def get(self, path):
        return json.loads(self.call("GET", path)[1])

    def box(self, who, name, x, **more):
        r = self.tool("draw", who=who, things=[{"name": name, "does": "closed", "points": [{"plan": p} for p in ([x, 2], [x + 1, 2], [x + 1, 3], [x, 3])], **more}])
        self.assertNotIsInstance(r, tuple, r)

    def names(self, at=""):
        return sorted(e["name"] for e in self.get("/api/site" + at)["site"]["elements"])

    def test_what_is_tried_stays_in_its_copy(self):
        self.scene()
        self.box("chief", "bench", 2)
        self.tool("trial", who="paint", start=True)
        self.box("paint", "red bench", 5)
        one, two = (next(e for e in ai._site(types.SimpleNamespace(path_of_site=str(p)))["elements"] if e["name"] == "bench") for p in (copy_of(self, 1), self.file)[::-1])
        self.assertIs(one, two)  # what is the same in both is kept once in memory
        self.tool("trial", who="wood", start=True)  # another one: they do not mix
        self.box("wood", "wood bench", 8)
        self.assertEqual((self.names(), self.names("?trial=1"), self.names("?trial=2")), (["bench"], ["bench", "red bench"], ["bench", "wood bench"]))
        self.assertEqual(self.get("/api/live?acted=0")["zones"], {"chief": None})
        live = self.get("/api/live?acted=0&trial=1")
        self.assertEqual((live["trial"]["who"], [a["tool"] for a in live["acts"]], [(o["who"], o["trial"]) for o in live["elsewhere"]]), ("paint", ["draw"], [("chief", None), ("wood", "2")]))
        self.assertEqual([(o["who"], o["trial"]) for o in self.get("/api/live")["elsewhere"]], [("paint", "1"), ("wood", "2")])
        photo = photos.load(self.file)[0]["id"]
        self.assertEqual(self.call("GET", f"/api/photo/{photo}?trial=1")[0], 200)
        self.assertTrue(Path(photos.folder(self.file), photo).samefile(copy_of(self, 1).with_name("site.photos") / photo))  # no room taken
        self.tool("erase", who="paint", back_to=1)
        self.assertEqual((self.names(), self.names("?trial=1")), (["bench"], ["bench"]))

    def test_who_works_in_a_trial_has_not_left(self):
        self.scene()
        self.box("chief", "bench", 2)
        self.tool("zones", who="chief", set=[{"who": "paint", "zone": [[0, 0], [10, 0], [10, 10], [0, 10]]}])
        self.tool("trial", who="paint", start=True)
        for a in self.srv.RequestHandlerClass.acts:
            a["t"] -= 9e4  # long ago in the plan
        with unittest.mock.patch.object(ai, "STARTED", 0):
            self.box("paint", "red bench", 5)
            r = self.tool("zones", who="chief")
            self.assertEqual((r["free"], r["seconds_since_last_call"]["paint"] < 60), ([], True))

    def test_who_works_where_is_told_and_shared_in_the_plan_from_a_trial_too(self):
        self.scene()
        self.box("chief", "bench", 2)
        self.tool("trial", who="chief", start=True)
        self.assertEqual(self.tool("zones", who="chief", set=[{"who": "paint", "objects": True}])["zones"], {"chief": "the whole plan", "paint": "makes objects, draws nothing"})
        self.assertEqual(self.get("/api/live?acted=0")["zones"], {"chief": None, "paint": []})

    def test_a_copy_is_brought_up_to_date(self):
        self.scene()
        self.box("chief", "bench", 2)
        self.box("chief", "table", 11)
        self.tool("trial", who="paint", start=True)
        self.box("paint", "red bench", 5)
        self.box("paint", "table", 14)
        self.box("chief", "table", 17)
        self.box("chief", "tree", 20)
        self.tool("erase", who="chief", name="bench")
        P = photos.load(self.file)
        gone, clicks = P[0], len(P[1]["marks"])
        self.tool("erase", who="chief", name=gone["name"])
        r = self.tool("trial", who="paint", update=True)
        self.assertEqual((r["plan_stands"], r["still_changed"]), (["table"], ["red bench"]))
        self.assertEqual(self.names("?trial=1"), ["red bench", "table", "tree"])
        copy = copy_of(self, 1)
        self.assertEqual((len(photos.load(copy)), len(photos.load(copy)[0]["marks"])), (len(P) - 1, clicks))
        self.assertFalse(Path(photos.folder(copy), gone["id"]).exists())
        self.assertEqual(self.tool("trial", who="paint", update=True)["still_changed"], ["red bench"])  # nothing new: nothing moves

    def test_what_was_tried_goes_back_into_the_plan_when_asked(self):
        self.scene()
        for name, x in (("bench", 2), ("table", 4), ("tree", 12)):
            self.box("chief", name, x)
        self.tool("make_model", who="chief", name="stool", parts=[{"box": [1, 1, 1]}])
        self.tool("zones", who="chief", set=[{"who": "paint", "zone": [[0, 0], [10, 0], [10, 10], [0, 10]]}, {"who": "maker", "objects": True}])
        self.assertIn("no trial", self.tool("trial", who="paint", back=True)[1])
        self.tool("trial", who="paint", start=True)
        doing = self.srv.RequestHandlerClass.trials["1"]["state"]["doing"]
        for tool, refused in (("draw", True), ("beside", False)):  # only what writes in the copy is waited for
            doing.append({"tool": tool, "who": "paint"})
            self.assertEqual("still at work" in str(self.tool("trial", who="paint", update=True)), refused, tool)
            doing.pop()
        self.tool("make_model", who="paint", name="seat", parts=[{"box": [1, 1, .4]}])
        self.box("paint", "red seat", 7, thing="seat", tall_m=.4)
        self.box("paint", "table", 5)
        self.box("paint", "tree", 14)  # out of its zone
        self.tool("erase", who="paint", name="bench")
        self.box("chief", "table", 4.5)
        ahead = self.tool("trial", who="paint")
        self.assertEqual(self.names(), ["bench", "table", "tree"])  # told only
        r = self.tool("trial", who="paint", back=True)
        self.assertEqual(ahead["back_would_leave"], r["stays_in_the_trial"])
        self.assertNotIsInstance(r, tuple, r)
        self.assertEqual((sorted(r["now_in_the_plan"]), list(r["stays_in_the_trial"]), r["plan_stands"]), (["bench", "model seat", "red seat"], ["tree"], ["table"]))
        self.assertRegex(r["stays_in_the_trial"]["tree"], r"outside the zone of paint: .* by \d.*chief can do it")
        self.assertEqual(self.names(), ["red seat", "table", "tree"])
        at = lambda name: next(e for e in self.get("/api/site")["site"]["elements"] if e["name"] == name)["shape"]["points"][0][0]
        self.assertEqual((at("table"), at("tree")), (4.5, 12))
        self.assertEqual([o["reads"][0]["metres"] for o in ai.solid_ai.solid.load(self.file)], [.4])
        self.assertEqual(self.tool("trial", who="paint")["trials"][0]["changed"], ["table", "tree"])  # the copy goes on from there, with its own of what both changed
        r2 = self.tool("trial", who="paint", back=True)
        self.assertEqual((r2["now_in_the_plan"], r2["plan_stands"], at("table")), ([], ["table"], 4.5))
        self.tool("trial", who="maker", start=True)  # who makes objects brings its models, and nothing else
        self.tool("make_model", who="maker", name="stool", change=[{"part": 1, "to": {"box": [1, 1, .5]}}])
        self.assertNotIn("back_would_leave", self.tool("trial", who="maker"))
        self.box("maker", "mine", 3)
        self.assertEqual(list(self.tool("trial", who="maker")["back_would_leave"]), ["mine"])
        r2 = self.tool("trial", who="maker", back=True)
        self.assertEqual((r2["now_in_the_plan"], list(r2["stays_in_the_trial"])), (["model stool"], ["mine"]))
        self.assertIn("not in the plan: table, tree", self.tool("trial", who="paint", end="paint")[1])  # told once, before it is lost
        self.assertEqual(self.tool("trial", who="paint", end="paint")["erased_with_it"], ["table", "tree"])
        self.tool("erase", who="paint", back_to=int(r["undo"].split()[-1]))
        self.assertEqual(self.names(), ["bench", "table", "tree"])

    def test_what_stays_in_a_trial_is_not_written_over(self):
        self.scene()
        for name, x in (("bench", 2), ("tree", 12)):
            self.box("chief", name, x)
        self.tool("make_model", who="chief", name="stool", parts=[{"box": [1, 1, 1]}])
        self.tool("zones", who="chief", set=[{"who": "paint", "zone": [[0, 0], [10, 0], [10, 10], [0, 10]]}])
        self.tool("trial", who="paint", start=True)
        self.box("paint", "bench", 3)
        self.box("paint", "tree", 14)  # out of its zone
        self.tool("make_model", who="paint", name="seat", parts=[{"box": [1, 1, .4]}])  # nothing is drawn with it
        self.box("chief", "tree", 13)
        self.assertEqual(self.tool("trial", who="chief")["trials"][0].get("changed"), None)  # that of another: its name, its report
        self.assertEqual(self.tool("trial", who="paint")["trials"][0]["changed"], ["bench", "tree", "model seat"])
        self.assertIn("model seat", self.tool("trial", who="paint", end="paint")[1])  # told also when back was never asked
        alike = copy_of(self, 1).with_name("site.photos") / "alike.json"
        ids = {e["name"]: e["id"] for e in self.get("/api/site?trial=1")["site"]["elements"]}
        there = types.SimpleNamespace(path_of_site=str(alike.parents[1] / "site.json"))
        alike.write_text(json.dumps({ids[n]: {"print": ai.solid_ai._prints(there)[ids[n]], "who": "paint"} for n in ("bench", "tree")}), encoding="utf-8")
        copy_of(self, 1)
        r = self.tool("trial", who="paint", back=True)
        self.assertEqual((sorted(r["now_in_the_plan"]), list(r["stays_in_the_trial"]), r["yours_only_in_your_copy"]), (["bench", "model seat"], ["tree"], ["tree"]))
        copy_of(self, 1)
        self.assertEqual(list(ai.solid_ai._alike(types.SimpleNamespace(path_of_site=self.file))), [ids["bench"]])  # it looks the same there
        at = lambda q="": next(e for e in self.get("/api/site" + q)["site"]["elements"] if e["name"] == "tree")["shape"]["points"][0][0]
        self.assertEqual((at(), at("?trial=1")), (13, 14))
        self.assertEqual(self.tool("trial", who="paint", update=True)["plan_stands"], ["tree"])  # asked for, and told
        self.assertEqual(at("?trial=1"), 13)

    def test_a_material_tried_goes_back_with_what_is_made_of_it(self):
        self.scene()
        for name, x in (("path", 2), ("far path", 12)):
            self.box("chief", name, x)
        self.tool("zones", who="chief", set=[{"who": "paint", "zone": [[0, 0], [10, 0], [10, 10], [0, 10]]}])
        grit = lambda colour, **b: self.tool("make_material", who="paint", name="grit", near="gravel", colour=colour, layers=[{"shape": "round", "size_m": [.03, .02], "every_m": [.03, .03], "colours": ["#d0d4d6"]}], **b)
        self.tool("trial", who="paint", start=True)
        self.assertIn("goes on its parts", str((grit("#444a50"), self.tool("make_model", who="paint", name="step", look="grit", parts=[{"box": [1, 1, 1], "look": "grit"}]))[1]))
        r = grit("#444a50", **({"photo": "south", "centre": [900, 700], "wide": 400} if ai.Image else {}))
        self.assertEqual(r["material"], "grit", r)
        self.box("paint", "path", 2, material="grit")
        self.assertEqual(sorted(self.tool("trial", who="paint", back=True)["now_in_the_plan"]), ["material grit", "path"])
        now = lambda: self.get("/api/site")["site"]
        self.assertEqual((now()["elements"][0]["material"], now()["elements"][0]["look"], now()["materials"]["grit"]["colour"]), ("grit", "gravel", "#444a50"))
        self.tool("trial", who="paint", end="paint")
        self.box("chief", "far path", 12, material="grit")
        self.assertIn("outside the zone", str(grit("#101010")))  # it would change what others drew
        self.assertEqual(now()["materials"]["grit"]["colour"], "#444a50")

    def test_two_first_materials_do_not_undo_each_other(self):
        self.scene()
        make = lambda who, name: self.tool("make_material", who=who, name=name, near="gravel", colour="#444a50", layers=[{"shape": "cloud", "size_m": [1, 1], "colours": ["#d0d4d6"]}])
        self.tool("zones", who="chief", set=[{"who": "paint", "zone": [[10, 0], [20, 0], [20, 10], [10, 10]]}, {"who": "maker", "zone": [[10, 0], [20, 0], [20, 10], [10, 10]]}])
        self.tool("trial", who="paint", start=True)
        make("paint", "sand")
        make("chief", "grit")
        self.box("chief", "yard", 2, material="grit")
        others = lambda who: [(o["name"], o["who"]) for o in self.tool("models", who=who).get("materials_made_elsewhere", {}).get("are", [])]
        self.assertEqual((others("chief"), others("paint")), ([("sand", "paint")], [("grit", "the plan")]))
        for who, stuff, said in (("chief", "sand", "paint made it in its own copy"), ("paint", "grit", "the plan has it")):
            self.assertIn(said, str(self.tool("draw", who=who, things=[{"name": "pit", "does": "closed", "material": stuff, "points": [{"plan": p} for p in ([12, 2], [13, 2], [13, 3])]}])))
        self.tool("trial", who="paint", update=True)
        self.assertEqual(others("paint"), [])
        self.tool("trial", who="paint", back=True)
        now = lambda: self.get("/api/site")["site"]
        self.assertEqual((sorted(now()["materials"]), now()["elements"][0]["material"]), (["grit", "sand"], "grit"))
        with self.subTest("the first of the plan and the first of a trial, without update"):
            self.tool("trial", who="maker", start=True)
            make("chief", "tile")
            make("maker", "pond")
            self.box("maker", "pool", 12, material="pond")
            self.assertIn("pool", self.tool("trial", who="maker", back=True)["now_in_the_plan"])
            self.assertEqual(sorted(now()["materials"]), ["grit", "pond", "sand", "tile"])
        steps = self.tool("erase", who="chief", steps=True)
        first = min(s["step"] for s in steps["steps"] if "make_material" in s["before"] and s.get("who") == "chief")
        self.tool("erase", who="chief", back_to=first)  # only what chief did
        self.assertEqual((sorted(now()["materials"]), [e["name"] for e in now()["elements"]]), (["pond", "sand"], ["pool"]))

    @unittest.skipIf(os.environ.get("PLAN_SERVER"), "it keeps no files of a trial: what a version before left is taken in once, by import")
    def test_a_trial_begun_by_an_older_version_loses_nothing(self):
        self.scene()
        make = lambda who, name, colour: self.tool("make_material", who=who, name=name, near="gravel", colour=colour, layers=[{"shape": "cloud", "size_m": [1, 1], "colours": ["#d0d4d6"]}])
        make("chief", "grit", "#444a50")
        for name in ("rock", "shore", "post"):
            self.tool("make_model", who="chief", name=name, parts=[{"box": [1, 1, 1], "look": "grit"}, {"box": [1, 1, 2], "look": "grit #808080"}])
        self.box("chief", "bench", 2, material="grit")
        self.box("chief", "table", 6, tall_m=1)
        self.tool("trial", who="paint", start=True)
        folder = Path(photos.folder(self.file), "trials", "1")
        for d in (folder, folder / "base"):  # as a version before 0.40.1 wrote them: colours worked out another way, that it did not keep
            for f, change in (("site.json", lambda s: re.sub(r"(gravel #|\"colour\": \"#)(\w\w)", lambda m: f"{m[1]}{int(m[2], 16) + 3:02x}", s)), ("site.photos/materials.json", lambda s: json.dumps({**{k: v for k, v in json.loads(s).items() if k != "left"}, "elements": [{k: v for k, v in e.items() if k != "left"} for e in json.loads(s)["elements"]]}))):
                said = (d / f).read_text(encoding="utf-8")
                self.assertNotEqual(change(said), said)
                (d / f).unlink()  # the plan has the same file
                (d / f).write_text(change(said), encoding="utf-8")
        make("paint", "slab", "#777777")
        self.tool("make_model", who="paint", name="rock", add=[{"box": [1, 1, 3], "look": "slab"}], change=[{"part": 1, "to": {"look": "slab"}}])
        self.tool("make_model", who="paint", name="post", change=[{"part": 1, "to": {"look": "slab"}}])
        self.box("paint", "bench", 2, material="slab")
        self.box("paint", "table", 6, tall_m=2)
        make("chief", "tile", "#aa4a50")
        self.tool("make_model", who="chief", name="post", change=[{"part": 1, "to": {"look": "tile"}}])
        self.box("chief", "table", 6, tall_m=3)
        there = lambda: ai.sitefile.raw(str(folder / "site.json"))
        r, before = self.tool("trial", who="paint", update=True), there()
        self.assertEqual((sorted(r["plan_stands"]), r["still_changed"]), (["model post", "table"], ["bench", "model rock", "material slab"]))
        self.assertEqual([[p["look"] for p in before["things"][n]["parts"]] for n in ("rock", "shore", "post")], [["slab", "grit #808080", "slab"], ["grit", "grit #808080"], ["tile", "grit #808080"]])
        self.assertEqual((before["elements"][0]["material"], sorted(before["materials"])), ("slab", ["grit", "slab", "tile"]))
        self.assertNotIn("plan_stands", self.tool("trial", who="paint", update=True))
        self.assertEqual(there(), before)
        for who, name in (("chief", "shore"), ("paint", "rock")):  # the first smooth part on each side
            self.tool("make_model", who=who, name=name, change=[{"part": 2, "to": {"smooth": True}}])
        self.assertNotIn("plan_stands", self.tool("trial", who="paint", update=True))
        self.assertEqual([there()["things"][n]["parts"][1].get("smooth") for n in ("rock", "shore", "post")], [True, True, None])
        self.tool("zones", who="chief", set=[{"who": "paint", "whole": True}])
        self.tool("make_model", who="chief", name="rock", change=[{"part": 2, "to": {"look": "tile"}}])
        r = self.tool("trial", who="paint", back=True)
        self.assertNotIsInstance(r, tuple, r)
        self.assertEqual((sorted(r["now_in_the_plan"]), r["plan_stands"]), (["bench", "material slab"], ["model rock"]))  # not told as come

    def test_a_photo_set_right_on_the_plan_keeps_its_clicks(self):
        self.scene()
        self.tool("trial", who="paint", start=True)
        copy = copy_of(self, 1)
        P, Q = photos.load(self.file), photos.load(copy)
        for c in (P[0], P[1]):  # clicked again on both sides
            c["marks"] = c["marks"][1:]
        Q[0]["marks"], Q[1]["marks"] = Q[0]["marks"][:-1], Q[1]["marks"][:-1]
        photos.save(self.file, P)
        photos.save(copy, Q)
        Path(photos.folder(self.file), P[0]["id"]).unlink()
        Path(photos.folder(self.file), P[0]["id"]).write_bytes(b"\xff\xd8 another image")  # the first one, in another image: its pixels are no longer those the trial clicked
        copy_of(self, 1)
        self.assertEqual(self.tool("trial", who="paint", update=True)["plan_stands"], [P[0]["name"]])
        copy_of(self, 1)
        now = photos.load(copy)
        self.assertEqual((now[0]["marks"], now[1]["marks"]), (P[0]["marks"], P[1]["marks"][:-1]))
        self.assertTrue(Path(photos.folder(self.file), P[0]["id"]).samefile(Path(photos.folder(copy), P[0]["id"])))

    def test_a_caller_has_one_count_of_calculations_for_the_plan_and_its_copies(self):
        h = editor.remote(editor.server(self.file, 0), "127.0.0.1", 0, ["x" * 20], os.path.dirname(self.file)).RequestHandlerClass
        a, b = object.__new__(h), object.__new__(h)
        b.enter(trial.start(self.file, h.trials, "paint", {}, None))
        self.assertIsNot(a.looks, b.looks)
        self.assertTrue(a.jobs is b.jobs and a.counting is b.counting)

    def test_the_report_goes_to_who_asked_and_ends_it(self):
        self.scene()
        self.box("chief", "bench", 2)
        self.tool("zones", who="chief", set=[{"who": "trees", "zone": [[0, 0], [10, 0], [10, 10], [0, 10]]}])
        self.assertIn("no trial", self.tool("trial", who="paint", report="x")[1])
        self.assertIn("who", self.tool("trial", start=True)[1])
        self.tool("trial", who="paint", start=True)
        self.assertIn("already", self.tool("trial", who="paint", start=True)[1])
        self.box("paint", "red bench", 5)
        self.tool("trial", who="paint", report="red reads better")
        told = self.tool("trial", who="chief")["trials"]
        self.assertEqual([(o["who"], o["report"]) for o in told], [("paint", "red reads better")])
        if not os.environ.get("PLAN_SERVER"):
            again = trial.found(self.file)  # the program started again
            self.assertEqual((list(again), again["1"]["report"]), (["1"], "red reads better"))
        self.assertIn("not yours", self.tool("trial", who="trees", end="paint")[1])
        self.assertIn("not in the plan: red bench", self.tool("trial", who="chief", end="paint")[1])  # told also after the program started again
        self.tool("trial", who="chief", end="paint")
        self.assertEqual((self.call("GET", "/api/live?trial=1")[0], self.names()), (404, ["bench"]))
        self.assertIn("no zone", self.tool("draw", who="paint", things=[{"name": "x", "does": "closed", "points": [{"plan": p} for p in ([5, 2], [6, 2], [6, 3])]}])[1])  # back on the plan, as anyone else


if __name__ == "__main__":
    unittest.main()
