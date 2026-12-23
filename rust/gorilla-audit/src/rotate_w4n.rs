//! G17.29 wave 4, group 13: two readers of fieldkit/tokens/rotate.py.
//!   rotate table [--local FILE] (the judged rows as a JSON array on stdin)   _table: one line per session, then its reasons
//!   rotate activity-mtime PATH [--source S]                                   _activity_mtime: the newest write time of a session file
//! They read; they write nothing.

use crate::json::{self, Json};
use crate::rotate_w4::round_even;
use crate::rotate_w4h::{cfg_for_source, config};
use crate::rotate_w4j::ctx_lines;
use std::io::Read;
use std::path::Path;

pub const ROTATE_W4N_HELP: &str = "rotate table [--local FILE] (judged rows as a JSON array on stdin) | rotate activity-mtime PATH [--source S]";
pub const VERBS: [&str; 2] = ["table", "activity-mtime"];

const HALF: f64 = 0.5;
const STOP: f64 = 0.9;
const HALF_TEXT: &str = "you are at half the budget";

fn truthy(j: &Json) -> bool {
    match j { Json::Null | Json::Bool(false) => false, Json::Num(x) => *x != 0.0, Json::Str(s) => !s.is_empty(), Json::Arr(a) => !a.is_empty(), Json::Obj(o) => !o.is_empty(), _ => true }
}
fn n(j: &Json) -> f64 { j.num().unwrap_or(0.0) }
fn s(j: &Json) -> String { j.str().unwrap_or("").to_string() }
fn take(t: &str, k: usize) -> String { t.chars().take(k).collect() }

/// budget.fraction
fn fraction(r: &Json, local: Option<&str>) -> f64 {
    let cfg = cfg_for_source(r.get("source").str().unwrap_or(""), &config(local));
    let usd_rot = cfg.get("usd_rotate").num().unwrap_or(75.0);
    let spent = if truthy(r.get("usd_at_most")) { n(r.get("usd_at_most")) } else { n(r.get("usd")) };
    let dollars = spent / usd_rot;
    if truthy(r.get("compactable")) { return dollars; }
    let (_, rot) = ctx_lines(r.get("window").num().unwrap_or(0.0) as i64, &cfg);
    (n(r.get("context_last")) / rot).max(dollars)
}

pub fn table(rows: &[Json], local: Option<&str>) -> String {
    let mut out = String::new();
    for r in rows {
        let fr = fraction(r, local);
        let title = if truthy(r.get("title")) { s(r.get("title")) } else { String::new() };
        out.push_str(&format!("{:7} {:6} {:8} ${:8.2} {:5}k/call {:5} calls {:3}% budget  {}\n",
            s(r.get("level")), take(&s(r.get("source")), 6), take(&s(r.get("session")), 8), n(r.get("usd")),
            round_even(n(r.get("context_last")) / 1000.0), n(r.get("calls")) as i64, round_even(fr * 100.0), take(&title, 48)));
        for w in r.get("why").arr() { out.push_str(&format!("          {}\n", s(w))); }
        let lv = if r.get("level").str() == Some("COMPACT") { None } else if fr >= STOP { Some("STOP") } else if fr >= HALF { Some("HALF") } else { None };
        match lv {
            Some("HALF") => out.push_str(&format!("          BUDGET: {HALF_TEXT}\n")),
            Some(_) => out.push_str("          BUDGET: 90% or more: the next prompt writes the handover and names the successor\n"),
            None => {}
        }
    }
    out
}

fn mtime(p: &Path) -> Option<f64> {
    let t = std::fs::metadata(p).ok()?.modified().ok()?;
    Some(t.duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs_f64()).unwrap_or(0.0))
}

pub fn activity_mtime(path: &str, source: &str) -> Option<f64> {
    let mut best = mtime(Path::new(path))?;
    if source == "antigravity" {
        for ext in ["-wal", "-shm"] {
            if let Some(m) = mtime(Path::new(&format!("{path}{ext}"))) { if m > best { best = m; } }
        }
        if let Some(tx) = crate::rotate_w4l::antigravity_transcript(path) {
            if let Some(m) = mtime(&tx) { if m > best { best = m; } }
        }
    }
    Some(best)
}

pub fn run(verb: &str, a: &[String]) -> Option<Result<u8, (u8, String)>> {
    if !VERBS.contains(&verb) { return None; }
    let flag = |k: &str| a.iter().position(|x| x == k).and_then(|i| a.get(i + 1)).cloned();
    if verb == "table" {
        let mut t = String::new();
        if let Err(e) = std::io::stdin().read_to_string(&mut t) { return Some(Err((1, format!("rotate table: {e}")))); }
        let Ok(Json::Arr(rows)) = json::parse(t.trim()) else { return Some(Err((2, "rotate table: the rows on stdin are not a JSON array".into()))) };
        print!("{}", table(&rows, flag("--local").as_deref()));
        return Some(Ok(0));
    }
    let Some(path) = a.iter().enumerate().find(|(i, x)| !x.starts_with("--") && !(*i > 0 && a[*i - 1].starts_with("--"))).map(|(_, x)| x.clone()) else { return Some(Err((2, format!("rotate activity-mtime PATH [--source S]")))) };
    Some(Ok(match activity_mtime(&path, &flag("--source").unwrap_or_default()) {
        Some(m) => { println!("{m}"); 0 }
        None => { println!("none"); 3 }
    }))
}
