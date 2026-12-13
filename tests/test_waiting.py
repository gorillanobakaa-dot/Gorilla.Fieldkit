"""A refused start is saved and started later, never dropped (owner 2026-12-13)."""
import pytest

from fieldkit import lifecycle
from fieldkit.lifecycle import keeper, routing, tasks, waiting

HOT = "Job x waits: the computer is hot (82 °C). It starts when it cools."


@pytest.fixture(autouse=True)
def _state(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path / "lc"))


def _brief(tmp_path):
    p = tmp_path / "brief.md"
    p.write_text("# Alpha\n\nDo the job.\n", encoding="utf-8")
    return p


class Port:
    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    def start(self, brief, **kw):
        self.calls.append((brief, kw))
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a


def _tick(port):
    return keeper.rule_waiting_start(port, {}, {}, {})


def test_a_waiting_job_starts_later_from_its_own_copy_and_is_never_dropped(tmp_path):
    brief = _brief(tmp_path)
    waiting.add(brief, HOT, cwd=str(tmp_path), agent="a", require_choice=True)
    brief.unlink()                                          # the caller's file may be temporary
    port = Port([routing.ModeRefused(HOT), routing.ModeRefused(HOT), {"id": "T1", "status": "started"}])
    assert "still waits" in _tick(port)[0]["what"] and len(waiting.items()) == 1
    assert _tick(port) == [] and len(waiting.items()) == 1  # the reason is said once
    assert _tick(port)[0]["ok"] and waiting.items() == []
    assert port.calls[-1][1]["agent"] == "a" and port.calls[-1][1]["require_choice"] is True


def test_a_start_that_did_not_start_stays_waiting(tmp_path):
    waiting.add(_brief(tmp_path), HOT)
    _tick(Port([{"id": "T1", "status": "not-started"}]))
    assert len(waiting.items()) == 1


def test_a_job_that_already_ran_leaves_the_list(tmp_path):
    waiting.add(_brief(tmp_path), HOT)
    _tick(Port([tasks.AlreadyStarted("already started: T0")]))
    assert waiting.items() == []


def test_the_same_job_is_saved_once(tmp_path):
    brief = _brief(tmp_path)
    assert waiting.add(brief, HOT) == waiting.add(brief, HOT) and len(waiting.items()) == 1


def test_task_start_saves_a_job_refused_for_heat_and_status_lines_show_it(tmp_path, monkeypatch, capsys):
    def hot(*a, **k):
        raise routing.ModeRefused(HOT)
    monkeypatch.setattr(tasks, "start", hot)
    from fieldkit.core import prepare
    from fieldkit.lifecycle import onestart
    monkeypatch.setattr(prepare, "gate", lambda *a, **k: True)
    monkeypatch.setattr(onestart, "at_start", lambda *a, **k: None)
    assert lifecycle.cmd_task(["start", str(_brief(tmp_path))]) == 3
    assert "WAITING" in capsys.readouterr().out
    assert len(waiting.items()) == 1 and "starts by itself" in waiting.lines()[0]


def test_a_refused_first_job_does_not_hold_up_the_next(tmp_path):
    a = _brief(tmp_path)
    waiting.add(a, HOT, now=1)
    a.write_text("# Beta\n\nOther job.\n", encoding="utf-8")
    waiting.add(a, HOT, now=2)
    out = _tick(Port([ValueError("bad brief"), {"id": "T2", "status": "started"}]))
    assert [o["ok"] for o in out] == [False, True] and len(waiting.items()) == 1


@pytest.mark.parametrize("answer", [routing.ModeRefused("no free slot"),
                                    {"id": "T3", "status": "not-started", "answer": "no worktree of its own: disk"}])
def test_task_start_saves_slot_and_worktree_refusals(tmp_path, monkeypatch, capsys, answer):
    def refuse(*a, **k):
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(tasks, "start", refuse)
    from fieldkit.core import prepare
    from fieldkit.lifecycle import onestart
    monkeypatch.setattr(prepare, "gate", lambda *a, **k: True)
    monkeypatch.setattr(onestart, "at_start", lambda *a, **k: None)
    assert lifecycle.cmd_task(["start", str(_brief(tmp_path))]) == 3
    assert "WAITING" in capsys.readouterr().out and len(waiting.items()) == 1
