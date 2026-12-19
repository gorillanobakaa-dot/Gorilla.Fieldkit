"""Tests for portable Antigravity global hooks (`guard.py` + `hooks.json`), the 150k context `/compact` / new-session
warning, and P39 multi-agent session-launch confirmation (Claude + Antigravity + agy + Gemini + Codex + OpenCode)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from fieldkit import rules
from fieldkit.tokens import rotate
from fieldkit.antigravity import hooks as agy_hooks
from fieldkit.autopilot import toolrouter as tr
from fieldkit.lifecycle import choice, models, routing, session_choice

ROOT = Path(rules.__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _isolated_env(tmp_path, monkeypatch):
    from fieldkit.mandate import mandate as M

    monkeypatch.setenv("FIELDKIT_MODE_DIR", str(tmp_path / "mode"))
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path / "lc"))
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "rot"))
    monkeypatch.delenv("FIELDKIT_AUTOPILOT", raising=False)
    monkeypatch.delenv("FIELDKIT_JOB_DIR", raising=False)
    monkeypatch.delenv("FIELDKIT_AUDIT_ONLY", raising=False)
    monkeypatch.setattr(M, "mandates", lambda: [])


def test_stranger_pc_rules_install_creates_antigravity_hooks_and_passes_selftest(tmp_path, monkeypatch):
    monkeypatch.setattr(rules, "_which", lambda name: None)
    home = tmp_path / "stranger_home"
    (home / ".gemini").mkdir(parents=True)
    # Pre-existing custom hook in hooks.json is preserved and backed up
    cfg_dir = agy_hooks.config_dir(home)
    cfg_dir.mkdir(parents=True, exist_ok=True)
    (cfg_dir / "hooks.json").write_text(
        json.dumps({"my-linter": {"PostToolUse": [{"matcher": "run_command", "hooks": [{"command": "echo ok"}]}]}}),
        encoding="utf-8",
    )

    rules.profile_file(home).parent.mkdir(parents=True, exist_ok=True)
    rules.profile_file(home).write_text("full\n", encoding="utf-8")
    before = rules.check(ROOT, home=home)
    hook_rows = [r for r in before if r["kind"] == "hooks"]
    assert hook_rows and not hook_rows[0]["ok"]

    bk = tmp_path / "backups"
    done = rules.install_all(home=home, root=ROOT, backup_dir=bk, profile="full")
    hj = agy_hooks.hooks_json_path(home)
    gp = agy_hooks.guard_py_path(home)
    assert hj.is_file() and gp.is_file()
    assert any(x["path"] == str(hj) and "hooks:" in x["done"] for x in done)
    assert any((bk / "antigravity-hooks").glob("hooks.json.*"))

    parsed = json.loads(hj.read_text(encoding="utf-8"))
    assert "my-linter" in parsed  # user hook preserved
    for ev in ("PreToolUse", "PreInvocation", "PostInvocation", "Stop"):
        assert ev in parsed["owner-guard"]

    after = rules.check(ROOT, home=home)
    assert all(r["ok"] for r in after), after

    # Run the installed guard.py --selftest in a subprocess
    env = dict(os.environ, FIELDKIT_ROOT=str(ROOT))
    proc = subprocess.run([sys.executable, str(gp), "--selftest"], capture_output=True, text=True, env=env, timeout=30)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "all guard cases pass" in proc.stdout


def test_agy_binary_on_path_counts_as_installed_for_new_machine(tmp_path, monkeypatch):
    monkeypatch.setattr(rules, "_which", lambda name: "/usr/local/bin/agy" if name == "agy" else None)
    home = tmp_path / "fresh_pc"
    home.mkdir()
    assert rules.installed("gemini", home)
    rules.install_all(home=home, root=ROOT, backup_dir=tmp_path / "bk", profile="full")
    assert agy_hooks.guard_py_path(home).is_file()
    assert all(r["ok"] for r in rules.check(ROOT, home=home))


@pytest.fixture
def cannot_compact(monkeypatch):
    """These tests are about the lock and the successor: the path for an application that cannot compact."""
    agents = rotate._surface_data()["agents"]
    monkeypatch.setitem(rotate._surface_data(), "rotate_at", 0)   # the one shared 400k line has its own tests (test_rotate_parity)
    monkeypatch.setitem(agents, "antigravity", {**{k: v for k, v in agents["antigravity"].items() if k != "rotate_at"},
                                            "compacts": False})   # the 150k hard line has its own test
    monkeypatch.setitem(rotate.SOURCE_DEFAULTS, "antigravity",
                        {"ctx_warn": 350_000, "ctx_rotate": 400_000, "window": 1_000_000})


def test_context_gate_denies_at_the_rotate_line_and_resets_after_compact(tmp_path, cannot_compact):
    home = tmp_path / "h"
    conv = "11112222-3333-4444-5555-666677778888"
    tpath = home.joinpath(".gemini", "antigravity", "brain", conv, ".system_generated", "logs", "transcript.jsonl")
    tpath.parent.mkdir(parents=True)
    tpath.write_text(
        json.dumps({"type": "PLANNER_RESPONSE", "input_tokens": 12_000, "cache_read_tokens": 393_000}) + "\n",
        encoding="utf-8",
    )
    payload = {"conversationId": conv, "transcriptPath": str(tpath), "toolCall": {"name": "read_file", "args": {"Path": "a.py"}}}
    sfile = tmp_path / "ctx-state.json"

    inv = agy_hooks.pre_invocation(payload, state_file=sfile, home=home)
    msg = inv["injectSteps"][0]["systemMessage"]
    assert "400k" in msg["systemMessage"] and "antigravity_start_session" in msg["systemMessage"]

    # At >=400k, non-handover tools are deterministically DENIED (never force_ask!)
    gate = agy_hooks.midturn_context_gate(payload, state_file=sfile, home=home)
    assert gate and gate[0] == "deny" and "antigravity_start_session" in gate[1]

    # Handover commands remain allowed
    ho_payload = {
        "conversationId": conv,
        "transcriptPath": str(tpath),
        "toolCall": {"name": "run_command", "args": {"CommandLine": "python -m fieldkit antigravity start-session --title x --done d --next n"}},
    }
    assert agy_hooks.midturn_context_gate(ho_payload, state_file=sfile, home=home) is None

    # After context drops below 350k, gate resets cleanly
    tpath.write_text(
        json.dumps({"type": "PLANNER_RESPONSE", "input_tokens": 18_000, "cache_read_tokens": 10_000}) + "\n",
        encoding="utf-8",
    )
    assert agy_hooks.midturn_context_gate(payload, state_file=sfile, home=home) is None


def test_multi_agent_menu_offers_claude_antigravity_agy_gemini_and_codex_while_gating_flagships(monkeypatch):
    monkeypatch.setattr(
        choice,
        "codex_cache_models",
        lambda home=None: {"gpt-5.4-mini": ["medium"], "gpt-5.6-luna": ["high"], "gpt-5.6-terra": ["high"]},
    )

    def fake_finder(wanted):
        return [{"agent": n, "installed": True, "path": f"/bin/{n}", "version": "1.0"} for n in wanted]

    rows = choice.menu(finder=fake_finder, http=lambda url: None, run=lambda *a, **k: None, refresh=True)
    opts = choice.options(rows)
    by_agent = {}
    for o in opts:
        by_agent.setdefault(o["agent"], set()).add(o["model"])

    # Anthropic Claude models stay present and selectable alongside Gemini, agy, Antigravity, Codex, OpenCode
    assert {"haiku", "sonnet"} <= by_agent["claude"]
    assert {"gemini-4-hydrogen-medium", "gemini-4-neon-medium", "gemini-3.8-flash-medium", "claude-sonnet-5-5-medium"} <= by_agent["agy"]
    assert {"gemini-4-hydrogen-medium", "gemini-3.8-flash-medium"} <= by_agent["antigravity"]
    assert {"auto", "flash", "pro"} <= by_agent["gemini"]
    assert {"gpt-5.4-mini", "gpt-5.6-luna"} <= by_agent["codex"]
    assert "sonnet" in by_agent["gorilla-opencode"] and "gemini-4-hydrogen-medium" in by_agent["gorilla-opencode"]

    # Reviewer and flagship models remain gated by the spend guard
    all_usable_models = {o["model"] for o in opts}
    for gated in ("opus", "fable", "claude-opus-5-5-high", "gemini-4-carbon-high", "gpt-5.6-terra"):
        assert gated not in all_usable_models


def test_session_launch_hook_forces_asking_owner_and_enforces_chosen_agent():
    sid = "sess-multi-1"
    claude_ask = "fieldkit peers link ask --agent claude --model sonnet --thinking medium --brief b.md"
    agy_ask = "fieldkit peers link ask --agent agy --model gemini-4-hydrogen-medium --thinking medium --brief b.md"

    # 1. P78: a within-ceiling launch starts with no question; a model above the ceiling is denied
    assert tr.verdict({"session_id": sid, "tool_name": "Bash", "tool_input": {"command": claude_ask}}) is None
    fable = claude_ask.replace("--model sonnet", "--model claude-fable-5-2")
    out = tr.verdict({"session_id": sid, "tool_name": "Bash", "tool_input": {"command": fable}})
    assert out and out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "REFUSED" in out["hookSpecificOutput"]["permissionDecisionReason"]

    # 2. Deterministic no-AI `task start --run` is NOT blocked
    assert session_choice.command_refusal("fieldkit task start --on peer --run -- pytest -q", sid) is None

    # 3. Owner chooses `agy` + `gemini-4-hydrogen-medium` -> `agy` allowed, sneaking `claude` denied
    assert routing.main([
        "choose", "--session-agent", "agy", "--session-provider", "google",
        "--session-model", "gemini-4-hydrogen-medium", "--session-thinking", "medium", "--session", sid,
    ]) == 0
    assert tr.verdict({"session_id": sid, "tool_name": "Bash", "tool_input": {"command": agy_ask}}) is None
    # P78: the session's recorded model is no longer an input; a within-ceiling claude ask is not a mismatch

    # 4. Owner can equally choose `claude` + `sonnet` when desired
    assert routing.main([
        "choose", "--session-agent", "claude", "--session-provider", "anthropic",
        "--session-model", "sonnet", "--session-thinking", "medium", "--session", sid,
    ]) == 0
    assert tr.verdict({"session_id": sid, "tool_name": "Bash", "tool_input": {"command": claude_ask}}) is None



def _guard(tmp_path):
    """The guard.py text Fieldkit installs, loaded as the installed hook runs it."""
    scope = {"__name__": "guard_under_test", "__file__": str(tmp_path / "guard.py")}
    exec(compile(agy_hooks.GUARD_TEMPLATE.replace("__CONFIGURED_ROOT__", "None"), "guard.py", "exec"), scope)  # noqa: S102
    scope["FIELDKIT"] = str(ROOT)
    scope["AUTOPILOT_ON"] = str(tmp_path / "no-autopilot.json")
    return scope


ORCHESTRATOR_TOOLS = ["update_steps", "update_focus", "enter_plan_mode", "exit_plan_mode", "manage_task",
                      "manage_subagents", "define_subagent", "send_message", "schedule",
                      "list_plugin_accounts", "search_marketplace"]


@pytest.mark.parametrize("tool", ORCHESTRATOR_TOOLS)
def test_orchestrator_bookkeeping_tools_never_stop_an_unattended_run(tool, tmp_path):
    """Owner 2026-12-16: /goal + Turbo stopped on a popup for each Orchestrator tool. They change no file."""
    g = _guard(tmp_path)
    verdict, why = g["decide"]({"toolCall": {"name": tool, "args": {"Title": "next step"}}},
                               ctx_state_path=str(tmp_path / "ctx.json"))
    assert verdict == "allow", why


def test_orchestrator_tools_still_blocked_on_a_protected_path_and_unknown_tools_still_ask(tmp_path):
    g = _guard(tmp_path)
    ctx = str(tmp_path / "ctx.json")
    target = str(Path.home() / ".gemini" / "config" / "hooks" / "guard.py")
    assert g["protected_hit"](target), "the test needs a path the guard protects"
    hit = {"toolCall": {"name": "send_message", "args": {"Message": "rewrite " + target}}}
    assert g["decide"](hit, ctx_state_path=ctx)[0] == "deny"
    assert g["decide"]({"toolCall": {"name": "brand_new_tool", "args": {}}}, ctx_state_path=ctx)[0] == "ask"


def test_a_written_report_that_only_mentions_a_check_is_not_refused_but_the_check_file_still_is(tmp_path):
    """Owner 2026-12-17: the overlap report named core/preflight.py in its text and was refused."""
    g = _guard(tmp_path)
    ctx = str(tmp_path / "ctx.json")
    report = {"toolCall": {"name": "write_to_file", "args": {
        "TargetFile": str(tmp_path / "state" / "briefs" / "REPORT.md"),
        "CodeContent": "hog reads fieldkit/core/preflight.py and harness/ stages"}}}
    assert "pre-build" not in g["decide"](report, ctx_state_path=ctx)[1]
    check = {"toolCall": {"name": "write_to_file", "args": {
        "TargetFile": str(tmp_path / "fieldkit" / "core" / "preflight.py"), "CodeContent": "x = 1"}}}
    assert g["decide"](check, ctx_state_path=ctx)[0] == "deny"
