//! G17.29 wave 4, group 11: the readers of fieldkit/tokens/rotate_window.py.
//!   rotate agy-session HOME LAUNCH_ID SINCE      agy_session: the `agy` conversation whose first input carries LAUNCH_ID
//!   rotate first-record ROOT NEW [--wait S]      first_record + wait_for: the first non-empty ROOT/*/NEW.jsonl, polled every 0.5 s
//! They read; they write nothing. `--wait S` is wait_for: ask at least once, then every 0.5 s until S seconds are up.

use std::io::Read;
use std::path::{Path, PathBuf};

pub const ROTATE_W4L_HELP: &str = "rotate agy-session HOME LAUNCH_ID SINCE | rotate first-record ROOT NEW [--wait SECONDS]";
pub const VERBS: [&str; 2] = ["agy-session", "first-record"];

fn subdirs(p: &Path) -> Vec<PathBuf> {
    let mut v: Vec<PathBuf> = std::fs::read_dir(p).map(|d| d.filter_map(|e| e.ok()).map(|e| e.path()).filter(|p| p.is_dir()).collect()).unwrap_or_default();
    v.sort();
    v
}

fn mtime(f: &Path) -> Option<f64> {
    let t = std::fs::metadata(f).ok()?.modified().ok()?;
    Some(t.duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs_f64()).unwrap_or(0.0))
}

fn has(hay: &[u8], needle: &[u8]) -> bool { !needle.is_empty() && hay.windows(needle.len()).any(|w| w == needle) }

pub fn agy_session(home: &str, launch_id: &str, since: f64) -> Option<String> {
    let brain = Path::new(home).join(".gemini").join("antigravity-cli").join("brain");
    for conv in subdirs(&brain) {
        let logs = conv.join(".system_generated").join("logs");
        if !logs.is_dir() { continue; }
        for name in ["transcript_full.jsonl", "transcript.jsonl"] {
            let f = logs.join(name);
            let Some(m) = mtime(&f) else { continue };
            if m < since - 2.0 { continue; }
            let Ok(fh) = std::fs::File::open(&f) else { continue };
            let mut buf = Vec::new();
            if fh.take(2_000_000).read_to_end(&mut buf).is_err() { continue; }
            if has(&buf, launch_id.as_bytes()) {
                return conv.file_name().map(|n| n.to_string_lossy().into_owned());
            }
        }
    }
    None
}

pub fn first_record(root: &str, new: &str) -> Option<PathBuf> {
    subdirs(Path::new(root)).into_iter().map(|d| d.join(format!("{new}.jsonl")))
        .find(|f| std::fs::metadata(f).map(|m| m.is_file() && m.len() > 0).unwrap_or(false))
}

/// wait_for: asks at least once; None when the time is up.
pub fn wait_for<T>(find: impl Fn() -> Option<T>, timeout: f64) -> Option<T> {
    let start = std::time::Instant::now();
    loop {
        if let Some(g) = find() { return Some(g); }
        if start.elapsed().as_secs_f64() >= timeout { return None; }
        std::thread::sleep(std::time::Duration::from_millis(500));
    }
}

pub fn run(verb: &str, a: &[String]) -> Option<Result<u8, (u8, String)>> {
    if !VERBS.contains(&verb) { return None; }
    let wait = a.iter().position(|x| x == "--wait").and_then(|i| a.get(i + 1)).and_then(|v| v.parse::<f64>().ok());
    let pos: Vec<&String> = a.iter().enumerate().filter(|(i, x)| !x.starts_with("--") && !(*i > 0 && a[*i - 1] == "--wait")).map(|(_, x)| x).collect();
    let need = if verb == "agy-session" { 3 } else { 2 };
    if pos.len() < need { return Some(Err((2, format!("rotate {verb}: {ROTATE_W4L_HELP}")))); }
    let out: Option<String> = if verb == "agy-session" {
        let Ok(since) = pos[2].parse::<f64>() else { return Some(Err((2, "rotate agy-session: SINCE is a number".into()))) };
        match wait { Some(t) => wait_for(|| agy_session(pos[0], pos[1], since), t), None => agy_session(pos[0], pos[1], since) }
    } else {
        let f = || first_record(pos[0], pos[1]).map(|p| p.to_string_lossy().into_owned());
        match wait { Some(t) => wait_for(f, t), None => f() }
    };
    Some(Ok(match out { Some(s) => { println!("{s}"); 0 } None => { println!("none"); 3 } }))
}

/// _transcript_for of the Antigravity adapter: the transcript of the conversation at PATH (a transcript itself, or the
/// conversation file whose `brain/<id>/.system_generated/logs/transcript.jsonl` sits beside it or in a product folder).
pub fn antigravity_transcript(path: &str) -> Option<PathBuf> {
    let p = Path::new(path);
    if p.file_name().map_or(false, |n| n == "transcript.jsonl") && p.is_file() { return Some(p.to_path_buf()); }
    let conv = p.file_stem()?.to_string_lossy().into_owned();
    if conv.is_empty() { return None; }
    let tail = |b: PathBuf| b.join("brain").join(&conv).join(".system_generated").join("logs").join("transcript.jsonl");
    let mut cands = vec![tail(p.parent()?.parent()?.to_path_buf())];
    let home = std::env::var("USERPROFILE").or_else(|_| std::env::var("HOME")).ok().map(PathBuf::from);
    if let Some(h) = home {
        if p.parent().map_or(false, |d| d == h.join(".gemini").join("antigravity").join("conversations")) {
            for prod in ["antigravity", "antigravity-cli", "antigravity-ide"] {
                cands.push(h.join(".gemini").join(prod).join("brain").join(&conv).join(".system_generated").join("logs").join("transcript.jsonl"));
            }
        }
    }
    cands.into_iter().find(|c| c.is_file())
}
