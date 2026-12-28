"""The 3D as a photo should show it: the same place, the same lens, the same frame, to be put beside that photo. Each pixel tells which
thing it is of, so that what an AI says it has checked is what it had before its eyes."""
import itertools
import math
import multiprocessing
import os
import pickle
import threading
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

from . import photos

SKY, WIDE = (214, 228, 238), 480  # the colour of what has none, and pixels across
CLOSE = .1  # metres before the lens, where faces are cut


PLANS = 2  # that each process keeps ready: the plan, and a copy where something is tried
_pool, _packed, _held, _lock, _marks = None, {}, {}, threading.Lock(), itertools.count()


def _keep(kept, path, what):
    kept.pop(path, None)
    while len(kept) >= PLANS:
        del kept[next(iter(kept))]
    kept[path] = what


def _with_its_parent():
    """A process that outlives the editor, when that one is killed, would wait for work for ever."""
    threading.Thread(target=lambda: (multiprocessing.parent_process().join(), os._exit(0)), daemon=True).start()


def _seen(path, mark, data, without, c, box):
    """`seen`, in a process of its own, which keeps the parts it was given as long as the plan does not change."""
    if _held.get(path, (None,))[0] != mark:
        _keep(_held, path, (mark, pickle.loads(data)))
    return seen([o for o in _held[path][1] if o["told"].get("id") not in without], photos.eye(c), box)


def painter(path, parts, workers=1, without=()):
    """What draws the `parts` of a plan as a photo `c` shows them in `box`: asked for at once, shared between processes, and waited for by
    calling what it returns."""
    global _pool
    here = lambda c, box: seen([o for o in parts if o["told"].get("id") not in without], photos.eye(c), box)
    if workers < 2:
        return lambda c, box: lambda: here(c, box)
    with _lock:
        if _packed.get(path, (None,))[0] is not parts:
            _keep(_packed, path, (parts, next(_marks), pickle.dumps([{k: o[k] for k in ("told", "painted", "fill", "thin", "triangles") if k in o} for o in parts])))
        kept = _packed[path]
        # started afresh, not copied: a copy of a server with threads can stop for ever
        pool = _pool = _pool or ProcessPoolExecutor(workers, multiprocessing.get_context("spawn"), _with_its_parent)

    def ask(c, box):
        def wait():
            global _pool
            try:
                return asked.result()
            except BrokenProcessPool:  # stopped, for want of memory perhaps: drawn here, and the next ones by new processes
                with _lock:
                    _pool = None if _pool is pool else _pool
                return here(c, box)
        try:
            asked = pool.submit(_seen, path, *kept[1:], set(without), c, box)
        except BrokenProcessPool:
            return lambda: here(c, box)
        return wait
    return ask


def _cut(P, ahead):
    """The part of a face that is before the lens."""
    out = []
    for p, q, a, b in zip(P, P[1:] + P[:1], ahead, ahead[1:] + ahead[:1]):
        if a >= CLOSE:
            out.append(p)
        if (a >= CLOSE) != (b >= CLOSE):
            k = (CLOSE - a) / (b - a)
            out.append(tuple(i + (j - i) * k for i, j in zip(p, q)))
    return out


def _ready(o):
    """The faces of a thing by colour, and the corners of the box that holds them: worked out once, it does not change."""
    if "ready" not in o:
        faces = [([int(q["fill"][i:i + 2], 16) for i in (1, 3, 5)], q.get("thin", 1) < 1, [[tuple(p) for p in tri] for tri in q["triangles"]]) for q in o.get("painted", [o])]
        P = {p for *_, T in faces for tri in T for p in tri}
        ends = [(min(p[k] for p in P), max(p[k] for p in P)) for k in range(3)] if P else []
        o["ready"] = faces, [(x, y, z) for x in ends[0] for y in ends[1] for z in ends[2]] if P else []
    return o["ready"]


def seen(parts, eye, box):
    """This part of the photo ([left, top, wide, high]) as the 3D: its size, its pixels in RGB, and how many of them each thing has."""
    left, top, wide, high = box
    W, H = WIDE, max(1, round(WIDE * high / wide))
    k = W / wide
    depth, colour, whose = [0.0] * (W * H), [SKY] * (W * H), [None] * (W * H)
    known = {}

    def on(p):  # its place in the picture, the inverse of how far it is, which goes evenly across a face, and how far
        far = eye._ahead(*p)[0]
        uv = eye.project(*p)
        known[p] = q = ((uv[0] - left) * k, (uv[1] - top) * k, 1 / far, far) if uv else (None, None, None, far)
        return q
    for o in parts:
        faces, ends = _ready(o)
        B = [on(p) for p in ends]
        if all(p[3] < CLOSE for p in B):
            continue
        # surely out of this part of the photo, as most things are: with a frame to spare on each side, for a lens bends what is straight
        if all(p[0] is not None for p in B) and (max(p[0] for p in B) < -W or min(p[0] for p in B) > 2 * W or max(p[1] for p in B) < -H or min(p[1] for p in B) > 2 * H):
            continue
        id = o["told"].get("id")
        for fill, glass, T in faces:
            for P in T:
                Q = [known.get(p) or on(p) for p in P]
                ahead = [q[3] for q in Q]
                if max(ahead) < CLOSE:
                    continue
                if min(ahead) < CLOSE:
                    Q = [on(p) for p in _cut(P, ahead)]
                X, Y = [q[0] for q in Q], [q[1] for q in Q]
                if len(Q) < 3 or None in X:
                    continue
                x0, x1, y0, y1 = min(X), max(X), min(Y), max(Y)
                if x1 < 0 or x0 > W or y1 < 0 or y0 > H or math.ceil(y0 - .5) == math.ceil(y1 - .5) or math.ceil(x0 - .5) == math.ceil(x1 - .5):  # outside, or so small that it is on the middle of no pixel
                    continue
                u, v = ([b - a for a, b in zip(P[0], P[i])] for i in (1, 2))
                n = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]
                size = math.hypot(*n) or 1
                lit = .62 + .38 * abs(.35 * n[0] + .5 * n[1] + .8 * n[2]) / size
                shade = tuple(min(255, int(c * lit)) for c in fill)
                for a, b, c in ((Q[0], Q[i], Q[i + 1]) for i in range(1, len(Q) - 1)):
                    area = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])
                    if abs(area) < 1e-9:
                        continue
                    across = ((b[2] - a[2]) * (c[1] - a[1]) - (c[2] - a[2]) * (b[1] - a[1])) / area
                    down = ((b[0] - a[0]) * (c[2] - a[2]) - (c[0] - a[0]) * (b[2] - a[2])) / area
                    for y in range(max(0, math.ceil(min(a[1], b[1], c[1]) - .5)), min(H, math.ceil(max(a[1], b[1], c[1]) - .5))):
                        at = y + .5
                        X = [p[0] + (at - p[1]) / (q[1] - p[1]) * (q[0] - p[0]) for p, q in ((a, b), (b, c), (c, a)) if (p[1] <= at) != (q[1] <= at)]
                        if len(X) < 2:
                            continue
                        x0, x1 = max(0, math.ceil(min(X) - .5)), min(W, math.ceil(max(X) - .5))
                        near = a[2] + across * (x0 + .5 - a[0]) + down * (at - a[1])
                        for i in range(y * W + x0, y * W + x1):
                            if near > depth[i] and not (glass and (i + y) % 2):  # through glass and mesh, every other pixel
                                depth[i], colour[i], whose[i] = near, shade, id
                            near += across
    count = {}
    for i, id in enumerate(whose):
        if id is not None:
            count[id] = count.get(id, 0) + 1
        if i % W and whose[i - 1] != id or i >= W and whose[i - W] != id:  # where one thing ends and the next begins
            colour[i] = tuple(c * 6 // 10 for c in colour[i])
    return (W, H), bytes(v for c in colour for v in c), count
