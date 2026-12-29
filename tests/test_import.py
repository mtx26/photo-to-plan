import json
import os
import subprocess
import tempfile
import unittest
import unittest.mock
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

    def start(self):
        self.srv = Beside(PROGRAM, str(self.there))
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
