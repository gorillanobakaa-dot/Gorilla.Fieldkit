//! G17.29 wave 2c: the counters and lists of `fk metrics`, `fk refusals` and `fk kpi`, moved from fieldkit/metrics.py,
//! fieldkit/refusals.py and fieldkit/github/kpi.py. No AI model, no network, no machine path: every folder is named on the
//! command line or by an environment variable. The old Python readers stay (owner order); tests/test_session_parity_w2c.py
//! runs both on fixture logs and compares them field by field. What stays in Python, and why, is in parity.yaml.
//!   metrics transcripts DIR | rotations FILE | report --transcripts DIR [--handovers FILE]   [--since D] [--until D] [--json]
//!   refusals list|hook [--state DIR] [--policy FILE] [--json]
//!   kpi [--line|--json] [--state DIR] | kpi judge --facts F --config F [--state F] --now N --absolute N --working N

use crate::json::{self, Json};
use std::collections::{BTreeSet, HashMap, HashSet};
use std::fs;
use std::path::{Path, PathBuf};
use std::time::UNIX_EPOCH;

type Fail = (u8, String);

pub const HELP: &str = "ga metrics|refusals|kpi   (G17.29 wave 2c: the reading half of fk metrics, fk refusals, fk kpi)
  privilege: none   network: none   exit: 0 | 1 | 2 bad usage | 3 an alarm (kpi) / a finding
  metrics transcripts DIR [--since D] [--until D] [--tz-minutes N] [--json]   sessions, tokens, tool calls of Claude Code transcripts
  metrics rotations FILE [--since D] [--until D]                        session handovers in handovers.jsonl
  metrics report --transcripts DIR [--handovers FILE] [--since D] [--until D]   the long-horizon lines these two can read
  refusals list [--state DIR] [--policy FILE] [--json]                  every refusal reason, how often, whether its defect row is open
  refusals hook [--state DIR] [--policy FILE]                           the room hook's line; empty when none is open
  refusals lost [--state DIR] [--policy FILE]                           JSON: minutes lost per refusal reason (an estimate), most first
  kpi [--line | --json] [--state DIR] [--tz-minutes N]                  the table (or line) from the last saved pass; exit 3 on an alarm
  metrics net-part --entries FILE --net FILE [--since D] [--until D]    the net log of a window: first, last, Zero changes, stations
  metrics tasks-part --ledger FILE [--since D] [--until D]              the task ledger of a window: total, by device, by status
  refusals blocking --hash H --tasks FILE [--state DIR] [--policy FILE]  the open defect that blocks a brief (JSON, or null)
  kpi sitrep [--state DIR] [--traffic-dir DIR] [--now N]                the sitrep line from the last pass (the KPIs, the finding id, the traffic)
  kpi judge --facts FILE --config FILE [--state FILE] --now N --absolute N --working N   judge facts into the nine KPIs (pure)
  Dates: YYYY-MM-DD or an ISO time; a time with no zone is read as UTC (--tz-minutes N shifts it to a local zone).
  --offline is accepted and means what it always means here: Rust never calls GitHub.
  Still Python (parity.yaml says why): the net log, task ledger, money and GitHub parts of metrics; record, close and sync of
  refusals; the GitHub readers and the saved pass of kpi (--compute, --traffic).
EXAMPLES
  Windows:  ga metrics transcripts \"C:\\Users\\me\\.claude\\projects\" --since 2026-12-01
  POSIX:    ga refusals list --state ./state
  JSON:     ga kpi --json --state ./state/kpi
NEXT: fk metrics, fk refusals list, fk kpi
";

// ---------- small things ----------

pub(crate) fn ob(v: Vec<(&str, Json)>) -> Json { Json::Obj(v.into_iter().map(|(k, x)| (k.to_string(), x)).collect()) }
pub(crate) fn n(x: f64) -> Json { Json::Num(x) }
pub(crate) fn st(x: &str) -> Json { Json::Str(x.to_string()) }

/// Python's repr of a number as f"{x}" does for the ints and the plain floats these files hold.
pub(crate) fn numstr(v: &Json) -> String {
    match v {
        Json::Num(x) => if x.fract() == 0.0 && x.abs() < 1e15 { format!("{}", *x as i64) } else { format!("{}", x) },
        Json::Str(s) => s.clone(),
        Json::Null => "None".into(),
        Json::Bool(b) => if *b { "True".into() } else { "False".into() },
        _ => String::new(),
    }
}

/// Python's round(): half to even, to an integer.
fn pyround(x: f64) -> i64 {
    let f = x.floor();
    let d = x - f;
    let fi = f as i64;
    if d > 0.5 { fi + 1 } else if d < 0.5 { fi } else if fi % 2 == 0 { fi } else { fi + 1 }
}

/// f"{x:,}" for an integer.
fn commas(x: i64) -> String {
    let s = x.abs().to_string();
    let mut out = String::new();
    for (i, c) in s.chars().enumerate() {
        if i > 0 && (s.len() - i) % 3 == 0 { out.push(','); }
        out.push(c);
    }
    if x < 0 { format!("-{}", out) } else { out }
}

/// json.dumps: ensure_ascii, `indent` None = one line with ", " and ": ", Some(k) = k spaces and "," at line ends.
pub(crate) fn pydump(v: &Json, indent: Option<usize>) -> String {
    let mut s = String::new();
    pyw(v, &mut s, indent, 0);
    s
}

fn pyq(s: &mut String, x: &str) {
    s.push('"');
    for c in x.chars() {
        match c {
            '"' => s.push_str("\\\""),
            '\\' => s.push_str("\\\\"),
            '\n' => s.push_str("\\n"),
            '\r' => s.push_str("\\r"),
            '\t' => s.push_str("\\t"),
            '\u{8}' => s.push_str("\\b"),
            '\u{c}' => s.push_str("\\f"),
            c if (c as u32) < 0x20 => s.push_str(&format!("\\u{:04x}", c as u32)),
            c if (c as u32) < 0x80 => s.push(c),
            c => {
                let mut b = [0u16; 2];
                for u in c.encode_utf16(&mut b) { s.push_str(&format!("\\u{:04x}", u)); }
            }
        }
    }
    s.push('"');
}

fn pyw(v: &Json, s: &mut String, ind: Option<usize>, lvl: usize) {
    let (open_nl, sep) = match ind {
        Some(i) => (format!("\n{}", " ".repeat(i * (lvl + 1))), format!(",\n{}", " ".repeat(i * (lvl + 1)))),
        None => (String::new(), ", ".to_string()),
    };
    let close_nl = match ind { Some(i) => format!("\n{}", " ".repeat(i * lvl)), None => String::new() };
    match v {
        Json::Null => s.push_str("null"),
        Json::Bool(b) => s.push_str(if *b { "true" } else { "false" }),
        Json::Num(_) => s.push_str(&numstr(v)),
        Json::Str(x) => pyq(s, x),
        Json::Arr(a) => {
            if a.is_empty() { s.push_str("[]"); return; }
            s.push('[');
            s.push_str(&open_nl);
            for (i, x) in a.iter().enumerate() {
                if i > 0 { s.push_str(&sep); }
                pyw(x, s, ind, lvl + 1);
            }
            s.push_str(&close_nl);
            s.push(']');
        }
        Json::Obj(m) => {
            if m.is_empty() { s.push_str("{}"); return; }
            s.push('{');
            s.push_str(&open_nl);
            for (i, (k, x)) in m.iter().enumerate() {
                if i > 0 { s.push_str(&sep); }
                pyq(s, k);
                s.push_str(": ");
                pyw(x, s, ind, lvl + 1);
            }
            s.push_str(&close_nl);
            s.push('}');
        }
    }
}

pub(crate) fn read_text(p: &Path) -> Option<String> {
    fs::read(p).ok().map(|b| String::from_utf8_lossy(&b).into_owned())
}

// ---------- dates (std only: days from civil, as datetime.fromisoformat reads them) ----------

pub(crate) fn days_from_civil(y: i64, m: i64, d: i64) -> i64 {
    let y = if m <= 2 { y - 1 } else { y };
    let era = if y >= 0 { y } else { y - 399 } / 400;
    let yoe = y - era * 400;
    let doy = (153 * (if m > 2 { m - 3 } else { m + 9 }) + 2) / 5 + d - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    era * 146097 + doe - 719468
}

pub(crate) fn civil_from_days(z: i64) -> (i64, i64, i64) {
    let z = z + 719468;
    let era = if z >= 0 { z } else { z - 146096 } / 146097;
    let doe = z - era * 146097;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    (if m <= 2 { y + 1 } else { y }, m, d)
}

fn dim(y: i64, m: i64) -> i64 {
    match m { 1 | 3 | 5 | 7 | 8 | 10 | 12 => 31, 4 | 6 | 9 | 11 => 30, _ => if (y % 4 == 0 && y % 100 != 0) || y % 400 == 0 { 29 } else { 28 } }
}

/// An ISO stamp or 'YYYY-MM-DD HH:MM[:SS]' -> microseconds since the epoch (UTC), or None. No zone = `tz` minutes east of UTC.
pub fn parse_dt(s: &str, tz: i64) -> Option<i64> {
    let s = s.replace('Z', "+00:00");
    let b: Vec<char> = s.chars().collect();
    let num = |a: usize, z: usize| -> Option<i64> {
        if z > b.len() || b[a..z].iter().any(|c| !c.is_ascii_digit()) { return None; }
        b[a..z].iter().collect::<String>().parse().ok()
    };
    if b.len() < 10 || b[4] != '-' || b[7] != '-' { return None; }
    let (y, mo, d) = (num(0, 4)?, num(5, 7)?, num(8, 10)?);
    if !(1..=12).contains(&mo) || d < 1 || d > dim(y, mo) || y < 1 { return None; }
    let (mut h, mut mi, mut se, mut us) = (0i64, 0i64, 0i64, 0i64);
    let mut off: Option<i64> = None;
    if b.len() > 10 {
        let mut i = 11;
        h = num(i, i + 2)?;
        i += 2;
        if i < b.len() && b[i] == ':' { mi = num(i + 1, i + 3)?; i += 3;
            if i < b.len() && b[i] == ':' { se = num(i + 1, i + 3)?; i += 3;
                if i < b.len() && (b[i] == '.' || b[i] == ',') {
                    let mut j = i + 1;
                    while j < b.len() && b[j].is_ascii_digit() { j += 1; }
                    if j == i + 1 { return None; }
                    let mut f: String = b[i + 1..j].iter().take(6).collect();
                    while f.len() < 6 { f.push('0'); }
                    us = f.parse().ok()?;
                    i = j;
                }
            }
        }
        if i < b.len() {
            let sign = match b[i] { '+' => 1, '-' => -1, _ => return None };
            let (oh, om) = match b.len() - i - 1 {
                2 => (num(i + 1, i + 3)?, 0),
                4 => (num(i + 1, i + 3)?, num(i + 3, i + 5)?),
                5 if b[i + 3] == ':' => (num(i + 1, i + 3)?, num(i + 4, i + 6)?),
                _ => return None,
            };
            off = Some(sign * (oh * 60 + om));
        }
        if h > 23 || mi > 59 || se > 59 { return None; }
    }
    let secs = days_from_civil(y, mo, d) * 86400 + h * 3600 + mi * 60 + se - off.unwrap_or(tz) * 60;
    Some(secs * 1_000_000 + us)
}

fn local_day(us: i64, tz: i64) -> i64 { (us.div_euclid(1_000_000) + tz * 60).div_euclid(86400) }
fn day_text(z: i64) -> String { let (y, m, d) = civil_from_days(z); format!("{:04}-{:02}-{:02}", y, m, d) }

// ---------- options ----------

#[derive(Default)]
struct Opt { since: Option<String>, until: Option<String>, transcripts: Option<PathBuf>, handovers: Option<PathBuf>, state: Option<PathBuf>,
    policy: Option<PathBuf>, facts: Option<PathBuf>, config: Option<PathBuf>, now: Option<f64>, absolute: i64, working: i64, tz: i64,
    json: bool, line: bool, pos: Vec<String> }

fn opts(args: &[String]) -> Result<Opt, Fail> {
    let mut p = Opt::default();
    let mut i = 0;
    while i < args.len() {
        let a = args[i].as_str();
        let mut val = |name: &str| -> Result<String, Fail> { i += 1; args.get(i).cloned().ok_or((2, format!("{} needs a value", name))) };
        match a {
            "--since" => p.since = Some(val(a)?),
            "--until" => p.until = Some(val(a)?),
            "--transcripts" => p.transcripts = Some(PathBuf::from(val(a)?)),
            "--handovers" => p.handovers = Some(PathBuf::from(val(a)?)),
            "--state" => p.state = Some(PathBuf::from(val(a)?)),
            "--policy" => p.policy = Some(PathBuf::from(val(a)?)),
            "--facts" => p.facts = Some(PathBuf::from(val(a)?)),
            "--config" => p.config = Some(PathBuf::from(val(a)?)),
            "--now" => p.now = Some(val(a)?.parse().map_err(|_| (2, "--now needs a number".to_string()))?),
            "--absolute" => p.absolute = val(a)?.parse().map_err(|_| (2, "--absolute needs a number".to_string()))?,
            "--working" => p.working = val(a)?.parse().map_err(|_| (2, "--working needs a number".to_string()))?,
            "--tz-minutes" => p.tz = val(a)?.parse().map_err(|_| (2, "--tz-minutes needs a number".to_string()))?,
            "--json" => p.json = true,
            "--format" => p.json = val(a)? == "json",
            "--line" => p.line = true,
            "--offline" => {}
            "--compute" | "--traffic" | "--command" | "--test" => return Err((2, format!("{} is not in the Rust reader (Python only: see parity.yaml)", a))),
            _ => p.pos.push(args[i].clone()),
        }
        i += 1;
    }
    Ok(p)
}

pub fn run(args: &[String]) -> Result<u8, Fail> {
    let mut a: Vec<String> = args.to_vec();
    if matches!(a.first().map(String::as_str), Some("help" | "-h" | "--help")) { print!("{}", HELP); return Ok(0); }
    if a.iter().any(|x| x == "-h" || x == "--help") { print!("{}", HELP); return Ok(0); }
    if let Some(r) = crate::counters_w2d::try_run(&a) { return r; } // the last readers of wave 2 (counters_w2d.rs)
    let cmd = a.remove(0);
    let o = opts(&a)?;
    match cmd.as_str() {
        "metrics" => metrics(&o),
        "refusals" => refusals(&o),
        "kpi" => kpi(&o),
        _ => Err((2, format!("unknown command {}", cmd))),
    }
}

// ================= metrics =================

const REFUSAL_MARKS: [&str; 3] = ["PreToolUse:", "hook error", "permissionDecision"];
const DECLINED_MARKS: [&str; 3] = ["doesn't want to proceed", "user rejected", "The user denied"];

fn jtext(v: &Json) -> String {
    match v {
        Json::Str(s) => s.clone(),
        Json::Arr(a) => a.iter().map(jtext).collect::<Vec<_>>().join(" "),
        Json::Obj(_) => {
            let t = v.get("text");
            let t = if matches!(t, Json::Null) || t.s().is_empty() && !matches!(t, Json::Str(_)) { v.get("content") } else if t.s().is_empty() { v.get("content") } else { t };
            jtext(t)
        }
        _ => String::new(),
    }
}

fn canon(v: &Json) -> String {
    match v {
        Json::Obj(m) => {
            let mut k: Vec<&(String, Json)> = m.iter().collect();
            k.sort_by(|a, b| a.0.cmp(&b.0));
            Json::Obj(k.into_iter().map(|(a, b)| (a.clone(), Json::Str(canon(b)))).collect()).dump()
        }
        Json::Arr(a) => format!("[{}]", a.iter().map(canon).collect::<Vec<_>>().join(",")),
        _ => v.dump(),
    }
}

#[derive(Default, Clone)]
struct Tr { lines: i64, first: Option<i64>, last: Option<i64>, input: i64, cache_write: i64, cache_read: i64, output: i64, api_calls: i64,
    executed: i64, refused: i64, declined: i64, errors: i64, repeated: i64 }

pub(crate) fn inside(d: Option<i64>, since: i64, until: i64) -> bool { matches!(d, Some(x) if since <= x && x < until) }

fn tok(u: &Json, k: &str) -> i64 { u.get(k).num().map(|x| x as i64).unwrap_or(0) }

fn read_transcript(p: &Path, since: i64, until: i64, tz: i64) -> Tr {
    let mut r = Tr::default();
    let Some(text) = read_text(p) else { return r };
    let (mut seen, mut prev, mut stamp): (HashSet<Option<String>>, Option<(String, String)>, Option<i64>) = (HashSet::new(), None, None);
    for line in text.split('\n') {
        let Ok(d) = json::parse(line) else { continue };
        if !matches!(d, Json::Obj(_)) { continue; }
        if let Some(t) = d.get("timestamp").str().and_then(|s| parse_dt(s, tz)) { stamp = Some(t); }
        if !inside(stamp, since, until) { continue; }
        r.lines += 1;
        if r.first.is_none() { r.first = stamp; }
        r.last = stamp;
        let msg = d.get("message");
        let content: &[Json] = msg.get("content").arr();
        match d.get("type").s() {
            "assistant" => {
                for c in content {
                    if matches!(c, Json::Obj(_)) && c.get("type").s() == "tool_use" {
                        r.executed += 1;
                        let key = (c.get("name").dump(), canon(c.get("input")));
                        if prev.as_ref() == Some(&key) { r.repeated += 1; }
                        prev = Some(key);
                    }
                }
                let u = msg.get("usage");
                let truthy = match u { Json::Null => false, Json::Obj(m) => !m.is_empty(), _ => true };
                if truthy {
                    let mid = msg.get("id").str().map(|s| s.to_string());
                    if seen.insert(mid) {
                        r.api_calls += 1;
                        r.input += tok(u, "input_tokens");
                        r.cache_write += tok(u, "cache_creation_input_tokens");
                        r.cache_read += tok(u, "cache_read_input_tokens");
                        r.output += tok(u, "output_tokens");
                    }
                }
            }
            "user" => {
                for c in content {
                    if matches!(c, Json::Obj(_)) && c.get("type").s() == "tool_result" && matches!(c.get("is_error"), Json::Bool(true)) {
                        let t = jtext(c.get("content"));
                        if REFUSAL_MARKS.iter().any(|m| t.contains(m)) { r.refused += 1; }
                        else if DECLINED_MARKS.iter().any(|m| t.contains(m)) { r.declined += 1; }
                        else { r.errors += 1; }
                    }
                }
            }
            _ => {}
        }
    }
    r
}

fn subdirs(p: &Path) -> Vec<PathBuf> {
    let mut v: Vec<PathBuf> = fs::read_dir(p).map(|d| d.flatten().map(|e| e.path()).filter(|x| x.is_dir()).collect()).unwrap_or_default();
    v.sort();
    v
}

fn jsonl_in(p: &Path) -> Vec<PathBuf> {
    let mut v: Vec<PathBuf> = fs::read_dir(p).map(|d| d.flatten().map(|e| e.path()).filter(|x| x.is_file() && x.extension().map_or(false, |e| e == "jsonl")).collect()).unwrap_or_default();
    v.sort();
    v
}

fn transcript_files(root: &Path) -> (Vec<PathBuf>, Vec<PathBuf>) {
    let (mut mains, mut subs) = (vec![], vec![]);
    for d in subdirs(root) {
        mains.extend(jsonl_in(&d));
        for d2 in subdirs(&d) { subs.extend(jsonl_in(&d2.join("subagents"))); }
    }
    (mains, subs)
}

struct Tot { sessions: i64, subagents: i64, active_days: BTreeSet<i64>, sum: Tr }

fn transcripts(root: &Path, since: i64, until: i64, tz: i64) -> Tot {
    let (mains, subs) = transcript_files(root);
    let mut t = Tot { sessions: 0, subagents: 0, active_days: BTreeSet::new(), sum: Tr::default() };
    for (kind, files) in [(0, mains), (1, subs)] {
        for p in files {
            let Ok(md) = fs::metadata(&p) else { continue };
            let m = md.modified().ok().and_then(|x| x.duration_since(UNIX_EPOCH).ok()).map(|d| d.as_micros() as i64).unwrap_or(0);
            if m < since { continue; }
            let r = read_transcript(&p, since, until, tz);
            if r.lines == 0 { continue; }
            if kind == 0 { t.sessions += 1 } else { t.subagents += 1 }
            let s = &mut t.sum;
            s.input += r.input; s.cache_write += r.cache_write; s.cache_read += r.cache_read; s.output += r.output; s.api_calls += r.api_calls;
            s.executed += r.executed; s.refused += r.refused; s.declined += r.declined; s.errors += r.errors; s.repeated += r.repeated;
            let (a, b) = (local_day(r.first.unwrap_or(0), tz), local_day(r.last.unwrap_or(0), tz));
            for d in a..=b { t.active_days.insert(d); }
        }
    }
    t
}

fn tot_json(t: &Tot) -> Json {
    let s = &t.sum;
    ob(vec![("sessions", n(t.sessions as f64)), ("subagents", n(t.subagents as f64)),
        ("active_days", Json::Arr(t.active_days.iter().map(|d| Json::Str(day_text(*d))).collect())),
        ("input", n(s.input as f64)), ("cache_write", n(s.cache_write as f64)), ("cache_read", n(s.cache_read as f64)),
        ("output", n(s.output as f64)), ("api_calls", n(s.api_calls as f64)), ("executed", n(s.executed as f64)),
        ("refused", n(s.refused as f64)), ("declined", n(s.declined as f64)), ("errors", n(s.errors as f64)), ("repeated", n(s.repeated as f64))])
}

fn rotations(path: &Path, since: i64, until: i64, tz: i64) -> Option<i64> {
    let text = read_text(path)?;
    let mut c = 0;
    for line in text.lines() {
        if let Ok(j) = json::parse(line) {
            if matches!(j, Json::Obj(_)) && inside(j.get("at").str().and_then(|s| parse_dt(s, tz)), since, until) { c += 1; }
        }
    }
    Some(c)
}

fn window(o: &Opt) -> Result<(i64, i64), Fail> {
    let one = |v: &Option<String>, name: &str| -> Result<Option<i64>, Fail> {
        match v { None => Ok(None), Some(s) => parse_dt(s, o.tz).map(Some).ok_or((2, format!("{}: use YYYY-MM-DD or an ISO time", name))) }
    };
    let (s, u) = (one(&o.since, "--since")?, one(&o.until, "--until")?);
    let now = std::time::SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_micros() as i64).unwrap_or(0);
    let (s, u) = (s.unwrap_or(0), u.unwrap_or(now));
    if o.since.is_some() && o.until.is_some() && u <= s { return Err((2, "--until must be after --since".into())); }
    Ok((s, u))
}

fn nn(x: Option<i64>) -> String { x.map_or("-".to_string(), commas) }

fn metrics(o: &Opt) -> Result<u8, Fail> {
    let verb = o.pos.first().map(String::as_str).unwrap_or("report");
    let (since, until) = window(o)?;
    match verb {
        "transcripts" | "report" => {
            let root = o.pos.get(1).map(PathBuf::from).or(o.transcripts.clone()).ok_or((2, "metrics transcripts DIR".to_string()))?;
            let t = transcripts(&root, since, until, o.tz);
            let rot = o.handovers.as_ref().map(|p| rotations(p, since, until, o.tz));
            if o.json {
                let mut j = vec![("transcripts", tot_json(&t))];
                if let Some(r) = rot { j.push(("rotations", r.map_or(Json::Null, |x| n(x as f64)))); }
                println!("{}", pydump(&ob(j), Some(1)));
                return Ok(0);
            }
            let s = &t.sum;
            if let Some(r) = rot { println!("  rotations   {} session handover(s)   [state/rotate/handovers.jsonl]", nn(r)); }
            println!("  sessions    {} Claude Code session(s) + {} subagent(s) on this machine   [transcripts]", nn(Some(t.sessions)), nn(Some(t.subagents)));
            println!("  tokens      {} API calls; in {}, cache write {}, cache read {}, out {}   [transcripts]", nn(Some(s.api_calls)), nn(Some(s.input)),
                nn(Some(s.cache_write)), nn(Some(s.cache_read)), nn(Some(s.output)));
            println!("  tool calls  executed {}, refused by a hook {}, declined by a person {}, errors {}, repeated {}   [transcripts]",
                nn(Some(s.executed)), nn(Some(s.refused)), nn(Some(s.declined)), nn(Some(s.errors)), nn(Some(s.repeated)));
            println!("NEXT: fieldkit metrics --json for the numbers; the net log, task ledger, money and GitHub parts: fieldkit metrics (Python)");
            Ok(0)
        }
        "rotations" => {
            let p = o.pos.get(1).map(PathBuf::from).or(o.handovers.clone()).ok_or((2, "metrics rotations FILE".to_string()))?;
            let r = rotations(&p, since, until, o.tz);
            if o.json { println!("{}", r.map_or("null".to_string(), |x| x.to_string())); } else { println!("{}", nn(r)); }
            Ok(0)
        }
        v => Err((2, format!("metrics {}: use transcripts, rotations or report", v))),
    }
}

// ================= refusals =================

/// A small regex for refusals_policy.yaml: literals, \d \w \s \b, escapes, ., ^ $, and {n} {n,m} * + ? after one atom.
#[derive(Clone, Debug)]
enum Atom { Lit(char), Digit, Word, Space, Any, Class(Vec<(char, char)>, bool) }
#[derive(Clone, Debug)]
enum Tk { Bound, Start, End, Rep(Atom, usize, usize) }

fn compile(p: &str) -> Option<Vec<Tk>> {
    let c: Vec<char> = p.to_lowercase().chars().collect();
    let mut out: Vec<Tk> = vec![];
    let mut i = 0;
    while i < c.len() {
        let a = match c[i] {
            '^' => { out.push(Tk::Start); i += 1; continue; }
            '$' => { out.push(Tk::End); i += 1; continue; }
            '\\' => {
                i += 1;
                match *c.get(i)? { 'b' => { out.push(Tk::Bound); i += 1; continue; } 'd' => Atom::Digit, 'w' => Atom::Word, 's' => Atom::Space, x => Atom::Lit(x) }
            }
            '.' => Atom::Any,
            '[' => {
                let mut j = i + 1;
                let neg = c.get(j) == Some(&'^');
                if neg { j += 1; }
                let mut set: Vec<(char, char)> = vec![];
                loop {
                    let mut ch = *c.get(j)?;
                    if ch == ']' && !set.is_empty() { break; }
                    if ch == '\\' { j += 1; ch = *c.get(j)?; }
                    if c.get(j + 1) == Some(&'-') && c.get(j + 2).map_or(false, |x| *x != ']') { set.push((ch, c[j + 2])); j += 3; } else { set.push((ch, ch)); j += 1; }
                }
                i = j;
                Atom::Class(set, neg)
            }
            '(' | ')' | ']' | '|' | '*' | '+' | '?' | '{' => return None,
            x => Atom::Lit(x),
        };
        i += 1;
        let (mut lo, mut hi) = (1usize, 1usize);
        match c.get(i) {
            Some('*') => { lo = 0; hi = usize::MAX; i += 1; }
            Some('+') => { hi = usize::MAX; i += 1; }
            Some('?') => { lo = 0; i += 1; }
            Some('{') => {
                let end = c[i..].iter().position(|x| *x == '}')? + i;
                let body: String = c[i + 1..end].iter().collect();
                let (a1, b1) = match body.split_once(',') { Some((x, y)) => (x.to_string(), if y.is_empty() { None } else { Some(y.to_string()) }), None => (body.clone(), Some(body.clone())) };
                lo = a1.parse().ok()?;
                hi = match b1 { Some(y) => y.parse().ok()?, None => usize::MAX };
                i = end + 1;
            }
            _ => {}
        }
        out.push(Tk::Rep(a, lo, hi));
    }
    Some(out)
}

fn is_word(c: char) -> bool { c.is_alphanumeric() || c == '_' }

fn atom_ok(a: &Atom, c: char) -> bool {
    match a { Atom::Lit(x) => *x == c, Atom::Digit => c.is_ascii_digit(), Atom::Word => is_word(c), Atom::Space => c.is_whitespace(), Atom::Any => c != '\n', Atom::Class(set, neg) => set.iter().any(|(a, b)| *a <= c && c <= *b) != *neg }
}

fn here(t: &[Tk], ti: usize, s: &[char], pos: usize) -> bool {
    let Some(k) = t.get(ti) else { return true };
    match k {
        Tk::Start => pos == 0 && here(t, ti + 1, s, pos),
        Tk::End => (pos == s.len() || (pos + 1 == s.len() && s[pos] == '\n')) && here(t, ti + 1, s, pos),
        Tk::Bound => {
            let l = pos > 0 && is_word(s[pos - 1]);
            let r = pos < s.len() && is_word(s[pos]);
            l != r && here(t, ti + 1, s, pos)
        }
        Tk::Rep(a, lo, hi) => {
            let mut m = 0;
            while m < *hi && pos + m < s.len() && atom_ok(a, s[pos + m]) { m += 1; }
            if m < *lo { return false; }
            (*lo..=m).rev().any(|k| here(t, ti + 1, s, pos + k))
        }
    }
}

fn search(p: &str, text: &str) -> bool {
    let Some(t) = compile(p) else { return false };
    let s: Vec<char> = text.to_lowercase().chars().collect();
    (0..=s.len()).any(|i| here(&t, 0, &s, i))
}

fn fixtures(policy: &Option<PathBuf>) -> Vec<String> {
    let p = policy.clone().or_else(|| std::env::var_os("FIELDKIT_REFUSALS_POLICY").map(PathBuf::from)).unwrap_or_else(|| PathBuf::from("fieldkit/refusals_policy.yaml"));
    let Some(t) = read_text(&p) else { return vec![] };
    match crate::yaml::parse(&t) { Ok(j) => j.get("fixtures").arr().iter().filter_map(|x| x.str().map(String::from)).collect(), Err(_) => vec![] }
}

fn squeeze(t: &str) -> String { t.split_whitespace().collect::<Vec<_>>().join(" ") }

fn is_fixture(text: &Json, fx: &[String]) -> bool {
    let t = squeeze(text.s());
    !t.is_empty() && fx.iter().any(|p| search(p, &t))
}

fn state_dir(o: &Opt) -> PathBuf {
    o.state.clone().or_else(|| std::env::var_os("FIELDKIT_REFUSALS_DIR").map(PathBuf::from)).unwrap_or_else(|| PathBuf::from("state"))
}

fn ledger_rows(dir: &Path) -> Vec<Json> {
    let Some(t) = read_text(&dir.join("refusals.jsonl")) else { return vec![] };
    t.lines().filter_map(|l| json::parse(l).ok()).collect()
}

/// time.mktime(strptime(t, "%Y-%m-%dT%H:%M:%S")) in seconds (the zone cancels in the differences used).
fn stamp_secs(s: &str) -> Option<i64> {
    let b = s.as_bytes();
    if b.len() != 19 || b[10] != b'T' { return None; }
    let u = parse_dt(s, 0)?;
    Some(u / 1_000_000)
}

fn shown(dir: &Path, fx: &[String]) -> Vec<Json> {
    let mut rows = ledger_rows(dir);
    rows.sort_by(|a, b| a.get("t").s().cmp(b.get("t").s()));
    let (mut last, mut out): (HashMap<String, Option<i64>>, Vec<Json>) = (HashMap::new(), vec![]);
    for r in rows {
        if is_fixture(r.get("text"), fx) { continue; }
        let t = stamp_secs(r.get("t").s());
        let k = r.get("key").dump();
        let prev = last.get(&k).cloned().flatten();
        last.insert(k, t);
        if let (Some(t), Some(p)) = (t, prev) { if 0 <= t - p && t - p < 600 { continue; } }
        out.push(r);
    }
    out
}

struct Entry { key: Json, tool: Json, count: i64, last: String, machines: Vec<String>, row_open: bool, defect: String, test: String }

fn summary(dir: &Path, fx: &[String]) -> Vec<Entry> {
    let mut by: Vec<(String, Entry)> = vec![];
    for r in shown(dir, fx) {
        let k = r.get("key").dump();
        let at = match by.iter().position(|(x, _)| *x == k) { Some(i) => i, None => {
            by.push((k, Entry { key: r.get("key").clone(), tool: r.get("tool").clone(), count: 0, last: String::new(), machines: vec![], row_open: false, defect: String::new(), test: String::new() }));
            by.len() - 1 } };
        let e = &mut by[at].1;
        e.count += 1;
        e.last = r.get("text").s().to_string();
        let m = match r.get("machine") { Json::Str(s) if !s.is_empty() => s.clone(), _ => "?".to_string() };
        if !e.machines.contains(&m) { e.machines.push(m); }
    }
    let body = read_text(&dir.join("coordination").join("ZERO-OPEN-PROBLEMS.md")).unwrap_or_default();
    let dfx = read_text(&dir.join("refusal-defects.json")).and_then(|t| json::parse(&t).ok()).unwrap_or(Json::Null);
    let mut out: Vec<Entry> = by.into_iter().map(|(_, e)| e).collect();
    for e in out.iter_mut() {
        let mark = format!("repeated refusal: {} (", e.key.s());
        e.row_open = body.split('\n').any(|x| x.contains(&mark) && x.contains("| OPEN |"));
        let d = dfx.get(e.key.s());
        e.defect = d.get("status").str().unwrap_or("-").to_string();
        e.test = d.get("test").str().unwrap_or("").to_string();
    }
    out.sort_by(|a, b| b.count.cmp(&a.count));
    out
}

fn refusals(o: &Opt) -> Result<u8, Fail> {
    let verb = o.pos.first().map(String::as_str).unwrap_or("list");
    let dir = state_dir(o);
    let fx = fixtures(&o.policy);
    let s = summary(&dir, &fx);
    let open = s.iter().filter(|e| e.row_open).count();
    match verb {
        "hook" => {
            if open > 0 { println!("{} repeated refusals open - fieldkit refusals list", open); }
            Ok(0)
        }
        "lost" => { print!("{}", lost(&dir, o)); Ok(0) }
        "list" => {
            if o.json {
                let j = Json::Arr(s.iter().map(|e| o_e(e)).collect());
                println!("{}", pydump(&j, Some(1)));
                return Ok(0);
            }
            for e in &s {
                println!("{:>3}x {}{:6} {:10} {}{}", e.count, if e.row_open { "OPEN " } else { "     " }, e.defect, e.machines.join(","), e.key.s(),
                    if e.test.is_empty() { String::new() } else { format!("  [test {}]", e.test) });
            }
            if s.is_empty() { println!("no refusals recorded"); }
            println!("NEXT: {}", if open > 0 { "triage each OPEN defect; close it with `fieldkit refusals close KEY --test FILE::TEST` (a false positive needs a test proving the read passes)" } else { "nothing open" });
            Ok(0)
        }
        v => Err((2, format!("refusals {}: use list, hook or lost (record, close, sync stay in Python)", v))),
    }
}

fn o_e(e: &Entry) -> Json {
    ob(vec![("key", e.key.clone()), ("tool", e.tool.clone()), ("count", n(e.count as f64)), ("last", st(&e.last)),
        ("machines", Json::Arr(e.machines.iter().map(|m| st(m)).collect())), ("row_open", Json::Bool(e.row_open)),
        ("defect", st(&e.defect)), ("test", st(&e.test))])
}

// ================= kpi =================

fn kpi_dir(o: &Opt) -> PathBuf {
    o.state.clone().or_else(|| std::env::var_os("FIELDKIT_KPI_DIR").map(PathBuf::from)).unwrap_or_else(|| PathBuf::from("state").join("kpi"))
}

pub(crate) fn q(v: &Json) -> String { if v.is_null() { "?".into() } else { numstr(v) } }

pub(crate) fn kline(res: &Json) -> String {
    format!("merges today {} / {} · machines {}/{} · main red {} min · top blocker: {}", q(res.get("merged_today")), numstr(res.get("goal")),
        q(res.get("busy")), numstr(res.get("limit")), q(res.get("main_red_min")), numstr(res.get("top_blocker")))
}

fn hhmm(at: f64, tz: i64) -> String {
    let m = (at.floor() as i64).div_euclid(60) + tz;
    let d = m.rem_euclid(1440);
    format!("{:02}:{:02}", d / 60, d % 60)
}

fn render(res: &Json, tz: i64) -> String {
    let mut l = vec![kline(res), String::new(), format!("read at {}", hhmm(res.get("at").num().unwrap_or(0.0), tz))];
    for r in res.get("kpis").arr() {
        let mark = match r.get("status").s() { "green" => "ok   ", "alarm" => "ALARM", "watch" => "watch", _ => "  ?  " };
        l.push(format!("  {}  {}: {}{}", mark, r.get("name").s(), r.get("text").s(),
            if r.get("status").s() == "alarm" { format!("  -> {}", r.get("actor").s()) } else { String::new() }));
    }
    l.push("NEXT: fk kpi --compute".into());
    l.join("\n")
}

fn kpi(o: &Opt) -> Result<u8, Fail> {
    if o.pos.first().map(String::as_str) == Some("judge") { return kpi_judge(o); }
    let Some(res) = read_text(&kpi_dir(o).join("kpi.json")).and_then(|t| json::parse(&t).ok()) else {
        eprintln!("kpi: no saved pass here; run `fk kpi --compute` (Python) first");
        return Ok(1);
    };
    if o.json { println!("{}", pydump(&res, None)); }
    else if o.line { println!("{}", kline(&res)); }
    else { println!("{}", render(&res, o.tz)); }
    Ok(if res.get("kpis").arr().iter().any(|r| r.get("status").s() == "alarm") { 3 } else { 0 })
}

// ---- judging (pure), the same rules as fieldkit/github/kpi.py: values, idle_cause, judge ----

fn fnum(v: &Json) -> f64 { v.num().unwrap_or(0.0) }
fn err_of(v: &Json) -> Option<String> { if matches!(v, Json::Obj(_)) { v.get("error").str().map(String::from) } else { None } }
fn empty(v: &Json) -> bool { match v { Json::Null => true, Json::Obj(m) => m.is_empty(), Json::Arr(a) => a.is_empty(), _ => false } }

fn idle_cause(live: &Json, batches: f64) -> String {
    let (cap, pending) = (fnum(live.get("held_by_our_cap")), fnum(live.get("pending_runs")));
    let free = fnum(live.get("waiting")) - cap;
    if free > 0.0 { return format!("stall at GitHub ({} queued jobs that no cap of ours holds)", numstr(&n(free))); }
    if cap != 0.0 || pending != 0.0 {
        return format!("our concurrency ({} jobs held by max-parallel, {} runs held by a concurrency group)", numstr(&n(cap)), numstr(&n(pending)));
    }
    format!("our budget: nothing is queued at GitHub ({} PRs wait, {} in the merge train, built and not merged)", numstr(live.get("prs_waiting")), numstr(&n(batches)))
}

type Val = (Json, String, Option<bool>);

fn values(facts: &Json, cfg: &Json, state: &mut Vec<(String, Json)>, now: f64, absolute: i64, working: i64) -> HashMap<String, Val> {
    let k = cfg.get("kpis");
    let mut out: HashMap<String, Val> = HashMap::new();
    let (sp, live) = (facts.get("speed"), facts.get("live"));
    let unknown = |out: &mut HashMap<String, Val>, i: &str, why: &str| { out.insert(i.to_string(), (Json::Null, format!("NOT MEASURED: {}", why), None)); };
    let pop = |state: &mut Vec<(String, Json)>, key: &str| state.retain(|(x, _)| x != key);
    if err_of(sp).is_some() || empty(sp) {
        for i in ["merges", "red_share", "queue_time"] { unknown(&mut out, i, &err_of(sp).unwrap_or("no speed data".into())); }
    } else {
        let mut days: Vec<(String, f64)> = vec![];
        for r in sp.get("repos").arr() {
            if let Json::Obj(m) = r.get("per_day") { for (d, c) in m {
                match days.iter_mut().find(|(x, _)| x == d) { Some(e) => e.1 += fnum(c), None => days.push((d.clone(), fnum(c))) } } }
        }
        days.sort_by(|a, b| a.0.cmp(&b.0));
        let today = sp.get("today").s().to_string();
        let w: Vec<f64> = days.iter().filter(|(d, _)| *d < today).map(|x| x.1).collect();
        let whole: Vec<f64> = w[w.len().saturating_sub(3)..].to_vec();
        let down = whole.len() == 3 && whole[0] > whole[1] && whole[1] > whole[2];
        let mt = numstr(sp.get("merged_today"));
        let ws = if whole.is_empty() { "none".to_string() } else { whole.iter().map(|x| numstr(&n(*x))).collect::<Vec<_>>().join(", ") };
        out.insert("merges".into(), (sp.get("merged_today").clone(), format!("{} of {} today; last whole days {}", mt, numstr(cfg.get("goal")), ws), Some(down)));
        let (mut runs, mut red) = (0.0, 0.0);
        let mut causes: Vec<(String, f64)> = vec![];
        for r in sp.get("repos").arr() {
            let e = r.get("events").get("pull_request");
            if !empty(e) {
                runs += fnum(e.get("runs"));
                if let Json::Obj(m) = e.get("causes") { for (c, v) in m {
                    red += fnum(v);
                    match causes.iter_mut().find(|(x, _)| x == c) { Some(x) => x.1 += fnum(v), None => causes.push((c.clone(), fnum(v))) } } }
            }
        }
        if runs != 0.0 {
            let mut cs: Vec<&(String, f64)> = causes.iter().collect();
            cs.sort_by(|a, b| b.1.partial_cmp(&a.1).unwrap_or(std::cmp::Ordering::Equal));
            let top: Vec<String> = cs.iter().filter(|x| x.1 != 0.0).map(|x| format!("{} {}", x.0.replace('_', " "), numstr(&n(x.1)))).collect();
            let share = red / runs;
            out.insert("red_share".into(), (n(share), format!("{}% of {} PR runs ({})", pyround(100.0 * red / runs), numstr(&n(runs)), if top.is_empty() { "none".to_string() } else { top.join(", ") }),
                Some(share > fnum(k.get("red_share").get("max_share")))));
        } else { unknown(&mut out, "red_share", "no PR runs in the window"); }
        let mut waits: Vec<(f64, String)> = vec![];
        for r in sp.get("repos").arr() {
            if let Some(g) = r.get("green_to_merge_median_s").num() { if fnum(r.get("green_known")) >= 3.0 { waits.push((g / 60.0, r.get("repo").s().to_string())); } }
        }
        if !waits.is_empty() {
            let (m, repo) = waits.iter().cloned().fold(waits[0].clone(), |a, b| if (b.0, &b.1) > (a.0, &a.1) { b } else { a });
            let mut slow = 0.0f64;
            for r in sp.get("repos").arr() {
                if r.get("green_to_merge_median_s").num().is_some() && fnum(r.get("green_known")) >= 3.0 { slow = slow.max(fnum(r.get("green_to_merge_p90_s")) / 60.0); }
            }
            let mut text = format!("median {} min ({})", pyround(m), repo);
            if pyround(slow) > pyround(m) { text.push_str(&format!(", the slowest 1 in 10 over {} min", pyround(slow))); }
            out.insert("queue_time".into(), (n(pyround(m) as f64), text, Some(m.max(slow) > fnum(k.get("queue_time").get("max_min")))));
        } else { unknown(&mut out, "queue_time", "fewer than 3 merged PRs with a known green time"); }
    }
    let og = live.get("oldest_green");
    if err_of(live).is_none() && !empty(og) {
        if let Some((value, text, bad)) = out.remove("queue_time") {
            let late = fnum(og.get("min")) > fnum(k.get("queue_time").get("max_min"));
            out.insert("queue_time".into(), (value, format!("{}; oldest green PR still open: {}, {} min since its last commit", text, og.get("pr").s(), numstr(og.get("min"))),
                if late { Some(true) } else { bad }));
        }
    }
    if err_of(live).is_some() || empty(live) {
        unknown(&mut out, "slots", &err_of(live).unwrap_or("no live data".into()));
        pop(state, "full_since");
    } else {
        let (busy, waiting) = (fnum(live.get("busy")), fnum(live.get("waiting")));
        if busy >= working as f64 { if !state.iter().any(|(x, _)| x == "full_since") { state.push(("full_since".into(), n(now))); } } else { pop(state, "full_since"); }
        let since = state.iter().find(|(x, _)| x == "full_since").map(|x| fnum(&x.1)).unwrap_or(now);
        let full_long = now - since > fnum(k.get("slots").get("full_min")) * 60.0;
        let batches = match facts.get("batches") { Json::Num(b) => *b, _ => 0.0 };
        let work = waiting + fnum(live.get("pending_runs")) + fnum(live.get("prs_waiting")) + batches;
        let starving = busy < working as f64 && work > 0.0;
        let mut text = format!("{} of {} working ({} max), {} jobs queued", numstr(&n(busy)), working, absolute, numstr(&n(waiting)));
        if starving { text += &format!("; cause: {}", idle_cause(live, batches)); }
        out.insert("slots".into(), (n(busy), text, Some(starving || full_long)));
    }
    let simple = |out: &mut HashMap<String, Val>, id: &str, f: &Json, mk: &dyn Fn(&Json) -> Val| {
        if err_of(f).is_some() || f.is_null() { unknown(out, id, &err_of(f).unwrap_or("not read".into())); } else { out.insert(id.to_string(), mk(f)); }
    };
    simple(&mut out, "main_red", facts.get("main_red"), &|mr| (mr.clone(), format!("{} min", numstr(mr)), Some(fnum(mr) > fnum(k.get("main_red").get("max_min")))));
    simple(&mut out, "blocked", facts.get("blocked"), &|bl| {
        let a = bl.arr();
        (n(a.len() as f64), if a.is_empty() { "none".into() } else { a.iter().take(5).map(|x| x.s().to_string()).collect::<Vec<_>>().join(", ") }, Some(!a.is_empty()))
    });
    simple(&mut out, "free_slots", facts.get("free_slots"), &|fs| {
        let v = fnum(fs);
        (fs.clone(), if v != 0.0 { format!("{} open rows wait for a free slot", numstr(fs)) } else { "none waiting".into() }, Some(v > 0.0))
    });
    simple(&mut out, "idle", facts.get("idle"), &|i| {
        let v = fnum(i);
        (i.clone(), if v != 0.0 { format!("nothing acted for {} min, work open", numstr(i)) } else { "none".into() }, Some(v > 0.0))
    });
    simple(&mut out, "model_budget", facts.get("model_budget"), &|mb| {
        (mb.clone(), format!("{}% of today's cap left", pyround(100.0 * fnum(mb))), Some(fnum(mb) < fnum(k.get("model_budget").get("min_left"))))
    });
    simple(&mut out, "findings", facts.get("findings"), &|fd| {
        let a = fd.arr();
        let ids = a.iter().take(5).map(|x| x.s().to_string()).collect::<Vec<_>>().join(", ");
        (n(a.len() as f64), if a.is_empty() { "none overdue".into() } else { format!("{} open over 24 h", ids) }, Some(!a.is_empty()))
    });
    out
}

fn kpi_judge(o: &Opt) -> Result<u8, Fail> {
    let rd = |p: &Option<PathBuf>, what: &str| -> Result<Json, Fail> {
        let p = p.as_ref().ok_or((2, format!("kpi judge needs {}", what)))?;
        let t = read_text(p).ok_or((1, format!("cannot read {}", p.display())))?;
        if p.extension().map_or(false, |e| e == "yaml" || e == "yml") { Ok(parse_kpi_yaml(&t)) } else { json::parse(&t).map_err(|e| (1, e)) }
    };
    let facts = rd(&o.facts, "--facts FILE")?;
    let cfg = rd(&o.config, "--config FILE")?;
    let now = o.now.ok_or((2, "kpi judge needs --now N".to_string()))?;
    let mut state: Vec<(String, Json)> = match o.state.as_ref().and_then(|p| read_text(p)).and_then(|t| json::parse(&t).ok()) { Some(Json::Obj(m)) => m, _ => vec![] };
    let vals = values(&facts, &cfg, &mut state, now, o.absolute, o.working);
    let mut rows: Vec<Json> = vec![];
    let mut alarms: Vec<(String, Json)> = vec![];
    if let Json::Obj(ks) = cfg.get("kpis") {
        for (i, k) in ks {
            let (value, text, bad) = vals.get(i).cloned().unwrap_or((Json::Null, String::new(), None));
            let ep = state.iter().position(|(x, _)| x == i);
            let mut status = "unknown";
            let mut since = Json::Null;
            match bad {
                Some(true) => {
                    let e = match ep { Some(p) => state[p].1.clone(), None => { let e = o_one("since", n(now)); state.push((i.clone(), e.clone())); e } };
                    since = e.get("since").clone();
                    status = if now - fnum(e.get("since")) >= fnum(k.get("after_min")) * 60.0 { "alarm" } else { "watch" };
                }
                Some(false) => { state.retain(|(x, _)| x != i); status = "green"; }
                None => { if let Some(p) = ep { since = state[p].1.get("since").clone(); } }
            }
            let row = ob(vec![("id", st(i)), ("name", k.get("name").clone()), ("value", value), ("text", st(&text)), ("status", st(status)),
                ("actor", k.get("actor").clone()), ("since", since)]);
            if status == "alarm" { alarms.push((i.clone(), row.clone())); }
            rows.push(row);
        }
    }
    let top = cfg.get("blocker_order").arr().iter().find_map(|i| alarms.iter().find(|(x, _)| x == i.s()).map(|x| x.1.clone()));
    let (live, sp) = (facts.get("live"), facts.get("speed"));
    let mr = match facts.get("main_red") { Json::Num(_) => facts.get("main_red").clone(), _ => Json::Null };
    let res = ob(vec![("at", n(now)), ("goal", cfg.get("goal").clone()), ("merged_today", sp.get("merged_today").clone()), ("busy", live.get("busy").clone()),
        ("limit", n(o.working as f64)), ("main_red_min", mr),
        ("top_blocker", st(&top.map_or("none".to_string(), |t| format!("{}: {} (acts: {})", t.get("name").s(), t.get("text").s(), t.get("actor").s())))),
        ("kpis", Json::Arr(rows))]);
    println!("{}", pydump(&ob(vec![("result", res), ("state", Json::Obj(state))]), None));
    Ok(0)
}

fn o_one(k: &str, v: Json) -> Json { Json::Obj(vec![(k.to_string(), v)]) }

// ---- fieldkit/github/kpi.yaml: top-level keys, one level of nested keys, inline {maps} and [lists], quoted text ----

fn cut_comment(l: &str) -> String {
    let (mut q, mut prev, mut out) = (None::<char>, ' ', String::new());
    for c in l.chars() {
        match (c, q) {
            ('"' | '\'', None) => { q = Some(c); }
            (x, Some(o)) if x == o => { q = None; }
            ('#', None) if prev == ' ' || out.is_empty() => break,
            _ => {}
        }
        out.push(c);
        prev = c;
    }
    out.trim_end().to_string()
}

fn split_top(s: &str, sep: char) -> Vec<String> {
    let (mut q, mut depth, mut cur, mut out) = (None::<char>, 0i32, String::new(), vec![]);
    for c in s.chars() {
        match (c, q) {
            ('"' | '\'', None) => { q = Some(c); cur.push(c); }
            (x, Some(o)) if x == o => { q = None; cur.push(c); }
            ('{' | '[', None) => { depth += 1; cur.push(c); }
            ('}' | ']', None) => { depth -= 1; cur.push(c); }
            (x, None) if x == sep && depth == 0 => out.push(std::mem::take(&mut cur)),
            _ => cur.push(c),
        }
    }
    if !cur.trim().is_empty() { out.push(cur); }
    out
}

fn yv(v: &str) -> Json {
    let v = v.trim();
    if let Some(i) = v.strip_prefix('{').and_then(|x| x.strip_suffix('}')) {
        return Json::Obj(split_top(i, ',').iter().filter_map(|kv| split_top(kv, ':').split_first().map(|(k, r)| (yv(k).text(), yv(&r.join(":"))))).collect());
    }
    if let Some(i) = v.strip_prefix('[').and_then(|x| x.strip_suffix(']')) { return Json::Arr(split_top(i, ',').iter().map(|x| yv(x)).collect()); }
    for qc in ['"', '\''] { if v.len() >= 2 && v.starts_with(qc) && v.ends_with(qc) { return Json::Str(v[1..v.len() - 1].to_string()); } }
    match v {
        "true" => Json::Bool(true),
        "false" => Json::Bool(false),
        "null" | "~" => Json::Null,
        _ => v.parse::<f64>().map(Json::Num).unwrap_or_else(|_| Json::Str(v.to_string())),
    }
}

fn parse_kpi_yaml(text: &str) -> Json {
    let mut top: Vec<(String, Json)> = vec![];
    let mut block: Option<(String, Vec<(String, Json)>)> = None;
    for raw in text.lines() {
        let l = cut_comment(raw);
        if l.trim().is_empty() { continue; }
        let indented = l.starts_with(' ');
        let parts = split_top(l.trim(), ':');
        let Some((k, rest)) = parts.split_first() else { continue };
        let rest = rest.join(":");
        if indented {
            if let Some((_, m)) = block.as_mut() { m.push((k.trim().to_string(), yv(&rest))); }
        } else {
            if let Some((bk, m)) = block.take() { top.push((bk, Json::Obj(m))); }
            if rest.trim().is_empty() { block = Some((k.trim().to_string(), vec![])); } else { top.push((k.trim().to_string(), yv(&rest))); }
        }
    }
    if let Some((bk, m)) = block.take() { top.push((bk, Json::Obj(m))); }
    Json::Obj(top)
}

/// Python's repr of a float: 3.0 stays "3.0", 0.1 stays "0.1" (numstr drops the ".0" an int would not have).
fn pyfloat(x: f64) -> String { if x.fract() == 0.0 && x.abs() < 1e15 { format!("{:.1}", x) } else { format!("{}", x) } }

/// round(x, nd) as Python does: the correctly rounded decimal string, read back.
fn pyround_to(x: f64, nd: usize) -> f64 { format!("{:.*}", nd, x).parse().unwrap_or(x) }

/// A number the YAML reader may hand over as text.
fn ynum(v: &Json) -> Option<f64> { v.num().or_else(|| v.str().and_then(|s| s.trim().parse().ok())) }

/// refusals.lost(): [{key, tool, count, machines, minutes, hours, defect}] by minutes lost, most first (G17.29 wave 2 rest).
fn lost(dir: &Path, o: &Opt) -> String {
    let p = o.policy.clone().or_else(|| std::env::var_os("FIELDKIT_REFUSALS_POLICY").map(PathBuf::from)).unwrap_or_else(|| PathBuf::from("fieldkit/refusals_policy.yaml"));
    let pol = read_text(&p).and_then(|t| crate::yaml::parse(&t).ok()).unwrap_or(Json::Null);
    let mins = pol.get("lost_minutes");
    let dfx = read_text(&dir.join("refusal-defects.json")).and_then(|t| json::parse(&t).ok()).unwrap_or(Json::Null);
    // (key as json text, key, tool, count, machines, minutes)
    let mut by: Vec<(String, Json, Json, i64, Vec<String>, f64)> = vec![];
    for r in ledger_rows(dir) {
        let k = r.get("key").dump();
        let at = match by.iter().position(|x| x.0 == k) { Some(i) => i, None => { by.push((k, r.get("key").clone(), r.get("tool").clone(), 0, vec![], 0.0)); by.len() - 1 } };
        let e = &mut by[at];
        e.3 += 1;
        let m = match r.get("machine") { Json::Str(s) if !s.is_empty() => s.clone(), _ => "?".to_string() };
        if !e.4.contains(&m) { e.4.push(m); }
        let per = match r.get("lost_min").num() {
            Some(x) => x,
            None => r.get("tool").str().and_then(|t| ynum(mins.get(t))).or_else(|| ynum(mins.get("default"))).unwrap_or(5.0),
        };
        e.5 += per;
    }
    let mut rows: Vec<(Json, Json, i64, Vec<String>, f64, f64, String)> = by.into_iter().map(|(_, key, tool, c, mut ms, m)| {
        ms.sort();
        let defect = dfx.get(key.s()).get("status").str().unwrap_or("-").to_string();
        (key, tool, c, ms, pyround_to(m, 1), pyround_to(m / 60.0, 2), defect)
    }).collect();
    rows.sort_by(|a, b| b.4.partial_cmp(&a.4).unwrap_or(std::cmp::Ordering::Equal));
    if rows.is_empty() { return "[]\n".to_string(); }
    let mut s = String::from("[\n");
    for (i, (key, tool, c, ms, m, h, d)) in rows.iter().enumerate() {
        if i > 0 { s.push_str(",\n"); }
        s.push_str(&format!(" {{\n  \"key\": {},\n  \"tool\": {},\n  \"count\": {},\n  \"machines\": [\n", pydump(key, None), pydump(tool, None), c));
        s.push_str(&ms.iter().map(|m| { let mut q = String::new(); pyq(&mut q, m); format!("   {}", q) }).collect::<Vec<_>>().join(",\n"));
        let mut dq = String::new();
        pyq(&mut dq, d);
        s.push_str(&format!("\n  ],\n  \"minutes\": {},\n  \"hours\": {},\n  \"defect\": {}\n }}", pyfloat(*m), pyfloat(*h), dq));
    }
    s.push_str("\n]\n");
    s
}
