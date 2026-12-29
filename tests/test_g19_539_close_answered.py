"""G19.539 step 3: an answered row whose file marks every step DONE is closed by the keeper."""
from fieldkit.lifecycle import slotfill

ROW = "---\nstate: PARTLY (x)\nplan: G19\n---\nWhat.\n\n1. DONE: a\n2. {two}: b\n"


class P:
    repo = "."
    ship_flips = True


def _run(monkeypatch, two):
    marked = []
    monkeypatch.setattr(slotfill, "git_main_text", lambda repo, f: ROW.format(two=two))
    monkeypatch.setattr(slotfill, "_mark_done", lambda p, pend, row, master, cell: marked.append(row) or True)
    st = {"rows": {"G19.1": {"answered_job": "T-1"}}}
    out = slotfill.close_finished_answered(P(), None, st, {"now": 5})
    return out, marked, st


def test_every_step_done_closes_the_row(monkeypatch):
    out, marked, st = _run(monkeypatch, "DONE")
    assert marked == ["G19.1"] and len(out) == 1 and st["rows"]["G19.1"]["closed"] == 5


def test_an_open_step_keeps_the_row(monkeypatch):
    out, marked, _ = _run(monkeypatch, "OPEN")
    assert marked == [] and out == []
