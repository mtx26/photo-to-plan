"""Which parts of the photos were never looked at closely beside the 3D: what is missing there, nobody could have seen."""

import json
import os
from pathlib import Path

from . import photos
from . import site as sitefile
from .walk import inside

CELLS = 12  # along a photo, and as many down it
VIEW = 4  # cells along and down one picture: a third of the photo. A picture that shows more of it is from too far to find a post that is missing
LEAST = 4  # cells of a picture: what is left of less is counted, and not proposed
LOW, HIGH = -3, 4  # metres above the plan: where what is drawn stands
WHERE = {"x": .25, "y": .25, "height_m": .25, "yaw_deg": 1, "pitch_deg": 1, "roll_deg": 1, "focal_px": .02}  # a photo that moves by more is looked at again; the last one is a share


def path(site):
    return os.path.join(photos.folder(site), "compared.json")


def _load(site):
    p = Path(path(site))
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _there(c, o):
    """Whether what is kept of a photo was seen from where it is now."""
    was = o.get("placed", {})
    return was.get("image") == c["image"] and all(k in was and abs(c[k] - was[k]) <= far * (c[k] if k == "focal_px" else 1) for k, far in WHERE.items())


def _within(c, box):
    """The cells whose middle is in this part of a photo ([left, top, wide, high])."""
    W, H = c["image"]
    return {CELLS * j + i for j in range(CELLS) for i in range(CELLS) if box[0] <= (i + .5) * W / CELLS <= box[0] + box[2] and box[1] <= (j + .5) * H / CELLS <= box[1] + box[3]}


def keep(h, looked, off=None):
    """What pictures of `beside` showed, each a photo and its part. `off`: true, that part has nothing to draw; false, it has after all."""
    looked = [(c, box) for c, box in looked if off is not None or box[2] <= c["image"][0] * VIEW / CELLS + 1]
    if not looked:
        return
    with h.lock:
        kept = _load(h.path_of_site)
        was = json.dumps(kept)
        for c, box in looked:
            o = kept.get(c["id"], {})
            if not _there(c, o):
                o = {"placed": {k: c[k] for k in ("image", *WHERE)}}
            for k, more in (("seen", box[2] <= c["image"][0] * VIEW / CELLS + 1), ("off", off)):
                if more is not None:
                    o[k] = sorted({*o.get(k, []), *_within(c, box)} if more else {*o.get(k, [])} - (_within(c, box) if k == "off" else set()))
            kept[c["id"]] = o
        if json.dumps(kept) != was:
            os.makedirs(os.path.dirname(path(h.path_of_site)), exist_ok=True)
            sitefile.write(path(h.path_of_site), json.dumps(kept))


def _shows(eye, u, v, ring):
    """Whether something that stands in a zone may be seen at a pixel. shortcut: what hides it is not looked at, nor the slope of the ground."""
    ray, far = eye._sight(u, v), .5
    while far < 60:
        x, y, z = (a + far * b / eye.focal for a, b in zip((eye.x, eye.y, eye.height), ray))
        if LOW < z < HIGH and inside(ring, x, y):
            return True
        far *= 1.12
    return False


def never(h, s, zone):
    """Photo by photo, how much of what shows this zone was never compared closely, and the largest parts of it, ready for `beside`."""
    kept, out, put_off, parts = _load(h.path_of_site), {}, {}, []
    ring = zone or [(0, 0), (s["extent"]["width_m"], 0), (s["extent"]["width_m"], s["extent"]["height_m"]), (0, s["extent"]["height_m"])]
    for c in photos.load(h.path_of_site):
        if not photos.laid(c) or c.get("view") == "above":
            continue
        (W, H), eye, o = c["image"], photos.eye(c), kept.get(c["id"], {})
        o = o if _there(c, o) else {}
        if off := {*o.get("off", [])}:
            put_off[c["name"]] = f"{100 * len(off) / CELLS ** 2:.0f} %"
        shows = {n for n in {*range(CELLS * CELLS)} - off if _shows(eye, (n % CELLS + .5) * W / CELLS, (n // CELLS + .5) * H / CELLS, ring)}
        left = shows - {*o.get("seen", [])}
        if not left:
            continue
        out[c["name"]] = f"{100 * len(left) / len(shows):.0f} %"
        views = [(i, j, {CELLS * (j + b) + i + a for a in range(VIEW) for b in range(VIEW)}) for j in range(CELLS - VIEW + 1) for i in range(CELLS - VIEW + 1)]
        while True:
            i, j, cells = max(views, key=lambda v: len(v[2] & left))
            if (n := len(cells & left)) < LEAST:
                break
            left -= cells
            parts.append((n, {"photo": c["name"], "centre": [round((i + VIEW / 2) * W / CELLS), round((j + VIEW / 2) * H / CELLS)], "wide": round(VIEW * W / CELLS)}))
    parts.sort(key=lambda q: -q[0])
    return {"photos": out, "largest": [p for _, p in parts[:12]], "parts": len(parts), **({"off_subject": put_off} if put_off else {}), "then": "look at each with beside (photo, centre, wide): name what the photo shows and the 3D does not have, then draw it. Nothing to draw there: off_subject" if parts else "nothing large is left"}
