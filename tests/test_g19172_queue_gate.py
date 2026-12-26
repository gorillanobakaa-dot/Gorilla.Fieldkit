"""G19.172: the merge queue's send never runs the gates that are a session's own; a refusal names the test."""
import types

from fieldkit.method import batch, newtests, ship, shippreflight


def test_queue_send_asks_at_batch(monkeypatch):
    got = {}

    def fake(repo, base, **kw):
        got.update(kw)
        return {"ok": True}
    monkeypatch.setattr(ship, "push", fake)
    seen = {}
    monkeypatch.setattr(ship, "_preflight", lambda r, b, at="push": seen.update(at=at) or {"ok": True})
    ship.queue_push("w", "main")
    got["preflight"]("w", "main")
    assert seen.get("at") == "batch"


def test_gate_at_push_is_not_a_queue_gate():
    gates = [{"id": "new-tests", "at": "push"}, {"id": "other"}]
    assert [g["id"] for g in shippreflight.for_place(gates, "batch")] == ["other"]


def test_failure_names_an_error_line():
    text = "ERROR tests/test_a.py::test_x - OSError: [WinError 50] The request is not supported\nE   OSError: boom"
    assert "tests/test_a.py::test_x" in newtests._failure(text)


def _seq(*outs):
    it = iter(outs)

    def run(*a, **k):
        code, out = next(it)
        return types.SimpleNamespace(returncode=code, stdout=out, stderr="")
    return run


IDS = ["tests/test_a.py::test_x", "tests/test_a.py::test_y"]
CONSOLE = "FAILED tests/test_a.py::test_x - OSError: [WinError 50]\nE   OSError: [WinError 50] The request is not supported"


def _gate(monkeypatch, tmp_path, *outs):
    monkeypatch.setattr(newtests, "chosen", lambda *a, **k: list(IDS))
    return newtests.gate(tmp_path, run=_seq(*outs))


def test_console_test_is_a_note_and_the_rest_runs(monkeypatch, tmp_path):
    said = _gate(monkeypatch, tmp_path, (1, CONSOLE), (0, "2 passed"))
    assert said.startswith("NOTE") and "tests/test_a.py::test_x" in said


def test_console_failure_then_real_failure_refuses(monkeypatch, tmp_path):
    real = "FAILED tests/test_a.py::test_y - assert 2 == 1\nE   assert 2 == 1"
    assert not _gate(monkeypatch, tmp_path, (1, CONSOLE), (1, real)).startswith("NOTE")


def test_other_winerror_refuses(monkeypatch, tmp_path):
    out = "FAILED tests/test_a.py::test_x - OSError: [WinError 87]\nE   OSError: [WinError 87] The parameter is incorrect"
    assert not _gate(monkeypatch, tmp_path, (1, out)).startswith("NOTE")


def test_assertion_about_a_terminal_refuses(monkeypatch, tmp_path):
    out = "FAILED tests/test_a.py::test_x - AssertionError\nE   AssertionError: this is not a terminal"
    assert not _gate(monkeypatch, tmp_path, (1, out)).startswith("NOTE")


def test_real_failure_still_refuses(monkeypatch, tmp_path):
    out = "FAILED tests/test_a.py::test_x - assert 2 == 1"
    assert not _gate(monkeypatch, tmp_path, (1, out)).startswith("NOTE")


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
