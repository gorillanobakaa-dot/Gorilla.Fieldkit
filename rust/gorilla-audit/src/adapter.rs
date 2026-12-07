//! The review adapter (proposal section 9, phase P4): an existing review toolkit looks at a copy of the files that
//! changed. Only source files are copied: no build file, manifest or tool configuration, so nothing of the audited
//! project can be started, and nothing is written in it. The toolkit is never given a model endpoint. What it says is
//! a candidate to look at, not a proof.

use std::fs;
use std::path::{Component, Path, PathBuf};
use std::process::Stdio;

use crate::json::parse;
use crate::{git, proc};

const SOURCE: &[&str] = &["py", "rs", "go", "c", "h", "cc", "cpp", "hpp", "js", "jsx", "ts", "tsx", "java", "sh", "ps1", "css"];
/// Files that a language tool runs or reads as its configuration.
const NEVER: &[&str] = &["build.rs", "setup.py", "conftest.py"];
const MOST_FILES: usize = 500;
const MOST_BYTES: usize = 1024 * 1024;
const MOST_SEEN: usize = 200;

pub struct Seen {
    pub priority: u8,
    /// `file:line`, from the root of the repository.
    pub at: String,
    pub what: String,
}

#[derive(Default)]
pub struct Reviewed {
    pub seen: Vec<Seen>,
    pub files: usize,
    pub tools: usize,
    pub missed: Vec<String>,
}

/// Whether a changed path may go into the copy.
fn wanted(path: &str) -> bool {
    let plain = Path::new(path).components().all(|c| matches!(c, Component::Normal(_)));
    let name = path.rsplit('/').next().unwrap_or("");
    let hidden = path.split('/').any(|part| part.starts_with('.'));
    let config = name.contains(".config.") || NEVER.contains(&name);
    let source = name.rsplit_once('.').is_some_and(|(_, e)| SOURCE.contains(&e.to_lowercase().as_str()));
    plain && !path.contains(':') && !hidden && !config && source
}

fn copy_changed(repo: &Path, base: &str, copy: &Path, out: &mut Reviewed) -> Result<(), String> {
    let names = git(repo, &["-c", "core.quotepath=false", "diff", "--no-renames", "--name-only", "--diff-filter=d", base, "HEAD"])
        .ok_or("the changed files were not read")?;
    let all: Vec<&str> = names.lines().filter(|n| wanted(n)).collect();
    if all.len() > MOST_FILES {
        out.missed.push(format!("{} changed source files were not reviewed: only {MOST_FILES} are", all.len() - MOST_FILES));
    }
    for name in all.into_iter().take(MOST_FILES) {
        let Some(text) = git(repo, &["show", &format!("HEAD:{name}")]).filter(|t| t.len() <= MOST_BYTES) else {
            out.missed.push(format!("{name} was not reviewed: not read, or over 1 MB"));
            continue;
        };
        let to = copy.join(name);
        let folder = to.parent().ok_or("no folder")?;
        fs::create_dir_all(folder).and_then(|()| fs::write(&to, text)).map_err(|e| format!("cannot copy {name}: {e}"))?;
        out.files += 1;
    }
    Ok(())
}

/// The findings in the toolkit's answer for agents.
fn read_answer(text: &str, copy: &str, out: &mut Reviewed) -> bool {
    let Some(said) = text.find('{').and_then(|at| parse(&text[at..]).ok()) else { return false };
    if said.get("schema").s() != "code-review/agent/1" {
        return false;
    }
    out.tools = said.at("coverage.tools_completed").arr().len();
    // Errors first. Notes (`info`) are counted, not listed: in a pilot they were most of the findings.
    let all = said.get("findings").arr();
    let mut findings: Vec<_> = all.iter().filter(|f| f.get("severity").s() != "info").collect();
    findings.sort_by_key(|f| f.get("severity").s() != "error");
    if all.len() > findings.len() {
        out.missed.push(format!("{} notes (info) of the review tool are not listed", all.len() - findings.len()));
    }
    if findings.len() > MOST_SEEN {
        out.missed.push(format!("{} findings of the review tool are not listed", findings.len() - MOST_SEEN));
    }
    for f in findings.iter().take(MOST_SEEN) {
        let file = f.get("file").s().replace('\\', "/");
        let file = file.strip_prefix(copy).unwrap_or(&file).trim_start_matches('/').to_string();
        let line = f.get("line").num().map_or(String::new(), |n| format!(":{}", n as u64));
        out.seen.push(Seen {
            priority: if f.get("severity").s() == "error" { 2 } else { 3 },
            at: format!("{file}{line}"),
            what: format!("{} {}: {}", f.get("tool").s(), f.get("rule_id").s(), f.get("message").s()),
        });
    }
    true
}

pub fn review(tool: &Path, repo: &Path, base: &str, work: &Path) -> Reviewed {
    let mut out = Reviewed::default();
    let copy: PathBuf = work.join("copy");
    let _ = fs::remove_dir_all(work); // this run's own folder
    let result = (|| -> Result<(), String> {
        if !tool.is_file() {
            return Err("the review tool is not there".into());
        }
        fs::create_dir_all(&copy).map_err(|e| e.to_string())?;
        copy_changed(repo, base, &copy, &mut out)?;
        if out.files == 0 {
            return Ok(());
        }
        let mut run = proc::command(if cfg!(windows) { "python" } else { "python3" });
        run.arg(tool).arg(&copy).args(["--audience", "agent", "--skip-preflight", "--timeout", "120", "--results-dir"]);
        run.arg(work.join("results")).stdin(Stdio::null()).env("PYTHONUTF8", "1").env("PYTHONDONTWRITEBYTECODE", "1"); // an older copy of it crashes on Windows without UTF-8 mode
        let done = run.output().map_err(|e| format!("python did not start: {e}"))?;
        // What the tool said stays in the run's folder, so a failure can be read.
        let _ = fs::write(work.join("answer.json"), &done.stdout);
        let _ = fs::write(work.join("tool-log.txt"), &done.stderr);
        let copied = copy.to_string_lossy().replace('\\', "/");
        if !read_answer(&String::from_utf8_lossy(&done.stdout), &copied, &mut out) {
            return Err(format!("the review tool gave no answer (exit {:?})", done.status.code()));
        }
        if out.tools == 0 {
            out.missed.push("no analyser of the review tool completed".into());
        }
        Ok(())
    })();
    if let Err(why) = result {
        out.missed.push(why);
    }
    let _ = fs::remove_dir_all(&copy);
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_source_files_are_copied() {
        for path in ["a.py", "src/deep/b.rs"] {
            assert!(wanted(path), "{path}");
        }
        for path in ["build.rs", "x/setup.py", "Cargo.toml", "package.json", "Makefile", ".eslintrc.js", ".github/a.sh",
            "vite.config.ts", "../out.py", "/etc/x.py", "C:/x.py", "notes.md"] {
            assert!(!wanted(path), "{path}");
        }
    }

    #[test]
    fn the_answer_is_read_and_anything_else_is_not_a_review() {
        let mut out = Reviewed::default();
        let said = "noise\n{\"schema\":\"code-review/agent/1\",\"coverage\":{\"tools_completed\":[\"ruff\"]},\"findings\":[{\"tool\":\"ruff\",\"file\":\"C:/w/copy/a.py\",\"line\":3,\"severity\":\"error\",\"rule_id\":\"F821\",\"message\":\"undefined\"}]}";
        assert!(read_answer(said, "C:/w/copy", &mut out));
        assert_eq!((out.tools, out.seen[0].priority, out.seen[0].at.as_str()), (1, 2, "a.py:3"));
        let notes = said.replace("\"error\"", "\"info\"");
        let mut quiet = Reviewed::default();
        assert!(read_answer(&notes, "C:/w/copy", &mut quiet) && quiet.seen.is_empty() && quiet.missed.len() == 1);
        assert!(!read_answer("Traceback", "x", &mut Reviewed::default()));
        assert!(!read_answer("{\"findings\":[]}", "x", &mut Reviewed::default()));
    }
}
