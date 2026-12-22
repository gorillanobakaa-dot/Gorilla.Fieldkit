//! G17.29 wave 4, group 12: rotate stop-refusal [--root R] [--host H] (the PreToolUse call as JSON on stdin) = stop_refusal of
//! fieldkit/tokens/rotate_stop.py. Prints the refusal text and exits 3, or prints `none` and exits 0.
//! Exit 4 (prints `python`) = this call needs a WRITE the Rust side does not do: a session with no mark yet (the old
//! reader measures it and writes the mark: _measure_new) or FIELDKIT_ROTATE=off (the old reader logs the use). The hook
//! then runs the old Python, and logs that it fell back. It writes nothing itself.

use crate::json::{self, Json};
use crate::rotate_w4f::{handover_call, permanent_zero, read_mark, said_dir, successor};
use std::io::Read;

pub const ROTATE_W4M_HELP: &str = "rotate stop-refusal [--root R] [--host H] (the PreToolUse call as JSON on stdin; refusal text + exit 3, or none; exit 4 = the old Python measures or logs)";
pub const VERBS: [&str; 1] = ["stop-refusal"];

const BLOCK: &str = "SESSION ROTATION STOP (fieldkit rotate, R1): this session is over the ROTATE line, so it may only hand over: commit, push, write HANDOFF.md or the Board row, then `python -m fieldkit rotate handover ...` and start the successor. This call is not part of that.";

fn env(k: &str) -> Option<String> { std::env::var(k).ok().filter(|v| !v.is_empty()) }
fn truthy(j: &Json) -> bool {
    match j { Json::Null | Json::Bool(false) => false, Json::Num(x) => *x != 0.0, Json::Str(s) => !s.is_empty(), Json::Arr(a) => !a.is_empty(), Json::Obj(o) => !o.is_empty(), _ => true }
}

/// brain.ceiling(stem) is not None, read the way fieldkit/tokens/brain.py reads it; true also when this side cannot tell.
fn brain_ceiling_holds(stem: &str) -> bool {
    let f = match env("FIELDKIT_MODEL_PROFILE") {
        Some(p) => p,
        None => {
            let home = if cfg!(windows) { env("USERPROFILE") } else { env("HOME") };
            match home { Some(h) => format!("{}/.fieldkit/model-profile/active.json", h.trim_end_matches(|c| c == '/' || c == '\\')), None => return true }
        }
    };
    let Ok(t) = std::fs::read(&f) else { return false };
    let Ok(j) = json::parse(String::from_utf8_lossy(&t).trim_start_matches('\u{feff}')) else { return false };
    if !matches!(j, Json::Obj(_)) { return false; }
    match j.get("ceiling_usd") {
        Json::Null | Json::Bool(false) => false,
        Json::Num(x) => *x > 0.0 && match j.get("brain") { Json::Null => false, Json::Str(b) => b == stem, _ => true },
        _ => true,
    }
}

/// Ok(None) = allow, Ok(Some(text)) = refuse, Err(()) = the old Python must answer.
pub fn stop_refusal(call: &Json, root: &str, host: &str) -> Result<Option<String>, ()> {
    if env("FIELDKIT_JOB_DIR").is_some() { return Ok(None); }
    if std::env::var("FIELDKIT_ROTATE").map_or(false, |v| v == "off") { return Err(()); }
    let tp = match call.get("transcript_path") { Json::Str(s) if !s.is_empty() => s.clone(), _ => return Ok(None) };
    let name = tp.rsplit(|c| c == '/' || c == '\\').next().unwrap_or("");
    let stem = match name.rfind('.') { Some(i) if i > 0 && i + 1 < name.len() => &name[..i], _ => name };
    if permanent_zero(stem, host, root) {
        // owner 2026-12-22: Session 0 is exempt only when no spending ceiling holds for it (brain.ceiling): Python answers then.
        return if brain_ceiling_holds(stem) { Err(()) } else { Ok(None) };
    }
    let tool = call.get("tool_name").str().unwrap_or("").to_lowercase();
    let ti = if truthy(call.get("tool_input")) { call.get("tool_input").clone() } else { Json::Obj(Vec::new()) };
    let mark = format!("{}/{stem}.json", said_dir(root).trim_end_matches(|c| c == '/' || c == '\\'));
    if !std::path::Path::new(&mark).exists() { return Err(()); }
    let m = match read_mark(&mark) {
        Ok(m) => m,
        Err(_) => {
            if handover_call(&tool, &ti) { return Ok(None); }
            return Ok(Some(format!("SESSION ROTATION STOP (unknown state): the rotate mark for this session is unreadable, or it has none and could not be measured, so only the handover runs (fail closed). Run `python -m fieldkit rotate check --session {stem}` to write it; set FIELDKIT_ROTATE=off only to repair this (each use is logged).")));
        }
    };
    // a mark with a ceiling at ROTATE (the paused brain): the ceiling rule and its text live in Python only (exit 4).
    if truthy(m.get("ceiling")) && m.get("level").str() == Some("ROTATE") { return Err(()); }
    let how = m.get("how").str().unwrap_or("");
    if m.get("level").str() != Some("ROTATE") || handover_call(&tool, &ti) || how == "in-place" || how == "advise" { return Ok(None); }
    if how == "window" {
        if let Some(rec) = successor(stem, root) {
            let wh = rec.get("where").str().filter(|s| !s.is_empty()).unwrap_or("another terminal window").to_string();
            let sc = match rec.get("successor") { Json::Str(s) => s.clone(), o => o.dump() };
            return Ok(Some(format!("SESSION ROTATION STOP: the work goes on in {wh} (session {sc}). This session is locked; stop here.")));
        }
    }
    Ok(Some(BLOCK.to_string()))
}

pub fn run(verb: &str, a: &[String]) -> Option<Result<u8, (u8, String)>> {
    if !VERBS.contains(&verb) { return None; }
    let flag = |k: &str| a.iter().position(|x| x == k).and_then(|i| a.get(i + 1)).cloned();
    let root = flag("--root").unwrap_or_else(|| ".".into());
    let host = flag("--host").unwrap_or_else(|| env("COMPUTERNAME").or_else(|| env("HOSTNAME")).unwrap_or_default());
    let mut s = String::new();
    let _ = std::io::stdin().read_to_string(&mut s);
    let call = match json::parse(s.trim()) { Ok(c @ Json::Obj(_)) => c, _ => { println!("{BLOCK}"); return Some(Ok(3)); } };
    Some(Ok(match stop_refusal(&call, &root, &host) {
        Ok(None) => { println!("none"); 0 }
        Ok(Some(t)) => { println!("{t}"); 3 }
        Err(()) => { println!("python"); 4 }
    }))
}
