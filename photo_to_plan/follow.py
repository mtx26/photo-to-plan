"""The work of an AI, followed on a page made to look at only: what it looks at, what it clicked, placed, moved or gave up, one
thing after the other, each shown again when it is chosen.

`Follower` records an editor (`film.Recorder`: it only reads, and can start or stop while the editor works) and tells each change in
facts, worked out from the files before and after. Nothing is supposed: what no file and no tool says is not told.
"""
import bisect
import collections
import functools
import gzip
import json
import math
import re
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

from .ai import SAID
from .editor import PICTURES, Handler
from .editor import page as page_of_the_editor
from .film import Recorder, action, checked, numbers

MOVED_M = .02  # a mark that moves less has not moved
MOST = 30  # things named in one fact; `n` says how many there are
SENT = 400  # events given at once: the latest


def _named(L):
    return {o["id"]: o for o in L}


def _fact(does, L, by=None):
    L = sorted(L, key=lambda o: -o[by]) if by else L
    return [{"does": does, "n": len(L), "what": L[:MOST]}] if L else []


def _box(c, P):
    """The part of a photo that shows these clicks: [left, top, width]."""
    W, H = c["image"]
    X, Y = zip(*(p["image"] for p in P))
    w = min(W, max(W / 4, (max(X) - min(X)) * 1.5, (max(Y) - min(Y)) * 1.5 * W / H))
    return [round((min(X) + max(X) - w) / 2, 1), round((min(Y) + max(Y) - w * H / W) / 2, 1), round(w, 1)]


def _clicks(old, new, name):
    """What became of the clicks of each photo."""
    done = {"clicked": [], "corrected": [], "renamed": [], "unclicked": []}
    for k, c in new.items():
        key = lambda p: (p["mark"], p.get("at"))
        a, b = ({key(p): p for p in o.get("marks", [])} for o in (old.get(k, {}), c))
        there = {tuple(p["image"]): m for m, p in a.items()} if old.get(k, {}).get("was") == c.get("was") else {}
        told = {m: [] for m in done}
        gone = set(a) - set(b)
        for m, p in b.items():
            one = {"mark": m[0], "name": name(m[0]), **({"at": m[1]} if m[1] else {}), "image": p["image"]}
            before = there.get(tuple(p["image"]))
            if m not in a and before in gone:
                gone.discard(before)
                told["renamed"].append({**one, "was": name(before[0])})
            elif m not in a:
                told["clicked"].append(one)
            elif there and a[m]["image"] != p["image"]:
                told["corrected"].append({**one, "px": round(math.dist(a[m]["image"], p["image"]), 1)})
        told["unclicked"] = [{"mark": m[0], "name": name(m[0]), "image": a[m]["image"]} for m in gone]
        for does, L in told.items():
            if L:
                done[does].append({"photo": k, "in": c["name"], "n": len(L), "marks": L[:MOST], "box": _box(c, L)})
    return [{"does": does, "n": sum(o["n"] for o in L), "what": L} for does, L in done.items() if L]


def facts(before, after):
    """What changed from one state of the work to the next, the most telling first."""
    (sa, pa, ma), (sb, pb, mb) = ((s["site"]["site"], _named(s["photos"]["photos"]), s["marks"]) for s in (before, after))
    A, B, Pn = _named(ma["marks"]), _named(mb["marks"]), {}
    name = lambda k: (B.get(k) or A.get(k) or {}).get("name", k)
    one = lambda m, **k: {"mark": m["id"], "name": m["name"], **({"margin_m": m["margin_m"]} if "margin_m" in m else {}), **k}
    laid = lambda c: "metres_px" in c if c.get("view") == "above" else "x" in c and "yaw_deg" in c
    photo = lambda c: {"photo": c["id"], "name": c["name"]}
    size = lambda t: json.dumps({**t, "marks": sorted(t["marks"]) if t["kind"] == "apart" else t["marks"]}, sort_keys=True)
    ties = [collections.Counter(map(size, m.get("ties", []))) for m in (ma, mb)]
    told = lambda L: [{"kind": t["kind"], "marks": [name(k) for k in t["marks"]], **({"metres": t["metres"]} if "metres" in t else {})} for t in map(json.loads, L.elements())]
    sure = lambda m: "x" in m and m.get("sure")
    both = [(A[k], m) for k, m in B.items() if k in A]
    out = _fact("photos_added", [photo(c) for k, c in pb.items() if k not in pa]) + _fact("photos_removed", [photo(c) for k, c in pa.items() if k not in pb])
    out += _fact("set_right", [photo(c) for k, c in pb.items() if k in pa and c.get("was") != pa[k].get("was")])
    out += _clicks(pa, pb, name)
    out += _fact("photos_placed", [photo(c) for k, c in pb.items() if laid(c) and not laid(pa.get(k, {}))]) + _fact("photos_lost", [photo(c) for k, c in pb.items() if laid(pa.get(k, {})) and not laid(c)])
    out += _fact("placed", [one(m) for k, m in B.items() if "x" in m and "x" not in A.get(k, {})]) + _fact("lost", [one(m) for a, m in both if "x" in a and "x" not in m])
    out += _fact("moved", [one(m, by_m=round(d, 2), was=[a["x"], a["y"]]) for a, m in both if "x" in a and "x" in m and (d := math.dist((a["x"], a["y"]), (m["x"], m["y"]))) >= MOVED_M], "by_m")
    out += _fact("surer", [one(m) for a, m in both if sure(m) and not sure(a)]) + _fact("less_sure", [one(m) for a, m in both if sure(a) and "x" in m and not sure(m)])
    out += _fact("forgotten", [one(m) for k, m in A.items() if k not in B])
    out += _fact("known", told(ties[1] - ties[0])) + _fact("no_longer_known", told(ties[0] - ties[1]))
    out += _fact("fixed", [one(m) for k, m in B.items() if m.get("ground") and m["ground"] != A.get(k, {}).get("ground")])
    for part in ("elements", "openings"):
        a, b = _named(sa[part]), _named(sb[part])
        form = lambda o: o.get("shape") or (o["x"], o["y"], o["width_m"])
        thing = lambda o: {"thing": o["id"], "name": o["name"]}
        out += _fact("drawn", [thing(o) for k, o in b.items() if k not in a]) + _fact("erased", [thing(o) for k, o in a.items() if k not in b])
        out += _fact("drawn_again", [thing(o) for k, o in b.items() if k in a and form(o) != form(a[k])])
    a, b = _named(sa["cameras"]), _named(sb["cameras"])
    pose = lambda c: [c.get(k) for k in ("x", "y", "height_m", "yaw_deg", "pitch_deg", "focal_px")]
    return out + _fact("camera_placed", [{"camera": k, "name": c["name"]} for k, c in b.items() if pose(c) != pose(a.get(k, {})) and "yaw_deg" in c])


def counts(s):
    P, M = s["photos"]["photos"], s["marks"]["marks"]
    at = [m for m in M if "x" in m]
    return {"photos": len(P), "photos_placed": sum(("metres_px" if c.get("view") == "above" else "yaw_deg") in c for c in P), "marks": len(M), "marks_placed": len(at),
            "sure": sum(bool(m.get("sure")) for m in at), "drawn": len(s["site"]["site"]["elements"]) + len(s["site"]["site"]["openings"])}


class Follower(Recorder):
    """Records an editor, and tells its work. `base` None: a recording made before is told, and nothing is read."""

    def __init__(self, folder, base, cameras=False):
        super().__init__(folder, base or "")
        self.cameras = cameras  # whether the images of the cameras an AI looked at are given too
        self.events, self.files, self.given, self.lock = [], {}, set(), threading.Lock()
        self.state_now = self.busy = self.away = self.doing = None  # the state the next event finds; since when it calculates, or does not answer; the tool at work
        log = self.folder / "actions.jsonl"
        for line in log.read_text(encoding="utf-8").splitlines(keepends=True) if log.exists() else ():
            if line.endswith("\n"):
                self.heard(action(line))
        self.last = max((e["look"] for e in self.events if e["type"] == "look"), default=0)
        self.acted = max((e["t"] for e in self.events if e["type"] == "act"), default=0)
        self.shown = max((e["given"] for e in self.events if e["type"] == "given"), default=0)

    def note(self, **k):
        super().note(**k)
        self.heard({"t": round(time.time(), 2), **k})

    @functools.lru_cache(8)
    def state(self, name):
        return checked(name, json.loads(gzip.decompress((self.folder / "states" / name).read_bytes())))

    def file(self, href, t):
        """The image as it was then."""
        kept = self.files.get(href, [])
        return kept[max(0, bisect.bisect_right([at for at, _ in kept], t) - 1)][1] if kept else None

    def heard(self, e):
        """One line of the recording becomes an event of the page."""
        with self.lock:
            if e["type"] == "image":
                self.images.setdefault(e["href"], None)
                if self.cameras or e["href"].startswith(("/api/photo/", "/api/given/")):  # this page may be seen from elsewhere: those of the cameras only when asked
                    self.files.setdefault(e["href"], []).append((e["t"], e["file"]))
                    self.given.add(e["file"])
            elif e["type"] == "look":
                k = e["look"]
                if any(o["type"] == "look" and o["look"] == k["n"] for o in reversed(self.events[-3000:])):
                    return  # one started again reads the last looks again
                self._add(e["t"], type="look", look=k["n"], photo=k["id"], href=k["href"], box=k["box"])
            elif e["type"] == "given":
                o = e["given"]
                if any(k["type"] == "given" and k["given"] == o["n"] for k in reversed(self.events[-3000:])):
                    return
                self._add(e["t"], type="given", given=o["n"], tool=o["tool"], about=o["about"], size=o["size"], href=o["href"])
            elif e["type"] == "act":
                if not numbers(e["act"]["t"]):
                    raise ValueError(f"not a time: {e['act']['t']}")
                self._add(e["act"]["t"], type="act", **{k: v for k, v in e["act"].items() if k in ("tool", "about", "tries", "took_s", "error", *SAID)})  # an act tells nothing of the plan
            elif e["type"] == "worked":
                self._add(e["t"], type="act", took_s=e["took_s"])
            elif e["type"] == "state":
                new = self.state(e["file"])
                old, self.state_now = self.state_now, e["file"]
                if not old:
                    self._add(e["t"], type="start", counts=counts(new))
                    for o in self.events[:-1]:
                        o["before"] = True  # looked at before anyone followed: nobody knows when
                    self.events.insert(0, self.events.pop())
                    for n, o in enumerate(self.events):
                        o["n"], o["state"] = n, e["file"]
                elif F := facts(self.state(old), new):
                    self._add(e["t"], type="change", facts=F, counts=counts(new))

    def _add(self, t, /, **k):
        self.events.append({**k, "n": len(self.events), "t": t, "state": self.state_now})

    def step(self):
        try:
            live = super().step()
        except (OSError, ValueError, KeyError):
            self.away = self.away or time.time()
            raise
        self.away = None
        if self.busy and not live["busy"] and "acts" not in live and (s := time.time() - self.busy) >= 2:
            self.note(type="worked", took_s=round(s))  # a long calculation has ended; from 0.7 on, the tool tells it itself
        self.busy = (self.busy or time.time()) if live["busy"] else None
        self.doing = live.get("doing")
        return live

    def told(self, after):
        with self.lock:
            L = [{**e, **({"image": self.file(e["href"], e["t"])} if "href" in e else {})} for e in self.events[max(after + 1, len(self.events) - SENT):]]
        return {"now": time.time(), "live": bool(self.base), "away_since": self.away, "busy_since": self.busy, "doing": self.doing, "events": L}

    def seen(self, name, t):
        """A state for the page: the plan, the photos with their clicks and the image each had, the marks."""
        s = self.state(name)
        P = [{**{k: c[k] for k in ("id", "name", "image", "view", "x", "y", "yaw_deg", "focal_px", "metres_px", "turn_deg", "marks") if k in c}, "file": self.file("/api/photo/" + c["id"], t)} for c in s["photos"]["photos"]]
        return {"site": s["site"]["site"], "photos": P, "marks": [{k: m[k] for k in ("id", "name", "x", "y", "margin_m", "sure") if k in m} for m in s["marks"]["marks"]]}


def page():
    """The page, with the plan drawn as the editor draws it: the same lines of code, taken from its page."""
    own, his = Path(__file__).with_name("follow.html").read_text(encoding="utf-8"), page_of_the_editor()
    lines = [re.search(rf"^(?:const|let) {k} = .*$", his, re.M)[0] for k in ("LOOK", "RANK", "SAW", "drawn", "STUFF", "q", "list", "cm", "TOOL", "toolSaid", "VIEWS")]
    return own.replace("/* DRAWING */", "\n".join([*lines, *(re.search(rf"^function {k}\(.*?^}}$", his, re.M | re.S)[0] for k in ("dressed", "corners", "detailed", "planSvg", "marksSvg", "actSaid"))]), 1)


class Follow(Handler):
    follower = None

    def do_GET(self):
        if not self.local():
            return
        f = self.follower
        if self.path.partition("?")[0] == "/":
            self.reply(200, page().encode(), "text/html")
        elif m := re.fullmatch(r"/api/follow\?after=(-?\d{1,9})", self.path):
            self.reply(200, f.told(int(m[1])))
        elif (m := re.fullmatch(r"/api/then/(\d{1,9})", self.path)) and int(m[1]) < len(f.events) and f.events[int(m[1])]["state"]:
            e = f.events[int(m[1])]
            self.reply(200, f.seen(e["state"], e["t"]))
        elif (m := re.fullmatch(r"/api/image/([0-9a-f]{16})", self.path)) and m[1] in f.given:
            data = (f.folder / "images" / m[1]).read_bytes()
            self.reply(200, data, next((k for k, start in PICTURES.items() if data.startswith(start)), "application/octet-stream"), '"' + m[1] + '"')
        else:
            self.reply(404, {"errors": ["not here"]})

    def do_POST(self):
        self.reply(403, {"errors": ["this page is to look at only"]})

    do_PUT = do_DELETE = do_POST


def server(folder, base=None, port=8379, cameras=False):
    f = Follower(folder, base, cameras)
    if not base and not f.events:
        raise ValueError(f"{folder}: nothing recorded yet")
    if base:
        threading.Thread(target=f.run, daemon=True).start()
    return ThreadingHTTPServer(("127.0.0.1", port), type("F", (Follow,), {"follower": f}))
