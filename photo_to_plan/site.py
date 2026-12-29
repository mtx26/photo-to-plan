"""The site file: the plan of one site, drawn with the editor, and the only file to change. The walking model is computed from it (walk.py)."""
import functools
import hashlib
import json
import marshal
import os
import shutil
import threading

from . import materials
from .things import THINGS as _MODELS, kept, own_colour, shared, written
from .things import errors as _model

VERSION = 1
# What an element does to someone walking. Its look is only how it is drawn.
DOES = ("enclosed", "line", "closed", "go_around", "covered", "ground", "movable")
LOOKS = ("building", "wood", "mesh", "leaves", "grass", "gravel", "gravel_dark", "paving", "water", "earth",
         "asphalt", "concrete", "setts", "stone", "steps", "logs", "crops", "metal", "glass", "tarp", "invisible")
# What an area of its own is, when its material and its form do not tell it: a program that draws the plan can then draw that thing.
THINGS = tuple(_MODELS)  # named in things.json; a plan can have models of its own, under `things`
MADE = (*LOOKS[:-1], "brick", "slats", "timber", "pane", "panel", "frame", "frosted", "bark")  # what a part of a model can be made of
NEAREST = {"bark": "wood", "brick": "building", "slats": "wood", "timber": "wood", "pane": "glass", "frosted": "glass", "panel": "metal", "frame": "metal"}  # how the plan draws a thing whose model is mostly made of what only a model can be
WALKS = ("closed", "step_over", "free")  # what a correction can say
SETTINGS = {
    "step_m": 0.1,              # size of a cell of the ground grid
    "person_radius_m": 0.2,     # half width of a person: closed things are widened by this much
    "stride_m": 0.8,            # an area to go around that is narrower than this is stepped over
    "step_over_cost": 6,        # a metre over something stepped over counts as this many: the path is preferred
    "seen_cost": 3,             # for a way estimated, a metre in view of a camera counts as this many: unseen, the person was hardly there
    "line_thickness_m": 0.1,    # thickness of a line, or of the outline of an enclosed space, that gives none
    "post_width_m": 0.12,       # side of the posts at the corners of a covered area
    "opening_reach_m": 0.5,     # an opening is set on the closest line, no farther than this
    "passage_depth_m": 0.55,    # how far on each side of an opening its line is opened
    "passage_side_m": 0.67,     # how far on each side of an opening the space it leads to is looked for
    "person_height_m": 1.65,    # how tall people are taken to be, to fit a camera on those it saw
    "camera_move_m": 0.5,       # how far the fit may move a camera from where it was put on the plan (a soft hold)
    "walk_speed_m_s": 1.3,      # ordinary walk
    "max_speed_m_s": 5.0,       # above this, nobody went from one place to another
    "vehicle_reach_m": 1.5,     # the ground this close to a movable area (parked cars) is told as beside it
    "height_closed_m": 1.0,     # how tall a thing one sees past is taken to be, unless it says its own height_m:
    "height_go_around_m": 0.3,  # it hides the feet of who stands behind, not the person
    "camera_reach_m": 0.5,      # a camera is set on the closest wall, no farther than this
    "camera_clearance_m": 0.1,  # and looks from this far in front of that wall
    "photo_click_share": 0.001, # editor, photos laid on the plan: a click is worth this share of the longest side of the photo (2 px of 2000),
    "plan_error_m": 0.1,        # and a point of the plan this much
    "photo_height_m": 1.6,      # a photo is first supposed taken from this high,
    "photo_focal_share": 0.75,  # with a focal length of this share of its longest side: an ordinary phone (27 mm)
    "photo_doubt_m": 0.3,       # a point farther than this from where the others put it,
    "photo_doubt_times": 2.5,   # and than this many times its margin, is named as doubtful
    "crop_share": 0.25,         # how far the middle of the lens may be from that of a cropped image, in shares of its longer side
    "click_wrong_margins": 4,   # once all is placed, a click off by more than this many margins is taken for a mistake: the farther, the less it counts
    "aside_margins": 10,        # a photo whose clicks are off by this many times their margin more than those of the others, is put aside
    "base_moved_times": 3,      # a result that moves what is known on the plan by more than this many times its margin is not kept unless it is confirmed
    "odd_photo_share": 0.5,     # a photo without which all gaps together fall under this share is the one to look at
    "row_shift_gap": 20,        # a row named one place too far that adds less than this to all gaps cannot be told from the right one
    "odd_photo_near": 0.012,    # and a click in it this close, in widths of the photo, to where another mark shows is that one
    "advice_step_m": 2.5,       # the places tried when looking for the next photo to take are this far apart
    "photo_height_margin_m": 0.15,  # photos adjusted together: a hand-held one is this close to `photo_height_m`; from a window, this no longer holds it
    "photo_high_m": 1.5,        # one found higher or lower than that by more than this was taken from a window or a wall: held to this only
    "mark_lost_m": 3,           # a mark that may be off by more than this is given no place
    "outline_shape_m": 0.05,    # an official outline is right in shape to this, whatever its shift as a whole
    "tie_error_m": 0.05,        # a known distance or height, or things in line, are right to this, unless they say their own
    "mark_height_margin_m": 0.05,  # and a known height, or a survey of the ground, to this
    "ground_level_m": 0.05,     # without a survey, the ground is level to this; 0.5 where it slopes: the photos then find its height, a little less surely
    "steps_kept": 300,          # changes of the AIs that can be taken back, the latest: some 2 MB each for a plan of 700 things
    "ai_away_min": 10,          # an AI that has not called for this long has left: its zone is free
    "zone_over_m": 1.6,         # an AI may draw a thing of its zone that goes beyond its edge by this much, as a branch or the end of a fence; 0: none
    "models_most": 600,         # models of objects a plan can have of its own: the page and the 3D stay quick with this many
    "mark_sure_m": 0.15,        # a mark is sure when it is within this of its place among the others, 19 times out of 20,
    "mark_sure_views": 3,       # and when it is held by this many: photos, or its place on the plan
    "click_checked_share": 0.1, # photos adjusted together: a click of which the others check less than this share is said to be checked by nothing
    "above_click_m": 0.15,      # a mark clicked in a view from above is good to this
    "height_sure_m": 0.2,      # the height of a thing is settled when it is good to this
    "leaves_m": 0.4,            # the top, the underside or the side of leaves is read to this at best
    "roof_thick_m": 0.1,        # a roof on posts is drawn this thick while its underside is not read
    "window_inset_m": 0.08,     # how far a window or a door is set back into its wall; 0 puts it on its face
    "water_bed_m": 0.5,         # a pond or a stream that says nothing else is this deep, going down from its edge as much as along
    "roof_over_m": 0.6,         # a roof goes at most this far beyond its walls: a ridge clicked at its end may be that much nearer
    "camera_point_m": 0.3,      # a camera placed from its image keeps as known points the marks on the ground sure to this
    "click_sharper_px": 5,      # a corner or an edge this close to a click is proposed in its place
    "camera_moments": 320,      # recorded images looked at to find the best one of a fixed camera
    "camera_pieces": 3,         # pieces of other images put at most in the best one, where it is burnt or something is in front
    "camera_choices": 4,        # best images told, each showing something else
    "camera_other": 0.25,       # share of the shapes that must differ for an image to show something else
    "camera_still_px": 1,       # two images of a fixed camera shifted by no more than this were taken from the same place
    "camera_join_light": 60,    # levels, of 255: a piece whose light is farther than this from that around it is not put in
    "gap_m": 0.15,              # a strip no wider than this between two grounds side by side, or that both cover, was not meant (under 0.02 they touch),
    "gap_long_m": 0.5,          # when it is at least this long
    "twin_m": 0.3,              # two things whose outlines are nowhere farther apart than this are one thing drawn twice
    "photo_vague_m": 0.2,       # a photo laid fades out where one click is worth this much along the sight
    "photo_step_m": 0.25,       # the net that lays it on the plan has a node this often
}
EMPTY = {"version": VERSION, "extent": {"width_m": 40, "height_m": 30}, "settings": {}, "elements": [], "openings": [], "spaces": [], "cameras": []}

ROOFS = ("flat", "lean", "gable", "hip")
NOTES = ("supposed", "again")  # drawn without being seen well enough, or to be made again
PIECES = {"setts": ([.24, .18], .02, .85), "paving": ([.8, .8], .024, .95)}  # what is laid piece by piece: the usual size of one, of a joint, and how dark that is
COVERS = ("slate", "shingle", "glass", "sheet", "tarp")
_FIELDS = {"elements": (), "openings": ("x", "y", "width_m"), "spaces": ("x", "y"), "cameras": ("x", "y", "range_m")}
_OPTIONAL = {"elements": ("thickness_m",), "openings": ("angle_deg",), "spaces": (), "cameras": ("yaw_deg", "pitch_deg", "focal_px", "height_m", "roll_deg", "distortion")}
# Every key the file can hold: the editor draws what it reads, so nothing unknown gets in.
_TOP = ("version", "extent", "settings", "background", "things", "materials", *_FIELDS)
_EXTRA = {"elements": ("does", "look", "material", "thing", "crown", "shape", "fix", "home", "height_m", "roof", "front_deg", "colour", "pieces", "note", "laps"), "openings": (), "spaces": ("away",), "cameras": ("image", "points", "frigate", "lines", "lens", "along", "centre")}
_SHAPE = {"points": ("points",), "rectangle": ("x", "y", "length_m", "width_m", "angle_deg"), "ellipse": ("x", "y", "length_m", "width_m", "angle_deg")}
_POSITIVE = ("width_m", "length_m", "thickness_m", "range_m", "focal_px", "height_m")


def _num(v):  # not a number, or one so large that working on it overflows, is refused
    return isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < 1e12


def _point(v):
    return isinstance(v, list) and len(v) == 2 and all(map(_num, v))


def _numbers(o, fields, optional=()):
    return [f"{f} is missing, not a number or not above 0" for f in (*fields, *optional)
            if (f in o or f in fields) and not (_num(o.get(f)) and (f not in _POSITIVE or o[f] > 0))]


def _roof(r):
    if not isinstance(r, dict) or set(r) - {"form", "cover", "angle_deg", "over", "panels"} or r.get("form") not in ROOFS or r.get("cover", COVERS[0]) not in COVERS or not _num(r.get("angle_deg", 0)):
        return [f"roof needs a form ({', '.join(ROOFS)}) and can hold cover ({', '.join(COVERS)}), angle_deg, over and panels"]
    P = r.get("panels", [])
    if not isinstance(P, list) or any(not isinstance(p, dict) or set(p) != {"form", *_SHAPE["rectangle"]} or p["form"] != "rectangle" or _numbers(p, _SHAPE["rectangle"]) for p in [*P, *([r["over"]] if "over" in r else [])]):
        return ["the over and the panels of a roof are rectangles"]
    return []


def _shape(s, line=False):
    if not isinstance(s, dict) or s.get("form") not in ("points", "rectangle", "ellipse"):
        return ["shape needs a form: points, rectangle or ellipse"]
    if set(s) - {"form", *_SHAPE[s["form"]]}:
        return ["shape holds something unknown"]
    if s["form"] == "points":
        P = s.get("points")
        return [] if isinstance(P, list) and len(P) >= (2 if line else 3) and all(map(_point, P)) else ["not enough points, or a point that is not [x, y]"]
    return ["a line is made of points"] if line else _numbers(s, ("x", "y", "length_m", "width_m", "angle_deg"))


def _element(e, own=(), stuffs=()):
    out = [f"{k} must be one of {', '.join(known)}" for k, known in (("does", DOES), ("look", LOOKS)) if e.get(k) not in known]
    out += _shape(e.get("shape"), e.get("does") == "line")
    if "material" in e and (not isinstance(e["material"], str) or e["material"] not in stuffs):
        out.append(f"material is one of those made for this plan: {', '.join(stuffs) or 'there is none yet'}")
    if "colour" in e and not own_colour(e["colour"]):
        out.append("colour is the colour of its material, as #2f3b2c")
    if not isinstance(e.get("laps", []), list) or not all(isinstance(i, str) for i in e.get("laps", [])):
        out.append("laps are the identifiers of the grounds it overlaps on purpose")
    if "pieces" in e and (e.get("look") not in PIECES or not isinstance(p := e["pieces"], dict) or set(p) - {"size_m", "joint_m", "joint"}
                          or not isinstance(size := p.get("size_m", PIECES[e["look"]][0]), list) or len(size) != 2 or not all(_num(v) and .02 <= v <= 5 for v in size)
                          or not _num(p.get("joint_m", 0)) or not 0 <= p.get("joint_m", 0) <= min(size) / 2 or not own_colour(p.get("joint", "#000000"))):
        out.append(f"pieces are those of {' or '.join(PIECES)}: size_m [along a row, across it], 0.02 to 5 each, joint_m half of that at most, joint a colour, as #2a2a28")
    if "home" in e and (e["home"] is not True or e.get("does") != "enclosed"):
        out.append("home can only be true, on an enclosed space")
    if "height_m" in e and not (_num(e["height_m"]) and 0 <= e["height_m"] <= 50):
        out.append("height_m is how tall the thing is, in metres, 0 for flat")
    if "roof" in e:
        out += _roof(e["roof"]) if e.get("does") == "enclosed" else ["roof goes on an enclosed space"]
    if "thing" in e and (not isinstance(e["thing"], str) or e["thing"] not in (*THINGS, *own) or e.get("does") not in ("closed", "go_around")):
        out.append(f"thing can only be one of {', '.join((*THINGS, *own))}, on an area nobody crosses or to go around")
    if not _num(e.get("front_deg", 0)):
        out.append("front_deg is the angle its front looks to, 0 along x, 90 down the plan")
    if "note" in e and not (isinstance(n := e["note"], dict) and set(n) == {"is", "why"} and n["is"] in NOTES and isinstance(n["why"], str) and 0 < len(n["why"]) <= 200):
        out.append(f"note says what it is ({' or '.join(NOTES)}) and why, in 200 letters at most")
    if "crown" in e:
        out += [f"crown: {m}" for m in _shape(e["crown"])]
        if e.get("look") != "leaves" or e.get("does") not in ("closed", "go_around"):
            out.append("crown goes on leaves nobody crosses or to go around")
    fix = e.get("fix", {})
    if not isinstance(fix, dict) or set(fix) - {"walk", "see_through"} or fix.get("walk", "free") not in WALKS or not isinstance(fix.get("see_through", True), bool):
        out.append(f"fix can hold walk ({', '.join(WALKS)}) and see_through (true or false)")
    return out


def _camera(c):
    out = []
    if not (isinstance(c.get("frigate", "x"), str) and c.get("frigate", "x")):
        out.append("frigate must be the name of this camera in Frigate, or left out when it is the id")
    if not (_point(c.get("image")) and min(c["image"]) > 0):
        out.append("image must be [width, height] in pixels")
    P = c.get("points", [])
    if not isinstance(P, list) or not all(isinstance(p, dict) and _point(p.get("image")) and _point(p.get("ground")) for p in P):
        out.append("a clicked point needs image [u, v] and ground [x, y]")
    A = c.get("along", [])
    if not isinstance(A, list) or not all(isinstance(p, dict) and _point(p.get("image")) and isinstance(p.get("line"), list) and len(p["line"]) >= 2 and all(map(_point, p["line"])) for p in A):
        out.append("a point along a line needs image [u, v] and line: two points [x, y] of the plan or more")
    if c.get("lens", "cylinder") not in ("cylinder", "fisheye"):
        out.append("lens is cylinder or fisheye, for a camera that draws its image that way, or left out")
    if "centre" in c and not _point(c["centre"]):
        out.append("centre is the pixel [u, v] behind the middle of the lens, for an image cropped to one side, or left out")
    L = c.get("lines", [])
    if not isinstance(L, list) or not all(isinstance(l, list) and len(l) >= 3 and all(map(_point, l)) for l in L):
        out.append("a line is three points [u, v] or more, clicked along something straight")
    return out


def _wrong(part, o, own=(), stuffs=()):
    unknown = set(o) - {"id", "name", *_FIELDS[part], *_OPTIONAL[part], *_EXTRA[part]}
    return ([f"unknown {', '.join(sorted(map(str, unknown)))}"] if unknown else []) + _numbers(o, _FIELDS[part], _OPTIONAL[part]) + (_element(o, own, stuffs) if part == "elements" else _camera(o) if part == "cameras" else [])


@functools.lru_cache(1 << 13)
def _sound(data, own, stuffs):
    """Whether nothing is wrong with a thing drawn, told by its bytes, and the model and the material it names if the plan has them: hundreds are
    looked at again at each call, and one or two have changed."""
    return not _wrong("elements", marshal.loads(data), own, stuffs)


def errors(site):
    """What stops the engine from reading this site, in words a person can act on. Empty when it is readable.

    The editor writes these values into its page: anything that is not what it should be stops here.
    """
    if not isinstance(site, dict):
        return ["the site is not an object"]
    out = [f"{k}: unknown" for k in site if k not in _TOP]
    if site.get("version") != VERSION:
        out.append(f"version must be {VERSION}")
    e = site.get("extent")
    if not (isinstance(e, dict) and all(_num(e.get(k)) and 1 <= e[k] <= 500 for k in ("width_m", "height_m"))):
        out.append("extent needs width_m and height_m, between 1 and 500 metres")
    g = site.get("background")
    if g is not None and not (isinstance(g, dict) and not set(g) - {"x", "y", "width_m", "height_m", "name"} and not _numbers(g, ("x", "y", "width_m", "height_m")) and isinstance(g.get("name", ""), str)):
        out.append("background needs numbers for x, y, width_m and height_m")
    settings = site.get("settings", {})
    if not isinstance(settings, dict):
        out.append("settings must be an object")
    else:
        # One this program does not know may be of another that reads the same file: `unknown` tells it.
        out += [f"setting {k}: not a positive number" for k, v in settings.items() if not _num(v) or v <= 0]
    stuffs = site.get("materials", {})
    if not isinstance(stuffs, dict) or not all(k.isidentifier() and k not in MADE and k not in LOOKS for k in stuffs):
        out.append("materials holds those of this place: {name: material}, a name of letters, digits and _ that is not one of the tool")
        stuffs = {}
    out += [f"material {k}: {m}" for k, v in stuffs.items() for m in materials.errors(v, MADE[:len(LOOKS) - 1])]
    own = site.get("things", {})
    if not isinstance(own, dict) or not all(k.isidentifier() for k in own):
        out.append("things holds the models of this place: {name: model}, a name of letters, digits and _. One of the same name as a model of the tool holds before it")
        own = {}
    out += [f"model {k}: {m}" for k, v in own.items() for m in _model(v, (*MADE, *materials.used(site, v))) and _model(v, (*MADE, *stuffs))]  # those it names first: a model is then looked at once, whatever other materials are made
    seen = set()
    for part in _FIELDS:
        if not isinstance(site.get(part), list):
            out.append(f"{part} must be a list")
            continue
        for n, o in enumerate(site[part]):
            w = f"{part} {o.get('id', n + 1) if isinstance(o, dict) else n + 1}"
            if not isinstance(o, dict) or not isinstance(o.get("id"), str) or not o["id"] or not isinstance(o.get("name"), str):
                out.append(f"{w}: needs an id and a name")
                continue
            if o["id"] in seen:
                out.append(f"{w}: this id is used twice")
            seen.add(o["id"])
            if part == "elements" and _sound(marshal.dumps(o, 2), *(tuple(k for k in (o.get(p),) if isinstance(k, str) and k in has) for p, has in (("thing", own), ("material", stuffs)))):
                continue
            if part == "spaces" and o.get("away", True) is not True:
                out.append(f"{part} {o.get('id')}: away can only be true, for a space beyond the grounds: who goes there is no longer followed")
            out += [f"{w}: {m}" for m in _wrong(part, o, own, stuffs)]
    return out


def unknown(site):
    """The settings this program does not use: of another program, or a name typed wrong."""
    return sorted(set(site.get("settings", {})) - set(SETTINGS))


OWN = frozenset(list(SETTINGS)[list(SETTINGS).index("photo_click_share"):])  # what follows it only serves to make the plan


SHARED = ("table", "chair", "armchair", "bench", "swing_seat", "barbecue", "hot_tub", "chest", "compost", "cabinet", "mailbox", "shed", "tunnel", "statue", "conifer", "fruit_tree")  # the things every program that reads a plan knows


def export(site):
    """The site for a program that reads the plan: the same format, without the settings that only serve to make it nor what tells only how a
    thing looks here: it is then drawn by its material."""
    if e := errors(site):
        raise ValueError("; ".join(e))
    stuffs = {k: materials.afar(materials.token(k, m)) for k, m in site.get("materials", {}).items()}
    plain = lambda e: {**({"colour": stuffs[e["material"]]} if "material" in e else {}), **{k: v for k, v in e.items() if k not in ("front_deg", "note", "laps", "material") and (k != "thing" or v in SHARED)}}
    site = {k: [plain(e) for e in v] if k == "elements" else v for k, v in site.items() if k not in ("things", "materials")}
    return {**site, "settings": {k: v for k, v in site.get("settings", {}).items() if k not in OWN}}


def fitted(camera):
    """A camera can place people once its direction, tilt, focal length, height and roll are known."""
    return all(_num(camera.get(k)) for k in ("yaw_deg", "pitch_deg", "focal_px", "height_m", "roll_deg"))


def text(site):
    """The file as it is written: one element per line, easy to read and to compare."""
    one = lambda v: json.dumps(v, ensure_ascii=False)
    models = lambda v: "{" + ", ".join(f"{one(n)}: {written(m)}" for n, m in v.items()) + "}"  # nearly all the weight of the file: only those that changed are written out again
    return "{\n" + ",\n".join(f' "{k}": ' + (models(v) if k == "things" else "[\n  " + ",\n  ".join(map(one, v)) + "\n ]" if isinstance(v, list) and v else one(v)) for k, v in site.items()) + "\n}\n"


ASIDE = {"site.photos/materials.json": {"materials": {}, "elements": [], "things": {}}, "site.photos/later.json": []}  # the files that complete those any version reads, and what each says when it is not there


def stuffs(path):
    """Where the materials of a plan are, apart from it."""
    return os.path.splitext(str(path))[0] + ".photos/materials.json"


_things = {}  # by what its line of the file is, the models of a plan


def parsed(text):
    """What `text` wrote, or any site file. Its models are nearly all its weight and seldom change: they are read once for each line that
    holds them, and are the very same for all who read the plan. Never to be changed in place."""
    start = text.find('\n "things": {') + 12
    line = text[start:text.find("\n", start)].rstrip(",") if start > 11 else ""
    key = hashlib.sha1(line.encode("utf-8", "surrogatepass")).digest()
    if (models := _things.get(key)) is None:
        try:
            models = json.loads(line)
        except ValueError:  # written by hand, on several lines, or there is none
            return json.loads(text)
        last = next(reversed(list(_things.values())), {})
        _things[key] = models = shared({n: last[n] if last.get(n) == m else m for n, m in models.items()})
        for k in list(_things)[:-16]:
            _things.pop(k, None)
    site = json.loads(f'{text[:start]}"apart"{text[start + len(line):]}')
    if not isinstance(site, dict) or site.get("things") != "apart":  # of something else in the file
        return json.loads(text)
    return {**site, "things": {**models}}


def raw(path):
    """A plan as it is on the disk, with its materials, not checked."""
    with open(path, encoding="utf-8") as f:
        site = parsed(f.read())
    return whole(site, json.loads(_read(stuffs(path)) or "{}"))


def whole(site, apart):
    return materials.whole(site, apart, MADE[:len(LOOKS) - 1])


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""


def aside(path, what):
    """Written beside the file it completes, where an older version does not look; nothing to say and no file yet: none is made."""
    if what not in ASIDE.values() or os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        write(path, json.dumps(what, ensure_ascii=False))


def load(path):
    site = kept(raw(path))
    if e := errors(site):
        raise ValueError(f"{path}: " + "; ".join(e))
    return site


GONE = object()


def moved(now, old, new, lost, name="", stands=0):
    """`now` with what changed from `old` to `new` changed in it too, thing by thing: what someone else changed since stays as they
    left it, and is named in `lost`. `stands`: which of the three is kept where both changed
    the same; with 1, `now` but for those: what the two are told apart from later on."""
    if old == new or now == new:
        return now
    if now == old:
        return old if stands == 1 else new
    if all(isinstance(v, dict) for v in (now, old, new)):
        out, name = dict(now), now.get("name") or old.get("name") or now.get("id") or name
        for k in [*old, *(k for k in new if k not in old)]:
            v = moved(now.get(k, GONE), old.get(k, GONE), new.get(k, GONE), lost, isinstance(name, str) and name or k, stands)
            out.pop(k, None) if v is GONE else out.update({k: v})
        return out
    if all(isinstance(v, list) and all(isinstance(o, dict) for o in v) for v in (now, old, new)):
        by = [{_which(o): o for o in L} for L in (now, old, new)]
        if all(len(d) == len(L) for d, L in zip(by, (now, old, new))):
            return list(moved(*by, lost, name, stands).values())
    if (said := next((o[k] for k in ("name", "id") for o in (now, old, new) if isinstance(o, dict) and k in o), name)) not in lost:
        lost.append(said)
    return (now, old, new)[stands]


def _which(o):
    """What tells one thing of a list from the others: a thing drawn, a photo, a mark, a height, a click, a size."""
    return str([o[k] if k in o else None for k in ("id", "part", "plan")] if "id" in o else [o.get(k) for k in (("mark", "at") if "mark" in o else ("kind", "marks", "photo"))])


WATCH = {}  # by thread, while a tool of an AI works: the files it wrote, and those written meanwhile by someone else


def write(path, said):
    """A file written whole or not at all: a stop or a full disk halfway leaves the one that was there."""
    path = os.path.realpath(path)  # through a link, the file it points to
    with open(path + ".new", "wb") as f:
        f.write(said if isinstance(said, bytes) else said.encode())
    if os.path.exists(path):
        shutil.copymode(path, path + ".new")
    os.replace(path + ".new", path)
    for who, (mine, others) in list(WATCH.items()):
        (mine if who == threading.get_ident() else others).add(path)


def save(path, site):
    if e := errors(site):
        raise ValueError("; ".join(e))
    site, apart = materials.apart(site)
    aside(stuffs(path), apart)
    write(path, text(site))
