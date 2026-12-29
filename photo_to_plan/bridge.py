"""The tools seldom called, and the page, for the server that holds the plan (`server/`).

  BRIDGE_KEY=... python -m photo_to_plan.bridge WORK/main/site.json [--files=FOLDER] [--frigate=URL] [--workers=N]

That server keeps the plan. Before each request it writes here the files that changed (`put`), then asks for one tool (`call`), or for what
a page wants. What this wrote is put aside, as it was and as it is, by names of the same files (`take`): the server reads it from there, one
change after the other (`took`), and makes it a change of the plan. Nothing is kept here but what goes on, for who follows.

It prints its port once ready, answers only to who gives the key, and stops when what started it does.
"""
import contextlib
import hmac
import itertools
import json
import os
import shutil
import sys
import threading
import time
from pathlib import Path

from . import ai, materials, solid, trial
from . import site as sitefile
from .editor import Handler, Server

WRONG = (ArithmeticError, AttributeError, IndexError, KeyError, LookupError, OSError, StopIteration, TypeError, ValueError)
PAIRS = {"site.json": "site.photos/materials.json", "site.photos/solids.json": "site.photos/later.json"}  # one tells nothing without the other
PAIRS |= {b: a for a, b in PAIRS.items()}


def _named(name, b):
    """A change, as the list of steps tells it."""
    return " ".join([name, *(str(b[k]) for k in ("name", "photo", "camera") if b.get(k)), *map(str, b.get("names", [])[:3])])[:200]


def _alone(h, name, b):
    """A tool that changes something, for `ai._done`: a step of the server instead of one in the files. Those done at once hold the lock."""
    brief = name in ai.BRIEF
    if brief:
        h.take("", "")  # what others wrote before
    zone = ai._zoned(h).get(h.who) if brief else None  # as it was given, before the tool works
    try:
        out = getattr(ai, "_" + name)(h, b)
        far = zone is not None and ai._outside_zone(h.kept(h.trial), ai._files(h), zone)
    except Exception:
        if brief:
            h.put_back()
        raise
    if far:
        h.put_back()
        raise ValueError(f"outside the zone of {h.who}: {'; '.join(far[:8])}. Nothing was changed; ask an AI whose zone holds it, or whose thing it is")
    h.take(h.who, _named(name, b))
    return out


ai._kept = _alone


def _holds(path, v):
    with contextlib.suppress(OSError, ValueError):
        return json.loads(path.read_text(encoding="utf-8")) == v
    return False


def _link(a, b):
    b.parent.mkdir(parents=True, exist_ok=True)
    b.unlink(missing_ok=True)
    os.link(a, b)  # no file is written over here, only replaced: the other name keeps what it was


class Bridge(Handler):
    key, protocol_version = "", "HTTP/1.0"
    lock_of_takes, takes, numbers, at_work = threading.Lock(), [], itertools.count(1), {}  # for the plan and all its trials
    seen = {}  # which files there were when last put or taken, of the plan and of each trial

    def known(self):
        if not hmac.compare_digest(self.headers.get("X-Bridge", "").encode(), self.key.encode()):
            return bool(self.reply(401, {"errors": ["not here"]}))
        if self.headers.get("X-Cameras") != "yes":  # who asks may not see through the linked cameras: only what was taken from them as a photo
            self.frigate = None
            if self.path.startswith("/api/best") or self.path.startswith("/api/shot.svg") and "camera=" in self.path:
                return bool(self.reply(403, {"errors": ["the images of the cameras are not shown here"]}))
        return True

    def do_GET(self):
        self.known() and super().do_GET()

    def do_PUT(self):
        if self.known():
            with self.working("the page", "on the page"):
                super().do_PUT()

    def do_POST(self):
        if not self.known():
            return
        if self.path == "/mcp":
            return self.reply(404, {"errors": ["not here"]})
        if not self.path.startswith("/bridge/"):
            with self.working("the page", "on the page"):
                return super().do_POST()
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        work = {"put": self.put, "call": self.call, "did": self.did, "saw": self.saw, "trials": self.are, "took": self.took, "place": self.place, "remarks": self.remarks, "tools": self.tools}[self.path[8:]]
        try:
            self.reply(200, work(b))
        except WRONG as e:
            self.reply(200, {"error": ai._advised(e), "takes": self.mine})

    # --- the files, and what is written in them

    mine = ()  # the changes of this request, by number

    def stand(self, n):
        """The state of the plan, or of the trial `n`: a request changes that of its own."""
        return self.trials[n]["state"] if n else vars(type(self))

    def home(self):
        return Path(type(self).path_of_site).parent.parent

    def kept(self, n):
        """The files as they were when last put or taken, under other names."""
        return self.home() / "last" / (n or "main")

    def files_of(self, path):
        folder = Path(path).parent / "site.photos"
        out = {"site.json": Path(path)} if os.path.exists(path) else {}
        for d, said in ((folder, "site.photos/"), (folder / "plans", "site.photos/plans/")):
            with contextlib.suppress(FileNotFoundError), os.scandir(d) as L:
                out.update({said + o.name: Path(o.path) for o in L if o.is_file() and not o.name.endswith(".new")})
        return out

    def stamps(self, path):
        return {k: (s.st_ino, s.st_mtime_ns, s.st_size) for k, p in self.files_of(path).items() for s in [p.stat()]}

    def take(self, who, what, n=None):
        """What was written since the last time, put aside for the server. Whose it is, when somebody else's: that of the tool that wrote it."""
        n = self.trial if n is None else n
        o = self.stand(n)
        with o["lock"]:
            path, had = o["path_of_site"], self.seen.get(n or "", {})
            now = self.stamps(path)
            changed = {k for k in {*had, *now} if had.get(k) != now.get(k)}
            if not changed:
                return
            here, last = Path(path).parent, self.kept(n)
            own = self.at_work.get(threading.get_ident(), (0, 0, ()))[2]
            wrote = {os.path.realpath(here / k) for k in changed}
            if not wrote & set(own):
                who, what = next(((w, t) for w, t, its in list(self.at_work.values()) if wrote & set(its)), (who, what))
            at = next(self.numbers)
            to = self.home() / "out" / str(at)
            for k in {*changed, *(PAIRS[k] for k in changed if k in PAIRS)}:
                if k.endswith(".json"):
                    for a, side in ((last / k, "was"), (here / k, "now")):
                        if a.exists():
                            _link(a, to / side / k)
                elif k in now:
                    _link(here / k, to / "images" / k.split("/", 1)[1])
            gone = [k.split("/", 1)[1] for k in changed if k not in now and not k.endswith(".json")]
            self.see(n, now, changed)
            with self.lock_of_takes:
                self.takes.append({"n": at, "trial": n or "", "who": who, "what": what, "gone": gone})
            if threading.get_ident() in self.at_work:
                self.mine = (*self.mine, at)

    def see(self, n, now, changed):
        here, last = Path(self.stand(n)["path_of_site"]).parent, self.kept(n)
        for k in changed:
            if k.endswith(".json"):
                _link(here / k, last / k) if k in now else (last / k).unlink(missing_ok=True)
        self.seen[n or ""] = now

    def put_back(self):
        """Stopped halfway, or out of the zone: nothing of it stays. Only for who holds the lock since `take`."""
        here, last, now = Path(self.path_of_site).parent, self.kept(self.trial), self.stamps(self.path_of_site)
        had = self.seen.get(self.trial or "", {})
        for k in {k for k in {*had, *now} if had.get(k) != now.get(k) and k.endswith(".json")}:
            ai._same(last / k, here / k) if (last / k).exists() else (here / k).unlink(missing_ok=True)

    @contextlib.contextmanager
    def working(self, who, what):
        me, its = threading.get_ident(), set()
        sitefile.WATCH[me], self.at_work[me] = (its, set()), (who, what, its)
        try:
            yield
        finally:
            self.take(who, what)
            if self.trial:  # what is said of a thing is kept beside the plan itself
                self.take(who, what, "")
            del sitefile.WATCH[me], self.at_work[me]

    def of(self, b):
        """This request is for a trial, or for the plan."""
        if n := b.get("trial"):
            self.enter(n)

    def are(self, b):
        """Which trials there are, {number: whose}."""
        for n in [n for n in self.trials if n not in b["trials"]]:
            self.seen.pop(n, None)
            ai.solid_ai.forget(self.trials.pop(n)["state"]["path_of_site"])
            for d in (self.home() / n, self.home() / "last" / n):
                shutil.rmtree(d, ignore_errors=True)
        for n, who in b["trials"].items():
            if n not in self.trials:
                self.trials[n] = {"who": who, "began": time.time(), "state": trial.state(str(self.home() / n / "site.json"))}
        return {}

    def put(self, b):
        """The files as the server has them. Refused when something was written here that it has not taken in yet."""
        self.of(b)
        files, images = b["files"], b["images"]
        with self.lock:
            before = len(self.takes)
            self.take("", "")
            if len(self.takes) != before:
                return {"again": True}
            here = Path(self.path_of_site).parent
            (here / "site.photos").mkdir(parents=True, exist_ok=True)
            for whole, apart in (("site.json", materials.apart), ("site.photos/solids.json", solid.apart)):
                if files.get(whole) is not None:
                    files[whole], files[PAIRS[whole]] = apart(files[whole])
                    if files[PAIRS[whole]] == sitefile.ASIDE[PAIRS[whole]]:
                        files[PAIRS[whole]] = None
            for k in files:
                (here / k).parent.mkdir(parents=True, exist_ok=True)
            for k, frm in images.items():
                to = here / "site.photos" / k
                if frm:
                    _link(frm, to.with_name(to.name + ".new"))
                    os.replace(to.with_name(to.name + ".new"), to)
                else:
                    to.unlink(missing_ok=True)
            # what was written here comes back as it is: not written again, or the page would take it for the work of someone else
            held = {k for k, v in files.items() if v is not None and _holds(here / k, v)}
            trial.put(self.path_of_site, {k: v for k, v in files.items() if k not in held or files.get(PAIRS.get(k)) is not None and PAIRS[k] not in held})
            now, had = self.stamps(self.path_of_site), self.seen.get(self.trial or "", {})
            self.see(self.trial, now, {k for k in {*had, *now} if had.get(k) != now.get(k)})
        return {}

    def by_hand(self, n):
        """What nobody at work here wrote."""
        if not self.at_work and (not n or n in self.trials):
            self.take("by hand", "files", n)

    def took(self, b):
        if "of" in b:
            self.by_hand(b["of"])
        with self.lock_of_takes:
            out = self.takes[:]
            self.takes.clear()
        return {"takes": out}

    # --- the tools

    def call(self, b):
        self.of(b)
        self.who = b["who"]
        asked = ai._asked(b["name"], b["args"])
        asked.pop("who", None)
        with self.working(self.who, _named(b["name"], asked)):
            out = ai._noted(self, b["name"], asked)
            if out[0].get("type") != "image" and (said := ai._remarks_for(self)):
                out = [{**out[0], **said}, *out[1:]]
        return {"out": out, "takes": self.mine}

    def place(self, b):
        """The zone of an AI that begins, given as for any tool that changes something."""
        self.who = b["who"]
        with self.working(self.who, "zones"), self.lock:
            ai._place(self, b["name"])
        return {}

    def remarks(self, b):
        self.who = b["who"]
        with self.working(self.who, "remarks"):
            return ai._remarks_for(self)

    def tools(self, _b):
        return {"first": ai.START, "tools": ai.answer(self, {"id": 1, "method": "tools/list"})["result"]["tools"], "reads": ai.READS, "quick": ai.QUICK}

    def saw(self, b):
        """Pictures of `beside` that the server made: what they showed, to whom."""
        self.of(b)
        self.who = b["who"]
        with self.working(self.who, "beside"):
            ai.solid_ai.saw(self, b["shots"], b["nowhere"])
        return {}

    def did(self, b):
        """What the server did by itself, for who follows: a tool, the parts of photos looked at, the pictures given, the holes found."""
        self.of(b)
        self.who, act = b["who"], b.get("act")
        if "holes" in b:  # those found before stay, but where they were looked for again
            with self.lock:
                self.holes[:] = b["holes"] + [o for o in self.holes if b["zone"] and not ai.inside(b["zone"], *o["place"])]
            return {}
        for c in b.get("looks", []):
            self.looked({"id": c["id"]}, "/api/photo/" + c["id"], c["box"], tool=act["tool"])
        with contextlib.suppress(OSError, ValueError):
            ai._given(self, act["tool"], act.get("about", []), [{"type": "image", "data": p} for p in b.get("pictures", [])], False)
        t = time.time()
        self.acts.append({"t": max(t, self.acts[-1]["t"] + 1e-4) if self.acts else t, **({"who": self.who} if self.who else {}), **act})
        del self.acts[:-2000]
        return {}


def main(argv):
    told = dict(a[2:].split("=", 1) for a in argv if a.startswith("--") and "=" in a)
    path, = (a for a in argv if not a.startswith("--"))
    files = told.get("files")
    if not files:  # without a folder of its own a tool would read any file: an empty one
        files = str(Path(path).parent.parent / "no-files")
        os.makedirs(files, exist_ok=True)
    s = Server(("127.0.0.1", 0), type("B", (Bridge,), {**trial.state(path), "key": os.environ.get("BRIDGE_KEY", ""), "frigate": told.get("frigate") or None, "files": files, "workers": int(told.get("workers", 1)), "trials": {}}))
    if len(s.RequestHandlerClass.key) < 16:
        raise SystemExit("BRIDGE_KEY is missing")
    threading.Thread(target=lambda: (sys.stdin.read(), os._exit(0)), daemon=True).start()  # what started it is gone
    print(s.server_port, flush=True)
    s.serve_forever()


if __name__ == "__main__":
    main(sys.argv[1:])
