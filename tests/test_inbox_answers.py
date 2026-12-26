"""`fk inbox` asks the review's question at a person's terminal and never without one (owner, 2026-12-01)."""
import json

import pytest

from fieldkit import review
from fieldkit.autopilot import inbox
from fieldkit.buildh import task


@pytest.fixture
def box(tmp_path, monkeypatch):
    monkeypatch.setattr(inbox, "INBOX", tmp_path / "inbox")
    monkeypatch.setattr(inbox, "_refresh", lambda: None)
    monkeypatch.setattr(review, "write_page", lambda *a, **k: None)
    ran = []

    def record(cmd, **k):
        ran.append(cmd)
        return type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()

    monkeypatch.setattr(review, "RUNNER", record)
    monkeypatch.setattr(review, "state_root", lambda *a: tmp_path, raising=False)
    inbox.INBOX.mkdir()
    for n in (3, 7):
        (inbox.INBOX / f"{n:04d}-hardline.json").write_text(json.dumps(
            {"n": n, "kind": "hardline", "title": f"item {n}", "why": "only you", "command": f"fieldkit cards show c{n}",
             "state": "open"}), encoding="utf-8")
    return tmp_path, ran


def _person(monkeypatch, there):
    monkeypatch.setattr(task, "owner_terminal", lambda: there)
    monkeypatch.setattr(review.sys.stdout, "isatty", lambda: there, raising=False)


def _states():
    return {it["n"]: (it["state"], it.get("approved"), it.get("note", "")) for it in inbox.items(None)}


def test_without_a_person_it_never_asks_and_nothing_changes(box, monkeypatch):
    root, ran = box
    _person(monkeypatch, False)
    said = []
    assert review.answer_inbox(root=root, ask=lambda *_: pytest.fail("asked"), say=said.append) == []
    assert said == [review.NOT_ASKED] and not ran and {s[0] for s in _states().values()} == {"open"}


def test_enter_keeps_everything_waiting(box, monkeypatch):
    root, ran = box
    _person(monkeypatch, True)
    review.answer_inbox(root=root, ask=lambda *_: "", say=lambda *_: None)
    assert not ran and {s[0] for s in _states().values()} == {"open"}


def test_numbers_are_item_numbers_and_a_note_is_kept(box, monkeypatch):
    root, ran = box
    _person(monkeypatch, True)
    answers = iter(["1 a", "7 a: do it"])          # 1 is no item number: refused, asked again
    review.answer_inbox(root=root, ask=lambda *_: next(answers), say=lambda *_: None)
    assert ran == ["fieldkit cards show c7"]
    assert _states()[7][:2] == ("done", True) and "do it" in _states()[7][2] and _states()[3][0] == "open"


def test_one_item_only_and_forget(box, monkeypatch):
    root, ran = box
    _person(monkeypatch, True)
    review.answer_inbox(3, root=root, ask=lambda *_: "f", say=lambda *_: None)
    assert not ran and _states()[3][:2] == ("done", False) and _states()[7][0] == "open"


def test_item_says_the_steps_and_marks_the_laptop():
    it = {"n": 4, "kind": "hardline", "title": "click the UAC box", "why": "Windows asks.", "command": ""}
    out = "\n".join(inbox.detail(it))
    assert "[at the laptop]" in out and "WHAT TO DO" in out and "IF YOU SKIP IT" in out and "UAC = " in out
    assert "[at the laptop]" in "\n".join(inbox.lines([it]))
    assert not inbox.at_laptop(dict(it, title="push a branch"))


def test_a_person_in_a_window_that_takes_no_answer_is_told_first(box, monkeypatch):
    """Owner, 2026-12-26: the screen showed the whole list and its keys, and said only at the end that no key works."""
    root, ran = box
    monkeypatch.setattr(task, "owner_terminal", lambda: False)
    monkeypatch.setattr(review.sys.stdout, "isatty", lambda: True, raising=False)
    said = []
    assert review.answer_inbox(root=root, ask=lambda *_: pytest.fail("asked"), say=said.append, text=["INBOX"]) == []
    assert said == [review._w("not_here"), "INBOX", review._w("page_end")]
    assert "YOU CANNOT ANSWER IN THIS WINDOW" in said[0] and "END OF PAGE" in said[-1]
    assert not ran and {s[0] for s in _states().values()} == {"open"}
