"""Pinhole model of a camera over flat ground: from a point of the image to the ground, and back.
A wide lens bends the image towards its edges: `distortion` moves each point along its line to the centre of the image,
dividing its distance to the centre by 1 - distortion × that distance squared (in half image widths): the division
model, which holds to the edges of a wide lens where a plain square term folds the image. 0 for a perfect lens,
negative for the usual barrel.
Many wide cameras straighten their own lens another way and give an image drawn on a cylinder: upright things stay
straight, level ones bow. `lens: "cylinder"` says so; the radius of the cylinder is the focal length.
`lens: "fisheye"` is for a lens that draws angles, not places: as far from the centre as the thing is off the axis.
It is measured on the image alone, before anything else: straight things must be straight (`straighten`).

Frame of a site: metres, x to the right, y down the plan; yaw 0 points up the plan, clockwise.
"""
import math


class Camera:
    def __init__(self, c):
        self.x, self.y, (self.W, self.H) = c["x"], c["y"], c["image"]
        self.focal, self.height, self.bend = c["focal_px"], c["height_m"], c.get("distortion", 0)
        self.cu, self.cv = c.get("centre") or (self.W / 2, self.H / 2)  # elsewhere than in the middle once an image is cropped
        self.tube = curve(c.get("lens"), self.focal)
        self.known = c.get("points") or ()
        self._errors = None
        a, b, self.roll = (math.radians(c[k]) for k in ("yaw_deg", "pitch_deg", "roll_deg"))
        self.cos, self.sin, self.up = math.cos(self.roll), math.sin(self.roll), (math.cos(b), math.sin(b))
        self.fwd = (math.sin(a) * math.cos(b), -math.cos(a) * math.cos(b), -math.sin(b))
        self.right = (math.cos(a), math.sin(a), 0)
        self.down = (-math.sin(a) * math.sin(b), math.cos(a) * math.sin(b), -math.cos(b))  # down the image

    def project(self, x, y, z=0):
        """Pixel of a point of the site at height z, or None behind the camera."""
        f, r, w = self._ahead(x, y, z)
        if f < .05:
            return None
        u, v = self.focal * r / f, self.focal * w / f
        if (uv := bent(u * self.cos - v * self.sin, u * self.sin + v * self.cos, self.bend, self.W, self.tube)) is None:  # the lens is the sensor's: after the roll
            return None
        return self.cu + uv[0], self.cv + uv[1]

    def _ahead(self, x, y, z):
        """How far a point is ahead of the camera, to its right, and down its image."""
        dx, dy, dz = x - self.x, y - self.y, z - self.height
        (a, b, c), (d, e, _), (g, h, i) = self.fwd, self.right, self.down
        return dx * a + dy * b + dz * c, dx * d + dy * e, dx * g + dy * h + dz * i

    def slopes(self, x, y, z=0):
        """How the pixel of a point that `project` shows moves with x, y, height_m, yaw_deg, pitch_deg, roll_deg, focal_px and
        distortion: a pair for each. A point that moves does the reverse of the first three."""
        f, r, w = self._ahead(x, y, z)
        F, c, s, (cb, sb), turn = self.focal, self.cos, self.sin, self.up, math.pi / 180
        u, v = F * r / f, F * w / f
        p, q, bend, W, tube = u * c - v * s, u * s + v * c, self.bend, self.W, self.tube
        # what the lens does is told by small steps, whatever it is: towards the middle, where it never folds
        a, b, h, k = bent(p, q, bend, W, tube), 1e-6 if bend < 0 else -1e-6, -.001 if p > 0 else .001, -.001 if q > 0 else .001
        (pu, pv), (qu, qv), (bu, bv) = (((e[0] - a[0]) / d, (e[1] - a[1]) / d) for e, d in ((bent(p + h, q, bend, W, tube), h), (bent(p, q + k, bend, W, tube), k), (bent(p, q, bend + b, W, tube), b)))
        out = []
        for df, dr, dw in (*((-i, -j, -k) for i, j, k in zip(self.fwd, self.right, self.down)), (cb * r * turn, (sb * w - cb * f) * turn, -sb * r * turn), (w * turn, 0, -f * turn)):
            i, j = (F * dr - u * df) / f, (F * dw - v * df) / f
            i, j = i * c - j * s, i * s + j * c
            out.append((i * pu + j * qu, i * pv + j * qv))
        out.append(((p * qu - q * pu) * turn, (p * qv - q * pv) * turn))
        tu = tv = 0
        if tube:
            e = bent(p, q, bend, W, tube * (1 + 1e-6))
            tu, tv = (e[0] - a[0]) / 1e-6, (e[1] - a[1]) / 1e-6
        return [*out, ((p * pu + q * qu + tu) / F, (p * pv + q * qv + tv) / F), (bu, bv)]

    def upright(self, u, v, x, y):
        """Where the upright line through a place shows, as far up or down as what is seen at (u, v), or None: upright things lean
        in an image that looks up or down."""
        d = self._sight(u, v)
        return self.project(x, y, self.height + d[2] / (math.hypot(d[0], d[1]) or 1e-9) * math.hypot(x - self.x, y - self.y))

    def ground(self, u, v, z=0):
        """Point of the site seen at a pixel, at height z: (x, y, distance in metres), or None when the sight does not meet it: at or above the horizon, for what is lower than the eye."""
        d = self._sight(u, v)
        if not d[2] or (t := (z - self.height) / d[2]) <= 0:
            return None
        return self.x + t * d[0], self.y + t * d[1], t * math.hypot(d[0], d[1])

    def place(self, u, v, most, spread=0):
        """The place seen at a pixel, the error of the camera near there taken off: (x, y, distance) or None.

        At each of its known points the camera errs by a known amount: where it puts the point, less where the point
        is. A person seen near them carries nearly the same error: the mean of those errors, each weighing as the
        inverse square of its distance in the image, capped at `most` metres (0: none taken off). A known point is itself
        clicked and drawn to within a few decimetres: `spread`, a share of the width of the image, blends the points
        closer than that, so that the error of one click is not carried whole onto the people next to it. The plan stays as
        it is: only the reading of the camera is set right, place by place."""
        p = self.ground(u, v)
        if p is None or not most or not self.known:
            return p
        if self._errors is None:  # once for the camera: where it puts each known point, less where the point is
            at = [(q, self.ground(*q["image"])) for q in self.known]
            self._errors = [(*q["image"], a[0] - q["ground"][0], a[1] - q["ground"][1]) for q, a in at if a]
        ex = ey = w = 0
        for qu, qv, dx, dy in self._errors:
            k = 1 / ((qu - u) ** 2 + (qv - v) ** 2 + (spread * self.W) ** 2 + 1)
            ex, ey, w = ex + k * dx, ey + k * dy, w + k
        if not w:
            return p
        ex, ey = ex / w, ey / w
        big = math.hypot(ex, ey) / most
        if big > 1:
            ex, ey = ex / big, ey / big
        x, y = p[0] - ex, p[1] - ey
        return x, y, math.hypot(x - self.x, y - self.y)

    def _sight(self, u, v):
        """The direction, in the site, of what is seen at a pixel."""
        u, v = unbent(u - self.cu, v - self.cv, self.bend, self.W, self.tube)
        c, s = self.cos, self.sin
        u, v = u * c + v * s, -u * s + v * c
        return [self.focal * self.fwd[i] + u * self.right[i] + v * self.down[i] for i in range(3)]

    @property
    def field_deg(self):
        """How wide the camera sees, on the plan: between the two sides of its image, whatever its lens and its tilt."""
        wide = 0
        for v in (0, self.H / 2, self.H):
            (lx, ly, _), (rx, ry, _) = self._sight(0, v), self._sight(self.W, v)
            wide = max(wide, abs(math.degrees(math.atan2(lx * ry - ly * rx, lx * rx + ly * ry))))
        return wide


def curve(lens, focal):
    """What `bent` needs to know of a lens: the radius of its cylinder, less the focal length of a fisheye, 0 when flat."""
    return {"cylinder": focal, "fisheye": -focal}.get(lens, 0)


def bent(u, v, bend, W, tube=0):
    """Where this lens draws what a perfect one would draw at (u, v) from the centre of the image, or None so far off
    the axis that this model of the lens folds back on itself: not in the image. tube: see `curve`."""
    k = 1 - bend * (u * u + v * v) / (W / 2) ** 2
    if not .2 < k < 2:
        return None
    u, v = u / k, v / k
    if tube > 0:
        a = math.atan(u / tube)
        u, v = tube * a, v * math.cos(a)
    elif tube and (r := math.hypot(u, v)):
        k = -tube * math.atan(r / -tube) / r
        u, v = u * k, v * k
    return u, v


def unbent(u, v, bend, W, tube=0):
    """The place, from the centre of the image, where a perfect lens would draw what this lens draws at (u, v)."""
    if tube > 0:
        a = max(-1.5, min(1.5, u / tube))  # past a quarter turn the cylinder shows nothing
        u, v = tube * math.tan(a), v / math.cos(a)
    elif tube and (r := math.hypot(u, v)):
        k = -tube * math.tan(min(1.5, r / -tube)) / r
        u, v = u * k, v * k
    q = bend * (u * u + v * v) / (W / 2) ** 2
    if not q:
        return u, v
    k = (math.sqrt(max(0, 1 + 4 * q)) - 1) / (2 * q)  # the way back of r / (1 - bend r²), a quadratic
    return u * k, v * k
