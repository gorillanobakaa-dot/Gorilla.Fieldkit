#[cfg(windows)]
use std::os::windows::process::CommandExt;
use std::{
    path::Path,
    process::{Command, Output, Stdio},
};

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

/// The process that only holds the hidden console.
#[cfg(windows)]
mod holder {
    pub(super) fn command() -> std::process::Command {
        let mut cmd = std::process::Command::new("cmd.exe");
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(super::CREATE_NO_WINDOW);
        }
        cmd
    }
}

/// One console for this process and everything below it. A child of a process with no console gets a new one, which
/// Windows Terminal shows as a window: 410 of them on 2026-12-07, from the tools of a Python started with none.
/// Where there is none, a hidden one is made once (a `cmd` that ends when this process does) and shared.
pub(crate) fn shared_console() -> bool {
    #[cfg(windows)]
    {
        use std::process::{Child, Stdio};
        use std::sync::OnceLock;
        unsafe extern "system" {
            fn GetConsoleCP() -> u32;
            fn AttachConsole(process: u32) -> i32;
        }
        static HOLDER: OnceLock<Option<Child>> = OnceLock::new();
        // SAFETY: both calls take and return plain numbers.
        if unsafe { GetConsoleCP() } == 0 {
            HOLDER.get_or_init(|| {
                let mut holder = holder::command();
                holder.args(["/d", "/q", "/k"]).stdin(Stdio::piped()).stdout(Stdio::null()).stderr(Stdio::null());
                let child = holder.spawn().ok()?;
                for _ in 0..400 {
                    // SAFETY: as above.
                    if unsafe { AttachConsole(child.id()) } != 0 {
                        break;
                    }
                    std::thread::sleep(std::time::Duration::from_millis(5));
                }
                Some(child)
            });
        }
        // SAFETY: as above.
        unsafe { GetConsoleCP() != 0 }
    }
    #[cfg(not(windows))]
    true
}

pub type Result<T> = std::result::Result<T, String>;

pub fn command(program: &str) -> Command {
    let mut cmd = Command::new(program);
    // No flag: the child inherits our console. Without one, a hidden console of its own that its children inherit.
    #[cfg(windows)]
    cmd.creation_flags(if shared_console() { 0 } else { CREATE_NO_WINDOW });
    cmd
}

pub fn invoke(dir: &Path, program: &str, args: &[&str]) -> Result<Output> {
    command(program)
        .args(args)
        .current_dir(dir)
        .stdin(Stdio::null())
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_console_is_there_for_the_children() {
        assert!(shared_console());
        let mut child = command("git");
        child.arg("--version").stdout(Stdio::null());
        assert!(child.status().unwrap().success());
    }
}
