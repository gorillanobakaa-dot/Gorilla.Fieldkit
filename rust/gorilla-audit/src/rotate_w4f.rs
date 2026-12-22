//! G17.29 wave 4, group 5: the readers of fieldkit/tokens/rotate_stop.py (the stop hook's state) and rotate._pr_cache_file:
//!   rotate zero-session STEM [--host H] [--root R]       rotate permanent-zero STEM [--host H] [--root R]
//!   rotate said-dir ROOT | pr-cache-file ROOT | read-mark FILE | successor STEM [--root R] | handover-call TOOL (tool input JSON on stdin)
//! They read; they write nothing (the writers, write_mark, repair_mark and _optout_log, stay in Python).

use crate::json::{self, Json};
use crate::rotate_w4e::state_root;
use std::io::Read;

pub const ROTATE_W4F_HELP: &str = "rotate zero-session STEM [--host H] [--root R] | rotate permanent-zero STEM [--host H] [--root R] | rotate said-dir ROOT | rotate pr-cache-file ROOT | rotate read-mark FILE | rotate successor STEM [--root R] | rotate handover-call TOOL (tool input JSON on stdin)";
pub const VERBS: [&str; 7] = ["zero-session", "permanent-zero", "said-dir", "pr-cache-file", "read-mark", "successor", "handover-call"];

fn env(k: &str) -> Option<String> { std::env::var(k).ok().filter(|v| !v.is_empty()) }

fn rotate_dir(root: &str) -> String {
    env("FIELDKIT_ROTATE_DIR").unwrap_or_else(|| format!("{}/state/rotate", state_root(root).trim_end_matches(|c| c == '/' || c == '\\')))
}
pub fn said_dir(root: &str) -> String { format!("{}/said", rotate_dir(root).trim_end_matches(|c| c == '/' || c == '\\')) }

fn host_name() -> String {
    env("COMPUTERNAME").or_else(|| env("HOSTNAME")).or_else(|| {
        let o = crate::proc::command("hostname").output().ok()?;
        Some(String::from_utf8_lossy(&o.stdout).trim().to_string())
    }).unwrap_or_default()
}

/// the value after `key:` on a seat line, as the regex `[ \t]*['"]?([^'"\s]+)` reads it
fn seat_value(rest: &str) -> Option<String> {
    let r = rest.trim_start_matches(|c| c == ' ' || c == '\t');
    let r = r.strip_prefix(|c| c == '\'' || c == '"').unwrap_or(r);
    let v: String = r.chars().take_while(|c| !c.is_whitespace() && *c != '\'' && *c != '"').collect();
    if v.is_empty() { None } else { Some(v) }
}

pub fn zero_session(stem: &str, host: &str, root: &str) -> bool {
    let d = env("FIELDKIT_COORDINATION_DIR").unwrap_or_else(|| format!("{}/state/coordination", state_root(root).trim_end_matches(|c| c == '/' || c == '\\')));
    let Ok(text) = std::fs::read(format!("{d}/NET.yaml")) else { return false };
    let text = String::from_utf8_lossy(&text).replace("\r\n", "\n").replace('\r', "\n");
    let lines: Vec<&str> = text.split('\n').collect();
    let mut block: Vec<&str> = Vec::new();
    for (at, l) in lines.iter().enumerate() {
        if !l.strip_prefix("zero:").map_or(false, |r| r.chars().all(|c| c == ' ' || c == '\t')) || at + 1 >= lines.len() { continue; }
        let b: Vec<&str> = lines[at + 1..].iter().take_while(|l| l.starts_with(' ') || l.starts_with('\t')).copied().collect();
        if !b.is_empty() { block = b; break; }
    }
    if stem.is_empty() || block.is_empty() { return false; }
    let (mut session, mut station): (Option<String>, Option<String>) = (None, None);
    for l in &block {
        let t = l.trim_start_matches(|c| c == ' ' || c == '\t');
        if let Some(r) = t.strip_prefix("session:") { if let Some(v) = seat_value(r) { session = Some(v); } }
        else if let Some(r) = t.strip_prefix("station:") { if let Some(v) = seat_value(r) { station = Some(v); } }
    }
    if session.as_deref() == Some(stem) { return true; }
    let st = station.unwrap_or_default();
    let after = st.split_once(':').map(|x| x.1).unwrap_or("");
    let (who, computer) = match after.rsplit_once('@') { Some((w, c)) => (w, c), None => ("", after) };
    let head: String = stem.chars().take(8).collect();
    who.chars().count() == 8 && who == head && computer == host
}

pub fn permanent_zero(stem: &str, host: &str, root: &str) -> bool {
    if zero_session(stem, host, root) { return true; }
    let f = env("FIELDKIT_PERMANENT_ZERO").unwrap_or_else(|| format!("{}/rules/permanent_zero.json", root.trim_end_matches(|c| c == '/' || c == '\\')));
    let Ok(t) = std::fs::read(&f) else { return false };
    let Ok(j) = json::parse(String::from_utf8_lossy(&t).trim_start_matches('\u{feff}')) else { return false };
    !stem.is_empty() && j.get("transcripts").arr().iter().any(|x| x.str() == Some(stem))
}

pub fn read_mark(file: &str) -> Result<Json, &'static str> {
    let t = std::fs::read(file).map_err(|e| if e.kind() == std::io::ErrorKind::NotFound { "missing" } else { "unreadable" })?;
    let j = json::parse(String::from_utf8_lossy(&t).trim_start_matches('\u{feff}')).map_err(|_| "invalid")?;
    if !matches!(j, Json::Obj(_)) || !matches!(j.get("level").str(), Some("OK" | "WARN" | "ROTATE" | "COMPACT")) { return Err("invalid"); }
    Ok(j)
}

fn truthy(j: &Json) -> bool {
    match j { Json::Null | Json::Bool(false) => false, Json::Num(x) => *x != 0.0, Json::Str(s) => !s.is_empty(), Json::Arr(a) => !a.is_empty(), Json::Obj(o) => !o.is_empty(), _ => true }
}

pub fn successor(stem: &str, root: &str) -> Option<Json> {
    let dir = rotate_dir(root);
    let t = std::fs::read(format!("{}/rotated/{stem}.json", dir.trim_end_matches(|c| c == '/' || c == '\\'))).ok()?;
    let j = json::parse(String::from_utf8_lossy(&t).trim_start_matches('\u{feff}')).ok()?;
    if matches!(j, Json::Obj(_)) && truthy(j.get("successor")) { Some(j) } else { None }
}

fn first_text(ti: &Json, keys: &[&str]) -> String {
    for k in keys { let v = ti.get(k); if truthy(v) { return v.str().unwrap_or("").to_string(); } }
    String::new()
}

pub fn handover_call(tool: &str, ti: &Json) -> bool {
    if matches!(tool, "bash" | "powershell" | "run_command") {
        return crate::rotate_w4::stop_allows(&first_text(ti, &["command", "CommandLine", "commandLine"]));
    }
    if matches!(tool, "edit" | "write" | "multiedit" | "notebookedit" | "read" | "read_file" | "write_file" | "edit_file") {
        let fp = first_text(ti, &["file_path", "notebook_path", "Path", "AbsolutePath", "TargetFile"]);
        let name = if cfg!(windows) { fp.rsplit(|c| c == '/' || c == '\\').next().unwrap_or("") } else { fp.rsplit('/').next().unwrap_or("") };
        let name = if fp.is_empty() { "" } else { name };
        return name == "PLAN.md" || name == "HANDOFF.md" || (name.starts_with("rotate-") && name.ends_with(".md"));
    }
    tool.starts_with("mcp__ccd_") || tool == "antigravity_start_session" || tool == "mcp_fieldkit_antigravity_start_session"
}

pub fn run(verb: &str, a: &[String]) -> Option<Result<u8, (u8, String)>> {
    if !VERBS.contains(&verb) { return None; }
    let flag = |k: &str| a.iter().position(|x| x == k).and_then(|i| a.get(i + 1)).cloned();
    let (host, root) = (flag("--host").unwrap_or_else(host_name), flag("--root").unwrap_or_else(|| ".".into()));
    let pos: Vec<&String> = a.iter().enumerate().filter(|(i, x)| !x.starts_with("--") && !(*i > 0 && a[*i - 1].starts_with("--"))).map(|(_, x)| x).collect();
    let arg = |i: usize| pos.get(i).map(|s| s.to_string()).unwrap_or_default();
    let yes_no = |b: bool| { println!("{}", if b { "yes" } else { "no" }); Ok(if b { 0 } else { 3 }) };
    Some(match verb {
        "zero-session" => yes_no(zero_session(&arg(0), &host, &root)),
        "permanent-zero" => yes_no(permanent_zero(&arg(0), &host, &root)),
        "said-dir" => { println!("{}", said_dir(&arg(0))); Ok(0) }
        "pr-cache-file" => { println!("{}/prstate.json", rotate_dir(&arg(0)).trim_end_matches(|c| c == '/' || c == '\\')); Ok(0) }
        "read-mark" => match read_mark(&arg(0)) { Ok(j) => { println!("{}", j.dump()); Ok(0) } Err(w) => { println!("{w}"); Ok(3) } },
        "successor" => match successor(&arg(0), &root) { Some(j) => { println!("{}", j.dump()); Ok(0) } None => { println!("none"); Ok(3) } },
        _ => {
            let mut s = String::new();
            let _ = std::io::stdin().read_to_string(&mut s);
            let ti = json::parse(s.trim()).unwrap_or(Json::Null);
            yes_no(handover_call(&arg(0), &ti))
        }
    })
}
