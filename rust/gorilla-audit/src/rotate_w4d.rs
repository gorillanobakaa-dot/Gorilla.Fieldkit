//! G17.29 wave 4, group 3: rotate title-of FILE | worktree-branch FOLDER | worktree-head FOLDER, each answering the same as
//! _title_from_transcript, _worktree_branch and _worktree_head in fieldkit/tokens/rotate.py. They read; they write nothing
//! (git is asked two read-only questions, with no network).

use crate::json;
use std::io::{Read, Seek, SeekFrom};
use std::process::Command;

pub const ROTATE_W4D_HELP: &str = "rotate title-of FILE | rotate worktree-branch FOLDER | rotate worktree-head FOLDER";
pub const VERBS: [&str; 3] = ["title-of", "worktree-branch", "worktree-head"];

fn find(hay: &[u8], needle: &[u8]) -> bool { hay.windows(needle.len()).any(|w| w == needle) }

/// The last custom-title line in the final 2 MB of a transcript, or "".
pub fn title_of(file: &str) -> String {
    let Ok(mut fh) = std::fs::File::open(file) else { return String::new() };
    let size = fh.metadata().map(|m| m.len()).unwrap_or(0);
    if fh.seek(SeekFrom::Start(size.saturating_sub(2_000_000))).is_err() { return String::new(); }
    let mut tail = Vec::new();
    if fh.read_to_end(&mut tail).is_err() { return String::new(); }
    for line in tail.split(|b| *b == b'\n' || *b == b'\r').rev() {
        if !find(line, b"\"custom-title\"") { continue; }
        if let Ok(j) = json::parse(String::from_utf8_lossy(line).trim()) {
            return j.get("customTitle").str().unwrap_or("").to_string();
        }
    }
    String::new()
}

fn git(folder: &str, args: &[&str]) -> Option<String> {
    if !std::path::Path::new(folder).is_dir() { return None; }
    let out = Command::new("git").arg("-C").arg(folder).args(args).output().ok()?;
    if !out.status.success() { return None; }
    Some(String::from_utf8_lossy(&out.stdout).trim().to_string())
}

pub fn worktree_branch(folder: &str) -> Option<String> {
    git(folder, &["symbolic-ref", "--short", "-q", "HEAD"]).filter(|s| !s.is_empty())
}

pub fn worktree_head(folder: &str) -> Option<String> {
    git(folder, &["rev-parse", "--verify", "HEAD"]).filter(|h| (h.len() == 40 || h.len() == 64) && h.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b)))
}

pub fn run(verb: &str, a: &[String]) -> Option<Result<u8, (u8, String)>> {
    if !VERBS.contains(&verb) { return None; }
    let arg = a.first().cloned().unwrap_or_default();
    Some(match verb {
        "title-of" => { println!("{}", title_of(&arg)); Ok(0) }
        v => {
            let r = if v == "worktree-branch" { worktree_branch(&arg) } else { worktree_head(&arg) };
            match r { Some(s) => { println!("{s}"); Ok(0) } None => { println!("none"); Ok(3) } }
        }
    })
}
