import io
import json
import random
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from photo_to_plan import best
from photo_to_plan.editor import server
from tests import test_ai, test_editor
from tests.test_editor import SITE
try:
    from PIL import Image, ImageChops, ImageDraw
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
        self.assertEqual({t // 3600 % 24 for t in best.moments(spans, people, 50, {9, 10})}, {9, 10})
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

    def test_a_car_is_taken_out_with_one_cut_and_never_cut_through(self):
        L = [best.look(im) for im in (self.SEEN[4][1], self.SEEN[8][1], yard())]
        n = best.TILES[0] * best.TILES[1]
        there = lambda k, x, y: x <= (k % 32 + .5) * 40 <= x + 480 and y <= (k // 32 + .5) * 40 <= y + 260
        worths = [[0 if there(k, 330, 380) else 1 for k in range(n)], [.2] * n, [.9] * n]
        start, pieces = best.cuts(L, worths, 3)
        self.assertEqual((start, [p[0] for p in pieces]), (0, [2]))
        im = best.paste(self.SEEN[4][1], [(yard(), *p[1:]) for p in pieces])
        self.assertLess(max(hi for _, hi in ImageChops.difference(im, yard()).crop((300, 350, 840, 670)).getextrema()), 12)
        self.assertEqual(best.cuts(L[:2], [worths[0], [0 if there(k, 290, 190) else .9 for k in range(n)]], 3)[1], [])  # both cars overlap: no clean cut

    def test_a_camera_that_moved_is_told_from_one_that_did_not(self):
        a = yard()
        self.assertLessEqual(best.moved(a, yard((200, 300), 25)), 1)
        self.assertAlmostEqual(best.moved(a, yard(light=-20, slid=(9, -12))), 15, delta=1.5)
        self.assertIsNone(best.moved(a, Image.new("RGB", (1280, 720), (255, 255, 255))))


@unittest.skipUnless(Image, "Pillow is not installed")
class LinkedTest(unittest.TestCase):
    call, tool = test_editor.EditorTest.call, test_ai.AiTest.tool

    def setUp(self):
        test_editor.EditorTest.setUp(self)
        asked, shots = [], {d * DAY + 2: jpeg(im) for d, im in BestTest.SEEN} | {20 * DAY + 2: jpeg(yard(slid=(40, 0)))}
        self.asked = asked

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
        self.srv = server(self.file, 0, f"http://127.0.0.1:{fr.server_port}")
        for s in (fr, self.srv):
            threading.Thread(target=s.serve_forever, daemon=True).start()
            self.addCleanup(s.server_close)
            self.addCleanup(s.shutdown)
        self.port = self.srv.server_port
        self.call("PUT", "/api/site", {**SITE, "settings": {"camera_other": .1}})

    def test_the_best_image_is_taken_first_and_changed_for_another_moment_with_its_clicks(self):
        self.assertIn("gate", self.tool("status")["first"])
        r = self.tool("camera_image", camera="gate")
        self.assertGreater(r["usable"], max(o["usable"] for o in r["others"]))
        self.assertFalse(any(f"/{12 * DAY}" in p for p in self.asked))  # a person was there: this image is not even asked for
        P = json.loads(self.call("GET", "/api/photos")[1])["photos"]
        self.assertEqual((P[-1]["device"], P[-1]["image"]), ("gate", [1280, 720]))
        self.assertNotIn("first", self.tool("status"))
        self.tool("click", photo=r["photo"], clicks=[{"mark": "post", "image": [300, 200]}])
        n = self.tool("camera_image", camera="gate", photo=r["photo"], at=r["others"][0]["at"])
        after = json.loads(self.call("GET", "/api/photos")[1])["photos"]
        self.assertEqual(len(after), len(P))
        self.assertNotEqual(n["photo"], r["photo"])
        self.assertEqual(len(after[-1]["marks"]), 1)
        self.assertIn("turned", self.tool("camera_image", camera="gate", photo=n["photo"], at=20 * DAY + 2)[1])


if __name__ == "__main__":
    unittest.main()
