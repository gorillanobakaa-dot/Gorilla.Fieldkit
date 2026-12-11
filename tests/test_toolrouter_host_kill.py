"""G1.4: the model can never kill its own host by PID (a name kill is refused by the kill-by-name row)."""
import pytest

from fieldkit.autopilot import toolrouter as tr

NAMES = {111: "gorilla-opencode", 222: "notepad", 333: "claude", 444: "python"}


def refuse(cmd, up=frozenset({444})):
    return tr.host_kill_refusal(cmd, image=lambda p: NAMES.get(p, ""), ancestors=lambda: set(up))


@pytest.mark.parametrize("cmd", ["Stop-Process -Id 111", "Stop-Process 111 -Force", "Stop-Process -Id 222,111",
                                 "taskkill /F /PID 111", "kill -9 333", "echo hi; kill 444"])
def test_a_kill_of_the_host_is_refused(cmd):
    assert "program running the model" in refuse(cmd)


@pytest.mark.parametrize("cmd", ["Stop-Process -Id 222", "taskkill /PID 222", "kill 222", "git log -n 111", ""])
def test_a_kill_of_an_own_process_passes(cmd):
    assert refuse(cmd) is None


def test_the_hook_denies_it():
    call = {"tool_name": "Bash", "cwd": ".", "tool_input": {"command": "Stop-Process -Id 1"}}
    orig = tr.host_kill_refusal
    try:
        tr.host_kill_refusal = lambda c: "TOOL ROUTER: host"
        assert tr.verdict(call)["hookSpecificOutput"]["permissionDecision"] == "deny"
    finally:
        tr.host_kill_refusal = orig
