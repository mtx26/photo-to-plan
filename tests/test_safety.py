"""What must hold when something goes wrong: a stop halfway, a request that makes no sense, two who write."""
import http.client
import json
import os
import tempfile
import threading
import unittest
import unittest.mock
from pathlib import Path

from photo_to_plan import ai, editor, lens, net, photos
from photo_to_plan import site as sitefile

try:
    from PIL import Image
except ImportError:
    Image = None

SQUARE = [[0, 0], [4, 0], [4, 4], [0, 4], [0, 0]]


class SafetyTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.d, self.site = d.name, os.path.join(d.name, "site.json")
        self.server = editor.server(self.site, 0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def ask(self, method, path, body=None, server=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", (server or self.server).server_port, timeout=30)
        self.addCleanup(c.close)
        c.request(method, path, body if isinstance(body, bytes) else json.dumps(body), {"Content-Type": "application/json", **headers})
        r = c.getresponse()
        return r.status, r.read()

    def tool(self, name, server=None, headers={}, **asked):
        r = json.loads(self.ask("POST", "/mcp", {"id": 1, "method": "tools/call", "params": {"name": name, "arguments": asked}}, server, **headers)[1])["result"]
        self.assertNotIn("isError", r, r["content"][0])
        return json.loads(r["content"][0]["text"])

    def picture(self, name, colour):
        Image.new("RGB", (400, 300), colour).save(os.path.join(self.d, name), "JPEG")
        return os.path.join(self.d, name)

    def test_what_makes_no_sense_is_answered(self):
        for path, b in (("adjust", [1]), ("next", [1]), ("straighten", {"lines": [[[0, 0], [1, 1], [2, 2]]], "image": [0, 0]})):
            self.assertEqual(self.ask("POST", "/api/" + path, b)[0], 400, path)
        self.assertEqual(self.ask("POST", "/mcp", {"id": 1, "method": "tools/call", "params": [1]})[0], 200)
        Path(self.site).write_text("{")
        self.assertEqual(self.ask("GET", "/api/site")[0], 400)

    def test_an_image_is_replaced_never_written_over(self):
        folder = Path(photos.folder(self.site))
        folder.mkdir()
        (folder / "p1").write_bytes(b"\xff\xd8first")
        os.link(folder / "p1", folder / "held")  # as a step of the AI holds it
        with unittest.mock.patch.object(editor, "PILLOW", False):
            self.assertEqual(self.ask("PUT", "/api/photo/p1", b"\xff\xd8second", **{"Content-Type": "image/jpeg"})[0], 200)
        self.assertEqual(((folder / "p1").read_bytes(), (folder / "held").read_bytes()), (b"\xff\xd8second", b"\xff\xd8first"))

    def test_asking_what_is_known_changes_nothing(self):
        self.tool("known", marks=[{"mark": "a", "plan": [1, 2]}])
        before = Path(photos.folder(self.site), "marks.json").stat().st_ino
        self.tool("known")
        self.assertEqual(Path(photos.folder(self.site), "marks.json").stat().st_ino, before)

    def test_base_works_from_another_machine_and_twice(self):
        os.mkdir(os.path.join(self.d, "files"))
        r = editor.remote(self.server, "127.0.0.1", 0, ["a-token-of-the-tests"], os.path.join(self.d, "files"))
        threading.Thread(target=r.serve_forever, daemon=True).start()
        self.addCleanup(r.server_close)
        self.addCleanup(r.shutdown)
        for asked in ({"place": [10, 20], "plan": [1, 2]}, {"extent": [26, 26]}):
            told = self.tool("base", r, {"Authorization": "Bearer a-token-of-the-tests"}, **asked)
        self.assertEqual((told["base"]["place"], told["extent"]["width_m"]), ([10, 20], 26))

    def test_a_step_cut_short_does_not_hide_the_others(self):
        for n in "ab":
            self.tool("known", marks=[{"mark": n, "plan": [1, 2]}])
        steps = sorted(Path(photos.folder(self.site), "steps").iterdir())
        (steps[1] / "about.json").unlink()
        self.assertEqual([o["step"] for o in self.tool("erase", steps=True)["steps"]], [1])

    @unittest.skipUnless(Image, "Pillow")
    def test_a_photo_added_does_not_take_the_image_of_one_taken_off(self):
        self.tool("add_photos", files=[self.picture("a.jpg", (200, 0, 0)), self.picture("b.jpg", (0, 200, 0))])
        a, b = photos.load(self.site)
        photos.save(self.site, [a])  # as the page does
        self.tool("add_photos", files=[self.picture("c.jpg", (0, 0, 200))])
        self.assertNotIn(b["id"], [c["id"] for c in photos.load(self.site)])
        self.assertGreater(Image.open(os.path.join(photos.folder(self.site), b["id"])).getpixel((5, 5))[1], 150)

    @unittest.skipUnless(Image, "Pillow")
    def test_a_photo_set_right_when_the_list_was_not_written_starts_again_from_the_one_taken(self):
        folder = photos.folder(self.site)
        os.mkdir(folder)
        self.picture("site.photos/p1.asis", (200, 0, 0))
        self.picture("site.photos/p1", (0, 0, 200))
        P = [{"id": "p1", "name": "p1", "image": [400, 300], "points": [], "marks": []}]
        lens.settle(folder, P, P[0])
        self.assertGreater(Image.open(os.path.join(folder, "p1")).getpixel((5, 5))[0], 150)


class FilesTest(unittest.TestCase):
    def test_two_buildings_of_one_name_and_a_courtyard_are_read(self):
        yard = [[1, 1], [2, 1], [2, 2], [1, 2], [1, 1]]
        F = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"name": "House"}, "geometry": {"type": "Polygon", "coordinates": c}} for c in ([SQUARE, yard], [[[x + 9, y] for x, y in SQUARE]])]}
        r = net.outlines(F, {"place": [0, 0], "plan": [5, 9]}, "r" * 70, .3)
        self.assertEqual((net.errors({"marks": r["marks"]}), len({o["name"] for o in r["outlines"]})), ([], 3))

    def test_a_hole_of_a_survey_written_nan_is_a_hole(self):
        rows = "\n".join(" ".join("nan" if (i, j) == (15, 15) else "100" for i in range(30)) for j in range(30))
        g = net.survey(f"ncols 30\nnrows 30\nxllcorner 0\nyllcorner 0\ncellsize 1\nNODATA_value nan\n{rows}", {"place": [5, 25], "plan": [0, 0]}, {"width_m": 20, "height_m": 20}, zero=100)
        self.assertEqual({net.height_at(g, x, y) for x in range(20) for y in range(20)}, {0})


if __name__ == "__main__":
    unittest.main()
