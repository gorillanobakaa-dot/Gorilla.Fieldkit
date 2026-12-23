//! G17.29 wave 1: `fk session-cost` and `fk cost report` in Rust, with the same numbers and JSON keys as the old
//! Python readers (fieldkit/tokens/session_cost.py, fieldkit/tokens/cost_report.py) on the same input.
//!
//!   ga session-cost [SESSION ...] [--list [N]] [--live [--interval S] [--polls N]] [--warn-usd X] [--calls]
//!                   [--assume NAME=PUBLIC] [--since T] [--until T] [--json] [--doctor] [--prices FILE]
//!   ga cost-report --since T [--until T] [--peer FILE ...] [--bill USD] [--mine] [--json] [--machine TAG]
//!
//! Sources: Claude Code transcripts (CLAUDE_CONFIG_DIR or ~/.claude, projects/*/*.jsonl and each session's subagents/*.jsonl),
//! and in meter/sources.rs and meter/antigravity.rs Antigravity, Codex (also .jsonl.zst), Gorilla OpenCode, the generic usage
//! files and IBM Bob. A transcript is read line by line, so a 1 GB file needs little memory.
//! Reads files only; writes nothing; no network; std only.

use std::collections::{BTreeMap, HashMap, HashSet};
use std::fs::{self, File};
use std::io::{BufRead, BufReader, Seek, SeekFrom, Write};
use std::path::{Path, PathBuf};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use crate::json::{self, Json};

type Res = Result<u8, (u8, String)>;

pub mod daily;
pub mod sources;
pub mod antigravity;
use sources::Ad;
const BANDS: [i64; 5] = [100_000, 200_000, 300_000, 400_000, 500_000];

// ---------- time (local zone without a crate) ----------

fn days_from_civil(y: i64, m: i64, d: i64) -> i64 {
    let (y, m2) = if m <= 2 { (y - 1, m + 9) } else { (y, m - 3) };
    let era = y.div_euclid(400);
    let yoe = y - era * 400;
    era * 146097 + yoe * 365 + yoe / 4 - yoe / 100 + (153 * m2 + 2) / 5 + d - 1 - 719468
}

fn civil(days: i64) -> (i64, i64, i64) {
    let d = days + 719468;
    let era = d.div_euclid(146097);
    let doe = d - era * 146097;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    (yoe + era * 400 + i64::from(m <= 2), m, doy - (153 * mp + 2) / 5 + 1)
}

/// Seconds east of UTC of this computer's zone at time t (seconds since 1970); 0 when the system cannot say.
#[cfg(unix)]
fn local_offset(t: i64) -> i64 {
    use std::os::raw::{c_char, c_int, c_long};
    #[repr(C)]
    struct Tm { f: [c_int; 9], gmtoff: c_long, zone: *const c_char }
    extern "C" {
        fn localtime_r(t: *const c_long, out: *mut Tm) -> *mut Tm;
    }
    let tt = t as c_long;
    let mut tm = Tm { f: [0; 9], gmtoff: 0, zone: std::ptr::null() };
    // SAFETY: both pointers are to live values of the C layout; localtime_r writes only into `tm`.
    let r = unsafe { localtime_r(&tt, &mut tm) };
    if r.is_null() { 0 } else { tm.gmtoff as i64 }
}

#[cfg(windows)]
fn local_offset(t: i64) -> i64 {
    #[repr(C)]
    #[derive(Default)]
    struct St { y: u16, m: u16, dow: u16, d: u16, h: u16, mi: u16, s: u16, ms: u16 }
    extern "system" {
        fn SystemTimeToTzSpecificLocalTime(tz: *const u8, utc: *const St, local: *mut St) -> i32;
    }
    let (y, m, d) = civil(t.div_euclid(86400));
    let r = t.rem_euclid(86400);
    let utc = St { y: y as u16, m: m as u16, dow: 0, d: d as u16, h: (r / 3600) as u16, mi: (r % 3600 / 60) as u16, s: (r % 60) as u16, ms: 0 };
    let mut loc = St::default();
    // SAFETY: plain structs of the documented SYSTEMTIME layout; a null zone means the computer's own zone.
    if unsafe { SystemTimeToTzSpecificLocalTime(std::ptr::null(), &utc, &mut loc) } == 0 { return 0; }
    let ls = days_from_civil(loc.y as i64, loc.m as i64, loc.d as i64) * 86400 + loc.h as i64 * 3600 + loc.mi as i64 * 60 + loc.s as i64;
    ls - t
}

#[cfg(not(any(unix, windows)))]
fn local_offset(_t: i64) -> i64 { 0 }

/// A moment: milliseconds since 1970 (UTC) and the zone offset it was written with (seconds), as Python keeps it.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct When { pub ms: i64, pub off: i64 }

/// An ISO date or time. Ok((naive ms as if UTC, Some(offset) | None)).
fn parse_iso(s: &str) -> Option<(i64, Option<i64>)> {
    let s = s.trim();
    let n = |a: usize, b: usize| s.get(a..b).filter(|x| x.bytes().all(|c| c.is_ascii_digit())).and_then(|x| x.parse::<i64>().ok());
    let (y, m, d) = (n(0, 4)?, n(5, 7)?, n(8, 10)?);
    if s.get(4..5) != Some("-") || s.get(7..8) != Some("-") || !(1..=12).contains(&m) || !(1..=31).contains(&d) { return None; }
    let mut ms = days_from_civil(y, m, d) * 86_400_000;
    let rest = &s[10..];
    if rest.is_empty() { return Some((ms, None)); }
    let rest = rest.strip_prefix('T').or_else(|| rest.strip_prefix(' '))?;
    let zi = rest.find(['Z', 'z', '+', '-']).unwrap_or(rest.len());
    let (tm, zone) = rest.split_at(zi);
    let p: Vec<&str> = tm.split(':').collect();
    let num = |x: &str| x.parse::<i64>().ok().filter(|_| !x.is_empty() && x.bytes().all(|c| c.is_ascii_digit()));
    let (h, mi) = (num(p.first()?)?, if p.len() > 1 { num(p[1])? } else { 0 });
    let (mut sec, mut frac) = (0, 0);
    if p.len() > 2 {
        let (a, b) = p[2].split_once('.').unwrap_or((p[2], ""));
        sec = num(a)?;
        if !b.is_empty() { frac = format!("{:0<3}", &b[..b.len().min(3)]).parse().ok()?; }
    }
    if p.len() > 3 || h > 23 || mi > 59 || sec > 59 { return None; }
    ms += (h * 3600 + mi * 60 + sec) * 1000 + frac;
    let off = match zone {
        "" => None,
        "Z" | "z" => Some(0),
        z => {
            let sign = if z.starts_with('-') { -1 } else { 1 };
            let digits: String = z[1..].chars().filter(|c| *c != ':').collect();
            let (hh, mm) = (digits.get(0..2)?.parse::<i64>().ok()?, digits.get(2..4).unwrap_or("00").parse::<i64>().ok()?);
            Some(sign * (hh * 3600 + mm * 60))
        }
    };
    Some((ms, off))
}

/// `--since` / `--until`: a date (local midnight) or an ISO time (local when it names no zone).
pub fn when(s: &str) -> Option<When> {
    let (naive, off) = parse_iso(s)?;
    let off = off.unwrap_or_else(|| { let t = naive.div_euclid(1000); local_offset(t - local_offset(t)) });
    Some(When { ms: naive - off * 1000, off })
}

/// A call's time in ms (UTC); a time with no zone is read as UTC.
fn ts_ms(s: &str) -> Option<i64> {
    let (naive, off) = parse_iso(s)?;
    Some(naive - off.unwrap_or(0) * 1000)
}

fn now_ms() -> i64 { SystemTime::now().duration_since(UNIX_EPOCH).map_or(0, |d| d.as_millis() as i64) }

fn now_local() -> When { let ms = now_ms(); When { ms, off: local_offset(ms.div_euclid(1000)) } }

/// Python's isoformat of an aware time.
pub fn iso(w: When) -> String {
    let l = w.ms + w.off * 1000;
    let (y, m, d) = civil(l.div_euclid(86_400_000));
    let r = l.rem_euclid(86_400_000);
    let frac = if r % 1000 != 0 { format!(".{:03}000", r % 1000) } else { String::new() };
    let o = w.off.abs();
    format!("{y:04}-{m:02}-{d:02}T{:02}:{:02}:{:02}{frac}{}{:02}:{:02}", r / 3_600_000, r % 3_600_000 / 60_000, r % 60_000 / 1000,
        if w.off < 0 { '-' } else { '+' }, o / 3600, o % 3600 / 60)
}

fn local_date(ms: i64) -> String {
    let t = ms.div_euclid(1000);
    let (y, m, d) = civil((t + local_offset(t)).div_euclid(86400));
    format!("{y:04}-{m:02}-{d:02}")
}

// ---------- numbers as Python shows them ----------

/// Python's round(x, n): correct rounding of the binary value.
fn rnd(x: f64, n: usize) -> f64 { format!("{x:.n$}").parse().unwrap_or(x) }

fn k(n: i64) -> String {
    if n >= 1000 { format!("{}k", (n as f64 / 1000.0).round_ties_even() as i64) } else { n.to_string() }
}

fn cut(s: &str, n: usize) -> String { s.chars().take(n).collect() }

// ---------- prices ----------

fn find_prices(given: Option<&Path>) -> Option<PathBuf> {
    if let Some(p) = given { return Some(p.to_path_buf()); }
    if let Ok(p) = std::env::var("FIELDKIT_PRICES") { return Some(PathBuf::from(p)); }
    let mut starts = vec![];
    if let Ok(e) = std::env::current_exe() { starts.push(e); }
    if let Ok(c) = std::env::current_dir() { starts.push(c); }
    for s in starts {
        for a in s.ancestors() {
            let p = a.join("fieldkit").join("tokens").join("prices.json");
            if p.is_file() { return Some(p); }
        }
    }
    None
}

fn load_prices(p: &Path) -> Result<Json, String> {
    let t = fs::read_to_string(p).map_err(|e| format!("{}: {e}", p.display()))?;
    json::parse(&t).map_err(|e| format!("{}: {e}", p.display()))
}

/// claude-opus-4-6-thinking -> claude-opus-4-6; claude-sonnet-4-5-20250929 -> claude-sonnet-4-5.
pub fn canonical_model(name: &str, prices: &Json) -> String {
    let mut m = name.trim().to_lowercase();
    if m.ends_with(']') {
        if let Some(i) = m.rfind('[') { if !m[i + 1..m.len() - 1].contains(']') { m.truncate(i); } }
    }
    let b = m.as_bytes();
    if b.len() >= 9 && b[b.len() - 9] == b'-' && b[b.len() - 8..].iter().all(u8::is_ascii_digit) { m.truncate(m.len() - 9); }
    let sufs: Vec<&str> = prices.get("suffixes_stripped").arr().iter().map(|x| x.s()).collect();
    let mut changed = true;
    while changed {
        changed = false;
        for s in &sufs {
            if !s.is_empty() && m.ends_with(s) { m.truncate(m.len() - s.len()); changed = true; }
        }
    }
    m
}

const RK: [&str; 5] = ["input", "output", "cache_read", "cache_write_5m", "cache_write_1h"];

/// Prices per million tokens for one call: [input, output, cache_read, cache_write_5m, cache_write_1h], or the reason.
pub fn rate(prices: &Json, provider: &str, model: &str, day: Option<&str>, prompt: i64, speed: &str) -> Result<[f64; 5], String> {
    let table = prices.get("providers").get(provider);
    if table.is_null() { return Err(format!("no price table for provider {provider}")); }
    let entries = table.get("models").get(model).arr();
    if entries.is_empty() { return Err(format!("no published price for {model}")); }
    let has = |e: &Json, k: &str| { let v = e.get(k); !(v.is_null() || v.s().is_empty() && v.str().is_some()) };
    if day.is_none() && entries.iter().any(|e| has(e, "from") || has(e, "to")) {
        return Err(format!("call has no date and the price of {model} depends on the date"));
    }
    let chosen = entries.iter().find(|e| match day {
        Some(d) => !((has(e, "from") && d < e.get("from").s()) || (has(e, "to") && d > e.get("to").s())),
        None => true,
    });
    let Some(c) = chosen else { return Err(format!("no price for {model} on {}", day.unwrap_or("None"))) };
    let f = |e: &Json, k: &str| e.get(k).num();
    let inp = f(c, "input").unwrap_or(0.0);
    let mut r = [inp, f(c, "output").unwrap_or(0.0), f(c, "cache_read").unwrap_or(0.0), f(c, "cache_write_5m").unwrap_or(inp), f(c, "cache_write_1h").unwrap_or(inp)];
    let over = c.get("over");
    if !over.is_null() && prompt as f64 > f(over, "prompt_tokens").unwrap_or(f64::INFINITY) {
        let oi = f(over, "input").unwrap_or(0.0);
        for (i, key) in RK.iter().enumerate() {
            r[i] = f(over, key).unwrap_or(if key.starts_with("cache_write") { oi } else { r[i] });
        }
    }
    if speed == "fast" {
        let fast = c.get("fast");
        if fast.is_null() { return Err(format!("no fast-mode price for {model}")); }
        let factor = f(fast, "input").unwrap_or(0.0) / inp;
        for (i, key) in RK.iter().enumerate() { r[i] = f(fast, key).unwrap_or(r[i] * factor); }
    }
    Ok(r)
}

/// The dearest row (highest output price) of the provider's own table, or of the whole file when the provider has none.
/// A missing cache price is the row's input price. Same rule as session_cost.dearest_rate.
fn dearest_rate(prices: &Json, provider: &str, prompt: i64) -> [f64; 5] {
    let all = prices.get("providers");
    let own = all.get(provider);
    let tables: Vec<&Json> = if own.is_null() { match all { Json::Obj(v) => v.iter().map(|(_, t)| t).collect(), _ => vec![] } } else { vec![own] };
    let mut best: Option<&Json> = None;
    for t in tables {
        if let Json::Obj(ms) = t.get("models") {
            for (_, rows) in ms {
                for e in rows.arr() {
                    if best.is_none_or(|b| e.get("output").num().unwrap_or(0.0) > b.get("output").num().unwrap_or(0.0)) { best = Some(e); }
                }
            }
        }
    }
    let Some(c) = best else { return [0.0; 5] };
    let f = |e: &Json, k: &str| e.get(k).num();
    let inp = f(c, "input").unwrap_or(0.0);
    let mut r = [inp, f(c, "output").unwrap_or(0.0), f(c, "cache_read").unwrap_or(0.0), f(c, "cache_write_5m").unwrap_or(inp), f(c, "cache_write_1h").unwrap_or(inp)];
    let over = c.get("over");
    if !over.is_null() && prompt as f64 > f(over, "prompt_tokens").unwrap_or(f64::INFINITY) {
        let oi = f(over, "input").unwrap_or(0.0);
        for (i, key) in RK.iter().enumerate() {
            r[i] = f(over, key).unwrap_or(if key.starts_with("cache_write") { oi } else { r[i] });
        }
    }
    r
}

/// The most a call with no price could cost (session_cost.upper_bound).
fn upper_bound(c: &Call, prices: &Json) -> f64 {
    let share = if c.aggregate { if c.n > 0 { c.n_unpriced as f64 / c.n as f64 } else { 0.0 } } else { 1.0 };
    if share <= 0.0 { return 0.0; }
    let ctx = c.tok[0] + c.tok[1] + c.tok[2] + c.tok[3];
    let provider = prov(c).to_string();
    let r = dearest_rate(prices, &provider, ctx);
    let usd = c.tok[0] as f64 * r[0] + c.tok[1] as f64 * r[3] + c.tok[2] as f64 * r[4] + c.tok[3] as f64 * r[2] + c.tok[4] as f64 * r[1];
    let mult = if c.geo.as_deref() == Some("us") { prices.get("providers").get(&provider).get("us_geo_multiplier").num().unwrap_or(1.0) } else { 1.0 };
    usd * mult * share / 1e6
}

// ---------- one call ----------

#[derive(Clone, Debug, Default)]
pub struct Call {
    pub session: String,
    pub ts: Option<String>,
    pub model: String,
    pub tok: [i64; 5], // input, cache_write_5m, cache_write_1h, cache_read, output (the old reader's order)
    pub geo: Option<String>,
    pub speed: Option<String>,
    pub sub: bool,
    pub source: String,   // empty = claude-code
    pub provider: String, // empty = anthropic
    pub priced_as: String,
    pub context: i64,
    pub usd: f64,
    pub usd_reread: f64,
    /// What a decider compares: usd, plus the most the unpriced tokens could cost (the dearest row of the provider's table).
    pub usd_at_most: f64,
    pub priced: bool,
    pub reason: String,
    // a session whose totals the product itself priced (Gorilla OpenCode): no per-call tokens
    pub aggregate: bool,
    pub n: i64,
    pub n_unpriced: i64,
    pub started: Option<String>,
    pub models_used: Vec<String>,
    pub usd_last: f64,
    pub no_sub: bool, // Antigravity's calls carry no `sub` key
}

const PROVIDER: &str = "anthropic";
const SOURCE: &str = "claude-code";

fn prov(c: &Call) -> &str { if c.provider.is_empty() { PROVIDER } else { &c.provider } }
fn src(c: &Call) -> &str { if c.source.is_empty() { SOURCE } else { &c.source } }

pub fn price_call(c: &mut Call, prices: &Json, assume: &BTreeMap<String, String>) {
    if c.aggregate {
        let none = c.n > 0 && c.n_unpriced >= c.n;
        c.priced_as = c.model.clone();
        c.context = c.tok[0];
        c.priced = !none;
        c.reason = if none { format!("{} recorded no priced call", src(c)) } else { format!("priced by {}'s own price table", src(c)) };
        c.usd_at_most = c.usd + if c.n_unpriced != 0 { upper_bound(c, prices) } else { 0.0 };
        return;
    }
    let model = canonical_model(&c.model, prices);
    let model = assume.get(&c.model).or_else(|| assume.get(&model)).filter(|s| !s.is_empty()).cloned().unwrap_or(model);
    c.priced_as = model.clone();
    let [inp, w5, w1, read, out] = c.tok;
    c.context = inp + w5 + w1 + read;
    let day = c.ts.as_deref().map(|t| t.get(..10).unwrap_or(t));
    let provider = prov(c).to_string();
    match rate(prices, &provider, &model, day, c.context, c.speed.as_deref().filter(|s| !s.is_empty()).unwrap_or("standard")) {
        Err(why) => { c.usd = 0.0; c.usd_reread = 0.0; c.priced = false; c.reason = why; c.usd_at_most = upper_bound(c, prices); }
        Ok(r) => {
            let mult = if c.geo.as_deref() == Some("us") { prices.get("providers").get(&provider).get("us_geo_multiplier").num().unwrap_or(1.0) } else { 1.0 };
            let reread = read as f64 * r[2];
            let usd = inp as f64 * r[0] + w5 as f64 * r[3] + w1 as f64 * r[4] + reread + out as f64 * r[1];
            c.usd = usd * mult / 1e6;
            c.usd_reread = reread * mult / 1e6;
            c.priced = true;
            c.usd_at_most = c.usd;
            c.reason.clear();
        }
    }
}

fn opt(s: &Option<String>) -> Json { s.as_ref().map_or(Json::Null, |x| Json::Str(x.clone())) }
fn n(x: i64) -> Json { Json::Num(x as f64) }
fn st(x: &str) -> Json { Json::Str(x.to_string()) }
fn obj(v: Vec<(&str, Json)>) -> Json { Json::Obj(v.into_iter().map(|(k, x)| (k.to_string(), x)).collect()) }

fn call_json(c: &Call) -> Json {
    if c.aggregate {
        return obj(vec![("source", st(src(c))), ("session", st(&c.session)), ("ts", opt(&c.ts)), ("model", st(&c.model)), ("provider", st(prov(c))),
            ("input", n(c.tok[0])), ("cache_write_5m", n(c.tok[1])), ("cache_write_1h", n(c.tok[2])), ("cache_read", n(c.tok[3])), ("output", n(c.tok[4])),
            ("geo", opt(&c.geo)), ("speed", opt(&c.speed)), ("started", opt(&c.started)),
            ("models_used", Json::Arr(c.models_used.iter().map(|m| st(m)).collect())), ("aggregate", Json::Bool(true)),
            ("n", n(c.n)), ("n_unpriced", n(c.n_unpriced)), ("usd", Json::Num(c.usd)), ("usd_reread", Json::Num(c.usd_reread)),
            ("usd_last", Json::Num(c.usd_last)), ("sub", Json::Bool(c.sub)), ("priced_as", st(&c.priced_as)), ("context", n(c.context)),
            ("priced", Json::Bool(c.priced)), ("reason", st(&c.reason)), ("usd_at_most", Json::Num(c.usd_at_most))]);
    }
    let mut o = obj(vec![("source", st(src(c))), ("session", st(&c.session)), ("ts", opt(&c.ts)), ("model", st(&c.model)), ("provider", st(prov(c))),
        ("input", n(c.tok[0])), ("cache_write_5m", n(c.tok[1])), ("cache_write_1h", n(c.tok[2])), ("cache_read", n(c.tok[3])), ("output", n(c.tok[4])),
        ("geo", opt(&c.geo)), ("speed", opt(&c.speed)), ("sub", Json::Bool(c.sub)), ("priced_as", st(&c.priced_as)), ("context", n(c.context)),
        ("usd", Json::Num(c.usd)), ("usd_reread", Json::Num(c.usd_reread)), ("priced", Json::Bool(c.priced)), ("reason", st(&c.reason)), ("usd_at_most", Json::Num(c.usd_at_most))]);
    if c.no_sub { if let Json::Obj(v) = &mut o { v.retain(|(k, _)| k != "sub"); } }
    o
}

// ---------- Claude Code transcripts ----------

pub struct Claude { pub root: PathBuf }

#[derive(Default)]
pub struct ReadState { offsets: HashMap<PathBuf, u64>, seen: HashSet<Option<String>>, extra: HashMap<String, String>, seen_ids: HashSet<String>, bad: i64 }

pub(crate) fn mtime(p: &Path) -> SystemTime { fs::metadata(p).and_then(|m| m.modified()).unwrap_or(UNIX_EPOCH) }

fn stem(p: &Path) -> String { p.file_stem().map(|s| s.to_string_lossy().into_owned()).unwrap_or_default() }

fn jsonl_in(dir: &Path) -> Vec<PathBuf> {
    let mut v: Vec<PathBuf> = fs::read_dir(dir).into_iter().flatten().flatten().map(|e| e.path())
        .filter(|p| p.extension().is_some_and(|x| x == "jsonl") && p.is_file()).collect();
    v.sort();
    v
}

impl Claude {
    pub fn here() -> Claude {
        let base = std::env::var_os("CLAUDE_CONFIG_DIR").filter(|v| !v.is_empty()).map(PathBuf::from).unwrap_or_else(|| {
            let h = std::env::var_os(if cfg!(windows) { "USERPROFILE" } else { "HOME" }).or_else(|| std::env::var_os("HOME")).unwrap_or_default();
            PathBuf::from(h).join(".claude")
        });
        Claude { root: base.join("projects") }
    }

    /// Every session file, newest first.
    pub fn sessions(&self) -> Vec<PathBuf> {
        let mut v: Vec<(SystemTime, PathBuf)> = vec![];
        for d in fs::read_dir(&self.root).into_iter().flatten().flatten() {
            if d.path().is_dir() { v.extend(jsonl_in(&d.path()).into_iter().map(|p| (mtime(&p), p))); }
        }
        v.sort_by(|a, b| b.0.cmp(&a.0));
        v.into_iter().map(|x| x.1).collect()
    }

    pub fn title(&self, path: &Path) -> String {
        let t = path.with_extension("").join("custom-title.json");
        fs::read_to_string(t).ok().and_then(|s| json::parse(&s).ok()).map(|j| j.get("customTitle").s().to_string()).unwrap_or_default()
    }

    fn files(&self, path: &Path) -> Vec<PathBuf> {
        let mut v = vec![path.to_path_buf()];
        v.extend(jsonl_in(&path.with_extension("").join("subagents")));
        v
    }

    /// New calls since the last read; a line still being written is read next time.
    pub fn read(&self, path: &Path, state: &mut ReadState) -> Vec<Call> {
        let session = stem(path);
        let mut calls = vec![];
        for f in self.files(path) {
            let start = *state.offsets.get(&f).unwrap_or(&0);
            let Ok(mut fh) = File::open(&f) else { continue };
            if fh.seek(SeekFrom::Start(start)).is_err() { continue; }
            let mut r = BufReader::with_capacity(1 << 16, fh);
            let mut pos = start;
            let mut buf = Vec::new();
            loop {
                buf.clear();
                let Ok(got) = r.read_until(b'\n', &mut buf) else { break };
                if got == 0 || buf.last() != Some(&b'\n') { break; }
                pos += got as u64;
                let line = String::from_utf8_lossy(&buf);
                // every line the old reader counts names its usage and the assistant
                if !line.contains("\"usage\"") || !line.contains("assistant") { continue; }
                let Ok(d) = json::parse(line.trim_end_matches(['\n', '\r'])) else { continue };
                if d.get("type").s() != "assistant" { continue; }
                let msg = d.get("message");
                let u = msg.get("usage");
                if !matches!(u, Json::Obj(x) if !x.is_empty()) { continue; }
                let mid = msg.get("id").str().map(str::to_string);
                if !state.seen.insert(mid) { continue; }
                let model = msg.get("model");
                if model.s() == "<synthetic>" { continue; }
                let g = |j: &Json, key: &str| j.get(key).num().unwrap_or(0.0) as i64;
                let w = g(u, "cache_creation_input_tokens");
                let w1h = g(u.get("cache_creation"), "ephemeral_1h_input_tokens");
                let s = |j: &Json| j.str().map(str::to_string);
                calls.push(Call {
                    session: session.clone(), ts: s(d.get("timestamp")),
                    model: model.str().filter(|m| !m.is_empty()).unwrap_or("?").to_string(),
                    tok: [g(u, "input_tokens"), w - w1h, w1h, g(u, "cache_read_input_tokens"), g(u, "output_tokens")],
                    geo: s(u.get("inference_geo")), speed: s(u.get("speed")), sub: f != path, ..Default::default()
                });
            }
            state.offsets.insert(f, pos);
        }
        calls
    }

    pub fn resolve(&self, arg: &str) -> Option<PathBuf> {
        let p = PathBuf::from(arg);
        if p.is_file() { return p.extension().is_some_and(|x| x == "jsonl").then_some(p); }
        self.sessions().into_iter().find(|s| stem(s).starts_with(arg) || s.display().to_string() == arg)
    }
}

// ---------- a session's summary (the old reader's summarize) ----------

/// Python 3.12+ sum() of floats is compensated (Neumaier); the old reader's totals depend on it, so ours does the same.
fn psum(it: impl Iterator<Item = f64>) -> f64 {
    let (mut r, mut c) = (0.0f64, 0.0f64);
    for x in it {
        let t = r + x;
        if !t.is_finite() { r = t; continue; }
        c += if r.abs() >= x.abs() { (r - t) + x } else { (x - t) + r };
        r = t;
    }
    if c != 0.0 && c.is_finite() { r + c } else { r }
}

pub fn summarize(calls: &[Call], ad: &Ad, path: Option<&Path>, prices: &Json) -> Json {
    let priced: Vec<&Call> = calls.iter().filter(|c| c.priced).collect();
    let total: f64 = psum(priced.iter().map(|c| c.usd));
    let mut unpriced: Vec<(String, i64, String, bool)> = vec![];
    for c in calls.iter().filter(|c| !c.priced || (c.aggregate && c.n_unpriced != 0)) {
        let why = if !c.priced { c.reason.clone() } else { format!("no price in {}'s own table", src(c)) };
        let name = if c.aggregate { if c.models_used.is_empty() { c.model.clone() } else { c.models_used.join(" / ") } } else { c.model.clone() };
        let add = if c.aggregate { c.n_unpriced } else { 1 };
        match unpriced.iter_mut().find(|u| u.0 == name) { Some(u) => u.1 += add, None => unpriced.push((name, add, why, c.aggregate)) }
    }
    let n_calls: i64 = calls.iter().map(|c| if c.aggregate { c.n } else { 1 }).sum();
    let mut bands = vec![];
    let mut lo = 0;
    for hi in BANDS.iter().map(|x| Some(*x)).chain([None]) {
        let inb: Vec<&&Call> = priced.iter().filter(|c| c.context >= lo && hi.is_none_or(|h| c.context < h)).collect();
        if !inb.is_empty() {
            bands.push(obj(vec![("from", n(lo)), ("to", hi.map_or(Json::Null, n)), ("calls", n(inb.len() as i64)),
                ("usd_per_call", Json::Num(psum(inb.iter().map(|c| c.usd)) / inb.len() as f64))]));
        }
        lo = hi.unwrap_or(0);
    }
    let ts: Vec<&str> = calls.iter().flat_map(|c| [c.started.as_deref(), c.ts.as_deref()]).flatten().filter(|t| !t.is_empty()).collect();
    let (first, last) = (ts.iter().min().copied(), ts.iter().max().copied());
    let hours = match (first, last) {
        (Some(a), Some(b)) if ts.len() > 1 => match (ts_ms(a), ts_ms(b)) { (Some(x), Some(y)) => (y - x) as f64 / 1000.0 / 3600.0, _ => 0.0 },
        _ => 0.0,
    };
    let mut models: Vec<(String, i64)> = vec![];
    for c in calls { match models.iter_mut().find(|m| m.0 == c.model) { Some(m) => m.1 += 1, None => models.push((c.model.clone(), 1)) } }
    let reread: f64 = psum(priced.iter().map(|c| c.usd_reread));
    let np: i64 = priced.iter().map(|c| if c.aggregate { c.n - c.n_unpriced } else { 1 }).sum();
    let tok = |i: usize| n(calls.iter().map(|c| c.tok[i]).sum());
    let mut provs: Vec<&str> = calls.iter().map(prov).collect();
    provs.sort(); provs.dedup();
    let mut price_list = vec![];
    for p in provs { let pt = prices.get("providers").get(p); if !pt.is_null() { price_list.push((p.to_string(), obj(vec![("source", pt.get("source").clone()), ("fetched", pt.get("fetched").clone())]))); } }
    let session = path.map(|p| ad.stem(p)).unwrap_or_else(|| calls.first().map_or("?".into(), |c| c.session.clone()));
    obj(vec![
        ("source", st(ad.name())), ("session", st(&session)), ("title", st(&path.map(|p| ad.title(p)).unwrap_or_default())),
        ("first", first.map_or(Json::Null, st)), ("last", last.map_or(Json::Null, st)), ("hours", Json::Num(rnd(hours, 2))),
        ("calls", n(n_calls)), ("priced_calls", n(np)),
        ("usd", Json::Num(rnd(total, 4))), ("usd_at_most", Json::Num(rnd(psum(calls.iter().map(|c| c.usd_at_most)).max(total), 4))), ("usd_reread", Json::Num(rnd(reread, 4))),
        ("reread_share", Json::Num(if total != 0.0 { rnd(reread / total, 4) } else { 0.0 })),
        ("usd_per_call", Json::Num(if np > 0 { rnd(total / np as f64, 4) } else { 0.0 })),
        ("last_call_usd", Json::Num(priced.last().map_or(0.0, |c| rnd(if c.aggregate { c.usd_last } else { c.usd }, 4)))),
        ("context_last", n(priced.last().map(|c| c.context).or_else(|| calls.last().map(|c| c.context)).unwrap_or(0))),
        ("context_avg", n(if calls.is_empty() { 0 } else { (calls.iter().map(|c| c.context).sum::<i64>() as f64 / calls.len() as f64) as i64 })),
        ("tokens", obj(vec![("input", tok(0)), ("cache_write_5m", tok(1)), ("cache_write_1h", tok(2)), ("cache_read", tok(3)), ("output", tok(4))])),
        ("by_context", Json::Arr(bands)),
        ("models", Json::Obj(models.into_iter().map(|(m, c)| (m, n(c))).collect())),
        ("unpriced", Json::Obj(unpriced.into_iter().map(|(m, c, r, ag)| { let mut o = vec![("calls", n(c)), ("reason", st(&r))]; if ag { o.push(("aggregate", Json::Bool(true))); } (m, obj(o)) }).collect())),
        ("prices", Json::Obj(price_list)),
    ])
}

fn f(j: &Json, k: &str) -> f64 { j.get(k).num().unwrap_or(0.0) }
fn i(j: &Json, k: &str) -> i64 { j.get(k).num().unwrap_or(0.0) as i64 }

fn report(s: &Json, calls: &[Call], show_calls: bool, warn: Option<f64>, w: &mut String) {
    let mut head = format!("{} {}", s.get("source").s(), cut(s.get("session").s(), 8));
    if !s.get("title").s().is_empty() { head += &format!("  \"{}\"", s.get("title").s()); }
    let mut when = String::new();
    if let (Some(a), Some(b)) = (s.get("first").str(), s.get("last").str()) {
        let end = if b.get(..10) == a.get(..10) { b.get(11..16).unwrap_or("").to_string() } else { cut(b, 16).replace('T', " ") };
        when = format!("  {} -> {end} UTC ({:.1} h)", cut(a, 16).replace('T', " "), f(s, "hours"));
    }
    *w += &format!("{head}{when}\n");
    let nc = if i(s, "priced_calls") == i(s, "calls") { format!("{} calls", i(s, "calls")) } else { format!("{} calls ({} priced)", i(s, "calls"), i(s, "priced_calls")) };
    *w += &format!("  {nc}, cost ${}, on average ${:.3} per priced call; the last call cost ${:.3} and sent {} tokens\n",
        cost_words(s), f(s, "usd_per_call"), f(s, "last_call_usd"), k(i(s, "context_last")));
    if f(s, "usd") != 0.0 {
        *w += &format!("  re-reading old context (cache reads): ${:.2} = {}% of the cost\n", f(s, "usd_reread"), (100.0 * f(s, "reread_share")).round_ties_even() as i64);
    }
    let bands = s.get("by_context").arr();
    if bands.len() > 1 || (!bands.is_empty() && show_calls) {
        *w += "  cost per call by how much conversation was sent with it:\n";
        for b in bands {
            let rng = if b.get("to").is_null() { format!("{}+", k(i(b, "from"))) } else { format!("{}-{}", k(i(b, "from")), k(i(b, "to"))) };
            *w += &format!("    {rng:<10} {:>5} calls  ${:.3} per call\n", i(b, "calls"), f(b, "usd_per_call"));
        }
    }
    let mut up: Vec<(&String, &Json)> = match s.get("unpriced") { Json::Obj(v) => v.iter().map(|(a, b)| (a, b)).collect(), _ => vec![] };
    up.sort_by(|a, b| a.0.cmp(b.0));
    for (m, u) in up {
        if matches!(u.get("aggregate"), Json::Bool(true)) {
            *w += &format!("  NOT PRICED: {} call(s) in a session that used {m} ({}); the total is a lower bound. Only session totals are kept, so --assume cannot price them.\n", i(u, "calls"), u.get("reason").s());
            continue;
        }
        *w += &format!("  NOT PRICED: {} call(s) on {m} ({}); not in the total. Price it as a public model with --assume {m}=<public-name> if you know which one it is.\n", i(u, "calls"), u.get("reason").s());
    }
    if s.get("source").s() == "antigravity" && matches!(s.get("models"), Json::Obj(m) if m.iter().any(|(k, _)| k.starts_with("claude"))) {
        *w += "  note: Antigravity does not record cache writes; for Claude the total is a lower bound.\n";
    }
    if let Json::Obj(ps) = s.get("prices") {
        for (p, v) in ps { *w += &format!("  prices: {p} as of {}, {}\n", v.get("fetched").text(), v.get("source").text()); }
    }
    if show_calls && !calls.is_empty() {
        *w += &format!("  {:>5} {:<19} {:<26} {:>8} {:>7} {:>9} {:>10} {:>6}\n", "#", "time (UTC)", "model", "context", "output", "call $", "running $", "reread");
        let mut run = 0.0;
        for (n, c) in calls.iter().enumerate() {
            run += c.usd;
            let share = if c.usd != 0.0 { format!("{}%", (100.0 * c.usd_reread / c.usd).round_ties_even() as i64) } else { "-".into() };
            let cost = if c.priced { format!("{:.4}", c.usd) } else { "unpriced".into() };
            *w += &format!("  {:>5} {:<19} {:<26} {:>8} {:>7} {:>9} {:>10.2} {:>6}\n", n + 1, cut(c.ts.as_deref().unwrap_or(""), 19).replace('T', " "),
                cut(&c.model, 26), k(c.context), k(c.tok[4]), cost, run, share);
        }
    }
    if let Some(t) = warn { if f(s, "usd_at_most") >= t { warning(s, t, w); } }
}

/// 305.98, or when models have no price yet: 305.98 (at most $612.40 with 2,522 calls of models that have no price yet: x).
fn cost_words(s: &Json) -> String {
    let (usd, most) = (f(s, "usd"), f(s, "usd_at_most"));
    let names: Vec<(&String, &Json)> = match s.get("unpriced") { Json::Obj(v) => { let mut v: Vec<_> = v.iter().map(|(a, b)| (a, b)).collect(); v.sort_by(|a, b| a.0.cmp(b.0)); v } _ => vec![] };
    if most <= usd || names.is_empty() { return format!("{usd:.2}"); }
    let calls: i64 = names.iter().map(|(_, u)| i(u, "calls")).sum();
    let digits = calls.to_string();
    let mut grouped = String::new();
    for (j, ch) in digits.chars().enumerate() { if j > 0 && (digits.len() - j) % 3 == 0 { grouped.push(','); } grouped.push(ch); }
    format!("{usd:.2} (at most ${most:.2} with {grouped} calls of models that have no price yet: {})", names.iter().map(|(m, _)| m.as_str()).collect::<Vec<_>>().join(", "))
}

/// $3.50, or when a model has no price yet: $0.00 (at most $90.00: a model has no price yet). For one-line reports.
fn dollars(s: &Json) -> String {
    let (usd, most) = (format!("{:.2}", f(s, "usd")), format!("{:.2}", f(s, "usd_at_most").max(f(s, "usd"))));
    if usd == most { format!("${usd}") } else { format!("${usd} (at most ${most}: a model has no price yet)") }
}

/// The names of the models with no price in one summary.
fn unpriced_names(s: &Json) -> Vec<String> {
    match s.get("unpriced") { Json::Obj(u) => u.iter().map(|(m, _)| m.clone()).collect(), _ => vec![] }
}

fn names_json(v: &std::collections::BTreeSet<String>) -> Json { Json::Arr(v.iter().map(|m| st(m)).collect()) }

fn warning(s: &Json, t: f64, w: &mut String) {
    let bar = "!".repeat(72);
    *w += &format!("\x07{bar}\n!!! COST WARNING: this session has passed ${t:.2}; it has cost ${} so far.\n\
!!! Every call now sends {} tokens again and costs about ${:.3}.\n\
!!! Finish this job, write a short handover, and start a fresh session:\n\
!!! a fresh session sends far less with every call.\n{bar}\n", cost_words(s), k(i(s, "context_last")), f(s, "last_call_usd"));
}

fn in_window(c: &Call, since: Option<When>, until: Option<When>) -> bool {
    if since.is_none() && until.is_none() { return true; }
    let Some(t) = c.ts.as_deref().and_then(ts_ms) else { return false };
    since.is_none_or(|s| t >= s.ms) && until.is_none_or(|u| t < u.ms)
}

pub fn measure(ad: &Ad, path: &Path, prices: &Json, assume: &BTreeMap<String, String>, since: Option<When>, until: Option<When>) -> (Vec<Call>, Json) {
    let mut calls: Vec<Call> = ad.read(path, &mut ReadState::default()).into_iter().filter(|c| in_window(c, since, until)).collect();
    for c in &mut calls { price_call(c, prices, assume); }
    let s = summarize(&calls, ad, Some(path), prices);
    (calls, s)
}

fn touched_since(ad: &Ad, since: When) -> Vec<PathBuf> {
    ad.sessions().into_iter().filter(|s| ad.mtime(s).duration_since(UNIX_EPOCH).map_or(false, |d| d.as_secs_f64() * 1000.0 >= since.ms as f64)).collect()
}

fn push(s: &mut Json, k: &str, v: Json) { if let Json::Obj(o) = s { o.push((k.to_string(), v)); } }

// ---------- `ga session-cost` ----------

struct Args { pos: Vec<String>, flags: HashSet<String>, vals: HashMap<String, Vec<String>> }

fn parse(args: &[String], with_value: &[&str], bare: &[&str], optional_num: &[&str]) -> Result<Args, (u8, String)> {
    let mut a = Args { pos: vec![], flags: HashSet::new(), vals: HashMap::new() };
    let mut it = args.iter().peekable();
    while let Some(x) = it.next() {
        let (name, inline) = match x.split_once('=') { Some((l, r)) if x.starts_with("--") => (l.to_string(), Some(r.to_string())), _ => (x.clone(), None) };
        if with_value.contains(&name.as_str()) {
            let v = match inline { Some(v) => v, None => it.next().cloned().ok_or((2, format!("{name} needs a value")))? };
            a.vals.entry(name).or_default().push(v);
        } else if optional_num.contains(&name.as_str()) {
            a.flags.insert(name.clone());
            let v = match inline {
                Some(v) => Some(v),
                None => match it.peek() { Some(p) if p.parse::<i64>().is_ok() => it.next().cloned(), _ => None },
            };
            if let Some(v) = v { a.vals.entry(name).or_default().push(v); }
        } else if bare.contains(&name.as_str()) {
            a.flags.insert(name);
        } else if x.starts_with("--") {
            return Err((2, format!("unknown option {x}")));
        } else {
            a.pos.push(x.clone());
        }
    }
    Ok(a)
}

impl Args {
    fn one(&self, k: &str) -> Option<&str> { self.vals.get(k).and_then(|v| v.last()).map(String::as_str) }
    fn num(&self, k: &str) -> Result<Option<f64>, (u8, String)> {
        self.one(k).map(|v| v.parse::<f64>().map_err(|_| (2, format!("{k}: {v} is not a number")))).transpose()
    }
    fn has(&self, k: &str) -> bool { self.flags.contains(k) }
}

fn window(a: &Args) -> Result<(Option<When>, Option<When>), (u8, String)> {
    let w = |k: &str| a.one(k).map(|v| when(v).ok_or((2, format!("--since/--until: {v} is not a date (use YYYY-MM-DD or an ISO time)")))).transpose();
    Ok((w("--since")?, w("--until")?))
}

fn out(text: &str) { let mut o = std::io::stdout().lock(); let _ = o.write_all(text.as_bytes()); let _ = o.flush(); }

pub fn session_cost(args: &[String]) -> Res {
    let a = parse(args, &["--source", "--interval", "--polls", "--warn-usd", "--assume", "--since", "--until", "--prices"],
        &["--live", "--calls", "--json", "--doctor", "--facts"], &["--list"])?;
    let source = a.one("--source").unwrap_or("all");
    if source != "all" && !sources::NAMES.contains(&source) { return Err((2, format!("--source: {source} is not a known source"))); }
    let prices_path = find_prices(a.one("--prices").map(Path::new));
    let ads = sources::adapters_for(source);
    if a.has("--doctor") { return Ok(doctor(prices_path.as_deref(), &sources::adapters_for("all"))); }
    if a.has("--live") && a.has("--json") { return Err((2, "--live prints text as calls land; --json is for a finished measurement".into())); }
    let (since, until) = window(&a)?;
    let mut assume = BTreeMap::new();
    for x in a.vals.get("--assume").into_iter().flatten() {
        let (k, v) = x.split_once('=').ok_or((2, "--assume takes NAME=PUBLIC".to_string()))?;
        assume.insert(k.trim().to_string(), v.trim().to_string());
    }
    let warn = a.num("--warn-usd")?;
    let pp = prices_path.ok_or((2, "no price table: pass --prices FILE (fieldkit/tokens/prices.json)".to_string()))?;
    let prices = load_prices(&pp).map_err(|e| (1, e))?;
    if a.has("--live") {
        let pinned = match a.pos.first() {
            Some(x) => Some(sources::resolve(x, &ads).ok_or((2, format!("session_cost: not found: {x}")))?),
            None => None,
        };
        let interval = a.num("--interval")?.unwrap_or(5.0).max(0.0);
        let polls = a.num("--polls")?.unwrap_or(0.0) as u64;
        return Ok(live(&ads, pinned, interval, warn, &assume, polls, &prices));
    }
    let mut targets: Vec<(usize, PathBuf)> = vec![];
    if a.has("--list") {
        let nn = a.one("--list").map(|v| v.parse::<usize>().map_err(|_| (2, "--list N: N is a number".to_string()))).transpose()?.unwrap_or(5);
        for (ix, ad) in ads.iter().enumerate() { targets.extend(ad.sessions().into_iter().take(nn).map(|p| (ix, p))); }
    }
    for x in &a.pos { targets.push(sources::resolve(x, &ads).ok_or((2, format!("session_cost: not found: {x}")))?); }
    if let Some(s) = since { if targets.is_empty() {
        for (ix, ad) in ads.iter().enumerate() { targets.extend(touched_since(ad, s).into_iter().map(|p| (ix, p))); }
        if targets.is_empty() { return Ok(0); }
    } }
    if targets.is_empty() {
        targets.push(sources::newest(&ads).ok_or((2, "session_cost: no sessions found (run --doctor)".to_string()))?);
    }
    if a.has("--facts") {
        // after a read, what the rotation and hand-over readers ask of the source: one JSON object per session
        for (ix, path) in targets {
            let mut st = ReadState::default();
            let _ = ads[ix].read(&path, &mut st);
            out(&format!("{}\n", ads[ix].facts(&path, &st).dump()));
        }
        return Ok(0);
    }
    let mut over = false;
    for (ix, path) in targets {
        let (calls, mut s) = measure(&ads[ix], &path, &prices, &assume, since, until);
        if (since.is_some() || until.is_some()) && calls.is_empty() { continue; }
        if since.is_some() || until.is_some() {
            push(&mut s, "since", since.map_or(Json::Null, |x| st(&iso(x))));
            push(&mut s, "until", until.map_or(Json::Null, |x| st(&iso(x))));
        }
        if !assume.is_empty() { push(&mut s, "assumed", Json::Obj(assume.iter().map(|(k, v)| (k.clone(), st(v))).collect())); }
        over = over || warn.is_some_and(|t| f(&s, "usd_at_most") >= t);   // no price yet never counts as 0
        if a.has("--json") {
            if a.has("--calls") { push(&mut s, "call_list", Json::Arr(calls.iter().map(call_json).collect())); }
            out(&format!("{}\n", s.dump()));
        } else {
            let mut w = String::new();
            report(&s, &calls, a.has("--calls"), warn, &mut w);
            for (k, v) in &assume { w += &format!("  assumed: {k} priced as {v} (your --assume, not a published price for that name)\n"); }
            w.push('\n');
            out(&w);
        }
    }
    Ok(if over { 3 } else { 0 })
}

fn clock() -> String {
    let w = now_local();
    let r = (w.ms + w.off * 1000).rem_euclid(86_400_000) / 1000;
    format!("{:02}:{:02}:{:02}", r / 3600, r % 3600 / 60, r % 60)
}

fn live(ads: &[Ad], pinned: Option<(usize, PathBuf)>, interval: f64, warn: Option<f64>, assume: &BTreeMap<String, String>, polls: u64, prices: &Json) -> u8 {
    let (mut cur, mut state, mut calls, mut warned, mut n): (Option<(usize, PathBuf)>, ReadState, Vec<Call>, i64, u64) = (None, ReadState::default(), vec![], 0, 0);
    loop {
        let target = pinned.clone().or_else(|| sources::newest(ads));
        if let Some(t) = target { if cur.as_ref() != Some(&t) {
            out(&format!("following {} session {} ({})\n", ads[t.0].name(), ads[t.0].stem(&t.1), t.1.display()));
            cur = Some(t); state = ReadState::default(); calls.clear(); warned = 0;
        } }
        if let Some((ix, p)) = &cur {
            let ad = &ads[*ix];
            let mut new = ad.read(p, &mut state);
            for c in &mut new { price_call(c, prices, assume); }
            if let Some(last) = new.last().cloned() {
                // a session total replaces the one read before; adding them counted the session twice
                if new[0].aggregate { calls = new.clone(); } else { calls.extend(new.iter().cloned()); }
                let s = summarize(&calls, ad, Some(p), prices);
                let mut w = format!("{}  {} {}  {} calls  ${}  (last call ${:.3}, sent {}, {}% of the cost is re-reading)\n",
                    clock(), ad.name(), cut(&ad.stem(p), 8), i(&s, "calls"), cost_words(&s), last.usd, k(last.context), (100.0 * f(&s, "reread_share")).round_ties_even() as i64);
                let bad: Vec<&Call> = new.iter().filter(|c| !c.priced).collect();
                if !bad.is_empty() {
                    let names: std::collections::BTreeSet<&str> = bad.iter().map(|c| c.model.as_str()).collect();
                    w += &format!("  ({} new call(s) not priced: {})\n", bad.len(), names.into_iter().collect::<Vec<_>>().join(", "));
                }
                if let Some(t) = warn.filter(|t| *t > 0.0) {
                    if f(&s, "usd_at_most") >= t * (warned + 1) as f64 {
                        warned = (f(&s, "usd_at_most") / t).floor() as i64;
                        warning(&s, t * warned as f64, &mut w);
                    }
                }
                out(&w);
            }
        }
        n += 1;
        if polls > 0 && n >= polls { return 0; }
        std::thread::sleep(Duration::from_secs_f64(interval));
    }
}

fn doctor(prices: Option<&Path>, ads: &[Ad]) -> u8 {
    let mut ok = true;
    let mut w = format!("session-cost (Rust, gorilla-audit {}) doctor\n", env!("CARGO_PKG_VERSION"));
    match prices.ok_or_else(|| "prices.json: not found (pass --prices FILE)".to_string()).and_then(load_prices) {
        Ok(p) => {
            if let Json::Obj(ps) = p.get("providers") {
                for (k, v) in ps {
                    let nm = match v.get("models") { Json::Obj(m) => m.len(), _ => 0 };
                    w += &format!("  [ok] prices {k:<20} {nm:>2} models, fetched {}, {}\n", v.get("fetched").text(), v.get("source").text());
                }
            }
        }
        Err(e) => { ok = false; w += &format!("  [--] {e}\n"); }
    }
    for ad in ads {
        let s = ad.sessions();
        w += &format!("  [{}] {:<12} {} session(s) under {}\n", if s.is_empty() { ".." } else { "ok" }, ad.name(), s.len(), ad.root().display());
    }
    w += "  standard library only; reads files; writes nothing; no network\n";
    out(&w);
    if ok { 0 } else { 1 }
}

// ---------- `ga cost-report` (fk cost report) ----------

fn days_in(since: When, until: When) -> Vec<String> {
    let first = local_date(since.ms);
    let last = local_date(until.ms - 1);
    let day = |s: &str| days_from_civil(s[0..4].parse().unwrap_or(1970), s[5..7].parse().unwrap_or(1), s[8..10].parse().unwrap_or(1));
    (day(&first)..=day(&last)).map(|d| { let (y, m, dd) = civil(d); format!("{y:04}-{m:02}-{dd:02}") }).collect()
}

fn sorted_obj(m: &BTreeMap<String, f64>) -> Json { Json::Obj(m.iter().map(|(k, v)| (k.clone(), Json::Num(rnd(*v, 2)))).collect()) }

pub fn measure_window(ads: &[Ad], prices: &Json, since: When, until: When, machine: &str) -> Json {
    struct Day { usd: f64, by: BTreeMap<String, f64>, sessions: i64 }
    let names = days_in(since, until);
    let mut days: Vec<(String, Day)> = names.into_iter().map(|d| (d, Day { usd: 0.0, by: BTreeMap::new(), sessions: 0 })).collect();
    let (mut unpriced, mut sessions, mut fetched) = (0i64, 0i64, BTreeMap::new());
    let (mut at_most, mut models) = (0.0, std::collections::BTreeSet::new());
    let none = BTreeMap::new();
    for (ad, path) in ads.iter().flat_map(|ad| touched_since(ad, since).into_iter().map(move |p| (ad, p))) {
        let (calls, s) = measure(ad, &path, prices, &none, Some(since), Some(until));
        if calls.is_empty() { continue; }
        sessions += 1;
        at_most += f(&s, "usd_at_most");
        models.extend(unpriced_names(&s));
        if let Json::Obj(u) = s.get("unpriced") { unpriced += u.iter().map(|(_, v)| i(v, "calls")).sum::<i64>(); }
        if let Json::Obj(p) = s.get("prices") { for (k, v) in p { fetched.insert(k.clone(), v.get("fetched").clone()); } }
        let mut seen = HashSet::new();
        for c in calls.iter().filter(|c| c.priced) {
            let Some(t) = c.ts.as_deref().and_then(ts_ms) else { continue };
            let ld = local_date(t);
            let Some(ix) = days.iter().position(|d| d.0 == ld) else { continue };
            let d = &mut days[ix].1;
            d.usd += c.usd;
            *d.by.entry(src(c).to_string()).or_insert(0.0) += c.usd;
            if seen.insert(ix) { d.sessions += 1; }
        }
    }
    let mut by = BTreeMap::new();
    let mut total = 0.0;
    let mut dj = vec![];
    for (name, d) in &days {
        let u = rnd(d.usd, 2);
        total += u;
        for (k, v) in &d.by { *by.entry(k.clone()).or_insert(0.0) += v; }
        dj.push((name.clone(), obj(vec![("usd", Json::Num(u)), ("by_source", sorted_obj(&d.by)), ("sessions", n(d.sessions))])));
    }
    obj(vec![("kind", st("cost-report")), ("machine", st(machine)), ("since", st(&iso(since))), ("until", st(&iso(until))),
        ("usd", Json::Num(rnd(total, 2))), ("by_source", sorted_obj(&by)), ("sessions", n(sessions)), ("unpriced_calls", n(unpriced)),
        ("usd_at_most", Json::Num(rnd(at_most, 2))), ("unpriced_models", names_json(&models)),
        ("prices_fetched", Json::Obj(fetched.into_iter().collect())), ("days", Json::Obj(dj))])
}

/// One file's JSON -> the days it vouches for (cost report --json or cost daily --json).
fn peer_days(d: &Json) -> Vec<(String, f64)> {
    if d.get("kind").s() == "cost-report" {
        if let Json::Obj(ds) = d.get("days") { return ds.iter().filter_map(|(k, v)| v.get("usd").num().map(|u| (k.clone(), u))).collect(); }
    }
    match (d.get("date").str(), d.get("usd").num()) { (Some(day), Some(u)) => vec![(day.to_string(), u)], _ => vec![] }
}

pub fn peer_numbers(wanted: &[String], mine: &str, files: &[PathBuf]) -> (String, BTreeMap<String, (f64, String)>) {
    let (mut machine, mut got) = (String::new(), BTreeMap::new());
    for fpath in files {
        let Some(d) = fs::read_to_string(fpath).ok().and_then(|t| json::parse(&t).ok()) else { continue };
        if !matches!(d, Json::Obj(_)) { continue; }
        let m = d.get("machine").s();
        if (!d.get("machine").is_null() && m == mine) || (!machine.is_empty() && m != machine) { continue; }
        for (day, u) in peer_days(&d) {
            if wanted.contains(&day) && !got.contains_key(&day) {
                got.insert(day, (rnd(u, 2), fpath.display().to_string()));
                if machine.is_empty() { machine = if m.is_empty() { "other".into() } else { m.to_string() }; }
            }
        }
    }
    (machine, got)
}

pub fn combine(mine: &Json, peer_machine: &str, peer: &BTreeMap<String, (f64, String)>, bill: Option<f64>) -> Json {
    let mut days = vec![];
    let mut missing = vec![];
    if let Json::Obj(ds) = mine.get("days") {
        for (day, m) in ds {
            let mut row = vec![("mine", m.get("usd").clone()), ("by_source", m.get("by_source").clone())];
            match peer.get(day) {
                Some((u, file)) => {
                    row.push(("peer", Json::Num(*u)));
                    row.push(("both", Json::Num(rnd(f(m, "usd") + u, 2))));
                    row.push(("peer_file", st(file)));
                }
                None => { row.push(("peer", Json::Null)); row.push(("both", Json::Null)); missing.push(st(day)); }
            }
            days.push((day.clone(), obj(row)));
        }
    }
    let usd_peer = rnd(peer.values().map(|v| v.0).sum(), 2);
    let both = rnd(f(mine, "usd") + usd_peer, 2);
    let complete = missing.is_empty();
    let b = bill.map_or(Json::Null, |bill| obj(vec![("usd", Json::Num(rnd(bill, 2))), ("api_equivalent", Json::Num(both)), ("gap", Json::Num(rnd(bill - both, 2))),
        ("seen_share", if bill != 0.0 { Json::Num(rnd(both / bill, 4)) } else { Json::Null }), ("complete", Json::Bool(complete))]));
    obj(vec![("since", mine.get("since").clone()), ("until", mine.get("until").clone()), ("machine", mine.get("machine").clone()), ("peer_machine", st(peer_machine)),
        ("days", Json::Obj(days)), ("usd_mine", mine.get("usd").clone()), ("usd_peer", Json::Num(usd_peer)), ("peer_days_missing", Json::Arr(missing)),
        ("by_source_mine", mine.get("by_source").clone()), ("unpriced_calls", mine.get("unpriced_calls").clone()),
        ("usd_at_most_mine", Json::Num(f(mine, "usd_at_most").max(f(mine, "usd")))),
        ("unpriced_models", match mine.get("unpriced_models") { Json::Null => Json::Arr(vec![]), v => v.clone() }), ("prices_fetched", mine.get("prices_fetched").clone()),
        ("usd_both", Json::Num(both)), ("bill", b)])
}

pub fn report_text(r: &Json) -> String {
    let me = Some(r.get("machine").s()).filter(|s| !s.is_empty()).unwrap_or("this machine");
    let peer = Some(r.get("peer_machine").s()).filter(|s| !s.is_empty()).unwrap_or("other machine");
    let mut o = vec![format!("cost report {} .. {} (local days; until exclusive)", cut(r.get("since").s(), 10), cut(r.get("until").s(), 16))];
    if let Json::Obj(ds) = r.get("days") {
        for (day, row) in ds {
            let src = match row.get("by_source") { Json::Obj(v) if !v.is_empty() => v.iter().map(|(k, x)| format!("{k} ${:.2}", x.num().unwrap_or(0.0))).collect::<Vec<_>>().join(", "), _ => "nothing".into() };
            let p = if row.get("peer").is_null() { format!("{peer}: not over the cable") } else { format!("{peer} ${:.2}; both ${:.2}", f(row, "peer"), f(row, "both")) };
            o.push(format!("  {day}  {me} ${:.2} ({src})  {p}", f(row, "mine")));
        }
    }
    let mut tot = format!("  total  {me} ${:.2}", f(r, "usd_mine"));
    if !r.get("peer_machine").s().is_empty() { tot += &format!("  {peer} ${:.2}  both ${:.2}", f(r, "usd_peer"), f(r, "usd_both")); }
    if r.get("peer_machine").s().is_empty() {
        tot += &format!("  ({} not counted: no cable)", Some(r.get("peer_name").s()).filter(|s| !s.is_empty()).unwrap_or("the other machine"));
    }
    let miss: Vec<&str> = r.get("peer_days_missing").arr().iter().map(|x| x.s()).collect();
    if !miss.is_empty() { tot += &format!("  (the other machine's numbers are missing for {})", miss.join(", ")); }
    o.push(tot);
    if i(r, "unpriced_calls") > 0 {
        let most = if f(r, "usd_at_most_mine") > f(r, "usd_mine") {
            format!("; counted at most, this machine is ${:.2} ({})", f(r, "usd_at_most_mine"), r.get("unpriced_models").arr().iter().map(|m| m.s()).collect::<Vec<_>>().join(", "))
        } else { String::new() };
        o.push(format!("  {} call(s) on models without a price are not in these dollars{most}", i(r, "unpriced_calls")));
    }
    if let Json::Obj(p) = r.get("prices_fetched") {
        if !p.is_empty() {
            let mut v: Vec<String> = p.iter().map(|(k, x)| format!("{k} {}", x.text())).collect();
            v.sort();
            o.push(format!("  prices as read: {}", v.join(", ")));
        }
    }
    let b = r.get("bill");
    if !b.is_null() {
        o.push(format!("  bill ${:.2} against API-equivalent ${:.2}: gap ${:.2}{}{}", f(b, "usd"), f(b, "api_equivalent"), f(b, "gap"),
            if b.get("seen_share").is_null() { String::new() } else { format!(" (the report sees {:.0}% of the bill)", 100.0 * f(b, "seen_share")) },
            if matches!(b.get("complete"), Json::Bool(true)) { "" } else { "; INCOMPLETE: a machine's days are missing" }));
    }
    o.join("\n")
}

/// Where a cost JSON put over the cable lands, newest first: the link's received/ folder, then each scratch
/// link-* folder (the old reader's peer_candidates).
pub fn peer_candidates() -> Vec<PathBuf> {
    let home = std::env::var_os(if cfg!(windows) { "USERPROFILE" } else { "HOME" }).or_else(|| std::env::var_os("HOME")).map(PathBuf::from).unwrap_or_default();
    let link = std::env::var_os("FIELDKIT_LINK_HOME").filter(|v| !v.is_empty()).map(PathBuf::from).unwrap_or_else(|| home.join(".fieldkit").join("link"));
    let scratch = std::env::var_os("FIELDKIT_SCRATCH_ROOT").filter(|v| !v.is_empty()).map(PathBuf::from).unwrap_or_else(|| {
        if cfg!(windows) { PathBuf::from(r"C:\fk-scratch") }
        else if cfg!(target_os = "macos") { home.join("Library").join("Caches").join("fieldkit-scratch") }
        else { std::env::var_os("XDG_CACHE_HOME").filter(|v| !v.is_empty()).map(PathBuf::from).unwrap_or_else(|| home.join(".cache")).join("fieldkit-scratch") }
    });
    let mut places = vec![link.join("received")];
    let mut links: Vec<PathBuf> = fs::read_dir(&scratch).into_iter().flatten().flatten().map(|e| e.path())
        .filter(|p| p.file_name().is_some_and(|n| n.to_string_lossy().starts_with("link-"))).collect();
    links.sort();
    places.extend(links);
    let mut files: Vec<PathBuf> = vec![];
    for d in places.iter().filter(|d| d.is_dir()) {
        for pre in ["cost-report-", "cost-daily-"] {
            let mut part: Vec<PathBuf> = fs::read_dir(d).into_iter().flatten().flatten().map(|e| e.path())
                .filter(|p| p.is_file() && p.file_name().is_some_and(|n| { let n = n.to_string_lossy(); n.starts_with(pre) && n.ends_with(".json") })).collect();
            part.sort();
            files.extend(part);
        }
    }
    files.sort_by_key(|p| std::cmp::Reverse(mtime(p)));
    files
}

pub fn cost_report(args: &[String]) -> Res {
    let a = parse(args, &["--since", "--until", "--peer", "--bill", "--prices", "--machine", "--peer-name"], &["--json", "--mine"], &[])?;
    let since = when(a.one("--since").ok_or((2, "--since is required (YYYY-MM-DD or an ISO time)".to_string()))?)
        .ok_or((2, "--since/--until: not a date (use YYYY-MM-DD or an ISO time)".to_string()))?;
    let until = match a.one("--until") { Some(u) => when(u).ok_or((2, "--since/--until: not a date (use YYYY-MM-DD or an ISO time)".to_string()))?, None => now_local() };
    if until.ms <= since.ms { return Err((2, "--until must be after --since".into())); }
    let bill = a.num("--bill")?;
    if bill.is_some_and(|b| b < 0.0) { return Err((2, "--bill: a bill is not negative".into())); }
    let peers: Vec<PathBuf> = a.vals.get("--peer").into_iter().flatten().map(PathBuf::from).collect();
    let missing: Vec<String> = peers.iter().filter(|p| !p.is_file()).map(|p| p.display().to_string()).collect();
    if !missing.is_empty() { return Err((2, format!("cost: not found: {}", missing.join(", ")))); }
    let pp = find_prices(a.one("--prices").map(Path::new)).ok_or((2, "no price table: pass --prices FILE (fieldkit/tokens/prices.json)".to_string()))?;
    let prices = load_prices(&pp).map_err(|e| (1, e))?;
    let mine = measure_window(&sources::adapters_for("all"), &prices, since, until, a.one("--machine").unwrap_or(""));
    if a.has("--mine") {
        out(&format!("{}\n", if a.has("--json") { mine.dump() } else { report_text(&combine(&mine, "", &BTreeMap::new(), None)) }));
        return Ok(0);
    }
    let wanted: Vec<String> = mine.get("days").keys().into_iter().map(str::to_string).collect();
    let files = if peers.is_empty() { peer_candidates() } else { peers };
    let (pm, peer) = peer_numbers(&wanted, mine.get("machine").s(), &files);
    let mut r = combine(&mine, &pm, &peer, bill);
    push(&mut r, "peer_measured_at", Json::Null);
    push(&mut r, "peer_name", st(a.one("--peer-name").unwrap_or("")));
    out(&format!("{}\n", if a.has("--json") { r.dump() } else { report_text(&r) }));
    Ok(0)
}

#[cfg(test)]
mod tests {
    use super::*;

    const PRICES: &str = r#"{"suffixes_stripped":["-thinking"],"providers":{"anthropic":{"source":"page","fetched":"2026-12-01","us_geo_multiplier":1.1,"models":{
        "claude-x":[{"input":3,"output":15,"cache_read":0.3,"cache_write_5m":3.75,"cache_write_1h":6,"over":{"prompt_tokens":200000,"input":6,"output":22.5,"cache_read":0.6},"fast":{"input":30,"output":150}}],
        "claude-d":[{"to":"2026-06-30","input":1,"output":1,"cache_read":1},{"from":"2026-07-01","input":2,"output":2,"cache_read":2}]}}}}"#;

    fn line(id: &str, model: &str, ts: &str, inp: u64, read: u64, w: u64, w1h: u64, out: u64) -> String {
        format!(r#"{{"type":"assistant","timestamp":"{ts}","message":{{"id":"{id}","model":"{model}","usage":{{"input_tokens":{inp},"cache_read_input_tokens":{read},"cache_creation_input_tokens":{w},"cache_creation":{{"ephemeral_1h_input_tokens":{w1h}}},"output_tokens":{out}}}}}}}"#)
    }

    #[test]
    fn a_call_is_priced_like_the_old_reader() {
        let p = json::parse(PRICES).unwrap();
        let none = BTreeMap::new();
        let mut c = Call { model: "claude-x-thinking".into(), ts: Some("2026-12-01T00:00:00Z".into()), tok: [1000, 0, 0, 0, 100], ..Default::default() };
        price_call(&mut c, &p, &none);
        assert!(c.priced && (c.usd - (1000.0 * 3.0 + 100.0 * 15.0) / 1e6).abs() < 1e-12);
        c.tok = [250_000, 0, 0, 0, 0];
        price_call(&mut c, &p, &none);
        assert!((c.usd - 250_000.0 * 6.0 / 1e6).abs() < 1e-12, "the over tier");
        c.speed = Some("fast".into());
        c.tok = [1000, 0, 0, 1000, 0];
        price_call(&mut c, &p, &none);
        assert!((c.usd - (1000.0 * 30.0 + 1000.0 * 3.0) / 1e6).abs() < 1e-12, "fast mode scales what it does not name");
        let mut d = Call { model: "claude-d".into(), ts: None, tok: [1, 0, 0, 0, 0], ..Default::default() };
        price_call(&mut d, &p, &none);
        assert!(!d.priced && d.reason.contains("depends on the date"));
        let mut u = Call { model: "internal-7".into(), ts: Some("2026-12-01".into()), ..Default::default() };
        price_call(&mut u, &p, &none);
        assert_eq!(u.reason, "no published price for internal-7");
        let mut assume = BTreeMap::new();
        assume.insert("internal-7".to_string(), "claude-x".to_string());
        price_call(&mut u, &p, &assume);
        assert!(u.priced && u.priced_as == "claude-x");
        assert_eq!(canonical_model("Claude-Opus-5-5[1m]", &p), "claude-opus-5-5");
        assert_eq!(canonical_model("claude-sonnet-4-5-20250929", &p), "claude-sonnet-4-5");
    }

    #[test]
    fn a_transcript_is_read_once_per_message_and_a_half_line_waits() {
        let dir = std::env::temp_dir().join(format!("ga-meter-{}", std::process::id()));
        let proj = dir.join("projects").join("p");
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(proj.join("s1").join("subagents")).unwrap();
        let main = proj.join("s1.jsonl");
        let body = [line("a", "claude-x", "2026-12-01T10:00:00Z", 10, 0, 0, 0, 1), line("a", "claude-x", "2026-12-01T10:00:00Z", 10, 0, 0, 0, 1),
            line("b", "<synthetic>", "2026-12-01T10:01:00Z", 1, 0, 0, 0, 1), line("c", "claude-x", "2026-12-01T11:30:00Z", 5, 300, 40, 10, 2)].join("\n");
        fs::write(&main, format!("{body}\n{{\"type\":\"assist")).unwrap();
        fs::write(proj.join("s1").join("subagents").join("x.jsonl"), line("d", "claude-x", "2026-12-01T10:30:00Z", 1, 0, 0, 0, 1) + "\n").unwrap();
        fs::write(proj.join("s1").join("custom-title.json"), r#"{"customTitle":"T"}"#).unwrap();
        let ad = Ad::Claude(Claude { root: dir.join("projects") });
        let p = json::parse(PRICES).unwrap();
        let (calls, s) = measure(&ad, &main, &p, &BTreeMap::new(), None, None);
        assert_eq!(calls.len(), 3);
        assert_eq!(calls[1].tok, [5, 30, 10, 300, 2]);
        assert!(calls[2].sub);
        assert_eq!((i(&s, "calls"), s.get("title").s(), f(&s, "hours")), (3, "T", 1.5));
        let mut st8 = ReadState::default();
        assert_eq!(ad.read(&main, &mut st8).len(), 3);
        assert_eq!(ad.read(&main, &mut st8).len(), 0, "nothing new, and the half line is not read");
        let w = when("2026-12-01T11:00:00Z");
        let (calls, _) = measure(&ad, &main, &p, &BTreeMap::new(), w, None);
        assert_eq!(calls.len(), 1);
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn times_and_numbers_read_like_python() {
        assert_eq!(when("2026-12-01T10:00:00+02:00").unwrap(), When { ms: days_from_civil(2026, 12, 1) * 86_400_000 + 8 * 3_600_000, off: 7200 });
        assert_eq!(iso(When { ms: 0, off: 0 }), "1970-01-01T00:00:00+00:00");
        assert_eq!(iso(when("2026-12-01T10:00:00.5-05:30").unwrap()), "2026-12-01T10:00:00.500000-05:30");
        assert!(when("yesterday").is_none() && when("2026-13-01").is_none());
        assert_eq!((k(2500), k(3500), k(999)), ("2k".to_string(), "4k".to_string(), "999".to_string()));
        assert_eq!(rnd(1.23456, 2), 1.23);
    }

    #[test]
    fn the_report_combines_the_bill_and_the_peer_file() {
        let mine = json::parse(r#"{"kind":"cost-report","machine":"A","since":"2026-12-01T00:00:00+00:00","until":"2026-12-03T00:00:00+00:00","usd":30,"by_source":{"claude-code":30},"sessions":2,"unpriced_calls":0,"prices_fetched":{},"days":{"2026-12-01":{"usd":10,"by_source":{"claude-code":10},"sessions":1},"2026-12-02":{"usd":20,"by_source":{"claude-code":20},"sessions":1}}}"#).unwrap();
        let dir = std::env::temp_dir().join(format!("ga-meter-peer-{}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        let pf = dir.join("cost-daily-B.json");
        fs::write(&pf, r#"{"machine":"B","date":"2026-12-01","usd":5.004}"#).unwrap();
        let (pm, peer) = peer_numbers(&["2026-12-01".into(), "2026-12-02".into()], "A", std::slice::from_ref(&pf));
        assert_eq!((pm.as_str(), peer["2026-12-01"].0), ("B", 5.0));
        let r = combine(&mine, &pm, &peer, Some(70.0));
        assert_eq!((f(&r, "usd_both"), f(r.get("bill"), "gap"), f(r.get("bill"), "seen_share")), (35.0, 35.0, 0.5));
        assert_eq!(r.get("peer_days_missing").arr().len(), 1);
        assert!(report_text(&r).contains("INCOMPLETE"));
        let _ = fs::remove_dir_all(&dir);
    }
}
