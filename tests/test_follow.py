import gzip
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

from photo_to_plan import film, net, photos
from photo_to_plan import site as sitefile
from photo_to_plan.editor import server
from photo_to_plan.follow import Follower, _clicks, facts, page
from photo_to_plan.follow import server as follow

SITE = sitefile.load("examples/site.json")
PHOTO = {"id": "p1", "name": "invented", "image": [400, 300], "points": []}
PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360606060000000050001a5f645400000000049454e44ae426082")


def state(marks=(), shots=(PHOTO,), ties=(), site=SITE):
    return {"site": {"site": site}, "photos": {"photos": list(shots)}, "marks": {"marks": list(marks), "ties": list(ties)}}


def told(before, after):
    return {f["does"]: f["what"] for f in facts(before, after)}


class FactsTest(unittest.TestCase):
    def test_nothing_new_is_not_told(self):
        a = {"id": "a", "name": "post", "x": 1, "y": 1, "margin_m": .1, "sure": True}
        self.assertEqual(facts(state([a]), state([{**a, "x": 1.01, "margin_m": .12}])), [])

    def test_a_mark_is_placed_moved_lost_and_forgotten(self):
        a, b, c, d = ({"id": k, "name": "post " + k, "x": 1, "y": 1, "margin_m": .1, "sure": True} for k in "abcd")
        F = told(state([{"id": "a", "name": "post a"}, b, c, d]), state([a, {**b, "x": 4, "y": 5, "sure": False}, {"id": "c", "name": "post c"}]))
        self.assertEqual([m["mark"] for m in F["placed"]], ["a"])
        self.assertEqual([(m["mark"], m["by_m"], m["was"]) for m in F["moved"]], [("b", 5, [1, 1])])
        self.assertEqual(([m["mark"] for m in F["surer"]], [m["mark"] for m in F["less_sure"]]), (["a"], ["b"]))
        self.assertEqual(([m["mark"] for m in F["lost"]], [m["name"] for m in F["forgotten"]]), (["c"], ["post d"]))

    def test_the_clicks_of_a_photo_are_told_with_what_became_of_each(self):
        old = {**PHOTO, "marks": [{"mark": k, "image": [n * 50, 100]} for n, k in enumerate("abc", 1)]}
        new = {**PHOTO, "marks": [{"mark": "a", "image": [53, 104]}, {"mark": "x", "image": [100, 100]}, {"mark": "d", "image": [300, 200]}]}
        F = {f["does"]: f["what"][0]["marks"] for f in _clicks({"p1": old}, {"p1": new}, str.upper)}
        self.assertEqual({k: [m["name"] for m in L] for k, L in F.items()}, {"clicked": ["D"], "corrected": ["A"], "renamed": ["X"], "unclicked": ["C"]})
        self.assertEqual((F["corrected"][0]["px"], F["renamed"][0]["was"]), (5, "B"))

    def test_a_photo_set_right_again_has_no_corrected_click(self):
        F = told(state(shots=[{**PHOTO, "marks": [{"mark": "a", "image": [50, 50]}]}]), state(shots=[{**PHOTO, "was": {"k": 1}, "marks": [{"mark": "a", "image": [60, 50]}]}]))
        self.assertEqual(list(F), ["set_right"])

    def test_what_is_known_and_drawn_is_told_by_name(self):
        marks = [{"id": "a", "name": "A"}, {"id": "b", "name": "B"}]
        first, *rest = SITE["elements"]
        F = told(state(marks, ties=[{"kind": "line", "marks": ["a", "b"]}]), state(marks, ties=[{"kind": "apart", "marks": ["a", "b"], "metres": 3}], site={**SITE, "elements": rest}))
        self.assertEqual((F["known"], F["no_longer_known"]), ([{"kind": "apart", "marks": ["A", "B"], "metres": 3}], [{"kind": "line", "marks": ["A", "B"]}]))
        self.assertEqual(F["erased"], [{"thing": first["id"], "name": first["name"]}])


class FollowTest(unittest.TestCase):
    """An invented work, in an editor of its own, followed."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.site, self.out = os.path.join(folder.name, "site.json"), os.path.join(folder.name, "kept")
        sitefile.save(self.site, SITE)
        photos.save(self.site, [PHOTO])
        with open(os.path.join(photos.folder(self.site), "p1"), "wb") as f:
            f.write(PNG)
        self.editor = self.serve(server(self.site, 0))
        self.follower = Follower(self.out, self.editor)

    def serve(self, srv):
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return f"http://127.0.0.1:{srv.server_port}"

    def ask(self, path, base=None, method="GET", body=None):
        try:
            with urllib.request.urlopen(urllib.request.Request((base or self.editor) + path, body and json.dumps(body).encode(), {"Content-Type": "application/json"}, method=method)) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            return e.code

    def tool(self, name, **b):
        return json.loads(self.ask("/mcp", method="POST", body={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": b}}))

    def work(self):
        self.follower.step()
        self.ask("/api/shot.svg?photo=p1")
        self.follower.step()
        net.save(self.site, {"marks": [{"id": "m1", "name": "post", "x": 3, "y": 4, "margin_m": .2}], "ties": []})
        self.follower.step()

    def types(self, f=None):
        return [e["type"] for e in (f or self.follower).told(-1)["events"]]

    def test_the_work_is_told_in_its_order_and_once(self):
        self.work()
        self.follower.step()
        self.assertEqual(self.types(), ["start", "look", "change"])
        self.assertEqual([e["type"] for e in self.follower.told(1)["events"]], ["change"])
        self.assertEqual(self.types(Follower(self.out, self.editor)), ["start", "look", "change"])

    def test_a_tool_is_told_with_what_it_is_about_and_why_it_was_refused(self):
        self.follower.step()
        self.assertTrue(self.tool("look", photo="nowhere")["result"]["isError"])
        self.tool("status")
        self.follower.step()
        self.follower.step()
        refused, status = [e for e in self.follower.told(-1)["events"] if e["type"] == "act"]
        self.assertEqual((refused["tool"], refused["about"], bool(refused["error"])), ("look", ["nowhere"], True))
        self.assertEqual((status["tool"], "error" in status, self.follower.doing), ("status", False, None))

    def test_the_pictures_the_ai_got_are_told_once_and_kept(self):
        self.follower.step()
        self.tool("status")
        self.follower.step()
        self.follower.step()
        given = [e for e in self.follower.told(-1)["events"] if e["type"] == "given"]
        if not given:
            self.skipTest("pictures need Pillow")
        self.assertEqual([(e["tool"], len(e["size"])) for e in given], [("status", 2)])
        again = Follower(self.out, self.editor)
        again.step()
        self.assertEqual(self.types(again).count("given"), 1)
        self.assertEqual(self.ask("/api/image/" + given[0]["image"], self.serve(follow(self.out, None, 0))), self.ask(json.loads(self.ask("/api/live?after=0&given=0"))["given"][0]["href"]))

    def test_an_editor_that_tells_no_tool_and_one_that_stops(self):
        old = film.Recorder.step
        self.addCleanup(setattr, film.Recorder, "step", old)
        self.follower.step()
        film.Recorder.step = lambda f: {"busy": True}
        self.follower.step()
        self.follower.busy -= 10
        film.Recorder.step = lambda f: {"busy": False}
        self.follower.step()
        self.assertEqual([e.get("took_s") for e in self.follower.told(-1)["events"]], [None, 10])

        def stopped(f):
            raise OSError
        film.Recorder.step = stopped
        with self.assertRaises(OSError):
            self.follower.step()
        self.assertAlmostEqual(self.follower.told(0)["away_since"], time.time(), delta=5)

    def test_the_page_shows_each_moment_and_changes_nothing(self):
        self.work()
        base = self.serve(follow(self.out, None, 0))
        self.assertIn(b"function planSvg", self.ask("/?lang=fr", base))
        E = json.loads(self.ask("/api/follow?after=-1", base))
        self.assertEqual((E["live"], len(E["events"])), (False, 3))
        self.assertEqual(self.ask("/api/image/" + E["events"][1]["image"], base), PNG)
        self.assertEqual([len(json.loads(self.ask(f"/api/then/{n}", base))["marks"]) for n in (1, 2)], [0, 1])
        self.assertEqual([self.ask(p, base) for p in ("/api/then/99", "/api/image/../../site", "/api/photo/p1")], [404] * 3)
        self.assertEqual([self.ask(p, base, m, {}) for p, m in (("/api/site", "PUT"), ("/api/adjust", "POST"), ("/mcp", "POST"), ("/api/photo/p1", "DELETE"))], [403] * 4)

    def test_the_image_of_a_camera_is_given_only_when_asked(self):
        self.work()
        for href, name in (("/api/frigate/yard.jpg", "0" * 16), ("/api/photo/p1", "1" * 16)):
            with open(os.path.join(self.out, "images", name), "wb") as f:
                f.write(PNG)
            self.follower.note(type="image", href=href, file=name)
        self.follower.note(type="look", look={"n": 10**10, "id": "yard", "href": "/api/frigate/yard.jpg", "box": [0, 0, 1]})
        self.assertIsNone(self.follower.told(-1)["events"][-1]["image"])
        base = self.serve(follow(self.out, None, 0))
        self.assertEqual([self.ask("/api/image/" + n * 16, base) for n in "01"], [404, PNG])
        base = self.serve(follow(self.out, None, 0, cameras=True))
        self.assertEqual(self.ask("/api/image/" + "0" * 16, base), PNG)
        self.assertEqual(json.loads(self.ask("/api/follow?after=-1", base))["events"][-1]["image"], "0" * 16)
        self.assertEqual(self.ask("/api/frigate/yard.jpg", base), 404)

    def test_a_camera_looked_at_again_is_recorded_again(self):
        self.follower.step()
        images, n = [b"first", b"second"], iter((10**10, 10**10 + 1))
        real = self.follower.get
        live = lambda: {**json.loads(real("/api/live?after=0")), "looks": [{"n": next(n), "id": "yard", "href": "/api/frigate/yard.jpg", "box": [0, 0, 1]}]}
        self.follower.get = lambda path: json.dumps(live()).encode() if path.startswith("/api/live") else images.pop(0)
        self.follower.step()
        self.follower.step()
        kept = [p.read_bytes() for p in (self.follower.folder / "images").iterdir()]
        self.assertTrue({b"first", b"second"} <= set(kept))

    def test_a_recording_of_someone_else_writes_nothing_into_the_page(self):
        self.work()
        log = os.path.join(self.out, "actions.jsonl")
        with open(log, encoding="utf-8") as f:
            good = f.read()
        for bad in ({"type": "image", "href": "/api/photo/p1", "file": "../../secret"}, {"type": "look", "look": {"n": 1, "id": "p1", "href": "/api/photo/p1", "box": ["<b>", 0, 1]}}, {"type": "act", "act": {"t": "<b>", "tool": "look"}}, {"type": "given", "given": {"n": 1, "tool": "<b>", "about": [], "size": [1, 1], "href": "/api/given/1"}}):
            with open(log, "w", encoding="utf-8") as f:
                f.write(good + json.dumps({"t": 1, **bad}) + "\n")
            with self.assertRaises(ValueError):
                Follower(self.out, None)
        with open(log, "w", encoding="utf-8") as f:
            f.write(good + json.dumps({"t": 1, "type": "act", "act": {"t": 2, "n": "<b>", "type": "<b>", "state": "<b>", "counts": {"marks": "<b>"}, "facts": [], "tool": "look"}}) + "\n")
        e = Follower(self.out, None).events[-1]
        self.assertEqual((e["n"], sorted(e)), (3, ["n", "state", "t", "tool", "type"]))
        name = next(e["state"] for e in Follower(self.out, None).events)
        wrong = state(site={**SITE, "extent": {"width_m": "<b>", "height_m": 3}})
        with open(os.path.join(self.out, "states", name), "wb") as f:
            f.write(gzip.compress(json.dumps(wrong).encode()))
        with self.assertRaises(ValueError):
            Follower(self.out, None)

    def test_a_recording_must_hold_something(self):
        with self.assertRaises(ValueError):
            follow(self.out, None, 0)

    def test_the_plan_is_drawn_with_the_code_of_the_editor(self):
        self.assertNotIn("/* DRAWING */", page())
        for k in ("corners", "planSvg", "marksSvg"):
            self.assertEqual(len(re.findall(rf"^function {k}\(", page(), re.M)), 1)

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_the_code_of_the_editor_finds_all_it_needs_here(self):
        his = re.search(r"^const snap = .*?(?=^const KIND)", page(), re.M | re.S)[0]
        run = """const FR = false, say = (en, fr) => en, esc = String, document = {}; URL.createObjectURL = () => "blob:1"; URL.revokeObjectURL = () => {};
""" + his + """
site = """ + json.dumps(sitefile.load("examples/site.json")) + """;
console.log(planSvg(.1, false) + marksSvg(.1, false))"""
        r = subprocess.run(["node", "-"], input=run, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr[-600:])
        self.assertIn('href="blob:1"', r.stdout)
