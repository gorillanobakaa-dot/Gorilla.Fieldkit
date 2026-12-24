//! Dependencies (proposal GA016, section 11.3): discover what is installed, say what a folder needs, write a plan
//! with an ID, and install it only after one explicit "yes" typed at a real terminal. Windows uses winget (user
//! scope, or machine scope behind one UAC prompt); Linux uses the distribution's package manager behind sudo; macOS
//! uses brew. Nothing is ever piped from the internet into a shell, the audit commands themselves never install, and
//! without a terminal the plan is printed and nothing runs. Every install writes a receipt. No versions are pinned
//! (owner rule: never pin versions); the receipt records the version that was actually installed.

use std::fs;
use std::io::{BufRead, IsTerminal, Write};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

use crate::{js, proc, reader::which, tool_version, SKIP_DIRS};

pub struct Dep {
    pub name: &'static str,
    pub probes: &'static [&'static str],
    pub why: &'static str,
    pub winget: Option<&'static str>,
    pub apt: Option<&'static str>,
    pub dnf: Option<&'static str>,
    pub pacman: Option<&'static str>,
    pub brew: Option<&'static str>,
    pub size: &'static str,
}

pub const CATALOG: &[Dep] = &[
    Dep { name: "git", probes: &["git"], why: "git, triage, verdict, remote", winget: Some("Git.Git"), apt: Some("git"), dnf: Some("git"), pacman: Some("git"), brew: Some("git"), size: "~300 MB" },
    Dep { name: "gh", probes: &["gh"], why: "remote: pull requests and CI state", winget: Some("GitHub.cli"), apt: Some("gh"), dnf: Some("gh"), pacman: Some("github-cli"), brew: Some("gh"), size: "~40 MB" },
    Dep { name: "yt-dlp", probes: &["yt-dlp"], why: "convert: YouTube subtitles", winget: Some("yt-dlp.yt-dlp"), apt: Some("yt-dlp"), dnf: Some("yt-dlp"), pacman: Some("yt-dlp"), brew: Some("yt-dlp"), size: "~20 MB" },
    Dep { name: "ffmpeg", probes: &["ffmpeg"], why: "convert: audio and video before speech to text", winget: Some("Gyan.FFmpeg"), apt: Some("ffmpeg"), dnf: Some("ffmpeg-free"), pacman: Some("ffmpeg"), brew: Some("ffmpeg"), size: "~180 MB" },
    Dep { name: "whisper", probes: &["whisper-cli", "whisper"], why: "convert: speech to text with a local model (also needs a ggml model file)", winget: None, apt: None, dnf: None, pacman: None, brew: Some("whisper-cpp"), size: "~10 MB + model 75 MB-3 GB" },
];

const AV: &[&str] = &["mp3", "wav", "m4a", "flac", "ogg", "opus", "aac", "wma", "mp4", "mkv", "webm", "mov", "avi"];

pub fn manager() -> &'static str {
    let list: &[&'static str] = if cfg!(windows) { &["winget"] } else { &["apt-get", "dnf", "pacman", "brew"] };
    list.iter().copied().find(|m| which(m).is_some()).unwrap_or("")
}

fn pkg(d: &Dep, m: &str) -> Option<&'static str> {
    match m { "winget" => d.winget, "apt-get" => d.apt, "dnf" => d.dnf, "pacman" => d.pacman, "brew" => d.brew, _ => None }
}

pub fn present(d: &Dep) -> Option<(PathBuf, String)> {
    let p = d.probes.iter().find_map(|t| which(t))?;
    let v = tool_version(&p.to_string_lossy()).unwrap_or_default();
    Some((p, v))
}

pub fn state_dir() -> PathBuf {
    let base = std::env::var_os("LOCALAPPDATA").map(PathBuf::from)
        .or_else(|| std::env::var_os("XDG_STATE_HOME").map(PathBuf::from))
        .or_else(|| std::env::var_os("HOME").map(|h| PathBuf::from(h).join(".local").join("state")))
        .unwrap_or_else(std::env::temp_dir);
    base.join("gorilla-audit")
}

fn is_admin() -> bool {
    if cfg!(windows) {
        proc::command("net").arg("session").stdin(Stdio::null()).output().map(|o| o.status.success()).unwrap_or(false)
    } else {
        proc::command("id").arg("-u").stdin(Stdio::null()).output().map(|o| String::from_utf8_lossy(&o.stdout).trim() == "0").unwrap_or(false)
    }
}

/// The files one look at a folder reads.
pub const LOOK_AT: usize = 50_000;

/// Which catalog entries a folder (or a YouTube URL) needs, from what is in it; false when the look stopped at `most`.
pub fn needs(path: &str, most: usize) -> (Vec<&'static str>, bool) {
    let mut n: Vec<&'static str> = Vec::new();
    if path.contains("youtube.com/") || path.contains("youtu.be/") { return (vec!["yt-dlp"], true); }
    let mut stack = vec![PathBuf::from(path)];
    let (mut seen, mut whole) = (0usize, true);
    while let Some(p) = stack.pop() {
        seen += 1;
        if seen > most { whole = false; break; }
        let name = p.file_name().map(|s| s.to_string_lossy().to_lowercase()).unwrap_or_default();
        if name == ".git" { n.push("git"); continue; }
        if p.is_dir() {
            if SKIP_DIRS.contains(&name.as_str()) && name != ".git" { continue; }
            if let Ok(rd) = fs::read_dir(&p) { for e in rd.flatten() { stack.push(e.path()); } }
        } else if let Some(ext) = p.extension().map(|e| e.to_string_lossy().to_lowercase()) {
            if AV.contains(&ext.as_str()) { n.push("ffmpeg"); n.push("whisper"); }
        }
    }
    n.sort();
    n.dedup();
    (n, whole)
}

pub struct Plan {
    pub id: String,
    pub manager: String,
    pub machine: bool,
    pub deps: Vec<String>,
    pub cmds: Vec<Vec<String>>,
    pub manual: Vec<String>,
}

fn fnv(s: &str) -> String {
    let mut h: u64 = 0xcbf29ce484222325;
    for b in s.bytes() { h ^= b as u64; h = h.wrapping_mul(0x100000001b3); }
    format!("{:012x}", h & 0xffff_ffff_ffff)
}

pub fn make_plan(only: Option<&[&str]>, machine: bool) -> Plan {
    let m = manager();
    let missing: Vec<&Dep> = CATALOG.iter().filter(|d| only.map_or(true, |o| o.contains(&d.name))).filter(|d| present(d).is_none()).collect();
    let mut cmds: Vec<Vec<String>> = Vec::new();
    let (mut deps, mut manual, mut pkgs) = (Vec::new(), Vec::new(), Vec::new());
    for d in &missing {
        match pkg(d, m) {
            Some(p) => { deps.push(d.name.to_string()); pkgs.push(p); }
            None => manual.push(format!("{}: no {} package known; build whisper.cpp from source or install it by hand, then put a ggml model next to it", d.name, if m.is_empty() { "package manager" } else { m })),
        }
    }
    let root = is_admin();
    match m {
        "winget" => for p in &pkgs {
            cmds.push(["winget", "install", "--id", p, "--exact", "--source", "winget", "--scope", if machine { "machine" } else { "user" }].iter().map(|s| s.to_string()).collect());
        },
        "" => {}
        mgr if !pkgs.is_empty() => {
            let mut c: Vec<String> = Vec::new();
            if mgr != "brew" && !root { c.push("sudo".into()); }
            c.push(mgr.into());
            c.push(if mgr == "pacman" { "-S".into() } else { "install".into() });
            c.extend(pkgs.iter().map(|s| s.to_string()));
            cmds.push(c);
        }
        _ => {}
    }
    if m.is_empty() && !missing.is_empty() { manual.push("no package manager found (winget, apt-get, dnf, pacman or brew)".into()); }
    let body = format!("{}|{}|{:?}|{:?}", m, machine, cmds, manual);
    Plan { id: fnv(&body), manager: m.into(), machine, deps, cmds, manual }
}

pub fn save(p: &Plan) -> Result<PathBuf, String> {
    let dir = state_dir().join("plans");
    fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    let mut s = format!("id={}\nmanager={}\nmachine={}\n", p.id, p.manager, p.machine as u8);
    for d in &p.deps { s.push_str(&format!("dep={d}\n")); }
    for c in &p.cmds { s.push_str(&format!("cmd={}\n", c.join("\u{1f}"))); }
    for m in &p.manual { s.push_str(&format!("manual={m}\n")); }
    let f = dir.join(format!("{}.plan", p.id));
    fs::write(&f, s).map_err(|e| e.to_string())?;
    Ok(f)
}

pub fn load(id: &str) -> Result<Plan, String> {
    if !id.chars().all(|c| c.is_ascii_hexdigit()) { return Err(format!("plan id {id:?}: expected the hex id `deps plan` printed")); }
    let f = state_dir().join("plans").join(format!("{id}.plan"));
    let s = fs::read_to_string(&f).map_err(|_| format!("no plan {id}; run `ga deps plan` first"))?;
    let mut p = Plan { id: id.into(), manager: String::new(), machine: false, deps: vec![], cmds: vec![], manual: vec![] };
    for l in s.lines() {
        let (k, v) = l.split_once('=').unwrap_or((l, ""));
        match k {
            "manager" => p.manager = v.into(),
            "machine" => p.machine = v == "1",
            "dep" => p.deps.push(v.into()),
            "cmd" => p.cmds.push(v.split('\u{1f}').map(String::from).collect()),
            "manual" => p.manual.push(v.into()),
            _ => {}
        }
    }
    Ok(p)
}

pub fn describe(p: &Plan) -> String {
    let mut s = format!("PLAN {}  manager {}  scope {}\n", p.id, if p.manager.is_empty() { "none" } else { &p.manager }, if p.machine { "machine (one UAC / sudo prompt)" } else if p.manager == "winget" { "user (no admin)" } else { "system (sudo)" });
    for d in &p.deps {
        let c = CATALOG.iter().find(|c| c.name == d);
        s.push_str(&format!("  install {:<8} {:<26} for {}\n", d, c.map_or("", |c| c.size), c.map_or("", |c| c.why)));
    }
    for c in &p.cmds { s.push_str(&format!("  runs:   {}\n", c.join(" "))); }
    for m in &p.manual { s.push_str(&format!("  MANUAL  {m}\n")); }
    s.push_str("  network: downloads from the package manager's own source; nothing is piped into a shell\n");
    if p.deps.is_empty() && p.manual.is_empty() { s.push_str("  nothing missing\n"); }
    s
}

fn b64(data: &[u8]) -> String {
    const T: &[u8] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut o = String::new();
    for ch in data.chunks(3) {
        let n = (ch[0] as u32) << 16 | (*ch.get(1).unwrap_or(&0) as u32) << 8 | *ch.get(2).unwrap_or(&0) as u32;
        for i in 0..4 { o.push(if i <= ch.len() { T[(n >> (18 - 6 * i) & 63) as usize] as char } else { '=' }); }
    }
    o
}

/// Runs the commands of an approved plan. Machine scope on Windows: one elevated PowerShell (one UAC prompt) runs
/// every winget line; it waits, and its exit code is the last winget's.
fn execute(p: &Plan) -> Vec<(String, i32)> {
    let mut res = Vec::new();
    if p.manager == "winget" && p.machine && !is_admin() {
        let inner: String = p.cmds.iter().map(|c| c.join(" ")).collect::<Vec<_>>().join("; ") + "; exit $LASTEXITCODE";
        let enc: Vec<u8> = inner.encode_utf16().flat_map(|u| u.to_le_bytes()).collect();
        let outer = format!("$p = Start-Process -FilePath powershell -Verb RunAs -Wait -PassThru -ArgumentList '-NoProfile','-EncodedCommand','{}'; exit $p.ExitCode", b64(&enc));
        let code = Command::new("powershell").args(["-NoProfile", "-Command", &outer]).status().map(|s| s.code().unwrap_or(1)).unwrap_or(1);
        res.push((format!("(elevated, UAC) {inner}"), code));
        return res;
    }
    for c in &p.cmds {
        let code = Command::new(&c[0]).args(&c[1..]).status().map(|s| s.code().unwrap_or(1)).unwrap_or(127);
        res.push((c.join(" "), code));
    }
    res
}

/// One approval for the whole plan, at a real terminal only. Returns the exit code.
pub fn install(id: &str, json: bool) -> Result<u8, String> {
    let p = load(id)?;
    print!("{}", describe(&p));
    if p.cmds.is_empty() { println!("NEXT: nothing to install; ga deps scan"); return Ok(if p.manual.is_empty() { 0 } else { 3 }); }
    if !std::io::stdin().is_terminal() {
        println!("NOT INTERACTIVE: plan printed, nothing installed. Run `ga deps install {id}` yourself in a terminal.");
        return Ok(3);
    }
    print!("Install the {} package(s) above? Type yes to approve: ", p.deps.len());
    let _ = std::io::stdout().flush();
    let mut ans = String::new();
    let _ = std::io::stdin().lock().read_line(&mut ans);
    if ans.trim() != "yes" { println!("DECLINED: nothing installed."); return Ok(1); }
    let ran = execute(&p);
    let after: Vec<String> = p.deps.iter().map(|d| {
        let st = CATALOG.iter().find(|c| c.name == d).and_then(present);
        format!("{}:{}", js(d), st.map(|(path, v)| format!("{{\"path\":{},\"version\":{}}}", js(&path.to_string_lossy()), js(&v))).unwrap_or_else(|| "null".into()))
    }).collect();
    let ok = after.iter().all(|a| !a.ends_with(":null"));
    let ts = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);
    let receipt = format!("{{\"plan\":{},\"unix_time\":{},\"manager\":{},\"machine\":{},\"ran\":[{}],\"present_after\":{{{}}},\"all_present\":{}}}",
        js(id), ts, js(&p.manager), p.machine, ran.iter().map(|(c, x)| format!("{{\"cmd\":{},\"exit\":{}}}", js(c), x)).collect::<Vec<_>>().join(","), after.join(","), ok);
    let dir = state_dir().join("receipts");
    let _ = fs::create_dir_all(&dir);
    let rf = dir.join(format!("{id}.json"));
    let _ = fs::write(&rf, &receipt);
    if json { println!("{receipt}"); } else {
        for (c, x) in &ran { println!("{} exit {x}: {c}", if *x == 0 { "OK  " } else { "FAIL" }); }
        println!("{} receipt: {}", if ok { "INSTALLED" } else { "NOT ALL PRESENT (open a new terminal if PATH changed)" }, rf.display());
        println!("NEXT: ga deps scan");
    }
    Ok(if ok { 0 } else { 3 })
}

pub fn scan_text(json: bool) -> (String, bool) {
    let rows: Vec<(&Dep, Option<(PathBuf, String)>)> = CATALOG.iter().map(|d| (d, present(d))).collect();
    let all = rows.iter().all(|r| r.1.is_some());
    if json {
        let items: Vec<String> = rows.iter().map(|(d, s)| format!("{{\"name\":{},\"present\":{},\"path\":{},\"version\":{},\"for\":{}}}", js(d.name), s.is_some(),
            s.as_ref().map(|x| js(&x.0.to_string_lossy())).unwrap_or("null".into()), s.as_ref().map(|x| js(&x.1)).unwrap_or("null".into()), js(d.why))).collect();
        return (format!("{{\"manager\":{},\"admin\":{},\"deps\":[{}]}}\n", js(manager()), is_admin(), items.join(",")), all);
    }
    let mut o = format!("package manager: {}   running as admin: {}\n", if manager().is_empty() { "none found" } else { manager() }, if is_admin() { "yes" } else { "no" });
    for (d, s) in &rows {
        match s {
            Some((p, v)) => o.push_str(&format!("  OK       {:<8} {}  {}\n", d.name, v, p.display())),
            None => o.push_str(&format!("  MISSING  {:<8} needed for {}\n", d.name, d.why)),
        }
    }
    o.push_str(if all { "NEXT: nothing missing\n" } else { "NEXT: ga deps plan   (then: ga deps install PLAN_ID)\n" });
    (o, all)
}

pub fn list_text() -> String {
    let mut o = String::new();
    for sub in ["plans", "receipts"] {
        let dir = state_dir().join(sub);
        let mut names: Vec<String> = fs::read_dir(&dir).map(|r| r.flatten().map(|e| e.file_name().to_string_lossy().into_owned()).collect()).unwrap_or_default();
        names.sort();
        o.push_str(&format!("{sub} ({}): {}\n", dir.display(), if names.is_empty() { "none".into() } else { names.join(" ") }));
    }
    o
}

pub fn exists(p: &str) -> bool { Path::new(p).exists() || p.contains("youtu") }

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn base64_and_ids() {
        assert_eq!(b64(b"Man"), "TWFu");
        assert_eq!(b64(b"Ma"), "TWE=");
        assert_eq!(b64(b"M"), "TQ==");
        assert_eq!(fnv("a"), fnv("a"));
        assert_ne!(fnv("a"), fnv("b"));
        assert!(load("../etc").is_err());
    }
    #[test]
    fn youtube_needs_ytdlp() {
        assert_eq!(needs("https://youtu.be/x", LOOK_AT), (vec!["yt-dlp"], true));
        let d = std::env::temp_dir().join(format!("ga-needs-{}", std::process::id()));
        fs::create_dir_all(&d).unwrap();
        fs::write(d.join("a.txt"), "x").unwrap();
        assert_eq!((needs(d.to_str().unwrap(), LOOK_AT).1, needs(d.to_str().unwrap(), 1).1), (true, false));
        fs::remove_dir_all(&d).unwrap();
    }
}
