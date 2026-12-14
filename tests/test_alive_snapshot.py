"""alive.snapshot(): one read of the app's session store for a batch of proofs (the unread hook took 78 s, 2026-12-14)."""
from fieldkit.lifecycle import desktop
from fieldkit.zero import alive


def _store(monkeypatch, recs):
    calls = []

    def fake(dirs=None):
        calls.append(1)
        return recs
    monkeypatch.setattr(desktop, "sessions", fake)
    return calls


def test_a_batch_reads_the_store_once_and_answers_each_session(monkeypatch):
    calls = _store(monkeypatch, [{"cli": "gone", "archived": True}, {"cli": "live", "archived": False}])
    with alive.snapshot():
        got = [alive.archived("claude", s) for s in ["gone", "live", "other"] * 50]
    assert len(calls) == 1
    assert got[:3] == [True, False, False]


def test_without_a_batch_every_call_reads_the_store(monkeypatch):
    calls = _store(monkeypatch, [{"cli": "gone", "archived": True}])
    assert alive.archived("claude", "gone") is True
    assert alive.archived("claude", "x") is False
    assert len(calls) == 2


def test_an_unreadable_store_falls_back_to_per_call_reads(monkeypatch):
    def broken(dirs=None):
        raise OSError("no store")
    monkeypatch.setattr(desktop, "sessions", broken)
    with alive.snapshot():
        assert alive.archived("claude", "gone") is False


def test_retire_gone_proves_many_owners_with_one_store_read(monkeypatch):
    from fieldkit.peers import unread_ledger as ul
    from fieldkit.zero import net
    calls = _store(monkeypatch, [])
    monkeypatch.setattr(net, "load_stations", lambda: {"stations": {}})
    seen = []

    def proof(owner, stations, now):
        seen.append(alive.archived("claude", owner))
        return False
    d = {"notes": {str(i): {"owner": f"claude:s{i}@here", "state": ul.OPEN} for i in range(40)}}
    ul._retire_gone(d, 0.0, proof=proof)
    assert len(seen) == 40 and len(calls) == 1
