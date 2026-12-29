//! photo-to-plan import SITE.json FOLDER              takes in a plan kept by the versions before
//! photo-to-plan serve FOLDER --token=FILE [--listen=127.0.0.1:8400]
//!
//! FOLDER holds one place: `plan.db` and `photos/`. The page is for anyone who reaches the address; the tools need the token.
use plan::{files, place::Place, store::{MAIN, Refused, Store}, web};
use std::{fs, path::Path, process::ExitCode, sync::Arc};

const HOW: &str = "photo-to-plan import SITE.json FOLDER\nphoto-to-plan serve FOLDER --token=FILE [--listen=127.0.0.1:8400]";

const LOOKS: usize = 3; // calls that make pictures at once

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let args: Vec<&str> = args.iter().map(|a| &**a).collect();
    let done = match args[..] {
        ["import", site, folder] => import(Path::new(site), Path::new(folder)),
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

fn import(site: &Path, folder: &Path) -> Result<(), String> {
    let say = |e: std::io::Error| e.to_string();
    if folder.join("plan.db").exists() {
        return Err(format!("{} holds a plan already: nothing was changed", folder.display()));
    }
    let edits = files::read(site)?;
    let photos = folder.join("photos");
    fs::create_dir_all(&photos).map_err(say)?;
    let mut copied = 0;
    for (k, _) in edits.iter().filter(|e| e.0.kind == "photo") {
        for end in ["", ".asis"] {
            let from = site.with_extension("photos").join(format!("{}{end}", k.id));
            if from.exists() {
                fs::copy(&from, photos.join(format!("{}{end}", k.id))).map_err(say)?;
                copied += 1;
            } else if end.is_empty() {
                return Err(format!("the image of {} is not there: nothing was imported", k.id));
            }
        }
    }
    let many = edits.len();
    let store = Store::open(&folder.join("plan.db")).map_err(|e| format!("{e:?}"))?;
    store.change(MAIN, "", "import", |_| Ok::<_, Refused>((edits, ()))).map_err(|e| format!("{e:?}"))?;
    println!("{many} lines and {copied} images taken in");
    Ok(())
}

fn serve(folder: &Path, more: &[&str]) -> Result<(), String> {
    let (mut listen, mut token) = ("127.0.0.1:8400", None);
    for a in more {
        match a.split_once('=') {
            Some(("--listen", v)) => listen = v,
            Some(("--token", v)) => token = Some(v),
            _ => return Err(format!("{a}?\n{HOW}")),
        }
    }
    let file = token.ok_or(HOW)?;
    let token = fs::read_to_string(file).map_err(|e| format!("{file}: {e}"))?.trim().to_string();
    if token.len() < 16 {
        return Err(format!("{file}: a token of 16 letters or more is needed"));
    }
    if !folder.join("plan.db").exists() {
        return Err(format!("no plan in {}: import one first", folder.display()));
    }
    let place = Arc::new(Place::open(folder)?);
    place.built("", "")?; // the first call does not wait for it
    let run = tokio::runtime::Builder::new_multi_thread().enable_all().build().map_err(|e| e.to_string())?;
    run.block_on(async {
        let on = tokio::net::TcpListener::bind(listen).await.map_err(|e| format!("{listen}: {e}"))?;
        println!("ready on {listen}");
        let stop = async {
            let mut told = tokio::signal::unix::signal(tokio::signal::unix::SignalKind::terminate()).expect("signals");
            tokio::select! { _ = told.recv() => {}, _ = tokio::signal::ctrl_c() => {} }
        };
        // every change is on the disk before it is answered: nothing to write here, and a page that follows would hold the end for ever
        tokio::select! { r = axum::serve(on, web::router(web::Served { place, token, looks: tokio::sync::Semaphore::new(LOOKS) })) => r.map_err(|e| e.to_string()), () = stop => Ok(()) }
    })
}
