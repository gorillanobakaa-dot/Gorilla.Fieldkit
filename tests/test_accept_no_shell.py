"""G15.4: an acceptance command is run as ONE program with no shell (roles.run_acceptance), so a pipe or && in it can
never pass. 2026-12-20: three jobs were sent back on `gh pr view N --json state -q .state | grep -qx MERGED`
("accepts at most 1 arg(s), received 4"). `task start` refuses such a command before any work is spent."""
import pytest

from fieldkit.lifecycle import tasks

NOW = 1_800_000_000.0


@pytest.fixture(autouse=True)
def iso(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path / "lc"))
    monkeypatch.setenv("FIELDKIT_ROOM_DIR", str(tmp_path / "room"))
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path / "coord"))
    (tmp_path / "room").mkdir()
    from fieldkit.autopilot import room
    monkeypatch.setattr(room, "ROOM_DIR", tmp_path / "room")


def brief(tmp_path):
    p = tmp_path / "brief.md"
    p.write_text("# Alpha bravo do the job\n\nDo the job.\nMore. Plan G15.4.\n", encoding="utf-8")
    return p


@pytest.mark.parametrize("cmd, ops", [
    ("gh pr view 1 --json state -q .state | grep -qx MERGED", ["|"]),
    ("make && make test", ["&&"]),
    ("pytest -q; echo done", [";"]),
    ("gh release view v1 > out.txt", [">"]),
])
def test_shell_operators_outside_quotes_are_found(cmd, ops):
    assert tasks.accept_shell_ops(cmd) == ops


@pytest.mark.parametrize("cmd", [
    "python -m pytest -q tests/test_x.py",
    'gh pr view 1 --jq "if .a|.b then 1 else error(\\"x|y\\") end"',
    "gh pr view 1 --jq 'if .state==\"MERGED\" then 1 else error(\"open\") end'",
    "",
    None,
])
def test_one_command_and_quoted_operators_are_fine(cmd):
    assert tasks.accept_shell_ops(cmd) == []


def test_task_start_refuses_a_piped_acceptance_command_before_launching(tmp_path):
    launched = []
    with pytest.raises(tasks.BriefRefused, match="no shell"):
        tasks.start(brief(tmp_path), cwd=tmp_path, launch=lambda a: launched.append(a) or {"pid": 7, "log": "L"},
                    now=NOW, accept="gh pr view 1 --json state -q .state | grep -qx MERGED")
    assert launched == []


def test_acceptance_gets_its_own_pytest_temp_folder():
    """Parallel pytest runs on Windows share pytest-current; each acceptance run must get its own --basetemp."""
    from fieldkit.lifecycle import roles
    seen = {}

    class R:
        returncode, stdout, stderr = 0, "1 passed", ""

    def fake(cmd, **kw):
        seen.update(kw)
        return R()

    ok, _ = roles.run_acceptance("python -m pytest -q tests/x.py", run=fake)
    assert ok
    opts = seen["env"]["PYTEST_ADDOPTS"]
    assert "--basetemp=" in opts and "fk-accept-" in opts
    seen.clear()
    roles.run_acceptance("python -m pytest -q tests/x.py", run=fake)
    assert seen["env"]["PYTEST_ADDOPTS"] != opts
