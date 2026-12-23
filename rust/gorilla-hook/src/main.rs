//! gorilla-hook: the thin client of the resident hook server (fieldkit/hookd), in Rust. Same wire protocol as
//! fieldkit/hookd/client.py (HMAC proof both ways, the caller's environment, folder, stdin and process ids), so the
//! decision stays in ONE place: the Python hook the server runs. This binary only skips the start of Python (about
//! 20 ms with -S) on every tool call. It decides nothing; whatever goes wrong, it runs the Python client, which runs
//! the hook itself (fail closed, exactly as before).
//!
//!   gorilla-hook --python PYTHON --client CLIENT.PY MODULE ARGS...     (stdin: the hook call)
//!   gorilla-hook --knows                                              (the hooks this binary takes)
#![cfg_attr(windows, windows_subsystem = "windows")]

mod marshal;
mod sha256;
mod sys;

use std::ffi::{OsStr, OsString};
use std::io::{Read, Write};
use std::net::{Ipv4Addr, SocketAddr, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::Duration;

#[cfg(windows)]
use std::os::windows::process::CommandExt;

const HOOKS: [&str; 5] = [
    "fieldkit.autopilot.toolrouter",
    "fieldkit.autopilot.room",
    "fieldkit.tokens.trim",
    "fieldkit.tokens.rotate --stop-hook",
    "fieldkit capture hook --agent claude",
];
const PORT: u16 = 47613;
const CONNECT_S: f64 = 0.4;
const REPLY_S: f64 = 4.0;
#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

fn secs(s: f64) -> Duration {
    Duration::from_millis((s * 1000.0) as u64)
}

fn home_dir() -> PathBuf {
    if let Some(d) = std::env::var_os("FIELDKIT_HOOKD_DIR").filter(|d| !d.is_empty()) {
        return PathBuf::from(d);
    }
    let user = std::env::var_os(if cfg!(windows) { "USERPROFILE" } else { "HOME" })
        .or_else(|| std::env::var_os("HOME"))
        .unwrap_or_default();
    PathBuf::from(user).join(".fieldkit").join("hookd")
}

fn port() -> u16 {
    std::env::var("FIELDKIT_HOOKD_PORT").ok().and_then(|p| p.parse().ok()).unwrap_or(PORT)
}

fn read_n(s: &mut TcpStream, n: usize) -> std::io::Result<Vec<u8>> {
    let mut buf = vec![0u8; n];
    s.read_exact(&mut buf)?;
    Ok(buf)
}

fn cat(parts: &[&[u8]]) -> Vec<u8> {
    parts.concat()
}

/// -> (exit code, stdout, stderr) from the server, or None: the same exchange as client.py `warm`.
fn warm(module: &str, data: &[u8]) -> Option<(i64, String, String)> {
    let key = std::fs::read(home_dir().join("key")).ok().filter(|k| k.len() == 32)?;
    let addr = SocketAddr::from((Ipv4Addr::LOCALHOST, port()));
    let mut sock = TcpStream::connect_timeout(&addr, secs(CONNECT_S)).ok()?;
    let _ = sock.set_nodelay(true);
    sock.set_read_timeout(Some(secs(CONNECT_S))).ok()?;
    sock.set_write_timeout(Some(secs(CONNECT_S))).ok()?;
    let mine = sys::random16();
    sock.write_all(&mine).ok()?;
    let theirs = read_n(&mut sock, 16).ok()?;
    let proof = read_n(&mut sock, 32).ok()?;
    if proof != sha256::mac(&key, &cat(&[b"server", &mine, &theirs])) {
        return None;
    }
    let cwd = std::env::current_dir().ok()?.to_string_lossy().into_owned();
    let env: Vec<(String, String)> = std::env::vars_os()
        .filter_map(|(k, v)| Some((k.into_string().ok()?, v.into_string().ok()?)))
        .map(|(k, v)| (if cfg!(windows) { k.to_uppercase() } else { k }, v))
        .collect();
    let body = marshal::encode_call(module, data, &cwd, &env, std::process::id(), sys::ppid());
    sock.set_read_timeout(Some(secs(REPLY_S))).ok()?;
    sock.set_write_timeout(Some(secs(REPLY_S))).ok()?;
    let proof = sha256::mac(&key, &cat(&[b"client", &mine, &theirs, &body]));
    let sent = cat(&[&(body.len() as u32).to_be_bytes(), &proof, &body]);
    sock.write_all(&sent).ok()?;
    let size = u32::from_be_bytes(read_n(&mut sock, 4).ok()?.try_into().ok()?) as usize;
    if size > 32 * 1024 * 1024 {
        return None;
    }
    let proof = read_n(&mut sock, 32).ok()?;
    let reply = read_n(&mut sock, size).ok()?;
    if proof != sha256::mac(&key, &cat(&[b"reply", &mine, &theirs, &reply])) {
        return None;
    }
    marshal::decode_reply(&reply).ok()
}

fn command(program: &OsStr) -> Command {
    #[cfg_attr(not(windows), allow(unused_mut))] // only Windows sets a flag on it
    let mut cmd = Command::new(program);
    #[cfg(windows)]
    {
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
    cmd
}

/// The Python client, with the same stdin: it tries the server once more and otherwise runs the hook itself.
/// The words after the client that name this hook (client.py argv_of).
fn argv_of(key: &str) -> Vec<&str> {
    let mut words: Vec<&str> = key.split(' ').collect();
    if words.len() == 1 {
        words.push("--hook");
    }
    words
}

fn key_of(rest: &[String]) -> Option<&'static str> {
    HOOKS.iter().copied().find(|k| argv_of(k) == rest)
}

/// The client named in the settings; when that file is gone, the same file of the main checkout beside the installed
/// copy (the same hook, so the guard still decides). None = no client anywhere.
fn living(client: &Path) -> Option<PathBuf> {
    if client.is_file() {
        return Some(client.to_path_buf());
    }
    let tree = client.ancestors().nth(3)?; // <tree>/fieldkit/hookd/client.py
    let name = tree.file_name()?.to_str()?;
    let sibling = tree.parent()?.join(name.strip_suffix("-installed")?).join("fieldkit").join("hookd").join("client.py");
    sibling.is_file().then_some(sibling)
}

/// No client anywhere. Python would end with 2 for a missing file, and an agent app reads 2 as "refused": on 2026-12-20
/// that silenced the owner in every session for 43 minutes. A tool call stays refused (fail closed); the owner's
/// message and the end of a turn are never held back by a missing file.
fn without_client(module: &str, client: &OsStr) -> i32 {
    eprintln!(
        "FIELDKIT HOOK MISSING: {} is gone, so the guard cannot run. Repair: git -C <the Fieldkit-installed folder> \
         switch --detach origin/main",
        client.to_string_lossy()
    );
    if module == "fieldkit.autopilot.toolrouter" { 2 } else { 1 }
}

fn fallback(python: &OsStr, client: &OsStr, module: &str, data: &[u8]) -> i32 {
    let Some(client) = living(Path::new(client)) else {
        return without_client(module, client);
    };
    let child = command(python)
        .args([OsStr::new("-S"), client.as_os_str()])
        .args(argv_of(module))
        .stdin(Stdio::piped())
        .stdout(Stdio::inherit())
        .stderr(Stdio::inherit())
        .spawn();
    let Ok(mut child) = child else {
        eprintln!("gorilla-hook: cannot start the Python client");
        return 1;
    };
    if let Some(mut stdin) = child.stdin.take() {
        let _ = stdin.write_all(data);
    }
    child.wait().ok().and_then(|s| s.code()).unwrap_or(1)
}

fn usage() -> i32 {
    eprintln!("usage: gorilla-hook --python PYTHON --client CLIENT.PY MODULE ARGS of one of: {}", HOOKS.join("; "));
    2
}

fn run() -> i32 {
    let (mut python, mut client, mut rest): (Option<OsString>, Option<OsString>, Vec<String>) = (None, None, Vec::new());
    let mut it = std::env::args_os().skip(1);
    while let Some(a) = it.next() {
        match a.to_str() {
            Some("--python") => python = it.next(),
            Some("--client") => client = it.next(),
            Some("--knows") => {
                println!("{}", HOOKS.join("\n"));
                return 0;
            }
            Some(s) => rest.push(s.to_string()),
            None => return usage(),
        }
    }
    let Some(module) = key_of(&rest) else {
        return usage();
    };
    let mut data = Vec::new();
    let _ = std::io::stdin().read_to_end(&mut data);
    let reply = warm(module, &data);
    if std::env::var_os("FIELDKIT_HOOKD_TRACE").is_some() {
        eprintln!("hookd: {} (rust)", if reply.is_none() { "cold" } else { "warm" });
    }
    match reply {
        Some((code, out, err)) => {
            let _ = std::io::stdout().write_all(out.as_bytes());
            let _ = std::io::stdout().flush();
            let _ = std::io::stderr().write_all(err.as_bytes());
            code as i32
        }
        None => cold(python, client, module, &data),
    }
}

/// No warm server: run the Python client. Called with no --python or --client (an old settings file), it is the same
/// as a missing client: exit 1 for the owner's message and the end of a turn, 2 only for a tool call (audit B010-04).
fn cold(python: Option<OsString>, client: Option<OsString>, module: &str, data: &[u8]) -> i32 {
    match (python, client) {
        (Some(p), Some(c)) => fallback(&p, &c, module, data),
        _ => without_client(module, OsStr::new("the --client argument (not given)")),
    }
}

fn main() {
    std::process::exit(run());
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    #[test]
    fn a_missing_client_never_silences_the_owner_and_the_guard_still_runs() {
        let d = std::env::temp_dir().join(format!("gorilla-hook-{}", std::process::id()));
        let at = |tree: &str| d.join(tree).join("fieldkit").join("hookd").join("client.py");
        let (live, main) = (at("Fieldkit-installed"), at("Fieldkit"));
        fs::create_dir_all(main.parent().unwrap()).unwrap();
        assert_eq!(living(&live), None);
        assert_eq!(without_client("fieldkit.autopilot.room", live.as_os_str()), 1, "the owner's message passes");
        assert_eq!(without_client("fieldkit.autopilot.toolrouter", live.as_os_str()), 2, "a tool call stays refused");
        fs::write(&main, "").unwrap();
        assert_eq!(living(&live), Some(main.clone()), "the main checkout's guard takes over");
        assert_eq!(living(&d.join("other").join("fieldkit").join("hookd").join("client.py")), None);
        fs::create_dir_all(live.parent().unwrap()).unwrap();
        fs::write(&live, "").unwrap();
        assert_eq!(living(&live), Some(live.clone()), "the live copy comes first");
        fs::remove_dir_all(d).unwrap();
    }

    #[test]
    fn no_python_or_client_argument_is_a_missing_client_not_bad_usage() {
        assert_eq!(cold(None, None, "fieldkit.autopilot.room", b""), 1, "the owner's message passes");
        assert_eq!(cold(None, None, "fieldkit.autopilot.toolrouter", b""), 2, "a tool call stays refused");
    }
}
