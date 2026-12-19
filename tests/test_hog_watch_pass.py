"""Watch can reuse a quiet check. An action always needs a fresh decision."""
from fieldkit import hog
from fieldkit.hog import leaks
from fieldkit.peers import ear_wake


def test_watch_reuses_a_quiet_pass_and_rechecks_candidates(monkeypatch):
    calls = []
    fresh = {"checked": True}
    monkeypatch.setattr(leaks, "sweep", lambda **kw: calls.append(("process", kw["act"])) or fresh)
    monkeypatch.setattr(ear_wake, "run", lambda: calls.append(("wake", True)) or [])
    quiet = {"k": {"console_hosts": {"empty": []}, "duplicates": {"ear": {"spare": []}}}}
    snapshot = {"waiting": False, "leaks": quiet}
    assert hog._watch_leaks(snapshot) is quiet
    assert hog._ear_wake(snapshot) == ""
    assert not calls
    snapshot["waiting"] = True
    quiet["k"]["duplicates"]["ear"]["spare"] = [123]
    assert hog._watch_leaks(snapshot) is fresh
    assert hog._ear_wake(snapshot) == ""
    assert calls == [("process", True), ("wake", True)]
    quiet["k"]["duplicates"].clear()
    quiet["k"]["console_hosts"]["empty"] = [321]
    assert hog._watch_leaks(snapshot) is fresh


def test_failed_probe_does_not_count_as_quiet(monkeypatch):
    calls = []
    monkeypatch.setattr(ear_wake, "run", lambda: calls.append("retry") or [{}])
    monkeypatch.setattr(leaks, "sweep", lambda **kw: {"retried": kw["act"]})
    assert hog._watch_leaks({}) == {"retried": True}
    assert "1 wake" in hog._ear_wake({})
    assert calls == ["retry"]
