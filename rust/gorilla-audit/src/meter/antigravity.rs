//! G17.29 wave 1 (rest): Antigravity for `ga session-cost`, as the old Python adapter reads it
//! (fieldkit/tokens/session_cost.py, class Antigravity): ~/.gemini/antigravity[-cli]/conversations/<id>.db (SQLite,
//! protobuf blobs: gen_metadata for the tokens, steps for the time) and, when a database has no usage rows, the
//! brain/<id>/.system_generated/logs/transcript.jsonl log. Read-only; std only.

use std::fs;
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

use super::{civil, mtime, Call, ReadState};
use crate::json::{self, Json};
use crate::sqlite::{Db, Val};

#[derive(Clone, Debug)]
pub enum Pb { Int(u64), Bytes(Vec<u8>) }

/// A varint at `i` -> (value, next); None when the bytes end first (the old reader's IndexError).
pub fn varint(b: &[u8], mut i: usize) -> Option<(u64, usize)> {
    let (mut r, mut s) = (0u64, 0u32);
    loop {
        let x = *b.get(i)?;
        i += 1;
        if s < 64 { r |= ((x & 0x7F) as u64) << s; }
        s += 7;
        if x < 0x80 { return Some((r, i)); }
    }
}

/// Protobuf wire format -> (field, value) pairs; None on a wire type the old reader refuses or a cut varint.
pub fn pb(b: &[u8]) -> Option<Vec<(u64, Pb)>> {
    let (mut i, mut out) = (0usize, vec![]);
    let clip = |a: usize, n: usize| b.get(a.min(b.len())..(a.saturating_add(n)).min(b.len())).unwrap_or(&[]).to_vec();
    while i < b.len() {
        let (k, j) = varint(b, i)?;
        i = j;
        let (f, w) = (k >> 3, k & 7);
        let v = match w {
            0 => { let (v, j) = varint(b, i)?; i = j; Pb::Int(v) }
            2 => { let (n, j) = varint(b, i)?; i = j; let v = clip(i, n as usize); i = i.saturating_add(n as usize); Pb::Bytes(v) }
            1 => { let v = clip(i, 8); i += 8; Pb::Bytes(v) }
            5 => { let v = clip(i, 4); i += 4; Pb::Bytes(v) }
            _ => return None,
        };
        out.push((f, v));
    }
    Some(out)
}

pub fn get(m: &[(u64, Pb)], field: u64) -> Vec<&Pb> { m.iter().filter(|x| x.0 == field).map(|x| &x.1).collect() }

/// Ints out of values that are plain varints or packed repeated varints.
pub fn ints(values: &[&Pb]) -> Vec<u64> {
    let mut out = vec![];
    for v in values {
        match v {
            Pb::Int(i) => out.push(*i),
            Pb::Bytes(b) => { let mut i = 0; while i < b.len() { match varint(b, i) { Some((x, j)) => { out.push(x); i = j; } None => break } } }
        }
    }
    out
}

/// dict(_pb(..)): the last value of a repeated field wins.
fn dict(m: Vec<(u64, Pb)>) -> std::collections::HashMap<u64, Pb> { m.into_iter().collect() }
fn d_int(d: &std::collections::HashMap<u64, Pb>, k: u64) -> i64 { match d.get(&k) { Some(Pb::Int(i)) => *i as i64, _ => 0 } }
fn d_truthy(d: &std::collections::HashMap<u64, Pb>, k: u64) -> bool { match d.get(&k) { Some(Pb::Int(i)) => *i != 0, Some(Pb::Bytes(b)) => !b.is_empty(), None => false } }

pub struct Antigravity { pub roots: Vec<PathBuf>, pub default_root: bool }

fn home() -> PathBuf {
    PathBuf::from(std::env::var_os(if cfg!(windows) { "USERPROFILE" } else { "HOME" }).or_else(|| std::env::var_os("HOME")).unwrap_or_default())
}

impl Antigravity {
    pub fn here() -> Antigravity {
        let g = home().join(".gemini");
        Antigravity { roots: vec![g.join("antigravity").join("conversations"), g.join("antigravity-cli").join("conversations")], default_root: true }
    }

    pub fn root(&self) -> PathBuf { self.roots[0].clone() }

    /// The session database, its -wal and -shm, or its transcript: whichever was written last.
    pub fn activity_mtime(&self, p: &Path) -> SystemTime {
        let mut best = mtime(p);
        let side = |suffix: &str| { let mut s = p.as_os_str().to_os_string(); s.push(suffix); PathBuf::from(s) };
        for x in [side("-wal"), side("-shm")] {
            if let Ok(m) = fs::metadata(&x).and_then(|m| m.modified()) { if m > best { best = m; } }
        }
        if let Some(tx) = self.transcript_for(p) {
            if let Ok(m) = fs::metadata(&tx).and_then(|m| m.modified()) { if m > best { best = m; } }
        }
        best
    }

    pub fn sessions(&self) -> Vec<PathBuf> {
        let mut found: Vec<PathBuf> = vec![];
        let mut seen = std::collections::HashSet::new();
        for r in &self.roots {
            let mut names: Vec<PathBuf> = fs::read_dir(r).into_iter().flatten().flatten().map(|e| e.path())
                .filter(|p| p.extension().is_some_and(|x| x == "db")).collect();
            names.sort();
            for p in names {
                let st = p.file_stem().map(|s| s.to_string_lossy().into_owned()).unwrap_or_default();
                if seen.insert(st) { found.push(p); }
            }
        }
        let mut v: Vec<(SystemTime, PathBuf)> = found.into_iter().map(|p| (self.activity_mtime(&p), p)).collect();
        v.sort_by(|a, b| b.0.cmp(&a.0));
        v.into_iter().map(|x| x.1).collect()
    }

    pub fn owns(&self, p: &Path) -> bool {
        p.extension().is_some_and(|x| x == "db")
            || (p.file_name().is_some_and(|n| n == "transcript.jsonl") && p.to_string_lossy().to_lowercase().contains("antigravity"))
    }

    pub fn transcript_for(&self, p: &Path) -> Option<PathBuf> {
        if p.file_name().is_some_and(|n| n == "transcript.jsonl") && p.is_file() { return Some(p.to_path_buf()); }
        let conv = p.file_stem()?.to_string_lossy().into_owned();
        if conv.is_empty() { return None; }
        let tail = |base: PathBuf| base.join("brain").join(&conv).join(".system_generated").join("logs").join("transcript.jsonl");
        let mut cands = vec![tail(p.parent()?.parent()?.to_path_buf())];
        if self.default_root {
            for prod in ["antigravity", "antigravity-cli", "antigravity-ide"] { cands.push(tail(home().join(".gemini").join(prod))); }
        }
        cands.into_iter().find(|c| c.is_file())
    }

    /// The session's title: the first line of the task in its transcript ("/goal" dropped), 80 characters.
    pub fn title(&self, p: &Path) -> String {
        let Some(tx) = self.transcript_for(p) else { return String::new() };
        let Ok(bytes) = fs::read(&tx) else { return String::new() };
        let end = bytes.iter().rposition(|c| *c == b'\n').map_or(0, |x| x + 1);
        for raw in bytes[..end].split(|c| *c == b'\n') {
            let text = String::from_utf8_lossy(raw.strip_suffix(b"\r").unwrap_or(raw)).into_owned();
            let Ok(d) = json::parse(&text) else { continue };
            if !matches!(d, Json::Obj(_)) { continue; }
            if let Some(t) = task_of(&d) {
                let task = t.trim();
                let first = task.lines().next().unwrap_or("").trim();
                let first = first.strip_prefix("/goal").map_or(first, |r| r.trim());
                return first.chars().take(80).collect();
            }
        }
        String::new()
    }

    pub fn read(&self, p: &Path, st: &mut ReadState) -> Vec<Call> {
        if p.file_name().is_some_and(|n| n == "transcript.jsonl") { return self.read_transcript(p, st); }
        let sid = p.file_stem().map(|s| s.to_string_lossy().into_owned()).unwrap_or_default();
        let last: i64 = st.extra.get("last_idx").and_then(|x| x.parse().ok()).unwrap_or(-1);
        let mut parsed: Vec<(std::collections::HashMap<u64, Pb>, String, Vec<u64>)> = vec![];
        let mut want = std::collections::HashSet::new();
        let mut times: std::collections::HashMap<i64, f64> = std::collections::HashMap::new();
        if let Ok(db) = Db::open(p) {
            let mut rows: Vec<(i64, Vec<u8>)> = vec![];
            if let Some(t) = db.table("gen_metadata") {
                let ci = |c: &str| t.cols.iter().position(|x| x == c);
                let (ii, di) = (ci("idx"), ci("data"));
                let ipk = crate::sqlite::ipk_col(&t.sql);
                db.each(t.root, &mut |rid, v| {
                    let idx = match ii.and_then(|i| v.get(i)) { Some(Val::Null) | None => if ipk.as_deref() == Some("idx") { rid } else { return true }, Some(x) => x.int() };
                    if idx > last { rows.push((idx, di.and_then(|i| v.get(i)).map(|x| x.bytes()).unwrap_or_default())); }
                    true
                });
            }
            rows.sort_by_key(|r| r.0);
            for (idx, data) in rows {
                st.extra.insert("last_idx".into(), idx.to_string());
                let Some(root) = pb(&data) else { continue };
                let Some(Pb::Bytes(cm)) = get(&root, 1).first().map(|x| (*x).clone()) else { continue };
                let Some(cm) = pb(&cm) else { continue };
                let Some(Pb::Bytes(u)) = get(&cm, 4).first().map(|x| (*x).clone()) else { continue };
                let Some(u) = pb(&u) else { continue };
                let steps = ints(&get(&root, 2));
                let model = match get(&cm, 19).first() { Some(Pb::Bytes(b)) => String::from_utf8_lossy(b).into_owned(), _ => String::new() };
                let model = if model.is_empty() { "?".to_string() } else { model };
                want.extend(steps.iter().copied());
                parsed.push((dict(u), model, steps));
            }
            if !want.is_empty() {
                if let Some(t) = db.table("steps") {
                    let ci = |c: &str| t.cols.iter().position(|x| x == c);
                    let (ii, mi) = (ci("idx"), ci("metadata"));
                    let ipk = crate::sqlite::ipk_col(&t.sql);
                    db.each(t.root, &mut |rid, v| {
                        let idx = match ii.and_then(|i| v.get(i)) { Some(Val::Null) | None => if ipk.as_deref() == Some("idx") { rid } else { return true }, Some(x) => x.int() };
                        if !want.contains(&(idx as u64)) { return true; }
                        let md = mi.and_then(|i| v.get(i)).map(|x| x.bytes()).unwrap_or_default();
                        if let Some(m) = pb(&md) {
                            if let Some(Pb::Bytes(t0)) = get(&m, 1).first().map(|x| (*x).clone()) {
                                if let Some(t1) = pb(&t0) {
                                    let d = dict(t1);
                                    times.insert(idx, d_int(&d, 1) as f64 + d_int(&d, 2) as f64 / 1e9);
                                }
                            }
                        }
                        true
                    });
                }
            }
        }
        let mut calls = vec![];
        for (u, model, steps) in parsed {
            if ![2u64, 3, 4, 5].iter().any(|k| d_truthy(&u, *k)) { continue; }
            let ts: Vec<f64> = steps.iter().filter_map(|s| times.get(&(*s as i64)).copied()).collect();
            let iso = ts.iter().cloned().fold(None, |a: Option<f64>, x| Some(a.map_or(x, |y| y.min(x)))).map(iso_f);
            let provider = match d_int(&u, 6) { 24 => "gemini-api", 26 => "google-cloud-claude", _ if model.starts_with("claude") => "google-cloud-claude", _ => "gemini-api" };
            calls.push(Call {
                session: sid.clone(), ts: iso, source: "antigravity".into(), model, provider: provider.into(),
                tok: [d_int(&u, 2), d_int(&u, 4), 0, d_int(&u, 5), d_int(&u, 3)], no_sub: true, ..Default::default()
            });
        }
        if calls.is_empty() && st.extra.get("last_idx").and_then(|x| x.parse::<i64>().ok()).unwrap_or(-1) < 0 {
            if let Some(tx) = self.transcript_for(p) { return self.read_transcript(&tx, st); }
        }
        calls
    }

    fn read_transcript(&self, tx: &Path, st: &mut ReadState) -> Vec<Call> {
        let mut off: u64 = st.extra.get("tx_off").and_then(|x| x.parse().ok()).unwrap_or(0);
        let Ok(bytes) = fs::read(tx) else { return vec![] };
        if (bytes.len() as u64) < off { off = 0; }
        let chunk = &bytes[off as usize..];
        let end = chunk.iter().rposition(|c| *c == b'\n').map_or(0, |x| x + 1);
        st.extra.insert("tx_off".into(), (off + end as u64).to_string());
        let sid = if tx.file_name().is_some_and(|n| n == "transcript.jsonl") {
            tx.parent().and_then(|p| p.parent()).and_then(|p| p.parent()).and_then(|p| p.file_name()).map(|n| n.to_string_lossy().into_owned()).unwrap_or_default()
        } else { tx.file_stem().map(|s| s.to_string_lossy().into_owned()).unwrap_or_default() };
        let mut calls = vec![];
        for raw in chunk[..end].split(|c| *c == b'\n') {
            let raw = raw.strip_suffix(b"\r").unwrap_or(raw);
            let has = |needle: &[u8]| raw.windows(needle.len()).any(|w| w == needle);
            if !has(b"PLANNER_RESPONSE") && !has(b"input_tokens") { continue; }
            let Ok(d) = json::parse(&String::from_utf8_lossy(raw)) else { continue };
            if !matches!(d, Json::Obj(_)) { continue; }
            let g = |k: &str| d.get(k).num().unwrap_or(0.0) as i64;
            let (inp, cached, out, cwrite) = (g("input_tokens"), g("cache_read_tokens"), g("output_tokens"), g("cache_write_tokens"));
            if inp == 0 && cached == 0 && out == 0 && cwrite == 0 { continue; }
            let model = match d.get("model") { Json::Str(s) if !s.is_empty() => s.clone(), _ => "?".to_string() };
            let iso = [d.get("timestamp"), d.get("ts")].into_iter().find_map(|j| j.str().filter(|s| !s.is_empty())).map(str::to_string);
            let provider = if model.starts_with("claude") { "google-cloud-claude" } else { "gemini-api" };
            calls.push(Call { session: sid.clone(), ts: iso, source: "antigravity".into(), model, provider: provider.into(), tok: [inp, cwrite, 0, cached, out], no_sub: true, ..Default::default() });
        }
        calls
    }
}

/// The task a transcript line carries: <USER_REQUEST>..</USER_REQUEST> in its text, or the text of a user message.
pub fn task_of(d: &Json) -> Option<String> {
    let truthy = |j: &Json| !matches!(j, Json::Null | Json::Bool(false)) && j.str() != Some("") && j.num() != Some(0.0);
    let t_raw = [d.get("text"), d.get("prompt"), d.get("content")].into_iter().find(|j| truthy(j)).unwrap_or(&Json::Null);
    let Json::Str(t) = t_raw else { return None };
    if t.contains("<USER_REQUEST>") {
        let a = t.find("<USER_REQUEST>")? + "<USER_REQUEST>".len();
        let b = a + t[a..].find("</USER_REQUEST>")?;
        return Some(t[a..b].trim().chars().take(16_000).collect());
    }
    let kind = match d.get("type") { Json::Str(s) => s.to_uppercase(), Json::Null => String::new(), other => other.dump().to_uppercase() };
    if (kind == "USER_INPUT" || kind == "USER") && !t.trim().is_empty() { return Some(t.trim().chars().take(16_000).collect()); }
    None
}

/// 2026-10-26T10:00:00Z from epoch seconds (a float; the old reader's fromtimestamp, microsecond-rounded).
fn iso_f(v: f64) -> String {
    let mut s = v.floor() as i64;
    if ((v - v.floor()) * 1e6).round() >= 1e6 { s += 1; }
    let (d, r) = (s.div_euclid(86_400), s.rem_euclid(86_400));
    let (y, m, dd) = civil(d);
    let _ = UNIX_EPOCH;
    format!("{y:04}-{m:02}-{dd:02}T{:02}:{:02}:{:02}Z", r / 3600, r % 3600 / 60, r % 60)
}

// ---------- the facts the rotation and hand-over readers want (the old Antigravity.facts) ----------

fn is_word(c: char) -> bool { c.is_alphanumeric() || c == '_' }

/// `Command Working Directory:\s*([^\r\n]+)` -> the group (the old pattern, with its backtracking).
fn search_cwd(t: &[char]) -> Option<String> {
    let label: Vec<char> = "Command Working Directory:".chars().collect();
    let mut i = 0;
    while i + label.len() <= t.len() {
        if t[i..i + label.len()] == label[..] {
            let s = i + label.len();
            let mut ws = 0;
            while s + ws < t.len() && t[s + ws].is_whitespace() { ws += 1; }
            for k in (0..=ws).rev() {
                let p = s + k;
                if p < t.len() && t[p] != '\r' && t[p] != '\n' {
                    let e = (p..t.len()).find(|j| t[*j] == '\r' || t[*j] == '\n').unwrap_or(t.len());
                    return Some(t[p..e].iter().collect());
                }
            }
        }
        i += 1;
    }
    None
}

/// `Active Workspaces:\s*(?:\r?\n)-\s*([^\r\n]+)` -> the group.
fn search_ws(t: &[char]) -> Option<String> {
    let label: Vec<char> = "Active Workspaces:".chars().collect();
    let mut i = 0;
    while i + label.len() <= t.len() {
        if t[i..i + label.len()] == label[..] {
            let s = i + label.len();
            let mut ws = 0;
            while s + ws < t.len() && t[s + ws].is_whitespace() { ws += 1; }
            for k in (0..=ws).rev() {
                let mut p = s + k;
                let mut starts = vec![];
                if t.get(p) == Some(&'\r') && t.get(p + 1) == Some(&'\n') { starts.push(p + 2); }
                if t.get(p) == Some(&'\n') { starts.push(p + 1); }
                for q in starts {
                    p = q;
                    if t.get(p) != Some(&'-') { continue; }
                    let g = p + 1;
                    let mut w2 = 0;
                    while g + w2 < t.len() && t[g + w2].is_whitespace() { w2 += 1; }
                    for k2 in (0..=w2).rev() {
                        let a = g + k2;
                        if a < t.len() && t[a] != '\r' && t[a] != '\n' {
                            let e = (a..t.len()).find(|j| t[*j] == '\r' || t[*j] == '\n').unwrap_or(t.len());
                            return Some(t[a..e].iter().collect());
                        }
                    }
                }
            }
        }
        i += 1;
    }
    None
}

/// The end of a `https://github.com/OWNER/REPO/pull/N` that starts at `i`, if one does.
fn url_at(t: &[char], i: usize) -> Option<usize> {
    let head: Vec<char> = "https://github.com/".chars().collect();
    let name = |c: char| is_word(c) || c == '.' || c == '-';
    if t.len() < i + head.len() || t[i..i + head.len()] != head[..] { return None; }
    let mut p = i + head.len();
    let a = p; while p < t.len() && name(t[p]) { p += 1; }
    if p == a || t.get(p) != Some(&'/') { return None; }
    p += 1;
    let b = p; while p < t.len() && name(t[p]) { p += 1; }
    let tail: Vec<char> = "/pull/".chars().collect();
    if p == b || t.len() < p + tail.len() || t[p..p + tail.len()] != tail[..] { return None; }
    p += tail.len();
    let d = p; while p < t.len() && t[p].is_ascii_digit() { p += 1; }
    (p > d).then_some(p)
}

/// Every `https://github.com/OWNER/REPO/pull/N` in a text, as (start, end) in chars.
fn pr_urls(t: &[char]) -> Vec<(usize, usize)> {
    let (mut out, mut i) = (vec![], 0);
    while i < t.len() {
        match url_at(t, i) { Some(e) => { out.push((i, e)); i = e; } None => i += 1 }
    }
    out
}

/// `\bpushed [0-9a-f]{7,40}\b[^"\\]{0,200}?\bto origin/[^"\\]{0,300}?(URL)` findall -> the URLs.
fn pushed_prs(t: &[char]) -> Vec<String> {
    let hex = |c: char| c.is_ascii_digit() || ('a'..='f').contains(&c);
    let plain = |c: char| c != '"' && c != '\\';
    let key: Vec<char> = "pushed ".chars().collect();
    let to: Vec<char> = "to origin/".chars().collect();
    let (mut out, mut i) = (vec![], 0);
    while i + key.len() <= t.len() {
        if t[i..i + key.len()] == key[..] && (i == 0 || !is_word(t[i - 1])) {
            let mut p = i + key.len();
            let a = p; while p < t.len() && hex(t[p]) { p += 1; }
            let l = p - a;
            if (7..=40).contains(&l) && t.get(p).map_or(true, |c| !is_word(*c)) {
                // gap 1: lazily 0..=200 plain characters, then \bto origin/ ; gap 2: lazily 0..=300 plain characters, then the URL
                let mut found: Option<(usize, usize)> = None;
                'g1: for g in 0..=200usize {
                    let q = p + g;
                    if g > 0 && !plain(t[q - 1]) { break; }
                    if q + to.len() <= t.len() && t[q..q + to.len()] == to[..] && (q == 0 || !is_word(t[q - 1])) {
                        let r0 = q + to.len();
                        for h in 0..=300usize {
                            let r = r0 + h;
                            if h > 0 && !plain(t[r - 1]) { break; }
                            if let Some(e) = url_at(t, r) { found = Some((r, e)); break 'g1; }
                            if r >= t.len() { break; }
                        }
                    }
                    if q >= t.len() { break; }
                }
                if let Some((r, e)) = found {
                    out.push(t[r..e].iter().collect());
                    i = e;
                    continue;
                }
            }
        }
        i += 1;
    }
    out
}

/// `(?:[A-Za-z]:\\[^\s`"'<>|]+?\.md|/[^\s`"'<>|]+?\.md)` finditer -> the matches.
fn md_paths(t: &[char]) -> Vec<String> {
    let ok = |c: char| !c.is_whitespace() && !matches!(c, '`' | '"' | '\'' | '<' | '>' | '|');
    let (mut out, mut i) = (vec![], 0);
    while i < t.len() {
        let start = if t[i].is_ascii_alphabetic() && t.get(i + 1) == Some(&':') && t.get(i + 2) == Some(&'\\') { Some(i + 3) } else { None };
        let mut hit = None;
        for body in start.into_iter().chain((t[i] == '/').then_some(i + 1)) {
            // lazy: at least one class char, then the first ".md" reachable through class chars
            let mut p = body;
            if p >= t.len() || !ok(t[p]) { continue; }
            p += 1;
            loop {
                if t.get(p) == Some(&'.') && t.get(p + 1) == Some(&'m') && t.get(p + 2) == Some(&'d') { hit = Some(p + 3); break; }
                if p < t.len() && ok(t[p]) { p += 1; } else { break; }
            }
            if hit.is_some() { break; }
        }
        match hit { Some(e) => { out.push(t[i..e].iter().collect()); i = e; } None => i += 1 }
    }
    out
}

fn repo_root(p: &str) -> Option<String> {
    let path = Path::new(p);
    if !path.is_absolute() { return None; }
    path.ancestors().skip(1).find(|d| d.join(".git").exists()).map(|d| { let t = d.display().to_string(); if cfg!(windows) { t.replace('/', "\\") } else { t } })
}

/// `git -C DIR rev-parse --abbrev-ref HEAD` -> the branch (None for a detached HEAD, a missing folder or a failure).
pub fn git_branch(cwd: &str) -> Option<String> {
    if cwd.is_empty() || !Path::new(cwd).is_dir() { return None; }
    let mut c = std::process::Command::new("git");
    c.args(["-C", cwd, "rev-parse", "--abbrev-ref", "HEAD"]).stdout(std::process::Stdio::piped()).stderr(std::process::Stdio::null()).stdin(std::process::Stdio::null());
    #[cfg(windows)]
    { use std::os::windows::process::CommandExt; c.creation_flags(0x0800_0000); }
    let mut ch = c.spawn().ok()?;
    let t0 = std::time::Instant::now();
    loop {
        match ch.try_wait() {
            Ok(Some(_)) => break,
            Ok(None) if t0.elapsed().as_secs() < 5 => std::thread::sleep(std::time::Duration::from_millis(10)),
            _ => { let _ = ch.kill(); return None; }
        }
    }
    let o = ch.wait_with_output().ok()?;
    let b = String::from_utf8_lossy(&o.stdout).trim().to_string();
    (o.status.success() && !b.is_empty() && b != "HEAD").then_some(b)
}

const EDITS: [&str; 6] = ["edit_file", "write_file", "write_to_file", "replace_file_content", "multi_replace_file_content", "create_file"];

impl Antigravity {
    /// cwd, branch, model, task, plan_candidate, prs, pushed_prs and entrypoint, from the transcript.
    pub fn facts(&self, p: &Path) -> Json {
        let mut acc: Vec<(String, Json)> = vec![];
        let set = |acc: &mut Vec<(String, Json)>, k: &str, v: Json| { match acc.iter_mut().find(|x| x.0 == k) { Some(x) => x.1 = v, None => acc.push((k.to_string(), v)) } };
        let entry = if p.to_string_lossy().to_lowercase().contains("antigravity-cli") { "antigravity-cli" } else { "antigravity-ide" };
        set(&mut acc, "entrypoint", Json::Str(entry.into()));
        let Some(tx) = self.transcript_for(p) else { return Json::Obj(acc) };
        let Ok(bytes) = fs::read(&tx) else { return Json::Obj(acc) };
        let end = bytes.iter().rposition(|c| *c == b'\n').map_or(0, |x| x + 1);
        let (mut prs, mut pushed) = (std::collections::BTreeSet::new(), std::collections::BTreeSet::new());
        let (mut edited, mut seen): (Option<String>, Option<String>) = (None, None);
        let (mut cwd, mut task, mut model): (Option<String>, Option<String>, Option<String>) = (None, None, None);
        for raw in bytes[..end].split(|c| *c == b'\n') {
            let text = String::from_utf8_lossy(raw.strip_suffix(b"\r").unwrap_or(raw)).into_owned();
            let Ok(d) = json::parse(&text) else { continue };
            if !matches!(d, Json::Obj(_)) { continue; }
            let kind = match d.get("type") { Json::Str(s) => s.to_uppercase(), Json::Null => String::new(), o => o.dump().to_uppercase() };
            let chars: Vec<char> = text.chars().collect();
            if kind != "USER_INPUT" && kind != "USER" { for u in pushed_prs(&chars) { pushed.insert(u); } }
            if kind == "PLANNER_RESPONSE" {
                for (s, e) in pr_urls(&chars) {
                    let u: String = chars[s..e].iter().collect();
                    let sample = u.contains("github.com/o/") || u.contains("github.com/example/");
                    if !sample { prs.insert(u); }
                }
            }
            if cwd.as_deref().map_or(true, str::is_empty) {
                let truthy = |j: &Json| !matches!(j, Json::Null | Json::Bool(false)) && j.str() != Some("") && j.num() != Some(0.0);
                let said: Vec<char> = match [d.get("text"), d.get("prompt"), d.get("content")].into_iter().find(|j| truthy(j)) { Some(Json::Str(s)) => s.chars().collect(), _ => vec![] };
                if let Some(m) = search_cwd(&said).or_else(|| search_ws(&said)) {
                    cwd = Some(m.trim().trim_matches(|c| c == '`' || c == '"' || c == '\'').to_string());
                }
            }
            for call in d.get("tool_calls").arr() {
                if !matches!(call, Json::Obj(_)) { continue; }
                let args = call.get("args");
                let mut target = if matches!(args, Json::Obj(_)) {
                    [args.get("Path"), args.get("TargetFile")].into_iter().find(|j| j.str().is_some_and(|s| !s.is_empty())).cloned()
                } else { None };
                if let Some(Json::Str(t)) = &target { if t.starts_with('"') { target = json::parse(t).ok(); } }
                if let Some(Json::Str(t)) = target {
                    let parts_has = t.split(|c| c == '/' || (cfg!(windows) && c == '\\')).any(|x| x == "coordination");
                    if !parts_has {
                        if EDITS.contains(&call.get("name").s()) { edited = Some(t); } else { seen = Some(t); }
                    }
                }
            }
            if task.as_deref().map_or(true, str::is_empty) { if let Some(t) = task_of(&d) { task = Some(t); } }
            if cwd.as_deref().map_or(true, str::is_empty) {
                for k in ["cwd", "Cwd", "workingDirectory", "workspace"] {
                    if let Some(v) = d.get(k).str().filter(|s| !s.trim().is_empty()) { cwd = Some(v.trim().to_string()); break; }
                }
            }
            if kind == "PLANNER_RESPONSE" || !matches!(d.get("model"), Json::Null | Json::Bool(false)) && d.get("model").str() != Some("") {
                let m = match d.get("model") { Json::Str(s) if !s.is_empty() => Some(s.as_str()), _ => d.get("metadata").get("model").str() };
                if let Some(m) = m.filter(|s| !s.trim().is_empty()) { model = Some(m.trim().to_string()); }
            }
        }
        let mut plan: Option<String> = None;
        if let Some(t) = task.as_deref().filter(|t| !t.is_empty()) {
            let tc: Vec<char> = t.chars().collect();
            for m in md_paths(&tc) {
                let cand = m.trim_end_matches(|c| matches!(c, '.' | ',' | ')' | ';' | ':' | '`' | '"' | '\'')).to_string();
                if Path::new(&cand).is_file() { plan = Some(cand); break; }
            }
        }
        let where_ = edited.as_deref().and_then(repo_root).or_else(|| cwd.clone().filter(|c| !c.is_empty())).or_else(|| seen.as_deref().and_then(repo_root));
        let branch = where_.as_deref().and_then(git_branch);
        if let Some(w) = &where_ { set(&mut acc, "cwd", Json::Str(w.clone())); }
        if let Some(m) = model { set(&mut acc, "model", Json::Str(m)); }
        if let Some(t) = task.filter(|t| !t.is_empty()) { set(&mut acc, "task", Json::Str(t)); }
        if let Some(pl) = plan { set(&mut acc, "plan_candidate", Json::Str(pl)); }
        if let Some(b) = branch { set(&mut acc, "branch", Json::Str(b)); }
        let all: Vec<String> = prs.union(&pushed).cloned().collect();
        if !all.is_empty() { set(&mut acc, "prs", Json::Arr(all.into_iter().map(Json::Str).collect())); }
        if !pushed.is_empty() { set(&mut acc, "pushed_prs", Json::Arr(pushed.into_iter().map(Json::Str).collect())); }
        Json::Obj(acc)
    }
}
