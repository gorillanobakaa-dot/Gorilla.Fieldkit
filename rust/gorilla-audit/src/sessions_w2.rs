//! G17.29 wave 2: `agent-sessions` in Rust (read only, no model, no network, any OS, any user).
//! Verbs: agents, list, read, current. Agents read here: claude (Claude Code JSONL under ~/.claude/projects).
//! `agents` also names the stores of codex, antigravity and agy. The other agents stay in the old Python reader
//! (`fieldkit agent-sessions`); asking for one here exits 2 so the caller falls back to it, never a silent gap.
//! Output is field by field the same as the old reader (tests/test_session_parity.py compares them).

use crate::json::{self, Json};
use crate::redact;
use crate::sessions::home;
use std::fs;
use std::path::{Path, PathBuf};
use std::time::UNIX_EPOCH;

pub const HELP: &str = "ga agent-sessions agents|list|read|current [--agent A] [--home DIR] [--json] [--project WORDS] [--limit N] [--depth dialogue|full] [--max-chars N] [--cwd DIR]
  aliases: agent-sessions, as, sessions-w2     privilege: none   network: none
  Every session of the coding agents on this computer, read only. Rust reads: claude. `agents` also lists the
  stores of codex, antigravity and agy. Another agent: exit 2, use `fieldkit agent-sessions` (the Python reader).
    agents   which agents and where their stores are     list    every session, newest first (--project, --limit)
    read ID  one session as Markdown (--depth, --max-chars)   current  the id of the session running this command
  --agent A repeats; --home DIR looks in that home folder; --json prints one JSON document.
  exit: 0 fine | 1 no such session, or a store problem | 2 bad usage or an agent not read here | 3 current found nothing
EXAMPLES
  Windows:  ga agent-sessions list --agent claude --limit 5
  POSIX:    ga agent-sessions read a0ec1e0d --depth full --max-chars 4000
  JSON:     ga agent-sessions list --json
NEXT: ga agent-sessions read ID
";

const HEAD: usize = 256 * 1024;
const RUST_AGENTS: &[&str] = &["claude"];
const ALL_AGENTS: &[&str] = &["agy", "antigravity", "chatgpt", "claude", "codex", "gorilla-opencode", "bob", "kiro"];
// agent, env variable, kind, note (the same data as fieldkit/agentsessions/current.yaml)
const CURRENT: &[(&str, &str, &str, &str)] = &[
    ("claude", "CLAUDE_CODE_SESSION_ID", "session", "the transcript file name under ~/.claude/projects"),
    ("claude", "CLAUDE_CODE_HOST_SESSION_ID", "app", "the Claude desktop app's id (local_...): links, messages, archive"),
    ("codex", "CODEX_THREAD_ID", "session", "the rollout id under ~/.codex/sessions"),
];

#[derive(Default, Clone)]
struct Sess {
    agent: String,
    sid: String,
    title: String,
    project: String,
    updated: String,
    store: String,
    model: String,
    path: PathBuf,
}

struct Msg {
    role: String,
    text: String,
    kind: &'static str,
    ts: String,
}

#[derive(Default)]
struct Args {
    verb: String,
    pos: Vec<String>,
    agents: Vec<String>,
    home: Option<PathBuf>,
    json: bool,
    project: String,
    limit: usize,
    depth: String,
    max_chars: usize,
    cwd: String,
}

fn parse(args: &[String]) -> Result<Args, (u8, String)> {
    let mut a = Args { depth: "dialogue".into(), ..Default::default() };
    let mut i = 0;
    while i < args.len() {
        let x = args[i].as_str();
        let mut val = |n: &str| -> Result<String, (u8, String)> {
            i += 1;
            args.get(i).cloned().ok_or((2, format!("{} needs a value", n)))
        };
        match x {
            "--json" | "--format=json" => a.json = true,
            "--agent" => a.agents.push(val("--agent")?),
            "--home" => a.home = Some(PathBuf::from(val("--home")?)),
            "--project" => a.project = val("--project")?,
            "--limit" => a.limit = val("--limit")?.parse().map_err(|_| (2, "--limit needs a number".to_string()))?,
            "--max-chars" => a.max_chars = val("--max-chars")?.parse().map_err(|_| (2, "--max-chars needs a number".to_string()))?,
            "--depth" => {
                a.depth = val("--depth")?;
                if a.depth != "dialogue" && a.depth != "full" { return Err((2, "--depth: use dialogue or full".into())); }
            }
            "--cwd" => a.cwd = val("--cwd")?,
            "--format" => a.json = val("--format")? == "json",
            s if s.starts_with("--") => return Err((2, format!("agent-sessions: unknown option {}", s))),
            s => if a.verb.is_empty() { a.verb = s.to_string() } else { a.pos.push(s.to_string()) },
        }
        i += 1;
    }
    for g in &a.agents {
        if !ALL_AGENTS.contains(&g.as_str()) { return Err((2, format!("--agent {}: use one of {}", g, ALL_AGENTS.join(", ")))); }
    }
    Ok(a)
}

// ---------- time ----------

fn civil(days: i64) -> (i64, u32, u32) {
    let z = days + 719468;
    let era = z.div_euclid(146097);
    let doe = z.rem_euclid(146097);
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = (doy - (153 * mp + 2) / 5 + 1) as u32;
    let m = if mp < 10 { mp + 3 } else { mp - 9 } as u32;
    (if m <= 2 { y + 1 } else { y }, m, d)
}

fn days_from(y: i64, m: u32, d: u32) -> i64 {
    let y = if m <= 2 { y - 1 } else { y };
    let era = y.div_euclid(400);
    let yoe = y.rem_euclid(400);
    let mp = if m > 2 { m - 3 } else { m + 9 } as i64;
    let doy = (153 * mp + 2) / 5 + d as i64 - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    era * 146097 + doe - 719468
}

/// Python's datetime.isoformat() of a UTC time: microseconds only when not zero, then +00:00.
fn iso_utc(secs: i64, micros: u32) -> String {
    let (y, mo, d) = civil(secs.div_euclid(86400));
    let r = secs.rem_euclid(86400);
    let base = format!("{:04}-{:02}-{:02}T{:02}:{:02}:{:02}", y, mo, d, r / 3600, r % 3600 / 60, r % 60);
    if micros > 0 { format!("{}.{:06}+00:00", base, micros) } else { format!("{}+00:00", base) }
}

fn mtime_iso(p: &Path) -> String {
    let Ok(m) = fs::metadata(p).and_then(|m| m.modified()) else { return String::new() };
    match m.duration_since(UNIX_EPOCH) {
        Ok(d) => { let us = (d.subsec_nanos() + 500) / 1000; iso_utc(d.as_secs() as i64 + (us / 1_000_000) as i64, us % 1_000_000) }
        Err(_) => String::new(),
    }
}

/// core.iso: ISO text, epoch seconds or milliseconds as ISO 8601 UTC; "" when unreadable.
fn iso(v: &Json) -> String {
    match v {
        Json::Num(n) => iso_num(*n),
        Json::Str(s) => {
            let t = s.trim();
            if t.is_empty() { return String::new(); }
            if t.chars().all(|c| c.is_ascii_digit() || c == '.') { return t.parse::<f64>().map(iso_num).unwrap_or_default(); }
            iso_text(t).unwrap_or_default()
        }
        _ => String::new(),
    }
}

fn iso_num(n: f64) -> String {
    let n = if n > 1e11 { n / 1000.0 } else { n };
    let secs = n.floor();
    iso_utc(secs as i64, ((n - secs) * 1e6).round() as u32 % 1_000_000)
}

fn iso_text(t: &str) -> Option<String> {
    let b = t.as_bytes();
    let num = |a: usize, n: usize| -> Option<i64> { t.get(a..a + n)?.parse().ok() };
    if b.len() < 10 || b[4] != b'-' || b[7] != b'-' { return None; }
    let (y, mo, d) = (num(0, 4)?, num(5, 2)? as u32, num(8, 2)? as u32);
    let (mut h, mut mi, mut s, mut us, mut off) = (0, 0, 0, 0u32, 0i64);
    if b.len() > 10 {
        if b[10] != b'T' && b[10] != b' ' { return None; }
        h = num(11, 2)?;
        mi = num(14, 2)?;
        let mut i = 16;
        if b.get(i) == Some(&b':') { s = num(17, 2)?; i = 19; }
        if b.get(i) == Some(&b'.') {
            let st = i + 1;
            let mut e = st;
            while e < b.len() && b[e].is_ascii_digit() { e += 1; }
            let mut f = t[st..e].to_string();
            f.truncate(6);
            while f.len() < 6 { f.push('0'); }
            us = f.parse().ok()?;
            i = e;
        }
        match b.get(i) {
            None => {}
            Some(b'Z') | Some(b'z') => {}
            Some(&c) if c == b'+' || c == b'-' => {
                let (oh, om) = (num(i + 1, 2)?, num(i + 4, 2).unwrap_or(0));
                off = (oh * 3600 + om * 60) * if c == b'-' { -1 } else { 1 };
            }
            _ => return None,
        }
    }
    let secs = days_from(y, mo, d) * 86400 + h * 3600 + mi * 60 + s - off;
    Some(iso_utc(secs, us))
}

// ---------- messages ----------

fn pretty(v: &Json) -> String { v.pretty() }

fn first<'a>(b: &'a Json, keys: &[&str]) -> Option<&'a Json> {
    keys.iter().map(|k| b.get(k)).find(|v| !v.is_null())
}

fn text_of(v: &Json) -> String {
    match v {
        Json::Null => String::new(),
        Json::Str(s) => s.clone(),
        Json::Arr(a) => a.iter().map(text_of).filter(|t| !t.is_empty()).collect::<Vec<_>>().join("\n\n"),
        Json::Obj(_) if v.get("text").str().is_some() => v.get("text").s().to_string(),
        o => pretty(o),
    }
}

fn block_messages(role: &str, content: &Json, ts: &str) -> Vec<Msg> {
    let m = |r: &str, t: String, k: &'static str| Msg { role: r.into(), text: t, kind: k, ts: ts.into() };
    let one;
    let blocks: &[Json] = match content {
        Json::Null => return vec![],
        Json::Str(s) => return if s.is_empty() { vec![] } else { vec![m(role, s.clone(), "text")] },
        Json::Obj(_) => { one = [content.clone()]; &one }
        Json::Arr(a) => a,
        o => return vec![m(role, pretty(o), "other")],
    };
    let mut out = vec![];
    for b in blocks {
        match b {
            Json::Str(s) => { out.push(m(role, s.clone(), "text")); continue; }
            Json::Obj(_) => {}
            o => { out.push(m(role, pretty(o), "other")); continue; }
        }
        match b.get("type").s() {
            "text" | "input_text" | "output_text" => out.push(m(role, b.get("text").s().to_string(), "text")),
            "thinking" | "reasoning" => out.push(m(role, text_str(first(b, &["thinking", "reasoning", "text"])), "thinking")),
            "image" => {
                let src = b.get("source");
                let mt = if matches!(src, Json::Obj(_)) { src.get("media_type").str().unwrap_or("unknown") } else { "unknown" };
                out.push(m(role, format!("[image: {}]", mt), "other"));
            }
            "tool_use" => {
                let name = match b.get("name") { Json::Null => "tool".to_string(), n => n.text() };
                let inp = first(b, &["input", "arguments", "parameters"]).cloned().unwrap_or(Json::Obj(vec![]));
                out.push(m("tool", format!("{} {}", name, pretty(&inp)), "tool_call"));
            }
            "tool_result" => out.push(m("tool", text_of(match b.get("content") { Json::Null => &Json::Null, c => c }), "tool_result")),
            k @ ("say" | "ask") => out.push(m(if k == "say" { "assistant" } else { "user" },
                text_of(first(b, &["text", "content"]).unwrap_or(&Json::Null)), "text")),
            _ => out.push(m(role, pretty(b), "other")),
        }
    }
    out
}

fn text_str(v: Option<&Json>) -> String {
    match v { None => String::new(), Some(Json::Str(s)) => s.clone(), Some(o) => o.text() }
}

fn truthy(v: &Json) -> bool {
    match v { Json::Null => false, Json::Bool(b) => *b, Json::Num(n) => *n != 0.0, Json::Str(s) => !s.is_empty(), Json::Arr(a) => !a.is_empty(), Json::Obj(o) => !o.is_empty() }
}

fn claude_row(row: &Json) -> Vec<Msg> {
    let message = row.get("message");
    let ty = row.get("type").s();
    if (ty != "user" && ty != "assistant") || !matches!(message, Json::Obj(_)) { return vec![]; }
    let ts = iso(row.get("timestamp"));
    let role = match message.get("role") { r if truthy(r) => r.text(), _ => ty.to_string() };
    let mut v = block_messages(&role, message.get("content"), &ts);
    for x in &mut v { if x.kind == "tool_result" { x.role = "tool".into(); } }
    v
}

fn jsonl(path: &Path, limit: Option<usize>) -> Vec<Json> {
    let Ok(mut data) = fs::read(path) else { return vec![] };
    if let Some(l) = limit { data.truncate(l); }
    data.split(|b| *b == b'\n')
        .filter_map(|l| std::str::from_utf8(l).ok())
        .map(str::trim)
        .filter(|l| !l.is_empty())
        .filter_map(|l| json::parse(l).ok())
        .collect()
}

fn title_from(t: &str) -> String {
    t.split_whitespace().collect::<Vec<_>>().join(" ").chars().take(80).collect()
}

fn clean(t: &str) -> String {
    redact::redact(t).0.split_whitespace().collect::<Vec<_>>().join(" ")
}

// ---------- the claude store ----------

fn claude_root(a: &Args) -> PathBuf {
    if a.home.is_none() {
        if let Some(d) = std::env::var_os("CLAUDE_CONFIG_DIR").filter(|d| !d.is_empty()) { return PathBuf::from(d).join("projects"); }
    }
    a.home.clone().unwrap_or_else(home).join(".claude").join("projects")
}

fn claude_sessions(a: &Args) -> Vec<Sess> {
    let root = claude_root(a);
    let mut files = vec![];
    if let Ok(rd) = fs::read_dir(&root) {
        for d in rd.flatten() {
            if !d.file_type().map(|t| t.is_dir()).unwrap_or(false) { continue; }
            if let Ok(rd2) = fs::read_dir(d.path()) {
                for f in rd2.flatten() {
                    let p = f.path();
                    if p.extension().map(|e| e == "jsonl").unwrap_or(false) && f.file_type().map(|t| t.is_file()).unwrap_or(false) { files.push(p); }
                }
            }
        }
    }
    files.sort();
    let mut out = vec![];
    for path in files {
        let (mut title, mut summary, mut project, mut model) = (String::new(), String::new(), String::new(), String::new());
        for row in jsonl(&path, Some(HEAD)) {
            if !matches!(row, Json::Obj(_)) { continue; }
            if project.is_empty() { project = row.get("cwd").s().to_string(); }
            if row.get("type").s() == "assistant" && matches!(row.get("message"), Json::Obj(_)) {
                if let Some(m) = row.at("message.model").str().filter(|m| !m.is_empty()) { model = m.to_string(); }
            }
            if row.get("type").s() == "summary" && truthy(row.get("summary")) { summary = row.get("summary").text(); }
            else if row.get("type").s() == "ai-title" && truthy(row.get("aiTitle")) { summary = row.get("aiTitle").text(); }
            else if title.is_empty() && row.get("type").s() == "user" && !truthy(row.get("isMeta")) {
                title = title_from(&claude_row(&row).iter().find(|m| m.kind == "text" && m.role == "user").map(|m| m.text.clone()).unwrap_or_default());
            }
            if !project.is_empty() && (!summary.is_empty() || !title.is_empty()) && !model.is_empty() { break; }
        }
        let parent = path.parent().and_then(|p| p.file_name()).map(|n| n.to_string_lossy().into_owned()).unwrap_or_default();
        out.push(Sess {
            agent: "claude".into(),
            sid: path.file_stem().map(|s| s.to_string_lossy().into_owned()).unwrap_or_default(),
            title: if summary.is_empty() { title } else { summary },
            project: if project.is_empty() { parent } else { project },
            updated: mtime_iso(&path),
            store: path.display().to_string(),
            model: if model == "<synthetic>" { String::new() } else { model },
            path,
        });
    }
    out
}

fn chosen(a: &Args) -> Result<Vec<String>, (u8, String)> {
    let v: Vec<String> = if a.agents.is_empty() { RUST_AGENTS.iter().map(|s| s.to_string()).collect() } else { a.agents.clone() };
    for g in &v {
        if !RUST_AGENTS.contains(&g.as_str()) {
            return Err((2, format!("agent-sessions: {} is not read by the Rust tool yet; use fieldkit agent-sessions --agent {}", g, g)));
        }
    }
    Ok(v)
}

fn sessions_of(a: &Args) -> Result<Vec<Sess>, (u8, String)> {
    let mut found = vec![];
    for g in chosen(a)? { if g == "claude" { found.extend(claude_sessions(a)); } }
    if !a.project.is_empty() {
        let p = a.project.to_lowercase();
        found.retain(|s| s.project.to_lowercase().contains(&p));
    }
    found.sort_by(|x, y| (&y.updated, &y.agent, &y.sid).cmp(&(&x.updated, &x.agent, &x.sid)));
    Ok(found)
}

// ---------- output ----------

fn jq(s: &str) -> String { Json::Str(s.to_string()).dump() }

fn dumps_row(s: &Sess) -> String {
    format!("{{\"agent\": {}, \"id\": {}, \"title\": {}, \"project\": {}, \"updated\": {}, \"store\": {}, \"readable\": true, \"app_id\": \"\", \"parent\": \"\", \"archived\": null, \"model\": {}, \"provider\": \"\"}}",
        jq(&s.agent), jq(&s.sid), jq(&clean(&s.title)), jq(&s.project), jq(&s.updated), jq(&s.store), jq(&s.model))
}

fn splitlines(t: &str) -> Vec<&str> {
    let mut out = vec![];
    let mut start = 0;
    let b: Vec<(usize, char)> = t.char_indices().collect();
    let mut i = 0;
    while i < b.len() {
        let (p, c) = b[i];
        if matches!(c, '\n' | '\r' | '\x0b' | '\x0c' | '\x1c' | '\x1d' | '\x1e' | '\u{85}' | '\u{2028}' | '\u{2029}') {
            out.push(&t[start..p]);
            if c == '\r' && b.get(i + 1).map(|x| x.1) == Some('\n') { i += 1; }
            start = b.get(i + 1).map(|x| x.0).unwrap_or(t.len());
        }
        i += 1;
    }
    if start < t.len() { out.push(&t[start..]); }
    out
}

fn render(s: &Sess, msgs: &[Msg], depth: &str) -> Result<String, (u8, String)> {
    let title = redact::redact(&s.title).0;
    let mut lines: Vec<String> = vec![format!("# {}", if title.is_empty() { s.agent.clone() } else { title }), String::new(),
        format!("Session: {} / {}", s.agent, s.sid), String::new()];
    let mut count = 0;
    for m in msgs {
        if depth == "dialogue" && !(m.kind == "text" && (m.role == "user" || m.role == "assistant")) { continue; }
        let body = redact::redact(&m.text).0;
        let literal = splitlines(&body).iter().map(|l| format!("    {}", l)).collect::<Vec<_>>().join("\n");
        let head = format!("## {} [{}] {}", m.role, m.kind, m.ts).replace(" [text]", "");
        lines.push(head.trim_end().to_string());
        lines.push(String::new());
        lines.push(literal);
        lines.push(String::new());
        count += 1;
    }
    if count == 0 { return Err((1, "agent-sessions: no readable messages in the selected session".into())); }
    Ok(lines.join("\n"))
}

fn same_folder(a: &str, b: &str) -> bool {
    let norm = |p: &str| {
        let t = p.replace('\\', "/").trim_end_matches('/').to_string();
        if cfg!(windows) || t.chars().take(3).any(|c| c == ':') { t.to_lowercase() } else { t }
    };
    !a.is_empty() && norm(a) == norm(b)
}

fn agent_stores(g: &str, a: &Args) -> (&'static str, Vec<(&'static str, PathBuf)>) {
    let h = a.home.clone().unwrap_or_else(home);
    let env = |k: &str| if a.home.is_none() { std::env::var_os(k).filter(|v| !v.is_empty()).map(PathBuf::from) } else { None };
    match g {
        "claude" => ("Claude Code (JSONL under ~/.claude/projects)", vec![("projects", claude_root(a))]),
        "codex" => {
            let b = env("CODEX_HOME").unwrap_or_else(|| h.join(".codex"));
            ("OpenAI Codex (rollout JSONL under ~/.codex)", vec![("sessions", b.join("sessions")), ("archived", b.join("archived_sessions")), ("titles", b.join("session_index.jsonl"))])
        }
        "antigravity" => ("Antigravity IDE (transcripts under ~/.gemini/antigravity)", vec![("antigravity", h.join(".gemini").join("antigravity")), ("antigravity-ide", h.join(".gemini").join("antigravity-ide"))]),
        _ => ("agy, the Antigravity CLI (transcripts under ~/.gemini/antigravity-cli)", vec![("antigravity-cli", h.join(".gemini").join("antigravity-cli"))]),
    }
}

/// Errors are printed here without the program-name prefix, the same line the old reader prints.
pub fn main(args: &[String]) -> Result<u8, (u8, String)> {
    match inner(args) {
        Err((c, m)) => { eprintln!("{}", m); Ok(c) }
        ok => ok,
    }
}

fn inner(args: &[String]) -> Result<u8, (u8, String)> {
    if args.iter().any(|a| a == "-h" || a == "--help" || a == "help") {
        print!("{}", HELP);
        return Ok(0);
    }
    let a = parse(args)?;
    match a.verb.as_str() {
        "agents" => {
            let names: Vec<String> = if a.agents.is_empty() { ["agy", "antigravity", "claude", "codex"].iter().map(|s| s.to_string()).collect() } else { a.agents.clone() };
            for g in &names {
                if !["agy", "antigravity", "claude", "codex"].contains(&g.as_str()) {
                    return Err((2, format!("agent-sessions: {} is not read by the Rust tool yet; use fieldkit agent-sessions agents --agent {}", g, g)));
                }
            }
            let rows: Vec<(String, &str, Vec<(&str, PathBuf)>)> = names.iter().map(|g| { let (l, s) = agent_stores(g, &a); (g.clone(), l, s) }).collect();
            if a.json {
                let items: Vec<String> = rows.iter().map(|(g, l, s)| format!("{{\"agent\": {}, \"what\": {}, \"stores\": [{}]}}", jq(g), jq(l),
                    s.iter().map(|(sl, p)| format!("{{\"label\": {}, \"path\": {}, \"present\": {}}}", jq(sl), jq(&p.display().to_string()), p.exists())).collect::<Vec<_>>().join(", "))).collect();
                println!("[{}]", items.join(", "));
            } else {
                for (g, l, s) in &rows {
                    let st: Vec<String> = s.iter().map(|(sl, p)| format!("    {} {}: {}", if p.exists() { "yes" } else { "no " }, sl, p.display())).collect();
                    println!("{:17} {}\n{}", g, l, st.join("\n"));
                }
            }
            Ok(0)
        }
        "list" => {
            let mut found = sessions_of(&a)?;
            if a.limit > 0 { found.truncate(a.limit); }
            if a.json {
                println!("{{\"sessions\": [{}], \"problems\": []}}", found.iter().map(dumps_row).collect::<Vec<_>>().join(", "));
            } else {
                for s in &found {
                    println!("{}\t{}\t{}\treadable\t{}", s.agent, s.sid, s.updated.chars().take(19).collect::<String>(), clean(&s.title));
                }
            }
            Ok(0)
        }
        "read" => {
            let id = a.pos.first().ok_or((2, "agent-sessions read ID".to_string()))?;
            let found = sessions_of(&a)?;
            let mut hit: Vec<&Sess> = found.iter().filter(|s| &s.sid == id).collect();
            if hit.is_empty() && id.chars().count() >= 6 { hit = found.iter().filter(|s| s.sid.starts_with(id.as_str())).collect(); }
            if hit.len() != 1 {
                return Err((1, format!("agent-sessions: {} sessions match '{}'; give --agent or a longer id (find lists them)", hit.len(), id)));
            }
            let s = hit[0];
            let msgs: Vec<Msg> = jsonl(&s.path, None).iter()
                .filter(|r| matches!(r, Json::Obj(_)) && !truthy(r.get("isMeta")))
                .flat_map(claude_row).collect();
            let mut text = render(s, &msgs, &a.depth)?;
            if a.max_chars > 0 { text = text.chars().take(a.max_chars).collect(); }
            if a.json {
                println!("{{\"agent\": {}, \"id\": {}, \"text\": {}}}", jq(&s.agent), jq(&s.sid), jq(&text));
            } else {
                println!("{}", text);
            }
            Ok(0)
        }
        "current" => {
            let want: Vec<String> = if a.agents.is_empty() { ["claude", "codex"].iter().map(|s| s.to_string()).collect() } else { a.agents.clone() };
            let mut rows: Vec<[String; 5]> = vec![];
            for g in ALL_AGENTS.iter().filter(|g| want.iter().any(|w| w == **g)) {
                for (ag, var, kind, note) in CURRENT {
                    if ag != g { continue; }
                    let v = std::env::var(var).unwrap_or_default().trim().to_string();
                    if !v.is_empty() { rows.push([ag.to_string(), v, kind.to_string(), var.to_string(), note.to_string()]); }
                }
            }
            let mut how = "environment";
            if rows.is_empty() {
                how = "guess";
                let cwd = if a.cwd.is_empty() { std::env::current_dir().map(|p| p.display().to_string()).unwrap_or_default() } else { a.cwd.clone() };
                let probe = Args { agents: a.agents.iter().filter(|g| RUST_AGENTS.contains(&g.as_str())).cloned().collect(), home: a.home.clone(), ..Default::default() };
                let mut seen = vec![];
                for s in sessions_of(&probe)? {
                    if !seen.contains(&s.agent) && same_folder(&s.project, &cwd) {
                        seen.push(s.agent.clone());
                        let note: String = clean(&s.title).chars().take(60).collect();
                        rows.push([s.agent.clone(), s.sid.clone(), "session".into(), format!("newest session in {} ({})", cwd, s.updated.chars().take(19).collect::<String>()), note]);
                    }
                }
            }
            if a.json {
                let items: Vec<String> = rows.iter().map(|r| format!("{{\"agent\": {}, \"id\": {}, \"kind\": {}, \"from\": {}, \"note\": {}}}", jq(&r[0]), jq(&r[1]), jq(&r[2]), jq(&r[3]), jq(&r[4]))).collect();
                println!("{{\"how\": {}, \"ids\": [{}]}}", jq(how), items.join(", "));
            } else if rows.is_empty() {
                println!("No session found: no agent variable is set and no session's project is this folder.\nNEXT: fieldkit agent-sessions list --project WORDS");
            } else {
                for r in &rows {
                    println!("{:17} {:8} {}   ({}{})", r[0], r[2], r[1], r[3], if r[4].is_empty() { String::new() } else { format!("; {}", r[4]) });
                }
                if how == "guess" {
                    println!("GUESS: no agent set its session variable here; these are the newest sessions in this folder. NEXT: run it from inside the session, or add the agent's variable to current.yaml");
                }
            }
            Ok(if rows.is_empty() { 3 } else { 0 })
        }
        "" => Err((2, "agent-sessions agents|list|read|current (ga agent-sessions --help)".into())),
        v => Err((2, format!("agent-sessions {}: use agents, list, read or current (the others: fieldkit agent-sessions)", v))),
    }
}
