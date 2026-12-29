"""The site editor: a local web page that draws the plan of a site, over photos if any, shows the walking model it becomes
and fits its cameras, served by this program.

Walkable ground, camera fit, ways and checks are computed here by the same code as any program that reads the plan.
It listens on this machine only; `Remote` gives the tools of an AI, and nothing else, to who holds a token.
"""
import base64
import concurrent.futures
import functools
import gzip
import hashlib
import hmac
import importlib.util
import io
import json
import math
import os
import re
import sys
import threading
import time
import types
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import ai, best, fixed, lens, materials, model, net, photos, share, solid, things, trial
from . import site as sitefile
from .camera import bent, curve, unbent
from .fit import fit
from .ground import Ground
from .walk import inside, near, outline

PAGE = Path(__file__).with_name("editor.html")
PILLOW = importlib.util.find_spec("PIL") is not None  # without it, images are kept as they come and nothing sets them right
MONTH = 30 * 86400  # seconds: how far back Frigate is asked
TRIED = 5  # ways to put an image together tried closely before a real one is kept as it is
LOOKS = 2000  # where an AI looked is kept in memory only, the latest: it looks at all its photos, then clicks in them
LOCAL = ("127.0.0.1", "localhost")
PICTURES = {"image/jpeg": b"\xff\xd8", "image/png": b"\x89PNG"}  # how each begins
PICTURE_BYTES = 50_000_000


def page():
    """The page of the editor, one file, with what draws the plan in detail in it."""
    said = lambda v: json.dumps(v, ensure_ascii=False, separators=(",", ":"))
    labels = {k: [m["en"], m["fr"]] for k, m in things.THINGS.items()}
    return PAGE.read_text(encoding="utf-8").replace("/* THINGS */", said(labels), 1).replace("/* DRAWING */", f"const VIEWS = {said(things.views())};\n" + PAGE.with_name("drawing.js").read_text(encoding="utf-8"), 1)


def twins(site):
    """What is drawn twice: an outline from a survey and the same thing measured again, for instance. The ground is left
    out: what stands on it follows its edge."""
    far = lambda p, R: min(math.dist(p, (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))) for a, b in zip(R, R[1:]) for t in
                           [max(0, min(1, ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / (math.dist(a, b) ** 2 or 1)))])
    near, L, out = {**sitefile.SETTINGS, **site.get("settings", {})}["twin_m"], [], []
    for e in site["elements"]:
        if e["does"] != "ground":
            P = [list(p) for p in outline(e["shape"])]
            P += [] if e["does"] == "line" else P[:1]
            box = [f(p[k] for p in P) for f in (min, max) for k in (0, 1)]
            L.append((e, P, box, min(near, math.dist(box[:2], box[2:]) / 4)))  # small things stand close without being one
    for i, (a, P, p, small) in enumerate(L):
        for b, Q, q, less in L[i + 1:]:
            if abs(p[0] - q[0]) > small:  # told at once for nearly all of them
                continue
            off = min(small, less)
            if all(abs(u - v) <= off for u, v in zip(p, q)) and all(far(x, Q) <= off for x in P) and all(far(x, P) <= off for x in Q):
                out.append({"id": b["id"], "en": f"{b['name']} and {a['name']} are drawn at the same place: one thing drawn twice?",
                            "fr": f"{b['name']} et {a['name']} sont dessinés au même endroit : une seule chose dessinée deux fois ?"})
    return out


def _box(P):
    return [f(p[k] for p in P) for f in (min, max) for k in (0, 1)]


def _close(p, q, most):
    """Whether two boxes are no farther than that from one another."""
    return p[0] - most <= q[2] and q[0] - most <= p[2] and p[1] - most <= q[3] and q[1] - most <= p[3]


@functools.lru_cache(maxsize=4096)  # a change works out again only the pairs it touches
def _strips(P, Q, most):
    """Where the sides of two grounds run side by side with a strip between them, by whether both cover it: (how wide, x, y, how long). Only to be read."""
    p, q, found = _box(P), _box(Q), {True: [], False: []}
    sides = lambda P, q: [(a, b, l, box) for a, b in zip(P, P[1:] + P[:1]) if (l := math.dist(a, b)) and _close(box := _box((a, b)), q, most)]
    near_q = sides(Q, p)
    for a, b, l, r in sides(P, q):
        u = [(b[k] - a[k]) / l for k in (0, 1)]
        for c, d, m, o in near_q:
            v = [(d[k] - c[k]) / m for k in (0, 1)]
            if abs(u[0] * v[1] - u[1] * v[0]) > .3 or not _close(r, o, most):  # they do not run the same way
                continue
            t0, t1 = sorted((z[0] - a[0]) * u[0] + (z[1] - a[1]) * u[1] for z in (c, d))
            t0, t1 = max(0, t0), min(l, t1)
            n = math.ceil(max(0, min(200, (t1 - t0) / most)))  # pieces as long as the widest gap, for a strip may close, or be covered, further on; longer along a side of kilometres, drawn by mistake
            for j in range(n):
                t = t0 + (t1 - t0) * (j + .5) / n
                x, y = (a[k] + t * u[k] for k in (0, 1))
                w = (c[0] - x) * v[1] - (c[1] - y) * v[0]  # from there to the other side
                mid = x + w * v[1] / 2, y - w * v[0] / 2
                if model.SEAM < abs(w) <= most and (both := inside(P, *mid)) == inside(Q, *mid):
                    found[both].append((abs(w), *mid, (t1 - t0) / n))
    return found


def gaps(site):
    """Two grounds whose edges run side by side with a narrow strip between them, that neither covers or that both do: they were meant to touch."""
    s, out = {**sitefile.SETTINGS, **site.get("settings", {})}, []
    most = s["gap_m"]
    A = [(e, P, _box(P), e["does"] == "line") for e in site["elements"] if e.get("look") != "invisible" for P in [tuple(tuple(p) for p in outline(e["shape"]))]]
    G = [a for a in A if a[0]["does"] in ("ground", "go_around") and "thing" not in a[0] and "height_m" not in a[0]]
    for i, (e, P, p, _) in enumerate(G):
        for o, Q, q, _ in G[i + 1:]:
            if not _close(p, q, most):
                continue
            found = _strips(P, Q, most)
            for both, L in found.items():
                if both and (e.get("look") == o.get("look") or o.get("id") in e.get("laps", ()) or e.get("id") in o.get("laps", ())):  # of one material: it does not show; or told to go over
                    continue
                if not both and L:  # something else is drawn there: a border, a wall, a lawn under two paths
                    other = [(g, R, line) for g, R, r, line in A if g is not e and g is not o and _close(p, r, most) and _close(q, r, most)]
                    L = [z for z in L if not any(near(R, *z[1:3]) <= max(z[0], g.get("thickness_m", 0)) / 2 + model.SEAM if line else inside(R, *z[1:3]) for g, R, line in other)]
                if (long := sum(z[3] for z in L)) < max(s["gap_long_m"], 2 * max((z[0] for z in L), default=0)):  # they meet at a corner only
                    continue
                w, x, y, _ = max(L)  # where it is the widest
                out.append({"id": o["id"], "with": e["id"], "en": f"{o['name']} and {e['name']} {'overlap by' if both else 'leave a gap of'} {w:.2f} m at [{x:.2f}, {y:.2f}], along {long:.1f} m: if they touch there, give both the same points",
                            "fr": f"{o['name']} et {e['name']} {'se chevauchent sur' if both else 'laissent un vide de'} {w:.2f} m en [{x:.2f}, {y:.2f}], le long de {long:.1f} m : s'ils se touchent là, leur donner les mêmes points"})
    return out


def check(site, heights=None):
    """Everything the page draws after a change: what is wrong, where one can walk, what each camera sees. `heights`: those of `Ground`."""
    errors = sitefile.errors(site)
    if errors:
        return {"errors": errors}
    g = Ground(site, heights=heights)
    cells = bytes(c | (4 if k in g.seen else 0) for k, c in enumerate(g.c))
    return {"errors": [], "problems": g.problems + twins(site) + gaps(site), "made": g.made, "settings": g.set, "grid": {"w": g.w, "h": g.h, "step_m": g.step, "cells": base64.b64encode(cells).decode()},
            "passages": [{k: p[k] for k in ("id", "x", "y", "angle_deg", "joins", "seen_by")} for p in g.passages], "sees": g.sees}


def _check(site, heights="{}"):
    return check(sitefile.parsed(site), json.loads(heights))


@share.once(2)
def _checked(site, workers, heights="{}"):
    return share.run(workers, _check, site, heights)


def checked(site, workers=1, heights=None):
    """`check`, worked out again only when the plan changes: the page asks for it after each click. Only to be read."""
    return _checked(json.dumps(site) if sitefile.errors(site) else sitefile.text(site), workers, json.dumps(heights or {}))  # as its file: read and written much sooner


def _above(models):
    """What the page needs of each model, [(its name, itself as text)], and what tells it from another."""
    return [(hashlib.sha1((name + text).encode()).hexdigest()[:12], {"view": things.view(m), "name": [m.get("en") or name, m.get("fr") or name], "size": things.usual(m), "parts": len(m["parts"])})
            for name, text in models for m in [json.loads(text)]]


ABOVE = {}  # what `_above` said of each, kept


def _all_above(models, workers=1):
    """`_above`, of what was not asked before: after a start that is every model, too long for the process that answers the AIs."""
    new = [q for q in models if q not in ABOVE]
    lots = [new[i:i + 32] for i in range(0, len(new), 32)]
    for lot, wait in [(lot, share.ask(workers, _above, lot) if len(new) > 8 else functools.partial(_above, lot)) for lot in lots]:
        ABOVE.update(zip(lot, wait()))
    out = [ABOVE[q] for q in models]
    for q in list(ABOVE)[:-4096]:
        ABOVE.pop(q, None)
    return out


SENT = {}  # which models a page has, by the name given to the lot


def _apart(site, has, workers=1):
    """The plan and its models for the page. They weigh far more than the plan and few change at a time: a page that says which it has gets the others, and the names of all."""
    T = site.get("things", {})
    seen = dict(zip(T, _all_above([(k, json.dumps(materials.plain(site, m))) for k, m in T.items()], workers)))
    now = {k: tag for k, (tag, _) in seen.items()}
    lot = hashlib.sha1(json.dumps(now).encode()).hexdigest()[:12]
    old = SENT.get(has)
    SENT[lot] = now
    for k in list(SENT)[:-40]:
        SENT.pop(k, None)
    new = [k for k in T if old is None or old.get(k) != now[k]]
    return {"site": site if old is None or not T else {**site, "things": {k: T[k] for k in new}}, "models": {k: seen[k][1] for k in new}, "has": lot, "stuff": {k: materials.afar(materials.token(k, m)) for k, m in site.get("materials", {}).items()}, **({} if old is None else {"names": list(T)})}


@functools.lru_cache(maxsize=2)
def _step(path, _version):  # asked every second, worked out again only when a file changes
    return photos.step(photos.load(path), ai._site(types.SimpleNamespace(path_of_site=path)), PILLOW)


# The plan drawn over an image, by what each thing does: the colours of the page.
SEEN = {"enclosed": "#ff453a", "line": "#ff9f0a", "closed": "#ffd60a", "go_around": "#30d158", "covered": "#bf5af2", "ground": "#64d2ff", "movable": "#aeaeb2"}


def view(site, c, height=lambda x, y: 0):
    """The plan as a camera, or a photo, should see it, to lay over its image: if it is fitted right, the lines of the
    plan lie on the things of the image. Also where its clicked points fall, and its straight things made straight."""
    W, H = c["image"]
    out = {"plan": [], "points": [], "lines": []}
    if photos.laid(c):
        eye, far = photos.eye(c), c.get("range_m", 20) * 1.5 if c.get("view") != "above" else math.inf
        for e in site["elements"]:
            P = outline(e["shape"])
            P, piece = (P if e["does"] == "line" else P + P[:1]), []
            for a, b in zip(P, P[1:]):
                n = min(4000, max(1, int(math.dist(a, b) / .25)))  # a kilometre at most: a point placed far away by mistake
                for i in range(n + 1):
                    x, y = a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n
                    uv = eye.project(x, y, height(x, y)) if math.dist((x, y), (c["x"], c["y"])) < far else None
                    if uv and -W / 4 < uv[0] < W * 1.25 and -H / 4 < uv[1] < H * 1.25:
                        piece.append([round(v, 1) for v in uv])
                    elif piece:
                        out["plan"].append({"id": e["id"], "does": e["does"], "points": piece})
                        piece = []
            if piece:
                out["plan"].append({"id": e["id"], "does": e["does"], "points": piece})
        out["points"] = [(lambda uv: uv and [round(v, 1) for v in uv])(eye.project(*p["ground"], height(*p["ground"]))) for p in c.get("points", [])]
    cu, cv = c.get("centre") or (W / 2, H / 2)
    bend, tube = c.get("distortion", 0), curve(c.get("lens"), c.get("focal_px", 0))
    for L in c.get("lines", []) + c.get("uprights", []):  # the straight line through its ends, as this lens draws it
        (ax, ay), (bx, by) = (unbent(u - cu, v - cv, bend, W, tube) for u, v in (L[0], L[-1]))
        bow = [bent(ax + (bx - ax) * i / 24, ay + (by - ay) * i / 24, bend, W, tube) for i in range(25)]
        out["lines"].append([[round(cu + p[0], 1), round(cv + p[1], 1)] for p in bow if p])
    return out


def _when(t):
    return time.strftime("%Y-%m-%d %H:%M %Z", time.localtime(t)).strip()


LIGHT = {"small": 400, "screen": 2000}  # pixels: a photo among all the others, and one that fills a screen


@functools.lru_cache(maxsize=24)
def _light(path, tag, wide):  # `tag`: made again when the photo changes
    from PIL import Image
    f = io.BytesIO()
    with Image.open(path) as im:
        im.draft("RGB", (wide, wide))
        im = im.convert("RGB")
        im.thumbnail((wide, wide))
        im.save(f, "JPEG", quality=80)
    return f.getvalue()


@functools.lru_cache(maxsize=2000)  # more than a plan has objects: some 20 KB each
def _pictured(workers, text, name):
    return share.run(workers, ai.solid_ai.pictured, text, name)


def _solid(path, plan, zone):
    return model.glb(solid.scene(path, plan=plan), None, zone)


class Server(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        if not isinstance(sys.exception(), ConnectionError):  # who asked left before the answer: nothing is wrong here
            super().handle_error(request, client_address)


class Handler(BaseHTTPRequestHandler):
    path_of_site = None
    lock = looks = busy = None  # one writer at a time; where a script or an AI looks, and the long calculations under way: the page shows them live
    who = ""  # the AI that calls, as it names itself
    quiet = None  # a list when the page asks for itself: its looks, not told to who follows
    given = None  # the last pictures given to an AI
    holes = ()  # those last found in the ground, shown in red
    ended = None  # {a step kept before a change: when that change was done}
    acts = doing = None  # the tools an AI called, with what they answered in short, and those at work: for who follows
    files = None  # the only folder an AI that calls from elsewhere can read
    workers = 1  # processes that share a long calculation
    proposed = None  # the images last proposed for each camera of Frigate
    frigate = None  # its address, to take the cameras and their images from it; it is only read
    trials = None  # the copies of the plan where an AI tries something, by number
    trial = None  # that of this request
    apart = ""  # the same, of a program that draws while another does
    tag = ""  # before the identifiers given in a copy: the plan goes on giving its own meanwhile

    def enter(self, n):
        """This request is for a copy of the plan: its files, and what is kept in memory of it."""
        self.trial, self.tag = n, f"t{n}-"
        vars(self).update(self.trials[n]["state"])

    def elsewhere(self):
        """The AIs at work on the plan or in another copy than the one asked for, for who follows to go there."""
        now, own = time.time(), {t["who"] for t in list(self.trials.values())}
        places = [(None, {k: getattr(type(self), k) for k in ("acts", "doing")}), *((n, t["state"]) for n, t in list(self.trials.items()))]
        out = []
        for n, s in places:
            if n == self.trial:
                continue
            last = {a.get("who", ""): a["t"] for a in s["acts"]}
            out += [{"who": w, "trial": n, "since_s": 0 if any(a.get("who", "") == w for a in s["doing"]) else round(now - last[w]) if w in last else None}
                    for w in ([self.trials[n]["who"]] if n else sorted({*last, *(a.get("who", "") for a in s["doing"])} - own))]
        return out

    def version(self):
        """Changes when one of the files does, whoever wrote it: a page that has another one no longer shows what is kept."""
        folder, seen = photos.folder(self.path_of_site), []
        for path in (self.path_of_site, os.path.join(folder, "photos.json"), os.path.join(folder, "marks.json"), solid.path(self.path_of_site), sitefile.stuffs(self.path_of_site), os.path.join(folder, "later.json")):
            try:
                st = os.stat(path)
                seen.append((st.st_ino, st.st_mtime_ns, st.st_size))  # two saves in one tick of the clock: another file each time
            except FileNotFoundError:
                seen.append(None)
        return hashlib.sha1(repr(seen).encode()).hexdigest()[:12]

    def looked(self, c, href, box, **more):
        """A script or an AI looks at a part of an image, [left, top, width]: who follows on the page sees the same, and the
        AI has nothing to do for it. What the page itself asks is not told: its look has no number."""
        look = {**({"who": self.who} if self.who else {}), **{"tool": a["tool"] for a in self.doing if a.get("who") == (self.who or None)}, "id": c["id"], "href": href, "box": [round(v, 1) for v in box], **more}
        if self.quiet is not None:
            self.quiet.append(look)
        elif self.headers.get("X-From") != "page":
            look["n"] = self.looks[-1]["n"] + 1 if self.looks else int(time.time())
            self.looks.append(look)
            del self.looks[:-LOOKS]
        return look

    def clicks(self, b):
        """Marks clicked in photos, or taken off them, or said not to be seen in them, without sending all the rest: all are kept, or
        none. A mark is told by its id or its name; a name nobody has makes a new mark. `at`: high is a point above the ground. `is`: the
        click stays where it is, under this other name; without `at`, all those of the mark, and `remove` takes them all off too."""
        with self.lock:
            P, kept = photos.load(self.path_of_site), net.load(self.path_of_site)
            by, out, renamed = {c["id"]: c for c in P}, [None] * len(b["clicks"]), []

            def named(name, new=None):
                name = str(name).strip()
                m = next((m for m in kept["marks"] if m["id"] == name), None) or next((m for m in kept["marks"] if m["name"].strip().lower() == name.lower()), None)
                if m or new is None:
                    return m
                used = {o["id"] for o in kept["marks"]}
                kept["marks"].append({"id": next(k for k in (f"{self.tag}mark-{n}" for n in range(1, len(used) + 2)) if k not in used), "name": name, **new})
                return kept["marks"][-1]
            # what is taken off leaves its name to a click renamed, which leaves its own to a new one
            for n, q in sorted(enumerate(b["clicks"]), key=lambda o: 0 if o[1].get("remove") else 1 if "is" in o[1] else 2):
                if not (c := by.get(q["photo"])):
                    raise ValueError(f"no photo {q['photo']}")
                name, at = str(q["mark"]).strip(), {"at": q["at"]} if q.get("at") not in (None, "foot", "high") else {}
                m = named(name)
                if new := m is None:
                    if q.get("remove") or q.get("unseen") or "is" in q or not name:
                        raise ValueError(f"no mark {name}")
                    m = named(name, {})
                if "is" in q:
                    moved = [p for p in c.get("marks", []) if p["mark"] == m["id"] and ("at" not in q or p.get("at") == at.get("at"))]
                    if not moved:
                        raise ValueError(f"{name} is not clicked in {c['name']}{', or was already renamed' if renamed else ''}: nothing was kept")
                    new = named(q["is"]) is None
                    to = named(q["is"], {"raised": True} if m.get("raised") else {})
                    c["marks"] = [p for p in c["marks"] if p not in moved]
                    renamed += [(c, {**p, "mark": to["id"]}, to["name"]) for p in moved]
                    out[n] = {"mark": to["id"], "name": to["name"], "was": m["name"], **at, **({"new": True} if new else {})}
                    continue
                off = [p.get("at", "foot") for p in c.get("marks", []) if p["mark"] == m["id"]] if q.get("remove") and "at" not in q else []
                # told by its side, its foot is hidden: the two clicks of one mark cannot both hold
                foot = (None, "side", "top") if q.get("remove") and "at" not in q else (None, "side") if at.get("at") in (None, "side") and not q.get("remove") and not q.get("unseen") else (at.get("at"),)
                for k in ("marks", "unseen"):
                    c[k] = [p for p in c.get(k, []) if p["mark"] != m["id"] or p.get("at") not in foot]
                if q.get("unseen"):
                    c["unseen"].append({"mark": m["id"], **at})
                elif not q.get("remove"):
                    if q.get("at") in ("foot", "high"):
                        m.pop("raised", None)
                        m.update({"raised": True} if q["at"] == "high" else {})
                    c["marks"].append({"mark": m["id"], "image": q["image"], **at, **({"px": q["px"]} if "px" in q else {})})
                    if not all(0 <= v <= size for v, size in zip(q["image"], c["image"])):
                        raise ValueError(f"{name}: {q['image']} is not in the image, {c['image'][0]} x {c['image'][1]}")
                out[n] = {"mark": m["id"], "name": m["name"], **at, **({"new": True} if new else {}), **({"removed": off} if len(off) > 1 else {})}
            for c, p, name in renamed:  # all have left their old names: two of them can change places
                slot = lambda p: (p["mark"], p.get("at") == "top")
                if any(slot(q) == slot(p) for q in c["marks"]):
                    raise ValueError(f"{name} is already clicked in {c['name']}: rename or remove that click in the same call; nothing was kept")
                c["marks"].append(p)
                c["unseen"] = [q for q in c.get("unseen", []) if slot(q) != slot(p)]
            for c in P:
                for k in ("marks", "unseen"):
                    if k in c and not c[k]:
                        del c[k]
            site = sitefile.load(self.path_of_site) if os.path.exists(self.path_of_site) else {}
            if e := photos.errors(P) or net.errors(kept, P):
                raise ValueError("; ".join(e))
            net.save(self.path_of_site, kept)
            photos.save(self.path_of_site, P)
        seen = {k: net.seen(by[k], kept["marks"], site.get("settings")) for k in {q["photo"] for q in b["clicks"]}}
        for q, o in zip(b["clicks"], out):
            for g in seen[q["photo"]]:  # where the last adjustment expected it
                if (o["mark"], o.get("at")) == (g["mark"], g.get("at")):
                    sure = next(m for m in kept["marks"] if m["id"] == g["mark"]).get("sure")  # one that is not sure yet is no judge
                    o.update({k: g[k] for k in ("px", "cm", "doubt") if k in g and (k != "doubt" or sure)})
        return {"clicks": out, "version": self.version()}

    def settle(self, b):
        """An image set right from the straight things it shows, with those of the same device: see `lens.settle`."""
        with self.lock:
            P = photos.load(self.path_of_site)
            c = next((c for c in P if c["id"] == b["photo"]), None)
            if c is None:
                raise ValueError(f"no photo {b['photo']}")
            r = lens.settle(photos.folder(self.path_of_site), P, c, b)
            photos.save(self.path_of_site, P)
        self.looked(c, "/api/photo/" + c["id"], (0, 0, c["image"][0]), lines=[{"points": L["points"], "agrees": L["agrees"]} for L in r["found"]], **{k: r[k] for k in ("bent_px", "left_px") if k in r})
        return {**r, "version": self.version()}

    def timely(self, _name, _asked, work):
        return work()

    def long(self, work, b):
        self.busy.append(work)
        try:
            r = work(b)
        finally:
            self.busy.pop()
        return r

    def adjust(self, b):
        """Everything adjusted together. With `keep`, the result is written and told in short; without, nothing is written."""
        P, kept, site = self.sent(b)
        was = json.loads(json.dumps([P, kept["marks"]]))
        if b.get("keep") and {"photos", "marks", "site"} & set(b):
            raise ValueError("keep works on what is saved: save first, and send neither photos, marks nor site")
        r = net.adjust(P, kept["marks"], kept["ties"], site.get("settings"), b.get("control", True), net.heights(self.path_of_site), self.workers)
        r["elements"] = net.follow(site["elements"], kept["marks"], r["marks"])
        r["lens_looks"] = fixed.mistaken(r, kept["ties"], {**site.get("settings", {}), "heights": net.heights(self.path_of_site)}) if b.get("control", True) else None
        M = [m for m in r["marks"] if "x" in m]
        weak = sorted((m for m in M if not m.get("sure")), key=lambda m: -m["margin_m"])
        if not b.get("keep") or (r["odd"] or r["strayed"]) and b.get("keep") != "anyway":  # a result that one photo spoils would mislead what comes next
            return r
        with self.lock:
            now, lost, drawn = [photos.load(self.path_of_site), net.load(self.path_of_site)], [], self.sent({})[2]
            since = [k for k, a, z in zip(("photos and clicks", "marks", "sizes known", "plan"), (*was, kept["ties"], site), (now[0], now[1]["marks"], now[1]["ties"], drawn)) if a != z]
            P, M = (sitefile.moved(*L, lost) for L in ((now[0], was[0], r["photos"]), (now[1]["marks"], was[1], r["marks"])))  # what others did meanwhile stays
            if e := photos.errors(P) or net.errors({**now[1], "marks": M}, P):  # before the marks are written: both or none
                raise ValueError("; ".join(e))
            net.save(self.path_of_site, {"marks": M, "ties": now[1]["ties"]})
            photos.save(self.path_of_site, P)
            if (follow := net.follow(drawn["elements"], was[1], r["marks"])) != drawn["elements"]:
                sitefile.save(self.path_of_site, {**drawn, "elements": follow})
        M = [m for m in r["marks"] if "x" in m]
        return {**({"changed_meanwhile": since} if since else {}), "sure": len(M) - len(weak), "to_confirm": [{k: m[k] for k in ("id", "name", "margin_m", "views", "by") if k in m} for m in weak], "not_placed": [m["id"] for m in r["marks"] if "x" not in m],
                "photos_not_placed": r["left"], "whole_m": r["whole_m"], "misfit": r["misfit"], "odd": r["odd"], "aside": r["aside"], "strayed": r["strayed"], "contradicted": r["contradicted"], "shiftable": r["shiftable"], "lens_looks": r["lens_looks"], "lost": r["lost"], "in_line": r["in_line"], "clicks": sum(map(len, r["clicks"].values())), "kept": True, "checks": {m["id"]: m["off_m"] for m in M if "off_m" in m},
                "doubtful": [{"photo": k, **g} for k, G in r["clicks"].items() for g in G if g["doubt"]], "version": self.version()}

    def following(self, b):
        """What to do next, the most useful first: clicks to look at again, marks to look for in photos that should show
        them, photos to take."""
        P, kept, site = self.sent(b)
        g, most = Ground(site, views=False), b.get("most", 20)
        step, e, h = g.set["advice_step_m"], site["extent"], net.held(P, kept["marks"], kept["ties"], {**site.get("settings", {}), "heights": net.heights(self.path_of_site)})
        places = [(i * step, j * step) for i in range(int(e["width_m"] / step) + 1) for j in range(int(e["height_m"] / step) + 1)]
        found = net.suggest(h, g.hides)
        # what a photo would bring is worked out as if every click were right: good to choose the place, not to be promised
        shots = [{**a, "gains": [{"mark": q["mark"], "margin_m": q["from_m"]} for q in a["gains"]]} for a in net.advise(h, [p for p in places if g.standable(g.at(*p))], g.hides)]
        return {"photos_not_placed": [c["id"] for c in P if not photos.laid(c)], "doubtful": net.doubts(h), "clicks": found[:most], "more_clicks": max(0, len(found) - most), "shots": shots}

    def placed(self, b):
        """A fixed camera placed from its image, a photo already adjusted: see `fixed.place`. With `keep`, it is written, unless a
        click is doubtful (`keep`: "anyway" writes it all the same). `undo` puts the camera back where it was before."""
        if b.get("undo"):
            with self.lock:
                site, camera = fixed.back(sitefile.load(self.path_of_site), self.path_of_site, b["camera"])
                fixed.save(self.path_of_site, site)
            return {"camera": camera, "kept": True, "version": self.version()}
        P, kept, site = self.sent(b)
        c, old = next(c for c in P if c["id"] == b["photo"]), next((c for c in site["cameras"] if b["camera"] in (c["id"], c["name"], c.get("frigate"))), None)
        r = fixed.place(P, kept, site, net.heights(self.path_of_site), c["id"], b.get("image") or old and old["image"], b.get("part"), Ground(site, views=False).hides)
        new, r["camera"], old = fixed.put(site, r["camera"], b["camera"], b.get("range_m"))
        if e := sitefile.errors(new):
            raise ValueError("; ".join(e))
        if old and sitefile.fitted(old):
            r["moved"] = {"metres": round(math.dist((old["x"], old["y"]), (r["camera"]["x"], r["camera"]["y"])), 2), "turned_deg": round(abs(math.remainder(old["yaw_deg"] - r["camera"]["yaw_deg"], 360)), 2)}
        r["kept"] = bool(b.get("keep") and (b["keep"] == "anyway" or not any(g["doubt"] for g in r["clicks"])))
        if r["kept"]:
            with self.lock:
                if (now := self.sent({}))[:2] != (P, kept):
                    raise ValueError("the photos or the marks changed during the calculation: nothing was written, ask again")
                fixed.save(self.path_of_site, sitefile.moved(now[2], site, new, []))  # what others drew meanwhile stays
        return {**r, "version": self.version()}

    def sharper(self, b):
        """What is sharp close to a click in a photo, see `lens.sharper`: proposed, never taken."""
        c = next(c for c in photos.load(self.path_of_site) if c["id"] == b["photo"])
        site = sitefile.load(self.path_of_site) if os.path.exists(self.path_of_site) else sitefile.EMPTY
        return lens.sharper(lens.stored(os.path.join(photos.folder(self.path_of_site), c["id"])), b["image"], {**sitefile.SETTINGS, **site["settings"]}["click_sharper_px"])

    def beside(self, q):
        """The place where a mark should be in a photo, then the same mark where it was clicked in others, all at one scale:
        [(photo, pixel, pixels shown, radius to look in)]."""
        P, m = photos.load(self.path_of_site), next(m for m in net.load(self.path_of_site)["marks"] if m["id"] == q["mark"])
        c, at = next(c for c in P if c["id"] == q["photo"]), q.get("at")
        if "x" not in m or not photos.laid(c):
            raise ValueError("this mark or this photo has no place yet: adjust first")
        spot, eye = (m["x"], m["y"], m["top"] if at == "top" else m["z"]), photos.eye(c)
        far = lambda e: math.dist(spot, (e.x, e.y, e.height)) / e.focal  # metres in a pixel, there
        way = lambda e: math.atan2(spot[1] - e.y, spot[0] - e.x)
        others = [(photos.eye(o), o, p) for o in P if o is not c and photos.laid(o) and o.get("view") != "above" for p in o.get("marks", []) if p["mark"] == m["id"] and p.get("at") == at]
        others.sort(key=lambda o: abs(math.remainder(way(o[0]) - way(eye), 2 * math.pi)))
        uv, around = eye.project(*spot), float(q.get("around", 20))
        if not uv or not (0 <= uv[0] <= c["image"][0] and 0 <= uv[1] <= c["image"][1]):
            raise ValueError(f"{m['name']} is outside this photo")
        wide = max(2.5, 4 * around * far(eye))  # metres shown: enough to know the place again
        size = wide / far(eye)
        self.looked(c, "/api/photo/" + c["id"], (uv[0] - size / 2, uv[1] - size * c["image"][1] / c["image"][0] / 2, size), mark=m["id"])
        return [(c, uv, size, around)] + [(o, p["image"], wide / far(e), 0) for e, o, p in others[:2]]

    def pair(self):
        """What `beside` gives, drawn for the page. ?photo=ID&mark=ID[&at=top][&around=pixels]"""
        out = []
        for n, (o, (u, v), w, r) in enumerate(self.beside({k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).items()})):
            colour = "#30d158" if n else "#e6007a"
            W, H = o["image"]
            ring = f'<circle cx="{u}" cy="{v}" r="{r or w / 40}" fill="none" stroke="{colour}" stroke-width="{w / 200}"{" stroke-dasharray=" + chr(34) + str(w / 60) + chr(34) if r else ""}/>'
            out.append(f'<svg x="{730 if n else 0}" y="{365 * max(0, n - 1)}" width="{355 if n else 720}" height="{355 if n else 720}" viewBox="{u - w / 2} {v - w / 2} {w} {w}" data-look="{o["id"]}"><image href="/api/photo/{o["id"]}" width="{W}" height="{H}"/>{ring}</svg>')
        self.reply(200, f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1085 720" width="1085" height="720" font-family="sans-serif">{"".join(out)}</svg>'.encode(), "image/svg+xml")

    def cameras(self):
        """The cameras Frigate knows, with the size of the image it detects on."""
        with self.ask("config", 15) as f:
            found = [(n, [c["detect"]["width"], c["detect"]["height"]]) for n, c in json.load(f)["cameras"].items()]
        # The page writes these into itself: only a plain name and a real size get in.
        return [{"name": n, "image": size} for n, size in found if re.fullmatch(r"[\w.-]+", n) and all(isinstance(v, int) and not isinstance(v, bool) and 0 < v < 20000 for v in size)]

    def people(self, name):
        """The boxes Frigate drew round the people a camera saw, whole ones: [left, top, width, height], 0 to 1."""
        q = urllib.parse.urlencode({"camera": name, "label": "person", "limit": 300, "include_thumbnails": 0})
        with self.ask(f"events?{q}") as f:
            boxes = [(e.get("data") or {}).get("box") for e in json.load(f) if not e.get("false_positive")]
        ok = lambda b: isinstance(b, list) and len(b) == 4 and all(isinstance(v, (int, float)) for v in b) and b[0] > .03 and b[1] > .02 and b[0] + b[2] < .97 and b[1] + b[3] < .97
        return [b for b in boxes if ok(b)]

    def ask(self, path, seconds=30):
        """Frigate is only read, one address after another."""
        return urllib.request.urlopen(f"{self.frigate.rstrip('/')}/api/{path}", timeout=seconds)

    def recorded(self, name):
        """The moments Frigate recorded of a camera, over the last month: [[start, end]]."""
        now, spans = time.time(), []
        with self.ask(f"{name}/recordings?after={now - MONTH}&before={now}", 60) as f:
            for seg in sorted(json.load(f), key=lambda seg: seg["start_time"]):
                if spans and seg["start_time"] - spans[-1][1] < 90:  # pieces a few seconds apart are one moment
                    spans[-1][1] = max(spans[-1][1], seg["end_time"])
                else:
                    spans.append([seg["start_time"], seg["end_time"]])
        return spans

    def best(self, b):
        """The best images of a fixed camera among those recorded: nobody on them, the least things in front, the most to
        read; see `best`. The first may be made of several moments; the others are images as they came, the best one, then those that show
        something else. They are kept here until the next search, and only one of them can be taken."""
        name, s = b["camera"], {**sitefile.SETTINGS, **(sitefile.load(self.path_of_site)["settings"] if os.path.exists(self.path_of_site) else {})}
        if not PILLOW:
            raise ValueError("looking for images needs Pillow: pip install pillow, then start the editor again")
        from PIL import Image
        now, looks = time.time(), {}
        with self.ask("events?" + urllib.parse.urlencode({"camera": name, "after": now - MONTH, "limit": 10000, "include_thumbnails": 0}), 60) as f:
            seen = json.load(f)
        people = [(e["start_time"], e.get("end_time") or now) for e in seen if e.get("label") == "person"]
        things = [box for e in seen if e.get("label") != "person" and isinstance(box := (e.get("data") or {}).get("box"), list) and len(box) == 4]
        changes = [t for e in seen if e.get("label") != "person" for t in (e["start_time"], e.get("end_time")) if t]
        spans, most = self.recorded(name), s["camera_moments"]

        def look(t):
            try:
                with self.ask(f"{name}/recordings/{t}/snapshot.jpg?height=360") as f, Image.open(io.BytesIO(f.read()), formats=("JPEG",)) as im:
                    looks[t] = best.look(im)
            except OSError:  # this moment is no longer kept: the others will do
                pass

        def shot(t):
            with self.ask(f"{name}/recordings/{t}/snapshot.jpg?height=1080") as f:
                data = f.read()
            return data, lens.read(io.BytesIO(data))[0]

        with concurrent.futures.ThreadPoolExecutor(2) as pool:  # Frigate has its own work to do
            list(pool.map(look, best.moments(spans, people, max(1, most // 4))))
            if looks:
                list(pool.map(look, [t for t in best.moments(spans, people, max(1, most - len(looks)), best.seeing(looks), changes) if t not in looks]))
        if not looks:
            raise ValueError(f"nothing recorded can be used for {name}: add one of its images as a photo")
        T = sorted(looks)
        L = [looks[t] for t in T]
        J = best.judged(list(zip(T, L)), things)
        found = []
        for t, share, _ in best.pick([(t, j[0], l[2]) for t, l, j in zip(T, L, J)], s["camera_choices"], s["camera_other"]):
            try:
                found.append({"moments": [t], "joins": [], "usable": round(share, 2), "image": shot(t)[0]})
            except OSError:
                pass
        ways, made = best.cuts(L, [w for _, w in J], s["camera_pieces"], s["camera_join_light"]), None
        for start, pieces in ways[:TRIED]:
            try:
                made = self.joined(shot, [T[i] for i in (start, *(i for i, _ in pieces))], [parts for _, parts in pieces], s)
            except OSError:
                continue
            if made:
                im, cut = made
                have = J[start][1]
                for (i, _), parts in zip(pieces, cut):
                    have = best.lent(have, J[i][1], parts)
                f = io.BytesIO()
                im.save(f, "PNG", compress_level=1)
                found.insert(0, {"moments": [T[i] for i in (start, *(i for i, _ in pieces))], "joins": [line for parts in cut for line in best.joins(parts, im.size)], "usable": round(sum(have) / len(have), 2), "image": f.getvalue()})
                break
        if not found:
            raise ValueError(f"the images of {name} are no longer kept: try again")
        self.proposed[name] = found
        return {"camera": name, "looked_at": len(T), "join_refused": bool(ways and not made), "images": [{"choice": n, "when": [_when(t) for t in o["moments"]], **{k: o[k] for k in ("moments", "usable")}} for n, o in enumerate(found, 1)]}

    @staticmethod
    def joined(shot, moments, pieces, s):
        """One image out of several moments, and the parts each piece took; None when the camera moved between them or when a join is
        doubtful: one real image is better than one nobody can trust."""
        im = first = shot(moments[0])[1]
        cut = []
        for t, parts in zip(moments[1:], pieces):
            other = shot(t)[1]
            off = best.moved(first, other)
            if off is None or off > s["camera_still_px"] or not (r := best.paste(im, other, parts, s["camera_join_light"])):
                return None
            im = r[0]
            cut.append(r[1])
        return im, cut

    def proposal(self, camera, choice):
        L = self.proposed.get(camera) or []
        if not isinstance(choice, int) or not 1 <= choice <= len(L):
            raise ValueError(f"no image {choice} proposed for {camera}: look for its images first")
        return L[choice - 1]

    def taken(self, b):
        """Without `choice`, the images proposed for a `camera`, and nothing is taken. With it, that image is added as a photo; or put
        in the place of the image of `photo`, taken by the same camera: what is clicked stays, once checked that the camera did not move."""
        if not self.frigate or b["camera"] not in [c["name"] for c in self.cameras()]:
            raise ValueError(f"no camera {b['camera']} is linked here: start the editor with --frigate=ADDRESS")
        if b.get("choice") is None:
            return self.best(b)
        o = self.proposal(b["camera"], b["choice"])
        im = lens.read(io.BytesIO(o["image"]))[0]
        with self.lock:
            P, folder = photos.load(self.path_of_site), photos.folder(self.path_of_site)
            when = f"{b['camera']} {_when(o['moments'][0]).replace(':', 'h')}"
            if b.get("photo"):
                c = next(c for c in P if c["id"] == b["photo"])
                if c.get("device") != b["camera"]:
                    raise ValueError(f"{c['name']} was not taken by {b['camera']}, its device is {c.get('device') or 'not told'}: if it is the same camera, give it this device name first")
                s = {**sitefile.SETTINGS, **(sitefile.load(self.path_of_site)["settings"] if os.path.exists(self.path_of_site) else {})}
                off = best.moved(lens.original(folder, c), im)
                if off is None or off > s["camera_still_px"]:
                    raise ValueError(f"the camera turned between the two images, by {off:.0f} pixels: add this one as another photo" if off else "too little is seen in both images to know whether the camera turned: add this one as another photo")
                lens.replace(folder, c, im, o["joins"])
            else:
                c = {"id": photos.new_id(self.path_of_site, P, self.tag), "name": when, "image": list(im.size), "points": [], "device": b["camera"], **({"joins": o["joins"]} if o["joins"] else {})}
                os.makedirs(folder, exist_ok=True)
                path = os.path.join(folder, c["id"])
                im.save(path + ".new", "JPEG", quality=95)
                os.replace(path + ".new", path)
                P.append(c)
            c["moments"] = o["moments"]
            c["name"] = next(n for n in (when, *(f"{when} ({k})" for k in range(2, 9999))) if all(q is c or q["name"] != n for q in P))
            photos.save(self.path_of_site, P)
        if not b.get("photo"):
            self.settle({"photo": c["id"]})
        return {"photo": c["id"], "name": c["name"], "when": [_when(t) for t in o["moments"]], "version": self.version()}

    def shot(self):
        """For a script or an AI: the image of a camera, the part asked for, with a grid numbered in pixels of the
        image and the plan drawn over it as the camera should see it. ?camera=ID [&at=moment] [&x=&y=&w= the part]
        ?photo=ID does the same for a photo, with the marks clicked in it and where the adjustment puts them."""
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        site = sitefile.load(self.path_of_site)
        c = next((c for c in site["cameras"] if c["id"] == q.get("camera", [""])[0]), None)
        if "photo" in q:
            c = next((c for c in photos.load(self.path_of_site) if c["id"] == q["photo"][0]), None)
        at = q.get("at", [""])[0]
        if c is None or not re.fullmatch(r"(\d+(\.\d+)?)?", at):
            return self.reply(404, {"errors": ["not a camera of this site, or not a moment"]})
        W, H = c["image"]
        x, y, w = (float(q.get(k, [d])[0]) for k, d in (("x", 0), ("y", 0), ("w", W)))
        if not (0 < w <= W * 2 and -W <= x <= 2 * W and -H <= y <= 2 * H):
            raise ValueError("the part asked for is not in the image")
        h, step = w * H / W, next(s for s in (5, 10, 20, 50, 100, 200, 500) if s >= w / 16 or s == 500)
        kept = net.load(self.path_of_site)["marks"]
        name, seen, u = urllib.parse.quote(c.get("frigate", c["id"])), view(site, c, photos.relief(kept)), w / 640
        href = "/api/photo/" + c["id"] if "photo" in q else "/api/frigate/" + name + ".jpg" + ("?at=" + at if at else "")
        self.looked(c, href, (x, y, w))
        line = lambda P, colour, more="": f'<polyline points="{" ".join(f"{a},{b}" for a, b in P)}" fill="none" stroke="{colour}" stroke-width="{1.5 * u}"{more}/>'
        out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x} {y} {w} {h}" width="1280" height="{round(1280 * H / W)}" font-family="sans-serif" font-size="{9 * u}">',
               f'<image href="{href}" width="{W}" height="{H}"/>']
        out += [line(p["points"], SEEN[p["does"]], ' stroke-opacity=".85"') for p in seen["plan"]]
        out += [line(L, "#00e5ff") for L in seen["lines"]] + [f'<circle cx="{a}" cy="{b}" r="{2.5 * u}" fill="#00e5ff"/>' for L in c.get("lines", []) for a, b in L]
        for n, p in enumerate(c.get("points", [])):  # yellow: where it was clicked; pink: where the fit puts it
            a, b = p["image"]
            if n < len(seen["points"]) and seen["points"][n]:
                out.append(line([p["image"], seen["points"][n]], "#e6007a"))
            out.append(f'<circle cx="{a}" cy="{b}" r="{4 * u}" fill="#ffd400" stroke="#000" stroke-width="{.5 * u}"/><text x="{a + 5 * u}" y="{b - 5 * u}" fill="#ffd400" stroke="#000" stroke-width="{.4 * u}" paint-order="stroke">{n + 1}</text>')
        if c.get("marks"):  # green: where it was clicked; pink: where the adjustment puts it
            for p in net.seen(c, kept, site.get("settings")):
                (a, b), said = p["image"], " ".join([p["mark"], p.get("at", ""), f"{p['cm']} cm" if "cm" in p else ""])
                out += [line([p["image"], p["seen"]], "#e6007a")] if p["seen"] else []
                out.append(f'<circle cx="{a}" cy="{b}" r="{3 * u}" fill="#30d158" stroke="#000" stroke-width="{.5 * u}"/><text x="{a + 5 * u}" y="{b - 5 * u}" fill="#30d158" stroke="#000" stroke-width="{.4 * u}" paint-order="stroke">{said}</text>')
        for g in range(int(x // step) * step, int(x + w) + 1, step):
            out.append(f'<line x1="{g}" y1="{y}" x2="{g}" y2="{y + h}" stroke="#fff" stroke-opacity=".3" stroke-width="{.5 * u}"/><text x="{g + u}" y="{y + 10 * u}" fill="#fff" stroke="#000" stroke-width="{.4 * u}" paint-order="stroke">{g}</text>')
        for g in range(int(y // step) * step, int(y + h) + 1, step):
            out.append(f'<line x1="{x}" y1="{g}" x2="{x + w}" y2="{g}" stroke="#fff" stroke-opacity=".3" stroke-width="{.5 * u}"/><text x="{x + u}" y="{g - u}" fill="#fff" stroke="#000" stroke-width="{.4 * u}" paint-order="stroke">{g}</text>')
        self.reply(200, "".join(out).encode() + b"</svg>", "image/svg+xml")

    def image(self):
        """An image of one camera of Frigate: the latest, or the one recorded at a moment (?at=seconds since 1970).
        /recorded gives the moments Frigate recorded, for a timeline: it only records when something moves."""
        m = re.fullmatch(r"/api/frigate/([^/?]+)(\.jpg|/recorded)(\?at=\d+(\.\d+)?)?", urllib.parse.unquote(self.path))
        if not m or m[1] not in [c["name"] for c in self.cameras()] or (m[2] == "/recorded" and m[3]):
            return self.reply(404, {"errors": ["not a camera of Frigate, or not a moment"]})
        name, at = m[1], m[3] or ""
        if m[2] == "/recorded":
            return self.reply(200, {"spans": self.recorded(name)})
        with self.ask(f"{name}/recordings/{at[4:]}/snapshot.jpg" if at else f"{name}/latest.jpg") as f:
            self.reply(200, f.read(), "image/jpeg")

    def log_message(self, *a):
        pass

    def reply(self, code, body, kind="application/json", tag=None):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        small = len(data) > 1000 and kind not in PICTURES and "gzip" in self.headers.get("Accept-Encoding", "")  # photos are compressed already
        if small:
            data = gzip.compress(data, 5)
        self.send_response(code)
        if small:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Vary", "Accept-Encoding")
        if code != 304:  # what is said here would replace what the browser kept with the image
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "private, no-cache" if tag else "no-store")  # kept, but asked again each time: did it change?
        if tag:
            self.send_header("ETag", tag)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def local(self):
        # A page of another site must not reach this one through a name that resolves here.
        if self.headers.get("Host", "").rsplit(":", 1)[0] in LOCAL:
            return True
        self.reply(403, {"errors": ["open the editor at http://127.0.0.1"]})

    def body(self):
        # Asking for JSON makes a browser refuse a request sent by another site's page.
        if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
            return self.reply(415, {"errors": ["JSON expected"]})
        try:
            data = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()
            b = json.loads(data)
            if re.search(r"\\u[dD][89a-fA-F]", data):  # half a character: it could be neither kept nor told back
                json.dumps(b, ensure_ascii=False).encode()
        except (ValueError, RecursionError):
            b = None
        return self.reply(400, {"errors": ["not JSON, or nothing in it"]}) if b is None else b

    def sent(self, b):
        """The photos, the marks and the site of a request; what is not sent is read from the files."""
        P = b.get("photos") if "photos" in b else photos.load(self.path_of_site)
        kept = {k: b[k] for k in ("marks", "ties")} if "marks" in b else net.load(self.path_of_site)
        site = b.get("site") or (sitefile.load(self.path_of_site) if os.path.exists(self.path_of_site) else sitefile.EMPTY)
        if e := sitefile.errors(site) or photos.errors(P) or net.errors(kept, P):
            raise ValueError("; ".join(e))
        return P, kept, site

    def do_GET(self):
        if not self.local():
            return
        if not self.path.startswith("/"):
            return self.reply(400, {"errors": ["an address starts with /"]})
        path, _, query = self.path.partition("?")
        if m := re.search(r"(?:^|&)trial=(\d{1,9})(?=&|$)", query):  # after the path, which stays as it is: a proxy that closes one closes it for the copies too
            if self.path.startswith("/api/") and m[1] not in self.trials:
                return self.reply(404, {"errors": ["this trial is over"], "gone": True})
            if m[1] in self.trials:
                self.enter(m[1])
            rest = (query[:m.start()] + query[m.end():]).strip("&")
            self.path = path + ("?" + rest if rest else "")
        if urllib.parse.urlsplit(self.path).path == "/":
            self.reply(200, page().encode(), "text/html")
        elif self.path.startswith("/api/live"):  # what the page asks every second: did the files change, what is looked at
            try:
                q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                after, acted, given = int(q.get("after", ["0"])[0]), float(q.get("acted", ["inf"])[0]), float(q.get("given", ["inf"])[0])
                self.reply(200, {"version": (v := self.version()), "step": _step(self.path_of_site, v), "busy": len(self.busy) > 0, "pillow": PILLOW, "look": self.looks[-1]["n"] if self.looks else 1, "looks": [n for n in self.looks if n["n"] > after], "acts": [a for a in self.acts if a["t"] > acted], "doing": next(iter(self.doing[-1:]), None), "working": self.doing, "elsewhere": self.elsewhere(), **({"trial": {k: v for k, v in self.trials[self.trial].items() if k != "state"}} if self.trial else {}), "zones": (zones := ai._zoned(self)), "free": ai._free(self, zones)[0], "holes": self.holes, "remarks": ai._open_remarks(self), "checked": ai.solid_ai.checked(self, zones),
                                 "given": [{k: v for k, v in o.items() if k != "data"} for o in self.given if o["n"] > given]})
            except ValueError as e:
                self.reply(400, {"errors": [str(e)]})
        elif self.path.startswith(("/api/shot.svg", "/api/pair.svg")):
            try:
                self.shot() if self.path.startswith("/api/shot") else self.pair()
            except (OSError, KeyError, ValueError, StopIteration) as e:
                self.reply(400, {"errors": [str(e) or type(e).__name__]})
        elif self.path.startswith("/api/frigate"):
            try:
                if self.path == "/api/frigate":
                    self.reply(200, {"cameras": self.cameras() if self.frigate else []})
                elif self.frigate:
                    self.image()
                else:
                    self.reply(404, {"errors": ["the editor was started without Frigate"]})
            except (OSError, KeyError, ValueError) as e:
                self.reply(502, {"errors": [f"Frigate does not answer: {e}"]})
        elif self.path == "/api/photos":
            try:
                self.reply(200, {"photos": photos.load(self.path_of_site)})
            except (OSError, ValueError) as e:
                self.reply(400, {"errors": [str(e)]})
        elif self.path == "/api/marks":
            try:
                self.reply(200, net.load(self.path_of_site))
            except (OSError, ValueError) as e:
                self.reply(400, {"errors": [str(e)]})
        elif (url := urllib.parse.urlsplit(self.path)).path == "/api/solid.png" and PILLOW:  # one object, as the list of objects shows it
            try:
                name = dict(urllib.parse.parse_qsl(url.query)).get("thing", "")
                s = ai._site(self)
                text = ai.solid_ai.in_full(s, name)
                tag = f'"{hashlib.sha256((name + text).encode()).hexdigest()[:16]}"'
                self.reply(304, b"", tag=tag) if self.headers.get("If-None-Match") == tag else self.reply(200, _pictured(self.workers, text, name), "image/png", tag)
            except (ArithmeticError, LookupError, OSError, ValueError) as e:
                self.reply(400, {"errors": [str(e) or type(e).__name__]})
        elif url.path == "/api/solid.glb":  # the plan in 3D, as it was last saved
            try:
                asked = dict(urllib.parse.parse_qsl(url.query))
                if name := asked.get("thing"):  # one object of the catalogue, alone
                    return self.reply(200, model.glb(ai.solid_ai.alone(ai._site(self), name)), "model/gltf-binary")
                plan, zone = asked.get("plan", ""), ai._zoned(self).get(asked.get("zone"))  # of the AI that is followed: only what is in it
                survey = os.path.join(photos.folder(self.path_of_site), "heights.json")
                whole = None if plan or zone else ai.solid_ai.whole(self)
                now = self.version(), (plan, json.dumps(zone)), *(os.path.exists(f) and os.stat(f).st_mtime_ns for f in (survey, *solid.plans(self.path_of_site).values()))
                with self.making:  # some seconds of work for a large plan: once for all who look at it, even at the same time
                    made = self.model.get(now)
                    if made is None:
                        made = share.run(self.workers, *((ai.solid_ai.glb, *whole) if whole else (_solid, self.path_of_site, plan, zone)), apart=None if whole else self.path_of_site)
                        for old in [k for k in self.model if k[0] != now[0] or k[1] == now[1]]:
                            del self.model[old]
                        self.model[now] = made
                self.reply(200, made, "model/gltf-binary")
            except (ArithmeticError, LookupError, OSError, ValueError) as e:
                self.reply(400, {"errors": [str(e) or type(e).__name__]})
        elif m := re.fullmatch(r"/api/photo/([\w-]{1,60})/taken", self.path):  # as it was taken, before it was set right
            try:
                data = Path(photos.folder(self.path_of_site), m[1] + ".asis").read_bytes()
                self.reply(200, data, next(k for k, start in PICTURES.items() if data.startswith(start)))
            except (OSError, StopIteration):
                self.reply(404, {"errors": ["this photo is as it was taken"]})
        elif m := re.fullmatch(r"/api/photo/([\w-]{1,60})/(small|screen)", self.path):  # lighter, to look at on a page: not for clicks
            path = os.path.join(photos.folder(self.path_of_site), m[1])
            if not PILLOW:
                self.path = f"/api/photo/{m[1]}"
                return self.photo()
            try:
                tag = f'"{os.stat(path).st_mtime_ns:x}-{m[2]}"'
                self.reply(304, b"", tag=tag) if self.headers.get("If-None-Match") == tag else self.reply(200, _light(path, tag, LIGHT[m[2]]), "image/jpeg", tag)
            except OSError:
                self.reply(404, {"errors": ["not a photo"]})
        elif m := re.fullmatch(r"/api/thing/([\w-]{1,60})", self.path):  # what is known of one thing: its heights, and whether it was checked
            try:
                self.reply(200, ai.solid_ai.known(self, m[1]))
            except (ArithmeticError, LookupError, OSError, ValueError) as e:
                self.reply(400, {"errors": [str(e) or type(e).__name__]})
        elif self.path.startswith("/api/photo/"):
            self.photo()
        elif m := re.fullmatch(r"/api/(best/)?given/(\d{1,12})", self.path):  # a picture given to an AI
            if o := next((o for o in self.given if o["href"] == self.path), None):
                self.reply(200, o["data"], next(k for k, start in PICTURES.items() if o["data"].startswith(start)))
            else:
                self.reply(404, {"errors": ["this picture is no longer kept"]})
        elif self.path.startswith("/api/see?"):  # the pictures an AI would get, asked by the page: ?tool=NAME&with=JSON
            try:
                q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
                r = ai.shown(self, q.get("tool"), json.loads(q.get("with", "{}")))
                if q.get("tool") == "heights":  # as they are kept, for the page to change them
                    r["kept"] = solid.load(self.path_of_site)
                self.reply(200, r)
            except (ArithmeticError, AttributeError, LookupError, OSError, StopIteration, TypeError, ValueError) as e:
                self.reply(400, {"errors": [ai._advised(e)]})
        elif m := re.fullmatch(r"/api/best/([\w.-]+)/(\d{1,3})(\?\d+)?", self.path):  # an image proposed, not taken yet
            try:
                data = self.proposal(m[1], int(m[2]))["image"]
                self.reply(200, data, next(k for k, start in PICTURES.items() if data.startswith(start)))
            except ValueError as e:
                self.reply(404, {"errors": [str(e)]})
        elif url.path == "/api/site":  # ?has= which models the page has already: the others alone are sent
            p, version = self.path_of_site, self.version()  # before reading: what is written meanwhile will show as a change
            try:
                s = sitefile.load(p) if os.path.exists(p) else sitefile.EMPTY
                self.reply(200, {"version": version, "file": os.path.basename(p), **_apart(s, dict(urllib.parse.parse_qsl(url.query)).get("has"), self.workers)})
            except (OSError, ValueError) as e:
                self.reply(400, {"errors": [str(e)]})
        elif self.path == "/api/check":  # of the plan as it is kept: a page that changes nothing does not send it back
            try:
                self.reply(200, checked(sitefile.load(self.path_of_site) if os.path.exists(self.path_of_site) else sitefile.EMPTY, self.workers, ai.solid_ai.heights(self)))
            except (OSError, ValueError) as e:
                self.reply(400, {"errors": [str(e)]})
        else:
            self.reply(404, {"errors": ["not found"]})

    def do_POST(self):
        if not self.local() or (b := self.body()) is None:
            return
        if self.path == "/mcp":
            r = ai.answer(self, b)
            return self.reply(200, r) if r else self.reply(202, b"")
        try:
            if self.path == "/api/check":
                P = b.pop("photos", None) if isinstance(b, dict) else None  # with them, what comes first is told before anything is saved
                told = checked(b, self.workers, ai.solid_ai.heights(self))
                self.reply(200, {**told, **({} if P is None or told["errors"] or photos.errors(P) else {"step": photos.step(P, b, PILLOW)})})
            elif self.path == "/api/fit":
                seen = []
                if self.frigate:  # the people Frigate saw help: near or far, they must come out as tall
                    try:
                        seen = self.people(b["camera"].get("frigate", b["camera"]["id"]))
                    except OSError:
                        pass  # Frigate away: the points alone
                s = {**sitefile.SETTINGS, **b.get("settings", {})}
                camera, errors = fit(b["camera"], b["points"], people=seen, person_height_m=s["person_height_m"], reach_m=s["camera_move_m"])
                self.reply(200, {"camera": camera, "errors_m": errors, "people": len(seen)})
            elif self.path == "/api/view":
                if e := sitefile.errors(b["site"]) or (photos.errors([b["photo"]]) if "photo" in b else []):
                    return self.reply(400, {"errors": e})
                if e := net.errors({"marks": b.get("marks", [])}):
                    return self.reply(400, {"errors": e})
                height = photos.relief(b.get("marks", []))
                r = view(b["site"], b["photo"] if "photo" in b else next(c for c in b["site"]["cameras"] if c["id"] == b["camera"]), height)
                if "photo" in b:
                    r["marks"] = net.seen(b["photo"], b.get("marks", []), b["site"].get("settings"))
                self.reply(200, r)
            elif self.path == "/api/locate":
                if e := photos.errors([b["photo"]]):
                    return self.reply(400, {"errors": e})
                self.reply(200, photos.locate(b["photo"], b.get("settings")))
            elif self.path == "/api/adjust":  # what is not sent is read from the files
                self.reply(200, self.long(self.adjust, b))
            elif self.path == "/api/next":
                self.reply(200, self.long(self.following, b))
            elif self.path == "/api/camera":
                self.reply(200, self.long(self.placed, b))
            elif self.path == "/api/best":
                self.reply(200, self.long(self.taken, b))
            elif self.path == "/api/do":  # a tool of the AI, used by the person; asked nothing, it tells that this page may change things
                self.reply(200, ai.shown(self, b["tool"], b.get("with", {}), ai.DOES) if b else {})
            elif self.path == "/api/sharper":
                self.reply(200, {"sharper": self.sharper(b) if PILLOW else None})
            elif self.path == "/api/export":
                self.reply(200, sitefile.text(sitefile.export(b)).encode())
            elif self.path == "/api/outlines":
                self.reply(200, net.outlines(b["geojson"], b["origin"], b["name"], b["sure_m"]))
            elif self.path == "/api/aerial":
                site = sitefile.load(self.path_of_site) if os.path.exists(self.path_of_site) else sitefile.EMPTY
                self.reply(200, net.aerial(b["image"], b["where"], b["origin"], b["sure_m"], b.get("extent") or site["extent"], b.get("shrunk", 1)))
            elif self.path == "/api/heights":  # a survey of the ground, kept for the adjustment; without `grid`, taken off
                site = sitefile.load(self.path_of_site) if os.path.exists(self.path_of_site) else sitefile.EMPTY
                g = net.survey(b["grid"], b["origin"], site["extent"], b.get("zero")) if b.get("grid") else None
                net.keep_heights(self.path_of_site, g)
                Z = [v - g["zero"] for r in g["rows"] for v in r if v is not None] if g else []
                self.reply(200, {"heights": g and {"lowest_m": round(min(Z), 2), "highest_m": round(max(Z), 2), "step_m": g["step_m"], "zero": g["zero"]}})
            elif self.path == "/api/spots":
                if e := photos.errors([b["photo"]]) or net.errors({"marks": b.get("marks", [])}):
                    return self.reply(400, {"errors": e})
                if not photos.laid(b["photo"]):
                    return self.reply(400, {"errors": ["not fitted yet"]})
                self.reply(200, {"points": photos.spots(b["photo"], b["pixels"], b.get("marks", []), b.get("settings"))})
            elif self.path == "/api/lay":  # a photo, or a camera of the site
                if e := sitefile.errors(b["site"]) or (photos.errors([b["photo"]]) if "photo" in b else []) or net.errors({"marks": b.get("marks", [])}):
                    return self.reply(400, {"errors": e})
                c = b["photo"] if "photo" in b else next(c for c in b["site"]["cameras"] if c["id"] == b["camera"])
                if not photos.laid(c):
                    return self.reply(400, {"errors": ["not fitted yet"]})
                self.reply(200, photos.lay(c, b["site"]["extent"], b["site"].get("settings"), photos.relief(b.get("marks", []))))
            elif self.path == "/api/lens":
                self.reply(200, self.long(self.settle, b))
            elif self.path == "/api/straighten":
                self.reply(200, lens.straighten(b["lines"], b["image"], b.get("lens"), b.get("focal_px", 0), b.get("centre")))
            elif self.path == "/api/ways":
                if e := sitefile.errors(b["site"]):
                    return self.reply(400, {"errors": e})
                self.reply(200, {"ways": Ground(b["site"], heights=ai.solid_ai.heights(self)).between(b["a"], b["b"])})
            else:
                self.reply(404, {"errors": ["not found"]})
        except (ArithmeticError, AttributeError, LookupError, OSError, TypeError, ValueError, StopIteration) as e:
            self.reply(400, {"errors": [str(e) or type(e).__name__]})

    def photo(self, data=None):
        """An image laid on the plan: read, or written when data is given. Its name is its identifier, nothing else."""
        m = re.fullmatch(r"/api/photo/([\w-]{1,60})", self.path)
        if not m:
            return self.reply(404, {"errors": ["not a photo"]})
        if m[1] == "steps":  # where the changes of an AI are kept
            return self.reply(400, {"errors": ["a photo cannot be named steps"]})
        path = os.path.join(photos.folder(self.path_of_site), m[1])
        kind = lambda d: next((k for k, start in PICTURES.items() if d.startswith(start)), None)
        if data is not None:
            if not kind(data):
                return self.reply(415, {"errors": ["a photo is a JPEG or a PNG"]})
            told = {}
            if PILLOW:
                try:
                    im, told = lens.read(io.BytesIO(data))
                except ValueError:
                    return self.reply(415, {"errors": ["this photo cannot be read"]})
                f = io.BytesIO()
                im.save(f, "JPEG", quality=95)
                data, told["image"] = f.getvalue(), list(im.size)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            sitefile.write(path, data)
            return self.reply(200, {"errors": [], **told})
        try:
            with open(path, "rb") as f:
                st = os.fstat(f.fileno())
                tag = f'"{st.st_mtime_ns:x}-{st.st_size:x}"'
                if self.headers.get("If-None-Match") == tag:
                    return self.reply(304, b"", tag=tag)
                data = f.read()
        except OSError:
            return self.reply(404, {"errors": ["not a photo"]})
        self.reply(200, data, kind(data) or "application/octet-stream", tag)

    def do_PUT(self):
        if not self.local():
            return
        if self.path.startswith("/api/photo/"):  # an image type makes a browser refuse a request sent by another site's page
            size = self.headers.get("Content-Length", "")
            if self.headers.get("Content-Type") not in PICTURES or not size.isdecimal() or int(size) > PICTURE_BYTES:
                return self.reply(415, {"errors": ["a photo is a JPEG or a PNG, of 50 MB at most"]})
            data = self.rfile.read(int(size))
            return self.photo(data) if len(data) == int(size) else self.reply(400, {"errors": ["the photo did not arrive whole"]})
        if (b := self.body()) is None:
            return
        save = {"/api/photos": photos.save, "/api/marks": net.save, "/api/site": fixed.save}.get(self.path)
        if not save:
            return self.reply(404, {"errors": ["not found"]})
        with self.lock:
            if self.headers.get("If-Match", self.version()) != self.version():
                return self.reply(412, {"errors": ["the files were changed meanwhile by someone else: read them again"]})
            try:
                save(self.path_of_site, b)
            except (TypeError, ValueError) as e:
                return self.reply(400, {"errors": str(e).split("; ")})
            self.reply(200, {"errors": [], "version": self.version()})


class Remote(Handler):
    """The tools of an AI for a caller on another machine: a token, one folder of files, and no page."""
    tokens, within, timeout = (), 50, 60  # an answer is given within this many seconds: what stands between often cuts at 60
    jobs, pool, waiting, counting = None, None, 32, None  # calculations a caller can have asked for and not come back for, on the plan and in its copies together

    def local(self):
        return bool(self.reply(404, {"errors": ["not found"]}))

    def do_GET(self):
        self.reply(200, {"status": "ok"}) if self.path == "/health" else self.reply(405 if self.path == "/mcp" else 404, {"errors": ["not here"]})

    def do_POST(self):
        said = self.headers.get("Authorization", "").encode()
        self.caller = max((n for n, t in enumerate(self.tokens) if hmac.compare_digest(said, b"Bearer " + t.encode())), default=None)
        if self.caller is None:
            return self.reply(401, {"errors": ["a token is needed"]})
        try:
            size = int(self.headers.get("Content-Length", 0))
        except ValueError:
            size = -1
        if self.path != "/mcp" or not 0 <= size <= 2_000_000:
            return self.reply(404 if self.path != "/mcp" else 413, {"errors": ["not here, or too large"]})
        if (b := self.body()) is not None:
            r = ai.answer(self, b)
            self.reply(200, r) if r else self.reply(202, b"")

    def timely(self, name, asked, work):
        """A long calculation goes on when its answer would come too late: the same call, made again
        by the same caller, gives it, and says so when the files changed since. That of `trial` is given up once the same AI
        has changed something else: `back` asked again then is for what it did since, and an old answer would hide that nothing came."""
        def run():
            before, was = self.version(), ai.kept_now(self)
            out = work()
            return (out, self.version(), ai.kept_now(self)) if "undo" in out[0] else (out, before, was)  # undo: it wrote something itself

        def told(r):
            out, version, was = r
            since = version != self.version() and ai.changed_since(self, was)
            return [{**out[0], "out_of_date": f"changed since this was worked out: {', '.join(ai._some(since))}. Call {name} again only if that counts for you"}, *out[1:]] if since else out
        key = self.caller, self.trial, name, json.dumps(asked, sort_keys=True)
        with self.counting:
            if name not in ai.READS or name == "trial" and set(asked) - {"who"}:
                for k in [k for k in self.jobs if k[0] == self.caller and k[2] == "trial" and k != key and json.loads(k[3]).get("who") == asked.get("who")]:
                    del self.jobs[k]
            if not (job := self.jobs.get(key)):
                mine = [k for k in self.jobs if k[0] == self.caller]
                if sum(not self.jobs[k].done() for k in mine) >= self.waiting:
                    raise ValueError(f"{self.waiting} calculations are still running or waiting: call one of them again for its answer first")
                for k in [k for k in mine if self.jobs[k].done()][:-self.waiting]:  # answers nobody came back for
                    del self.jobs[k]
                job = self.jobs[key] = self.pool.submit(self.who, name in ai.QUICK, run)
        try:
            return told(job.result(self.within))
        except concurrent.futures.TimeoutError:
            if job.done():  # just finished, or the tool's own error
                return told(job.result())
            return [{"running": True, "then": f"still calculating: call {name} again, the same way, for its answer"}]
        finally:
            with self.counting:
                if job.done() and self.jobs.get(key) is job:
                    del self.jobs[key]


def server(path, port=8377, frigate=None, workers=1):
    return Server(("127.0.0.1", port), type("H", (Handler,), {**trial.state(path), "frigate": frigate, "workers": workers, "trials": trial.found(path)}))


def remote(local, host, port, tokens, files, within=50, cameras=False, calls=8):
    """Beside the editor `local`, the same work given to an AI elsewhere. It gets no image of the linked cameras unless `cameras`.
    `calls` of its tools work at the same time, the next ones wait for their turn (`share.Turns`)."""
    if not tokens or not all(len(t) >= 20 for t in tokens):
        raise ValueError("a token of 20 characters or more is needed for each caller")
    if not files or not os.path.isdir(files):
        raise ValueError("the folder of the files the AI can read is needed (--files)")
    return Server((host, port), type("R", (Remote, local.RequestHandlerClass), {"tokens": tokens, "files": files, "frigate": local.RequestHandlerClass.frigate if cameras else None, "within": within, "jobs": {}, "counting": threading.Lock(), "pool": share.Turns(calls)}))
