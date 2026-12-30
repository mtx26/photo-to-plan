"""What the program in Python makes of a plan, for `same.rs` to hold the one in Rust to it.

    python server/tests/reference.py SITE.json OUT.json [PIXELS ACROSS A PICTURE]

The photos and the heights are read beside the plan, as the program does. The plan is only read. The pictures go beside OUT.json, as OUT.pixels."""
import json
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from photo_to_plan import beside, materials, model, photos, site as sitefile, solid, things, walk  # noqa: E402


def models(site):
    out = []
    for name, m in site.get("things", {}).items():
        if "parts" in m:
            out.append({"name": name, "model": m, "faces": [[k, l, f] for k, l, f in things.built(m)]})
    return out


def stood(site):
    out = []
    for e in site["elements"]:
        if m := things.of(site, e.get("thing")):
            P = walk.outline(e["shape"])
            front = e.get("front_deg")
            F = things.stood(m, e["shape"], P, 1, 3, lambda x, y: .1 * x - .05 * y, "wood", front)
            out.append({"name": e["name"], "model": m, "shape": e["shape"], "front": front, "faces": [[k, l, f] for k, f, l in F]})
    return out


def cameras(P):
    out, some = [], random.Random(1)
    for c in P:
        if photos.laid(c) and c.get("view") != "above":
            eye, (W, H) = photos.eye(c), c["image"]
            pixels = [[some.uniform(0, W), some.uniform(0, H)] for _ in range(20)]
            places = [[c["x"] + some.uniform(-20, 20), c["y"] + some.uniform(-20, 20), some.uniform(0, 5)] for _ in range(20)]
            out.append({"pose": c, "pixels": pixels, "sights": [eye._sight(*p) for p in pixels], "places": places, "projected": [eye.project(*p) for p in places]})
    return out


def scene(path, site):
    S = solid.scene(path, site)
    e = site["extent"]
    spots = [[e["width_m"] * i / 20, e["height_m"] * j / 20] for i in range(21) for j in range(21)]
    keys = ("id", "part", "form", "points", "ground_m", "low_m", "high_m", "under_m", "ridge", "up", "margins_m", "state", "why")
    return {"ground": [[*p, S.ground(*p), S.ground_m(*p)] for p in spots], "things": [{k: t.get(k) for k in keys} for t in S.things],
            "slabs": [[i, [[x, y, solid._high(s["plane"], x, y)] for x, y in spots]] for i, s in S.slabs.items() if s["plane"]],
            "on": sorted([i, s] for i, (s, _) in S.on.items()), "afloat": sorted(S.afloat.items())}


def told(painted):
    """What one material covers, in few numbers that do not hang on the order of its triangles."""
    size = lambda T: math.dist((0, 0, 0), [((b[i] - a[i]) * (c[j] - a[j]) - (b[j] - a[j]) * (c[i] - a[i])) / 2 for a, b, c in [T] for i, j in ((1, 2), (2, 0), (0, 1))])
    out = []
    for q in painted:
        areas, longs = [(size(T), [sum(p[k] for p in T) / 3 for k in range(3)]) for T in q["triangles"]], [(math.dist(l[0][:2], l[1][:2]), [(l[0][k] + l[1][k]) / 2 for k in range(3)]) for l in q["lines"]]
        sums = lambda L: [sum(s for s, _ in L), *(sum(s * m[k] for s, m in L) for k in range(3))]
        out.append({"look": q["look"], "fill": q["fill"], "edge": q["edge"], "thin": q.get("thin", 1), "bricks": q.get("bricks", []), "stuff": (materials.read(q["layers"]) or {}).get("name") if "layers" in q else None, "packed": materials.packed(q["layers"])[1] if "layers" in q else [],
                    "strokes": q.get("strokes"), "pieces": q.get("pieces"), "turn_deg": q.get("turn_deg", 0), "sheet": q.get("sheet", False), "triangles": len(q["triangles"]), "area": sums(areas), "lines": len(q["lines"]), "length": sums(longs),
                    "soft": [sum(n[k] for N in q.get("soft", []) for n in N) for k in range(3)]})
    return out


def parts(path, site, zone=None):
    return [{"name": o["name"], "painted": told(o.get("painted", [o]))} for o in model.each_part(solid.scene(path, site), zone)]


def pictures(path, site, to, across):
    """What each photo should show: its size and the pixels of each thing, one after the other in a file."""
    out, L = [], list(model.each_part(solid.scene(path, site), None))
    with open(to, "wb") as f:
        for c in photos.load(path):
            if photos.laid(c) and c.get("view") != "above":
                (W, H), data, count = beside.seen(L, photos.eye(c), [0, 0, *c["image"]], across=across)
                f.write(data)
                out.append({"pose": c, "size": [W, H], "seen": sorted(count.items())})
    return out


def main(path, to, across=480):
    site = sitefile.load(path)
    outlines = [{"shape": e["shape"], "outline": walk.outline(e["shape"]), "core": walk.core(walk.outline(e["shape"]))} for e in site["elements"] if e["does"] != "line"]
    Path(to).write_text(json.dumps({"models": models(site), "stood": stood(site), "cameras": cameras(photos.load(path)), "outlines": outlines, "scene": scene(path, site), "parts": parts(path, site),
                                    "pictures": pictures(path, site, Path(to).with_suffix(".pixels"), int(across))}))


main(*sys.argv[1:])
