"""Tests for two-way agent bridge (B1-B4) and agy CLI session_start hardening."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from fieldkit.agents import bridge, cli as agents_cli, ssh
from fieldkit.antigravity import session_start
from fieldkit.peers import agentfind


def test_agy_cli_argv_handles_all_four_self_close_causes():
    # 1. Fresh conversation: never --continue
    # 2. No --effort for gemini-4-hydrogen
    # 3. No inner double quotes in prompt (PowerShell 5.1 safety)
    # 4. Arguments passed as list
    argv_h = session_start.cli_argv(
        'Check "file.py" and finish A7',
        "gemini-4-hydrogen",
        project="/repo",
        agy="agy",
    )
    assert isinstance(argv_h, list)
    assert "--continue" not in argv_h
    assert "--effort" not in argv_h
    prompt_arg = argv_h[-1]
    assert '"' not in prompt_arg
    assert "'file.py'" in prompt_arg

    # Neon still gets --effort medium
    argv_n = session_start.cli_argv("Check file", "gemini-4-neon-medium", agy="agy")
    assert "--effort" in argv_n


def test_goal_prompt_includes_guard_and_no_subagent_rules():
    p = session_start._build_goal_prompt("Do B1")
    assert "Never discard or reset files" in p
    assert "If a guard blocks a command, use the command it names" in p
    assert "One command per tool call" in p
    assert "ZERO subagents" in p


def test_launch_visible_argv_per_os():
    base = ["agy", "--model", "gemini-4-hydrogen", "-i", "hello"]

    win_argv, _ = session_start.launch_visible_argv(
        base, "agy-test", cwd="C:\\repo", platform_name="win32",
        which=lambda name: "C:\\wt.exe" if name == "wt.exe" else None,
    )
    assert win_argv[:3] == ["C:\\wt.exe", "new-tab", "--title"]

    lin_argv, _ = session_start.launch_visible_argv(
        base, "agy-test", cwd="/repo", platform_name="linux",
        which=lambda name: "/usr/bin/gnome-terminal" if name == "gnome-terminal" else None,
    )
    assert lin_argv[0] == "/usr/bin/gnome-terminal"
    assert "--" in lin_argv

    mac_argv, _ = session_start.launch_visible_argv(
        base, "agy-test", cwd="/repo", platform_name="darwin",
        which=lambda name: None,
    )
    assert mac_argv[0] == "osascript"
    assert "Terminal" in mac_argv[2]

    ssh_argv, _ = session_start.launch_visible_argv(
        base, "agy-test", cwd="/repo", over_ssh=True, platform_name="linux",
        which=lambda name: "/usr/bin/tmux" if name == "tmux" else None,
    )
    assert ssh_argv[:3] == ["/usr/bin/tmux", "new-session", "-d"]


def test_agentfind_finds_windows_local_agy(tmp_path):
    dirs = agentfind.known_dirs(
        "agy",
        osname="win32",
        home=str(tmp_path),
        env={"LOCALAPPDATA": str(tmp_path / "Local"), "APPDATA": str(tmp_path / "Roaming")},
    )
    assert any(d.endswith("agy\\bin\\agy.exe") or d.endswith("agy/bin/agy.exe") for d in dirs)


def test_bridge_ask_applies_economy_and_checks_in(tmp_path):
    calls = {"applied": [], "checked_in": [], "spawned": []}

    def fake_apply(agent):
        calls["applied"].append(agent)
        return {"ok": True, "agent": agent, "status": "APPLIED"}

    def fake_checkin(agent, name):
        calls["checked_in"].append((agent, name))
        return {"ok": True, "as": f"{agent}:{name}"}

    def fake_popen(argv, **kw):
        calls["spawned"].append((argv, kw))
        return SimpleNamespace(pid=4321)

    res = bridge.ask(
        "agy",
        'Run "fieldkit economy check"',
        where="here",
        name="worker1",
        cwd=str(tmp_path),
        apply_economy=fake_apply,
        checkin_fn=fake_checkin,
        popen=fake_popen,
    )
    assert res["ok"] is True
    assert res["id"] == "agy:worker1"
    assert res["pid"] == 4321
    assert calls["applied"] == ["agy"]
    assert calls["checked_in"] == [("agy", "worker1")]
    assert len(calls["spawned"]) == 1


def test_ssh_disabled_by_default_and_key_only(tmp_path):
    local_json = tmp_path / "fieldkit.local.json"
    local_json.write_text(json.dumps({"ssh_hosts": {"vaio": {"host": "10.77.0.2", "enabled": False}}}), encoding="utf-8")

    with pytest.raises(ValueError, match="disabled by default"):
        ssh.resolve_ssh_host("vaio", local_json=local_json)

    local_json.write_text(
        json.dumps({"ssh_hosts": {"vaio": {"host": "10.77.0.2", "user": "owner", "enabled": True}}}),
        encoding="utf-8",
    )
    cfg = ssh.resolve_ssh_host("vaio", local_json=local_json)
    argv = ssh.ssh_argv(cfg, ["fieldkit", "agents", "doctor"], ssh_exe="ssh")
    assert "BatchMode=yes" in argv
    assert "PasswordAuthentication=no" in argv
    assert "KbdInteractiveAuthentication=no" in argv
    assert "owner@10.77.0.2" in argv


def test_ssh_doctor_per_os():
    for plat in ("win32", "linux", "darwin"):
        doc = ssh.ssh_doctor(platform_name=plat, which=lambda _: None)
        if not doc["sshd_present"]:
            assert doc["install_sshd"]


def test_agents_cli_dry_run(capsys):
    rc = agents_cli.main(["ask", "--to", "agy", "--dry-run", "--json", "check", "repo"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is True
    assert out["dry_run"] is True
    assert out["agent"] == "agy"
