"""A fixed camera placed from one of its images: the image is a photo of the adjustment, and where it was taken from is the
place of the camera. With it, what that place is worth: each thing that holds it is left out in turn.
"""
import copy
import json
import math
import os

from . import lens, net, photos
from . import site as sitefile
from .photos import _solve

ANGLES = ("yaw_deg", "pitch_deg", "roll_deg")
LEFT = 1e-4  # of its weight is left to a thing left out: what it alone holds, the place of a photo, then stays where it is
THIRDS = (("left", "middle", "right"), ("top", "centre", "bottom"))


def as_taken(P, c):
    """The photos with the images of this device as the camera gave them: one redrawn to set it right is no longer what the
    camera shows. The clicks go back with them, and the lens is that of the camera."""
    out = []
    for o in P:
        if "was" in o and (o is c or c.get("device") and o.get("device") == c["device"]):
            image, was = lens._was(o)
            _, _, back, k = lens.right(image, was)
            go = lambda p: {**p, "image": back(p["image"]) or p["image"]}
            o = {**{a: v for a, v in o.items() if a not in ("was", "lines", "uprights")}, "image": image, "marks": [go(p) for p in o.get("marks", [])], "points": [go(p) for p in o.get("points", [])],
                 **({"lens": "cylinder" if was[1] > 0 else "fisheye"} if was[1] else {}), "distortion": was[0],
                 **({"focal_px": o["focal_px"] / k} if "focal_px" in o else {}),
                 **({"known": {a: [n / k for n in v] if a == "focal_px" else v for a, v in o["known"].items()}} if "known" in o else {})}
        out.append(o)
    return out


def converted(c, image, part=None):
    """A camera told for its image of another size, exactly. `part` is what that image shows of this one, [left, top,
    width, height], when it is not all of it. Returns the camera and the way of a pixel."""
    x, y, w, h = part or (0, 0, *c["image"])
    k, W = image[0] / w, c["image"][0]
    if not (0 <= x and 0 <= y and 0 < w <= W - x + .5 and 0 < h <= c["image"][1] - y + .5):
        raise ValueError(f"part is not inside the image, {W} x {c['image'][1]}")
    if abs(image[1] / h / k - 1) > .01:
        raise ValueError(f"an image of {image[0]} x {image[1]} is not one of {w:g} x {h:g} made smaller: say with `part` what it shows of it")
    way = lambda p: [round((p[0] - x) * k, 2), round((p[1] - y) * k, 2)]
    cu, cv = way(c.get("centre") or (W / 2, c["image"][1] / 2))
    out = {**{a: c[a] for a in ("x", "y", "height_m", *ANGLES)}, "image": list(image), "focal_px": c["focal_px"] * k, "distortion": c.get("distortion", 0) * (w / W) ** 2}
    if "lens" in c:
        out["lens"] = c["lens"]
    if math.dist((cu, cv), (image[0] / 2, image[1] / 2)) > .5:  # half a pixel is the rounding of the sizes
        out["centre"] = [cu, cv]
    return out, way


def _without(R, C, pose):
    """What becomes of an adjustment when these rows are left out: how far the unknowns `pose` move, and the gaps of the rows
    themselves, which then no longer hold anything. Worked out from the slopes, without adjusting again."""
    CJ = [{k: sum(v * C[i][k] for i, v in d.items()) for k in {*pose, *(k for _, q, _ in R for k in q)}} for _, d, _ in R]
    M = [[(i == j) * (1 + LEFT) / w - sum(v * CJ[j][k] for k, v in d.items()) for j in range(len(R))] for i, (_, d, w) in enumerate(R)]
    y = _solve(M, [e for e, *_ in R])
    return [sum(q[k] * v for q, v in zip(CJ, y)) for k in pose], [v / w for v, (*_, w) in zip(y, R)]


def place(P, kept, site, heights, photo, image=None, part=None, hidden=lambda c, x, y, z: False):
    """The camera that took a placed photo, for its image of size `image`, and what its place is worth. The clicks and the
    known things are those of the last adjustment accepted. `hidden` says what cannot be seen from there."""
    c = next(c for c in P if c["id"] == photo)
    if c.get("view") == "above":
        raise ValueError(f"{c['name']} is a view from above, not the image of a camera")
    if not photos.laid(c):
        raise ValueError(f"{c['name']} is not placed yet: adjust first")
    n, at, _, marks, s = net.held(as_taken(P, c), kept["marks"], kept["ties"], {**site.get("settings", {}), "heights": heights})
    n.run(2)
    at, C = n.places(), n.spread()
    judged, own = n.judged(C), next(p for p in n.pictures() if p["id"] == photo)
    i, l = n.where["photo", photo], n.where[n.lens(own)]
    pose, side = [*range(i, i + 6), l], max(own["image"])
    # Each thing that holds the camera, left out: a mark clicked in its image, another photo, an outline, a known size.
    by, name, groups = {m["id"]: m for m in marks}, {o["id"]: o["name"] for o in [*P, *marks]}, {}
    for e, d, who in n.clicks(n.x) + n.known(n.x):
        if who and d:
            what = ("click", who[1]) if who[0] == photo else net._held(by[who[1]]) if who[0] == "mark" and who[1] in by else who[:2] if who[0] in ("tie", "mark") else ("photo", who[0])
            groups.setdefault(what, []).append((e, d, 1 if abs(e) < 2 else 2 / abs(e)))
    # Without the only thing whose place is known, all would slide together: nothing would be learnt of the camera.
    if len(anchors := {net._held(m) for m in n.marks.values() if m.get("ground")}) == 1 and not any(net._over(p) and p.get("known") for p in n.pics):
        groups.pop(*anchors, None)
    far, held_by, alone = [math.sqrt(max(0, C[k][k])) for k in pose], [None] * len(pose), {}
    worth = {(p["mark"], p.get("at")): p.get("px", net._worth(own, s)) for p in own["marks"]}
    for what, R in groups.items():
        moved, gaps = _without(R, C, pose)
        for j, d in enumerate(moved):
            if abs(d) > far[j]:
                far[j], held_by[j] = abs(d), what
        if what[0] == "click":
            alone[what[1]] = math.hypot(*gaps) * min(v for (m, _), v in worth.items() if m == what[1])
    if any(abs(math.remainder(own[k] - c[k], 360)) > max(.05, 2 * v) for k, v in zip(net.POSE, far)):  # metres or degrees, beyond its margin
        raise ValueError(f"the clicks changed since the last adjustment, and {c['name']} would move: adjust first")
    # Clicked in two other photos or more, the camera has a place of its own: without the tie, does its image agree?
    outside = None
    for k, t in enumerate(n.ties):
        if t["kind"] == "camera" and t["photo"] == photo and ("tie", k) in groups:
            j, by_photos = n.where["mark", t["marks"][0]], sorted({p["id"] for p in n.pics for q in p["marks"] if q["mark"] == t["marks"][0]})
            if len(by_photos) > 1:
                moved, _ = _without(groups["tie", k], C, [i, i + 1, i + 2, j, j + 1, j + 3])
                apart = [n.x[i + a] + moved[a] - n.x[j + b] - moved[3 + a] for a, b in ((0, 0), (1, 1), (2, 3))]
                outside = {"photos": by_photos, "apart_m": round(math.hypot(*apart[:2]), 2), "height_apart_m": round(abs(apart[2]), 2)}
    camera, way = converted(own, image or own["image"], part)
    points, clicks = [], []
    seen = {(g["mark"], g.get("at")): g for g in net.gaps(own, at, s, judged)}
    for asked, p in zip(c["marks"], own["marks"]):
        if not (g := seen.get((p["mark"], p.get("at")))):
            continue
        m = by[p["mark"]]
        clicks.append({"mark": p["mark"], **{k: g[k] for k in ("at", "px", "cm") if k in g}, **({} if g.get("unchecked") or p["mark"] not in alone else {"left_out_px": round(alone[p["mark"]], 1)}), "doubt": g["doubt"], "unchecked": g.get("unchecked", False), "image": asked["image"]})
        uv = way(p["image"])
        if not p.get("at") and not m.get("raised") and m.get("margin_m", math.inf) <= s["camera_point_m"] and abs(at[p["mark"]][2]) < 1 and all(0 <= v <= size for v, size in zip(uv, camera["image"])):
            points.append({"image": uv, "ground": [round(v, 2) for v in at[p["mark"]][:2]]})
    here = copy.copy(n)
    here.pics = [p for p in n.pics if p["id"] == photo]
    shown = lens.right(*lens._was(c))[1] if "was" in c else lambda p: p
    find = [{**{k: g[k] for k in ("mark", "at") if k in g}, "image": shown(g["image"]), "around_px": g["around_px"]} for g in net.suggest((here, at, C, marks, s), hidden)]
    seen = {q["id"] for t in n.ties if t["kind"] == "camera" and t["photo"] == photo for q in n.pics for p in q["marks"] if p["mark"] == t["marks"][0]}
    place, shows = (own["x"], own["y"], own["height_m"]), []
    for o in P:  # where the camera itself should be seen
        if o["id"] in seen or o is c or net._over(o) or not photos.laid(o) or (c.get("device") and o.get("device") == c["device"]):
            continue
        uv, away = photos.eye(o).project(*place), max(.5, math.dist(place[:2], (o["x"], o["y"])))
        if uv and all(0 <= v <= size for v, size in zip(uv, o["image"])):
            shows.append({"photo": o["id"], "image": [round(v, 1) for v in uv], "around_px": round(max(far[:3]) * o["focal_px"] / away, 1), "px_per_m": round(o["focal_px"] / away), **({"maybe_hidden": True} if hidden(o, *place) else {})})
    rms = lambda L: round(math.sqrt(sum(v * v for v in L) / len(L)), 1) if L else None
    sure = [g["left_out_px"] for g in clicks if "left_out_px" in g]
    W, H = own["image"]
    cells = {(min(2, int(3 * p["image"][0] / W)), min(2, int(3 * p["image"][1] / H))) for p in own["marks"]}
    says = lambda k: k and {"kind": k[0], "name": f"{k[1] + 1}" if k[0] == "tie" else name.get(k[1], k[1])}
    margin = {k: round(v * f, d) for k, v, f, d in zip((*net.POSE, "focal_px"), far, (1,) * 6 + (camera["focal_px"] / own["focal_px"] * side,), (2, 2, 2, 2, 2, 2, 1))}
    return {"camera": {**{k: [round(q, 2) for q in v] if k == "centre" else v if k in ("image", "lens") else round(v, 5 if k == "distortion" else 3) for k, v in camera.items()}, "points": points},
            "margin": margin, "hangs_on": says(held_by[max((0, 1), key=lambda j: far[j])]),
            "gap_px": rms([g["px"] for g in clicks if "px" in g]), "left_out_px": rms(sure), "left_out": len(sure), "click_px": round(net._worth(own, s), 1),
            "clicks": sorted(clicks, key=lambda g: (not g["doubt"], -g.get("left_out_px", 0))),
            "shown_in": sorted(shows, key=lambda q: ("maybe_hidden" in q, -q["px_per_m"]))[:8], **({"outside": outside} if outside else {}),
            "find": find[:12], "bare": [" ".join((THIRDS[1][b], THIRDS[0][a])) for b in range(3) for a in range(3) if (a, b) not in cells]}


def put(site, camera, name, range_m=None):
    """The site with this camera, new or in the place of the one of this name, and the one it was. What was clicked to fit
    the old one is not kept: its image may have turned since."""
    old = next((c for c in site["cameras"] if name in (c["id"], c["name"], c.get("frigate"))), None)
    if not old and any(o["id"] == name for part in ("elements", "openings", "spaces") for o in site[part]):
        raise ValueError(f"{name} is already the name of something else on the plan")
    new = {**({k: old[k] for k in ("id", "name", "frigate", "range_m") if k in old} if old else {"id": name, "name": name, "range_m": 15}), **({"range_m": range_m} if range_m else {}), **camera}
    return {**site, "cameras": [new if c is old else c for c in site["cameras"]] + ([] if old else [new])}, new, old


def _file(site_path):
    return os.path.join(photos.folder(site_path), "cameras.json")


def before(site_path):
    """The previous place of each camera, by identifier."""
    try:
        with open(_file(site_path), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def save(site_path, site):
    """Writes the site; a camera that is elsewhere, or looks another way, than in the file leaves its previous place beside it."""
    fit = lambda c: [c.get(k) for k in (*photos.FOUND, "image", "lens", "centre")]
    try:
        new, old = {c["id"]: fit(c) for c in site["cameras"]}, sitefile.load(site_path)["cameras"]
    except (FileNotFoundError, KeyError, TypeError, ValueError):  # no file yet, or one of the two cannot be read: `sitefile.save` tells
        old = []
    sitefile.save(site_path, site)
    if moved := {c["id"]: c for c in old if new.get(c["id"], fit(c)) != fit(c)}:
        os.makedirs(photos.folder(site_path), exist_ok=True)
        with open(_file(site_path) + ".new", "w", encoding="utf-8") as f:
            json.dump({**before(site_path), **moved}, f, ensure_ascii=False)
        os.replace(_file(site_path) + ".new", _file(site_path))


def back(site, site_path, name):
    """The site with a camera where it was before, and that camera; done again, it goes forth."""
    now = next((c for c in site["cameras"] if name in (c["id"], c["name"], c.get("frigate"))), None)
    if not now or not (old := before(site_path).get(now["id"])):
        raise ValueError(f"no previous place is kept for a camera {name}")
    return {**site, "cameras": [old if c is now else c for c in site["cameras"]]}, old
