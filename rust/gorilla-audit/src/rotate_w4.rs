//! G17.29 wave 4: the rotate rule (fieldkit/tokens/rotate.py: DEFAULTS, window_of, ctx_lines, surface, agent_rule,
//! can_compact, verdict, judged, _fmt; fieldkit/tokens/rotate_stop.py: HANDOVER_CMD). Std only, no model, no network,
//! no machine path. The table of agents and surfaces is src/rotate_surfaces.yaml, a byte copy of
//! fieldkit/tokens/surfaces.yaml (a test fails when they differ). The old Python stays; tests/test_session_parity_w4.py
//! compares both, field by field.
//!   rotate verdict --context N --usd X [--usd-at-most X] [--source S] [--model M] [--entrypoint E] [--path P] [--compactions N]
//!                  [--unpriced N] [--zero] [--no-compact] [--surfaces FILE] [--format json]
//!   rotate window [--model M] [--source S]      rotate lines [--model M] [--source S]
//!   rotate surface --source S [--entrypoint E] [--path P]
//!   rotate stop-allow COMMAND                   exit 0 when a command may run past ROTATE (the stop hook's list), 3 when not

use crate::json::Json;
use std::collections::HashMap;

type Fail = (u8, String);

pub(crate) const SURFACES: &str = include_str!("rotate_surfaces.yaml");
const NO_COMPACT_ENV: [&str; 2] = ["DISABLE_AUTO_COMPACT", "DISABLE_COMPACT"];
const LEVELS: [&str; 3] = ["OK", "WARN", "ROTATE"];
// DEFAULTS of rotate.py
const CTX_WARN: i64 = 120_000;
const CTX_ROTATE: i64 = 150_000;
const USD_WARN: f64 = 40.0;
const USD_ROTATE: f64 = 75.0;
const WINDOW: i64 = 200_000;
const WARN_FRAC: f64 = 0.6;
const ROTATE_FRAC: f64 = 0.75;

#[derive(Default, Clone)]
pub(crate) struct Agent { compacts: bool, window: Option<i64>, windows: Vec<(String, i64)>, rotate_at: Option<i64> }
pub(crate) struct Surface { source: String, place: String, how: String }
pub(crate) struct Table { rotate_at: i64, agents: HashMap<String, Agent>, surfaces: Vec<Surface> }

fn unq(s: &str) -> String { s.trim().trim_matches(|c| c == '"' || c == '\'').to_string() }

pub(crate) fn parse_table(text: &str) -> Table {
    let mut t = Table { rotate_at: 0, agents: HashMap::new(), surfaces: Vec::new() };
    let (mut sect, mut cur) = ("", String::new());
    for raw in text.lines() {
        if raw.trim_start().starts_with('#') || raw.trim().is_empty() { continue; }
        let ind = raw.len() - raw.trim_start().len();
        let line = raw.trim();
        if ind == 0 {
            if let Some(v) = line.strip_prefix("rotate_at:") { t.rotate_at = v.trim().parse().unwrap_or(0); }
            sect = if line == "agents:" { "agents" } else if line == "surfaces:" { "surfaces" } else { "" };
        } else if sect == "agents" && ind == 2 && line.ends_with(':') {
            cur = line.trim_end_matches(':').to_string();
            t.agents.entry(cur.clone()).or_default();
        } else if sect == "agents" && ind == 4 {
            let a = t.agents.entry(cur.clone()).or_default();
            if let Some((k, v)) = line.split_once(':') {
                let v = v.trim();
                match k {
                    "compacts" => a.compacts = v == "true",
                    "window" => a.window = v.parse().ok(),
                    "rotate_at" => a.rotate_at = v.parse().ok(),
                    "windows" => {
                        let inner = v.trim_start_matches('{').trim_end_matches('}');
                        for p in inner.split(',').filter(|p| p.contains(':')) {
                            let (n, w) = p.rsplit_once(':').unwrap();
                            if let Ok(w) = w.trim().parse() { a.windows.push((unq(n), w)); }
                        }
                    }
                    _ => {}
                }
            }
        } else if sect == "surfaces" && line.starts_with("- {") {
            let inner = line.trim_start_matches("- {").trim_end_matches('}');
            let g = |k: &str| inner.split(',').filter_map(|p| p.split_once(':')).find(|(n, _)| n.trim() == k).map(|(_, v)| unq(v)).unwrap_or_default();
            t.surfaces.push(Surface { source: g("source"), place: g("place"), how: g("how") });
        }
    }
    t
}

/// Python's round(): half to even.
pub(crate) fn round_even(x: f64) -> i64 {
    let r = x.round();
    if (x - x.trunc()).abs() == 0.5 && (r as i64) % 2 != 0 { (r - x.signum()) as i64 } else { r as i64 }
}

pub(crate) fn fmt(v: f64, dollars: bool) -> String {
    if dollars { format!("${:.2}", v) } else { format!("{}k", round_even(v / 1000.0)) }
}

struct Cfg { window: i64, windows: Vec<(String, i64)> }

/// cfg_for_source: the agent's window and windows replace the defaults (no local override: that is the owner's file).
fn cfg_for(t: &Table, source: &str) -> Cfg {
    let mut c = Cfg { window: WINDOW, windows: Vec::new() };
    if let Some(a) = t.agents.get(source.trim().to_lowercase().as_str()) {
        if let Some(w) = a.window { c.window = w; }
        if !a.windows.is_empty() { c.windows = a.windows.clone(); }
    }
    c
}

fn window_of(model: &str, c: &Cfg) -> i64 {
    if !model.is_empty() {
        if let Some((_, w)) = c.windows.iter().find(|(k, _)| k == model) { return *w; }
        if model.to_lowercase().contains("[1m]") { return 1_000_000; }
        let m = model.to_lowercase();
        let mut ps: Vec<&(String, i64)> = c.windows.iter().collect();
        ps.sort_by(|a, b| b.0.len().cmp(&a.0.len()));
        for (p, w) in ps { if m.starts_with(&p.to_lowercase()) { return *w; } }
    }
    c.window
}

fn ctx_lines(window: i64) -> (i64, i64) {
    if window == 0 { return (CTX_WARN, CTX_ROTATE); }
    // the absolute lines are the defaults here, so the share of the window is what holds
    (round_trunc(window as f64 * WARN_FRAC), round_trunc(window as f64 * ROTATE_FRAC))
}
fn round_trunc(x: f64) -> i64 { x as i64 }

pub(crate) fn surface(t: &Table, source: &str, entrypoint: &str, path: &str) -> (String, String, String, bool) {
    let mut src = source.trim().to_lowercase();
    if src == "claude" || (src.is_empty() && entrypoint.starts_with("claude-desktop")) { src = "claude-code".into(); }
    if src == "generic" && !path.is_empty() {
        let p = path.replace('\\', "/");
        let folder = p.rsplit('/').nth(1).unwrap_or("").to_lowercase();
        if t.agents.contains_key(&folder) { src = folder; }
    }
    let compacts = t.agents.get(&src).map_or(false, |a| a.compacts);
    for s in &t.surfaces {
        if s.source == src && (s.place == "*" || entrypoint.starts_with(&s.place)) {
            return (s.source.clone(), s.place.clone(), s.how.clone(), compacts);
        }
    }
    (src, "*".into(), "advise".into(), compacts)
}

fn rotate_at(t: &Table, source: &str) -> i64 {
    t.agents.get(source.trim().to_lowercase().as_str()).and_then(|a| a.rotate_at).unwrap_or(t.rotate_at)
}

/// -> (level index, reasons). verdict() of rotate.py.
fn verdict(context: i64, usd: f64, window: i64, compact: bool, compactions: i64, hard: i64) -> (usize, Vec<String>) {
    let (cw, cr) = ctx_lines(window);
    let (mut level, mut why) = (0usize, Vec::new());
    for ctx in [true, false] {
        let (value, warn, rot) = if ctx { (context as f64, cw as f64, cr as f64) } else { (usd, USD_WARN, USD_ROTATE) };
        let label = if ctx { "context per call" } else { "session dollars" };
        let share = if ctx && window != 0 && window != WINDOW { format!(" ({}% of the {} window)", round_even(value * 100.0 / window as f64), fmt(window as f64, false)) } else { String::new() };
        let f = |v: f64| fmt(v, !ctx);
        if ctx && hard != 0 && value >= hard as f64 {
            level = level.max(2);
            why.push(format!("{label} {}{share} >= ROTATE {} (the rule for every agent)", f(value), f(hard as f64)));
        } else if ctx && hard != 0 && compact && value >= (hard as f64 * 0.8).trunc() {
            level = level.max(1);
            why.push(format!("{label} {}{share} >= WARN {} (80% of the shared rotate line)", f(value), f((hard as f64 * 0.8).trunc())));
        } else if value >= rot {
            if compact && ctx {
                level = level.max(1);
                why.push(format!("{label} {}{share} >= ROTATE {}, but the session compacts itself (compacted {compactions} time(s)): WARN, not a rotation", f(value), f(rot)));
            } else {
                level = level.max(2);
                why.push(format!("{label} {}{share} >= ROTATE {}", f(value), f(rot)));
            }
        } else if value >= warn {
            level = level.max(1);
            why.push(format!("{label} {}{share} >= WARN {}", f(value), f(warn)));
        }
    }
    (level, why)
}

// ---------- the stop hook's list of what still runs past ROTATE (rotate_stop.HANDOVER_CMD) ----------

fn wordc(c: char) -> bool { c.is_alphanumeric() || c == '_' }

/// `\b` + lead + `\s+` + one of `alts` (each a list of words joined by `\s+`) + `\b`
fn match_cmd(text: &str, lead: &[&str], alts: &[&[&str]]) -> bool {
    let chars: Vec<char> = text.chars().collect();
    let n = chars.len();
    let word = |i: usize, w: &str| -> Option<usize> {
        let wc: Vec<char> = w.chars().collect();
        if i + wc.len() <= n && chars[i..i + wc.len()] == wc[..] { Some(i + wc.len()) } else { None }
    };
    let skip_ws = |mut i: usize| -> Option<usize> { let s = i; while i < n && chars[i].is_whitespace() { i += 1; } if i > s { Some(i) } else { None } };
    // a sequence of words with \s+ between them; the last word needs a word boundary after it
    let seq = |mut i: usize, words: &[&str]| -> Option<usize> {
        for (k, w) in words.iter().enumerate() {
            if k > 0 { i = skip_ws(i)?; }
            i = word(i, w)?;
        }
        if i < n && wordc(chars[i]) && wordc(chars[i - 1]) { None } else { Some(i) }
    };
    for s in 0..n {
        if s > 0 && wordc(chars[s - 1]) && wordc(chars[s]) { continue; }
        if !wordc(chars[s]) { continue; }
        // the lead words end with a plain word: `fieldkit`, `git`, `gh pr`
        let mut i = s;
        let mut ok = true;
        for (k, w) in lead.iter().enumerate() {
            if k > 0 { match skip_ws(i) { Some(j) => i = j, None => { ok = false; break; } } }
            match word(i, w) { Some(j) => i = j, None => { ok = false; break; } }
        }
        if !ok { continue; }
        let Some(j) = skip_ws(i) else { continue };
        if alts.iter().any(|a| seq(j, a).is_some()) { return true; }
    }
    false
}

pub(crate) fn stop_allows(cmd: &str) -> bool {
    match_cmd(cmd, &["fieldkit"], &[&["rotate"], &["ship"], &["task"], &["privacy"], &["testcost"], &["zero"], &["inbox"], &["sessions"], &["sitrep"], &["antigravity", "start-session"]])
        || match_cmd(cmd, &["git"], &[&["status"], &["add"], &["commit"], &["log"], &["diff"], &["show"], &["rev-parse"], &["branch"], &["worktree", "list"]])
        || match_cmd(cmd, &["gh", "pr"], &[&["create"], &["view"], &["checks"]])
}

// ---------- the verbs ----------

fn jstr(s: &str) -> Json { Json::Str(s.to_string()) }

pub fn help() -> &'static str { crate::help::for_cmd("rotate").unwrap_or("ga rotate verdict|window|lines|surface|stop-allow\n") }

pub fn run(args: &[String]) -> Result<u8, Fail> {
    let Some(verb) = args.first().map(String::as_str) else { return Err((2, "rotate verdict|window|lines|surface|stop-allow (ga help rotate)".into())) };
    if verb == "--help" || verb == "-h" || verb == "help" { print!("{}", help()); return Ok(0); }
    if let Some(r) = crate::rotate_w4b::run(verb, &args[1..]) { return r; }
    if let Some(r) = crate::rotate_w4c::run(verb, &args[1..]) { return r; }
    if let Some(r) = crate::rotate_w4d::run(verb, &args[1..]) { return r; }
    if let Some(r) = crate::rotate_w4e::run(verb, &args[1..]) { return r; }
    if let Some(r) = crate::rotate_w4f::run(verb, &args[1..]) { return r; }
    if let Some(r) = crate::rotate_w4g::run(verb, &args[1..]) { return r; }
    if let Some(r) = crate::rotate_w4h::run(verb, &args[1..]) { return r; }
    if let Some(r) = crate::rotate_w4i::run(verb, &args[1..]) { return r; }
    if let Some(r) = crate::rotate_w4j::run(verb, &args[1..]) { return r; }
    if let Some(r) = crate::rotate_w4k::run(verb, &args[1..]) { return r; }
    if let Some(r) = crate::rotate_w4l::run(verb, &args[1..]) { return r; }
    if let Some(r) = crate::rotate_w4m::run(verb, &args[1..]) { return r; }
    if let Some(r) = crate::rotate_w4n::run(verb, &args[1..]) { return r; }
    if let Some(r) = crate::rotate_w4o::run(verb, &args[1..]) { return r; }
    let mut kv: HashMap<&str, String> = HashMap::new();
    let (mut zero, mut no_compact, mut json, mut pos) = (false, false, false, Vec::new());
    let mut i = 1;
    while i < args.len() {
        let a = args[i].as_str();
        match a {
            "--zero" => zero = true,
            "--no-compact" => no_compact = true,
            "--format" => { i += 1; json = args.get(i).map(String::as_str) == Some("json"); }
            "--json" => json = true,
            "--context" | "--usd" | "--usd-at-most" | "--source" | "--model" | "--entrypoint" | "--path" | "--compactions" | "--unpriced" | "--surfaces" => {
                i += 1;
                let v = args.get(i).ok_or((2, format!("{a} needs a value")))?;
                kv.insert(&a[2..], v.clone());
            }
            _ if a.starts_with("--") => return Err((2, format!("rotate {verb}: unknown option {a} (ga help rotate)"))),
            _ => pos.push(a.to_string()),
        }
        i += 1;
    }
    let g = |k: &str| kv.get(k).cloned().unwrap_or_default();
    let table = match kv.get("surfaces") {
        Some(f) => parse_table(&std::fs::read_to_string(f).map_err(|e| (1, format!("{f}: {e}")))?),
        None => parse_table(SURFACES),
    };
    let num = |k: &str| -> Result<f64, Fail> { g(k).parse::<f64>().map_err(|_| (2, format!("--{k} needs a number"))) };
    match verb {
        "stop-allow" => {
            let cmd = pos.join(" ");
            let ok = stop_allows(&cmd);
            println!("{}", if ok { "allowed" } else { "blocked" });
            Ok(if ok { 0 } else { 3 })
        }
        "window" | "lines" => {
            let w = window_of(&g("model"), &cfg_for(&table, &g("source")));
            let (cw, cr) = ctx_lines(w);
            if verb == "window" { println!("{w}"); } else { println!("{cw} {cr}"); }
            Ok(0)
        }
        "surface" => {
            let (s, p, h, c) = surface(&table, &g("source"), &g("entrypoint"), &g("path"));
            println!("{s} {p} {h} {}", if c { "compacts" } else { "no-compact" });
            Ok(0)
        }
        "verdict" => {
            let context = num("context")? as i64;
            let usd = num("usd")?;
            let spend = if kv.contains_key("usd-at-most") { num("usd-at-most")?.max(usd) } else { usd };
            let compactions = g("compactions").parse::<i64>().unwrap_or(0);
            let unpriced = g("unpriced").parse::<i64>().unwrap_or(0);
            let source = g("source");
            let win = window_of(&g("model"), &cfg_for(&table, &source));
            let hard = rotate_at(&table, &source);
            let env_off = NO_COMPACT_ENV.iter().any(|k| std::env::var(k).map_or(false, |v| !matches!(v.trim().to_lowercase().as_str(), "" | "0" | "false" | "no")));
            let (_, _, how, compacts) = surface(&table, &source, &g("entrypoint"), &g("path"));
            let src_is_claude = { let s = source.trim().to_lowercase(); s == "claude-code" || s == "claude" || (s.is_empty() && g("entrypoint").starts_with("claude-desktop")) };
            let compactable = if no_compact { false } else if src_is_claude { !env_off } else { compacts };
            let (mut lv, mut why) = verdict(context, spend, win, compactable, compactions, hard);
            let over_hard = hard != 0 && context >= hard;
            let mut level = LEVELS[lv].to_string();
            if how == "in-place" && lv != 0 && !over_hard {
                lv = 1; level = "WARN".into();
                why.push("the conversation is summarized in this window and the work goes on there".into());
            }
            if lv != 0 && zero {
                level = "COMPACT".into();
                why = why.iter().map(|w| w.replace(">= ROTATE", "over the line").replace(">= WARN", "over the line").replace(": WARN, not a rotation", "")).collect();
                why.push("this session holds the Zero seat: compact, never rotate".into());
            }
            if unpriced > 0 { why.push(format!("{unpriced} call(s) on models with no published price: counted at most ${spend:.2}, not ${usd:.2}")); }
            if json {
                let o = Json::Obj(vec![
                    ("level".into(), jstr(&level)),
                    ("why".into(), Json::Arr(why.iter().map(|w| jstr(w)).collect())),
                    ("window".into(), Json::Num(win as f64)),
                    ("compactable".into(), Json::Bool(compactable)),
                ]);
                println!("{}", o.dump());
            } else {
                println!("{level}");
                for w in &why { println!("  {w}"); }
            }
            Ok(match level.as_str() { "OK" => 0, "WARN" | "COMPACT" => 1, _ => 2 })
        }
        v => Err((2, format!("rotate {v}: use verdict, window, lines, surface or stop-allow (ga help rotate)"))),
    }
}
