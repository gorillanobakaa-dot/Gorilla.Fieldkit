//! G17.29 wave 4, group 4: rotate caller | start-text | next-step | done-line | agent-rule | can-compact | note-drop |
//! coordination-dir, each answering the same as the function of the same name in fieldkit/tokens/rotate.py.
//! They read (the environment, one JSON row on stdin, the surfaces table, a .git pointer file); they write nothing.

use crate::json::{self, Json};
use crate::rotate_w4::{parse_table, surface, SURFACES};
use std::io::Read;

pub const ROTATE_W4E_HELP: &str = "rotate caller | rotate start-text [--owner] | rotate next-step [--owner] [--transcript F] | rotate done-line [--owner] (a JSON row on stdin) | rotate agent-rule SOURCE KEY | rotate can-compact (JSON row on stdin) | rotate note-drop CTX (a meter JSON on stdin) | rotate coordination-dir ROOT";
pub const VERBS: [&str; 8] = ["caller", "start-text", "next-step", "done-line", "agent-rule", "can-compact", "note-drop", "coordination-dir"];

const CALLER_ENV: [(&str, &[&str]); 3] = [("claude-code", &["CLAUDE_CODE_SESSION_ID"]), ("antigravity", &["ANTIGRAVITY_CONVERSATION_ID"]), ("codex", &["CODEX_THREAD_ID", "CODEX_SESSION_ID"])];
const NO_COMPACT_ENV: [&str; 2] = ["DISABLE_AUTO_COMPACT", "DISABLE_COMPACT"];
const COMPACT_DROP: f64 = 0.35;
const COMPACT_MIN: f64 = 50_000.0;

pub fn caller() -> Option<(String, String)> {
    let mut found = Vec::new();
    for (src, keys) in CALLER_ENV.iter() {
        if let Some(v) = keys.iter().filter_map(|k| std::env::var(k).ok()).find(|v| !v.is_empty()) { found.push((src.to_string(), v)); }
    }
    if found.len() == 1 { found.pop() } else { None }
}

/// a string field, "" when missing, null or empty (Python `row.get(k) or ""`)
fn sf(row: &Json, k: &str) -> String { row.get(k).str().unwrap_or("").to_string() }

fn round_even(x: f64) -> i64 {
    let r = x.round();
    if (x - x.trunc()).abs() == 0.5 && (r as i64) % 2 != 0 { (r - x.signum()) as i64 } else { r as i64 }
}

fn how_of(row: &Json) -> String {
    let t = parse_table(SURFACES);
    surface(&t, &sf(row, "source"), &sf(row, "entrypoint"), &sf(row, "path")).2
}

pub fn start_text(row: &Json, owner: bool) -> String {
    let cwd = sf(row, "cwd");
    let where_ = if cwd.is_empty() { "the same folder".to_string() } else { cwd };
    let how = how_of(row);
    let (source, entry) = (sf(row, "source"), sf(row, "entrypoint"));
    if how == "in-place" && sf(row, "level") != "ROTATE" {
        return "start nothing: the conversation is summarized in the same window and the work goes on there".into();
    }
    if how == "window" && source != "antigravity" {
        return format!("run `python -m fieldkit rotate successor --brief <the brief file> --title \"<job>\" --origin user`: it opens a named terminal window with a fresh `claude` in {where_} that reads the brief. This session is locked only after the new one has written its first record; if the start fails, go on here");
    }
    if source == "antigravity" {
        let place = if how == "window" { "a new terminal window" } else { "the left sidebar" };
        return format!("call MCP `antigravity_start_session` (or `python -m fieldkit antigravity start-session --title \"<job>\" --done \"<done>\" --next \"<next>\" --not-verified \"<unverified>\" --learned \"<file:lines finding, ...>\"`) to spawn the visible Economy-mode successor in {place}, then stop immediately");
    }
    if !entry.starts_with("claude-desktop") {
        let cli = match source.as_str() { "claude-code" => Some("claude"), "claude" => Some("claude"), "codex" => Some("codex"), "opencode" => Some("opencode"), "gemini" => Some("gemini"), "kiro" => Some("kiro-cli"), _ => None };
        let fresh = match cli { Some(c) => format!("`{c}`"), None => "session of the same application".to_string() };
        return format!("start a fresh {fresh} in {where_} with that brief, then end this one");
    }
    let refused = "`fieldkit rotate successor --brief <the brief file> --title \"<job>\" --origin session` (it writes the refusal where the owner sees it, asks Zero to start the session visibly, and starts headless on Sonnet only when Zero cannot be reached)";
    let archive = "Then archive this one (set_remote_control off if it is on, then archive_session \"self\")";
    if owner {
        return format!("start the fresh session: Claude desktop start_session, initiation \"user_asked\", context \"fresh\", the brief as its prompt. If the app refuses it, NEVER propose a card: run {refused}. {archive}");
    }
    format!("start the fresh session visibly: Claude desktop start_session, initiation \"user_asked\", context \"fresh\", the brief as its prompt. This turn was not started by the owner, so the app may refuse it: then say so plainly, NEVER propose a card, and run {refused}. {archive}; the command post the owner talks to may instead wait: this line comes back at the owner's next message")
}

fn why(row: &Json) -> String { row.get("why").arr().iter().map(|w| w.s().to_string()).collect::<Vec<_>>().join("; ") }

pub fn next_step(row: &Json, transcript: &str, owner: bool) -> String {
    let tp = if transcript.is_empty() { sf(row, "path") } else { transcript.to_string() };
    let k = round_even(row.get("context_last").num().unwrap_or(0.0) / 1000.0);
    format!("SESSION ROTATION (fieldkit rotate): this session is ROTATE - {}. Every call now re-sends {k}k tokens. Start no new work here. At the next safe point (work committed or written down): 1) python -m fieldkit rotate handover --transcript \"{tp}\" --title \"<job>\" --done \"<what is done>\" --next \"<what is left>\" --not-verified \"<what is not verified>\" (writes the dated PLAN.md section and the note, prints the brief); 2) {}.", why(row), start_text(row, owner))
}

pub fn done_line(row: &Json, owner: bool) -> String {
    format!("SESSION ROTATION (fieldkit rotate): ROTATE - {}. The handover was already written at 90% (the BUDGET line names its brief): write no second one; {}. Start no new work here.", why(row), start_text(row, owner))
}

pub fn can_compact(row: &Json) -> bool {
    let t = parse_table(SURFACES);
    let (src, _, _, compacts) = surface(&t, &sf(row, "source"), &sf(row, "entrypoint"), &sf(row, "path"));
    if src != "claude-code" { return compacts; }
    !NO_COMPACT_ENV.iter().any(|k| std::env::var(k).map_or(false, |v| !matches!(v.trim().to_lowercase().as_str(), "" | "0" | "false" | "no")))
}

fn set(o: &mut Vec<(String, Json)>, k: &str, v: Json) {
    match o.iter_mut().find(|(a, _)| a == k) { Some(e) => e.1 = v, None => o.push((k.to_string(), v)) }
}

pub fn note_drop(m: &Json, ctx: f64) -> Json {
    let Json::Obj(mut o) = m.clone() else { return m.clone() };
    let before = o.iter().position(|(k, _)| k == "drop_from").map(|i| o.remove(i).1.num().unwrap_or(0.0)).unwrap_or(0.0);
    let last = m.get("context_last").num().unwrap_or(0.0);
    let low = 1.0 - COMPACT_DROP;
    if before != 0.0 && ctx < before * low {
        let n = m.get("compactions").num().unwrap_or(0.0) + 1.0;
        let at = m.get("compact_at").num().unwrap_or(0.0).max(before);
        set(&mut o, "compactions", Json::Num(n));
        set(&mut o, "compact_at", Json::Num(at));
    } else if before == 0.0 && last >= COMPACT_MIN && ctx < last * low {
        set(&mut o, "drop_from", Json::Num(last));
    }
    Json::Obj(o)
}

fn clean(p: std::path::PathBuf) -> String {
    let s = p.to_string_lossy().to_string();
    s.strip_prefix(r"\\?\").map(|x| x.to_string()).unwrap_or(s)
}

/// state_root(ROOT) of fieldkit/core/settings.py without the installed-layout branch: the main checkout of a linked worktree.
pub(crate) fn state_root(root: &str) -> String {
    let rp = std::path::Path::new(root);
    let Ok(line) = std::fs::read_to_string(rp.join(".git")) else { return root.to_string() };
    let line = line.trim();
    let Some(g) = line.strip_prefix("gitdir:") else { return root.to_string() };
    let g = std::path::Path::new(g.trim());
    let gitdir = if g.is_absolute() { g.to_path_buf() } else { rp.join(g) };
    let Ok(cd) = std::fs::read_to_string(gitdir.join("commondir")) else { return root.to_string() };
    let Ok(common) = std::fs::canonicalize(gitdir.join(cd.trim())) else { return root.to_string() };
    let common = std::path::PathBuf::from(clean(common));
    if common.file_name().map_or(false, |n| n == ".git") {
        if let Some(main) = common.parent() { if main.join("fieldkit").is_dir() { return main.to_string_lossy().to_string(); } }
    }
    root.to_string()
}

pub fn coordination_dir(root: &str) -> String {
    if let Ok(v) = std::env::var("FIELDKIT_COORDINATION_DIR") { if !v.is_empty() { return v; } }
    format!("{}/state/coordination", state_root(root).trim_end_matches(|c| c == '/' || c == '\\'))
}


fn scalar(v: &str) -> Json {
    let v = v.trim();
    if v == "true" { return Json::Bool(true); }
    if v == "false" { return Json::Bool(false); }
    if let Ok(n) = v.parse::<i64>() { return Json::Num(n as f64); }
    if let Some(inner) = v.strip_prefix('{').and_then(|x| x.strip_suffix('}')) {
        let mut o = Vec::new();
        for p in inner.split(',').filter(|p| p.contains(':')) {
            let (k, x) = p.rsplit_once(':').unwrap();
            o.push((k.trim().trim_matches(|c| c == '"' || c == '\'').to_string(), scalar(x)));
        }
        return Json::Obj(o);
    }
    if v.len() >= 2 && ((v.starts_with('"') && v.ends_with('"')) || (v.starts_with('\'') && v.ends_with('\''))) { return Json::Str(v[1..v.len() - 1].to_string()); }
    Json::Str(v.to_string())
}

/// agent_rule of rotate.py: one field of an agent's row in surfaces.yaml (the agents part), None when it has none.
pub fn agent_rule(src: &str, key: &str) -> Option<Json> {
    let (mut sect, mut cur) = ("", String::new());
    let (mut top, mut own): (Option<Json>, Option<Json>) = (None, None);
    for raw in SURFACES.lines() {
        if raw.trim_start().starts_with('#') || raw.trim().is_empty() { continue; }
        let ind = raw.len() - raw.trim_start().len();
        let line = raw.trim();
        if ind == 0 {
            if let Some(v) = line.strip_prefix("rotate_at:") { top = Some(scalar(v)); }
            sect = if line == "agents:" { "agents" } else { "" };
        } else if sect == "agents" && ind == 2 && line.ends_with(':') {
            cur = line.trim_end_matches(':').to_string();
        } else if sect == "agents" && ind == 4 && cur == src {
            if let Some((k, v)) = line.split_once(':') { if k == key { own = Some(scalar(v)); } }
        }
    }
    if own.is_none() && key == "rotate_at" { own = top; }
    own.filter(|v| !matches!(v, Json::Null))
}

pub fn run(verb: &str, a: &[String]) -> Option<Result<u8, (u8, String)>> {
    if !VERBS.contains(&verb) { return None; }
    let owner = a.iter().any(|x| x == "--owner");
    let transcript = a.iter().position(|x| x == "--transcript").and_then(|i| a.get(i + 1)).cloned().unwrap_or_default();
    let pos: Vec<&String> = a.iter().filter(|x| !x.starts_with("--")).collect();
    let pos: Vec<&String> = pos.into_iter().filter(|x| **x != transcript || transcript.is_empty()).collect();
    let row = || -> Result<Json, (u8, String)> {
        let mut s = String::new();
        std::io::stdin().read_to_string(&mut s).map_err(|e| (1, format!("rotate {verb}: {e}")))?;
        json::parse(s.trim()).map_err(|e| (2, format!("rotate {verb}: stdin is not JSON: {e}")))
    };
    Some(match verb {
        "caller" => match caller() { Some((s, i)) => { println!("{s} {i}"); Ok(0) } None => { println!("none"); Ok(3) } },
        "start-text" => row().map(|r| { println!("{}", start_text(&r, owner)); 0 }),
        "next-step" => row().map(|r| { println!("{}", next_step(&r, &transcript, owner)); 0 }),
        "done-line" => row().map(|r| { println!("{}", done_line(&r, owner)); 0 }),
        "can-compact" => row().map(|r| { let c = can_compact(&r); println!("{}", if c { "yes" } else { "no" }); if c { 0 } else { 3 } }),
        "note-drop" => row().and_then(|m| {
            let ctx = pos.first().and_then(|s| s.parse::<f64>().ok()).ok_or((2, "rotate note-drop CTX".to_string()))?;
            println!("{}", note_drop(&m, ctx).dump());
            Ok(0)
        }),
        "coordination-dir" => { println!("{}", coordination_dir(pos.first().map(|s| s.as_str()).unwrap_or("."))); Ok(0) }
        _ => {
            let (src, key) = (pos.first().map(|s| s.to_lowercase()).unwrap_or_default(), pos.get(1).map(|s| s.to_string()).unwrap_or_default());
            match agent_rule(src.trim(), &key) {
                Some(v) => { println!("{}", v.dump()); Ok(0) }
                None => { println!("none"); Ok(3) }
            }
        }
    })
}
