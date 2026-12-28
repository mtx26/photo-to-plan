"""The two tools of an AI for the heights: `heights` shows what is left to read, each thing in the photos that tell it best, and
`raise` takes the clicks and draws the result over the photos, to be judged at once. The geometry is in `solid`."""
import math
import re

from . import model, photos, shapes, solid
from . import site as sitefile
from .ai import BLUE, GREEN, ORANGE, PILLOW, PINK, WIDE, Image, _cross, _drawn, _find, _in_photo, _list, _open, _part, _picture, _site, _some, _tool, _with, _write, number, text, texts, two, yes
from .ground import Ground

if Image:
    from PIL import ImageDraw

FAINT = (190, 120, 160)  # what is behind
SHOWN = 6  # things shown at once
# How tall a thing of each kind may be, only to choose and frame the photo its height is looked for in. Never kept as a height.
LOOKED = {"covered": 3, "closed": 2.2, "line": 1.6, "go_around": 1.1, "movable": 1.6}
SLENDER = 5  # a trunk, with its leaves, or a tall post
ORDER = ("enclosed", "covered", "line", "closed", "go_around", "movable")

TOOLS = {
    "heights": _tool("For the plan in 3D, once it is drawn: which things have a height, which are doubtful and why, which have none, and pictures of the most useful ones to do now: each thing in the two placed photos that tell its height best, already framed, in one picture with a `view` number. Orange: its outline on the ground, and a gauge in metres. Then click with raise in these pictures. With `things`, shows those, with the 3D found drawn over the photos (pink).", (),
                     things=_with(texts, "Names of things drawn; without it, the most useful to do"), photos=_with(texts, "With things: the photos to look in, instead of the best two")),
    "raise": _tool("Says how tall things are, by clicks in placed photos; all things in one call. Click two photos when two are shown: one checks the other. The answer gives each height above the ground (the middle of the ground at its corners) with its margin, and draws the 3D over the photos: look whether the pink lines lie on the thing, and give the wrong ones again (what you give for a thing replaces what it had). Never guess: a height that cannot be seen stays unknown.", ["things"],
                   things=_list("", ["thing"], thing=text, part=_with(text, "Only for something carried by the thing drawn: crown, the leaves of a tree drawn by its trunk (form round)"),
                                form={"type": "string", "enum": list(solid.FORMS), "description": "Of its top. flat (default): wall, fence, hedge, box, flat roof. lean: one slope. gable: two slopes, a triangle of wall at each end. hip: four slopes. round: a crown. A house that is not a rectangle is split into wings by itself"},
                                clicks=_list("", ["what", "image"], what={"type": "string", "enum": list(solid.WHAT), "description": "top: the top edge of something flat, on the side turned to the photo; under a roof that sticks out, where the wall meets it, best at a corner. low: where the wall meets a sloping roof on its low side (the eaves), at a corner or along it. high: the ridge, anywhere along the line where the roof meets the sky; for lean, the high edge, and low is the opposite edge: look at the slope from the side to know which is which. Beware of the shadow of a roof on the wall under it: it draws a false edge. under: the underside of what is carried (roof on posts, leaves), on its low side when it slopes; give it for anything open below, whatever the plan calls it (the place of cars under a roof), or it is drawn full down to the ground. sides: of a crown, its left and right edges. window, door, gate (of a garage), skylight (a window in a roof): two opposite corners of it, [[x, y], [x, y]], in the one photo that shows it squarest; they are added to the thing whose wall or roof they are on, and those given replace all those it had. foot: where it meets the ground, when the orange outline is not there (a wall that holds the ground: its lower side)"},
                                             view=_with({"type": "integer"}, "Number of the picture clicked in: image is then in pixels of that picture"), photo=_with(text, "Without view: image is in pixels of the full photo"), image={"type": "array", "items": {}, "description": "[x, y]; for sides and openings, [[x, y], [x, y]]"},
                                             at=_with(two, "[x, y] on the plan of the point clicked, only when it is not on the side turned to the photo"), px=_with(number, "How many pixels of the photo it may be off, when not sharp")),
                                height_m=_with(number, "Its height above the ground, when measured or told on site"), under_m=_with(number, "The same for its underside"), sure_m=_with(number, "How far off these two may be (0.05)"),
                                ridge={"type": "string", "enum": ["long", "short"], "description": "Along which side of the building the ridge goes, when the answer asks"},
                                posts=_with(yes, "Only for something covered: a post is seen at each of its corners. Without it none is drawn: the roof of a shed that goes beyond its walls has none"), glass=_with(yes, "Its walls are of glass: what is behind is seen (veranda, greenhouse)"), round_top=_with(yes, "Its top is round over its length: tunnel, hoop house"), open=_with(yes, "Only its frame is there: the beams of a pergola without a roof, the hoops of an arch (with round_top)"), braces=_with(yes, "Slanting braces go from the posts under this roof up to it"), look={"type": "string", "enum": [*sitefile.LOOKS, *solid.SEEN], "description": "What it is made of as seen from the side, when it is not what the plan says"}, cover={"type": "string", "enum": list(sitefile.COVERS), "description": "Of its roof, when the plan does not say it"}, back_deg=_with(number, "Of a chair: which way its back is on the plan, 0 to the right, 90 down"), stack=_with({"type": "integer"}, "How many chairs are stacked there"), deep_m=_with(number, "With flat, of a stream or a pond: how far its water lies below the ground around it, when measured"), plan=_with(text, "Only for that other plan of the place (another season), when it differs there"), flat=_with(yes, "It lies flat on the ground (a pond, a pool level with the ground, a path)"), add=_with(yes, "Adds these clicks to those it has, instead of replacing them"), only=_with(yes, "What is given here is all there is: its openings, its materials and what else it had are forgotten when not given again"), remove=_with(yes, "Its height is no longer known"))),
}


class _Best:
    """For each thing, the placed photos in which its height is read best."""

    def __init__(self, s, S):
        self.S, up = S, {}
        for t in S.things:
            up[t["id"]] = max(up.get(t["id"], 0), t["ground_m"] + self.tall(t) * (1 if t["does"] == "enclosed" else .5) if t["high_m"] is None else t["high_m"])
        # a thing hides no more than it is tall, or than its kind mostly is when nobody knows, and a wire mesh hides nothing
        self.g = Ground({**s, "elements": [{**e, **({"height_m": min(50, round(up[e["id"]], 2))} if e["id"] in up else {}), **({"fix": {**e.get("fix", {}), "see_through": True}} if e["look"] == "mesh" else {})} for e in s["elements"]]}, views=False)

    def tall(self, t):
        if t["high_m"] is not None or t["low_m"] is not None:
            return max(.3, max(v for v in (t["high_m"], t["low_m"]) if v is not None) - t["ground_m"])
        if t["does"] == "enclosed":  # a shed or a house: by its width, with its roof
            return min(8, 2 + .7 * 2 * solid.core(t["points"])[1])
        return SLENDER if solid.slender(t) else LOOKED[t["does"]]

    def leafy(self, k, x, y, z):
        """Whether the crown of a tree is in the way: read, or else guessed over each wooden trunk. Leaves let some of it through."""
        eye, trees = self.S.eyes[k], {t["id"]: t for t in self.S.things if solid.slender(t) and t["look"] in ("wood", "logs") or t["form"] == "round"}
        for t in trees.values():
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
        P = t["points"]
        ring = P if t["does"] == "line" else [*P, P[0]]
        return [q for a, b in zip(ring, ring[1:]) for q in (a, solid._mid(a, b))] + [P[-1]]

    def seen(self, t, k):
        """How well a photo tells the height of a thing: the margin to expect, worse where the photo stops below its top or shows a small
        part of it, and the best place of it to look at."""
        S, c, eye, tall = self.S, self.S.photos[k], self.S.eyes[k], self.tall(t)
        shows = lambda q: q and 0 < q[0] < c["image"][0] and 0 < q[1] < c["image"][1]
        out, places = [], self.places(t)
        for x, y in places:
            g, far = S.ground(x, y), math.dist((x, y), (eye.x, eye.y))
            up = max((z for z in (tall * j / 6 for j in range(1, 7)) if shows(eye.project(x, y, g + z))), default=0) if far > .5 else 0
            if up < tall / 3 or self.g.hides(c, x, y, g + up * .9):
                continue
            rise = (g + tall - eye.height) / far
            worth = math.hypot(3 * far * (1 + rise * rise) / eye.focal, rise * .1, S.loose[k]) + (0 if shows(eye.project(x, y, g)) else .05)
            out.append((worth * (tall / up) ** 2 * (3 if self.leafy(k, x, y, g + up * .9) else 1), (x, y)))
        out.sort()
        return (out[0][0] / (len(out) / len(places)), out[0][1]) if out else None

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
    F = [f for t in L for f in S.faces(t)]
    T = [(f[i], *([b - a for a, b in zip(f[i], f[k])] for k in (j, l))) for _, f in F for i, j, l in model.triangles(f)]
    o = (eye.x, eye.y, eye.height)
    lines = [(a, b) for t in L for a, b in (model.edges([(k, f) for k, f, _ in shapes.dressed(S, t)]) if t["form"] != "round" else [s for _, f in S.faces(t) for s in zip(f, f[1:] + f[:1])])]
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


def _tiles(h, S, L):
    """One picture of a thing in several photos, side by side: [(things, photo, place)]. A click in it is brought back by `_clicked`."""
    size, number, done = WIDE // 2, None, []
    for i, (things, k, at, tall) in enumerate(L):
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
        o = h.looked(c, "/api/photo/" + c["id"], (x, y, w), taken=[c["image"], c.get("was")])
        number = number or o.get("n")
        done.append((part, o, (x, y, w)))
    tall = [max(q[0].height for q in done[j:j + 2]) + 4 for j in range(0, len(done), 2)]  # two photos a row
    sheet = Image.new("RGB", (WIDE if len(done) > 1 else size, sum(tall)))
    for i, (part, o, box) in enumerate(done):
        left, top = i % 2 * size, sum(tall[:i // 2])
        o.update(sheet=number, tile=[left, top, part.width, part.height, *box])
        sheet.paste(part, (left, top))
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
    return {"what": q["what"], "photo": out[0][0], "image": [p for _, p in out] if q["what"] in solid.PAIRS else out[0][1], **{k: q[k] for k in ("at", "px") if k in q}}


def _said(S, t):
    """What is known of a thing, in a few words."""
    up = lambda k: f"{t[k + '_m'] - t['ground_m']:.2f} m +-{t['margins_m'].get(k, 0):.2f}"
    parts = [f"{k} {up(k)}" for k in ("low", "high", "under") if t.get(k + "_m") is not None and not (k == "high" and t["form"] in ("flat", "round"))]
    reads = [f"{r['what']} in {S.photos[r['photo']]['name'] if r['photo'] in S.photos else '?'}: {r['above'] if t.get('follows') else r['z'] - t['ground_m']:.2f}" for r in t["reads"] if "photo" in r and r.get("z") is not None]
    return {"thing": f"{t['name']} {t['part']}".strip(), "form": t["form"], "above_the_ground": ", ".join(parts).replace("low", "top") if t["form"] in ("flat", "round") else ", ".join(parts), "state": t["state"], **({"posts": "none drawn: say posts if one is seen at each corner"} if t["does"] == "covered" and not t["posts"] else {}), **({"why": t["why"]} if "why" in t else {}), **({"reads": reads} if len(reads) > 1 else {})}


TREE = "a tree: part crown, form round, with top, under and sides (its trunk then goes up to it); a mere post: top"
ASK = {"enclosed": "flat roof: top. Sloping roof: its form, then low and high", "covered": "form, then top (or low and high) and under", "line": "top", "closed": "top", "go_around": "top, or flat if it lies on the ground", "movable": "top"}


def _scene(h, solids=None):
    """The things, told by their name and, when several have the same, by their identifier too."""
    S = solid.scene(h.path_of_site, _site(h), solids)
    named = {t["id"]: t["name"] for t in S.things}
    for t in S.things:
        if list(named.values()).count(named[t["id"]]) > 1:
            t["name"] = f"{named[t['id']]} ({t['id']})"
    return S


def _which(s, name):
    """The thing drawn that is told so by these tools."""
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
    s, S = _site(h), _scene(h)
    if not S.things:
        raise ValueError("nothing that stands is drawn: draw the plan first")
    if not S.photos:
        raise ValueError("no photo has a place: adjust first")
    best, count = _Best(s, S), lambda k: sum(t["state"] == k for t in S.things)
    out = {"done": count("done"), "doubtful": _some([f"{t['name']} {t['part']}".strip() + f": {t['why']}" for t in S.things if t["state"] == "doubtful"], 15), "no_height": _some([f"{t['name']} {t['part']}".strip() for t in S.things if t["state"] == "missing"], 80)}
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
            blind.append({"thing": t["name"], "take": f"a photo from about {max(3, round(1.5 * best.tall(t)))} m away that shows its top and its foot, with marks already placed in it"})
            continue
        tall = max(best.tall(o) for o in same)
        kept = [(k, at) for k, at in where if any(S.eyes[k].project(*p, S.ground(*p) + z) for p in t["points"] for z in (0, tall))]
        if len(kept) < len(where):
            behind.append(f"{t['name']}: {', '.join(S.photos[k]['name'] for k, _ in where if k not in [i for i, _ in kept])}")
        if not kept:
            continue
        n, picture = _tiles(h, S, [(same, k, at, tall) for k, at in kept[:4]])
        shown.append({"id": t["id"], "view": n, "thing": t["name"], **({"has": [_said(S, o) for o in same]} if t["state"] != "missing" else {"click": TREE if solid.slender(t) and t["look"] in ("wood", "logs") else ASK[t["does"]]})})
        pictures.append(picture)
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
    return [{k: v for k, v in out.items() if v != []}, *pictures]


def _raise(h, b):
    s, P, told = _site(h), photos.load(h.path_of_site), []
    with h.lock:
        kept = solid.load(h.path_of_site)
        for q in b["things"]:
            e = _which(s, q["thing"])
            if e["does"] not in solid.STANDS:
                raise ValueError(f"{e['name']} is a ground: it lies as the ground does; nothing was kept")
            who, part, plan = e["name"], q.get("part", ""), q.get("plan")
            old = next((o for o in kept if o["id"] == e["id"] and o.get("part", "") == part and o.get("plan") == plan), None)
            kept = [o for o in kept if o is not old]
            told.append((e["id"], part))
            if q.get("remove"):
                if not part and _scene(h, []).of_marks(e):  # or else what its marks tell would come back
                    kept.append({"id": e["id"], "form": "flat", "reads": []})
                continue
            was = {} if q.get("only") else old or {}
            reads = [_in_tile(h, c, P, who) for c in q.get("clicks", [])]
            reads += [{"what": w, "metres": q[k], **({"sure_m": q["sure_m"]} if "sure_m" in q else {})} for k, w in (("height_m", "high" if q.get("form") in ("lean", "gable", "hip") else "top"), ("under_m", "under")) if k in q]
            if not reads and not q.get("flat") and not (was and {"ridge", "form", *solid.FLAGS, *solid.LOOKS} & set(q)):
                raise ValueError(f"{who}: clicks, height_m, flat or remove is needed; nothing was kept")
            if q.get("add"):  # what its marks already told counts as read
                reads = (old.get("reads", []) if old else [] if part else _scene(h, []).of_marks(e)) + reads
            hole = lambda r: r["what"] in solid.OPENINGS
            if was and reads and not q.get("add"):  # openings and heights are told apart: one kind given leaves the other
                reads = [r for r in old.get("reads", []) if hole(r) != hole(reads[0])] + reads if len({hole(r) for r in reads}) == 1 else reads
            had, sloping = was.get("form"), bool({"low", "high"} & {r["what"] for r in reads})
            form = q.get("form") or (had if had and (not reads or sloping == (had not in ("flat", "round"))) else "round" if part == "crown" else "flat")
            if sloping and form == "flat":
                raise ValueError(f"{who}: low and high are of a sloping top: give its form too; nothing was kept")
            need = {"flat": {"top"}, "round": {"top", "high", "under", "sides"}}.get(form, {"low", "high"})
            if {r["what"] for r in reads} - {"foot", *solid.OPENINGS} and not need & {r["what"] for r in reads} and form != "flat":
                raise ValueError(f"{who}: {form} is told by {' and '.join(sorted(need))}; nothing was kept")
            kept.append({"id": e["id"], **({"part": part} if part else {}), **({"plan": plan} if plan else {}), **{k: v for k in solid.LOOKS if (v := q.get(k, was.get(k))) is not None}, **({"shape": old["shape"]} if old and "shape" in old else {}), **{k: True for k in solid.FLAGS if q.get(k, k in was and (q.get("add") or not reads))}, **({"flat": True} if q.get("flat") else {"form": form, **({"ridge": r} if (r := q.get("ridge") or was.get("ridge")) else {}), "reads": reads or was.get("reads", [])})})
        if e := solid.errors(kept):
            raise ValueError("; ".join(e))
        S = _scene(h, kept)  # first: what cannot be worked out is not kept
        solid.save(h.path_of_site, kept)
    best, pictures, out, bare = _Best(s, S), [], [], []
    for i in dict.fromkeys(k for k, _ in told):
        same = [t for t in S.things if t["id"] == i]
        used = list(dict.fromkeys(r["photo"] for t in same for r in t["reads"] if "photo" in r))
        out += [_said(S, t) for t in same]
        if Image is None or not any(S.faces(t) for t in same):
            continue
        if len(pictures) >= 10:
            bare.append(same[0]["name"])
            continue
        tall = max(best.tall(t) for t in same)
        look = [(k, (best.seen(same[0], k) or (0, same[0]["points"][0]))[1]) for k in used[:2]]
        look += best.photos(same[0], 1, used) if len(look) < 3 else []  # one that was not clicked in: the honest check
        if look:
            pictures.append(_tiles(h, S, [(same, k, at, tall) for k, at in look])[1])
    left = _todo(S)
    return [{"things": out, "left": len([t for t in left if t["state"] == "missing"]), "doubtful": _some([f"{t['name']} {t['part']}".strip() for t in left if t["state"] == "doubtful"]), **({"not_pictured": bare} if bare else {}), "then": "compare the pink lines with the photos, the last one of each picture was not clicked in; then heights shows what is left"}, *pictures]
