use std::{
    path::Path,
    process::{Command, Output},
};

pub type Result<T> = std::result::Result<T, String>;

pub fn invoke(dir: &Path, program: &str, args: &[&str]) -> Result<Output> {
    Command::new(program)
        .args(args)
        .current_dir(dir)
        .env("GIT_TERMINAL_PROMPT", "0")
        .env("GIT_OPTIONAL_LOCKS", "0")
        .output()
        .map_err(|e| format!("{program} {}: {e}", args.join(" ")))
}

pub fn read(dir: &Path, program: &str, args: &[&str]) -> Result<String> {
    let out = invoke(dir, program, args)?;
    if !out.status.success() {
        return Err(format!("{program} {}: exit {}", args.join(" "), out.status));
    }
    String::from_utf8(out.stdout)
        .map_err(|_| format!("non-UTF-8 output: {program} {}", args.join(" ")))
}

pub fn git(dir: &Path, args: &[&str]) -> Result<String> {
    read(dir, "git", args)
}

pub fn oid(value: &str) -> Result<String> {
    let s = value.trim();
    if matches!(s.len(), 40 | 64) && s.bytes().all(|c| c.is_ascii_hexdigit()) {
        Ok(s.to_owned())
    } else {
        Err("expected a full Git object ID".into())
    }
}

pub fn rev(dir: &Path, rev: &str) -> Result<String> {
    oid(&git(
        dir,
        &["rev-parse", "--verify", "--end-of-options", rev],
    )?)
}
