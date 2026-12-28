"""Setting each image right before anything is clicked in it: a thing that is straight in reality must be straight in the
image. The long edges an image shows are found by themselves; the lens that makes most of them straight is the one that
took it. Paths and branches curve for good: they agree on no lens, and count for little.

Finding the edges and writing the image need Pillow; the rest is plain Python.
"""
import functools
import itertools
import math
import os
import shutil

from .camera import bent, curve, unbent
from .photos import _solve

SIDE = 1000  # pixels: an image is read at this size, enough to see a bend of half a pixel
LONG = .09  # of the image: a shorter edge says nothing of a bend
STILL = .7  # pixels, at that size: how far off an edge is read, at most
EVEN = .25  # pixels, at that size: and at least, however sharp the image: no lens is quite like its model
NEAR = .03  # lines closer than this to a longer one, all along, are the same thing seen again: a frame, a gutter; in shares of the image
RIVAL = .1  # of the length of the image, bent: a lens that leaves only this much more than the best is as likely
SOFT = 1.5  # pixels: an image more blurred than that, or smaller than SIDE, is a poor one to click in
SURE = .015  # of the image: two lenses closer than that set it right alike
ODD = .3  # of the length of the edges a lens sets nearly straight: more than that only nearly, and the lens is none of those known here
MOST = 4000  # pixels: a larger image is brought down to this
WIDEST = 130  # degrees: a flat image cannot show more without drawing its edges out


def edges(im):
    """The long smooth edges of an image: lists of points, in its own pixels."""
    from PIL import ImageChops, ImageFilter
    k = min(1, SIDE / max(im.size))
    im = im.convert("L").resize((round(im.width * k), round(im.height * k)), 1, reducing_gap=3).filter(ImageFilter.GaussianBlur(1.2))
    W, H = im.size
    slopes = [im.filter(ImageFilter.Kernel((3, 3), m, 4, 128)) for m in ((-1, 0, 1, -2, 0, 2, -1, 0, 1), (-1, -2, -1, 0, 0, 0, 1, 2, 1))]
    power = ImageChops.add(*(g.point([abs(v - 128) for v in range(256)]) for g in slopes))
    gx, gy, force = (g.tobytes() for g in (*slopes, power))
    under = list(itertools.accumulate(power.histogram()))
    weak = max(5, next(f for f, n in enumerate(under) if n > int(.86 * len(force))))
    at = {}
    for y in range(3, H - 3):
        for i in range(y * W + 3, y * W + W - 3):
            f = force[i]
            if f < weak:
                continue
            a, b = gx[i] - 128, gy[i] - 128
            j = 1 if abs(a) >= abs(b) else W  # the top of the slope, read across it, to a fraction of a pixel
            p, q = force[i - j], force[i + j]
            if f > p and f >= q:
                off, n = .5 * (p - q) / (p + q - 2 * f), math.hypot(a, b)
                at[i] = (i % W + (off if j == 1 else 0), y + (off if j == W else 0), -b / n, a / n)
    around, out = (1, -1, W, -W, W + 1, W - 1, 1 - W, -W - 1, 2, -2, 2 * W, -2 * W), []
    for i in sorted(at, key=lambda i: -force[i]):
        if i not in at:  # taken by an edge already followed
            continue
        x0, y0, tx, ty = at.pop(i)
        sides = []
        for way in (1, -1):  # from its strongest point, to both ends
            j, x, y, dx, dy, points = i, x0, y0, way * tx, way * ty, []
            while True:
                best = None
                for d in around:
                    if there := at.get(j + d):
                        X, Y, a, b = there
                        ahead, turn = (X - x) * dx + (Y - y) * dy, a * dx + b * dy  # light on the same side: one edge
                        side = abs((X - x) * dy - (Y - y) * dx)
                        if ahead > .3 and turn > .9 and side < .8 * ahead + .3 and (best is None or ahead + 2 * side < best[0]):
                            best = ahead + 2 * side, j + d
                if not best:
                    break
                j = best[1]
                x, y, a, b = at.pop(j)
                points.append((x, y))
                dx, dy = .8 * dx + .2 * a, .8 * dy + .2 * b
                n = math.hypot(dx, dy)
                dx, dy = dx / n, dy / n
            sides.append(points)
        P = [*sides[1][::-1], (x0, y0), *sides[0]]
        for a, b in _smooth(P, LONG * max(W, H)):
            Q, n = P[a:b], min(12, (b - a) // 5)  # a dozen points, each the middle of its neighbours
            step = len(Q) / n
            out.append([tuple(sum(v) / len(v) / k for v in zip(*Q[round(s * step):round((s + 1) * step)])) for s in range(n)])
    return out


def soft(im):
    """How blurred the sharpest edges of an image are, in its pixels (one standard deviation): .5 for a sharp photo, much more
    when it is out of focus, or was enlarged. No click in it is worth less than about that."""
    from PIL import ImageChops
    im, sharp = im.convert("L"), 0
    W, H = im.size
    if min(W, H) < 10:  # an icon: too few pixels to tell a blur from an edge
        return .4
    for u, v in ((1, 0), (0, 1)):
        step = []
        for d in (1, 8):  # what the light changes by from one pixel to the next, and across the whole edge: a blur spreads it
            under = list(itertools.accumulate(ImageChops.difference(im.crop((0, 0, W - d * u, H - d * v)), im.crop((d * u, d * v, W, H))).histogram()))
            top, half = (next(f for f, n in enumerate(under) if n >= share * under[-1]) for share in (.998, .5))
            noise = 4.6 * half if d == 1 else noise  # as far above the middle, in pure noise
            step.append(math.sqrt(max(0, top * top - noise * noise)))
        sharp = max(sharp, step[0] / max(1, step[1]))
    return next((s / 20 for s in range(8, 120) if math.erf(.354 / s * 20) / math.erf(2.83 / s * 20) < sharp), 6)


def _smooth(P, least):
    """The parts of a chain that bow one way like the arc of a circle, and no more: a straight thing through a lens does."""
    todo = [(0, len(P))]
    while todo:
        a, b = todo.pop()
        if b - a < 25 or math.dist(P[a], P[b - 1]) < least:
            continue
        (ax, ay), (bx, by) = P[a], P[b - 1]
        n = math.hypot(bx - ax, by - ay)
        T = [(((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / n / n, ((x - ax) * (by - ay) - (y - ay) * (bx - ax)) / n) for x, y in P[a:b]]
        w = sum((t * (1 - t)) ** 2 for t, _ in T) or 1
        bow = sum(e * t * (1 - t) for t, e in T) / w
        off = [abs(e - bow * t * (1 - t)) for t, e in T]
        worst = max(range(len(off)), key=off.__getitem__)
        if off[worst] < 1.6 and abs(bow) / 4 < .12 * n:
            yield a, b
        elif 0 < worst < len(off) - 1:
            todo += [(a, a + worst), (a + worst, b)]
        else:
            todo.append((a + 1, b - 1))


def _off(L, bend, image, tube, middle):
    """How far a line is from straight once the lens is unbent, in pixels of the image as it is: the root of the mean square."""
    P = [unbent(u - middle[0], v - middle[1], bend, image[0], tube) for u, v in L]
    n = len(P)
    mx, my = sum(p[0] for p in P) / n, sum(p[1] for p in P) / n
    a = sum((x - mx) ** 2 for x, _ in P)
    b = sum((y - my) ** 2 for _, y in P)
    c = sum((x - mx) * (y - my) for x, y in P)
    least = (a + b) / 2 - math.hypot((a - b) / 2, c)
    long = math.dist(L[0], L[-1]) / (math.dist(P[0], P[-1]) or 1)  # what unbending enlarges does not count for more
    return math.sqrt(max(least, 0) / n) * long


def apart(a, b, image, centre=None):
    """How differently two lenses set an image right: the greatest gap between them round the image, once one is enlarged
    to match the other, as a share of the image. A lens is (bend, tube), see `camera.curve`."""
    W, H = image
    cu, cv = centre or (W / 2, H / 2)
    edge = [(x * W - cu, y * H - cv) for x, y in ((0, 0), (.25, 0), (.5, 0), (.75, 0), (1, 0), (1, .5), (1, 1), (.75, 1), (.5, 1), (.25, 1), (0, 1), (0, .5))]
    P, Q = ([unbent(u, v, bend, W, tube) for u, v in edge] for bend, tube in (a, b))
    k = sum(x * X + y * Y for (x, y), (X, Y) in zip(P, Q)) / (sum(X * X + Y * Y for X, Y in Q) or 1)
    return max(math.hypot(x - k * X, y - k * Y) / (math.hypot(x, y) or 1) * math.hypot(*e) for (x, y), (X, Y), e in zip(P, Q, edge)) / max(W, H)


def _uneven(L):
    """How unevenly a line is read, in pixels: what is left of it off a smooth curve, whatever the lens."""
    (ax, ay), (bx, by) = L[0], L[-1]
    n = math.hypot(bx - ax, by - ay) or 1
    T = [([t ** i for i in range(4)], ((x - ax) * (by - ay) - (y - ay) * (bx - ax)) / n) for x, y in L for t in [((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / n / n]]
    q = _solve([[sum(f[i] * f[j] for f, _ in T) for j in range(4)] for i in range(4)], [sum(f[i] * e for f, e in T) for i in range(4)])
    return math.sqrt(sum((e - sum(a * b for a, b in zip(q, f))) ** 2 for f, e in T) / (len(T) - 4))


def _fine(lines, side):
    """How far from straight a straight thing may be read in this image, in its pixels: the image says it, sharp or not."""
    k, E = max(1, side / SIDE), sorted(_uneven(L) for L in lines if len(L) > 7 and L[0] != L[-1])
    return min(STILL * k, max(EVEN * k, 3 * E[len(E) // 2])) if E else STILL * k


def _name(bend, tube):
    return {"lens": "cylinder" if tube > 0 else "fisheye", "focal_px": abs(tube)} if tube else {"distortion": bend}


def _find(many, image, middle, kinds, fine):
    """The best lens (bend, tube), and all those tried with their cost."""
    W, H = image
    side, tried = max(W, H), {}

    def cost(*lens):
        if lens not in tried:
            tried[lens] = sum(w * (e * e / (1 + e * e)) for L, w in many for e in [_off(L, lens[0], image, lens[1], middle) / fine])
        return tried[lens]

    def best(tries, make, step):
        x = min(tries, key=lambda x: cost(*make(x)))
        while step > 1e-3:
            x = min((x - step, x, x + step), key=lambda x: cost(*make(x)))
            step /= 2
        return cost(*make(x)), make(x)
    half, found = (W / side) ** 2, [(cost(0, 0), (0, 0))]  # the bend is told in half widths: one lens has one bend held upright or level
    if "flat" in kinds:
        low = best([k / 50 for k in range(-25, 6)], lambda x: (x * half, 0), .01)
        found.append((low[0] * 1.05 + .02, low[1]))  # the plainer one, unless the other is clearly better
    for kind, sign in (("cylinder", 1), ("fisheye", -1)):  # told by the turn the long side holds
        if kind in kinds:
            low = best([k / 10 for k in range(3, 31)], lambda x: (0, sign * side / max(x, .05)), .05)
            found.append((low[0] * 1.15 + .02, low[1]))
    return min(found)[1], tried


def _things(many, side):
    """Which lines show the same thing, the longest first: the two edges of a post bow alike and tell no more than one."""
    def off(p, L):
        out = math.inf
        for (ax, ay), (bx, by) in zip(L, L[1:]):
            n = (bx - ax) ** 2 + (by - ay) ** 2 or 1
            t = max(0, min(1, ((p[0] - ax) * (bx - ax) + (p[1] - ay) * (by - ay)) / n))
            out = min(out, math.hypot(p[0] - ax - t * (bx - ax), p[1] - ay - t * (by - ay)))
        return out
    first, of = [], []
    for L, _ in many:
        n = next((n for n, F in enumerate(first) if all(off(p, F) < NEAR * side for p in L)), len(first))
        if n == len(first):
            first.append(L)
        of.append(n)
    return of


def find(lines, image, sure=(), centre=None, kinds=("flat", "cylinder", "fisheye"), things=3):
    """The lens that makes these lines straight: {"lens", "focal_px"} for a curved one, or {"distortion"}. `sure` are lines
    known to be straight. Without any, `things` different ones at least must agree. With `known`: whether the lines settle it: every lens they do not rule out is close to this one
    (`doubt`: how differently the farthest one sets the image right, as a share of it), so that using it can only do good; how many lines agree; `odd`: they are nearly straight and no more, this lens is
    of another kind; how far they were from straight, and are left, in pixels."""
    W, H = image
    side, middle = max(W, H), centre or (W / 2, H / 2)
    many = [(L, math.dist(L[0], L[-1]) / side * w) for group, w in ((sure, 4), (lines, 1)) for L in group if len(L) > 2]
    many.sort(key=lambda m: -m[1])
    of = _things(many, side)
    many = [(L, w / of.count(n)) for (L, w), n in zip(many, of)]
    fine = _fine([L for L, _ in many], side)
    (bend, tube), tried = _find(many, image, middle, kinds, fine)
    if many and (tried[0, 0] < tried[bend, tube] + RIVAL or apart((bend, tube), (0, 0), image, centre) < SURE / 4):  # nothing says it needs setting right
        bend = tube = 0
    doubt = max(apart((bend, tube), other, image, centre) for other, c in tried.items() if c < tried[bend, tube] + RIVAL) if many else 1
    size = apart((bend, tube), (0, 0), image, centre)
    before, after = ([_off(L, b, image, t, middle) for L, _ in many] for b, t in ((0, 0), (bend, tube)))
    hold = [n for n, e in enumerate(after) if e < 1.5 * fine]
    worst = lambda E: round(max((E[n] for n in hold), default=0), 1)
    near, half = (sum(w for (_, w), e in zip(many, after) if e < k * fine) for k in (4, .5))
    odd = bool(size) and near - half > ODD * near  # a path curves by any amount: many edges bent by a hair tell another lens
    told = sum(many[n][1] for n in hold)  # what holds it: lines as long, together, as the image, and most of those there are
    return {**_name(round(bend, 4), round(tube, 1)),
            "known": told > .5 and not odd and (bool(sure) or len({of[n] for n in hold}) >= things) and (doubt < SURE or doubt < size / 2), "doubt": round(doubt, 4), "lines": len(hold), "of": len(many), "bent_px": worst(before), "left_px": worst(after), "odd": odd, "fine": 1.5 * fine}


def straighten(lines, image, kind=None, focal=0, centre=None):
    """The bend of a lens that makes straight things straight, from points clicked along them in the image: three or more
    each, long ones, close to the edges. None is given when the lines do not settle it, nor for an image drawn on a cylinder,
    whose bend is that of its cylinder. With it, how far the lines were from straight and how far they are left, in pixels."""
    tube, middle = curve(kind, focal), centre or (image[0] / 2, image[1] / 2)
    r = {"known": True} if kind else find(lines, image, (), centre, ("flat",), 1)
    use = r.get("distortion", 0) if r["known"] else 0
    worst = lambda bend, tube: round(max((_off(L, bend, image, tube, middle) for L in lines if len(L) > 2), default=0), 1)
    return {"distortion": use, "bend_px": worst(0, 0), "left_px": worst(use, tube), "known": r["known"]}


def read(source):
    """A photo as a camera wrote it: upright, no larger than it need be and without the rest of what a phone writes in it (where
    it was taken…). Returns the image, and what the phone says of its lens: {"device", "known": {"focal_px"}}, and how much it was `shrunk`."""
    from PIL import Image, ImageOps
    try:
        im = Image.open(source, formats=("JPEG", "PNG"))
        whole = max(im.size)
        im.draft("RGB", (MOST, MOST))  # a JPEG of 100 megapixels is read at half its size: a quarter of the memory
        im.load()
    except (OSError, SyntaxError, Image.DecompressionBombError) as e:
        raise ValueError(f"not a photo that can be read: {e}") from None
    say, told = im.getexif(), {}
    more = say.get_ifd(0x8769)
    im = ImageOps.exif_transpose(im).convert("RGB")
    im.info.clear()  # a comment or a description would be written again with the image
    im.thumbnail((MOST, MOST), 1, reducing_gap=3)
    if max(im.size) < whole:
        told["shrunk"] = max(im.size) / whole
    try:
        same, real = float(more.get(0xA405) or 0), float(more.get(0x920A) or 0)  # as on 35 mm film, whose diagonal is 43.27 mm; and in mm
    except (TypeError, ValueError, ZeroDivisionError):
        same = real = 0
    if 5 < same < 2000:
        f = same / 43.27 * math.hypot(*im.size)
        told["known"] = {"focal_px": [round(f, 1), round(.05 * f, 1)]}
    if name := " ".join(str(say.get(k) or "").strip(" \0") for k in (0x10F, 0x110)).strip():
        told["device"] = f"{name}{f' {real:g} mm' if real else ''}{f' ({same:g})' if same else ''}"[:80]
    return im, told


def right(image, lens):
    """How an image is set right: the size it takes, the way of a pixel there and back, and how much larger its middle is."""
    (W, H), (bend, tube) = image, lens
    edge = [unbent(u, v, bend, W, tube) for u, v in ((W / 2, 0), (0, H / 2), (W / 2, H / 2))]
    X, Y = max(abs(p[0]) for p in edge), max(abs(p[1]) for p in edge)
    far = abs(tube) * math.tan(math.radians(WIDEST / 2)) if tube else math.inf
    X, Y = min(X, far, W), min(Y, far, H)  # twice as large at most
    k = min(1, MOST / 2 / max(X, Y))
    size = round(2 * X * k), round(2 * Y * k)
    x0, y0 = size[0] / 2, size[1] / 2

    def to(p):
        u, v = unbent(p[0] - W / 2, p[1] - H / 2, bend, W, tube)
        return [round(x0 + u * k, 2), round(y0 + v * k, 2)]

    def back(p):
        q = bent((p[0] - x0) / k, (p[1] - y0) / k, bend, W, tube)
        return q and [W / 2 + q[0], H / 2 + q[1]]
    return size, to, back, k


def redrawn(im, lens):
    from PIL import Image
    size, _, back, _ = right(im.size, lens)
    n = 80
    X, Y = ([round(v * i / n) for i in range(n + 1)] for v in size)
    at = [[back((x, y)) or (-9, -9) for x in X] for y in Y]
    return im.transform(size, Image.MESH, [((X[i], Y[j], X[i + 1], Y[j + 1]), (*at[j][i], *at[j + 1][i], *at[j + 1][i + 1], *at[j][i + 1])) for i in range(n) for j in range(n)], Image.BICUBIC)


def sharper(im, p, reach):
    """The corner or the edge an image shows close to a click, to a fraction of a pixel: {"image", "kind", "moved_px"}, or None
    when nothing sharp is within `reach` pixels. On an edge, only the way across it can be told: the click slides no farther."""
    from PIL import ImageFilter
    R = math.ceil(reach) + 8
    x0, y0 = math.floor(p[0]) - R, math.floor(p[1]) - R
    side = 2 * R + 1
    if x0 < 0 or y0 < 0 or x0 + side > im.width or y0 + side > im.height:
        return None
    B = im.convert("L").crop((x0, y0, x0 + side, y0 + side)).filter(ImageFilter.GaussianBlur(1)).tobytes()
    G = [(i + .5, j + .5, (B[j * side + i + 1] - B[j * side + i - 1]) / 2, (B[(j + 1) * side + i] - B[(j - 1) * side + i]) / 2) for j in range(1, side - 1) for i in range(1, side - 1)]
    here = x, y = p[0] - x0, p[1] - y0
    for _ in range(12):  # the point all the slopes around turn about: a corner is where the edges meet
        a = b = c = u = v = w = 0
        for gx, gy, dx, dy in G:
            if (d := (gx - x) ** 2 + (gy - y) ** 2) < 49:
                k = d * math.exp(-d / 12.5)  # the tip itself is rounded by the image: its two sides tell it
                a, b, c, w = a + k * dx * dx, b + k * dx * dy, c + k * dy * dy, w + k
                u, v = u + k * (dx * dx * (gx - x) + dx * dy * (gy - y)), v + k * (dx * dy * (gx - x) + dy * dy * (gy - y))
        half = math.hypot((a - c) / 2, b)
        most, least = (a + c) / 2 + half, (a + c) / 2 - half
        if not w or most / w < 9:  # hardly any change of light: sky, lawn
            return None
        if corner := least > .12 * most:
            det = a * c - b * b
            step = (c * u - b * v) / det, (a * v - b * u) / det
        else:
            t = .5 * math.atan2(2 * b, a - c)  # across the edge
            along = (u * math.cos(t) + v * math.sin(t)) / most
            step = along * math.cos(t), along * math.sin(t)
        x, y = x + step[0], y + step[1]
        if math.dist((x, y), here) > reach:
            return None
        if math.hypot(*step) < .01:
            break
    else:
        return None
    return {"image": [round(x0 + x, 2), round(y0 + y, 2)], "kind": "corner" if corner else "edge", "moved_px": round(math.dist((x, y), here), 2)}


def trace(im, P):
    """The edge that runs from one end to the other of what is shown, point by point: `P` is its two ends, or a few points
    along it, each good to a hundredth of the image. It may bow, as a straight thing does through a lens."""
    from PIL import ImageFilter
    k = min(1, 2 * SIDE / max(im.size))
    g = im.convert("L").resize((round(im.width * k), round(im.height * k)), 1, reducing_gap=3).filter(ImageFilter.GaussianBlur(1))
    W, H, B = *g.size, g.tobytes()

    def light(x, y):
        x, y = max(0, min(W - 1.001, x)), max(0, min(H - 1.001, y))
        i, j = int(x), int(y)
        a, b, n = x - i, y - j, j * W + i
        return (B[n] * (1 - a) + B[n + 1] * a) * (1 - b) + (B[n + W] * (1 - a) + B[n + W + 1] * a) * b
    P = [(u * k, v * k) for u, v in P]
    (ax, ay), (bx, by) = P[0], P[-1]
    long = math.hypot(bx - ax, by - ay)
    if long < 30:
        raise ValueError("too short to tell a bend: show something longer")
    tx, ty = (bx - ax) / long, (by - ay) / long
    at = lambda t, e: (ax + t * long * tx - e * ty, ay + t * long * ty + e * tx)  # along, and aside
    step = lambda t, e: light(*at(t, e + 1)) - light(*at(t, e - 1))
    near = max(4, .01 * max(W, H))
    T = [(i + .5) / 32 for i in range(32)]
    if len(P) > 2:  # the points between its ends tell how it bows
        L = [(((x - ax) * tx + (y - ay) * ty) / long, (y - ay) * tx - (x - ax) * ty) for x, y in P[1:-1]]
        bow = sum(e * t * (1 - t) for t, e in L) / (sum((t * (1 - t)) ** 2 for t, _ in L) or 1)
        bows = [bow + d * near for d in (-2, -1, 0, 1, 2)]
    else:
        bows = [b * long / 100 for b in range(-60, 61, 2)]
    table = {}

    def told(p):
        a, b, bow = p
        s = 0
        for n, t in enumerate(T):
            e = round((a * (1 - t) + b * t + bow * t * (1 - t)) * 2)
            if (n, e) not in table:
                table[n, e] = max(-25, min(25, step(t, e / 2)))  # one strong thing across it does not carry the rest
            s += table[n, e]
        return abs(s)
    ends = [near * d / 4 for d in range(-4, 5)]
    best = max(((a, b, c) for a in ends for b in ends for c in bows), key=told)
    d = near / 4
    while d > .2:
        best = max(((best[0] + a, best[1] + b, best[2] + c) for a in (-d, 0, d) for b in (-d, 0, d) for c in (-4 * d, 0, 4 * d)), key=told)
        d /= 2
    sign, out = 1 if sum(step(t, best[0] * (1 - t) + best[1] * t + best[2] * t * (1 - t)) for t in T) > 0 else -1, []
    for t in T:  # each place on its own, close by: where the light changes most
        e0 = best[0] * (1 - t) + best[1] * t + best[2] * t * (1 - t)
        S = [(sign * step(t, e0 + d / 4), d / 4) for d in range(-10, 11)]
        top = max(range(len(S)), key=S.__getitem__)
        if S[top][0] > 4 and 0 < top < len(S) - 1:
            a, b, c = S[top - 1][0], S[top][0], S[top + 1][0]
            out.append((t, e0 + S[top][1] + (a - c) / 8 / ((a + c - 2 * b) or -1)))
    if len(out) < 12:
        raise ValueError("no clear edge from one end to the other: show its ends more closely, or another thing")
    fit = lambda Q: _solve([[sum(f(t) * h(t) for t, _ in Q) for h in F] for f in F], [sum(f(t) * e for t, e in Q) for f in F])
    F = (lambda t: 1 - t, lambda t: t, lambda t: t * (1 - t))
    for _ in range(3):
        q = fit(out)
        far = [abs(e - sum(a * f(t) for a, f in zip(q, F))) for t, e in out]
        keep = max(.8, 2.5 * sorted(far)[len(far) // 2])
        out = [o for o, d in zip(out, far) if d < keep]
    return [[round(v / k, 2) for v in at(t, e)] for t, e in out]


# --- the photos of a site: the file of a photo is the image set right, `<id>.asis` keeps it as it was taken

def _was(c):
    """The size a photo had as taken, and the lens (bend, tube) it was set right from."""
    w = c.get("was") or {"image": c["image"]}
    return w["image"], (w.get("distortion", 0), curve(w.get("lens"), w.get("focal_px", 0)))


def stored(path):
    """A photo of the site as the page shows it: a file put there by other means may still say how the phone was held."""
    from PIL import Image, ImageOps
    return ImageOps.exif_transpose(Image.open(path, formats=("JPEG", "PNG"))).convert("RGB")


def original(folder, c):
    path = os.path.join(folder, c["id"])
    return stored(path + ".asis" if "was" in c else path)


@functools.lru_cache(maxsize=64)
def _edges(path, _when):
    im = stored(path)
    return edges(im), soft(im)


def replace(folder, c, im, joins=()):
    """Another image of the same fixed camera in the place of a photo: set right the same way, and what is clicked stays. `joins`:
    where it was put together, in pixels of `im`."""
    path, (size, lens) = os.path.join(folder, c["id"]), _was(c)
    c["joins"] = [[[u * size[0] / im.width, v * size[1] / im.height] for u, v in L] for L in joins]
    if "was" in c:
        to = right(size, lens)[1]
        c["joins"] = [[to(p) for p in L] for L in c["joins"]]
    if not joins:
        del c["joins"]
    im = im if list(im.size) == list(size) else im.resize(size)
    for name, i in ([(path + ".asis", im), (path, redrawn(im, lens))] if "was" in c else [(path, im)]):
        i.save(name + ".new", "JPEG", quality=95)
        os.replace(name + ".new", name)


def apply(folder, c, lens):
    """Sets one photo right from the image as it was taken, whatever was done before; what is clicked in it follows."""
    image, old = _was(c)
    if lens == old:
        return
    path = os.path.join(folder, c["id"])
    if "was" not in c:
        shutil.copyfile(path, path + ".new")
        os.replace(path + ".new", path + ".asis")
    (_, _, back, k0), (size, to, _, k) = right(image, old), right(image, lens)
    if not any(lens):
        os.replace(path + ".asis", path)
        c.pop("was", None)
    else:
        redrawn(original(folder, {**c, "was": True}), lens).save(path + ".new", "JPEG", quality=95)
        os.replace(path + ".new", path)
        c["was"] = {"image": image, **_name(*lens)}
    move = lambda p: to(back(p) or p) if any(lens) else [round(v, 2) for v in back(p) or p]
    for p in c.get("marks", []) + c.get("points", []):
        p["image"] = move(p["image"])
    for name in ("lines", "uprights", "joins"):
        if name in c:
            c[name] = [[move(p) for p in L] for L in c[name]]
    c["image"], known = list(size) if any(lens) else image, c.setdefault("known", {})
    if "focal_px" in known:
        known["focal_px"] = [round(v * k / k0, 1) for v in known["focal_px"]]
    if lens[1]:  # the radius that sets it right is its focal length
        known["focal_px"] = [round(abs(lens[1]) * k, 1), round(.05 * abs(lens[1]) * k, 1)]
    elif old[1]:
        known.pop("focal_px", None)
    if not known:
        del c["known"]
    if "focal_px" in c:
        c["focal_px"] = c["focal_px"] * k / k0
        c["distortion"] = 0
    c.pop("lens", None)


def settle(folder, P, c, asked=None):
    """Sets a photo right, with those of the same device, from the straight things they show: the edges found in them, and the
    lines given. `asked`: `straight`, `upright` (lines of two ends or more, followed along their edge), `sure`, `wrong` (numbers of
    lines found: straight in reality, or not), `kind` of lens, `confirm` (set right even if the lines do not settle it), `undo`.
    A `kind` that is told stands, whatever the lines say: when they do not tell how strong it is, the image stays as it is and the
    adjustment finds it from the marks. `settled` of a photo notes whether its lens is known. `click_px` is given for a poor image, small or blurred: what a click
    in it is good to at best."""
    b = asked or {}
    if c.get("view") == "above" or c.get("cropped"):
        raise ValueError("a view from above has no lens to set right" if c.get("view") else "the middle of its lens is unknown, it was cropped: adjust finds its lens with the marks")
    image, now = _was(c)
    for o in P:
        path = os.path.join(folder, o["id"])
        if "was" not in o and os.path.exists(path + ".asis"):  # stopped before the list was written: back to the image as taken
            os.replace(path + ".asis", path)
    here = stored(os.path.join(folder, c["id"])) if b.get("straight") or b.get("upright") else None
    for name, given in (("lines", b.get("straight")), ("uprights", b.get("upright"))):
        for L in given or []:
            c.setdefault(name, []).append(trace(here, L))
    if b.get("undo"):  # and what was shown to set it right
        for name in ("lines", "uprights", "lens", "settled"):
            c.pop(name, None)
    same = [c] + [o for o in P if o is not c and c.get("device") and o.get("device") == c["device"] and o.get("view") != "above" and not o.get("cropped")]
    alike = [o for o in same if _was(o)[0] == image]
    turned = [o for o in same if _was(o)[0] == image[::-1] != image]  # held the other way: the same lens, but for a cylinder

    def seen(o):
        path = os.path.join(folder, o["id"] + (".asis" if "was" in o else ""))
        return _edges(path, os.stat(path).st_mtime_ns)
    (mine, blur), back = seen(c), right(image, now)[2]
    if n := next((n for n in [*b.get("sure", []), *b.get("wrong", [])] if not 1 <= n <= len(mine)), None):
        raise ValueError(f"no line {n}: they go from 1 to {len(mine)}")
    to = right(image, now)[1] if any(now) else lambda p: [round(v, 2) for v in p]
    for n in b.get("sure", []):
        c.setdefault("lines", []).append([to(p) for p in mine[n - 1]])
    out = {*b.get("sure", []), *b.get("wrong", [])}
    found = [L for n, L in enumerate(mine) if n + 1 not in out] + [L for o in alike[1:8] for L in seen(o)[0]]
    hand = [[q for p in L if (q := (right(image, _was(o)[1])[2](p) if any(_was(o)[1]) else p))] for o in alike for L in o.get("lines", []) + o.get("uprights", [])]
    kind = b.get("kind") or c.get("lens") or next((o["lens"] for o in alike if "lens" in o and "was" not in o), None)  # told for its device
    if kind != "cylinder":
        found += [[(v, u) for u, v in L] for o in turned[:max(0, 8 - len(alike))] for L in seen(o)[0]]
    if "lens" in c and "focal_px" in c.get("known", {}):  # an image of a camera already fitted
        r = {"lens": c["lens"], "focal_px": c["known"]["focal_px"][0], "known": True}
    else:
        r = find(found, image, hand, kinds=(kind,) if kind else ("flat", "cylinder", "fisheye"))
    lens = r.get("distortion", 0), curve(r.get("lens"), r.get("focal_px", 0))
    went = b.get("confirm") or r["known"]
    if not (went or kind or any(now)) and (o := next((o for o in same[1:] if o.get("settled") and (o in alike or o in turned and _was(o)[1][1] <= 0)), None)):  # these say nothing: the lens its device already has
        (size, (bend, tube)), went = _was(o), True
        lens = round(bend * (image[0] / size[0]) ** 2, 4), tube
        r = {**{k: r[k] for k in ("lines", "of")}, **_name(*lens), "known": True}
    use = (0, 0) if b.get("undo") else lens if went else now
    told = bool(kind) and not b.get("undo") and not any(use)
    for o in same:
        size = _was(o)[0]
        if size == image:
            apply(folder, o, use)
        elif max(size) == max(image) and use[1] <= 0:  # the same, held upright: the bend is told in half widths
            apply(folder, o, (round(use[0] * (size[0] / image[0]) ** 2, 4), use[1]))
        else:
            continue
        if b.get("undo"):  # all are back as taken: none of them can tell the lens of the others
            o.pop("settled", None)
        if told and "was" not in o:
            o.pop("lens", None)
            if kind != "flat":
                o["lens"] = kind
                if "distortion" in o:
                    o["distortion"] = 0
        if not b.get("undo"):
            o["settled"] = bool(went or told or "was" in o)
    _, show, _, large = right(image, use) if any(use) else (image, lambda p: p, None, 1)
    fine = r.get("fine", 1.5 * STILL * max(1, max(image) / SIDE))
    middle = (image[0] / 2, image[1] / 2)
    return {"photo": c["id"], "settled": bool(went or told or b.get("undo")), **({"told": kind} if told and not r["known"] else {}), "corrected": any(use), **({"click_px": round(max(1, blur * large), 1)} if blur > SOFT or max(image) < SIDE else {}), "with": [o["id"] for o in same[1:]], **{k: r[k] for k in ("lens", "distortion", "doubt", "lines", "of", "bent_px", "left_px", "odd") if k in r},
            "found": [{"n": n + 1, "agrees": _off(L, lens[0], image, lens[1], middle) < fine, "points": [show(p) for p in L]} for n, L in enumerate(mine)]}
