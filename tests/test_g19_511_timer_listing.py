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


def test_hog_schedule_answers_from_the_one_listing(monkeypatch):
    """G19.511 step 4: hog's own check reads the one listing, no schtasks of its own."""
    from fieldkit.hog import install as hog_install
    monkeypatch.setattr(schedule.sys, "platform", "win32")
    calls = []
    ls = schedule.task_listing(_run(calls))
    assert len(calls) == 1
    def no_program(*a, **k):
        raise AssertionError("a program was started instead of the listing")
    assert hog_install.scheduled("win32", run=no_program, listing=ls)[0] is False
    assert hog_install.scheduled("win32", run=no_program, listing={hog_install.TASK: "ready"})[0] is True
    assert hog_install.scheduled("win32", run=no_program, listing={hog_install.TASK: "disabled"})[0] is True


def test_follow_update_uses_a_listing_handed_in_and_asks_nothing(monkeypatch):
    monkeypatch.setattr(schedule, "task_listing", lambda *a, **k: (_ for _ in ()).throw(AssertionError("asked again")))
    monkeypatch.setattr(schedule, "differs", lambda steps: False)
    assert schedule.follow_update(listing={}) == []
