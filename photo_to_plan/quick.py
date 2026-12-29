"""`quick.c`, when it was built: what `beside.seen` works out before the colours, a hundred times sooner and the same to the byte.
Without it, or with PHOTO_TO_PLAN_QUICK=0, Python does it all."""
import array
import ctypes
import os
from pathlib import Path

VERSION = 2  # of what is passed: the same as in quick.c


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
    lib.quick_hypot.restype, lib.quick_hypot.argtypes = ctypes.c_double, [ctypes.c_double] * 2
    return lib


LIB = _built()
_at = lambda a: a.buffer_info()[0]


def flat(corners, faces, ends):
    """A piece of `beside._ready` as C reads it (`opened`): how many corners, groups of faces, triangles and lines it has; the ends of its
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
    how far, and the number of a face), those faces, what puts the wires over the picture, and how many pixels each thing has; that alone with
    `only`. None when Python is to draw. `frame`: the picture of the perfect lens, its corner, its scale and its size; `part`: the corner and the
    scale of that of the photo. `grid`: see quick.c."""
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
    return [(far[i:i + N].tolist(), whose[i:i + N].tolist()) for i in (0, N, 2 * N)], list(zip(*[iter(shows[3:3 * told])] * 3)), cover, count
