//! G17.29 wave 3: the screens of `fk relapse` and `fk relapse verify`, moved from fieldkit/desk/relapse.py, worklist.py
//! and forensic.py. Every verb takes the result folder of `relapse scan` (DIR; else $FIELDKIT_RELAPSE_DIR), has no AI
//! model, no network and no machine path. The old Python readers stay; tests/test_session_parity.py compares both,
//! field by field, on fixture logs. The screens are plain text; the framed terminal screen is the TUI wave.
//!   relapse show DIR | open DIR | json DIR | todo DIR [--mistakes FILE] [--format json]
//!   relapse export DIR [--dest OUT] [--mistakes FILE] [--format json] | week DIR --baseline FILE [--format json]
//!   relapse verify DIR [FILE ...] --prices FILE [--format json]

use crate::json::{self, Json};
use crate::inflate;
use std::collections::{HashMap, HashSet};
use std::fs::{self, File};
use std::io::{BufRead, BufReader, Read, Write};
use std::path::{Path, PathBuf};

pub struct Args {
    pub json: bool,
    pub dest: Option<PathBuf>,
    pub prices: Option<PathBuf>,
    pub mistakes: Option<PathBuf>,
    pub baseline: Option<PathBuf>,
}

type Fail = (u8, String);
const ROWS: usize = 8;


// ---------- small things: Python's text rules, so the answers are the same ----------

fn o(v: Vec<(&str, Json)>) -> Json { Json::Obj(v.into_iter().map(|(k, x)| (k.to_string(), x)).collect()) }
fn n(x: i64) -> Json { Json::Num(x as f64) }
fn s(x: &str) -> Json { Json::Str(x.to_string()) }

fn pynum(x: f64) -> String {
    if x.fract() == 0.0 && x.abs() < 1e15 { format!("{}", x as i64) } else { format!("{x}") }
}
/// Python's str() of a value.
fn py(j: &Json) -> String {
    match j {
        Json::Null => "None".into(),
        Json::Bool(b) => if *b { "True".into() } else { "False".into() },
        Json::Num(x) => pynum(*x),
        Json::Str(x) => x.clone(),
        x => x.dump(),
    }
}
fn truthy(j: &Json) -> bool {
    match j {
        Json::Null => false,
        Json::Bool(b) => *b,
        Json::Num(x) => *x != 0.0,
        Json::Str(x) => !x.is_empty(),
        Json::Arr(a) => !a.is_empty(),
        Json::Obj(a) => !a.is_empty(),
    }
}
fn has(j: &Json, k: &str) -> bool { j.keys().contains(&k) }
fn int(j: &Json) -> i64 { j.num().unwrap_or(0.0) as i64 }
fn commas(x: i64) -> String {
    let d = x.abs().to_string();
    let mut out = String::new();
    for (i, c) in d.chars().enumerate() {
        if i > 0 && (d.len() - i) % 3 == 0 { out.push(','); }
        out.push(c);
    }
    if x < 0 { format!("-{out}") } else { out }
}
/// A float as Python prints it (always a dot), with thousands commas.
fn pyfloat(x: f64) -> String {
    let t = if x.fract() == 0.0 { format!("{x:.1}") } else { format!("{x}") };
    let (a, b) = t.split_once('.').unwrap_or((&t, ""));
    format!("{}.{}", commas(a.parse().unwrap_or(0)), b)
}
fn round_even(x: f64) -> f64 {
    let r = x.round();
    if (x - x.trunc()).abs() == 0.5 && r % 2.0 != 0.0 { r - x.signum() } else { r }
}
fn head(x: &str, k: usize) -> String { x.chars().take(k).collect() }
fn base_name(x: &str) -> String { x.rsplit(['/', '\\']).next().unwrap_or("").to_string() }
fn plain(k: &str) -> String { PLAIN.iter().find(|p| p.0 == k).map_or(k, |p| p.1).to_string() }
fn who(k: &str) -> String { WHO.iter().find(|p| p.0 == k).map_or(k, |p| p.1).to_string() }
fn clip(x: &str, k: usize) -> String {
    let x = x.split_whitespace().collect::<Vec<_>>().join(" ");
    if x.chars().count() <= k { x } else { format!("{}...", head(&x, k - 3)) }
}
fn day(j: &Json) -> String { head(&(if truthy(j) { py(j) } else { "?".into() }), 10) }
/// `2026-12-10T00:50Z` -> `2026-12-10 00:50 UTC`
fn stamp_t(j: &Json) -> String {
    let t = if truthy(j) { py(j) } else { "?".into() };
    if t.chars().count() >= 16 { format!("{} {} UTC", head(&t, 10), t.chars().skip(11).take(5).collect::<String>()) } else { t }
}
fn section(title: &str, lines: Vec<String>) -> Vec<String> {
    let mut v = vec![String::new(), title.to_uppercase()];
    v.extend(lines);
    v
}
fn keybox(rows: &[(&str, &str)]) -> Vec<String> {
    let w = rows.iter().map(|r| r.0.chars().count()).max().unwrap_or(0);
    let mut v = vec!["WHAT TO TYPE NEXT".to_string()];
    v.extend(rows.iter().map(|(c, m)| format!("  {c:<w$}  {m}")));
    v
}

fn read(p: &Path) -> Option<String> { fs::read_to_string(p).ok().map(|t| t.replace("\r\n", "\n")) }
fn result(dir: &Path) -> Option<Json> { json::parse(&read(&dir.join("relapse.json"))?).ok() }
fn dir_of(rest: &[String]) -> Result<PathBuf, Fail> {
    rest.first().filter(|x| !x.is_empty()).map(PathBuf::from).or_else(|| std::env::var_os("FIELDKIT_RELAPSE_DIR").map(PathBuf::from))
        .ok_or((2, "needs DIR, the folder `relapse scan --out DIR` wrote (or set FIELDKIT_RELAPSE_DIR)".into()))
}

/// The rows of a .tsv file, one at a time: a month of logs does not fit in a small computer's memory.
fn tsv_each(p: &Path, f: &mut dyn FnMut(&HashMap<String, String>)) -> bool {
    let Ok(file) = File::open(p) else { return false };
    let mut lines = BufReader::new(file).split(b'\n');
    let line = |b: std::io::Result<Vec<u8>>| String::from_utf8_lossy(&b.unwrap_or_default()).trim_end_matches('\r').to_string();
    let Some(h) = lines.next() else { return true };
    let head: Vec<String> = line(h).split('\t').map(String::from).collect();
    for l in lines {
        let l = line(l);
        if l.trim().is_empty() { continue; }
        f(&head.iter().cloned().zip(l.split('\t').map(String::from)).collect());
    }
    true
}
fn tsv(p: &Path) -> Vec<HashMap<String, String>> {
    let mut v = Vec::new();
    tsv_each(p, &mut |r| v.push(r.clone()));
    v
}
fn g<'a>(r: &'a HashMap<String, String>, k: &str) -> &'a str { r.get(k).map_or("", |x| x.as_str()) }

// ---------- the screen: relapse show / open / json ----------

fn work_lines(r: &Json) -> Vec<String> {
    let work = r.get("worklist").arr();
    let p = r.get("period");
    let back = work.iter().filter(|w| truthy(w.get("came_back_after_fixed")) || truthy(w.get("came_back_after_a_promise"))).count();
    let kind = work.iter().filter(|w| truthy(w.get("came_back_after_a_promise_for_the_kind"))).count();
    let items = if has(r, "worklist_items") { py(r.get("worklist_items")) } else { work.len().to_string() };
    let mut out = vec![format!("{items} failures happened more than once, {} to {}.", day(p.get("from")), day(p.get("to"))),
                       format!("{back} came back after someone wrote, by name, that it was fixed or would be."),
                       format!("{kind} came back after a promise to repair that kind of failure.")];
    let rows: Vec<String> = work.iter().take(ROWS).map(|w| {
        let k = py(w.get("kind"));
        let what = if truthy(w.get("what")) { py(w.get("what")) } else { String::new() };
        format!("  {:>4}x  {}: {}", py(w.get("times")), clip(&plain(&k), 32), clip(&what, 40))
    }).collect();
    if !rows.is_empty() { out.extend(section("Worst first (times seen)", rows)); }
    out
}

fn lines(r: &Json) -> Vec<String> {
    if has(r, "worklist") {
        let mut v = work_lines(r);
        v.extend(rest(r));
        return v;
    }
    let after = |f: &Json| int(f.get("after_first_promise")).max(int(f.get("after_called_fixed")));
    let mut back: Vec<&Json> = r.get("failures").arr().iter().filter(|f| truthy(f.get("after_first_promise")) || truthy(f.get("after_called_fixed"))).collect();
    back.sort_by_key(|f| -after(f));
    let p = r.get("period");
    let mut out = vec![format!("{} kinds of failure came back after a promise to repair them, or after 'fixed'.", back.len()),
                       format!("Read: {} to {}, {} events, {} errors.", day(p.get("from")), day(p.get("to")), commas(int(r.get("events"))), commas(int(r.get("errors"))))];
    if !back.is_empty() {
        let mut rows: Vec<String> = back.iter().take(ROWS).map(|f| format!("  {:>5}  {}", after(f), plain(f.get("rule").s()))).collect();
        if back.len() > ROWS { rows.push(format!("         and {} more kinds, in the report", back.len() - ROWS)); }
        out.extend(section("Came back (times)", rows));
    }
    out.extend(rest(r));
    out
}

fn rest(r: &Json) -> Vec<String> {
    let mut out = Vec::new();
    let jobs = r.get("jobs");
    if truthy(jobs.get("extra_starts")) {
        let top = jobs.get("started_again").arr().first().cloned().unwrap_or(Json::Obj(vec![]));
        out.extend(section("Jobs started again", vec![format!("  {:>5}  starts of a job that had already run", py(jobs.get("extra_starts"))),
                                                      format!("  {:>5}  starts of one single job (the worst)", int(top.get("starts")))]));
    }
    let quiet: Vec<&Json> = r.get("sources").arr().iter().filter(|x| { let t = x.get("note"); !t.is_null() && !matches!(t.str(), Some("") | Some("not text")) }).collect();
    if !quiet.is_empty() {
        out.extend(section("Not read whole", quiet.iter().take(3).map(|x| format!("  {}: {}", head(&base_name(&py(x.get("name"))), 50), py(x.get("note")))).collect()));
    }
    out
}

/// -> (text, exit code), exactly as `fk relapse` shows it with no terminal around it.
pub fn screen(dir: &Path) -> (String, u8) {
    let Some(r) = result(dir) else {
        let mut b = vec!["Nothing has been read yet.".to_string(), String::new(),
                         "Give it a session log. It reads the file here, with no network and no AI model.".into(), String::new()];
        b.extend(keybox(&[("fk relapse FILE", "read one file (md, txt, jsonl, SQLite, zip)"), ("fk man relapse", "how it works, with examples")]));
        return (b.join("\n"), 0);
    };
    if !truthy(r.get("events")) {
        let mut b = vec!["No session was found in what you gave it, so nothing was counted.".to_string(),
                         "It reads conversation logs: who said what, which commands ran, what failed.".into(),
                         "A written report or a note about a session has none of that.".into(), String::new()];
        b.extend(keybox(&[("fk relapse FILE", "give it the session log itself (.jsonl, an export .md, a zip)")]));
        return (b.join("\n"), 3);
    }
    let mut b = lines(&r);
    b.push(String::new());
    b.extend(keybox(&[("fk relapse todo", "the work list: each failure, its proof, what to do"),
                      ("fk relapse export", "the same as tables for Excel or a database (CSV)"),
                      ("fk relapse debts", "what is owed: each failure seen twice, until a commit with a test repairs it"),
                      ("fk relapse verify", "count it all again with a second reader, for an audit"),
                      ("fk relapse open", "the whole count, as text"), ("fk relapse FILE", "read another file")]));
    let code = if has(&r, "worklist") { truthy(r.get("worklist")) } else {
        r.get("failures").arr().iter().any(|f| truthy(f.get("after_first_promise")) || truthy(f.get("after_called_fixed")))
    };
    (b.join("\n"), if code { 3 } else { 0 })
}

// ---------- the work list ----------

pub struct Known { id: String, status: String, words: HashSet<String> }

/// Python's regex `[a-z][a-z0-9_.:/-]{5,}` over the lowercased text, without the words too common to tie anything to.
fn words(text: &str) -> HashSet<String> {
    let c: Vec<char> = text.to_lowercase().chars().collect();
    let (mut out, mut i) = (HashSet::new(), 0);
    while i < c.len() {
        if c[i].is_ascii_lowercase() {
            let mut j = i;
            while j < c.len() && (c[j].is_ascii_lowercase() || c[j].is_ascii_digit() || "_.:/-".contains(c[j])) { j += 1; }
            if j - i >= 6 {
                let w: String = c[i..j].iter().collect();
                if !COMMON.contains(&w.as_str()) { out.insert(w); }
            }
            i = j.max(i + 1);
        } else { i += 1; }
    }
    out
}
/// What Python's str() of a mistake-register entry shows to the regex: its keys and its texts, with escapes.
fn flat(j: &Json, out: &mut String) {
    match j {
        Json::Str(x) => { out.push(' '); out.push_str(&x.replace('\\', "\\\\").replace('\n', "\\n").replace('\r', "\\r").replace('\t', "\\t")); }
        Json::Arr(a) => a.iter().for_each(|x| flat(x, out)),
        Json::Obj(a) => for (k, v) in a { out.push(' '); out.push_str(k); flat(v, out); },
        Json::Bool(b) => out.push_str(if *b { " True" } else { " False" }),
        Json::Null => out.push_str(" None"),
        Json::Num(_) => {}
    }
}
// ---------- the YAML of the mistake register and of the audited week: maps, lists, flow maps, quotes, comments ----------

fn uncomment(l: &str) -> String {
    let (mut q, mut prev, mut out) = (None::<char>, ' ', String::new());
    for c in l.chars() {
        match q {
            Some(x) => { if c == x && prev != '\\' { q = None; } }
            None => {
                if (c == '"' || c == '\'') && (out.is_empty() || prev == ' ' || prev == '[' || prev == '{' || prev == ',' || prev == ':') { q = Some(c); }
                else if c == '#' && (prev == ' ' || out.is_empty()) { break; }
            }
        }
        out.push(c);
        prev = c;
    }
    out.trim_end().to_string()
}
fn split_top(x: &str) -> Vec<String> {
    let (mut v, mut cur, mut q, mut depth) = (vec![], String::new(), None::<char>, 0);
    for c in x.chars() {
        match (c, q) {
            ('"' | '\'', None) => { q = Some(c); cur.push(c); }
            (c2, Some(o)) if c2 == o => { q = None; cur.push(c); }
            ('[' | '{', None) => { depth += 1; cur.push(c); }
            (']' | '}', None) => { depth -= 1; cur.push(c); }
            (',', None) if depth == 0 => v.push(std::mem::take(&mut cur)),
            _ => cur.push(c),
        }
    }
    if !cur.trim().is_empty() { v.push(cur); }
    v
}
/// `key: value` -> (key, value text); the colon is the first one outside quotes that is followed by a space or the end.
fn key_value(l: &str) -> Option<(String, String)> {
    let (mut q, cs) = (None::<char>, l.char_indices().collect::<Vec<_>>());
    for (n, (i, c)) in cs.iter().enumerate() {
        match q {
            Some(x) => if *c == x { q = None; },
            None => if (*c == '"' || *c == '\'') && n == 0 { q = Some(*c); }
                else if *c == ':' && cs.get(n + 1).map_or(true, |x| x.1 == ' ') {
                    return Some((l[..*i].trim().trim_matches(['"', '\'']).to_string(), l[i + 1..].trim().to_string()));
                }
        }
    }
    None
}
fn yscalar(v: &str) -> Json {
    let v = v.trim();
    if let Some(i) = v.strip_prefix('[').and_then(|x| x.strip_suffix(']')) { return Json::Arr(split_top(i).iter().map(|x| yscalar(x)).collect()); }
    if let Some(i) = v.strip_prefix('{').and_then(|x| x.strip_suffix('}')) {
        return Json::Obj(split_top(i).iter().filter_map(|x| key_value(x.trim())).map(|(k, x)| (k, yscalar(&x))).collect());
    }
    if v.len() >= 2 && v.starts_with('"') && v.ends_with('"') { return Json::Str(v[1..v.len() - 1].replace("\\\"", "\"").replace("\\n", "\n").replace("\\\\", "\\")); }
    if v.len() >= 2 && v.starts_with('\'') && v.ends_with('\'') { return Json::Str(v[1..v.len() - 1].replace("''", "'")); }
    match v { "" | "~" | "null" => Json::Null, "true" => Json::Bool(true), "false" => Json::Bool(false), _ => v.parse::<f64>().ok().filter(|_| v.chars().next().is_some_and(|c| c.is_ascii_digit() || c == '-' || c == '.')).map_or(Json::Str(v.to_string()), Json::Num) }
}
fn yblock(l: &mut Vec<(usize, String)>, i: &mut usize, indent: usize) -> Json {
    if l[*i].1.starts_with("- ") || l[*i].1 == "-" {
        let mut items = vec![];
        while *i < l.len() && l[*i].0 == indent && (l[*i].1.starts_with("- ") || l[*i].1 == "-") {
            let rest = l[*i].1[1..].trim_start().to_string();
            if rest.is_empty() {
                *i += 1;
                items.push(if *i < l.len() && l[*i].0 > indent { let d = l[*i].0; yblock(l, i, d) } else { Json::Null });
            } else if !rest.starts_with(['{', '[', '"', '\'']) && key_value(&rest).is_some() {
                l[*i] = (indent + 2, rest);                                  // `- key: v` starts a map whose keys sit two columns in
                items.push(yblock(l, i, indent + 2));
            } else { items.push(yscalar(&rest)); *i += 1; }
        }
        return Json::Arr(items);
    }
    let mut m: Vec<(String, Json)> = vec![];
    while *i < l.len() && l[*i].0 == indent && !l[*i].1.starts_with("- ") {
        let Some((k, v)) = key_value(&l[*i].1) else { *i += 1; continue };
        *i += 1;
        if !v.is_empty() { m.push((k, yscalar(&v))); }
        else if *i < l.len() && (l[*i].0 > indent || (l[*i].0 == indent && l[*i].1.starts_with("- "))) { let d = l[*i].0; let x = yblock(l, i, d); m.push((k, x)); }
        else { m.push((k, Json::Null)); }
    }
    Json::Obj(m)
}
fn yaml_of(text: &str) -> Json {
    let mut l: Vec<(usize, String)> = text.lines().map(uncomment).filter(|x| !x.trim().is_empty()).map(|x| (x.len() - x.trim_start().len(), x.trim().to_string())).collect();
    if l.is_empty() { return Json::Obj(vec![]); }
    let (mut i, d) = (0, l[0].0);
    yblock(&mut l, &mut i, d)
}

pub fn known_mistakes(path: Option<&Path>) -> Vec<Known> {
    let Some(t) = path.and_then(read) else { return vec![] };
    let d = yaml_of(&t);
    d.get("entries").arr().iter().filter(|e| matches!(e, Json::Obj(_)) && truthy(e.get("id"))).map(|e| {
        let mut text = String::new();
        flat(e, &mut text);
        Known { id: py(e.get("id")), status: if has(e, "status") { py(e.get("status")) } else { "open".into() }, words: words(&text) }
    }).collect()
}

fn barrier(row: &Json, known: &[Known]) -> String {
    let kinds: Vec<String> = if truthy(row.get("kinds")) { row.get("kinds").arr().iter().map(py).collect() } else { vec![if has(row, "kind") { py(row.get("kind")) } else { String::new() }] };
    if kinds.iter().any(|k| k.starts_with("router-") || k.starts_with("gate-")) {
        return "yes: a guard refused it every time (the mistake was stopped, the agent kept trying)".into();
    }
    let t = |k: &str| if has(row, k) { py(row.get(k)) } else { String::new() };
    let mine = words(&format!("{} {}", t("what"), t("last_words")));
    let mut best: Option<(&Known, usize)> = None;
    for e in known {
        let k = mine.intersection(&e.words).count();
        if best.map_or(true, |b| k > b.1) { best = Some((e, k)); }
    }
    match best { Some((e, k)) if k >= 3 => format!("maybe: the register has '{}' ({}); check that it covers this one", e.id, e.status), _ => "no".into() }
}

fn next_step(row: &Json, guard: &str) -> String {
    let said = row.get("said").arr();
    let v = |k: &str| py(row.get(k));
    if truthy(row.get("came_back_after_fixed")) {
        let when = said.iter().find(|x| x.get("kind").s() == "Done").map(|x| x.get("time").clone()).unwrap_or_else(|| row.get("first").clone());
        return format!("It was called fixed at {} and came back {} times after: the repair did not hold. Find what it missed, and add a test that fails on this exact line.", stamp_t(&when), v("came_back_after_fixed"));
    }
    if truthy(row.get("came_back_after_a_promise")) {
        return format!("A repair was promised by name and it came back {} times: do the promised repair, with a test.", v("came_back_after_a_promise"));
    }
    if guard.starts_with("yes") {
        return "The guard works; the agent kept typing the refused command. Make the right command the one it finds first (the refusal's own hint, the skill, a short name), so it stops trying.".into();
    }
    if truthy(row.get("came_back_after_a_promise_for_the_kind")) {
        return format!("Repairs of this kind were promised {} times, none named this one, and it came back {} times: repair this one by name.", v("promises_for_the_kind"), v("came_back_after_a_promise_for_the_kind"));
    }
    format!("Seen {} times on {} days and never promised: repair it, or add it to the known failures with the reason it may stay.", v("times"), v("days"))
}

/// The work list with `n`, `barrier` and `next` added; the order is the scan's (worst first).
fn rows(r: &Json, known: &[Known]) -> Vec<Json> {
    r.get("worklist").arr().iter().enumerate().map(|(i, row)| {
        let guard = barrier(row, known);
        let mut v = vec![("n".to_string(), n(i as i64 + 1))];
        if let Json::Obj(p) = row { v.extend(p.iter().cloned()); }
        v.push(("barrier".into(), s(&guard)));
        v.push(("next".into(), s(&next_step(row, &guard))));
        Json::Obj(v)
    }).collect()
}

fn file_of(r: &Json, at: &Json) -> String {
    let a = if truthy(at) { py(at) } else { String::new() };
    let (src, line) = a.split_once(':').unwrap_or((&a, ""));
    let name = r.get("sources").arr().iter().find(|x| py(x.get("n")) == src).map_or(src.to_string(), |x| py(x.get("name")));
    format!("{}, line {line}", base_name(&name))
}

pub fn markdown(r: &Json, work: &[Json]) -> String {
    let p = r.get("period");
    let back = work.iter().filter(|w| truthy(w.get("came_back_after_fixed")) || truthy(w.get("came_back_after_a_promise"))).count();
    let kind = work.iter().filter(|w| truthy(w.get("came_back_after_a_promise_for_the_kind"))).count();
    let items = if has(r, "worklist_items") { py(r.get("worklist_items")) } else { work.len().to_string() };
    let who_list = WHO.iter().map(|(k, v)| format!("{v} ({k})")).collect::<Vec<_>>().join(", ");
    let mut t: Vec<String> = vec![
        "# What kept going wrong: the work list".into(), String::new(),
        format!("Read: {} to {}. {} events in {} files. Counted by a program, with no AI model.", stamp_t(p.get("from")), stamp_t(p.get("to")), commas(int(r.get("events"))), r.get("sources").arr().len()),
        String::new(),
        format!("- **{items} failures happened more than once.** Each one below is one concrete thing (one test, one command, one error), not a group."),
        format!("- **{back} came back after someone wrote, by name, that it was fixed or would be fixed.**"),
        format!("- **{kind} came back after a promise to repair that kind of failure** (the promise did not name it)."),
        "- Every row says where in the log to look: the file and the line.".into(), String::new(),
        "## How to read a row".into(), String::new(),
        "- **Seen**: how many separate times it happened, and on how many days.".into(),
        "- **First / Last**: the words of the log the first and the last time, with file and line.".into(),
        "- **Said**: what the agent wrote about it: a promise, or \"fixed\".".into(),
        "- **Barrier**: is something already built that stops it.".into(),
        "- **Next**: what to do, in one sentence.".into(),
        format!("- **Look first at**: who most likely has to change: {who_list}."), String::new()];
    for w in work {
        let v = |k: &str| py(w.get(k));
        let name = plain(&v("kind"));
        let what = if truthy(w.get("what")) { v("what") } else { v("kind") };
        t.extend([format!("## {}. {name}", v("n")), String::new(), format!("**What:** `{what}`"), String::new(),
                  format!("- **Seen:** {} times on {} day{}.", v("times"), v("days"), if w.get("days").num() != Some(1.0) { "s" } else { "" }),
                  format!("- **First:** {}: \"{}\" ({})", stamp_t(w.get("first")), w.get("first_words").s(), file_of(r, w.get("first_at"))),
                  format!("- **Last:** {}: \"{}\" ({})", stamp_t(w.get("last")), w.get("last_words").s(), file_of(r, w.get("last_at")))]);
        for x in w.get("said").arr() {
            let verb = if x.get("kind").s() == "Done" { "said it was fixed" } else { "promised" };
            t.push(format!("- **Said:** at {} the agent {verb}: \"{}\" ({})", stamp_t(x.get("time")), x.get("words").s(), file_of(r, x.get("at"))));
        }
        if truthy(w.get("came_back_after_fixed")) { t.push(format!("- **Came back after \"fixed\":** {} times.", v("came_back_after_fixed"))); }
        if truthy(w.get("came_back_after_a_promise")) { t.push(format!("- **Came back after the promise:** {} times.", v("came_back_after_a_promise"))); }
        if truthy(w.get("came_back_after_a_promise_for_the_kind")) {
            t.push(format!("- **Promises for this kind of failure:** {}; it came back {} times after the first one.", v("promises_for_the_kind"), v("came_back_after_a_promise_for_the_kind")));
        }
        let look = w.get("look_first_at");
        t.extend([format!("- **Barrier:** {}", v("barrier")), format!("- **Look first at:** {}", if truthy(look) { who(&py(look)) } else { py(look) }),
                  format!("- **Next:** {}", v("next")), String::new()]);
    }
    t.extend(["## What this cannot show".into(), String::new(),
              "- Why something happened: it counts what the log shows.".into(),
              "- A promise is tied to a failure only when its words name it, or name its kind; a vague promise is counted for the kind only.".into(),
              "- Files, not sessions: one session can be in an export and in its own log; it is counted once.".into(), String::new()]);
    t.join("\n")
}

// ---------- relapse export: the same facts as CSV tables ----------

/// One CSV cell: a text that starts like a formula gets a leading ' so a spreadsheet shows it and runs nothing.
fn cell(j: &Json) -> String {
    let t = match j { Json::Arr(a) => a.iter().map(py).collect::<Vec<_>>().join(" "), Json::Null => String::new(), x => py(x) };
    let t = t.replace(['\r', '\n', '\t'], " ");
    let number = { let b = t.strip_prefix('-').unwrap_or(&t); let (i, f) = b.split_once('.').map_or((b, Some("0")), |(i, f)| (i, Some(f))); !i.is_empty() && i.chars().all(|c| c.is_ascii_digit()) && f.map_or(true, |f| !f.is_empty() && f.chars().all(|c| c.is_ascii_digit())) };
    if t.starts_with(['=', '+', '-', '@']) && !number { format!("'{t}") } else { t }
}
/// Python's csv "excel" dialect: quote what holds , " or a line break; lines end in CRLF.
fn csv_line(cells: &[String]) -> String {
    let one = cells.len() == 1;
    cells.iter().map(|c| if c.contains([',', '"', '\r', '\n']) || (one && c.is_empty()) { format!("\"{}\"", c.replace('"', "\"\"")) } else { c.clone() })
        .collect::<Vec<_>>().join(",") + "\r\n"
}
struct Csv { f: std::io::BufWriter<File>, cols: &'static [&'static str], rows: usize }
impl Csv {
    fn new(p: &Path, cols: &'static [&'static str]) -> Result<Csv, Fail> {
        let mut f = std::io::BufWriter::new(File::create(p).map_err(|e| (1, format!("{}: {e}", p.display())))?);
        f.write_all(b"\xef\xbb\xbf").and_then(|_| f.write_all(csv_line(&cols.iter().map(|c| c.to_string()).collect::<Vec<_>>()).as_bytes())).map_err(|e| (1, e.to_string()))?;   // the BOM tells Excel it is UTF-8
        Ok(Csv { f, cols, rows: 0 })
    }
    fn put(&mut self, get: &dyn Fn(&str) -> Json) -> Result<(), Fail> {
        self.rows += 1;
        self.f.write_all(csv_line(&self.cols.iter().map(|c| cell(&get(c))).collect::<Vec<_>>()).as_bytes()).map_err(|e| (1, e.to_string()))
    }
    fn done(mut self) -> Result<usize, Fail> { self.f.flush().map_err(|e| (1, e.to_string()))?; Ok(self.rows) }
}

/// `2026-12-10T00:50Z` -> (date, hour:minute, weekday, hour)
fn when(j: &Json) -> (String, String, String, String) {
    let t = if truthy(j) { py(j) } else { String::new() };
    let b = t.as_bytes();
    let d = |i: usize| b.get(i).is_some_and(u8::is_ascii_digit);
    if b.len() < 16 || !(0..4).all(d) || b[4] != b'-' || !d(5) || !d(6) || b[7] != b'-' || !d(8) || !d(9) || !(b[10] == b'T' || b[10] == b' ') || !d(11) || !d(12) || b[13] != b':' || !d(14) || !d(15) {
        return Default::default();
    }
    let num = |a: usize, z: usize| t[a..z].parse::<i64>().unwrap_or(0);
    let (y, m, dd) = (num(0, 4), num(5, 7), num(8, 10));
    let (yy, mm) = if m <= 2 { (y - 1, m + 9) } else { (y, m - 3) };
    let days = yy.div_euclid(400) * 146097 + (yy.rem_euclid(400)) * 365 + yy.rem_euclid(400) / 4 - yy.rem_euclid(400) / 100 + (153 * mm + 2) / 5 + dd - 1 - 719468;
    let wd = ["Thu", "Fri", "Sat", "Sun", "Mon", "Tue", "Wed"][days.rem_euclid(7) as usize];
    (t[0..10].to_string(), t[11..16].to_string(), wd.into(), num(11, 13).to_string())
}
fn where_of(r: &Json, at: &str) -> (String, String) {
    let (src, line) = at.split_once(':').unwrap_or((at, ""));
    if src.is_empty() { return (String::new(), line.to_string()); }
    let name = r.get("sources").arr().iter().find(|x| py(x.get("n")) == src).map_or(src.to_string(), |x| py(x.get("name")));
    (base_name(&name), line.to_string())
}
fn set(v: &mut Vec<(String, Json)>, k: &str, x: Json) {
    match v.iter_mut().find(|p| p.0 == k) { Some(p) => p.1 = x, None => v.push((k.to_string(), x)) }
}
fn tsv_row(r: &HashMap<String, String>, cols: &[&str]) -> Json { Json::Obj(cols.iter().map(|c| (c.to_string(), s(g(r, c)))).collect()) }

pub fn export(r: &Json, dir: &Path, dest: &Path, known: &[Known]) -> Result<Vec<(String, usize)>, Fail> {
    fs::create_dir_all(dest).map_err(|e| (1, format!("{}: {e}", dest.display())))?;
    let work = rows(r, known);
    let area: HashMap<String, String> = r.get("failures").arr().iter().map(|f| (py(f.get("rule")), if has(f, "area") { py(f.get("area")) } else { String::new() })).collect();
    let (mut failures, mut seen): (Vec<Json>, HashSet<String>) = (vec![], HashSet::new());
    let mut full: Vec<Json> = Vec::new();
    for x in tsv(&dir.join("worklist.tsv")) {
        let mut row: Vec<(String, Json)> = COLS_W.iter().map(|c| (c.to_string(), s(g(&x, c)))).collect();
        set(&mut row, "kinds", Json::Arr(g(&x, "kinds").split_whitespace().map(s).collect()));
        full.push(Json::Obj(row));
    }
    for row in work.iter().chain(full.iter()) {
        if !seen.insert(py(row.get("what"))) { continue; }
        let mut v = match row.clone() { Json::Obj(v) => v, _ => vec![] };
        if !has(row, "barrier") {
            let b = barrier(row, known);
            let nx = next_step(row, &b);
            v.push(("barrier".into(), s(&b)));
            v.push(("next".into(), s(&nx)));
        }
        set(&mut v, "n", n(failures.len() as i64 + 1));
        set(&mut v, "kind_plain", s(&plain(&py(row.get("kind")))));
        for end in ["first", "last"] {
            set(&mut v, &format!("{end}_date"), s(&when(row.get(end)).0));
            set(&mut v, &format!("{end}_time"), s(&when(row.get(end)).1));
            let (f, l) = where_of(r, &(if truthy(row.get(&format!("{end}_at"))) { py(row.get(&format!("{end}_at"))) } else { String::new() }));
            set(&mut v, &format!("{end}_file"), s(&f));
            set(&mut v, &format!("{end}_line"), s(&l));
        }
        failures.push(Json::Obj(v));
    }
    let mut counts = Vec::<(String, usize)>::new();
    let put = |counts: &mut Vec<(String, usize)>, name: &'static str, cols: &'static [&'static str], rows: &[Json]| -> Result<(), Fail> {
        let mut c = Csv::new(&dest.join(name), cols)?;
        for x in rows { c.put(&|k| x.get(k).clone())?; }
        counts.push((name.to_string(), c.done()?));
        Ok(())
    };
    put(&mut counts, "failures.csv", FAILURE_COLS, &failures)?;
    let (mut occ, mut days): (Vec<Json>, std::collections::BTreeMap<(String, String), i64>) = (vec![], Default::default());
    tsv_each(&dir.join("failures.tsv"), &mut |x| {
        let (date, time, wd, hour) = when(&s(g(x, "time")));
        let (file, line) = where_of(r, g(x, "source:line"));
        let k = g(x, "rule");
        occ.push(o(vec![("date", s(&date)), ("time", s(&time)), ("weekday", s(&wd)), ("hour", s(&hour)), ("file", s(&file)), ("line", s(&line)), ("kind", s(k)),
                        ("kind_plain", s(&plain(k))), ("area", s(area.get(k).map_or("", |x| x.as_str()))), ("what", s(g(x, "what"))),
                        ("first_time_seen", s(if g(x, "new") == "new" { "yes" } else { "no" })), ("text", s(g(x, "text")))]));
        *days.entry((date, k.to_string())).or_default() += 1;
    });
    put(&mut counts, "occurrences.csv", OCCURRENCE_COLS, &occ)?;
    let mut prom = Vec::new();
    for x in tsv(&dir.join("promises.tsv")) {
        let (date, time, wd, _) = when(&s(g(&x, "time")));
        let (file, line) = where_of(r, g(&x, "source:line"));
        let (k, a) = (g(&x, "kind"), g(&x, "about"));
        prom.push(o(vec![("date", s(&date)), ("time", s(&time)), ("weekday", s(&wd)), ("file", s(&file)), ("line", s(&line)), ("said", s(k)),
                         ("said_plain", s(SAID.iter().find(|p| p.0 == k).map_or(k, |p| p.1))), ("about", s(a)), ("about_plain", s(&plain(a))),
                         ("how_linked", s(g(&x, "how_linked"))), ("failures_of_that_kind_after_it", s(g(&x, "failures_of_that_rule_after_it"))), ("words", s(g(&x, "text")))]));
    }
    put(&mut counts, "promises.csv", PROMISE_COLS, &prom)?;
    let by_day: Vec<Json> = days.iter().map(|((d, k), t)| o(vec![("date", s(d)), ("kind", s(k)), ("kind_plain", s(&plain(k))), ("times", n(*t))])).collect();
    put(&mut counts, "by_day.csv", DAY_COLS, &by_day)?;
    if dir.join("calls.tsv").is_file() {
        let usd: HashMap<String, String> = tsv(&dir.join("messages.tsv")).iter().map(|m| (g(m, "message_id").to_string(), g(m, "usd").to_string())).collect();
        let made: HashMap<String, String> = tsv(&dir.join("call_messages.tsv")).iter().map(|m| (g(m, "call_id").to_string(), g(m, "message_id").to_string())).collect();
        let mut res: HashMap<String, HashMap<String, String>> = HashMap::new();
        tsv_each(&dir.join("results.tsv"), &mut |x| { res.insert(g(x, "call_id").to_string(), x.clone()); });
        let mut c = Csv::new(&dest.join("calls.csv"), CALL_COLS)?;
        let mut bad = None;
        tsv_each(&dir.join("calls.tsv"), &mut |x| {
            let (date, time, wd, hour) = when(&s(g(x, "time")));
            let (file, line) = where_of(r, g(x, "source:line"));
            let none = HashMap::new();
            let z = res.get(g(x, "call_id")).unwrap_or(&none);
            let mid = made.get(g(x, "call_id")).map_or("", |m| m.as_str());
            let get = |k: &str| -> Json { s(match k {
                "date" => &date, "time" => &time, "weekday" => &wd, "hour" => &hour, "file" => &file, "line" => &line,
                "outcome" => if z.contains_key("outcome") { g(z, "outcome") } else { "no result in the log" },
                "exit_code" => g(z, "exit_code"), "failures_named" => g(z, "failures_named"), "result_text" => g(z, "text"),
                "message_id" => mid, "message_usd" => usd.get(mid).map_or("", |m| m.as_str()), k => g(x, k) }) };
            if let Err(e) = c.put(&get) { bad = Some(e); }
        });
        if let Some(e) = bad { return Err(e); }
        counts.push(("calls.csv".into(), c.done()?));
        let msgs: Vec<Json> = tsv(&dir.join("messages.tsv")).iter().map(|m| tsv_row(m, MESSAGE_COLS)).collect();
        put(&mut counts, "messages.csv", MESSAGE_COLS, &msgs)?;
    }
    for name in ["VERIFY.md", "MANIFEST.json"] {      // the proof travels with the tables
        if dir.join(name).is_file() { fs::copy(dir.join(name), dest.join(name)).map_err(|e| (1, e.to_string()))?; }
    }
    let list = Json::Obj(vec![("period".into(), r.get("period").clone()), ("items".into(), n(failures.len() as i64)), ("rows".into(), Json::Arr(failures))]);
    let w = |name: &str, text: String| fs::write(dest.join(name), text).map_err(|e| (1, format!("{name}: {e}")));
    w("worklist.json", list.pretty())?;
    w("WORKLIST.md", markdown(r, &work))?;
    w("README.md", guide(r, &counts))?;
    Ok(counts)
}
const COLS_W: [&str; 20] = ["kind", "area", "look_first_at", "what", "times", "days", "files_count", "first", "first_at", "last", "last_at", "promises",
    "came_back_after_a_promise", "called_fixed", "came_back_after_fixed", "promises_for_the_kind", "came_back_after_a_promise_for_the_kind",
    "first_words", "last_words", "kinds"];

fn guide(r: &Json, counts: &[(String, usize)]) -> String {
    let p = r.get("period");
    let mut t: Vec<String> = vec!["# What kept going wrong: the tables".into(), String::new(),
        format!("Read: {} to {}, {} events in {} files. Counted by a program (gorilla-audit), with no AI model.", stamp_t(p.get("from")), stamp_t(p.get("to")), commas(int(r.get("events"))), r.get("sources").arr().len()),
        String::new(),
        "- Open a .csv file in Excel or LibreOffice Calc, or load it into a database: comma separated, UTF-8, one header row. Times are UTC.".into(),
        "- A model reads `worklist.json` (the same rows as failures.csv) or the CSV files.".into(),
        "- `WORKLIST.md` is the same work list as a document, with the agent's own sentences.".into(),
        "- A cell that starts with = + - or @ gets a leading ' so a spreadsheet does not run it as a formula.".into(),
        "- Every row names its log file and line, so each count can be checked by hand.".into(),
        "- VERIFY.md and MANIFEST.json (when `fk relapse verify` ran): every count made twice by two separate readers, and the SHA-256 of every file read and written.".into(),
        String::new()];
    for (name, what, cols) in GUIDE {
        let c = counts.iter().find(|x| x.0 == *name).map_or(0, |x| x.1);
        t.extend([format!("## {name} ({} rows)", commas(c as i64)), String::new(), what.to_string(), String::new(), "| Column | Meaning |".into(), "|---|---|".into()]);
        t.extend(cols.iter().map(|(c, m)| format!("| `{c}` | {m} |")));
        t.push(String::new());
    }
    t.extend(["## Ideas for a pivot table".into(), String::new(),
        "- calls.csv: rows `command`, filter `failed_before` > 0: every retry after a failure, and how often.".into(),
        "- calls.csv: rows `date`, columns `outcome`, values count: what the agent did each day.".into(),
        "- messages.csv: sum of `usd` by `model`: the money; calls.csv `message_usd` ties it to the calls.".into(),
        "- occurrences.csv: rows `date`, columns `kind_plain`, values count of `text`: which failures grow.".into(),
        "- occurrences.csv: rows `what`, values count: the same as failures.csv, but with the failures seen once.".into(),
        "- failures.csv: filter `came_back_after_fixed` > 0: what was called fixed and was not.".into(),
        "- promises.csv: rows `about_plain`, columns `said_plain`: promises against what happened.".into(), String::new()]);
    t.join("\n")
}

// ---------- relapse week: this week against the audited week ----------

pub fn week_table(r: &Json, base: &Json) -> Json {
    let calls = int(r.get("calls")).max(1) as f64;
    let out = r.at("ledger.outcomes");
    let retries: i64 = r.get("same_command_again_after_it_failed").arr().iter().map(|x| int(x.get("times"))).sum();
    let dollars = r.at("usage.usd_at_list_price").num().unwrap_or(0.0);
    let b_calls = base.get("calls").num().unwrap_or(1.0);
    let mut items: Vec<(String, f64, f64)> = base.get("rows").arr().iter().map(|row| (row.get("words").s().to_string(), out.get(row.get("ledger").s()).num().unwrap_or(0.0), base.get(row.get("key").s()).num().unwrap_or(0.0))).collect();
    items.push(("retried unchanged".into(), retries as f64, base.get("retries").num().unwrap_or(0.0)));
    items.push(("dollars (list price)".into(), dollars, base.get("dollars").num().unwrap_or(0.0)));
    let mut rows = vec![];
    let mut grew = vec![];
    for (words, now, was) in items {
        let (rate, was_rate) = (now * 1000.0 / calls, was * 1000.0 / b_calls);
        let g = words != "worked" && rate > was_rate;
        if g { grew.push(s(&words)); }
        let is_money = words.starts_with("dollars");
        rows.push(o(vec![("what", s(&words)), ("now", if is_money { Json::Num(now) } else { n(now as i64) }), ("per_1000", Json::Num(round_even(rate * 10.0) / 10.0)), ("audited", Json::Num(was)),
                         ("audited_per_1000", Json::Num(round_even(was_rate * 10.0) / 10.0)), ("grew", Json::Bool(g))]));
    }
    o(vec![("calls", Json::Num(calls)), ("audited_calls", Json::Num(b_calls)), ("rows", Json::Arr(rows)), ("grew", Json::Arr(grew))])
}
fn per(x: &Json) -> String { let v = x.num().unwrap_or(0.0); if v.fract() == 0.0 { format!("{v:.1}") } else { format!("{v}") } }
fn week_text(t: &Json) -> (String, u8) {
    let mut v = vec![format!("{} calls this week, {} in the audited week. Per 1,000 calls:", commas(int(t.get("calls"))), commas(int(t.get("audited_calls"))))];
    for x in t.get("rows").arr() {
        let now = if x.get("what").s().starts_with("dollars") { pyfloat(x.get("now").num().unwrap_or(0.0)) } else { commas(int(x.get("now"))) };
        v.push(format!("  {:<22} {:>9}  {:>7}/1000   audited {:>7}/1000{}", x.get("what").s(), now, per(x.get("per_1000")), per(x.get("audited_per_1000")),
                       if x.get("grew") == &Json::Bool(true) { "   GREW" } else { "" }));
    }
    // G17.23: the audited week compared with itself proves nothing (the Python reader says the same)
    if int(t.get("calls")) == int(t.get("audited_calls")) && t.get("rows").arr().iter().all(|x| x.get("now").num() == x.get("audited").num()) {
        v.push("This is the audited week itself: no newer week has been read, so nothing is compared.\nNEXT: fk relapse FULL-PATH-OF-THE-WEEK'S-SESSION-LOG".into());
        return (v.join("\n"), 1);
    }
    let grew: Vec<&str> = t.get("grew").arr().iter().map(|x| x.s()).collect();
    if grew.is_empty() { v.push("No class grew.".into()); } else { v.push(format!("Grew: {}.\nNEXT: each class that grew becomes a row of the plan (fk master)", grew.join(", "))); }
    (v.join("\n"), if grew.is_empty() { 0 } else { 3 })
}

// ---------- relapse verify: count it all again with a second reader ----------

/// SHA-256 by blocks: a 1 GB log is hashed in 1 MB pieces, never held whole.
struct Sha { h: [u32; 8], buf: Vec<u8>, len: u64 }
const K: [u32; 64] = [
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2];
impl Sha {
    fn new() -> Sha { Sha { h: [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19], buf: Vec::new(), len: 0 } }
    fn block(h: &mut [u32; 8], b: &[u8]) {
        let mut w = [0u32; 64];
        for (i, x) in b.chunks(4).enumerate() { w[i] = u32::from_be_bytes([x[0], x[1], x[2], x[3]]); }
        for i in 16..64 {
            let a = w[i - 15].rotate_right(7) ^ w[i - 15].rotate_right(18) ^ (w[i - 15] >> 3);
            let c = w[i - 2].rotate_right(17) ^ w[i - 2].rotate_right(19) ^ (w[i - 2] >> 10);
            w[i] = w[i - 16].wrapping_add(a).wrapping_add(w[i - 7]).wrapping_add(c);
        }
        let mut v = *h;
        for i in 0..64 {
            let s1 = v[4].rotate_right(6) ^ v[4].rotate_right(11) ^ v[4].rotate_right(25);
            let t1 = v[7].wrapping_add(s1).wrapping_add((v[4] & v[5]) ^ (!v[4] & v[6])).wrapping_add(K[i]).wrapping_add(w[i]);
            let s0 = v[0].rotate_right(2) ^ v[0].rotate_right(13) ^ v[0].rotate_right(22);
            let t2 = s0.wrapping_add((v[0] & v[1]) ^ (v[0] & v[2]) ^ (v[1] & v[2]));
            v = [t1.wrapping_add(t2), v[0], v[1], v[2], v[3].wrapping_add(t1), v[4], v[5], v[6]];
        }
        for (a, b) in h.iter_mut().zip(v) { *a = a.wrapping_add(b); }
    }
    fn put(&mut self, d: &[u8]) {
        self.len += d.len() as u64;
        self.buf.extend_from_slice(d);
        let whole = self.buf.len() / 64 * 64;
        for b in self.buf[..whole].chunks(64) { Sha::block(&mut self.h, b); }
        self.buf.drain(..whole);
    }
    fn hex(mut self) -> String {
        let bits = self.len * 8;
        let mut tail = vec![0x80u8];
        while (self.buf.len() + tail.len()) % 64 != 56 { tail.push(0); }
        tail.extend(bits.to_be_bytes());
        self.put(&tail);
        self.h.iter().map(|x| format!("{x:08x}")).collect()
    }
}
fn sha_file(p: &Path) -> Result<String, String> {
    let mut f = File::open(p).map_err(|e| format!("{}: {e}", p.display()))?;
    let (mut h, mut b) = (Sha::new(), vec![0u8; 1 << 20]);
    loop {
        let k = f.read(&mut b).map_err(|e| e.to_string())?;
        if k == 0 { return Ok(h.hex()); }
        h.put(&b[..k]);
    }
}

const FAILED: [&str; 3] = ["failed", "refused by a guard", "declined"];
const NOT_A_LOG: [&str; 6] = [".png", ".jpg", ".jpeg", ".webp", ".gif", ".json"];
const TOKENS: [&str; 5] = ["input", "output", "cache_read", "cache_write_5m", "cache_write_1h"];

#[derive(Default)]
struct Seen { calls: HashSet<String>, results: HashSet<String>, errors: HashSet<String>, order: Vec<String>, msgs: HashMap<String, (String, [i64; 5])>, unreadable: i64 }

fn usage(u: &Json) -> [i64; 5] {
    let cw = u.get("cache_creation");
    let (mut w5, mut w1) = (cw.get("ephemeral_5m_input_tokens"), cw.get("ephemeral_1h_input_tokens"));
    let zero = n(0);
    let both_none = w5.is_null() && w1.is_null();
    if both_none { w5 = u.get("cache_creation_input_tokens"); w1 = &zero; }
    [int(u.get("input_tokens")), int(u.get("output_tokens")), int(u.get("cache_read_input_tokens")), int(w5), int(w1)]
}
/// One JSONL line: tool calls, results marked as errors, and the tokens of each message.
fn read_line(raw: &[u8], seen: &mut Seen) {
    let j = match json::parse(&String::from_utf8_lossy(raw)) { Ok(j) => j, Err(_) => { seen.unreadable += 1; return; } };
    let m = j.get("message");
    if !matches!(m, Json::Obj(_)) { return; }
    if j.get("type").s() == "assistant" && truthy(m.get("id")) && matches!(m.get("usage"), Json::Obj(_)) {
        let id = py(m.get("id"));
        let u = usage(m.get("usage"));
        if !seen.msgs.contains_key(&id) { seen.order.push(id.clone()); seen.msgs.insert(id.clone(), (m.get("model").s().to_string(), [0; 5])); }
        let old = &mut seen.msgs.get_mut(&id).unwrap().1;       // one message, written once per block
        for i in 0..5 { old[i] = old[i].max(u[i]); }
    }
    for c in m.get("content").arr() {
        let t = c.get("type").s();
        if t == "tool_use" && truthy(c.get("id")) { seen.calls.insert(py(c.get("id"))); }
        else if t == "tool_result" && truthy(c.get("tool_use_id")) {
            let id = py(c.get("tool_use_id"));
            if truthy(c.get("is_error")) { seen.errors.insert(id.clone()); }
            seen.results.insert(id);
        }
    }
}
/// Cuts a stream into lines without holding it whole.
struct Lines<'a> { part: Vec<u8>, n: i64, seen: &'a mut Seen }
impl Lines<'_> {
    fn feed(&mut self, d: &[u8]) {
        for piece in d.split_inclusive(|b| *b == b'\n') {
            self.part.extend_from_slice(piece);
            if piece.last() == Some(&b'\n') { self.line(); }
        }
    }
    fn line(&mut self) {
        let mut l = std::mem::take(&mut self.part);
        self.n += 1;
        while matches!(l.last(), Some(b'\n' | b'\r')) { l.pop(); }
        read_line(&l, self.seen);
    }
    fn end(mut self) -> i64 { if !self.part.is_empty() { self.line(); } self.n }
}

/// Dollars of one message at list price; None when the table has no price for the model.
fn price(prices: &Json, model: &str, u: &[i64; 5]) -> Option<f64> {
    let table = prices.at("providers.anthropic.models");
    let key = table.keys().into_iter().find(|k| model == *k || (model.starts_with(k) && model[k.len()..].starts_with("-20")))?;
    let mut p = table.get(key).arr().last()?;
    let over = p.get("over");
    if truthy(over) && ((u[0] + u[2] + u[3] + u[4]) as f64) > over.get("prompt_tokens").num().unwrap_or(f64::INFINITY) { p = over; }
    let mut sum = 0.0;
    for (k, c) in TOKENS.iter().zip(u) { sum += p.get(k).num()? * *c as f64 / 1e6; }
    Some(sum)
}

pub struct Verify { files: Vec<(String, u64, String, Option<i64>)>, not_twice: Vec<String>, no_log: i64, unreadable: i64, second: [i64; 4], tokens: [i64; 5], usd_a: f64,
    ledger: [i64; 3], usd_b: f64, once: i64, checks: Vec<(&'static str, i64)>, verdict: &'static str }

fn check(dir: &Path, inputs: &[PathBuf], prices: &Json) -> Result<Verify, Fail> {
    let mut seen = Seen::default();
    let (mut files, mut not_twice, mut no_log) = (vec![], vec![], 0);
    for p in inputs {
        let ext = p.extension().map_or(String::new(), |e| format!(".{}", e.to_string_lossy().to_lowercase()));
        let size = fs::metadata(p).map_err(|e| (1, format!("{}: {e}", p.display())))?.len();
        let mut row = (p.display().to_string(), size, sha_file(p).map_err(|e| (1, e))?, None);
        if ext == ".jsonl" {
            let mut f = File::open(p).map_err(|e| (1, e.to_string()))?;
            let (mut ls, mut b) = (Lines { part: vec![], n: 0, seen: &mut seen }, vec![0u8; 1 << 20]);
            loop { let k = f.read(&mut b).map_err(|e| (1, e.to_string()))?; if k == 0 { break; } ls.feed(&b[..k]); }
            row.3 = Some(ls.end());
        } else if ext == ".zip" {
            let mut f = File::open(p).map_err(|e| (1, e.to_string()))?;
            for e in inflate::zip_list_file(&mut f).map_err(|e| (1, format!("{}: {e}", p.display())))? {
                let low = e.name.to_lowercase();
                if low.ends_with(".jsonl") {
                    let mut ls = Lines { part: vec![], n: 0, seen: &mut seen };
                    inflate::zip_stream(&mut f, &e, &mut |d| ls.feed(d)).map_err(|x| (1, format!("{}: {x}", p.display())))?;
                    ls.end();
                } else if NOT_A_LOG.iter().any(|x| low.ends_with(x)) { no_log += 1; }
                else { not_twice.push(format!("{}!{}", base_name(&p.display().to_string()), e.name)); }
            }
        } else { not_twice.push(base_name(&p.display().to_string())); }
        files.push(row);
    }
    let mut calls = HashSet::new();
    tsv_each(&dir.join("calls.tsv"), &mut |r| { calls.insert(g(r, "call_id").to_string()); });
    let (mut failed, mut answered) = (HashSet::new(), HashSet::new());
    tsv_each(&dir.join("results.tsv"), &mut |r| {
        let (id, out) = (g(r, "call_id").to_string(), g(r, "outcome"));
        if out != "no result in the log" { answered.insert(id.clone()); }
        if FAILED.contains(&out) || (out == "timed out" && seen.errors.contains(&id)) { failed.insert(id); }
    });
    let msgs: HashMap<String, HashMap<String, String>> = tsv(&dir.join("messages.tsv")).into_iter().map(|r| (g(&r, "message_id").to_string(), r)).collect();
    let (mut tok, mut usd_a, mut usd_b, mut differ) = ([0i64; 5], 0.0, 0.0, 0i64);
    let mut ids = seen.order.clone();
    ids.dedup();
    for id in &ids {
        let (model, u) = &seen.msgs[id];
        for i in 0..5 { tok[i] += u[i]; }
        usd_a += price(prices, model, u).unwrap_or(0.0);
        let Some(r) = msgs.get(id) else { differ += 1; continue };
        let v: Vec<i64> = TOKENS.iter().map(|k| g(r, k).parse::<f64>().map_or(0, |x| x as i64)).collect();
        usd_b += g(r, "usd").parse::<f64>().unwrap_or(0.0);
        if v != u { differ += 1; }
    }
    let minus = |a: &HashSet<String>, b: &HashSet<String>| a.iter().filter(|x| !b.contains(*x)).count() as i64;
    let both = failed.iter().filter(|x| seen.calls.contains(*x) && !seen.errors.contains(*x)).count() as i64;
    let checks = vec![
        ("tool calls in the logs that the ledger left out", minus(&seen.calls, &calls)),
        ("results in the logs with no result row in the ledger", minus(&seen.results, &answered)),
        ("results the app marked as an error that the ledger does not count as one", minus(&seen.errors, &failed)),
        ("failures in the ledger that the app did not mark (for calls in these logs)", both),
        ("messages whose tokens differ, or that the ledger left out", differ),
        ("dollars at list price: second reader / ledger, cents apart", round_even((usd_a - usd_b).abs() * 100.0) as i64)];
    let once = minus(&calls, &seen.calls);
    let verdict = if checks.iter().any(|c| c.1 != 0) { "FAIL" } else if seen.calls.is_empty() && seen.msgs.is_empty() { "NOT VERIFIED" } else if once > 0 { "PARTLY" } else { "PASS" };
    Ok(Verify { files, not_twice, no_log, unreadable: seen.unreadable, second: [seen.calls.len() as i64, seen.results.len() as i64, seen.errors.len() as i64, seen.msgs.len() as i64], tokens: tok,
        usd_a, ledger: [calls.len() as i64, failed.len() as i64, msgs.len() as i64], usd_b, once, checks, verdict })
}

fn r2(x: f64) -> f64 { round_even(x * 100.0) / 100.0 }
impl Verify {
    fn files_json(&self) -> Json {
        Json::Arr(self.files.iter().map(|f| { let mut v = vec![("file", s(&f.0)), ("bytes", n(f.1 as i64)), ("sha256", s(&f.2))]; if let Some(l) = f.3 { v.push(("lines", n(l))); } o(v) }).collect())
    }
    pub fn to_json(&self, with_files: bool) -> Json {
        let mut v = vec![];
        if with_files { v.push(("files_read", self.files_json())); }
        v.extend([("not_checked_twice", Json::Arr(self.not_twice.iter().map(|x| s(x)).collect())), ("pictures_and_settings_in_zips", n(self.no_log)), ("unreadable_lines", n(self.unreadable)),
            ("second_reader", o(vec![("calls", n(self.second[0])), ("results", n(self.second[1])), ("errors_marked_by_the_app", n(self.second[2])), ("messages", n(self.second[3])),
                ("tokens", o(TOKENS.iter().zip(self.tokens).map(|(k, x)| (*k, n(x))).collect())), ("usd_at_list_price", Json::Num(r2(self.usd_a)))])),
            ("ledger", o(vec![("calls", n(self.ledger[0])), ("failures", n(self.ledger[1])), ("messages", n(self.ledger[2])), ("usd_at_list_price", Json::Num(r2(self.usd_b)))])),
            ("ledger_calls_from_files_not_checked_twice", n(self.once)),
            ("checks", Json::Arr(self.checks.iter().map(|c| o(vec![("check", s(c.0)), ("found", n(c.1)), ("expected", n(0)), ("ok", Json::Bool(c.1 == 0))])).collect())),
            ("verdict", s(self.verdict)), ("ok", Json::Bool(self.verdict == "PASS"))]);
        o(v)
    }
    pub fn markdown(&self) -> String {
        let (total, once) = (self.ledger[0], self.once);
        let head = match self.verdict {
            "PASS" => "every count of the ledger matches a second, separate reader.".to_string(),
            "FAIL" => "the two counts differ; the rows below say where.".into(),
            "NOT VERIFIED" => format!("the second reader could read none of these files, so none of the {} calls was counted twice. Give it the session logs (.jsonl or the app's .zip) as well.", commas(total)),
            _ => format!("{} of the {} calls were counted twice and agree; {} come only from files the second reader cannot read (listed below).", commas(total - once), commas(total), commas(once)),
        };
        let usd = |x: f64| { let c = round_even(x * 100.0) as i64; format!("{}.{:02}", commas(c / 100), c % 100) };
        let mut t = vec!["# Counted twice: the audit check".to_string(), String::new(), format!("**{}: {head}**", self.verdict), String::new(),
            "The ledger (calls.tsv, results.tsv, messages.tsv) was written by gorilla-audit. A second reader (gorilla-audit relapse verify), counting by itself and with its own price arithmetic, read the same logs and compared every entry. Nothing was sampled.".into(), String::new(),
            format!("- Tool calls: {}. Results: {}. Marked as an error by the app: {}.", commas(self.second[0]), commas(self.second[1]), commas(self.second[2])),
            format!("- Model messages: {}. List price: ${} (the ledger: ${}).", commas(self.second[3]), usd(self.usd_a), usd(self.usd_b)), String::new(),
            "| Check | Found | Must be | |".into(), "|---|--:|--:|---|".into()];
        t.extend(self.checks.iter().map(|c| format!("| {} | {} | 0 | {} |", c.0, commas(c.1), if c.1 == 0 { "ok" } else { "DIFFERS" })));
        t.extend([String::new(), "## Files read".into(), String::new(), "| File | Bytes | SHA-256 |".into(), "|---|--:|---|".into()]);
        t.extend(self.files.iter().map(|f| format!("| {} | {} | `{}` |", base_name(&f.0), commas(f.1 as i64), f.2)));
        if !self.not_twice.is_empty() {
            t.extend([String::new(), "## Not checked twice".into(), String::new(), "The second reader knows the JSONL logs of Claude Code. These were counted by the scan only:".into(), String::new()]);
            t.extend(self.not_twice.iter().map(|x| format!("- {x}")));
            t.push(format!("- Calls in the ledger found only in those files: {}", commas(once)));
        }
        if self.no_log > 0 { t.push(format!("- {} pictures and settings files inside the zip files hold no log entries.", commas(self.no_log))); }
        t.extend([String::new(), "MANIFEST.json holds the SHA-256 of every file read and written. Run `fk relapse verify` again: the same files give the same numbers.".into(), String::new()]);
        t.join("\n")
    }
}

fn manifest(dir: &Path, v: &Verify) -> Result<Json, Fail> {
    let mut names: Vec<String> = fs::read_dir(dir).map_err(|e| (1, e.to_string()))?.flatten().filter(|e| e.path().is_file()).map(|e| e.file_name().to_string_lossy().to_string())
        .filter(|x| x != "MANIFEST.json" && x != "VERIFY.md").collect();
    names.sort();
    let mut made = vec![];
    for x in names { let p = dir.join(&x); made.push(o(vec![("file", s(&x)), ("bytes", n(fs::metadata(&p).map_or(0, |m| m.len()) as i64)), ("sha256", s(&sha_file(&p).map_err(|e| (1, e))?))])); }
    Ok(o(vec![("verify", v.to_json(false)), ("read", v.files_json()), ("written", Json::Arr(made))]))
}

// ---------- the verbs ----------

fn say(text: &str) { println!("{text}"); }

pub fn run(verb: &str, rest: &[String], a: &Args) -> Result<u8, Fail> {
    let dir = dir_of(rest)?;
    let known = || known_mistakes(a.mistakes.as_deref());
    match verb {
        "show" => { let (t, c) = screen(&dir); say(&t); Ok(c) }
        "json" => { say(&result(&dir).unwrap_or_else(|| o(vec![("read", Json::Bool(false))])).dump()); Ok(0) }
        "open" => match read(&dir.join("relapse.md")) {
            Some(t) => { say(t.trim_end_matches('\n')); Ok(0) }
            None => { let (t, c) = screen(&dir); say(&t); Ok(c) }
        },
        "todo" | "export" => {
            let r = match result(&dir) { Some(r) if truthy(r.get("events")) => r, _ => { let (t, c) = screen(&dir); say(&t); return Ok(c); } };
            if !has(&r, "worklist") {
                eprintln!("This result was counted by an older gorilla-audit, without a work list.\nNEXT: fk relapse FILE   (read the log again)");
                return Ok(1);
            }
            if verb == "todo" {
                let work = rows(&r, &known());
                if a.json { say(&o(vec![("period", r.get("period").clone()), ("items", r.get("worklist_items").clone()), ("rows", Json::Arr(work.clone()))]).dump()); return Ok(if work.is_empty() { 0 } else { 3 }); }
                let doc = dir.join("WORKLIST.md");
                let text = markdown(&r, &work);
                fs::write(&doc, &text).map_err(|e| (1, format!("{}: {e}", doc.display())))?;
                say(text.trim_end_matches('\n'));
                say(&format!("\nSaved: {}", doc.display()));
                return Ok(if work.is_empty() { 0 } else { 3 });
            }
            let dest = a.dest.clone().unwrap_or_else(|| dir.join("export"));
            let counts = export(&r, &dir, &dest, &known())?;
            if a.json { say(&o(vec![("folder", s(&dest.display().to_string())), ("files", Json::Obj(counts.iter().map(|c| (c.0.clone(), n(c.1 as i64))).collect()))]).dump()); return Ok(0); }
            say(&format!("Saved in {}:", dest.display()));
            for (name, k) in &counts { say(&format!("  {name:<16} {:>7} rows", commas(*k as i64))); }
            say("  worklist.json    the same rows for a model\n  WORKLIST.md      the work list to read\n  README.md        what every column means");
            say("NEXT: open failures.csv in Excel or LibreOffice; README.md says what each column means");
            Ok(0)
        }
        "week" => {
            let Some(r) = result(&dir) else { say("No week has been read yet.\nNEXT: fk relapse FULL-PATH-OF-THE-WEEK'S-SESSION-LOG"); return Ok(1) };
            let b = a.baseline.as_ref().ok_or((2, "relapse week needs --baseline FILE (fieldkit/desk/relapse_week.yaml)".to_string()))?;
            let base = yaml_of(&read(b).ok_or((1, format!("{}: cannot be read", b.display())))?);
            let t = week_table(&r, &base);
            let (text, code) = week_text(&t);
            if a.json { say(&t.dump()); return Ok(0); }
            say(&text);
            Ok(code)
        }
        "verify" => {
            let mut paths: Vec<PathBuf> = rest.iter().skip(1).map(PathBuf::from).collect();
            if paths.is_empty() {
                match read(&dir.join("inputs.json")).and_then(|t| json::parse(&t).ok()) {
                    Some(j) => paths = j.arr().iter().map(|x| PathBuf::from(py(x))).collect(),
                    None => return Err((2, "No list of the files that were read.\nNEXT: fk relapse verify FILE ...   (the files you read with fk relapse FILE ...)".into())),
                }
                if paths.is_empty() { return Err((2, "No list of the files that were read.\nNEXT: fk relapse verify FILE ...".into())); }
            }
            if !dir.join("calls.tsv").is_file() { return Err((1, "This result has no ledger: it was counted by an older gorilla-audit.\nNEXT: fk relapse FILE   (read the log again)".into())); }
            if let Some(m) = paths.iter().find(|p| !p.is_file()) {
                return Err((2, format!("{} is not there any more: a file that cannot be read again cannot be checked.\nNEXT: fk relapse verify FILE ...", m.display())));
            }
            let prices = a.prices.as_deref().and_then(read).and_then(|t| json::parse(&t).ok()).unwrap_or(Json::Obj(vec![]));
            let v = check(&dir, &paths, &prices)?;
            let w = |name: &str, text: String| fs::write(dir.join(name), text).map_err(|e| (1, format!("{name}: {e}")));
            w("VERIFY.md", v.markdown())?;
            w("MANIFEST.json", manifest(&dir, &v)?.pretty())?;
            if a.json { let mut j = v.to_json(true); if let Json::Obj(x) = &mut j { x.rotate_right(0); } say(&j.dump()); }
            else { say(&v.markdown()); say(&format!("Saved: {}\nSaved: {}", dir.join("VERIFY.md").display(), dir.join("MANIFEST.json").display())); }
            Ok(if matches!(v.verdict, "PASS" | "PARTLY") { 0 } else { 3 })
        }
        _ => Err((2, "unreachable".into())),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn sha_by_blocks_is_the_same_as_in_one_piece() {
        for len in [0usize, 1, 55, 56, 63, 64, 65, 200_000] {
            let d: Vec<u8> = (0..len).map(|i| (i * 7 % 251) as u8).collect();
            let mut h = Sha::new();
            for c in d.chunks(777) { h.put(c); }
            assert_eq!(h.hex(), crate::run::sha256(&d), "{len}");
        }
    }
    #[test]
    fn words_follow_the_python_regex() {
        let w = words("Fix the router-unknown-command and a12 abcdef 1abcdefg shard");
        assert!(w.contains("router-unknown-command") && w.contains("abcdef") && w.contains("abcdefg") && !w.contains("shard") && !w.contains("a12"));
    }
    #[test]
    fn csv_quotes_like_excel_and_stops_formulas() {
        assert_eq!(csv_line(&["a,b".into(), "x\"y".into(), "".into()]), "\"a,b\",\"x\"\"y\",\r\n");
        assert_eq!(cell(&s("=SUM(A1)")), "'=SUM(A1)");
        assert_eq!(cell(&s("-5")), "-5");
        assert_eq!(cell(&s("-5.5")), "-5.5");
        assert_eq!(cell(&s("-x")), "'-x");
    }
    #[test]
    fn the_weekday_of_a_date() {
        assert_eq!(when(&s("2026-12-21T10:05Z")).2, "Mon");
        assert_eq!(when(&s("2000-01-01 00:00")).2, "Sat");
        assert_eq!(when(&s("nope")).0, "");
    }
    #[test]
    fn numbers_group_by_thousands() {
        assert_eq!((commas(1234567), commas(-999), commas(1000)), ("1,234,567".into(), "-999".into(), "1,000".into()));
        assert_eq!(pyfloat(1234.5), "1,234.5");
        assert_eq!(round_even(2.5), 2.0);
        assert_eq!(round_even(3.5), 4.0);
    }
}
// ---- data copied from fieldkit/desk/relapse.py and worklist.py (the test checks every entry against them) ----
const PLAIN: &[(&str, &str)] = &[
    (r#"tool-timeout"#, r#"a command ran out of time"#),
    (r#"tool-missing-path"#, r#"a file that is not there"#),
    (r#"tool-traceback"#, r#"a program crashed"#),
    (r#"ci-run-fail"#, r#"a GitHub check run failed"#),
    (r#"ci-test-fail"#, r#"a test failed on GitHub"#),
    (r#"ci-shard-fail"#, r#"a part of the test run failed"#),
    (r#"main-red"#, r#"the main branch was broken"#),
    (r#"router-unknown-command"#, r#"a command that does not exist"#),
    (r#"tool-usage"#, r#"a command typed wrongly"#),
    (r#"job-refused-start"#, r#"a job was refused at its start"#),
    (r#"router-process-loop"#, r#"one program start per file"#),
    (r#"action-declined"#, r#"an action was declined"#),
    (r#"router-heavy-work"#, r#"heavy work outside the guard"#),
    (r#"merge-conflict"#, r#"two changes did not fit together"#),
    (r#"branch-behind"#, r#"a branch fell behind main"#),
    (r#"owner-again"#, r#"you had to say it again"#),
    (r#"gate-archive"#, r#"closing a session was refused"#),
    (r#"report-check-fail"#, r#"a report broke its own rules"#),
    (r#"loop-dead"#, r#"a background loop had stopped"#),
    (r#"release-refused"#, r#"a release was refused"#),
    (r#"installed-stale"#, r#"the installed copy was old"#),
    (r#"job-failed"#, r#"a job failed"#),
    (r#"router-other"#, r#"a command was refused"#),
    (r#"owner-stopped"#, r#"you had to stop it"#),
    (r#"ci-two-strikes"#, r#"a change failed twice on GitHub"#),
    (r#"gate-other"#, r#"a step was refused"#),
    (r#"merge-queue-stuck"#, r#"the merge queue stood still"#),
    (r#"scratch-stale"#, r#"old work folders were left behind"#),
    (r#"gate-agent-model"#, r#"a model or a session was refused"#),
    (r#"gate-session-mode"#, r#"a job was started without its model"#),
    (r#"router-ci-wait-by-hand"#, r#"a hand-made wait for GitHub"#),
    (r#"router-text-search"#, r#"a hand-made search"#),
    (r#"router-tests-local"#, r#"tests run here instead of on GitHub"#),
    (r#"router-push-by-hand"#, r#"a hand-typed push"#),
    (r#"tool-bad-json"#, r#"a program read broken data"#),
    (r#"tool-encoding"#, r#"a character Windows could not print"#),
    (r#"tool-bad-revision"#, r#"a git name that does not exist"#),
    (r#"tool-permission"#, r#"not allowed to do it"#),
    (r#"ci-cause-unproven"#, r#"a red check nobody could explain"#),
    (r#"github-rate-limit"#, r#"GitHub said: too many requests"#),
    (r#"owner-idle"#, r#"you found it standing still"#),
    (r#"owner-abandoned"#, r#"you found work left half done"#),
    (r#"ci-parity-docs"#, r#"the Windows and Linux lists differ"#),
    (r#"gate-rotation"#, r#"a session change was refused"#),
    (r#"gate-local-deletes"#, r#"a delete was refused"#),
    (r#"merge-head-moved"#, r#"the branch moved during a merge"#),
    (r#"merge-refused"#, r#"a merge was refused"#),
    (r#"ci-coverage-map"#, r#"a file had no test mapped"#),
    (r#"ci-timeout"#, r#"a GitHub check ran out of time"#),
    (r#"push-rejected"#, r#"a push was rejected"#),
    (r#"push-mandate"#, r#"a push had no approval on file"#),
    (r#"precommit-fail"#, r#"a check before saving failed"#),
    (r#"wait-gave-up"#, r#"a wait gave up"#),
    (r#"repeated-refusal"#, r#"the same refusal again"#),
    (r#"github-5xx"#, r#"GitHub itself failed"#),
    (r#"network"#, r#"the network failed"#),
    (r#"tool-not-read"#, r#"a file was changed without being read"#),
    (r#"tool-wrong-shell"#, r#"a command for the wrong shell"#),
    (r#"peer-unreachable"#, r#"the other computer did not answer"#),
];
const WHO: &[(&str, &str)] = &[
    (r#"harness"#, r#"Fieldkit itself"#),
    (r#"model"#, r#"the AI model that typed it"#),
    (r#"rules"#, r#"a rule or a gate of Fieldkit"#),
    (r#"github"#, r#"GitHub"#),
    (r#"network"#, r#"the network"#),
];
const SAID: &[(&str, &str)] = &[
    (r#"Promise"#, r#"promised to fix it"#),
    (r#"Done"#, r#"said it was fixed"#),
    (r#"Never"#, r#"said it would not be done"#),
    (r#"Undone"#, r#"said it was not done yet"#),
];
const COMMON: &[&str] = &[r#"after"#, r#"before"#, r#"branch"#, r#"command"#, r#"completed"#, r#"copy"#, r#"error"#, r#"errors"#, r#"every"#, r#"failed"#, r#"failure"#, r#"fieldkit"#, r#"github"#, r#"hook"#, r#"latest"#, r#"nothing"#, r#"pretooluse"#, r#"process"#, r#"python"#, r#"refused"#, r#"router"#, r#"shard"#, r#"should"#, r#"there"#, r#"this"#, r#"traceback"#, r#"ubuntu"#, r#"which"#, r#"windows"#];
const FAILURE_COLS: &[&str] = &[r#"n"#, r#"kind_plain"#, r#"kind"#, r#"what"#, r#"times"#, r#"days"#, r#"files_count"#, r#"first_date"#, r#"first_time"#, r#"first_file"#, r#"first_line"#, r#"last_date"#, r#"last_time"#, r#"last_file"#, r#"last_line"#, r#"promises"#, r#"came_back_after_a_promise"#, r#"called_fixed"#, r#"came_back_after_fixed"#, r#"promises_for_the_kind"#, r#"came_back_after_a_promise_for_the_kind"#, r#"area"#, r#"look_first_at"#, r#"barrier"#, r#"next"#, r#"first_words"#, r#"last_words"#, r#"kinds"#];
const OCCURRENCE_COLS: &[&str] = &[r#"date"#, r#"time"#, r#"weekday"#, r#"hour"#, r#"file"#, r#"line"#, r#"kind_plain"#, r#"kind"#, r#"area"#, r#"what"#, r#"first_time_seen"#, r#"text"#];
const PROMISE_COLS: &[&str] = &[r#"date"#, r#"time"#, r#"weekday"#, r#"file"#, r#"line"#, r#"said"#, r#"said_plain"#, r#"about"#, r#"about_plain"#, r#"how_linked"#, r#"failures_of_that_kind_after_it"#, r#"words"#];
const DAY_COLS: &[&str] = &[r#"date"#, r#"kind_plain"#, r#"kind"#, r#"times"#];
const CALL_COLS: &[&str] = &[r#"call_id"#, r#"date"#, r#"time"#, r#"weekday"#, r#"hour"#, r#"file"#, r#"line"#, r#"tool"#, r#"command"#, r#"attempt"#, r#"failed_before"#, r#"outcome"#, r#"exit_code"#, r#"failures_named"#, r#"result_text"#, r#"message_id"#, r#"message_usd"#];
const MESSAGE_COLS: &[&str] = &[r#"message_id"#, r#"model"#, r#"input"#, r#"output"#, r#"cache_read"#, r#"cache_write_5m"#, r#"cache_write_1h"#, r#"usd"#];
/// file, what it holds, then (column, meaning) for each column
const GUIDE: &[(&str, &str, &[(&str, &str)])] = &[
    (r#"failures.csv"#, r#"One row for each concrete failure that happened more than once (one test, one command, one error). Worst first: came back after "fixed", then after a promise, then most often."#, &[
        (r#"n"#, r#"rank, 1 is the worst"#),
        (r#"kind_plain"#, r#"the kind of failure in everyday words"#),
        (r#"kind"#, r#"the rule id that found it (rust/gorilla-audit/src/relapse.rules)"#),
        (r#"what"#, r#"the concrete thing that failed"#),
        (r#"times"#, r#"how many separate times it happened"#),
        (r#"days"#, r#"on how many days"#),
        (r#"files_count"#, r#"in how many log files"#),
        (r#"first_date"#, r#"first time seen, date (UTC)"#),
        (r#"first_time"#, r#"first time seen, hour:minute (UTC)"#),
        (r#"first_file"#, r#"log file of the first time"#),
        (r#"first_line"#, r#"line in that file"#),
        (r#"last_date"#, r#"last time seen, date (UTC)"#),
        (r#"last_time"#, r#"last time seen (UTC)"#),
        (r#"last_file"#, r#"log file of the last time"#),
        (r#"last_line"#, r#"line in that file"#),
        (r#"promises"#, r#"sentences that promised, by name, to fix it"#),
        (r#"came_back_after_a_promise"#, r#"times it happened again after such a promise"#),
        (r#"called_fixed"#, r#"sentences that said, by name, it was fixed"#),
        (r#"came_back_after_fixed"#, r#"times it happened again after "fixed""#),
        (r#"promises_for_the_kind"#, r#"promises about its kind of failure, not naming it"#),
        (r#"came_back_after_a_promise_for_the_kind"#, r#"times it happened again after the first of those"#),
        (r#"area"#, r#"where it happened (tool, ci, git, owner ...)"#),
        (r#"look_first_at"#, r#"who most likely has to change: harness = Fieldkit itself, model = the AI model that typed it, rules = a rule or a gate of Fieldkit, github = GitHub, network = the network"#),
        (r#"barrier"#, r#"is something already built that stops it (yes / maybe / no)"#),
        (r#"next"#, r#"the next step in one sentence"#),
        (r#"first_words"#, r#"the log's words the first time"#),
        (r#"last_words"#, r#"the log's words the last time"#),
        (r#"kinds"#, r#"every rule id that saw it, space separated"#),
    ]),
    (r#"occurrences.csv"#, r#"One row for each time a failure was seen, also the ones seen only once. Use it for pivot tables: count by date, hour, kind or what."#, &[
        (r#"date"#, r#"date (UTC)"#),
        (r#"time"#, r#"hour:minute (UTC)"#),
        (r#"weekday"#, r#"Mon to Sun"#),
        (r#"hour"#, r#"hour of the day, 0-23 (UTC)"#),
        (r#"file"#, r#"log file"#),
        (r#"line"#, r#"line in that file"#),
        (r#"kind_plain"#, r#"the kind in everyday words"#),
        (r#"kind"#, r#"the rule id"#),
        (r#"area"#, r#"where it happened"#),
        (r#"what"#, r#"the concrete thing; the same text as `what` in failures.csv"#),
        (r#"first_time_seen"#, r#"yes the first time this text was seen, no when it came again"#),
        (r#"text"#, r#"the log line, cut at about 220 characters"#),
    ]),
    (r#"promises.csv"#, r#"One row for each sentence where the agent promised a repair, said something was fixed, or said it would not do it."#, &[
        (r#"date"#, r#"date (UTC)"#),
        (r#"time"#, r#"hour:minute (UTC)"#),
        (r#"weekday"#, r#"Mon to Sun"#),
        (r#"file"#, r#"log file"#),
        (r#"line"#, r#"line in that file"#),
        (r#"said"#, r#"Promise, Done, Never or Undone"#),
        (r#"said_plain"#, r#"the same in everyday words"#),
        (r#"about"#, r#"the rule id of the failure it is about"#),
        (r#"about_plain"#, r#"the same in everyday words"#),
        (r#"how_linked"#, r#"how the sentence was tied to that failure: its words named it, or only the failure just before it (a guess)"#),
        (r#"failures_of_that_kind_after_it"#, r#"failures of that kind seen after the sentence"#),
        (r#"words"#, r#"the sentence"#),
    ]),
    (r#"calls.csv"#, r#"The ledger: one row for EVERY tool call the agent made, with what came of it. Nothing is left out: VERIFY.md proves the count with a second reader."#, &[
        (r#"call_id"#, r#"the call's id in the log (search the log for it)"#),
        (r#"date"#, r#"date (UTC)"#),
        (r#"time"#, r#"hour:minute (UTC)"#),
        (r#"weekday"#, r#"Mon to Sun"#),
        (r#"hour"#, r#"hour of the day, 0-23 (UTC)"#),
        (r#"file"#, r#"log file"#),
        (r#"line"#, r#"line in that file"#),
        (r#"tool"#, r#"the tool (Bash, Edit, Read ...)"#),
        (r#"command"#, r#"what was run, cut at 300 characters, secrets taken out"#),
        (r#"attempt"#, r#"1 the first time this exact command ran, 2 the second time, and so on"#),
        (r#"failed_before"#, r#"how many earlier runs of this exact command had failed: above 0 is a retry after a failure"#),
        (r#"outcome"#, r#"ok, failed, refused by a guard, declined, timed out, or no result in the log"#),
        (r#"exit_code"#, r#"the exit code when the result gives one"#),
        (r#"failures_named"#, r#"the rule ids that found a failure in the result, also when the call itself ended ok (a test that failed inside a command that ran)"#),
        (r#"result_text"#, r#"the start of the result, cut at 300 characters"#),
        (r#"message_id"#, r#"the model message that made the call"#),
        (r#"message_usd"#, r#"list price of that whole message; one message can make several calls"#),
    ]),
    (r#"messages.csv"#, r#"Every message of the model with its tokens and its list price: the money."#, &[
        (r#"message_id"#, r#"the message's id in the log"#),
        (r#"model"#, r#"the model"#),
        (r#"input"#, r#"input tokens"#),
        (r#"output"#, r#"output tokens"#),
        (r#"cache_read"#, r#"tokens read from the cache"#),
        (r#"cache_write_5m"#, r#"tokens written to the 5-minute cache"#),
        (r#"cache_write_1h"#, r#"tokens written to the 1-hour cache"#),
        (r#"usd"#, r#"list price in US dollars (fieldkit/tokens/prices.json); empty when the table has no price for the model"#),
    ]),
    (r#"by_day.csv"#, r#"How many failures of each kind on each day: a ready-made pivot."#, &[
        (r#"date"#, r#"date (UTC)"#),
        (r#"kind_plain"#, r#"the kind in everyday words"#),
        (r#"kind"#, r#"the rule id"#),
        (r#"times"#, r#"count"#),
    ]),
];
