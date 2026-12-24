//! gorilla-analytics machine                      what this computer is (cores, RAM, AVX2) as JSON
//! gorilla-analytics classify --in JOBS.jsonl --out DIR [--threads N]
//!     classify every failed job on every core and write DIR/clusters.json and DIR/jobs.classified.jsonl
//! Exit codes: 0 done, 1 error, 2 bad usage.

use gorilla_analytics::{clusters_json, json, machine, run, Cluster};
use std::collections::HashMap;
use std::io::{BufRead, BufReader, Write};
use std::path::PathBuf;
use std::process::ExitCode;

const USAGE: &str = "usage: gorilla-analytics machine | classify --in JOBS.jsonl --out DIR [--threads N]";

fn machine_json() -> json::Value {
    let m = machine::detect();
    json::Value::Obj(vec![
        ("cores".into(), json::Value::Num(m.cores as f64)),
        ("ram_mb".into(), json::Value::Num(m.ram_mb as f64)),
        ("avx2".into(), json::Value::Bool(m.avx2)),
        ("batch".into(), json::Value::Num(machine::batch_for(&m) as f64)),
    ])
}

fn classify(input: PathBuf, out: PathBuf, threads: Option<usize>) -> Result<String, String> {
    let m = machine::detect();
    let batch = machine::batch_for(&m);
    let f = std::fs::File::open(&input).map_err(|e| format!("{}: {}", input.display(), e))?;
    let mut reader = BufReader::new(f);
    let mut all: HashMap<String, Cluster> = HashMap::new();
    let mut jobs = Vec::new();
    let (mut bad, mut total, mut used_threads) = (0usize, 0usize, 1usize);
    loop {
        let mut lines = Vec::with_capacity(batch.min(4096));
        let mut buf = Vec::new();
        while lines.len() < batch {
            buf.clear();
            let n = reader.read_until(b'\n', &mut buf).map_err(|e| e.to_string())?;
            if n == 0 {
                break;
            }
            let line = String::from_utf8_lossy(&buf); // a log may hold bytes that are no text; the run goes on
            if !line.trim().is_empty() {
                lines.push(line.trim_end().to_string());
            }
        }
        if lines.is_empty() {
            break;
        }
        total += lines.len();
        let t = threads.unwrap_or_else(|| machine::threads_for(&m, lines.len()));
        used_threads = used_threads.max(t);
        let (cs, js, b) = run(&lines, t);
        for (k, c) in cs {
            all.entry(k).or_default().merge(c);
        }
        jobs.extend(js);
        bad += b;
    }
    jobs.sort();
    std::fs::create_dir_all(&out).map_err(|e| e.to_string())?;
    let clusters = clusters_json(&all);
    let mut text = String::from("[\n");
    for (i, c) in clusters.iter().enumerate() {
        if i > 0 {
            text.push_str(",\n");
        }
        json::write(&mut text, c);
    }
    text.push_str("\n]\n");
    std::fs::write(out.join("clusters.json"), text).map_err(|e| e.to_string())?;
    let mut f = std::io::BufWriter::new(std::fs::File::create(out.join("jobs.classified.jsonl")).map_err(|e| e.to_string())?);
    for (repo, job, key) in &jobs {
        let mut line = String::from("{\"repo\":");
        json::quote(&mut line, repo);
        line.push_str(",\"job_id\":");
        json::quote(&mut line, job);
        line.push_str(",\"key\":");
        json::quote(&mut line, key);
        line.push_str("}\n");
        f.write_all(line.as_bytes()).map_err(|e| e.to_string())?;
    }
    f.flush().map_err(|e| e.to_string())?;
    let summary = json::Value::Obj(vec![
        ("engine".into(), json::Value::Str("rust".into())),
        ("jobs".into(), json::Value::Num(total as f64)),
        ("bad_lines".into(), json::Value::Num(bad as f64)),
        ("clusters".into(), json::Value::Num(clusters.len() as f64)),
        ("threads".into(), json::Value::Num(used_threads as f64)),
        ("machine".into(), machine_json()),
    ]);
    Ok(json::to_string(&summary))
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    match args.first().map(String::as_str) {
        Some("machine") => {
            println!("{}", json::to_string(&machine_json()));
            ExitCode::SUCCESS
        }
        Some("classify") => {
            let (mut input, mut out, mut threads) = (None, None, None);
            let mut it = args[1..].iter();
            while let Some(a) = it.next() {
                match a.as_str() {
                    "--in" => input = it.next().map(PathBuf::from),
                    "--out" => out = it.next().map(PathBuf::from),
                    "--threads" => threads = it.next().and_then(|n| n.parse::<usize>().ok()),
                    _ => {
                        eprintln!("{}", USAGE);
                        return ExitCode::from(2);
                    }
                }
            }
            match (input, out) {
                (Some(i), Some(o)) => match classify(i, o, threads) {
                    Ok(s) => {
                        println!("{}", s);
                        ExitCode::SUCCESS
                    }
                    Err(e) => {
                        eprintln!("gorilla-analytics: {}", e);
                        ExitCode::from(1)
                    }
                },
                _ => {
                    eprintln!("{}", USAGE);
                    ExitCode::from(2)
                }
            }
        }
        _ => {
            eprintln!("{}", USAGE);
            ExitCode::from(2)
        }
    }
}
