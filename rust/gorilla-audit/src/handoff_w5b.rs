//! G17.29 wave 5, `handoff`: the READ side of fieldkit/handoff.py in Rust, std only. `handoff --list` and the
//! `--dry-run` preview (find the session, read it, build the card, show the policy and the command). Nothing is
//! launched, no card is kept, nothing is asked: a launch, a kept card and a typed "yes" stay in the Python verb.
//! The Rust verb never prompts: a missing --provider is an error, as the Python verb does when stdin is not a terminal.

use std::collections::{BTreeMap, BTreeSet, HashMap, VecDeque};
use std::fs;
use std::path::{Path, PathBuf};
use std::time::UNIX_EPOCH;

use crate::json::{self, Json};
use crate::sqlite::{Db, Val};

pub const HELP: &str = "gorilla-audit handoff: the read side of `fieldkit handoff`, no model, no network, nothing launched\n\
  handoff --list [-p PROJECT] [--provider P] [--day YYYY-MM-DD] [--limit N] [--offset N] [--json]\n\
  handoff QUERY|--file F|--use-card CARD.md --dry-run --provider P [--model M] [--light-model M] [--thinking low|medium|high]\n\
          [--economy|--no-economy] [-p PROJECT] [--approve] [--json]\n\
  QUERY is a session id, a name part, or title words. --home DIR reads another home folder.\n\
  handoff now | now-of SECS [MICROS] | local-json [--cwd D] [--also D] | terms [re|configured] [--local FILE]   the clock, the local settings file, the private words\n\
  handoff redact [FILE|-] [--home D] [--local FILE] | redact-card [FILE|-]   the text or the card with secrets, paths and private words replaced\n\
  handoff lmstudio-models [--url URL]   the model ids the local server offers\n\
  A real launch (no --dry-run) stays in `fieldkit handoff`: it writes the card and starts the other agent.\n";

const LEVELS: [&str; 3] = ["low", "medium", "high"];
const PROVIDERS: [&str; 6] = ["antigravity", "claude", "opencode", "codex", "kiro", "lmstudio"];
const SKIP_DIRS: [&str; 9] = ["node_modules", "Cache", "CachedData", "Code Cache", "GPUCache", "logs", "blob_storage", "brain", ".git"];
const SESSION_SUFFIXES: [&str; 6] = [".jsonl", ".json", ".chat", ".db", ".vscdb", ".pb"];
const STOP: [&str; 18] = ["the", "and", "that", "has", "can", "what", "exactly", "does", "with", "for", "you", "are", "this", "how", "its", "was", "have", "from"];

fn s(x: &str) -> Json { Json::Str(x.to_string()) }
fn obj(v: Vec<(&str, Json)>) -> Json { Json::Obj(v.into_iter().map(|(k, x)| (k.to_string(), x)).collect()) }
fn take(x: &str, k: usize) -> String { x.chars().take(k).collect() }
fn tail(x: &str, k: usize) -> String { let n = x.chars().count(); x.chars().skip(n.saturating_sub(k)).collect() }

// ---------- Python-shaped text ----------

pub(crate) fn truthy(j: &Json) -> bool {
    match j { Json::Null => false, Json::Bool(b) => *b, Json::Num(n) => *n != 0.0, Json::Str(x) => !x.is_empty(), Json::Arr(a) => !a.is_empty(), Json::Obj(o) => !o.is_empty() }
}
pub(crate) fn has(o: &Json, k: &str) -> bool { o.keys().contains(&k) }
fn num_text(n: f64) -> String { if n.fract() == 0.0 && n.abs() < 1e15 { format!("{}", n as i64) } else { format!("{n}") } }
/// str(x) of a JSON value as Python prints it in an f-string.
pub(crate) fn pystr(j: &Json) -> String {
    match j { Json::Null => "None".into(), Json::Bool(b) => if *b { "True".into() } else { "False".into() }, Json::Num(n) => num_text(*n), Json::Str(x) => x.clone(), other => pydump(other) }
}
fn quote(o: &mut String, x: &str) {
    o.push('"');
    for c in x.chars() {
        match c {
            '"' => o.push_str("\\\""), '\\' => o.push_str("\\\\"), '\n' => o.push_str("\\n"), '\r' => o.push_str("\\r"), '\t' => o.push_str("\\t"),
            '\u{8}' => o.push_str("\\b"), '\u{c}' => o.push_str("\\f"),
            c if (c as u32) < 0x20 => o.push_str(&format!("\\u{:04x}", c as u32)),
            c => o.push(c),
        }
    }
    o.push('"');
}
/// json.dumps(x, ensure_ascii=False): separators ", " and ": ".
pub(crate) fn pydump(j: &Json) -> String {
    let mut o = String::new();
    fn w(j: &Json, o: &mut String) {
        match j {
            Json::Null => o.push_str("null"), Json::Bool(b) => o.push_str(if *b { "true" } else { "false" }), Json::Num(n) => o.push_str(&num_text(*n)),
            Json::Str(x) => quote(o, x),
            Json::Arr(a) => { o.push('['); for (i, v) in a.iter().enumerate() { if i > 0 { o.push_str(", "); } w(v, o); } o.push(']'); }
            Json::Obj(m) => { o.push('{'); for (i, (k, v)) in m.iter().enumerate() { if i > 0 { o.push_str(", "); } quote(o, k); o.push_str(": "); w(v, o); } o.push('}'); }
        }
    }
    w(j, &mut o);
    o
}
fn short(j: &Json, n: usize) -> String { match j { Json::Str(x) => take(x, n), other => take(&pydump(other), n) } }

// ---------- time ----------

fn civil(days: i64) -> (i64, u32, u32) {
    let z = days + 719468;
    let era = z.div_euclid(146097);
    let doe = z.rem_euclid(146097);
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = (doy - (153 * mp + 2) / 5 + 1) as u32;
    let m = if mp < 10 { mp + 3 } else { mp - 9 } as u32;
    (if m <= 2 { yoe + era * 400 + 1 } else { yoe + era * 400 }, m, d)
}
/// datetime.fromtimestamp(t, utc).isoformat()
fn iso_ts(t: f64) -> String {
    let mut secs = t.floor() as i64;
    let mut us = ((t - t.floor()) * 1e6).round() as i64;
    if us >= 1_000_000 { secs += 1; us -= 1_000_000; }
    let (y, mo, d) = civil(secs.div_euclid(86400));
    let r = secs.rem_euclid(86400);
    let base = format!("{:04}-{:02}-{:02}T{:02}:{:02}:{:02}", y, mo, d, r / 3600, r % 3600 / 60, r % 60);
    if us > 0 { format!("{base}.{us:06}+00:00") } else { format!("{base}+00:00") }
}

#[repr(C)]
#[derive(Default)]
struct Tm { sec: i32, min: i32, hour: i32, mday: i32, mon: i32, year: i32, wday: i32, yday: i32, isdst: i32 }
#[cfg(windows)]
extern "C" { fn _localtime64_s(tm: *mut Tm, t: *const i64) -> i32; }
#[cfg(unix)]
#[repr(C)]
struct TmU { sec: i32, min: i32, hour: i32, mday: i32, mon: i32, year: i32, wday: i32, yday: i32, isdst: i32, gmtoff: i64, zone: *const u8 }
#[cfg(unix)]
extern "C" { fn localtime_r(t: *const i64, tm: *mut TmU) -> *mut TmU; }

/// The local calendar fields (year, month, day, hour, minute, second) of an epoch second; UTC when the system gives none.
pub(crate) fn local_parts(secs: i64) -> (i64, u32, u32, u32, u32, u32) {
    #[cfg(windows)]
    unsafe {
        let mut tm = Tm::default();
        if _localtime64_s(&mut tm, &secs) == 0 { return (tm.year as i64 + 1900, tm.mon as u32 + 1, tm.mday as u32, tm.hour as u32, tm.min as u32, tm.sec as u32); }
    }
    #[cfg(unix)]
    unsafe {
        let mut tm = TmU { sec: 0, min: 0, hour: 0, mday: 0, mon: 0, year: 0, wday: 0, yday: 0, isdst: 0, gmtoff: 0, zone: std::ptr::null() };
        if !localtime_r(&secs, &mut tm).is_null() { return (tm.year as i64 + 1900, tm.mon as u32 + 1, tm.mday as u32, tm.hour as u32, tm.min as u32, tm.sec as u32); }
    }
    let (y, m, d) = civil(secs.div_euclid(86400));
    let r = secs.rem_euclid(86400);
    (y, m, d, (r / 3600) as u32, (r % 3600 / 60) as u32, (r % 60) as u32)
}

fn mtime_of(p: &Path) -> Option<f64> {
    let d = fs::metadata(p).ok()?.modified().ok()?.duration_since(UNIX_EPOCH).ok()?;
    Some(d.as_secs() as f64 + d.subsec_nanos() as f64 / 1e9)
}

// ---------- the home folder, paths ----------

struct Ctx { home: PathBuf, json: bool }

impl Ctx {
    fn say(&self, t: &str) { if self.json { eprintln!("{t}"); } else { println!("{t}"); } }
    fn tilde(&self, x: &str) -> String {
        let h = self.home.to_string_lossy().to_string();
        let mut v: Vec<String> = vec![h.clone(), h.replace('\\', "/"), h.replace('\\', "\\\\")];
        v.retain(|x| !x.is_empty());
        v.sort(); v.dedup();
        v.sort_by(|a, b| b.len().cmp(&a.len()));
        let mut o = x.to_string();
        for h in v { o = o.replace(&h, "~"); }
        o
    }
}

fn is_uuid(x: &str) -> bool {
    let b = x.as_bytes();
    b.len() == 36 && b.iter().enumerate().all(|(i, c)| if matches!(i, 8 | 13 | 18 | 23) { *c == b'-' } else { c.is_ascii_hexdigit() })
}
fn find_uuid(x: &str) -> Option<&str> {
    let b = x.as_bytes();
    if b.len() < 36 { return None; }
    (0..=b.len() - 36).find(|&i| x.is_char_boundary(i) && x.is_char_boundary(i + 36) && is_uuid(&x[i..i + 36])).map(|i| &x[i..i + 36])
}
fn session_id(p: &Path) -> String {
    let stem = p.file_stem().map(|x| x.to_string_lossy().to_string()).unwrap_or_default();
    if let Some(m) = find_uuid(&stem) { return m.to_string(); }
    let parts: Vec<String> = p.parent().map(|d| d.components().map(|c| c.as_os_str().to_string_lossy().to_string()).collect()).unwrap_or_default();
    for part in parts.iter().rev() { if let Some(m) = find_uuid(part) { return m.to_string(); } }
    stem
}
fn suffix(p: &Path) -> String { p.extension().map(|e| format!(".{}", e.to_string_lossy())).unwrap_or_default() }
fn name_of(p: &Path) -> String { p.file_name().map(|x| x.to_string_lossy().to_string()).unwrap_or_default() }
fn basename(p: &str) -> &str {
    let cut = if cfg!(windows) { p.rfind(|c| c == '/' || c == '\\') } else { p.rfind('/') };
    cut.map_or(p, |i| &p[i + 1..])
}

fn storage_roots(c: &Ctx) -> Vec<(&'static str, PathBuf)> {
    let h = &c.home;
    let r: Vec<(&'static str, PathBuf)> = vec![
        ("antigravity", h.join(".gemini").join("antigravity-cli")), ("antigravity", h.join(".gemini").join("antigravity-ide")),
        ("antigravity", h.join(".gemini").join("antigravity")), ("claude", h.join(".claude").join("projects")),
        ("kiro", h.join(".kiro").join("sessions")), ("codex", h.join(".codex").join("sessions")),
        ("lmstudio", h.join(".lmstudio").join("conversations")), ("lmstudio", h.join(".cache").join("lm-studio").join("conversations")),
    ];
    r.into_iter().map(|(a, p)| (a, if a == "antigravity" { p.join("conversations") } else { p })).filter(|(_, p)| p.exists()).collect()
}

fn agent_transcript(brain: &Path) -> Option<PathBuf> {
    [brain.join(".system_generated").join("logs").join("transcript.jsonl"), brain.join("transcript.jsonl")].into_iter().find(|p| p.is_file())
}

pub(crate) fn decode_ignore(b: &[u8]) -> String {
    let mut o = String::new();
    let mut rest = b;
    loop {
        match std::str::from_utf8(rest) {
            Ok(t) => { o.push_str(t); return o; }
            Err(e) => {
                let (ok, bad) = rest.split_at(e.valid_up_to());
                o.push_str(std::str::from_utf8(ok).unwrap_or(""));
                let skip = e.error_len().unwrap_or(bad.len());
                rest = &bad[skip..];
            }
        }
    }
}

/// What Python's text mode gives for a file read with read_text(): "\r\n" and a lone "\r" both become "\n".
fn universal(t: &str) -> String { t.replace("\r\n", "\n").replace('\r', "\n") }

fn read_haystack(p: &Path) -> String {
    use std::io::{Read, Seek, SeekFrom};
    let Ok(mut f) = fs::File::open(p) else { return String::new() };
    let Ok(size) = f.metadata().map(|m| m.len()) else { return String::new() };
    let mut head = Vec::new();
    if (&mut f).take(1_000_000).read_to_end(&mut head).is_err() { return String::new(); }
    let mut tl = Vec::new();
    if size > 1_500_000 && (f.seek(SeekFrom::End(-500_000)).is_err() || f.read_to_end(&mut tl).is_err()) { return String::new(); }
    let mut all = head;
    all.push(b'\n');
    all.extend(tl);
    decode_ignore(&all).to_lowercase()
}

struct Sess { agent: &'static str, path: PathBuf, mtime: f64 }

fn iter_session_files(c: &Ctx, project: Option<&str>) -> Vec<Sess> {
    let mut found = Vec::new();
    for (agent, root) in storage_roots(c) {
        let mut stack = vec![root.clone()];
        while let Some(dir) = stack.pop() {
            let Ok(rd) = fs::read_dir(&dir) else { continue };
            for e in rd.flatten() {
                let Ok(ft) = e.file_type() else { continue };
                let name = e.file_name().to_string_lossy().to_string();
                if ft.is_dir() { if !SKIP_DIRS.contains(&name.as_str()) { stack.push(e.path()); } continue; }
                let mut p = e.path();
                if !SESSION_SUFFIXES.contains(&suffix(&p).as_str()) { continue; }
                let stem = p.file_stem().map(|x| x.to_string_lossy().to_string()).unwrap_or_default();
                if agent == "antigravity" {
                    if !is_uuid(&stem) { continue; }
                    if let Some(t) = agent_transcript(&root.parent().unwrap_or(&root).join("brain").join(&stem)) { p = t; }
                }
                if agent == "claude" && (suffix(&p) != ".jsonl" || !is_uuid(&stem)) { continue; }
                if let Some(pr) = project {
                    let pl = pr.to_lowercase();
                    if !p.to_string_lossy().to_lowercase().contains(&pl) && !read_haystack(&p).contains(&pl) { continue; }
                }
                let Some(m) = mtime_of(&p) else { continue };
                found.push(Sess { agent, path: p, mtime: m });
            }
        }
    }
    found.sort_by(|a, b| b.mtime.partial_cmp(&a.mtime).unwrap_or(std::cmp::Ordering::Equal).then_with(|| a.path.to_string_lossy().cmp(&b.path.to_string_lossy())));
    found
}

// ---------- scoring a title (difflib's ratio, as Python) ----------

fn longest(a: &[u8], b: &[u8], b2j: &HashMap<u8, Vec<usize>>, alo: usize, ahi: usize, blo: usize, bhi: usize) -> (usize, usize, usize) {
    let (mut besti, mut bestj, mut best) = (alo, blo, 0usize);
    let mut j2len: HashMap<usize, usize> = HashMap::new();
    for i in alo..ahi {
        let mut new: HashMap<usize, usize> = HashMap::new();
        if let Some(js) = b2j.get(&a[i]) {
            for &j in js {
                if j < blo { continue; }
                if j >= bhi { break; }
                let k = if j == 0 { 0 } else { *j2len.get(&(j - 1)).unwrap_or(&0) } + 1;
                new.insert(j, k);
                if k > best { besti = i + 1 - k; bestj = j + 1 - k; best = k; }
            }
        }
        j2len = new;
    }
    let _ = b;
    (besti, bestj, best)
}
fn ratio(a: &[u8], b: &[u8]) -> f64 {
    if a.len() + b.len() == 0 { return 1.0; }
    let mut b2j: HashMap<u8, Vec<usize>> = HashMap::new();
    for (j, c) in b.iter().enumerate() { b2j.entry(*c).or_default().push(j); }
    let mut queue = vec![(0usize, a.len(), 0usize, b.len())];
    let mut m = 0usize;
    while let Some((alo, ahi, blo, bhi)) = queue.pop() {
        let (i, j, k) = longest(a, b, &b2j, alo, ahi, blo, bhi);
        if k > 0 {
            m += k;
            if alo < i && blo < j { queue.push((alo, i, blo, j)); }
            if i + k < ahi && j + k < bhi { queue.push((i + k, ahi, j + k, bhi)); }
        }
    }
    2.0 * m as f64 / (a.len() + b.len()) as f64
}
fn words3(x: &str) -> Vec<String> {
    let mut out = Vec::new();
    let mut cur = String::new();
    for c in x.chars() {
        if c.is_ascii_lowercase() || c.is_ascii_digit() { cur.push(c); } else { if cur.len() >= 3 { out.push(std::mem::take(&mut cur)); } cur.clear(); }
    }
    if cur.len() >= 3 { out.push(cur); }
    out
}
fn score_title(query: &str, hay: &str) -> f64 {
    let ql = query.to_lowercase();
    let toks: Vec<String> = words3(&ql).into_iter().filter(|t| !STOP.contains(&t.as_str())).collect();
    if toks.is_empty() { return 0.0; }
    if hay.contains(&ql) { return 1.0; }
    let mut words: Option<Vec<String>> = None;
    let mut hits = 0.0;
    for t in &toks {
        if hay.contains(t.as_str()) { hits += 1.0; continue; }
        let w = words.get_or_insert_with(|| {
            let set: BTreeSet<String> = words3(&take(hay, 400_000)).into_iter().collect();
            set.into_iter().take(20_000).collect()
        });
        if w.iter().any(|x| ratio(x.as_bytes(), t.as_bytes()) >= 0.84) { hits += 0.8; }
    }
    hits / toks.len() as f64
}

fn codex_titles(c: &Ctx) -> HashMap<String, String> {
    let mut m = HashMap::new();
    let Ok(b) = fs::read(c.home.join(".codex").join("session_index.jsonl")) else { return m };
    for line in decode_ignore(&b).lines() {
        let Ok(r) = json::parse(line) else { continue };
        if let Json::Str(t) = r.get("thread_name") { m.insert(pystr(r.get("id")), t.clone()); }
    }
    m
}

struct Match { agent: &'static str, path: PathBuf, score: f64 }

fn find_sessions(c: &Ctx, query: &str, project: Option<&str>, limit: usize) -> Vec<Match> {
    let files = iter_session_files(c, project);
    let q = query.to_lowercase();
    let by_name: Vec<Match> = files.iter().filter(|f| q == session_id(&f.path).to_lowercase() || name_of(&f.path).to_lowercase().contains(&q))
        .map(|f| Match { agent: f.agent, path: f.path.clone(), score: 1.0 }).collect();
    if !by_name.is_empty() { return by_name.into_iter().take(limit).collect(); }
    if is_uuid(query) { return vec![]; }
    let titles = codex_titles(c);
    let mut scored: Vec<(Match, f64)> = Vec::new();
    for f in &files {
        let title = if f.agent == "codex" { titles.get(&session_id(&f.path)).cloned().unwrap_or_default() } else { String::new() };
        let mut sc = if title.is_empty() { 0.0 } else { score_title(query, &title.to_lowercase()) };
        if sc < 1.0 { sc = sc.max(score_title(query, &read_haystack(&f.path))); }
        if sc >= 0.7 { scored.push((Match { agent: f.agent, path: f.path.clone(), score: sc }, f.mtime)); }
    }
    scored.sort_by(|a, b| b.0.score.partial_cmp(&a.0.score).unwrap().then(b.1.partial_cmp(&a.1).unwrap()));
    scored.into_iter().map(|x| x.0).take(limit).collect()
}

fn find_brain_dir(c: &Ctx, sid: &str) -> Option<PathBuf> {
    for (_, root) in storage_roots(c) {
        for base in [Some(root.as_path()), root.parent()].into_iter().flatten() {
            let d = base.join("brain").join(sid);
            if d.is_dir() { return Some(d); }
        }
    }
    None
}

// ---------- parsing a session ----------

fn content_text(content: &Json, tools: &mut Vec<String>) -> String {
    let list: Vec<&Json> = match content {
        Json::Str(x) => return x.clone(),
        Json::Obj(_) => vec![content],
        Json::Arr(a) => a.iter().collect(),
        _ => return String::new(),
    };
    let mut parts: Vec<String> = Vec::new();
    for it in list {
        match it {
            Json::Str(x) => parts.push(x.clone()),
            Json::Obj(_) => {
                let t = if has(it, "type") { pystr(it.get("type")) } else { String::new() };
                if matches!(t.as_str(), "tool_use" | "function_call" | "tool_call") {
                    let a = if truthy(it.get("input")) { it.get("input") } else if truthy(it.get("arguments")) { it.get("arguments") } else { &Json::Str(String::new()) };
                    tools.push(format!("{}({})", pystr(it.get("name")), short(a, 120)));
                } else if matches!(t.as_str(), "thinking" | "reasoning" | "tool_result" | "function_call_output") { continue; }
                else if let Json::Str(x) = it.get("text") { parts.push(x.clone()); }
            }
            _ => {}
        }
    }
    parts.join("\n")
}

pub(crate) fn pytrim(x: &str) -> &str { x.trim_matches(|c: char| c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c)) }

struct Rec { role: String, text: String, tools: Vec<String>, cwd: String }

fn extract_record(o: &Json) -> Rec {
    let mut tools = Vec::new();
    let msg = o.get("message");
    let inner: &Json = if matches!(msg, Json::Obj(_)) { msg } else if matches!(o.get("payload"), Json::Obj(_)) { o.get("payload") } else { o };
    let role_j = [inner.get("role"), o.get("role"), o.get("type")].into_iter().find(|j| truthy(j));
    let mut role = role_j.map(pystr).unwrap_or_else(|| "event".into());
    if matches!(pystr(inner.get("type")).as_str(), "function_call" | "tool_call") && has(inner, "type") {
        let a = if has(inner, "arguments") { inner.get("arguments") } else { &Json::Str(String::new()) };
        let a = if truthy(a) { a.clone() } else { Json::Str(String::new()) };
        tools.push(format!("{}({})", pystr(inner.get("name")), short(&a, 120)));
    }
    let content: Json = if has(inner, "content") { inner.get("content").clone() }
        else if has(inner, "text") { inner.get("text").clone() }
        else if has(o, "content") { o.get("content").clone() }
        else if let Json::Str(m) = msg { Json::Str(m.clone()) } else { Json::Str(String::new()) };
    let mut text = pytrim(&content_text(&content, &mut tools)).to_string();
    if role == "USER_INPUT" {
        role = "user".into();
        let head = text.split("</USER_REQUEST>").next().unwrap_or("").to_string();
        text = pytrim(head.strip_prefix("<USER_REQUEST>").unwrap_or(&head)).to_string();
    } else if role == "PLANNER_RESPONSE" { role = "assistant".into(); }
    if let Json::Arr(tc) = inner.get("tool_calls") { for t in tc { tools.push(short(t, 150)); } }
    let cwd = [o.get("cwd"), inner.get("cwd")].into_iter().find(|j| truthy(j)).cloned().unwrap_or(Json::Str(String::new()));
    Rec { role, text, tools, cwd: if let Json::Str(x) = cwd { x } else { String::new() } }
}

#[derive(Clone)]
struct Msg { role: String, content: String }

struct Collector { msgs: VecDeque<Msg>, tools: VecDeque<String>, first_user: String, cwd: String, any_role: VecDeque<Msg> }
impl Collector {
    fn new() -> Self { Collector { msgs: VecDeque::new(), tools: VecDeque::new(), first_user: String::new(), cwd: String::new(), any_role: VecDeque::new() } }
    fn add(&mut self, o: &Json) {
        if !matches!(o, Json::Obj(_)) { return; }
        let r = extract_record(o);
        for t in r.tools { self.tools.push_back(t); if self.tools.len() > 30 { self.tools.pop_front(); } }
        if !r.cwd.is_empty() { self.cwd = r.cwd; }
        if r.text.is_empty() || r.text.starts_with("<system-reminder") || r.text.starts_with("<environment_context") { return; }
        let m = Msg { role: r.role.clone(), content: r.text.clone() };
        self.any_role.push_back(m.clone());
        if self.any_role.len() > 40 { self.any_role.pop_front(); }
        let rl = r.role.to_lowercase();
        if matches!(rl.as_str(), "user" | "assistant" | "human" | "ai") {
            self.msgs.push_back(m);
            if self.msgs.len() > 40 { self.msgs.pop_front(); }
            if self.first_user.is_empty() && matches!(rl.as_str(), "user" | "human") { self.first_user = r.text; }
        }
    }
}

fn find_msg_list<'a>(o: &'a Json, depth: usize) -> Option<&'a [Json]> {
    if depth > 4 { return None; }
    if let Json::Arr(a) = o { if !a.is_empty() && a.iter().take(5).all(|x| matches!(x, Json::Obj(_))) { return Some(a); } }
    if let Json::Obj(m) = o {
        for k in ["messages", "history", "chat", "conversation", "turns", "items"] {
            if let Some((_, v)) = m.iter().find(|(kk, _)| kk == k) { if let Some(r) = find_msg_list(v, depth + 1) { return Some(r); } }
        }
        for (_, v) in m { if matches!(v, Json::Obj(_) | Json::Arr(_)) { if let Some(r) = find_msg_list(v, depth + 1) { return Some(r); } } }
    }
    None
}

struct Parsed { messages: Vec<Msg>, tools: Vec<String>, goal: String, cwd: String }

fn sys_msg(role: &str, content: &str) -> Json { obj(vec![("role", s(role)), ("content", s(content))]) }

fn like_any(k: &str) -> bool { let l = k.to_ascii_lowercase(); ["chat", "agent", "conversation", "session"].iter().any(|w| l.contains(w)) }

fn parse_sqlite(p: &Path, c: &mut Collector) {
    let db = match Db::open(p) { Ok(d) => d, Err(e) => { c.add(&sys_msg("system", &format!("sqlite open failed: {e}"))); return; } };
    for t in db.tables() {
        let tcols: Vec<&String> = t.cols.iter().filter(|x| { let l = x.to_lowercase(); ["content", "text", "message", "body", "prompt", "payload", "value"].iter().any(|k| l.contains(k)) }).collect();
        if tcols.is_empty() { continue; }
        let mut rows = db.select(&t, usize::MAX);
        if t.name == "ItemTable" && t.cols.iter().any(|x| x == "key") {
            rows.retain(|r| r.get("key").map(|v| like_any(&v.text())).unwrap_or(false));
        }
        rows.sort_by_key(|r| if let Some(Val::Int(i)) = r.get("_rowid") { *i } else { 0 });
        rows.truncate(200);
        let skip = rows.len().saturating_sub(15);
        for r in rows.iter().skip(skip) {
            for col in &tcols {
                let v = match r.get(col.as_str()) { Some(Val::Text(x)) => x.clone(), Some(Val::Blob(b)) => decode_ignore(b), _ => continue };
                if v.trim().is_empty() { continue; }
                let parsed = json::parse(&v).ok();
                match parsed.as_ref().and_then(|j| find_msg_list(j, 0)) {
                    Some(recs) => { let sk = recs.len().saturating_sub(20); for x in &recs[sk..] { c.add(x); } }
                    None => c.add(&sys_msg(&t.name, &tail(&v, 800))),
                }
            }
        }
    }
}

fn parse_file(p: &Path) -> Parsed {
    let mut c = Collector::new();
    match suffix(p).as_str() {
        ".jsonl" => if let Ok(b) = fs::read(p) { for line in decode_ignore(&b).lines() { let l = pytrim(line); if !l.is_empty() { if let Ok(j) = json::parse(l) { c.add(&j); } } } },
        ".json" | ".chat" => match fs::read(p) {
            Ok(b) => match json::parse(&decode_ignore(&b)) {
                Ok(data) => {
                    if let Some(l) = find_msg_list(&data, 0) { for r in l { c.add(r); } }
                    if c.any_role.is_empty() { c.add(&sys_msg("json_dump", &take(&pydump(&data), 2000))); }
                }
                Err(e) => c.add(&sys_msg("system", &format!("parse warning: {e}"))),
            },
            Err(e) => c.add(&sys_msg("system", &format!("parse warning: {e}"))),
        },
        ".db" | ".vscdb" => parse_sqlite(p, &mut c),
        ".pb" => if let Ok(b) = fs::read(p) {
            let tl = &b[b.len().saturating_sub(400_000)..];
            let mut runs: Vec<String> = Vec::new();
            let mut cur = String::new();
            for &x in tl.iter().chain(std::iter::once(&0u8)) {
                if (0x20..=0x7e).contains(&x) { cur.push(x as char); } else { if cur.len() >= 60 { runs.push(std::mem::take(&mut cur)); } cur.clear(); }
            }
            let sk = runs.len().saturating_sub(12);
            for r in &runs[sk..] { c.add(&sys_msg("pb_text", r)); }
        },
        _ => {}
    }
    let msgs: Vec<Msg> = if c.msgs.is_empty() { c.any_role.iter().cloned().collect() } else { c.msgs.iter().cloned().collect() };
    Parsed { messages: msgs, tools: c.tools.iter().cloned().collect(), goal: c.first_user.clone(), cwd: c.cwd.clone() }
}

// ---------- the registry and the policy ----------

#[derive(Clone, Copy, PartialEq)]
enum IdFn { Same, Claude, Opencode, Slug }

struct Provider { binary: String, models: Vec<String>, id_fn: IdFn, economy: BTreeMap<String, String>, ids: HashMap<String, String> }
impl Provider {
    fn id(&self, m: &str) -> String {
        if let Some(x) = self.ids.get(m) { return x.clone(); }
        match self.id_fn { IdFn::Same => m.to_string(), IdFn::Claude => claude_id(m), IdFn::Opencode => format!("anthropic/{}", claude_id(m)), IdFn::Slug => slug_dot(m) }
    }
}
fn slug_dot(x: &str) -> String {
    let mut o = String::new();
    let mut gap = false;
    for c in x.to_lowercase().chars() { if c.is_ascii_lowercase() || c.is_ascii_digit() || c == '.' { gap = false; o.push(c); } else if !gap { gap = true; o.push('-'); } }
    o.trim_matches('-').to_string()
}
fn claude_id(m: &str) -> String { format!("claude-{}", slug_dot(m).replace('.', "-")) }

fn registry(cfg: &Json) -> Vec<(String, Provider)> {
    let mk = |b: &str, m: &[&str], f: IdFn, main: &str, light: &str| Provider {
        binary: b.into(), models: m.iter().map(|x| x.to_string()).collect(), id_fn: f,
        economy: BTreeMap::from([("main".to_string(), main.to_string()), ("light".to_string(), light.to_string())]), ids: HashMap::new() };
    let mut reg: Vec<(String, Provider)> = vec![
        ("antigravity".into(), mk("agy", &["Gemini 4 Neon", "Gemini 4 Carbon", "Gemini 4 Argon", "Gemini 4 Hydrogen", "Orchestrator (Gemini 4 Neon High)", "Gemini 3.8 Flash", "Claude Opus 5.5", "Claude Sonnet 5.5", "GPT-OSS 120B"], IdFn::Same, "Claude Sonnet 5.5", "Gemini 3.8 Flash")),
        ("claude".into(), mk("claude", &["Opus 5.5", "Sonnet 5.5", "Fable 5.2", "Haiku 5.5", "Fable 5.1", "Haiku 4.5", "Sonnet 5", "Opus 5", "Fable 5", "Opus 4.8", "Opus 4.7", "Opus 4.6", "Sonnet 4.6"], IdFn::Claude, "Sonnet 5.5", "Haiku 5.5")),
        ("opencode".into(), mk("opencode", &["Opus 5.5", "Sonnet 5.5", "Fable 5.2", "Haiku 5.5", "Fable 5.1", "Haiku 4.5"], IdFn::Opencode, "Sonnet 5.5", "Haiku 5.5")),
        ("codex".into(), mk("codex", &["GPT-6.2 Sol", "GPT-6.2 Astra", "GPT-6.1 Terra", "GPT-6.1 Sol", "GPT-6 Astra", "GPT-6 Sol", "GPT-6 Luna", "GPT-5.6 Sol", "GPT-5.6 Terra"], IdFn::Slug, "GPT-6.1 Terra", "GPT-6 Luna")),
        ("kiro".into(), mk("kiro-cli", &["Auto", "Claude Sonnet 5.5", "Claude Opus 5.5"], IdFn::Slug, "Claude Sonnet 5.5", "Auto")),
        ("lmstudio".into(), mk("", &["auto-detect-local-server"], IdFn::Same, "auto-detect-local-server", "auto-detect-local-server")),
    ];
    if let Json::Obj(m) = cfg.get("economy_models") { for (p, e) in m { if let (Some((_, r)), Json::Obj(kv)) = (reg.iter_mut().find(|(n, _)| n == p), e) { for (k, v) in kv { r.economy.insert(k.clone(), pystr(v)); } } } }
    if let Json::Obj(m) = cfg.get("extra_models") { for (p, e) in m { if let Some((_, r)) = reg.iter_mut().find(|(n, _)| n == p) { for x in e.arr() { let t = pystr(x); if !r.models.contains(&t) { r.models.push(t); } } } } }
    if let Json::Obj(m) = cfg.get("binaries") { for (p, b) in m { if let Some((_, r)) = reg.iter_mut().find(|(n, _)| n == p) { r.binary = pystr(b); } } }
    if let Json::Obj(m) = cfg.get("model_ids") { for (p, e) in m { if let (Some((_, r)), Json::Obj(kv)) = (reg.iter_mut().find(|(n, _)| n == p), e) { for (k, v) in kv { r.ids.insert(k.clone(), pystr(v)); } } } }
    reg
}

struct Card {
    card_id: String, source_agent: String, source_path: String, session_id: String, project_name: String, cwd: String, original_goal: String,
    last_messages: Vec<Msg>, recent_tool_calls: Vec<String>, artifacts: Vec<(String, String)>,
    target_provider: String, target_model: String, thinking_effort: String, economy_mode: bool, card_path: String, privacy_scan: String,
    approved: bool, light_model: String, last_activity: String,
}

fn economy_rules(c: &Card) -> String {
    let light = if c.light_model.is_empty() { &c.target_model } else { &c.light_model };
    format!("ECONOMY MODE. (1) ZERO swarms, ZERO subagents, no orchestrator or parallel agents: do all work in this one session. (2) Session model: {}. (3) Exploring (searching/reading) and writing/drafting belong on the light model ({}); use it for those wherever you can switch models, otherwise keep reads minimal. (4) Be terse, make small diffs, never re-read files you do not need.", c.target_model, light)
}

fn think_tokens(l: &str) -> &'static str { match l { "low" => "4000", "high" => "31999", _ => "10000" } }

fn enforcement(c: &Card) -> (Vec<String>, Vec<String>) {
    let (p, eco) = (c.target_provider.as_str(), c.economy_mode);
    let (mut enf, mut adv) = (vec![format!("model = {}", c.target_model)], Vec::new());
    match p {
        "claude" => {
            enf.push(format!("thinking budget MAX_THINKING_TOKENS={}", think_tokens(&c.thinking_effort)));
            if eco {
                enf.push("subagent tools disallowed (--disallowedTools Task Agent)".into());
                enf.push(format!("helper/background model env -> {}", c.light_model));
                adv.push("explore/write on the light model: the session itself runs on the main model".into());
            }
        }
        "codex" => enf.push(format!("reasoning effort = {}", c.thinking_effort)),
        "lmstudio" => { enf.push("single request, so no subagents are possible".into()); if eco { enf.push("max_tokens=1500, temperature=0.2".into()); } }
        _ => adv.push(format!("thinking effort = {} (stated in the prompt only)", c.thinking_effort)),
    }
    if eco && p != "claude" && p != "lmstudio" {
        adv.push("no swarms/subagents (stated in the prompt only)".into());
        adv.push("explore/write on the light model (prompt only)".into());
    }
    (enf, adv)
}

fn which(name: &str) -> Option<PathBuf> {
    let exts: Vec<String> = if cfg!(windows) {
        std::env::var("PATHEXT").unwrap_or(".COM;.EXE;.BAT;.CMD".into()).split(';').filter(|x| !x.is_empty()).map(|x| x.to_string()).collect()
    } else { vec![String::new()] };
    let mut dirs: Vec<PathBuf> = Vec::new();
    if cfg!(windows) { dirs.push(PathBuf::new()); }
    if name.contains('/') || name.contains('\\') { dirs = vec![PathBuf::new()]; } else if let Some(pp) = std::env::var_os("PATH") { dirs.extend(std::env::split_paths(&pp)); }
    for d in dirs {
        let base = d.join(name);
        let mut cands: Vec<PathBuf> = Vec::new();
        if cfg!(windows) {
            let has_ext = exts.iter().any(|e| name.to_uppercase().ends_with(&e.to_uppercase()));
            if has_ext { cands.push(base.clone()); }
            for e in &exts { let mut o = base.as_os_str().to_owned(); o.push(e); cands.push(PathBuf::from(o)); }
        } else { cands.push(base); }
        for c in cands { if c.is_file() { return Some(c); } }
    }
    None
}

fn build_command(c: &Card, p: &Provider) -> Result<Vec<String>, String> {
    let mid = p.id(&c.target_model);
    let light_id = if c.light_model.is_empty() { mid.clone() } else { p.id(&c.light_model) };
    let _ = light_id;
    let boot = format!("Read the handoff card at {} and resume the task exactly where it stopped. Thinking effort: {}.{}", c.card_path, c.thinking_effort,
                       if c.economy_mode { format!(" {}", economy_rules(c)) } else { String::new() });
    let b = p.binary.clone();
    Ok(match c.target_provider.as_str() {
        "claude" => { let mut v = vec![b, boot, "--model".into(), mid]; if c.economy_mode { v.extend(["--disallowedTools", "Task", "Agent"].map(String::from)); } v }
        "codex" => vec![b, "-m".into(), mid, "-c".into(), format!("model_reasoning_effort=\"{}\"", c.thinking_effort), boot],
        "opencode" => {
            let names = if b != "opencode" { vec![b.clone()] } else { vec!["gorilla-opencode".to_string(), "opencode".to_string()] };
            let exe = names.iter().find(|n| which(n).is_some()).cloned().unwrap_or_else(|| names[0].clone());
            vec![exe, "--model".into(), mid, "--prompt".into(), boot]
        }
        "kiro" => { let mut v = vec![b, "chat".to_string()]; if c.target_model != "Auto" { v.push("--model".into()); v.push(mid); } v.push(boot); v }
        "antigravity" => vec![b, "--model".into(), mid, boot],
        o => return Err(o.to_string()),
    })
}

fn markdown(c: &Card, home: &Ctx, compact: bool) -> String {
    let (n_msgs, n_chars) = if compact { (4, 500) } else { (8, 1500) };
    let mode = if c.economy_mode { economy_rules(c) } else { "STANDARD".into() };
    let cwd = home.tilde(&c.cwd);
    let mut out: Vec<String> = vec![
        "# SESSION HANDOFF CARD".into(), String::new(),
        format!("- Card: {}", c.card_id), format!("- Last saved activity (UTC): {}", if c.last_activity.is_empty() { "unknown" } else { &c.last_activity }),
        format!("- From: {} (session {})", c.source_agent, c.session_id),
        format!("- Project: {} | Working dir: {}", c.project_name, if cwd.is_empty() { "unknown".to_string() } else { cwd }),
        format!("- Policy: {} / {} / thinking={} / {}", c.target_provider, c.target_model, c.thinking_effort, mode), String::new(),
    ];
    if !c.original_goal.is_empty() { out.extend(["## Original goal".to_string(), take(&c.original_goal, n_chars), String::new()]); }
    out.push("## Recent tool calls".into());
    let t = &c.recent_tool_calls[c.recent_tool_calls.len().saturating_sub(10)..];
    if t.is_empty() { out.push("- none recorded".into()); } else { out.extend(t.iter().map(|x| format!("- {x}"))); }
    out.push(String::new());
    out.push("## Last conversation turns".into());
    for m in &c.last_messages[c.last_messages.len().saturating_sub(n_msgs)..] { out.push(format!("**[{}]** {}\n", m.role.to_uppercase(), take(&m.content, n_chars))); }
    if !c.artifacts.is_empty() {
        out.push("## Working artifacts".into());
        for (name, text) in &c.artifacts { out.push(format!("### {}\n{}\n", name, take(text, if compact { 800 } else { 2500 }))); }
    }
    out.push("## Instruction\nResume from the last state above. Verify the repo state (git status / diff) before editing, then continue the unfinished work.".into());
    out.join("\n")
}

fn redact(ctx: &Ctx, x: &str) -> String { crate::redact::redact(&ctx.tilde(x)).0 }

// ---------- the verb ----------

#[derive(Default)]
struct O {
    query: Option<String>, project: Option<String>, provider: Option<String>, model: Option<String>, light: Option<String>, thinking: Option<String>,
    economy: Option<bool>, file: Option<String>, use_card: Option<String>, approve: bool, dry: bool, json: bool, list: bool, day: Option<String>,
    limit: usize, offset: usize, home: Option<PathBuf>, help: bool,
}

pub fn try_run(args: &[String]) -> Option<Result<u8, (u8, String)>> {
    let (at, help_first) = if args.first().map(String::as_str) == Some("help") { (1, true) } else { (0, false) };
    if args.get(at).map(String::as_str) != Some("handoff") { return None; }
    let rest = &args[at + 1..];
    // Only the read side is here: a launch (no --list, no --dry-run) stays with the Python verb.
    if !help_first && !rest.iter().any(|a| a == "--list" || a == "--dry-run" || a == "-h" || a == "--help") { return None; }
    Some(run(rest, help_first))
}

fn run(args: &[String], help_first: bool) -> Result<u8, (u8, String)> {
    let mut o = O { help: help_first, ..Default::default() };
    let mut i = 0;
    while i < args.len() {
        let a = args[i].as_str();
        let mut val = |n: &str| -> Result<String, (u8, String)> { i += 1; args.get(i).cloned().ok_or((2, format!("{n} needs a value"))) };
        match a {
            "-h" | "--help" => o.help = true,
            "-p" | "--project" => o.project = Some(val(a)?),
            "--provider" => { let v = val(a)?; if !PROVIDERS.contains(&v.as_str()) { return Err((2, format!("--provider: invalid choice: '{v}' (choose from {})", PROVIDERS.join(", ")))); } o.provider = Some(v); }
            "--model" => o.model = Some(val(a)?),
            "--light-model" => o.light = Some(val(a)?),
            "--thinking" => { let v = val(a)?; if !LEVELS.contains(&v.as_str()) { return Err((2, format!("--thinking: invalid choice: '{v}' (choose from low, medium, high)"))); } o.thinking = Some(v); }
            "--economy" => o.economy = Some(true),
            "--no-economy" => o.economy = Some(false),
            "--file" => o.file = Some(val(a)?),
            "--use-card" => o.use_card = Some(val(a)?),
            "--approve" => o.approve = true,
            "--dry-run" => o.dry = true,
            "--json" => o.json = true,
            "--list" => o.list = true,
            "--day" => o.day = Some(val(a)?),
            "--limit" => o.limit = val(a)?.parse().map_err(|_| (2, "--limit needs a number".to_string()))?,
            "--offset" => o.offset = val(a)?.parse().map_err(|_| (2, "--offset needs a number".to_string()))?,
            "--home" => o.home = Some(PathBuf::from(val(a)?)),
            x if x.starts_with('-') && x.len() > 1 => return Err((2, format!("unrecognized arguments: {x}"))),
            x => if o.query.is_none() { o.query = Some(x.to_string()) } else { return Err((2, format!("unrecognized arguments: {x}"))) },
        }
        i += 1;
    }
    if o.help { print!("{HELP}"); return Ok(0); }
    let home = o.home.clone().unwrap_or_else(crate::sessions::home);
    let ctx = Ctx { home, json: o.json };
    if o.list { return list(&ctx, &o); }
    if o.query.is_none() && o.file.is_none() && o.use_card.is_none() { return Err((2, "give a session id / title / URL, or --file, or --use-card".into())); }
    preview(&ctx, &o)
}

fn finish(ctx: &Ctx, res: Json, code: u8) -> Result<u8, (u8, String)> {
    if ctx.json { println!("{}", res.pretty()); }
    else if code != 0 { if let Json::Str(m) = res.get("message") { eprintln!("{m}"); } }
    Ok(code)
}

fn gorilla_db(ctx: &Ctx) -> PathBuf {
    let h = &ctx.home;
    let share = h.join(".local").join("share");
    let norm = |p: &Path| { let t = p.to_string_lossy().replace('\\', "/"); let t = t.trim_end_matches('/').to_string(); if cfg!(windows) { t.to_lowercase() } else { t } };
    if let Some(x) = std::env::var_os("XDG_DATA_HOME").filter(|x| !x.is_empty()) {
        if norm(Path::new(&x)) != norm(&share) { return PathBuf::from(x).join("gorilla-opencode").join("gorilla-opencode.db"); }
    }
    let root = h.join(".gorilla-opencode");
    let old = share.join("gorilla-opencode");
    fn any_file(d: &Path) -> bool {
        let Ok(rd) = fs::read_dir(d) else { return false };
        rd.flatten().any(|e| e.file_type().map(|t| if t.is_dir() { any_file(&e.path()) } else { true }).unwrap_or(false))
    }
    if !root.join(".migrated").exists() && [h.join(".config").join("gorilla-opencode"), old.clone()].iter().any(|d| any_file(d)) { return old.join("gorilla-opencode.db"); }
    root.join("gorilla-opencode.db")
}

struct Row { provider: String, session: String, title: Option<String>, project: Option<String>, path: String, last: String, ts: f64 }

fn opencode_rows(ctx: &Ctx, project: Option<&str>) -> Vec<Row> {
    let db = gorilla_db(ctx);
    let mut rows = Vec::new();
    if !db.is_file() { return rows; }
    let Ok(d) = Db::open(&db) else { return rows };
    let Some(t) = d.table("sessions") else { return rows };
    if !t.cols.iter().any(|c| c == "id") { return rows; }
    let col = |n: &str| t.cols.iter().any(|c| c == n);
    let upd = if col("updated_at") { Some("updated_at") } else if col("created_at") { Some("created_at") } else { None };
    let mut seen = BTreeSet::new();
    for r in d.select(&t, usize::MAX) {
        let sid = r.get("id").map(|v| v.text()).unwrap_or_default();
        if sid.is_empty() || !seen.insert(sid.clone()) { continue; }
        let cwd = if col("started_in") { r.get("started_in").map(|v| v.text()).unwrap_or_default() } else { String::new() };
        let title = if col("title") { r.get("title").map(|v| v.text()).unwrap_or_default() } else { String::new() };
        if let Some(pr) = project {
            let pl = pr.to_lowercase();
            let nc = cwd.replace('\\', "/").trim_end_matches('/').to_lowercase();
            let base = nc.rsplit('/').next().unwrap_or("").to_string();
            if !nc.contains(&pl) && pl != base && !title.to_lowercase().contains(&pl) { continue; }
        }
        let mut ts = upd.and_then(|u| r.get(u)).map(|v| match v { Val::Int(i) => *i as f64, Val::Real(f) => *f, Val::Text(x) => x.trim().parse().unwrap_or(0.0), _ => 0.0 }).unwrap_or(0.0);
        if ts > 1e12 { ts /= 1000.0; }
        rows.push(Row { provider: "gorilla-opencode".into(), session: sid, title: Some(title), project: Some(if cwd.is_empty() { String::new() } else { ctx.tilde(&cwd) }),
                        path: ctx.tilde(&db.to_string_lossy()), last: if ts > 0.0 { iso_ts(ts) } else { String::new() }, ts });
    }
    rows
}

fn list(ctx: &Ctx, o: &O) -> Result<u8, (u8, String)> {
    let mut rows: Vec<Row> = iter_session_files(ctx, o.project.as_deref()).into_iter().map(|f| Row {
        provider: f.agent.to_string(), session: session_id(&f.path), title: None, project: None, path: ctx.tilde(&f.path.to_string_lossy()), last: iso_ts(f.mtime), ts: f.mtime }).collect();
    rows.extend(opencode_rows(ctx, o.project.as_deref()));
    if let Some(p) = &o.provider { rows.retain(|r| r.provider == *p || (p == "opencode" && r.provider == "gorilla-opencode")); }
    if let Some(day) = &o.day {
        let want = day.trim().to_string();
        rows.retain(|r| { if r.ts <= 0.0 { return false; } let (y, m, d, ..) = local_parts(r.ts.floor() as i64); format!("{y:04}-{m:02}-{d:02}") == want });
    }
    rows.sort_by(|a, b| b.ts.partial_cmp(&a.ts).unwrap_or(std::cmp::Ordering::Equal).then_with(|| a.provider.cmp(&b.provider)).then_with(|| a.session.cmp(&b.session)));
    let total = rows.len();
    let from = o.offset.min(total);
    let to = if o.limit > 0 { (from + o.limit).min(total) } else { total };
    let sliced = &rows[from..to];
    if o.json {
        let items: Vec<Json> = sliced.iter().map(|r| {
            let mut v = vec![("provider", s(&r.provider)), ("session", s(&r.session))];
            if let Some(t) = &r.title { v.push(("title", s(t))); }
            if let Some(p) = &r.project { v.push(("project", s(p))); }
            v.push(("path", s(&r.path))); v.push(("last_activity", s(&r.last)));
            obj(v)
        }).collect();
        return finish(ctx, obj(vec![("sessions", Json::Arr(items)), ("total", Json::Num(total as f64)), ("offset", Json::Num(o.offset as f64)), ("limit", Json::Num(if o.limit > 0 { o.limit } else { total } as f64))]), 0);
    }
    for r in sliced {
        let extra = if r.title.as_deref().map_or(false, |t| !t.is_empty()) || r.project.as_deref().map_or(false, |p| !p.is_empty()) { format!("  [{}] {}", r.project.clone().unwrap_or_default(), r.title.clone().unwrap_or_default()) } else { String::new() };
        println!("{} {} {} {}{}", r.last, r.provider, r.session, r.path, extra);
    }
    Ok(0)
}

fn card_stamp() -> String {
    let secs = std::time::SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs() as i64).unwrap_or(0);
    let (y, m, d, hh, mm, ss) = local_parts(secs);
    let n = std::time::SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.subsec_nanos() ^ std::process::id()).unwrap_or(0);
    format!("card-{y:04}{m:02}{d:02}-{hh:02}{mm:02}{ss:02}-{:06x}", n & 0xff_ffff)
}

fn blank_card() -> Card {
    Card { card_id: card_stamp(), source_agent: String::new(), source_path: String::new(), session_id: String::new(), project_name: String::new(), cwd: String::new(), original_goal: String::new(),
           last_messages: vec![], recent_tool_calls: vec![], artifacts: vec![], target_provider: String::new(), target_model: String::new(), thinking_effort: "medium".into(),
           economy_mode: true, card_path: String::new(), privacy_scan: String::new(), approved: false, light_model: String::new(), last_activity: String::new() }
}

fn read_brain(brain: &Path) -> Vec<(String, String)> {
    ["task.md", "implementation_plan.md", "walkthrough.md"].iter().filter(|n| brain.join(n).exists()).map(|n| (n.to_string(), fs::read(brain.join(n)).map(|b| universal(&decode_ignore(&b))).unwrap_or_default())).collect()
}

fn preview(ctx: &Ctx, o: &O) -> Result<u8, (u8, String)> {
    if !o.dry { return Err((2, "a launch stays in `fieldkit handoff`; this verb reads: use --list or --dry-run".into())); }
    let err = |m: &str, status: &str, code: u8| finish(ctx, obj(vec![("status", s(status)), ("message", s(m))]), code);
    let mut skip_write = false;
    let mut card = blank_card();
    if let Some(u) = &o.use_card {
        let md = PathBuf::from(u);
        if !md.is_file() { return err(&format!("card not found: {}", md.display()), "ERROR", 1); }
        let stem = md.file_stem().map(|x| x.to_string_lossy().to_string()).unwrap_or_default();
        card.card_id = stem.clone(); card.source_agent = "existing-card".into(); card.source_path = u.clone(); card.session_id = stem; card.project_name = o.project.clone().unwrap_or_default();
        card.cwd = std::env::current_dir().map(|p| p.to_string_lossy().to_string()).unwrap_or_default(); card.card_path = u.clone();
        skip_write = true;
    } else if let Some(f) = &o.file {
        let text = if f == "-" { let mut b = Vec::new(); let _ = std::io::Read::read_to_end(&mut std::io::stdin(), &mut b); universal(&decode_ignore(&b)) } else { universal(&decode_ignore(&fs::read(f).map_err(|e| (1, format!("{f}: {e}")))?)) };
        let title = o.query.clone().unwrap_or_else(|| name_of(Path::new(f)));
        card.source_agent = "pasted".into(); card.source_path = title.clone(); card.session_id = tail(&title, 24);
        card.project_name = o.project.clone().unwrap_or_else(|| "external".into());
        card.last_messages = vec![Msg { role: "transcript".into(), content: tail(&text, 6000) }];
    } else {
        let q = o.query.clone().unwrap_or_default();
        if q.starts_with("http://") || q.starts_with("https://") { return Err((2, "a share link is fetched by `fieldkit handoff` (it makes a network request)".into())); }
        let matches = find_sessions(ctx, &q, o.project.as_deref(), 5);
        if !matches.is_empty() {
            if matches.len() > 1 && matches[0].score == matches[1].score {
                let ids: Vec<String> = matches.iter().map(|m| session_id(&m.path)).collect();
                return err(&format!("Several sessions matched. Select a session ID from {}.", ids.join(", ")), "AMBIGUOUS", 2);
            }
            let m = &matches[0];
            let parsed = parse_file(&m.path);
            let sid = session_id(&m.path);
            let brain = find_brain_dir(ctx, &sid).or_else(|| find_brain_dir(ctx, &m.path.parent().map(name_of).unwrap_or_default()));
            card.source_agent = m.agent.to_string(); card.source_path = m.path.to_string_lossy().to_string(); card.session_id = sid;
            card.project_name = o.project.clone().unwrap_or_else(|| if parsed.cwd.is_empty() { m.path.parent().map(name_of).unwrap_or_default() } else { basename(&parsed.cwd).to_string() });
            card.cwd = parsed.cwd.clone(); card.original_goal = parsed.goal.clone();
            card.last_messages = parsed.messages[parsed.messages.len().saturating_sub(12)..].to_vec();
            card.recent_tool_calls = parsed.tools[parsed.tools.len().saturating_sub(15)..].to_vec();
            card.artifacts = brain.map(|b| read_brain(&b)).unwrap_or_default();
            card.last_activity = mtime_of(&m.path).map(iso_ts).unwrap_or_default();
        } else if o.project.is_none() && is_uuid(&q) && find_brain_dir(ctx, &q).is_some() {
            let brain = find_brain_dir(ctx, &q).unwrap();
            card.source_agent = "antigravity".into(); card.source_path = brain.to_string_lossy().to_string(); card.session_id = q.clone();
            card.project_name = "unknown".into(); card.artifacts = read_brain(&brain);
        } else {
            let msg = format!("No session matching {:?}", q).replace('"', "'") + &o.project.as_ref().map(|p| format!(" in project '{p}'")).unwrap_or_default() + ". Try: handoff --list";
            return err(&msg, "NOT_FOUND", 1);
        }
    }
    ctx.say(&format!("[FOUND] {} | {} | {}", card.source_agent, card.session_id, ctx.tilde(&card.source_path)));
    // post_extract: redact (not for an existing card)
    if !skip_write {
        for m in card.last_messages.iter_mut() { m.content = redact(ctx, &m.content); }
        card.recent_tool_calls = card.recent_tool_calls.iter().map(|t| redact(ctx, t)).collect();
        card.artifacts = card.artifacts.iter().map(|(k, v)| (k.clone(), redact(ctx, v))).collect();
        card.project_name = redact(ctx, &card.project_name); card.session_id = redact(ctx, &card.session_id); card.original_goal = redact(ctx, &card.original_goal);
    }
    // policy_enforce, non-interactive: nothing is asked
    let cfg = fs::read(ctx.home.join(".agent-handoff").join("config.json")).ok().and_then(|b| json::parse(&decode_ignore(&b)).ok()).unwrap_or(Json::Obj(vec![]));
    let reg = registry(&cfg);
    let fail = |m: &str| finish(ctx, obj(vec![("status", s("ERROR")), ("message", s(m))]), 1);
    let Some(prov) = o.provider.clone() else { return fail("error: 'Target provider / agent:' needs a value but stdin is not interactive. Pass it as a flag (--provider/--model/--thinking/--economy).") };
    card.target_provider = prov.clone();
    let p = &reg.iter().find(|(n, _)| *n == prov).unwrap().1;
    card.economy_mode = o.economy.unwrap_or(true);
    card.thinking_effort = o.thinking.clone().unwrap_or_else(|| "medium".into());
    card.light_model = o.light.clone().unwrap_or_else(|| p.economy.get("light").cloned().unwrap_or_default());
    if let Some(m) = &o.model { card.target_model = m.clone(); }
    else if card.economy_mode {
        card.target_model = p.economy.get("main").cloned().unwrap_or_default();
        ctx.say(&format!("[economy] session model={} | explore/write model={} (override: --model / --light-model)", card.target_model, card.light_model));
    } else { return fail("error: --no-economy needs --model when not interactive"); }
    if card.target_model.is_empty() { return fail(&format!("error: no model for {}; pass --model", card.target_provider)); }
    // validate
    if card.economy_mode {
        if format!("{} {}", card.target_model, card.light_model).to_lowercase().contains("orchestrator") { return fail("validate: economy mode forbids orchestrator/swarm models. Pick another model or pass --no-economy."); }
        if let Some(main) = p.economy.get("main") { if !main.is_empty() && prov != "lmstudio" && card.target_model != *main { ctx.say(&format!("[warn] economy default for {prov} is {main}; you chose {}", card.target_model)); } }
    }
    if prov != "lmstudio" && !p.models.contains(&card.target_model) { ctx.say(&format!("[warn] model {:?} not in registry; passing through as-is.", card.target_model).replace('"', "'")); }
    if !skip_write { ctx.say("\n[DRY RUN] no card is kept"); card.card_path = String::new(); }
    // privacy gate: the scan is `fieldkit privacy scan`; a preview here does not run it
    card.privacy_scan = if prov == "lmstudio" { "skipped (local model; nothing leaves this computer)".into() } else { "not-run (preview in Rust; fieldkit privacy scan runs at launch)".into() };
    // pre_dispatch
    if prov != "lmstudio" {
        ctx.say(&format!("\nLaunch {} / {} | thinking={} | economy={} | from {}:{}", prov, card.target_model, card.thinking_effort, if card.economy_mode { "on" } else { "off" }, card.source_agent, card.session_id));
        ctx.say(&format!("This sends the redacted card to that provider: {}", card.card_path));
    }
    card.approved = prov == "lmstudio" || o.approve;
    // dispatch (preview)
    let (enf, adv) = enforcement(&card);
    ctx.say(&format!("\n[POLICY] {} | {} | {} | thinking={}", if card.economy_mode { "ECONOMY" } else { "STANDARD" }, card.target_provider, card.target_model, card.thinking_effort));
    for l in &enf { ctx.say(&format!("  ENFORCED : {l}")); }
    for l in &adv { ctx.say(&format!("  ADVISORY : {l}")); }
    let strs = |v: &[String]| Json::Arr(v.iter().map(|x| s(x)).collect());
    let mut res = vec![
        ("status", s("PREVIEW")), ("card", if skip_write { s(&card.card_path) } else { Json::Null }), ("privacy_scan", s(&card.privacy_scan)), ("approved", Json::Bool(card.approved)),
        ("source", obj(vec![("agent", s(&card.source_agent)), ("session", s(&card.session_id)), ("path", s(&card.source_path)), ("last_activity", s(&card.last_activity))])),
        ("target", obj(vec![("provider", s(&prov)), ("model", s(&card.target_model)), ("light_model", s(&card.light_model)), ("thinking", s(&card.thinking_effort)), ("economy", Json::Bool(card.economy_mode))])),
        ("policy", obj(vec![("enforced", strs(&enf)), ("advisory", strs(&adv))])),
    ];
    if prov == "lmstudio" {
        let model = if card.target_model == "auto-detect-local-server" { "auto-detect-local-server".to_string() } else { card.target_model.clone() };
        res.push(("command", Json::Arr(vec![s("POST"), s("http://localhost:1234/v1/chat/completions"), s(&model)])));
        ctx.say("\n[PREVIEW - nothing sent] POST http://localhost:1234/v1/chat/completions");
    } else {
        let cmd = build_command(&card, p).map_err(|e| (1, format!("unknown provider {e}")))?;
        let found = which(&cmd[0]).is_some();
        let shown = cmd.iter().map(|c| if c.contains(' ') { format!("\"{c}\"") } else { c.clone() }).collect::<Vec<_>>().join(" ");
        ctx.say(&format!("\n[PREVIEW - nothing launched] {shown}"));
        // the old reader's line: the two variables a launch would set (claude also sets the thinking budget)
        ctx.say(&format!("env: AGENT_THINKING_EFFORT={} AGENT_ECONOMY_MODE={}{}", card.thinking_effort, if card.economy_mode { "1" } else { "0" },
            if prov == "claude" { format!(" MAX_THINKING_TOKENS={}", think_tokens(&card.thinking_effort)) } else { String::new() }));
        if !found { ctx.say(&format!("[warn] '{}' is not on PATH.", cmd[0])); }
        if !card.approved && !o.dry { ctx.say("Add --approve (typed by you) to launch."); }
        res.push(("command", strs(&cmd)));
        res.push(("binary_found", Json::Bool(found)));
    }
    if !skip_write {
        for (k, v) in res.iter_mut() { if *k == "card" { *v = Json::Null; } }
        res.push(("preview", s(&markdown(&card, ctx, false))));
    }
    finish(ctx, obj(res), 0)
}
