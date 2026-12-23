//! G17.29 wave 4, group 9: rotate judged [--local FILE] [--root R] [--host H] (the facts of one session as JSON on stdin)
//! -> the same row with level, why, window and compactable: judged(), window_of(), ctx_lines() and verdict() of
//! fieldkit/tokens/rotate.py with the machine's own lines (the "rotate" block of the local settings file, --local).
//! It reads; it writes nothing. The Zero seat is read as rotate zero-session does (--root, --host).

use crate::json::{self, Json};
use crate::rotate_w4::{fmt, parse_table, round_even, surface, SURFACES};
use crate::rotate_w4e::{agent_rule, can_compact};
use crate::rotate_w4h::{cfg_for_source, config};
use std::io::Read;

pub const ROTATE_W4J_HELP: &str = "rotate judged [--local FILE] [--root R] [--host H] (the session facts as JSON on stdin; prints them with level, why, window, compactable)";
pub const VERBS: [&str; 1] = ["judged"];

const LEVELS: [&str; 3] = ["OK", "WARN", "ROTATE"];

fn f(c: &Json, k: &str, d: f64) -> f64 { c.get(k).num().unwrap_or(d) }

pub fn window_of(model: &str, cfg: &Json) -> i64 {
    let windows: Vec<(String, i64)> = match cfg.get("windows") { Json::Obj(o) => o.iter().map(|(k, v)| (k.clone(), v.num().unwrap_or(0.0) as i64)).collect(), _ => Vec::new() };
    if !model.is_empty() {
        if let Some((_, w)) = windows.iter().find(|(k, _)| k == model) { return *w; }
        if model.to_lowercase().contains("[1m]") { return 1_000_000; }
        let m = model.to_lowercase();
        let mut ps: Vec<&(String, i64)> = windows.iter().collect();
        ps.sort_by(|a, b| b.0.chars().count().cmp(&a.0.chars().count()));
        for (p, w) in ps { if m.starts_with(&p.to_lowercase()) { return *w; } }
    }
    let w = f(cfg, "window", 0.0) as i64;
    if w != 0 { w } else { 200_000 }
}

pub fn ctx_lines(window: i64, cfg: &Json) -> (f64, f64) {
    let (cw, cr) = (f(cfg, "ctx_warn", 120_000.0), f(cfg, "ctx_rotate", 150_000.0));
    if window == 0 { return (cw, cr); }
    let w = (window as f64 * f(cfg, "ctx_warn_frac", 0.6)).trunc();
    let r = (window as f64 * f(cfg, "ctx_rotate_frac", 0.75)).trunc();
    (if cw != 120_000.0 { w.min(cw) } else { w }, if cr != 150_000.0 { r.min(cr) } else { r })
}

pub fn verdict(context: f64, usd: f64, cfg: &Json, window: i64, compact: bool, compactions: i64, hard: i64) -> (usize, Vec<String>) {
    let (cw, cr) = ctx_lines(window, cfg);
    let (mut level, mut why) = (0usize, Vec::new());
    for ctx in [true, false] {
        let (value, warn, rot) = if ctx { (context, cw, cr) } else { (usd, f(cfg, "usd_warn", 40.0), f(cfg, "usd_rotate", 75.0)) };
        let label = if ctx { "context per call" } else { "session dollars" };
        let share = if ctx && window != 0 && window != 200_000 { format!(" ({}% of the {} window)", round_even(value * 100.0 / window as f64), fmt(window as f64, false)) } else { String::new() };
        let fm = |v: f64| fmt(v, !ctx);
        if ctx && hard != 0 && value >= hard as f64 {
            level = level.max(2);
            why.push(format!("{label} {}{share} >= ROTATE {} (the rule for every agent)", fm(value), fm(hard as f64)));
        } else if ctx && hard != 0 && compact && value >= (hard as f64 * 0.8).trunc() {
            level = level.max(1);
            why.push(format!("{label} {}{share} >= WARN {} (80% of the shared rotate line)", fm(value), fm((hard as f64 * 0.8).trunc())));
        } else if value >= rot {
            if compact && ctx {
                level = level.max(1);
                why.push(format!("{label} {}{share} >= ROTATE {}, but the session compacts itself (compacted {compactions} time(s)): WARN, not a rotation", fm(value), fm(rot)));
            } else {
                level = level.max(2);
                why.push(format!("{label} {}{share} >= ROTATE {}", fm(value), fm(rot)));
            }
        } else if value >= warn {
            level = level.max(1);
            why.push(format!("{label} {}{share} >= WARN {}", fm(value), fm(warn)));
        }
    }
    (level, why)
}

fn truthy(j: &Json) -> bool {
    match j { Json::Null | Json::Bool(false) => false, Json::Num(x) => *x != 0.0, Json::Str(s) => !s.is_empty(), Json::Arr(a) => !a.is_empty(), Json::Obj(o) => !o.is_empty(), _ => true }
}

pub fn judged(facts: &Json, local: Option<&str>, root: &str, host: &str) -> Json {
    let source = facts.get("source").str().unwrap_or("").to_string();
    let cfg = cfg_for_source(&source, &config(local));
    let compact = can_compact(facts);
    let win = window_of(facts.get("model").str().unwrap_or(""), &cfg);
    let hard = agent_rule(&source, "rotate_at").and_then(|v| v.num()).unwrap_or(0.0) as i64;
    let ctx = facts.get("context_last").num().unwrap_or(0.0);
    let compactions = facts.get("compactions").num().unwrap_or(0.0) as i64;
    let usd = facts.get("usd").num().unwrap_or(0.0);
    let spend = facts.get("usd_at_most").num().unwrap_or(usd);   // a model with no price never counts as 0 dollars
    let (lv, mut why) = verdict(ctx, spend, &cfg, win, compact, compactions, hard);
    let mut level = LEVELS[lv].to_string();
    let over_hard = hard != 0 && ctx >= hard as f64;
    let t = parse_table(SURFACES);
    let how = surface(&t, &source, facts.get("entrypoint").str().unwrap_or(""), facts.get("path").str().unwrap_or("")).2;
    if how == "in-place" && level != "OK" && !over_hard {
        level = "WARN".into();
        why.push("the conversation is summarized in this window and the work goes on there".into());
    }
    let sid = match facts.get("session") { Json::Str(s) => s.clone(), Json::Null => String::new(), other if truthy(other) => other.dump(), _ => String::new() };
    if level != "OK" && crate::rotate_w4f::permanent_zero(&sid, host, root) {
        level = "COMPACT".into();
        why = why.iter().map(|w| w.replace(">= ROTATE", "over the line").replace(">= WARN", "over the line").replace(": WARN, not a rotation", "")).collect();
        why.push("this session holds the Zero seat: compact, never rotate".into());
    }
    let un = facts.get("unpriced_calls");
    if truthy(un) { why.push(format!("{} call(s) on models with no published price: counted at most ${:.2}, not ${:.2}", un.dump(), spend, usd)); }
    let Json::Obj(mut row) = facts.clone() else { return facts.clone() };
    let mut put = |k: &str, v: Json| match row.iter_mut().find(|(a, _)| a == k) { Some(e) => e.1 = v, None => row.push((k.to_string(), v)) };
    put("window", Json::Num(win as f64));
    put("compactable", Json::Bool(compact));
    put("level", Json::Str(level));
    put("why", Json::Arr(why.into_iter().map(Json::Str).collect()));
    Json::Obj(row)
}

pub fn run(verb: &str, a: &[String]) -> Option<Result<u8, (u8, String)>> {
    if verb != "judged" { return None; }
    let flag = |k: &str| a.iter().position(|x| x == k).and_then(|i| a.get(i + 1)).cloned();
    let host = flag("--host").unwrap_or_else(|| std::env::var("COMPUTERNAME").or_else(|_| std::env::var("HOSTNAME")).unwrap_or_default());
    let mut s = String::new();
    if let Err(e) = std::io::stdin().read_to_string(&mut s) { return Some(Err((1, format!("rotate judged: {e}")))); }
    let Ok(facts) = json::parse(s.trim()) else { return Some(Err((2, "rotate judged: the facts on stdin are not JSON".into()))) };
    println!("{}", judged(&facts, flag("--local").as_deref(), &flag("--root").unwrap_or_else(|| ".".into()), &host).dump());
    Some(Ok(0))
}
