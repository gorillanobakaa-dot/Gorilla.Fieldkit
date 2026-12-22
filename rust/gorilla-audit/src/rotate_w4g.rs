//! G17.29 wave 4, group 6: rotate taken-over-ids ROTATE_DIR | archived-ids ROTATE_DIR, each answering the same as
//! _taken_over_ids and archived_ids of fieldkit/tokens/rotate.py (and, for the app's records, fieldkit/lifecycle/desktop.py).
//! They read the takeover store, the handover journal, state/rotate/rotated and the Claude desktop app's session records;
//! they write nothing. One id per line, sorted.

use crate::json::{self, Json};
use std::collections::BTreeSet;
use std::path::{Path, PathBuf};

pub const ROTATE_W4G_HELP: &str = "rotate taken-over-ids ROTATE_DIR | rotate archived-ids ROTATE_DIR (one id per line; the app's records come from FIELDKIT_CLAUDE_APP_DIRS or the usual folders of this system)";
pub const VERBS: [&str; 2] = ["taken-over-ids", "archived-ids"];

fn text(p: &Path) -> Option<String> {
    let b = std::fs::read(p).ok()?;
    Some(String::from_utf8_lossy(&b).trim_start_matches('\u{feff}').to_string())
}

fn truthy(j: &Json) -> bool {
    match j { Json::Null | Json::Bool(false) => false, Json::Num(x) => *x != 0.0, Json::Str(s) => !s.is_empty(), Json::Arr(a) => !a.is_empty(), Json::Obj(o) => !o.is_empty(), _ => true }
}

fn show(j: &Json) -> String { match j { Json::Str(s) => s.clone(), other => other.dump() } }

/// _taken_over_ids: the sessions whose scoped handoff a successor acknowledged. None when the store cannot be read.
pub fn taken_over(dir: &str) -> Option<BTreeSet<String>> {
    let (store, journal) = (Path::new(dir).join("takeovers.sqlite3"), Path::new(dir).join("handovers.jsonl"));
    let mut out = BTreeSet::new();
    if !store.is_file() || !journal.is_file() { return Some(out); }
    let db = crate::sqlite::Db::open(&store).ok()?;
    let Some(t) = db.table("takeover") else { return Some(out) };
    let claimed: BTreeSet<String> = db.select(&t, usize::MAX).iter().map(|r| r.get("note").map(|v| v.text()).unwrap_or_default()).collect();
    for line in text(&journal)?.lines() {
        let Ok(rec) = json::parse(line) else { continue };
        if !matches!(rec, Json::Obj(_)) { continue; }
        let note = rec.get("note");
        if note.str().map_or(false, |n| claimed.contains(n)) && truthy(rec.get("session")) { out.insert(show(rec.get("session"))); }
    }
    Some(out)
}

fn app_dirs() -> Vec<PathBuf> {
    if let Ok(v) = std::env::var("FIELDKIT_CLAUDE_APP_DIRS") {
        if !v.is_empty() { return std::env::split_paths(&v).filter(|p| !p.as_os_str().is_empty()).collect(); }
    }
    let env = |k: &str| std::env::var(k).ok().filter(|v| !v.is_empty());
    let home = PathBuf::from(env("HOME").or_else(|| env("USERPROFILE")).unwrap_or_default());
    if cfg!(windows) {
        let mut out = Vec::new();
        if let Some(local) = env("LOCALAPPDATA") {
            let mut v: Vec<PathBuf> = std::fs::read_dir(Path::new(&local).join("Claude-Data")).map(|r| r.filter_map(|e| e.ok()).map(|e| e.path()).collect()).unwrap_or_default();
            v.sort();
            out.extend(v);
        }
        if let Some(a) = env("APPDATA") { out.push(Path::new(&a).join("Claude")); }
        out
    } else if cfg!(target_os = "macos") {
        vec![home.join("Library").join("Application Support").join("Claude")]
    } else {
        vec![home.join(".config").join("Claude")]
    }
}

fn subdirs(p: &Path) -> Vec<PathBuf> {
    let mut v: Vec<PathBuf> = std::fs::read_dir(p).map(|r| r.filter_map(|e| e.ok()).map(|e| e.path()).filter(|p| p.is_dir()).collect()).unwrap_or_default();
    v.sort();
    v
}

/// the cliSessionId of every archived record of the desktop app
fn desktop_archived() -> Vec<String> {
    let mut out = Vec::new();
    for d in app_dirs() {
        for acct in subdirs(&d.join("claude-code-sessions")) {
            for folder in subdirs(&acct) {
                let idx: BTreeSet<String> = text(&folder.join("archived-sessions.idx")).and_then(|t| json::parse(&t).ok())
                    .map(|j| j.get("archived").arr().iter().map(show).collect()).unwrap_or_default();
                let mut files: Vec<PathBuf> = std::fs::read_dir(&folder).map(|r| r.filter_map(|e| e.ok()).map(|e| e.path()).collect()).unwrap_or_default();
                files.sort();
                for p in files {
                    let name = p.file_name().and_then(|n| n.to_str()).unwrap_or("").to_string();
                    if !(name.starts_with("local_") && name.ends_with(".json")) { continue; }
                    let Some(d) = text(&p).and_then(|t| json::parse(&t).ok()) else { continue };
                    if !matches!(d, Json::Obj(_)) { continue; }
                    let sid = if truthy(d.get("sessionId")) { show(d.get("sessionId")) } else { name.trim_end_matches(".json").to_string() };
                    let cli = d.get("cliSessionId");
                    if (truthy(d.get("isArchived")) || idx.contains(&sid)) && truthy(cli) { out.push(show(cli)); }
                }
            }
        }
    }
    out
}

pub fn archived(dir: &str) -> BTreeSet<String> {
    let mut ids: BTreeSet<String> = desktop_archived().into_iter().collect();
    let mut files: Vec<PathBuf> = std::fs::read_dir(Path::new(dir).join("rotated")).map(|r| r.filter_map(|e| e.ok()).map(|e| e.path()).collect()).unwrap_or_default();
    files.sort();
    for f in files {
        if f.extension().and_then(|e| e.to_str()) != Some("json") { continue; }
        let Some(d) = text(&f).and_then(|t| json::parse(&t).ok()) else { continue };
        if matches!(d, Json::Obj(_)) && truthy(d.get("successor")) {
            if let Some(stem) = f.file_stem().and_then(|s| s.to_str()) { if !stem.is_empty() { ids.insert(stem.to_string()); } }
            let old = if truthy(d.get("old_session")) { show(d.get("old_session")).trim().to_string() } else { String::new() };
            if !old.is_empty() { ids.insert(old); }
        }
    }
    if let Some(t) = taken_over(dir) { ids.extend(t); }
    ids
}

pub fn run(verb: &str, a: &[String]) -> Option<Result<u8, (u8, String)>> {
    if !VERBS.contains(&verb) { return None; }
    let dir = a.first().cloned().unwrap_or_else(|| ".".into());
    let ids = if verb == "taken-over-ids" {
        match taken_over(&dir) { Some(s) => s, None => return Some(Err((1, "rotate taken-over-ids: the takeover store cannot be read".into()))) }
    } else { archived(&dir) };
    for i in ids { println!("{i}"); }
    Some(Ok(0))
}
