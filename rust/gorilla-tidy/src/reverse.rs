use crate::git::{command, invoke, Result};
use std::{
    env, fs,
    io::Write,
    path::{Path, PathBuf},
    process::Stdio,
    sync::atomic::{AtomicUsize, Ordering},
};

static SEQUENCE: AtomicUsize = AtomicUsize::new(0);
struct Scratch(PathBuf);
impl Drop for Scratch {
    fn drop(&mut self) {
        // Only files created by read-tree in this process's private temporary directory.
        let _ = fs::remove_file(self.0.join("index"));
        let _ = fs::remove_dir(&self.0);
    }
}

pub fn applies(dir: &Path, base: &str, tip: &str, release: &str) -> Result<bool> {
    let scratch = env::temp_dir().join(format!(
        "tidy-index-{}-{}",
        std::process::id(),
        SEQUENCE.fetch_add(1, Ordering::Relaxed)
    ));
    fs::create_dir(&scratch).map_err(|e| e.to_string())?;
    let scratch = Scratch(scratch);
    let index = scratch.0.join("index");
    let cmd = || {
        let mut c = command("git");
        c.current_dir(dir).env("GIT_INDEX_FILE", &index);
        c
    };
    if !cmd()
        .args(["read-tree", release])
        .stdin(Stdio::null())
        .output()
        .map_err(|e| e.to_string())?
        .status
        .success()
    {
        return Err("could not read release into private index".into());
    }
    let patch = invoke(
        dir,
        "git",
        &[
            "diff",
            "--binary",
            "--full-index",
            "--no-ext-diff",
            "--no-textconv",
            "--no-renames",
            base,
            tip,
        ],
    )?;
    if !patch.status.success() {
        return Err("could not read branch patch".into());
    }
    let mut check = cmd()
        .args([
            "apply",
            "--cached",
            "--reverse",
            "--check",
            "--whitespace=nowarn",
            "-",
        ])
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|e| e.to_string())?;
    let written = check
        .stdin
        .take()
        .ok_or("missing patch input")?
        .write_all(&patch.stdout);
    let status = check.wait().map_err(|e| e.to_string())?;
    if !status.success() {
        return Ok(false);
    }
    written.map_err(|e| e.to_string())?;
    Ok(true)
}
