"""P44: the same raw and native search calls are routed at every supported agent's own boundary (Claude Code, Antigravity,
OpenCode/Kiro); live log following and plain commands still pass. CI runs it on Windows and Linux."""
import io
import json
from pathlib import Path

import pytest
import yaml

from fieldkit.antigravity import hooks as agy_hooks
from fieldkit.autopilot import shell_hook, toolrouter

DATA = yaml.safe_load((Path(__file__).parent / "data" / "p44_replay.yaml").read_text(encoding="utf-8"))
HOME = str(Path.home())


class _Guard:
    """The Antigravity guard.py Fieldkit installs, loaded as the installed hook runs it."""
    def __init__(self):
        self.scope = {"__name__": "guard_under_test", "__file__": "guard.py"}
        exec(compile(agy_hooks.GUARD_TEMPLATE.replace("__CONFIGURED_ROOT__", "None"), "guard.py", "exec"),  # noqa: S102
             self.scope)
        self.scope["FIELDKIT"] = str(Path(__file__).resolve().parents[1])

    def toolroute(self, payload):
        return self.scope["toolroute"](payload)


agy = _Guard()


@pytest.fixture(autouse=True)
def _no_stop(monkeypatch, tmp_path):
    from fieldkit.autopilot import hardlines
    monkeypatch.setattr(hardlines, "STOP_FILE", tmp_path / "STOP")
    monkeypatch.delenv("FIELDKIT_AUDIT_ONLY", raising=False)
    monkeypatch.setattr(toolrouter, "route_passed", lambda *a, **k: False)


def _claude_shell(cmd):
    return toolrouter.route(cmd, HOME) is not None


def _agy_shell(cmd):
    return agy.toolroute({"toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}}) is not None


def _kiro_shell(cmd):
    return shell_hook.main(["--command", cmd], stderr=io.StringIO()) == 2


@pytest.mark.parametrize("agent", [_claude_shell, _agy_shell, _kiro_shell], ids=["claude", "antigravity", "kiro"])
@pytest.mark.parametrize("row", DATA["shell"], ids=lambda r: r["command"])
def test_each_shell_call_is_judged_the_same_by_every_agent(agent, row):
    assert agent(row["command"]) == (row["expect"] == "routed"), row


def _native(agent, tool, ti):
    if agent == "claude":
        return toolrouter._rest({"tool_name": tool, "tool_input": ti, "cwd": HOME}, toolrouter._Spent()) is not None
    if agent == "antigravity":
        return agy.toolroute({"toolCall": {"name": tool, "args": ti}, "cwd": HOME}) is not None
    stdin = io.StringIO(json.dumps({"tool_name": tool, "tool_input": ti, "cwd": HOME}))
    return shell_hook.main([], stdin=stdin, stderr=io.StringIO()) == 2


@pytest.mark.parametrize("agent,row", [(a, r) for a, rows in DATA["native"].items() for r in rows],
                         ids=lambda x: x if isinstance(x, str) else x["tool"])
def test_each_agent_routes_its_own_search_tool(agent, row):
    assert _native(agent, row["tool"], row["input"]) == (row["expect"] == "routed"), (agent, row)


@pytest.mark.parametrize("tool,routed", [("grep", True), ("glob", True), ("read", False)])
def test_opencode_plugin_tool_flag(tool, routed):
    assert (shell_hook.main(["--tool", tool], stderr=io.StringIO()) == 2) is routed


def test_installed_kiro_and_opencode_configs_cover_every_native_search_tool():
    kiro = {h["matcher"] for h in json.loads(shell_hook.config("kiro"))["hooks"]["preToolUse"]}
    assert set(shell_hook.NATIVE_SEARCH) <= kiro
    plugin = shell_hook.config("opencode")
    assert all(f'"{t}"' in plugin for t in shell_hook.NATIVE_SEARCH)


def test_antigravity_native_search_in_a_project_folder_passes(tmp_path):
    assert agy.toolroute({"toolCall": {"name": "grep_search", "args": {"Query": "x", "SearchPath": str(tmp_path)}},
                          "cwd": str(tmp_path)}) is None


def _payload_shell(tool, command):
    stdin = io.StringIO(json.dumps({"tool_name": tool, "tool_input": {"command": command}, "cwd": HOME}))
    return shell_hook.main([], stdin=stdin, stderr=io.StringIO()) == 2


@pytest.mark.parametrize("row", DATA["shell"], ids=lambda r: r["command"])
def test_gemini_cli_shell_tool_is_judged(row):
    assert _payload_shell("run_shell_command", row["command"]) == (row["expect"] == "routed"), row


@pytest.mark.parametrize("words,routed", [(["bash", "-lc", "rg needle"], True), (["rg", "needle"], True),
                                          (["git", "status"], False), (["tail", "-f", "app.log"], False)])
def test_codex_list_command_is_judged_as_the_line_it_runs(words, routed):
    assert _payload_shell("shell", words) is routed
