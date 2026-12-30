"""The part in Rust (`quick/`), when it was built: what `beside.seen` works out, the heavy sums of an adjustment (net.py), what a thing
is drawn with (model.py), and where it stands (walk.py, solid.py, things.py), many times sooner and the same to the last bit.
Without it, or with PHOTO_TO_PLAN_QUICK=0, Python does it all."""
import array
import ctypes
import itertools
import math
import os
import sys
from pathlib import Path

VERSION = 8  # of what is passed: the same as in quick/src/lib.rs


def _built():
    for path in sorted(Path(__file__).parent.glob("_quick*.so")) if os.environ.get("PHOTO_TO_PLAN_QUICK") != "0" else ():
        try:
            lib = ctypes.CDLL(str(path))
            if lib.quick_version() == VERSION:
                break
        except (OSError, AttributeError):  # of another system, or of another version
            pass
    else:
        return None
    p, i, n = ctypes.c_void_p, ctypes.c_int, ctypes.c_int64
    lib.quick_draw.restype, lib.quick_draw.argtypes = n, [p, i, i, i, i, n, p, p, p, ctypes.c_int32, p, p, p, p, p, p, p, p]
    lib.quick_cover.restype, lib.quick_cover.argtypes = None, [p, p, n]
    lib.quick_coloured.restype, lib.quick_coloured.argtypes = n, [p, i, i, p, p, p, ctypes.c_int32, p, p, ctypes.c_int32, p, p, p]
    lib.quick_hypot.restype, lib.quick_hypot.argtypes = ctypes.c_double, [ctypes.c_double] * 2
    d = ctypes.c_double
    for f, takes in ((lib.quick_table, [n, p, p, n, p, n, n, p, p, p, p, p, n, d, d, p, p, p]), (lib.quick_step, [n, p, p, n, d, p]), (lib.quick_spread, [n, p, p, n, p]), (lib.quick_left_out, [n, p, n, p, p, p, p, p, n, p, p]), (lib.quick_soft, [n, p, n, p, d, p]),
                     (lib.quick_core, [n, p, d, p]), (lib.quick_level, [d, d, n, p, n, p, i, n, p]), (lib.quick_closest, [d, d, n, p, n, p, n, p]), (lib.quick_stand, [p, n, p, n, p]), (lib.quick_hides, [p, p, p, d, d, p])):
        f.restype, f.argtypes = i, takes
    lib.quick_faces.restype, lib.quick_faces.argtypes = n, [n, p, p, n, p, p, p]
    lib.quick_sums(sys.version_info >= (3, 12))
    return lib


LIB = _built()
_at = lambda a: a.buffer_info()[0]


def flat(corners, faces, ends):
    """A piece of `beside._ready` as Rust reads it (`opened`): how many corners, groups of faces, triangles and lines it has; the ends of its
    box, its corners, the colour of the wires of each group; then each group (its layer, whether it may hold wires and whether its lines are
    doubtful, how many triangles and lines), and the triangles and the lines, by the numbers of their corners."""
    faces = list(faces)
    if any(len(l) != 2 for f in faces for l in f[3]):
        return None
    T, L = [t for f in faces for t in f[1]], [l for f in faces for l in f[3]]
    groups = [(0 if paint[2] == 1 else 2 if paint[2] > .5 else 1, (not sheet and paint[2] == 1 and paint[3] not in ("land", "flat")) + 2 * (paint[3] == "doubtful"), len(t), len(l)) for paint, t, _, l, sheet in faces]
    return b"".join((array.array("i", (len(corners), len(faces), len(T), len(L))).tobytes(),
                     array.array("d", [v for P in (ends, corners, [[v * .85 for v in f[0][1]] for f in faces]) for p in P for v in p]).tobytes(),
                     array.array("i", [v for P in (groups, [t[:3] for t in T], L) for p in P for v in p]).tobytes()))


def draw(parts, eye, frame, part, size, close, limit, grid, only):
    """What `seen` has before the colours: what is seen in each pixel (what is plain, then what is clear, then what is cloudy: the inverse of
    how far, and the number of a face; the three one after the other), those faces, what puts the wires over the picture, and how many pixels each thing has; that alone with
    `only`. None when Python is to draw. `frame`: the picture of the perfect lens, its corner, its scale and its size; `part`: the corner and the
    scale of that of the photo. `grid`: see `Dots` of quick/src/draw.rs."""
    pieces = [(flat, o["told"].get("id")) for o in parts for flat in o.get("flat", (None,))]
    if not LIB or not all(b for b, _ in pieces):
        return None
    left, top, k, W_, H_ = frame
    names = list(dict.fromkeys(n for _, n in pieces if n is not None))
    number = {n: i for i, n in enumerate(names)}
    view = array.array("d", (eye.x, eye.y, eye.height, eye.focal, eye.cos, eye.sin, *eye.fwd, *eye.right[:2], *eye.down, left, top, k, close, limit, eye.bend, eye.tube, (eye.W / 2) ** 2, eye.cu, eye.cv, *part))
    data, sizes = (ctypes.c_char_p * len(pieces))(*(b for b, _ in pieces)), array.array("q", (len(b) for b, _ in pieces))
    things = array.array("i", (number.get(n, -1) for _, n in pieces))
    count, order = array.array("d", bytes(8 * len(names))), array.array("i", bytes(4 * len(names)))
    grid = grid and array.array("d", grid)
    N = size[0] * size[1]
    out = () if only else [array.array(t, bytes(n)) for t, n in (("d", 24 * N), ("i", 12 * N), ("i", 36 * N + 12), ("d", 32 * N), ("q", 16))]
    n = LIB.quick_draw(_at(view), W_, H_, *size, len(pieces), data, _at(sizes), _at(things), len(names), grid and _at(grid), _at(count), _at(order), *(map(_at, out) if out else [None] * 5))
    if n < 0:
        return None
    count = {names[i]: count[i] for i in order[:n]}
    if only:
        return count
    far, whose, shows, veil, (told, veiled) = out

    def cover(data):
        if veiled:
            data = array.array("B", data)
            LIB.quick_cover(_at(veil), _at(data), N)
        return bytes(data)
    return (far, whose), list(zip(*[iter(shows[3:3 * told])] * 3)), cover, count


LOOKS = {n: i for i, L in enumerate(("frame", "grass", ("gravel", "gravel_dark"), "wood", "bark", "leaves", "water", "earth", "crops", "paving", "concrete", "setts", ("stone", "steps"), "logs", "mesh", "glass", "panel", "metal", "building", "tarp", "asphalt",
                                     "paper", "pane", "brick", "slats", "frosted", "timber", "=layers", "=panel", "=pieces", "=brick")) for n in ([L] if isinstance(L, str) else L)}  # as in colour.rs; "=": told by its own numbers


def _look(paint, pale):
    """A material as Rust reads it (`made`): what it is, its colour, how much it hides, how much paler it is, whether it is land, its way, then the numbers of its own."""
    look, c, thin, kind, way = paint
    what, own = LOOKS.get(look, 0) if isinstance(look, str) else LOOKS.get("=" + look[0], LOOKS["=pieces"]), ()
    if what == LOOKS["=layers"]:
        own = len(look[2]), *look[1], *(v for l in look[2] for v in (*l, math.cos(l[8]), math.sin(l[8])))
    elif what == LOOKS["=panel"]:
        own = *look[1], look[2]
    elif what == LOOKS["=pieces"]:
        own = look[0] == "setts", *look[1:4], *look[4], *look[5]
    elif what == LOOKS["=brick"]:
        own = len(look) - 2, *look[-1], *(v for c in look[1:-1] for v in c)
    return what, *c, thin, pale, kind == "land", math.cos(way), math.sin(way), *own


def coloured(eye, sun, scale, ways, size, shown, facing, pale, places):
    """The pixels, as `beside._coloured` gives them, or None when Python is to draw. `ways`: the way of every 16th pixel; `shown`: the faces,
    with `facing` which says how each is turned; `pale`: how much paler what is not sure is; `places`: what `draw` found in each pixel."""
    known, of, numbers, looks, starts = {}, [], [], [], [0]
    for _, paint, corners, t, _ in shown:
        if not paint:
            of.extend((-1, 0))
            numbers.extend((*corners, *[0] * 16))
            continue
        if (m := known.get(id(paint))) is None:  # one for all the faces of a piece: `shown` holds them, so that no other takes its number
            m = known[id(paint)] = len(starts) - 1
            looks.extend(_look(paint, pale.get(paint[3], 0)))
            starts.append(len(looks))
        n, long, soft = facing(corners, t)
        of.extend((m, bool(soft)))
        numbers.extend((*n, long, *soft[0], *itertools.chain(*soft[1])) if soft else (*n, long, *[0] * 15))
    view, ways, of, numbers, at, looks = (array.array(t, v) for t, v in (("d", (eye.x, eye.y, eye.height, scale, *sun)), ("d", ways), ("i", of), ("d", numbers), ("q", starts), ("d", looks)))
    out = array.array("B", bytes(3 * size[0] * size[1]))
    n = LIB.quick_coloured(_at(view), *size, _at(ways), *map(_at, places), len(shown), _at(of), _at(numbers), len(starts) - 1, _at(at), _at(looks), _at(out))
    return None if n < 0 else bytes(out)


class Rows(list):
    """A square table as its rows, and all of it in one piece as well (`whole`)."""

    def __init__(self, whole):
        n = math.isqrt(len(whole))
        super().__init__(whole[i:i + n] for i in range(0, n * n, n))
        self.whole = whole


def _held(answer):
    """Whether Rust answered; 1 is what Python raises in the same case."""
    if answer == 1:
        raise ValueError("these clicks do not hold the photos")
    return not answer


def _cells(D):
    """Rows of {column: number}, as Rust reads them: where each starts, the columns, the numbers, how many."""
    starts, cols, vals = array.array("q", [0]), array.array("i"), array.array("d")
    for d in D:
        cols.extend(d)
        vals.extend(d.values())
        starts.append(len(cols))
    return starts, cols, vals


def _gaps(known):
    return array.array("d", [e for e, *_ in known]), array.array("B", [not who or who[0] == "mark" for *_, who in known])


def table(x, told, known, cut, wrong, rank):
    """`Net._table` of the clicks and of these other rows, in one piece, with its right side; None when Python is to do it. `told`: see `Net._told`."""
    n, x, (gaps, plain), (starts, cols, vals) = len(x), array.array("d", x), _gaps(known), _cells([d for _, d, _ in known])
    A, g = array.array("d", bytes(8 * n * n)), array.array("d", bytes(8 * n))
    ints, nums = told
    return (A, g) if _held(LIB.quick_table(n, _at(x), _at(ints), len(ints), _at(nums), len(nums), len(known), _at(gaps), _at(plain), _at(starts), _at(cols), _at(vals), len(cols), cut, wrong, _at(rank), _at(A), _at(g))) else None


def cost(x, told, known, cut, wrong):
    n, x, (gaps, plain), out = len(x), array.array("d", x), _gaps(known), array.array("d", [0])
    ints, nums = told
    return out[0] if _held(LIB.quick_table(n, _at(x), _at(ints), len(ints), _at(nums), len(nums), len(known), _at(gaps), _at(plain), None, None, None, 0, cut, wrong, None, None, _at(out))) else None


def step(A, g, damp, steps):
    y = g[:]
    return y if _held(LIB.quick_step(len(y), _at(A), _at(steps), len(steps), damp, _at(y))) else None


def spread(A, steps, rank):
    """The covariance of a table, which is used up."""
    return Rows(A) if _held(LIB.quick_spread(len(rank), _at(A), _at(steps), len(steps), _at(rank))) else None


def left_out(R, C, pose):
    n, gaps, weights, (starts, cols, vals) = len(C), array.array("d", [e for e, *_ in R]), array.array("d", [w for *_, w in R]), _cells([d for _, d, _ in R])
    moved, own = array.array("d", bytes(8 * n)), array.array("d", bytes(8 * len(R)))
    return ([moved[k] for k in pose], list(own)) if not LIB.quick_left_out(n, _at(C.whole), len(R), _at(gaps), _at(weights), _at(starts), _at(cols), _at(vals), len(cols), _at(moved), _at(own)) else None  # Python tells what is wrong


def _corners(F):
    """The corners of these faces, one after the other, how many each has, and their numbers; None when they are not all places in space."""
    P = [p for f in F for p in f]
    return (P, array.array("i", map(len, F)), array.array("d", itertools.chain.from_iterable(P))) if P and set(map(len, P)) == {3} else None


def faces(L, cut=True):
    """The triangles of these faces [(kind, ring)], as `model.triangles` tells them but by the numbers of the corners of all the faces, one after the
    other, and the lines of `model.edges`; None when Python is to do it. `cut`: whether the triangles are asked for."""
    if not LIB or not (told := _corners([f for _, f in L])):
        return None
    P, sizes, at = told
    curve = array.array("B", [k == "curve" for k, _ in L])
    T, lines = array.array("i", bytes(12 * max(0, len(P) - 2 * len(L)))) if cut else None, array.array("i", bytes(8 * len(P)))
    n = LIB.quick_faces(len(L), _at(sizes), _at(curve), len(P), _at(at), _at(T) if cut else None, _at(lines))
    return None if n < 0 else (list(zip(*[iter(T or ())] * 3)), [(P[a], P[b]) for a, b in zip(*[iter(lines[:2 * n])] * 2)])


def soft(F, sharp):
    """`model._softened`, or None."""
    if not LIB or not (told := _corners(F)):
        return None
    _, sizes, at = told
    out = array.array("d", bytes(8 * len(at)))
    if LIB.quick_soft(len(F), _at(sizes), len(at) // 3, _at(at), sharp, _at(out)):
        return None
    N = zip(*[iter(out)] * 3)
    return [list(itertools.islice(N, n)) for n in sizes]


def core(P, precision):
    """`walk._core`, or None."""
    if not LIB:
        return None
    ring, out = array.array("d", [v for p in P for v in p[:2]]), array.array("d", bytes(24))
    return None if LIB.quick_core(len(P), _at(ring), precision, _at(out)) else ((out[1], out[2]), max(0, out[0]))


class Known:
    """The places where the height of the ground is known, and the walls that may hold it, as Rust reads them. `but`: the number of a place left out."""

    def __init__(self, points, walls):
        self.points, self.walls = array.array("d", [v for p in points for v in p[:3]]), array.array("d", [v for w in walls for p in w for v in p[:2]])
        self.told = len(points), _at(self.points), len(walls), _at(self.walls)

    def level(self, x, y, near, but=-1):
        """`solid._level`, or None."""
        out = ctypes.c_double()  # one for each call: several threads may ask at once
        return None if not LIB or LIB.quick_level(x, y, *self.told, near, but, ctypes.addressof(out)) else out.value

    def closest(self, x, y, but=-1):
        """How far the closest place is that no wall hides, less than nothing when all are hidden; None when Python is to look."""
        out = ctypes.c_double()
        return None if not LIB or LIB.quick_closest(x, y, *self.told, but, ctypes.addressof(out)) else out.value


def hides(told, tall, hung, over):
    """Where something stands in the way of a sight, or False. `told`: see `Sight` in shape.rs. `over`: whether what hangs over a cell is in the way, by the
    cell and the height of the sight there and just before."""
    s, out, q, was = _Sight(*told), (ctypes.c_double * 6)(), told[10], told[8]
    while r := LIB.quick_hides(ctypes.addressof(s), _at(tall), hung and _at(hung), q, was, ctypes.addressof(out)):
        q, x, y, now, was, k = out
        if r == 1 or over(int(k), now, was):
            return x, y
        q, was = q + told[10] * .7, now
    return False


class _Sight(ctypes.Structure):
    _fields_ = [*((n, ctypes.c_double) for n in "x y dx dy ox oy clears d up z step end".split()), ("wide", ctypes.c_int64), ("high", ctypes.c_int64)]


def stand(P, ring, *told):
    """The places of a model on the plan, [x, y, z], z not a number where the ground tells it; None when Python is to do it. `told`: see `Stand` in shape.rs."""
    if not LIB:
        return None
    at, ring, told = array.array("d", itertools.chain.from_iterable(P)), array.array("d", [v for p in ring for v in p[:2]]), array.array("d", told)
    return None if len(at) != 3 * len(P) or LIB.quick_stand(_at(told), len(ring) // 2, _at(ring), len(P), _at(at)) else map(list, zip(*[iter(at)] * 3))
