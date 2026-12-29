"""Materials an AI makes for one plan: a colour, then up to four layers of plain shapes laid over it, each repeated as it says. They are
data, under `materials` of the plan; the tool has none of its own there. On the disk they are apart from the site file (`apart`), which any older version then opens. `beside.py` and the page (FACES in editor.html) draw them
the same way, from `packed`."""
import copy
import functools
import json
import math

from .things import _num, _nums, made_of, own_colour, shared

SHAPES = {"round": "a pebble, a drop", "chip": "an uneven stone with straight sides", "leaf": "pointed at both ends", "box": "a brick, a slab, a strip", "line": "endless, one every `every_m`[1], as wide as `size_m`[1]; with `bend_m` it waves, once every `every_m`[0]", "cloud": "soft patches as large as `size_m`, all over"}
AREA = {"round": (math.pi / 4, .59), "chip": (.6, .52), "leaf": (2 / 3, .66), "box": (1, .58)}  # the share of its length by its width that one covers, and how light it is as a whole when its rim is black: measured
LAYERS = 4
OPTIONS = {"turn_deg": (-360, 360), "shift": (0, 1), "jitter": (0, 1), "share": (0, 1), "strength": (0, 1), "vary": (0, 1), "rim": (0, 1), "bend_m": (0, 5)}
MARK = "~"  # before a material told in full where the name of a look goes


def errors(m, looks):
    """What is wrong with a material, in words that tell how to right it. looks: those the flat plan can draw."""
    if not isinstance(m, dict) or set(m) - {"about", "near", "colour", "layers"} or not isinstance(m.get("about", ""), str):
        return ["a material holds near, colour and layers, and can hold about"]
    out = [] if m.get("near") in looks else [f"near, what it is of on the flat plan, is one of {', '.join(looks)}"]
    out += [] if own_colour(m.get("colour")) else ["colour, what is under its layers, is a colour as #6b6255"]
    if not isinstance(m.get("layers"), list) or not 1 <= len(m["layers"]) <= LAYERS:
        return [*out, f"layers is a list of 1 to {LAYERS}, the lowest first"]
    for i, l in enumerate(m["layers"]):
        w = f"layer {i + 1}"
        if not isinstance(l, dict) or l.get("shape") not in SHAPES or (wrong := set(l) - {"shape", "size_m", "every_m", "colours", "any_way", *OPTIONS}):
            out.append(f"{w}: shape is one of {', '.join(SHAPES)}" if not isinstance(l, dict) or l.get("shape") not in SHAPES else f"{w}: unknown {', '.join(sorted(wrong))}")
            continue
        soft = l["shape"] == "cloud"
        if not _nums(l.get("size_m"), 2, .001, 20) or not soft and not _nums(l.get("every_m"), 2, .002, 20):
            out.append(f"{w}: size_m is [length, width] of one, in metres, 0.001 or more; every_m [along a row, from one row to the next]")
        elif not soft and (l["size_m"][1] > l["every_m"][1] if l["shape"] == "line" else max(l["size_m"]) > 2 * min(l["every_m"]) if l.get("any_way") else any(s > 2 * e for s, e in zip(l["size_m"], l["every_m"]))):
            out.append(f"{w}: too large for how close they are: a line is at most as wide as every_m[1], another shape twice every_m, its longer side twice the smaller of the two with any_way. Give a larger every_m, or a second layer")
        if not isinstance(l.get("colours"), list) or not 1 <= len(l["colours"]) <= (1 if soft else 3) or not all(map(own_colour, l["colours"])):
            out.append(f"{w}: colours is a list of " + ("one colour for a cloud" if soft else "1 to 3 colours, as #8a7a5c, mixed at random"))
        if bad := [k for k, (low, high) in OPTIONS.items() if k in l and not _num(l[k], low, high)]:
            out.append(f"{w}: " + ", ".join(f"{k} is {OPTIONS[k][0]} to {OPTIONS[k][1]}" for k in bad))
        if not isinstance(l.get("any_way", False), bool):
            out.append(f"{w}: any_way is true or false")
    return out


_tokens = {}  # by name, the last material asked for and its token: each part of each model asks for it


def token(name, m):
    """A material in full, where the name of a look goes: what draws a face then needs nothing else."""
    had = _tokens.get((name, "roof" in m))
    if not had or had[0] != m:
        had = _tokens[name, "roof" in m] = json.loads(json.dumps(m)), _token(name, m)
        for k in list(_tokens)[:-1024]:
            _tokens.pop(k, None)
    return had[1]


def _token(name, m):
    return MARK + json.dumps({"name": name, **{k: m[k] for k in ("near", "colour", "layers", "roof") if k in m}}, sort_keys=True)


@functools.lru_cache(1 << 14)
def read(look):
    """The material a look tells in full, or None. Only to be read."""
    return json.loads(look[1:]) if look and look[0] == MARK else None


def told(site, look, roof=False):
    """A look, as a face is drawn with it: a material of this plan is told in full, in the colour that follows its name.
    roof: it is that of a roof, which does not take what its walls are made of."""
    name, _, own = (look or "").partition(" #")
    return look if not (m := site.get("materials", {}).get(name)) else tinted(token(name, {**m, "roof": True} if roof else m), own and "#" + own)


def of(site, e, heights=()):
    """The materials of the plan that a thing drawn is made of: its own, that of its roof, told in `heights`, and those of its model."""
    return used(site, site.get("things", {}).get(e.get("thing")), names=[e.get("material"), *(o.get("cover_material") for o in heights if o["id"] == e["id"])])


def used(site, *models, names=()):
    """The materials of the plan that these models are made of."""
    if not (stuffs := site.get("materials")):
        return {}
    names = {*names, *(n for m in models if m for n in made_of(m))}
    return {k: v for k, v in stuffs.items() if k in names}


def plain(site, model):
    """A model as the flat plan draws it: each material of this plan as the look it is near, in the colour it has from afar."""
    if not used(site, model):
        return model
    flat = lambda look: f"{m['near']} {afar(look)}" if (m := read(look := told(site, look))) else look
    return {**model, "parts": [{**p, "look": flat(p["look"])} if "look" in p else p for p in model["parts"]]}


def _flat(e, stuffs):
    """A thing drawn as its material is near and in the colour it has from afar: all that a version that knows no material needs."""
    return {**{k: v for k, v in e.items() if k != "material"}, "colour": afar(tinted(token(e["material"], stuffs[e["material"]]), e.get("colour")))}


def apart(site):
    """The plan without its materials nor its smooth parts, and what `whole` puts back."""
    if any("smooth" in p for m in site.get("things", {}).values() for p in m.get("parts", [])):
        even = {n: {**m, "parts": [{k: v for k, v in p.items() if k != "smooth"} for p in m["parts"]]} if "parts" in m else m for n, m in site["things"].items()}
        flat, kept = apart({**site, "things": even})
        return flat, {**kept, "smooth": {n: L for n, m in site["things"].items() if (L := [i for i, p in enumerate(m.get("parts", [])) if p.get("smooth")])}}
    if not (stuffs := site.get("materials")):
        return {k: v for k, v in site.items() if k != "materials"}, {"materials": {}, "elements": [], "things": {}}
    own = {n: {str(i): p["look"] for i, p in enumerate(m.get("parts", [])) if p.get("look", "").partition(" #")[0] in stuffs} for n, m in site.get("things", {}).items()}
    flat = {k: v for k, v in site.items() if k != "materials"}
    if any(own.values()):
        flat["things"] = {n: plain(site, m) for n, m in site["things"].items()}
    flat["elements"] = [_flat(e, stuffs) if "material" in e else e for e in site["elements"]]
    own = {n: L for n, L in own.items() if L}
    return flat, {"materials": stuffs, "elements": [{**{k: e[k] for k in ("id", "name", "material", "colour") if k in e}, "left": f["colour"]} for e, f in zip(site["elements"], flat["elements"]) if "material" in e],
                  "things": own, "left": {n: {i: flat["things"][n]["parts"][int(i)]["look"] for i in L} for n, L in own.items()}}  # left: as written in the site file, for `whole` to know what changed there since


NEAR = 24  # of 255, how far the colour a material has from afar may be from the one written with the plan: how it is worked out changes with the versions


def _left(a, b):
    """Whether two looks are one: the same but for the last digits of their colour, which another version worked out its own way. Versions
    before 0.40.1 did not keep the look they wrote."""
    (a, _, c), (b, _, d) = ((v or "").partition("#") for v in (a, b))
    return a == b and (c == d or len(c) == len(d) == 6 and max(abs(i - j) for i, j in zip(_rgb("#" + c), _rgb("#" + d))) <= NEAR)


_wholes = []  # the last models put back: (as the site file has them, what completes them, what came out)


def whole(site, kept, looks):
    """The plan with its materials again. What an older version gave another look or colour meanwhile stays as it left it, and so does what
    is made of a material this version cannot read. Its models are kept, a call reading the same plan several times: never to be changed in place."""
    stuffs = {k: m for k, m in kept.get("materials", {}).items() if not errors(m, looks)}
    if stuffs:
        made = {o["id"]: {k: o[k] for k in ("material", "colour") if k in o} for o in kept.get("elements", []) if o.get("material") in stuffs}
        left = {o["id"]: o["left"] for o in kept.get("elements", []) if "left" in o}

        def thing(e):
            was = {**{k: v for k, v in e.items() if k != "colour"}, **made[e["id"]]} if e["id"] in made else e
            return was if was is not e and _left(left.get(e["id"]) or _flat(was, stuffs)["colour"], e.get("colour")) else e
        site = {**site, "materials": stuffs, "elements": [thing(e) for e in site.get("elements", [])]}
    own, soft = kept.get("things", {}) if stuffs else {}, kept.get("smooth") or {}
    if "things" not in site or not (own or soft):
        return site
    more = stuffs, own, kept.get("left", {}), soft
    for things, had, out in list(_wholes):
        if had == more and things == site["things"]:
            return {**site, "things": {n: out[n] for n in site["things"]}}
    last = _wholes[-1][2] if _wholes else {}
    out = {n: _whole(site, m, own.get(n), more[2].get(n, {}), soft.get(n)) if "parts" in m else m for n, m in site["things"].items()}
    out = shared({n: last[n] if last.get(n) == m else m for n, m in out.items()})
    _wholes[:] = [*_wholes[-7:], ({**site["things"]}, copy.deepcopy(more), out)]
    return {**site, "things": {**out}}


def _whole(site, m, own, left, soft):
    if own is not None:
        was = {**m, "parts": [{**p, "look": own[str(i)]} if str(i) in own else p for i, p in enumerate(m["parts"])]}
        flat = plain(site, was)["parts"]
        m = {**m, "parts": [w if _left(left.get(str(i)) or f.get("look"), p.get("look")) else p for i, (w, f, p) in enumerate(zip(was["parts"], flat, m["parts"]))]}
    return m if soft is None else {**m, "parts": [{**p, "smooth": True} if i in soft else p for i, p in enumerate(m["parts"])]}


_rgb = lambda c: [int(c[i:i + 2], 16) for i in (1, 3, 5)]
_hex = lambda c: "#" + "".join(f"{min(255, max(0, round(v))):02x}" for v in c)


@functools.lru_cache(1 << 14)
def afar(look):
    """Its colour from so far that no shape shows."""
    c, L = packed(look)
    for l in L:
        k = l[1] * l[2]
        c = [a + (b - a) * k for a, b in zip(c, (l[19], l[23], l[27]))]
    return _hex(c)


@functools.lru_cache(1 << 14)
def tinted(look, colour):
    """The same material, all its colours moved so that it has this one from afar."""
    if not colour:
        return look
    m = read(look)
    for _ in range(6):  # a colour stops at 0 and 255: what is lost there is given back by the others
        k = [(a + 1) / (b + 1) for a, b in zip(_rgb(colour), _rgb(afar(MARK + json.dumps(m, sort_keys=True))))]
        put = lambda c: _hex([v * q for v, q in zip(_rgb(c), k)])
        m = {**m, "colour": put(m["colour"]), "layers": [{**l, "colours": [put(c) for c in l["colours"]]} for l in m["layers"]]}
    return MARK + json.dumps(m, sort_keys=True)


@functools.lru_cache(1 << 14)
def packed(look):
    """The numbers both programs draw it from: its colour, then seven times four for each layer."""
    m, out = read(look), []
    for n, l in enumerate(m["layers"]):
        shape, (a, b) = l["shape"], l["size_m"]
        x, y = l.get("every_m", (1, 1))
        share, C = l.get("share", 1), [_rgb(c) for c in l["colours"]]
        if shape == "cloud":
            cover, fine = .5, min(a, b)
        elif shape == "line":
            cover, fine = share * b / y, y
        else:
            cover, fine = share * AREA[shape][0] * a * b / x / y, min(a, b)
            over = 1.25 + .75 * l.get("jitter", 0) ** 2 if l.get("jitter") or l.get("any_way") else 1  # laid at random, they cover one another: measured
            cover = 1 - max(0, 1 - cover / over) ** over
        mean = [sum(v) / len(C) * (1 - l.get("rim", 0) * (1 - AREA[shape][1]) if shape in AREA else 1) for v in zip(*C)]
        C = [C[i % len(C)] for i in range(3)]
        out.append(tuple(round(v, 5) for v in (list(SHAPES).index(shape), l.get("strength", 1), cover, fine, x, y, a / 2, b / 2, math.radians(l.get("turn_deg", 0)), 2 * n + bool(l.get("any_way")), l.get("shift", 0), l.get("jitter", 0),
                                                  share, l.get("vary", 0), l.get("bend_m", 0) if shape == "line" else l.get("rim", 0), len(l["colours"]), *C[0], mean[0], *C[1], mean[1], *C[2], mean[2])))
    return tuple(_rgb(m["colour"])), tuple(out)
