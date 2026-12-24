"""SSH fallback transport and doctor for fieldkit agents (B3)."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from fieldkit import proc as fkproc

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LOCAL_JSON = ROOT / "fieldkit.local.json"

INSTALL_HINTS = {
    "win32": "Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0; Start-Service sshd; Set-Service -Name sshd -StartupType Automatic",
    "linux": "sudo apt-get update && sudo apt-get install -y openssh-server && sudo systemctl enable --now ssh",
    "darwin": "sudo systemsetup -setremotelogin on",
}


def load_ssh_hosts(local_json: Path = DEFAULT_LOCAL_JSON) -> dict[str, dict[str, Any]]:
    """Read ssh_hosts from fieldkit.local.json (empty dict when missing; off by default)."""
    if not Path(local_json).is_file():
        return {}
    try:
        data = json.loads(Path(local_json).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    hosts = data.get("ssh_hosts")
    return hosts if isinstance(hosts, dict) else {}


def resolve_ssh_host(host: str, *, local_json: Path = DEFAULT_LOCAL_JSON) -> dict[str, Any]:
    """Return enabled host config or raise ValueError (fail closed when off/unconfigured)."""
    hosts = load_ssh_hosts(local_json)
    cfg = hosts.get(host)
    if not isinstance(cfg, dict) or not cfg.get("enabled", False):
        raise ValueError(
            f"SSH transport to {host!r} is disabled by default. "
            f"Enable it in fieldkit.local.json under ssh_hosts.{host}.enabled=true with key auth."
        )
    target = str(cfg.get("host") or host).strip()
    if not target:
        raise ValueError(f"SSH host entry {host!r} has empty host")
    user = str(cfg.get("user") or "").strip()
    port = int(cfg.get("port") or 22)
    key_file = str(cfg.get("key_file") or "").strip()
    return {"name": host, "host": target, "user": user, "port": port, "key_file": key_file, "enabled": True}


def ssh_argv(host_cfg: dict[str, Any], remote_argv: list[str], *, ssh_exe: str | None = None) -> list[str]:
    """Build key-auth-only ssh argv (BatchMode=yes, PasswordAuthentication=no). Never passes secrets."""
    exe = ssh_exe or shutil.which("ssh") or "ssh"
    dest = f"{host_cfg['user']}@{host_cfg['host']}" if host_cfg.get("user") else host_cfg["host"]
    argv = [
        exe,
        "-o", "BatchMode=yes",
        "-o", "PasswordAuthentication=no",
        "-o", "KbdInteractiveAuthentication=no",
        "-o", "StrictHostKeyChecking=accept-new",
        "-p", str(host_cfg.get("port") or 22),
    ]
    if host_cfg.get("key_file"):
        argv += ["-i", os.path.expanduser(str(host_cfg["key_file"]))]
    argv.append(dest)
    argv.append(shlex.join(remote_argv))
    return argv


def ssh_doctor(platform_name: str | None = None, which=shutil.which) -> dict[str, Any]:
    """Check ssh client and sshd server presence; return exact install command per OS."""
    plat = platform_name or sys.platform
    os_key = "win32" if plat.startswith("win") else ("darwin" if plat == "darwin" else "linux")
    ssh_bin = which("ssh") or (which("ssh.exe") if os_key == "win32" else None)
    sshd_bin = which("sshd") or (which("sshd.exe") if os_key == "win32" else None)
    if os_key == "win32" and not sshd_bin:
        win_sshd = Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32" / "OpenSSH" / "sshd.exe"
        if win_sshd.is_file():
            sshd_bin = str(win_sshd)
    if os_key == "linux" and not sshd_bin:
        for cand in ("/usr/sbin/sshd", "/sbin/sshd"):
            if Path(cand).is_file():
                sshd_bin = cand
                break
    return {
        "os": os_key,
        "ssh_present": bool(ssh_bin),
        "ssh_path": ssh_bin or "",
        "sshd_present": bool(sshd_bin),
        "sshd_path": sshd_bin or "",
        "install_sshd": "" if sshd_bin else INSTALL_HINTS[os_key],
    }


def start_once(run, argv, wait_s=30):
    """Run the command that starts a session there. No answer in time is not "it did not start": the error says so and no
    second way is tried, because that would start the session twice (audit 2026-12-24)."""
    try:
        return run(argv, capture_output=True, text=True, timeout=wait_s)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"no answer in {wait_s} s: the session may have started there. Look with "
                           "`fieldkit agent-sessions table` on that computer before you try again") from None


def run_ssh_ask(
    host: str,
    to_agent: str,
    brief: str,
    *,
    name: str | None = None,
    cwd: str | None = None,
    model: str | None = None,
    local_json: Path = DEFAULT_LOCAL_JSON,
    dry_run: bool = False,
    run=fkproc.run,
) -> dict[str, Any]:
    """Ask an agent on a remote host over SSH (key auth only, tmux-safe)."""
    cfg = resolve_ssh_host(host, local_json=local_json)
    remote_cmd = ["fieldkit", "agents", "ask", "--to", to_agent, "--where", "here", "--json"]
    if name:
        remote_cmd += ["--name", name]
    if cwd:
        remote_cmd += ["--cwd", cwd]
    if model:
        remote_cmd += ["--model", model]
    remote_cmd.append(brief)
    argv = ssh_argv(cfg, remote_cmd)
    if dry_run:
        return {"ok": True, "via": "ssh", "host": host, "argv": argv, "dry_run": True}
    res = start_once(run, argv)
    if res.returncode != 0:
        raise RuntimeError(f"SSH ask failed (exit {res.returncode}): {(res.stderr or res.stdout).strip()}")
    try:
        parsed = json.loads(res.stdout.strip().splitlines()[-1])
        parsed.setdefault("via", "ssh")
        parsed.setdefault("host", host)
        return parsed
    except Exception:
        return {"ok": False, "via": "ssh", "host": host, "raw": res.stdout.strip(),
                "error": "the other computer gave no answer that can be read"}
