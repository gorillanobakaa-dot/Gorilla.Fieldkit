//! Session extractors: find a session id in every agent's own store and turn it into one readable transcript.
//! Stores: Claude Code (jsonl), Codex (rollout jsonl), Kiro (session.json + files), Gorilla OpenCode (SQLite +
//! WAL), Antigravity IDE (brain transcript jsonl + conversations/<id>.db) and agy, the Antigravity CLI
//! (conversations/<id>.db). Read only; no model; no network.

use crate::json::{self, Json};
use crate::sqlite::{self, Db, Val};
use std::fs;
use std::path::{Path, PathBuf};

pub struct Turn {
    pub role: String,
    pub when: String,
    pub text: String,
}

#[derive(Default)]
pub struct Session {
    pub source: String,
    pub id: String,
    pub paths: Vec<PathBuf>,
    pub title: String,
    pub project: String,
    pub created: String,
    pub models: Vec<String>,
    pub tokens_in: u64,
    pub tokens_out: u64,
    pub turns: Vec<Turn>,
    pub notes: Vec<String>,
}

pub struct Found {
    pub source: &'static str,
    pub id: String,
    pub path: PathBuf,
}

pub fn home() -> PathBuf {
    std::env::var_os("USERPROFILE").or_else(|| std::env::var_os("HOME")).map(PathBuf::from).unwrap_or_default()
}

fn walk(dir: &Path, depth: usize, f: &mut dyn FnMut(&Path, bool)) {
    let Ok(rd) = fs::read_dir(dir) else { return };
    for e in rd.flatten() {
        let p = e.path();
        let Ok(ft) = e.file_type() else { continue };
        f(&p, ft.is_dir());
        if ft.is_dir() && depth > 0 {
            walk(&p, depth - 1, f);
        }
    }
}

fn name(p: &Path) -> String {
    p.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default()
}

/// Every place the id (or a prefix of it, 6+ characters) is stored.
pub fn find(id: &str) -> Vec<Found> {
    let h = home();
    let id = id.to_lowercase();
    let mut out: Vec<Found> = Vec::new();
    let mut push = |source: &'static str, full: String, path: PathBuf| {
        if !out.iter().any(|f| f.path == path) {
            out.push(Found { source, id: full, path });
        }
    };
    let stem_has = |p: &Path| name(p).to_lowercase().contains(&id);
    // Claude Code
    walk(&h.join(".claude").join("projects"), 1, &mut |p, d| {
        if !d && stem_has(p) && name(p).ends_with(".jsonl") {
            push("claude", name(p).trim_end_matches(".jsonl").into(), p.to_path_buf());
        }
    });
    // Codex
    walk(&h.join(".codex").join("sessions"), 4, &mut |p, d| {
        if !d && stem_has(p) && name(p).ends_with(".jsonl") {
            push("codex", name(p).trim_end_matches(".jsonl").into(), p.to_path_buf());
        }
    });
    // Kiro
    walk(&h.join(".kiro").join("sessions"), 2, &mut |p, d| {
        if d && stem_has(p) {
            push("kiro", name(p).trim_start_matches("sess_").into(), p.to_path_buf());
        }
    });
    // Antigravity IDE and agy
    for (src, root) in [("antigravity", h.join(".gemini").join("antigravity")), ("agy", h.join(".gemini").join("antigravity-cli"))] {
        walk(&root.join("brain"), 0, &mut |p, d| {
            let t = p.join(".system_generated").join("logs").join("transcript_full.jsonl");
            let t2 = p.join(".system_generated").join("logs").join("transcript.jsonl");
            if d && stem_has(p) {
                if t.is_file() { push(src, name(p), t) } else if t2.is_file() { push(src, name(p), t2) }
            }
        });
        walk(&root.join("conversations"), 0, &mut |p, d| {
            if !d && stem_has(p) && name(p).ends_with(".db") {
                push(src, name(p).trim_end_matches(".db").into(), p.to_path_buf());
            }
        });
    }
    // Gorilla OpenCode
    for db in gorilla_dbs() {
        if let Ok(d) = Db::open(&db) {
            if let Some(t) = d.table("sessions") {
                for r in d.select(&t, usize::MAX) {
                    let sid = r.get("id").map(|v| v.text()).unwrap_or_default();
                    if sid.to_lowercase().contains(&id) {
                        push("gorilla-opencode", sid.clone(), db.join(format!("#{sid}")));
                    }
                }
            }
        }
    }
    out
}

fn gorilla_dbs() -> Vec<PathBuf> {
    let h = home();
    [h.join(".local/share/gorilla-opencode/gorilla-opencode.db"), h.join(".local/share/opencode/opencode.db")]
        .into_iter().filter(|p| p.is_file()).collect()
}

fn cut(s: &str, n: usize) -> String {
    if n == 0 || s.chars().count() <= n {
        return s.to_string();
    }
    let t: String = s.chars().take(n).collect();
    format!("{t}\n[... {} more characters; --full shows all]", s.chars().count() - n)
}

fn unwrap_tags(s: &str) -> String {
    let mut t = s.trim().to_string();
    for tag in ["USER_REQUEST", "user_request"] {
        t = t.replace(&format!("<{tag}>"), "").replace(&format!("</{tag}>"), "");
    }
    t.trim().to_string()
}

fn read_lines(p: &Path) -> Vec<Json> {
    fs::read_to_string(p).unwrap_or_default().lines().filter_map(|l| json::parse(l.trim()).ok()).collect()
}

pub fn export(f: &Found, full: bool) -> Session {
    let lim = if full { 0 } else { 3000 };
    let mut s = Session { source: f.source.into(), id: f.id.clone(), paths: vec![f.path.clone()], ..Default::default() };
    match f.source {
        "claude" => claude(&mut s, &f.path, lim),
        "codex" => codex(&mut s, &f.path, lim),
        "kiro" => kiro(&mut s, &f.path, lim),
        "gorilla-opencode" => gorilla(&mut s, &f.path, lim),
        _ if f.path.extension().map_or(false, |e| e == "db") => antigravity_db(&mut s, &f.path, lim),
        _ => antigravity_jsonl(&mut s, &f.path, lim),
    }
    s
}

fn add_model(s: &mut Session, m: &str) {
    if !m.is_empty() && !s.models.iter().any(|x| x == m) {
        s.models.push(m.into());
    }
}

fn claude(s: &mut Session, p: &Path, lim: usize) {
    for j in read_lines(p) {
        let ty = j.get("type").s();
        if s.project.is_empty() { s.project = j.get("cwd").s().into(); }
        if s.created.is_empty() { s.created = j.get("timestamp").s().into(); }
        if ty == "summary" && s.title.is_empty() { s.title = j.get("summary").s().into(); }
        if ty == "ai-title" || ty == "custom-title" { s.title = j.get("title").text(); }
        if ty != "user" && ty != "assistant" { continue; }
        let m = j.get("message");
        add_model(s, m.get("model").s());
        let u = m.get("usage");
        s.tokens_in += (u.get("input_tokens").num().unwrap_or(0.0) + u.get("cache_read_input_tokens").num().unwrap_or(0.0) + u.get("cache_creation_input_tokens").num().unwrap_or(0.0)) as u64;
        s.tokens_out += u.get("output_tokens").num().unwrap_or(0.0) as u64;
        let when = j.get("timestamp").s().to_string();
        let c = m.get("content");
        if let Some(t) = c.str() {
            s.turns.push(Turn { role: ty.into(), when, text: cut(t, lim) });
            continue;
        }
        for part in c.arr() {
            let (role, text) = match part.get("type").s() {
                "text" => (ty.to_string(), part.get("text").text()),
                "thinking" => ("thinking".into(), part.get("thinking").text()),
                "tool_use" => ("tool call".into(), format!("{} {}", part.get("name").s(), part.get("input").dump())),
                "tool_result" => ("tool result".into(), match part.get("content") {
                    Json::Arr(a) => a.iter().map(|x| x.get("text").text()).collect::<Vec<_>>().join("\n"),
                    o => o.text(),
                }),
                _ => continue,
            };
            if text.trim().is_empty() { continue; }
            s.turns.push(Turn { role, when: when.clone(), text: cut(&text, lim) });
        }
    }
    if s.title.is_empty() {
        s.title = s.turns.iter().find(|t| t.role == "user").map(|t| t.text.lines().next().unwrap_or("").chars().take(80).collect()).unwrap_or_default();
    }
}

fn codex(s: &mut Session, p: &Path, lim: usize) {
    for j in read_lines(p) {
        let pl = j.get("payload");
        let when = j.get("timestamp").s().to_string();
        match j.get("type").s() {
            "session_meta" => {
                s.project = pl.get("cwd").s().into();
                s.created = pl.get("timestamp").s().into();
                s.id = pl.get("id").s().to_string();
            }
            "turn_context" => add_model(s, pl.get("model").s()),
            "event_msg" if pl.get("type").s() == "token_count" => {
                let u = pl.at("info.total_token_usage");
                if let Some(i) = u.get("input_tokens").num() { s.tokens_in = i as u64; }
                if let Some(o) = u.get("output_tokens").num() { s.tokens_out = o as u64; }
            }
            "response_item" => {
                let (role, text) = match pl.get("type").s() {
                    "message" => (pl.get("role").s().to_string(), pl.get("content").arr().iter().map(|c| c.get("text").text()).collect::<Vec<_>>().join("\n")),
                    "reasoning" => ("thinking".into(), pl.get("summary").arr().iter().map(|c| c.get("text").text()).collect::<Vec<_>>().join("\n")),
                    "function_call" | "custom_tool_call" | "local_shell_call" => ("tool call".into(), format!("{} {}", pl.get("name").s(), { let a = pl.get("arguments"); if a.is_null() { pl.get("input").text() } else { a.text() } })),
                    "function_call_output" | "custom_tool_call_output" => ("tool result".into(), pl.get("output").text()),
                    _ => continue,
                };
                if role == "developer" || text.trim().is_empty() { continue; }
                s.turns.push(Turn { role, when, text: cut(&text, lim) });
            }
            _ => {}
        }
    }
    s.title = s.turns.iter().find(|t| t.role == "user" && !t.text.starts_with('<')).map(|t| t.text.chars().take(80).collect()).unwrap_or_default();
}

fn kiro(s: &mut Session, dir: &Path, lim: usize) {
    if let Ok(j) = json::parse(&fs::read_to_string(dir.join("session.json")).unwrap_or_default()) {
        s.title = j.get("title").text();
        s.project = j.get("workspacePaths").arr().iter().map(|x| x.text()).collect::<Vec<_>>().join(", ");
        s.created = j.get("createdAt").text();
        add_model(s, j.get("agentMode").s());
    }
    let mut files = Vec::new();
    walk(dir, 3, &mut |p, d| if !d && name(p) != "session.json" { files.push(p.to_path_buf()) });
    files.sort();
    for f in files {
        for j in read_lines(&f) {
            let pl = if j.get("payload").is_null() { &j } else { j.get("payload") };
            let role = [pl.get("role"), pl.get("type"), j.get("type")].iter().map(|x| x.s()).find(|x| !x.is_empty()).unwrap_or("entry").to_string();
            let c = pl.get("content");
            let text = match c {
                Json::Arr(a) => a.iter().map(|x| if x.get("text").is_null() { x.text() } else { x.get("text").text() }).collect::<Vec<_>>().join("\n"),
                Json::Null => pl.dump(),
                o => o.text(),
            };
            s.turns.push(Turn { role, when: j.get("timestamp").text(), text: cut(&text, lim) });
        }
        s.paths.push(f);
    }
    if s.turns.is_empty() {
        s.notes.push("Kiro keeps only metadata in this folder; no message file was found next to session.json".into());
    }
}

fn gorilla(s: &mut Session, p: &Path, lim: usize) {
    let db = p.parent().map(Path::to_path_buf).unwrap_or_default();
    s.paths = vec![db.clone()];
    let Ok(d) = Db::open(&db) else { s.notes.push("cannot open database".into()); return };
    if let Some(t) = d.table("sessions") {
        if let Some(r) = d.select(&t, usize::MAX).into_iter().find(|r| r.get("id").map(|v| v.text()) == Some(s.id.clone())) {
            let g = |k: &str| r.get(k).map(|v| v.text()).unwrap_or_default();
            s.title = g("title");
            s.project = g("started_in");
            s.created = g("created_at");
            s.tokens_in = g("prompt_tokens").parse().unwrap_or(0);
            s.tokens_out = g("completion_tokens").parse().unwrap_or(0);
            if !g("parent_session_id").is_empty() { s.notes.push(format!("parent session {}", g("parent_session_id"))); }
        }
    }
    let Some(t) = d.table("messages") else { return };
    let mut rows: Vec<_> = d.select(&t, usize::MAX).into_iter().filter(|r| r.get("session_id").map(|v| v.text()) == Some(s.id.clone())).collect();
    rows.sort_by_key(|r| (r.get("created_at").map(Val::int).unwrap_or(0), r.get("_rowid").map(Val::int).unwrap_or(0)));
    for r in rows {
        let role = r.get("role").map(|v| v.text()).unwrap_or_default();
        add_model(s, &r.get("model").map(|v| v.text()).unwrap_or_default());
        let when = r.get("created_at").map(|v| v.text()).unwrap_or_default();
        let parts = json::parse(&r.get("parts").map(|v| v.text()).unwrap_or_default()).unwrap_or(Json::Null);
        for part in parts.arr() {
            let dt = part.get("data");
            let (rl, text) = match part.get("type").s() {
                "text" => (role.clone(), dt.get("text").text()),
                "reasoning" => ("thinking".into(), dt.get("thinking").text()),
                "tool_call" => ("tool call".into(), format!("{} {}", dt.get("name").s(), dt.get("input").text())),
                "tool_result" => (if dt.get("is_error") == &Json::Bool(true) { "tool error".into() } else { "tool result".into() }, dt.get("content").text()),
                _ => continue,
            };
            if text.trim().is_empty() { continue; }
            s.turns.push(Turn { role: rl, when: when.clone(), text: cut(&text, lim) });
        }
    }
}

fn antigravity_jsonl(s: &mut Session, p: &Path, lim: usize) {
    for j in read_lines(p) {
        let when = j.get("created_at").s().to_string();
        if s.created.is_empty() { s.created = when.clone(); }
        match j.get("type").s() {
            "USER_INPUT" => s.turns.push(Turn { role: "user".into(), when, text: cut(&unwrap_tags(j.get("content").s()), lim) }),
            "PLANNER_RESPONSE" => {
                add_model(s, j.get("model").s());
                s.tokens_in += (j.get("input_tokens").num().unwrap_or(0.0) + j.get("cache_read_tokens").num().unwrap_or(0.0)) as u64;
                s.tokens_out += j.get("output_tokens").num().unwrap_or(0.0) as u64;
                let th = j.get("thinking").text();
                if !th.trim().is_empty() { s.turns.push(Turn { role: "thinking".into(), when: when.clone(), text: cut(&th, lim) }); }
                let c = j.get("content").text();
                if !c.trim().is_empty() { s.turns.push(Turn { role: "assistant".into(), when: when.clone(), text: cut(&c, lim) }); }
                for tc in j.get("tool_calls").arr() {
                    s.turns.push(Turn { role: "tool call".into(), when: when.clone(), text: cut(&format!("{} {}", tc.get("name").s(), tc.get("args").dump()), lim) });
                }
            }
            "SYSTEM_MESSAGE" => {}
            other => {
                let c = j.get("content").text();
                if !c.trim().is_empty() { s.turns.push(Turn { role: if other == "GENERIC" { "tool result".into() } else { other.to_lowercase() }, when, text: cut(&c, lim) }); }
            }
        }
    }
    s.title = s.turns.iter().find(|t| t.role == "user").map(|t| t.text.lines().next().unwrap_or("").chars().take(80).collect()).unwrap_or_default();
    // The conversation database next door holds the workspace.
    let root = p.ancestors().nth(5).map(Path::to_path_buf).unwrap_or_default();
    let db = root.join("conversations").join(format!("{}.db", s.id));
    if db.is_file() {
        if let Some(w) = workspace(&db) { s.project = w; }
        s.paths.push(db);
    }
}

fn workspace(db: &Path) -> Option<String> {
    let d = Db::open(db).ok()?;
    for t in d.tables() {
        if !t.name.contains("meta") { continue; }
        for r in d.rows(t.root, 50) {
            for v in r.1 {
                let mut strs = Vec::new();
                match &v { Val::Blob(b) => sqlite::proto_strings(b, 0, &mut strs), Val::Text(x) => strs.push(x.clone()), _ => {} }
                if let Some(u) = strs.iter().find(|x| x.starts_with("file:///")) {
                    return Some(u.trim_start_matches("file:///").replace("%3A", ":").replace("%20", " "));
                }
            }
        }
    }
    None
}

fn antigravity_db(s: &mut Session, p: &Path, lim: usize) {
    s.project = workspace(p).unwrap_or_default();
    let Ok(d) = Db::open(p) else { s.notes.push("cannot open database".into()); return };
    let Some(t) = d.table("steps") else { s.notes.push("no steps table".into()); return };
    let mut rows = d.select(&t, usize::MAX);
    rows.sort_by_key(|r| r.get("idx").map(Val::int).unwrap_or(0));
    for r in rows {
        let kind = r.get("step_type").map(|v| v.text()).unwrap_or_default();
        let mut strs = Vec::new();
        if let Some(b) = r.get("step_payload") { sqlite::proto_strings(&b.bytes(), 0, &mut strs); }
        strs.dedup();
        let text: Vec<String> = strs.into_iter().filter(|x| x.chars().any(|c| c.is_alphabetic()) && !(x.len() == 36 && x.matches('-').count() == 4)).collect();
        if text.is_empty() { continue; }
        let joined = unwrap_tags(&text.join("\n"));
        if s.title.is_empty() && joined.len() > 8 { s.title = joined.lines().next().unwrap_or("").chars().take(80).collect(); }
        s.turns.push(Turn { role: format!("step {kind}"), when: String::new(), text: cut(&joined, lim) });
    }
    s.notes.push("decoded from the protobuf step payloads (strings only); the brain transcript jsonl, where present, is richer".into());
}

pub fn markdown(s: &Session) -> String {
    let mut o = format!("# Session {}\n\n", s.id);
    let row = |o: &mut String, k: &str, v: &str| if !v.is_empty() { o.push_str(&format!("- **{k}:** {v}\n")) };
    row(&mut o, "Source", &s.source);
    row(&mut o, "Title", &s.title);
    row(&mut o, "Project", &s.project);
    row(&mut o, "Created", &s.created);
    row(&mut o, "Models", &s.models.join(", "));
    if s.tokens_in + s.tokens_out > 0 { row(&mut o, "Tokens", &format!("{} in, {} out", s.tokens_in, s.tokens_out)); }
    row(&mut o, "Turns", &s.turns.len().to_string());
    for p in &s.paths { row(&mut o, "Read from", &p.display().to_string()); }
    for n in &s.notes { row(&mut o, "Note", n); }
    for t in &s.turns {
        o.push_str(&format!("\n## {}{}\n\n{}\n", t.role, if t.when.is_empty() { String::new() } else { format!(" · {}", t.when) }, t.text.trim_end()));
    }
    o
}
