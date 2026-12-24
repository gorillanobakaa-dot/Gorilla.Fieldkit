//! gorilla-audit: the first slice of the Gorilla.Audit proposal (v1.1, phases P1 and P3).
//!
//! Deterministic and read-only by construction: it never writes inside the audited tree, never calls a model and
//! never touches the network (the Git audit reads local refs only; remote comparison is a later phase). Output is
//! sorted, so the same tree gives the same bytes whatever the scheduling. Exit codes: 0 fine, 1 error, 2 bad usage,
//! 3 findings (uncommitted, unpushed or diverged work).

use std::collections::BTreeMap;
use std::env;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{ExitCode, Stdio};
use std::time::UNIX_EPOCH;

mod recon;
mod report;
mod run;
mod triage;
mod verdict;
mod sweep;
mod json;
mod inflate;
mod zstd;
mod proc;
mod sqlite;
mod reader;
mod sessions;
mod sessions_w2; // wave 2: agent-sessions agents|list|read|current --agent --home --json --project --limit --depth --max-chars --cwd
mod sessions_w2b;
mod feed;
mod cost;
mod meter;
mod relapse;
mod relapse_w3;
mod rotate_w4;
mod rotate_w4b;
mod rotate_w4c;
mod rotate_w4d;
mod rotate_w4e;
mod rotate_w4f;
mod rotate_w4g;
mod rotate_w4h;
mod rotate_w4i;
mod rotate_w4j;
mod rotate_w4k;
mod rotate_w4l;
mod rotate_w4m;
mod rotate_w4n;
mod rotate_w4o;
mod handoff_w5;
mod handoff_w5b;
mod handoff_w5c;
mod pyre;
mod roundup_w5;
mod roundup_w5b;
mod harvest_w5;
mod harvest_w5b;
mod harvest_w5c;
mod capture_w5;
mod counters_w2c;
mod counters_w2d;
mod rx;
mod yaml;
mod debt;
mod redact;
mod deps;
mod help;
mod host;
mod adapter;
mod gateway;
mod textfind;
mod noise;
mod cargolinks;

const SCHEMA: &str = "gorilla-audit/1";
pub(crate) const SKIP_DIRS: &[&str] = &[".git", "node_modules", "target", "__pycache__", ".venv", "venv"];

const HELP: &str = "gorilla-audit - deterministic, read-only folder and Git audit (no LLM)

USAGE
  gorilla-audit audit PATH [--repo R ...] [--repos-under D] [--since 7d] [--offline] [--out DIR] [--fresh] [--dry-run]
                 (a, audit-folder)  the whole audit in 14 stages: files, repositories, GitHub, plans against the code,
                                   the checks of the commit, and one report with what to do first. Runs no tests.
                                   Stopped? `resume` continues. It writes only in its own state folder or --out
                                   --review-tool code_review.py: stage 8 also gives a copy of the changed source
                                   files to that toolkit (`fieldkit audit ... --review-tools` finds it)
  gorilla-audit status [RUN]     (st)              the runs kept here, or the stages of one
  gorilla-audit resume [RUN]     (continue)        go on with a run that was stopped
  gorilla-audit report [RUN]     (rep)             the report of a run; checks first that nobody changed it
  gorilla-audit evidence [RUN] [--finding F-..] [--limit N]   (ev)   the findings of a run, one JSON line each
  gorilla-audit review [RUN] --endpoint http://127.0.0.1:PORT --model NAME   (rv)   a model server on THIS computer
                                   writes a note per finding (not verified). Off unless asked for. Limits, refused
                                   before a request: --max-calls 12 --max-input-tokens 24000 --max-output-tokens 4000
                                   `dry-run` makes no request
  gorilla-audit read PATH        (r, read-this)    inventory: files, sizes, kinds, repos, newest documents
  gorilla-audit explain PATH     (summary, what-is-going-on)   read + git, one overview
  gorilla-audit git PATH         (g, git-audit)    local Git evidence of every repository under PATH
  gorilla-audit triage DIR --repo R [--repo R ...] [--repos-under D] [--plan FILE]
                 (admin, cleanup)  KEEP / REVIEW / RECYCLE per file, from Git evidence only:
                                   identical to a committed file, patch already applied (git apply --check
                                   --reverse), references present in code, duplicates, build output.
                                   --plan writes the RECYCLE list for `fieldkit size recycle` (never deletes)
  gorilla-audit verdict DIR --repo R ... [--repos-under D] [--installed PATH ...] [--fetch] [--offline]
                 [--out FILE.md] [--plan FILE]   (decide)  one decision per plan, request and patch in DIR from
                                   local main, GitHub main, every unmerged local/GitHub branch and open pull
                                   request, and the installed running copy: DONE/APPLIED (recycle),
                                   WAITING-MERGE, INSTALLED-ONLY, OUTSTANDING, PARTIAL, NOT-APPLIED (keep)
  gorilla-audit remote --repo R ... [--repos-under D] [--offline]
                 (reconcile, github, prs, quality)  every local branch against GitHub now (git ls-remote, not
                                   tracking refs) and its pull request: SAME / LOCAL-ONLY / LOCAL-AHEAD /
                                   REMOTE-AHEAD / DIVERGED / REMOTE-UNFETCHED, remote-only branches, stashes,
                                   worktrees; quality grade per branch GOOD / RISKY / UNFINISHED / UNKNOWN / MERGED
                                   from CI, unfinished markers, TODO lines added, tests touched. Reads only.
  gorilla-audit convert PATH|URL ... [--out FILE.md]   (md, to-md)  any file to Markdown, offline, std only:
                                   txt/code, PDF, docx, xlsx, pptx, odt, epub, zip, html, csv/tsv, json/jsonl,
                                   ipynb, xml, sqlite, images (EXIF, PNG text), audio tags; speech via whisper-cli
                                   and YouTube subtitles via yt-dlp only when on PATH, else points to `ga deps plan`
  gorilla-audit sessions find|export|scan ID [--full] [--raw] [--out FILE.md]   one AI session as Markdown from the real
                                   stores: Claude Code, Codex, Kiro, Gorilla OpenCode, Antigravity, agy
  gorilla-audit session-read ID | session-where | session-id   one session as text; where each agent keeps sessions; this session's id
  gorilla-audit matrix SOURCE ... --repo R ... [--out FILE.md]
                 (requirements)    requirements from plans and briefs (checkboxes, must/should lines, items under
                                   requirement/acceptance headings), each checked against code by the references
                                   it names: Implemented but unverified / Partially implemented / Not started /
                                   Unable to verify. --out writes the reconciliation table as Markdown
  gorilla-audit relapse scan PATH ... --out DIR [--parts N] [--prices FILE] [--rules FILE]   (again)
                                   which failures came back after a promise to repair them, in session logs of any
                                   size (md, txt, jsonl, SQLite with its wal, zip): tools, hooks, CI, pull requests, jobs
  gorilla-audit relapse debts DIR --ledger FILE | pay ID --ledger FILE --repo DIR --commit SHA --test PATH
                                   a failure seen twice is a debt; it is paid only by a commit on main with its test
  gorilla-audit relapse check DIR | rules          hold helpers' findings to their quotes | the rules as data
  gorilla-audit deps scan|check PATH|plan [PATH] [--machine]|install PLAN_ID|list   (d, dependencies)
                                   which tools are installed (git, gh, yt-dlp, ffmpeg, whisper), what a folder needs,
                                   and an install plan run only after one typed yes (winget / UAC, sudo apt|dnf|pacman)
  gorilla-audit install [--dry-run]   copy this program onto PATH as gorilla-audit and `ga` (if `ga` is free)
  gorilla-audit profile show     the machine, the shared profile (gorilla-size) and how many things run at once
  gorilla-audit profile calibrate [--repo R]       time read-only Git calls with several worker counts; keep the choice
  gorilla-audit doctor           (check-install)   which external tools are present
  gorilla-audit schema           (schemas)         the machine contract version and keys
  gorilla-audit say \"PHRASE\" PATH                  \"read this\", \"tell me what's going on in this folder\",
                                                   \"audit this folder\", \"audit this project\"

OPTIONS
  --format human|json   default human; json is one object on stdout for agents
  --since WHEN          git log window passed to git (e.g. 7d, 2026-11-22); default 7 days
  --max-depth N         directory depth limit for discovery (default 64)
  --jobs N              at most N things at once (never more than the calibrated or default number)

NOT YET BUILT: `review` (review adapters), model gateway. Commands for them are refused, never faked.

EXIT CODES  0 fine | 1 error | 2 bad usage | 3 findings (dirty, unpushed or diverged repositories)

SHORT FORMS  `ga` = gorilla-audit (after `gorilla-audit install`); `fieldkit audit ...` runs the same program
  ga md FILE                 any file to Markdown         ga s export ID      one AI session as Markdown
  ga deps plan .             what this folder still needs ga r .              inventory of this folder
  ga CMD --help              help, options and examples for one command (also: ga help CMD)

EXAMPLES
  gorilla-audit read \"C:\\Users\\me\\Desktop\\Improvements\"
  gorilla-audit git . --since 14d --format json
  gorilla-audit say \"audit this folder\" \"$HOME/Projects\"
";

#[derive(Default, Clone)]
struct Opts {
    format_json: bool,
    since: String,
    max_depth: usize,
    repos: Vec<PathBuf>,
    repos_under: Vec<PathBuf>,
    plan: Option<PathBuf>,
    out: Option<PathBuf>,
    offline: bool,
    fetch: bool,
    installed: Vec<PathBuf>,
    review_tool: Option<PathBuf>,
    rules: Option<PathBuf>,
    prices: Option<PathBuf>,
    week: bool,
    from: Option<String>,
    to: Option<String>,
    until: Option<String>,
    date: Option<String>,
    since_given: Option<String>,
    mixes: bool,
    adapters: Option<PathBuf>,
    home: Option<PathBuf>,
    dest: Option<PathBuf>,
    parts: usize,
    ledger: Option<PathBuf>,
    commit: Option<String>,
    test: Option<String>,
    branch: Option<String>,
    endpoint: Option<String>,
    model: Option<String>,
    max_calls: Option<usize>,
    max_input_tokens: Option<usize>,
    max_output_tokens: Option<usize>,
    fresh: bool,
    finding: Option<String>,
    limit: Option<usize>,
    mistakes: Option<PathBuf>,
    baseline: Option<PathBuf>,
}

// ---------- JSON (hand-rolled: std only) ----------

pub(crate) fn js(s: &str) -> String {
    let mut o = String::with_capacity(s.len() + 2);
    o.push('"');
    for c in s.chars() {
        match c {
            '"' => o.push_str("\\\""),
            '\\' => o.push_str("\\\\"),
            '\n' => o.push_str("\\n"),
            '\r' => o.push_str("\\r"),
            '\t' => o.push_str("\\t"),
            c if (c as u32) < 0x20 => o.push_str(&format!("\\u{:04x}", c as u32)),
            c => o.push(c),
        }
    }
    o.push('"');
    o
}

pub(crate) fn disp(p: &Path) -> String {
    p.to_string_lossy().replace('\\', "/")
}

// ---------- inventory ----------

#[derive(Default)]
struct Inventory {
    files: u64,
    dirs: u64,
    bytes: u64,
    unreadable: Vec<String>,
    by_ext: BTreeMap<String, (u64, u64)>,
    repos: Vec<PathBuf>,
    docs: Vec<(u64, String)>,
    /// `audit` only: every file with its size and the second it changed.
    keep: bool,
    all: Vec<(String, u64, u64)>,
    /// A folder that is not entered: where the audit keeps its own runs.
    skip: Option<PathBuf>,
    too_deep: u64,
    links: u64,
    /// When the last progress line was printed (P59: a walk of a big tree said nothing for minutes).
    noted: Option<std::time::Instant>,
}

/// Seconds between progress lines of a long walk.
const WALK_NOTE_SECS: u64 = 5;

/// A progress line is due when the walk has run `WALK_NOTE_SECS` since the last one (the first call only starts the clock).
fn note_due(last: &mut Option<std::time::Instant>, now: std::time::Instant) -> bool {
    match *last {
        None => {
            *last = Some(now);
            false
        }
        Some(t) if now.duration_since(t).as_secs() >= WALK_NOTE_SECS => {
            *last = Some(now);
            true
        }
        _ => false,
    }
}

/// A bare repository (a server-side copy, `git init --bare`) has no `.git`: HEAD, objects and refs sit in the folder.
fn is_bare_repo(p: &Path) -> bool {
    p.join("HEAD").is_file() && p.join("objects").is_dir() && p.join("refs").is_dir()
}

fn walk_note(inv: &Inventory, at: &Path) -> String {
    format!("walking: {} files, {} folders, {} MB so far, now in {}", inv.files, inv.dirs, inv.bytes / 1_000_000, disp(at))
}

fn walk(root: &Path, depth: usize, max_depth: usize, inv: &mut Inventory) {
    if depth > max_depth {
        inv.too_deep += 1;
        return;
    }
    if root.join(".git").exists() || is_bare_repo(root) {
        inv.repos.push(root.to_path_buf());
    }
    let rd = match fs::read_dir(root) {
        Ok(r) => r,
        Err(_) => {
            inv.unreadable.push(disp(root));
            return;
        }
    };
    let mut entries: Vec<_> = rd.filter_map(|e| e.ok()).collect();
    entries.sort_by_key(|e| e.file_name());
    for e in entries {
        let p = e.path();
        let ft = match e.file_type() {
            Ok(t) => t,
            Err(_) => {
                inv.unreadable.push(disp(&p));
                continue;
            }
        };
        if ft.is_symlink() {
            inv.links += 1;
            continue; // never followed: no loops, no escaping the scope
        }
        let name = e.file_name().to_string_lossy().to_string();
        if ft.is_dir() {
            if SKIP_DIRS.contains(&name.as_str()) || inv.skip.as_ref() == Some(&p) {
                continue;
            }
            inv.dirs += 1;
            walk(&p, depth + 1, max_depth, inv);
        } else if ft.is_file() {
            let md = match e.metadata() {
                Ok(m) => m,
                Err(_) => {
                    inv.unreadable.push(disp(&p));
                    continue;
                }
            };
            inv.files += 1;
            inv.bytes += md.len();
            if note_due(&mut inv.noted, std::time::Instant::now()) {
                eprintln!("{}", walk_note(inv, root));
            }
            let ext = p
                .extension()
                .map(|x| x.to_string_lossy().to_lowercase())
                .unwrap_or_else(|| "(none)".into());
            let s = inv.by_ext.entry(ext.clone()).or_default();
            s.0 += 1;
            s.1 += md.len();
            let changed = || md.modified().ok().and_then(|t| t.duration_since(UNIX_EPOCH).ok()).map_or(0, |d| d.as_secs());
            if inv.keep {
                inv.all.push((disp(&p), md.len(), changed()));
            } else if ext == "md" || ext == "txt" {
                inv.docs.push((changed(), disp(&p)));
            }
        }
    }
}

fn inventory(path: &Path, o: &Opts) -> Inventory {
    let mut inv = Inventory::default();
    walk(path, 0, o.max_depth, &mut inv);
    inv.repos.sort();
    // newest first, path as the tie-break so the order never depends on the file system
    inv.docs.sort_by(|a, b| b.0.cmp(&a.0).then(a.1.cmp(&b.1)));
    inv.docs.truncate(20);
    inv
}

fn inventory_json(inv: &Inventory) -> String {
    let exts: Vec<String> = inv
        .by_ext
        .iter()
        .map(|(k, v)| format!("{}:{{\"files\":{},\"bytes\":{}}}", js(k), v.0, v.1))
        .collect();
    let docs: Vec<String> = inv
        .docs
        .iter()
        .map(|(t, p)| format!("{{\"path\":{},\"mtime\":{}}}", js(p), t))
        .collect();
    let repos: Vec<String> = inv.repos.iter().map(|r| js(&disp(r))).collect();
    let unr: Vec<String> = inv.unreadable.iter().map(|u| js(u)).collect();
    format!(
        "{{\"files\":{},\"dirs\":{},\"bytes\":{},\"by_ext\":{{{}}},\"repos\":[{}],\"newest_docs\":[{}],\"unreadable\":[{}],\"skipped_dirs\":[{}]}}",
        inv.files,
        inv.dirs,
        inv.bytes,
        exts.join(","),
        repos.join(","),
        docs.join(","),
        unr.join(","),
        SKIP_DIRS.iter().map(|s| js(s)).collect::<Vec<_>>().join(",")
    )
}

fn inventory_human(inv: &Inventory) {
    println!("INVENTORY  {} files, {} dirs, {} bytes", inv.files, inv.dirs, inv.bytes);
    let mut top: Vec<_> = inv.by_ext.iter().collect();
    top.sort_by(|a, b| b.1 .1.cmp(&a.1 .1).then(a.0.cmp(b.0)));
    for (k, v) in top.iter().take(10) {
        println!("  {:<10} {:>7} files {:>14} bytes", k, v.0, v.1);
    }
    println!("REPOSITORIES  {}", inv.repos.len());
    for r in &inv.repos {
        println!("  {}", disp(r));
    }
    println!("NEWEST DOCUMENTS");
    for (_, p) in inv.docs.iter().take(10) {
        println!("  {}", p);
    }
    if !inv.unreadable.is_empty() {
        println!("UNREADABLE  {} (listed in --format json)", inv.unreadable.len());
    }
}

// ---------- git (read-only, local) ----------

pub(crate) fn git(repo: &Path, args: &[&str]) -> Option<String> {
    let mut c = proc::command("git");
    // read-only observation: no optional index locks, no fsmonitor, no hooks
    c.arg("-C").arg(repo);
    c.args(["-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-c", "color.ui=never"]);
    c.args(args);
    c.stdin(Stdio::null()).env("GIT_OPTIONAL_LOCKS", "0").env("GIT_TERMINAL_PROMPT", "0");
    let out = c.output().ok()?;
    if !out.status.success() {
        return None;
    }
    Some(String::from_utf8_lossy(&out.stdout).to_string())
}

#[derive(Default, Debug, PartialEq)]
struct RepoState {
    path: String,
    head: String,
    branch: String,
    upstream: String,
    ahead: i64,
    behind: i64,
    staged: u64,
    unstaged: u64,
    untracked: u64,
    conflicted: u64,
    stashes: u64,
    worktrees: u64,
    local_branches: u64,
    remotes: Vec<String>,
    recent_commits: u64,
    state: String,
}

/// Parse `git status --porcelain=v2 --branch` into the counters.
fn parse_status(text: &str, r: &mut RepoState) {
    for line in text.lines() {
        if let Some(v) = line.strip_prefix("# branch.oid ") {
            r.head = v.to_string();
        } else if let Some(v) = line.strip_prefix("# branch.head ") {
            r.branch = v.to_string();
        } else if let Some(v) = line.strip_prefix("# branch.upstream ") {
            r.upstream = v.to_string();
        } else if let Some(v) = line.strip_prefix("# branch.ab ") {
            let mut it = v.split_whitespace();
            r.ahead = it.next().and_then(|x| x.trim_start_matches('+').parse().ok()).unwrap_or(0);
            r.behind = it.next().and_then(|x| x.trim_start_matches('-').parse().ok()).unwrap_or(0);
        } else if line.starts_with("? ") {
            r.untracked += 1;
        } else if line.starts_with("u ") {
            r.conflicted += 1;
        } else if line.starts_with("1 ") || line.starts_with("2 ") {
            let xy: Vec<char> = line[2..4].chars().collect();
            if xy[0] != '.' {
                r.staged += 1;
            }
            if xy[1] != '.' {
                r.unstaged += 1;
            }
        }
    }
}

/// Publication state, the proposal's section 8 vocabulary (local evidence only).
fn classify(r: &RepoState) -> String {
    let dirty = r.staged + r.unstaged + r.untracked + r.conflicted > 0;
    let s = if r.conflicted > 0 {
        "conflicted"
    } else if r.upstream.is_empty() {
        if r.branch == "(detached)" { "detached" } else { "no-upstream" }
    } else if r.ahead > 0 && r.behind > 0 {
        "diverged"
    } else if r.ahead > 0 {
        "local-commits-unpushed"
    } else if r.behind > 0 {
        "behind-upstream"
    } else {
        "synced-with-tracking-ref"
    };
    if dirty && r.conflicted == 0 {
        format!("{}+uncommitted", s)
    } else {
        s.to_string()
    }
}

fn is_finding(r: &RepoState) -> bool {
    r.state != "synced-with-tracking-ref" && r.state != "behind-upstream" && r.state != "bare"
}

fn audit_repo(repo: &Path, o: &Opts) -> Option<RepoState> {
    let mut r = RepoState { path: disp(repo), ..Default::default() };
    let bare = git(repo, &["rev-parse", "--is-bare-repository"]).map_or(false, |s| s.trim() == "true");
    if bare {
        // no work tree: nothing staged or untracked; HEAD may name a branch with no commit yet
        r.head = git(repo, &["rev-parse", "--verify", "-q", "HEAD"]).map(|s| s.trim().to_string()).unwrap_or_default();
        r.branch = git(repo, &["symbolic-ref", "--short", "-q", "HEAD"]).map(|s| s.trim().to_string()).unwrap_or_default();
    } else {
        let st = git(repo, &["status", "--porcelain=v2", "--branch", "--untracked-files=normal"])?;
        parse_status(&st, &mut r);
    }
    let count = |args: &[&str]| git(repo, args).map(|s| s.lines().filter(|l| !l.is_empty()).count() as u64).unwrap_or(0);
    r.stashes = count(&["stash", "list"]);
    r.worktrees = git(repo, &["worktree", "list", "--porcelain"])
        .map(|s| s.lines().filter(|l| l.starts_with("worktree ")).count() as u64)
        .unwrap_or(0);
    r.local_branches = count(&["for-each-ref", "--format=%(refname)", "refs/heads"]);
    // remote names only: URLs can carry tokens or private hosts (redacted by design)
    r.remotes = git(repo, &["remote"]).map(|s| s.lines().map(String::from).collect()).unwrap_or_default();
    let since = format!("--since={}", git_since(&o.since));
    r.recent_commits = count(&["log", "--all", "--format=%H", &since]);
    r.state = if bare { "bare".to_string() } else { classify(&r) };
    Some(r)
}

/// "7d" -> "7 days ago"; anything else is passed to git as written.
fn git_since(s: &str) -> String {
    if let Some(n) = s.strip_suffix('d') {
        if n.chars().all(|c| c.is_ascii_digit()) && !n.is_empty() {
            return format!("{} days ago", n);
        }
    }
    s.to_string()
}

fn repo_json(r: &RepoState) -> String {
    format!(
        "{{\"path\":{},\"head\":{},\"branch\":{},\"upstream\":{},\"ahead\":{},\"behind\":{},\"staged\":{},\"unstaged\":{},\"untracked\":{},\"conflicted\":{},\"stashes\":{},\"worktrees\":{},\"local_branches\":{},\"remotes\":[{}],\"recent_commits\":{},\"state\":{}}}",
        js(&r.path), js(&r.head), js(&r.branch), js(&r.upstream), r.ahead, r.behind, r.staged, r.unstaged,
        r.untracked, r.conflicted, r.stashes, r.worktrees, r.local_branches,
        r.remotes.iter().map(|x| js(x)).collect::<Vec<_>>().join(","), r.recent_commits, js(&r.state)
    )
}

fn git_audit(repos: &[PathBuf], o: &Opts) -> (Vec<RepoState>, Vec<String>) {
    let mut ok = Vec::new();
    let mut failed = Vec::new();
    for p in repos {
        match audit_repo(p, o) {
            Some(r) => ok.push(r),
            None => failed.push(disp(p)),
        }
    }
    (ok, failed)
}

fn git_human(rs: &[RepoState], failed: &[String], since: &str) {
    println!("GIT  {} repositories (local refs only; remote not contacted), window {}", rs.len(), since);
    for r in rs {
        let mark = if is_finding(r) { "!!" } else { "ok" };
        println!(
            "  {} {:<34} {} [{}{}] +{} -{} staged {} unstaged {} untracked {} stash {} wt {} commits {}",
            mark, r.state, r.path, r.branch,
            if r.upstream.is_empty() { String::new() } else { format!(" -> {}", r.upstream) },
            r.ahead, r.behind, r.staged, r.unstaged, r.untracked, r.stashes, r.worktrees, r.recent_commits
        );
    }
    for f in failed {
        println!("  ?? unreadable-by-git {}", f);
    }
}

// ---------- host ----------

pub(crate) fn tool_version(cmd: &str) -> Option<String> {
    let out = proc::command(cmd).arg("--version").stdin(Stdio::null()).output().ok()?;
    if !out.status.success() {
        return None;
    }
    Some(String::from_utf8_lossy(&out.stdout).lines().next().unwrap_or("").trim().to_string())
}

fn doctor_json() -> (String, bool) {
    let mut parts = Vec::new();
    let mut git_ok = false;
    for t in ["git", "gh", "cargo"] {
        let v = tool_version(t);
        if t == "git" {
            git_ok = v.is_some();
        }
        parts.push(format!("{}:{}", js(t), v.map(|s| js(&s)).unwrap_or_else(|| "null".into())));
    }
    (format!("{{\"gorilla_audit\":{},\"tools\":{{{}}}}}", js(env!("CARGO_PKG_VERSION")), parts.join(",")), git_ok)
}

// ---------- phrases ----------

fn phrase_to_cmd(p: &str) -> Option<&'static str> {
    let p = p.trim().to_lowercase().replace('\u{2019}', "'");
    match p.as_str() {
        "read this" => Some("read"),
        "tell me what's going on in this folder" | "what's going on" | "what is going on" => Some("explain"),
        "audit this folder" | "audit this project" => Some("audit"),
        _ => None,
    }
}

fn canonical(cmd: &str) -> Option<&'static str> {
    Some(match cmd {
        "read" | "r" | "read-this" => "read",
        "explain" | "summary" | "what-is-going-on" => "explain",
        "git" | "g" | "git-audit" => "git",
        "triage" | "admin" | "cleanup" => "triage",
        "remote" | "reconcile" | "github" | "prs" | "quality" => "remote",
        "matrix" | "requirements" | "reqs" => "matrix",
        "verdict" | "decide" => "verdict",
        "sweep" | "sort" => "sweep",
        "convert" | "md" | "to-md" => "convert",
        "sessions" | "session" | "s" => "sessions",
        "relapse" | "again" => "relapse",
        "session-cost" | "meter" => "session-cost",
        "cost-report" => "cost-report",
        "cost-daily" => "cost-daily",
        "teach" => "teach",
        "deps" | "d" | "dependencies" | "dep" => "deps",
        "install" | "install-self" => "install",
        "doctor" | "check-install" => "doctor",
        "schema" | "schemas" => "schema",
        "profile" => "profile",
        "say" => "say",
        "audit" | "a" | "audit-folder" | "audit-project" => "audit",
        "status" | "st" => "status",
        "resume" | "continue" => "resume",
        "report" | "rep" => "report",
        "evidence" | "ev" => "evidence",
        "review" | "rv" => "review",
        _ => return None,
    })
}

// ---------- main ----------

/// The cost commands read their options themselves, so the command goes first: `--json session-cost` is
/// `session-cost --json`. Only options without a value may stand before it.
fn cost_command_first(mut args: Vec<String>) -> Vec<String> {
    let flag = |a: &String| matches!(a.as_str(), "--json" | "--live" | "--calls" | "--doctor" | "--facts" | "--mine");
    let at = args.iter().take_while(|a| flag(a)).count();
    if args.get(at).is_some_and(|a| matches!(a.as_str(), "session-cost" | "meter" | "cost-report" | "cost-daily")) {
        args[..=at].rotate_right(1);
    }
    args
}

fn run(args: Vec<String>) -> Result<u8, (u8, String)> {
    let args = cost_command_first(args);
    // G17.29 wave 1: the old session-cost and cost report options, parsed as the old readers parse them.
    if !args.iter().any(|a| a == "-h" || a == "--help") {
        match args.first().map(String::as_str) {
            Some("session-cost" | "meter") => return meter::session_cost(&args[1..]),
            Some("cost-report") => return meter::cost_report(&args[1..]),
            Some("cost-daily") => return meter::daily::cost_daily(&args[1..]),
            _ => {}
        }
    }
    if args.first().map(String::as_str) == Some("rotate") { return rotate_w4::run(&args[1..]); } // G17.29 wave 4
    if args.len() > 1 && args[0] == "help" && args[1] == "rotate" { return rotate_w4::run(&["--help".to_string()]); }
    if matches!(args.first().map(String::as_str), Some("agent-sessions" | "as" | "sessions-w2")) { return sessions_w2::main(&args[1..]); }
    if args.len() > 1 && args[0] == "help" && matches!(args[1].as_str(), "agent-sessions" | "as" | "sessions-w2") { return sessions_w2::main(&["--help".to_string()]); }
    if let Some(r) = capture_w5::try_run(&args) { return r; } // G17.29 wave 5 round 3: capture verify, ledger, status, find
    if let Some(r) = harvest_w5b::try_run(&args) { return r; } // G17.29 wave 5 round 3: harvest discover, state-dir
    if let Some(r) = harvest_w5::try_run(&args) { return r; } // G17.29 wave 5: harvest read, find, markdown
    if let Some(r) = roundup_w5b::try_run(&args) { return r; } // G17.29 wave 5 round 2: roundup gather-desktop, epoch, midnight
    if let Some(r) = roundup_w5::try_run(&args) { return r; } // G17.29 wave 5: roundup, the read side
    if let Some(r) = handoff_w5c::try_run(&args) { return r; } // G17.29 wave 5 round 2: handoff now, redact, terms
    if let Some(r) = handoff_w5b::try_run(&args) { return r; } // G17.29 wave 5: handoff --list, --dry-run
    if let Some(r) = sessions_w2b::try_run(&args) { return r; } // wave 2b: session-read, session-where, session-id
    // G17.29 wave 2c: metrics, refusals and kpi (counters_w2c.rs)
    if matches!(args.first().map(String::as_str), Some("metrics" | "refusals" | "kpi")) || (matches!(args.first().map(String::as_str), Some("help" | "-h" | "--help")) && matches!(args.get(1).map(String::as_str), Some("metrics" | "refusals" | "kpi"))) {
        return counters_w2c::run(&args);
    }
    if args.first().map(String::as_str) == Some("teach") && !args.iter().any(|a| a == "-h" || a == "--help") { return handoff_w5::run(&args[1..]); } // G17.29 wave 5
    let mut o = Opts { since: "7d".into(), max_depth: 64, ..Default::default() };
    let mut pos: Vec<String> = Vec::new();
    let full = args.iter().any(|a| a == "--full");
    let raw = args.iter().any(|a| a == "--raw");
    let args: Vec<String> = args.into_iter().filter(|a| a != "--full" && a != "--raw").collect();
    let mut want_help = false;
    let mut machine = false;
    let mut i = 0;
    while i < args.len() {
        let a = &args[i];
        let mut val = |name: &str| -> Result<String, (u8, String)> {
            i += 1;
            args.get(i).cloned().ok_or((2, format!("{} needs a value", name)))
        };
        match a.as_str() {
            "-h" | "--help" | "help" => want_help = true,
            "--version" => {
                println!("gorilla-audit {}", env!("CARGO_PKG_VERSION"));
                return Ok(0);
            }
            "--format" => match val("--format")?.as_str() {
                "json" => o.format_json = true,
                "human" => o.format_json = false,
                f => return Err((2, format!("--format {}: use human or json", f))),
            },
            "--since" => { o.since = val("--since")?; o.since_given = Some(o.since.clone()); }
            "--until" => o.until = Some(val("--until")?),
            "--date" => o.date = Some(val("--date")?),
            "--repo" => o.repos.push(PathBuf::from(val("--repo")?)),
            "--repos-under" => o.repos_under.push(PathBuf::from(val("--repos-under")?)),
            "--plan" => o.plan = Some(PathBuf::from(val("--plan")?)),
            "--out" => o.out = Some(PathBuf::from(val("--out")?)),
            "--offline" => o.offline = true,
            "--machine" => machine = true,
            "--dry-run" => pos.push("dry-run".into()),
            "--fetch" => o.fetch = true,
            "--endpoint" => o.endpoint = Some(val("--endpoint")?),
            "--model" => o.model = Some(val("--model")?),
            "--max-calls" => o.max_calls = Some(val("--max-calls")?.parse().map_err(|_| (2, "--max-calls needs a number".to_string()))?),
            "--max-input-tokens" => o.max_input_tokens = Some(val("--max-input-tokens")?.parse().map_err(|_| (2, "--max-input-tokens needs a number".to_string()))?),
            "--max-output-tokens" => o.max_output_tokens = Some(val("--max-output-tokens")?.parse().map_err(|_| (2, "--max-output-tokens needs a number".to_string()))?),
            "--review-tool" => o.review_tool = Some(PathBuf::from(val("--review-tool")?)),
            "--rules" => o.rules = Some(PathBuf::from(val("--rules")?)),
            "--prices" => o.prices = Some(PathBuf::from(val("--prices")?)),
            "--mistakes" => o.mistakes = Some(PathBuf::from(val("--mistakes")?)),
            "--baseline" => o.baseline = Some(PathBuf::from(val("--baseline")?)),
            "--week" => o.week = true,
            "--from" => o.from = Some(val("--from")?),
            "--to" => o.to = Some(val("--to")?),
            "--mixes" => o.mixes = true,
            "--adapters" => o.adapters = Some(PathBuf::from(val("--adapters")?)),
            "--home" => o.home = Some(PathBuf::from(val("--home")?)),
            "--dest" => o.dest = Some(PathBuf::from(val("--dest")?)),
            "--ledger" => o.ledger = Some(PathBuf::from(val("--ledger")?)),
            "--commit" => o.commit = Some(val("--commit")?),
            "--test" => o.test = Some(val("--test")?),
            "--main" => o.branch = Some(val("--main")?),
            "--parts" => o.parts = val("--parts")?.parse().ok().filter(|n| (1..=99).contains(n)).ok_or((2, "--parts needs a number from 1 to 99".to_string()))?,
            "--fresh" => o.fresh = true,
            "--finding" => o.finding = Some(val("--finding")?),
            "--limit" => o.limit = Some(val("--limit")?.parse().map_err(|_| (2, "--limit needs a number".to_string()))?),
            "--installed" => o.installed.push(PathBuf::from(val("--installed")?)),
            "--jobs" => {
                let n: usize = val("--jobs")?.parse().ok().filter(|n| *n >= 1).ok_or((2, "--jobs needs a number from 1".to_string()))?;
                host::ask(n);
            }
            "--max-depth" => {
                o.max_depth = val("--max-depth")?.parse().map_err(|_| (2, "--max-depth needs a number".to_string()))?
            }
            s if s.starts_with("--") => return Err((2, format!("unknown option {}", s))),
            _ => pos.push(a.clone()),
        }
        i += 1;
    }
    if want_help {
        match pos.first().and_then(|c| canonical(c)) {
            Some(c) => print!("{}", help::for_cmd(c).unwrap_or(HELP)),
            None => print!("{}", HELP),
        }
        return Ok(0);
    }
    let Some(first) = pos.first().cloned() else {
        print!("{}", HELP);
        return Err((2, "no command".into()));
    };
    let mut cmd = canonical(&first).ok_or((2, format!("unknown command {}; see --help", first)))?;
    let mut rest: Vec<String> = pos[1..].to_vec();
    if cmd == "say" {
        let phrase = rest.first().ok_or((2, "say needs a quoted phrase".to_string()))?;
        cmd = phrase_to_cmd(phrase).ok_or((2, format!("unknown phrase {:?}; see --help for the accepted phrases", phrase)))?;
        rest.remove(0);
    }
    match cmd {
        "not-built" => Err((
            2,
            format!("`{}` is a later phase of the Gorilla.Audit proposal and is not built yet; use audit", first),
        )),
        "audit" | "status" | "resume" | "report" | "evidence" | "review" => run::command(cmd, &rest, &o),
        "schema" => {
            println!(
                "{{\"schema\":{},\"commands\":[\"audit\",\"status\",\"resume\",\"report\",\"evidence\",\"deps scan|check|plan|install|list\",\"install\",\"read\",\"explain\",\"git\",\"profile show\",\"doctor\",\"schema\",\"say\",\"convert\",\"sessions find|export\",\"agent-sessions agents|list|find|read|export|export-all|table|current\",\"relapse scan|check|rules|debts|pay|cost|models|archive\"],\"read\":[\"files\",\"dirs\",\"bytes\",\"by_ext\",\"repos\",\"newest_docs\",\"unreadable\",\"skipped_dirs\"],\"git\":[\"path\",\"head\",\"branch\",\"upstream\",\"ahead\",\"behind\",\"staged\",\"unstaged\",\"untracked\",\"conflicted\",\"stashes\",\"worktrees\",\"local_branches\",\"remotes\",\"recent_commits\",\"state\"],\"audit\":[\"run\",\"folder\",\"state\",\"covers\",\"counts\",\"used_again\",\"stages\"],\"finding\":[\"id\",\"rule\",\"priority\",\"project\",\"what\",\"evidence\"],\"exit\":{{\"0\":\"fine\",\"1\":\"error\",\"2\":\"bad usage\",\"3\":\"findings\"}}}}",
                js(SCHEMA)
            );
            Ok(0)
        }
        "profile" => match rest.first().map(String::as_str) {
            Some("show" | "inspect") => {
                println!("{}", host::show());
                Ok(0)
            }
            Some("calibrate" | "benchmark") => {
                let repo = o.repos.first().cloned().unwrap_or_else(|| PathBuf::from("."));
                println!("{}", host::calibrate(&repo).map_err(|e| (1, e))?);
                Ok(0)
            }
            _ => Err((2, "profile show | profile calibrate [--repo R]".into())),
        },
        "doctor" => {
            let (j, git_ok) = doctor_json();
            if o.format_json {
                println!("{}", j);
            } else {
                println!("DOCTOR {}", j);
                println!("NEXT: gorilla-audit read PATH");
            }
            Ok(if git_ok { 0 } else { 3 })
        }
        "read" | "explain" | "git" => {
            let path = PathBuf::from(rest.first().map(String::as_str).unwrap_or("."));
            if !path.is_dir() {
                return Err((1, format!("not a directory: {}", disp(&path))));
            }
            let inv = inventory(&path, &o);
            let (repos, failed) = if cmd == "read" { (Vec::new(), Vec::new()) } else { git_audit(&inv.repos, &o) };
            let findings = repos.iter().filter(|r| is_finding(r)).count();
            if o.format_json {
                let mut s = format!("{{\"schema\":{},\"command\":{},\"path\":{},\"llm_calls\":0,\"network\":false", js(SCHEMA), js(cmd), js(&disp(&path)));
                if cmd != "git" {
                    s.push_str(&format!(",\"inventory\":{}", inventory_json(&inv)));
                }
                if cmd != "read" {
                    s.push_str(&format!(
                        ",\"git\":{{\"since\":{},\"repos\":[{}],\"failed\":[{}],\"findings\":{}}}",
                        js(&o.since),
                        repos.iter().map(repo_json).collect::<Vec<_>>().join(","),
                        failed.iter().map(|f| js(f)).collect::<Vec<_>>().join(","),
                        findings
                    ));
                }
                s.push('}');
                println!("{}", s);
            } else {
                if cmd != "git" {
                    inventory_human(&inv);
                }
                if cmd != "read" {
                    git_human(&repos, &failed, &o.since);
                    println!("FINDINGS  {} repositories with uncommitted, unpushed, untracked-branch or diverged work", findings);
                }
                println!("NEXT: {}", if cmd == "read" { "gorilla-audit explain PATH (adds the Git evidence)" } else { "gorilla-audit git PATH --format json" });
            }
            Ok(if findings > 0 { 3 } else { 0 })
        }
        "triage" => {
            let dir = PathBuf::from(rest.first().ok_or((2, "triage needs DIR".to_string()))?);
            if !dir.is_dir() {
                return Err((1, format!("not a directory: {}", disp(&dir))));
            }
            let mut repos = o.repos.clone();
            for u in &o.repos_under {
                repos.extend(inventory(u, &o).repos);
            }
            repos.sort();
            repos.dedup();
            if repos.is_empty() {
                return Err((2, "triage needs at least one --repo or --repos-under".into()));
            }
            let (items, notes) = triage::triage(&dir, &repos);
            let count = |v: &str| items.iter().filter(|i| i.verdict == v).count();
            let bytes = |v: &str| items.iter().filter(|i| i.verdict == v).map(|i| i.bytes).sum::<u64>();
            if let Some(plan) = &o.plan {
                let body: String = items.iter().filter(|i| i.verdict == "RECYCLE").map(|i| format!("{}
", disp(&i.path))).collect();
                fs::write(plan, body).map_err(|e| (1, format!("cannot write plan {}: {}", disp(plan), e)))?;
            }
            if o.format_json {
                println!(
                    "{{\"schema\":{},\"command\":\"triage\",\"path\":{},\"llm_calls\":0,\"network\":false,\"repos\":[{}],\"notes\":[{}],\"counts\":{{\"KEEP\":{},\"REVIEW\":{},\"RECYCLE\":{}}},\"items\":[{}]}}",
                    js(SCHEMA), js(&disp(&dir)),
                    repos.iter().map(|r| js(&disp(r))).collect::<Vec<_>>().join(","),
                    notes.iter().map(|n| js(n)).collect::<Vec<_>>().join(","),
                    count("KEEP"), count("REVIEW"), count("RECYCLE"),
                    items.iter().map(|i| triage::item_json(i, &dir)).collect::<Vec<_>>().join(",")
                );
            } else {
                for n in &notes {
                    println!("NOTE  {}", n);
                }
                for v in ["RECYCLE", "REVIEW", "KEEP"] {
                    println!("
== {} ({} files, {} bytes)", v, count(v), bytes(v));
                    for it in items.iter().filter(|i| i.verdict == v) {
                        println!("  {}  -  {}", disp(it.path.strip_prefix(&dir).unwrap_or(&it.path)), it.reason);
                    }
                }
                println!("
REPOS  {}", repos.len());
                match &o.plan {
                    Some(p) => println!("NEXT: review, then: python -m fieldkit size recycle $(cat {})   (undo: fieldkit size undo JOURNAL)", disp(p)),
                    None => println!("NEXT: add --plan FILE to write the RECYCLE list for fieldkit size recycle"),
                }
            }
            Ok(if count("RECYCLE") + count("REVIEW") > 0 { 3 } else { 0 })
        }
        "remote" => {
            let mut repos = o.repos.clone();
            for u in &o.repos_under {
                repos.extend(inventory(u, &o).repos);
            }
            repos.sort();
            repos.dedup();
            if repos.is_empty() {
                return Err((2, "remote needs at least one --repo or --repos-under".into()));
            }
            let rr: Vec<recon::RepoRemote> = repos.iter().map(|r| recon::remote(r, o.offline)).collect();
            let attention = rr.iter().map(|r| r.remote_only.len() + r.stashes + r.branches.iter().filter(|b| b.state != "SAME" || b.grade == "UNFINISHED").count()).sum::<usize>();
            if o.format_json {
                println!("{{\"schema\":{},\"command\":\"remote\",\"llm_calls\":0,\"network\":{},\"repos\":[{}]}}", js(SCHEMA), !o.offline,
                    rr.iter().map(recon::remote_json).collect::<Vec<_>>().join(","));
            } else {
                for r in &rr {
                    println!("
== {}  github={}  default={}  stashes={}  worktrees={}", disp(&r.repo), if r.slug.is_empty() { "-" } else { &r.slug }, r.default, r.stashes, r.worktrees.len());
                    for n in &r.notes {
                        println!("  NOTE  {}", n);
                    }
                    for b in &r.branches {
                        println!("  {:<16} {:<10} {:<34} {} {}  {}  {}", b.state, b.grade, b.name, &b.sha[..b.sha.len().min(8)], b.date, if b.pr.is_empty() { "no PR" } else { &b.pr }, b.why);
                    }
                    for b in &r.remote_only {
                        println!("  REMOTE-ONLY      {:<10} {}", "-", b);
                    }
                    for w in &r.worktrees {
                        println!("  WORKTREE         {}", w);
                    }
                }
                println!("
ATTENTION  {} branches, stashes or remote-only branches need a look", attention);
                println!("NEXT: gorilla-audit matrix PLAN_DIR --repo R --out matrix.md (requirements against the code)");
            }
            Ok(if attention > 0 { 3 } else { 0 })
        }
        "matrix" => {
            if rest.is_empty() {
                return Err((2, "matrix needs at least one SOURCE file or folder".into()));
            }
            let mut repos = o.repos.clone();
            for u in &o.repos_under {
                repos.extend(inventory(u, &o).repos);
            }
            repos.sort();
            repos.dedup();
            if repos.is_empty() {
                return Err((2, "matrix needs at least one --repo or --repos-under".into()));
            }
            let srcs: Vec<PathBuf> = rest.iter().map(PathBuf::from).collect();
            let (reqs, notes) = recon::matrix(&srcs, None, &repos);
            let count = |v: &str| reqs.iter().filter(|r| r.status == v).count();
            let st = ["Implemented but unverified", "Partially implemented", "Not started", "Unable to verify"];
            if let Some(out) = &o.out {
                fs::write(out, recon::req_markdown(&reqs)).map_err(|e| (1, format!("cannot write {}: {}", disp(out), e)))?;
            }
            if o.format_json {
                println!("{{\"schema\":{},\"command\":\"matrix\",\"llm_calls\":0,\"network\":false,\"notes\":[{}],\"counts\":{{{}}},\"requirements\":[{}]}}", js(SCHEMA),
                    notes.iter().map(|n| js(n)).collect::<Vec<_>>().join(","),
                    st.iter().map(|s| format!("{}:{}", js(s), count(s))).collect::<Vec<_>>().join(","),
                    reqs.iter().map(recon::req_json).collect::<Vec<_>>().join(","));
            } else {
                for n in &notes {
                    println!("NOTE  {}", n);
                }
                for s in st {
                    println!("{:<28} {}", s, count(s));
                }
                let claimed_missing = reqs.iter().filter(|r| r.claimed_done && r.status == "Not started").count();
                println!("CLAIMED DONE, NO CODE FOUND  {}", claimed_missing);
                match &o.out {
                    Some(p) => println!("NEXT: read {} (one row per requirement)", disp(p)),
                    None => println!("NEXT: add --out FILE.md for the table, or --format json"),
                }
            }
            Ok(if count("Not started") + count("Partially implemented") > 0 { 3 } else { 0 })
        }
        "verdict" => {
            let dir = PathBuf::from(rest.first().ok_or((2, "verdict needs DIR".to_string()))?);
            if !dir.is_dir() {
                return Err((1, format!("not a directory: {}", disp(&dir))));
            }
            let mut repos = o.repos.clone();
            for u in &o.repos_under {
                repos.extend(inventory(u, &o).repos);
            }
            repos.sort();
            repos.dedup();
            if repos.is_empty() {
                return Err((2, "verdict needs at least one --repo or --repos-under".into()));
            }
            let (ds, notes, places) = verdict::verdict(&dir, &repos, &o.installed, o.offline, o.fetch);
            let count = |a: &str| ds.iter().filter(|d| d.action == a).count();
            if let Some(out) = &o.out {
                fs::write(out, verdict::markdown(&ds, &dir, &places, &notes)).map_err(|e| (1, format!("cannot write {}: {}", disp(out), e)))?;
            }
            if let Some(plan) = &o.plan {
                let body: String = ds.iter().filter(|d| d.action == "RECYCLE").map(|d| format!("{}
", disp(&d.path))).collect();
                fs::write(plan, body).map_err(|e| (1, format!("cannot write plan {}: {}", disp(plan), e)))?;
            }
            if o.format_json {
                println!("{{\"schema\":{},\"command\":\"verdict\",\"llm_calls\":0,\"places\":[{}],\"notes\":[{}],\"counts\":{{\"RECYCLE\":{},\"REVIEW\":{},\"KEEP\":{}}},\"items\":[{}]}}",
                    js(SCHEMA), places.iter().map(|p| js(&p.label)).collect::<Vec<_>>().join(","),
                    notes.iter().map(|n| js(n)).collect::<Vec<_>>().join(","),
                    count("RECYCLE"), count("REVIEW"), count("KEEP"),
                    ds.iter().map(|d| verdict::decision_json(d, &dir)).collect::<Vec<_>>().join(","));
            } else {
                println!("PLACES  {}", places.len());
                for p in &places {
                    println!("  {:?}  {}", p.kind, p.label);
                }
                for n in &notes {
                    println!("NOTE  {}", n);
                }
                for a in ["RECYCLE", "REVIEW", "KEEP"] {
                    println!("
== {} ({})", a, count(a));
                    for d in ds.iter().filter(|d| d.action == a) {
                        println!("  {:<15} {}  -  {}", d.verdict, disp(d.path.strip_prefix(&dir).unwrap_or(&d.path)), d.reason);
                    }
                }
                match &o.out {
                    Some(p) => println!("NEXT: read {} (requirement lines and branches per file)", disp(p)),
                    None => println!("NEXT: add --out FILE.md for every requirement line and branch"),
                }
            }
            Ok(if count("KEEP") + count("REVIEW") > 0 { 3 } else { 0 })
        }
        "sweep" => {
            let dir = PathBuf::from(rest.first().ok_or((2, "sweep needs DIR".to_string()))?);
            if !dir.is_dir() {
                return Err((1, format!("not a directory: {}", disp(&dir))));
            }
            let mut repos = o.repos.clone();
            for u in &o.repos_under {
                repos.extend(inventory(u, &o).repos);
            }
            repos.sort();
            repos.dedup();
            let (items, notes) = sweep::sweep(&dir, &repos, &o.installed, 512 * 1024 * 1024);
            let count = |a: &str| items.iter().filter(|i| i.action == a).count();
            if let Some(out) = &o.out {
                fs::write(out, sweep::markdown(&items, &dir, &notes)).map_err(|e| (1, format!("cannot write {}: {}", disp(out), e)))?;
            }
            if let Some(plan) = &o.plan {
                let body: String = items.iter().filter(|i| i.action == "RECYCLE").map(|i| format!("{}\n", disp(&i.path))).collect();
                fs::write(plan, body).map_err(|e| (1, format!("cannot write plan {}: {}", disp(plan), e)))?;
            }
            for n in &notes {
                println!("NOTE  {}", n);
            }
            let mut classes: Vec<&str> = items.iter().map(|i| i.class).collect();
            classes.sort();
            classes.dedup();
            for c in classes {
                println!("{:<14} {}", c, items.iter().filter(|i| i.class == c).count());
            }
            println!("RECYCLE {}  REVIEW {}  KEEP {}  (llm_calls 0)", count("RECYCLE"), count("REVIEW"), count("KEEP"));
            println!("NEXT: {}", if o.plan.is_some() { "recycle the plan's paths with fieldkit size recycle; read --out for KEEP" } else { "add --plan FILE for the recycle list and --out FILE.md for the report" });
            Ok(if count("KEEP") + count("REVIEW") > 0 { 3 } else { 0 })
        }
        "convert" => {
            if rest.is_empty() { return Err((2, "convert needs PATH or URL".into())); }
            let mut all = String::new();
            let mut bad = 0u8;
            for f in &rest {
                match reader::convert(f) {
                    Ok(md) => { all.push_str(&md); all.push('\n'); }
                    Err(e) => { eprintln!("{}: {}", f, e); bad = 1; }
                }
            }
            emit_text(&o, &all)?;
            Ok(bad)
        }
        "relapse" => relapse_cmd(&o, &rest),
        "teach" => handoff_w5::teach(&rest, o.out.clone(), o.home.clone(), o.format_json),
        "sessions" => {
            let verb = match rest.first().map(String::as_str).unwrap_or("") { "f" | "search" => "find", "e" | "x" | "md" => "export", v => v };
            let id = rest.get(1).ok_or((2, "sessions find|export|scan ID (ga s --help)".to_string()))?;
            let hits = sessions::find(id);
            if hits.is_empty() { return Err((1, format!("no session store holds {}", id))); }
            match verb {
                "find" => {
                    for h in &hits { println!("{}	{}	{}", h.source, h.id, h.path.display()); }
                    Ok(0)
                }
                "export" => {
                    let mut all = String::new();
                    for h in &hits { all.push_str(&sessions::markdown(&sessions::export(h, full))); all.push('\n'); }
                    if !raw {
                        let (clean, counts) = redact::redact(&all);
                        all = clean;
                        if !counts.is_empty() { eprintln!("redacted: {}", redact::summary(&counts)); }
                    }
                    emit_text(&o, &all)?;
                    Ok(0)
                }
                "scan" => {
                    // The raw export, everything in full: counts by kind only, never the text that matched.
                    let mut found = 0;
                    for h in &hits {
                        let (_, counts) = redact::redact(&sessions::markdown(&sessions::export(h, true)));
                        found += counts.values().sum::<usize>();
                        println!("{}\t{}\t{}", h.source, h.id, if counts.is_empty() { "clean".to_string() } else { redact::summary(&counts) });
                    }
                    Ok(if found == 0 { 0 } else { 3 })
                }
                v => Err((2, format!("sessions {}: use find, export or scan", v))),
            }
        }
        "deps" => {
            let verb = rest.first().map(String::as_str).unwrap_or("scan");
            let arg = rest.get(1).cloned();
            match verb {
                "scan" | "discover" | "doctor" => {
                    let (s, all) = deps::scan_text(o.format_json);
                    print!("{s}");
                    Ok(if all { 0 } else { 3 })
                }
                "check" | "verify" | "need" => {
                    let p = arg.unwrap_or_else(|| ".".into());
                    if !deps::exists(&p) { return Err((2, format!("{p}: no such path"))); }
                    let (n, whole) = deps::needs(&p, deps::LOOK_AT);
                    let mut missing = Vec::new();
                    for name in &n {
                        let d = deps::CATALOG.iter().find(|c| c.name == *name).unwrap();
                        let st = deps::present(d);
                        println!("{} {:<8} for {}", if st.is_some() { "OK     " } else { "MISSING" }, name, d.why);
                        if st.is_none() { missing.push(*name); }
                    }
                    if !whole { println!("NOT FULLY LOOKED AT: stopped after {} files; name a smaller folder", deps::LOOK_AT); }
                    else if n.is_empty() { println!("this path needs no external tool"); }
                    println!("NEXT: {}", if missing.is_empty() { "nothing to install".to_string() } else { format!("ga deps plan {p}") });
                    Ok(if missing.is_empty() && whole { 0 } else { 3 })
                }
                "plan" | "missing" => {
                    let only: Option<Vec<&str>> = arg.as_deref().map(|p| {
                        let (n, whole) = deps::needs(p, deps::LOOK_AT);
                        if !whole { println!("NOT FULLY LOOKED AT: stopped after {} files; name a smaller folder", deps::LOOK_AT); }
                        n
                    });
                    let p = deps::make_plan(only.as_deref(), machine);
                    let f = deps::save(&p).map_err(|e| (1, e))?;
                    print!("{}", deps::describe(&p));
                    println!("saved: {}", f.display());
                    println!("NEXT: {}", if p.cmds.is_empty() { "nothing to install".to_string() } else { format!("ga deps install {}   (asks for one typed yes)", p.id) });
                    Ok(if p.cmds.is_empty() && p.manual.is_empty() { 0 } else { 3 })
                }
                "install" | "setup" | "apply" => {
                    let id = arg.ok_or((2, "deps install PLAN_ID (from ga deps plan)".to_string()))?;
                    deps::install(&id, o.format_json).map_err(|e| (1, e))
                }
                "list" | "status" | "ls" => { print!("{}", deps::list_text()); Ok(0) }
                v => Err((2, format!("deps {v}: use scan, check, plan, install or list (ga deps --help)"))),
            }
        }
        "install" => help::install_self(rest.first().map(String::as_str) == Some("--dry-run") || rest.first().map(String::as_str) == Some("dry-run")),
        _ => Err((2, format!("write {first} first, then its options: gorilla-audit {first} ..."))),
    }
}

fn relapse_cmd(o: &Opts, rest: &[String]) -> Result<u8, (u8, String)> {
    let usage = "relapse scan PATH... --out DIR [--parts N] [--prices FILE] [--rules FILE] | relapse cost|models --prices FILE --out DIR [--week | --from DATE --to DATE] [--mixes] | relapse archive --dest DIR | relapse check DIR | relapse rules [--rules FILE]
       relapse show|open|json|todo|export|verify|week DIR [--mistakes FILE] [--baseline FILE] [--dest OUT] [--prices FILE] [--format json]
       relapse debts DIR --ledger FILE | relapse pay ID --ledger FILE --repo DIR --commit SHA --test PATH [--main origin/main]";
    match rest.first().map(String::as_str) {
        Some(verb @ ("cost" | "models" | "archive")) => {
            let day = |t: &str| -> Result<i64, (u8, String)> {
                match relapse::secs(&format!("{t}T00:00:00Z")) { 0 => Err((2, format!("`{t}` is not a date: use YYYY-MM-DD"))), s => Ok(s / 86400) }
            };
            let today = std::time::SystemTime::now().duration_since(UNIX_EPOCH).map_or(0, |d| d.as_secs() as i64 / 86400);
            // G17.29 wave 1: the old readers' window words. --date D = that one day; --since D = --from D;
            // --until D = up to but not including D (what `fk session-cost --until` always meant).
            let (from_a, to_a) = match &o.date {
                Some(d) => (Some(d.clone()), Some(d.clone())),
                None => (o.from.clone().or(o.since_given.clone()), o.to.clone()),
            };
            let until_prev = match &o.until {
                Some(u) if to_a.is_none() => Some(day(u)? - 1),
                _ => None,
            };
            let (from, to) = match (&from_a, &to_a) {
                _ if until_prev.is_some() => (match &from_a { Some(f) => day(f)?, None => 0 }, until_prev.unwrap_or(0)),
                (Some(f), Some(t)) => (day(f)?, day(t)?),
                (Some(f), None) => (day(f)?, today),
                (None, Some(t)) => (day(t)? - 6, day(t)?),
                (None, None) if o.week => (today - 6, today),
                (None, None) => (0, today),
            };
            let out = o.out.clone().unwrap_or_else(|| PathBuf::from("."));
            let ask = cost::Ask { out, from, to, prices: o.prices.clone(), adapters: o.adapters.clone(), home: o.home.clone(), mixes: o.mixes, jobs: None };
            let text = match verb {
                "cost" => cost::cost(&ask),
                "models" => cost::models(&ask),
                _ => cost::archive(&ask, o.dest.as_deref().ok_or((2, "relapse archive needs --dest DIR".to_string()))?),
            }.map_err(|e| (1, e))?;
            if o.format_json && verb != "archive" {
                // the same numbers as the file, on stdout, for a script or an agent (old `--json`)
                let f = ask.out.join(if verb == "cost" { "cost.json" } else { "models.json" });
                println!("{}", fs::read_to_string(&f).map_err(|e| (1, format!("{}: {e}", f.display())))?.trim_end());
            } else {
                println!("{text}");
            }
            Ok(0)
        }
        Some("rules") => {
            let r = relapse::load_rules(o.rules.as_deref()).map_err(|e| (1, e))?;
            println!("{} rules, all readable", r.rules.len());
            Ok(0)
        }
        Some("check") => {
            let d = rest.get(1).ok_or((2, usage.to_string()))?;
            let (good, bad) = relapse::check(Path::new(d)).map_err(|e| (1, e))?;
            for b in &bad { println!("WRONG {b}"); }
            println!("{good} findings quote their text; {} problems", bad.len());
            Ok(if bad.is_empty() { 0 } else { 3 })
        }
        Some("debts") if rest.len() == 2 => {
            let p = o.ledger.as_deref().ok_or((2, usage.to_string()))?;
            let (j, mut b) = (debt::read_scan(Path::new(&rest[1])).map_err(|e| (1, e))?, debt::load(p).map_err(|e| (1, e))?);
            for l in debt::update(&mut b, &j) { println!("{l}"); }
            debt::save(p, &b).map_err(|e| (1, e))?;
            let v = debt::owed(&b);
            println!("{} repairs owed, {} paid and watched, {} closed", v.len(), b.values().filter(|d| d.state == "paid").count(), b.values().filter(|d| d.state == "closed").count());
            let Some(d) = v.first() else { return Ok(0) };
            println!("NEXT: repair {} (seen in {} episodes, came back after a repair {} times), then: relapse pay {} --ledger {} --repo DIR --commit SHA --test PATH", d.id, d.episodes, d.reopened, d.id, p.display());
            Ok(3)
        }
        Some("pay") if rest.len() == 2 => {
            let (Some(p), Some(c), Some(t), Some(r)) = (&o.ledger, &o.commit, &o.test, o.repos.first()) else { return Err((2, usage.into())) };
            let mut b = debt::load(p).map_err(|e| (1, e))?;
            let said = debt::pay(&mut b, &rest[1], r, o.branch.as_deref().unwrap_or("origin/main"), c, t).map_err(|e| (3, format!("NOT PAID {e}")))?;
            debt::save(p, &b).map_err(|e| (1, e))?;
            println!("{said}");
            Ok(0)
        }
        Some("scan") if rest.len() > 1 => {
            let out = o.out.clone().ok_or((2, "relapse scan needs --out DIR for its findings".to_string()))?;
            let paths: Vec<PathBuf> = rest[1..].iter().map(PathBuf::from).collect();
            if let Some(p) = paths.iter().find(|p| !p.exists()) { return Err((1, format!("{}: not found", p.display()))); }
            let j = relapse::scan(&relapse::Ask { paths, out: out.clone(), rules: o.rules.clone(), prices: o.prices.clone(), parts: o.parts }).map_err(|e| (1, e))?;
            let f = j.get("failures").arr();
            if o.format_json { println!("{}", j.pretty()); } else {
                // The same count as the screen of `fk relapse` and the work list: one row for each concrete failure.
                println!("{} failures happened more than once. {} came back after a sentence that named them as fixed or promised; {} came back after a promise about their kind of failure.",
                    j.get("worklist_items").text(), j.get("worklist_came_back").text(), j.get("worklist_came_back_after_a_promise_for_the_kind").text());
                println!("NEXT: read {}", out.join("relapse.md").display());
            }
            if j.get("sources").arr().iter().any(|x| ["NOT READ", "READ IN PART"].contains(&x.get("how").s())) {
                eprintln!("some files were not read whole: see \"What was read\" in relapse.md");
                return Ok(1);
            }
            Ok(if f.is_empty() { 0 } else { 3 })
        }
        Some(v @ ("show" | "open" | "json" | "todo" | "export" | "verify" | "week")) => relapse_w3::run(v, &rest[1..], &relapse_w3::Args {
            json: o.format_json, dest: o.dest.clone(), prices: o.prices.clone(), mistakes: o.mistakes.clone(), baseline: o.baseline.clone() }),
        _ => Err((2, usage.into())),
    }
}

fn main() -> ExitCode {
    match run(env::args().skip(1).collect()) {
        Ok(c) => ExitCode::from(c),
        Err((c, m)) => {
            eprintln!("gorilla-audit: {}", m);
            ExitCode::from(c)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn json_escapes_controls_and_quotes() {
        assert_eq!(js("a\"b\\c\n\u{1}"), "\"a\\\"b\\\\c\\n\\u0001\"");
    }

    #[test]
    fn status_parse_and_classify() {
        let mut r = RepoState::default();
        parse_status(
            "# branch.oid abc\n# branch.head main\n# branch.upstream origin/main\n# branch.ab +2 -1\n1 M. N... 100644 100644 100644 a b f\n1 .M N... 100644 100644 100644 a b g\n? new.txt\n",
            &mut r,
        );
        assert_eq!((r.ahead, r.behind, r.staged, r.unstaged, r.untracked), (2, 1, 1, 1, 1));
        assert_eq!(classify(&r), "diverged+uncommitted");
        let clean = RepoState { upstream: "o/m".into(), ..Default::default() };
        assert_eq!(classify(&clean), "synced-with-tracking-ref");
        let mut nou = RepoState { branch: "x".into(), ..Default::default() };
        nou.state = classify(&nou);
        assert_eq!(nou.state, "no-upstream");
        assert!(is_finding(&nou));
        assert!(!is_finding(&RepoState { state: "bare".into(), ..Default::default() }));
    }

    #[test]
    fn phrases_and_aliases() {
        assert_eq!(phrase_to_cmd("Read this"), Some("read"));
        assert_eq!(phrase_to_cmd("tell me what\u{2019}s going on in this folder"), Some("explain"));
        assert_eq!(phrase_to_cmd("delete everything"), None);
        assert_eq!(canonical("g"), Some("git"));
        assert_eq!((canonical("a"), canonical("review")), (Some("audit"), Some("review")));
        assert_eq!(phrase_to_cmd("audit this folder"), Some("audit"));
        assert_eq!(canonical("rm"), None);
    }

    #[test]
    fn since_translation() {
        assert_eq!(git_since("7d"), "7 days ago");
        assert_eq!(git_since("2026-11-22"), "2026-11-22");
        assert_eq!(git_since("d"), "d");
    }

    #[test]
    fn inventory_is_deterministic_and_read_only() {
        let root = env::temp_dir().join(format!("ga-test-{}", std::process::id()));
        let _ = fs::remove_dir_all(&root);
        fs::create_dir_all(root.join("sub/.git")).unwrap();
        fs::create_dir_all(root.join("node_modules")).unwrap();
        fs::write(root.join("a.md"), "x").unwrap();
        fs::write(root.join("sub/b.rs"), "yy").unwrap();
        fs::write(root.join("node_modules/skip.js"), "zzz").unwrap();
        let o = Opts { max_depth: 64, ..Default::default() };
        let a = inventory_json(&inventory(&root, &o));
        let b = inventory_json(&inventory(&root, &o));
        assert_eq!(a, b);
        let inv = inventory(&root, &o);
        assert_eq!((inv.files, inv.bytes), (2, 3));
        assert_eq!(inv.repos.len(), 1);
        assert_eq!(fs::read_dir(&root).unwrap().count(), 3); // nothing written into the tree
        fs::remove_dir_all(&root).unwrap();
    }

    #[test]
    fn a_long_walk_says_where_it_is() {
        let t0 = std::time::Instant::now();
        let mut last = None;
        assert!(!note_due(&mut last, t0), "the first call only starts the clock");
        assert!(!note_due(&mut last, t0 + std::time::Duration::from_secs(WALK_NOTE_SECS - 1)));
        assert!(note_due(&mut last, t0 + std::time::Duration::from_secs(WALK_NOTE_SECS)));
        let inv = Inventory { files: 12, dirs: 3, bytes: 5_000_000, ..Default::default() };
        let line = walk_note(&inv, Path::new("a/b"));
        assert!(line.contains("12 files") && line.contains("5 MB") && line.contains("a/b"), "{line}");
    }

    #[test]
    fn a_cost_command_is_found_after_its_options() {
        let words = |s: &str| s.split(' ').map(str::to_string).collect::<Vec<_>>();
        assert_eq!(cost_command_first(words("--json --mine cost-report --since 7d")), words("cost-report --json --mine --since 7d"));
        assert_eq!(cost_command_first(words("--repo meter audit")), words("--repo meter audit"));
        let e = run(words("--since 7d session-cost")).unwrap_err();
        assert!(e.0 == 2 && e.1.contains("write session-cost first"), "{}", e.1);
    }

    #[test]
    fn review_is_off_without_a_server_and_a_model() {
        let e = run(vec!["review".into(), env::temp_dir().join("ga-no-run").to_string_lossy().into_owned()]).unwrap_err();
        assert_ne!(e.0, 0);
    }
}

fn emit_text(o: &Opts, s: &str) -> Result<(), (u8, String)> {
    match &o.out {
        Some(p) => fs::write(p, s).map_err(|e| (1, format!("{}: {}", disp(p), e))),
        None => { print!("{}", s); Ok(()) }
    }
}
