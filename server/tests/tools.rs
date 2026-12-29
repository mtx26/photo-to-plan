//! What an AI does with the tools, on the invented plan: draw, look at what is told, take back, try apart.
use plan::{files, place::{Place, Told}, store::{Key, MAIN, Refused, Store}, tools::call};
use serde_json::{Value, json};
use std::{fs, path::{Path, PathBuf}};

fn place(name: &str) -> Place {
    let folder = PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join(name);
    let _ = fs::remove_dir_all(&folder);
    fs::create_dir_all(&folder).unwrap();
    let edits = files::read(&Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/plan/site.json")).unwrap();
    Store::open(&folder.join("plan.db")).unwrap().change(MAIN, "", "import", |_| Ok::<_, Refused>((edits, ()))).unwrap();
    Place::open(&folder).unwrap()
}
fn told(p: &Place, name: &str, asked: Value) -> Value {
    match call(p, name, asked).unwrap_or_else(|e| panic!("{name}: {e}")).remove(0) {
        Told::Json(v) => v,
        _ => panic!("a picture first"),
    }
}
fn refused(p: &Place, name: &str, asked: Value) -> String {
    call(p, name, asked).err().expect("this is refused")
}
fn step(v: &Value) -> i64 {
    v["undo"].as_str().unwrap().rsplit(' ').next().unwrap().parse().unwrap()
}
fn post(name: &str, x: f64) -> Value {
    json!({"name": name, "does": "closed", "look": "wood", "middle": {"plan": [x, 3.]}, "size_m": [0.4, 0.2], "tall_m": 1.5})
}

#[test]
fn drawn_changed_and_taken_back() {
    let p = place("drawn");
    let first = told(&p, "status", json!({}))["things"].as_u64().unwrap();
    let one = told(&p, "draw", json!({"who": "a", "things": [post("Stake", 3.), {"name": "Bad", "does": "closed", "look": "wod", "middle": {"plan": [1, 1]}, "size_m": [1, 1]}]}));
    assert_eq!((one["things"][0]["drawn"].as_str(), one["refused"][0]["name"].as_str()), (Some("Stake"), Some("Bad")));
    told(&p, "draw", json!({"who": "b", "things": [post("Other", 5.)]}));
    // only what is told changes
    let two = told(&p, "draw", json!({"who": "a", "things": [{"name": "stake", "colour": "#102030"}]}));
    let now = &told(&p, "status", json!({"about": ["Stake"]}))[0];
    assert_eq!((now["colour"].as_str(), now["look"].as_str(), now["height"]["reads"][0]["metres"].as_f64()), (Some("#102030"), Some("wood"), Some(1.5)));
    assert_eq!(now["shape"]["length_m"], json!(0.4));
    let steps = told(&p, "erase", json!({"who": "a", "steps": true}));
    assert_eq!((&steps["steps"][0]["changed"], &steps["steps"][2]["changed"]), (&json!(["Stake"]), &json!(["Stake"]))); // not Bad, refused
    told(&p, "erase", json!({"who": "a", "back_to": step(&two)}));
    assert_eq!(told(&p, "status", json!({"about": ["Stake"]}))[0]["colour"], Value::Null);
    told(&p, "erase", json!({"who": "a", "back_to": step(&one)}));
    assert_eq!(told(&p, "status", json!({}))["things"].as_u64(), Some(first + 1)); // that of b stays
    assert!(refused(&p, "erase", json!({"who": "a", "back_to": 1})).contains("of yours"));
    assert!(refused(&p, "draw", json!({"who": "a", "things": [], "zorg": 1})).contains("zorg"));
    assert!(refused(&p, "draw", json!({"things": [post("Stake", 3.)]})).contains("who"));
    assert!(refused(&p, "draw", json!({"who": "a", "plan": "nowhere", "things": [post("Stake", 3.)]})).contains("nowhere"));
}

#[test]
fn a_trial_stays_apart_until_it_is_brought_back() {
    let p = place("trial");
    let first = told(&p, "status", json!({}))["things"].as_u64().unwrap();
    let many = |who: &str| told(&p, "status", json!({"who": who}))["things"].as_u64().unwrap() - first;
    told(&p, "draw", json!({"who": "b", "things": [post("Shared", 3.)]}));
    told(&p, "trial", json!({"who": "a", "start": true}));
    told(&p, "draw", json!({"who": "a", "things": [post("Mine", 5.), {"name": "Shared", "colour": "#111111"}]}));
    assert_eq!((many("a"), many("b")), (2, 1));
    told(&p, "draw", json!({"who": "b", "things": [{"name": "Shared", "colour": "#222222"}]}));
    assert!(refused(&p, "trial", json!({"who": "a", "end": "a"})).contains("Mine"));
    let got = told(&p, "trial", json!({"who": "a", "back": true}));
    assert_eq!((&got["now_in_the_plan"], &got["plan_stands"], &got["yours_only_in_your_copy"]), (&json!(["Mine"]), &json!(["Shared"]), &json!(["Shared"])));
    assert_eq!(told(&p, "trial", json!({"who": "a"}))["trials"][0]["changed"], json!(["Shared"]));
    assert!(refused(&p, "trial", json!({"who": "a", "end": "a"})).contains("Shared"));
    assert_eq!(told(&p, "trial", json!({"who": "a", "update": true}))["plan_stands"], json!(["Shared"]));
    told(&p, "trial", json!({"who": "a", "end": "a"}));
    assert_eq!((many("b"), told(&p, "status", json!({"about": ["Shared"]}))[0]["colour"].as_str()), (2, Some("#222222")));
}

#[test]
fn nothing_comes_out_of_a_trial_beyond_the_zone_of_an_ai() {
    let p = place("zone");
    told(&p, "draw", json!({"who": "b", "things": [post("Shared", 3.)]}));
    let zone = json!([[0, 0], [12, 0], [0, 12]]);
    p.store.change(MAIN, "", "zones", |_| Ok::<_, Refused>((vec![(Key::new("", "zones", "a"), Some((1., zone.clone()))), (Key::new("", "zones", "b"), Some((2., Value::Null)))], ()))).unwrap();
    assert!(refused(&p, "erase", json!({"who": "a", "back_to": 1, "everyone": true})).contains("whole plan"));
    // each move stays in the zone, both of them do not
    told(&p, "trial", json!({"who": "a", "start": true}));
    told(&p, "draw", json!({"who": "a", "things": [{"name": "Shared", "middle": {"plan": [8., 3.]}, "size_m": [0.4, 0.2]}]}));
    told(&p, "draw", json!({"who": "b", "things": [{"name": "Shared", "middle": {"plan": [3., 8.]}, "size_m": [0.4, 0.2]}]}));
    let before = told(&p, "status", json!({"about": ["Shared"]}))[0]["shape"].clone();
    let got = told(&p, "trial", json!({"who": "a", "back": true}));
    assert!(got["stays_in_the_trial"].is_object(), "{got}");
    assert_eq!(told(&p, "status", json!({"about": ["Shared"]}))[0]["shape"], before);
}

#[test]
fn a_model_is_made_changed_and_kept_whole_or_not_at_all() {
    let p = place("model");
    let ball = json!({"ball": [0.4, 0.4, 0.3], "look": "stone", "smooth": "true"});
    let first = told(&p, "make_model", json!({"who": "a", "name": "old_frog", "about": "of stone", "parts": [ball, {"ball": [0.2, 0.2, 0.2], "at": [0, 0.2, 0.2]}]}));
    assert_eq!((first["parts"].as_u64(), first["usual_size_m"].as_array().map(Vec::len)), (Some(2), Some(3)));
    let kept = |n: &str| p.store.now(MAIN).unwrap().get(&Key::new("", "model", n)).map(|r| r.body.clone());
    assert_eq!((&kept("old_frog").unwrap()["en"], &kept("old_frog").unwrap()["parts"][0]["smooth"]), (&json!("Old frog"), &json!(true)));
    // another shape takes the place of the one it was; what is not told stays
    told(&p, "make_model", json!({"who": "a", "name": "old_frog", "change": [{"part": 1, "to": {"look": null, "smooth": null, "box": [0.4, 0.4, 0.2]}}], "drop": [2], "add": [{"ball": [0.05, 0.05, 0.05], "at": [0.05, 0.3, 0.35], "mirror": "x"}]}));
    assert_eq!(kept("old_frog").unwrap()["parts"], json!([{"box": [0.4, 0.4, 0.2]}, {"ball": [0.05, 0.05, 0.05], "at": [0.05, 0.3, 0.35], "mirror": "x"}]));
    assert_eq!(kept("old_frog").unwrap()["about"], "of stone");
    // the second one starts from the first of the same call, and one wrong keeps nothing
    let two = told(&p, "make_model", json!({"who": "a", "name": "toad", "parts": [ball], "more": [{"name": "newt", "like": "toad"}]}));
    assert_eq!(two["models"].as_array().unwrap().len(), 2);
    let had = p.store.now(MAIN).unwrap().n;
    for (asked, said) in [(json!({"name": "a frog", "parts": [ball]}), "letters"), (json!({"name": "eel"}), "needs its parts"), (json!({"name": "eel", "like": "throne"}), "throne"), (json!({"name": "toad", "drop": [9]}), "no part 9"),
        (json!({"name": "eel", "parts": [{"ball": [0.4, 0.4, 0.3], "sides": 24, "repeat": {"n": 9, "step": [1, 0, 0]}}]}), "600 at most"), (json!({"name": "eel", "parts": [ball], "more": [{"name": "carp", "part": []}]}), "part"),
        (json!({"name": "eel", "parts": [{"box": [1, 1, 0]}]}), "no height"), (json!({"name": "eel", "parts": [ball], "photo": "nowhere"}), "nowhere"), (json!({"name": "eel", "parts": [ball], "remove": true}), "remove")] {
        let mut asked = asked;
        asked["who"] = json!("a");
        assert!(refused(&p, "make_model", asked.clone()).contains(said), "{asked}: {}", refused(&p, "make_model", asked.clone()));
    }
    assert_eq!(p.store.now(MAIN).unwrap().n, had);
    told(&p, "erase", json!({"who": "a", "back_to": step(&two)}));
    assert!(kept("toad").is_none() && kept("newt").is_none() && kept("old_frog").is_some());
}
