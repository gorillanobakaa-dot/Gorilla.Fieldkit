//! G17.29 wave 4, group 2: more small readers of fieldkit/tokens/rotate.py, each answering the same as the old function.
//!   rotate compact-act|compact-line|warn-line (one JSON row on stdin: why, compactable)   rotate owner-turn PROMPT
//!   rotate rule-present FILE | lifecycle-rule FILE      rotate meter-file STATE_DIR PATH
//!   rotate fresh-meter                                  rotate load-meter FILE
//! They read; they write nothing (the meter folder is only named, never made).

use crate::json::{self, Json};
use std::io::Read;

pub const ROTATE_W4C_HELP: &str = "rotate compact-act|compact-line|warn-line (JSON row on stdin) | rotate owner-turn PROMPT | rotate rule-present FILE | rotate lifecycle-rule FILE | rotate meter-file STATE_DIR PATH | rotate fresh-meter | rotate load-meter FILE";

pub const VERBS: [&str; 9] = ["compact-act", "compact-line", "warn-line", "owner-turn", "rule-present", "lifecycle-rule", "meter-file", "fresh-meter", "load-meter"];

const COMPACT_ACT: &str = "nothing to do by hand: the application compacts this session by itself; keep the seat and the state file current, the anchor comes back to you (fieldkit zero anchor show)";
const COMPACT_OFF: &str = "automatic compaction is switched off here: remove DISABLE_AUTO_COMPACT / DISABLE_COMPACT from the env of the settings file that sets it; keep the seat (fieldkit zero anchor show)";
const ROTATE_RULE: &str = "<!-- fieldkit-rotate-rule v1 -->";
const LIFECYCLE_RULE: &str = "<!-- fieldkit-lifecycle-rule v1 -->";
const EVENTS: [&str; 6] = ["<cross-session-message", "<task-notification", "<side-sessions-event", "<ci-monitor-event", "<system-reminder>", "[SYSTEM NOTIFICATION"];

pub fn owner_turn(prompt: &str) -> bool {
    !prompt.trim().is_empty() && !EVENTS.iter().any(|e| prompt.trim_start().starts_with(e))
}

fn why(row: &Json) -> String { row.get("why").arr().iter().map(|w| w.s().to_string()).collect::<Vec<_>>().join("; ") }
fn compactable(row: &Json) -> bool {
    if !row.keys().contains(&"compactable") { return true; }
    match row.get("compactable") { Json::Null | Json::Bool(false) => false, Json::Num(x) => *x != 0.0, Json::Str(t) => !t.is_empty(), Json::Arr(v) => !v.is_empty(), Json::Obj(o) => !o.is_empty(), _ => true }
}
pub fn compact_act(row: &Json) -> &'static str { if compactable(row) { COMPACT_ACT } else { COMPACT_OFF } }
pub fn compact_line(row: &Json) -> String { format!("session rotation: COMPACT - {}. Do not hand over: {}.", why(row), compact_act(row)) }
pub fn warn_line(row: &Json) -> String {
    format!("session rotation: WARN - {}. Room is left: keep working; a hand-over comes only at ROTATE.", why(row))
}

fn has(file: &str, marker: &str) -> bool {
    std::fs::read(file).map(|b| String::from_utf8_lossy(&b).contains(marker)).unwrap_or(false)
}

fn jstr(s: &str) -> Json { Json::Str(s.to_string()) }
fn n(v: f64) -> Json { Json::Num(v) }

pub fn fresh_meter() -> Json {
    let o = |k: &str, v: Json| (k.to_string(), v);
    Json::Obj(vec![
        o("read", Json::Obj(vec![])), o("facts_off", n(0.0)), o("usd", n(0.0)), o("usd_at_most", n(0.0)), o("calls", n(0.0)), o("unpriced", n(0.0)),
        o("context_last", n(0.0)), o("context_peak", n(0.0)), o("first_ts", Json::Null), o("last_ts", Json::Null),
        o("cwd", Json::Null), o("branch", Json::Null), o("entrypoint", Json::Null), o("stop_reason", Json::Null),
        o("prs", Json::Arr(vec![])), o("pushed_prs", Json::Arr(vec![])), o("task", Json::Null), o("size", n(0.0)),
        o("compactions", n(0.0)), o("compact_at", n(0.0)), o("model", Json::Null),
    ])
}

/// _load_meter: the saved meter with read.seen as a sorted list with no repeats; None for a missing or broken file.
pub fn load_meter(file: &str) -> Option<Json> {
    let text = String::from_utf8(std::fs::read(file).ok()?).ok()?;
    let Json::Obj(items) = json::parse(text.trim()).ok()? else { return None };
    let mut out = Vec::new();
    for (k, v) in items {
        if k == "read" {
            let Json::Obj(r) = v else { return None };
            let mut seen: Vec<String> = Vec::new();
            let mut rest = Vec::new();
            for (rk, rv) in r {
                if rk == "seen" { seen = rv.arr().iter().map(|x| x.s().to_string()).collect(); } else { rest.push((rk, rv)); }
            }
            seen.sort(); seen.dedup();
            rest.push(("seen".into(), Json::Arr(seen.iter().map(|s| jstr(s)).collect())));
            out.push((k, Json::Obj(rest)));
        } else { out.push((k, v)); }
    }
    Some(Json::Obj(out))
}

pub fn run(verb: &str, a: &[String]) -> Option<Result<u8, (u8, String)>> {
    if !VERBS.contains(&verb) { return None; }
    let arg = |i: usize| a.get(i).cloned().unwrap_or_default();
    let yes_no = |b: bool| { println!("{}", if b { "yes" } else { "no" }); Ok(if b { 0 } else { 3 }) };
    let row = || -> Result<Json, (u8, String)> {
        let mut s = String::new();
        std::io::stdin().read_to_string(&mut s).map_err(|e| (1, format!("rotate {verb}: {e}")))?;
        json::parse(s.trim()).map_err(|e| (2, format!("rotate {verb}: the row on stdin is not JSON: {e}")))
    };
    Some(match verb {
        "compact-act" => row().map(|r| { println!("{}", compact_act(&r)); 0 }),
        "compact-line" => row().map(|r| { println!("{}", compact_line(&r)); 0 }),
        "warn-line" => row().map(|r| { println!("{}", warn_line(&r)); 0 }),
        "owner-turn" => yes_no(owner_turn(&a.join(" "))),
        "rule-present" => yes_no(has(&arg(0), ROTATE_RULE)),
        "lifecycle-rule" => yes_no(has(&arg(0), LIFECYCLE_RULE)),
        "meter-file" => {
            let stem = crate::rotate_w4b::stem(&arg(1));
            let sep = if arg(0).contains('\\') && !arg(0).contains('/') { "\\" } else { "/" };
            println!("{}{sep}meters{sep}{stem}.json", arg(0).trim_end_matches(|c| c == '/' || c == '\\'));
            Ok(0)
        }
        "fresh-meter" => { println!("{}", fresh_meter().dump()); Ok(0) }
        _ => match load_meter(&arg(0)) { Some(m) => { println!("{}", m.dump()); Ok(0) } None => { println!("none"); Ok(3) } },
    })
}
