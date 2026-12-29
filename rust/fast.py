"""A trial: `on` puts what is worked out in Rust in place of the same in photo_to_plan, which is left as it is. For measures and comparisons."""
import array
import ctypes

from photo_to_plan import net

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


def _table(n, rows, cut):
    size = len(n.x)
    A, g = array.array("d", bytes(8 * size * size)), array.array("d", bytes(8 * size))
    gaps, plain = array.array("d", [e for e, *_ in rows]), array.array("B", [not who or who[0] == "mark" for *_, who in rows])
    LIB.quick_table(size, len(rows), _at(gaps), _at(plain), *map(_at, _told := _rows([d for _, d, _ in rows])), cut, n.wrong, _at(_rank(n)), _at(A), _at(g))
    return A, g


def _rank(n):
    if not hasattr(n, "ranks"):
        n.ranks = array.array("i", n.rank)
        n.flat = array.array("i", [v for i, end, J in n.steps for v in (i, end, len(J), *J)])
    return n.ranks


def _run(self, cut=net.CLOSE, rounds=40):
    """As `Net.run`, but for the table and the step."""
    x, damp = self.x, 1e-3
    low = self.cost(x, cut)
    for _ in range(rounds):
        A, g = _table(self, self.clicks(x) + self.known(x), cut)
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
    A, _ = _table(self, self.clicks(self.x) + self.known(self.x), net.CLOSE)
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


def on(path):
    global LIB, _slow_left_out
    LIB = ctypes.CDLL(path)
    p, n, d = ctypes.c_void_p, ctypes.c_int64, ctypes.c_double
    for name, takes in (("table", [n, n, p, p, p, p, p, d, d, p, p, p]), ("step", [n, p, p, n, d, p]), ("spread", [n, p, p, n, p]), ("left_out", [n, p, n, p, p, p, p, p, p])):
        f = getattr(LIB, "quick_" + name)
        f.restype, f.argtypes = n, takes
    _slow_left_out = net.left_out
    net.Net.run, net.Net.spread, net.left_out = _run, _spread, _left_out
