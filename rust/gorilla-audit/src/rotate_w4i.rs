//! G17.29 wave 4, group 8: rotate facts FILE (the meter, one JSON object, on stdin) -> the meter after reading the new
//! lines of a Claude Code transcript: _facts of fieldkit/tokens/rotate.py. Where the session works, how its last reply
//! ended, the pull requests it mentioned, its first task, its compactions. It reads FILE; it writes nothing.
//! The two address patterns of the old reader (PR_URL, PUSHED_PR) are matched by hand: std only, no regex crate.

use crate::json::{self, Json};
use std::io::Read;

pub const ROTATE_W4I_HELP: &str = "rotate facts FILE (the meter as JSON on stdin; prints the meter after reading the new lines of the transcript)";
pub const VERBS: [&str; 1] = ["facts"];

fn word(c: char) -> bool { c.is_alphanumeric() || c == '_' }
fn seg(c: char) -> bool { word(c) || c == '.' || c == '-' }

/// the end of `https://github.com/OWNER/REPO/pull/N` starting at i, as the regex PR_URL reads it
fn pr_at(t: &[char], i: usize) -> Option<usize> {
    let lead: Vec<char> = "https://github.com/".chars().collect();
    if t.get(i..i + lead.len())? != lead.as_slice() { return None; }
    let mut p = i + lead.len();
    for _ in 0..2 {
        let s = p;
        while p < t.len() && seg(t[p]) { p += 1; }
        if p == s || t.get(p) != Some(&'/') { return None; }
        p += 1;
    }
    let pull: Vec<char> = "pull/".chars().collect();
    if t.get(p..p + pull.len())? != pull.as_slice() { return None; }
    p += pull.len();
    let d = p;
    while p < t.len() && t[p].is_ascii_digit() { p += 1; }
    if p == d { None } else { Some(p) }
}

pub fn pr_urls(text: &str) -> Vec<String> {
    let t: Vec<char> = text.chars().collect();
    let (mut out, mut i) = (Vec::new(), 0);
    while i < t.len() {
        if t[i] == 'h' { if let Some(e) = pr_at(&t, i) { out.push(t[i..e].iter().collect()); i = e; continue; } }
        i += 1;
    }
    out
}

fn plain(c: char) -> bool { c != '"' && c != '\\' }

/// the URL of the first `pushed SHA ... to origin/BRANCH ... URL` the regex PUSHED_PR finds from position i
fn pushed_at(t: &[char], i: usize) -> Option<(String, usize)> {
    if i > 0 && word(t[i - 1]) { return None; }
    let lead: Vec<char> = "pushed ".chars().collect();
    if t.get(i..i + lead.len())? != lead.as_slice() { return None; }
    let mut p = i + lead.len();
    let s = p;
    while p < t.len() && (t[p].is_ascii_digit() || ('a'..='f').contains(&t[p])) { p += 1; }
    let run = p - s;
    if !(7..=40).contains(&run) || (p < t.len() && word(t[p])) { return None; }
    let to: Vec<char> = "to origin/".chars().collect();
    for k in 0..=200usize {
        let q = p + k;
        if q > t.len() { break; }
        if k > 0 && !plain(t[q - 1]) { break; }
        // \b before "to": the character before is not a word character (k == 0: the last hex digit is one)
        if q == 0 || !word(t[q - 1]) {
            if t.get(q..q + to.len()) == Some(to.as_slice()) {
                let r = q + to.len();
                for j in 0..=300usize {
                    if j > 0 && (r + j > t.len() || !plain(t[r + j - 1])) { break; }
                    if let Some(e) = pr_at(t, r + j) { return Some((t[r + j..e].iter().collect(), e)); }
                }
            }
        }
    }
    None
}

pub fn pushed_urls(text: &str) -> Vec<String> {
    let t: Vec<char> = text.chars().collect();
    let (mut out, mut i) = (Vec::new(), 0);
    while i < t.len() {
        if t[i] == 'p' {
            if let Some((u, end)) = pushed_at(&t, i) { out.push(u); i = end; continue; }
        }
        i += 1;
    }
    out
}

fn set(o: &mut Vec<(String, Json)>, k: &str, v: Json) {
    match o.iter_mut().find(|(a, _)| a == k) { Some(e) => e.1 = v, None => o.push((k.to_string(), v)) }
}
fn truthy(j: &Json) -> bool {
    match j { Json::Null | Json::Bool(false) => false, Json::Num(x) => *x != 0.0, Json::Str(s) => !s.is_empty(), Json::Arr(a) => !a.is_empty(), Json::Obj(o) => !o.is_empty(), _ => true }
}
fn get(o: &[(String, Json)], k: &str) -> Json { o.iter().find(|(a, _)| a == k).map(|(_, v)| v.clone()).unwrap_or(Json::Null) }

pub fn facts(path: &str, meter: &Json) -> Json {
    let Json::Obj(mut m) = meter.clone() else { return meter.clone() };
    let off = get(&m, "facts_off").num().unwrap_or(0.0) as usize;
    let Ok(all) = std::fs::read(path) else { return Json::Obj(m) };
    let chunk = if off <= all.len() { &all[off..] } else { &all[all.len()..] };
    let end = chunk.iter().rposition(|b| *b == b'\n').map_or(0, |i| i + 1);
    set(&mut m, "facts_off", Json::Num((off + end) as f64));
    let strs = |k: &str| -> std::collections::BTreeSet<String> { get(&m, k).arr().iter().map(|x| x.s().to_string()).collect() };
    let (mut prs, mut pushed) = (strs("prs"), strs("pushed_prs"));
    let body = &chunk[..end];
    for line in body.split(|b| *b == b'\n' || *b == b'\r').filter(|l| !l.is_empty()) {
        let Ok(s) = std::str::from_utf8(line) else { continue };
        let Ok(d) = json::parse(s) else { continue };
        if !matches!(d, Json::Obj(_)) { continue; }
        prs.extend(pr_urls(s));
        pushed.extend(pushed_urls(s));
        if truthy(d.get("isSidechain")) { continue; }
        for (k, f) in [("cwd", "cwd"), ("gitBranch", "branch"), ("entrypoint", "entrypoint")] {
            if truthy(d.get(k)) { set(&mut m, f, d.get(k).clone()); }
        }
        let msg = d.get("message");
        let ty = d.get("type").str().unwrap_or("");
        if ty == "assistant" {
            let sr = msg.get("stop_reason"); if truthy(sr) { set(&mut m, "stop_reason", sr.clone()); }
            let md = msg.get("model"); if truthy(md) { set(&mut m, "model", md.clone()); }
        } else if ty == "system" && d.get("subtype").str() == Some("compact_boundary") {
            let n = get(&m, "compactions").num().unwrap_or(0.0) + 1.0;
            set(&mut m, "compactions", Json::Num(n));
            let pre = d.get("compactMetadata").get("preTokens").num().unwrap_or(0.0).trunc();
            let at = get(&m, "compact_at").num().unwrap_or(0.0).max(pre);
            set(&mut m, "compact_at", Json::Num(at));
        } else if ty == "user" && get(&m, "task").is_null() {
            let t = crate::rotate_w4b::user_text(&d);
            if !t.is_empty() { set(&mut m, "task", Json::Str(t.chars().take(2000).collect())); }
        }
        if truthy(d.get("timestamp")) { set(&mut m, "last_ts", d.get("timestamp").clone()); }
    }
    set(&mut m, "prs", Json::Arr(prs.into_iter().map(Json::Str).collect()));
    set(&mut m, "pushed_prs", Json::Arr(pushed.into_iter().map(Json::Str).collect()));
    Json::Obj(m)
}

pub fn run(verb: &str, a: &[String]) -> Option<Result<u8, (u8, String)>> {
    if verb != "facts" { return None; }
    let mut s = String::new();
    if let Err(e) = std::io::stdin().read_to_string(&mut s) { return Some(Err((1, format!("rotate facts: {e}")))); }
    let Ok(m) = json::parse(s.trim()) else { return Some(Err((2, "rotate facts FILE: the meter on stdin is not JSON".into()))) };
    println!("{}", facts(a.first().map(|s| s.as_str()).unwrap_or(""), &m).dump());
    Some(Ok(0))
}
