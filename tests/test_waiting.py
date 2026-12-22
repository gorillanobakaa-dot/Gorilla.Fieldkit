"""A refused start is saved and started later, never dropped (owner 2026-12-13)."""
import pytest

from fieldkit import lifecycle
from fieldkit.lifecycle import keeper, routing, tasks, waiting

HOT = "Job x waits: the computer is hot (82 °C). It starts when it cools."


@pytest.fixture(autouse=True)
def _state(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path / "lc"))
    monkeypatch.setattr(keeper, "_pause", lambda: None)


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


def test_one_pass_starts_every_waiting_job_the_room_admits(tmp_path):
    for n in "ab":
        b = tmp_path / f"{n}.md"
        b.write_text(f"# Job {n}\n\nDo it.\n", encoding="utf-8")
        waiting.add(b, HOT)
    port = Port([{"id": "T1", "status": "started"}, {"id": "T2", "status": "started"}])
    assert [a["ok"] for a in _tick(port)] == [True, True] and waiting.items() == []
    for n in "cd":
        b = tmp_path / f"{n}.md"
        b.write_text(f"# Job {n}\n\nDo it.\n", encoding="utf-8")
        waiting.add(b, HOT)
    port = Port([{"id": "T3", "status": "started"}, routing.ModeRefused(HOT)])
    _tick(port)
    assert len(waiting.items()) == 1, "the room is full after one: the other stays for the next pass"


def test_task_status_shows_saved_jobs_in_text_and_json(tmp_path, monkeypatch, capsys):
    # 20 saved jobs were invisible in `fk task status` (G14.104)
    waiting.add(_brief(tmp_path), HOT)
    for name in ("ingest", "collect_jobs", "resume_waiting", "attach_owner_actions", "settle"):
        monkeypatch.setattr(tasks, name, lambda *a, _n=name, **k: [] if _n != "settle" else None)
    monkeypatch.setattr(tasks, "ledger", lambda: {})
    from fieldkit.lifecycle import worktrees
    monkeypatch.setattr(worktrees, "reap", lambda *a, **k: {"told": [], "kept": []})
    assert lifecycle.cmd_task(["status"]) == 0
    assert "1 saved job(s) waiting" in capsys.readouterr().out
    assert lifecycle.cmd_task(["status", "--json"]) == 0
    assert '"status": "waiting"' in capsys.readouterr().out


def test_a_waiting_start_shows_its_place_in_line(tmp_path):
    """G15.46 item 9: `task status` must say where each queued start stands, oldest first."""
    for i, name in enumerate(("one", "two", "three")):
        p = tmp_path / f"{name}.md"
        p.write_text(f"# {name}\n\nDo {name}.\n", encoding="utf-8")
        waiting.add(p, "the admit lock is held", now=1000 + i, title=name)
    got = waiting.lines()
    assert [("place %d of 3" % n) in line for n, line in enumerate(got, 1)] == [True] * 3
    assert "one" in got[0] and "three" in got[2]


def test_a_queued_job_that_started_and_failed_can_be_started_again_from_the_ledger_path(tmp_path):
    # 2026-12-21: six failed queued jobs named waiting/KEY.md, deleted at start, so `--again` said "no brief"
    brief = _brief(tmp_path)
    key = waiting.add(brief, HOT, cwd=str(tmp_path))
    ledger_path = waiting.folder() / f"{key}.md"
    _tick(Port([{"id": "T1", "status": "started"}]))
    assert waiting.items() == [] and not ledger_path.is_file()
    assert waiting.find(ledger_path).read_text(encoding="utf-8") == brief.read_text(encoding="utf-8")
    assert waiting.find(brief) == brief                     # any other path is itself
