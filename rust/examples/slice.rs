//! slice IN EXPECTED THREADS: what tranche.py took from a real plan, worked out here, compared to the bit with what Python answered.
use quick::paint::{Place, edges, triangles};
use std::time::Instant;

fn main() {
    let args: Vec<_> = std::env::args().collect();
    let (data, wanted, threads) = (std::fs::read(&args[1]).unwrap(), std::fs::read(&args[2]).unwrap(), args[3].parse::<usize>().unwrap());
    let mut at = 0;
    let int = |at: &mut usize| {
        *at += 4;
        i32::from_le_bytes(data[*at - 4..*at].try_into().unwrap())
    };
    let mut calls = Vec::new();
    while at < data.len() {
        let (what, n) = (int(&mut at), int(&mut at));
        let faces: Vec<(bool, Vec<Place>)> = (0..n)
            .map(|_| {
                let (curve, n) = (int(&mut at) != 0, int(&mut at) as usize);
                let ring = data[at..at + 24 * n].chunks(24).map(|p| std::array::from_fn(|k| f64::from_le_bytes(p[8 * k..8 * k + 8].try_into().unwrap()))).collect();
                at += 24 * n;
                (curve, ring)
            })
            .collect();
        calls.push((what, faces));
    }
    let one = |(what, faces): &(i32, Vec<(bool, Vec<Place>)>)| -> Vec<u8> {
        match what {
            0 => triangles(&faces[0].1).iter().flatten().flat_map(|&i| (i as i32).to_le_bytes()).collect(),
            1 => edges(&faces.iter().map(|(c, f)| (*c, &f[..])).collect::<Vec<_>>()).iter().flatten().flatten().flat_map(|v| v.to_le_bytes()).collect(),
            _ => Vec::new(), // no soft part in this plan
        }
    };
    for n in [1, threads] {
        let start = Instant::now();
        let out: Vec<Vec<u8>> = std::thread::scope(|s| {
            let work: Vec<_> = calls.chunks(calls.len().div_ceil(n)).map(|c| s.spawn(move || c.iter().map(one).collect::<Vec<_>>().concat())).collect();
            work.into_iter().map(|w| w.join().unwrap()).collect()
        });
        let spent = start.elapsed();
        println!("{n} thread(s): {:.0} ms, {}", spent.as_secs_f64() * 1000., if out.concat() == wanted { "all the same to the bit" } else { "DIFFERENT" });
    }
}
