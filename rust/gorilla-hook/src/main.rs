//! gorilla-hook: the thin client of the resident hook server (fieldkit/hookd), in Rust. Same wire protocol as
//! fieldkit/hookd/client.py (HMAC proof both ways, the caller's environment, folder, stdin and process ids), so the
//! decision stays in ONE place: the Python hook the server runs. This binary only skips the start of Python (about
//! 20 ms with -S) on every tool call. It decides nothing; whatever goes wrong, it runs the Python client, which runs
//! the hook itself (fail closed, exactly as before).
//!
//!   gorilla-hook --python PYTHON --client CLIENT.PY MODULE --hook      (stdin: the tool call)
#![cfg_attr(windows, windows_subsystem = "windows")]

mod marshal;
mod sha256;
mod sys;

use std::ffi::{OsStr, OsString};
use std::io::{Read, Write};
use std::net::{Ipv4Addr, SocketAddr, TcpStream};
use std::path::PathBuf;
use std::process::{Command, Stdio};
use std::time::Duration;

#[cfg(windows)]
use std::os::windows::process::CommandExt;

const HOOKS: [&str; 2] = ["fieldkit.autopilot.toolrouter", "fieldkit.autopilot.room"];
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
    let mut cmd = Command::new(program);
    #[cfg(windows)]
    {
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
    cmd
}

/// The Python client, with the same stdin: it tries the server once more and otherwise runs the hook itself.
fn fallback(python: &OsStr, client: &OsStr, module: &str, data: &[u8]) -> i32 {
    let child = command(python)
        .args([OsStr::new("-S"), client, OsStr::new(module), OsStr::new("--hook")])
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
    eprintln!("usage: gorilla-hook --python PYTHON --client CLIENT.PY {} --hook", HOOKS.join("|"));
    2
}

fn run() -> i32 {
    let (mut python, mut client, mut rest): (Option<OsString>, Option<OsString>, Vec<String>) = (None, None, Vec::new());
    let mut it = std::env::args_os().skip(1);
    while let Some(a) = it.next() {
        match a.to_str() {
            Some("--python") => python = it.next(),
            Some("--client") => client = it.next(),
            Some(s) => rest.push(s.to_string()),
            None => return usage(),
        }
    }
    if rest.len() != 2 || rest[1] != "--hook" || !HOOKS.contains(&rest[0].as_str()) {
        return usage();
    }
    let module = rest[0].as_str();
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
        None => match (python, client) {
            (Some(p), Some(c)) => fallback(&p, &c, module, &data),
            _ => usage(),
        },
    }
}

fn main() {
    std::process::exit(run());
}
