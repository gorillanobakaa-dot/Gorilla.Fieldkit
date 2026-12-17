"""G14.62: a hand-typed `git worktree remove --force` is refused by the tool router; fk rm is the safe path."""
import pytest

from fieldkit.autopilot import override, toolrouter


def _call(cmd, tool="Bash"):
    return {"tool_name": tool, "tool_input": {"command": cmd}}


@pytest.mark.parametrize("cmd", [
    "git worktree remove --force C:/work/wt-job-x",
    "git -C C:/repo worktree remove -f C:/work/wt-job-x",
    "git worktree remove C:/work/wt-job-x --force",
    "git worktree remove -ff ../wt",
])
def test_force_remove_is_refused(cmd):
    why = toolrouter._worktree_force(_call(cmd))
    assert why and "fieldkit size recycle" in why
    assert toolrouter._worktree_force(_call(cmd, "PowerShell"))


@pytest.mark.parametrize("cmd", [
    "git worktree remove C:/work/wt-job-x",
    "git worktree list",
    "git worktree remove C:/x; git push --force-with-lease",
    "fieldkit size recycle C:/work/wt-job-x",
])
def test_safe_commands_pass(cmd):
    assert toolrouter._worktree_force(_call(cmd)) is None


def test_gate_is_wired_and_a_hard_line():
    assert ("worktree-force", toolrouter._worktree_force) in toolrouter.GATES
    assert override.gate_class("worktree-force") == "hardline"
