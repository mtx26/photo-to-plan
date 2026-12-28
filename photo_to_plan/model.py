"""The plan in 3D as one glTF file (GLB): what the 3D screen of the editor shows, and what another program opens. Plain shapes in the
colours of the plan, never an image. A thing whose height nobody read lies on the ground as its outline, and says so."""
import json
import math
import re
import struct
from pathlib import Path

from .shapes import THIN, dressed, hooped
from .walk import outline

# [fill, outline] of each look: told once, where the plan is drawn
LOOK = {k: (fill, edge) for k, fill, edge in re.findall(r'(\w+): \["(#\w{6})", "(#\w{6})"\]', next(l for l in (Path(__file__).parent / "editor.html").read_text(encoding="utf-8").splitlines() if l.startswith("const LOOK =")))}
LOOK["panel"] = "#5d6f82", "#33414f"  # solar panels, which the plan does not draw
PAPER, CONTOUR = "#fbfcfa", "#e3e8df"
RANK = ("ground", "movable", "go_around", "covered", "closed", "enclosed", "line")  # what is drawn over what, as on the plan
CELL = .5  # metres between two heights of the ground
MOST = 40000  # cells: a larger site has larger ones


class Land:
    """The ground as flat triangles between heights read every `step` metres, cut along the walls that may hold it: it can be higher on
    one side of them. What is drawn on it is cut along these triangles, so that it lies on it."""

    def __init__(self, ground, wide, high, walls=()):
        self.step = max(CELL, math.sqrt(wide * high / MOST))
        self.nx, self.ny = math.ceil(wide / self.step), math.ceil(high / self.step)
        self.sx, self.sy = wide / self.nx, high / self.ny
        Z = [[ground(i * self.sx, j * self.sy) for i in range(self.nx + 1)] for j in range(self.ny + 1)]
        self.cells = {}
        for j in range(self.ny):
            for i in range(self.nx):
                A, B, C, D = ((k * self.sx, l * self.sy, Z[l][k]) for k, l in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)))
                self.cells[i, j] = [(A, B, D), (B, C, D)]
        for a, b in walls:
            l = math.dist(a, b)
            for k in self._under([a, b]) if l else ():
                self.cells[k] = [t for T in self.cells[k] for t in _split(T, a, b, l, ground)]

    def _under(self, P):
        """The cells under the rectangle around these places."""
        (x0, x1), (y0, y1) = ((min(p[k] for p in P), max(p[k] for p in P)) for k in (0, 1))
        return [(i, j) for i in range(max(0, int(x0 / self.sx)), min(self.nx, int(x1 / self.sx) + 1)) for j in range(max(0, int(y0 / self.sy)), min(self.ny, int(y1 / self.sy) + 1))]

    def at(self, x, y):
        k = max(0, min(self.nx - 1, int(x / self.sx))), max(0, min(self.ny - 1, int(y / self.sy)))
        return _on(max(self.cells[k], key=lambda T: min(_shares(T, x, y))), x, y)

    def whole(self):
        return [t for L in self.cells.values() for t in L]

    def laid(self, P, lift):
        """An outline as triangles that lie on the ground."""
        out = []
        for t in triangles(P):
            t = [P[k][:2] for k in t]
            (ax, ay), (bx, by), (cx, cy) = t
            turn = 1 if (bx - ax) * (cy - ay) > (by - ay) * (cx - ax) else -1
            sides = [(-(q[1] - p[1]) * turn, (q[0] - p[0]) * turn, ((q[1] - p[1]) * p[0] - (q[0] - p[0]) * p[1]) * turn) for p, q in zip(t, t[1:] + t[:1])]
            for k in self._under(t):
                x, y = k[0] * self.sx, k[1] * self.sy
                off = [[u * i + v * j + w for i in (x, x + self.sx) for j in (y, y + self.sy)] for u, v, w in sides]
                if any(max(L) <= 0 for L in off):  # the whole cell is beside it
                    continue
                if all(min(L) >= 0 for L in off):  # or in it
                    out += [tuple((*c[:2], c[2] + lift) for c in T) for T in self.cells[k]]
                    continue
                for T in self.cells[k]:
                    c = [(*p, _on(T, *p) + lift) for p in _within(t, T)]
                    out += [(c[0], c[k], c[k + 1]) for k in range(1, len(c) - 1)]
        return out

    def line(self, P, lift, dashed=False):
        """The edges of an outline, laid on the ground; in dashes, of the size of those of the plan."""
        out = []
        for a, b in zip(P, P[1:]):
            if not (l := math.dist(a[:2], b[:2])):
                continue
            step, drawn = (.4, .25) if dashed else (l / math.ceil(l / self.step * 2),) * 2
            at = lambda d: (lambda x, y: (x, y, self.at(x, y) + lift))(*(a[k] + (b[k] - a[k]) * min(1, d / l) for k in (0, 1)))
            out += [(at(i * step), at(i * step + drawn)) for i in range(math.ceil(l / step - 1e-9))]
        return out


def _shares(T, x, y):
    """What each corner of a triangle counts for at a place; all positive inside it."""
    (ax, ay, _), (bx, by, _), (cx, cy, _) = T
    d = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax) or 1e-12
    v, w = ((x - ax) * (cy - ay) - (y - ay) * (cx - ax)) / d, ((bx - ax) * (y - ay) - (by - ay) * (x - ax)) / d
    return 1 - v - w, v, w


def _on(T, x, y):
    return sum(s * p[2] for s, p in zip(_shares(T, x, y), T))


def _split(T, a, b, l, ground):
    """A triangle of the ground cut by a wall: along it, each piece has the height of its own side."""
    n, u = (-(b[1] - a[1]) / l, (b[0] - a[0]) / l), ((b[0] - a[0]) / l, (b[1] - a[1]) / l)
    away = lambda p: (p[0] - a[0]) * n[0] + (p[1] - a[1]) * n[1]
    along = [(p[0] - a[0]) * u[0] + (p[1] - a[1]) * u[1] for p in T]
    if max(map(away, T)) < 1e-6 or min(map(away, T)) > -1e-6 or max(along) < 0 or min(along) > l:
        return [T]
    out = []
    for side in (1, -1):
        P = []
        for p, q in zip(T, T[1:] + T[:1]):
            s, t = side * away(p), side * away(q)
            if s >= 0:
                P.append(p)
            if s * t < 0:
                x, y = (p[k] + (q[k] - p[k]) * s / (s - t) for k in (0, 1))
                P.append((x, y, ground(x + side * n[0] * .05, y + side * n[1] * .05)))
        out += [(P[0], P[k], P[k + 1]) for k in range(1, len(P) - 1)]
    return out


def _within(P, C):
    """The part of a triangle inside another one, both turning the same way or not."""
    C = [c[:2] for c in C]
    if (C[1][0] - C[0][0]) * (C[2][1] - C[0][1]) - (C[1][1] - C[0][1]) * (C[2][0] - C[0][0]) < 0:
        C = C[::-1]
    for (ax, ay), (bx, by) in zip(C, C[1:] + C[:1]):
        side = [(bx - ax) * (q[1] - ay) - (by - ay) * (q[0] - ax) for q in P]
        out = []
        for i, q in enumerate(P):
            r, s, t = P[i - 1], side[i - 1], side[i]
            if (s < 0) != (t < 0):
                k = s / (s - t)
                out.append((r[0] + (q[0] - r[0]) * k, r[1] + (q[1] - r[1]) * k))
            if t >= 0:
                out.append((q[0], q[1]))
        P = out
        if len(P) < 3:
            return []
    return P


def _normal(F):
    n = [sum((a[i] - b[i]) * (a[j] + b[j]) for a, b in zip(F, F[1:] + F[:1])) for i, j in ((1, 2), (2, 0), (0, 1))]
    l = math.hypot(*n) or 1
    return [v / l for v in n]


def triangles(P):
    """The triangles of a flat ring, as places in it: its ears cut one after the other. Seen from above, or from the side for a wall."""
    i, j = 0, 1
    if len(P[0]) > 2:  # seen from the side it faces most
        n = _normal(P)
        i, j = ((1, 2), (2, 0), (0, 1))[max(range(3), key=lambda k: abs(n[k]))]
    Q, left, out = [(p[i], p[j]) for p in P], list(range(len(P))), []
    turn = lambda a, b, c: (Q[b][0] - Q[a][0]) * (Q[c][1] - Q[a][1]) - (Q[b][1] - Q[a][1]) * (Q[c][0] - Q[a][0])
    way = 1 if sum(Q[a][0] * Q[b][1] - Q[b][0] * Q[a][1] for a, b in zip(left, left[1:] + left[:1])) > 0 else -1
    while len(left) > 3:
        for m, b in enumerate(left):
            a, c = left[m - 1], left[(m + 1) % len(left)]
            if turn(a, b, c) * way > 0 and not any(turn(a, b, d) * way >= 0 and turn(b, c, d) * way >= 0 and turn(c, a, d) * way >= 0 for d in left if d not in (a, b, c) and Q[d] not in (Q[a], Q[b], Q[c])):
                break
        else:  # nothing but points in a line, or an outline that crosses itself
            m = min(range(len(left)), key=lambda m: abs(turn(left[m - 1], left[m], left[(m + 1) % len(left)])))
        out.append((left[m - 1], left[m], left[(m + 1) % len(left)]))
        del left[m]
    return [*out, tuple(left)]


def edges(faces):
    """The lines to draw: where two faces meet at an angle, or where one ends. Not where a face was only cut in two, nor along what is round."""
    at, seen = lambda p: tuple(round(v, 3) for v in p), {}
    for kind, F in faces:
        n = _normal(F)
        for a, b in zip(F, F[1:] + F[:1]):
            if at(a) != at(b):
                seen.setdefault(frozenset((at(a), at(b))), []).append((kind, n, a, b))
    return [(L[0][2], L[0][3]) for L in seen.values() if len(L) == 1 or not all(k == "curve" for k, *_ in L) and abs(sum(u * v for u, v in zip(L[0][1], L[1][1]))) < .97]


def parts(S):
    """What there is to draw: the ground, what lies on it, then each thing: {name, look, triangles, lines, told}."""
    s = S.site
    e = s["extent"]
    land = Land(S.ground, e["width_m"], e["height_m"], S.walls)
    W, H = e["width_m"], e["height_m"]
    out = [{"name": "ground", "look": "paper", "fill": PAPER, "edge": CONTOUR, "triangles": land.whole(), "lines": land.line([(0, 0), (W, 0), (W, H), (0, H), (0, 0)], .01), "told": {"does": "land"}}]
    up = {t["id"] for t in S.things if "lies" not in t and S.faces(t)}
    E = {q["id"]: q for q in s["elements"]}
    open_below = {t["id"] for t in S.things if t["id"] in up and (t["does"] == "movable" and t["under_m"] is not None or hooped(E[t["id"]], t))}  # the place of cars under their roof, a bed under hoops: the ground is seen
    flat = [{**q, "does": "ground"} if q["id"] in up else q for q in sorted(s["elements"], key=lambda q: RANK.index(q["does"])) if (q["id"] not in up or q["id"] in open_below) and q["look"] != "invisible"]
    for n, q in enumerate(flat):
        P, (fill, edge) = [tuple(p) for p in outline(q["shape"])], LOOK[q["look"]]
        lift, line = .012 + .004 * min(n, 20), q["does"] == "line"
        lies = q["does"] == "ground" or any(t["id"] == q["id"] and "lies" in t for t in S.things)
        out.append({"name": q["name"], "look": q["look"], "fill": fill, "edge": edge, "triangles": [] if line else land.laid(P, lift), "lines": land.line(P if line else [*P, P[0]], lift + .004, not lies), "told": {"id": q["id"], "does": q["does"], "state": "flat" if lies else "missing"}})
    for t in S.things:
        if t["id"] not in up:
            continue
        F, painted = dressed(S, t), []
        for look, bark in dict.fromkeys((l, l == "wood" and k == "curve") for k, _, l in F):
            L = [(k, f) for k, f, l in F if (l, l == "wood" and k == "curve") == (look, bark)]
            painted.append({"look": "bark" if bark else look, "fill": LOOK[look][0], "edge": LOOK[look][1], "thin": THIN.get(look, 1), "triangles": [tuple(f[k] for k in tri) for _, f in L for tri in triangles(f)], "lines": edges(L)})
        above = lambda k: round(t[k] - t["ground_m"], 2) if t.get(k) is not None else None
        told = {"id": t["id"], "does": t["does"], "form": t["form"], "state": t["state"], **{k: v for k in ("low_m", "high_m", "under_m") if (v := above(k)) is not None}, "margin_m": round(max(t["margins_m"].values(), default=0), 2), **({"why": t["why"]} if "why" in t else {})}
        out.append({"name": f"{t['name']} {t['part']}".strip(), "painted": painted, "told": told})
    return out


def _linear(colour, thin=1):
    """glTF tells colours by the light they give, not as the web does."""
    return [round(v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4, 5) for v in (int(colour[k:k + 2], 16) / 255 for k in (1, 3, 5))] + [thin]


def glb(S):
    """The whole plan as the bytes of a GLB file, in metres: x as on the plan, y up, z down the plan."""
    data, views, accessors, meshes, nodes, materials = bytearray(), [], [], [], [], []

    def material(colour, thin, name):
        m = {"name": name, "doubleSided": True, "pbrMetallicRoughness": {"baseColorFactor": _linear(colour, thin), "metallicFactor": 0, "roughnessFactor": 1}, **({"alphaMode": "BLEND"} if thin < 1 else {})}
        if m not in materials:
            materials.append(m)
        return materials.index(m)

    def primitive(L, mode, colour, thin=1, look="line"):
        known, index = {}, []
        for p in (p for one in L for p in one):
            index.append(known.setdefault((round(p[0], 3), round(p[2], 3), round(p[1], 3)), len(known)))
        for values, code, kind, target in (([v for p in known for v in p], "f", "VEC3", 34962), (index, "I", "SCALAR", 34963)):
            views.append({"buffer": 0, "byteOffset": len(data), "byteLength": 4 * len(values), "target": target})
            data.extend(struct.pack(f"<{len(values)}{code}", *values))
            accessors.append({"bufferView": len(views) - 1, "componentType": 5126 if code == "f" else 5125, "count": len(known) if code == "f" else len(index), "type": kind})
        low, high = zip(*((min(v), max(v)) for v in zip(*known)))
        accessors[-2].update(min=[struct.unpack("<f", struct.pack("<f", v))[0] for v in low], max=[struct.unpack("<f", struct.pack("<f", v))[0] for v in high])
        return {"attributes": {"POSITION": len(accessors) - 2}, "indices": len(accessors) - 1, "mode": mode, "material": material(colour, thin, look)}
    for o in parts(S):
        P = [primitive(q[k], mode, q[c], *((q.get("thin", 1), q["look"]) if mode == 4 else ())) for q in o.get("painted", [o]) for k, mode, c in (("triangles", 4, "fill"), ("lines", 1, "edge")) if q[k]]
        if P:
            meshes.append({"name": o["name"], "primitives": P})
            nodes.append({"name": o["name"] + (" (height unknown)" if o["told"].get("state") == "missing" else ""), "mesh": len(meshes) - 1, "extras": o["told"]})
    head = json.dumps({"asset": {"version": "2.0", "generator": "photo-to-plan"}, "scene": 0, "scenes": [{"name": S.site.get("name") or "plan", "nodes": list(range(len(nodes)))}], "nodes": nodes, "meshes": meshes, "materials": materials, "accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": len(data)}]}, ensure_ascii=False, separators=(",", ":")).encode()
    head += b" " * (-len(head) % 4)
    return struct.pack("<4sII", b"glTF", 2, 28 + len(head) + len(data)) + struct.pack("<I4s", len(head), b"JSON") + head + struct.pack("<I4s", len(data), b"BIN\0") + bytes(data)
