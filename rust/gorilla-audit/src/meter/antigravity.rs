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
