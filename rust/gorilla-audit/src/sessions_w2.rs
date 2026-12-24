//! G17.29 wave 2: `agent-sessions` in Rust (read only, no model, no network, any OS, any user).
//! Verbs: agents, list, find, read, export, export-all, table, current. Agents: claude, codex, antigravity, agy,
//! gorilla-opencode, chatgpt (a downloaded export), kiro, bob. Output is field by field the same as the old reader
//! (`fieldkit agent-sessions`): tests/test_session_w2_agents_parity.py runs both on synthetic stores and compares.
//! The old reader's redact_text is reproduced rule for rule (redact_text below), so Markdown and JSON are equal.

use crate::json::{self, Json};

use crate::sessions::home;
use std::fs;
use std::path::{Path, PathBuf};
use std::time::UNIX_EPOCH;

pub const HELP: &str = "ga agent-sessions agents|list|find|read|export|export-all|table|current [--agent A] [--home DIR] [--json] [--project WORDS] [--limit N] [--depth dialogue|full] [--max-chars N] [--cwd DIR]
  aliases: agent-sessions, as, sessions-w2     privilege: none   network: none
  Every session of every coding agent on this computer, read only, no model, no network: claude, codex, antigravity,
  agy, gorilla-opencode, chatgpt (an export you downloaded), kiro, bob. Same answers as `fieldkit agent-sessions`.
    agents        which agents and where their stores are
    list          every session, newest first (--project, --limit)
    find WORDS    by id, title or project (--text also searches the messages)
    read ID       one session as Markdown (--depth dialogue|full, --max-chars N)
    export ID     one session to a new private .md file (--out FILE.md, never overwrites)
    export-all    one .md per session and a manifest.json (--into DIR)
    table         open sessions in one table by agent and provider (--all, --days N, --wide, --limit N)
    current       the id of the session running this command (--cwd DIR)
  --agent A repeats; --home DIR looks in that home folder; --json prints one JSON document.
  --chatgpt FILE the downloaded ChatGPT export (ZIP or conversations.json); --database FILE a custom Gorilla OpenCode
  database; --dir DIR a folder with exported bob-tasks-*.json (repeats).
  exit: 0 fine | 1 no such session, or a store problem | 2 bad usage | 3 current found nothing
EXAMPLES
  Windows:  ga agent-sessions table --all --agent claude
  POSIX:    ga agent-sessions read a0ec1e0d --depth full --max-chars 4000
  JSON:     ga agent-sessions list --json
NEXT: ga agent-sessions read ID
";

const HEAD: usize = 256 * 1024;
const RUST_AGENTS: &[&str] = &["agy", "antigravity", "chatgpt", "claude", "codex", "gorilla-opencode", "bob", "kiro"];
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
    readable: bool,
    app_id: String,
    parent: String,
    archived: Option<bool>,
    provider: String,
    kind: String,
    aux: String,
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
    all: bool,
    days: i64,
    text: bool,
    wide: bool,
    out: Option<PathBuf>,
    into: Option<PathBuf>,
    chatgpt: Option<PathBuf>,
    database: Option<PathBuf>,
    dirs: Vec<PathBuf>,
}

fn parse(args: &[String]) -> Result<Args, (u8, String)> {
    let mut a = Args { depth: "dialogue".into(), days: 2, ..Default::default() };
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
            "--all" => a.all = true,
            "--text" => a.text = true,
            "--wide" => a.wide = true,
            "--days" => a.days = val("--days")?.parse().map_err(|_| (2, "--days needs a number".to_string()))?,
            "--out" => a.out = Some(PathBuf::from(val("--out")?)),
            "--into" => a.into = Some(PathBuf::from(val("--into")?)),
            "--chatgpt" => a.chatgpt = Some(PathBuf::from(val("--chatgpt")?)),
            "--database" => a.database = Some(PathBuf::from(val("--database")?)),
            "--dir" => a.dirs.push(PathBuf::from(val("--dir")?)),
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
    redact_text(t).split_whitespace().collect::<Vec<_>>().join(" ")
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
    let apps = if files.is_empty() { vec![] } else { claude_app_records(a) };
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
        let sid = path.file_stem().map(|s| s.to_string_lossy().into_owned()).unwrap_or_default();
        let app = apps.iter().find(|(k, _)| *k == sid).map(|(_, r)| r.clone());
        let model = if model == "<synthetic>" { String::new() } else { model };
        let (atitle, aactive, amodel) = app.as_ref().map(|r| (r.title.clone(), r.active.clone(), r.model.clone())).unwrap_or_default();
        out.push(Sess {
            agent: "claude".into(),
            title: if !atitle.is_empty() { atitle } else if summary.is_empty() { title } else { summary },
            project: if project.is_empty() { parent } else { project },
            updated: if aactive.is_empty() { mtime_iso(&path) } else { aactive },
            store: path.display().to_string(),
            model: if amodel.is_empty() { model } else { amodel },
            readable: true,
            app_id: app.as_ref().map(|r| r.app_id.clone()).unwrap_or_default(),
            parent: app.as_ref().map(|r| r.parent.clone()).unwrap_or_default(),
            archived: app.as_ref().map(|r| r.archived),
            sid,
            path,
            ..Default::default()
        });
    }
    out
}

fn chosen(a: &Args) -> Vec<String> {
    if a.agents.is_empty() { RUST_AGENTS.iter().map(|s| s.to_string()).collect() } else { a.agents.clone() }
}

fn sessions_of(a: &Args) -> Result<Vec<Sess>, (u8, String)> { gather(a).map(|g| g.0) }

/// Every session of the chosen agents (all by default), newest first, and one line per store that could not be read.
fn gather(a: &Args) -> Result<(Vec<Sess>, Vec<String>), (u8, String)> {
    let mut found = vec![];
    let mut problems = vec![];
    for g in chosen(a) {
        match g.as_str() {
            "claude" => found.extend(claude_sessions(a)),
            "codex" => found.extend(codex_sessions(a)),
            "antigravity" | "agy" => found.extend(gemini_sessions(a, &g)),
            "gorilla-opencode" => found.extend(opencode_sessions(a)),
            "chatgpt" => found.extend(chatgpt_sessions(a, &mut problems)),
            "kiro" => found.extend(kiro_sessions(a)),
            "bob" => found.extend(bob_sessions(a)),
            _ => {}
        }
    }
    if !a.project.is_empty() {
        let p = a.project.to_lowercase();
        found.retain(|s| s.project.to_lowercase().contains(&p));
    }
    found.sort_by(|x, y| (&y.updated, &y.agent, &y.sid).cmp(&(&x.updated, &x.agent, &x.sid)));
    Ok((found, problems))
}

// ---------- codex: rollout JSONL under ~/.codex ----------

fn codex_base(a: &Args) -> PathBuf { env_var(a, "CODEX_HOME").map(PathBuf::from).unwrap_or_else(|| home_of(a).join(".codex")) }

/// codex_id: rollout-YYYY-MM-DDTHH-MM-SS-<uuid>.jsonl -> the uuid
fn codex_id(name: &str) -> Option<String> {
    let t = name.strip_prefix("rollout-")?.strip_suffix(".jsonl")?;
    if t.len() < 20 + 36 { return None; }
    let (stamp, rest) = t.split_at(19);
    let sb = stamp.as_bytes();
    let ok = |i: usize, c: u8| sb[i] == c;
    if !(ok(4, b'-') && ok(7, b'-') && ok(10, b'T') && ok(13, b'-') && ok(16, b'-')) { return None; }
    if !stamp.bytes().enumerate().all(|(i, c)| matches!(i, 4 | 7 | 10 | 13 | 16) || c.is_ascii_digit()) { return None; }
    let id = rest.strip_prefix('-')?;
    let groups: Vec<&str> = id.split('-').collect();
    let lens = [8, 4, 4, 4, 12];
    if groups.len() != 5 || !groups.iter().zip(lens).all(|(g, l)| g.len() == l && g.bytes().all(|c| c.is_ascii_digit() || (b'a'..=b'f').contains(&c))) { return None; }
    Some(id.to_string())
}

fn rglob(dir: &Path, want: &dyn Fn(&str) -> bool, out: &mut Vec<PathBuf>) {
    let Ok(rd) = fs::read_dir(dir) else { return };
    for e in rd.flatten() {
        let p = e.path();
        let ft = e.file_type();
        if ft.as_ref().map(|t| t.is_dir()).unwrap_or(false) { rglob(&p, want, out); }
        else if want(&e.file_name().to_string_lossy()) { out.push(p); }
    }
}

fn codex_sessions(a: &Args) -> Vec<Sess> {
    let base = codex_base(a);
    let mut titles: Vec<(String, String)> = vec![];
    if let Ok(bytes) = fs::read(base.join("session_index.jsonl")) {
        for line in String::from_utf8_lossy(&bytes).lines() {
            let Ok(r) = json::parse(line.trim()) else { continue };
            if matches!(r, Json::Obj(_)) {
                if let Some(t) = r.get("thread_name").str() { titles.push((r.get("id").text(), t.to_string())); }
            }
        }
    }
    let mut out = vec![];
    for folder in ["sessions", "archived_sessions"] {
        let mut files = vec![];
        rglob(&base.join(folder), &|n| n.starts_with("rollout-") && n.ends_with(".jsonl"), &mut files);
        files.sort();
        for path in files {
            let Some(sid) = codex_id(&path.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default()) else { continue };
            let (mut project, mut provider, mut model) = (String::new(), String::new(), String::new());
            for row in jsonl(&path, Some(HEAD)) {
                let payload = row.get("payload");
                if !matches!(payload, Json::Obj(_)) { continue; }
                if row.get("type").s() == "session_meta" {
                    project = pystr(payload.get("cwd"));
                    provider = pystr(payload.get("model_provider"));
                }
                let m = pystr(payload.get("model"));
                if !m.is_empty() { model = m; }
            }
            let title = titles.iter().rev().find(|(k, _)| *k == sid).map(|(_, t)| t.clone()).unwrap_or_default();
            out.push(Sess { agent: "codex".into(), sid, title, project, updated: mtime_iso(&path), store: path.display().to_string(),
                model, provider, readable: true, path, ..Default::default() });
        }
    }
    out
}

static EMPTY_OBJ: Json = Json::Obj(Vec::new());

fn has_key(v: &Json, k: &str) -> bool { v.keys().contains(&k) }

/// session_review.display
fn display(v: &Json) -> String {
    match v {
        Json::Str(s) => s.clone(),
        Json::Arr(a) => a.iter().map(display).collect::<Vec<_>>().join("\n\n"),
        Json::Obj(_) if v.get("text").str().is_some() => v.get("text").s().to_string(),
        o => o.pretty(),
    }
}

fn codex_messages(s: &Sess) -> Vec<Msg> {
    let mut out = vec![];
    let Ok(bytes) = fs::read(&s.path) else { return out };
    for line in bytes.split(|b| *b == b'\n') {
        let Ok(t) = std::str::from_utf8(line) else { continue };
        if t.trim().is_empty() { continue; }
        let Ok(row) = json::parse(t.trim()) else { continue };
        if row.get("type").s() != "response_item" { continue; }
        let item = row.get("payload");
        let ts = iso(row.get("timestamp"));
        let ty = item.get("type").s().to_string();
        let (role, body) = if ty == "message" {
            (item.get("role").s().to_string(), if has_key(item, "content") { display(item.get("content")) } else { String::new() })
        } else if ty != "reasoning" {
            (if has_key(item, "type") { ty } else { "item".to_string() }, display(&redact_json(item)))
        } else { continue };
        if role == "user" || role == "assistant" {
            out.push(Msg { role, text: body, kind: "text", ts });
        } else {
            let kind = if role.ends_with("call") { "tool_call" } else if role.ends_with("output") { "tool_result" } else { "other" };
            out.push(Msg { role: "tool".into(), text: body, kind, ts });
        }
    }
    out
}

fn messages_of(s: &Sess) -> Result<Vec<Msg>, (u8, String)> {
    Ok(match s.agent.as_str() {
        "claude" => jsonl(&s.path, None).iter().filter(|r| matches!(r, Json::Obj(_)) && !truthy(r.get("isMeta"))).flat_map(claude_row).collect(),
        "codex" => codex_messages(s),
        "antigravity" | "agy" => gemini_messages(s)?,
        "gorilla-opencode" => opencode_messages(s),
        "chatgpt" => chatgpt_messages(s)?,
        "kiro" => kiro_messages(s)?,
        _ => bob_messages(s),
    })
}

fn pick<'a>(found: &'a [Sess], id: &str) -> Result<&'a Sess, (u8, String)> {
    let mut hit: Vec<&Sess> = found.iter().filter(|s| s.sid == id).collect();
    if hit.is_empty() && id.chars().count() >= 6 { hit = found.iter().filter(|s| s.sid.starts_with(id)).collect(); }
    if hit.len() != 1 {
        return Err((1, format!("agent-sessions: {} sessions match '{}'; give --agent or a longer id (find lists them)", hit.len(), id)));
    }
    Ok(hit[0])
}

// ---------- output ----------

fn jq(s: &str) -> String { Json::Str(s.to_string()).dump() }

fn dumps_row(s: &Sess) -> String { dumps_row_with(s, "") }

/// Session.row(): `extra` is ", \"depth\": N" for the table (provider replaces the stored one in place).
fn dumps_row_with(s: &Sess, extra: &str) -> String {
    let prov = if extra.is_empty() { s.provider.clone() } else { provider_of(s) };
    format!("{{\"agent\": {}, \"id\": {}, \"title\": {}, \"project\": {}, \"updated\": {}, \"store\": {}, \"readable\": {}, \"app_id\": {}, \"parent\": {}, \"archived\": {}, \"model\": {}, \"provider\": {}{}}}",
        jq(&s.agent), jq(&s.sid), jq(&clean(&s.title)), jq(&s.project), jq(&s.updated), jq(&s.store), s.readable, jq(&s.app_id), jq(&s.parent),
        match s.archived { None => "null", Some(true) => "true", Some(false) => "false" }, jq(&s.model), jq(&prov), extra)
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
    let title = redact_text(&s.title);
    let mut lines: Vec<String> = vec![format!("# {}", if title.is_empty() { s.agent.clone() } else { title }), String::new(),
        format!("Session: {} / {}", s.agent, s.sid), String::new()];
    let mut count = 0;
    for m in msgs {
        if depth == "dialogue" && !(m.kind == "text" && (m.role == "user" || m.role == "assistant")) { continue; }
        let body = redact_text(&m.text);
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
    let h = home_of(a);
    match g {
        "claude" => ("Claude Code (JSONL under ~/.claude/projects)", vec![("projects", claude_root(a))]),
        "codex" => {
            let b = codex_base(a);
            ("OpenAI Codex (rollout JSONL under ~/.codex)", vec![("sessions", b.join("sessions")), ("archived", b.join("archived_sessions")), ("titles", b.join("session_index.jsonl"))])
        }
        "antigravity" => ("Antigravity IDE (transcripts under ~/.gemini/antigravity)", vec![("antigravity", h.join(".gemini").join("antigravity")), ("antigravity-ide", h.join(".gemini").join("antigravity-ide"))]),
        "agy" => ("agy, the Antigravity CLI (transcripts under ~/.gemini/antigravity-cli)", vec![("antigravity-cli", h.join(".gemini").join("antigravity-cli"))]),
        "gorilla-opencode" => (adapter_label(g), vec![("database", opencode_db(a))]),
        "chatgpt" => (adapter_label(g), chatgpt_path(a).map(|p| vec![("export", p)]).unwrap_or_default()),
        "kiro" => {
            let user = app_data(a).join("Kiro").join("User");
            (adapter_label(g), vec![("workspace-sessions", kiro_agent_root(a).join("workspace-sessions")), ("global-state", user.join("globalStorage").join("state.vscdb")),
                ("workspace-state", user.join("workspaceStorage")), ("cli", kiro_cli_root(a))])
        }
        _ => {
            let mut v = vec![("database", bob_db(a))];
            v.extend(bob_task_roots(a).into_iter().map(|r| ("tasks", r)));
            v.extend(a.dirs.iter().map(|d| ("exports", d.clone())));
            (adapter_label(g), v)
        }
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
            let names: Vec<String> = if a.agents.is_empty() { ALL_AGENTS.iter().map(|s| s.to_string()).collect() } else { a.agents.clone() };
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
        "list" | "find" => {
            let (mut found, problems) = gather(&a)?;
            if a.verb == "find" {
                let q = a.pos.first().ok_or((2, "agent-sessions find WORDS".to_string()))?.to_lowercase();
                found.retain(|s| matches(s, &q, a.text));
            }
            if a.limit > 0 { found.truncate(a.limit); }
            if a.json {
                println!("{{\"sessions\": [{}], \"problems\": [{}]}}", found.iter().map(dumps_row).collect::<Vec<_>>().join(", "), problems.iter().map(|p| jq(p)).collect::<Vec<_>>().join(", "));
            } else {
                for s in &found {
                    println!("{}\t{}\t{}\t{}\t{}", s.agent, s.sid, s.updated.chars().take(19).collect::<String>(),
                        if s.readable { "readable" } else { "native only" }, clean(&s.title));
                }
            }
            for p in &problems { eprintln!("agent-sessions: {}", p); }
            Ok(0)
        }
        "table" => table(&a),
        "read" | "export" => {
            let id = a.pos.first().ok_or((2, format!("agent-sessions {} ID", a.verb)))?;
            let found = sessions_of(&a)?;
            let s = pick(&found, id)?;
            let msgs = messages_of(s)?;
            let mut text = render(s, &msgs, &a.depth)?;
            if a.verb == "export" {
                let out = a.out.clone().ok_or((2, "agent-sessions export ID --out FILE.md".to_string()))?;
                publish(&out, &text)?;
                if a.json { println!("{{\"exported\": {}, \"agent\": {}, \"id\": {}}}", jq(&out.display().to_string()), jq(&s.agent), jq(&s.sid)); }
                else { println!("Exported {}", out.display()); }
                return Ok(0);
            }
            if a.max_chars > 0 { text = text.chars().take(a.max_chars).collect(); }
            if a.json {
                println!("{{\"agent\": {}, \"id\": {}, \"text\": {}}}", jq(&s.agent), jq(&s.sid), jq(&text));
            } else {
                println!("{}", text);
            }
            Ok(0)
        }
        "export-all" => export_all(&a),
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
        "" => Err((2, "agent-sessions agents|list|find|read|export|export-all|table|current (ga agent-sessions --help)".into())),
        v => Err((2, format!("agent-sessions {}: use agents, list, find, read, export, export-all, table or current", v))),
    }
}

// ---------- the old reader's redact_text, rule for rule (fieldkit/capture/store.py) ----------
// The old reader's markers are "[REDACTED]" and it does not touch e-mail addresses or user names; this does the
// same, so the Markdown and the JSON are equal to the old reader's, byte for byte.

const REDACTED: &str = "[REDACTED]";

fn is_word(c: char) -> bool { c.is_alphanumeric() || c == '_' }

fn run_of(t: &[char], from: usize, ok: &dyn Fn(char) -> bool) -> usize {
    let mut i = from;
    while i < t.len() && ok(t[i]) { i += 1; }
    i
}

fn starts_ci(t: &[char], i: usize, w: &str) -> Option<usize> {
    let mut j = i;
    for c in w.chars() {
        if j >= t.len() || !t[j].to_lowercase().eq(c.to_lowercase()) { return None; }
        j += 1;
    }
    Some(j)
}

fn value_at(t: &[char], q: usize) -> Option<usize> {
    let c = *t.get(q)?;
    if c == '"' || c == '\'' {
        if let Some(k) = t[q + 1..].iter().position(|x| *x == c) { return Some(q + 1 + k + 1); }
    }
    let e = run_of(t, q, &|x| !x.is_whitespace());
    if e > q { Some(e) } else { None }
}

fn tail(t: &[char], i: usize, ok: &dyn Fn(char) -> bool) -> Option<(usize, usize)> {
    // [..]+ greedy, then the value; give characters back one at a time -> (where the value starts, where it ends)
    let e = run_of(t, i, ok);
    let mut k = e;
    while k > i {
        if let Some(v) = value_at(t, k) { return Some((k, v)); }
        k -= 1;
    }
    None
}

fn arg_kw(t: &[char], i: usize, long: bool) -> Vec<usize> {
    let mut ends = vec![];
    for w in ["password", "passwd", "pwd", "token", "secret"] {
        if w == "pwd" && !long { continue; }
        if let Some(e) = starts_ci(t, i, w) { ends.push(e); }
    }
    if let Some(e) = starts_ci(t, i, "api") {
        if e < t.len() && (t[e] == '-' || t[e] == '_') { if let Some(e2) = starts_ci(t, e + 1, "key") { ends.push(e2); } }
        if let Some(e2) = starts_ci(t, e, "key") { ends.push(e2); }
    }
    if !long { return ends; }
    if let Some(e) = starts_ci(t, i, "auth") { ends.push(e); }
    if let Some(e) = starts_ci(t, i, "credential") {
        if starts_ci(t, e, "s").is_some() { ends.push(e + 1); }
        ends.push(e);
    }
    ends
}

/// One match of _SECRET_ARG at i: (end of group 1, end of the whole match).
fn arg_match(t: &[char], i: usize) -> Option<(usize, usize)> {
    let sp = |c: char| c.is_whitespace();
    let eqsp = |c: char| c == '=' || c.is_whitespace();
    // a: --?keyword[=\s]+value
    if t[i] == '-' {
        let mut starts = vec![i + 1];
        if t.get(i + 1) == Some(&'-') { starts.insert(0, i + 2); }
        for s in starts {
            for e in arg_kw(t, s, true) {
                if let Some((g, end)) = tail(t, e, &eqsp) { return Some((g, end)); }
            }
        }
    }
    // b: \b[A-Za-z_]*(password|...)[A-Za-z_]*\s*=\s*value
    if is_word(t[i]) && !(i > 0 && is_word(t[i - 1])) {
        let alpha = |c: char| c.is_ascii_alphabetic() || c == '_';
        let run_end = run_of(t, i, &alpha);
        for k in i..=run_end {
            for e in arg_kw(t, k, false) {
                let p = run_of(t, run_of(t, e, &alpha), &sp);
                if p < t.len() && t[p] == '=' {
                    let q = run_of(t, p + 1, &sp);
                    if let Some(end) = value_at(t, q) { return Some((q, end)); }
                }
            }
        }
    }
    // c: authorization:\s*(bearer|basic)\s+value
    if let Some(e) = starts_ci(t, i, "authorization:") {
        let s = run_of(t, e, &sp);
        for w in ["bearer", "basic"] {
            if let Some(e2) = starts_ci(t, s, w) {
                if let Some((g, end)) = tail(t, e2, &sp) { return Some((g, end)); }
            }
        }
    }
    // d: bearer\s+value
    if let Some(e) = starts_ci(t, i, "bearer") {
        if let Some((g, end)) = tail(t, e, &sp) { return Some((g, end)); }
    }
    None
}

fn lit(t: &[char], i: usize, w: &str) -> Option<usize> {
    let mut j = i;
    for c in w.chars() { if t.get(j) != Some(&c) { return None; } j += 1; }
    Some(j)
}

fn cls(t: &[char], i: usize, min: usize, ok: &dyn Fn(char) -> bool) -> Option<usize> {
    let e = run_of(t, i, ok);
    if e - i >= min { Some(e) } else { None }
}

/// `[A-Z ]*PRIVATE KEY-----` from i, giving the greedy class back as a regex does.
fn key_tail(t: &[char], i: usize) -> Option<usize> {
    let run = run_of(t, i, &|c| c.is_ascii_uppercase() || c == ' ');
    (i..=run).rev().find_map(|k| lit(t, k, "PRIVATE KEY-----"))
}

fn value_match(t: &[char], i: usize, n: usize) -> Option<usize> {
    let an = |c: char| c.is_ascii_alphanumeric();
    let anu = |c: char| c.is_ascii_alphanumeric() || c == '_';
    let anud = |c: char| c.is_ascii_alphanumeric() || c == '_' || c == '-';
    match n {
        0 => { let e = lit(t, i, "gh")?; if !matches!(t.get(e), Some('p' | 'o' | 'u' | 's' | 'r')) { return None; } if t.get(e + 1) != Some(&'_') { return None; } cls(t, e + 2, 20, &an) }
        1 => cls(t, lit(t, i, "github_pat_")?, 20, &anu),
        2 => cls(t, lit(t, i, "sk-")?, 16, &anud),
        3 => { let e = lit(t, i, "AKIA")?; if t.len() >= e + 16 && t[e..e + 16].iter().all(|c| c.is_ascii_uppercase() || c.is_ascii_digit()) { Some(e + 16) } else { None } }
        4 => cls(t, lit(t, i, "AIza")?, 30, &anud),
        5 => { let e = lit(t, i, "xox")?; if !matches!(t.get(e), Some('a' | 'b' | 'p' | 'r' | 's')) || t.get(e + 1) != Some(&'-') { return None; } cls(t, e + 2, 10, &|c| c.is_ascii_alphanumeric() || c == '-') }
        6 => { let e = cls(t, lit(t, i, "eyJ")?, 10, &anud)?; let e = cls(t, lit(t, e, ".")?, 10, &anud)?; Some(run_of(t, lit(t, e, ".")?, &anud)) }
        _ => {
            let e = lit(t, i, "-----BEGIN ")?;
            let e = key_tail(t, e)?;
            // lazy up to the END line, or the end of the text (not a final newline)
            for k in e..t.len() {
                if let Some(x) = lit(t, k, "-----END ") {
                    if let Some(x) = key_tail(t, x) { return Some(x); }
                }
            }
            Some(if t.last() == Some(&'\n') { t.len() - 1 } else { t.len() })
        }
    }
}

pub fn redact_text(s: &str) -> String {
    if s.is_empty() { return String::new(); }
    let mut t: Vec<char> = s.chars().collect();
    for n in 0..8 {
        let mut out: Vec<char> = Vec::with_capacity(t.len());
        let mut i = 0;
        while i < t.len() {
            match value_match(&t, i, n) {
                Some(e) if e > i => { out.extend(REDACTED.chars()); i = e; }
                _ => { out.push(t[i]); i += 1; }
            }
        }
        t = out;
    }
    let mut out: Vec<char> = Vec::with_capacity(t.len());
    let mut i = 0;
    while i < t.len() {
        match arg_match(&t, i) {
            Some((g, end)) => { out.extend(&t[i..g]); out.extend(REDACTED.chars()); i = end; }
            None => { out.push(t[i]); i += 1; }
        }
    }
    out.into_iter().collect()
}

fn secret_key(k: &str) -> bool {
    let l = k.to_lowercase();
    ["key", "token", "secret", "passw", "credential", "auth", "cookie", "private", "bearer"].iter().any(|w| l.contains(w)) || l.ends_with("pat")
}

/// capture.store.redact: by key name, by value shape.
fn redact_json(v: &Json) -> Json {
    match v {
        Json::Obj(o) => Json::Obj(o.iter().map(|(k, x)| (k.clone(), match x {
            Json::Str(s) if !s.is_empty() && secret_key(k) => Json::Str(REDACTED.into()),
            _ => redact_json(x),
        })).collect()),
        Json::Arr(a) => Json::Arr(a.iter().map(redact_json).collect()),
        Json::Str(s) => Json::Str(redact_text(s)),
        o => o.clone(),
    }
}

// ---------- local time (datetime.astimezone().strftime, std only) ----------

#[cfg(windows)]
fn local_offset(utc_secs: i64) -> i64 {
    #[repr(C)]
    #[derive(Default, Clone, Copy)]
    struct St { y: u16, mo: u16, dow: u16, d: u16, h: u16, mi: u16, s: u16, ms: u16 }
    extern "system" {
        fn SystemTimeToTzSpecificLocalTime(tz: *const u8, utc: *const St, local: *mut St) -> i32;
    }
    let (y, mo, d) = civil(utc_secs.div_euclid(86400));
    let r = utc_secs.rem_euclid(86400);
    let u = St { y: y as u16, mo: mo as u16, d: d as u16, h: (r / 3600) as u16, mi: (r % 3600 / 60) as u16, s: (r % 60) as u16, ..Default::default() };
    let mut l = St::default();
    if unsafe { SystemTimeToTzSpecificLocalTime(std::ptr::null(), &u, &mut l) } == 0 { return 0; }
    let ls = days_from(l.y as i64, l.mo as u32, l.d as u32) * 86400 + l.h as i64 * 3600 + l.mi as i64 * 60 + l.s as i64;
    ls - utc_secs
}

#[cfg(not(windows))]
fn local_offset(utc_secs: i64) -> i64 {
    // TZif (RFC 8536) version 1 block of /etc/localtime or $TZ under /usr/share/zoneinfo; UTC when unreadable.
    let path = match std::env::var("TZ") {
        Ok(z) if !z.is_empty() && z != "UTC" && !z.starts_with(':') || false => PathBuf::from("/usr/share/zoneinfo").join(z.trim_start_matches(':')),
        _ => PathBuf::from("/etc/localtime"),
    };
    let Ok(b) = fs::read(&path) else { return 0 };
    if b.len() < 44 || &b[..4] != b"TZif" { return 0; }
    let n = |i: usize| u32::from_be_bytes([b[20 + i * 4], b[21 + i * 4], b[22 + i * 4], b[23 + i * 4]]) as usize;
    let (isut, isstd, leap, time, typ, chars) = (n(0), n(1), n(2), n(3), n(4), n(5));
    let _ = (isut, isstd, leap, chars);
    let mut p = 44;
    let times: Vec<i64> = (0..time).map(|k| i32::from_be_bytes([b[p + 4 * k], b[p + 4 * k + 1], b[p + 4 * k + 2], b[p + 4 * k + 3]]) as i64).collect();
    p += 4 * time;
    let idx: Vec<usize> = b[p..p + time].iter().map(|x| *x as usize).collect();
    p += time;
    let off = |k: usize| i32::from_be_bytes([b[p + 6 * k], b[p + 6 * k + 1], b[p + 6 * k + 2], b[p + 6 * k + 3]]) as i64;
    if typ == 0 { return 0; }
    let pos = times.iter().rposition(|t| *t <= utc_secs);
    match pos { Some(k) => off(idx[k]), None => off(0) }
}

fn local_time(value: &str) -> String {
    let Some(utc) = iso_text(value.trim()).and_then(|s| parse_utc_secs(&s)) else { return "-".into() };
    let t = utc + local_offset(utc);
    let (y, mo, d) = civil(t.div_euclid(86400));
    let r = t.rem_euclid(86400);
    format!("{:04}-{:02}-{:02} {:02}:{:02}", y, mo, d, r / 3600, r % 3600 / 60)
}

/// Seconds since 1970 of an ISO text that iso_utc made (always "...+00:00").
fn parse_utc_secs(s: &str) -> Option<i64> {
    let n = |a: usize, l: usize| s.get(a..a + l)?.parse::<i64>().ok();
    Some(days_from(n(0, 4)?, n(5, 2)? as u32, n(8, 2)? as u32) * 86400 + n(11, 2)? * 3600 + n(14, 2)? * 60 + n(17, 2)?)
}

// ---------- the agent apps' own records (fieldkit/agentsessions/current.yaml `apps`, `providers`) ----------

const APP_CLAUDE_WIN: &[&str] = &[
    "{localappdata}/Claude-Data/*/claude-code-sessions/*/*/*.json",
    "{localappdata}/Packages/Claude_*/LocalCache/Roaming/Claude/claude-code-sessions/*/*/*.json",
    "{appdata}/Claude/claude-code-sessions/*/*/*.json",
];
const APP_CLAUDE_MAC: &[&str] = &["{home}/Library/Application Support/Claude/claude-code-sessions/*/*/*.json"];
const APP_CLAUDE_LINUX: &[&str] = &["{home}/.config/Claude/claude-code-sessions/*/*/*.json"];
const PROVIDERS: &[(&str, &[&str], &str)] = &[
    // (provider, name starts with one of, or contains: see provider_of)
    ("Anthropic", &["claude", "anthropic"], "p"),
    ("OpenAI", &["gpt", "codex", "chatgpt", "openai"], "p"),
    ("Google", &["gemini", "models/gemini", "google"], "p"),
    ("xAI", &["grok", "xai"], "p"),
    ("Mistral", &["mistral", "codestral", "devstral", "magistral"], "p"),
    ("DeepSeek", &["deepseek"], "p"),
    ("Local model", &["qwen", "llama", "gemma", "phi", "lmstudio", "ollama", "gguf", "local"], "c"),
];

fn provider_of(s: &Sess) -> String {
    if !s.provider.is_empty() {
        return match s.provider.to_lowercase().as_str() { "openai" => "OpenAI".into(), "anthropic" => "Anthropic".into(), "google" => "Google".into(), _ => s.provider.clone() };
    }
    let m = s.model.to_lowercase();
    if !m.is_empty() {
        for (prov, words, how) in PROVIDERS {
            let hit = if *how == "c" { words.iter().any(|w| m.contains(w)) }
                else { words.iter().any(|w| m.starts_with(w)) || (*prov == "OpenAI" && m.len() >= 2 && m.starts_with('o') && m.as_bytes()[1].is_ascii_digit()) };
            if hit { return prov.to_string(); }
        }
    }
    "unknown provider".into()
}

/// glob with `*` inside a path segment, sorted per folder; '/' only.
fn glob(pattern: &str) -> Vec<PathBuf> {
    let parts: Vec<&str> = pattern.split('/').collect();
    let mut cur: Vec<PathBuf> = vec![PathBuf::from(if parts[0].is_empty() { "/" } else { parts[0] })];
    let start = if parts[0].len() == 2 && parts[0].ends_with(':') { cur = vec![PathBuf::from(format!("{}/", parts[0]))]; 1 } else { 1 };
    for part in &parts[start..] {
        let mut next = vec![];
        for base in &cur {
            if !part.contains('*') {
                let p = base.join(part);
                if p.exists() { next.push(p); }
                continue;
            }
            let Ok(rd) = fs::read_dir(base) else { continue };
            let mut names: Vec<String> = rd.flatten().map(|e| e.file_name().to_string_lossy().into_owned()).collect();
            names.sort();
            for n in names { if wild(part, &n) { next.push(base.join(n)); } }
        }
        cur = next;
    }
    cur
}

fn wild(pat: &str, name: &str) -> bool {
    let (p, n): (Vec<char>, Vec<char>) = (pat.chars().collect(), name.chars().collect());
    fn go(p: &[char], n: &[char]) -> bool {
        match p.first() {
            None => n.is_empty(),
            Some('*') => (0..=n.len()).any(|k| go(&p[1..], &n[k..])),
            Some(c) => n.first() == Some(c) && go(&p[1..], &n[1..]),
        }
    }
    go(&p, &n)
}

#[derive(Default, Clone)]
struct AppRec { app_id: String, title: String, archived: bool, parent: String, active: String, model: String }

fn slash(p: &Path) -> String { p.display().to_string().replace('\\', "/") }

fn env_var(a: &Args, k: &str) -> Option<String> {
    // `--home` drops the variables that point at the real home (as the old reader does), but not LOCALAPPDATA
    if a.home.is_some() && matches!(k, "CODEX_HOME" | "CLAUDE_CONFIG_DIR" | "APPDATA" | "XDG_CONFIG_HOME" | "XDG_DATA_HOME") { return None; }
    std::env::var(k).ok().filter(|v| !v.is_empty())
}

fn home_of(a: &Args) -> PathBuf { a.home.clone().unwrap_or_else(home) }

/// ctx.app_data(): where VS Code style apps keep their User/ folder.
fn app_data(a: &Args) -> PathBuf {
    let h = home_of(a);
    if cfg!(windows) { env_var(a, "APPDATA").map(PathBuf::from).unwrap_or_else(|| h.join("AppData").join("Roaming")) }
    else if cfg!(target_os = "macos") { h.join("Library").join("Application Support") }
    else { env_var(a, "XDG_CONFIG_HOME").map(PathBuf::from).unwrap_or_else(|| h.join(".config")) }
}

fn dig<'a>(v: &'a Json, dotted: &str) -> &'a Json { if dotted.is_empty() { &Json::Null } else { v.at(dotted) } }

fn pystr(v: &Json) -> String { match v { Json::Null => String::new(), o if !truthy(o) => String::new(), o => o.text() } }

fn claude_app_records(a: &Args) -> Vec<(String, AppRec)> {
    let h = home_of(a);
    let fill = |p: &str| p.replace("{home}", &slash(&h)).replace("{appdata}", &slash(&app_data(a)))
        .replace("{localappdata}", &env_var(a, "LOCALAPPDATA").map(|v| v.replace('\\', "/")).unwrap_or_else(|| slash(&h.join("AppData").join("Local"))));
    let pats = if cfg!(windows) { APP_CLAUDE_WIN } else if cfg!(target_os = "macos") { APP_CLAUDE_MAC } else { APP_CLAUDE_LINUX };
    let mut found: Vec<(String, AppRec)> = vec![];
    for pat in pats {
        for f in glob(&fill(pat)) {
            let Ok(text) = fs::read_to_string(&f) else { continue };
            let Ok(d) = json::parse(text.trim_start_matches('\u{feff}')) else { continue };
            if !matches!(d, Json::Obj(_)) || !truthy(d.get("cliSessionId")) { continue; }
            let key = d.get("cliSessionId").text();
            if found.iter().any(|(k, _)| *k == key) { continue; }
            let parent = if truthy(dig(&d, "lineageDetached")) { String::new() } else { pystr(dig(&d, "spawnedFrom.sessionId")) };
            found.push((key, AppRec { app_id: pystr(dig(&d, "sessionId")), title: pystr(dig(&d, "title")), archived: truthy(dig(&d, "isArchived")),
                parent, active: iso(dig(&d, "lastActivityAt")), model: pystr(dig(&d, "model")) }));
        }
    }
    found
}

// ---------- find, table, export, export-all ----------

fn matches(s: &Sess, q: &str, text: bool) -> bool {
    if format!("{} {} {}", s.sid, s.title, s.project).to_lowercase().contains(q) { return true; }
    if text && s.readable {
        return messages_of(s).map(|m| m.iter().any(|x| x.text.to_lowercase().contains(q))).unwrap_or(false);
    }
    false
}

fn publish(path: &Path, content: &str) -> Result<(), (u8, String)> {
    if path.extension().map(|e| e.to_string_lossy().to_lowercase()) != Some("md".into()) {
        return Err((1, "agent-sessions: output must be a new .md file".into()));
    }
    use std::io::Write;
    let mut f = fs::OpenOptions::new().write(true).create_new(true).open(path).map_err(|e| (1, format!("agent-sessions: {}: {}", e, path.display())))?;
    f.write_all(content.as_bytes()).map_err(|e| (1, format!("agent-sessions: {}", e)))
}

fn safe(t: &str, limit: usize) -> String {
    let mut out = String::new();
    let mut gap = false;
    for c in t.chars() {
        if c.is_ascii_alphanumeric() || c == '.' || c == '_' || c == '-' { out.push(c); gap = false; }
        else if !gap { out.push('_'); gap = true; }
    }
    let cut: String = out.chars().take(limit).collect();
    if cut.is_empty() { "x".into() } else { cut }
}

fn export_all(a: &Args) -> Result<u8, (u8, String)> {
    let into = a.into.clone().ok_or((2, "agent-sessions export-all --into DIR".to_string()))?;
    let (found, problems) = gather(a)?;
    fs::create_dir_all(&into).map_err(|e| (1, format!("agent-sessions: {}", e)))?;
    let mut manifest = vec![];
    let mut ok = 0;
    for s in &found {
        let mut row = json::parse(&dumps_row(s)).unwrap_or(Json::Null);
        let mut put = |k: &str, v: String| if let Json::Obj(o) = &mut row { o.push((k.to_string(), Json::Str(v))); };
        match messages_of(s).and_then(|m| render(s, &m, &a.depth)) {
            Ok(text) => {
                let name = format!("{}__{}__{}.md", s.agent, safe(&s.sid, 48), safe(&s.title, 40));
                match publish(&into.join(&name), &text) {
                    Ok(()) => { put("file", name); put("sha256", crate::run::sha256(text.as_bytes())); ok += 1; }
                    Err((_, m)) if m.contains("exists") || m.contains("Exists") || m.contains("(os error 80)") || m.contains("(os error 183)") => put("error", "file exists, not overwritten".into()),
                    Err((_, m)) => put("error", m.trim_start_matches("agent-sessions: ").to_string()),
                }
            }
            Err((_, m)) => put("error", m.trim_start_matches("agent-sessions: ").to_string()),
        }
        manifest.push(row);
    }
    let doc = Json::Obj(vec![("sessions".into(), Json::Arr(manifest.clone())), ("problems".into(), Json::Arr(problems.iter().map(|p| Json::Str(p.clone())).collect()))]);
    fs::write(into.join("manifest.json"), doc.pretty()).map_err(|e| (1, format!("agent-sessions: {}", e)))?;
    if a.json { println!("{{\"exported\": {}, \"total\": {}, \"into\": {}}}", ok, manifest.len(), jq(&into.display().to_string())); }
    else { println!("Exported {} of {} sessions to {}", ok, manifest.len(), into.display()); }
    Ok(0)
}

fn layout_rows(found: &[Sess], all: bool, days: i64) -> Vec<(usize, usize)> {
    let now = std::time::SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default();
    let cutoff = iso_utc(now.as_secs() as i64 - days * 86400, now.subsec_micros());
    let keep: Vec<usize> = (0..found.len()).filter(|&i| all || match found[i].archived { Some(x) => !x, None => found[i].updated >= cutoff }).collect();
    let mut by_key: std::collections::HashMap<&str, usize> = std::collections::HashMap::new();
    for &i in &keep {
        let s = &found[i];
        by_key.insert(if s.app_id.is_empty() { &s.sid } else { &s.app_id }, i);
        by_key.insert(&s.sid, i);
    }
    let mut children: std::collections::HashMap<usize, Vec<usize>> = std::collections::HashMap::new();
    let mut roots = vec![];
    for &i in &keep {
        let parent = if found[i].parent.is_empty() { None } else { by_key.get(found[i].parent.as_str()).copied() };
        match parent { Some(p) if p != i => children.entry(p).or_default().push(i), _ => roots.push(i) }
    }
    let mut out = vec![];
    let mut seen = std::collections::HashSet::new();
    fn walk(i: usize, d: usize, children: &std::collections::HashMap<usize, Vec<usize>>, seen: &mut std::collections::HashSet<usize>, out: &mut Vec<(usize, usize)>) {
        if !seen.insert(i) { return; }
        out.push((d, i));
        for &c in children.get(&i).map(|v| v.as_slice()).unwrap_or(&[]) { walk(c, d + 1, children, seen, out); }
    }
    for i in roots { walk(i, 0, &children, &mut seen, &mut out); }
    out
}

fn adapter_label(g: &str) -> &'static str {
    match g {
        "claude" => "Claude Code (JSONL under ~/.claude/projects)",
        "codex" => "OpenAI Codex (rollout JSONL under ~/.codex)",
        "antigravity" => "Antigravity IDE (transcripts under ~/.gemini/antigravity)",
        "agy" => "agy, the Antigravity CLI (transcripts under ~/.gemini/antigravity-cli)",
        "gorilla-opencode" => "Gorilla OpenCode (SQLite gorilla-opencode.db)",
        "chatgpt" => "ChatGPT data export (ZIP or conversations.json you downloaded)",
        "kiro" => "Kiro IDE and CLI (workspace-sessions JSON, state.vscdb, ~/.kiro)",
        _ => "IBM Bob (bob.db, task folders, exported bob-tasks-*.json, state.vscdb)",
    }
}

fn table(a: &Args) -> Result<u8, (u8, String)> {
    let (found, problems) = gather(a)?;
    let mut rows = layout_rows(&found, a.all, a.days);
    if a.limit > 0 {
        let tops: Vec<usize> = rows.iter().enumerate().filter(|(_, (d, _))| *d == 0).map(|(k, _)| k).collect();
        if tops.len() > a.limit { rows.truncate(tops[a.limit]); }
    }
    let ids: Vec<&str> = rows.iter().map(|(_, i)| if found[*i].app_id.is_empty() { found[*i].sid.as_str() } else { found[*i].app_id.as_str() }).collect();
    let width = ids.iter().map(|x| x.chars().count()).chain([2]).max().unwrap_or(2);
    let mwidth = rows.iter().map(|(_, i)| if found[*i].model.is_empty() { 1 } else { found[*i].model.chars().count() }).chain([5]).max().unwrap_or(5);
    // agent -> [(provider, [(depth, index, id)])] in first-seen order
    let mut by_agent: Vec<(String, Vec<(String, Vec<(usize, usize, &str)>)>)> = vec![];
    let mut cur: Option<(String, String)> = None;
    for ((d, i), id) in rows.iter().zip(&ids) {
        if *d == 0 { cur = Some((found[*i].agent.clone(), provider_of(&found[*i]))); }
        let Some((ag, pv)) = &cur else { continue };
        let ai = match by_agent.iter().position(|(n, _)| n == ag) { Some(k) => k, None => { by_agent.push((ag.clone(), vec![])); by_agent.len() - 1 } };
        let pi = match by_agent[ai].1.iter().position(|(n, _)| n == pv) { Some(k) => k, None => { by_agent[ai].1.push((pv.clone(), vec![])); by_agent[ai].1.len() - 1 } };
        by_agent[ai].1[pi].1.push((*d, *i, id));
    }
    let mut lines: Vec<String> = vec![];
    for name in ALL_AGENTS {
        let Some((_, providers)) = by_agent.iter().find(|(n, _)| n == name) else { continue };
        let every: Vec<&(usize, usize, &str)> = providers.iter().flat_map(|(_, g)| g.iter()).collect();
        let tops = every.iter().filter(|r| r.0 == 0).count();
        let label = adapter_label(name).split(" (").next().unwrap_or("").to_string();
        let head = format!("== {} ({}): {} session(s), {} started by another ", label, name, tops, every.len() - tops);
        lines.push(String::new());
        lines.push(format!("{}{}", head, "=".repeat(std::cmp::max(3, 100usize.saturating_sub(head.chars().count())))));
        let mut order: Vec<&(String, Vec<(usize, usize, &str)>)> = providers.iter().collect();
        order.sort_by_key(|(p, _)| (p == "unknown provider", p.to_lowercase()));
        for (provider, group) in order {
            lines.push(format!("  -- {}: {} session(s)", provider, group.iter().filter(|r| r.0 == 0).count()));
            lines.push(format!("  {:w$}  {:16}  {:m$}  TITLE", "ID", "LAST ACTIVE", "MODEL", w = width, m = mwidth));
            for (depth, i, id) in group {
                let s = &found[*i];
                let mut title = clean(&s.title).trim_start_matches(|c| c == '#' || c == ' ').to_string();
                if title.is_empty() { title = "(no title)".into(); }
                if *depth > 0 { title = format!("{}└ {}", "  ".repeat(depth - 1), title); }
                if !a.wide && title.chars().count() > 70 { title = format!("{}…", title.chars().take(69).collect::<String>()); }
                let mark = if s.archived == Some(true) { "  (archived)" } else { "" };
                lines.push(format!("  {:w$}  {:16}  {:m$}  {}{}", id, local_time(&s.updated), if s.model.is_empty() { "-" } else { &s.model }, title, mark, w = width, m = mwidth));
            }
        }
    }
    let quiet: Vec<String> = if a.agents.is_empty() { ALL_AGENTS.iter().map(|s| s.to_string()).collect::<Vec<_>>() } else { a.agents.clone() }
        .into_iter().filter(|n| !by_agent.iter().any(|(m, _)| m == n)).collect();
    if rows.is_empty() {
        lines = vec![format!("No open session found.{}", if a.all { "" } else { " NEXT: fk sessions --all" })];
    } else {
        lines.push(String::new());
        if !quiet.is_empty() { lines.push(format!("No open sessions: {}.", quiet.join(", "))); }
        lines.push(format!("{} session(s) in {} agent(s). Open = not archived in the agent's app, else active in the last {} day(s); --all shows every session.",
            rows.iter().filter(|(d, _)| *d == 0).count(), by_agent.len(), a.days));
    }
    if a.json {
        let items: Vec<String> = rows.iter().map(|(d, i)| dumps_row_with(&found[*i], &format!(", \"depth\": {}", d))).collect();
        println!("{{\"sessions\": [{}], \"problems\": [{}]}}", items.join(", "), problems.iter().map(|p| jq(p)).collect::<Vec<_>>().join(", "));
    } else {
        for l in &lines { println!("{}", l); }
    }
    for p in &problems { eprintln!("agent-sessions: {}", p); }
    Ok(0)
}

// ---------- shared readers: protobuf strings, state.vscdb, history shapes ----------

use crate::sqlite::{Db, Val};
use std::collections::HashMap;

fn val_json(v: &Val) -> Json {
    match v { Val::Null => Json::Null, Val::Int(i) => Json::Num(*i as f64), Val::Real(f) => Json::Num(*f), Val::Text(s) => Json::Str(s.clone()), Val::Blob(b) => Json::Str(String::from_utf8_lossy(b).into_owned()) }
}

type Row = HashMap<String, Val>;

/// Rows of a table as column-name maps (a read of the file and its -wal; never written). [] when unreadable.
fn table_rows(path: &Path, table: &str) -> Vec<Row> {
    let Ok(db) = Db::open(path) else { return vec![] };
    let Some(t) = db.table(table) else { return vec![] };
    db.select(&t, usize::MAX)
}

fn table_cols(path: &Path, table: &str) -> Vec<String> {
    Db::open(path).ok().and_then(|d| d.table(table)).map(|t| t.cols).unwrap_or_default()
}

/// Length-delimited fields `number` of one protobuf message; stops at anything it cannot read.
fn pb_strings(data: &[u8], number: u64) -> Vec<Vec<u8>> {
    let mut out = vec![];
    let mut i = 0usize;
    fn varint(data: &[u8], i: &mut usize) -> Option<u64> {
        let (mut v, mut shift) = (0u64, 0u32);
        loop {
            let b = *data.get(*i)?;
            *i += 1;
            v |= ((b & 127) as u64).checked_shl(shift).unwrap_or(0);
            shift += 7;
            if b < 128 { return Some(v); }
        }
    }
    while i < data.len() {
        let Some(tag) = varint(data, &mut i) else { return out };
        match tag & 7 {
            2 => {
                let Some(size) = varint(data, &mut i) else { return out };
                let size = size as usize;
                if tag >> 3 == number { out.push(data.get(i..i.saturating_add(size).min(data.len())).unwrap_or(&[]).to_vec()); }
                i = i.saturating_add(size);
            }
            0 => { if varint(data, &mut i).is_none() { return out; } }
            1 => i += 8,
            5 => i += 4,
            _ => return out,
        }
    }
    out
}

fn unquote(s: &str) -> String {
    let b = s.as_bytes();
    let mut out = Vec::with_capacity(b.len());
    let mut i = 0;
    while i < b.len() {
        if b[i] == b'%' && i + 2 < b.len() + 0 + 1 && s.is_char_boundary(i + 1) && s.is_char_boundary((i + 3).min(s.len())) && i + 3 <= s.len() {
            if let Ok(v) = u8::from_str_radix(&s[i + 1..i + 3], 16) { out.push(v); i += 3; continue; }
        }
        out.push(b[i]);
        i += 1;
    }
    String::from_utf8_lossy(&out).into_owned()
}

/// The local path in a file:// URI, else "".
fn file_uri(data: &[u8]) -> String {
    let text = String::from_utf8_lossy(data).into_owned();
    let Some(rest) = text.strip_prefix("file://") else { return String::new() };
    let path = rest.find('/').map(|k| &rest[k..]).unwrap_or("");
    let path = path.split(|c| c == '?' || c == '#').next().unwrap_or("");
    let local = unquote(path);
    let lb = local.as_bytes();
    if lb.len() >= 3 && lb[0] == b'/' && lb[1].is_ascii_alphabetic() && lb[2] == b':' { local[1..].to_string() } else { local }
}

fn utf8l(b: &[u8]) -> String { String::from_utf8_lossy(b).into_owned() }

fn is_history(v: &Json) -> bool {
    match v {
        Json::Arr(a) => !a.is_empty() && a.iter().all(|i| matches!(i, Json::Obj(_)) && (has_key(i, "role") || has_key(i, "message") || has_key(i, "request"))),
        _ => false,
    }
}

fn pystr_or(v: Option<&Json>, default: &str) -> String { match v { Some(x) => x.text(), None => default.to_string() } }

/// core._vscdb_histories -> (id, title, history)
fn vscdb_histories(key: &str, data: &Json) -> Vec<(String, String, Json)> {
    let mut out = vec![];
    if is_history(data) {
        out.push((key.to_string(), key.to_string(), data.clone()));
    } else if let Json::Obj(items) = data {
        for name in ["history", "messages", "entries"] {
            if is_history(data.get(name)) {
                out.push((pystr_or(first(data, &["sessionId", "id"]), key), pystr_or(first(data, &["title", "name"]), ""), data.get(name).clone()));
                return out;
            }
        }
        for (name, value) in items {
            if matches!(value, Json::Obj(_)) { out.extend(vscdb_histories(&format!("{}/{}", key, name), value)); }
            else if is_history(value) { out.push((format!("{}/{}", key, name), name.clone(), value.clone())); }
        }
    } else if let Json::Arr(items) = data {
        for (k, item) in items.iter().enumerate() {
            if matches!(item, Json::Obj(_)) { out.extend(vscdb_histories(&format!("{}[{}]", key, k), item)); }
        }
    }
    out
}

fn chatlike(k: &str) -> bool {
    let l = k.to_lowercase();
    ["chat", "session", "conversation", "history", "task", "thread"].iter().any(|w| l.contains(w))
}

fn vscdb_sessions(db: &Path, agent: &str) -> Vec<Sess> {
    let mut out = vec![];
    for row in table_rows(db, "ItemTable") {
        let Some(Val::Text(key)) = row.get("key") else { continue };
        if !chatlike(key) { continue; }
        let Some(v) = row.get("value") else { continue };
        let text = match v { Val::Text(s) => s.clone(), Val::Blob(b) => utf8l(b), _ => continue };
        let Ok(data) = json::parse(&text) else { continue };
        for (sid, title, _) in vscdb_histories(key, &data) {
            let mut s = mk(agent, sid, title, String::new(), mtime_iso(db), db, "vscdb");
            s.aux = key.clone();
            out.push(s);
        }
    }
    out
}

fn vscdb_messages(s: &Sess) -> Vec<Msg> {
    for row in table_rows(&s.path, "ItemTable") {
        if row.get("key").map(|k| k.text()) != Some(s.aux.clone()) { continue; }
        let Some(v) = row.get("value") else { continue };
        let text = match v { Val::Text(t) => t.clone(), Val::Blob(b) => utf8l(b), _ => continue };
        let Ok(data) = json::parse(&text) else { return vec![] };
        for (sid, _, h) in vscdb_histories(&s.aux, &data) {
            if sid == s.sid { return history_messages(&h); }
        }
        return vec![];
    }
    vec![]
}

fn entry_pairs(entry: &Json) -> Vec<(String, Json)> {
    if !matches!(entry, Json::Obj(_)) { return vec![("unknown".into(), entry.clone())]; }
    let role_of = |v: &Json| if has_key(v, "role") { v.get("role").text() } else { "unknown".to_string() };
    let content_of = |v: &Json| if has_key(v, "content") { v.get("content").clone() } else { Json::Str(String::new()) };
    if matches!(entry.get("message"), Json::Obj(_)) {
        let m = entry.get("message");
        return vec![(role_of(m), content_of(m))];
    }
    if has_key(entry, "role") { return vec![(role_of(entry), content_of(entry))]; }
    let ty = entry.get("type").s();
    if ty == "say" || ty == "ask" { return vec![(if ty == "say" { "assistant" } else { "user" }.into(), entry.clone())]; }
    let mut pairs = vec![];
    for (side, role) in [("request", "user"), ("response", "assistant")] {
        let part = entry.get(side);
        if !part.is_null() {
            pairs.push((role.to_string(), if matches!(part, Json::Obj(_)) { if has_key(part, "content") { part.get("content").clone() } else { part.clone() } } else { part.clone() }));
        }
    }
    if pairs.is_empty() { vec![("unknown".into(), entry.clone())] } else { pairs }
}

fn history_messages(h: &Json) -> Vec<Msg> {
    let mut out = vec![];
    for entry in h.arr() {
        for (role, content) in entry_pairs(entry) { out.extend(block_messages(&role, &content, "")); }
    }
    out
}

fn load_json(p: &Path) -> Json {
    fs::read_to_string(p).ok().and_then(|t| json::parse(t.trim_start_matches('\u{feff}')).ok()).unwrap_or(Json::Null)
}

fn dir_entries(dir: &Path) -> Vec<PathBuf> {
    let mut v: Vec<PathBuf> = fs::read_dir(dir).map(|rd| rd.flatten().map(|e| e.path()).collect()).unwrap_or_default();
    v.sort();
    v
}

fn name_of(p: &Path) -> String { p.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default() }
fn stem_of(p: &Path) -> String { p.file_stem().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default() }
fn ext_of(p: &Path) -> String { p.extension().map(|n| format!(".{}", n.to_string_lossy())).unwrap_or_default() }

fn mk(agent: &str, sid: String, title: String, project: String, updated: String, store: &Path, kind: &str) -> Sess {
    Sess { agent: agent.into(), sid, title, project, updated, store: store.display().to_string(), readable: true, kind: kind.into(), path: store.to_path_buf(), ..Default::default() }
}

// ---------- Antigravity IDE and agy ----------

fn gemini_stores(a: &Args) -> Vec<(&'static str, PathBuf)> {
    let g = home_of(a).join(".gemini");
    vec![("antigravity", g.join("antigravity")), ("antigravity", g.join("antigravity-ide")), ("agy", g.join("antigravity-cli"))]
}

fn db_workspace(path: &Path) -> String {
    for row in table_rows(path, "trajectory_metadata_blob") {
        if row.get("id").map(|v| v.text()).as_deref() != Some("main") { continue; }
        let data = row.get("data").map(|v| v.bytes()).unwrap_or_default();
        for w in pb_strings(&data, 1) {
            for u in pb_strings(&w, 1) {
                let l = file_uri(&u);
                if !l.is_empty() { return l; }
            }
        }
        return String::new();
    }
    String::new()
}

fn gemini_sessions(a: &Args, source: &str) -> Vec<Sess> {
    use std::collections::BTreeMap;
    let mut transcripts: HashMap<(String, String), (usize, PathBuf)> = HashMap::new();
    let mut inventory: BTreeMap<(String, String), PathBuf> = BTreeMap::new();
    let mut titles: HashMap<(String, String), (String, String)> = HashMap::new();
    for (src, root) in gemini_stores(a) {
        for idx in dir_entries(&root).into_iter().filter(|p| name_of(p).ends_with("_summaries_proto.pb")) {
            let Ok(data) = fs::read(&idx) else { continue };
            for entry in pb_strings(&data, 1) {
                let sid = utf8l(&pb_strings(&entry, 1).into_iter().next().unwrap_or_default());
                for value in pb_strings(&entry, 2) {
                    let title = utf8l(&pb_strings(&value, 1).into_iter().next().unwrap_or_default());
                    let uri = pb_strings(&value, 9).iter().flat_map(|w| pb_strings(w, 1)).map(|u| file_uri(&u)).find(|u| !u.is_empty()).unwrap_or_default();
                    if !sid.is_empty() { titles.insert((src.to_string(), sid.clone()), (title, uri)); }
                }
            }
        }
        for brain in dir_entries(&root.join("brain")) {
            let logs = brain.join(".system_generated").join("logs");
            let cands = [logs.join("transcript_full.jsonl"), logs.join("transcript.jsonl"), brain.join("transcript_full.jsonl"), brain.join("transcript.jsonl")];
            for (rank, p) in cands.iter().enumerate() {
                if fs::metadata(p).map(|m| m.is_file() && m.len() > 0).unwrap_or(false) {
                    let key = (src.to_string(), name_of(&brain));
                    if transcripts.get(&key).map(|(r, _)| rank < *r).unwrap_or(true) { transcripts.insert(key, (rank, p.clone())); }
                    break;
                }
            }
        }
        for f in dir_entries(&root.join("conversations")) {
            if matches!(ext_of(&f).as_str(), ".db" | ".pb") { inventory.entry((src.to_string(), stem_of(&f))).or_insert(f); }
        }
    }
    let mut keys: Vec<(String, String)> = inventory.keys().cloned().chain(transcripts.keys().cloned()).collect();
    keys.sort();
    keys.dedup();
    let mut out = vec![];
    for (src, sid) in keys {
        if src != source { continue; }
        let m = transcripts.get(&(src.clone(), sid.clone()));
        let db = inventory.get(&(src.clone(), sid.clone()));
        #[allow(clippy::redundant_clone)] // clippy is wrong here: sid goes into the row below
        let (mut title, mut workspace) = titles.get(&(src.clone(), sid.clone())).cloned().unwrap_or_default();
        if let Some(d) = db {
            if ext_of(d) == ".db" { let w = db_workspace(d); if !w.is_empty() { workspace = w; } }
        }
        let path = m.map(|(_, p)| p.clone()).or_else(|| db.cloned()).unwrap_or_default();
        let available = m.is_some();
        if title.is_empty() && available {
            for row in jsonl(&path, Some(HEAD)) {
                if row.get("type").s() == "USER_INPUT" {
                    title = title_from(&text_of(first(&row, &["content", "text", "message"]).unwrap_or(&Json::Str(String::new()))));
                    break;
                }
            }
        }
        let mut s = mk(source, sid, title, workspace, mtime_iso(&path), &path, "file");
        s.readable = available;
        out.push(s);
    }
    out
}

fn gemini_messages(s: &Sess) -> Result<Vec<Msg>, (u8, String)> {
    if !s.readable { return Err((1, "agent-sessions: native conversation found, but no readable transcript is present".into())); }
    let mut out = vec![];
    let Ok(bytes) = fs::read(&s.path) else { return Ok(out) };
    for line in bytes.split(|b| *b == b'\n') {
        let Ok(t) = std::str::from_utf8(line) else { continue };
        if t.trim().is_empty() { continue; }
        let Ok(row) = json::parse(t.trim()) else { continue };
        let kind = if has_key(&row, "type") { row.get("type").text() } else { "step".to_string() };
        let body = ["response", "content", "text", "message", "tool_calls", "tool_result", "output"].iter()
            .filter(|k| truthy(row.get(k))).map(|k| display(&redact_json(row.get(k)))).collect::<Vec<_>>().join("\n\n");
        if body.is_empty() { continue; }
        let ts = iso(row.get("created_at"));
        out.push(match kind.as_str() {
            "USER_INPUT" => Msg { role: "user".into(), text: body, kind: "text", ts },
            "PLANNER_RESPONSE" => Msg { role: "assistant".into(), text: body, kind: "text", ts },
            k => Msg { role: "tool".into(), text: format!("{}\n{}", k, body), kind: "other", ts },
        });
    }
    Ok(out)
}

// ---------- Gorilla OpenCode (SQLite) ----------

fn opencode_db(a: &Args) -> PathBuf {
    if let Some(d) = &a.database { return d.clone(); }
    let h = home_of(a);
    let share = h.join(".local").join("share");
    let norm = |p: &Path| p.display().to_string().replace('\\', "/").trim_end_matches('/').to_string();
    let lower = |s: String| if cfg!(windows) { s.to_lowercase() } else { s };
    if let Some(x) = std::env::var_os("XDG_DATA_HOME").filter(|v| !v.is_empty()).map(PathBuf::from) {
        if lower(norm(&x)) != lower(norm(&share)) { return x.join("gorilla-opencode").join("gorilla-opencode.db"); }
    }
    let root = h.join(".gorilla-opencode");
    let old = share.join("gorilla-opencode");
    fn has_files(d: &Path) -> bool {
        fs::read_dir(d).map(|rd| rd.flatten().any(|e| e.file_type().map(|t| t.is_file() || (t.is_dir() && has_files(&e.path()))).unwrap_or(false))).unwrap_or(false)
    }
    if !root.join(".migrated").exists() && (has_files(&h.join(".config").join("gorilla-opencode")) || has_files(&old)) { return old.join("gorilla-opencode.db"); }
    root.join("gorilla-opencode.db")
}

fn val_f64(v: &Val) -> f64 { match v { Val::Int(i) => *i as f64, Val::Real(f) => *f, _ => 0.0 } }

/// SQLite's order across types: NULL, numbers, text, blobs.
fn cmp_val(x: &Val, y: &Val) -> std::cmp::Ordering {
    let rank = |v: &Val| match v { Val::Null => 0, Val::Int(_) | Val::Real(_) => 1, Val::Text(_) => 2, Val::Blob(_) => 3 };
    match (x, y) {
        (Val::Int(_) | Val::Real(_), Val::Int(_) | Val::Real(_)) => val_f64(x).partial_cmp(&val_f64(y)).unwrap_or(std::cmp::Ordering::Equal),
        (Val::Text(p), Val::Text(q)) => p.cmp(q),
        _ => rank(x).cmp(&rank(y)),
    }
}

fn opencode_sessions(a: &Args) -> Vec<Sess> {
    let db = opencode_db(a);
    if !db.is_file() { return vec![]; }
    let cols = table_cols(&db, "sessions");
    if cols.is_empty() { return vec![]; }
    let col = |n: &str| if cols.iter().any(|c| c == n) { Some(n.to_string()) } else { None };
    let (project, changed, parent) = (col("started_in"), col("updated_at"), col("parent_session_id"));
    let msgs = table_rows(&db, "messages");
    // the model of each session's newest message that names one (the old query's MAX(created_at) sub-select)
    let key = |r: &Row| (r.get("session_id").map(|v| v.text()).unwrap_or_default(), r.get("created_at").cloned().unwrap_or(Val::Null));
    let named = |r: &Row| r.get("model").map(|v| v.text()).unwrap_or_default();
    let mut newest: Vec<(String, Val)> = vec![];
    for r in msgs.iter().filter(|r| !named(r).is_empty()) {
        let (sid, ca) = key(r);
        match newest.iter_mut().find(|(k, _)| *k == sid) {
            Some(e) => if cmp_val(&ca, &e.1) == std::cmp::Ordering::Greater { e.1 = ca; },
            None => newest.push((sid, ca)),
        }
    }
    let mut models: Vec<(String, String)> = vec![];
    for r in msgs.iter().filter(|r| !named(r).is_empty()) {
        let (sid, ca) = key(r);
        if newest.iter().any(|(k, mx)| *k == sid && cmp_val(&ca, mx) == std::cmp::Ordering::Equal) {
            match models.iter_mut().find(|(k, _)| *k == sid) { Some(e) => e.1 = named(r), None => models.push((sid, named(r))) }
        }
    }
    let mut rows = table_rows(&db, "sessions");
    rows.sort_by(|x, y| cmp_val(x.get("id").unwrap_or(&Val::Null), y.get("id").unwrap_or(&Val::Null)));
    let g = |r: &Row, c: &Option<String>| c.as_ref().and_then(|c| r.get(c)).cloned().unwrap_or(Val::Null);
    rows.iter().map(|r| {
        let sid = r.get("id").map(|v| v.text()).unwrap_or_default();
        let mut s = mk("gorilla-opencode", sid.clone(), r.get("title").map(|v| v.text()).unwrap_or_default(), g(r, &project).text(), iso(&val_json(&g(r, &changed))), &db, "db");
        s.parent = g(r, &parent).text();
        s.model = models.iter().find(|(k, _)| *k == sid).map(|(_, m)| m.clone()).unwrap_or_default();
        s
    }).collect()
}

fn opencode_messages(s: &Sess) -> Vec<Msg> {
    let mut rows: Vec<Row> = table_rows(&s.path, "messages").into_iter().filter(|r| r.get("session_id").map(|v| v.text()).as_deref() == Some(s.sid.as_str())).collect();
    rows.sort_by(|x, y| cmp_val(x.get("created_at").unwrap_or(&Val::Null), y.get("created_at").unwrap_or(&Val::Null))
        .then(x.get("_rowid").map(|v| v.int()).unwrap_or(0).cmp(&y.get("_rowid").map(|v| v.int()).unwrap_or(0))));
    let mut out = vec![];
    for r in rows {
        let role = r.get("role").map(|v| v.text()).unwrap_or_default();
        let ts = iso(&val_json(r.get("created_at").unwrap_or(&Val::Null)));
        let Ok(parts) = json::parse(&r.get("parts").map(|v| v.text()).unwrap_or_default()) else { continue };
        let parts = redact_json(&parts);
        for part in parts.arr() {
            let kind = part.get("type");
            let data = part.get("data");
            if kind.s() == "text" {
                let d = if matches!(data, Json::Obj(_)) { if has_key(data, "text") { data.get("text") } else if has_key(data, "Text") { data.get("Text") } else { data } } else { data };
                out.push(Msg { role: if role == "user" || role == "assistant" { role.clone() } else { "tool".into() }, text: text_of(d), kind: "text", ts: ts.clone() });
            } else {
                let k = if kind.is_null() { "None".to_string() } else { kind.text() };
                out.push(Msg { role: "tool".into(), text: format!("{}\n{}", k, pretty(data)),
                    kind: if k.contains("call") { "tool_call" } else if k.contains("result") { "tool_result" } else { "other" }, ts: ts.clone() });
            }
        }
    }
    out
}

// ---------- ChatGPT data export ----------

fn chatgpt_path(a: &Args) -> Option<PathBuf> {
    a.chatgpt.clone().or_else(|| std::env::var_os("FIELDKIT_CHATGPT_EXPORT").filter(|v| !v.is_empty()).map(PathBuf::from))
}

fn chat_file_name(n: &str) -> bool {
    let base = n.rsplit('/').next().unwrap_or(n);
    let Some(stem) = base.strip_suffix(".json") else { return false };
    let Some(rest) = stem.strip_prefix("conversations") else { return false };
    rest.is_empty() || (rest.len() > 1 && (rest.starts_with('-') || rest.starts_with('_')) && rest[1..].bytes().all(|c| c.is_ascii_digit()))
}

fn chat_id(r: &Json) -> String { if truthy(r.get("conversation_id")) { r.get("conversation_id").text() } else { r.get("id").text() } }

fn chat_rows(path: &Path) -> Result<Vec<Json>, String> {
    let data = fs::read(path).map_err(|e| format!("OSError: {}", e))?;
    let mut docs: Vec<String> = vec![];
    if path.extension().map(|e| e.to_string_lossy().to_lowercase()) == Some("zip".into()) {
        let entries = crate::inflate::zip_list(&data).map_err(|e| format!("BadZipFile: {}", e))?;
        let mut names: Vec<_> = entries.iter().filter(|e| chat_file_name(&e.name)).collect();
        names.sort_by(|x, y| x.name.cmp(&y.name));
        if names.is_empty() { return Err("ValueError: ZIP contains no conversations JSON".into()); }
        for e in names { docs.push(utf8l(&crate::inflate::zip_read(&data, e).map_err(|e| format!("BadZipFile: {}", e))?)); }
    } else {
        docs.push(utf8l(&data));
    }
    let mut rows = vec![];
    for d in docs {
        let j = json::parse(d.trim_start_matches('\u{feff}')).map_err(|e| format!("JSONDecodeError: {}", e))?;
        let Json::Arr(items) = j else { return Err("ValueError: expected an array of exported conversations".into()) };
        for r in items {
            if !truthy(&Json::Str(chat_id(&r))) || chat_id(&r) == "null" || !matches!(r.get("mapping"), Json::Obj(_)) { return Err("ValueError: unrecognized ChatGPT conversation".into()); }
            rows.push(r);
        }
    }
    Ok(rows)
}

fn chatgpt_sessions(a: &Args, problems: &mut Vec<String>) -> Vec<Sess> {
    let Some(path) = chatgpt_path(a).filter(|p| p.is_file()) else { return vec![] };
    let rows = match chat_rows(&path) { Ok(r) => r, Err(e) => { problems.push(format!("chatgpt: {}", e)); return vec![] } };
    rows.iter().map(|r| {
        let activity = if truthy(r.get("update_time")) { r.get("update_time") } else { r.get("create_time") };
        let project = if truthy(r.get("project_name")) { r.get("project_name").text() } else { pystr(r.get("project_id")) };
        mk("chatgpt", chat_id(r), pystr(r.get("title")), project, iso(activity), &path, "chat")
    }).collect()
}

fn chatgpt_messages(s: &Sess) -> Result<Vec<Msg>, (u8, String)> {
    let rows = chat_rows(&s.path).unwrap_or_default();
    let Some(row) = rows.iter().find(|r| chat_id(r) == s.sid) else { return Ok(vec![]) };
    let Json::Obj(mapping) = row.get("mapping") else { return Ok(vec![]) };
    let mut children: Vec<(String, Vec<String>)> = vec![];
    let mut roots: Vec<String> = vec![];
    for (id, node) in mapping {
        match node.get("parent") {
            Json::Str(p) if mapping.iter().any(|(k, _)| k == p) => match children.iter_mut().find(|(k, _)| k == p) {
                Some(e) => e.1.push(id.clone()),
                None => children.push((p.clone(), vec![id.clone()])),
            },
            _ => roots.push(id.clone()),
        }
    }
    let mut pending: Vec<String> = roots.into_iter().rev().collect();
    let mut seen = 0;
    let mut out = vec![];
    while let Some(id) = pending.pop() {
        seen += 1;
        let node = mapping.iter().find(|(k, _)| *k == id).map(|(_, v)| v).unwrap_or(&Json::Null);
        if let Some((_, c)) = children.iter().find(|(k, _)| *k == id) { pending.extend(c.iter().rev().cloned()); }
        let msg = node.get("message");
        if truthy(msg) {
            let role = msg.at("author.role").s().to_string();
            let content = if matches!(msg.get("content"), Json::Obj(_)) { msg.get("content") } else { &Json::Null };
            let body = display(if has_key(content, "parts") { content.get("parts") } else if has_key(content, "text") { content.get("text") } else { content });
            let text = format!("{}\n\n[Node {}, parent {}]", body, id, if node.get("parent").is_null() { "None".to_string() } else { node.get("parent").text() });
            let dialogue = role == "user" || role == "assistant";
            out.push(Msg { role: if dialogue { role } else { "tool".into() }, text, kind: if dialogue { "text" } else { "other" }, ts: iso(msg.get("create_time")) });
        }
    }
    if seen != mapping.len() { return Err((1, "agent-sessions: cyclic ChatGPT conversation mapping".into())); }
    Ok(out)
}

// ---------- Kiro and Bob ----------

fn b64(s: &str, url: bool) -> Option<Vec<u8>> {
    let mut out = vec![];
    let (mut acc, mut bits, mut n) = (0u32, 0u32, 0usize);
    for c in s.chars() {
        let v = match c {
            'A'..='Z' => c as u32 - 65, 'a'..='z' => c as u32 - 71, '0'..='9' => c as u32 + 4,
            '+' if !url => 62, '/' if !url => 63, '-' if url => 62, '_' if url => 63,
            '=' => break,
            _ => return None,
        };
        acc = (acc << 6) | v;
        bits += 6;
        n += 1;
        if bits >= 8 { bits -= 8; out.push((acc >> bits) as u8); acc &= (1 << bits) - 1; }
    }
    if n % 4 == 1 { None } else { Some(out) }
}

/// Kiro names a workspace folder by the base64 of its path (standard, URL-safe, padded or not).
fn workspace_name(folder: &str) -> String {
    let padded = format!("{}{}", folder, "=".repeat((4 - folder.len() % 4) % 4));
    for url in [false, true] {
        for cand in [folder.to_string(), padded.clone(), folder.replace('_', "="), padded.replace('_', "=")] {
            let Some(bytes) = b64(&cand, url) else { continue };
            let Ok(d) = String::from_utf8(bytes) else { continue };
            if !d.trim().is_empty() && !d.chars().any(|c| c.is_control()) { return d; }
        }
    }
    folder.to_string()
}

fn kiro_cli_root(a: &Args) -> PathBuf { env_var(a, "KIRO_HOME").map(PathBuf::from).unwrap_or_else(|| home_of(a).join(".kiro")).join("sessions") }
fn kiro_agent_root(a: &Args) -> PathBuf { app_data(a).join("Kiro").join("User").join("globalStorage").join("kiro.kiroagent") }

fn glob_files(dir: &Path, ext: &str) -> Vec<PathBuf> { dir_entries(dir).into_iter().filter(|p| p.is_file() && ext_of(p) == ext).collect() }

fn kiro_sessions(a: &Args) -> Vec<Sess> {
    let mut out = vec![];
    let root = kiro_agent_root(a);
    let sessions = root.join("workspace-sessions");
    if sessions.is_dir() {
        for folder in dir_entries(&sessions).into_iter().filter(|p| p.is_dir()) {
            let workspace = workspace_name(&name_of(&folder));
            let mut meta: Vec<(String, Json)> = vec![];
            let data = load_json(&folder.join("sessions.json"));
            let entries: Vec<Json> = match &data { Json::Arr(x) => x.clone(), Json::Obj(_) => vec![data.clone()], _ => vec![] };
            for e in entries {
                if matches!(e, Json::Obj(_)) {
                    if let Some(sid) = first(&e, &["sessionId", "id", "session_id"]).filter(|v| truthy(v)) { meta.push((sid.text(), e.clone())); }
                }
            }
            for p in glob_files(&folder, ".json") {
                if name_of(&p) == "sessions.json" { continue; }
                let e = meta.iter().rev().find(|(k, _)| *k == stem_of(&p)).map(|(_, v)| v.clone()).unwrap_or(Json::Null);
                let when = iso(first(&e, &["dateCreated", "createdAt", "timestamp"]).unwrap_or(&Json::Null));
                out.push(mk("kiro", stem_of(&p), pystr_or(first(&e, &["title", "name"]), ""), workspace.clone(), if when.is_empty() { mtime_iso(&p) } else { when }, &p, "file"));
            }
        }
    }
    for pat in ["sessions", "chats"] {
        for d in dir_entries(&root).into_iter().filter(|p| p.is_dir()) {
            for p in glob_files(&d.join(pat), ".json") {
                out.push(mk("kiro", stem_of(&p), String::new(), name_of(&d), mtime_iso(&p), &p, "file"));
            }
        }
    }
    let cli = kiro_cli_root(a);
    for d1 in dir_entries(&cli).into_iter().filter(|p| p.is_dir()) {
        for d2 in dir_entries(&d1).into_iter().filter(|p| p.is_dir() && name_of(p).starts_with("sess_")) {
            let meta = d2.join("session.json");
            if !meta.is_file() { continue; }
            let data = load_json(&meta);
            let log = d2.join("messages.jsonl");
            let paths = if truthy(data.get("workspacePaths")) { data.get("workspacePaths") } else { data.get("rootPaths") };
            let first_path = match paths { Json::Arr(p) if !p.is_empty() => p[0].text(), _ => String::new() };
            let when = iso(if truthy(data.get("lastModifiedAt")) { data.get("lastModifiedAt") } else { data.get("createdAt") });
            let sid = if truthy(data.get("id")) { data.get("id").text() } else { name_of(&d2) };
            let mut s = mk("kiro", sid, pystr(data.get("title")), first_path, if when.is_empty() { mtime_iso(&meta) } else { when }, &d2, "kiro3");
            s.readable = log.is_file();
            s.aux = log.display().to_string();
            out.push(s);
        }
    }
    let mut flat: Vec<PathBuf> = glob_files(&cli, ".json").into_iter().chain(glob_files(&cli, ".jsonl")).collect();
    flat.sort();
    for p in flat { out.push(mk("kiro", stem_of(&p), String::new(), String::new(), mtime_iso(&p), &p, "file")); }
    let user = app_data(a).join("Kiro").join("User");
    let mut dbs = vec![user.join("globalStorage").join("state.vscdb")];
    for w in dir_entries(&user.join("workspaceStorage")) { dbs.push(w.join("state.vscdb")); }
    for db in dbs { if db.is_file() { out.extend(vscdb_sessions(&db, "kiro")); } }
    out
}

fn file_history(p: &Path) -> Json {
    if ext_of(p) == ".jsonl" { return Json::Arr(jsonl(p, None).into_iter().filter(|r| matches!(r, Json::Obj(_))).collect()); }
    let d = load_json(p);
    match &d {
        Json::Arr(_) => d.clone(),
        Json::Obj(_) => first(&d, &["history", "messages", "entries", "conversation"]).cloned().unwrap_or(Json::Arr(vec![])),
        _ => Json::Arr(vec![]),
    }
}

fn kiro_messages(s: &Sess) -> Result<Vec<Msg>, (u8, String)> {
    match s.kind.as_str() {
        "kiro3" => {
            if !s.readable { return Err((1, "agent-sessions: session folder found, but it holds no messages.jsonl".into())); }
            let mut out = vec![];
            for row in jsonl(Path::new(&s.aux), None) {
                let payload = row.get("payload");
                if !matches!(payload, Json::Obj(_)) { continue; }
                let ts = iso(row.get("timestamp"));
                let m = |role: &str, text: String, kind: &'static str| Msg { role: role.into(), text, kind, ts: ts.clone() };
                let c = pystr(payload.get("content"));
                match payload.get("type").s() {
                    k @ ("user" | "assistant") => out.push(m(k, c, "text")),
                    "tool_call" => out.push(m("tool", format!("{} {}", if has_key(payload, "toolName") { payload.get("toolName").text() } else { "tool".into() },
                        pretty(if has_key(payload, "args") { payload.get("args") } else { &EMPTY_OBJ })), "tool_call")),
                    "tool_result" => out.push(m("tool", c, "tool_result")),
                    "agent_note" => out.push(m("assistant", c, "other")),
                    "sub_agent_start" => out.push(m("tool", format!("sub-agent {}: {}", pystr(payload.get("subAgentName")), pystr(payload.get("prompt"))), "tool_call")),
                    "sub_agent_complete" => out.push(m("tool", if truthy(payload.get("response")) { pystr(payload.get("response")) } else { pystr(payload.get("errorMessage")) }, "tool_result")),
                    _ => {}
                }
            }
            Ok(out)
        }
        "vscdb" => Ok(vscdb_messages(s)),
        _ => Ok(history_messages(&file_history(&s.path))),
    }
}

const BOB_APP_NAMES: &[&str] = &["IBM Bob", "Bob-IDE", "ibm-bob", "Bob"];

fn bob_db(a: &Args) -> PathBuf { home_of(a).join(".bob").join("db").join("bob.db") }

fn bob_task_roots(a: &Args) -> Vec<PathBuf> {
    let h = home_of(a);
    let tail = |p: PathBuf| p.join("User").join("globalStorage").join("ibm.bob-code").join("tasks");
    let mut roots: Vec<PathBuf> = BOB_APP_NAMES.iter().map(|n| tail(app_data(a).join(n))).collect();
    roots.extend(BOB_APP_NAMES.iter().map(|n| tail(h.join(".config").join(n))));
    roots.push(tail(h.join("snap").join("ibm-bob").join("current").join(".config").join("IBM Bob")));
    roots.push(tail(h.join(".var").join("app").join("com.ibm.Bob").join("config").join("IBM Bob")));
    let mut seen: Vec<PathBuf> = vec![];
    for r in roots { if !seen.contains(&r) { seen.push(r); } }
    seen
}

fn bob_sessions(a: &Args) -> Vec<Sess> {
    let mut out = vec![];
    let db = bob_db(a);
    if db.is_file() {
        let mut tasks = table_rows(&db, "tasks");
        tasks.sort_by(|x, y| cmp_val(x.get("created_at").unwrap_or(&Val::Null), y.get("created_at").unwrap_or(&Val::Null)));
        for t in tasks {
            let tj = |k: &str| val_json(t.get(k).unwrap_or(&Val::Null));
            let obj = Json::Obj(["title", "first_message", "updated_at", "created_at"].iter().map(|k| (k.to_string(), tj(k))).collect());
            let id = match t.get("id") { None | Some(Val::Null) => "None".to_string(), Some(v) => v.text() };
            out.push(mk("bob", id, pystr_or(first(&obj, &["title", "first_message"]), ""), pystr(&tj("directory")),
                iso(first(&obj, &["updated_at", "created_at"]).unwrap_or(&Json::Null)), &db, "db"));
        }
    }
    for root in bob_task_roots(a) {
        if !root.is_dir() { continue; }
        for folder in dir_entries(&root).into_iter().filter(|p| p.is_dir()) {
            let (api, ui) = (folder.join("api_conversation_history.json"), folder.join("ui_messages.json"));
            if api.is_file() || ui.is_file() {
                let meta = load_json(&folder.join("task_metadata.json"));
                let when = iso(first(&meta, &["createdAt", "created_at", "timestamp"]).unwrap_or(&Json::Null));
                let mut s = mk("bob", name_of(&folder), pystr_or(first(&meta, &["title", "task", "name"]), ""), String::new(),
                    if when.is_empty() { mtime_iso(&folder) } else { when }, &folder, "store");
                s.aux = format!("{}\n{}", api.display(), ui.display());
                out.push(s);
            }
        }
    }
    for folder in &a.dirs {
        for p in dir_entries(folder).into_iter().filter(|p| name_of(p).starts_with("bob-tasks-") && name_of(p).ends_with(".json")) {
            let data = load_json(&p);
            if let Json::Obj(_) = data {
                for entry in data.get("tasks").arr() {
                    let task = if matches!(entry.get("task"), Json::Obj(_)) { entry.get("task") } else { &Json::Null };
                    out.push(mk("bob", if has_key(task, "id") { task.get("id").text() } else { "None".into() }, pystr_or(first(task, &["title", "first_message"]), ""),
                        pystr(data.get("workspace")), iso(first(task, &["updated_at", "created_at"]).unwrap_or(&Json::Null)), &p, "files"));
                }
            }
        }
    }
    for n in BOB_APP_NAMES {
        let v = app_data(a).join(n).join("User").join("globalStorage").join("state.vscdb");
        if v.is_file() { out.extend(vscdb_sessions(&v, "bob")); }
    }
    out
}

fn bob_row(role: &str, data: &Json, ts: &str) -> Vec<Msg> {
    let m = |r: &str, t: String, k: &'static str| Msg { role: r.into(), text: t, kind: k, ts: ts.into() };
    if !matches!(data, Json::Obj(_)) { return vec![m(role, pretty(data), "other")]; }
    let mut out = vec![];
    if role == "tool" {
        let usage = if matches!(data.get("toolUsage"), Json::Obj(_)) { data.get("toolUsage") } else { &Json::Null };
        let sig = if matches!(usage.get("signature"), Json::Obj(_)) { usage.get("signature") } else { &Json::Null };
        out.push(m("tool", format!("{} {}", if has_key(sig, "name") { sig.get("name").text() } else { "tool".into() },
            pretty(if has_key(sig, "arguments") { sig.get("arguments") } else { &EMPTY_OBJ })), "tool_call"));
        out.push(m("tool", text_of(data.get("content")), "tool_result"));
        for nested in data.get("messages").arr() {
            if matches!(nested, Json::Obj(_)) {
                let body = if has_key(nested, "content") { nested.clone() } else { nested.get("data").clone() };
                out.extend(bob_row(&if has_key(nested, "role") { nested.get("role").text() } else { "unknown".into() }, &body, ts));
            }
        }
        return out;
    }
    if let Some(r) = first(data, &["reasoning", "thinking"]).filter(|v| truthy(v)) { out.push(m(role, text_of(r), "thinking")); }
    out.extend(block_messages(role, data.get("content"), ts));
    let calls = data.get("toolCalls");
    let list: Vec<&Json> = match calls { Json::Arr(a) => a.iter().collect(), c if !truthy(c) => vec![], c => vec![c] };
    for call in list {
        if matches!(call, Json::Obj(_)) {
            let name = first(call, &["name", "toolName", "tool_name"]).map(|v| v.text()).unwrap_or_else(|| "tool".into());
            let args = first(call, &["arguments", "input", "parameters", "args"]).cloned().unwrap_or(Json::Obj(vec![]));
            out.push(m("tool", format!("{} {}", name, pretty(&args)), "tool_call"));
        } else {
            out.push(m("tool", pretty(call), "tool_call"));
        }
    }
    out
}

fn bob_messages(s: &Sess) -> Vec<Msg> {
    match s.kind.as_str() {
        "vscdb" => vscdb_messages(s),
        "db" => {
            let mut rows: Vec<Row> = table_rows(&s.path, "messages").into_iter().filter(|r| r.get("task_id").map(|v| v.text()).as_deref() == Some(s.sid.as_str())).collect();
            rows.sort_by(|x, y| cmp_val(x.get("created_at").unwrap_or(&Val::Null), y.get("created_at").unwrap_or(&Val::Null))
                .then(cmp_val(x.get("id").unwrap_or(&Val::Null), y.get("id").unwrap_or(&Val::Null))));
            let mut out = vec![];
            for r in rows {
                let raw = r.get("data").map(|v| v.text()).unwrap_or_default();
                let data = json::parse(&raw).unwrap_or(Json::Str(raw));
                out.extend(bob_row(&r.get("role").map(|v| v.text()).unwrap_or_default(), &data, &iso(&val_json(r.get("created_at").unwrap_or(&Val::Null)))));
            }
            out
        }
        "files" => {
            let data = load_json(&s.path);
            let mut out = vec![];
            for entry in data.get("tasks").arr() {
                if entry.at("task.id").text() == s.sid {
                    for message in entry.get("messages").arr() {
                        out.extend(bob_row(&if has_key(message, "role") { message.get("role").text() } else { "unknown".into() },
                            &if has_key(message, "data") { message.get("data").clone() } else { Json::Obj(vec![]) }, &iso(message.get("createdAt"))));
                    }
                }
            }
            out
        }
        _ => {
            for p in s.aux.split('\n') {
                let path = Path::new(p);
                if path.is_file() {
                    let data = load_json(path);
                    let h = if matches!(data, Json::Arr(_)) { data } else { first(&data, &["messages", "history"]).cloned().unwrap_or(Json::Arr(vec![])) };
                    return history_messages(&h);
                }
            }
            vec![]
        }
    }
}
