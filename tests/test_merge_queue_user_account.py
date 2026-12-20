"""G12.2: a personal-account repository cannot have a merge queue: said plainly, never FAILED, no API write."""
from fieldkit.github import engine
from fieldkit.method import shipdoctor as sd
from tests.test_shipdoctor import BOTH, GOOD, POL, SLUG, state

POLQ = dict(POL, defaults=dict(POL["defaults"], merge_queue=True))


def run(owner, monkeypatch):
    st = state(**GOOD, owner={"type": owner})
    monkeypatch.setattr(engine, "read_state", lambda slug: st)
    monkeypatch.setattr(engine, "write_snapshot", lambda *a, **k: "snap")
    monkeypatch.setattr(sd, "pr_checks", lambda slug: set(BOTH))
    monkeypatch.setattr(sd, "merge_group_ready", lambda *a: True)
    calls = []
    r = sd.doctor(SLUG, covered_fn=lambda s: True, pol=POLQ, inbox=lambda *a: {}, tell=lambda t: None,
                  setter=lambda s, sid, v: calls.append(sid) or "")
    return r, calls


def test_user_owner_is_not_available_and_nothing_is_written(monkeypatch):
    r, calls = run("User", monkeypatch)
    assert calls == [] and r["failed"] == [] and r["ok"] is True
    assert r["not_available"][0].startswith("merge_queue: not-available (personal account)")


def test_organization_keeps_the_current_behaviour(monkeypatch):
    r, calls = run("Organization", monkeypatch)
    assert calls == ["merge_queue"] and "not_available" not in r
