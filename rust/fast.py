"""A trial: `on` puts what is worked out in Rust in place of the same in photo_to_plan, which is left as it is. For measures and comparisons."""
import array
import ctypes
import functools
import inspect
import itertools
import math

from photo_to_plan import model, net, solid, things, walk

_at = lambda a: a.buffer_info()[0]
LIB = None


class Spread(list):
    """A covariance as its rows, and all of it in one piece."""


def _rows(rows):
    starts, cols, vals = array.array("q", [0]), array.array("i"), array.array("d")
    for d in rows:
        cols.extend(d)
        vals.extend(d.values())
        starts.append(len(cols))
    return starts, cols, vals


def _told(n):
    """The photos of an adjustment as `clicks.rs` reads them. Kept: they are the same at each step."""
    if getattr(n, "told", (None,))[0] is not n.pics:
        ints, nums = array.array("i"), array.array("d")
        for c in n.pics:
            over, (W, H) = net._over(c), c["image"]
            L = [] if over else [(up, l) for up, how in enumerate(("lines", "uprights")) for l in c.get(how, [])]
            M = [p for p in c.get("marks", []) if ("mark", p["mark"]) in n.where and not (over and p.get("at"))]
            ints.extend((over, 0 if over else ("cylinder", "fisheye").index(c["lens"]) + 1 if c.get("lens") in ("cylinder", "fisheye") else 0, n.where["photo", c["id"]], 0 if over else n.where[n.lens(c)], n.where.get(("centre", c["id"]), -1), len(L), len(M)))
            ints.extend(v for up, l in L for v in (up, len(l)))
            ints.extend(v for p in M for v in (n.where["mark", p["mark"]], (None, "top", "side").index(p.get("at"))))
            share = net._worth(c, n.s)
            nums.extend((W, H, *(c.get("centre") or (W / 2, H / 2)), n._long(c), share))
            nums.extend(v for _, l in L for q in l for v in q)
            nums.extend(v for p in M for v in (*p["image"], p.get("px", share), 0))
        n.told = n.pics, ints, nums
    _, ints, nums = n.told
    return _at(ints), len(ints), _at(nums), len(nums)


def _gaps(rows):
    return array.array("d", [e for e, *_ in rows]), array.array("B", [not who or who[0] == "mark" for *_, who in rows])


def _table(n, x, cut):
    size, x, known = len(x), array.array("d", x), n.known(x)
    A, g = array.array("d", bytes(8 * size * size)), array.array("d", bytes(8 * size))
    arrays = *_gaps(known), *_rows([d for _, d, _ in known])
    if LIB.quick_table(size, _at(x), *_told(n), len(known), *map(_at, arrays), cut, n.wrong, _at(_rank(n)), _at(A), _at(g)):
        raise ValueError("these clicks do not hold the photos")
    return A, g


def _cost(n, x, cut):
    x, known = array.array("d", x), n.known(x)
    gaps, plain = _gaps(known)
    return LIB.quick_cost(len(x), _at(x), *_told(n), len(known), _at(gaps), _at(plain), cut, n.wrong)


def _rank(n):
    if not hasattr(n, "ranks"):
        n.ranks = array.array("i", n.rank)
        n.flat = n.steps.flat
    return n.ranks


def _run(self, cut=net.CLOSE, rounds=40):
    """As `Net.run`, but for the table and the step."""
    x, damp = self.x, 1e-3
    low = self.cost(x, cut)
    for _ in range(rounds):
        A, g = _table(self, x, cut)
        for _ in range(10):
            step = g[:]
            if held := not LIB.quick_step(len(x), _at(A), _at(self.flat), len(self.flat), damp, _at(step)):
                y = [v + step[i] for v, i in zip(x, self.rank)]
                c = self.cost(y, cut)
                if c < low:
                    break
            damp *= 6
        else:
            if not held:
                raise ValueError("these clicks do not hold the photos")
            break
        done, x, low, damp = low - c < 1e-4 * low, y, c, max(damp / 6, 1e-9)
        if done:
            break
    self.x, self.low = x, low
    return self


def _spread(self):
    A, _ = _table(self, self.x, net.CLOSE)
    n = len(self.x)
    if LIB.quick_spread(n, _at(A), _at(self.flat), len(self.flat), _at(self.ranks)):
        raise ValueError("these clicks do not hold the photos")
    out = Spread(A[i:i + n] for i in range(0, n * n, n))
    out.all = A
    return out


def _left_out(R, C, pose):
    if not hasattr(C, "all") or pose != range(len(C)):
        return _slow_left_out(R, C, pose)
    gaps, weights, moved = array.array("d", [e for e, *_ in R]), array.array("d", [w for *_, w in R]), array.array("d", bytes(8 * len(C)))
    told = _rows([d for _, d, _ in R])
    if LIB.quick_left_out(len(C), _at(C.all), len(R), _at(gaps), _at(weights), *map(_at, told), _at(moved)):
        raise ValueError("these points do not hold the photo")
    return moved, None  # the gaps, which `_foreseen` does not ask for


class Order(list):
    """What leaves one after the other, and `_steps` with it, as `factor` reads them."""


def _order(sizes, pairs):
    number = {k: i for i, k in enumerate(sizes)}
    all_, tied = array.array("i", sizes.values()), array.array("i", [number[k] for p in pairs for k in p])
    room = sum(all_) * (sum(all_) + 3)
    out, steps, keys = array.array("i", bytes(4 * len(sizes))), array.array("i", bytes(4 * room)), list(sizes)
    n = LIB.quick_order(len(all_), _at(all_), len(tied) // 2, _at(tied), _at(out), room, _at(steps))
    order = Order((keys[i], None) for i in out)
    order.flat = steps[:n]
    return order


_places = lambda L: array.array("d", itertools.chain.from_iterable(L))


def _painted(L):
    """The triangles of these faces, as places in all of theirs one after the other, those places, and the edges."""
    P = [p for _, f in L for p in f]
    sizes, curve, at = array.array("i", [len(f) for _, f in L]), array.array("B", [k == "curve" for k, _ in L]), _places(P)
    if len(at) != 3 * len(P) or min(sizes) < 3:
        raise ValueError("a face is of three places at least, each of three numbers")
    triangles, edges = array.array("i", bytes(12 * (len(P) - 2 * len(L)))), array.array("i", bytes(8 * len(P)))
    n = LIB.quick_paint(len(L), _at(sizes), _at(curve), _at(at), _at(triangles), _at(edges))
    if n < 0:
        raise ValueError("these faces cannot be drawn")
    return P, list(zip(*[iter(triangles)] * 3)), [(P[a], P[b]) for a, b in zip(*[iter(edges[:2 * n])] * 2)]


def _core(P, precision):
    if not max(min(w := [max(v) - min(v) for v in zip(*P)]), max(w) / 50):
        return P[0], 0
    ring, out = _places(P), array.array("d", bytes(24))
    LIB.quick_core(len(P), _at(ring), precision, _at(out))
    return (out[1], out[2]), max(0, out[0])


@functools.lru_cache(8)
def _known(points, walls):
    return _places(p[:3] for p in points), _places(p for w in walls for p in w)


def _level(x, y, points, walls, near=8):
    P, W = _known(tuple(points), tuple(walls))
    return LIB.quick_level(x, y, len(points), _at(P), len(walls), _at(W), near)


def _stood(model, shape, P, low, high, ground, look, front=None):
    F = things.built(model, look)
    at, ring = _places(p for *_, f in F for p in f), _places(p[:2] for p in P)
    lo, hi = ([f(at[k::3]) for k in range(3)] for f in (min, max))
    if 0 in [b - a for a, b in zip(lo, hi)]:
        return _slow_stood(model, shape, P, low, high, ground, look, front)
    c, a, l, w = things.frame(shape, P, hi[0] - lo[0] >= hi[1] - lo[1], front)
    told = array.array("d", (*lo, *hi, *c, math.cos(math.radians(a)), math.sin(math.radians(a)), l, w, low, high))
    LIB.quick_stand(_at(told), len(P), _at(ring), len(at) // 3, _at(at))
    places = zip(*[iter(at)] * 3)
    return [(k, [[x, y, z if z == z else ground(x, y)] for x, y, z in itertools.islice(places, len(f))], m) for k, m, f in F]


def _put(module, name, *changes):
    """This function with a part of it said otherwise: told when it is no longer written so."""
    text = inspect.getsource(getattr(module, name))
    for was, now in changes:
        if text.count(was) != 1:
            raise ValueError(f"{name} has changed: {was}")
        text = text.replace(was, now)
    exec(text, vars(module))


def on(path):
    global LIB, _slow_left_out, _slow_stood
    LIB = ctypes.CDLL(path)
    p, n, d = ctypes.c_void_p, ctypes.c_int64, ctypes.c_double
    for name, takes in (("table", [n, p, p, n, p, n, n, p, p, p, p, p, d, d, p, p, p]), ("cost", [n, p, p, n, p, n, n, p, p, d, d]), ("step", [n, p, p, n, d, p]), ("spread", [n, p, p, n, p]), ("left_out", [n, p, n, p, p, p, p, p, p]), ("order", [n, p, n, p, p, n, p]),
                        ("paint", [n, p, p, p, p, p]), ("core", [n, p, d, p]), ("level", [d, d, n, p, n, p, n]), ("stand", [p, n, p, n, p])):
        f = getattr(LIB, "quick_" + name)
        f.restype, f.argtypes = d if name in ("cost", "level") else n, takes
    _slow_left_out = net.left_out
    net.Net.run, net.Net.spread, net.Net.cost, net.left_out = _run, _spread, _cost, _left_out
    net._order, net._steps = _order, lambda order, sizes: order
    _slow_stood, things.stood = things.stood, _stood
    walk._core, solid._level = functools.lru_cache(16384)(_core), _level
    model._painted_by = _painted
    _put(model, "painting", ("        made, fill, edge = paint(look)\n", "        made, fill, edge = paint(look)\n        P_, T_, E_ = _painted_by(L)\n        S_ = None if even else [s for q in S for s in q]\n"),
         ("[tuple(f[k] for k in tri) for _, f in L for tri in triangles(f)]", "[(P_[a], P_[b], P_[c]) for a, b, c in T_]"),
         ("[tuple(s[k] for k in tri) for (_, f), s in zip(L, S) for tri in triangles(f)]", "[(S_[a], S_[b], S_[c]) for a, b, c in T_]"), ("edges(L)", "E_"))
