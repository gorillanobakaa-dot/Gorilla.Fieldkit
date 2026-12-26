"""G19.172: the merge queue's send never runs the gates that are a session's own; a refusal names the test."""
import types

from fieldkit.method import batch, newtests, ship, shippreflight


def test_queue_send_asks_at_batch(monkeypatch):
    got = {}

    def fake(repo, base, **kw):
        got.update(kw)
        return {"ok": True}
    monkeypatch.setattr(ship, "push", fake)
    ship.queue_push("w", "main")
    assert got.get("at") == "batch"


def test_send_passes_its_place_to_preflight(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(ship, "sync", lambda r, b: {"ok": True, "branch": "x", "state": "ahead", "local": "a"})
    monkeypatch.setattr(ship, "join_main", lambda r, b, st: st)
    monkeypatch.setattr(ship, "stale_lock", lambda r: None)

    def pf(repo, base, at="push"):
        seen["at"] = at
        return {"ok": False, "failed": [{"id": "g", "what": "w", "said": "s", "fix": "f"}]}
    ship.push(str(tmp_path), "main", preflight=pf, at="batch")
    assert seen.get("at") == "batch"


def test_gate_at_push_is_not_a_queue_gate():
    gates = [{"id": "new-tests", "at": "push"}, {"id": "other"}]
    assert [g["id"] for g in shippreflight.for_place(gates, "batch")] == ["other"]


def test_failure_names_an_error_line():
    text = "ERROR tests/test_a.py::test_x - OSError: [WinError 50] The request is not supported\nE   OSError: boom"
    assert "tests/test_a.py::test_x" in newtests._failure(text)


def test_console_test_is_a_note_not_a_failure(monkeypatch, tmp_path):
    monkeypatch.setattr(newtests, "chosen", lambda *a, **k: ["tests/test_a.py::test_x"])
    out = "FAILED tests/test_a.py::test_x - OSError: [WinError 50] The request is not supported\nE   OSError: [WinError 50]"
    run = lambda *a, **k: types.SimpleNamespace(returncode=1, stdout=out, stderr="")
    said = newtests.gate(tmp_path, run=run)
    assert said.startswith("NOTE") and "tests/test_a.py::test_x" in said


def test_real_failure_still_refuses(monkeypatch, tmp_path):
    monkeypatch.setattr(newtests, "chosen", lambda *a, **k: ["tests/test_a.py::test_x"])
    run = lambda *a, **k: types.SimpleNamespace(returncode=1, stdout="FAILED tests/test_a.py::test_x - assert 2 == 1", stderr="")
    assert not newtests.gate(tmp_path, run=run).startswith("NOTE")


def test_third_equal_refusal_is_told_once(tmp_path, monkeypatch):
    monkeypatch.setattr(batch.mp, "state_dir", lambda repo: tmp_path)
    told = []
    for _ in range(2):
        batch.journal("r", "stopped", state="refused", why="same")
        assert not batch.told_zero_once("r", "refused", "same", tell=told.append)
    batch.journal("r", "stopped", state="refused", why="same")
    assert batch.told_zero_once("r", "refused", "same", tell=told.append)
    batch.journal("r", "stopped", state="refused", why="same")
    assert not batch.told_zero_once("r", "refused", "same", tell=told.append)
    assert len(told) == 1 and "same" in told[0]


def test_other_reason_breaks_the_streak(tmp_path, monkeypatch):
    monkeypatch.setattr(batch.mp, "state_dir", lambda repo: tmp_path)
    for why in ("a", "b", "a"):
        batch.journal("r", "stopped", state="s", why=why)
    assert not batch.told_zero_once("r", "s", "a", tell=lambda t: None)
