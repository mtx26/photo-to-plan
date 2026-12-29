"""The making of a plan, recorded while it is drawn, played again later on the same page, or written to a video.

`record` only reads the editor, as its page does. A recording is a folder: `actions.jsonl` (one action a line, with its time),
`states/` (the site, the photos and the marks after each change) and `images/`. Nothing is drawn here: the page follows a
recording exactly as it follows an AI at work, on a clock of its own.
"""
import base64
import functools
import gzip
import hashlib
import http.cookies
import json
import math
import os
import re
import shutil
import statistics
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from . import net, photos
from . import site as sitefile
from .editor import PICTURES, Handler, page
from .editor import checked as walked

LOOK, MOVE, QUEUE = 1.5, 3, 8  # as in editor.html: seconds an image is shown, seconds the plan takes to move, images it keeps waiting
OPEN, CLOSE = 2, 5  # seconds the plan is shown alone, as it was found and once finished
BROWSERS = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome-headless-shell")  # Ubuntu lets the sandbox of a packaged Chrome work, not that of any Chromium
KEPT = ("site", "photos", "marks")


class Recorder:
    """Notes what an editor does, by the requests its page makes every second. Nothing is written to the editor."""

    def __init__(self, folder, base):
        self.base, self.folder, self.last, self.acted, self.shown, self.version, self.images = base.rstrip("/"), Path(folder), 0, 0, 0, None, {}
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)  # the photos of a place
        for name in ("states", "images"):
            (self.folder / name).mkdir(exist_ok=True)

    def get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=20) as r:
            return r.read()

    def note(self, **k):
        with open(self.folder / "actions.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": round(time.time(), 2), **k}, ensure_ascii=False) + "\n")

    def image(self, href, stamp=None):
        """Kept once, and again when the photo was set right meanwhile: `stamp` says how it was."""
        if href in self.images and stamp in (None, self.images[href]):
            return
        try:
            data = self.get(href)
        except urllib.error.HTTPError:
            return  # taken off since
        name = hashlib.sha256(data).hexdigest()[:16]
        (self.folder / "images" / name).write_bytes(data)
        self.images[href] = stamp
        self.note(type="image", href=href, file=name)

    def step(self):
        live = json.loads(self.get(f"/api/live?after={self.last}&acted={self.acted}&given={self.shown}"))
        for look in live["looks"]:
            self.image(look["href"], None if look["href"].startswith("/api/photo/") else look["n"])  # a camera has a new image each time
            self.note(type="look", look=look)
            self.last = max(self.last, look["n"])
        for act in live.get("acts", []):  # an editor before 0.7 does not tell them
            self.note(type="act", act=act)
            self.acted = max(self.acted, act["t"])
        for given in live.get("given", []):  # an editor before 0.11 does not keep them
            self.image(given["href"])
            self.note(type="given", given=given)
            self.shown = max(self.shown, given["n"])
        if live["version"] == self.version:
            return live
        state = {k: json.loads(self.get("/api/" + k)) for k in KEPT}
        if json.loads(self.get(f"/api/live?after={self.last}"))["version"] != live["version"]:
            return live  # written while it was read: the next step takes it whole
        for p in state["photos"]["photos"]:
            self.image("/api/photo/" + p["id"], json.dumps([p["image"], p.get("was")]))
        name = f"{time.time():.6f}.json.gz"
        (self.folder / "states" / name).write_bytes(gzip.compress(json.dumps(state, ensure_ascii=False).encode()))
        self.version = live["version"]
        self.note(type="state", file=name)
        return live

    def run(self):
        away = False
        while True:
            try:
                self.step()
                away = False
            except (OSError, ValueError, KeyError) as e:  # an editor that restarts is waited for
                if not away:
                    print(f"{self.base} does not answer as an editor, trying again every second: {e}", flush=True)
                away = True
            time.sleep(1)


def few(L, n):
    """At most n of them, evenly spread, the last one always."""
    return L if n >= len(L) else [L[(i + 1) * len(L) // n - 1] for i in range(n)]


def numbers(v):
    return all(map(numbers, v)) if isinstance(v, list) else isinstance(v, (int, float))


def action(line):
    """A line of a recording, which may come from someone else. The pages write it into themselves: nothing unknown gets in."""
    e = json.loads(line)
    if "file" in e and not re.fullmatch(r"\w[\w.-]*", e["file"]):
        raise ValueError(f"not the name of a file of a recording: {e['file']}")
    if e["type"] == "look":
        look = e["look"] = {k: v for k, v in e["look"].items() if k in ("n", "id", "href", "box", "lines")}
        if not look["href"].startswith("/api/") or not numbers([look["n"], look["box"], *(L["points"] for L in look.get("lines", []))]):
            raise ValueError(f"not a look of a recording: {look}")
    if e["type"] == "given":
        o = e["given"] = {k: v for k, v in e["given"].items() if k in ("n", "tool", "about", "size", "href")}
        if not re.fullmatch(r"/api/(best/)?given/\d+", o["href"]) or not re.fullmatch(r"\w+", o["tool"]) or not numbers([o["n"], o["size"]]) or len(o["size"]) != 2 or not all(isinstance(v, str) for v in o["about"]):
            raise ValueError(f"not a picture of a recording: {o}")
    return e


def checked(name, s):
    """A state of a recording, refused when the editor would not have written it."""
    P, kept = s["photos"]["photos"], {k: s["marks"].get(k, []) for k in ("marks", "ties")}
    if e := sitefile.errors(s["site"]["site"]) or photos.errors(P) or net.errors(kept, P):
        raise ValueError(f"{name}: " + "; ".join(e))
    return s


class Recording:
    """A recording, and when each of its actions is shown in a film of `seconds` played `speed` times faster than the page."""

    def __init__(self, folder, seconds=90, speed=1.5):
        if not (0 < seconds < math.inf and 0 < speed < math.inf):
            raise ValueError("the seconds and the speed are above 0")
        self.folder, self.speed, self.images, self.gist, seen, events = Path(folder), speed, {}, {}, set(), []
        for line in (self.folder / "actions.jsonl").read_text(encoding="utf-8").splitlines(keepends=True):
            if not line.endswith("\n"):
                break  # still being written
            e = action(line)
            if e["type"] == "image":
                self.images.setdefault(e["href"], []).append((e["t"], e["file"]))
            elif e["type"] == "state" or e["type"] == "look" and e["look"]["n"] not in seen:  # one started again reads the last looks again
                seen.add(e["look"]["n"] if e["type"] == "look" else None)
                events.append(e)
        states = [e for e in events if e["type"] == "state"]
        if not states:
            raise ValueError(f"{folder}: nothing recorded yet")
        for e in states:
            self.gist[e["file"]] = self.read(e["file"])
        looks = [e for e in events if e["type"] == "look" and e["look"]["href"] in self.images]
        room = max(0, seconds * speed - OPEN - CLOSE)
        most, n = max(room * 2 / 3, room - LOOK * len(looks)), len(states) - 1
        while (cost := self.cost(states[:1] + few(states[1:], n))) > most and n > 1:
            n = max(1, min(n - 1, int(n * most / cost)))
        shown = {id(e) for e in few(states[1:], n) + few(looks, int(max(0, room - cost) / LOOK))}
        now, t, start = states[0], OPEN, events[0]["t"]
        self.slots = [(0, now, 0)]  # when it is shown, what, how long after the start it was done
        for e in events:
            if id(e) not in shown or e["type"] == "look" and e["look"]["id"] not in self.gist[now["file"]]["there"]:
                continue
            self.slots.append((t, e, e["t"] - start))
            t += LOOK if e["type"] == "look" else self.change(now, e)
            now = e if e["type"] == "state" else now
        self.end = t + CLOSE

    @functools.lru_cache(4)
    def state(self, name):
        return json.loads(gzip.decompress((self.folder / "states" / name).read_bytes()))

    def read(self, name):
        """What the page shows of a state."""
        s = checked(name, self.state(name))
        site, P, kept = s["site"]["site"], s["photos"]["photos"], {k: s["marks"].get(k, []) for k in ("marks", "ties")}
        margins = [m["margin_m"] for m in kept["marks"] if "x" in m and m.get("margin_m") is not None]
        return {"clicks": {(c["id"], p["mark"], p.get("at"), *p["image"]) for c in P for p in c.get("marks", [])},
                "shapes": {(e["id"], json.dumps(e["shape"])) for e in site["elements"]},
                "marks": {(m["id"], m["x"], m["y"], m.get("margin_m")) for m in kept["marks"] if "x" in m},
                "laid": {(c["id"], c.get("x"), c.get("y"), c.get("yaw_deg")) for c in P},
                "there": {c["id"] for c in P + site["cameras"]}, "margin_m": statistics.median(margins) if margins else None}

    def change(self, a, b):
        """Seconds the page takes to show what became of a state."""
        new = {k: self.gist[b["file"]][k] - self.gist[a["file"]][k] for k in ("clicks", "shapes", "marks", "laid")}
        return max(LOOK * min(QUEUE, len({c[0] for c in new["clicks"]})), MOVE if new["shapes"] or new["marks"] else LOOK if new["laid"] else 0)

    def cost(self, states):
        return sum(self.change(a, b) for a, b in zip(states, states[1:]))

    def image(self, href, t):
        """The file of an image as it was then."""
        kept = self.images.get(href, [])
        return next((f for at, f in reversed(kept) if at <= t), kept[0][1] if kept else None)


# Put in the page before its own code: its clock, its caption, and the plan alone at the end. `filmTick` moves the clock on and
# returns once everything it started is drawn, so that a slow machine makes the same film; the cookie tells the server the time.
SCRIPT = """<style>header,aside,#live button{display:none!important}.dot{animation:none!important}
#film{position:absolute;left:10px;top:10px;padding:4px 10px;background:var(--panel);border:1px solid var(--line);border-radius:8px;font-variant-numeric:tabular-nums}</style><script>
{ const film = FILM, began = Date.now(), real = performance.now.bind(performance), later = setTimeout.bind(window), frame = requestAnimationFrame.bind(window), ask = fetch.bind(window), Picture = Image, blob = HTMLCanvasElement.prototype.toBlob;
  const timers = new Map(), drawn = new WeakSet(); let now = 0, pending = 0, n = 0, frames = [], ended = false, last = "";
  const tell = () => document.cookie = `film_at=${now / 1000};SameSite=Strict`; tell();
  performance.now = () => now; Date.now = () => began + now;
  window.setTimeout = (f, ms = 0) => { timers.set(++n, [now + Math.min(ms, 100), f]); return n }; window.clearTimeout = id => timers.delete(id); // what the page waits a second for would lag behind the film
  window.requestAnimationFrame = f => frames.push(f);
  window.fetch = async (...a) => { pending++; try { const r = await ask(...a); return new Response(await r.blob(), r) } finally { pending-- } };
  window.Image = function () { const i = new Picture(); pending++; i.addEventListener("load", () => pending--); i.addEventListener("error", () => pending--); return i };
  HTMLCanvasElement.prototype.toBlob = function (f, ...a) { pending++; blob.call(this, b => { f(b); pending-- }, ...a) };
  const settled = async () => {
    do for (let i = 0; i < 2; i++) await new Promise(ok => later(ok)); while (pending);
    for (const i of document.querySelectorAll("#stage image")) if (!drawn.has(i)) { drawn.add(i); await i.decode().catch(() => {}) }
  };
  const caption = () => {
    const [, after, margin] = film.slots.findLast(s => s[0] <= now / 1000), m = Math.floor(after / 60); let c = $("film"); if (!c) { c = document.createElement("div"); c.id = "film"; $("stage").append(c) }
    c.textContent = `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")}` + (margin == null ? "" : ` · ${FR ? "marge médiane" : "median margin"} ${Math.max(1, Math.round(margin * 100))} cm`);
  };
  let ready = null;
  window.filmTick = async ms => {
    await (ready ||= settled().then(() => { hand = follow = true; document.body.classList.add("hand") })); // the whole screen, without the cards of who watches an AI; the page has read how the work began: a first step taken before would be missed
    now += ms; tell(); for (const [id, [t, f]] of [...timers]) if (t <= now) { timers.delete(id); f() }
    const F = frames; frames = []; for (const f of F) f(now); caption();
    if (!ended && now / 1000 >= film.end - film.close) { ended = true; scenes = []; $("watch").hidden = true; site.photos.forEach(p => p.hidden = true); setMode("plan"); whole() }
    await settled(); const was = last; last = $("stage").innerHTML; return { on: now / 1000 < film.end, same: was === last };
  };
  addEventListener("load", () => laidUnder = true); // the film shows the work on the photos, then the plan without them
  if (!location.search) addEventListener("load", async () => { for (let t = real(), on = true; on;) { await new Promise(frame); const u = real(); ({ on } = await filmTick(Math.min(u - t, 100) * film.speed)); t = u } });
}</script>"""


class Player(Handler):
    """The editor's page over a recording: what it asks for is answered as it was at the time of the film."""
    recording = None

    def slot(self):
        """The slots shown so far."""
        try:
            at = float(http.cookies.SimpleCookie(self.headers.get("Cookie", ""))["film_at"].value)
        except (KeyError, ValueError, http.cookies.CookieError):
            at = 0
        return [(n, e) for n, (t, e, _) in enumerate(self.recording.slots) if t <= at] or [(0, self.recording.slots[0][1])]

    def do_GET(self):
        if not self.local():
            return
        r, so_far = self.recording, self.slot()
        state = next(e["file"] for _, e in reversed(so_far) if e["type"] == "state")
        if self.path in ("/", "/?step"):
            slots, margin = [], None
            for t, e, after in r.slots:
                margin = r.gist[e["file"]]["margin_m"] if e["type"] == "state" else margin
                slots.append((t, after, margin))
            film = json.dumps({"slots": slots, "end": r.end, "close": CLOSE, "speed": r.speed})
            self.reply(200, page().replace("</head>", SCRIPT.replace("FILM", film, 1) + "</head>", 1).encode(), "text/html")
        elif m := re.fullmatch(r"/api/live\?after=(\d+)(?:&\w+=[\d.]+)*", self.path):  # numbered from 2: the page takes 1 for "nothing yet"
            looks = [{**e["look"], "n": n + 2} for n, e in so_far if e["type"] == "look" and n + 2 > int(m[1])]
            self.reply(200, {"version": state, "busy": False, "pillow": False, "looks": looks})
        elif self.path == "/api/frigate":
            self.reply(200, {"cameras": []})
        elif (kind := self.path[5:].split("?")[0]) in KEPT:
            said = r.state(state)[kind]
            if self.path == "/api/photos":  # laid under the plan, dozens of photos taken on foot would hide it: only views from above stay
                said = {**said, "photos": [{**c, "hidden": c.get("hidden", False) or c.get("view") != "above"} for c in said["photos"]]}
            self.reply(200, said)
        elif self.path == "/api/check":
            self.reply(200, walked(r.state(state)["site"]["site"]))
        elif name := r.image(self.path, so_far[-1][1]["t"]):
            data = (r.folder / "images" / name).read_bytes()
            self.reply(200, data, next((k for k, start in PICTURES.items() if data.startswith(start)), "application/octet-stream"))
        else:
            self.reply(404, {"errors": ["not in this recording"]})

    def do_POST(self):
        if self.path in ("/api/check", "/api/lay"):  # worked out from what the page sends
            return super().do_POST()
        self.reply(403, {"errors": ["a recording is only read"]})

    do_PUT = do_POST


def player(recording, port=8377):
    return ThreadingHTTPServer(("127.0.0.1", port), type("P", (Player,), {"recording": recording}))


READY = "document.readyState === 'complete' && typeof filmTick === 'function' && !!site"  # the page has read its files too


class Browser:
    """A Chromium without a window, driven through its debugging pipe: nothing to install beside it."""

    def __init__(self, program, profile, size, scale):
        (theirs, self.to), (self.back, back) = os.pipe(), os.pipe()
        self.log = open(os.path.join(profile, "log"), "w+b")
        self.p = subprocess.Popen(["bash", "-c", 'exec "$@" 3<&' + str(theirs) + " 4>&" + str(back), "bash", program, "--headless", "--remote-debugging-pipe", f"--user-data-dir={profile}", "--no-first-run", "--hide-scrollbars",
                                   "--force-color-profile=srgb", "about:blank"], pass_fds=(theirs, back), stdout=self.log, stderr=self.log)
        os.close(theirs)
        os.close(back)
        self.n, self.rest, self.session = 0, b"", None
        target = self.ask("Target.createTarget", url="about:blank")["targetId"]
        self.session = self.ask("Target.attachToTarget", targetId=target, flatten=True)["sessionId"]
        self.ask("Emulation.setDeviceMetricsOverride", width=round(size[0] / scale), height=round(size[1] / scale), deviceScaleFactor=scale, mobile=False)

    def ask(self, method, **params):
        self.n += 1
        said = memoryview(json.dumps({"id": self.n, "method": method, "params": params, **({"sessionId": self.session} if self.session else {})}).encode() + b"\0")
        try:
            while said:
                said = said[os.write(self.to, said):]
        except BrokenPipeError:
            pass  # read below as an end
        while True:
            while b"\0" not in self.rest:
                if not (more := os.read(self.back, 1 << 20)):
                    self.log.seek(0)
                    raise OSError("the browser stopped: " + self.log.read().decode(errors="replace")[:1500])  # its reason comes first, then a long trace
                self.rest += more
            one, self.rest = self.rest.split(b"\0", 1)
            r = json.loads(one)
            if r.get("id") == self.n:
                if "error" in r:
                    raise OSError(f"{method}: {r['error']['message']}")
                return r["result"]

    def run(self, script):
        r = self.ask("Runtime.evaluate", expression=script, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in r:
            raise OSError("the page failed: " + r["exceptionDetails"].get("exception", {}).get("description", "")[:500])
        return r["result"].get("value")

    def close(self):
        self.p.kill()
        self.p.wait()
        for end in (self.to, self.back):
            os.close(end)
        self.log.close()


def film(recording, out, size=(1080, 1920), fps=25, chromium=None, ffmpeg="ffmpeg"):
    """Writes the recording to a video, one image after the other: however slow the machine, the film is smooth."""
    if any(v < 2 or v % 2 for v in size) or not 1 <= fps <= 60:
        raise ValueError("the size is two even numbers, and the images a second from 1 to 60")
    program = chromium or next(filter(None, map(shutil.which, BROWSERS)), None)
    if not program or not shutil.which(program):
        raise ValueError("no Chromium or Chrome found: give its path with --chromium=")
    if not shutil.which(ffmpeg):
        raise ValueError("ffmpeg is needed to write a video: install it, or give its path with --ffmpeg=")
    srv = player(recording, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        browser = Browser(program, profile, size, min(size) / 540)  # as wide as a phone: what the page writes stays readable on one
        try:
            browser.ask("Page.navigate", url=f"http://127.0.0.1:{srv.server_port}/?step")
            while not browser.run(READY):
                time.sleep(.05)
            video = subprocess.Popen([ffmpeg, "-v", "error", "-y", "-f", "image2pipe", "-c:v", "mjpeg", "-framerate", str(fps), "-i", "-", "-vf", "scale=out_range=tv,format=yuv420p", "-c:v", "libx264", "-crf", "24", "-movflags", "+faststart", str(out)], stdin=subprocess.PIPE)
            total, n, shot, step = math.ceil(recording.end / recording.speed * fps), 0, None, {"on": True}
            try:
                while step["on"]:
                    step = browser.run(f"filmTick({1000 * recording.speed / fps})")
                    if not (shot and step["same"]):
                        shot = base64.b64decode(browser.ask("Page.captureScreenshot", format="jpeg", quality=92, optimizeForSpeed=True)["data"])
                    video.stdin.write(shot)
                    n += 1
                    if n % (10 * fps) == 0:
                        print(f"{n // fps} of {total // fps} s", flush=True)
            finally:
                video.stdin.close()
                failed = video.wait()
            if failed:
                raise OSError("ffmpeg could not write the video")
        finally:
            browser.close()
            srv.shutdown()
            srv.server_close()
    return n / fps
