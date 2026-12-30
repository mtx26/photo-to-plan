import concurrent.futures
import json
import os
import socket
import subprocess
import tempfile
import unittest
import unittest.mock
import urllib.error
import urllib.request
from pathlib import Path

from photo_to_plan import ai, photos
from photo_to_plan import site as sitefile
from tests import test_ai, test_trial
from tests.test_editor import Beside

PROGRAM = os.environ.get("PLAN_SERVER")


@unittest.skipUnless(PROGRAM and ai.Image, "the server that holds the plan, and Pillow")
class ImportTest(unittest.TestCase):
    """What the versions before kept is taken in by the server: the plan, its steps, its trials and theirs."""
    srv, file, call, tool, scene, box = None, test_ai.AiTest.file, test_ai.AiTest.call, test_ai.AiTest.tool, test_ai.AiTest.scene, test_trial.TrialTest.box

    def setUp(self):
        with unittest.mock.patch.dict(os.environ):
            del os.environ["PLAN_SERVER"]  # the plan is made with the program as it was
            test_ai.AiTest.setUp(self)
        there = tempfile.TemporaryDirectory()
        self.addCleanup(there.cleanup)
        self.there = Path(there.name)

    def do(self, *words):
        r = subprocess.run([PROGRAM, *map(str, words)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def start(self, *more):
        self.srv = Beside(PROGRAM, str(self.there), *more)
        self.addCleanup(self.srv.stop)

    def has(self, site):
        """All that is kept of the work, as the program as it was reads it."""
        kept = ai._parts(tuple(ai.kept_now(unittest.mock.Mock(path_of_site=str(site)))))
        return {k: v for k, v in kept.items() if k != ("plan", "")}, {n: Path(photos.folder(str(site)), n).read_bytes() for n in sorted(os.listdir(photos.folder(str(site)))) if Path(photos.folder(str(site)), n).is_file() and "." not in n}

    def test_the_plan_its_steps_and_its_trials_are_taken_in(self):
        self.scene()
        self.box("chief", "bench", 2)
        self.box("chief", "table", 6)
        self.tool("trial", who="paint", start=True)
        self.box("paint", "red bench", 9)
        self.box("paint", "table", 6, tall_m=2)
        self.tool("trial", who="paint", report="a red bench")
        self.box("chief", "stool", 12)
        self.tool("erase", who="chief", name="stool")
        old = Path(self.file)
        steps = lambda: [(s["step"], s.get("who"), s["before"]) for s in self.tool("erase", who="chief", steps=True)["steps"]]
        before, trial = steps(), old.with_name("site.photos") / "trials/1/site.json"
        self.do("import", old, self.there / "plan")
        self.do("export", self.there / "plan", self.there / "plan-back/site.json")
        self.do("export", self.there / "plan", self.there / "trial-back/site.json", "--trial=paint")
        self.assertEqual(self.has(self.there / "plan-back/site.json"), self.has(old))
        self.assertEqual(sitefile.load(str(self.there / "plan-back/site.json")), sitefile.load(str(old)))
        self.assertEqual(self.has(self.there / "trial-back/site.json"), self.has(trial))
        self.start()
        self.assertLessEqual(set(before), set(steps()))  # the same numbers: an AI may have kept one; those that follow one another are not grouped here
        last = next(s[0] for s in before if s[2].startswith("erase"))
        self.tool("erase", who="chief", back_to=last)
        names = lambda at="": sorted(e["name"] for e in json.loads(self.call("GET", "/api/site" + at)[1])["site"]["elements"])
        self.assertEqual(names(), ["bench", "stool", "table"])
        self.assertEqual(self.tool("trial", who="chief")["trials"][0]["report"], "a red bench")
        theirs = self.tool("erase", who="paint", steps=True)["steps"]
        self.assertEqual([s["before"].split()[0] for s in theirs][:2], ["draw", "draw"])
        self.tool("erase", who="paint", back_to=theirs[1]["step"])  # what a trial did can be taken back too
        self.assertEqual("red bench" in names("?trial=1"), False)

    def test_what_the_plan_and_a_trial_both_changed_is_told_after_the_import(self):
        self.scene()
        self.box("chief", "bench", 2, tall_m=1)
        self.tool("trial", who="paint", start=True)
        self.box("paint", "bench", 2, tall_m=2)
        self.box("chief", "bench", 2, tall_m=3)
        self.do("import", self.file, self.there / "plan")
        self.start()
        self.tool("zones", who="chief", set=[{"who": "paint", "zone": [[0, 0], [10, 0], [10, 10], [0, 10]]}])
        r = self.tool("trial", who="paint", back=True)
        self.assertNotIsInstance(r, tuple, r)
        self.assertEqual((r["now_in_the_plan"], r["plan_stands"]), ([], ["bench"]))

    def test_two_that_draw_at_the_same_time_lose_nothing(self):
        self.start()
        self.scene()
        self.box("one", "bench", 2)
        self.tool("zones", who="one", set=[{"who": "two", "zone": [[5, 0], [10, 0], [10, 10], [5, 10]]}])
        square = lambda x, n: [{"plan": p} for p in ([x, n + 1], [x + .5, n + 1], [x + .5, n + 1.5], [x, n + 1.5])]
        ways = {"one": lambda n: {"points": square(3, n)}, "two": lambda n: {"points": square(6, n), "round": "circle"}}  # by the server, by the Python code
        drawn = lambda who, n: self.tool("draw", who=who, things=[{"name": f"{who} {n}", "does": "go_around", **ways[who](n)}])
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            for n in range(6):
                for r in [pool.submit(drawn, who, n) for who in ways]:
                    self.assertNotIsInstance(r.result(), tuple, r.result())
        there = {e["name"]: e["id"] for e in json.loads(self.call("GET", "/api/site")[1])["site"]["elements"]}
        self.assertLessEqual({f"{w} {n}" for w in ways for n in range(6)}, set(there))
        self.assertEqual([there[f"{w} 0"].startswith("b-") for w in ways], [False, True])  # one by each

    def test_the_address_of_the_tools_shows_nothing_when_the_page_has_its_own(self):
        with socket.create_server(("127.0.0.1", 0)) as free:
            port = free.getsockname()[1]
        self.start(f"--look=127.0.0.1:{port}")
        code = lambda p, path: urllib.request.urlopen(f"http://127.0.0.1:{p}{path}").status
        self.assertEqual([code(port, "/"), code(port, "/plan.json"), code(self.srv.tools, "/health")], [200, 200, 200])
        for path in ("/", "/plan.json", "/api/site", "/seen/photo-1", "/light", "/events"):
            with self.assertRaises(urllib.error.HTTPError) as e:
                code(self.srv.tools, path)
            self.assertEqual(e.exception.code, 404)
        self.assertIn("zones", self.tool("zones"))

    def test_a_step_that_cannot_be_read_does_not_hold_the_rest(self):
        self.scene()
        self.box("chief", "bench", 2)
        self.box("chief", "table", 6)
        old = Path(self.file)
        all_steps = sorted((old.with_name("site.photos") / "steps").iterdir())
        (all_steps[-1] / "site.json").unlink()
        (all_steps[-1] / "site.json").write_text("{", encoding="utf-8")
        r = self.do("import", old, self.there / "plan")
        self.assertIn(f"step {int(all_steps[-1].name)} cannot be read", r.stderr)
        self.do("export", self.there / "plan", self.there / "plan-back/site.json")
        self.assertEqual(self.has(self.there / "plan-back/site.json"), self.has(old))


if __name__ == "__main__":
    unittest.main()
