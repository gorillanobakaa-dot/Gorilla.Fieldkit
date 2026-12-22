//! G17.29 wave 1 (rest): the other session sources of `fk session-cost`, read as the old Python adapters read them
//! (fieldkit/tokens/session_cost.py): Codex rollouts, the generic usage contract, IBM Bob (nothing measured yet).
//! One `Ad` per source: sessions newest first, a session's name and title, its new calls since the last read.
//! A .zst rollout is decompressed by src/zstd.rs (std only).

use std::fs::{self, File};
use std::io::{Read, Seek, SeekFrom};
use std::path::{Path, PathBuf};

use std::time::{Duration, SystemTime, UNIX_EPOCH};

use super::antigravity::Antigravity;
use super::{civil, mtime, stem, Call, Claude, ReadState};
use crate::sqlite::{Db, Val};
use crate::json::{self, Json};

/// Paths a person named on the command line: the old reader gives those a plain file stem, where a session found by
/// listing a Codex folder is a _CodexPath whose stem is the thread id.
static EXPLICIT: std::sync::Mutex<Vec<PathBuf>> = std::sync::Mutex::new(Vec::new());

pub const NAMES: [&str; 6] = ["claude-code", "antigravity", "codex", "gorilla-opencode", "generic", "ibm-bob"];
/// The sources this reader reads today (the rest are named in `--doctor` and refused by `--source`).
pub const READ_HERE: [&str; 6] = NAMES;

pub enum Ad { Claude(Claude), Antigravity(Antigravity), Codex(Codex), OpenCode(OpenCode), Generic(Generic), Bob }

pub struct Codex { pub root: PathBuf }
pub struct Generic { pub root: PathBuf }
pub struct OpenCode { pub root: PathBuf }

fn home() -> PathBuf {
    PathBuf::from(std::env::var_os(if cfg!(windows) { "USERPROFILE" } else { "HOME" }).or_else(|| std::env::var_os("HOME")).unwrap_or_default())
}

fn env_dir(key: &str) -> Option<PathBuf> { std::env::var_os(key).filter(|v| !v.is_empty()).map(PathBuf::from) }

pub fn adapters_for(source: &str) -> Vec<Ad> {
    let mut v = vec![];
    for s in READ_HERE { if source == "all" || source == s { v.push(Ad::named(s)); } }
    v
}

impl Ad {
    pub fn named(s: &str) -> Ad {
        match s {
            "antigravity" => Ad::Antigravity(Antigravity::here()),
            "codex" => Ad::Codex(Codex { root: env_dir("CODEX_HOME").unwrap_or_else(|| home().join(".codex")).join("sessions") }),
            "gorilla-opencode" => Ad::OpenCode(OpenCode { root: opencode_data() }),
            "generic" => Ad::Generic(Generic { root: env_dir("FIELDKIT_USAGE_DIR").unwrap_or_else(|| home().join(".fieldkit").join("usage")) }),
            "ibm-bob" => Ad::Bob,
            _ => Ad::Claude(Claude::here()),
        }
    }
    pub fn name(&self) -> &'static str {
        match self { Ad::Claude(_) => "claude-code", Ad::Antigravity(_) => "antigravity", Ad::Codex(_) => "codex", Ad::OpenCode(_) => "gorilla-opencode", Ad::Generic(_) => "generic", Ad::Bob => "ibm-bob" }
    }
    pub fn root(&self) -> PathBuf {
        match self { Ad::Claude(c) => c.root.clone(), Ad::Antigravity(a) => a.root(), Ad::Codex(c) => c.root.clone(), Ad::OpenCode(o) => o.root.clone(), Ad::Generic(g) => g.root.clone(), Ad::Bob => home().join(".bob").join("db").join("bob.db") }
    }
    /// Sessions, newest first.
    pub fn sessions(&self) -> Vec<PathBuf> {
        match self {
            Ad::Claude(c) => c.sessions(),
            Ad::Antigravity(a) => a.sessions(),
            Ad::Codex(c) => {
                let mut v: Vec<_> = walk(&c.root).into_iter().filter(|p| rollout_id(p).is_some()).map(|p| (mtime(&p), p)).collect();
                v.sort_by(|a, b| b.0.cmp(&a.0));
                v.into_iter().map(|x| x.1).collect()
            }
            Ad::OpenCode(o) => o.rows().into_iter().map(|r| row_path(&o.root.join("gorilla-opencode.db"), &r.id)).collect(),
            Ad::Generic(g) => {
                let mut v: Vec<_> = walk(&g.root).into_iter().filter(|p| p.extension().is_some_and(|x| x == "jsonl")).map(|p| (mtime(&p), p)).collect();
                v.sort_by(|a, b| b.0.cmp(&a.0));
                v.into_iter().map(|x| x.1).collect()
            }
            Ad::Bob => vec![],
        }
    }
    /// The session's name: a Codex rollout's stem is its thread id.
    pub fn stem(&self, p: &Path) -> String {
        match self {
            Ad::Codex(_) if EXPLICIT.lock().is_ok_and(|e| e.iter().any(|x| x == p)) => stem(p),
            Ad::Codex(_) => rollout_id(p).unwrap_or_else(|| stem(p)),
            Ad::OpenCode(_) => row_split(p).map_or_else(|| stem(p), |x| x.1),
            _ => stem(p),
        }
    }
    pub fn title(&self, p: &Path) -> String {
        match self {
            Ad::Claude(c) => c.title(p),
            Ad::Antigravity(a) => a.title(p),
            Ad::Codex(c) => {
                let sid = rollout_id(p).unwrap_or_else(|| stem(p));
                let mut name = String::new();
                if let Ok(b) = fs::read(c.root.parent().unwrap_or(Path::new("")).join("session_index.jsonl")) {
                    for line in b.split(|c| *c == b'\n') {
                        if line.windows(sid.len()).any(|w| w == sid.as_bytes()) {
                            if let Ok(d) = json::parse(&String::from_utf8_lossy(line)) {
                                let t = d.get("thread_name").s();
                                if !t.is_empty() { name = t.to_string(); }
                            }
                        }
                    }
                }
                name
            }
            Ad::OpenCode(o) => { let id = self.stem(p); o.rows().into_iter().find(|r| r.id == id).map(|r| r.title).unwrap_or_default() }
            _ => String::new(),
        }
    }
    /// When a session last changed (a database row: its updated_at).
    pub fn mtime(&self, p: &Path) -> SystemTime {
        match self {
            Ad::Antigravity(a) => a.activity_mtime(p),
            Ad::OpenCode(o) if row_split(p).is_some() => {
                let id = self.stem(p);
                let t = o.rows().into_iter().find(|r| r.id == id).map_or(0, |r| r.updated.max(0));
                UNIX_EPOCH + Duration::from_secs(t as u64)
            }
            _ => mtime(p),
        }
    }
    pub fn owns(&self, p: &Path) -> bool {
        match self {
            Ad::Claude(_) => p.extension().is_some_and(|x| x == "jsonl"),
            Ad::Antigravity(a) => a.owns(p),
            Ad::Codex(_) => rollout_id(p).is_some(),
            Ad::Generic(g) => {
                let (a, b) = (fs::canonicalize(p), fs::canonicalize(&g.root));
                matches!((a, b), (Ok(a), Ok(b)) if a.starts_with(&b)) && p.extension().is_some_and(|x| x == "jsonl")
            }
            Ad::OpenCode(_) => row_split(p).is_some() || p.file_name().is_some_and(|n| n == "gorilla-opencode.db"),
            Ad::Bob => false,
        }
    }
    /// What the rotation and hand-over readers ask of a source after a read (the old `facts`); {} where it has none.
    pub fn facts(&self, p: &Path, st: &ReadState) -> Json {
        match self {
            Ad::Antigravity(a) => a.facts(p),
            Ad::Codex(_) | Ad::Generic(_) | Ad::OpenCode(_) => Json::Obj(vec![("cwd".to_string(), st.extra.get("cwd").map_or(Json::Null, |c| Json::Str(c.clone())))]),
            _ => Json::Obj(vec![]),
        }
    }
    pub fn read(&self, p: &Path, st: &mut ReadState) -> Vec<Call> {
        match self {
            Ad::Claude(c) => c.read(p, st),
            Ad::Antigravity(a) => a.read(p, st),
            Ad::Codex(_) => read_codex(p, st),
            Ad::Generic(_) => read_generic(p, st),
            Ad::OpenCode(o) => o.read(&self.stem(p), st),
            Ad::Bob => vec![],
        }
    }
}

/// A path, or a session id (or its first characters) under any source's folder; a file goes to the source that
/// owns it (Claude Code claims every .jsonl, so it is asked last).
pub fn resolve(arg: &str, ads: &[Ad]) -> Option<(usize, PathBuf)> {
    let p = PathBuf::from(arg);
    if p.is_file() {
        let all: Vec<Ad> = READ_HERE.iter().map(|s| Ad::named(s)).collect();
        let mut order: Vec<&Ad> = all.iter().filter(|a| a.name() != "claude-code").collect();
        order.extend(all.iter().filter(|a| a.name() == "claude-code"));
        for a in order {
            if a.owns(&p) {
                if let Some(ix) = ads.iter().position(|x| x.name() == a.name()) {
                    if let Ok(mut e) = EXPLICIT.lock() { e.push(p.clone()); }
                    return Some((ix, p));
                }
                break;
            }
        }
    }
    for (ix, a) in ads.iter().enumerate() {
        for s in a.sessions() {
            if a.stem(&s).starts_with(arg) || s.display().to_string() == arg { return Some((ix, s)); }
        }
    }
    None
}

/// The newest session over all sources.
pub fn newest(ads: &[Ad]) -> Option<(usize, PathBuf)> {
    let mut best: Option<(usize, PathBuf)> = None;
    for (ix, a) in ads.iter().enumerate() {
        if let Some(s) = a.sessions().into_iter().next() {
            if best.as_ref().is_none_or(|b| a.mtime(&s) > ads[b.0].mtime(&b.1)) { best = Some((ix, s)); }
        }
    }
    best
}

fn walk(dir: &Path) -> Vec<PathBuf> {
    let mut out = vec![];
    let mut todo = vec![dir.to_path_buf()];
    while let Some(d) = todo.pop() {
        for e in fs::read_dir(&d).into_iter().flatten().flatten() {
            let p = e.path();
            if p.is_dir() { todo.push(p); } else if p.is_file() { out.push(p); }
        }
    }
    out
}

/// `rollout-<time>-<thread id>.jsonl[.zst]` -> the thread id (the old reader's _ROLLOUT pattern).
pub fn rollout_id(p: &Path) -> Option<String> {
    let name = p.file_name()?.to_str()?;
    let base = name.strip_suffix(".jsonl.zst").or_else(|| name.strip_suffix(".jsonl"))?;
    let rest = base.strip_prefix("rollout-")?;
    if rest.len() < 38 || !rest.is_char_boundary(rest.len() - 36) { return None; }
    let (head, id) = rest.split_at(rest.len() - 36);
    let head = head.strip_suffix('-')?;
    let (a, b) = id.split_at(8);
    let hex = |c: char| c.is_ascii_digit() || ('a'..='f').contains(&c);
    let ok = !head.is_empty() && head.chars().all(|c| c.is_ascii_digit() || c == 'T' || c == ':' || c == '-')
        && a.chars().all(hex) && b.starts_with('-') && b[1..].chars().all(|c| hex(c) || c == '-');
    ok.then(|| id.to_string())
}

/// New complete lines of a growing .jsonl (the byte offset is kept in the state).
fn new_lines(f: &Path, st: &mut ReadState, key: &str) -> Vec<String> {
    let k = PathBuf::from(format!("{}#{key}", f.display()));
    if f.to_string_lossy().ends_with(".zst") {
        // a finished, compressed rollout: all its lines once (the old reader keeps the file size as its mark)
        let size = fs::metadata(f).map_or(0, |m| m.len());
        if st.offsets.get(&k) == Some(&size) { return vec![]; }
        let data = match fs::read(f).map_err(|e| e.to_string()).and_then(|b| crate::zstd::decompress(&b)) {
            Ok(d) => d,
            Err(e) => { eprintln!("note: {}: {e}", f.display()); return vec![]; }
        };
        st.offsets.insert(k, size);
        return data.split(|c| *c == b'\n').filter(|l| !l.is_empty()).map(|l| String::from_utf8_lossy(l.strip_suffix(b"\r").unwrap_or(l)).into_owned()).collect();
    }
    let start = *st.offsets.get(&k).unwrap_or(&0);
    let Ok(mut fh) = File::open(f) else { return vec![] };
    if fh.seek(SeekFrom::Start(start)).is_err() { return vec![]; }
    let mut chunk = vec![];
    if fh.read_to_end(&mut chunk).is_err() { return vec![]; }
    let end = chunk.iter().rposition(|c| *c == b'\n').map_or(0, |x| x + 1);
    st.offsets.insert(k, start + end as u64);
    chunk[..end].split(|c| *c == b'\n').filter(|l| !l.is_empty())
        .map(|l| String::from_utf8_lossy(l.strip_suffix(b"\r").unwrap_or(l)).into_owned()).collect()
}

fn pystr(j: &Json) -> String {
    match j { Json::Null => "None".into(), Json::Str(s) => s.clone(), Json::Num(x) if x.fract() == 0.0 => format!("{}", *x as i64), Json::Num(x) => format!("{x}"), other => other.dump() }
}

fn int(j: &Json, k: &str) -> i64 { j.get(k).num().unwrap_or(0.0) as i64 }

fn read_codex(path: &Path, st: &mut ReadState) -> Vec<Call> {
    let sid = rollout_id(path).unwrap_or_else(|| stem(path));
    let mut calls = vec![];
    for line in new_lines(path, st, "rollout") {
        let Ok(d) = json::parse(&line) else { continue };
        if !matches!(d, Json::Obj(_)) { continue; }
        let p = d.get("payload");
        let mut set = |st: &mut ReadState, k: &str, v: &Json| { if !v.s().is_empty() { st.extra.insert(k.to_string(), v.s().to_string()); } };
        match d.get("type").s() {
            "session_meta" => { set(st, "provider", p.get("model_provider")); set(st, "cwd", p.get("cwd")); }
            "turn_context" => { set(st, "model", p.get("model")); set(st, "cwd", p.get("cwd")); }
            "token_usage_record" => {
                st.extra.insert("records".into(), "1".into());
                let rid = match p.get("response_id").str().filter(|s| !s.is_empty()) {
                    Some(r) => r.to_string(),
                    None => format!("{}#{}", pystr(d.get("timestamp")), pystr(d.get("ordinal"))),
                };
                let u = p.get("usage");
                let empty = matches!(u, Json::Null) || matches!(u, Json::Obj(o) if o.is_empty());
                if st.seen_ids.contains(&rid) || empty { continue; }
                st.seen_ids.insert(rid);
                let mut c = codex_call(&sid, st, d.get("timestamp"), u);
                let (t, s) = (p.get("thread_id").s(), p.get("session_id").s());
                c.sub = !t.is_empty() && !s.is_empty() && t != s;
                calls.push(c);
            }
            "event_msg" if p.get("type").s() == "token_count" && !st.extra.contains_key("records") => {
                let info = p.get("info");
                let total = info.get("total_token_usage").dump();
                let last = info.get("last_token_usage");
                let empty = matches!(last, Json::Null) || matches!(last, Json::Obj(o) if o.is_empty());
                if empty || st.extra.get("last_total") == Some(&total) { continue; }
                st.extra.insert("last_total".into(), total);
                calls.push(codex_call(&sid, st, d.get("timestamp"), last));
            }
            _ => {}
        }
    }
    calls
}

fn codex_call(sid: &str, st: &ReadState, ts: &Json, u: &Json) -> Call {
    let (total, read, write) = (int(u, "input_tokens"), int(u, "cached_input_tokens"), int(u, "cache_write_input_tokens"));
    Call {
        session: sid.to_string(), ts: ts.str().map(str::to_string), source: "codex".into(),
        model: st.extra.get("model").cloned().filter(|m| !m.is_empty()).unwrap_or_else(|| "?".into()),
        provider: st.extra.get("provider").cloned().filter(|m| !m.is_empty()).unwrap_or_else(|| "?".into()),
        tok: [(total - read - write).max(0), write, 0, read, int(u, "output_tokens")], ..Default::default()
    }
}

fn whole(j: &Json) -> Option<i64> {
    match j { Json::Num(x) if x.fract() == 0.0 && *x >= 0.0 => Some(*x as i64), _ => None }
}

fn read_generic(path: &Path, st: &mut ReadState) -> Vec<Call> {
    let sid = stem(path);
    let mut calls = vec![];
    for line in new_lines(path, st, "usage") {
        let ok = (|| {
            let d = json::parse(&line).ok()?;
            if !matches!(d, Json::Obj(_)) { return None; }
            for k in ["ts", "session", "model", "input_tokens", "cached_tokens", "output_tokens"] { if matches!(d.get(k), Json::Null) && !d.keys().contains(&k) { return None; } }
            if d.get("session").s() != sid { return None; }
            let w = if d.keys().contains(&"cache_write_tokens") { whole(d.get("cache_write_tokens"))? } else { 0 };
            let (i, r, o) = (whole(d.get("input_tokens"))?, whole(d.get("cached_tokens"))?, whole(d.get("output_tokens"))?);
            (r + w <= i).then_some((d, i, r, o, w))
        })();
        let Some((d, i, r, o, w)) = ok else { st.bad += 1; continue };
        if let Some(cwd) = d.get("cwd").str().filter(|s| !s.is_empty()) { st.extra.insert("cwd".into(), cwd.to_string()); }
        let truthy = |j: &Json| !matches!(j, Json::Null | Json::Bool(false)) && j.str() != Some("") && j.num() != Some(0.0);
        let model = d.get("model");
        calls.push(Call {
            session: sid.clone(), ts: d.get("ts").str().map(str::to_string), source: "generic".into(),
            model: if truthy(model) { pystr(model) } else { "?".into() },
            provider: d.get("provider").str().filter(|s| !s.is_empty()).unwrap_or("?").to_string(),
            tok: [i - r - w, w, 0, r, o], sub: truthy(d.get("sub")), ..Default::default()
        });
    }
    calls
}

// ---------- Gorilla OpenCode: <data>/gorilla-opencode.db (SQLite), table sessions ----------

/// Its data folder, by its own rules (internal/dataroot/dataroot.go resolve): an XDG_DATA_HOME that is not just the
/// default spelled out; else the folders used before the move while they hold files and ~/.gorilla-opencode/.migrated
/// is missing; else ~/.gorilla-opencode.
pub fn opencode_data() -> PathBuf {
    let h = home();
    let share = h.join(".local").join("share");
    let norm = |p: &Path| { let t = p.to_string_lossy().replace('\\', "/"); let t = t.trim_end_matches('/').to_string(); if cfg!(windows) { t.to_lowercase() } else { t } };
    if let Some(x) = env_dir("XDG_DATA_HOME") {
        if norm(&x) != norm(&share) { return x.join("gorilla-opencode"); }
    }
    let (root, old) = (h.join(".gorilla-opencode"), share.join("gorilla-opencode"));
    if !root.join(".migrated").exists() && [h.join(".config").join("gorilla-opencode"), old.clone()].iter().any(|d| !walk(d).is_empty()) {
        return old;
    }
    root
}

/// A database row as a session "path": `<db>#<id>` (the old reader's _Row).
fn row_path(db: &Path, id: &str) -> PathBuf { PathBuf::from(format!("{}#{id}", db.display())) }

fn row_split(p: &Path) -> Option<(PathBuf, String)> {
    let t = p.to_string_lossy();
    let (a, b) = t.rsplit_once('#')?;
    a.ends_with("gorilla-opencode.db").then(|| (PathBuf::from(a), b.to_string()))
}

pub struct Row { pub id: String, pub updated: i64, pub title: String }

fn fl(v: &Val) -> Option<f64> { match v { Val::Int(i) => Some(*i as f64), Val::Real(f) => Some(*f), _ => None } }

/// 2026-10-26T10:00:00Z from epoch seconds (None for 0, as the old reader's `if t`).
fn iso_utc(t: i64) -> Option<String> {
    if t == 0 { return None; }
    let (d, r) = (t.div_euclid(86_400), t.rem_euclid(86_400));
    let (y, m, dd) = civil(d);
    Some(format!("{y:04}-{m:02}-{dd:02}T{:02}:{:02}:{:02}Z", r / 3600, r % 3600 / 60, r % 60))
}

impl OpenCode {
    fn db(&self) -> Option<Db> {
        let f = self.root.join("gorilla-opencode.db");
        if !f.is_file() { return None; }
        Db::open(&f).ok()
    }

    /// Every table row as (column names, values); streamed, so a big messages table is not held in memory.
    fn scan(db: &Db, table: &str, f: &mut dyn FnMut(&dyn Fn(&str) -> Val)) {
        let Some(t) = db.table(table) else { return };
        let cols = t.cols.clone();
        db.each(t.root, &mut |rid, vals| {
            let get = |c: &str| -> Val {
                match cols.iter().position(|x| x == c) { Some(i) => vals.get(i).cloned().unwrap_or(Val::Null), None => Val::Null }
            };
            // an INTEGER PRIMARY KEY column holds NULL in the record: it is the rowid
            let get2 = |c: &str| -> Val { let v = get(c); if matches!(v, Val::Null) && c == "rowid" { Val::Int(rid) } else { v } };
            f(&get2);
            true
        });
    }

    /// The top-level sessions, newest first.
    pub fn rows(&self) -> Vec<Row> {
        let Some(db) = self.db() else { return vec![] };
        let mut v: Vec<(Option<i64>, Row)> = vec![];
        Self::scan(&db, "sessions", &mut |g| {
            if !matches!(g("parent_session_id"), Val::Null) { return; }
            let upd = match g("updated_at") { Val::Null => None, x => Some(x.int()) };
            v.push((upd, Row { id: g("id").text(), updated: upd.unwrap_or(0), title: g("title").text() }));
        });
        v.sort_by(|a, b| b.0.cmp(&a.0));
        v.into_iter().map(|x| x.1).collect()
    }

    fn read(&self, id: &str, st: &mut ReadState) -> Vec<Call> {
        let Some(db) = self.db() else { return vec![] };
        let mut me: Option<[Val; 9]> = None;
        let (mut k_cost, mut k_n, mut k_unp, mut k_re, mut k_upd) = (0.0f64, 0i64, 0i64, 0.0f64, 0i64);
        Self::scan(&db, "sessions", &mut |g| {
            if me.is_none() && g("id").text() == id {
                me = Some([g("prompt_tokens"), g("cost"), g("calls_priced"), g("calls_unpriced"), g("updated_at"), g("started_in"), g("cost_reread"), g("last_call_cost"), g("created_at")]);
            }
            if g("parent_session_id").text() == id && !matches!(g("parent_session_id"), Val::Null) {
                k_cost += fl(&g("cost")).unwrap_or(0.0);
                if let (Some(a), Some(b)) = (fl(&g("calls_priced")), fl(&g("calls_unpriced"))) { k_n += (a + b) as i64; }
                k_unp += fl(&g("calls_unpriced")).unwrap_or(0.0) as i64;
                k_re += fl(&g("cost_reread")).unwrap_or(0.0);
                k_upd = k_upd.max(fl(&g("updated_at")).unwrap_or(0.0) as i64);
            }
        });
        let Some(r) = me else { return vec![] };
        let mut used: Vec<(String, i64)> = vec![];
        Self::scan(&db, "messages", &mut |g| {
            let (m, role) = (g("model"), g("role").text());
            if g("session_id").text() != id || role != "assistant" || matches!(m, Val::Null) || m.text().is_empty() { return; }
            let at = g("created_at").int();
            match used.iter_mut().find(|u| u.0 == m.text()) { Some(u) => u.1 = u.1.max(at), None => used.push((m.text(), at)) }
        });
        used.sort_by(|a, b| b.1.cmp(&a.1));
        let used: Vec<String> = used.into_iter().map(|u| u.0).collect();
        let upd = r[4].int().max(k_upd);
        let key = format!("{upd}|{k_cost}|{k_n}");
        if st.extra.get("seen_update") == Some(&key) { return vec![]; }
        st.extra.insert("seen_update".into(), key);
        if let Val::Text(t) = &r[5] { st.extra.insert("cwd".into(), t.clone()); }
        let (priced, unpriced) = (r[2].int(), r[3].int());
        vec![Call {
            session: id.to_string(), ts: iso_utc(upd), source: "gorilla-opencode".into(), provider: "gorilla-opencode".into(),
            model: used.first().cloned().unwrap_or_else(|| "?".into()), tok: [r[0].int(), 0, 0, 0, 0],
            aggregate: true, n: priced + unpriced + k_n, n_unpriced: unpriced + k_unp,
            usd: fl(&r[1]).unwrap_or(0.0) + k_cost, usd_reread: fl(&r[6]).unwrap_or(0.0) + k_re, usd_last: fl(&r[7]).unwrap_or(0.0),
            started: iso_utc(r[8].int()), models_used: used, sub: false, ..Default::default()
        }]
    }
}
