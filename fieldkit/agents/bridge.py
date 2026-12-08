"""Two-way agent bridge (B1, B2, B4): ask any agent locally, over cable, or via SSH in Economy mode."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from fieldkit import proc as fkproc
from fieldkit.antigravity import session_start
from fieldkit.economy import core as economy_core
from fieldkit.peers import agentfind

from . import ssh

SUPPORTED_AGENTS = ("claude", "agy", "antigravity", "codex", "opencode", "gorilla-opencode", "kiro")


def _build_bridge_prompt(agent: str, name: str, brief: str) -> str:
    """Build a fresh-session prompt with B2 check-in/relay and anti-self-close rules."""
    body = str(brief or "").strip().replace('"', "'")
    return (
        f"{body}\n\n"
        f"BRIDGE SESSION: {agent}:{name} (Economy mode, ZERO subagents, ZERO swarms). "
        f"One command per tool call, never use ; or &&. Never discard or reset files. "
        f"If a guard blocks a command, use the command it names. "
        f"Check in at start with: fieldkit zero checkin --as {agent}:{name} "
        f"and report results back via: fieldkit peers link send --to supervisor '...'"
    )


def _agent_argv(
    agent: str,
    prompt: str,
    *,
    model: str | None = None,
    effort: str | None = None,
    cwd: str | None = None,
    exe: str | None = None,
) -> list[str]:
    """Build argv list for starting `agent` in Economy mode (never one joined string)."""
    if agent in ("agy", "antigravity"):
        chosen = model or "gemini-4-hydrogen"
        return session_start.cli_argv(prompt, chosen, project=cwd, agy=exe, effort=effort)

    bin_path = exe or agentfind.find_path(agent) or agent
    if agent == "claude":
        argv = [bin_path]
        if model:
            argv += ["--model", model]
        argv += ["--effort", "low", prompt]
        return argv
    if agent == "codex":
        argv = [bin_path]
        if model:
            argv += ["-m", model]
        argv.append(prompt)
        return argv
    return [bin_path, prompt]


def _checkin_zero(agent: str, name: str, *, run=fkproc.run) -> dict[str, Any]:
    """Register the started session with fieldkit zero checkin --as AGENT:NAME (B2)."""
    as_id = f"{agent}:{name}"
    try:
        res = run(
            [sys.executable, "-m", "fieldkit", "zero", "checkin", "--as", as_id],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return {"ok": res.returncode == 0, "as": as_id, "output": (res.stdout or "").strip()}
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "as": as_id, "error": str(exc)}


def ask(
    to: str,
    brief: str,
    *,
    where: str = "here",
    via: str = "auto",
    host: str | None = None,
    name: str | None = None,
    cwd: str | None = None,
    model: str | None = None,
    dry_run: bool = False,
    apply_economy=economy_core.apply_agent,
    popen=None,
    checkin_fn=_checkin_zero,
    local_json: Path = ssh.DEFAULT_LOCAL_JSON,
) -> dict[str, Any]:
    """Ask target agent for help locally, over cable, or via SSH in Economy mode (B1-B4)."""
    if to not in SUPPORTED_AGENTS:
        raise ValueError(f"Unsupported agent {to!r}; choose from {', '.join(SUPPORTED_AGENTS)}")
    if not str(brief or "").strip():
        raise ValueError("Missing brief text")

    ts = time.strftime("%Y%m%d-%H%M%S")
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", name or f"{to}-{ts}").strip("-")[:32] or to
    session_id = f"{to}:{slug}"

    # Remote peer or explicit SSH host
    if where != "here" or via == "ssh":
        target_host = host or where
        if via == "ssh":
            return ssh.run_ssh_ask(
                target_host, to, brief, name=slug, cwd=cwd, model=model,
                local_json=local_json, dry_run=dry_run,
            )
        # Try cable link first (`fieldkit peers link ask`)
        if dry_run:
            return {
                "ok": True,
                "id": session_id,
                "agent": to,
                "where": where,
                "via": "cable",
                "dry_run": True,
            }
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as tf:
            tf.write(_build_bridge_prompt(to, slug, brief))
            bpath = tf.name
        try:
            res = fkproc.run(
                [sys.executable, "-m", "fieldkit", "peers", "link", "ask", "--agent", to, "--brief", bpath],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if res.returncode == 0:
                return {
                    "ok": True,
                    "id": session_id,
                    "agent": to,
                    "where": where,
                    "via": "cable",
                    "output": (res.stdout or "").strip(),
                }
            if via == "cable":
                raise RuntimeError(f"Cable ask failed: {(res.stderr or res.stdout).strip()}")
        finally:
            try:
                Path(bpath).unlink(missing_ok=True)
            except OSError:
                pass
        # Fallback to SSH if enabled in fieldkit.local.json
        return ssh.run_ssh_ask(
            target_host, to, brief, name=slug, cwd=cwd, model=model,
            local_json=local_json, dry_run=dry_run,
        )

    # B4: Apply Economy policy before launching locally
    econ_res = apply_economy(to)
    prompt = _build_bridge_prompt(to, slug, brief)
    work_dir = cwd or os.getcwd()
    argv = _agent_argv(to, prompt, model=model, cwd=work_dir)
    launch_argv, kw = session_start.launch_visible_argv(argv, f"{to}:{slug}", cwd=work_dir)

    if dry_run:
        return {
            "ok": True,
            "id": session_id,
            "agent": to,
            "where": "here",
            "via": "local",
            "economy": econ_res,
            "argv": argv,
            "launch_argv": launch_argv,
            "dry_run": True,
        }

    proc = popen(launch_argv, **kw) if popen is not None else fkproc.Popen(launch_argv, **kw)
    checkin_res = checkin_fn(to, slug)
    return {
        "ok": True,
        "id": session_id,
        "pid": getattr(proc, "pid", None),
        "agent": to,
        "where": "here",
        "via": "local",
        "economy": econ_res,
        "checkin": checkin_res,
        "argv": argv,
    }


def doctor() -> dict[str, Any]:
    """Check local agents, SSH transport readiness, and Economy status."""
    installed = {ag: (agentfind.find_path(ag) or "") for ag in SUPPORTED_AGENTS}
    return {
        "ok": True,
        "agents": installed,
        "ssh": ssh.ssh_doctor(),
        "ssh_hosts": list(ssh.load_ssh_hosts().keys()),
    }
