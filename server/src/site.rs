//! What is kept of a plan: the things drawn, the photos laid, the marks, what was clicked of heights. As the files of the current program hold them.
use crate::{camera::Pose, models::Model, plane::{Point, Shape}};
use serde::{Deserialize, Serialize};
use std::{collections::HashMap, path::Path, sync::Arc};

#[derive(Clone, Copy, Debug, Deserialize, Serialize, PartialEq, Eq, Hash)]
#[serde(rename_all = "snake_case")]
pub enum Does {
    Enclosed,
    Line,
    Closed,
    GoAround,
    Covered,
    Movable,
    Ground,
}

#[derive(Clone, Debug, Deserialize)]
pub struct Element {
    pub id: String,
    pub name: String,
    pub does: Does,
    pub look: String,
    pub shape: Shape,
    pub thing: Option<String>,
    pub material: Option<String>,
    pub colour: Option<String>,
    pub thickness_m: Option<f64>,
    pub height_m: Option<f64>,
    pub front_deg: Option<f64>,
    #[serde(default)]
    pub roof: Roof,
    pub pieces: Option<Pieces>,
}

#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Roof {
    pub over: Option<Shape>,
    pub panels: Vec<Shape>,
    pub cover: Option<String>,
}

#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Pieces {
    pub size_m: Option<[f64; 2]>,
    pub joint_m: Option<f64>,
    pub joint: Option<String>,
}

#[derive(Clone, Copy, Debug, Deserialize)]
pub struct Extent {
    pub width_m: f64,
    pub height_m: f64,
}

/// The settings the 3D uses; docs/design.md tells what each is.
#[derive(Clone, Debug, Deserialize)]
#[serde(default)]
pub struct Settings {
    pub plan_error_m: f64,
    pub mark_height_margin_m: f64,
    pub tie_error_m: f64,
    pub photo_click_share: f64,
    pub leaves_m: f64,
    pub height_sure_m: f64,
    pub roof_over_m: f64,
    pub roof_thick_m: f64,
    pub post_width_m: f64,
    pub line_thickness_m: f64,
    pub window_inset_m: f64,
    pub water_bed_m: f64,
}
impl Default for Settings {
    fn default() -> Self {
        Settings { plan_error_m: 0.1, mark_height_margin_m: 0.05, tie_error_m: 0.05, photo_click_share: 0.001, leaves_m: 0.4, height_sure_m: 0.2, roof_over_m: 0.6, roof_thick_m: 0.1, post_width_m: 0.12, line_thickness_m: 0.1, window_inset_m: 0.08, water_bed_m: 0.5 }
    }
}

#[derive(Clone, Debug, Deserialize)]
pub struct Site {
    pub name: Option<String>,
    pub extent: Extent,
    #[serde(default)]
    pub settings: Settings,
    pub elements: Vec<Element>,
    #[serde(default)]
    pub things: HashMap<String, Arc<Model>>,
    #[serde(default)]
    pub materials: HashMap<String, crate::materials::Material>,
}

#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum Form {
    Flat,
    Lean,
    Gable,
    Hip,
    Round,
}

#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Eq, Hash)]
#[serde(rename_all = "lowercase")]
pub enum What {
    Top,
    Low,
    High,
    Under,
    Foot,
    Sides,
    Window,
    Door,
    Gate,
    Skylight,
}
impl What {
    pub fn opening(self) -> bool {
        matches!(self, What::Window | What::Door | What::Gate | What::Skylight)
    }
    pub fn name(self) -> &'static str {
        match self {
            What::Top => "top",
            What::Low => "low",
            What::High => "high",
            What::Under => "under",
            What::Foot => "foot",
            What::Sides => "sides",
            What::Window => "window",
            What::Door => "door",
            What::Gate => "gate",
            What::Skylight => "skylight",
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize)]
#[serde(untagged)]
pub enum Clicked {
    One(Point),
    Two([Point; 2]),
}

/// One height told or clicked, or an opening told by two of its corners.
#[derive(Clone, Debug, Deserialize)]
pub struct Read {
    pub what: What,
    pub photo: Option<String>,
    pub image: Option<Clicked>,
    pub at: Option<Point>,
    pub metres: Option<f64>,
    pub sure_m: Option<f64>,
    pub px: Option<f64>,
    pub panes: Option<[u32; 2]>,
    pub inset_m: Option<f64>,
    pub colour: Option<String>,
    pub frame_colour: Option<String>,
    #[serde(skip)]
    pub from: Option<String>, // what told it, when it was not clicked for this
}

/// All that was told of the height of a thing, or of one of its parts.
#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Told {
    pub id: String,
    pub part: String,
    pub plan: Option<String>,
    pub form: Option<Form>,
    pub ridge: Option<String>,
    pub flat: bool,
    pub posts: bool,
    pub glass: bool,
    pub round_top: bool,
    pub open: bool,
    pub braces: bool,
    pub look: Option<String>,
    pub cover: Option<String>,
    pub back_deg: Option<f64>,
    pub stack: Option<u32>,
    pub deep_m: Option<f64>,
    pub bed_m: Option<f64>,
    pub bars: Vec<Point>,
    pub bricks: Vec<String>,
    pub joint: Option<String>,
    pub cover_colour: Option<String>,
    pub panels_colour: Option<String>,
    pub panels_joint: Option<String>,
    pub panels_joint_m: Option<f64>,
    pub frames_colour: Option<String>,
    pub bed_look: Option<String>,
    pub bed_colour: Option<String>,
    pub carries: Vec<String>,
    pub edge_colour: Option<String>,
    pub cover_material: Option<String>,
    pub shape: Option<Shape>,
    pub reads: Option<Vec<Read>>,
}

#[derive(Clone, Debug, Deserialize)]
pub struct Mark {
    pub id: String,
    pub name: String,
    pub x: Option<f64>,
    pub y: Option<f64>,
    pub z: Option<f64>,
    pub margin_m: Option<f64>,
    #[serde(default)]
    pub raised: bool,
}
impl Mark {
    pub fn place(&self) -> Option<Point> {
        Some([self.x?, self.y?])
    }
}

#[derive(Clone, Debug, Deserialize)]
pub struct Tie {
    pub kind: String,
    #[serde(default)]
    pub marks: Vec<String>,
    pub metres: Option<f64>,
    pub sure_m: Option<f64>,
}

#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Marks {
    pub marks: Vec<Mark>,
    pub ties: Vec<Tie>,
}

#[derive(Clone, Debug, Deserialize)]
pub struct Click {
    pub mark: String,
    pub image: Point,
    pub at: Option<String>,
}

#[derive(Clone, Debug)]
pub struct Photo {
    pub id: String,
    pub name: String,
    pub above: bool,
    pub marks: Vec<Click>,
    pub pose: Option<Pose>, // none for one not laid yet, or a view from above
}
impl<'de> Deserialize<'de> for Photo {
    fn deserialize<D: serde::Deserializer<'de>>(d: D) -> Result<Self, D::Error> {
        #[derive(Deserialize)]
        struct Kept {
            id: String,
            name: String,
            view: Option<String>,
            #[serde(default)]
            marks: Vec<Click>,
            #[serde(flatten)]
            rest: serde_json::Value,
        }
        let k = Kept::deserialize(d)?;
        let above = k.view.as_deref() == Some("above");
        Ok(Photo { id: k.id, name: k.name, above, marks: k.marks, pose: if above { None } else { serde_json::from_value(k.rest).ok() } })
    }
}

/// A survey of the ground: heights every `step_m` in the frame of the country.
#[derive(Clone, Debug, Deserialize)]
pub struct Survey {
    rows: Vec<Vec<f64>>,
    zero: f64,
    turn_deg: f64,
    plan: Point,
    place: Point,
    e: f64,
    n: f64,
    step_m: f64,
}
impl Survey {
    pub fn at(&self, x: f64, y: f64) -> f64 {
        let ((s, c), x, y) = (self.turn_deg.to_radians().sin_cos(), x - self.plan[0], y - self.plan[1]);
        let within = |v: f64, n: usize| (v / self.step_m).clamp(0., n as f64 - 1.001);
        let (u, v) = (within(self.place[0] + x * c - y * s - self.e, self.rows[0].len()), within(self.place[1] - x * s - y * c - self.n, self.rows.len()));
        let (i, j, u, v) = (u as usize, v as usize, u.fract(), v.fract());
        let along = |j: usize| self.rows[j][i] * (1. - u) + self.rows[j][i + 1] * u;
        along(j) * (1. - v) + along(j + 1) * v - self.zero
    }
}

/// A plan and all that is kept beside it.
#[derive(Clone, Debug)]
pub struct Plan {
    pub site: Site,
    pub photos: Vec<Photo>,
    pub marks: Marks,
    pub heights: Vec<Told>,
    pub survey: Option<Survey>,
}

impl Plan {
    /// Read from the files of the current program, `SITE.json` and `SITE.photos/`: nothing is written.
    pub fn read(path: &Path) -> Result<Self, String> {
        fn json<T: serde::de::DeserializeOwned>(path: &Path) -> Result<Option<T>, String> {
            match std::fs::read(path) {
                Ok(data) => serde_json::from_slice(&data).map(Some).map_err(|e| format!("{}: {e}", path.display())),
                Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(None),
                Err(e) => Err(format!("{}: {e}", path.display())),
            }
        }
        let beside = path.with_extension("photos");
        let site: serde_json::Value = json(path)?.ok_or_else(|| format!("{} is not there", path.display()))?;
        let apart: Option<serde_json::Value> = json(&beside.join("materials.json"))?;
        let later: Vec<serde_json::Value> = json(&beside.join("later.json"))?.unwrap_or_default();
        let heights: Vec<serde_json::Value> = json(&beside.join("solids.json"))?.unwrap_or_default();
        let bad = |e: serde_json::Error| format!("{}: {e}", path.display());
        Ok(Plan {
            site: serde_json::from_value(crate::kept::whole_site(site, apart)).map_err(bad)?,
            photos: json(&beside.join("photos.json"))?.unwrap_or_default(),
            marks: json(&beside.join("marks.json"))?.unwrap_or_default(),
            heights: serde_json::from_value(crate::kept::whole_heights(heights, later)).map_err(bad)?,
            survey: json(&beside.join("heights.json"))?,
        })
    }
}
