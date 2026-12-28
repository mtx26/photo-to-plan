"""The plan in 3D as one glTF file (GLB): what the 3D screen of the editor shows, and what another program opens. Plain shapes in the
colours of the plan, never an image. A thing whose height nobody read lies on the ground as its outline, and says so."""
import json
import math
import re
import struct
from pathlib import Path

from .walk import outline

# [fill, outline] of each look: told once, where the plan is drawn
LOOK = {k: (fill, edge) for k, fill, edge in re.findall(r'(\w+): \["(#\w{6})", "(#\w{6})"\]', next(l for l in (Path(__file__).parent / "editor.html").read_text(encoding="utf-8").splitlines() if l.startswith("const LOOK =")))}
PAPER, CONTOUR = "#fbfcfa", "#e3e8df"
RANK = ("ground", "movable", "go_around", "covered", "closed", "enclosed", "line")  # what is drawn over what, as on the plan
CELL = .5  # metres between two heights of the ground
MOST = 40000  # cells: a larger site has larger ones


class Land:
    """The ground as flat triangles between heights read every `step` metres. What is drawn on it is cut along them, so that it lies on it."""

    def __init__(self, ground, wide, high):
        self.step = max(CELL, math.sqrt(wide * high / MOST))
        self.nx, self.ny = math.ceil(wide / self.step), math.ceil(high / self.step)
        self.sx, self.sy = wide / self.nx, high / self.ny
        self.Z = [[ground(i * self.sx, j * self.sy) for i in range(self.nx + 1)] for j in range(self.ny + 1)]

    def at(self, x, y):
        u, v = max(0, min(self.nx - 1e-9, x / self.sx)), max(0, min(self.ny - 1e-9, y / self.sy))
        i, j = int(u), int(v)
        a, b, Z = u - i, v - j, self.Z
        if a + b <= 1:
            return Z[j][i] + a * (Z[j][i + 1] - Z[j][i]) + b * (Z[j + 1][i] - Z[j][i])
        return Z[j + 1][i + 1] + (1 - a) * (Z[j + 1][i] - Z[j + 1][i + 1]) + (1 - b) * (Z[j][i + 1] - Z[j + 1][i + 1])

    def whole(self):
        out = []
        for j in range(self.ny):
            for i in range(self.nx):
                A, B, C, D = ((k * self.sx, l * self.sy, self.Z[l][k]) for k, l in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)))
                out += [(A, B, D), (B, C, D)]
        return out

    def laid(self, P, lift):
        """An outline as triangles that lie on the ground."""
        out, X, Y = [], [p[0] for p in P], [p[1] for p in P]
        for t in triangles(P):
            t = [P[k][:2] for k in t]
            X, Y = [p[0] for p in t], [p[1] for p in t]
            for i in range(max(0, int(min(X) / self.sx)), min(self.nx, int(max(X) / self.sx) + 1)):
                for j in range(max(0, int(min(Y) / self.sy)), min(self.ny, int(max(Y) / self.sy) + 1)):
                    x, y, a, b = i * self.sx, j * self.sy, self.sx, self.sy
                    for half in (((x, y), (x + a, y), (x, y + b)), ((x + a, y), (x + a, y + b), (x, y + b))):
                        c = _within(t, half)
                        c = [(*p, self.at(*p) + lift) for p in c]
                        out += [(c[0], c[k], c[k + 1]) for k in range(1, len(c) - 1)]
        return out

    def line(self, P, lift, dashed=False):
        """The edges of an outline, laid on the ground; in dashes, of the size of those of the plan."""
        out = []
        for a, b in zip(P, P[1:]):
            if dashed and (l := math.dist(a[:2], b[:2])):
                at = lambda d: tuple(a[k] + (b[k] - a[k]) * min(1, d / l) for k in (0, 1))
                out += [((*p, self.at(*p) + lift), (*q, self.at(*q) + lift)) for i in range(math.ceil(l / .4)) for p, q in [(at(i * .4), at(i * .4 + .25))]]
                continue
            n = max(1, math.ceil(math.dist(a[:2], b[:2]) / self.step * 2))
            L = [[a[k] + (b[k] - a[k]) * i / n for k in (0, 1)] for i in range(n + 1)]
            L = [(*p, self.at(*p) + lift) for p in L]
            out += list(zip(L, L[1:]))
        return out


def _within(P, C):
    """The part of a triangle inside another one, both turning the same way or not."""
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
    land = Land(S.ground, e["width_m"], e["height_m"])
    W, H = e["width_m"], e["height_m"]
    out = [{"name": "ground", "fill": PAPER, "edge": CONTOUR, "triangles": land.whole(), "lines": land.line([(0, 0), (W, 0), (W, H), (0, H), (0, 0)], .01), "told": {"does": "land"}}]
    up = {t["id"] for t in S.things if "lies" not in t and S.faces(t)}
    flat = [q for q in sorted(s["elements"], key=lambda q: RANK.index(q["does"])) if q["id"] not in up and q["look"] != "invisible"]
    for n, q in enumerate(flat):
        P, (fill, edge) = [tuple(p) for p in outline(q["shape"])], LOOK[q["look"]]
        lift, line = .012 + .004 * min(n, 20), q["does"] == "line"
        lies = q["does"] == "ground" or any(t["id"] == q["id"] and "lies" in t for t in S.things)
        out.append({"name": q["name"], "fill": fill, "edge": edge, "triangles": [] if line else land.laid(P, lift), "lines": land.line(P if line else [*P, P[0]], lift + .004, not lies), "told": {"id": q["id"], "does": q["does"], "state": "flat" if lies else "missing"}})
    for t in S.things:
        if t["id"] not in up:
            continue
        F, (fill, edge) = S.faces(t), LOOK["leaves" if t["form"] == "round" else t["look"]]
        above = lambda k: round(t[k] - t["ground_m"], 2) if t.get(k) is not None else None
        told = {"id": t["id"], "does": t["does"], "form": t["form"], "state": t["state"], **{k: v for k in ("low_m", "high_m", "under_m") if (v := above(k)) is not None}, "margin_m": round(max(t["margins_m"].values(), default=0), 2), **({"why": t["why"]} if "why" in t else {})}
        out.append({"name": f"{t['name']} {t['part']}".strip(), "fill": fill, "edge": edge, "triangles": [tuple(f[k] for k in tri) for _, f in F for tri in triangles(f)], "lines": [] if t["form"] == "round" else edges(F), "told": told})
    return out


def _linear(colour):
    """glTF tells colours by the light they give, not as the web does."""
    return [round(v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4, 5) for v in (int(colour[k:k + 2], 16) / 255 for k in (1, 3, 5))] + [1]


def glb(S):
    """The whole plan as the bytes of a GLB file, in metres: x as on the plan, y up, z down the plan."""
    data, views, accessors, meshes, nodes, materials = bytearray(), [], [], [], [], []

    def material(colour):
        m = {"name": colour, "doubleSided": True, "pbrMetallicRoughness": {"baseColorFactor": _linear(colour), "metallicFactor": 0, "roughnessFactor": 1}}
        if m not in materials:
            materials.append(m)
        return materials.index(m)

    def primitive(L, mode, colour):
        known, index = {}, []
        for p in (p for one in L for p in one):
            index.append(known.setdefault((round(p[0], 3), round(p[2], 3), round(p[1], 3)), len(known)))
        for values, code, kind, target in (([v for p in known for v in p], "f", "VEC3", 34962), (index, "I", "SCALAR", 34963)):
            views.append({"buffer": 0, "byteOffset": len(data), "byteLength": 4 * len(values), "target": target})
            data.extend(struct.pack(f"<{len(values)}{code}", *values))
            accessors.append({"bufferView": len(views) - 1, "componentType": 5126 if code == "f" else 5125, "count": len(known) if code == "f" else len(index), "type": kind})
        low, high = zip(*((min(v), max(v)) for v in zip(*known)))
        accessors[-2].update(min=[struct.unpack("<f", struct.pack("<f", v))[0] for v in low], max=[struct.unpack("<f", struct.pack("<f", v))[0] for v in high])
        return {"attributes": {"POSITION": len(accessors) - 2}, "indices": len(accessors) - 1, "mode": mode, "material": material(colour)}
    for o in parts(S):
        P = [primitive(o[k], mode, o[c]) for k, mode, c in (("triangles", 4, "fill"), ("lines", 1, "edge")) if o[k]]
        if P:
            meshes.append({"name": o["name"], "primitives": P})
            nodes.append({"name": o["name"] + (" (height unknown)" if o["told"].get("state") == "missing" else ""), "mesh": len(meshes) - 1, "extras": o["told"]})
    head = json.dumps({"asset": {"version": "2.0", "generator": "photo-to-plan"}, "scene": 0, "scenes": [{"name": S.site.get("name") or "plan", "nodes": list(range(len(nodes)))}], "nodes": nodes, "meshes": meshes, "materials": materials, "accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": len(data)}]}, ensure_ascii=False, separators=(",", ":")).encode()
    head += b" " * (-len(head) % 4)
    return struct.pack("<4sII", b"glTF", 2, 28 + len(head) + len(data)) + struct.pack("<I4s", len(head), b"JSON") + head + struct.pack("<I4s", len(data), b"BIN\0") + bytes(data)
