//! G17.29 wave 5: the writers and launchers, in Rust, with the same answers as the old Python readers.
//! First slice: `teach propose` (fieldkit/teach/propose.py). The drafts are written as JSON, which is YAML:
//! the same fields, read back by any YAML reader.

use std::collections::BTreeSet;
use std::fs;
use std::path::{Path, PathBuf};

use crate::json::Json;

fn s(x: &str) -> Json { Json::Str(x.to_string()) }
fn obj(v: Vec<(&str, Json)>) -> Json { Json::Obj(v.into_iter().map(|(k, x)| (k.to_string(), x)).collect()) }
fn n(x: usize) -> Json { Json::Num(x as f64) }

fn take(x: &str, k: usize) -> String { x.chars().take(k).collect() }
fn ws(c: char) -> bool { c.is_whitespace() }
fn word(c: char) -> bool { c.is_alphanumeric() || c == '_' }

/// Python's re.escape (3.7+).
fn re_escape(x: &str) -> String {
    let mut o = String::new();
    for c in x.chars() {
        if "()[]{}?*+-|^$\\.&~# \t\n\r\u{b}\u{c}".contains(c) { o.push('\\'); }
        o.push(c);
    }
    o
}

/// re.sub(r"[^a-z0-9]+", "-", x.lower())
fn slug(x: &str) -> String {
    let mut o = String::new();
    let mut gap = false;
    for c in x.to_lowercase().chars() {
        if c.is_ascii_lowercase() || c.is_ascii_digit() { gap = false; o.push(c); } else if !gap { gap = true; o.push('-'); }
    }
    o
}

struct Rec { command: String, output: String, ok: bool }

fn basename(p: &str) -> &str {
    let cut = if cfg!(windows) { p.rfind(|c| c == '/' || c == '\\') } else { p.rfind('/') };
    cut.map_or(p, |i| &p[i + 1..])
}

/// `^(cd\s+\S+\s*&&\s*)+`
fn strip_cd(mut c: &str) -> &str {
    loop {
        let Some(r) = c.strip_prefix("cd") else { return c };
        let t = r.trim_start_matches(ws);
        if t.len() == r.len() { return c; }
        let run = t.find(ws).unwrap_or(t.len());
        let mut hit = None;
        let mut e = run;
        while e >= 1 {
            if t.is_char_boundary(e) {
                let rest = t[e..].trim_start_matches(ws);
                if let Some(a) = rest.strip_prefix("&&") { hit = Some(a.trim_start_matches(ws)); break; }
            }
            e -= 1;
        }
        match hit { Some(a) => c = a, None => return c }
    }
}

/// `^(\w+=\S+\s+)+`
fn strip_env(mut c: &str) -> &str {
    loop {
        let w = c.find(|ch: char| !word(ch)).unwrap_or(c.len());
        if w == 0 || !c[w..].starts_with('=') { return c; }
        let r = &c[w + 1..];
        let run = r.find(ws).unwrap_or(r.len());
        if run == 0 || run == r.len() { return c; }
        c = r[run..].trim_start_matches(ws);
    }
}

fn split_cmds(c: &str) -> Vec<&str> {
    let b = c.as_bytes();
    let (mut out, mut from, mut i) = (Vec::new(), 0, 0);
    while i < b.len() {
        let two = i + 1 < b.len() && ((b[i] == b'&' && b[i + 1] == b'&') || (b[i] == b'|' && b[i + 1] == b'|'));
        if two { out.push(&c[from..i]); i += 2; from = i; }
        else if b[i] == b';' || b[i] == b'|' { out.push(&c[from..i]); i += 1; from = i; }
        else { i += 1; }
    }
    out.push(&c[from..]);
    out
}

const SKIP: [&str; 12] = ["cd", "echo", "printf", "cat", "ls", "tail", "head", "wc", "du", "df", "stat", "true"];

pub fn program(command: &str) -> String {
    let c = strip_env(strip_cd(command.trim()));
    for part in split_cmds(c) {
        let p = part.trim();
        let w = if p.is_empty() { "" } else { p.split(' ').next().unwrap_or("") };
        let w = basename(w);
        if !w.is_empty() && !SKIP.contains(&w) { return w.to_string(); }
    }
    if c.is_empty() { String::new() } else { basename(c.split(' ').next().unwrap_or("")).to_string() }
}

fn verify_line(output: &str) -> String {
    for line in output.lines().map(str::trim).filter(|l| !l.is_empty()).collect::<Vec<_>>().into_iter().rev() {
        let numeric = line.chars().all(|c| c.is_ascii_digit() || ".,% ".contains(c));
        if line.chars().count() > 6 && !line.starts_with('/') && !numeric { return take(line, 80); }
    }
    String::new()
}

/// `^### (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\s+\$ (.*)$` -> the command
fn head_sh(l: &str) -> Option<String> {
    let r = l.strip_prefix("### ")?;
    let t: Vec<char> = r.chars().take(19).collect();
    if t.len() != 19 { return None; }
    for (c, p) in t.iter().zip("dddd-dd-dd dd:dd:dd".chars()) {
        if (p == 'd' && !c.is_ascii_digit()) || (p != 'd' && *c != p) { return None; }
    }
    let rest = &r[19..];
    let rest2 = rest.trim_start_matches(ws);
    if rest2.len() == rest.len() { return None; }
    Some(rest2.strip_prefix("$ ")?.to_string())
}

/// `^### \d+\. (\S* ?\S*)\s+(\w+)(?:: (.*))?$`: does the heading match?
fn head_fk(l: &str) -> bool {
    let Some(r) = l.strip_prefix("### ") else { return false };
    let d = r.find(|c: char| !c.is_ascii_digit()).unwrap_or(r.len());
    if d == 0 { return false; }
    let Some(s0) = r[d..].strip_prefix(". ") else { return false };
    let ends: Vec<usize> = s0.char_indices().map(|(i, _)| i).chain(std::iter::once(s0.len())).collect();
    for &e in &ends {
        let g = &s0[..e];
        let spaces = g.chars().filter(|c| ws(*c)).count();
        if spaces > 1 || (spaces == 1 && !g.contains(' ')) { continue; }
        let rest = &s0[e..];
        let lead = rest.len() - rest.trim_start_matches(ws).len();
        if lead == 0 { continue; }
        for k in rest[..lead].char_indices().map(|(i, c)| i + c.len_utf8()) {
            let w = &rest[k..];
            let wl = w.find(|c: char| !word(c)).unwrap_or(w.len());
            for we in w[..wl].char_indices().map(|(i, c)| i + c.len_utf8()) {
                let tail = &w[we..];
                if tail.is_empty() || tail.starts_with(": ") { return true; }
            }
        }
    }
    false
}

fn parse(text: &str) -> Vec<Rec> {
    let mut recs: Vec<Rec> = Vec::new();
    let mut cur: Option<(Rec, Option<bool>)> = None;
    let (mut mode, mut buf): (Option<String>, Vec<&str>) = (None, Vec::new());
    for line in text.lines() {
        let head = head_sh(line).or_else(|| if head_fk(line) { Some(String::new()) } else { None });
        if let Some(cmd) = head {
            if let Some((r, ok)) = cur.take() { recs.push(Rec { ok: ok.unwrap_or(true), ..r }); }
            cur = Some((Rec { command: cmd, output: String::new(), ok: true }, None));
            mode = None; buf.clear();
            continue;
        }
        let Some((r, ok)) = cur.as_mut() else { continue };
        if let Some(f) = line.strip_prefix("```") {
            match mode.take() {
                None => { let m = f.trim(); mode = Some(if m.is_empty() { "text".into() } else { m.into() }); buf.clear(); }
                Some(m) => {
                    let body = buf.join("\n");
                    if (m == "bash" || m == "powershell") && r.command.is_empty() { r.command = body.trim().to_string(); } else { r.output = body; }
                }
            }
            continue;
        }
        if mode.is_some() { buf.push(line); continue; }
        if let Some(d) = line.strip_prefix("exit=") {
            if !d.is_empty() && d.chars().all(|c| c.is_ascii_digit()) { *ok = Some(d.trim_start_matches('0').is_empty()); }
        } else if line.trim() == "FAILED" { *ok = Some(false); }
        else if line.trim() == "ok" { *ok = Some(true); }
    }
    if let Some((r, ok)) = cur { recs.push(Rec { ok: ok.unwrap_or(true), ..r }); }
    recs
}

fn home_dir() -> String {
    std::env::var(if cfg!(windows) { "USERPROFILE" } else { "HOME" }).unwrap_or_default()
}

/// `teach propose LOG --out DIR [--name N] [--home H]`
pub fn teach(rest: &[String], out: Option<PathBuf>, home: Option<PathBuf>, json: bool) -> Result<u8, (u8, String)> {
    let usage = "teach propose LOG.md --out DIR [--name N] [--home H]";
    if rest.first().map(String::as_str) != Some("propose") { return teach_log(rest, out, home, json); }
    let mut log = None;
    let mut name = None;
    let mut i = 1;
    while i < rest.len() {
        if rest[i] == "--name" { i += 1; name = Some(rest.get(i).ok_or((2, "--name needs a value".to_string()))?.clone()); }
        else { log = Some(rest[i].clone()); }
        i += 1;
    }
    let (Some(log), Some(out)) = (log, out) else { return Err((2, usage.into())) };
    let p = Path::new(&log);
    if !p.is_file() { println!("no such log: {}", p.display()); return Ok(1); }
    let text = String::from_utf8_lossy(&fs::read(p).map_err(|e| (1, e.to_string()))?).into_owned();
    let recs = parse(&text);
    if recs.is_empty() { println!("{} holds no commands in either log shape", p.display()); return Ok(1); }
    let name = name.unwrap_or_else(|| {
        let stem = p.file_stem().map(|x| x.to_string_lossy().into_owned()).unwrap_or_default();
        take(slug(&stem).trim_matches('-'), 40)
    });
    let home = home.map(|h| h.to_string_lossy().into_owned()).unwrap_or_else(home_dir);
    let mut stages: Vec<(String, String, String)> = Vec::new();
    let mut sigs: Vec<Json> = Vec::new();
    let mut by_prog: Vec<(String, Vec<String>)> = Vec::new();
    for r in &recs {
        let prog = { let x = program(&r.command); if x.is_empty() { "shell".to_string() } else { x } };
        let cmd = r.command.replace(&home, "{home}").replace("~/", "{home}/");
        match by_prog.iter_mut().find(|(p, _)| *p == prog) { Some((_, v)) => v.push(cmd.clone()), None => by_prog.push((prog.clone(), vec![cmd.clone()])) }
        if !r.ok {
            let last = { let v = verify_line(&r.output); if v.is_empty() { "(no output)".to_string() } else { v } };
            sigs.push(obj(vec![
                ("id", s(&format!("{}-{}", slug(&prog), sigs.len() + 1))), ("pattern", s(&take(&re_escape(&last), 160))), ("check", Json::Null),
                ("cause", s(&format!("TO FILL: what the log cannot know. The command was: {}", take(&cmd, 120)))), ("fix", s("TO FILL"))]));
            continue;
        }
        stages.push((prog, cmd, verify_line(&r.output)));
    }
    let out_stages: Vec<Json> = stages.iter().enumerate().map(|(i, (prog, cmd, v))| {
        let mut st = vec![("id", s(&format!("{}-{}", slug(prog), i + 1))), ("platforms", Json::Arr(vec![s("linux")])),
            ("run", obj(vec![("cmd", Json::Arr(vec![s("bash"), s("-lc"), s(cmd)]))]))];
        if !v.is_empty() {
            st.push(("verify", Json::Arr(vec![obj(vec![("output_contains", s(&re_escape(v)))])])));
            st.push(("verify_from_log", Json::Bool(true)));
        }
        obj(st)
    }).collect();
    let pipeline = obj(vec![("name", s(&name)),
        ("description", s("DRAFT from a teaching log: every stage is a command that was run once; every verify row is a line it printed that time. Edit before believing.")),
        ("vars", obj(vec![("home", s("${HOME}"))])), ("stages", Json::Arr(out_stages.clone()))]);
    let cards: Vec<Json> = by_prog.iter().filter_map(|(p, cmds)| {
        let distinct = cmds.iter().collect::<BTreeSet<_>>().len();
        if distinct < 2 || ["bash", "python3", "python"].contains(&p.as_str()) { return None; }
        Some(obj(vec![("id", s(&slug(p))), ("title", s("TO FILL")), ("harness", s("desk")),
            ("entry", Json::Arr(vec![s("bash"), s("-lc"), s(&cmds[0])])), ("seen", n(cmds.len())), ("distinct", n(distinct))]))
    }).collect();
    let failed = recs.iter().filter(|r| !r.ok).count();
    fs::create_dir_all(&out).map_err(|e| (1, e.to_string()))?;
    let put = |f: &str, j: &Json| fs::write(out.join(f), j.pretty() + "\n").map_err(|e| (1u8, e.to_string()));
    put("pipeline-draft.yaml", &pipeline)?;
    put("signatures-draft.yaml", &obj(vec![("signatures", Json::Arr(sigs.clone()))]))?;
    put("cards-draft.yaml", &obj(vec![("candidates", Json::Arr(cards.clone()))]))?;
    let pname = p.file_name().map(|x| x.to_string_lossy().into_owned()).unwrap_or_default();
    fs::write(out.join("PROPOSAL.md"), format!(
        "# Proposal from {pname}\n\n- commands read: {}, failed: {failed}\n- pipeline-draft.yaml: {} stage(s); every verify row is marked verify_from_log: it proves only that the command printed that line once\n- signatures-draft.yaml: {} stub(s), cause and fix TO FILL\n- cards-draft.yaml: {} candidate(s), title TO FILL\n\nNext: edit the drafts, copy pipeline-draft.yaml to fieldkit/build/pipelines/{name}.yaml, then\n`fieldkit pipeline plan {name}` (changes nothing) before any `run`.\n",
        recs.len(), out_stages.len(), sigs.len(), cards.len())).map_err(|e| (1, e.to_string()))?;
    let res = obj(vec![("ok", Json::Bool(true)), ("out", s(&out.to_string_lossy())), ("commands", n(recs.len())), ("failed", n(failed)),
        ("stages", n(out_stages.len())), ("signatures", n(sigs.len())), ("cards", n(cards.len()))]);
    if json { println!("{}", res.dump()); } else {
        println!("{}: {} commands, {} failed, {} stages, {} signature stubs, {} card candidates", out.display(), recs.len(), failed, out_stages.len(), sigs.len(), cards.len());
    }
    println!("NEXT: edit the drafts in {}, then fieldkit pipeline plan {}", out.display(), name);
    Ok(0)
}

// ---- teach log: fieldkit/teach/__init__.py (calls, render, write) ----

struct Call { time: String, tool: String, command: String, description: String, result: String, error: bool }

fn block_text(b: &Json) -> String {
    match b.get("content") {
        Json::Str(x) => x.clone(),
        Json::Arr(a) => a.iter().filter(|x| matches!(x, Json::Obj(_)) && x.get("type").s() == "text").map(|x| x.get("text").s().to_string()).collect::<Vec<_>>().join("\n"),
        _ => String::new(),
    }
}

fn calls(text: &str, tools: &[String], since: &str) -> Vec<Call> {
    let mut out: Vec<Call> = Vec::new();
    let mut pending: Vec<(String, usize)> = Vec::new();
    for line in text.lines() {
        let Ok(d) = crate::json::parse(line) else { continue };
        let t = d.get("timestamp").s().to_string();
        let Json::Arr(content) = d.at("message.content") else { continue };
        for b in content {
            let k = b.get("type").s();
            if k == "tool_use" && tools.iter().any(|x| x == b.get("name").s()) {
                if !since.is_empty() && !t.is_empty() && t.as_str() < since { continue; }
                let inp = b.get("input");
                out.push(Call { time: t.clone(), tool: b.get("name").s().to_string(), command: inp.get("command").text(), description: inp.get("description").text(), result: String::new(), error: false });
                pending.push((b.get("id").s().to_string(), out.len() - 1));
            } else if k == "tool_result" {
                let id = b.get("tool_use_id").s();
                if let Some(pos) = pending.iter().position(|(i, _)| i == id) {
                    let (_, ix) = pending.remove(pos);
                    out[ix].result = block_text(b);
                    out[ix].error = matches!(b.get("is_error"), Json::Bool(true));
                }
            }
        }
    }
    out
}

fn now_local_text() -> String {
    let secs = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs() as i64).unwrap_or(0);
    let (days, rem) = (secs.div_euclid(86400), secs.rem_euclid(86400));
    let z = days + 719468;
    let era = z.div_euclid(146097);
    let doe = z - era * 146097;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    let y = yoe + era * 400 + if m <= 2 { 1 } else { 0 };
    format!("{:04}-{:02}-{:02} {:02}:{:02}", y, m, d, rem / 3600, (rem % 3600) / 60)
}

fn render(recs: &[Call], title: &str, source: &str, max_chars: usize) -> String {
    let base = source.rsplit(|c| c == '/' || c == '\\').next().unwrap_or(source);
    let failed = recs.iter().filter(|r| r.error).count();
    let mut o: Vec<String> = vec![format!("# {}", title), String::new(),
        format!("Every shell command of session `{}`, in order, with what came back.", base),
        format!("Written by `fieldkit teach` on {}. {} command(s), {} failed.", now_local_text(), recs.len(), failed),
        "The session's own words are left out on purpose: this is what was RUN, not what was said.".to_string(), String::new()];
    for (i, r) in recs.iter().enumerate() {
        let when: String = if r.time.is_empty() { String::new() } else { take(&r.time.replace('T', " "), 19) };
        o.push(format!("### {}. {}  {}", i + 1, when, r.tool) + &if r.description.is_empty() { String::new() } else { format!(": {}", r.description) });
        o.push(if r.tool == "Bash" { "```bash" } else { "```powershell" }.to_string());
        o.push(r.command.trim_end().to_string());
        o.push("```".to_string());
        let res = r.result.trim_end();
        let total = r.result.chars().count();
        let shown = if res.chars().count() > max_chars { format!("{}\n... ({} more characters not shown)", take(res, max_chars), total - max_chars) } else { res.to_string() };
        o.push("```text".to_string());
        o.push(if shown.is_empty() { "(no output)".to_string() } else { shown });
        o.push("```".to_string());
        o.push(if r.error { "FAILED" } else { "ok" }.to_string());
        o.push(String::new());
    }
    let tools: BTreeSet<&str> = recs.iter().map(|r| r.tool.as_str()).collect();
    let mut firsts: Vec<String> = Vec::new();
    for r in recs {
        let squeezed = r.command.trim().split_whitespace().collect::<Vec<_>>().join(" ");
        let w = take(&squeezed, 60);
        let head = w.split(' ').next().unwrap_or("").to_string();
        if !head.is_empty() && !firsts.contains(&head) { firsts.push(head); }
    }
    let tl = if tools.is_empty() { "none".to_string() } else { tools.into_iter().collect::<Vec<_>>().join(", ") };
    o.push("## Summary".to_string());
    o.push(String::new());
    o.push(format!("- tools: {}", tl));
    o.push(format!("- distinct first words: {} ({})", firsts.len(), firsts.iter().take(40).cloned().collect::<Vec<_>>().join(", ")));
    o.push(format!("- failed: {} of {}", failed, recs.len()));
    o.push(String::new());
    o.join("\n")
}

fn newest_transcript(home: &str, id: &str) -> Option<PathBuf> {
    let proj = Path::new(home).join(".claude").join("projects");
    let mut best: Option<(std::time::SystemTime, PathBuf)> = None;
    for d in fs::read_dir(&proj).ok()?.flatten() {
        let Ok(rd) = fs::read_dir(d.path()) else { continue };
        for f in rd.flatten() {
            let name = f.file_name().to_string_lossy().into_owned();
            if !name.ends_with(".jsonl") || !name.starts_with(id) { continue; }
            let m = f.metadata().and_then(|m| m.modified()).unwrap_or(std::time::UNIX_EPOCH);
            if id.is_empty() { if best.as_ref().map_or(true, |(t, _)| m > *t) { best = Some((m, f.path())); } }
            else { return Some(f.path()); }
        }
    }
    best.map(|(_, p)| p)
}

/// `teach [SESSION|newest|FILE] --out LOG.md [--since T] [--tools A,B] [--max-chars N] [--title T] [--home H]`
pub fn teach_log(rest: &[String], out: Option<PathBuf>, home: Option<PathBuf>, json: bool) -> Result<u8, (u8, String)> {
    let usage = "teach [SESSION|newest|FILE] --out LOG.md [--since T] [--tools Bash,PowerShell] [--max-chars N] [--title T]";
    let (mut sess, mut since, mut tools, mut max, mut title) = (String::new(), String::new(), vec!["Bash".to_string(), "PowerShell".to_string()], 4000usize, "Teaching log".to_string());
    let mut i = 0;
    while i < rest.len() {
        let mut val = |i: &mut usize| -> Result<String, (u8, String)> { *i += 1; rest.get(*i).cloned().ok_or((2, format!("{} needs a value", rest[*i - 1]))) };
        match rest[i].as_str() {
            "--since" => since = val(&mut i)?,
            "--tools" => tools = val(&mut i)?.split(',').map(|x| x.to_string()).collect(),
            "--max-chars" => max = val(&mut i)?.parse().map_err(|_| (2, "--max-chars needs a number".to_string()))?,
            "--title" => title = val(&mut i)?,
            x => sess = x.to_string(),
        }
        i += 1;
    }
    let Some(out) = out else { return Err((2, usage.into())) };
    let hd = home.map(|h| h.to_string_lossy().into_owned()).unwrap_or_else(home_dir);
    let path = if Path::new(&sess).is_file() { Some(PathBuf::from(&sess)) } else { newest_transcript(&hd, if sess == "newest" { "" } else { &sess }) };
    let Some(path) = path.filter(|p| p.is_file()) else {
        println!("no transcript found for '{}' under ~/.claude/projects", sess);
        return Ok(1);
    };
    let text = String::from_utf8_lossy(&fs::read(&path).map_err(|e| (1, e.to_string()))?).into_owned();
    let recs = calls(&text, &tools, &since);
    let body = render(&recs, &title, &path.to_string_lossy(), max);
    fs::write(&out, body).map_err(|e| (1, e.to_string()))?;
    let failed = recs.iter().filter(|r| r.error).count();
    if json {
        println!("{}", obj(vec![("ok", Json::Bool(true)), ("source", s(&path.to_string_lossy())), ("out", s(&out.to_string_lossy())), ("commands", n(recs.len())), ("failed", n(failed))]).dump());
    } else {
        println!("{}: {} commands, {} failed", out.display(), recs.len(), failed);
    }
    Ok(0)
}

/// Entry from main.rs: own option parsing, so --since, --tools, --max-chars and --name are this module's.
pub fn run(args: &[String]) -> Result<u8, (u8, String)> {
    let (mut out, mut home, mut json) = (None, None, false);
    let mut rest: Vec<String> = Vec::new();
    let mut i = 0;
    while i < args.len() {
        let a = args[i].as_str();
        if a == "--out" || a == "--home" || a == "--format" {
            i += 1;
            let v = args.get(i).ok_or((2, format!("{} needs a value", a)))?;
            match a { "--out" => out = Some(PathBuf::from(v)), "--home" => home = Some(PathBuf::from(v)), _ => json = v == "json" }
        } else { rest.push(args[i].clone()); }
        i += 1;
    }
    teach(&rest, out, home, json)
}
