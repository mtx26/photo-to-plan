"""The images of a fixed camera worth clicking in, among all it recorded: those in which most can be read. A camera that does
not move shows the same place at any hour, so one image can lend what another hides or burns."""
import functools
import math
import time

SIDE = 640  # pixels across, to judge an image: enough for its edges
TILES = (32, 18)
SAME = .25  # two parts of images whose shapes differ by less than this share show the same thing
SHAPE = 10  # levels of grey: a shape is lighter or darker than what is around by this much
PLAIN = 50  # of 255: a part with fewer shapes than this is bare
REACH = 5  # parts: how far apart the outlines of one thing may be
STARTS = 8  # images tried to start from, the best ones
DONORS = 40  # images tried for each piece, those that could add the most
STEP = 240  # seconds: a long recording is looked at this often
DAY = 86400
AGAINST = 60  # images each one is compared with, to know the scenery
CUTS = (64, 36)  # parts a cut goes round: finer than those judged
BARE = 20  # of 255: a cut only passes where neither image shows more shapes than this


def moments(spans, people, most, hours=range(24), changes=()):
    """Which recorded moments to look at: at most `most`, as many from each day as can be (a day with much coming and going is
    recorded far more, and shows the same thing), at these `hours`. Those just before and after something came or went (`changes`,
    moments too) go first, for up to half of them: a yard is empty for a few seconds. None when a person was there.
    `spans`, `people`: [[start, end]], in seconds."""
    every = set()
    for a, b in spans:
        n = max(1, math.ceil((b - a) / STEP))
        every.update(a + (b - a) * k / n + min(2, (b - a) / 2) for k in range(n))
    good = lambda T: sorted(t for t in T if time.gmtime(t).tm_hour in hours and not any(a - 5 <= t <= b + 5 for a, b in people))

    def spread(T, most):
        days, out = {}, []
        for t in T:
            days.setdefault(t // DAY, []).append(t)
        for left, D in zip(range(len(days), 0, -1), sorted(days.values(), key=len)):  # what a quiet day leaves goes to the others
            n = min(len(D), (most - len(out)) // left)
            out += [D[(2 * k + 1) * len(D) // (2 * n)] for k in range(n)]
        return out
    first = spread(good({t + d for t in changes for d in (-1, 1) if any(a <= t + d <= b for a, b in spans)}), most // 2)
    return sorted({*first, *spread(good(every), most - len(first))})


def seeing(looks):
    """The hours of the day at which a camera sees best, from a few of its images: not the night, nor the sun in the lens."""
    by = {}
    for t, (clear, *_) in looks.items():
        by.setdefault(time.gmtime(t).tm_hour, []).append(sum(clear))
    mean = {h: sum(v) / len(v) for h, v in by.items()}
    return {h for h, v in mean.items() if v >= .85 * max(mean.values())}


def look(im):
    """What is kept of an image to judge it: the share of each part that is neither burnt nor black and shows something sharp,
    then its shapes, lighter or darker than what is around, which the hour and the weather hardly change, and its light."""
    from PIL import Image, ImageChops, ImageFilter
    g = im.convert("L").resize((SIDE, round(SIDE * im.height / im.width)), Image.BILINEAR)
    part = lambda m: m.resize(TILES, Image.BOX).tobytes()
    lost = part(g.point(lambda v: 255 * (v >= 250 or v <= 6)))
    sharp = part(g.filter(ImageFilter.FIND_EDGES).crop((1, 1, g.width - 1, g.height - 1)).point(lambda v: 255 * (v > 24)))
    s = g.resize((SIDE // 2, g.height // 2), Image.BOX).filter(ImageFilter.GaussianBlur(2))  # gravel and leaves become plain
    shapes = ImageChops.subtract(s, s.filter(ImageFilter.BoxBlur(10)), 1, 128).point(lambda v: 0 if v < 128 - SHAPE else 255 if v > 128 + SHAPE else 128)
    return [(255 - a) / 255 * min(1, b / 40) for a, b in zip(lost, sharp)], shapes, part(shapes.point(lambda v: 255 * (v != 128))), lost, g.resize(CUTS, Image.BOX).tobytes()


def judged(looks, boxes=()):
    """How much of each image can be used: what can be read of it, less what stands in front of the scenery. The scenery comes
    back at the very same pixels day after day; a parked car or a bin, once moved, never does. So a part of an image shows
    the scenery when it is found again over at least half as long a time as anything else seen there. Where the camera
    follows things (`boxes`: [left, top, width, height], 0 to 1) and the bare ground was seen, what stands out is one of them:
    a car often parked at one place is no scenery.
    `looks`: [(moment, look)]. Returns, for each, the share that can be used, and what each part of it is worth, 0 to 1."""
    from PIL import Image, ImageChops
    (W, H), n = TILES, TILES[0] * TILES[1]
    first, last = ([[t] * n for t, _ in looks] for _ in range(2))
    against = range(0, len(looks), max(1, math.ceil(len(looks) / AGAINST)))
    for i, (t, (_, a, p, *_)) in enumerate(looks):
        for j in against:
            u, (_, b, q, *_) = looks[j]
            for k, d in enumerate(ImageChops.difference(a, b).resize(TILES, Image.BOX).tobytes()):
                if d < SAME * max(p[k], q[k], 100):
                    first[i][k], last[i][k] = min(first[i][k], u), max(last[i][k], u)
    long = [max(b[k] - a[k] for a, b in zip(first, last)) for k in range(n)]
    ways = {(y * W + x) for x0, y0, w, h in boxes for x in range(max(0, round(x0 * W)), min(W, round((x0 + w) * W))) for y in range(max(0, round(y0 * H)), min(H, round((y0 + h) * H)))}
    bare = {k for k in ways if sum(some[k] <= PLAIN and lost[k] < 64 for _, (_, _, some, lost, _) in looks) >= max(2, len(looks) / 50)}
    out = []
    for (_, (clear, _, some, *_)), a, b in zip(looks, first, last):
        front = {k for k in range(n) if some[k] > PLAIN and (k in bare or b[k] - a[k] < long[k] / 2)}
        # the plain side of a car shows nothing by itself: what lies between its outlines goes with it
        row = lambda k, step, m: any(k + step * d in front for d in range(1, m + 1))
        inside = {k for k in range(n) if k not in front and row(k, -1, min(REACH, k % W)) and row(k, 1, min(REACH, W - 1 - k % W)) and row(k, -W, min(REACH, k // W)) and row(k, W, min(REACH, H - 1 - k // W))}
        front |= inside
        worth = [0 if k in front else c for k, c in enumerate(clear)]
        out.append((sum(worth) / n, worth))
    return out


def pick(seen, most, other):
    """The best of these images, then the best of those that show something else, a share `other` at least: a car gone, a gate
    open. `seen`: [(moment, share read, edges)]."""
    apart = lambda a, b: sum(abs(p - q) for p, q in zip(a, b)) / (sum(map(max, a, b)) or 1)
    out = []
    for s in sorted(seen, key=lambda s: -s[1]):
        if len(out) < most and all(apart(s[2], o[2]) >= other for o in out):
            out.append(s)
    return out


def _uncut(a, b):
    """The parts no cut may pass through: those where the two images do not show the same thing, or show something else than bare
    ground, grass or leaves."""
    from PIL import Image, ImageChops
    part = lambda m: m.resize(CUTS, Image.BOX).tobytes()
    full = [part(m.point(lambda v: 255 * (v != 128))) for m in (a, b)]
    return [d >= SAME * 100 or p > BARE or q > BARE for d, p, q in zip(part(ImageChops.difference(a, b)), *full)]


@functools.lru_cache(maxsize=None)
def _near(k):
    W, H = CUTS
    return [y * W + x for y in range(max(0, k // W - 1), min(H, k // W + 2)) for x in range(max(0, k % W - 1), min(W, k % W + 2))]


def _reached(todo, inside):
    """What hangs together with these parts, side by side, among those `inside`."""
    seen = set(todo)
    while todo:
        for n in _near(todo.pop()):
            if n in inside and n not in seen:
                seen.add(n)
                todo.append(n)
    return seen


def _islands(uncut):
    """What hangs together among these parts, each with the bare parts around it, and with all it cuts off from the rest."""
    left, out = {k for k, u in enumerate(uncut) if u}, []
    while left:
        one = _reached([next(iter(left))], left)
        left -= one
        beyond, most = set(range(len(uncut))) - {n for k in one for n in _near(k)}, set()
        while beyond:
            some = _reached([next(iter(beyond))], beyond)
            beyond -= some
            most = max(most, some, key=len)
        out.append(set(range(len(uncut))) - most)
    return out


def _edge(parts):
    """The parts of a piece that touch the rest of the image."""
    return [k for k in parts if any(n not in parts for n in _near(k))]


def cuts(looks, worths, most, light_most, least=.03):
    """How to make the best image with as few pieces as can be: the image to start from, then the pieces to take from others,
    [(image, parts of CUTS)]. A piece is a thing with what touches it, whole: its edge passes on bare ground only, where both
    images show the same, never through a thing. Taken when it adds `least` of the image or more; of those that add about as
    much, the one lit the same way: a piece whose light is `light_most` levels away on its edge is never taken. Worth: that of `judged`."""
    (W, H), (w, _), n = CUTS, TILES, TILES[0] * TILES[1]
    under = [k // W * TILES[1] // H * w + k % W * w // W for k in range(W * H)]  # the part judged that holds each of these
    each, order = n / (W * H), sorted(range(len(worths)), key=lambda i: -sum(worths[i]))
    best = 0, order[0], []
    for start in order[:STARTS]:
        have, pieces, shapes, light = [worths[start][u] for u in under], [], looks[start][1].copy(), list(looks[start][4])
        cost = 0
        while len(pieces) < most:
            gains = {i: [worths[i][u] - a for a, u in zip(have, under)] for i in order if i != start}
            hope = {i: each * sum(g for g in G if g > 0) for i, G in gains.items()}
            found, enough = [], least * n
            for i in sorted(gains, key=lambda i: -hope[i])[:DONORS]:
                if hope[i] <= enough:
                    break
                for one in _islands(_uncut(shapes, looks[i][1])):
                    g = each * sum(gains[i][k] for k in one)
                    if g > enough and len(one) < .9 * W * H:
                        off = sorted(abs(light[k] - looks[i][4][k]) for k in _edge(one))[int(.95 * (len(_edge(one)) - 1))]
                        if off <= light_most:
                            found.append((g, off, i, one))
                            enough = max(enough, .8 * g)
            if not found:
                break
            _, off, i, one = min((f for f in found if f[0] >= enough), key=lambda f: f[1])
            cost += least * n * (1 + 3 * off / light_most)  # the same light is worth a little more thing in front
            pieces.append((i, sorted(one)))
            shapes.paste(looks[i][1], (0, 0), mask(one, shapes.size))
            for k in one:
                have[k], light[k] = worths[i][under[k]], looks[i][4][k]
        if (worth := each * sum(have) - cost) > best[0]:
            best = worth, start, pieces
    return best[1:]


def lent(have, worth, parts):
    """What each part of an image is worth once a piece of another is in it."""
    (W, H), (w, h) = CUTS, TILES
    share = [0] * (w * h)
    for k in parts:
        share[k // W * h // H * w + k % W * w // W] += w * h / (W * H)
    return [a + (b - a) * s for a, b, s in zip(have, worth, share)]


def mask(parts, size):
    from PIL import Image
    m = bytearray(CUTS[0] * CUTS[1])
    for k in parts:
        m[k] = 255
    return Image.frombytes("L", CUTS, bytes(m)).resize(size, Image.NEAREST)


def paste(im, other, parts, most):
    """The image with one piece of another in it. Nothing is made up and nothing is mixed: every pixel is one of theirs, at its
    own place. The light of the piece is set to that around it by adding to it a value that changes slowly from one part to the
    next, so no detail goes. None when the join is doubtful: the light is too far apart there (`most` levels, of 255), or the two
    images, once set, do not show the same on both sides of the cut."""
    from PIL import Image, ImageChops, ImageStat
    if other.size != im.size:
        return None
    (W, H), parts = CUTS, set(parts)
    edge, a, b = _edge(parts), im.resize(CUTS, Image.BOX), other.resize(CUTS, Image.BOX)
    fields = []
    for A, B in zip(a.split(), b.split()):
        A, B = A.tobytes(), B.tobytes()
        by = {k: A[k] - B[k] for k in edge}
        if sorted(map(abs, by.values()))[int(.95 * (len(by) - 1))] > most:
            return None
        by = {k: sum(near) / len(near) for k in edge if (near := [by[n] for n in _near(k) if n in by])}
        now, inside = dict.fromkeys(range(W * H), sum(by.values()) / len(by)) | by, [k for k in parts if k not in by]
        for _ in range(60):  # from the edge inwards, evenly
            for k in inside:
                near = _near(k)
                now[k] = sum(now[n] for n in near) / len(near)
        for k in (n for e in edge for n in _near(e)):  # just outside, as just inside
            if k not in parts:
                near = [by[n] for n in _near(k) if n in by]
                now[k] = sum(near) / len(near)
        fields.append(Image.frombytes("L", CUTS, bytes(max(0, min(255, round(128 + now[k]))) for k in range(W * H))).resize(im.size, Image.BILINEAR))
    lit = ImageChops.add(other, Image.merge("RGB", fields), 1, -128)
    band = mask([n for e in edge for n in _near(e)], CUTS)
    if sum(ImageStat.Stat(ImageChops.difference(a, lit.resize(CUTS, Image.BOX)), band).mean) / 3 > most / 4:
        return None
    return Image.composite(lit, im, mask(parts, im.size))


def joins(parts, size):
    """Where the cut passes, in pixels: [[[u, v], ...]], one line for each turn round the piece."""
    (W, H), parts, go = CUTS, set(parts), {}
    for k in parts:
        x, y = k % W, k // W
        for a, b, n, border in (((x, y), (x + 1, y), k - W, y == 0), ((x + 1, y), (x + 1, y + 1), k + 1, x == W - 1), ((x + 1, y + 1), (x, y + 1), k + W, y == H - 1), ((x, y + 1), (x, y), k - 1, x == 0)):
            if not border and n not in parts:
                go.setdefault(a, []).append(b)
    out = []
    while go:
        ends = {b for B in go.values() for b in B}
        line = [next((a for a in go if a not in ends), next(iter(go)))]  # one that stops at the border first
        while line[-1] in go:
            line.append(go[line[-1]].pop())
            if not go[line[-2]]:
                del go[line[-2]]
        out.append([[round(x * size[0] / W, 1), round(y * size[1] / H, 1)] for x, y in line])
    return out


def moved(a, b, reach=12):
    """How far the camera turned between two of its images, in pixels of the first: the shift that lays their edges on each
    other best. None when it cannot be told: too little is seen in both."""
    from PIL import Image, ImageChops, ImageFilter, ImageStat
    if a.size != b.size:
        b = b.resize(a.size)

    def shift(size, at, reach):
        A, B = (im.convert("L").resize(size, Image.BILINEAR).filter(ImageFilter.GaussianBlur(1)).filter(ImageFilter.FIND_EDGES).point(lambda v: min(255, 6 * v)) for im in (a, b))
        box = (R := reach + 2 + max(map(abs, at)), R, size[0] - R, size[1] - R)
        A, best = A.crop(box), []
        for dx in range(at[0] - reach, at[0] + reach + 1):
            for dy in range(at[1] - reach, at[1] + reach + 1):
                best.append((ImageStat.Stat(ImageChops.multiply(A, B.crop((box[0] + dx, box[1] + dy, box[2] + dx, box[3] + dy)))).mean[0], dx, dy))
        best.sort(reverse=True)
        return best[0], sum(s for s, *_ in best) / len(best)

    small = SIDE, round(SIDE * a.height / a.width)
    (top, dx, dy), usual = shift(small, (0, 0), reach)
    if top <= 1.15 * usual:
        return None
    k = a.width / SIDE
    (_, dx, dy), _ = shift(a.size, (round(dx * k), round(dy * k)), math.ceil(k)) if k > 1 else ((0, dx, dy), 0)
    return math.hypot(dx, dy)
