import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

from photo_to_plan import net, photos
from photo_to_plan import site as sitefile
from photo_to_plan.editor import server
from photo_to_plan.film import BROWSERS, Browser, CLOSE, LOOK, MOVE, OPEN, Recorder, Recording, few, film, player, READY

SITE = sitefile.load("examples/site.json")
PHOTO = {"id": "p1", "name": "invented", "image": [1, 1], "points": []}
PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360606060000000050001a5f645400000000049454e44ae426082")


class FilmTest(unittest.TestCase):
    """An invented work, in an editor of its own: an image looked at, a mark clicked, a thing drawn."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.site, self.out = os.path.join(folder.name, "site.json"), os.path.join(folder.name, "film")
        sitefile.save(self.site, SITE)
        photos.save(self.site, [PHOTO])
        self.keep("p1", PNG)
        self.recorder = Recorder(self.out, self.serve(server(self.site, 0)))

    def serve(self, srv):
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return f"http://127.0.0.1:{srv.server_port}"

    def keep(self, name, data):
        with open(os.path.join(photos.folder(self.site), name), "wb") as f:
            f.write(data)

    def look(self):
        with urllib.request.urlopen(self.recorder.base + "/api/shot.svg?photo=p1") as r:
            r.read()

    def work(self):
        self.recorder.step()
        self.look()
        self.recorder.step()
        net.save(self.site, {"marks": [{"id": "m1", "name": "post", "x": 3, "y": 4, "margin_m": .2}], "ties": []})
        photos.save(self.site, [{**PHOTO, "marks": [{"mark": "m1", "image": [1, 1]}]}])
        self.recorder.step()
        moved = next(e for e in SITE["elements"] if "x" in e["shape"])
        self.drawn = {**SITE, "elements": [{**e, "shape": {**e["shape"], "x": e["shape"]["x"] + 1}} if e is moved else e for e in SITE["elements"]]}
        sitefile.save(self.site, self.drawn)
        self.recorder.step()

    def ask(self, base, path, at=0, method="GET"):
        try:
            with urllib.request.urlopen(urllib.request.Request(base + path, b"{}" if method != "GET" else None, {"Cookie": f"film_at={at}", "Content-Type": "application/json"}, method=method)) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            return e.code

    def test_what_is_done_is_recorded_once_and_shown_in_its_order_without_the_idle_time(self):
        self.work()
        self.recorder.step()  # nothing new
        r = Recording(self.out)
        self.assertEqual([e["type"] for _, e, _ in r.slots], ["state", "look", "state", "state"])
        self.assertEqual([t for t, _, _ in r.slots], [0, OPEN, OPEN + LOOK, OPEN + LOOK + MOVE])
        self.assertEqual(r.end, OPEN + LOOK + 2 * MOVE + CLOSE)

    def test_a_recording_started_again_does_not_show_the_same_look_twice(self):
        self.work()
        Recorder(self.out, self.recorder.base).step()
        self.assertEqual(sum(e["type"] == "look" for _, e, _ in Recording(self.out).slots), 1)

    def test_a_long_work_fits_in_the_length_asked_and_ends_on_the_finished_plan(self):
        self.recorder.step()
        for n in range(30):
            self.look()
            net.save(self.site, {"marks": [{"id": "m1", "name": "post", "x": n / 10, "y": 4, "margin_m": .2}], "ties": []})
            self.recorder.step()
        for seconds, speed in ((20, 1), (20, 2), (60, 1.5)):
            r = Recording(self.out, seconds, speed)
            self.assertLessEqual(r.end / speed, seconds)
            self.assertGreater(r.end / speed, seconds * .7)
            self.assertEqual({e["type"] for _, e, _ in r.slots}, {"state", "look"})
            last = [e for _, e, _ in r.slots if e["type"] == "state"][-1]
            self.assertEqual(r.state(last["file"])["marks"]["marks"][0]["x"], 2.9)
        self.assertEqual((few([1, 2, 3, 4], 2), few([1, 2], 5), few([1, 2], 0)), ([2, 4], [1, 2], []))

    def test_the_page_is_answered_as_it_was_at_the_time_of_the_film_and_nothing_is_written(self):
        self.work()
        r = Recording(self.out)
        base = self.serve(player(r, 0))
        self.assertIn(b"filmTick", self.ask(base, "/"))
        self.assertEqual(json.loads(self.ask(base, "/api/marks"))["marks"], [])
        self.assertEqual(len(json.loads(self.ask(base, "/api/marks", r.end))["marks"]), 1)
        self.assertEqual(json.loads(self.ask(base, "/api/site", r.end))["site"], self.drawn)
        self.assertEqual(json.loads(self.ask(base, "/api/check", r.end))["errors"], [])  # the page asks what is wrong with the plan it is shown
        self.assertTrue(json.loads(self.ask(base, "/api/check", r.end, "POST"))["errors"])  # what is sent is looked at too, though no file is there
        self.assertEqual(json.loads(self.ask(base, "/api/live?after=0", 0))["looks"], [])
        self.assertEqual([k["id"] for k in json.loads(self.ask(base, "/api/live?after=0", OPEN))["looks"]], ["p1"])
        self.assertEqual(self.ask(base, "/api/photo/p1"), PNG)
        self.assertEqual([self.ask(base, "/api/photo/p2"), self.ask(base, "/api/site", method="PUT"), self.ask(base, "/api/adjust", method="POST"), self.ask(base, "/mcp", method="POST")], [404, 403, 403, 403])

    def test_a_photo_set_right_meanwhile_is_shown_as_it_was_then(self):
        self.recorder.step()
        self.keep("p1", PNG + b"right")
        photos.save(self.site, [{**PHOTO, "was": {"image": [1, 1], "distortion": -.1}}])
        self.recorder.step()
        r = Recording(self.out)
        files = [f for _, f in r.images["/api/photo/p1"]]
        self.assertEqual(len(files), 2)
        r.images["/api/photo/p1"] = [(1, files[0]), (2, files[1])]
        self.assertEqual([r.image("/api/photo/p1", t) for t in (0, 1.5, 3)], [files[0], files[0], files[1]])

    def test_what_is_not_a_recording_is_refused(self):
        with self.assertRaises(ValueError):  # nothing yet
            open(os.path.join(self.out, "actions.jsonl"), "w").close()
            Recording(self.out)
        for e in ({"type": "state", "file": "../../secret"}, {"type": "look", "look": {"n": 2, "id": "p1", "href": "http://elsewhere/", "box": [0, 0, 1]}},
                  {"type": "look", "look": {"n": 2, "id": "p1", "href": "/api/photo/p1", "box": [0, 0, 1], "lines": [{"points": [["<script>", 0]], "agrees": True}]}}):
            os.remove(os.path.join(self.out, "actions.jsonl"))
            self.recorder.note(**e)
            with self.assertRaisesRegex(ValueError, "^not "):
                Recording(self.out)

    @unittest.skipUnless(any(map(shutil.which, BROWSERS)), "needs Chromium or Chrome")
    def test_the_marks_placed_are_counted_and_the_very_sure_ones_told_apart(self):
        net.save(self.site, {"marks": [{"id": "a", "name": "a", "x": 3, "y": 4, "margin_m": .02, "sure": True}, {"id": "b", "name": "b", "x": 5, "y": 4, "margin_m": .3}, {"id": "c", "name": "c"}], "ties": []})
        self.recorder.step()
        self.look()
        self.recorder.step()
        base = self.serve(player(Recording(self.out), 0))
        for language, said in (("en", ("2/3 marks placed", "1 very sure")), ("fr", ("2/3 repères placés", "1 très sûrs"))):
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
                browser = Browser(next(filter(None, map(shutil.which, BROWSERS))), profile, (360, 640), 1)
                try:
                    browser.ask("Emulation.setUserAgentOverride", userAgent="test", acceptLanguage=language)
                    browser.ask("Page.navigate", url=base + "/?step")
                    while not browser.run(READY):
                        time.sleep(.05)
                    for _ in range(20):  # a loaded machine may still be opening the page after the first ones
                        browser.run(f"filmTick({OPEN * 500})")
                        shown = browser.run("document.querySelector('#live').innerText.replace(/\\s+/g, ' ')")
                        if all(words in shown for words in said):
                            break
                finally:
                    browser.close()
            for words in said:
                self.assertIn(words, shown)

    @unittest.skipUnless(shutil.which("ffmpeg") and any(map(shutil.which, BROWSERS)), "needs Chromium or Chrome, and ffmpeg")
    def test_a_film_is_written(self):
        self.work()
        out = self.out + ".mp4"
        r = Recording(self.out, 4, 4)
        self.assertAlmostEqual(film(r, out, (360, 640), 5), r.end / 4, delta=.3)
        subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", out, "-f", "null", "-"], check=True)


if __name__ == "__main__":
    unittest.main()
