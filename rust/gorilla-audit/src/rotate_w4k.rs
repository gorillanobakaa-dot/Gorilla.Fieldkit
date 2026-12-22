//! G17.29 wave 4, group 10: the readers of the handover journal (state/rotate/handovers.jsonl) of fieldkit/tokens/rotate.py:
//!   rotate cumulative-done JOB --dir D [--max-items N] [--max-chars N]   _cumulative_done (one line each)
//!   rotate earlier-learned JOB --dir D                                    _earlier_learned (JSON: [[session, learned], ...])
//!   rotate latest-work JOB --dir D                                        _latest_work (the newest record of the job, JSON, or none)
//! They read; they write nothing.

use crate::json::{self, Json};

pub const ROTATE_W4K_HELP: &str = "rotate cumulative-done JOB --dir D [--max-items N] [--max-chars N] | rotate earlier-learned JOB --dir D | rotate latest-work JOB --dir D";
pub const VERBS: [&str; 3] = ["cumulative-done", "earlier-learned", "latest-work"];

fn truthy(j: &Json) -> bool {
    match j { Json::Null | Json::Bool(false) => false, Json::Num(x) => *x != 0.0, Json::Str(s) => !s.is_empty(), Json::Arr(a) => !a.is_empty(), Json::Obj(o) => !o.is_empty(), _ => true }
}
fn show(j: &Json) -> String { match j { Json::Str(s) => s.clone(), other => other.dump() } }

fn records(dir: &str) -> Vec<Json> {
    let Ok(b) = std::fs::read(format!("{}/handovers.jsonl", dir.trim_end_matches(|c| c == '/' || c == '\\'))) else { return Vec::new() };
    String::from_utf8_lossy(&b).trim_start_matches('\u{feff}').lines()
        .filter_map(|l| json::parse(l).ok()).filter(|r| matches!(r, Json::Obj(_))).collect()
}

fn journal_path(dir: &str) -> String {
    let p = format!("{}/handovers.jsonl", dir.trim_end_matches(|c| c == '/' || c == '\\'));
    if cfg!(windows) { p.replace('/', "\\") } else { p }
}

pub fn cumulative_done(dir: &str, job: &str, max_items: usize, max_chars: usize) -> Vec<String> {
    let mut out = Vec::new();
    for r in records(dir) {
        if r.get("job_id").str() != Some(job) || !truthy(r.get("done")) { continue; }
        let s: String = { let t = if truthy(r.get("session")) { show(r.get("session")) } else { "?".into() }; t.chars().take(8).collect() };
        let prefix = format!("[{s}] ");
        let text = show(r.get("done")).split_whitespace().collect::<Vec<_>>().join(" ");
        let budget = std::cmp::max(16, max_chars as i64 - prefix.chars().count() as i64) as usize;
        let text = if text.chars().count() > budget { format!("{}...", text.chars().take(budget - 3).collect::<String>().trim_end()) } else { text };
        out.push(format!("{prefix}{text}"));
    }
    if out.len() > max_items {
        let older = out.len() - max_items;
        let mut v = vec![format!("(+{older} earlier handover(s) archived in {})", journal_path(dir))];
        v.extend(out[out.len() - max_items..].iter().cloned());
        return v;
    }
    let from = out.len().saturating_sub(max_items);
    out[from..].to_vec()
}

pub fn run(verb: &str, a: &[String]) -> Option<Result<u8, (u8, String)>> {
    if !VERBS.contains(&verb) { return None; }
    let flag = |k: &str| a.iter().position(|x| x == k).and_then(|i| a.get(i + 1)).cloned();
    let dir = flag("--dir").unwrap_or_else(|| ".".into());
    let job = a.iter().enumerate().find(|(i, x)| !x.starts_with("--") && !(*i > 0 && a[*i - 1].starts_with("--"))).map(|(_, x)| x.clone()).unwrap_or_default();
    Some(Ok(match verb {
        "cumulative-done" => {
            let n = |k: &str, d: usize| flag(k).and_then(|v| v.parse().ok()).unwrap_or(d);
            for l in cumulative_done(&dir, &job, n("--max-items", 3), n("--max-chars", 300)) { println!("{l}"); }
            0
        }
        "earlier-learned" => {
            let v: Vec<Json> = records(&dir).into_iter().filter(|r| r.get("job_id").str() == Some(job.as_str()) && truthy(r.get("learned")))
                .map(|r| Json::Arr(vec![if truthy(r.get("session")) { r.get("session").clone() } else { Json::Str("?".into()) }, r.get("learned").clone()])).collect();
            println!("{}", Json::Arr(v).dump());
            0
        }
        _ => match records(&dir).into_iter().rev().find(|r| r.get("job_id").str() == Some(job.as_str())) {
            Some(r) => { println!("{}", r.dump()); 0 }
            None => { println!("none"); 3 }
        },
    }))
}
