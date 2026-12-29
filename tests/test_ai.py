import base64
import io
import itertools
import json
import math
import os
import pickle
import shutil
import socket
import threading
import time
import unittest
import unittest.mock
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from photo_to_plan import ai, editor, net, photos, share, site, things
from photo_to_plan.camera import Camera, bent
from tests import test_editor, test_lens
from tests.test_net import FROM, POSTS, TRUE, adjusted, ground

try:
    from PIL import Image, ImageChops, ImageDraw, ImageStat
except ImportError:
    Image = None


class AiTest(unittest.TestCase):
    """What an AI does with the tools, on the invented ground of the other tests."""
    srv, file, setUp, call = None, test_editor.EditorTest.file, test_editor.EditorTest.setUp, test_editor.EditorTest.call

    def tool(self, name, /, **args):
        r = json.loads(self.call("POST", "/mcp", {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": name, "arguments": args}})[1])
        self.assertEqual(r["id"], 7)
        r = r["result"]
        words = [c["text"] for c in r["content"] if c["type"] == "text"]
        self.pictures = [Image.open(io.BytesIO(base64.b64decode(c["data"]))) for c in r["content"] if c["type"] == "image"]
        return (False, words[0]) if r.get("isError") else json.loads(words[0])

    def scene(self, but=()):
        P, marks, ties = ground()
        for c in P:
            c["marks"] = [p for p in c["marks"] if (c["id"], p["mark"]) not in but]
        self.call("PUT", "/api/site", {**test_editor.SITE, "extent": {"width_m": 26, "height_m": 26}, "elements": [], "openings": [], "spaces": [], "cameras": []})
        self.call("PUT", "/api/marks", {"marks": marks, "ties": ties})
        self.call("PUT", "/api/photos", P)
        if Image:
            f = io.BytesIO()
            Image.new("RGB", (2000, 1500), (90, 120, 70)).save(f, "JPEG")
            for c in P:
                with open(test_editor.anew(photos.folder(self.file), c["id"]), "wb") as out:
                    out.write(f.getvalue())

    def test_the_tools_describe_themselves(self):
        ask = lambda method, **p: self.call("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": method, "params": p})
        self.assertEqual(json.loads(ask("initialize", protocolVersion="2025-06-18")[1])["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual({t["name"] for t in json.loads(ask("tools/list")[1])["result"]["tools"]}, set(ai.TOOLS) - {"camera_image"})  # no camera is linked here
        self.assertTrue(all(callable(getattr(ai, "_" + k)) for k in ai.TOOLS))
        self.assertIn("error", json.loads(ask("tools/call", name="answer")[1]))
        self.assertEqual(self.call("POST", "/mcp", {"jsonrpc": "2.0", "method": "notifications/initialized"})[0], 202)

    def test_who_does_not_know_the_tools_is_told_what_to_give(self):
        self.scene()
        said = json.loads(self.call("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "initialize"})[1])["result"]["instructions"]
        for name in ("status", "base", "add_photos", "look", "click", "adjust", "next", "draw", "erase"):
            self.assertIn(name, said)
        for name, args, told in (("adjust", {"without": ["south"]}, "no without here; there is anyway, only, tries"), ("click", {"photo": "south"}, "clicks missing"), ("click", {"photo": "south", "clicks": [{"mark": "p1", "xy": [1, 2]}]}, "clicks[0]: no xy here; there is mark, photo, image"),
                                 ("click", {"photo": "south", "clicks": [{"mark": "p1", "image": [1]}]}, "clicks[0].image: 2 expected, not 1"), ("look", {"photo": "south", "wide": "all"}, "wide: number expected"), ("known", {"sizes": [{"kind": "even", "marks": ["p1", "p2", "p3"], "remove": True}]}, "no such size is known"), ("look", {"views": [{"photo": "south"}] * 11}, "views: 10 or fewer expected, not 11"), ("draw", {"things": [{"name": "a", "does": "wall", "points": []}]}, "does: one of enclosed, line"),
                                 ("look", {"photo": "sout"}, "the closest: south"), ("measure", {"a": {"photo": "south"}, "b": {}}, "by image with its photo"), ("click", {"photo": "south", "clicks": [{"mark": "Nobody", "remove": True}]}, "status with list marks"),
                                 ("known", {"marks": 1}, "marks: array expected"), ("look", {"photo": "south", "mark": "p1"}, "compare shows a mark"), ("erase", {}, "back_to"), ("camera", {"camera": "x"}, "give photo")):
            self.assertIn(told, self.tool(name, **args)[1])
        self.assertIn("placed", self.tool("look", photo="south", centre=None) if Image else "placed")  # null is not given
        rest = "".join(Path(ai.__file__).with_name(f"{n}.py").read_text(encoding="utf-8") for n in ("net", "photos", "lens", "editor"))
        for words in ai.ADVICE:
            self.assertIn(words, rest)

    def test_a_mark_is_clicked_by_name_and_a_mistake_is_told(self):
        self.scene()
        self.assertTrue(self.tool("click", photo="south", clicks=[{"mark": "Lamp", "image": [900, 900]}])["clicks"][0]["new"])
        again = self.tool("click", photo="South", clicks=[{"mark": "lamp ", "image": [905, 901]}, {"mark": "p1", "at": "top", "unseen": True}])["clicks"]
        self.assertNotIn("new", again[0])
        c = photos.load(self.file)[0]
        self.assertEqual(again[0]["mark"], "Lamp")
        lamp = next(m["id"] for m in net.load(self.file)["marks"] if m["name"] == "Lamp")
        self.assertEqual([p["image"] for p in c["marks"] if p["mark"] == lamp], [[905, 901]])
        self.assertEqual(c["unseen"], [{"mark": "p1", "at": "top"}])
        self.assertNotIn(("p1", "top"), [(p["mark"], p.get("at")) for p in c["marks"]])
        before = self.call("GET", "/api/photos")[1]
        for wrong in ({"photo": "south", "clicks": [{"mark": "Lamp", "image": [9000, 900]}]}, {"photo": "nowhere", "clicks": []}, {"photo": "south", "clicks": [{"mark": "Nobody", "remove": True}]}, {"photo": "south"}):
            self.assertIs(self.tool("click", **wrong)[0], False)
        self.assertEqual(self.call("GET", "/api/photos")[1], before)
        self.assertIn("Nobody", self.tool("erase", names=["Lamp", "Nobody"])[1])
        self.assertEqual(self.call("GET", "/api/photos")[1], before)  # one is wrong: none is taken off
        self.assertEqual([o["erased"] for o in self.tool("erase", names=["Lamp", lamp, "lamp"])["erased"]], ["Lamp"])
        self.assertNotIn(lamp, [p["mark"] for p in photos.load(self.file)[0]["marks"]])

    def test_adjusted_then_told_what_to_do_next(self):
        self.scene(but={("south", "s6"), ("north", "s1"), ("east", "s1")})
        at = {(c["id"], p["mark"]): p["image"] for c in ground(off=0)[0] for p in c["marks"] if not p.get("at")}
        self.assertEqual(self.tool("adjust")["photos_not_placed"], [])
        r = self.tool("next")
        found = {(c["photo"], c["mark"]): c for c in r["clicks"]}
        self.assertIn(("north", "s1"), found)
        for k, c in found.items():
            if k in at and not c.get("at"):
                self.assertLess(math.dist(c["image"], at[k]), 2 * c["around_px"], k)
        self.assertLess(abs(self.tool("measure", a={"mark": "p1"}, b={"mark": "p4"})["metres"] - 7.5), .1)
        d = self.tool("draw", things=[dict(name="Fence", does="line", points=[{"mark": "p1"}, {"mark": "p4"}])])
        self.assertLess(math.dist(d["things"][0]["points"][0]["plan"], POSTS["p1"]), .15)
        self.tool("draw", things=[dict(name="fence", does="line", points=[{"mark": "p1"}, {"mark": "p3"}])])
        self.assertEqual(len(json.loads(self.call("GET", "/api/site")[1])["site"]["elements"]), 1)

    def test_what_many_unsure_marks_hang_on_is_told_first(self):
        kept = {"marks": [{"id": k, "name": k.upper()} for k in ("a", "b", "c", "d", "e")], "ties": [{"kind": "apart", "marks": ["a", "b"], "metres": 2}]}
        net.save(self.file, kept)
        weak = [{"name": n, "margin_m": m, "by": by} for n, m, by in (("B", .5, ["mark", "a"]), ("C", .4, ["mark", "a"]), ("D", .3, ["tie", 0]), ("E", .1, ["mark", "a"]))]
        h = type("H", (), {"path_of_site": self.file})
        r = ai._hang(h, weak)
        self.assertEqual(r, {"hang_on": [{"mark": "A", "holds": 2, "marks": ["B", "C"]}], "only_lack_a_photo": ["E"]})
        self.assertEqual(ai._some([1, 2, 3], 2), [1, 2, "and 1 more"])
        r = ai._hang(h, [{**m, "by": ["tie", 0]} for m in weak[:2]])
        self.assertEqual(r["hang_on"][0]["size"], {"kind": "apart", "marks": ["A", "B"], "metres": 2})
        self.assertEqual(ai._hang(h, []), {})

    @unittest.skipUnless(Image, "pictures need Pillow")
    def test_a_picture_shows_the_exact_pixel(self):
        im = Image.new("RGB", (3000, 2000))
        im.paste((255, 255, 255), (1501, 901, 1503, 903))  # its middle is 1502, 902
        for wide, size in ((20, 600), (57.5, 300), (2900, 1000)):
            part, _k = ai._part(im, (1502 - wide / 2, 902 - wide / 2, wide, wide), size)
            L = part.convert("L")
            lit = [(x, y, L.getpixel((x, y))) for x in range(L.width) for y in range(L.height) if L.getpixel((x, y)) > 20]
            w = sum(v for *_, v in lit)
            self.assertLess(abs(sum((x + .5) * v for x, _, v in lit) / w - size / 2), max(1, .1 * size / wide), wide)

    @unittest.skipUnless(Image, "pictures need Pillow")
    def test_what_the_ai_looks_at_shows_on_the_page_and_what_the_page_asks_does_not(self):
        self.scene()
        live = lambda: json.loads(self.call("GET", "/api/live?after=0")[1])
        before = live()
        self.tool("look", photo="south", centre=[1000, 700], wide=200)
        self.assertEqual(self.pictures[0].width, ai.WIDE)
        self.assertEqual([(k["id"], k["box"]) for k in live()["looks"]], [("south", [900, 625, 200])])
        self.assertEqual(live()["version"], before["version"])
        self.call("GET", "/api/shot.svg?photo=south", headers={"X-From": "page"})
        self.assertEqual(len(live()["looks"]), 1)
        self.tool("click", photo="south", clicks=[{"mark": "Lamp", "image": [900, 900]}])
        self.assertNotEqual(live()["version"], before["version"])
        r = self.tool("status")
        self.assertEqual(len(self.pictures), 1)
        self.assertEqual((r["photos"], r["marks_without_place"][-1]), ("0 of 4 placed", "and 5 more"))
        r = self.tool("status", list=["marks", "photos"])
        self.assertEqual((len(r["marks"]), r["marks"]["c1"], len(r["photos"]), self.pictures), (15, "no place, known at 10.00, 10.00", 4, []))
        self.assertEqual(len(self.tool("status", list="marks")["marks"]), 15)  # one word alone is a list of one
        self.assertIn("compare", self.tool("status")["why_without_place"])
        self.assertIn("has the number 5", self.tool("click", photo="south", clicks=[{"mark": "Lamp", "image": [9, 9], "view": 5}])[1])

    @unittest.skipUnless(Image, "pictures need Pillow")
    def test_who_follows_sees_the_very_pictures_the_ai_got(self):
        self.scene()
        live = lambda n=0: json.loads(self.call("GET", f"/api/live?after=0&given={n}")[1])["given"]
        self.assertEqual(live(), [])
        self.tool("look", views=[{"photo": "south"}, {"photo": "east"}])
        L = live()
        self.assertEqual([(o["tool"], o["about"]) for o in L], [("look", ["south"]), ("look", ["east"])])
        for o, im in zip(L, self.pictures):
            self.assertEqual(Image.open(io.BytesIO(self.call("GET", o["href"])[1])).tobytes(), im.tobytes())
            self.assertEqual(o["size"], list(im.size))
        self.assertEqual(live(L[0]["n"]), L[1:])
        self.assertEqual(self.call("GET", "/api/given/5")[0], 404)
        self.assertEqual(json.loads(self.call("GET", "/api/live?after=0")[1])["given"], [])  # who does not ask is not told
        for _ in range(ai.GIVEN):
            self.tool("status")
        self.assertEqual((len(live()), self.call("GET", L[0]["href"])[0]), (ai.GIVEN, 404))

    def test_who_follows_is_told_where_on_the_plan_a_tool_without_a_picture_works(self):
        self.scene()
        acts = lambda: {a["tool"]: a.get("on") for a in json.loads(self.call("GET", "/api/live?after=0&acted=1")[1])["acts"]}
        self.tool("known", marks=[{"mark": "c1", "plan": [0, 0]}], sizes=[{"kind": "apart", "marks": ["c1", "c2"], "metres": 5}])
        self.tool("measure", a={"plan": [0, 0]}, b={"plan": [3, 4]})
        on = acts()
        self.assertEqual(on["known"], {"lines": [{"between": ["c1", "c2"], "said": "5 m"}], "marks": ["c1"]})
        self.assertEqual(on["measure"]["lines"][0]["between"], [[0, 0], [3, 4]])
        self.assertTrue(on["measure"]["lines"][0]["said"].startswith("5.00 m"))
        r = self.tool("measure", pairs=[{"a": {"plan": [0, 0]}, "b": {"plan": [3, 4]}}, {"a": {"mark": "nowhere"}}, {"a": {"plan": [1, 1]}, "b": {"plan": [1, 3]}}])  # several at once, what is wrong told alone
        self.assertEqual([(o["pair"], o["metres"]) for o in r["measures"]], [(1, 5), (3, 2)])
        self.assertEqual([o["name"] for o in r["refused"]], ["pair 2"])
        self.assertEqual([o["between"] for o in acts()["measure"]["lines"]], [[[0, 0], [3, 4]], [[1, 1], [1, 3]]])
        self.assertIn("pairs goes alone", self.tool("measure", a={"plan": [0, 0]}, pairs=[{"a": {"plan": [3, 4]}}])[1])

    @unittest.skipUnless(Image, "pictures need Pillow")
    def test_a_photo_set_right_is_still_shown_as_it_was_taken(self):
        self.scene()
        P = json.loads(self.call("GET", "/api/photos")[1])["photos"]
        id = P[0]["id"]
        self.assertEqual(self.call("GET", f"/api/photo/{id}/taken")[0], 404)  # nothing was set right
        folder = photos.folder(self.file)
        out = io.BytesIO()
        Image.new("RGB", (4, 3)).save(out, "JPEG")
        with open(os.path.join(folder, id + ".asis"), "wb") as f:
            f.write(out.getvalue())
        self.assertEqual(self.call("GET", f"/api/photo/{id}/taken"), (200, out.getvalue()))

    @unittest.skipUnless(Image, "pictures need Pillow")
    def test_the_page_sees_what_an_ai_would_and_nobody_is_told(self):
        self.scene()
        see = lambda tool, **b: self.call("GET", "/api/see?" + urllib.parse.urlencode({"tool": tool, "with": json.dumps(b)}))
        before = json.loads(self.call("GET", "/api/live?after=0&given=0&acted=0")[1])
        code, r = see("look", photo="south", centre=[1000, 700], wide=200)
        told = json.loads(r)
        self.assertEqual((code, len(told["pictures"]), told["told"][0]["photo"]), (200, 1, "south"))
        self.assertEqual(Image.open(io.BytesIO(base64.b64decode(told["pictures"][0].split(",")[1]))).width, ai.WIDE)
        self.assertEqual(json.loads(self.call("GET", "/api/live?after=0&given=0&acted=0")[1]), before)
        for tool, b in (("click", {"photo": "south", "clicks": []}), ("erase", {"name": "c1"}), ("look", {"files": ["/etc/passwd"]}), ("beside", {}), ("holes", {}), ("nothing", {}), ("look", {"photo": "nowhere"})):
            code, r = see(tool, **b)
            self.assertEqual((code, bool(json.loads(r)["errors"])), (400, True), tool)
        self.assertEqual(json.loads(self.call("GET", "/api/live?after=0&given=0&acted=0")[1]), before)

    @unittest.skipUnless(Image, "pictures need Pillow")
    def test_what_the_page_asks_to_see_writes_no_file(self):
        self.scene()
        self.tool("adjust")
        self.tool("draw", things=[{"name": "shed", "does": "enclosed", "points": [{"plan": p} for p in ([8, 8], [11, 8], [11, 10])]}])
        files = lambda: {p: p.read_bytes() for p in Path(self.file).parent.rglob("*") if p.is_file()}
        before, asks = files(), {"models": {}, "look": {"photo": "south"}, "above": {"at": {"plan": [10, 10]}, "wide_m": 6}, "compare": {"photo": "south", "mark": "p1"}, "measure": {"a": {"plan": [1, 1]}, "b": {"plan": [2, 2]}}, "heights": {"things": ["shed"]}}
        self.assertEqual(asks.keys(), set(ai.SHOWS))
        for tool, b in asks.items():
            code, r = self.call("GET", "/api/see?" + urllib.parse.urlencode({"tool": tool, "with": json.dumps(b)}))
            self.assertEqual(code, 200, (tool, r[:200]))
            self.assertEqual(files(), before, tool)

    def test_an_address_that_a_proxy_would_read_otherwise_is_refused(self):
        for asked, code in ((b"?trial=5&/api/site", b" 400 "), (b"/api/site&trial=5", b" 404 "), (b"/api/site%26trial=5", b" 404 "), (b"/api/site", b" 200 ")):
            with socket.create_connection(("127.0.0.1", self.srv.server_port)) as s:
                s.sendall(b"GET " + asked + b" HTTP/1.0\r\nHost: 127.0.0.1\r\n\r\n")
                self.assertIn(code, s.recv(100).split(b"\r\n")[0], asked)

    @unittest.skipUnless(Image, "pictures need Pillow")
    def test_a_stored_photo_that_says_how_it_was_held_is_seen_upright(self):
        self.scene()
        self.tool("adjust")
        im = Image.new("RGB", (2000, 1500), (90, 120, 70))
        im.paste((200, 60, 60), (0, 0, 1000, 750))  # each quarter of its own colour: lying or turned, it is another picture
        im.paste((60, 60, 200), (1000, 750, 2000, 1500))
        middle = photos.eye(photos.load(self.file)[0]).ground(1000, 900)[:2]
        ask = {"look": {"photo": "south"}, "click": {"photo": "south", "clicks": [{"mark": "Lamp", "image": [1000, 750]}]}, "compare": {"photo": "south", "mark": "p1"},
               "above": {"at": {"plan": middle}, "wide_m": 6, "photos": ["south"]}, "lens": {"photo": "south", "undo": True}}

        def seen(turn=None, flag=1):
            e = Image.Exif()
            e[0x112] = flag
            (im if turn is None else im.transpose(turn)).save(test_editor.anew(photos.folder(self.file), "south"), "JPEG", quality=95, exif=e)
            got = {}
            for name, args in ask.items():
                said = self.tool(name, **args)
                said.pop("view", None)  # a number of its own for each picture
                self.assertTrue(self.pictures, (name, said))
                got[name] = said, self.pictures[0].convert("RGB")
            return got
        seen()  # the lamp is new only once
        upright, before = seen(), photos.load(self.file)
        for turn, flag in ((Image.ROTATE_90, 6), (Image.ROTATE_180, 3), (Image.ROTATE_270, 8)):
            for name, (said, picture) in seen(turn, flag).items():
                with self.subTest(name, flag=flag):
                    self.assertEqual(said, upright[name][0])
                    self.assertEqual(picture.size, upright[name][1].size)
                    self.assertLess(max(ImageStat.Stat(ImageChops.difference(picture, upright[name][1])).mean), 1)
            self.assertEqual(photos.load(self.file), before)  # nothing clicked has moved

    def test_a_side_replaces_the_foot_and_not_the_top(self):
        self.scene()
        how = lambda: sorted(p.get("at", "foot") for p in photos.load(self.file)[0]["marks"] if p["mark"] == "p1")
        self.assertEqual(how(), ["foot", "top"])
        self.assertIn("foot", self.tool("click", photo="south", clicks=[{"mark": "p1", "image": [500, 900], "at": "side"}])["clicks"][0]["replaces"])
        self.assertEqual(how(), ["side", "top"])
        self.tool("click", photo="south", clicks=[{"mark": "p1", "image": [500, 900]}])
        self.assertEqual(how(), ["foot", "top"])

    @unittest.skipUnless(Image, "pictures need Pillow")
    def test_any_change_can_be_taken_back_with_its_images(self):
        self.scene()
        folder = photos.folder(self.file)
        files = lambda: {n: Path(folder, n).read_bytes() for n in os.listdir(photos.folder(self.file)) if n != "steps"}
        start, own = files(), not os.environ.get("PLAN_SERVER")  # the other server numbers what the page did too, and keeps no files of its steps
        self.assertNotIn("undo", self.tool("known"))  # nothing changed, nothing kept
        self.assertFalse(os.path.exists(f"{folder}/steps") and os.listdir(f"{folder}/steps"))
        number = lambda r: int(r["undo"].split()[-1])
        first = number(self.tool("erase", name="south"))
        self.assertTrue(first == 1 or not own)
        Image.new("RGB", (400, 300)).save(f"{self.dir.name}/other.png")
        self.tool("add_photos", files=[f"{self.dir.name}/other.png"])
        self.tool("click", photo="other", clicks=[{"mark": "p1", "image": [5, 5]}])
        self.tool("click", photo="other", clicks=[{"mark": "p2", "image": [9, 5]}])
        last = files()
        r = self.tool("erase", steps=True)["steps"]
        if own:
            self.assertEqual([(o["step"], o.get("and_to"), o["before"]) for o in r], [(3, 4, "click other"), (2, None, "add_photos"), (1, None, "erase south")])
            self.assertEqual((r[0]["was"]["photos"], r[2]["was"]["photos"]), ("0 of 4 placed", "0 of 4 placed"))
            self.assertEqual([o.get("changed") for o in r], [["other"], None, ["south"]])
        else:
            self.assertEqual([o["before"] for o in r[:4]], ["click other", "click other", "add_photos", "erase south"])
        for old, told in ((0, 3), (700, 4)) if own else ():  # a step whose tool is still at work is not told; one that was stopped is
            Path(f"{folder}/steps/000009").mkdir(exist_ok=True)
            Path(f"{folder}/steps/000009/about.json").write_text(json.dumps({"before": "draw 1", "when": time.time() - old}))
            self.assertEqual(len(self.tool("erase", steps=True)["steps"]), told)
        shutil.rmtree(f"{folder}/steps/000009", ignore_errors=True)
        back = number(self.tool("erase", back_to=first))
        self.assertEqual(files(), start)
        self.tool("erase", back_to=back)
        self.assertEqual(files(), last)
        self.assertIn("steps", self.tool("erase", back_to=77)[1])
        if not own:
            return
        with unittest.mock.patch.dict(site.SETTINGS, {"steps_kept": 3}):
            self.tool("erase", name="p4")
        self.assertEqual(sorted(os.listdir(f"{folder}/steps")), ["000005", "000006", "000007"])

    def test_a_foot_seen_nearly_level_and_a_thing_very_near_are_told(self):
        self.scene()
        self.tool("adjust", anyway=True)
        c = next(c for c in photos.load(self.file) if c["id"] == "south")
        eye = photos.eye(c)
        yaw = math.radians(c["yaw_deg"])
        spot = lambda d: [round(v, 1) for v in eye.project(c["x"] + d * math.sin(yaw), c["y"] - d * math.cos(yaw))]
        far, close = self.tool("click", photo="south", clicks=[{"mark": "far tree", "image": spot(40)}, {"mark": "tub", "image": spot(5)}])["clicks"]
        self.assertIn("nearly level", far["foot"])
        self.assertNotIn("foot", close)
        self.assertNotIn("foot", self.tool("click", photo="south", clicks=[{"mark": "far tree", "image": spot(40), "at": "side"}])["clicks"][0])
        self.assertNotIn("very_near", self.tool("adjust", anyway=True))
        self.tool("known", marks=[{"mark": "chair", "plan": [round(c["x"] + .5 * math.sin(yaw), 2), round(c["y"] - .5 * math.cos(yaw), 2)]}])
        self.tool("click", photo="south", clicks=[{"mark": "chair", "image": [1000, 1450], "at": "side"}])
        self.assertEqual(self.tool("adjust", anyway=True)["very_near"]["clicks"], ["chair in south"])

    def test_one_wrong_click_does_not_lose_the_others_of_its_call(self):
        self.scene()
        at = lambda name: [p for c in photos.load(self.file) if c["id"] == "south" for p in c["marks"] if p["mark"] == name]
        r = self.tool("click", photo="south", clicks=[{"mark": "tub", "image": [700, 900]}, {"mark": "tree", "image": [-10, 900]}, {"mark": "tub", "image": [710, 900], "at": "side"}])
        self.assertEqual(([o["mark"] for o in r["refused"]], len(r["clicks"]), len(r["given_twice"])), (["tree"], 2, 1))
        self.assertNotIn("kept", r["refused"][0]["why"])
        ids = {m["name"]: m["id"] for m in net.load(self.file)["marks"]}
        self.assertEqual(([p["image"] for p in at(ids["tub"])], "tree" in ids), ([[710, 900]], False))
        self.assertIn("no click was kept", self.tool("click", photo="south", clicks=[{"mark": "tree", "image": [-10, 900]}, {"mark": "bush", "image": [1, -1]}])[1])

    def test_a_place_that_no_photo_shows_is_told_to_rest_on_what_was_said(self):
        r = self.tool("known", marks=[{"mark": "supposed", "plan": [3, 4]}, {"mark": "corner", "plan": [5, 6], "outline": "house"}])
        self.assertEqual(r["no_photo_shows"]["marks"], ["supposed"])
        self.assertNotIn("no_photo_shows", self.tool("known", marks=[{"mark": "supposed", "remove": True}]))

    def test_what_comes_as_text_is_read_as_what_the_tool_expects(self):  # an open session does not know the options added since: it sends them as text
        def some(s):
            kind = s.get("type")
            if kind == "object":
                return {k: some(o) for k, o in s.get("properties", {}).items()} or {"x": 1}
            if kind == "array":
                return [some(s["items"])] * max(1, s.get("minItems", 1))
            return s["enum"][0] if "enum" in s else {"string": "12", "boolean": True, "integer": max(1, s.get("minimum", 1)), "number": min(1.5, s.get("maximum", 9)), None: 1.5}[kind]

        def deep(v, s):  # text at every level
            if s.get("type") in (None, "string"):
                return v
            if isinstance(v, dict):
                v = {k: deep(o, s.get("properties", {}).get(k, {})) for k, o in v.items()}
            return json.dumps([deep(o, s["items"]) for o in v] if isinstance(v, list) else v)
        n = 0
        for name, tool in ai.TOOLS.items():
            for k, s in tool["inputSchema"].get("properties", {}).items():
                need = {q: some(o) for q, o in tool["inputSchema"]["properties"].items() if q in tool["inputSchema"].get("required", ())}
                told = ai._asked(name, {**need, k: some(s)})
                if s.get("type") != "string":
                    n += 1
                    self.assertEqual((ai._asked(name, {**need, k: json.dumps(some(s))}), ai._asked(name, {**need, k: deep(some(s), s)})), (told, told), f"{name} {k}")
                else:  # a name stays a name
                    self.assertEqual(ai._asked(name, {**need, k: some(s)})[k], some(s))
        self.assertGreater(n, 80)
        E = [{"id": "a", "name": "Étang et poteau"}, {"id": "b", "name": "東京 1"}]
        self.assertEqual([ai._same_name(E, q) for q in ("Etang et poteau", "&#201;tang et poteau", "大阪 1")], [E[0], E[0], None])
        self.assertEqual(ai._asked("beside", {"things": "[12]"})["things"], ["[12]"])
        for wrong in ("yes", "[1", "null", "12", '{"photo": 3}', "[" * 5000):
            with self.assertRaises(ValueError):
                ai._asked("make_model", {"name": "pot", "beside": wrong})
        for wrong in ("NaN", "1e999", "true", "two"):
            with self.assertRaises(ValueError):
                ai._asked("beside", {"things": "pot", "wide": wrong})

    def test_what_is_known_is_listed_and_taken_back(self):
        self.scene()
        r = self.tool("known")
        self.assertEqual((len(r["marks"]), [t["marks"] for t in r["sizes"]]), (4, [list(POSTS)]))
        slab = {"kind": "rectangle", "marks": ["s1", "s2", "s3", "s4"]}
        self.assertEqual(sum(t["kind"] == "square" for t in (self.tool("known", sizes=[slab]), self.tool("known"))[1]["sizes"]), 3)
        self.assertEqual(self.tool("known", sizes=[{**slab, "size": [3, 2]}])["sizes_known"], 10)
        self.assertEqual(self.tool("known", marks=[{"mark": "c11", "plan": [1, 1]}])["new_marks"], ["c11"])
        self.tool("erase", name="c11")
        self.tool("known", sizes=[{**slab, "remove": True}, {"kind": "tall", "marks": list(POSTS), "remove": True}], marks=[{"mark": "c1", "remove": True}])
        r = self.tool("known")
        self.assertEqual((len(r["marks"]), r["sizes"]), (3, []))

    def test_what_adjust_worked_out_is_no_news_when_it_is_given_back(self):
        self.scene()
        self.tool("adjust")
        m = next(m for m in net.load(self.file)["marks"] if m["id"] == "s1")
        self.assertEqual(self.tool("known", marks=[{"mark": "s1", "plan": [round(m["x"], 2), round(m["y"], 2)]}])["worked_out_by_adjust"], ["s1"])
        self.tool("known", marks=[{"mark": "s1", "remove": True}])
        self.assertNotIn("worked_out_by_adjust", self.tool("known", marks=[{"mark": "s1", "plan": [round(m["x"] + .1, 2), round(m["y"], 2)]}]))
        self.assertIn("Yard: 3 points", self.tool("draw", things=[{"name": "Yard", "does": "ground", "points": [{"plan": [1, 1]}, {"plan": [2, 2]}]}])[1])

    def test_the_base_shows_before_anything_is_adjusted_and_the_ground_may_slope(self):
        self.scene()
        self.assertIn("not level", self.tool("base", level=False)["ground"])
        self.assertEqual(json.loads(self.call("GET", "/api/site")[1])["site"]["settings"]["ground_level_m"], .5)
        self.tool("base", level=True)
        self.assertEqual(json.loads(self.call("GET", "/api/site")[1])["site"]["settings"]["ground_level_m"], .05)
        if Image:
            self.assertLess(math.dist((120, 60, 200), self.pictures[0].getpixel((round(12 * 1000 / 26), round(10 * 1000 / 26)))), 40)

    def test_a_photo_is_taken_away_and_one_without_a_place_says_why(self):
        self.scene()
        P = photos.load(self.file)
        P[0]["marks"] = [*P[0]["marks"][:2], {**P[0]["marks"][2], "at": "side"}]
        photos.save(self.file, P)
        left, = self.tool("adjust")["photos_not_placed"]
        self.assertIn("1 at side", left["not_counted"])
        self.assertEqual((left["photo"], len(left["marks_with_a_place"]), left["needs"]), ("south", 2, 3))
        self.assertEqual(self.tool("erase", name="South")["from"], "the photos")
        self.assertNotIn("south", [c["id"] for c in photos.load(self.file)])
        self.assertFalse(os.path.exists(f"{photos.folder(self.file)}/south"))

    @unittest.skipUnless(Image, "pictures need Pillow")
    def test_the_device_of_photos_is_told_afterwards(self):
        self.scene()
        P = [{k: v for k, v in c.items() if k != "device"} for c in photos.load(self.file)]
        photos.save(self.file, P)
        self.assertEqual(sorted(self.tool("lens", photo="south", device="Old phone", photos=["west"])["same_device"]), ["west"])
        self.assertEqual([c.get("device") for c in photos.load(self.file)], ["Old phone", "Old phone", None, None])

    def test_the_middle_of_a_round_thing_and_of_a_slab(self):
        eye, slab = Camera({"x": 0, "y": 8, "height_m": 1.6, "yaw_deg": 10, "pitch_deg": 12, "roll_deg": 1, "focal_px": 1450, "image": [2000, 1500]}), [(1, 2), (3, 2), (3, 0), (1, 0)]
        got = ai._middle({"mark": "s", "corners": [eye.project(*p) for p in slab]})["image"]
        self.assertLess(math.dist(got, eye.project(2, 1)), .1)
        self.assertEqual(ai._middle({"mark": "s", "sides": [[10, 20], [14, 21]]})["image"], [12, 20.5])
        for wrong in ({"mark": "s"}, {"mark": "s", "corners": [[0, 0], [1, 1], [1, 0], [0, 1]]}):
            with self.assertRaises(ValueError):
                ai._middle(wrong)

    def test_a_result_that_one_photo_spoils_is_not_kept(self):
        self.scene()
        P = photos.load(self.file)
        wrong = {"p1": "p2", "p2": "p3", "p3": "p4"}
        P[2]["marks"] = [{**p, "mark": wrong.get(p["mark"], p["mark"])} for p in P[2]["marks"] if p["mark"] != "p4"]
        photos.save(self.file, P)
        site = json.loads(self.call("GET", "/api/site")[1])["site"]
        self.call("PUT", "/api/site", {**site, "settings": {"aside_margins": 1000}})  # one that would be put aside, let in
        with unittest.mock.patch.object(net, "adjust", adjusted):  # asked twice, worked out once
            r = self.tool("adjust")
        self.assertEqual((r["kept"], r["photo"], {q["clicked_as"]: q["is"] for q in r["looks_like"]}), (False, "north", {v: k for k, v in wrong.items()}))
        self.assertEqual(photos.load(self.file), P)
        with unittest.mock.patch.object(net, "adjust", adjusted):
            self.assertIn("odd", self.tool("adjust", anyway=True))
        self.assertTrue(photos.laid(photos.load(self.file)[2]))
        self.call("PUT", "/api/site", site)
        photos.save(self.file, P)
        r = self.tool("adjust")
        aside, = r["put_aside"]
        self.assertTrue(aside["farthest_clicks"])
        self.assertLess(r["gaps"], 3)
        self.assertTrue(0 < r["whole_plan_may_be_off_m"] < 1)  # what the margins of the marks leave out
        self.assertEqual((aside["photo"], {q["clicked_as"]: q["is"] for q in aside["looks_like"]}), ("north", {v: k for k, v in wrong.items()}))
        self.assertFalse(photos.laid(photos.load(self.file)[2]))

    def test_a_mark_is_compared_in_all_its_photos_with_the_place_each_gives(self):
        self.scene(but={(c, "s6") for c in FROM})
        self.tool("known", marks=[{"mark": "s6", "plan": [0, 0]}, {"mark": "s6", "remove": True}])
        self.tool("adjust")
        self.assertEqual(self.tool("compare", mark="s6")["no_place_because"], "it is clicked in no photo")
        r = self.tool("compare", mark="p2")
        self.assertNotIn("no_place_because", r)
        feet, tops = ([o for o in r["photos"] if ("at" in o) == t] for t in (False, True))
        self.assertTrue(feet and tops)
        for o in feet:
            self.assertLess(math.dist(o["plan"], POSTS["p2"]), .5)
            self.assertAlmostEqual(o["off_m"], math.dist(o["plan"], POSTS["p2"]), delta=.1)
        self.assertLess(max(o["sight_passes_m"] for o in tops), .2)
        self.assertLess(math.dist(r["sights_cross_at"], POSTS["p2"]), .2)
        self.assertRegex(r["place"], "moves most without (photo|mark|outline|the size) ")
        kept = net.load(self.file)
        next(m for m in kept["marks"] if m["id"] == "p2")["by"] = ["tie", 0]
        net.save(self.file, kept)
        self.assertIn("without the size", self.tool("status", list="marks")["marks"][next(m["name"] for m in kept["marks"] if m["id"] == "p2")])
        self.tool("known", sizes=[{"kind": "apart", "marks": ["p1", "p3"], "metres": 5}])
        self.assertNotIn("without", self.tool("compare", mark="p2")["place"])  # its rank is no longer the same
        if Image:
            self.assertEqual(self.pictures[0].width, min(3, len(r["photos"])) * 396)
        P = photos.load(self.file)
        for c, m in ((P[0], "p2"), (P[2], "s2")):  # two things under one name, clicked since
            self.tool("click", photo=c["name"], clicks=[{"mark": "New", "image": next(p["image"] for p in c["marks"] if p["mark"] == m and not p.get("at"))}])
        r = self.tool("compare", photo="south", mark="new")
        self.assertIn("not the same thing", r["no_place_because"])
        self.assertGreater(r["photos"][0]["off_m"], 3)

    def test_other_choices_are_compared_and_nothing_is_kept(self):
        self.scene()
        P, kept = photos.load(self.file), net.load(self.file)
        a, b = (next(p for p in P[2]["marks"] if p["mark"] == k and not p.get("at")) for k in ("s1", "s2"))
        a["mark"], b["mark"] = "s2", "s1"  # two slabs taken for one another in one photo
        photos.save(self.file, P)
        next(m for m in kept["marks"] if m["id"] == "s1").update(ground=[*TRUE["s1"]], check=True)
        net.save(self.file, kept)
        swap = [{"photo": "north", "mark": "s1", "is": "s2"}, {"photo": "north", "mark": "s2", "is": "s1"}]
        now, good, less, kind, wrong = self.tool("adjust", tries=[{"clicks": swap}, {"without": ["north", "s5"]}, {"lens": [{"photo": "west", "kind": "cylinder"}]}, {"clicks": [{"photo": "north", "mark": "s1", "at": "top"}]}])["tries"]
        self.assertEqual(now["tried"], "as_is")
        self.assertEqual((now["doubtful"], good["doubtful"]), (2, 0))  # worked out with the right names, the two clicks still have the wrong ones
        self.assertAlmostEqual(good["gaps"], now["gaps"], delta=.05)
        self.assertLess(good["checks_off_m"]["s1"], .15)
        self.assertEqual((less["marks_placed"], less["clicks"] < now["clicks"]), (13, True))
        self.assertGreater(kind["gaps"], now["gaps"])
        self.assertIn("not clicked (at top) in north", wrong["failed"])
        self.assertEqual((photos.load(self.file), net.load(self.file)), (P, kept))

    @unittest.skipUnless(Image, "pictures need Pillow")
    def test_a_photo_shows_the_marks_it_should_contain(self):
        self.scene(but={("north", "s1")})
        self.tool("adjust")
        true = next(p["image"] for c in ground(off=0)[0] if c["id"] == "north" for p in c["marks"] if p["mark"] == "s1")
        near = {(q["mark"], q.get("at")): q["image"] for q in self.tool("look", photo="north")["expected_not_clicked"]}
        self.assertLess(math.dist(near["s1", None], true), 15)
        self.assertNotIn(("p1", None), near)

    @unittest.skipUnless(Image, "pictures need Pillow")
    def test_a_bent_photo_is_set_right_when_it_is_added(self):
        by = {n: test_lens.through(test_lens.scene(), v) for n, v in test_lens.LENSES.items() if n != "fisheye"}
        os.mkdir(f"{self.dir.name}/new")
        for n, im in by.items():
            im.save(f"{self.dir.name}/new/{n}.jpg", quality=95)
        r = self.tool("add_photos", files=[f"{self.dir.name}/new"])["added"]
        self.assertEqual([(q["name"], q["lens"]) for q in r], [("bent", "set right"), ("cylinder", "set right")])
        self.assertEqual(len(self.pictures), 1)
        self.assertIn("was", photos.load(self.file)[0])
        self.assertTrue(json.loads(self.call("GET", "/api/live?after=0")[1])["looks"][0]["lines"])  # who follows sees the lines found

    @unittest.skipUnless(Image, "pictures need Pillow")
    def test_a_straight_thing_shown_by_its_ends_sets_the_photo_right(self):
        self.scene()
        W, H, bend = 2000, 1500, -.25
        see = lambda x, y: [round(v + m, 1) for v, m in zip(bent(x - W / 2, y - H / 2, bend, W), (W / 2, H / 2))]
        im = Image.new("RGB", (W, H), (120, 120, 120))
        lines = [[see(150 + 170 * n, y) for n in range(11)] for y in (90, 1410)] + [[see(130, 100 + 130 * n) for n in range(11)]]
        for L in lines:
            ImageDraw.Draw(im).line([tuple(p) for p in L], fill=(240, 240, 240), width=9)
        im.save(test_editor.anew(photos.folder(self.file), "south"), "PNG")
        r = self.tool("lens", photo="south", straight=[[L[0], L[-1]] for L in lines[:2]], upright=[[lines[2][0], lines[2][-1]]], kind="ordinary", confirm=True)
        self.assertTrue(r["set_right"], r)
        self.assertAlmostEqual(r["distortion"], bend, delta=.015)
        L = Image.open(f"{photos.folder(self.file)}/south").convert("L")
        at = [max(range(0, L.height // 3), key=lambda y: L.getpixel((x * L.width // 10, y))) for x in range(3, 8)]
        self.assertLess(max(at) - min(at), 18, (at, r))  # level all along, to the width of the line
        self.assertEqual(len(photos.load(self.file)[0]["lines"]), 2)
        self.assertFalse(self.tool("lens", photo="south", undo=True)["set_right"])
        self.tool("lens", photo="south", cropped=True)
        self.assertTrue(photos.load(self.file)[0]["cropped"])

    @unittest.skipUnless(Image, "pictures need Pillow")
    def test_what_is_missing_first_is_told_first(self):
        self.scene()
        r = self.tool("next")  # nothing is adjusted yet
        self.assertEqual((r["first"]["photos"], set(r)), ([c["name"] for c in photos.load(self.file)], {"first"}))
        self.assertIn("lens", r["first"]["do"])
        self.assertIn("first", self.tool("click", photo="south", clicks=[{"mark": "Lamp", "image": [900, 900]}]))
        self.assertIn("first", self.tool("adjust"))  # told, not refused
        for c in photos.load(self.file):
            self.assertTrue(self.tool("lens", photo=c["name"], kind="ordinary")["settled"])
        self.assertNotIn("first", self.tool("click", photo="south", clicks=[{"mark": "Lamp", "remove": True}]))
        self.assertIn("draw", self.tool("status")["first"]["do"])
        self.assertEqual(json.loads(self.call("GET", "/api/live?after=0")[1])["step"]["do"], "draw")

    @unittest.skipUnless(Image, "pictures need Pillow")
    def test_the_work_starts_from_a_sure_base(self):
        d = self.dir.name
        with open(f"{d}/registry.geojson", "w") as f:
            json.dump({"type": "Polygon", "coordinates": [[[1010, 990], [1014, 990], [1014, 987], [1010, 987], [1010, 990]]]}, f)
        with open(f"{d}/relief.asc", "w") as f:
            f.write("ncols 40\nnrows 40\nxllcorner 995\nyllcorner 965\ncellsize 1\n" + "\n".join(" ".join(str(100 + i / 10) for i in range(40)) for _ in range(40)))
        Image.new("RGB", (300, 300), (90, 120, 70)).save(f"{d}/sky.jpg")
        with open(f"{d}/sky.jgw", "w") as f:
            f.write("0.1 0 0 -0.1 1000.05 999.95")
        self.assertIn("give place", self.tool("base", extent=[26, 26], outlines=f"{d}/registry.geojson")[1])
        r = self.tool("base", place=[1000, 1000], plan=[0, 0], extent=[26, 26], outlines=f"{d}/registry.geojson", heights=f"{d}/relief.asc")
        self.assertEqual(r["outlines"][0]["points"][:2], [[10, 10], [14, 10]])
        self.assertAlmostEqual(r["heights"]["highest_m"], 2.8, delta=.3)
        self.assertEqual(self.tool("base", aerial=f"{d}/sky.jpg")["aerial"], {"photo": "sky", "wide_m": 30, "cm_a_pixel": 10})  # where the plan is was kept
        self.tool("base", aerial=f"{d}/sky.jpg")  # once more: the same one
        c, = photos.load(self.file)
        self.assertLess(math.dist(photos.eye(c).ground(100, 100)[:2], (10, 10)), .001)
        self.assertEqual(self.tool("above", at={"plan": [12, 11]}, wide_m=6)["photos"], ["sky"])
        state = lambda: (self.call("GET", "/api/site"), net.load(self.file))
        before = state()
        self.assertIn("beside the plan", self.tool("base", place=[10, 45], extent=[50, 60], outlines=f"{d}/registry.geojson")[1])
        self.assertIn("nowhere", self.tool("base", level=False, outlines=f"{d}/registry.geojson", aerial=f"{d}/nowhere.jpg", edges=[0, 0, 1, 1])[1])
        self.assertEqual(state(), before)  # nothing is half done

    @unittest.skipUnless(Image, "pictures need Pillow")
    def test_placed_photos_are_seen_from_above_at_one_scale(self):
        self.scene()
        for c in photos.load(self.file):  # a black slab of a metre lies at s1, in all the photos
            true = Camera({"x": FROM[c["id"]][0], "y": FROM[c["id"]][1], "height_m": 1.6, "yaw_deg": FROM[c["id"]][2], "pitch_deg": 10, "roll_deg": 1.5, "focal_px": 1450, "distortion": -.04, "image": [2000, 1500]})
            q = [true.project(TRUE["s1"][0] + a, TRUE["s1"][1] + b) for a, b in ((-.5, -.5), (.5, -.5), (.5, .5), (-.5, .5))]
            if all(q):
                im = Image.new("RGB", (2000, 1500), (200, 200, 200))
                ImageDraw.Draw(im).polygon([tuple(p) for p in q], fill=(0, 0, 0))
                im.save(test_editor.anew(photos.folder(self.file), c["id"]), "JPEG")
        self.tool("adjust")
        self.assertIn("wide_m is", self.tool("above", at={"mark": "s1"}, wide_m=0)[1])
        self.assertIn("is out of the picture in all", self.tool("look", at={"plan": [900, 900]})[1])
        r = self.tool("above", at={"mark": "s1"}, wide_m=4)
        self.assertGreater(len(r["photos"]), 1)
        for n in range(len(r["photos"])):
            tile = self.pictures[0].convert("L").crop((n % 3 * 396, n // 3 * 396, n % 3 * 396 + 390, n // 3 * 396 + 390))
            for x, y, black in ((160, 195, True), (230, 195, True), (195, 160, True), (110, 195, False), (280, 195, False), (195, 280, False)):
                self.assertEqual(tile.getpixel((x, y)) < 100, black, (r["photos"][n], x, y))
        x, y = TRUE["s1"]
        self.tool("draw", things=[{"name": "slab", "does": "ground", "look": "stone", "colour": "#c02020", "points": [{"plan": [x + a, y + b]} for a, b in ((-.5, -.5), (.5, -.5), (.5, .5), (-.5, .5))]}])
        self.assertEqual(self.tool("above", at={"mark": "s1"}, wide_m=4, plan=True)["photos"], r["photos"][:5])  # what is drawn comes first, at the same scale
        for x, y, red in ((160, 195, True), (230, 195, True), (195, 160, True), (110, 195, False), (280, 195, False), (195, 280, False)):
            p = self.pictures[0].convert("RGB").getpixel((x, y))
            self.assertEqual(p[0] > 2 * p[1], red, (x, y, p))

    def test_a_thing_of_a_standard_size_gives_the_scale(self):
        self.scene()
        self.tool("known", sizes=[{"kind": "rectangle", "marks": ["A", "B", "C", "D"], "size": [1.2, .8]}])
        T = net.load(self.file)["ties"][-6:]
        self.assertEqual([t["metres"] for t in T], [1.2, 1.2, .8, .8, 1.4422, 1.4422])

    @unittest.skipUnless(Image, "pictures need Pillow")
    def test_only_photos_are_added(self):
        files = [f"{self.dir.name}/{n}" for n in ("a.png", "b.png", "c.png")]
        Image.new("RGB", (40, 30)).save(files[0])
        Image.new("RGB", (40, 30)).save(files[1], "GIF")  # not what its name says
        with open(files[2], "w") as f:
            f.write("a secret")
        self.assertEqual(self.tool("add_photos", files=files[:1])["added"], [{"name": "a", "size": [40, 30], "device": None, "focal_px": None, "lens": "not known: too few straight things found, see lens"}])
        for f in files[1:]:
            self.assertIs(self.tool("add_photos", files=[f])[0], False)
        self.assertEqual(len(photos.load(self.file)), 1)

    @unittest.skipUnless(Image, "pictures need Pillow")
    def test_files_are_looked_at_before_any_is_added(self):
        folder = f"{self.dir.name}/new"
        os.mkdir(folder)
        self.assertIn("another folder", self.tool("look", files=[folder])[1])
        for n in range(3):
            e = Image.Exif()
            e[0x112] = 6 if n == 2 else 1
            im = Image.new("RGB", (900, 600), (200, 60, 60))
            im.paste((60, 60, 200), (0, 0, 450, 600))
            im.save(f"{folder}/{n}.jpg", exif=e)
        self.assertEqual(self.tool("look", files=[folder])["files"], ["0.jpg", "1.jpg", "2.jpg"])
        self.assertEqual([self.pictures[0].getpixel(p)[0] > 130 for p in ((100, 100), (500, 100), (100, 700), (100, 1100))], [False, True, False, True])  # the last one was held upright
        with unittest.mock.patch.object(ai, "SHEET", 2):
            self.assertNotIn("not_shown", self.tool("look", files=folder))  # one path alone is a list of one
            self.assertEqual(len(self.pictures), 2)
            with unittest.mock.patch.object(ai, "SHEETS", 1):
                self.assertEqual(self.tool("look", files=[folder])["not_shown"], ["2.jpg"])
        self.assertEqual(self.tool("look", files=[f"{folder}/2.jpg"], centre=[300, 450], wide=100)["size"], [600, 900])
        self.assertEqual([self.pictures[0].getpixel(p)[0] > 130 for p in ((600, 700), (600, 1100))], [False, True])
        self.assertEqual(photos.load(self.file), [])
        self.assertIn("files", self.tool("look")[1])

    def test_a_point_above_the_ground_is_clicked_high(self):
        self.scene()
        P = ground(off=0)[0]
        top = {c["id"]: next((p["image"] for p in c["marks"] if (p["mark"], p.get("at")) == ("p2", "top")), None) for c in P}
        r = self.tool("click", clicks=[{"photo": k, "mark": "Window", "image": q, "at": "high"} for k, q in top.items() if q])
        self.assertGreater(len(r["clicks"]), 1)
        self.assertTrue(next(m for m in net.load(self.file)["marks"] if m["name"] == "Window")["raised"])
        self.tool("adjust")
        m = next(m for m in net.load(self.file)["marks"] if m["name"] == "Window")
        self.assertLess(math.dist((m["x"], m["y"], m["z"]), (*POSTS["p2"], 1.8)), .15)
        self.assertRegex(self.tool("status", list=["marks"])["marks"]["Window"], r"1\.[78]\d m high")
        k, other = [k for k, q in top.items() if q][:2]
        self.assertIn(other, self.tool("compare", mark="Window", photo=k, at="high")["clicked_elsewhere"])
        self.assertNotIn("failed", self.tool("adjust", tries=[{"clicks": [{"photo": k, "mark": "Window", "at": "high"}]}])["tries"][1])
        k, (x, y, yaw) = next(iter(FROM.items()))
        sill = [round(v) for v in Camera({"x": x, "y": y, "height_m": 1.6, "yaw_deg": yaw, "pitch_deg": 10, "roll_deg": 1.5, "focal_px": 1450, "distortion": -.04, "image": [2000, 1500]}).project(*TRUE["s5"], .4)]
        self.tool("click", photo=k, clicks=[{"mark": "Sill", "image": sill, "at": "high"}])  # one photo, and its height
        self.assertIn("no place", self.tool("compare", mark="Sill")["place"])
        self.tool("known", marks=[{"mark": "Sill", "height_m": .4}])
        self.assertEqual(self.tool("known")["heights"], {"Sill": .4})
        self.tool("adjust")
        m = next(m for m in net.load(self.file)["marks"] if m["name"] == "Sill")
        self.assertLess(math.dist((m["x"], m["y"]), TRUE["s5"]), .3)
        self.tool("click", photo=k, clicks=[{"mark": "Sill", "image": sill, "at": "foot"}])
        self.assertNotIn("raised", next(m for m in net.load(self.file)["marks"] if m["name"] == "Sill"))

    def test_a_name_is_known_by_its_words_and_a_top_is_not_doubted_before_it_is_measured(self):
        self.scene()
        kept, all_photos = net.load(self.file), photos.load(self.file)
        next(m for m in kept["marks"] if m["id"] == "p2")["name"] = "Post, 2"
        top = {c["id"]: p["image"] for c in all_photos for p in c["marks"] if (p["mark"], p.get("at")) == ("p2", "top")}
        for c in all_photos:
            c["marks"] = [p for p in c["marks"] if p.get("at") != "top"]
        net.save(self.file, {**kept, "ties": []})
        photos.save(self.file, all_photos)
        self.tool("adjust")
        self.tool("known", sizes=[{"kind": "tall", "marks": ["post-2"], "metres": 1.8}])
        k = next(iter(top))
        o = self.tool("click", photo=k, clicks=[{"mark": "post-2", "image": top[k], "at": "top"}])["clicks"][0]
        self.assertEqual((o["mark"], "new" in o, "doubt" in o, "cm" in o), ("Post, 2", False, False, False))
        self.assertIn("adjust", o["not_compared"])
        self.tool("adjust")
        o = self.tool("click", photo=k, clicks=[{"mark": "Post 2", "image": top[k], "at": "top"}])["clicks"][0]
        self.assertLess(o["cm"], 5)

    @unittest.skipUnless(Image, "pictures need Pillow")
    def test_several_photos_are_seen_and_clicked_in_one_call(self):
        self.scene()
        f = lambda: [photos.load(self.file), net.load(self.file)]
        self.tool("look", views=[{"photo": "south"}, {"photo": "west", "centre": [1000, 700], "wide": 300}])
        self.assertEqual([im.width for im in self.pictures], [ai.WIDE] * 2)
        n = self.srv.RequestHandlerClass.looks[-1]["n"]
        r = self.tool("click", clicks=[{"mark": "Lamp", "view": n, "image": [600, 450]}, {"mark": "Lamp", "photo": "south", "image": [900, 800]}, {"mark": "Pot", "view": n, "sides": [[400, 100], [800, 100]]}])
        self.assertEqual([(o["photo"], o["mark"]) for o in r["clicks"]], [("south", "Lamp"), ("west", "Lamp"), ("west", "Pot")])
        self.assertEqual(len(self.pictures), 2)
        west = next(c for c in photos.load(self.file) if c["id"] == "west")["marks"]
        self.assertEqual([p["image"] for p in west[-2:]], [[1000, 700], [1000, 612.5]])
        self.tool("adjust", anyway=True)
        self.assertEqual(self.tool("measure", a={"view": n, "image": [600, 450]}, b={"photo": "west", "image": [1000, 700]})["metres"], 0)
        before = f()
        for wrong, said in (({"mark": "Lamp", "view": n, "image": [1500, 10]}, "not in view"), ({"mark": "Lamp", "view": 3, "image": [1, 1]}, "look again"), ({"mark": "Lamp", "image": [1, 1]}, "in which photo"), ({"mark": "Lamp", "photo": "west", "image": [5000, 1]}, "is not in the image"), ({"mark": "Nobody", "photo": "west", "remove": True}, "no mark"), ({"mark": "Lamp", "photo": "west", "image": [9, 9], "px": 0}, "more than 0"), ({"mark": " ", "photo": "west", "image": [9, 9]}, "no mark")):
            self.assertIn(said, self.tool("click", clicks=[wrong])[1])
            self.assertEqual(f(), before)  # none is kept

    @unittest.skipUnless(Image, "pictures need Pillow")
    def test_a_hundred_places_can_be_looked_at_before_they_are_clicked(self):
        self.scene()
        self.tool("look", photo="south", centre=[1000, 700], wide=300)
        first = self.srv.RequestHandlerClass.looks[-1]["n"]
        for k in range(10):
            self.tool("look", views=[{"photo": "west", "centre": [600 + 10 * k, 500 + 10 * j], "wide": 300} for j in range(10)])
        self.tool("click", clicks=[{"mark": "Lamp", "view": first, "image": [600, 450]}])
        self.assertEqual([c["id"] for c in photos.load(self.file) for p in c["marks"] if p["image"] == [1000, 700]], ["south"])

    def test_a_result_that_cannot_be_kept_leaves_the_marks_as_they_were(self):
        self.scene()
        before, real = (photos.load(self.file), net.load(self.file)), net.adjust

        def wrong(*args):
            r = real(*args)
            r["photos"][0]["focal_px"] = -1
            return r
        with unittest.mock.patch.object(net, "adjust", wrong):
            self.assertIn("focal_px", self.tool("adjust")[1])
        self.assertEqual((photos.load(self.file), net.load(self.file)), before)

    def test_a_mark_without_a_place_tells_which_click_looks_elsewhere(self):
        self.scene()
        self.tool("adjust")
        P, kept = photos.load(self.file), net.load(self.file)
        m = next(m for m in kept["marks"] if m["id"] == "s1")
        for k in ("x", "y", "z", "top"):
            m.pop(k, None)
        seen = [c for c in P if any(p["mark"] == "s1" for p in c["marks"])][:2]
        for c in P:
            c["marks"] = [p for p in c["marks"] if p["mark"] != "s1" or c in seen]
        p = next(p for p in seen[1]["marks"] if p["mark"] == "s1")
        p.update(at="side", image=[p["image"][0] + 300, p["image"][1]])
        photos.save(self.file, P)
        net.save(self.file, kept)
        self.assertIn(f"at side in {seen[1]['name']} looks", self.tool("compare", mark="s1")["no_place_because"])

    def test_what_is_known_can_be_left_out_of_a_try_and_what_makes_marks_less_sure_is_told(self):
        self.scene()
        self.tool("adjust")
        r = self.tool("adjust", tries=[{"without_known": [["c1"], ["p1", "p2", "p3", "p4"]]}, {"without_known": [["s1"]]}])["tries"]
        self.assertIn("gaps", r[1])
        self.assertIn("nothing is known of s1", r[2]["failed"])
        kept = net.load(self.file)
        m = next(m for m in kept["marks"] if m["id"] == "p1")
        before = {"p1": m["margin_m"]}
        m.update(margin_m=.9, by=["tie", 0])
        net.save(self.file, kept)
        r = ai._worse(type("H", (), {"path_of_site": self.file}), before)["margins_worse"]
        self.assertEqual(r[0]["moves_most_without"]["size"]["kind"], "tall")
        self.assertIn("p1 ", r[0]["marks"][0])

    def test_a_click_nothing_checks_is_not_given_a_figure(self):
        self.scene()
        L = [{"photo": "south", "mark": "p1", "px": 0, "alone_cm": 16266, "unchecked": True}, {"photo": "west", "mark": "p2", "px": 9, "alone_cm": 40, "unchecked": False}]
        h = type("H", (), {"path_of_site": self.file})
        self.assertEqual([g["mark"] for g in ai._worst(h, L)], ["p2"])
        self.assertEqual(ai._alone(h, L)["checked_by_nothing"], ["p1 in south"])

    def test_going_back_tells_what_someone_else_loses(self):
        self.scene()
        self.tool("known", marks=[{"mark": "s1", "plan": [7, 12]}])
        self.tool("known", marks=[{"mark": "s2", "plan": [8, 9]}])
        self.assertNotIn("also_undone", self.tool("erase", back_to=1))
        self.tool("erase", back_to=3)
        site = json.loads(self.call("GET", "/api/site")[1])["site"]
        self.call("PUT", "/api/site", {**site, "spaces": [{"id": "yard", "name": "Yard", "x": 3, "y": 3}]})  # the person, on the page
        self.tool("known", marks=[{"mark": "s3", "plan": [16, 9.5]}])
        self.assertIn("the page", self.tool("erase", back_to=4)["others_kept"])
        self.assertEqual([len(json.loads(self.call("GET", "/api/site")[1])["site"]["spaces"]), "plan" in next(m for m in net.load(self.file)["marks"] if m["id"] == "s3")], [1, False])
        said = self.tool("erase", back_to=2, everyone=True)["also_undone"]
        self.assertIn("the plan", said)
        self.assertNotIn("marks", said)

    def test_several_ais_change_one_plan_at_once_and_none_loses_its_work(self):
        self.scene()
        self.tool("adjust", who="first")
        self.tool("zones", who="first", set=[{"who": k, "whole": True} for k in ("trees", "house", "nobody")])
        say, square = [], lambda x, y: [[x, y], [x + 1, y], [x + 1, y + 1], [x, y + 1]]

        def one(who, x):  # draws, and adjusts, while the other does the same
            for i in range(4):
                say.append((who, self.tool("draw", who=who, things=[{"name": f"{who} {i}", "does": "closed", "points": [{"plan": p} for p in square(x, 3 * i + 1)]}])))
            say.append((who, self.tool("adjust", who=who)))
        two = [threading.Thread(target=one, args=a) for a in (("trees", 1), ("house", 20))]
        [t.start() for t in two], [t.join() for t in two]
        self.assertFalse([r for r in say if not isinstance(r[1], dict)])
        names = lambda: sorted(e["name"] for e in site.load(self.file)["elements"])
        self.assertEqual(names(), sorted(f"{w} {i}" for w in ("trees", "house") for i in range(4)))
        steps = self.tool("erase", steps=True)["steps"]
        steps = [s for s in steps if s.get("who") != "the page"]
        self.assertEqual({s.get("who", "the page") for s in steps if s.get("who") != "by hand"}, {"first", "trees", "house"})
        r = self.tool("erase", who="trees", back_to=min(s["step"] for s in steps if s.get("who") == "trees"))
        self.assertIn("house", r["others_kept"])
        self.assertEqual(names(), [f"house {i}" for i in range(4)])  # its own only
        self.assertIn("only others", self.tool("erase", who="nobody", back_to=1)[1])
        self.tool("erase", who="trees", back_to=int(r["undo"].split()[-1]))
        self.assertEqual(len(names()), 8)  # and going back is taken back

    def test_an_ai_changes_all_in_its_zone_and_nothing_outside(self):
        self.scene()
        self.tool("adjust")
        box = lambda x, y: [{"plan": p} for p in ([x, y], [x + 1, y], [x + 1, y + 1], [x, y + 1])]
        self.tool("draw", who="chief", things=[{"name": "Near", "does": "closed", "points": box(1, 1)}, {"name": "Far", "does": "closed", "points": box(20, 20)}])
        self.assertEqual(list(self.tool("zones", who="chief", set=[{"who": "trees", "zone": [[0, 0], [10, 0], [10, 10], [0, 10]]}])["zones"]), ["chief", "trees"])
        saved = lambda: [Path(p).read_bytes() for p in (self.file, *(os.path.join(photos.folder(self.file), k) for k in ("marks.json", "photos.json")))]
        was = saved()
        far = next(m["name"] for m in net.load(self.file)["marks"] if m.get("x", 0) > 11)
        for name, args in (("draw", {"things": [{"name": "Far", "does": "closed", "points": box(2, 2)}]}), ("draw", {"things": [{"name": "New", "does": "closed", "points": box(9.7, 2)}]}), ("erase", {"name": "Far"}),
                           ("raise", {"things": [{"thing": "Far", "height_m": 1}]}), ("known", {"marks": [{"mark": far, "plan": [1, 1]}]}), ("erase", {"name": far})):
            self.assertIn("outside the zone of trees", self.tool(name, who="trees", **args)[1], (name, args))
            self.assertEqual(saved(), was)
        fence = lambda x, **k: self.tool("draw", who="trees", things=[{"name": "Fence", "does": "line", "points": [{"plan": [2, 5]}, {"plan": [x, 5]}], **k}])
        self.assertIn("by 1.70 m", fence(11.7)[1])
        self.assertIn("things", fence(11.5))  # its middle is in the zone, its end a little beyond
        self.assertIn("things", self.tool("raise", who="trees", things=[{"thing": "Fence", "height_m": 1}]))
        self.assertIn("outside the zone", self.tool("draw", who="trees", things=[{"name": "Lawn", "does": "ground", "points": [{"plan": p} for p in ([2, 5], [11, 5], [11, 7])]}])[1])
        self.tool("erase", who="trees", name="Fence")
        self.assertIn("larger than the zone", self.tool("adjust", who="trees")[1])
        self.assertIn("give `who`", self.tool("erase", name="Near")[1])
        give = lambda who, name, **zone: self.tool("zones", who=who, set=[{"who": name, **zone}])
        for name, zone in (("trees", {"whole": True}), ("pots", {"whole": True}), ("pots", {"zone": [[5, 5], [11, 5], [11, 8]]})):
            self.assertIn("as large as yours, or smaller", give("trees", name, **zone)[1])
        self.assertIn("not yours to change", give("trees", "chief", zone=[[1, 1], [2, 1], [2, 2]])[1])
        self.assertEqual(set(give("trees", "pots", zone=[[0, 0], [10, 0], [10, 10], [0, 10]])["zones"]), {"chief", "trees", "pots"})  # as large as its own
        give("chief", "hollow", zone=[[0, 0], [9, 0], [9, 9], [6, 9], [6, 3], [3, 3], [3, 9], [0, 9]])
        self.assertIn("as large as yours", give("hollow", "x", zone=[[1, 8], [8, 8], [8, 1], [1, 1]])[1])  # its corners are in, not its sides
        self.assertIn("things", self.tool("draw", who="trees", things=[{"name": "Near", "does": "closed", "points": box(3, 3)}]))  # drawn by another, but in its zone
        self.tool("raise", who="trees", things=[{"thing": "Near", "height_m": 1}])
        self.assertIn("outside the zone", self.tool("raise", who="trees", things=[{"thing": "Near", "part": "hoops", "height_m": 1, "points": [[1, 1], [12, 1], [12, 2]]}])[1])  # what it carries counts too
        kept = os.path.join(photos.folder(self.file), "solids.json")
        had = Path(kept).read_bytes()
        self.assertIn("Far: outside the zone of trees: [", self.tool("raise", who="trees", things=[{"thing": "Far", "height_m": 1, "plan": "summer"}])[1])
        self.assertEqual(Path(kept).read_bytes(), had)
        self.assertIn("things", self.tool("raise", who="trees", things=[{"thing": "Near", "height_m": 1, "plan": "summer"}]))
        with unittest.mock.patch.object(ai, "_outside_zone", side_effect=KeyError("x")):  # what cannot be checked does not stay
            had = Path(kept).read_bytes()
            self.tool("raise", who="trees", things=[{"thing": "Near", "height_m": 2}])
            self.assertEqual(Path(kept).read_bytes(), had)
        self.assertIn("not yours to take off", self.tool("zones", who="trees", remove=["chief"])[1])
        self.assertIn("that is you", self.tool("zones", who="trees", remove=["trees"])[1])
        self.assertIn("not in the list", self.tool("zones", who="chief", remove=["hollow", "nobody"])[1])
        self.assertIn("hollow", self.tool("zones")["zones"])  # all of them, or none
        self.assertEqual(set(self.tool("zones", who="chief", remove=["hollow", "pots"])["zones"]), {"chief", "trees"})
        self.assertIn("erased", self.tool("erase", who="chief", name="Far"))
        self.assertEqual(json.loads(self.call("GET", "/api/live")[1])["free"], [])
        self.tool("zones", who="chief", set=[{"who": "trees", "whole": True}])
        self.assertIn("sure", self.tool("adjust", who="trees"))

    def shared(self):
        """The whole plan is of chief, its corner of trees; Near stands in that corner, Far does not."""
        self.scene()
        self.tool("adjust")
        box = lambda x, y: [{"plan": p} for p in ([x, y], [x + 1, y], [x + 1, y + 1], [x, y + 1])]
        self.tool("draw", who="chief", things=[{"name": "Near", "does": "closed", "points": box(1, 1)}, {"name": "Far", "does": "closed", "points": box(14, 14)}])
        self.tool("zones", who="chief", set=[{"who": "trees", "zone": [[0, 0], [10, 0], [10, 10], [0, 10]]}])
        return lambda who, name, x, y: self.tool("draw", who=who, things=[{"name": name, "does": "closed", "points": box(x, y)}])

    def test_a_thing_given_by_name_is_of_that_ai_wherever_it_stands(self):
        put = self.shared()
        give = lambda who, to, *names: self.tool("zones", who=who, set=[{"who": to, "things": list(names)}])
        self.assertIn("not yours to give", give("trees", "pots", "Far")[1])
        self.assertIn("nothing drawn is called", give("chief", "pots", "None such")[1])
        self.assertEqual(give("trees", "pots", "Near")["things_given"], {"pots": ["Near"]})
        self.assertIn("things", put("pots", "Near", 2, 2))
        self.assertIn("things", self.tool("raise", who="pots", things=[{"thing": "Near", "height_m": 1}]))
        for who, name, x, y, said in (("pots", "Near", 12, 12, "outside the zone"), ("pots", "New", 3, 3, "outside the zone"), ("pots", "Far", 14, 15, "outside the zone"), ("trees", "Near", 1, 1, "is the thing of pots")):  # no more than its giver had
            self.assertIn(said, put(who, name, x, y)[1], (who, name))
        self.assertIsInstance(self.tool("erase", who="trees", name="Near"), tuple)
        near = self.tool("status", who="trees", about=["Near"])["about"][0]
        self.assertEqual(near["of"], ["pots"])
        self.assertIn(", of pots", json.dumps(self.tool("status", who="chief", list=["drawn"])))
        checks = json.loads(self.call("GET", "/api/live")[1])["checked"]["zones"]
        self.assertEqual((checks["pots"]["drawn"], checks["trees"]["drawn"]), (1, 0))
        self.assertEqual(give("pots", "trees", "Near")["things_given"], {"trees": ["Near"]})
        self.assertIsInstance(put("pots", "Near", 1, 1), tuple)
        self.assertNotIn("things_given", give("trees", "trees", "Near"))
        self.assertIn("things", put("trees", "Near", 1, 1))
        give("chief", "trees", "Far")
        self.assertIn("things", put("trees", "Far", 15, 15))
        self.tool("zones", who="chief", remove=["trees"])
        self.assertNotIn("things_given", self.tool("zones"))

    def test_an_ai_says_what_is_wrong_in_the_thing_of_another_without_changing_it(self):
        self.shared()
        photo, was = next(c["name"] for c in photos.load(self.file)), Path(self.file).read_bytes()
        note = lambda who, name="Near", **n: self.tool("draw", who=who, things=[{"name": name, "note": n}])
        said = note("critic", **{"is": "wrong"}, why="a third too tall", photo=photo, at=[10, 20])
        self.assertEqual(said["remarks"], [{"thing": "Near", "n": 1, "goes_to": ["trees"]}])
        self.assertEqual(Path(self.file).read_bytes(), was)
        live = json.loads(self.call("GET", "/api/live")[1])["remarks"]
        self.assertEqual([r["from"] for L in live.values() for r in L], ["critic"])
        self.assertNotIn("remarks_for_you", self.tool("status", who="chief"))
        held, done, lock = threading.Event(), threading.Event(), self.srv.RequestHandlerClass.lock

        def write():
            with lock:
                held.set()
                done.wait(20)
        threading.Thread(target=write, daemon=True).start()
        held.wait(5)
        began = time.monotonic()
        self.assertNotIn("remarks_for_you", self.tool("status", who="trees"))  # not waited for while the plan is written: with the next answer
        self.assertLess(time.monotonic() - began, 8)
        done.set()
        self.assertLessEqual({"trial_of", "remarks_for_you"}, set(self.tool("trial", who="trees", start=True)))  # its next answer, even at work in a copy
        got = self.tool("status", who="trees")
        self.assertNotIn("remarks_for_you", got)  # it came with the answer before
        self.assertEqual([(r["thing"], r["n"], r["why"], r["photo"], r["at"]) for r in got["remarks"]], [("Near", 1, "a third too tall", photo, [10, 20])])
        for who, n, words in (("trees", {"is": "wrong", "why": "x"}, "is yours"), ("critic", {"is": "wrong"}, "say what is wrong"), ("critic", {"is": "wrong", "why": "x", "at": [1, 1]}, "with `photo`"), ("critic", {"is": "supposed", "why": "x", "photo": photo}, "go with a note"),
                              ("other", {"is": "settled", "why": "x", "photo": photo}, "not yours"), ("trees", {"is": "settled", "why": "lower now"}, "the photo you checked it in"), ("trees", {"is": "settled", "n": 7}, "which one")):
            self.assertIn(words, note(who, **n)[1], (who, n))
        self.assertIn("goes alone", self.tool("draw", who="critic", things=[{"name": "Near", "colour": "#102030", "note": {"is": "wrong", "why": "x"}}])[1])
        for n in range(4):
            note("critic", **{"is": "wrong"}, why=f"more {n}")
        self.assertIn("5 remarks wait", note("critic", **{"is": "wrong"}, why="too many")[1])
        self.assertEqual([r["n"] for r in note("trees", **{"is": "settled"}, n=1, why="lower now", photo=photo)["remarks_for_you"]], [2, 3, 4, 5])
        self.assertEqual([(r["n"], r["who"], r["why"]) for r in self.tool("zones", who="critic")["your_remarks_settled"]], [(1, "trees", "lower now")])
        self.assertNotIn("your_remarks_settled", self.tool("zones", who="critic"))
        self.assertEqual(note("critic", **{"is": "settled"}, n=2)["remarks"], [{"thing": "Near", "settled": 2}])  # taken back
        self.assertEqual(Path(self.file).read_bytes(), was)

    def test_who_makes_objects_draws_nothing_and_takes_the_place_of_nobody(self):
        self.scene()
        self.tool("adjust")
        spot = [{"name": "New", "does": "closed", "points": [{"plan": p} for p in ([1, 1], [2, 1], [2, 2])]}]
        self.assertIn("each: who", self.tool("zones", who="chief", set=[{"who": "maker", "objects": True, "whole": True}])[1])
        self.assertEqual(self.tool("zones", who="chief", set=[{"who": "maker", "objects": True}])["zones"], {"chief": "the whole plan", "maker": "makes objects, draws nothing"})
        for name, args in (("draw", {"things": spot}), ("adjust", {}), ("known", {"marks": [{"mark": "c1", "plan": [1, 1]}]}), ("zones", {"set": [{"who": "x", "whole": True}]}), ("zones", {"remove": ["chief"]})):
            self.assertIsInstance(self.tool(name, who="maker", **args), tuple, name)
        frog = lambda size: self.tool("make_model", who="maker", name="frog", parts=[{"ball": [size, .3, .3], "look": "stone"}])
        self.assertEqual(frog(.3)["model"], "frog")
        self.assertIn("things", self.tool("draw", who="chief", things=[{**spot[0], "thing": "frog"}]))
        back = frog(.4)["undo"]  # changed where it stands too
        self.assertEqual(next(m for m in self.tool("models")["models"] if m["name"] == "frog")["used_by"], ["New"])
        self.assertIsInstance(self.tool("erase", who="maker", back_to=int(back.split()[-1])), dict)
        self.assertEqual(self.tool("models", names=["frog"])["models"][0]["usual_size_m"][0], .28)
        self.tool("zones", who="chief", remove=["chief"])
        with unittest.mock.patch.object(ai, "STARTED", 0), unittest.mock.patch.object(self.srv.RequestHandlerClass, "acts", []):  # all of them left
            self.tool("draw", who="next", things=spot)
        self.assertEqual(self.tool("zones")["zones"], {"maker": "makes objects, draws nothing", "next": "the whole plan"})
        s = json.loads(self.call("GET", "/api/site")[1])["site"]
        self.call("PUT", "/api/site", {**s, "settings": {**s.get("settings", {}), "models_most": 1}})
        self.assertIn("models_most is 1", self.tool("make_model", who="maker", name="toad", like="frog")[1])

    @unittest.skipIf(os.environ.get("PLAN_SERVER"), "the other server takes in plans that have their models already")
    def test_an_old_plan_gets_its_models_from_an_ai_that_has_a_zone(self):
        self.scene()
        s = json.loads(self.call("GET", "/api/site")[1])["site"]
        seat = {"id": "s", "name": "Seat", "does": "closed", "look": "wood", "thing": "bench", "shape": {"form": "rectangle", "x": 20, "y": 20, "length_m": 1, "width_m": 1, "angle_deg": 0}}
        Path(self.file).write_text(json.dumps({**s, "elements": [seat]}), encoding="utf-8")  # as the tool wrote it when it had a bench
        self.tool("zones", who="chief", set=[{"who": "trees", "zone": [[0, 0], [10, 0], [10, 10], [0, 10]]}])
        self.assertIn("things", self.tool("draw", who="trees", things=[{"name": "Near", "does": "closed", "points": [{"plan": p} for p in ([1, 1], [2, 1], [2, 2])]}]))
        self.assertEqual(list(json.loads(Path(self.file).read_text(encoding="utf-8"))["things"]), ["bench"])

    @unittest.skipUnless(Image, "needs Pillow")
    def test_the_holes_of_a_zone_are_found_and_told_to_the_page(self):
        box = lambda i, x, y, X, Y, **more: {"id": i, "name": i, "does": "ground", "look": "grass", "shape": {"form": "points", "points": [[x, y], [X, y], [X, Y], [x, Y]]}, **more}
        E = [box("lawn", 0, 0, 10, 20), box("path", 10.08, 0, 20, 14), box("shed", 10.08, 14, 14, 20, does="enclosed"), box("roof", 14, 14, 20, 20, does="covered")]
        self.call("PUT", "/api/site", {**test_editor.SITE, "extent": {"width_m": 20, "height_m": 20}, "elements": E, "openings": [], "spaces": [], "cameras": []})
        r = self.tool("holes", who="a")
        self.assertAlmostEqual(r["holes"][0]["area_m2"], 36, delta=.4)  # under the roof, seen from the side
        self.assertEqual({"roof", "path", "shed"}, set(r["holes"][0]["beside"]))
        self.assertAlmostEqual(r["holes"][1]["wide_m"], .08, delta=.021)
        self.assertEqual(set(r["holes"][1]["beside"][:2]) & {"lawn"}, {"lawn"})
        self.assertEqual((len(r["holes"]), len(self.pictures)), (2, 1))
        self.assertEqual(len(json.loads(self.call("GET", "/api/live")[1])["holes"]), 2)
        r = self.tool("holes", who="a", about=["lawn"])  # half a metre from it, and no further
        self.assertEqual((r["in"], len(r["holes"]), "lawn" in r["holes"][0]["beside"]), ("around lawn", 1, True))
        self.assertEqual(len(json.loads(self.call("GET", "/api/live")[1])["holes"]), 2)
        self.tool("zones", who="a", set=[{"who": "a", "zone": [[1, 1], [9, 1], [9, 9], [1, 9]]}])
        self.assertIn("no hole", self.tool("holes", who="a")["then"])
        self.tool("zones", who="a", set=[{"who": "a", "zone": [[-5, -5], [9, -5], [9, 9], [-5, 9]]}])  # beyond the edge there is no plan
        self.assertIn("no hole", self.tool("holes", who="a")["then"])
        self.assertEqual(len(json.loads(self.call("GET", "/api/live")[1])["holes"]), 2)  # those of elsewhere are still there
        with unittest.mock.patch.object(ai.share, "run", lambda *_, **__: ([], {"floating": [{"thing": "x"}] * 43, "buried": []})):
            r = self.tool("holes", who="a")
        self.assertEqual((len(r["floating"]), r["not_listed"]), (40, {"floating": 3}))

    @unittest.skipUnless(Image, "needs Pillow")
    def test_holes_are_searched_one_at_a_time(self):
        self.scene()
        at_once, most, run = [], [], ai.share.run

        def watched(workers, work, *args, **more):
            if work is not ai.holes.wrong:
                return run(workers, work, *args, **more)
            at_once.append(1)
            most.append(len(at_once))
            time.sleep(.2)
            at_once.pop()
            return run(workers, work, *args, **more)
        with unittest.mock.patch.object(ai.share, "run", watched), ThreadPoolExecutor(3) as several:
            told = list(several.map(lambda who: self.tool("holes", who=who), "abc"))
        self.assertEqual(most, [1, 1, 1], told)

    def test_a_photo_is_found_by_a_part_of_its_long_name(self):
        L = [{"id": n, "name": f"2026-05-01 {n}.jpg"} for n in ("pond and shed", "gate")]
        for what in ("photo", "placed photo"):
            self.assertIs(ai._find(L, "and shed.jpg", what), L[0])
            self.assertRaises(ValueError, ai._find, L, "2026-05-01", what)

    def test_what_rests_on_nothing_is_told_with_the_gap_below(self):
        from photo_to_plan import holes
        box = lambda x, z, h=.2, w=.2: [f for a, b in ((z, z), (z + h, z + h)) for f in (((x, 0, a), (x + w, 0, a), (x + w, w, b)), ((x, 0, a), (x + w, w, b), (x, w, b)))] + [((x, 0, z), (x + w, 0, z), (x, 0, z + h)), ((x + w, w, z), (x, w, z), (x + w, w, z + h))]
        thing = lambda name, *L: {"name": name, "told": {"id": name}, "painted": [{"triangles": [t for b in L for t in b]}]}
        parts = [{"name": "ground", "told": {"does": "land"}, "triangles": [((-9, -9, 0), (9, -9, 0), (0, 9, 0))]}, thing("lies", box(0, .01)), thing("sunk", box(1, -.1)), thing("hangs", box(2, .3)),
                 thing("on it", box(0, .21)), thing("shelf", box(1.2, .05, .04)), thing("two stones", box(3, 0), box(3.5, .08)), thing("pair in the air", box(4, .5), box(4.21, .5))]
        told = [(o["thing"], o["gap_cm"], o["above"]) for o in holes.floats(*holes.pieces_of(parts))]
        self.assertEqual(told, [("pair in the air", 50, "ground"), ("pair in the air", 50, "ground"), ("hangs", 30, "ground"), ("two stones", 8, "ground")])
        self.assertEqual([(o["thing"], o.get("pieces")) for o in holes.by_thing(holes.floats(*holes.pieces_of(parts)))], [("pair in the air", 2), ("hangs", None), ("two stones", None)])
        arm = [thing("far arm", box(-2.42, .5)), thing("arm", box(-2.21, .5)), thing("post", box(-2, 0, .9))]  # the first is held by the last, through another
        for L in (arm, arm[::-1]):
            self.assertEqual([o["thing"] for o in holes.floats(*holes.pieces_of([parts[0], *L]))], [])
        self.assertEqual([o["thing"] for o in holes.floats(*holes.pieces_of([parts[0], *arm[:2]]))], ["far arm", "arm"])
        zone = [(1.8, -1), (2.5, -1), (2.5, 1), (1.8, 1)]
        self.assertEqual([o["thing"] for o in holes.floats(*holes.pieces_of(parts, zone), zone)], ["hangs"])

    def test_what_is_under_the_ground_and_what_goes_into_another_thing_are_told(self):
        from photo_to_plan import holes

        def box(x, z, w=.4, h=.4):
            a, b, c, d, A, B, C, D = [(X, Y, Z) for Z in (z, z + h) for X, Y in ((x, 0), (x + w, 0), (x + w, .4), (x, .4))]
            return [t for p, q, r, s in ((a, b, c, d), (A, B, C, D), (a, b, B, A), (b, c, C, B), (c, d, D, C), (d, a, A, D)) for t in ((p, q, r), (p, r, s))]
        thing = lambda name, *L, look="stone", does="closed": {"name": name, "told": {"id": name, "does": does}, "painted": [{"look": look, "triangles": [t for b in L for t in b]}]}
        sheet = lambda name, z, look, **told: {"name": name, "look": look, "told": {"id": name, "does": "ground", **told}, "triangles": [((-9, -9, z), (90, -9, z), (-9, 90, z))]}
        parts = [sheet("ground", 0, "paper"), sheet("lawn", .1, "grass"), sheet("pond", 2, "water"), sheet("not read", 2, "wood", state="missing"),
                 thing("half sunk", box(0, -.1)), thing("deep", box(1, -.2)), thing("gone", box(2, -.5)), thing("two stones", box(3, .1), box(3.5, -.25)), thing("thin slab", box(4, .06, h=.04)),
                 thing("block", box(10, .1)), thing("in it", box(10.3, .1)), thing("beside it", box(9.6, .1)), thing("on it", box(10, .5)), thing("set in it", box(9.96, .5, .06)),
                 thing("post", box(20, .1), box(20.2, .1)), thing("bush", box(20.1, .1), look="leaves"), thing("shed", box(20.1, .1), does="enclosed")]
        kept = holes.pieces_of(parts)
        self.assertEqual([(o["thing"], o["deep_cm"], o["hidden_percent"], o["under"]) for o in holes.buried(*kept)], [("gone", 60, 100, "lawn"), ("two stones", 35, 87, "lawn"), ("deep", 30, 75, "lawn")])
        self.assertEqual([({o["thing"], o["into"]}, o["deep_cm"]) for o in holes.crossing(kept[0])], [({"block", "in it"}, 10)])
        zone = [(1.8, -1), (2.8, -1), (2.8, 1), (1.8, 1)]
        kept = holes.pieces_of(parts, zone)
        self.assertEqual(([o["thing"] for o in holes.buried(*kept, zone)], holes.crossing(kept[0], zone)), (["gone"], []))

    def test_only_what_changed_is_searched_again_for_what_is_wrong(self):
        from photo_to_plan import beside, holes
        box = lambda x, z, h=.2, w=.2: [f for a, b in ((z, z), (z + h, z + h)) for f in (((x, 0, a), (x + w, 0, a), (x + w, w, b)), ((x, 0, a), (x + w, w, b), (x, w, b)))] + [((x, 0, z), (x + w, 0, z), (x, 0, z + h)), ((x + w, w, z), (x, w, z), (x + w, w, z + h))]
        thing = lambda name, *L: {"name": name, "told": {"id": name, "does": "closed"}, "painted": [{"look": "stone", "triangles": [t for b in L for t in b]}]}
        ground = {"name": "ground", "look": "paper", "told": {"does": "land"}, "triangles": [((-90, -9, 0), (90, -9, 0), (0, 90, 0))]}

        def found(L, zone=None):
            parts = [{"told": o["told"], "ends": beside.ends([p for q in o.get("painted", [o]) for t in q["triangles"] for p in t]), "packed": pickle.dumps(o)} for o in L]
            opened = []
            with unittest.mock.patch.object(holes.pickle, "loads", lambda b, loads=pickle.loads: opened.append(o := loads(b)) or o):
                return holes.wrong({"elements": []}, parts, zone, [[0, 0]]), {o.get("name") for o in opened} - {"ground", None}
        alone = lambda *asked: (holes._kept.clear(), found(*asked)[0])[1]
        first = [ground, thing("held", box(-2.21, .5)), thing("post", box(-2, 0, .9)), thing("block", box(1, 0)), thing("in it", box(1.1, .05)), thing("far", box(9, .4)), thing("sunk", box(20, -.15))]
        moved = [thing("post", box(-1.5, 0, .9)) if o["name"] == "post" else o for o in first]
        zone = [[-3, -1], [2, -1], [2, 1], [-3, 1]]
        self.assertEqual([[o["thing"] for o in alone(L)[1]["floating"]] for L in (first, moved)], [["far"], ["held", "far"]])
        self.assertEqual([len(alone(first)[1][k]) for k in ("crossing", "buried")], [1, 1])
        asked = [(first, None), (first, None), (moved, None), (moved[:1] + moved[:0:-1], None), (first, zone), (moved, zone), (first, None)]
        by_itself = [alone(*q) for q in asked]
        holes._kept.clear()
        got = [found(*q) for q in asked]
        self.assertEqual([r for r, _ in got], by_itself)
        self.assertEqual([names for _, names in got[1:3]], [set(), {"held", "post"}])
        with unittest.mock.patch.object(holes, "KEPT", 3):
            self.assertEqual([found(*q)[0] for q in asked], by_itself)
            self.assertEqual(len(holes._kept), 3)

    def test_what_is_drawn_takes_another_name_and_keeps_the_rest(self):
        self.scene()
        box = lambda x: [{"plan": p} for p in ([x, 2], [x + 1, 2], [x + 1, 3], [x, 3])]
        self.tool("draw", things=[{"name": n, "does": "closed", "colour": "#445566", "points": box(x)} for n, x in (("elm", 2), ("oak", 5))])
        read = lambda: {e["id"]: e for e in json.loads(Path(self.file).read_text(encoding="utf-8"))["elements"] if e["name"] in ("elm", "oak")}
        was = read()
        self.tool("raise", things=[{"thing": "elm", "height_m": 4}])
        r = self.tool("draw", things=[{"name": i, "rename": "oak" if e["name"] == "elm" else "elm"} for i, e in was.items()] + [{"name": "ash", "rename": "fir"}])  # one for the other, by their identifiers
        self.assertIn("not drawn yet", r["refused"][0]["why"])
        self.assertEqual(read(), {i: {**e, "name": "oak" if e["name"] == "elm" else "elm"} for i, e in was.items()})
        self.assertEqual([o["id"] for o in ai.solid_ai.solid.load(self.file)], [i for i, e in was.items() if e["name"] == "elm"])

    def test_a_ground_that_comes_apart_is_a_slit_but_not_where_a_wall_holds_it(self):
        from photo_to_plan import holes
        flat = [((0, 0, 0), (4, 0, 0), (4, 4, 0)), ((0, 0, 0), (4, 4, 0), (0, 4, 0)), ((4, 0, .1), (8, 0, 0), (4, 4, 0))]
        parts, wall = [{"name": "ground", "told": {"does": "land"}, "triangles": flat}], {"name": "w", "does": "line", "look": "stone", "shape": {"form": "points", "points": [[4, 0], [4, 4]]}}
        self.assertEqual([(o["place"], o["high_m"]) for o in holes.slits({"elements": []}, parts)], [([4, 0], .1)])
        self.assertEqual(holes.slits({"elements": [wall]}, parts), [])


    def test_what_the_page_shows_paler_is_told_and_things_of_one_name_have_their_identifier(self):
        from photo_to_plan import solid
        self.scene()
        self.tool("adjust")
        box = lambda x, y: [{"plan": p} for p in ([x, y], [x + 1, y], [x + 1, y + 1], [x, y + 1])]
        self.tool("draw", things=[{"name": n, "does": "closed", "points": box(x, 8)} for n, x in (("Pile", 8), ("Heap", 11))])
        s = site.load(self.file)
        a, b = (e["id"] for e in s["elements"])
        site.save(self.file, {**s, "elements": [{**e, "name": "Pile"} for e in s["elements"]]})
        solid.save(self.file, [{"id": a, "form": "flat", "reads": [{"what": "top", "metres": 1}]}, {"id": b, "form": "flat", "reads": [{"what": "top", "metres": 1, "sure_m": .9}]}])
        r = self.tool("beside", things=[b])
        self.assertEqual((r["paler_in_the_page"], "next" in r), (["Pile"], False))
        r = self.tool("status", list=["to_check"])["to_check"]
        self.assertEqual((r["left_to_check"], r["of_one_name"]), ([a, b], {a: "Pile", b: "Pile"}))
        self.assertNotIn("paler_in_the_page", self.tool("beside", things=[a], without=[b]))
        self.assertEqual(ai._find([{"id": "1", "name": "2026-05-01_pond-and-shed"}, {"id": "2", "name": "2026-05-01_pond"}], "pond-and-shed", "photo")["id"], "1")
        self.assertRaises(ValueError, ai._find, [{"id": "1", "name": "2026-05-01_pond-and-shed"}, {"id": "2", "name": "2026-05-01_ponds"}], "2026-05", "photo")

    def test_a_thing_is_checked_once_seen_beside_its_photo_and_until_it_changes(self):
        self.scene()
        self.tool("adjust")
        box = lambda x, y: [{"plan": p} for p in ([x, y], [x + 1, y], [x + 1, y + 1], [x, y + 1])]
        count = lambda k=None: (lambda c: c["zones"][k] if k else c["all"])(json.loads(self.call("GET", "/api/live")[1])["checked"])
        self.tool("draw", who="chief", things=[{"name": "Near", "does": "closed", "points": box(8, 8)}, {"name": "Far", "does": "closed", "points": box(14, 14)}])
        self.tool("raise", who="chief", things=[{"thing": k, "height_m": 1} for k in ("Near", "Far")])
        self.tool("zones", who="chief", set=[{"who": "trees", "zone": [[7, 7], [10, 7], [10, 10], [7, 10]]}])
        self.assertIn("no picture has shown it", self.tool("beside", who="trees", alike=["Near"])[1])
        r = self.tool("beside", who="trees")
        self.assertIn("Near", r["shows"])
        self.assertTrue(self.pictures)
        self.assertEqual((r["drawn"], r["next"]), (1, ["Near"]))
        photo = r["photo"]
        self.assertEqual(self.tool("beside", who="chief", photo=photo)["only_small_here"], ["Far"])
        self.assertIn("only seen small", self.tool("beside", who="chief", alike=["Far"])[1])
        self.assertIn("4 or fewer", self.tool("beside", who="chief", alike=["Far"] * 5)[1])
        self.tool("beside", who="chief", things=["Far"])
        self.assertNotIn("only_small_here", r)
        self.assertEqual(self.tool("beside", who="chief", photo=photo)["only_small_here"], ["Far"])  # in the whole photo
        self.assertNotIn("Near", self.tool("beside", who="chief", photo=photo, without=["Near"])["shows"])
        self.assertIn("Near", self.tool("beside", who="chief", photo=photo, without=["Far"])["shows"])
        self.assertRegex(self.tool("beside", who="trees", alike=["Far"])[1], r"Far: outside the zone of trees: \[.*\] by [\d.]+ m.*chief can do it")
        self.assertIn("has a zone", self.tool("beside", who="nobody", alike=["Near"])[1])
        self.assertEqual(count()["alike"], 0)  # nothing was kept
        r = self.tool("beside", who="trees", alike=["Far", "Near"])
        self.assertEqual(([o["name"] for o in r["refused"]], r["left_to_check"]), (["Far"], 0))  # one that is wrong does not undo the others
        self.assertIn(photo, r["kept_seen_in"]["Near"])
        self.assertEqual((count("trees")["left"], count()["left"]), (0, 1))
        self.tool("draw", who="chief", things=[{"name": "Far", "note": {"is": "supposed", "why": "behind the hedge"}}])
        r = self.tool("status", who="chief", list=["to_check"])["to_check"]
        self.assertEqual((r["left_to_check"], r["supposed"], count()["left"], count()["supposed"]), ([], {"Far": "behind the hedge"}, 0, 1))
        self.assertEqual(self.tool("erase", who="chief", steps=True)["steps"][0]["changed"], ["Far"])
        self.tool("draw", who="chief", things=[{"name": "Far", "note": {"is": "none"}}])
        self.assertEqual(count()["left"], 1)
        self.tool("draw", who="trees", things=[{"name": "Near", "note": {"is": "again", "why": "seen from too far"}}])
        self.assertEqual(count("trees")["left"], 1)
        self.assertIn("take the note off", self.tool("beside", who="trees", alike=["Near"])[1])
        self.tool("draw", who="trees", things=[{"name": "Near", "note": {"is": "none"}}])
        self.assertEqual(count("trees")["left"], 0)
        self.tool("raise", who="trees", things=[{"thing": "Near", "height_m": 1.5}])
        self.assertEqual(count("trees")["left"], 1)
        self.tool("beside", who="trees", things=["Near"])
        seen = json.loads(Path(photos.folder(self.file), "shown.json").read_text(encoding="utf-8"))  # in a file: the program may start again
        near = next(e["id"] for e in site.load(self.file)["elements"] if e["name"] == "Near")
        self.assertNotEqual(seen["trees"][near], seen["chief"][near])
        self.assertIn("shown it to you since", self.tool("beside", who="chief", alike=["Near"])[1])  # another AI saw it, not this one
        self.tool("raise", who="trees", things=[{"thing": "Near", "height_m": 1.4}])
        self.assertIn("since it was last changed", self.tool("beside", who="trees", alike=["Near"])[1])
        s = site.load(self.file)
        os.makedirs(folder := os.path.join(photos.folder(self.file), "plans"))
        site.save(os.path.join(folder, "summer.json"), {**s, "elements": [{**e, "name": "Pool"} if e["name"] == "Near" else e for e in s["elements"]]})
        self.assertTrue(self.file)  # what was written by hand is taken in
        self.assertIn("Pool", self.tool("beside", who="trees", plan="summer", photo=photo)["shows"])
        self.assertIn("since it was last changed", self.tool("beside", who="trees", alike=["Near"])[1])  # that was not the plan itself
        self.assertIn("there is summer", self.tool("beside", who="trees", plan="winter", photo=photo)[1])

    def test_the_parts_of_photos_nobody_compared_closely_are_told(self):
        self.scene()
        self.tool("adjust")
        ask = lambda **k: self.tool("status", list=["never_compared"], **k)["never_compared"]
        share = lambda r, n: int(r["photos"].get(n, "0 %").split()[0])
        self.tool("draw", things=[{"name": "Box", "does": "closed", "points": [{"plan": p} for p in ([8, 8], [9, 8], [9, 9], [8, 9])]}])
        r = ask()
        q = r["largest"][0]
        self.assertEqual(share(r, q["photo"]), 100)
        self.tool("beside", photo=q["photo"])  # the whole photo: from too far
        self.assertEqual(ask(), r)
        self.tool("beside", **q)
        after = ask()
        self.assertLess(share(after, q["photo"]), 100)
        self.assertNotIn(q, after["largest"])
        q = next(p for p in after["largest"] if p["photo"] == q["photo"])
        self.tool("beside", **q, off_subject=True)
        less = ask()
        self.assertIn(q["photo"], less["off_subject"])
        self.assertNotIn(q, less["largest"])
        self.assertIn("goes with photo, centre", self.tool("beside", photo=q["photo"], off_subject=True)[1])
        P = photos.load(self.file)
        photos.save(self.file, [{**c, "x": c["x"] + (.1 if c["name"] == q["photo"] else 0)} for c in P])  # an adjustment moves it a little
        self.assertEqual(share(ask(), q["photo"]), share(less, q["photo"]))
        photos.save(self.file, [{**c, "x": c["x"] + (1 if c["name"] == q["photo"] else 0)} for c in P])
        self.assertEqual(share(ask(), q["photo"]), 100)
        self.tool("zones", who="chief", set=[{"who": "corner", "zone": [[0, 0], [2, 0], [2, 2], [0, 2]]}])
        self.assertLess(ask(who="corner")["parts"], ask(who="chief")["parts"])

    def test_a_change_is_shown_beside_its_photo_in_the_same_answer(self):
        self.scene()
        self.tool("adjust")
        photo = next(c["name"] for c in photos.load(self.file) if photos.laid(c))
        thing = {"name": "Box", "does": "closed", "points": [{"plan": p} for p in ([8, 8], [9, 8], [9, 9], [8, 9])]}
        self.assertIn("`beside`", self.tool("draw", things=[thing])["next_time"])
        self.assertNotIn("next_time", self.tool("draw", things=[thing], beside={"photo": photo}))
        self.assertTrue(self.pictures)
        out = json.loads(self.call("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "raise", "arguments": {"things": [{"thing": "Box", "height_m": 1}], "beside": {"photo": "none such"}}}})[1])["result"]
        self.assertFalse(out.get("isError"))
        self.assertIn("is kept, only this view failed", out["content"][-1]["text"])
        out = self.call("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "draw", "arguments": {"things": [thing], "beside": {"wide": 200}}}})[1]
        self.assertIn("photo missing", out.decode())

    def test_several_photos_are_shown_beside_the_3d_in_one_call(self):
        self.scene()
        self.tool("adjust")
        self.tool("draw", things=[{"name": "Box", "does": "closed", "tall_m": 1, "points": [{"plan": p} for p in ([8, 8], [9, 8], [9, 9], [8, 9])]}])
        names = [c["name"] for c in photos.load(self.file) if photos.laid(c)][:2]
        alone = []
        for n in names:
            self.tool("beside", photo=n)
            alone += [im.tobytes() for im in self.pictures]
        r = self.tool("beside", views=[{"photo": n} for n in names])
        self.assertEqual([im.tobytes() for im in self.pictures], alone)
        self.assertEqual(r["photo"], names[0])
        self.assertIn("no photo none such", self.tool("beside", views=[{"photo": names[0]}, {"photo": "none such"}])[1])
        self.assertIn("views go alone", self.tool("beside", views=[{"photo": names[0]}], photo=names[1])[1])

    def test_a_thing_no_photo_shows_is_told_until_one_more_is_placed(self):
        self.scene()
        self.tool("adjust")
        self.tool("draw", things=[{"name": "Lost", "does": "closed", "points": [{"plan": p} for p in ([8, 8], [9, 8], [9, 9])]}])
        self.tool("raise", things=[{"thing": "Lost", "height_m": 1}])
        with unittest.mock.patch.object(ai.solid_ai, "_framed", return_value=[]):
            r = self.tool("beside", things=["Lost"])
        self.assertEqual((r["in_no_photo"], r["left_to_check"]), (["Lost"], 0))
        with unittest.mock.patch.object(ai.solid_ai, "_laid", return_value=99):
            self.assertEqual(self.tool("beside", things=["Lost"])["in_no_photo"], [])
        with unittest.mock.patch.object(ai.solid_ai, "_framed", return_value=[]):
            self.tool("beside", things=["Lost"])
            self.assertTrue(any("Lost" in self.tool("beside", photo=c["name"]).get("shows", []) for c in photos.load(self.file) if photos.laid(c)))
            r = self.tool("beside")  # a photo shows it after all: it is to be checked, in that one
            self.assertEqual((r["in_no_photo"], r["next"]), ([], ["Lost"]))
            self.assertIn("Lost", self.tool("beside", photo=r["photo"])["shows"])
            self.assertEqual(self.tool("beside", alike=["Lost"])["left_to_check"], 0)

    def test_a_point_in_the_air_is_measured_from_two_sides(self):
        self.scene()
        self.tool("adjust")
        P = [c for c in photos.load(self.file) if photos.laid(c)]
        at = lambda x, y, z: [{"photo": c["name"], "image": uv} for c in P if (uv := photos.eye(c).project(x, y, z)) and all(0 < v < w for v, w in zip(uv, c["image"]))]
        top = at(10, 10, 2)
        self.assertGreater(len(top), 1)
        r = self.tool("measure", a={"clicks": top})
        self.assertAlmostEqual(r["a"]["above_ground_m"], 2, delta=.05)
        r = self.tool("measure", a={"plan": [10, 10]}, b={"clicks": at(11, 10, 2)})
        self.assertAlmostEqual(r["up_m"], 2, delta=.05)
        self.assertAlmostEqual(r["level_m"], 1, delta=.05)
        self.assertIn("one side only", self.tool("measure", a={"clicks": [top[0], top[0]]})[1])
        self.assertIn("doubtful", self.tool("measure", a={"clicks": [{**top[0], "image": [top[0]["image"][0] + 150, top[0]["image"][1]]}, *top[1:]]}))

    def test_one_photo_places_a_point_whose_height_is_known(self):
        self.scene()
        self.tool("adjust")
        c = next(c for c in photos.load(self.file) if c["id"] == "south")
        click = lambda x, y, z, **k: {"photo": "south", "image": photos.eye(c).project(x, y, z), **k}
        for z in (1, 2.5):  # below the photo, then above it
            r = self.tool("measure", a=click(10, 10, z, up_m=z))["a"]
            self.assertLess(math.dist(r["at"], (10, 10)), .05)
            self.assertEqual(r["above_ground_m"], z)
        self.assertAlmostEqual(self.tool("measure", a={"plan": [10, 10]}, b=click(10, 10, 1, up_m=1))["up_m"], 1, delta=.01)
        self.assertIn("never comes to 1 m", self.tool("measure", a=click(10, 10, 2.5, up_m=1))[1])
        if Image:
            r = self.tool("above", at={"plan": [10, 10], "up_m": 1}, wide_m=4)
            self.assertEqual((r["middle"], r["up_m"]), ([10, 10], 1))
        self.tool("draw", things=[{"name": "deck", "does": "closed", "points": [click(x, y, 1, up_m=1) for x, y in ((9, 9), (11, 9), (11, 11), (9, 11))]}])
        P = json.loads(self.call("GET", "/api/site")[1])["site"]["elements"][-1]["shape"]["points"]
        self.assertTrue(all(math.dist(p, q) < .1 for p, q in zip(P, ((9, 9), (11, 9), (11, 11), (9, 11)))), P)

    def test_one_photo_is_placed_and_nothing_else_moves(self):
        self.scene()
        self.tool("adjust")
        P, marks = photos.load(self.file), net.load(self.file)
        true = next(c for c in P if c["id"] == "south")
        photos.save(self.file, [{k: v for k, v in c.items() if k not in photos.FOUND} if c is true else c for c in P])
        r = self.tool("adjust", only=["south"])
        self.assertEqual((r["kept"], r["placed"], r["doubtful"]), (True, ["south"], []))
        now = photos.load(self.file)
        south = next(c for c in now if c["id"] == "south")
        self.assertLess(math.dist((south["x"], south["y"]), (true["x"], true["y"])), .1)
        self.assertEqual(([c for c in now if c is not south], net.load(self.file)), ([c for c in P if c is not true], marks))
        south["marks"][0]["image"][0] += 200
        photos.save(self.file, now)
        r = self.tool("adjust", only=["south"])
        self.assertEqual((r["kept"], photos.load(self.file)), (False, now))
        self.assertIn("no photo nowhere", self.tool("adjust", only=["nowhere"])[1])

    def test_a_thing_is_put_in_one_go(self):
        self.scene()
        self.tool("make_model", name="bench", parts=[{"box": [2, .5, .4]}])
        self.tool("make_model", name="frog", parts=[{"box": [.3, .2, .2], "look": "stone"}])
        put = lambda *L: self.tool("draw", things=[*L])
        r = put({"name": "Bench", "thing": "bench", "middle": {"plan": [10, 10]}, "front_deg": 120}, {"name": "Frog", "thing": "frog", "middle": {"plan": [10.52, 10.3]}, "on": "Bench"})
        self.assertNotIn("refused", r)
        self.assertNotIsInstance(r, tuple, r)
        self.assertNotIn("no_height_yet", r)
        self.assertFalse([t for t in r["things"] if "model_not_as_made" in t])
        E = lambda: {e["name"]: e for e in site.load(self.file)["elements"]}
        S = lambda: {t["name"]: t for t in ai.solid_ai.solid.scene(self.file).things}
        self.assertEqual({k: E()["Bench"]["shape"][k] for k in ("x", "y", "length_m", "width_m", "angle_deg")}, {"x": 10, "y": 10, "length_m": 2, "width_m": .5, "angle_deg": 30})
        T = S()
        self.assertAlmostEqual(T["Bench"]["high_m"] - T["Bench"]["ground_m"], .4, delta=.01)
        self.assertAlmostEqual(T["Frog"]["under_m"], T["Bench"]["ground_m"] + .4, delta=.02)
        self.assertAlmostEqual(T["Frog"]["high_m"] - T["Frog"]["under_m"], .2, delta=.01)
        put({"name": "Bench", "tall_m": .6}, {"name": "Frog", "on": "Bench"})  # it follows, and stays as tall
        T = S()
        self.assertAlmostEqual(T["Frog"]["under_m"], T["Bench"]["ground_m"] + .6, delta=.02)
        self.assertAlmostEqual(T["Frog"]["high_m"] - T["Frog"]["under_m"], .2, delta=.01)
        self.assertNotIsInstance(r := put({"name": "Bench", "middle": {"plan": [9, 10]}}), tuple, r)  # moved, and nothing else
        self.assertEqual([E()["Bench"]["shape"][k] for k in ("x", "y", "length_m", "width_m", "angle_deg")], [9, 10, 2, .5, 30])
        self.assertAlmostEqual(S()["Bench"]["high_m"] - S()["Bench"]["ground_m"], .6, delta=.01)
        r = put({"name": "Short", "thing": "bench", "front_deg": 90, "points": [{"plan": q} for q in ([4, 4], [5, 4], [5, 4.5], [4, 4.5])]})
        self.assertEqual(r["things"][0]["model_not_as_made"]["times"], [.5, 1])
        was = Path(self.file).read_bytes()
        for t, said in (({"name": "A", "does": "closed", "middle": {"plan": [3, 3]}}, "size_m"), ({"name": "A", "thing": "frog", "middle": {"plan": [3, 3]}, "on": "Bench"}, "no top right under"),
                        ({"name": "A", "thing": "frog", "middle": {"plan": [3, 3]}, "on": "Nothing"}, "nothing drawn is called"), ({"name": "A", "does": "line", "middle": {"plan": [3, 3]}}, "middle goes")):
            self.assertIn(said, put(t)[1])
        self.assertEqual(Path(self.file).read_bytes(), was)
        r = put({"name": "Slab", "does": "ground", "middle": {"plan": [6, 6]}, "size_m": [3, 2], "front_deg": 107})["things"][0]
        self.assertEqual((r["sides_m"], r["angles_deg"]), ([3, 2, 3, 2], [90] * 4))
        put({"name": "Slab", "colour": "#aabbcc"}, {"name": "Slab", "middle": {"plan": [6, 6]}, "size_m": [4, 2]})  # its turn stays
        self.assertEqual([E()["Slab"]["shape"][k] for k in ("length_m", "width_m", "angle_deg")], [4, 2, 17])
        self.assertEqual(E()["Slab"]["front_deg"], 107)  # that of its paving, whatever else is changed
        import struct
        b = editor.model.glb(ai.solid_ai.solid.scene(self.file))
        self.assertEqual([m["extras"] for m in json.loads(b[20:20 + struct.unpack("<I", b[12:16])[0]])["materials"] if "extras" in m], [{"turn_deg": 17}])
        put({"name": "Slab", "front_deg": 40}, {"name": "Slab", "middle": {"plan": [6, 6]}, "size_m": [3, 2]})  # its paving turns, and its outline does not
        self.assertEqual((E()["Slab"]["front_deg"], [E()["Slab"]["shape"][k] for k in ("length_m", "width_m", "angle_deg")]), (40, [3, 2, 17]))
        put({"name": "Slab", "front_deg": 107})
        put({"name": "Tub", "does": "closed", "round": "circle", "width_m": 2, "points": [{"plan": [16, 6]}]}, {"name": "Tub", "middle": {"plan": [16, 7]}, "size_m": [1.5, 1.5]})
        self.assertEqual((E()["Tub"]["shape"]["form"], E()["Tub"]["shape"]["length_m"]), ("ellipse", 1.5))
        put({"name": "Tri", "does": "ground", "points": [{"plan": q} for q in ([14, 14], [16, 14], [15, 16])]})
        self.assertIn("instead of its 3 points", put({"name": "Tri", "middle": {"plan": [15, 15]}, "size_m": [1, 1]})["things"][0]["outline"])
        put(*({"name": n, "does": "ground", "points": [{"plan": [x + a, 1 + b]} for a, b in ((0, 0), (1, 0), (1, 1), (0, 1))]} for n, x in (("Twin", 12), ("Other", 14))))
        s = site.load(self.file)
        site.save(self.file, {**s, "elements": [{**e, "name": "Twin"} if e["name"] == "Other" else e for e in s["elements"]]})
        self.assertIn("2 things drawn are named Twin", put({"name": "Slab", "over": "Twin"})[1])
        r = put({"name": "Ell", "does": "ground", "points": [{"plan": q} for q in ([1, 1], [1, 3], [2, 3], [2, 2], [4, 2], [4, 1])]})["things"][0]
        self.assertEqual((r["sides_m"], r["angles_deg"]), ([2, 1, 1, 2, 1, 3], [90, 90, 90, 270, 90, 90]))
        r = self.tool("status", about=["Ell"])["about"][0]
        put({"name": "Ell", "look": "setts", "pieces": {"size_m": [.15, .14], "joint": "#222222"}}, {"name": "Ell", "pieces": {"joint_m": .01}})
        self.assertEqual(E()["Ell"]["pieces"], {"size_m": [.15, .14], "joint": "#222222", "joint_m": .01})
        put({"name": "Ell", "look": "grass"})  # another material has no such pieces
        self.assertNotIn("pieces", E()["Ell"])
        self.tool("make_model", name="grid", en="Grid", fr="Grille", parts=[{"box": [1, .1, 1], "look": "wood"}, {"box": [.1, .1, 1], "at": [.3, 0, 0], "look": "metal"}])
        made = put({"name": "Fence", "thing": "grid", "middle": {"plan": [16, 12]}, "tall_m": 1, "colour": "#204020"})
        self.assertEqual(made.get("colour") or {"Fence": made["things"][0]["colour"]}, {"Fence": {"given_to": ["wood"], "as_in_the_model": ["metal"]}})
        put({"name": "Fence", "colour": "none"})
        put({"name": "Shop", "does": "enclosed", "points": [{"plan": q} for q in ([15, 1], [18, 1], [18, 4], [15, 4])]})
        self.assertIn("panes", self.tool("raise", things=[{"thing": "Shop", "height_m": 3, "bars": [[16, 4]]}])[1])  # it has no wall of glass
        self.assertEqual((r["angles_deg"], "nothing" in r["ground_there"]["from"]), ([90, 90, 90, 270, 90, 90], True))
        r = self.tool("status", about=["Nobody", "Ell"])  # one wrong name does not keep the others
        self.assertEqual(([o["name"] for o in r["about"]], [o["name"] for o in r["refused"]]), (["Ell"], ["Nobody"]))
        ell = next(e["id"] for e in site.load(self.file)["elements"] if e["name"] == "Ell")
        self.assertEqual(self.tool("status", list=["drawn"])["drawn"]["ground"][ell], "Ell [2.3, 2.0]")
        self.tool("zones", who="b", set=[{"who": "b", "zone": [[15, 0], [20, 0], [20, 20], [15, 20]]}])
        r = self.tool("status", who="b", list=["drawn"])
        self.assertNotIn(ell, r["drawn"].get("ground", {}))
        self.assertGreater(r["out_of_your_zone"], 0)

    def test_a_line_in_the_air_is_followed_in_two_photos(self):
        self.scene()
        self.tool("adjust")
        P = [c for c in photos.load(self.file) if photos.laid(c)]
        trunk = lambda t: (10 + .8 * t * t, 10 + .3 * math.sin(3 * t), .1 + 2 * t)  # it leans more and more, and winds
        seen = lambda c, T: (lambda L: L if all(uv and 0 < uv[0] < c["image"][0] and 0 < uv[1] < c["image"][1] for uv in L) else None)([photos.eye(c).project(*trunk(t)) for t in T])
        two = [(c, T) for c in P for T in ([k / 9 for k in range(10)],) if seen(c, T)]
        self.assertGreater(len(two), 1)
        done = 0
        for (c, T), (d, _) in itertools.combinations(two, 2):
            other = [k / 7 for k in range(8)]  # not the same clicks, and from the other end
            r = self.tool("measure", line=[{"photo": c["name"], "points": seen(c, T)}, {"photo": d["name"], "points": seen(d, other)[::-1]}])
            if isinstance(r, tuple):
                self.assertIn("does not come together", r[1])
                continue
            if "doubtful" in r:
                continue
            done += 1
            self.assertGreater(len(r["line"]), 9)
            self.assertEqual(r["from_its_low_end"][0], [0, 0, 0])
            for q in r["line"]:
                t = (q["above_ground_m"] - .1) / 2
                self.assertLess(math.dist(q["at"], trunk(t)[:2]), .06)
        self.assertGreater(done, 0)
        c, T = two[0]
        self.assertIn("same side", self.tool("measure", line=[{"photo": c["name"], "points": seen(c, T)}] * 2)[1])
        self.assertIn("goes alone", self.tool("measure", a={"plan": [1, 1]}, line=[])[1])
        self.assertIn("a is missing", self.tool("measure")[1])

    def test_a_tool_that_fails_halfway_leaves_all_as_it_was(self):
        self.scene()
        self.tool("draw", who="chief", things=[{"name": k, "does": "closed", "points": [{"plan": p} for p in ([x, 1], [x + 1, 1], [x + 1, 2])]} for k, x in (("Near", 1), ("Far", 15))])
        self.tool("zones", who="chief", set=[{"who": "trees", "zone": [[0, 0], [10, 0], [10, 10], [0, 10]]}])
        was, real, n = Path(self.file).read_bytes(), ai._drawn, []

        def fails(*a, **k):  # once both were found, and the first is gone
            n.append(1)
            if len(n) == 4:
                raise ValueError("no more")
            return real(*a, **k)
        with unittest.mock.patch.object(ai, "_drawn", fails):
            self.assertIn("no more", self.tool("erase", who="trees", names=["Far", "Near"])[1])
        self.assertEqual(Path(self.file).read_bytes(), was)
        with unittest.mock.patch.object(ai, "_outside_zone", side_effect=KeyError("unreadable")):  # going back too, when it cannot be checked
            self.tool("erase", who="trees", back_to=1, everyone=True)
        self.assertEqual(Path(self.file).read_bytes(), was)

    def test_an_ai_takes_the_place_of_one_that_was_stopped(self):
        self.scene()
        draw = lambda who: self.tool("draw", who=who, things=[{"name": "Bed", "does": "closed", "points": [{"plan": p} for p in ([1, 1], [2, 1], [2, 2])]}])
        zones = lambda: json.loads(self.call("GET", "/api/live")[1])["zones"]
        small = [[0, 0], [5, 0], [5, 5], [0, 5]]
        self.tool("zones", who="first", set=[{"who": "trees", "zone": small}])  # alone: it has the whole plan, and shares it
        self.assertEqual(zones(), {"first": None, "trees": small})
        self.assertIn("has no zone yet", draw("late")[1])
        self.assertIn("marks", self.tool("status", who="late"))  # it can look
        draw("trees")
        with unittest.mock.patch.object(ai, "STARTED", 0):
            self.srv.RequestHandlerClass.acts[:] = [a for a in self.srv.RequestHandlerClass.acts if a.get("who") != "first"]  # stopped long ago
            self.assertEqual(json.loads(self.call("GET", "/api/live")[1])["free"], ["first"])
            self.assertIn("things", draw("late"))
            self.assertEqual(zones(), {"trees": small, "late": None})  # the largest that is free
            self.srv.RequestHandlerClass.acts.clear()
            self.tool("zones", who="new", set=[{"who": "new", "zone": small}])  # nobody is there: it says its own zone
            self.assertEqual(zones(), {"new": small})

    def test_what_the_page_writes_while_a_tool_works_is_not_lost_in_silence(self):
        self.scene()
        real, on = net.adjust, []

        def meanwhile(*a, **k):  # the person clicks on the page during the calculation
            P = photos.load(self.file)
            if on:
                P[0].setdefault("unseen", []).append({"mark": on.pop()})
                self.assertEqual(self.call("PUT", "/api/photos", P)[0], 200)
            return real(*a, **k)
        with unittest.mock.patch.object(net, "adjust", meanwhile):
            for args in ({"tries": [{"without": ["south"]}]}, {}):
                on.append("s5" if args else "s6")
                r = self.tool("adjust", **args)
                self.assertEqual("undo" in r, not args)
                self.assertEqual(len(self.tool("erase", steps=True)["steps"]), 0 if args else 1)
        self.assertEqual(r["changed_meanwhile"], ["photos and clicks"])
        self.assertIn("s6", [u["mark"] for u in photos.load(self.file)[0]["unseen"]])  # what the page wrote stays, and what was worked out is written
        self.assertTrue(any("sure" in m for m in net.load(self.file)["marks"]))
        self.tool("erase", back_to=1, everyone=True)

        def lens_told(h, b):
            self.call("PUT", "/api/marks", {**net.load(self.file), "ties": []})
            photos.save(self.file, [{**c, "device": "phone"} for c in photos.load(self.file)])
            return [{}]
        with unittest.mock.patch.object(ai, "_lens", lens_told):
            n = int(self.tool("lens", photo="south")["undo"].split()[-1])
        self.assertIn("the marks", self.tool("erase", back_to=n, everyone=True)["also_undone"])

    @unittest.skipUnless(Image, "pictures need Pillow")
    def test_an_image_the_page_just_sent_outlives_going_back(self):
        self.scene()
        self.tool("known", marks=[{"mark": "s1", "plan": [7, 12]}])
        folder = Path(photos.folder(self.file))
        shutil.copy(folder / "south", folder / "photo-page")  # its list is not saved yet
        self.tool("erase", back_to=1)
        self.assertTrue((folder / "photo-page").exists())
        photos.save(self.file, [*photos.load(self.file), {"id": "photo-page", "name": "new", "image": [2000, 1500], "points": []}])
        self.tool("erase", back_to=1)
        self.assertTrue((folder / "photo-page").exists())  # the page added it: it is not undone with the work of the AI
        self.tool("erase", back_to=1, everyone=True)
        self.assertFalse(Path(photos.folder(self.file), "photo-page").exists())

    def test_a_size_is_the_same_in_any_order(self):
        self.scene()
        n = len(net.load(self.file)["ties"])
        for marks, metres in ((["p1", "p2"], 2.5), (["p2", "p1"], 3.5)):
            self.tool("known", sizes=[{"kind": "apart", "marks": marks, "metres": metres}])
        self.assertEqual([t["metres"] for t in net.load(self.file)["ties"] if t["kind"] == "apart"], [3.5])
        self.tool("known", sizes=[{"kind": "apart", "marks": ["p1", "p2"], "remove": True}])
        self.assertEqual(len(net.load(self.file)["ties"]), n)

    def test_a_row_clicked_one_too_far_is_renamed_at_once(self):
        self.scene()
        at = lambda k="south": {(p["mark"], p.get("at")): p["image"] for c in photos.load(self.file) if c["id"] == k for p in c["marks"]}
        old, west = at(), at("west")
        shift = [{"photo": "south", "mark": a, "is": b} for a, b in (("p1", "p2"), ("p2", "p3"), ("p3", "p4"))]
        self.assertIn("already clicked", self.tool("click", clicks=shift)[1])  # p4 still has its own
        self.assertIn("without image", self.tool("click", clicks=[{**shift[0], "image": [5, 5]}])[1])
        self.assertIn("not clicked", self.tool("click", clicks=[{"photo": "south", "mark": "p1", "is": "p9"}] * 2)[1])
        self.assertEqual(at(), old)
        r = self.tool("click", clicks=[*shift, {"photo": "south", "mark": "p4", "is": "Gate post"}, {"photo": "south", "mark": "p1", "image": [44, 900]}])["clicks"]
        self.assertEqual([(o["mark"], o.get("was"), o.get("new", False)) for o in r], [("p2", "p1", False), ("p3", "p2", False), ("p4", "p3", False), ("Gate post", "p4", True), ("p1", None, False)])
        now, gate = at(), next(m["id"] for m in net.load(self.file)["marks"] if m["name"] == "Gate post")
        for how in (None, "top"):
            for a, b in (("p1", "p2"), ("p2", "p3"), ("p3", "p4"), ("p4", gate)):
                self.assertEqual(now.get((b, how)), old.get((a, how)))
        self.assertEqual((now["p1", None], at("west")), ([44, 900], west))
        self.tool("click", photo="south", clicks=[{"mark": "p2", "is": "p3"}, {"mark": "p3", "is": "p2"}])
        self.assertEqual((at()["p2", None], at()["p3", None]), (now["p3", None], now["p2", None]))

    def test_a_mark_taken_off_leaves_no_click_behind(self):
        self.scene()
        r = self.tool("click", photo="west", clicks=[{"mark": "p1", "remove": True}, {"mark": "p2", "at": "top", "remove": True}])["clicks"]
        self.assertEqual(r[0]["removed"], ["foot", "top"])
        west = next(c for c in photos.load(self.file) if c["id"] == "west")["marks"]
        self.assertEqual([(p["mark"], p.get("at")) for p in west if p["mark"] in ("p1", "p2")], [("p2", None)])

    def test_a_size_outlives_one_of_its_marks(self):
        self.scene()
        row = {"kind": "line", "marks": ["p1", "p2", "p3", "p4"], "even": True}
        net.save(self.file, {**net.load(self.file), "ties": [{"kind": "tall", "marks": list(POSTS), "metres": 1.8}, row, {"kind": "apart", "marks": ["p3", "p4"], "metres": 2.5}]})
        r = self.tool("erase", name="p4")
        self.assertEqual(r["sizes_gone_with_it"], [{"kind": "apart", "marks": ["p3", "p4"], "metres": 2.5}])
        self.assertEqual(net.load(self.file)["ties"], [{"kind": "tall", "marks": ["p1", "p2", "p3"], "metres": 1.8}, {**row, "marks": ["p1", "p2", "p3"]}])
        self.assertIsNone(ai._shrunk({**row, "marks": ["p1", "p2", "p3"]}, {"p2"}))
        self.assertNotIn("even", ai._shrunk(row, {"p2"}))
        self.assertNotIn("sizes_gone_with_it", self.tool("erase", name="s6"))

    def test_a_request_that_means_nothing_is_answered(self):
        self.scene()
        ask = lambda **p: self.call("POST", "/mcp", {"id": 1, "method": "tools/call", "params": p})
        self.assertIn("error", json.loads(ask(name=["look"])[1]))
        self.assertEqual(ask(name="look", arguments={"photo": "\ud800"})[0], 400)
        self.assertIn("too large", self.tool("look", photo="south", centre=[1e300, 5])[1])
        for path in ("/mcp", "/api/adjust")[bool(os.environ.get("PLAN_SERVER")):]:  # the other server has no tools at this address
            r = urllib.request.Request(f"http://127.0.0.1:{self.srv.server_port}{path}", b"null", {"Content-Type": "application/json"})
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(r)
            self.assertEqual(e.exception.code, 400)
            e.exception.close()
        self.assertEqual(self.call("PUT", "/api/photo/steps", {}, {"Content-Type": "image/png"})[0], 400)

    def test_a_round_thing_is_drawn_from_its_middle_and_a_size_that_is_wrong_is_told(self):
        self.scene()
        self.tool("known", sizes=[{"kind": "apart", "marks": ["p1", "p2"], "metres": 3.2, "sure_m": .01}])
        t, = self.tool("adjust", anyway=True)["known_contradicted"]
        self.assertEqual((t["marks"], t["metres"]), (["p1", "p2"], 3.2))
        self.assertLess(abs(t["found_m"] - 2.5), .1)
        r, = self.tool("draw", things=[{"name": "Well", "does": "go_around", "round": "circle", "width_m": 1.2, "points": [{"plan": [6, 7]}]}])["things"]
        self.assertEqual(r["round"], {"x": 6, "y": 7, "length_m": 1.2, "width_m": 1.2, "angle_deg": 0})
        self.assertIn("three for a circle", self.tool("draw", things=[{"name": "Pond", "does": "go_around", "round": "circle", "points": [{"plan": [6, 7]}]}])[1])

    def test_a_ground_follows_the_edge_of_another_and_goes_over_or_under_it(self):
        self.scene()
        at = lambda *P: [{"plan": list(p)} if isinstance(p, tuple) else {"along": p} for p in P]
        put = lambda name, *P, **k: self.tool("draw", things=[{"name": name, "does": "ground", "look": "grass", **({"points": at(*P)} if P else {}), **k}])
        put("lawn", (2, 2), (10, 2), (10, 6), (6, 7), (2, 6))
        put("path", (10.1, 6.1), "lawn", (1.9, 6), (2, 9), (10, 9))
        E = lambda: {e["name"]: e["shape"]["points"] for e in json.loads(self.call("GET", "/api/site")[1])["site"]["elements"]}
        self.assertEqual(E()["path"], [[10, 6], [6, 7], [2, 6], [2, 9], [10, 9]])
        self.assertEqual(list(E()), ["lawn", "path"])
        put("path", under="lawn")
        self.assertEqual(list(E()), ["path", "lawn"])
        put("path", under="lawn")
        put("path", over="lawn")
        self.assertEqual(list(E()), ["lawn", "path"])
        self.assertIn("between two grounds", put("path", over="wall")[1])
        self.assertIn("between two points", put("path", "lawn", "lawn", (2, 9))[1])
        self.assertIn("called wall", put("path", (1, 1), "wall", (2, 9))[1])

    def test_a_colour_that_goes_with_its_material_is_told(self):
        self.scene()
        put = lambda **k: self.tool("draw", things=[{"name": "path", "does": "ground", **k}])["things"][0].get("colour_taken_off", "")
        self.assertEqual(put(look="earth", colour="#604020", points=[{"plan": p} for p in ([1, 1], [3, 1], [3, 3])]), "")
        self.assertNotIn("grounds_in_usual_colour", self.tool("status"))
        self.assertIn("#604020", put(look="gravel"))
        self.assertEqual(self.tool("status")["grounds_in_usual_colour"], ["path"])

    def test_the_things_that_moved_are_named_the_farthest_first(self):
        plan = lambda **at: {"elements": [{"id": n, "name": n, "shape": {"form": "points", "points": [[x, 0], [x + 1, 0], [x, 1]]}} for n, x in at.items()]}
        self.assertEqual(ai._shifted(plan(a=1, b=1, c=1, gone=1), plan(a=1.004, b=1.2, c=4, new=1)), ["c 3.00 m", "b 0.20 m"])

    def test_a_rectangle_stays_one_and_a_crown_goes_with_its_trunk(self):
        site = json.loads(self.call("GET", "/api/site")[1])["site"]
        site["elements"] += [{"id": "bench", "name": "Bench", "does": "go_around", "look": "wood", "shape": {"form": "rectangle", "x": 10, "y": 10, "length_m": 2, "width_m": 1, "angle_deg": 0}},
                             {"id": "tree", "name": "Tree", "does": "go_around", "look": "leaves", "shape": {"form": "ellipse", "x": 5, "y": 5, "length_m": .4, "width_m": .4, "angle_deg": 0}, "crown": {"form": "ellipse", "x": 5.5, "y": 5, "length_m": 4, "width_m": 4, "angle_deg": 0}}]
        self.call("PUT", "/api/site", site)
        drawn = lambda: {e["id"]: e for e in json.loads(self.call("GET", "/api/site")[1])["site"]["elements"]}
        for turn, side in ((0, 1), (0, -1), (30, 1)):  # its corners told one way round, then the other
            c, n = math.cos(math.radians(turn)), math.sin(math.radians(turn))
            P = [[11 + a * 1.5 * c - b * side * .5 * n, 10 + a * 1.5 * n + b * side * .5 * c] for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            self.tool("draw", things=[{"name": "Bench", "does": "go_around", "points": [{"plan": p} for p in P]}])
            self.assertEqual(drawn()["bench"]["shape"], {"form": "rectangle", "x": 11, "y": 10, "length_m": 3, "width_m": 1, "angle_deg": turn})
        self.tool("draw", things=[{"name": "Bench", "does": "go_around", "points": [{"plan": p} for p in ([9, 9], [12, 9], [12, 11], [10, 11])]}])
        self.assertEqual(drawn()["bench"]["shape"]["form"], "points")
        self.tool("draw", things=[{"name": "Tree", "does": "go_around", "round": "circle", "width_m": .4, "points": [{"plan": [6, 7]}]}])
        self.assertEqual([drawn()["tree"]["crown"][k] for k in "xy"], [6.5, 7])

    def test_the_roof_of_a_building_that_goes_beyond_its_walls_is_part_of_it(self):
        walls, drawn = lambda x: [{"plan": [x + a, 10 + b]} for a, b in ((0, 0), (3, 0), (3, 2), (0, 2))], lambda: next(e for e in json.loads(self.call("GET", "/api/site")[1])["site"]["elements"] if e["name"] == "Shed")
        roof = [{"plan": p} for p in ([9, 9.5], [13.2, 9.5], [13.2, 12.5], [9, 12.5])]
        self.assertFalse(self.tool("draw", things=[{"name": "Shed", "does": "enclosed", "points": walls(10), "roof_to": roof}])[0])  # which form?
        self.assertFalse(self.tool("draw", things=[{"name": "Shed", "does": "covered", "points": walls(10), "roof_to": roof, "roof": "gable"}])[0])
        self.tool("draw", things=[{"name": "Shed", "does": "enclosed", "points": walls(10), "roof_to": roof, "roof": "gable"}])
        self.assertEqual(drawn()["roof"], {"form": "gable", "over": {"form": "rectangle", "x": 11.1, "y": 11, "length_m": 4.2, "width_m": 3, "angle_deg": 0}})
        self.tool("draw", things=[{"name": "Shed", "does": "enclosed", "points": walls(12)}])  # redrawn elsewhere, its roof goes with it
        self.assertEqual(drawn()["roof"]["over"]["x"], 13.1)

    def test_what_was_read_is_read_again_once_it_is_written(self):
        self.scene()
        h = unittest.mock.Mock(path_of_site=str(self.file))
        said = lambda: json.loads(ai.kept_now(h)[0])["elements"]
        self.assertIs(ai.kept_now(h)[0], ai.kept_now(h)[0])  # once for all who ask
        for n in (1, 2):
            s = site.load(self.file)
            site.save(self.file, {**s, "elements": [{"id": str(i), "name": str(i), "does": "closed", "look": "wood", "shape": {"form": "rectangle", "x": 3, "y": 3, "length_m": 1, "width_m": 1, "angle_deg": 0}} for i in range(n)]})
            self.assertEqual(len(said()), n)
        self.assertIsNone(ai._bytes(self.file + ".gone"))

    def test_solar_panels_are_taken_off_a_roof_and_nothing_else_changes(self):
        self.tool("draw", things=[{"name": "Shed", "does": "enclosed", "points": [{"plan": p} for p in ([10, 10], [16, 10], [16, 14], [10, 14])]}])
        s, field = site.load(self.file), lambda x: {"form": "rectangle", "x": x, "y": 11, "length_m": 2, "width_m": 1, "angle_deg": 0}
        s["elements"][0].update(colour="#d0c0a0", roof={"form": "gable", "cover": "slate", "panels": [field(12), field(15)]})
        site.save(self.file, s)
        shed, off = lambda: site.load(self.file)["elements"][0], lambda *P: str(self.tool("draw", things=[{"name": "Shed", "does": "enclosed", "panels_off": P}]))
        had = shed()
        self.assertIn("the middles of its fields: [[12.0, 11.0], [15.0, 11.0]]", off([10.1, 13]))
        off([12.5, 11.2])
        self.assertEqual(shed(), {**had, "roof": {**had["roof"], "panels": [field(15)]}})
        off()
        self.assertEqual(shed(), {**had, "roof": {"form": "gable", "cover": "slate"}})
        self.assertIn("no solar panels", off())

    def test_an_object_is_drawn_as_what_it_is(self):
        self.scene()
        self.tool("adjust")
        r = self.tool("models")
        self.assertEqual({m["name"] for m in r["models"]}, set(things.THINGS))  # a plan starts without any model of its own
        s = json.loads(self.call("GET", "/api/site")[1])["site"]
        self.call("PUT", "/api/site", {**s, "things": {k: things.FORMER[k] for k in ("bench", "statue")}})
        self.assertTrue(all(len(m["usual_size_m"]) == 3 and m["is"] for m in r["models"]))
        self.assertEqual(self.pictures, [])
        seat = lambda: next(e for e in json.loads(self.call("GET", "/api/site")[1])["site"]["elements"] if e["name"] == "Seat")
        r = self.tool("draw", things=[{"name": "Seat", "thing": "bench", "front_deg": 180, "points": [{"plan": p} for p in ([9, 9], [10.6, 9], [10.6, 9.6], [9, 9.6])]}])
        self.assertEqual((seat()["does"], seat()["thing"], seat()["front_deg"]), ("closed", "bench", 180))
        self.assertEqual(seat()["look"], "wood")  # what the model is made of, not the leaves of a hedge
        if Image:
            self.assertEqual(r["no_height_yet"], ["Seat"])
            self.tool("raise", things=[{"thing": "Seat", "height_m": .9}])
        was = seat()["shape"]
        r = self.tool("draw", things=[{"name": "Seat", "thing": "statue"}])  # its points are not given again
        self.assertEqual((seat()["thing"], seat()["shape"], seat()["front_deg"]), ("statue", was, 180))
        self.assertTrue(self.pictures or not Image)  # beside a photo at least
        self.assertIn("no model is called", self.tool("draw", things=[{"name": "Seat", "thing": "throne"}])[1])
        self.assertIn("not on ground", self.tool("draw", things=[{"name": "Seat", "does": "ground", "thing": "bench"}])[1])
        self.assertIn("not drawn yet", self.tool("draw", things=[{"name": "Nothing", "front_deg": 90}])[1])
        self.assertIn("points or more", self.tool("draw", things=[{"name": "Nothing", "thing": "bench"}])[1])
        self.assertEqual(seat()["thing"], "statue")
        self.tool("draw", things=[{"name": "Seat", "thing": "none"}])
        self.assertFalse({"thing", "front_deg"} & set(seat()))
        self.tool("draw", things=[{"name": "Seat", "walk": "free", "see_through": True}])  # as under the crown of a tree
        self.assertEqual(seat()["fix"], {"walk": "free", "see_through": True})
        self.tool("draw", things=[{"name": "Seat", "look": "wood"}])
        self.assertEqual(seat()["fix"], {"walk": "free", "see_through": True})
        self.tool("draw", things=[{"name": "Seat", "colour": "#2f3b2c"}])
        self.assertEqual(seat()["colour"], "#2f3b2c")
        self.assertIn("colour of its material", self.tool("draw", things=[{"name": "Seat", "colour": "dark"}])[1])
        self.tool("draw", things=[{"name": "Seat", "colour": "none"}])
        self.assertNotIn("colour", seat())
        self.tool("draw", things=[{"name": "Seat", "walk": "none"}])
        self.assertEqual(seat()["fix"], {"see_through": True})

    @unittest.skipUnless(Image, "Pillow draws the pictures")
    def test_an_object_is_seen_from_all_sides_from_its_place_alone(self):
        self.scene()
        self.tool("adjust")
        P = {c["name"]: c for c in json.loads(self.call("GET", "/api/photos")[1])["photos"]}
        r = self.tool("look", at={"plan": [12, 12]}, wide_m=1.5)
        self.assertEqual(r["place"], [12, 12])
        c, n = P[r["photo"]], len(self.pictures)
        self.assertGreater(n, 1)
        self.assertAlmostEqual(math.cos(math.radians(r["seen_from_deg"]) - math.atan2(c["y"] - 12, c["x"] - 12)), 1, delta=.001)
        a, z = (photos.eye(c).project(12 + dx, 12 + dy, .5) for s in (-.5, .5) for t in [math.radians(r["seen_from_deg"] + 90)] for dx, dy in [(s * math.cos(t), s * math.sin(t))])
        self.assertAlmostEqual(math.dist(a, z) / r["pixels_per_metre"], 1, delta=.1)  # one metre across the view
        self.assertAlmostEqual(r["shown"]["wide"] / r["pixels_per_metre"], 1.5, delta=.05)
        self.assertIn("no placed photo", self.tool("look", at={"plan": [900, 900]})[1])
        self.tool("draw", things=[{"name": name, "does": does, "tall_m": tall, "points": [{"plan": p} for p in ([10, 10], [14, 10], [14, 14], [10, 14])]} for name, does, tall in (("Mat", "closed", .1), ("House", "enclosed", 5))])
        r = self.tool("look", at={"plan": [12, 12]}, wide_m=.5)  # what is drawn may be wrong: the photos are shown all the same
        self.assertIn("House stands before it", r["hidden"])
        self.assertIn(len(self.pictures), (1, 2))
        r = self.tool("look", photo="south", at={"plan": [12, 12]}, wide_m=.5)
        self.assertEqual((r["photo"], "hidden" in r, len(self.pictures)), ("south", False, 1))
        self.assertIn("no placed photo", self.tool("look", photo="south", at={"plan": [900, 900]})[1])
        self.assertIn("0.05 to 50", self.tool("look", at={"plan": [12, 12]}, wide_m=0.001)[1])

    def test_an_ai_makes_a_model_of_its_own_then_draws_with_it(self):
        self.scene()
        self.tool("adjust")
        ball = {"ball": [.4, .4, .3], "look": "stone"}
        for args, said in (({}, "needs its parts"), ({"parts": [{"cube": 1}]}, "part 1: holds one of"), ({"like": "throne"}, "no model is called"), ({"like": "table"}, "no parts to start from"),
                           ({"name": "a frog", "parts": [ball]}, "letters, digits"), ({"parts": [{**ball, "sides": 24, "repeat": {"n": 9, "step": [1, 0, 0]}}]}, "600 at most")):
            self.assertIn(said, self.tool("make_model", **{"name": "frog", **args})[1])
        self.assertNotIn("things", json.loads(self.call("GET", "/api/site")[1])["site"])
        r = self.tool("make_model", name="frog", about="a stone frog", parts=[ball, {"ball": [.2, .2, .2], "at": [0, .2, .2]}], **({"photo": "south", "centre": [900, 700], "wide": 400} if Image else {}))
        self.assertEqual((r["parts"], len(self.pictures)), (2, 2 if Image else 0))  # its sides, and its photo
        got = lambda: json.loads(self.call("GET", "/api/site")[1])
        self.assertTrue(got()["models"]["frog"]["view"]["seen"])
        again = json.loads(self.call("GET", f"/api/site?has={got()['has']}")[1])  # a page that has them all gets their names alone
        self.assertEqual([again["names"], again["models"], again["site"]["things"], again["site"]["elements"]], [["frog"], {}, {}, got()["site"]["elements"]])
        self.assertEqual(json.loads(self.call("GET", "/api/check")[1]), json.loads(self.call("POST", "/api/check", got()["site"])[1]))
        r = self.tool("make_model", name="frog", change=[{"part": 1, "to": {"look": None, "box": [.4, .4, .2]}}], add=[{"ball": [.05, .05, .05], "at": [.05, .3, .35], "mirror": "x"}], drop=[2])
        self.assertEqual(got()["site"]["things"]["frog"]["parts"], [{"box": [.4, .4, .2]}, {"ball": [.05, .05, .05], "at": [.05, .3, .35], "mirror": "x"}])
        self.assertEqual(got()["site"]["things"]["frog"]["about"], "a stone frog")
        self.assertIn("no part 9", self.tool("make_model", name="frog", drop=[9])[1])
        self.assertIn("frog", [m["name"] for m in self.tool("models")["models"]])
        self.tool("draw", things=[{"name": "Frog", "thing": "frog", "points": [{"plan": p} for p in ([9, 9], [9.4, 9], [9.4, 9.4], [9, 9.4])]}])
        self.assertIn("Frog: drawn with", self.tool("make_model", name="frog", remove=True)[1])
        self.tool("make_model", name="pillar", look="brick", parts=[{"box": [.4, .4, 1]}])  # the plan has no bricks: it draws the nearest
        pillar = {"name": "Pillar", "does": "closed", "thing": "pillar", "points": [{"plan": p} for p in ([7, 9], [7.4, 9], [7.4, 9.4], [7, 9.4])]}
        said = self.tool("draw", things=[{"name": "Pillar", "does": "closed", "round": "circle", "width_m": -1, "points": [{"plan": [7, 9]}]}])[1]
        self.assertIn("elements Pillar: ", said)  # by its name, not by an identifier it does not have yet
        self.tool("draw", things=[pillar])
        self.assertEqual(next(e["look"] for e in got()["site"]["elements"] if e["name"] == "Pillar"), "building")
        self.tool("erase", name="Pillar")
        folder = Path(photos.folder(self.file), "plans")
        folder.mkdir()
        (folder / "summer.json").write_text(json.dumps({**got()["site"], "elements": [{"id": "s", "name": "Post", "does": "closed", "look": "stone", "thing": "pillar", "shape": {"form": "rectangle", "x": 7, "y": 9, "length_m": 1, "width_m": 1, "angle_deg": 0}}]}))
        self.assertIn("Post (plan summer): drawn with", self.tool("make_model", name="pillar", remove=True)[1])
        self.assertEqual(self.tool("models", names=["pillar"])["models"][0]["used_by"], ["Post (plan summer)"])
        shutil.rmtree(folder)
        self.tool("make_model", name="pillar", remove=True)
        self.assertEqual(self.tool("make_model", name="toad", like="frog")["parts"], 2)
        r = self.tool("make_model", name="toad", remove=True)
        self.assertEqual(list(got()["site"]["things"]), ["frog"])
        had = got()["has"]
        self.tool("erase", back_to=int(r["undo"].split()[-1]))
        self.assertEqual(list(got()["site"]["things"]), ["frog", "toad"])
        after = json.loads(self.call("GET", f"/api/site?has={had}")[1])
        self.assertEqual([after["names"], list(after["models"]), list(after["site"]["things"])], [["frog", "toad"], ["toad"], ["toad"]])

    def test_several_models_are_made_in_one_call_and_what_is_wrong_is_refused_alone(self):
        self.scene()
        self.tool("adjust")
        ball, own = {"ball": [.4, .4, .3], "look": "stone", "smooth": "true"}, lambda: json.loads(self.call("GET", "/api/site")[1])["site"].get("things", {})
        photo = {"photo": "south", "centre": [900, 700], "wide": 400} if Image else {}
        r = self.tool("make_model", name="frog", parts=[ball], **photo, more=[{"name": "toad", "parts": [ball, ball]}, {"name": "newt", "parts": [{"cube": 1}]}, {"name": "carp", "part": []}, *([{"name": "eel", "parts": [ball], "photo": "nowhere"}] if Image else [])])
        self.assertEqual([(m["model"], m["parts"]) for m in r["models"]], [("frog", 1), ("toad", 2)])
        self.assertEqual([o["name"] for o in r["refused"]], ["newt", "carp", *(["eel"] if Image else [])])
        self.assertIn("no part here", r["refused"][1]["why"])
        self.assertEqual(len(self.pictures), 3 if Image else 0)  # the sides of each, and the photo of the first
        self.assertEqual(list(own()), ["frog", "toad"])
        self.assertIs(own()["frog"]["parts"][0]["smooth"], True)
        self.assertIn("nothing was kept", self.tool("make_model", name="newt", parts=[{"cube": 1}], more=[{"name": "carp", "parts": [{"cube": 1}]}])[1])

    def test_a_new_thing_has_nothing_of_one_that_was_taken_off(self):
        self.scene()
        self.tool("adjust")
        box = lambda x: [{"plan": p} for p in ([x, 9], [x + 1, 9], [x + 1, 10], [x, 10])]
        self.tool("draw", things=[{"name": "Trellis", "does": "closed", "points": box(3)}])
        self.tool("raise", things=[{"thing": "Trellis", "height_m": 1.9}])
        self.tool("erase", name="Trellis")
        self.tool("draw", things=[{"name": "Can", "does": "closed", "points": box(6)}])
        self.assertEqual([t["high_m"] for t in ai.solid_ai.solid.scene(self.file).things if t["name"] == "Can"], [None])

    def test_several_things_are_drawn_at_once_and_what_is_wrong_is_refused_alone(self):
        at = lambda *P: [{"plan": p} for p in P]
        cabin = {"name": "Cabin", "does": "enclosed", "points": at([1, 1], [5, 1], [5, 4], [1, 4])}
        door = {"name": "Door", "does": "opening", "points": at([2, 4], [3, 4])}
        wrong = [{**door, "points": at([1, 1], [2, 1], [3, 1])}, {"name": "Path", "does": "ground", "points": at([1, 1])}]
        self.assertIn("nothing was drawn", self.tool("draw", things=wrong)[1])
        self.assertEqual(json.loads(self.call("GET", "/api/site")[1])["site"]["elements"], [])
        r = self.tool("draw", things=[wrong[0], cabin, wrong[1]])
        self.assertEqual(([t["drawn"] for t in r["things"]], [o["name"] for o in r["refused"]]), (["Cabin"], ["Door", "Path"]))
        self.assertIn("points or more", r["refused"][1]["why"])
        r = self.tool("draw", things=[cabin, door])
        self.assertEqual(([t["drawn"] for t in r["things"]], "refused" in r), (["Cabin", "Door"], False))
        r = self.tool("raise", things=[{"thing": "Cabin", "height_m": 2}, {"thing": "Nobody", "height_m": 2}, {"thing": "Cabin", "wide_m": 1}]) if Image else {"refused": [{}, {}], "things": [0]}
        self.assertEqual((len(r["refused"]), len(r["things"])), (2, 1))
        o, = json.loads(self.call("GET", "/api/site")[1])["site"]["openings"]
        self.assertEqual((o["x"], o["y"], o["width_m"]), (2.5, 4, 1))
        r = self.tool("draw", things=[{"name": "Fence", "does": "line", "points": at([8, 8], [12, 8])}])
        self.assertNotIn("outside_the_plan", r)
        self.assertIn("1 of these", self.tool("measure", a={"plan": [1, 1]}, b={"plan": [1, 300]})["outside_the_plan"])
        self.assertIn("40 x 30", self.tool("draw", things=[{"name": "Far", "does": "line", "points": at([1, 1], [90, 1])}])["outside_the_plan"])
        self.assertEqual((r["problems"], "problems_elsewhere" in r), ([], False))  # no space is named: what the door joins is no matter
        self.assertEqual(len(self.tool("draw", things=[{**door, "name": "Lost door", "points": at([20, 20], [21, 20])}])["problems"]), 1)
        r = self.tool("draw", things=[{"name": "Fence", "does": "line", "points": at([8, 8], [13, 8])}])
        self.assertEqual((r["problems"], r.get("problems_elsewhere", 1)), ([], 1))  # told once, when it was drawn
        self.assertEqual(len(self.tool("status", list=["problems"])["problems"]), 1)
        slab = lambda name, x: {"name": name, "does": "ground", "look": "grass" if name == "Lawn" else "gravel", "points": at([x, 24], [x + 2, 24], [x + 2, 27], [x, 27])}
        self.assertIn("leave a gap of 0.10 m", self.tool("draw", things=[slab("Lawn", 20), slab("Path", 22.1)])["problems"][0])
        self.assertIn("leave a gap of 0.05 m", self.tool("draw", things=[slab("Lawn", 20.05)])["problems"][0])  # whichever of the two is drawn again
        self.assertEqual(self.tool("draw", things=[slab("Lawn", 20.1)])["problems"], [])
        self.assertIn("overlap by 0.10 m", self.tool("draw", things=[slab("Lawn", 20.2)])["problems"][0])
        self.assertEqual(self.tool("draw", things=[{"name": "Path", "does": "ground", "over": "Lawn"}])["problems"], [])  # told which goes over: it is meant
        self.assertEqual(self.tool("draw", things=[slab("Path", 22.12)])["problems"], [])  # and stays so when drawn again
        self.assertIn("leave a gap", self.tool("draw", things=[slab("Path", 22.3)])["problems"][0])
        self.assertNotIn("laps", str(site.export(json.loads(self.call("GET", "/api/site")[1])["site"])))

    def test_several_things_of_one_name_are_told_apart(self):
        square = lambda x: {"form": "points", "points": [[x, 1], [x + 1, 1], [x + 1, 2], [x, 2]]}
        self.call("PUT", "/api/site", {**test_editor.SITE, "elements": [{"id": f"closed-{n}", "name": "Hedge", "does": "closed", "look": "leaves", "shape": square(3 * n)} for n in (1, 2)], "openings": [], "spaces": [], "cameras": []})
        self.assertEqual(self.tool("status")["same_name"], ["Hedge"])
        new = {"does": "closed", "points": [{"plan": p} for p in square(9)["points"]]}
        self.assertIn("closed-2 at [6.5, 1.5]", self.tool("draw", things=[dict(name="hedge", **new)])[1])
        self.assertIn("closed-1", self.tool("erase", name="Hedge")[1])
        self.tool("draw", things=[dict(name="closed-2", **new)])
        self.assertEqual([(e["name"], e["shape"]["points"][0][0]) for e in json.loads(self.call("GET", "/api/site")[1])["site"]["elements"]], [("Hedge", 3), ("Hedge", 9)])
        self.tool("erase", name="closed-1")
        self.tool("known", marks=[{"mark": "hedge", "plan": [1, 1]}])
        self.assertIn("a mark", self.tool("erase", name="Hedge")["still_there"])
        self.assertEqual(self.tool("erase", name="Hedge")["from"], "all photos")

    def test_a_thing_whose_name_ends_like_a_part_is_found_by_it(self):
        self.scene()
        self.tool("draw", things=[{"name": n, "does": "closed", "points": [{"plan": p} for p in ([x, 2], [x + 1, 2], [x + 1, 3])]} for n, x in (("Oak", 2), ("Oak crown", 5), ("Moss", 3.5))])
        told = lambda name: self.tool("status", about=[name])["about"][0]["name"]
        self.assertEqual((told("Oak crown"), told("Oak")), ("Oak crown", "Oak"))
        self.assertEqual(self.tool("status", about=["Oak"])["about"][0]["around"], ["Moss (closed-3): closed, leaves, boxes 0.5 m apart"])
        self.tool("erase", name="Oak crown")
        self.assertEqual(told("Oak crown"), "Oak")  # as heights writes a part of it

    def test_a_number_out_of_its_bounds_is_refused(self):
        way = lambda **q: self.tool("beside", around="Oak", seen_from={"turn_deg": 0, "up_deg": 10, **q})[1]
        self.assertIn("up_deg: 0 to 89 expected, not -45", way(up_deg=-45))
        self.assertIn("wide_m: above 0 to 100 expected, not 0", way(wide_m=0))
        self.assertIn("up_m: -20 to 100 expected, not 250", self.tool("measure", a={"plan": [1, 1], "up_m": 250})[1])
        self.assertIn("part: 1 or more expected, not 0", self.tool("make_model", name="pot", drop=[], change=[{"part": 0, "to": {}}])[1])

    def test_a_size_in_centimetres_and_a_thing_without_a_name_are_told(self):
        self.scene()
        draw = lambda **t: self.tool("draw", things=[{"does": "closed", "middle": {"plan": [5, 5]}, "size_m": [1, 1], **t}])
        self.assertIn("in metres, above 0 and 50 at most", draw(name="Pot", tall_m=180)[1])
        self.assertIn("needs a name", draw(name=" ")[1])
        self.assertIn("26 x 26 m", draw(name="Table", size_m=[120, 80])["outside_the_plan"])
        self.assertNotIn("outside_the_plan", draw(name="Table"))

    def test_heights_upside_down_and_a_part_nobody_told_are_refused(self):
        self.scene()
        self.tool("draw", things=[{"name": "Oak", "does": "closed", "middle": {"plan": [5, 5]}, "size_m": [1, 1]}])
        told = lambda **q: self.tool("raise", things=[{"thing": "Oak", **q}])
        self.assertIn("is above its top, 1 m", told(height_m=1, under_m=2)[1])
        told(height_m=1)
        self.assertIn("is above its top, 1 m", told(under_m=2)[1])
        told(part="crown", height_m=5, under_m=2, wide_m=3)
        self.assertIn("no part leaves of it was told; it has crown", told(part="leaves", remove=True)[1])
        self.assertNotIsInstance(told(part="crown", remove=True), tuple)

    def test_a_name_nobody_has_is_answered_with_the_closest_each_once(self):
        self.scene()
        new = lambda name, x: self.tool("draw", things=[{"name": name, "does": "closed", "middle": {"plan": [x, 5]}, "size_m": [1, 1]}])
        for n in range(3):
            new(f"Post {n}", 2 + 2 * n)
            self.tool("draw", things=[{"name": f"Post {n}", "rename": "Post"}])
        new("Grey pot", 10)
        self.assertIn("the closest: Post;", self.tool("status", about=["Poste"])[1])
        self.assertIn("the closest: Grey pot", self.tool("draw", things=[{"name": "Gray pot", "colour": "#334455"}])[1])
        self.assertIn("the closest: Grey pot", self.tool("draw", things=[{"name": "closed-1", "on": "Gray pot"}])[1])
        self.assertIn("the closest: Grey pot", self.tool("erase", name="Gray pot")[1])
        self.assertIn("the closest: Grey pot", self.tool("erase", names=["closed-1", "Gray pot"])[1])
        r = self.tool("erase", name="grey-pot")
        self.assertEqual((r["erased"], r["from"]), ("Grey pot", "the plan"))
        self.assertNotIn("Grey pot", self.tool("status")["drawn"])
        self.tool("make_model", name="stone_pot", parts=[{"box": [1, 1, 1]}])
        self.assertIn("the closest: stone_pot", self.tool("models", names=["Stone pot"])[1])

    def test_a_middle_out_of_the_photo_shows_no_black_picture(self):
        self.scene()
        self.assertIn("is not in south, 2000 x 1500 pixels", self.tool("look", photo="south", centre=[2400, 700], wide=300)[1])
        self.assertIn("photo", self.tool("look", photo="south", centre=[2000, 0], wide=300))  # a corner is in it
        self.assertIn("give photo too", self.tool("beside", centre=[5, 5], wide=100)[1])

    def test_nobody_s_work_is_overwritten(self):
        self.scene()
        version = json.loads(self.call("GET", "/api/live")[1])["version"]
        mine = json.loads(self.call("GET", "/api/marks")[1])
        self.tool("known", marks=[{"mark": "s1", "plan": TRUE["s1"], "sure_m": .05}], sizes=[{"kind": "even", "marks": list(POSTS)}])
        self.assertEqual(self.call("PUT", "/api/marks", mine, {"If-Match": version})[0], 412)
        self.assertIn("ground", next(m for m in net.load(self.file)["marks"] if m["id"] == "s1"))
        version = json.loads(self.call("GET", "/api/live")[1])["version"]
        self.assertEqual(self.call("PUT", "/api/marks", mine, {"If-Match": version})[0], 200)


class RemoteTest(unittest.TestCase):
    """The tools given to an AI on another machine."""
    srv, file, setUp, call = None, test_editor.EditorTest.file, test_editor.EditorTest.setUp, test_editor.EditorTest.call
    TOKEN = "a-token-of-the-tests-only"

    def serve(self, within=60):
        self.files = os.path.join(self.dir.name, "files")
        os.makedirs(self.files, exist_ok=True)
        r = editor.remote(self.srv, "127.0.0.1", 0, [self.TOKEN], self.files, within)
        threading.Thread(target=r.serve_forever, daemon=True).start()
        self.addCleanup(r.server_close)
        self.addCleanup(r.shutdown)
        self.srv = r

    def tool(self, name, **args):
        r = json.loads(self.call("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}}, {"Authorization": f"Bearer {self.TOKEN}"})[1])["result"]
        return r.get("isError", False), r["content"][0]["text"]

    def test_only_the_tools_and_only_with_the_token(self):
        self.serve()
        ask = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        for h in ({}, {"Authorization": "Bearer "}, {"Authorization": "Bearer wrong"}, {"Authorization": "Bearer \u00e9"}):
            self.assertEqual(self.call("POST", "/mcp", ask, h)[0], 401)
        ok = {"Authorization": f"Bearer {self.TOKEN}"}
        self.assertEqual(self.call("POST", "/mcp", ask, ok)[0], 200)
        self.assertEqual(self.call("GET", "/health")[0], 200)
        for method, path in (("GET", "/"), ("GET", "/api/site"), ("GET", "/api/photo/p1"), ("PUT", "/api/site"), ("POST", "/api/adjust"), ("POST", "/api/check")):
            self.assertEqual(self.call(method, path, {} if method != "GET" else None, ok)[0], 404, path)
        for tokens, files in (([], self.files), ([""], self.files), ([self.TOKEN], None), ([self.TOKEN], "/nowhere")):
            with self.assertRaises(ValueError):
                editor.remote(self.srv, "127.0.0.1", 0, tokens, files)

    def test_an_answer_worked_out_before_the_last_changes_says_so(self):
        self.serve(.05)
        real = ai._status
        with unittest.mock.patch.object(ai, "_status", lambda h, b: (real(h, b), time.sleep(.4))[0]):
            self.assertIn("running", self.tool("status")[1])
            net.save(self.file, {"marks": [{"id": "a", "name": "a"}], "ties": []})
            time.sleep(.6)
            self.assertIn("a.", json.loads(self.tool("status")[1])["out_of_date"])
        self.assertNotIn("out_of_date", self.tool("status")[1])

    def test_an_old_answer_of_a_trial_is_not_given_for_what_was_done_since(self):
        self.serve(.05)
        os.makedirs(photos.folder(self.file), exist_ok=True)
        Path(photos.folder(self.file), "zones.json").write_text('{"a": null, "b": null}')
        done = []

        def slow(h, b):
            time.sleep(.3)
            done.append(b)
            return [{"n": len(done)}]
        back = lambda who: self.tool("trial", back=True, who=who)[1]
        with unittest.mock.patch.object(ai, "_trial", slow), unittest.mock.patch.object(ai, "_draw", lambda h, b: [{"drawn": 1}]):
            for who in ("a", "b"):
                self.assertIn("running", back(who))
            time.sleep(1)
            self.tool("status", who="a")  # it only looked: this is the answer it comes back for
            self.assertIn('"n": ', back("a"))
            self.assertIn("running", back("a"))
            time.sleep(.6)
            self.tool("draw", things=[{"name": "slab"}], who="a")
            self.assertIn("running", back("a"))  # asked anew, not answered with the last one
            self.assertIn('"n": ', back("b"))  # what another AI did changes nothing to its own
            time.sleep(.6)
        self.assertEqual(len(done), 4)

    def test_what_changed_far_from_a_zone_is_not_told(self):
        self.serve()
        h, slab = type("H", (), {"path_of_site": self.file, "who": "a"}), lambda n, x, **k: {"id": n, "name": n, "does": "ground", "look": "earth", "shape": {"form": "points", "points": [[x, 0], [x + 1, 0], [x, 1]]}, **k}
        put = lambda *E: site.save(self.file, {**site.EMPTY, "extent": {"width_m": 20, "height_m": 20}, "elements": [*E]})
        put(slab("near", 1), slab("far", 15))
        was = ai.kept_now(h)
        put(slab("near", 1), slab("far", 15, colour="#604020"), slab("new", 2))
        with unittest.mock.patch.object(ai, "_zoned", return_value={"a": [[0, 0], [5, 0], [5, 5], [0, 5]]}):
            self.assertEqual(ai.changed_since(h, was), ["new"])
        with unittest.mock.patch.object(ai, "_zoned", return_value={}):
            self.assertEqual(ai.changed_since(h, was), ["far", "new"])
        was, s = ai.kept_now(h), site.load(self.file)
        site.save(self.file, {**s, "things": {"frog": {"parts": [{"box": [1, 1, 1]}]}}})
        self.assertEqual(ai.changed_since(h, was), [])  # a model that nothing drawn uses

    def test_nothing_is_read_outside_its_folder(self):
        self.serve()
        out = os.path.join(self.dir.name, "secret.json")
        with open(out, "w") as f:
            f.write('{"type": "Point", "coordinates": [0, 0]}')
        os.symlink(out, os.path.join(self.files, "link.json"))
        for path in (out, "../secret.json", "link.json", "~/secret.json/../../../../etc/passwd"):
            wrong, said = self.tool("base", place=[0, 0], plan=[0, 0], outlines=path)
            self.assertTrue(wrong)
            self.assertIn("only the files", said, path)
        if Image:
            for path in (out, "..", "/etc"):
                self.assertIn("only the files", self.tool("add_photos", files=[path])[1])
            Image.new("RGB", (300, 200)).save(os.path.join(self.files, "yard.jpg"))
            os.symlink(os.path.join(self.files, "yard.jpg"), os.path.join(self.files, "again.jpg"))
            self.assertIn("yard.jpg", json.loads(self.tool("status")[1])["files"])
            self.assertFalse(self.tool("add_photos", files=["yard.jpg"])[0])

    def test_the_same_work_asked_at_the_same_time_is_done_once(self):
        done, both = [], threading.Barrier(3)

        @share.once(2)
        def work(n):
            done.append(n)
            time.sleep(.05)
            return [n]
        got = []
        for _ in range(3):
            threading.Thread(target=lambda: (both.wait(), got.append(work(1)))).start()
        until = time.time() + 5
        while len(got) < 3 and time.time() < until:
            time.sleep(.01)
        self.assertEqual((done, got), ([1], [[1]] * 3))
        self.assertIs(work(1), got[0])

    def test_the_places_are_shared_between_the_ais(self):
        turns, free, order = share.Turns(4), threading.Event(), []
        slow = lambda n: lambda: (order.append(n), free.wait(20))
        first = [turns.submit("a", False, slow(f"a{n}")) for n in range(5)]
        self.assertEqual(turns.submit("b", True, lambda: "told").result(5), "told")  # a place is kept for it
        last = turns.submit("b", False, slow("b"))
        self.assertEqual(sum(not o[2] for o in turns.at_work), 3)
        free.set()
        for o in [*first, last]:
            o.result(5)
        self.assertEqual(order[3], "b")  # who holds nothing comes before who asked first
        with self.assertRaises(ValueError):
            turns.submit("a", False, lambda: int("x")).result(5)
        self.assertEqual(turns.submit("a", False, lambda: 1).result(5), 1)

    def test_an_answer_that_would_come_too_late_is_given_next_time(self):
        self.serve(.2)
        free = threading.Event()
        with unittest.mock.patch.object(ai, "_measure", lambda h, b: free.wait(20) and [{"metres": 3}]):
            self.assertTrue(json.loads(self.tool("measure", a={}, b={})[1])["running"])
            self.assertTrue(json.loads(self.tool("measure", a={}, b={})[1])["running"])
            self.assertTrue(json.loads(self.tool("measure", a={}, b={"mark": "p1"})[1])["running"])  # another question is another answer
            self.assertEqual(len(self.srv.RequestHandlerClass.jobs), 2)
            with unittest.mock.patch.object(editor.Remote, "waiting", 4):
                for n in range(3):
                    wrong, said = self.tool("measure", a={}, b={"mark": f"q{n}"})
            self.assertTrue(wrong)  # the work itself is limited, not only the answers kept
            self.assertIn("still running", said)
            self.assertEqual(len(self.srv.RequestHandlerClass.jobs), 4)
            free.set()
            self.assertEqual(json.loads(self.tool("measure", a={}, b={})[1]), {"metres": 3})


if __name__ == "__main__":
    unittest.main()
