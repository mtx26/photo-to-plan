import contextlib
import gzip
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import urllib.error
import urllib.request
from pathlib import Path

from tests.test_net import ground

from photo_to_plan import __main__, ai, editor, photos
from photo_to_plan import site as sitefile
from photo_to_plan.editor import gaps, server, twins
from photo_to_plan.film import BROWSERS, Browser

try:
    from PIL import Image
except ImportError:
    Image = None

SITE = sitefile.load("examples/site.json")


class Beside:
    """The server that holds the plan, started on an empty one. Its files are those it keeps for the Python code: what is written there is taken in."""
    TOKEN = "a-token-of-the-tests"

    def __init__(self, program, folder, *more):
        with open(os.path.join(folder, "token"), "w", encoding="utf-8") as f:
            f.write(self.TOKEN)
        with contextlib.ExitStack() as held:  # two free ports
            self.tools, self.server_port = [held.enter_context(socket.create_server(("127.0.0.1", 0))).getsockname()[1] for _ in range(2)]
        self.path = os.path.join(folder, "plan/work/main/site.json")
        self.run = subprocess.Popen([program, "serve", os.path.join(folder, "plan"), f"--token={folder}/token", f"--listen=127.0.0.1:{self.tools}", f"--edit=127.0.0.1:{self.server_port}", f"--files={folder}", "--workers=1", f"--python={sys.executable}", *more], stdout=subprocess.PIPE)
        assert b"ready" in self.run.stdout.readline(), "it did not start"

    @property
    def RequestHandlerClass(self):
        raise unittest.SkipTest("this test looks inside the other server")

    @property
    def file(self):
        """Where the plan is, once it is written there as it is now."""
        with urllib.request.urlopen(f"http://127.0.0.1:{self.server_port}/api/live") as f:
            f.read()
        return self.path

    def stop(self):
        self.run.terminate()
        self.run.wait(10)
        self.run.stdout.close()


def anew(folder, name):
    """Where to write an image by hand. The same file may have another name: it is replaced, never written over."""
    path = Path(folder, name)
    path.unlink(missing_ok=True)
    return path


def copy_of(test, n):
    """The file of a trial, by its number, where the server of the test keeps it, once it is written there."""
    if not os.environ.get("PLAN_SERVER"):
        return Path(photos.folder(test.file), "trials", str(n), "site.json")
    test.call("GET", f"/api/live?trial={n}")
    return Path(test.file).parents[1] / str(n) / "site.json"


class EditorTest(unittest.TestCase):
    srv = None

    @property
    def file(self):
        return self.srv.file if isinstance(self.srv, Beside) else os.path.join(self.dir.name, "site.json")

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        if program := os.environ.get("PLAN_SERVER"):  # the same tests, of the server that holds the plan (`server/`)
            self.srv = Beside(program, self.dir.name)
            inside = unittest.mock.patch.object(unittest.mock.patch, "object", side_effect=unittest.SkipTest("the rest of this test changes the program from inside"))
            inside.start()
            self.addCleanup(inside.stop)
            return self.addCleanup(self.srv.stop)
        self.srv = server(self.file, 0)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def call(self, method, path, body=None, headers=None):
        h = {"Content-Type": "application/json"} if body is not None else {}
        port = self.srv.server_port
        if path == "/mcp" and isinstance(self.srv, Beside):
            port, h["Authorization"] = self.srv.tools, "Bearer " + self.srv.TOKEN
        r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", json.dumps(body).encode() if body is not None else None, {**h, **(headers or {})}, method=method)
        try:
            with urllib.request.urlopen(r) as f:
                return f.status, f.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_answers_are_compressed_for_who_can_read_it_and_photos_are_not(self):
        plain, small = self.call("GET", "/")[1], self.call("GET", "/", headers={"Accept-Encoding": "gzip"})[1]
        self.assertEqual(gzip.decompress(small), plain)
        self.assertLess(len(small), len(plain) / 2)
        photo = b"\xff\xd8" + bytes(5000)
        folder = Path(photos.folder(self.file))
        folder.mkdir(exist_ok=True)
        (folder / "p1").write_bytes(photo)
        self.assertEqual(self.call("GET", "/api/photo/p1", headers={"Accept-Encoding": "gzip"})[1], photo)

    def test_no_function_of_the_page_takes_the_place_of_another(self):
        names = re.findall(r"^(?:async )?function (\w+)", editor.PAGE.read_text(encoding="utf-8"), re.M)
        self.assertEqual(sorted(names), sorted(set(names)))

    def test_new_file_starts_empty_and_is_saved_as_the_engine_reads_it(self):
        code, body = self.call("GET", "/api/site")
        self.assertEqual(json.loads(body)["site"], sitefile.EMPTY)
        self.assertEqual(self.call("PUT", "/api/site", SITE)[0], 200)
        self.assertEqual(sitefile.load(self.file), SITE)
        with open(self.file, encoding="utf-8") as saved, open("examples/site.json", encoding="utf-8") as example:
            self.assertEqual(saved.read(), example.read())  # the example is a file the editor writes

    def test_unreadable_site_is_refused_and_not_written(self):
        code, body = self.call("PUT", "/api/site", {**SITE, "elements": [{"id": "x", "name": "X"}]})
        self.assertEqual(code, 400)
        self.assertTrue(json.loads(body)["errors"])
        self.assertEqual(json.loads(self.call("GET", "/api/site")[1])["site"], sitefile.EMPTY)

    def test_check_gives_ground_views_and_problems(self):
        r = json.loads(self.call("POST", "/api/check", SITE)[1])
        self.assertEqual((r["errors"], r["problems"]), ([], []))
        self.assertEqual((r["grid"]["w"], r["grid"]["h"]), (300, 200))
        self.assertEqual(set(r["sees"]), {"front", "back"})
        self.assertEqual(r["made"]["bed"], {"auto": "step_over", "kind": "step_over", "see_through": True, "width_m": 0.6})
        self.assertEqual({p["id"]: p["angle_deg"] % 180 for p in r["passages"]}, {"gate": 0, "front-door": 0, "back-door": 0})

    @contextlib.contextmanager
    def page(self, hand=True):
        """The page in a browser, tools out unless it only watches, and how to wait for something in it."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
            b = Browser(next(filter(None, map(shutil.which, BROWSERS))), profile, (900, 700), 1)
            self.addCleanup(b.close)
            b.ask("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=2)
            b.ask("Page.enable")
            b.ask("Page.navigate", url=f"http://127.0.0.1:{self.srv.server_port}/")

            def until(what):
                for _ in range(100):
                    if b.run(f"(() => {{ try {{ return !!({what}) }} catch {{ return false }} }})()"):
                        return
                    time.sleep(.1)
                self.fail(what)
            until("fresh")
            if hand:
                b.run("$('hand').click()")
            yield b, until

    def test_asked_to_stop_the_editor_finishes_what_it_writes(self):
        lock, left = threading.RLock(), threading.Event()
        h = types.SimpleNamespace(lock=lock, trials={"1": {"state": {"lock": threading.RLock()}}})
        with lock:
            threading.Thread(target=__main__.leave, args=(h, lambda code: left.set())).start()
            self.assertFalse(left.wait(.2))
        self.assertTrue(left.wait(5))
        p = subprocess.Popen([sys.executable, "-m", "photo_to_plan", "edit", self.file, "0"], stdout=subprocess.PIPE, text=True)
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.kill)
        p.stdout.readline()
        time.sleep(1)
        p.terminate()
        self.assertEqual(p.wait(5), 0)

    def test_the_page_has_words_for_every_tool_of_an_ai(self):
        said = re.search(r"const TOOL = \{(.*?)\};", editor.page(), re.S)[1]
        self.assertEqual(set(re.findall(r"(\w+): \[\"", said)), set(ai.TOOLS))

    @unittest.skipUnless(any(map(shutil.which, BROWSERS)), "needs Chromium or Chrome")
    def test_the_page_watches_an_ai_without_a_button_and_shows_what_it_does_on_the_plan(self):
        self.assertEqual(self.call("PUT", "/api/site", SITE)[0], 200)
        buttons = "[...document.querySelectorAll('button, select, input')].filter(e => e.checkVisibility()).map(e => e.id || e.textContent).join()"
        with self.page(hand=False) as (b, until):
            self.assertEqual(b.run(buttons), "Photos,Plan,3D,more")
            self.call("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "measure", "arguments": {"a": {"plan": [1, 1]}, "b": {"plan": [4, 5]}}}})
            until("$('who').querySelector('[data-only]')")
            self.assertFalse(b.run("$('ground').textContent.includes('5.00 m')"))  # nobody is followed until one is chosen
            b.run("$('who').querySelector('[data-only]').click(); $('direct').click()")
            self.call("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "measure", "arguments": {"a": {"plan": [1, 1]}, "b": {"plan": [4, 5]}}}})
            until("mode === 'plan' && $('ground').textContent.includes('5.00 m')")
            self.assertIn("quit", b.run(buttons))
            b.run("byHand(true)")
            self.call("POST", "/mcp", {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "measure", "arguments": {"a": {"plan": [1, 1]}, "b": {"plan": [1, 3]}}}})
            until("acts.length === 3")
            self.assertEqual(b.run("[hand, $('ground').textContent.includes('2.00 m')].join()"), "true,false")  # who edits by hand is left alone

    @unittest.skipUnless(editor.PILLOW, "needs Pillow")
    def test_a_photo_is_sent_light_to_be_looked_at(self):
        folder = Path(photos.folder(self.file))
        folder.mkdir(exist_ok=True)
        Image.effect_noise((3000, 1500), 60).convert("RGB").save(folder / "big", "JPEG")
        for kind, wide in (("small", 400), ("screen", 2000)):
            url = f"http://127.0.0.1:{self.srv.server_port}/api/photo/big/{kind}"
            with urllib.request.urlopen(url) as r:
                self.assertEqual(Image.open(io.BytesIO(r.read())).size, (wide, wide // 2))
                tag = r.headers["ETag"]
            self.assertEqual(self.call("GET", f"/api/photo/big/{kind}", headers={"If-None-Match": tag})[0], 304)
        self.assertEqual([self.call("GET", f"/api/photo/{k}")[0] for k in ("none/small", "big/huge")], [404, 404])

    def test_what_is_known_of_a_thing_is_told(self):
        self.call("PUT", "/api/site", SITE)
        code, r = self.call("GET", f"/api/thing/{SITE['elements'][0]['id']}")
        self.assertEqual((code, json.loads(r)["checked"]), (200, "left"))
        self.assertEqual(self.call("GET", "/api/thing/nowhere")[0], 400)

    @unittest.skipUnless(any(map(shutil.which, BROWSERS)), "needs Chromium or Chrome")
    def test_the_page_waits_for_the_plan_and_writes_nothing_unasked(self):
        self.assertEqual(self.call("PUT", "/api/site", SITE)[0], 200)
        H, asked, come = self.srv.RequestHandlerClass, [], threading.Event()
        get, post = H.do_GET, H.do_POST
        self.addCleanup(come.set)

        class Slow(H):
            def do_GET(self):
                if self.path.startswith("/api/site") and asked:
                    come.wait(20)
                get(self)

            def do_POST(self):
                asked.append(self.path)
                self.reply(403, {"errors": ["a proxy that lets nothing be written"]}) if no else post(self)
        self.srv.RequestHandlerClass, no = Slow, True
        with self.page(hand=False) as (b, until):
            self.assertEqual(asked, [])  # nor at its opening
            asked.append("slow from here")
            b.ask("Page.addScriptToEvaluateOnNewDocument", source="window.wrong = []; addEventListener('error', e => wrong.push(e.message))")
            b.run("fresh = false; location.reload()")
            until("!fresh && $('wait3').checkVisibility() && /plan/.test($('wait3').textContent)")
            for kind in ("mousePressed", "mouseReleased"):
                b.ask("Input.dispatchMouseEvent", type=kind, x=300, y=300, button="left", clickCount=1)
            b.run("$('more').click()")  # done once the plan is there
            come.set()
            until("fresh && !$('wait3').checkVisibility() && !$('menu').hidden")
            self.assertEqual((b.run("wrong.join()"), b.run("!!document.querySelector('[data-go=hand]')"), asked[1:]), ("", False, ["/api/do"]))
            no = False
            b.run("fresh = false; location.reload()")
            until("fresh && !document.querySelector('main').inert")
            b.run("$('more').click()")
            until("innerWidth > 800 && document.querySelector('[data-go=hand]')")

    @unittest.skipUnless(any(map(shutil.which, BROWSERS)), "needs Chromium or Chrome")
    def test_the_3d_shows_while_the_plan_keeps_changing_and_says_why_when_it_does_not_come(self):
        self.assertEqual(self.call("PUT", "/api/site", SITE)[0], 200)
        with self.page(hand=False) as (b, until):
            # the file takes longer to come than an AI takes to change the plan again
            b.run("window.asks = 0; window.real = fetch; window.fetch = async (u, o) => { const r = real(u, o); if (String(u).startsWith('/api/solid.glb')) { asks++; await new Promise(ok => setTimeout(ok, 1500)) } return r }")
            b.run("window.busy3 = setInterval(() => load3(), 300); document.querySelector('[data-m=solid]').click()")
            self.assertFalse(b.run("$('wait3').hidden"))  # said over the view, not a blank one
            until("S3.data")
            self.assertLessEqual(b.run("asks"), 3)
            b.run("clearInterval(busy3)")
            until("S3.loading == null")
            for answer, said in (("new Response('', { status: 502, statusText: 'Bad Gateway' })", "502"), ("null.nothing", "")):
                b.run(f"window.fetch = async (u, o) => {{ if (String(u).startsWith('/api/solid.glb')) return {answer}; return real(u, o) }}; S3.data = null; load3(); window.early = !!$('again3')")
                self.assertFalse(b.run("early"))  # what went wrong before is not said while it is tried again
                until("$('again3')")
                self.assertIn(said, b.run("$('wait3').textContent"))
                b.run("window.fetch = real; $('again3').click()")
                until("S3.data && S3.loading == null")

    @unittest.skipUnless(any(map(shutil.which, BROWSERS)), "needs Chromium or Chrome")
    @unittest.skipUnless(editor.PILLOW, "needs Pillow")
    def test_who_is_followed_shows_its_zone_only_and_an_object_alone(self):
        far = {"id": "far", "name": "far", "does": "closed", "look": "wood", "shape": {"form": "rectangle", "x": 28, "y": 18, "length_m": 1, "width_m": 1, "angle_deg": 0}}
        self.assertEqual(self.call("PUT", "/api/site", {**SITE, "elements": [*SITE["elements"], far]})[0], 200)
        tool = lambda who, tool, **args: self.call("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": {"who": who, **args}}})
        tool("chief", "zones", set=[{"who": "corner", "zone": [[26, 16], [30, 16], [30, 20], [26, 20]]}])
        tool("corner", "status")
        drawn, follow = "plan.querySelectorAll('[data-p=elements]').length", "$('who').querySelector('[data-only=%s]')"
        with self.page(hand=False) as (b, until):
            until(follow % "corner" + " && " + follow % "chief")
            every = b.run(drawn)
            b.run(follow % "corner" + ".click()")
            until(f"{drawn} < {every} && plan.querySelector('#only')")
            b.run("document.querySelector('[data-m=solid]').click()")
            until("S3.data")
            self.assertEqual(b.run("[site.elements[0].id, 'far'].map(k => S3.data.things.some(o => o.id === k)).join()"), "false,true")  # a finger that looks around stays in the zone
            b.run("window.far3 = S3.data.things.findIndex(o => o.id === 'far'); pan3(150, 90); spin3(.5, -.2); window.real3 = pick3; pick3 = () => far3; tap3 = [1, 1]; drop3({ type: 'pointerup', pointerId: 1, offsetX: 1, offsetY: 1 }); pick3 = real3; spin3(1, .2)")
            self.assertLess(b.run("(({ box: q, low, top }) => { const [x, y] = on3((q[0] + q[2]) / 2, (q[1] + q[3]) / 2, (low + top) / 2); return Math.hypot(x - eye3.clientWidth / 2, y - eye3.clientHeight / 2) })(S3.data.things[far3])"), 1)  # what is clicked comes to the middle, and the view turns around it
            self.assertEqual(b.run("[only, paused, " + follow % "corner" + ".getAttribute('aria-pressed')].join()"), "corner,true,true")  # a zone is looked at; its AI is followed on demand
            # from one place to another in 3D: never the 3D of the first under the name of the second, and what was seen before is back at once
            b.run("window.real = window.fetch; window.fetch = (u, o) => String(u).includes('solid.glb') ? new Promise(() => {}) : real(u, o); " + follow % "chief" + ".click()")
            self.assertEqual(b.run("[mode, only, !!S3.data, $('wait3').hidden].join()"), "solid,chief,false,false")
            b.run(follow % "corner" + ".click()")
            self.assertEqual(b.run("[mode, only, S3.data?.things.some(o => o.id === 'far'), $('wait3').hidden, lost3()].join()"), "solid,corner,true,true,false")
            b.run("window.fetch = real; S3.loading = null; load3()")
            until("S3.at === version && S3.loading == null")
            b.run("document.querySelector('[data-m=plan]').click()")
            until(f"mode === 'plan' && {drawn} < {every}")
            b.run("$('direct').click()")
            until("led() && !$('direct')")
            for w in ("chief", "corner"):  # following goes on from one zone to the next
                b.run(follow % w + ".click()")
                self.assertEqual(b.run("[only, led(), !!$('direct')].join()"), w + ",true,false")
            b.run("$('allplan').click(); " + follow % "corner" + ".click()")
            self.assertEqual(b.run("[only, led()].join()"), "corner,true")  # nor does all of the plan, seen in between, stop it
            b.run("$('quit').click()")
            until(f"!led() && only === 'corner' && $('direct') && {drawn} < {every}")  # the zone stays
            # its photos only: one taken there, not one that looks the other way from far
            b.run("window.kept = site.photos; site.photos = [['in', 28, 18], ['out', 2, 2]].map(([id, x, y]) => ({ id, name: id, x, y, height_m: 1.6, yaw_deg: 0, pitch_deg: 0, roll_deg: 0, focal_px: 800, image: [800, 600], marks: [] })); document.querySelector('[data-m=photos]').click(); window.said = [...$('grid').children].map(e => e.dataset.photo).join()")
            self.assertEqual(b.run("said"), "in")
            b.run("$('allplan').click(); document.querySelector('[data-m=photos]').click(); window.said = [...$('grid').children].map(e => e.dataset.photo).join(); site.photos = kept")
            self.assertEqual(b.run("said"), "in,out")
            b.run(follow % "corner" + ".click()")
            self.assertEqual(b.run("mode"), "photos")
            b.run("document.querySelector('[data-m=solid]').click(); $('allplan').click()")
            until(f"mode === 'plan' && only == null && {drawn} === {every}")
            b.run(follow % "chief" + ".click(); $('direct').click()")
            tool("chief", "make_model", name="frog", parts=[{"ball": [.3, .3, .3], "look": "stone"}])
            until("S3.thing === 'frog' && mode === 'solid' && S3.data")
            self.assertEqual(b.run("[$('watch').hidden, $('solid').clientWidth === $('stage').clientWidth].join()"), "true,true")
            b.run("S3.sought = null; view = { x: 500, y: 500, w: 1 }; draw3()")  # wherever the view was left, the object comes back in the middle
            until("!lost3()")
            # the middle of the object is in the middle of the screen, and stays there however it is turned
            b.run("window.off3 = i => { const { box: q, low, top } = S3.data.things[i], [x, y] = on3((q[0] + q[2]) / 2, (q[1] + q[3]) / 2, (low + top) / 2); return Math.hypot(x - eye3.clientWidth / 2, y - eye3.clientHeight / 2) }; window.it3 = S3.data.things.findIndex(o => o.state && o.state !== 'flat'); fit3(); window.offs = [off3(it3)]; for (const d of [[1, -1], [2, .3], [-1, .9]]) { spin3(...d); offs.push(off3(it3)) }")
            self.assertLess(b.run("Math.max(...offs)"), 1)
            # without WebGL 2, the processor paints it on a canvas of its own
            # the faces of one wall look one way, to the last bit, though its corners are to the millimetre; what has no stroke is left out
            self.assertEqual(b.run("(m => { const P = [[30,40,0],[34,43,0],[34,43,2.5], [30,40,0],[34.001,43,2.5],[30,40.001,2.5], [31,40.751,1],[31.05,40.787,1],[31.05,40.788,1.03]], T = m => new Float32Array(P.flatMap(p => [...p, 0, 0, 0, 100 * m, 7])), N = facings(T(26)), one = [0, 1, 2].map(k => N[6 * k] + '/' + N[6 * k + 1]); return [new Set(one).size, Math.abs(Math.abs(N[0] / 32767 * 180) % 180 - 126.87) < .1 || Math.abs(Math.abs(N[0] / 32767 * 180) - 53.13) < .1, Math.abs(N[1]) < 20, facings(T(25)).some(v => v)] })().join()"), "1,true,true,false")
            b.run("window.sheet = document.createElement('canvas').getContext('2d'); sheet.canvas.width = eye3.width; sheet.canvas.height = eye3.height; eye3.getContext = () => sheet; window.soft = soft3(); delete eye3.getContext; soft.fill(S3.data); soft.draw(S3.data, turn3(), where3(), -1)")
            self.assertGreater(b.run("sheet.getImageData(0, 0, eye3.width, eye3.height).data.filter((v, i) => i % 4 === 3 && v).length"), 1000)
            tool("chief", "zones", set=[{"who": "maker", "objects": True}])
            tool("maker", "status")
            until("zones.maker?.length === 0 && " + follow % "maker")
            b.run(follow % "maker" + ".click()")
            until("S3.thing === 'frog' && mode === 'solid'")  # the last object made, by whom it may be: never the plan
            self.assertEqual(b.run("[area(), countRow()].join()"), ",")
            b.run(follow % "chief" + ".click()")
            b.run("start3 = soft3 = () => null; S3.g = null; S3.wrong = t('no3d')")  # without it, the picture the AI got takes all the place
            tool("chief", "make_model", name="toad", parts=[{"ball": [.3, .3, .3], "look": "stone"}])
            until("mode === 'plan' && $('watch').querySelector('.saw img')?.alt.includes('toad')")
            self.assertEqual(b.run("[$('watch').hidden, $('watch').clientWidth >= $('stage').clientWidth - 2].join()"), "false,true")

    @unittest.skipUnless(any(map(shutil.which, BROWSERS)), "needs Chromium or Chrome")
    @unittest.skipUnless(editor.PILLOW, "needs Pillow")
    def test_a_copy_is_opened_in_the_same_page_and_a_picture_that_is_gone_leaves_no_empty_screen(self):
        self.assertEqual(self.call("PUT", "/api/site", SITE)[0], 200)
        tool = lambda who, tool, **args: self.call("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": {"who": who, **args}}})
        chip = "$('who').querySelector('[data-only=%s]')"
        tool("chief", "status")
        tool("chief", "make_model", name="frog", parts=[{"ball": [.3, .3, .3], "look": "stone"}])
        tool("paint", "trial", start=True)
        tool("paint", "draw", things=[{"name": "red bench", "does": "closed", "points": [{"plan": p} for p in ([5, 2], [6, 2], [6, 3], [5, 3])]}])
        bench = "site.elements.some(e => e.name === 'red bench')"
        with self.page(hand=False) as (b, until):
            until(chip % "chief" + " && " + chip % "paint")
            b.run("window.button0 = " + chip % "chief")
            b.run("document.querySelector('[data-m=solid]').click()")
            until("S3.data")
            b.run(chip % "paint" + ".click()")
            self.assertEqual(b.run(chip % "paint" + ".getAttribute('aria-pressed')"), "true")  # told at once
            until(f"TRIAL && {bench} && only === 'paint' && S3.data && S3.file.includes('trial=1')")
            self.assertEqual(b.run("[button0 === " + chip % "chief" + ", location.search.includes('trial=1'), lookOnly].join()"), "true,true,true")  # neither the page nor its buttons were made again
            b.run("$('allplan').click()")  # all of the copy: still in the trial
            until("TRIAL && only == null && mode === 'plan' && !$('toplan').hidden")
            b.run(chip % "paint" + ".click(); document.querySelector('[data-m=solid]').click(); $('toplan').click()")
            until(f"!TRIAL && !{bench} && only == null && !!$('allplan') && $('toplan').hidden && mode === 'plan' && view.w > site.extent.width_m")  # all of the plan itself
            self.assertEqual(b.run("[button0 === " + chip % "chief" + ", location.search, !!TRIAL].join()"), "true,,false")
            until("given.length")
            self.srv.RequestHandlerClass.given.clear()  # as when the program starts again
            b.run("given = [{ ...given[0], tool: 'look' }]; " + chip % "chief" + ".click(); $('direct')?.click()")
            until("!given.length && $('watch').hidden && only === 'chief' && led()")

    @unittest.skipUnless(editor.PILLOW and any(map(shutil.which, BROWSERS)), "needs Pillow, and Chromium or Chrome")
    def test_what_an_ai_supposed_is_marked_on_the_plan_and_in_3d(self):
        self.assertEqual(self.call("PUT", "/api/site", SITE)[0], 200)
        said = lambda r: json.loads(json.loads(r[1])["result"]["content"][0]["text"])
        tool = lambda tool, **args: self.call("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": {"who": "chief", **args}}})
        box = lambda x: [{"plan": p} for p in ([x, 2], [x + 1, 2], [x + 1, 3], [x, 3])]
        tool("draw", things=[{"name": "bench", "does": "closed", "points": box(5), "tall_m": .5, "note": {"is": "supposed", "why": "hidden by <the> hedge"}}, {"name": "tree", "does": "closed", "points": box(8), "tall_m": 2, "note": {"is": "again", "why": "trunk too straight"}}])
        self.assertEqual([(o["name"], o["is"]) for o in said(tool("status"))["notes"]], [("bench", "supposed"), ("tree", "again")])
        self.assertIn("note says", said_ := self.call("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "draw", "arguments": {"who": "chief", "things": [{"name": "bench", "note": {"is": "again"}}]}}})[1].decode(), said_)
        r = said(tool("status", about=["bench"]))["about"][0]
        self.assertEqual((r["note"]["is"], r["outline"]["form"], r["stands"][0]["above_the_ground"][:10]), ("supposed", "points", "top 0.50 m"))
        with self.page(hand=False) as (b, until):
            until("$('top').querySelectorAll('.note').length === 2")
            self.assertIn("hidden by <the> hedge", b.run("$('top').querySelector('.note title').textContent"))
            b.run("document.querySelector('[data-m=solid]').click()")
            until("S3.data && $('solidsaid').querySelectorAll('.note').length === 2")
            tool("draw", things=[{"name": "bench", "note": {"is": "none"}}])
            until("$('solidsaid').querySelectorAll('.note').length === 1")

    @unittest.skipUnless(editor.PILLOW, "needs Pillow")
    def test_only_what_an_ai_does_from_now_on_is_followed_and_a_screen_that_was_chosen_stays(self):
        self.assertEqual(self.call("PUT", "/api/site", SITE)[0], 200)
        measure = lambda x: self.call("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "measure", "arguments": {"a": {"plan": [1, 1]}, "b": {"plan": [1, x]}}}})
        H = self.srv.RequestHandlerClass
        H.looks.append({"n": int(time.time()) - 60, "id": "old", "href": "/x", "box": [0, 0, 9]})
        with self.page(hand=False) as (b, until):
            b.run("window.seen = []; const was = watchIt; watchIt = l => { seen.push(l); was(l) }; document.querySelector('[data-m=solid]').click()")
            until("heard && lastLook > 1")
            time.sleep(2.2)
            self.assertEqual(b.run("[seen.length, mode].join()"), "0,solid")
            measure(3)
            until("seen.length && $('who').querySelector('[data-only]')")
            self.assertEqual(b.run("mode"), "solid")
            b.run("$('who').querySelector('[data-only]').click(); $('direct').click()")
            b.run("document.querySelector('[data-m=photos]').click(); document.querySelector('[data-m=solid]').click()")
            self.assertEqual(b.run("[mode, led()].join()"), "solid,true")  # looking around does not stop following: only the button does
            measure(4)
            until("mode === 'plan' && $('ground').textContent.includes('3.00 m')")
            b.run("$('allplan').click(); document.querySelector('[data-m=object]').click()")
            self.assertEqual(b.run("document.querySelectorAll('[data-object]').length - Object.keys(THINGS).length"), 0)  # all of them
            until("[...document.querySelectorAll('[data-object] img')].slice(0, 4).every(i => i.complete && i.naturalWidth === 240)")  # each with its picture
            size, other = json.loads(b.run("window.C = [...document.querySelectorAll('[data-object]')].map(e => e.getBoundingClientRect()); JSON.stringify([[C[0].width, C[0].height], [C[1].top - C[0].top, C[2].top - C[0].top]])"))
            self.assertAlmostEqual(*size, delta=1)  # square, two on a line
            self.assertTrue(other[0] == 0 < other[1], other)
            b.run("document.querySelectorAll('[data-object] img')[1].click()")
            until("S3.thing === document.querySelectorAll('[data-object]')[1].dataset.object")
            measure(5)
            until("acts.length === 3")
            self.assertEqual(b.run("[mode, only].join()"), "solid,")
            b.run("document.querySelector('[data-m=plan]').click(); sel = { part: 'elements', i: 0 }; panel()")
            until("$('side').textContent.includes(t('ck_left'))")  # what is known of the thing touched
            # what changes is patched into the drawing: it must be what a whole drawing gives
            b.run("shut.click(); site.elements.splice(1, 1); site.elements.push({ ...site.elements[0], id: 'more', name: 'more' }); draw(); window.patched = plan.innerHTML; based = null; draw()")
            self.assertEqual(*b.run("[patched, plan.innerHTML]"))

    @unittest.skipUnless(editor.PILLOW and any(map(shutil.which, BROWSERS)), "needs Pillow, and Chromium or Chrome")
    def test_the_page_says_what_comes_first_and_sends_the_kind_of_lens(self):
        from PIL import Image
        f = io.BytesIO()
        Image.new("RGB", (320, 240), "#888").save(f, "JPEG")
        for p in ("p1", "p2"):
            r = urllib.request.Request(f"http://127.0.0.1:{self.srv.server_port}/api/photo/{p}", f.getvalue(), {"Content-Type": "image/jpeg"}, method="PUT")
            urllib.request.urlopen(r).close()
        self.assertEqual(self.call("PUT", "/api/photos", [{"id": p, "name": p, "image": [320, 240], "points": [], "device": "d"} for p in ("p1", "p2")])[0], 200)
        kept = lambda: [(c.get("lens"), c.get("settled")) for c in photos.load(self.file)]
        with self.page() as (b, until):
            b.run("setMode('photos')")
            until("$('side').querySelector('p.bad [data-goto=p1]')")  # the lens comes first, and of which photos
            self.assertEqual(b.run("$('side').querySelectorAll('.row span.bad').length"), 2)
            b.run("$('side').querySelector('[data-goto=p1]').click()")
            until("$('lenskind') && $('lenskind').value === '' && $('side').querySelector('p.bad')")
            tell = "(k => { const s = $('lenskind'); s.value = k; s.dispatchEvent(new Event('change', { bubbles: true })) })"
            b.run(f"{tell}('cylinder')")
            until("todo?.do === 'place' && $('lenskind').value === 'cylinder' && !$('side').querySelector('p.bad')")
            self.assertEqual(kept(), [("cylinder", True)] * 2)
            b.run(f"{tell}('')")
            until("todo?.do === 'lens' && $('lenskind').value === ''")
            self.assertEqual(kept(), [(None, False)] * 2)
            b.run("window.old = 0; (f => { window.fetch = async (u, o) => { const r = await f(u, o); if (!String(u).startsWith('/api/live')) return r; const { step, ...rest } = await r.json(); old++; return new Response(JSON.stringify(rest)) } })(window.fetch)")
            until("old > 2")  # a film answers without the step: the page goes on asking
            self.assertTrue(b.run("$('live').hidden"))  # what this page asked for is not shown as the work of others
            until("!ours && !frozen")
            # while the program writes an image, nothing can be done here that would be lost
            b.run("(f => { window.fetch = async (u, o) => { if (u === '/api/lens') await new Promise(ok => window.go = ok); return f(u, o) } })(window.fetch)")
            b.run("(i => { i.focus(); i.value = 'South'; i.dispatchEvent(new Event('change', { bubbles: true })) })($('side').querySelector('[data-k=name]'))")
            b.run(f"{tell}('ordinary')")
            until("window.go")
            self.assertTrue(b.run("document.querySelector('main').inert && $('undo').inert && !$('status').inert"))
            b.run("const n = past.length; dispatchEvent(new KeyboardEvent('keydown', { key: 'z', ctrlKey: true })); go()")
            until("!ours && !frozen")
            self.assertEqual(b.run("[document.querySelector('main').inert, site.photos.find(p => p.id === 'p1').name].join()"), "false,South")
            self.assertEqual(next(c["name"] for c in photos.load(self.file) if c["id"] == "p1"), "South")
            # an image changed by someone else keeps the clicks made in it, even when all the rest here is kept
            b.run("follow = false; site.photos.forEach(p => p.name += ' gate'); changed()")
            theirs = photos.load(self.file)
            theirs[0].update(image=[160, 120], marks=[{"mark": "new", "image": [10, 10]}])
            self.assertEqual(self.call("PUT", "/api/marks", {"marks": [{"id": "new", "name": "New"}], "ties": []})[0], 200)
            self.assertEqual(self.call("PUT", "/api/photos", theirs)[0], 200)
            until("clash")
            b.run("$('mine').click()")
            until("!dirty && !clash")
            self.assertIn(theirs[0]["name"], b.run("$('status').textContent"))
            self.assertEqual([(c["name"][-5:], c["image"], len(c.get("marks", []))) for c in photos.load(self.file)], [(" gate", [160, 120], 1), (" gate", [320, 240], 0)])

    @unittest.skipUnless(any(map(shutil.which, BROWSERS)), "needs Chromium or Chrome")
    def test_the_step_follows_what_is_not_saved_yet(self):
        with self.page() as (b, until):
            b.run("site.photos.push({ id: 'p1', name: 'P', image: [800, 600], points: [], settled: true }); changed(); setMode('photos')")
            until("dirty && todo?.do === 'place' && $('side').textContent.includes(t('step_place'))")

    @unittest.skipUnless(any(map(shutil.which, BROWSERS)), "needs Chromium or Chrome")
    def test_what_is_typed_stays_when_the_panel_is_drawn_again(self):
        with self.page() as (b, until):
            b.run("site.photos.push({ id: 'p1', name: 'P', image: [800, 600], points: [], settled: true }); setMode('photos'); sel = { part: 'photos', i: 0 }; panel()")
            until("seenBy.p1 && !looking && $('markname')")
            b.run("$('markname').focus()")
            b.ask("Input.insertText", text="post")
            b.run("panel()")
            self.assertEqual(b.run("[$('markname').value, document.activeElement.id, document.activeElement.selectionStart]"), ["post", "markname", 4])
            b.run("$('side').querySelector('[data-k=name]').focus()")
            b.ask("Input.insertText", text="Pond")
            b.run("panel(); document.activeElement.blur()")
            self.assertIn("Pond", b.run("site.photos[0].name"))
            # the editor stops for a while: it is said, nothing is lost, and all goes on when it is back
            b.run("window.real = window.fetch; window.fetch = () => Promise.reject(new TypeError('cut'))")
            until("away && $('status').textContent === t('away')")
            b.run("save()")
            until("!saving")
            self.assertEqual(b.run("[dirty, site.photos.length]"), [True, 1])
            b.run("window.fetch = window.real")
            until("!away && $('status').textContent !== t('away')")
            b.run("sel = null; panel(); sel = { part: 'photos', i: 0 }; panel()")
            self.assertEqual(b.run("$('markname').value"), "")  # another thing was looked at

    @unittest.skipUnless(any(map(shutil.which, BROWSERS)), "needs Chromium or Chrome")
    def test_it_begins_with_the_photos_and_a_mark_is_named_once(self):
        with self.page() as (b, until):
            self.assertEqual(b.run("[mode, pillow]"), ["photos", editor.PILLOW])  # nothing drawn yet; what the program can do is known at once
            b.run("""(async () => { const c = document.createElement('canvas'); c.width = 320; c.height = 240; c.getContext('2d').fillRect(0, 0, 9, 9); const B = await new Promise(ok => c.toBlob(ok, 'image/png'));
                const d = new DataTransfer(); for (const n of ['one.png', 'two.png']) d.items.add(new File([B], n, { type: 'image/png' })); d.items.add(new File(['?'], 'notes.txt', { type: 'text/plain' }));
                dispatchEvent(new DragEvent('drop', { dataTransfer: d, bubbles: true, cancelable: true })) })()""")
            until("site.photos.length === 2 && $('status').textContent.startsWith('notes.txt') && !sel")  # the list, and the file that is no photo is told
            until("!ours && (!pillow || site.photos.every(o => o.settled != null))")
            b.run("sel = { part: 'photos', i: 0 }; big = true; panel(); $('markname').value = 'post'; $('markname').dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))")
            self.assertEqual(b.run("marking.name"), "post")
            b.run("site.marks.push({ id: 'mark-1', name: 'post' }); site.photos[0].marks = [{ mark: 'mark-1', image: [10, 10] }]; marking = null; panel()")
            self.assertFalse(b.run("!!$('side').querySelector('[data-markas]')"))  # clicked here already
            b.run("sel = { part: 'photos', i: 1 }; panel(); $('side').querySelector('[data-markas]').click()")
            self.assertEqual(b.run("[marking.name, marking.at]"), ["post", "foot"])

    @unittest.skipUnless(any(map(shutil.which, BROWSERS)), "needs Chromium or Chrome")
    def test_two_fingers_zoom_and_one_aims(self):
        self.assertEqual(self.call("PUT", "/api/site", SITE)[0], 200)
        with self.page() as (b, until):
            def touch(*steps):
                for kind, *points in steps:
                    b.ask("Input.dispatchTouchEvent", type="touch" + kind, touchPoints=[{"x": x, "y": y, "id": i} for i, (x, y) in enumerate(points)])
            until("fresh && site.elements.length")

            # the plan: two fingers twice as far apart show half as much, and what was between them stays there
            b.run("setMode('plan'); setTool('closed')")
            x, y = b.run("(() => { const r = plan.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2] })()")
            seen = f"[view.w, ...at({{ clientX: {x}, clientY: {y} }})]"
            w, *mid = b.run(seen)
            touch(["Start", (x - 40, y)], ["Start", (x - 40, y), (x + 40, y)], ["Move", (x - 60, y), (x + 60, y)], ["Move", (x - 80, y), (x + 80, y)], ["End"])
            now, *still = b.run(seen)
            self.assertAlmostEqual(now, w / 2, delta=.02 * w)
            for p, q in zip(mid, still):
                self.assertAlmostEqual(p, q, delta=.02 * w)
            self.assertEqual(b.run("[draft.length, JSON.stringify(site) === last]"), [0, True])  # no point was put
            touch(["Start", (x, y)], ["End"])
            self.assertEqual(b.run("draft.length"), 1)

            # what one finger drags goes back when a second one comes
            b.run("draft = []; setTool('select'); sel = { part: 'elements', i: 7 }; draw()")
            ex, ey = b.run("(() => { const P = corners(site.elements[7].shape), m = k => P.reduce((n, p) => n + p[k], 0) / P.length; view.x = m(0) - view.w / 2; view.y = m(1) - view.w / 2 * plan.clientHeight / plan.clientWidth; draw();"
                           " const p = new DOMPoint(m(0), m(1)).matrixTransform(plan.getScreenCTM()); return [p.x, p.y] })()")
            touch(["Start", (ex, ey)], ["Move", (ex + 40, ey)], ["Move", (ex + 90, ey)])
            self.assertFalse(b.run("JSON.stringify(site) === last"))
            touch(["Start", (ex + 90, ey), (ex, ey + 80)], ["End"])
            self.assertTrue(b.run("JSON.stringify(site) === last"))

            # an image: the magnifier, one click where the finger is lifted, and the zoom
            b.run("""(() => { const c = document.createElement('canvas'); c.width = 800; c.height = 600; shots.p1 = c.toDataURL();
                site.photos.push({ id: 'p1', name: 'P', image: [800, 600], points: [] }); setMode('photos'); sel = { part: 'photos', i: 0 }; big = true; zoom = null; panel() })()""")
            until("$('bigshot').querySelector('#shot')")
            b.run("window.clicks = 0; addEventListener('click', ev => ev.target.closest('#shot') && clicks++, true)")
            x, y, u = b.run("(() => { const m = $('shot').getScreenCTM(); return [m.e, m.f, m.a] })()")
            spot = lambda X, Y: (x + X * u, y + Y * u)
            touch(["Start", spot(300, 200)], ["Move", spot(380, 280)], ["Move", spot(400, 300)])
            self.assertFalse(b.run("$('loupe').hidden"))
            touch(["End"])
            self.assertEqual(b.run("[$('loupe').hidden, clicks]"), [True, 1])
            for got, want in zip(b.run("pending"), (400, 300)):
                self.assertAlmostEqual(got, want, delta=2)
            b.run("pending = null; panel()")
            until("$('bigshot').querySelector('#shot')")
            touch(["Start", spot(300, 300)], ["Start", spot(300, 300), spot(500, 300)], ["Move", spot(200, 300), spot(600, 300)], ["End"])
            self.assertEqual(b.run("[clicks, pending]"), [1, None])
            self.assertAlmostEqual(b.run("zoom[2]"), 400, delta=8)
            self.assertEqual(b.run("$('shot').getAttribute('viewBox')"), b.run("zoom.join(' ')"))

    @unittest.skipIf(os.environ.get("PLAN_SERVER"), "it looks inside the program")
    def test_a_plan_that_did_not_change_is_not_checked_again(self):
        editor._checked.cache_clear()
        one, two = (self.call("POST", "/api/check", SITE)[1] for _ in range(2))
        self.assertEqual(one, two)
        self.assertEqual(editor._checked.cache_info().misses, 1)
        for P, step in (([{"id": "p1", "name": "P", "image": [800, 600], "points": []}], "lens" if editor.PILLOW else "place"), ([{"id": "../x"}], None), ("x", None)):
            r = json.loads(self.call("POST", "/api/check", {**SITE, "photos": P})[1])  # photos that cannot be read never stop the check of the plan
            self.assertEqual(((r.get("step") or {}).get("do"), r["errors"]), (step, []))
        self.call("POST", "/api/check", {**SITE, "name": "another"} if "name" in SITE else {**SITE, "openings": []})
        self.assertEqual(editor._checked.cache_info().misses, 2)

    def test_an_image_is_replaced_and_never_written_over(self):
        os.makedirs(photos.folder(self.file), exist_ok=True)
        path = os.path.join(photos.folder(self.file), "p1")
        with open(path, "wb") as f:
            f.write(b"before")
        os.link(path, self.file + ".step")  # as a step of an AI holds it
        f = io.BytesIO()
        if Image:
            Image.new("RGB", (30, 20)).save(f, "PNG")
        data = f.getvalue() or b"\x89PNG\r\n\x1a\nafter"
        r = urllib.request.Request(f"http://127.0.0.1:{self.srv.server_port}/api/photo/p1", data, {"Content-Type": "image/png"}, method="PUT")
        self.assertEqual(urllib.request.urlopen(r).status, 200)
        with open(path, "rb") as new, open(self.file + ".step", "rb") as old:
            self.assertNotEqual(new.read(), b"before")
            self.assertEqual(old.read(), b"before")

    def test_a_photo_is_sent_again_only_when_it_changed(self):
        os.makedirs(photos.folder(self.file), exist_ok=True)
        path = os.path.join(photos.folder(self.file), "p1")
        url = f"http://127.0.0.1:{self.srv.server_port}/api/photo/p1"

        def keep(data):
            with open(anew(photos.folder(self.file), "p1"), "wb") as f:
                f.write(data)
        keep(b"\xff\xd8one")
        with urllib.request.urlopen(url) as r:
            tag = r.headers["ETag"]
            self.assertEqual((r.read(), "no-store" in r.headers["Cache-Control"]), (b"\xff\xd8one", False))
        with self.assertRaises(urllib.error.HTTPError) as same:
            urllib.request.urlopen(urllib.request.Request(url, headers={"If-None-Match": tag}))
        self.assertEqual((same.exception.code, same.exception.headers["ETag"], same.exception.headers["Content-Type"]), (304, tag, None))
        same.exception.close()
        keep(b"\xff\xd8another")
        self.assertEqual(self.call("GET", "/api/photo/p1", headers={"If-None-Match": tag}), (200, b"\xff\xd8another"))

    def test_ways_are_the_engine_s(self):
        r = json.loads(self.call("POST", "/api/ways", {"site": SITE, "a": [15, 6], "b": [15, 17]})[1])
        self.assertIn(["front-door", "back-door"], [w["passages"] for w in r["ways"]])

    def test_the_plan_as_a_camera_sees_it_and_the_bend_of_its_lens(self):
        code, body = self.call("POST", "/api/view", {"site": SITE, "camera": SITE["cameras"][0]["id"]})
        seen = json.loads(body)
        self.assertEqual(code, 200)
        self.assertIn("lawn", {p["id"] for p in seen["plan"]})
        self.assertTrue(all(len(q) == 2 for p in seen["plan"] for q in p["points"]))
        code, body = self.call("POST", "/api/straighten", {"image": [1280, 720], "lines": [[[100, 100], [640, 85], [1180, 100]]]})
        self.assertLess(json.loads(body)["distortion"], 0)  # a line of the top whose ends drop towards the centre: a barrel
        bent = {**SITE, "cameras": [{**SITE["cameras"][0], "distortion": -.1, "lines": [[[100, 100], [640, 90], [1180, 100]]]}] + SITE["cameras"][1:]}
        curve = json.loads(self.call("POST", "/api/view", {"site": bent, "camera": SITE["cameras"][0]["id"]})[1])["lines"][0]
        self.assertEqual((curve[0], curve[-1]), ([100, 100], [1180, 100]))
        self.assertLess(curve[12][1], 100)  # drawn bowed as the lens bends it

    def test_the_cameras_and_their_images_come_from_frigate_and_nothing_else_is_asked(self):
        asked = []

        class Frigate(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                asked.append(self.path)
                body = (json.dumps({"cameras": {"front": {"detect": {"width": 1280, "height": 720}}, "<img src=x>": {"detect": {"width": 1, "height": 1}}, "side": {"detect": {"width": "\"><script>", "height": 720}}}}) if self.path == "/api/config" else
                        json.dumps([{"start_time": 1699990000.0, "end_time": 1699990010.0}, {"start_time": 1700000300.0, "end_time": 1700000310.0}, {"start_time": 1700000340.0, "end_time": 1700000350.0}]) if "recordings?" in self.path else
                        json.dumps([{"data": {"box": [.4, .3, .06, .3]}}, {"data": {"box": [.4, .7, .06, .3]}}, {"data": {}}]) if "/api/events" in self.path else "\xff\xd8 image").encode("latin-1")
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        fr = ThreadingHTTPServer(("127.0.0.1", 0), Frigate)
        threading.Thread(target=fr.serve_forever, daemon=True).start()
        self.addCleanup(fr.server_close)
        self.addCleanup(fr.shutdown)
        self.assertEqual(json.loads(self.call("GET", "/api/frigate")[1]), {"cameras": []})  # started without Frigate
        srv = server(self.file, 0, f"http://127.0.0.1:{fr.server_port}/")
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        get = lambda path: urllib.request.urlopen(f"http://127.0.0.1:{srv.server_port}{path}")
        self.assertEqual(json.load(get("/api/frigate")), {"cameras": [{"name": "front", "image": [1280, 720]}]})
        self.assertEqual(get("/api/frigate/front.jpg").read(), b"\xff\xd8 image")
        self.assertEqual(get("/api/frigate/front.jpg?at=1700000000.5").read(), b"\xff\xd8 image")
        for path in ("/api/frigate/other.jpg", "/api/frigate/front.jpg?at=1;x", "/api/frigate/..%2Fconfig.jpg"):
            with self.assertRaises(urllib.error.HTTPError):
                get(path)
        self.assertEqual(json.load(get("/api/frigate/front/recorded")), {"spans": [[1699990000.0, 1699990010.0], [1700000300.0, 1700000350.0]]})  # the moments Frigate recorded, for the timeline
        # For a script or an AI: the image of a camera, closer, with a grid numbered in pixels and the plan over it.
        site_ = {**SITE, "cameras": [{**SITE["cameras"][0], "id": "front"}] + SITE["cameras"][1:]}
        self.assertEqual(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{srv.server_port}/api/site", json.dumps(site_).encode(), {"Content-Type": "application/json"}, method="PUT")).status, 200)
        svg = get("/api/shot.svg?camera=front&x=200&y=100&w=320&at=1700000000.5").read().decode()
        self.assertIn('viewBox="200.0 100.0 320.0 180.0"', svg)
        self.assertIn('href="/api/frigate/front.jpg?at=1700000000.5"', svg)
        self.assertIn(">300<", svg)  # a line of the grid, numbered
        self.assertIn("<polyline", svg)
        for path in ("/api/shot.svg?camera=other", "/api/shot.svg?camera=front&w=abc", "/api/shot.svg?camera=front&at=1%22%3E"):
            with self.assertRaises(urllib.error.HTTPError):
                get(path)
        # The people Frigate saw help the fit: near or far they must come out as tall.
        pts = [{"image": [600, 400], "ground": [13, 4]}, {"image": [1000, 420], "ground": [16, 4.5]}, {"image": [900, 500], "ground": [15, 5]}]
        r = urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{srv.server_port}/api/fit", json.dumps({"camera": site_["cameras"][0], "points": pts}).encode(), {"Content-Type": "application/json"}))
        self.assertEqual(json.load(r)["people"], 1)  # of the two it saw, the one whose box is whole
        self.assertTrue(all(p == "/api/config" or p.startswith("/api/front/") or p.startswith("/api/events?camera=front&label=person&") for p in asked), asked)
        self.assertIn("/api/front/recordings/1700000000.5/snapshot.jpg", asked)

    def test_fit_reports_too_few_points(self):
        self.assertEqual(self.call("POST", "/api/fit", {"camera": SITE["cameras"][0], "points": []})[0], 400)

    def test_photos_are_adjusted_together_and_nothing_is_written(self):
        P, marks, ties = ground()
        self.call("PUT", "/api/site", SITE)
        self.assertEqual(self.call("PUT", "/api/photos", P)[0], 200)
        self.assertEqual(self.call("PUT", "/api/marks", {"marks": marks, "ties": ties})[0], 200)
        code, r = self.call("POST", "/api/adjust", {"control": False})
        r = json.loads(r)
        self.assertEqual((code, r["left"], [e["id"] for e in r["elements"]]), (200, [], [e["id"] for e in SITE["elements"]]))
        self.assertEqual(json.loads(self.call("GET", "/api/marks")[1])["marks"], marks)
        self.assertEqual(self.call("PUT", "/api/photos", r["photos"])[0], 200)
        self.assertEqual(self.call("PUT", "/api/marks", {"marks": r["marks"], "ties": ties})[0], 200)
        shot = self.call("GET", "/api/shot.svg?photo=south")
        self.assertEqual(shot[0], 200)
        self.assertIn(b"p1 top", shot[1])
        seen = json.loads(self.call("POST", "/api/view", {"site": SITE, "photo": r["photos"][0], "marks": r["marks"]})[1])["marks"]
        self.assertEqual({g["mark"] for g in seen}, {p["mark"] for p in P[0]["marks"]})
        self.assertEqual(self.call("PUT", "/api/marks", {"marks": marks + marks[:1]})[0], 400)
        self.assertEqual(self.call("POST", "/api/adjust", {"marks": marks[1:], "ties": []})[0], 400)  # clicks on a mark taken off
        r = self.call("POST", "/api/outlines", {"geojson": {"type": "LineString", "coordinates": [[0, 0], [1, 0]]}, "name": "Wall", "sure_m": .3, "origin": {"place": [0, 0], "plan": [2, 2]}})
        self.assertEqual(len(json.loads(r[1])["marks"]), 2)

    def test_a_thing_drawn_twice_is_told_and_neighbours_are_not(self):
        box = lambda i, x, **k: {"id": i, "name": i, "does": "closed", "shape": {"form": "rectangle", "x": x, "y": 5, "length_m": 4, "width_m": 2, "angle_deg": 0}, **k}
        ring = {"id": "survey", "name": "survey", "does": "line", "shape": {"form": "points", "points": [[3, 4], [7, 4], [7, 6.1], [3, 6], [3, 4]]}}
        self.assertEqual([p["id"] for p in twins({"elements": [box("shed", 5.1), ring]})], ["survey"])
        self.assertEqual(twins({"elements": [box("shed", 5.1), box("next", 9.1), box("slab", 5.1, does="ground")]}), [])
        self.assertEqual(twins(SITE), [])
        post = {"form": "rectangle", "y": 5, "length_m": .2, "width_m": .2, "angle_deg": 0}
        self.assertEqual(twins({"elements": [box(i, 0, shape={**post, "x": x}) for i, x in (("a", 5), ("b", 5.25))]}), [])

    def test_a_narrow_gap_or_overlap_between_two_grounds_is_told_with_its_place(self):
        def told(P, *others, look="grass", **settings):
            area = lambda i, look, P: {"id": i, "name": i, "does": "ground", "look": look, "shape": {"form": "points", "points": P}}
            return gaps({"elements": [area("lawn", look, [[0, 0], [5, 0], [5, 4], [0, 4]]), area("path", "gravel", P), *others], "settings": settings})
        beside = lambda x, y=0: [[x, y], [x + 2, y], [x + 2, y + 4], [x, y + 4]]
        for x, said in ((5.08, "leave a gap of 0.08 m at [5.04, "), (4.9, "overlap by 0.10 m at [4.95, ")):
            p, = told(beside(x))
            self.assertIn(f"path and lawn {said}", p["en"])
            self.assertEqual((p["id"], p["with"], "along 4.0 m" in p["en"], "le long de 4.0 m" in p["fr"]), ("path", "lawn", True, True))
        self.assertEqual(len(told([[5, 0], [7, 0], [7, 4], [5.1, 4]])), 1)  # they touch at one end only
        for P in (beside(5), beside(5.01), beside(5.3), beside(5.08, 4.05), beside(4.95, 3.9), beside(2.9)):  # touching, apart on purpose, at a corner, one on the other
            self.assertEqual(told(P), [], P)
        self.assertEqual(told(beside(5.08), gap_m=.05), [])
        self.assertEqual(told(beside(4.9), look="gravel"), [])  # it does not show
        fence = {"id": "f", "name": "f", "does": "line", "look": "wood", "shape": {"form": "points", "points": [[5.04, 0], [5.04, 4]]}}
        self.assertEqual(told(beside(5.08), fence), [])
        start = time.monotonic()
        far = [{"id": i, "name": i, "does": "ground", "look": i, "shape": {"form": "points", "points": [[0, y], [9e4, y], [9e4, y + 5], [0, y + 5]]}} for i, y in (("grass", 0), ("gravel", 5.1))]
        self.assertEqual(len(gaps({"elements": far})), 1)  # a point kilometres away by mistake
        for least in (1e-9, 5e-324):
            self.assertEqual(sitefile.errors({**SITE, "settings": {"gap_m": least}}), [])
            self.assertEqual(told(beside(5), gap_m=least), [])
        self.assertTrue(sitefile.errors({**SITE, "settings": {"gap_m": 0}}))
        self.assertLess(time.monotonic() - start, 2)

    def test_what_is_clicked_in_a_laid_photo_is_found_on_the_plan(self):
        c = {"id": "p", "name": "p", "image": [2000, 1500], "points": [], "x": 5, "y": 9, "height_m": 1.6, "yaw_deg": 0, "pitch_deg": 20, "roll_deg": 0, "focal_px": 1450, "distortion": 0}
        code, r = self.call("POST", "/api/spots", {"photo": c, "pixels": [[1000, 750], [1000, -900]]})
        x, y, worth = json.loads(r)["points"][0]
        self.assertEqual((code, x, json.loads(r)["points"][1]), (200, 5, None))
        self.assertAlmostEqual(y, 9 - 1.6 / 0.364, delta=.02)
        self.assertEqual(self.call("POST", "/api/spots", {"photo": {**c, "x": None}, "pixels": []})[0], 400)

    def test_a_survey_of_the_ground_is_kept_for_the_adjustment(self):
        self.call("PUT", "/api/site", SITE)
        E = SITE["extent"]
        n = int(max(E["width_m"], E["height_m"])) + 10
        grid = f"ncols {n}\nnrows {n}\nxllcorner 995\nyllcorner {1005 - n}\ncellsize 1\n" + "\n".join(" ".join(str(50 + i / 10) for i in range(n)) for _ in range(n))
        code, r = self.call("POST", "/api/heights", {"grid": grid, "origin": {"place": [1000, 1000], "plan": [0, 0]}})
        self.assertEqual((code, json.loads(r)["heights"]["zero"]), (200, 50.45))
        self.assertIn("heights.json", os.listdir(photos.folder(self.file)))
        self.assertEqual(self.call("POST", "/api/heights", {"grid": "ncols 3", "origin": {"place": [0, 0], "plan": [0, 0]}})[0], 400)
        self.assertEqual(json.loads(self.call("POST", "/api/heights", {})[1])["heights"], None)
        self.assertNotIn("heights.json", os.listdir(photos.folder(self.file)))

    def test_photos_are_kept_beside_the_site_file_which_stays_as_it_is(self):
        self.call("PUT", "/api/site", SITE)
        with open(self.file, "rb") as f:
            before = f.read()
        put = lambda path, data, kind="image/png": urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{self.srv.server_port}{path}", data, {"Content-Type": kind}, method="PUT")).status
        f, kept = io.BytesIO(), None
        if editor.PILLOW:
            from PIL import Image
            Image.new("RGB", (40, 30)).save(f, "PNG")
            kept = b"\xff\xd8"  # written again, without what the file said beside the image
        else:
            f.write(b"\x89PNG image")
        self.assertEqual(put("/api/photo/photo-1", f.getvalue()), 200)
        self.assertTrue(self.call("GET", "/api/photo/photo-1")[1].startswith(kept or b"\x89PNG image"))
        P = [{"id": "photo-1", "name": "Sky", "view": "above", "image": [300, 200], "points": [{"image": [0, 0], "ground": [0, 0]}, {"image": [300, 200], "ground": [30, 20]}]}]
        self.assertEqual(self.call("PUT", "/api/photos", P)[0], 200)
        self.assertEqual(json.loads(self.call("GET", "/api/photos")[1])["photos"], P)
        found = json.loads(self.call("POST", "/api/locate", {"photo": P[0]})[1])["photo"]
        self.assertAlmostEqual(found["metres_px"], .1)
        net = json.loads(self.call("POST", "/api/lay", {"site": SITE, "photo": found})[1])
        self.assertEqual(net["nodes"][0], [0, 0, 1])
        self.assertIn("house", {p["id"] for p in json.loads(self.call("POST", "/api/view", {"site": SITE, "photo": found})[1])["plan"]})
        self.assertEqual(self.call("POST", "/api/lay", {"site": SITE, "camera": "front"})[0], 200)  # a fitted camera is laid the same way
        for path, data, kind in (("/api/photo/photo-1", b"<svg>", "image/png"), ("/api/photo/photo-1", b"\x89PNG", "text/plain"), ("/api/photo/..%2Fsite.json", b"\x89PNG", "image/png"), ("/api/photo/photos.json", b"\x89PNG", "image/png")):
            with self.assertRaises(urllib.error.HTTPError):
                put(path, data, kind)
        for body in ({"site": SITE, "photo": P[0]}, {"site": SITE, "camera": "nobody"}):  # not laid yet; unknown
            self.assertEqual(self.call("POST", "/api/lay", body)[0], 400)
        with open(self.file, "rb") as f:
            self.assertEqual(f.read(), before)

    def test_another_site_s_page_cannot_reach_it(self):
        self.assertEqual(self.call("GET", "/api/site", headers={"Host": "evil.example"})[0], 403)
        r = urllib.request.Request(f"http://127.0.0.1:{self.srv.server_port}/api/site", json.dumps(SITE).encode(), {"Content-Type": "text/plain"}, method="PUT")
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(r)
        self.assertEqual(e.exception.code, 415)

    def test_page_is_served(self):
        code, body = self.call("GET", "/")
        self.assertEqual(code, 200)
        self.assertIn(b"<svg", body)


if __name__ == "__main__":
    unittest.main()
