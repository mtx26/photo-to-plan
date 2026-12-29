"""Photos laid on the plan, to draw over them: each one is a camera whose place is to be found.

A photo taken on foot is held by points known on the plan, by straight things (the bend of its lens) and by upright
ones (the bend, and how it was tilted). A view from above only has to be turned, scaled and moved. They are kept
beside the site file, in a folder of their own: the engine never reads them, and laying one never changes the plan.
"""
import functools
import itertools
import json
import math
import os
import re

from . import site as sitefile
from .camera import Camera, unbent

FOUND = ("x", "y", "height_m", "yaw_deg", "pitch_deg", "roll_deg", "focal_px", "distortion")
ABOVE = ("x", "y", "metres_px", "turn_deg")
_STEP = (1, 1, .3, 5, 3, 2, 50, .05)  # the size of a change of each, so that the search treats them alike


class Above:
    """A view from above: (x, y) is the place of its centre, turn_deg how much it is turned clockwise on the plan."""

    def __init__(self, c):
        self.x, self.y, (self.W, self.H) = c["x"], c["y"], c["image"]
        a = math.radians(c["turn_deg"])
        self.c, self.s = c["metres_px"] * math.cos(a), c["metres_px"] * math.sin(a)

    def ground(self, u, v, z=0):
        u, v = u - self.W / 2, v - self.H / 2
        return self.x + self.c * u - self.s * v, self.y + self.s * u + self.c * v, 0

    def project(self, x, y, z=0):  # seen from high above, the height of a thing does not move it
        x, y, k = x - self.x, y - self.y, self.c ** 2 + self.s ** 2
        return self.W / 2 + (self.c * x + self.s * y) / k, self.H / 2 + (self.c * y - self.s * x) / k


def eye(c):
    return Above(c) if c.get("view") == "above" else Camera(c)


def laid(c):
    """A photo, or a camera, can be laid on the plan once it is fitted."""
    return all(sitefile._num(c.get(k)) for k in (ABOVE if c.get("view") == "above" else FOUND[:-1]))


def _solve(A, b):
    n = len(b)
    M = [row[:] + [v] for row, v in zip(A, b)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(M[r][i]))
        M[i], M[p] = M[p], M[i]
        if not M[i][i]:
            raise ValueError("these points do not hold the photo")
        for r in range(n):
            if r != i and (f := M[r][i] / M[i][i]):
                M[r] = [a - f * c for a, c in zip(M[r], M[i])]
    return [M[i][n] / M[i][i] for i in range(n)]


def _inverse(A):
    n = range(len(A))
    return [_solve(A, [float(i == j) for j in n]) for i in n]


def _least(gaps, x, rounds):
    """Least squares by slopes (Levenberg-Marquardt). Past two margins a gap counts for its size, no longer for its
    square: a point clicked wrong does not carry the rest. Returns x, its cost and its normal matrix."""
    cost = lambda r: sum(e * e if abs(e) < 2 else 4 * abs(e) - 4 for e in r)
    n, r, damp = len(x), gaps(x), .01
    low, A = cost(r), None
    for _ in range(rounds):
        J = []
        for i in range(n):
            y = x[:]
            y[i] += 1e-5
            J.append([(b - a) / 1e-5 for a, b in zip(r, gaps(y))])
        w = [1 if abs(e) < 2 else 2 / abs(e) for e in r]
        A = [[sum(a * b * k for a, b, k in zip(J[i], J[j], w)) for j in range(n)] for i in range(n)]
        g = [-sum(a * e * k for a, e, k in zip(J[i], r, w)) for i in range(n)]
        for _ in range(8):
            y = [a + d for a, d in zip(x, _solve([[v + (damp * v + 1e-9) * (i == j) for j, v in enumerate(row)] for i, row in enumerate(A)], g))]
            q = gaps(y)
            if (c := cost(q)) < low:
                break
            damp *= 6
        else:
            break
        done, x, r, low, damp = low - c < 1e-5 * low, y, q, c, damp / 5
        if done:
            break
    return x, low, A


def _unrolled(cam, uv):
    """A pixel, as a perfect lens held level would have drawn it, from the centre of the image."""
    u, v = unbent(uv[0] - cam.cu, uv[1] - cam.cv, cam.bend, cam.W, cam.tube)
    c, s = math.cos(cam.roll), math.sin(cam.roll)
    return u * c + v * s, -u * s + v * c


def _straight(cam, L):
    """How far each point clicked along a straight thing is from the straight line closest to them all, lens unbent."""
    P = [_unrolled(cam, p) for p in L]
    mx, my = (sum(p[i] for p in P) / len(P) for i in (0, 1))
    a = math.atan2(2 * sum((x - mx) * (y - my) for x, y in P), sum((x - mx) ** 2 - (y - my) ** 2 for x, y in P)) / 2
    return [(y - my) * math.cos(a) - (x - mx) * math.sin(a) for x, y in P]


def _upright(cam, L, pitch):
    """The same for an upright thing: the line must also point to where uprights meet for a camera tilted like this one."""
    P = [_unrolled(cam, p) for p in L]
    mx, my = (sum(p[i] for p in P) / len(P) for i in (0, 1))
    dx, dy = mx * math.sin(pitch), my * math.sin(pitch) - cam.focal * math.cos(pitch)
    n = math.hypot(dx, dy)
    return [((x - mx) * dy - (y - my) * dx) / n for x, y in P]


def _camera(c, x):
    return Camera({"image": c["image"], "lens": c.get("lens"), "centre": c.get("centre"), **{k: v * s for k, v, s in zip(FOUND, x, _STEP)}})


def _weigh(cam, p, px, plan):
    """What a gap in pixels is worth at a point: a click is known to `px` pixels and the plan to `plan` metres, and near
    the camera a decimetre is many pixels. Returns the 2 x 2 table that turns a gap into margins."""
    x, y, *z = p["ground"]
    a, b, c = cam.project(x, y, *z), cam.project(x + .01, y, *z), cam.project(x, y + .01, *z)
    if not (a and b and c):
        return 1 / px, 0, 1 / px
    ju, jv = [(b[i] - a[i]) * 100 for i in (0, 1)], [(c[i] - a[i]) * 100 for i in (0, 1)]
    A, B, C = px ** 2 + plan ** 2 * (ju[0] ** 2 + jv[0] ** 2), plan ** 2 * (ju[0] * ju[1] + jv[0] * jv[1]), px ** 2 + plan ** 2 * (ju[1] ** 2 + jv[1] ** 2)
    l = math.sqrt(A)
    m = math.sqrt(C - (B / l) ** 2)
    return 1 / l, -B / (A * m), 1 / m


def _taken(c, points, starts, s):
    """Where a photo was taken from, from the best of several first guesses. Returns x, its cost and its normal matrix."""
    W, px = max(c["image"]), max(c["image"]) * s["photo_click_share"]
    focal, tall = s["photo_focal_share"] * W, s["photo_height_m"]

    def gaps(weights, x, things=True):
        pitch = math.radians(x[4] * _STEP[4])
        if x[2] <= 0 or x[6] * _STEP[6] < .2 * W or abs(x[7] * _STEP[7]) > .45 or abs(pitch) > 1.55:
            return [1e4] * (2 * len(points) + 4 + things * sum(map(len, c.get("lines", []) + c.get("uprights", []))))
        cam, r = _camera(c, x), []
        for p, (a, b, d) in zip(points, weights):
            uv = cam.project(*p["ground"])
            du, dv = (uv[0] - p["image"][0], uv[1] - p["image"][1]) if uv else (9 * W, 9 * W)
            r += [du * a, du * b + dv * d]
        # What an ordinary photo is like holds what the clicks do not tell.
        r += [(x[6] * _STEP[6] / focal - 1) / .2, math.log(x[2] * _STEP[2] / tall) / .8, x[5] * _STEP[5] / 5, x[7] * _STEP[7] / (.1 if c.get("lines") or c.get("uprights") else .01)]
        if things:
            for L in c.get("lines", []):
                r += [e / px for e in _straight(cam, L)]
            for L in c.get("uprights", []):
                r += [e / px for e in _upright(cam, L, pitch)]
        return r

    if len(starts) > 1:  # a few rounds each on the points alone, and only the best go on
        rough = [(1 / (.02 * W), 0, 1 / (.02 * W))] * len(points)
        tried = sorted((_least(lambda x: gaps(rough, x, False), x, 8)[:2] for x in starts), key=lambda t: t[1])
        starts = []
        for x, _ in tried:  # several guesses end in one place: it is tried once
            if len(starts) < 3 and all(max(map(abs, (a - b for a, b in zip(x, y)))) > .2 for y in starts):
                starts.append(x)
    ends = []
    for x in starts:
        for _ in range(4):  # what a gap is worth depends on where the camera is: told again as it is found
            cam = _camera(c, x)
            weights = [_weigh(cam, p, px, s["plan_error_m"]) for p in points]
            x, cost, A = _least(lambda x: gaps(weights, x), x, 12)
        ends.append((x, cost, A))
    return min(ends, key=lambda t: t[1])


def _guesses(c, points, s):
    """First guesses all around the points: at three distances, on foot or from upstairs, looking at them."""
    (W, H), focal, n = c["image"], s["photo_focal_share"] * max(c["image"]), len(points)
    gx, gy, u, v = (sum(p[k][i] for p in points) / n for k in ("ground", "image") for i in (0, 1))
    wide = max(math.dist(p["ground"][:2], (gx, gy)) for p in points)
    for a in range(0, 360, 30):
        for d in (wide * 1.2, wide * 2.2, wide * 4):
            for h in (s["photo_height_m"], 3 * s["photo_height_m"]):
                t = math.radians(a)
                pitch = math.degrees(math.atan2(h, d) - math.atan((v - H / 2) / focal))
                yield [k / q for k, q in zip((gx - d * math.sin(t), gy + d * math.cos(t), h, a - math.degrees(math.atan((u - W / 2) / focal)), max(-20, min(80, pitch)), 0, focal, 0), _STEP)]


def place(c, points, s):
    """A photo with a first place, from points of known place: [x, y] or [x, y, height]."""
    known = {k: v[0] for k, v in c.get("known", {}).items()}
    s = {**s, "photo_height_m": known.get("height_m", s["photo_height_m"]), "photo_focal_share": known.get("focal_px", s["photo_focal_share"] * max(c["image"])) / max(c["image"])}
    x, *_ = _taken(c, points, list(_guesses(c, points, s)), s)
    return {**c, **{k: v * q for k, v, q in zip(FOUND, x, _STEP)}}


def _above(c):
    """Turn, scale and place of a view from above: least squares, in one go."""
    P, n = c["points"], len(c["points"])
    if n < 2:
        raise ValueError("at least two points are needed to lay a view from above")
    W, H = c["image"]
    x, y, u, v = (sum(p[k][i] for p in P) / n for k in ("ground", "image") for i in (0, 1))
    D = [(p["image"][0] - u, p["image"][1] - v, p["ground"][0] - x, p["ground"][1] - y) for p in P]
    if (k := sum(a * a + b * b for a, b, _, _ in D)) < 1:
        raise ValueError("these points are all in one place")
    cc, ss = sum(a * p + b * q for a, b, p, q in D) / k, sum(a * q - b * p for a, b, p, q in D) / k
    u, v = W / 2 - u, H / 2 - v
    return {"x": x + cc * u - ss * v, "y": y + ss * u + cc * v, "metres_px": math.hypot(cc, ss), "turn_deg": math.degrees(math.atan2(ss, cc))}


def margin(c, uv, spread):
    """How far a place read at this pixel may be off, in metres, from what holds the photo; None above the horizon."""
    at = [c[k] / s for k, s in zip(FOUND, _STEP)]
    if not (g := _camera(c, at).ground(*uv)):
        return None
    J = []
    for i in range(len(at)):
        y = at[:]
        y[i] += 1e-5
        q = _camera(c, y).ground(*uv)
        J.append([(q[k] - g[k]) / 1e-5 if q else 0 for k in (0, 1)])
    return math.sqrt(sum(J[i][k] * spread[i][j] * J[j][k] for k in (0, 1) for i in range(len(at)) for j in range(len(at))))


def locate(c, settings=None):
    """Lays a photo from what is clicked in it. Returns the photo with where it was taken from, the gap of each point in
    metres, the point that does not agree with the others (or None), and what `margin` needs (None from above)."""
    s = {**sitefile.SETTINGS, **(settings or {})}
    P, gap = c["points"], lambda e, p: (g := e.ground(*p["image"])) and math.dist(g[:2], p["ground"])
    show = lambda found: {**c, **{k: round(v, 5) for k, v in found.items()}}
    if c.get("view") == "above":
        fit, enough = lambda Q: ({**c, **_above({**c, "points": Q})}, None), 4
        out, spread = show(_above(c)), None
    else:
        if len(P) < 3:
            raise ValueError("at least three points are needed to lay a photo")

        def fit(Q, starts=None):
            x, _, A = _taken(c, Q, starts or [[out[k] / v for k, v in zip(FOUND, _STEP)]], s)
            return {**c, **{k: v * q for k, v, q in zip(FOUND, x, _STEP)}}, _inverse(A)
        found, spread = fit(P, list(_guesses(c, P, s)))
        out, enough = show({k: found[k] for k in FOUND}), 5
    gaps, doubt, worst = [gap(eye(out), p) for p in P], None, s["photo_doubt_times"]
    if len(P) >= enough:  # each point judged by a photo laid without it: a wrong one no longer bends its own judge
        for i, p in enumerate(P):
            Q = P[:i] + P[i + 1:]
            try:
                others, held = fit(Q)
            except ValueError:
                continue
            e = eye(others)
            # how far it may be when nothing is wrong: what holds the photo there, or from above how the others agree
            fair = margin(others, p["image"], held) if held else math.sqrt(sum((gap(e, q) or 0) ** 2 for q in Q) / len(Q))
            off = gap(e, p)
            if fair and off and off > s["photo_doubt_m"] and off / math.hypot(fair, s["plan_error_m"]) > worst:
                doubt, worst = i, off / math.hypot(fair, s["plan_error_m"])
    return {"photo": out, "gaps_m": [g if g is None else round(g, 2) for g in gaps], "doubt": doubt, "spread": spread}


def relief(marks):
    return _relief(tuple((m["x"], m["y"], m["z"]) for m in marks if "z" in m and not m.get("raised")))


@functools.lru_cache(maxsize=4)  # with the places it was asked for: each look at a photo asks for the same thousands
def _relief(P):
    """The height of the ground at any place, read from the marks that stand on it: ground that slopes by a hand moves what
    a photo taken on foot shows ten metres away by more than a metre. Level when there is none."""
    if not P:
        return lambda x, y: 0
    known = {}

    def node(i, j):  # every two metres, and between them in a straight line: thousands of places are asked for
        if (i, j) not in known:
            w = [1 / ((2 * i - x) ** 2 + (2 * j - y) ** 2 + .25) for x, y, _ in P]
            known[i, j] = sum(k * z for k, (*_, z) in zip(w, P)) / sum(w)
        return known[i, j]

    def height(x, y):
        i, j = math.floor(x / 2), math.floor(y / 2)
        a, b = x / 2 - i, y / 2 - j
        return (node(i, j) * (1 - a) + node(i + 1, j) * a) * (1 - b) + (node(i, j + 1) * (1 - a) + node(i + 1, j + 1) * a) * b
    return height


def spots(c, pixels, marks=(), settings=None, up=0):
    """Where things on the ground, or `up` metres above it, clicked in a laid photo are on the plan, and what a click is worth there, in metres:
    [x, y, margin], or None where the sight does not come to that height."""
    s, e, height, out = {**sitefile.SETTINGS, **(settings or {})}, eye(c), (lambda x, y, ground=relief(marks): ground(x, y) + up), []
    for uv in pixels:
        z, g = height(c["x"], c["y"]), None  # not from zero: where the ground falls, the photo may be below it
        for _ in range(20):  # the height is read where the sight meets the ground, which depends on the height
            if not (g := e.ground(*uv, z)):
                break
            z = height(*g[:2])
        worth = 0 if c.get("view") == "above" or not g else math.dist(g[:2], (c["x"], c["y"])) ** 2 * max(c["image"]) * s["photo_click_share"] / (c["focal_px"] * max(.1, abs(c["height_m"] - z)))
        out.append(g and [round(g[0], 2), round(g[1], 2), round(worth, 2)])
    return out


def lay(c, extent, settings=None, height=lambda x, y: 0):
    """The net that lays an image on the plan: for each node, every `photo_step_m`, its pixel and how much it shows (0 to 1),
    or None. A photo fades out where a click is worth `photo_vague_m` along the sight, and stops at twice that."""
    s, e, (W, H) = {**sitefile.SETTINGS, **(settings or {})}, eye(c), c["image"]
    step, far = s["photo_step_m"], math.inf
    if c.get("view") != "above":
        far = math.sqrt(s["photo_vague_m"] * c["focal_px"] * max(.1, c["height_m"] - height(c["x"], c["y"])) / (max(W, H) * s["photo_click_share"]))
    x0, y0, x1, y1 = 0, 0, extent["width_m"], extent["height_m"]
    if far < math.inf:
        x0, y0, x1, y1 = max(x0, c["x"] - 2 * far), max(y0, c["y"] - 2 * far), min(x1, c["x"] + 2 * far), min(y1, c["y"] + 2 * far)
    w, h, nodes = max(0, math.ceil((x1 - x0) / step)) + 1, max(0, math.ceil((y1 - y0) / step)) + 1, []
    for j in range(h):
        for i in range(w):
            x, y = x0 + i * step, y0 + j * step
            a = 1 if far == math.inf else max(0, min(1, 2 - math.dist((x, y), (c["x"], c["y"])) / far))
            uv = e.project(x, y, height(x, y)) if a else None
            # a node just out of the image is kept: the net is cut to the edge of the image where it is drawn
            nodes.append([round(uv[0], 1), round(uv[1], 1), round(a, 2)] if uv and -W / 2 < uv[0] < 1.5 * W and -H / 2 < uv[1] < 1.5 * H else None)
    return {"x": x0, "y": y0, "step_m": step, "w": w, "h": h, "nodes": nodes}


def folder(site_path):
    return os.path.splitext(str(site_path))[0] + ".photos"


def new_id(site_path, P, tag=""):
    """An identifier never given: the image of a photo taken off the list stays, and undo can bring it back."""
    used = {c["id"] for c in P}
    return next(i for n in itertools.count(len(P) + 1) if (i := f"{tag}photo-{n}") not in used and not os.path.exists(os.path.join(folder(site_path), i)))


def step(P, site, pillow=True):
    """The first thing that is missing: {"do": "lens", "place" or "draw", "photos": those it is about}, or None. A lens is
    settled before anything is clicked, a photo placed before anything is drawn on it. It is told, never imposed. Without `pillow` no lens can be settled: none is asked for."""
    foot = [c for c in P if c.get("view") != "above"]
    # a photo laid by an older version does not say whether its lens was looked at
    bent = [c["id"] for c in foot if not (c.get("settled", laid(c)) or "was" in c or "lens" in c or c.get("cropped"))] if pillow else []
    loose = [c["id"] for c in foot if not laid(c) and (c.get("marks") or not any(map(laid, foot)))]
    return next(({"do": k, "photos": L} for k, L in (("lens", bent), ("place", loose)) if L), {"do": "draw", "photos": []} if foot and not site["elements"] else None)


def errors(P):
    """What stops the editor from reading these photos. It writes them into its page: nothing unknown gets in."""
    if not isinstance(P, list):
        return ["the photos are not a list"]
    out, seen, num = [], set(), sitefile._num
    for n, c in enumerate(P):
        w = f"photo {n + 1}"
        if not isinstance(c, dict) or not isinstance(c.get("id"), str) or not re.fullmatch(r"[\w-]{1,60}", c["id"]) or not isinstance(c.get("name"), str):
            out.append(f"{w}: needs an id (letters, figures, - and _) and a name")
            continue
        if c["id"] in seen:
            out.append(f"{w}: this id is used twice")
        seen.add(c["id"])
        if unknown := set(c) - {"id", "name", "image", "view", "points", "lines", "uprights", "hidden", "opacity", "marks", "unseen", "cropped", "device", "known", "lens", "centre", "was", "moments", "joins", "settled", *FOUND, *ABOVE}:
            out.append(f"{w}: unknown {', '.join(sorted(map(str, unknown)))}")
        if c.get("view", "above") != "above" or c.get("hidden", True) is not True or c.get("cropped", True) is not True or not isinstance(c.get("settled", True), bool):
            out.append(f"{w}: view can only be above, hidden and cropped true, settled true or false")
        out += [f"{w}: {k} is not a number, or out of reach" for k in (*FOUND, *ABOVE, "opacity") if k in c and not (num(c[k]) and (k not in ("focal_px", "metres_px") or c[k] > 0) and (k != "opacity" or 0 <= c[k] <= 1))]
        point = sitefile._point
        M, K = c.get("marks", []), c.get("known", {})
        if not isinstance(M, list) or not all(isinstance(p, dict) and not set(p) - {"mark", "image", "at", "px"} and isinstance(p.get("mark"), str) and point(p.get("image")) and p.get("at", "top") in ("top", "side") and num(p.get("px", 1)) and p.get("px", 1) > 0 for p in M):
            out.append(f"{w}: a mark clicked needs mark (its id) and image [u, v]; at can only be top or side, px a number")
        elif len({(p["mark"], p.get("at")) for p in M}) < len(M):
            out.append(f"{w}: one mark is clicked twice")
        if not isinstance(c.get("unseen", []), list) or not all(isinstance(u, dict) and not set(u) - {"mark", "at"} and isinstance(u.get("mark"), str) and u.get("at", "top") in ("top", "side") for u in c.get("unseen", [])):
            out.append(f"{w}: unseen lists the marks that cannot be seen in it: mark (its id), at (top or side)")
        if not isinstance(K, dict) or set(K) - {*FOUND, *ABOVE} or not all(point(v) and v[1] > 0 for v in K.values()):
            out.append(f"{w}: known gives, for x, height_m, focal_px…, its value and its margin")
        if not isinstance(c.get("device", ""), str) or "centre" in c and not point(c["centre"]):
            out.append(f"{w}: device is a name, centre [u, v]")
        if not isinstance(c.get("moments", []), list) or not all(num(t) for t in c.get("moments", [])) or not isinstance(c.get("joins", []), list) or not all(isinstance(L, list) and all(map(point, L)) for L in c.get("joins", [])):
            out.append(f"{w}: moments are seconds since 1970, joins lines of [u, v]")
        if "was" in c and not (isinstance(c["was"], dict) and not set(c["was"]) - {"image", "lens", "focal_px", "distortion"} and point(c["was"].get("image")) and c["was"].get("lens", "fisheye") in ("cylinder", "fisheye") and num(c["was"].get("focal_px", 1)) and num(c["was"].get("distortion", 0))):
            out.append(f"{w}: was says the size of the image as it was taken, and the lens it was set right from")
        out += [f"{w}: {m}" for m in sitefile._camera({**{k: c.get(k, []) for k in ("image", "points", "lines")}, **({"lens": c["lens"]} if "lens" in c else {})}) + sitefile._camera({"image": c.get("image"), "lines": c.get("uprights", [])})]
    return list(dict.fromkeys(out))


def load(site_path):
    try:
        with open(os.path.join(folder(site_path), "photos.json"), encoding="utf-8") as f:
            P = json.load(f)
    except FileNotFoundError:
        return []
    if e := errors(P):
        raise ValueError("; ".join(e))
    return P


def save(site_path, P):
    if e := errors(P):
        raise ValueError("; ".join(e))
    os.makedirs(folder(site_path), exist_ok=True)
    sitefile.write(os.path.join(folder(site_path), "photos.json"), "[\n " + ",\n ".join(json.dumps(c, ensure_ascii=False) for c in P) + "\n]\n" if P else "[]\n")
