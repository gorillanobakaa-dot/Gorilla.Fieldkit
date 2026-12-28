from types import SimpleNamespace

from fieldkit.zero import schedule

CSV = '"\\fk-a","N/A","Ready"\n"\\fk-b","N/A","Disabled"\n'


def _run(calls):
    def run(cmd, **kw):
        calls.append(cmd)
        return SimpleNamespace(returncode=0, stdout=CSV)
    return run


def test_one_listing_answers_every_timer_with_one_program_start(monkeypatch):
    calls = []
    monkeypatch.setattr(schedule.sys, "platform", "win32")
    ls = schedule.task_listing(_run(calls))
    assert ls == {"fk-a": "ready", "fk-b": "disabled"}
    a, b, c = {"task": "fk-a"}, {"task": "fk-b"}, {"task": "fk-c"}
    assert schedule.enabled(a, "win32", listing=ls) is True
    assert schedule.enabled(b, "win32", listing=ls) is False
    assert schedule.enabled(c, "win32", listing=ls) is False
    assert schedule.scheduled("win32", job=b, listing=ls)[0] is True
    assert len(calls) == 1


def test_unreadable_listing_is_none():
    assert schedule.task_listing(lambda *a, **k: SimpleNamespace(returncode=1, stdout="")) is None
