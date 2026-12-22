//! G17.29 wave 4, group 1: the small pure readers of fieldkit/tokens/rotate.py, each answering the same as the old function.
//!   rotate stem PATH | ago-h TS NOW | under CWD FOLDER | cell TEXT | user-text (one JSON line on stdin) | is-archived ID GONE...
//! They read; they write nothing.

use crate::json::{self, Json};
use std::io::Read;
use std::path::{Component, Path, PathBuf};

pub const ROTATE_W4B_HELP: &str = "rotate stem PATH | rotate ago-h TS NOW | rotate under CWD FOLDER | rotate cell TEXT | rotate user-text (JSON on stdin) | rotate is-archived ID GONE...";

pub const VERBS: [&str; 6] = ["stem", "ago-h", "under", "cell", "user-text", "is-archived"];

fn parts(p: &str) -> Vec<&str> { p.split(|c| c == '/' || c == '\\').filter(|s| !s.is_empty() && *s != ".").collect() }

/// The session id: an Antigravity brain transcript's conversation id, else the file stem (_stem).
pub fn stem(path: &str) -> String {
    let v = parts(path);
    let n = v.len();
    if n >= 4 && v[n - 1] == "transcript.jsonl" && v[n - 2] == "logs" && v[n - 3] == ".system_generated" && !v[n - 4].is_empty() {
        return v[n - 4].to_string();
    }
    let name = v.last().copied().unwrap_or("");
    match name.rfind('.') { Some(i) if i > 0 && i + 1 < name.len() => name[..i].to_string(), _ => name.to_string() }
}

fn num(s: &str, from: usize, len: usize) -> Option<i64> { s.get(from..from + len)?.parse().ok() }

fn days_from_civil(y: i64, m: i64, d: i64) -> i64 {
    let y = if m <= 2 { y - 1 } else { y };
    let era = y.div_euclid(400);
    let yoe = y - era * 400;
    let doy = (153 * (if m > 2 { m - 3 } else { m + 9 }) + 2) / 5 + d - 1;
    era * 146097 + yoe * 365 + yoe / 4 - yoe / 100 + doy - 719468
}

/// An ISO time ("2026-12-22T03:00:00.5Z", "+02:00") or a number of seconds -> epoch seconds. A time with no zone counts as UTC.
fn epoch(ts: &str) -> Option<f64> {
    if let Ok(x) = ts.trim().parse::<f64>() { return Some(x); }
    let t = ts.trim();
    let (y, mo, d) = (num(t, 0, 4)?, num(t, 5, 2)?, num(t, 8, 2)?);
    let mut secs = days_from_civil(y, mo, d) * 86400;
    let mut rest = t.get(10..).unwrap_or("");
    if rest.is_empty() { return Some(secs as f64); }
    rest = &rest[1..];
    secs += num(rest, 0, 2)? * 3600 + num(rest, 3, 2)? * 60;
    let mut frac = 0.0;
    let mut tail = rest.get(5..).unwrap_or("");
    if let Some(r) = tail.strip_prefix(':') {
        secs += num(r, 0, 2)?;
        tail = r.get(2..).unwrap_or("");
        if let Some(f) = tail.strip_prefix('.') {
            let digits: String = f.chars().take_while(|c| c.is_ascii_digit()).collect();
            frac = format!("0.{digits}").parse().unwrap_or(0.0);
            tail = &f[digits.len()..];
        }
    }
    let off = if tail == "Z" || tail.is_empty() { 0 } else {
        let sign = if tail.starts_with('-') { -1 } else { 1 };
        sign * (num(tail, 1, 2)? * 3600 + num(tail, 4, 2).unwrap_or(0) * 60)
    };
    Some((secs - off) as f64 + frac)
}

pub fn ago_h(ts: &str, now: f64) -> Option<f64> {
    if ts.trim().is_empty() { return None; }
    Some((now - epoch(ts)?) / 3600.0)
}

fn norm(p: &str) -> PathBuf {
    // Python's Path.resolve(): the part that exists is resolved by the system, the rest is kept as written. Both halves of a
    // comparison must go through the same steps, or on Windows one side wears the `\\?\` prefix and the other does not.
    let path = Path::new(p);
    let abs = if path.is_absolute() { path.to_path_buf() } else { std::env::current_dir().unwrap_or_default().join(path) };
    let mut lex = PathBuf::new();
    for c in abs.components() {
        match c { Component::ParentDir => { lex.pop(); } Component::CurDir => {} o => lex.push(o.as_os_str()) }
    }
    let mut rest: Vec<std::ffi::OsString> = vec![];
    let mut head = lex.clone();
    loop {
        if let Ok(c) = head.canonicalize() {
            let mut out = c;
            for r in rest.iter().rev() { out.push(r); }
            return out;
        }
        match (head.file_name().map(|n| n.to_os_string()), head.parent().map(|x| x.to_path_buf())) {
            (Some(n), Some(par)) => { rest.push(n); head = par; }
            _ => return lex,
        }
    }
}

pub fn under(cwd: &str, folder: &str) -> bool {
    if cwd.is_empty() || folder.is_empty() { return false; }
    norm(cwd).starts_with(norm(folder))
}

pub fn cell(s: &str) -> String {
    // Python: " ".join(str(s or "-").split()): only an EMPTY text becomes "-"; a text of spaces only becomes "".
    let j = if s.is_empty() { "-".to_string() } else { s.split_whitespace().collect::<Vec<_>>().join(" ") };
    j.replace('|', "/")
}

/// The text of a user record with the system reminders cut out (_user_text).
pub fn user_text(d: &Json) -> String {
    let c = d.at("message.content");
    let s = match c {
        Json::Str(s) => s.clone(),
        Json::Arr(a) => a.iter().filter(|x| matches!(x, Json::Obj(_)) && x.get("type").str() == Some("text")).map(|x| x.get("text").s().to_string()).collect::<Vec<_>>().join("\n"),
        _ => return String::new(),
    };
    let (open, close) = ("<system-reminder>", "</system-reminder>");
    let mut out = String::new();
    let mut rest = s.as_str();
    while let Some(i) = rest.find(open) {
        match rest[i + open.len()..].find(close) {
            Some(j) => { out.push_str(&rest[..i]); rest = &rest[i + open.len() + j + close.len()..]; }
            None => break,
        }
    }
    out.push_str(rest);
    out.trim().to_string()
}

pub fn is_archived(id: &str, gone: &[String]) -> bool {
    if gone.is_empty() { return false; }
    let sid = id.trim();
    if sid.is_empty() { return false; }
    if gone.iter().any(|g| g == sid) { return true; }
    let low = sid.to_lowercase();
    gone.iter().any(|g| {
        let gl = g.trim().to_lowercase();
        !gl.is_empty() && (low == gl || (low.chars().count().min(gl.chars().count()) >= 8 && (low.starts_with(&gl) || gl.starts_with(&low))))
    })
}

/// Some(exit code) when `verb` is one of ours.
pub fn run(verb: &str, a: &[String]) -> Option<Result<u8, (u8, String)>> {
    if !VERBS.contains(&verb) { return None; }
    let arg = |i: usize| a.get(i).cloned().unwrap_or_default();
    Some(match verb {
        "stem" => { println!("{}", stem(&arg(0))); Ok(0) }
        "ago-h" => match arg(1).parse::<f64>() {
            Ok(now) => { match ago_h(&arg(0), now) { Some(h) => println!("{h:.9}"), None => println!("none") } Ok(0) }
            Err(_) => Err((2, "rotate ago-h TS NOW: NOW is epoch seconds".into())),
        },
        "under" => Ok(if under(&arg(0), &arg(1)) { println!("yes"); 0 } else { println!("no"); 3 }),
        "cell" => { println!("{}", cell(&a.join(" "))); Ok(0) }
        "user-text" => {
            let mut s = String::new();
            let _ = std::io::stdin().read_to_string(&mut s);
            match json::parse(s.trim()) { Ok(j) => { println!("{}", user_text(&j)); Ok(0) } Err(e) => Err((2, format!("rotate user-text: {e}"))) }
        }
        _ => Ok(if is_archived(&arg(0), &a[1.min(a.len())..]) { println!("yes"); 0 } else { println!("no"); 3 }),
    })
}
