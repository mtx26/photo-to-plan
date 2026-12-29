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

from . import materials, net, photos, solid
from . import site as sitefile


def state(path):
    """What the program keeps in memory of a plan while it is worked on: one for the plan, one for each copy."""
    return {"path_of_site": path, "lock": threading.RLock(), "looks": [], "model": {}, "making": threading.Lock(), "giving": threading.Lock(), "given": [], "acts": [], "doing": [], "busy": [], "proposed": {}, "holes": [], "ended": {}}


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
    for k in ("alike.json", "compared.json"):
        if (folder / k).exists():
            shutil.copy2(folder / k, d / "site.photos")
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
    save, told = {"site.photos/photos.json": photos.save, "site.photos/marks.json": net.save}, {"site.json": sitefile.text, "site.photos/solids.json": solid.text}
    for k, v in now.items():
        to = Path(path) if k == "site.json" else Path(photos.folder(path), k.split("/", 1)[1])
        if v is None:
            to.unlink(missing_ok=True)
        elif k in save:
            save[k](path, v)
        else:
            sitefile.write(str(to), told.get(k, lambda v: json.dumps(v, ensure_ascii=False))(v))


def _met(now, was, new, lost, stands=0):
    """`sitefile.moved` for whole plans, their materials in them: what a version writes in the colour of a material is worked out its own
    way, so two files, each on its own, can differ where nobody changed anything. A model or a material both changed is named as such."""
    kinds, L = {"things": "model", "materials": "material"}, (now, was, new)
    out = sitefile.moved(*({k: v for k, v in s.items() if k not in kinds} for s in L), lost, stands=stands)
    for p, said in kinds.items():
        own = {n: sitefile.moved(*(s.get(p, {}).get(n, sitefile.GONE) for s in L), lost, f"{said} {n}", stands) for n in dict.fromkeys(n for s in L for n in s.get(p, {}))}
        if (own := {n: v for n, v in own.items() if v is not sitefile.GONE}) or p in now:
            out[p] = own
    return out


def _files(site, heights, there):
    """A plan and its heights as the files that keep them; `there`, those that exist already."""
    (site, stuffs), (heights, later) = materials.apart(site), solid.apart(heights)
    return {"site.json": site, "site.photos/solids.json": heights, **{k: v for k, v in (("site.photos/materials.json", stuffs), ("site.photos/later.json", later)) if v != sitefile.ASIDE[k] or k in there}}


def _named(lost, *sites):
    """A height is known by the thing it is of: its name."""
    names = {o["id"]: o["name"] for s in sites for p in ("elements", "openings", "spaces", "cameras") for o in s.get(p, [])}
    return list(dict.fromkeys(names.get(n, n) for n in lost))


def back(t, path, plan, copy, past, apart, told_only=False):
    """What the trial drew put on the plan, thing by thing: things, their heights and the models. `past` tells how a thing, as it was
    and as it is, is out of the zone; `apart`, whether the zone holds only a part of the plan. Answers with what came, what stays in
    the trial with the reason, and what the plan keeps since both changed it. `told_only`: what would stay, nothing being written."""
    base, read = Path(t["state"]["path_of_site"]).parent / "base", lambda p, none, by: by(str(p)) if p and p.exists() else none
    (now, was, tried), (up, low, high), P = ([read(f, none, by) for f in (plan.get(k), base / k, copy.get(k))] for k, none, by in (("site.json", sitefile.EMPTY, sitefile.raw), ("site.photos/solids.json", [], solid.raw), ("site.photos/photos.json", [], lambda p: json.loads(Path(p).read_text(encoding="utf-8")))))
    by, ids, seen = lambda L: {o["id"]: o for o in L}, lambda *L: dict.fromkeys(o["id"] for l in L for o in l), {c["id"] for c in P[0]}
    came, stays, lost, new = [], {}, [], dict(was)
    everything = {i: o for s in (was, now, tried) for p in ("elements", "openings", "spaces", "cameras") for i, o in by(s.get(p, [])).items()}
    heights = lambda L, i: [o for o in L if o["id"] == i]
    took = set()
    for p in ("elements", "openings", "spaces"):
        a, z, n = (by(s.get(p, [])) for s in (was, tried, now))
        out = []
        for i in ids(was.get(p, []), tried.get(p, [])):
            changed = a.get(i) != z.get(i) or heights(low, i) != heights(high, i)
            if changed:
                name = everything[i]["name"]
                if far := past(a.get(i), z.get(i), n.get(i), *({"shape": o["shape"]} for L in (low, high) for o in heights(L, i) if "shape" in o)):
                    stays[name] = far
                elif any("photo" in r and r["photo"] not in seen for o in heights(high, i) for r in o.get("reads", [])):
                    stays[name] = "its height was clicked in a photo that only the trial has: add that photo to the plan, or give its height (tall_m, height_m)"
                else:
                    took.add(i)
                    came.append(name)
            o = (z if not changed or i in took else a).get(i)
            out += [o] if o else []
        new[p] = out
    roofs = [o for o in up if "cover_material" in o]
    for part, said in (("things", "model"), ("materials", "material")):
        own = {**was.get(part, {})}
        for k in {**own, **tried.get(part, {})}:
            if (m := tried.get(part, {}).get(k)) != was.get(part, {}).get(k):
                if apart and k in now.get(part, {}) and any((o.get("thing") == k if said == "model" else k in materials.of(now, o, roofs)) and past(o) for o in now["elements"]):
                    stays[f"{said} {k}"] = "things out of your zone are drawn with it"
                    continue
                came.append(f"{said} {k}")
                own.pop(k, None) if m is None else own.update({k: m})
        if own:
            new[part] = own
    if told_only:
        return stays
    site = _met(now, was, new, lost)
    out = _files(site, sitefile.moved(up, low, [o for o in low if o["id"] not in took] + [o for o in high if o["id"] in took], lost), plan)
    lost = _named(lost, was, now, tried)
    if e := sound(path, out):
        raise ValueError(f"what this trial did does not go with the plan as it is now ({'; '.join(e[:3])}): nothing was changed. Call update first, and look at it in the trial")
    put(path, out)
    return [n for n in dict.fromkeys(came) if n not in lost], stays, lost


def update(t, plan, copy, same, stands=0):
    """The copy brought up to date: the plan as it is now, with what the trial changed put again on it. Where both changed the same
    thing the plan stands, and the thing is named. With `stands` 2 the copy keeps its own version of those, and its base the one both
    began from: they are told apart from the plan as before. `plan` and `copy` are the files of each."""
    path = t["state"]["path_of_site"]
    d = Path(path).parent
    base = {k: p for k in {*plan, *copy} | {f"site.photos/{p.name}" for p in (d / "base" / "site.photos").iterdir()} if (p := d / "base" / k).exists()}
    read = lambda L, k: json.loads(L[k].read_text(encoding="utf-8")) if k in L else sitefile.ASIDE.get(k)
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
    aside = {k for k in sitefile.ASIDE if k in now}
    for L in (now, was, mine):  # whole, as `back` compares them
        stuffs, later = (L.pop(k, sitefile.ASIDE[k]) for k in ("site.photos/materials.json", "site.photos/later.json"))
        L["site.json"], L["site.photos/solids.json"] = sitefile.whole(L.get("site.json") or sitefile.EMPTY, stuffs), solid.whole(L.get("site.photos/solids.json") or [], later)
    plans, heights = ([L.pop(k) for L in (now, was, mine)] for k in ("site.json", "site.photos/solids.json"))

    def met(stands, lost):
        return {**{k: sitefile.moved(now[k], was[k], mine[k], lost, stands=stands) for k in now}, **_files(_met(*plans, lost, stands), sitefile.moved(*heights, lost, stands=stands), aside)}
    out = met(stands, lost)
    began = met(1, []) if stands and lost else {}
    lost = _named(lost, *plans)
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
    put(str(d / "base" / "site.json"), began)
    t["state"]["ended"].clear()
    shutil.rmtree(folder / "steps", ignore_errors=True)  # going back past this would undo what came from the plan
    t.update(_tell(d, updated=time.time()))
    return lost
