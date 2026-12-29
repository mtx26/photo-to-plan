"""What the program in Python makes of a plan, for `same.rs` to hold the one in Rust to it.

    python server/tests/reference.py SITE.json OUT.json

The photos and the heights are read beside the plan, as the program does. The plan is only read."""
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from photo_to_plan import photos, site as sitefile, things, walk  # noqa: E402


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


def main(path, to):
    site = sitefile.load(path)
    outlines = [{"shape": e["shape"], "outline": walk.outline(e["shape"]), "core": walk.core(walk.outline(e["shape"]))} for e in site["elements"] if e["does"] != "line"]
    Path(to).write_text(json.dumps({"models": models(site), "stood": stood(site), "cameras": cameras(photos.load(path)), "outlines": outlines}))


main(*sys.argv[1:])
