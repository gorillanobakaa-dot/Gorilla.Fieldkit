//! G17.29 wave 4, group 14: two readers of fieldkit/tokens/rotate.py.
//!   rotate rule-text [--root R]                      rule_text: the ROTATE block of R/rules/rules.yaml, between its two markers
//!   rotate inherit-work SESSION --dir D              _inherit_work_for_session: the job id and plan a successor inherits, or none
//! They read; they write nothing (D is state/rotate: handovers.jsonl, takeovers.sqlite3, rotated/*.json).

use crate::json::{self, Json};
use crate::sqlite::{Db, Val};
use std::collections::HashMap;
use std::path::{Path, PathBuf};

pub const ROTATE_W4O_HELP: &str = "rotate rule-text [--root R] | rotate inherit-work SESSION --dir D";
pub const VERBS: [&str; 2] = ["rule-text", "inherit-work"];

const RULE_BEGIN: &str = "<!-- fieldkit-rotate-rule v1 -->";
const RULE_END: &str = "<!-- /fieldkit-rotate-rule -->";

fn truthy(j: &Json) -> bool {
    match j { Json::Null | Json::Bool(false) => false, Json::Num(x) => *x != 0.0, Json::Str(s) => !s.is_empty(), Json::Arr(a) => !a.is_empty(), Json::Obj(o) => !o.is_empty(), _ => true }
}

/// the `|-` block scalar after `key:` at line i: its lines without the common indent, no final newline
fn block_scalar(lines: &[&str], i: usize) -> Option<String> {
    let mut out: Vec<&str> = Vec::new();
    let mut indent: Option<usize> = None;
    for l in &lines[i + 1..] {
        if l.trim().is_empty() { out.push(""); continue; }
        let ind = l.len() - l.trim_start().len();
        match indent { None => { if ind == 0 { break; } indent = Some(ind); } Some(n) => { if ind < n { break; } } }
        out.push(&l[indent.unwrap()..]);
    }
    while out.last() == Some(&"") { out.pop(); }
    Some(out.join("\n"))
}

pub fn rule_text(root: &str) -> Option<String> {
    let t = std::fs::read(Path::new(root).join("rules").join("rules.yaml")).ok()?;
    let text = String::from_utf8_lossy(&t).replace("\r\n", "\n");
    let lines: Vec<&str> = text.trim_start_matches('\u{feff}').lines().collect();
    let start = lines.iter().position(|l| l.trim_end() == "- id: ROTATE")?;
    let mut parts = None;
    for (j, l) in lines.iter().enumerate().skip(start + 1) {
        if !l.starts_with(' ') && !l.is_empty() { break; }       // the next top-level key ends the block
        if l.starts_with("- id:") { break; }
        if l.trim_end() == "  parts:" { parts = Some(j); break; }
    }
    let parts = parts?;
    let mut heading = None;
    let mut body = None;
    for (j, l) in lines.iter().enumerate().skip(parts + 1) {
        if !l.is_empty() && !l.starts_with("    ") { break; }
        match l.trim_end() { "    heading: |-" => heading = block_scalar(&lines, j), "    text: |-" => body = block_scalar(&lines, j), _ => {} }
    }
    Some(format!("{RULE_BEGIN}\n{}\n\n{}\n{RULE_END}\n", heading?, body?))
}

/// Path.resolve(): the real path when there is one, else the path as given
fn resolve(p: &str) -> String {
    std::fs::canonicalize(p).map(|c| c.to_string_lossy().trim_start_matches(r"\\?\").to_string()).unwrap_or_else(|_| p.to_string())
}

fn is_file(p: &str) -> bool { Path::new(p).is_file() }

fn found(job: &Json, plan: &Json) -> Json { Json::Obj(vec![("job_id".into(), job.clone()), ("scope_plan".into(), plan.clone())]) }

pub fn inherit_work(session: &str, dir: &str) -> Option<Json> {
    let sid = session.trim().to_lowercase();
    if sid.is_empty() { return None; }
    let dirp = PathBuf::from(dir);
    let mut by_note: HashMap<String, Json> = HashMap::new();
    if let Ok(b) = std::fs::read(dirp.join("handovers.jsonl")) {
        for l in String::from_utf8_lossy(&b).lines() {
            let Ok(r) = json::parse(l) else { continue };
            if matches!(r, Json::Obj(_)) && truthy(r.get("note")) && truthy(r.get("job_id")) && truthy(r.get("scope_plan")) {
                by_note.insert(resolve(&r.get("note").text()), r);
            }
        }
    }
    let dbp = dirp.join("takeovers.sqlite3");
    if dbp.is_file() {
        if let Ok(db) = Db::open(&dbp) {
            if let Some(t) = db.table("takeover") {
                let mut rows: Vec<HashMap<String, Val>> = db.select(&t, usize::MAX).into_iter()
                    .filter(|r| r.get("session").map_or(false, |s| s.text().to_lowercase() == sid)).collect();
                rows.sort_by(|a, b| {
                    let f = |r: &HashMap<String, Val>| match r.get("at") { Some(Val::Real(x)) => *x, Some(Val::Int(i)) => *i as f64, _ => 0.0 };
                    f(b).partial_cmp(&f(a)).unwrap_or(std::cmp::Ordering::Equal)
                });
                for r in rows {
                    let n = r.get("note").map(|v| v.text()).unwrap_or_default();
                    if let Some(rec) = by_note.get(&resolve(&n)) {
                        if is_file(&rec.get("scope_plan").text()) { return Some(found(rec.get("job_id"), rec.get("scope_plan"))); }
                    }
                }
            }
        }
    }
    let rdir = dirp.join("rotated");
    if rdir.is_dir() {
        let mut files: Vec<(std::time::SystemTime, PathBuf)> = std::fs::read_dir(&rdir).map(|d| d.filter_map(|e| e.ok()).map(|e| e.path())
            .filter(|p| p.extension().map_or(false, |x| x == "json")).filter_map(|p| Some((p.metadata().ok()?.modified().ok()?, p))).collect()).unwrap_or_default();
        files.sort_by(|a, b| b.0.cmp(&a.0));
        for (_, f) in files {
            let Ok(b) = std::fs::read(&f) else { continue };
            let Ok(d) = json::parse(String::from_utf8_lossy(&b).trim_start_matches('\u{feff}')) else { continue };
            let succ = if truthy(d.get("successor")) { d.get("successor").text() } else { String::new() };
            if succ.trim().to_lowercase() != sid { continue; }
            if truthy(d.get("job_id")) && truthy(d.get("scope_plan")) && is_file(&d.get("scope_plan").text()) { return Some(found(d.get("job_id"), d.get("scope_plan"))); }
            if truthy(d.get("note")) {
                if let Some(rec) = by_note.get(&resolve(&d.get("note").text())) {
                    if is_file(&rec.get("scope_plan").text()) { return Some(found(rec.get("job_id"), rec.get("scope_plan"))); }
                }
            }
        }
    }
    None
}

pub fn run(verb: &str, a: &[String]) -> Option<Result<u8, (u8, String)>> {
    if !VERBS.contains(&verb) { return None; }
    let flag = |k: &str| a.iter().position(|x| x == k).and_then(|i| a.get(i + 1)).cloned();
    if verb == "rule-text" {
        return Some(match rule_text(&flag("--root").unwrap_or_else(|| ".".into())) {
            Some(t) => { print!("{t}"); Ok(0) }
            None => { println!("none"); Ok(3) }
        });
    }
    let pos = a.iter().enumerate().find(|(i, x)| !x.starts_with("--") && !(*i > 0 && a[*i - 1].starts_with("--"))).map(|(_, x)| x.clone()).unwrap_or_default();
    Some(Ok(match inherit_work(&pos, &flag("--dir").unwrap_or_else(|| ".".into())) {
        Some(j) => { println!("{}", j.dump()); 0 }
        None => { println!("none"); 3 }
    }))
}
