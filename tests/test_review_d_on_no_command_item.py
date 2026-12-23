"""G18.24 (L36): `d` on an item with no command says plainly that no agent will do it."""
import contextlib
from types import SimpleNamespace

from fieldkit import review


def _run(monkeypatch, raw):
    ib = SimpleNamespace(option_answer=lambda r, w: "", done=lambda *a, **k: None, at_laptop=lambda it: False)
    monkeypatch.setattr(review, "_inbox", lambda: ib)
    monkeypatch.setattr(review, "_journal", lambda *a, **k: contextlib.nullcontext())
    said = []
    review.apply([{"type": "inbox", "raw": raw, "ref": "#7", "words": None}], "d", "", say=said.append)
    return " ".join(said)


def test_d_without_command_names_the_fate(monkeypatch):
    assert "no agent will do it" in _run(monkeypatch, {"n": 7, "title": "t"})


def test_d_with_command_or_approved_says_no_extra(monkeypatch):
    assert "no agent will do it" not in _run(monkeypatch, {"n": 7, "command": "fk x"})
    assert "no agent will do it" not in _run(monkeypatch, {"n": 7, "approved": True})
