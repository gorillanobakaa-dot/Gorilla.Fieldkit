#[cfg(windows)]
use std::os::windows::process::CommandExt;
use std::{
    path::Path,
    process::{Command, Output},
};

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

pub type Result<T> = std::result::Result<T, String>;

pub fn command(program: &str) -> Command {
    let mut cmd = Command::new(program);
    #[cfg(windows)]
    cmd.creation_flags(CREATE_NO_WINDOW);
    cmd
}

pub fn invoke(dir: &Path, program: &str, args: &[&str]) -> Result<Output> {
    command(program)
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
