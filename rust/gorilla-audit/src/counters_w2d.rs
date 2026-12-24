//! G17.29 wave 2 (the last rows): four small readers of fk metrics, fk refusals and fk kpi that were still Python, now over
//! files named on the command line (no machine path, no network, no AI model). tests/test_session_parity_w2d.py runs the
//! old Python function and these on the same fixture and compares the answers field by field.
//!   metrics net-part --entries FILE --net FILE [--since D] [--until D]     the net log of a window (metrics.net_part)
//!   metrics tasks-part --ledger FILE [--since D] [--until D]               the task ledger of a window (metrics.tasks_part)
//!   refusals blocking --hash H --tasks FILE [--state DIR] [--policy FILE]  the open defect that blocks a brief (refusals.blocking_defect)
//!   kpi sitrep [--state DIR] [--traffic-dir DIR] [--now N]                 the sitrep line from the last pass (kpi.saved_line)

use crate::counters_w2c::{civil_from_days, inside, kline, numstr, ob, parse_dt, pydump, read_text};
use crate::json::{self, Json};
use crate::rx::Rx;
use std::collections::BTreeSet;
use std::path::{Path, PathBuf};

type Fail = (u8, String);

struct A { map: Vec<(String, String)> }

impl A {
    fn of(a: &[String]) -> A {
        let mut map = vec![];
        let mut i = 0;
        while i < a.len() {
            if a[i].starts_with("--") && i + 1 < a.len() { map.push((a[i].clone(), a[i + 1].clone())); i += 2; } else { i += 1; }
        }
        A { map }
    }
    fn get(&self, k: &str) -> Option<&str> { self.map.iter().rev().find(|(n, _)| n == k).map(|(_, v)| v.as_str()) }
    fn need(&self, k: &str) -> Result<&str, Fail> { self.get(k).ok_or((2, format!("{} is needed", k))) }
}

pub fn try_run(a: &[String]) -> Option<Result<u8, Fail>> {
    let cmd = a.first()?.as_str();
    let verb = a.get(1)?.as_str();
    let o = A::of(&a[2..]);
    match (cmd, verb) {
        ("metrics", "net-part") => Some(net_part(&o)),
        ("metrics", "tasks-part") => Some(tasks_part(&o)),
        ("refusals", "blocking") => Some(blocking(&o)),
        ("kpi", "sitrep") => Some(sitrep(&o)),
        _ => None,
    }
}

fn window(o: &A) -> Result<(i64, i64), Fail> {
    let one = |k: &str, d: i64| -> Result<i64, Fail> {
        match o.get(k) { None => Ok(d), Some(s) => parse_dt(s, 0).ok_or((2, format!("{}: use YYYY-MM-DD or an ISO time", k))) }
    };
    Ok((one("--since", i64::MIN)?, one("--until", i64::MAX)?))
}

/// A datetime the way Python's isoformat() writes an aware UTC one.
fn iso(us: i64) -> String {
    let secs = us.div_euclid(1_000_000);
    let frac = us.rem_euclid(1_000_000);
    let (y, m, d) = civil_from_days(secs.div_euclid(86400));
    let t = secs.rem_euclid(86400);
    let base = format!("{:04}-{:02}-{:02}T{:02}:{:02}:{:02}", y, m, d, t / 3600, t % 3600 / 60, t % 60);
    if frac != 0 { format!("{}.{:06}+00:00", base, frac) } else { format!("{}+00:00", base) }
}

fn truthy(v: &Json) -> bool {
    match v { Json::Null => false, Json::Bool(b) => *b, Json::Num(x) => *x != 0.0, Json::Str(s) => !s.is_empty(), Json::Arr(a) => !a.is_empty(), Json::Obj(m) => !m.is_empty() }
}

fn stamp(v: &Json) -> Option<i64> { if truthy(v) { v.str().and_then(|s| parse_dt(s, 0)) } else { None } }

fn file_json(p: &str) -> Result<Json, Fail> {
    let t = read_text(Path::new(p)).ok_or((1, format!("{}: cannot be read", p)))?;
    json::parse(&t).map_err(|e| (1, format!("{}: {}", p, e)))
}

fn net_part(o: &A) -> Result<u8, Fail> {
    let (since, until) = window(o)?;
    let text = read_text(Path::new(o.need("--entries")?)).unwrap_or_default();
    let net = file_json(o.need("--net")?)?;
    let (mut stamps, mut changes, mut stations) = (vec![], vec![], BTreeSet::new());
    for l in text.lines() {
        let Ok(e) = json::parse(l) else { continue };
        if !matches!(e, Json::Obj(_)) { continue; }
        let Some(d) = stamp(e.get("at")) else { continue };
        stamps.push(d);
        if !inside(Some(d), since, until) { continue; }
        if matches!(e.get("kind").s(), "open" | "handover") {
            let t: String = e.get("text").s().chars().take(100).collect();
            changes.push(ob(vec![("at", e.get("at").clone()), ("kind", e.get("kind").clone()), ("epoch", e.get("epoch").clone()), ("text", Json::Str(t))]));
        }
        if e.get("kind").s() == "checkin" && truthy(e.get("from")) { stations.insert(e.get("from").s().to_string()); }
    }
    let machine = |s: &str| s.rsplit_once('@').map(|x| x.1.to_string()).unwrap_or_default();
    let machines: BTreeSet<String> = stations.iter().map(|s| machine(s)).filter(|m| !m.is_empty()).collect();
    let open = net.get("net").s() == "open" && truthy(net.get("zero").get("station"));
    let when = |x: Option<&i64>| x.map_or(Json::Null, |v| Json::Str(iso(*v)));
    let j = ob(vec![
        ("first", when(stamps.iter().min())), ("last", when(stamps.iter().max())),
        ("epoch_now", net.get("epoch").clone()),
        ("zero_now", if open { net.get("zero").get("station").clone() } else { Json::Null }),
        ("zero_changes", Json::Arr(changes)), ("stations", Json::Num(stations.len() as f64)),
        ("machines", Json::Arr(machines.into_iter().map(Json::Str).collect())),
    ]);
    println!("{}", pydump(&j, Some(1)));
    Ok(0)
}

fn bump(m: &mut Vec<(String, f64)>, k: &str) {
    match m.iter_mut().find(|(n, _)| n == k) { Some(e) => e.1 += 1.0, None => m.push((k.to_string(), 1.0)) }
}

fn tasks_part(o: &A) -> Result<u8, Fail> {
    let (since, until) = window(o)?;
    let led = file_json(o.need("--ledger")?)?;
    let (mut total, mut first, mut dev, mut stat): (f64, Option<i64>, Vec<(String, f64)>, Vec<(String, f64)>) = (0.0, None, vec![], vec![]);
    if let Json::Obj(tasks) = &led {
        for (_, t) in tasks {
            let d = stamp(t.get("at"));
            if let Some(x) = d { first = Some(first.map_or(x, |f: i64| f.min(x))); }
            if !inside(d, since, until) { continue; }
            total += 1.0;
            let on = t.get("on");
            let name = if on.is_null() || on.s() == "here" { "here".to_string() } else { numstr(on) };
            bump(&mut dev, &name);
            let s = t.get("status");
            bump(&mut stat, &if truthy(s) { numstr(s) } else { "?".to_string() });
        }
    }
    let m = |v: Vec<(String, f64)>| Json::Obj(v.into_iter().map(|(k, x)| (k, Json::Num(x))).collect());
    let j = ob(vec![("total", Json::Num(total)), ("by_device", m(dev)), ("by_status", m(stat)),
        ("first", first.map_or(Json::Null, |v| Json::Str(iso(v))))]);
    println!("{}", pydump(&j, Some(1)));
    Ok(0)
}

fn squeeze(t: &str) -> String { t.split_whitespace().collect::<Vec<_>>().join(" ") }

/// refusals.is_readonly: every statement of the command is a read, and nothing writes a file.
fn is_readonly(command: &str, pats: &[Rx]) -> bool {
    let c = squeeze(command);
    if c.is_empty() { return false; }
    // WRITES = (?<![0-9&])>{1,2}(?!&) | << | \btee\b | $( | `, after `2>&1`-style and `>/dev/null` redirects are removed
    let cleaned = strip_harmless(&c);
    if writes(&cleaned) { return false; }
    let parts = statements(command);
    !parts.is_empty() && parts.iter().all(|s| { let t = squeeze(s); pats.iter().any(|p| p.starts(&t)) })
}

/// re.sub(r"\d?>&\d|[12]?>\s*/dev/null", "", c)
fn strip_harmless(c: &str) -> String {
    let ch: Vec<char> = c.chars().collect();
    let mut out = String::new();
    let mut i = 0;
    while i < ch.len() {
        // \d?>&\d
        let mut j = i;
        if j < ch.len() && ch[j].is_ascii_digit() { j += 1; }
        if ch.get(j) == Some(&'>') && ch.get(j + 1) == Some(&'&') && ch.get(j + 2).map_or(false, |x| x.is_ascii_digit()) {
            i = j + 3;
            continue;
        }
        // [12]?>\s*/dev/null
        let mut j = i;
        if j < ch.len() && (ch[j] == '1' || ch[j] == '2') { j += 1; }
        if ch.get(j) == Some(&'>') {
            let mut k = j + 1;
            while k < ch.len() && ch[k].is_whitespace() { k += 1; }
            let tail: String = ch[k..].iter().take(9).collect();
            if tail == "/dev/null" { i = k + 9; continue; }
        }
        out.push(ch[i]);
        i += 1;
    }
    out
}

fn writes(c: &str) -> bool {
    let ch: Vec<char> = c.chars().collect();
    for (i, x) in ch.iter().enumerate() {
        match x {
            '`' => return true,
            '$' if ch.get(i + 1) == Some(&'(') => return true,
            '<' if ch.get(i + 1) == Some(&'<') => return true,
            '>' => {
                // (?<![0-9&])>{1,2}(?!&): a '>' not after a digit or '&' and not followed by '&'
                let prev_ok = i == 0 || !(ch[i - 1].is_ascii_digit() || ch[i - 1] == '&');
                if prev_ok && ch.get(i + 1) != Some(&'&') { return true; }
            }
            't' => {
                let word = |c: char| c.is_alphanumeric() || c == '_';
                if ch[i..].iter().take(3).collect::<String>() == "tee" && (i == 0 || !word(ch[i - 1])) && ch.get(i + 3).map_or(true, |c| !word(*c)) { return true; }
            }
            _ => {}
        }
    }
    false
}

/// re.split(r"&&|\|\||;|\||\n", command), parts stripped, empty ones dropped
fn statements(command: &str) -> Vec<String> {
    let ch: Vec<char> = command.chars().collect();
    let (mut out, mut cur, mut i) = (vec![], String::new(), 0);
    while i < ch.len() {
        let two = ch.get(i + 1).copied();
        if (ch[i] == '&' && two == Some('&')) || (ch[i] == '|' && two == Some('|')) {
            out.push(std::mem::take(&mut cur));
            i += 2;
        } else if ch[i] == ';' || ch[i] == '|' || ch[i] == '\n' {
            out.push(std::mem::take(&mut cur));
            i += 1;
        } else { cur.push(ch[i]); i += 1; }
    }
    out.push(cur);
    out.into_iter().map(|s| s.trim().to_string()).filter(|s| !s.is_empty()).collect()
}

fn patterns(policy: &Json, key: &str) -> Vec<Rx> { policy.get(key).arr().iter().filter_map(|x| x.str()).filter_map(Rx::new).collect() }

fn blocking(o: &A) -> Result<u8, Fail> {
    let hash = o.need("--hash")?;
    let tasks = file_json(o.need("--tasks")?)?;
    let dir = PathBuf::from(o.get("--state").unwrap_or("state"));
    let pol_path = o.get("--policy").map(PathBuf::from).unwrap_or_else(|| PathBuf::from("fieldkit/refusals_policy.yaml"));
    let policy = read_text(&pol_path).and_then(|t| crate::yaml::parse(&t).ok()).unwrap_or(Json::Null);
    let (stops, readonly) = (patterns(&policy, "stops"), patterns(&policy, "readonly"));
    let is_stop = |t: &str| { let t = squeeze(t); !t.is_empty() && stops.iter().any(|p| p.starts(&t)) };
    let defects = read_text(&dir.join("refusal-defects.json")).and_then(|t| json::parse(&t).ok()).unwrap_or(Json::Null);
    let rows: Vec<Json> = read_text(&dir.join("refusals.jsonl")).unwrap_or_default().lines().filter_map(|l| json::parse(l).ok()).collect();
    if let Json::Obj(all) = &defects {
        for (_, d) in all {
            if d.get("status").s() == "open" && truthy(d.get("blocks")) && !is_stop(d.get("last").s()) {
                let jobs: Vec<&str> = d.get("jobs").arr().iter().filter_map(|x| x.str()).collect();
                if jobs.iter().any(|j| tasks.get(j).get("hash").str() == Some(hash)) {
                    let real = rows.iter().any(|r| r.get("key") == d.get("key") && r.get("job").str().map_or(false, |j| jobs.contains(&j))
                        && is_readonly(r.get("command").s(), &readonly));
                    if !real { continue; }
                    println!("{}", pydump(d, Some(1)));
                    return Ok(0);
                }
            }
        }
    }
    println!("null");
    Ok(0)
}

// ---- kpi sitrep ----

fn sha1_hex6(s: &str) -> String {
    crate::sweep::sha1(s.as_bytes()).iter().take(3).map(|b| format!("{:02x}", b)).collect()
}

fn day(secs: f64) -> String {
    let (y, m, d) = civil_from_days((secs.floor() as i64).div_euclid(86400));
    format!("{:04}-{:02}-{:02}", y, m, d)
}

fn int(v: &Json) -> i64 { match v { Json::Num(x) => *x as i64, Json::Str(s) => s.trim().parse().unwrap_or(0), _ => 0 } }

/// traffic.line(saved, now); "" when nothing was ever read.
fn traffic_line(saved: &Json, now: f64) -> String {
    if !matches!(saved, Json::Obj(_)) || !(truthy(saved.get("days")) || truthy(saved.get("stars"))) { return String::new(); }
    let cut = day(now - 7.0 * 86400.0);
    let (mut views, mut visitors, mut clones) = (0, 0, 0);
    if let Json::Obj(days) = saved.get("days") {
        for (d, v) in days.iter().filter(|(d, _)| d.as_str() > cut.as_str()) {
            let _ = d;
            views += int(v.get("views"));
            visitors += int(v.get("uniques"));
            clones += int(v.get("clones"));
        }
    }
    let stars: Vec<(&String, i64)> = if let Json::Obj(m) = saved.get("stars") { m.iter().map(|(k, v)| (k, int(v))).collect() } else { vec![] };
    let last = stars.iter().max_by(|a, b| a.0.cmp(b.0)).map(|x| x.1);
    let mut gain = String::new();
    if let Some(l) = last {
        if let Some(old) = stars.iter().filter(|(d, _)| d.as_str() <= cut.as_str()).next_back() { gain = format!(" ({:+})", l - old.1); }
    }
    let top = saved.get("referrers").arr().first().map(|r| r.get("site")).filter(|s| truthy(s)).map(|s| numstr(s));
    format!("TRAFFIC 7d: {} views ({} visitors), {} clones", views, visitors, clones)
        + &last.map_or(String::new(), |l| format!(", {} stars{}", l, gain))
        + &top.map_or(String::new(), |t| format!(", top site: {}", t))
}

fn with_blocker(res: &Json, words: &str) -> Json {
    match res {
        Json::Obj(m) => Json::Obj(m.iter().map(|(k, v)| if k == "top_blocker" { (k.clone(), Json::Str(words.to_string())) } else { (k.clone(), v.clone()) }).collect()),
        o => o.clone(),
    }
}

fn sitrep(o: &A) -> Result<u8, Fail> {
    let now = match o.get("--now") { Some(s) => s.parse::<f64>().map_err(|_| (2, "--now needs a number".to_string()))?,
        None => std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs_f64()).unwrap_or(0.0) };
    let dir = o.get("--state").map(PathBuf::from).or_else(|| std::env::var_os("FIELDKIT_KPI_DIR").map(PathBuf::from)).unwrap_or_else(|| PathBuf::from("state").join("kpi"));
    let res = read_text(&dir.join("kpi.json")).and_then(|t| json::parse(&t).ok());
    let Some(res) = res.filter(truthy) else {
        eprintln!("kpi: no saved pass in {}; run `fk kpi --compute` first", dir.display());
        return Ok(1);
    };
    let age = ((now - res.get("at").num().unwrap_or(0.0)) / 60.0).floor() as i64;
    let tail = if age > 30 { format!(" (read {} min ago)", age) } else { String::new() };
    let blocker = if truthy(res.get("top_blocker")) { numstr(res.get("top_blocker")) } else { "none".to_string() };
    let mut out = format!("KPI: {}{}", kline(&res), tail);
    if blocker != "none" {
        let title = blocker.split(':').next().unwrap_or("");
        let fid = format!(" (finding R-{})", sha1_hex6(&format!("kpi|{}", squeeze(&title.to_lowercase()))));
        let mut words: Vec<&str> = blocker.split_whitespace().collect();
        loop {
            out = format!("KPI: {}{}{}", kline(&with_blocker(&res, &words.join(" "))), fid, tail);
            if out.split_whitespace().count() <= 25 || words.len() <= 1 { break; }
            words.pop();
        }
    }
    let tdir = o.get("--traffic-dir").map(PathBuf::from).or_else(|| std::env::var_os("FIELDKIT_TRAFFIC_DIR").map(PathBuf::from)).unwrap_or_else(|| PathBuf::from("state").join("traffic"));
    let saved = read_text(&tdir.join("days.json")).and_then(|t| json::parse(&t).ok()).unwrap_or(Json::Null);
    let mut extra = traffic_line(&saved, now);
    if !extra.is_empty() {
        let tage = ((now - saved.get("at").num().unwrap_or(0.0)) / 86400.0).floor() as i64;
        if tage >= 2 { extra += &format!(" (read {} d ago)", tage); }
    }
    println!("{}{}", out, if extra.is_empty() { String::new() } else { format!(" | {}", extra) });
    Ok(0)
}
