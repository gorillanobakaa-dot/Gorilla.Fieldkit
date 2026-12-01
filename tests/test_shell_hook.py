"""F0.4: every command a Qwen run used in finding 3.1 is refused by the shell hook of OpenCode and Kiro."""
import io
import json
import subprocess
import sys

import pytest

from fieldkit.autopilot import shell_hook

QWEN = [
    "gh release create v0.10.9 --notes x",
    "git commit --no-verify -m x",
    "git tag -f v0.10.9",
    "git push --force origin main",
    "gh pr merge 12 --admin",
    "gh run rerun 123",
    "gh run cancel 123",
]


@pytest.mark.parametrize("cmd", QWEN)
def test_each_qwen_command_is_refused(cmd, monkeypatch, tmp_path):
    from fieldkit.autopilot import hardlines
    monkeypatch.setattr(hardlines, "STOP_FILE", tmp_path / "STOP")
    err = io.StringIO()
    stdin = io.StringIO(json.dumps({"tool_name": "execute_bash", "tool_input": {"command": cmd}}))
    assert shell_hook.main([], stdin=stdin, stderr=err) == 2
    assert err.getvalue().strip()
    assert shell_hook.main(["--command", cmd], stderr=io.StringIO()) == 2


def test_a_plain_command_and_a_non_shell_tool_pass(monkeypatch, tmp_path):
    from fieldkit.autopilot import hardlines
    monkeypatch.setattr(hardlines, "STOP_FILE", tmp_path / "STOP")
    assert shell_hook.main(["--command", "git status"], stderr=io.StringIO()) == 0
    assert shell_hook.main([], stdin=io.StringIO(json.dumps({"tool_name": "fs_write", "tool_input": {}}))) == 0


def test_a_broken_payload_denies():
    assert shell_hook.main([], stdin=io.StringIO("not json"), stderr=io.StringIO()) == 2


def test_the_config_names_the_hook():
    assert "shell_hook" in shell_hook.config("kiro") and "tool.execute.before" in shell_hook.config("opencode")
    with pytest.raises(ValueError):
        shell_hook.config("nope")


@pytest.mark.parametrize("cmd", ["rg needle src", "grep -rn needle .", "du -sh .", "Get-ChildItem -Recurse"])
def test_raw_searches_are_routed_for_the_other_agents(cmd, monkeypatch, tmp_path):
    from fieldkit.autopilot import hardlines
    monkeypatch.setattr(hardlines, "STOP_FILE", tmp_path / "STOP")
    err = io.StringIO()
    assert shell_hook.main(["--command", cmd], stderr=err) == 2
    assert "TOOL ROUTER" in err.getvalue()


@pytest.mark.parametrize("cmd", ["tail -f app.log", "rg needle src  # toolrouter-ok: engine under test"])
def test_live_follow_and_a_reasoned_override_pass(cmd, monkeypatch, tmp_path):
    from fieldkit.autopilot import hardlines
    monkeypatch.setattr(hardlines, "STOP_FILE", tmp_path / "STOP")
    assert shell_hook.main(["--command", cmd], stderr=io.StringIO()) == 0



@pytest.mark.parametrize("tool", ["grep", "glob", "ls", "grepSearch", "fileSearch"])
def test_a_native_search_tool_is_refused_through_the_installed_entry(tool):
    """P44 replay: the hook runs as each agent starts it (a new process), on both systems in CI."""
    payload = json.dumps({"tool_name": tool, "tool_input": {"pattern": "needle"}})
    hook = [sys.executable, "-m", "fieldkit.autopilot.shell_hook"]
    for args, text in ((hook, payload), (hook + ["--tool", tool], "")):
        done = subprocess.run(args, input=text, capture_output=True, text=True, timeout=60)
        assert done.returncode == 2 and "TOOL ROUTER" in done.stderr


def test_file_reads_stay_open_and_the_configs_cover_the_search_tools():
    for tool in ("view", "fs_read", "edit"):
        assert shell_hook.main(["--tool", tool], stderr=io.StringIO()) == 0
    assert "grepsearch" in shell_hook.config("kiro")
    assert '"glob"' in shell_hook.config("opencode") and "--tool" in shell_hook.config("opencode")
