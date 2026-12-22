//! G17.29 wave 5 round 2, `roundup`: the gatherer of the open desktop sessions (fieldkit/lifecycle/roundup.py
//! gather_desktop, desktop.sessions/transcript) and the small readers around it: epoch, midnight, out-dir, up-chain.
//! Std only. Other providers (Codex, Antigravity, OpenCode) are gathered by `fieldkit roundup`; this verb gathers the
//! Claude desktop app's sessions, which is what `--source claude-code` asks for.
//! `event-wake` is not here: it marks the wake as used (writes eventwakes.json), so it stays in Python.

use std::collections::BTreeSet;
use std::fs;
use std::path::{Path, PathBuf};

use crate::handoff_w5b::{decode_ignore, has, local_parts, pystr, truthy};
use crate::json::{self, Json};

pub const HELP2: &str = "  roundup gather-desktop [--all] [--dirs A;B] [--host-session ID]   the open Claude desktop sessions as rows (JSON), newest first\n\
  roundup sitreps --source claude-code [--all] [--hidden FILE.json]   gathers by itself when --rows is not given\n\
  roundup epoch VALUE [--fallback N] | midnight NOW | out-dir [--root DIR] | up-chain SENDER [--zero-session S] [--records DIR]\n";

fn env(k: &str) -> Option<String> { std::env::var(k).ok().filter(|v| !v.is_empty()) }
fn flag(a: &[String], n: &str) -> Option<String> { a.iter().position(|x| x == n).and_then(|i| a.get(i + 1).cloned()) }
fn sorted_dirs(d: &Path, only_dirs: bool) -> Vec<PathBuf> {
    let mut v: Vec<PathBuf> = fs::read_dir(d).map(|rd| rd.flatten().map(|e| e.path()).filter(|p| !only_dirs || p.is_dir()).collect()).unwrap_or_default();
    v.sort();
    v
}
fn home_dir() -> PathBuf {
    env("HOME").or_else(|| env("USERPROFILE")).map(PathBuf::from).unwrap_or_else(crate::sessions::home)
}

/// desktop.app_dirs()
pub fn app_dirs(dirs: Option<&str>) -> Vec<PathBuf> {
    let sep = if cfg!(windows) { ';' } else { ':' };
    if let Some(d) = dirs { return d.split(sep).filter(|x| !x.is_empty()).map(PathBuf::from).collect(); }
    if let Some(d) = env("FIELDKIT_CLAUDE_APP_DIRS") { return d.split(sep).filter(|x| !x.is_empty()).map(PathBuf::from).collect(); }
    let home = home_dir();
    if cfg!(windows) {
        let mut out = vec![];
        if let Some(l) = env("LOCALAPPDATA") { out.extend(sorted_dirs(&Path::new(&l).join("Claude-Data"), false)); }
        if let Some(a) = env("APPDATA") { out.push(Path::new(&a).join("Claude")); }
        out
    } else if cfg!(target_os = "macos") { vec![home.join("Library").join("Application Support").join("Claude")] }
    else { vec![home.join(".config").join("Claude")] }
}

/// desktop.store_dirs(): claude-code-sessions/*/* folders.
pub fn store_dirs(dirs: &[PathBuf]) -> Vec<PathBuf> {
    let mut out = vec![];
    for d in dirs {
        for a in sorted_dirs(&d.join("claude-code-sessions"), true) { out.extend(sorted_dirs(&a, true)); }
    }
    out
}

fn archived_idx(folder: &Path) -> BTreeSet<String> {
    let Ok(b) = fs::read(folder.join("archived-sessions.idx")) else { return BTreeSet::new() };
    let Ok(j) = json::parse(&decode_ignore(&b)) else { return BTreeSet::new() };
    j.get("archived").arr().iter().map(pystr).collect()
}

fn or_str(j: &Json) -> String { if truthy(j) { pystr(j) } else { String::new() } }
fn s(x: &str) -> Json { Json::Str(x.to_string()) }
fn obj(v: Vec<(&str, Json)>) -> Json { Json::Obj(v.into_iter().map(|(k, x)| (k.to_string(), x)).collect()) }

pub struct Rec { pub id: String, pub title: String, pub cli: String, pub archived: bool, pub last: f64, pub prs: Json, pub parent: String, pub cwd: String }

/// desktop.sessions()
pub fn sessions(dirs: &[PathBuf]) -> Vec<Rec> {
    let mut out = vec![];
    for folder in store_dirs(dirs) {
        let arch = archived_idx(&folder);
        for p in sorted_dirs(&folder, false) {
            let n = p.file_name().map(|x| x.to_string_lossy().to_string()).unwrap_or_default();
            if !(n.starts_with("local_") && n.ends_with(".json")) || !p.is_file() { continue; }
            let Ok(b) = fs::read(&p) else { continue };
            let Ok(d) = json::parse(&decode_ignore(&b)) else { continue };
            if !matches!(d, Json::Obj(_)) { continue; }
            let stem = n.trim_end_matches(".json").to_string();
            let sid = if truthy(d.get("sessionId")) { pystr(d.get("sessionId")) } else { stem };
            let prs: Vec<Json> = d.get("prs").arr().iter().filter(|x| matches!(x, Json::Obj(_))).map(|x| obj(vec![
                ("url", s(&or_str(x.get("url")))), ("state", s(&or_str(x.get("state")).to_uppercase())), ("branch", s(&or_str(x.get("branch"))))])).collect();
            out.push(Rec { archived: truthy(d.get("isArchived")) || arch.contains(&sid), title: or_str(d.get("title")), cli: or_str(d.get("cliSessionId")),
                last: d.get("lastActivityAt").num().unwrap_or(0.0) / 1000.0, prs: Json::Arr(prs),
                parent: or_str(d.get("spawnedFrom").get("sessionId")), cwd: or_str(d.get("cwd")), id: sid });
        }
    }
    out
}

fn config_dirs() -> Vec<PathBuf> {
    let mut v = vec![];
    if let Some(c) = env("CLAUDE_CONFIG_DIR") { v.push(PathBuf::from(c)); }
    v.push(home_dir().join(".claude"));
    v
}

/// desktop.transcript(cli)
pub fn transcript(cli: &str) -> Option<PathBuf> {
    if cli.is_empty() { return None; }
    for c in config_dirs() {
        for d in sorted_dirs(&c.join("projects"), true) {
            let p = d.join(format!("{cli}.jsonl"));
            if p.exists() { return Some(p); }
        }
    }
    None
}

/// roundup.gather_desktop(): one row per record, in the order desktop.sessions gives them.
pub fn gather_desktop(include_archived: bool, dirs: Option<&str>, host: Option<String>) -> Vec<Json> {
    let me = host.or_else(|| env("CLAUDE_CODE_HOST_SESSION_ID")).unwrap_or_default();
    let mut rows = vec![];
    for r in sessions(&app_dirs(dirs)) {
        if (r.archived && !include_archived) || (!me.is_empty() && r.id == me) { continue; }
        let path = transcript(&r.cli);
        let ps = path.as_ref().map(|p| p.to_string_lossy().to_string()).unwrap_or_default();
        let f = crate::roundup_w5::read_transcript(&ps);
        rows.push(obj(vec![("id", s(&r.id)), ("provider", s("claude-code")), ("title", s(if r.title.is_empty() { "(untitled)" } else { &r.title })),
            ("archived", Json::Bool(r.archived)), ("cwd", s(&r.cwd)), ("last", Json::Num(r.last)), ("parent", s(&r.parent)), ("prs", r.prs.clone()),
            ("calls", Json::Num(f.calls as f64)), ("last_user", s(&f.last_user)), ("last_report", s(&f.last_report)), ("transcript", s(&ps))]));
    }
    rows
}
/// roundup.gather(): newest first (a stable sort, as Python's).
pub fn gather(include_archived: bool, dirs: Option<&str>, host: Option<String>) -> Vec<Json> {
    let mut rows = gather_desktop(include_archived, dirs, host);
    rows.sort_by(|a, b| b.get("last").num().unwrap_or(0.0).partial_cmp(&a.get("last").num().unwrap_or(0.0)).unwrap_or(std::cmp::Ordering::Equal));
    rows
}

/// roundup._epoch(): a number, or an ISO text; the fallback otherwise.
pub fn epoch(v: &Json, fallback: f64) -> f64 {
    match v {
        Json::Num(n) => *n,
        Json::Bool(b) => if *b { 1.0 } else { 0.0 },
        o => iso_secs(&pystr_any(o)).unwrap_or(fallback),
    }
}
fn pystr_any(j: &Json) -> String { match j { Json::Null => "None".into(), o => o.text() } }
pub(crate) fn iso_secs(t: &str) -> Option<f64> {
    let t = t.trim().replace('Z', "+00:00");
    let (date, rest) = match t.find(|c| c == 'T' || c == ' ') { Some(i) => (&t[..i], &t[i + 1..]), None => (t.as_str(), "") };
    let dp: Vec<&str> = date.split('-').collect();
    if dp.len() != 3 || dp[0].len() != 4 || dp[1].len() != 2 || dp[2].len() != 2 { return None; }
    let (y, m, d): (i64, i64, i64) = (dp[0].parse().ok()?, dp[1].parse().ok()?, dp[2].parse().ok()?);
    if !(1..=12).contains(&m) || d < 1 || d > mdays(y, m) { return None; }
    let (mut hh, mut mi, mut ss, mut frac, mut off) = (0i64, 0i64, 0i64, 0.0f64, None::<i64>);
    if !rest.is_empty() {
        let (clock, tz) = match rest.find(|c| c == '+' || c == '-') { Some(i) => (&rest[..i], &rest[i..]), None => (rest, "") };
        let (hms, fr) = match clock.split_once('.') { Some((a, b)) => (a, Some(b)), None => (clock, None) };
        let p: Vec<&str> = hms.split(':').collect();
        if p.len() < 2 || p.len() > 3 || p.iter().any(|x| x.len() != 2 || !x.bytes().all(|c| c.is_ascii_digit())) { return None; }
        hh = p[0].parse().ok()?; mi = p[1].parse().ok()?; if p.len() == 3 { ss = p[2].parse().ok()?; }
        if hh > 23 || mi > 59 || ss > 59 { return None; }
        if let Some(f) = fr { if f.is_empty() || !f.bytes().all(|c| c.is_ascii_digit()) { return None; } let f6: String = format!("{:0<6}", &f[..f.len().min(6)]); frac = f6.parse::<f64>().ok()? / 1e6; }
        if !tz.is_empty() {
            let sign = if tz.starts_with('-') { -1 } else { 1 };
            let z: Vec<&str> = tz[1..].split(':').collect();
            if z.is_empty() || z.len() > 3 || z[0].len() != 2 { return None; }
            let zh: i64 = z[0].parse().ok()?; let zm: i64 = z.get(1).map(|x| x.parse().ok()).unwrap_or(Some(0))?;
            off = Some(sign * (zh * 3600 + zm * 60));
        }
    }
    let days = days_from(y, m, d);
    let base = days * 86400 + hh * 3600 + mi * 60 + ss;
    let secs = match off { Some(o) => base - o, None => base - local_offset(base) };
    Some(secs as f64 + frac)
}
fn mdays(y: i64, m: i64) -> i64 { match m { 1 | 3 | 5 | 7 | 8 | 10 | 12 => 31, 4 | 6 | 9 | 11 => 30, _ => if (y % 4 == 0 && y % 100 != 0) || y % 400 == 0 { 29 } else { 28 } } }
fn days_from(y: i64, m: i64, d: i64) -> i64 {
    let y = if m <= 2 { y - 1 } else { y };
    let era = y.div_euclid(400);
    let yoe = y.rem_euclid(400);
    let doy = (153 * (if m > 2 { m - 3 } else { m + 9 }) + 2) / 5 + d - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    era * 146097 + doe - 719468
}
/// The local UTC offset (seconds) at a local wall time given as if it were UTC (naive ISO texts are local time).
fn local_offset(naive: i64) -> i64 {
    let (y, m, d, hh, mi, ss) = local_parts(naive);
    days_from(y, m as i64, d as i64) * 86400 + hh as i64 * 3600 + mi as i64 * 60 + ss as i64 - naive
}

/// roundup._midnight(now): the next local midnight.
pub fn midnight(now: f64) -> f64 {
    let (y, m, d, ..) = local_parts(now.floor() as i64);
    let naive = days_from(y, m as i64, d as i64 + 1) * 86400; // day + 1 may overflow the month: days_from counts it on
    (naive - local_offset(naive)) as f64
}

/// roundup._out_dir() for a given checkout: state_root(root)/state/roundup.
pub fn out_dir(root: &Path) -> PathBuf {
    let mut base = root.to_path_buf();
    if let Ok(line) = fs::read_to_string(root.join(".git")) {
        let line = line.trim();
        if let Some(g) = line.strip_prefix("gitdir:") {
            let g = Path::new(g.trim());
            let gitdir = if g.is_absolute() { g.to_path_buf() } else { root.join(g) };
            if let Ok(c) = fs::read_to_string(gitdir.join("commondir")) {
                if let Ok(common) = gitdir.join(c.trim()).canonicalize() {
                    let common = PathBuf::from(common.to_string_lossy().trim_start_matches("\\\\?\\").to_string());
                    if common.file_name().map(|n| n == ".git").unwrap_or(false) {
                        if let Some(main) = common.parent() { if main.join("fieldkit").is_dir() { base = main.to_path_buf(); } }
                    }
                }
            }
        }
    }
    base.join("state").join("roundup")
}

/// roundup.up_chain_targets(sender, recs, zero_session): the Zero session and the sender's parent session.
pub fn up_chain(sender: &str, zero: Option<&str>, records_dir: Option<&Path>) -> BTreeSet<String> {
    let mut out = BTreeSet::new();
    if let Some(z) = zero { if !z.is_empty() { out.insert(z.to_string()); } }
    if let Some(dir) = records_dir {
        for f in walk_json(dir) {
            let Ok(b) = fs::read(&f) else { continue };
            let Ok(r) = json::parse(&decode_ignore(&b)) else { continue };
            if !truthy(r.get("sessionId")) { continue; }
            let k = pystr(r.get("sessionId"));
            if !sender.is_empty() && (pystr(r.get("cliSessionId")) == sender || k == sender) {
                if let Json::Obj(_) = r.get("spawnedFrom") { let p = r.get("spawnedFrom").get("sessionId"); if truthy(p) { out.insert(pystr(p)); } }
            }
        }
    }
    out.retain(|t| !t.is_empty());
    out
}
fn walk_json(dir: &Path) -> Vec<PathBuf> {
    let mut v = vec![];
    for p in sorted_dirs(dir, false) {
        if p.is_dir() { v.extend(walk_json(&p)); }
        else if p.file_name().map(|n| { let n = n.to_string_lossy(); n.starts_with("local_") && n.ends_with(".json") }).unwrap_or(false) { v.push(p); }
    }
    v
}

pub fn try_run(args: &[String]) -> Option<Result<u8, (u8, String)>> {
    if args.first().map(String::as_str) != Some("roundup") { return None; }
    let verb = args.get(1)?.as_str();
    let a = &args[2..];
    Some(match verb {
        "gather-desktop" => {
            let rows = gather(a.iter().any(|x| x == "--all"), flag(a, "--dirs").as_deref(), flag(a, "--host-session"));
            println!("{}", crate::roundup_w5::json_indent1(&Json::Arr(rows)));
            Ok(0)
        }
        "epoch" => {
            let v = a.iter().find(|x| !x.starts_with("--") && flag(a, "--fallback").as_deref() != Some(x.as_str())).cloned().unwrap_or_default();
            let jv = json::parse(&v).unwrap_or(Json::Str(v.clone()));
            let jv = if v.starts_with('"') || matches!(jv, Json::Num(_) | Json::Null | Json::Bool(_)) { jv } else { Json::Str(v) };
            let fb: f64 = flag(a, "--fallback").and_then(|x| x.parse().ok()).unwrap_or(0.0);
            println!("{}", epoch(&jv, fb));
            Ok(0)
        }
        "midnight" => {
            let n: f64 = a.first().and_then(|x| x.parse().ok()).unwrap_or(0.0);
            println!("{}", midnight(n));
            Ok(0)
        }
        "out-dir" => {
            let root = flag(a, "--root").map(PathBuf::from).or_else(|| std::env::current_dir().ok()).unwrap_or_default();
            println!("{}", out_dir(&root).display());
            Ok(0)
        }
        "up-chain" => {
            let sender = a.iter().find(|x| !x.starts_with("--") && flag(a, "--zero-session").as_deref() != Some(x.as_str()) && flag(a, "--records").as_deref() != Some(x.as_str())).cloned().unwrap_or_default();
            let t = up_chain(&sender, flag(a, "--zero-session").as_deref(), flag(a, "--records").as_deref().map(Path::new));
            println!("{}", Json::Arr(t.into_iter().map(Json::Str).collect()).dump());
            Ok(0)
        }
        _ => return None,
    })
}
#[allow(dead_code)]
fn _unused(a: &Json) -> bool { has(a, "x") }
