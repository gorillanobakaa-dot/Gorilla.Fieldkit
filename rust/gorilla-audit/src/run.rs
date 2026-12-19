//! `audit`: the fixed sequence of 14 stages (proposal section 7), with no model.
//!
//! Every stage writes one file before the next one starts, so a stopped run continues where it was. A stage is used again
//! only when the digest of everything before it is the same and its own file is intact. The stages that look at something
//! that changes by itself (folders, repositories, GitHub) are always done again by `audit`; `resume` keeps them.
//! Nothing is written inside the audited folder or a repository: runs live in the state folder, or where --out says.
//! A check that was not made is `partial` or `unavailable` with the reason. It is never a pass.

use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Stdio;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Mutex;
use std::time::{Instant, SystemTime, UNIX_EPOCH};

use crate::json::{parse, Json};
use crate::{deps, disp, git, js, proc, recon, redact, report};

pub const STAGES: [&str; 14] = [
    "initialize", "inventory", "repositories", "local-git", "remote-git", "chronology", "requirements", "review",
    "fieldkit", "cross-project", "reconciliation", "verification", "resolve", "report",
];
/// Stages that look at the folders, the repositories or GitHub as they are now.
const LIVE: [usize; 5] = [2, 3, 4, 5, 12];
/// A document longer than this is not read for paths, dates or requirements, and the report says so.
const MAX_DOC: u64 = 8 * 1024 * 1024;
/// The empty tree of Git: what a repository without older commits is compared with.
const EMPTY_TREE: &str = "4b825dc642cb6eb9a060e54bf8d69288fbee4904";

#[derive(Clone, Debug, PartialEq)]
pub struct Scope {
    pub path: PathBuf,
    pub repos: Vec<PathBuf>,
    pub repos_under: Vec<PathBuf>,
    pub since: String,
    /// The first second of the first day that counts.
    pub start: u64,
    pub offline: bool,
    pub max_depth: usize,
    /// A review toolkit that is given a copy of the changed source files; none without `--review-tool`.
    pub review_tool: Option<PathBuf>,
}

#[derive(Clone, Copy, PartialEq)]
pub enum Mode {
    Audit,
    Fresh,
    Resume,
}

#[derive(Default)]
struct Out {
    status: &'static str,
    reason: String,
    data: String,
    findings: Vec<String>,
}

impl Out {
    fn done(data: String) -> Out {
        Out { status: "done", data, ..Default::default() }
    }
    /// `partial` when something was missed, with what it was.
    fn missed(mut self, missed: &[String]) -> Out {
        if !missed.is_empty() {
            self.status = "partial";
            self.reason = missed.join("; ");
        }
        self
    }
}

// ---------- small things ----------

pub fn sha256(data: &[u8]) -> String {
    const K: [u32; 64] = [
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01,
        0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc,
        0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147,
        0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
        0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116, 0x1e376c08,
        0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208,
        0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
    ];
    let mut h: [u32; 8] =
        [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19];
    let mut padded = data.to_vec();
    padded.push(0x80);
    while padded.len() % 64 != 56 {
        padded.push(0);
    }
    padded.extend((data.len() as u64 * 8).to_be_bytes());
    for block in padded.chunks(64) {
        let mut w = [0u32; 64];
        for (i, word) in block.chunks(4).enumerate() {
            w[i] = u32::from_be_bytes([word[0], word[1], word[2], word[3]]);
        }
        for i in 16..64 {
            let a = w[i - 15].rotate_right(7) ^ w[i - 15].rotate_right(18) ^ (w[i - 15] >> 3);
            let b = w[i - 2].rotate_right(17) ^ w[i - 2].rotate_right(19) ^ (w[i - 2] >> 10);
            w[i] = w[i - 16].wrapping_add(a).wrapping_add(w[i - 7]).wrapping_add(b);
        }
        let mut v = h;
        for i in 0..64 {
            let s1 = v[4].rotate_right(6) ^ v[4].rotate_right(11) ^ v[4].rotate_right(25);
            let ch = (v[4] & v[5]) ^ (!v[4] & v[6]);
            let t1 = v[7].wrapping_add(s1).wrapping_add(ch).wrapping_add(K[i]).wrapping_add(w[i]);
            let s0 = v[0].rotate_right(2) ^ v[0].rotate_right(13) ^ v[0].rotate_right(22);
            let t2 = s0.wrapping_add((v[0] & v[1]) ^ (v[0] & v[2]) ^ (v[1] & v[2]));
            v = [t1.wrapping_add(t2), v[0], v[1], v[2], v[3].wrapping_add(t1), v[4], v[5], v[6]];
        }
        for (a, b) in h.iter_mut().zip(v) {
            *a = a.wrapping_add(b);
        }
    }
    h.iter().map(|x| format!("{x:08x}")).collect()
}

/// Days since 1970-01-01 of a date, and back (Howard Hinnant's civil calendar formulas).
fn days(y: i64, m: i64, d: i64) -> i64 {
    let y = if m <= 2 { y - 1 } else { y };
    let era = y.div_euclid(400);
    let yoe = y - era * 400;
    let doy = (153 * (if m > 2 { m - 3 } else { m + 9 }) + 2) / 5 + d - 1;
    era * 146097 + yoe * 365 + yoe / 4 - yoe / 100 + doy - 719468
}

pub fn day_of(secs: u64) -> String {
    let z = (secs / 86400) as i64 + 719468;
    let era = z.div_euclid(146097);
    let doe = z - era * 146097;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    format!("{:04}-{:02}-{:02}", yoe + era * 400 + i64::from(m <= 2), m, doy - (153 * mp + 2) / 5 + 1)
}

/// The second a date written YYYY-MM-DD starts (UTC).
fn parse_day(s: &str) -> Option<u64> {
    let b = s.as_bytes();
    if b.len() != 10 || b[4] != b'-' || b[7] != b'-' || !s.is_ascii() {
        return None;
    }
    let (y, m, d) = (s[..4].parse().ok()?, s[5..7].parse().ok()?, s[8..].parse().ok()?);
    let secs = u64::try_from(days(y, m, d) * 86400).ok()?;
    (day_of(secs) == s).then_some(secs)
}

/// "7d" or a date. The window starts with a whole day, so two runs on one day look at the same thing.
pub fn window(since: &str, now: u64) -> Option<u64> {
    let back = since.strip_suffix('d').and_then(|n| n.parse::<u64>().ok());
    match back {
        Some(n) => Some(now.saturating_sub(n.saturating_mul(86400)) / 86400 * 86400),
        None => parse_day(since),
    }
}

/// The same work for every item, with the host's one limit. The answers are in the order of the items.
fn each<T: Sync, R: Send>(items: &[T], work: impl Fn(&T) -> R + Sync) -> Vec<R> {
    pool(items, crate::host::workers().0, work)
}

pub fn pool<T: Sync, R: Send>(items: &[T], workers: usize, work: impl Fn(&T) -> R + Sync) -> Vec<R> {
    let next = AtomicUsize::new(0);
    let done = Mutex::new(Vec::with_capacity(items.len()));
    let workers = workers.max(1).min(items.len());
    std::thread::scope(|scope| {
        for _ in 0..workers {
            scope.spawn(|| loop {
                let at = next.fetch_add(1, Ordering::Relaxed);
                let Some(item) = items.get(at) else { return };
                let answer = work(item);
                done.lock().expect("a worker stopped").push((at, answer));
            });
        }
    });
    let mut done = done.into_inner().expect("a worker stopped");
    done.sort_by_key(|(at, _)| *at);
    done.into_iter().map(|(_, answer)| answer).collect()
}

fn list<T>(items: impl IntoIterator<Item = T>, show: impl Fn(T) -> String) -> String {
    format!("[{}]", items.into_iter().map(show).collect::<Vec<_>>().join(","))
}

/// Text taken out of a document or a commit: short, and without secrets, addresses or user names.
pub(crate) fn quote(text: &str) -> String {
    redact::redact(&text.trim().chars().take(240).collect::<String>()).0
}

fn name_of(path: &str) -> &str {
    path.trim_end_matches('/').rsplit('/').next().unwrap_or(path)
}

/// One thing to do something about. The ID is made from the rule and the place, so it is the same in the next run.
fn finding(rule: &str, priority: u8, project: &str, what: &str, evidence: &str) -> String {
    let id = &sha256(format!("{rule}\n{project}\n{evidence}").as_bytes())[..10];
    format!(
        "{{\"id\":\"F-{id}\",\"rule\":{},\"priority\":{priority},\"project\":{},\"what\":{},\"evidence\":{}}}",
        js(rule), js(project), js(what), js(evidence)
    )
}

fn write(path: &Path, text: &str) -> Result<(), String> {
    let new = path.with_extension("new");
    fs::write(&new, text).and_then(|()| fs::rename(&new, path)).map_err(|e| format!("cannot write {}: {e}", disp(path)))
}

// ---------- the stages ----------

struct Ctx<'a> {
    scope: &'a Scope,
    dir: &'a Path,
    /// What the stages before this one wrote.
    before: &'a [Json],
}

impl Ctx<'_> {
    fn data(&self, stage: usize) -> &Json {
        self.before[stage - 1].get("data")
    }
    fn repos(&self) -> Vec<String> {
        self.data(3).get("repositories").arr().iter().map(|r| r.get("path").s().to_string()).collect()
    }
    fn docs(&self) -> Vec<(String, u64)> {
        let docs = self.data(2).get("documents").arr().iter();
        docs.map(|d| (d.get("path").s().to_string(), d.get("changed").num().unwrap_or(0.0) as u64)).collect()
    }
    fn after(&self) -> String {
        format!("{}T00:00:00Z", day_of(self.scope.start))
    }
}

fn initialize(c: &Ctx) -> Out {
    let s = c.scope;
    let tool = |name: &str| crate::tool_version(name).map_or("null".into(), |v| js(&v));
    let with_tool = s.review_tool.as_ref().map_or(String::new(), |t| format!(",\"review_tool\":{}", js(&disp(t))));
    Out::done(format!(
        "{{\"schema\":\"gorilla-audit-run/1\",\"version\":{},\"path\":{},\"repos\":{},\"repos_under\":{},\"since\":{},\"first_day\":{},\"start\":{},\"offline\":{},\"max_depth\":{},\"host\":{{\"os\":{},\"arch\":{}}},\"tools\":{{\"git\":{},\"gh\":{},\"fieldkit\":{}}},\"model_calls\":0,\"tests_run\":false{with_tool}}}",
        js(env!("CARGO_PKG_VERSION")), js(&disp(&s.path)), list(&s.repos, |r| js(&disp(r))), list(&s.repos_under, |r| js(&disp(r))),
        js(&s.since), js(&day_of(s.start)), s.start, s.offline, s.max_depth,
        js(std::env::consts::OS), js(std::env::consts::ARCH), tool("git"), tool("gh"), tool("fieldkit")
    ))
}

fn inventory(c: &Ctx) -> Out {
    let mut inv = crate::Inventory { keep: true, skip: real(&deps::state_dir()).ok(), ..Default::default() };
    crate::walk(&c.scope.path, 0, c.scope.max_depth, &mut inv);
    inv.repos.sort();
    inv.all.sort();
    let sources: String =
        inv.all.iter().map(|(p, size, changed)| format!("{{\"path\":{},\"bytes\":{size},\"changed\":{changed}}}\n", js(p))).collect();
    let mut missed = Vec::new();
    if let Err(e) = write(&c.dir.join("sources.ndjson"), &sources) {
        missed.push(e);
    }
    if !inv.unreadable.is_empty() {
        missed.push(format!("{} entries could not be read", inv.unreadable.len()));
    }
    if inv.too_deep > 0 {
        missed.push(format!("{} folders are deeper than --max-depth", inv.too_deep));
    }
    // The documents of a repository inside the folder are that repository's own; the folder's are the plans and notes.
    let inner: Vec<String> = inv.repos.iter().filter(|r| **r != c.scope.path).map(|r| disp(r) + "/").collect();
    let document = |p: &str| p.rsplit('.').next().is_some_and(|e| ["md", "txt"].contains(&e.to_lowercase().as_str()));
    let docs: Vec<_> =
        inv.all.iter().filter(|(p, _, _)| document(p) && !inner.iter().any(|r| p.starts_with(r.as_str()))).collect();
    let long: Vec<_> = docs.iter().filter(|(_, size, _)| *size > MAX_DOC).map(|(p, _, _)| p.clone()).collect();
    if !long.is_empty() {
        missed.push(format!("{} documents are over 8 MB and were not read", long.len()));
    }
    Out::done(format!(
        "{{\"files\":{},\"folders\":{},\"bytes\":{},\"sources\":{},\"not_entered\":{},\"links_not_followed\":{},\"unreadable\":{},\"not_read\":{},\"repositories\":{},\"documents\":{}}}",
        inv.files, inv.dirs, inv.bytes, js(&sha256(sources.as_bytes())), list(crate::SKIP_DIRS, |d| js(d)), inv.links,
        list(&inv.unreadable, |u| js(u)), list(&long, |p| js(p)), list(&inv.repos, |r| js(&disp(r))),
        list(docs.iter().filter(|d| d.1 <= MAX_DOC), |(p, _, changed)| format!("{{\"path\":{},\"changed\":{changed}}}", js(p)))
    ))
    .missed(&missed)
}

/// Absolute paths written in a text. A path with a space in it is cut at the space.
fn paths_in(text: &str, out: &mut BTreeSet<String>) {
    let edge = |ch: char| ch.is_whitespace() || "\"'`()<>|,;*[]{}".contains(ch);
    for word in text.split(edge) {
        let b = word.as_bytes();
        let drive = b.len() > 3 && b[0].is_ascii_alphabetic() && b[1] == b':' && (b[2] == b'\\' || b[2] == b'/');
        if drive || word.starts_with("/home/") || word.starts_with("/Users/") || word.starts_with("/opt/") {
            out.insert(word.trim_end_matches(['.', ':', '\\', '/']).replace("\\\\", "\\"));
        }
    }
}

/// The folder of the repository a path is in, whether or not the path itself is still there.
fn repo_of(path: &Path) -> Option<PathBuf> {
    path.ancestors().take(24).find(|p| p.join(".git").exists()).map(Path::to_path_buf)
}

fn repositories(c: &Ctx) -> Out {
    let mut found: BTreeMap<PathBuf, &str> = BTreeMap::new();
    let mut missed = Vec::new();
    let mut named = BTreeSet::new();
    for (doc, _) in c.docs() {
        match fs::read(&doc) {
            Ok(bytes) => paths_in(&String::from_utf8_lossy(&bytes), &mut named),
            Err(_) => missed.push(format!("could not read {}", name_of(&doc))),
        }
    }
    found.extend(named.iter().filter_map(|p| repo_of(Path::new(p))).map(|r| (r, "a document names it")));
    for r in c.data(2).get("repositories").arr() {
        found.insert(PathBuf::from(r.s()), "inside the folder");
    }
    for under in &c.scope.repos_under {
        let mut inv = crate::Inventory::default();
        crate::walk(under, 0, c.scope.max_depth, &mut inv);
        found.extend(inv.repos.into_iter().map(|r| (r, "--repos-under")));
    }
    // Build copies and test data that were only found are not projects; --repo keeps anything.
    let mut left = crate::noise::LeftOut::default();
    found.retain(|path, _| {
        let seen = path.strip_prefix(&c.scope.path).unwrap_or(path);
        match crate::noise::not_a_project(&disp(seen)) {
            Some(why) if !c.scope.repos.contains(path) => {
                left.add(why, &disp(path));
                false
            }
            _ => true,
        }
    });
    for r in &c.scope.repos {
        if repo_of(r).is_none() {
            missed.push(format!("{} is not a Git repository", disp(r)));
        }
        found.insert(r.clone(), "--repo");
    }
    // Every checkout of one repository has the same Git folder: one row, with its other checkouts.
    let mut rows: BTreeMap<String, (String, &str, Vec<String>)> = BTreeMap::new();
    let seen: Vec<_> = found.into_iter().collect();
    let common = each(&seen, |(path, _)| {
        let folder = git(path, &["rev-parse", "--path-format=absolute", "--git-common-dir"])?.trim().replace('\\', "/");
        let trees = git(path, &["worktree", "list", "--porcelain"])?;
        Some((folder, trees.lines().filter_map(|l| l.strip_prefix("worktree ")).map(str::to_string).collect::<Vec<_>>()))
    });
    for ((path, why), row) in seen.iter().zip(common) {
        match row {
            Some((folder, trees)) => {
                let main = trees.first().cloned().unwrap_or_else(|| disp(path));
                let row = rows.entry(folder).or_insert((main, why, trees));
                if *why != "a document names it" {
                    row.1 = why;
                }
            }
            None => missed.push(format!("Git does not open {}", disp(path))),
        }
    }
    let gone = named.iter().filter(|p| !Path::new(p).exists()).count();
    Out::done(format!(
        "{{\"left_out\":{},\"repositories\":{},\"paths_named\":{},\"paths_gone\":{gone}}}",
        left.json(),
        list(&rows, |(folder, (path, why, trees))| format!(
            "{{\"path\":{},\"git_folder\":{},\"why\":{},\"checkouts\":{}}}",
            js(path), js(folder), js(why), list(trees, |t| js(t))
        )),
        named.len()
    ))
    .missed(&missed)
}

fn local_git(c: &Ctx) -> Out {
    let options = crate::Opts { since: c.after(), ..Default::default() };
    let mut missed = Vec::new();
    let mut findings = Vec::new();
    let mut rows = Vec::new();
    let mut left = crate::noise::LeftOut::default();
    for repo in c.data(3).get("repositories").arr() {
        let path = repo.get("path").s();
        let name = name_of(path);
        let trees: Vec<String> = repo.get("checkouts").arr().iter().map(|t| t.s().to_string()).collect();
        let states = each(&trees, |tree| {
            let state = crate::audit_repo(Path::new(tree), &options)?;
            let unfinished = ["MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply"].into_iter().find(|what| {
                git(Path::new(tree), &["rev-parse", "--path-format=absolute", "--git-path", what])
                    .is_some_and(|p| Path::new(p.trim()).exists())
            });
            let held = git(Path::new(tree), &["for-each-ref", "--contains", "HEAD", "--count=1", "--format=%(refname)"]);
            Some((state, unfinished, held.is_some_and(|refs| !refs.trim().is_empty())))
        });
        let mut shown = Vec::new();
        let mut logs: Vec<String> = Vec::new();
        for (tree, state) in trees.iter().zip(states) {
            let Some((state, unfinished, held)) = state else {
                missed.push(format!("Git does not open the checkout {tree}"));
                continue;
            };
            if state.conflicted > 0 {
                findings.push(finding("conflict", 0, name, &format!("files with a merge conflict: {}", state.conflicted), tree));
            }
            if let Some(what) = unfinished {
                findings.push(finding("unfinished-operation", 1, name, &format!("a merge, rebase or cherry-pick was not finished ({what})"), tree));
            }
            if state.staged + state.unstaged + state.untracked > 0 {
                let status = git(Path::new(tree), &["status", "--porcelain=v1", "-z", "--untracked-files=normal"]);
                if status.is_none() {
                    missed.push(format!("could not list the changed files of {tree}"));
                }
                let (changed, new): (Vec<_>, Vec<_>) = status_files(&status.unwrap_or_default()).into_iter().partition(|(untracked, _)| !untracked);
                let work = |files: &[(bool, String)]| files.iter().filter(|(_, f)| !crate::noise::is_log(f)).count();
                logs.extend(changed.iter().chain(&new).filter(|(_, f)| crate::noise::is_log(f)).map(|(_, f)| f.clone()));
                let (changed, new) = (work(&changed), work(&new));
                if changed > 0 {
                    findings.push(finding("uncommitted", 1, name, &format!("changed files that are not in a commit: {changed}"), tree));
                } else if new > 0 {
                    findings.push(finding("untracked", 2, name, &format!("new files or folders that are not in Git: {new}"), tree));
                }
            }
            if state.branch == "(detached)" && !held {
                findings.push(finding("commit-without-branch", 1, name, "the checkout is on a commit that no branch or tag has", tree));
            }
            shown.push(crate::repo_json(&state));
        }
        if !logs.is_empty() {
            // The same file in two checkouts is one name and two files.
            let files = logs.len();
            logs.sort();
            logs.dedup();
            let named: Vec<&str> = logs.iter().take(5).map(String::as_str).collect();
            let what = format!("tool logs and test data that are not in a commit: {files} ({})", named.join(", "));
            findings.push(finding("tool-logs", 3, name, &what, path));
        }
        let root = Path::new(path);
        let stashes = git(root, &["stash", "list", "--format=%H%x09%gs"]).unwrap_or_default();
        for (sha, what) in stashes.lines().filter_map(|l| l.split_once('\t')) {
            findings.push(finding("stash", 2, name, &format!("work put aside: {}", quote(what)), &format!("{path} stash {sha}")));
        }
        let remote = git(root, &["remote"]).is_some_and(|r| !r.trim().is_empty());
        let heads = git(root, &["for-each-ref", "refs/heads", "--format=%(refname:short)%09%(objectname)%09%(committerdate:short)"]);
        let heads: Vec<Vec<String>> =
            heads.unwrap_or_default().lines().map(|l| l.split('\t').map(str::to_string).collect::<Vec<_>>()).filter(|h| h.len() == 3).collect();
        let counts = each(&heads, |head| {
            if !remote {
                return Some(0);
            }
            git(root, &["rev-list", "--count", &head[1], "--not", "--remotes"])?.trim().parse::<u64>().ok()
        });
        if !remote {
            findings.push(finding("no-remote", 2, name, "the repository exists only on this computer", path));
        }
        let main = ["refs/remotes/origin/HEAD", "refs/remotes/origin/main", "refs/remotes/origin/master"]
            .into_iter().find(|r| git(root, &["rev-parse", "--verify", "-q", r]).is_some());
        for (head, count) in heads.iter().zip(&counts) {
            match count {
                None => missed.push(format!("could not count the commits of {name} {}", head[0])),
                Some(0) => {}
                Some(_) if main.is_some_and(|m| in_main(root, m, &head[1])) => {
                    left.add("its commits are already in the main branch, with other IDs", &format!("{name} {} {}", head[0], head[1]));
                }
                Some(n) => {
                    let what = format!("commits of branch {} that are on no remote: {n}", head[0]);
                    findings.push(finding("unpublished", 1, name, &what, &format!("{path} {} {}", head[0], head[1])));
                }
            }
        }
        rows.push(format!(
            "{{\"path\":{},\"checkouts\":[{}],\"branches\":{}}}",
            js(path), shown.join(","),
            list(heads.iter().zip(&counts), |(h, n)| format!(
                "{{\"name\":{},\"commit\":{},\"date\":{},\"unpublished\":{}}}",
                js(&h[0]), js(&h[1]), js(&h[2]), n.map_or("null".into(), |n| n.to_string())
            ))
        ));
    }
    Out { findings, ..Out::done(format!("{{\"left_out\":{},\"repositories\":[{}]}}", left.json(), rows.join(","))) }.missed(&missed)
}

/// `git status --porcelain=v1 -z`: whether each file is new to Git, and its path.
fn status_files(text: &str) -> Vec<(bool, String)> {
    let mut files = Vec::new();
    let mut entries = text.split('\0');
    while let Some(entry) = entries.next() {
        let (Some(kind), Some(path)) = (entry.get(..2), entry.get(3..)) else { continue };
        if kind.contains(['R', 'C']) {
            entries.next(); // the old name
        }
        files.push((kind == "??", path.to_string()));
    }
    files
}

/// Every commit of `tip` that `main` does not have is there as the same change (`git cherry`). A merge hides its own
/// changes from `git cherry`, so a branch with one stays a finding, as does anything Git cannot answer.
fn in_main(root: &Path, main: &str, tip: &str) -> bool {
    let merges = git(root, &["rev-list", "--count", "--merges", &format!("{main}..{tip}")]);
    merges.is_some_and(|n| n.trim() == "0")
        && git(root, &["cherry", main, tip]).is_some_and(|out| !out.trim().is_empty() && out.lines().all(|l| l.starts_with('-')))
}

fn remote_git(c: &Ctx) -> Out {
    let repos = c.repos();
    if c.scope.offline {
        return Out { status: "unavailable", reason: "--offline: GitHub was not asked".into(), ..Out::done("{\"repositories\":[]}".into()) };
    }
    let rows = each(&repos, |r| recon::remote(Path::new(r), false));
    let mut missed = Vec::new();
    let mut findings = Vec::new();
    for r in &rows {
        let path = disp(&r.repo);
        let name = name_of(&path);
        missed.extend(r.notes.iter().filter(|n| n.contains("NOT read") || n.contains("only; older")).map(|n| format!("{name}: {n}")));
        for b in &r.branches {
            let at = format!("{path} {} {}", b.name, b.sha);
            if b.state == "DIVERGED" {
                findings.push(finding("diverged", 1, name, &format!("branch {} is different here and on GitHub", b.name), &at));
            }
            if b.ci == "red" && b.pr.ends_with("OPEN") {
                let pr = b.pr.trim_start_matches('#').split(' ').next().unwrap_or("");
                let what = format!("the checks of pull request https://github.com/{}/pull/{pr} failed", r.slug);
                findings.push(finding("failed-pull-request", 1, name, &what, &at));
            }
        }
    }
    Out { findings, ..Out::done(format!("{{\"repositories\":{}}}", list(&rows, recon::remote_json))) }.missed(&missed)
}

/// The first date in a line, when it is at or after the start.
fn dated(line: &str, start: u64) -> Option<u64> {
    line.match_indices("20").filter_map(|(at, _)| line.get(at..at + 10)).find_map(parse_day).filter(|day| *day >= start)
}

fn chronology(c: &Ctx) -> Out {
    // when, how exact, kind, where, what
    let mut events: Vec<(u64, &str, &str, String, String)> = Vec::new();
    let mut missed = Vec::new();
    let since = format!("--since={}", c.after());
    for repo in c.repos() {
        match git(Path::new(&repo), &["log", "--all", &since, "--format=%ct%x09%H%x09%s"]) {
            Some(log) => events.extend(log.lines().filter_map(|l| {
                let mut f = l.splitn(3, '\t');
                Some((f.next()?.parse().ok()?, "second", "commit", format!("{repo} {}", f.next()?), quote(f.next().unwrap_or(""))))
            })),
            None => missed.push(format!("the history of {} was not read", name_of(&repo))),
        }
    }
    for (doc, changed) in c.docs() {
        if changed >= c.scope.start {
            events.push((changed, "second", "document-changed", doc.clone(), name_of(&doc).into()));
        }
        let Ok(bytes) = fs::read(&doc) else { continue };
        for (n, line) in String::from_utf8_lossy(&bytes).lines().enumerate() {
            if let Some(day) = dated(line, c.scope.start) {
                events.push((day, "day", "dated-line", format!("{doc}:{}", n + 1), quote(line)));
            }
        }
    }
    events.sort();
    events.dedup();
    Out::done(format!(
        "{{\"note\":\"a document's time is when the file last changed; a dated line gives only the day\",\"events\":{}}}",
        list(&events, |(at, exact, kind, source, what)| format!(
            "{{\"at\":{at},\"day\":{},\"exact\":{},\"kind\":{},\"source\":{},\"what\":{}}}",
            js(&day_of(*at)), js(exact), js(kind), js(source), js(what)
        ))
    ))
    .missed(&missed)
}

fn requirements(c: &Ctx) -> Out {
    let docs: Vec<PathBuf> = c.docs().into_iter().map(|(d, _)| PathBuf::from(d)).collect();
    let repos: Vec<PathBuf> = c.repos().into_iter().map(PathBuf::from).collect();
    let (mut reqs, all_notes) = recon::matrix(&docs, Some(&c.scope.path), &repos);
    let mut left = crate::noise::LeftOut::default();
    let mut notes = Vec::new();
    for note in all_notes {
        let mut cells = note.splitn(3, '\t');
        match (cells.next(), cells.next(), cells.next()) {
            (Some("left out"), Some(why), Some(path)) => {
                left.add(why, path);
            }
            _ => notes.push(note),
        }
    }
    for r in &mut reqs {
        r.text = quote(&r.text);
    }
    let count = |s: &str| reqs.iter().filter(|r| r.status == s).count();
    let words = ["Implemented but unverified", "Partially implemented", "Not started", "Unable to verify"];
    Out::done(format!(
        "{{\"left_out\":{},\"notes\":{},\"counts\":{{{}}},\"requirements\":{}}}",
        left.json(), list(&notes, |n| js(n)), words.map(|w| format!("{}:{}", js(w), count(w))).join(","), list(&reqs, recon::req_json)
    ))
}

/// The last commit before the window, or the empty tree when there is none.
fn base_of(repo: &Path, after: &str) -> Option<String> {
    let commit = git(repo, &["rev-list", "-1", &format!("--before={after}"), "HEAD"])?.trim().to_string();
    Some(if commit.is_empty() { EMPTY_TREE.into() } else { commit })
}

/// What the added lines of a diff show without knowing the language: (rule, priority, file:line, what).
fn review_diff(diff: &str) -> Vec<(&'static str, u8, String, String)> {
    let mut out = Vec::new();
    let mut file = String::new();
    let mut at = 0u64;
    let mut open: BTreeMap<String, (u64, u64)> = BTreeMap::new();
    for line in diff.lines() {
        if let Some(f) = line.strip_prefix("+++ ") {
            file = f.trim_start_matches("b/").trim_matches('"').to_string();
        } else if let Some(h) = line.strip_prefix("@@ ") {
            let new = h.split(" +").nth(1).unwrap_or("").split([',', ' ']).next().unwrap_or("");
            at = new.parse().unwrap_or(0);
        } else if let Some(added) = line.strip_prefix('+') {
            if added.starts_with("<<<<<<< ") || added.starts_with(">>>>>>> ") {
                out.push(("conflict-marker", 0, format!("{file}:{at}"), "a merge conflict marker is in a commit".to_string()));
            }
            let secret = redact::redact(added).1.into_iter().find(|(kind, _)| !["email", "user-name"].contains(kind));
            if let Some((kind, _)) = secret {
                out.push(("possible-secret", 1, format!("{file}:{at}"), format!("this line looks like it has a secret ({kind})")));
            }
            if ["TODO", "FIXME", "todo!(", "unimplemented!(", "NotImplementedError"].iter().any(|m| added.contains(m)) {
                let seen = open.entry(file.clone()).or_insert((at, 0));
                seen.1 += 1;
            }
            at += 1;
        }
    }
    out.extend(open.into_iter().map(|(file, (at, n))| ("left-to-do", 3, format!("{file}:{at}"), format!("new lines that say something is left to do: {n}"))));
    out
}

fn review(c: &Ctx) -> Out {
    let how = if c.scope.review_tool.is_some() {
        "the review tool saw only a copy of the changed source files, without the project's configuration"
    } else {
        "no tool checked how the code works"
    };
    let mut missed = vec![format!("only added lines were read, for conflict markers, secrets and things left to do; {how}")];
    let mut findings = Vec::new();
    let after = c.after();
    let repos = c.repos();
    let rows = each(&repos, |repo| {
        let root = Path::new(repo);
        let base = base_of(root, &after)?;
        let read = ["diff", "--no-ext-diff", "--no-textconv", "--no-renames"];
        let names = git(root, &[&read[..], &["--name-only", &base, "HEAD"]].concat())?;
        let diff = git(root, &[&read[..], &["-U0", &base, "HEAD"]].concat())?;
        Some((base, names.lines().count(), names.lines().filter(|n| n.to_lowercase().contains("test")).count(), review_diff(&diff)))
    });
    let mut shown = Vec::new();
    for (repo, row) in repos.iter().zip(rows) {
        let Some((base, files, tests, seen)) = row else {
            missed.push(format!("the changes of {} were not read", name_of(repo)));
            continue;
        };
        findings.extend(seen.iter().map(|(rule, p, at, what)| finding(rule, *p, name_of(repo), what, &format!("{repo}/{at}"))));
        let mut by_tool = String::new();
        if let Some(tool) = &c.scope.review_tool {
            let work = c.dir.join("review-tool").join(&sha256(repo.as_bytes())[..10]);
            let done = crate::adapter::review(tool, Path::new(repo), &base, &work);
            missed.extend(done.missed.iter().map(|m| format!("{}: {m}", name_of(repo))));
            findings.extend(done.seen.iter().map(|s| {
                finding("review-tool", s.priority, name_of(repo), &quote(&s.what), &format!("{repo}/{}", s.at))
            }));
            by_tool = format!(",\"review_tool\":{{\"files\":{},\"analysers_completed\":{},\"seen\":{}}}", done.files, done.tools, done.seen.len());
        }
        shown.push(format!("{{\"path\":{},\"from\":{},\"changed_files\":{files},\"changed_tests\":{tests}{by_tool}}}", js(repo), js(&base)));
    }
    Out { findings, ..Out::done(format!("{{\"repositories\":[{}]}}", shown.join(","))) }.missed(&missed)
}

fn fieldkit(c: &Ctx) -> Out {
    let known = |r: &String| Path::new(r).join("fieldkit/desk/tools.yaml").is_file() || Path::new(r).join("internal/fieldkit").is_dir();
    let repos: Vec<String> = c.repos().into_iter().filter(known).collect();
    if repos.is_empty() {
        return Out { status: "not-applicable", reason: "no repository here carries Fieldkit tools".into(), ..Out::done("{\"checked\":[]}".into()) };
    }
    let mut missed = Vec::new();
    let mut findings = Vec::new();
    let mut shown = Vec::new();
    for repo in &repos {
        let name = name_of(repo);
        // The installed Fieldkit reads the repository. Nothing that is in the repository is started.
        let mut check = proc::command("fieldkit");
        check.args(["integration", "check", "--json", "--repo", repo]).stdin(Stdio::null());
        if let Some(base) = base_of(Path::new(repo), &c.after()).filter(|b| b != EMPTY_TREE) {
            check.args(["--changed", &base]);
        }
        let said = check.output().ok().and_then(|o| parse(&String::from_utf8_lossy(&o.stdout)).ok());
        let Some(said) = said.filter(|s| !s.get("checked").is_null()) else {
            missed.push(format!("fieldkit integration check did not answer for {name}"));
            continue;
        };
        let gaps = said.get("gaps").arr();
        findings.extend(gaps.iter().map(|g| {
            let what = format!("{}: {}", g.get("capability").s(), g.get("what").s());
            finding("not-built-in", 2, name, &what, &format!("{repo} {} {}", g.get("surface").s(), g.get("fix").s()))
        }));
        shown.push(format!("{{\"path\":{},\"checked\":{},\"gaps\":{}}}", js(repo), said.get("checked").arr().len(), gaps.len()));
    }
    Out { findings, ..Out::done(format!("{{\"checked\":[{}]}}", shown.join(","))) }.missed(&missed)
}

/// Other folders a go.mod or package.json names (Cargo.toml: `cargolinks`): go.mod `=> ../x`, package.json "file:x" and "link:x".
fn local_links(file: &str, text: &str) -> Vec<String> {
    let name = name_of(file);
    let mut out = Vec::new();
    for line in text.lines().map(str::trim).filter(|l| !l.starts_with('#') && !l.starts_with("//")) {
        match name {
            "go.mod" => out.extend(
                line.split_once("=>").map(|(_, r)| r.trim().to_string()).filter(|r| r.starts_with("./") || r.starts_with("../")),
            ),
            _ => out.extend(
                line.split('"').filter_map(|v| v.strip_prefix("file:").or_else(|| v.strip_prefix("link:"))).map(str::to_string),
            ),
        }
    }
    out
}

fn cross_project(c: &Ctx) -> Out {
    let mut missed = Vec::new();
    let mut findings = Vec::new();
    let mut links = Vec::new();
    let mut left = crate::noise::LeftOut::default();
    for repo in c.repos() {
        let root = Path::new(&repo);
        let Some(files) = git(root, &["ls-files", "-z", "--", "*Cargo.toml", "*go.mod", "*package.json"]) else {
            missed.push(format!("the files of {} were not listed", name_of(&repo)));
            continue;
        };
        for file in files.split('\0').filter(|f| ["Cargo.toml", "go.mod", "package.json"].contains(&name_of(f))) {
            let at = root.join(file);
            let Ok(text) = fs::read_to_string(&at) else { continue };
            let named = if name_of(file) == "Cargo.toml" {
                crate::cargolinks::missing(&at, &text, &mut left)
            } else {
                let folder = at.parent().unwrap_or(root);
                local_links(file, &text).into_iter().map(|to| (to.clone(), folder.join(&to).exists())).collect()
            };
            for (to, there) in named {
                if !there {
                    let what = format!("{file} needs {to}, which is not there");
                    findings.push(finding("missing-dependency", 1, name_of(&repo), &what, &format!("{repo}/{file} {to}")));
                }
                links.push(format!("{{\"from\":{},\"to\":{},\"there\":{there}}}", js(&format!("{repo}/{file}")), js(&to)));
            }
        }
    }
    Out { findings, ..Out::done(format!("{{\"left_out\":{},\"links\":[{}]}}", left.json(), links.join(","))) }.missed(&missed)
}

fn reconciliation(c: &Ctx) -> Out {
    let mut findings = Vec::new();
    let mut unclear = Vec::new();
    for r in c.data(7).get("requirements").arr() {
        let at = format!("{}:{}", r.get("source").s(), r.get("line").num().unwrap_or(0.0));
        let found: BTreeSet<&str> = r.get("found").arr().iter().map(Json::s).collect();
        let absent: Vec<&str> = r.get("refs").arr().iter().map(Json::s).filter(|x| !found.contains(x)).collect();
        let (rule, priority, why) = match (r.get("status").s(), *r.get("claimed_done") == Json::Bool(true)) {
            ("Not started", true) => ("claimed-but-absent", 1, "is ticked as done, but the code it names was not found"),
            ("Partially implemented", true) => ("claimed-but-absent", 1, "is ticked as done, but a part of the code it names was not found"),
            ("Not started", false) => ("not-started", 2, "names code that was not found"),
            ("Partially implemented", false) => ("part-done", 2, "names code of which a part was not found"),
            ("Unable to verify", false) => {
                unclear.push(js(r.get("id").s()));
                continue;
            }
            _ => continue,
        };
        let what = format!("\"{}\" {why}: {}", r.get("requirement").s(), absent.join(", "));
        findings.push(finding(rule, priority, name_of(r.get("source").s()), &what, &at));
    }
    Out { findings, ..Out::done(format!("{{\"needs_a_person\":[{}]}}", unclear.join(","))) }
}

fn verification(c: &Ctx) -> Out {
    if c.scope.offline {
        let reason = "--offline: the results of the checks on GitHub were not read; no test was run here".to_string();
        return Out { status: "unavailable", reason, ..Out::done("{\"commits\":[]}".into()) };
    }
    let mut missed = Vec::new();
    let mut findings = Vec::new();
    let on_github: Vec<(String, String)> = c.data(5).get("repositories").arr().iter()
        .map(|r| (r.get("repo").s().to_string(), r.get("github").s().to_string())).collect();
    let rows = each(&on_github, |(repo, slug)| {
        let head = git(Path::new(repo), &["rev-parse", "HEAD"])?.trim().to_string();
        if slug.is_empty() {
            return Some((head, Err("is not on GitHub".to_string())));
        }
        let ask = format!("repos/{slug}/commits/{head}/check-runs?per_page=100");
        let show = ".check_runs[]|[.name,.status,(.conclusion//\"\")]|@tsv";
        Some((head, recon::gh(&["api", "--paginate", &ask, "--jq", show])))
    });
    let mut shown = Vec::new();
    for ((repo, _), row) in on_github.iter().zip(rows) {
        let name = name_of(repo);
        let Some((head, said)) = row else {
            missed.push(format!("{name} has no commit"));
            continue;
        };
        let checks = match said {
            Ok(text) => text.lines().map(|l| l.split('\t').map(str::to_string).collect::<Vec<_>>()).filter(|f| f.len() == 3).collect::<Vec<_>>(),
            Err(why) => {
                missed.push(format!("no check result for the current commit of {name}: {why}"));
                continue;
            }
        };
        let bad = ["failure", "timed_out", "cancelled", "action_required", "startup_failure"];
        let failed: Vec<&str> = checks.iter().filter(|f| bad.contains(&f[2].as_str())).map(|f| f[0].as_str()).collect();
        let running = checks.iter().filter(|f| f[1] != "completed").count();
        let passed = checks.iter().filter(|f| f[2] == "success").count();
        let at = format!("{repo} {head}");
        if !failed.is_empty() {
            findings.push(finding("failed-check", 1, name, &format!("checks failed for the current commit: {}", failed.join(", ")), &at));
        } else if checks.is_empty() {
            findings.push(finding("no-check", 2, name, "no check was run for the current commit", &at));
        }
        let state = if !failed.is_empty() { "failed" } else if running > 0 { "running" } else if passed > 0 { "passed" } else { "none" };
        shown.push(format!(
            "{{\"path\":{},\"commit\":{},\"state\":\"{state}\",\"passed\":{passed},\"failed\":{},\"running\":{running},\"covers\":\"this commit only, not files changed after it\"}}",
            js(repo), js(&head), failed.len()
        ));
    }
    Out { findings, ..Out::done(format!("{{\"tests_run_here\":false,\"commits\":[{}]}}", shown.join(","))) }.missed(&missed)
}

fn resolve(c: &Ctx) -> Out {
    // A branch whose pull request was merged keeps its own commits when the merge made new ones.
    let mut merged = BTreeMap::new();
    for r in c.data(5).get("repositories").arr() {
        for b in r.get("branches").arr() {
            if b.get("pr").s().ends_with("MERGED") || b.get("grade").s() == "MERGED" {
                merged.insert(format!("{} {} {}", r.get("repo").s(), b.get("branch").s(), b.get("sha").s()), ());
            }
        }
    }
    // Findings the audited folder accepts, each with a written reason: left out, counted and named, never unseen.
    let accept = crate::noise::accepted(&fs::read_to_string(c.scope.path.join(crate::noise::ACCEPT)).unwrap_or_default());
    let mut left = crate::noise::LeftOut::default();
    let mut all: BTreeMap<(u8, String, String, String), Json> = BTreeMap::new();
    for f in c.before.iter().flat_map(|stage| stage.get("findings").arr()) {
        if let Some(why) = crate::noise::accepted_why(&accept, f.get("id").s()) {
            left.add(&format!("it was accepted in {} ({why})", crate::noise::ACCEPT), f.get("id").s());
            continue;
        }
        let mut f = f.clone();
        if f.get("rule").s() == "unpublished" && merged.contains_key(f.get("evidence").s()) {
            if let Json::Obj(cells) = &mut f {
                for (k, v) in cells {
                    match k.as_str() {
                        "rule" => *v = Json::Str("merged-branch".into()),
                        "priority" => *v = Json::Num(3.0),
                        "what" => *v = Json::Str(format!("{}, but its pull request was merged: look for later commits", v.s())),
                        _ => {}
                    }
                }
            }
        }
        let cell = |k: &str| f.get(k).s().to_string();
        all.insert((f.get("priority").num().unwrap_or(9.0) as u8, cell("rule"), cell("project"), cell("id")), f);
    }
    Out::done(format!("{{\"model_calls\":0,\"left_out\":{},\"findings\":{}}}", left.json(), list(all.values(), Json::dump)))
}

fn write_report(c: &Ctx) -> Out {
    match report::write_all(c.dir, c.before, &write) {
        Ok(files) => Out::done(format!("{{\"files\":{}}}", list(&files, |(name, digest)| format!("{{\"name\":{},\"sha256\":{}}}", js(name), js(digest))))),
        Err(e) => Out { status: "unavailable", reason: e, ..Out::done("{}".into()) },
    }
}

const WORK: [fn(&Ctx) -> Out; 14] = [
    initialize, inventory, repositories, local_git, remote_git, chronology, requirements, review, fieldkit, cross_project,
    reconciliation, verification, resolve, write_report,
];

// ---------- running them ----------

pub fn run_id(s: &Scope) -> String {
    // As they are written in the run, so that Windows paths with / and with \ are the same run.
    let paths = |all: &[PathBuf]| all.iter().map(|p| disp(p)).collect::<Vec<_>>();
    let text = format!(
        "{}\n{:?}\n{:?}\n{}\n{}\n{}", disp(&s.path), paths(&s.repos), paths(&s.repos_under), s.since, s.offline, s.max_depth
    );
    // A run with a review tool is another run; without one the ID is as before.
    let text = s.review_tool.as_ref().map_or(text.clone(), |t| format!("{text}\n{}", disp(t)));
    format!("A-{}", &sha256(text.as_bytes())[..10])
}

pub fn runs_dir() -> PathBuf {
    deps::state_dir().join("runs")
}

fn stage_file(dir: &Path, stage: usize) -> PathBuf {
    dir.join("stages").join(format!("{stage:02}-{}.json", STAGES[stage - 1]))
}

fn digest_of(stage: &Json) -> String {
    let cells = ["status", "reason", "data", "findings"].map(|k| stage.get(k).dump());
    sha256(cells.join("\n").as_bytes())
}

/// A stage's file, when it is whole: one that was changed or cut is done again.
fn read_stage(dir: &Path, stage: usize) -> Option<Json> {
    let j = parse(&fs::read_to_string(stage_file(dir, stage)).ok()?).ok()?;
    (j.get("digest").s() == digest_of(&j)).then_some(j)
}

pub fn read_run(dir: &Path) -> Vec<Json> {
    (1..=STAGES.len()).map_while(|n| read_stage(dir, n)).collect()
}

pub struct Ran {
    pub stages: Vec<Json>,
    pub reused: Vec<usize>,
}

/// `last`: stop after this stage (a test stops a run in the middle with it).
pub fn execute(dir: &Path, scope: &Scope, mode: Mode, last: usize) -> Result<Ran, String> {
    fs::create_dir_all(dir.join("stages")).map_err(|e| format!("cannot write {}: {e}", disp(dir)))?;
    // The system lets go of the lock when the program ends, also when it was killed.
    let lock = fs::File::create(dir.join("lock")).map_err(|e| format!("cannot write {}: {e}", disp(dir)))?;
    if matches!(lock.try_lock(), Err(fs::TryLockError::WouldBlock)) {
        return Err("this audit is already running in another window".into());
    }
    let mut ran = Ran { stages: Vec::new(), reused: Vec::new() };
    let mut chain = sha256(format!("{}\n{}", env!("CARGO_PKG_VERSION"), run_id(scope)).as_bytes());
    let mut times = Vec::new();
    for n in 1..=last {
        let name = STAGES[n - 1];
        let kept = read_stage(dir, n).filter(|old| {
            let whole = old.get("status").s() == "done" || !LIVE.contains(&n);
            mode != Mode::Fresh && n < 14 && n > 1 && (mode == Mode::Resume || !LIVE.contains(&n)) && whole && old.get("input").s() == chain
        });
        let started = Instant::now();
        let stage = match kept {
            Some(old) => {
                ran.reused.push(n);
                old
            }
            None => {
                eprintln!("{n:>2}/14 {name}");
                let out = WORK[n - 1](&Ctx { scope, dir, before: &ran.stages });
                let text = format!(
                    "{{\"stage\":{n},\"name\":{},\"input\":{},\"status\":{},\"reason\":{},\"data\":{},\"findings\":[{}]}}",
                    js(name), js(&chain), js(out.status), js(&out.reason), out.data, out.findings.join(",")
                );
                let mut made = parse(&text).map_err(|e| format!("stage {name} made a broken record: {e}"))?;
                let digest = digest_of(&made);
                if let Json::Obj(cells) = &mut made {
                    cells.push(("digest".into(), Json::Str(digest)));
                }
                write(&stage_file(dir, n), &made.dump())?;
                made
            }
        };
        times.push(format!("{{\"stage\":{},\"ms\":{},\"used_again\":{}}}", js(name), started.elapsed().as_millis(), ran.reused.contains(&n)));
        chain = sha256(format!("{chain}\n{}", stage.get("digest").s()).as_bytes());
        ran.stages.push(stage);
    }
    // Times are of this computer and this run, so they are not a part of what the proof covers.
    write(&dir.join("performance.json"), &format!("{{\"model_calls\":0,\"stages\":[{}]}}\n", times.join(",")))?;
    Ok(ran)
}

/// The scope a run was started with.
pub fn scope_of(dir: &Path) -> Option<Scope> {
    let first = read_stage(dir, 1)?;
    let d = first.get("data");
    let paths = |k: &str| d.get(k).arr().iter().map(|p| PathBuf::from(p.s())).collect();
    Some(Scope {
        path: PathBuf::from(d.get("path").str()?),
        repos: paths("repos"),
        repos_under: paths("repos_under"),
        since: d.get("since").s().into(),
        start: d.get("start").num()? as u64,
        offline: *d.get("offline") == Json::Bool(true),
        max_depth: d.get("max_depth").num()? as usize,
        review_tool: d.get("review_tool").str().map(PathBuf::from),
    })
}

/// The folder of a run, by its ID or the first characters of it, or by its path.
pub fn find_run(id: &str) -> Result<PathBuf, (u8, String)> {
    let direct = PathBuf::from(id);
    if direct.join("stages").is_dir() {
        return Ok(direct);
    }
    let mut hits = all_runs();
    hits.retain(|p| p.file_name().is_some_and(|n| n.to_string_lossy().starts_with(id)));
    match hits.len() {
        1 => Ok(hits.remove(0)),
        0 => Err((1, format!("no run {id}. NEXT: gorilla-audit status"))),
        _ => Err((2, format!("{id} is the start of more than one run. NEXT: gorilla-audit status"))),
    }
}

pub fn all_runs() -> Vec<PathBuf> {
    let mut runs: Vec<_> = fs::read_dir(runs_dir()).into_iter().flatten().flatten().map(|e| e.path()).collect();
    runs.retain(|p| p.join("stages").is_dir());
    runs.sort();
    runs
}

pub fn priority(finding: &Json) -> usize {
    (finding.get("priority").num().unwrap_or(3.0) as usize).min(3)
}

pub fn count(findings: &[Json]) -> [usize; 4] {
    let mut counts = [0; 4];
    findings.iter().for_each(|f| counts[priority(f)] += 1);
    counts
}

/// What the run says as a whole: (how it stands, what it covers, how many findings by priority, exit code).
pub fn outcome(stages: &[Json]) -> (&'static str, &'static str, [usize; 4], u8) {
    let complete = stages.len() == STAGES.len();
    let whole = complete && stages.iter().all(|s| ["done", "not-applicable"].contains(&s.get("status").s()));
    let counts = count(stages.get(12).map_or(&[], |s| s.at("data.findings").arr()));
    let clean = whole && counts.iter().sum::<usize>() == 0;
    (if complete { "completed" } else { "stopped" }, if whole { "full" } else { "partial" }, counts, if clean { 0 } else { 3 })
}

fn now() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map_or(0, |d| d.as_secs())
}

/// The real name of a path: links followed, and no short Windows name (RUNNER~1). The end of it may not be there yet.
fn real(path: &Path) -> std::io::Result<PathBuf> {
    let mut whole = std::path::absolute(path)?;
    if !whole.exists() {
        // Linux and Mac keep ".." here, and a folder that is not there cannot be followed back.
        whole = whole.components().fold(PathBuf::new(), |mut so_far, part| {
            if part == std::path::Component::ParentDir {
                so_far.pop();
            } else {
                so_far.push(part);
            }
            so_far
        });
    }
    for there in whole.ancestors() {
        let Ok(found) = fs::canonicalize(there) else { continue };
        // Windows writes \\?\ before a full path, and Git does not take it.
        let text = found.to_string_lossy();
        let found = text.strip_prefix(r"\\?\").filter(|r| !r.starts_with("UNC")).map_or(found.clone(), PathBuf::from);
        return Ok(whole.strip_prefix(there).ok().filter(|end| !end.as_os_str().is_empty()).map_or(found.clone(), |end| found.join(end)));
    }
    Ok(whole)
}

/// `audit PATH`: the scope from the options, checked.
pub fn scope(path: &Path, o: &crate::Opts) -> Result<Scope, (u8, String)> {
    let full = |p: &Path| match real(p) {
        Ok(found) if found.is_dir() => Ok(found),
        _ => Err((1, format!("not a directory: {}", disp(p)))),
    };
    let path = full(path)?;
    let start = window(&o.since, now()).ok_or((2, format!("--since {}: use days (7d) or a date (2026-11-22)", o.since)))?;
    Ok(Scope {
        path,
        repos: o.repos.iter().map(|r| full(r)).collect::<Result<_, _>>()?,
        repos_under: o.repos_under.iter().map(|r| full(r)).collect::<Result<_, _>>()?,
        since: o.since.clone(),
        start,
        offline: o.offline,
        max_depth: o.max_depth,
        review_tool: o.review_tool.as_ref().map(|t| match real(t) {
            Ok(found) if found.is_file() => Ok(found),
            _ => Err((1, format!("--review-tool {}: no such file", disp(t)))),
        }).transpose()?,
    })
}

/// Where a run is kept. A folder inside what is audited is refused: the audit would change it.
pub fn place(s: &Scope, out: Option<&Path>) -> Result<PathBuf, (u8, String)> {
    let Some(out) = out else { return Ok(runs_dir().join(run_id(s))) };
    let full = real(out).map_err(|e| (2, format!("--out {}: {e}", disp(out))))?;
    let inside = |root: &PathBuf| full.starts_with(root);
    if inside(&s.path) || s.repos.iter().any(inside) || s.repos_under.iter().any(inside) || repo_of(&full).is_some() {
        return Err((2, "--out is inside the audited folder or a repository: choose a folder somewhere else".into()));
    }
    Ok(full.join(run_id(s)))
}

// ---------- the commands ----------

fn id_of(dir: &Path) -> String {
    dir.file_name().map_or(String::new(), |x| x.to_string_lossy().into_owned())
}

/// What `audit`, `resume` and `status RUN` say.
fn tell(dir: &Path, stages: &[Json], reused: &[usize], json: bool) -> u8 {
    let (state, covers, n, exit) = outcome(stages);
    let id = id_of(dir);
    if json {
        let rows = list(stages, |s| {
            format!(
                "{{\"name\":{},\"status\":{},\"reason\":{},\"findings\":{}}}",
                js(s.get("name").s()), js(s.get("status").s()), js(s.get("reason").s()), s.get("findings").arr().len()
            )
        });
        println!(
            "{{\"schema\":\"gorilla-audit/1\",\"command\":\"audit\",\"run\":{},\"folder\":{},\"state\":{},\"covers\":{},\"llm_calls\":0,\"counts\":{{\"P0\":{},\"P1\":{},\"P2\":{},\"P3\":{}}},\"used_again\":{},\"stages\":{rows}}}",
            js(&id), js(&disp(dir)), js(state), js(covers), n[0], n[1], n[2], n[3], list(reused, |r| js(STAGES[r - 1]))
        );
        return exit;
    }
    println!("AUDIT {id}  {state}, {} of 14 stages, AI models used: none", stages.len());
    if state == "stopped" {
        println!("NEXT: gorilla-audit resume {id}");
        return exit;
    }
    println!("FOUND  {} urgent, {} not finished, {} to look at when there is time", n[0] + n[1], n[2], n[3]);
    let findings = stages[12].at("data.findings").arr();
    for f in findings.iter().filter(|f| priority(f) < 2).take(10) {
        println!("  P{}  {}: {}\n      {}", priority(f), f.get("project").s(), f.get("what").s(), f.get("evidence").s());
    }
    if n[0] + n[1] > 10 {
        println!("  and {} more urgent ones in the report", n[0] + n[1] - 10);
    }
    let missed = report::missed(stages);
    if !missed.is_empty() {
        println!("NOT CHECKED");
        missed.iter().for_each(|m| println!("  {m}"));
    }
    println!("REPORT  {}", disp(&dir.join("audit-human.md")));
    println!("NEXT: gorilla-audit report {id}");
    exit
}

/// The run that was asked for, or the one that was worked on last.
fn chosen(id: Option<&String>) -> Result<PathBuf, (u8, String)> {
    if let Some(id) = id {
        return find_run(id);
    }
    let changed = |p: &PathBuf| fs::metadata(p.join("performance.json")).or(fs::metadata(p.join("stages"))).and_then(|m| m.modified()).ok();
    all_runs().into_iter().max_by_key(changed).ok_or((1, "no audit was made here. NEXT: gorilla-audit audit PATH".into()))
}

fn runs_text(json: bool) {
    let runs = all_runs();
    let rows = runs.iter().map(|dir| {
        let stages = read_run(dir);
        let (state, _, n, _) = outcome(&stages);
        let path = stages.first().map_or("", |s| s.at("data.path").s()).to_string();
        (id_of(dir), state, stages.len(), n.iter().sum::<usize>(), path)
    });
    if json {
        let rows = list(rows, |(id, state, done, n, path)| {
            format!("{{\"run\":{},\"state\":{},\"stages\":{done},\"findings\":{n},\"path\":{}}}", js(&id), js(state), js(&path))
        });
        println!("{{\"schema\":\"gorilla-audit/1\",\"command\":\"status\",\"runs\":{rows}}}");
        return;
    }
    rows.for_each(|(id, state, done, n, path)| println!("{id}  {state:<9} {done:>2}/14  {n:>4} findings  {path}"));
    println!("NEXT: {}", if runs.is_empty() { "gorilla-audit audit PATH" } else { "gorilla-audit report RUN" });
}

pub fn command(cmd: &str, rest: &[String], o: &crate::Opts) -> Result<u8, (u8, String)> {
    let first = rest.iter().find(|r| *r != "dry-run");
    if cmd == "audit" {
        let path = first.ok_or((2, "audit needs PATH: the folder to audit".to_string()))?;
        let s = scope(Path::new(path), o)?;
        let dir = place(&s, o.out.as_deref())?;
        if rest.iter().any(|r| r == "dry-run") {
            println!("DRY RUN: nothing was read or written\nfolder  {}\nfrom    {}", disp(&s.path), day_of(s.start));
            println!("run     {}\nstages  {}\nGitHub  {}", disp(&dir), STAGES.join(", "), if s.offline { "no" } else { "read only" });
            return Ok(0);
        }
        let ran = execute(&dir, &s, if o.fresh { Mode::Fresh } else { Mode::Audit }, STAGES.len()).map_err(|e| (1, e))?;
        return Ok(tell(&dir, &ran.stages, &ran.reused, o.format_json));
    }
    if cmd == "status" && first.is_none() {
        runs_text(o.format_json);
        return Ok(0);
    }
    let dir = chosen(first)?;
    if cmd == "resume" {
        let s = scope_of(&dir).ok_or((1, "the start of this run cannot be read. NEXT: gorilla-audit audit PATH".to_string()))?;
        let ran = execute(&dir, &s, Mode::Resume, STAGES.len()).map_err(|e| (1, e))?;
        return Ok(tell(&dir, &ran.stages, &ran.reused, o.format_json));
    }
    let stages = read_run(&dir);
    if cmd == "status" {
        if !o.format_json {
            stages.iter().for_each(|s| println!("{:<15} {:<15} {}", s.get("name").s(), s.get("status").s(), s.get("reason").s()));
        }
        return Ok(tell(&dir, &stages, &[], o.format_json));
    }
    // `report` and `evidence` show only what the run itself wrote.
    let last = stages.get(13).ok_or((1, format!("this run is not finished. NEXT: gorilla-audit resume {}", disp(&dir))))?;
    let changed = report::changed(&dir, last);
    if !changed.is_empty() || last.get("status").s() != "done" {
        let what = format!("{} {}", last.get("reason").s(), changed.join(", "));
        return Err((1, format!("the report is not whole or was changed ({}). NEXT: gorilla-audit resume {}", what.trim(), disp(&dir))));
    }
    if cmd == "review" {
        return crate::gateway::command(&dir, stages[12].at("data.findings").arr(), o, rest.iter().any(|r| r == "dry-run"));
    }
    let exit = outcome(&stages).3;
    if cmd == "report" {
        if o.format_json {
            return Ok(tell(&dir, &stages, &[], true));
        }
        print!("{}", fs::read_to_string(dir.join("audit-human.md")).map_err(|e| (1, e.to_string()))?);
        println!("\nFILES  {}\nNEXT: gorilla-audit evidence {}", disp(&dir), id_of(&dir));
        return Ok(exit);
    }
    let wanted = |f: &&Json| o.finding.as_ref().is_none_or(|id| f.get("id").s().starts_with(id.as_str()));
    let rows: Vec<&Json> = stages[12].at("data.findings").arr().iter().filter(wanted).collect();
    if rows.is_empty() && o.finding.is_some() {
        return Err((1, "this run has no such finding".into()));
    }
    let limit = o.limit.unwrap_or(20);
    rows.iter().take(limit).for_each(|f| println!("{}", f.dump()));
    if rows.len() > limit {
        eprintln!("{limit} of {} shown. NEXT: --limit {}", rows.len(), rows.len());
    }
    Ok(exit)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn temp(name: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("ga-run-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    fn scope_at(path: &Path) -> Scope {
        Scope { path: path.into(), repos: vec![], repos_under: vec![], since: "2020-01-01".into(), start: parse_day("2020-01-01").unwrap(), offline: true, max_depth: 64, review_tool: None }
    }

    #[test]
    fn known_digests_and_dates() {
        assert_eq!(sha256(b""), "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
        assert_eq!(sha256(b"abc"), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
        assert_eq!(sha256(&[b'a'; 64]), "ffe054fe7ae0cb6dc65c3af9b61d5209f439851db43d0ba5997337df154668eb");
        for day in ["1970-01-01", "2000-02-29", "2026-12-07", "2100-03-01"] {
            assert_eq!(day_of(parse_day(day).unwrap()), day);
        }
        assert_eq!((parse_day("2026-02-30"), parse_day("2026-1-01"), parse_day("not a date")), (None, None, None));
        let noon = parse_day("2026-12-07").unwrap() + 43200;
        assert_eq!(day_of(window("7d", noon).unwrap()), "2026-11-30");
        assert_eq!((window("soon", noon), window("2026-11-22", noon)), (None, parse_day("2026-11-22")));
    }

    #[test]
    fn the_diff_is_read_by_line() {
        let token = format!("ghp_{}", "a".repeat(36));
        let mark = "<".repeat(7);
        let diff = format!("+++ b/src/x.rs\n@@ -1,0 +10,3 @@\n+let a = 1;\n+{mark} HEAD\n+// TODO later\n@@ -9 +40 @@\n-{token}\n+k = \"{token}\"\n+// FIXME\n");
        let seen = review_diff(&diff);
        let at: Vec<_> = seen.iter().map(|(rule, _, at, _)| (*rule, at.as_str())).collect();
        assert_eq!(at, [("conflict-marker", "src/x.rs:11"), ("possible-secret", "src/x.rs:40"), ("left-to-do", "src/x.rs:12")]);
        assert!(seen.iter().all(|s| !s.3.contains(&token)) && seen[2].3.ends_with(": 2"));
    }

    #[test]
    fn manifests_and_documents_name_other_places() {
        assert_eq!(crate::cargolinks::links("[dependencies]\nx = { path = \"../x\" }\n# y = { path = \"../y\" }\n[lib]\npath=\"src/l.rs\"").into_iter().map(|l| l.to).collect::<Vec<_>>(), ["../x", "src/l.rs"]);
        assert_eq!(local_links("go.mod", "replace a => ../b\nreplace c => d v1.0.0"), ["../b"]);
        assert_eq!(local_links("package.json", "\"z\": \"file:../z\", \"w\": \"^1.0.0\""), ["../z"]);
        let mut out = BTreeSet::new();
        paths_in("see `C:\\work\\a.md`, (/opt/work/b) and http://x/opt/c.", &mut out);
        assert_eq!(out.into_iter().collect::<Vec<_>>(), ["/opt/work/b", "C:\\work\\a.md"]);
        assert_eq!(dated("- 2019-01-02 old, 2026-12-01 new", 0), parse_day("2019-01-02"));
        assert_eq!(dated("1.20é2026", 0), None);
    }

    #[test]
    fn a_stopped_run_continues_and_the_same_input_gives_the_same_proof() {
        let root = temp("work");
        let state = temp("state");
        fs::write(root.join("plan.md"), "# Plan 2026-12-01\n- [x] wrote `no_such_function_here` already\n- [ ] make everything nicer for people\n").unwrap();
        let s = scope_at(&root);
        let with = |repo: &str| run_id(&Scope { repos: vec![repo.into()], repos_under: vec![repo.into()], ..s.clone() });
        assert_eq!(with("C:\\work\\a"), with("C:/work/a"));
        let first = execute(&state, &s, Mode::Audit, 6).unwrap();
        assert_eq!((first.stages.len(), outcome(&first.stages).0), (6, "stopped"));
        let rest = execute(&state, &scope_of(&state).unwrap(), Mode::Resume, 14).unwrap();
        assert_eq!(rest.reused, [2, 3, 4, 6]);                      // not GitHub, which was not read the first time
        let (how, covers, counts, exit) = outcome(&rest.stages);
        assert_eq!((how, covers, counts, exit), ("completed", "partial", [0, 1, 0, 0], 3));
        let proof = fs::read_to_string(state.join("proof.json")).unwrap();
        // A file that was changed by hand is not used again, and the answer is the same as before.
        let seven = stage_file(&state, 7);
        fs::write(&seven, fs::read_to_string(&seven).unwrap().replace("Not started", "Fine, sir!!")).unwrap();
        let again = execute(&state, &s, Mode::Resume, 14).unwrap();
        assert!(!again.reused.contains(&7) && again.reused.contains(&8));
        assert_eq!(fs::read_to_string(state.join("proof.json")).unwrap(), proof);
        let fresh = execute(&state, &s, Mode::Fresh, 14).unwrap();
        assert!(fresh.reused.is_empty());
        assert_eq!(fs::read_to_string(state.join("proof.json")).unwrap(), proof);
        assert_eq!(fs::read_dir(&root).unwrap().count(), 1);        // nothing was written in the folder
        fs::write(root.join("plan.md"), "nothing to do here\n").unwrap();
        let changed = execute(&state, &s, Mode::Audit, 14).unwrap();
        assert!(changed.reused.is_empty() && outcome(&changed.stages).2 == [0; 4]);
        fs::remove_dir_all(root).unwrap();
        fs::remove_dir_all(state).unwrap();
    }

    #[test]
    fn the_report_never_goes_into_what_is_audited() {
        let root = real(&temp("inside")).unwrap();
        let s = scope_at(&root);
        assert_eq!(real(&root.join("a/../not/there")).unwrap().parent(), Some(root.join("not").as_path()));
        assert_eq!(place(&s, Some(&root.join("reports"))).unwrap_err().0, 2);
        fs::create_dir_all(root.join("other/.git")).unwrap();
        let s = scope_at(&root.join("elsewhere"));
        assert_eq!(place(&s, Some(&root.join("other/reports"))).unwrap_err().0, 2);
        assert!(place(&s, Some(&root.join("reports"))).unwrap().ends_with(run_id(&s)));
        fs::remove_dir_all(root).unwrap();
    }
}

#[cfg(test)]
mod noise_tests {
    use super::*;

    #[test]
    fn status_lists_new_changed_and_renamed_files() {
        let got = status_files(" M a.rs\0?? state/x.log\0R  new.rs\0old.rs\0A  b c.rs\0");
        let want = [(false, "a.rs"), (true, "state/x.log"), (false, "new.rs"), (false, "b c.rs")];
        assert_eq!(got, want.map(|(n, p)| (n, p.to_string())));
    }

    #[test]
    fn a_change_that_main_has_is_told_from_one_it_does_not() {
        let root = std::env::temp_dir().join(format!("ga-cherry-{}", std::process::id()));
        fs::create_dir_all(&root).unwrap();
        let run = |args: &[&str]| {
            let mut all = vec!["-c", "user.name=t", "-c", "user.email=t", "-c", "commit.gpgsign=false"];
            all.extend(args);
            git(&root, &all).unwrap_or_else(|| panic!("git {args:?}"))
        };
        let commit = |file: &str, message: &str| {
            fs::write(root.join(file), file).unwrap();
            run(&["add", file]);
            run(&["commit", "-qm", message]);
        };
        run(&["init", "-q"]);
        run(&["checkout", "-qb", "trunk"]);
        commit("a", "a");
        run(&["checkout", "-qb", "there"]);
        commit("b", "b");
        run(&["checkout", "-qb", "missing", "trunk"]);
        commit("c", "c");
        run(&["checkout", "-q", "trunk"]);
        commit("d", "d");
        run(&["cherry-pick", "there"]);
        assert!(in_main(&root, "trunk", "there"));
        assert!(!in_main(&root, "trunk", "missing"));
        assert!(!in_main(&root, "no-such-branch", "there"));
    }
}
