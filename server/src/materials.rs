//! Materials an AI makes for one plan: a colour, then up to four layers of plain shapes laid over it. A face names one by a token,
//! `~name`, `~!name` for a roof, followed by the colours it was given in turn: ` #6b6255`.
use serde::{Deserialize, Serialize};
use std::{collections::HashMap, f64::consts::PI, sync::{Arc, Mutex}};

pub type Rgb = [f64; 3];
/// The numbers of a layer that a picture is drawn from: seven times four.
pub type Packed = [f64; 28];

const SHAPES: [&str; 6] = ["round", "chip", "leaf", "box", "line", "cloud"];
/// The share of its length by its width that one covers, and how light it is as a whole when its rim is black: measured.
const AREA: [(f64, f64); 4] = [(PI / 4., 0.59), (0.6, 0.52), (2. / 3., 0.66), (1., 0.58)];
const LINE: usize = 4;
const CLOUD: usize = 5;

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Material {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub about: Option<String>,
    pub near: String,
    pub colour: String,
    pub layers: Vec<Layer>,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Layer {
    pub shape: String,
    pub size_m: [f64; 2],
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub every_m: Option<[f64; 2]>,
    pub colours: Vec<String>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub any_way: bool,
    #[serde(flatten)]
    pub options: Options,
}

#[derive(Clone, Copy, Debug, Default, Serialize, Deserialize, PartialEq)]
#[serde(default)]
pub struct Options {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub turn_deg: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub shift: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub jitter: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub share: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub strength: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub vary: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub rim: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub bend_m: Option<f64>,
}

pub fn rgb(c: &str) -> Rgb {
    [1, 3, 5].map(|i| c.get(i..i + 2).and_then(|v| u8::from_str_radix(v, 16).ok()).map_or(0., f64::from))
}

pub fn hex(c: Rgb) -> String {
    let [r, g, b] = c.map(|v| v.round_ties_even().clamp(0., 255.) as u8);
    format!("#{r:02x}{g:02x}{b:02x}")
}

impl Material {
    pub fn packed(&self) -> Vec<Packed> {
        self.layers.iter().enumerate().map(|(n, l)| l.packed(n)).collect()
    }

    /// Its colour from so far that no shape shows.
    pub fn afar(&self) -> String {
        hex(self.packed().iter().fold(rgb(&self.colour), |c, l| [0, 1, 2].map(|i| c[i] + (l[19 + 4 * i] - c[i]) * l[1] * l[2])))
    }

    /// The same, all its colours moved so that it has this one from afar.
    pub fn tinted(&self, colour: &str) -> Self {
        let (mut m, to) = (self.clone(), rgb(colour));
        for _ in 0..6 {
            // a colour stops at 0 and 255: what is lost there is given back by the others
            let now = rgb(&m.afar());
            let put = |c: &mut String| {
                let v = rgb(c);
                *c = hex([0, 1, 2].map(|i| v[i] * ((to[i] + 1.) / (now[i] + 1.))));
            };
            put(&mut m.colour);
            m.layers.iter_mut().flat_map(|l| &mut l.colours).for_each(put);
        }
        m
    }
}

impl Layer {
    fn packed(&self, n: usize) -> Packed {
        let what = SHAPES.iter().position(|s| *s == self.shape).unwrap_or(CLOUD);
        let (o, [a, b], [x, y]) = (&self.options, self.size_m, self.every_m.unwrap_or([1., 1.]));
        let (share, jitter, rim) = (o.share.unwrap_or(1.), o.jitter.unwrap_or(0.), o.rim.unwrap_or(0.));
        let colours: Vec<Rgb> = self.colours.iter().map(|c| rgb(c)).collect();
        let (cover, fine) = match what {
            CLOUD => (0.5, a.min(b)),
            LINE => (share * b / y, y),
            _ => {
                let cover = share * AREA[what].0 * a * b / x / y;
                let over = if jitter != 0. || self.any_way { 1.25 + 0.75 * jitter * jitter } else { 1. }; // laid at random, they cover one another: measured
                (1. - (1. - cover / over).max(0.).powf(over), a.min(b))
            }
        };
        let light = AREA.get(what).map_or(1., |a| 1. - rim * (1. - a.1));
        let mean = [0, 1, 2].map(|k| colours.iter().map(|c| c[k]).sum::<f64>() / colours.len() as f64 * light);
        let mut out = [0.; 28];
        let first = [what as f64, o.strength.unwrap_or(1.), cover, fine, x, y, a / 2., b / 2., o.turn_deg.unwrap_or(0.).to_radians(), (2 * n + usize::from(self.any_way)) as f64, o.shift.unwrap_or(0.), jitter, share, o.vary.unwrap_or(0.), if what == LINE { o.bend_m.unwrap_or(0.) } else { rim }, colours.len() as f64];
        out[..16].copy_from_slice(&first);
        for i in 0..3 {
            out[16 + 4 * i..19 + 4 * i].copy_from_slice(&colours[i % colours.len()]);
            out[19 + 4 * i] = mean[i];
        }
        out.map(|v| (v * 1e5).round_ties_even() / 1e5)
    }
}

/// A material in the colours it was given.
#[derive(Debug)]
pub struct Stuff {
    pub name: String,
    pub made: Material,
    pub roof: bool, // of a roof, which does not take what its walls are made of
    pub afar: String,
    pub packed: Vec<Packed>,
}

/// The materials of a plan, and those worked out of them.
#[derive(Debug, Default)]
pub struct Stuffs {
    pub made: HashMap<String, Arc<Material>>,
    known: Mutex<HashMap<String, Arc<Stuff>>>,
}

impl Stuffs {
    pub fn new(made: HashMap<String, Arc<Material>>) -> Self {
        Stuffs { made, known: Mutex::default() }
    }

    /// A look, as a face is drawn with it: one that names a material of this plan becomes its token.
    pub fn told(&self, look: &str, roof: bool) -> String {
        let (name, own) = look.split_once(" #").map_or((look, None), |(a, b)| (a, Some(b)));
        if !self.made.contains_key(name) {
            return look.into();
        }
        format!("~{}{name}{}", if roof { "!" } else { "" }, own.map(|c| format!(" #{c}")).unwrap_or_default())
    }

    /// The material a look tells, or none.
    pub fn read(&self, look: &str) -> Option<Arc<Stuff>> {
        let token = look.strip_prefix('~')?;
        if let Some(s) = self.known.lock().unwrap().get(look) {
            return Some(s.clone());
        }
        let mut told = token.split(" #");
        let name = told.next()?;
        let (name, roof) = name.strip_prefix('!').map_or((name, false), |n| (n, true));
        let made = told.fold(Material::clone(self.made.get(name)?), |m, c| m.tinted(&format!("#{c}")));
        let s = Arc::new(Stuff { name: name.into(), roof, afar: made.afar(), packed: made.packed(), made });
        self.known.lock().unwrap().insert(look.into(), s.clone());
        Some(s)
    }
}
