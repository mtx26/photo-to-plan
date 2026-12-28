"""Trials: an AI tries something in a copy of the plan, with the same tools; the plan itself does not move.

Beside the plan, in `site.photos/trials/N/`: `site.json` and `site.photos/`, the copy, laid out as the plan is; `base/`, the plan as it
was when the copy was taken or last brought up to date; `trial.json`, whose it is and its report. An image is a second name of the same
file, so a copy takes little room.
"""
import json
import os
import shutil
import threading
import time
from pathlib import Path

from . import net, photos, solid
from . import site as sitefile


def state(path):
    """What the program keeps in memory of a plan while it is worked on: one for the plan, one for each copy."""
    return {"path_of_site": path, "lock": threading.RLock(), "looks": [], "model": {}, "shown": {}, "making": threading.Lock(), "giving": threading.Lock(), "given": [], "acts": [], "doing": [], "busy": [], "proposed": {}, "holes": []}


def _folder(path):
    return Path(photos.folder(path), "trials")


def _told(d):
    return json.loads((d / "trial.json").read_text(encoding="utf-8"))


def _tell(d, **more):
    told = {**(_told(d) if (d / "trial.json").exists() else {}), **more}
    sitefile.write(str(d / "trial.json"), json.dumps(told, ensure_ascii=False))
    return told


def found(path):
    """{number: a copy}, as they are on the disk when the program starts. One without `trial.json` was stopped while it was made."""
    L = sorted((d for d in _folder(path).glob("[0-9]*") if (d / "trial.json").exists()), key=lambda d: int(d.name))
    return {d.name: {**_told(d), "state": state(str(d / "site.json"))} for d in L}


def start(path, trials, who, files, same):
    n = str(max([0, *(int(d.name) for d in _folder(path).glob("[0-9]*"))]) + 1)
    d = _folder(path) / n
    for to in (d, d / "base"):
        (to / "site.photos").mkdir(parents=True)
        for k, p in files.items():
            same(p, to / k)
    folder = Path(photos.folder(path))
    if (folder / "plans").is_dir():
        shutil.copytree(folder / "plans", d / "site.photos" / "plans")
    if (folder / "alike.json").exists():
        shutil.copy2(folder / "alike.json", d / "site.photos")
    sitefile.write(str(d / "site.photos" / "zones.json"), json.dumps({who: None}))  # alone in its copy: all of it is its zone
    trials[n] = {**_tell(d, who=who, began=time.time()), "state": state(str(d / "site.json"))}
    return n


def report(t, said):
    t.update(_tell(Path(t["state"]["path_of_site"]).parent, report=said, reported=time.time()))


def end(trials, n):
    d = Path(trials.pop(n)["state"]["path_of_site"]).parent
    (d / "trial.json").unlink()  # first: stopped halfway, it is not found again
    shutil.rmtree(d, ignore_errors=True)


def sound(path, now):
    """What is wrong with these files put together, `now` holding those that changed."""
    P = now["site.photos/photos.json"] if now.get("site.photos/photos.json") is not None else photos.load(path)
    M = now.get("site.photos/marks.json") or net.load(path)
    return photos.errors(P) or net.errors(M, P) or ("site.json" in now and sitefile.errors(now["site.json"] or sitefile.EMPTY)) or solid.errors(now.get("site.photos/solids.json") or [])


def put(path, now):
    """These files written in their place; None takes one away."""
    save = {"site.json": sitefile.save, "site.photos/photos.json": photos.save, "site.photos/marks.json": net.save, "site.photos/solids.json": solid.save}
    for k, v in now.items():
        to = Path(path) if k == "site.json" else Path(photos.folder(path), k.split("/", 1)[1])
        if v is None:
            to.unlink(missing_ok=True)
        elif k in save:
            save[k](path, v)
        else:
            sitefile.write(str(to), json.dumps(v))


def update(t, plan, copy, same):
    """The copy brought up to date: the plan as it is now, with what the trial changed put again on it. Where both changed the same
    thing the plan stands, and the thing is named. `plan` and `copy` are the files of each."""
    path = t["state"]["path_of_site"]
    d = Path(path).parent
    base = {k: p for k in {*plan, *copy} | {f"site.photos/{p.name}" for p in (d / "base" / "site.photos").iterdir()} if (p := d / "base" / k).exists()}
    read = lambda L, k: json.loads(L[k].read_text(encoding="utf-8")) if k in L else None
    key = lambda L, k: (L[k].stat().st_size, L[k].stat().st_mtime_ns) if k in L else None  # an image is replaced, never written over
    images = {k for k in {*plan, *copy, *base} if not k.endswith(".json")}
    lost, now, was, mine = [], {}, {}, {}
    for k in {k for k in {*plan, *copy, *base} if k.endswith(".json")}:
        now[k], was[k], mine[k] = (read(L, k) for L in (plan, base, copy))
    here, old, tried = ({c["id"]: c for c in L.get("site.photos/photos.json") or []} for L in (now, was, mine))
    theirs = set()  # photos both changed, one of them the image itself: its clicks are told in pixels, so all of it stays as the plan has it
    for i in here.keys() & old.keys() & tried.keys():
        if here[i] != old[i] != tried[i] and any(key(L, f"site.photos/{i}") != key(base, f"site.photos/{i}") for L in (plan, copy)):
            theirs.add(i)
            lost.append(here[i]["name"])
    if theirs:
        mine["site.photos/photos.json"] = [old[c["id"]] if c["id"] in theirs else c for c in mine["site.photos/photos.json"]]
    out = {k: sitefile.moved(now[k], was[k], mine[k], lost) for k in now}
    if e := sound(path, out):
        raise ValueError(f"what this trial did no longer goes with the plan ({'; '.join(e[:3])}): nothing was changed. Undo that in the copy first, or start another trial")
    folder, kept = Path(photos.folder(path)), {c["id"] for c in out.get("site.photos/photos.json") or []}
    for k in images:
        i = k.split("/", 1)[1].removesuffix(".asis")
        if i not in kept:
            (folder / k.split("/", 1)[1]).unlink(missing_ok=True)
        elif i in theirs or key(copy, k) == key(base, k):  # not changed by the trial: that of the plan
            same(plan[k], folder / k.split("/", 1)[1]) if k in plan else (folder / k.split("/", 1)[1]).unlink(missing_ok=True)
    put(path, out)
    shutil.rmtree(d / "base")
    (d / "base" / "site.photos").mkdir(parents=True)
    for k, p in plan.items():
        same(p, d / "base" / k)
    shutil.rmtree(folder / "steps", ignore_errors=True)  # going back past this would undo what came from the plan
    t.update(_tell(d, updated=time.time()))
    return lost
