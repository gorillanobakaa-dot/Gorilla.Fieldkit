//! G17.29 wave 5, `roundup`: what READS in fieldkit/lifecycle/roundup.py, in Rust, std only. The rows of the open
//! sessions come from the old gatherer (`--rows FILE.json`, the JSON that `fieldkit roundup sitreps --json` prints) or
//! from a transcript; this verb reads them, writes the sitrep text and the briefs as text, and says which sessions are
//! ready to archive. Nothing is sent, nothing is woken, nothing is written: the briefs on disk, the fan-out count and
//! the owner's allowance (open or end) stay in the Python verb.

use std::collections::BTreeSet;
use std::fs;
use std::path::{Path, PathBuf};

use crate::handoff_w5b::{decode_ignore, has, local_parts, pystr, pytrim, truthy};
use crate::json::{self, Json};

pub const HELP: &str = "gorilla-audit roundup: read the open sessions without waking any (no model, no message, writes nothing)\n\
  roundup sitreps --rows FILE.json [--hidden FILE.json] [--json]   the combined report of the rows (--all is the gatherer's)\n\
  roundup briefs --rows FILE.json [--folder DIR]                   the brief of each row and FINISHER.md, as JSON text (nothing is written)\n\
  roundup retire --rows FILE.json [--state DIR|--folder DIR] [--idle N] [--now T] [--json]   sessions with a brief that are idle\n\
  roundup allow [--state DIR] [--now T]                            what the owner's up-chain exception is now\n\
  roundup transcript PATH                                          last report, last ask, tool calls and lines of a Claude transcript\n\
  roundup last-report PATH                                         the last report of any provider's transcript, or its .report.md\n\
  roundup station TARGET [--stations FILE.json] [--ups A,B]        the net station of a target, the fallback line, and whether it is up the chain\n\
  roundup send-target --call FILE.json                             the kind and target of a message-sending tool call\n\
  roundup gather-desktop [--all] [--dirs A;B] [--host-session ID]   the open Claude desktop sessions as rows (JSON), newest first\n\
  roundup sitreps|briefs|retire --source claude-code [--all] [--hours N]   with no --rows, the rows are gathered here from the desktop app's records\n\
  roundup epoch VALUE [--fallback N] | midnight NOW | out-dir [--root DIR] | up-chain SENDER [--zero-session S] [--records DIR]\n\
  Opening or ending the exception (allow --up-chain, --off) and `handover --out DIR` write files: they stay in `fieldkit roundup`.\n";

const REPORT_CHARS: usize = 1800;

fn s(x: &str) -> Json { Json::Str(x.to_string()) }
fn obj(v: Vec<(&str, Json)>) -> Json { Json::Obj(v.into_iter().map(|(k, x)| (k.to_string(), x)).collect()) }
fn take(x: &str, k: usize) -> String { x.chars().take(k).collect() }
fn plen(x: &str) -> usize { x.chars().count() }

fn load(p: &str) -> Result<Json, (u8, String)> {
    let b = fs::read(p).map_err(|e| (1, format!("{p}: {e}")))?;
    json::parse(&decode_ignore(&b)).map_err(|e| (1, format!("{p}: {e}")))
}

fn text_of(msg: &Json) -> String {
    match msg.get("content") {
        Json::Str(x) => x.clone(),
        Json::Arr(a) => a.iter().filter(|b| matches!(b, Json::Obj(_)) && pystr(b.get("type")) == "text" && has(b, "type"))
            .map(|b| if truthy(b.get("text")) { pystr(b.get("text")) } else { String::new() }).collect::<Vec<_>>().join("\n"),
        _ => String::new(),
    }
}

pub(crate) struct Facts { pub(crate) last_report: String, pub(crate) last_user: String, pub(crate) calls: usize, #[allow(dead_code)] pub(crate) lines: usize }

pub(crate) fn read_transcript(path: &str) -> Facts {
    let mut f = Facts { last_report: String::new(), last_user: String::new(), calls: 0, lines: 0 };
    let Ok(b) = fs::read(path) else { return f };
    let text = String::from_utf8_lossy(&b).into_owned();
    for line in text.lines() {
        f.lines += 1;
        let Ok(d) = json::parse(line) else { continue };
        if !matches!(d, Json::Obj(_)) || truthy(d.get("isSidechain")) { continue; }
        match pystr(d.get("type")).as_str() {
            "assistant" if has(&d, "type") => {
                let msg = if truthy(d.get("message")) { d.get("message").clone() } else { Json::Obj(vec![]) };
                if let Json::Arr(a) = msg.get("content") { f.calls += a.iter().filter(|b| matches!(b, Json::Obj(_)) && pystr(b.get("type")) == "tool_use").count(); }
                let t = pytrim(&text_of(&msg)).to_string();
                if plen(&t) >= 40 { f.last_report = t; }
            }
            "user" if has(&d, "type") && !truthy(d.get("isMeta")) => {
                let t = pytrim(&text_of(d.get("message"))).to_string();
                if !t.is_empty() && !t.starts_with('<') && !take(&t, 200).contains("cross-session-message") { f.last_user = t; }
            }
            _ => {}
        }
    }
    f
}

fn msg_text(d: &Json) -> String {
    if !matches!(d, Json::Obj(_)) { return String::new(); }
    let box_ = if matches!(d.get("payload"), Json::Obj(_)) { d.get("payload") } else if matches!(d.get("message"), Json::Obj(_)) { d.get("message") } else { d };
    let role = [box_.get("role"), d.get("role"), d.get("type")].into_iter().find(|j| truthy(j)).map(pystr).unwrap_or_default();
    if pystr(box_.get("type")) == "agent_message" && has(box_, "type") { if let Json::Str(m) = box_.get("message") { return m.clone(); } }
    if !matches!(role.as_str(), "assistant" | "model" | "agent") { return String::new(); }
    let c = if has(box_, "content") { box_.get("content") } else if has(box_, "text") { box_.get("text") } else { d.get("content") };
    match c {
        Json::Str(x) => x.clone(),
        Json::Arr(a) => a.iter().filter(|b| matches!(b, Json::Obj(_))).map(|b| {
            if truthy(b.get("text")) { pystr(b.get("text")) } else if truthy(b.get("output_text")) { pystr(b.get("output_text")) } else { String::new() }
        }).collect::<Vec<_>>().join("\n"),
        _ => String::new(),
    }
}

fn last_report_any(path: &str) -> String {
    if path.is_empty() { return String::new(); }
    let p = Path::new(path);
    let stem = p.file_stem().map(|x| x.to_string_lossy().to_string()).unwrap_or_default();
    let side = p.with_file_name(format!("{stem}.report.md"));
    if side.is_file() { return fs::read(&side).map(|b| pytrim(&String::from_utf8_lossy(&b)).to_string()).unwrap_or_default(); }
    if p.extension().map(|e| e != "jsonl").unwrap_or(true) || !p.is_file() { return String::new(); }
    let Ok(b) = fs::read(p) else { return String::new() };
    let mut best = String::new();
    for line in String::from_utf8_lossy(&b).lines() {
        let Ok(d) = json::parse(line) else { continue };
        let t = pytrim(&msg_text(&d)).to_string();
        if plen(&t) >= 40 { best = t; }
    }
    best
}

fn clip(x: &str, n: usize) -> String {
    let t = pytrim(x);
    if plen(t) <= n { t.to_string() } else { format!("{} ...", take(t, n).trim_end()) }
}

fn when(ts: &Json) -> String {
    let Json::Num(t) = ts else { return "?".into() };
    if *t == 0.0 { return "?".into(); }
    let (y, m, d, hh, mm, _) = local_parts(t.floor() as i64);
    format!("{y:04}-{m:02}-{d:02} {hh:02}:{mm:02}")
}

fn provider(r: &Json) -> String { if has(r, "provider") { pystr(r.get("provider")) } else { "claude-code".into() } }
fn int(j: &Json) -> String { pystr(j) }

fn render(rows: &[Json], stamp: &str) -> String {
    let mut out: Vec<String> = vec![format!("# Roundup of {} sessions ({}); nobody was woken", rows.len(), stamp), String::new()];
    for r in rows {
        let prs: Vec<String> = r.get("prs").arr().iter().map(|p| format!("{} {}", pystr(p.get("url")).rsplit('/').next().unwrap_or(""), pystr(p.get("state")))).collect();
        let prs = if prs.is_empty() { "no PR".to_string() } else { prs.join(", ") };
        let id = pystr(r.get("id"));
        let ask = clip(&pystr_or(r.get("last_user")), 300);
        let rep = clip(&pystr_or(r.get("last_report")), REPORT_CHARS);
        out.push(format!("## {}  [{}]", pystr(r.get("title")), take(&id, 22)));
        out.push(format!("- provider {}; last activity {}; {} tool calls; {}; cwd {}", provider(r), when(r.get("last")), int(r.get("calls")), prs, pystr(r.get("cwd"))));
        out.push(format!("- last asked: {}", if ask.is_empty() { "-".to_string() } else { ask }));
        out.push("- last report:".into());
        out.push(String::new());
        out.push(if rep.is_empty() { "(none)".to_string() } else { rep });
        out.push(String::new());
    }
    out.join("\n")
}
fn pystr_or(j: &Json) -> String { if truthy(j) { pystr(j) } else { String::new() } }

fn key(r: &Json) -> String {
    let i = pystr(r.get("id"));
    if i.starts_with("local_") { return i.chars().skip(6).take(8).collect(); }
    let tail = i.split_once(':').map(|x| x.1).unwrap_or(&i);
    tail.chars().filter(|c| c.is_alphanumeric() || *c == '_').take(8).collect()
}

/// The one number for how long a kept report may be: the Python verb reads the same file.
const ROLES: &str = include_str!("../../../fieldkit/lifecycle/roles.yaml");

fn report_words() -> usize {
    ROLES.lines().skip_while(|l| l.trim_end() != "report:").skip(1).take_while(|l| l.starts_with(' '))
        .find_map(|l| l.trim().strip_prefix("max_words:")?.split('#').next()?.trim().parse().ok()).unwrap_or(2000)
}

fn pyspace(c: char) -> bool { c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c) }

/// roles.middle_out: the start and the end (or `end`) of `text`, and in between how much was left out.
fn middle_out(text: &str, words: usize, end: Option<String>) -> String {
    let mut at: Vec<(usize, usize)> = Vec::new();
    let mut from = None;
    for (i, c) in text.char_indices() {
        match (pyspace(c), from) {
            (false, None) => from = Some(i),
            (true, Some(a)) => { at.push((a, i)); from = None; }
            _ => {}
        }
    }
    if let Some(a) = from { at.push((a, text.len())); }
    let mut out = text.to_string();
    if at.len() > words {
        let last = end.unwrap_or_else(|| text[at[at.len() - words / 2].0..].to_string());
        let n = last.split(pyspace).filter(|w| !w.is_empty()).count();
        let first = words.saturating_sub(n + 8).max(1);
        out = format!("{}\n[... {} words left out here ...]\n{last}", &text[..at[first - 1].1], at.len() as i64 - first as i64 - n as i64);
    }
    let (size, long) = (words * 40, plen(&out));
    if long > size {
        let tail: String = out.chars().skip(long - size / 2).collect();
        out = format!("{}\n[... {} characters left out here ...]\n{tail}", take(&out, size / 2), long - size);
    }
    out
}

/// roles.kept: a report whole up to the limit; a longer one loses its middle and says so, never its last `ROWS:` line.
fn kept(text: &str, words: usize) -> String {
    let count = text.split(pyspace).filter(|w| !w.is_empty()).count();
    if count <= words && plen(text) <= words * 40 { return text.to_string(); }
    let rows = text.split('\n').rev().find_map(|l| l.find("ROWS:").map(|i| &l[i..]));
    let end = rows.map(|r| r.split(pyspace).filter(|w| !w.is_empty()).take(words / 2).collect::<Vec<_>>().join(" "));
    middle_out(text, words, end)
}

fn brief(r: &Json) -> String {
    let ask = clip(&pystr_or(r.get("last_user")), 1200);
    let rep = kept(&pystr_or(r.get("last_report")), report_words());
    let whole = Some(pystr_or(r.get("transcript"))).filter(|t| !t.is_empty()).unwrap_or_else(|| "none on disk".into());
    [
        format!("# Brief: {}", pystr(r.get("title"))), String::new(),
        format!("Session {} on {} (stays asleep, never message it). Folder {}. Last activity {}.", pystr(r.get("id")), provider(r), pystr(r.get("cwd")), when(r.get("last"))),
        String::new(), "## What it was last asked".into(), String::new(), if ask.is_empty() { "-".into() } else { ask }, String::new(),
        "## Its last report, in full".into(), String::new(), if rep.is_empty() { "(none)".into() } else { rep }, String::new(),
        format!("(the whole transcript, if a word was left out: {whole})"), String::new(),
        "## Rules for the finisher".into(), String::new(),
        "- Do only the LEFT items of the report above; skip anything the report says is done.".into(),
        "- Owner-only decisions: `fieldkit inbox add TITLE WHY`, then continue.".into(),
        "- Never touch fan or TPFanControl work, LFM2 work, or release publishing (held by the owner).".into(), String::new(),
    ].join("\n")
}

fn finisher(n: usize, folder: &str, order: &str) -> String {
    format!("# Finisher: close the open work of {n} sessions, one by one\n\nYou are ONE fresh session. The old sessions stay asleep: never message, resume or wake them. Read the briefs in\nthis folder ({folder}), in the order below, and finish each one's LEFT items. After each: commit, `fieldkit ship\npush --auto`, then tick it in this file. Ask no questions: owner-only decisions go to `fieldkit inbox add`.\nRun `fieldkit rotate check` between briefs; on ROTATE hand over and continue in the successor. When a brief is done,\n`fieldkit roundup retire` lists its session as ready to archive.\n\n{order}\n")
}

fn hidden_section(rows: &[Json]) -> String {
    if rows.is_empty() { return String::new(); }
    let mut out = vec![format!("# HIDDEN sessions first: {} the owner cannot see or stop (fieldkit sessions hidden)", rows.len()), String::new()];
    for x in rows {
        let why: Vec<String> = x.get("why").arr().iter().map(pystr).collect();
        out.push(format!("- {} {}, idle {}d: {}", take(&pystr(x.get("id")), 22), pystr(x.get("state")), pystr(x.get("idle_days")), why.join("; ")));
    }
    out.join("\n") + "\n\n"
}

fn is_up(target: &str, ups: &[String]) -> bool { ups.iter().any(|u| target == u || (plen(u) >= 8 && target.contains(u.as_str()))) }

fn station_of(target: &str, stations: &Json) -> String {
    let mut names: Vec<&String> = match stations { Json::Obj(m) => m.iter().map(|(k, _)| k).collect(), _ => vec![] };
    names.sort();
    for n in names {
        let rec = stations.get(n);
        if !truthy(rec.get("off")) && truthy(rec.get("host_session")) && is_up(target, &[pystr(rec.get("host_session"))]) { return n.clone(); }
    }
    String::new()
}

fn fallback_line(target: &str, stations: &Json) -> String {
    let name = station_of(target, stations);
    if !name.is_empty() {
        format!(" Queue it for the SAME target, its room hook delivers it without a wake: `python -m fieldkit zero send --to {name} TEXT`.")
    } else { " This target has no net station, so it cannot be queued; send it again when the window has passed.".to_string() }
}

fn allow_state(state: &Path, now: f64) -> Option<Json> {
    let b = fs::read(state.join("allow.json")).ok()?;
    let a = json::parse(&decode_ignore(&b)).ok()?;
    if !matches!(a, Json::Obj(_)) || !truthy(a.get("up_chain")) { return None; }
    let until = a.get("until").num().unwrap_or(0.0);
    if now >= until { return None; }
    Some(a)
}

fn allow_line(state: &Path, now: f64) -> String {
    let Some(a) = allow_state(state, now) else { return String::new() };
    let who = if pystr(a.get("scope")) == "session" { format!("session {}", pystr(a.get("session"))) } else { "every session".to_string() };
    let (_, _, _, hh, mm, _) = local_parts(a.get("until").num().unwrap_or(0.0).floor() as i64);
    format!("FAN-OUT EXCEPTION ACTIVE (owner, until {hh:02}:{mm:02}): reports up the chain from {who} are not counted. End it: fieldkit roundup allow --off")
}

fn now_secs() -> f64 { std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs_f64()).unwrap_or(0.0) }

pub fn try_run(args: &[String]) -> Option<Result<u8, (u8, String)>> {
    let (at, help_first) = if args.first().map(String::as_str) == Some("help") { (1, true) } else { (0, false) };
    if args.get(at).map(String::as_str) != Some("roundup") { return None; }
    let rest = &args[at + 1..];
    let first = rest.first().map(String::as_str).unwrap_or("");
    let writes = rest.iter().any(|a| a == "--off" || a == "--up-chain") || matches!(first, "handover");
    if !help_first && (writes || !matches!(first, "sitreps" | "briefs" | "retire" | "allow" | "transcript" | "last-report" | "station" | "send-target" | "-h" | "--help")) { return None; }
    // sitreps without --rows is the gatherer (the app's session records): still the Python verb
    // without --rows the rows are gathered here, from the Claude desktop app's records, when --source claude-code says so
    let desktop_only = rest.windows(2).any(|w| w[0] == "--source" && w[1] == "claude-code");
    if !help_first && first == "sitreps" && !rest.iter().any(|a| a == "--rows") && !desktop_only { return None; }
    if !help_first && first == "retire" && !rest.iter().any(|a| a == "--rows") && !desktop_only { return None; }
    Some(run(rest, help_first))
}

fn run(args: &[String], help_first: bool) -> Result<u8, (u8, String)> {
    let mut pos: Vec<String> = Vec::new();
    let (mut rows, mut hidden, mut json_out, mut folder, mut state, mut idle, mut now, mut call, mut stations, mut ups) = (None, None, false, None::<String>, None::<String>, 30.0f64, None::<f64>, None, None, None::<String>);
    let (mut all, mut dirs, mut host) = (false, None::<String>, None::<String>);
    let mut help = help_first;
    let mut i = 0;
    while i < args.len() {
        let a = args[i].as_str();
        let mut val = |n: &str| -> Result<String, (u8, String)> { i += 1; args.get(i).cloned().ok_or((2, format!("{n} needs a value"))) };
        match a {
            "-h" | "--help" => help = true,
            "--json" => json_out = true,
            "--rows" => rows = Some(val(a)?),
            "--hidden" => hidden = Some(val(a)?),
            "--folder" => folder = Some(val(a)?),
            "--state" => state = Some(val(a)?),
            "--idle" => idle = val(a)?.parse().map_err(|_| (2, "--idle needs a number".to_string()))?,
            "--now" => now = Some(val(a)?.parse().map_err(|_| (2, "--now needs a number".to_string()))?),
            "--call" => call = Some(val(a)?),
            "--stations" => stations = Some(val(a)?),
            "--ups" => ups = Some(val(a)?),
            "--all" => all = true,
            "--source" | "--hours" => { let _ = val(a)?; }
            "--dirs" => dirs = Some(val(a)?),
            "--host-session" => host = Some(val(a)?),
            x if x.starts_with("--") => return Err((2, format!("unrecognized arguments: {x}"))),
            x => pos.push(x.to_string()),
        }
        i += 1;
    }
    if help || pos.is_empty() { print!("{HELP}"); return Ok(if help { 0 } else { 2 }); }
    let action = pos[0].clone();
    let load_rows = |p: &Option<String>| -> Result<Vec<Json>, (u8, String)> {
        match p { Some(f) => Ok(load(f)?.arr().to_vec()), None => Ok(crate::roundup_w5b::gather(all, dirs.as_deref(), host.clone())) }
    };
    let state_dir = PathBuf::from(state.clone().unwrap_or_else(|| "state/roundup".into()));
    match action.as_str() {
        "sitreps" => {
            let rows = load_rows(&rows)?;
            if json_out { println!("{}", json_indent1(&Json::Arr(rows.clone()))); }
            else {
                let hid = match &hidden { Some(h) => load(h)?.arr().to_vec(), None => vec![] };
                let (y, m, d, hh, mm, _) = local_parts(now.unwrap_or_else(now_secs).floor() as i64);
                print!("{}{}\n", hidden_section(&hid), render(&rows, &format!("{y:04}-{m:02}-{d:02} {hh:02}:{mm:02}")));
            }
            println!("NEXT: fieldkit roundup handover   ({} sessions read, none woken)", rows.len());
            Ok(0)
        }
        "briefs" => {
            let rows = load_rows(&rows)?;
            let fol = folder.unwrap_or_else(|| "FOLDER".into());
            let mut names = Vec::new();
            let mut list = Vec::new();
            for (n, r) in rows.iter().enumerate() {
                let name = format!("{:02}-{}.md", n + 1, key(r));
                names.push(format!("- [ ] {}: {}", name, pystr(r.get("title"))));
                list.push(obj(vec![("name", s(&name)), ("text", s(&brief(r)))]));
            }
            let (y, m, d, hh, mm, _) = local_parts(now.unwrap_or_else(now_secs).floor() as i64);
            println!("{}", obj(vec![("briefs", Json::Arr(list)), ("roundup", s(&render(&rows, &format!("{y:04}-{m:02}-{d:02} {hh:02}:{mm:02}")))), ("finisher", s(&finisher(rows.len(), &fol, &names.join("\n"))))]).dump());
            Ok(0)
        }
        "retire" => {
            let rows = load_rows(&rows)?;
            let fol: Option<PathBuf> = match folder { Some(f) => Some(PathBuf::from(f)), None => {
                let mut dirs: Vec<PathBuf> = fs::read_dir(&state_dir).map(|rd| rd.flatten().map(|e| e.path()).filter(|p| p.is_dir()).collect()).unwrap_or_default();
                dirs.sort();
                dirs.pop()
            } };
            let Some(fol) = fol.filter(|f| f.is_dir()) else { println!("no handover folder: run `fieldkit roundup handover` first"); return Ok(1); };
            let mut briefed: BTreeSet<String> = BTreeSet::new();
            for e in fs::read_dir(&fol).map_err(|e| (1, e.to_string()))?.flatten() {
                let n = e.file_name().to_string_lossy().to_string();
                if let Some(stem) = n.strip_suffix(".md") {
                    let digits = stem.chars().take_while(|c| c.is_ascii_digit()).count();
                    if digits > 0 { if let Some(w) = stem[digits..].strip_prefix('-') { if !w.is_empty() && w.chars().all(|c| c.is_alphanumeric() || c == '_') { briefed.insert(w.to_string()); } } }
                }
            }
            let now = now.unwrap_or_else(now_secs);
            let ready: Vec<&Json> = rows.iter().filter(|r| briefed.contains(&key(r)) && now - r.get("last").num().unwrap_or(0.0) > idle * 60.0).collect();
            if json_out { println!("{}", Json::Arr(ready.iter().map(|r| r.get("id").clone()).collect()).dump().replace("\",\"", "\", \"")); }
            else { for r in &ready { println!("ready to archive: {}  {}{}", pystr(r.get("id")), pystr(r.get("title")), if provider(r) == "claude-code" { "" } else { "  (close it in its own tool)" }); } }
            println!("NEXT: archive each with the app's archive_session (the sitrep gate applies) or the app's button");
            Ok(0)
        }
        "allow" => {
            let l = allow_line(&state_dir, now.unwrap_or_else(now_secs));
            println!("{}", if l.is_empty() { "no fan-out exception is active (owner: fieldkit roundup allow --up-chain --until today)".to_string() } else { l });
            Ok(0)
        }
        "transcript" => {
            let p = pos.get(1).ok_or((2, "roundup transcript PATH".to_string()))?;
            let f = read_transcript(p);
            println!("{}", obj(vec![("last_report", s(&f.last_report)), ("last_user", s(&f.last_user)), ("calls", Json::Num(f.calls as f64)), ("lines", Json::Num(f.lines as f64))]).dump());
            Ok(0)
        }
        "last-report" => {
            let p = pos.get(1).ok_or((2, "roundup last-report PATH".to_string()))?;
            println!("{}", Json::Str(last_report_any(p)).dump());
            Ok(0)
        }
        "station" => {
            let target = pos.get(1).ok_or((2, "roundup station TARGET".to_string()))?;
            let st = match &stations { Some(f) => load(f)?, None => Json::Obj(vec![]) };
            let upl: Vec<String> = ups.map(|u| u.split(',').filter(|x| !x.is_empty()).map(String::from).collect()).unwrap_or_default();
            println!("{}", obj(vec![("station", s(&station_of(target, &st))), ("line", s(&fallback_line(target, &st))), ("is_up", Json::Bool(is_up(target, &upl)))]).dump());
            Ok(0)
        }
        "send-target" => {
            let c = load(call.as_deref().ok_or((2, "--call FILE.json is needed".to_string()))?)?;
            let tool = if has(&c, "tool_name") && truthy(c.get("tool_name")) { pystr(c.get("tool_name")) } else { String::new() };
            let ti = if truthy(c.get("tool_input")) { c.get("tool_input").clone() } else { Json::Obj(vec![]) };
            let (k, t) = if tool.ends_with("send_message") && tool.contains("ccd_session_mgmt") { (Some("send_message"), pystr_or(ti.get("session_id"))) }
                else if tool == "SendMessage" { (Some("SendMessage"), pystr_or(ti.get("to"))) } else { (None, String::new()) };
            println!("{}", Json::Arr(vec![k.map(s).unwrap_or(Json::Null), if k.is_some() { s(&t) } else { Json::Null }]).dump());
            Ok(0)
        }
        o => Err((2, format!("roundup: unknown action {o}"))),
    }
}

/// json.dumps(x, indent=1)
pub(crate) fn json_indent1(j: &Json) -> String {
    fn w(j: &Json, o: &mut String, l: usize) {
        let pad = |o: &mut String, l: usize| { o.push('\n'); o.push_str(&" ".repeat(l)); };
        match j {
            Json::Arr(a) if a.is_empty() => o.push_str("[]"),
            Json::Obj(m) if m.is_empty() => o.push_str("{}"),
            Json::Arr(a) => { o.push('['); for (i, v) in a.iter().enumerate() { if i > 0 { o.push(','); } pad(o, l + 1); w(v, o, l + 1); } pad(o, l); o.push(']'); }
            Json::Obj(m) => { o.push('{'); for (i, (k, v)) in m.iter().enumerate() { if i > 0 { o.push(','); } pad(o, l + 1); o.push_str(&Json::Str(k.clone()).dump()); o.push_str(": "); w(v, o, l + 1); } pad(o, l); o.push('}'); }
            other => o.push_str(&other.dump()),
        }
    }
    let mut o = String::new();
    w(j, &mut o, 0);
    o
}
