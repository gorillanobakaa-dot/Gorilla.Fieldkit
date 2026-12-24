//! verdict: one decision per file in a folder of plans, requests and patches, from every place the work can be.
//!
//! Places searched, per repository: the local default branch, GitHub's default branch (ls-remote, used when its
//! commit is present locally; `--fetch` fetches it first), every local and origin branch not merged into either,
//! labelled with its pull request when GitHub answers, and every `--installed` directory (the running copy of the
//! application), searched with `git grep --no-index`. No model; the same inputs give the same report.

use crate::proc;
use crate::recon::{prs, slug_of, extract};
use crate::triage::doc_refs;
use crate::{disp, git, js};
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Stdio;

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Debug)]
pub enum Kind {
    Main,
    Branch,
    Installed,
}

#[derive(Clone, PartialEq, Eq, PartialOrd, Ord, Debug)]
pub struct Place {
    pub kind: Kind,
    pub label: String,
}

pub struct Decision {
    pub path: PathBuf,
    pub verdict: &'static str,
    pub action: &'static str,
    pub reason: String,
    pub details: Vec<String>,
}

struct Rev {
    rev: String,
    place: Place,
}

/// Lines a patch adds, trimmed, long enough to be distinctive.
pub fn patch_added(text: &str) -> Vec<String> {
    let mut out: Vec<String> = text.lines()
        .filter(|l| l.starts_with('+') && !l.starts_with("+++"))
        .map(|l| l[1..].trim().to_string())
        .filter(|l| l.len() >= 15)
        .collect();
    out.sort();
    out.dedup();
    out
}

/// Lines a patch removes (the old code it fixes), trimmed, long enough to be distinctive.
pub fn patch_removed(text: &str) -> Vec<String> {
    let mut out: Vec<String> = text.lines()
        .filter(|l| l.starts_with('-') && !l.starts_with("---"))
        .map(|l| l[1..].trim().to_string())
        .filter(|l| l.len() >= 15)
        .collect();
    out.sort();
    out.dedup();
    out
}

/// Files a patch touches (`+++ b/PATH`).
pub fn patch_files(text: &str) -> Vec<String> {
    let mut out: Vec<String> = text.lines()
        .filter_map(|l| l.strip_prefix("+++ b/"))
        .map(|l| l.trim().to_string())
        .collect();
    out.dedup();
    out
}

/// Files a patch creates (`--- /dev/null` then `+++ b/PATH`).
pub fn patch_new_files(text: &str) -> Vec<String> {
    let lines: Vec<&str> = text.lines().collect();
    lines.windows(2)
        .filter(|w| w[0].trim_end() == "--- /dev/null")
        .filter_map(|w| w[1].strip_prefix("+++ b/").map(|p| p.trim().to_string()))
        .collect()
}

const MAIN_REVS: [&str; 4] = ["HEAD", "origin/HEAD", "origin/main", "origin/master"];

/// How git is asked; a test counts the calls through it.
type Ask<'a> = &'a dyn Fn(&Path, &[&str]) -> Option<String>;

/// One git call takes this many characters of paths (Windows ends a command line at 32767).
const PATH_CHARS: usize = 20_000;

/// The paths in groups that each fit one command line. A path that leaves the repository is left out: git refuses the
/// whole call for it.
fn path_groups(files: &[String]) -> Vec<Vec<&str>> {
    let mut groups: Vec<Vec<&str>> = Vec::new();
    let mut size = 0;
    for f in files.iter().filter(|f| !f.is_empty() && !f.starts_with('/') && !f.split('/').any(|c| c == "..")) {
        if groups.is_empty() || size + f.len() + 3 > PATH_CHARS {
            groups.push(Vec::new());
            size = 0;
        }
        size += f.len() + 3;
        groups.last_mut().expect("a group was just made").push(f);
    }
    groups
}

/// Does every path exist on the default branch of some repository (local HEAD or the last-fetched GitHub default)?
fn all_on_main(ask: Ask, repos: &[PathBuf], files: &[String]) -> bool {
    let mut missing: BTreeSet<&str> = files.iter().map(String::as_str).collect();
    for r in repos {
        for rev in MAIN_REVS {
            for group in path_groups(files) {
                if missing.is_empty() {
                    return true;
                }
                let mut args = vec!["ls-tree", "--full-tree", "--name-only", "-z", rev, "--"];
                args.extend(group);
                for found in ask(r, &args).unwrap_or_default().split('\0') {
                    missing.remove(found);
                }
            }
        }
    }
    missing.is_empty()
}

/// Newest modification time of any file under DIR (depth 6).
fn newest_mtime(dir: &Path, depth: usize) -> Option<u64> {
    let mut best: Option<u64> = None;
    let Ok(rd) = fs::read_dir(dir) else { return None };
    for e in rd.flatten() {
        let Ok(m) = e.metadata() else { continue };
        let t = if m.is_dir() {
            if depth == 0 { None } else { newest_mtime(&e.path(), depth - 1) }
        } else {
            m.modified().ok().and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok()).map(|d| d.as_secs())
        };
        if let Some(t) = t {
            best = Some(best.map_or(t, |b| b.max(t)));
        }
    }
    best
}

/// Newest commit on a repository's default branch.
fn main_time(repo: &Path) -> Option<u64> {
    MAIN_REVS.iter().filter_map(|rev| crate::git(repo, &["log", "-1", "--format=%ct", rev]))
        .filter_map(|o| o.trim().parse::<u64>().ok()).max()
}

/// Newest commit time (any repository, default branch) touching one of the files.
fn newest_change(ask: Ask, repos: &[PathBuf], files: &[String]) -> Option<u64> {
    let groups = path_groups(files);
    let mut best: Option<u64> = None;
    for r in repos {
        // the local checkout may be weeks behind GitHub: read the last-fetched default branch too
        for rev in MAIN_REVS {
            for group in &groups {
                let mut args = vec!["--literal-pathspecs", "log", "-1", "--format=%ct", rev, "--"];
                args.extend(group);
                best = best.max(ask(r, &args).and_then(|o| o.trim().parse().ok()));
            }
        }
    }
    best
}

/// `git grep -o` lines: `REV:PATH:MATCH` for revisions, `PATH:MATCH` with --no-index. Returns the matches.
pub fn parse_grep(out: &str, with_rev: bool) -> Vec<(String, String)> {
    out.lines().filter_map(|l| {
        if with_rev {
            let mut it = l.splitn(3, ':');
            let (r, _p, m) = (it.next()?, it.next()?, it.next()?);
            Some((r.to_string(), m.to_string()))
        } else {
            // a Windows path may carry a drive colon; the match follows the path's colon
            let (_p, m) = l.split_once(':')?;
            Some((String::new(), m.to_string()))
        }
    }).collect()
}

fn fetch(repo: &Path, notes: &mut Vec<String>) {
    let ok = proc::command("git").arg("-C").arg(repo).args(["fetch", "--quiet", "--no-tags", "origin"])
        .stdin(Stdio::null()).env("GIT_TERMINAL_PROMPT", "0").status().map(|s| s.success()).unwrap_or(false);
    if !ok {
        notes.push(format!("{}: git fetch origin failed; remote branches as last fetched", disp(repo)));
    }
}

fn revs_of(repo: &Path, offline: bool, do_fetch: bool, notes: &mut Vec<String>) -> Vec<Rev> {
    let name = repo.file_name().map(|n| n.to_string_lossy().to_string()).unwrap_or_default();
    if do_fetch && !offline {
        fetch(repo, notes);
    }
    let mut default = git(repo, &["rev-parse", "--abbrev-ref", "origin/HEAD"]).map(|s| s.trim().trim_start_matches("origin/").to_string()).unwrap_or_default();
    if default.is_empty() || default == "HEAD" {
        default = ["main", "master"].iter().find(|b| git(repo, &["rev-parse", "--verify", "-q", b]).is_some()).unwrap_or(&"main").to_string();
    }
    let mut out = Vec::new();
    let mut bases: Vec<String> = Vec::new();
    if let Some(sha) = git(repo, &["rev-parse", "--verify", "-q", &default]) {
        let sha = sha.trim().to_string();
        out.push(Rev { rev: sha.clone(), place: Place { kind: Kind::Main, label: format!("{name} local {default}") } });
        bases.push(sha);
    }
    let url = git(repo, &["remote", "get-url", "origin"]).unwrap_or_default();
    if !offline && !url.is_empty() {
        match git(repo, &["ls-remote", "origin", &format!("refs/heads/{default}")]) {
            Some(o) => {
                if let Some(sha) = o.split_whitespace().next() {
                    if git(repo, &["cat-file", "-e", &format!("{sha}^{{commit}}")]).is_some() {
                        if !bases.contains(&sha.to_string()) {
                            out.push(Rev { rev: sha.into(), place: Place { kind: Kind::Main, label: format!("{name} GitHub {default}") } });
                        }
                        bases.push(sha.into());
                    } else {
                        notes.push(format!("{name}: GitHub {default} has commits not present locally; add --fetch to read them"));
                    }
                }
            }
            None => notes.push(format!("{name}: git ls-remote failed; GitHub {default} NOT read")),
        }
    } else if !url.is_empty() {
        if let Some(sha) = git(repo, &["rev-parse", "--verify", "-q", &format!("origin/{default}")]) {
            let sha = sha.trim().to_string();
            if !bases.contains(&sha) {
                out.push(Rev { rev: sha.clone(), place: Place { kind: Kind::Main, label: format!("{name} origin/{default} (last fetch)") } });
                bases.push(sha);
            }
        }
    }
    let mut pr_of: BTreeMap<String, String> = BTreeMap::new();
    let mut pr_heads: Vec<(String, String)> = Vec::new();
    if let (false, Some(slug)) = (offline, slug_of(&url)) {
        match prs(&slug, notes) {
            Ok(list) => {
                for p in list {
                    pr_of.insert(p.head.clone(), format!("#{} {}", p.number, p.state));
                    if p.state == "OPEN" {
                        pr_heads.push((p.oid.clone(), format!("#{} {}", p.number, p.head)));
                    }
                }
            }
            Err(e) => notes.push(format!("{name}: gh pr list failed ({e}); pull requests NOT read")),
        }
    }
    let refs = git(repo, &["for-each-ref", "--sort=-committerdate", "refs/heads", "refs/remotes/origin",
        "--format=%(objectname)\t%(refname:short)"]).unwrap_or_default();
    let mut seen: BTreeSet<String> = bases.iter().cloned().collect();
    let merged = |sha: &str| bases.iter().any(|b| git(repo, &["merge-base", "--is-ancestor", sha, b]).is_some());
    let mut skipped = 0;
    for l in refs.lines() {
        let Some((sha, r)) = l.split_once('\t') else { continue };
        if r == "origin/HEAD" || r == "origin" || seen.contains(sha) {
            continue;
        }
        seen.insert(sha.to_string());
        if merged(sha) {
            continue;
        }
        if out.len() >= 60 {
            skipped += 1;
            continue;
        }
        let short = r.trim_start_matches("origin/");
        let pr = pr_of.get(short).map(|s| format!(" ({s})")).unwrap_or_default();
        let where_ = if r.starts_with("origin/") { "GitHub branch" } else { "local branch" };
        out.push(Rev { rev: sha.into(), place: Place { kind: Kind::Branch, label: format!("{name} {where_} {short}{pr}") } });
    }
    for (oid, label) in pr_heads {
        if seen.contains(&oid) {
            continue;
        }
        if git(repo, &["cat-file", "-e", &format!("{oid}^{{commit}}")]).is_some() {
            seen.insert(oid.clone());
            if !merged(&oid) {
                out.push(Rev { rev: oid, place: Place { kind: Kind::Branch, label: format!("{name} pull request {label}") } });
            }
        } else {
            notes.push(format!("{name}: open pull request {label} not present locally; add --fetch"));
        }
    }
    if skipped > 0 {
        notes.push(format!("{name}: {skipped} older unmerged branches NOT searched (limit 60 per repository)"));
    }
    out
}

/// `git grep`: Some("") when nothing matched (git ends with 1), None when git could not search.
fn grep(repo: &Path, args: &[&str]) -> Option<String> {
    let out = crate::proc::command("git").arg("-C").arg(repo).args(["-c", "core.fsmonitor=false", "-c", "color.ui=never", "grep"])
        .args(args).stdin(std::process::Stdio::null()).env("GIT_OPTIONAL_LOCKS", "0").output().ok()?;
    matches!(out.status.code(), Some(0 | 1)).then(|| String::from_utf8_lossy(&out.stdout).to_string())
}

/// Where each pattern is: places per pattern, from file names and file contents. The last answer is false when a
/// search failed: "found nowhere" then proves nothing (a note names what was not searched).
fn locate(repos: &[PathBuf], installed: &[PathBuf], pats: &BTreeSet<String>, tmp: &Path, offline: bool, do_fetch: bool,
    notes: &mut Vec<String>) -> (BTreeMap<String, BTreeSet<Place>>, Vec<Place>, bool) {
    let mut at: BTreeMap<String, BTreeSet<Place>> = BTreeMap::new();
    let mut all_places = Vec::new();
    let texts: Vec<&String> = pats.iter().filter(|p| p.len() >= 5).collect();
    let patfile = tmp.join(format!("gorilla-audit-verdict-{}.txt", std::process::id()));
    let mut searched = true;
    if let Err(e) = fs::write(&patfile, texts.iter().map(|s| s.as_str()).collect::<Vec<_>>().join("\n")) {
        notes.push(format!("{}: {e}; file contents NOT searched, only file names", disp(&patfile)));
        searched = false;
    }
    let ps = patfile.to_string_lossy().to_string();
    let mark = |hits: Vec<(String, String)>, place_of: &dyn Fn(&str) -> Option<Place>, at: &mut BTreeMap<String, BTreeSet<Place>>| {
        let mut uniq: BTreeSet<(String, String)> = BTreeSet::new();
        uniq.extend(hits);
        for (r, m) in uniq {
            let Some(pl) = place_of(&r) else { continue };
            // -o prints the longest match at a position; a shorter pattern inside it is present too
            for p in &texts {
                if m.contains(p.as_str()) {
                    at.entry((*p).clone()).or_default().insert(pl.clone());
                }
            }
        }
    };
    let name_match = |names: &BTreeSet<String>, p: &str| {
        let low = p.to_lowercase().replace('\\', "/");
        let base = low.rsplit('/').next().unwrap_or(&low).to_string();
        (low.contains('.') || low.contains('/')) && (names.contains(&low) || names.contains(&base) || names.iter().any(|n| n.ends_with(&format!("/{low}"))))
    };
    for repo in repos {
        let revs = revs_of(repo, offline, do_fetch, notes);
        if revs.is_empty() {
            notes.push(format!("{}: no default branch found; NOT searched", disp(repo)));
            continue;
        }
        for r in &revs {
            all_places.push(r.place.clone());
            let ls = git(repo, &["ls-tree", "-r", "--name-only", &r.rev]).unwrap_or_else(|| {
                notes.push(format!("{}: git did not list the files; NOT searched", r.place.label));
                searched = false;
                String::new()
            });
            let mut names = BTreeSet::new();
            for n in ls.lines() {
                let n = n.to_lowercase();
                names.insert(n.rsplit('/').next().unwrap_or(&n).to_string());
                names.insert(n);
            }
            for p in pats {
                if name_match(&names, p) {
                    at.entry(p.clone()).or_default().insert(r.place.clone());
                }
            }
        }
        if texts.is_empty() {
            continue;
        }
        for chunk in revs.chunks(12) {
            let mut args: Vec<&str> = vec!["-I", "-o", "-F", "-f", &ps];
            args.extend(chunk.iter().map(|r| r.rev.as_str()));
            let Some(out) = grep(repo, &args) else {
                notes.push(format!("{}: git grep failed; the contents of {} place(s) NOT searched", disp(repo), chunk.len()));
                searched = false;
                continue;
            };
            let by_rev: BTreeMap<&str, &Place> = chunk.iter().map(|r| (r.rev.as_str(), &r.place)).collect();
            mark(parse_grep(&out, true), &|r: &str| by_rev.get(r).map(|p| (*p).clone()), &mut at);
        }
    }
    for dir in installed {
        let place = Place { kind: Kind::Installed, label: format!("installed {}", disp(dir)) };
        all_places.push(place.clone());
        if !dir.is_dir() {
            notes.push(format!("installed copy {} is not a directory; NOT searched", disp(dir)));
            continue;
        }
        let mut files = Vec::new();
        listed(dir, &mut files, notes);
        let names: BTreeSet<String> = files.iter().flat_map(|f| {
            let rel = f.strip_prefix(dir).unwrap_or(f).to_string_lossy().to_lowercase().replace('\\', "/");
            let base = rel.rsplit('/').next().unwrap_or(&rel).to_string();
            [rel, base]
        }).collect();
        for p in pats {
            if name_match(&names, p) {
                at.entry(p.clone()).or_default().insert(place.clone());
            }
        }
        if !texts.is_empty() {
            let Some(out) = grep(dir, &["--no-index", "-I", "-o", "-F", "-f", &ps]) else {
                notes.push(format!("installed copy {}: git grep failed; file contents NOT searched", disp(dir)));
                searched = false;
                continue;
            };
            mark(parse_grep(&out, false), &move |_r: &str| Some(place.clone()), &mut at);
        }
        notes.push(format!("installed copy {}: text files searched; compiled binaries are matched by file name only", disp(dir)));
    }
    let _ = fs::remove_file(&patfile);
    (at, all_places, searched)
}

/// Every file of a folder; a note when some of it was not listed.
fn listed(root: &Path, out: &mut Vec<PathBuf>, notes: &mut Vec<String>) {
    let mut left = 0;
    list(root, out, 0, &mut left);
    if left > 0 {
        notes.push(format!("{}: {left} folder(s) NOT listed (deeper than 12 levels, after 200000 files, or not readable)", disp(root)));
    }
}

fn list(root: &Path, out: &mut Vec<PathBuf>, depth: usize, left: &mut usize) {
    if depth > 12 || out.len() > 200_000 {
        *left += 1;
        return;
    }
    let Ok(rd) = fs::read_dir(root) else { *left += 1; return };
    for e in rd.flatten() {
        let Ok(t) = e.file_type() else { continue };
        if t.is_dir() && !t.is_symlink() {
            list(&e.path(), out, depth + 1, left);
        } else if t.is_file() {
            out.push(e.path());
        }
    }
}

#[derive(Default)]
struct Tally {
    main: usize,
    branch: usize,
    installed: usize,
    none: usize,
    total: usize,
    branches: BTreeSet<String>,
    not_deployed: usize,
}

fn tally(items: &[String], at: &BTreeMap<String, BTreeSet<Place>>, have_installed: bool) -> Tally {
    let mut t = Tally::default();
    for i in items {
        t.total += 1;
        let pl = at.get(i);
        let has = |k: Kind| pl.map(|s| s.iter().any(|p| p.kind == k)).unwrap_or(false);
        if has(Kind::Main) {
            t.main += 1;
            if have_installed && !has(Kind::Installed) {
                t.not_deployed += 1;
            }
        } else if has(Kind::Branch) {
            t.branch += 1;
            for p in pl.into_iter().flatten().filter(|p| p.kind == Kind::Branch) {
                t.branches.insert(p.label.clone());
            }
        } else if has(Kind::Installed) {
            t.installed += 1;
        } else {
            t.none += 1;
        }
    }
    t
}

fn pct(a: usize, b: usize) -> usize {
    if b == 0 { 0 } else { a * 100 / b }
}

const DOC_EXT: &[&str] = &["md", "txt", "rst"];
const PATCH_EXT: &[&str] = &["patch", "diff"];

pub fn verdict(dir: &Path, repos: &[PathBuf], installed: &[PathBuf], offline: bool, do_fetch: bool) -> (Vec<Decision>, Vec<String>, Vec<Place>) {
    let mut notes = Vec::new();
    let mut files = Vec::new();
    listed(dir, &mut files, &mut notes);
    files.sort();
    let mut out = Vec::new();
    let mut docs: Vec<(PathBuf, Vec<(usize, String, Vec<String>)>, Vec<String>)> = Vec::new();
    let mut patches: Vec<(PathBuf, Vec<String>, Vec<String>, Vec<String>, Vec<String>, Option<u64>)> = Vec::new();
    let mut pats: BTreeSet<String> = BTreeSet::new();
    for f in &files {
        let ext = f.extension().map(|e| e.to_string_lossy().to_lowercase()).unwrap_or_default();
        if !PATCH_EXT.contains(&ext.as_str()) && !DOC_EXT.contains(&ext.as_str()) {
            continue;
        }
        let bytes = match fs::read(f) {
            Ok(b) if b.len() <= 4_000_000 => b,
            r => {
                let reason = r.map_or_else(|e| format!("not readable: {e}"), |b| format!("{} bytes: too big to judge", b.len()));
                out.push(Decision { path: f.clone(), verdict: "NOT-READ", action: "KEEP", reason, details: Vec::new() });
                continue;
            }
        };
        let text = String::from_utf8_lossy(&bytes).to_string();
        if PATCH_EXT.contains(&ext.as_str()) {
            let added = patch_added(&text);
            let removed = patch_removed(&text);
            pats.extend(added.iter().cloned());
            pats.extend(removed.iter().cloned());
            let mtime = fs::metadata(f).ok().and_then(|m| m.modified().ok())
                .and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok()).map(|d| d.as_secs());
            patches.push((f.clone(), added, removed, patch_files(&text), patch_new_files(&text), mtime));
        } else {
            let reqs: Vec<(usize, String, Vec<String>)> = extract(&text).into_iter()
                .map(|(n, t, _)| { let r: Vec<String> = doc_refs(&t).into_iter().collect(); (n, t, r) }).collect();
            let whole: Vec<String> = doc_refs(&text).into_iter().collect();
            for (_, _, r) in &reqs {
                pats.extend(r.iter().cloned());
            }
            pats.extend(whole.iter().cloned());
            docs.push((f.clone(), reqs, whole));
        }
    }
    let tmp = std::env::temp_dir();
    let (at, places, searched) = locate(repos, installed, &pats, &tmp, offline, do_fetch, &mut notes);
    let have_inst = !installed.is_empty();
    // Deploy check: an installed copy older than the newest commit on main does not run what main says.
    // Each installed directory is paired with the repository whose folder name it contains (Gorilla.FanControl ->
    // "Gorilla TPFanControl"); without a pair there is nothing to compare.
    let key = |p: &Path| p.file_name().map(|n| n.to_string_lossy().to_lowercase().replace("gorilla", "")
        .chars().filter(|c| c.is_alphanumeric()).collect::<String>()).unwrap_or_default();
    for d in installed {
        let dk = key(d);
        let newest_main = repos.iter().filter(|r| { let k = key(r); !k.is_empty() && dk.contains(&k) })
            .filter_map(|r| main_time(r).map(|t| (t, r))).max();
        match (newest_mtime(d, 6), newest_main) {
            (Some(i), Some((m, r))) if i + 86_400 < m => notes.push(format!(
                "installed {} is {} days older than the newest commit on main ({}): what runs may not be what main holds; rebuild and reinstall before trusting main",
                d.display(), (m - i) / 86_400, r.display())),
            (None, _) => notes.push(format!("installed {}: no files read", d.display())),
            _ => {}
        }
    }
    for (path, added, removed, touched, created, mtime) in patches {
        let t = tally(&added, &at, have_inst);
        let r = tally(&removed, &at, have_inst);
        // The old code the patch fixes is gone from main, and main changed those files after the patch was written:
        // the code was rewritten another way, so the patch is stale, not missing work.
        let old_gone = searched && r.total > 0 && pct(r.main, r.total) <= 10;
        // A patch that only creates files has no old code to look for: it is stale when every file it creates is
        // already on main (written another way, since its lines are not there) and main changed them later.
        let created_exist = searched && !created.is_empty() && created.len() == touched.len() && all_on_main(&git, repos, &created);
        let changed_after = match (newest_change(&git, repos, &touched), mtime) { (Some(c), Some(m)) => c > m, _ => false };
        let (verdict, action, reason) = if t.total == 0 {
            ("NO-CONTENT", "REVIEW", "patch adds no distinctive lines".to_string())
        } else if pct(t.main, t.total) >= 90 {
            ("APPLIED", "RECYCLE", format!("{}% of the added lines are on the default branch", pct(t.main, t.total)))
        } else if pct(t.main + t.branch, t.total) >= 90 && t.branch > 0 {
            ("WAITING-MERGE", "KEEP", format!("{}% on main, {}% only on an unmerged branch or pull request", pct(t.main, t.total), pct(t.branch, t.total)))
        } else if pct(t.main + t.branch + t.installed, t.total) >= 90 && t.installed > 0 {
            ("INSTALLED-ONLY", "KEEP", format!("{}% exists only in the installed copy: the fix runs but is not committed", pct(t.installed, t.total)))
        } else if r.total == 0 && created_exist && changed_after && t.branch == 0 && t.installed == 0 {
            ("SUPERSEDED", "RECYCLE", format!("every file this patch creates is already on main ({}), written another way, and main changed it after the patch was written", touched.join(", ")))
        } else if old_gone && changed_after && t.branch == 0 && t.installed == 0 {
            ("SUPERSEDED", "RECYCLE", format!("the code this patch replaces is gone from main ({} of {} removed lines absent) and main changed {} after the patch was written: rewritten another way", r.total - r.main, r.total, touched.join(", ")))
        } else if pct(t.total - t.none, t.total) >= 30 {
            ("PARTIAL", "REVIEW", format!("{}% of the added lines found somewhere ({} main, {} branch, {} installed, {} nowhere)", pct(t.total - t.none, t.total), t.main, t.branch, t.installed, t.none))
        } else {
            ("NOT-APPLIED", "KEEP", format!("{} of {} added lines found nowhere", t.none, t.total))
        };
        let mut details: Vec<String> = t.branches.iter().map(|b| format!("on {b}")).collect();
        if t.not_deployed > 0 {
            details.push(format!("{} lines on main but not in the installed copy (not deployed)", t.not_deployed));
        }
        out.push(Decision { path, verdict, action, reason, details });
    }
    for (path, reqs, whole) in docs {
        let with_refs: Vec<&(usize, String, Vec<String>)> = reqs.iter().filter(|r| !r.2.is_empty()).collect();
        let mut details = Vec::new();
        let (mut on_main, mut on_branch, mut inst, mut partial, mut missing) = (0, 0, 0, 0, 0);
        let mut branches = BTreeSet::new();
        let mut undeployed = 0;
        for (n, text, refs) in &with_refs {
            let t = tally(refs, &at, have_inst);
            undeployed += t.not_deployed;
            branches.extend(t.branches.iter().cloned());
            let st = if t.none == 0 && t.branch == 0 && t.installed == 0 { on_main += 1; "ON-MAIN" }
                else if t.none == 0 && t.branch > 0 { on_branch += 1; "ON-BRANCH" }
                else if t.none == 0 { inst += 1; "INSTALLED-ONLY" }
                else if t.none < t.total { partial += 1; "PARTIAL" }
                else { missing += 1; "MISSING" };
            if st != "ON-MAIN" {
                let short: String = text.chars().take(90).collect();
                details.push(format!("line {n} {st}: {short}"));
            }
        }
        let (verdict, action, reason) = if with_refs.is_empty() {
            let t = tally(&whole, &at, have_inst);
            if t.total == 0 {
                ("NO-REFS", "REVIEW", format!("{} requirements, none names a file or symbol; needs a human read", reqs.len()))
            } else if pct(t.main, t.total) >= 80 {
                ("LIKELY-DONE", "REVIEW", format!("no checkable requirement lines; {}% of the {} names it mentions are on main", pct(t.main, t.total), t.total))
            } else {
                branches.extend(t.branches.iter().cloned());
                ("OUTSTANDING", "KEEP", format!("no checkable requirement lines; {} of {} names found nowhere, {} only on a branch", t.none, t.total, t.branch))
            }
        } else if on_main == with_refs.len() {
            ("DONE", "RECYCLE", format!("all {} checkable requirements are on the default branch", on_main))
        } else if missing + partial == 0 && on_branch > 0 {
            ("WAITING-MERGE", "KEEP", format!("{} requirements done only on an unmerged branch or pull request", on_branch))
        } else {
            ("OUTSTANDING", "KEEP", format!("{} on main, {} on a branch, {} installed only, {} partial, {} missing (of {} checkable; {} lines name nothing)",
                on_main, on_branch, inst, partial, missing, with_refs.len(), reqs.len() - with_refs.len()))
        };
        details.extend(branches.iter().map(|b| format!("on {b}")));
        if undeployed > 0 {
            details.push(format!("{undeployed} names on main but not in the installed copy (not deployed)"));
        }
        out.push(Decision { path, verdict, action, reason, details });
    }
    out.sort_by(|a, b| a.path.cmp(&b.path));
    (out, notes, places)
}

pub fn decision_json(d: &Decision, dir: &Path) -> String {
    format!("{{\"path\":{},\"verdict\":{},\"action\":{},\"reason\":{},\"details\":[{}]}}",
        js(&disp(d.path.strip_prefix(dir).unwrap_or(&d.path))), js(d.verdict), js(d.action), js(&d.reason),
        d.details.iter().map(|s| js(s)).collect::<Vec<_>>().join(","))
}

pub fn markdown(ds: &[Decision], dir: &Path, places: &[Place], notes: &[String]) -> String {
    let mut s = format!("# Verdict for {}\n\n## Places searched\n\n", disp(dir));
    for p in places {
        s.push_str(&format!("- {:?}: {}\n", p.kind, p.label));
    }
    if !notes.is_empty() {
        s.push_str("\n## Not read or limited\n\n");
        for n in notes {
            s.push_str(&format!("- {n}\n"));
        }
    }
    for a in ["RECYCLE", "REVIEW", "KEEP"] {
        let v: Vec<&Decision> = ds.iter().filter(|d| d.action == a).collect();
        s.push_str(&format!("\n## {a} ({})\n\n", v.len()));
        for d in v {
            s.push_str(&format!("- **{}** `{}`: {}\n", d.verdict, disp(d.path.strip_prefix(dir).unwrap_or(&d.path)), d.reason));
            for x in d.details.iter().take(25) {
                s.push_str(&format!("  - {x}\n"));
            }
            if d.details.len() > 25 {
                s.push_str(&format!("  - ... {} more\n", d.details.len() - 25));
            }
        }
    }
    s
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn patch_lines_are_added_and_distinctive() {
        let p = "--- a/x.rs\n+++ b/x.rs\n@@ -1 +1,3 @@\n-old line that goes away\n+    let distinctive_value = 42;\n+}\n";
        assert_eq!(patch_added(p), vec!["let distinctive_value = 42;".to_string()]);
    }

    #[test]
    fn a_search_that_failed_is_not_an_empty_answer() {
        let d = std::env::temp_dir().join(format!("ga-grep-{}", std::process::id()));
        fs::create_dir_all(&d).unwrap();
        fs::write(d.join("a.txt"), "hello\n").unwrap();
        assert_eq!(grep(&d, &["--no-index", "-o", "-F", "-e", "nowhere-here"]), Some(String::new()));
        assert_eq!(grep(&d, &["--no-index", "-o", "-F", "-f", "no-such-pattern-file"]), None);
        fs::write(d.join("big.md"), "x".repeat(4_000_001)).unwrap();
        let (rows, _, _) = verdict(&d, &[], &[], true, false);
        assert!(rows.iter().any(|r| r.verdict == "NOT-READ" && r.action == "KEEP" && r.reason.contains("too big")));
        let (mut files, mut notes, mut deep) = (Vec::new(), Vec::new(), d.clone());
        for _ in 0..14 { deep.push("n"); }
        fs::create_dir_all(&deep).unwrap();
        listed(&d, &mut files, &mut notes);
        assert!(notes.len() == 1 && notes[0].contains("NOT listed"));
        fs::remove_dir_all(&d).unwrap();
    }

    #[test]
    fn grep_output_parses_with_and_without_revisions() {
        let r = parse_grep("abc123:src/a.rs:foo_bar\nabc123:b:c:d\n", true);
        assert_eq!(r, vec![("abc123".into(), "foo_bar".into()), ("abc123".into(), "c:d".into())]);
        let n = parse_grep("dir/a.txt:hello\n", false);
        assert_eq!(n, vec![(String::new(), "hello".into())]);
    }

    #[test]
    fn one_git_call_takes_all_the_paths() {
        let root = std::env::temp_dir().join(format!("ga-verdict-{}", std::process::id()));
        fs::create_dir_all(root.join("d")).unwrap();
        let run = |args: &[&str]| {
            let mut all = vec!["-c", "user.name=t", "-c", "user.email=t", "-c", "commit.gpgsign=false"];
            all.extend(args);
            git(&root, &all).unwrap_or_else(|| panic!("git {args:?}"))
        };
        run(&["init", "-q"]);
        let files: Vec<String> = (0..50).map(|i| format!("d/f {i}.txt")).collect();
        for f in &files {
            fs::write(root.join(f), f).unwrap();
        }
        run(&["add", "."]);
        run(&["commit", "-qm", "a"]);
        let time: u64 = run(&["log", "-1", "--format=%ct"]).trim().parse().unwrap();
        let calls = std::cell::Cell::new(0);
        let ask = |r: &Path, a: &[&str]| { calls.set(calls.get() + 1); git(r, a) };
        let repos = [root.clone()];
        assert!(all_on_main(&ask, &repos, &files));
        assert_eq!(calls.replace(0), 1);
        let mut more = files.clone();
        more.extend(["not/there.txt".to_string(), "../outside.txt".to_string()]);
        assert_eq!(newest_change(&ask, &repos, &more), Some(time));
        assert_eq!(calls.replace(0), MAIN_REVS.len());
        assert!(!all_on_main(&ask, &repos, &more));
        assert_eq!(newest_change(&ask, &repos, &more[50..]), None);
        fs::remove_dir_all(root).ok();
    }

    #[test]
    fn path_groups_fit_a_command_line_and_lose_nothing() {
        let files: Vec<String> = (0..3000).map(|i| format!("some/folder/file-{i}.rs")).collect();
        let groups = path_groups(&files);
        assert!(groups.len() > 1 && groups.iter().all(|g| g.iter().map(|f| f.len() + 3).sum::<usize>() <= PATH_CHARS));
        assert_eq!(groups.concat(), files);
    }

    #[test]
    fn patch_removed_and_files() {
        let p = "--- a/x/f.cpp
+++ b/x/f.cpp
-    old line that is long enough
+    new line that is long enough
-short
";
        assert_eq!(patch_removed(p), vec!["old line that is long enough".to_string()]);
        assert_eq!(patch_files(p), vec!["x/f.cpp".to_string()]);
    }

    #[test]
    fn patch_new_files_only_dev_null() {
        let p = "--- /dev/null
+++ b/a/new.txt
+x
--- a/b/old.txt
+++ b/b/old.txt
";
        assert_eq!(patch_new_files(p), vec!["a/new.txt".to_string()]);
    }

    #[test]
    fn tally_prefers_main_then_branch() {
        let mut at = BTreeMap::new();
        let m = Place { kind: Kind::Main, label: "r local main".into() };
        let b = Place { kind: Kind::Branch, label: "r local branch f".into() };
        at.insert("a".to_string(), BTreeSet::from([m.clone(), b.clone()]));
        at.insert("b".to_string(), BTreeSet::from([b]));
        let t = tally(&["a".into(), "b".into(), "c".into()], &at, false);
        assert_eq!((t.main, t.branch, t.none, t.total), (1, 1, 1, 3));
        assert!(t.branches.contains("r local branch f"));
    }
}
