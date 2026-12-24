//! triage: which files in a work folder are still needed, decided from Git evidence alone (no model).
//!
//! For every file under DIR it gathers facts against the given repositories and gives one verdict:
//!   RECYCLE  the work is already safe elsewhere: byte-identical to a committed file, a patch Git says is already
//!            applied, a second copy of another file here, or build output
//!   REVIEW   evidence is mixed: a patch that no longer applies either way, a document whose references are mostly
//!            present in the code (likely done; an owner check is cheap), a file that was committed once but differs now
//!   KEEP     work not found in any repository: a patch that still applies forward, a document whose references are
//!            mostly absent, anything with no evidence
//! It writes nothing in DIR or the repositories. `--plan FILE` writes the RECYCLE list, one path per line, for
//! `fieldkit size recycle` (recycle bin, journal, undo); this binary never deletes.

use std::collections::{HashMap, BTreeMap, BTreeSet};
use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::Stdio;

use crate::{disp, git, js, proc, SKIP_DIRS};

const DOC_EXT: &[&str] = &["md", "txt", "rst"];
const PATCH_EXT: &[&str] = &["patch", "diff"];
const BUILD_EXT: &[&str] = &["tlog", "obj", "pdb", "ilk", "idb", "pch", "ipch", "iobj", "ipdb", "lastbuildstate", "exp"];
pub(crate) const BUILD_DIRS: &[&str] = &["Debug", "Release", "x64", "x86", "obj", "bin", "build", "dist", "out"];
const CODE_EXT: &[&str] = &[
    "rs", "ts", "tsx", "js", "mjs", "go", "py", "ps1", "sh", "c", "h", "cpp", "hpp", "cs", "yaml", "yml", "json", "toml",
    "md", "lua", "java", "kt", "swift", "cmd", "bat",
];

pub struct Item {
    pub path: PathBuf,
    pub bytes: u64,
    pub verdict: &'static str,
    pub reason: String,
}

fn ext_of(p: &Path) -> String {
    p.extension().map(|e| e.to_string_lossy().to_lowercase()).unwrap_or_default()
}

fn list_files(root: &Path, out: &mut Vec<(PathBuf, u64)>) {
    let Ok(rd) = fs::read_dir(root) else { return };
    let mut ents: Vec<_> = rd.flatten().collect();
    ents.sort_by_key(|e| e.file_name());
    for e in ents {
        let Ok(t) = e.file_type() else { continue };
        let p = e.path();
        if t.is_symlink() {
            continue;
        }
        if t.is_dir() {
            if !SKIP_DIRS.contains(&e.file_name().to_string_lossy().as_ref()) {
                list_files(&p, out);
            }
        } else if t.is_file() {
            out.push((p, e.metadata().map(|m| m.len()).unwrap_or(0)));
        }
    }
}

/// Git blob ids of every file, two ways (raw bytes, and CRLF normalised to LF) so a Windows copy of a committed
/// file still matches.
fn blob_ids(files: &[PathBuf], crlf: bool) -> Vec<String> {
    let mut c = proc::command("git");
    if crlf {
        c.args(["-c", "core.autocrlf=true", "-c", "core.safecrlf=false", "hash-object", "--stdin-paths"]);
    } else {
        c.args(["hash-object", "--no-filters", "--stdin-paths"]);
    }
    c.stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::null());
    let Ok(mut ch) = c.spawn() else { return vec![String::new(); files.len()] };
    let input: String = files.iter().map(|f| format!("{}\n", f.display())).collect();
    let mut stdin = ch.stdin.take().unwrap();
    let w = std::thread::spawn(move || {
        let _ = stdin.write_all(input.as_bytes());
    });
    let out = ch.wait_with_output().map(|o| String::from_utf8_lossy(&o.stdout).to_string()).unwrap_or_default();
    let _ = w.join();
    let v: Vec<String> = out.lines().map(str::to_string).collect();
    if v.len() == files.len() {
        v
    } else {
        vec![String::new(); files.len()]
    }
}

pub(crate) struct RepoIndex {
    pub(crate) path: PathBuf,
    head_blobs: BTreeMap<String, String>, // blob -> path at HEAD
    names: BTreeSet<String>,              // every path and basename at HEAD, lowercase
}

pub(crate) fn index_repo(repo: &Path) -> Option<RepoIndex> {
    let tree = git(repo, &["ls-tree", "-r", "HEAD"])?;
    let mut head_blobs = BTreeMap::new();
    let mut names = BTreeSet::new();
    for line in tree.lines() {
        let Some((meta, path)) = line.split_once('\t') else { continue };
        let parts: Vec<&str> = meta.split_whitespace().collect();
        if parts.len() == 3 && parts[1] == "blob" {
            head_blobs.entry(parts[2].to_string()).or_insert_with(|| path.to_string());
            names.insert(path.to_lowercase());
            if let Some(b) = path.rsplit('/').next() {
                names.insert(b.to_lowercase());
            }
        }
    }
    Some(RepoIndex { path: repo.to_path_buf(), head_blobs, names })
}

/// Which of the blob ids exist anywhere in the repository's object store (committed at some point, any branch).
fn in_history(repo: &Path, ids: &BTreeSet<String>) -> BTreeSet<String> {
    let mut c = proc::command("git");
    c.arg("-C").arg(repo).args(["cat-file", "--batch-check"]);
    c.env("GIT_OPTIONAL_LOCKS", "0").stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::null());
    let Ok(mut ch) = c.spawn() else { return BTreeSet::new() };
    let input: String = ids.iter().map(|i| format!("{}\n", i)).collect();
    let mut stdin = ch.stdin.take().unwrap();
    let w = std::thread::spawn(move || {
        let _ = stdin.write_all(input.as_bytes());
    });
    let out = ch.wait_with_output().map(|o| String::from_utf8_lossy(&o.stdout).to_string()).unwrap_or_default();
    let _ = w.join();
    out.lines().filter(|l| l.contains(" blob ")).filter_map(|l| l.split_whitespace().next().map(str::to_string)).collect()
}

fn apply_check(repo: &Path, patch: &Path, reverse: bool) -> bool {
    let abs = fs::canonicalize(patch).unwrap_or_else(|_| patch.to_path_buf());
    let mut a: Vec<&str> = vec!["apply", "--check", "--ignore-whitespace"];
    if reverse {
        a.push("--reverse");
    }
    let s = abs.to_string_lossy().trim_start_matches(r"\\?\").to_string();
    a.push(&s);
    git(repo, &a).is_some()
}

/// Paths a patch touches (`+++ b/...`), to pick the repositories worth trying.
fn patch_targets(text: &str) -> Vec<String> {
    text.lines()
        .filter_map(|l| l.strip_prefix("+++ b/").or_else(|| l.strip_prefix("--- a/")))
        .map(|p| p.trim().to_lowercase())
        .collect::<BTreeSet<_>>()
        .into_iter()
        .collect()
}

/// References a document makes to code: `backticked` spans and path-like words with a code extension.
pub fn doc_refs(text: &str) -> BTreeSet<String> {
    let mut out = BTreeSet::new();
    let mut parts = text.split('`');
    parts.next();
    for (i, span) in parts.enumerate() {
        if i % 2 == 0 {
            let s = span.trim();
            if s.len() >= 4 && s.len() <= 80 && !s.contains(char::is_whitespace) && !s.contains('\n') {
                out.insert(s.trim_matches(|c| c == '(' || c == ')' || c == ',').to_string());
            }
        }
    }
    for w in text.split(|c: char| c.is_whitespace() || "()[]<>\"',;:`*".contains(c)) {
        let w = w.trim_matches('.');
        if let Some((stem, ext)) = w.rsplit_once('.') {
            if stem.len() >= 3 && CODE_EXT.contains(&ext.to_lowercase().as_str()) && !w.starts_with("http") {
                out.insert(w.to_string());
            }
        }
    }
    out.retain(|r| r.chars().any(|c| c.is_ascii_alphabetic()) && !r.starts_with('-'));
    out
}

/// Which references each repository has: as a file or folder name at HEAD, else (5 characters or more) as text in a
/// file. Names are matched in one pass over each repository's names, and each file content is searched once.
pub(crate) fn refs_by_repo(repos: &[RepoIndex], refs: &BTreeSet<String>) -> Vec<BTreeSet<String>> {
    let mut paths: HashMap<String, Vec<&String>> = HashMap::new(); // the reference as a path or the end of one
    let mut bases: Vec<(String, &String)> = Vec::new();
    for r in refs {
        let low = r.to_lowercase().replace('\\', "/");
        bases.push((low.rsplit('/').next().unwrap_or(&low).to_string(), r));
        paths.entry(low).or_default().push(r);
    }
    let texts: Vec<&str> = refs.iter().filter(|r| r.len() >= 5).map(String::as_str).collect();
    let mut search = crate::textfind::Search::new(&texts);
    repos.iter().map(|ri| {
        let mut found: BTreeSet<String> = bases.iter().filter(|(b, _)| ri.names.contains(b)).map(|(_, r)| (*r).clone()).collect();
        for name in &ri.names {
            let starts = std::iter::once(0).chain(name.match_indices('/').map(|(at, _)| at + 1));
            for from in starts {
                let tail = &name[from..];
                let folders = tail.match_indices('/').map(|(at, _)| &tail[..=at]); // `cmd/` names a folder
                for key in std::iter::once(tail).chain(folders) {
                    if let Some(hit) = paths.get(key) {
                        found.extend(hit.iter().map(|r| (*r).clone()));
                    }
                }
            }
        }
        if texts.iter().any(|text| !found.contains(*text)) {
            if let Some(seen) = search.in_head(&ri.path) {
                found.extend(seen.into_iter().map(|n| texts[n].to_string()));
            }
        }
        found
    }).collect()
}

/// The references that any of the repositories has.
pub(crate) fn refs_present(repos: &[RepoIndex], refs: &BTreeSet<String>) -> BTreeSet<String> {
    refs_by_repo(repos, refs).into_iter().flatten().collect()
}

pub fn triage(dir: &Path, repo_paths: &[PathBuf]) -> (Vec<Item>, Vec<String>) {
    let mut notes = Vec::new();
    let repos: Vec<RepoIndex> = repo_paths
        .iter()
        .filter_map(|p| {
            let r = index_repo(p);
            if r.is_none() {
                notes.push(format!("not a readable repository (no HEAD): {}", disp(p)));
            }
            r
        })
        .collect();
    let mut files = Vec::new();
    list_files(dir, &mut files);
    let paths: Vec<PathBuf> = files.iter().map(|f| f.0.clone()).collect();
    let raw = blob_ids(&paths, false);
    let lf = blob_ids(&paths, true);
    let all_ids: BTreeSet<String> = raw.iter().chain(lf.iter()).filter(|s| !s.is_empty()).cloned().collect();
    let history: Vec<BTreeSet<String>> = repos.iter().map(|r| in_history(&r.path, &all_ids)).collect();
    // One reference lookup for every document at once (one pass per repository, not one per document).
    let doc_refs_of: Vec<BTreeSet<String>> = files
        .iter()
        .map(|(p, _)| if DOC_EXT.contains(&ext_of(p).as_str()) { doc_refs(&fs::read_to_string(p).unwrap_or_default()) } else { BTreeSet::new() })
        .collect();
    let all_refs: BTreeSet<String> = doc_refs_of.iter().filter(|r| r.len() >= 3).flatten().cloned().collect();
    let found_all = if all_refs.is_empty() { BTreeSet::new() } else { refs_present(&repos, &all_refs) };
    // Git checkouts inside the folder: their files are judged as a checkout (gorilla-audit status), never one by one,
    // so a recycle plan can never hollow out a working tree.
    let norm = |p: &Path| p.to_string_lossy().replace('\\', "/").trim_end_matches('/').to_lowercase();
    let dir_n = norm(dir);
    let nested: Vec<String> = repos.iter().map(|r| norm(&r.path)).filter(|r| r.starts_with(&format!("{}/", dir_n))).collect();
    let mut first_copy: BTreeMap<String, PathBuf> = BTreeMap::new();
    let mut items = Vec::new();
    for (i, (p, bytes)) in files.iter().enumerate() {
        let ids = [raw[i].as_str(), lf[i].as_str()];
        let ext = ext_of(p);
        let rel = p.strip_prefix(dir).unwrap_or(p);
        let in_build_dir = rel.components().any(|c| BUILD_DIRS.contains(&c.as_os_str().to_string_lossy().as_ref()));
        let (verdict, reason): (&'static str, String) = 'v: {
            let pn = norm(p);
            if let Some(root) = nested.iter().find(|r| pn.starts_with(&format!("{}/", r))) {
                break 'v ("KEEP", format!("inside the git checkout {} (judge it as a whole: gorilla-audit status)", root));
            }
            if *bytes == 0 {
                break 'v ("REVIEW", "empty file".into());
            }
            if !raw[i].is_empty() {
                if let Some(orig) = first_copy.get(&raw[i]) {
                    break 'v ("RECYCLE", format!("duplicate of {}", disp(orig.strip_prefix(dir).unwrap_or(orig))));
                }
                first_copy.insert(raw[i].clone(), p.clone());
            }
            for r in &repos {
                for id in ids {
                    if let Some(at) = r.head_blobs.get(id) {
                        break 'v ("RECYCLE", format!("identical to {} at HEAD of {}", at, disp(&r.path)));
                    }
                }
            }
            if BUILD_EXT.contains(&ext.as_str()) || (in_build_dir && ["exe", "dll", "lib", "res", "ico", "bmp"].contains(&ext.as_str())) {
                break 'v ("RECYCLE", "build output (rebuildable)".into());
            }
            if PATCH_EXT.contains(&ext.as_str()) {
                let text = fs::read_to_string(p).unwrap_or_default();
                let targets = patch_targets(&text);
                let cands: Vec<&RepoIndex> = repos
                    .iter()
                    .filter(|r| targets.iter().any(|t| r.names.contains(t)))
                    .collect();
                if cands.is_empty() {
                    break 'v ("KEEP", format!("patch: none of its {} target files exist in the given repositories", targets.len()));
                }
                for r in &cands {
                    if apply_check(&r.path, p, true) {
                        break 'v ("RECYCLE", format!("patch already applied at HEAD of {} (git apply --check --reverse)", disp(&r.path)));
                    }
                }
                for r in &cands {
                    if apply_check(&r.path, p, false) {
                        break 'v ("KEEP", format!("patch NOT applied: still applies cleanly to {}", disp(&r.path)));
                    }
                }
                break 'v ("REVIEW", format!("patch applies neither way in {}: partly applied or the code moved on", cands.iter().map(|r| disp(&r.path)).collect::<Vec<_>>().join(", ")));
            }
            if repos.iter().zip(&history).any(|(_, h)| ids.iter().any(|id| h.contains(*id))) {
                break 'v ("REVIEW", "this exact content was committed once but is not at HEAD now (changed or removed since)".into());
            }
            if DOC_EXT.contains(&ext.as_str()) {
                let refs = &doc_refs_of[i];
                if refs.len() < 3 {
                    break 'v ("KEEP", format!("document: {} code references, too few to judge", refs.len()));
                }
                let found: BTreeSet<String> = refs.iter().filter(|r| found_all.contains(*r)).cloned().collect();
                let pct = found.len() * 100 / refs.len();
                let missing: Vec<&String> = refs.iter().filter(|r| !found.contains(*r)).take(4).collect();
                let tail = if missing.is_empty() { String::new() } else { format!("; missing e.g. {}", missing.iter().map(|m| m.as_str()).collect::<Vec<_>>().join(", ")) };
                if pct >= 80 {
                    break 'v ("REVIEW", format!("document: {}% of {} code references exist (likely done){}", pct, refs.len(), tail));
                }
                break 'v ("KEEP", format!("document: only {}% of {} code references exist (work outstanding){}", pct, refs.len(), tail));
            }
            ("KEEP", "no evidence in the given repositories".into())
        };
        items.push(Item { path: p.clone(), bytes: *bytes, verdict, reason });
    }
    (items, notes)
}

pub fn item_json(it: &Item, dir: &Path) -> String {
    format!(
        "{{\"path\":{},\"bytes\":{},\"verdict\":{},\"reason\":{}}}",
        js(&disp(it.path.strip_prefix(dir).unwrap_or(&it.path))),
        it.bytes,
        js(it.verdict),
        js(&it.reason)
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn doc_refs_finds_code_spans_and_paths() {
        let r = doc_refs("Fix `session_persist` in src/permission/index.ts and see `a b` and http://x.ts plus notes.");
        assert!(r.contains("session_persist"));
        assert!(r.contains("src/permission/index.ts"));
        assert!(!r.contains("a b"));
        assert!(!r.iter().any(|x| x.starts_with("http")));
    }
    #[test]
    fn patch_targets_lists_files() {
        let t = patch_targets("--- a/src/x.rs\n+++ b/src/x.rs\n@@\n");
        assert_eq!(t, vec!["src/x.rs".to_string()]);
    }
}

#[cfg(test)]
mod search_tests {
    use super::*;

    #[test]
    fn each_repository_gets_its_own_answer_from_one_search() {
        let root = std::env::temp_dir().join(format!("ga-search-{}", std::process::id()));
        let make = |name: &str, files: &[(&str, &str)]| {
            let repo = root.join(name);
            fs::create_dir_all(repo.join("cmd")).unwrap();
            for (file, text) in files {
                fs::write(repo.join(file), text).unwrap();
            }
            let run = |args: &[&str]| {
                let mut all = vec!["-c", "user.name=t", "-c", "user.email=t", "-c", "commit.gpgsign=false"];
                all.extend(args);
                git(&repo, &all).unwrap_or_else(|| panic!("git {args:?}"))
            };
            run(&["init", "-q"]);
            run(&["add", "."]);
            run(&["commit", "-qm", "x"]);
            index_repo(&repo).unwrap()
        };
        let one = make("one", &[("cmd/main.go", "shared_name")]);
        let two = make("two", &[("copy.txt", "shared_name"), ("only.txt", "second_only")]);
        let refs: BTreeSet<String> = ["shared_name", "second_only", "cmd/", "cmd/main.go", "main.go", "nowhere_at_all"].map(String::from).into();
        let got = refs_by_repo(&[one, two], &refs);
        let want = |names: &[&str]| names.iter().map(|s| s.to_string()).collect::<BTreeSet<_>>();
        assert_eq!(got[0], want(&["shared_name", "cmd/", "cmd/main.go", "main.go"]));
        assert_eq!(got[1], want(&["shared_name", "second_only"]));
        let _ = fs::remove_dir_all(&root);
    }
}
