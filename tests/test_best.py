import io
import json
import math
import os
import random
import threading
import unittest
import unittest.mock
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from photo_to_plan import best, editor
from photo_to_plan.editor import server
from tests import test_ai, test_editor
from tests.test_editor import SITE
try:
    from PIL import Image, ImageChops, ImageDraw, ImageStat
except ImportError:
    Image = None

DAY = 86400


def yard(car=None, light=0, slid=(0, 0)):
    """An invented place seen by a fixed camera: posts and slabs that stay, a car that comes and goes."""
    im, r = Image.new("RGB", (1280, 720), (110, 115, 105)), random.Random(3)
    d = ImageDraw.Draw(im)
    for _ in range(60):
        x, y, g = r.randrange(1240), r.randrange(690), r.choice((30, 60, 170, 200))
        d.rectangle((x, y, x + r.randrange(20, 90), y + r.randrange(20, 90)), fill=(g, g, g - 10))
    if car:
        x, y = car
        d.rectangle((x, y, x + 480, y + 260), fill=(20, 20, 40))
        for n in range(5):
            d.ellipse((x + 20 + 90 * n, y + 60, x + 80 + 90 * n, y + 200), fill=(230, 230, 230))
    return ImageChops.offset(im, *slid).point(lambda v: max(0, min(255, v + light)))


POST, GATE = (180, 260, 220, 420), (960, 60, 1240, 200)


def court(car=None, light=0, open_gate=False, seed=1):
    """An invented court of gravel, a few things that stand on it, a gate."""
    r = random.Random(seed)
    im = Image.frombytes("L", (320, 180), bytes(r.randrange(100, 125) for _ in range(320 * 180))).resize((1280, 720)).convert("RGB")
    d = ImageDraw.Draw(im)
    d.rectangle(POST, fill=(190, 160, 110))
    d.rectangle((60, 560, 160, 660), fill=(40, 40, 30))
    x0, y0, x1, y1 = GATE
    for x in range(x0, x1, 40):
        d.rectangle((x, y0, x + 18, y1) if not open_gate else (x, y0, x + 6, y0 + 60), fill=(220, 220, 230))
    if car:
        x, y = car
        d.rectangle((x, y, x + 480, y + 260), fill=(20, 20, 40))
        d.ellipse((x + 40, y + 60, x + 160, y + 200), fill=(230, 230, 230))
    return im.point(lambda v: max(0, min(255, v + light)))


def inside_at(parts, i, width):
    return (i // width // 20 * 64 + i % width // 20) in parts


def jpeg(im):
    f = io.BytesIO()
    im.save(f, "JPEG", quality=90)
    return f.getvalue()


class MomentsTest(unittest.TestCase):
    def test_moments_are_spread_and_never_show_a_person(self):
        spans, people = [[k * 3600, k * 3600 + 30] for k in range(100)], [(36000, 36010), (72000, 72300)]
        T = best.moments(spans, people, 20)
        self.assertLessEqual(len(T), 20)
        self.assertGreater(max(T) - min(T), 80 * 3600)
        every = best.moments(spans, people, 1000)
        self.assertEqual(len(every), 98)
        self.assertFalse(any(a - 5 <= t <= b + 5 for t in every for a, b in people))
        # a day recorded far more than the others does not take their place
        busy = [[d * DAY + 9, d * DAY + 19] for d in range(5)] + [[5 * DAY + k * 60, 5 * DAY + k * 60 + 10] for k in range(500)]
        self.assertEqual({t // DAY for t in best.moments(busy, [], 20)}, set(range(6)))
        self.assertEqual({t // 3600 % 24 for t in best.moments(spans, people, 8, {9, 10})}, {9, 10})
        self.assertEqual(best.moments([], [], 9), [])


@unittest.skipUnless(Image, "Pillow is not installed")
class BestTest(unittest.TestCase):
    # one a day; the car is never put back at the very same place
    SEEN = [(0, yard(light=-8)), (1, yard((230, 330), 10)), (2, yard(light=140)), (3, yard((120, 250), -20)), (4, yard((330, 380))), (5, yard((60, 310))), (6, yard((405, 285), 20)), (7, yard(light=-108)), (8, yard((290, 190))), (9, yard(light=5))]
    CLEAR = {0, 9}

    def test_the_best_image_has_nothing_in_front_and_is_neither_burnt_nor_black(self):
        J = best.judged([(d * DAY, best.look(im)) for d, im in self.SEEN])
        order = [self.SEEN[n][0] for n in sorted(range(len(J)), key=lambda n: -J[n][0])]
        self.assertEqual(set(order[:2]), self.CLEAR)
        self.assertTrue(all(J[n][1].count(0) > J[0][1].count(0) + 30 for n in (1, 3, 4, 5, 6, 8)))
        L = [best.look(im) for _, im in self.SEEN]
        P = best.pick([(d, j[0], l[2]) for (d, _), j, l in zip(self.SEEN, J, L)], 4, .1)
        self.assertIn(P[0][0], self.CLEAR)
        self.assertFalse(self.CLEAR <= {p[0] for p in P})  # the others show something else

    def test_a_car_is_taken_out_with_one_piece_that_cuts_through_nothing(self):
        start, other = court((300, 330), open_gate=False), court(light=20, open_gate=True, seed=2)
        L = [best.look(im) for im in (start, other)]
        n = best.TILES[0] * best.TILES[1]
        car = [250 < (k % 32 + .5) * 40 < 830 and 300 < (k // 32 + .5) * 40 < 640 for k in range(n)]
        gate = [900 < (k % 32 + .5) * 40 and (k // 32 + .5) * 40 < 260 for k in range(n)]
        worths = [[0 if c else 1 for c in car], [0 if g else .8 for g in gate]]
        first, pieces = best.cuts(L, worths, 3, 60)[0]
        self.assertEqual((first, [i for i, _ in pieces]), (0, [1]))
        parts = pieces[0][1]
        held_parts = set(parts)
        for x0, y0, x1, y1 in (POST, GATE):  # a post beside the car, the gate: whole, from one moment
            held = {k in parts for k in range(best.CUTS[0] * best.CUTS[1]) if x0 < (k % 64 + 1) * 20 and k % 64 * 20 < x1 and y0 < (k // 64 + 1) * 20 and k // 64 * 20 < y1}
            self.assertEqual(len(held), 1)
        im, parts = best.paste(start, other, parts, 60)
        held_parts = set(parts)
        inside = best.mask(parts, im.size)
        nothing = Image.new("RGB", im.size)
        # outside the piece, the pixels of the first image; inside, those of the other, with a light added that changes slowly
        self.assertIsNone(Image.composite(nothing, ImageChops.difference(im, start), inside).getbbox())
        added = Image.composite(ImageChops.subtract(im, other, 1, 128), Image.new("RGB", im.size, (108,) * 3), inside)
        for band in added.split():
            v = band.tobytes()
            steps = [abs(v[i] - v[i + 1]) for i in range(len(v) - 1) if (i + 1) % im.width and (w := inside_at(held_parts, i, im.width)) and w == inside_at(held_parts, i + 1, im.width)]
            self.assertLessEqual(max(steps), 1)
        light = lambda im: ImageStat.Stat(im.crop((320, 350, 760, 580))).mean[0]
        self.assertAlmostEqual(light(im), light(court()), delta=2)  # the light is that of the first
        for line in best.joins(parts, im.size):
            self.assertTrue(all(0 <= u <= 1280 and 0 <= v <= 720 and math.dist(p, q) == 20 for p, q in zip(line, line[1:]) for u, v in (p, q)))
        back = best.lent(worths[0], worths[1], parts)
        self.assertGreater(sum(b for b, c in zip(back, car) if c), .7 * sum(car))

    def test_a_pale_edge_missed_from_afar_is_not_left_behind(self):
        parts = [y * 64 + x for y in range(12, 34) for x in range(10, 44)]
        plain = Image.new("RGB", (1280, 720), (250, 250, 250))
        start = plain.copy()
        ImageDraw.Draw(start).rectangle((870, 400, 888, 470), fill=(205, 205, 210))  # the foot of a leaf that was open, half in the piece
        im, held = best.paste(start, plain, parts, 60)
        self.assertGreater(len(held), len(parts))
        self.assertLess(max(hi for _, hi in ImageChops.difference(im, plain).getextrema()), 4)
        ImageDraw.Draw(plain).rectangle((872, 380, 880, 480), fill=(90, 90, 90))  # a thin post in both: whole on one side of the cut
        _, held = best.paste(plain, plain, parts, 60)
        self.assertEqual(len({y * 64 + 43 in held for y in range(19, 24)} | {y * 64 + 44 in held for y in range(19, 24)}), 1)

    def test_a_doubtful_join_is_refused(self):
        start, parts = court((300, 330)), [y * 64 + x for y in range(12, 34) for x in range(10, 44)]
        self.assertIsNotNone(best.paste(start, court(light=30, seed=2), parts, 60))
        self.assertIsNone(best.paste(start, court(light=90, seed=2), parts, 60))
        self.assertIsNone(best.paste(start, court(light=0, seed=2).resize((640, 360)), parts, 60))
        half = court(seed=2)
        half.paste((230, 230, 225), (0, 500, 640, 720))  # something else lies across the edge
        self.assertIsNone(best.paste(start, half, parts, 60))
        L = [best.look(im) for im in (start, court((350, 300), seed=2))]
        self.assertEqual(best.cuts(L, [[.5] * 576, [.5] * 576], 3, 60), [])  # both hide the same place: nothing to win

    def test_a_grey_image_of_the_night_is_worth_less(self):
        r, g, b = yard().split()
        day = Image.merge("RGB", (r, g, b.point(lambda v: v * .6)))
        night = day.convert("L").convert("RGB")
        self.assertLess(sum(best.look(night)[0]), .6 * sum(best.look(day)[0]))
        self.assertEqual(best.seeing({9 * 3600: best.look(day), 22 * 3600: best.look(night)}), {9})

    def test_a_camera_that_moved_is_told_from_one_that_did_not(self):
        a = yard()
        self.assertLessEqual(best.moved(a, yard((200, 300), 25)), 1)
        self.assertAlmostEqual(best.moved(a, yard(light=-20, slid=(9, -12))), 15, delta=1.5)
        self.assertIsNone(best.moved(a, Image.new("RGB", (1280, 720), (255, 255, 255))))


@unittest.skipUnless(Image, "Pillow is not installed")
class LinkedTest(unittest.TestCase):
    srv, file, call, tool = None, test_editor.EditorTest.file, test_editor.EditorTest.call, test_ai.AiTest.tool

    def setUp(self):
        test_editor.EditorTest.setUp(self)
        asked, shots = [], {d * DAY + 2: jpeg(im) for d, im in BestTest.SEEN}
        self.asked, self.shots = asked, shots

        class Frigate(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                asked.append(self.path)
                p = urllib.parse.urlsplit(self.path).path
                body = (json.dumps({"cameras": {"gate": {"detect": {"width": 1280, "height": 720}}}}).encode() if p == "/api/config" else
                        json.dumps([{"start_time": d * DAY, "end_time": d * DAY + 10} for d, _ in BestTest.SEEN] + [{"start_time": 12 * DAY, "end_time": 12 * DAY + 10}]).encode() if p.endswith("/recordings") else
                        json.dumps([{"start_time": 12 * DAY, "end_time": 12 * DAY + 60}]).encode() if p == "/api/events" else shots.get(round(float(p.split("/")[4])), None) if "/snapshot.jpg" in p else None)
                self.send_response(200 if body else 404)
                self.send_header("Content-Length", str(len(body or b"")))
                self.end_headers()
                self.wfile.write(body or b"")

        fr = ThreadingHTTPServer(("127.0.0.1", 0), Frigate)
        linked = f"http://127.0.0.1:{fr.server_port}"
        if program := os.environ.get("PLAN_SERVER"):
            os.mkdir(folder := os.path.join(self.dir.name, "linked"))
            self.srv = test_editor.Beside(program, folder, f"--frigate={linked}", "--cameras")
            self.addCleanup(self.srv.stop)
        else:
            self.srv = server(self.file, 0, linked)
        for s in (fr, *([] if program else [self.srv])):
            threading.Thread(target=s.serve_forever, daemon=True).start()
            self.addCleanup(s.server_close)
            self.addCleanup(s.shutdown)
        self.port = self.srv.server_port
        self.call("PUT", "/api/site", {**SITE, "settings": {"camera_other": .1}})

    def test_images_are_proposed_then_taken_by_choice_and_changed_with_the_clicks_kept(self):
        self.assertIn("gate", self.tool("status")["first"]["do"])
        before = json.loads(self.call("GET", "/api/photos")[1])["photos"]
        r = self.tool("camera_image", camera="gate")
        self.assertEqual(json.loads(self.call("GET", "/api/photos")[1])["photos"], before)  # nothing is taken without a choice
        self.assertGreater(r["images"][0]["usable"], max(o["usable"] for o in r["images"][1:]))
        self.assertFalse(any(f"/{12 * DAY}" in p for p in self.asked))  # a person was there: this image is not even asked for
        self.assertEqual(self.call("GET", "/api/best/gate/1")[0], 200)
        self.assertEqual(self.call("GET", "/api/best/gate/99")[0], 404)
        given = json.loads(self.call("GET", "/api/live?after=0&given=0")[1])["given"]
        self.assertTrue(given[-1]["href"].startswith("/api/best/given/"))  # closed where the images of the cameras are
        self.assertEqual((self.call("GET", given[-1]["href"])[0], self.call("GET", given[-1]["href"].replace("best/", ""))[0]), (200, 404))
        one = self.tool("camera_image", camera="gate", choice=1)
        P = json.loads(self.call("GET", "/api/photos")[1])["photos"]
        self.assertEqual((P[-1]["device"], P[-1]["image"], len(P[-1]["moments"])), ("gate", [1280, 720], len(r["images"][0]["when"])))
        self.assertNotIn("gate", self.tool("status")["first"]["do"])  # then comes its lens
        self.tool("click", photo=one["photo"], clicks=[{"mark": "post", "image": [300, 200]}])
        two = self.tool("camera_image", camera="gate", photo=one["photo"], choice=2)
        after = json.loads(self.call("GET", "/api/photos")[1])["photos"]
        self.assertEqual(len(after), len(P))
        self.assertNotEqual(two["photo"], one["photo"])
        self.assertEqual(len(after[-1]["marks"]), 1)
        self.call("PUT", "/api/photos", [*after[:-1], {**after[-1], "device": "phone"}])
        self.assertIn("its device is phone", self.tool("camera_image", camera="gate", photo=two["photo"], choice=1)[1])
        self.call("PUT", "/api/photos", after)
        self.shots.update({k: jpeg(ImageChops.offset(Image.open(io.BytesIO(v)), 40, 0)) for k, v in self.shots.items()})
        self.tool("camera_image", camera="gate")
        self.assertIn("turned", self.tool("camera_image", camera="gate", photo=two["photo"], choice=1)[1])
        self.assertIn("look for its images first", self.tool("camera_image", camera="gate", choice=50)[1])

    def test_an_image_put_together_says_so_and_a_doubtful_one_is_not_proposed(self):
        self.shots.clear()
        self.shots.update({d * DAY + 2: jpeg(im) for d, im in enumerate([court((300, 330), seed=d) for d in range(5)] + [court(open_gate=True, light=8, seed=9)])})
        with unittest.mock.patch.object(best, "judged", lambda looks, boxes=(): [(sum(w) / 576, w) for t, _ in looks for w in [HIDDEN if t < 5 * DAY else SHUT]]):
            r = self.tool("camera_image", camera="gate")
            self.assertEqual([len(o["when"]) for o in r["images"]][:2], [2, 1])
            self.tool("camera_image", camera="gate", choice=1)
            c = json.loads(self.call("GET", "/api/photos")[1])["photos"][-1]
            self.assertEqual(len(c["moments"]), 2)
            self.assertTrue(c["joins"])
            self.assertEqual(self.tool("status", list=["photos"])["photos"][-1]["put_together_from"], 2)
            self.shots[5 * DAY + 2] = jpeg(ImageChops.offset(court(open_gate=True, light=8, seed=9), 5, 0))  # the camera was not quite there
            r = self.tool("camera_image", camera="gate")
            self.assertIn("join_refused", r)
            self.assertTrue(all(len(o["when"]) == 1 for o in r["images"]))

    def test_a_caller_elsewhere_sees_no_camera_unless_it_is_allowed(self):
        for cameras in (False, True):
            asked = len(self.asked)
            r = editor.remote(self.srv, "127.0.0.1", 0, ["a-token-of-the-tests-only"], self.dir.name, cameras=cameras)
            self.addCleanup(r.server_close)
            self.addCleanup(r.shutdown)
            threading.Thread(target=r.serve_forever, daemon=True).start()

            def ask(method, **params):
                q = urllib.request.Request(f"http://127.0.0.1:{r.server_port}/mcp", json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode(), {"Content-Type": "application/json", "Authorization": "Bearer a-token-of-the-tests-only"})
                with urllib.request.urlopen(q) as f:
                    return json.load(f)["result"]
            self.assertEqual("camera_image" in [t["name"] for t in ask("tools/list")["tools"]], cameras)
            said = ask("tools/call", name="camera_image", arguments={"camera": "gate"})
            self.assertEqual(said.get("isError", False), not cameras)
            self.assertEqual("linked_cameras" in json.loads(ask("tools/call", name="status")["content"][0]["text"]), cameras)
            self.assertEqual(len(self.asked) > asked, cameras)


# what each part is worth when a car, or an open gate, is in front
HIDDEN = [0 if 250 < (k % 32 + .5) * 40 < 830 and 300 < (k // 32 + .5) * 40 < 640 else 1 for k in range(576)]
SHUT = [0 if 900 < (k % 32 + .5) * 40 and (k // 32 + .5) * 40 < 260 else .7 for k in range(576)]


if __name__ == "__main__":
    unittest.main()
