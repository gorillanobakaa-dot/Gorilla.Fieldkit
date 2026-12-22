//! G17.29 wave 1 (rest): the other session sources of `fk session-cost`, read as the old Python adapters read them
//! (fieldkit/tokens/session_cost.py): Codex rollouts, the generic usage contract, IBM Bob (nothing measured yet).
//! One `Ad` per source: sessions newest first, a session's name and title, its new calls since the last read.
//! A .zst rollout needs a zstd decoder the standard library does not have: it is named and left to the old reader.

use std::fs::{self, File};
use std::io::{Read, Seek, SeekFrom};
use std::path::{Path, PathBuf};

use super::{mtime, stem, Call, Claude, ReadState};
use crate::json::{self, Json};

pub const NAMES: [&str; 6] = ["claude-code", "antigravity", "codex", "gorilla-opencode", "generic", "ibm-bob"];
/// The sources this reader reads today (the rest are named in `--doctor` and refused by `--source`).
pub const READ_HERE: [&str; 4] = ["claude-code", "codex", "generic", "ibm-bob"];

pub enum Ad { Claude(Claude), Codex(Codex), Generic(Generic), Bob }

pub struct Codex { pub root: PathBuf }
pub struct Generic { pub root: PathBuf }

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
            "codex" => Ad::Codex(Codex { root: env_dir("CODEX_HOME").unwrap_or_else(|| home().join(".codex")).join("sessions") }),
            "generic" => Ad::Generic(Generic { root: env_dir("FIELDKIT_USAGE_DIR").unwrap_or_else(|| home().join(".fieldkit").join("usage")) }),
            "ibm-bob" => Ad::Bob,
            _ => Ad::Claude(Claude::here()),
        }
    }
    pub fn name(&self) -> &'static str {
        match self { Ad::Claude(_) => "claude-code", Ad::Codex(_) => "codex", Ad::Generic(_) => "generic", Ad::Bob => "ibm-bob" }
    }
    pub fn root(&self) -> PathBuf {
        match self { Ad::Claude(c) => c.root.clone(), Ad::Codex(c) => c.root.clone(), Ad::Generic(g) => g.root.clone(), Ad::Bob => home().join(".bob").join("db").join("bob.db") }
    }
    /// Sessions, newest first.
    pub fn sessions(&self) -> Vec<PathBuf> {
        match self {
            Ad::Claude(c) => c.sessions(),
            Ad::Codex(c) => {
                let mut v: Vec<_> = walk(&c.root).into_iter().filter(|p| rollout_id(p).is_some()).map(|p| (mtime(&p), p)).collect();
                v.sort_by(|a, b| b.0.cmp(&a.0));
                v.into_iter().map(|x| x.1).collect()
            }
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
        match self { Ad::Codex(_) => rollout_id(p).unwrap_or_else(|| stem(p)), _ => stem(p) }
    }
    pub fn title(&self, p: &Path) -> String {
        match self {
            Ad::Claude(c) => c.title(p),
            Ad::Codex(c) => {
                let sid = self.stem(p);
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
            _ => String::new(),
        }
    }
    pub fn owns(&self, p: &Path) -> bool {
        match self {
            Ad::Claude(_) => p.extension().is_some_and(|x| x == "jsonl"),
            Ad::Codex(_) => rollout_id(p).is_some(),
            Ad::Generic(g) => {
                let (a, b) = (fs::canonicalize(p), fs::canonicalize(&g.root));
                matches!((a, b), (Ok(a), Ok(b)) if a.starts_with(&b)) && p.extension().is_some_and(|x| x == "jsonl")
            }
            Ad::Bob => false,
        }
    }
    pub fn read(&self, p: &Path, st: &mut ReadState) -> Vec<Call> {
        match self {
            Ad::Claude(c) => c.read(p, st),
            Ad::Codex(_) => read_codex(p, st),
            Ad::Generic(_) => read_generic(p, st),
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
                if let Some(ix) = ads.iter().position(|x| x.name() == a.name()) { return Some((ix, p)); }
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
            if best.as_ref().is_none_or(|b| mtime(&s) > mtime(&b.1)) { best = Some((ix, s)); }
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
    if path.to_string_lossy().ends_with(".zst") {
        eprintln!("note: {} is zstd-compressed; the Rust reader has no zstd decoder, `fk session-cost` reads it", path.display());
        return vec![];
    }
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
