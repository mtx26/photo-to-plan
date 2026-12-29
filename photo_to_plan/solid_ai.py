"""The two tools of an AI for the heights: `heights` shows what is left to read, each thing in the photos that tell it best, and
`raise` takes the clicks and draws the result over the photos, to be judged at once. The geometry is in `solid`."""
import copy
import functools
import hashlib
import io
import itertools
import json
import math
import os
import pickle
import re
import statistics
import time
from pathlib import Path
from types import SimpleNamespace

from . import beside, compared, materials, model, photos, shapes, share, solid, things
from . import site as sitefile
from .ai import BLUE, GREEN, ORANGE, PILLOW, PINK, VERY_MIXED, WIDE, Image, _corners, _cross, _drawn, _each, _find, _grounds, _hex, _in_photo, _list, _mean, _nearest, _open, _part, _past, _picture, _site, _some, _swatch, _tool, _version, _with, _write, _zoned, four, number, of_zone, text, texts, two, yes
from .walk import HIDES, inside, near, outline

if Image:
    from PIL import ImageChops, ImageDraw, ImageFilter

FAINT = (190, 120, 160)  # what is behind
SHOWN = 6  # things shown at once
# How tall a thing of each kind may be, only to choose and frame the photo its height is looked for in. Never kept as a height.
LOOKED = {"covered": 3, "closed": 2.2, "line": 1.6, "go_around": 1.1, "movable": 1.6}
SLENDER = 5  # a trunk, with its leaves, or a tall post
ORDER = ("enclosed", "covered", "line", "closed", "go_around", "movable")

TOOLS = {
    "models": _tool("The objects drawn as what they are, those the AIs have made for this plan and a few the program draws by itself (table, shed, conifer...): what each is, its usual size, which side is its front, and the things drawn with it (`used_by`). Look before drawing an object, then give its name to draw as `thing`; when none fits, a plain shape is right. With `names`, twelve at most: these alone, pictured from four sides, with their parts. None fits: make_model makes one.", (), names=_with(texts, "Names of the catalogue")),
    "make_model": _tool("Makes a 3D model of one precise object, as the photos show it, or changes one: it joins the catalogue of this plan, for draw to use as `thing`, and what is already drawn with it changes too. Answers with the object from four sides, beside its photo when you say where it is seen: compare, and call again with `change`, `add` or `drop` until it looks like it. A few well placed shapes are enough. In metres: x to its right, y to its front, z up, the foot at 0. Parts are numbered from 1. It is stretched to the outline and the height the plan tells: only its proportions count.", ["name"],
                        name=_with(text, "One word, letters, digits and _: stone_frog. A name the catalogue has changes it, for this plan only"), like=_with(text, "Starts from a copy of this model"), about=_with(text, "What it is and what is its front, for who chooses in the catalogue"), en=_with(text, "Its name in English"), fr=_with(text, "Its name in French"),
                        look=_with(text, f"What it is mostly made of: {', '.join(sitefile.MADE)}"),
                        parts=_with({"type": "array", "items": {"type": "object"}, "maxItems": 64}, "All its parts, in place of those it had. Each holds one of: " + "; ".join(f"{k}: {v}" for k, v in things.SHAPES.items()) + ". And can hold: at [x, y, z], the middle of its foot; turn [around x, around y, around z] in degrees; look, a material (those of make_material too), a colour as #c04040, or both, leaves #2f3b2c: its texture in that colour; sides, of what is round; repeat {n, step [x, y, z], turn, about [x, y], size}, or {places: [[x, y, z, turn, size], ...]}, each copy where you say, turned and sized its own way (stones along a curve); mirror x, y or xy, the same on the other side; above false, left out of the plan seen from above; smooth true, for what is worn or supple (a pot, a boulder, a tarp, ivy): the light passes softly from a face to the next and no line is drawn between them, except at an edge as sharp as that of a box"),
                        change=_list("Some of its parts only: what is given replaces what the part held, null takes it off", ["part", "to"], part={"type": "integer", "minimum": 1}, to={"type": "object"}), add={"type": "array", "items": {"type": "object"}, "description": "Parts to add at the end"}, drop={"type": "array", "items": {"type": "integer", "minimum": 1}, "description": "Numbers of the parts to take off, as they were before this call"},
                        photo=_with(text, "The photo that shows the object, to have it beside"), centre=_with(two, "Its middle there, in pixels of the full photo"), wide=_with(number, "Pixels of the photo shown across"), remove=_with(yes, "Takes it out of the catalogue of this plan"),
                        more={"type": "array", "items": {"type": "object"}, "maxItems": 5, "description": "Other models in this same call, each told as this one: [{name, parts, photo...}, ...]. What is wrong in one is refused alone"}),
    "make_material": _tool("Makes a material for this plan, as a photo shows it, when none the tool has looks like it: a gravel, dead leaves, a hedge, calm water, stones, tiles. You choose everything: a colour, then up to four layers of plain shapes laid over it, their size, how close they are, their colours, how much at random. Then draw takes its name as `material`, and make_model as the `look` of a part; what is already drawn with it changes too. Answers with the material seen from close and from farther, beside its photo when you say where it is seen: compare, and call again until it looks like it. Look closely first: measure one stone or one leaf in the photo, and read its colours with colour_of.", ["name"],
                           name=_with(text, "One word, letters, digits and _: white_gravel. One this plan has is changed: only what is given again replaces what it had"), like=_with(text, "Starts from a copy of this material of the plan"), about=_with(text, "What it is and where it is seen, for the other AIs"),
                           near=_with({"type": "string", "enum": list(sitefile.LOOKS[:-1])}, "What it is most like: how the flat plan draws it, in its colour from afar, and what a thing drawn with it is taken for (one near water is seen through, one near leaves makes a tree or a hedge)"),
                           colour=_with(text, "What is under all its layers, seen between the shapes, as #4a4238: often darker than the whole"),
                           layers=_with({"type": "array", "minItems": 1, "maxItems": materials.LAYERS, "items": {"type": "object", "required": ["shape", "size_m", "colours"], "properties": {
                               "shape": {"type": "string", "enum": list(materials.SHAPES), "description": "; ".join(f"{k}: {v}" for k, v in materials.SHAPES.items())}, "size_m": _with(two, "[length, width] of one, in metres"),
                               "every_m": _with(two, "How far apart, from the middle of one to the next: [along a row, from one row to the next]. Closer than their size, they cover one another"),
                               "colours": _with({**texts, "minItems": 1, "maxItems": 3}, "One to three, mixed at random; the same one twice makes it more frequent. A cloud has one only: a second cloud gives a second colour"),
                               "turn_deg": _with(number, "Which way the rows go: 0 along x, or along the wall; on a ground, its front_deg turns them too"), "any_way": _with(yes, "Each one turned its own way (leaves, stones); without it, all along the rows"),
                               "shift": _with(number, "How far each row starts after the one before, in steps: 0.5 as bricks"), "jitter": _with(number, "0 in even rows, 1 anywhere at random"), "share": _with(number, "Which part of the places hold one, 1 for all"),
                               "strength": _with(number, "How much it hides what is under it: 1 all of it, 0.1 just a hint"), "vary": _with(number, "How much lighter or darker one may be than another, 0 to 1; 0.2 is natural"),
                               "rim": _with(number, "How much darker each is towards its edge, 0 to 1: it looks round"), "bend_m": _with(number, "Of a line: how far it waves to each side")}}}, "All its layers, the lowest first, in place of those it had"),
                           across_m=_with(number, "How much of it the first picture shows; without it, some ten shapes"), photo=_with(text, "The photo that shows it, to have it beside"), centre=_with(two, "The middle of the place there, in pixels of the full photo"), wide=_with(number, "Pixels of the photo shown across"), remove=_with(yes, "Takes it off this plan")),
    "heights": _tool("For the plan in 3D, once it is drawn: which things have a height, which are doubtful and why, which have none, and pictures of the most useful ones to do now: each thing in the two placed photos that tell its height best, already framed, in one picture with a `view` number. Orange: its outline on the ground, and a gauge in metres. Then click with raise in these pictures. With `things`, shows those, with the 3D found drawn over the photos (pink).", (),
                     things=_with(texts, "Names of things drawn; without it, the most useful to do"), photos=_with(texts, "With things: the photos to look in, instead of the best two")),
    "raise": _tool("Says how tall things are, by clicks in placed photos; all things in one call. Click two photos when two are shown: one checks the other. A ground (terrace, slab, path) higher than what is beside it takes a level of its own the same way, by `height_m`, `heights_at` or clicks on its top (what top): its top is then even, its edge upright (`look`: what the edge is made of), and what is drawn whole on it goes up with it; the ground beside it does not move. The answer gives each height above the ground (the middle of the ground at its corners) with its margin, and draws the 3D over the photos: look whether the pink lines lie on the thing, and give the wrong ones again (what you give replaces what was told of the same: `under_m` alone leaves its top as it is). Never guess: a height that cannot be seen stays unknown.", ["things"],
                   things=_list("", ["thing"], thing=text, part=_with(text, "Only for something carried by the thing drawn: crown, the leaves of a tree drawn by its trunk (form round; look wood when it is bare); or a word of yours for something else, such as the hoops from a post to the next, with its points"),
                                wide_m=_with(number, "With part: how wide it is, round the middle of the thing, when measured rather than clicked by its sides"), points=_with({"type": "array", "items": two, "minItems": 3, "maxItems": 60}, "With part: its outline on the plan, [x, y] in metres in turn, when it is not that of the thing"),
                                form={"type": "string", "enum": list(solid.FORMS), "description": "Of its top. flat (default): wall, fence, hedge, box, flat roof. lean: one slope. gable: two slopes, a triangle of wall at each end. hip: four slopes. round: a crown. A house that is not a rectangle is split into wings by itself"},
                                clicks=_list("", ["what", "image"], what={"type": "string", "enum": list(solid.WHAT), "description": "top: the top edge of something flat, on the side turned to the photo; under a roof that sticks out, where the wall meets it, best at a corner. low: where the wall meets a sloping roof on its low side (the eaves), at a corner or along it. high: the ridge, anywhere along the line where the roof meets the sky; for lean, the high edge, and low is the opposite edge: look at the slope from the side to know which is which. Beware of the shadow of a roof on the wall under it: it draws a false edge. under: the underside of what is carried (roof on posts, leaves), on its low side when it slopes; give it for anything open below, whatever the plan calls it (the place of cars under a roof), or it is drawn full down to the ground. sides: of a crown, its left and right edges. window, door, gate (of a garage), skylight (a window in a roof): two opposite corners of it, [[x, y], [x, y]], in the one photo that shows it squarest; they are added to the thing whose wall or roof they are on, and those given replace all those it had. foot: where it meets the ground, when the orange outline is not there (a wall that holds the ground: its lower side)"},
                                             view=_with({"type": "integer"}, "Number of the picture clicked in: image is then in pixels of that picture"), photo=_with(text, "Without view: image is in pixels of the full photo"), image={"type": "array", "items": {}, "description": "[x, y]; for sides and openings, [[x, y], [x, y]]"},
                                             at=_with(two, "[x, y] on the plan of the point clicked, only when it is not on the side turned to the photo"), px=_with(number, "How many pixels of the photo it may be off, when not sharp"), panes=_with({"type": "array", "items": {"type": "integer", "minimum": 1, "maximum": 12}, "minItems": 2, "maxItems": 2}, "Of a window, a door or a roof window with bars across its glass: how many panes they make, [across, up], as [3, 2]"), inset_m=_with(number, "Of a window, a door or a gate: how far it is set back into its wall, 0 to 1, as the side of the wall seen beside it tells; without it, `window_inset_m` of the plan"), colour=_with(text, "Of a window, a door, a gate or a roof window: the colour of its panel or glass, as #6f7f8c"), frame_colour=_with(text, "The colour of its frame alone; without it, `frames_colour` of the building")),
                                heights_at=_with({"type": "array", "items": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3}, "minItems": 3, "maxItems": 20}, "Of a ground, in place of height_m, when it is not as high everywhere: [x, y, height in metres above the ground beside it, there] at three places of its edge or more, 0 where it is level with the ground. Its top goes through each, evenly from one to the next: tell every corner where the step begins, ends or changes; between two at 0 it stays level with the ground"),
                                carries=_with(texts, "Of a ground with a level: names of the things that stand on it though they go a little beyond its edge (a planter at the edge of a terrace), as seen in the photos. They then go up with it, as what is drawn whole on it does. Replaces those told before; [] for none"),
                                edge_colour=_with(text, "Of a ground with a level: the colour of its upright edge alone, as #4a4a48, as seen in a photo; `look` tells its material. none: that of its material, or of the ground"),
                                height_m=_with(number, "Its height above the ground, when measured or told on site"), under_m=_with(number, "The same for its underside"), sure_m=_with(number, "How far off these two may be (0.05)"),
                                ridge={"type": "string", "enum": ["long", "short"], "description": "Along which side of the building the ridge goes, when the answer asks"},
                                posts=_with(yes, "Only for something covered: a post is seen at each of its corners. Without it none is drawn: the roof of a shed that goes beyond its walls has none"), glass=_with(yes, "Its walls are of glass: what is behind is seen (veranda, greenhouse)"), bars=_with({"type": "array", "items": two, "maxItems": 60}, "Of a building with walls of glass only (for a window, `panes` of its clicks): where the upright bars of its walls stand, [x, y] on the plan. A wall that is told none has them spread, a metre apart; [] spreads them all again. None crosses an opening"), round_top=_with(yes, "Its top is round over its length: tunnel, hoop house"), open=_with(yes, "Only its frame is there: the beams of a pergola without a roof, the hoops of an arch (with round_top)"), braces=_with(yes, "Slanting braces go from the posts under this roof up to it"), look={"type": "string", "enum": [*sitefile.LOOKS, *solid.SEEN], "description": "What it is made of as seen from the side, when it is not what the plan says"}, bricks=_with({**texts, "maxItems": 3}, "Of a wall of bricks: the two or three colours they have, as #a0563c, seen in the photos where the light is even. They are mixed along the wall, in the page and in beside"), joint=_with(text, "The colour of what joins its bricks, as #cbbfae"), cover={"type": "string", "enum": list(sitefile.COVERS), "description": "Of its roof, when the plan does not say it"}, cover_material=_with(text, "The same: the material of this plan (make_material) its roof is made of, as `material` of draw is that of its walls; its rows lie along the roof. With cover_colour, in that colour. none: what covers it again"), cover_colour=_with(text, "Of a building or something covered: the colour of its roof alone, as #5a5048; `colour` of draw is that of its walls. none: that of what covers it"), panels_colour=_with(text, "The same for the solar panels on its roof; most are nearly black"), panels_joint=_with(text, "The colour of the lines of those panels (light)"), panels_joint_m=_with(number, "How wide these lines are, in metres (0.024)"), frames_colour=_with(text, "The same for the frames of its windows, doors and roof windows, and the bars of its walls of glass"), back_deg=_with(number, "Of a chair: which way its back is on the plan, 0 to the right, 90 down"), stack=_with({"type": "integer"}, "How many chairs are stacked there"), deep_m=_with(number, "With flat, of a stream or a pond: how far its water lies below the ground around it, when measured. What is drawn whole on it then floats on it, and counts its heights from there; what stands across its edge is on the bank"), bed_m=_with(number, "With flat, of a stream or a pond: how deep its water is, when known (the setting `water_bed_m`, 0.5, when not told). Its bed goes down from the edge and is seen through the water"), bed_look={"type": "string", "enum": list(solid.BEDS), "description": "With flat, of a stream or a pond: what its banks and its bed are made of (earth, when not told)"}, bed_colour=_with(text, "The same: their colour, as #2f2a22; look at the bank in a photo"), plan=_with(text, "Only for that other plan of the place (another season), when it differs there"), flat=_with(yes, "It lies flat on the ground (a pond, a pool level with the ground, a path); a slab lies as the ground does again"), add=_with(yes, "Adds these clicks to those it has, instead of replacing them"), only=_with(yes, "What is given here is all there is: its openings, its materials and what else it had are forgotten when not given again"), remove=_with(yes, "Forgets what raise was told of it. A height the plan itself gives stays, and the answer says which one holds (`told_by`)"))),
}


@share.once(beside.PLANS)  # seconds on a large plan, and asked for by each call
def _hiding(workers, text):
    return share.run(workers, _grounds, text)


def _tall(t):
    if t["high_m"] is not None or t["low_m"] is not None:
        return max(.3, max(v for v in (t["high_m"], t["low_m"]) if v is not None) - t["ground_m"])
    if t["does"] == "enclosed":  # a shed or a house: by its width, with its roof
        return min(8, 2 + .7 * 2 * solid.core(t["points"])[1])
    return SLENDER if solid.slender(t) else LOOKED[t["does"]]


def _hides(s, S):
    """The plan as `_hiding` takes it: each thing as tall as it is known to be."""
    up = {}
    for t in S.things:
        up[t["id"]] = max(up.get(t["id"], 0), t["ground_m"] + _tall(t) * (1 if t["does"] == "enclosed" else .5) if t["high_m"] is None else t["high_m"])
    # a thing hides no more than it is tall, or than its kind mostly is when nobody knows, and a wire mesh hides nothing
    return json.dumps({**{k: v for k, v in s.items() if k not in ("things", "materials")}, "elements": [{**{k: v for k, v in e.items() if k != "material"}, **({"height_m": min(50, round(up[e["id"]], 2))} if e["id"] in up else {}), **({"fix": {**e.get("fix", {}), "see_through": True}} if e["look"] == "mesh" else {})} for e in s["elements"]]})


def heights(h):
    """What `Ground` takes for what the cameras see: {id: (underside, top)} above the ground under each thing that hides the view and whose height is known.
    Of the plan as it is kept, and worked out again only when what tells them changes: the check of the plan waits for it."""
    if not (path := h.path_of_site) or not any(map(sitefile.fitted, (s := _site(h))["cameras"])):  # a recording has no plan of its own
        return {}
    try:
        told = {o["id"] for o in solid.load(path)}
        drawn = [{k: e[k] for k in ("id", "name", "does", "look", "shape", "height_m", "thickness_m") if k in e} for e in s["elements"] if e["does"] in HIDES or e["id"] in told]
        return _all_spans(path, json.dumps({"settings": s["settings"], "elements": drawn}), h.workers, tuple(_version(os.path.join(photos.folder(path), f"{k}.json")) for k in ("solids", "later", "photos", "marks", "heights")))
    except (OSError, ValueError):  # the 3D says what is wrong with them
        return {}


@share.once(4)
def _all_spans(path, site, workers, _versions):
    return share.run(workers, _spans, path, site)


def _spans(path, site):
    of = {}
    for t in solid.scene(path, json.loads(site)).things:
        if t["does"] != "covered":  # what hides there is its posts, not its roof
            of.setdefault(t["id"], []).append(t)
    # a trunk and its crown are one: from the ground to the top of both
    return {i: (max(0, round(min(0 if t["under_m"] is None else t["under_m"] - t["ground_m"] for t in L), 2)), round(max(max(t["low_m"], t["high_m"]) - t["ground_m"] for t in L), 2)) for i, L in of.items() if all(t["state"] != "missing" for t in L)}


class _Best:
    """For each thing, the placed photos in which its height is read best."""

    def __init__(self, s, S, workers=1):
        self.S, self.g = S, _hiding(workers, _hides(s, S))
        self.trees = list({t["id"]: t for t in S.things if solid.slender(t) and t["look"] in ("wood", "logs") or t["form"] == "round"}.values())

    def leafy(self, k, x, y, z):
        """Whether the crown of a tree is in the way: read, or else guessed over each wooden trunk. Leaves let some of it through."""
        eye = self.S.eyes[k]
        for t in self.trees:
            P, crown, g = t["points"], t["form"] == "round" and t["high_m"] is not None, t["ground_m"]
            low, high = (t["under_m"] or g + 2, t["high_m"]) if crown else (g + 1.8, g + SLENDER)
            m = [sum(p[i] for p in P) / len(P) for i in (0, 1)]
            if math.dist(m, (x, y)) < .5:
                continue
            size = [math.dist(P[0], m) if crown else 1.4] * 2 + [max(.3, (high - low) / 2)]
            a, d = ([(v - c) / r for v, c, r in zip(p, (*m, (low + high) / 2), size)] for p in ((eye.x, eye.y, eye.height), (x, y, z)))
            d = [v - w for v, w in zip(d, a)]
            n = max(0, min(1, -sum(v * w for v, w in zip(a, d)) / (sum(v * v for v in d) or 1)))
            if sum((v + n * w) ** 2 for v, w in zip(a, d)) < 1:
                return True
        return False

    def places(self, t):
        if "steps" in t:
            return t["steps"]
        P = t["points"]
        ring = P if t["does"] == "line" else [*P, P[0]]
        return [q for a, b in zip(ring, ring[1:]) for q in (a, solid._mid(a, b))] + [P[-1]]

    def seen(self, t, k):
        """How well a photo tells the height of a thing: the margin to expect, worse where the photo stops below its top or shows a small
        part of it, and the best place of it to look at."""
        S, c, eye, tall = self.S, self.S.photos[k], self.S.eyes[k], _tall(t)
        shows = lambda q: q and 0 < q[0] < c["image"][0] and 0 < q[1] < c["image"][1]
        out, places = [], self.places(t)
        for x, y in places:
            g, far = S.ground(x, y), math.dist((x, y), (eye.x, eye.y))
            up = max((z for z in (tall * j / 6 for j in range(1, 7)) if shows(eye.project(x, y, g + z))), default=0) if far > .5 else 0
            if up < tall / 3 or self.g.hides(c, x, y, g + up * .9):
                continue
            rise = (g + tall - eye.height) / far
            worth = math.hypot(3 * far * (1 + rise * rise) / eye.focal, rise * .1, S.loose[k]) + (0 if shows(eye.project(x, y, g)) else .05)
            # a top out of the photo cannot be clicked there: no other side is worth that (`photos` takes one up to four times worse)
            out.append((worth * (4 * (tall / up) ** 2 if up < .9 * tall else 1) * (3 if self.leafy(k, x, y, g + up * .9) else 1), (x, y)))
        out.sort()
        return (out[0][0] / (len(out) / len(places)) ** 2, out[0][1]) if out else None

    def photos(self, t, count=2, but=()):
        """The best ones, the second from another side when there is one."""
        L = sorted((q, k) for k, c in self.S.photos.items() if c.get("view") != "above" and k not in but and (q := self.seen(t, k)))
        if not L:
            return []
        way = lambda k: math.atan2(self.S.eyes[k].y - t["points"][0][1], self.S.eyes[k].x - t["points"][0][0])
        out = L[:1]
        while len(out) < min(count, len(L)):
            left = [q for q in L if q not in out]
            apart = [q for q in left if all(abs(math.remainder(way(q[1]) - way(o[1]), 2 * math.pi)) > .3 for o in out)]
            out.append((apart or left)[0] if not apart or apart[0][0][0] < 4 * left[0][0][0] else left[0])
        return [(k, at) for (_, at), k in out]


def _frame(S, things, k, at, tall):
    """The part of a photo that shows a thing whole when it can, from its foot to above its top: [left, top, wide, high], three
    quarters as high as wide at least."""
    eye, c = S.eyes[k], S.photos[k]
    near = [p for t in things for p in t["points"] if math.dist(p, at) < max(4, 2.5 * tall)] + [at]
    uv = [q for p in near for z in (-tall / 5, tall * 1.25) if (q := eye.project(*p, S.ground(*p) + z))]
    if not uv:
        raise ValueError(f"{things[0]['name']} is not in {c['name']}: it is behind that photo; give another one, or none")
    W, H = c["image"]
    x0, x1, y0, y1 = (f(max(0, min(m, q[i])) for q in uv) for i, f, m in ((0, min, W), (0, max, W), (1, min, H), (1, max, H)))
    w = min(W, max(1.2 * (x1 - x0), 1.2 * (y1 - y0) * W / H, W / 6))
    high = min(H, max(w * .75, 1.2 * (y1 - y0)))
    return max(0, min((x0 + x1 - w) / 2, W - w)), max(0, min((y0 + y1 - high) / 2, H - high)), w, high


def _behind(o, p, T):
    """Whether one of these triangles stands between an eye and a place."""
    d = [b - a for a, b in zip(o, p)]
    for a, u, v in T:
        n = [d[1] * v[2] - d[2] * v[1], d[2] * v[0] - d[0] * v[2], d[0] * v[1] - d[1] * v[0]]
        det = sum(i * j for i, j in zip(u, n))
        if abs(det) > 1e-9:
            s = [i - j for i, j in zip(o, a)]
            q = [s[1] * u[2] - s[2] * u[1], s[2] * u[0] - s[0] * u[2], s[0] * u[1] - s[1] * u[0]]
            x, y, far = (sum(i * j for i, j in zip(*pair)) / det for pair in ((s, n), (d, q), (v, q)))
            if x >= 0 and y >= 0 and x + y <= 1 and 0 < far < 1 - .1 / (math.dist(o, p) or 1):
                return True
    return False


def _wires(d, S, eye, L, on):
    """The 3D of these things as this photo should show it: the edges of their faces, thin where they are behind."""
    F = [f for t in L for f in (t["edge"][0] if "edge" in t else S.faces(t))]
    T = [(f[i], *([b - a for a, b in zip(f[i], f[k])] for k in (j, l))) for _, f in F for i, j, l in model.triangles(f)]
    o = (eye.x, eye.y, eye.height)
    lines = [(a, b) for t in L for a, b in (t["edge"][1] if "edge" in t else model.edges([(k, f) for k, f, _ in shapes.dressed(S, t)]) if t["form"] != "round" else [s for _, f in S.faces(t) for s in zip(f, f[1:] + f[:1])])]
    for a, b in lines:
        n = min(40, max(1, math.ceil(2 * math.dist(a, b))))
        L3 = [[a[i] + (b[i] - a[i]) * j / n for i in range(3)] for j in range(n + 1)]
        uv = [eye.project(*p) for p in L3]
        for p, q, u, v in zip(uv, uv[1:], L3, L3[1:]):
            if p and q:
                hidden = _behind(o, [(i + j) / 2 for i, j in zip(u, v)], T)
                if not hidden:
                    d.line([on(p), on(q)], fill=(255, 255, 255), width=4)  # so that it shows on tiles as on grass
                d.line([on(p), on(q)], fill=FAINT if hidden else PINK, width=1 if hidden else 2)


def _tiles(h, whole, L):
    """One picture of a thing in several photos, side by side: [(things, photo, place)]. A click in it is brought back by `_in_tile`.
    Gives what `_viewed` takes: the picture, and what is looked at in it, [(photo, part of it, part of the picture)]."""
    size, done = WIDE // 2, []
    for i, (things, k, at, tall) in enumerate(L):
        S = whole.under(things[0]["id"])
        c, eye, (x, y, w, high) = S.photos[k], S.eyes[k], _frame(S, things, k, at, tall)
        part, z = _part(_open(h, c), (x, y, w, high), size - 4)
        d, on = ImageDraw.Draw(part), lambda p: ((p[0] - x) * z, (p[1] - y) * z)
        for t in things:
            ring = t["points"] if t["does"] == "line" else [*t["points"], t["points"][0]]
            for a, b in zip(ring, ring[1:]):
                n2 = min(200, max(1, math.ceil(math.dist(a, b))))
                uv = [eye.project(*(p := solid._mid(a, b, j / n2)), S.ground(*p)) for j in range(n2 + 1)]
                for p, q in zip(uv, uv[1:]):
                    if p and q:
                        d.line([on(p), on(q)], fill=ORANGE, width=1)
        _wires(d, S, eye, things, on)
        g, step = S.ground(*at), next((v for v in (.25, .5, 1, 2) if v >= tall / 8), 5)
        gauge = [(j * step, on(q)) for j in range(int(1.4 * tall / step) + 1) if (q := eye.project(*at, g + j * step))]
        d.line([q for _, q in gauge], fill=ORANGE, width=1)
        for m, q in gauge:
            d.line((q[0] - 4, q[1], q[0] + 4, q[1]), fill=ORANGE)
            if m:
                _write(d, (q[0] + 6, q[1] - 7), f"{m:g}", ORANGE, 11)
        for t in things:
            for r in t["reads"]:
                if r.get("photo") == k and r["what"] != "sides" and "image" in r:
                    _cross(d, *on(r["image"]), GREEN, 7)
        _write(d, (6, 4), f"{things[0]['name']} {things[0]['part']}".strip() + f" · {c['name']}", (255, 255, 255), 14)
        done.append((part, c, (x, y, w)))
    tall = [max(q[0].height for q in done[j:j + 2]) + 4 for j in range(0, len(done), 2)]  # two photos a row
    sheet = Image.new("RGB", (WIDE if len(done) > 1 else size, sum(tall)))
    looks = []
    for i, (part, c, box) in enumerate(done):
        left, top = i % 2 * size, sum(tall[:i // 2])
        looks.append(({k: c[k] for k in ("id", "image", "was") if k in c}, box, [left, top, part.width, part.height]))
        sheet.paste(part, (left, top))
    return sheet, looks


def _viewed(h, sheet, looks):
    """A picture of `_tiles` with its number, and who follows told of it."""
    done = [(h.looked(c, "/api/photo/" + c["id"], box, taken=[c["image"], c.get("was")]), box, tile) for c, box, tile in looks]
    number = next((n for o, *_ in done if (n := o.get("n"))), None)
    for o, box, tile in done:
        o.update(sheet=number, tile=[*tile, *box])
    if number:
        _write(ImageDraw.Draw(sheet), (sheet.width - 140, sheet.height - 26), f"view {number}", (255, 255, 0))
    return number, _picture(sheet)


def _in_tile(h, q, P, who):
    """A click brought back to the pixels of its photo: from a picture of `heights`, from one of `look`, or as it is."""
    points = q["image"] if q["what"] in solid.PAIRS else [q["image"]]
    if len(points) != (2 if q["what"] in solid.PAIRS else 1) or not all(sitefile._point(p) for p in points):
        raise ValueError(f"{who}: image is [x, y], or [[x, y], [x, y]] for {', '.join(solid.PAIRS)}; nothing was kept")
    tiles = [o for o in h.looks if o.get("sheet") == q.get("view") and "tile" in o] if "view" in q else []
    out = []
    for p in points:
        if tiles:
            o = next((o for o in tiles if 0 <= p[0] - o["tile"][0] <= o["tile"][2] and 0 <= p[1] - o["tile"][1] <= o["tile"][3]), None)
            c = o and next((c for c in P if [c["id"], c["image"], c.get("was")] == [o["id"], *o["taken"]]), None)
            if not c:
                raise ValueError(f"{who}: {p} is in no photo of view {q['view']}, or that photo changed since; nothing was kept")
            left, top, size, _, x, y, w = o["tile"]
            out.append((c["id"], [round(x + (p[0] - left) * w / size, 2), round(y + (p[1] - top) * w / size, 2)]))
        else:
            r = _in_photo(h, {**{k: q[k] for k in ("view", "photo") if k in q}, "image": p, "mark": who})
            if "photo" not in r:
                raise ValueError(f"{who}: in which photo? give view, or photo; nothing was kept")
            c = _find(P, r["photo"], "photo")
            if not photos.laid(c):
                raise ValueError(f"{c['name']} has no place yet: nothing was kept")
            if not all(0 <= v <= m for v, m in zip(r["image"], c["image"])):
                raise ValueError(f"{who}: {r['image']} is not in {c['name']}; nothing was kept")
            out.append((c["id"], r["image"]))
    if len({k for k, _ in out}) > 1:
        raise ValueError(f"{who}: both corners or sides are clicked in one photo; nothing was kept")
    return {"what": q["what"], "photo": out[0][0], "image": [p for _, p in out] if q["what"] in solid.PAIRS else out[0][1], **{k: q[k] for k in ("at", "px", "panes", "inset_m", "colour", "frame_colour") if k in q}}


def _said(S, t):
    """What is known of a thing, in a few words."""
    up = lambda k: f"{t[k + '_m'] - t['ground_m']:.2f} m +-{t['margins_m'].get(k, 0):.2f}"
    parts = [f"{k} {up(k)}" for k in ("low", "high", "under") if t.get(k + "_m") is not None and not (k == "high" and t["form"] in ("flat", "round"))]
    reads = [f"{r['what']} in {S.photos[r['photo']]['name'] if r['photo'] in S.photos else '?'}: {r['above'] if t.get('follows') else r['z'] - t['ground_m']:.2f}" for r in t["reads"] if "photo" in r and r.get("z") is not None]
    told_by = list(dict.fromkeys(r["from"] for r in t["reads"] if "from" in r))
    return {"thing": f"{t['name']} {t['part']}".strip(), "form": t["form"], "above_the_ground": ", ".join(parts).replace("low", "top") if t["form"] in ("flat", "round") else ", ".join(parts), "state": t["state"], **({"told_by": ", ".join(told_by)} if told_by else {}), **({"posts": "none drawn: say posts if one is seen at each corner"} if t["does"] == "covered" and not t["posts"] else {}), **({"why": t["why"]} if "why" in t else {}), **({"reads": reads} if len(reads) > 1 else {})}


def _rests(S, i, slab):
    """Whether a thing is whole on this slab, be it on another one that lies there."""
    while i := S.on.get(i, ("",))[0]:
        if i == slab:
            return True
    return False


def _level(s, S, i):
    """The level of a slab, and what follows it; nothing for a ground that has none."""
    if not (q := S.slabs.get(i)):
        return None
    e = next(e for e in s["elements"] if e["id"] == i)
    if not q["plane"]:
        return {"thing": e["name"], "state": "missing", "why": q["why"]}
    on = next((o["name"] for o in s["elements"] if o["id"] == S.on.get(i, ("",))[0]), None)
    P, (low, high), slope = solid.outline(e["shape"]), q["step_m"], math.hypot(*q["plane"][:2])
    part = [o["name"] for o in s["elements"] if o["id"] != i and o["does"] in solid.STANDS and not _rests(S, o["id"], i) and 0 < sum(near([*P, P[0]], *p) > solid.EDGE and inside(P, *p) for p in solid.outline(o["shape"]))]
    return {"thing": e["name"], "level": f"its top is {low:.2f} to {high:.2f} m above {on or 'the ground'} along its edge, +-{q['margin_m']:.2f}" + (", through each height told, not all on one slope" if len(q["plane"]) > 3 else f", with a slope of {100 * slope:.1f} %" if slope else ", level"), "state": "doubtful" if "why" in q else "done", **({"why": q["why"]} if "why" in q else {}),
            **({"reads": reads} if len(reads := [f"{S.photos[r['photo']]['name']}: {r['z'] - S.under(i).ground(*r['place']):.2f}" for r in q["reads"] if "photo" in r]) > 1 else {}), "on_it": _some([o["name"] for o in s["elements"] if S.on.get(o["id"], ("",))[0] == i], 30), **({"only_partly_on_it": _some(part, 15), "these": "count their heights from the ground beside it, and their foot goes into it: name in carries those that stand on it all the same"} if part else {})}


def _slab(s, S, i):
    """A slab as `_tiles` draws a thing. `edge`: its top, and the lines of its edge; `steps`: where to look at it, the places of its edge where the step is high."""
    if not (plane := S.slabs.get(i, {}).get("plane")):
        return []
    e, S, up = next(e for e in s["elements"] if e["id"] == i), S.under(i), lambda p: [*p[:2], solid._high(plane, *p[:2])]
    P = solid.outline(e["shape"])
    ring = [up(p) for p in sorted({tuple(p[:2]) for p in (*P, *(plane[3] if len(plane) > 3 else ()))}, key=lambda p: solid._along_ring(P, *p))]
    step = {tuple(p): abs(up(p)[2] - S.ground(*p)) for a, b in zip(P, [*P[1:], P[0]]) for n in [math.ceil(math.dist(a, b)) or 1] for p in (solid._mid(a, b, j / n) for j in range(n))}
    lines = [*zip(ring, ring[1:] + ring[:1]), *((up(p), [*p, S.ground(*p)]) for p in P)]
    return [{"id": i, "name": e["name"], "part": "", "does": e["does"], "look": e["look"], "form": "flat", "points": [list(p) for p in P], "ground_m": statistics.median(S.ground(*p) for p in P), "low_m": min(p[2] for p in ring), "high_m": max(p[2] for p in ring), "under_m": None, "reads": S.slabs[i]["reads"], "steps": [p for p, v in step.items() if v >= .5 * max(step.values())], "edge": ([("top", [up(p) for p in P])], lines)}]


def record(h, names):
    """All that is kept about these things, and what is around each."""
    s, S, kept, out = _site(h), _scene(h), solid.load(h.path_of_site), []
    photo, alike, prints = {c["id"]: c["name"] for c in photos.load(h.path_of_site)}, _alike(h), _prints(h)
    def one(n):
        e = _which(s, n)
        P = outline(e["shape"])
        beside_it = sorted(((round(max(0, model._gap(P, outline(o["shape"]))), 2), o) for o in s["elements"] if o is not e and o["look"] != "invisible"), key=lambda q: q[0])
        out.append({**{k: v for k, v in e.items() if k not in ("shape", "laps")}, "outline": e["shape"], **_corners(e), "ground_there": S.ground_at(*(sum(v) / len(P) for v in zip(*P))), "stands": [_said(S, t) for t in S.things if t["id"] == e["id"]], **({"water": S.water[e["id"]]} if e["id"] in S.water else {}), **({"slab": q} if (q := _level(s, S, e["id"])) else {}), **({"on_the_slab": next(o["name"] for o in s["elements"] if o["id"] == S.on[e["id"]][0])} if e["id"] in S.on else {}),
                    **({"said_alike": {"by": a.get("who"), "largest_in": dict(zip(("photo", "centre", "wide", "points"), a["seen"]))}} if (a := alike.get(e["id"], {})).get("print") == prints.get(e["id"], 0) and "seen" in a else {}),
                    "told_with_raise": [{k: v for k, v in o.items() if k not in ("id", "reads", "carries")} for o in kept if o["id"] == e["id"]], **({"openings": holes, "to_change_one": "give them all again as clicks of raise: those given replace all it had"} if (holes := [{**r, "photo": photo.get(r["photo"], r["photo"])} for o in kept if o["id"] == e["id"] for r in o.get("reads", []) if r["what"] in solid.OPENINGS]) else {}),
                    "around": [f"{o['name']} ({o['id']}): {o['does']}, {o['look']}, boxes {d:g} m apart" for d, o in beside_it[:12] if d <= 1]})
    return {**_each(names, str, one, "nothing was told"), "about": out}


TREE = "a tree: part crown, form round, with top, under and sides (its trunk then goes up to it); a mere post: top"
ASK = {"enclosed": "flat roof: top. Sloping roof: its form, then low and high", "covered": "form, then top (or low and high) and under", "line": "top", "closed": "top", "go_around": "top, or flat if it lies on the ground", "movable": "top"}


def _as_kept(path, solids=None):
    """What `_worked` asks for: the heights of a plan, or others in their place, and what tells that nothing else has changed."""
    files = path, sitefile.stuffs(path), *(os.path.join(photos.folder(path), f"{k}.json") for k in ("photos", "marks", "heights"))
    return path, json.dumps(solid.load(path) if solids is None else solids, sort_keys=True), (*map(_version, files), *solid.plans(path))


@share.once(2)
def _worked(path, solids, _versions):
    """The scene of a plan, once for all that is asked of it after a change, by the process that has this plan. Never to be changed."""
    return solid.scene(path, _site(SimpleNamespace(path_of_site=path)), json.loads(solids))


def _tried(path, solids):
    """Whether these heights can be worked out, before they are kept: nothing if not, but an error. Then what asks for that scene again."""
    _worked(*(asked := _as_kept(path, solids)))
    return asked


def _scene(h, solids=None):
    """The things, told by their name and, when several have the same, by their identifier too."""
    return _named(_worked(*_as_kept(h.path_of_site, solids)))


def _named(S):
    S = copy.copy(S)
    S.things = [{**t} for t in S.things]
    named = {t["id"]: t["name"] for t in S.things}
    for t in S.things:
        if list(named.values()).count(named[t["id"]]) > 1:
            t["name"] = f"{named[t['id']]} ({t['id']})"
    return S


def _which(s, name):
    """The thing drawn that is told so by these tools."""
    if e := _drawn(s, name, ("elements",)):  # its whole name first: a thing may itself be called "Oak crown"
        return e
    name = re.sub(r" (wing \d|crown)$", "", name)
    e = next((e for e in s["elements"] if name.endswith(f"({e['id']})")), None)
    return e or _drawn(s, name, ("elements",)) or _find(s["elements"], name, "thing drawn")


def _size(t):
    X, Y = zip(*t["points"])
    return math.dist((min(X), min(Y)), (max(X), max(Y)))


def _todo(S):
    """What is left, the most useful first: what has no height, then what is doubtful; the largest kinds first."""
    return sorted((t for t in S.things if t["state"] != "done"), key=lambda t: (t["state"] != "missing", ORDER.index(t["does"]), -_size(t)))


def _heights(h, b):
    if Image is None:
        raise ValueError(PILLOW)
    out, sheets = share.run(h.workers, _to_read, h.path_of_site, b, apart=h.path_of_site)
    pictures = [_viewed(h, *o) for o in sheets]
    if pictures:
        out["shown"] = [{"view": n, **o} for (n, _), o in zip(pictures, out["shown"])]
    return [out, *(picture for _, picture in pictures)]


def _to_read(path, b):
    """What `heights` answers, its pictures without their numbers."""
    h = SimpleNamespace(path_of_site=path, workers=1)
    s, S = _site(h), _scene(h)
    if not S.things:
        raise ValueError("nothing that stands is drawn: draw the plan first")
    if not S.photos:
        raise ValueError("no photo has a place: adjust first")
    best, count = _Best(s, S, h.workers), lambda k: sum(t["state"] == k for t in S.things)
    out = {"done": count("done"), "doubtful": _some([f"{t['name']} {t['part']}".strip() + f": {t['why']}" for t in S.things if t["state"] == "doubtful"], 15), "no_height": _some([f"{t['name']} {t['part']}".strip() for t in S.things if t["state"] == "missing"], 80), "levels_of_grounds": _some([f"{e['name']}: {'lies as the ground does, its level is lost' if not q['plane'] else 'doubtful'}: {q['why']}" for e in s["elements"] if "why" in (q := S.slabs.get(e["id"], {}))], 15)}
    if b.get("things"):
        ids = [_which(s, n) for n in b["things"]]
        L = [t for e in ids for t in S.things if t["id"] == e["id"]]
        out = {}
    else:
        L = _todo(S)
    shown, pictures, blind, enough, behind, later = [], [], [], [], [], []
    for t in L:
        if any(o["id"] == t["id"] for o in shown):  # the wings of one house are read together
            continue
        if len(shown) == SHOWN:
            if not b.get("things"):
                break
            later.append(t["name"])
            continue
        same = [o for o in S.things if o["id"] == t["id"]]
        used = {r["photo"] for o in same for r in o["reads"] if "photo" in r}
        if not b.get("things") and t["state"] == "doubtful" and not best.photos(t, 1, used):
            enough.append(t["name"])
            continue
        where = [(_find([c for c in S.photos.values()], n, "placed photo")["id"], None) for n in b.get("photos", [])] or best.photos(t, 4 if t["does"] in ("enclosed", "covered") else 2)
        where = [(k, at or (best.seen(t, k) or (0, t["points"][0]))[1]) for k, at in where]
        if not where:
            blind.append({"thing": t["name"], "take": f"a photo from about {max(3, round(1.5 * _tall(t)))} m away that shows its top and its foot, with marks already placed in it"})
            continue
        tall = max(_tall(o) for o in same)
        kept = [(k, at) for k, at in where if any(S.eyes[k].project(*p, S.ground(*p) + z) for p in t["points"] for z in (0, tall))]
        if len(kept) < len(where):
            behind.append(f"{t['name']}: {', '.join(S.photos[k]['name'] for k, _ in where if k not in [i for i, _ in kept])}")
        if not kept:
            continue
        pictures.append(_tiles(h, S, [(same, k, at, tall) for k, at in kept[:4]]))
        shown.append({"id": t["id"], "thing": t["name"], **({"has": [_said(S, o) for o in same]} if t["state"] != "missing" else {"click": TREE if solid.slender(t) and t["look"] in ("wood", "logs") else ASK[t["does"]]})})
    if shown:
        out["shown"] = [{k: v for k, v in o.items() if k != "id"} for o in shown]
    if enough:
        out["no_other_photo_shows"] = _some(list(dict.fromkeys(enough)), 15)
    if behind:
        out["not_in_these_photos"] = behind
    if later:
        out["ask_again_for"] = list(dict.fromkeys(later))
    if blind:
        out["in_no_photo"] = blind
    out["then"] = "raise, with clicks in these pictures. Where the orange outline is not at the foot of the thing, the ground is not well known there: click its foot too" + ("" if count("missing") else ". Nothing is without a height any more: go on only where a photo shown tells more than those already clicked") if shown else "all that these photos tell is done; what is still doubtful is drawn as doubtful. A tree or a lamp seen in the photos but not drawn on the plan is not in the 3D: say so"
    return {k: v for k, v in out.items() if v != []}, pictures


def _over(h, s, S):
    """What pictures the 3D of a thing over the photos it was read in, and over one more."""
    best = _Best(s, S, h.workers)

    def drawn(same):
        used = list(dict.fromkeys(r["photo"] for t in same for r in t["reads"] if "photo" in r))
        tall = max(_tall(t) for t in same)
        look = [(k, (best.seen(same[0], k) or (0, same[0]["points"][0]))[1]) for k in used[:2]]
        look += best.photos(same[0], 1, used) if len(look) < 3 else []  # one that was not clicked in: the honest check
        return [_tiles(h, S, [(same, k, at, tall) for k, at in look])] if look else []
    return drawn


SEEN_FROM = (("front", 0, 12), ("its right", 90, 12), ("back", 180, 12), ("above", 0, 80))  # around it, then how high
ON_PLAN = (("from the bottom of the plan", 0, 12), ("from its right", 90, 12), ("from its top", 180, 12), ("from its left", 270, 12), ("from above", 0, 65))


def _around(P, size, turn, tilt, away=8, fills=.86):
    """The camera and the part of its picture that hold these places, from `turn` degrees around and `tilt` above, `away` times their size. At
    turn 0, one looks up the plan (y down)."""
    a, b = math.radians(turn), math.radians(tilt)
    c = [(min(v) + max(v)) / 2 for v in zip(*P)]
    far = away * max(max(math.dist(p, c) for p in P), .01)
    x, y, z = (i + far * j for i, j in zip(c, (math.sin(a) * math.cos(b), math.cos(a) * math.cos(b), math.sin(b))))
    c = {"id": "", "name": "", "image": [size, size], "x": x, "y": y, "height_m": z, "yaw_deg": -turn, "pitch_deg": tilt, "roll_deg": 0, "focal_px": away / 2 * size}
    X, Y = zip(*(photos.eye(c).project(*p) for p in P))
    wide = max(max(X) - min(X), max(Y) - min(Y)) / fills
    return c, ((min(X) + max(X) - wide) / 2, (min(Y) + max(Y) - wide) / 2, wide, wide)


def _seen(F, size, turn, tilt):
    """Faces as the page shows them."""
    c, box = _around([p for _, f, _ in F for p in f], size, turn, tilt)  # from there it is hardly wider in front
    made, data, _ = beside.seen([{"told": {}, "painted": model.painting(F)}], photos.eye(c), box, across=size // 16 * 16 + 16)
    return Image.frombytes("RGB", made, data).resize((size, size), Image.LANCZOS)


def from_above(h, x, y, wide, size):
    """What is drawn around a place, from so high that nothing leans."""
    far = 40 * wide
    c = {"id": "", "name": "", "image": [size, size], "x": x, "y": y, "height_m": far, "yaw_deg": 0, "pitch_deg": 90, "roll_deg": 0, "focal_px": size * far / wide}
    made, data, _ = beside.painter(_key(h.path_of_site, ""), built(h)[1], h.workers)(c, (0, 0, size, size))()
    return Image.frombytes("RGB", made, data).resize((size, size), Image.LANCZOS)


def _sheet(L, size=200, across=6):
    """Pictures with their names, on one sheet."""
    across = min(across, len(L))
    sheet = Image.new("RGB", (across * size, -(-len(L) // across) * (size + 22)), "white")
    for i, (said, im) in enumerate(L):
        at = i % across * size, i // across * (size + 22)
        sheet.paste(im, (at[0], at[1] + 22))
        _write(ImageDraw.Draw(sheet), (at[0] + 6, at[1] + 2), said, (255, 255, 255), 14)
    return _picture(sheet)


def alone(site, name):
    """A thing of the catalogue on a plan of its own, just larger than it, at its usual size, its front down the plan."""
    m = {**things.THINGS, **site.get("things", {})}[name]
    (l, w, high), leafy = things.usual(m), name in ("conifer", "fruit_tree", "ivy_tree")
    across = round(1.3 * max(l, w), 2)
    e = {"id": "t", "name": m.get("en", name), "does": "closed", "look": m.get("look", "leaves" if leafy else "wood"), "thing": name, "height_m": high, "front_deg": 90,
         "shape": {"form": "ellipse" if leafy else "rectangle", "x": across / 2, "y": across / 2, "length_m": l, "width_m": w, "angle_deg": 0}}
    crown = [{"id": "t", "part": "crown", "form": "round", "shape": e["shape"], "reads": [{"what": "top", "metres": high}, {"what": "under", "metres": high / 3}]}] if name in ("fruit_tree", "ivy_tree") else []
    if crown:  # its outline is that of its trunk
        e.update(height_m=high / 3, crown=e["shape"], shape={**e["shape"], "length_m": .15, "width_m": .15})
    return solid.Scene({**sitefile.EMPTY, "extent": {"width_m": across, "height_m": across}, "elements": [e], "things": site.get("things", {}), "materials": site.get("materials", {})}, [], [], crown)


def catalogued(site, name):
    """Its faces, as the 3D of a plan draws them."""
    S = alone(site, name)
    return [f for t in S.things for f in shapes.dressed(S, t)]


def _users(h, s):
    """[(model, the thing drawn with it)], in this plan and in the others of the same place."""
    return [(e["thing"], e["name"] + said) for said, L in (("", s["elements"]), *((f" (plan {k})", sitefile.load(f)["elements"]) for k, f in solid.plans(h.path_of_site).items())) for e in L if e.get("thing")]


def _made_elsewhere(h):
    """The materials that only other copies of the plan have, or the plan itself for who works in one: two AIs then do not make the same."""
    mine, out = _site(h).get("materials", {}), []
    for who, path in (("the plan", type(h).path_of_site), *((t["who"], t["state"]["path_of_site"]) for t in list(h.trials.values()))):
        if str(path) != str(h.path_of_site):
            out += [{"name": k, "who": who, "about": m.get("about", "")} for k, m in json.loads(sitefile._read(sitefile.stuffs(path)) or "{}").get("materials", {}).items() if k not in mine and k not in {o["name"] for o in out}]
    return out


def no_material(h, name, known):
    """That this plan has no such material, and who has it."""
    who = next((o["who"] for o in _made_elsewhere(h) if o["name"] == name), None)
    where = {None: "make_material makes one", "the plan": "the plan has it: trial with update brings it into your copy"}.get(who, f"{who} made it in its own copy: it comes to the plan with what is made of it, when {who} calls trial with back")
    return f"no material is called {name} here, there are: {', '.join(known) or 'none yet'}; {where}"


def _models(h, b):
    s = _site(h)
    L = {**things.THINGS, **s.get("things", {})}
    if wrong := [n for n in b.get("names", []) if n not in L]:
        raise ValueError(f"no model is called {'; '.join(f'{n}, {_nearest(n, L)}' for n in wrong)}. models without names lists them all")
    names = b.get("names") or list(L)
    if len(names) > 12 and b.get("names"):
        raise ValueError("twelve names at most in one call, or none for the list of the catalogue")
    some, short = (list, str) if b.get("names") else (lambda L: _some(L, 1), lambda v: v if len(v) <= 60 else v[:59] + "…")  # hundreds of them: all is told of those that are named
    users = _users(h, s)
    told = [{"name": n, "is": short(L[n].get("about") or L[n].get("en", n)), "usual_size_m": things.usual(L[n]), **({"of_this_plan": True, "used_by": some([who for thing, who in users if thing == n])} if n in s.get("things", {}) else {}), **({"parts": L[n]["parts"]} if b.get("names") and "parts" in L[n] else {})} for n in names]
    out = {"models": told, "then": "draw with `thing` (one of these names) and `front_deg`, on something closed or go_around: its `middle` (it takes the size of the model, height included, unless `size_m` and `tall_m` tell others), or its outline, as large as the object, and `tall_m`: without a height it shows on the plan, not in 3D"}
    if (own := s.get("materials")) and not b.get("names"):
        out["materials_of_this_plan"] = {k: {"about": m.get("about", ""), "colour_from_afar": materials.afar(materials.token(k, m))} for k, m in own.items()}
    if not b.get("names") and (more := _made_elsewhere(h)):
        out["materials_made_elsewhere"] = {"are": more, "then": "not in this plan yet: each comes with the trial it was made in. Rather than make the same one, wait for it and call trial update"}
    if not b.get("names"):  # hundreds of pictures would be long to make and to look at
        return [{**out, "to_see_them": "models with names, twelve at most"}]
    if Image is None:
        return [{**out, "pictures": PILLOW}]
    return [out, *(_sides(h, s, n) for n in names)]


def pictured(text, name):
    """An object as the list of the page shows it, a PNG file. text: its model with the materials it is made of, as the plan holds them, for one of this plan."""
    f = io.BytesIO()
    _seen(catalogued(json.loads(text) if text else {}, name), 240, 30, 25).save(f, "PNG")
    return f.getvalue()


def in_full(s, n):
    """A model of this plan with the materials it is made of, as `pictured` takes it; nothing for one of the tool."""
    return json.dumps({"things": {n: m}, "materials": materials.used(s, m)}) if (m := s.get("things", {}).get(n)) else ""


def _sides(h, s, n):
    return _four(h.workers, in_full(s, n), n)


@share.once(32)  # by its text: several AIs look at the same ones
def _four(workers, text, name):  # not here: seconds for a large model, during which every other call would wait
    return share.run(workers, _sheet_of, text, name)


def _sheet_of(text, n):
    F = catalogued(json.loads(text) if text else {}, n)
    return _sheet([(f"{n}: {said}", _seen(F, 300, *way)) for said, *way in SEEN_FROM], 300, 4)


def _swatch_of(look, w, up):
    """A square of a material, `w` metres wide, lying or upright, in PNG."""
    f = io.BytesIO()
    _seen([("top", [[x * w, 0, y * w] if up else [x * w, y * w, 0] for x, y in ((0, 0), (1, 0), (1, 1), (0, 1))], look)], 320, 0, 0 if up else 89.9).save(f, "PNG")
    return f.getvalue()


def _swatches(h, name, m, across):
    """A flat piece of a material seen from right above: from close, then four times as much of it, then upright from the side."""
    L = [(said, share.ask(h.workers, _swatch_of, materials.token(name, m), w, up)) for said, w, up in ((f"{across:g} m of it", across, False), (f"{4 * across:g} m of it", 4 * across, False), (f"a wall of it, {across:g} m", across, True))]
    return _sheet([(said, Image.open(io.BytesIO(wait()))) for said, wait in L], 320, 3)


def _make_material(h, b):
    from . import ai
    name = b["name"].strip()
    with h.lock:
        own = dict((now := _site(h)).get("materials", {}))
        s = {**now, "materials": own}  # the rest is that of all who read the plan: never changed here
        plans = [("", s), *((f" (plan {k})", sitefile.load(f)) for k, f in solid.plans(h.path_of_site).items())]
        roofs = {o["id"] for o in solid.load(h.path_of_site) if o.get("cover_material") == name}
        users = [e["name"] + said for said, p in plans for e in p["elements"] if e["id"] in roofs or name in (e.get("material"), *materials.used(s, p.get("things", {}).get(e.get("thing"))))]
        made = [k for k, m in s.get("things", {}).items() if name in materials.used(s, m)]
        if b.get("remove"):
            if name not in own:
                raise ValueError(f"{name} is not a material of this plan; it has {', '.join(own) or 'none of its own'}")
            if users or made:
                raise ValueError(f"{', '.join([*users, *(f'model {k}' for k in made)])}: made of it. Give them another material first; nothing was removed")
            del own[name]
        else:
            if b.get("like", name) not in own and "like" in b:
                raise ValueError(f"{no_material(h, b['like'], own)}; nothing was kept")
            m = {**own.get(b.get("like") or name, {}), **{k: b[k] for k in ("about", "near", "colour", "layers") if k in b}}
            if e := materials.errors(m, sitefile.LOOKS[:-1]):
                raise ValueError("; ".join([*e[:8], "nothing was kept"]))
            own[name] = m
        if e := sitefile.errors(s):
            raise ValueError("; ".join([*e[:5], "nothing was kept"]))
        sitefile.save(h.path_of_site, s if own else {k: v for k, v in s.items() if k != "materials"})
    if b.get("remove"):
        return [{"removed": name, "materials_of_this_plan": list(own)}]
    out = {"material": name, "colour_from_afar": materials.afar(materials.token(name, m)), "layers": m["layers"], **({"made_of_it": _some([*users, *(f"model {k}" for k in made)])} if users or made else {}),
           "then": f"compare with the photo, then make_material again; once it looks like it, draw with material {name}, or make_model with look {name}; then beside"}
    if Image is None:
        return [{**out, "pictures": PILLOW}]
    across = b.get("across_m") or min(4, max(.1, 10 * max(max(l.get("every_m", l["size_m"])) for l in m["layers"])))
    if not .02 <= across <= 50:
        raise ValueError(f"across_m is 0.02 to 50; {name} was kept")
    photo = ai._look(h, {"photo": b["photo"], "bare": True, **{k: b[k] for k in ("centre", "wide") if k in b}})[1:] if b.get("photo") else []
    return [out, _swatches(h, name, m, across), *photo]


def _several_models(h, b):
    from . import ai
    said, seen = [], []

    def one(q):
        if wrong := {"more", "beside", "who"} & set(q):
            raise ValueError(f"{', '.join(sorted(wrong))}: given once, for the whole call")
        o, *pictures = _make_model(h, ai._asked("make_model", q))
        said.append({k: v for k, v in o.items() if k != "then"})
        seen.extend(pictures)
    refused = ai._each([{k: v for k, v in b.items() if k not in ("more", "beside", "who")}, *b["more"]], lambda q: q.get("name"), one, "nothing was kept")
    return [{"models": said, "then": "compare each with its photo, then make_model again with change, add or drop; then draw with their names as thing", **refused}, *seen]


def _make_model(h, b):
    from . import ai
    if b.get("more"):
        return _several_models(h, b)
    name = b["name"].strip()
    beside = ai._look(h, {"photo": b["photo"], "bare": True, **{k: b[k] for k in ("centre", "wide") if k in b}})[1:] if b.get("photo") and Image and not b.get("remove") else []  # first: with a wrong photo or place, nothing is kept
    with h.lock:
        own = dict((now := _site(h)).get("things", {}))
        s = {**now, "things": own}  # the rest is that of all who read the plan: never changed here
        users = [e for e in s["elements"] if e.get("thing") == name]
        if b.get("remove"):
            if name not in own:
                raise ValueError(f"{name} is not a model of this plan; it has {', '.join(own) or 'none of its own'}")
            if (drawn := [who for thing, who in _users(h, s) if thing == name]) and name not in things.THINGS:
                raise ValueError(f"{', '.join(drawn)}: drawn with this model. Give them another thing, or none, first; nothing was removed")
            del own[name]
            sitefile.save(h.path_of_site, s if own else {k: v for k, v in s.items() if k != "things"})
            return [{"removed": name, "models_of_this_plan": list(own)}]
        known = {**things.THINGS, **own}
        if b.get("like") and b["like"] not in known:
            raise ValueError(f"no model is called {b['like']}; {_nearest(b['like'], known)}")
        was = known.get(b.get("like") or name) or {}
        if "parts" not in b and "parts" not in was:
            raise ValueError(f"{b.get('like') or name}: " + ("it is drawn by the program and has no parts to start from" if was else "a new model needs its parts, or `like`, a model to start from") + "; nothing was kept")
        parts = json.loads(json.dumps(b["parts"] if "parts" in b else was["parts"]))
        if wrong := [n for n in [*(c["part"] for c in b.get("change", [])), *b.get("drop", [])] if not 1 <= n <= len(parts)]:
            raise ValueError(f"no part {wrong[0]}: it has {len(parts)}; nothing was kept")
        for c in b.get("change", []):
            kind = next((k for k in things.SHAPES if k in c["to"]), None)  # another shape takes the place of the one it was
            old = {k: v for k, v in parts[c["part"] - 1].items() if not kind or kind in parts[c["part"] - 1] or k in things.COMMON}
            parts[c["part"] - 1] = {k: v for k, v in {**old, **c["to"]}.items() if v is not None}
        parts = [p for i, p in enumerate(parts, 1) if i not in b.get("drop", [])] + b.get("add", [])
        for p in filter(lambda p: isinstance(p, dict), parts):  # true and false come as text from some programs
            p.update({k: p[k] == "true" for k in ("smooth", "above") if p.get(k) in ("true", "false")})
        m = {"en": name.replace("_", " ").capitalize(), "fr": name.replace("_", " ").capitalize(), **{k: v for k, v in was.items() if k != "size" and (not b.get("like") or k == "look")}, **{k: b[k] for k in ("en", "fr", "about", "look") if k in b}, "parts": parts}
        if stuff := s.get("materials", {}).get(m.get("look")):  # an older version, and the plan as it is put back, know no such look
            raise ValueError(f"look says what the model is of as a whole, for the flat plan: {m['look']}, a material of this plan, goes on its parts. Give look, {stuff['near']} for example; nothing was kept")
        if e := things.errors(m, (*sitefile.MADE, *s.get("materials", {}))):
            raise ValueError("; ".join([*e[:8], "nothing was kept"]))
        if name not in own and len(own) >= (most := {**sitefile.SETTINGS, **s.get("settings", {})}["models_most"]):
            raise ValueError(f"this plan has {len(own)} models of its own already, and its setting models_most is {most}: remove one first, of those that models says are `used_by` nothing")
        own[name] = m
        if e := sitefile.errors(s):
            raise ValueError("; ".join([*e[:5], "nothing was kept"]))
        sitefile.save(h.path_of_site, s)
    out = {"model": name, "usual_size_m": things.usual(m), "parts": len(parts), "triangles": things.count(m), "of": things.MOST, **({"drawn_with_it": [e["name"] for e in users]} if users else {}),
           "then": "compare with the photo, then make_model again with change, add or drop; once it looks like it, draw with thing " + name}
    if Image is None:
        return [{**out, "pictures": PILLOW}]
    stood, over = placed(h, [e["id"] for e in users][:3])
    return [{**out, **{k: v for k, v in stood.items() if k != "then"}}, _sides(h, s, name), *beside, *over]


PLAIN = 150  # pixels a thing has in a picture of `beside` for it to be seen there: some 12 x 12
LARGE = 1200  # and to be judged there, not only found: some 35 x 35
_made, _told = {}, {}  # by plan, the last one: what its 3D is made of, and what was checked


def _prints(h):
    """What each thing is, in short: another one as soon as anything of it changes. Worked out once for all who ask: never to be changed."""
    return _printed(h.path_of_site, _version(h.path_of_site), _version(solid.path(h.path_of_site)))


@share.once(beside.PLANS)
def _printed(path, *was):
    s, high = _site(SimpleNamespace(path_of_site=path)), {}
    for o in solid.load(path):
        high.setdefault(o["id"], []).append(o)
    said = lambda e: [json.dumps([{k: v for k, v in e.items() if k not in ("note", "laps")}, high.get(e["id"])], sort_keys=True)[1:-1], things.told(m) if (m := s.get("things", {}).get(e.get("thing"))) else "null", *(json.dumps(v, sort_keys=True) for v in [materials.of(s, e, high.get(e["id"], ()))] if v)]
    return {e["id"]: hashlib.sha1(f"[{', '.join(said(e))}]".encode()).hexdigest()[:12] for e in s["elements"] if e["look"] != "invisible"}


def _alike(h):
    p = Path(photos.folder(h.path_of_site), "alike.json")
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def like_there(h, copy, zone):
    """What was said alike in a trial, of things now the same in the plan: said of the plan too, for the pictures are the same."""
    s, prints, had = _site(h), _prints(h), _alike(h)
    mine = {e["id"] for e in s["elements"] if of_zone(zone, e, s)}
    if new := {i: o for i, o in _alike(copy).items() if i in mine and prints.get(i) == o["print"] and "unseen" not in o and had.get(i, {}).get("print") != o["print"]}:
        sitefile.write(os.path.join(photos.folder(h.path_of_site), "alike.json"), json.dumps({**had, **new}))


def _shown(h):
    """{name of an AI: {a thing: what it was when pictures of `beside` showed it to that AI, and the one where it is the largest}}: kept in a file, for the program may start again meanwhile."""
    p = Path(photos.folder(h.path_of_site), "shown.json")
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _more(a, b):
    """What two pictures showed of a thing, together: where it is the largest, in which photos, and whether one was made for it (`close`)."""
    return {**max(a, b, key=lambda o: o["seen"][3]), "photos": sorted({n for o in (a, b) for n in o.get("photos", o["seen"][:1])}), **({"close": True} if a.get("close") or b.get("close") else {})}


def _seen_as(o):
    return o["print"] if isinstance(o, dict) else o  # a version before 0.30 kept that alone


def _is_supposed(e):
    return e.get("note", {}).get("is") == "supposed"


def to_check(h, mine):
    """Of the things of an AI, those left to check, those in no photo and those no photo shows well enough: by name, or by identifier when several have that name."""
    s, prints, (alike, none) = _site(h), _prints(h), _state(h)
    names = [e["name"].strip().lower() for e in s["elements"]]
    L = [(e["id"] if names.count(e["name"].strip().lower()) > 1 else e["name"], e) for e in s["elements"] if e["id"] in prints and mine(e)]
    supposed = {n: e["note"].get("why", "") for n, e in L if e["id"] not in alike | none and _is_supposed(e)}  # apart: nobody can check them, and the rest could never come to an end
    left = [(n, e) for n, e in L if e["id"] not in alike | none and n not in supposed]
    return {"drawn": len(L), "like_their_photo": sum(e["id"] in alike for _, e in L), "left_to_check": [n for n, _ in left], "in_no_photo": [n for n, e in L if e["id"] in none], **({"supposed": supposed} if supposed else {}), **({"of_one_name": same} if (same := {n: e["name"] for n, e in left if n != e["name"]}) else {})}


def _laid(h):
    return sum(photos.laid(c) for c in photos.load(h.path_of_site))


def _state(h):
    """What was seen beside a photo as it is now, and what none of the photos placed shows: two sets of identifiers."""
    prints, n = _prints(h), _laid(h)
    again = {e["id"] for e in _site(h)["elements"] if e.get("note", {}).get("is") == "again"}  # to be made again: whatever was said, it is left to do
    L = [(i, o) for i, o in _alike(h).items() if prints.get(i) == o["print"] and i not in again]
    # one more photo may show it. `no_photo` is what 0.19 wrote without having looked in every photo: such a thing is to be checked
    return {i for i, o in L if not {"unseen", "no_photo", "in"} & o.keys()}, {i for i, o in L if o.get("unseen") == n}


def checked(h, zones):
    """How much is drawn and checked, in all and in each zone. Asked every second, worked out when a file changes."""
    from . import ai
    p = Path(photos.folder(h.path_of_site), "alike.json")
    now = h.version(), p.stat().st_mtime_ns if p.exists() else 0, json.dumps([zones, ai._beside_plan(h, "lent.json")])
    if _told.get(h.path_of_site, (None,))[0] != now:
        alike, none = _state(h)
        s = _site(h)
        E = [e for e in s["elements"] if e["look"] != "invisible"]
        guess = {e["id"] for e in E if _is_supposed(e)} - alike - none

        def count(zone):
            ids = {e["id"] for e in E if of_zone(zone, e, s)}
            return {"drawn": len(ids), "alike": len(ids & alike), "no_photo": len(ids & none), "supposed": len(ids & guess), "left": len(ids - alike - none - guess)}
        _told[h.path_of_site] = now, {"all": count(None), "zones": {w: count(P) for w, P in zones.items()}}
    return _told[h.path_of_site][1]


_sent = {}  # {(thing, part): (what it is drawn with, what is told of it, what `_built` gave of it)}: after a change nearly all are as they were


def _packed(o):
    key = o["told"].get("id"), o["name"]
    had = _sent.get(key) if "painted" in o else None
    if had and had[0] is o["painted"] and had[1] == o["told"]:
        return {**had[2]}
    drawn = o.get("painted")
    if drawn is not None:
        o = {**o, "painted": [*drawn]}
    out = {"told": o["told"], "ends": beside.ends([p for q in o.get("painted", [o]) for k in ("triangles", "lines") for t in q.get(k, ()) for p in t]), "packed": pickle.dumps(o)}
    if drawn is not None:
        drawn.fold(out["packed"])
        _sent[key] = drawn, o["told"], out
    return out


def _built(path, plan=""):
    S = solid.scene(path, plan=plan) if plan else _worked(*_as_kept(path))
    return SimpleNamespace(site={"name": S.site.get("name")}, plans=S.plans), [_packed(o) for o in model.each_part(S)], _hides(S.site, S)  # the first: what `model.glb` asks of a scene, which does not go from one process to another


def _key(path, plan):
    return f"{path}?{plan}" if plan else path


def built(h, plan=""):
    """The 3D: what its file needs, and of each part what is told of it, the corners of its box, and the rest as bytes: these take ten times
    less room, and only who paints or searches needs what is in them. Then what `_hiding` takes. Some seconds after a change, then kept."""
    survey, key, of = Path(photos.folder(h.path_of_site), "heights.json"), _key(h.path_of_site, plan), solid.plans(h.path_of_site).get(plan)
    with h.making:
        if _made.get(key, (None,))[0] != (now := (h.version(), survey.exists() and survey.stat().st_mtime_ns, of and os.stat(of).st_mtime_ns)):
            of_file, parts, hides = share.run(h.workers, _built, h.path_of_site, plan, apart=h.path_of_site)
            known = {o["packed"]: o["packed"] for kept in list(_made.values()) for o in kept[2]}  # a copy of the plan is nearly the same: kept once
            for o in parts:
                o["packed"] = known.get(o["packed"], o["packed"])
            beside._keep(_made, key, (now, of_file, parts, hides))
        return _made[key][1:]


def whole(h):
    """What `glb` asks for."""
    of_file, parts, _ = built(h)
    return of_file, [o["packed"] for o in parts]


def glb(of_file, data):
    return model.glb(of_file, [pickle.loads(b) for b in data])


def forget(path):
    """What is kept in memory of a plan that is no more."""
    for kept in (_made, _told, beside._packed, beside._held):
        for k in [k for k in kept if k == path or k.startswith(path + "?")]:
            del kept[k]


def known(h, i):
    """What is known of a thing, for who touches it on the page."""
    if all(e["id"] != i for e in _site(h)["elements"]):
        raise ValueError("no such thing")
    alike, none = _state(h)
    return {**next((o["told"] for o in built(h)[1] if o["told"].get("id") == i), {}), "checked": "alike" if i in alike else "no_photo" if i in none else "left"}


def _framed(P, g, ends):
    """A thing, told by the corners of the box that holds what is drawn of it, in every photo where some of it may be, those that show it
    whole and unhidden first, one of each side before the others: [(photo, the middle of the part that holds it, how wide that is)]."""
    out = []
    for c in P:
        if not photos.laid(c) or c.get("view") == "above":
            continue
        eye, (W, H) = photos.eye(c), c["image"]
        if all(eye._ahead(*p)[0] < .05 for p in ends):
            continue
        L = [eye.project(*p) for p in ends]
        (x0, x1), (y0, y1) = ((0, W), (0, H)) if None in L else ((min(v), max(v)) for v in zip(*L))  # a part of it behind the lens: it may be anywhere
        if x1 <= 0 or y1 <= 0 or x0 >= W or y0 >= H:
            continue
        x0, x1, y0, y1 = max(0, x0), min(W, x1), max(0, y0), min(H, y1)
        whole = sum(bool(q) and 0 < q[0] < W and 0 < q[1] < H and not g.hides(c, *p) for p, q in zip(ends, L))
        x, y = (sum(v) / len(v) for v in list(zip(*ends))[:2])
        out.append((whole ** 2 * min(max(x1 - x0, y1 - y0), WIDE / 2), math.atan2(c["y"] - y, c["x"] - x) // (math.pi / 4),  # half of the picture is the photo: closer tells no more
                    (c["name"], ((x0 + x1) / 2, (y0 + y1) / 2), max(1.2 * (x1 - x0), 1.2 * (y1 - y0) * W / H, W / 12))))
    out.sort(key=lambda q: -q[0])
    sides = [q[1] for q in out]
    return [out[i][2] for i in sorted(range(len(out)), key=lambda i: (out[i][0] < out[0][0] / 4, sides[:i].count(sides[i]), i))]


def _less(names):
    """Written on the picture itself: who is only shown that one would take what is left out for missing."""
    return f", without {', '.join(n if len(n) < 18 else n[:15] + '...' for n in names[:2])}" + (f" and {len(names) - 2} more" if len(names) > 2 else "") if names else ""


def _all_sides(h, b):
    """A thing where it stands on the plan, from all around: what a photo does not show, such as a gap under it, is seen there."""
    e, parts = _which(_site(h), b["around"]), built(h)[1]
    P = [p for o in parts if o["told"].get("id") == e["id"] for p in o["ends"]]
    if not P:
        raise ValueError(f"{e['name']}: nothing of it is drawn in 3D")
    out = [_which(_site(h), n) for n in b.get("without", [])]
    draw = beside.painter(_key(h.path_of_site, ""), parts, h.workers, {e["id"] for e in out})
    ways, size, fills = ON_PLAN, 390, .6
    if q := b.get("seen_from"):
        ways, size = ((f"{q['turn_deg']:g} deg around, {q['up_deg']:g} deg up", q["turn_deg"], q["up_deg"]),), 1000
        if wide := q.get("wide_m"):
            c = [(min(v) + max(v)) / 2 for v in zip(*P)]
            P, fills = [[v + d * wide / 2 * (i == k) for k, v in enumerate(c)] for i in range(3) for d in (-1, 1)], 1
    waits = [(said, draw(*_around(P, size, *way, away=4, fills=fills))) for said, *way in ways]
    got = [(said, wait()) for said, wait in waits]
    hidden = [said for said, (_, _, count) in got if count.get(e["id"], 0) < PLAIN]
    return [{"around": e["name"], "seen_from": [said for said, _ in got], **({"hidden_from": hidden, "then": "what stands before it can be left out: `without`"} if hidden else {})},
            _sheet([(said + _less([e["name"] for e in out]), Image.frombytes("RGB", made, data).resize((size, size), Image.LANCZOS)) for said, (made, data, _) in got], size, 3)]


def _colours(photo, drawn, part, box):
    """The mean colour of a part of a photo, that of the 3D there, and in words how the second differs. `box`: what `drawn` shows of the photo."""
    k, sky = drawn.width / box[2], bytes(beside.SKY)
    x, y = (part[0] - box[0]) * k, (part[1] - box[1]) * k
    raw = drawn.crop((int(x), int(y), max(int(x) + 1, min(drawn.width, math.ceil(x + part[2] * k))), max(int(y) + 1, min(drawn.height, math.ceil(y + part[3] * k))))).tobytes()
    there = b"".join(p for i in range(0, len(raw), 3) if (p := raw[i:i + 3]) != sky)
    a, mixed = _mean(photo, part)
    out = {"of": [round(v, 1) for v in part], "photo": _hex(a), **({"mixed": VERY_MIXED} if mixed else {})}
    if not there:
        return {**out, "3d": None, "why": "nothing is drawn there"}
    n = len(there) // 3
    b, mixed = _mean(Image.frombytes("RGB", (n, 1), there), (0, 0, n, 1))
    light, warm = (f(b) - f(a) for f in (lambda c: .2126 * c[0] + .7152 * c[1] + .0722 * c[2], lambda c: 100 * (c[0] - c[2]) / max(60, c[0] + c[2])))
    return {**out, "3d": _hex(b), **({"3d_mixed": VERY_MIXED} if mixed else {}), **({"3d_empty": f"{100 - 300 * n / len(raw):.0f} % of that part, not counted in its colour"} if 3 * n < len(raw) else {}),
            "the_3d_is": f"{'lighter' if light > 8 else 'darker' if light < -8 else 'as light'} ({light:+.0f} of 255), {'warmer' if warm > 4 else 'colder' if warm < -4 else 'as warm'} ({warm:+.0f} of 100)",
            "beware": "the colour of the 3D already has its light or shade in it, that of the photo the light of that day: neither is to be copied as it is into `colour`; compare several places, in the sun and in the shade"}


def _outlined(both, size, data, box, k):
    """The 3D of one thing alone, traced on the photo: the part of the photo it takes, [left, top, right, bottom] in pixels of the picture made, and how many it has."""
    apart = ImageChops.difference(Image.frombytes("RGB", size, data), Image.new("RGB", size, beside.SKY)).split()
    mask = ImageChops.lighter(ImageChops.lighter(*apart[:2]), apart[2]).point(lambda v: 255 * (v > 0))
    if there := mask.getbbox():
        line = ImageChops.difference(mask, mask.filter(ImageFilter.MinFilter(3))).resize((k, both.height), Image.BOX).point(lambda v: 255 * (v > 0))
        both.paste((255, 0, 255), (0, 0), line)
    return there, mask.histogram()[255]


def _gaps(there, read, box, size, m_px):
    """How far the 3D of a thing is from what was read of it in the photo, side by side, in words. `m_px`: metres for a pixel of the photo, where it stands."""
    k = box[2] / size[0]
    left, top, right, low = (box[i % 2] + v * k for i, v in enumerate(there))
    l, t, w, high = read
    cut = {n for n, v, edge, more in (("left", there[0], 0, box[0] > 1), ("top", there[1], 0, box[1] > 1), ("right", there[2], size[0], True), ("bottom", there[3], size[1], True)) if v == edge and more}

    def said(d, more, less, of=None):
        if abs(d) < 2 * k:
            return "the same"
        return f"{abs(d):.0f} px {more if d > 0 else less}" + (f" ({100 * d / of:+.0f} %)" if of else "") + f", about {100 * abs(d) * m_px:.0f} cm"
    return {"the_3d_is": {n: f"goes out of this picture: take `wide` larger" if of & cut else v for n, of, v in (
                ("width", {"left", "right"}, said(right - left - w, "wider", "narrower", w)), ("height", {"top", "bottom"}, said(low - top - high, "taller", "shorter", high)),
                ("left_side", {"left"}, said(left - l, "too far right", "too far left")), ("right_side", {"right"}, said(right - l - w, "too far right", "too far left")),
                ("top", {"top"}, said(top - t, "too low", "too high")), ("bottom", {"bottom"}, said(low - t - high, "too low", "too high")))}, "told_to_px": math.ceil(2 * k)}


def _seen_now(h, prints, saw, keep):
    """Keeps what pictures of `beside` showed an AI (`saw`), and what is known of things beside their photos (`keep`)."""
    if saw:
        with h.lock:
            kept = _shown(h)
            known = {i: o for i, o in kept.get(h.who or "", {}).items() if prints.get(i) == _seen_as(o)}
            kept[h.who or ""] = {**known, **{i: _more(known[i], o) if isinstance(known.get(i), dict) else o for i, o in saw.items()}}
            sitefile.write(os.path.join(photos.folder(h.path_of_site), "shown.json"), json.dumps(kept))
    if keep:
        with h.lock:
            kept = {**{i: o for i, o in _alike(h).items() if i in prints}, **{i: {"print": prints[i], "who": h.who, **o} for i, o in keep.items() if i in prints}}
            path = os.path.join(photos.folder(h.path_of_site), "alike.json")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            sitefile.write(path, json.dumps(kept))


def _shot(photo, box, n, print_, close):
    return {"print": print_, "seen": [photo, [round(box[0] + box[2] / 2), round(box[1] + box[3] / 2)], round(box[2]), n], **({"close": True} if close else {})}


def saw(h, shots, nowhere):
    """The same, of pictures made elsewhere: each its photo and its part, how many pixels of each thing, and the one it was made for."""
    prints, was, P, new, keep, looked = _prints(h), _alike(h), {c["id"]: c for c in photos.load(h.path_of_site)}, {}, {}, []
    for q in shots:
        if not (c := P.get(q["photo"])):
            continue
        box = q["box"]
        looked.append((c, box))
        for i, n in q["count"].items():
            if i in prints:
                o = _shot(c["name"], box, n, prints[i], i == q["of"])
                new[i] = _more(new.get(i, o), o)
                if "unseen" in was.get(i, {}):
                    keep.setdefault(i, {"in": [c["name"], [box[0] + box[2] / 2, box[1] + box[3] / 2], box[2], sorted(q["without"])]})
    done = set().union(*_state(h))
    keep.update({i: {"unseen": _laid(h)} for i in nowhere if i not in done})
    compared.keep(h, looked)
    _seen_now(h, prints, new, keep)


def _beside(h, b):
    from . import ai
    if Image is None:
        raise ValueError(PILLOW)
    if b.get("around"):
        if set(b) - {"around", "seen_from", "without", "who"}:
            raise ValueError("around goes alone, or with seen_from and without: it shows the 3D of the plan from all sides, beside no photo")
        return _all_sides(h, b)
    if "seen_from" in b:
        raise ValueError("seen_from goes with around: the thing to look at")
    if {"colour_of", "view"} & set(b):
        b = _swatch(h, b)
    if {"centre", "wide"} & set(b) and not b.get("photo"):
        raise ValueError("centre and wide are of a photo: give photo too; things frames each thing by itself")
    if "off_subject" in b and (b.get("plan") or not {"photo", "centre", "wide"} <= set(b)):
        raise ValueError("off_subject goes with photo, centre and wide: the part of the photo it is said of")
    if b.get("views") and set(b) - {"views", "without", "alike", "plan", "who"}:
        raise ValueError("views go alone, or with without, alike and plan: each holds its photo, centre and wide")
    shots = b.get("views") or ([b] if b.get("photo") else [])
    if b.get("outline") and not b.get("photo"):
        raise ValueError("outline goes with photo: the one in which the thing is traced, and in which its box was read")
    if plan := b.get("plan", ""):
        if plan not in (others := solid.plans(h.path_of_site)):
            raise ValueError(f"no other plan is called {plan}: there is {', '.join(others) or 'none'}")
        if b.get("alike") or not (b.get("things") or shots):
            raise ValueError("another plan is looked at only: give things or photo; alike is said of the plan itself")
        s = sitefile.load(others[plan])
        prints = {e["id"]: "" for e in s["elements"] if e["look"] != "invisible"}
    else:
        s, prints = _site(h), _prints(h)
    E, zones, keep = {e["id"]: e for e in s["elements"]}, ai._zoned(h), {}
    zone = zones.get(h.who)
    if b.get("alike") and zones and h.who not in zones:
        raise ValueError("only an AI that has a zone says what looks like its photo: give `who`, or ask for a zone (zones); nothing was kept")
    mine, had, saw = lambda e: of_zone(zone, e, s), _shown(h).get(h.who or "", {}) if b.get("alike") else {}, {}
    small, seen_in = [], {}  # said alike: too small even in the picture made for it, and the photos that showed each

    def like(name):
        e = _which(s, name)
        if not mine(e):
            raise ValueError(f"{e['name']}: {_past(h, zone, e) or 'not all in the zone of ' + h.who}; nothing was kept")
        if e.get("note", {}).get("is") == "again":
            raise ValueError(f"{e['name']}: its note says it is to be made again: take the note off first (draw, note none); nothing was kept")
        if e["id"] not in prints or _seen_as(had.get(e["id"])) != prints[e["id"]]:
            raise ValueError(f"{e['name']}: no picture has shown it to you since it was last changed: look at it with beside first; nothing was kept")
        if isinstance(o := had[e["id"]], dict):
            if o["seen"][3] < LARGE and not o.get("close"):
                raise ValueError(f"{e['name']}: only seen small, in a picture of something larger: look at it with beside, things: [its name], which comes as close as it can, from several sides; nothing was kept")
            keep[e["id"]] = {"seen": o["seen"]}
            seen_in[e["name"]] = o.get("photos", o["seen"][:1])
            small.extend([e["name"]] if o["seen"][3] < LARGE else [])
        else:  # shown by an older version
            keep[e["id"]] = {}
    refused = _each(b.get("alike", []), str, like, "nothing was kept")
    out, bare, asked, was, P = [], [], [_which(s, n) for n in b.get("things", [])], {} if plan else _alike(h), photos.load(h.path_of_site)
    done = {*keep}.union(*_state(h))
    if not asked and not shots and not keep:
        asked = [e for e in s["elements"] if e["id"] in prints and e["id"] not in done and mine(e)][:4]
    if asked or shots:
        _, parts, hides = built(h, plan)
        left_out = {_which(s, n)["id"] for n in b.get("without", [])}
        unsure = {o["told"].get("id") for o in parts if o["told"].get("state") in ("doubtful", "missing")}
        solid_there = {o["told"].get("id") for o in parts if o["ends"]} - left_out

        looked = []  # each photo shown, and the part of it

        def drawn(name, uv, w, out, only=None):
            """The 3D from where a photo was taken, asked for: without the things `out`."""
            c = ai._find(P, name, "photo")
            if not photos.laid(c) or c.get("view") == "above":
                raise ValueError(f"{name} is not a placed photo taken from the ground" + ("; above with `plan` puts what is drawn beside it" if c.get("view") == "above" else ""))
            (u, v), (W, H) = uv, c["image"]
            w = max(40, min(W, w))
            box = max(0, min(W - w, u - w / 2)), max(0, min(H - w * H / W, v - w * H / W / 2)), w, w * H / W
            return c, box, out, beside.painter(_key(h.path_of_site, plan), parts, h.workers, set(out))(c, box, only)

        def show(c, box, without, wait, of=None, part=None, traced=()):
            """A photo beside the 3D. Nothing when the thing it is made for is hidden there."""
            name, (size, data, count) = c["name"], wait()
            shows = [i for i, n in sorted(count.items(), key=lambda q: -q[1]) if n >= PLAIN and i in prints]
            if of and of not in shows:
                return False
            both, k = Image.new("RGB", (WIDE, round(WIDE / 2 * size[1] / size[0]))), WIDE // 2
            photo, in_3d = _open(h, c), Image.frombytes("RGB", size, data)
            both.paste(_part(photo, box, k)[0].resize((k, both.height)), (0, 0))
            both.paste(in_3d.resize((k, both.height)), (k, 0))
            if part:
                for left, y, w, hi in [(q[0] + side, *q[1:]) for one in part for q in [[(v - o) * k / box[2] for v, o in zip(one, (*box[:2], 0, 0))]] for side in (0, k)]:
                    ImageDraw.Draw(both).rectangle((left, y, left + w, y + hi), outline=(255, 255, 0), width=2)
            gaps = []
            for e, read, alone in traced:
                there, many = _outlined(both, size, alone()[1], box, k)
                ends = [p for o in parts if o["told"].get("id") == e["id"] for p in o["ends"]]
                eye = photos.eye(c)
                m_px = max(0, eye._ahead(*(sum(v) / len(v) for v in zip(*ends)))[0]) / eye.focal
                behind = 1 - count.get(e["id"], 0) / max(1, many)
                gaps.append({"thing": e["name"], **({"3d": "not in this part of the photo"} if not there else {
                    "3d_box": [round(box[0] + there[0] * box[2] / size[0]), round(box[1] + there[1] * box[2] / size[0]), round((there[2] - there[0]) * box[2] / size[0]), round((there[3] - there[1]) * box[2] / size[0])],
                    **({"hidden": f"{100 * behind:.0f} % of it is behind something else in the 3D: the line goes round all of it, judge the sides that the photo shows"} if behind > .1 else {}), **(_gaps(there, read, box, size, m_px) if read else {})})})
                if read and there:
                    ImageDraw.Draw(both).rectangle([(v - o) * k / box[2] for v, o in zip((read[0], read[1], read[0] + read[2], read[1] + read[3]), (*box[:2], *box[:2]))], outline=(255, 255, 0))
            _write(ImageDraw.Draw(both), (6, 4), name, (255, 255, 255), 14)
            _write(ImageDraw.Draw(both), (k + 6, 4), "3D" + _less([E[i]["name"] for i in sorted(without) if i in E]), (255, 255, 255), 14)
            if not plan:  # what is said of the plan itself is of its own pictures
                for i in shows:
                    o = _shot(name, box, count[i], prints[i], i == of)
                    saw[i] = _more(saw.get(i, o), o)
            for i in shows:  # told to be in no photo, for what hides it: without that, or closer, this one shows it all the same
                if "unseen" in was.get(i, {}):
                    keep.setdefault(i, {"in": [name, [box[0] + box[2] / 2, box[1] + box[3] / 2], box[2], sorted(without)]})
            h.looked(c, "/api/photo/" + c["id"], box[:3])
            looked.append((c, box))
            paler = [E[i]["name"] for i in shows if i in unsure]
            out.extend([{"photo": name, "shows": [E[i]["name"] for i in shows], **({"only_small_here": small} if (small := [E[i]["name"] for i in shows if count[i] < LARGE]) else {}), **({"colour": L[0] if len(L := [_colours(photo, in_3d, one, box) for one in part]) == 1 else L} if part else {}), **({"outline": gaps, "beware": "several things off by the same shift: it is the place of the photo, not theirs"} if gaps else {}), **({"paler_in_the_page": paler, "why": "their height is not sure: settle it with heights and raise, and leave their colour as it is"} if paler else {}), **({"without": [E[i]["name"] for i in sorted(without) if i in E]} if without else {})}, _picture(both)])
            return True

        def shown_by(e, sides, got):
            """Those that may show a thing, looked at roughly: a whole picture of each photo where it is hidden would take most of the time."""
            n = 0
            for i, o in enumerate(sides):
                if i >= 8 and (n or e is not asked[0] and time.monotonic() > late):
                    short.add(e["id"])  # all of them are looked at before a thing is said to be in none: when that takes long, one thing for each call
                    return
                if i == len(got):
                    got += [drawn(*o, e["id"]) for o in sides[i:i + enough]]
                if got[i][3]()[2].get(e["id"], 0) >= PLAIN / 2:
                    n += 1
                    yield o
        late, short = time.monotonic() + .8 * getattr(h, "within", 50), set()  # the rest is for the pictures
        enough, L, g = 3 if len(asked) < 2 else 2, [], _hiding(h.workers, hides) if asked else None
        for e in asked:
            if e["id"] not in solid_there:
                bare.append(e["name"])
                continue
            sides = [(*o, left_out) for o in _framed(P, g, [p for o in parts if o["told"].get("id") == e["id"] for p in o["ends"]])]
            if (o := was.get(e["id"], {})).get("print") == prints.get(e["id"]) and "in" in o and any(c["name"] == o["in"][0] for c in P):
                sides.insert(0, (*o["in"][:3], left_out.union(*o["in"][3:])))
            L.append((e, shown_by(e, sides, [drawn(*o, e["id"]) for o in sides[:enough]])))
        L = [(e, may, [drawn(*o) for o in itertools.islice(may, enough)]) for e, may in L]  # drawn together, by all the processes there are
        for e, may, got in L:
            n = 0
            for o in itertools.chain(got, (drawn(*o) for o in may)):
                n += show(*o, e["id"])
                if n == enough:
                    break
            if not n and not left_out and not plan and e["id"] not in done and e["id"] not in short:  # what was found alike stays so
                keep[e["id"]] = {"unseen": _laid(h)}
        ats = [(c["name"], ai._middle_of(q, c["name"], *c["image"]), float(q.get("wide") or c["image"][0])) for q in shots for c in [ai._find(P, q["photo"], "photo")]]
        for at, wait in [(at, drawn(*at, left_out)) for at in ats]:  # asked for together: all the processes there are work at them
            every, traced = {o["told"].get("id") for o in parts}, []
            for q in b.get("outline", []):
                e = _which(s, q["thing"])
                if e["id"] not in solid_there:
                    raise ValueError(f"{e['name']}: nothing of it is drawn in 3D")
                if q.get("box") and min(q["box"][2:]) <= 0:
                    raise ValueError(f"{e['name']}: box is [left, top, width, height], in pixels of the full photo")
                traced.append((e, q.get("box"), drawn(*at, every - {e["id"]})[3]))
            show(*wait, part=b.get("colour_of"), traced=traced)
            if "off_subject" in b:
                compared.keep(h, looked[-1:], b["off_subject"])
        if not plan:
            compared.keep(h, looked)
    _seen_now(h, prints, saw, keep)
    if plan:
        return [{"plan": plan, **({"no_height_yet": bare} if bare else {}), **(out[0] if out else {})}, *out[1:]]
    now, none = to_check(h, mine), _state(h)[1]
    coming = [] if b.get("things") or shots else now["left_to_check"][:12]  # who asked for something else need not read it again: status has the whole list
    shared = {i: E[i]["name"] for i in coming if i in E}
    told = {**refused, **({"kept_but_seen_small": small, "then": "small even in the picture made for them: a photo taken nearer would tell more"} if small else {}), **({"kept_seen_in": seen_in, "beware": "a side no photo listed here shows was not checked"} if seen_in else {}),
            "drawn": now["drawn"], "like_their_photo": now["like_their_photo"], "in_no_photo": [e["name"] for e in asked if e["id"] in none], "left_to_check": len(now["left_to_check"]), **({"next": coming} if coming else {}), **({"next_of_one_name": shared} if shared else {}), **({"no_height_yet": bare} if bare else {})}
    return [{**told, **(out[0] if out else {})}, *out[1:]]


def top_at(S, i, x, y):
    """How high the top of a thing is right at a place, or None where nothing of it is."""
    T = [t for thing in S.things if thing["id"] == i for q in model.painting(shapes.dressed(S, thing), thing) for t in q["triangles"]]
    return max((model._on(t, x, y) for t in T if abs((t[1][0] - t[0][0]) * (t[2][1] - t[0][1]) - (t[1][1] - t[0][1]) * (t[2][0] - t[0][0])) > 1e-9 and min(model._shares(t, x, y)) >= -1e-9), default=None)


def placed(h, ids):
    """What an AI is shown of the objects it just gave a model: each in 3D, and over the photos. What has no height yet is said."""
    if not ids or Image is None:
        return {}, []
    told, seen, sheets = share.run(h.workers, _stood, h.path_of_site, ids, apart=h.path_of_site)
    return told, ([_sheet(seen, 300, 4)] if seen else []) + [_viewed(h, *o)[1] for o in sheets]


def _stood(path, ids):
    """What `placed` shows, before it is put together: what is said, each thing in 3D by its name, and the pictures over the photos."""
    h = SimpleNamespace(path_of_site=path, workers=1)
    s, S = _site(h), _scene(h)
    drawn, seen, pictures, low, coloured = _over(h, s, S) if S.photos else None, [], [], [], {}
    for i in ids:
        same = [t for t in S.things if t["id"] == i]
        F = [f for t in same for f in shapes.dressed(S, t)]
        e = next(e for e in s["elements"] if e["id"] == i)
        if F and "colour" in e and len(all_ := {look for *_, look in F}) > 1:
            said = lambda l: m["name"] if (m := materials.read(l)) else l
            main = model.main_looks(F, same[0]["own_look"] or e["look"])
            coloured[e["name"]] = {"given_to": sorted(map(said, main)), "as_in_the_model": sorted(map(said, all_ - main))}
        if not F:
            low.append(next(e["name"] for e in s["elements"] if e["id"] == i))
            continue
        seen.append((same[0]["name"], _seen(model._coloured(F, same[0]["own_look"] or e["look"], e.get("colour"), materials.told(s, e.get("material"))), 300, 30, 25)))
        pictures += drawn(same) if drawn and len(pictures) < SHOWN else []
    return {**({"no_height_yet": low, "then": "raise tells how tall they are: they stand in 3D from then on"} if low else {}), **({"water": water} if (water := {t["name"]: S.water[t["id"]] for t in S.things if t["id"] in ids and t["id"] in S.water}) else {}), **({"colour": coloured} if coloured else {})}, seen[:12], pictures


def _raise(h, b):
    s, P, told = _site(h), photos.load(h.path_of_site), []
    with h.lock:
        kept, zone = solid.load(h.path_of_site), _zoned(h).get(h.who)

        def one(q):
            nonlocal kept
            before, n = kept, len(told)
            try:
                put(q)
                if e := solid.errors(kept):
                    raise ValueError("; ".join(e))
            except ValueError:
                kept = before
                del told[n:]
                raise

        def put(q):
            nonlocal kept
            e = _which(s, q["thing"])
            slab = e["does"] not in solid.STANDS
            told_ = {*q, *(c.get("what") for c in q.get("clicks", []))} - {"thing", "plan", "flat", "only", "remove"}
            if slab and e["look"] in solid.NO_SLAB and (e["look"] != "water" or told_ - {"deep_m", "bed_m", "bed_look", "bed_colour"}):
                raise ValueError(f"{e['name']} is a ground of {e['look']}: it lies as the ground does and takes no level of its own; nothing was kept")
            if slab and e["look"] != "water" and (more := told_ - {"clicks", "top", "height_m", "heights_at", "sure_m", "look", "edge_colour", "add", "carries"}):
                raise ValueError(f"{e['name']} is a ground: it takes clicks on its top, height_m or heights_at, carries, look and edge_colour for its edge, flat to lie as the ground does again, not {', '.join(sorted(more))}; nothing was kept")
            if far := _past(h, zone, e):
                raise ValueError(f"{e['name']}: {far}; nothing was kept")
            who, part, plan = e["name"], q.get("part", ""), q.get("plan")
            old = next((o for o in kept if o["id"] == e["id"] and o.get("part", "") == part and o.get("plan") == plan), None)
            kept = [o for o in kept if o is not old]
            told.append((e["id"], part))
            if q.get("remove"):
                if part and not old:
                    raise ValueError(f"{who}: no part {part} of it was told{f' for the plan {plan}' if plan else ''}; it has {', '.join(o['part'] for o in kept if o['id'] == e['id'] and o.get('part') and o.get('plan') == plan) or 'none'}; nothing was kept")
                if not part and not slab and _scene(h, []).of_marks(e):  # or else what its marks tell would come back
                    kept.append({"id": e["id"], "form": "flat", "reads": []})
                return
            if {"bricks", "joint"} & set(q):
                q = {"look": "brick", **q}
            was = {} if q.get("only") else old or {}
            if (stuff := q.get("cover_material", "none")) != "none" and stuff not in (known := s.get("materials", {})):
                raise ValueError(f"{who}: {no_material(h, stuff, known)}; nothing was kept")
            if stuff != "none" and "cover_colour" not in q or "cover" in q and stuff == "none":  # as for walls: another material has its own colour, another cover is no longer of it
                was = {k: v for k, v in was.items() if k != ("cover_colour" if stuff != "none" else "cover_material")}
            shape = old.get("shape") if old else None
            if {"wide_m", "points"} & set(q):
                if not part:
                    raise ValueError(f"{who}: wide_m and points are of something carried: give its part; draw changes the thing itself; nothing was kept")
                x, y = (sum(v) / len(v) for v in zip(*solid.outline(e["shape"])))
                shape = {"form": "points", "points": q["points"]} if "points" in q else {"form": "ellipse", "x": x, "y": y, "length_m": q["wide_m"], "width_m": q["wide_m"], "angle_deg": 0}
            ring = solid.outline(e["shape"])
            if lost := [b for b in q.get("bars", []) if near([*ring, ring[0]], *b) > shapes.BAR_M]:
                raise ValueError(f"{who}: the bars at {lost} are on none of its walls; nothing was kept")
            if q.get("bars") and not (q.get("glass", was.get("glass")) or q.get("look", was.get("look", e["look"])) == "glass" or "glass" in (q.get("cover", was.get("cover")), e.get("roof", {}).get("cover"))):
                raise ValueError(f"{who}: bars are of a building with walls of glass, and its walls are not; those of a window are told by the `panes` of its clicks; nothing was kept")
            if "carries" in q:
                if not slab:
                    raise ValueError(f"{who}: carries is of a ground with a level; nothing was kept")
                L = [_which(s, n) for n in q["carries"]]
                if out := [o["name"] for o in L if o["does"] not in solid.STANDS or not model._over(*(tuple(map(tuple, P)) for P in (solid.outline(o["shape"]), ring)), o["does"] == "line")]:
                    raise ValueError(f"{who}: {', '.join(out)} does not stand over any part of it; nothing was kept")
                if far := next((far for o in L if (far := _past(h, zone, o))), None):
                    raise ValueError(f"{who}: carries: {far}; nothing was kept")
                q = {**q, "carries": [o["id"] for o in L]}
            if bad := [k for k in ("height_m", "under_m") if k in q and not 0 <= q[k] <= solid.TALLEST]:
                raise ValueError(f"{who}: {' and '.join(bad)} is counted from the ground, 0 to {solid.TALLEST} metres; nothing was kept")
            reads = [_in_tile(h, c, P, who) for c in q.get("clicks", [])]
            reads += [{"what": w, "metres": q[k], **({"sure_m": q["sure_m"]} if "sure_m" in q else {})} for k, w in (("height_m", "high" if q.get("form", was.get("form")) in ("lean", "gable", "hip") else "top"), ("under_m", "under")) if k in q]
            if "heights_at" in q:
                if not slab:
                    raise ValueError(f"{who}: heights_at is of a ground (a slab, a terrace); a sloping top is told by its form and low and high; nothing was kept")
                if {"height_m", "clicks"} & set(q) or q.get("flat"):
                    raise ValueError(f"{who}: heights_at tells its whole top: give it without height_m, clicks or flat; nothing was kept")
                if far := [p[:2] for p in q["heights_at"] if near([*ring, ring[0]], *p[:2]) > solid.ASIDE]:
                    raise ValueError(f"{who}: {far} are not on its edge; nothing was kept")
                if not solid._plane(q["heights_at"]):
                    raise ValueError(f"{who}: heights_at needs three places or more, not on one line: they tell which way it slopes; nothing was kept")
                reads = [{"what": "top", "metres": z, "at": [x, y], **({"sure_m": q["sure_m"]} if "sure_m" in q else {})} for x, y, z in q["heights_at"]]
            if not reads and not q.get("flat") and not (was and {"ridge", "form", "wide_m", "points", *solid.FLAGS, *solid.LOOKS} & set(q)):
                raise ValueError(f"{who}: clicks, height_m, flat or remove is needed; nothing was kept")
            if q.get("carries") and not reads and not was.get("reads"):
                raise ValueError(f"{who} lies as the ground does: give it a level too, height_m, heights_at or clicks; nothing was kept")
            if q.get("add"):  # what its marks already told counts as read
                reads = (old.get("reads", []) if old else [] if part or slab else _scene(h, []).of_marks(e)) + reads
            hole = lambda r: r["what"] in solid.OPENINGS
            if reads and not q.get("add") and not q.get("only"):  # what is given replaces what was told of the same: the underside alone leaves the top
                new, before, tops = {r["what"] for r in reads}, was.get("reads", []), {"top", "low", "high"}
                if new & {"under", "foot"} and not new & tops and not part and not slab and was.get("reads") != [] and all(hole(r) for r in before):
                    before = [*before, *_scene(h, []).of_marks(e)]  # what its marks tell counts too
                gone = tops if new & tops and "round" in (q.get("form"), was.get("form")) else {"top"} if new & {"low", "high"} else {"low", "high"} if "top" in new else set()  # flat or sloping, not both
                reads = [r for r in before if (not new & set(solid.OPENINGS) if hole(r) else r["what"] not in new | gone)] + reads
            up = lambda *K: [r["metres"] for r in reads if r["what"] in K and "metres" in r]
            if (top := up("top", "high")) and any(v > max(top) for v in up("under")):
                raise ValueError(f"{who}: its underside, {max(up('under')):g} m, is above its top, {max(top):g} m; nothing was kept")
            had, sloping = was.get("form"), bool({"low", "high"} & {r["what"] for r in reads})
            form = q.get("form") or (had if had and (not reads or sloping == (had not in ("flat", "round"))) else "round" if part == "crown" else "flat")
            if sloping and form == "flat":
                raise ValueError(f"{who}: low and high are of a sloping top: give its form too; nothing was kept")
            need = {"flat": {"top"}, "round": {"top", "high", "under", "sides"}}.get(form, {"low", "high"})
            if {r["what"] for r in reads} - {"foot", *solid.OPENINGS} and not need & {r["what"] for r in reads} and form != "flat":
                raise ValueError(f"{who}: {form} is told by {' and '.join(sorted(need))}; nothing was kept")
            kept.append({"id": e["id"], **({"part": part} if part else {}), **({"plan": plan} if plan else {}), **{k: v for k in solid.LOOKS if (v := q.get(k, was.get(k))) not in (None, "none")}, **({"shape": shape} if shape else {}), **{k: True for k in solid.FLAGS if q.get(k, k in was)}, **({"flat": True} if q.get("flat", was.get("flat") and not reads and "form" not in q) else {"form": form, **({"ridge": r} if (r := q.get("ridge") or was.get("ridge")) else {}), "reads": reads or was.get("reads", [])})})
        refused = _each(b["things"], lambda q: q["thing"], one, "nothing was kept")
        asked = share.run(h.workers, _tried, h.path_of_site, kept, apart=h.path_of_site)  # first: what cannot be worked out is not kept
        solid.save(h.path_of_site, kept)

    def answer():  # once the heights are written and the plan given back to the others
        out, sheets = share.run(h.workers, _raised, asked, told, refused, apart=h.path_of_site)
        return [out, *(_viewed(h, *o)[1] for o in sheets)]
    return answer


def _raised(asked, told, refused):
    """What `raise` answers, its pictures without their numbers. `asked`: the scene, as `_tried` said it."""
    S, h, pictures, out, bare = _named(_worked(*asked)), SimpleNamespace(path_of_site=asked[0], workers=1), [], [], []
    s = S.site
    drawn = _over(h, s, S)
    for i in dict.fromkeys(k for k, _ in told):
        same = [t for t in S.things if t["id"] == i]
        out += [_said(S, t) for t in same] or [q for q in [_level(s, S, i)] if q]
        same = same or _slab(s, S, i)
        if Image is None or not any("edge" in t or S.faces(t) for t in same):
            continue
        if len(pictures) >= 10:
            bare.append(same[0]["name"])
            continue
        pictures += drawn(same) or (drawn([{k: v for k, v in t.items() if k != "steps"} for t in same]) if "steps" in same[0] else [])  # no photo may show its high side
    left = _todo(S)
    return {**refused, "things": out, "left": len([t for t in left if t["state"] == "missing"]), "doubtful": _some([f"{t['name']} {t['part']}".strip() for t in left if t["state"] == "doubtful"]), **({"not_pictured": bare} if bare else {}), "then": ("compare the pink lines with the photos, the last one of each picture was not clicked in; then heights" if pictures else "beside shows a ground next to the photos; heights") + " shows what is left"}, pictures
