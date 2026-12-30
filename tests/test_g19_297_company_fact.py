from fieldkit.method import batch


def test_g19_297_a_lone_pull_request_goes_at_once_when_nobody_else_is_in_ci(monkeypatch):
    monkeypatch.setattr(batch, "read_journal", lambda repo, last=0, kinds=(): [])
    monkeypatch.setattr(batch, "journal", lambda *a, **k: None)
    assert batch.policy()["company_min"] == 0           # the shipped data holds no typed wait
    assert batch.company_wait(".", 7, batch.policy(), now=1000) == 0
    assert batch.company_wait(".", 7, {}, now=1000) == 0   # no key at all: no wait
    assert batch.company_wait(".", 7, {"company_min": 10}, now=1000) == 10   # an owner-set wait still works
