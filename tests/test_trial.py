import json
import os
import unittest
from pathlib import Path

from photo_to_plan import ai, editor, photos, trial
from tests import test_ai


@unittest.skipUnless(ai.Image, "Pillow")
class TrialTest(unittest.TestCase):
    """An AI tries something in a copy of the plan: the plan does not move."""
    setUp, call, tool, scene = test_ai.AiTest.setUp, test_ai.AiTest.call, test_ai.AiTest.tool, test_ai.AiTest.scene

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
        self.tool("trial", who="wood", start=True)  # another one: they do not mix
        self.box("wood", "wood bench", 8)
        self.assertEqual((self.names(), self.names("?trial=1"), self.names("?trial=2")), (["bench"], ["bench", "red bench"], ["bench", "wood bench"]))
        self.assertEqual(self.get("/api/live?acted=0")["zones"], {"chief": None})
        live = self.get("/api/live?acted=0&trial=1")
        self.assertEqual((live["trial"]["who"], [a["tool"] for a in live["acts"]], [(o["who"], o["trial"]) for o in live["elsewhere"]]), ("paint", ["draw"], [("chief", None), ("wood", "2")]))
        self.assertEqual([(o["who"], o["trial"]) for o in self.get("/api/live")["elsewhere"]], [("paint", "1"), ("wood", "2")])
        photo = photos.load(self.file)[0]["id"]
        self.assertEqual(self.call("GET", f"/api/photo/{photo}?trial=1")[0], 200)
        self.assertTrue(Path(photos.folder(self.file), photo).samefile(Path(photos.folder(self.file), "trials", "1", "site.photos", photo)))  # no room taken
        self.tool("erase", who="paint", back_to=1)
        self.assertEqual((self.names(), self.names("?trial=1")), (["bench"], ["bench"]))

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
        copy = Path(photos.folder(self.file), "trials", "1", "site.json")
        self.assertEqual((len(photos.load(copy)), len(photos.load(copy)[0]["marks"])), (len(P) - 1, clicks))
        self.assertFalse(Path(photos.folder(copy), gone["id"]).exists())
        self.assertEqual(self.tool("trial", who="paint", update=True)["still_changed"], ["red bench"])  # nothing new: nothing moves

    def test_a_photo_set_right_on_the_plan_keeps_its_clicks(self):
        self.scene()
        self.tool("trial", who="paint", start=True)
        copy = Path(photos.folder(self.file), "trials", "1", "site.json")
        P, Q = photos.load(self.file), photos.load(copy)
        for c in (P[0], P[1]):  # clicked again on both sides
            c["marks"] = c["marks"][1:]
        Q[0]["marks"], Q[1]["marks"] = Q[0]["marks"][:-1], Q[1]["marks"][:-1]
        photos.save(self.file, P)
        photos.save(copy, Q)
        Path(photos.folder(self.file), P[0]["id"]).unlink()
        Path(photos.folder(self.file), P[0]["id"]).write_bytes(b"\xff\xd8 another image")  # the first one, in another image: its pixels are no longer those the trial clicked
        self.assertEqual(self.tool("trial", who="paint", update=True)["plan_stands"], [P[0]["name"]])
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
        self.assertEqual([(o["who"], o["changed"], o["report"]) for o in told], [("paint", ["red bench"], "red reads better")])
        again = trial.found(self.file)  # the program started again
        self.assertEqual((list(again), again["1"]["report"]), (["1"], "red reads better"))
        self.assertIn("not yours", self.tool("trial", who="trees", end="paint")[1])
        self.tool("trial", who="chief", end="paint")
        self.assertEqual((self.call("GET", "/api/live?trial=1")[0], self.names()), (404, ["bench"]))
        self.assertIn("no zone", self.tool("draw", who="paint", things=[{"name": "x", "does": "closed", "points": [{"plan": p} for p in ([5, 2], [6, 2], [6, 3])]}])[1])  # back on the plan, as anyone else


if __name__ == "__main__":
    unittest.main()
