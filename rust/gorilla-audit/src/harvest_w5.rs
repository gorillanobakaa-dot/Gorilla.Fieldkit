//! G17.29 wave 5, `harvest`: the READERS of fieldkit/harvest in Rust, std only. `harvest read PATH --format F` turns one
//! store file (claude-jsonl, codex-rollout, copilot-events, gemini-json) into the same events as harvest/read.py:
//! secrets redacted as capture/store.py does, the event id the sha-256 of the same canonical text. `harvest find` and
//! `harvest markdown` rank and print a script index (the JSON that `fieldkit harvest` writes). Walking the disk for
//! stores (`discover`) and building the script index from source code stay in Python.

use std::collections::BTreeSet;
use std::fs;
use std::path::Path;

use crate::handoff_w5b::{decode_ignore, has, pystr, truthy};
use crate::json::{self, Json};

pub const HELP: &str = "gorilla-audit harvest: read what coding agents did, no model, no network, writes nothing\n\
  harvest read PATH --format claude-jsonl|codex-rollout|copilot-events|gemini-json   one JSON event per line; exit 3 when there is none\n\
  harvest find INDEX.json WORDS... [--limit N]      the best-matching scripts of a harvest index, ranked (JSON)\n\
  harvest markdown INDEX.json                       the one-line-per-script text of a harvest index\n\
  harvest discover [--home DIR] [--root DIR]... [--agents DIR] [--previous FILE] [--local FILE]   every agent store on this computer (JSON); prints, writes nothing\n\
  harvest discover --root DIR                       walk only this folder (repeat the option for more)\n\
  harvest discover --previous FILE                  reuse the markers of a saved discovery.json and count what is new or changed\n\
  harvest roots [--local FILE]                      the folders `discover` walks by default (home, temp, store bases, the local file's)\n\
  harvest pieces --is-secret NAME...                the file names that look like credentials or keys (JSON list)\n\
  harvest pieces --marker PATH...                   what kind of store each file is by its bytes (sqlite, jsonl, protobuf, none)\n\
  harvest pieces --skip-dir NAME=PATH...            the folders the walk never enters\n\
  harvest pieces --under-hint PATH...               paths under a hint folder (brain, scratch, sessions, ...)\n\
  harvest pieces --outermost DIR...                 the roots left when one inside another is dropped\n\
  harvest pieces --scan-dir DIR                     one folder: subfolders, files with size and time, LevelDB or not\n\
  harvest pieces --glob PATTERN PATH...             which paths an agent file's glob claims\n\
  harvest summary DISCOVERY.json                    the count and bytes of every agent's stores, by format (JSON)\n\
  harvest index-doc LANG FILE|--text TEXT           the doc, functions and options of one script (powershell, rust, shell, batch, other)\n\
  harvest state-dir [--root DIR]                    the folder where `fieldkit harvest discover` keeps discovery.json\n\
  Not here: keeping discovery.json (`fieldkit harvest discover` saves it) and writing harvest.json + HARVEST.md.\n\
  A .zst store file is unpacked here (zstd.rs), no library needed.\n";

const TEXT_MAX: usize = 64 * 1024;
const RESULT_MAX: usize = 8 * 1024;
const REDACTED: &str = "[REDACTED]";

fn plen(x: &str) -> usize { x.chars().count() }
fn take(x: &str, k: usize) -> String { x.chars().take(k).collect() }
fn tail(x: &str, k: usize) -> String { let n = plen(x); x.chars().skip(n.saturating_sub(k)).collect() }
fn s(x: &str) -> Json { Json::Str(x.to_string()) }

// ---------- redact_text of fieldkit/capture/store.py ----------

fn al(c: u8) -> bool { c.is_ascii_alphanumeric() }
fn run_of(b: &[u8], from: usize, ok: impl Fn(u8) -> bool) -> usize { b[from.min(b.len())..].iter().take_while(|c| ok(**c)).count() }

fn sub_all(text: &str, f: &dyn Fn(&str, usize) -> Option<usize>) -> String {
    let mut out = String::with_capacity(text.len());
    let mut i = 0;
    while i < text.len() {
        match f(text, i) {
            Some(n) if n > 0 => { out.push_str(REDACTED); i += n; }
            _ => { let c = text[i..].chars().next().unwrap(); out.push(c); i += c.len_utf8(); }
        }
    }
    out
}

fn key_run(t: &str, from: usize) -> Option<usize> {
    // [A-Z ]* PRIVATE KEY ----- starting at `from`: the length up to and with the five dashes
    let b = t.as_bytes();
    let n = run_of(b, from, |c| c.is_ascii_uppercase() || c == b' ');
    let run = &t[from..from + n];
    if run.ends_with("PRIVATE KEY") && t[from + n..].starts_with("-----") { Some(n + 5) } else { None }
}

fn private_key(t: &str, i: usize) -> Option<usize> {
    let rest = &t[i..];
    let head = rest.strip_prefix("-----BEGIN ")?;
    let h = "-----BEGIN ".len();
    let k = key_run(t, i + h)?;
    let _ = head;
    let body = i + h + k;
    let mut q = body;
    loop {
        if t[q..].starts_with("-----END ") {
            if let Some(e) = key_run(t, q + "-----END ".len()) { return Some(q + "-----END ".len() + e - i); }
        }
        if q == t.len() || (q + 1 == t.len() && t.as_bytes()[q] == b'\n') { return Some(q - i); }
        q += t[q..].chars().next().map(|c| c.len_utf8()).unwrap_or(1);
    }
}

fn value_pattern(t: &str, i: usize) -> Option<usize> {
    let b = t.as_bytes();
    if i >= t.len() { return None; }
    for q in [b'"', b'\''] {
        if b[i] == q { if let Some(e) = t[i + 1..].find(q as char) { return Some(1 + e + 1); } }
    }
    let n = t[i..].find(char::is_whitespace).unwrap_or(t.len() - i);
    if n > 0 { Some(n) } else { None }
}

fn lit_ci(t: &str, i: usize, w: &str) -> bool { t.len() >= i + w.len() && t.is_char_boundary(i + w.len()) && t[i..i + w.len()].eq_ignore_ascii_case(w) }

fn ws_run(t: &str, i: usize, extra_eq: bool) -> usize {
    let mut n = 0;
    for c in t[i..].chars() { if c.is_whitespace() || (extra_eq && c == '=') { n += c.len_utf8(); } else { break; } }
    n
}

/// every end of the keyword group of alternative 1 at `i`, in the order the regex tries them
fn kw1_ends(t: &str, i: usize) -> Vec<usize> {
    let mut out = Vec::new();
    for w in ["password", "passwd", "pwd", "token", "secret"] { if lit_ci(t, i, w) { out.push(i + w.len()); } }
    if lit_ci(t, i, "api") {
        let b = t.as_bytes();
        let j = i + 3;
        if j < t.len() && (b[j] == b'-' || b[j] == b'_') && lit_ci(t, j + 1, "key") { out.push(j + 4); }
        if lit_ci(t, j, "key") { out.push(j + 3); }
    }
    if lit_ci(t, i, "apikey") { out.push(i + 6); }
    if lit_ci(t, i, "auth") { out.push(i + 4); }
    if lit_ci(t, i, "credential") {
        if lit_ci(t, i + 10, "s") { out.push(i + 11); }
        out.push(i + 10);
    }
    out
}

fn arg_match(t: &str, i: usize) -> Option<(usize, usize)> {
    // alternative 1: --?KEY[=\s]+VALUE
    if t.as_bytes()[i] == b'-' {
        let mut starts = Vec::new();
        if t[i + 1..].starts_with('-') { starts.push(i + 2); }
        starts.push(i + 1);
        for st in starts {
            for e in kw1_ends(t, st) {
                let b = t.as_bytes();
                let run = { let mut n = 0; for c in t[e..].chars() { if c.is_whitespace() || c == '=' { n += c.len_utf8(); } else { break; } } n };
                let _ = b;
                let mut l = run;
                while l >= 1 {
                    if t.is_char_boundary(e + l) { if let Some(v) = value_pattern(t, e + l) { return Some((e + l - i, e + l + v - i)); } }
                    l -= 1;
                }
            }
        }
    }
    // alternative 2: \b[A-Za-z_]*(KW)[A-Za-z_]*\s*=\s*VALUE
    let prev_word = t[..i].chars().next_back().map_or(false, |c| c.is_alphanumeric() || c == '_');
    let cur_word = t[i..].chars().next().map_or(false, |c| c.is_alphanumeric() || c == '_');
    if !prev_word && cur_word {
        let b = t.as_bytes();
        let end_letters = i + run_of(b, i, |c| c.is_ascii_alphabetic() || c == b'_');
        let mut p = end_letters;
        loop {
            let mut ends = Vec::new();
            for w in ["password", "passwd", "token", "secret"] { if lit_ci(t, p, w) { ends.push(p + w.len()); } }
            if lit_ci(t, p, "api") {
                let j = p + 3;
                if j < t.len() && (b[j] == b'-' || b[j] == b'_') && lit_ci(t, j + 1, "key") { ends.push(j + 4); }
                if lit_ci(t, j, "key") { ends.push(j + 3); }
            }
            if lit_ci(t, p, "apikey") { ends.push(p + 6); }
            for q in ends {
                let r = q + run_of(b, q, |c| c.is_ascii_alphabetic() || c == b'_');
                let sp = ws_run(t, r, false);
                let eq = r + sp;
                if eq < t.len() && b[eq] == b'=' {
                    let after = eq + 1;
                    let sp2 = ws_run(t, after, false);
                    let mut l = sp2;
                    loop {
                        if t.is_char_boundary(after + l) { if let Some(v) = value_pattern(t, after + l) { return Some((after + l - i, after + l + v - i)); } }
                        if l == 0 { break; }
                        l -= 1;
                    }
                }
            }
            if p == i { break; }
            p -= 1;
        }
    }
    // alternative 3: authorization:\s*(bearer|basic)\s+VALUE
    if lit_ci(t, i, "authorization:") {
        let a = i + "authorization:".len();
        let a = a + ws_run(t, a, false);
        for w in ["bearer", "basic"] {
            if lit_ci(t, a, w) {
                let e = a + w.len();
                let mut l = ws_run(t, e, false);
                while l >= 1 {
                    if let Some(v) = value_pattern(t, e + l) { return Some((e + l - i, e + l + v - i)); }
                    l -= 1;
                }
            }
        }
    }
    // alternative 4: bearer\s+VALUE
    if lit_ci(t, i, "bearer") {
        let e = i + 6;
        let mut l = ws_run(t, e, false);
        while l >= 1 {
            if let Some(v) = value_pattern(t, e + l) { return Some((e + l - i, e + l + v - i)); }
            l -= 1;
        }
    }
    None
}

pub(crate) fn redact_text(text: &str) -> String {
    let cls_a = |c: u8| al(c);
    let mut t = text.to_string();
    let pats: Vec<Box<dyn Fn(&str, usize) -> Option<usize>>> = vec![
        Box::new(move |t, i| { let b = t.as_bytes(); let r = &t[i..]; if r.starts_with("gh") && b.get(i + 2).map_or(false, |c| b"pousr".contains(c)) && b.get(i + 3) == Some(&b'_') { let n = run_of(b, i + 4, cls_a); if n >= 20 { return Some(4 + n); } } None }),
        Box::new(|t, i| { let b = t.as_bytes(); if t[i..].starts_with("github_pat_") { let n = run_of(b, i + 11, |c| al(c) || c == b'_'); if n >= 20 { return Some(11 + n); } } None }),
        Box::new(|t, i| { let b = t.as_bytes(); if t[i..].starts_with("sk-") { let n = run_of(b, i + 3, |c| al(c) || c == b'_' || c == b'-'); if n >= 16 { return Some(3 + n); } } None }),
        Box::new(|t, i| { let b = t.as_bytes(); if t[i..].starts_with("AKIA") && run_of(&b[..(i + 20).min(b.len())], i + 4, |c| c.is_ascii_digit() || c.is_ascii_uppercase()) == 16 { return Some(20); } None }),
        Box::new(|t, i| { let b = t.as_bytes(); if t[i..].starts_with("AIza") { let n = run_of(b, i + 4, |c| al(c) || c == b'_' || c == b'-'); if n >= 30 { return Some(4 + n); } } None }),
        Box::new(|t, i| { let b = t.as_bytes(); let r = &t[i..]; if r.starts_with("xox") && b.get(i + 3).map_or(false, |c| b"abprs".contains(c)) && b.get(i + 4) == Some(&b'-') { let n = run_of(b, i + 5, |c| al(c) || c == b'-'); if n >= 10 { return Some(5 + n); } } None }),
        Box::new(|t, i| {
            let b = t.as_bytes();
            if !t[i..].starts_with("eyJ") { return None; }
            let c = |c: u8| al(c) || c == b'_' || c == b'-';
            let n1 = run_of(b, i + 3, c);
            if n1 < 10 || b.get(i + 3 + n1) != Some(&b'.') { return None; }
            let p2 = i + 3 + n1 + 1;
            let n2 = run_of(b, p2, c);
            if n2 < 10 || b.get(p2 + n2) != Some(&b'.') { return None; }
            let p3 = p2 + n2 + 1;
            Some(p3 + run_of(b, p3, c) - i)
        }),
        Box::new(private_key),
    ];
    for p in &pats { t = sub_all(&t, p.as_ref()); }
    // the argument shapes keep their first group and hide the value
    let mut out = String::with_capacity(t.len());
    let mut i = 0;
    while i < t.len() {
        if let Some((g, total)) = arg_match(&t, i) { if total > 0 { out.push_str(&t[i..i + g]); out.push_str(REDACTED); i += total; continue; } }
        let c = t[i..].chars().next().unwrap();
        out.push(c);
        i += c.len_utf8();
    }
    out
}

// ---------- events ----------

fn quote(o: &mut String, x: &str, ascii: bool) {
    o.push('"');
    for c in x.chars() {
        match c {
            '"' => o.push_str("\\\""), '\\' => o.push_str("\\\\"), '\n' => o.push_str("\\n"), '\r' => o.push_str("\\r"), '\t' => o.push_str("\\t"),
            '\u{8}' => o.push_str("\\b"), '\u{c}' => o.push_str("\\f"),
            c if (c as u32) < 0x20 => o.push_str(&format!("\\u{:04x}", c as u32)),
            c if ascii && (c as u32) > 0x7e && (c as u32) != 0x7f || (ascii && c == '\u{7f}' && false) => {
                let mut b = [0u16; 2];
                for u in c.encode_utf16(&mut b) { o.push_str(&format!("\\u{:04x}", u)); }
            }
            c => o.push(c),
        }
    }
    o.push('"');
}

/// json.dumps: `sep` is Python's default (", ", ": ") or the canonical (",", ":"); `ascii` is ensure_ascii; `sorted` is sort_keys.
fn dumps(j: &Json, ascii: bool, compact: bool, sorted: bool) -> String {
    let (ci, cc) = if compact { (",", ":") } else { (", ", ": ") };
    let mut o = String::new();
    fn w(j: &Json, o: &mut String, ascii: bool, ci: &str, cc: &str, sorted: bool) {
        match j {
            Json::Null => o.push_str("null"), Json::Bool(b) => o.push_str(if *b { "true" } else { "false" }),
            Json::Num(n) => o.push_str(&if n.fract() == 0.0 && n.abs() < 1e15 { format!("{}", *n as i64) } else { format!("{n}") }),
            Json::Str(x) => quote(o, x, ascii),
            Json::Arr(a) => { o.push('['); for (i, v) in a.iter().enumerate() { if i > 0 { o.push_str(ci); } w(v, o, ascii, ci, cc, sorted); } o.push(']'); }
            Json::Obj(m) => {
                let mut items: Vec<&(String, Json)> = m.iter().collect();
                if sorted { items.sort_by(|a, b| a.0.encode_utf16().cmp(b.0.encode_utf16())); }
                o.push('{');
                for (i, (k, v)) in items.into_iter().map(|x| (&x.0, &x.1)).enumerate() { if i > 0 { o.push_str(ci); } quote(o, k, ascii); o.push_str(cc); w(v, o, ascii, ci, cc, sorted); }
                o.push('}');
            }
        }
    }
    w(j, &mut o, ascii, ci, cc, sorted);
    o
}

/// Python's repr of a str
fn repr_str(x: &str) -> String {
    let q = if x.contains('\'') && !x.contains('"') { '"' } else { '\'' };
    let mut o = String::new();
    o.push(q);
    for c in x.chars() {
        match c {
            '\\' => o.push_str("\\\\"), '\n' => o.push_str("\\n"), '\r' => o.push_str("\\r"), '\t' => o.push_str("\\t"),
            c if c == q => { o.push('\\'); o.push(c); }
            c if (c as u32) < 0x20 || c as u32 == 0x7f => o.push_str(&format!("\\x{:02x}", c as u32)),
            c => o.push(c),
        }
    }
    o.push(q);
    o
}
/// str(x) for any JSON value, as Python prints it (lists and dicts as their repr)
fn py_str(j: &Json) -> String {
    match j {
        Json::Str(x) => x.clone(),
        other => repr(other),
    }
}
fn repr(j: &Json) -> String {
    match j {
        Json::Null => "None".into(), Json::Bool(b) => if *b { "True".into() } else { "False".into() },
        Json::Num(n) => if n.fract() == 0.0 && n.abs() < 1e15 { format!("{}", *n as i64) } else { format!("{n}") },
        Json::Str(x) => repr_str(x),
        Json::Arr(a) => format!("[{}]", a.iter().map(repr).collect::<Vec<_>>().join(", ")),
        Json::Obj(m) => format!("{{{}}}", m.iter().map(|(k, v)| format!("{}: {}", repr_str(k), repr(v))).collect::<Vec<_>>().join(", ")),
    }
}
/// `str(x or "")`
fn or_empty(j: &Json) -> String { if truthy(j) { py_str(j) } else { String::new() } }

fn cut(text: &str, limit: usize) -> String {
    let n = plen(text);
    if n <= limit { return text.to_string(); }
    let head = limit / 3;
    format!("{}\n[...cut...]\n{}", take(text, head), tail(text, limit - head))
}

fn days_from(y: i64, m: i64, d: i64) -> i64 {
    let y = if m <= 2 { y - 1 } else { y };
    let era = y.div_euclid(400);
    let yoe = y.rem_euclid(400);
    let mp = if m > 2 { m - 3 } else { m + 9 };
    let doy = (153 * mp + 2) / 5 + d - 1;
    era * 146097 + yoe * 365 + yoe / 4 - yoe / 100 + doy - 719468
}
fn civil(z: i64) -> (i64, i64, i64) {
    let z = z + 719468;
    let era = z.div_euclid(146097);
    let doe = z.rem_euclid(146097);
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    (yoe + era * 400 + if m <= 2 { 1 } else { 0 }, m, d)
}
fn zulu(secs: i64) -> String {
    let (y, m, d) = civil(secs.div_euclid(86400));
    let r = secs.rem_euclid(86400);
    format!("{y:04}-{m:02}-{d:02}T{:02}:{:02}:{:02}Z", r / 3600, r % 3600 / 60, r % 60)
}

fn digits(t: &str, n: usize) -> Option<i64> { if t.len() == n && t.bytes().all(|c| c.is_ascii_digit()) { t.parse().ok() } else { None } }

/// datetime.fromisoformat for the shapes agents write, as UTC seconds
fn iso_secs(text: &str) -> Option<i64> {
    let t = text.replace('Z', "+00:00");
    let (date, rest) = (t.get(..10)?, t.get(10..)?);
    let (y, m, d) = (digits(date.get(..4)?, 4)?, digits(date.get(5..7)?, 2)?, digits(date.get(8..10)?, 2)?);
    if date.as_bytes()[4] != b'-' || date.as_bytes()[7] != b'-' || !(1..=12).contains(&m) || !(1..=31).contains(&d) { return None; }
    let mut secs = days_from(y, m, d) * 86400;
    if rest.is_empty() { return Some(secs); }
    let rest = rest.strip_prefix('T').or_else(|| rest.strip_prefix(' '))?;
    let (clock, off) = match rest.find(|c| c == '+' || c == '-') { Some(i) => (&rest[..i], &rest[i..]), None => (rest, "") };
    let mut p = clock.split(':');
    let hh = digits(p.next()?, 2)?;
    let mm = digits(p.next()?, 2)?;
    let ss_text = p.next().unwrap_or("00");
    let (ss, frac) = ss_text.split_once('.').unwrap_or((ss_text, ""));
    let ss = digits(ss, 2)?;
    if !frac.is_empty() && !(frac.len() <= 6 && frac.bytes().all(|c| c.is_ascii_digit())) { return None; }
    if p.next().is_some() || hh > 23 || mm > 59 || ss > 59 { return None; }
    secs += hh * 3600 + mm * 60 + ss;
    if !off.is_empty() {
        let sign = if off.starts_with('-') { -1 } else { 1 };
        let mut q = off[1..].split(':');
        let oh = digits(q.next()?, 2)?;
        let om = q.next().map(|x| digits(x, 2)).unwrap_or(Some(0))?;
        secs -= sign * (oh * 3600 + om * 60);
    }
    Some(secs)
}

fn iso(v: &Json) -> String {
    let n = match v {
        Json::Null | Json::Bool(_) => return String::new(),
        Json::Str(x) => {
            let t = x.trim();
            if t.is_empty() { return String::new(); }
            match t.parse::<f64>() { Ok(f) if f.is_finite() => f, Ok(_) => return String::new(), Err(_) => return iso_secs(t).map(zulu).unwrap_or_default() }
        }
        Json::Num(n) => *n,
        _ => return String::new(),
    };
    let mut v = n;
    if v > 1e14 { v /= 1e6; } else if v > 1e11 { v /= 1e3; }
    if !v.is_finite() || v.abs() > 253402300799.0 || v < -62135596800.0 { return String::new(); }
    let secs = v.floor() as i64;
    let us = ((v - v.floor()) * 1e6).round() as i64;
    zulu(if us >= 1_000_000 { secs + 1 } else { secs })
}

struct Ev { agent: &'static str, session: String, time: Json, kind: &'static str, text: String, result: String, cwd: String, files: Vec<String>, role: Json, tool: String, source: String }

fn make(e: Ev) -> Json {
    let text = cut(&redact_text(&e.text), TEXT_MAX);
    let result = cut(&redact_text(&e.result), RESULT_MAX);
    let time = iso(&e.time);
    let ident = Json::Arr(vec![s(e.agent), s(&e.session), s(&time), s(e.kind), s(&text), s(&result)]);
    let id = crate::run::sha256(dumps(&ident, false, true, true).as_bytes());
    Json::Obj(vec![
        ("id".into(), s(&id)), ("agent".into(), s(e.agent)), ("session".into(), s(&e.session)), ("time".into(), s(&time)), ("kind".into(), s(e.kind)),
        ("text".into(), s(&text)), ("result".into(), s(&result)), ("exit".into(), Json::Null), ("cwd".into(), s(&e.cwd)),
        ("files".into(), Json::Arr(e.files.iter().map(|f| s(f)).collect())), ("role".into(), e.role), ("tool".into(), s(&e.tool)), ("source".into(), s(&e.source)),
    ])
}

fn ev(agent: &'static str, session: &str, time: &Json, kind: &'static str, source: &str) -> Ev {
    Ev { agent, session: session.to_string(), time: time.clone(), kind, text: String::new(), result: String::new(), cwd: String::new(), files: vec![], role: s(""), tool: String::new(), source: source.to_string() }
}

fn kind_of(tool: &str) -> &'static str {
    let t = tool.to_lowercase();
    if matches!(t.as_str(), "bash" | "shell" | "exec_command" | "local_shell" | "powershell") { "command" }
    else if matches!(t.as_str(), "edit" | "write" | "apply_patch" | "multiedit") { "edit" } else { "tool_call" }
}

fn text_of(content: &Json) -> String {
    match content {
        Json::Str(x) => x.clone(),
        Json::Arr(a) => a.iter().filter_map(|c| match c.get("text") { Json::Str(x) if matches!(c, Json::Obj(_)) => Some(x.clone()), _ => None }).collect::<Vec<_>>().join("\n"),
        _ => String::new(),
    }
}

fn or_json(a: &Json, b: Json) -> Json { if truthy(a) { a.clone() } else { b } }
fn is_obj(j: &Json) -> bool { matches!(j, Json::Obj(_)) }
fn str_files(args: &Json, keys: &[&str]) -> Vec<String> {
    if !is_obj(args) { return vec![]; }
    keys.iter().filter_map(|k| if let Json::Str(x) = args.get(k) { Some(x.clone()) } else { None }).collect()
}
fn stem(path: &str) -> String { Path::new(path).file_stem().map(|x| x.to_string_lossy().to_string()).unwrap_or_default() }
fn name_of(path: &str) -> String { Path::new(path).file_name().map(|x| x.to_string_lossy().to_string()).unwrap_or_default() }

/// read._lines(): the lines of a store file; a finished .zst session is unpacked here (zstd.rs), no library.
fn json_lines(path: &str) -> Result<Vec<(usize, Json)>, String> {
    let mut b = fs::read(path).map_err(|e| format!("{path}: {e}"))?;
    if path.ends_with(".zst") { b = crate::zstd::decompress(&b).map_err(|e| format!("{path}: {e}"))?; }
    let text = String::from_utf8_lossy(&b).replace("\r\n", "\n").replace('\r', "\n");
    let mut out = Vec::new();
    for (i, line) in text.lines().enumerate() {
        if let Ok(j) = json::parse(line) { if is_obj(&j) { out.push((i + 1, j)); } }
    }
    Ok(out)
}

fn read_claude(path: &str) -> Result<Vec<Json>, String> {
    let mut out = Vec::new();
    for (n, o) in json_lines(path)? {
        let m = o.get("message");
        if !is_obj(m) { continue; }
        let sess = { let x = o.get("sessionId"); if truthy(x) { py_str(x) } else { stem(path) } };
        let src = format!("{path}:{n}");
        let base = |kind: &'static str| { let mut e = ev("claude", &sess, o.get("timestamp"), kind, &src); e.cwd = or_empty(o.get("cwd")); e };
        let role = if has(m, "role") { m.get("role").clone() } else { s("") };
        match m.get("content") {
            Json::Str(x) => { let mut e = base("message"); e.text = x.clone(); e.role = role; out.push(make(e)); }
            Json::Arr(items) => for c in items {
                if !is_obj(c) { continue; }
                match pystr(c.get("type")).as_str() {
                    "text" if has(c, "type") => { let mut e = base("message"); e.text = if has(c, "text") { or_empty(c.get("text")) } else { String::new() }; e.role = role.clone(); out.push(make(e)); }
                    "tool_use" => {
                        let inp = or_json(c.get("input"), Json::Obj(vec![]));
                        let name = if has(c, "name") { c.get("name").clone() } else { s("") };
                        let kind = kind_of(&py_str(&name));
                        let mut e = base(kind);
                        e.text = if kind == "command" && is_obj(&inp) { or_empty(inp.get("command")) } else { dumps(&inp, false, false, false) };
                        e.tool = or_empty(&name); e.files = str_files(&inp, &["file_path", "path"]); e.role = role.clone();
                        out.push(make(e));
                    }
                    "tool_result" => { let mut e = base("event"); e.text = "tool_result".into(); e.result = text_of(c.get("content")); e.role = role.clone(); out.push(make(e)); }
                    _ => {}
                }
            },
            _ => {}
        }
    }
    Ok(out)
}

fn read_codex(path: &str) -> Result<Vec<Json>, String> {
    let mut out = Vec::new();
    let mut session = name_of(path).split('.').next().unwrap_or("").to_string();
    for (n, o) in json_lines(path)? {
        let p = if is_obj(o.get("payload")) { o.get("payload") } else { &o };
        if pystr(o.get("type")) == "session_meta" && has(&o, "type") { session = if truthy(p.get("id")) { py_str(p.get("id")) } else { session }; continue; }
        let src = format!("{path}:{n}");
        let t = pystr(p.get("type"));
        let base = |kind: &'static str| ev("codex", &session, o.get("timestamp"), kind, &src);
        match t.as_str() {
            "message" => { let mut e = base("message"); e.text = text_of(p.get("content")); e.role = if has(p, "role") { p.get("role").clone() } else { s("") }; out.push(make(e)); }
            "function_call" | "local_shell_call" | "custom_tool_call" => {
                let mut args = ["arguments", "input", "action"].iter().map(|k| p.get(k)).find(|j| truthy(j)).cloned().unwrap_or(s(""));
                if let Json::Str(x) = &args { if let Ok(j) = json::parse(x) { args = j; } }
                let mut cmd = if is_obj(&args) { let c = args.get("command"); if truthy(c) { c.clone() } else { args.get("cmd").clone() } } else { Json::Null };
                if let Json::Arr(a) = &cmd { cmd = s(&a.iter().map(py_str).collect::<Vec<_>>().join(" ")); }
                let name = if truthy(p.get("name")) { py_str(p.get("name")) } else { "shell".to_string() };
                let kind = if truthy(&cmd) { "command" } else { kind_of(&name) };
                let mut e = base(kind);
                e.text = if truthy(&cmd) { py_str(&cmd) } else if let Json::Str(x) = &args { x.clone() } else { dumps(&args, false, false, false) };
                e.tool = name; e.role = s("assistant");
                out.push(make(e));
            }
            "function_call_output" | "custom_tool_call_output" => {
                let o2 = p.get("output");
                let mut e = base("event");
                e.text = "tool_result".into();
                e.result = if let Json::Str(x) = o2 { x.clone() } else { dumps(o2, true, false, false) };
                out.push(make(e));
            }
            _ => {}
        }
    }
    Ok(out)
}

fn read_copilot(path: &str) -> Result<Vec<Json>, String> {
    let mut out = Vec::new();
    let mut session = Path::new(path).parent().map(|d| name_of(&d.to_string_lossy())).unwrap_or_default();
    let mut cwd = String::new();
    for (n, o) in json_lines(path)? {
        let d = if is_obj(o.get("data")) { o.get("data").clone() } else { Json::Obj(vec![]) };
        let t = if has(&o, "type") { pystr(o.get("type")) } else { String::new() };
        if t == "session.start" {
            if truthy(d.get("sessionId")) { session = py_str(d.get("sessionId")); }
            cwd = or_empty(d.get("context").get("cwd"));
            continue;
        }
        let src = format!("{path}:{n}");
        let base = |kind: &'static str| { let mut e = ev("copilot", &session, o.get("timestamp"), kind, &src); e.cwd = cwd.clone(); e };
        match t.as_str() {
            "user.message" | "assistant.message" => if truthy(d.get("content")) {
                let mut e = base("message"); e.text = py_str(d.get("content")); e.role = s(t.split('.').next().unwrap_or("")); out.push(make(e));
            },
            "tool.execution_start" => {
                let name = or_empty(d.get("toolName"));
                let args = or_json(d.get("arguments"), Json::Obj(vec![]));
                let cmd = if is_obj(&args) { args.get("command").clone() } else { Json::Null };
                let is_cmd = matches!(cmd, Json::Str(_));
                let mut e = base(if is_cmd { "command" } else { kind_of(&name) });
                e.text = if let Json::Str(x) = &cmd { x.clone() } else { dumps(&args, false, false, false) };
                e.tool = name; e.files = str_files(&args, &["path", "file_path"]); e.role = s("assistant");
                out.push(make(e));
            }
            "tool.execution_complete" => {
                let r0 = d.get("result");
                let r = if is_obj(r0) { if has(r0, "content") { r0.get("content").clone() } else { s("") } } else { r0.clone() };
                let mut e = base("event"); e.text = "tool_result".into();
                e.result = if let Json::Str(x) = &r { x.clone() } else { dumps(&r, true, false, false) };
                out.push(make(e));
            }
            "session.error" => { let mut e = base("event"); e.text = "error".into(); e.result = if has(&d, "message") { py_str(d.get("message")) } else { String::new() }; out.push(make(e)); }
            _ => {}
        }
    }
    Ok(out)
}

fn read_gemini(path: &str) -> Result<Vec<Json>, String> {
    let b = fs::read(path).map_err(|e| format!("{path}: {e}"))?;
    let text = String::from_utf8_lossy(&b).replace("\r\n", "\n").replace('\r', "\n");
    let Ok(data) = json::parse(&text) else { return Ok(vec![]) };
    let mut out = Vec::new();
    if let Json::Arr(list) = &data {
        for (i, o) in list.iter().enumerate() {
            if is_obj(o) { if let Json::Str(m) = o.get("message") {
                let src = format!("{path}:{}", i + 1);
                let sid = if has(o, "sessionId") { py_str(o.get("sessionId")) } else { String::new() };
                let mut e = ev("gemini", &sid, o.get("timestamp"), "message", &src);
                e.text = m.clone(); e.role = s(if pystr(o.get("type")) == "user" && has(o, "type") { "user" } else { "assistant" });
                out.push(make(e));
            } }
        }
        return Ok(out);
    }
    if !is_obj(&data) { return Ok(out); }
    let session = if truthy(data.get("sessionId")) { py_str(data.get("sessionId")) } else { stem(path) };
    let msgs: &[Json] = if truthy(data.get("messages")) { data.get("messages").arr() } else { &[] };
    for (i, m) in msgs.iter().enumerate() {
        if !is_obj(m) { continue; }
        let src = format!("{path}:{}", i + 1);
        let time = or_json(m.get("timestamp"), data.get("startTime").clone());
        let role = s(if pystr(m.get("type")) == "user" && has(m, "type") { "user" } else { "assistant" });
        let text = if let Json::Str(x) = m.get("content") { x.clone() } else { text_of(m.get("content")) };
        if !text.is_empty() { let mut e = ev("gemini", &session, &time, "message", &src); e.text = text; e.role = role; out.push(make(e)); }
        for c in if truthy(m.get("toolCalls")) { m.get("toolCalls").arr() } else { &[] } {
            if !is_obj(c) { continue; }
            let name = or_empty(c.get("name"));
            let args = or_json(c.get("args"), Json::Obj(vec![]));
            let cmd = if is_obj(&args) { args.get("command").clone() } else { Json::Null };
            let is_cmd = matches!(cmd, Json::Str(_));
            let res = if !c.get("resultDisplay").is_null() { c.get("resultDisplay") } else { c.get("result") };
            let mut e = ev("gemini", &session, &time, if is_cmd { "command" } else { kind_of(&name) }, &src);
            e.text = if let Json::Str(x) = &cmd { x.clone() } else { dumps(&args, false, false, false) };
            e.tool = name; e.files = str_files(&args, &["file_path", "path", "absolute_path"]); e.role = s("assistant");
            e.result = if let Json::Str(x) = res { x.clone() } else if truthy(res) { dumps(res, false, false, false) } else { String::new() };
            out.push(make(e));
        }
    }
    Ok(out)
}

// ---------- the script index: find and markdown ----------

fn tokens(x: &str) -> Vec<String> {
    let mut out = Vec::new();
    let mut cur = String::new();
    for c in x.to_lowercase().chars() {
        if c.is_ascii_lowercase() || c.is_ascii_digit() { cur.push(c); } else if !cur.is_empty() { out.push(std::mem::take(&mut cur)); }
    }
    if !cur.is_empty() { out.push(cur); }
    out
}
fn join_list(j: &Json) -> String { j.arr().iter().map(pystr).collect::<Vec<_>>().join(" ") }

fn find(index: &[Json], query: &str, limit: usize) -> Vec<Json> {
    let q: Vec<String> = tokens(query).into_iter().filter(|w| plen(w) > 2).collect();
    let mut scored: Vec<(usize, &Json)> = Vec::new();
    for e in index {
        if truthy(e.get("is_test")) { continue; }
        let fields: [(String, usize); 6] = [(pystr(e.get("title")), 4), (pystr(e.get("id")), 3), (join_list(e.get("functions")), 2), (pystr(e.get("summary")), 2), (join_list(e.get("options")), 1), (join_list(e.get("touches")), 1)];
        let mut score = 0;
        for (text, w) in &fields {
            let toks: BTreeSet<String> = tokens(text).into_iter().collect();
            score += w * q.iter().filter(|t| toks.contains(*t) || toks.iter().any(|x| x.starts_with(t.as_str()))).count();
        }
        if score > 0 { scored.push((score, e)); }
    }
    scored.sort_by(|a, b| b.0.cmp(&a.0).then_with(|| pystr(a.1.get("id")).cmp(&pystr(b.1.get("id")))));
    scored.into_iter().take(limit).map(|(sc, e)| {
        let mut m = if let Json::Obj(m) = e { m.clone() } else { vec![] };
        let v = Json::Num(sc as f64);
        if let Some(slot) = m.iter_mut().find(|(k, _)| k == "score") { slot.1 = v; } else { m.push(("score".into(), v)); }
        Json::Obj(m)
    }).collect()
}

fn to_markdown(index: &[Json]) -> String {
    let tests = index.iter().filter(|e| truthy(e.get("is_test"))).count();
    let mut out: Vec<String> = vec!["# Harvest index".into(), String::new(),
        format!("{} scripts, {} tests. One line each: path - what it does [language, lines, touches].", index.len() - tests, tests), String::new()];
    let mut order: Vec<String> = Vec::new();
    for e in index { let src = pystr(e.get("source")); if !order.contains(&src) { order.push(src); } }
    for src in order {
        let items: Vec<&Json> = index.iter().filter(|e| pystr(e.get("source")) == src).collect();
        let tools: Vec<&&Json> = items.iter().filter(|e| !truthy(e.get("is_test"))).collect();
        out.push(format!("## {} ({} scripts, {} tests)", src, tools.len(), items.len() - tools.len()));
        for e in tools {
            let mut flags: Vec<String> = vec![if truthy(e.get("language")) { pystr(e.get("language")) } else { "?".into() }, format!("{} lines", pystr(e.get("lines")))];
            flags.extend(e.get("touches").arr().iter().take(4).map(pystr));
            if !truthy(e.get("portable")) { flags.push("hard-coded home".into()); }
            let title = if truthy(e.get("title")) { pystr(e.get("title")) } else { "(no description)".into() };
            out.push(format!("- `{}` - {} [{}]", pystr(e.get("id")), title, flags.join(", ")));
        }
        out.push(String::new());
    }
    out.join("\n")
}

// ---------- the verb ----------

pub fn try_run(args: &[String]) -> Option<Result<u8, (u8, String)>> {
    let (at, help_first) = if args.first().map(String::as_str) == Some("help") { (1, true) } else { (0, false) };
    if args.get(at).map(String::as_str) != Some("harvest") { return None; }
    let rest = &args[at + 1..];
    let first = rest.first().map(String::as_str).unwrap_or("");
    if !help_first && !matches!(first, "read" | "find" | "markdown" | "-h" | "--help") { return None; }
    Some(run(rest, help_first))
}

fn run(args: &[String], help_first: bool) -> Result<u8, (u8, String)> {
    let (mut pos, mut format, mut limit, mut help) = (Vec::<String>::new(), None::<String>, 10usize, help_first);
    let mut i = 0;
    while i < args.len() {
        let a = args[i].as_str();
        let mut val = |n: &str| -> Result<String, (u8, String)> { i += 1; args.get(i).cloned().ok_or((2, format!("{n} needs a value"))) };
        match a {
            "-h" | "--help" => help = true,
            "--format" => format = Some(val(a)?),
            "--limit" => limit = val(a)?.parse().map_err(|_| (2, "--limit needs a number".to_string()))?,
            x => pos.push(x.to_string()),
        }
        i += 1;
    }
    if help || pos.is_empty() { print!("{HELP}"); return Ok(if help { 0 } else { 2 }); }
    let index = |p: &str| -> Result<Vec<Json>, (u8, String)> {
        let b = fs::read(p).map_err(|e| (1, format!("{p}: {e}")))?;
        Ok(json::parse(&decode_ignore(&b)).map_err(|e| (1, format!("{p}: {e}")))?.arr().to_vec())
    };
    match pos[0].as_str() {
        "read" => {
            let path = pos.get(1).ok_or((2, "harvest read PATH --format F".to_string()))?;
            let f = format.ok_or((2, "--format is needed: claude-jsonl, codex-rollout, copilot-events or gemini-json".to_string()))?;
            let evs = match f.as_str() {
                "claude-jsonl" => read_claude(path), "codex-rollout" => read_codex(path), "copilot-events" => read_copilot(path), "gemini-json" => read_gemini(path),
                o => return Err((2, format!("argument --format: invalid choice: '{o}' (choose from claude-jsonl, codex-rollout, copilot-events, gemini-json)"))),
            }.map_err(|e| (1, e))?;
            for e in &evs { println!("{}", dumps(e, false, false, false)); }
            Ok(if evs.is_empty() { 3 } else { 0 })
        }
        "find" => {
            let p = pos.get(1).ok_or((2, "harvest find INDEX.json WORDS...".to_string()))?;
            let hits = find(&index(p)?, &pos[2..].join(" "), limit);
            println!("{}", dumps(&Json::Arr(hits), false, false, false));
            Ok(0)
        }
        "markdown" => {
            let p = pos.get(1).ok_or((2, "harvest markdown INDEX.json".to_string()))?;
            println!("{}", to_markdown(&index(p)?));
            Ok(0)
        }
        o => Err((2, format!("harvest: unknown verb {o}"))),
    }
}
