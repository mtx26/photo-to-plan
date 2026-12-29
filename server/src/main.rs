//! photo-to-plan import SITE.json FOLDER              takes in a plan kept by the versions before, with its trials
//! photo-to-plan export FOLDER SITE.json              writes it back as they keep it; a trial with --trial=NAME
//! photo-to-plan serve FOLDER --token=FILE...         see `HOW`
//!
//! FOLDER holds one place: `plan.db` and `photos/`; `work/` is made anew at each start.
use plan::{bridge::{Bridge, Started}, files, images::Photos, place::{Place, said}, store::{Edit, Key, MAIN, QUIET, Refused, Store}, tools, web};
use serde_json::{Value, json};
use std::{fs, path::Path, process::ExitCode, sync::Arc, time::Duration};
use tokio::sync::Semaphore;

const HOW: &str = "photo-to-plan import SITE.json FOLDER
photo-to-plan export FOLDER SITE.json [--trial=NAME]
photo-to-plan serve FOLDER --token=FILE [options]
  --token=FILE            what the AIs show to call the tools at /mcp; one for each caller
  --listen=127.0.0.1:8400 the tools, and the page, where everyone looks and nobody changes anything
  --edit=ADDRESS          the page where the plan is set right by hand; without a token: for this machine only
  --files=FOLDER          the only folder where the AIs find files to add; none without it
  --frigate=URL           takes the cameras and their images from Frigate
  --cameras               the AIs, and those who only look, see the images of Frigate too, not only the photos taken from it
  --workers=N             processes that share a long calculation (one a core, four at most)
  --within=50             seconds an AI waits for one, before it is told to ask again
  --python=python3        runs the tools seldom called and the page; none: only status, beside, draw, erase, trial and /light";

const LOOKS: usize = 3; // calls that make pictures at once
const LONG: usize = 4; // long calculations at once

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let args: Vec<&str> = args.iter().map(|a| &**a).collect();
    let done = match args[..] {
        ["import", site, folder] => import(Path::new(site), Path::new(folder)),
        ["export", folder, site] => export(Path::new(folder), Path::new(site), MAIN),
        ["export", folder, site, trial] if trial.starts_with("--trial=") => export(Path::new(folder), Path::new(site), &trial[8..]),
        ["serve", folder, ref more @ ..] => serve(Path::new(folder), more),
        _ => Err(HOW.into()),
    };
    match done {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("{e}");
            ExitCode::FAILURE
        }
    }
}

/// The lines of a plan and of its images, these taken in.
fn lines(site: &Path, photos: &Photos) -> Result<(Vec<Edit>, usize), String> {
    let mut edits = files::read(site)?;
    let images = files::images(site);
    // a plan comes from anywhere: none of its names may lead to another folder
    if let Some((k, _)) = edits.iter().find(|e| e.0.kind == "photo" && photos.path(&e.0.id).is_none()) {
        return Err(format!("{:?} is not the identifier of a photo: nothing was imported", k.id));
    }
    if let Some((k, _)) = edits.iter().find(|e| e.0.kind == "photo" && !images.iter().any(|i| i.0 == e.0.id)) {
        return Err(format!("the image of {} is not there: nothing was imported", k.id));
    }
    let many = images.len();
    for (i, (id, from)) in images.into_iter().enumerate() {
        edits.push((Key::new("", "image", &id), Some((i as f64, json!({"file": photos.keep(&from)?})))));
    }
    Ok((edits, many))
}

fn import(site: &Path, folder: &Path) -> Result<(), String> {
    let say = |e: std::io::Error| e.to_string();
    if folder.join("plan.db").exists() {
        return Err(format!("{} holds a plan already: nothing was changed", folder.display()));
    }
    if !site.exists() {
        return Err(format!("{} is not there", site.display()));
    }
    let photos = Photos::new(folder.join("photos"));
    fs::create_dir_all(folder.join("photos")).map_err(say)?;
    let (edits, images) = lines(site, &photos)?;
    let mut tries = vec![];
    for d in fs::read_dir(site.with_extension("photos").join("trials")).into_iter().flatten().flatten() {
        let Ok(told) = fs::read(d.path().join("trial.json")) else { continue }; // stopped while it was made
        let told: Value = serde_json::from_slice(&told).map_err(|e| format!("{}: {e}", d.path().display()))?;
        tries.push((d.file_name().to_string_lossy().parse::<i64>().unwrap_or(0), told, lines(&d.path().join("base/site.json"), &photos)?.0, lines(&d.path().join("site.json"), &photos)?.0));
    }
    tries.sort_by_key(|t| t.0);
    let many = edits.len();
    // under another name until all is there: stopped halfway, it is done again from the start
    let (new, to) = (folder.join("plan.db.new"), folder.join("plan.db"));
    for f in ["plan.db.new", "plan.db.new-wal", "plan.db.new-shm"] {
        let _ = fs::remove_file(folder.join(f));
    }
    let store = Store::open(&new).map_err(|e| said(&e))?;
    store.change(MAIN, "", "", |_| Ok::<_, Refused>((edits, ()))).map_err(|e| said(&e))?;
    for (n, told, was, own) in &tries {
        let who = told["who"].as_str().ok_or_else(|| format!("trial {n}: whose is it?"))?;
        store.take_trial(who, *n, told["began"].as_f64().unwrap_or(0.) as i64, told["report"].as_str()).map_err(|e| said(&e))?;
        // what is of the place, and the other plans, were not in the base: those of the plan stand
        let leave = |k: &Key| QUIET.contains(&&*k.kind) && k.kind != "alike";
        store.change(who, who, "import", |v| Ok::<_, Refused>((files::brought(v, was, own.clone(), leave), ()))).map_err(|e| said(&e))?;
    }
    store.close().map_err(|e| said(&e))?;
    fs::rename(new, to).map_err(say)?;
    println!("{many} lines, {images} images and {} trials taken in", tries.len());
    Ok(())
}

fn export(folder: &Path, site: &Path, branch: &str) -> Result<(), String> {
    let say = |e: std::io::Error| e.to_string();
    let beside = site.with_extension("photos");
    if site.exists() || beside.exists() {
        return Err(format!("{} is there already: nothing was written", site.display()));
    }
    let store = Store::open(&folder.join("plan.db")).map_err(|e| said(&e))?;
    let v = store.now(branch).ok_or_else(|| format!("no trial of {branch}: there are {}", store.trials().join(", ")))?;
    fs::create_dir_all(&beside).map_err(say)?;
    for (name, _) in files::names(&v) {
        let to = name.strip_prefix("site.photos/").map_or_else(|| site.to_path_buf(), |n| beside.join(n));
        fs::create_dir_all(to.parent().ok_or("no folder")?).map_err(say)?;
        fs::write(to, files::content(&v, &name).to_string()).map_err(say)?;
    }
    let photos = Photos::new(folder.join("photos"));
    for r in v.all("", "image") {
        let from = photos.path(r.body["file"].as_str().unwrap_or("")).ok_or("an image has no file")?;
        fs::copy(from, beside.join(&r.id)).map_err(say)?;
    }
    println!("{} files and {} images written", files::names(&v).len(), v.all("", "image").len());
    Ok(())
}

fn serve(folder: &Path, more: &[&str]) -> Result<(), String> {
    let (mut listen, mut edits, mut tokens, mut python, mut within) = ("127.0.0.1:8400", None, vec![], "python3", 50.);
    let mut how = Started { python: String::new(), files: None, frigate: None, workers: std::thread::available_parallelism().map_or(1, |n| n.get().min(4)), cameras: false };
    for a in more {
        match a.split_once('=') {
            Some(("--listen", v)) => listen = v,
            Some(("--edit", v)) => edits = Some(v),
            Some(("--token", v)) => {
                let token = fs::read_to_string(v).map_err(|e| format!("{v}: {e}"))?.trim().to_string();
                if token.len() < 16 {
                    return Err(format!("{v}: a token of 16 letters or more is needed"));
                }
                tokens.push(token);
            }
            Some(("--files", v)) => how.files = Some(v.into()),
            Some(("--frigate", v)) => how.frigate = Some(v.into()),
            Some(("--workers", v)) => how.workers = v.parse().map_err(|_| format!("{a}?"))?,
            Some(("--within", v)) => within = v.parse().ok().filter(|v: &f64| *v > 0. && *v < 1e6).ok_or_else(|| format!("{a}?"))?,
            Some(("--python", v)) => python = v,
            None if *a == "--cameras" => how.cameras = true,
            _ => return Err(format!("{a}?\n{HOW}")),
        }
    }
    if tokens.is_empty() {
        return Err(HOW.into());
    }
    let new = !folder.join("plan.db").exists();
    fs::create_dir_all(folder.join("photos")).map_err(|e| format!("{}: {e}", folder.display()))?;
    let place = Arc::new(Place::open(folder)?);
    if new {
        let head = json!({"version": 1, "extent": {"width_m": 40, "height_m": 30}, "settings": {}}); // as the Python code begins one
        place.store.change(MAIN, "", "", |_| Ok::<_, Refused>((vec![(Key::new("", "head", ""), Some((1., head)))], ()))).map_err(|e| said(&e))?;
    }
    if python != "none" {
        how.python = python.into();
        place.with(Bridge::new(folder.join("work"), how, place.store.clone(), place.photos.clone())?);
    }
    place.built("", "")?; // the first call does not wait for it
    let (first, tools) = tools::all(&place)?;
    let served = Arc::new(web::Served { place, tokens, first, tools, looks: Arc::new(Semaphore::new(LOOKS)), long: Arc::new(Semaphore::new(LONG)), searches: Arc::new(Semaphore::new(1)), within: Duration::from_secs_f64(within), jobs: Default::default(), page: Arc::new(Semaphore::new(1)), solids: Default::default(), wholes: Default::default(), making: Default::default() });
    if let Some(bridge) = served.place.bridge().cloned() {
        let on = served.clone(); // nor the first page
        std::thread::spawn(move || {
            let mut told = vec![web::made_whole(&on, "", true).map(|_| ())];
            told.extend(["/api/live", "/api/check"].map(|path| bridge.page(false, "GET", path, None, &[], &[]).map(|_| ())));
            told.into_iter().filter_map(Result::err).for_each(|e| eprintln!("the page is not ready: {e}"));
        });
    }
    let run = tokio::runtime::Builder::new_multi_thread().enable_all().build().map_err(|e| e.to_string())?;
    let done = run.block_on(async {
        let bind = async |at: &str| tokio::net::TcpListener::bind(at).await.map_err(|e| format!("{at}: {e}"));
        let on = bind(listen).await?;
        if let Some(at) = edits {
            let (own, served) = (bind(at).await?, served.clone());
            tokio::spawn(async move { axum::serve(own, web::router(served, true)).await });
        }
        println!("ready on {listen}");
        let stop = async {
            let mut told = tokio::signal::unix::signal(tokio::signal::unix::SignalKind::terminate()).expect("signals");
            tokio::select! { _ = told.recv() => {}, _ = tokio::signal::ctrl_c() => {} }
        };
        // every change is on the disk before it is answered: nothing to write here, and a page that follows would hold the end for ever
        tokio::select! { r = axum::serve(on, web::router(served, false)) => r.map_err(|e| e.to_string()), () = stop => Ok(()) }
    });
    run.shutdown_background(); // a long calculation is given up
    done
}
