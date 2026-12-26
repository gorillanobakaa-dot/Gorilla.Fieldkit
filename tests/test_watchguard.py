import inspect

from fieldkit.lifecycle import cmd_task, watchguard

import pytest as _pytest_lp  # noqa: E402
pytestmark = _pytest_lp.mark.usefixtures("loop_parts_empty")


def _env(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_WATCHGUARD_DIR", str(tmp_path))


def test_unwatched_running_job_is_refused_with_command(tmp_path, monkeypatch):
    _env(tmp_path, monkeypatch)
    watchguard.note_start("T-1", session="s1")
    why = watchguard.check("s1", {"T-1": {"status": "started"}}, alive=lambda p: True)
    assert why and "fieldkit task watch T-1" in why[0]


def test_live_watcher_passes_dead_one_does_not(tmp_path, monkeypatch):
    _env(tmp_path, monkeypatch)
    watchguard.note_start("T-1", session="s1")
    watchguard.note_watch({"T-1"}, session="s1", pid=4242)
    led = {"T-1": {"status": "started"}}
    assert watchguard.check("s1", led, alive=lambda p: True) == []
    assert watchguard.check("s1", led, alive=lambda p: False)


def test_ended_job_or_other_session_passes(tmp_path, monkeypatch):
    _env(tmp_path, monkeypatch)
    watchguard.note_start("T-1", session="s1")
    assert watchguard.check("s1", {"T-1": {"status": "done"}}, alive=lambda p: True) == []
    assert watchguard.check("s2", {"T-1": {"status": "started"}}, alive=lambda p: True) == []


def test_watch_takes_several_ids_and_start_prints_watch_next():
    src = inspect.getsource(cmd_task)
    assert '"more"' in src and "NEXT: fieldkit task watch" in src
