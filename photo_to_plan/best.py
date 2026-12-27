"""The images of a fixed camera worth clicking in, among all it recorded: those in which most can be read. A camera that does
not move shows the same place at any hour, so one image can lend what another hides or burns."""
import itertools
import math
import time

SIDE = 640  # pixels across, to judge an image: enough for its edges
TILES = (32, 18)
SAME = .25  # two parts of images whose shapes differ by less than this share show the same thing
SHAPE = 10  # levels of grey: a shape is lighter or darker than what is around by this much
PLAIN = 50  # of 255: a part with fewer shapes than this is bare
REACH = 5  # parts: how far apart the outlines of one thing may be
STARTS = 5  # images tried to start from, the best ones
DONORS = 40  # images tried for each piece, those that could add the most
STEP = 240  # seconds: a long recording is looked at this often


def moments(spans, people, most, hours=range(24), changes=()):
    """Which recorded moments to look at: at most `most`, spread over the days, at these `hours` of the day. Those just before and after
    something came or went (`changes`, moments too) go first, for up to half of them: a yard is empty for a few seconds. None when a person was there. `spans`, `people`: [[start, end]], in seconds."""
    every = set()
    for a, b in spans:
        n = max(1, math.ceil((b - a) / STEP))
        every.update(a + (b - a) * k / n + min(2, (b - a) / 2) for k in range(n))
    good = lambda T: sorted(t for t in T if time.gmtime(t).tm_hour in hours and not any(a - 5 <= t <= b + 5 for a, b in people))
    spread = lambda T, most: T[(n := max(1, math.ceil(len(T) / max(1, most)))) // 2::n]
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
    then its shapes, lighter or darker than what is around, which the hour and the weather hardly change."""
    from PIL import Image, ImageChops, ImageFilter
    g = im.convert("L").resize((SIDE, round(SIDE * im.height / im.width)), Image.BILINEAR)
    part = lambda m: m.resize(TILES, Image.BOX).tobytes()
    lost = part(g.point(lambda v: 255 * (v >= 250 or v <= 6)))
    sharp = part(g.filter(ImageFilter.FIND_EDGES).crop((1, 1, g.width - 1, g.height - 1)).point(lambda v: 255 * (v > 24)))
    s = g.resize((SIDE // 2, g.height // 2), Image.BOX).filter(ImageFilter.GaussianBlur(2))  # gravel and leaves become plain
    shapes = ImageChops.subtract(s, s.filter(ImageFilter.BoxBlur(10)), 1, 128).point(lambda v: 0 if v < 128 - SHAPE else 255 if v > 128 + SHAPE else 128)
    return [(255 - a) / 255 * min(1, b / 40) for a, b in zip(lost, sharp)], shapes, part(shapes.point(lambda v: 255 * (v != 128))), lost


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
    for i, (t, (_, a, p, _)) in enumerate(looks):
        for j, (u, (_, b, q, _)) in enumerate(looks[:i]):
            for k, d in enumerate(ImageChops.difference(a, b).resize(TILES, Image.BOX).tobytes()):
                if d < SAME * max(p[k], q[k], 100):
                    first[i][k], last[i][k], first[j][k], last[j][k] = min(first[i][k], u), max(last[i][k], u), min(first[j][k], t), max(last[j][k], t)
    long = [max(b[k] - a[k] for a, b in zip(first, last)) for k in range(n)]
    ways = {(y * W + x) for x0, y0, w, h in boxes for x in range(max(0, round(x0 * W)), min(W, round((x0 + w) * W))) for y in range(max(0, round(y0 * H)), min(H, round((y0 + h) * H)))}
    bare = {k for k in ways if sum(some[k] <= PLAIN and lost[k] < 64 for _, (_, _, some, lost) in looks) >= max(2, len(looks) / 50)}
    out = []
    for (_, (clear, _, some, _)), a, b in zip(looks, first, last):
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


def cuts(looks, worths, most, least=.03):
    """How to make the best image with as few cuts as can be: the image to start from, then the pieces to take from others,
    [(image, left, top, right, bottom)] in parts. A piece is one large rectangle, taken only when it adds `least` of the image
    or more, and cut where both images show the same thing: never through a car. Its worth is that of `judged`."""
    from PIL import Image, ImageChops
    (W, H), n = TILES, TILES[0] * TILES[1]
    total = lambda v: [0, *itertools.accumulate(v)]
    order = sorted(range(len(worths)), key=lambda i: -sum(worths[i]))
    best = 0, order[0], []
    for start in order[:STARTS]:
        have, pieces, now = list(worths[start]), [], looks[start]
        shapes, some = now[1].copy(), list(now[2])
        while len(pieces) < most:
            top = None
            hope = sorted((i for i in order if i != start), key=lambda i: -sum(max(0, b - a) for a, b in zip(have, worths[i])))[:DONORS]
            for i in hope:
                other = looks[i]
                differ = [d >= SAME * max(p, q, 100) for d, p, q in zip(ImageChops.difference(shapes, other[1]).resize(TILES, Image.BOX).tobytes(), some, other[2])]
                gain = [b - a for a, b in zip(have, worths[i])]
                across = [total(differ[y * W:(y + 1) * W]) for y in range(H)]
                down = [total(differ[x::W]) for x in range(W)]
                rows = [total(gain[y * W:(y + 1) * W]) for y in range(H)]
                for x0 in range(W):
                    for x1 in range(x0 + 2, W + 1):
                        run = 0
                        sums = [0] + [run := run + r[x1] - r[x0] for r in rows]
                        for y0 in range(H - 1):
                            for y1 in range(y0 + 2, H + 1):
                                g = sums[y1] - sums[y0]
                                if g > (top[0] if top else least * n):
                                    # the edges of the image cut nothing
                                    cut = (across[y0][x1] - across[y0][x0] if y0 else 0) + (across[y1 - 1][x1] - across[y1 - 1][x0] if y1 < H else 0) + (down[x0][y1] - down[x0][y0] if x0 else 0) + (down[x1 - 1][y1] - down[x1 - 1][y0] if x1 < W else 0)
                                    if not cut:
                                        top = g, i, x0, y0, x1, y1
            if not top:
                break
            _, i, x0, y0, x1, y1 = top
            pieces.append(top[1:])
            k = shapes.width / W, shapes.height / H
            box = round(x0 * k[0]), round(y0 * k[1]), round(x1 * k[0]), round(y1 * k[1])
            shapes.paste(looks[i][1].crop(box), box)
            for y in range(y0, y1):
                have[y * W + x0:y * W + x1], some[y * W + x0:y * W + x1] = worths[i][y * W + x0:y * W + x1], looks[i][2][y * W + x0:y * W + x1]
        if (worth := sum(have) - least * n * len(pieces)) > best[0]:
            best = worth, start, pieces
    return best[1:]


def paste(im, pieces):
    """The image with these pieces of others in it, [(image, left, top, right, bottom)], their edges blended over a few pixels.
    Nothing is made up: every pixel is one of theirs, at its own place."""
    from PIL import Image, ImageFilter
    out, k = im.copy(), (im.width / TILES[0], im.height / TILES[1])
    for other, x0, y0, x1, y1 in pieces:
        m = Image.new("L", im.size)
        m.paste(255, (round(x0 * k[0]), round(y0 * k[1]), round(x1 * k[0]), round(y1 * k[1])))
        out.paste(other, (0, 0), m.filter(ImageFilter.GaussianBlur(k[0] / 8)))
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
