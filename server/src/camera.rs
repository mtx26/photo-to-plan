//! From a pixel to a line of sight, and from a place to its pixel. A lens bends a picture as the division model tells (`bend`), and may
//! draw on a cylinder or draw angles (`Lens`). yaw 0 looks up the plan, clockwise.
use serde::Deserialize;

pub type Place = [f64; 3];
pub type Pixel = [f64; 2];

/// What draws the picture once it is bent: `tube` of the old program, more than nothing for a cylinder, less for a fisheye.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub enum Lens {
    #[default]
    Flat,
    Cylinder,
    Fisheye,
}

/// A photo laid on the plan, as it is kept.
#[derive(Clone, Debug, Deserialize)]
pub struct Pose {
    pub x: f64,
    pub y: f64,
    pub height_m: f64,
    pub yaw_deg: f64,
    pub pitch_deg: f64,
    pub roll_deg: f64,
    pub focal_px: f64,
    #[serde(default)]
    pub distortion: f64,
    pub image: [f64; 2],
    #[serde(default)]
    pub centre: Option<Pixel>,
    #[serde(default)]
    pub lens: Option<String>,
}

#[derive(Clone, Debug)]
pub struct Camera {
    pub at: Place,
    pub size: [f64; 2],
    pub focal: f64,
    pub bend: f64,
    pub centre: Pixel,
    pub lens: Lens,
    pub roll: (f64, f64), // its cosine, its sine
    pub ahead: Place,
    pub right: Place,
    pub down: Place, // down the picture
}

impl From<&Pose> for Camera {
    fn from(c: &Pose) -> Self {
        let ((sa, ca), (sb, cb), (sr, cr)) = (c.yaw_deg.to_radians().sin_cos(), c.pitch_deg.to_radians().sin_cos(), c.roll_deg.to_radians().sin_cos());
        Camera {
            at: [c.x, c.y, c.height_m],
            size: c.image,
            focal: c.focal_px,
            bend: c.distortion,
            centre: c.centre.unwrap_or([c.image[0] / 2., c.image[1] / 2.]),
            lens: match c.lens.as_deref() {
                Some("cylinder") => Lens::Cylinder,
                Some("fisheye") => Lens::Fisheye,
                _ => Lens::Flat,
            },
            roll: (cr, sr),
            ahead: [sa * cb, -ca * cb, -sb],
            right: [ca, sa, 0.],
            down: [-sa * sb, ca * sb, -cb],
        }
    }
}

pub fn dot(a: Place, b: Place) -> f64 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

impl Camera {
    /// How far a place is ahead of the camera, to its right, and down its picture.
    pub fn seen_from(&self, p: Place) -> Place {
        let d = [p[0] - self.at[0], p[1] - self.at[1], p[2] - self.at[2]];
        [dot(d, self.ahead), dot(d, self.right), dot(d, self.down)]
    }

    /// The pixel of a place; none behind the camera, nor where the lens folds.
    pub fn project(&self, p: Place) -> Option<Pixel> {
        let [f, r, d] = self.seen_from(p);
        if !(f >= 0.05) {
            return None;
        }
        let (u, v, (c, s)) = (self.focal * r / f, self.focal * d / f, self.roll);
        let [u, v] = self.bent([u * c - v * s, u * s + v * c])?;
        Some([self.centre[0] + u, self.centre[1] + v])
    }

    /// Where this lens draws what a perfect one draws at this place, from the centre of the picture.
    pub fn bent(&self, [u, v]: Pixel) -> Option<Pixel> {
        let half = self.size[0] / 2.;
        let k = 1. - self.bend * (u * u + v * v) / (half * half);
        if !(0.2 < k && k < 2.) {
            return None;
        }
        let (u, v) = (u / k, v / k);
        Some(match self.lens {
            Lens::Flat => [u, v],
            Lens::Cylinder => {
                let a = (u / self.focal).atan();
                [self.focal * a, v * a.cos()]
            }
            Lens::Fisheye => {
                let r = u.hypot(v);
                let k = if r > 0. { self.focal * (r / self.focal).atan() / r } else { 1. };
                [u * k, v * k]
            }
        })
    }

    /// The way back of `bent`.
    pub fn straightened(&self, [u, v]: Pixel) -> Pixel {
        let [u, v] = match self.lens {
            Lens::Flat => [u, v],
            Lens::Cylinder => {
                let a = (u / self.focal).clamp(-1.5, 1.5); // past a quarter turn the cylinder shows nothing
                [self.focal * a.tan(), v / a.cos()]
            }
            Lens::Fisheye => {
                let r = u.hypot(v);
                let k = if r > 0. { self.focal * (r / self.focal).min(1.5).tan() / r } else { 1. };
                [u * k, v * k]
            }
        };
        let half = self.size[0] / 2.;
        let q = self.bend * (u * u + v * v) / (half * half);
        if q == 0. {
            return [u, v];
        }
        let k = ((1. + 4. * q).max(0.).sqrt() - 1.) / (2. * q);
        [u * k, v * k]
    }

    /// The way, on the site, of what is seen at a pixel: `focal` long ahead.
    pub fn sight(&self, uv: Pixel) -> Place {
        let [u, v] = self.straightened([uv[0] - self.centre[0], uv[1] - self.centre[1]]);
        let (c, s) = self.roll;
        let (u, v) = (u * c + v * s, v * c - u * s);
        [0, 1, 2].map(|i| self.focal * self.ahead[i] + u * self.right[i] + v * self.down[i])
    }

    /// The place seen at a pixel at this height; none when the sight does not meet it.
    pub fn ground(&self, uv: Pixel, z: f64) -> Option<[f64; 2]> {
        let d = self.sight(uv);
        let t = (z - self.at[2]) / d[2];
        (t > 0. && t.is_finite()).then(|| [self.at[0] + t * d[0], self.at[1] + t * d[1]])
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_pixel_goes_to_the_ground_and_back() {
        for lens in [None, Some("cylinder"), Some("fisheye")] {
            let pose = Pose { x: 3., y: 8., height_m: 1.7, yaw_deg: 20., pitch_deg: 12., roll_deg: 3., focal_px: 900., distortion: -0.08, image: [1200., 900.], centre: None, lens: lens.map(String::from) };
            let c = Camera::from(&pose);
            for uv in [[600., 450.], [100., 700.], [1150., 880.]] {
                let [x, y] = c.ground(uv, 0.).unwrap();
                let back = c.project([x, y, 0.]).unwrap();
                assert!((back[0] - uv[0]).hypot(back[1] - uv[1]) < 1e-6, "{lens:?} {uv:?} {back:?}");
            }
        }
    }
}
