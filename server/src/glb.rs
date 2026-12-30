//! The 3D as a file (glTF binary), for the page and for other programs: x as on the plan, y up, z down the plan.
use crate::{built::Built, camera::{Place, dot}, drawing::{Painted, Part}, materials::rgb, plane::round, scene::State};
use rayon::prelude::*;
use serde_json::{Map, Value, json};
use std::collections::HashMap;

/// glTF tells colours by the light they give, not as the web does.
fn linear(colour: &str, thin: f64) -> [f64; 4] {
    let c = rgb(colour).map(|v| v / 255.).map(|v| round(if v <= 0.04045 { v / 12.92 } else { ((v + 0.055) / 1.055).powf(2.4) }, 5));
    [c[0], c[1], c[2], thin]
}

/// What covers a face, as a material of the file.
fn ink(q: &Painted) -> Value {
    let mut m = json!({"name": q.look, "doubleSided": true, "pbrMetallicRoughness": {"baseColorFactor": linear(&q.fill, q.thin), "metallicFactor": 0, "roughnessFactor": 1}});
    if q.thin < 1. {
        m["alphaMode"] = json!("BLEND");
    }
    let mut more = Map::new();
    if !q.bricks.is_empty() {
        more.insert("bricks".into(), json!(q.bricks));
    }
    if q.turn_deg != 0. {
        more.insert("turn_deg".into(), json!(q.turn_deg));
    }
    if let Some(p) = &q.pieces {
        more.insert("pieces".into(), json!(p));
    }
    if let Some(s) = &q.strokes {
        more.insert("strokes".into(), json!(s));
    }
    if let Some(s) = &q.stuff {
        let mut made = json!({"name": s.name, "near": s.made.near, "colour": s.made.colour, "layers": s.made.layers});
        if s.roof {
            made["roof"] = json!(true);
        }
        more.insert("material".into(), made);
        more.insert("packed".into(), json!([rgb(&s.made.colour), s.packed.iter().map(|l| l.to_vec()).collect::<Vec<_>>()]));
    }
    if !more.is_empty() {
        m["extras"] = Value::Object(more);
    }
    m
}

/// Corners, each once, and which of them make the triangles or the lines.
struct Drawn {
    at: Vec<[f32; 3]>,
    ways: Vec<[f32; 3]>,
    index: Vec<u32>,
    mode: u8,
    ink: String,
}

fn drawn<const N: usize>(q: &Painted, all: &[[u32; N]], ink: String) -> Drawn {
    let soft = N == 3 && !q.ways.is_empty();
    let turned = |p: Place| [p[0], p[2], p[1]].map(|v| round(v, 3) + 0.); // no -0
    let mut known: HashMap<[u64; 6], u32> = HashMap::new();
    let mut d = Drawn { at: vec![], ways: vec![], index: Vec::with_capacity(N * all.len()), mode: if N == 3 { 4 } else { 1 }, ink };
    for &i in all.iter().flatten() {
        let (p, n) = (turned(q.corners[i as usize]), if soft { turned(q.ways[i as usize]) } else { [0.; 3] });
        let key = [p[0], p[1], p[2], n[0], n[1], n[2]].map(f64::to_bits);
        let next = known.len() as u32;
        d.index.push(*known.entry(key).or_insert_with(|| {
            d.at.push(p.map(|v| v as f32));
            if soft {
                let long = dot(n, n).sqrt().max(1e-9);
                d.ways.push(n.map(|v| (v / long) as f32));
            }
            next
        }));
    }
    d
}

fn told(p: &Part) -> Value {
    let t = &p.told;
    let Some(does) = &t.does else { return json!({"does": "land"}) };
    let mut o = json!({"id": t.id, "does": does});
    let Some(form) = &t.form else {
        o["state"] = json!(if t.state == Some(State::Missing) { "missing" } else { "flat" });
        if t.bed {
            o["bed"] = json!(true);
        }
        return o;
    };
    o["form"] = json!(form);
    o["state"] = json!(match t.state { Some(State::Doubtful) => "doubtful", Some(State::Missing) => "missing", _ => "done" });
    for (k, v) in ["low_m", "high_m", "under_m"].iter().zip(t.heights) {
        if let Some(v) = v {
            o[*k] = json!(round(v, 2));
        }
    }
    o["margin_m"] = json!(round(t.margin_m, 2));
    if let Some(why) = &t.why {
        o["why"] = json!(why);
    }
    o
}

pub fn file(name: &str, plans: &[&str], parts: &[&Part]) -> Vec<u8> {
    let made: Vec<Vec<Drawn>> = parts.par_iter().map(|p| p.painted.iter().flat_map(|q| {
        let line = Painted { look: "line".into(), fill: q.edge.clone(), thin: 1., ..Painted::default() };
        [
            (!q.triangles.is_empty()).then(|| drawn(q, &q.triangles, ink(q).to_string())),
            (!q.lines.is_empty()).then(|| drawn(q, &q.lines, ink(&line).to_string())),
        ]
    }).flatten().collect()).collect();
    let (mut data, mut views, mut accessors, mut meshes, mut nodes): (Vec<u8>, Vec<Value>, Vec<Value>, Vec<Value>, Vec<Value>) = Default::default();
    let mut inks: HashMap<&str, usize> = HashMap::new();
    let mut said: Vec<&str> = vec![];
    for (p, all) in parts.iter().zip(&made).filter(|m| !m.1.is_empty()) {
        let mut of = vec![];
        for d in all {
            let mut keep = |bytes: &mut dyn Iterator<Item = [u8; 4]>, target: u32, accessor: Value| {
                let from = data.len();
                bytes.for_each(|b| data.extend(b));
                views.push(json!({"buffer": 0, "byteOffset": from, "byteLength": data.len() - from, "target": target}));
                let mut a = accessor;
                a["bufferView"] = json!(views.len() - 1);
                accessors.push(a);
                accessors.len() - 1
            };
            let ends = |f: fn(f32, f32) -> f32| std::array::from_fn::<f32, 3, _>(|k| d.at.iter().map(|p| p[k]).reduce(f).unwrap_or(0.));
            let places = keep(&mut d.at.iter().flatten().map(|v| v.to_le_bytes()), 34962, json!({"componentType": 5126, "count": d.at.len(), "type": "VEC3", "min": ends(f32::min).map(f64::from), "max": ends(f32::max).map(f64::from)}));
            let index = keep(&mut d.index.iter().map(|v| v.to_le_bytes()), 34963, json!({"componentType": 5125, "count": d.index.len(), "type": "SCALAR"}));
            let mut at = json!({"POSITION": places});
            if !d.ways.is_empty() {
                at["NORMAL"] = json!(keep(&mut d.ways.iter().flatten().map(|v| v.to_le_bytes()), 34962, json!({"componentType": 5126, "count": d.ways.len(), "type": "VEC3"})));
            }
            let next = inks.len();
            let ink = *inks.entry(&d.ink).or_insert_with(|| {
                said.push(&d.ink);
                next
            });
            of.push(json!({"attributes": at, "indices": index, "mode": d.mode, "material": ink}));
        }
        let unknown = p.told.state == Some(State::Missing);
        nodes.push(json!({"name": format!("{}{}", p.name, if unknown { " (height unknown)" } else { "" }), "mesh": meshes.len(), "extras": told(p)}));
        meshes.push(json!({"name": p.name, "primitives": of}));
    }
    let mut head = format!(
        "{{\"asset\":{},\"scene\":0,\"scenes\":{},\"nodes\":{},\"meshes\":{},\"materials\":[{}],\"accessors\":{},\"bufferViews\":{},\"buffers\":{}}}",
        json!({"version": "2.0", "generator": "photo-to-plan"}),
        json!([{"name": name, "nodes": (0..nodes.len()).collect::<Vec<_>>(), "extras": {"plans": plans}}]),
        Value::Array(nodes), Value::Array(meshes), said.join(","), Value::Array(accessors), Value::Array(views), json!([{"byteLength": data.len()}]),
    ).into_bytes();
    head.resize(head.len().next_multiple_of(4), b' ');
    let mut out = Vec::with_capacity(28 + head.len() + data.len());
    let n = |v: usize| (v as u32).to_le_bytes();
    out.extend(b"glTF");
    out.extend([n(2), n(28 + head.len() + data.len()), n(head.len())].concat());
    out.extend(b"JSON");
    out.extend(&head);
    out.extend(n(data.len()));
    out.extend(b"BIN\0");
    out.extend(&data);
    out
}

/// The whole plan, or what of it is in a zone.
pub fn of(b: &Built, zone: Option<&[crate::plane::Point]>) -> Vec<u8> {
    let name = b.version.get(&crate::store::Key::new(&b.season, "head", "")).and_then(|r| r.body["name"].as_str().map(String::from)).unwrap_or_else(|| "plan".into());
    let plans = b.version.plans();
    match zone {
        None => file(&name, &plans, &b.shown().map(|s| &*s.part).collect::<Vec<_>>()),
        Some(z) => {
            let parts = b.scene.parts(Some(z));
            file(&name, &plans, &parts.iter().collect::<Vec<_>>())
        }
    }
}
