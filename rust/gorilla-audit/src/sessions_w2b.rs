//! G17.29 wave 2b: the read-only session verbs `session-read`, `session-where`, `session-id` (the Rust side of
//! `fieldkit agent-sessions read | agents | current`). Same answers as the Python readers, proven field by field in
//! tests/test_session_parity.py on synthetic fixtures. No machine path, no user name: everything comes from the
//! agent's own standard places under the home folder (or --home) and from current.yaml (or --table FILE).

use crate::{js, redact, sessions};
use std::fs;
use std::path::{Path, PathBuf};
use std::time::UNIX_EPOCH;

/// The id table shipped with the Python tool; --table FILE replaces it (a new agent is one line of YAML).
const TABLE: &str = include_str!("../../../fieldkit/agentsessions/current.yaml");

const VERBS: [(&str, &str); 6] = [
    ("session-read", "read"), ("sessions-read", "read"),
    ("session-where", "where"), ("sessions-where", "where"),
    ("session-id", "id"), ("id", "id"),
];

const HELP_READ: &str = "ga session-read ID [--depth dialogue|full] [--max-chars N] [--agent A] [--home DIR] [--json]
  aliases: sessions-read      privilege: none   network: none
  One session as readable text: what the user and the assistant said (secrets redacted). full adds tool calls.
  exit: 0 fine | 1 no session holds that id | 2 bad usage
NEXT: ga session-where shows where each agent keeps its sessions
";
const HELP_WHERE: &str = "ga session-where [--agent A] [--home DIR] [--chatgpt FILE] [--database FILE] [--dir DIR] [--json]
  aliases: sessions-where      privilege: none   network: none
  Each agent and where its session store is on this computer (yes = the folder or file exists).
  exit: 0 fine | 2 bad usage
NEXT: ga session-read ID
";
const HELP_ID: &str = "ga session-id [--cwd DIR] [--agent A] [--home DIR] [--table FILE] [--json]
  aliases: id      privilege: none   network: none
  The id of the session running this command, from the variable the agent sets; else a guess: the newest
  Claude Code or Codex session whose folder is --cwd. exit: 0 found | 2 bad usage | 3 none found
NEXT: ga session-read ID
";

#[derive(Default)]
struct O {
    home: Option<PathBuf>,
    agents: Vec<String>,
    depth: String,
    max: usize,
    json: bool,
    cwd: String,
    chatgpt: Option<PathBuf>,
    database: Option<PathBuf>,
    dirs: Vec<PathBuf>,
    table: Option<PathBuf>,
    pos: Vec<String>,
    help: bool,
}

/// Some(result) when the first word is one of ours; None leaves the line to the other verbs.
pub fn try_run(args: &[String]) -> Option<Result<u8, (u8, String)>> {
    let (verb_at, help_first) = if args.first().map(String::as_str) == Some("help") { (1, true) } else { (0, false) };
    let word = args.get(verb_at)?;
    let kind = VERBS.iter().find(|(n, _)| n == word)?.1;
    Some(run(kind, &args[verb_at + 1..], help_first))
}

fn run(kind: &str, args: &[String], help_first: bool) -> Result<u8, (u8, String)> {
    let mut o = O { depth: "dialogue".into(), help: help_first, ..Default::default() };
    let mut i = 0;
    while i < args.len() {
        let a = args[i].as_str();
        let mut val = |n: &str| -> Result<String, (u8, String)> {
            i += 1;
            args.get(i).cloned().ok_or((2, format!("{n} needs a value")))
        };
        match a {
            "-h" | "--help" => o.help = true,
            "--json" => o.json = true,
            "--home" => o.home = Some(PathBuf::from(val("--home")?)),
            "--agent" => o.agents.push(val("--agent")?),
            "--depth" => {
                o.depth = val("--depth")?;
                if o.depth != "dialogue" && o.depth != "full" { return Err((2, "--depth: use dialogue or full".into())); }
            }
            "--max-chars" => o.max = val("--max-chars")?.parse().map_err(|_| (2, "--max-chars needs a number".to_string()))?,
            "--cwd" => o.cwd = val("--cwd")?,
            "--chatgpt" => o.chatgpt = Some(PathBuf::from(val("--chatgpt")?)),
            "--database" => o.database = Some(PathBuf::from(val("--database")?)),
            "--dir" => o.dirs.push(PathBuf::from(val("--dir")?)),
            "--table" => o.table = Some(PathBuf::from(val("--table")?)),
            s if s.starts_with("--") => return Err((2, format!("unknown option {s}"))),
            _ => o.pos.push(a.to_string()),
        }
        i += 1;
    }
    if o.help {
        print!("{}", match kind { "read" => HELP_READ, "where" => HELP_WHERE, _ => HELP_ID });
        return Ok(0);
    }
    if let Some(h) = &o.home {
        // the same switch the Python reader has: a synthetic home, and the agents' own override variables ignored
        std::env::set_var("USERPROFILE", h);
        std::env::set_var("HOME", h);
        for v in ["CODEX_HOME", "CLAUDE_CONFIG_DIR", "APPDATA", "XDG_CONFIG_HOME", "XDG_DATA_HOME"] { std::env::remove_var(v); }
    }
    match kind { "read" => read(&o), "where" => wher(&o), _ => current(&o) }
}

// ---------------------------------------------------------------- read

fn iso(ts: &str) -> String {
    if let Some(t) = ts.strip_suffix('Z') { format!("{t}+00:00") } else { ts.to_string() }
}

/// The old Python redactor's token shapes first (they are looser than the shared Rust redactor: 20 characters, not 30),
/// then the shared one; a shape the old reader hid is never shown by the new one.
fn clean(s: &str) -> String {
    const SHAPES: [(&str, usize, bool); 7] = [
        ("ghp_", 20, false), ("gho_", 20, false), ("ghu_", 20, false), ("ghs_", 20, false), ("ghr_", 20, false),
        ("github_pat_", 20, true), ("sk-", 16, true),
    ];
    let b = s.as_bytes();
    let mut out = String::with_capacity(s.len());
    let mut i = 0;
    'next: while i < b.len() {
        for (prefix, min, dash) in SHAPES {
            if s[i..].starts_with(prefix) {
                let n = b[i + prefix.len()..].iter().take_while(|c| c.is_ascii_alphanumeric() || **c == b'_' || (dash && **c == b'-')).count();
                if n >= min {
                    out.push_str("[REDACTED]");
                    i += prefix.len() + n;
                    continue 'next;
                }
            }
        }
        let ch = s[i..].chars().next().unwrap_or(' ');
        out.push(ch);
        i += ch.len_utf8();
    }
    redact::redact(&out).0
}

fn read(o: &O) -> Result<u8, (u8, String)> {
    let id = o.pos.first().ok_or((2, "session-read needs an ID".to_string()))?;
    let hits: Vec<_> = sessions::find(id).into_iter().filter(|h| o.agents.is_empty() || o.agents.iter().any(|a| a == h.source)).collect();
    let first = hits.first().ok_or((1, format!("no session store holds {id}")))?;
    if hits.iter().any(|h| h.id != first.id || h.source != first.source) {
        return Err((1, format!("{id} matches {} sessions; give more of the id", hits.len())));
    }
    let s = sessions::export(first, true);
    let full = o.depth == "full";
    let title = clean(&s.title);
    let mut text = format!("# {}\n\nSession: {} / {}\n\n", if title.is_empty() { s.source.clone() } else { title }, s.source, s.id);
    let mut n = 0;
    for t in &s.turns {
        if !full && t.role != "user" && t.role != "assistant" { continue; }
        let lit = clean(&t.text).lines().map(|l| format!("    {l}")).collect::<Vec<_>>().join("\n");
        let head = format!("## {} {}", t.role, iso(&t.when));
        text.push_str(&format!("{}\n\n{}\n\n", head.trim_end(), lit));
        n += 1;
    }
    if n == 0 { return Err((1, "no readable messages in the selected session".into())); }
    let text = text.trim_end_matches('\n').to_string() + "\n";
    let text = if o.max > 0 { text.chars().take(o.max).collect() } else { text };
    if o.json {
        println!("{{\"agent\":{},\"id\":{},\"text\":{}}}", js(&s.source), js(&s.id), js(&text));
    } else {
        println!("{}", text.trim_end_matches('\n'));
    }
    Ok(0)
}

// ---------------------------------------------------------------- where

fn home() -> PathBuf { sessions::home() }

fn env(n: &str) -> Option<PathBuf> { std::env::var_os(n).filter(|v| !v.is_empty()).map(PathBuf::from) }

/// Where VS Code style apps keep their User/ folder, per system (the Python Ctx.app_data).
fn app_data() -> PathBuf {
    if cfg!(windows) { env("APPDATA").unwrap_or_else(|| home().join("AppData").join("Roaming")) }
    else if cfg!(target_os = "macos") { home().join("Library").join("Application Support") }
    else { env("XDG_CONFIG_HOME").unwrap_or_else(|| home().join(".config")) }
}

fn opencode_data() -> PathBuf {
    let h = home();
    let share = h.join(".local").join("share");
    let norm = |p: &Path| p.to_string_lossy().replace('\\', "/").trim_end_matches('/').to_lowercase();
    if let Some(x) = env("XDG_DATA_HOME") {
        if norm(&x) != norm(&share) { return x.join("gorilla-opencode"); }
    }
    let root = h.join(".gorilla-opencode");
    let old = share.join("gorilla-opencode");
    let has_files = |d: &Path| -> bool {
        fn walk(d: &Path) -> bool {
            fs::read_dir(d).map(|r| r.flatten().any(|e| { let p = e.path(); if p.is_dir() { walk(&p) } else { true } })).unwrap_or(false)
        }
        walk(d)
    };
    if !root.join(".migrated").exists() && (has_files(&h.join(".config").join("gorilla-opencode")) || has_files(&old)) { return old; }
    root
}

/// (agent, what, [(label, path)]) in the order the Python tool lists them.
fn stores(o: &O) -> Vec<(&'static str, &'static str, Vec<(String, PathBuf)>)> {
    let h = home();
    let gem = |f: &str| (f.to_string(), h.join(".gemini").join(f));
    let user = app_data().join("Kiro").join("User");
    let gs = "globalStorage";
    let mut bob: Vec<PathBuf> = Vec::new();
    let names = ["IBM Bob", "Bob-IDE", "ibm-bob", "Bob"];
    let tail = |b: PathBuf, n: &str| b.join(n).join("User").join(gs).join("ibm.bob-code").join("tasks");
    for n in names { bob.push(tail(app_data(), n)); }
    for n in names { bob.push(tail(h.join(".config"), n)); }
    bob.push(h.join("snap").join("ibm-bob").join("current").join(".config").join("IBM Bob").join("User").join(gs).join("ibm.bob-code").join("tasks"));
    bob.push(h.join(".var").join("app").join("com.ibm.Bob").join("config").join("IBM Bob").join("User").join(gs).join("ibm.bob-code").join("tasks"));
    let mut seen: Vec<PathBuf> = Vec::new();
    bob.retain(|p| { if seen.contains(p) { false } else { seen.push(p.clone()); true } });
    let codex = env("CODEX_HOME").unwrap_or_else(|| h.join(".codex"));
    let claude = env("CLAUDE_CONFIG_DIR").unwrap_or_else(|| h.join(".claude"));
    let kiro_cli = env("KIRO_HOME").unwrap_or_else(|| h.join(".kiro")).join("sessions");
    let mut bob_stores = vec![("database".to_string(), h.join(".bob").join("db").join("bob.db"))];
    bob_stores.extend(bob.into_iter().map(|p| ("tasks".to_string(), p)));
    bob_stores.extend(o.dirs.iter().map(|d| ("exports".to_string(), d.clone())));
    vec![
        ("agy", "agy, the Antigravity CLI (transcripts under ~/.gemini/antigravity-cli)", vec![gem("antigravity-cli")]),
        ("antigravity", "Antigravity IDE (transcripts under ~/.gemini/antigravity)", vec![gem("antigravity"), gem("antigravity-ide")]),
        ("chatgpt", "ChatGPT data export (ZIP or conversations.json you downloaded)",
            o.chatgpt.iter().map(|p| ("export".to_string(), p.clone())).collect()),
        ("claude", "Claude Code (JSONL under ~/.claude/projects)", vec![("projects".into(), claude.join("projects"))]),
        ("codex", "OpenAI Codex (rollout JSONL under ~/.codex)", vec![
            ("sessions".into(), codex.join("sessions")), ("archived".into(), codex.join("archived_sessions")),
            ("titles".into(), codex.join("session_index.jsonl"))]),
        ("gorilla-opencode", "Gorilla OpenCode (SQLite gorilla-opencode.db)",
            vec![("database".into(), o.database.clone().unwrap_or_else(|| opencode_data().join("gorilla-opencode.db")))]),
        ("bob", "IBM Bob (bob.db, task folders, exported bob-tasks-*.json, state.vscdb)", bob_stores),
        ("kiro", "Kiro IDE and CLI (workspace-sessions JSON, state.vscdb, ~/.kiro)", vec![
            ("workspace-sessions".into(), user.join(gs).join("kiro.kiroagent").join("workspace-sessions")),
            ("global-state".into(), user.join(gs).join("state.vscdb")),
            ("workspace-state".into(), user.join("workspaceStorage")), ("cli".into(), kiro_cli)]),
    ]
}

fn wher(o: &O) -> Result<u8, (u8, String)> {
    let rows: Vec<_> = stores(o).into_iter().filter(|r| o.agents.is_empty() || o.agents.iter().any(|a| a == r.0)).collect();
    if o.json {
        let parts: Vec<String> = rows.iter().map(|(a, w, s)| {
            let ss: Vec<String> = s.iter().map(|(l, p)| format!("{{\"label\":{},\"path\":{},\"present\":{}}}", js(l), js(&p.display().to_string()), p.exists())).collect();
            format!("{{\"agent\":{},\"what\":{},\"stores\":[{}]}}", js(a), js(w), ss.join(","))
        }).collect();
        println!("[{}]", parts.join(","));
    } else {
        for (a, w, s) in &rows {
            println!("{a:17} {w}");
            for (l, p) in s { println!("    {:3} {}: {}", if p.exists() { "yes" } else { "no " }, l, p.display()); }
        }
    }
    Ok(0)
}

// ---------------------------------------------------------------- id

struct Row { agent: String, id: String, kind: String, from: String, note: String }

/// `- {env: X, kind: Y, note: "Z", ...}` lines under `agents:`, one agent per `name:` line (a flat reader for current.yaml).
fn table(src: &str) -> Vec<(String, Vec<(String, String, String)>)> {
    let mut out: Vec<(String, Vec<(String, String, String)>)> = Vec::new();
    let mut in_agents = false;
    for line in src.lines() {
        if line.trim().starts_with('#') || line.trim().is_empty() { continue; }
        if !line.starts_with(' ') { in_agents = line.trim_end() == "agents:"; continue; }
        if !in_agents { continue; }
        let t = line.trim();
        if let Some(name) = t.strip_suffix(':').or_else(|| t.strip_suffix(" []").and_then(|x| x.strip_suffix(':'))) {
            out.push((name.to_string(), Vec::new()));
        } else if let Some(body) = t.strip_prefix("- {") {
            let body = body.split(" #").next().unwrap_or(body).trim_end().trim_end_matches('}');
            let field = |k: &str| -> String {
                let key = format!("{k}: ");
                match body.find(&key) {
                    None => String::new(),
                    Some(p) => {
                        let v = &body[p + key.len()..];
                        if let Some(q) = v.strip_prefix('"') { q.split('"').next().unwrap_or("").to_string() }
                        else { v.split(',').next().unwrap_or("").trim().to_string() }
                    }
                }
            };
            if let Some(last) = out.last_mut() { last.1.push((field("env"), { let k = field("kind"); if k.is_empty() { "session".into() } else { k } }, field("note"))); }
        }
    }
    out
}

fn norm_folder(p: &str) -> String {
    let t = p.replace('\\', "/");
    let t = t.trim_end_matches('/').to_string();
    if cfg!(windows) || t.chars().take(3).any(|c| c == ':') { t.to_lowercase() } else { t }
}

/// UTC "YYYY-MM-DDTHH:MM:SS" of a file's modified time (the first 19 characters of the Python mtime_iso).
fn mtime19(p: &Path) -> String {
    let secs = fs::metadata(p).and_then(|m| m.modified()).ok().and_then(|t| t.duration_since(UNIX_EPOCH).ok()).map(|d| d.as_secs() as i64).unwrap_or(0);
    let (days, rem) = (secs.div_euclid(86400), secs.rem_euclid(86400));
    let z = days + 719468;
    let era = z.div_euclid(146097);
    let doe = z.rem_euclid(146097);
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    let y = yoe + era * 400 + if m <= 2 { 1 } else { 0 };
    format!("{y:04}-{m:02}-{d:02}T{:02}:{:02}:{:02}", rem / 3600, rem % 3600 / 60, rem % 60)
}

fn first_lines(p: &Path, n: usize) -> Vec<crate::json::Json> {
    let Ok(text) = fs::read_to_string(p) else { return Vec::new() };
    text.lines().filter(|l| !l.trim().is_empty()).take(n).filter_map(|l| crate::json::parse(l).ok()).collect()
}

fn jsonl_files(dir: &Path, depth: usize, out: &mut Vec<PathBuf>) {
    let Ok(rd) = fs::read_dir(dir) else { return };
    for e in rd.flatten() {
        let p = e.path();
        if p.is_dir() { if depth > 0 { jsonl_files(&p, depth - 1, out); } }
        else if p.extension().map_or(false, |x| x == "jsonl") { out.push(p); }
    }
}

/// The newest Claude Code and Codex session whose folder is `cwd`: (agent, id, mtime, title).
fn guess(o: &O, cwd: &str) -> Vec<Row> {
    let want = |a: &str| o.agents.is_empty() || o.agents.iter().any(|x| x == a);
    let h = home();
    let mut rows: Vec<(String, Row)> = Vec::new();
    let mut best = |agent: &str, files: Vec<PathBuf>, meta: &dyn Fn(&Path) -> Option<(String, String, String)>| {
        let mut files: Vec<(String, PathBuf)> = files.into_iter().map(|p| (mtime19(&p), p)).collect();
        files.sort_by(|a, b| b.0.cmp(&a.0).then(b.1.cmp(&a.1)));
        for (when, p) in files {
            if let Some((id, project, title)) = meta(&p) {
                if !project.is_empty() && norm_folder(&project) == norm_folder(cwd) {
                    let note: String = clean(&title).split_whitespace().collect::<Vec<_>>().join(" ").chars().take(60).collect();
                    rows.push((when.clone(), Row { agent: agent.into(), id, kind: "session".into(), from: format!("newest session in {cwd} ({when})"), note }));
                    return;
                }
            }
        }
    };
    if want("claude") {
        let mut f = Vec::new();
        jsonl_files(&env("CLAUDE_CONFIG_DIR").unwrap_or_else(|| h.join(".claude")).join("projects"), 1, &mut f);
        best("claude", f, &|p| {
            let rows = first_lines(p, 200);
            let project = rows.iter().map(|j| j.get("cwd").s().to_string()).find(|c| !c.is_empty()).unwrap_or_default();
            let title = rows.iter().find(|j| j.get("type").s() == "summary").map(|j| j.get("summary").s().to_string()).unwrap_or_default();
            Some((p.file_stem()?.to_string_lossy().to_string(), project, title))
        });
    }
    if want("codex") {
        let mut f = Vec::new();
        jsonl_files(&env("CODEX_HOME").unwrap_or_else(|| h.join(".codex")).join("sessions"), 4, &mut f);
        best("codex", f, &|p| {
            let meta = first_lines(p, 5).into_iter().find(|j| j.get("type").s() == "session_meta")?;
            let pl = meta.get("payload");
            Some((pl.get("id").s().to_string(), pl.get("cwd").s().to_string(), String::new()))
        });
    }
    rows.sort_by(|a, b| b.0.cmp(&a.0));
    rows.into_iter().map(|(_, r)| r).collect()
}

fn current(o: &O) -> Result<u8, (u8, String)> {
    let src = match &o.table {
        Some(p) => fs::read_to_string(p).map_err(|e| (1, format!("{}: {e}", p.display())))?,
        None => TABLE.to_string(),
    };
    let mut rows: Vec<Row> = Vec::new();
    for (agent, vars) in table(&src) {
        if !o.agents.is_empty() && !o.agents.contains(&agent) { continue; }
        for (var, kind, note) in vars {
            let v = std::env::var(&var).unwrap_or_default();
            if !v.trim().is_empty() { rows.push(Row { agent: agent.clone(), id: v.trim().to_string(), kind, from: var, note }); }
        }
    }
    let mut how = "environment";
    if rows.is_empty() {
        how = "guess";
        let cwd = if o.cwd.is_empty() { std::env::current_dir().map(|p| p.display().to_string()).unwrap_or_default() } else { o.cwd.clone() };
        rows = guess(o, &cwd);
    }
    if o.json {
        let parts: Vec<String> = rows.iter().map(|r| format!("{{\"agent\":{},\"id\":{},\"kind\":{},\"from\":{},\"note\":{}}}", js(&r.agent), js(&r.id), js(&r.kind), js(&r.from), js(&r.note))).collect();
        println!("{{\"how\":{},\"ids\":[{}]}}", js(how), parts.join(","));
    } else if rows.is_empty() {
        println!("No session found: no agent variable is set and no session's project is this folder.\nNEXT: ga session-where");
    } else {
        for r in &rows { println!("{:17} {:8} {}   ({}{})", r.agent, r.kind, r.id, r.from, if r.note.is_empty() { String::new() } else { format!("; {}", r.note) }); }
        if how == "guess" { println!("GUESS: no agent set its session variable here; these are the newest sessions in this folder. NEXT: run it from inside the session"); }
    }
    Ok(if rows.is_empty() { 3 } else { 0 })
}
