//! G17.29 wave 5 round 2, `handoff`: the small readers of fieldkit/handoff.py that the preview and the launch lean on:
//! `now`, `local-json`, `terms`, `redact`, `redact-card`, `lmstudio-models`. Std only; the regular expressions are in pyre.rs.
//! The privacy scan before a launch (`fieldkit_scan`, `privacy_gate_hook`) stays in `fieldkit privacy scan`: a second,
//! weaker copy of the gate would weaken a guard.

use std::fs;
use std::io::{Read, Write};
use std::net::{TcpStream, ToSocketAddrs};
use std::path::{Path, PathBuf};
use std::time::Duration;

use crate::handoff_w5b::{decode_ignore, pystr, truthy};
use crate::json::{self, Json};
use crate::pyre;

fn home_of(a: &[String]) -> PathBuf {
    flag(a, "--home").map(PathBuf::from).unwrap_or_else(crate::sessions::home)
}
fn flag(a: &[String], n: &str) -> Option<String> { a.iter().position(|x| x == n).and_then(|i| a.get(i + 1).cloned()) }

/// handoff._now(): an ISO UTC stamp with microseconds, `+00:00`.
pub fn now_iso(secs: i64, micros: u32) -> String {
    let (y, m, d) = civil(secs.div_euclid(86400));
    let r = secs.rem_euclid(86400);
    let mut s = format!("{y:04}-{m:02}-{d:02}T{:02}:{:02}:{:02}", r / 3600, r % 3600 / 60, r % 60);
    if micros > 0 { s.push_str(&format!(".{micros:06}")); }
    s.push_str("+00:00");
    s
}
fn civil(z: i64) -> (i64, u32, u32) {
    let z = z + 719468;
    let era = z.div_euclid(146097);
    let doe = z.rem_euclid(146097);
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = (doy - (153 * mp + 2) / 5 + 1) as u32;
    let m = if mp < 10 { mp + 3 } else { mp - 9 } as u32;
    (if m <= 2 { y + 1 } else { y }, m, d)
}

/// handoff.find_local_json(): fieldkit.local.json in the folder or the nearest parent.
pub fn find_local_json(cwd: &Path, extra: &[PathBuf]) -> Option<PathBuf> {
    let mut c: Vec<PathBuf> = cwd.ancestors().map(|p| p.to_path_buf()).collect();
    c.extend(extra.iter().cloned());
    c.into_iter().map(|d| d.join("fieldkit.local.json")).find(|f| f.is_file())
}

fn local_root(f: &Path) -> Json {
    fs::read(f).ok().and_then(|b| json::parse(&decode_ignore(&b)).ok()).unwrap_or(Json::Null)
}
/// handoff._private_terms_re(): privacy.terms of 3+ characters, longest first, one alternation (the terms, not a regex).
pub fn terms_re(f: Option<&Path>) -> Vec<String> {
    let Some(f) = f else { return vec![] };
    let j = local_root(f);
    let mut t: Vec<String> = j.get("privacy").get("terms").arr().iter().filter_map(|x| x.str().map(String::from)).filter(|x| x.chars().count() >= 3).collect();
    t.sort(); t.dedup();
    t.sort_by(|a, b| b.chars().count().cmp(&a.chars().count()));
    t
}
/// handoff.configured_private_terms(): privacy.private_terms(): more than 2 characters, in file order.
pub fn configured(f: Option<&Path>) -> Vec<String> {
    let Some(f) = f else { return vec![] };
    let j = local_root(f);
    j.get("privacy").get("terms").arr().iter().filter(|x| truthy(x)).map(pystr).filter(|x| x.chars().count() > 2).collect()
}

fn lc(c: char) -> String { c.to_lowercase().collect() }
fn ci_at(s: &[char], i: usize, t: &[char]) -> bool { i + t.len() <= s.len() && t.iter().enumerate().all(|(k, c)| lc(s[i + k]) == lc(*c)) }
fn sub_terms(text: &str, terms: &[String]) -> String {
    if terms.is_empty() { return text.to_string(); }
    let ts: Vec<Vec<char>> = terms.iter().map(|t| t.chars().collect()).collect();
    pyre::sub(text, "[PRIVATE]", &|s, i| ts.iter().find(|t| ci_at(s, i, t)).map(|t| i + t.len()))
}
fn sub_words(text: &str, term: &str) -> String {
    let t: Vec<char> = term.to_lowercase().chars().collect();
    let al = |c: char| c.is_ascii_alphanumeric();
    pyre::sub(text, "[PRIVATE]", &|s, i| {
        if i > 0 && al(s[i - 1]) { return None; }
        if !ci_at(s, i, &t) { return None; }
        let e = i + t.len();
        if e < s.len() && al(s[e]) { None } else { Some(e) }
    })
}

/// handoff.tilde(): the home folder in its three spellings becomes ~.
pub fn tilde(x: &str, home: &Path) -> String {
    let h = home.to_string_lossy().to_string();
    let mut v = vec![h.clone(), h.replace('\\', "/"), h.replace('\\', "\\\\")];
    v.retain(|x| !x.is_empty());
    v.sort(); v.dedup();
    v.sort_by(|a, b| b.chars().count().cmp(&a.chars().count()));
    let mut o = x.to_string();
    for h in v { o = o.replace(&h, "~"); }
    o
}

/// handoff.redact()
pub fn redact(text: &str, home: &Path, local: Option<&Path>) -> String {
    let mut s = pyre::redact_secrets(&tilde(text, home));
    s = sub_terms(&s, &terms_re(local));
    for t in configured(local) { s = sub_words(&s, &t); }
    s
}

fn read_text(a: &[String]) -> Result<String, (u8, String)> {
    match a.iter().find(|x| !x.starts_with("--") && flag_value_skip(a, x)) {
        Some(p) if p != "-" => fs::read(p).map(|b| decode_ignore(&b)).map_err(|e| (1, format!("{p}: {e}"))),
        _ => { let mut b = Vec::new(); std::io::stdin().read_to_end(&mut b).map_err(|e| (1, e.to_string()))?; Ok(decode_ignore(&b)) }
    }
}
fn flag_value_skip(a: &[String], x: &String) -> bool {
    let i = a.iter().position(|y| std::ptr::eq(y, x)).unwrap_or(0);
    !(i > 0 && matches!(a[i - 1].as_str(), "--home" | "--local" | "--cwd" | "--url" | "--secs" | "--also"))
}
fn local_of(a: &[String]) -> Option<PathBuf> {
    match flag(a, "--local") {
        Some(p) => Some(PathBuf::from(p)),
        None => { let cwd = flag(a, "--cwd").map(PathBuf::from).or_else(|| std::env::current_dir().ok())?; find_local_json(&cwd, &flag(a, "--also").map(|p| vec![PathBuf::from(p)]).unwrap_or_default()) }
    }
}

/// handoff.redact_hook(): the card as JSON (last_messages, recent_tool_calls, artifacts, project_name, session_id, original_goal).
pub fn redact_card(card: &Json, home: &Path, local: Option<&Path>) -> Json {
    let r = |x: &str| redact(x, home, local);
    let mut out = match card { Json::Obj(v) => v.clone(), _ => vec![] };
    for (k, v) in out.iter_mut() {
        match k.as_str() {
            "last_messages" => *v = Json::Arr(v.arr().iter().map(|m| Json::Obj(vec![("role".into(), m.get("role").clone()), ("content".into(), Json::Str(r(&pystr(m.get("content")))))])).collect()),
            "recent_tool_calls" => *v = Json::Arr(v.arr().iter().map(|t| Json::Str(r(&pystr(t)))).collect()),
            "artifacts" => if let Json::Obj(a) = v { *v = Json::Obj(a.iter().map(|(n, x)| (n.clone(), Json::Str(r(&pystr(x))))).collect()); },
            "project_name" | "session_id" | "original_goal" => *v = Json::Str(r(&pystr(v))),
            _ => {}
        }
    }
    Json::Obj(out)
}

/// handoff.lmstudio_models(): the model ids of the local server, or the one fallback name. `url` is `http://host:port/v1`.
pub fn lmstudio_models(url: &str) -> Vec<String> {
    let fallback = vec!["auto-detect-local-server".to_string()];
    let Some(rest) = url.strip_prefix("http://") else { return fallback };
    let (hp, path) = rest.split_once('/').map(|(h, p)| (h, format!("/{p}"))).unwrap_or((rest, String::new()));
    let host = hp.rsplit_once(':').map(|(h, _)| h).unwrap_or(hp);
    let addr = if hp.contains(':') { hp.to_string() } else { format!("{hp}:80") };
    let Some(sa) = addr.to_socket_addrs().ok().and_then(|mut i| i.next()) else { return fallback };
    let Ok(mut st) = TcpStream::connect_timeout(&sa, Duration::from_secs(2)) else { return fallback };
    let _ = st.set_read_timeout(Some(Duration::from_secs(2)));
    if st.write_all(format!("GET {path}/models HTTP/1.0\r\nHost: {host}\r\nConnection: close\r\n\r\n").as_bytes()).is_err() { return fallback; }
    let mut b = Vec::new();
    if st.read_to_end(&mut b).is_err() && b.is_empty() { return fallback; }
    let t = String::from_utf8_lossy(&b).into_owned();
    if !t.starts_with("HTTP/1.") || !t[..t.find("\r\n").unwrap_or(0)].contains(" 200") { return fallback; }
    let body = t.split_once("\r\n\r\n").map(|x| x.1).unwrap_or("");
    let Ok(j) = json::parse(body) else { return fallback };
    let ids: Vec<String> = j.get("data").arr().iter().filter(|m| m.keys().contains(&"id")).map(|m| pystr(m.get("id"))).collect();
    if ids.is_empty() { fallback } else { ids }
}

pub fn try_run(args: &[String]) -> Option<Result<u8, (u8, String)>> {
    if args.first().map(String::as_str) != Some("handoff") { return None; }
    let verb = args.get(1)?.as_str();
    let a = &args[2..];
    Some(match verb {
        "now" => {
            let d = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap_or_default();
            println!("{}", now_iso(d.as_secs() as i64, d.subsec_micros()));
            Ok(0)
        }
        "now-of" => { // a fixed instant, for tests: handoff now-of SECS [MICROS]
            let s: i64 = a.first().and_then(|x| x.parse().ok()).unwrap_or(0);
            let u: u32 = a.get(1).and_then(|x| x.parse().ok()).unwrap_or(0);
            println!("{}", now_iso(s, u)); Ok(0)
        }
        "local-json" => {
            let cwd = flag(a, "--cwd").map(PathBuf::from).or_else(|| std::env::current_dir().ok()).unwrap_or_default();
            match find_local_json(&cwd, &flag(a, "--also").map(|p| vec![PathBuf::from(p)]).unwrap_or_default()) { Some(p) => { println!("{}", p.display()); Ok(0) } None => Ok(1) }
        }
        "terms" => {
            let l = local_of(a);
            let which = a.iter().find(|x| *x == "re" || *x == "configured").map(String::as_str).unwrap_or("configured");
            let t = if which == "re" { terms_re(l.as_deref()) } else { configured(l.as_deref()) };
            println!("{}", Json::Arr(t.into_iter().map(Json::Str).collect()).dump()); Ok(0)
        }
        "redact" => (|| { let t = read_text(a)?; let r = redact(&t, &home_of(a), local_of(a).as_deref()); print!("{r}"); Ok(0) })(),
        "redact-card" => (|| {
            let t = read_text(a)?;
            let j = json::parse(&t).map_err(|e| (1u8, e.to_string()))?;
            println!("{}", redact_card(&j, &home_of(a), local_of(a).as_deref()).dump()); Ok(0)
        })(),
        "lmstudio-models" => {
            let url = flag(a, "--url").unwrap_or_else(|| "http://localhost:1234/v1".into());
            println!("{}", Json::Arr(lmstudio_models(&url).into_iter().map(Json::Str).collect()).dump()); Ok(0)
        }
        _ => return None,
    })
}
