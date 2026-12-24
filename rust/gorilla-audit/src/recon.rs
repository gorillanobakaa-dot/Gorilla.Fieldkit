//! recon: the three checks triage could not make, still with no model.
//!
//!   remote   every local branch against GitHub as it is now (`git ls-remote`, not the tracking refs) and against
//!            the pull requests (`gh pr list`): SAME, LOCAL-ONLY, LOCAL-AHEAD, REMOTE-AHEAD, DIVERGED, REMOTE-UNFETCHED,
//!            plus remote-only branches, stashes and worktrees. Network reads only; nothing is fetched or written.
//!   quality  per branch that is not on the default branch: CI result of its pull request, unfinished markers in
//!            commit subjects (WIP, "not proven", "not verified"...), added TODO/FIXME/todo!() lines, whether tests
//!            were touched. Grade GOOD / RISKY / UNFINISHED / UNKNOWN from those facts only.
//!   matrix   requirements pulled from plans and briefs (checkbox items, must/should lines, numbered items under
//!            requirement or acceptance headings), each checked against the code by the references it names.
//!            Status uses the brief's own words: Implemented but unverified, Partially implemented, Not started,
//!            Unable to verify. "Completed and verified" is never given: a reference in code is not a test result.

use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Stdio;

use crate::proc;
use crate::triage::{doc_refs, index_repo, refs_by_repo};
use crate::{disp, git, js};

// ---------- remote + quality ----------

pub struct Branch {
    pub name: String,
    pub sha: String,
    pub date: String,
    pub subject: String,
    pub state: String,
    pub pr: String,
    pub ci: String,
    pub grade: String,
    pub why: String,
}

pub struct RepoRemote {
    pub repo: PathBuf,
    pub slug: String,
    pub default: String,
    pub branches: Vec<Branch>,
    pub remote_only: Vec<String>,
    pub stashes: usize,
    pub worktrees: Vec<String>,
    pub notes: Vec<String>,
}

pub(crate) fn slug_of(url: &str) -> Option<String> {
    let u = url.trim().trim_end_matches(".git");
    let tail = u.split_once("github.com").map(|x| x.1)?;
    let s = tail.trim_start_matches([':', '/']).to_string();
    (s.matches('/').count() == 1).then_some(s)
}

pub(crate) fn gh(args: &[&str]) -> Result<String, String> {
    let out = proc::command("gh")
        .args(args)
        .stdin(Stdio::null())
        .env("GH_PROMPT_DISABLED", "1")
        .env("GH_NO_UPDATE_NOTIFIER", "1")
        .output()
        .map_err(|e| format!("gh not runnable: {e}"))?;
    if out.status.success() {
        Ok(String::from_utf8_lossy(&out.stdout).to_string())
    } else {
        let err = String::from_utf8_lossy(&out.stderr);
        Err(err.lines().last().unwrap_or("gh failed").trim().to_string())
    }
}

pub(crate) struct Pr {
    pub(crate) number: String,
    pub(crate) state: String,
    pub(crate) head: String,
    pub(crate) oid: String,
    pub(crate) checks: String,
}

/// All pull requests (cheap: no checks), then the check rollup for the newest ones only. Asking GitHub for
/// the rollup of hundreds of pull requests in one GraphQL query ends in HTTP 504.
pub(crate) fn prs(slug: &str, notes: &mut Vec<String>) -> Result<Vec<Pr>, String> {
    let tpl = "{{range .}}{{.number}}\t{{.state}}\t{{.headRefName}}\t{{.headRefOid}}\n{{end}}";
    let out = gh(&["pr", "list", "-R", slug, "--state", "all", "--limit", "1000", "--json",
        "number,state,headRefName,headRefOid", "--template", tpl])?;
    let mut list: Vec<Pr> = out.lines().filter_map(|l| {
        let f: Vec<&str> = l.split('\t').collect();
        (f.len() >= 4).then(|| Pr { number: f[0].into(), state: f[1].into(), head: f[2].into(), oid: f[3].into(), checks: String::new() })
    }).collect();
    let tpl = "{{range .}}{{.number}}\t{{range .statusCheckRollup}}{{.conclusion}}{{.state}},{{end}}\n{{end}}";
    let mut got = false;
    for limit in ["60", "20"] {
        if let Ok(out) = gh(&["pr", "list", "-R", slug, "--state", "all", "--limit", limit, "--json",
            "number,statusCheckRollup", "--template", tpl]) {
            for l in out.lines() {
                if let Some((n, c)) = l.split_once('\t') {
                    if let Some(p) = list.iter_mut().find(|p| p.number == n) { p.checks = c.to_string(); }
                }
            }
            if list.len() > limit.parse().unwrap_or(0) {
                notes.push(format!("CI read for the {limit} newest pull requests only; older ones show CI none"));
            }
            got = true;
            break;
        }
    }
    if !got { notes.push("CI check rollup NOT read (GitHub refused every size)".into()); }
    Ok(list)
}

fn ci_of(checks: &str) -> &'static str {
    // every check ends with ','; an empty entry is a run with no conclusion yet
    let body = checks.strip_suffix(',').unwrap_or(checks);
    let c: Vec<&str> = if body.is_empty() { Vec::new() } else { body.split(',').collect() };
    if c.is_empty() {
        "none"
    } else if c.iter().all(|s| ["SUCCESS", "NEUTRAL", "SKIPPED"].contains(s)) {
        "green"
    } else if c.iter().all(|s| ["SUCCESS", "NEUTRAL", "SKIPPED", "PENDING", "IN_PROGRESS", "QUEUED", "EXPECTED", ""].contains(s)) {
        "pending"
    } else {
        "red" // a word nobody listed is a failure until somebody lists it
    }
}

const MARKERS: &[&str] = &["wip", "work in progress", "not proven", "not verified", "not registered", "draft", "fixup!",
    "todo", "unfinished", "half", "temporary", "hack"];

fn is_ancestor(repo: &Path, a: &str, b: &str) -> bool {
    git(repo, &["merge-base", "--is-ancestor", a, b]).is_some()
}

fn has_object(repo: &Path, sha: &str) -> bool {
    git(repo, &["cat-file", "-e", &format!("{}^{{commit}}", sha)]).is_some()
}

/// Quality facts for one branch against the default branch's remote commit (or local default when unfetched).
fn grade(repo: &Path, sha: &str, base: &str, ci: &str) -> (String, String) {
    let Some(mb) = git(repo, &["merge-base", base, sha]).map(|s| s.trim().to_string()) else {
        return ("UNKNOWN".into(), "no merge base with the default branch".into());
    };
    let range = format!("{}..{}", mb, sha);
    let subjects = git(repo, &["log", "--format=%s", &range]).unwrap_or_default().to_lowercase();
    let commits = subjects.lines().count();
    let marks: BTreeSet<&str> = MARKERS.iter().copied().filter(|m| subjects.contains(m)).collect();
    let names = git(repo, &["diff", "--name-only", &range]).unwrap_or_default();
    let files = names.lines().count();
    let tests = names.lines().filter(|n| { let l = n.to_lowercase(); l.contains("test") || l.contains("spec") }).count();
    let diff = git(repo, &["diff", "-U0", &range]).unwrap_or_default();
    let todos = diff.lines().filter(|l| l.starts_with('+') && !l.starts_with("+++"))
        .filter(|l| ["TODO", "FIXME", "XXX", "todo!(", "unimplemented!(", "NotImplemented"].iter().any(|m| l.contains(m))).count();
    let mut why = format!("{} commits, {} files, {} test files, {} TODO lines added, CI {}", commits, files, tests, todos, ci);
    if !marks.is_empty() {
        why.push_str(&format!(", markers: {}", marks.into_iter().collect::<Vec<_>>().join("/")));
    }
    let unfinished = ci == "red" || subjects.contains("wip") || subjects.contains("work in progress") || subjects.contains("not proven");
    let g = if commits == 0 {
        "MERGED"
    } else if unfinished {
        "UNFINISHED"
    } else if ci == "green" && tests > 0 && todos == 0 {
        "GOOD"
    } else if ci == "none" && tests == 0 {
        "UNKNOWN"
    } else {
        "RISKY"
    };
    (g.into(), why)
}

pub fn remote(repo: &Path, offline: bool) -> RepoRemote {
    let mut notes = Vec::new();
    let url = git(repo, &["remote", "get-url", "origin"]).unwrap_or_default();
    let slug = slug_of(&url).unwrap_or_default();
    let mut remote_heads: BTreeMap<String, String> = BTreeMap::new();
    let mut default = String::new();
    // A remote that answers with no branch was read; a remote that did not answer was not.
    let mut read = false;
    if offline || url.is_empty() {
        notes.push(if url.is_empty() { "no origin remote".into() } else { "offline: remote not read".into() });
    } else if let Some(out) = git(repo, &["ls-remote", "--symref", "origin", "HEAD", "refs/heads/*"]) {
        read = true;
        for l in out.lines() {
            if let Some(rest) = l.strip_prefix("ref: refs/heads/") {
                default = rest.split('\t').next().unwrap_or("").to_string();
            } else if let Some((sha, r)) = l.split_once('\t') {
                if let Some(b) = r.strip_prefix("refs/heads/") {
                    remote_heads.insert(b.to_string(), sha.to_string());
                }
            }
        }
    } else {
        notes.push("git ls-remote origin failed (network or auth); remote state NOT read".into());
    }
    if default.is_empty() {
        default = ["main", "master"].iter().find(|b| git(repo, &["rev-parse", "--verify", "-q", b]).is_some()).unwrap_or(&"main").to_string();
    }
    let base = remote_heads.get(&default).filter(|s| has_object(repo, s)).cloned().unwrap_or_else(|| default.clone());
    let pr_list = if slug.is_empty() || offline { None } else {
        match prs(&slug, &mut notes) { Ok(l) => Some(l), Err(e) => { notes.push(format!("gh pr list failed ({e}); pull requests NOT read")); None } }
    };
    let refs = git(repo, &["for-each-ref", "refs/heads", "--format=%(refname:short)\t%(objectname)\t%(committerdate:short)\t%(subject)"]).unwrap_or_default();
    let mut branches = Vec::new();
    let mut local_names = BTreeSet::new();
    for l in refs.lines() {
        let f: Vec<&str> = l.splitn(4, '\t').collect();
        if f.len() < 4 {
            continue;
        }
        let (name, sha) = (f[0].to_string(), f[1].to_string());
        local_names.insert(name.clone());
        let state = match remote_heads.get(&name) {
            _ if !read => "REMOTE-NOT-READ".to_string(),
            None => "LOCAL-ONLY".into(),
            Some(r) if *r == sha => "SAME".into(),
            Some(r) if !has_object(repo, r) => "REMOTE-UNFETCHED".into(),
            Some(r) if is_ancestor(repo, r, &sha) => "LOCAL-AHEAD".into(),
            Some(r) if is_ancestor(repo, &sha, r) => "REMOTE-AHEAD".into(),
            Some(_) => "DIVERGED".into(),
        };
        let pr = pr_list.as_ref().and_then(|v| v.iter().find(|p| p.head == name || p.oid == sha));
        let ci = pr.map(|p| ci_of(&p.checks)).unwrap_or("none");
        let (g, why) = if name == default { ("DEFAULT".into(), String::new()) } else { grade(repo, &sha, &base, ci) };
        branches.push(Branch {
            name, sha, date: f[2].into(), subject: f[3].into(), state,
            pr: pr.map(|p| format!("#{} {}", p.number, p.state)).unwrap_or_default(), ci: ci.into(), grade: g, why,
        });
    }
    let remote_only = remote_heads.keys().filter(|b| !local_names.contains(*b)).cloned().collect();
    let stashes = git(repo, &["stash", "list"]).map(|s| s.lines().count()).unwrap_or(0);
    let worktrees = git(repo, &["worktree", "list", "--porcelain"]).unwrap_or_default().lines()
        .filter_map(|l| l.strip_prefix("worktree ").map(str::to_string)).skip(1).collect();
    RepoRemote { repo: repo.to_path_buf(), slug, default, branches, remote_only, stashes, worktrees, notes }
}

pub fn remote_json(r: &RepoRemote) -> String {
    let b: Vec<String> = r.branches.iter().map(|b| format!(
        "{{\"branch\":{},\"sha\":{},\"date\":{},\"subject\":{},\"state\":{},\"pr\":{},\"ci\":{},\"grade\":{},\"why\":{}}}",
        js(&b.name), js(&b.sha), js(&b.date), js(&b.subject), js(&b.state), js(&b.pr), js(&b.ci), js(&b.grade), js(&b.why))).collect();
    format!("{{\"repo\":{},\"github\":{},\"default\":{},\"stashes\":{},\"worktrees\":[{}],\"remote_only\":[{}],\"notes\":[{}],\"branches\":[{}]}}",
        js(&disp(&r.repo)), js(&r.slug), js(&r.default), r.stashes,
        r.worktrees.iter().map(|w| js(w)).collect::<Vec<_>>().join(","),
        r.remote_only.iter().map(|w| js(w)).collect::<Vec<_>>().join(","),
        r.notes.iter().map(|w| js(w)).collect::<Vec<_>>().join(","), b.join(","))
}

// ---------- requirements matrix ----------

pub struct Req {
    pub id: String,
    pub source: String,
    pub line: usize,
    pub text: String,
    pub claimed_done: bool,
    pub refs: Vec<String>,
    pub found: Vec<String>,
    pub where_: Vec<String>,
    pub status: &'static str,
}

const REQ_WORDS: &[&str] = &[" must ", " should ", " shall ", " needs to ", " has to ", " required", " implement", " add ", " support "];
const REQ_HEADINGS: &[&str] = &["requirement", "acceptance", "criteria", "goal", "objective", "deliverable", "scope", "todo",
    "next step", "remaining", "plan", "tasks", "cerin", "de făcut"];

/// Requirement lines in one document: checkbox items anywhere; bullets and numbered items that say must/should/
/// implement, or that sit under a requirements-like heading.
pub fn extract(text: &str) -> Vec<(usize, String, bool)> {
    let mut out = Vec::new();
    let mut under = false;
    for (n, raw) in text.lines().enumerate() {
        let l = raw.trim();
        if l.starts_with('#') {
            let h = l.to_lowercase();
            under = REQ_HEADINGS.iter().any(|w| h.contains(w));
            continue;
        }
        let body = l.trim_start_matches(['-', '*', '+']).trim_start();
        let bullet = body.len() < l.len();
        let numbered = l.split_once(['.', ')']).map(|(a, _)| !a.is_empty() && a.len() <= 3 && a.chars().all(|c| c.is_ascii_digit())).unwrap_or(false);
        let (item, done) = if let Some(r) = body.strip_prefix("[ ]") {
            (Some(r.trim()), false)
        } else if let Some(r) = body.strip_prefix("[x]").or_else(|| body.strip_prefix("[X]")) {
            (Some(r.trim()), true)
        } else if bullet || numbered {
            let t = if numbered { l.split_once(['.', ')']).map(|x| x.1).unwrap_or(l).trim() } else { body };
            let low = format!(" {} ", t.to_lowercase());
            (if under || REQ_WORDS.iter().any(|w| low.contains(w)) { Some(t) } else { None }, false)
        } else {
            (None, false)
        };
        if let Some(t) = item {
            if t.len() >= 12 {
                out.push((n + 1, t.chars().take(240).collect(), done));
            }
        }
    }
    out
}

fn docs_under(p: &Path, out: &mut Vec<PathBuf>) {
    if p.is_file() {
        out.push(p.to_path_buf());
        return;
    }
    let Ok(rd) = fs::read_dir(p) else { return };
    let mut v: Vec<PathBuf> = rd.flatten().map(|e| e.path()).collect();
    v.sort();
    for e in v {
        let name = e.file_name().map(|n| n.to_string_lossy().to_string()).unwrap_or_default();
        if e.is_dir() {
            if !crate::SKIP_DIRS.contains(&name.as_str()) && !e.join(".git").exists() {
                docs_under(&e, out);
            }
        } else if matches!(e.extension().and_then(|x| x.to_str()).map(|x| x.to_lowercase()).as_deref(), Some("md" | "txt")) {
            out.push(e);
        }
    }
}

/// `base`: the folder that is audited; a document is judged by its path from there.
pub fn matrix(sources: &[PathBuf], base: Option<&Path>, repo_paths: &[PathBuf]) -> (Vec<Req>, Vec<String>) {
    let mut notes = Vec::new();
    let repos: Vec<_> = repo_paths.iter().filter_map(|r| index_repo(r).or_else(|| { notes.push(format!("not a git repository: {}", disp(r))); None })).collect();
    let mut docs = Vec::new();
    for s in sources {
        docs_under(s, &mut docs);
    }
    let mut reqs = Vec::new();
    let mut all = BTreeSet::new();
    for d in &docs {
        let seen = base.and_then(|b| d.strip_prefix(b).ok());
        let seen = seen.or_else(|| sources.iter().find_map(|s| d.strip_prefix(s).ok().filter(|r| !r.as_os_str().is_empty())));
        if let Some(why) = crate::noise::not_a_plan(&disp(seen.unwrap_or(d))) {
            notes.push(format!("left out\t{why}\t{}", disp(d)));
            continue;
        }
        let Ok(bytes) = fs::read(d) else { continue };
        let text = String::from_utf8_lossy(&bytes);
        let lines: Vec<&str> = text.lines().collect();
        for (line, t, done) in extract(&text) {
            let named = doc_refs(&t);
            let mut refs: Vec<String> = named.iter().filter_map(|r| crate::noise::code_ref(r)).collect();
            // Such a line keeps its row, with nothing to look for.
            let why = if !named.is_empty() && refs.is_empty() {
                Some("it names only a commit ID or a wildcard")
            } else if !refs.is_empty() && !crate::noise::asks(lines.get(line - 1).copied().unwrap_or("")) {
                Some("the line names code but asks for nothing")
            } else {
                None
            };
            if let Some(why) = why {
                notes.push(format!("left out\t{why}\t{}:{line}", disp(d)));
                refs.clear();
            }
            all.extend(refs.iter().cloned());
            reqs.push(Req { id: String::new(), source: disp(d), line, text: t, claimed_done: done, refs, found: vec![], where_: vec![], status: "" });
        }
    }
    let names = repos.iter().map(|ri| ri.path.file_name().map(|n| n.to_string_lossy().to_string()).unwrap_or_default());
    let per_repo: Vec<(String, BTreeSet<String>)> = names.zip(refs_by_repo(&repos, &all)).collect();
    for (i, r) in reqs.iter_mut().enumerate() {
        r.id = format!("R{:04}", i + 1);
        for (name, found) in &per_repo {
            let hit: Vec<&String> = r.refs.iter().filter(|x| found.contains(*x)).collect();
            if !hit.is_empty() {
                r.where_.push(name.clone());
            }
            for h in hit {
                if !r.found.contains(h) {
                    r.found.push(h.clone());
                }
            }
        }
        r.status = if r.refs.is_empty() {
            "Unable to verify"
        } else if r.found.len() == r.refs.len() {
            "Implemented but unverified"
        } else if r.found.is_empty() {
            "Not started"
        } else {
            "Partially implemented"
        };
    }
    notes.push(format!("{} documents, {} requirement lines, {} distinct code references", docs.len(), reqs.len(), all.len()));
    (reqs, notes)
}

pub fn req_json(r: &Req) -> String {
    let arr = |v: &[String]| v.iter().map(|x| js(x)).collect::<Vec<_>>().join(",");
    format!("{{\"id\":{},\"source\":{},\"line\":{},\"requirement\":{},\"claimed_done\":{},\"status\":{},\"refs\":[{}],\"found\":[{}],\"repos\":[{}]}}",
        js(&r.id), js(&r.source), r.line, js(&r.text), r.claimed_done, js(r.status), arr(&r.refs), arr(&r.found), arr(&r.where_))
}

/// Markdown table, one row per requirement, the brief's matrix columns that evidence can fill.
pub fn req_markdown(reqs: &[Req]) -> String {
    let cell = |s: &str| s.replace('|', "\\|").replace('\n', " ");
    let mut s = String::from("| ID | Source | Requirement | Status | Claimed done | Evidence (refs found / named) | Repos | Remaining |\n|---|---|---|---|---|---|---|---|\n");
    for r in reqs {
        let missing: Vec<&String> = r.refs.iter().filter(|x| !r.found.contains(x)).collect();
        let remaining = match r.status {
            "Unable to verify" => "owner check: names no code".to_string(),
            "Implemented but unverified" => "verify behaviour (test or run)".into(),
            _ => format!("missing: {}", missing.iter().map(|m| format!("`{}`", m)).collect::<Vec<_>>().join(", ")),
        };
        let src = Path::new(&r.source).file_name().map(|n| n.to_string_lossy().to_string()).unwrap_or_default();
        s.push_str(&format!("| {} | {}:{} | {} | {} | {} | {}/{} | {} | {} |\n", r.id, cell(&src), r.line, cell(&r.text), r.status,
            if r.claimed_done { "yes" } else { "" }, r.found.len(), r.refs.len(), r.where_.join(", "), cell(&remaining)));
    }
    s
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn extracts_checkboxes_and_must_lines() {
        let t = "# Notes\n- just a note here ok\n- [ ] add `foo_bar` to the router\n- [x] wrote `baz.rs` already\n- the tool must read `x.toml` files\n## Acceptance criteria\n1. output is sorted every time\n";
        let r = extract(t);
        assert_eq!(r.len(), 4, "{:?}", r);
        assert!(!r[0].2 && r[1].2);
        assert!(r[3].1.starts_with("output is sorted"));
    }

    #[test]
    fn ci_rollup() {
        assert_eq!(ci_of(""), "none");
        assert_eq!(ci_of("SUCCESS,SUCCESS,"), "green");
        assert_eq!(ci_of("SUCCESS,FAILURE,"), "red");
        assert_eq!(ci_of("SUCCESS,,"), "pending");
        assert_eq!(ci_of("SUCCESS,SKIPPED,NEUTRAL,"), "green");
        assert_eq!(ci_of("SUCCESS,STARTUP_FAILURE,"), "red");
        assert_eq!(ci_of("SUCCESS,,STALE,"), "red");
    }

    #[test]
    fn github_slug() {
        assert_eq!(slug_of("https://github.com/a/b.git").as_deref(), Some("a/b"));
        assert_eq!(slug_of("github.com:a/b.git").as_deref(), Some("a/b"));
        assert_eq!(slug_of("https://example.com/a/b"), None);
    }
}
