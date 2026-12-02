#[cfg(windows)]
use std::os::windows::process::CommandExt;
#[cfg(any(windows, test))]
use std::{env, path::PathBuf};
use std::{
    path::Path,
    process::{Command, Output, Stdio},
};

#[cfg(windows)]
const DETACHED_PROCESS: u32 = 0x0000_0008;
#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

pub type Result<T> = std::result::Result<T, String>;

#[cfg(any(windows, test))]
fn is_shell_or_script(program: &str) -> bool {
    let name = program
        .trim()
        .trim_matches('"')
        .rsplit(['/', '\\'])
        .next()
        .unwrap_or("")
        .to_ascii_lowercase();
    matches!(
        name.as_str(),
        "cmd" | "cmd.exe" | "powershell" | "powershell.exe" | "pwsh" | "pwsh.exe"
    ) || name.ends_with(".bat")
        || name.ends_with(".cmd")
        || name.ends_with(".ps1")
}

#[cfg(any(windows, test))]
fn resolve_on_path(program: &str, path_var: Option<&std::ffi::OsStr>) -> Option<PathBuf> {
    let trimmed = program.trim().trim_matches('"');
    if trimmed.is_empty() {
        return None;
    }
    let exts: &[&str] = if cfg!(windows) {
        &["", ".exe", ".cmd", ".bat"]
    } else {
        &[""]
    };
    let direct = Path::new(trimmed);
    if trimmed.contains('/') || trimmed.contains('\\') {
        if direct.is_file() {
            return Some(direct.to_path_buf());
        }
        for ext in exts.iter().skip(1) {
            let cand = PathBuf::from(format!("{trimmed}{ext}"));
            if cand.is_file() {
                return Some(cand);
            }
        }
        return None;
    }
    let path_var = path_var?;
    for dir in env::split_paths(path_var) {
        for ext in exts {
            let cand = dir.join(format!("{trimmed}{ext}"));
            if cand.is_file() {
                return Some(cand);
            }
        }
    }
    None
}

#[cfg(any(windows, test))]
fn is_scoop_shim(program: &str, path_var: Option<&std::ffi::OsStr>) -> bool {
    let Some(exe) = resolve_on_path(program, path_var) else {
        return false;
    };
    exe.with_extension("shim").is_file()
}

#[cfg(windows)]
fn needs_console(program: &str) -> bool {
    is_shell_or_script(program)
        || is_scoop_shim(program, env::var_os("PATH").as_deref())
}

pub fn command(program: &str) -> Command {
    let mut cmd = Command::new(program);
    #[cfg(windows)]
    cmd.creation_flags(if needs_console(program) {
        CREATE_NO_WINDOW
    } else {
        DETACHED_PROCESS
    });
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
    use std::fs;

    #[test]
    fn flags_and_shell_detection() {
        #[cfg(windows)]
        {
            assert_eq!(DETACHED_PROCESS, 0x0000_0008);
            assert_eq!(CREATE_NO_WINDOW, 0x0800_0000);
        }
        assert!(!is_shell_or_script("git"));
        assert!(!is_shell_or_script(r"C:\Program Files\Git\cmd\git.exe"));
        assert!(is_shell_or_script("powershell.exe"));
        assert!(is_shell_or_script("pwsh"));
        assert!(is_shell_or_script(r"C:\Windows\System32\cmd.exe"));
        assert!(is_shell_or_script("tool.cmd"));
        assert!(is_shell_or_script("run.ps1"));
    }

    #[test]
    fn scoop_shim_is_detected() {
        let dir = env::temp_dir().join(format!("tidy-shim-test-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        let shim_exe = if cfg!(windows) { "tool.exe" } else { "tool" };
        let plain_exe = if cfg!(windows) { "plain.exe" } else { "plain" };
        fs::write(dir.join(shim_exe), b"").unwrap();
        fs::write(dir.join("tool.shim"), b"path = x").unwrap();
        fs::write(dir.join(plain_exe), b"").unwrap();
        let path_val = dir.as_os_str();
        assert!(is_scoop_shim("tool", Some(path_val)));
        assert!(!is_scoop_shim("plain", Some(path_val)));
        let _ = fs::remove_dir_all(&dir);
    }
}
