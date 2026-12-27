"""Fitting a camera from what is clicked in its image: its direction, tilt, focal length, height and roll, the bend
of its lens, and where it stands on the plan.

Four kinds of evidence, each for what it tells best: known points (pixel and place), straight things (the lens
alone), lines of the plan seen in the image (walls, fences), and the people the camera saw (near or far, as tall).
"""
import math
import random

from .camera import Camera, curve, unbent

PARAMS = ("yaw_deg", "pitch_deg", "focal_px", "height_m", "roll_deg")
BEND_POINTS = 6  # with fewer points, the bend of the lens cannot be told from its focal length: it stays as given


def crooked(lines, bend, image, tube=0, centre=None):
    """How far from straight each clicked line is left once the lens is unbent: the worst of its points, in pixels."""
    W, H = image
    cu, cv = centre or (W / 2, H / 2)
    for L in lines:
        P = [unbent(u - cu, v - cv, bend, W, tube) for u, v in L]
        (ax, ay), (bx, by) = P[0], P[-1]
        n = math.hypot(bx - ax, by - ay) or 1
        yield max(abs((bx - ax) * (ay - y) - (ax - x) * (by - ay)) / n for x, y in P)


def drawn(cam, line):
    """A line of the plan as the camera draws it: its pixels, None where it is behind the camera."""
    P = []
    for a, b in zip(line, line[1:]):
        n = max(1, int(math.dist(a, b) / .5))  # a piece every half metre: the lens may bow the line
        P += [cam.project(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n + 1)]
    return P


def off_line(P, uv):
    """How far a clicked pixel is from a line as the camera draws it (`drawn`), in pixels; None if it draws none of it."""
    best = None
    for a, b in zip(P, P[1:]):
        if a and b:
            dx, dy = b[0] - a[0], b[1] - a[1]
            k = max(0, min(1, ((uv[0] - a[0]) * dx + (uv[1] - a[1]) * dy) / ((dx * dx + dy * dy) or 1)))
            d = math.hypot(uv[0] - a[0] - k * dx, uv[1] - a[1] - k * dy)
            best = d if best is None else min(best, d)
    return best


def tall(cam, box):
    """How tall a camera makes a person, from the box drawn round them ([left, top, width, height], 0 to 1 in the
    image): where the line of sight of the top of the box is as far as their feet. None when the feet are not on the ground."""
    u = (box[0] + box[2] / 2) * cam.W
    feet = cam.ground(u, (box[1] + box[3]) * cam.H)
    if not feet:
        return None
    d = cam._sight(u, box[1] * cam.H)
    flat = math.hypot(d[0], d[1])
    return cam.height + feet[2] / flat * d[2] if flat else None


def fit(camera, points, tries=40000, people=(), person_height_m=1.65, reach_m=0):
    """Direction, tilt, focal length, height and roll that best put the clicked points where they are.

    people: boxes drawn round people this camera saw ([left, top, width, height], 0 to 1), whole ones. Near or far,
    a person must come out about person_height_m tall: it tells height, tilt and focal length apart, which a few
    points on the ground cannot. Together the people weigh twice the points, however many they are.

    With BEND_POINTS points or more, the bend of the lens (`distortion`) is fitted with the rest, on the points and on
    the straight things clicked in the image (`lines` of the camera) together. The lines are the surer of the two: they
    show the lens alone, where the points also carry what is wrong in the plan, and a bend fitted on points alone
    twists the edges of the image to make up for it. So each line weighs as much as all the points, and four times finer.

    `along` of the camera: [{"image": [u, v], "line": [[x, y], ...]}], pixels clicked on something that lies somewhere
    along a line of the plan: the foot of a wall, of a fence. No post need be known: the pixel must fall on the line.
    Walls and fences are long and sure, where known points are few. Two of them count as one point.

    reach_m: how far the camera may be from where it was put on the plan. A camera drawn half a metre off sends the
    whole far end of its image to one side, which no direction, tilt or lens can make up for: with BEND_POINTS + 2
    points or more, the fit moves it too, the plan staying as it is. 0 leaves it where it is.

    camera: its position and image size, and any known value among PARAMS, taken as a first guess.
    points: [{"image": [u, v], "ground": [x, y]}], at least three, on the ground.
    Returns the camera with its fitted values, and the error of each point in metres.
    """
    if len(points) < 3:
        raise ValueError("at least three points are needed to fit a camera")
    people = people[::max(1, len(people) // 60)]  # sixty are enough, and keep the fit a matter of seconds
    W = camera["image"][0]
    cx = sum(p["ground"][0] for p in points) / len(points) - camera["x"]
    cy = sum(p["ground"][1] for p in points) / len(points) - camera["y"]
    guess = {"yaw_deg": math.degrees(math.atan2(cx, -cy)), "pitch_deg": 20, "focal_px": .7 * W, "height_m": 2.5, "roll_deg": 0}
    tube, lines, along = curve(camera.get("lens"), 1), camera.get("lines", []), camera.get("along", [])
    held = len(points) + len(along) // 2  # how much holds the camera
    # On a cylinder the straight things hold the focal length, its radius: no other bend is looked for.
    names = PARAMS + (("distortion",) if held >= BEND_POINTS and not tube else ())
    if reach_m and held >= BEND_POINTS + 2:
        names += ("x", "y")
    start = [{**guess, "distortion": 0, **camera}[k] for k in names]
    # How far from the first guess a value may drift: a few points cannot tell height from tilt, so the guess holds them.
    hold = (60, 30, .35 * W, .5, 3)
    if people:  # they tell height, tilt and focal length apart: the first guess holds them four times less
        hold = (60, 120, 1.4 * W, 2, 3)
    more = {"distortion": (.3, .01), "x": (reach_m, .1), "y": (reach_m, .1)}
    hold = list(hold) + [more[k][0] for k in names[len(PARAMS):]]
    step = [3, 3, .03 * W, .2, 1] + [more[k][1] for k in names[len(PARAMS):]]

    # Enough points command over the first guess: the plan must lie on the image where someone took the trouble to
    # click. The people keep their say: a fit that makes them three metres tall has followed a wrong point of the plan.
    # A few points are held by the guess instead.
    fine = W / (400 if held >= BEND_POINTS else 100)

    def cost(p):
        bend = p[5] if "distortion" in names else camera.get("distortion", 0)
        if p[2] < .2 * W or p[3] < .3 or not 0 < p[1] < 89 or not -.45 < bend < .2:
            return 1e12
        cam = Camera({**camera, **dict(zip(names, p))})
        c0 = 0
        if "distortion" in names or tube:  # what the fit may change in the lens, the straight things judge
            c0 = len(points) * sum((4 * e / fine) ** 2 for e in crooked(lines, bend, camera["image"], p[2] * tube, camera.get("centre")))
        c = c0 + sum(((a - b) / h) ** 2 for a, b, h in zip(p, start, hold))
        for q in points:
            uv = cam.project(*q["ground"])
            if uv is None:
                return 1e12
            c += sum(((a - b) / fine) ** 2 for a, b in zip(uv, q["image"]))
        lines_drawn = {}  # many clicks share a line: it is drawn once for each camera tried
        for q in along:
            key = tuple(map(tuple, q["line"]))
            if key not in lines_drawn:
                lines_drawn[key] = drawn(cam, q["line"])
            d = off_line(lines_drawn[key], q["image"])
            c += ((W if d is None else d) / fine) ** 2
        for b in people:
            h = tall(cam, b)
            e = abs(h - person_height_m) / .15 if h is not None else 2
            # someone half hidden must not pull everything; and the people keep their weight against finer points
            c += (e * e if e < 2 else 4 * e - 4) * 2 * len(points) / len(people) * (W / 100 / fine) ** 2
        return c

    rnd = random.Random(1)  # the same clicks always give the same camera
    best, low, scale = start, cost(start), 1.0
    for _ in range(tries):
        p = [a + rnd.gauss(0, s * scale) for a, s in zip(best, step)]
        c = cost(p)
        if c < low:
            best, low, scale = p, c, min(1.5, scale * 1.2)
        else:
            scale = max(1e-3, scale * .997)
    fitted = {**camera, **{k: round(v, 3 if k == "distortion" else 2) for k, v in zip(names, best)}}
    cam = Camera(fitted)
    errors = []
    for q in points:
        g = cam.ground(*q["image"])
        errors.append(None if g is None else round(math.dist(g[:2], q["ground"]), 2))
    return fitted, errors
