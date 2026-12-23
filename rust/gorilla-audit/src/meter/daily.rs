//! G17.29 wave 1: `ga cost-daily` = `fk cost daily`: one day's dollars on this machine, the most expensive session and
//! what it did, and both machines' total when the other machine's numbers are in a file. Same keys and text as
//! fieldkit/tokens/cost_daily.py for Claude Code sessions. Not here: the cable call itself (the Python link) and the
//! other agents' sessions. Reads files only; writes nothing; no network; std only.
use super::*;

const NO_PEER: &str = "the other machine";

fn is_date(s: &str) -> Option<(i64, i64, i64)> {
    let b = s.as_bytes();
    if b.len() != 10 || b[4] != b'-' || b[7] != b'-' { return None; }
    let (y, m, d) = (s[0..4].parse::<i64>().ok()?, s[5..7].parse::<i64>().ok()?, s[8..10].parse::<i64>().ok()?);
    let ok = (1..=12).contains(&m) && d >= 1 && d <= [31, if y % 4 == 0 && (y % 100 != 0 || y % 400 == 0) { 29 } else { 28 }, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][(m - 1) as usize];
    if ok && y >= 1 { Some((y, m, d)) } else { None }
}

fn ymd(days: i64) -> String { let (y, m, d) = civil(days); format!("{y:04}-{m:02}-{d:02}") }

/// -> (day name, local midnight of the day, local midnight of the next day)
pub fn window_of_day(day: &str) -> Option<(String, When, When)> {
    let (y, m, d) = is_date(day)?;
    let n = days_from_civil(y, m, d);
    Some((ymd(n), when(&ymd(n))?, when(&ymd(n + 1))?))
}

pub fn cut_text(text: &str, n: usize) -> String {
    let t = text.split_whitespace().collect::<Vec<_>>().join(" ");
    if t.chars().count() <= n { t } else { format!("{}...", t.chars().take(n - 3).collect::<String>().trim_end()) }
}

/// The last Board row naming the session's first 8 characters, or whose first cell starts with the title -> its first two cells.
pub fn board_row(session: &str, plan: &Path, title: &str) -> String {
    let Ok(bytes) = fs::read(plan) else { return String::new() };
    let text = String::from_utf8_lossy(&bytes).into_owned();
    let (key, title) = (cut(session, 8), title.trim());
    for line in text.lines().rev() {
        if line.starts_with('|') && (line.contains(&key) || (!title.is_empty() && line[1..].trim_start().starts_with(title))) {
            let cells: Vec<&str> = line.trim().trim_matches('|').split('|').map(str::trim).collect();
            return cells.iter().take(2).filter(|c| !c.is_empty()).cloned().collect::<Vec<_>>().join(": ");
        }
    }
    String::new()
}

fn without_reminders(c: &str) -> String {
    let (mut out, mut rest) = (String::new(), c);
    while let Some(a) = rest.find("<system-reminder>") {
        match rest[a..].find("</system-reminder>") {
            Some(b) => { out += &rest[..a]; rest = &rest[a + b + "</system-reminder>".len()..]; }
            None => break,
        }
    }
    out + rest
}

/// The first line a person (or a brief) typed into a Claude Code transcript, without injected reminders.
pub fn first_prompt(path: &Path) -> String {
    let Ok(f) = File::open(path) else { return String::new() };
    for line in BufReader::new(f).split(b'\n') {
        let Ok(raw) = line else { return String::new() };
        let Ok(d) = json::parse(&String::from_utf8_lossy(&raw)) else { continue };
        let meta = match d.get("isMeta") { Json::Bool(b) => *b, Json::Num(x) => *x != 0.0, Json::Str(s) => !s.is_empty(), Json::Arr(a) => !a.is_empty(), Json::Obj(o) => !o.is_empty(), Json::Null => false };
        if d.get("type").s() != "user" || meta { continue; }
        let c = d.at("message.content");
        let text = match c {
            Json::Str(s) => s.clone(),
            Json::Arr(a) => a.iter().filter(|x| matches!(x, Json::Obj(_))).filter(|x| x.get("type").s() == "text").map(|x| x.get("text").s().to_string()).collect::<Vec<_>>().join("\n"),
            _ => continue,
        };
        for ln in without_reminders(&text).lines() {
            let ln = ln.trim();
            if !ln.is_empty() && !ln.starts_with('<') && !ln.starts_with("---") && !ln.starts_with('#') && !ln.ends_with(':') { return ln.to_string(); }
        }
    }
    String::new()
}

/// The desktop app's `custom-title` lines: the last one in the transcript's last 2 MB.
fn title_from_transcript(path: &Path) -> String {
    let Ok(mut f) = File::open(path) else { return String::new() };
    let len = f.metadata().map_or(0, |m| m.len());
    let _ = f.seek(SeekFrom::Start(len.saturating_sub(2_000_000)));
    let mut tail = vec![];
    if std::io::Read::read_to_end(&mut f, &mut tail).is_err() { return String::new(); }
    for l in tail.split(|b| *b == b'\n').rev() {
        if l.windows(14).any(|w| w == b"\"custom-title\"") {
            if let Ok(j) = json::parse(&String::from_utf8_lossy(l)) {
                let t = j.get("customTitle").s();
                if !t.is_empty() { return t.to_string(); }
            }
        }
    }
    String::new()
}

fn plan_path(given: Option<&str>) -> Option<PathBuf> {
    given.map(PathBuf::from)
        .or_else(|| std::env::var_os("FIELDKIT_COORDINATION_DIR").filter(|v| !v.is_empty()).map(|d| PathBuf::from(d).join("PLAN.md")))
        .or_else(|| Some(PathBuf::from("state").join("coordination").join("PLAN.md")).filter(|p| p.is_file()))
}

/// Where a cost-daily JSON put over the cable lands (the link's received/ folder), newest first.
fn peer_candidates() -> Vec<PathBuf> {
    let home = std::env::var_os("FIELDKIT_LINK_HOME").filter(|v| !v.is_empty()).map(PathBuf::from).unwrap_or_else(|| {
        PathBuf::from(std::env::var_os(if cfg!(windows) { "USERPROFILE" } else { "HOME" }).or_else(|| std::env::var_os("HOME")).unwrap_or_default()).join(".fieldkit").join("link")
    });
    let mut v: Vec<PathBuf> = fs::read_dir(home.join("received")).into_iter().flatten().flatten().map(|e| e.path())
        .filter(|p| p.is_file() && p.file_name().map_or(false, |n| { let n = n.to_string_lossy(); n.starts_with("cost-daily-") && n.ends_with(".json") })).collect();
    v.sort_by_key(|p| std::cmp::Reverse(mtime(p)));
    v
}

/// The newest file holding the same day from another machine -> (numbers, path).
fn day_peer(day: &str, mine: &str, files: &[PathBuf]) -> Option<(Json, String)> {
    for p in files {
        let Some(d) = fs::read_to_string(p).ok().and_then(|t| json::parse(&t).ok()) else { continue };
        if matches!(d, Json::Obj(_)) && d.get("date").s() == day && d.get("usd").num().is_some() && d.get("machine").s() != mine {
            return Some((d, p.display().to_string()));
        }
    }
    None
}

pub fn measure_day(ad: &Ad, prices: &Json, day: &str, machine: &str, plan: Option<&Path>) -> Option<Json> {
    let (name, since, until) = window_of_day(day)?;
    let none = BTreeMap::new();
    let mut rows: Vec<(PathBuf, Json)> = vec![];
    for path in touched_since(ad, since) {
        let (calls, s) = measure(ad, &path, prices, &none, Some(since), Some(until));
        if !calls.is_empty() { rows.push((path, s)); }
    }
    let usd = rnd(psum(rows.iter().map(|r| f(&r.1, "usd"))), 2);
    let unpriced: i64 = rows.iter().map(|r| match r.1.get("unpriced") { Json::Obj(u) => u.iter().map(|(_, v)| i(v, "calls")).sum::<i64>(), _ => 0 }).sum();
    let at_most = rnd(psum(rows.iter().map(|r| f(&r.1, "usd_at_most"))).max(usd), 2);
    let models: std::collections::BTreeSet<String> = rows.iter().flat_map(|r| unpriced_names(&r.1)).collect();
    let mut top = Json::Null;
    let mut best: Option<usize> = None;
    for (ix, r) in rows.iter().enumerate() { if best.is_none_or(|b| f(&r.1, "usd_at_most") > f(&rows[b].1, "usd_at_most")) { best = Some(ix); } }
    if let Some(b) = best {
        let (path, s) = &rows[b];
        let session = s.get("session").s().to_string();
        let title = if s.get("title").s().is_empty() { title_from_transcript(path) } else { s.get("title").s().to_string() };
        let (mut what, mut src) = match plan { Some(p) => (board_row(&session, p, &title), "board"), None => (String::new(), "") };
        if what.is_empty() { what = first_prompt(path); src = "first prompt"; }
        let cutw = if what.is_empty() { String::new() } else { cut_text(&what, 110) };
        top = obj(vec![("session", st(&session)), ("source", st(SOURCE)), ("title", st(&title)), ("usd", Json::Num(rnd(f(s, "usd"), 2))),
            ("usd_at_most", Json::Num(rnd(f(s, "usd_at_most"), 2))),
            ("calls", n(i(s, "calls"))), ("what", st(&cutw)), ("what_from", st(if what.is_empty() { "" } else { src }))]);
    }
    Some(obj(vec![("date", st(&name)), ("machine", st(machine)), ("since", st(&iso(since))), ("until", st(&iso(until))), ("usd", Json::Num(usd)),
        ("sessions", n(rows.len() as i64)), ("calls", n(rows.iter().map(|r| i(&r.1, "calls")).sum())),
        ("usd_at_most", Json::Num(at_most)), ("unpriced_models", names_json(&models)), ("unpriced_calls", n(unpriced)), ("top", top)]))
}

pub fn line_of(r: &Json) -> String {
    let tag = Some(r.get("machine").s()).filter(|s| !s.is_empty()).unwrap_or("this machine");
    let mut head = format!("cost {} {}: ${:.2} in {} session(s)", r.get("date").s(), tag, f(r, "usd"), i(r, "sessions"));
    if i(r, "unpriced_calls") > 0 {
        head += &format!(" (+{} unpriced call(s)", i(r, "unpriced_calls"));
        if f(r, "usd_at_most") > f(r, "usd") {
            head += &format!("; at most ${:.2} counting models with no price yet: {}", f(r, "usd_at_most"), r.get("unpriced_models").arr().iter().map(|m| m.s()).collect::<Vec<_>>().join(", "));
        }
        head.push(')');
    }
    let t = r.get("top");
    if !t.is_null() {
        let title = Some(t.get("title").s()).filter(|s| !s.is_empty()).unwrap_or("untitled");
        head += &format!("; most expensive: \"{}\" {} ({} {})", cut_text(title, 70), dollars(t), t.get("source").s(), cut(t.get("session").s(), 8));
        if !t.get("what").s().is_empty() { head += &format!(", did: {}", t.get("what").s()); }
    }
    let p = r.get("peer");
    if !p.is_null() {
        head += &format!("; both machines ${:.2} ({} ${:.2})", f(r, "usd_both"), Some(p.get("machine").s()).filter(|s| !s.is_empty()).unwrap_or("other"), f(p, "usd"));
    } else {
        head += &format!("; {} not counted: the other machine's numbers have not come over the cable", Some(r.get("peer_name").s()).filter(|s| !s.is_empty()).unwrap_or(NO_PEER));
    }
    head
}

/// `ga cost-daily [--date D] [--peer FILE ...] [--json] [--machine TAG] [--plan FILE] [--peer-name NAME] [--prices FILE]`
pub fn cost_daily(args: &[String]) -> Res {
    let a = parse(args, &["--date", "--peer", "--prices", "--machine", "--plan", "--peer-name"], &["--json"], &[])?;
    let day = match a.one("--date") {
        Some(d) => ymd({ let (y, m, dd) = is_date(d).ok_or((2, format!("--date: Invalid isoformat string: '{d}' (use YYYY-MM-DD)")))?; days_from_civil(y, m, dd) }),
        None => ymd(local_date(now_ms()).split('-').map(|x| x.parse::<i64>().unwrap_or(1)).collect::<Vec<_>>().as_slice().try_into().map(|[y, m, d]: [i64; 3]| days_from_civil(y, m, d)).unwrap_or(0) - 1),
    };
    let peers: Vec<PathBuf> = a.vals.get("--peer").into_iter().flatten().map(PathBuf::from).collect();
    let missing: Vec<String> = peers.iter().filter(|p| !p.is_file()).map(|p| p.display().to_string()).collect();
    if !missing.is_empty() { return Err((2, format!("cost: not found: {}", missing.join(", ")))); }
    let pp = find_prices(a.one("--prices").map(Path::new)).ok_or((2, "no price table: pass --prices FILE (fieldkit/tokens/prices.json)".to_string()))?;
    let prices = load_prices(&pp).map_err(|e| (1, e))?;
    let machine = a.one("--machine").unwrap_or("");
    let plan = plan_path(a.one("--plan"));
    let mut r = measure_day(&Ad::Claude(Claude::here()), &prices, &day, machine, plan.as_deref()).ok_or((2, "--date: not a date".to_string()))?;
    let files = if peers.is_empty() { peer_candidates() } else { peers };
    let found = day_peer(&day, machine, &files);
    let pj = match &found {
        Some((d, file)) => obj(vec![("machine", st(d.get("machine").s())), ("usd", Json::Num(rnd(d.get("usd").num().unwrap_or(0.0), 2))), ("file", st(file)), ("measured_at", Json::Null)]),
        None => Json::Null,
    };
    let both = found.as_ref().map_or(Json::Null, |(d, _)| Json::Num(rnd(f(&r, "usd") + rnd(d.get("usd").num().unwrap_or(0.0), 2), 2)));
    push(&mut r, "peer", pj);
    push(&mut r, "peer_name", st(a.one("--peer-name").unwrap_or("")));
    push(&mut r, "usd_both", both);
    out(&format!("{}\n", if a.has("--json") { r.dump() } else { line_of(&r) }));
    Ok(0)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_text_is_cut_like_the_old_reader_and_a_date_is_strict() {
        assert_eq!(cut_text("  a   b  ", 110), "a b");
        assert_eq!(cut_text(&"x".repeat(20), 10), "xxxxxxx...");
        assert!(is_date("2026-12-20").is_some() && is_date("2026-02-30").is_none() && is_date("20261220").is_none());
        let (name, a, b) = window_of_day("2026-12-31").unwrap();
        assert_eq!(name, "2026-12-31");
        assert!(b.ms > a.ms && b.ms - a.ms >= 23 * 3600 * 1000);
    }

    #[test]
    fn a_reminder_is_not_a_prompt() {
        assert_eq!(without_reminders("<system-reminder>x\ny</system-reminder>do it"), "do it");
    }
}
