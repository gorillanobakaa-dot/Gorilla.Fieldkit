//! Child process helper: never allocate a Windows console window or conhost for piped tools.

#[cfg(any(windows, test))]
use std::env;
use std::ffi::OsStr;
#[cfg(windows)]
use std::os::windows::process::CommandExt;
#[cfg(any(windows, test))]
use std::path::{Path, PathBuf};
use std::process::Command;

#[cfg(windows)]
const DETACHED_PROCESS: u32 = 0x0000_0008;
#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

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
fn resolve_on_path(program: &str, path_var: Option<&OsStr>) -> Option<PathBuf> {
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
fn is_scoop_shim(program: &str, path_var: Option<&OsStr>) -> bool {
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

pub(crate) fn command<S: AsRef<OsStr>>(program: S) -> Command {
    let mut cmd = Command::new(program.as_ref());
    #[cfg(windows)]
    {
        let prog = program.as_ref().to_string_lossy();
        cmd.creation_flags(if needs_console(&prog) {
            CREATE_NO_WINDOW
        } else {
            DETACHED_PROCESS
        });
    }
    cmd
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    #[test]
    fn shell_and_shim_detection() {
        #[cfg(windows)]
        {
            assert_eq!(DETACHED_PROCESS, 0x0000_0008);
            assert_eq!(CREATE_NO_WINDOW, 0x0800_0000);
        }
        assert!(!is_shell_or_script("git"));
        assert!(is_shell_or_script("powershell.exe"));
        assert!(is_shell_or_script("cmd.exe"));
        assert!(is_shell_or_script("tool.ps1"));

        let dir = env::temp_dir().join(format!("ga-proc-test-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        let exe = if cfg!(windows) { "gh.exe" } else { "gh" };
        fs::write(dir.join(exe), b"").unwrap();
        fs::write(dir.join("gh.shim"), b"path = gh").unwrap();
        assert!(is_scoop_shim("gh", Some(dir.as_os_str())));
        assert!(!is_scoop_shim("git", Some(dir.as_os_str())));
        let _ = fs::remove_dir_all(&dir);
    }
}
